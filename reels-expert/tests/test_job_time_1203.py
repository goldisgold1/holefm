"""making2-1202 H14: Reel job time (claimed -> completed) for the Making light. A temp SQLite file shaped like the bridge queue;
nothing live is read. Run: sudo -u admin env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest tests.test_job_time_1203"""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import job_time as JT  # noqa: E402

NOW = 1_796_000_000.0


def db(jobs):
    p = Path(tempfile.mkdtemp()) / "queue.sqlite"
    con = sqlite3.connect(p)
    con.execute("create table jobs (job_id text, state text, payload text, created_at real, updated_at real)")
    con.execute("create table events (job_id text, kind text, data text, ts real)")
    for i, (mins, ws, cards, image, done_ago_h) in enumerate(jobs):
        j = f"job-{i}"
        pl = {"workstream": ws, "reel_cards": [{"ec_id": f"EC{i}-{k}"} for k in range(cards)], "plan": {"image_job": image}}
        done = NOW - done_ago_h * 3600
        con.execute("insert into jobs values (?,?,?,?,?)", (j, "completed", json.dumps(pl), done - mins * 60 - 60, done))
        con.execute("insert into events values (?,?,?,?)", (j, "claimed", "{}", done - mins * 60))
        con.execute("insert into events values (?,?,?,?)", (j, "completed", "{}", done))
    con.commit()
    con.close()
    return f"file:{p}?mode=ro"


class JobTime(unittest.TestCase):
    def test_weekly_median_of_one_reel_production_jobs(self):
        rows = [(30, "production", 1, False, 10), (40, "production", 1, False, 20), (50, "production", 1, False, 30),
                (45, "production", 1, False, 40), (35, "production", 1, False, 50),
                (300, "stage_a", 1, False, 10), (5, "production", 1, True, 10), (90, "production", 3, False, 10),
                (60, "production", 1, False, 24 * 9)]   # older than the week
        r = JT.read(NOW, db=db(rows))
        self.assertEqual(r["n"], 5)
        self.assertEqual(r["median_min"], 40.0)
        self.assertIs(r["ok"], True)

    def test_over_target_is_red(self):
        r = JT.read(NOW, db=db([(70, "production", 1, False, h) for h in (1, 2, 3, 4, 5)]))
        self.assertIs(r["ok"], False)
        self.assertIn("over", r["why"])

    def test_too_few_jobs_is_not_read(self):
        r = JT.read(NOW, db=db([(30, "production", 1, False, 1)]))
        self.assertIsNone(r["ok"])

    def test_slow_jobs_are_named(self):
        r = JT.read(NOW, db=db([(30, "production", 1, False, h) for h in (1, 2, 3, 4)] + [(193, "production", 1, False, 5)]))
        self.assertEqual([x["job_id"] for x in r["slow"]], ["job-4"])

    def test_unreadable_queue_is_not_read(self):
        self.assertIsNone(JT.read(NOW, db="file:/nonexistent/queue.sqlite?mode=ro")["ok"])


if __name__ == "__main__":
    unittest.main()
