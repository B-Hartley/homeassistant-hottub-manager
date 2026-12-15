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
    async def test_control_provider_remains_invalid_after_replacement(self):
        c=Client()
        p=provider(lambda:c)
        self.assertIsNotNone(await p())
        c=Client()
        for sequence in (1,2,100):
            c.raw["sequence"]=sequence
            self.assertIsNone(await p())

    async def test_observer_resumes_after_replacement_with_continuity_break(self):
        c=Client()
        c.raw["sequence"]=100
        p=provider(lambda:c,follow_replacements=True)
        self.assertEqual((await p()).sequence,100)
        c=Client()
        self.assertIsNone(await p())
        self.assertEqual((await p()).sequence,1)

    async def test_observer_unavailable_then_replacement(self):
        c=Client()
        p=provider(lambda:c,follow_replacements=True)
        self.assertIsNotNone(await p())
        c=None
        self.assertIsNone(await p())
        c=Client()
        self.assertIsNone(await p())
        self.assertIsNotNone(await p())

    async def test_observer_does_not_accept_old_or_invalid_replacement_frames(self):
        from custom_components.hottub_manager.physical_observation import observe
        c=Client()
        p=provider(lambda:c,follow_replacements=True)
        self.assertIsNotNone(await p())
        c=Client()
        self.assertIsNone(await p())
        self.assertEqual(observe(await p(),111,38.5)["spa_status"],"stale_packet")
        c.raw["maximum"]=45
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

    async def test_optional_physical_pump_fields(self):
        from custom_components.hottub_manager.spa_transport import reading
        c=Client()
        legacy=decode_frame(c.raw)
        self.assertIsNone(legacy.pump1)
        self.assertIsNone(legacy.pump2)
        c.raw.update(pump1="Off",pump2="Low")
        r=reading(decode_frame(c.raw),100)
        self.assertEqual((r.pump1,r.pump2),("Off","Low"))
        c.raw.update(pump1=True,pump2="invalid")
        r=reading(decode_frame(c.raw),100)
        self.assertEqual((r.pump1,r.pump2),(None,None))

    async def test_native_mode_is_optional_and_strictly_allowlisted(self):
        c=Client()
        self.assertIsNone(decode_frame(c.raw).native_mode)
        for value,expected in (("ready","ready"),("hold","hold"),("bad","unknown"),(None,"unknown"),([], "unknown")):
            c.raw["native_mode"]=value
            self.assertEqual(decode_frame(c.raw).native_mode,expected)

    async def test_circulation_is_optional_and_boolean_only(self):
        c=Client()
        self.assertIsNone(decode_frame(c.raw).circulation)
        for value in (True,False,None,0,1,"on"):
            c.raw["circulation"]=value
            self.assertIs(decode_frame(c.raw).circulation,value if type(value) is bool else None)

    async def test_light_fields_are_optional_and_strictly_boolean(self):
        c=Client()
        for value in (True,False,None,0,1,"on"):
            c.raw.update(light1=value,light2=value)
            f=decode_frame(c.raw)
            expected=value if type(value) is bool else None
            self.assertIs(f.light1,expected)
            self.assertIs(f.light2,expected)
        c.raw.pop("light1")
        self.assertIsNone(decode_frame(c.raw).light1)

    async def test_pinned_reader_reports_replaced_client_without_following_it(self):
        clients=[Client()]
        frames=provider(lambda:clients[0])
        self.assertFalse(frames.source_replaced())
        self.assertIsNotNone(await frames())
        self.assertFalse(frames.source_replaced())
        clients[0]=None
        self.assertFalse(frames.source_replaced())
        self.assertIsNone(await frames())
        clients[0]=Client()
        self.assertTrue(frames.source_replaced())
        self.assertIsNone(await frames())
        self.assertTrue(frames.source_replaced())
        fresh=provider(lambda:clients[0])
        self.assertIsNotNone(await fresh())
        self.assertFalse(fresh.source_replaced())

    def test_malformed_snapshot_is_not_readback(self):
        raw = Client().raw
        for sample in ({}, dict(raw, sequence=True), dict(raw, received=float("inf")),
                       dict(raw, scale="Fahrenheit"), dict(raw, connected=1)):
            with self.subTest(sample=sample):
                self.assertIsNone(decode_frame(sample))
