import unittest
from custom_components.hottub_manager.spa_frames import decode_frame,provider

class Client:
    def __init__(self):
        self.raw={"sequence":1,"received":100,"target":38.5,"minimum":26.5,"maximum":40,"connected":True,"scale":"Celsius","range_name":"High"}
    def get_control_status_snapshot(self): return self.raw

class FrameTests(unittest.IsolatedAsyncioTestCase):
    async def test_supported(self):
        c=Client()
        self.assertEqual((await provider(lambda:c)()).target,38.5)
    async def test_missing(self):
        self.assertIsNone(await provider(lambda:object())())
    async def test_reload(self):
        c=Client()
        p=provider(lambda:c)
        self.assertIsNotNone(await p())
        c=Client()
        self.assertIsNone(await p())
    async def test_sequence_regression(self):
        c=Client()
        p=provider(lambda:c)
        c.raw["sequence"]=5
        self.assertIsNotNone(await p())
        c.raw["sequence"]=4
        self.assertIsNone(await p())
    async def test_bad_bounds(self):
        c=Client()
        c.raw["maximum"]=45
        self.assertIsNone(decode_frame(c.raw))
