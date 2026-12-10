"""v184: production source supply - low-supply trigger, scrape plan, filter queue (no live write in tests)."""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import source_supply as SS  # noqa: E402

NOW = datetime(2026, 10, 26, 12, 0, tzinfo=timezone.utc)
LIB = [{"url": "https://www.instagram.com/a/reel/AAA1", "creator": "@a", "normalized_cluster_id": "C2", "fit_grade": "Native fit", "us_fit_score": 90},
       {"url": "https://www.instagram.com/a/reel/AAA2", "creator": "@a", "normalized_cluster_id": "C2", "fit_grade": "Native fit", "us_fit_score": 90},
       {"url": "https://www.instagram.com/b/reel/BBB1", "creator": "@b", "normalized_cluster_id": "C2", "fit_grade": "Transferable fit", "us_fit_score": 60},
       {"url": "https://www.instagram.com/c/reel/CCC1", "creator": "@c", "normalized_cluster_id": "C1", "fit_grade": "Native fit", "us_fit_score": 90}]


class Supply(unittest.TestCase):
    def test_supply_counts(self):
        s = SS.supply("C2", LIB, "used AAA2 here", 75)
        self.assertEqual((1, 1, 1), (s["usable"], s["used"], s["low_us"]))

    def test_assigned_includes_tagged(self):
        ws = {"creators": {"x": {"handle": "@x", "notes": "source_for: C2"}, "y": {"handle": "@y", "notes": "source_for: C1"}}}
        self.assertEqual(["@a", "@x"], SS.assigned("C2", {"handles": ["a"]}, ws))

    def test_similar_excludes_assigned(self):
        self.assertEqual(["@b"], SS.similar("C2", LIB, ["@a"], 3))

    def test_plan_skips_busy_and_spaces(self):
        rows = {"a": {"handle": "@a", "status": "completed", "last_scraped_at": "2026-10-15T00:00:00Z", "cooldown_days": 3,
                      "schedule_mode": "scheduled", "scheduled_for": "2026-10-26T14:00:00Z"},
                "b": {"handle": "@b", "status": "completed", "last_scraped_at": "2026-10-25T00:00:00Z", "cooldown_days": 3,
                      "schedule_mode": "manual", "scheduled_for": None},
                "d": {"handle": "@d", "status": "staged", "last_scraped_at": None, "cooldown_days": 3, "schedule_mode": "manual"}}
        p = {x["handle"]: x for x in SS.plan_scrapes(["@a", "@b", "@d", "@new"], rows, NOW, 6, 3)}
        self.assertEqual("skip", p["@a"]["action"]); self.assertEqual("skip", p["@b"]["action"])
        self.assertEqual("2026-10-26T14:06:00Z", p["@d"]["at"])          # after the latest scheduled scrape
        self.assertEqual(("stage_and_schedule", "2026-10-26T14:12:00Z"), (p["@new"]["action"], p["@new"]["at"]))

    def test_bot_tasks(self):
        # 1115t: current rule (v201): ONE pool of scraped Reels waits for the Analyst (pool.awaiting_grok); low supply is the
        # Strategist's, for a production cluster only; recommended Reels go to the Strategist.
        t = SS.bot_tasks({"pool": {"awaiting_grok": 2},
                          "clusters": {"C2": {"low": True, "production": True, "usable": 3, "threshold": 14, "scrape_plan": []}}})
        self.assertEqual({x["code"]: x["bot"] for x in t}, {"SOURCE_SUPPLY_LOW": "Strategist", "SOURCE_FILTER_QUEUE": "Analyst"})
        t = SS.bot_tasks({"clusters": {"C2": {"low": True, "usable": 3, "filter_queue": {"pending": 0, "recommended": 2}}}})
        self.assertEqual([(x["code"], x["bot"]) for x in t], [("SOURCE_RECOMMENDED", "Strategist")])   # not a production cluster: no low-supply task



if __name__ == "__main__":
    unittest.main()


class Continuous(unittest.TestCase):
    """v185: unlimited sources - recurring schedule, priority bump, keep filter."""
    ROWS = {"a": {"handle": "@a", "status": "completed", "last_scraped_at": "2026-10-25T00:00:00Z", "cooldown_days": 3,
                  "schedule_mode": "manual", "scheduled_for": None, "reel_count": 15},
            "b": {"handle": "@b", "status": "staged", "last_scraped_at": None, "cooldown_days": 3,
                  "schedule_mode": "scheduled", "scheduled_for": "2026-10-26T12:10:00Z", "reel_count": 15},
            "e": {"handle": "@e", "status": "error", "last_scraped_at": None, "cooldown_days": 3, "recurring": True,
                  "schedule_mode": "scheduled", "scheduled_for": "2026-10-26T11:00:00Z", "reel_count": 50},
            "l": {"handle": "@l", "status": "login_required", "recurring": True, "schedule_mode": "manual", "reel_count": 50}}

    def test_recurring_rearms_at_cooldown_end(self):
        p = {x["handle"]: x for x in SS.plan_recurring(["@a", "@b", "@e", "@l", "@new"], self.ROWS, NOW, 6, 3, 50)}
        self.assertEqual({"recurring": True, "reel_count": 50, "schedule_mode": "scheduled",
                          "scheduled_for": "2026-10-28T00:00:00Z"}, p["@a"]["patch"])
        self.assertEqual({"recurring": True, "reel_count": 50}, p["@b"]["patch"])          # keeps its slot
        self.assertEqual("2026-10-26T18:00:00Z", p["@e"]["patch"]["scheduled_for"])       # failed scan waits 6 h
        self.assertEqual("skip", p["@l"]["action"])                                        # login wall: person
        self.assertEqual(("stage_and_schedule", "2026-10-26T12:03:00Z"), (p["@new"]["action"], p["@new"]["at"]))

    def test_slot_keeps_spacing(self):
        t = SS._slot(NOW, [NOW, NOW.replace(minute=6)], 6)
        self.assertEqual(NOW.replace(minute=12), t)

    def test_low_supply_bumps_late_schedule(self):
        rows = {"b": {"handle": "@b", "status": "staged", "cooldown_days": 3, "schedule_mode": "scheduled",
                      "scheduled_for": "2026-10-28T00:00:00Z"}}
        p = SS.plan_scrapes(["@b"], rows, NOW, 6, 3, bump_after_min=120)
        self.assertEqual(("bump", "2026-10-26T12:03:00Z"), (p[0]["action"], p[0]["at"]))
        p = SS.plan_scrapes(["@b"], rows, NOW, 6, 3)
        self.assertEqual("skip", p[0]["action"])

    def test_login_wall_task(self):
        t = SS.bot_tasks({"recurring": {"changes": [{"handle": "@l", "action": "skip", "why": "login wall on the last scan"}]}})
        self.assertEqual(["SCAN_LOGIN_WALL"], [x["code"] for x in t])
