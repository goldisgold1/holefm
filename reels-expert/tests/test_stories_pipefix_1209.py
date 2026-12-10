"""Regression tests for Dec 9 Stories pipeline fixes (cta_box_auto wiring, IG safe clamp,
legacy quarantine, 2-day CTA cadence alignment, home_base_miami 50/50 + 6 M1 looks + Stage 3B
seedream_v5_pro, and WaveSpeed NSFW fallback removal)."""
from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "core", ROOT / "scripts", ROOT / "tools", ROOT, "/opt/hole-mcp/current"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import cta_box_auto as CBA  # noqa: E402
import story_image_feed as SF  # noqa: E402
import story_images as SI  # noqa: E402


def _assert_ig_safe(tc: unittest.TestCase, box: dict) -> None:
    tc.assertIsInstance(box, dict)
    x, y, w, h = float(box["x"]), float(box["y"]), float(box["w"]), float(box["h"])
    tc.assertGreaterEqual(x, 0.18, box)
    tc.assertLessEqual(x, 0.82, box)
    tc.assertLessEqual(x + w, 0.8201, box)
    tc.assertGreaterEqual(y, 0.16, box)
    tc.assertLessEqual(y + h, 0.8601, box)


class TestCtaBoxAutoAndImportWiring(unittest.TestCase):
    def test_clamp_relocates_top_bar_and_enforces_bounds(self):
        for bad in (
            {"x": 0.03, "y": 0.02, "w": 0.4, "h": 0.07},
            {"x": 0.68, "y": 0.05, "w": 0.28, "h": 0.10},
            {"x": 0.10, "y": 0.04, "w": 0.80, "h": 0.12},
            {"x": 0.55, "y": 0.06, "w": 0.40, "h": 0.08},
            {"x": 0.14, "y": 0.75, "w": 0.44, "h": 0.08},
            {"x": 0.42, "y": 0.75, "w": 0.44, "h": 0.08},
        ):
            _assert_ig_safe(self, CBA.clamp_cta_box(bad))

    def test_import_jobs_computes_face_safe_cta_box(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            job_id = "job-20261209-img-miami-test01"
            jdir = tmp / "artifacts" / job_id
            jdir.mkdir(parents=True)
            img = np.full((1920, 1080, 3), 210, dtype=np.uint8)
            cv2.imwrite(str(jdir / "image_01.jpg"), img)
            (jdir / "manifest.json").write_text(json.dumps({
                "job_id": job_id,
                "images": [{
                    "file": "image_01.jpg",
                    "purpose": "cta",
                    "cta_box": {"x": 0.03, "y": 0.02, "w": 0.40, "h": 0.07},  # broken top-bar box
                    "qa": "pass",
                    "provider": "higgsfield",
                }],
            }), encoding="utf-8")
            payload = json.dumps({
                "plan": {"image_job": {"kind": "home_base_miami", "model": "nano-banana-2.1",
                                       "sources": [{"inspo_id": "a:1", "purpose": "cta",
                                                    "cta_box": {"x": 0.03, "y": 0.02, "w": 0.40, "h": 0.07}}]}}
            })
            captured = {}

            class _FakeRPL:
                @staticmethod
                def stories_add(paths, by="", meta=None, tone=True):
                    captured["paths"] = paths
                    captured["meta"] = meta
                    return {"added": len(paths), "masters": len(paths)}

                @staticmethod
                def event(*a, **kw):
                    pass

            store_path = tmp / "story_images.json"
            lock_path = tmp / ".story_images.lock"
            store_path.write_text(json.dumps({
                "schema_version": SI.SCHEMA, "runway": {}, "handle_requests": [],
                "imports": {}, "scenery": {},
                "imports_quarantined_20261209": {"job-20261110-img-legacy": {"archived": True}},
            }), encoding="utf-8")

            with mock.patch.object(SI, "ARTIFACTS", tmp / "artifacts"), \
                 mock.patch.object(SI, "STORE", store_path), \
                 mock.patch.object(SI, "LOCK", lock_path), \
                 mock.patch.object(SI, "_rpl", return_value=_FakeRPL), \
                 mock.patch.object(SI, "_job_rows", return_value=[
                     ("job-20261110-img-legacy", "completed", payload),
                     (job_id, "completed", payload),
                 ]):
                res = SI.import_jobs(dry=False)

            # Quarantined legacy job was skipped; new job imported with IG-safe cta_box
            self.assertEqual([r["job_id"] for r in res], [job_id])
            self.assertEqual(len(captured["meta"]), 1)
            box = captured["meta"][0]["cta_box"]
            _assert_ig_safe(self, box)
            self.assertEqual(box.get("method"), "cta_box_auto")


class TestCadenceQuarantineAndNoWaveSpeed(unittest.TestCase):
    def test_type_rows_cta_every_2_days(self):
        free = [{"purpose": "cta_selfie"} for _ in range(3)] + [{"purpose": "selfie"} for _ in range(4)]
        t2 = SI.type_rows(free, [], target_days=14, cta_every_n_days=2)
        self.assertEqual(t2["cta_selfie"], {"finished": 3, "scheduled": 0, "days_left": 6.0, "short_by": 4})
        self.assertEqual(t2["selfie"]["short_by"], 10)

    def test_higgsfield_records_no_wavespeed_fallback_on_nsfw_and_supports_home_base_miami(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            db_path = tmp / "queue.sqlite"
            db = sqlite3.connect(str(db_path))
            db.execute("CREATE TABLE jobs (job_id TEXT, state TEXT, payload TEXT)")
            id_img = tmp / "id.jpg"
            fc_img = tmp / "fc.jpg"
            lk_img = tmp / "lk.jpg"
            for p in (id_img, fc_img, lk_img):
                p.write_bytes(b"\xff\xd8\xff\xd9")
            batch = SF.build_home_base_miami_batch(count=2, cta_count=1)
            payload = {
                "executor": "grok",
                "plan": {"image_job": {
                    "kind": "home_base_miami",
                    "model": "nano-banana-2.1",
                    "sources": batch["sources"],
                    "stage_3b": batch["stage_3b"],
                }},
            }
            db.execute("INSERT INTO jobs VALUES (?, ?, ?)", ("job-20261209-img-miami-01", "claimed", json.dumps(payload)))
            db.commit()
            db.close()

            look_store = tmp / "look_library.json"
            look_store.write_text(json.dumps({
                "entries": {
                    batch["sources"][0]["outfit_look_id"]: {"id": batch["sources"][0]["outfit_look_id"], "family": "outfit", "status": "active", "image": {"path": str(lk_img)}},
                    batch["sources"][1]["outfit_look_id"]: {"id": batch["sources"][1]["outfit_look_id"], "family": "outfit", "status": "active", "image": {"path": str(lk_img)}},
                }
            }), encoding="utf-8")

            fake_led = [{
                "step": "story_image",
                "key": "job-20261209-img-miami-01|IMG-01|story",
                "kind": "failed",
                "failure_kind": "nsfw",
                "reason": "content policy",
                "at": "2026-12-09T00:00:00Z",
            }]
            class _NoModel(Exception):
                pass
            fake_hf = mock.MagicMock()
            fake_hf.NoModel = _NoModel
            fake_hf._ledger.return_value = fake_led
            fake_hf.media_link.side_effect = lambda p, ttl: {"url": f"https://signed/{Path(p).name}"}
            fake_hf.model_of.return_value = "M1"

            class _FakeModels:
                NoModel = _NoModel
                @staticmethod
                def load():
                    return {"models": {"M1": {}}}
                @staticmethod
                def may_make(*a, **kw):
                    return (True, "")
                @staticmethod
                def working_for(_mid):
                    from contextlib import nullcontext
                    return nullcontext()
                @staticmethod
                def renamed(s):
                    return s
                @staticmethod
                def ref_path(_kind, default):
                    return default

            with mock.patch.object(SI, "QUEUE_DB", str(db_path)), \
                 mock.patch.object(SI, "REFS", tmp), \
                 mock.patch.object(SI, "LOOK_STORE", look_store), \
                 mock.patch.dict(sys.modules, {"higgsfield_step": fake_hf, "models": _FakeModels}):
                # Write expected ref names inside tmp
                (tmp / "identity.jpg").write_bytes(b"\xff\xd8\xff\xd9")
                (tmp / "face_close.jpg").write_bytes(b"\xff\xd8\xff\xd9")
                recs = SI.higgsfield_records({})

            r1 = recs["job-20261209-img-miami-01|IMG-01|story"]
            self.assertEqual(r1["status"], "higgsfield_failed")
            self.assertNotEqual(r1["status"], "wavespeed_fallback")
            self.assertEqual(r1["provider_order"], ["higgsfield"])
            self.assertTrue(r1["wavespeed_fallback_disabled"])
            self.assertNotIn("wavespeed_model", r1)

            r2 = recs["job-20261209-img-miami-01|IMG-02|story"]
            self.assertEqual(r2["status"], "awaiting_higgsfield_generation")
            self.assertEqual(r2["kind"], "home_base_miami")
            self.assertEqual(r2["stage_3b"]["model"], "seedream_v5_pro")
            self.assertTrue(r2["stage_3b"]["is_inpaint"])
            _assert_ig_safe(self, r2["cta_box"])
            self.assertIn("outfit", [x["role"] for x in r2["refs"]])


class TestHomeBaseMiamiFeed(unittest.TestCase):
    def test_batch_50_50_split_6_looks_and_worker_prompt_safe(self):
        batch = SF.build_home_base_miami_batch(count=6, cta_count=2)
        self.assertEqual(batch["kind"], "home_base_miami")
        self.assertEqual(batch["scene_split"], {"home_base_bedroom": 3, "miami_candid": 3})
        self.assertEqual(len(set(s["outfit_look_id"] for s in batch["sources"])), 6)
        self.assertEqual(batch["stage_3b"]["model"], "seedream_v5_pro")
        self.assertFalse(batch["wavespeed_fallback"])
        import worker_prompt as WP
        for s in batch["sources"]:
            p = s["stage_3a_prompt"]
            self.assertIn(WP.NO_TEXT_IMAGE, p)
            self.assertIsNone(WP.lock_check(p), f"lock_check failed: {WP.lock_check(p)}")
            self.assertNotIn("Los Angeles", p)
            if s["purpose"] == "cta":
                _assert_ig_safe(self, s["cta_box"])


if __name__ == "__main__":
    unittest.main()
