"""poscards-1122 Task 1: the positioning codebook (core/positioning_codebook.py + state/positioning_codebook.json).
Pure: reads the codebook seed file only; the cluster bank is handed in. Vincent Nov 22 dropped the two age-shaped
personas ("College-coded lifestyle", "Age-positive / mature-coded"): 15 personas + Unclear = 16."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import positioning_codebook as PC  # noqa: E402



def _gold_n(key):
    import json, collections
    try: rows = json.load(open("state/positioning_gold.json")).get("creators") or {}
    except Exception: return 2
    rows = rows.values() if isinstance(rows, dict) else rows
    return sum(1 for r in rows if isinstance(r, dict) and ((r.get("persona") or {}).get("value") if isinstance(r.get("persona"), dict) else r.get("persona")) == key)

class Codebook(unittest.TestCase):
    def setUp(self): self.b = PC.load()

    def test_fifteen_personas_plus_unclear(self):
        self.assertEqual(len(PC.values(self.b, "persona")), 16)
        self.assertIn("unclear", PC.values(self.b, "persona"))
        self.assertFalse({"college", "college_coded", "mature", "age_positive"} & PC.values(self.b, "persona"))

    def test_every_value_has_definition_must_see_never_two_examples(self):
        for k, v in self.b["dims"]["persona"]["values"].items():
            if k == "unclear": continue
            self.assertTrue(v["definition"] and v["must_see"] and v["never"], k)
            # 2 examples, or every real creator the gold set has when it has fewer (Sept research: 1 for 5 personas)
            need = min(2, max(1, _gold_n(k)))
            self.assertGreaterEqual(len(v["examples"]), need, k)

    def test_off_codebook_value_refused(self):
        with self.assertRaises(PC.Refused): PC.check_value(self.b, "persona", "baddie")
        with self.assertRaises(PC.Refused): PC.check_value(self.b, "persona", "college")
        self.assertEqual(PC.check_value(self.b, "build", "Curvy"), "curvy")

    def test_always_allowed(self):
        for dim, v in PC.ALWAYS.items(): self.assertEqual(PC.check_value(self.b, dim, v), v)

    def test_banned_words(self):
        self.assertTrue(PC.banned("soft Asian face")); self.assertTrue(PC.banned("looks mid 20s"))
        self.assertEqual(PC.banned("long black hair, black dress"), [])

    def test_no_ethnicity_or_age_dimension(self):
        self.assertFalse({"ethnicity", "race", "age", "age_look", "nationality"} & set(self.b["dims"]))

    def test_format_is_not_a_cluster(self):
        for f in ("thirst trap", "talking_head", "pov_skit", "talking_to_camera"): self.assertTrue(PC.is_format(f))

    def test_rules_exact(self):
        r = self.b["rules"]
        self.assertEqual((r["persona_min_cites"], r["persona_min_surfaces"], r["face_min_frames"], r["build_min_frames"], r["cluster_min_reels"], r["cluster_max"], r["gold_min_agree_pct"], r["provisional_days"]), (3, 2, 3, 2, 3, 3, 80, 30))

    def test_md_lists_every_value_and_no_banned_dimension(self):
        md = PC.render_md(self.b, {"C5": {"name": "x", "dna": {"situation": "s", "central_action": "a"}, "guardrail": "", "state": "live"}})
        for v in self.b["dims"]["persona"]["values"].values(): self.assertIn(v["label"], md)
        self.assertIn("C5", md)
        self.assertNotIn("brand core", md.lower())   # Task 16: no Brand Core level in the codebook


if __name__ == "__main__":
    unittest.main()
