"""ap1128 P Task 5 (owner decision D3, Nov 28: Stacked signups are the money truth): the autoloop's status reads NET attribution from
stacked_net (as_attribution), never the old click model (net_attribution.json).
Run: .venv/bin/python -m unittest tests.test_autoloop_attr_ap1128
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import autoloop as A  # noqa: E402
import net_attribution as NA  # noqa: E402
import stacked_net as SN  # noqa: E402

SN_DOC = {"at": "2026-11-28T10:00:00Z", "coverage": {"net_total": 500.0, "net_traced_account": 420.0, "fans": 12},
          "by_account": [{"account_id": "acc1", "net": 420.0}],
          "by_test": {"camp_1": {"net": 300.0, "views": 1000000, "net_per_1m_views": 300.0, "account_id": "acc1", "cluster": "C1"}}}
NA_DOC = {"at": "2026-11-27T10:00:00Z", "coverage": {"net_total": 999.0, "net_attributed": 1.0}, "by_account": {"old": 1.0}}


class AttributionIsStacked(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="attr-"))
        (self.d / "sn.json").write_text(json.dumps(SN_DOC))
        (self.d / "na.json").write_text(json.dumps(NA_DOC))
        self.p = [mock.patch.object(SN, "OUT", self.d / "sn.json"), mock.patch.object(NA, "OUT", self.d / "na.json")]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def test_source_is_stacked_net(self):
        r = A._attribution()
        self.assertEqual(r.get("source"), "stacked_net")
        self.assertEqual(r["coverage"]["net_total"], 500.0)
        self.assertEqual(r["coverage"]["net_attributed"], 420.0)
        self.assertEqual(r["coverage"]["net_unattributed"], 80.0)
        self.assertEqual(r["by_account"], {"acc1": 420.0})
        self.assertEqual(r["by_test"]["camp_1"]["net"], 300.0)

    def test_old_click_model_is_not_read(self):
        r = A._attribution()
        self.assertNotIn("old", r.get("by_account") or {})
        self.assertNotEqual((r.get("coverage") or {}).get("net_total"), 999.0)

    def test_missing_file_gives_empty_fields_not_zeros(self):
        (self.d / "sn.json").unlink()
        r = A._attribution()
        self.assertIsNone(r["coverage"]["net_total"])
        self.assertEqual(r["by_account"], {})

    def test_status_carries_it(self):
        with mock.patch.object(A, "_attribution", wraps=A._attribution) as w:
            out = A._safe(A._attribution)
        self.assertTrue(w.called)
        self.assertEqual(out.get("source"), "stacked_net")


if __name__ == "__main__":
    unittest.main()
