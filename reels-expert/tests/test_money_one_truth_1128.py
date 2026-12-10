"""ap1128 Task 1.5 (owner D3: Stacked signups are the money truth): stacked_net fills by_test / by_reel / by_month from the posts it
receives, untraced NET stays untraced (never spread to an account or Test), the readers move from net_attribution.json to stacked_net,
and a compare helper says how far the old click model and stacked_net differ. Stubs and temp files only, never live state."""
import json
import re
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import stacked_net as SN  # noqa: E402

NOW = datetime(2026, 11, 28, 6, 0, tzinfo=timezone.utc)
LINKS = [{"code": "AAA", "name": "IG1", "createdAt": "2026-10-01T00:00:00Z",
          "series": [{"day": "2026-11-10", "signups": 1}, {"day": "2026-10-20", "signups": 1}]},
         {"code": "SSS", "name": "Shared", "createdAt": "2026-10-01T00:00:00Z", "series": [{"day": "2026-11-15", "signups": 1}]}]
PROFILES = [{"id": "acct_A", "stacked_link_match": ["IG1"]},
            {"id": "acct_B", "stacked_link_match": ["Shared"]}, {"id": "acct_C", "stacked_link_match": ["Shared"]}]
TESTS = [{"id": "camp_1", "profile_id": "acct_A", "created": "2026-11-01T00:00:00", "evidence_domain": "reel",
          "strategy_cluster": {"id": "C5", "label": "Direct"},
          "qualification_read": {"rows": [{"post_id": "p1", "views": 750000}, {"post_id": "p2", "views": 250000}]}}]
POSTS = [{"test_id": "camp_1", "rv_id": "RV1", "zernio_post_id": "p1", "published_at": "2026-11-09T10:00:00Z"},
         {"test_id": "camp_1", "rv_id": "RV2", "zernio_post_id": "p2", "published_at": "2026-11-09T12:00:00Z"}]


def ledger():
    m = [{"fan": "f1", "joinedAt": "2026-11-10T08:00:00Z"},      # signup on IG1 that day -> acct_A, camp_1 live
         {"fan": "f2", "joinedAt": "2026-10-20T08:00:00Z"},      # IG1 signup in October, before camp_1 -> account, no Test
         {"fan": "f3", "joinedAt": "2026-11-15T08:00:00Z"},      # shared link -> stays at link level
         {"fan": "f4", "joinedAt": "2026-11-20T08:00:00Z"}]      # no signal -> not traced
    tx = [{"fan": "f1", "at": "2026-11-11T00:00:00Z", "net": 100.0, "type": "ppv_message"},
          {"fan": "f2", "at": "2026-10-21T00:00:00Z", "net": 40.0, "type": "tip"},
          {"fan": "f2", "at": "2026-11-02T00:00:00Z", "net": 10.0, "type": "tip"},
          {"fan": "f3", "at": "2026-11-16T00:00:00Z", "net": 30.0, "type": "tip"},
          {"fan": "f4", "at": "2026-11-21T00:00:00Z", "net": 20.0, "type": "tip"}]
    return {"creators": [{"links": LINKS, "members": m, "transactions": tx}]}


def build(posts=POSTS):
    return SN.build(ledger(), PROFILES, {}, TESTS, {}, None, now=NOW, posts=posts)


class StackedNetFills(unittest.TestCase):
    def test_by_test_filled_from_the_account_and_the_live_test(self):
        out = build()
        self.assertIn("camp_1", out["by_test"])
        t = out["by_test"]["camp_1"]
        self.assertEqual(100.0, t["net"])
        self.assertEqual("acct_A", t["account_id"])
        self.assertEqual(1000000.0, t["views"])
        self.assertEqual(100.0, t["net_per_1m_views"])

    def test_by_reel_filled_when_posts_are_given(self):
        self.assertEqual({"RV1": 75.0, "RV2": 25.0}, build()["by_reel"])
        self.assertEqual({}, build(posts=None)["by_reel"], "no posts, no Reel credit")

    def test_untraced_and_shared_net_never_spread_to_an_account_or_test(self):
        out = build()
        self.assertEqual(100.0, sum(v["net"] for v in out["by_test"].values()), "f2 joined before camp_1; f3 shared; f4 none")
        accts = {r["account_id"]: r["net"] for r in out["by_account"]}
        self.assertEqual({"acct_A": 150.0}, accts)

    def test_by_month_is_ict_calendar_month_with_not_traced_kept(self):
        bm = build()["by_month"]
        self.assertEqual(40.0, bm["2026-10"]["net"])
        self.assertEqual({"acct_A": 40.0}, bm["2026-10"]["by_account"])
        nov = bm["2026-11"]
        self.assertEqual(160.0, nov["net"])
        self.assertEqual({"acct_A": 110.0}, nov["by_account"])
        self.assertEqual(110.0, nov["traced_account"])
        self.assertEqual(50.0, nov["not_traced"], "shared $30 + no signal $20 stay not traced")

    def test_build_twice_is_the_same(self):
        a, b = build(), build()
        for k in ("by_test", "by_reel", "by_month", "by_account"):
            self.assertEqual(a[k], b[k])


