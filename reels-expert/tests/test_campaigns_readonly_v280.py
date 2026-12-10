"""v280 (funnels accessor): funnels._account_usr_history reads the campaigns through state.campaigns_readonly(), the one parsed
copy shared per process while campaigns.json is unchanged, instead of get_campaigns() (a full private copy) once per Test.
Runs on a temp campaigns.json (a copy of today's file for the identity checks); never writes live state.
Run:  AT_CORE=<dir with the state.py / funnels.py under test>  .venv/bin/python -B tests/test_campaigns_readonly_v280.py
      (AT_CORE unset = the core dir next to this test)"""
import copy
import io
import json
import marshal
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if not (ROOT / "core" / "funnels.py").exists():
    ROOT = Path("/home/admin/reels-expert")
CORE = os.environ.get("AT_CORE") or str(ROOT / "core")
sys.path.insert(0, CORE)
sys.path.insert(1, str(ROOT / "core"))
sys.dont_write_bytecode = True
import state as S  # noqa: E402
import funnels as F  # noqa: E402

assert Path(S.__file__).resolve().parent == Path(CORE).resolve(), S.__file__
assert Path(F.__file__).resolve().parent == Path(CORE).resolve(), F.__file__
LIVE_CAMPAIGNS = ROOT / "state" / "campaigns.json"
TMP = Path(tempfile.mkdtemp(prefix="v280ro-"))
_open, _loads = io.open, marshal.loads
FROZEN = __import__("usr_workflow").utcnow()   # one clock for every payload run in this test


class Count:
    """Counts full-list materializations of campaigns.json: file opens for reading + marshal.loads of a whole list."""
    def __init__(self, path):
        self.path, self.opens, self.copies = os.fspath(path), 0, 0
        self.undo = []

    def __enter__(self):
        import builtins
        me = self

        def opener(file, mode="r", *a, **k):
            if "r" in mode and "+" not in mode and isinstance(file, (str, os.PathLike)) and os.fspath(file) == me.path:
                me.opens += 1
            return _open(file, mode, *a, **k)

        def loads(b, *a, **k):
            out = _loads(b, *a, **k)
            if isinstance(out, list):
                me.copies += 1
            return out
        for obj, name, val in ((io, "open", opener), (builtins, "open", opener), (marshal, "loads", loads)):
            self.undo.append((obj, name, getattr(obj, name)))
            setattr(obj, name, val)
        return self

    def __exit__(self, *exc):
        for obj, name, val in reversed(self.undo):
            setattr(obj, name, val)

    @property
    def total(self):
        return self.opens + self.copies


def use(camps, name="campaigns.json"):
    """Point state at a temp campaigns.json holding camps (or a copy of a file), reset the memo, let it settle."""
    path = TMP / name
    if isinstance(camps, Path):
        shutil.copyfile(camps, path)
    else:
        path.write_text(json.dumps({"version": 1, "campaigns": camps}), encoding="utf-8")
    S.CAMPAIGNS = path
    memo = sys.modules.get("_reels_campaigns_memo")
    if memo is not None:
        memo.key = None
    time.sleep(1.1)   # the memo is stored only for a file that has been still for 1 s
    return path


def stage_a_tests(n, profile="ig_test_profile"):
    out = []
    for i in range(n):
        out.append({"id": f"camp_t{i:03d}", "profile_id": profile, "created": f"2026-11-{1 + i % 28:02d}T00:00:00Z",
                    "start": f"2026-11-{1 + i % 28:02d}", "evidence_domain": "reel", "ofm_version": 2, "ofm_stage": "stage_a",
                    "account_usr_policy": {"limit": 3, "failed_batches": []}, "variants": [{"version": 1, "reels": []}],
                    "metrics": {}, "name": "t" * 2000})
    return out


def payloads(camps):
    """Every Test's payload (the planners' path into _account_usr_history), as canonical JSON; an error is part of the output.
    The clock is frozen (usr_workflow.utcnow): v2_availability.earliest_read_at is now + N hours and differs run to run."""
    import usr_workflow as U
    real = U.utcnow
    U.utcnow = lambda: FROZEN
    try:
        return _payloads(camps)
    finally:
        U.utcnow = real


