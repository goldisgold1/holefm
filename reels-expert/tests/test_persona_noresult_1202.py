"""carousel2-1202 C-VD06: a look try that never gets readings closes as NO RESULT in persona_reads.

Rules followed: R-NORESULT ("never a fail; ... may be tested again") and R-US-GATE ("Unknown: no verdict and no question; the test waits
for the phone read, at most 7 days, then it is voided as NO RESULT"); R-PERSONA-ONE (max 3 tries): a voided look try is not a try.
 N1 a Reel-look version with no reading window for 7 days closes no_result (6 days: still open)
 N2 a version whose reach / Reels read do not move for 7 days closes no_result; any movement restarts the clock
 N3 a no_result close never counts in the drop rule (only pass / fail do)
 N4 a no_result try is never stamped again (arm_for) and arm_tracker sees no open try
 N5 iterate_view's try list skips a voided try (not open, not failed, not counted toward the 3)
 N6 a profile-half version is untouched (look tries only)
Pure: temp files and stubs only.   Run: sudo -u admin python3 -m unittest tests.test_persona_noresult_1202"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

TMP = Path(tempfile.mkdtemp(prefix="pnr-"))
os.environ["UPBANK_STATE_DIR"] = str(TMP)
os.environ["PERSONA_READS_FILE"] = str(TMP / "persona_reads.json")
os.environ["LOOK_STAMPS_FILE"] = str(TMP / "look_stamps.json")
(TMP / "upstream.json").write_text(json.dumps({"switches": {}, "settings": {}}))
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))

import persona_reads as PR  # noqa: E402

UTC = timezone.utc
T0 = datetime(2026, 12, 2, 6, tzinfo=UTC)


def models(reel_from="2026-11-20", profile=False):
    vers = [{"n": 1, "half": "first", "accounts": [{"profile_id": "A", "from_day": "2026-10-01", "until_day": reel_from}]},
            {"n": 2, "half": "reel", "changed": ["wardrobe"], "fields": {"wardrobe": "LK-aaaaaa"},
             "accounts": [{"profile_id": "A", "from_day": reel_from, "until_day": None}]}]
    if profile:
        vers.append({"n": 3, "half": "profile", "changed": ["bio"], "fields": {"bio": "x"},
                     "accounts": [{"profile_id": "B", "from_day": None, "until_day": None}]})
    return {"models": {"M1": {"name": "Scarlett", "status": "live", "workshop": {"persona": {}, "persona_versions": vers}}},
            "accounts": {"A": {"model": "M1"}, "B": {"model": "M1"}}}


class Base(unittest.TestCase):
    def setUp(self):
        for f in (PR.STORE, PR.STAMPS):
            try:
                f.unlink()
            except FileNotFoundError:
                pass
        self.vals = {"A": {"reach": 1200, "profile_visits": 20, "posts": 3}}
        PR.FUNNEL_HOOK = lambda a, b: self.vals
        PR.GUARD_HOOK = lambda mid: {"protected": False}

    def tearDown(self):
        PR.FUNNEL_HOOK = PR.GUARD_HOOK = None

    def run_at(self, when, m=None):
        return PR.refresh(now=when, models=m or models(), ticks={}, reads={})

    def verdict(self, v="2"):
        return ((PR.load_store().get("models") or {}).get("M1", {}).get(v) or {}).get("read", {}).get("verdict")


class NoWindow(Base):
    def test_never_a_window_closes_after_7_days(self):
        m = models(reel_from=None)
        m["models"]["M1"]["workshop"]["persona_versions"][1]["accounts"][0]["from_day"] = None
        self.run_at(T0, m)
        self.assertIsNone(self.verdict())
        self.run_at(T0 + timedelta(days=6), m)
        self.assertIsNone(self.verdict())
        out = self.run_at(T0 + timedelta(days=7, minutes=1), m)
        self.assertEqual(self.verdict(), "no_result", PR.load_store())
        self.assertTrue(any(r.get("verdict") == "no_result" for r in out["read"]), out)
        self.assertIn("never a fail", PR.load_store()["models"]["M1"]["2"]["read"]["note"])


class Stuck(Base):
    def test_readings_stuck_7_days_close_and_movement_restarts_the_clock(self):
        self.run_at(T0)
        self.assertIsNone(self.verdict())
        self.run_at(T0 + timedelta(days=5))
        self.vals = {"A": {"reach": 1500, "profile_visits": 22, "posts": 4}}    # a new reading: the clock restarts
        self.run_at(T0 + timedelta(days=6))
        self.run_at(T0 + timedelta(days=12))
        self.assertIsNone(self.verdict())                                        # 6 days since the last movement
        self.run_at(T0 + timedelta(days=13, minutes=1))
        self.assertEqual(self.verdict(), "no_result")

    def test_a_real_verdict_is_untouched(self):
        self.vals = {"A": {"reach": 5000, "profile_visits": 150, "posts": 10}}
        self.run_at(T0)
        self.assertEqual(self.verdict(), "pass")
        self.run_at(T0 + timedelta(days=9))
        self.assertEqual(self.verdict(), "pass")

    def test_profile_half_is_untouched(self):
        m = models(profile=True)
        self.run_at(T0, m)
        self.run_at(T0 + timedelta(days=9), m)
        self.assertIsNone(self.verdict("3"))


class Readers(Base):
    def test_drop_rule_counts_only_pass_and_fail(self):
        fail = {"half": "reel", "read": {"verdict": "fail"}}
        void = {"half": "reel", "read": {"verdict": "no_result"}}
        self.assertFalse(PR._drop_rule([fail, fail, void], n=3)["drop"])
        self.assertTrue(PR._drop_rule([fail, fail, void, fail], n=3)["drop"])

    def test_no_result_try_is_never_stamped_again(self):
        m = models()
        with mock.patch("upstream_switches.on", return_value=True):
            a = PR.arm_for({"profile_id": "A", "audit_id": "au1", "stage": "production"}, models=m, now=T0)
            self.assertEqual(a["version"] in (1, 2), True)
            PR._save_store({"models": {"M1": {"2": {"read": {"verdict": "no_result"}}}}})
            self.assertIsNone(PR.arm_for({"profile_id": "A", "audit_id": "au2", "stage": "production"}, models=m, now=T0))
        self.assertIsNone(PR.arm_tracker("M1", m["models"]["M1"], stamps={}, lineage=[], evidence={}, served={}))

    def test_iterate_view_skips_a_voided_try(self):
        import iterate_view as IV
        PR._save_store({"models": {"M1": {"2": {"read": {"verdict": "no_result"}}}}})
        vers = models()["models"]["M1"]["workshop"]["persona_versions"]
        with mock.patch.object(IV, "_read", return_value={}), mock.patch.object(IV, "_verdicts", return_value={}):
            tries = IV._persona_tries("M1", vers)
        self.assertEqual(tries, [])
        PR._save_store({})
        with mock.patch.object(IV, "_read", return_value={}), mock.patch.object(IV, "_verdicts", return_value={}):
            tries = IV._persona_tries("M1", vers)
        self.assertEqual([(t["n"], t["open"]) for t in tries], [(2, True)])


if __name__ == "__main__":
    unittest.main()
