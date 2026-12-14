import asyncio
import unittest
from dataclasses import replace
from custom_components.hottub_manager.spa_transport import Frame,SpaTransport,reading

class SpaTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now=100
        self.frame=Frame(1,99,28,26.5,40,True,"Celsius","High")
        self.writes=[]
        async def frames(): return self.frame
        async def send(target): self.writes.append(target)
        self.t=SpaTransport(frames,send,lambda:self.now,poll_interval=.001)
    async def test_fresh(self):
        self.assertTrue((await self.t.read()).fresh)
    async def test_stale(self):
        self.now=120
        with self.assertRaises(ValueError): await self.t.set_temperature(38.5)
        self.assertEqual(self.writes,[])
    async def test_low_range(self):
        self.frame=replace(self.frame,range_name="Low")
        with self.assertRaises(ValueError): await self.t.set_temperature(28)
    async def test_fahrenheit(self):
        self.frame=replace(self.frame,scale="Fahrenheit")
        with self.assertRaises(ValueError): await self.t.set_temperature(38)
    async def test_new_frame_ack(self):
        await self.t.set_temperature(38.5)
        self.now=102
        self.frame=replace(self.frame,sequence=2,received=101,target=38.5)
        self.assertEqual((await self.t.wait_readback("op",38.5)).target,38.5)
    async def test_cached_match_not_ack(self):
        await self.t.set_temperature(38.5)
        self.frame=replace(self.frame,target=38.5)
        with self.assertRaises(asyncio.TimeoutError):
            await asyncio.wait_for(self.t.wait_readback("op",38.5),.02)
    async def test_pre_send_frame_not_ack(self):
        await self.t.set_temperature(38.5)
        self.frame=replace(self.frame,sequence=2,received=99,target=38.5)
        with self.assertRaises(asyncio.TimeoutError):
            await asyncio.wait_for(self.t.wait_readback("op",38.5),.02)
    async def test_missing(self):
        self.frame=None
        self.assertFalse((await self.t.read()).available)
    async def test_automatic_final_packet_requires_numeric_thermal_fields(self):
        self.frame=replace(self.frame,native_mode="ready",thermal_supported=True,
                           water=37.5,heating=False)
        self.assertEqual((await self.t.read()).water,37.5)
        for change in ({"water":None},{"heating":None},{"thermal_supported":False},
                       {"native_mode":"rest"},{"water":float("nan")},{"water":True}):
            original=self.frame
            self.frame=replace(original,**change)
            with self.assertRaises(ValueError):
                await self.t.set_temperature(38.5,require_thermal=True)
            self.frame=original
        self.assertEqual(self.writes,[])
        await self.t.set_temperature(38.5,require_thermal=True)
        self.assertEqual(self.writes,[38.5])

    async def test_native_requires_fresh_ready_and_known_heater_not_water(self):
        self.frame=replace(self.frame,native_mode="ready",thermal_supported=True,
                           water=None,heating=False)
        for changes in ({"heating":None},{"native_mode":"rest"},{"thermal_supported":False},
                        {"received":80},{"range_name":"Low"}):
            original=self.frame
            self.frame=replace(original,**changes)
            with self.assertRaises(ValueError):
                await self.t.set_temperature(38.5,require_native=True)
            self.frame=original
        self.assertEqual(self.writes,[])
        await self.t.set_temperature(38.5,require_native=True)
        self.assertEqual(self.writes,[38.5])

    async def test_probe_final_packet_requires_same_setpoint_and_idle_circulation(self):
        original=replace(self.frame,native_mode="ready",thermal_supported=True,heating=False,
            pump1="Off",pump2="Off",circulation=False)
        for change in ({"circulation":True},{"circulation":None},{"heating":True},
            {"pump1":"Low"},{"pump2":"High"},{"target":28.5},{"native_mode":"rest"}):
            self.frame=replace(original,**change)
            with self.assertRaises(ValueError):
                await self.t.set_temperature(28,expected_before=28,require_native=True,require_idle=True)
        self.frame=original
        self.assertEqual(self.writes,[])
        await self.t.set_temperature(28,expected_before=28,require_native=True,require_idle=True)
        self.assertEqual(self.writes,[28])
        # A new matching frame establishes unchanged state, not causal receipt.
        self.now=102
        self.frame=replace(original,sequence=2,received=101)
        self.assertEqual((await self.t.wait_readback("probe",28)).target,28)
