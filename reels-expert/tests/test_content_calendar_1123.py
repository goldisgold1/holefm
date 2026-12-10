"""content-1123: Content calendar read model, move / cancel rules and thumbnails (stubs + temp state only, never live data)."""
import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import content_calendar as CC  # noqa: E402
import post_switch as PS  # noqa: E402

NOW = datetime(2026, 11, 23, 15, 0, tzinfo=timezone.utc)   # Mon 10:00 New York
MON = date(2026, 11, 23)


def iso(t):
    return t.isoformat()


class Stores:
    def __init__(self, reels, cars=None):
        self.reels = {"posts": reels}
        self.cars = {"posts": cars or [], "config": {"min_gap_min": 20}}


class Base(unittest.TestCase):
    def setUp(self):
        t = Path(tempfile.mkdtemp())
        CC.LOG, CC.THUMBS, CC.THUMB_LOCK, CC.STATE = t / "log.json", t / "thumbs", t / ".tl", t
        PS.FILE, PS.LOCKF = t / "ps.json", t / ".pl"
        self.saved = []
        self.orig = (CC._rp, CC._cp, CC._labels, CC._views_by_url, CC._planned)
        CC._labels = lambda: {"ig1": "@one"}
        CC._views_by_url = lambda: {"https://ig/p1": 1234}
        CC._planned = lambda monday, now, have, labels: []

    def tearDown(self):
        CC._rp, CC._cp, CC._labels, CC._views_by_url, CC._planned = self.orig

    def use(self, st: Stores):
        test = self

        class RP:
            @staticmethod
            def _read():
                return st.reels

            @staticmethod
            def _set_post(rid, **kw):
                test.saved.append(("reel", rid, kw))
                next(p for p in st.reels["posts"] if p["request_id"] == rid).update(kw)

        class CP:
            @staticmethod
            def _read():
                return st.cars

            @staticmethod
            def _save(rid, **kw):
                test.saved.append(("car", rid, kw))
                next(p for p in st.cars["posts"] if p["request_id"] == rid).update(kw)

        CC._rp, CC._cp = (lambda: RP), (lambda: CP)


def reel(rid, at, status="queued", acct="ig1", **kw):
    return {"request_id": rid, "profile_id": acct, "status": status, "scheduled_for": iso(at), **kw}


class Week(Base):
    def test_lanes_states_and_locks(self):
        self.use(Stores([
            reel("past", NOW - timedelta(hours=3), status="published", post_url="https://ig/p1", published_at=iso(NOW - timedelta(hours=3))),
            reel("q", NOW + timedelta(hours=5)),
            reel("z", NOW + timedelta(hours=8), status="scheduled"),
            reel("s", NOW + timedelta(hours=2), kind="bonus", content_type="story"),
            reel("x", NOW + timedelta(hours=3), status="cancelled")]))
        w = CC.week(MON, NOW)
        r = {b["id"]: b for b in w["lanes"]["reels"]}
        self.assertEqual(set(r), {"reel:past", "reel:q", "reel:z"})
        self.assertTrue(r["reel:past"]["locked"])
        self.assertEqual(r["reel:past"]["views"], 1234)
        self.assertEqual((r["reel:q"]["movable"], r["reel:q"]["cancelable"]), (True, True))
        self.assertEqual((r["reel:z"]["state"], r["reel:z"]["movable"], r["reel:z"]["cancelable"]), ("at_zernio", False, True))
        self.assertEqual([b["id"] for b in w["lanes"]["stories"]], ["bonus:s"])
        self.assertTrue(r["reel:q"]["thumb"].startswith("/api/content/v1/thumb?id=reel:q"))
        self.assertEqual(len(w["days"]), 7)

    def test_gap_day_without_reel(self):
        self.use(Stores([reel("q", NOW + timedelta(hours=5))]))
        g = CC.week(MON, NOW)["gaps"]
        self.assertEqual(g["2026-11-23"], [])
        self.assertEqual(g["2026-11-24"], ["reels"])


