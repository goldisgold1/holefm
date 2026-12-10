"""money2-1202 (found while proving C-MN01/02/11 on Dec 2 01:05 CET: Stacked answered every tracking-link analytics call with an error,
read=False on all 18 links): a per-fan read whose link analytics were not read must never overwrite the last good stacked_net.json
(every fan would fall to "none" or a visitor estimate). The ledger-only file (revenue_daily.json) is still written; the failure is
recorded in state/stacked_net_health.json. Temp state, stubbed modules, no Stacked call."""
import json
import sys
import tempfile
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import stacked_net as SN  # noqa: E402


def data(read=True):
    ln = {"code": "AAA", "name": "IG1", "createdAt": "2026-10-01T00:00:00Z", "read": read,
          "series": [{"day": "2026-11-10", "signups": 1}] if read else []}
    return {"creators": [{"links": [ln], "members": [{"fan": "f1", "joinedAt": "2026-11-10T08:00:00Z"}],
                          "transactions": [{"fan": "f1", "at": "2026-11-11T00:00:00Z", "net": 100.0, "type": "tip"}]}]}


class UnreadLinks(unittest.TestCase):
    def run_once(self, d):
        tmp = Path(tempfile.mkdtemp(prefix="snu-"))
        good = {"at": "2026-12-01T23:12:04Z", "coverage": {"by_method": {"stacked_signup": 4}}}
        (tmp / "stacked_net.json").write_text(json.dumps(good))
        stubs = {"bridge_admin": types.SimpleNamespace(get_config=lambda: (500, {})),
                 "state": types.SimpleNamespace(get_campaigns=lambda: []),
                 "ops_view": types.SimpleNamespace(_handles=lambda: {}),
                 "stacked_fans": types.SimpleNamespace(build=lambda d, o: None, write=lambda x: None)}
        with mock.patch.dict(sys.modules, stubs), mock.patch.object(SN, "fetch", lambda: d), \
                mock.patch.object(SN, "STATE", tmp), mock.patch.object(SN, "OUT", tmp / "stacked_net.json"), \
                mock.patch.object(SN, "DAILY", tmp / "revenue_daily.json"), mock.patch.object(SN, "HEALTH", tmp / "stacked_net_health.json"), \
                mock.patch.object(SN, "_profiles", lambda: [{"id": "acct_A", "stacked_link_match": ["IG1"]}]):
            SN.run()
        return tmp, good

    def test_unread_link_analytics_keep_the_last_good_file(self):
        tmp, good = self.run_once(data(read=False))
        self.assertEqual(good, json.loads((tmp / "stacked_net.json").read_text()))
        h = json.loads((tmp / "stacked_net_health.json").read_text())
        self.assertEqual(1, h["unread_links"])
        self.assertTrue((tmp / "revenue_daily.json").exists(), "the ledger-only day file is still written")

    def test_a_full_read_writes_and_clears_the_failure(self):
        tmp, good = self.run_once(data(read=True))
        out = json.loads((tmp / "stacked_net.json").read_text())
        self.assertNotEqual(good, out)
        self.assertEqual({"stacked_signup": 1}, out["coverage"]["by_method"])
        self.assertEqual(0, json.loads((tmp / "stacked_net_health.json").read_text())["unread_links"])


if __name__ == "__main__":
    unittest.main()
