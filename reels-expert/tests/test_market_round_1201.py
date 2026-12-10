"""fix1201 scrape (owner Dec 1 2026, via the coordinator): "the data we have is enough to map the market for the next two months, so
constant scraping stops".
  1. ONE off switch for competitor Reel + profile scraping (the Apify actors): state/upstream.json switches.market_scrape, read by
     apify_intake.scrape_on (absent = as before, false = off, unreadable = off). Every Apify call (apify_intake.call) refuses while it
     is off, before any spend or record; the scheduled Sourcing scrape (Apify AND its burner fallback) and the creator feed stop.
     A read a person asked for by hand (Refresh now, the first read of a creator a person added) still runs; a machine add does not.
     The daily read of our own accounts (core/own_profile.py, burner) keeps running.
  2. apify_intake.market_round(reason, by, targets=None): ONE bounded "map the market" round on demand (later: triggers), only the
     creators behind our verticals and the open piles, or the target list it is given; a fixed cap per round, never above the day's or
     the month's Apify dollars left; every round logged with its reason and cost; returns what it did and what it cost.
  3. The sourcing status carries one plain line: scraping is off + the date, reason and result of the last round + the month's dollars.
Temp folders only; Apify, the burner and the profile pictures are stubs (the real burner is sealed off); no live file is written.
Run: python -m unittest tests.test_market_round_1201"""
import fcntl, json, os, shutil, sys, tempfile, types, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mr1201-"))
for k in ("APIFY_STATE_DIR", "SOURCING_STATE_DIR", "UPBANK_STATE_DIR", "CREATOR_FEED_STATE_DIR", "CREATOR_SCREEN_STATE_DIR",
          "VERTICALS_STATE_DIR", "MT_STATE_DIR", "BP_STATE_DIR"):
    os.environ[k] = str(TMP)
os.environ["OWN_PROFILE_STATE_DIR"] = str(TMP / "own")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
sys.modules["problems"] = types.SimpleNamespace(log=lambda **k: {"id": "P"})
import apify_intake as AI  # noqa: E402
import sourcing as SO  # noqa: E402
import creator_feed as CF  # noqa: E402
import upstream_switches as US  # noqa: E402
import verticals as V  # noqa: E402
import own_profile as OP  # noqa: E402
import story_inspo as SI  # noqa: E402
import carousel_sources as CSRC  # noqa: E402

for mod in (AI, SO, CF, V):
    assert str(mod.STATE).startswith(str(TMP)), f"{mod.__name__} must never touch live state"
assert str(US.STATE).startswith(str(TMP)) and str(OP.STATE).startswith(str(TMP))


class _Sealed:
    def __init__(self, *a, **k):
        raise AssertionError("test: the real burner browser must never open")


def _no_api(path):
    raise AssertionError(f"test: the local AdsPower API must never be called ({path})")


SI.Burner, SI._api = _Sealed, _no_api                  # nothing in here may open the real burner or touch AdsPower
CSRC.research_soon = lambda now=None: "test: burner held"
US.RULES = TMP / "no_rules.json"                      # no rule of record is live in here
AI.settings = lambda: dict(AI.DEFAULTS)                # never the live trend_settings.json
NOW = datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)
AI._now = lambda: NOW                                  # the ledger's day and month
ago = lambda **kw: (NOW - timedelta(**kw)).strftime("%Y-%m-%dT%H:%M:%SZ")
CALLS = []
FAIL_REELS = {"on": False}
REEL, PROF = AI.DEFAULTS["apify_reel_actor"], AI.DEFAULTS["apify_profile_actor"]


def hook(actor, payload, max_items):
    CALLS.append((actor, sorted(payload.get("username") or payload.get("usernames") or [])))
    if "reel" in actor:
        if FAIL_REELS["on"]:
            raise RuntimeError("Apify 500: stub outage")
        return [{"shortCode": f"N{h[:4]}{i:02d}x", "type": "Video", "ownerUsername": h, "videoPlayCount": 900 + i,
                 "timestamp": (NOW - timedelta(days=i + 1)).isoformat(), "videoDuration": 9.0, "caption": "c"}
                for h in payload.get("username") or [] for i in range(6)]
    return []                                         # profile / related readers: nothing back (the call itself is what counts)


