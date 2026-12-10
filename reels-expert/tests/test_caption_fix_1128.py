"""cap1128 (Vincent 2026-11-28: "it need to look at the reels and see if the caption is usable, if its good we keep it if its
caption are errors and shit u have [clean] it"; his choice: "Good: keep. Bad: clean it").
Rules proven here (OCR and inpaint stubbed, every path in a temp folder):
  R1 clean captions -> the Reel is kept as it is (no wipe, no second layer)
  R2 garbled -> wiped with caption-inpaint -> read again none/clean -> the cleaned file replaces the output, Reel kept
  R3 garbled -> the wipe fails or it still reads garbled -> held with a clear reason (never posted), and not re-wiped each run
  R4 none -> unchanged (subtitles as before)
  R5 caption boxes covering most of the frame are never wiped (it would smear the picture)
  R6 rescue: a bridge job blocked on captions with a finished video is judged once: clean -> attached needs_review; garbled ->
     wiped -> attached; failed -> left with the reason. Once per job, capped per run, dry run writes nothing.
Run: python3 tests/test_caption_fix_1128.py"""
import copy
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

TMP = tempfile.mkdtemp(prefix="cap1128_")
os.environ["HF_OUT_DIR"] = TMP
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import caption_fix as CF  # noqa: E402
import autopost as AP  # noqa: E402
import handoff_rescue as HR  # noqa: E402
import higgsfield_step as HS  # noqa: E402

SPOKEN = "hello hello oh thank you sorry hey oh thank you wait come here can i get a hug okay bye".split()
NOW = 1795900000.0


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def _file(name):
    p = Path(TMP) / name
    p.write_bytes(b"video")
    return p


# ---------------------------------------------------------------- R1-R4: the decision
class Decision(unittest.TestCase):
    def fix(self, first, after=None, wipe=None):
        reads = [first] + ([after] if after else [])
        src = _file("r.mp4")
        with mock.patch.object(CF, "read", side_effect=lambda *a, **k: reads.pop(0)) as rd, \
                mock.patch.object(CF, "wipe", return_value=wipe or (None, "stub")) as wp:
            res = CF.fix(src, {"source_url": "https://www.instagram.com/reel/ABCDE12345/"}, SPOKEN, "k")
        return res, src, rd, wp

    def test_r1_clean_is_kept_without_a_wipe(self):
        res, src, _, wp = self.fix(("clean", ["hello", "hey"]))
        self.assertEqual((res["action"], res["path"]), ("keep", src))
        wp.assert_not_called()

    def test_r2_garbled_is_wiped_and_kept(self):
        cleaned = _file("r-clean.mp4")
        res, _, rd, wp = self.fix(("garbled", ["hcllo", "thnak"]), ("none", []), (cleaned, ""))
        self.assertEqual((res["action"], res["path"], res["after"]), ("cleaned", cleaned, "none"))
        wp.assert_called_once()
        self.assertEqual(rd.call_count, 2)          # read again after the wipe

    def test_r3_wipe_failed_is_held_with_reason(self):
        res, _, _, _ = self.fix(("garbled", ["hcllo"]), None, (None, "caption inpaint failed: boom"))
        self.assertEqual(res["action"], "hold")
        self.assertIn("caption inpaint failed", res["why"])

    def test_r3_still_garbled_after_wipe_is_held(self):
        res, _, _, _ = self.fix(("garbled", ["hcllo"]), ("garbled", ["thnak"]), (_file("r2-clean.mp4"), ""))
        self.assertEqual(res["action"], "hold")
        self.assertIn("still", res["why"])

    def test_r4_none_is_unchanged(self):
        res, src, _, wp = self.fix(("none", []))
        self.assertEqual((res["action"], res["path"]), ("keep", src))
        wp.assert_not_called()