class LegacyView(unittest.TestCase):
    def test_as_attribution_has_the_old_shape_from_the_new_source(self):
        v = SN.as_attribution(build())
        c = v["coverage"]
        self.assertEqual(200.0, c["net_total"])
        self.assertEqual(150.0, c["net_attributed"])
        self.assertEqual(50.0, c["net_unattributed"])
        self.assertEqual({"acct_A": 150.0}, v["by_account"])
        self.assertEqual(100.0, v["by_test"]["camp_1"]["net"])
        self.assertEqual("stacked_net", v["source"])

    def test_as_attribution_tolerates_a_missing_or_half_written_file(self):
        with tempfile.TemporaryDirectory() as d:
            old = SN.OUT
            try:
                SN.OUT = Path(d) / "none.json"
                v = SN.as_attribution()
                (Path(d) / "half.json").write_text('{"at": "2026', encoding="utf-8")
                SN.OUT = Path(d) / "half.json"
                h = SN.as_attribution()
            finally:
                SN.OUT = old
        for x in (v, h):
            self.assertIsNone(x["at"])
            self.assertEqual({}, x["by_test"])
            self.assertIsNone(x["coverage"].get("net_total"))


class Compare(unittest.TestCase):
    def test_compare_reports_the_gap(self):
        sn = build()
        na = {"at": "2026-11-28T05:00:00Z", "coverage": {"net_total": 200.0, "net_attributed": 80.0},
              "by_account": {"acct_A": 50.0, "acct_B": 30.0}}
        r = SN.compare(na, sn, {"days": [{"usd": 150.0}], "today_so_far": {"usd": 10.0}})
        self.assertEqual(70.0, r["traced"]["diff"])
        self.assertAlmostEqual(46.7, r["traced"]["diff_pct"], places=1)
        self.assertTrue(r["over_10pct"])
        rows = {x["account_id"]: x for x in r["by_account"]}
        self.assertEqual(100.0, rows["acct_A"]["diff"])
        self.assertIsNone(rows["acct_B"]["stacked_net"])
        self.assertEqual(160.0, r["revenue_daily"]["total"])

    def test_compare_with_a_missing_side_says_so(self):
        r = SN.compare({}, build(), {})
        self.assertIsNone(r["traced"]["diff"])
        self.assertFalse(r["over_10pct"])
        self.assertIn("net_attribution", r["missing"])


class Readers(unittest.TestCase):
    """Every reader we own reads stacked_net, not net_attribution.json."""
    def test_no_owned_reader_loads_net_attribution_json(self):
        pat = re.compile(r"(_load\(|\.j\(|STATE /)[^\n]*net_attribution\.json")
        for f in ("tests_report.py", "conquer_view.py", "net_weekly.py", "system_tracker.py"):
            src = (ROOT / "core" / f).read_text(encoding="utf-8")
            self.assertEqual([], pat.findall(src), f)

    def test_net_weekly_builds_from_stacked(self):
        import net_weekly as NW
        old = NW.STATE
        with tempfile.TemporaryDirectory() as d:
            NW.STATE = Path(d)
            try:
                out = NW.build(na=SN.as_attribution(build()), camps=TESTS, now=NOW, c=NW.DEFAULTS)
            finally:
                NW.STATE = old
        self.assertEqual([("acct_A", 150.0)], [(r["account"], r["net"]) for r in out["by_account"]])
        self.assertEqual(150.0, out["source"]["net_traced"])
        self.assertEqual(200.0, out["source"]["net_total"])

    def test_conquer_money_block_reads_stacked(self):
        import conquer_view as CV
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "stacked_net.json"
            p.write_text(json.dumps(build()), encoding="utf-8")
            old = SN.OUT
            SN.OUT = p
            try:
                mb, _ = CV.money_block(NOW)
            finally:
                SN.OUT = old
        self.assertEqual(200.0, mb["net_total"])
        self.assertEqual(150.0, mb["net_traced"])
        self.assertEqual(["acct_A"], [r["ref"] for r in mb["rows"]])

    def test_tests_report_nets_come_from_stacked(self):
        import tests_report as TR
        self.assertTrue(hasattr(TR, "_nets"))
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "stacked_net.json"
            p.write_text(json.dumps(build()), encoding="utf-8")
            old = SN.OUT
            SN.OUT = p
            try:
                nets = TR._nets()
            finally:
                SN.OUT = old
        self.assertEqual(100.0, nets["camp_1"]["net"])

    def test_system_tracker_fallback_reads_stacked(self):
        import system_tracker as ST

        class Cx:
            def __init__(self):
                self.seen = set()

            def j(self, name):
                self.seen.add(name)
                return {"stacked_net.json": {"coverage": {"net_total": 200.0, "net_traced_account": 150.0, "fans": 4,
                                                          "by_method": {"stacked_signup": 3}}}}.get(name)
        cx = Cx()
        r = ST._traced(cx, {"yellow_below_pct": 80})
        self.assertNotIn("net_attribution.json", cx.seen)
        self.assertEqual(75.0, r["value"])
        self.assertEqual("yellow", r["status"])


if __name__ == "__main__":
    unittest.main()
