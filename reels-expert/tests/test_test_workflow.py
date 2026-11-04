"""Automatic/manual status and the launch transition, without live state or providers."""
import copy
import sys
import types
import unittest
from unittest.mock import patch

from core import test_workflow as WF
from core import operating_state as OS


class TestWorkflow(unittest.TestCase):
    def test_automatic_follows_publication_evidence(self):
        self.assertEqual("planned", WF.workflow({})["phase"])
        self.assertEqual("in_progress", WF.workflow({}, first_published="2026-10-16")["phase"])
        self.assertEqual("in_progress", WF.workflow({}, row_states=["planned", "collecting"])["phase"])
        self.assertEqual("planned", WF.workflow({}, row_states=["planned"])["phase"])

    def test_ready_switches_automatically_on_first_publication_without_writing(self):
        camp = {"workflow_status": "ready_for_launch", "qualification_read": {"rows": [{"n": 1}]}}
        before = copy.deepcopy(camp)
        self.assertEqual(("ready", "manual"), tuple(WF.workflow(camp)[k] for k in ("phase", "source")))
        self.assertEqual(("in_progress", "automatic"), tuple(WF.workflow(camp, "2026-10-16")[k] for k in ("phase", "source")))
        self.assertEqual(before, camp)
        camp["qualification_read"]["rows"][0]["published_at"] = "2026-10-16"
        self.assertEqual("in_progress", WF.workflow(camp)["phase"])

    def test_manual_override_wins_over_incorrect_automatic_status_without_changing_results(self):
        camp = {"workflow_status": "preparing", "gate_status": "PASS", "first_published_at": "2026-10-16",
                "qualification_read": {"decision": {"value": "QUALIFY"}}, "ofm_metrics": {"usr": 33}}
        before = copy.deepcopy(camp)
        self.assertEqual("planned", WF.workflow(camp)["phase"])
        self.assertEqual("manual", WF.workflow(camp)["source"])
        self.assertEqual(before, camp)
        self.assertEqual("in_progress", WF.workflow({"workflow_status": "in_progress"})["phase"])
        self.assertEqual("planned", WF.workflow({"workflow_status": None})["phase"])

    def test_failed_and_discarded_are_not_silently_reopened(self):
        camp = {"id": "test", "workflow_status": "ready_for_launch", "failed": {"reason": "Stopped", "at": "2026-10-14"}}
        self.assertEqual("failed", WF.workflow(camp)["phase"])
        camp.pop("failed")
        with patch.dict(sys.modules, {"state": types.SimpleNamespace(get_campaign=lambda _: camp),
                                      "funnels": types.SimpleNamespace(profile=lambda _: {"discarded": {"reason": "Owner retired"}})}):
            result = OS._phase(camp, None, None)
        self.assertEqual("failed", result["phase"])
        self.assertIn("Account discarded", result["reason"])

    def test_operating_projection_uses_manual_and_ready_transitions(self):
        camp = {"id": "test", "workflow_status": "ready_for_launch"}
        with patch.dict(sys.modules, {"state": types.SimpleNamespace(get_campaign=lambda _: camp),
                                      "funnels": types.SimpleNamespace(profile=lambda _: {})}):
            self.assertEqual("ready", OS._phase(camp, None, None)["phase"])
            self.assertEqual("in_progress", OS._phase(camp, None, "2026-10-16")["phase"])
            camp["workflow_status"] = "preparing"
            self.assertEqual("planned", OS._phase(camp, None, "2026-10-16")["phase"])


if __name__ == "__main__":
    unittest.main()
