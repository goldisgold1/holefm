"""workerprompt-1202: the Reel Worker writes the first-frame and the video prompt; the server only checks money, identity, the
source video, no captions and that the checked prompt is the rendered one (Vincent Dec 2: "move the video prompter to the reel worker
itself bruh, so are the first frame prompt"; PC Claude's decision on hard rules, Dec 2).

 W1  switch off (default) = today's server prompt, nothing of the worker path
 W2  no plan = the video row waits (awaiting_worker_plan): no params, no identity links, 0 credits; it carries watch links
 W3  plan, no prompt = waits (awaiting_worker_prompt) with the identity legend to start with
 W4  a free worker prompt (describes outfit, action, camera; no fixed template wording) passes; the row renders its EXACT text,
     prompt_check.sha = sha of that text, sha_required; the smart prompter (Gemini) is never called
 W5  no legend = refused, one try left          W6 no NO-CAPTIONS line = refused       W7 a face/body change = refused
 W8  two failed checks = held (sticky): a later good prompt does not open it; no server template instead
 W9  a ready row whose worker file changed is prepared again (new sha); cutover flips an old server-prompt row
 W10 store: plan, every prompt version and every self-check kept once by sha; file 0644
 W11 first-frame row: waits without a prompt; a good worker prompt opens it with sha_required; legend/no-text failures refused
 W12 bridge attach (dry run): sha_required row refuses no / wrong prompt_sha, takes the right one; rows without it unchanged;
     first_frame the same; hf_jobs shows watch / write / worker_check on a waiting row
 W13 final frame gate (worker mode): its words carry the plan + ACTION CLOTHING question; MISSING or no answer fails; OK passes
 W14 attach_image keeps the attempt's prompt and prompt_sha
Temp state and temp job folders only; stubbed render inputs; no network, no paid call.
Usage (repo root): .venv/bin/python -m unittest tests.test_worker_prompt_1202 -v"""
import contextlib
import hashlib
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

TMP = Path(tempfile.mkdtemp(prefix="workerprompt-"))
WORK = TMP / "work"
os.environ["WP_STATE_DIR"] = str(TMP)
os.environ["WP_WORK_DIR"] = str(WORK)
os.environ["RF_STATE_DIR"] = str(TMP)
os.environ["HF_STATE_DIR"] = str(TMP)
os.environ["RD_STATE_DIR"] = str(TMP)
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core"), str(ROOT / "tests")]
BRIDGE = os.environ.get("WP_BRIDGE_DIR") or "/opt/dot-bridge/bridge"
sys.path.insert(0, BRIDGE)

import test_face_lock_1201 as FL   # noqa: E402  render-step stubs (temp lock pictures, no network)
import higgsfield_step as HS       # noqa: E402
import reel_director as RD         # noqa: E402

REAL = {"legend_check": HS.legend_check, "no_text_check": HS.no_text_check}
READY = "awaiting_higgsfield_generation"
BC = {"id": "BC-01", "name": "Scarlett", "hair": "long honey-brown hair with bangs"}
PLAN = {"start_frame_t": 0.4, "beats": [{"t": "0-3", "what": "she talks to the camera in a grey sweatshirt"},
                                        {"t": "9-12", "what": "she pulls off the light-blue bikini bottom and holds it up"}],
        "depends_on": ["the bikini bottom she takes off", "medium shot", "ending smile"],
        "action_clothing": [{"piece": "light-blue bikini bottom", "action": "removes", "t": 9.4}],
        "lower_body": "light-blue bikini bottom, bare legs", "may_change": ["the top"], "must_stay": ["bathroom", "bikini bottom"]}


def sha16(t):
    return hashlib.sha256(t.encode("utf-8")).hexdigest()[:16]