class Wipe(unittest.TestCase):
    CARD = {"source_url": "https://www.instagram.com/reel/ABCDE12345/"}

    def test_r5_frame_tall_boxes_are_never_wiped(self):
        with mock.patch.object(HS, "_pack_captions", return_value=[{"y0": 0.0, "y1": 1.0, "start": 0, "end": 2}]), \
                mock.patch.object(HS, "_clean_clip") as cc:
            out, why = CF.wipe(_file("t.mp4"), self.CARD, "k")
        self.assertIsNone(out)
        self.assertIn("frame", why)
        cc.assert_not_called()

    def test_thin_band_is_wiped_through_the_wan_cleaner(self):
        clean = _file("k-clean.mp4")
        with mock.patch.object(HS, "_pack_captions", return_value=[{"y0": 0.75, "y1": 0.80, "start": 0, "end": 2}]), \
                mock.patch.object(HS, "_clean_clip", return_value=clean) as cc:
            out, why = CF.wipe(_file("t2.mp4"), self.CARD, "k")
        self.assertEqual(out, clean)
        cc.assert_called_once()

    def test_inpaint_refusal_is_a_failed_wipe(self):
        with mock.patch.object(HS, "_pack_captions", return_value=[{"y0": 0.75, "y1": 0.80, "start": 0, "end": 2}]), \
                mock.patch.object(HS, "_clean_clip", side_effect=HS.Refused("caption inpaint failed: x")):
            out, why = CF.wipe(_file("t3.mp4"), self.CARD, "k")
        self.assertIsNone(out)
        self.assertIn("inpaint failed", why)


# ---------------------------------------------------------------- R2/R3 on the posting path (autopost.caption)
class Posting(unittest.TestCase):
    def run_caption(self, reads, wipe, log=None):
        log = log if log is not None else {"rvs": {}}
        row = {"ec_id": "EC1", "rv_id": "RV1", "output": "/api/reel-workspace/media/r.mp4"}
        words = {"segments": [{"words": [{"word": w} for w in SPOKEN]}]}
        burned = []

        def fake_run(cmd, **kw):
            opts = json.loads(cmd[-1])
            burned.append(opts["input"])
            Path(opts["transcript_out"]).write_text(json.dumps(words))
            Path(opts["out"]).write_bytes(b"x")
            return mock.Mock(returncode=0, stdout='{"ok": true}', stderr="")
        rw = mock.Mock()
        rw.get_card.return_value = {"variants": [{"id": "RV1", "output": row["output"]}], "source_url": "https://www.instagram.com/reel/ABCDE12345/"}
        rw.media_path.return_value = _file("r.mp4")
        rw.store_local_media.side_effect = lambda p: "/api/reel-workspace/media/" + Path(p).name
        rd = list(reads)
        with mock.patch.dict(sys.modules, {"reel_workspace": rw}), mock.patch.object(AP.subprocess, "run", side_effect=fake_run), \
                mock.patch.object(AP, "OUT", Path(TMP)), mock.patch.object(AP, "ASR_LOCK", Path(TMP) / "asr.lock"), \
                mock.patch.object(AP, "_render_caption_text", side_effect=lambda *a, **k: rd.pop(0)), \
                mock.patch.object(CF, "wipe", return_value=wipe) as wp:
            st = AP.caption(row, {"preset": "clean", "position": 0.68}, log, False)
        return st, log, rw, wp, burned

    def test_r2_garbled_render_is_cleaned_subtitled_and_replaces_the_output(self):
        cleaned = _file("RV1-clean.mp4")
        st, log, rw, wp, burned = self.run_caption([("garbled", ["hcllo"]), ("none", [])], (cleaned, ""))
        self.assertEqual(st, "captioned")
        rw.attach_output.assert_called_once()
        self.assertEqual(burned[-1], str(cleaned))          # her subtitles go on the CLEANED file
        rec = log["rvs"]["RV1"]
        self.assertEqual(rec.get("captions_wiped_from"), "/api/reel-workspace/media/r.mp4")
        self.assertEqual(rec.get("captioned_output"), rw.attach_output.call_args.kwargs["output"])

    def test_r2_garbled_then_clean_after_wipe_keeps_cleaned_file_without_second_layer(self):
        cleaned = _file("RV1b-clean.mp4")
        st, log, rw, wp, burned = self.run_caption([("garbled", ["hcllo"]), ("clean", ["hello", "hey", "thank"])], (cleaned, ""))
        self.assertEqual(st, "captioned")
        self.assertEqual(rw.attach_output.call_args.kwargs["output"], "/api/reel-workspace/media/RV1b-clean.mp4")

    def test_r3_failed_wipe_holds_and_is_not_retried_on_the_same_output(self):
        st, log, rw, wp, _ = self.run_caption([("garbled", ["hcllo", "thnak"])], (None, "caption inpaint failed: boom"))
        self.assertTrue(st.startswith("garbled"), st)
        self.assertIn("inpaint failed", st)
        rw.attach_output.assert_not_called()
        st2, _, _, wp2, burned2 = self.run_caption([], (None, "never called"), log=log)
        self.assertTrue(st2.startswith("garbled"), st2)
        wp2.assert_not_called()
        self.assertEqual(burned2, [])                        # no new subtitle burn, OCR or wipe on the same output

    def test_r1_clean_render_unchanged(self):
        st, log, rw, wp, _ = self.run_caption([("clean", ["hello", "hey", "thank"])], (None, ""))
        self.assertEqual(st, "captioned")
        rw.attach_output.assert_not_called()
        wp.assert_not_called()


