"""Unit & HTTP integration tests for Custom A/B Campaigns (ab-campaigns-1208).

Covers:
  1. Default seed campaign (Source-Video Copy vs Non-Source Prompt-Only 1080p)
  2. Mutations: create, add_reel, remove_reel, set_winner, archive, delete
  3. Zernio + Pixel (phone_metrics) live scoring math: median_views, avg_views,
     avg_skip_pct, avg_watch_s, avg_us_pct, avg_pvr_pct, mature_48h/72h,
     leading_arm, and verdict_state transitions
  4. HTTP route auth wall: Vincent 200 vs Elle 403 vs anon 403

Run:
  cd /home/admin/reels-expert && .venv/bin/python -m unittest tests/test_ab_campaigns_1208.py -v
"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT), str(ROOT / "core")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ab_campaigns as ABC  # noqa: E402


SAMPLE_ZRR = {
    "ig_zernio_6ac074bc5e8dfee7dca46e28": {
        "p_a1": {
            "url": "https://www.instagram.com/reel/REELA0001/",
            "published_at": "2026-12-05T12:00:00.000Z",
            "age_hours": 54.0,
            "reads": {"48": {"views": 1000, "reach": 800, "likes": 10, "shares": 2, "saves": 1, "igReelsAvgWatchTime": 7500, "reelsSkipRate": 30.0}},
            "latest": {"views": 1200, "reach": 900, "likes": 15, "shares": 3, "saves": 2, "igReelsAvgWatchTime": 8000, "reelsSkipRate": 32.0},
        },
        "p_a2": {
            "url": "https://www.instagram.com/reel/REELA0002/",
            "published_at": "2026-12-04T00:00:00.000Z",
            "age_hours": 80.0,
            "reads": {"48": {"views": 400}, "72": {"views": 600}},
            "latest": {"views": 600, "reach": 450, "likes": 6, "shares": 0, "saves": 1, "igReelsAvgWatchTime": 6000, "reelsSkipRate": 48.0},
        },
        "p_b1": {
            "url": "https://www.instagram.com/reel/REELB0001/",
            "published_at": "2026-12-05T10:00:00.000Z",
            "age_hours": 50.0,
            "reads": {"48": {"views": 2500}},
            "latest": {"views": 2500, "reach": 1900, "likes": 40, "shares": 8, "saves": 5, "igReelsAvgWatchTime": 10500, "reelsSkipRate": 22.5},
        },
        "p_b2_young": {
            "url": "https://www.instagram.com/reel/REELB0002/",
            "published_at": "2026-12-07T10:00:00.000Z",
            "age_hours": 12.0,
            "reads": {},
            "latest": {"views": 1500, "reach": 1100, "likes": 20, "shares": 4, "saves": 2, "igReelsAvgWatchTime": 9500, "reelsSkipRate": 27.5},
        },
    }
}

SAMPLE_PM = {
    "days": {
        "2026-12-07": {
            "ig_zernio_6ac074bc5e8dfee7dca46e28": {
                "reels": {
                    "REELA0001": {"us_pct": 40.0, "profile_visits_total": 12, "link_clicks_total": 2, "views": 1200},
                    "REELA0002": {"us_pct": 20.0, "profile_visits_total": 6, "link_clicks_total": 0, "views": 600},
                    "REELB0001": {"us_pct": 55.0, "profile_visits_total": 50, "link_clicks_total": 5, "views": 2500},
                }
            }
        }
    }
}


class TestAbCampaignsCore(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.store = Path(self.td.name) / "ab_campaigns.json"
        self.zrr_file = Path(self.td.name) / "zrr.json"
        self.pm_file = Path(self.td.name) / "pm.json"
        self.zrr_file.write_text(json.dumps(SAMPLE_ZRR), encoding="utf-8")
        self.pm_file.write_text(json.dumps(SAMPLE_PM), encoding="utf-8")

    def tearDown(self):
        self.td.cleanup()

    def test_default_seed_campaign(self):
        res = ABC.list_campaigns(store_path=self.store, zrr_path=self.zrr_file, pm_path=self.pm_file)
        self.assertTrue(res["ok"])
        self.assertEqual(res["schema"], "ab-campaigns.v1")
        self.assertEqual(len(res["campaigns"]), 1)
        seed = res["campaigns"][0]
        self.assertEqual(seed["title"], "Source-Video Copy vs Non-Source Prompt-Only (1080p)")
        self.assertEqual(seed["account_id"], "ig_zernio_6ac074bc5e8dfee7dca46e28")
        self.assertEqual(seed["handle"], "scarlett.isz.rose")
        self.assertEqual(seed["read_hours"], [48, 72])
        self.assertEqual(seed["status"], "active")
        self.assertIsNone(seed["winner"])
        self.assertEqual(seed["verdict_state"], "waiting_reels")
        self.assertIsNone(seed["leading_arm"])

        arm_a = seed["arms"][0]
        arm_b = seed["arms"][1]
        self.assertEqual(arm_a["key"], "A")
        self.assertEqual(arm_a["label"], "Source-Video Copy (Dec 5 Batch)")
        self.assertEqual(len(arm_a["reels"]), 6)
        self.assertEqual(
            [r["shortcode"] for r in arm_a["reels"]],
            ABC.SEED_ARM_A_SHORTCODES,
        )
        self.assertTrue(all(r["url"].startswith("https://www.instagram.com/reel/") for r in arm_a["reels"]))
        self.assertEqual(arm_b["key"], "B")
        self.assertEqual(arm_b["label"], "Non-Source Prompt-Only (God Reels Maker 1080p)")
        self.assertEqual(arm_b["reels"], [])

    def test_scoring_math_and_verdict_states(self):
        # Create campaign with Arm A (2 mature reels) and Arm B (1 young reel -> waiting_48h)
        created = ABC.mutate_campaign(
            {
                "action": "create",
                "title": "Hook A vs Hook B",
                "hypothesis": "Higher watch time wins",
                "account_id": "ig_zernio_6ac074bc5e8dfee7dca46e28",
                "handle": "@scarlett.isz.rose",
                "arm_a_label": "Control",
                "arm_b_label": "Variant",
                "arm_a_reels": [
                    "https://www.instagram.com/reel/REELA0001/",
                    "REELA0002",
                ],
                "arm_b_reels": [
                    "https://www.instagram.com/reel/REELB0002/",
                ],
            },
            store_path=self.store,
            zrr_path=self.zrr_file,
            pm_path=self.pm_file,
        )
        camp = created["campaign"]
        self.assertEqual(camp["handle"], "scarlett.isz.rose")
        self.assertEqual(camp["verdict_state"], "waiting_48h")
        self.assertEqual(camp["leading_arm"], "B")  # B median 1500 > A median 900

        arm_a = camp["arms"][0]["summary"]
        self.assertEqual(arm_a["reel_count"], 2)
        self.assertEqual(arm_a["mature_48h"], 2)
        self.assertEqual(arm_a["mature_72h"], 1)
        self.assertEqual(arm_a["total_views"], 1800)
        self.assertEqual(arm_a["median_views"], 900.0)
        self.assertEqual(arm_a["avg_views"], 900.0)
        self.assertEqual(arm_a["avg_skip_pct"], 40.0)
        self.assertEqual(arm_a["avg_watch_s"], 7.0)
        self.assertEqual(arm_a["avg_us_pct"], 30.0)
        # PVR: REELA0001 = 12/1200*100 = 1.0%, REELA0002 = 6/600*100 = 1.0% -> avg 1.0%
        self.assertEqual(arm_a["avg_pvr_pct"], 1.0)

        # Add mature reel to Arm B -> verdict_state becomes ready_for_call
        added = ABC.mutate_campaign(
            {
                "action": "add_reel",
                "campaign_id": camp["id"],
                "arm": "B",
                "url": "https://www.instagram.com/reel/REELB0001/?igsh=xyz",
                "label": "Prompt #1",
            },
            store_path=self.store,
            zrr_path=self.zrr_file,
            pm_path=self.pm_file,
        )
        c2 = added["campaign"]
        self.assertEqual(c2["verdict_state"], "ready_for_call")
        self.assertEqual(c2["leading_arm"], "B")
        arm_b = c2["arms"][1]["summary"]
        self.assertEqual(arm_b["reel_count"], 2)
        self.assertEqual(arm_b["mature_48h"], 1)
        self.assertEqual(arm_b["mature_72h"], 0)
        self.assertEqual(arm_b["total_views"], 4000)
        self.assertEqual(arm_b["median_views"], 2000.0)
        self.assertEqual(arm_b["avg_views"], 2000.0)
        self.assertEqual(arm_b["avg_skip_pct"], 25.0)
        self.assertEqual(arm_b["avg_watch_s"], 10.0)
        self.assertEqual(arm_b["avg_us_pct"], 55.0)
        # PVR: REELB0001 = 50/2500*100 = 2.0%
        self.assertEqual(arm_b["avg_pvr_pct"], 2.0)

    def test_mutations_lifecycle(self):
        # create
        r_create = ABC.mutate_campaign(
            {"action": "create", "title": "Lifecycle Test", "arm_a_label": "Old", "arm_b_label": "New"},
            store_path=self.store,
            zrr_path=self.zrr_file,
            pm_path=self.pm_file,
        )
        cid = r_create["campaign"]["id"]
        self.assertTrue(cid.startswith("ab_"))

        # add_reel + duplicate rejection
        r_add = ABC.mutate_campaign(
            {"action": "add_reel", "campaign_id": cid, "arm": "A", "url": "https://www.instagram.com/reel/REELA0001/"},
            store_path=self.store,
            zrr_path=self.zrr_file,
            pm_path=self.pm_file,
        )
        self.assertEqual(r_add["campaign"]["arms"][0]["summary"]["reel_count"], 1)
        with self.assertRaises(ValueError):
            ABC.mutate_campaign(
                {"action": "add_reel", "campaign_id": cid, "arm": "A", "url": "REELA0001"},
                store_path=self.store,
                zrr_path=self.zrr_file,
                pm_path=self.pm_file,
            )

        # remove_reel
        r_rem = ABC.mutate_campaign(
            {"action": "remove_reel", "campaign_id": cid, "arm": "A", "shortcode": "REELA0001"},
            store_path=self.store,
            zrr_path=self.zrr_file,
            pm_path=self.pm_file,
        )
        self.assertEqual(r_rem["campaign"]["arms"][0]["summary"]["reel_count"], 0)

        # set_winner
        r_win = ABC.mutate_campaign(
            {"action": "set_winner", "campaign_id": cid, "winner": "B"},
            store_path=self.store,
            zrr_path=self.zrr_file,
            pm_path=self.pm_file,
        )
        self.assertEqual(r_win["campaign"]["winner"], "B")
        self.assertEqual(r_win["campaign"]["status"], "completed")
        self.assertEqual(r_win["campaign"]["verdict_state"], "completed")

        # archive
        r_arch = ABC.mutate_campaign(
            {"action": "archive", "campaign_id": cid},
            store_path=self.store,
            zrr_path=self.zrr_file,
            pm_path=self.pm_file,
        )
        self.assertEqual(r_arch["campaign"]["status"], "archived")

        # delete
        r_del = ABC.mutate_campaign(
            {"action": "delete", "campaign_id": cid},
            store_path=self.store,
            zrr_path=self.zrr_file,
            pm_path=self.pm_file,
        )
        self.assertIsNone(r_del["campaign"])
        self.assertFalse(any(c["id"] == cid for c in r_del["campaigns"]))


class TestAbCampaignsHttpAuth(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.store = Path(self.td.name) / "ab_campaigns.json"
        self.zrr_file = Path(self.td.name) / "zrr.json"
        self.pm_file = Path(self.td.name) / "pm.json"
        self.zrr_file.write_text(json.dumps(SAMPLE_ZRR), encoding="utf-8")
        self.pm_file.write_text(json.dumps(SAMPLE_PM), encoding="utf-8")

    def tearDown(self):
        self.td.cleanup()

    def test_vincent_200_vs_elle_403_vs_anon_403(self):
        import dashboard.app as dash_app

        who = {"person": "Vincent"}

        class _TestHandler(dash_app.Handler):
            def _authed(self):
                return True

            def _ops_person(self):
                return who["person"]

            def log_message(self, fmt, *args):
                pass

        srv = ThreadingHTTPServer(("127.0.0.1", 0), _TestHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()

        def _req(method: str, path: str, body: dict | None = None):
            data = json.dumps(body).encode("utf-8") if body is not None else None
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}{path}",
                data=data,
                method=method,
                headers={"Content-Type": "application/json"},
            )
            try:
                with urllib.request.urlopen(req, timeout=5) as resp:
                    return resp.status, json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                raw = exc.read().decode("utf-8", errors="replace")
                try:
                    parsed = json.loads(raw)
                except Exception:
                    parsed = {"raw": raw}
                return exc.code, parsed

        try:
            with mock.patch.object(ABC, "DEFAULT_STORE_PATH", self.store), \
                 mock.patch.object(ABC, "DEFAULT_ZRR_PATH", self.zrr_file), \
                 mock.patch.object(ABC, "DEFAULT_PM_PATH", self.pm_file):
                # Vincent GET -> 200 with seeded campaign
                code, data = _req("GET", "/api/birdseye/v2/ab-campaigns")
                self.assertEqual(code, 200)
                self.assertTrue(data["ok"])
                self.assertEqual(data["schema"], "ab-campaigns.v1")
                self.assertEqual(len(data["campaigns"]), 1)

                # Vincent POST create -> 200
                code_c, data_c = _req(
                    "POST",
                    "/api/birdseye/v2/ab-campaigns/save",
                    {"action": "create", "title": "HTTP Test Campaign"},
                )
                self.assertEqual(code_c, 200)
                self.assertTrue(data_c["ok"])
                self.assertEqual(data_c["campaign"]["title"], "HTTP Test Campaign")

                # Vincent POST invalid action -> 400
                code_bad, _ = _req(
                    "POST",
                    "/api/birdseye/v2/ab-campaigns/save",
                    {"action": "bogus"},
                )
                self.assertEqual(code_bad, 400)

                # Elle -> 403 on GET & POST
                who["person"] = "Elle"
                self.assertEqual(_req("GET", "/api/birdseye/v2/ab-campaigns")[0], 403)
                self.assertEqual(
                    _req("POST", "/api/birdseye/v2/ab-campaigns/save", {"action": "create", "title": "Nope"})[0],
                    403,
                )

                # Anon -> 403 on GET & POST
                who["person"] = None
                self.assertEqual(_req("GET", "/api/birdseye/v2/ab-campaigns")[0], 403)
                self.assertEqual(
                    _req("POST", "/api/birdseye/v2/ab-campaigns/save", {"action": "create", "title": "Nope"})[0],
                    403,
                )
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()