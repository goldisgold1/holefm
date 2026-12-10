"""SWITCHON2 (Nov 29): R-CONTENT-AUTO (4) "traffic carousels start only after her world (the grid) has passed the profile check".
The weekly carousel need waits for the model's Profile fit gate (R-FIT-LADDER step 3, pmf_ladder = the one judge) to read passed;
unknown / not read / failed = wait. Temp state, stub snapshot, real send paths are tripwires.
Run: sudo -u admin env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest tests.test_content_autopilot_profile_1129"""
import copy
import inspect
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
os.environ["CONTENT_AUTOPILOT_STATE_DIR"] = tempfile.mkdtemp(prefix="capp-")
import content_autopilot as CA  # noqa: E402


def _trip(*a, **k):
    raise AssertionError("a REAL send path was reached from a test")


CA.real_send_carousel = _trip
CA.higgsfield_gate = lambda now: None   # CARHOOKS: Higgsfield reads usable in these stub runs (its own tests: test_carhooks_1129)
CA.real_send_story = _trip
NOW = datetime(2026, 11, 29, 15, 0, tzinfo=timezone.utc)
ON = {"on": True, "carousels": True, "stories": False}
GRID = ["A1aaaa", "A2aaaa", "A3aaaa", "B1aaaa", "B2aaaa", "B3aaaa"]
MISSING = object()


def snap(pc=MISSING):
    s = {"rule_live": True, "autoloop_on": True,
         "models": {"M1": {"status": "live", "scope": "auto", "persona": "everyday", "like_her": None}},
         "accounts": [{"id": "ig_a", "model": "M1", "platform": "instagram", "stage": "stage_a"}],
         "carousel": {"clusters": {"CC6": {"status": "confirmed", "market_score": 70, "name": "Single photo"}},
                      "labels": {"W1aaaa": {"v": 1, "cluster_guess": "CC6", "facts": {"on_slide_text": []}}},
                      "posts": {"W1aaaa": {"code": "W1aaaa", "kind": "carousel", "creator": "eve", "likes": 300, "slides": 3,
                                           "url": "https://www.instagram.com/p/W1aaaa/"}},
                      "media_ready": {"W1aaaa": True}, "items": {}, "need_by_cluster": {"CC6": 1},
                      "us_bar": 60, "creator_us": {}},
         "story": {}}
    if pc is not MISSING:
        s["profile_check"] = pc
    return s


def ledger(sent=True):
    led = {"items": {}, "grids": {"M1": {"picks": [{"n": i + 1, "cluster_id": "CC6", "code": c} for i, c in enumerate(GRID)],
                                         "accounts": ["ig_a"], "planned_at": "2026-11-20T00:00:00Z"}}}
    if sent:
        for c in GRID:
            led["items"][f"carousel:{c}"] = {"status": "sent"}
    return led


def week(p):
    return [d for d in p["decisions"] if d["action"] == "send" and d["part"] == "carousel_week"]


def plan(s, led):
    return CA.plan(s, {"switch": ON, "ledger": copy.deepcopy(led)}, NOW)


class WeekWaitsForProfile(unittest.TestCase):
    def test_passed_profile_check_sends_the_week_need(self):
        p = plan(snap({"M1": {"passed": True, "why": "Profile fit passed"}}), ledger())
        self.assertEqual([d["args"]["code"] for d in week(p)], ["W1aaaa"])

    def test_failed_profile_check_waits(self):
        p = plan(snap({"M1": {"passed": False, "why": "Profile fit is locked (after POS fit)"}}), ledger())
        self.assertEqual(week(p), [])
        self.assertTrue(any(h["part"] == "carousel_week" and "profile check" in h["why"] for h in p["holds"]), p["holds"])

    def test_unknown_profile_check_waits(self):
        for pc in (MISSING, None, {}, {"M1": None}, {"M1": {"passed": None, "why": "not read"}}, {"M2": {"passed": True}},
                   {"M1": {"passed": "true"}}, {"M1": {"passed": 1}}, {"M1": {}}):
            p = plan(snap(pc), ledger())
            self.assertEqual(week(p), [], pc)
            self.assertTrue(any(h["part"] == "carousel_week" and "profile check" in h["why"] for h in p["holds"]), (pc, p["holds"]))

    def test_grid_not_sent_still_waits_even_when_passed(self):
        p = plan(snap({"M1": {"passed": True}}), ledger(sent=False))
        self.assertEqual(week(p), [])

    def test_no_week_need_no_hold_about_profile(self):
        s = snap({"M1": {"passed": False, "why": "x"}})
        s["carousel"]["need_by_cluster"] = {}
        p = plan(s, ledger())
        self.assertFalse(any(h["part"] == "carousel_week" for h in p["holds"]), p["holds"])

    def test_grid_sends_do_not_wait_for_the_profile_check(self):
        led = ledger(sent=False)
        p = plan(snap({"M1": {"passed": False}}), led)
        grid = [d for d in p["decisions"] if d["part"] == "grid"]
        self.assertEqual(len(grid), 6)
        self.assertTrue(all("profile check" not in " ".join(d.get("why") or []) for d in grid))


def payload(state=None, fit=True, code=200):
    gates = [{"key": "cluster", "state": "done"}, {"key": "pos", "state": "done"}]
    if state:
        gates.append({"key": "profile", "state": state, "value": "31%", "sub": "62 of 200 · need 30%"})
    m = {"id": "M1", "fit": {"gates": gates, "here": None} if fit else None}
    return ({"ok": True, "models": [m]}, code)


class ProfileCheckReader(unittest.TestCase):
    def test_done_is_passed(self):
        self.assertIs(CA.profile_check_of(*payload("done"))["M1"]["passed"], True)

    def test_here_or_locked_is_not_passed(self):
        for st in ("here", "locked"):
            self.assertIs(CA.profile_check_of(*payload(st))["M1"]["passed"], False, st)

    def test_no_fit_or_no_gate_is_unknown(self):
        self.assertIsNone(CA.profile_check_of(*payload(fit=False))["M1"]["passed"])
        self.assertIsNone(CA.profile_check_of(*payload(None))["M1"]["passed"])

    def test_bad_answer_is_empty(self):
        self.assertEqual(CA.profile_check_of(*payload("done", code=403)), {})
        self.assertEqual(CA.profile_check_of(None, 200), {})

    def test_reader_keeps_no_numbers(self):
        txt = repr(CA.profile_check_of(*payload("done")))
        self.assertNotIn("31%", txt)
        self.assertNotIn("62 of 200", txt)

    def test_gather_reads_it(self):
        src = inspect.getsource(CA.gather)
        self.assertRegex(src, r'"profile_check":\s*profile_check\b')          # returned to plan() under the key plan() reads
        self.assertIn('profile_check_of(*PL.api_get("Vincent"))', src)    # from the one judge, as autoloop reads it


if __name__ == "__main__":
    unittest.main()
