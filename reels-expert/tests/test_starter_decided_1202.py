"""starter-1202: a decided, closed or voided Stage A test no longer blocks a lane; a running one still does.

Root cause (Dec 2 2026, reproduced on a copy of live state): core/test_reels.cmd_stage_a (pinned) counted every Stage A family test
that is not `failed` / `archived` as running, so camp_0029 (NO_RESULT, Dec 1) and camp_0011 (PASS, Oct 26) held both Scarlett
accounts, and the hourly opener (core/auto_tests._slot_lanes) waited on them every hour (13:20, 14:21, 15:22 UTC).
The fix: the starter uses the one shared check (core/account_stage.stage_a_running, up-1129 B) and says so
(SHARED_RUNNING_CHECK = True); the slot-lane pre-check stops counting decided tests as busy only when the starter says so.
Unchanged: one running Stage A per account in the starter (several per account = release F02), a decided PASS never gets a second
identical test, `failed` keeps its meaning.

This runs the REAL core/test_reels.py, core/auto_tests.py and core/account_stage.py. Everything they import that could read or write
state is a stub in sys.modules; nothing live is read or written; any network connect raises.
Run:  AT_CORE=<dir with the three files>  python tests/test_starter_decided_1202.py   (AT_CORE unset = the core dir next to this test)"""
import argparse
import contextlib
import io
import json
import os
import socket
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORE = os.environ.get("AT_CORE") or str(ROOT / "core")
sys.path.insert(0, CORE)
sys.path.insert(1, str(ROOT / "core"))
TMP = Path(tempfile.mkdtemp(prefix="starter-1202-"))


def _no_net(*a, **k):
    raise RuntimeError("network blocked in this test")


socket.socket.connect = _no_net
socket.create_connection = _no_net

A, B = "ig_rose_i", "ig_isz"
W = {"tests": [], "n": 900, "writes": []}


def qual(pid):
    rows = [{"n": i, "post_id": f"p{pid}{i}", "published_at": "2026-10-10T00:00:00Z", "views": 1000 + i, "reach": 900 + i}
            for i in range(1, 7)]
    return {"id": f"q_{pid}", "profile_id": pid, "ofm_stage": "account_qualification", "evidence_domain": "reel",
            "created": "2026-10-01", "qualification_read": {"decision": {"value": "QUALIFY", "by": "owner"}, "rows": rows}}


def camp(cid, pid=A, stage="stage_a", cluster="NC9", decision=None, failed=False, archived=False):
    c = {"id": cid, "profile_id": pid, "ofm_stage": stage, "evidence_domain": "reel", "created": "2026-11-29",
         "strategy_cluster": {"id": cluster, "label": cluster}}
    if decision:
        c["qualification_read"] = {"decision": {"value": decision, "by": "rule", "at": "2026-12-01T10:00:00Z"}}
    if failed:
        c["failed"] = {"reason": "x", "by": "owner"}
    if archived:
        c["archived"] = True
    return c


def _stubs():
    S = types.ModuleType("state")
    S.get_campaigns = lambda: [json.loads(json.dumps(t)) for t in W["tests"]]
    S.get_campaign = lambda cid: next((json.loads(json.dumps(t)) for t in W["tests"] if t["id"] == cid), None)
    S.upsert_campaign = lambda c: W["writes"].append(c)
    F = types.ModuleType("funnels")
    F.profiles = lambda include_archived=False: [{"id": A, "ig_handle": "rose.i"}, {"id": B, "ig_handle": "isz.rose"}]
    F.evaluate_campaign = lambda c: {"gate_status": "PASS" if c.get("ofm_stage") == "account_qualification" else ""}
    F.TD = types.SimpleNamespace(reels=lambda q: 6)

    def create_campaign(c):
        W["n"] += 1
        c = {**c, "id": f"camp_{W['n']}", "evidence_domain": "reel", "created": "2026-12-02"}
        W["tests"].append(c)
        return c
    F.create_campaign = create_campaign
    RS = types.ModuleType("reel_schedule")
    RS._num = lambda v: None if v in (None, "") else float(v)
    RS._hours_since = lambda v: 999.0
    Z = types.ModuleType("zernio_insights")
    Z.test_candidates = _no_net
    return {"state": S, "funnels": F, "reel_schedule": RS, "zernio_insights": Z}


