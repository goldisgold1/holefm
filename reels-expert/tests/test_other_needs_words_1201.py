"""other-1201 (Vincent Dec 1: "Yes, require it"): a Reel Reject with only "Other" and no words is refused, on the server too.
Pure: review_queue is stubbed, nothing is written."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import review_cache as RC  # noqa: E402
import review_queue as RQ  # noqa: E402


class OtherNeedsWords(unittest.TestCase):
    def post(self, **b):
        calls = []
        with mock.patch.object(RQ, "reject_reel", lambda *a, **k: (calls.append(a), {"ok": True, "rv_id": a[1]})[1]), \
                mock.patch.object(RC, "_item", lambda *a, **k: None):
            try:
                out = RC.api_post("Elle", {"tab": "production", "action": "reject", "rv_id": "RV1", "ec_id": "EC1", **b})
            except Exception as exc:  # noqa: BLE001  whatever runs after the decision is not this test's subject
                out = ({"after": type(exc).__name__}, 0)
        return out, calls

    def test_other_alone_is_refused_and_nothing_is_rejected(self):
        (r, code), calls = self.post(reasons=["other"], note="   ")
        self.assertEqual(code, 409)
        self.assertEqual(r.get("error"), "Write a few words for Other.")
        self.assertEqual(calls, [])

    def test_other_with_words_goes_through(self):
        _, calls = self.post(reasons=["other"], note="mirror shows black hair")
        self.assertEqual(len(calls), 1)

    def test_other_with_a_reason_chip_goes_through(self):
        _, calls = self.post(reasons=["other"], note="", tags=["Background moves"])
        self.assertEqual(len(calls), 1)

    def test_a_named_reason_needs_no_words(self):
        _, calls = self.post(reasons=["face"], note="")
        self.assertEqual(len(calls), 1)
        _, calls = self.post(reasons=["other", "motion"], note="")
        self.assertEqual(len(calls), 1)

    def test_the_dialog_has_the_same_rule_and_words(self):
        js = (ROOT / "dashboard" / "assets" / "hole" / "hf-coo-review.js").read_text(encoding="utf-8")
        self.assertIn("Write a few words for Other.", js)


if __name__ == "__main__":
    unittest.main()
