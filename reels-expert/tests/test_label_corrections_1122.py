"""COO HUD plan Task 15 (Nov 22): Sourcing -> Reels fuel bars and owner Relabel.

Vincent Nov 22: the Analyst labels Reels by itself and stays the only automatic writer; Vincent or Elle may Relabel a Reel when
it misses (an owner correction, kept apart from the Analyst's store state/reel_labels.json, wins over it, shown to the Analyst
as an example). The Analyst's cluster pick lives in state/reel_labels.json labels[<code>].cluster_guess (not a `cluster` field).
Pure: temp dirs only, never the live store."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

CORE = Path(__file__).resolve().parent.parent / "core"
sys.path.insert(0, str(CORE))

import label_corrections as LC  # noqa: E402

LIVE = {"NC9", "NC11", "NC13", "C1", "C2", "C3", "C5"}

NOV22_VIEW = {"next": [{"cluster": "NC9", "have": 1, "need": 14, "name": "bed_goodnight_pov"},
                       {"cluster": "NC11", "have": 0, "need": 14, "name": "boyfriend_friends_coming_over_girl_dresses_up_skit"},
                       {"cluster": "NC13", "have": 0, "need": 14, "name": "doorstep_cam_asks_for_hug_he_declines"}],
              "production": [{"cluster": "C1", "fresh": 29, "need": 14}, {"cluster": "C2", "fresh": 31, "need": 14},
                             {"cluster": "C3", "fresh": 27, "need": 14}, {"cluster": "C5", "fresh": 47, "need": 14}],
              "feeders": []}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = LC.STORE
        LC.STORE = Path(self.tmp.name) / "label_corrections.jsonl"

    def tearDown(self):
        LC.STORE = self.old
        self.tmp.cleanup()


class Relabel(Base):
    def test_only_vincent_or_elle(self):
        with self.assertRaises(PermissionError):
            LC.relabel("Rosie", "DfABC123", "C2", "same skit as C2", "NC9", live=LIVE)
        with self.assertRaises(PermissionError):
            LC.relabel(None, "DfABC123", "C2", "same skit as C2", "NC9", live=LIVE)

    def test_unknown_cluster_and_short_why_refused(self):
        with self.assertRaises(ValueError):
            LC.relabel("Elle", "DfABC123", "C99", "not a live one", "NC9", live=LIVE)
        with self.assertRaises(ValueError):
            LC.relabel("Elle", "DfABC123", "C2", "no", "NC9", live=LIVE)
        with self.assertRaises(ValueError):
            LC.relabel("Elle", "bad code!", "C2", "same skit", "NC9", live=LIVE)
        with self.assertRaises(ValueError):
            LC.relabel("Elle", "DfABC123", "NC9", "same as the Analyst", "NC9", live=LIVE)

    def test_never_writes_the_analysts_store(self):
        labels = Path(self.tmp.name) / "reel_labels.json"
        labels.write_text(json.dumps({"labels": {"DfABC123": {"cluster_guess": "NC9", "format": "pov_skit"}}}), encoding="utf-8")
        before = labels.read_bytes()
        LC.relabel("Elle", "DfABC123", "C2", "it is the butt-help skit", "NC9", live=LIVE)
        self.assertEqual(labels.read_bytes(), before)
        rows = [json.loads(x) for x in LC.STORE.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(rows), 1)
        self.assertEqual({k: rows[0][k] for k in ("code", "from", "to", "by", "why")},
                         {"code": "DfABC123", "from": "NC9", "to": "C2", "by": "Elle", "why": "it is the butt-help skit"})
        self.assertTrue(rows[0]["at"].endswith("Z"))


class Effective(Base):
    def test_correction_wins_and_says_who(self):
        self.assertEqual(LC.effective("DfABC123", "NC9"), {"cluster": "NC9", "by": "Analyst", "was": None})
        LC.relabel("Elle", "DfABC123", "C2", "same skit as C2", "NC9", live=LIVE)
        self.assertEqual(LC.effective("DfABC123", "NC9"), {"cluster": "C2", "by": "Elle", "was": "NC9"})

    def test_newest_correction_wins_and_analyst_reread_does_not_undo(self):
        LC.relabel("Elle", "DfABC123", "C2", "same skit as C2", "NC9", live=LIVE)
        LC.relabel("Vincent", "DfABC123", "C5", "it is the C5 hook", "C2", live=LIVE)
        self.assertEqual(LC.effective("DfABC123", "NC9")["cluster"], "C5")
        self.assertEqual(LC.effective("DfABC123", "C3"), {"cluster": "C5", "by": "Vincent", "was": "C3"})

    def test_no_analyst_label_still_takes_the_correction(self):
        LC.relabel("Elle", "DfXYZ999", "NC11", "friends coming over skit", None, live=LIVE)
        self.assertEqual(LC.effective("DfXYZ999", None), {"cluster": "NC11", "by": "Elle", "was": None})


class Examples(Base):
    def test_newest_first_capped(self):
        self.assertEqual(LC.examples(), [])
        for i in range(12):
            LC.relabel("Elle", f"DfCODE{i:03d}", "C2", f"reason number {i}", "NC9", live=LIVE)
        ex = LC.examples()
        self.assertEqual(len(ex), 10)
        self.assertEqual(ex[0], "DfCODE011: not NC9, it is C2 (reason number 11)")
        self.assertEqual(LC.examples(limit=3)[-1], "DfCODE009: not NC9, it is C2 (reason number 9)")

    def test_one_line_per_reel_newest_correction(self):
        LC.relabel("Elle", "DfABC123", "C2", "same skit as C2", "NC9", live=LIVE)
        LC.relabel("Vincent", "DfABC123", "C5", "it is the C5 hook", "C2", live=LIVE)
        self.assertEqual(LC.examples(), ["DfABC123: not C2, it is C5 (it is the C5 hook)"])


class Fuel(unittest.TestCase):
    def test_nov22_view(self):
        rows = LC.fuel(NOV22_VIEW)
        self.assertEqual([(r["cluster"], r["have"], r["need"], r["state"]) for r in rows[:3]],
                         [("NC9", 1, 14, "needs fuel now"), ("NC11", 0, 14, "needs fuel now"), ("NC13", 0, 14, "needs fuel now")])
        self.assertEqual([(r["cluster"], r["have"], r["state"], r["kind"]) for r in rows[3:]],
                         [("C1", 29, "full", "production"), ("C2", 31, "full", "production"), ("C3", 27, "full", "production"),
                          ("C5", 47, "full", "production")])
        self.assertEqual(rows[0]["kind"], "stage_a")
        self.assertEqual(rows[0]["name"], "bed goodnight POV")

    def test_low_between_need_and_one_and_a_half(self):
        rows = LC.fuel({"next": [], "production": [{"cluster": "C9", "fresh": 20, "need": 14}, {"cluster": "C8", "fresh": 3, "need": 14}]})
        self.assertEqual([(r["cluster"], r["state"]) for r in rows], [("C8", "needs fuel now"), ("C9", "low")])

    def test_empty_view(self):
        self.assertEqual(LC.fuel({}), [])
        self.assertEqual(LC.fuel(None), [])


class AnalystPrompt(Base):
    V = {"bank": [], "groups": [], "clusters": [{"id": "C2", "name": "butt help", "dna": {}}], "formats": ["pov_skit"],
         "hooks": ["question"], "sounds": ["talking"]}
    R = {"caption": "hi", "audio": "x"}

    def test_examples_in_prompt_when_corrections_exist(self):
        import reel_labels as RL
        LC.relabel("Elle", "DfABC123", "C2", "same skit as C2", "NC9", live=LIVE)
        p = RL.prompt(self.R, "hello", self.V)
        self.assertIn("DfABC123: not NC9, it is C2 (same skit as C2)", p)

    def test_prompt_unchanged_when_none(self):
        import reel_labels as RL
        p = RL.prompt(self.R, "hello", self.V)
        self.assertTrue(p.endswith('Transcript: "hello"'))
        self.assertNotIn("corrected", p.lower())


class SourcingReadsEffective(Base):
    """Every place core/sourcing.py shows or filters a Reel's cluster reads the label through effective()."""

    def test_corrected_reel_counts_in_its_new_cluster(self):
        import sourcing as SO
        old_state = SO.STATE
        SO.STATE = Path(self.tmp.name)
        try:
            (Path(self.tmp.name) / "reel_labels.json").write_text(json.dumps({"labels": {
                "DfABC123": {"cluster_guess": "NC9", "format": "pov_skit"},
                "DfOTHER1": {"cluster_guess": "NC9", "format": "pov_skit"}}}), encoding="utf-8")
            with SO._CACHE_LOCK:
                SO._CACHE.pop("labels", None)
            LC.relabel("Elle", "DfABC123", "C2", "same skit as C2", "NC9", live=LIVE)
            labs = SO._labels()
            self.assertEqual(SO._lab_key(labs["DfABC123"], "cluster"), "C2")
            self.assertEqual(SO._lab_key(labs["DfOTHER1"], "cluster"), "NC9")
            self.assertEqual(sum(1 for lab in labs.values() if SO._lab_key(lab, "cluster") == "C2"), 1)
            v = SO._lab_view(labs["DfABC123"])
            self.assertEqual((v["cluster_guess"], v["cluster_by"], v["cluster_was"]), ("C2", "Elle", "NC9"))
            self.assertEqual(SO._lab_view(labs["DfOTHER1"])["cluster_by"], "Analyst")
        finally:
            SO.STATE = old_state
            with SO._CACHE_LOCK:
                SO._CACHE.pop("labels", None)

    def test_relabel_route_refuses_rosie(self):
        import sourcing as SO
        data, code = SO.api_post("/api/sourcing/v1/relabel", {"code": "DfABC123", "cluster": "C2", "why": "same skit"}, "Rosie")
        self.assertEqual(code, 403)


if __name__ == "__main__":
    unittest.main(verbosity=2)