sys.modules.update(_stubs())
for _m in ("test_reels", "auto_tests", "account_stage"):
    sys.modules.pop(_m, None)
import account_stage as AS  # noqa: E402
import test_reels as TR  # noqa: E402
import auto_tests as AT  # noqa: E402

for _m in (AS, TR, AT):
    assert Path(_m.__file__).resolve().parent == Path(CORE).resolve(), (_m.__name__, _m.__file__, CORE)
AT.LOG = TMP / "auto_tests.json"
AT._record_auto_picks = lambda *a, **k: None
AT.record_stage_a_pick = lambda *a, **k: None
AT.auto_declare = lambda *a, **k: None
AT.stamp_new = lambda *a, **k: None


def world(*tests):
    W.update(tests=[qual(A), qual(B), *tests], n=900, writes=[])


def start(pid, cluster):
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            TR.cmd_stage_a(argparse.Namespace(account=pid, cluster=cluster, format=None, day1=None))
    except SystemExit as exc:
        return "refused: " + str(exc.code)
    return json.loads(buf.getvalue().strip().splitlines()[-1])["test"]


def lanes(*pairs):
    return [{"profile_id": p, "cluster_id": c, "kind": "stage_a", "why": "test"} for p, c in pairs]


def run_lanes(ls):
    out, log = {"created": [], "errors": []}, {"created": []}
    tests = [t for t in sys.modules["state"].get_campaigns()]
    AT._slot_lanes(ls, tests, {A: {"handle": "@rose.i"}, B: {"handle": "@isz.rose"}}, out, log, False)
    return out


def stage_a_of(pid):
    return [t for t in W["tests"] if t["profile_id"] == pid and t["ofm_stage"] == "stage_a"]


class Starter(unittest.TestCase):
    """The real core/test_reels.cmd_stage_a."""

    def test_s1_voided_no_result_test_does_not_block(self):   # camp_0029 today
        world(camp("camp_0029", decision="NO_RESULT"))
        made = start(A, "V-1")
        self.assertTrue(made.startswith("camp_"), made)
        self.assertEqual(["camp_0029", made], [t["id"] for t in stage_a_of(A)])

    def test_s2_decided_pass_on_another_vertical_does_not_block(self):   # camp_0011 today
        world(camp("camp_0011", pid=B, cluster="C2", decision="PASS"))
        self.assertTrue(start(B, "V-1").startswith("camp_"))

    def test_s3_decided_fail_and_decided_repair_do_not_block(self):
        world(camp("c_f", decision="FAIL"), camp("c_r", stage="usr_repair", decision="NO_RESULT"))
        self.assertTrue(start(A, "V-1").startswith("camp_"))

    def test_s4_a_running_stage_a_still_blocks(self):
        world(camp("camp_0029"))
        self.assertIn("already runs camp_0029 (stage_a); mark it failed first", start(A, "V-1"))
        self.assertEqual(["camp_0029"], [t["id"] for t in stage_a_of(A)])

    def test_s5_a_running_repair_still_blocks(self):
        for stage in ("usr_repair", "pvr_repair"):
            world(camp("c_r", stage=stage))
            self.assertIn("already runs c_r", start(A, "V-1"))

    def test_s6_decided_beside_a_running_one_still_blocks(self):
        world(camp("camp_0029", decision="NO_RESULT"), camp("camp_0030", cluster="C5"))
        self.assertIn("already runs camp_0030", start(A, "V-1"))

    def test_s7_failed_or_archived_never_blocked_and_still_do_not(self):
        world(camp("c_x", failed=True), camp("c_y", archived=True))
        self.assertTrue(start(A, "V-1").startswith("camp_"))

    def test_s8_one_stage_a_per_account_is_unchanged(self):
        world(camp("camp_0029", decision="NO_RESULT"))
        first = start(A, "V-1")
        self.assertTrue(first.startswith("camp_"))
        self.assertIn(f"already runs {first}", start(A, "C5"))

    def test_s9_not_qualified_is_still_refused(self):
        world()
        W["tests"] = [t for t in W["tests"] if t["profile_id"] != A]
        self.assertIn("not qualified", start(A, "V-1"))


