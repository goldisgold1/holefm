"""livemap-1129: the lively Bird's-eye map feed (core/livemap_feed.py). Every path is overridden: temp state dir, temp bridge db,
fake timers, fake accounts. Nothing live is read or written."""
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(os.environ.get("LIVEMAP_ROOT") or Path(__file__).resolve().parent.parent)
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import livemap_feed as LF  # noqa: E402

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)      # Nov 29 19:00 ICT; ICT day starts Nov 28 17:00 UTC
ISZ, ROSEI = "ig_zernio_aaa", "ig_zernio_bbb"
ACCS = [{"handle": "@scarlett.isz.rose", "stage": "production", "profile_id": ISZ},
        {"handle": "@scarlett.rose.i", "stage": "stage_a", "profile_id": ROSEI},
        {"handle": "scarlett_2_rosie", "stage": "failed_qualification", "profile_id": "ig_19"}]


def iso(dt):
    return dt.isoformat()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.st = Path(self.tmp.name) / "state"
        self.st.mkdir()
        self.db = Path(self.tmp.name) / "queue.sqlite"
        db = sqlite3.connect(self.db)
        db.execute("create table jobs (id text, state text, payload text, archived_at text)")
        db.execute("create table events (id integer primary key, kind text, ts real)")
        db.execute("insert into events (kind, ts) values ('progress', ?)", ((NOW - timedelta(minutes=3)).timestamp(),))
        for i in range(2):
            db.execute("insert into jobs values (?, 'blocked', ?, null)", (f"b{i}", json.dumps({"workstream": "production", "account": "@scarlett.isz.rose"})))
        db.execute("insert into jobs values ('r1', 'running', ?, null)", (json.dumps({"workstream": "production", "account": ISZ}),))
        db.commit()
        db.close()
        self.timers = {u: {"last": NOW - timedelta(minutes=2), "ok": True} for u in LF.EVERY_MIN}
        posts = [
            # isz.rose: 3 published today, 1 queued later today, 1 queued tomorrow
            *[{"status": "published", "profile_id": ISZ, "scheduled_for": iso(NOW - timedelta(hours=h)), "published_at": iso(NOW - timedelta(hours=h))}
              for h in (1, 3, 5)],
            {"status": "queued", "profile_id": ISZ, "scheduled_for": iso(NOW + timedelta(hours=2))},
            {"status": "queued", "profile_id": ISZ, "scheduled_for": iso(NOW + timedelta(hours=30))},
            {"status": "published", "profile_id": ROSEI, "scheduled_for": iso(NOW - timedelta(hours=2)), "published_at": iso(NOW - timedelta(hours=2))},
            {"status": "queued", "profile_id": ISZ, "kind": "bonus", "content_type": "story", "scheduled_for": iso(NOW - timedelta(hours=3))},
        ]
        self.w("reel_posts.json", {"posts": posts})
        self.w("rv_upscale.json", {"log": [{"at": iso(NOW - timedelta(minutes=20)), "status": "upscaled"}]})
        self.w("pixel_reader_ingest.json", {"users": [{"last_read": iso(NOW - timedelta(hours=5))}]})
        self.w("wake_items.json", {"items": [{"bot": "analyst", "acked_at": iso(NOW - timedelta(minutes=10)), "state": "done"},
                                             {"bot": "market", "acked_at": iso(NOW - timedelta(hours=27)), "state": "done"}]})
        self.w("sale_feed_health.json", {"read_at": iso(NOW - timedelta(minutes=4)), "ok": True})
        self.w("stacked_fans.json", {"at": iso(NOW - timedelta(minutes=40))})
        self.w("line_stations.json", None)

    def tearDown(self):
        self.tmp.cleanup()

    def w(self, name, obj):
        p = self.st / name
        if obj is None:
            p.unlink(missing_ok=True)
        else:
            p.write_text(json.dumps(obj))

    def src(self, **kw):
        line = kw.pop("line", {k: {"in_today": 1, "out_today": 1, "pile": 0, "oldest_h": 1, "status": "ok", "tight": False} for k in LF.LINE_KEYS})
        return LF.Src(state_dir=self.st, bridge_db=self.db, timers=lambda: self.timers, accounts=lambda: ACCS, line=lambda: line, **kw)

    def feed(self, **kw):
        return LF.build(NOW, self.src(**kw))


