"""ap1128 Phase 8 unit number (core/unit_money.py): per account and per model, per ICT calendar month: dollars and credits in (spend
records) and dollars out (stacked_net). build() is a pure read. Missing data stays empty (None), never zero. Not for the COO: no feed, no API.
Stubs only, never live state."""
import re
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import unit_money as UM  # noqa: E402

NOV = datetime(2026, 11, 10, 5, 0, tzinfo=timezone.utc).timestamp()
OCT = datetime(2026, 10, 10, 5, 0, tzinfo=timezone.utc).timestamp()
PROFILES = [{"id": "acct_A", "ig_handle": "acct.a"}, {"id": "acct_B", "ig_handle": "acct.b"},
            {"id": "acct_D", "ig_handle": "dupe"}, {"id": "acct_E", "ig_handle": "dupe"},
            {"id": "acct_C", "handle": "Acct C ( FB1)"}]
TESTS = [{"id": "camp_1", "profile_id": "acct_B"}]
MODELS = [{"id": "M1", "name": "Scarlett", "accounts": [{"id": "acct_A"}, {"id": "acct_B"}, {"id": "acct_C"}]},
          {"id": "M2", "name": "Vivian", "accounts": []}]
JOBS = {"job-a": {"account": "@acct.a"}, "job-b": {"plan": {}, "test_id": "camp_1"}, "job-s": {"account": "stories-shared"},
        "job-d": {"account": "dupe"}, "job-c": {"account": "Acct C ( FB1)"}}


def st(job, ts, stage, status, cost=None, hf=None, hfid=None, kling=None, ec="EC1"):
    v = {}
    if cost is not None:
        v["cost_usd"] = str(cost)
    if hf is not None:
        v["higgsfield_credits"] = hf
        v["higgsfield_job_id"] = hfid
    if kling is not None:
        v["kling_credits"] = kling
    return (job, ts, {"stage": stage, "status": status, "ec_id": ec, "variables": v})


STAGE = [st("job-a", NOV, "video", "generating", cost=2.0), st("job-a", NOV + 60, "video", "done", cost=2.0),
         st("job-a", NOV, "first_frame", "done", hf=10, hfid="h1"), st("job-a", NOV + 5, "first_frame", "done", hf=10, hfid="h1"),
         st("job-a", NOV, "final_qa", "done", cost=9.0),
         st("job-b", NOV, "video", "done", cost=1.5, kling=150),
         st("job-b", OCT, "video", "done", cost=7.0),
         st("job-s", NOV, "story", "done", cost=0.5, hf=4, hfid="h2"),
         st("job-d", NOV, "video", "done", cost=0.25)]
WS = [{"budget_key": "job-a", "price_micros": 3000000, "status": "completed", "created_at": "2026-11-10T05:00:00Z"},
      {"budget_key": "job-x", "price_micros": 1000000, "status": "completed", "created_at": "2026-11-12T05:00:00Z"},
      {"budget_key": "job-a", "price_micros": 9000000, "status": "failed", "created_at": "2026-11-12T05:00:00Z"}]
SN = {"at": "2026-11-28T05:00:00Z",
      "by_month": {"2026-11": {"net": 160.0, "traced_account": 110.0, "not_traced": 50.0, "by_account": {"acct_A": 110.0}}}}


def build(**kw):
    a = dict(month="2026-11", stage_rows=STAGE, ws_rows=WS, jobs=JOBS, profiles=PROFILES, tests=TESTS, models=MODELS, sn=SN)
    a.update(kw)
    return UM.build(**a)


def rows(out):
    return {r["account_id"]: r for r in out["accounts"]}


class Accounts(unittest.TestCase):
    def test_account_named_on_the_job_gets_the_larger_of_factory_and_wavespeed(self):
        a = rows(build())["acct_A"]
        self.assertEqual(3.0, a["dollars_in"], "factory $2 (counted once) vs WaveSpeed $3: the larger; final_qa is a summary")
        self.assertEqual({"higgsfield": 10.0, "kling": None}, a["credits_in"], "one charge per Higgsfield job id")
        self.assertEqual(110.0, a["dollars_out"])

    def test_test_id_traces_the_job_to_the_tests_account(self):
        b = rows(build())["acct_B"]
        self.assertEqual(1.5, b["dollars_in"], "October's $7 is not in November")
        self.assertEqual({"higgsfield": None, "kling": 150.0}, b["credits_in"])
        self.assertIsNone(b["dollars_out"], "no NET traced: empty, never zero")

    def test_missing_stays_empty_never_zero(self):
        c = rows(build())["acct_C"]
        self.assertIsNone(c["dollars_in"])
        self.assertEqual({"higgsfield": None, "kling": None}, c["credits_in"])
        self.assertIsNone(c["dollars_out"])

    def test_shared_ambiguous_and_unknown_jobs_stay_not_traced(self):
        out = build()
        nt = out["not_traced"]
        self.assertEqual(1.75, nt["dollars_in"], "stories-shared $0.5 + ambiguous handle $0.25 + WaveSpeed job-x $1")
        self.assertEqual({"higgsfield": 4.0, "kling": None}, nt["credits_in"])
        self.assertEqual(50.0, nt["dollars_out"])
        self.assertNotIn("acct_D", rows(out))
        self.assertNotIn("acct_E", rows(out))


class Models(unittest.TestCase):
    def test_model_is_the_sum_of_her_accounts(self):
        m = {x["model_id"]: x for x in build()["models"]}
        self.assertEqual(4.5, m["M1"]["dollars_in"])
        self.assertEqual({"higgsfield": 10.0, "kling": 150.0}, m["M1"]["credits_in"])
        self.assertEqual(110.0, m["M1"]["dollars_out"])
        self.assertIsNone(m["M2"]["dollars_in"])
        self.assertIsNone(m["M2"]["dollars_out"])


class Sources(unittest.TestCase):
    def test_missing_spend_source_is_empty_and_named(self):
        out = build(stage_rows=None, ws_rows=None)
        self.assertIsNone(rows(out)["acct_A"]["dollars_in"])
        self.assertTrue(any("stage" in m for m in out["missing"]))
        self.assertEqual(110.0, rows(out)["acct_A"]["dollars_out"])

    def test_missing_stacked_month_is_empty_and_named(self):
        out = build(sn={"at": "x"})
        self.assertIsNone(rows(out)["acct_A"]["dollars_out"])
        self.assertIsNone(out["not_traced"]["dollars_out"])
        self.assertTrue(any("stacked_net" in m for m in out["missing"]))

    def test_twice_is_the_same(self):
        self.assertEqual(build(), build())


class NotForTheCoo(unittest.TestCase):
    def test_pure_read_and_in_no_feed_or_api(self):
        src = (ROOT / "core" / "unit_money.py").read_text(encoding="utf-8")
        # Dec 1 2026 (owner: run it hourly and keep the month line): the one file write moved to write(), checked by behaviour in
        # tests/test_unit_money_month_1201.py (build stays pure, one target file); no problem log, no outside call, still
        self.assertIsNone(re.search(r"problems|PB\.log|requests\.post|urlopen", src))
        for f in ("dashboard/app.py", "core/ops_summary.py", "core/conquer_view.py", "core/autoloop.py", "core/dash_live.py"):
            p = ROOT / f
            if p.exists():
                self.assertNotIn("unit_money", p.read_text(encoding="utf-8"), f)


if __name__ == "__main__":
    unittest.main()
