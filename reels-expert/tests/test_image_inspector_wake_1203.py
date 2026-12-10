"""storycar-1203 part 4b: the image Inspector's shadow queue, wakes and answer key. Temp folders only.
  W1 pending: recent image jobs' image_NN.jpg without an Inspector verdict; a verdicted picture and an old job are left out
  W2 wake rows for the Reviewer: one per job (split above PER_WAKE), held under R-LAUNCH-HOLD, held while the switch is off,
     sendable only with the hold off and the switch on
  W3 answer key from Elle's Story decisions: approved PASS, fix FIX, skipped FAIL, her words kept, other kinds left out
  W4 a picture verdict saved through the real verdict tool (temp store) leaves pending
Run: python3 -m unittest tests.test_image_inspector_wake_1203"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="iiw1203_"))
os.environ["II_STATE_DIR"] = str(TMP / "state")
os.environ["II_ARTIFACTS"] = str(TMP / "art")
os.environ["RI_STATE_DIR"] = str(TMP / "state")
(TMP / "state").mkdir()
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import image_inspector as II  # noqa: E402
import reel_inspector as RI  # noqa: E402

HOLD = {"v": None}


def setUpModule():
    II.HOLD_HOOK = lambda: HOLD["v"]
    for job, n, old in (("job-20261202-img-swap-aaa111", 3, False), ("job-20261201-img-swap-bbb222", 12, False),
                        ("job-20261001-img-swap-old000", 2, True), ("job-20261202-stories-week", 2, False),
                        ("job-20261203-ccopy-cc4-abc", 0, False)):
        d = TMP / "art" / job
        d.mkdir(parents=True)
        for i in range(1, n + 1):
            (d / f"image_{i:02d}.jpg").write_bytes(b"x")
        (d / "manifest.json").write_text("{}")
        if "ccopy" in job:
            for i in (1, 2):
                (d / f"slide_{i:02d}.jpg").write_bytes(b"x")
        if old:
            t = time.time() - 40 * 86400
            os.utime(d, (t, t))


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class Queue(unittest.TestCase):
    def test_w1_w4_pending_and_verdict(self):
        p = {x["job"]: x for x in II.pending()}
        self.assertEqual(set(p), {"job-20261202-img-swap-aaa111", "job-20261201-img-swap-bbb222", "job-20261203-ccopy-cc4-abc"})
        self.assertEqual(p["job-20261203-ccopy-cc4-abc"]["items"], ["img:job-20261203-ccopy-cc4-abc:slide_01", "img:job-20261203-ccopy-cc4-abc:slide_02"])
        self.assertEqual(p["job-20261202-img-swap-aaa111"]["images"], ["image_01", "image_02", "image_03"])
        RI.verdict_save(item="img:job-20261202-img-swap-aaa111:image_02", verdict="FIX", lines=["PIC_SKIN"], seconds="-",
                        confidence="high", saw="skin far too white; fix: her skin tone", by="t", request_id="reviewer-img-a2-1")
        p = {x["job"]: x for x in II.pending()}
        self.assertEqual(p["job-20261202-img-swap-aaa111"]["images"], ["image_01", "image_03"])

    def test_w2_wake_rows_held(self):
        HOLD["v"] = "production held until launch (R-LAUNCH-HOLD)"
        rows = II.wake_rows()
        self.assertEqual(len(rows), 4)                       # 2 pictures left + 12 split into 10 + 2 + 1 carousel
        self.assertTrue(all(r["bot"] == "reviewer" and r["held"].startswith("production held") for r in rows))
        HOLD["v"] = None
        self.assertTrue(all("switch" not in r["held"] and "off" in r["held"] for r in II.wake_rows()))
        II.SWITCH.write_text(json.dumps({"wake": True}))
        self.assertTrue(all(not r.get("held") for r in II.wake_rows()))
        II.SWITCH.unlink()


class CarouselGate(unittest.TestCase):
    def test_w5_inspector_replaces_audit_only_when_on(self):
        job = "job-20261203-ccopy-cc9-gate"
        if II.SWITCH.exists():
            II.SWITCH.unlink()
        self.assertIsNone(II.carousel_qa(job, ["slide_01.jpg", "slide_02.jpg"]))          # off = shadow: the Analyst audit gates
        II.SWITCH.write_text(json.dumps({"carousel_gate": True}))
        try:
            self.assertTrue(II.carousel_qa(job, ["slide_01.jpg", "slide_02.jpg"])["EC-1"].startswith("awaiting inspector"))
            for n, v in (("slide_01", "PASS"), ("slide_02", "PASS")):
                RI.verdict_save(item=f"img:{job}:{n}", verdict=v, lines=["OK"], seconds="-", confidence="high", saw="",
                                by="t", request_id=f"reviewer-img-{n}-gate")
            self.assertEqual(II.carousel_qa(job, ["slide_01.jpg", "slide_02.jpg"]), {"EC-1": "approved"})
            RI.verdict_save(item=f"img:{job}:slide_02", verdict="FAIL", lines=["PIC_STORY"], seconds="-", confidence="high",
                            saw="a man in the shot", by="t", request_id="reviewer-img-s2-gate2")
            self.assertEqual(II.carousel_qa(job, ["slide_01.jpg", "slide_02.jpg"]), {"EC-1": "rejected (inspector)"})
        finally:
            II.SWITCH.unlink()


class Key(unittest.TestCase):
    def test_w3_answer_key(self):
        f = TMP / "content_ok.json"
        f.write_text(json.dumps({"items": {
            "story:a": {"kind": "story", "state": "approved", "at": "2026-11-28T08:05:40Z", "both": ["b1"]},
            "story:b": {"kind": "story", "state": "fix", "note": "the colour of pic look so fake", "at": "2026-11-09T05:45:17Z"},
            "story:c": {"kind": "story", "state": "skipped", "note": "scarlett độc thân", "at": "2026-11-13T09:54:21Z"},
            "story:d": {"kind": "story", "state": "waiting"}, "car:e": {"kind": "carousel", "state": "approved"}}}))
        k = {r["file"]: r for r in II.answer_key(f)}
        self.assertEqual({x: k[x]["decision"] for x in k}, {"img:story:a": "PASS", "img:story:b": "FIX", "img:story:c": "FAIL"})
        self.assertEqual(k["img:story:c"]["words"], "scarlett độc thân")


if __name__ == "__main__":
    unittest.main()
