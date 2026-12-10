import json
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path("/home/admin/reels-expert")
sys.path.insert(0, str(ROOT / "core"))

import content_ok as CO
import review_queue as RQ
import stuck_watch as SW


class StoryFixRewakeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="storyfix-1208-"))
        self.orig = {
            "CO_STORE": CO.STORE,
            "CO_LOCK": CO.LOCK,
            "RQ_STATE": RQ.STATE,
            "RQ_ONEOFF": RQ.ONEOFF,
            "RQ_LOCKF": RQ.LOCKF,
            "RQ_SF_PIPE": RQ.SF_PIPE,
            "RQ_SF_WAKE_ITEMS": RQ.SF_WAKE_ITEMS,
            "RQ_SF_QUEUE_URI": RQ.SF_QUEUE_URI,
            "SW_STATE": SW.STATE,
        }
        CO.STORE = self.tmp / "content_ok.json"
        CO.LOCK = self.tmp / ".content_ok.lock"
        RQ.STATE = self.tmp
        RQ.ONEOFF = self.tmp / "wake_oneoff.json"
        RQ.LOCKF = self.tmp / ".review_queue.lock"
        RQ.SF_PIPE = self.tmp / "repost_pipeline.json"
        RQ.SF_WAKE_ITEMS = self.tmp / "wake_items.json"
        db_path = self.tmp / "queue.sqlite"
        con = sqlite3.connect(db_path)
        con.execute("CREATE TABLE jobs (job_id TEXT, state TEXT)")
        con.commit()
        con.close()
        RQ.SF_QUEUE_URI = f"file:{db_path}?mode=ro"
        SW.STATE = self.tmp

        (self.tmp / "wake_items.json").write_text(json.dumps({"items": {}}))
        (self.tmp / "wake_oneoff.json").write_text(json.dumps({"tasks": []}))

    def tearDown(self):
        CO.STORE = self.orig["CO_STORE"]
        CO.LOCK = self.orig["CO_LOCK"]
        RQ.STATE = self.orig["RQ_STATE"]
        RQ.ONEOFF = self.orig["RQ_ONEOFF"]
        RQ.LOCKF = self.orig["RQ_LOCKF"]
        RQ.SF_PIPE = self.orig["RQ_SF_PIPE"]
        RQ.SF_WAKE_ITEMS = self.orig["RQ_SF_WAKE_ITEMS"]
        RQ.SF_QUEUE_URI = self.orig["RQ_SF_QUEUE_URI"]
        SW.STATE = self.orig["SW_STATE"]

    def _seed(self, items, masters):
        CO.STORE.write_text(json.dumps({"items": items, "log": []}))
        RQ.SF_PIPE.write_text(json.dumps({"story_masters": masters}))

    def test_pruned_historical_fix_never_rewakes(self):
        now = datetime(2026, 12, 8, 8, 0, tzinfo=timezone.utc)
        old_sha = "071357a6199f4000000000000000000000000000000000000000000000000000"
        live_sha = "28b63f95e1620c7ecd5800000000000000000000000000000000000000000000"
        self._seed(
            items={
                f"story:{old_sha}": {
                    "kind": "story",
                    "state": "fix",
                    "by": "Elle",
                    "note": "fix face",
                    "fix": {
                        "n": 1,
                        "bot": "image_producer",
                        "wake": "oneoff:review-fix-story-071357a6199f-1",
                        "asked_at": "2026-11-28T08:00:00Z",
                        "source": "abbykbae:4024615771693481931",
                        "purpose": "cta_selfie",
                        "test": False,
                    },
                }
            },
            masters={
                live_sha: {
                    "added_at": "2026-12-07T18:14:01Z",
                    "source": "selenavne:3981231981432852660",
                    "purpose": "selfie",
                }
            },
        )
        res = RQ.rewake_story_fixes(now=now)
        self.assertEqual(res, [])
        tasks = json.loads(RQ.ONEOFF.read_text())["tasks"]
        self.assertEqual(tasks, [])

    def test_stale_fix_over_14_days_never_rewakes_even_if_master_present(self):
        now = datetime(2026, 12, 8, 8, 0, tzinfo=timezone.utc)
        sha = "74598e4a64a76a00000000000000000000000000000000000000000000000000"
        self._seed(
            items={
                f"story:{sha}": {
                    "kind": "story",
                    "state": "fix",
                    "by": "Elle",
                    "note": "fix face",
                    "fix": {
                        "n": 1,
                        "bot": "image_producer",
                        "wake": "oneoff:review-fix-story-74598e4a64a7-1",
                        "asked_at": "2026-11-10T08:00:00Z",
                        "source": "abbykbae:4024615771693481931",
                        "purpose": "cta_selfie",
                        "test": False,
                    },
                }
            },
            masters={
                sha: {
                    "added_at": "2026-11-09T10:00:00Z",
                    "source": "abbykbae:4024615771693481931",
                    "purpose": "cta_selfie",
                }
            },
        )
        res = RQ.rewake_story_fixes(now=now)
        self.assertEqual(res, [])

    def test_live_recent_unremade_fix_still_rewakes(self):
        now = datetime(2026, 12, 8, 8, 0, tzinfo=timezone.utc)
        sha = "28b63f95e1620c7ecd5800000000000000000000000000000000000000000000"
        self._seed(
            items={
                f"story:{sha}": {
                    "kind": "story",
                    "state": "fix",
                    "by": "Elle",
                    "note": "fix lighting",
                    "fix": {
                        "n": 1,
                        "bot": "image_producer",
                        "wake": "oneoff:review-fix-story-28b63f95e162-1",
                        "asked_at": (now - timedelta(hours=7)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "source": "selenavne:3981231981432852660",
                        "purpose": "selfie",
                        "test": False,
                    },
                }
            },
            masters={
                sha: {
                    "added_at": "2026-12-07T18:14:01Z",
                    "source": "selenavne:3981231981432852660",
                    "purpose": "selfie",
                }
            },
        )
        res = RQ.rewake_story_fixes(now=now)
        self.assertEqual(res, [f"story:{sha}"])
        tasks = json.loads(RQ.ONEOFF.read_text())["tasks"]
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0]["key"], "review-fix-story-28b63f95e162-1-r1")

    def test_live_recent_fix_with_linked_remake_does_not_rewake(self):
        now = datetime(2026, 12, 8, 8, 0, tzinfo=timezone.utc)
        sha = "28b63f95e1620c7ecd5800000000000000000000000000000000000000000000"
        remake_sha = "0944acd416765134a83400000000000000000000000000000000000000000000"
        self._seed(
            items={
                f"story:{sha}": {
                    "kind": "story",
                    "state": "fix",
                    "by": "Elle",
                    "note": "fix lighting",
                    "fix": {
                        "n": 1,
                        "bot": "image_producer",
                        "wake": "oneoff:review-fix-story-28b63f95e162-1",
                        "asked_at": (now - timedelta(hours=7)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "source": "selenavne:3981231981432852660",
                        "purpose": "selfie",
                        "test": False,
                    },
                }
            },
            masters={
                sha: {
                    "added_at": "2026-12-07T18:14:01Z",
                    "source": "selenavne:3981231981432852660",
                    "purpose": "selfie",
                },
                remake_sha: {
                    "added_at": "2026-12-08T03:00:00Z",
                    "source": "selenavne:3981231981432852660",
                    "purpose": "selfie",
                },
            },
        )
        res = RQ.rewake_story_fixes(now=now)
        self.assertEqual(res, [])

    def test_stuck_watch_flags_orphaned_story_fix_oneoff(self):
        wo = {
            "tasks": [
                {
                    "key": "review-fix-story-071357a6199f-1-r1",
                    "ref": "story:071357a6199f",
                    "done": False,
                }
            ]
        }
        pipe = {"story_masters": {"28b63f95e162": {"added_at": "2026-12-07T18:14:01Z"}}}
        msg = SW.orphaned_story_fix_oneoffs(wo, pipe)
        self.assertIsNotNone(msg)
        self.assertIn("story_masters", msg)
        self.assertIsNone(SW.orphaned_story_fix_oneoffs({"tasks": []}, pipe))


if __name__ == "__main__":
    unittest.main()