class TestTimers(Base):
    def test_never_ran_timer_is_grey_not_green(self):
        # posts went out today, but the posting timers have never run: no signal from the step itself -> grey
        for u in LF.UNITS["main"]:
            self.timers[u] = {"last": None, "ok": True}
        self.assertEqual(self.feed()["map"]["main"]["light"], "grey")

    def test_failed_timer_is_red(self):
        self.timers[LF.UNITS["main"][0]] = {"last": NOW - timedelta(minutes=1), "ok": False}
        self.assertEqual(self.feed()["map"]["main"]["light"], "red")

    def test_timer_silent_far_past_its_interval_is_red(self):
        u = LF.UNITS["main"][0]
        self.timers[u] = {"last": NOW - timedelta(minutes=LF.EVERY_MIN[u] * 7), "ok": True}
        self.assertEqual(self.feed()["map"]["main"]["light"], "red")

    def test_timer_a_bit_late_is_amber(self):
        u = LF.UNITS["main"][0]
        self.timers[u] = {"last": NOW - timedelta(minutes=LF.EVERY_MIN[u] * 3), "ok": True}
        self.assertEqual(self.feed()["map"]["main"]["light"], "amber")


class TestPosting(Base):
    def test_all_due_posts_out_is_green_with_done_of_planned(self):
        m = self.feed()["map"]["main"]
        self.assertEqual((m["light"], m["done"], m["plan"]), ("green", 3, 4))

    def test_overdue_post_is_amber(self):
        d = json.loads((self.st / "reel_posts.json").read_text())
        d["posts"].append({"status": "queued", "profile_id": ISZ, "scheduled_for": iso(NOW - timedelta(hours=2))})
        self.w("reel_posts.json", d)
        self.assertEqual(self.feed()["map"]["main"]["light"], "amber")

    def test_failed_post_today_is_amber(self):
        d = json.loads((self.st / "reel_posts.json").read_text())
        d["posts"].append({"status": "failed", "profile_id": ISZ, "scheduled_for": iso(NOW - timedelta(hours=2))})
        self.w("reel_posts.json", d)
        self.assertEqual(self.feed()["map"]["main"]["light"], "amber")

    def test_account_tags_slots_and_countdown(self):
        a = {x["name"]: x for x in self.feed()["accounts"]}
        self.assertEqual(a["isz.rose"]["posted"], 3)
        self.assertEqual(a["isz.rose"]["at"], "main")
        self.assertEqual(a["rose.i"]["at"], "stage_a")
        self.assertEqual(a["2_rosie"]["at"], "accounts")
        self.assertEqual(a["isz.rose"]["next_min"], 120)
        self.assertIsNone(a["rose.i"]["next_min"])

    def test_line_posting_tile_counts_all_accounts(self):
        p = self.feed()["line"]["post"]
        self.assertEqual((p["done"], p["plan"], p["light"]), (4, 5, "green"))


class TestReality(Base):
    def test_1080p_copy_failing_on_every_try_is_red(self):
        self.w("rv_upscale.json", {"log": [{"at": iso(NOW - timedelta(hours=10)), "status": "upscaled"}] +
               [{"at": iso(NOW - timedelta(minutes=m)), "status": "error", "error": "wavespeed: Insufficient credits"} for m in (90, 60, 30)]})
        self.assertEqual(self.feed()["line"]["chk"]["light"], "red")

    def test_1080p_copy_working_is_not_red(self):
        self.assertNotEqual(self.feed()["line"]["chk"]["light"], "red")

    def test_phone_silent_for_days_is_red(self):
        self.w("pixel_reader_ingest.json", {"users": [{"last_read": iso(NOW - timedelta(days=18))}]})
        f = self.feed()
        self.assertEqual((f["map"]["here"]["light"], f["line"]["num"]["light"]), ("red", "red"))
        self.assertEqual(f["map"]["here"]["age_min"], 18 * 24 * 60)

    def test_phone_fresh_is_not_red(self):
        self.assertNotEqual(self.feed()["map"]["here"]["light"], "red")

    def test_reels_moving_and_jam(self):
        fl = self.feed()["flow"]
        self.assertEqual(fl["into_main"], {"moving": 1, "pile": 2})
        self.assertEqual(fl["to_here"]["moving"], 4)          # posts out today travel to her visits step

    def test_unread_posts_pile_at_visits(self):
        self.w("pixel_reader_ingest.json", {"users": [{"last_read": iso(NOW - timedelta(hours=4))}]})
        self.assertEqual(self.feed()["flow"]["to_here"]["pile"], 3)   # posted 1 h, 2 h, 3 h ago: after the newest read


