"""fa2-1129 P1: POST /api/factory/attach maps the job's Reel id to the card's own version id BEFORE the model / engine check, and
never to another card or another version. Measured Nov 29: 13 bridge jobs (36 events in 30 days) failed with "RV does not belong to
this EC": 12 named "RV1" while the card says "{EC}-RV1", 1 named "{EC}-RV1" while the card says "RV1". "NEW-RV<n>" is the template
placeholder core/rv_rename renames on the card; the rename record says which version it became.
Stubs only (reel_workspace and engine_rule calls are recorded, nothing is written). Every older guard stays (video file, model /
engine check, Test assign first).
Run (as root: dashboard/app.py reads the root-only .env): .venv/bin/python tests/test_factory_attach_rv_ids_1129.py"""
import copy
import json
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
from dashboard import app  # noqa: E402
import reel_workspace as RW  # noqa: E402
import engine_rule as ER  # noqa: E402
import rv_resolve as RVR  # noqa: E402

EC = "EC-DRAFT-AAAAAAAAAA"
VID = "/api/reel-workspace/media/9124a013541cbc01f8099b7056505f21.mp4"


class AttachMapsReelIds(unittest.TestCase):
    def setUp(self):
        self.calls, self.seen, self.problem = [], [], None
        self.cards = [{"id": EC, "workspace": {"revision": 3, "test_assignments": [], "history": []},
                       "variants": [{"id": f"{EC}-RV1"}]},
                      {"id": "EC-DRAFT-BBBBBBBBBB", "workspace": {"revision": 1}, "variants": [{"id": "EC-DRAFT-BBBBBBBBBB-RV1"}]}]

        def fp(ec, rv, **k):
            self.seen.append((ec, rv))
            return self.problem
        self.p = [mock.patch.object(app, "_DASH_PASS", ""),
                  mock.patch.object(RW, "_read", lambda: {"cards": copy.deepcopy(self.cards)}),
                  mock.patch.object(RW, "assign_test", lambda *a, **k: self.calls.append(("assign", a, k)) or self.cards[0]),
                  mock.patch.object(RW, "attach_output", lambda *a, **k: self.calls.append(("attach", a, k)) or self.cards[0]),
                  mock.patch.object(ER, "factory_problem", fp),
                  mock.patch.object(RVR, "load_log", lambda path: [])]
        for x in self.p:
            x.start()
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        for x in reversed(self.p):
            x.stop()

    def post(self, rv, ec=EC, test=""):
        body = {"ec_id": ec, "rv_id": rv, "output": VID, "test_id": test}
        req = urllib.request.Request(f"http://127.0.0.1:{self.srv.server_address[1]}/api/factory/attach",
                                     data=json.dumps(body).encode(), method="POST", headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"null")

    def attached_rv(self):
        at = [c for c in self.calls if c[0] == "attach"]
        self.assertEqual(len(at), 1, self.calls)
        return at[0][1][1]

    def test_bare_id_maps_to_the_cards_version_before_the_model_check(self):
        code, d = self.post("RV1")
        self.assertEqual(code, 200, d)
        self.assertEqual(self.attached_rv(), f"{EC}-RV1")
        self.assertEqual(self.seen, [(EC, f"{EC}-RV1")])          # the model / engine check saw the real version
        self.assertEqual(d["rv_id"], f"{EC}-RV1")
        self.assertEqual(self.calls[0][2]["qa_status"], "passed")  # the bridge's own attach: the job's QA (owner 2026-10-22)

    def test_full_id_unchanged(self):
        code, d = self.post(f"{EC}-RV1")
        self.assertEqual(code, 200, d)
        self.assertEqual(self.attached_rv(), f"{EC}-RV1")

    def test_full_id_of_this_card_maps_to_a_bare_version(self):
        self.cards[0]["variants"] = [{"id": "RV1"}]
        code, d = self.post(f"{EC}-RV1")
        self.assertEqual(code, 200, d)
        self.assertEqual(self.attached_rv(), "RV1")

    def test_id_of_another_card_is_refused(self):
        code, d = self.post("EC-DRAFT-BBBBBBBBBB-RV1")
        self.assertEqual(code, 400, d)
        self.assertIn("another card", d["error"])
        self.assertEqual(self.calls, [])

    def test_ambiguous_bare_id_is_refused(self):
        self.cards[0]["variants"] = [{"id": f"{EC}-RV1"}, {"id": "NEW-RV1"}]
        code, d = self.post("RV1")
        self.assertEqual(code, 400, d)
        self.assertIn("not clear", d["error"])
        self.assertEqual(self.calls, [])

    def test_bare_id_with_no_matching_version_goes_on_as_today(self):
        self.cards[0]["variants"] = [{"id": f"{EC}-RV2"}]
        code, d = self.post("RV1")
        self.assertEqual(code, 200, d)                             # stub attach; the real attach_output says "RV does not belong"
        self.assertEqual(self.attached_rv(), "RV1")                # never another version (RV2)

    def test_placeholder_follows_the_rename_record(self):
        self.cards[0]["workspace"]["history"] = [{"event": "rv_renamed", "from": "NEW-RV1", "to": f"{EC}-RV1",
                                                  "actor": "rv1128 placeholder id sweep (core/rv_rename)"}]
        code, d = self.post("NEW-RV1")
        self.assertEqual(code, 200, d)
        self.assertEqual(self.attached_rv(), f"{EC}-RV1")
        self.assertEqual(self.seen, [(EC, f"{EC}-RV1")])

    def test_placeholder_still_on_the_card_is_unchanged(self):
        self.cards[0]["variants"] = [{"id": "NEW-RV1"}]
        code, d = self.post("NEW-RV1")
        self.assertEqual(code, 200, d)
        self.assertEqual(self.attached_rv(), "NEW-RV1")

    def test_placeholder_renamed_to_a_version_that_is_gone_is_refused(self):
        self.cards[0]["variants"] = [{"id": f"{EC}-RV2"}]
        self.cards[0]["workspace"]["history"] = [{"event": "rv_renamed", "from": "NEW-RV1", "to": f"{EC}-RV1"}]
        code, d = self.post("NEW-RV1")
        self.assertEqual(code, 400, d)
        self.assertIn("no longer on this card", d["error"])
        self.assertEqual(self.calls, [])

    def test_model_disagreement_is_still_refused(self):
        self.problem = "this Reel was rendered for Vivian (job job-x) but its Test camp_0016 is Scarlett's: it is not attached"
        code, d = self.post("RV1", test="camp_0016")
        self.assertEqual(code, 400, d)
        self.assertIn("rendered for Vivian", d["error"])
        self.assertEqual(self.calls, [])                           # no Test assigned, nothing attached
        self.assertEqual(self.seen, [(EC, f"{EC}-RV1")])

    def test_retried_hand_off_of_a_file_already_on_the_version_changes_nothing(self):
        # the rescue attached the bridge file as needs_review, the upscale replaced it with the 1080p copy, Review REJECTED it
        bridge = "https://ai.example/bridge/files/AbC/EC-DRAFT-AAAAAAAAAA-higgsfield-kling4_0-35d065a409.mp4"
        self.cards[0]["variants"] = [{"id": f"{EC}-RV1", "output": VID, "qa_status": "needs_review",
                                      "output_history": [{"output": bridge, "qa_status": "needs_review"}]}]
        body = {"ec_id": EC, "rv_id": "RV1", "output": bridge, "test_id": ""}
        req = urllib.request.Request(f"http://127.0.0.1:{self.srv.server_address[1]}/api/factory/attach",
                                     data=json.dumps(body).encode(), method="POST", headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            code, d = r.status, json.loads(r.read())
        self.assertEqual(code, 200, d)
        self.assertIn("already", d)
        self.assertEqual([c for c in self.calls if c[0] == "attach"], [])   # qa stays needs_review, the 1080p copy stays
        self.assertEqual(self.seen, [(EC, f"{EC}-RV1")])                   # the model check still ran

    def test_a_new_file_on_a_version_still_attaches(self):
        self.cards[0]["variants"] = [{"id": f"{EC}-RV1", "output": "/api/reel-workspace/media/aaaabbbbccccddddeeeeffff00001111.mp4",
                                      "qa_status": "needs_review"}]
        code, d = self.post("RV1")
        self.assertEqual(code, 200, d)
        self.assertEqual(self.attached_rv(), f"{EC}-RV1")

    def test_test_is_still_assigned_first(self):
        code, d = self.post("RV1", test="camp_0016")
        self.assertEqual(code, 200, d)
        self.assertEqual([c[0] for c in self.calls], ["assign", "attach"])


class PureResolve(unittest.TestCase):
    def test_rv1128_saved_event_is_a_rename_record(self):
        card = {"id": EC, "variants": [{"id": f"{EC}-RV1"}],
                "workspace": {"history": [{"event": "saved", "actor": f"rv1128 placeholder id sweep (core/rv_rename): NEW-RV1 -> {EC}-RV1"}]}}
        self.assertEqual(RVR.resolve(EC, "NEW-RV1", card), (f"{EC}-RV1", None))

    def test_rename_log_entries_of_other_cards_are_ignored(self):
        card = {"id": EC, "variants": [{"id": f"{EC}-RV1"}], "workspace": {}}
        log = [{"ec_id": "EC-OTHER", "from": "NEW-RV1", "to": f"{EC}-RV1"}]
        self.assertEqual(RVR.resolve(EC, "NEW-RV1", card, log), ("NEW-RV1", None))
        log.append({"ec_id": EC, "from": "NEW-RV1", "to": f"{EC}-RV1"})
        self.assertEqual(RVR.resolve(EC, "NEW-RV1", card, log), (f"{EC}-RV1", None))

    def test_two_rename_targets_refused(self):
        card = {"id": EC, "variants": [{"id": f"{EC}-RV1"}, {"id": f"{EC}-RV2"}],
                "workspace": {"history": [{"event": "rv_renamed", "renamed": {"NEW-RV1": f"{EC}-RV1"}},
                                          {"event": "rv_renamed", "from": "NEW-RV1", "to": f"{EC}-RV2"}]}}
        rv, why = RVR.resolve(EC, "NEW-RV1", card)
        self.assertIsNone(rv)
        self.assertIn("more than once", why)

    def test_rv10_is_not_rv1(self):
        card = {"id": EC, "variants": [{"id": f"{EC}-RV1"}, {"id": f"{EC}-RV10"}], "workspace": {}}
        self.assertEqual(RVR.resolve(EC, "RV1", card), (f"{EC}-RV1", None))
        self.assertEqual(RVR.resolve(EC, "RV10", card), (f"{EC}-RV10", None))

    def test_card_of_another_id_is_never_used(self):
        card = {"id": "EC-OTHER", "variants": [{"id": "EC-OTHER-RV1"}], "workspace": {}}
        self.assertEqual(RVR.resolve(EC, "RV1", card), ("RV1", None))


if __name__ == "__main__":
    unittest.main()