def worker_video_prompt():
    """A worker-written prompt: the identity legend, then free direction (it describes outfit, action and camera)."""
    return (HS.prompt_template(BC).split("\n\n")[0] + "\n\n"
            "Scarlett replaces the woman in Video 1, same movement, timing and words. Medium shot, the camera stays at chest height. "
            "Switch her top to the white off-shoulder knit in Image 1, but underneath she still wears the light-blue bikini bottom from "
            "Video 1; at 9 s she pulls it off and holds it up, then ends on a smile at the camera.\n"
            'She says: "So pick me, choose me, love me." Lip sync.\n'
            "Her face and long honey-brown hair with bangs stay exactly as in Images 2, 3 and 4 in every frame.\n"
            "No subtitles, no on-screen text, no captions anywhere in the video; clean frame.")


def write(job, ec, kind, text):
    names = {"plan": f"plan.{ec}.json", "frame": f"frame_prompt.{ec}.txt", "video": f"video_prompt.{ec}.txt",
             "selfcheck": f"selfcheck.{ec}.json"}
    p = WORK / job / "output" / names[kind]
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text if isinstance(text, str) else json.dumps(text), encoding="utf-8")


def never_call(*a, **k):
    raise AssertionError("the smart prompter (Gemini) must not be called in worker mode")


class _Base(FL._HiggsfieldStubs, unittest.TestCase):
    def setUp(self):
        import worker_prompt as WP
        self.WP = WP
        FL.make_lock()
        FL.install_cards(self)
        self.stub_higgsfield()
        for name, fn in REAL.items():   # the real identity / no-captions checks on the worker path
            p = mock.patch.object(HS, name, fn)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(HS, "brand_core", lambda m=None: dict(BC))
        p.start()
        self.addCleanup(p.stop)
        WP.STORE.unlink(missing_ok=True)
        import shutil
        shutil.rmtree(WORK, ignore_errors=True)
        RD.CALL_HOOK = never_call
        self.addCleanup(setattr, RD, "CALL_HOOK", None)
        self.cfg = dict(HS.DEFAULTS, owner_ok_gate=False, director=True)

    def switch(self, val=True):
        d = self.WP.load()
        d["config"]["on"] = val
        self.WP._save(d)

    def prepare(self):
        return HS.prepare(self.job, {"ec_id": "EC-1"}, self.cfg, {}, True, log=lambda *a: None)


