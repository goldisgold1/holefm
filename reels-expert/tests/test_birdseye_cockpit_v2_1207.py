"""Unit tests for Bird's-Eye Cockpit v2 frames indexer & carousel thumbs (1207).

Covers:
  1. Front-facing camera quality gate (det_score, yaw, pitch, roll, eye-nose symmetry,
     face_bottom_frac outfit visibility, face_area_frac, composite front_score ranking).
  2. 3D Kabsch head-pose solver exactness under synthetic pitch/yaw/roll rotations.
  3. Frame filename parsing (underscores inside reel codes, _thumbnail, _sN, .tmp.jpg skip).
  4. Hair crop box bounds clamping.
  5. query_market_frames: similar-first ordering WITHOUT locking out rest of market (scope=all),
     scope=similar filtering, scope=outliers sorting, q search, pagination, recommended top-6 diversity.
  6. vertical_top_frames: V-1/C5/NC/MR resolution & distinct-creator top-N thumbs.
  7. carousel_thumbs: local slide harvest, expired URL clean skip (no crash), guaranteed
     local fallback chain (cached_slide -> front_frame_fallback -> profile_grid_fallback),
     and query_market_carousels similarity-first ordering + zero broken thumb_url.
"""
from __future__ import annotations

import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))

import carousel_thumbs as CT
import market_front_frames as MFF


