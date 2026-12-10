"""fix1201 (owner Dec 1 2026, AUDIT_ENG pA fix 2: "ok"): a Stage A birth sent from the market map is logged only after the label step
answers, with that answer (watching, proposal, join, born, waiting ...), never "did: birth" before it.
Measured Dec 1: 4 of 4 picks were parked by the label step as "watching" (closed vertical list) while the shadow line said did: birth.
 B1 stage_a_births (act) writes no line for her before the label step answers; a model not on auto keeps its "not acted" line
 B2 record_births: the line says what the label step returned; "birth" lists only groups really born; agree only if all were born
 B3 all born -> the same as the pick (agree)
 B4 the label step (label_clusters.run, verticals on) records the answer of its own run: a map pick that fits no vertical -> watching
 B5 a dry label run writes no line
 B6 picks that never reached the label step (their map groups could not be built) get no line, never "no answer" as if sent
Temp dirs and hooks only, never live state.
Usage: .venv/bin/python -m unittest tests.test_map_birth_outcome_1201"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="birth1201-"))
for k, sub in (("UPBANK_STATE_DIR", "up"), ("LABEL_CLUSTERS_STATE_DIR", "lc"), ("MARKET_SPACE_STATE_DIR", "ms"),
               ("AUTOPILOT_SHADOW_STATE_DIR", "sh"), ("AUTOPILOT_SCOPE_STATE_DIR", "sc"), ("VERTICALS_STATE_DIR", "vt"),
               ("FORMAT_LEVEL_STATE_DIR", "fl")):
    (TMP / sub).mkdir(parents=True, exist_ok=True)
    os.environ[k] = str(TMP / sub)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import upstream_switches as US  # noqa: E402
import sheet_picks as SP  # noqa: E402

US.RULES = TMP / "rules.json"
US.RULES.write_text(json.dumps({"rules": []}))
SHADOW = TMP / "sh" / "autopilot_shadow.jsonl"
CANDS = {"MA": [{"group": "MA", "name": "playful dancing girl", "closeness": 0.06, "score": 0.25, "born": None}]}


def switches(d):
    (TMP / "up" / "upstream.json").write_text(json.dumps({"switches": d}))
    US.forget()


def lines():
    return [json.loads(x) for x in SHADOW.read_text().splitlines()] if SHADOW.exists() else []


def setup_picks():
    if SHADOW.exists():
        SHADOW.unlink()
    switches({"picks_stage_a": True, "verticals": True})
    US.SCOPE_HOOK = lambda m, s: {"M1": "auto", "M2": "shadow"}.get(m, "manual") if s == "sourcing" else "manual"
    SP.MODELS_HOOK = lambda: [{"id": "M1", "status": "live"}, {"id": "M2", "status": "live"}]
    SP.CANDS_HOOK = lambda: []
    SP.LOOKS_HOOK = lambda: []
    SP.stage_a_candidates = lambda mid, cands=None, looks=None: [dict(c) for c in CANDS["MA"]]


class Births(unittest.TestCase):
    def setUp(self):
        setup_picks()

    def test_b1_no_line_for_an_acting_model_before_the_answer(self):
        b = SP.stage_a_births(dry=False, now="2026-12-01T02:30:00Z")
        self.assertEqual([x["group"] for x in b["birth"]], ["MA"])
        by = {x["model"]: x for x in lines()}
        self.assertNotIn("M1", by, by.get("M1"))
        self.assertTrue(str(by["M2"]["did"]).startswith("not acted"))

    def test_b2_the_line_says_what_the_label_step_returned(self):
        b = SP.stage_a_births(dry=False, now="2026-12-01T02:30:00Z")
        SP.record_births(b, {"MA": {"word": "watching", "why": "it fits no vertical on the list: watching"}}, now="2026-12-01T02:31:00Z")
        m1 = [x for x in lines() if x["model"] == "M1"]
        self.assertEqual(len(m1), 1)
        did = m1[0]["did"]
        self.assertEqual(did["birth"], [])
        self.assertIn("watching", did["say"])
        self.assertEqual(did["outcome"], {"MA": "watching"})
        self.assertFalse(m1[0]["agree"])
        self.assertEqual(m1[0]["would_do"]["birth"], ["MA"])
        SP.record_births(b, {"MA": {"word": "watching"}}, now="2026-12-01T05:00:00Z")
        self.assertEqual(len([x for x in lines() if x["model"] == "M1"]), 1)   # one line per model a day

    def test_b3_all_born_is_the_same_as_the_pick(self):
        b = SP.stage_a_births(dry=False, now="2026-12-02T02:30:00Z")
        SP.record_births(b, {"MA": {"word": "born", "id": "NC40"}}, now="2026-12-02T02:31:00Z")
        m1 = [x for x in lines() if x["model"] == "M1"][0]
        self.assertEqual(m1["did"], {"birth": ["MA"], "rank": []})
        self.assertTrue(m1["agree"])


class LabelStep(unittest.TestCase):
    def setUp(self):
        setup_picks()
        import label_clusters as LC
        import reel_labels as RL
        import verticals as VT
        self.LC, self.RL, self.VT = LC, RL, VT
        self._load = RL.load
        RL.load = lambda: {"labels": {f"m{i}": {"v": RL.LABEL_V, "cluster_guess": "new", "desire": "other:dancing"} for i in range(6)}}
        VT.INPUTS_HOOK = lambda: {"reels": {}, "recs": {}, "dead": frozenset()}
        SP.MEMBERS_HOOK = lambda gid: [f"m{i}" for i in range(6)] if gid == "MA" else []
        self.reels = {f"m{i}": {"creator": "abc"[i % 3], "posted_at": "2026-11-25T00:00:00Z"} for i in range(6)}

    def tearDown(self):
        self.RL.load = self._load
        self.VT.INPUTS_HOOK = None
        SP.MEMBERS_HOOK = None

    def test_b4_the_label_step_records_its_own_answer(self):
        out = self.LC.run(dry=False, reels=self.reels, known=[])
        self.assertIn("map:MA", [w["key"] for w in out.get("watching") or []], out)
        m1 = [x for x in lines() if x["model"] == "M1"]
        self.assertEqual(len(m1), 1, lines())
        self.assertEqual(m1[0]["did"]["outcome"], {"MA": "watching"})
        self.assertEqual(m1[0]["did"]["birth"], [])
        self.assertFalse(m1[0]["agree"])

    def test_b5_a_dry_label_run_writes_no_line(self):
        self.LC.run(dry=True, reels=self.reels, known=[])
        self.assertEqual([x for x in lines() if x["model"] == "M1"], [])

    def test_b6_picks_that_never_reached_the_label_step_get_no_line(self):
        def boom(gid):
            raise KeyError("members unreadable")
        SP.MEMBERS_HOOK = boom
        out = self.LC.run(dry=False, reels=self.reels, known=[])
        self.assertNotIn("births_logged", out)
        self.assertEqual([x for x in lines() if x["model"] == "M1"], [])


if __name__ == "__main__":
    unittest.main()
