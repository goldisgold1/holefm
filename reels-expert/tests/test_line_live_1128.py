"""Wave V (Nov 28): core/line_live.py, the Bird's-eye "line, live" block. Every test runs on a temp state dir or fixtures,
never on live state. Run: .venv/bin/python -m unittest tests.test_line_live_1128"""
import json
import re
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import line_live as LL  # noqa: E402
import plain_names as PN  # noqa: E402

NOW = datetime(2026, 11, 28, 13, 0, tzinfo=timezone.utc)   # Nov 28 20:00 ICT


def iso(h):   # h hours before NOW
    return (NOW - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")


PROFILES = [{"id": "bonus_fa_sa_scarlett_rose_fb1", "handle": "Scarlett Rose ( FB1)", "label": "Facebook @Scarlett Rose ( FB1)"},
            {"id": "facebook_facebook_scarlett_rose_fb2", "handle": "Scarlett Rose ( FB2)", "label": "scarlettrose fb 2"},
            {"id": "fb_3", "label": "Scarlett Rose — Facebook 3"},
            {"id": "ig_main", "label": "Scarlett Rose — IG Main"},
            {"id": "ig_zernio_6ac074bc5e8dfee7dca46e28", "label": "Scarlett Rose — @scarlett.isz.rose"},
            {"id": "ig_19", "label": "IG19 scarlett_2_rosie"}]


def files():
    """A small, realistic state dir (shapes copied from the live files)."""
    return {
        "doctor.json": {"causes": [
            {"station": "made", "owner": "producer", "n": 36, "oldest_h": 92, "level": 3, "overdue": True, "cleared": False, "label": "parked by the producer"},
            {"station": "made", "owner": "strategist", "n": 14, "oldest_h": 34, "level": 3, "overdue": True, "cleared": False, "label": "cards have no task"},
            {"station": "posted", "owner": "chief", "n": 3, "oldest_h": 398, "level": 3, "overdue": True, "cleared": False, "label": "old Reel C2-PROD-20261027-EC26 has no record (R-SOURCE-VIDEO)"},
            {"station": "plan", "owner": "market", "n": 6, "oldest_h": 19, "level": 2, "overdue": True, "cleared": False, "label": "parked by the market"},
            {"station": "made", "owner": "code", "n": 1, "oldest_h": 14, "level": 1, "overdue": False, "cleared": True, "label": "cleared one"}]},
        "creator_feed.json": {"candidates": {"a": {"first_seen": iso(2), "status": "waiting", "screen": {"kind": "unclear"}},
                                             "b": {"first_seen": iso(1), "status": "waiting", "screen": {"kind": "unclear"}}}, "adds": []},
        "market_poscards.json": {"cards": {"x": {"at": iso(40), "counted": True}, "y": {"at": iso(30), "counted": False, "why": ["gold check under 80%"]},
                                           "z": {"at": iso(3), "counted": False, "why": ["under 3 Reels in any cluster"]}}},
        "wake_items.json": {"items": {"1": {"event": "reel_job_ready", "state": "ready", "created_at": iso(5), "ready_since": iso(3)},
                                      "2": {"event": "reel_job_ready", "state": "acked", "created_at": iso(30), "acked_at": iso(2)}}},
        "review_queue.json": {"items": {"rv1": {"state": "approved", "at": iso(3)}, "rv2": {"state": "rejected", "at": iso(4)}}},
        "autopost.json": {"last": {"waiting": [{"ec_id": "EC1", "rv_id": "EC1-RV1", "why": "R-SOURCE-VIDEO: x", "reason": "source video rule", "age_h": 398.2}]}},
        "reel_posts.json": {"posts": [{"actor": "autopost", "status": "published", "published_at": iso(10), "at": iso(20), "profile_id": "ig_main"},
                                      {"actor": "autopost", "status": "queued", "scheduled_for": iso(-20), "at": iso(5)},
                                      {"actor": "repost_pipeline", "kind": "bonus", "status": "published", "published_at": iso(1)}]},
        "insights_reader.json": {"accounts": {"a": {"us_pct_est": None, "at": iso(1)}}},
        "auto_verdict.json": {"tests": {"camp_0004": {"decision": "QUALIFY", "stage": "account_qualification", "at": "2026-10-13T00:00:00Z", "checked_at": iso(1)},
                                        "camp_0012": {"decision": "REPLACE", "stage": "account_qualification", "at": "2026-10-26T00:00:00Z", "checked_at": iso(1)}}},
        "system_tracker.json": {"boxes": [{"id": "pixel_reads", "oldest_h": "399.7"}]},
        "stacked_month.json": {"months": {"2026-11": {"net": 1215.0, "transactions": [{"at": iso(30), "net": 100, "id": "1"}, {"at": iso(200), "net": 50, "id": "2"}]}}},
        "stacked_net.json": {"coverage_month": {"by_account": {"bonus_fa_sa_scarlett_rose_fb1": 910.0, "channel_telegram": 88.0, "ig_main": 54.0}}},
        "game_stats.json": {"bank": {"month": "2026-11", "net": 1215.0, "target": 2000.0}},
        "accounts.json": {"profiles": PROFILES},
        "models.json": {"models": {"M1": {"id": "M1", "name": "Scarlett", "status": "live"}, "M2": {"id": "M2", "name": "Vivian", "status": "draft"}}},
        "viewcache/sheet.Vincent.json": {"built_at": NOW.timestamp(), "data": {"calls": {"count": {"you": 6}, "items": [
            {"where": "you", "src": {"title": "Fix with Claude: a"}}, {"where": "you", "src": {"title": "Sources has not moved"}}]}}},
    }


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self._old = (LL.STATE, LL.BRIDGE_DB, LL._spend)
        LL.STATE, LL.BRIDGE_DB = self.dir, self.dir / "no-bridge.sqlite"
        LL._spend = lambda: {"profit": {"spend": 430.62}}
        LL._MEMO.clear()

    def tearDown(self):
        LL.STATE, LL.BRIDGE_DB, LL._spend = self._old
        LL._MEMO.clear()
        self.tmp.cleanup()

    def write(self, fs):
        for n, v in fs.items():
            p = self.dir / n
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(v))

    def bridge(self, rows):
        db = sqlite3.connect(self.dir / "q.sqlite")
        db.execute("create table jobs (job_id text, state text, archived_at text, payload text, created_at text, updated_at text)")
        db.executemany("insert into jobs values (?,?,?,?,?,?)", rows)
        db.commit()
        db.close()
        LL.BRIDGE_DB = self.dir / "q.sqlite"


