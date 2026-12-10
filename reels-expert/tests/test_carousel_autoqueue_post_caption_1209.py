"""Regression test: carousel_autoqueue reads manifest.json post_caption and queues plain_caption + caption_original."""
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
sys.path.insert(0, str(ROOT / "tests"))

import carousel_autoqueue as CAQ
import carousel_post as CP
import content_ok as COK
import music_list as ML
import pixel_carousels as PC
import publish_route as PR
import machine_review as MR
from test_carousel_autoqueue_1201 import ACCOUNTS, CLOSED, FakeRP, FakeS, Patch, NOW


class TestPostCaption(unittest.TestCase):
    def setUp(self):
        self.p = Patch()
        self.tmp = Path(tempfile.mkdtemp(prefix="test-carq-postcap-"))
        self.p(CP, "STATE", self.tmp / "carousel_posts.json")
        self.p(CP, "READY", self.tmp / "carousel_ready.json")
        self.p(CP, "LOCKF", self.tmp / ".carousel_posts.lock")
        self.p(COK, "STORE", self.tmp / "content_ok.json")
        self.p(COK, "LOCK", self.tmp / ".content_ok.lock")
        self.p(CAQ, "STATE", self.tmp)
        self.p(CAQ, "STORE", self.tmp / "carousel_autoqueue.json")
        self.p(CAQ, "LOCK", self.tmp / ".carousel_autoqueue.lock")
        self.p(PC, "STORE", self.tmp / "pixel_carousel_posts.json")
        self.p(ML, "STORE", self.tmp / "music_list.json")
        self.p(PR, "live", lambda table=None: True)
        self.p(MR, "switch_on", lambda kind: False)
        self.rp = FakeRP(self.tmp, dict(ACCOUNTS))
        self.p(CP, "_state", lambda: FakeS([dict(CLOSED)]))
        self.p(CP, "_rp", lambda: self.rp)
        CP._write({"posts": [], "config": {"enabled": True, "min_gap_min": 20, "caption_max": 125}, "config_history": []})

    def tearDown(self):
        self.p.undo()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _job(self, job_id="job-20261209-ccopy-test-482e", manifest=None, caption_txt=None, job_caption=None):
        d = self.tmp / "artifacts" / job_id
        d.mkdir(parents=True, exist_ok=True)
        if manifest is not None:
            (d / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        if caption_txt is not None:
            (d / "caption.txt").write_text(caption_txt, encoding="utf-8")
        return {
            "state": "completed",
            "account": "@scarlett.rose.i",
            "test_id": None,
            "qa": {"EC-1": "approved"},
            "qa_by": "analyst audit",
            "caption": job_caption,
            "updated_at": 1.0,
            "slides": [{"n": n, "name": f"slide_0{n}.jpg", "path": str(d / f"slide_0{n}.jpg"), "size": 10} for n in (1, 2, 3)],
        }

    def test_caption_of_reads_manifest_post_caption(self):
        job = self._job(manifest={"job_id": "j1", "post_caption": "photo dumps 4L ⚡️💞"})
        self.assertEqual(CAQ.caption_of(job), "photo dumps 4L ⚡️💞")

    def test_caption_of_precedence(self):
        job = self._job(
            job_id="j2",
            manifest={"caption": "from-cap", "post_caption": "from-post-cap"},
            caption_txt="from-txt\n",
            job_caption="from-job",
        )
        self.assertEqual(CAQ.caption_of(job), "from-job")
        job["caption"] = None
        self.assertEqual(CAQ.caption_of(job), "from-txt")
        (Path(job["slides"][0]["path"]).parent / "caption.txt").unlink()
        self.assertEqual(CAQ.caption_of(job), "from-cap")
        (Path(job["slides"][0]["path"]).parent / "manifest.json").write_text(
            json.dumps({"post_caption": "from-post-cap"}), encoding="utf-8"
        )
        self.assertEqual(CAQ.caption_of(job), "from-post-cap")

    def test_autoqueue_enqueues_plain_caption_and_keeps_original(self):
        jid = "job-20261209-ccopy-test-482e"
        job = self._job(job_id=jid, manifest={"job_id": jid, "post_caption": "photo dumps 4L ⚡️💞"})
        CP._dump(CP.READY, {"at": NOW.isoformat(), "jobs": {jid: job}})

        def fake_check(job_id, ec_id, test_id, *, caption="", scheduled_for="", request_id="", ready=None, grid=False, account=""):
            return {
                "ok": True,
                "blockers": [],
                "profile_id": "ig_zernio_6ac0704905b4c2dc2d964e85",
                "zernio_account_id": "a" * 24,
                "slides": ["slide_01.jpg", "slide_02.jpg", "slide_03.jpg"],
                "both_files": [],
            }

        self.p(CP, "check", fake_check)
        self.p(CP, "_cockpit_steering", lambda *a, **k: {})
        out = CAQ.run(now=NOW, phone={"known": True, "offline": False}, card=lambda *a: self.fail("no card"))
        self.assertEqual(len(out["queue"]["queued"]), 1)
        rows = CP._read()["posts"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["caption"], "photo dumps 4L")
        self.assertEqual(rows[0]["caption_original"], "photo dumps 4L ⚡️💞")

    def test_bridge_ready_falls_back_to_post_caption_in_payload(self):
        dbp = self.tmp / "bridge.sqlite"
        con = sqlite3.connect(dbp)
        con.execute("CREATE TABLE jobs (job_id TEXT, state TEXT, payload TEXT, updated_at REAL)")
        con.execute("CREATE TABLE gates (job_id TEXT, ec_id TEXT, gate TEXT, decision TEXT)")
        con.execute("CREATE TABLE artifacts (job_id TEXT, name TEXT, path TEXT, size INT)")
        payload = {"workstream": "carousels", "account": "@scarlett.rose.i", "post_caption": "driveway dumps 4L ⚡️💞"}
        con.execute("INSERT INTO jobs VALUES (?, ?, ?, ?)", ("j-pc", "completed", json.dumps(payload), 1.0))
        con.commit()
        con.close()
        self.p(CP, "_audits", lambda: ({}, 70.0))
        jobs = CP._bridge_ready(str(dbp))
        self.assertEqual(jobs["j-pc"]["caption"], "driveway dumps 4L ⚡️💞")


if __name__ == "__main__":
    unittest.main()
