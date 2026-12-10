"""Task 0.3 (autopilot wiring, Nov 28): the post gate, reel_post.check().

Part 1 (Pin): today's behaviour of every check in check(), one test per row of the check table (notes section 4).
Part 2 (Bypasses): "resend-approved" / "hand-file-approved" lift a blocker only when the words that follow them name Vincent
(owner) or Elle (COO); the media gate fails closed when state/media_gate.json is missing or unreadable (an explicit
{"on": false} stays the owner's off switch).
No network, no live state: every reader check() uses is stubbed.
Run: .venv/bin/python -m unittest tests.test_post_gate_1128
"""
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import reel_post as RP  # noqa: E402
import media_gate as MG  # noqa: E402

ZID = "a" * 24
JOB_OUT = "https://bridge.example/bridge/files/job-20261120-x/out.mp4"


def gate(**kw):
    g = {"mode": RP.POST_GATE_MODE, "ok": True, "audit": True, "us_fit": 80, "us_fit_source": "Grok Analyst pre-publish score",
         "us_fit_kind": "reel", "us_fit_request_id": "r1", "us_fit_bar": RP.US_FIT_BAR, "us_fit_below_bar": False,
         "us_fit_waived": False, "missing": [], "transcript": {"verdict": "match", "similarity": 0.97}, "transcript_flag": False,
         "stitch": {}, "stitch_flag": False, "stitch_fail": False, "transcript_cleared": False}
    g.update(kw)
    g["rule_blockers"] = RP.post_gate_block(g)
    return g


