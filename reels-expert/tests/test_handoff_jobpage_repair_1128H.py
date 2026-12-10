"""ap1128 H: a Reel whose output is the bridge JOB PAGE (not the video) gets the job's real video from the hand-off rescue.

Measured Nov 28: EC-DRAFT-9F4A45A89E-RV1 and EC-DRAFT-125F4FDF29-RV1 were handed off by the bridge with output_url =
https://.../bridge/jobs/<job> (hand-off status "attached", QA "passed"), although their jobs COMPLETED with a finished
video_master .mp4. The check says "no server job made this file" and the media gate cannot read a page, so they waited for ever.
The rescue never looked at them: orphans() skips every job that has a hand-off row, stuck() only reads "pending" ones, and an
output (even a page) counted as "card already has an output". Now: an "attached" hand-off whose link is not a video file, for a
completed job with a final video, is a rescue row; the video replaces the page ONLY when the card output is that very page, and
it goes in as needs_review (the rescue's own rule: Review is a person's gate; D6). A blocked job (no video) is left alone.
Stubs only (temp sqlite, stub reel_workspace). Run: .venv/bin/python tests/test_handoff_jobpage_repair_1128H.py"""
import copy
import json
import sqlite3
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import handoff_rescue as HR  # noqa: E402

PAGE = "https://ai.example/bridge/jobs/job-ok"
VID = "https://ai.example/bridge/files/KEYKEYKEY1/EC-OK-higgsfield-wan3_0-1.mp4"
NOW = 1795850000.0


def _db(path: Path):
    con = sqlite3.connect(path)
    con.executescript("create table jobs(job_id text, state text, created_at real, updated_at real, result text);"
                      "create table handoffs(job_id text, status text, ec_card text, rv_id text, output_url text, created_at real, updated_at real);"
                      "create table events(job_id text, kind text, data text);")
    for job, state, url in (("job-ok", "completed", VID), ("job-blocked", "blocked", None), ("job-moved", "completed", VID)):
        con.execute("insert into jobs values(?,?,?,?,?)", (job, state, NOW - 20 * 3600, NOW - 10 * 3600, "{}"))
        con.execute("insert into handoffs values(?,?,?,?,?,?,?)", (job, "attached", "EC-" + job[4:].upper(), "NEW-RV1",
                                                                   "https://ai.example/bridge/jobs/" + job, NOW - 20 * 3600, NOW - 20 * 3600))
        if url:
            con.execute("insert into events values(?,?,?)", (job, "stage", json.dumps({"stage": "video_master", "status": "accepted", "url": url})))
    con.execute("insert into jobs values(?,?,?,?,?)", ("job-good", "completed", NOW - 20 * 3600, NOW - 10 * 3600, "{}"))
    con.execute("insert into handoffs values(?,?,?,?,?,?,?)", ("job-good", "attached", "EC-GOOD", "RV1", VID, NOW - 20 * 3600, NOW - 20 * 3600))
    con.commit()
    con.close()


class RW(types.ModuleType):
    def __init__(self):
        super().__init__("reel_workspace")
        self.cards = [{"id": "EC-OK", "workspace": {"revision": 4}, "variants": [{"id": "EC-OK-RV1", "output": PAGE, "qa_status": "passed"}]},
                      {"id": "EC-BLOCKED", "workspace": {"revision": 4}, "variants": [{"id": "EC-BLOCKED-RV1", "output": "https://ai.example/bridge/jobs/job-blocked", "qa_status": "passed"}]},
                      {"id": "EC-MOVED", "workspace": {"revision": 4}, "variants": [{"id": "EC-MOVED-RV1", "output": "/api/reel-workspace/media/" + "b" * 32 + ".mp4", "qa_status": "passed"}]},
                      {"id": "EC-GOOD", "workspace": {"revision": 4}, "variants": [{"id": "EC-GOOD-RV1", "output": VID, "qa_status": "passed"}]}]
        self.attached = []

    def _read(self):
        return {"cards": copy.deepcopy(self.cards)}

    def get_card(self, ec):
        return next((copy.deepcopy(c) for c in self.cards if c["id"] == ec), None)

    def save_card(self, *a, **k):
        raise AssertionError("no variant naming here")

    def attach_output(self, ec, rv, *, output, qa_status, expected_revision, actor=""):
        self.attached.append((ec, rv, output, qa_status))


class JobPageRepair(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="hrjp_"))
        _db(self.tmp / "q.sqlite")
        self.rw = RW()
        rvr = types.ModuleType("rv_rename")
        rvr.sweep = lambda dry=False, log=None: {}
        er = types.ModuleType("engine_rule")
        er.factory_problem = lambda *a, **k: None
        self.p = [mock.patch.dict(sys.modules, {"reel_workspace": self.rw, "rv_rename": rvr, "engine_rule": er}),
                  mock.patch.object(HR, "STATE", self.tmp / "st.json"),
                  mock.patch.object(HR, "DB", f"file:{self.tmp / "q.sqlite"}?mode=ro"),
                  mock.patch.object(HR, "captions", lambda *a, **k: {})]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in reversed(self.p):
            x.stop()

    def test_page_rows_found(self):
        rows = HR.page_attached(NOW)
        self.assertEqual(["job-moved", "job-ok"], sorted(r["job"] for r in rows), "completed jobs with a video and a page hand-off only")
        ok = next(r for r in rows if r["job"] == "job-ok")
        self.assertEqual((VID, "https://ai.example/bridge/jobs/job-ok"), (ok["url"], ok["page"]))

    def test_page_replaced_by_the_video_as_needs_review(self):
        res = HR.run(dry=False, now=NOW, log=lambda *a: None)
        self.assertEqual([("EC-OK", "EC-OK-RV1", VID, "needs_review")], self.rw.attached)
        done = json.loads((self.tmp / "st.json").read_text())["done"]
        self.assertIn("job-ok", done)
        self.assertEqual("card already has an output", done.get("job-moved"), "a card whose output is no longer the page is left alone")
        self.assertNotIn("job-blocked", done)
        self.assertNotIn("job-good", done)
        self.assertEqual(1, len(res["attached"]))

    def test_dry_and_twice(self):
        res = HR.run(dry=True, now=NOW, log=lambda *a: None)
        self.assertEqual(["EC-OK"], [a["ec"] for a in res["attached"]])
        self.assertEqual([], self.rw.attached)
        HR.run(dry=False, now=NOW, log=lambda *a: None)
        HR.run(dry=False, now=NOW, log=lambda *a: None)
        self.assertEqual(1, len(self.rw.attached), "safe to run twice")


if __name__ == "__main__":
    unittest.main()
