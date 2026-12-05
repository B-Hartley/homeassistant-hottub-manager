import unittest
from custom_components.hottub_manager.shadow_audit import ShadowAudit
from custom_components.hottub_manager.shadow_control import Shadow

class PersistenceTests(unittest.TestCase):
    def test_restore(self):
        a=ShadowAudit()
        p={"spa_physical_target":35}
        a.observe(100,Shadow(35,"standby","match"),p)
        a.observe(130,Shadow(35,"standby","match"),p)
        b=ShadowAudit()
        b.restore(a.export(),140)
        self.assertEqual(a.summary(140),b.summary(140))
        b.observe(150,Shadow(35,"standby","match"),p)
        self.assertEqual(b.summary(150)["shadow_audit_minutes"],.5)
    def test_corrupt_and_expired(self):
        a=ShadowAudit()
        a.restore([{"end":1,"seconds":30,"comparison":"match","reason":"x","difference":0},
                   {"end":100000,"seconds":300,"comparison":"match","reason":"x","difference":0},
                   {"end":100010,"seconds":30,"comparison":"withheld","reason":"x","difference":2}],100020)
        self.assertEqual(a.summary(100020)["shadow_audit_minutes"],0)
