"""up-1129 B: a Stage A test with a recorded verdict (FAIL or PASS) is not "running" - one shared check (core/account_stage.py
stage_a_running) used by the hourly card maker (core/auto_tests.py ensure) and by account_stage itself.

Run:  AT_CORE=/dir/with/the/two/files  python tests/test_stagea_decided_up1129.py   (AT_CORE unset = the core dir next to this test)
Sandboxed: every module ensure() imports is a stub in sys.modules, the auto_tests log is a temp file; no live file is read or written.
core/test_reels.py is pinned: its stub copies the pinned refusal word for word ("running" = not failed), and a second stub plays the
staged re-pin (SHARED_RUNNING_CHECK = True)."""
import io, json, os, sys, tempfile, types, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORE = os.environ.get("AT_CORE") or str(ROOT / "core")
sys.path.insert(0, CORE)
sys.path.insert(1, str(ROOT / "core"))
TMP = Path(tempfile.mkdtemp(prefix="stagea-decided-"))
PID, PID2 = "ig_rose_i", "ig_isz"


def camp(cid, stage="stage_a", pid=PID, failed=None, archived=None, decision=None, cluster="C1", by="owner"):
    c = {"id": cid, "profile_id": pid, "ofm_stage": stage, "evidence_domain": "reel", "strategy_cluster": {"id": cluster, "label": cluster}}
    if failed:
        c["failed"] = {"reason": "x", "by": "owner"}
    if archived:
        c["archived"] = True
    if decision:
        c["qualification_read"] = {"decision": {"value": decision, "by": by, "at": "2026-11-06T06:26:26Z"}}
    return c


class World:
    """The stubs ensure() imports. tests = the campaign store; calls = every cmd_stage_a call; writes = every upsert."""
    def __init__(self, tests, pick="C5", shared=False, stage_a=(PID,), qualification=()):
        self.tests, self.calls, self.writes, self.n = tests, [], [], 100
        w = self

        S = types.ModuleType("state")
        S.get_campaigns = lambda: [dict(t) for t in w.tests]
        S.get_campaign = lambda cid: next((dict(t) for t in w.tests if t["id"] == cid), None)
        S.upsert_campaign = lambda c: w.writes.append(c)
        PE = types.ModuleType("portfolio_engine")
        PE.build = lambda tests: {"mode": "ramp_up", "plan": {"qualification": list(qualification), "stage_a": list(stage_a),
                                                              "tester_confirm": []},
                                  "accounts": [{"profile_id": p, "handle": "@" + p} for p in {PID, PID2}]}
        F = types.ModuleType("funnels")

        def create_campaign(c):
            w.n += 1
            c = {**c, "id": f"camp_{w.n}"}
            w.tests.append(c)
            return c
        F.create_campaign = create_campaign
        TR = types.ModuleType("test_reels")
        if shared:
            TR.SHARED_RUNNING_CHECK = True

        def cmd_stage_a(a):
            w.calls.append((a.account, a.cluster))
            camps = [c for c in S.get_campaigns() if c.get("profile_id") == a.account and not c.get("archived")
                     and c.get("evidence_domain") in (None, "reel") and not c.get("failed")]
            if shared:   # the staged re-pin: the one shared check
                import account_stage as AS
                running = [c for c in camps if AS.stage_a_running(c)]
            else:        # the pinned code today, word for word
                running = [c for c in camps if c.get("ofm_stage") in ("stage_a", "usr_repair", "pvr_repair")]
            if running:
                raise SystemExit(f"{a.account} already runs {running[-1]['id']} ({running[-1]['ofm_stage']}); mark it failed first")
            c = create_campaign({"profile_id": a.account, "ofm_stage": "stage_a", "evidence_domain": "reel",
                                 "strategy_cluster": {"id": a.cluster.lower(), "label": a.cluster}})
            print(json.dumps({"test": c["id"], "account": a.account}))
        TR.cmd_stage_a = cmd_stage_a
        TB = types.ModuleType("tests_board")
        TB.person_first = lambda pid, top, explore, ch, ex: (top, explore, None)
        TB.mix_pick = lambda *a, **k: None
        CC = types.ModuleType("cluster_choice")
        CC._read = lambda: {}
        CC._write = lambda d: None
        JX = types.ModuleType("job_exclusions")
        JX.excluded = lambda c: False
        SR = types.ModuleType("stagea_retry")
        SR.stamp_new = lambda tid: None
        self.mods = {"state": S, "portfolio_engine": PE, "funnels": F, "test_reels": TR, "tests_board": TB, "cluster_choice": CC,
                     "job_exclusions": JX, "stagea_retry": SR}
        self.pick = pick

    def run(self, dry=False):
        sys.modules.update(self.mods)
        for m in ("auto_tests",):
            sys.modules.pop(m, None)
        import auto_tests as AT
        AT.LOG = TMP / f"auto_tests_{id(self)}.json"
        AT.pick_stage_a = lambda pid, tests, taken=None: ({"cluster_id": self.pick, "label": self.pick}, None)
        AT.stamp_new = lambda *a, **k: None
        AT._record_auto_picks = lambda *a, **k: None
        AT.record_stage_a_pick = lambda *a, **k: None
        AT._top_cluster = lambda *a, **k: {"cluster_id": self.pick, "label": self.pick}
        return AT.ensure(dry=dry)


