import asyncio
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock,patch
from custom_components.hottub_manager.light_commissioning import LightCommissioning,validate_request
from custom_components.hottub_manager.light_flash import LightSample,FlashRequest
from custom_components.hottub_manager.light_journal import FlashJournal
from custom_components.hottub_manager.ha_light_commissioning import preflight,lighting_options

class Store:
    def __init__(self): self.raw=None
    async def async_load(self): return self.raw
    async def async_save(self,raw): self.raw=raw

class CommissioningTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now=100.
        self.state=False
        self.sequence=1
        self.calls=[]
        self.config=("original",)
        self.admin=AsyncMock(return_value=True)
        self.evidence=AsyncMock(return_value=True)
        self.store=Store()
        self.journal=FlashJournal(self.store)
        self.transport=NS(clock=lambda:self.now,source="spa-light-1",read=self.read,edge=self.edge,readback=self.readback)
        self.owner=self.new_owner()
    def new_owner(self):
        return LightCommissioning(FlashJournal(self.store),lambda actor:self.transport,
            self.admin,self.evidence,lambda:self.config,lambda:self.now,lambda:self.now)
    async def read(self):
        return LightSample(self.sequence,self.now,self.state,self.state)
    async def edge(self,expected,target):
        self.assertEqual(self.state,expected)
        self.assertIsNotNone(self.store.raw["pending"])
        self.assertEqual(self.store.raw["pending_source"],self.transport.source)
        before=self.sequence,self.now
        self.calls.append(target)
        self.state=target
        self.sequence+=1
        self.now+=.1
        return before
    async def readback(self,edge,target):
        return await self.read()
    async def prepare(self):
        return (await self.owner.prepare("admin"))["token"]

    async def test_prepare_no_write_and_actor_bound_single_use(self):
        token=await self.prepare()
        self.assertEqual(self.calls,[])
        self.assertIsNone(self.store.raw)
        self.assertEqual((await self.owner.execute("other",token))["status"],"invalid_permit")
        result=await self.owner.execute("admin",token)
        self.assertEqual(result["status"],"confirmed_sequence")
        self.assertEqual(self.calls,[True,False])
        self.assertIsNone(self.store.raw["pending"])
        self.assertEqual((await self.owner.execute("admin",token))["status"],"invalid_permit")
        self.assertEqual(self.calls,[True,False])

    async def test_expiry_configuration_change_and_revocation(self):
        token=await self.prepare()
        self.now+=61
        self.assertEqual((await self.owner.execute("admin",token))["status"],"expired_or_inhibited")
        token=await self.prepare()
        self.config=("changed",)
        self.assertEqual((await self.owner.execute("admin",token))["status"],"not_authorized")
        token=await self.prepare()
        self.owner.revoke()
        self.assertEqual((await self.owner.execute("admin",token))["status"],"invalid_permit")
        self.assertEqual(self.calls,[])

    async def test_unreviewed_or_already_on_refuses_prepare(self):
        self.evidence.return_value=False
        with self.assertRaises(ValueError): await self.prepare()
        self.evidence.return_value=True
        self.state=True
        with self.assertRaises(ValueError): await self.prepare()
        self.assertEqual(self.calls,[])

    async def test_uncertain_edge_survives_restart_and_requires_source_bound_review(self):
        token=await self.prepare()
        self.transport.readback=AsyncMock(return_value=None)
        result=await self.owner.execute("admin",token)
        self.assertEqual(result["status"],"unconfirmed_review_required")
        self.assertEqual(self.calls,[True])
        self.owner=self.new_owner()
        with self.assertRaises(ValueError): await self.prepare()
        self.transport.source="replacement"
        self.assertEqual((await self.owner.recovery("admin"))["status"],"source_changed")
        self.transport.source="spa-light-1"
        current=await self.owner.recovery("admin")
        self.assertEqual(current["status"],"current_state_observed")
        self.assertTrue(current["observed"])
        self.assertEqual((await self.owner.recovery("admin",event=current["event"],observed=False,review=True))["status"],"recovery_record_or_state_changed")
        reviewed=await self.owner.recovery("admin",event=current["event"],observed=True,review=True)
        self.assertEqual(reviewed["status"],"reviewed_reload_required")
        self.assertIsNone(self.store.raw["pending"])
        self.assertTrue(self.store.raw["last_review"]["observed"])
        self.assertEqual(self.calls,[True])
        with self.assertRaises(ValueError): await self.prepare()

    async def test_revoked_evidence_between_edges_leaves_pending(self):
        original=self.edge
        async def edge(expected,target):
            result=await original(expected,target)
            self.evidence.return_value=False
            return result
        self.transport.edge=edge
        result=await self.owner.execute("admin",await self.prepare())
        self.assertEqual(result["status"],"interrupted_review_required")
        self.assertEqual(self.calls,[True])
        self.assertTrue(await self.journal.pending())

    async def test_status_never_constructs_transport_and_denied_recovery(self):
        self.owner.transport_factory=lambda actor: self.fail("Unexpected transport")
        self.assertEqual((await self.owner.status())["state"],"disarmed")
        self.admin.return_value=False
        with self.assertRaises(PermissionError): await self.owner.recovery("admin")

class ValidationTests(unittest.TestCase):
    def test_exact_arguments_and_confirmation(self):
        validate_request("prepare",{},False)
        validate_request("execute",{"token":"abc"},True)
        validate_request("review_recovery",{"event":"event","observed":False},True)
        for command,data,confirm in (("execute",{"token":"abc"},False),
              ("prepare",{"token":"abc"},False),("review_recovery",{"event":"event","observed":0},True),
              ("execute",{"token":"é"},True),("cancel",{"event":"event"},True)):
            with self.subTest(command=command,data=data),self.assertRaises(ValueError):
                validate_request(command,data,confirm)
    def test_independent_writers_and_activity(self):
        now=datetime(2026,12,12,tzinfo=timezone.utc)
        states={"automation.light":NS(state="off",attributes={"current":0}),
            "binary_sensor.people":NS(state="off",attributes={"source_updated_at":now}),
            "sensor.lid":NS(state="closed",attributes={"source_updated_at":now})}
        options={**lighting_options(["automation.light"],True,True),
            "activity_bindings":{"people":"binary_sensor.people","lid":"sensor.lid","lights":"light.spa"}}
        self.assertEqual(preflight(states,options,now)["blockers"],[])
        self.assertFalse(preflight(states,options,now)["authorization"])
        states["automation.light"].state="on"
        self.assertTrue(preflight(states,options,now)["blockers"])
        states["automation.light"].state="off"
        self.assertTrue(preflight(states,options,now+timedelta(seconds=91))["blockers"])
        self.assertTrue(preflight(states,options|{"supervised_test_enabled":True},now)["blockers"])
        with self.assertRaises(ValueError): lighting_options(["automation.light"],False,True)
