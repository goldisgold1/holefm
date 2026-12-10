"""making2-1202 C-LH04: the doctor's caption-gate re-check reads real Reels (the Higgsfield step's render records), not the code
file. Pure: records are passed in; nothing live is read or written.
Run: sudo -u admin env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest tests.test_caption_gate_read_1203"""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import caption_gate_read as CG  # noqa: E402

NOW = datetime(2026, 12, 3, 1, 0, tzinfo=timezone.utc)


def rec(status="attached", cleaned=True, at="2026-11-30T10:00:00Z", msg="", left=None):
    r = {"status": status, "prepared_at": at, "message": msg, "source": {"captions_removed": cleaned}}
    if status == "attached":
        r["result"] = {"at": at, "kind": "attached"}
    if left is not None:
        r["captions_left"] = left
    return r


class Read(unittest.TestCase):
    def test_a_cleaned_reel_attached_and_none_parked_is_ok(self):
        r = CG.read(NOW, records={"j1|EC1": rec(), "j2|EC2": rec(cleaned=False)})
        self.assertIs(r["ok"], True, r)
        self.assertEqual(r["cleaned_attached"], 1)
        self.assertEqual(r["newest"]["key"], "j1|EC1")

    def test_a_reel_parked_on_its_captions_is_not_ok(self):
        r = CG.read(NOW, records={"j1|EC1": rec(), "j3|EC3": rec(status="awaiting_source", at="2026-12-02T10:00:00Z",
                                                                  msg="captions still readable after inpaint")})
        self.assertIs(r["ok"], False, r)
        self.assertEqual(r["parked"], ["j3|EC3"])

    def test_no_cleaned_reel_in_the_window_is_not_read_never_green(self):
        r = CG.read(NOW, records={"j1|EC1": rec(at="2026-11-01T10:00:00Z"), "j2|EC2": rec(cleaned=False)})
        self.assertIsNone(r["ok"], r)
        self.assertIn("no Reel", r["why"])

    def test_leftovers_recorded_for_qa_still_count_as_passed_on(self):
        r = CG.read(NOW, records={"j1|EC1": rec(left=["SUB"])})
        self.assertIs(r["ok"], True)
        self.assertEqual(r["with_leftovers"], 1)

    def test_unreadable_store_is_not_read(self):
        self.assertIsNone(CG.read(NOW, records=None, path=Path("/nonexistent/higgsfield_step.json"))["ok"])


if __name__ == "__main__":
    unittest.main()
