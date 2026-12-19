"""Independent maintenance storage, timestamp migration and mutation boundaries."""
import asyncio
import unittest
from copy import deepcopy
from types import SimpleNamespace
from custom_components.hottub_manager.maintenance import (
    MaintenanceLog,maintenance_options,options_from_form,observed_records,
    decode_records,timestamp,record_view,DEFAULT_INTERVALS,
)

NOW=1796904000
OPTIONS={"maintenance_sources":{"chlorine":"input_button.chlorine","filter":"input_button.filter","water":"input_button.water"}}

class Storage:
    def __init__(self,raw=None):
        self.raw=deepcopy(raw)
        self.saves=0
        self.fail=False
    async def async_load(self):
        return deepcopy(self.raw)
    async def async_save(self,value):
        self.saves+=1
        self.raw=deepcopy(value)
        if self.fail:
            raise OSError("uncertain save")

def state(value):
    return SimpleNamespace(state=value,last_changed="2026-12-10T12:00:00+00:00")

class TestMaintenancePure(unittest.TestCase):
    def test_options(self):
        self.assertEqual(maintenance_options({}),({},DEFAULT_INTERVALS,False))
        options=options_from_form({"maintenance_filter_source":"input_button.filter",
                                  "maintenance_filter_days":30})
        self.assertEqual(maintenance_options(options)[1]["filter"],30)
        for invalid in ({"maintenance_sources":{"filter":"switch.filter"}},
                        {"maintenance_sources":{"filter":"input_button.x","water":"input_button.x"}},
                        {"maintenance_intervals":{"chlorine":True}},
                        {"maintenance_intervals":{"water":731}},
                        {"maintenance_logging_enabled":"false"}):
            with self.assertRaises(ValueError):
                maintenance_options(invalid)

    def test_timestamp_uses_press_state_not_last_changed(self):
        sources,_,_=maintenance_options(OPTIONS)
        records=observed_records({"input_button.chlorine":state("2026-12-01T12:00:00Z"),
            "input_button.filter":state("unknown"),"input_button.water":state("2099-01-01T12:00:00Z")},
            sources,NOW)
        self.assertEqual(set(records),{"chlorine"})
        self.assertEqual(records["chlorine"]["timestamp"],timestamp("2026-12-01T12:00:00+00:00"))
        self.assertIsNone(timestamp("2026-12-01T12:00:00"))
        self.assertIsNone(timestamp(float("nan")))
        self.assertIsNone(timestamp(True))

    def test_interval_and_unknown(self):
        records={"chlorine":{"timestamp":NOW-3*86400,"source":"legacy"},
                 "filter":{"timestamp":NOW-90*86400,"source":"manager"},
                 "water":{"timestamp":NOW+1,"source":"legacy"}}
        view=record_view(records,NOW,DEFAULT_INTERVALS)
        self.assertEqual(view["chlorine"]["status"],"due")
        self.assertEqual(view["filter"]["status"],"recorded")
        self.assertIsNone(view["filter"]["interval_days"])
        self.assertEqual(view["water"]["status"],"unknown")

    def test_corrupt_storage_rejected(self):
        for raw in ({}, {"revision":True,"records":{}},
                    {"revision":0,"records":{"unknown":{}}},
                    {"revision":0,"records":{"water":{"timestamp":1,"source":"invalid"}}},
                    {"revision":0,"records":{"filter":{"timestamp":"2026-12-01T12:00:00Z","source":"legacy"}}}):
            with self.assertRaises(ValueError):
                decode_records(raw)

