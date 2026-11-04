"""Our Test results flow back into a Strategy Cluster's evidence level, only through the owner."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import cluster_evidence as CE  # noqa: E402

DATA = {"clusters": [{"id": "C1", "label": "A × B", "evidence_level": "PROMISING (recurrence)"},
                     {"id": "C2", "label": "Familiar × Pursuit", "evidence_level": "PROMISING"},
                     {"id": "C3", "label": "X × Y"}],
        "reels": [{"normalized_cluster_id": "C1", "creator": c, "performance_tag": "Older-strong/outlier sample"} for c in "abc"]
        + [{"normalized_cluster_id": "C3", "creator": "z", "performance_tag": "Recent normal sample"}]}


def test(tid, stage, cluster, decision=None):
    read = {"rows": [{}], "decision": {"value": decision}} if decision else {"rows": []}
    return {"id": tid, "ofm_stage": stage, "strategy_cluster": cluster, "qualification_read": read}


class Proposals(unittest.TestCase):
    def by(self, tests):
        return {p["cluster_id"]: p for p in CE.proposals(DATA, tests)}

    def test_market_levels(self):
        p = self.by([])
        self.assertEqual(p["C1"]["proposed"], "MARKET VALIDATED")
        self.assertEqual(p["C3"]["proposed"], "UNPROVEN")

    def test_owned_tests_override_market(self):
        p = self.by([test("t1", "stage_a", {"id": "c2_·_familiar_stranger"})])
        self.assertEqual(p["C2"]["proposed"], "TESTING")
        p = self.by([test("t1", "stage_a", {"id": "C1"}, "PASS"), test("t2", "stage_b", {"id": "C1"}, "B_PASS")])
        self.assertEqual(p["C1"]["proposed"], "CORE")
        p = self.by([test("t1", "stage_a", {"id": "C3"}, "FAIL"), test("t2", "usr_repair", {"id": "C3"}, "FAIL")])
        self.assertEqual(p["C3"]["proposed"], "ARCHIVED")

    def test_qualification_only_informs(self):
        p = self.by([test("q1", "account_qualification", {"label": "X × Y"}, "QUALIFY")])
        self.assertEqual(p["C3"]["proposed"], "UNPROVEN")
        self.assertTrue(p["C3"]["notes"])


class Review(unittest.TestCase):
    def test_owner_write_validates_and_keeps_history(self):
        fake = mock.MagicMock()
        fake.dataset.return_value = {"clusters": [{"id": "C2", "evidence_level": "PROMISING"}]}
        fake.update_cluster.side_effect = lambda cid, patch: {"cluster": {"id": cid, **patch}}
        with mock.patch.dict(sys.modules, {"cluster_intelligence": fake}):
            with self.assertRaises(ValueError):
                CE.review("C2", owner="", evidence_level="TESTING")
            with self.assertRaises(ValueError):
                CE.review("C2", owner="Vincent", evidence_level="GREAT")
            with self.assertRaises(ValueError):
                CE.review("C2", owner="Vincent", criteria={"brand_fit": {"grade": "Amazing"}})
            out = CE.review("C2", owner="Vincent", evidence_level="TESTING", primary_role="Character",
                            criteria={"brand_fit": {"grade": "High", "reason": "native"}})
        self.assertEqual(out["evidence_level"], "TESTING")
        self.assertEqual(out["evidence_history"][-1]["evidence_level"]["was"], "PROMISING")
        self.assertEqual(out["assessment"]["criteria"]["brand_fit"]["grade"], "High")


if __name__ == "__main__":
    unittest.main()
