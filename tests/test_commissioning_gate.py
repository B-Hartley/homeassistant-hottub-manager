import unittest
import asyncio
from dataclasses import replace
from custom_components.hottub_manager.commissioning_gate import CommissioningGate,Evidence

class Store:
    def __init__(self):
        self.data=None
    async def async_save(self,data):
        self.data=data

class GateTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.store=Store()
        self.current=Evidence(True,True,True,True,True,"spa-entry")
        async def evidence(actor):
            return self.current
        self.evidence=evidence
        self.gate=CommissioningGate(self.store,"spa-entry",lambda:100,self.evidence)

    async def test_restart_is_disarmed_despite_saved_review(self):
        self.assertTrue(await self.gate.arm("admin"))
        self.assertTrue(await self.gate.permits())
        self.assertEqual(self.store.data["reviewed_by"],"admin")
        restarted=CommissioningGate(self.store,"spa-entry",lambda:101,self.evidence)
        self.assertFalse(await restarted.permits())

    async def test_all_independent_requirements(self):
        original=self.current
        for field in ("administrator","writers_suspended","readiness_reviewed",
                      "supervised_test_passed","physical_agreement"):
            self.current=replace(original,**{field:False})
            self.assertFalse(await self.gate.arm("admin"),field)
            self.assertFalse(await self.gate.permits())
        self.current=replace(original,source_identity="replacement")
        self.assertFalse(await self.gate.arm("admin"))

    async def test_evidence_loss_disarms_until_explicit_review(self):
        self.assertTrue(await self.gate.arm("admin"))
        self.current=replace(self.current,physical_agreement=False)
        self.assertFalse(await self.gate.permits())
        self.current=replace(self.current,physical_agreement=True)
        self.assertFalse(await self.gate.permits())

    async def test_storage_failure(self):
        async def fail(data):
            raise OSError("save failed")
        self.store.async_save=fail
        self.assertFalse(await self.gate.arm("admin"))
        self.assertFalse(await self.gate.permits())

    async def test_disarm_during_save(self):
        async def save(data):
            self.gate.disarm()
        self.store.async_save=save
        self.assertFalse(await self.gate.arm("admin"))
        self.assertFalse(await self.gate.permits())

    async def test_disarm_during_authorization(self):
        self.assertTrue(await self.gate.arm("admin"))
        async def evidence(actor):
            self.gate.disarm()
            return self.current
        self.gate.evidence=evidence
        self.assertFalse(await self.gate.permits())

    async def test_recheck_after_save(self):
        async def save(data):
            self.current=replace(self.current,administrator=False)
        self.store.async_save=save
        self.assertFalse(await self.gate.arm("admin"))
        self.assertFalse(await self.gate.permits())

    async def test_cancelled_evidence_propagates_and_revokes(self):
        from unittest.mock import AsyncMock

        for check in (False, True):
            self.gate.evidence = self.evidence
            self.assertTrue(await self.gate.arm("admin"))
            self.gate.evidence = AsyncMock(side_effect=asyncio.CancelledError())
            with self.assertRaises(asyncio.CancelledError):
                if check:
                    await self.gate.permits()
                else:
                    await self.gate.arm("admin")
            self.assertIsNone(self.gate.actor)

    async def test_invalid_reviews_and_failed_recheck(self):
        from unittest.mock import AsyncMock

        self.assertFalse(await self.gate.arm(" "))
        self.gate.clock = lambda: float("nan")
        self.assertFalse(await self.gate.arm("admin"))
        self.assertIsNone(self.store.data)
        self.gate.clock = lambda: 100
        self.assertTrue(await self.gate.arm("admin"))
        self.gate.evidence = AsyncMock(side_effect=OSError())
        self.assertFalse(await self.gate.permits())
        self.assertIsNone(self.gate.actor)
