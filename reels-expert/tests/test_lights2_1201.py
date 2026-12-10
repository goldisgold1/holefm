"""lights2-1201: lights that showed green or "cleared" while their part was broken (audit Dec 1 2026, AUDIT_ENG/pD/report.md).
  L1  the Zernio read run records its own result (rows, errors, payment pause); ok only when Reels were read with no error
  L2  outside services: Zernio judged on the newest read in the data + the run's errors, never the file time; a payment pause
      wakes nobody (paying is the owner's act)
  L3  tracker "zernio": red on a payment pause; not green when the health check or the read run is older than its limit
  L4  watchdog: the reads timers are ok only when the run read something with no error ("the timer fired" is not green)
  L5  Gemini, its OpenRouter fallback and Apify are on the outside-services list; off on purpose = "off by owner"; the tracker's
      scraper light = "off by owner" with the last market round, never a drift to overdue
  L6  posting lights count Reels only (Stories ride the same post file)
  L7  readings_missing / analyst_reads / pixel_phone read the ONE reads-due list (sensors_watch.reads_due); an old list is not "fine"
  L8  doctor: credits_floor no longer takes "top-up"; a paid-service cause clears only on a good read
  L9  the Board's down list (core/chain_view) carries the stop-alarm cards, Vincent only; nothing drops off the list unseen
Stubs and temp folders only: no live state is read or written (absolute paths are pre-seeded or pointed at temp).
Run: .venv/bin/python -m unittest tests.test_lights2_1201
"""
import importlib.util
import json
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
for _p in (REPO / "clients", REPO / "core"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
TMP = Path(tempfile.mkdtemp(prefix="lights2_"))


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# the doctor and the watchdog read their state folder at import: temp for these copies, and the environment is put back at once,
# so other test modules in the same run still see their own settings
_ENV = {k: os.environ.get(k) for k in ("DOCTOR_STATE_DIR", "WATCHDOG_STATE_DIR")}
os.environ["DOCTOR_STATE_DIR"] = str(TMP / "doctor")
os.environ["WATCHDOG_STATE_DIR"] = str(TMP / "watchdog")
try:
    ZRI = _load("zri_l2", "core/zernio_reads_ingest.py")
    SW = _load("sw_l2", "core/sensors_watch.py")
    ST = _load("st_l2", "core/system_tracker.py")
    WD = _load("wd_l2", "core/watchdog.py")
    DR = _load("dr_l2", "core/doctor.py")
    CV = _load("cv_l2", "core/chain_view.py")
finally:
    for _k, _v in _ENV.items():
        if _v is None:
            os.environ.pop(_k, None)
        else:
            os.environ[_k] = _v
import apify_intake as AI  # noqa: E402  (the tracker imports it by this name)

HEALTH = "/var/lib/holefm-health/status.json"
PAY_ERR = '{"error":true,"message":"Account paused: payment required","status":402}'


def now():
    return datetime.now(timezone.utc)


def ago(h):
    return (now() - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")


def fresh_dir(name):
    d = TMP / f"{name}_{time.time_ns()}"
    d.mkdir(parents=True)
    return d


# ------------------------------------------------------------------------------------------------ L1 the read run's own record
class _Stories:
    NY = timezone(timedelta(hours=-5))

    @staticmethod
    def active_profiles():
        return [{"id": "ig_a", "zernio_account_id": "z1", "platform": "instagram"},
                {"id": "ig_b", "zernio_account_id": "z2", "platform": "instagram"}]

    @staticmethod
    def _read():
        return {}

    @staticmethod
    def record(*a, **k):
        raise AssertionError("no story writes in this test")


def _reel(pid, hours_ago, views=100):
    when = (now() - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return {"_id": pid, "platformPostUrl": f"https://www.instagram.com/reel/{pid}/", "publishedAt": when, "mediaProductType": "REELS",
            "platforms": [{"platform": "instagram", "analytics": {"views": views}}]}


class L1ReadRunRecord(unittest.TestCase):
    def setUp(self):
        self.d = fresh_dir("zri")
        self.saved = (ZRI.STORE, ZRI._raw_posts, ZRI.ST)
        ZRI.STORE, ZRI.ST = self.d / "zernio_reel_reads.json", _Stories

    def tearDown(self):
        ZRI.STORE, ZRI._raw_posts, ZRI.ST = self.saved

    def rec(self):
        return json.loads((self.d / "zernio_reads_run.json").read_text(encoding="utf-8"))

    def test_l1_payment_pause_is_recorded_not_ok(self):
        def paused(zid, days=30):
            raise RuntimeError(PAY_ERR)
        ZRI._raw_posts = paused
        ZRI.STORE.write_text(json.dumps({"ig_a": {"p1": {"url": "u", "latest_at": "2026-11-30T23:50:43Z", "reads": {}}}}))
        ZRI.ingest(log=lambda *_: None)
        r = self.rec()
        self.assertFalse(r["ok"])
        self.assertTrue(r["payment"])
        self.assertEqual((0, 2, 2), (r["reels_rows"], r["accounts"], len(r["errors"])))
        self.assertIn("Account paused: payment required (402)", r["why"])
        self.assertEqual("2026-11-30T23:50:43Z", r.get("newest_read_at"), "the newest read in the data, for 'last good read'")

    def test_l1_good_run_then_bad_run_keeps_the_last_good_time(self):
        ZRI._raw_posts = lambda zid, days=30: [_reel("R" + zid, 50)]
        ZRI.ingest(log=lambda *_: None)
        good = self.rec()
        self.assertTrue(good["ok"])
        self.assertFalse(good["payment"])
        self.assertEqual(good["at"], good["last_ok_at"])

        def paused(zid, days=30):
            raise RuntimeError(PAY_ERR)
        ZRI._raw_posts = paused
        ZRI.ingest(log=lambda *_: None)
        bad = self.rec()
        self.assertFalse(bad["ok"])
        self.assertEqual(good["last_ok_at"], bad["last_ok_at"])

    def test_l1_dry_run_writes_no_record(self):
        ZRI._raw_posts = lambda zid, days=30: []
        ZRI.ingest(dry_run=True, log=lambda *_: None)
        self.assertFalse((self.d / "zernio_reads_run.json").exists())


# ------------------------------------------------------------------------------------------------ L2 + L5 outside services
class L2Services(unittest.TestCase):
    def setUp(self):
        self.d = fresh_dir("sw")
        self.saved = {k: getattr(SW, k, None) for k in ("STATE", "HEALTH", "ZRUN", "REGISTER", "_http", "_http_body", "oneoff",
                                                         "_gemini_inputs", "_apify_inputs")}
        SW.STATE, SW.HEALTH, SW.ZRUN, SW.REGISTER = self.d, self.d / "health.json", self.d / "zernio_reads_run.json", self.d / "reg.json"
        SW._http = lambda *a, **k: 200
        SW._http_body = lambda *a, **k: (404, b'{"error":"not_found"}')
        SW._gemini_inputs = lambda: (False, [])
        SW._apify_inputs = lambda: (False, {"apify_on": True}, {"rounds": [{"at": "2026-11-30T10:00:00Z"}]})
        self.woken = []
        SW.oneoff = lambda key, *a, **k: self.woken.append(key) or True
        (self.d / "health.json").write_text(json.dumps({"checks": {"zernio_stale": []}}))
        # the read file was just rewritten (fresh file time) but its newest read is 12 h old: the Dec 1 payment pause
        (self.d / "zernio_reel_reads.json").write_text(json.dumps(
            {"ig_a": {"p1": {"url": "u1", "latest_at": ago(12), "reads": {}}}}))
        (self.d / "zernio_reads_run.json").write_text(json.dumps(
            {"at": ago(0.1), "accounts": 2, "reels_rows": 0, "errors": [f"ig_a: {PAY_ERR}", f"ig_b: {PAY_ERR}"],
             "why": "Account paused: payment required (402)", "payment": True, "ok": False}))
        (self.d / "reel_labels.json").write_text(json.dumps({"labels": {
            "a": {"at": ago(3), "format": "talking"},
            "b": {"at": ago(1), "error": "RuntimeError: Gemini 402: Your prepayment credits are depleted."}}}))

    def tearDown(self):
        for k, v in self.saved.items():
            if v is not None:
                setattr(SW, k, v)

    def test_l2_zernio_down_on_payment_although_the_file_is_fresh(self):
        st = SW.services(now(), {}, True)["state"]
        self.assertEqual("down", st["zernio"]["status"], st["zernio"])
        self.assertIn("payment required", st["zernio"]["detail"])
        self.assertTrue(st["zernio"].get("payment"))

    def test_l2_payment_pause_wakes_nobody_other_outages_still_do(self):
        prev = {"services": {"state": {"zernio": {"status": "down", "down_since": ago(1)},
                                       "stacked": {"status": "down", "down_since": ago(1)}}}}
        SW.services(now(), prev, False)
        self.assertFalse([k for k in self.woken if "zernio" in k], self.woken)
        self.assertTrue([k for k in self.woken if "stacked" in k], self.woken)
        reg = json.loads((self.d / "reg.json").read_text())
        z = next(s for s in reg["services"] if s["id"] == "zernio")
        self.assertIn("Vincent", z["acts"])

    def test_l5_gemini_fallback_and_apify_on_the_list(self):
        st = SW.services(now(), {}, True)["state"]
        self.assertEqual(("down", True), (st.get("gemini", {}).get("status"), st.get("gemini", {}).get("payment")), st.get("gemini"))
        self.assertEqual("off", st.get("gemini_fallback", {}).get("status"), st.get("gemini_fallback"))
        self.assertIn("off by owner", st["gemini_fallback"]["detail"])
        self.assertEqual("off", st.get("apify", {}).get("status"), st.get("apify"))
        self.assertIn("off by owner", st["apify"]["detail"])
        self.assertIn("Nov 30", st["apify"]["detail"])

    def test_l2_zernio_rules(self):
        reads = {"a": {"p": {"latest_at": ago(0.4)}}}
        okrun = {"at": ago(0.2), "reels_rows": 9, "errors": [], "ok": True}
        self.assertEqual("ok", SW.zernio_service(now(), reads, okrun, [])[0])
        self.assertEqual("warn", SW.zernio_service(now(), reads, None, [])[0], "no run result = not known to be fine")
        self.assertEqual("down", SW.zernio_service(now(), {"a": {"p": {"latest_at": ago(13)}}}, okrun, [])[0])
        part = {"at": ago(0.2), "reels_rows": 5, "errors": ["ig_b: timeout"], "why": "timeout", "payment": False}
        self.assertEqual("warn", SW.zernio_service(now(), reads, part, [])[0])

    def test_l5_gemini_rules(self):
        n = now()
        ok_then_pay = {"a": {"at": ago(5)}, "b": {"at": ago(1), "error": "Gemini 402: prepayment credits are depleted"}}
        self.assertEqual(("down", True), SW.gemini_service(n, ok_then_pay)[::2])
        pay_then_ok = {"a": {"at": ago(5), "error": "Gemini 402: prepayment credits are depleted"}, "b": {"at": ago(1)}}
        self.assertEqual("ok", SW.gemini_service(n, pay_then_ok)[0])
        self.assertEqual("unknown", SW.gemini_service(n, {"a": {"at": ago(100)}})[0], "nothing asked in 48 h is not 'up'")

    def test_l5_apify_and_fallback_rules(self):
        n = now()
        self.assertEqual("off", SW.apify_service(n, False, {}, {})[0])
        self.assertIn("none yet", SW.apify_service(n, False, {}, {})[1])
        self.assertEqual("ok", SW.apify_service(n, True, {"apify_on": True}, {})[0])
        self.assertEqual("unknown", SW.apify_service(n, None, None, None)[0])
        self.assertEqual("off", SW.fallback_service(n, False, [])[0])
        self.assertEqual(("down", True), SW.fallback_service(n, True, [{"at": ago(1), "result": "OpenRouter 402 This request requires "
                                                                                                    "at least $1.00 in balance"}])[::2])


# ------------------------------------------------------------------------------------------------ L7 the one reads-due list
class L7ReadsDue(unittest.TestCase):
    def test_l7_reads_due_lists_what_is_missing(self):
        n = now()
        posts = [{"status": "published", "test_id": "T1", "post_url": "u1", "published_at": ago(60), "profile_id": "p1"},
                 {"status": "published", "test_id": "T1", "post_url": "u2", "published_at": ago(30), "profile_id": "p1"},
                 {"status": "published", "test_id": "T1", "post_url": "u3", "published_at": ago(15 * 24), "profile_id": "p1"},
                 {"status": "published", "test_id": "T2", "post_url": "u4", "published_at": ago(70), "profile_id": "p1"}]
        by_url = {"u4": {"reads": {"48": {"views": 300, "profileViews": 4}}}}
        ins = {"tests": {"T2": {"us_pct_est": 41.0}}}
        rows = SW.reads_due(n, posts, by_url, [{"id": "T1"}, {"id": "T2"}], {"p1": {"ig_handle": "a"}}, ins)
        got = {r["url"]: r["missing"] for r in rows}
        self.assertEqual({"u1", "u4"}, set(got), "only Reels 48 h to 14 days old")
        self.assertEqual(["views at 48 h", "US share", "profile visits"], got["u1"])
        self.assertEqual([], got["u4"])


# ------------------------------------------------------------------------------------------------ tracker helpers
class TrackerBase(unittest.TestCase):
    def setUp(self):
        self.d = fresh_dir("st")
        self.saved = (ST.STATE, ST.QUEUE, AI.SWITCH_HOOK, AI.USAGE)
        ST.STATE, ST.QUEUE = self.d, self.d / "no-queue.sqlite"

    def tearDown(self):
        ST.STATE, ST.QUEUE, AI.SWITCH_HOOK, AI.USAGE = self.saved

    def put(self, name, doc):
        (self.d / name).write_text(json.dumps(doc), encoding="utf-8")

    def cx(self, health=None, biz=None):
        cx = ST.Ctx()
        cx.cfg = {"business": {"reels_per_day": 3}}
        cx.seen = set()
        cx._j[HEALTH] = health
        if biz is not None:
            cx._biz = {"_t": time.time(), **biz}
        return cx


# ------------------------------------------------------------------------------------------------ L3 tracker zernio
class L3TrackerZernio(TrackerBase):
    C = {"yellow_sync_h": 6, "yellow_token_days": 14}

    def light(self, run, health_age_h=0.02):
        if run is not None:
            self.put("zernio_reads_run.json", run)
        h = {"checked_at": time.time() - health_age_h * 3600, "checks": {"zernio_stale": [], "zernio_archived_skipped": []}}
        return ST.CHECKS["zernio"](self.cx(health=h), self.C)

    def test_l3_payment_pause_is_red(self):
        r = self.light({"at": ago(0.1), "reels_rows": 0, "errors": [PAY_ERR], "why": "Account paused: payment required (402)",
                      "payment": True, "ok": False, "last_ok_at": None, "newest_read_at": ago(12)})
        self.assertEqual("red", r["status"], r)
        self.assertIn("payment", r["face"])
        self.assertIn("last good read 12 h ago", r["face"])
        r = self.light({"at": ago(0.1), "reels_rows": 0, "errors": [PAY_ERR], "payment": True, "ok": False, "last_ok_at": None})
        self.assertNotIn("never ago", r["face"])

    def test_l3_old_health_check_is_not_green(self):
        r = self.light({"at": ago(0.1), "reels_rows": 12, "errors": [], "ok": True, "last_ok_at": ago(0.1)}, health_age_h=7)
        self.assertEqual("yellow", r["status"], r)

    def test_l3_no_run_result_is_not_green_and_a_good_run_is(self):
        self.assertEqual("yellow", self.light(None)["status"])
        r = self.light({"at": ago(0.1), "reels_rows": 12, "errors": [], "ok": True, "last_ok_at": ago(0.1)})
        self.assertEqual("green", r["status"], r)


# ------------------------------------------------------------------------------------------------ L4 watchdog timers
class L4WatchdogTimers(unittest.TestCase):
    NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)

    def raw(self, zrun, sale=None):
        t = {u: {"timer_active": "active", "last": self.NOW - timedelta(minutes=5), "result": "success"} for u, *_ in WD.TIMERS}
        return {"timers": t, "zernio_run": zrun, "sale_feed_health": sale or {"ok": True, "read_at": self.at(0.1)}}

    def at(self, h):
        return (self.NOW - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def timer(self, raw, unit):
        return next(s for s in WD.compute(raw, self.NOW)["stations"] if s["key"] == f"timer_{unit}")

    def test_l4_zernio_reads_fired_but_read_nothing_is_an_alarm(self):
        s = self.timer(self.raw({"at": self.at(0.1), "reels_rows": 0, "errors": [PAY_ERR],
                                 "why": "Account paused: payment required (402)", "payment": True}), "reels-zernio-reads")
        self.assertEqual("silent", s["status"], s)
        self.assertIn("payment required", s["sentence"])

    def test_l4_zernio_reads_ok_only_with_rows_and_no_error(self):
        s = self.timer(self.raw({"at": self.at(0.1), "reels_rows": 12, "errors": []}), "reels-zernio-reads")
        self.assertEqual("ok", s["status"], s)
        self.assertEqual("unknown", self.timer(self.raw(None), "reels-zernio-reads")["status"], "no record = unknown, never fine")
        old = self.timer(self.raw({"at": self.at(5), "reels_rows": 12, "errors": []}), "reels-zernio-reads")
        self.assertEqual("silent", old["status"], "a record older than the timer's limit is no proof of this run")

    def test_l4_sale_feed_failed_read_is_an_alarm(self):
        s = self.timer(self.raw({"at": self.at(0.1), "reels_rows": 3, "errors": []},
                                {"ok": False, "error": "connection refused", "read_at": self.at(2)}), "reels-sale-feed")
        self.assertEqual("silent", s["status"], s)


# ------------------------------------------------------------------------------------------------ L5 tracker scraper + services box
class L5TrackerSwitches(TrackerBase):
    def test_l5_scraper_off_by_owner_with_last_round(self):
        self.put("sourcing.json", {"handles": {"a": {"last_scrape": ago(30 * 24)}}, "reels": {}})
        AI.SWITCH_HOOK = lambda: False
        AI.USAGE = self.d / "apify_usage.json"
        self.put("apify_usage.json", {"days": {}, "rounds": [{"at": "2026-11-30T10:00:00Z", "reason": "x"}]})
        r = ST.CHECKS["scraper"](self.cx(), {"red_below_pct": 70, "yellow_below_pct": 90, "fresh_h": 72})
        self.assertEqual("grey", r["status"], r)
        self.assertIn("off by owner", r["face"])
        self.assertIn("Nov 30", r["face"])

    def services(self, rows, at_h=0.1):
        self.put("sensors_watch.json", {"at": ago(at_h), "services": {"state": rows}})
        return ST.CHECKS["outside_services"](self.cx(), {})

    def ok(self, name):
        return {"status": "ok", "detail": "fine", "down_min": 0, "name": name}

    def test_l5_services_box_names_off_by_owner_and_payment(self):
        rows = {k: self.ok(k) for k in ("stacked", "higgsfield", "wavespeed", "holeai", "relay", "oauth")}
        rows["zernio"] = {"status": "down", "detail": "paused", "down_min": 40, "payment": True, "name": "Zernio (posting + Reel reads)"}
        rows["apify"] = {"status": "off", "detail": "off by owner", "down_min": 0, "name": "Apify (competitor scraping)"}
        r = self.services(rows)
        self.assertEqual("red", r["status"])
        self.assertIn("payment", r["face"])
        self.assertIn("off by owner: Apify (competitor scraping)", r["face"])

    def test_l5_off_is_not_counted_as_up_and_unknown_is_not_green(self):
        rows = {k: self.ok(k) for k in ("stacked", "higgsfield", "wavespeed", "holeai", "relay", "oauth", "zernio")}
        rows["apify"] = {"status": "off", "detail": "off by owner", "down_min": 0, "name": "Apify (competitor scraping)"}
        r = self.services(rows)
        self.assertEqual("green", r["status"], r)
        self.assertIn("all 7", r["face"])
        self.assertIn("off by owner", r["face"])
        rows["gemini"] = {"status": "unknown", "detail": "nothing asked", "down_min": 0, "name": "Gemini (Reel descriptions)"}
        self.assertEqual("yellow", self.services(rows)["status"])
        self.assertEqual("grey", self.services(rows, at_h=2)["status"], "a 2 h old check is not shown as a colour")


# ------------------------------------------------------------------------------------------------ L6 posting counts Reels only
class L6ReelsOnly(TrackerBase):
    def posts(self):
        reels = [{"status": "published", "published_at": ago(30 + 10 * i), "profile_id": "p1", "rv_id": f"RV{i}", "actor": "autopost"}
                 for i in range(10)]
        stories = [{"status": "published", "published_at": ago(1 + 5 * i), "profile_id": "p1", "content_type": "story", "kind": "bonus",
                    "actor": "repost_pipeline"} for i in range(7)]
        self.put("reel_posts.json", {"posts": reels + stories})

    BIZ = {"accounts_stage": {"accounts": [{"handle": "@a", "profile_id": "p1", "stage": "production", "production_clusters": 1}]},
           "portfolio": {"accounts": []}, "account_progress": [], "tests": []}

    def test_l6_production_posts_counts_reels_not_stories(self):
        self.posts()
        r = ST.CHECKS["production_posts"](self.cx(biz=self.BIZ), {"red_below_pct": 25, "yellow_below_pct": 75})
        self.assertTrue(r["face"].startswith("10 of 21"), r["face"])
        self.assertEqual("red" if 100 * 10 / 21 < 25 else "yellow", r["status"])

    def test_l6_ig_posting_last_reel_not_last_story(self):
        self.posts()
        r = ST.CHECKS["ig_posting"](self.cx(), {"red_no_post_h": 24, "yellow_no_post_h": 12})
        self.assertEqual("red", r["status"], r)

    def test_l6_account_light_counts_reels(self):
        self.posts()
        r = ST.account_stage(self.cx(biz=self.BIZ), {"params": {"handle": "@a"}, "red_above": 48})
        self.assertIn("10 of 21 Reels", r["face"])


# ------------------------------------------------------------------------------------------------ L7 tracker read lights
class L7TrackerReads(TrackerBase):
    def due(self, rows, at_h=0.1):
        self.put("sensors_watch.json", {"at": ago(at_h), "pixel": {"due_at": ago(at_h), "due_reels": rows}})

    ROWS = [{"test_id": "camp_9", "account": "a", "url": "u1", "age_h": 70, "missing": ["US share", "profile visits"]},
            {"test_id": "camp_9", "account": "a", "url": "u2", "age_h": 80, "missing": ["views at 48 h", "US share", "profile visits"]}]
    BIZ = {"tests": [], "production_health": {"groups": []}}

    def test_l7_readings_missing_counts_a_live_test_past_its_window(self):
        self.due(self.ROWS)
        r = ST.CHECKS["readings_missing"](self.cx(biz=self.BIZ), {"red_over_h": 48})
        self.assertEqual("yellow", r["status"], r)
        self.assertIn("US share", r["face"])
        self.assertNotIn("camp_", r["face"], "no codes on screen")

    def test_l7_an_old_list_is_not_green(self):
        self.due([], at_h=3)
        r = ST.CHECKS["readings_missing"](self.cx(biz=self.BIZ), {"red_over_h": 48})
        self.assertEqual("grey", r["status"], r)

    def test_l7_analyst_reads_uses_the_shared_list(self):
        self.due(self.ROWS)
        self.put("dash_cache.json", {"reads_due": []})
        r = ST.CHECKS["analyst_reads"](self.cx(), {"red_over_h": 24})
        self.assertEqual("red", r["status"], r)

    def test_l7_pixel_phone_red_when_offline_and_phone_reads_due(self):
        self.due(self.ROWS)
        self.put("dash_cache.json", {"reads_due": []})
        self.put("pixel_reader_ingest.json", {"received_at": ago(100), "runs": [{"at": ago(100)}]})
        r = ST.CHECKS["pixel_phone"](self.cx(), {})
        self.assertEqual("red", r["status"], r)


# ------------------------------------------------------------------------------------------------ L8 doctor
NOTE = ("Dec 1 11:05 ICT: no new action. Vincent already has the asks (Zernio pay, Gemini/WaveSpeed top-up, C5 sources by Dec 3) on "
        "Inbox. Analyst so")
HF = "No jobs drafted. Block: Higgsfield balance 65.76 credits, below the 150 video-render floor (problem PB-B3CE55D47F). Vincent must top up"


class L8Doctor(unittest.TestCase):
    NOW = datetime(2026, 12, 1, 11, 50, tzinfo=timezone.utc)

    def test_l8_payment_note_is_not_higgsfield_credits(self):
        self.assertEqual("paid_service", (DR.classify(NOTE) or {}).get("id"))
        self.assertEqual("credits_floor", (DR.classify(HF) or {}).get("id"), "the Higgsfield floor note keeps its cause")

    def test_l8_a_higgsfield_render_does_not_clear_a_payment_pause(self):
        item = {"source": "ask", "ref": "chief:stuck:x", "bot": "chief", "age_h": 7, "text": NOTE, "model": "M1"}
        causes = DR.group([item], self.NOW)
        acts = []
        fns = {"wake": lambda *a: acts.append(a) or True, "card": lambda *a: acts.append(a) or True, "now": self.NOW}
        DR.route(causes, {"render_attached_24h": True, "caption_gate_off": True, "source_pack_ok": True, "paid_ok": False}, {}, fns)
        self.assertFalse(causes[0]["cleared"], causes[0])
        DR.route(causes, {"render_attached_24h": True, "paid_ok": True}, {}, fns)
        self.assertTrue(causes[0]["cleared"], "a good read clears it")

    def test_l8_paid_ok_needs_a_fresh_register_with_no_payment_pause(self):
        n = self.NOW
        at = (n - timedelta(minutes=10)).isoformat()
        self.assertFalse(DR.paid_ok({"at": at, "services": [{"id": "zernio", "payment": True}]}, n))
        self.assertTrue(DR.paid_ok({"at": at, "services": [{"id": "zernio", "payment": False}]}, n))
        self.assertFalse(DR.paid_ok({"at": (n - timedelta(hours=3)).isoformat(), "services": [{"id": "zernio"}]}, n), "old = not a read")
        self.assertFalse(DR.paid_ok(None, n), "missing = not cleared")
        # Dec 1 13:34: a register written by the old check carried no payment field and was read as "no payment" (cleared by proxy)
        self.assertFalse(DR.paid_ok({"at": at, "services": [{"id": "zernio", "status": "ok"}]}, n), "no payment field = not known")
        self.assertFalse(DR.paid_ok({"at": at, "services": [{"id": "zernio", "payment": False}, {"id": "stacked"}]}, n))


# ------------------------------------------------------------------------------------------------ L9 Board down list
class L9BoardDown(unittest.TestCase):
    NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
    SRC = {"stats": {"doctor": [{"label": "parked by the producer", "n": 80, "owner": "producer", "overdue": True, "cleared": False}],
                     "lines": {"M1": [{"key": "pvr", "value": None, "state": "red"}]}},
           "scorecard": {"outputs": [{"key": "pv", "label": "Profile visits", "value_label": "Not measured", "detail": "Pixel silent 470 h"}]},
           "stop_alarms": [{"title": "Readings stopped: Zernio views and reach, no good read for 10 h", "check": "readings"},
                           {"title": "Readings stopped: the Insights phone, no good read since Nov 12", "check": "phone"}]}

    def test_l9_stop_alarms_lead_vincents_down_list(self):
        out = CV.build("Vincent", self.SRC, self.NOW)
        texts = [x["text"] for x in out["down"]]
        self.assertTrue(texts and "Zernio" in texts[0], out["down"])
        self.assertFalse([x for x in out["down"] if x["name"] == "Phone"], "the phone's stop card says it once")
        plain = CV.build("Vincent", dict(self.SRC, stop_alarms=[]), self.NOW)
        self.assertTrue([x for x in plain["down"] if x["name"] == "Phone"], "without a phone stop card the Phone line stays")
        elle = CV.build("Elle", self.SRC, self.NOW)
        self.assertFalse([x for x in elle["down"] if "Zernio" in x["text"]], "stop alarms are Vincent's cards")

    def test_l9_nothing_drops_off_unseen(self):
        src = dict(self.SRC, stop_alarms=[{"title": f"Alarm {i}", "check": "empty_queue"} for i in range(7)])
        down = CV.build("Vincent", src, self.NOW)["down"]
        self.assertEqual(5, len(down))
        self.assertIn("more down", down[-1]["text"])

    def test_l9_stop_alarm_rows_reads_open_ceo_cards_only(self):
        doc = {"tasks": [
            {"source_key": "manual:v231-postfail-cf51d39a51af", "owner": "ceo", "status": "planned", "title": "A Reel failed to post",
             "created_at": "2026-12-01T10:40:13Z"},
            {"source_key": "manual:v231-reads-zernio-none", "owner": "ceo", "status": "cancelled", "title": "dup", "created_at": "x"},
            {"source_key": "manual:v231-reads-phone-20261111T214653Z", "owner": "ceo", "status": "planned", "title": "phone",
             "created_at": "2026-12-01T10:43:56Z"},
            {"source_key": "manual:v230-tri-small-PB-6B8257087D", "owner": "ceo", "status": "planned", "title": "triage", "created_at": "y"}]}
        rows = CV.stop_alarm_rows(doc)
        self.assertEqual(["A Reel failed to post", "phone"], [r["title"] for r in rows], "posting stops lead, then readings")
        self.assertEqual("phone", rows[1]["check"])
        doc["tasks"].append({"source_key": "manual:v231-biolink-d5f01b432e30", "owner": "ceo", "status": "planned", "title": "no bio link",
                             "created_at": "2026-12-01T11:07:56Z"})
        self.assertEqual("no bio link", CV.stop_alarm_rows(doc)[-1]["title"], "the newest card is not first by age alone")


if __name__ == "__main__":
    unittest.main()
