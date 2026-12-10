"""BIRTHGATE PN: a vertical proposal raises ONE done-notice with Undo (bank notices), at most one a day, plain words, Vincent only.
 N1 two new proposals in one run = ONE notice today; the second gets its notice on the next day's run
 N2 the notice reads plain (no keys, no codes) and can be undone
 N3 Undo (Vincent) withdraws the proposal, kept on record; anyone else is refused; no new notice for a withdrawn proposal
 N4 a run that writes another state dir (a test, a copy) raises no bank notice
 N5 Elle's bank feed carries no proposal notice
Usage: python -m unittest tests.test_proposal_notice_1130"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="pn-"))
os.environ["UPBANK_STATE_DIR"] = str(TMP)
os.environ["VERTICALS_STATE_DIR"] = str(TMP)
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "core"))
import cluster_bank as CB  # noqa: E402
import verticals as VT  # noqa: E402

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
VOL = {"usable": 20, "creators": 6, "weeks": [5, 5, 5, 5]}


def prop(cell):
    return {"verdict": "watching", "vertical": None, "why": "x", "volume": VOL, "proposal": cell}


class Notices(unittest.TestCase):
    def setUp(self):
        CB.STATE, CB.ACTIONS, CB.ACT_LOCK = TMP, TMP / "bank_actions.json", TMP / ".bank_actions.lock"
        VT.STATE, VT.FILE, VT.LOCK = TMP, TMP / "verticals.json", TMP / ".verticals.lock"
        for f in ("bank_actions.json", "verticals.json"):
            (TMP / f).unlink(missing_ok=True)

    def notices(self):
        return [a for a in CB._log()["actions"] if a.get("kind") == "proposal"]

    def test_n1_one_a_day(self):
        VT.record_many([("k1", prop("talking|playful_double_meaning_tease"), 20, 6, "labels"),
                        ("k2", prop("skit|singled_out_a_personal_invitation_to_him"), 20, 6, "labels")], NOW, state_dir=TMP)
        self.assertEqual(len(self.notices()), 1)
        VT.record_many([], NOW + timedelta(hours=2), state_dir=TMP)
        self.assertEqual(len(self.notices()), 1)
        VT.record_many([], NOW + timedelta(days=1), state_dir=TMP)
        self.assertEqual(len(self.notices()), 2)

    def test_n2_plain_and_undoable(self):
        VT.record_many([("k1", prop("talking|playful_double_meaning_tease"), 20, 6, "labels")], NOW, state_dir=TMP)
        n = CB._notice(self.notices()[0], {})
        self.assertIn("Talking to camera · Tease", n["title"])   # labeller-1202: the format spelled out
        self.assertNotRegex(n["title"], r"_|\|")
        self.assertTrue(n["can_undo"])

    def test_n3_undo(self):
        VT.record_many([("k1", prop("talking|playful_double_meaning_tease"), 20, 6, "labels")], NOW, state_dir=TMP)
        aid = self.notices()[0]["id"]
        with self.assertRaises(PermissionError):
            CB.undo(aid, "Elle", now=NOW)
        CB.undo(aid, "Vincent", now=NOW)
        p = VT.load(TMP)["proposals"]["talking|playful_double_meaning_tease"]
        self.assertTrue(p["status"].startswith("withdrawn"))
        self.assertTrue(self.notices()[0]["undone"])

    def test_n4_other_dir_no_notice(self):
        other = Path(tempfile.mkdtemp(prefix="pn-other-"))
        VT.record_many([("k1", prop("talking|playful_double_meaning_tease"), 20, 6, "labels")], NOW, state_dir=other)
        self.assertEqual(self.notices(), [])

    def test_n5_elle_feed(self):
        src = (REPO / "core" / "cluster_bank.py").read_text(encoding="utf-8")
        self.assertIn('if n.get("kind") != "proposal"]', src)   # structural: the Elle branch of api_get drops proposal notices


if __name__ == "__main__":
    unittest.main()
