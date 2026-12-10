"""fix1201 batchB scrape (owner Dec 1 2026): competitor carousel + Story idea scraping on the same plan as Reels; creator pictures.
Owner's change 5 (via the coordinator): competitor carousel scraping and Story idea scraping "run on the burner all the time. Put them
on the same plan as Reels: they run with the monthly market round and its triggers (core/apify_intake.market_round, the market_scrape
switch), not every few minutes; a person's 'Refresh now' still works." Change 4e: "Creator profile pictures saved to
competitors/<handle>/profile/avatar.jpg when a monthly market round or a person's 'Refresh now' loads the profile."
  5. While competitor scraping is off (state/upstream.json switches.market_scrape false, read by apify_intake.scrape_plan), the burner
     scrapers of competitor carousels (core/carousel_sources tick) and Story ideas (core/story_inspo tick) read nothing on their own
     cadence. They read (a) each creator once after a market round starts (a round with a target list: those creators only), within
     apify_intake.ROUND_PASS_DAYS of its start, and (b) a creator a person pressed Refresh now on (Sourcing), once per press; what
     people queue themselves (carousel post links; Story handles added or a scrape asked) runs as before. Switch on = as before.
 4e. A market round or a by-hand read (Refresh now) that loads a creator's profile saves her picture to
     competitors/<handle>/profile/avatar.jpg, with the one download the profile grid picture already makes; a scheduled read does not.
Temp folders only; Apify, the picture CDN, the burner and AdsPower are stubs (the real burner is sealed off); no live file is written.
Run: python -m unittest tests.test_scrape_plan_1201b"""
import io, json, os, sys, tempfile, types, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="sp1201b-"))
for k in ("APIFY_STATE_DIR", "SOURCING_STATE_DIR", "UPBANK_STATE_DIR", "CREATOR_FEED_STATE_DIR", "CREATOR_SCREEN_STATE_DIR",
          "VERTICALS_STATE_DIR", "MT_STATE_DIR", "BP_STATE_DIR", "CS_STATE_DIR"):
    os.environ[k] = str(TMP)
os.environ["OWN_PROFILE_STATE_DIR"] = str(TMP / "own")
os.environ["PROOF_FRAMES_ROOT"] = str(TMP / "competitors")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
sys.modules["problems"] = types.SimpleNamespace(log=lambda **k: {"id": "P"})
import apify_intake as AI  # noqa: E402
import sourcing as SO  # noqa: E402
import carousel_sources as CS  # noqa: E402
import story_inspo as SI  # noqa: E402
import upstream_switches as US  # noqa: E402

for mod in (AI, SO, CS, US):
    assert str(mod.STATE).startswith(str(TMP)), f"{mod.__name__} must never touch live state"
US.RULES = TMP / "no_rules.json"                       # no rule of record is live in here
SI.STORE, SI.LOCK, SI.LIB, SI.INDEX = TMP / "story_inspo.json", TMP / ".story_inspo.lock", TMP / "si_lib", TMP / "si_lib" / "index.json"


class _Sealed:
    def __init__(self, *a, **k):
        raise AssertionError("test: the real burner browser must never open")


def _no_api(path):
    raise AssertionError(f"test: the local AdsPower API must never be called ({path})")


SI.Burner, SI._api = _Sealed, _no_api
SI._profile = lambda: "burner-test"
SI.export_index = lambda force=False: False          # the live library index is never written from here
CS.research_soon = lambda now=None: None
AI.settings = lambda: dict(AI.DEFAULTS)              # never the live trend_settings.json
NOW = datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)
AI._now = lambda: NOW
CS._now = lambda: NOW                                  # the carousel store's "last tried" stamps follow the test clock
iso = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")      # noqa: E731
ago = lambda **kw: iso(NOW - timedelta(**kw))         # noqa: E731
real_ago = lambda **kw: (datetime.now(timezone.utc) - timedelta(**kw)).isoformat(timespec="seconds")   # noqa: E731
READS = []


