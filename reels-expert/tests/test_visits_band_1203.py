"""judge-1203 part 3: gate 2 (profile visits) is a band and a vertical read counts only with 3,000+ reach.
Vincent Dec 3: "it should be at 2.5% but if its around 2% its fine ... if it drop below like 1.5% then theres a problem"; "ok" to 3,000+.
Pure functions only. Run: .venv/bin/python -m unittest tests.test_visits_band_1203"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
_TMP = Path(tempfile.mkdtemp(prefix="vb-"))
(_TMP / "upstream.json").write_text(json.dumps({"switches": {"money_guard": True}, "settings": {"persona_versions_before_drop": 3}}))
os.environ.setdefault("UPBANK_STATE_DIR", str(_TMP))

import fit_ladder as FL  # noqa: E402
import market_desire as MD  # noqa: E402
import persona_reads as PR  # noqa: E402
import pmf_ladder as PL  # noqa: E402


def rs(cluster, version, n, pvr, reach=1000, us=40):
    return [{"cluster": cluster, "version": version, "us_pct": us, "reach": reach, "profile_visits": round(pvr * reach), "read_72h": True}
            for _ in range(n)]


class Band(unittest.TestCase):
    def test_band_edges(self):
        cases = [(3.1, "target"), (2.5, "target"), (2.1, "fine"), (2.0, "fine"), (1.9, "watch"), (1.5, "watch"), (1.4, "problem")]
        for pct, band in cases:
            self.assertEqual(band, FL.visits_band(pct, 5000)["band"], pct)
        self.assertTrue(FL.visits_band(2.0, 5000)["ok"])
        self.assertTrue(FL.visits_band(1.2, 5000)["problem"])

    def test_reach_floor_and_missing(self):
        self.assertEqual("not_measured", FL.visits_band(4.0, 2999)["band"])
        self.assertFalse(FL.visits_band(4.0, 2999)["counts"])
        self.assertEqual("not_measured", FL.visits_band(None, 9000)["band"])
        self.assertEqual("not_measured", FL.visits_band(2.0, None)["band"])
        self.assertTrue(FL.visits_band(1.0, 3000)["counts"])


class PersonaDiagnosis(unittest.TestCase):
    def test_about_2pct_fits(self):
        d = PR.diagnose(PR.diag_grid(rs("C5", 1, 9, 0.021) + rs("C2", 1, 9, 0.022)), [1])
        self.assertEqual("fits", d["verdict"], d)

    def test_watch_band_takes_no_action(self):
        d = PR.diagnose(PR.diag_grid(rs("C5", 1, 9, 0.017) + rs("C2", 1, 9, 0.03)), [1])
        self.assertEqual("watch", d["verdict"], d)
        self.assertEqual(["C5"], d["watch"])

    def test_under_1_5_is_the_problem(self):
        d = PR.diagnose(PR.diag_grid(rs("C5", 1, 9, 0.012) + rs("C2", 1, 9, 0.013)), [1])
        self.assertEqual("look", d["verdict"], d)
        d = PR.diagnose(PR.diag_grid(rs("C5", 1, 9, 0.012) + rs("C2", 1, 9, 0.021)), [1])
        self.assertEqual(("cluster", ["C5"]), (d["verdict"], d.get("swap")), d)

    def test_a_read_under_3000_reach_never_counts(self):
        d = PR.diagnose(PR.diag_grid(rs("C5", 1, 9, 0.01, reach=300) + rs("C2", 1, 9, 0.01, reach=300)), [1])
        self.assertEqual("wait", d["verdict"], d)
        self.assertIn("3,000", d["why"])


class PosStatus(unittest.TestCase):
    def test_pos_split(self):
        cs = [{"cluster": "A", "pvr": 2.1, "pvr_reach": 4000}, {"cluster": "B", "pvr": 1.7, "pvr_reach": 4000},
              {"cluster": "C", "pvr": 1.2, "pvr_reach": 4000}, {"cluster": "D", "pvr": 5.0, "pvr_reach": 1200}]
        read, hi, lo, watch = MD.pos_split(cs)
        self.assertEqual((["A", "B", "C"], ["A"], ["C"], ["B"]), tuple([c["cluster"] for c in x] for x in (read, hi, lo, watch)))


class Ladder(unittest.TestCase):
    def test_position_counts(self):
        cs = [{"pvr": 2.1, "reach": 4000}, {"pvr": 1.7, "reach": 4000}, {"pvr": 1.2, "reach": 4000}, {"pvr": 3.0, "reach": 900},
              {"pvr": None, "reach": 9000}]
        self.assertEqual((1, 1, 1, 1), PL.position_counts(cs))


if __name__ == "__main__":
    unittest.main()
