"""Dec 1 2026 (owner: NET traces to the account only, NET per calendar month, money never reaches the COO): core/unit_money.py turns
each ICT month into NET, generation spend and NET minus spend per model, and write() (reels-unit-money.timer, hourly at :20 after the
:12 stacked_net read) keeps them in state/unit_money.json. A source that was read and holds nothing is 0; a source that was not read
is None, never 0. Stubs and temp folders only, never live state."""
import io
import json
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import unit_money as UM  # noqa: E402

NOV = datetime(2026, 11, 10, 5, 0, tzinfo=timezone.utc).timestamp()
PROFILES = [{"id": "acct_A", "ig_handle": "acct.a"}, {"id": "acct_B", "ig_handle": "acct.b"}, {"id": "chan_T", "handle": "Telegram"}]
MODELS = [{"id": "M1", "name": "Scarlett", "accounts": [{"id": "acct_A"}, {"id": "acct_B"}]},
          {"id": "M2", "name": "Vivian", "accounts": []}]
JOBS = {"job-a": {"account": "acct.a"}, "job-b": {"account": "acct.b"}, "job-s": {"account": "stories-shared"}}
STAGE = [("job-a", NOV, {"stage": "video", "status": "done", "ec_id": "E1", "variables": {"cost_usd": "4"}}),
         ("job-b", NOV, {"stage": "video", "status": "done", "ec_id": "E1", "variables": {"cost_usd": "1", "kling_credits": 50}}),
         ("job-s", NOV, {"stage": "story", "status": "done", "ec_id": "E1", "variables": {"cost_usd": "0.5"}})]
SN_AT = "2026-12-01T10:12:00Z"     # Dec 1 17:12 ICT: this read covers December, which has no sale yet
SN = {"at": SN_AT,
      "by_month": {"2026-10": {"net": 40.0, "traced_account": 40.0, "not_traced": 0.0, "by_account": {"acct_A": 40.0}},
                   "2026-11": {"net": 160.0, "traced_account": 130.0, "not_traced": 30.0,
                               "by_account": {"acct_A": 110.0, "chan_T": 20.0}}}}
COSTS = {"items": [{"name": "tool", "usd_month": 100}]}
NOW = datetime(2026, 12, 1, 10, 20, tzinfo=timezone.utc)


def src(**kw):
    s = dict(stage_rows=list(STAGE), ws_rows=[], jobs=dict(JOBS), profiles=list(PROFILES), tests=[], models=list(MODELS),
             sn=json.loads(json.dumps(SN)), costs=COSTS)
    s.update(kw)
    return s


def month(m="2026-11", **kw):
    return UM.month_summary(UM.build(m, **src(**kw)))


def by_model(s):
    return {x["model_id"]: x for x in s["models"]}


class PerModelMonth(unittest.TestCase):
    def test_net_spend_and_net_minus_spend_per_model(self):
        m = by_model(month())
        self.assertEqual({"net": 110.0, "spend": 5.0, "net_minus_spend": 105.0},
                         {k: m["M1"][k] for k in ("net", "spend", "net_minus_spend")}, "her accounts' traced NET minus their jobs' $")
        self.assertEqual({"higgsfield": None, "kling": 50.0}, m["M1"]["credits_not_in_spend"], "credits have no $: beside spend")

    def test_month_read_but_nothing_for_her_is_zero_not_empty(self):
        m = by_model(month())["M2"]
        self.assertEqual((0.0, 0.0, 0.0), (m["net"], m["spend"], m["net_minus_spend"]))

    def test_account_with_no_model_is_its_own_line(self):
        m = by_model(month())[None]
        self.assertEqual((20.0, 0.0, 20.0), (m["net"], m["spend"], m["net_minus_spend"]))

    def test_not_traced_and_business_lines_and_they_add_up(self):
        s = month()
        self.assertEqual((30.0, 0.5, 29.5), tuple(s["not_traced"][k] for k in ("net", "spend", "net_minus_spend")))
        self.assertEqual((160.0, 5.5, 154.5), tuple(s["business"][k] for k in ("net", "spend", "net_minus_spend")))
        self.assertEqual(100.0, s["business"]["fixed_tools_month_usd"], "fixed tools shown business-wide, never split")
        for k in ("net", "spend"):
            self.assertAlmostEqual(s["business"][k], sum(x[k] for x in s["models"]) + s["not_traced"][k], places=2, msg=k)

    def test_month_the_read_covers_with_no_sale_is_a_measured_zero(self):
        s = month("2026-12")
        self.assertEqual([], s["missing"])
        self.assertEqual((0.0, 0.0, 0.0), tuple(s["business"][k] for k in ("net", "spend", "net_minus_spend")))
        self.assertEqual(0.0, by_model(s)["M1"]["net"])

    def test_month_the_read_has_not_reached_is_unknown(self):
        sn = {"at": "2026-11-30T10:12:00Z", "by_month": SN["by_month"]}     # Nov 30 17:12 ICT: December not read yet
        s = month("2026-12", sn=sn)
        self.assertIsNone(s["business"]["net"])
        self.assertIsNone(by_model(s)["M1"]["net"])
        self.assertIsNone(by_model(s)["M1"]["net_minus_spend"])
        self.assertEqual(0.0, by_model(s)["M1"]["spend"], "spend was read: still known")
        self.assertTrue(any("stacked_net" in x for x in s["missing"]))

    def test_unreadable_spend_source_makes_spend_and_the_difference_unknown(self):
        for kw in ({"stage_rows": None}, {"ws_rows": None}):
            m = by_model(month(**kw))["M1"]
            self.assertIsNone(m["spend"], kw)
            self.assertIsNone(m["net_minus_spend"], kw)
            self.assertEqual(110.0, m["net"], kw)

    def test_build_is_still_pure(self):
        with tempfile.TemporaryDirectory() as d:
            old = UM.STATE
            UM.STATE = Path(d)
            try:
                UM.build("2026-11", **src())
            finally:
                UM.STATE = old
            self.assertEqual([], list(Path(d).iterdir()))