class TestMaintenanceLog(unittest.IsolatedAsyncioTestCase):
    async def test_read_through_then_explicit_migration_survives_source_removal(self):
        store=Storage()
        log=MaintenanceLog(store)
        states={"input_button.chlorine":state("2026-12-01T12:00:00Z"),
                "input_button.filter":state("2026-11-01T12:00:00Z")}
        view=await log.snapshot(states,OPTIONS,NOW,NOW-3600)
        self.assertEqual(view["records"]["chlorine"]["source"],"session")
        self.assertTrue(view["pending_import"])
        self.assertEqual(view["revision"],0)
        self.assertEqual(store.saves,0)
        result=await log.command(states,OPTIONS,NOW,NOW-3600,"import_legacy",0,True)
        self.assertEqual(result["revision"],1)
        self.assertEqual(store.saves,1)
        restarted=MaintenanceLog(store)
        view=await restarted.snapshot({}, {}, NOW)
        self.assertFalse(view["pending_import"])
        self.assertEqual(view["records"]["filter"]["source"],"legacy")
        self.assertEqual(view["records"]["chlorine"]["source"],"session")
        result=await restarted.command(states,OPTIONS,NOW,NOW-3600,"import_legacy",1,True)
        self.assertEqual(result["revision"],1)
        self.assertEqual(store.saves,1)

    async def test_local_records_opt_in_and_stale_revision(self):
        store=Storage()
        log=MaintenanceLog(store)
        for command,revision,confirm,kind,options in (
            ("record",0,True,"filter",OPTIONS),
            ("import_legacy",0,False,None,OPTIONS),
            ("import_legacy",0,True,"filter",OPTIONS),
            ("record",0,True,"bogus",{**OPTIONS,"maintenance_logging_enabled":True})):
            with self.assertRaises(ValueError):
                await log.command({},options,NOW,None,command,revision,confirm,kind)
        self.assertEqual(store.saves,0)
        enabled={**OPTIONS,"maintenance_logging_enabled":True}
        result=await log.command({},enabled,NOW,None,"record",0,True,"filter")
        self.assertEqual(result["revision"],1)
        self.assertEqual(result["records"]["filter"]["source"],"manager")
        with self.assertRaises(ValueError):
            await log.command({},enabled,NOW+1,None,"record",0,True,"water")
        view=await log.snapshot({"input_button.filter":state("2026-11-01T12:00:00Z")},enabled,NOW+1)
        self.assertEqual(view["records"]["filter"]["source"],"manager")
        self.assertFalse(view["pending_import"])

    async def test_concurrent_commands_one_revision(self):
        log=MaintenanceLog(Storage())
        enabled={**OPTIONS,"maintenance_logging_enabled":True}
        results=await asyncio.gather(*(log.command({},enabled,NOW,None,"record",0,True,k)
            for k in ("filter","water")),return_exceptions=True)
        self.assertEqual(sum(isinstance(v,dict) for v in results),1)
        self.assertEqual(sum(isinstance(v,ValueError) for v in results),1)

    async def test_uncertain_save_reloads_and_does_not_overwrite(self):
        store=Storage()
        log=MaintenanceLog(store)
        enabled={**OPTIONS,"maintenance_logging_enabled":True}
        store.fail=True
        with self.assertRaises(OSError):
            await log.command({},enabled,NOW,None,"record",0,True,"water")
        store.fail=False
        with self.assertRaises(ValueError):
            await log.command({},enabled,NOW+1,None,"record",0,True,"filter")
        view=await log.snapshot({},enabled,NOW+1)
        self.assertEqual(view["revision"],1)
        self.assertEqual(view["records"]["water"]["source"],"manager")
        self.assertEqual(view["records"]["filter"]["status"],"unknown")

    async def test_future_saved_record_requires_clock_recovery(self):
        store=Storage({"revision":3,"records":{"water":{"timestamp":NOW+10,"source":"manager"}}})
        log=MaintenanceLog(store)
        enabled={**OPTIONS,"maintenance_logging_enabled":True}
        self.assertEqual((await log.snapshot({},enabled,NOW))["records"]["water"]["status"],"unknown")
        with self.assertRaises(ValueError):
            await log.command({},enabled,NOW,None,"record",3,True,"water")
        self.assertEqual(store.saves,0)

    async def test_explicit_water_change_survives_restart_and_finishes(self):
        store=Storage()
        log=MaintenanceLog(store)
        result=await log.command({},OPTIONS,NOW,None,"begin_water_change",0,True)
        self.assertTrue(result["water_change_active"])
        restarted=MaintenanceLog(store)
        await restarted.load()
        self.assertTrue(restarted.water_change_active)
        with self.assertRaises(ValueError):
            await restarted.command({},OPTIONS,NOW+1,None,"begin_water_change",1,True)
        result=await restarted.command({},OPTIONS,NOW+60,None,"finish_water_change",1,True)
        self.assertFalse(result["water_change_active"])
        self.assertTrue(restarted.recent_refill(NOW+120))
        self.assertFalse(restarted.recent_refill(NOW+90000))
        self.assertEqual(restarted.water_changes,[[NOW,NOW+60]])
        self.assertEqual(result["records"]["water"]["status"],"unknown")

    async def test_uncertain_water_change_save_fails_closed(self):
        store=Storage()
        log=MaintenanceLog(store)
        store.fail=True
        with self.assertRaises(OSError):
            await log.command({},OPTIONS,NOW,None,"begin_water_change",0,True)
        self.assertTrue(log.water_change_active)
        store.fail=False
        await log.load()
        self.assertTrue(log.water_change_active)
        self.assertFalse(log.uncertain)

    async def test_invalid_interval_and_finish_preconditions(self):
        for changes in ([["bad",None]], [[NOW+60,NOW]], [[NOW,None],[NOW+60,None]]):
            log=MaintenanceLog(Storage({"revision":0,"records":{},"water_changes":changes}))
            with self.assertRaisesRegex(ValueError,"Invalid water change history"):
                await log.load()
        log=MaintenanceLog(Storage())
        with self.assertRaisesRegex(ValueError,"Invalid maintenance clock"):
            await log.snapshot({},OPTIONS,"invalid")
        with self.assertRaisesRegex(ValueError,"No active water change"):
            await log.command({},OPTIONS,NOW,None,"finish_water_change",0,True)
        enabled={**OPTIONS,"maintenance_logging_enabled":True}
        await log.command({},enabled,NOW,None,"begin_water_change",0,True)
        with self.assertRaisesRegex(ValueError,"clock moved backwards"):
            await log.command({},enabled,NOW-1,None,"finish_water_change",1,True)
        result=await log.command({},enabled,NOW+60,None,"finish_water_change",1,True)
        self.assertEqual(result["records"]["water"]["source"],"manager")
        self.assertFalse(log.water_change_active)
