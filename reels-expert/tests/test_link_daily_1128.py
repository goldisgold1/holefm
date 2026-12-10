"""ap1128 Task 1.2: link-page visits and taps stored per account per UTC day (core/link_daily.py -> state/link_daily.json).
Source: the pinned bridge_admin.account_stats(account, day, day) (call-only). Stubs only; never the live store or the bridge.
Run: .venv/bin/python -m unittest tests.test_link_daily_1128"""
import json
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import link_daily as LD  # noqa: E402

NOW = datetime(2026, 11, 28, 10, 0, tzinfo=timezone.utc)


class FakeBA:
    def __init__(self, data=None, pages=("acc_a", "acc_b"), fail=(), hang=()):
        self.data = data or {}
        self.pages = {a: [{"page_id": "p" + a}] for a in pages}
        self.fail, self.hang, self.calls = set(fail), set(hang), []

    def pages_by_account(self, max_age=60):
        return self.pages

    def account_stats(self, account_id, date_from, date_to, max_age=300):
        self.calls.append((account_id, date_from, date_to))
        if account_id in self.hang:
            time.sleep(5)
        if account_id in self.fail:
            return None
        v, c, us = self.data.get((account_id, date_from), (0, 0, 0))
        out = {"visits": v, "clicks": c, "click_rate_pct": None, "us_click_share_pct": None, "countries": [],
               "from": date_from, "to": date_to}
        if us is not None:
            out["us_clicks"] = us
        return out


class LinkDaily(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="linkdaily_"))
        self.store = self.tmp / "link_daily.json"

    def run_day(self, ba, day, **kw):
        return LD.snapshot_report(day, ba=ba, store=self.store, now=NOW, **kw)

    def read(self):
        return json.loads(self.store.read_text())

    def test_shape_and_values(self):
        ba = FakeBA({("acc_a", "2026-11-27"): (40, 9, 5), ("acc_b", "2026-11-27"): (3, 1, 0)})
        rep = self.run_day(ba, "2026-11-27")
        self.assertEqual(rep["failed"], [])
        self.assertIn(("acc_a", "2026-11-27", "2026-11-27"), ba.calls)  # one UTC day: from == to
        doc = self.read()
        self.assertEqual(set(doc), {"days", "updated_at"})
        self.assertEqual(doc["days"]["2026-11-27"], {"acc_a": {"visits": 40, "clicks": 9, "us_clicks": 5},
                                                      "acc_b": {"visits": 3, "clicks": 1, "us_clicks": 0}})
        datetime.fromisoformat(doc["updated_at"])
        self.assertEqual(LD.for_day("2026-11-27", store=self.store)["acc_a"]["clicks"], 9)
        self.assertEqual(LD.snapshot("2026-11-27", ba=ba, store=self.store, now=NOW)["acc_b"]["visits"], 3)

    def test_no_us_split_is_null_not_zero(self):
        ba = FakeBA({("acc_a", "2026-11-27"): (4, 2, None)}, pages=("acc_a",))
        self.run_day(ba, "2026-11-27")
        self.assertIsNone(self.read()["days"]["2026-11-27"]["acc_a"]["us_clicks"])

    def test_failed_account_keeps_earlier_value_and_is_listed(self):
        self.run_day(FakeBA({("acc_a", "2026-11-27"): (10, 2, 1), ("acc_b", "2026-11-27"): (7, 7, 7)}), "2026-11-27")
        rep = self.run_day(FakeBA({("acc_a", "2026-11-27"): (11, 3, 2)}, fail=("acc_b",)), "2026-11-27")
        self.assertEqual(rep["failed"], ["acc_b"])
        day = self.read()["days"]["2026-11-27"]
        self.assertEqual(day["acc_a"], {"visits": 11, "clicks": 3, "us_clicks": 2})
        self.assertEqual(day["acc_b"], {"visits": 7, "clicks": 7, "us_clicks": 7})

    def test_rerun_replaces_that_day_only_and_twice_is_same(self):
        self.run_day(FakeBA({("acc_a", "2026-11-26"): (1, 1, 1)}), "2026-11-26")
        ba = FakeBA({("acc_a", "2026-11-27"): (5, 2, 1)})
        self.run_day(ba, "2026-11-27")
        first = self.read()["days"]
        self.run_day(ba, "2026-11-27")
        self.assertEqual(self.read()["days"], first)
        self.assertEqual(first["2026-11-26"]["acc_a"], {"visits": 1, "clicks": 1, "us_clicks": 1})

    def test_today_and_future_never_stored(self):
        for day in ("2026-11-28", "2026-11-29"):
            with self.assertRaises(ValueError):
                self.run_day(FakeBA(), day)
        with self.assertRaises(ValueError):
            self.run_day(FakeBA(), "2026-13-01")
        self.assertFalse(self.store.exists())

    def test_bridge_down_writes_nothing(self):
        rep = self.run_day(FakeBA(pages=()), "2026-11-27")
        self.assertFalse(rep["written"])
        self.assertTrue(rep["error"])
        self.assertFalse(self.store.exists())

    def test_hanging_call_times_out_and_counts_as_failed(self):
        ba = FakeBA({("acc_a", "2026-11-27"): (2, 1, 1)}, hang=("acc_b",))
        t0 = time.time()
        rep = self.run_day(ba, "2026-11-27", call_timeout=0.3)
        self.assertLess(time.time() - t0, 3)
        self.assertEqual(rep["failed"], ["acc_b"])
        self.assertNotIn("acc_b", self.read()["days"]["2026-11-27"])

    def test_call_cap_stops_and_lists_not_called(self):
        budget = LD.Budget(max_calls=1, deadline_s=60)
        rep = self.run_day(FakeBA(), "2026-11-27", budget=budget)
        self.assertEqual(rep["not_called"], ["acc_b"])
        self.assertEqual(set(self.read()["days"]["2026-11-27"]), {"acc_a"})

    def test_half_written_or_missing_store_is_tolerated(self):
        self.assertEqual(LD.for_day("2026-11-27", store=self.store), {})
        self.store.write_text('{"days": {"2026-11-2')
        self.assertEqual(LD.for_day("2026-11-27", store=self.store), {})
        self.run_day(FakeBA({("acc_a", "2026-11-27"): (1, 0, 0)}), "2026-11-27")
        self.assertIn("acc_a", self.read()["days"]["2026-11-27"])
        self.assertEqual([p.name for p in self.tmp.iterdir() if p.name.startswith(".")], [])  # no temp left behind

    def test_backfill_days_are_complete_utc_days_in_order(self):
        days = LD.complete_days("2026-11-25", now=NOW)
        self.assertEqual(days, ["2026-11-25", "2026-11-26", "2026-11-27"])
        self.assertEqual(LD.last_complete_days(2, now=NOW), ["2026-11-26", "2026-11-27"])

    def test_concurrent_runs_do_not_lose_days(self):
        ba = FakeBA({("acc_a", d): (1, 1, 1) for d in ("2026-11-20", "2026-11-21", "2026-11-22", "2026-11-23")})
        ts = [threading.Thread(target=self.run_day, args=(ba, d)) for d in ("2026-11-20", "2026-11-21", "2026-11-22", "2026-11-23")]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(sorted(self.read()["days"]), ["2026-11-20", "2026-11-21", "2026-11-22", "2026-11-23"])


if __name__ == "__main__":
    unittest.main()
