"""ap1129 W: the watchdog (core/watchdog.py) -- no station of the machine goes silent without the owner being told the same day.
  W1  a station silent past its limit -> one alarm with a plain sentence and its most likely cause (carousels, phone readings)
  W2  a station off by its switch says "off by switch" and never alarms
  W3  an unreadable count is "unknown": never zero, never fine
  W4  output resumes -> the alarm is gone (cleared by itself)
  W5  integrity: a video shared by two Reels (same file name on any host, or the same file content), a hand-off whose output is
      not a video file (carousel image hand-offs are not Reels), a waiting Reel with no recorded reason -> one named cause each
  W6  the daily trace: one Reel went source -> card -> made -> reviewed -> checked -> posted in N days, else where the newest stopped
  W7  more than 5 alarms at once -> ONE summary alarm; 5 or fewer -> one each
  W8  the doctor's existing once-a-day key dedupes: two runs on one day open one card
  W9  Elle reads the same Doctor picture: no money or positioning numbers and no internal codes in what people read
  W10 timers: stopped, late or failed last run -> alarm; on time -> fine
  W11 the doctor's hook never stops the doctor when the watchdog breaks; status() is plain data
Stubs and fixtures only (no live state). Run: .venv/bin/python tests/test_watchdog_1129.py
"""
import copy
import json
import re
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import watchdog as WD  # noqa: E402
import doctor as DR  # noqa: E402

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
CODE = re.compile(r"\b(?:N?C\d+(?:-[A-Z0-9-]+)?|CC\d+|EC-?[A-Z0-9-]+|camp_\d+|R-[A-Z][A-Z-]+|IG\d+|ig_\w+|M\d|S\d|POS-\d+|job-[\w-]+|reels-[\w-]+)\b")


