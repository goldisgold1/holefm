"""v246 tests (task_v246 item 1): carousel + photo-post source scrape, manual SOURCE links (Rosie / Strategist), carousels.sources in
the Strategist's read and the first-data re-wake. Isolated sandbox: a COPY of core, empty temp state, SCRAPE_HOOK instead of the
burner (no browser, no network, nothing live read or written).

  /home/admin/reels-expert/.venv/bin/python tests/test_carousel_sources.py <core dir>"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

SRC = Path(sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else "/root/v246/sb/core")
TMP = Path(tempfile.mkdtemp(prefix="v246cs_"))
shutil.copytree(SRC, TMP / "core", symlinks=False, ignore=shutil.ignore_patterns("__pycache__", "*.bak*", "*.before-*"))
for d in ("state", "wstate", "secrets"):
    (TMP / d).mkdir()
os.environ["CP_STATE_DIR"] = str(TMP / "state")
os.environ["CS_STATE_DIR"] = str(TMP / "state")
os.environ["CP_BRIDGE_DB"] = str(TMP / "nobridge.sqlite")
os.environ["CP_WAKE_STORE"] = str(TMP / "wstate" / "wake_items.json")
for k in [m for m in list(sys.modules) if m in ("wake_events", "wake_dispatch", "wake_config", "carousel_plan", "carousel_sources",
                                                 "story_inspo")]:
    sys.modules.pop(k, None)
sys.path[:] = [str(TMP / "core")] + [p for p in sys.path if "reels-expert" not in p]
import carousel_plan as CP  # noqa: E402
import carousel_sources as CS  # noqa: E402
import story_inspo as SI  # noqa: E402
import wake_dispatch as WD  # noqa: E402
import wake_events as WE  # noqa: E402

assert str(CS.STATE).startswith(str(TMP)) and str(CP.STATE).startswith(str(TMP)), "sandbox leak"
WE.STATE = WD.STATE = TMP / "wstate"
WD.STORE = WD.STATE / "wake_items.json"
WD.LOCK = WD.STATE / ".wake_items.lock"
WD.TICK_LOCK = WD.STATE / ".wake_tick.lock"
WD.CONFIG = WD.STATE / "wake_config.json"

UTC = timezone.utc
NOW = datetime(2026, 10, 29, 16, 0, tzinfo=UTC)
TS = int((NOW - timedelta(days=3)).timestamp())


def v1(code, mt, user, likes, comments=10, slides=None, pk=None, product=None, views=None, children=0):
    n = {"code": code, "pk": pk or code + "_pk", "id": (pk or code) + "_1", "media_type": mt, "taken_at": TS, "like_count": likes,
         "comment_count": comments, "user": {"username": user}, "caption": {"text": "photo dump " + code},
         "image_versions2": {"candidates": [{"url": "https://cdn/x.jpg", "width": 1080}]}}
    if product:
        n["product_type"] = product
    if slides:
        n["carousel_media_count"] = slides
    if children:
        n["carousel_media"] = [{"pk": f"{code}_c{i}", "id": f"{code}_c{i}", "media_type": 1, "taken_at": TS,
                                "image_versions2": {"candidates": []}} for i in range(children)]
    if views:
        n["view_count"] = views
    return n


def profile(user, nodes):
    return {"data": {"xdt_api__v1__feed__user_timeline_graphql_connection": {"edges": [{"node": n} for n in nodes]}}}


PAGES = {
    ("profile", "girl1"): {"objs": [profile("girl1", [
        v1("CAR1", 8, "girl1", 9000, 120, slides=6, product="carousel_container", children=6, views=150000),
        v1("PH1", 1, "girl1", 1000, 20, product="feed"),
        v1("PH2", 1, "girl1", 1100, 25, product="feed"),
        v1("REEL1", 2, "girl1", 50000, 900, product="clips"),
        v1("OTHER", 8, "someone_else", 70000, slides=4, product="carousel_container")])],
        "html": "<html>girl1</html>"},
    ("profile", "girl2"): {"objs": [{"graphql": {"user": {"edge_owner_to_timeline_media": {"edges": [{"node": {
        "shortcode": "OLD1", "__typename": "GraphSidecar", "taken_at_timestamp": TS, "owner": {"username": "girl2"},
        "edge_liked_by": {"count": 4000}, "edge_media_to_comment": {"count": 44},
        "edge_sidecar_to_children": {"edges": [{"node": {}}, {"node": {}}, {"node": {}}]}}}]}}}}], "html": "<html>girl2</html>"},
    ("profile", "gone"): {"objs": [], "html": "Sorry, this page isn't available."},
    ("post", "MAN1"): {"objs": [{"items": [v1("MAN1", 8, "girl9", 22000, 300, slides=4, product="carousel_container")]}], "html": ""},
    ("post", "VID1"): {"objs": [{"items": [v1("VID1", 2, "girl9", 22000, product="clips")]}], "html": ""},
}


def hook(kind, target):
    r = PAGES.get((kind, target))
    if isinstance(r, Exception):
        raise r
    return r or {"objs": [], "html": ""}


def reset(handles=("girl1", "girl2")):
    for p in (TMP / "state").iterdir():
        p.unlink() if p.is_file() else shutil.rmtree(p)
    for p in (TMP / "wstate").iterdir():
        p.unlink() if p.is_file() else shutil.rmtree(p)
    ws = {"creators": {h: {"handle": "@" + h, "status": "completed", "schedule_mode": "scheduled"} for h in handles}}
    (TMP / "state" / "research_workspace.json").write_text(json.dumps(ws))
    CS.SCRAPE_HOOK = hook
    CP.SOURCES_HOOK = None


class Parse(unittest.TestCase):
    def test_extract_keeps_carousels_and_photos_only(self):
        found = CS.extract(PAGES[("profile", "girl1")]["objs"], handle="girl1")
        self.assertEqual(sorted(found), ["CAR1", "PH1", "PH2"])          # Reel, other account, carousel children dropped
        self.assertEqual(found["CAR1"]["kind"], "carousel")
        self.assertEqual(found["CAR1"]["slides"], 6)
        self.assertEqual(found["CAR1"]["views"], 150000)
        self.assertEqual(found["PH1"]["slides"], 1)
        self.assertEqual(found["CAR1"]["creator"], "girl1")

    def test_old_graphql_shape(self):
        found = CS.extract(PAGES[("profile", "girl2")]["objs"], handle="girl2")
        self.assertEqual(found["OLD1"]["kind"], "carousel")
        self.assertEqual((found["OLD1"]["slides"], found["OLD1"]["likes"], found["OLD1"]["comments"]), (3, 4000, 44))

    def test_links(self):
        self.assertEqual(CS.parse_link("https://www.instagram.com/p/AbC_12-x/"), ("AbC_12-x", None))
        self.assertEqual(CS.parse_link("https://instagram.com/girl1/p/AbCdE?img_index=2"), ("AbCdE", "girl1"))
        for bad in ("https://www.instagram.com/reel/AbCdE/", "https://www.instagram.com/girl1/reel/AbCdE/", "http://x.com/p/AbCdE",
                    "", "https://www.instagram.com/stories/girl1/123/"):
            with self.assertRaises(CS.Refused):
                CS.parse_link(bad)


class Scrape(unittest.TestCase):
    def test_watchlist_tick_stores_posts_and_is_idempotent(self):
        reset()
        r = CS.tick(log=lambda *_: None, now=NOW)
        self.assertEqual([x["handle"] for x in r["ran"]], ["girl1", "girl2"])
        d = CS.load()
        self.assertEqual(sorted(d["posts"]), ["CAR1", "OLD1", "PH1", "PH2"])
        car = d["posts"]["CAR1"]
        self.assertEqual(car["url"], "https://www.instagram.com/p/CAR1/")
        self.assertEqual((car["kind"], car["slides"], car["likes"], car["comments"], car["creator"]), ("carousel", 6, 9000, 120, "girl1"))
        self.assertTrue(car["posted_at"].startswith("2026-10-26"))
        self.assertEqual(car["x"], round(9000 / 1100, 2))                 # median of 1000 / 1100 / 9000
        self.assertTrue(d["first_data_at"])
        self.assertEqual(oct(os.stat(CS.STORE).st_mode & 0o777), "0o644")
        self.assertTrue(CS.tick(log=lambda *_: None, now=NOW + timedelta(hours=1)).get("idle"))   # not due again for 84 h
        r = CS.tick(log=lambda *_: None, now=NOW + timedelta(hours=85))
        self.assertEqual(len(r["ran"]), 2)
        self.assertEqual(len(CS.load()["posts"]["CAR1"]["history"]), 2)

    def test_three_creators_per_run_and_errors_do_not_stop(self):
        reset(("gone", "girl1", "girl2", "girl3", "girl4"))
        r = CS.tick(log=lambda *_: None, now=NOW)
        self.assertEqual(len(r["ran"]), 3)
        r2 = CS.tick(log=lambda *_: None, now=NOW)
        self.assertEqual(len(r2["ran"]), 2)
        self.assertIn("profile not found", json.dumps(r2["ran"]))
        self.assertEqual(CS.load()["handles"]["gone"]["status"], "error")
        self.assertTrue(CS.load()["handles"]["gone"]["last_scrape_at"])          # profile not found = a final answer
        self.assertEqual(CS.load()["handles"]["girl3"]["status"], "empty")       # nothing read: retried after 6 h, not 84 h
        self.assertNotIn("last_scrape_at", CS.load()["handles"]["girl3"])
        self.assertTrue(CS.tick(log=lambda *_: None, now=NOW).get("idle"))
        self.assertEqual([x["handle"] for x in CS.tick(log=lambda *_: None, now=NOW + timedelta(hours=7))["ran"]], ["girl3", "girl4"])

    def test_rate_limit_cools_down_and_requeues(self):
        reset()
        CS.add_manual("https://www.instagram.com/p/MAN1/", "Elle (via Rosie)")
        PAGES[("post", "MAN1")], keep = SI.Stop("rate_limited"), PAGES[("post", "MAN1")]
        try:
            r = CS.tick(log=lambda *_: None, now=NOW)
        finally:
            PAGES[("post", "MAN1")] = keep
        self.assertEqual(r["stopped"], "rate_limited")
        d = CS.load()
        self.assertTrue(d["scraper"]["cooldown_until"])
        self.assertEqual(d["requests"][0]["status"], "queued")
        self.assertIn("cooldown_until", CS.tick(log=lambda *_: None, now=datetime.now(UTC)))

    def test_login_required_blocks(self):
        reset(("girl1",))
        PAGES[("profile", "girl1")], keep = SI.Stop("login_required"), PAGES[("profile", "girl1")]
        try:
            CS.tick(log=lambda *_: None, now=NOW)
        finally:
            PAGES[("profile", "girl1")] = keep
        self.assertEqual(CS.load()["scraper"]["blocked"]["reason"], "login_required")
        self.assertIn("blocked", CS.tick(log=lambda *_: None, now=datetime.now(UTC)))


class Manual(unittest.TestCase):
    def test_source_command_roles(self):
        CP.check("rosie", "SOURCE link=https://www.instagram.com/p/MAN1/ | Elle: love this dump")
        CP.check("strategist", "SOURCE link=https://www.instagram.com/p/MAN1/ | top mirror selfie dump")
        for bot in ("analyst", "carousel_maker", "producer"):
            with self.assertRaises(CP.Refused):
                CP.check(bot, "SOURCE link=https://www.instagram.com/p/MAN1/")
        with self.assertRaises(CP.Refused):
            CP.check("rosie", "SOURCE link=https://www.instagram.com/reel/MAN1/ | a reel")
        with self.assertRaises(CP.Refused):
            CP.check("rosie", "SOURCE | no link")

    def test_source_command_queues_and_scrapes(self):
        reset(())
        r = CP.tick(now=NOW, cmds=[{"id": "c1", "bot": "rosie", "note": "SOURCE link=https://www.instagram.com/p/MAN1/ | Elle: this one",
                                    "by": "Elle (via Rosie)"},
                                   {"id": "c2", "bot": "rosie", "note": "SOURCE link=https://www.instagram.com/p/VID1/ | a video post",
                                    "by": "Elle (via Rosie)"}],
                    inputs={"acc": {"active": [], "skipped": []}, "bank": {}, "met": {}, "okr": [], "brand": {}}, jobs={}, wake_items={})
        self.assertTrue(all(c["ok"] for c in r["cmds"]), r["cmds"])
        d = CS.load()
        self.assertEqual([x["code"] for x in d["requests"]], ["MAN1", "VID1"])
        self.assertEqual(d["requests"][0]["by"], "Elle (via Rosie)")
        self.assertIn("Elle: this one", d["requests"][0]["words"])
        self.assertIn("already queued", CS.add_manual("https://www.instagram.com/p/MAN1/", "x"))
        out = CS.tick(log=lambda *_: None, now=NOW)
        self.assertEqual([x["code"] for x in out["links"]], ["MAN1", "VID1"])
        d = CS.load()
        self.assertEqual(d["posts"]["MAN1"]["origins"], ["manual"])
        self.assertEqual(d["posts"]["MAN1"]["slides"], 4)
        self.assertEqual([x["status"] for x in d["requests"]], ["done", "error"])
        self.assertIn("not a carousel or photo post", d["requests"][1]["result"])


class Strategist(unittest.TestCase):
    def test_research_wake_rekeys_on_first_data_and_carries_sources(self):
        reset()
        CP.tick(now=NOW, inputs={"acc": {"active": [], "skipped": []}, "bank": {}, "met": {}, "okr": [], "brand": {}}, jobs={},
                wake_items={})
        c0 = [c for c in CP.candidates(NOW) if c["event"] == "carousel_cluster_research_due"]
        self.assertEqual(len(c0), 1)
        self.assertEqual(c0[0]["key"], f"cres:{CP.week_of(NOW)}")
        CS.tick(log=lambda *_: None, now=NOW)
        c1 = [c for c in CP.candidates(NOW) if c["event"] == "carousel_cluster_research_due"][0]
        self.assertTrue(c1["key"].startswith(f"cres:{CP.week_of(NOW)}:data:"))
        self.assertIn("Carousel data is in", c1["label"])
        self.assertEqual(c1["carousel"]["sources"]["posts"], 4)
        self.assertEqual(c1["carousel"]["sources"]["top"][0]["url"], "https://www.instagram.com/p/CAR1/")
        self.assertEqual(c1["key"], [c for c in CP.candidates(NOW + timedelta(hours=2)) if c["event"] == "carousel_cluster_research_due"][0]["key"])

    def test_wakes_view_has_sources(self):
        reset()
        CP.tick(now=NOW, inputs={"acc": {"active": [], "skipped": []}, "bank": {}, "met": {}, "okr": [], "brand": {}}, jobs={},
                wake_items={})
        CS.tick(log=lambda *_: None, now=NOW)
        s = CP.summary(NOW, compact=True)["sources"]
        self.assertEqual((s["carousels"], s["photos"], s["creators"]), (2, 2, 2))
        self.assertEqual(s["watchlist"], {"creators": 2, "scraped": 2, "rescrape_h": 84})
        self.assertLess(len(json.dumps(s)), 4000)
        self.assertIn("SOURCE link=", CP.HOW)
        log = WD.wake_log(NOW)
        self.assertEqual(log["carousels"]["sources"]["posts"], 4)

    def test_no_store_means_no_change(self):
        reset()
        self.assertEqual(CP._source_brief(NOW), {})


if __name__ == "__main__":
    try:
        unittest.main(argv=[sys.argv[0], "-v"], exit=False)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
