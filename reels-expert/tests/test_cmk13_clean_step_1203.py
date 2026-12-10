"""making2-1202 C-MK13: the caption clean runs in its own step, outside the Higgsfield step's locked 15-minute run.
Rules:
 M1 inside the run a clip that still needs its captions removed is queued and the row waits with a plain reason; the clean itself
    is never run there
 M2 a fresh cleaned clip made by the clean step is used at once (no queue entry)
 M3 the clean step cleans the queued clips and empties the queue; a clip in its retry wait stays queued; a recorded failure is
    the row's reason; a source that is gone is dropped
 M4 one clean step at a time (a second one is "busy" and does nothing)
 M5 a source with no captions is used as it is (no queue)
Temp folders only (HF_OUT_DIR, HF_STATE_DIR); the clean itself is faked (tests/test_caption_clean_long_1203.py covers it).
Run: sudo -u admin env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest tests.test_cmk13_clean_step_1203"""
import fcntl
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="cmk13_")
os.environ["HF_OUT_DIR"] = TMP + "/out"
os.environ["HF_STATE_DIR"] = TMP + "/state"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import higgsfield_step as HS  # noqa: E402

CAPS = [{"y0": 0.75, "y1": 0.80, "start": 0.2, "end": 1.8}]


def tripwire(*a, **k):
    raise AssertionError("the clean ran inside the locked run")


def src(name="src.mp4"):
    p = Path(TMP) / name
    p.write_bytes(b"video")
    return p


def fake_clean(s, key, caps):
    out = HS._clean_out(key)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(b"clean")
    return out


def queue():
    try:
        return json.loads(HS.CLEAN_QUEUE.read_text())
    except (OSError, ValueError):
        return {}


class CleanStep(unittest.TestCase):
    def setUp(self):
        self.saved = HS._clean_clip
        for p in (HS.CLEAN_QUEUE,):
            if p.exists():
                p.unlink()

    def tearDown(self):
        HS._clean_clip = self.saved

    def test_m1_inside_the_run_it_queues_and_waits(self):
        HS._clean_clip = tripwire
        s = src("m1.mp4")
        with self.assertRaises(HS.Refused) as cm:
            HS._clean_cached(s, "job-1|EC-1", CAPS)
        self.assertIn("separate clean step", str(cm.exception))
        self.assertEqual(queue()["job-1|EC-1"]["src"], str(s))

    def test_m1_render_source_never_cleans_in_the_run(self):
        HS._clean_clip = tripwire
        s = src("m1b.mp4")
        saved = (HS.ffprobe, HS._pack_captions)
        import engine_rule as ER
        saved_choose = ER.choose
        HS.ffprobe = lambda p: {"duration_s": 10.0, "bytes": 100, "width": 720}
        HS._pack_captions = lambda code: CAPS
        ER.choose = lambda dur, cfg, override, model_id=None, ok=None: {"model": "wan3_0", "why": "t", "trim_to": None, "lock": True}
        try:
            with self.assertRaises(HS.Refused):
                HS._render_source(s, "job-1b|EC-1", "CODE", {"max_import_mb": 50}, None, None, None)
        finally:
            HS.ffprobe, HS._pack_captions = saved
            ER.choose = saved_choose
        self.assertIn("job-1b|EC-1", queue())

    def test_m2_and_m3_the_clean_step_cleans_then_the_run_uses_it(self):
        HS._clean_clip = tripwire
        s = src("m2.mp4")
        with self.assertRaises(HS.Refused):
            HS._clean_cached(s, "job-2|EC-2", CAPS)
        HS._clean_clip = fake_clean
        r = HS.clean_run(log=lambda *a: None)
        self.assertEqual(r["cleaned"], ["job-2|EC-2"], r)
        self.assertNotIn("job-2|EC-2", queue())
        HS._clean_clip = tripwire
        self.assertEqual(HS._clean_cached(s, "job-2|EC-2", CAPS), HS._clean_out("job-2|EC-2"))
        self.assertNotIn("job-2|EC-2", queue())

    def test_m3_a_failed_clean_stays_queued_and_says_why(self):
        HS._clean_clip = tripwire
        s = src("m3.mp4")
        with self.assertRaises(HS.Refused):
            HS._clean_cached(s, "job-3|EC-3", CAPS)

        def failing(srcp, key, caps):
            HS._clean_fail_file(HS._clean_out(key)).parent.mkdir(parents=True, exist_ok=True)
            HS._clean_fail_file(HS._clean_out(key)).write_text(json.dumps({"ts": time.time(), "at": "now", "why": "busy server",
                                                                          "src_mtime": srcp.stat().st_mtime}))
            raise HS.Refused("caption clean: one pass ran over 7 min")
        HS._clean_clip = failing
        r = HS.clean_run(log=lambda *a: None)
        self.assertEqual([w["key"] for w in r["waiting"]], ["job-3|EC-3"])
        self.assertIn("job-3|EC-3", queue())
        HS._clean_clip = tripwire
        with self.assertRaises(HS.Refused) as cm:
            HS._clean_cached(s, "job-3|EC-3", CAPS)
        self.assertIn("failed at", str(cm.exception))

    def test_m3_a_gone_source_is_dropped(self):
        HS._clean_clip = tripwire
        s = src("m3b.mp4")
        with self.assertRaises(HS.Refused):
            HS._clean_cached(s, "job-4|EC-4", CAPS)
        s.unlink()
        r = HS.clean_run(log=lambda *a: None)
        self.assertEqual(r["dropped"], ["job-4|EC-4"])
        self.assertNotIn("job-4|EC-4", queue())

    def test_m4_one_clean_step_at_a_time(self):
        HS._clean_clip = tripwire
        HS.CLEAN_RUN_LOCK.parent.mkdir(parents=True, exist_ok=True)
        with open(HS.CLEAN_RUN_LOCK, "a+b") as h:
            fcntl.flock(h.fileno(), fcntl.LOCK_EX)
            self.assertTrue(HS.clean_run(log=lambda *a: None)["busy"])

    def test_m5_no_captions_no_queue(self):
        HS._clean_clip = tripwire
        s = src("m5.mp4")
        self.assertEqual(HS._clean_cached(s, "job-5|EC-5", []), s)
        self.assertNotIn("job-5|EC-5", queue())


if __name__ == "__main__":
    unittest.main()
