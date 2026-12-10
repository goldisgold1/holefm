"""R-HOLD-TILL-TIME (content-1123): posts wait on our server until their time; overdue posts go out spaced; an overdue Story that
missed its slot is rescheduled to the next free same-time slot. The send timers ask core/send_gate before calling Zernio."""
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import send_gate as SG  # noqa: E402

NOW = datetime(2026, 11, 23, 16, 0, tzinfo=timezone.utc)   # 11:00 New York


def iso(t):
    return t.isoformat()


def reel(rid, at, acct="ig1", status="queued", **kw):
    return {"request_id": rid, "profile_id": acct, "status": status, "scheduled_for": iso(at) if at else None, **kw}


class Gate(unittest.TestCase):
    def test_future_waits(self):
        r = reel("a", NOW + timedelta(hours=1))
        self.assertEqual(SG.due(r, [r], NOW)[0], "wait")

    def test_due_sends(self):
        r = reel("a", NOW - timedelta(minutes=1))
        self.assertEqual(SG.due(r, [r], NOW)[0], "send")

    def test_overdue_spaced(self):
        sent = reel("x", NOW - timedelta(hours=2), status="sent", sent_at=iso(NOW - timedelta(minutes=5)))
        r = reel("a", NOW - timedelta(hours=1))
        self.assertEqual(SG.due(r, [sent, r], NOW)[0], "wait")
        self.assertEqual(SG.due(r, [sent, r], NOW + timedelta(minutes=16))[0], "send")

    def test_other_account_not_spaced(self):
        sent = reel("x", None, acct="ig2", status="sent", sent_at=iso(NOW - timedelta(minutes=1)))
        r = reel("a", NOW - timedelta(minutes=1))
        self.assertEqual(SG.due(r, [sent, r], NOW)[0], "send")

    def test_story_missed_slot_reschedules(self):
        ten = datetime(2026, 11, 23, 15, 0, tzinfo=timezone.utc)   # 10:00 NY
        s = reel("s", ten, kind="bonus", content_type="story")
        at_1930 = datetime(2026, 11, 24, 0, 30, tzinfo=timezone.utc)   # 19:30 NY
        self.assertEqual(SG.due(s, [s], at_1930)[0], "reschedule")
        self.assertEqual(SG.due(s, [s], ten + timedelta(minutes=30))[0], "send", "late but before the next slot: send")
        nxt = SG.next_story_slot(s, [s], at_1930)
        self.assertTrue(nxt.startswith("2026-11-24T10:00"), nxt)

    def test_story_reschedule_skips_taken_day(self):
        ten = datetime(2026, 11, 23, 15, 0, tzinfo=timezone.utc)
        s = reel("s", ten, kind="bonus", content_type="story")
        taken = reel("t", datetime(2026, 11, 24, 15, 0, tzinfo=timezone.utc), kind="bonus", content_type="story")
        nxt = SG.next_story_slot(s, [s, taken], datetime(2026, 11, 24, 0, 30, tzinfo=timezone.utc))
        self.assertTrue(nxt.startswith("2026-11-25T10:00"), nxt)


class Runners(unittest.TestCase):
    """reel_post.run_queue: never calls Zernio for a post whose time has not come; due posts go with publishNow."""

    def setUp(self):
        import reel_post as RP
        import post_switch as PS
        self.RP, self.PS = RP, PS
        import tempfile
        t = Path(tempfile.mkdtemp())
        PS.FILE, PS.LOCKF = t / "ps.json", t / ".lk"
        self.orig = {k: getattr(RP, k) for k in ("_read", "_write", "_send", "_send_bonus", "refresh_bridge_index", "sync_source_video",
                                                  "link_zernio_snapchat", "confirm_published", "confirm_bonus_published", "_set_post")}
        self.sent = []
        RP.refresh_bridge_index = RP.sync_source_video = RP.link_zernio_snapchat = lambda *a, **k: None
        RP.confirm_published = RP.confirm_bonus_published = lambda *a, **k: []
        RP._send = lambda rid: self.sent.append(rid) or {"request_id": rid, "status": "sent"}
        RP._send_bonus = lambda rid: self.sent.append(rid) or {"request_id": rid, "status": "sent"}

    def tearDown(self):
        for k, v in self.orig.items():
            setattr(self.RP, k, v)

    def run_with(self, posts):
        store = {"posts": posts}
        self.RP._read = lambda: store
        self.RP._write = lambda d: None
        self.RP._set_post = lambda rid, **kw: next(p for p in posts if p["request_id"] == rid).update(kw)
        return self.RP.run_queue()

    def test_future_not_sent_due_sent(self):
        now = datetime.now(timezone.utc)
        self.run_with([reel("fut", now + timedelta(hours=2)), reel("due", now - timedelta(minutes=1))])
        self.assertEqual(self.sent, ["due"])

    def test_future_posts_do_not_starve_due_ones(self):
        now = datetime.now(timezone.utc)
        posts = [reel(f"f{i}", now + timedelta(hours=2 + i), acct=f"a{i}") for i in range(6)] + [reel("due", now - timedelta(minutes=1), acct="z")]
        self.run_with(posts)
        self.assertEqual(self.sent, ["due"])

    def test_story_missed_moved_not_sent(self):
        now = datetime.now(timezone.utc)
        s = reel("s", now - timedelta(hours=30), kind="bonus", content_type="story")
        self.run_with([s])
        self.assertEqual(self.sent, [])
        self.assertEqual(s["status"], "queued")
        self.assertTrue(s.get("rescheduled_from"))
        self.assertGreater(datetime.fromisoformat(s["scheduled_for"]), now)


class SendBody(unittest.TestCase):
    def test_reel_send_has_no_scheduledFor(self):
        src = (Path(__file__).resolve().parent.parent / "core" / "reel_post.py").read_text(encoding="utf-8")
        for start, end in (("def _send(request_id: str)", "def _send_bonus"), ("def _send_bonus(request_id: str)", "\ndef ")):
            i = src.index(start)
            body = src[i:src.index(end, i + len(start))]
            self.assertNotIn('body["scheduledFor"]', body)
            self.assertIn('body["publishNow"] = True', body)


if __name__ == "__main__":
    unittest.main()