class VideoRow(_Base):
    def test_w1_switch_off_is_todays_path(self):
        self.assertFalse(self.WP.on())
        self.cfg["director"] = False
        with mock.patch.object(HS, "legend_check", lambda *a, **k: None), \
             mock.patch.object(HS, "no_text_check", lambda *a, **k: None):   # the stub server prompt is not a real one (FL's own stubs)
            r = self.prepare()
        self.assertEqual(r["status"], READY, r.get("message"))
        self.assertIn("SERVER PROMPT", r["prompt"])
        self.assertNotEqual((r.get("prompt_check") or {}).get("by"), "worker")

    def test_w2_no_plan_waits_with_watch_links(self):
        self.switch()
        r = self.prepare()
        self.assertEqual(r["status"], "awaiting_worker_plan", r.get("message"))
        self.assertNotIn("params", r)
        self.assertNotIn("links", r)
        self.assertIn("source_clip", r["watch"])
        self.assertIn("first_frame", r["watch"])

    def test_w3_plan_no_prompt_waits_with_legend(self):
        self.switch()
        write("J1", "EC-1", "plan", PLAN)
        r = self.prepare()
        self.assertEqual(r["status"], "awaiting_worker_prompt", r.get("message"))
        self.assertTrue(r["write"]["legend"].startswith("Image 1 = APPROVED FIRST FRAME"))
        self.assertEqual(r["write"]["file"], "video_prompt.EC-1.txt")
        self.assertNotIn("params", r)

    def test_w4_free_worker_prompt_renders_exactly(self):
        self.switch()
        write("J1", "EC-1", "plan", PLAN)
        p = worker_video_prompt()
        self.assertTrue(HS.take_check(p) or True)   # it would fail the old take rule ("camera stays", outfit words): not used here
        write("J1", "EC-1", "video", p)
        r = self.prepare()
        self.assertEqual(r["status"], READY, r.get("message"))
        self.assertEqual(r["prompt"], p)
        self.assertEqual(r["params"]["prompt"], p)
        self.assertEqual(r["prompt_check"]["sha"], sha16(p))
        self.assertTrue(r["prompt_check"]["sha_required"])
        self.assertEqual(r["prompt_check"]["by"], "worker")
        self.assertIn("prompt_sha=" + sha16(p), r["how"])

    def test_w5_no_legend_refused(self):
        self.switch()
        write("J1", "EC-1", "plan", PLAN)
        write("J1", "EC-1", "video", worker_video_prompt().split("\n\n", 1)[1])
        r = self.prepare()
        self.assertEqual(r["status"], "awaiting_worker_prompt")
        self.assertIn("legend", r["worker_check"]["why"])
        self.assertEqual(r["worker_check"]["tries_left"], 1)
        self.assertNotIn("params", r)

    def test_w6b_asking_for_caption_text_refused(self):   # the no-text line present, but a sentence asks for a caption
        self.switch()
        write("J1", "EC-1", "plan", PLAN)
        p = worker_video_prompt().replace("Lip sync.", 'Lip sync. Add a caption at the top that says "pick me".')
        write("J1", "EC-1", "video", p)
        r = self.prepare()
        self.assertEqual(r["status"], "awaiting_worker_prompt", r.get("message"))
        self.assertIn("on-screen text", r["worker_check"]["why"])
        self.assertIsNone(self.WP.caption_check("Video 1 has captions burned into the picture. Do not copy them: they are not part of the video."))

    def test_w6_no_captions_line_refused(self):
        self.switch()
        write("J1", "EC-1", "plan", PLAN)
        write("J1", "EC-1", "video", worker_video_prompt().replace(
            "No subtitles, no on-screen text, no captions anywhere in the video; clean frame.", "Add a caption: pick me."))
        r = self.prepare()
        self.assertEqual(r["status"], "awaiting_worker_prompt")
        self.assertIn("No subtitles", r["worker_check"]["why"])

    def test_w7_body_change_refused(self):
        self.switch()
        write("J1", "EC-1", "plan", PLAN)
        write("J1", "EC-1", "video", worker_video_prompt() + "\nMake her breasts bigger than in Image 1.")
        r = self.prepare()
        self.assertEqual(r["status"], "awaiting_worker_prompt")
        self.assertIn("face or body", r["worker_check"]["why"])

    def test_w8_two_fails_hold_sticky(self):
        self.switch()
        write("J1", "EC-1", "plan", PLAN)
        write("J1", "EC-1", "video", "no legend at all, try one")
        self.assertEqual(self.prepare()["status"], "awaiting_worker_prompt")
        write("J1", "EC-1", "video", "no legend at all, try two")
        r = self.prepare()
        self.assertEqual(r["status"], "held_worker_prompt", r.get("message"))
        self.assertIn("HELD", r["message"])
        write("J1", "EC-1", "video", worker_video_prompt())
        r = self.prepare()
        self.assertEqual(r["status"], "held_worker_prompt")
        self.assertNotIn("params", r)

    def test_w9_changed_file_and_cutover_reprepare(self):
        self.switch()
        write("J1", "EC-1", "plan", PLAN)
        write("J1", "EC-1", "video", worker_video_prompt())
        r = self.prepare()
        self.assertFalse(self.WP.changed(r))
        write("J1", "EC-1", "video", worker_video_prompt() + "\nShe winks at the end.")
        self.assertTrue(self.WP.changed(r))
        r2 = self.prepare()
        self.assertEqual(r2["status"], READY)
        self.assertNotEqual(r2["prompt_check"]["sha"], r["prompt_check"]["sha"])
        self.assertTrue(self.WP.changed({"prompt_check": {"ok": True, "sha": "abc", "by": "server"}, "job_id": "J1", "ec_id": "EC-1"}))
        self.switch(False)
        self.assertTrue(self.WP.changed(r2))

    def test_w10_store_keeps_everything_by_sha(self):
        self.switch()
        write("J1", "EC-1", "plan", PLAN)
        write("J1", "EC-1", "video", "bad one")
        self.prepare()
        write("J1", "EC-1", "video", worker_video_prompt())
        write("J1", "EC-1", "selfcheck", {"kind": "frame", "verdict": "pass", "items": [{"item": "bikini bottom", "seen": "yes", "ok": True}]})
        self.prepare()
        self.prepare()
        d = json.loads(self.WP.STORE.read_text())
        r = d["reels"]["J1|EC-1"]
        self.assertEqual(len(r["plans"]), 1)
        self.assertEqual([s["ok"] for s in r["video"]], [False, True])
        self.assertEqual(len(r["selfchecks"]), 1)
        self.assertIn(sha16(worker_video_prompt()), d["prompts"])
        self.assertEqual(oct(self.WP.STORE.stat().st_mode & 0o777), "0o644")