def scrape_hook(kind, target):
    READS.append((kind, target))
    return {"objs": [], "html": ""}


CS.SCRAPE_HOOK = scrape_hook


def put(name, obj):
    (TMP / name).write_text(json.dumps(obj), encoding="utf-8")


def switch(on):
    if on is None:
        (TMP / "upstream.json").write_text("{not json", encoding="utf-8")
    else:
        put("upstream.json", {"switches": {"market_scrape": bool(on)}})


def rounds(*rows):
    put("apify_usage.json", {"days": {}, "rounds": list(rows)})


def asks(**by_handle):
    put("sourcing.json", {"handles": {h: {"handle": h, "manual_refresh_at": t} for h, t in by_handle.items()}, "reels": {},
                          "sends": {}, "scraper": {}})


WATCH = ["ana", "bea", "cleo", "dina", "eve"]


def carousel_world(tried: dict | None = None):
    """Five watchlist creators, none read for 30 days unless tried = {handle: last_try_at}."""
    put("research_workspace.json", {"creators": {h: {"handle": h, "status": "done"} for h in WATCH}})
    hs = {}
    for h in WATCH:
        t = (tried or {}).get(h) or ago(days=30)
        hs[h] = {"last_try_at": t, "last_scrape_at": t, "status": "done"}
    put("carousel_sources.json", {**CS._empty(), "handles": hs})
    READS.clear()


def carousel_reads(**kw):
    """The creators one tick reads."""
    READS.clear()
    CS.MAX_HANDLES_PER_RUN = 10
    CS.tick(log=lambda *a: None, now=NOW, **kw)
    return [t for k, t in READS if k == "profile"]


class CarouselScrape(unittest.TestCase):
    def setUp(self):
        switch(False); rounds(); asks()

    def test_01_off_no_round_no_ask_reads_no_creator(self):
        carousel_world()
        self.assertEqual(carousel_reads(), [])

    def test_02_off_a_queued_post_link_still_runs(self):
        carousel_world()
        CS.add_manual("https://www.instagram.com/p/ABCdef123/", "Elle", now=NOW)
        self.assertEqual(carousel_reads(), [])
        self.assertEqual([t for k, t in READS if k == "post"], ["ABCdef123"])

    def test_03_off_a_round_reads_each_creator_once_after_it_started(self):
        carousel_world(tried={"bea": ago(hours=2)})             # bea was tried after the round began
        rounds({"at": ago(days=1), "reason": "monthly map", "by": "Vincent", "targets": None})
        self.assertEqual(sorted(carousel_reads()), ["ana", "cleo", "dina", "eve"])
        self.assertEqual(carousel_reads(), [], "one pass per round: the next tick reads nobody again")

    def test_04_off_a_round_with_targets_reads_only_those(self):
        carousel_world()
        rounds({"at": ago(days=1), "reason": "trigger", "by": "market map", "targets": ["cleo", "@Dina"]})
        self.assertEqual(sorted(carousel_reads()), ["cleo", "dina"])

    def test_05_off_a_round_outside_the_window_reads_nothing(self):
        carousel_world()
        rounds({"at": ago(days=AI.ROUND_PASS_DAYS + 1), "reason": "old", "by": "Vincent", "targets": None})
        self.assertEqual(carousel_reads(), [])

    def test_06_off_refresh_now_reads_that_creator_once_whatever_the_cadence(self):
        carousel_world(tried={"eve": ago(hours=3)})             # read 3 h ago: far inside the 84 h cadence
        asks(eve=ago(hours=1))
        self.assertEqual(carousel_reads(), ["eve"])
        self.assertEqual(carousel_reads(), [], "one read per press")

    def test_07_on_is_the_old_cadence(self):
        switch(True)
        carousel_world(tried={"ana": ago(hours=3)})
        self.assertEqual(sorted(carousel_reads()), ["bea", "cleo", "dina", "eve"])

    def test_08_unreadable_switch_file_is_off(self):
        switch(None)
        carousel_world()
        self.assertEqual(carousel_reads(), [])


