"""SOURCING_ENG Nov 30 fix b: a creator Apify cannot read must carry the cause Apify gave, count toward the not-found drop, and stop
being retried every 6 h. Real Apify runs on Nov 28-30 returned error rows ("Restricted profile", "not_found: Profile does not exist",
"no_items: Empty or private data for provided input") that the reader dropped and recorded as "Apify returned no Reels".
Temp folders only; no live state is written; Apify is a stub.  Run: python -m unittest tests.test_apify_empty_cause_1130"""
import json, os, sys, tempfile, types, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="aec-"))
os.environ["APIFY_STATE_DIR"] = str(TMP / "apify")
os.environ["SOURCING_STATE_DIR"] = str(TMP / "src")
(TMP / "apify").mkdir(); (TMP / "src").mkdir()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
sys.modules["problems"] = types.SimpleNamespace(log=lambda **k: {"id": "P"})
import apify_intake as AI  # noqa: E402
import sourcing as SO  # noqa: E402

NOW = datetime(2026, 11, 30, 6, 0, tzinfo=timezone.utc)
assert str(SO.STATE).startswith(str(TMP)) and str(AI.STATE).startswith(str(TMP)), "test must never touch live state"
SO.upstream_switch = lambda name: name == "creator_life"     # cadence by life on, hot re-scrape off: deterministic

REEL = lambda h, i: {"shortCode": f"C{h[:3]}{i:03d}", "type": "Video", "ownerUsername": h, "videoPlayCount": 1000 + i,
                     "timestamp": (NOW - timedelta(days=i + 1)).isoformat(), "videoDuration": 12.0, "caption": "x"}
ERRS = {"rosa": {"inputUrl": "https://www.instagram.com/rosa", "error": "Restricted profile", "errorDescription": None, "username": "rosa"},
        "gone": {"inputUrl": "https://www.instagram.com/gone", "error": "not_found", "errorDescription": "Profile does not exist"},
        "shut": {"inputUrl": "https://www.instagram.com/shut", "error": "no_items", "errorDescription": "Empty or private data for provided input"}}


def hook(actor, payload, max_items):
    if "reel" in actor:
        out = []
        for h in payload.get("username") or []:
            out += [ERRS[h]] if h in ERRS else [REEL(h, i) for i in range(6)]
        return out
    return []                                  # profile / related readers return nothing in this test


def seed(handles, extra=None):
    d = SO._empty()
    for h in handles:
        d["handles"][h] = {"handle": h, "added_at": "2026-11-11T21:15:43Z", "added_by": "Vincent", **((extra or {}).get(h) or {})}
    SO._write(d)


def run(now):
    return AI.tick(log=lambda *a: None, now=now)


class EmptyCause(unittest.TestCase):
    def setUp(self):
        AI.CALL_HOOK, AI.RUN_COST_HOOK, AI.IMG_HOOK = hook, (lambda a, s: None), (lambda u: None)
        for p in (AI.USAGE, AI.CANDS):
            p.unlink(missing_ok=True)

    def test_1_cause_is_recorded_per_creator(self):
        seed(["rosa", "gone", "shut", "good"], {"good": {"status": "empty", "empty_cause": "restricted", "empty_runs": 3}})
        run(NOW)
        h = SO.load()["handles"]
        self.assertEqual(h["rosa"].get("empty_cause"), "restricted", h["rosa"])
        self.assertIn("restricted", str(h["rosa"].get("error")).lower())
        self.assertEqual(h["gone"].get("empty_cause"), "not_found", h["gone"])
        self.assertEqual(h["shut"].get("empty_cause"), "empty_or_private", h["shut"])
        self.assertNotIn("Apify returned no Reels", str(h["rosa"].get("error")))
        # healthy case: a creator that reads fine is ok and loses an old cause
        self.assertEqual(h["good"].get("status"), "ok")
        self.assertIsNone(h["good"].get("empty_cause"))
        self.assertFalse(h["good"].get("empty_runs"))

    def test_2_not_found_counts_toward_the_existing_drop(self):
        seed(["gone"])
        t = NOW
        for _ in range(3):
            run(t)
            t += timedelta(hours=7)
        row = SO.load()["handles"]["gone"]
        self.assertEqual(int(row.get("not_found_runs") or 0), 3, row)
        d = SO.load()
        self.assertEqual(SO.life_of("gone", row, d, t)["state"], "dropped")
        self.assertNotIn("gone", SO.due_handles(d, t + timedelta(days=30)))

    def test_3_same_cause_twice_backs_off(self):
        seed(["rosa"])
        run(NOW)
        d = SO.load()
        self.assertIn("rosa", SO.due_handles(d, NOW + timedelta(hours=7)), "after one empty read the 6 h retry stays")
        run(NOW + timedelta(hours=7))
        d = SO.load()
        self.assertEqual(int(d["handles"]["rosa"].get("empty_runs") or 0), 2)
        self.assertNotIn("rosa", SO.due_handles(d, NOW + timedelta(hours=14)), "same cause twice: no blind 6 h retry")
        self.assertIn("rosa", SO.due_handles(d, NOW + timedelta(hours=7 + 73)), "still read again at the normal cadence")

    def test_4_burner_error_rows_keep_the_6h_retry(self):
        seed(["old"], {"old": {"status": "error", "error": "timeout", "last_try_at": SO._iso(NOW), "last_scrape": SO._iso(NOW - timedelta(days=5))}})
        self.assertIn("old", SO.due_handles(SO.load(), NOW + timedelta(hours=7)))


if __name__ == "__main__":
    unittest.main()
