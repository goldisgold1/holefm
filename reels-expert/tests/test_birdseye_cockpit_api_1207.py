"""Comprehensive unit & HTTP integration tests for Bird's-Eye Cockpit v2 API (birdseye-cockpit-v2-1207).

Covers:
  1. Vincent (CEO) vs Elle (COO) vs anonymous permission wall across ALL /api/birdseye/v2/* routes + live Handler
  2. Strict zero-leak check on Elle JSON responses (no ML*, V-*, C*, NC*, CC*, EC*, LK*, NET, $, job_id, strategy)
  3. Path-traversal guard & Pillow hair_crop_box cropper in /api/birdseye/v2/media
  4. Outfit picker (market frame + manual data_url upload -> look_library.json LK-* + models.json wardrobe attach)
  5. Unified Hair & Model-Birth AI Studio + live-model face/body lock guard in core/model_maker.py ($0 mocked hooks)
  6. Carousel Studio 4-stage lifecycle (picked/making/ready/posted), swipeable slides, approve/hold/remake, custom add
  7. preset_music priority (source='carousel_preset') in core/pixel_carousels.py + preset_caption in carousel_post.py
  8. Highlights cover upload (Vincent & Elle) + Bio/Default Links save (Vincent only, 403 for Elle, Stacked guard)
  9. Stage A Visual HUD thumbnails & metrics (Vincent only, 403 for Elle)

Run:
  cd /home/admin/reels-expert && .venv/bin/python -m unittest tests.test_birdseye_cockpit_api_1207 -v
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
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

from PIL import Image  # noqa: E402

import birdseye_cockpit as BC  # noqa: E402
import brand_store as BS  # noqa: E402
import carousel_post as CP  # noqa: E402
import elle_map as EM  # noqa: E402
import model_maker as MM  # noqa: E402
import models as MD  # noqa: E402
import music_list as ML  # noqa: E402
import pixel_carousels as PC  # noqa: E402
import reel_factory as RF  # noqa: E402


def _make_jpeg_bytes(w: int = 600, h: int = 800, color=(180, 140, 120)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "JPEG", quality=85)
    return buf.getvalue()


def _make_png_bytes(w: int = 600, h: int = 600, color=(120, 160, 200)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "PNG")
    return buf.getvalue()


def _data_url(raw: bytes, fmt: str = "jpeg") -> str:
    return f"data:image/{fmt};base64," + base64.b64encode(raw).decode("ascii")


class CockpitV2TestBase(unittest.TestCase):
    """Isolated temp filesystem fixture — NEVER touches live state/, models.json, or paid APIs."""

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.tmp = Path(self.td.name)
        self.state = self.tmp / "state"
        self.comp = self.tmp / "competitors"
        self.media = self.tmp / "reel-sources"
        self.story_imgs = self.tmp / "story-images"
        self.artifacts = self.tmp / "artifacts"
        for d in (
            self.state,
            self.comp / "abbykbae" / "frames",
            self.state / "carousel_thumbs",
            self.state / "profile_grids",
            self.state / "own_profiles" / "scarlett.rose.i" / "2026-12-07",
            self.media / "look-library",
            self.media / "look-library-src",
            self.media / "look-library-thumbs",
            self.story_imgs / "highlights",
            self.story_imgs / "modelmaker",
            self.story_imgs / "refs",
            self.artifacts / "job-ready-1",
            self.artifacts / "job-posted-1",
        ):
            d.mkdir(parents=True, exist_ok=True)

        # Seed sample images
        self.frame_path = self.comp / "abbykbae" / "frames" / "DaBck8mSsjj_0.jpg"
        self.frame_path.write_bytes(_make_jpeg_bytes(640, 960, (210, 160, 130)))
        (self.state / "carousel_thumbs" / "DavVcTDlNEx_1.jpg").write_bytes(_make_jpeg_bytes(400, 500))
        (self.state / "profile_grids" / "abbykbae.png").write_bytes(_make_png_bytes(300, 300))
        (self.story_imgs / "refs" / "face_close.jpg").write_bytes(_make_jpeg_bytes(600, 600))
        (self.story_imgs / "refs" / "identity.jpg").write_bytes(_make_jpeg_bytes(600, 800))
        for n in (1, 2, 3):
            (self.artifacts / "job-ready-1" / f"slide_0{n}.png").write_bytes(_make_png_bytes(512, 640))
        for n in (1, 2):
            (self.artifacts / "job-posted-1" / f"slide_0{n}.png").write_bytes(_make_png_bytes(512, 640))

        # Seed models.json (M1 live Scarlett, M2 draft Vivian) + accounts.json
        self.models_doc = {
            "v": 1,
            "default": "M1",
            "models": {
                "M1": {
                    "id": "M1",
                    "name": "Scarlett",
                    "status": "live",
                    "character_id": "default",
                    "brand_core": "BC-01",
                    "destination": "stacked:/@scarlettrose/membership",
                    "team": {"executor": "claude"},
                    "offer_source": "business_state",
                    "refs": {},
                    "workshop": {
                        "persona": {"wardrobe": "", "hair_ref": "", "hairstyle": "long honey-brown waves", "bio": "Hi cutie", "bio_cta": "link below"},
                        "persona_versions": [
                            {
                                "n": 1,
                                "half": "first",
                                "changed": [],
                                "fields": {"wardrobe": "", "hair_ref": "", "hairstyle": "long honey-brown waves", "bio": "Hi cutie", "bio_cta": "link below"},
                                "profile_by_account": {
                                    "scarlett.rose.i": {"bio": "Hi cutie", "link": "https://scarlettroses.com/scarlett1", "highlights": ["Me"]}
                                },
                            }
                        ],
                    },
                },
                "M2": {
                    "id": "M2",
                    "name": "Vivian",
                    "status": "draft",
                    "team": {"executor": "grok"},
                    "offer_source": "own",
                    "offer": {},
                    "refs": {},
                    "hair_words": "",
                    "workshop": {"persona": {}},
                },
            },
            "accounts": {
                "ig_acc_1": {"model": "M1", "role": "money"},
                "ig_acc_2": {"model": "M1", "role": "tester"},
            },
            "log": [],
        }
        (self.state / "models.json").write_text(json.dumps(self.models_doc), encoding="utf-8")
        (self.state / "accounts.json").write_text(
            json.dumps({
                "profiles": [
                    {"id": "ig_acc_1", "platform": "instagram", "handle": "scarlett.rose.i", "ig_handle": "scarlett.rose.i", "zernio_account_id": "a" * 24},
                    {"id": "ig_acc_2", "platform": "instagram", "handle": "scarlett.isz.rose", "ig_handle": "scarlett.isz.rose", "zernio_account_id": "b" * 24},
                ]
            }),
            encoding="utf-8",
        )
        (self.state / "campaigns.json").write_text(json.dumps({"campaigns": []}), encoding="utf-8")
        (self.state / "look_library.json").write_text(
            json.dumps({"schema": "look-library.v220", "entries": {}, "history": []}),
            encoding="utf-8",
        )
        (self.state / "own_profiles.json").write_text(
            json.dumps({
                "accounts": {
                    "scarlett.rose.i": {
                        "handle": "scarlett.rose.i",
                        "profile_id": "ig_acc_1",
                        "model": "M1",
                        "last_day": "2026-12-07",
                        "snaps": [{
                            "day": "2026-12-07",
                            "at": "2026-12-07T03:00:00Z",
                            "bio": "Hi cutie ($99 NET V-1 C2)",
                            "link": "https://scarlettroses.com/scarlett1",
                            "highlights": [{"title": "Me", "file": None}],
                        }],
                    },
                    "scarlett.isz.rose": {
                        "handle": "scarlett.isz.rose",
                        "profile_id": "ig_acc_2",
                        "model": "M1",
                        "last_day": "2026-12-07",
                        "snaps": [{
                            "day": "2026-12-07",
                            "at": "2026-12-07T03:00:00Z",
                            "bio": "FIU | Florida",
                            "link": "",
                            "highlights": [],
                        }],
                    },
                }
            }),
            encoding="utf-8",
        )
        (self.state / "sourcing.json").write_text(
            json.dumps({
                "handles": {
                    "abbykbae": {"handle": "abbykbae", "bio": "miami 🌴 | $500 NET ML1 V-2 C3 NC14 coffee lover"},
                    "sunnymia": {"handle": "sunnymia", "bio": "20 • FL • beach days"},
                },
                "reels": {
                    "DaBck8mSsjj": {"creator": "abbykbae", "views": 120000, "x": 3.8},
                    "ReeL0000002": {"creator": "sunnymia", "views": 45000, "x": 1.4},
                },
            }),
            encoding="utf-8",
        )
        (self.state / "carousel_sources.json").write_text(
            json.dumps({
                "posts": {
                    "DavVcTDlNEx": {
                        "code": "DavVcTDlNEx",
                        "creator": "abbykbae",
                        "caption": "late night coffee $10 NET V-1 CC4 ML2",
                        "slides": 5,
                        "likes": 2100,
                        "comments": 80,
                        "url": "https://www.instagram.com/p/DavVcTDlNEx/",
                        "posted_at": "2026-11-20T12:00:00Z",
                    },
                    "DbSwapCode1": {
                        "code": "DbSwapCode1",
                        "creator": "sunnymia",
                        "caption": "beach sunset dump",
                        "slides": 4,
                        "likes": 950,
                        "comments": 30,
                        "url": "https://www.instagram.com/p/DbSwapCode1/",
                        "posted_at": "2026-11-25T12:00:00Z",
                    },
                }
            }),
            encoding="utf-8",
        )
        (self.state / "carousel_ready.json").write_text(
            json.dumps({
                "at": "2026-12-07T09:40:00+00:00",
                "jobs": {
                    "job-ready-1": {
                        "state": "completed",
                        "account": "@scarlett.rose.i",
                        "test_id": None,
                        "qa": {"EC-1": "approved"},
                        "qa_by": "image inspector (storycar-1203)",
                        "slides": [
                            {"n": n, "name": f"slide_0{n}.png", "path": str(self.artifacts / "job-ready-1" / f"slide_0{n}.png"), "size": 1000}
                            for n in (1, 2, 3)
                        ],
                        "updated_at": 1794500000.0,
                        "caption": "photo booths 4L $50 NET C2 V-1",
                        "title": "CC4 Dump ML1",
                    },
                    "job-making-1": {
                        "state": "running",
                        "account": "@scarlett.isz.rose",
                        "test_id": None,
                        "qa": {},
                        "qa_by": "",
                        "slides": [],
                        "updated_at": 1794490000.0,
                        "caption": "coffee run",
                        "title": "Making dump",
                    },
                    "job-posted-1": {
                        "state": "completed",
                        "account": "@scarlett.rose.i",
                        "test_id": None,
                        "qa": {"EC-1": "approved"},
                        "qa_by": "image inspector (storycar-1203)",
                        "slides": [
                            {"n": n, "name": f"slide_0{n}.png", "path": str(self.artifacts / "job-posted-1" / f"slide_0{n}.png"), "size": 1000}
                            for n in (1, 2)
                        ],
                        "updated_at": 1794510000.0,
                        "caption": "posted fit check",
                        "title": "Posted carousel",
                    },
                },
            }),
            encoding="utf-8",
        )
        (self.state / "carousel_posts.json").write_text(
            json.dumps({
                "config": {"enabled": True, "min_gap_min": 20, "caption_max": 125},
                "posts": [
                    {
                        "request_id": "req-posted-1",
                        "kind": "carousel",
                        "job_id": "job-posted-1",
                        "ec_id": "EC-1",
                        "profile_id": "ig_acc_1",
                        "status": "published",
                        "caption": "posted fit check",
                        "at": "2026-12-06T18:45:00Z",
                    },
                    {
                        "request_id": "req-ready-1",
                        "kind": "carousel",
                        "job_id": "job-ready-1",
                        "ec_id": "EC-1",
                        "profile_id": "ig_acc_1",
                        "status": "queued",
                        "caption": "original caption",
                        "scheduled_for": "2026-12-07T18:45:00-05:00",
                        "grid": True,
                        "at": "2026-12-07T01:00:00Z",
                    },
                ],
                "config_history": [],
            }),
            encoding="utf-8",
        )
        (self.state / "carousel_plan.json").write_text(
            json.dumps({"v": 1, "plans": {}, "audits": {}, "jobs": {}}),
            encoding="utf-8",
        )
        (self.state / "carousels_hold.json").write_text(json.dumps({"on": False}), encoding="utf-8")
        (self.state / "content_ok.json").write_text(json.dumps({"items": {}, "log": []}), encoding="utf-8")
        (self.state / "source_supply.json").write_text(
            json.dumps({
                "clusters": {
                    "V-1": {"usable": 40, "in_use": 5, "threshold": 14, "production": False, "usable_ids": ["DaBck8mSsjj", "ReeL0000002"]},
                    "V-2": {"usable": 25, "in_use": 2, "threshold": 14, "production": False, "usable_ids": ["DaBck8mSsjj"]},
                }
            }),
            encoding="utf-8",
        )
        (self.state / "model_maker.on").write_text("on", encoding="utf-8")
        # Seed cached WaveSpeed schema metadata so unit tests make ZERO outbound HTTP requests
        (self.state / "model_maker.json").write_text(
            json.dumps({
                "drafts": {},
                "calls": {},
                "ledger": [],
                "pic_kind": {},
                "schema": {
                    "ts": 4102444800.0,
                    "at": "2026-12-07T09:00:00Z",
                    "models": {
                        "google/nano-banana-2.1/text-to-image": {"name": "Nano Banana 2.1", "base_price": 0.04, "request": {"properties": {}}},
                        "google/nano-banana-2.1/edit": {"name": "Nano Banana 2.1 Edit", "base_price": 0.04, "request": {"properties": {}}},
                        "openai/gpt-image-2.6-sunburst/text-to-image": {"name": "GPT Image 2.6", "base_price": 0.065, "request": {"properties": {}}},
                        "openai/gpt-image-2.6-sunburst/edit": {"name": "GPT Image 2.6 Edit", "base_price": 0.065, "request": {"properties": {}}},
                        "bytedance/seedream-v5.5/edit": {"name": "Seedream 5.5", "base_price": 0.028, "request": {"properties": {}}},
                    },
                },
            }),
            encoding="utf-8",
        )

        # Patch module paths cleanly via ExitStack
        self.patches = [
            mock.patch.object(BC, "STATE", self.state),
            mock.patch.object(BC, "COMP_ROOT", self.comp),
            mock.patch.object(BC, "CAROUSEL_STORE", self.state / "birdseye_carousels.json"),
            mock.patch.object(BC, "HIGHLIGHTS_STORE", self.state / "birdseye_highlights.json"),
            mock.patch.object(BC, "HAIR_CROPS_DIR", self.state / "hair_crops"),
            mock.patch.object(BC, "CAROUSEL_THUMBS_DIR", self.state / "carousel_thumbs"),
            mock.patch.object(BC, "PROFILE_GRIDS_DIR", self.state / "profile_grids"),
            mock.patch.object(BC, "OWN_PROFILES_DIR", self.state / "own_profiles"),
            mock.patch.object(BC, "HIGHLIGHTS_IMG_ROOT", self.story_imgs / "highlights"),
            mock.patch.object(BC, "MODELMAKER_IMG_ROOT", self.story_imgs / "modelmaker"),
            mock.patch.object(BC, "REFS_IMG_ROOT", self.story_imgs / "refs"),
            mock.patch.object(BC, "ARTIFACTS_ROOT", self.artifacts),
            mock.patch.object(BC, "MEDIA_BOTH_ROOT", self.media),
            mock.patch.object(MD, "STATE", self.state),
            mock.patch.object(MD, "STORE", self.state / "models.json"),
            mock.patch.object(MD, "LOCK", self.state / ".models.lock"),
            mock.patch.object(MD, "REFS_ROOT", self.story_imgs / "refs"),
            mock.patch.object(RF, "MEDIA", self.media),
            mock.patch.object(RF, "LIB_DIR", self.media / "look-library"),
            mock.patch.object(RF, "LIBRARY", self.state / "look_library.json"),
            mock.patch.object(RF, "L_LOCK", self.state / ".look_library.lock"),
            mock.patch.object(RF, "ROOTS", (str(self.media), str(self.story_imgs))),
            mock.patch.object(BS, "UPLOADS", self.media / "look-library-src"),
            mock.patch.object(BS, "THUMBS", self.media / "look-library-thumbs"),
            mock.patch.object(MM, "STATE", self.state),
            mock.patch.object(MM, "STORE", self.state / "model_maker.json"),
            mock.patch.object(MM, "LOCKF", self.state / ".model_maker.lock"),
            mock.patch.object(MM, "SWITCH", self.state / "model_maker.on"),
            mock.patch.object(MM, "IMG_ROOT", self.story_imgs / "modelmaker"),
            mock.patch.object(MM, "MARKET_ROOT", self.comp),
            mock.patch.object(ML, "STORE", self.state / "music_list.json"),
            mock.patch.object(CP, "STATE", self.state / "carousel_posts.json"),
            mock.patch.object(CP, "READY", self.state / "carousel_ready.json"),
            mock.patch.object(CP, "LOCKF", self.state / ".carousel_posts.lock"),
            mock.patch.object(PC, "STORE", self.state / "pixel_carousel_posts.json"),
        ]
        for p in self.patches:
            p.start()
        BC._STAGEA_MEMO.clear()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        BC._STAGEA_MEMO.clear()
        self.td.cleanup()


class TestPermissionWallAndElleSecurity(CockpitV2TestBase):
    def test_ceo_only_endpoints_return_403_for_elle_and_anon(self):
        ceo_gets = [
            ("/api/birdseye/v2/market-frames", {"model": "M1"}),
            ("/api/birdseye/v2/studio/state", {"model": "M1", "slot": "hair"}),
            ("/api/birdseye/v2/stagea-visual", {"model": "M1"}),
        ]
        for path, q in ceo_gets:
            _, code_e = BC.api_get(path, q, "Elle")
            _, code_a = BC.api_get(path, q, None)
            self.assertEqual(code_e, 403, f"Elle must get 403 on GET {path}")
            self.assertEqual(code_a, 403, f"Anon must get 403 on GET {path}")

        ceo_posts = [
            ("/api/birdseye/v2/outfit/pick", {"model": "M1", "frame_rel": "abbykbae/frames/DaBck8mSsjj_0.jpg"}),
            ("/api/birdseye/v2/studio/generate", {"model": "M1", "slot": "hair", "ai_model": "nano-banana-2.1", "prompt": "test"}),
            ("/api/birdseye/v2/studio/save", {"model": "M1", "slot": "hair", "frame_rel": "abbykbae/frames/DaBck8mSsjj_0.jpg"}),
            ("/api/birdseye/v2/stagea-override", {"model": "M1", "handle": "@scarlett.isz.rose", "cluster": "V-1"}),
            ("/api/birdseye/v2/profile-bio/save", {"model": "M1", "bio": "new bio"}),
        ]
        for path, body in ceo_posts:
            _, code_e = BC.api_post(path, body, "Elle")
            _, code_a = BC.api_post(path, body, None)
            self.assertEqual(code_e, 403, f"Elle must get 403 on POST {path}")
            self.assertEqual(code_a, 403, f"Anon must get 403 on POST {path}")

        # CEO-only media kinds
        for kind in ("hair", "modelmaker", "ref"):
            _, code_e, _ = BC.media_file({"kind": kind, "path": "face_close.jpg"}, "Elle")
            self.assertEqual(code_e, 403, f"Elle must get 403 on media kind={kind}")

    def test_elle_allowed_endpoints_have_zero_ceo_codes_money_or_strategy(self):
        forbidden_rx = re.compile(r"\b(ML\d+|V-\d+|N?C\d+|CC\d+|EC-?\d+|LK-[A-Za-z0-9]+|camp_\d+|NET)\b|\$")
        forbidden_keys = {"job_id", "test_id", "ec_id", "cluster_id", "profile_id", "similarity", "outlier_x", "cost_usd", "spend"}

        def assert_clean_tree(obj, label):
            serialized = json.dumps(obj, ensure_ascii=False)
            m = forbidden_rx.search(serialized)
            self.assertIsNone(m, f"{label} leaked CEO code/money token: {m.group(0) if m else ''} in {serialized[:400]}")

            def walk(o):
                if isinstance(o, dict):
                    for k, v in o.items():
                        self.assertNotIn(k, forbidden_keys, f"{label} leaked forbidden key {k}")
                        walk(v)
                elif isinstance(o, list):
                    for x in o:
                        walk(x)
            walk(obj)

        with mock.patch("bridge_admin.pages_by_account", return_value={
            "ig_acc_1": [{"live": True, "addresses": ["scarlettroses.com/scarlett1"]}],
            "ig_acc_2": [{"live": True, "addresses": ["scarlettroses.com/scarlett-isz-rose"]}],
        }):
            d_car, c_car = BC.api_get("/api/birdseye/v2/carousels", {"model": "M1"}, "Elle")
            self.assertEqual(c_car, 200)
            self.assertEqual(d_car["role"], "coo")
            assert_clean_tree(d_car, "GET /carousels (Elle)")

            d_mkt, c_mkt = BC.api_get("/api/birdseye/v2/carousels/market", {"model": "M1"}, "Elle")
            self.assertEqual(c_mkt, 200)
            self.assertEqual(d_mkt["role"], "coo")
            assert_clean_tree(d_mkt, "GET /carousels/market (Elle)")

            d_prof, c_prof = BC.api_get("/api/birdseye/v2/profile-panel", {"model": "M1"}, "Elle")
            self.assertEqual(c_prof, 200)
            self.assertTrue(d_prof["can_edit_highlights"])
            self.assertFalse(d_prof["can_edit_bio"])
            assert_clean_tree(d_prof, "GET /profile-panel (Elle)")


class TestMediaSecurityAndHairCrop(CockpitV2TestBase):
    def test_path_traversal_blocked(self):
        for bad in ("../state/models.json", "/etc/passwd", "abbykbae/../../etc/passwd", "a\\..\\b.jpg"):
            f, code, _ = BC.media_file({"kind": "comp", "path": bad}, "Vincent")
            self.assertIsNone(f)
            self.assertEqual(code, 404)

    def test_hair_crop_uses_hair_crop_box_with_pillow(self):
        fake_mff = mock.MagicMock()
        fake_mff.get_frame_entry.return_value = {"hair_crop_box": [100, 40, 420, 400]}
        with mock.patch.dict(sys.modules, {"market_front_frames": fake_mff}):
            f, code, _ = BC.media_file({"kind": "hair", "path": "abbykbae/frames/DaBck8mSsjj_0.jpg"}, "Vincent")
        self.assertEqual(code, 200)
        self.assertIsNotNone(f)
        self.assertTrue(f.is_file())
        with Image.open(f) as im:
            self.assertEqual(im.size, (320, 360))

    def test_slide_served_by_opaque_slot_id_for_elle(self):
        f, code, _ = BC.media_file({"kind": "slide", "slot": "slot-1", "n": "1", "model": "M1"}, "Elle")
        self.assertEqual(code, 200)
        self.assertIsNotNone(f)
        self.assertEqual(f.name, "slide_01.png")


class TestOutfitPick(CockpitV2TestBase):
    def test_market_frames_delegates_and_attaches_current_wardrobe(self):
        fake_mff = mock.MagicMock()
        fake_mff.query_market_frames.return_value = {
            "ok": True, "model_id": "M1", "mode": "outfit", "scope": "all", "q": "", "limit": 48, "offset": 0,
            "total": 1, "similar_count": 1, "indexed_reels": 100,
            "recommended": [{"handle": "abbykbae", "code": "DaBck8mSsjj", "frame_rel": "abbykbae/frames/DaBck8mSsjj_0.jpg", "similarity": 0.91}],
            "items": [{"handle": "abbykbae", "code": "DaBck8mSsjj", "frame_rel": "abbykbae/frames/DaBck8mSsjj_0.jpg", "similarity": 0.91}],
        }
        with mock.patch.dict(sys.modules, {"market_front_frames": fake_mff}):
            d, code = BC.api_get("/api/birdseye/v2/market-frames", {"model": "M1", "mode": "outfit", "scope": "all"}, "Vincent")
        self.assertEqual(code, 200)
        self.assertFalse(d["building"])
        self.assertEqual(d["total"], 1)
        self.assertIn("current_wardrobe", d)
        self.assertIn("current_hair", d)

    def test_outfit_pick_market_frame_attaches_to_wardrobe(self):
        d, code = BC.api_post(
            "/api/birdseye/v2/outfit/pick",
            {
                "model": "M1",
                "frame_rel": "abbykbae/frames/DaBck8mSsjj_0.jpg",
                "handle": "abbykbae",
                "code": "DaBck8mSsjj",
                "tag": "Cream off-shoulder sweater",
                "description": "Fitted cream ribbed off-shoulder sweater with light denim jeans.",
                "attach_wardrobe": True,
            },
            "Vincent",
        )
        self.assertEqual(code, 200, d)
        self.assertTrue(d["ok"])
        eid = d["entry"]["id"]
        self.assertTrue(eid.startswith("LK-"))
        self.assertIn(eid, d["wardrobe_ids"])
        # Persisted in look_library.json as ready AND in models.json wardrobe
        lib = json.loads((self.state / "look_library.json").read_text(encoding="utf-8"))
        self.assertEqual(lib["entries"][eid]["family"], "outfit")
        self.assertEqual(lib["entries"][eid]["image_status"], "ready")
        md = MD.load()
        self.assertIn(eid, md["models"]["M1"]["workshop"]["persona"]["wardrobe"])
        self.assertIn(eid, md["models"]["M1"]["workshop"]["persona_versions"][-1]["fields"]["wardrobe"])

    def test_outfit_pick_manual_upload_no_attach(self):
        d, code = BC.api_post(
            "/api/birdseye/v2/outfit/pick",
            {
                "model": "M1",
                "data_url": _data_url(_make_png_bytes(400, 500), "png"),
                "tag": "Custom sundress",
                "description": "Floral white summer mini sundress worn outdoors in daylight.",
                "attach_wardrobe": False,
            },
            "Vincent",
        )
        self.assertEqual(code, 200, d)
        self.assertFalse(d["attached"])
        self.assertNotIn(d["entry"]["id"], d["wardrobe_ids"])


class TestModelMakerLiveGuardAndStudio(CockpitV2TestBase):
    def test_live_model_blocks_face_and_body_allows_hair(self):
        # State shows face locked on live M1
        st_face, c1 = BC.api_get("/api/birdseye/v2/studio/state", {"model": "M1", "slot": "face"}, "Vincent")
        self.assertEqual(c1, 200)
        self.assertTrue(st_face["slot_locked"])
        self.assertEqual(st_face["allowed_slots"], ["hair"])
        self.assertEqual([x["key"] for x in st_face["ai_models"]], ["nano-banana-2.1", "gpt-image-2.6", "seedream-5.5"])

        # Attempting to generate or save face/body on live M1 MUST fail with 400 and ZERO HTTP calls
        http_spy = mock.MagicMock()
        with mock.patch.object(MM, "HTTP_HOOK", http_spy):
            r_gen, c_gen = BC.api_post(
                "/api/birdseye/v2/studio/generate",
                {"model": "M1", "slot": "face", "ai_model": "nano-banana-2.1", "prompt": "change her face"},
                "Vincent",
            )
            self.assertEqual(c_gen, 400)
            self.assertIn("locked face and body", r_gen["error"])

            r_body, c_body = BC.api_post(
                "/api/birdseye/v2/studio/save",
                {"model": "M1", "slot": "body", "data_url": _data_url(_make_jpeg_bytes(600, 600))},
                "Vincent",
            )
            self.assertEqual(c_body, 400)
            http_spy.assert_not_called()

        # Hair edit on live M1 succeeds with mocked WaveSpeed hooks ($0 spent!)
        out_jpg = _make_jpeg_bytes(640, 800, (140, 100, 80))

        def fake_http(method, path, body, timeout):
            if path == "/model/pricing":
                return 200, {"data": {"unit_price": 0.04}}
            if method == "POST" and "nano-banana-2.1/edit" in path:
                return 200, {"data": {"id": "pred_hair_1", "outputs": ["https://cdn.example.test/out.jpg"]}}
            return 404, {"error": "unexpected " + path}

        with mock.patch.object(MM, "HTTP_HOOK", fake_http), \
             mock.patch.object(MM, "UPLOAD_HOOK", lambda p: "https://ws.test/up/" + Path(p).name), \
             mock.patch.object(MM, "DOWNLOAD_HOOK", lambda u: out_jpg):
            r_ok, c_ok = BC.api_post(
                "/api/birdseye/v2/studio/generate",
                {
                    "model": "M1",
                    "slot": "hair",
                    "ai_model": "nano-banana-2.1",
                    "frame_rel": "abbykbae/frames/DaBck8mSsjj_0.jpg",
                    "prompt": "Give image 1 sleek copper-blonde curtain bangs matching image 2.",
                    "request_id": "test-hair-req-001",
                },
                "Vincent",
            )
        self.assertEqual(c_ok, 200, r_ok)
        img_id = r_ok["image"]["id"]
        self.assertEqual(r_ok["image"]["family"], "nano-banana-2.1")

        # Save generated hair image -> look_library (family='hair') + models.json hair_ref
        r_save, c_save = BC.api_post(
            "/api/birdseye/v2/studio/save",
            {
                "model": "M1",
                "slot": "hair",
                "image_id": img_id,
                "tag": "Copper blonde bangs",
                "description": "Sleek copper-blonde layered waves with soft curtain bangs.",
            },
            "Vincent",
        )
        self.assertEqual(c_save, 200, r_save)
        self.assertTrue(r_save["hair_ref"].startswith("LK-"))
        md = MD.load()
        self.assertEqual(md["models"]["M1"]["workshop"]["persona"]["hair_ref"], r_save["hair_ref"])

    def test_draft_model_allows_face_birth_and_save_ref(self):
        out_jpg = _make_jpeg_bytes(640, 800, (190, 150, 140))

        def fake_http(method, path, body, timeout):
            if path == "/model/pricing":
                return 200, {"data": {"unit_price": 0.065}}
            if method == "POST" and "gpt-image-2.6" in path:
                return 200, {"data": {"id": "pred_m2_1", "outputs": ["https://cdn.example.test/m2.jpg"]}}
            return 404, {"error": "unexpected"}

        with mock.patch.object(MM, "HTTP_HOOK", fake_http), \
             mock.patch.object(MM, "UPLOAD_HOOK", lambda p: "https://ws.test/up/" + Path(p).name), \
             mock.patch.object(MM, "DOWNLOAD_HOOK", lambda u: out_jpg):
            r_ok, c_ok = BC.api_post(
                "/api/birdseye/v2/studio/generate",
                {
                    "model": "M2",
                    "slot": "face",
                    "ai_model": "gpt-image-2.6",
                    "prompt": "Natural sunlit portrait of a young adult woman with hazel eyes.",
                    "request_id": "test-m2-face-001",
                },
                "Vincent",
            )
        self.assertEqual(c_ok, 200, r_ok)
        img_id = r_ok["image"]["id"]

        r_save, c_save = BC.api_post(
            "/api/birdseye/v2/studio/save",
            {"model": "M2", "slot": "face", "image_id": img_id},
            "Vincent",
        )
        self.assertEqual(c_save, 200, r_save)
        self.assertEqual(r_save["ref_kind"], "face_close")
        self.assertTrue((self.story_imgs / "refs" / "M2" / "face_close.jpg").is_file())


class TestCarouselStudioAndPresetMusicPriority(CockpitV2TestBase):
    def test_four_stage_lifecycle_and_actions(self):
        # Initial state has posted (slot-1), ready (slot-2), making (slot-3), picked (slot-4..6)
        d, code = BC.api_get("/api/birdseye/v2/carousels", {"model": "M1"}, "Vincent")
        self.assertEqual(code, 200)
        stages = {s["stage"] for s in d["slots"]}
        self.assertEqual(stages, {"posted", "ready", "making", "picked"})
        ready_slot = next(s for s in d["slots"] if s["stage"] == "ready")
        self.assertEqual(ready_slot["approval_state"], "auto_approved")
        self.assertEqual(len(ready_slot["our_slides"]), 3)

        # Elle ticks approve on ready_slot
        r_app, c_app = BC.api_post(
            "/api/birdseye/v2/carousels/action",
            {"model": "M1", "action": "approve", "slot_id": ready_slot["slot_id"]},
            "Elle",
        )
        self.assertEqual(c_app, 200)
        self.assertEqual(r_app["slot"]["approval_state"], "approved_by_elle")

        # Elle holds ready_slot, then marks remake
        r_hold, _ = BC.api_post(
            "/api/birdseye/v2/carousels/action",
            {"model": "M1", "action": "hold", "slot_id": ready_slot["slot_id"], "note": "Check slide 2"},
            "Elle",
        )
        self.assertEqual(r_hold["slot"]["approval_state"], "held")

        r_rem, _ = BC.api_post(
            "/api/birdseye/v2/carousels/action",
            {"model": "M1", "action": "remake", "slot_id": ready_slot["slot_id"]},
            "Elle",
        )
        self.assertEqual(r_rem["slot"]["approval_state"], "remake")
        self.assertEqual(r_rem["slot"]["stage"], "making")

        # Swap source on slot-5 -> stage becomes picked with new source_code
        r_swap, c_swap = BC.api_post(
            "/api/birdseye/v2/carousels/action",
            {
                "model": "M1",
                "action": "pick_or_swap_source",
                "slot_id": "slot-5",
                "source_code": "DbSwapCode1",
                "source_creator": "sunnymia",
                "preset_caption": "golden hour dump",
                "preset_music": "Sunset Lover",
                "save_to_music_list": True,
            },
            "Elle",
        )
        self.assertEqual(c_swap, 200, r_swap)
        self.assertEqual(r_swap["slot"]["stage"], "picked")
        self.assertEqual(r_swap["slot"]["source_code"], "DbSwapCode1")
        self.assertEqual(r_swap["slot"]["preset_music"], "Sunset Lover")
        # Also added to shared music_list.json!
        tracks = [t["track"] for t in ML.view()]
        self.assertIn("Sunset Lover", tracks)

        # Add custom carousel
        r_cus, c_cus = BC.api_post(
            "/api/birdseye/v2/carousels/action",
            {
                "model": "M1",
                "action": "add_custom",
                "title": "Miami coffee morning",
                "preset_caption": "iced matcha run",
                "preset_music": "Espresso",
                "data_url": _data_url(_make_jpeg_bytes(400, 500)),
            },
            "Elle",
        )
        self.assertEqual(c_cus, 200, r_cus)
        self.assertTrue(r_cus["slot"]["custom"])
        self.assertTrue(r_cus["slot"]["source_thumb_url"].startswith("/api/birdseye/v2/media?kind=carousel_thumb"))

    def test_preset_music_priority_and_preset_caption_in_pixel_carousels(self):
        # Seed shared music_list with a fallback track
        ML.add("Vincent", "Fallback Shared Song", "Artist A", use=("carousel", "story"))

        # Find the slot linked to job-ready-1 and set preset_music + preset_caption via Cockpit action
        d0, _ = BC.api_get("/api/birdseye/v2/carousels", {"model": "M1"}, "Vincent")
        slot_ready = next(s for s in d0["slots"] if s.get("job_id") == "job-ready-1")
        r_meta, c_meta = BC.api_post(
            "/api/birdseye/v2/carousels/action",
            {
                "model": "M1",
                "action": "update_meta",
                "slot_id": slot_ready["slot_id"],
                "preset_caption": "custom cockpit caption!",
                "preset_music": "Exact Preset Track",
                "preset_music_artist": "DJ Exact",
            },
            "Elle",
        )
        self.assertEqual(c_meta, 200, r_meta)

        # Verify pixel_carousels.plan() prioritizes preset_music FIRST with source='carousel_preset'
        # and carries preset_caption straight through!
        fake_check = {
            "ok": True,
            "blockers": [],
            "profile_id": "ig_acc_1",
            "handle": "scarlett.rose.i",
            "slides": ["slide_01.png", "slide_02.png", "slide_03.png"],
            "both_files": ["/tmp/b1.png", "/tmp/b2.png", "/tmp/b3.png"],
        }
        now_dt = datetime(2026, 12, 7, 23, 45, tzinfo=timezone.utc)  # 18:45 NY
        with mock.patch.object(PC, "_phone", return_value=True), \
             mock.patch.object(PC.PS, "allowed", return_value=(True, "")), \
             mock.patch.object(CP, "check", return_value=fake_check) as check_spy:
            pl = PC.plan(day="2026-12-07", now=now_dt)
        self.assertEqual(len(pl["rows"]), 1)
        row = pl["rows"][0]
        self.assertEqual(row["caption"], "custom cockpit caption!")
        self.assertEqual(row["music"], {"track": "Exact Preset Track", "artist": "DJ Exact", "source": "carousel_preset"})
        # Confirm check() received the preset caption too
        self.assertEqual(check_spy.call_args.kwargs["caption"], "custom cockpit caption!")

        # Clear preset_music -> falls back to music_list.py ('Fallback Shared Song')
        BC.api_post(
            "/api/birdseye/v2/carousels/action",
            {"model": "M1", "action": "update_meta", "slot_id": slot_ready["slot_id"], "preset_music": ""},
            "Elle",
        )
        with mock.patch.object(PC, "_phone", return_value=True), \
             mock.patch.object(PC.PS, "allowed", return_value=(True, "")), \
             mock.patch.object(CP, "check", return_value=fake_check):
            pl2 = PC.plan(day="2026-12-07", now=now_dt)
        self.assertEqual(pl2["rows"][0]["music"]["track"], "Fallback Shared Song")
        self.assertNotEqual(pl2["rows"][0]["music"].get("source"), "carousel_preset")

    def test_carousel_post_enqueue_carries_preset_caption_and_music(self):
        # Save steering override for job-new-1
        with BC._locked_json(BC.CAROUSEL_STORE, BC._carousel_store_default()) as d:
            d["by_job"]["job-new-1"] = {
                "preset_caption": "Advance steer caption!",
                "preset_music": "Exact Track 2",
                "preset_music_artist": "Artist B",
            }
        fake_ok = {
            "ok": True,
            "blockers": [],
            "profile_id": "ig_acc_1",
            "zernio_account_id": "a" * 24,
            "slides": ["slide_01.png", "slide_02.png"],
        }
        with mock.patch.object(CP, "check", return_value=fake_ok), mock.patch.object(CP, "phone_route", return_value=True):
            rec = CP.enqueue("job-new-1", "EC-1", "", caption="old fallback", request_id="req-new-001", grid=True, account="ig_acc_1")
        self.assertEqual(rec["caption"], "Advance steer caption!")
        self.assertEqual(rec["preset_caption"], "Advance steer caption!")
        self.assertEqual(rec["preset_music"], "Exact Track 2")

    def test_cockpit_hold_blocks_carousel_post_check(self):
        with BC._locked_json(BC.CAROUSEL_STORE, BC._carousel_store_default()) as d:
            d["by_job"]["job-ready-1"] = {"approval_override": "held"}
        ready = json.loads((self.state / "carousel_ready.json").read_text(encoding="utf-8"))
        with mock.patch("carousel_post._audit_blockers", return_value=[]), \
             mock.patch("carousel_post.coo_hold", return_value=None), \
             mock.patch("media_gate.registry", return_value={}), \
             mock.patch("media_gate.both_image", return_value={"both_file": str(self.artifacts / "job-ready-1" / "slide_01.png"), "both_sha": "abc"}), \
             mock.patch("media_gate.check_file", return_value=None):
            res = CP.check("job-ready-1", "EC-1", "", caption="hello", ready=ready, grid=True, account="ig_acc_1")
        self.assertFalse(res["ok"])
        self.assertTrue(any("held in Bird's-Eye Cockpit" in b for b in res["blockers"]), res["blockers"])


class TestHighlightsAndProfileBio(CockpitV2TestBase):
    def test_elle_uploads_highlight_cover_and_cannot_save_bio(self):
        with mock.patch("bridge_admin.pages_by_account", return_value={
            "ig_acc_1": [{"live": True, "addresses": ["scarlettroses.com/scarlett1"]}],
            "ig_acc_2": [{"live": True, "addresses": ["scarlettroses.com/scarlett-isz-rose"]}],
        }):
            # Elle uploads highlight cover
            r_hl, c_hl = BC.api_post(
                "/api/birdseye/v2/highlights/save",
                {
                    "model": "M1",
                    "title": "Miami",
                    "order": 0,
                    "data_url": _data_url(_make_png_bytes(500, 500), "png"),
                },
                "Elle",
            )
            self.assertEqual(c_hl, 200, r_hl)
            hl = r_hl["highlight"]
            self.assertTrue(hl["custom_cover"])
            self.assertTrue(hl["cover_url"].startswith("/api/birdseye/v2/media?kind=highlight&path=M1/"))

            # Verify uploaded highlight image is servable via media_file
            rel = hl["cover_url"].split("path=", 1)[1]
            f, mc, _ = BC.media_file({"kind": "highlight", "path": rel}, "Elle")
            self.assertEqual(mc, 200)
            self.assertTrue(f.is_file())

            # Elle blocked on bio/link save
            _, c_bio_e = BC.api_post("/api/birdseye/v2/profile-bio/save", {"model": "M1", "bio": "hack"}, "Elle")
            self.assertEqual(c_bio_e, 403)

            # Vincent blocked if bio contains stacked.com
            _, c_stk = BC.api_post("/api/birdseye/v2/profile-bio/save", {"model": "M1", "bio": "stacked.com/me"}, "Vincent")
            self.assertEqual(c_stk, 400)

            # Vincent saves bio, bio_cta, default_links cleanly
            r_bio, c_bio = BC.api_post(
                "/api/birdseye/v2/profile-bio/save",
                {
                    "model": "M1",
                    "bio": "20 • Miami 🌴\ncome say hi",
                    "bio_cta": "all my links 👇",
                    "default_links": {"ig_acc_2": "https://scarlettroses.com/scarlett-isz-rose"},
                },
                "Vincent",
            )
            self.assertEqual(c_bio, 200, r_bio)
            self.assertEqual(r_bio["bio"], "20 • Miami 🌴\ncome say hi")
            md = MD.load()
            self.assertEqual(md["models"]["M1"]["workshop"]["persona"]["bio_cta"], "all my links 👇")
            self.assertEqual(
                md["models"]["M1"]["links"]["default_by_account"]["ig_acc_2"],
                "https://scarlettroses.com/scarlett-isz-rose",
            )


class TestStageAVisual(CockpitV2TestBase):
    def test_stagea_visual_attaches_thumbs_and_metrics(self):
        fake_mff = mock.MagicMock()
        fake_mff.vertical_top_frames.return_value = [
            {"handle": "abbykbae", "code": "DaBck8mSsjj", "frame_rel": "abbykbae/frames/DaBck8mSsjj_0.jpg",
             "media_url": "/api/birdseye/v2/media?kind=comp&path=abbykbae/frames/DaBck8mSsjj_0.jpg", "views": 120000, "outlier_x": 3.8}
        ]
        fake_vt = mock.MagicMock()
        fake_vt.verticals.return_value = {
            "V-1": {"name": "Talking to camera · Tease", "volume_at_approval": {"creators": 20, "weeks": [10, 12], "test_gate": True}},
            "V-2": {"name": "Skit (POV)", "volume_at_approval": {"creators": 12, "weeks": [6, 8], "test_gate": True}},
        }
        with mock.patch.dict(sys.modules, {"market_front_frames": fake_mff, "verticals": fake_vt}), \
             mock.patch("cluster_intelligence.dataset", return_value={"clusters": []}), \
             mock.patch("next_test.rank_clusters", return_value=[{"cluster_id": "V-1", "label": "Talking to camera · Tease"}]), \
             mock.patch("sheet_picks.stage_a_candidates", return_value=[]):
            d, code = BC.api_get("/api/birdseye/v2/stagea-visual", {"model": "M1"}, "Vincent")
        self.assertEqual(code, 200, d)
        v1 = next(v for v in d["verticals"] if v["vertical_id"] == "V-1")
        self.assertEqual(v1["have"], 35)
        self.assertEqual(v1["need"], 14)
        self.assertTrue(v1["auto_picked"])
        self.assertEqual(len(v1["thumbs"]), 1)
        self.assertEqual(v1["median_views"], 120000)


class TestDashboardHTTPRoutes(CockpitV2TestBase):
    def test_live_handler_serves_v2_routes_with_auth_wall(self):
        from dashboard import app as DAPP

        who = {"person": "Vincent"}

        class _TestHandler(DAPP.Handler):
            def _authed(self):
                return True

            def _ops_person(self):
                return who["person"]

            def _elle_guard(self, path):
                return None

        srv = ThreadingHTTPServer(("127.0.0.1", 0), _TestHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            def req(method, path, body=None):
                data = json.dumps(body).encode("utf-8") if body is not None else None
                r = urllib.request.Request(
                    f"http://127.0.0.1:{port}{path}",
                    data=data,
                    method=method,
                    headers={"Content-Type": "application/json"} if data else {},
                )
                try:
                    with urllib.request.urlopen(r, timeout=5) as resp:
                        return resp.status, resp.read(), resp.headers.get("Content-Type", "")
                except urllib.error.HTTPError as e:
                    return e.code, e.read(), e.headers.get("Content-Type", "")

            # Vincent GET /studio/state -> 200 (not mangled by model_scope!)
            st, raw, _ = req("GET", "/api/birdseye/v2/studio/state?model=M1&slot=hair")
            self.assertEqual(st, 200)
            j = json.loads(raw)
            self.assertTrue(j["ok"])
            self.assertNotIn("model_view", j)

            # Switch to Elle -> 403 on CEO routes, 200 on Carousel Studio + slide media
            who["person"] = "Elle"
            st_e, _, _ = req("GET", "/api/birdseye/v2/market-frames?model=M1")
            self.assertEqual(st_e, 403)
            st_pb, _, _ = req("POST", "/api/birdseye/v2/profile-bio/save", {"model": "M1", "bio": "nope"})
            self.assertEqual(st_pb, 403)

            st_car, raw_car, _ = req("GET", "/api/birdseye/v2/carousels?model=M1")
            self.assertEqual(st_car, 200)
            self.assertEqual(json.loads(raw_car)["role"], "coo")

            st_sl, raw_sl, ct = req("GET", "/api/birdseye/v2/media?kind=slide&slot=slot-1&n=1&model=M1")
            self.assertEqual(st_sl, 200)
            self.assertIn("image/", ct)
            self.assertTrue(len(raw_sl) > 100)
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
