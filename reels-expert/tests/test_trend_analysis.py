import unittest
from datetime import datetime, timezone

from core import trend_analysis as trends


NOW = datetime(2026, 9, 21, 12, 0, tzinfo=timezone.utc)


def reel(code, creator, day, cluster="C5", audio_id=None, audio_name=None):
    row = {
        "content_id": f"ig:{code}", "url": f"https://instagram.com/reel/{code}",
        "creator": creator, "post_date": f"2026-09-{day:02d}T12:00:00Z",
        "normalized_cluster_id": cluster,
        "normalized_cluster": "Direct Everyday Address x Chosen-Viewer Invitation",
        "format_tags": {"delivery_format": ["talking head"]},
    }
    if audio_id:
        row["audio_id"] = audio_id
    if audio_name:
        row["audio_name"] = audio_name
    return row


class TrendAnalysisTests(unittest.TestCase):
    def dataset(self, rows):
        return {"clusters": [{"id": "C5", "label": "Direct Everyday Address x Chosen-Viewer Invitation"}],
                "reels": rows, "unassigned_reels": []}

    def test_repeated_cluster_across_three_creators_is_market_trend(self):
        rows = [reel("a", "@one", 20), reel("b", "@two", 19), reel("c", "@three", 18)]
        result = trends.snapshot(self.dataset(rows), now=NOW)
        trend = result["cluster_trends"][0]
        self.assertTrue(trend["evidence_ready"])
        self.assertEqual(trend["creator_count"], 3)
        self.assertEqual(trend["status"], "rising")
        self.assertEqual(trend["evidence_type"], "market_hypothesis")

    def test_one_creator_repeating_is_only_a_candidate(self):
        rows = [reel("a", "@one", 20), reel("b", "@one", 19), reel("c", "@one", 18)]
        result = trends.snapshot(self.dataset(rows), now=NOW)
        self.assertEqual(result["cluster_trends"], [])
        trend = result["cluster_evaluations"][0]
        self.assertFalse(trend["evidence_ready"])
        self.assertEqual(trend["status"], "candidate")

    def test_old_repetition_is_auditable_but_not_shown_as_current_trend(self):
        rows = [reel("a", "@one", 1), reel("b", "@two", 2), reel("c", "@three", 3)]
        result = trends.snapshot(self.dataset(rows), now=NOW)
        self.assertEqual(result["cluster_trends"], [])
        self.assertEqual(result["cluster_evaluations"][0]["status"], "historical")

    def test_no_latest_week_use_is_fading_not_current(self):
        rows = [reel("a", "@one", 10), reel("b", "@two", 11), reel("c", "@three", 12)]
        result = trends.snapshot(self.dataset(rows), now=NOW)
        self.assertEqual(result["cluster_trends"], [])
        self.assertEqual(result["cluster_evaluations"][0]["status"], "fading")

    def test_audio_id_groups_sounds_but_generic_name_does_not(self):
        rows = [reel("a", "@one", 20, audio_id="987", audio_name="Sound X"),
                reel("b", "@two", 19, audio_id="987", audio_name="Sound X"),
                reel("c", "@three", 18, audio_id="987", audio_name="Sound X"),
                reel("d", "@four", 18, audio_name="Original audio")]
        result = trends.snapshot(self.dataset(rows), now=NOW)
        self.assertEqual(len(result["sound_trends"]), 1)
        sound = result["sound_trends"][0]
        self.assertEqual(sound["audio_id"], "987")
        self.assertTrue(sound["evidence_ready"])

    def test_uncategorized_count_is_separate_from_trend_evidence(self):
        result = trends.snapshot(self.dataset([]), now=NOW, uncategorized=[{"url": "x"}])
        self.assertEqual(result["uncategorized_count"], 1)
        self.assertEqual(result["cluster_trends"], [])

    def test_carousels_are_detected_separately_and_never_count_as_reels(self):
        records = []
        for day, creator in zip((18, 19, 20), ("@one", "@two", "@three")):
            records.append({
                "status": "complete", "evidence_domain": "carousel",
                "content_id": f"CAR-{day}",
                "source": {"url": f"https://instagram.test/p/CAR{day}",
                           "creator": creator, "post_date": f"2026-09-{day}T12:00:00Z"},
                "slides": [{"index": 1, "path": f"{day}.png"},
                           {"index": 2, "path": f"{day}b.png"}],
                "analysis": {"strategy_cluster": {"value": "C5"},
                             "format": {"value": "question reveal carousel"},
                             "sequence": [{"value": "Question then reveal"}]},
            })
        result = trends.snapshot(self.dataset([]), now=NOW, carousel_records=records)
        self.assertEqual(result["cluster_trends"], [])
        self.assertEqual(len(result["carousel_trends"]), 1)
        self.assertEqual(result["carousel_trends"][0]["carousel_count"], 3)
        self.assertFalse(result["carousel_trends"][0]["reel_cluster_pass_eligible"])


if __name__ == "__main__":
    unittest.main()
