import unittest
from custom_components.hottub_manager.shadow_audit import ShadowAudit
from custom_components.hottub_manager.shadow_control import Shadow

class AuditTests(unittest.TestCase):
    def test_elapsed(self):
        a=ShadowAudit()
        p={"spa_physical_target":35}
        a.observe(0,Shadow(35,"match","match"),p)
        a.observe(30,Shadow(37,"preheat","would_change"),p)
        a.observe(60,Shadow(None,"unknown","withheld"),p)
        a.observe(90,Shadow(35,"match","match"),p)
        s=a.summary(90)
        self.assertEqual(s["shadow_audit_minutes"],1.5)
        self.assertEqual(s["shadow_match_minutes"],.5)
        self.assertEqual(s["shadow_change_minutes"],.5)
        self.assertEqual(s["shadow_withheld_minutes"],.5)
        self.assertEqual(s["shadow_mean_difference"],1)
    def test_gap(self):
        a=ShadowAudit()
        p={"spa_physical_target":35}
        a.observe(0,Shadow(35,"match","match"),p)
        a.observe(300,Shadow(35,"match","match"),p)
        self.assertEqual(a.summary(300)["shadow_audit_minutes"],0)
    def test_expiration(self):
        a=ShadowAudit()
        p={"spa_physical_target":35}
        a.observe(0,Shadow(35,"match","match"),p)
        a.observe(60,Shadow(35,"match","match"),p)
        self.assertEqual(a.summary(86430)["shadow_audit_minutes"],.5)
        self.assertEqual(a.summary(86460)["shadow_audit_minutes"],0)
    def test_unknown(self):
        a=ShadowAudit()
        a.observe(0,Shadow(35,"match","match"),{})
        a.observe(30,Shadow(35,"match","match"),{})
        self.assertEqual(a.summary(30)["shadow_withheld_minutes"],.5)

    def test_withheld_reason_breakdown(self):
        a=ShadowAudit()
        p={"spa_physical_target":35}
        a.observe(0,Shadow(37,"preheat","would_change"),p)
        a.observe(30,Shadow(None,"physical_readback_unverified","withheld"),p)
        a.observe(60,Shadow(None,"grid_evidence_unknown","withheld"),p)
        a.observe(120,Shadow(35,"match","match"),p)
        self.assertEqual(a.summary(120)["shadow_withheld_reasons"],{"grid_evidence_unknown":1.0,"physical_readback_unverified":0.5})
        self.assertEqual(a.summary(86520)["shadow_withheld_reasons"],{})

    def test_only_valid_nonoverlapping_intervals_survive_reload(self):
        audit = ShadowAudit()
        row = dict(end=100, seconds=30, comparison="match", reason="ok", difference=0)
        audit.restore([None, dict(row, seconds=True), dict(row, comparison="invalid"),
                       dict(row, difference=99), row, dict(row, end=105)], 110)
        self.assertEqual(audit.export(), [row])
        audit.observe(86500, Shadow(35, "match", "match"), {"spa_physical_target": 35})
        self.assertEqual(audit.export(), [])