class TestBots(Base):
    def test_bot_heartbeat(self):
        b = self.feed()["bots"]
        self.assertEqual(b["Analyst"]["light"], "green")
        self.assertEqual(b["Analyst"]["age_min"], 10)
        self.assertEqual(b["Market"]["light"], "green")     # answered its last wake, nothing waiting on it
        self.assertEqual(b["Rosie"]["light"], "grey")       # no record -> no signal, never a fake green
        self.assertEqual(b["Producer"]["light"], "green")

    def test_bot_ignoring_a_wake_is_red(self):
        d = json.loads((self.st / "wake_items.json").read_text())
        d["items"].append({"bot": "analyst", "woken_at": iso(NOW - timedelta(hours=8)), "acked_at": None, "state": "woken"})
        self.w("wake_items.json", d)
        self.assertEqual(self.feed()["bots"]["Analyst"]["light"], "red")


class TestFaults(Base):
    def test_broken_state_file_greys_only_its_lights(self):
        (self.st / "reel_posts.json").write_text("{not json")
        f = self.feed()
        self.assertEqual(f["map"]["main"]["light"], "grey")
        self.assertEqual(f["line"]["post"]["light"], "grey")
        self.assertEqual(f["bots"]["Analyst"]["light"], "green")    # the rest of the feed still works
        self.assertEqual(f["line"]["chk"]["light"], "green")

    def test_systemctl_failure_greys_timer_lights(self):
        def boom():
            raise RuntimeError("systemctl hung")
        s = LF.Src(state_dir=self.st, bridge_db=self.db, timers=boom, accounts=lambda: ACCS, line=lambda: {})
        f = LF.build(NOW, s)
        self.assertEqual(f["map"]["main"]["light"], "grey")
        self.assertEqual(f["bots"]["Analyst"]["light"], "green")

    def test_missing_bridge_db(self):
        f = self.feed() if False else LF.build(NOW, LF.Src(state_dir=self.st, bridge_db=Path(self.tmp.name) / "nope.sqlite",
                                                            timers=lambda: self.timers, accounts=lambda: ACCS, line=lambda: {}))
        self.assertEqual(f["bots"]["Producer"]["light"], "grey")
        self.assertEqual(f["flow"]["into_main"], {"moving": 0, "pile": 0})

    def test_no_money_no_codes_on_screen(self):
        txt = json.dumps(self.feed())
        for bad in ("ig_zernio", "money_", "net", "$", "goal", "pct", "positioning", "ig_19"):
            self.assertNotIn(bad, txt.lower() if bad != "$" else txt, bad)


class TestWrite(Base):
    def test_main_writes_atomically_and_skips_when_locked(self):
        out = Path(self.tmp.name) / "livemap.json"
        lock = Path(self.tmp.name) / "livemap.lock"
        s = self.src()
        self.assertEqual(LF.run(out, lock, src=s, now=NOW), "written")
        if os.geteuid() == 0:   # the timer runs as root; the file must still belong to the dashboard owner, like its neighbours
            import pwd
            self.assertEqual(out.stat().st_uid, pwd.getpwnam("admin").pw_uid)
        d = json.loads(out.read_text())
        self.assertEqual(d["at_utc"], NOW.isoformat(timespec="seconds"))
        import fcntl
        with open(lock, "w") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            out.unlink()
            self.assertEqual(LF.run(out, lock, src=s, now=NOW), "busy")
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
