"""ap1129 L1 item 5: the person's Next box (core/test_plan.py) gives the same answer as the machine's picker (core/next_test
rank_clusters) on a cluster that failed Stage A "with a pop", because both CALL core/stagea_retry.retry_for_account.
  R1 rule in force, failed with a winner, fresh sources: the picker may pick it once -> the box offers it (ready, not "tested before",
     with the retry's reason) and a plan for it is not refused
  R2 rule not in force: the picker does not pick it -> the box says "tested before" and refuses it (today's answer)
  R3 no winner in the failed batch / its one retry already used: "tested before", like the picker
  R4 the box's source and bank checks still apply to a retry cluster
  R5 the box asks stagea_retry (it never decides a retry itself): what retry_for_account answers is what the box uses; an error = no retry
Fixtures only (stagea_retry RULE_HOOK / INPUTS_HOOK, cluster_bank lookups mocked); nothing live is read or written.
Run: .venv/bin/python tests/test_plan_pop_retry_1129.py      (L1_ROOT=<folder> runs it against another copy: the break test)"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(os.environ.get("L1_ROOT") or Path(__file__).resolve().parent.parent)
LIVE = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "core"), str(LIVE / "core"), str(LIVE)]

import test_plan as TP  # noqa: E402
import stagea_retry as SRT  # noqa: E402
import next_test as NT  # noqa: E402

RULE = {"R-STAGEA-POP-RETRY": {"id": "R-STAGEA-POP-RETRY", "text": "Failed with a pop: ONE more time for that model ..."}}
ACCS = [{"profile_id": "ig_a1", "model": "M1"}, {"profile_id": "ig_b1", "model": "M2"}]


def camp(i, pid="ig_a1", views=(4000, 300, 200, 250, 280, 310), us=35, failed=True, **kw):
    rows = [{"n": n, "views": v, "us_pct": us, "published_at": f"2026-11-1{n}T12:00:00Z", "ec_id": f"EC{i}{n}",
             "reel_url": f"https://www.instagram.com/reel/R{i}{n}/"} for n, v in enumerate(views)]
    return {"id": i, "profile_id": pid, "ofm_stage": "stage_a", "strategy_cluster": {"id": "CX7"},
            "qualification_read": {"rows": rows}, **({"failed": {"at": "2026-11-20T00:00:00Z", "by": "rule R2"}} if failed else {}), **kw}


def src(have=20):
    return {"source_clusters": {"discovered": {"CX7": {"live": True, "name": "cx seven"}, "CX9": {"live": True, "name": "cx nine"}}},
            "source_supply": {"CX7": {"usable": have, "in_use": 0, "threshold": 14}, "CX9": {"usable": 20, "in_use": 0, "threshold": 14}},
            "stage_a_hold": {}}


class Same(unittest.TestCase):
    def world(self, camps, rule_on=True):
        inputs = {"camps": camps, "accounts": ACCS, "median_of": lambda pid, at: 400.0,
                  "sources_of": lambda t: {f"S{t['id']}{n}" for n in range(6)},
                  "usable_of": lambda c: [f"ST1{n}" for n in range(6)] + [f"F{n}" for n in range(8)], "resolve": None}
        return [mock.patch.object(SRT, "RULE_HOOK", (lambda rid: RULE.get(rid)) if rule_on else (lambda rid: None)),
                mock.patch.object(SRT, "INPUTS_HOOK", lambda: inputs),
                mock.patch("cluster_bank.model_of_account", lambda a, *x: {"ig_a1": "M1", "ig_b1": "M2"}.get(a)),
                mock.patch("cluster_bank.model_of_test", lambda t, accs: {"ig_a1": "M1", "ig_b1": "M2"}.get(t.get("profile_id"))),
                mock.patch("cluster_bank.bank_on", lambda: False)]

    def answers(self, camps, rule_on=True, have=20):
        ps = self.world(camps, rule_on)
        for p in ps:
            p.start()
        try:
            data = {"clusters": [{"id": "CX7", "evidence_level": "PROMISING", "assessment": {"criteria": {}}}]}
            picker = "CX7" in [x["cluster_id"] for x in NT.rank_clusters("ig_a1", camps, data=data, limit=5)]
            retry = TP.retry_live("ig_a1", {"CX7"})
            opts = TP.pool(src(have), {"CX7"}, model="M1", retry=retry)
            opt = next(o for o in opts if o["cluster"] == "CX7")
            why = TP.refuse("stage_a", "Vincent", opt)
            return picker, retry, opt, why
        finally:
            for p in reversed(ps):
                p.stop()

    def test_r1_pop_retry_offered_like_the_picker(self):
        picker, retry, opt, why = self.answers([camp("T1")])
        self.assertTrue(picker, "fixture: the picker allows the one retry")
        self.assertEqual({"CX7"}, set(retry))
        self.assertTrue(opt["ready"], opt)
        self.assertNotEqual("tested before", opt["why"])
        self.assertIn("pop", opt["retry_why"] or "")
        self.assertIsNone(why, "a plan for the retry cluster is not refused")

    def test_r2_rule_not_in_force_is_today(self):
        picker, retry, opt, why = self.answers([camp("T1")], rule_on=False)
        self.assertFalse(picker)
        self.assertEqual({}, retry)
        self.assertEqual("tested before", opt["why"])
        self.assertIn("was tested before", why)

    def test_r3_no_winner_or_retry_used(self):
        for camps in ([camp("T1", views=(2900, 300, 200, 250, 280, 310))],
                      [camp("T1"), camp("T2", failed=False, pop_retry={"of": "T1"})]):
            picker, retry, opt, why = self.answers(camps)
            self.assertFalse(picker, camps)
            self.assertEqual("tested before", opt["why"])
            self.assertIn("was tested before", why)

    def test_r4_sources_still_checked(self):
        picker, retry, opt, why = self.answers([camp("T1")], have=10)
        self.assertEqual({"CX7"}, set(retry))
        self.assertFalse(opt["ready"])
        self.assertEqual("needs 4 more sources", opt["why"])
        self.assertIn("10 of 14 sources", why)

    def test_r5_the_box_asks_stagea_retry(self):
        seen = []
        with mock.patch.object(SRT, "retry_for_account", lambda a, cl, inputs=None: seen.append((a, set(cl))) or {"CX7": {"why": "x"}}):
            self.assertEqual({"CX7": {"why": "x"}}, TP.retry_live("ig_a1", {"CX7", "CX9"}))
        self.assertEqual([("ig_a1", {"CX7", "CX9"})], seen)
        with mock.patch.object(SRT, "retry_for_account", side_effect=RuntimeError("boom")):
            self.assertEqual({}, TP.retry_live("ig_a1", {"CX7"}))
        self.assertEqual({}, TP.retry_live(None, {"CX7"}))
        self.assertEqual("tested before", next(o for o in TP.pool(src(), {"CX7"}, model="M1") if o["cluster"] == "CX7")["why"],
                         "no retry passed = today's answer")


    def test_r6_live_box_wiring_passes_her_account(self):
        import plain_names as PN
        import supply_refill as SUP
        ps = self.world([camp("T1")]) + [mock.patch.object(TP, "tested_live", lambda model=None: {"CX7"}),
                                         mock.patch.object(SUP, "_sources", lambda: src()), mock.patch.object(PN, "names", lambda: {}),
                                         mock.patch.object(TP, "account_live", lambda h: {"handle": "@a1", "profile_id": "ig_a1",
                                                                                          "model": "M1", "state": "stage_a"})]
        for p in ps:
            p.start()
        try:
            body, code = TP.api_get({"handle": "@a1"}, "Vincent")
            got = []
            opts = {o["cluster"]: o for o in body["options"]}
            r = TP.plan("Vincent", TP.account_live("@a1"), "CX7", TP.options_live("M1", "ig_a1"),
                        lambda *a: got.append(a) or {})
        finally:
            for p in reversed(ps):
                p.stop()
        self.assertEqual(200, code)
        self.assertTrue(opts["CX7"]["ready"], opts["CX7"])
        self.assertTrue(r["ok"], r)
        self.assertEqual([("M1", "ig_a1", "CX7", "Vincent")], got)


if __name__ == "__main__":
    unittest.main(verbosity=2)