def reels_of(h, n, labels=None, lab=None):
    out = {}
    for i in range(n):
        code = f"R{h[:5]}{i:02d}"
        out[code] = {"code": code, "creator": h, "url": f"https://www.instagram.com/reel/{code}/", "posted_at": ago(days=10 + i),
                     "views": 1000, "media": {}}
        if labels is not None and lab is not None:
            labels[code] = dict(lab)
    return out


C5 = {"format": "talking_to_camera", "desire": "singled_out_a_personal_invitation_to_him", "v": 3, "at": ago(days=3)}
PILE = {"format": "talking_to_camera", "desire": "playful_double_meaning_tease", "v": 3, "at": ago(days=3)}
NOFMT = {"error": "RuntimeError: Gemini 402", "tries": 1, "at": ago(days=1)}
OTHER = {"format": "other", "v": 3, "at": ago(days=3)}   # labelled, but sorts to no vertical and no pile


def seed(handles: dict, reels: dict | None = None):
    d = SO._empty()
    for h, extra in handles.items():
        d["handles"][h] = {"handle": h, "added_by": "Vincent", "added_at": ago(days=40), "status": "ok", **extra}
    d["reels"] = dict(reels or {})
    SO._write(d)


def switch(value):
    p = TMP / "upstream.json"
    if value is None:
        p.unlink(missing_ok=True)
    elif value == "garbage":
        p.write_text("{", encoding="utf-8")
    else:
        US.set_switch("market_scrape", bool(value), by="test", why="test", state_dir=TMP)


def usage_today() -> dict:
    return (AI.usage()["days"].get(NOW.date().isoformat()) or {})


def rounds() -> list:
    return AI.usage().get("rounds") or []


class Base(unittest.TestCase):
    def setUp(self):
        AI.CALL_HOOK, AI.RUN_COST_HOOK, AI.IMG_HOOK = hook, (lambda a, s: None), (lambda u: None)
        SO.SCRAPE_HOOK = None
        FAIL_REELS["on"] = False
        V.LABELS_HOOK = None
        for p in (AI.USAGE, AI.CANDS, TMP / "upstream.json", SO.STORE, TMP / "creator_feed.json"):
            p.unlink(missing_ok=True)
        US.forget()
        CALLS.clear()