class FrameRow(_Base):
    def frame_rec(self):
        import reel_factory as RF
        refs = [{"n": 1, "role": "frame", "what": "the Producer-picked source frame"}, {"n": 2, "role": "face_close", "what": "her face"},
                {"n": 3, "role": "identity", "what": "her identity photo"},
                {"n": 4, "role": "outfit", "what": "the outfit: White off-shoulder knit TOP only"}]
        rec = {"key": "J1|EC-1|ff", "step": "first_frame", "job_id": "J1", "ec_id": "EC-1", "audit_id": "A1", "attempt": 1,
               "status": READY, "refs": refs, "links": {"1_frame": "https://media.test/f.jpg", "2_face_close": "https://media.test/c.jpg"},
               "prompt": "SERVER FRAME PROMPT", "params": {"prompt": "SERVER FRAME PROMPT"}, "how": "attach"}
        return RF, rec

    def good(self, refs):
        return ("\n".join(self.WP.frame_legend(refs, BC)) + "\n"
                "Replace the woman in Image 1 with Scarlett (Images 2 and 3). Keep the bathroom, her standing pose and the framing. "
                "Dress her in the white off-shoulder knit top from Image 4; below it she wears the light-blue bikini bottom from Image 1, "
                "bare legs, no jeans or shorts. Neutral face, lips closed.\n" + self.WP.NO_TEXT_IMAGE)

    def test_w11_frame_row(self):
        RF, rec = self.frame_rec()
        au = {"audit_id": "A1", "ec_id": "EC-1", "job_id": "J1", "skill_flow": True}
        self.assertEqual(RF._worker_frame(dict(rec), au)["prompt"], "SERVER FRAME PROMPT")   # switch off: unchanged
        self.switch()
        write("J1", "EC-1", "plan", PLAN)
        r = RF._worker_frame(dict(rec, params=dict(rec["params"])), au)
        self.assertEqual(r["status"], "awaiting_worker_prompt", r.get("message"))
        self.assertNotIn("params", r)
        self.assertNotIn("links", r)
        self.assertIn("IDENTITY", r["write"]["legend"])
        write("J1", "EC-1", "frame", self.good(rec["refs"]).replace(self.WP.NO_TEXT_IMAGE, ""))
        r = RF._worker_frame(dict(rec, params=dict(rec["params"])), au)
        self.assertIn("No captions", r["worker_check"]["why"])
        g = self.good(rec["refs"])
        write("J1", "EC-1", "frame", g)
        r = RF._worker_frame(dict(rec, params=dict(rec["params"])), au)
        self.assertEqual(r["status"], READY, r.get("message"))
        self.assertEqual(r["prompt"], g)
        self.assertEqual(r["params"]["prompt"], g)
        self.assertEqual(r["prompt_check"], {"ok": True, "sha": sha16(g), "by": "worker", "sha_required": True,
                                             "plan_sha": r["prompt_check"]["plan_sha"]})

    def test_w11b_frame_legend_must_match(self):
        RF, rec = self.frame_rec()
        self.switch()
        write("J1", "EC-1", "plan", PLAN)
        write("J1", "EC-1", "frame", self.good(rec["refs"]).replace("SCARLETT IDENTITY", "Scarlett ref"))
        r = RF._worker_frame(dict(rec, params=dict(rec["params"])), {"audit_id": "A1", "ec_id": "EC-1", "job_id": "J1", "skill_flow": True})
        self.assertEqual(r["status"], "awaiting_worker_prompt")
        self.assertIn("legend", r["worker_check"]["why"])