def _payloads(camps):
    out = {}
    for c in camps:
        try:
            out[str(c.get("id"))] = json.dumps(F.iterative_campaign_payload(copy.deepcopy(c)), sort_keys=True, default=str)
        except Exception as exc:  # noqa: BLE001
            out[str(c.get("id"))] = "ERROR " + type(exc).__name__ + ": " + str(exc)[:200]
    return out


class Reads(unittest.TestCase):
    def test_usr_history_reads_the_campaigns_once_not_once_per_test(self):
        camps = stage_a_tests(40)
        path = use(camps)
        with Count(path) as n:
            for c in camps:
                F._account_usr_history(c, dict(c["account_usr_policy"]))
        # one parse of the file + one shared copy, whatever the Test count (was one full read or copy per Test)
        self.assertLessEqual(n.total, 2, f"campaigns materialized {n.total} times for 40 Tests "
                                         f"({n.opens} file reads, {n.copies} full copies); want at most 2, not one per Test")

    def test_a_changed_file_is_seen(self):
        camps = stage_a_tests(3)
        path = use(camps)
        self.assertEqual([c["id"] for c in S.campaigns_readonly()], ["camp_t000", "camp_t001", "camp_t002"])
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps({"version": 1, "campaigns": camps[:1]}), encoding="utf-8")
        os.replace(tmp, path)                                     # atomic replace, as campaigns_transaction does
        self.assertEqual([c["id"] for c in S.campaigns_readonly()], ["camp_t000"])
        time.sleep(1.1)
        self.assertEqual([c["id"] for c in S.campaigns_readonly()], ["camp_t000"])

    def test_a_test_that_replaces_get_campaigns_is_still_honoured(self):
        use(stage_a_tests(2))
        fake = [{"id": "camp_fake", "profile_id": "p"}]
        real = S.get_campaigns
        S.get_campaigns = lambda: fake
        try:
            self.assertEqual(S.campaigns_readonly(), fake)
            self.assertEqual(S.get_campaign("camp_fake"), fake[0])      # tests/test_my_reels.py relies on this
            self.assertIsNone(S.get_campaign("camp_t000"))
        finally:
            S.get_campaigns = real

    def test_get_campaigns_still_gives_a_private_copy(self):
        use(stage_a_tests(2))
        S.campaigns_readonly()
        S.get_campaigns()[0]["name"] = "edited"
        self.assertNotEqual(S.campaigns_readonly()[0]["name"], "edited")
        self.assertNotEqual(S.get_campaigns()[0]["name"], "edited")


@unittest.skipUnless(LIVE_CAMPAIGNS.is_file(), "no live campaigns.json to copy")
class TodaysData(unittest.TestCase):
    """Byte-identical output on a copy of today's campaigns.json: the accessor vs the old get_campaigns() read."""

    def test_every_payload_is_byte_identical_and_the_shared_copy_is_untouched(self):
        path = use(LIVE_CAMPAIGNS, "today.json")
        camps = json.loads(path.read_text(encoding="utf-8"))["campaigns"]
        self.assertTrue(hasattr(S, "campaigns_readonly"), "state has no campaigns_readonly accessor")
        new = payloads(camps)
        acc = S.campaigns_readonly
        try:
            del S.campaigns_readonly            # funnels falls back to the old read: S.get_campaigns()
            old = payloads(camps)
        finally:
            S.campaigns_readonly = acc
        diff = [k for k in old if old[k] != new.get(k)]
        self.assertEqual(diff, [], f"{len(diff)} of {len(old)} payloads differ, e.g. {diff[:3]}")
        self.assertEqual(json.dumps(S.campaigns_readonly(), sort_keys=True),
                         json.dumps(json.loads(path.read_text(encoding="utf-8"))["campaigns"], sort_keys=True),
                         "a reader changed the shared copy")
        print(f"\n  today: {len(old)} campaigns, {sum(1 for v in old.values() if v.startswith('ERROR'))} raise (same both ways), "
              "identical", file=sys.stderr)


if __name__ == "__main__":
    try:
        unittest.main(verbosity=1)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