class Switch(Base):
    def test_01_off_refuses_every_apify_call_before_any_spend(self):
        switch(False)
        self.assertFalse(AI.scrape_on())
        with self.assertRaises(AI.ScrapeOff):
            AI.call(REEL, {"username": ["a"], "resultsLimit": 30}, 30)
        with self.assertRaises(AI.ScrapeOff):
            AI.call(PROF, {"usernames": ["a"]}, 1)
        self.assertEqual(CALLS, [], "no Apify run is started")
        u = AI.usage()
        self.assertEqual((u.get("fails"), u.get("paused_until"), u["days"]), (0, None, {}), "a refusal is not a failed or a paid call")

    def test_02_absent_switch_is_as_before_unreadable_is_off(self):
        switch(None)
        self.assertTrue(AI.scrape_on(), "no switch written: scraping runs as before")
        AI.call(PROF, {"usernames": ["a"]}, 1)
        self.assertEqual(len(CALLS), 1)
        switch("garbage")
        self.assertFalse(AI.scrape_on(), "a switch file that cannot be read keeps the money safe")
        with self.assertRaises(AI.ScrapeOff):
            AI.call(PROF, {"usernames": ["a"]}, 1)
        switch(None)                                  # the house writer never overwrites an unreadable file: a person clears it
        switch(True)
        self.assertTrue(AI.scrape_on())
        switch(False)
        self.assertFalse(AI.scrape_on())
        log = json.loads((TMP / "upstream.json").read_text())["switch_log"]
        self.assertEqual(log[-1]["name"], "market_scrape", "the switch is the house switch file, logged with who and why")

    def test_03_scheduled_sourcing_scrape_stops_but_by_hand_reads_run(self):
        switch(False)
        seed({"old1": {"last_scrape": ago(days=5), "last_try_at": ago(days=5)},                   # due by cadence: machine schedule
              "mach": {"added_by": "machine:creator_feed", "last_scrape": None, "status": "new"},  # machine add, never read
              "mkt": {"added_by": "Market machine", "last_scrape": None, "status": "new"},
              "newv": {"added_by": "Vincent", "last_scrape": None, "status": "new"},              # Vincent added her: by hand
              "refr": {"last_scrape": ago(days=1), "last_try_at": ago(days=1), "manual_refresh_at": ago(hours=1)}})  # Refresh now
        SO.tick(log=lambda *a: None, now=NOW)
        self.assertEqual([h for a, h in CALLS if a == REEL], [["newv", "refr"]], CALLS)
        self.assertTrue(all(h == ["newv", "refr"] for a, h in CALLS), f"nothing but the asked creators is read: {CALLS}")
        hs = SO.load()["handles"]
        self.assertEqual(hs["old1"]["last_try_at"], ago(days=5), "a scheduled creator is not read")
        self.assertFalse(hs["mach"].get("last_try_at") or hs["mkt"].get("last_try_at"), "a machine add waits")
        self.assertEqual(hs["newv"]["status"], "ok")
        CALLS.clear()                                 # the by-hand ones are done: the next run reads nobody and says so
        out = SO.tick(log=lambda *a: None, now=NOW + timedelta(minutes=10))
        self.assertEqual(CALLS, [])
        self.assertIn("off", str(out.get("off")).lower(), out)

    def test_04_no_burner_fallback_while_off(self):
        switch(False)
        seed({"old1": {"last_scrape": ago(days=5), "last_try_at": ago(days=5)}})
        seen = []
        SO.SCRAPE_HOOK = lambda h: seen.append(h) or {"objs": [], "html": ""}
        out = SO.tick(log=lambda *a: None, now=NOW)
        self.assertEqual((seen, CALLS), ([], []), out)
        self.assertIn("off", str(out.get("off")).lower(), out)

    def test_05_switched_off_meanwhile_never_falls_back_to_the_burner(self):
        seed({"old1": {"last_scrape": ago(days=5), "last_try_at": ago(days=5)}})
        real = SO._scrape_on
        SO._scrape_on = lambda: True                  # Sourcing read the switch as on; Apify reads it off a moment later
        switch(False)
        try:
            out = SO.tick(log=lambda *a: None, now=NOW)
        finally:
            SO._scrape_on = real
        self.assertEqual(CALLS, [])
        self.assertNotIn("waiting", out, f"the burner path was entered: {out}")
        self.assertIn("off", str(out.get("off")).lower(), out)

    def test_06_creator_feed_stops(self):
        switch(False)
        seed({"seed1": {"last_scrape": ago(days=1)}})
        doc = json.loads((TMP / "upstream.json").read_text())
        doc["switches"]["creator_feed"] = True
        (TMP / "upstream.json").write_text(json.dumps(doc))
        US.forget()
        out = CF.run(now=NOW, log=lambda *a: None)
        self.assertFalse(out.get("ran"), out)
        self.assertIn("off", str(out.get("why")).lower(), out)
        self.assertEqual(CALLS, [])

    def test_07_own_accounts_daily_read_keeps_running(self):
        switch(False)
        OP.FETCH_HOOK = lambda h: {"objs": [], "html": "<html></html>"}
        real = OP.accounts_live
        OP.accounts_live = lambda: [{"handle": "ourgirl", "profile_id": "p1", "model": "M1"}]
        try:
            out = OP.run(now=NOW, log=lambda *a: None)
        finally:
            OP.FETCH_HOOK, OP.accounts_live = None, real
        self.assertEqual([r["handle"] for r in out.get("read") or []], ["ourgirl"], out)
        self.assertEqual(CALLS, [])