class SpendCoverage(unittest.TestCase):
    """The spend records (bridge stage reports, WaveSpeed ledger) start on one day; before it spend is unknown, not 0."""

    def test_month_before_the_first_spend_record_is_unknown(self):
        s = month("2026-10", spend_from="2026-11-05")
        m = by_model(s)["M1"]
        self.assertEqual((40.0, None, None), (m["net"], m["spend"], m["net_minus_spend"]))
        self.assertIsNone(s["business"]["spend"])
        self.assertTrue(any("2026-11-05" in x for x in s["missing"]))

    def test_month_the_records_start_in_is_kept_and_flagged_partial(self):
        s = month("2026-11", spend_from="2026-11-05")
        self.assertEqual(5.0, by_model(s)["M1"]["spend"])
        self.assertTrue(s["spend_partial"])
        self.assertTrue(any("part of the month" in x for x in s["missing"]))

    def test_later_month_or_records_from_the_first_day_are_whole(self):
        for f in ("2026-10-18", "2026-11-01"):
            s = month("2026-11", spend_from=f)
            self.assertFalse(s["spend_partial"], f)
            self.assertEqual([], s["missing"], f)

    def test_load_sources_reads_the_first_record_day_in_ict(self):
        import sqlite3
        import goal_models as GM
        with tempfile.TemporaryDirectory() as d:
            b, w = Path(d) / "bridge.sqlite", Path(d) / "ledger.sqlite"
            db = sqlite3.connect(b)
            db.execute("CREATE TABLE events (id INTEGER PRIMARY KEY, job_id TEXT, ts REAL, kind TEXT, data TEXT)")
            db.execute("CREATE TABLE jobs (job_id TEXT, payload TEXT)")
            first = datetime(2026, 10, 18, 20, 0, tzinfo=timezone.utc).timestamp()      # Oct 19 03:00 ICT
            db.execute("INSERT INTO events (job_id, ts, kind, data) VALUES ('job-a', ?, 'stage', '{}')", (first,))
            db.commit()
            db.close()
            db = sqlite3.connect(w)
            db.execute("CREATE TABLE runs (budget_key TEXT, price_micros INTEGER, status TEXT, created_at TEXT)")
            db.execute("INSERT INTO runs VALUES ('job-a', 1, 'completed', '2026-10-20T01:00:00Z')")
            db.commit()
            db.close()
            saved = (UM.STATE, UM.BRIDGE_DB, UM.PAID_LEDGER, GM.STUB)
            UM.STATE, UM.BRIDGE_DB, UM.PAID_LEDGER, GM.STUB = Path(d), b, w, MODELS
            try:
                got = UM.load_sources("2026-11")["spend_from"]
            finally:
                UM.STATE, UM.BRIDGE_DB, UM.PAID_LEDGER, GM.STUB = saved
        self.assertEqual("2026-10-19", got)


class Months(unittest.TestCase):
    def test_first_stacked_month_through_the_current_ict_month(self):
        self.assertEqual(["2026-10", "2026-11", "2026-12"], UM.months_through(SN, NOW))

    def test_current_month_is_ict_not_utc(self):
        late_nov_utc = datetime(2026, 11, 30, 18, 0, tzinfo=timezone.utc)      # Dec 1 01:00 ICT
        self.assertEqual("2026-12", UM.months_through(SN, late_nov_utc)[-1])

    def test_no_stacked_read_gives_the_current_month_only(self):
        self.assertEqual(["2026-12"], UM.months_through({}, NOW))

    def test_a_bad_month_key_cannot_make_the_loop_run_away(self):
        sn = {"at": SN_AT, "by_month": {"1970-01": {}, "junk": {}, **SN["by_month"]}}
        self.assertLessEqual(len(UM.months_through(sn, NOW)), 36)


