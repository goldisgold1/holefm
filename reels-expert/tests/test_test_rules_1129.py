"""ap1129 TR: four test-rule changes the owner accepted ("INSTALL ALLOWED" for these four), each gated on its rule's NEW words being
in force, so until Vincent files them and they bind, every verdict is exactly today's.

  1  R-KPI-GUIDE  subs judged as a rate: subs under half of what the target funnel (R-FUNNEL) gives for the try's reach (Look /
                  Production) or profile visits (Profile) are WEAK and never rescue a miss
  2  R-KPI-GUIDE  money at target passes a step only when that step's own number is at least half its target; else hold
  3  R-PERSONA-ONE the 3 persona tries come after her first look: diagnose() no longer says "drop" after 3 looks (first + 2 tries)
  4  R-STAGEA-POP-RETRY  a Stage A fail with a winner in its batch gets ONE retry for that model on fresh sources
  +  state/iteration_tries.json: record / close_try / mark_grid_live under one lock (no lost row)

Script-style: sudo -u admin env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python tests/test_test_rules_1129.py
Stubs and temp folders only; never the live state (the rule table is replaced in-process; nothing is written to state/)."""
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import autoloop as A          # noqa: E402
import iterate_view as IV     # noqa: E402
import persona_reads as PR    # noqa: E402

# ---- rule words (verbatim). TODAY_* = the text in force / binding tonight; NEW_* = the drafts for Vincent to file.
FUNNEL = ("Funnel of record per 1M views: reach 55% (guardrail: reach / views <= 60% and <= the account's frozen baseline), profile visits "
          "2.5%, bio-link taps 30%, bridge-card clicks 90%, platform visits 90%, subscribers 12% = 401, first buyers 12% = 48, repeat 30%. "
          "Step marks are floors; the 400-subscribers-per-1M gate decides. The brand-core '8-12% of platform visits' and 'reach/view above "
          "60%' are superseded (core/funnel_chain.py).")
TODAY_KPI = ("Step targets are guides, not hard gates. Subs and money are the judge: when they are at target no upstream step fails, whatever "
             "its own number. A step target (for example profile-visit rate 2.5%) triggers a change only when the result downstream is also "
             "weak. No pass or fail on a try before 3,000 views on it. After that: under half the target with no subs coming in is a clear "
             "miss and fails; between half and the target is a near miss, which holds and keeps posting until 300 profile visits on that try, "
             "and fails then if no subs have come in. The three numbers (half the target, 3,000 views, 300 visits) are defaults chosen by "
             "Claude on the owner's word to decide, to be reset from real phone readings by working the target back from the money.")
NEW_KPI = ("Step targets are guides, not hard gates. Subs and money are the judge. No pass or fail on a try before 3,000 views on it. After "
           "that: under half the target with no subs coming in is a clear miss and fails; between half and the target is a near miss, which "
           "holds and keeps posting until 300 profile visits on that try, and fails then if no subs have come in. Subs are judged as a rate, "
           "not as any one sub: subs on a try are weak when they are under half of what the target funnel (R-FUNNEL) would give for that "
           "try's reach (Look and Production) or its profile visits (Profile), and weak subs count as no subs coming in, so they never rescue "
           "a miss. Money at target passes a step only when that step's own number is at least half of its target; under that, or when the "
           "number cannot be read, the step is not judged and holds, never passed. The numbers (half the target, 3,000 views, 300 visits, "
           "half of the funnel's subs) are defaults chosen by Claude on the owner's word to decide, to be reset from real phone readings by "
           "working the target back from the money.")
TODAY_PERSONA = ("Persona tries change one thing per try. Outfit type first. Hair only when the market map shows hair matters for creators "
                 "like her or outfit tries have failed; a hair change needs a new reference picture and Vincent approval. Whole outfit-and-hair "
                 "combos are ranked from winning creators, but a try still changes one thing where it can. The size of the change follows the "
                 "size of the miss: after a near miss the next try is the closest better look; after a clear miss it is the furthest one. "
                 "Maximum 3 persona tries; after that the verdict is face and body, which means a new model (card to Vincent).")
