"""BIRTHGATE CD (R-DESIRE-LABEL): carousel labels carry a desire; the old ones get it only from cap the Reel labels left.
 D1 a new label keeps a bank key as its desire; anything else becomes "" (never invented)
 D2 the one label call asks for it: the schema's desire enum = the bank keys + "none", the prompt lists the bank (no extra call)
 D3 backfill: switch off (default) = nothing, no read
 D4 backfill (4a, Vincent Dec 1 2026; was "Reel labels first"): the Reel labels working / capped / failing / no fresh run no
    longer stop it; its own share per hour does (tests/test_smallfix_b_1201 A)
 D6 the CLI `backfill` (the timer path) runs the same backfill_desire with its own max
 D5 backfill: Reel labels idle = old labels without a desire are re-read with desire_only: ONLY the desire changes on the label,
    the shared cap is respected (cap reached = no read)
Usage: python -m unittest tests.test_carousel_desire_1130"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="cd-"))
os.environ["CL_STATE_DIR"] = str(TMP)
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "core"))
import carousel_labels as CL  # noqa: E402
import upstream_switches as US  # noqa: E402

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
BANK = [{"key": "singled_out_a_personal_invitation_to_him", "label": "Singled out"}, {"key": "playful_double_meaning_tease", "label": "Tease"}]
V = {"clusters": [], "bank": BANK}
RAW = {"format": "mirror_selfies", "cluster_guess": "new", "cluster_fits": [], "confidence": 0.5, "slides_seen": [], "on_slide_text": [],
       "us_cues": [], "new_pattern": {"name": "n", "key": "k", "situation": "s", "central_action": "a", "format": "mirror_selfies"}}


class NewLabels(unittest.TestCase):
    def test_d1_clean(self):
        self.assertEqual(CL.clean({**RAW, "desire": "playful_double_meaning_tease"}, V)["desire"], "playful_double_meaning_tease")
        self.assertEqual(CL.clean({**RAW, "desire": "made_up_feeling"}, V)["desire"], "")
        self.assertEqual(CL.clean(dict(RAW), V)["desire"], "")

    def test_d2_one_call_asks(self):
        sch = CL.schema(V)
        self.assertEqual(sch["properties"]["desire"]["enum"], [b["key"] for b in BANK] + ["none"])   # enum-1201: Google refuses an empty entry (400), "none" is read back as no desire
        p = CL.prompt({"caption": "x"}, V, 3)
        self.assertIn("singled_out_a_personal_invitation_to_him", p)
        self.assertIn("desire", p)


class Backfill(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.saved = (CL.label_one, CL._settings, CL._reel_spend, CL._registry, US.on, CL.slide_paths)
        self.rl_load = CL.RL.load
        CL.RL.load = lambda: {"spend": {}, "count": {}, "runs": []}   # 4a: never the live Reel label state (the outage check reads it)
        CL.label_one = lambda code, p, paths, s, v: self.calls.append(code) or {**CL.clean({**RAW, "format": "photo_dump", "desire": BANK[0]["key"]}, V),
                                                                                  "cost_usd": 0.002, "at": "x"}
        CL._settings = lambda: {"label_spend_cap_usd_day": 1.0, "label_max_per_day": 200, "label_max_per_run": 10, "label_max_age_days": 30}
        CL._registry = lambda: {"clusters": {}}
        CL._reel_spend = lambda now: (0.5, 10)
        CL.slide_paths = lambda code, media: [(1, "/dev/null")]
        old = {"v": CL.LABEL_V, "format": "mirror_selfies", "cluster_guess": "CC2", "cluster_fits": [{"id": "CC2", "fit": 80}], "at": "old"}
        (TMP / "carousel_labels.json").write_text(json.dumps({"labels": {"A1": dict(old), "A2": {**old, "desire": ""}}, "spend": {}, "count": {}}))
        self.posts = {"A1": {"kind": "carousel", "creator": "x", "posted_at": "2026-11-01T00:00:00Z"},
                      "A2": {"kind": "carousel", "creator": "x", "posted_at": "2026-11-01T00:00:00Z"}}

    def tearDown(self):
        CL.label_one, CL._settings, CL._reel_spend, CL._registry, US.on, CL.slide_paths = self.saved
        CL.RL.load = self.rl_load

    def _reel(self, **run):
        CL.RL.load = lambda: {"spend": {}, "count": {}, "runs": [{"at": (NOW - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                                                  "labeled": 0, "errors": 0, "skipped": None, **run}]}   # 4a: only its outage check reads them

    def _on(self, val):
        real = self.saved[4]
        US.on = lambda name, *a, **k: val if name == "carousel_desire_backfill" else real(name, *a, **k)

    def _run(self):
        return CL.backfill_desire(max_n=5, now=NOW, log=lambda *a: None, posts=self.posts, media={}, live=set(), queued=set())

    def test_d3_off_by_default(self):
        self._reel()
        self.assertEqual(US.GATES["carousel_desire_backfill"], (None, None))   # switch only: no rule turns it on by itself
        self._on(False)   # the off state itself (the live switch may be on by the owner's word)
        self.assertEqual(self._run(), {"off": True})
        self.assertEqual(self.calls, [])

    def test_d4_reel_labels_busy_no_longer_stop_it(self):   # 4a (Vincent Dec 1 2026): was test_d4_reel_labels_first
        self._on(True)
        self._reel(labeled=3)
        out = self._run()
        self.assertEqual(self.calls, ["A1"], out)

    def test_d5_idle_desire_only_and_cap(self):
        self._on(True)
        self._reel()
        out = self._run()
        self.assertEqual(self.calls, ["A1"], out)   # A2 already carries a desire key
        lab = CL.load()["labels"]["A1"]
        self.assertEqual(lab["desire"], BANK[0]["key"])
        self.assertEqual((lab["format"], lab["cluster_guess"], lab["at"]), ("mirror_selfies", "CC2", "old"))   # nothing else changed
        (TMP / "carousel_labels.json").write_text(json.dumps({"labels": {"A3": {"v": CL.LABEL_V, "format": "x", "cluster_guess": "new"}},
                                                              "spend": {}, "count": {}}))
        self.posts["A3"] = dict(self.posts["A1"])
        CL._reel_spend = lambda now: (1.0, 10)   # the shared $1 is used up
        self._run()
        self.assertEqual(self.calls, ["A1"])


class Cli(unittest.TestCase):
    def test_d6_cli_backfill(self):
        seen = []
        saved = CL.backfill_desire
        CL.backfill_desire = lambda max_n=10, **k: seen.append(max_n) or {"off": True}
        try:
            self.assertEqual(CL.main(["backfill", "--max", "7"]), 0)
        finally:
            CL.backfill_desire = saved
        self.assertEqual(seen, [7])


if __name__ == "__main__":
    unittest.main()
