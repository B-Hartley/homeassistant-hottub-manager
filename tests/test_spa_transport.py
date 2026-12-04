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