def story_world(handles: dict):
    """handles = {h: (recurring_hours, last_scrape_at)}; no request waiting."""
    put("story_inspo.json", {**SI._empty(), "handles": {h: {"handle": h, "active": True, "recurring_hours": rh, "last_scrape_at": t,
                                                             "status": "done"} for h, (rh, t) in handles.items()}})


def story_queued():
    SI._burner_busy = lambda p: True              # stop right after the queue is built: the burner is never opened
    SI.tick(log=lambda *a: None)
    d = json.loads(SI.STORE.read_text(encoding="utf-8"))
    return sorted((r["handle"], r["origin"]) for r in d["requests"] if r["status"] == "queued")


class StoryScrape(unittest.TestCase):
    """core/story_inspo keeps the real clock (time.time()): the plan reads it too here."""
    def setUp(self):
        switch(False); rounds(); asks()
        AI._now = lambda: datetime.now(timezone.utc)

    def tearDown(self):
        AI._now = lambda: NOW

    def test_09_off_no_round_queues_no_recurring_read_but_a_person_add_runs(self):
        story_world({"mia": (24, real_ago(days=3)), "noa": (24, real_ago(days=5))})
        self.assertEqual(story_queued(), [])
        SI.add_handle("zoe", by="Elle")                  # a person adds a handle: its first read is hers, it runs
        self.assertEqual(story_queued(), [("zoe", "add_handle")])

    def test_10_off_a_round_queues_each_recurring_handle_once(self):
        now = datetime.now(timezone.utc)
        story_world({"mia": (24, real_ago(days=3)), "noa": (24, real_ago(hours=1)), "ola": (0, real_ago(days=9))})
        rounds({"at": iso(now - timedelta(days=1)), "reason": "monthly map", "by": "Vincent", "targets": None})
        self.assertEqual(story_queued(), [("mia", "market_round")])   # noa read since the round; ola never recurring

    def test_11_off_refresh_now_queues_that_handle(self):
        story_world({"mia": (24, real_ago(days=3)), "ola": (0, real_ago(days=9))})
        asks(ola=real_ago(minutes=5))
        self.assertEqual(story_queued(), [("ola", "refresh_now")])

    def test_12_on_is_the_old_recurring_cadence(self):
        switch(True)
        story_world({"mia": (24, real_ago(days=3)), "noa": (24, real_ago(hours=1))})
        self.assertEqual(story_queued(), [("mia", "recurring")])


class Plan(unittest.TestCase):
    def test_13_plan_reads_round_targets_and_asks_and_never_raises(self):
        switch(False)
        rounds({"at": ago(days=2), "reason": "x", "by": "V", "targets": ["@Cleo"]})
        asks(eve=ago(hours=1))
        p = AI.scrape_plan(TMP, NOW)
        self.assertFalse(p["on"])
        self.assertEqual(p["round"]["targets"], {"cleo"})
        self.assertIn("eve", p["asked"])
        (TMP / "apify_usage.json").write_text("{broken", encoding="utf-8")
        self.assertIsNone(AI.scrape_plan(TMP, NOW)["round"])

    def test_19_the_plan_reader_is_off_when_it_cannot_read(self):
        import scrape_plan as SP
        old = AI.scrape_plan
        AI.scrape_plan = lambda *a, **k: 1 / 0
        try:
            self.assertEqual(SP.read(TMP, NOW), {"on": False, "round": None, "asked": {}})
        finally:
            AI.scrape_plan = old
        switch(True)
        self.assertTrue(SP.read(TMP, NOW)["on"])


# ------------------------------------------------------------------ 4e: creator profile pictures
def _jpeg(color):
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (64, 64), color).save(b, "JPEG")
    return b.getvalue()


GETS = []


def img_hook(url):
    GETS.append(url)
    return None if "broken" in url else _jpeg((200, 30, 30) if "avatar" in url else (30, 30, 200))


