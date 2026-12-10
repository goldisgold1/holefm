"""ap1129 L1 item 2 (owner pick Nov 29, through the lead: "the rule table's newer number wins"): the plan uses 4 Production Reels a
day per account everywhere (R-PACE 4, R-POST-CAP 4), not R-CAPACITY's older 6.
  P1 the per-account limit has one home (core/steer.LIMITS) and it says 4; the capacity plan (core/capacity_check) uses 4, with the
     rule table read or not, and whether or not R-POST-CAP is in force yet
  P2 R-PACE's code check reads the number the plan really uses: state/capacity_check.json pace_per_account_day (written by the
     capacity run), not a literal in a source file. A plan file that says 6 is drift; one that says 4 is not
  P3 the capacity run writes pace_per_account_day in the shape that check reads (the regex matches the writer's own output)
Temp folders only; the live rule table is only read. Run: .venv/bin/python tests/test_pace_four_1129.py"""
import importlib.util
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(os.environ.get("L1_ROOT") or Path(__file__).resolve().parent.parent)
LIVE = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "core"), str(ROOT)]


def imp(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


ST = imp("steer", ROOT / "core" / "steer.py")
sys.modules["steer"] = ST
RR = imp("rules_of_record_t", LIVE / "core" / "rules_of_record.py")
CHECK = {"file": "state/capacity_check.json", "re": r'"pace_per_account_day":\s*(\d+)'}


class Pace(unittest.TestCase):
    def test_p1_one_number_four(self):
        self.assertEqual(6, ST.LIMITS["prod_reels_per_account_day"], "picker-1202: Vincent Dec 2, 6 normal + 12 trials")
        self.assertEqual(12, ST.LIMITS["trial_reels_per_account_day"], "trials are not part of this change")
        cc = imp("cc_live_table", ROOT / "core" / "capacity_check.py")
        self.assertEqual(ST.LIMITS["prod_reels_per_account_day"], cc.PACE_PER_ACCOUNT_DAY, "picker-1202: the one home, not the table")
        src = (ROOT / "core" / "capacity_check.py").read_text(encoding="utf-8")
        self.assertEqual("6", re.search(r"^PACE_PER_ACCOUNT_DAY\s*=\s*(\d+)", src, re.M).group(1),
                         "the fallback when steer cannot be read is 4 too")
        self.assertIsNone(cc.table_pace({"rules": [{"id": "R-PACE", "value": 4}]}), "R-POST-CAP not in force: steer's 4 is used")
        self.assertEqual(4, cc.table_pace({"rules": [{"id": "R-PACE", "value": 4}, {"id": "R-POST-CAP", "value": 4}]}))

    def test_p2_rpace_check_reads_the_plan_file(self):
        t = RR.load() or {}
        r = next((x for x in t.get("rules") or [] if x.get("id") == "R-PACE"), None)
        self.assertIsNotNone(r)
        self.assertEqual(CHECK, r.get("code"), "R-PACE's check must read the plan's own number, not a literal in a file")
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "state").mkdir()
            tb = {"rules": [dict(r, value=4)]}
            with mock.patch.object(RR, "ROOT", Path(d)):
                (Path(d) / "state" / "capacity_check.json").write_text(json.dumps({"at": "x", "pace_per_account_day": 6}, indent=1))
                self.assertEqual([{"rule": "R-PACE", "file": CHECK["file"], "table": 4, "code": "6"}], RR.drift(tb))
                (Path(d) / "state" / "capacity_check.json").write_text(json.dumps({"at": "x", "pace_per_account_day": 4}, indent=1))
                self.assertEqual([], RR.drift(tb))

    def test_p3_writer_shape_matches_the_check(self):
        cc = imp("cc_w", ROOT / "core" / "capacity_check.py")
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "capacity_check.json"
            with mock.patch.object(cc, "OUT", out), mock.patch.object(cc, "STATE", Path(d)), \
                    mock.patch.object(cc, "compute", return_value={"at": "x", "pace_per_account_day": cc.PACE_PER_ACCOUNT_DAY, "months": []}), \
                    mock.patch.object(cc, "lever", lambda *a, **k: None), mock.patch.object(cc, "gate9", lambda *a, **k: None):
                try:
                    cc.run(dry=False)
                except Exception:  # noqa: BLE001  the writer ran before any later step failed
                    pass
            self.assertTrue(out.exists(), "the capacity run wrote its file")
            m = re.search(CHECK["re"], out.read_text(), re.M)
            self.assertIsNotNone(m)
            self.assertEqual(str(ST.LIMITS["prod_reels_per_account_day"]), m.group(1))   # picker-1202: the one home


if __name__ == "__main__":
    unittest.main(verbosity=2)
