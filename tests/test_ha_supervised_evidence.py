import unittest
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from custom_components.hottub_manager.ha_supervised_evidence import writers_suspended,grid_clear,supervised_evidence,evidence_report
from custom_components.hottub_manager.actuator import Reading

class EvidenceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now=datetime(2026,12,8,12,tzinfo=timezone.utc)
        def state(value,**attrs):
            return SimpleNamespace(state=value,attributes={"source_updated_at":self.now.isoformat(),**attrs})
        self.states={"automation.writer":state("off",current=0),
                     "script.writer":state("off",current=0),
                     "binary_sensor.outage":state("off"),
                     "binary_sensor.down":state("off"),
                     "binary_sensor.people":state("off"),
                     "switch.jets":state("off"),
                     "sensor.lid":state("closed"),
                     "climate.spa":state("off",temperature=36)}
        self.options={"commissioning_writers":["automation.writer","script.writer"],
            "commissioning_inventory_reviewed":True,"outage_entity":"binary_sensor.outage",
            "power_down_entity":"binary_sensor.down","activity_bindings":{
                "people":"binary_sensor.people","jets":"switch.jets","lid":"sensor.lid"}}
        self.entry=SimpleNamespace(data={"thermostat":"climate.spa"},options=self.options)
        self.hass=SimpleNamespace(states=self.states,auth=SimpleNamespace(
            async_get_user=AsyncMock(return_value=SimpleNamespace(is_admin=True,is_active=True))))
        self.transport=SimpleNamespace(read=AsyncMock(return_value=Reading(36,26.5,40,.5,True,True,True,"Off","Off","ready")))

    async def evidence(self):
        return await supervised_evidence(self.hass,self.entry,self.transport,"admin",lambda:self.now)

    async def test_all_evidence_clear(self):
        self.assertTrue((await self.evidence()).clear)

    async def test_inventory_review_and_nonempty_automation(self):
        for writers in ([],["script.writer"],["automation.writer","automation.writer"],["climate.spa"]):
            self.options["commissioning_writers"]=writers
            self.assertFalse(writers_suspended(self.states,self.options))
        self.options["commissioning_writers"]=["automation.writer"]
        self.options["commissioning_inventory_reviewed"]=False
        self.assertFalse(writers_suspended(self.states,self.options))

    async def test_running_or_missing_writer(self):
        for value in (1,None,False):
            self.states["script.writer"].attributes["current"]=value
            self.assertFalse(writers_suspended(self.states,self.options))
        self.states["script.writer"].attributes["current"]=0
        self.states["automation.writer"].state="on"
        self.assertFalse(writers_suspended(self.states,self.options))
        del self.states["automation.writer"]
        self.assertFalse(writers_suspended(self.states,self.options))

    async def test_stale_grid_and_active_down(self):
        self.states["binary_sensor.outage"].attributes["source_updated_at"]=(self.now-timedelta(seconds=91)).isoformat()
        self.assertFalse(grid_clear(self.states,self.options,self.now))
        self.states["binary_sensor.outage"].attributes["source_updated_at"]=self.now.isoformat()
        self.states["binary_sensor.down"].state="on"
        self.assertFalse(grid_clear(self.states,self.options,self.now))

    async def test_missing_activity_heartbeat(self):
        del self.states["sensor.lid"].attributes["source_updated_at"]
        self.assertFalse((await self.evidence()).clear)

    async def test_physical_mismatch(self):
        self.states["climate.spa"].attributes["temperature"]=35.5
        self.assertFalse((await self.evidence()).clear)

    async def test_inactive_admin(self):
        self.hass.auth.async_get_user.return_value.is_active=False
        self.assertFalse((await self.evidence()).clear)
        self.transport.read.assert_not_awaited()

    async def test_read_failure(self):
        self.transport.read.side_effect=OSError("offline")
        self.assertFalse((await self.evidence()).clear)

    async def test_report_matches_authorization_but_never_grants_permission(self):
        evidence,report=evidence_report(self.states,self.options,"climate.spa",
            self.transport.read.return_value,True,self.now)
        self.assertEqual(evidence,await self.evidence())
        self.assertTrue(report["all_checks_clear"])
        self.assertFalse(report["physical_commands_enabled"])
        self.assertTrue(all(not issues for issues in report["checks"].values()))

    async def test_report_identifies_independent_blockers(self):
        self.states["automation.writer"].state="on"
        self.states["binary_sensor.down"].state="on"
        del self.states["sensor.lid"].attributes["source_updated_at"]
        self.states["binary_sensor.people"].state="on"
        evidence,report=evidence_report(self.states,self.options,"climate.spa",None,True,self.now)
        self.assertFalse(evidence.clear)
        for key in ("writers","grid","lid","occupancy","physical"):
            self.assertTrue(report["checks"][key],key)
        self.assertIn("automation.writer: enabled or running",report["checks"]["writers"])

    async def test_legacy_snapshot_cannot_authorize_pumps(self):
        from dataclasses import replace
        self.transport.read.return_value=replace(self.transport.read.return_value,pump1=None,pump2=None)
        self.assertFalse((await self.evidence()).clear)

    async def test_packet_pumps_override_cached_off(self):
        from dataclasses import replace
        for a,b in (("High","Off"),("Off","Low"),("Off",None)):
            self.transport.read.return_value=replace(self.transport.read.return_value,pump1=a,pump2=b)
            self.assertFalse((await self.evidence()).clear)

    async def test_fresh_packet_pumps_do_not_require_ha_heartbeat(self):
        del self.states["switch.jets"].attributes["source_updated_at"]
        self.assertTrue((await self.evidence()).clear)

    async def test_stale_packet_pumps_cannot_authorize(self):
        from dataclasses import replace
        self.transport.read.return_value=replace(self.transport.read.return_value,fresh=False)
        self.assertFalse((await self.evidence()).clear)

    async def test_source_report_does_not_accept_ha_publication_time(self):
        state=self.states["sensor.lid"]
        state.attributes={}
        state.last_reported=self.now
        evidence,report=evidence_report(self.states,self.options,"climate.spa",
            self.transport.read.return_value,True,self.now)
        self.assertFalse(evidence.clear)
        self.assertEqual(report["sources"]["lid"]["status"],"missing_source_timestamp")
        self.assertEqual(report["sources"]["outage"]["status"],"fresh")
        self.assertIsNone(report["sources"]["lid"]["age_seconds"])

    async def test_direct_grid_sample_used_before_physical_read(self):
        self.options["outage_inverted"]=True
        self.states["binary_sensor.outage"].state="on"
        del self.states["binary_sensor.outage"].attributes["source_updated_at"]
        calls=[]
        async def grid():
            calls.append("grid")
            return {"entity":"binary_sensor.outage","method":"powerwall_direct_grid_status",
                    "status":"fresh","age_seconds":.1}
        original=self.transport.read.return_value
        async def read():
            calls.append("physical")
            return original
        self.transport.read.side_effect=read
        result=await supervised_evidence(self.hass,self.entry,self.transport,"admin",
                                         lambda:self.now,grid_reader=grid)
        self.assertTrue(result.clear)
        self.assertEqual(calls,["grid","physical"])
        self.assertFalse((await self.evidence()).clear)

    async def test_direct_grid_sample_expires_during_evidence_collection(self):
        from unittest.mock import patch
        self.options["outage_inverted"]=True
        self.states["binary_sensor.outage"].state="on"
        del self.states["binary_sensor.outage"].attributes["source_updated_at"]
        async def grid():
            return {"entity":"binary_sensor.outage","method":"powerwall_direct_grid_status",
                    "status":"fresh","age_seconds":.1}
        with patch("custom_components.hottub_manager.ha_supervised_evidence.monotonic",side_effect=[100,106]):
            result=await supervised_evidence(self.hass,self.entry,self.transport,"admin",
                                             lambda:self.now,grid_reader=grid)
        self.assertFalse(result.clear)

    async def test_native_modes_block_supervised_evidence(self):
        from dataclasses import replace
        original=self.transport.read.return_value
        for mode in (None,"rest","ready_in_rest","hold","standby","priming","unknown"):
            self.transport.read.return_value=replace(original,native_mode=mode)
            self.assertFalse((await self.evidence()).clear)


    async def test_atomic_evidence_source_agreement_and_no_cached_fallback(self):
        import json
        for key in ("binary_sensor.people","sensor.lid"):
            self.states[key].attributes={}
        self.options["activity_evidence_bindings"]={"people":"sensor.people_frame","lid":"sensor.lid_frame"}
        def packet(kind,value,at=None):
            return SimpleNamespace(state=json.dumps({"v":1,"kind":kind,"value":value,
                "at":self.now.timestamp() if at is None else at}),attributes={})
        self.states["sensor.people_frame"]=packet("occupancy","off")
        self.states["sensor.lid_frame"]=packet("classification","Closed")
        self.assertTrue((await self.evidence()).clear)
        _,report=evidence_report(self.states,self.options,"climate.spa",
                                  self.transport.read.return_value,True,self.now)
        self.assertEqual(report["sources"]["lid"]["method"],"atomic_frame")
        self.assertEqual(report["sources"]["people"]["entity"],"sensor.people_frame")
        # Even a fresh ordinary source timestamp cannot substitute for a bad
        # explicitly selected frame feed.
        self.states["sensor.lid"].attributes={"source_updated_at":self.now}
        self.states["sensor.lid_frame"]=packet("classification","unknown")
        self.assertFalse((await self.evidence()).clear)
        self.states["sensor.lid_frame"]=packet("classification","Open")
        self.assertFalse((await self.evidence()).clear)
        self.states["sensor.lid_frame"]=packet("classification","Closed",self.now.timestamp()-91)
        self.assertFalse((await self.evidence()).clear)

    async def test_preflight_candidate_is_never_authorization(self):
        from dataclasses import replace
        physical=self.transport.read.return_value
        _,report=evidence_report(self.states,self.options,"climate.spa",physical,True,self.now)
        self.assertEqual(report["test_preview"],{"before":36,"target":35.5,
            "candidate_available":True,"candidate_reason":"available","evidence_clear":True,"enabled":False,"authorization":False})
        self.assertEqual(len(report["writer_inventory"]["writers"]),2)
        self.options["supervised_test_enabled"]=True
        self.states["automation.writer"].state="on"
        _,report=evidence_report(self.states,self.options,"climate.spa",physical,True,self.now)
        self.assertFalse(report["test_preview"]["evidence_clear"])
        self.assertTrue(report["test_preview"]["candidate_available"])
        self.assertFalse(report["test_preview"]["authorization"])
        self.assertEqual(report["checks"]["writers"],report["writer_inventory"]["blockers"])
        self.states["climate.spa"].attributes["temperature"]=28
        _,report=evidence_report(self.states,self.options,"climate.spa",replace(physical,target=28),True,self.now)
        self.assertIsNone(report["test_preview"]["target"])
        self.assertFalse(report["test_preview"]["candidate_available"])
        self.assertEqual(report["test_preview"]["candidate_reason"],"at_standby")

    async def test_local_witness_substitutes_only_missing_source_timestamp(self):
        self.options["control_strategy"]="native"
        for key in ("binary_sensor.people","sensor.lid"):
            self.states[key].attributes={}
        async def local():
            return await supervised_evidence(self.hass,self.entry,self.transport,"admin",
                lambda:self.now,locally_witnessed=True)
        self.assertFalse((await self.evidence()).clear)
        self.assertTrue((await local()).clear)
        self.states["binary_sensor.people"].state="on"
        self.assertFalse((await local()).clear)
        self.states["binary_sensor.people"].state="off"
        self.states["sensor.lid"].state="Open"
        self.assertFalse((await local()).clear)
        self.states["sensor.lid"].state="Closed"
        self.states["automation.writer"].state="on"
        self.assertFalse((await local()).clear)
        self.states["automation.writer"].state="off"
        self.states["sensor.lid"].attributes={"source_updated_at":(self.now-timedelta(seconds=120)).isoformat()}
        self.assertFalse((await local()).clear)
        self.states["sensor.lid"].attributes={}
        self.options["activity_evidence_bindings"]={"lid":"sensor.lid_frame"}
        self.assertFalse((await local()).clear)
        del self.options["activity_evidence_bindings"]
        from dataclasses import replace
        self.transport.read.return_value=replace(self.transport.read.return_value,pump1="High")
        self.assertFalse((await local()).clear)
        self.transport.read.return_value=replace(self.transport.read.return_value,pump1="Off")
        self.options["control_strategy"]="optimized"
        self.assertFalse((await local()).clear)

    async def test_local_preview_is_advisory_and_keeps_other_checks(self):
        self.options["control_strategy"]="native"
        self.options["supervised_test_enabled"]=True
        for key in ("binary_sensor.people","sensor.lid"):
            self.states[key].attributes={}
        physical=self.transport.read.return_value
        evidence,report=evidence_report(self.states,self.options,"climate.spa",physical,True,self.now)
        self.assertFalse(evidence.clear)
        preview=report["local_test_preview"]
        self.assertTrue(preview["supported"])
        self.assertTrue(preview["checks_clear_if_witnessed"])
        self.assertTrue(preview["candidate_available"])
        self.assertTrue(preview["enabled"])
        self.assertTrue(preview["requires_local_confirmation"])
        self.assertFalse(preview["authorization"])
        self.assertEqual(preview["blockers"],{})
        self.states["automation.writer"].state="on"
        _,report=evidence_report(self.states,self.options,"climate.spa",physical,True,self.now)
        self.assertFalse(report["local_test_preview"]["checks_clear_if_witnessed"])
        self.assertIn("writers",report["local_test_preview"]["blockers"])
        self.states["automation.writer"].state="off"
        self.options["lighting_test_enabled"]=True
        _,report=evidence_report(self.states,self.options,"climate.spa",physical,True,self.now)
        self.assertFalse(report["local_test_preview"]["enabled"])
        self.options["control_strategy"]="optimized"
        _,report=evidence_report(self.states,self.options,"climate.spa",physical,True,self.now)
        self.assertFalse(report["local_test_preview"]["supported"])

    async def test_measurement_probe_preview_requires_confirmed_idle_and_is_not_permission(self):
        from dataclasses import replace
        self.options["control_strategy"]="native"
        self.options["supervised_test_enabled"]=True
        r=replace(self.transport.read.return_value,thermal_supported=True,
                  heating=False,circulation=False)
        _,report=evidence_report(self.states,self.options,"climate.spa",r,True,self.now)
        preview=report["measurement_probe_preview"]
        self.assertTrue(preview["candidate_available"])
        self.assertEqual(preview["target"],36)
        self.assertTrue(preview["checks_clear_if_witnessed"])
        self.assertFalse(preview["authorization"])
        for changes in ({"circulation":None},{"circulation":True},{"heating":True},
                        {"pump1":"Low"},{"native_mode":"rest"}):
            _,report=evidence_report(self.states,self.options,"climate.spa",
                                     replace(r,**changes),True,self.now)
            self.assertFalse(report["measurement_probe_preview"]["candidate_available"])
        self.states["automation.writer"].state="on"
        _,report=evidence_report(self.states,self.options,"climate.spa",r,True,self.now)
        self.assertFalse(report["measurement_probe_preview"]["checks_clear_if_witnessed"])

    async def test_clean_handover_rechecks_activity_and_physical_inputs(self):
        self.options["control_strategy"] = "native"
        for key in ("binary_sensor.people", "sensor.lid"):
            self.states[key].attributes = {}

        async def handover():
            return await supervised_evidence(
                self.hass, self.entry, self.transport, "admin", lambda: self.now, continuing=True
            )

        self.assertFalse((await self.evidence()).clear)
        self.assertTrue((await handover()).clear)
        for key, value in (("binary_sensor.people", "on"), ("sensor.lid", "open"),
                           ("sensor.lid", "unavailable"), ("automation.writer", "on"),
                           ("binary_sensor.outage", "on")):
            with self.subTest(key=key, value=value), unittest.mock.patch.object(self.states[key], "state", value):
                self.assertFalse((await handover()).clear)
        self.transport.read.return_value = Reading(36, 26.5, 40, .5, True, True, True, "High", "Off", "ready")
        self.assertFalse((await handover()).clear)
