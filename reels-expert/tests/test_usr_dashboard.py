"""USR HTTP contracts with an isolated store; never start agents or collectors."""
import contextlib
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from dashboard import app
import funnels as F
import usr_workflow as U
import reel_lineage as RL


class UsrDashboardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        root = Path(self.temp.name)
        for module, key, filename in [(U, "STORE", "usr_workflow.json"),
                                      (app.S, "CAMPAIGNS", "campaigns.json"),
                                      (RL, "REGISTRY_PATH", "reel_lineage.json")]:
            self.stack.enter_context(patch.object(module, key, root / filename))
        self.stack.enter_context(patch.object(app.Handler, "_authed", return_value=True))
        self.stack.enter_context(patch.object(app.Handler, "log_message"))
        self.stack.enter_context(patch.object(F, "profile", return_value={"id": "fixture-account"}))
        self.camp = {"id": "fixture-test", "profile_id": "fixture-account", "test_version": 1,
                     "ofm_version": 1, "ofm_stage": "account_qualification", "evidence_domain": "reel",
                     "qualification_rules_version": U.QUALIFICATION_RULES,
                     "qualification_window": {"day1": None, "deadline": None, "phase": "v1"},
                     "measurement_policy": {"schema_version": U.POLICY, "min_age_hours": 72, "max_age_hours": 73},
                     "variants": [{"version": "V1", "reels": []}]}
        app.S.CAMPAIGNS.write_text(json.dumps({"campaigns": [self.camp]}), encoding="utf-8")
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.close_server)
        self.origin = "http://127.0.0.1:" + str(self.server.server_port)

    def close_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def request(self, path, body=None):
        req = urllib.request.Request(self.origin + path,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as response:
            return response.code, json.load(response)

    def test_shared_package_roundtrip_and_stale_edit_preserves_saved_spec(self):
        status, result = self.request("/api/usr-packages", {"action": "save", "spec": {"thesis": "US draft"}})
        self.assertEqual(200, status)
        p = result["package"]
        status, result = self.request("/api/usr-packages", {"action": "save", "package_id": p["id"],
                                                           "expected_revision": 0, "spec": {"thesis": "stale"}})
        self.assertEqual(409, status)
        self.assertTrue(result["conflict"])
        _, data = self.request("/api/usr-packages")
        self.assertEqual("US draft", data["packages"][0]["spec"]["thesis"])
        self.assertEqual([], data["bindings"])

    def test_binding_is_exact_and_immutable(self):
        p = U.save_package({"thesis": "shared", "stage": "account_qualification"})
        body = {"action": "bind", "test_id": self.camp["id"], "package": {"id": p["id"], "version": 1}}
        self.assertEqual(200, self.request("/api/usr-packages", body)[0])
        U.save_package({"thesis": "revised"}, package_id=p["id"], expected_revision=1, new_version=True)
        body["package"]["version"] = 2
        self.assertEqual(409, self.request("/api/usr-packages", body)[0])

    def test_empty_read_stays_unknown_despite_manual_pass_values(self):
        self.camp.update(ofm_metrics={"usr": 100}, ofm_sample={"sample_complete": True, "reels": 9})
        app.S.CAMPAIGNS.write_text(json.dumps({"campaigns": [self.camp]}), encoding="utf-8")
        status, data = self.request("/api/usr-read?test_id=fixture-test")
        self.assertEqual(200, status)
        self.assertIsNone(data["evidence"]["metrics"]["usr"])
        self.assertFalse(data["evidence"]["sample"]["sample_complete"])
        self.assertEqual("WAIT", data["decision"]["gate_status"])

    def test_campaign_projection_exposes_frozen_read_policy_to_ui(self):
        status, data = self.request("/api/campaign?id=fixture-test")
        self.assertEqual(200, status)
        self.assertEqual(self.camp["measurement_policy"], data["measurement_policy"])
        self.assertEqual(U.QUALIFICATION_RULES, data["qualification_rules_version"])

    def test_prepare_resume_are_store_only_and_unknown_actions_fail(self):
        body = {"test_id": "fixture-test", "action": "prepare"}
        self.assertEqual({"jobs": []}, self.request("/api/usr-read", body)[1])
        with U.transaction() as data:
            data["paused"] = {"fixture-account": {"reason": "LOGIN_REQUIRED"}, "other-account": {"reason": "LOGIN_REQUIRED"}}
        body["action"] = "resume"
        self.assertEqual(200, self.request("/api/usr-read", body)[0])
        self.assertEqual(["other-account"], list(U.read()["paused"]))
        body["action"] = "collect"
        self.assertEqual(400, self.request("/api/usr-read", body)[0])

    def test_comparison_preserves_versions_and_has_no_causal_verdict(self):
        p = U.save_package({"thesis": "US", "families": {"background": "BG1"}})
        U.save_package({"thesis": "US", "families": {"background": "BG2"}}, package_id=p["id"], expected_revision=1, new_version=True)
        status, data = self.request(f"/api/usr-packages?compare_id={p['id']}&before=1&after=2")
        self.assertEqual(200, status)
        self.assertEqual("families.background", data["changes"][0]["field"])
        self.assertIsNone(data["causal_conclusion"])


if __name__ == "__main__":
    unittest.main()