class Opener(unittest.TestCase):
    """The real core/auto_tests._slot_lanes calling the real starter (the hourly opener's slot-plan path)."""

    def test_o1_todays_lanes_open_on_free_accounts(self):
        world(camp("camp_0029", decision="NO_RESULT"), camp("camp_0011", pid=B, cluster="C2", decision="PASS"))
        out = run_lanes(lanes((A, "C5"), (A, "V-1"), (B, "V-1")))
        self.assertEqual([(A, "C5"), (B, "V-1")], [(c["profile_id"], c["cluster"]) for c in out["created"]], out)
        self.assertEqual(1, len(out["errors"]), out)
        e = out["errors"][0]
        self.assertEqual((A, "V-1"), (e["profile_id"], e["cluster"]))
        self.assertIn(" waits:", e["error"])
        self.assertIn(f"{out['created'][0]['test_id']} runs on this account", e["error"])   # the NEW test holds the account
        self.assertEqual(1, len([t for t in stage_a_of(A) if AS.stage_a_running(t)]))
        self.assertEqual(1, len([t for t in stage_a_of(B) if AS.stage_a_running(t)]))

    def test_o2_a_really_running_test_keeps_every_lane_of_its_account_waiting(self):
        world(camp("camp_0029"))
        out = run_lanes(lanes((A, "C5"), (A, "V-1")))
        self.assertEqual([], out["created"], out)
        self.assertEqual({(A, "C5"), (A, "V-1")}, {(e["profile_id"], e["cluster"]) for e in out["errors"]})
        self.assertTrue(all("camp_0029 runs on this account" in e["error"] for e in out["errors"]), out)
        self.assertEqual(["camp_0029"], [t["id"] for t in stage_a_of(A)])

    def test_o3_lane_of_a_running_same_vertical_is_skipped_quietly(self):
        world(camp("camp_0029", cluster="V-1"))
        out = run_lanes(lanes((A, "V-1")))
        self.assertEqual(([], []), (out["created"], out["errors"]))

    def test_o4_decided_pass_on_the_lane_vertical_gets_no_second_test(self):
        world(camp("camp_0011", pid=B, cluster="V-1", decision="PASS"))
        out = run_lanes(lanes((B, "V-1")))
        self.assertEqual([], out["created"])
        self.assertIn("already passed Stage A on V-1", out["errors"][0]["error"])

    def test_o5_second_run_opens_nothing_new(self):
        world(camp("camp_0029", decision="NO_RESULT"))
        run_lanes(lanes((A, "C5")))
        out = run_lanes(lanes((A, "C5")))
        self.assertEqual(([], []), (out["created"], out["errors"]))
        self.assertEqual(1, len([t for t in stage_a_of(A) if AS.stage_a_running(t)]))

    def test_o6_with_the_old_starter_the_opener_still_waits_with_the_F02_words(self):
        # the opener edit alone changes nothing: without the starter's SHARED_RUNNING_CHECK it waits exactly as before
        world(camp("camp_0029", decision="NO_RESULT"))
        had = TR.__dict__.pop("SHARED_RUNNING_CHECK", None)
        try:
            out = run_lanes(lanes((A, "V-1")))
        finally:
            if had is not None:
                TR.SHARED_RUNNING_CHECK = had
        self.assertEqual([], out["created"])
        self.assertIn("camp_0029 is decided (NO_RESULT, 2026-12-01)", out["errors"][0]["error"])
        self.assertEqual(["camp_0029"], [t["id"] for t in stage_a_of(A)])


if __name__ == "__main__":
    unittest.main(verbosity=2)
