from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core import pipeline
from core import router


class LegacyRouteGuardTests(unittest.TestCase):
    def test_old_router_uses_the_per_job_talking_head_recommendation(self):
        result = router.route({"format": "talking_head", "has_driving_video": True})
        self.assertEqual("motion_control", result["lane"])
        self.assertEqual([], result["route_audit"])

    def test_old_router_no_longer_sends_dance_to_kling(self):
        result = router.route({"format": "dancing", "has_driving_video": True})
        self.assertEqual("scail2", result["lane"])
        self.assertEqual([], result["route_audit"])

    def test_pipeline_dry_run_accepts_the_per_job_route_recommendation(self):
        with tempfile.TemporaryDirectory() as tmp:
            previous_root = pipeline.ROOT
            pipeline.ROOT = Path(tmp)
            try:
                result = pipeline.recreate({
                    "id": "audit-talking-head",
                    "ref_url": "https://example.invalid/source.mp4",
                    "spec": {"format": "talking_head"},
                }, dry_run=True)
            finally:
                pipeline.ROOT = previous_root
        self.assertNotEqual("needs_route_audit", result["status"])
        self.assertEqual("motion_control", result["lane"])

    def test_pipeline_exposes_missing_scail_executor_without_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            previous_root = pipeline.ROOT
            pipeline.ROOT = Path(tmp)
            try:
                result = pipeline.recreate({
                    "id": "dance-route",
                    "ref_url": "https://example.invalid/source.mp4",
                    "spec": {"format": "dancing"},
                }, dry_run=True)
            finally:
                pipeline.ROOT = previous_root
        self.assertEqual("needs_executor", result["status"])
        self.assertEqual("scail2", result["lane"])


if __name__ == "__main__":
    unittest.main()
