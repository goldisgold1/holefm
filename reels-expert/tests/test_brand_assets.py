from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core import brand_assets as BA


def core(version="identity-v1") -> dict:
    return {
        "id": "BC-TEST", "character_id": "ama", "identity_version": version,
        "status": "approved",
        "assets": [
            {"id": "face-front", "role": "identity", "path": "assets/face.png", "status": "approved"},
            {"id": "body-main", "role": "body", "path": "assets/body.png", "status": "approved"},
            {"id": "dress-red", "role": "wardrobe", "path": "assets/dress.png", "status": "approved"},
            {"id": "friend-one", "role": "supporting_character", "path": "assets/friend.png",
             "status": "experiment"},
        ],
        "defaults": {"identity": "face-front", "body": "body-main", "wardrobe": "dress-red"},
    }


class BrandAssetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.registry_path = Path(self.tmp.name) / "brand_cores.json"
        self.patch = patch.object(BA, "REGISTRY_PATH", self.registry_path)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def test_role_resolver_uses_core_default_and_job_override(self):
        BA.save_core(core())
        route = {"required_inputs": ["identity_reference"]}
        result = BA.resolve_assets({
            "brand_core_id": "BC-TEST", "character_profile": "ama",
            "outfit_instruction": "red dress",
            "reference_assets": [
                {"id": "job-dress", "role": "wardrobe", "url": "https://example.com/job.png"},
            ],
        }, route)
        self.assertEqual("ready", result["status"])
        self.assertEqual("face-front", result["resolved"]["identity"][0]["id"])
        self.assertEqual("job-dress", result["resolved"]["wardrobe"][0]["id"])
        self.assertEqual("job", result["resolved"]["wardrobe"][0]["source"])

    def test_missing_supporting_character_is_visible(self):
        payload = core()
        payload["assets"] = [item for item in payload["assets"] if item["role"] != "supporting_character"]
        BA.save_core(payload)
        result = BA.resolve_assets({"brand_core_id": "BC-TEST", "characters": 2},
                                   {"required_inputs": ["identity_reference"]})
        self.assertEqual("missing_assets", result["status"])
        self.assertIn("supporting_character", result["missing_roles"])

    def test_experimental_asset_requires_review(self):
        BA.save_core(core())
        result = BA.resolve_assets({
            "brand_core_id": "BC-TEST", "characters": 2,
            "asset_selections": {"supporting_character": "friend-one"},
        }, {"required_inputs": ["identity_reference"]})
        self.assertEqual("review_required", result["status"])
        self.assertTrue(any("experimental" in warning for warning in result["warnings"]))

    def test_identity_version_change_needs_owner_approval(self):
        BA.save_core(core())
        with self.assertRaises(PermissionError):
            BA.save_core(core("identity-v2"))
        updated = BA.save_core(core("identity-v2"), owner_approved=True)
        self.assertEqual("identity-v2", updated["identity_version"])

    def test_registry_persists_without_secrets(self):
        BA.save_core(core())
        stored = json.loads(self.registry_path.read_text(encoding="utf-8"))
        self.assertEqual("BC-TEST", stored["cores"][0]["id"])

    def test_folder_library_indexes_scene_expression_and_wardrobe_roles(self):
        root = Path(self.tmp.name) / "library"
        for folder, filename in (("Scenes", "library-wide.jpg"),
                                 ("Expressions", "curious.png"),
                                 ("Wardrobe", "casual.webp")):
            path = root / folder / filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"fixture")
        (root / "Notes").mkdir(parents=True)
        result = BA.index_library(root, core_id="BC-LIB", character_id="ama",
                                  identity_version="identity-v1", merge_existing=False)
        roles = {asset["role"] for asset in result["core"]["assets"]}
        self.assertEqual({"setting", "expression", "wardrobe"}, roles)
        self.assertIn("Notes", result["ignored_top_level_folders"])
        self.assertTrue(all(asset["status"] == "experiment" for asset in result["core"]["assets"]))
        self.assertEqual(1, len(result["core"]["recurring_world"]["setting_asset_ids"]))

    def test_folder_metadata_can_approve_and_tag_an_asset(self):
        root = Path(self.tmp.name) / "library"
        image = root / "Scenes" / "Cafe" / "front.jpg"
        image.parent.mkdir(parents=True, exist_ok=True)
        image.write_bytes(b"fixture")
        (root / "asset-metadata.json").write_text(json.dumps({
            "assets": {"Scenes/Cafe/front.jpg": {"status": "approved", "tags": ["daylight", "cafe"]}}
        }), encoding="utf-8")
        result = BA.index_library(root, core_id="BC-LIB", character_id="ama",
                                  identity_version="identity-v1", merge_existing=False)
        asset = result["core"]["assets"][0]
        self.assertEqual("approved", asset["status"])
        self.assertEqual(["cafe", "daylight"], asset["tags"])

    def test_semantic_tag_requirement_selects_matching_approved_scene(self):
        payload = core()
        payload["assets"] += [
            {"id": "scene-bedroom", "role": "setting", "path": "assets/bedroom.png",
             "status": "approved", "tags": ["bedroom", "night"]},
            {"id": "scene-library", "role": "setting", "path": "assets/library.png",
             "status": "approved", "tags": ["library", "daylight", "studying"]},
        ]
        BA.save_core(payload)
        result = BA.resolve_assets({
            "brand_core_id": "BC-TEST",
            "asset_requirements": {"setting": {"tags": ["library", "studying"]}},
        }, {"required_inputs": []})
        self.assertEqual("ready", result["status"])
        self.assertEqual("scene-library", result["resolved"]["setting"][0]["id"])
        self.assertEqual("brand_core_tag_match", result["resolved"]["setting"][0]["source"])

    def test_unavailable_scene_returns_generation_brief_not_unrelated_default(self):
        BA.save_core(core())
        result = BA.resolve_assets({
            "brand_core_id": "BC-TEST",
            "asset_requirements": {"setting": {"tags": ["library"],
                                                   "description": "daylight study scene"}},
        }, {"required_inputs": []})
        self.assertEqual("missing_assets", result["status"])
        self.assertEqual("MISSING_ASSET", result["result_code"])
        self.assertEqual("setting", result["generation_briefs"][0]["role"])
        self.assertEqual(["library"], result["generation_briefs"][0]["required_tags"])


if __name__ == "__main__":
    unittest.main()
