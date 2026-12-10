"""storycar-1203 carousels part 4: the image Inspector replaces the Analyst's US-fit 70+ audit as a finished carousel's QA, only when
state/image_inspector.json carousel_gate is true (shadow until then). Temp bridge DB and temp stores only.
  C1 gate off: the Analyst audit decides as before (approve + US fit 80 = approved)
  C2 gate on: the Inspector's slide verdicts decide; an Analyst approve with no Inspector verdicts is NOT approved
  C3 gate on: every slide PASS = approved; a FIX slide = fix
Run: python3 -m unittest tests.test_carousel_inspector_gate_1203"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="cig1203_"))
os.environ["II_STATE_DIR"] = str(TMP)
os.environ["RI_STATE_DIR"] = str(TMP)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import carousel_post as CP  # noqa: E402
import image_inspector as II  # noqa: E402
import reel_inspector as RI  # noqa: E402

JOB = "job-20261203-ccopy-cc4-test1"
DB = TMP / "queue.sqlite"


def setUpModule():
    db = sqlite3.connect(DB)
    db.execute("create table jobs (job_id text, state text, payload text, updated_at text)")
    db.execute("create table gates (job_id text, gate text, ec_id text, decision text)")
    db.execute("create table artifacts (job_id text, name text, path text, size int)")
    db.execute("insert into jobs values (?,?,?,?)", (JOB, "completed", json.dumps({"workstream": "carousels", "account": "acc1"}), "x"))
    for i in (1, 2):
        db.execute("insert into artifacts values (?,?,?,?)", (JOB, f"slide_{i:02d}.jpg", f"/x/slide_{i:02d}.jpg", 10))
    db.commit()
    db.close()
    CP._audits = lambda: ({JOB: {"verdict": "approve", "us_fit": 80}}, 70)


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def qa():
    return CP._bridge_ready(str(DB))[JOB]


def gate(on):
    if on:
        II.SWITCH.write_text(json.dumps({"carousel_gate": True}))
    elif II.SWITCH.exists():
        II.SWITCH.unlink()


class Gate(unittest.TestCase):
    def test_c1_c2_c3(self):
        gate(False)
        j = qa()
        self.assertEqual(j["qa"], {CP.AUDIT_EC: "approved"})
        self.assertTrue(j["qa_by"].startswith("analyst audit"))
        gate(True)
        j = qa()
        self.assertNotEqual(j["qa"][CP.AUDIT_EC], "approved")
        self.assertTrue(j["qa_by"].startswith("image inspector"))
        for n in ("slide_01", "slide_02"):
            RI.verdict_save(item=f"img:{JOB}:{n}", verdict="PASS", lines=["OK"], seconds="-", confidence="high", saw="", by="t",
                            request_id=f"reviewer-img-{n}-1")
        self.assertEqual(qa()["qa"], {CP.AUDIT_EC: "approved"})
        RI.verdict_save(item=f"img:{JOB}:slide_02", verdict="FIX", lines=["PIC_SKIN"], seconds="-", confidence="high",
                        saw="too white; fix: her skin tone", by="t", request_id="reviewer-img-s2-2")
        self.assertEqual(qa()["qa"], {CP.AUDIT_EC: "fix (inspector)"})
        gate(False)


if __name__ == "__main__":
    unittest.main()
