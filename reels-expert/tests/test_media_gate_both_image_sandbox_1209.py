import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "core"))

import media_gate as MG  # noqa: E402


class TestMediaGateBothImageSandbox(unittest.TestCase):
    def test_both_image_remaps_reels_expert_prefix_under_sandbox_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp) / "opt_hole_mcp_marketing_native"
            (troot / "state").mkdir(parents=True)
            (troot / "outputs" / "media_both").mkdir(parents=True)

            both_rel = "outputs/media_both/im-deadbeef_001.jpg"
            both_path = troot / both_rel
            both_bytes = b"fake-jpeg-both-content"
            both_path.write_bytes(both_bytes)
            both_sha = hashlib.sha256(both_bytes).hexdigest()
            src_sha = "a" * 64

            (troot / "state" / "media_gate.json").write_text(json.dumps({"on": True}), encoding="utf-8")
            (troot / "state" / "media_tool_outputs.json").write_text(
                json.dumps({"files": {both_sha: {"name": "both/im-deadbeef_001.jpg"}}}),
                encoding="utf-8",
            )
            (troot / "state" / "media_both_images.json").write_text(
                json.dumps({
                    "images": {
                        src_sha: {
                            "id": "im-deadbeef",
                            "status": "ready",
                            "both_file": "/home/admin/reels-expert/" + both_rel,
                            "both_sha": both_sha,
                            "both_name": "both/im-deadbeef_001.jpg",
                        }
                    }
                }),
                encoding="utf-8",
            )

            with mock.patch.object(MG, "ROOT", troot), \
                 mock.patch.object(MG, "SW", troot / "state" / "media_gate.json"), \
                 mock.patch.object(MG, "REG", troot / "state" / "media_tool_outputs.json"), \
                 mock.patch.object(MG, "BOTH_MAP", troot / "state" / "media_both_images.json"), \
                 mock.patch.object(MG, "CACHE", troot / "state" / "media_gate_cache.json"):
                res = MG.both_image(src_sha)
                self.assertIsNotNone(res, "both_image must resolve /home/admin/reels-expert/... via ROOT inside ProtectHome=tmpfs")
                self.assertEqual(res["both_file"], str(both_path))
                self.assertIsNone(MG.check_file(Path(res["both_file"])))
                self.assertEqual(MG.both_state(src_sha)["state"], "ready")

    def test_both_image_fails_closed_when_missing_in_both_locations(self):
        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp) / "opt_hole_mcp_marketing_native"
            (troot / "state").mkdir(parents=True)
            both_sha = "b" * 64
            src_sha = "c" * 64
            (troot / "state" / "media_tool_outputs.json").write_text(
                json.dumps({"files": {both_sha: {"name": "both/im-missing_001.jpg"}}}),
                encoding="utf-8",
            )
            (troot / "state" / "media_both_images.json").write_text(
                json.dumps({
                    "images": {
                        src_sha: {
                            "id": "im-missing",
                            "status": "ready",
                            "both_file": "/home/admin/reels-expert/outputs/media_both/im-missing_001.jpg",
                            "both_sha": both_sha,
                        }
                    }
                }),
                encoding="utf-8",
            )
            with mock.patch.object(MG, "ROOT", troot), \
                 mock.patch.object(MG, "REG", troot / "state" / "media_tool_outputs.json"), \
                 mock.patch.object(MG, "BOTH_MAP", troot / "state" / "media_both_images.json"):
                self.assertIsNone(MG.both_image(src_sha))


if __name__ == "__main__":
    unittest.main()


class TestCarouselPostCheckUnreadableBridge(unittest.TestCase):
    def test_check_uses_snapshot_slide_sha_when_bridge_path_unreadable(self):
        import carousel_post as CP
        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp) / "reels"
            (troot / "state").mkdir(parents=True)
            (troot / "outputs" / "media_both").mkdir(parents=True)

            both_rel = "outputs/media_both/im-unreadable_001.jpg"
            both_path = troot / both_rel
            both_bytes = b"both-jpg"
            both_path.write_bytes(both_bytes)
            both_sha = hashlib.sha256(both_bytes).hexdigest()
            s1_sha = "1" * 64
            s2_sha = "2" * 64

            (troot / "state" / "media_gate.json").write_text(json.dumps({"on": True}), encoding="utf-8")
            (troot / "state" / "media_tool_outputs.json").write_text(
                json.dumps({"files": {both_sha: {"name": "both/im-unreadable_001.jpg"}}}),
                encoding="utf-8",
            )
            (troot / "state" / "media_both_images.json").write_text(
                json.dumps({
                    "images": {
                        s1_sha: {"id": "im-1", "status": "ready", "both_file": str(both_path), "both_sha": both_sha},
                        s2_sha: {"id": "im-2", "status": "ready", "both_file": str(both_path), "both_sha": both_sha},
                    }
                }),
                encoding="utf-8",
            )
            (troot / "state" / "carousel_posts.json").write_text(
                json.dumps({"config": {"enabled": True}, "posts": []}),
                encoding="utf-8",
            )

            ready = {
                "at": "2099-01-01T00:00:00+00:00",
                "jobs": {
                    "job-test-1": {
                        "state": "completed",
                        "account": "ig_1",
                        "test_id": "camp_0025",
                        "qa": {"EC-1": "approved"},
                        "slides": [
                            {"n": 1, "name": "slide_01.jpg", "path": "/nonexistent/0750/dot-bridge/slide_01.jpg", "sha": s1_sha, "size": 100},
                            {"n": 2, "name": "slide_02.jpg", "path": "/nonexistent/0750/dot-bridge/slide_02.jpg", "sha": s2_sha, "size": 100},
                        ],
                    }
                },
            }

            class FakeState:
                def get_campaigns(self):
                    return [{"id": "camp_0025", "evidence_domain": "carousel", "profile_id": "ig_1"}]

            class FakeRP:
                STATE = troot / "state" / "reel_posts.json"
                def _accounts(self):
                    return {"ig_1": {"ig_handle": "scarlett.isz.rose", "zernio_account_id": "a" * 24}}
                def _read(self):
                    return {"posts": []}

            with mock.patch.object(MG, "ROOT", troot), \
                 mock.patch.object(MG, "SW", troot / "state" / "media_gate.json"), \
                 mock.patch.object(MG, "REG", troot / "state" / "media_tool_outputs.json"), \
                 mock.patch.object(MG, "BOTH_MAP", troot / "state" / "media_both_images.json"), \
                 mock.patch.object(MG, "CACHE", troot / "state" / "media_gate_cache.json"), \
                 mock.patch.object(CP, "ROOT", troot), \
                 mock.patch.object(CP, "STATE", troot / "state" / "carousel_posts.json"), \
                 mock.patch.object(CP, "_state", return_value=FakeState()), \
                 mock.patch.object(CP, "_rp", return_value=FakeRP()), \
                 mock.patch.object(CP, "_audit_blockers", return_value=[]), \
                 mock.patch.object(CP, "coo_hold", return_value=None), \
                 mock.patch.object(CP, "post_accounts_blocker", return_value=None):
                res = CP.check("job-test-1", "EC-1", "camp_0025", ready=ready)
                self.assertEqual(res["both_files"], [str(both_path), str(both_path)], f"Expected both_files populated, got blockers={res.get("blockers")}")
                self.assertTrue(res["ok"], f"Expected ok=True, got {res}")