# ---------------------------------------------------------------- R6: rescue of bridge jobs blocked on captions
VID = "https://ai.example/bridge/files/k1/EC-A-higgsfield-kling4_0-1.mp4"


def make_db(path, jobs):
    con = sqlite3.connect(path)
    con.executescript("""
    create table handoffs(job_id text, reel text, ec_card text, rv_id text, output_url text, status text, revision text,
      post_url text, request_id text, note text, by text, created_at real, updated_at real);
    create table jobs(job_id text primary key, state text, result text, created_at real, updated_at real);
    create table events(id integer primary key, job_id text, ts real, kind text, data text);
    """)
    for job, ec, details, url in jobs:
        con.execute("insert into jobs values (?,?,?,?,?)", (job, "blocked", json.dumps({"reason": "claude_blocked", "details": details}), NOW - 7200, NOW - 7200))
        con.execute("insert into events(job_id,ts,kind,data) values (?,?,?,?)", (job, NOW, "stage", json.dumps(
            {"stage": "audio", "status": "done", "ec_card": ec, "rv_id": f"{ec}-RV1", "variables": {"spoken_words": " ".join(SPOKEN)}})))
        if url:
            for status in ("done", "rejected"):
                con.execute("insert into events(job_id,ts,kind,data) values (?,?,?,?)", (job, NOW, "stage", json.dumps(
                    {"stage": "video_master", "status": status, "url": url, "ec_card": ec, "rv_id": f"{ec}-RV1"})))
    con.commit()
    con.close()


class FakeRW(types.ModuleType):
    class RevisionConflict(ValueError):
        pass

    def __init__(self, cards):
        super().__init__("reel_workspace")
        self.cards, self.attached = cards, []

    def _read(self):
        return {"cards": copy.deepcopy(self.cards)}

    def get_card(self, ec_id):
        return next((copy.deepcopy(c) for c in self.cards if c["id"] == ec_id), None)

    def store_local_media(self, path):
        return "/api/reel-workspace/media/" + Path(path).name

    def attach_output(self, ec_id, rv_id, *, output, qa_status, expected_revision, actor=""):
        c = next(c for c in self.cards if c["id"] == ec_id)
        if int(c["workspace"]["revision"]) != int(expected_revision):
            raise self.RevisionConflict("EC changed")
        v = next(x for x in c["variants"] if x["id"] == rv_id)
        v.update(output=output, qa_status=qa_status)
        c["workspace"]["revision"] += 1
        self.attached.append((ec_id, rv_id, output, qa_status))