NEW_PERSONA = ("Persona tries change one thing per try. Outfit type first. Hair only when the market map shows hair matters for creators like "
               "her or outfit tries have failed; a hair change needs a new reference picture and Vincent approval. Whole outfit-and-hair combos "
               "are ranked from winning creators, but a try still changes one thing where it can. The size of the change follows the size of "
               "the miss: after a near miss the next try is the closest better look; after a clear miss it is the furthest one. Maximum 3 "
               "persona tries, counted after her first look (the first look is not a try, so she gets 4 looks in all); the drop setting "
               "persona_versions_before_drop (R-MODEL-AFTER) counts the same tries. After the third failed try the verdict is face and body, "
               "which means a new model (card to Vincent).")
NEW_RETRY = ("Failed with a pop: a cluster that fails Stage A for a model, but whose failed batch had at least one winner, may be picked ONE "
             "more time for that model with a fresh set of sources (no source of the failed batch is used again; the retry needs 6 usable "
             "sources outside it). ...")


def table(**texts):
    rules = {k: {"id": k, "text": v} for k, v in texts.items()}
    return lambda rid: rules.get(rid)


def today_kpi_guide(raw, rate, line, visits, down, cfg, views=None):
    """VERBATIM copy of autoloop.kpi_guide as it was before ap1129 TR (the reference for 'not in force = identical')."""
    _f = A._f
    cfg, down = (cfg or A.KPI_GUIDE_DEFAULTS), (down or {})
    cs, mv, hv = float(cfg.get("clear_miss_share", 0.5)), int(cfg.get("min_views", 3000)), int(cfg.get("hold_visits", 300))
    at, subs = down.get("at_target"), down.get("subs_in")
    r, ln, vi, vw = _f(rate), _f(line), _f(visits), _f(views)
    miss = None
    if raw == "fail" and r is not None and ln:
        miss = "clear" if r < cs * ln else ("near" if r < ln else None)
    info = {"rule": cfg.get("rule") or A.KPI_GUIDE_RULE, "step_verdict": raw, "rate": r, "target": ln, "views": vw, "visits": vi,
            "subs_in": subs, "at_target": at, "money": down.get("why"), "clear_miss_share": cs, "min_views": mv, "hold_visits": hv}

    def out(v, why):
        return {"verdict": v, "why": why, "miss": miss, "kpi": dict(info, verdict=v, why=why, miss=miss)}
    if raw not in ("pass", "fail"):
        return out(raw, "")
    if at is True:
        return out("pass", "subs and money are at target: no step fails, whatever its own number")
    if raw == "pass":
        return out("pass", "")
    if vw is None:
        return out(None, "hold: views on this try are unknown, so no pass or fail yet")
    if vw < mv:
        return out(None, f"too early: {vw:,.0f} of {mv:,} views on this try; keep posting")
    if miss == "clear":
        if subs is False:
            return out("fail", f"clear miss: {r:g} is under half the target {ln:g}, with no subs coming in")
        return out(None, "clear miss, but " + ("subs are coming in: hold and keep posting" if subs else "subs cannot be read: hold"))
    if vi is None:
        return out(None, "near miss: profile visits on this try are unknown (the phone sent no readings), so the hold stays open")
    if vi < hv:
        return out(None, f"near miss: hold and keep posting ({vi:,.0f} of {hv:,} profile visits on this try)")
    if subs is False:
        return out("fail", f"near miss held to {hv:,} profile visits on this try with no subs: the try is weak")
    return out(None, "near miss at the visit limit, but " + ("subs are coming in: hold and keep posting" if subs else "subs cannot be read: hold"))


