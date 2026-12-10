"""fix1201 LEAK: the 1080p upscale (paid, WaveSpeed) must skip a Reel whose latest person decision is a reject.

Measured Dec 1: 27 Reels Elle or Vincent rejected carry an upscale record (state/rv_upscale.json); all 27 were upscaled BEFORE the
reject (the upscale runs first). The gap this closes: candidates() skipped only QA "failed", so a Reel rejected before its upscale
(e.g. while the provider was out of credits, or a new render on a rejected card) would still be paid for.
 U1 a rejected Reel is not a candidate (the decision comes from core/machine_review.person_decision: no second store)
 U2 approved, sent back and undecided Reels still are
 U3 only the exact file a person rejected: a new render on a rejected Reel is "new, look again" in Review and needs its 1080p;
    a generic id ("RV1") shared by many cards counts only for the rejected card's file
 U4 an unreadable decision keeps the old behaviour (the Reel stays a candidate)
Temp state only; the Reel cards and the decisions are fakes; nothing reaches WaveSpeed.
Usage (repo root): .venv/bin/python -m unittest tests.test_rv_upscale_reject_1201 -v"""
import sys
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import machine_review as MR  # noqa: E402
import rv_upscale as RU  # noqa: E402

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
DONE = (NOW - timedelta(hours=2)).isoformat()


def card(ec, rv, out):
    return {"id": ec, "variants": [{"id": rv, "output": out, "qa_status": "passed", "completed_at": DONE}]}


CARDS = [card("EC-R", "EC-R-RV1", "/o/r.mp4"), card("EC-A", "EC-A-RV1", "/o/a.mp4"), card("EC-S", "EC-S-RV1", "/o/s.mp4"),
         card("EC-N", "EC-N-RV1", "/o/n.mp4"), card("EC-G1", "RV1", "/o/g1.mp4"), card("EC-G2", "RV1", "/o/g2.mp4"),
         card("EC-RN", "EC-RN-RV1", "/o/rn-new-render.mp4")]
DECISIONS = {"EC-R-RV1": ("rejected", "/o/r.mp4"), "EC-A-RV1": ("approved", "/o/a.mp4"), "EC-S-RV1": ("fix", "/o/s.mp4"),
             "RV1": ("rejected", "/o/g1.mp4"), "EC-RN-RV1": ("rejected", "/o/rn-old-render.mp4")}


def person_decision(kind, rv, file_ref):
    d = DECISIONS.get(rv)
    if not d:
        return None
    return {"decision": d[0], "by": "Elle", "at": "2026-12-01T10:00:00Z", "same_file": str(file_ref) == d[1]}


class U(unittest.TestCase):
    def setUp(self):
        rw = types.SimpleNamespace(_read=lambda: {"cards": CARDS}, _publication_index=lambda: {})
        self.p = [mock.patch.dict(sys.modules, {"reel_workspace": rw}),
                  mock.patch.object(MR, "person_decision", person_decision)]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def ids(self):
        return [(c["ec_id"], c["rv_id"]) for c in RU.candidates(NOW)]

    def test_rejected_is_skipped_others_stay(self):
        got = self.ids()
        self.assertNotIn(("EC-R", "EC-R-RV1"), got, "the file a person rejected")
        self.assertIn(("EC-RN", "EC-RN-RV1"), got, "a new render after the reject is looked at again: it needs its 1080p")
        for want in (("EC-A", "EC-A-RV1"), ("EC-S", "EC-S-RV1"), ("EC-N", "EC-N-RV1")):
            self.assertIn(want, got)

    def test_a_generic_id_counts_only_for_the_rejected_file(self):
        got = self.ids()
        self.assertNotIn(("EC-G1", "RV1"), got)
        self.assertIn(("EC-G2", "RV1"), got, "another card's RV1 is not that reject")

    def test_an_unreadable_decision_keeps_the_old_behaviour(self):
        with mock.patch.object(MR, "person_decision", lambda *a: 1 / 0):
            got = self.ids()
        self.assertEqual(len(got), 7)


if __name__ == "__main__":
    unittest.main()
