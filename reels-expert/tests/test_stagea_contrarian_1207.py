import sys, unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "core"))

import next_test as NT
import tracking_check as TC


class TestStageAContrarian1207(unittest.TestCase):
    def test_ec_strength_no_baseline_requires_10k_batch_and_3k_ecs(self):
        # 6 Reels totaling 9,500 views (even with 2 ECs >= 3,000) -> NOT strong
        t_low = {
            "ofm_metrics": {},
            "qualification_read": {"rows": [
                {"ec_id": "EC1", "views": 3500, "reach": 2000, "us_pct": 35, "skip_pct": 30},
                {"ec_id": "EC2", "views": 3500, "reach": 2000, "us_pct": 35, "skip_pct": 30},
                {"ec_id": "EC3", "views": 1000, "reach": 600, "us_pct": 35, "skip_pct": 30},
                {"ec_id": "EC4", "views": 500, "reach": 300, "us_pct": 35, "skip_pct": 30},
                {"ec_id": "EC5", "views": 500, "reach": 300, "us_pct": 35, "skip_pct": 30},
                {"ec_id": "EC6", "views": 500, "reach": 300, "us_pct": 35, "skip_pct": 30},
            ]},
        }
        res_low = NT.ec_strength(t_low)
        self.assertEqual(res_low["EC1"]["batch_views"], 9500)
        self.assertTrue(res_low["EC1"]["no_baseline_rule"])
        self.assertFalse(res_low["EC1"]["strong"])
        self.assertFalse(res_low["EC2"]["strong"])

        # 6 Reels totaling 11,000 views with 2 ECs >= 3,000 -> strong=True on those 2 ECs
        t_ok = {
            "ofm_metrics": {},
            "qualification_read": {"rows": [
                {"ec_id": "EC1", "views": 3500, "reach": 2000, "us_pct": 35, "skip_pct": 30},
                {"ec_id": "EC2", "views": 4000, "reach": 2200, "us_pct": 38, "skip_pct": 28},
                {"ec_id": "EC3", "views": 1500, "reach": 800, "us_pct": 35, "skip_pct": 30},
                {"ec_id": "EC4", "views": 800, "reach": 400, "us_pct": 35, "skip_pct": 30},
                {"ec_id": "EC5", "views": 600, "reach": 300, "us_pct": 35, "skip_pct": 30},
                {"ec_id": "EC6", "views": 600, "reach": 300, "us_pct": 35, "skip_pct": 30},
            ]},
        }
        res_ok = NT.ec_strength(t_ok)
        self.assertEqual(res_ok["EC1"]["batch_views"], 11000)
        self.assertTrue(res_ok["EC1"]["strong"])
        self.assertTrue(res_ok["EC2"]["strong"])
        self.assertFalse(res_ok["EC3"]["strong"])

    def test_ec_strength_with_baseline_uses_max_3000_or_1_5x(self):
        # Low baseline bv=1000 -> floor is max(3000, 1500) = 3000 (2,000 does NOT pass)
        t_low_bv = {
            "ofm_metrics": {"attention_baseline": {"views_median": 1000}},
            "qualification_read": {"rows": [
                {"ec_id": "EC1", "views": 2000, "reach": 1200, "us_pct": 35, "skip_pct": 25},
                {"ec_id": "EC2", "views": 3100, "reach": 1800, "us_pct": 35, "skip_pct": 25},
            ]},
        }
        r1 = NT.ec_strength(t_low_bv)
        self.assertEqual(r1["EC1"]["ec_bar"], 3000)
        self.assertFalse(r1["EC1"]["strong"])
        self.assertTrue(r1["EC2"]["strong"])

        # Higher baseline bv=4000 -> floor is max(3000, 6000) = 6000
        t_hi_bv = {
            "ofm_metrics": {"attention_baseline": {"views_median": 4000}},
            "qualification_read": {"rows": [
                {"ec_id": "EC1", "views": 5500, "reach": 3000, "us_pct": 35, "skip_pct": 25},
                {"ec_id": "EC2", "views": 6200, "reach": 3500, "us_pct": 35, "skip_pct": 25},
            ]},
        }
        r2 = NT.ec_strength(t_hi_bv)
        self.assertEqual(r2["EC1"]["ec_bar"], 6000)
        self.assertFalse(r2["EC1"]["strong"])
        self.assertTrue(r2["EC2"]["strong"])

    def test_usable_order_prioritizes_untested_and_contrarian_over_folder_size(self):
        st = {
            "discovered": {
                "V-3": {"bank": {"have": {"usable": 90}, "weeks": {"2026-W49": 10}}, "stage": "approved"},
                "V-5": {"bank": {"have": {"usable": 18}, "weeks": {"2026-W49": 2}}, "stage": "approved"},
                "V-6": {"bank": {"have": {"usable": 48}, "weeks": {"2026-W49": 8}}, "stage": "approved"},
            },
            "catalog_bank": {
                "C5": {"have": {"usable": 400}, "weeks": {"2026-W49": 20}},
            },
        }
        vmeta = {
            "C5": {"desire": "singled_out_a_personal_invitation_to_him"},
            "V-3": {"desire": "singled_out_a_personal_invitation_to_him"},
            "V-5": {"desire": "adored_and_praised_girlfriend_warmth"},
            "V-6": {"desire": "playful_double_meaning_tease"},
        }
        dm = {
            "desires": [
                {"key": "adored_and_praised_girlfriend_warmth", "contrarian_pick": True, "contrarian_score": 10.58},
                {"key": "playful_double_meaning_tease", "contrarian_pick": False, "contrarian_score": 7.97},
                {"key": "singled_out_a_personal_invitation_to_him", "contrarian_pick": False, "contrarian_score": 7.41},
            ]
        }
        # Model M1 already has C5 (singled_out) in Production
        accounts = [{"profile_id": "p1", "model": "M1"}]
        tests = [{"id": "t1", "profile_id": "p1", "ofm_stage": "production", "strategy_cluster": {"id": "C5"}}]
        rows = [{"cluster_id": "V-3"}, {"cluster_id": "V-5"}, {"cluster_id": "V-6"}]

        import verticals as VT
        with patch.object(VT, "is_vertical", return_value=True):
            ordered = NT.usable_order(rows, "M1", tests, st=st, failed=set(), accounts=accounts, desire_map=dm, vmeta=vmeta)
        ids = [r["cluster_id"] for r in ordered]
        # V-5 (untested contrarian_pick=True, 18 usable) MUST be #1, V-6 (untested, cscore 7.97) #2, V-3 (duplicate desire of C5, 90 usable) #3
        self.assertEqual(ids, ["V-5", "V-6", "V-3"])
        self.assertTrue(ordered[0]["untested_desire"])
        self.assertTrue(ordered[0]["contrarian_pick"])
        self.assertFalse(ordered[2]["untested_desire"])

    def test_tracking_check_stage_a_missing_baseline_is_warn_not_fail(self):
        fake_tests = [{"id": "t_sa", "profile_id": "p1", "ofm_stage": "stage_a", "qualification_read": {"rows": []}}]
        fake_ab = [{"test_id": "t_sa", "current_status": "missing"}]
        with patch("attention_baseline.review_all", return_value=fake_ab), \
             patch.object(TC, "daily_status", return_value={}):
            # Verify logic directly via run() with minimal mocked inputs or check source behavior
            out = TC.check(tests=fake_tests, profiles=[])
        b = [x for x in out.get("baselines") or [] if x.get("test_id") == "t_sa"]
        self.assertEqual(len(b), 1)
        self.assertEqual(b[0]["status"], "WARN")
        self.assertIn("10,000+", b[0].get("note", ""))


if __name__ == "__main__":
    unittest.main()