GRID = [(raw, rate, vis, views, subs, at) for raw in ("pass", "fail", None) for rate in (None, 0.005, 0.015, 0.03)
        for vis in (None, 100, 300, 2000) for views in (None, 2000, 5000) for subs in (None, False, True) for at in (None, False, True)]


class NotInForce(unittest.TestCase):
    """The text in force today (and tonight's binding text) gives exactly today's config and verdicts."""

    def test_cfg_today_has_no_new_parts(self):
        with mock.patch.object(A, "_table_rule", table(**{"R-KPI-GUIDE": TODAY_KPI, "R-FUNNEL": FUNNEL})):
            cfg = A.kpi_guide_cfg()
        self.assertEqual(dict(A.KPI_GUIDE_DEFAULTS, rule="R-KPI-GUIDE"), cfg)

    def test_every_verdict_identical_to_today(self):
        with mock.patch.object(A, "_table_rule", table(**{"R-KPI-GUIDE": TODAY_KPI, "R-FUNNEL": FUNNEL})):
            cfg = A.kpi_guide_cfg()
        diff = []
        for raw, rate, vis, views, subs, at in GRID:
            down = {"subs_in": subs, "at_target": at, "why": "w", "subs": 1.0}
            new = A.kpi_guide(raw, rate, 0.025, vis, down, cfg, views=views)
            try:
                new2 = A.kpi_guide(raw, rate, 0.025, vis, down, cfg, views=views, reach=50000.0, step="look")
            except TypeError:
                new2 = new
            old = today_kpi_guide(raw, rate, 0.025, vis, down, cfg, views=views)
            if new != old or new2 != old:
                diff.append((raw, rate, vis, views, subs, at))
        self.assertEqual([], diff, f"{len(diff)} of {len(GRID)} cases differ from today")

    def test_diagnose_today_drops_after_three_looks(self):
        grid = {c: {v: {"n": 9, "pvr": 0.01, "enough": True} for v in (1, 2, 3)} for c in ("C1", "C2")}
        with mock.patch.object(PR, "RULE_HOOK", table(**{"R-PERSONA-ONE": TODAY_PERSONA}), create=True):
            self.assertEqual("drop", PR.diagnose(grid, [1, 2, 3], None, 3)["verdict"])

    def test_retry_off_is_nothing(self):
        import stagea_retry as SRT
        with mock.patch.object(SRT, "RULE_HOOK", table()):
            self.assertEqual({}, SRT.retry_for_account("ig_a1", {"C7"}))
            self.assertEqual(set(), SRT.avoid_sources("T2", camps=[{"id": "T2", "pop_retry": {"avoid_sources": ["X"]}}]))
            self.assertIsNone(SRT.stamp_new("T2"))


