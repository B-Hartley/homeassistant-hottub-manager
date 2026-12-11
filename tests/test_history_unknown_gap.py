import unittest
from custom_components.hottub_manager.history_import import Change,replay


class HistoryUnknownGapTests(unittest.TestCase):
    def test_short_unknown_breaks_thermal_episode(self):
        changes=[Change(0,"water",36),Change(0,"ambient",10),
                 Change(0,"heating",True),Change(0,"profile","closed"),
                 Change(450,"water",36.5),Change(900,"water",37)]
        ages={k:1800 for k in ("water","ambient","heating","profile")}
        self.assertEqual(len(replay(changes,0,900,ages)),1)
        for field,value in (("water",36.5),("heating",True),("ambient",10),
                            ("profile","closed")):
            with self.subTest(field=field):
                gap=[Change(451,field,None),Change(452,field,value)]
                self.assertEqual(replay(changes+gap,0,900,ages),[])