def _make_dummy_jpeg(path: Path, size: tuple[int, int] = (360, 640), color: tuple[int, int, int] = (120, 140, 160)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGB", size, color)
    im.save(path, format="JPEG", quality=85)


def _make_dummy_png(path: Path, size: tuple[int, int] = (320, 320)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGB", size, (80, 90, 100))
    im.save(path, format="PNG")


class TestFrontFacingQualityGate(unittest.TestCase):
    def _good_kps(self) -> list[list[float]]:
        # left_eye=300, right_eye=420, nose=360 -> symmetry = 0.50
        return [
            [300.0, 260.0],
            [420.0, 260.0],
            [360.0, 320.0],
            [315.0, 380.0],
            [405.0, 380.0],
        ]

    def test_clean_front_facing_passes_with_high_score(self) -> None:
        ev = MFF.evaluate_face_front_quality(
            det_score=0.91,
            bbox=[240.0, 180.0, 480.0, 460.0],  # bot_frac = 460/1280 = 0.359, area = 0.073
            kps=self._good_kps(),
            pose=(2.0, -3.5, 1.0),
            img_w=720,
            img_h=1280,
        )
        self.assertTrue(ev["passed"])
        self.assertEqual(ev["reason"], "ok")
        self.assertGreater(ev["front_score"], 0.80)
        self.assertLess(abs(ev["yaw"]), 22.0)
        self.assertLess(ev["face_bottom_frac"], 0.65)
        hx1, hy1, hx2, hy2 = ev["hair_crop_box"]
        self.assertGreaterEqual(hx1, 0)
        self.assertGreaterEqual(hy1, 0)
        self.assertLessEqual(hx2, 720)
        self.assertLessEqual(hy2, 1280)
        self.assertLess(hx1, 240)
        self.assertGreater(hx2, 480)

    def test_rejects_side_profile_yaw(self) -> None:
        ev = MFF.evaluate_face_front_quality(
            det_score=0.88,
            bbox=[240.0, 180.0, 480.0, 460.0],
            kps=self._good_kps(),
            pose=(0.0, 24.5, 0.0),
            img_w=720,
            img_h=1280,
        )
        self.assertFalse(ev["passed"])
        self.assertEqual(ev["reason"], "yaw_exceeded")

    def test_rejects_extreme_pitch(self) -> None:
        ev = MFF.evaluate_face_front_quality(
            det_score=0.88,
            bbox=[240.0, 180.0, 480.0, 460.0],
            kps=self._good_kps(),
            pose=(-28.0, 0.0, 0.0),
            img_w=720,
            img_h=1280,
        )
        self.assertFalse(ev["passed"])
        self.assertEqual(ev["reason"], "pitch_exceeded")

    def test_rejects_bad_eye_nose_symmetry(self) -> None:
        # Nose shifted far right -> side profile symmetry = 0.85
        kps = [[300.0, 260.0], [420.0, 260.0], [402.0, 320.0], [315.0, 380.0], [405.0, 380.0]]
        ev = MFF.evaluate_face_front_quality(
            det_score=0.90,
            bbox=[240.0, 180.0, 480.0, 460.0],
            kps=kps,
            pose=(0.0, 5.0, 0.0),
            img_w=720,
            img_h=1280,
        )
        self.assertFalse(ev["passed"])
        self.assertEqual(ev["reason"], "symmetry_fail")

    def test_rejects_zoomed_in_face_no_outfit_space(self) -> None:
        # bbox[3] = 900 / 1280 = 0.703 >= 0.65
        ev = MFF.evaluate_face_front_quality(
            det_score=0.92,
            bbox=[180.0, 300.0, 540.0, 900.0],
            kps=self._good_kps(),
            pose=(0.0, 0.0, 0.0),
            img_w=720,
            img_h=1280,
        )
        self.assertFalse(ev["passed"])
        self.assertEqual(ev["reason"], "face_bottom_frac")

    def test_rejects_low_det_score_and_tiny_face(self) -> None:
        ev_low = MFF.evaluate_face_front_quality(
            det_score=0.58,
            bbox=[240.0, 180.0, 480.0, 460.0],
            kps=self._good_kps(),
            pose=(0.0, 0.0, 0.0),
            img_w=720,
            img_h=1280,
        )
        self.assertFalse(ev_low["passed"])
        self.assertEqual(ev_low["reason"], "det_score")

        ev_tiny = MFF.evaluate_face_front_quality(
            det_score=0.85,
            bbox=[340.0, 200.0, 390.0, 260.0],  # 50*60 / (720*1280) = 0.0032 < 0.012
            kps=[[355.0, 220.0], [375.0, 220.0], [365.0, 232.0], [358.0, 245.0], [372.0, 245.0]],
            pose=(0.0, 0.0, 0.0),
            img_w=720,
            img_h=1280,
        )
        self.assertFalse(ev_tiny["passed"])
        self.assertEqual(ev_tiny["reason"], "face_too_small")

    def test_front_most_yaw_scores_higher(self) -> None:
        ev0 = MFF.evaluate_face_front_quality(
            det_score=0.88,
            bbox=[240.0, 180.0, 480.0, 460.0],
            kps=self._good_kps(),
            pose=(1.0, 1.0, 0.0),
            img_w=720,
            img_h=1280,
        )
        ev18 = MFF.evaluate_face_front_quality(
            det_score=0.88,
            bbox=[240.0, 180.0, 480.0, 460.0],
            kps=self._good_kps(),
            pose=(1.0, 18.0, 0.0),
            img_w=720,
            img_h=1280,
        )
        self.assertTrue(ev0["passed"] and ev18["passed"])
        self.assertGreater(ev0["front_score"], ev18["front_score"])

    def test_3d_pose_solver_synthetic_rotations(self) -> None:
        # Build a 68-pt dummy array embedding canonical rigid pts at _RIGID_68_IDX
        base68 = np.zeros((68, 3), dtype=np.float64)
        for i, idx in enumerate(MFF._RIGID_68_IDX):
            base68[idx] = MFF._CANONICAL_RIGID_3D[i]
        for deg in (18.0, -15.0):
            r = math.radians(deg)
            c, s = math.cos(r), math.sin(r)
            Ry = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
            p, y, rl = MFF.solve_head_pose_3d(base68 @ Ry.T)
            self.assertAlmostEqual(y, deg, delta=0.5)
            self.assertAlmostEqual(p, 0.0, delta=0.5)
            self.assertAlmostEqual(rl, 0.0, delta=0.5)

    def test_filename_parser_handles_underscores_in_codes(self) -> None:
        self.assertEqual(MFF._parse_frame_filename("Dc-2RQ5AQ8__0.jpg"), ("Dc-2RQ5AQ8_", 0))
        self.assertEqual(MFF._parse_frame_filename("Dc-2RQ5AQ8__thumbnail.jpg"), ("Dc-2RQ5AQ8_", 9999))
        self.assertEqual(MFF._parse_frame_filename("DaBck8mSsjj_12.jpg"), ("DaBck8mSsjj", 12))
        self.assertIsNone(MFF._parse_frame_filename("DdLDiNTRK_N_thumbnail.tmp.jpg"))


class TestQueryApisAndCarouselThumbs(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.state = self.tmp / "state"
        self.comp = self.tmp / "competitors"
        self.thumbs = self.state / "carousel_thumbs"
        self.pgrids = self.state / "profile_grids"
        self.index_path = self.state / "front_facing_market_frames.json"
        (self.state / "fingerprints").mkdir(parents=True, exist_ok=True)
        self.pgrids.mkdir(parents=True, exist_ok=True)

        # Model look: M1 = soft face, slim build, large chest, light_brown long hair
        (self.state / "model_looks.json").write_text(
            json.dumps(
                {
                    "models": {
                        "M1": {
                            "codes": {
                                "persona": "everyday",
                                "face": "soft",
                                "build": "slim",
                                "chest": "large",
                                "hair_colour": "light_brown",
                                "hair_length": "long",
                            }
                        }
                    },
                    "fixed": {},
                }
            ),
            encoding="utf-8",
        )

        # Sourcing reels: 3 creators — twin_girl (high sim), close_girl (mid-high sim), other_girl (low sim, huge outlier)
        (self.state / "sourcing.json").write_text(
            json.dumps(
                {
                    "reels": {
                        "R_TWIN1": {"creator": "twin_girl", "views": 80000, "likes": 4000, "x": 3.5, "caption": "cozy morning coffee"},
                        "R_CLOSE1": {"creator": "close_girl", "views": 120000, "likes": 6000, "x": 5.0, "caption": "gym fit check"},
                        "R_OTHER1": {"creator": "other_girl", "views": 950000, "likes": 50000, "x": 18.0, "caption": "viral beach dance"},
                    }
                }
            ),
            encoding="utf-8",
        )

        # Fingerprints looks.json
        (self.state / "fingerprints" / "looks.json").write_text(
            json.dumps(
                {
                    "reels": {
                        "R_TWIN1": {
                            "look": {
                                "face": {"soft": 0.95, "defined": 0.05},
                                "build": {"slim": 0.92, "curvy": 0.08},
                                "chest": {"large": 0.85, "medium": 0.15},
                                "hair_colour": {"light_brown": 0.90, "black": 0.10},
                                "hair_length": {"long": 0.95, "short": 0.05},
                            }
                        },
                        "R_CLOSE1": {
                            "look": {
                                "face": {"soft": 0.75, "defined": 0.25},
                                "build": {"slim": 0.70, "curvy": 0.30},
                                "chest": {"large": 0.60, "medium": 0.40},
                                "hair_colour": {"light_brown": 0.65, "blonde": 0.35},
                                "hair_length": {"long": 0.80, "short": 0.20},
                            }
                        },
                        "R_OTHER1": {
                            "look": {
                                "face": {"soft": 0.05, "defined": 0.95},
                                "build": {"slim": 0.05, "plus": 0.95},
                                "chest": {"large": 0.05, "small": 0.95},
                                "hair_colour": {"light_brown": 0.02, "black": 0.98},
                                "hair_length": {"long": 0.05, "short": 0.95},
                            }
                        },
                    }
                }
            ),
            encoding="utf-8",
        )

        # Vertical mappings
        (self.state / "source_supply.json").write_text(
            json.dumps({"clusters": {"C5": {"usable_ids": ["R_TWIN1", "R_OTHER1"]}}}),
            encoding="utf-8",
        )
        (self.state / "reel_labels.json").write_text(
            json.dumps({"labels": {"R_CLOSE1": {"vertical": "V-1", "cluster_guess": "V-1"}}}),
            encoding="utf-8",
        )
        (self.state / "market_space.json").write_text(
            json.dumps({"reel": {"groups": {"MR99": {"members": ["R_OTHER1"]}}}, "look": {"groups": {}}, "creator": {"groups": {}}}),
            encoding="utf-8",
        )
        (self.state / "persona_map.json").write_text(json.dumps({"reads": {}, "groups": {}}), encoding="utf-8")

        # Create real frame files on disk
        _make_dummy_jpeg(self.comp / "twin_girl" / "frames" / "R_TWIN1_0.jpg")
        _make_dummy_jpeg(self.comp / "close_girl" / "frames" / "R_CLOSE1_0.jpg")
        _make_dummy_jpeg(self.comp / "other_girl" / "frames" / "R_OTHER1_0.jpg")
        # Also create local slide files for carousel C_LOCAL
        _make_dummy_jpeg(self.comp / "twin_girl" / "frames" / "C_LOCAL_s1.jpg")
        _make_dummy_jpeg(self.comp / "twin_girl" / "frames" / "C_LOCAL_s2.jpg")
        # Profile grid fallback for grid_only_girl (who has no front-facing frame)
        _make_dummy_png(self.pgrids / "grid_only_girl.png")

        # Build front_facing_market_frames.json
        index_payload = {
            "schema": "front-facing-market-frames.v1",
            "stats": {"reels_scanned": 3, "reels_passed": 3},
            "items": [
                {
                    "handle": "twin_girl",
                    "code": "R_TWIN1",
                    "frame_rel": "twin_girl/frames/R_TWIN1_0.jpg",
                    "width": 360,
                    "height": 640,
                    "det_score": 0.91,
                    "yaw": 2.0,
                    "pitch": 1.0,
                    "roll": 0.0,
                    "symmetry": 0.50,
                    "face_bottom_frac": 0.40,
                    "face_area_frac": 0.06,
                    "face_bbox": [100, 100, 240, 256],
                    "hair_crop_box": [20, 0, 320, 380],
                    "front_score": 0.93,
                    "views": 80000,
                    "likes": 4000,
                    "outlier_x": 3.5,
                    "vertical": "C5",
                    "verticals": ["C5"],
                    "caption": "cozy morning coffee",
                },
                {
                    "handle": "close_girl",
                    "code": "R_CLOSE1",
                    "frame_rel": "close_girl/frames/R_CLOSE1_0.jpg",
                    "width": 360,
                    "height": 640,
                    "det_score": 0.87,
                    "yaw": 6.0,
                    "pitch": -2.0,
                    "roll": 1.0,
                    "symmetry": 0.48,
                    "face_bottom_frac": 0.42,
                    "face_area_frac": 0.05,
                    "face_bbox": [100, 100, 240, 268],
                    "hair_crop_box": [20, 0, 320, 390],
                    "front_score": 0.85,
                    "views": 120000,
                    "likes": 6000,
                    "outlier_x": 5.0,
                    "vertical": "V-1",
                    "verticals": ["V-1"],
                    "caption": "gym fit check",
                },
                {
                    "handle": "other_girl",
                    "code": "R_OTHER1",
                    "frame_rel": "other_girl/frames/R_OTHER1_0.jpg",
                    "width": 360,
                    "height": 640,
                    "det_score": 0.90,
                    "yaw": 4.0,
                    "pitch": 0.0,
                    "roll": 0.0,
                    "symmetry": 0.51,
                    "face_bottom_frac": 0.39,
                    "face_area_frac": 0.06,
                    "face_bbox": [100, 100, 240, 250],
                    "hair_crop_box": [20, 0, 320, 370],
                    "front_score": 0.90,
                    "views": 950000,
                    "likes": 50000,
                    "outlier_x": 18.0,
                    "vertical": "C5",
                    "verticals": ["C5", "MR99"],
                    "caption": "viral beach dance",
                },
            ],
        }
        self.index_path.write_text(json.dumps(index_payload), encoding="utf-8")

        # Carousel sources with 3 carousels covering every fallback tier
        self.sources_path = self.state / "carousel_sources.json"
        self.sources_path.write_text(
            json.dumps(
                {
                    "posts": {
                        "C_LOCAL": {
                            "code": "C_LOCAL",
                            "creator": "twin_girl",
                            "caption": "sunday brunch carousel",
                            "slides": 4,
                            "likes": 1500,
                            "comments": 40,
                            "x": 2.1,
                            "posted_at": "2026-11-10T10:00:00+00:00",
                            "slide_media": {"slides": [{"n": 1, "u": "https://example.invalid/expired.jpg"}]},
                        },
                        "C_FRONT_FB": {
                            "code": "C_FRONT_FB",
                            "creator": "other_girl",
                            "caption": "beach sunset photos",
                            "slides": 6,
                            "likes": 9900,
                            "comments": 300,
                            "x": 8.4,
                            "posted_at": "2026-11-12T10:00:00+00:00",
                            "slide_media": {"slides": [{"n": 1, "u": "https://example.invalid/403.jpg"}]},
                        },
                        "C_GRID_FB": {
                            "code": "C_GRID_FB",
                            "creator": "grid_only_girl",
                            "caption": "mirror selfie dump",
                            "slides": 3,
                            "likes": 700,
                            "comments": 15,
                            "x": 1.2,
                            "posted_at": "2026-11-15T10:00:00+00:00",
                            "slide_media": {"slides": []},
                        },
                    }
                }
            ),
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self._td.cleanup()

    def test_query_market_frames_similar_first_and_never_locks_out_market(self) -> None:
        res = MFF.query_market_frames(
            model_id="M1",
            mode="outfit",
            scope="all",
            index_path=self.index_path,
            state_dir=self.state,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["total"], 3)
        self.assertEqual(res["similar_count"], 2)
        handles = [it["handle"] for it in res["items"]]
        # Similar girls come FIRST, followed by other_girl (NOT locked out!)
        self.assertEqual(handles[:2], ["twin_girl", "close_girl"])
        self.assertEqual(handles[2], "other_girl")
        self.assertTrue(res["items"][0]["similar"])
        self.assertFalse(res["items"][2]["similar"])
        self.assertTrue(len(res["recommended"]) == 3)
        self.assertEqual(res["recommended"][0]["handle"], "twin_girl")

    def test_query_market_frames_scope_similar_and_search(self) -> None:
        res_sim = MFF.query_market_frames(
            model_id="M1",
            scope="similar",
            index_path=self.index_path,
            state_dir=self.state,
        )
        self.assertEqual(res_sim["total"], 2)
        self.assertTrue(all(it["similar"] for it in res_sim["items"]))

        res_q = MFF.query_market_frames(
            model_id="M1",
            scope="all",
            q="beach",
            index_path=self.index_path,
            state_dir=self.state,
        )
        self.assertEqual(res_q["total"], 1)
        self.assertEqual(res_q["items"][0]["handle"], "other_girl")

        # O(1) get_frame_entry lookup
        ent = MFF.get_frame_entry("twin_girl/frames/R_TWIN1_0.jpg", index_path=self.index_path)
        self.assertIsNotNone(ent)
        self.assertEqual(ent["hair_crop_box"], [20, 0, 320, 380])

    def test_vertical_top_frames_resolves_c_v_and_mr(self) -> None:
        c5 = MFF.vertical_top_frames("C5", limit=3, index_path=self.index_path, state_dir=self.state)
        self.assertEqual(len(c5), 2)
        # Higher outlier_x (18.0) ranks first
        self.assertEqual(c5[0]["code"], "R_OTHER1")
        self.assertEqual(c5[1]["code"], "R_TWIN1")

        v1 = MFF.vertical_top_frames("V1", limit=3, index_path=self.index_path, state_dir=self.state)
        self.assertEqual(len(v1), 1)
        self.assertEqual(v1[0]["code"], "R_CLOSE1")

        mr = MFF.vertical_top_frames("MR99", limit=3, index_path=self.index_path, state_dir=self.state)
        self.assertEqual(len(mr), 1)
        self.assertEqual(mr[0]["code"], "R_OTHER1")

    def test_carousel_thumbs_sync_and_query_zero_broken(self) -> None:
        manifest = CT.sync_carousel_thumbs(
            sources_path=self.sources_path,
            thumbs_dir=self.thumbs,
            comp_dir=self.comp,
            profile_grids_dir=self.pgrids,
            front_index_path=self.index_path,
            fetch_remote=False,
            verbose=False,
        )
        self.assertEqual(manifest["stats"]["total"], 3)
        self.assertEqual(manifest["stats"]["cached_slide_count"], 1)
        self.assertEqual(manifest["stats"]["missing_count"], 0)
        self.assertTrue((self.thumbs / "C_LOCAL_1.jpg").is_file())
        self.assertTrue((self.thumbs / "C_LOCAL_2.jpg").is_file())

        res = CT.query_market_carousels(
            model_id="M1",
            scope="all",
            sources_path=self.sources_path,
            thumbs_dir=self.thumbs,
            state_dir=self.state,
            comp_dir=self.comp,
            profile_grids_dir=self.pgrids,
            front_index_path=self.index_path,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["total"], 3)
        self.assertEqual(res["similar_count"], 1)
        # twin_girl (similar) MUST come first, even though other_girl has more likes!
        self.assertEqual(res["items"][0]["code"], "C_LOCAL")
        self.assertEqual(res["items"][0]["thumb_source"], "cached_slide")
        self.assertEqual(len(res["items"][0]["slide_thumbs"]), 2)
        # other_girl (not similar, high likes) comes next with front_frame_fallback
        self.assertEqual(res["items"][1]["code"], "C_FRONT_FB")
        self.assertEqual(res["items"][1]["thumb_source"], "front_frame_fallback")
        # grid_only_girl comes third with profile_grid_fallback
        self.assertEqual(res["items"][2]["code"], "C_GRID_FB")
        self.assertEqual(res["items"][2]["thumb_source"], "profile_grid_fallback")
        # ZERO broken thumb_urls
        for it in res["items"]:
            self.assertTrue(it["thumb_url"].startswith("/api/birdseye/v2/media?kind="))


if __name__ == "__main__":
    unittest.main()
