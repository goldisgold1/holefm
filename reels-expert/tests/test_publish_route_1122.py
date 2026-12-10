"""COO HUD plan Task 19 (Nov 22): CTA Stories and their music through the phone (R-PHONE-PUBLISH, R-MUSIC-LIST, pending).

Vincent Nov 22: "cta stories are posted from the phone automation as well , with music obviously , we need to buld thjat".
Route: a CTA selfie Story -> phone, a carousel with music -> phone, everything else -> Zernio. With the rule live the
Zernio Story run never queues a CTA slot (no fallback: a late CTA Story shows red on the HUD). The phone plan rows carry the
picked track; the phone's found / not found answer goes back to the music list.
Pure: stubs and temp stores only; nothing live is read or written."""
from __future__ import annotations

import json
import sys
import tempfile
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path

CORE = Path(__file__).resolve().parent.parent / "core"
sys.path.insert(0, str(CORE))

import music_list as ML  # noqa: E402
import publish_route as PR  # noqa: E402
import repost_pipeline as RPL  # noqa: E402
import pixel_stories as PS  # noqa: E402

UTC = timezone.utc


class Patch:
    """Set attributes for one test and put them back (no live store is touched)."""
    def __init__(self):
        self.saved = []

    def __call__(self, obj, name, value):
        self.saved.append((obj, name, getattr(obj, name, None), hasattr(obj, name)))
        setattr(obj, name, value)

    def undo(self):
        for obj, name, old, had in reversed(self.saved):
            if had:
                setattr(obj, name, old)
            else:
                delattr(obj, name)


def _slot(n, cta):
    return {"key": f"a1|2026-11-23|{n}", "account": "a1", "account_label": "A1", "platform": "instagram",
            "day": "2026-11-23", "slot": n, "at": "2026-11-23T15:00:00Z", "master": "m1", "status": None,
            "link_sticker": {"url": "https://x/a1", "status": "unsupported_by_zernio"} if cta else None}


class Route(unittest.TestCase):
    def test_route(self):
        self.assertEqual(PR.route("story", "cta", False), "phone")
        self.assertEqual(PR.route("story", "cta_selfie", True), "phone")
        self.assertEqual(PR.route("story", "scenery", False), "zernio")
        self.assertEqual(PR.route("story", "scenery_daily", False), "zernio")
        self.assertEqual(PR.route("story", "selfie", False), "zernio")
        self.assertEqual(PR.route("carousel", None, True), "phone")
        self.assertEqual(PR.route("carousel", None, False), "phone")      # Task 20: every carousel (music in the app)
        self.assertEqual(PR.route("reel", None, False), "zernio")
        self.assertEqual(PR.route("reel", None, True), "zernio")
        with self.assertRaises(ValueError):
            PR.route("tweet", None, False)

    def test_live_only_when_rule_is_in_the_live_table(self):
        self.assertFalse(PR.live({"rules": [{"id": "R-USR"}], "pending": [{"rule": "R-PHONE-PUBLISH"}]}))
        self.assertTrue(PR.live({"rules": [{"id": "R-PHONE-PUBLISH"}]}))
        self.assertFalse(PR.live({}))


class StoriesRun(unittest.TestCase):
    def setUp(self):
        self.p = Patch()
        plan = {"slots": [_slot(1, False), _slot(2, True), _slot(3, False)], "accounts": ["a1"], "masters_ready": 1}
        self.p(RPL, "hold", lambda: None)
        self.p(RPL, "stories_plan", lambda days=1, start=None: json.loads(json.dumps(plan)))
        self.p(RPL, "_read", lambda: {"stories": {}})
        self.p(RPL, "story_ready", lambda d=None: {"masters": [("m1", {"both_file": "/x.mp4", "both_sha": "s"})]})
        self.p(RPL, "event", lambda *a, **k: None)
        fake = types.SimpleNamespace(bonus_check=lambda *a, **k: {"blockers": []}, _route=lambda a: "zernio")
        self.mods = {k: sys.modules.get(k) for k in ("reel_post", "reel_workspace")}
        sys.modules["reel_post"], sys.modules["reel_workspace"] = fake, types.SimpleNamespace()

    def tearDown(self):
        self.p.undo()
        for k, v in self.mods.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v

    def test_live_route_keeps_cta_off_zernio(self):
        self.p(PR, "live", lambda table=None: True)
        out = RPL.stories_run(1, dry_run=True)
        self.assertEqual([s["slot"] for s in out["slots"]], [1, 3])

    def test_not_live_unchanged(self):
        self.p(PR, "live", lambda table=None: False)
        out = RPL.stories_run(1, dry_run=True)
        self.assertEqual([s["slot"] for s in out["slots"]], [1, 2, 3])