def map_seed(extra: dict | None = None):
    labels, reels = {}, {}
    reels.update(reels_of("vert", 3, labels, C5))
    reels.update(reels_of("pile", 2, labels, PILE))
    reels.update(reels_of("unsrt", 4, labels, OTHER))
    reels.update(reels_of("failed", 4, labels, NOFMT))
    reels.update(reels_of("nolab", 4))
    reels.update(reels_of("fresh", 5, labels, C5))
    reels.update(reels_of("gone", 5, labels, C5))
    reels.update(reels_of("stuck", 5, labels, C5))
    old = {"last_scrape": ago(days=20), "last_try_at": ago(days=20)}
    hs = {"vert": old, "pile": old, "unsrt": old, "failed": old, "nolab": old, "fresh": {"last_scrape": ago(days=2), "last_try_at": ago(days=2)},
          "gone": {**old, "removed_at": ago(days=1)},
          "stuck": {**old, "status": "empty", "empty_cause": "restricted", "empty_runs": 2},
          "mach": {"added_by": "machine:creator_feed", "last_scrape": None, "status": "new"}}
    hs.update(extra or {})
    seed(hs, reels)
    V.LABELS_HOOK = lambda: labels
    AI._write(AI.CANDS, {"cands": {"cand1": {"handle": "cand1", "via": ["vert", "pile"]}}})   # an unread related account: a scheduled
    return labels                                                                           # scrape would buy her profile; a round must not


