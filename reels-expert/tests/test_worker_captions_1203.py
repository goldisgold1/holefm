"""checklist-1203 captions (Vincent Dec 3 2026: a Higgsfield/Wan render sometimes comes out with burned-in captions despite NO CAPTIONS).
The Reel Worker answers checklist line CAPTIONS in its render self-check (selfcheck.<EC>.json, kind render, "captions": none | usable |
garbled); the Finisher (autopost.caption) follows it. Rules proven here (ASR, OCR, inpaint, render counts and send-back stubbed; temp
folders only):
  W1 usable  -> no caption burn at all (never a second layer); the Reel is marked captioned as it is
  W2 none    -> our captions are burned as today
  W3 garbled -> the free caption wipe, then our captions burned on the WIPED file, which replaces the output
  W4 garbled, wipe fails, under the render cap -> one re-render request (send-back reason text), held; not requested twice
  W5 garbled, wipe fails, cap reached -> parked (held), no request
  W6 a self-check older than the render it would describe is ignored (today's path)
  W7 a verdict recorded on the RV (captions_verdict) wins over the job folder
  W8 the 1080p upscale skips only OUR subtitle copy; a render kept with its own captions (usable) is still upscaled
Run: python3 -m unittest tests.test_worker_captions_1203"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

TMP = tempfile.mkdtemp(prefix="wcap1203_")
os.environ["HF_OUT_DIR"] = TMP
WORK = Path(TMP) / "work"
os.environ["AP_SELFCHECK_DIR"] = str(WORK)
os.environ["RU_STATE_DIR"] = str(Path(TMP) / "ru_state")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import autopost as AP  # noqa: E402
import caption_fix as CF  # noqa: E402
import higgsfield_step as HS  # noqa: E402

SPOKEN = "hello there come here i have a secret for you okay".split()
EC, RV = "EC-DRAFT-ABCDEF1234", "EC-DRAFT-ABCDEF1234-RV1"
OUTPUT = "/api/reel-workspace/media/r.mp4"


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def _file(name):
    p = Path(TMP) / name
    p.write_bytes(b"video")
    return p


def selfcheck(captions, kind="render", age_s=0, job="job-20261203-c5-abcdef1234-rv1"):
    d = WORK / job / "output"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"selfcheck.{EC}.json"
    p.write_text(json.dumps({"kind": kind, "attempt": 1, "items": [], "verdict": "ok", "captions": captions}))
    t = time.time() - age_s
    os.utime(p, (t, t))
    return p


class Finisher(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(WORK, ignore_errors=True)
        WORK.mkdir(parents=True)

    def run_caption(self, variant=None, wipe=(None, "stub"), paid=1, cap=2, sendback=None, log=None, reads=None):
        log = log if log is not None else {"rvs": {}}
        row = {"ec_id": EC, "rv_id": RV, "output": OUTPUT}
        words = {"segments": [{"words": [{"word": w} for w in SPOKEN]}]}
        burned = []

        def fake_run(cmd, **kw):
            opts = json.loads(cmd[-1])
            burned.append(opts["input"])
            Path(opts["transcript_out"]).write_text(json.dumps(words))
            Path(opts["out"]).write_bytes(b"x")
            return mock.Mock(returncode=0, stdout='{"ok": true}', stderr="")
        v = {"id": RV, "output": OUTPUT, **(variant or {})}
        rw = mock.Mock()
        rw.get_card.return_value = {"variants": [v], "source_url": "https://www.instagram.com/reel/ABCDE12345/"}
        rw.media_path.return_value = _file("r.mp4")
        rw.store_local_media.side_effect = lambda p: "/api/reel-workspace/media/" + Path(p).name
        rq = mock.Mock()
        rq.sendback.side_effect = sendback or (lambda *a, **k: {"ok": True, "message": "Sent back."})
        rd = list(reads or [("none", [])])
        with mock.patch.dict(sys.modules, {"reel_workspace": rw, "review_queue": rq}), \
                mock.patch.object(AP.subprocess, "run", side_effect=fake_run), \
                mock.patch.object(AP, "OUT", Path(TMP)), mock.patch.object(AP, "ASR_LOCK", Path(TMP) / "asr.lock"), \
                mock.patch.object(AP, "_render_caption_text", side_effect=lambda *a, **k: rd.pop(0) if rd else ("none", [])) as ocr, \
                mock.patch.object(HS, "paid_renders", return_value=[{}] * paid), mock.patch.object(HS, "render_cap", return_value=cap), \
                mock.patch.object(CF, "wipe", return_value=wipe) as wp:
            st = AP.caption(row, {"preset": "clean", "position": 0.68}, log, False)
        return {"st": st, "log": log, "rw": rw, "wipe": wp, "burned": burned, "rq": rq, "ocr": ocr, "row": row}

    def test_w1_usable_skips_the_burn(self):
        selfcheck("usable")
        r = self.run_caption()
        self.assertEqual(r["st"], "captioned")
        self.assertEqual(r["burned"], [])                       # no second layer, not even a burn to throw away
        rec = r["log"]["rvs"][RV]
        self.assertEqual(rec["captioned_output"], OUTPUT)
        self.assertIn("usable", rec["captions_kept"])
        r["rw"].attach_output.assert_not_called()

    def test_w2_none_burns_ours_as_today(self):
        selfcheck("none")
        r = self.run_caption()
        self.assertEqual(r["st"], "captioned")
        self.assertEqual(len(r["burned"]), 1)
        r["rw"].attach_output.assert_called_once()

    def test_w3_garbled_is_wiped_then_captioned(self):
        selfcheck("garbled")
        cleaned = _file("wiped.mp4")
        r = self.run_caption(wipe=(cleaned, ""))
        self.assertEqual(r["st"], "captioned")
        r["wipe"].assert_called_once()
        self.assertEqual(r["burned"], [str(cleaned)])           # ours burned on the wiped file only
        r["rw"].attach_output.assert_called_once()
        r["rq"].sendback.assert_not_called()

    def test_w4_wipe_failed_under_cap_requests_one_rerender(self):
        selfcheck("garbled")
        log = {"rvs": {}}
        r = self.run_caption(wipe=(None, "caption inpaint failed: x"), paid=1, cap=2, log=log)
        self.assertTrue(r["st"].startswith("garbled"))
        self.assertIn("re-render requested", r["st"])
        r["rq"].sendback.assert_called_once()
        self.assertEqual(r["rq"].sendback.call_args.kwargs.get("reasons"), ["text"])
        self.assertEqual(r["burned"], [])
        r["rw"].attach_output.assert_not_called()
        r2 = self.run_caption(wipe=(None, "caption inpaint failed: x"), log=log)   # the next run: held, no second request
        r2["rq"].sendback.assert_not_called()
        r2["wipe"].assert_not_called()
        self.assertEqual(r2["st"], r["st"])

    def test_w5_wipe_failed_at_cap_parks(self):
        selfcheck("garbled")
        r = self.run_caption(wipe=(None, "caption inpaint failed: x"), paid=2, cap=2)
        self.assertTrue(r["st"].startswith("garbled"))
        self.assertIn("parked", r["st"])
        r["rq"].sendback.assert_not_called()

    def test_w6_stale_selfcheck_is_ignored(self):
        selfcheck("usable", age_s=7200)                        # written 2 h ago, for the render before this one
        from datetime import datetime, timedelta, timezone
        arrived = (datetime.now(timezone.utc) - timedelta(seconds=60)).strftime("%Y-%m-%dT%H:%M:%S+0000")
        later = (datetime.now(timezone.utc) - timedelta(seconds=30)).strftime("%Y-%m-%dT%H:%M:%S+0000")
        hist = [{"output": "https://x/bridge/files/t/old-render.mp4", "replaced_at": arrived},   # the new render came at -60 s
                {"output": "https://x/bridge/files/t/new-render.mp4", "replaced_at": later}]    # then its local copy (r.mp4)
        r = self.run_caption(variant={"output_history": hist})
        self.assertEqual(len(r["burned"]), 1)                   # today's path: burn + read

    def test_w7_rv_field_wins(self):
        selfcheck("garbled")
        r = self.run_caption(variant={"captions_verdict": "usable"})
        self.assertEqual(r["burned"], [])
        self.assertEqual(r["st"], "captioned")

    def test_frame_selfcheck_is_not_a_render_answer(self):
        selfcheck("usable", kind="frame")
        r = self.run_caption()
        self.assertEqual(len(r["burned"]), 1)

    def test_other_rv_job_folder_is_not_read(self):
        selfcheck("usable", job="job-20261203-c5-abcdef1234-rv2")
        r = self.run_caption()
        self.assertEqual(len(r["burned"]), 1)


class Upscale(unittest.TestCase):
    def test_w8_usable_render_is_still_upscaled_our_copy_is_not(self):
        import rv_upscale as RU
        st = Path(os.environ["RU_STATE_DIR"])
        st.mkdir(parents=True, exist_ok=True)
        cands = [{"rv_id": "RVA", "ec_id": "ECA", "output": "/api/reel-workspace/media/a.mp4"},
                 {"rv_id": "RVB", "ec_id": "ECB", "output": "/api/reel-workspace/media/b.mp4"}]
        (st / "autopost.json").write_text(json.dumps({"rvs": {
            "RVA": {"captioned_output": "/api/reel-workspace/media/a.mp4", "captions_kept": "render (worker: usable)"},
            "RVB": {"captioned_output": "/api/reel-workspace/media/b.mp4", "captioned_from": "/api/reel-workspace/media/b0.mp4"}}}))
        with mock.patch.object(RU, "STATE", st), mock.patch.object(RU, "STORE", st / "rv_upscale.json"), \
                mock.patch.object(RU, "LOCK", st / ".rv_upscale.lock"), mock.patch.object(RU, "candidates", return_value=cands):
            out = RU.run(dry=True, log=lambda *a: None)
        self.assertEqual(out["todo"], ["RVA"])


if __name__ == "__main__":
    unittest.main()