class Shape(Base):
    def test_payload_shape(self):
        self.write(files())
        self.bridge([("j1", "blocked", None, '{"workstream":"production"}', iso(100), iso(90)),
                     ("j2", "completed", None, '{"workstream":"production"}', iso(5), iso(2))])
        out = LL.build("Vincent", NOW)
        self.assertNotIn("error", out)
        self.assertEqual([s["key"] for s in out["stations"]], list(LL.ORDER))
        for s in out["stations"]:
            self.assertIn(s["status"], ("running", "slow", "stuck", "waiting"))
            for k in ("name", "in_today", "out_today", "now", "who", "oldest", "pile", "days_to_clear"):
                self.assertIn(k, s)
            self.assertTrue(all(w["kind"] in ("code", "bot", "person") for w in s["who"]))
        self.assertEqual(out["money"]["net"], 1215)
        self.assertEqual(out["money"]["goal"], 2000)
        self.assertEqual(out["needs"], {"n": 6, "claude": 1, "age_min": out["needs"]["age_min"]})
        self.assertEqual(out["back"]["cost_per_post"], 431)   # 430.62 / 1 factory post this month
        self.assertEqual(out["decisions"]["n"], 0)
        self.assertFalse(out["decisions"]["recorded"])
        self.assertEqual(sum(1 for s in out["stations"] if s["tight"]), 1)
        self.assertIn(out["tight"]["key"], LL.COMPETE)
        self.assertEqual([w["key"] for w in out["why"]] and sorted(w["key"] for w in out["why"]), sorted(LL.COMPETE))
        self.assertTrue(all("days_to_clear" in s and "competes" in s for s in out["stations"]))
        self.assertTrue(out["rule"])
        mk = next(s for s in out["stations"] if s["key"] == "make")
        self.assertEqual((mk["status"], mk["pile"], mk["in_today"], mk["out_today"]), ("stuck", 1, 1, 1))
        self.assertTrue(mk["thumb"].startswith("/api/models/v1/pic?model=M1"))
        jd = next(s for s in out["stations"] if s["key"] == "judge")
        self.assertEqual(jd["status"], "waiting")   # Numbers handed on nothing usable today, nothing piled

    def test_plain_names_only(self):
        self.write(files())
        out = LL.build("Vincent", NOW)
        text = json.dumps({k: v for k, v in out.items() if k not in ("stations",)}) + json.dumps(
            [{k: v for k, v in s.items() if k not in ("thumb", "key")} for s in out["stations"]])
        for bad in ("camp_", "C2-PROD", "EC26", "R-SOURCE", "bonus_fa_sa", "ig_main", "channel_telegram"):
            self.assertNotIn(bad, text, bad)
        self.assertEqual([a["name"] for a in out["back"]["accounts"]], ["Facebook 1", "Telegram", "Instagram main"])


