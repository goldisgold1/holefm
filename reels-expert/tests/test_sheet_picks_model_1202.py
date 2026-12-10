"""stagea-ready-1202 SG-3: her own results weigh HER next Stage A pick. sheet_picks asks the market report once per live model with
model=<the key her results are filed under> (our_proof.group_proof files them under the model's name, else its id), so gate_rank's
our_factor (H32-fix) can lift or sink a group for her only. The machine's own add/watch list stays model-free.
Stubs only: the report is a stand-in around the REAL market_space_report.gate_rank; nothing live is read or written."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
TMP = tempfile.mkdtemp(prefix="sg3-")
for k in ("UPBANK_STATE_DIR", "LABEL_CLUSTERS_STATE_DIR", "MARKET_SPACE_STATE_DIR", "AUTOPILOT_SHADOW_STATE_DIR",
          "AUTOPILOT_SCOPE_STATE_DIR"):
    os.environ.setdefault(k, TMP)
import market_space_report as R  # noqa: E402
import sheet_picks as SP  # noqa: E402

CFG = {"usable": 18, "new_per_week": 4, "creators": 5}
# group A scores higher on the market; Scarlett failed all 3 of her judged Reels on it (factor 0.5), Vivian has none (1.0)
CANDS = [{"group": "GA", "name": "group A", "size": 30, "creators": 8, "outlier_rate": 0.50, "covered": 0.0, "home_of": []},
         {"group": "GB", "name": "group B", "size": 30, "creators": 8, "outlier_rate": 0.40, "covered": 0.0, "home_of": []}]
SCORES = {"GA": {"weekly_supply": 6, "trend": "steady", "our_proof": {"Scarlett": {"tested": 3, "passed": 0, "failed": 3}}},
          "GB": {"weekly_supply": 6, "trend": "steady", "our_proof": None}}
CALLS: list = []


def fake_report(person="Vincent", model=None):
    CALLS.append(model)
    return {"new_candidates": R.gate_rank([dict(c) for c in CANDS], SCORES, watched=200, cfg=CFG, model=model)}


class HerResultsWeighHerPick(unittest.TestCase):
    def setUp(self):
        self._saved = {k: getattr(SP, k) for k in ("CANDS_HOOK", "LOOKS_HOOK", "HER_HOOK", "MODELS_HOOK", "BIOS_HOOK", "MEMBERS_HOOK",
                                                     "CREATOR_HOOK", "DECIDED_HOOK", "FAILED_HOOK", "HELD_HOOK", "LABELS_HOOK",
                                                     "GUARD_HOOK")}
        self._report = R.report
        R.report = fake_report
        CALLS.clear()
        SP._MEMO.clear()
        SP.CANDS_HOOK = None   # the real _cands() -> the (stubbed) market report
        SP.LOOKS_HOOK = lambda: []
        SP.HER_HOOK = lambda mid, looks: None   # no look neighbourhood: the order is the score
        SP.MODELS_HOOK = lambda: [{"id": "M1", "name": "Scarlett", "status": "live"}, {"id": "M2", "name": "Vivian", "status": "live"}]
        SP.BIOS_HOOK = lambda: []
        SP.MEMBERS_HOOK = lambda g: []
        SP.CREATOR_HOOK = lambda code: None
        SP.DECIDED_HOOK = lambda: {"map:GA": {"result": "created", "id": "NCA"}, "map:GB": {"result": "created", "id": "NCB"}}
        SP.FAILED_HOOK = lambda mid, global_=False: set()
        SP.HELD_HOOK = lambda mid: set()
        SP.LABELS_HOOK = lambda: {}

    def tearDown(self):
        R.report = self._report
        for k, v in self._saved.items():
            setattr(SP, k, v)
        SP._MEMO.clear()

    def test_the_report_is_asked_with_her_results_key(self):
        SP.build()
        self.assertIn("Scarlett", CALLS)   # her name = the key our_proof.group_proof files her results under
        self.assertIn("Vivian", CALLS)

    def test_her_fails_sink_the_group_for_her_only(self):
        models = SP.build()["models"]
        self.assertEqual(models["M1"]["stagea_next"], "group B")   # 0.50 x 0.5 < 0.40: her 3 fails on A move B first
        self.assertEqual(models["M2"]["stagea_next"], "group A")   # Vivian has no results on A: the market order stays

    def test_births_rank_with_her_results(self):
        import upstream_switches as US
        saved = US.pick_mode
        US.pick_mode = lambda gate, mid: "act"
        try:
            b = SP.stage_a_births(dry=True)
        finally:
            US.pick_mode = saved
        self.assertEqual([c["group"] for c in b["models"]["M1"]["candidates"]], ["GB", "GA"])
        self.assertEqual([c["group"] for c in b["models"]["M2"]["candidates"]], ["GA", "GB"])

    def test_the_machine_list_stays_model_free(self):
        out = SP.build()
        self.assertIn(None, CALLS)   # the add / watch list is the market's, not one model's
        self.assertEqual(out["machine"]["add"][0]["name"], "group A")

    def test_a_test_hook_still_wins(self):
        SP.CANDS_HOOK = lambda: [dict(c, gate=True, score=1.0) for c in CANDS[:1]]
        self.assertEqual(SP.build()["models"]["M1"]["stagea_next"], "group A")
        self.assertEqual(CALLS, [])


if __name__ == "__main__":
    unittest.main()