class Move(Base):
    def test_move_ok_and_logged(self):
        st = Stores([reel("q", NOW + timedelta(hours=5))])
        self.use(st)
        out, code = CC.act("Elle", {"do": "move", "id": "reel:q", "at": iso(NOW + timedelta(days=1))}, NOW)
        self.assertEqual(code, 200, out)
        self.assertEqual(self.saved[0][2]["moved_from"], iso(NOW + timedelta(hours=5)))
        self.assertEqual(json.loads(CC.LOG.read_text())["log"][-1]["by"], "Elle")

    def test_too_close_refused(self):
        st = Stores([reel("q", NOW + timedelta(hours=5)), reel("o", NOW + timedelta(days=1), status="queued")])
        self.use(st)
        out, code = CC.act("Elle", {"do": "move", "id": "reel:q", "at": iso(NOW + timedelta(days=1, minutes=10))}, NOW)
        self.assertEqual(code, 400)
        self.assertIn("Too close", out["error"])
        self.assertEqual(self.saved, [])

    def test_past_and_far_refused(self):
        self.use(Stores([reel("q", NOW + timedelta(hours=5))]))
        self.assertEqual(CC.act("Elle", {"do": "move", "id": "reel:q", "at": iso(NOW - timedelta(hours=1))}, NOW)[1], 400)
        self.assertEqual(CC.act("Elle", {"do": "move", "id": "reel:q", "at": iso(NOW + timedelta(days=15))}, NOW)[1], 400)

    def test_at_zernio_cannot_move(self):
        self.use(Stores([reel("z", NOW + timedelta(hours=5), status="scheduled")]))
        self.assertEqual(CC.act("Vincent", {"do": "move", "id": "reel:z", "at": iso(NOW + timedelta(days=1))}, NOW)[1], 400)

    def test_test_day_cap(self):
        st = Stores([reel("q", NOW + timedelta(hours=5), test_id="t1"),
                     reel("a", NOW + timedelta(days=1, hours=1), test_id="t1"), reel("b", NOW + timedelta(days=1, hours=3), test_id="t1")])
        self.use(st)
        out, code = CC.act("Elle", {"do": "move", "id": "reel:q", "at": iso(NOW + timedelta(days=1, hours=6))}, NOW)
        self.assertEqual(code, 400)
        self.assertIn("already has 2", out["error"])

    def test_carousel_gap(self):
        self.use(Stores([], cars=[reel("c", NOW + timedelta(hours=5)), reel("d", NOW + timedelta(days=1))]))
        self.assertEqual(CC.act("Elle", {"do": "move", "id": "car:c", "at": iso(NOW + timedelta(days=1, minutes=15))}, NOW)[1], 400)
        self.assertEqual(CC.act("Elle", {"do": "move", "id": "car:c", "at": iso(NOW + timedelta(days=1, minutes=45))}, NOW)[1], 200)

    def test_stranger(self):
        self.use(Stores([reel("q", NOW + timedelta(hours=5))]))
        self.assertEqual(CC.act("dot", {"do": "move", "id": "reel:q", "at": iso(NOW + timedelta(days=1))}, NOW)[1], 401)
        self.assertEqual(self.saved, [])


class Cancel(Base):
    def test_cancel_queued(self):
        self.use(Stores([reel("q", NOW + timedelta(hours=5))]))
        out, code = CC.act("Elle", {"do": "cancel", "id": "reel:q", "why": "wrong outfit"}, NOW)
        self.assertEqual(code, 200)
        self.assertEqual(self.saved[0][2]["status"], "cancelled")
        self.assertEqual(self.saved[0][2]["cancelled_by"], "Elle")

    def test_cancel_at_zernio_uses_review_guard(self):
        import review_queue as RQ
        calls = []
        orig = RQ._cancel_post
        RQ._cancel_post = lambda row, why: calls.append(row["request_id"]) or {"ok": False, "error": "It posts in under 10 minutes"}
        try:
            self.use(Stores([reel("z", NOW + timedelta(minutes=5), status="scheduled")]))
            out, code = CC.act("Elle", {"do": "cancel", "id": "reel:z"}, NOW)
        finally:
            RQ._cancel_post = orig
        self.assertEqual((code, calls), (409, ["z"]))

    def test_cancel_phone_story_blocks_plan_row(self):
        self.use(Stores([]))
        out, code = CC.act("Elle", {"do": "cancel", "id": "phone:ig1|2026-11-24|2"}, NOW)
        self.assertEqual(code, 200)
        rows = PS.gate_rows([{"key": "ig1|2026-11-24|2", "account": "ig1", "file": "x.jpg"}, {"key": "ig1|2026-11-25|2", "account": "ig1"}])
        self.assertIn("Content calendar", rows[0]["blocker"])
        self.assertIsNone(rows[0]["file"])
        self.assertNotIn("blocker", rows[1])

    def test_phone_story_cannot_move(self):
        self.use(Stores([]))
        self.assertEqual(CC.act("Elle", {"do": "move", "id": "phone:k", "at": iso(NOW + timedelta(days=1))}, NOW)[1], 400)


class Thumb(Base):
    def test_made_once(self):
        src = CC.STATE / "a.jpg"
        src.write_bytes(b"x")
        runs = []
        orig = CC._source_file
        CC._source_file = lambda bid: (src, False)

        def run(cmd, **kw):
            runs.append(cmd)
            Path(cmd[-1]).write_bytes(b"jpg")
        try:
            a = CC.thumb_path("bonus:s", run=run)
            b = CC.thumb_path("bonus:s", run=run)
        finally:
            CC._source_file = orig
        self.assertEqual(a, b)
        self.assertEqual(len(runs), 1)

    def test_no_file_none(self):
        orig = CC._source_file
        CC._source_file = lambda bid: (None, False)
        try:
            self.assertIsNone(CC.thumb_path("reel:none", run=lambda *a, **k: self.fail("no ffmpeg")))
        finally:
            CC._source_file = orig


if __name__ == "__main__":
    unittest.main()