class SubsRate(unittest.TestCase):
    """Change 1: weak subs (under half of what the target funnel gives) never rescue a miss."""

    def cfg(self):
        with mock.patch.object(A, "_table_rule", table(**{"R-KPI-GUIDE": NEW_KPI, "R-FUNNEL": FUNNEL})):
            return A.kpi_guide_cfg()

    def test_cfg_reads_the_funnel_on_record(self):
        sr = self.cfg()["subs_rate"]
        self.assertAlmostEqual(0.3 * 0.9 * 0.9 * 0.12, sr["per_visit"])
        self.assertAlmostEqual(0.025 * 0.3 * 0.9 * 0.9 * 0.12, sr["per_reach"])
        self.assertAlmostEqual(401, 1e6 * 0.55 * sr["per_reach"], delta=1)   # R-FUNNEL's own "subscribers ... = 401" per 1M views
        self.assertEqual(0.5, sr["share"])
        self.assertEqual((3000, 300), (self.cfg()["min_views"], self.cfg()["hold_visits"]))   # the owner's numbers stay

    def test_clear_miss_weak_subs_fails_with_the_working(self):
        r = A.kpi_guide("fail", 0.009, 0.025, 900, {"subs_in": True, "subs": 3, "at_target": False}, self.cfg(), views=150000,
                        reach=100000, step="look")
        self.assertEqual("fail", r["verdict"], r)
        self.assertIn("the target funnel gives 72.9 for her 100,000 reach", r["why"])
        self.assertIn("weak", r["why"])

    def test_clear_miss_strong_subs_holds(self):
        r = A.kpi_guide("fail", 0.009, 0.025, 900, {"subs_in": True, "subs": 40, "at_target": False}, self.cfg(), views=150000,
                        reach=100000, step="look")
        self.assertIsNone(r["verdict"])
        self.assertIn("strong enough", r["why"])

    def test_profile_step_uses_visits(self):
        r = A.kpi_guide("fail", 0.25, 0.30, 1000, {"subs_in": True, "subs": 5, "at_target": False}, self.cfg(), views=90000, step="profile")
        self.assertEqual("fail", r["verdict"], r)
        self.assertIn("29.2 for her 1,000 profile visits", r["why"])

    def test_count_unknown_holds_never_fails(self):
        r = A.kpi_guide("fail", 0.009, 0.025, 900, {"subs_in": True, "subs": None, "at_target": False}, self.cfg(), views=150000,
                        reach=100000, step="look")
        self.assertIsNone(r["verdict"])
        self.assertIn("cannot be judged as a rate", r["why"])

    def test_unreadable_funnel_holds(self):
        with mock.patch.object(A, "_table_rule", table(**{"R-KPI-GUIDE": NEW_KPI, "R-FUNNEL": "words with no numbers"})):
            cfg = A.kpi_guide_cfg()
        r = A.kpi_guide("fail", 0.009, 0.025, 900, {"subs_in": True, "subs": 3, "at_target": False}, cfg, views=150000, reach=1e5, step="look")
        self.assertIsNone(r["verdict"])

    def test_no_subs_fails_as_today(self):
        r = A.kpi_guide("fail", 0.009, 0.025, 900, {"subs_in": False, "subs": 0, "at_target": False}, self.cfg(), views=150000,
                        reach=100000, step="look")
        self.assertEqual("fail", r["verdict"])

    def test_road_rules_passes_reach_and_count(self):
        v = {"verdict": "fail", "key": "v2", "evidence": {}, "why": "x",
             "kpi_in": {"rate": 0.009, "line": 0.025, "visits": 900, "views": 150000, "reach": 100000, "tests": ["T1"], "accounts": []}}
        with mock.patch.object(A, "_downstream", lambda *a, **k: {"subs_in": True, "at_target": False, "why": "w"}), \
                mock.patch.object(A, "_subs_count", lambda *a, **k: 3.0):
            out = A._road_rules("look", "M1", v, {}, None, self.cfg())
        self.assertEqual("fail", out["verdict"], out)
        self.assertEqual(3.0, out["kpi"]["subs"])


class MoneyFloor(unittest.TestCase):
    """Change 2: money at target passes a step only from half its own target."""

    def cfg(self, text):
        with mock.patch.object(A, "_table_rule", table(**{"R-KPI-GUIDE": text, "R-FUNNEL": FUNNEL})):
            return A.kpi_guide_cfg()

    def test_today_money_passes_any_step(self):
        r = A.kpi_guide("fail", 0.009, 0.025, 900, {"subs_in": True, "at_target": True}, self.cfg(TODAY_KPI), views=150000)
        self.assertEqual("pass", r["verdict"])

    def test_under_half_holds_not_passed(self):
        r = A.kpi_guide("fail", 0.009, 0.025, 900, {"subs_in": True, "subs": 300, "at_target": True}, self.cfg(NEW_KPI), views=150000,
                        reach=1e5, step="look")
        self.assertIsNone(r["verdict"], r)
        self.assertIn("hold, not passed", r["why"])

    def test_half_or_more_passes(self):
        r = A.kpi_guide("fail", 0.015, 0.025, 900, {"subs_in": True, "subs": 300, "at_target": True}, self.cfg(NEW_KPI), views=150000,
                        reach=1e5, step="look")
        self.assertEqual("pass", r["verdict"])

    def test_unknown_number_holds(self):
        r = A.kpi_guide("fail", None, 0.025, 900, {"subs_in": True, "at_target": True}, self.cfg(NEW_KPI), views=150000)
        self.assertIsNone(r["verdict"])

    def test_own_pass_still_passes(self):
        r = A.kpi_guide("pass", 0.03, 0.025, 900, {"subs_in": True, "at_target": True}, self.cfg(NEW_KPI), views=150000)
        self.assertEqual("pass", r["verdict"])