class BridgeAttach(unittest.TestCase):
    def hub(self, rec, step="video"):
        import grok_hub as G
        key = "job-x|EC-1" + ("|ff" if step == "first_frame" else "")
        old = (G.hf_snapshot, G.hf_ledger, G.USR_GATE)
        G.hf_snapshot = lambda path=None: {"records": {key: rec}, "config": {"aspect_ratio": "9:16", "image_models": ["nano_banana_2_1"]}}
        G.hf_ledger, G.USR_GATE = (lambda path=None: []), "/nonexistent"
        self.addCleanup(lambda: (setattr(G, "hf_snapshot", old[0]), setattr(G, "hf_ledger", old[1]), setattr(G, "USR_GATE", old[2])))
        h = G.GrokHub.__new__(G.GrokHub)
        h._live = lambda *a, **k: (_ for _ in ()).throw(ValueError("test"))
        h.svc = types.SimpleNamespace(broker=types.SimpleNamespace(job=lambda j: {"payload": {}}))
        return h

    def video_rec(self, required=True):
        pc = {"ok": True, "images": 4, "sha": "1393d2c13cfe6a4c"}
        if required:
            pc.update(by="worker", sha_required=True)
        return {"rv_id": "EC-1-RV1", "status": READY, "model": "wan3_0", "resolution": "720p", "duration": 15, "source": {"duration_s": 15.0},
                "prompt_check": pc, "gates": "gates-20261107", "paid_renders": 0, "render_cap": 2}

    BODY = {"ec_id": "EC-1", "higgsfield_job_id": "abcd-1234", "output_url": "https://x/y.mp4", "model": "wan3_0",
            "resolution": "720p", "duration": 15, "credits_used": 45, "dry_run": True, "source_video": "med-123456"}

    def test_w12_video_attach_needs_the_checked_sha(self):
        h = self.hub(self.video_rec())
        self.assertEqual(h.hf_attach("job-x", dict(self.BODY, note="images=4"))[0], 409)
        self.assertEqual(h.hf_attach("job-x", dict(self.BODY, note="images=4 prompt_sha=ffffffffffffffff"))[0], 409)
        code, out = h.hf_attach("job-x", dict(self.BODY, note="images=4 prompt_sha=1393d2c13cfe6a4c"))
        self.assertEqual(code, 200, out)
        self.assertEqual(out["ledger_preview"]["prompt_sha"], "1393d2c13cfe6a4c")

    def test_w12b_rows_without_the_flag_unchanged(self):
        h = self.hub(self.video_rec(required=False))
        self.assertEqual(h.hf_attach("job-x", dict(self.BODY, note="images=4"))[0], 200)

    def test_w12c_first_frame_attach_needs_the_checked_sha(self):
        rec = {"status": READY, "step": "first_frame", "model": "nano_banana_2_1", "audit_id": "A1", "attempt": 1,
               "prompt_check": {"ok": True, "sha": "aaaabbbbccccdddd", "by": "worker", "sha_required": True}}
        h = self.hub(rec, step="first_frame")
        body = {"ec_id": "EC-1", "higgsfield_job_id": "img-1234", "output_url": "https://x/f.png", "model": "nano_banana_2_1",
                "credits_used": 2, "dry_run": True, "step": "first_frame"}
        self.assertEqual(h.hf_attach("job-x", dict(body, note=""))[0], 409)
        code, out = h.hf_attach("job-x", dict(body, note="prompt_sha=aaaabbbbccccdddd"))
        self.assertEqual(code, 200, out)
        self.assertEqual(out["ledger_preview"]["prompt_sha"], "aaaabbbbccccdddd")

    def test_w12d_jobs_list_shows_the_worker_fields(self):
        rec = {"job_id": "job-x", "ec_id": "EC-1", "status": "awaiting_worker_prompt", "message": "write it",
               "watch": {"source_clip": "https://media.test/c.mp4"}, "write": {"file": "video_prompt.EC-1.txt", "legend": "Image 1 = ..."},
               "worker_check": {"status": "missing"}, "prepared_at": "2026-12-02T10:00:00Z"}
        h = self.hub(rec)
        code, out = h.hf_jobs({"job_id": "job-x"})
        row = out["jobs"][0]
        self.assertEqual(row["watch"], rec["watch"])
        self.assertEqual(row["write"]["file"], "video_prompt.EC-1.txt")
        self.assertEqual(row["worker_check"]["status"], "missing")