def errs(out, pid=PID):
    return [e for e in out.get("errors") or [] if e.get("profile_id") == pid]


def made(out, pid=PID):
    return [c for c in out.get("created") or [] if c.get("profile_id") == pid and c.get("stage") == "stage_a"]


class Stuck(unittest.TestCase):
    """The Nov 29 case: camp_0010, owner FAIL on Nov 6, never marked failed -> her account sat idle with no error."""

    def test_b1_decided_fail_is_not_silent_while_the_starter_is_pinned(self):
        w = World([camp("camp_0010", decision="FAIL", cluster="C1")])
        out = w.run()
        self.assertEqual([], made(out))
        e = errs(out)
        self.assertEqual(1, len(e), f"the account must not be skipped silently: {out}")
        self.assertIn("camp_0010", e[0]["error"])
        self.assertIn("FAIL", e[0]["error"])
        self.assertIn("test_reels", e[0]["error"])      # says what still blocks it
        self.assertEqual([], w.calls, "the pinned starter is not called into a sure refusal")
        self.assertEqual([], w.writes, "nothing is marked failed")

    def test_b2_decided_fail_opens_the_next_stage_a_once_the_starter_shares_the_check(self):
        w = World([camp("camp_0010", decision="FAIL", cluster="C1")], shared=True)
        out = w.run()
        self.assertEqual(1, len(made(out)), out)
        self.assertEqual([(PID, "C5")], w.calls)
        self.assertEqual([], errs(out))
        self.assertNotIn("failed", w.tests[0], "the old test is not marked failed by the card maker")

    def test_b3_dry_run_shows_the_same(self):
        w = World([camp("camp_0010", decision="FAIL")])
        out = w.run(dry=True)
        self.assertEqual([], made(out))
        self.assertEqual(1, len(errs(out)))
        self.assertEqual([], w.calls)