class Rules(unittest.TestCase):
    def st(self, k, pile, out, window=14, oldest=None):
        return {"key": k, "pile": pile, "out_14": out, "oldest_h": oldest, "days_to_clear": LL.days_to_clear(pile, out, window)}

    def test_tightest_is_largest_pile_for_its_pace(self):
        a, b = self.st("make", 30, 28), self.st("chk", 10, 1)      # 15 days vs 140 days of work
        self.assertEqual(LL.tightest([a, b])["key"], "chk")

    def test_tie_goes_to_oldest_wait(self):
        a, b = self.st("src", 10, 10, oldest=5), self.st("post", 10, 10, oldest=50)
        self.assertEqual(LL.tightest([a, b])["key"], "post")
        self.assertEqual(LL.tightest([dict(b, oldest_h=1), a])["key"], "src")

    def test_a_non_reel_station_can_never_win(self):
        # the old live case: Market map 43 cards / 2 counted = 276 days; Find creators, Numbers, Judging likewise huge
        others = [self.st(k, 43, 0) for k in ("find", "map", "num", "judge")] + [self.st("accounts", 99, 0)]
        chk = self.st("chk", 13, 43)                                # 4.2 days
        self.assertEqual(LL.tightest(others + [chk])["key"], "chk")
        self.assertIsNone(LL.tightest(others))
        self.assertEqual(LL.COMPETE, ("src", "make", "chk", "post"))

    def test_measured_over_14_days(self):
        self.assertEqual(LL.days_to_clear(76, 36), 29.6)          # 76 / (36 / 14)
        self.assertEqual(LL.days_to_clear(5, 0), 70.0)            # nothing left: out floored at 1

    def test_no_pile_no_tightest(self):
        self.assertIsNone(LL.tightest([self.st("make", 0, 5), self.st("chk", 0, 0)]))

    def test_status_rule(self):
        hi = [{"level": 3, "overdue": True}]
        self.assertEqual(LL.status_of(hi, 1, 0, 5, 1), "stuck")
        self.assertEqual(LL.status_of([], 80, 3, 5, 1), "stuck")
        self.assertEqual(LL.status_of([{"level": 2, "overdue": True}], 1, 3, 5, 1), "slow")
        self.assertEqual(LL.status_of([], 30, 3, 5, 1), "slow")
        self.assertEqual(LL.status_of([], 1, 0, 0, 3), "waiting")
        self.assertEqual(LL.status_of([], 1, 2, 0, 3), "running")


