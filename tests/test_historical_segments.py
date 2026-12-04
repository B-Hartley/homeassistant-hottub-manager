import unittest
from custom_components.hottub_manager.history_import import Change
from custom_components.hottub_manager.historical_segments import segments

class SegmentsTests(unittest.TestCase):
    def history(self):
        return [Change(0,"water",38),Change(0,"heating",False),Change(0,"ambient",10),Change(0,"profile","closed"),
                Change(3600,"water",37.5),Change(3600,"heating",False),Change(3600,"ambient",10),
                Change(7200,"water",37),Change(7200,"heating",False),Change(7200,"ambient",10)]
    def test_sparse_cooling(self):
        episodes,_=segments(self.history(),0,7200)
        self.assertEqual(len(episodes),1)
        self.assertEqual((episodes[0].start_c,episodes[0].end_c,episodes[0].hours),(38,37,2))
    def test_unknown_breaks(self):
        episodes,_=segments(self.history()+[Change(1800,"profile",None),Change(3500,"profile","closed")],0,7200)
        self.assertEqual(episodes,[])
    def test_heater_change_breaks(self):
        episodes,_=segments(self.history()+[Change(1800,"heating",True)],0,7200)
        self.assertEqual(episodes,[])
    def test_no_unobserved_end(self):
        episodes,_=segments(self.history()[:4],0,7200)
        self.assertEqual(episodes,[])
    def test_refill_rejected(self):
        episodes,_=segments(self.history()[:4]+[Change(120,"water",36),Change(120,"heating",False)],0,7200)
        self.assertEqual(episodes,[])