class PersonaTries(unittest.TestCase):
    """Change 3: the face-and-body verdict comes after 3 tries AFTER her first look (4 looks), as R-PERSONA-ONE and the picker count."""

    def grid(self, n):
        return {c: {v: {"n": 9, "pvr": 0.01, "enough": True} for v in range(1, n + 1)} for c in ("C1", "C2")}

    def test_three_looks_is_not_yet_a_drop(self):
        with mock.patch.object(PR, "RULE_HOOK", table(**{"R-PERSONA-ONE": NEW_PERSONA}), create=True):
            d = PR.diagnose(self.grid(3), [1, 2, 3], None, 3)
        self.assertEqual("look", d["verdict"], d)
        self.assertEqual(2, d.get("tries_failed"))

    def test_four_looks_drop(self):
        with mock.patch.object(PR, "RULE_HOOK", table(**{"R-PERSONA-ONE": NEW_PERSONA}), create=True):
            d = PR.diagnose(self.grid(4), [1, 2, 3, 4], None, 3)
        self.assertEqual("drop", d["verdict"], d)
        self.assertIn("3 persona tries after her first look", d["why"])

    def test_picker_and_drop_rule_agree(self):
        """The picker's 3 = tries after the first look (persona_reads._drop_rule counts 'reel' halves only, the first is 'first')."""
        self.assertEqual(3, IV.MAX_PERSONA_TRIES)
        vers = [{"n": 1, "half": "first", "read": {"verdict": "fail"}}] + [{"n": i, "half": "reel", "read": {"verdict": "fail"}} for i in (2, 3)]
        self.assertFalse(PR._drop_rule(vers, 3)["drop"])
        self.assertTrue(PR._drop_rule(vers + [{"n": 4, "half": "reel", "read": {"verdict": "fail"}}], 3)["drop"])


