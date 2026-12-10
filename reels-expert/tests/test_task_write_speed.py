"""Task write path speed (coder 2026-11-12, job taskwrite-speed).

MCP marketing_task_status/update must answer inside the gateway's 28 s. Each call builds the operating state twice
(owner check, then core.work_planning.apply -> rule_snapshot). core/read_cache.py parses each state file once per change.
These tests fail if the cache is removed (too slow), returns shared or stale data, or changes the answer or the plan revision.
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT / "core"), str(ROOT)):  # core modules are imported by bare name; state/ is also a data dir
    if _p not in sys.path:
        sys.path.insert(0, _p)
import state as S
import read_cache as RC
from core import operating_state as OS
from core import work_planning as W

LIVE = Path(S.CAMPAIGNS).exists() and Path(S.CAMPAIGNS).stat().st_size > 100_000
CLOCK_KEYS = {"generated_at", "server_time", "elapsed_hours", "age_hours"}   # only these differ between two builds seconds apart


def _strip(value):
    text = json.dumps(value, default=str, sort_keys=True)
    text = re.sub(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?(Z|\+00:00)", "TS", text)

    def drop(v):
        if isinstance(v, dict):
            return {k: drop(x) for k, x in v.items() if k not in CLOCK_KEYS}
        if isinstance(v, list):
            return [drop(x) for x in v]
        return v
    return drop(json.loads(text))


def _old(fn_name):
    """The un-cached state function (what the code did before read_cache)."""
    return getattr(S, fn_name)._coder_orig if hasattr(getattr(S, fn_name), "_coder_orig") else getattr(S, fn_name)


def _age(path, seconds=10):
    import os
    t = time.time() - seconds
    os.utime(path, (t, t))


class ReadCacheTests(unittest.TestCase):
    def setUp(self):
        RC.install(force=True)
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "campaigns.json"
        rows = [{"id": f"camp_{i:04d}", "name": "x" * 300, "reels": list(range(40)), "notes": {"a": [i, i + 1, None, True, 1.5]}} for i in range(1500)]
        self.path.write_text(json.dumps({"version": 1, "campaigns": rows}))
        _age(self.path)
        self.old = S.CAMPAIGNS
        S.CAMPAIGNS = self.path

    def tearDown(self):
        S.CAMPAIGNS = self.old
        RC._CACHE.clear()
        self.tmp.cleanup()

    def test_same_answer_and_much_faster_than_reparsing(self):
        ids = [f"camp_{i:04d}" for i in range(0, 1500, 10)] + ["nope"]
        t = time.time(); old = [_old("get_campaign")(c) for c in ids]; old_s = time.time() - t   # whole file parsed per lookup
        S.get_campaign(ids[0])                                                                     # first read fills the cache
        t = time.time(); new = [S.get_campaign(c) for c in ids]; new_s = time.time() - t
        self.assertEqual(old, new)
        self.assertIsNone(new[-1])
        self.assertLess(new_s, old_s / 3, f"cache not effective: old {old_s:.2f}s new {new_s:.2f}s")

    def test_each_caller_gets_its_own_copy(self):
        first = S.get_campaign("camp_0001")
        first["name"] = "mutated"
        first["reels"].append(999)
        self.assertEqual(S.get_campaign("camp_0001")["name"], "x" * 300)
        rows = S._load(self.path, {})
        rows["campaigns"].clear()
        self.assertEqual(len(S._load(self.path, {})["campaigns"]), 1500)

    def test_changed_file_is_reread(self):
        self.assertEqual(S.get_campaign("camp_0002")["name"], "x" * 300)
        data = json.loads(self.path.read_text())
        data["campaigns"][2]["name"] = "y" * 300                       # same size on purpose
        self.path.write_text(json.dumps(data))
        _age(self.path, 5)
        self.assertEqual(S.get_campaign("camp_0002")["name"], "y" * 300)
        self.path.write_text("{not json")
        self.assertEqual(S._load(self.path, {"d": 1}), {"d": 1})       # same fallback as the old _load

    def test_fresh_write_is_never_served_stale(self):
        data = json.loads(self.path.read_text())
        self.path.write_text(json.dumps(data))                         # just written: not settled, must bypass the cache
        self.assertEqual(S.get_campaign("camp_0003")["name"], "x" * 300)
        self.assertEqual(RC._CACHE, {})
        data["campaigns"][3]["name"] = "z" * 300                       # same size, same second
        self.path.write_text(json.dumps(data))
        self.assertEqual(S.get_campaign("camp_0003")["name"], "z" * 300)

    def test_inactive_outside_the_mcp_process(self):
        import types
        RC._CACHE.clear()
        fake = types.ModuleType("fake_state")
        fake._load = lambda p, default: default
        saved = sys.modules.pop("hole_mcp", None)
        try:
            self.assertFalse(RC.install())
        finally:
            if saved is not None:
                sys.modules["hole_mcp"] = saved


@unittest.skipUnless(LIVE, "needs the live state files")
class LiveRevisionTests(unittest.TestCase):
    def test_rules_and_plan_revision_identical_and_fast(self):
        saved_load, saved_one = S._load, S.get_campaign
        S._load, S.get_campaign = _old("_load"), _old("get_campaign")     # old path: no cache
        try:
            t = time.time(); old = OS.build(include_work_plan=False); old_s = time.time() - t
        finally:
            S._load, S.get_campaign = saved_load, saved_one
        RC.install(force=True)
        OS.build(include_work_plan=False)                                   # warm
        t = time.time(); new = OS.build(include_work_plan=False); new_s = time.time() - t
        self.assertEqual(_strip(old), _strip(new))
        self.assertLess(new_s, old_s * 0.7, f"old {old_s:.1f}s new {new_s:.1f}s")
        keys = ("tasks", "accounts", "tests", "reads", "generated_at")
        revs = []
        for state in (old, new):
            rules = {k: state.get(k, [] if k != "generated_at" else None) for k in keys}
            sources = W._source_contexts(W.source_snapshot(), rules)
            revs.append(W._revision(W._store(), W._effective(W._store(), sources, rules), sources))
        self.assertEqual(revs[0], revs[1])
        print(f"\nrevision {revs[0][:16]} old {old_s:.1f}s new {new_s:.1f}s")


if __name__ == "__main__":
    unittest.main()
