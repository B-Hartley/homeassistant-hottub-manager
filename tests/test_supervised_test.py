import unittest
from custom_components.hottub_manager.supervised_test import SupervisedTest,Evidence
from custom_components.hottub_manager.actuator import Reading

class Transport:
    def __init__(self):
        self.target=36
        self.sent=[]
    async def read(self):
        return Reading(self.target,26.5,40,.5,True,True,True,native_mode="ready")
    async def set_temperature(self,target,*,expected_before=None):
        self.sent.append(target)
        self.target=target
    async def wait_readback(self,operation,target):
        return await self.read()

class Journal:
    def __init__(self): self.record=None
    async def pending(self): return self.record is not None
    async def begin(self,operation,target): self.record=operation
    async def complete(self,operation,outcome): self.record=None

class Tests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now=0
        self.clear=True
        self.transport=Transport()
        self.journal=Journal()
        async def evidence(actor): return Evidence(actor=="admin",True,self.clear,True,True,True)
        self.test=SupervisedTest(self.transport,self.journal,evidence,lambda:self.now)
    async def test_single(self):
        p=await self.test.prepare("admin",35.5)
        self.assertEqual((await self.test.execute("admin",p.token)).status,"acknowledged")
        self.assertEqual((await self.test.execute("admin",p.token)).status,"invalid_permit")
        self.assertEqual(self.transport.sent,[35.5])
    async def test_expired(self):
        p=await self.test.prepare("admin",35.5)
        self.now=60
        self.assertEqual((await self.test.execute("admin",p.token)).status,"expired_permit")
        self.assertEqual(self.transport.sent,[])
    async def test_changed(self):
        p=await self.test.prepare("admin",35.5)
        self.transport.target=37
        self.assertEqual((await self.test.execute("admin",p.token)).status,"physical_target_changed")
        self.assertEqual(self.transport.sent,[])
    async def test_grid(self):
        p=await self.test.prepare("admin",35.5)
        self.clear=False
        self.assertEqual((await self.test.execute("admin",p.token)).status,"authorization_changed")
        self.assertEqual(self.transport.sent,[])
    async def test_upward(self):
        with self.assertRaises(ValueError): await self.test.prepare("admin",36.5)
    async def test_wrong_actor(self):
        p=await self.test.prepare("admin",35.5)
        self.assertEqual((await self.test.execute("other",p.token)).status,"invalid_permit")
        self.assertEqual(self.transport.sent,[])
    async def test_cancel(self):
        p=await self.test.prepare("admin",35.5)
        await self.test.cancel()
        self.assertEqual((await self.test.execute("admin",p.token)).status,"invalid_permit")

    async def test_non_ascii_token_is_rejected_without_exception(self):
        await self.test.prepare("admin",35.5)
        self.assertEqual((await self.test.execute("admin","\u2603")).status,"invalid_permit")
        self.assertEqual(self.transport.sent,[])

    async def test_candidate_requires_ready_and_valid_downward_step(self):
        from dataclasses import replace
        from custom_components.hottub_manager.supervised_test import downward_candidate
        reading=await self.transport.read()
        self.assertEqual(downward_candidate(reading),35.5)
        for change in ({"target":28},{"target":28.25},{"step":1},{"fresh":False},
                       {"available":False},{"native_mode":"rest"},{"native_mode":None},
                       {"target":float("nan")}):
            with self.subTest(change=change):
                self.assertIsNone(downward_candidate(replace(reading,**change)))
        self.assertEqual(downward_candidate(replace(reading,target=28.5)),28)

    async def test_local_permit_requires_local_execution_and_separate_evidence(self):
        async def local(actor):
            return Evidence(actor=="admin",True,self.clear,True,True,True)
        self.test.local_evidence=local
        p=await self.test.prepare("admin",35.5,locally_witnessed=True)
        self.assertTrue(p.locally_witnessed)
        self.assertEqual((await self.test.execute("admin",p.token)).status,"invalid_permit")
        p=await self.test.prepare("admin",35.5,locally_witnessed=True)
        self.assertEqual((await self.test.execute("admin",p.token,locally_witnessed=True)).status,"acknowledged")
        self.assertEqual(self.transport.sent,[35.5])

    async def test_local_confirmation_does_not_bypass_current_checks(self):
        async def local(actor):
            return Evidence(actor=="admin",True,self.clear,True,True,True)
        self.test.local_evidence=local
        p=await self.test.prepare("admin",35.5,locally_witnessed=True)
        self.clear=False
        self.assertEqual((await self.test.execute("admin",p.token,locally_witnessed=True)).status,"authorization_changed")
        self.assertEqual(self.transport.sent,[])

    async def test_normal_permit_cannot_switch_to_local_evidence(self):
        p=await self.test.prepare("admin",35.5)
        self.assertEqual((await self.test.execute("admin",p.token,locally_witnessed=True)).status,"invalid_permit")
        self.assertEqual(self.transport.sent,[])

    async def test_local_probe_has_distinct_single_use_permit_and_no_target_change(self):
        from dataclasses import replace
        from unittest.mock import AsyncMock
        initial=await self.transport.read()
        self.transport.read=AsyncMock(return_value=replace(initial,native_mode="ready",
            thermal_supported=True,heating=False,pump1="Off",pump2="Off",circulation=False))
        self.transport.set_temperature=AsyncMock()
        self.test.local_evidence=self.test.evidence
        with self.assertRaises(ValueError):
            await self.test.prepare("admin",36,measurement_probe=True)
        with self.assertRaises(ValueError):
            await self.test.prepare("admin",36.5,locally_witnessed=True,measurement_probe=True)
        p=await self.test.prepare("admin",36,locally_witnessed=True,measurement_probe=True)
        self.assertTrue(p.measurement_probe)
        self.assertEqual((await self.test.execute("admin",p.token,locally_witnessed=True)).status,"invalid_permit")
        self.transport.set_temperature.assert_not_awaited()
        p=await self.test.prepare("admin",36,locally_witnessed=True,measurement_probe=True)
        result=await self.test.execute("admin",p.token,locally_witnessed=True,measurement_probe=True)
        self.assertEqual(result.status,"setpoint_unchanged")
        self.transport.set_temperature.assert_awaited_once_with(36,expected_before=36,require_native=True,require_idle=True)
        self.assertEqual((await self.test.execute("admin",p.token,locally_witnessed=True,measurement_probe=True)).status,"invalid_permit")

    async def test_probe_rejects_expired_or_changed_conditions(self):
        from dataclasses import replace
        from unittest.mock import AsyncMock
        initial=replace(await self.transport.read(),thermal_supported=True,heating=False,
            pump1="Off",pump2="Off",circulation=False)
        self.transport.read=AsyncMock(return_value=initial)
        self.transport.set_temperature=AsyncMock()
        self.test.local_evidence=self.test.evidence
        p=await self.test.prepare("admin",36,locally_witnessed=True,measurement_probe=True)
        self.transport.read.return_value=replace(initial,heating=True)
        self.assertEqual((await self.test.execute("admin",p.token,locally_witnessed=True,
            measurement_probe=True)).status,"probe_conditions_changed")
        self.transport.read.return_value=initial
        p=await self.test.prepare("admin",36,locally_witnessed=True,measurement_probe=True)
        self.now=60
        self.assertEqual((await self.test.execute("admin",p.token,locally_witnessed=True,
            measurement_probe=True)).status,"expired_permit")
        self.transport.set_temperature.assert_not_awaited()
