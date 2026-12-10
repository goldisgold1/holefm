"""v246 tests (task_v246 items 2, 4, 6): transcript-vs-source check in the pre-publish gate, the automatic 1080p upscale, and the jobs/day
cap count in ops_summary. Sandbox: a COPY of core, temp state, fake reel_workspace, hooks instead of Whisper / WaveSpeed / ffprobe, a temp
sqlite queue. Nothing live is read or written; no network.

  /home/admin/reels-expert/.venv/bin/python tests/test_prepub_v246.py <core dir>"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

SRC = Path(sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else "/root/v246/sb/core")
TMP = Path(tempfile.mkdtemp(prefix="v246pp_"))
shutil.copytree(SRC, TMP / "core", symlinks=False, ignore=shutil.ignore_patterns("__pycache__", "*.bak*", "*.before-*"))
for d in ("state", "media", "src", "outputs"):
    (TMP / d).mkdir()
os.environ.update(PT_STATE_DIR=str(TMP / "state"), RU_STATE_DIR=str(TMP / "state"), RU_WORK_DIR=str(TMP / "outputs" / "rv_upscale"),
                  PT_MANIFEST=str(TMP / "src" / "manifest.json"), PT_ASR_LOCK=str(TMP / "nolockdir" / "asr.lock"),
                  OV_QUEUE_DB=str(TMP / "queue.sqlite"))
for k in [m for m in list(sys.modules) if m in ("reel_post", "prepub_transcript", "rv_upscale", "reel_workspace", "ops_view", "wake_events")]:
    sys.modules.pop(k, None)
sys.path[:] = [str(TMP / "core")] + [p for p in sys.path if "reels-expert" not in p]

NOW = datetime.now(timezone.utc)
SRC_TEXT = ("If you want to try and scare me this Halloween, I'm really afraid of forehead kisses and pumpkin patches and movie nights "
            "with lots of cuddles, so good luck if you want to try.")
RV_TEXT = ("If you want to try this Halloween, I am totally afraid of forehead kisses and pumpkin patches movie nights with lots of "
           "flicks. So good luck if you want to try.")


class FakeRW(types.ModuleType):
    class RevisionConflict(Exception):
        pass

    def __init__(self):
        super().__init__("reel_workspace")
        self.cards, self.attached = [], []

    def _read(self):
        return {"cards": self.cards}

    def _publication_index(self):
        return {}

    def get_card(self, ec_id):
        return next(c for c in self.cards if c["id"] == ec_id)

    def media_path(self, name):
        p = TMP / "media" / name
        return p if p.exists() else None

    def store_local_media(self, path):
        name = "a" * 32 + ".mp4"
        shutil.copy(path, TMP / "media" / name)
        return "/api/reel-workspace/media/" + name

    def attach_output(self, ec_id, rv_id, *, output, qa_status, expected_revision, actor="x", **kw):
        c = self.get_card(ec_id)
        v = next(x for x in c["variants"] if x["id"] == rv_id)
        v.setdefault("output_history", []).append({"output": v["output"], "qa_status": v["qa_status"]})
        v.update(output=output, qa_status=qa_status)
        c["workspace"]["revision"] += 1
        self.attached.append((rv_id, output, qa_status, actor))
        return c


RW = FakeRW()
sys.modules["reel_workspace"] = RW
import ops_view as OV  # noqa: E402
import prepub_transcript as PT  # noqa: E402
import reel_post as RP  # noqa: E402
import rv_upscale as RU  # noqa: E402
import wake_events as WE  # noqa: E402

assert str(PT.STORE).startswith(str(TMP)) and str(RU.STORE).startswith(str(TMP)), "sandbox leak"
RP.ROOT = TMP                    # transcript_check reads ROOT/state/prepub_transcript.json
RP._rw = lambda: RW
VID_RV = TMP / "media" / ("b" * 32 + ".mp4")
VID_SRC = TMP / "src" / "source.mp4"
VID_RV.write_bytes(b"rv-720p")
VID_SRC.write_bytes(b"source")
(TMP / "src" / "manifest.json").write_text(json.dumps({"items": {"ig:SRC1": {"path": str(VID_SRC)}}}))
TEXTS = {str(VID_RV): RV_TEXT, str(VID_SRC): SRC_TEXT}
PT.TRANSCRIBE_HOOK = lambda p: TEXTS.get(str(p), "")
OUT1 = "/api/reel-workspace/media/" + VID_RV.name


def card(output=OUT1, qa="needs_review"):
    return {"id": "EC1", "workspace": {"revision": 3}, "source_references": [{"source_reel_id": "ig:SRC1", "role": "primary"}],
            "variants": [{"id": "EC1-RV1", "output": output, "qa_status": qa, "completed_at": NOW.isoformat()}]}


def reset():
    for p in (TMP / "state").iterdir():
        p.unlink()
    RW.cards[:] = [card()]
    RW.attached.clear()
    RP._TXC.clear()


class Compare(unittest.TestCase):
    def test_ec03_lines_are_drift(self):
        r = PT.compare(SRC_TEXT, RV_TEXT)
        self.assertEqual(r["verdict"], "drift")
        self.assertLess(r["similarity"], PT.MATCH_MIN)
        s = PT.summary_line(r)
        self.assertIn("'cuddles' -> 'flicks'", s)
        self.assertIn("'and scare me' dropped", s)

    def test_other_verdicts(self):
        self.assertEqual(PT.compare(SRC_TEXT, SRC_TEXT.upper() + "!")["verdict"], "match")
        self.assertEqual(PT.compare("", RV_TEXT)["verdict"], "no_source_speech")
        self.assertEqual(PT.compare(SRC_TEXT, "uh")["verdict"], "speech_missing")


class Gate(unittest.TestCase):
    def test_unchecked_is_a_flag_never_a_pass(self):
        reset()
        g = RP._post_gate(RW.cards[0], RW.cards[0]["variants"][0])
        self.assertTrue(g["transcript_flag"])
        self.assertEqual(g["transcript"]["verdict"], "not_checked")

    def test_run_flags_drift_in_gate_check_and_wake_note(self):
        reset()
        out = PT.run(log=lambda *_: None)
        self.assertEqual(out["checked"], [{"rv_id": "EC1-RV1", "verdict": "drift", "similarity": out["checked"][0]["similarity"]}])
        self.assertEqual(oct(os.stat(PT.STORE).st_mode & 0o777), "0o644")
        rv = RW.cards[0]["variants"][0]
        g = RP._post_gate(RW.cards[0], rv)
        self.assertTrue(g["transcript_flag"])
        self.assertEqual(g["transcript"]["basis"], "same engine on the source file")
        r = RP.check("EC1", "EC1-RV1")
        # 2026-11-07 (Vincent "Yes, fix all"): drift under 0.90 is an R-POST-GATE blocker in every mode, not a warning
        self.assertTrue(any(b.startswith("R-POST-GATE: transcript match") for b in r["blockers"]), r["blockers"])
        self.assertIn("FLAG spoken lines differ", WE._tx_note({"rv_id": "EC1-RV1", "output": OUT1}))
        self.assertEqual(PT.run(log=lambda *_: None)["checked"], [])          # same output: not re-checked

    def test_match_is_no_flag_and_new_output_rechecks(self):
        reset()
        TEXTS[str(VID_RV)] = SRC_TEXT
        try:
            PT.run(log=lambda *_: None)
            g = RP._post_gate(RW.cards[0], RW.cards[0]["variants"][0])
            self.assertFalse(g["transcript_flag"])
            self.assertEqual(WE._tx_note({"rv_id": "EC1-RV1", "output": OUT1}), "")
            RW.cards[0]["variants"][0]["output"] = OUT1 + "?v=2"
            self.assertTrue(RP._post_gate(RW.cards[0], RW.cards[0]["variants"][0])["transcript_flag"])   # new output = not checked
        finally:
            TEXTS[str(VID_RV)] = RV_TEXT

    def test_block_mode_makes_it_a_blocker(self):
        reset()
        PT.run(log=lambda *_: None)
        RP.POST_GATE_MODE = "block"
        try:
            r = RP.check("EC1", "EC1-RV1")
            self.assertTrue(any(b.startswith("R-POST-GATE: transcript match") for b in r["blockers"]))   # 2026-11-07
        finally:
            RP.POST_GATE_MODE = "warn"

    def test_no_source_file_uses_stored_transcript_or_flags(self):
        reset()
        RW.cards[0]["source_references"] = [{"source_reel_id": "ig:NOFILE", "role": "primary"}]
        PT.run(log=lambda *_: None)
        self.assertEqual(PT.load()["rvs"]["EC1-RV1"]["verdict"], "not_checked")
        (TMP / "state" / "source_video_fit.json").write_text(json.dumps({"records": {"NOFILE": {"transcript": [{"text": SRC_TEXT}]}}}))
        PT.run("EC1-RV1", log=lambda *_: None)
        r = PT.load()["rvs"]["EC1-RV1"]
        self.assertEqual((r["verdict"], r["basis"]), ("drift", "stored Analyst source transcript (no local source file)"))


class Upscale(unittest.TestCase):
    def setUp(self):
        reset()
        self.sizes = {str(VID_RV): (720, 1280, 11.03, True)}

        def probe(p):
            w, h, dur, a = self.sizes.get(str(p), (1080, 1920, 11.0, False))
            return {"width": w, "height": h, "duration": dur, "audio": a}
        RU.PROBE_HOOK = probe

        def up(src):
            p = TMP / "outputs" / "up.raw.mp4"
            p.parent.mkdir(exist_ok=True)
            p.write_bytes(b"up-1080p")
            return p
        RU.UPSCALE_HOOK = up
        RU._mux = lambda video, audio, dest, has: shutil.copy(video, dest)

    def test_720p_rv_is_upscaled_and_reattached_with_same_qa(self):
        out = RU.run(log=lambda *_: None)
        self.assertEqual(out["done"], [{"rv_id": "EC1-RV1", "status": "upscaled"}])
        rv_id, media, qa, actor = RW.attached[0]
        self.assertEqual((rv_id, qa), ("EC1-RV1", "needs_review"))
        self.assertIn("auto-upscale v246", actor)
        rec = RU.load()["rvs"]["EC1-RV1"]
        self.assertEqual((rec["from"], rec["to"]), ("720x1280", "1080x1920"))
        self.assertEqual(oct(os.stat(RU.STORE).st_mode & 0o777), "0o644")
        self.assertEqual(RU.run(log=lambda *_: None)["done"], [])                    # the new output is 1080p: nothing to do
        self.assertIn("auto-upscaled to 1080p", RU.note("EC1-RV1", RW.cards[0]["variants"][0]["output"]))
        r = RP.check("EC1", "EC1-RV1")
        self.assertTrue(any("auto-upscaled to 1080p" in n for n in r.get("notes") or []))

    def test_1080p_failed_disabled_and_daily_max(self):
        self.sizes[str(VID_RV)] = (1080, 1920, 11.0, True)
        RU.run(log=lambda *_: None)
        self.assertEqual(RU.load()["rvs"]["EC1-RV1"]["status"], "already_1080p")
        self.assertEqual(RW.attached, [])
        reset()
        d = RU.load()
        d["config"]["enabled"] = False
        RU._write(d)
        self.assertTrue(RU.run(log=lambda *_: None).get("disabled"))
        reset()
        RW.cards[0]["variants"][0]["qa_status"] = "failed"
        self.assertEqual(RU.run(log=lambda *_: None)["done"], [])                    # a failed QA RV is not upscaled

    def test_bad_upscale_output_is_an_error_with_retry_cap(self):
        self.sizes[str(TMP / "outputs" / "up.raw.mp4")] = (720, 1280, 11.0, False)
        for _ in range(3):
            RU.run(log=lambda *_: None)
        rec = RU.load()["rvs"]["EC1-RV1"]
        self.assertEqual((rec["status"], rec["tries"]), ("error", RU.MAX_TRIES))
        self.assertIn("failed the check", rec["error"])
        self.assertEqual(RW.attached, [])
        r = RP.check("EC1", "EC1-RV1")
        self.assertTrue(any("auto-upscale failed" in w for w in r["warnings"]))


class Caps(unittest.TestCase):
    def test_cap_count_and_breakdown(self):
        db = sqlite3.connect(TMP / "queue.sqlite")
        db.execute("create table if not exists jobs (job_id text, state text, created_at real, payload text)")
        db.execute("delete from jobs")
        day0 = NOW.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        for i, (st, ex) in enumerate([("completed", "grok"), ("cancelled", "grok"), ("failed", "claude")]):
            db.execute("insert into jobs values (?,?,?,?)", (f"j{i}", st, day0 + 60 * (i + 1), json.dumps({"executor": ex, "workstream": "production"})))
        db.execute("insert into jobs values ('old','completed',?, '{}')", (day0 - 60,))
        db.commit()
        db.close()
        import spend_caps as SC
        SC.status = lambda: {"jobs_today": 3, "caps": {"jobs_per_day": 8}, "new_jobs": "allowed"}
        c = OV.job_caps(NOW)
        self.assertEqual((c["jobs_today"], c["jobs_per_day"], len(c["jobs"])), (3, 8, 3))
        self.assertEqual(c["by_executor"], {"grok/production": 2, "claude/production": 1})
        self.assertIn("Higgsfield", c["rule"])
        self.assertIn("00:00 UTC", c["window"])


if __name__ == "__main__":
    try:
        unittest.main(argv=[sys.argv[0], "-v"], exit=False)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