def ago(h):
    return (NOW - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")


def healthy():
    """Every station has fresh output."""
    timers = {u: {"timer_active": "active", "last": NOW - timedelta(minutes=5), "result": "success"} for u, *_ in WD.TIMERS}
    timers["reels-fingerprints"]["last"] = NOW - timedelta(hours=10)
    timers["holefm-backup-nightly"]["last"] = NOW - timedelta(hours=10)
    return {
        "creator_switch": True,
        "creator_feed": {"candidates": {"a": {"first_seen": ago(3)}}, "adds": []},
        "sourcing": {"reels": {"r1": {"first_seen_at": ago(2)}}},
        "cards": [
            {"id": "EC-DRAFT-AAA", "stage": "production", "source_url": "https://www.instagram.com/reel/x/",
             "workspace": {"created_at": ago(30)},
             "variants": [{"id": "EC-DRAFT-AAA-RV1", "output": "/api/reel-workspace/media/" + "a" * 32 + ".mp4",
                           "completed_at": ago(20), "qa_status": "passed"}]},
            {"id": "EC-DRAFT-BBB", "stage": "production", "source_url": "https://www.instagram.com/reel/y/",
             "workspace": {"created_at": ago(5)},
             "variants": [{"id": "EC-DRAFT-BBB-RV1", "output": "/api/reel-workspace/media/" + "b" * 32 + ".mp4",
                           "completed_at": ago(3), "qa_status": "needs_review"}]},
        ],
        "jobs": [{"job_id": "job-1", "state": "completed", "created": (NOW - timedelta(hours=6)).timestamp(),
                  "updated": (NOW - timedelta(hours=3)).timestamp(), "workstream": "production", "archived": False}],
        "handoffs": [{"job_id": "job-1", "reel": "EC-DRAFT-BBB-RV1", "ec_card": "EC-DRAFT-BBB", "rv_id": "EC-DRAFT-BBB-RV1",
                      "output_url": "https://ai.example/bridge/files/tok/EC-DRAFT-BBB-higgsfield.mp4", "status": "attached",
                      "created_at": (NOW - timedelta(hours=3)).timestamp()}],
        "review_queue": {"items": {"EC-DRAFT-AAA-RV1": {"state": "approved", "at": ago(10)}}},
        "reel_posts": {"posts": [
            {"rv_id": "EC-DRAFT-AAA-RV1", "ec_id": "EC-DRAFT-AAA", "actor": "autopost", "status": "published", "at": ago(9),
             "published_at": ago(4), "profile_id": "p1"}]},
        "autopost": {"last": {"on": True, "waiting": []}, "rvs": {}},
        "carousel_posts": {"config": {"enabled": True}, "posts": [{"status": "published", "published_at": ago(20), "test_id": "camp_0023"}]},
        "carousel_flow": {"created": [{"test_id": "camp_0023", "at": ago(200)}],
                          "lanes": {"p1": {"lanes": [{"test_id": "camp_0023"}]}}},
        "carousel_ready": {"jobs": {}},
        "repost_pipeline": {"stories": {"s1": {"status": "published", "at": ago(5)}}},
        "stories_hold": {"on": False},
        "story_images": {"runway": {"per_day": 3}},
        "pixel_ingest": {"users": [{"account": "a", "last_read": ago(6)}], "runs": []},
        "insights": {"accounts": {}, "tests": {}},
        "phone_watch": {"offline": False, "seen_at": ago(1)},
        "stacked_net": {"at": ago(1)},
        "stacked_month": {"read_at": ago(1)},
        "sale_feed_health": {"ok": True, "read_at": ago(0.1)},
        "zernio_run": {"at": ago(0.2), "reels_rows": 12, "errors": [], "ok": True},   # lights2-1201: the read run's own result
        "auto_verdict": {"last_run": {"at": ago(0.5), "errors": []}, "runs": [{"at": ago(0.5)}]},
        "timers": timers,
        "media": None,
    }


def station(res, key):
    return next(s for s in res["stations"] if s["key"] == key)


def ids(res):
    return [c["id"] for c in res["causes"]]


class Silence(unittest.TestCase):
    def test_w0_healthy_raises_nothing(self):
        res = WD.compute(healthy(), NOW)
        bad = [s for s in res["stations"] if s["status"] not in ("ok", "low", "idle")]
        self.assertEqual([], [(s["key"], s["status"], s["sentence"]) for s in bad])
        self.assertEqual([], ids(res))

    def test_w1_carousels_silent_with_tests_waiting(self):
        raw = healthy()
        raw["carousel_posts"]["posts"] = []
        raw["carousel_flow"] = {"created": [{"test_id": f"camp_00{n}", "at": ago(21 * 24)} for n in range(23, 29)],
                                "lanes": {"p1": {"lanes": [{"test_id": f"camp_00{n}"} for n in range(23, 29)]}}}
        res = WD.compute(raw, NOW)
        s = station(res, "carousels_posted")
        self.assertEqual("silent", s["status"])
        self.assertEqual("Carousels: none posted for 21 days; 6 tests waiting; the publisher is on but has posted nothing", s["sentence"])
        self.assertIn("watch_carousels_posted", ids(res))
        c = next(c for c in res["causes"] if c["id"] == "watch_carousels_posted")
        self.assertEqual(c["label"], s["sentence"])
        self.assertFalse(c["display"])
        self.assertEqual(21 * 24, c["oldest_h"])

    def test_w1_phone_readings_missing(self):
        raw = healthy()
        raw["pixel_ingest"] = {"users": [{"account": "a", "last_read": ago(17 * 24)}], "runs": [{"counts": {"exit_country_unknown": 4}}]}
        raw["phone_watch"] = {"offline": True, "seen_at": ago(5)}
        res = WD.compute(raw, NOW)
        s = station(res, "phone_readings")
        self.assertEqual("silent", s["status"])
        self.assertTrue(s["sentence"].startswith("Phone readings: none received for 17 days"), s["sentence"])
        self.assertIn("the Insights phone is offline", s["sentence"])
        self.assertIn("watch_phone_readings", ids(res))

    def test_w2_off_by_switch(self):
        raw = healthy()
        raw["creator_switch"] = False
        raw["creator_feed"] = {"candidates": {}, "adds": []}
        raw["carousel_posts"] = {"config": {"enabled": False}, "posts": []}
        raw["stories_hold"] = {"on": True}
        raw["repost_pipeline"] = {"stories": {}}
        res = WD.compute(raw, NOW)
        for k in ("creator_feed", "carousels_posted", "stories_posted"):
            self.assertEqual("off", station(res, k)["status"], k)
            self.assertIn("off by switch", station(res, k)["sentence"])
        self.assertEqual([], ids(res))

    def test_w3_unknown_is_never_zero_or_fine(self):
        raw = healthy()
        raw["carousel_posts"] = None
        raw["stacked_net"] = None
        res = WD.compute(raw, NOW)
        for k in ("carousels_posted", "stacked_money_read"):
            s = station(res, k)
            self.assertEqual("unknown", s["status"])
            self.assertIsNone(s["n_24h"], "unknown is not zero")
            self.assertIn("unknown", s["sentence"])
        self.assertIn("watch_unknown", ids(res))
        u = next(c for c in res["causes"] if c["id"] == "watch_unknown")
        self.assertIn("Carousels", u["label"])

    def test_w4_output_resumes_clears(self):
        raw = healthy()
        raw["stacked_net"] = {"at": ago(40)}
        self.assertIn("watch_stacked_money_read", ids(WD.compute(raw, NOW)))
        raw["stacked_net"] = {"at": ago(1)}
        self.assertNotIn("watch_stacked_money_read", ids(WD.compute(raw, NOW)))


class Integrity(unittest.TestCase):
    def test_w5_shared_video_same_name_any_host(self):
        raw = healthy()
        name = "c" * 32 + ".mp4"
        raw["cards"][0]["variants"][0]["output"] = "/api/reel-workspace/media/" + name
        raw["cards"][1]["variants"][0]["output"] = "https://bot.example.com/api/reel-workspace/media/" + name
        res = WD.compute(raw, NOW)
        c = next(c for c in res["causes"] if c["id"] == "watch_shared_video")
        self.assertEqual(2, c["n"])
        self.assertIn("another Reel's video", c["label"])
        self.assertIn("EC-DRAFT-AAA:EC-DRAFT-AAA-RV1", c["refs"])

    def test_w5_shared_video_same_content(self):
        raw = healthy()
        a, b = "a" * 32 + ".mp4", "b" * 32 + ".mp4"
        raw["media"] = {a: {"size": 10, "sha": "s1"}, b: {"size": 10, "sha": "s1"}}
        self.assertIn("watch_shared_video", ids(WD.compute(raw, NOW)))
        raw["media"] = {a: {"size": 10, "sha": "s1"}, b: {"size": 11, "sha": "s2"}}
        self.assertNotIn("watch_shared_video", ids(WD.compute(raw, NOW)))

    def test_w5_handoff_not_a_video(self):
        raw = healthy()
        raw["handoffs"].append({"job_id": "job-1", "reel": "EC-DRAFT-BBB-RV2", "ec_card": "EC-DRAFT-BBB", "rv_id": "RV2",
                                "output_url": "https://ai.example/bridge/jobs/job-1", "status": "attached",
                                "created_at": (NOW - timedelta(hours=2)).timestamp()})
        raw["jobs"].append({"job_id": "job-car", "state": "completed", "created": NOW.timestamp(), "updated": NOW.timestamp(),
                            "workstream": "carousel", "archived": False})
        raw["handoffs"].append({"job_id": "job-car", "reel": "EC-1", "ec_card": "EC-1", "rv_id": None,
                                "output_url": "https://cdn.example/output/x.png", "status": "pending",
                                "created_at": (NOW - timedelta(hours=2)).timestamp()})
        res = WD.compute(raw, NOW)
        c = next(c for c in res["causes"] if c["id"] == "watch_handoff_not_video")
        self.assertEqual(1, c["n"], "the carousel image hand-off is not a Reel")
        self.assertIn("not a video file", c["label"])

    def test_w5_waiting_reel_with_no_reason(self):
        raw = healthy()
        raw["autopost"]["last"]["waiting"] = [{"rv_id": "X-RV1", "why": "something", "reason": "other", "since": ago(3)},
                                              {"rv_id": "Y-RV1", "why": "", "since": ago(3)},
                                              {"rv_id": "Z-RV1", "why": "R-POST-GATE: transcript", "reason": "transcript check", "since": ago(3)}]
        res = WD.compute(raw, NOW)
        c = next(c for c in res["causes"] if c["id"] == "watch_hold_no_reason")
        self.assertEqual(2, c["n"])
        self.assertEqual({"X-RV1", "Y-RV1"}, set(c["refs"]))


class Trace(unittest.TestCase):
    def test_w6_full_path_ok(self):
        t = WD.compute(healthy(), NOW)["trace"]
        self.assertTrue(t["ok"], t)
        self.assertNotIn("watch_trace", ids(WD.compute(healthy(), NOW)))

    def test_w6_no_full_path_names_where_newest_stopped(self):
        raw = healthy()
        raw["reel_posts"]["posts"][0]["published_at"] = ago(5 * 24)
        raw["autopost"]["last"]["waiting"] = [{"rv_id": "EC-DRAFT-BBB-RV1", "why": "R-POST-GATE: transcript", "reason": "transcript check",
                                               "since": ago(2)}]
        raw["cards"][1]["variants"][0]["qa_status"] = "passed"
        res = WD.compute(raw, NOW)
        t = res["trace"]
        self.assertFalse(t["ok"])
        self.assertEqual("checked", t["latest"]["stage"])
        self.assertIn("transcript check", t["sentence"])
        self.assertTrue(t["sentence"].startswith("No Reel went the whole way from source to posted in 3 days"), t["sentence"])
        self.assertIn("watch_trace", ids(res))


class Grouping(unittest.TestCase):
    def many(self):
        raw = healthy()
        for u in ("reels-autoloop", "reels-autopost", "reels-reel-post", "reels-carousel-post", "reels-wakes", "reels-sale-feed"):
            raw["timers"][u]["last"] = NOW - timedelta(hours=50)
        return raw

    def test_w7_more_than_five_is_one_summary(self):
        res = WD.compute(self.many(), NOW)
        self.assertGreater(res["would_fire"], 5)
        self.assertTrue(res["grouped"])
        self.assertEqual(["watch_summary"], ids(res))
        c = res["causes"][0]
        self.assertEqual(res["would_fire"], c["n"])
        self.assertEqual(res["would_fire"], len([ln for ln in c["sample"].splitlines() if ln.strip()]))

    def test_w7_five_or_fewer_one_each(self):
        raw = healthy()
        raw["timers"]["reels-autoloop"]["last"] = NOW - timedelta(hours=50)
        raw["stacked_net"] = {"at": ago(40)}
        res = WD.compute(raw, NOW)
        self.assertFalse(res["grouped"])
        self.assertEqual({"watch_timer_reels-autoloop", "watch_stacked_money_read"}, set(ids(res)))

    def test_w8_doctor_once_a_day(self):
        raw = healthy()
        raw["stacked_net"] = {"at": ago(40)}
        causes = WD.compute(raw, NOW)["causes"]
        cards = []
        fns = {"now": NOW, "wake": lambda *a: None, "card": lambda *a: cards.append(a)}
        sent = {}
        DR.route(copy.deepcopy(causes), {}, sent, fns)
        DR.route(copy.deepcopy(causes), {}, sent, fns)
        self.assertEqual(1, len(cards))
        self.assertTrue(cards[0][1].startswith("Fix with Claude: Stacked money read"))
        texts = DR.texts_for("Vincent", causes, NOW)
        self.assertEqual(1, len(texts))
        self.assertEqual([], DR.texts_for("Elle", causes, NOW), "Elle gets no watchdog texts")


class Plain(unittest.TestCase):
    def test_w9_no_numbers_for_elle_and_no_codes(self):
        raw = Grouping().many()
        raw["carousel_posts"]["posts"] = []
        raw["stacked_net"] = {"at": ago(40), "coverage": {"net_total": 2162.7}}
        raw["insights"] = {"accounts": {"ig_1": {"us_pct_est": 37.5, "at": ago(400)}}, "tests": {}}
        raw["pixel_ingest"] = {"users": [{"account": "a", "last_read": ago(400)}], "runs": []}
        for grouped in (True, False):
            r = copy.deepcopy(raw)
            if not grouped:
                r["timers"] = healthy()["timers"]
            res = WD.compute(r, NOW)
            for c in res["causes"]:
                for f in ("label", "fix", "sample"):
                    txt = str(c.get(f) or "")
                    self.assertNotRegex(txt, r"\$|2162|37\.5|37%", f)
                    self.assertIsNone(CODE.search(txt), f"{f}: {txt}")
            json.dumps(res, default=str)


class Timers(unittest.TestCase):
    def test_w10_stopped_late_failed(self):
        raw = healthy()
        raw["timers"]["reels-autopost"]["timer_active"] = "inactive"
        raw["timers"]["reels-stacked-net"]["result"] = "exit-code"
        raw["timers"]["reels-fingerprints"]["last"] = NOW - timedelta(hours=40)
        res = WD.compute(raw, NOW)
        got = {s["key"]: s for s in res["stations"] if s["key"].startswith("timer_")}
        self.assertEqual("silent", got["timer_reels-autopost"]["status"])
        self.assertIn("not running", got["timer_reels-autopost"]["sentence"])
        self.assertEqual("silent", got["timer_reels-stacked-net"]["status"])
        self.assertIn("last run failed", got["timer_reels-stacked-net"]["sentence"])
        self.assertEqual("silent", got["timer_reels-fingerprints"]["status"])
        self.assertEqual("ok", got["timer_reels-wakes"]["status"])
        raw["timers"] = None
        self.assertEqual("unknown", {s["key"]: s for s in WD.compute(raw, NOW)["stations"]}["timer_reels-wakes"]["status"])

    def test_w10_systemctl_parse(self):
        out = ("LastTriggerUSec=Sat 2026-11-28 11:10:30 UTC\nResult=success\nId=reels-autopost.timer\nActiveState=active\n\n"
               "Result=exit-code\nId=reels-autopost.service\nActiveState=inactive\n\n"
               "LastTriggerUSec=\nResult=success\nId=reels-wakes.timer\nActiveState=inactive\n")
        got = WD.parse_systemctl(out)
        self.assertEqual(datetime(2026, 11, 28, 11, 10, 30, tzinfo=timezone.utc), got["reels-autopost"]["last"])
        self.assertEqual("exit-code", got["reels-autopost"]["result"])
        self.assertEqual("active", got["reels-autopost"]["timer_active"])
        self.assertIsNone(got["reels-wakes"]["last"])


class Hook(unittest.TestCase):
    def test_w11_hook_never_stops_doctor(self):
        broken = types.SimpleNamespace(doctor_causes=mock.Mock(side_effect=RuntimeError("boom")))
        with mock.patch.dict(sys.modules, {"watchdog": broken}):
            self.assertEqual([], DR.watch_causes(NOW, True))
        ok = types.SimpleNamespace(doctor_causes=mock.Mock(return_value=[{"id": "watch_x"}]))
        with mock.patch.dict(sys.modules, {"watchdog": ok}):
            self.assertEqual([{"id": "watch_x"}], DR.watch_causes(NOW, True))
        ok.doctor_causes.assert_called_once_with(now=NOW, dry=True)
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(sys.modules, {"watchdog": ok}), \
                mock.patch.object(DR, "OUT", Path(td) / "doctor.json"):
            self.assertEqual([], DR.watch_causes(NOW, True), "a doctor run written elsewhere (a test) reads no live watchdog")
        ok.doctor_causes.assert_called_once()
        src = (ROOT / "core" / "doctor.py").read_text(encoding="utf-8")
        self.assertIn("causes += watch_causes(now, dry)", src, "run() adds the watchdog's causes")

    def test_w11_status_plain_data_and_stored(self):
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(WD, "OUT", Path(td) / "watchdog.json"), mock.patch.object(WD, "load_raw", lambda now=None: healthy()):
                res = WD.run(NOW, dry=False)
                st = WD.status()
                self.assertEqual(json.loads(json.dumps(res, default=str)), st)
                self.assertEqual({"v", "at", "stations", "integrity", "trace", "alarms", "would_fire", "grouped", "causes"} - set(st), set())
                WD.run(NOW, dry=True)
                self.assertEqual(st, WD.status(), "a dry run writes nothing")

    def test_w11_station_list_labels(self):
        keys = [s["key"] for s in WD.STATIONS]
        for k in ("creator_feed", "sources_added", "cards_made", "reels_started", "reels_finished", "reels_attached_real",
                  "review_decisions", "checks_cleared", "reels_posted", "carousels_posted", "stories_posted", "phone_readings",
                  "stacked_money_read", "hourly_judge"):
            self.assertIn(k, keys)
        for s in WD.STATIONS:
            self.assertIn(s["limit_label"], ("TARGET", "GUESS"), s["key"])
            if s.get("per_day") is not None:
                self.assertIn(s["per_day_label"], ("TARGET", "GUESS"), s["key"])
        for u, name, every, max_h, label in WD.TIMERS:
            self.assertIn(label, ("TARGET", "GUESS"), u)


if __name__ == "__main__":
    unittest.main(verbosity=2)
