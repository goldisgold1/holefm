"""fixes5-1130: an unresolved first-frame audit from a CANCELLED job must not take its EC's slot in the USR gate.

MEASURED Nov 30: gate.json listed C1-REPAIR-20261108-EC03 as awaiting_image_generation (UFA-906a1b89984f, job
job-20261110-camp0017-c1-ec03-rv2-straight-ff, cancelled Nov 10) although UFA-6cc264e5ba94 had passed; the bridge refused
the Nov 21 RV2 attach (409) on it. Runs on a temp folder; the bridge read is stubbed."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import usr_frame as U  # noqa: E402
import higgsfield_step as HF  # noqa: E402


def _au(aid, ec, status, created, job):
    return {"audit_id": aid, "ec_id": ec, "status": status, "created_at": created, "job_id": job, "ref_pic": None}


class GateCancelled(unittest.TestCase):
    def _gate(self, audits, states):
        tmp = Path(tempfile.mkdtemp())
        d = {"audits": {a["audit_id"]: a for a in audits}, "config": {}}
        with mock.patch.object(U, "load", return_value=d), mock.patch.object(U, "config", return_value={"enabled": True}), \
             mock.patch.object(U, "VAULT_DIR", tmp), mock.patch.object(U, "GATE_FILE", tmp / "gate.json"), \
             mock.patch.object(HF, "_job_states", side_effect=lambda ids: {j: states[j] for j in ids if j in states}):
            U.write_gate(log=lambda *a: None)
        return json.loads((tmp / "gate.json").read_text())["ecs"]

    def test_cancelled_job_audit_does_not_hide_the_pass(self):
        g = self._gate([_au("UFA-pass", "EC03", "pass", "2026-11-10T09:19:16Z", "job-ff"),
                        _au("UFA-stale", "EC03", "awaiting_image_generation", "2026-11-10T10:21:14Z", "job-rv2-ff")],
                       {"job-ff": "completed", "job-rv2-ff": "cancelled"})
        self.assertEqual(g["EC03"]["status"], "pass")
        self.assertEqual(g["EC03"]["audit_id"], "UFA-pass")

    def test_live_job_audit_still_blocks(self):
        g = self._gate([_au("UFA-pass", "EC03", "pass", "2026-11-10T09:19:16Z", "job-ff"),
                        _au("UFA-new", "EC03", "awaiting_image_generation", "2026-11-10T10:21:14Z", "job-live")],
                       {"job-ff": "completed", "job-live": "running"})
        self.assertEqual(g["EC03"]["status"], "awaiting_image_generation")

    def test_only_a_cancelled_audit_leaves_the_ec_closed(self):
        g = self._gate([_au("UFA-stale", "EC09", "awaiting_image_generation", "2026-11-10T10:21:14Z", "job-x")], {"job-x": "cancelled"})
        self.assertNotIn(g.get("EC09", {}).get("status"), ("pass", "flagged", "skipped"))

    def test_bridge_unreadable_keeps_todays_gate(self):
        g = self._gate([_au("UFA-pass", "EC03", "pass", "2026-11-10T09:19:16Z", "job-ff"),
                        _au("UFA-stale", "EC03", "awaiting_image_generation", "2026-11-10T10:21:14Z", "job-rv2-ff")], {})
        self.assertEqual(g["EC03"]["status"], "awaiting_image_generation")

    def test_resolved_audit_of_a_cancelled_job_still_counts(self):
        g = self._gate([_au("UFA-p", "EC05", "pass", "2026-11-10T09:19:16Z", "job-c")], {"job-c": "cancelled"})
        self.assertEqual(g["EC05"]["status"], "pass")


if __name__ == "__main__":
    unittest.main()