class PopRetry(unittest.TestCase):
    """Change 4: Stage A failed with a pop -> ONE retry per model, fresh sources, never a second, never global."""

    def setUp(self):
        import stagea_retry as SRT
        self.SRT = SRT
        self.accs = [{"profile_id": "ig_a1", "model": "M1"}, {"profile_id": "ig_b1", "model": "M2"}]

        def camp(i, pid="ig_a1", views=(4000, 300, 200, 250, 280, 310), us=35, failed=True, **kw):
            rows = [{"n": n, "views": v, "us_pct": us, "published_at": f"2026-11-1{n}T12:00:00Z", "ec_id": f"EC{i}{n}",
                     "reel_url": f"https://www.instagram.com/reel/R{i}{n}/"} for n, v in enumerate(views)]
            return {"id": i, "profile_id": pid, "ofm_stage": "stage_a", "strategy_cluster": {"id": "CX7"},
                    "qualification_read": {"rows": rows}, **({"failed": {"at": "2026-11-20T00:00:00Z", "by": "rule R2"}} if failed else {}), **kw}
        self.camp = camp
        self.kw = {"median_of": lambda pid, at: 400.0, "sources_of": lambda t: {f"S{t['id']}{n}" for n in range(6)},
                   "usable_of": lambda c: [f"ST1{n}" for n in range(6)] + [f"F{n}" for n in range(8)]}

    def status(self, camps, model="M1", **over):
        with mock.patch("cluster_bank.model_of_test", lambda t, accs: {"ig_a1": "M1", "ig_b1": "M2"}.get(t.get("profile_id"))):
            return self.SRT.status(model, "CX7", camps, self.accs, **{**self.kw, **over})

    def test_winner_gives_one_retry_on_fresh_sources(self):
        s = self.status([self.camp("T1")])
        self.assertTrue(s["retry"], s)
        self.assertEqual(sorted(f"ST1{n}" for n in range(6)), s["avoid_sources"])
        self.assertEqual(8, s["fresh"])

    def test_no_winner_no_retry(self):
        self.assertFalse(self.status([self.camp("T1", views=(2900, 300, 200, 250, 280, 310))])["retry"])   # under 3,000 views
        self.assertFalse(self.status([self.camp("T1", views=(3500, 300, 200, 250, 280, 310))], median_of=lambda p, a: 800.0)["retry"])   # under 5x

    def test_unknown_us_is_not_a_winner(self):
        self.assertFalse(self.status([self.camp("T1", us=None)])["retry"])

    def test_never_a_second_retry(self):
        s = self.status([self.camp("T1"), self.camp("T2", failed=False, pop_retry={"of": "T1"})])
        self.assertFalse(s["retry"])
        self.assertIn("already had its one retry", s["why"])
        self.assertFalse(self.status([self.camp("T1"), self.camp("T2")])["retry"])   # two fails

    def test_per_model_never_global(self):
        camps = [self.camp("T1")]
        self.assertTrue(self.status(camps, "M1")["retry"])
        self.assertIn("no failed Stage A", self.status(camps, "M2")["why"])

    def test_too_few_fresh_sources(self):
        s = self.status([self.camp("T1")], usable_of=lambda c: [f"ST1{n}" for n in range(6)] + ["F1", "F2"])
        self.assertFalse(s["retry"])
        self.assertIn("only 2 usable sources outside the failed batch", s["why"])

    def test_sources_not_on_record_no_retry(self):
        self.assertFalse(self.status([self.camp("T1")], sources_of=lambda t: None)["retry"])

    def test_rank_lets_it_back_in_with_its_normal_score(self):
        import next_test as NT
        data = {"clusters": [{"id": "CX7", "evidence_level": "PROMISING", "assessment": {"criteria": {}}},
                             {"id": "CX9", "evidence_level": "TESTING", "assessment": {"criteria": {"brand_fit": {"grade": "High"}}}}]}
        tests = [self.camp("T1")]
        inputs = dict(self.kw, camps=tests, accounts=self.accs, resolve=None)
        with mock.patch.object(self.SRT, "RULE_HOOK", table(**{"R-STAGEA-POP-RETRY": NEW_RETRY})), \
                mock.patch.object(self.SRT, "INPUTS_HOOK", lambda: inputs, create=True), \
                mock.patch("cluster_bank.model_of_account", lambda a: "M1"), \
                mock.patch("cluster_bank.model_of_test", lambda t, accs: "M1"), mock.patch("cluster_bank.bank_on", lambda: False):
            on = NT.rank_clusters("ig_a1", tests, data=data, limit=5)
        with mock.patch.object(self.SRT, "RULE_HOOK", table()), mock.patch("cluster_bank.bank_on", lambda: False):
            off = NT.rank_clusters("ig_a1", tests, data=data, limit=5)
        self.assertNotIn("CX7", [x["cluster_id"] for x in off])
        ids = [x["cluster_id"] for x in on]
        self.assertIn("CX7", ids)
        self.assertTrue(next(x for x in on if x["cluster_id"] == "CX7").get("pop_retry"))
        c9 = next((x for x in on if x["cluster_id"] == "CX9"), None)
        if c9 is not None and c9["score"] > next(x for x in on if x["cluster_id"] == "CX7")["score"]:
            self.assertLess(ids.index("CX9"), ids.index("CX7"), "the retry never jumps a better-ranked untested cluster")

    def test_slot_ready_avoids_the_failed_sources(self):
        import slot_ready as SLR
        seen = []

        def sources_for(cid, exclude=()):
            seen.append(set(exclude))
            return []
        SLR.run([{"key": "k1", "test_id": "T2", "cluster_id": "CX7", "n": 1}], cards=[], manifest={}, packs={}, sources_for=sources_for,
                dry=True, store={"slots": {}}, wake_states={}, avoid_for=lambda t: {"ST10", "ST11"} if t == "T2" else set())
        self.assertTrue(seen and {"ST10", "ST11"} <= seen[0], seen)

    def test_stamp_new_marks_the_retry_once(self):
        import state as S
        new = self.camp("T2", failed=False)
        new.pop("qualification_read")
        camps = [self.camp("T1"), new]
        wrote = []
        inputs = dict(self.kw, camps=camps, accounts=self.accs, resolve=None)
        with mock.patch.object(self.SRT, "RULE_HOOK", table(**{"R-STAGEA-POP-RETRY": NEW_RETRY})), \
                mock.patch.object(S, "get_campaign", lambda i: next(c for c in camps if c["id"] == i)), \
                mock.patch.object(S, "upsert_campaign", lambda c: wrote.append(c)), \
                mock.patch("cluster_bank.model_of_test", lambda t, accs: "M1"):
            st = self.SRT.stamp_new("T2", inputs=inputs)
        self.assertEqual("T1", (st or {}).get("of"), st)
        self.assertEqual(["T2"], [w["id"] for w in wrote])
        self.assertEqual(sorted(f"ST1{n}" for n in range(6)), wrote[0]["pop_retry"]["avoid_sources"])


