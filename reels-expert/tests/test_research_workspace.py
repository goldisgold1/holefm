import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core import research_workspace as workspace


class ResearchWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.state_file = Path(self.temp.name) / "research_workspace.json"
        self.patch = patch.object(workspace, "STATE_FILE", self.state_file)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def test_adding_competitors_only_stages_them(self):
        result = workspace.stage_creators(
            "@alpha https://www.instagram.com/beta/", reel_count=18, cooldown_days=9
        )
        self.assertEqual(result["added"], ["@alpha", "@beta"])
        rows = result["workspace"]["creators"]
        self.assertEqual({row["status"] for row in rows}, {"staged"})
        self.assertTrue(all(row["last_job_id"] is None for row in rows))
        self.assertTrue(result["workspace"]["policy"]["adding_creators_starts_scrape"] is False)

    def test_cooldown_blocks_another_scrape(self):
        workspace.stage_creators("alpha", reel_count=15, cooldown_days=14)
        workspace.mark_job("alpha", "completed", job_id="research_0001", finished=True)
        with self.assertRaisesRegex(ValueError, "cooldown active"):
            workspace.prepare_scrape("alpha")
        allowed = workspace.prepare_scrape("alpha", force=True)
        self.assertEqual(allowed["reel_count"], 15)

    def test_scheduled_creator_is_due_without_starting_a_job(self):
        workspace.stage_creators(
            "alpha", schedule_mode="scheduled", scheduled_for="2020-01-01T00:00:00Z"
        )
        due = workspace.due_scheduled()
        self.assertEqual([row["handle"] for row in due], ["@alpha"])
        self.assertEqual(due[0]["status"], "staged")
        self.assertIsNone(due[0]["last_job_id"])

    def test_recurring_creator_stays_scheduled(self):   # v185
        workspace.stage_creators("alpha", schedule_mode="scheduled", scheduled_for="2020-01-01T00:00:00Z", cooldown_days=3)
        workspace.update_creator("alpha", {"recurring": True})
        row = workspace.mark_job("alpha", "completed", job_id="research_0002", finished=True)
        self.assertEqual("scheduled", row["schedule_mode"])
        self.assertTrue(row["scheduled_for"] > row["last_scraped_at"])
        workspace.stage_creators("beta", schedule_mode="scheduled", scheduled_for="2020-01-01T00:00:00Z")
        row = workspace.mark_job("beta", "completed", job_id="research_0003", finished=True)
        self.assertEqual("manual", row["schedule_mode"])           # not recurring: unchanged behaviour

    def test_recurring_error_waits_and_login_stops(self):   # v185
        workspace.stage_creators("alpha", schedule_mode="scheduled", scheduled_for="2020-01-01T00:00:00Z")
        workspace.update_creator("alpha", {"recurring": True})
        row = workspace.mark_job("alpha", "error", error="timeout")
        self.assertFalse(row["scheduled_due"])
        row = workspace.mark_job("alpha", "login_required", error="login")
        self.assertEqual("manual", row["schedule_mode"])


if __name__ == "__main__":
    unittest.main()
