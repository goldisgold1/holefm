"""Regression tests for Inspector post-gate parity, FAIL/FIX routing, cap-safe sendback, and Doctor classification."""
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "core"))

import doctor as DOC
import media_gate as MG
import model_iso as MI
import reel_inspector as RI
import reel_post as RP
import review_queue as RQ


class TestReelPostInspectorGate(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.d = Path(self.td.name)
        self.state = self.d / "state"
        self.state.mkdir()
        (self.state / "upstream.json").write_text(json.dumps({"switches": {"inspector_live": True}}), encoding="utf-8")
        (self.state / "media_gate.json").write_text(json.dumps({"on": True}), encoding="utf-8")

        self.card = {
            "id": "EC-1",
            "variants": [{"id": "EC-1-RV1", "output": "/o/1.mp4", "qa_status": "passed"}],
            "workspace": {"test_assignments": [{"test_id": "camp_1", "profile_id": "p1"}], "revision": 3},
        }
        self.posts = []
        self.review_override = None
        self.publish_override = None
        rw = types.SimpleNamespace(
            _read=lambda: {"cards": [self.card]},
            _publication_index=lambda: {},
            media_path=lambda name: None,
        )
        self.patches = [
            mock.patch.object(RI, "STATE", self.state),
            mock.patch.object(RI, "UPSTREAM_FILE", self.state / "upstream.json"),
            mock.patch.object(RP, "_rw", lambda: rw),
            mock.patch.object(RP, "_read", lambda: {"posts": self.posts}),
            mock.patch.object(RP, "_write", lambda data: self.posts.__setitem__(slice(None), data["posts"])),
            mock.patch.object(RP, "STATE", self.state / "reel_posts.json"),
            mock.patch.object(RP, "_accounts", lambda: {"p1": {"id": "p1", "ig_handle": "h1", "zernio_account_id": "6ac074bc5e8dfee7dca46e28"}}),
            mock.patch.object(RP, "_post_gate", lambda c, r: {"mode": "block", "ok": True, "missing": [], "us_fit": 90, "us_fit_bar": 70, "us_fit_kind": "reel"}),
            mock.patch.object(RP, "source_video_status", lambda rv: {"job_id": "job-1", "source_video": True}),
            mock.patch.object(RP, "_job_lineage", lambda rv: True),
            mock.patch.object(RP, "bank_reel", lambda rv_id, out, work: False),
            mock.patch.object(RP, "_qual_flow_ok", lambda out, work: False),
            mock.patch.object(RP, "review_ok", lambda rv_id, out: self.review_override),
            mock.patch.object(RP, "publish_as_is", lambda rv_id, out: self.publish_override),
            mock.patch.object(RP, "bridge_link", lambda out: {"local": True, "expired": False, "known": True, "link": out, "expires_at": None, "source": "job", "name": "1.mp4"}),
            mock.patch.object(RP, "master_dims", lambda p: (1080, 1920)),
            mock.patch.object(RP, "_probe", lambda url: 200),
            mock.patch.object(MG, "check_output", lambda out, rw, rp: None),
            mock.patch.object(MG, "SW", self.state / "media_gate.json"),
            mock.patch.object(MI, "post_problem", lambda *a, **k: None),
            mock.patch.object(MI, "flag", lambda *a, **k: False),
        ]
        try:
            import rv_upscale as RU
            self.patches.append(mock.patch.object(RU, "note", lambda rv_id, out: None))
        except Exception:
            pass
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.td.cleanup()

    def _save_v(self, verdict: str, lines: list[str], rid: str):
        return RI.verdict_save(
            item="EC-1-RV1",
            verdict=verdict,
            lines=lines,
            seconds="-" if verdict == "PASS" else "2.0-5.0",
            confidence="high",
            saw="face drift on final 3s" if verdict != "PASS" else "clean check",
            by="Reviewer",
            request_id=rid,
            ids=["FACE", "BODY", "CAPTIONS"],
        )

    def test_qa_passed_blocked_when_inspector_fail_or_missing(self):
        c0 = RP.check("EC-1", "EC-1-RV1", "camp_1")
        self.assertFalse(c0["ok"])
        self.assertTrue(any("Awaiting Reel Inspector verdict" in b for b in c0["blockers"]), c0)
        with self.assertRaises(ValueError) as ctx:
            RP.enqueue("EC-1", "EC-1-RV1", caption="hello", request_id="req-test-missing-1", test_id="camp_1", reason="test")
        self.assertIn("Awaiting Reel Inspector verdict", str(ctx.exception))

        self._save_v("FAIL", ["FACE"], "reviewer-EC-1-RV1-1")
        c1 = RP.check("EC-1", "EC-1-RV1", "camp_1")
        self.assertFalse(c1["ok"])
        self.assertTrue(any("Reel Inspector FAIL (FACE)" in b for b in c1["blockers"]), c1)
        with self.assertRaises(ValueError) as ctx2:
            RP.enqueue("EC-1", "EC-1-RV1", caption="hello", request_id="req-test-fail-1", test_id="camp_1", reason="test")
        self.assertIn("Reel Inspector FAIL", str(ctx2.exception))

    def test_qa_passed_allowed_on_inspector_pass_or_human_override(self):
        self._save_v("FAIL", ["FACE"], "reviewer-EC-1-RV1-2")
        self.review_override = {"by": "Elle", "at": "2026-12-09T01:00:00Z"}
        self.assertTrue(RP.check("EC-1", "EC-1-RV1", "camp_1")["ok"])
        self.review_override = None

        self.publish_override = {"by": "Vincent", "at": "2026-12-09T01:05:00Z"}
        self.assertTrue(RP.check("EC-1", "EC-1-RV1", "camp_1")["ok"])
        self.publish_override = None

        self._save_v("PASS", [], "reviewer-EC-1-RV1-3")
        self.assertTrue(RP.check("EC-1", "EC-1-RV1", "camp_1")["ok"])


class TestInspectorRoutingAndCapSafeSendback(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.d = Path(self.td.name)
        (self.d / "upstream.json").write_text(json.dumps({"switches": {"inspector_live": True}}), encoding="utf-8")
        self.item = {
            "rv_id": "EC-R-RV1",
            "ec_id": "EC-R",
            "test_id": "camp_1",
            "tab": "production",
            "lane": "production",
            "output": "/o/r1.mp4",
            "slot": "2026-12-10T14:30:00Z",
            "slot_label": "Thu 09:30 ET",
            "account": "scarlett",
            "fix": {"job_id": "job-r1", "source_url": "https://ig/x", "first_frame": {}, "us_fit": {}},
        }
        self.card = {
            "id": "EC-R",
            "variants": [{"id": "EC-R-RV1", "output": "/o/r1.mp4", "qa_status": "passed"}],
            "workspace": {"test_assignments": [{"test_id": "camp_1", "profile_id": "p1"}]},
        }
        self.ro_resp = {"ok": True, "why": "send-back by Machine reviewer = the OK for one render (Fix 1 of 2)"}
        ro_mod = types.ModuleType("remake_ok")
        ro_mod.sendback_ok = lambda *a, **k: dict(self.ro_resp)
        rw_mod = types.SimpleNamespace(_read=lambda: {"cards": [self.card]})

        self.patches = [
            mock.patch.object(RI, "STATE", self.d),
            mock.patch.object(RI, "UPSTREAM_FILE", self.d / "upstream.json"),
            mock.patch.object(RQ, "STATE", self.d),
            mock.patch.object(RQ, "STORE", self.d / "review_queue.json"),
            mock.patch.object(RQ, "LOG", self.d / "review_log.jsonl"),
            mock.patch.object(RQ, "REDOS_MD", self.d / "review_redos.md"),
            mock.patch.object(RQ, "ONEOFF", self.d / "wake_oneoff.json"),
            mock.patch.object(RQ, "LOCKF", self.d / ".review_queue.lock"),
            mock.patch.object(RQ, "_find", lambda rv, ec="": dict(self.item) if rv == "EC-R-RV1" else None),
            mock.patch.object(RQ, "hold_live", lambda: (True, "test")),
            mock.patch.object(RQ, "_posts_by_rv", lambda: {}),
            mock.patch.object(RQ, "count", lambda: 0),
            mock.patch.object(RQ, "_fix_md_lines", lambda: []),
            mock.patch.object(RP, "publish_as_is", lambda rv_id, out: None),
            mock.patch.dict(sys.modules, {"remake_ok": ro_mod, "reel_workspace": rw_mod}),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.td.cleanup()

    def test_verdict_save_routes_fail_to_review_queue_and_is_idempotent(self):
        res = RI.verdict_save(
            item="EC-R-RV1",
            verdict="FAIL",
            lines=["FACE", "CAPTIONS"],
            seconds="1.0-3.0",
            confidence="high",
            saw="face drift + typo",
            by="Reviewer",
            request_id="reviewer-EC-R-RV1-1",
            ids=["FACE", "CAPTIONS"],
        )
        self.assertTrue(res["saved"])
        self.assertTrue(res["gates_posting"])
        self.assertFalse(res["shadow"])
        self.assertTrue((res.get("routed") or {}).get("ok"), res)

        rq_item = RQ._store()["items"]["EC-R-RV1"]
        self.assertEqual(rq_item["state"], "sent_back")
        self.assertEqual(rq_item["by"], "Machine reviewer")
        self.assertEqual(rq_item["sendbacks"][-1]["reasons"], ["other", "text"])
        oneoff = json.loads((self.d / "wake_oneoff.json").read_text(encoding="utf-8"))["tasks"]
        self.assertEqual(len(oneoff), 1)
        self.assertEqual(oneoff[0]["bot"], "producer")

        again = RI.route_reel_verdict("EC-R-RV1")
        self.assertEqual(again.get("skipped"), "already sent back for this file")

    def test_sendback_does_not_wake_producer_when_render_cap_refuses(self):
        self.ro_resp = {"ok": False, "why": "at the render cap (2 of 2): the remake waits on Vincent's cap card"}
        res = RQ.sendback("Machine reviewer", "EC-R-RV1", "EC-R", reasons=["other"], note="face drift")
        self.assertTrue(res["ok"])
        self.assertTrue(res["plan"]["redo"].startswith("not woken:"), res)
        self.assertEqual(RQ._store()["items"]["EC-R-RV1"]["state"], "sent_back")
        self.assertFalse((self.d / "wake_oneoff.json").exists(), "Producer must NOT be woken when render cap refuses")

    def test_route_never_overwrites_human_decision(self):
        RQ._save(RQ.STORE, {"items": {"EC-R-RV1": {"state": "approved", "by": "Elle", "output": "/o/r1.mp4"}}})
        res = RI.route_reel_verdict("EC-R-RV1", {"item": "EC-R-RV1", "verdict": "FAIL", "lines": ["FACE"], "saw": "drift"})
        self.assertIn("person already decided", res.get("skipped", ""))
        self.assertEqual(RQ._store()["items"]["EC-R-RV1"]["state"], "approved")


class TestDoctorInspectorCauses(unittest.TestCase):
    def test_inspector_and_sendback_causes_do_not_park_on_publisher(self):
        items = [
            {"source": "post", "ref": "RV-FAIL", "bot": "publisher", "age_h": 10, "model": "M1",
             "text": "Reel Inspector FAIL (FACE+CAPTIONS): missing variant face details and burned-in captions"},
            {"source": "post", "ref": "RV-UNSURE", "bot": "publisher", "age_h": 10, "model": "M1",
             "text": "Reel Inspector UNSURE (BODY): awaits Elle/Vincent — borderline bust"},
            {"source": "post", "ref": "RV-WAIT", "bot": "publisher", "age_h": 10, "model": "M1",
             "text": "Awaiting Reel Inspector verdict for RV-WAIT (inspector_live is on)"},
            {"source": "post", "ref": "RV-SB", "bot": "publisher", "age_h": 10, "model": "M1",
             "text": "held: COO review sent it back to the Producer (other)"},
        ]
        grouped = DOC.group(items)
        by_id = {c["id"]: c for c in grouped}
        self.assertNotIn("parked:publisher", by_id)
        self.assertEqual((by_id["inspector_fail"]["owner"], by_id["inspector_fail"]["station"]), ("producer", "review"))
        self.assertEqual((by_id["inspector_unsure"]["owner"], by_id["inspector_unsure"]["station"]), ("Elle", "review"))
        self.assertEqual((by_id["inspector_awaiting"]["owner"], by_id["inspector_awaiting"]["station"]), ("reviewer", "review"))
        self.assertEqual((by_id["review_sendback"]["owner"], by_id["review_sendback"]["station"]), ("producer", "made"))


if __name__ == "__main__":
    unittest.main()