class FinalGate(_Base):
    def au(self, feedback):
        return {"audit_id": "A1", "ec_id": "EC-1", "job_id": "J1", "status": "awaiting_score", "final_attempt": 2, "skill_flow": True,
                "attempts": [{"n": 2, "image": "/x.png", "score": 82, "feedback": feedback, "must_keep_missing": []}], "flags": []}

    def run_final(self, au):
        import usr_frame as UF
        d = {"log": [], "config": {}}
        with mock.patch.object(UF, "config", lambda d=None: {"face_check": False}), \
             mock.patch.object(UF, "_resolve", lambda a, st, flag, why, d: a.update(status=st, why=why)):
            UF._final_maybe(au, d)
        return au

    def test_w13_final_words_and_verdicts(self):
        import usr_frame as UF
        self.assertNotIn("ACTION CLOTHING", UF._final_next_for(self.au("")))   # off: unchanged words
        self.switch()
        write("J1", "EC-1", "plan", PLAN)
        self.WP.state("J1", "EC-1", "frame", bc=BC, refs=[])   # stores the plan
        w = UF._final_next_for(self.au(""))
        self.assertIn("ACTION CLOTHING", w)
        self.assertIn("light-blue bikini bottom", w)
        self.assertEqual(self.run_final(self.au("PASS: bathroom kept, jeans"))["status"], "flagged")
        self.assertEqual(self.run_final(self.au("ACTION CLOTHING: MISSING bikini bottom (jeans cover it)"))["status"], "flagged")
        self.assertEqual(self.run_final(self.au("ACTION CLOTHING: OK. PASS: bathroom kept"))["status"], "pass")
        self.assertEqual(UF._pick_next(), self.WP.PICK_NEXT)


class AttemptPrompt(_Base):
    def test_w15_ingest_hands_the_prompt_sha_to_the_attempt(self):
        import reel_factory as RF
        import usr_frame as UF
        seen = {}

        def fake_attach(audit_id, path, *, model="", higgsfield_job_id="", credits=None, picks=None, prompt_sha="", log=print):
            seen["prompt_sha"] = prompt_sha
            return {}
        row = {"step": "first_frame", "kind": "attached", "audit_id": "A1", "higgsfield_job_id": "img-9",
               "prompt_sha": "aaaabbbbccccdddd", "output": {"path": "/x.png"}}
        with mock.patch.object(UF, "attach_image", fake_attach), mock.patch.object(HS, "_ledger", lambda: [row]):
            RF.ingest(log=lambda *a: None)
        self.assertEqual(seen.get("prompt_sha"), "aaaabbbbccccdddd")

    def test_w14_attempt_keeps_prompt_and_sha(self):
        import usr_frame as UF
        sha = self.WP.remember("FRAME PROMPT WORDS", "frame", "J1|EC-1", "worker")
        att = {}
        UF._attempt_prompt(att, sha)
        self.assertEqual(att, {"prompt_sha": sha, "prompt": "FRAME PROMPT WORDS"})


if __name__ == "__main__":
    unittest.main()