class TriesLock(unittest.TestCase):
    """iteration_tries.json: two writers at once never lose a row."""

    def setUp(self):
        self.box = Path(tempfile.mkdtemp(prefix="tr1129_"))
        self.p = [mock.patch.object(IV, "STATE", self.box),
                  mock.patch.object(IV, "RULE_HOOK", lambda rid: {"id": rid, "text": "x"})]
        for x in self.p:
            x.start()
        real = IV._write_tries

        def slow(doc):
            time.sleep(0.3)
            real(doc)
        self.p2 = mock.patch.object(IV, "_write_tries", slow)
        self.p2.start()

    def tearDown(self):
        self.p2.stop()
        for x in self.p:
            x.stop()

    def test_two_records_at_once_keep_both(self):
        def rec(k):
            IV.record({"rule_live": True, "option": {"x": 1}, "model": "M1", "step": "persona", "verdict_key": k, "try_n": 1})
        ts = [threading.Thread(target=rec, args=(k,)) for k in ("v2", "v3")]
        for t in ts:
            t.start()
            time.sleep(0.05)
        for t in ts:
            t.join()
        self.assertEqual({"M1:persona:v2", "M1:persona:v3"}, {t["key"] for t in IV._tries_doc()["tries"]})

    def test_record_and_close_try_at_once_keep_both(self):
        ts = [threading.Thread(target=lambda: IV.record({"rule_live": True, "option": {"x": 1}, "model": "M1", "step": "persona",
                                                          "verdict_key": "v2", "try_n": 1})),
              threading.Thread(target=lambda: IV.close_try("M1", "look", "v2", "fail", version=2))]
        for t in ts:
            t.start()
            time.sleep(0.05)
        for t in ts:
            t.join()
        doc = IV._tries_doc()
        self.assertEqual(1, len(doc["tries"]))
        self.assertIn("M1:persona:v2", doc.get("verdicts") or {})


if __name__ == "__main__":
    unittest.main(verbosity=2)
