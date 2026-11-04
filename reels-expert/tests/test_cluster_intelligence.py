import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))

import cluster_intelligence as CI  # noqa: E402


class ClusterIntelligenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.report = self.root / "clusters" / "report.json"
        self.state_dir = self.root / "state" / "cluster_intelligence"
        self.media = self.root / "competitors"
        self.report.parent.mkdir(parents=True)
        self.report.write_text(json.dumps({
            "coverage": {"creators_reviewed": 1},
            "clusters": [{
                "id": "C1", "label": "Help × Surprise", "fit_grade": "Native fit",
                "evidence_level": "PROMISING", "original_pattern": "A practical exchange turns personal.",
                "dna": {"hook": "A request"}, "source_reels": [],
            }],
            "reels": [{
                "content_id": "ig:abc123", "url": "https://www.instagram.com/reel/abc123/",
                "creator": "@one", "normalized_cluster_id": "C1", "contact_sheet_rel": "one/reels/abc.jpg",
            }],
        }), encoding="utf-8")
        video_dir = self.media / "one" / "videos"
        frame_dir = self.media / "one" / "frames"
        video_dir.mkdir(parents=True)
        frame_dir.mkdir(parents=True)
        (video_dir / "abc123.mp4").write_bytes(b"0" * 100)
        (frame_dir / "abc123_thumbnail.jpg").write_bytes(b"1" * 100)
        self.patches = [
            patch.object(CI, "REPORT_PATH", self.report),
            patch.object(CI, "STATE_DIR", self.state_dir),
            patch.object(CI, "OVERRIDES_PATH", self.state_dir / "overrides.json"),
            patch.object(CI, "EVENTS_PATH", self.state_dir / "events.jsonl"),
            patch.object(CI, "MEDIA_ROOT", self.media),
        ]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def test_dataset_discovers_playable_media(self):
        data = CI.dataset()
        self.assertEqual(data["coverage"]["playable_reels"], 1)
        self.assertEqual(data["reels"][0]["video"], "/videos/one/abc123.mp4")
        self.assertEqual(data["clusters"][0]["source_reels"][0]["content_id"], "ig:abc123")

    def test_edits_and_custom_clusters_are_overlays(self):
        CI.update_cluster("C1", {"label": "Edited × Still Separate"})
        CI.update_reel("ig:abc123", {"hook": "Edited hook"})
        created = CI.create_cluster({"label": "Routine × Personal Reveal"})
        self.assertEqual(created["cluster"]["id"], "C2")
        data = CI.dataset()
        self.assertEqual(data["clusters"][0]["label"], "Edited × Still Separate")
        self.assertEqual(data["reels"][0]["hook"], "Edited hook")
        source = json.loads(self.report.read_text(encoding="utf-8"))
        self.assertEqual(source["clusters"][0]["label"], "Help × Surprise")

    def test_attach_imported_reel_to_cluster(self):
        result = CI.add_reel("C1", {
            "code": "new456", "url": "https://www.instagram.com/reel/new456/", "handle": "@two"
        })
        self.assertEqual(result["reel"]["content_id"], "ig:new456")
        self.assertEqual(result["reel"]["normalized_cluster_id"], "C1")
        self.assertEqual(CI.dataset()["coverage"]["retained_reels"], 2)

    def test_operator_controls_ordered_cluster_examples(self):
        updated = CI.update_cluster("C1", {"example_content_ids": ["ig:abc123", "ig:abc123"]})
        self.assertEqual(updated["cluster"]["example_content_ids"], ["ig:abc123"])
        self.assertEqual(updated["cluster"]["example_reels"][0]["content_id"], "ig:abc123")
        state = json.loads((self.state_dir / "overrides.json").read_text(encoding="utf-8"))
        self.assertEqual(state["cluster_overrides"]["C1"]["example_content_ids"], ["ig:abc123"])

    def test_cluster_examples_are_limited_to_three(self):
        with self.assertRaisesRegex(ValueError, "at most 3"):
            CI.update_cluster("C1", {"example_content_ids": [
                "ig:one", "ig:two", "ig:three", "ig:four",
            ]})


if __name__ == "__main__":
    unittest.main()
