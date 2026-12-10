"""Hermetic backend tests: temporary state only; no config, credentials or providers."""
import ast
import concurrent.futures
import copy
import importlib.util
import json
import os
from pathlib import Path
import sys
import subprocess
import stat
import tempfile
import threading
import types
import unittest
from unittest.mock import patch

CORE = Path(__file__).resolve().parents[1] / "core"
sys.path.insert(0, str(CORE))   # 1115t: core modules import each other by bare name (owner_workflow); needed when run alone


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


S = load("state", CORE / "state.py")
FA = load("fresh_accounts", CORE / "fresh_accounts.py")
F = types.ModuleType("funnels")
sys.modules["funnels"] = F
TM = load("test_management", CORE / "test_management.py")


def clean(cid="camp_0001", pid="a"):
    return {"id": cid, "name": "Qualification", "profile_id": pid, "profile_ids": [pid],
            "platform": "instagram", "evidence_domain": "reel", "ofm_stage": "account_qualification",
            "test_version": 1, "ofm_version": 1, "start": "2026-10-14", "end": None,
            "variants": [{"version": "V1", "reels": [], "start": "2026-10-14", "metrics": {}, "note": ""}],
            "ofm_sample": {"reels": 0, "combined_reach": None, "equal_age_complete": False, "sample_complete": False},
            "ofm_metrics": {}, "ofm_validation": {"tracking_valid": None, "account_healthy": None, "fixed_conditions_valid": None},
            "qualification_window": {"phase": "v1", "day1": None, "deadline": None, "matched_retest": False},
            "account_usr_policy": {"limit": 3}, "repairs_used": {"account_qualification": 0, "usr": 0, "pvr": 0},
            "baseline": {}, "created": "2026-10-14T00:00:00Z"}


