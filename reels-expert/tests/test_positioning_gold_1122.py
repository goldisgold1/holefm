"""poscards-1122 Task 9: gold set + the monthly blind check (core/positioning_gold.py).
Pure: no live store is read; file tests use a temp dir (POSITIONING_GOLD env)."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import positioning_codebook as PC  # noqa: E402
import positioning_gold as PG  # noqa: E402

G = {"creators": {f"h{i}": {"persona": "everyday", "face": "soft", "build": "slim", "clusters": ["C5"] if i < 6 else []} for i in range(12)}}
rd = lambda p="everyday", f="soft", b="slim", cl=("C5",): {"persona": p, "face": f, "build": b, "clusters": list(cl)}  # noqa: E731


class Gold(unittest.TestCase):
    def test_sample_is_ten_deterministic_and_only_ready_creators(self):
        ready = {f"h{i}" for i in range(11)}
        a, b = PG.sample_pure(G, ready, "2026-12"), PG.sample_pure(G, ready, "2026-12")
        self.assertEqual(a, b); self.assertEqual(len(a), 10); self.assertTrue(set(a) <= ready)
        self.assertNotEqual(a, PG.sample_pure(G, ready, "2027-01"))

    def test_eighty_percent_passes_seventy_fails(self):
        reads = {f"h{i}": rd() for i in range(8)}; reads.update({"h8": rd(p="glamour"), "h9": rd(p="glamour")})
        self.assertTrue(PG.agreement_pure(G["creators"], reads)["pass"])
        reads["h7"] = rd(p="glamour")
        r = PG.agreement_pure(G["creators"], reads); self.assertEqual((r["persona_pct"], r["pass"]), (70, False))

    def test_face_needs_face_and_build(self):
        reads = {f"h{i}": rd(b="curvy" if i < 3 else "slim") for i in range(10)}
        self.assertEqual(PG.agreement_pure(G["creators"], reads)["face_pct"], 70)

    def test_under_ten_reads_is_no_verdict(self):
        self.assertIsNone(PG.agreement_pure(G["creators"], {f"h{i}": rd() for i in range(9)})["pass"])

    def test_cluster_pct_none_under_five_gold_rows_with_clusters(self):
        reads = {f"h{i}": rd() for i in range(6, 12)}; reads.update({f"h{i}": rd() for i in range(4)})
        self.assertIsNone(PG.agreement_pure(G["creators"], reads)["cluster_pct"])

    def test_import_reports_unmapped_never_guesses(self):
        out = PG.import_rows_pure([{"handle": "@amy", "persona_label_sheet": "Baddie"}, {"handle": "@bea", "persona_label_sheet": "Goth / alternative"}], PC.load())
        self.assertEqual(out["unmapped"], [{"handle": "@amy", "persona_label_sheet": "Baddie"}]); self.assertEqual(out["creators"]["bea"]["persona"], "goth_alt")

    def test_gate_closes_on_a_failed_month_and_reopens(self):
        self.assertFalse(PG.gate_pure({"2026-12": {"pass": False}})["counting"])
        self.assertTrue(PG.gate_pure({"2026-12": {"pass": False}, "2027-01": {"pass": True}})["counting"])
        self.assertTrue(PG.gate_pure({})["counting"])


class GoldExtra(unittest.TestCase):
    """Vincent Nov 22: the two age-shaped personas are dropped; their gold rows import as unmapped, never forced."""
    def test_dropped_age_personas_are_unmapped(self):
        rows = [{"handle": "@c1", "persona_label_sheet": "College-coded lifestyle"},
                {"handle": "@m1", "persona_label_sheet": "Age-positive lifestyle"},
                {"handle": "@e1", "persona_label_sheet": "Everyday / girl-next-door", "face": "Soft", "build": "nonsense"}]
        out = PG.import_rows_pure(rows, PC.load())
        self.assertEqual([u["handle"] for u in out["unmapped"] if "dim" not in u], ["@c1", "@m1"])
        self.assertNotIn("c1", out["creators"]); self.assertNotIn("m1", out["creators"])
        e = out["creators"]["e1"]
        self.assertEqual((e["persona"], e["face"], e["build"], e["chest"]), ("everyday", "soft", "cant_tell", "cant_tell"))
        self.assertIn({"handle": "@e1", "dim": "build", "value": "nonsense"}, out["unmapped"])

    def test_banned_words_never_stored_in_notes(self):
        out = PG.import_rows_pure([{"handle": "@e1", "persona_label_sheet": "Everyday / girl-next-door", "notes": "Asian-presenting, mid 20s"}], PC.load())
        self.assertEqual(out["creators"]["e1"]["notes"], "")

    def test_face_skipped_when_gold_has_no_face(self):
        gold = {f"h{i}": {"persona": "everyday", "face": "cant_tell", "build": "cant_tell", "clusters": []} for i in range(10)}
        r = PG.agreement_pure(gold, {f"h{i}": rd() for i in range(10)})
        self.assertEqual((r["n"], r["persona_pct"], r["face_pct"], r["cluster_pct"], r["pass"]), (10, 100, None, None, True))

    def test_sample_prefers_creators_not_sampled_last_two_months(self):
        gold = {"creators": G["creators"], "reads": {"2026-11": {f"h{i}": {} for i in range(8)}}}
        s = PG.sample_pure(gold, set(G["creators"]), "2026-12", n=4)
        self.assertEqual(set(s), {"h8", "h9", "h10", "h11"})
        self.assertEqual(len(PG.sample_pure(gold, {"h1", "h2"}, "2026-12")), 2)   # fewer than 10: what exists

    def test_due_items_from_the_first_of_the_month(self):
        gold = {"creators": G["creators"], "reads": {"2026-12": {"h0": {}}}}
        items = PG.due_pure(gold, {f"h{i}" for i in range(10)}, datetime(2026, 12, 1, 0, 5, tzinfo=timezone.utc))
        keys = [i["key"] for i in items]
        self.assertEqual(len(keys), 9)   # 10 sampled, one already read
        self.assertTrue(all(k.startswith("market:gold:2026-12:") for k in keys))

    def test_read_save_stores_in_gold_file_and_checks(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "positioning_gold.json"
            p.write_text(json.dumps({"schema": "positioning-gold.v1", "creators": G["creators"]}), encoding="utf-8")
            os.environ["POSITIONING_GOLD"] = str(p)
            try:
                with self.assertRaises(PC.Refused):
                    PG.read_save("h0", rd(), "market", "market-x1")
                with self.assertRaises(PC.Refused):
                    PG.read_save("h0", rd(p="baddie"), "market", "gold-x1")
                with self.assertRaises(PC.Refused):
                    PG.read_save("zz", rd(), "market", "gold-x1")
                now = datetime(2026, 12, 3, tzinfo=timezone.utc)
                for i in range(10):
                    PG.read_save(f"@h{i}", rd(), "market", f"gold-2026-12-h{i}", now=now)
                g = json.loads(p.read_text(encoding="utf-8"))
                self.assertEqual(len(g["reads"]["2026-12"]), 10)
                self.assertTrue(g["checks"]["2026-12"]["pass"])
                self.assertTrue(PG.gate()["counting"])
            finally:
                os.environ.pop("POSITIONING_GOLD", None)

    def test_blind_pack_drops_card_gold_and_old_read(self):
        p = PG.blind_pure({"handle": "@a", "recent": [], "card": {"persona": "x"}, "gold": {}, "read": {}, "old_read": {}})
        self.assertEqual(set(p), {"handle", "recent"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
