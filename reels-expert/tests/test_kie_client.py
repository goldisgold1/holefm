from __future__ import annotations

import unittest
from unittest.mock import patch

from clients.kie_client import (KieClient, SEEDANCE_MODEL, WAN3_MODEL,
                                GPT_IMAGE_EDIT_MODEL, GPT_IMAGE_TEXT_MODEL)


class KieClientValidationTests(unittest.TestCase):
    def test_seedance_storyboard_references_validate(self):
        payload = KieClient.validate_input({
            "prompt": "Image 1 is the storyboard. Images 2 and 3 define the model.",
            "reference_image_urls": [
                "https://example.com/storyboard.png",
                "https://example.com/front.png",
                "https://example.com/side.png",
            ],
            "resolution": "720p", "aspect_ratio": "9:16", "duration": 8,
            "generate_audio": True, "web_search": False, "nsfw_checker": False,
        }, model=SEEDANCE_MODEL)
        self.assertEqual("720p", payload["resolution"])
        self.assertEqual(3, len(payload["reference_image_urls"]))
        self.assertFalse(payload["nsfw_checker"])

    def test_wan_storyboard_references_validate_and_normalize_resolution(self):
        payload = KieClient.validate_input({
            "prompt": "Image 1 is the storyboard. Images 2 and 3 define the model.",
            "reference_image_urls": [
                "https://example.com/storyboard.png",
                "https://example.com/front.png",
                "https://example.com/side.png",
            ],
            "resolution": "720p", "aspect_ratio": "9:16", "duration": 8,
            "audio": True, "nsfw_checker": False,
        }, model=WAN3_MODEL)
        self.assertEqual("720P", payload["resolution"])
        self.assertEqual([], payload["reference_video_urls"])
        self.assertTrue(payload["audio"])

    def test_local_paths_cannot_reach_paid_provider(self):
        with self.assertRaisesRegex(ValueError, "provider-readable"):
            KieClient.validate_input({
                "prompt": "test", "reference_image_urls": ["local.png"],
            }, model=WAN3_MODEL)

    def test_gpt_image_edit_uses_documented_kie_schema(self):
        payload = KieClient.validate_input({
            "prompt": "Change only the outfit.",
            "input_urls": ["https://example.com/subject.png", "https://example.com/outfit.png"],
            "aspect_ratio": "9:16", "resolution": "2k", "background": "opaque",
            "quality": "medium", "output_format": "png",
        }, model=GPT_IMAGE_EDIT_MODEL)
        self.assertEqual("2K", payload["resolution"])
        self.assertEqual(2, len(payload["input_urls"]))
        self.assertNotIn("quality", payload)
        self.assertNotIn("output_format", payload)
        self.assertNotIn("nsfw_checker", payload)

    def test_gpt_image_text_rejects_reference_images(self):
        with self.assertRaisesRegex(ValueError, "does not accept input_urls"):
            KieClient.validate_input({
                "prompt": "portrait", "input_urls": ["https://example.com/a.png"]
            }, model=GPT_IMAGE_TEXT_MODEL)

    def test_create_task_uses_explicit_model_without_leaking_key(self):
        client = KieClient(api_key="secret", base_url="https://api.kie.ai/api/v1")
        with patch.object(client, "_request", return_value={
            "code": 200, "data": {"taskId": "task_wan_test"},
        }) as request:
            result = client.create_task({
                "prompt": "test", "reference_image_urls": ["https://example.com/a.png"],
                "resolution": "720P", "duration": 5,
            }, model=WAN3_MODEL)
        self.assertEqual("task_wan_test", result["task_id"])
        self.assertEqual(WAN3_MODEL, result["model"])
        sent = request.call_args.kwargs["json"]
        self.assertEqual(WAN3_MODEL, sent["model"])
        self.assertNotIn("secret", repr(sent))

    def test_create_gpt_image_task_does_not_expect_nsfw_field(self):
        client = KieClient(api_key="secret", base_url="https://api.kie.ai/api/v1")
        with patch.object(client, "_request", return_value={
            "code": 200, "data": {"taskId": "task_img_test"},
        }) as request:
            result = client.create_task({
                "prompt": "test", "input_urls": ["https://example.com/a.png"],
                "resolution": "2K", "aspect_ratio": "9:16", "background": "opaque",
            }, model=GPT_IMAGE_EDIT_MODEL)
        self.assertEqual("task_img_test", result["task_id"])
        self.assertNotIn("nsfw_checker", result)
        self.assertNotIn("nsfw_checker", request.call_args.kwargs["json"]["input"])


if __name__ == "__main__":
    unittest.main()
