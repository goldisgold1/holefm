from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.research import inspection, service


class PrivacyAndInspectionTests(unittest.TestCase):
    def test_frame_interval_controls_sampling(self) -> None:
        self.assertEqual(inspection._frame_times(0, 5, dense=False, frame_interval=2), [0, 2, 4])
        self.assertEqual(len(inspection._frame_times(0, 8, dense=False, frame_interval=None)), 8)
        self.assertEqual(len(inspection._frame_times(0, 8, dense=True, frame_interval=None)), 16)

    @patch("core.research.service.store.append_comment_sample")
    @patch("core.research.service.acquisition.capture_comment_samples")
    def test_comment_output_never_contains_raw_commenter_identity(self, capture, append) -> None:
        capture.return_value = (
            {
                "creator_id": "ig-handle:creator_one",
                "comment_samples": [{
                    "content_id": "ig:ABC123",
                    "comment_text": "Beautiful",
                    "commenter_handle": "raw_username",
                    "commenter_profile_url": "https://www.instagram.com/raw_username/",
                }],
            },
            [],
            [],
        )
        result = service.comment_sample_get(
            "ig-handle:creator_one", ["ig:ABC123"], target_sample_size=1
        )
        row = result["data"]["comment_samples"][0]
        self.assertNotIn("commenter_handle", row)
        self.assertNotIn("commenter_profile_url", row)
        self.assertTrue(row["anonymous_commenter_id"].startswith("anon:"))
        persisted = append.call_args.kwargs["data"]["comment_samples"][0]
        self.assertNotIn("raw_username", str(persisted))


if __name__ == "__main__":
    unittest.main()
