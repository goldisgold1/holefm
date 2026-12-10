"""Observed variables of our own Reels: analyze once per file, flag undeclared changes, owner confirms."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import reel_observation as RO  # noqa: E402


class FakeClient:
    model = "fake-gemini"

    def __init__(self, reply):
        self.reply, self.calls = reply, 0

    def upload_video(self, path):
        return {"uri": "files/x", "mimeType": "video/mp4"}

    def generate(self, parts, json_out=False):
        self.calls += 1
        return json.dumps(self.reply)


def fake_inspect(path, **kw):
    return {"inspection": {"duration_seconds": 12.0, "audio_present": True, "transcription_status": "completed",
                           "storyboard_frames": [{"timestamp": 0.0, "image_ref": "f1.jpg"}],
                           "transcript": [{"start": 0.0, "end": 2.0, "text": "Here you go, sir."}]}}


REPLY = {
    "what_happened": "She hands a courier a note.",
    "observed": {"hook": {"value": "She opens the door holding a bag", "status": "observed", "evidence": ["0.0-1.2s"]},
                 "outfit": {"value": "red dress", "status": "observed", "evidence": ["0-12s"]},
                 "payoff": {"value": "", "status": "bogus"}},
    "tags": {"persona_tags": ["Girl Next Door"], "format_tags": ["Skit"], "suspected_viral_mechanisms": ["Curiosity"]},
    "comparison": {"vs_plan": {"outfit": {"verdict": "changed", "note": "plan: white tee"},
                               "captions": {"verdict": "changed", "note": "boxed captions"},
                               "hook": {"verdict": "same"}},
                   "vs_source": {"payoff": {"verdict": "changed", "note": "different ending"},
                                 "outfit": {"verdict": "changed"}}},
}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        for name, value in (("STORE", self.tmp / "obs.json"), ("LOCK", self.tmp / ".lock"), ("MEDIA", self.tmp / "media")):
            p = mock.patch.object(RO, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.video = self.tmp / "v.mp4"
        self.video.write_bytes(b"fake video bytes")
        plan = {"ec_id": "EC1", "rv_id": "EC1-RV2", "dna": {"hook": "x"}, "declared_changes": ["caption_presentation"],
                "adaptation_mode": "direct_copy", "replace_only": ["identity", "outfit", "setting/background"],
                "source": {"content_id": "ig:SRC"}}
        p = mock.patch.object(RO, "plan_for", return_value=plan)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(RO, "lineage_for", return_value={"test_id": "camp_9", "ec_id": "EC1", "rv_id": "EC1-RV2"})
        p.start()
        self.addCleanup(p.stop)


class Analyze(Base):
    def test_flags_only_undeclared_changes(self):
        client = FakeClient(REPLY)
        rec = RO.analyze(self.video, reel_url="https://www.instagram.com/reel/ABCDE12/", client=client, inspect=fake_inspect)
        codes = {(f["code"], f["field"]) for f in rec["flags"]}
        self.assertIn(("UNDECLARED_CHANGE", "outfit"), codes)           # outfit changed vs plan, not declared
        self.assertNotIn(("UNDECLARED_CHANGE", "captions"), codes)      # captions declared by the RV
        self.assertIn(("SOURCE_FIDELITY_BREAK", "payoff"), codes)       # direct copy must keep the payoff
        self.assertNotIn(("SOURCE_FIDELITY_BREAK", "outfit"), codes)    # outfit may be replaced vs source
        self.assertEqual(rec["observed"]["payoff"]["status"], "not_shown")  # bogus status never passes through
        self.assertEqual(rec["review"]["status"], "ai_draft")
        self.assertEqual(rec["context"]["test_id"], "camp_9")

    def test_same_file_is_analyzed_once(self):
        client = FakeClient(REPLY)
        a = RO.analyze(self.video, reel_url="https://www.instagram.com/reel/ABCDE12/", client=client, inspect=fake_inspect)
        b = RO.analyze(self.video, reel_url="https://www.instagram.com/reel/ZZZZZ99/", client=client, inspect=fake_inspect)
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(client.calls, 1)
        self.assertEqual(RO.get("ZZZZZ99")["id"], a["id"])

    def test_owner_confirm_records_corrections(self):
        RO.analyze(self.video, reel_url="https://www.instagram.com/reel/ABCDE12/", client=FakeClient(REPLY), inspect=fake_inspect)
        rec = RO.confirm("ABCDE12", owner="Vincent", corrections={"outfit": "white tee"})
        self.assertEqual(rec["review"]["status"], "owner_confirmed")
        self.assertEqual(rec["observed"]["outfit"]["value"], "white tee")
        self.assertEqual(rec["review"]["corrections"]["outfit"]["was"], "red dress")
        with self.assertRaises(ValueError):
            RO.confirm("ABCDE12", owner="Vincent", corrections={"nonsense": 1})

    def test_bad_json_is_refused(self):
        class Broken(FakeClient):
            def generate(self, parts, json_out=False):
                return "no json here"
        with self.assertRaises(ValueError):
            RO.analyze(self.video, client=Broken({}), inspect=fake_inspect)
        self.assertEqual(RO.list_records(), [])


class NoBacklog(Base):
    def test_only_reels_since_the_cutoff(self):
        camps = [{"id": "camp_1", "qualification_read": {"rows": [
            {"reel_url": "https://www.instagram.com/reel/OLD0001/", "media_url": "https://x/a.mp4", "published_at": "2026-10-10T10:00:00Z"},
            {"reel_url": "https://www.instagram.com/reel/NEW0001/", "media_url": "https://x/b.mp4", "published_at": "2026-10-20T10:00:00Z"}]}}]
        with mock.patch.object(RO, "_json", side_effect=lambda path, default: camps if "campaigns" in str(path) else default):
            got = RO.pending(10, since="2026-10-19")
        self.assertEqual([RO.shortcode(x["reel_url"]) for x in got], ["NEW0001"])


class OnePerEc(Base):
    def test_one_reel_per_ec_and_stage_gate(self):
        test = {"id": "camp_9", "ofm_stage": "stage_a", "qualification_read": {"rows": [
            {"n": 1, "reel_url": "https://www.instagram.com/reel/AAAA001/", "media_url": "https://x/1", "ec_id": "EC1", "published_at": "2026-10-20T01"},
            {"n": 2, "reel_url": "https://www.instagram.com/reel/AAAA002/", "media_url": "https://x/2", "ec_id": "EC1", "published_at": "2026-10-20T02"},
            {"n": 3, "reel_url": "https://www.instagram.com/reel/AAAA003/", "media_url": "https://x/3", "ec_id": "EC2", "published_at": "2026-10-20T03"},
            {"n": 4, "reel_url": "https://www.instagram.com/reel/AAAA004/", "media_url": "https://x/4", "published_at": "2026-10-20T04"}]}}
        with mock.patch.object(RO, "_test", return_value=test), mock.patch.object(RO, "lineage_for", return_value={}), \
                mock.patch.object(RO, "auto_reads", return_value=False):
            est = RO.estimate_test("camp_9")
            self.assertEqual(est["ecs_to_analyze"], 2)
            self.assertEqual(est["needs_ec_mapping"], [4])
            self.assertEqual(est["estimated_usd_total"], 0.0)      # Stage A reads locally
            test["ofm_stage"] = "production"
            with self.assertRaises(ValueError):
                RO.estimate_test("camp_9")
            self.assertEqual(RO.estimate_test("camp_9", force=True)["test_id"], "camp_9")
        with mock.patch.object(RO, "_test", return_value=test), mock.patch.object(RO, "lineage_for", return_value={}), \
                mock.patch.object(RO, "auto_reads", return_value=True):     # v186: Production reads go to the Analyst
            est = RO.estimate_test("camp_9")
            self.assertEqual((est["stage"], est["estimated_usd_total"]), ("production", 0.0))
            self.assertIn("Grok Analyst", est["reader"])

    def test_reader_by_stage(self):
        # v201: no Codex / Claude / Gemini video reader is left; every stage raises and points at the Grok Analyst
        for stage in ("stage_a", "stage_b"):
            with self.assertRaises(RuntimeError) as cm:
                RO._clients(None, [], stage)
            self.assertIn("Grok Analyst", str(cm.exception))


class Requests(Base):
    def test_queue_respects_approval_and_cap(self):
        est = {"ecs_to_analyze": 2, "estimated_usd_total": 0.13, "stage": "stage_b"}
        with mock.patch.object(RO, "REQUESTS", self.tmp / "req.json"), mock.patch.object(RO, "estimate_test", return_value=est), \
                mock.patch.object(RO, "auto_reads", return_value=False):
            with self.assertRaises(ValueError):
                RO.request_test("camp_9", owner="", approved_usd=1)
            with self.assertRaises(ValueError):
                RO.request_test("camp_9", owner="Vincent", approved_usd=0.05)       # below the estimate
            with self.assertRaises(ValueError):
                RO.request_test("camp_9", owner="Vincent", approved_usd=31)         # above the US$30 cap
            req = RO.request_test("camp_9", owner="Vincent", approved_usd=0.2)
            self.assertEqual(req["status"], "queued")
            with self.assertRaises(ValueError):
                RO.request_test("camp_9", owner="Vincent", approved_usd=0.2)        # one queued request per Test
            with mock.patch.object(RO, "_grok_request", return_value=("done", {"flags": 1})):   # v201: the Grok Analyst is the only reader
                out = RO.run_requests(log=lambda m: None)
            self.assertEqual(out[0]["status"], "done")
            self.assertEqual(RO._requests()["requests"][0]["result"]["flags"], 1)

    def test_grok_backend_hands_reads_to_the_analyst(self):
        est = {"ecs_to_analyze": 1, "estimated_usd_total": 0.0, "stage": "stage_a"}
        with mock.patch.object(RO, "REQUESTS", self.tmp / "req.json"), mock.patch.object(RO, "estimate_test", return_value=est), \
                mock.patch.object(RO, "auto_reads", return_value=True), \
                mock.patch.object(RO, "_grok_request", return_value=("handed_to_analyst", {"card": "wp_x", "reels": 1})) as g, \
                mock.patch.object(RO, "analyze_test", side_effect=AssertionError("no CLI read on the grok backend")):
            RO.request_test("camp_9", owner="Vincent", approved_usd=0)
            out = RO.run_requests(log=lambda m: None)
        self.assertEqual((out[0]["status"], out[0]["card"]), ("handed_to_analyst", "wp_x"))
        g.assert_called_once()


class GrokAnalyst(Base):
    def test_media_link_round_trip(self):
        video = self.tmp / "AAAA001.mp4"
        video.write_bytes(b"0" * 64)
        key = self.tmp / "k"
        key.write_text("a" * 64)
        with mock.patch.object(RO, "LINK_KEY", key), mock.patch.object(RO, "MEDIA", self.tmp), \
                mock.patch.object(RO, "REEL_SOURCES", self.tmp / "none"), mock.patch.object(RO, "media_roots", return_value=[self.tmp]):
            link = RO.media_link("ig:AAAA001")
            tok = link["url"].split("/media/r/", 1)[1]
            self.assertEqual(RO.media_verify(tok), video.resolve())
            self.assertIsNone(RO.media_verify(tok, now=9e12))                  # expired
            self.assertIsNone(RO.media_verify(tok[:-1] + ("A" if tok[-1] != "A" else "B")))
            with self.assertRaises(LookupError):
                RO.media_link("ig:ZZZZ999")

    def test_save_analysis_is_a_draft_and_checked(self):
        base = {"content_id": "ig:AAAA002", "kind": "source_filter", "cluster_fit": {"c2": 70},
                "brand_she_is_not": {"pass": True, "violations": []},
                "us_rubric": {"score": 80, "breakdown": {"language": 24, "cultural_specificity": 20, "non_primitive_hook": 16}},
                "icp_fit": {"pass": True, "why": "ICP-01 desire fits"}, "positioning_fit": {"pass": True, "why": "POS-01 fits"},
                "frames": [{"at": "0.0", "seen": "she opens the door"}],
                "transcript": [{"start": 0.0, "end": 2.0, "text": "Here you go, sir."}]}
        import source_video_fit as SVF   # v201: one read scores EVERY judge cluster
        base["cluster_fit"] = {i: 70 for i in SVF.judge_ids()}
        with mock.patch.object(RO, "find_media", return_value=None):
            rec = RO.save_analysis(base, by="Vincent", request_id="grok-analyst-1")
            self.assertEqual((rec["usable"], rec["model"], rec["filter_checks"]["cluster_fit"]), (False, "grok-analyst (video)", {i: 70 for i in SVF.judge_ids()}))
            RO.save_analysis({**base, "icp_fit": None, "positioning_fit": None}, by="Vincent", request_id="grok-analyst-3")   # noicp-1202: labels optional
            for bad in ({**base, "us_rubric": None}, {**base, "positioning_fit": {"pass": True}},
                        {**base, "hook_structure": {"nope": {}}}, {**base, "kind": "x"}):
                with self.assertRaises(ValueError):
                    RO.save_analysis(bad, by="Vincent", request_id="grok-analyst-2")


class Declared(unittest.TestCase):
    def test_vocabulary(self):
        self.assertIn("caption_style", RO._covered(["caption_presentation"]))
        self.assertIn("setting_background", RO._covered(["setting/background"]))
        self.assertEqual(RO.shortcode("https://www.instagram.com/scarlett/reel/DeFBHXCGB_r"), "DeFBHXCGB_r")


if __name__ == "__main__":
    unittest.main()