class Base(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.rv = {"id": "EC-1-RV1", "output": JOB_OUT, "qa_status": "passed"}
        self.card = {"id": "EC-1", "variants": [self.rv],
                     "workspace": {"test_assignments": [{"test_id": "camp_1", "profile_id": "p1"}], "revision": 3}}
        self.posts, self.pubs = [], {}
        self.accounts = {"p1": {"id": "p1", "ig_handle": "h1", "zernio_account_id": ZID}}
        self.gate = gate()
        self.svs = {"job_id": "job-20261120-x", "source_video": True}
        self.mg = None
        self.iso = None
        self.bank = False
        self.dims = (1080, 1920)
        sw = self.d / "media_gate.json"
        sw.write_text('{"on": true}', encoding="utf-8")
        self.sw = sw
        rw = types.SimpleNamespace(_read=lambda: {"cards": [self.card]}, _publication_index=lambda: self.pubs,
                                   media_path=lambda name: None)
        self.p = [mock.patch.object(RP, "_rw", lambda: rw),
                  mock.patch.object(RP, "_read", lambda: {"posts": self.posts}),
                  mock.patch.object(RP, "_accounts", lambda: self.accounts),
                  mock.patch.object(RP, "_post_gate", lambda card, rv: dict(self.gate)),
                  mock.patch.object(RP, "source_video_status", lambda rv: self.svs),
                  mock.patch.object(RP, "publish_as_is", lambda rv_id, out: None),
                  mock.patch.object(RP, "review_ok", lambda rv_id, out: None),
                  mock.patch.object(RP, "bank_reel", lambda rv_id, out, work: self.bank),
                  mock.patch.object(RP, "_qual_flow_ok", lambda out, work: False),
                  mock.patch.object(RP, "bridge_link", lambda out: {"local": True, "expired": False, "known": True, "link": out,
                                                                     "expires_at": None, "source": "job", "name": "out.mp4"}),
                  mock.patch.object(RP, "master_dims", lambda p: self.dims),
                  mock.patch.object(RP, "_probe", lambda url: 200),
                  mock.patch.object(MG, "check_output", lambda out, rw, rp: self.mg),
                  mock.patch.object(MG, "SW", sw)]
        import model_iso as MI
        import reel_inspector as RI
        self.p += [mock.patch.object(MI, "post_problem", lambda *a, **k: self.iso),
                   mock.patch.object(MI, "flag", lambda *a, **k: False),
                   mock.patch.object(RI, "inspector_live", lambda *a, **k: False)]
        try:
            import rv_upscale as RU
            self.p.append(mock.patch.object(RU, "note", lambda rv_id, out: None))
        except Exception:  # noqa: BLE001
            pass
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def chk(self, reason="", test_id="camp_1"):
        return RP.check("EC-1", "EC-1-RV1", test_id, reason=reason)

    def has(self, c, text):
        return any(text in b for b in c["blockers"])


class Pin(Base):
    """Today's behaviour (Nov 28), one row of the check table each."""

    def test_clean_reel_passes(self):
        c = self.chk()
        self.assertTrue(c["ok"], c["blockers"])
        self.assertEqual(("camp_1", "p1", ZID), (c["test_id"], c["profile_id"], c["zernio_account_id"]))

    def test_ec_and_rv_must_exist(self):
        self.assertEqual(["EC not found"], RP.check("EC-9", "EC-1-RV1")["blockers"])
        self.assertEqual(["RV does not belong to this EC"], RP.check("EC-1", "EC-1-RV9")["blockers"])

    def test_no_output(self):
        self.rv["output"] = ""
        self.assertTrue(self.has(self.chk(), "no finished video attached"))

    def test_qa_status(self):
        self.rv["qa_status"] = "failed"
        self.assertTrue(self.has(self.chk(), "QA is failed, not passed"))
        self.rv["qa_status"] = "needs_review"
        self.assertTrue(self.has(self.chk(), "QA is needs_review"))
        with mock.patch.object(RP, "review_ok", lambda rv_id, out: {"by": "Elle", "at": "2026-11-28T01:00"}):
            c = self.chk()
        self.assertFalse(self.has(c, "QA is"), "a person's Approve in Review is the look needs_review asks for")
        self.bank = True
        self.rv["qa_status"] = "failed"
        self.assertFalse(self.has(self.chk(), "QA is"), "a proven bank Reel needs no QA look")

    def test_server_job_made_the_file(self):
        self.rv["output"] = "/api/reel-workspace/media/hand.mp4"
        c = self.chk()
        self.assertTrue(self.has(c, "no server job made this file"))
        c = self.chk(reason="hand-file-approved by Vincent")
        self.assertFalse(self.has(c, "no server job made this file"), "the owner's hand-file word with his name lifts it")
        self.rv["output_history"] = [{"output": JOB_OUT}]
        self.assertFalse(self.has(self.chk(), "no server job made this file"), "an earlier job output is lineage")

    def test_media_gate(self):
        self.mg = MG.MSG
        self.assertTrue(self.has(self.chk(), MG.MSG))
        self.mg = None
        self.assertFalse(self.has(self.chk(), "media tool"))

    def test_source_video(self):
        self.svs = {"job_id": "job-20261120-x", "source_video": None}
        self.assertTrue(self.has(self.chk(), "R-SOURCE-VIDEO"))
        with mock.patch.object(RP, "publish_as_is", lambda rv_id, out: {"by": "Vincent", "at": "2026-11-28T01:00"}):
            c = self.chk()
        self.assertFalse(self.has(c, "R-SOURCE-VIDEO"), "R-REMAKE-OK Approve for publish lifts it for this file")

    def test_analyst_us_fit_70(self):
        self.gate = gate(us_fit_kind="source", us_fit=90)
        self.assertTrue(self.has(self.chk(), "no Analyst pre-publish read of this finished Reel"))
        self.gate = gate(us_fit=69)
        self.assertTrue(self.has(self.chk(), "Analyst pre-publish US fit 69 is under 70"))
        self.gate = gate(us_fit=70)
        self.assertTrue(self.chk()["ok"])
        self.gate = gate(us_fit_kind=None, us_fit=None, us_fit_waived=True)
        self.assertFalse(self.has(self.chk(), "R-POST-GATE"), "a person's pick with US cues skips the bar")

    def test_transcript_090(self):
        self.gate = gate(transcript={"verdict": "drift", "similarity": 0.84, "summary": "s"}, transcript_flag=True)
        self.assertTrue(self.has(self.chk(), "transcript match 0.84 is under the 0.9"))
        self.gate = gate(transcript={"verdict": "drift", "similarity": 0.84}, transcript_flag=True, transcript_cleared=True)
        c = self.chk()
        self.assertFalse(self.has(c, "transcript match"), "a newer transcript-ok read clears it")

    def test_stitch_is_a_warning_only(self):
        # launch1202 A08 (Dec 2, Vincent's decision "enforce once the code US read runs"): the gate is in block mode, so a stitch
        # FAIL is a blocker; in warn mode it stays a warning only (the sub-case below)
        self.gate = gate(stitch={"summary": "hard cut at 3.2 s"}, stitch_flag=True, stitch_fail=True)
        c = self.chk()
        self.assertEqual("block", RP.POST_GATE_MODE)
        self.assertFalse(c["ok"])
        self.assertIn("FAIL hard cut at 3.2 s", c["blockers"])
        with mock.patch.object(RP, "POST_GATE_MODE", "warn"):
            self.gate = gate(stitch={"summary": "hard cut at 3.2 s"}, stitch_flag=True, stitch_fail=True)
            c = self.chk()
        self.assertTrue(c["ok"], c["blockers"])
        self.assertIn("FAIL hard cut at 3.2 s", c["warnings"])

    def test_1080p_master(self):
        self.rv["output"] = "/api/reel-workspace/media/x.mp4"
        self.rv["output_history"] = [{"output": JOB_OUT}]
        f = self.d / "x.mp4"
        f.write_bytes(b"0" * 10)
        rw_f = types.SimpleNamespace(_read=lambda: {"cards": [self.card]}, _publication_index=lambda: {}, media_path=lambda n: f)
        with mock.patch.object(RP, "_rw", lambda: rw_f):
            # Upscale ON: requires 1080p master (blocks 720p)
            with mock.patch.object(RP, "_upscale_enabled", lambda: True):
                self.dims = (720, 1280)
                self.assertTrue(self.has(self.chk(), "1080p master: this file is 720x1280"))
                self.dims = (1080, 1920)
                self.assertFalse(self.has(self.chk(), "1080p"))
            # Upscale OFF (Dec 9 2026): 720p + media-tool crop passes; 480p drafts still blocked
            with mock.patch.object(RP, "_upscale_enabled", lambda: False):
                self.dims = (480, 854)
                self.assertTrue(self.has(self.chk(), "720p master: this file is 480x854"))
                self.dims = (712, 1266)
                self.assertFalse(self.has(self.chk(), "720p master"))
                self.dims = (720, 1280)
                self.assertFalse(self.has(self.chk(), "720p master"))
                self.assertFalse(self.has(self.chk(), "1080p"))
        with mock.patch.object(RP, "_rw", lambda: types.SimpleNamespace(_read=lambda: {"cards": [self.card]},
                                                                         _publication_index=lambda: {}, media_path=lambda n: None)):
            self.assertTrue(self.has(self.chk(), "the attached video file is missing on the server"))

    def test_model_isolation(self):
        self.iso = "Scarlett's Reel on Vivian's account"
        self.assertTrue(self.has(self.chk(), "model check: Scarlett's Reel"))

    def test_never_twice(self):
        self.pubs = {"EC-1": [{"rv_id": "EC-1-RV1"}]}
        self.assertTrue(self.has(self.chk(), "this RV is already published"))
        self.pubs = {}
        self.posts = [{"ec_id": "EC-1", "rv_id": "EC-1-RV1", "status": "scheduled", "request_id": "autopost-EC-1-RV1"}]
        self.assertTrue(self.has(self.chk(), "never post twice"))

    def test_cancelled_needs_the_resend_word(self):
        self.posts = [{"ec_id": "EC-1", "rv_id": "EC-1-RV1", "status": "cancelled", "request_id": "autopost-EC-1-RV1"}]
        self.assertTrue(self.has(self.chk(), "this RV's post was cancelled"))
        self.assertFalse(self.has(self.chk(reason="resend-approved (Vincent 2026-11-07 ~20:45 ICT)"), "was cancelled"))
        self.assertFalse(self.has(self.chk(reason="resend-approved: Elle Nov 10 via Rosie"), "was cancelled"))

    def test_cancelled_source_video_remake_from_a_new_job(self):
        self.posts = [{"ec_id": "EC-1", "rv_id": "EC-1-RV1", "status": "cancelled", "request_id": "r1",
                       "held_rule": RP.SOURCE_VIDEO_RULE, "held_job": "job-old"}]
        self.assertFalse(self.has(self.chk(), "was cancelled"), "a remake from a new job re-queues by itself")

    def test_test_assignment_and_account(self):
        self.card["workspace"]["test_assignments"] = []
        self.assertTrue(self.has(self.chk(test_id=""), "the EC is not assigned to a Test"))
        self.card["workspace"]["test_assignments"] = [{"test_id": "camp_1", "profile_id": "p1"}, {"test_id": "camp_2", "profile_id": "p1"}]
        self.assertTrue(self.has(self.chk(test_id=""), "the EC is on several Tests"))
        self.card["workspace"]["test_assignments"] = [{"test_id": "camp_1", "profile_id": "p9"}]
        self.assertTrue(self.has(self.chk(), "not in the account registry"))
        self.card["workspace"]["test_assignments"] = [{"test_id": "camp_1", "profile_id": "p1"}]
        self.accounts["p1"]["archived"] = True
        self.assertTrue(self.has(self.chk(), "the Test's account is archived"))
        self.accounts["p1"] = {"id": "p1", "zernio_account_id": "bad"}
        self.assertTrue(self.has(self.chk(), "no valid Zernio account id"))

    def test_bank_reel_skips_the_analyst_read(self):
        self.bank = True
        self.gate = gate(us_fit_kind=None, us_fit=None)
        c = self.chk()
        self.assertFalse(self.has(c, "no Analyst pre-publish read"), c["blockers"])

    def test_hosted_link(self):
        with mock.patch.object(RP, "bridge_link", lambda out: {"local": False, "known": True, "expired": True, "link": out,
                                                                "expires_at": "x", "source": None, "name": "o"}):
            self.assertTrue(self.has(self.chk(), RP.EXPIRED_MSG))


class Bypasses(Base):
    """New rules (Task 0.3)."""

    def setUp(self):
        super().setUp()
        self.posts = [{"ec_id": "EC-1", "rv_id": "EC-1-RV1", "status": "cancelled", "request_id": "autopost-EC-1-RV1"}]

    def test_resend_word_without_a_person_does_not_lift(self):
        for reason in ("resend-approved", "resend-approved by COS", "resend-approved (Producer redo)",
                       "resend-approved (Review preview of an Approve for publish)"):
            self.assertTrue(self.has(self.chk(reason=reason), "was cancelled"), reason)

    def test_person_named_before_the_word_does_not_count(self):
        reason = "autopost (Vincent 2026-11-06 (PC Claude chat): posting runs by itself) resend-approved (Producer redo)"
        self.assertTrue(self.has(self.chk(reason=reason), "was cancelled"))

    def test_resend_word_naming_vincent_or_elle_lifts(self):
        for reason in ("resend-approved (Vincent 2026-11-07 ~20:45 ICT)", "resend-approved: Elle Nov 10 via Rosie",
                       "resend-approved: COS Nov 10 (cancel and re-post, Elle: keep QB-fa79 and post it)",
                       "autopost (Vincent 2026-11-06) resend-approved (Approve for publish in Review by Elle 2026-11-27T10:00, R-REMAKE-OK)",
                       "autopost (x) resend-approved (COO review release by Elle, R-AUTOPOST send-back hold)",
                       "autopost (x) resend-approved (COO review redo landed, R-AUTOPOST send-back hold)",
                       "resend-approved by Eleanor", "resend-approved by the owner"):
            self.assertFalse(self.has(self.chk(reason=reason), "was cancelled"), reason)

    def test_hand_word_without_a_person_does_not_lift(self):
        self.posts = []
        self.rv["output"] = "/api/reel-workspace/media/hand.mp4"
        for reason in ("hand-file-approved", "hand-file-approved by Producer"):
            self.assertTrue(self.has(self.chk(reason=reason), "no server job made this file"), reason)
        for reason in ("hand-file-approved by Vincent", "hand-file-approved (Elle 2026-11-28)"):
            self.assertFalse(self.has(self.chk(reason=reason), "no server job made this file"), reason)

    def test_blocker_text_says_who_may_lift_it(self):
        c = self.chk(reason="resend-approved")
        b = next(b for b in c["blockers"] if "was cancelled" in b)
        self.assertIn("Vincent or Elle", b)

    def test_media_gate_fails_closed_when_the_switch_file_is_missing(self):
        self.posts = []
        self.sw.unlink()
        c = self.chk()
        self.assertTrue(self.has(c, "media gate"), c["blockers"])
        self.assertFalse(c["ok"])

    def test_media_gate_fails_closed_on_a_half_written_switch_file(self):
        self.posts = []
        self.sw.write_text('{"on": tr', encoding="utf-8")
        self.assertTrue(self.has(self.chk(), "media gate"))

    def test_media_gate_explicit_off_is_still_the_owner_switch(self):
        self.posts = []
        self.sw.write_text('{"on": false}', encoding="utf-8")
        self.assertTrue(self.chk()["ok"])

    def test_media_gate_test_env_still_turns_it_off(self):
        self.posts = []
        self.sw.unlink()
        with mock.patch.dict("os.environ", {"MEDIA_GATE_OFF": "1"}):
            self.assertTrue(self.chk()["ok"])


if __name__ == "__main__":
    unittest.main()
