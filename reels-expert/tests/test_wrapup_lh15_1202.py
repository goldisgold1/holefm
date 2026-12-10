"""wrapup-1202 C-LH15: one read-access policy for the state folder and a check that reports every mismatch and never changes a
permission. Temp folders only; the connector's read test is injected (live: core/read_access._gateway_can_read reads as uid hole-mcp)."""
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import read_access as RA  # noqa: E402

POL = {"bot_read": {"gateway": {"files": ["a.json", "b.json"]}, "sync": {"files": ["day_plan.md", "rules_of_record.md"]}},
       "owner_only": {"files": ["owner_pnl.json"]}, "server_only": {"files": [".x_token.sha256"]}}
UNIT = "[Path]\nPathChanged=/home/admin/reels-expert/state/a.json\nPathChanged=/home/admin/reels-expert/state/b.json\n"
SYNC = "for f in day_plan.md rules_of_record.md; do\n  install ...\ndone\n"


class Check(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="lh15_"))
        self.addCleanup(shutil.rmtree, self.d, True)
        for n, mode in (("a.json", 0o640), ("b.json", 0o640), ("c.json", 0o644), ("hidden.json", 0o600),
                        ("owner_pnl.json", 0o600), (".x_token.sha256", 0o600), ("day_plan.md", 0o644)):
            (self.d / n).write_text("{}", encoding="utf-8")
            os.chmod(self.d / n, mode)
        self.readable = {"a.json", "b.json", "c.json", "day_plan.md"}
        self.acl = set()

    def run_check(self, pol=POL, unit=UNIT, sync=SYNC):
        return RA.check(pol, self.d, unit, sync, lambda ps: {p.name for p in ps if p.name in self.readable},
                        lambda p: p.name in self.acl, owner_uid=os.getuid())

    def rules(self, rep):
        return {(m["file"], m["rule"], m["found"]) for m in rep["mismatches"]}

    def test_clean_state_is_ok_and_lists_the_unclassified(self):
        rep = self.run_check()
        self.assertTrue(rep["ok"], rep["mismatches"])
        self.assertEqual(rep["unclassified_unreadable"], ["hidden.json"])   # a bot asking for it gets defaults: needs a decision
        self.assertFalse(rep["changes_permissions"])

    def test_a_gateway_file_bots_cannot_read(self):
        self.readable.discard("b.json")   # e.g. rewritten 0600 by an atomic write and the ACL not re-applied
        self.assertIn(("b.json", "gateway", "not readable by hole-mcp"), self.rules(self.run_check()))

    def test_the_hand_kept_watch_list_drifts(self):
        rep = self.run_check(unit=UNIT.replace("PathChanged=/home/admin/reels-expert/state/b.json\n", "")
                             + "PathChanged=/home/admin/reels-expert/state/zz.json\n")
        r = self.rules(rep)
        self.assertIn(("b.json", "gateway", "not watched by hole-mcp-state-acl.path"), r)
        self.assertIn(("zz.json", "gateway", "watched but not in the policy"), r)

    def test_sync_list_must_match_both_ways(self):
        r = self.rules(self.run_check(sync="for f in day_plan.md owner_pnl.json; do\n"))
        self.assertIn(("owner_pnl.json", "sync", "synced to the bot server but not in the policy"), r)
        self.assertIn(("rules_of_record.md", "sync", "in the policy but not synced"), r)
        self.assertIn(("owner_pnl.json", "owner_only", "on a bot list"), r)

    def test_owner_file_opened_up_is_reported_and_never_fixed(self):
        os.chmod(self.d / "owner_pnl.json", 0o644)
        self.readable.add("owner_pnl.json")
        self.acl.add(".x_token.sha256")
        r = self.rules(self.run_check())
        self.assertIn(("owner_pnl.json", "owner_only", f"mode 0o644 uid {os.getuid()}"), r)
        self.assertIn(("owner_pnl.json", "owner_only", "readable by hole-mcp"), r)
        self.assertIn((".x_token.sha256", "server_only", "an ACL entry"), r)
        self.assertEqual(stat.S_IMODE((self.d / "owner_pnl.json").stat().st_mode), 0o644)   # report only, nothing changed

    def test_owner_file_on_a_bot_list(self):
        pol = json.loads(json.dumps(POL))
        pol["bot_read"]["gateway"]["files"].append("owner_pnl.json")
        self.assertIn(("owner_pnl.json", "owner_only", "on a bot list"), self.rules(self.run_check(pol=pol)))

    def test_parsers(self):
        self.assertEqual(RA.watched(UNIT + "PathChanged=/etc/other.conf\n"), {"a.json", "b.json"})
        self.assertEqual(RA.sync_files(SYNC), {"day_plan.md", "rules_of_record.md"})


class ThePolicyFile(unittest.TestCase):
    def test_owner_pnl_is_owner_only_and_on_no_bot_list(self):
        pol = RA.load_policy(ROOT / "state" / "read_access_policy.json") if (ROOT / "state" / "read_access_policy.json").exists() \
            else RA.load_policy(Path(__file__).resolve().parent / "read_access_policy.json")
        gw, sy, own, srv = RA._lists(pol)
        self.assertIn("owner_pnl.json", own)
        self.assertIn("owner_finance.json", own)
        self.assertFalse((own | srv) & (gw | sy))
        self.assertIn("never a blanket default read", pol["decided"].lower())


if __name__ == "__main__":
    unittest.main()