def call_hook(actor, payload, max_items):
    if "reel" in actor:
        return [{"shortCode": f"Q{h[:4]}{i:02d}x", "type": "Video", "ownerUsername": h, "videoPlayCount": 900 + i,
                 "timestamp": (NOW - timedelta(days=i + 1)).isoformat(), "videoDuration": 9.0, "caption": "c"}
                for h in payload.get("username") or [] for i in range(3)]
    if "profile-scraper" in actor:
        return [{"username": h, "fullName": h.title(), "followersCount": 5000, "postsCount": 30,
                 "profilePicUrlHD": f"https://cdn.test/{h}/{'broken-' if h == 'ivy' else ''}avatar.jpg",
                 "latestPosts": [{"shortCode": f"P{h[:3]}1", "displayUrl": f"https://cdn.test/{h}/p1.jpg", "type": "Sidecar"}]}
                for h in payload.get("usernames") or []]
    return []


AI.CALL_HOOK, AI.IMG_HOOK = call_hook, img_hook
AI.RUN_COST_HOOK = lambda actor, since: 0.01
AI.GRIDS = TMP / "profile_grids"


def avatar(h):
    return TMP / "competitors" / h / "profile" / "avatar.jpg"


def sourcing_world(*handles, refreshed=()):
    d = SO._empty()
    for h in handles:
        d["handles"][h] = {"handle": h, "added_at": ago(days=60), "added_by": "Vincent", "status": "ok", "last_scrape": ago(days=40),
                           "last_try_at": ago(days=40), **({"manual_refresh_at": ago(minutes=5), "refresh_by": "Elle"}
                                                           if h in refreshed else {})}
    SO._write(d)
    GETS.clear()


class Avatars(unittest.TestCase):
    def setUp(self):
        switch(False); rounds()
        put("apify_usage.json", {"days": {}, "rounds": []})

    def test_14_market_round_saves_the_picture_with_one_download(self):
        sourcing_world("gia", "hana")
        with AI.allowed("market round: test"):
            r = AI.tick(log=lambda *a: None, now=NOW, handles=["gia", "hana"])
        self.assertEqual([x["status"] for x in r["ran"]], ["ok", "ok"])
        for h in ("gia", "hana"):
            from PIL import Image
            with Image.open(avatar(h)) as im:
                self.assertEqual((im.format, im.size), ("JPEG", (64, 64)))
            self.assertEqual(oct(avatar(h).stat().st_mode & 0o777), "0o644")
            self.assertEqual(sum(1 for u in GETS if u == f"https://cdn.test/{h}/avatar.jpg"), 1, "one download per picture")

    def test_15_refresh_now_by_hand_read_saves_the_picture(self):
        sourcing_world("jade", "kim", refreshed=("jade",))
        SO.tick(log=lambda *a: None, now=NOW)
        self.assertTrue(avatar("jade").is_file())
        self.assertFalse(avatar("kim").exists(), "only the creator a person asked for is read")

    def test_16_scheduled_read_does_not_save_a_picture(self):
        switch(True)
        sourcing_world("lena")
        AI.tick(log=lambda *a: None, now=NOW, handles=["lena"])
        self.assertFalse(avatar("lena").exists())

    def test_17_a_picture_that_does_not_load_never_stops_the_read(self):
        sourcing_world("ivy")
        with AI.allowed("market round: test"):
            r = AI.tick(log=lambda *a: None, now=NOW, handles=["ivy"])
        self.assertEqual(r["ran"][0]["status"], "ok")
        self.assertFalse(avatar("ivy").exists())

    def test_18_a_handle_can_never_leave_the_competitors_folder(self):
        for bad in ("..", "../x", "", "a/../../b"):
            p = AI.avatar_path(bad)
            self.assertTrue(p is None or str(p.resolve()).startswith(str((TMP / "competitors").resolve()) + os.sep), (bad, p))


if __name__ == "__main__":
    unittest.main()
