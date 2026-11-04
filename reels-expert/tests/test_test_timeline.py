import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import test_timeline as TL  # noqa: E402


class TestTimelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._path = TL.PATH
        TL.PATH = Path(self.tmp.name) / "test_timeline.json"
        TL._accounts = lambda: {"acct1": "@one"}

    def tearDown(self):
        TL.PATH = self._path
        self.tmp.cleanup()

    def test_posted_test_uses_real_clock_and_48h_decision(self):
        t = {"id": "camp_x", "handle": "@one", "stage": "stage_a", "start": "2026-10-10", "first_published_at": "2026-10-11T10:00:00Z",
             "published": 6, "total": 6, "posts": [{"published_at": "2026-10-11T10:00:00Z"}, {"published_at": "2026-10-12T18:00:00Z"}]}
        it = TL.view(tests=[t], today=date(2026, 10, 13))["items"][0]
        self.assertFalse(it["projected"])
        self.assertEqual(it["last_post"][:16], "2026-10-12T18:00")
        self.assertEqual(it["decide_at"][:16], "2026-10-14T18:00")   # 48 h after the LAST Reel
        self.assertEqual([s["kind"] for s in it["segments"]], ["prep", "posting", "read"])

    def test_plan_is_pencil_with_revision_and_idempotent_request(self):
        r = TL.apply("add", patch={"title": "Next", "profile_id": "acct1", "stage": "stage_a", "start": "2026-11-02"}, request_id="r1", by="t")
        self.assertEqual(r["plan"]["account"], "@one")
        self.assertTrue(TL.apply("add", patch={"title": "Next", "profile_id": "acct1", "stage": "stage_a", "start": "2026-11-02"}, request_id="r1", by="t")["replayed"])
        with self.assertRaises(TL.TimelineError):
            TL.apply("update", plan_id=r["plan"]["id"], patch={"start": "2026-11-03"}, expected_revision=0, request_id="r2")
        TL.apply("update", plan_id=r["plan"]["id"], patch={"start": "2026-11-03"}, expected_revision=1, request_id="r3")
        items = TL.view(tests=[])["items"]
        self.assertEqual(items[0]["start"][:10], "2026-11-03")
        TL.apply("cancel", plan_id=r["plan"]["id"], request_id="r4")
        self.assertEqual(TL.view(tests=[])["items"], [])

    def test_plan_for_live_test_moves_only_projected_start(self):
        TL.apply("add", patch={"test_id": "camp_y", "start": "2026-11-05"}, request_id="p1")
        t = {"id": "camp_y", "stage": "stage_a", "start": "2026-10-20", "total": 6, "published": 0, "posts": []}
        it = TL.view(tests=[t])["items"][0]
        self.assertTrue(it["projected"])
        self.assertEqual(it["start"][:10], "2026-11-05")
        self.assertEqual(len(TL.view(tests=[t])["items"]), 1)   # the linked plan does not show twice

    def test_phase_lengths_are_pencilled_and_bounded(self):
        # owner 2026-10-20: drag or right-click to set prep / posting / read lengths
        r = TL.apply("add", patch={"title": "P", "start": "2026-11-02", "prep_days": 3, "post_days": 2, "read_hours": 96}, request_id="d1")
        it = TL.view(tests=[])["items"][0]
        self.assertEqual([s["end"][:13] for s in it["segments"]], ["2026-11-05T12", "2026-11-07T12", "2026-11-11T12"])
        self.assertTrue(it["durations"]["custom"])
        with self.assertRaises(TL.TimelineError):
            TL.apply("update", plan_id=r["plan"]["id"], patch={"read_hours": 10}, request_id="d2")
        TL.apply("update", plan_id=r["plan"]["id"], patch={"prep_days": None, "post_days": None, "read_hours": None}, request_id="d3")
        self.assertFalse(TL.view(tests=[])["items"][0]["durations"]["custom"])
        # a not-yet-posted Test takes the lengths from its plan
        TL.apply("add", patch={"test_id": "camp_z", "start": "2026-11-10", "prep_days": 1, "post_days": 3}, request_id="d4")
        t = {"id": "camp_z", "stage": "stage_a", "start": "2026-10-20", "total": 6, "published": 0, "posts": []}
        it = next(i for i in TL.view(tests=[t])["items"] if i["id"] == "camp_z")
        self.assertEqual(it["first_post"][:10], "2026-11-11")
        self.assertEqual(it["last_post"][:10], "2026-11-14")
        self.assertEqual(it["decide_at"][:10], "2026-11-16")   # default read 48 h (was 72 h)


if __name__ == "__main__":
    unittest.main()