class Rescue(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cap1128r_", dir=TMP))
        db = self.tmp / "q.sqlite"
        make_db(str(db), [("job-a", "EC-A", "copied every caption (\"hello hey\")", VID),
                          ("job-b", "EC-B", "Captions garbled on render", "https://ai.example/bridge/files/k2/EC-B.mp4"),
                          ("job-c", "EC-C", "first frame failed identity", "https://ai.example/bridge/files/k3/EC-C.mp4"),
                          ("job-d", "EC-D", "caption-clean Video 1 missing", None)])
        work = self.tmp / "work"
        for job, name in (("job-a", "EC-A-higgsfield-kling4_0-1.mp4"), ("job-b", "EC-B.mp4"), ("job-c", "EC-C.mp4")):
            (work / job / "output").mkdir(parents=True)
            (work / job / "output" / name).write_bytes(b"video")
        cards = [{"id": ec, "source_url": "https://www.instagram.com/reel/ABCDE12345/", "workspace": {"revision": 3},
                  "variants": [{"id": f"{ec}-RV1", "output": None}]} for ec in ("EC-A", "EC-B", "EC-C", "EC-D")]
        self.rw = FakeRW(cards)
        self.p = [mock.patch.object(HR, "DB", f"file:{db}?mode=ro"), mock.patch.object(HR, "STATE", self.tmp / "st.json"),
                  mock.patch.object(HR, "WORK", work), mock.patch.dict(sys.modules, {"reel_workspace": self.rw})]
        for p in self.p:
            p.start()
        self.verdicts = {"EC-A": "keep", "EC-B": "cleaned"}

    def tearDown(self):
        for p in self.p:
            p.stop()

    def fake_fix(self, src, card, spoken, key, **kw):
        act = self.verdicts.get(card["id"], "hold")
        self.spoken = spoken
        if act == "keep":
            return {"action": "keep", "verdict": "clean", "path": Path(src), "words": ["hello", "hey"]}
        if act == "cleaned":
            out = Path(src).with_name("EC-B-clean.mp4")
            out.write_bytes(b"v")
            return {"action": "cleaned", "verdict": "garbled", "after": "none", "path": out, "words": ["hcllo"]}
        return {"action": "hold", "verdict": "garbled", "why": "caption inpaint failed: boom", "words": ["x"]}

    def go(self, dry=False, cap=None):
        with mock.patch.object(CF, "fix", side_effect=self.fake_fix) as fx:
            if cap:
                with mock.patch.object(HR, "CAPTION_PER_RUN", cap):
                    return HR.captions(HR._load(), dry=dry, now=NOW), fx
            st = HR._load()
            res = HR.captions(st, dry=dry, now=NOW)
            if not dry:
                HR.STATE.write_text(json.dumps(st))
            return res, fx

    def test_r6_clean_attached_as_needs_review_and_garbled_wiped_then_attached(self):
        res, _ = self.go()
        got = {a[0]: (a[2], a[3]) for a in self.rw.attached}
        self.assertEqual(got["EC-A"], (VID, "needs_review"))
        self.assertEqual(got["EC-B"], ("/api/reel-workspace/media/EC-B-clean.mp4", "needs_review"))
        self.assertNotIn("EC-C", got)                     # blocked for something else: not ours
        self.assertNotIn("EC-D", got)                     # no finished video
        self.assertIn("hug", self.spoken)                 # her words come from the audio stage

    def test_r6_failed_wipe_is_left_with_reason(self):
        self.verdicts["EC-B"] = "hold"
        res, _ = self.go()
        self.assertNotIn("EC-B", {a[0] for a in self.rw.attached})
        why = {s["ec"]: s["why"] for s in res["left"]}
        self.assertIn("inpaint failed", why["EC-B"])

    def test_r6_once_per_job(self):
        self.verdicts["EC-B"] = "hold"
        self.go()
        n = len(self.rw.attached)
        res, fx = self.go()
        self.assertEqual(len(self.rw.attached), n)
        fx.assert_not_called()                            # neither the kept, the attached nor the failed one is judged again

    def test_r6_dry_run_writes_nothing_and_never_wipes(self):
        res, fx = self.go(dry=True)
        self.assertEqual(self.rw.attached, [])
        self.assertFalse(HR.STATE.exists())
        self.assertEqual(sorted(a["ec"] for a in res["would"]), ["EC-A", "EC-B"])
        self.assertTrue(all(c.kwargs.get("wipe") is False for c in fx.call_args_list))

    def test_r6_cap_per_run(self):
        res, fx = self.go(cap=1)
        self.assertEqual(fx.call_count, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
