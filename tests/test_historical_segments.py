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

    def test_late_refill_after_stable_anchor(self):
        events=self.history()[:4]+[Change(3600,"water",38),Change(3600,"heating",False),
            Change(3600,"ambient",10),Change(3720,"water",36),Change(3720,"heating",False)]
        episodes,rejections=segments(events,0,7200)
        self.assertEqual(episodes,[])
        self.assertEqual(rejections["abrupt_change"],1)
    def test_half_degree_slow_cooling(self):
        events=self.history()[:4]+[Change(7200,"water",37.5),Change(7200,"heating",False),
            Change(7200,"ambient",10)]
        episodes,_=segments(events,0,7200)
        self.assertEqual(len(episodes),1)
        self.assertEqual(episodes[0].end_c,37.5)
    def test_expired_source_cannot_be_retroactively_refreshed(self):
        events=self.history()[:4]+[Change(11000,"water",37),Change(11000,"heating",False),
            Change(11000,"ambient",10)]
        episodes,rejections=segments(events,0,11000)
        self.assertEqual(episodes,[])
        self.assertEqual(rejections["expired_before_refresh"],1)