class Writer(unittest.TestCase):
    def test_writes_every_month_to_one_file_atomically(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "unit_money.json"
            res = UM.write(now=NOW, path=p, src=src())
            self.assertEqual([p], list(Path(d).iterdir()), "one file, no temp file left")
            disk = json.loads(p.read_text(encoding="utf-8"))
            self.assertEqual(res, disk)
            self.assertEqual(["2026-10", "2026-11", "2026-12"], [m["month"] for m in disk["months"]])
            self.assertEqual(105.0, by_model(disk["months"][1])["M1"]["net_minus_spend"])
            self.assertEqual(40.0, by_model(disk["months"][0])["M1"]["net"])
            self.assertTrue(disk["owner_only"])

    def test_twice_is_the_same(self):
        with tempfile.TemporaryDirectory() as d:
            a = UM.write(now=NOW, path=Path(d) / "a.json", src=src())
            b = UM.write(now=NOW, path=Path(d) / "a.json", src=src())
            self.assertEqual(a, b)

    def test_an_old_stacked_read_is_flagged_not_hidden(self):
        with tempfile.TemporaryDirectory() as d:
            fresh = UM.write(now=NOW, path=Path(d) / "a.json", src=src())
            late = UM.write(now=datetime(2026, 12, 1, 15, 20, tzinfo=timezone.utc), path=Path(d) / "a.json", src=src())
        self.assertEqual([], fresh["warnings"])
        self.assertTrue(any("stacked_net" in w for w in late["warnings"]))
        self.assertEqual(5.1, late["stacked_net_age_h"])

    def test_missing_stacked_read_still_writes_and_names_it(self):
        with tempfile.TemporaryDirectory() as d:
            res = UM.write(now=NOW, path=Path(d) / "a.json", src=src(sn={}))
        self.assertEqual(["2026-12"], [m["month"] for m in res["months"]])
        self.assertIsNone(res["months"][0]["business"]["net"])
        self.assertTrue(res["warnings"])

    def test_timer_command_reads_only_the_paths_it_is_given_and_logs_no_money(self):
        import goal_models as GM
        with tempfile.TemporaryDirectory() as d:
            st = Path(d) / "state"
            st.mkdir()
            (st / "stacked_net.json").write_text(json.dumps(SN), encoding="utf-8")
            (st / "accounts.json").write_text(json.dumps({"profiles": PROFILES}), encoding="utf-8")
            saved = (UM.STATE, UM.BRIDGE_DB, UM.PAID_LEDGER, GM.STUB)
            UM.STATE, UM.BRIDGE_DB, UM.PAID_LEDGER, GM.STUB = st, Path(d) / "no_bridge.sqlite", Path(d) / "no_ledger.sqlite", MODELS
            buf = io.StringIO()
            try:
                with redirect_stdout(buf):
                    rc = UM.main(["--write"])
            finally:
                UM.STATE, UM.BRIDGE_DB, UM.PAID_LEDGER, GM.STUB = saved
            out = json.loads((st / "unit_money.json").read_text(encoding="utf-8"))
        self.assertEqual(0, rc)
        self.assertEqual(110.0, by_model(out["months"][1])["M1"]["net"])
        self.assertIsNone(by_model(out["months"][1])["M1"]["spend"], "bridge and ledger unreadable: spend unknown, never 0")
        self.assertIsNone(re.search(r"\$|\d+\.\d", buf.getvalue()), "the journal line carries counts only, no money")


class NotForTheCoo(unittest.TestCase):
    def test_no_page_feed_or_api_reads_it(self):
        files = [p for p in (ROOT / "core").glob("*.py") if p.name != "unit_money.py"]
        files += list((ROOT / "dashboard").glob("*.py")) + list((ROOT / "dashboard").rglob("*.js"))
        self.assertTrue(files)
        # Dec 1 2026: a READER is a file that opens unit_money.json or imports unit_money; a comment naming it is not a reader.
        # core/owner_pnl.py is the owner-only P&L (root 600, Vincent only), the one allowed reader.
        import re as _re
        reader = _re.compile(r"unit_money\.json|import unit_money|from unit_money|unit_money as ")
        allowed = {"core/owner_pnl.py"}
        hits = [str(p.relative_to(ROOT)) for p in files if reader.search(p.read_text(encoding="utf-8", errors="ignore"))]
        self.assertEqual([], sorted(set(hits) - allowed))


if __name__ == "__main__":
    unittest.main()
