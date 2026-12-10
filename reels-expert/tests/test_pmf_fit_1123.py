"""fitladder-1123: pmf_ladder carries the fit ladder per model (Vincent only), on her live position's funnel window (C)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import pmf_ladder as P  # noqa: E402

M = {"id": "M1", "name": "Scarlett", "status": "live", "offer_source": "business_state"}
M2 = {"id": "M2", "name": "Vivian", "status": "live"}
FL = {"accounts": {"rows": []}, "stage_a": [], "production": [], "positioning": []}
LIVE = {"profile_visits": 69, "link_taps": 22, "bridge_visits": 10, "bridge_clicks": 8, "stacked_visitors": 8, "subscribers": 0}


class Fit(unittest.TestCase):
    def test_vincent_gets_fit_elle_does_not(self):
        out = P.ladder(M, {}, FL, [], {}, "Vincent", None, {"M1": (LIVE, "since POS-01")})
        self.assertIsInstance(out["fit"], dict)
        self.assertEqual(out["fit"]["funnel_note"], "since POS-01")
        self.assertEqual(len(out["fit"]["gates"]), 8)   # ladsplit-1124: 7 judged + plumbing
        self.assertIsNone(P.ladder(M, {}, FL, [], {}, "Elle", None, {"M1": (LIVE, "x")})["fit"])

    def test_no_funnel_says_not_read(self):
        out = P.ladder(M, {}, FL, [], {}, "Vincent")
        self.assertIn("not read", out["fit"]["funnel_note"])


class Window(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.orig = P.STATE
        P.STATE = Path(self.d)

    def tearDown(self):
        P.STATE = self.orig

    def put(self, obj):
        (Path(self.d) / "steer.json").write_text(json.dumps(obj), encoding="utf-8")

    def test_first_position_reads_all_of_production(self):
        self.put({"live": {"pos": "POS-01", "live_at": "2026-11-15T21:06:32Z", "adopted": True}})
        self.assertEqual(P._pos_window(M)[0], "all")

    def test_later_position_reads_from_its_go_live_day(self):
        self.put({"live": {"pos": "POS-02", "live_at": "2026-12-01T00:00:00Z"}, "history": [{"to": {"pos": "POS-02"}}]})
        key, note = P._pos_window(M)
        self.assertEqual(key, "2026-12-01")
        self.assertIn("POS-02", note)

    def test_other_model_slot(self):
        self.put({"live": {"pos": "POS-01", "adopted": True}, "models": {"M2": {"live": {"pos": "POS-03", "live_at": "2026-12-05"}, "history": [1]}}})
        self.assertEqual(P._pos_window(M2)[0], "2026-12-05")
        self.put({"live": {"pos": "POS-01", "adopted": True}})
        self.assertEqual(P._pos_window(M2), (None, "no position live"))


if __name__ == "__main__":
    unittest.main()