class TestManagement(unittest.TestCase):
    def setUp(self):
        modules = patch.dict(sys.modules, {"state": S, "funnels": F, "fresh_accounts": FA})
        modules.start()
        self.addCleanup(modules.stop)
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent, prefix="tm-fixture-")
        self.addCleanup(self.temp.cleanup)
        self.old_path = S.CAMPAIGNS
        self.addCleanup(setattr, S, "CAMPAIGNS", self.old_path)
        S.CAMPAIGNS = Path(self.temp.name) / "campaigns.json"
        self.accounts = [{"id": "a", "label": "Account A", "platform": "instagram"},
                         {"id": "b", "label": "Account B", "platform": "instagram"},
                         {"id": "old", "label": "Archived account", "platform": "instagram", "archived": True}]
        self.addCleanup(setattr, FA, "ROOT", FA.ROOT)
        FA.ROOT = Path(self.temp.name)
        accounts_path = FA.ROOT / "state" / "accounts.json"
        accounts_path.parent.mkdir()
        accounts_path.write_text(json.dumps({"profiles": self.accounts}), encoding="utf-8")
        # Fresh reads share the campaign lock; initialize its coordination file
        # before asserting that reads leave all fixture data byte-for-byte intact.
        with S.campaigns_lock():
            pass
        F.profiles = lambda **kwargs: copy.deepcopy(self.accounts)
        F.evaluate_campaign = lambda c: c.get("_fixture_decision", {"gate_status": "WAIT"})
        self.put(clean())
        self.seq = 0

    def put(self, *campaigns):
        S.CAMPAIGNS.write_text(json.dumps({"version": 1, "campaigns": campaigns}), encoding="utf-8")

    def apply(self, action="update", changes=None, **kwargs):
        self.seq += 1
        return TM.apply("camp_0001", action, changes,
                        kwargs.pop("expected_revision", TM.view("camp_0001")["revision"]),
                        kwargs.pop("request_id", "request-" + str(self.seq)), kwargs.pop("reason", "Owner requested edit"), **kwargs)

    def assert_rejected_unchanged(self, call, code=None):
        before = S.CAMPAIGNS.read_bytes()
        with self.assertRaises(TM.ManagementError) as error:
            call()
        if code:
            self.assertEqual(error.exception.code, code)
        self.assertEqual(S.CAMPAIGNS.read_bytes(), before)

    def test_views_do_not_write_and_null_is_not_missing(self):
        root = Path(self.temp.name)
        before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
        self.assertEqual(TM.view("camp_0001")["planned_start"], "2026-10-14")
        self.assertEqual(TM.list_archived(), {"ok": True, "tests": []})
        self.assertEqual(before, {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()})
        self.assertIsNone(self.apply(changes={"planned_start": ""})["planned_start"])
        self.assertIsNone(TM.view("camp_0001")["planned_start"])
        self.assertEqual(S.get_campaign("camp_0001")["start"], "2026-10-14")

    def test_manual_workflow_is_audited_and_preserves_evidence(self):
        original = clean()
        original["ofm_metrics"] = {"attention_baseline": {"frozen": True, "views_median": 100}}
        original["qualification_read"] = {"rows": [], "decision": None}
        self.put(original, clean("other", "b"))
        result = self.apply(changes={"workflow_status": "ready_for_launch"}, reason="Nine Reels prepared")
        self.assertEqual("ready", result["workflow_phase"])
        self.assertEqual("manual", result["workflow_source"])
        saved = S.get_campaign("camp_0001")
        for key, value in original.items():
            self.assertEqual(value, saved[key], key)
        self.assertEqual(clean("other", "b"), S.get_campaign("other"))
        self.assertEqual("ready_for_launch", saved["management_history"][-1]["changes"]["workflow_status"]["after"])
        result = self.apply(changes={"workflow_status": "auto"})
        self.assertEqual("automatic", result["workflow_source"])
        self.assertIsNone(S.get_campaign("camp_0001")["workflow_status"])

    def test_workflow_rejects_invalid_values_and_failed_tests(self):
        for value in ("PASS", "failed", None, True, {}, "unknown"):
            with self.subTest(value=value):
                self.assert_rejected_unchanged(lambda: self.apply(changes={"workflow_status": value}))
        c = clean()
        c["failed"] = {"reason": "Owner stopped"}
        self.put(c)
        self.assert_rejected_unchanged(lambda: self.apply(changes={"workflow_status": "preparing"}), "WORKFLOW_LOCKED")

    def test_planned_date_preserves_all_measurements_clocks_and_other_tests(self):
        c = clean()
        c.update(qualification_read={"rows": [{"published_at": "2026-10-10T11:04:29.245Z", "reach": 0}]},
                 qualification_read_history=[{"version": 1}],
                 qualification_schedule={"first_published_at": "2026-10-10T11:04:29.245Z"},
                 qualification_window={"day1": "2026-10-10", "deadline": "2026-10-14"},
                 ofm_validation={"fixed_conditions_valid": False}, baseline={"frozen": True})
        other = clean("camp_0002", "b")
        self.put(c, other)
        self.apply(changes={"planned_start": "2026-11-01"})
        changed = S.get_campaign(c["id"])
        for key, value in c.items():
            self.assertEqual(changed[key], value, key)
        self.assertEqual(S.get_campaign("camp_0002"), other)

    def test_archive_restore_preserves_id_evidence_history_and_flags(self):
        c = clean()
        c.update(qualification_read={"rows": [{"views": 12}]}, qualification_read_history=[{"version": 1}],
                 baseline={"frozen": True}, ofm_validation={"fixed_conditions_valid": False})
        self.put(c)
        archived = self.apply("archive")
        self.assertTrue(archived["archived"])
        self.assertEqual([r["test_id"] for r in TM.list_archived()["tests"]], [c["id"]])
        self.assertFalse(self.apply("restore")["archived"])
        saved = S.get_campaign(c["id"])
        for key, value in c.items():
            self.assertEqual(saved[key], value)
        self.assertEqual(len(saved["management_history"]), 2)

    def test_restore_completed_history_with_current_stage_a(self):
        c = clean()
        c.update(archived=True, _fixture_decision={"gate_status": "PASS", "evidence_result": "QUALIFIED_BY_OWNER"})
        current = clean("camp_0002", "a"); current["ofm_stage"] = "stage_a"
        self.put(c, current)
        self.assertFalse(self.apply("restore")["archived"])
        self.assertEqual(S.get_campaign("camp_0002"), current)

    def test_restore_running_conflict_is_rejected_without_modification(self):
        c = clean(); c["archived"] = True
        self.put(c, clean("camp_0002", "a"))
        self.assert_rejected_unchanged(lambda: self.apply("restore"), "RESTORE_CONFLICT")

    def test_clean_reassignment_updates_both_scope_fields_resets_checks(self):
        c = clean()
        c["ofm_validation"] = {"tracking_valid": True, "account_healthy": True, "fixed_conditions_valid": False}
        self.put(c)
        result = self.apply(changes={"profile_id": "b", "planned_start": "2026-10-15"})
        saved = S.get_campaign(c["id"])
        self.assertEqual(saved["profile_id"], "b")
        self.assertEqual(saved["profile_ids"], ["b"])
        self.assertTrue(all(v is None for v in saved["ofm_validation"].values()))
        self.assertEqual(saved["start"], c["start"])
        self.assertEqual(saved["variants"], c["variants"])
        self.assertEqual(result["history"][-1]["changes"]["ofm_validation"]["before"], c["ofm_validation"])

    def test_reassignment_rejects_evidence_and_preserves_bytes(self):
        cases = [{"qualification_read": {"rows": []}}, {"qualification_read_history": [{"version": 1}]},
                 {"ofm_metrics": {"attention_baseline": {"frozen": True}}}, {"baseline": {"frozen": True}},
                 {"protected_production": True}, {"qualification_schedule": {"batch_id": "b"}},
                 {"ofm_sample": {"combined_reach": 0}}, {"qualification_window": {"day1": "2026-10-10"}},
                 {"variants": [{"reels": ["https://example.test/reel/1"]}]}, {"supersedes_test_id": "camp_0000"}]
        for change in cases:
            with self.subTest(change=change):
                c = clean(); c.update(change); self.put(c)
                self.assert_rejected_unchanged(lambda: self.apply(changes={"profile_id": "b"}), "ACCOUNT_LOCKED")

    def test_external_links_and_corrupt_stores_fail_closed(self):
        cases = {"reel_lineage.json": {"records": [{"test_id": "camp_0001"}]},
                 "episode_cards.json": {"cards": [{"workspace": {"test_assignments": [{"test_id": "camp_0001"}]}}]},
                 "usr_workflow.json": {"bindings": [{"test_id": "camp_0001"}]},
                 "gen_queue.json": {"items": [{"test_id": "camp_0001"}]},
                 "gen_plans.json": {"plans": [{"campaign_id": "camp_0001"}]},
                 "business_state.json": {"test_id": "camp_0001", "account": {"id": "a"}}}
        for filename, value in cases.items():
            with self.subTest(filename=filename):
                path = S.CAMPAIGNS.parent / filename
                path.write_text(json.dumps(value), encoding="utf-8")
                self.assert_rejected_unchanged(lambda: self.apply(changes={"profile_id": "b"}), "ACCOUNT_LOCKED")
                path.unlink()
        p = S.CAMPAIGNS.parent / "reel_lineage.json"
        for text in ("broken", '{}', '{"records": {}}'):
            p.write_text(text, encoding="utf-8")
            self.assert_rejected_unchanged(lambda: self.apply(changes={"profile_id": "b"}), "ACCOUNT_LOCKED")

    def test_target_inactive_missing_running_or_policy_conflicts(self):
        for target in ("missing", "old"):
            self.assert_rejected_unchanged(lambda: self.apply(changes={"profile_id": target}), "ACCOUNT_INELIGIBLE")
        self.put(clean(), clean("camp_0002", "b"))
        self.assert_rejected_unchanged(lambda: self.apply(changes={"profile_id": "b"}), "ACCOUNT_INELIGIBLE")
        other = clean("camp_0002", "b"); other.update(archived=True, account_usr_policy={"limit": 2})
        self.put(clean(), other)
        self.assert_rejected_unchanged(lambda: self.apply(changes={"profile_id": "b"}), "ACCOUNT_INELIGIBLE")

    def test_stage_a_requires_passed_qualification_not_merely_a_test(self):
        c = clean(); c["ofm_stage"] = "stage_a"
        self.put(c)
        self.assert_rejected_unchanged(lambda: self.apply(changes={"profile_id": "b"}), "ACCOUNT_INELIGIBLE")
        qualifying = clean("camp_0002", "b")
        qualifying["_fixture_decision"] = {"gate_status": "PASS", "evidence_result": "QUALIFIED_BY_OWNER"}
        self.put(c, qualifying)
        self.assertEqual(self.apply(changes={"profile_id": "b"})["profile_id"], "b")

    def test_stale_revision_and_disallowed_fields_do_not_write(self):
        revision = TM.view("camp_0001")["revision"]
        c = S.get_campaign("camp_0001"); c["notes"] = "A later operator note"; S.upsert_campaign(c)
        self.assert_rejected_unchanged(lambda: self.apply(changes={"planned_start": "2026-10-15"}, expected_revision=revision), "REVISION_CONFLICT")
        for patch_value in ({"start": "2026-10-15"}, {"ofm_validation": {}}, {"planned_start": "2026-02-30"}):
            self.assert_rejected_unchanged(lambda: self.apply(changes=patch_value))

    def test_identical_replay_after_later_changes_and_conflicting_reuse(self):
        revision = TM.view("camp_0001")["revision"]
        first = self.apply(changes={"planned_start": "2026-10-15"}, expected_revision=revision, request_id="retry")
        c = S.get_campaign("camp_0001"); c["notes"] = "Later evidence"; S.upsert_campaign(c)
        before = S.CAMPAIGNS.read_bytes()
        replay = self.apply(changes={"planned_start": "2026-10-15"}, expected_revision=revision, request_id="retry")
        self.assertTrue(replay["replayed"])
        self.assertNotEqual(replay["revision"], first["revision"])
        self.assertEqual(S.CAMPAIGNS.read_bytes(), before)
        self.assertEqual(len(replay["history"]), 1)
        self.assert_rejected_unchanged(lambda: self.apply(changes={"planned_start": "2026-10-16"}, expected_revision=revision, request_id="retry"), "REQUEST_ID_CONFLICT")

    def test_two_concurrent_same_revision_requests_only_one_commits(self):
        revision = TM.view("camp_0001")["revision"]
        barrier = threading.Barrier(2)
        def write(n):
            barrier.wait()
            try:
                return TM.apply("camp_0001", "update", {"planned_start": "2026-10-1" + str(n)}, revision, "parallel-" + str(n), "Owner request")
            except TM.ManagementError as exc:
                return exc.code
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            results = list(pool.map(write, (5, 6)))
        self.assertEqual(sum(isinstance(r, dict) for r in results), 1)
        self.assertIn("REVISION_CONFLICT", results)
        self.assertEqual(len(S.get_campaign("camp_0001")["management_history"]), 1)

    def test_stale_background_upsert_cannot_change_archived_evidence(self):
        stale = S.get_campaign("camp_0001")
        self.apply("archive")
        before = S.CAMPAIGNS.read_bytes()
        stale["qualification_read"] = {"rows": [{"views": 99}]}
        with self.assertRaises(ValueError):
            S.upsert_campaign(stale)
        self.assertEqual(S.CAMPAIGNS.read_bytes(), before)

    def test_process_lock_serializes_and_nested_module_aliases_share_lock(self):
        alias = load("_state_management_alias", CORE / "state.py")
        alias.CAMPAIGNS = S.CAMPAIGNS
        with S.campaigns_lock():
            with alias.campaigns_lock():
                self.assertEqual(alias.read_campaigns_strict(), S.read_campaigns_strict())
        revision = TM.view("camp_0001")["revision"]
        script = """import sys, pathlib, types
sys.path.insert(0, sys.argv[1])
import state as S
S.CAMPAIGNS = pathlib.Path(sys.argv[2])
F = types.ModuleType('funnels')
F.profiles = lambda **kw: [{'id':'a','platform':'instagram'}]
F.evaluate_campaign = lambda c: {'gate_status':'WAIT'}
sys.modules['funnels'] = F
import test_management as TM
print('ready', flush=True)
try:
    TM.apply('camp_0001','update',{'planned_start':'2026-10-16'},sys.argv[3],'child','Owner request')
    print('unexpected commit', flush=True)
except TM.ManagementError as e:
    print(e.code, flush=True)
"""
        with S.campaigns_lock():
            child = subprocess.Popen([sys.executable, "-B", "-c", script, str(CORE), str(S.CAMPAIGNS), revision],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                self.assertEqual(child.stdout.readline().strip(), "ready")
                self.assertIsNone(child.poll())
                self.apply(changes={"planned_start": "2026-10-15"})
            except BaseException:
                child.kill(); child.communicate(timeout=5)
                raise
        stdout, stderr = child.communicate(timeout=15)
        self.assertEqual(child.returncode, 0, stderr)
        self.assertEqual(stdout.strip(), "REVISION_CONFLICT")

    def test_atomic_replace_failure_and_corruption_preserve_storage(self):
        before = S.CAMPAIGNS.read_bytes()
        with patch.object(S.os, "replace", side_effect=OSError("simulated disk failure")):
            self.assert_rejected_unchanged(lambda: self.apply(changes={"planned_start": "2026-10-15"}), "STORE_UNAVAILABLE")
        self.assertEqual(S.CAMPAIGNS.read_bytes(), before)
        self.assertEqual(list(S.CAMPAIGNS.parent.glob("*.tmp")), [])
        S.CAMPAIGNS.write_text("broken-json", encoding="utf-8")
        self.assert_rejected_unchanged(lambda: TM.apply("camp_0001", "archive", {}, "0" * 64, "broken", "Owner request"), "STORE_UNAVAILABLE")

    def test_atomic_replace_preserves_existing_file_mode(self):
        if os.name != "nt":
            S.CAMPAIGNS.chmod(0o640)
        before = S.CAMPAIGNS.stat()
        self.apply(changes={"planned_start": "2026-10-15"})
        after = S.CAMPAIGNS.stat()
        self.assertEqual(stat.S_IMODE(after.st_mode), stat.S_IMODE(before.st_mode))
        if hasattr(os, "fchown"):
            self.assertEqual((after.st_uid, after.st_gid), (before.st_uid, before.st_gid))

    def test_legacy_scope_mutation_and_permanent_delete_are_blocked(self):
        tree = ast.parse((CORE / "funnels.py").read_text(encoding="utf-8"))
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "update_campaign")
        namespace = {"S": S}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), "isolated_funnels_update", "exec"), namespace)
        for changes in ({"profile_id": "b"}, {"profile_ids": ["b"]}, {"archived": True}, {"planned_start": "2026-10-15"}):
            with self.assertRaisesRegex(ValueError, "Test management"):
                namespace["update_campaign"]("camp_0001", changes)
        before = S.CAMPAIGNS.read_bytes()
        with self.assertRaisesRegex(ValueError, "Archive"):
            S.delete_campaign("camp_0001")
        self.assertEqual(S.CAMPAIGNS.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
