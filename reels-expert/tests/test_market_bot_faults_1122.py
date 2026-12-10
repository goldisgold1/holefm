"""poscards-1122 Task 5: Market bot faults. Pure: stubs and temp dirs only (admin cannot read state/market_desire.json).
1. due() fails closed when the store cannot be read (measured Nov 22: 40 false due items as admin).
2. v1 cards come due for one v2 re-read, 8 a day, oldest card first.
3. format bets are judged against the Test's format; a memo refuses a format bet nobody can judge."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import market_bot as MB  # noqa: E402
import market_desire as MDS  # noqa: E402


class Faults(unittest.TestCase):
    def test_due_is_empty_when_store_unreadable(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(MB, "_md") as md, \
                mock.patch.object(MB, "on", return_value=True), mock.patch.object(MB, "DUE_ERROR", Path(d) / "market_due_error.json"):
            md.return_value.readable.return_value = False
            self.assertEqual(MB.due(datetime(2026, 11, 22, 12, tzinfo=timezone.utc)), [])
            err = json.loads((Path(d) / "market_due_error.json").read_text(encoding="utf-8"))
            self.assertTrue(err["at"] and err["why"])
            md.return_value.load.assert_not_called()

    def test_v1_card_is_due_for_one_reread(self):
        p = {"handle": "@amy", "ready": True, "feed_stale": False, "fingerprint": "a" * 16, "content_fp": "c"}
        now = datetime(2026, 11, 22, 12, tzinfo=timezone.utc)
        old = {"amy": {"fingerprint": "a" * 16, "content_fp": "c", "at": "2026-11-01T00:00:00Z"}}
        v2 = {"amy": dict(old["amy"], v=2)}
        memos = {MB.week_of(now): 1}
        self.assertEqual([x["key"] for x in MB.due_pure([p], old, memos, set(), {}, now)], ["market:card:amy:" + "a" * 16 + ":v2"])
        self.assertEqual(MB.due_pure([p], v2, memos, set(), {}, now), [])
        self.assertEqual(len(MB.due_pure([p], v2, memos, set(), {}, now, rereads={"amy"})), 1)

    def test_reread_cap_eight_a_day(self):
        now = datetime(2026, 11, 22, 12, tzinfo=timezone.utc)
        packs = [{"handle": f"@h{i}", "ready": True, "feed_stale": False, "fingerprint": "a" * 16, "content_fp": "c"} for i in range(20)]
        cards = {f"h{i}": {"fingerprint": "a" * 16, "content_fp": "c", "at": "2026-11-01T00:00:00Z"} for i in range(20)}
        self.assertEqual(len(MB.due_pure(packs, cards, {MB.week_of(now): 1}, set(), {}, now)), 8)

    def test_reread_oldest_first_and_daily_slots(self):
        now = datetime(2026, 11, 22, 12, tzinfo=timezone.utc)
        packs = [{"handle": f"@h{i}", "ready": True, "feed_stale": False, "fingerprint": "a" * 16, "content_fp": "c"} for i in range(12)]
        cards = {f"h{i}": {"fingerprint": "a" * 16, "content_fp": "c", "at": f"2026-11-{12 - i:02d}T00:00:00Z"} for i in range(12)}
        got = [x["handle"] for x in MB.due_pure(packs, cards, {MB.week_of(now): 1}, set(), {}, now, cap=3)]
        self.assertEqual(got, ["@h11", "@h10", "@h9"])
        # 2 v2 cards already saved today (ICT) use 2 of the day's 3 slots
        today = dict(cards, x1={"v": 2, "at": "2026-11-22T10:00:00Z"}, x2={"v": 2, "at": "2026-11-22T11:00:00Z"})
        self.assertEqual(len(MB.due_pure(packs, today, {MB.week_of(now): 1}, set(), {}, now, cap=3)), 1)
        self.assertEqual(MB.due_pure(packs, cards, {MB.week_of(now): 1}, set(), {}, now, cap=0), [])

    def test_changed_pack_still_due_with_cap_zero(self):
        now = datetime(2026, 11, 22, 12, tzinfo=timezone.utc)
        p = {"handle": "@amy", "ready": True, "feed_stale": False, "fingerprint": "b" * 16, "content_fp": "d"}
        old = {"amy": {"fingerprint": "a" * 16, "content_fp": "c", "at": "2026-11-01T00:00:00Z"}}
        self.assertEqual([x["key"] for x in MB.due_pure([p], old, {MB.week_of(now): 1}, set(), {}, now, cap=0)],
                         ["market:card:amy:" + "b" * 16])

    def test_format_bet_is_judged(self):
        bets = [{"kind": "format", "target": "pov_skit", "at": "2026-11-01T00:00:00Z"}]
        t = lambda fmt, ok: {"format": fmt, "cluster": "C9", "desire": None, "started_at": "2026-11-05T00:00:00Z", "passed": ok}
        r = MB.judge_bets_pure(bets, [t("pov_skit", True)] * 3 + [t("mirror", False)] * 3, datetime(2026, 11, 22, tzinfo=timezone.utc))
        self.assertEqual((r["backed"]["n"], r["other"]["n"], r["verdict"]), (3, 3, "beats the rest"))

    def test_memo_refuses_unjudgeable_format(self):
        packs = [{"feed_stale": False}]
        with self.assertRaisesRegex(MB.Refused, "format"):
            MB.check_memo({"bets": [{"kind": "format", "target": "thirst trap", "n": 5}]}, packs, datetime(2026, 11, 22, tzinfo=timezone.utc))
        ok = MB.check_memo({"bets": [{"kind": "format", "target": "POV skit", "n": 5}]}, packs, datetime(2026, 11, 22, tzinfo=timezone.utc))
        self.assertEqual(ok["bets"][0]["target"], "pov_skit")

    def test_readable(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "market_desire.json"
            with mock.patch.object(MDS, "STORE", p):
                self.assertTrue(MDS.readable())          # missing = readable (an empty store is the truth)
                p.write_text("{}", encoding="utf-8")
                self.assertTrue(MDS.readable())
                os.chmod(p, 0)
                if os.geteuid() != 0:                    # root reads anything
                    self.assertFalse(MDS.readable())

    def test_tracker_box_red_when_error_fresh(self):
        import system_tracker as ST
        fresh = {"at": (datetime.now(timezone.utc) - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ"), "why": "PermissionError"}
        old = dict(fresh, at=(datetime.now(timezone.utc) - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ"))
        cx = lambda v: type("Cx", (), {"j": lambda self, n: v if n == "market_due_error.json" else None})()
        r = ST.CHECKS["market_store"](cx(fresh), {})
        self.assertEqual(r["status"], "red")
        self.assertIn("The Market bot cannot read its record (file rights): Coder", r["face"])
        self.assertEqual(ST.CHECKS["market_store"](cx(old), {})["status"], "green")
        self.assertEqual(ST.CHECKS["market_store"](cx(None), {})["status"], "green")


if __name__ == "__main__":
    unittest.main(verbosity=2)
