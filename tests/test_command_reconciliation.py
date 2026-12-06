import unittest
from custom_components.hottub_manager.actuator import Actuator,Reading

class Journal:
    def __init__(self): self.record={"operation":"old","target":40}; self.review=None
    async def inspect_pending(self): return self.record
    async def reconcile(self,op,observed,actor):
        self.review=(op,observed,actor)
        self.record=None

class Transport:
    async def read(self): return Reading(38.5,26.5,40,.5,True,True,True)
    async def set_temperature(self,target): raise AssertionError("must not write")

async def yes(*args): return True
async def no(*args): return False

class Tests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.j=Journal()
        self.a=Actuator(Transport(),self.j,yes)
        self.a.faulted=True
    async def test_review_different_actual_target(self):
        result=await self.a.reconcile("old","admin",38.5,yes)
        self.assertEqual(result.status,"manually_reconciled")
        self.assertEqual(self.j.review,("old",38.5,"admin"))
        self.assertFalse(self.a.faulted)
    async def test_changed_target(self):
        self.assertEqual((await self.a.reconcile("old","admin",40,yes)).status,"physical_target_changed")
        self.assertTrue(self.a.faulted)
        self.assertIsNotNone(self.j.record)
    async def test_wrong_operation(self):
        self.assertEqual((await self.a.reconcile("other","admin",38.5,yes)).status,"review_operation_changed")
    async def test_unauthorized(self):
        self.assertEqual((await self.a.reconcile("old","admin",38.5,no)).status,"review_not_authorized")
        self.assertTrue(self.a.faulted)
    async def test_second_review_rejected(self):
        await self.a.reconcile("old","admin",38.5,yes)
        self.assertEqual((await self.a.reconcile("old","admin",38.5,yes)).status,"review_operation_changed")
