"""lights3-1202 doctor hooks.
  S1-S4 (C-LH26, R-SOP-HUB) a people-only SOP slot missed twice in a row becomes a cause owned by its person (it then climbs the
        doctor's ladder); done resets; an unmeasurable slot is not judged; Top-ups is not judged while R-LAUNCH-HOLD stands
  X1 (C-LH06) one display line per owner for the bot asks closed after a 3-day skip (Elle's apart)
  F1-F3 (C-LH25) a fix that did not work becomes a ROUTED cause with the same owner (even when the original was display-only); a
        fresh fix or a falling count raises nothing
Stubs only. Run: .venv/bin/python -m unittest tests.test_l3_doctor_1202"""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ["DOCTOR_STATE_DIR"] = tempfile.mkdtemp(prefix="l3doc-")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import doctor as DR  # noqa: E402
import sop_slots as SS  # noqa: E402

ICT = timezone(timedelta(hours=7))


def at_ict(day, h, m=0):
    return datetime(2026, 12, day, h, m, tzinfo=ICT).astimezone(timezone.utc)


def boxes(tests="red", pixel="green", prov="green"):
    return {"tests": {"status": tests}, "pixel_reads": {"status": pixel}, "provider_blocks": {"status": prov}}


OUT_OK = {"services": [{"id": "zernio", "status": "ok", "payment": False}]}


class Sop(unittest.TestCase):
    def test_s1_missed_twice_is_a_cause(self):
        st, c = SS.evaluate(at_ict(2, 8, 40), boxes(), [], OUT_OK, {}, None)
        self.assertEqual([x for x in c if x["id"] == "sop_missed_decide_tests"], [])
        st, c = SS.evaluate(at_ict(2, 9, 0), boxes(), [], OUT_OK, st, None)        # same slot: judged once
        self.assertEqual(st["decide_tests"]["misses"], 1)
        st, c = SS.evaluate(at_ict(3, 8, 40), boxes(), [], OUT_OK, st, None)
        cs = {x["id"]: x for x in c}
        self.assertEqual(cs["sop_missed_decide_tests"]["owner"], "Vincent")
        self.assertEqual(cs["sop_missed_decide_tests"]["n"], 2)
        self.assertNotIn("display", cs["sop_missed_decide_tests"])

    def test_s2_done_resets(self):
        st, _ = SS.evaluate(at_ict(2, 8, 40), boxes(), [], OUT_OK, {}, None)
        st, _ = SS.evaluate(at_ict(3, 8, 40), boxes(tests="green"), [], OUT_OK, st, None)
        st, c = SS.evaluate(at_ict(4, 8, 40), boxes(), [], OUT_OK, st, None)
        self.assertEqual(st["decide_tests"]["misses"], 1)
        self.assertNotIn("sop_missed_decide_tests", {x["id"] for x in c})

    def test_s3_grey_not_judged(self):
        st, _ = SS.evaluate(at_ict(2, 9, 30), boxes(pixel="grey"), [], OUT_OK, {}, None)
        self.assertEqual(st["pixel"]["misses"], 0)
        self.assertIsNone(st["pixel"]["log"][-1]["done"])

    def test_s4_topups_not_judged_while_held(self):
        down = {"services": [{"id": "zernio", "status": "down", "payment": True}]}
        st, _ = SS.evaluate(at_ict(7, 9, 30), boxes(), [], down, {}, "production held until launch (R-LAUNCH-HOLD)")
        st, c = SS.evaluate(at_ict(14, 9, 30), boxes(), [], down, st, "production held until launch (R-LAUNCH-HOLD)")
        self.assertEqual(st["top_ups"]["misses"], 0)
        self.assertIn("R-LAUNCH-HOLD", st["top_ups"]["log"][-1]["why"])
        st, _ = SS.evaluate(at_ict(7, 9, 30), boxes(), [], down, {}, None)
        self.assertEqual(st["top_ups"]["misses"], 1)

    def test_slots(self):
        self.assertEqual(SS.last_slot(SS.SOPS[0], at_ict(2, 8, 0)).astimezone(ICT).day, 1)
        self.assertEqual(SS.last_slot(SS.SOPS[0], at_ict(2, 8, 31)).astimezone(ICT).day, 2)
        sun = SS.last_slot(SS.SOPS[2], at_ict(2, 12, 0)).astimezone(ICT)      # Wed Dec 2 -> Sun Nov 29 20:00
        self.assertEqual((sun.weekday(), sun.hour, sun.day), (6, 20, 29))


class Expired(unittest.TestCase):
    def test_x1_lines(self):
        now = datetime(2026, 12, 2, 2, 0, tzinfo=timezone.utc)
        wi = {"expired_lines": [{"owner": "Vincent", "n": 4, "bots": {"Producer": 3, "Analyst": 1}, "oldest": "2026-11-25T00:00:00Z",
                                 "ids": ["a"], "text": "4 bot asks skipped 3+ days, closed unfinished: Producer 3, Analyst 1"},
                                {"owner": "Elle", "n": 1, "bots": {"Rosie": 1}, "oldest": None, "ids": ["b"], "text": "1 bot ask ..."}]}
        c = {x["id"]: x for x in DR.expired_causes(wi, now)}
        self.assertEqual(c["wake_skipped_expired"]["owner"], "Vincent")
        self.assertEqual(c["wake_skipped_expired_elle"]["owner"], "Elle")
        self.assertTrue(all(x.get("display") for x in c.values()))


class FailedFix(unittest.TestCase):
    NOW = datetime(2026, 12, 2, 2, 0, tzinfo=timezone.utc)

    def hist(self, fix_age_h, n_at=5, today_n=5):
        day = (self.NOW.astimezone(ICT)).strftime("%Y-%m-%d")
        return {"causes": {"parked:producer|M1": {"days": {day: today_n}, "peak": 5,
                                                  "fix": {"text": "restarted the worker", "by": "Coder", "n_at": n_at,
                                                          "at": (self.NOW - timedelta(hours=fix_age_h)).isoformat()}}}}

    def cause(self, display=False):
        c = {"id": "parked:producer", "station": "made", "owner": "producer", "model": "M1", "n": 5, "oldest_h": 30,
             "label": "parked by the producer", "fix": "x", "refs": ["r1"], "sample": "s", "holders": [], "level": 2}
        if display:
            c["display"] = True
        return c

    def test_f1_failed_is_routed_to_owner(self):
        out = DR.failed_fix_causes([self.cause(display=True)], self.hist(30), self.NOW)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["owner"], "producer")
        self.assertNotIn("display", out[0])
        self.assertIn("restarted the worker", out[0]["fix"])

    def test_f2_fresh_fix_nothing(self):
        self.assertEqual(DR.failed_fix_causes([self.cause()], self.hist(3), self.NOW), [])

    def test_f3_count_dropping_nothing(self):
        self.assertEqual(DR.failed_fix_causes([dict(self.cause(), n=2)], self.hist(30), self.NOW), [])


if __name__ == "__main__":
    unittest.main()
