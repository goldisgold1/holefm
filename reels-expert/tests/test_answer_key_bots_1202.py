"""sourcing2-1202 C-SL19 (decision A34, Dec 2): writes whose request id carries a bot name (market-, gold-, grok-) are bot writes and
never count as Vincent's or Elle's labels in any answer-key reader: his gold rows (positioning_gold), his look labels (looks), the
persona exam and the label key share one definition (core/answer_key). Stubs only; nothing live is read or written."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import answer_key as AK  # noqa: E402
import positioning_gold as PG  # noqa: E402
import looks as LK  # noqa: E402


class OneDefinition(unittest.TestCase):
    def test_bot_ids(self):
        for rid in ("market-card-1", "gold-2026-11-x", "grok-p-9"):
            self.assertTrue(AK.bot_write({"request_id": rid, "by": "mcp:Vincent"}))
        for row in ({"request_id": "", "by": "Vincent"}, {"by": "owner Sept research"}, {}, None):
            self.assertFalse(AK.bot_write(row))

    def test_other_readers_use_it(self):
        import persona_exam as PE
        self.assertEqual(tuple(PE.BOT_PREFIXES), tuple(AK.BOT_PREFIXES))


class GoldRows(unittest.TestCase):
    CARD = {"v": 2, "persona": {"value": "everyday"}}

    def test_a_bot_row_is_not_his_label_in_field_scores(self):
        gold = {"a": {"persona": "everyday"}, "b": {"persona": "glamour", "request_id": "market-x", "by": "mcp:Vincent"}}
        out = PG.field_scores_pure(gold, {"a": self.CARD, "b": self.CARD}, book={}, min_items=1)
        self.assertEqual(out["persona"]["n"], 1)
        self.assertEqual(out["persona"]["agree"], 1)

    def test_a_bot_row_is_not_his_label_in_the_monthly_check(self):
        gold = {"a": {"persona": "everyday"}, "b": {"persona": "glamour", "request_id": "gold-2026-11-b"}}
        out = PG.agreement_pure(gold, {"a": {"persona": "everyday"}, "b": {"persona": "everyday"}})
        self.assertEqual(out["n"], 1)
        self.assertEqual(out["persona_pct"], 100)


class LookLabels(unittest.TestCase):
    def test_a_bot_look_label_never_wins(self):
        labels = {"anna": {"ethnic": "latina", "by": "Vincent"}, "bea": {"ethnic": "latina", "by": "mcp:Vincent", "request_id": "grok-1"}}
        with mock.patch.object(LK, "_read", side_effect=lambda p, d: labels if str(p).endswith("look_labels.json") else d):
            got = LK.look_labels()
        self.assertEqual(set(got), {"anna"})


if __name__ == "__main__":
    unittest.main()
