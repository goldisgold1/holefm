"""COO HUD plan Task 20 (Nov 22): carousels post through the phone automation (R-PHONE-PUBLISH update, R-MUSIC-LIST).

Vincent Nov 22: "nah carousel posting is still phone automation cause wwe gotta pick music".
Zernio's docs: audioConfiguration is Reels only; Stories, images and carousels are rejected with it. So every carousel posts
from the phone (PC .holefm/pixel_reader/carousel_poster.py) with a named track from core/music_list.py; carousel_post.check()
stays the gate (BOTH, COO OK, audit, pace, eligible accounts); the Zernio send path stays in the code but never sends a
carousel while the rule is live.
Pure: stubs and temp stores only; nothing live is read or written."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

CORE = Path(__file__).resolve().parent.parent / "core"
sys.path.insert(0, str(CORE))

import carousel_post as CP  # noqa: E402
import music_list as ML  # noqa: E402
import publish_route as PR  # noqa: E402
import pixel_carousels as PC  # noqa: E402

UTC = timezone.utc
NOW = datetime(2026, 11, 23, 15, 0, tzinfo=UTC)        # 10:00 New York, Mon Nov 23


class Patch:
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


def _post(rid, status="queued", **kw):
    return {"request_id": rid, "kind": "carousel", "job_id": "job-" + rid, "ec_id": "ec1", "test_id": "t-" + rid,
            "profile_id": "acct1", "zernio_account_id": "a" * 24, "slides": ["slide_01.jpg", "slide_02.jpg", "slide_03.jpg"],
            "caption": "sunday reset", "scheduled_for": None, "status": status, "actor": "publisher", "at": "2026-11-23T14:00:00Z",
            **kw}


class Base(unittest.TestCase):
    def setUp(self):
        self.p = Patch()
        self.tmp = Path(tempfile.mkdtemp())
        self.p(CP, "STATE", self.tmp / "carousel_posts.json")
        self.p(CP, "READY", self.tmp / "carousel_ready.json")
        self.p(ML, "STORE", self.tmp / "music_list.json")
        self.p(PC, "STORE", self.tmp / "pixel_carousel_posts.json")
        self.p(PR, "live", lambda table=None: True)
        self.p(PC, "_model", lambda job_id: None)
        self.checked = []
        self.blockers = {}

        def check(job_id, ec_id, test_id, **kw):
            self.checked.append(job_id)
            b = self.blockers.get(job_id, [])
            return {"ok": not b, "blockers": b, "profile_id": "acct1", "handle": "scarlett.isz.rose",
                    "slides": ["slide_01.jpg", "slide_02.jpg", "slide_03.jpg"],
                    "both_files": [] if any(not x.startswith("slot under") for x in b)
                    else [f"/both/{job_id}/s{i}.jpg" for i in (1, 2, 3)]}
        self.p(CP, "check", check)
        self.linked = []
        self.p(PC, "_link", lambda row: (self.linked.append(row["request_id"]), CP._save(row["request_id"], linked=True))[1])

    def tearDown(self):
        self.p.undo()

    def seed(self, *posts):
        CP._write({"posts": list(posts), "config": {"enabled": True}, "config_history": []})


class Route(Base):
    def test_every_carousel_routes_to_the_phone(self):
        self.assertEqual(PR.route("carousel", None, True), "phone")
        self.assertEqual(PR.route("carousel", None, False), "phone")      # Vincent: "we gotta pick music"
        self.assertEqual(PR.route("reel", None, False), "zernio")

    def test_table_has_one_carousel_row_on_the_phone(self):
        rows = PR.table(NOW, {"live": True, "day": "2026-11-23", "cta": [], "posts": []})
        car = [r for r in rows if "arousel" in r["content"]]
        self.assertEqual(len(car), 1)
        self.assertEqual((car[0]["route"], car[0]["music"]), ("phone", True))


class ZernioOff(Base):
    def test_run_sends_no_carousel_to_zernio_while_the_rule_is_live(self):
        self.seed(_post("r1"))
        self.p(CP, "snapshot", lambda db_path=None: {"at": "x", "carousel_jobs": 0})
        sent = []
        self.p(CP, "_send", lambda rec, ready: sent.append(rec) or rec)
        out = CP.run()
        self.assertEqual(sent, [])
        self.assertEqual(out["route"], "phone")
        self.assertEqual(CP._read()["posts"][0]["status"], "queued")       # left for the phone, never failed

    def test_send_refuses_on_the_phone_route(self):
        self.seed(_post("r1"))

        class Boom:
            def _upload(self, *_):
                raise AssertionError("uploaded to Zernio")

            def _call(self, *_a, **_k):
                raise AssertionError("posted to Zernio")
        self.p(CP, "_rp", lambda: Boom())
        row = CP._send(CP._read()["posts"][0], {})
        self.assertEqual(row["status"], "queued")

    def test_rule_not_live_keeps_the_zernio_path(self):
        # launch1202 ROUTE (C-CS03, Dec 2): with the phone route off nothing falls back to Zernio silently; the Zernio path is
        # kept and runs only when config zernio_route is set
        self.p(PR, "live", lambda table=None: False)
        self.seed(_post("r1"))
        self.p(CP, "snapshot", lambda db_path=None: {"at": "x", "carousel_jobs": 0})
        sent = []
        self.p(CP, "_send", lambda rec, ready: sent.append(rec["request_id"]) or rec)
        self.assertTrue(CP.run()["route"].startswith("held"))
        self.assertEqual(sent, [])
        d = CP._read()
        d["config"]["zernio_route"] = True
        CP._write(d)
        self.assertEqual(CP.run()["route"], "zernio")
        self.assertEqual(sent, ["r1"])


class Plan(Base):
    def test_queued_carousel_is_planned_with_both_slides_in_order_caption_and_track(self):
        ML.add("Elle", "Come Here", "Room.", use=("carousel",))
        self.seed(_post("r1"))
        out = PC.plan(now=NOW)
        self.assertEqual(out["day"], "2026-11-23")
        [row] = out["rows"]
        self.assertEqual(row["request_id"], "r1")
        self.assertEqual(row["account"], "acct1")
        self.assertEqual(row["slides"], ["/both/job-r1/s1.jpg", "/both/job-r1/s2.jpg", "/both/job-r1/s3.jpg"])
        self.assertEqual(row["caption"], "sunday reset")
        self.assertEqual((row["music"]["track"], row["music"]["artist"]), ("Come Here", "Room."))
        self.assertNotIn("blocker", row)

    def test_story_only_track_is_never_picked_and_empty_list_is_trending(self):
        ML.add("Elle", "Story Song", "", use=("story",))
        self.seed(_post("r1"))
        [row] = PC.plan(now=NOW)["rows"]
        self.assertIsNone(row["music"])                                      # the phone falls back to a trending track
        self.assertTrue(row["slides"])

    def test_the_gate_still_decides(self):
        self.seed(_post("r1"), _post("r2"))
        self.blockers["job-r2"] = ["R-POST-ACCOUNTS: acct1 is not eligible for carousels now: warming up (day 1 of 2)"]
        rows = {r["request_id"]: r for r in PC.plan(now=NOW)["rows"]}
        self.assertEqual(rows["r2"]["slides"], [])
        self.assertIn("R-POST-ACCOUNTS", rows["r2"]["blocker"])
        self.assertIsNone(rows["r2"]["music"])
        self.assertTrue(rows["r1"]["slides"])

    def test_slot_gap_blocker_is_ignored_like_the_zernio_sender(self):
        self.seed(_post("r1"))
        self.blockers["job-r1"] = ["slot under 20 minutes from another feed upload on this account: x"]
        [row] = PC.plan(now=NOW)["rows"]
        self.assertNotIn("blocker", row)

    def test_only_queued_and_due_posts(self):
        self.seed(_post("r1", status="published"), _post("r2", status="phone_posting"), _post("r3", status="failed"),
                  _post("r4", scheduled_for="2026-11-23T18:00:00+00:00"), _post("r5", scheduled_for="2026-11-23T15:10:00+00:00"))
        self.assertEqual([r["request_id"] for r in PC.plan(now=NOW)["rows"]], ["r5"])

    def test_rule_not_live_plans_nothing(self):
        self.p(PR, "live", lambda table=None: False)
        self.seed(_post("r1"))
        out = PC.plan(now=NOW)
        self.assertEqual(out["rows"], [])
        self.assertIn("zernio", out["route"])


class Record(Base):
    def rec(self, **kw):
        base = {"key": "r1", "request_id": "r1", "account": "acct1", "day": "2026-11-23", "dry_run": False,
                "status": "posted", "posted_at": "2026-11-23T15:05:00Z", "music": "Come Here by Room.",
                "music_by": "named", "device_user": 16}
        base.update(kw)
        return base

    def test_posting_then_posted_publishes_once_and_links_the_test(self):
        t = ML.add("Elle", "Come Here", "Room.", use=("carousel",))
        self.seed(_post("r1"))
        PC.record(self.rec(status="posting"))
        self.assertEqual(CP._read()["posts"][0]["status"], "phone_posting")
        self.assertEqual(PC.plan(now=NOW)["rows"], [])                      # never planned again while posting
        out = PC.record(self.rec(music_id=t["id"], music_found=True))
        self.assertTrue(out["counted"])
        row = CP._read()["posts"][0]
        self.assertEqual((row["status"], row["channel"], row["music"], row["music_found"]),
                         ("published", "phone", "Come Here by Room.", True))
        self.assertEqual(self.linked, ["r1"])
        self.assertEqual(ML.view()[0]["misses"], 0)
        with self.assertRaises(ValueError):
            PC.record(self.rec())                                            # never twice
        with self.assertRaises(ValueError):
            PC.record(self.rec(status="posting"))
        self.assertEqual(len(json.loads(PC.STORE.read_text())["posts"]), 2)

    def test_not_found_track_counts_a_miss_and_dry_run_changes_no_post(self):
        t = ML.add("Elle", "Come Here", "Room.", use=("carousel",))
        self.seed(_post("r1"))
        out = PC.record(self.rec(status="dry_run_ok", dry_run=True, music_id=t["id"], music_found=False, music_by="trending"))
        self.assertFalse(out["counted"])
        self.assertEqual(CP._read()["posts"][0]["status"], "queued")
        self.assertEqual(ML.view()[0]["misses"], 1)
        self.assertEqual(self.linked, [])

    def test_wrong_account_or_unknown_post_is_refused(self):
        self.seed(_post("r1"))
        with self.assertRaises(ValueError):
            PC.record(self.rec(account="someone_else"))
        with self.assertRaises(ValueError):
            PC.record(self.rec(request_id="nope", key="nope"))

    def test_skip_keeps_the_post_queued_with_the_reason(self):
        self.seed(_post("r1"))
        PC.record(self.rec(status="skipped", reason="no VPN/proxy connected for this user"))
        row = CP._read()["posts"][0]
        self.assertEqual(row["status"], "queued")
        self.assertIn("VPN", row["phone_last"]["reason"])

    def test_unclear_share_stays_phone_posting(self):
        self.seed(_post("r1"))
        PC.record(self.rec(status="posting"))
        PC.record(self.rec(status="unclear", reason="Share tapped, no upload confirmation"))
        self.assertEqual(CP._read()["posts"][0]["status"], "phone_posting")   # Elle checks the account; never retried


class LinkRow(unittest.TestCase):
    def test_phone_post_row_is_a_valid_carousel_post_without_url(self):
        import carousel_ofm as CO
        m = CO.apply_post({}, PC.post_row({"request_id": "r1", "ec_id": "ec1", "published_at": "2026-11-23T15:05:00Z"}))
        self.assertEqual(m["posts"][0]["id"], "phone:r1")


if __name__ == "__main__":
    unittest.main()
