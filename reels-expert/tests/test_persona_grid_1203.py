"""storycar-1203 carousels part 1: a link-tap persona test (gate 3) gets its own grid, one creator's world, 6 carousels, built off.
  G1 a running profile-half persona version gets a grid of 6 from ONE creator, not a creator an earlier grid used, sent to the test's
     accounts with the US package; switch off = every pick is a skip with the reason (nothing sent)
  G2 persona_grid switch on (+ the autopilot gates) = 6 send decisions of part persona_grid
  G3 the Strategist's chosen creator: her world only; too few usable carousels = a hold, never another creator
  G4 a version with a verdict (or a Reel-half version) gets no grid; profile_tests() reads models.json workshop versions
  G5 run(dry=False) with stub send paths records the persona grid once under <model>#persona<n> and sends each pick once
Run: python3 -m unittest tests.test_persona_grid_1203"""
import copy
import importlib.util
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
TMP = tempfile.mkdtemp(prefix="pgrid-")
os.environ["CONTENT_AUTOPILOT_STATE_DIR"] = TMP
_spec = importlib.util.spec_from_file_location("content_autopilot_pg", ROOT / "core" / "content_autopilot.py")
CA = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(CA)
CA.higgsfield_gate = lambda now: None


def _trip(*a, **k):
    raise AssertionError("a REAL send path was reached from a test")


CA.real_send_carousel = _trip
NOW = datetime(2026, 11, 29, 15, 0, tzinfo=timezone.utc)
SA, SB = "ig_a", "ig_b"
SOLO = ["1: woman in a pink jacket posing by a wall", "2: same woman, close up, smiling"]


def day(d):
    return f"2026-11-{d:02d}T10:00:00+00:00"


def car(code, cluster, creator, likes, posted=None, pinned=False):
    lab = {"v": 1, "cluster_guess": cluster, "facts": {"on_slide_text": [], "slides_seen": list(SOLO)}}
    return code, {"label": lab, "post": {"code": code, "kind": "carousel", "creator": creator, "likes": likes, "slides": 3,
                                         "posted_at": posted or day(1), "pinned": pinned, "url": f"https://www.instagram.com/p/{code}/"},
                  "ready": True}


def cars():
    out = [car(f"MO{i}x", "CC4" if i % 2 else "CC5", "mo", 10 * i, posted=day(i)) for i in range(1, 8)]
    out += [car(f"NY{i}x", "CC4", "ny", 10 * i, posted=day(i)) for i in range(1, 8)]
    out += [car(f"ZZ{i}x", "CC4", "zz", 10 * i, posted=day(i)) for i in range(1, 3)]
    return dict(out)


LH = {"group": "ML17", "look": "slim casual", "at": "2026-11-28T21:52:01Z",
      "girls": [{"handle": "mo", "closeness": 1.0}, {"handle": "ny", "closeness": 0.8}, {"handle": "zz", "closeness": 0.5}]}


def snap(tests):
    cs = cars()
    return {"rule_live": True, "autoloop_on": True, "profile_check": {"M1": {"passed": False, "why": "stub"}},
            "models": {"M1": {"status": "live", "scope": "auto", "persona": "everyday", "like_her": copy.deepcopy(LH),
                              "profile_tests": tests}},
            "accounts": [{"id": SA, "model": "M1", "platform": "instagram", "stage": "stage_a"},
                         {"id": SB, "model": "M1", "platform": "instagram", "stage": "stage_b"}],
            "carousel": {"clusters": {"CC4": {"status": "confirmed", "market_score": 78, "name": "Dumps"},
                                      "CC5": {"status": "confirmed", "market_score": 75, "name": "Short sets"}},
                         "labels": {c: v["label"] for c, v in cs.items()}, "posts": {c: v["post"] for c, v in cs.items()},
                         "media_ready": {c: True for c in cs}, "items": {}, "need_by_cluster": {},
                         "profiles": {h: {"pinned": [], "grid": [], "highlights": []} for h in ("mo", "ny", "zz")},
                         "limits": {"max_age_days": 90, "min_slides": 2, "max_slides": 20}, "us_bar": 60,
                         "creator_us": {h: {"n": 10, "median": 70.0, "pass": 8} for h in ("mo", "ny", "zz")}},
            "profile_rules_in_force": {}, "story": {}}


FIRST = {"M1": {"world": "mo", "accounts": [SA, SB], "picks": []}}     # her first grid already used mo's world
OFF = {"on": True, "carousels": True, "stories": False}
ON = dict(OFF, persona_grid=True)


def plan(tests, sw, grids=None):
    return CA.plan(snap(tests), {"switch": sw, "ledger": {"items": {}, "grids": copy.deepcopy(grids if grids is not None else FIRST)}}, NOW)


def part(p):
    return [d for d in p["decisions"] if d["part"] == "persona_grid"]


class PersonaGrid(unittest.TestCase):
    def test_g1_one_world_off(self):
        p = plan([{"n": 2, "accounts": [SA], "creator": None}], OFF)
        ds = part(p)
        self.assertEqual(len(ds), 6)
        self.assertTrue(all(d["action"] == "skip" and any("persona grid switch is off" in w for w in d["why"]) for d in ds))
        g = p["grids"]["M1#persona2"]
        self.assertEqual(g["world"], "ny")                         # mo was used by the first grid
        self.assertEqual({pk["creator"] for pk in g["picks"]}, {"ny"})
        self.assertEqual(ds[0]["args"]["accounts"], [SA])
        self.assertEqual(ds[0]["args"]["copy_mode"], CA.GRID_COPY_MODE)

    def test_g2_switch_on_sends(self):
        ds = part(plan([{"n": 2, "accounts": [SA], "creator": None}], ON))
        self.assertEqual([d["action"] for d in ds], ["send"] * 6)

    def test_g3_chosen_creator(self):
        p = plan([{"n": 3, "accounts": [], "creator": "@mo"}], ON)
        self.assertEqual({d["args"]["code"][:2] for d in part(p)}, {"MO"})
        p = plan([{"n": 4, "accounts": [], "creator": "@zz"}], ON)
        self.assertEqual(part(p), [])
        self.assertTrue(any(h["part"] == "persona_grid" and "zz" in h["why"] or "usable" in h["why"] for h in p["holds"]))

    def test_g4_profile_tests(self):
        m = {"workshop": {"persona_versions": [
            {"n": 1, "half": "first"}, {"n": 2, "half": "reel"},
            {"n": 3, "half": "profile", "accounts": [{"profile_id": SA}], "fields": {"grid": "@ny"}},
            {"n": 4, "half": "profile", "read": {"verdict": "pass"}}]}}
        self.assertEqual(CA.profile_tests(m), [{"n": 3, "accounts": [SA], "creator": "@ny"}])

    def test_g5_run_records_once(self):
        sent = []
        st = snap([{"n": 2, "accounts": [SA], "creator": None}])
        CA.switch = lambda path=None: dict(ON)
        CA._refusal = lambda sw: None
        CA._save_ledger(dict({"v": 1, "items": {}, "grids": copy.deepcopy(FIRST), "holds": []}))
        r = CA.run(False, send_carousel=lambda a: sent.append(a["code"]) or {"ok": True}, gather=lambda now: st, now=NOW)
        self.assertEqual(len(sent), 6, r.get("stopped"))
        self.assertIn("M1#persona2", CA.ledger()["grids"])
        r2 = CA.run(False, send_carousel=lambda a: sent.append(a["code"]) or {"ok": True}, gather=lambda now: st, now=NOW)
        self.assertEqual(len(sent), 6)                              # recorded grid, already sent: never twice


if __name__ == "__main__":
    unittest.main()
