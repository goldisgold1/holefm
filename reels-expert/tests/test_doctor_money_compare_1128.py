"""ap1128 Q (Task 5): the doctor shows ONE display-only cause when the two money records disagree, from builder J's
stacked_net.compare() (old click model net_attribution vs stacked_net, the money truth by owner D3).
  M1 over_10pct -> one cause "money_disagree", display-only (route() never wakes, cards or texts it)
  M2 within 10%, or a record missing (nothing to compare) -> no cause
  M3 the words both people read (label, fix: Elle reads the same Doctor picture) carry no numbers; the amounts live in sample only,
     which the shared picture (game_events.doctor_view) does not carry
  M4 run() asks compare() and adds the cause; a compare() that raises never stops the doctor
Stubs only. Run: .venv/bin/python -m unittest tests.test_doctor_money_compare_1128
"""
import re
import sys
import tempfile
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import doctor as DR  # noqa: E402

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)


def cmp(pct, over, missing=()):
    return {"stacked_net_at": "2026-11-28T11:00:00Z", "net_attribution_at": "2026-11-28T10:00:00Z", "missing": list(missing),
            "traced": {"stacked_net": 1215.0, "net_attribution": 980.5, "diff": 234.5, "diff_pct": pct},
            "by_account": [{"account_id": "acc_1", "stacked_net": 800.0, "net_attribution": 600.0, "diff": 200.0},
                           {"account_id": "acc_2", "stacked_net": 415.0, "net_attribution": 380.5, "diff": 34.5}],
            "over_10pct": over}


class MoneyCompare(unittest.TestCase):
    def test_m1_one_display_cause_when_over_10pct(self):
        cs = DR.money_compare_causes(cmp(19.3, True), NOW)
        self.assertEqual(["money_disagree"], [c["id"] for c in cs])
        self.assertTrue(cs[0]["display"])
        self.assertIn("1215", cs[0]["sample"].replace(",", ""))
        self.assertIn("acc_1", cs[0]["refs"])

    def test_m2_no_cause_within_10pct_or_missing(self):
        self.assertEqual([], DR.money_compare_causes(cmp(4.0, False), NOW))
        self.assertEqual([], DR.money_compare_causes(cmp(19.3, True, missing=["net_attribution"]), NOW))
        self.assertEqual([], DR.money_compare_causes(None, NOW))
        self.assertEqual([], DR.money_compare_causes({"over_10pct": True}, NOW))

    def test_m3_shared_words_carry_no_numbers(self):
        c = DR.money_compare_causes(cmp(19.3, True), NOW)[0]
        for k in ("label", "fix"):
            self.assertIsNone(re.search(r"\d", c[k]), (k, c[k]))
        import game_events as GE
        shared = GE.doctor_view([c])[0]
        self.assertNotIn("sample", shared)
        self.assertIsNone(re.search(r"\$|\d{3,}", " ".join(str(v) for k, v in shared.items() if k in ("label", "fix"))))

    def _run(self, compare):
        tmp = Path(tempfile.mkdtemp(prefix="drmoney_"))
        sn, st, ds = types.ModuleType("stacked_net"), types.ModuleType("steer"), types.ModuleType("day_shape")
        sn.compare = compare
        st.view = lambda: {"lamps": []}
        ds.doctor_causes = lambda now: []
        p = [mock.patch.dict(sys.modules, {"stacked_net": sn, "steer": st, "day_shape": ds}),
             mock.patch.object(DR, "SENT", tmp / "s.json"), mock.patch.object(DR, "SEEN", tmp / "seen.json"),
             mock.patch.object(DR, "OUT", tmp / "doctor.json"),
             mock.patch.object(DR, "collect", lambda now: []), mock.patch.object(DR, "probes", lambda now, items: {}),
             mock.patch.object(DR, "_live_fns", lambda dry: {"now": NOW, "wake": lambda *a: None, "card": lambda *a: None}),
             mock.patch.object(DR, "stale_inputs", lambda: ({}, {"items": {}}, [])),
             mock.patch.object(DR, "nightly_record", lambda: None),
             mock.patch.object(DR, "loop_ages", lambda now: {}), mock.patch.object(DR, "goal_causes", lambda now: [])]
        for x in p:
            x.start()
        try:
            return DR.run(dry=True)
        finally:
            for x in p:
                x.stop()

    def test_m4_run_adds_it_and_survives_a_broken_compare(self):
        out = self._run(lambda: cmp(19.3, True))
        ids = [c["id"] for c in out["causes"]]
        self.assertEqual(1, ids.count("money_disagree"))
        self.assertEqual([], out["actions"], "display-only: nothing routed")

        def boom():
            raise RuntimeError("boom")
        out = self._run(boom)
        self.assertNotIn("money_disagree", [c["id"] for c in out["causes"]])


if __name__ == "__main__":
    unittest.main()