class Strip(Base):
    def test_elle_gets_no_money_or_positioning_numbers(self):
        self.write(files())
        v = LL.build("Vincent", NOW)
        e = LL.build("Elle", NOW)
        self.assertIsNotNone(v["money"])                      # the healthy case: Vincent sees it
        self.assertIn("$", json.dumps(v) + "$")
        self.assertIsNone(e["money"])
        self.assertIsNone(e["back"])
        self.assertIsNone(e["needs"])
        blob = json.dumps(e)
        for bad in ("1215", "2000", "430", "910", "\"net\"", "goal", "spend", "cost", "credits"):
            self.assertNotIn(bad, blob, bad)
        mp = next(s for s in e["stations"] if s["key"] == "map")
        self.assertTrue(all(mp[k] is None for k in ("in_today", "out_today", "big", "pile", "days_to_clear")))
        self.assertNotIn("map", [w["key"] for w in e["why"]])
        self.assertNotIn("money", [t["key"] for t in e["last24"]])


class Empty(Base):
    def test_missing_state_files_still_answer(self):
        out = LL.build("Vincent", NOW)                        # empty dir, no bridge db
        self.assertNotIn("error", out)
        self.assertEqual(len(out["stations"]), 8)
        self.assertIsNone(out["money"])
        self.assertIsNone(out["needs"])
        self.assertIsNone(out["tight"])
        self.assertEqual(out["decisions"]["n"], 0)

    def test_half_written_file_is_its_default(self):
        (self.dir / "doctor.json").write_text('{"causes": [')
        (self.dir / "autopilot_shadow.jsonl").write_text('{"at": "x"}\n{"bro')
        out = LL.build("Elle", NOW)
        self.assertNotIn("error", out)


class Feed(Base):
    """The block rides GET /api/chain/v1 (core/chain_view.api_get) as "line"; Elle's copy is stripped there too."""
    def test_chain_payload_carries_the_line(self):
        import chain_view as CV
        from tests.test_chain_view_1121 import SRC as CSRC
        self.write(files())
        v, code = CV.api_get({}, "Vincent", lambda: CSRC)
        self.assertEqual(code, 200)
        self.assertEqual(len(v["line"]["stations"]), 8)
        self.assertEqual(v["line"]["money"]["goal"], 2000)
        e, _ = CV.api_get({"who": ["Elle"]}, "Vincent", lambda: CSRC)   # Vincent looking at Elle's view gets Elle's copy
        self.assertIsNone(e["line"]["money"])
        self.assertNotIn("2000", json.dumps(e["line"]))

    def test_fixed_now_stays_pure(self):
        import chain_view as CV
        from tests.test_chain_view_1121 import SRC as CSRC
        v, _ = CV.api_get({}, "Vincent", lambda: CSRC, NOW)
        self.assertNotIn("line", v)


class Plain(unittest.TestCase):
    def test_account_label(self):
        L = lambda k: PN.account_label(k, PROFILES)  # noqa: E731
        self.assertEqual(L("bonus_fa_sa_scarlett_rose_fb1"), "Facebook 1")
        self.assertEqual(L("facebook_facebook_scarlett_rose_fb2"), "Facebook 2")
        self.assertEqual(L("fb_3"), "Facebook 3")
        self.assertEqual(L("ig_main"), "Instagram main")
        self.assertEqual(L("ig_zernio_6ac074bc5e8dfee7dca46e28"), "@scarlett.isz.rose")
        self.assertEqual(L("ig_19"), "@scarlett_2_rosie")
        self.assertEqual(L("channel_telegram"), "Telegram")
        self.assertIsNone(L("nope"))


if __name__ == "__main__":
    unittest.main()