class Healthy(unittest.TestCase):
    def test_h1_undecided_running_test_still_blocks_a_second_stage_a(self):
        for shared in (False, True):
            w = World([camp("camp_0030", decision=None, cluster="C5")], shared=shared)
            out = w.run()
            self.assertEqual([], made(out))
            self.assertEqual([], errs(out), "a running test blocks quietly, as before")
            self.assertEqual([], w.calls)

    def test_h1b_undecided_usr_repair_still_blocks(self):
        w = World([camp("camp_0031", stage="usr_repair")], shared=True)
        out = w.run()
        self.assertEqual(([], [], []), (made(out), errs(out), w.calls))

    def test_h2_decided_pass_does_not_get_a_second_identical_test(self):
        for shared in (False, True):
            w = World([camp("camp_0011", decision="PASS", cluster="C5", by="rule R2")], pick="C5", shared=shared)
            out = w.run()
            self.assertEqual([], made(out), out)
            self.assertEqual([], w.calls)
            e = errs(out)
            self.assertEqual(1, len(e), out)
            self.assertIn("camp_0011", e[0]["error"])
            self.assertIn("passed", e[0]["error"].lower())

    def test_h2b_decided_pass_on_lowercase_cluster_id_still_counts_as_identical(self):
        w = World([camp("camp_0011", decision="PASS", cluster="c5")], pick="C5", shared=True)
        out = w.run()
        self.assertEqual([], made(out))
        self.assertEqual([], w.calls)

    def test_h3_decided_pass_on_another_cluster_lets_the_next_pick_open(self):
        w = World([camp("camp_0011", decision="PASS", cluster="C2")], pick="C5", shared=True)
        out = w.run()
        self.assertEqual(1, len(made(out)), out)

    def test_h4_failed_test_without_a_verdict_does_not_block(self):
        w = World([camp("camp_0017", stage="usr_repair", failed=True)])
        out = w.run()
        self.assertEqual(1, len(made(out)), out)
        self.assertEqual([], errs(out))

    def test_h5_other_account_is_untouched(self):
        w = World([camp("camp_0010", decision="FAIL"), camp("camp_0040", pid=PID2)], stage_a=(PID, PID2))
        out = w.run()
        self.assertEqual([], made(out, PID2))
        self.assertEqual([], errs(out, PID2))


class FailedMeaningUnchanged(unittest.TestCase):
    def test_u1_qualification_card_check_is_unchanged(self):
        # a decided, not-failed Qualification Test still counts as live for the Qualification card (only Stage A changed)
        w = World([camp("camp_0012", stage="account_qualification", decision="REPLACE")], stage_a=(), qualification=(PID,))
        out = w.run(dry=True)
        self.assertEqual([], [c for c in out["created"] if c["stage"] == "account_qualification"])

    def test_u2_the_shared_helper(self):
        import account_stage as AS
        self.assertTrue(AS.stage_a_running(camp("a")))
        self.assertFalse(AS.stage_a_running(camp("a", decision="FAIL")))
        self.assertFalse(AS.stage_a_running(camp("a", decision="PASS")))
        self.assertFalse(AS.stage_a_running(camp("a", failed=True)))
        self.assertFalse(AS.stage_a_running(camp("a", archived=True)))
        self.assertFalse(AS.stage_a_running(camp("a", stage="account_qualification")))
        self.assertFalse(AS.stage_a_running(camp("a", stage="production")))
        self.assertTrue(AS.stage_a_running(camp("a", stage="pvr_repair")))

    def test_u3_account_stage_classify_keeps_its_answer(self):
        import account_stage as AS
        p = {"id": PID}
        q = camp("q", stage="account_qualification", decision="QUALIFY")
        self.assertEqual("stage_a", AS.classify(p, [q, camp("a1")], active_overrides={})["stage"])
        self.assertEqual("qualified", AS.classify(p, [q, camp("a1", decision="FAIL")], active_overrides={})["stage"])
        self.assertEqual("qualified", AS.classify(p, [q, camp("a1", failed=True)], active_overrides={})["stage"])
        self.assertEqual("stage_a", AS.classify(p, [q, camp("a1")], verdicts={"a1": {"gate_status": "WAIT"}},
                                                 active_overrides={})["stage"])
        self.assertEqual("qualified", AS.classify(p, [q, camp("a1")], verdicts={"a1": {"gate_status": "BELOW_TARGET"}},
                                                  active_overrides={})["stage"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
