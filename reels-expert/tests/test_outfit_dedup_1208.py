"""Unit & integration tests for Wardrobe visual outfit deduplication & fair all-models wave interleaving."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))

import core.market_front_frames as MFF


def _make_outfit_image(
    path: Path,
    *,
    bg_color: tuple[int, int, int],
    torso_color: tuple[int, int, int],
    pattern: str = "hstripes",
    stripe_color: tuple[int, int, int] | None = None,
    jitter: int = 0,
    size: tuple[int, int] = (360, 640),
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    w, h = size
    im = Image.new("RGB", (w, h), bg_color)
    draw = ImageDraw.Draw(im)
    # Optional background structure so distinct scenes have distinct full-frame dHash
    if pattern == "vstripes":
        for x in range(0, w, 40):
            draw.rectangle((x, 0, x + 20, h), fill=(max(0, bg_color[0] - 50), max(0, bg_color[1] - 40), bg_color[2]))
    elif pattern == "checker":
        for y in range(0, h, 48):
            for x in range(0, w, 48):
                if ((x // 48) + (y // 48)) % 2 == 0:
                    draw.rectangle((x, y, x + 48, y + 48), fill=(30, 50, 40))
    # Face region around y=[100..200], x=[130..230]
    draw.ellipse((130, 100, 230, 200), fill=(225, 185, 160))
    # Torso region below face
    tc = tuple(max(0, min(255, c + jitter)) for c in torso_color)
    draw.rectangle((60, 210, 300, 520), fill=tc)
    if stripe_color is not None:
        sc = tuple(max(0, min(255, c + jitter)) for c in stripe_color)
        if pattern == "hstripes":
            for y in range(230, 500, 45):
                draw.rectangle((70, y, 290, y + 18), fill=sc)
        elif pattern == "vstripes":
            for x in range(70, 290, 36):
                draw.rectangle((x, 220, x + 16, 510), fill=sc)
        elif pattern == "checker":
            for y in range(220, 500, 32):
                for x in range(70, 290, 32):
                    if ((x // 32) + (y // 32)) % 2 == 0:
                        draw.rectangle((x, y, x + 30, y + 30), fill=sc)
    im.save(path, format="JPEG", quality=92)


class TestOutfitDedupAndFairWave(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.comp = self.tmp / "competitors"
        self.state = self.tmp / "state"
        self.comp.mkdir(parents=True, exist_ok=True)
        self.state.mkdir(parents=True, exist_ok=True)
        # Clear module caches for clean isolation
        with MFF._CACHE_LOCK:
            MFF._INDEX_CACHE.update(mtime=-1.0, path="", data=None, by_rel={})
            MFF._DEDUP_CACHE.update(mtime=-1.0, path="", data=None)
            MFF._SIM_CACHE.update(at=0.0, by_model={})

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_torso_crop_box_clamping_and_fallback(self) -> None:
        # Standard face bbox
        box = MFF.compute_torso_crop_box([200, 100, 300, 220], 720, 1280)
        # fw=100, fh=120, cx=250, y2=220
        # x1 = 250 - 150 = 100, x2 = 250 + 150 = 400
        # y1 = round(220 + 4.8) = 225, y2 = round(220 + 336) = 556
        self.assertEqual(box, (100, 225, 400, 556))

        # Face near bottom edge -> too small torso height -> fallback lower-center box
        fb = MFF.compute_torso_crop_box([200, 1150, 300, 1270], 720, 1280)
        self.assertEqual(fb, (int(round(720 * 0.15)), int(round(1280 * 0.38)), int(round(720 * 0.85)), int(round(1280 * 0.92))))

        # Missing bbox -> fallback
        fb2 = MFF.compute_torso_crop_box(None, 400, 800)
        self.assertEqual(fb2, (60, 304, 340, 736))

    def test_visual_dedup_same_creator_cross_creator_and_numeric_resolve(self) -> None:
        # Creator alpha: 2 near-identical red-striped outfits + 1 distinct blue-solid outfit
        f_a1 = "alpha/frames/A1_0.jpg"
        f_a2 = "alpha/frames/A2_0.jpg"
        f_a3 = "alpha/frames/A3_0.jpg"
        # Creator beta: exact repost of A1
        f_b1 = "beta/frames/B1_0.jpg"
        # Numeric handle 15436729155: distinct green outfit, mapped to @sunniiebby in sourcing.json
        f_n1 = "15436729155/frames/N1_0.jpg"

        _make_outfit_image(self.comp / f_a1, bg_color=(240, 240, 240), torso_color=(210, 30, 40), pattern="hstripes", stripe_color=(250, 240, 240), jitter=0)
        _make_outfit_image(self.comp / f_a2, bg_color=(240, 240, 240), torso_color=(210, 30, 40), pattern="hstripes", stripe_color=(250, 240, 240), jitter=3)
        _make_outfit_image(self.comp / f_a3, bg_color=(240, 240, 240), torso_color=(25, 90, 210), pattern="vstripes", stripe_color=(220, 230, 255))
        _make_outfit_image(self.comp / f_b1, bg_color=(240, 240, 240), torso_color=(210, 30, 40), pattern="hstripes", stripe_color=(250, 240, 240), jitter=0)
        _make_outfit_image(self.comp / f_n1, bg_color=(230, 235, 225), torso_color=(30, 170, 60), pattern="checker", stripe_color=(240, 250, 200))

        (self.state / "sourcing.json").write_text(
            json.dumps({"reels": {"N1": {"creator": "sunniiebby", "views": 12000}}}),
            encoding="utf-8",
        )
        index_path = self.state / "front_facing_market_frames.json"
        index_payload = {
            "schema": "front-facing-market-frames.v1",
            "generated_at": "2026-12-07T10:41:14Z",
            "stats": {"reels_scanned": 5},
            "items": [
                {"handle": "alpha", "code": "A1", "frame_rel": f_a1, "width": 360, "height": 640, "face_bbox": [130, 100, 230, 200], "front_score": 0.90, "views": 50000, "outlier_x": 3.0},
                {"handle": "alpha", "code": "A2", "frame_rel": f_a2, "width": 360, "height": 640, "face_bbox": [130, 100, 230, 200], "front_score": 0.80, "views": 5000, "outlier_x": 1.0},
                {"handle": "alpha", "code": "A3", "frame_rel": f_a3, "width": 360, "height": 640, "face_bbox": [130, 100, 230, 200], "front_score": 0.85, "views": 20000, "outlier_x": 2.0},
                {"handle": "beta", "code": "B1", "frame_rel": f_b1, "width": 360, "height": 640, "face_bbox": [130, 100, 230, 200], "front_score": 0.70, "views": 1000, "outlier_x": 0.5},
                {"handle": "15436729155", "code": "N1", "frame_rel": f_n1, "width": 360, "height": 640, "face_bbox": [130, 100, 230, 200], "front_score": 0.88, "views": 12000, "outlier_x": 1.5},
            ],
        }
        index_path.write_text(json.dumps(index_payload), encoding="utf-8")

        cache_path = self.state / "outfit_dedup_cache.json"
        cache = MFF.build_outfit_dedup_cache(
            index_path=index_path,
            comp_dir=self.comp,
            state_dir=self.state,
            cache_path=cache_path,
            workers=1,
            verbose=False,
        )
        st = cache["stats"]
        self.assertEqual(st["raw_frames"], 5)
        self.assertEqual(st["canonical_outfits"], 3)
        self.assertEqual(st["same_creator_removed"], 1)
        self.assertEqual(st["cross_creator_removed"], 1)
        self.assertEqual(st["numeric_handles_resolved"], 1)

        entries = cache["entries"]
        # A1 is canonical for A1 + A2 + B1
        self.assertTrue(entries[f_a1]["is_canonical"])
        self.assertFalse(entries[f_a2]["is_canonical"])
        self.assertFalse(entries[f_b1]["is_canonical"])
        self.assertEqual(entries[f_a1]["duplicate_count"], 3)
        self.assertEqual(set(entries[f_a1]["duplicate_codes"]), {"A1", "A2", "B1"})
        # A3 is distinct
        self.assertTrue(entries[f_a3]["is_canonical"])
        self.assertEqual(entries[f_a3]["duplicate_count"], 1)
        # Numeric handle resolved
        self.assertEqual(entries[f_n1]["display_handle"], "sunniiebby")

        # Query with dedup=True
        res = MFF.query_market_frames(
            model_id="M1",
            dedup=True,
            diverse=True,
            index_path=index_path,
            state_dir=self.state,
            dedup_cache_path=cache_path,
        )
        self.assertEqual(res["raw_total"], 5)
        self.assertEqual(res["total"], 3)
        self.assertEqual(res["dedup_removed_count"], 2)
        self.assertTrue(res["dedup_enabled"])
        self.assertTrue(res["diverse_enabled"])
        by_code = {it["code"]: it for it in res["items"]}
        self.assertEqual(by_code["A1"]["duplicate_count"], 3)
        self.assertEqual(by_code["N1"]["display_handle"], "sunniiebby")

        # Filter by resolved display_handle
        res_num = MFF.query_market_frames(
            model_id="M1",
            creator="sunniiebby",
            dedup=True,
            index_path=index_path,
            state_dir=self.state,
            dedup_cache_path=cache_path,
        )
        self.assertEqual(res_num["total"], 1)
        self.assertEqual(res_num["items"][0]["code"], "N1")
        # Dropdown still includes all indexed creators
        self.assertEqual(len(res_num["creators"]), 3)

        # Query with dedup=False returns all 5 raw frames
        res_raw = MFF.query_market_frames(
            model_id="M1",
            dedup=False,
            index_path=index_path,
            state_dir=self.state,
            dedup_cache_path=cache_path,
        )
        self.assertEqual(res_raw["total"], 5)
        self.assertEqual(res_raw["dedup_removed_count"], 0)
        self.assertFalse(res_raw["dedup_enabled"])

        # Stale cache auto-invalidation when index generated_at changes
        index_payload["generated_at"] = "2026-12-08T00:00:00Z"
        index_path.write_text(json.dumps(index_payload), encoding="utf-8")
        with MFF._CACHE_LOCK:
            MFF._INDEX_CACHE.update(mtime=-1.0, path="", data=None, by_rel={})
        res_stale = MFF.query_market_frames(
            model_id="M1",
            dedup=True,
            index_path=index_path,
            state_dir=self.state,
            dedup_cache_path=cache_path,
        )
        self.assertEqual(res_stale["total"], 5)
        self.assertEqual(res_stale["dedup_removed_count"], 0)

    def test_fair_wave_interleaving_and_toggles(self) -> None:
        # 60 creators: 10 similar (sim=0.75), 50 non-similar (sim=0.20)
        # Creator sim_00 has 15 outfits; all others have 2 outfits each
        items = []
        sim_map = {}
        for i in range(60):
            is_sim = i < 10
            h = f"sim_{i:02d}" if is_sim else f"mkt_{i:02d}"
            sim_map[h] = 0.75 - i * 0.01 if is_sim else 0.20
            n_reels = 15 if i == 0 else 2
            for j in range(n_reels):
                code = f"{h}_C{j:02d}"
                items.append(
                    {
                        "handle": h,
                        "code": code,
                        "frame_rel": f"{h}/frames/{code}_0.jpg",
                        "width": 720,
                        "height": 1280,
                        "front_score": round(0.95 - j * 0.01, 3),
                        "views": 100000 - i * 500 - j * 100,
                        "outlier_x": round(5.0 - j * 0.2 + (0.01 * i), 2),
                    }
                )
        index_path = self.state / "front_facing_market_frames.json"
        index_path.write_text(json.dumps({"generated_at": "2026-12-07T10:00:00Z", "items": items}), encoding="utf-8")

        with mock.patch.object(MFF, "creator_similarity_map", return_value=sim_map):
            # Default diverse=True -> Page 1 (48 items) MUST have 48 unique creators, first 10 are similar
            p1 = MFF.query_market_frames(
                model_id="M1",
                scope="all",
                limit=48,
                offset=0,
                dedup=True,
                diverse=True,
                index_path=index_path,
                state_dir=self.state,
            )
            p1_handles = [it["handle"] for it in p1["items"]]
            self.assertEqual(len(p1_handles), 48)
            self.assertEqual(len(set(p1_handles)), 48)
            self.assertTrue(all(h.startswith("sim_") for h in p1_handles[:10]))
            self.assertTrue(all(h.startswith("mkt_") for h in p1_handles[10:]))
            self.assertEqual(p1["unique_creators_total"], 60)
            self.assertEqual(p1["unique_creators_in_scope"], 60)
            # Creators dropdown sorted similar-first
            self.assertTrue(all(c["similar"] for c in p1["creators"][:10]))

            # diverse=False -> sim_00 dominates top slots
            flat = MFF.query_market_frames(
                model_id="M1",
                scope="all",
                limit=20,
                offset=0,
                dedup=True,
                diverse=False,
                index_path=index_path,
                state_dir=self.state,
            )
            self.assertFalse(flat["diverse_enabled"])
            sim0_count = sum(1 for it in flat["items"] if it["handle"] == "sim_00")
            self.assertGreaterEqual(sim0_count, 10)

            # creator filter isolates sim_00 cleanly
            one = MFF.query_market_frames(
                model_id="M1",
                scope="all",
                creator="sim_00",
                limit=48,
                offset=0,
                index_path=index_path,
                state_dir=self.state,
            )
            self.assertEqual(one["total"], 15)
            self.assertEqual(one["active_creator"], "sim_00")
            self.assertTrue(all(it["handle"] == "sim_00" for it in one["items"]))
            self.assertEqual(len(one["creators"]), 60)

    def test_cockpit_api_market_frames_forwarding_and_elle_403(self) -> None:
        import core.birdseye_cockpit as BC

        # Elle MUST be 403
        d_elle, code_elle = BC.api_market_frames({"model": "M1"}, "Elle")
        self.assertEqual(code_elle, 403)
        self.assertFalse(d_elle["ok"])

        fake_mff = mock.MagicMock()
        fake_mff.query_market_frames.return_value = {
            "ok": True,
            "total": 2,
            "raw_total": 5,
            "dedup_removed_count": 3,
            "dedup_enabled": False,
            "diverse_enabled": False,
            "active_creator": "k8.tierain",
            "unique_creators_total": 145,
            "unique_creators_in_scope": 1,
            "indexed_reels": 3471,
            "creators": [],
            "recommended": [],
            "items": [],
        }
        with mock.patch.dict(sys.modules, {"market_front_frames": fake_mff}):
            d, code = BC.api_market_frames(
                {"model": "M1", "mode": "outfit", "scope": "all", "dedup": "0", "diverse": "0", "creator": "k8.tierain"},
                "Vincent",
            )
        self.assertEqual(code, 200)
        fake_mff.query_market_frames.assert_called_once_with(
            model_id="M1",
            mode="outfit",
            scope="all",
            q="",
            limit=48,
            offset=0,
            dedup=False,
            diverse=False,
            creator="k8.tierain",
        )
        self.assertEqual(d["active_creator"], "k8.tierain")

    def test_production_index_and_dedup_targets(self) -> None:
        if not (MFF.INDEX_PATH.exists() and MFF.DEDUP_CACHE_PATH.exists()):
            self.skipTest("Production index/dedup cache not present")
        p1 = MFF.query_market_frames(model_id="M1", mode="outfit", scope="all", limit=48, offset=0)
        p2 = MFF.query_market_frames(model_id="M1", mode="outfit", scope="all", limit=48, offset=48)
        p3 = MFF.query_market_frames(model_id="M1", mode="outfit", scope="all", limit=48, offset=96)
        p1_creators = {it["handle"] for it in p1["items"]}
        first3_creators = {it["handle"] for it in (p1["items"] + p2["items"] + p3["items"])}
        self.assertGreaterEqual(len(p1_creators), 40, f"Page 1 only had {len(p1_creators)} unique creators")
        self.assertGreaterEqual(len(first3_creators), 135, f"First 3 pages only covered {len(first3_creators)} creators")
        self.assertGreater(p1["dedup_removed_count"], 0)
        self.assertGreaterEqual(p1["unique_creators_total"], 145)
        self.assertGreaterEqual(len(p1["creators"]), 145)

        k8 = MFF.query_market_frames(model_id="M1", mode="outfit", scope="all", creator="k8.tierain", limit=60)
        self.assertGreater(k8["total"], 0)
        self.assertLess(k8["total"], k8["raw_total"])
        self.assertTrue(all(it["handle"] == "k8.tierain" for it in k8["items"]))


if __name__ == "__main__":
    unittest.main()
