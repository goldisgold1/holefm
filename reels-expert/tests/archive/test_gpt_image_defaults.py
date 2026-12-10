from __future__ import annotations

import unittest

from core import config_loader as C
from core import cost
from core import gen_cli


class GPTImageDefaultsTests(unittest.TestCase):
    def test_sunburst_is_the_configured_default(self):
        self.assertEqual("gpt-image-2-5-sunburst-image-to-image", C.model("gpt_image_edit"))
        self.assertEqual("gpt-image-2-5-sunburst-text-to-image",
                         C.model("gpt_image_text_to_image"))

    def test_sunburst_payload_uses_explicit_defaults_and_allows_job_override(self):
        model = C.model("gpt_image_edit")
        payload = gen_cli.image_edit_payload(model, "change only the outfit", ["one", "two"])
        self.assertEqual(["one", "two"], payload["input_urls"])
        self.assertEqual("2K", payload["resolution"])
        self.assertEqual("opaque", payload["background"])
        self.assertEqual("9:16", payload["aspect_ratio"])
        carousel = gen_cli.image_edit_payload(
            model, "build one carousel slide", ["one"], purpose="carousel")
        self.assertEqual("3:4", carousel["aspect_ratio"])
        storyboard = gen_cli.image_edit_payload(
            model, "build the storyboard sheet", ["one"], purpose="storyboard")
        self.assertEqual("16:9", storyboard["aspect_ratio"])
        overridden = gen_cli.image_edit_payload(
            model, "change only the outfit", ["one"], quality="high", output_format="jpeg",
            resolution="4K", background="transparent", aspect_ratio="1:1")
        self.assertNotIn("quality", overridden)
        self.assertNotIn("output_format", overridden)
        self.assertEqual("4K", overridden["resolution"])
        self.assertEqual("transparent", overridden["background"])
        self.assertEqual("1:1", overridden["aspect_ratio"])

    def test_sunburst_cost_accounts_for_extra_reference_images(self):
        model = C.model("gpt_image_edit")
        self.assertEqual(0.05, cost.estimate_model(model, input_images=1))
        self.assertEqual(0.05, cost.estimate_model(model, input_images=2))

    def test_kie_dry_run_has_exact_provider_payload(self):
        result = gen_cli.kie_image_run(
            C.model("gpt_image_edit"),
            gen_cli.image_edit_payload(C.model("gpt_image_edit"), "change outfit",
                                       ["https://example.com/a.png"]),
            dry_run=True,
        )
        self.assertTrue(result["dry_run"])
        self.assertEqual("kie", result["provider"])
        self.assertEqual("gpt-image-2-5-sunburst-image-to-image", result["payload"]["model"])
        self.assertNotIn("nsfw_checker", result["payload"]["input"])


if __name__ == "__main__":
    unittest.main()