class PhonePlan(unittest.TestCase):
    def setUp(self):
        self.p = Patch()
        self.tmp = tempfile.TemporaryDirectory()
        self.p(ML, "STORE", Path(self.tmp.name) / "music_list.json")
        self.p(PS, "STORE", Path(self.tmp.name) / "pixel_story_posts.json")
        self.p(RPL, "settings", lambda: {"story_times_ny": ["10:00", "14:30", "19:30"], "cta_slot": 2, "strength": 1})
        self.p(RPL, "hold", lambda: {"on": True})        # held: the plan makes no copies
        self.p(RPL, "accounts", lambda: {"instagram_stories": [{"id": "a1", "label": "A1", "link": "https://x/a1"}],
                                         "facebook": []})
        self.p(RPL, "_read", lambda: {"stories": {}})
        self.p(RPL, "story_ready", lambda d=None: {"masters": []})
        self.p(RPL, "_slot_time", lambda d, hhmm: f"{d.isoformat()}T{hhmm}:00-05:00")
        self.p(RPL, "event", lambda *a, **k: None)
        self.p(RPL, "_set", lambda *a, **k: {})

    def tearDown(self):
        self.p.undo()
        self.tmp.cleanup()

    def test_plan_rows_carry_the_picked_track(self):
        self.p(PR, "live", lambda table=None: False)
        self.assertIsNone(PS.plan(2, "2026-11-23")["slots"][0]["music"])          # empty list: trending as today
        t = ML.add("Elle", "Come Here", "Room.", use=("story",))
        row = PS.plan(2, "2026-11-23")["slots"][0]
        self.assertEqual(row["music"], {"id": t["id"], "track": "Come Here", "artist": "Room."})
        self.assertTrue(row["cta"])
        self.assertEqual(row["route"], "phone")

    def test_live_route_plans_every_slot_for_the_phone(self):
        # storycar-1203 (Vincent Dec 3 2026: "Posting is by phone only. Zernio never posts Stories"): was CTA-only (R-PHONE-PUBLISH)
        self.p(PR, "live", lambda table=None: True)
        self.assertEqual(len(PS.plan(1, "2026-11-23")["slots"]), 1)
        self.assertEqual(PS.plan(1, "2026-11-23")["slots"][0]["route"], "phone")
        self.assertEqual(len(PS.plan(2, "2026-11-23")["slots"]), 1)

    def test_record_not_found_raises_misses(self):
        t = ML.add("Elle", "Come Here", "Room.")
        rec = {"key": "a1|2026-11-23|2", "account": "a1", "platform": "instagram", "slot": 2, "day": "2026-11-23",
               "dry_run": True, "status": "dry_run_ok", "music": "Lay With Me by Penn", "music_id": t["id"],
               "music_found": False, "music_by": "trending"}
        PS.record(rec)
        self.assertEqual(ML.view()[0]["misses"], 1)
        saved = json.loads(PS.STORE.read_text())["posts"][-1]
        self.assertEqual((saved["music_id"], saved["music_found"], saved["music_by"]), (t["id"], False, "trending"))
        PS.record({**rec, "music_found": True, "music_by": "named"})
        self.assertEqual(ML.view()[0]["misses"], 0)
        self.assertEqual(ML.view()[0]["last_used"], {})                       # a dry run is not a use
        PS.record({**rec, "status": "skipped"} | {"music_found": None})            # skipped before music: not counted
        self.assertEqual(ML.view()[0]["misses"], 0)


class Table(unittest.TestCase):
    NOW = datetime(2026, 11, 23, 21, 0, tzinfo=UTC)          # 16:00 New York

    def src(self, **kw):
        base = {"live": True, "day": "2026-11-23",
                "cta": [{"key": "a1|2026-11-23|2", "account": "a1", "label": "Scarlett IG", "at": "2026-11-23T19:30:00Z",
                         "status": None},
                        {"key": "a2|2026-11-23|2", "account": "a2", "label": "Scarlett FB1", "at": "2026-11-23T19:30:00Z",
                         "status": "published"}],
                "posts": []}
        base.update(kw)
        return base

    def test_rows_name_every_route(self):
        rows = PR.table(self.NOW, self.src(cta=[]))
        by = {r["content"]: r for r in rows}
        self.assertEqual(by["CTA selfie Story"]["route"], "phone")
        self.assertTrue(by["CTA selfie Story"]["music"] and by["CTA selfie Story"]["sticker"])
        for c in ("Scenery / daily life Story", "Selfie Story", "Reel"):
            self.assertEqual(by[c]["route"], "zernio")
        self.assertEqual(by["Carousel"]["route"], "phone")

    def test_late_cta_is_red_and_never_zernio(self):
        cta = PR.table(self.NOW, self.src(cta=[dict(self.src()["cta"][0], at="2026-11-23T17:59:00Z"),
                                                self.src()["cta"][1]]))[0]
        self.assertEqual(cta["color"], "red")
        self.assertEqual(cta["late"], [{"account": "a1", "label": "Scarlett IG", "at": "2026-11-23T17:59:00Z",
                                        "text": "not posted: phone offline"}])
        self.assertIn("1 of 2 posted", cta["state"])
        self.assertEqual(cta["route"], "phone")

    def test_not_late_before_three_hours(self):
        cta = PR.table(self.NOW, self.src())[0]                 # 19:30Z slot, now 21:00Z: 1.5 h
        self.assertEqual(cta["late"], [])
        self.assertNotEqual(cta["color"], "red")

    def test_phone_reason_wins_over_offline(self):
        posts = [{"key": "a1|2026-11-23|2", "status": "skipped", "reason": "no VPN/proxy connected for this user",
                  "dry_run": False, "saved_at": "2026-11-23T18:00:00Z"}]
        cta = PR.table(self.NOW, self.src(cta=[dict(self.src()["cta"][0], at="2026-11-23T17:00:00Z")], posts=posts))[0]
        self.assertEqual(cta["late"][0]["text"], "not posted: no VPN/proxy connected for this user")

    def test_rule_pending_says_so(self):
        cta = PR.table(self.NOW, self.src(live=False))[0]
        self.assertIn("rule pending", cta["state"])
        self.assertEqual(cta["late"], [])


if __name__ == "__main__":
    unittest.main()