class Round(Base):
    def test_08_round_reads_only_the_creators_behind_verticals_and_open_piles(self):
        labels = map_seed()
        vl = V.verticals()
        self.assertEqual(V.assign(labels["Rvert00"], "Rvert00", vl), "C5", "precondition: a vertical Reel")
        self.assertTrue(V.assign(labels["Rpile00"], "Rpile00", vl).startswith("open:"), "precondition: an open-pile Reel")
        self.assertEqual(V.assign(labels["Runsrt00"], "Runsrt00", vl), "unsorted", "precondition: a labelled Reel in no vertical or pile")
        switch(False)
        out = AI.market_round(reason="map check", by="Vincent", now=NOW, log=lambda *a: None)
        self.assertTrue(out.get("ran"), out)
        self.assertEqual(CALLS, [(REEL, ["pile", "vert"]), (PROF, ["pile", "vert"])], "only vert + pile, nothing else is bought")
        self.assertEqual((out["asked"], out["creators"], out["reels"], out["new_reels"]), (2, 2, 12, 12))
        want = AI.estimate_usd(REEL, 12) + AI.estimate_usd(PROF, 0)
        self.assertAlmostEqual(out["usd"], round(want, 4), places=4)
        self.assertAlmostEqual(out["usd"], round(float(usage_today().get("usd") or 0), 4), places=4, msg="the cost is what was charged")
        lr = rounds()[-1]
        self.assertEqual((lr["reason"], lr["by"], lr["creators"], lr["reels"], lr["usd"]), ("map check", "Vincent", 2, 12, out["usd"]))
        self.assertEqual(out["skipped_why"].get("fresh"), "read in the last 7 days")
        self.assertFalse(AI.scrape_on(), "a round leaves the switch off")
        self.assertEqual(SO.load()["handles"]["fresh"]["last_scrape"], ago(days=2))

    def test_09_round_takes_a_target_list_in_its_order(self):
        map_seed()
        switch(False)
        out = AI.market_round(reason="4-weekly: new creators", by="trigger:new_creators", targets=["mach", "nolab", "Fresh", "ghost",
                                                                                                    "@mach"], now=NOW, log=lambda *a: None)
        self.assertEqual(CALLS, [(REEL, ["mach", "nolab"]), (PROF, ["mach", "nolab"])], CALLS)
        self.assertEqual(out["read"], ["mach", "nolab"])
        self.assertEqual(out["skipped_why"], {"fresh": "read in the last 7 days", "ghost": "not watched"})
        lr = rounds()[-1]
        self.assertEqual((lr["reason"], lr["by"], lr["targets"][:2]), ("4-weekly: new creators", "trigger:new_creators", ["mach", "nolab"]))

    def test_10_round_cap_is_fixed_and_never_above_the_day_or_the_month(self):
        labels, reels, hs = {}, {}, {}
        for i in range(25):
            h = f"cr{i:02d}"
            reels.update(reels_of(h, 1, labels, C5))
            hs[h] = {"last_scrape": ago(days=20 + i), "last_try_at": ago(days=20 + i)}
        seed(hs, reels)
        V.LABELS_HOOK = lambda: labels
        switch(False)
        dry = lambda **kw: AI.market_round(reason="cap check", by="Vincent", now=NOW, dry=True, log=lambda *a: None, **kw)
        cap = AI.DEFAULTS["market_round_max_usd"]
        p = dry()
        self.assertEqual((len(p["would_read"]), p["left_out"]), (18, 7), p)
        self.assertLessEqual(p["est_usd"], cap)
        self.assertEqual(dry(max_usd=50)["cap_usd"], cap, "a caller can lower the cap, never raise it")
        self.assertEqual(len(dry(max_usd=0.2)["would_read"]), 2)
        u = AI.usage()
        u["days"][NOW.date().isoformat()] = {"results": 0, "usd": round(AI.usd_cap_day() - 0.2, 4), "calls": 0}
        AI._write(AI.USAGE, u)
        self.assertEqual(len(dry()["would_read"]), 2, "never above the day's dollars left")
        u["days"] = {"2026-12-03": {"usd": round(AI.DEFAULTS["market_round_month_usd"] - 0.05, 4)}, "2026-11-30": {"usd": 50.0}}
        AI._write(AI.USAGE, u)
        p = dry()
        self.assertEqual((p["would_read"], p["cap_from"]), ([], "the month's Apify dollars left"), p)
        self.assertAlmostEqual(p["month_spent_usd"], AI.DEFAULTS["market_round_month_usd"] - 0.05, places=4, msg="only this month counts")
        self.assertEqual(CALLS, [], "a dry round buys nothing")
        self.assertEqual(rounds(), [], "a dry round logs nothing")
        out = AI.market_round(reason="cap check", by="Vincent", now=NOW, log=lambda *a: None)
        self.assertFalse(out.get("ran"), out)
        self.assertIn("month", out["why"])
        self.assertEqual(CALLS, [])

    def test_11_round_waits_for_a_running_scrape_and_needs_a_reason_and_a_name(self):
        map_seed()
        switch(False)
        for kw in ({"reason": "", "by": "Vincent"}, {"reason": "x", "by": ""}):
            with self.assertRaises(ValueError):
                AI.market_round(now=NOW, log=lambda *a: None, **kw)
        SO.STATE.mkdir(parents=True, exist_ok=True)
        with open(SO.RUN_LOCK, "a+") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            out = AI.market_round(reason="x", by="Vincent", now=NOW, log=lambda *a: None)
        self.assertFalse(out.get("ran"), out)
        self.assertEqual(CALLS, [])

    def test_12_a_failed_round_stops_and_is_logged_with_what_it_spent(self):
        map_seed()
        switch(False)
        FAIL_REELS["on"] = True
        out = AI.market_round(reason="map check", by="Vincent", now=NOW, log=lambda *a: None)
        self.assertTrue(out.get("stopped"), out)
        self.assertEqual(out["creators"], 0)
        lr = rounds()[-1]
        self.assertTrue(lr.get("stopped") and lr["reason"] == "map check", lr)
        self.assertIn("usd", lr)
        self.assertEqual(int(AI.usage().get("fails") or 0), 1, "a real failed call still counts toward the Apify pause")

    def test_13_every_round_is_logged(self):
        map_seed()
        switch(False)
        AI.market_round(reason="first", by="Vincent", now=NOW, log=lambda *a: None)
        AI.market_round(reason="second", by="trigger:x", targets=["mach"], now=NOW, log=lambda *a: None)
        self.assertEqual([(r["reason"], r["by"]) for r in rounds()], [("first", "Vincent"), ("second", "trigger:x")])
        self.assertTrue(all("usd" in r and "at" in r and "month_spent_usd" in r for r in rounds()))


class Status(Base):
    def test_14_one_plain_line_off_plus_the_last_round(self):
        map_seed()
        switch(False)
        sv = SO.scraper_view(SO.load(), NOW)
        self.assertEqual(sv["status"], "off")
        self.assertIn("off", sv["line"].lower())
        self.assertIn("no market round yet", sv["line"].lower())
        AI.market_round(reason="map check", by="Vincent", now=NOW, log=lambda *a: None)
        sv = SO.scraper_view(SO.load(), NOW)
        for part in ("15 Dec", "map check", "2 creators", "$0.03", "of $20"):
            self.assertIn(part, sv["line"])
        self.assertNotIn("\n", sv["line"])
        switch(True)
        sv = SO.scraper_view(SO.load(), NOW)
        self.assertNotEqual(sv["status"], "off")
        self.assertIsNone(sv.get("line"))


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
