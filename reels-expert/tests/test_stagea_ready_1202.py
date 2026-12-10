"""stagea-ready-1202 ST-2 + ST-1: a Stage A Test gets its own cards from the server, and its EC list fits the bridge contract.

ST-2 (camp_0029 had 0 cards): R-SLOT-READY's server card step (core/slot_ready) saw only Production batch slots and copied card
fields only from an earlier Production card of the same Test. Now an open Stage A Test on a bank vertical gets its design (3 ECs x
2 RVs) from distinct usable sources of its vertical through the Reel Workspace's own save_card + assign_test, at most the run's card
limit, never past the design, never twice.
ST-1 (camp_0017 had 4 cards): a card a person rejected in Review (remake_ok "skipped") stayed on the Test next to its replacement
and the job starter put all 4 into plan.ecs; the bridge's 3 x 2 contract refused every version. slot_ready.design_cards is the one
owner of "the Test's ECs": the card maker counts with it and the job starter lists it.
Temp card store, stubs only; the real Reel Workspace runs on a temp file; nothing live is written. The bridge contract is read
(read only) when this box has it. Run: .venv/bin/python -m unittest tests.test_stagea_ready_1202 < /dev/null"""
import contextlib
import json
import os
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
TMP = Path(tempfile.mkdtemp(prefix="stagea-ready-"))
os.environ.setdefault("JOB_STARTER_STATE_DIR", str(TMP / "js"))
import funnels  # noqa: E402
import reel_workspace as RW  # noqa: E402  (pinned: only its own functions are called, on a temp file)
import slot_ready as SR  # noqa: E402

NOW = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)
PID = "ig_zernio_scarlett"
TEST = {"id": "camp_0901", "name": "@scarlett - Stage A - V-1", "ofm_stage": "stage_a", "mode": "reels", "evidence_domain": "reel",
        "start": "2026-12-03", "end": None, "profile_id": PID, "strategy_cluster": {"id": "V-1", "label": "Talking · Says it raw"},
        "format": {"id": "talking_head", "label": "Talking Head"}, "icp": {"id": "ICP-01"}, "position": {"id": "POS-01"},
        "brand_core": {"id": "BC-01"}, "test_design": {"stage": "stage_a", "ecs": 3, "rvs_per_ec": 2}}


def _file(name):
    p = TMP / name
    p.write_bytes(b"x")
    return str(p)


SHEET = _file("sheet.jpg")
MAN = {f"ig:{c}": {"path": _file(f"{c}.mp4"), "duration_s": 12.0} for c in ("S1", "S2", "S3", "S4", "S5", "USED")}
MAN["ig:LONG"] = {"path": _file("LONG.mp4"), "duration_s": 44.0}
MAN["ig:DEAD"] = {"attempts": 3, "last_error": "unavailable to the burner (deleted)"}
USERS = [{"id": f"EC-USE-{i}", "source_references": [{"source_reel_id": "ig:USED"}], "workspace": {}} for i in range(4)]


class Box(unittest.TestCase):
    """The real Reel Workspace on a temp file; the Test store, campaign lock and USR bindings are stubs."""
    TESTS = {}

    def setUp(self):
        self.box = Path(tempfile.mkdtemp(dir=TMP))
        self._rw = (RW.CARDS, RW.LOCK)
        RW.CARDS, RW.LOCK = self.box / "episode_cards.json", self.box / ".episode_cards.lock"
        self._sr = (SR.SWITCH, SR.STORE, getattr(SR, "STAGEA_INPUTS_HOOK", None))
        SR.SWITCH, SR.STORE = self.box / "slot_ready.json", self.box / "slot_ready_state.json"
        tests = dict(self.TESTS or {TEST["id"]: TEST})
        self._s = (RW.S.get_campaign, RW.S.get_gen_queue, RW.S.campaigns_lock, funnels.is_deterministic_campaign)
        RW.S.get_campaign = lambda t: tests.get(t)
        RW.S.get_gen_queue = lambda: []
        RW.S.campaigns_lock = contextlib.nullcontext
        funnels.is_deterministic_campaign = lambda t: True
        uw = types.ModuleType("usr_workflow")
        uw.read = lambda: {"bindings": []}
        uw.package = lambda ref: None
        self._mods = mock.patch.dict(sys.modules, {"usr_workflow": uw})
        self._mods.start()
        RW._write({"version": 1, "cards": list(USERS)})

    def tearDown(self):
        self._mods.stop()
        RW.CARDS, RW.LOCK = self._rw
        SR.SWITCH, SR.STORE, SR.STAGEA_INPUTS_HOOK = self._sr
        RW.S.get_campaign, RW.S.get_gen_queue, RW.S.campaigns_lock, funnels.is_deterministic_campaign = self._s

    def cards(self):
        return RW._read()["cards"]

    def go(self, srcs, *, dry=False, limit=None, rejected=(), tests=None, exclude=()):
        return SR.stagea_run(tests if tests is not None else [TEST], cards=self.cards(), manifest=MAN, packs={}, rejected=rejected,
                             sources_for=lambda vid, exclude=(): [s for s in srcs if s not in exclude],
                             task_for=lambda t: "holefm-plan-T901", model_for=lambda t: "Scarlett", RW=RW, dry=dry,
                             cfg={"on": True, "require_pack": False}, limit=limit, now=NOW, exclude=exclude)

    def mine(self, tid="camp_0901"):
        return [c for c in self.cards() if tid in SR._tests_of(c)]


class StageATestGetsItsCards(Box):
    def test_a_new_stage_a_test_gets_its_3_x_2_design_in_one_pass(self):
        rep = self.go(["S1", "S2", "S3", "S4"])
        cards = self.mine()
        self.assertEqual(rep["cards_made"], 3)
        self.assertEqual(len(cards), 3)
        self.assertEqual(len({SR._primary(c) for c in cards}), 3)                    # 3 distinct sources
        self.assertEqual(sorted(SR._primary(c) for c in cards), ["S1", "S2", "S3"])   # the vertical's order
        for c in cards:
            self.assertEqual(c["stage"], "stage_a")
            self.assertEqual(c["strategy_cluster"], "V-1")
            self.assertEqual([v["changed_fields"] for v in c["variants"]], [[], ["caption_presentation"]])
            self.assertEqual(c["workspace"]["task_id"], "holefm-plan-T901")
            self.assertEqual(c["workspace"]["profile_id"], PID)
            self.assertIn("Scarlett", c["story"])
        self.assertTrue(rep["verdicts"]["camp_0901"]["ready"])

    def test_the_cards_pass_the_bridge_contract_as_stage_a_jobs(self):
        import job_draft as JD
        import job_starter as JS
        if JD._contract() is None:
            self.skipTest("bridge contract not readable here")
        self.go(["S1", "S2", "S3"])
        cards = SR.design_cards(self.cards(), "camp_0901")
        ecs = [c["id"] for c in cards]
        slot = {"test_id": "camp_0901", "cluster_id": "V-1", "cluster": "V-1", "account": "@scarlett", "due": "2026-12-03"}
        jp = types.ModuleType("job_preflight")
        jp.check = lambda ec, rv, card, source=True: (True, "can start", "")
        with mock.patch.dict(sys.modules, {"job_preflight": jp}):
            for c in cards:
                d = JD.draft_slot(slot, {**c, "variants": c["variants"][:1]}, task_id="holefm-plan-T901", manifest=MAN, cap_usd=20.0,
                                  model_name="Scarlett")
                self.assertTrue(d["complete"], d.get("why"))
                self.assertIsNone(JD.check_contract(JS.stagea_args(d["args"], ecs, 2, [])))

    def test_a_second_pass_makes_nothing(self):
        self.go(["S1", "S2", "S3", "S4"])
        before = [c["id"] for c in self.mine()]
        rep = self.go(["S1", "S2", "S3", "S4", "S5"])
        self.assertEqual(rep["cards_made"], 0)
        self.assertEqual([c["id"] for c in self.mine()], before)

    def test_the_card_limit_holds_and_the_next_pass_finishes(self):
        rep = self.go(["S1", "S2", "S3"], limit=2)
        self.assertEqual((rep["cards_made"], len(self.mine())), (2, 2))
        self.assertFalse(rep["verdicts"]["camp_0901"]["ready"])
        self.assertIn("card limit", rep["verdicts"]["camp_0901"]["reason"])
        rep = self.go(["S1", "S2", "S3"], limit=2)
        self.assertEqual((rep["cards_made"], len(self.mine())), (1, 3))
        self.assertEqual(self.go(["S1", "S2", "S3"], limit=0)["cards_made"], 0)

    def test_the_source_check_skips_bad_sources_and_says_why_when_the_vertical_runs_out(self):
        rep = self.go(["LONG", "DEAD", "USED", "S1", "S2"])
        self.assertEqual(sorted(SR._primary(c) for c in self.mine()), ["S1", "S2"])
        v = rep["verdicts"]["camp_0901"]
        self.assertFalse(v["ready"])
        self.assertIn("2 of 3 cards", v["reason"])
        self.assertIn("over 30 s", v["reason"])
        self.assertIn("used 4 times", v["reason"])

    def test_a_source_another_slot_took_this_pass_is_not_used(self):
        self.go(["S1", "S2", "S3", "S4"], exclude={"S1"})
        self.assertEqual(sorted(SR._primary(c) for c in self.mine()), ["S2", "S3", "S4"])

    def test_dry_plans_and_writes_nothing(self):
        before = RW.CARDS.read_bytes()
        rep = self.go(["S1", "S2", "S3"], dry=True)
        self.assertEqual(rep["cards_made"], 3)
        self.assertEqual(RW.CARDS.read_bytes(), before)

    def test_only_open_stage_a_tests_on_a_bank_vertical(self):
        def t(**kw):
            return {**TEST, **kw}
        camps = [t(id="a"), t(id="b", end="2026-12-01"), t(id="c", failed={"by": "owner"}), t(id="d", ofm_stage="usr_repair"),
                 t(id="e", mode="carousels"), t(id="f", strategy_cluster={"id": "NC9"}), t(id="g"),
                 t(id="h", qualification_read={"decision": {"value": "NO_RESULT"}}), t(id="i", archived=True)]
        got = SR.stagea_tests(camps, vertical_ok=lambda v: v.startswith("V-"), held=lambda tid: "held" if tid == "g" else None)
        self.assertEqual([x["id"] for x in got], ["a"])


class TheTestsECsFitTheContract(Box):
    def _four(self, posted_ec02=False):
        """camp_0017's shape: EC01-EC03, EC02 rejected in Review, EC04 its replacement."""
        self.go(["S1", "S2", "S3"])
        cards = self.mine()
        ec02 = cards[1]
        if posted_ec02:
            rows = RW._read()
            for c in rows["cards"]:
                if c["id"] == ec02["id"]:
                    c["variants"][0]["published_url"] = "https://www.instagram.com/reel/X/"
            RW._write(rows)
        return ec02["id"]

    def test_a_card_rejected_in_review_leaves_the_design_and_gets_one_replacement(self):
        ec02 = self._four()
        rep = self.go(["S1", "S2", "S3", "S4", "S5"], rejected={ec02})
        self.assertEqual(rep["cards_made"], 1)
        design = SR.design_cards(self.cards(), "camp_0901", {ec02})
        self.assertEqual(len(design), 3)
        self.assertNotIn(ec02, [c["id"] for c in design])
        self.assertEqual(sorted(SR._primary(c) for c in design), ["S1", "S3", "S4"])   # never the rejected card's source again
        self.assertEqual(len(self.mine()), 4)                                         # nothing deleted

    def test_a_rejected_card_with_a_posted_reel_still_counts(self):
        ec02 = self._four(posted_ec02=True)
        self.assertIn(ec02, [c["id"] for c in SR.design_cards(self.cards(), "camp_0901", {ec02})])
        self.assertEqual(self.go(["S4", "S5"], rejected={ec02})["cards_made"], 0)

    def test_too_many_cards_makes_nothing_and_says_so(self):
        self.go(["S1", "S2", "S3"])
        extra = SR.stagea_card(TEST, "S5", task_id=None, model_name="Scarlett")
        SR._save(extra, "camp_0901", RW)                                               # a 4th live card (by hand)
        rep = self.go(["S4"])
        v = rep["verdicts"]["camp_0901"]
        self.assertEqual(rep["cards_made"], 0)
        self.assertFalse(v["ready"])
        self.assertIn("4 cards count toward a 3-card design", v["reason"])

    def test_default_skipped_remake_leaves_the_design_and_reopens_without_flag(self):
        fake_ro = types.SimpleNamespace(entries=lambda: {
            "EC1": {"state": "skipped"},
            "EC2": {"state": "waiting", "default_skipped_at": "2026-12-05T02:20:44Z"},
            "EC3": {"state": "waiting"},
            "EC4": {"state": "approved"},
        })
        with mock.patch.dict(sys.modules, {"remake_ok": fake_ro}):
            got = SR.rejected_ecs()
        self.assertEqual(got, {"EC1", "EC2"})
        self.go(["S1", "S2", "S3"])
        ec02 = self.mine()[1]["id"]
        with mock.patch.dict(sys.modules, {"remake_ok": types.SimpleNamespace(entries=lambda: {
                ec02: {"state": "waiting", "default_skipped_at": "2026-12-05T02:20:44Z"}})}):
            rej = SR.rejected_ecs()
        rep = self.go(["S1", "S2", "S3", "S4", "S5"], rejected=rej)
        self.assertEqual(rep["cards_made"], 1)
        design = SR.design_cards(self.cards(), "camp_0901", rej)
        self.assertEqual(len(design), 3)
        self.assertNotIn(ec02, [c["id"] for c in design])

    def test_archived_cards_never_count(self):
        self.go(["S1", "S2", "S3"])
        rows = RW._read()
        rows["cards"][-1]["workspace"]["archived_at"] = "2026-12-03T00:00:00Z"
        RW._write(rows)
        self.assertEqual(len(SR.design_cards(self.cards(), "camp_0901")), 2)


class JobStarterListsTheDesign(Box):
    """job_starter.gather_stagea (read only) puts design_cards into plan.ecs: camp_0017's shape now passes the contract."""

    def _gather(self, rejected):
        import job_draft as JD
        import job_starter as JS
        root = Path(tempfile.mkdtemp(dir=TMP))
        (root / "state").mkdir()
        (root / "state" / "autoloop.json").write_text(json.dumps({"last_run": (NOW - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                                                  "bot_tasks": [{"code": "MAKE_REELS", "test_id": "camp_0901", "max_reels": 2}]}))
        (root / "state" / "wake_items.json").write_text(json.dumps({"items": {}}))
        man = root / "manifest.json"
        man.write_text(json.dumps({"items": MAN}))
        cards = self.cards()

        def mod(name, **fns):
            m = types.ModuleType(name)
            for k, v in fns.items():
                setattr(m, k, v)
            return m
        stubs = {"autopilot_scope": mod("autopilot_scope", mode_for=lambda m, s: "auto"),
                 "funnels": mod("funnels", profiles=lambda include_archived=True: [{"id": PID, "ig_handle": "scarlett"}]),
                 "job_exclusions": mod("job_exclusions", test_held=lambda t: None),
                 "model_guard": mod("model_guard", model_of=lambda pid: "M1", ok=lambda pid, test_id=None: (True, ""),
                                    name_of=lambda m: "Scarlett"),
                 "post_switch": mod("post_switch", load=lambda: {}),
                 "production_autorelease": mod("production_autorelease", task_for_test=lambda t, c=None: "holefm-plan-T901"),
                 "reel_workspace": mod("reel_workspace", _read=lambda: {"cards": cards}),
                 "state": mod("state", get_campaign=lambda t: TEST if t == "camp_0901" else None),
                 "verticals": mod("verticals", is_vertical=lambda v: True),
                 "remake_ok": mod("remake_ok", entries=lambda: {e: {"state": "skipped"} for e in rejected}),
                 "job_preflight": mod("job_preflight", check=lambda ec, rv, card, source=True: (True, "can start", ""))}
        saved = (JS.ROOT, JS.credit_room, JD.bridge_jobs, JD.MANIFEST, JD._cap)
        JS.ROOT, JS.credit_room = root, (lambda now, kind="test": {"n": 2})
        JD.bridge_jobs, JD.MANIFEST, JD._cap = (lambda since_days=60, db_path=None, strict=False: []), man, (lambda: 20.0)
        try:
            with mock.patch.dict(sys.modules, stubs):
                return JS.gather_stagea(NOW, {"autoloop_on": True})
        finally:
            JS.ROOT, JS.credit_room, JD.bridge_jobs, JD.MANIFEST, JD._cap = saved

    def test_camp_0017_shape_rejected_card_out_every_version_passes_the_contract(self):
        import job_draft as JD
        if JD._contract() is None:
            self.skipTest("bridge contract not readable here")
        self.go(["S1", "S2", "S3"])
        ec02 = self.mine()[1]["id"]
        self.go(["S1", "S2", "S3", "S4"], rejected={ec02})                     # the replacement (4 cards on the Test)
        snap = self._gather({ec02})
        rows = snap["cards"]["camp_0901"]
        self.assertTrue(rows, snap["tests"])
        self.assertNotIn(ec02, {r["ec_id"] for r in rows})
        for r in rows:
            self.assertEqual(len(r["draft"]["args"]["plan"]["ecs"]), 3)
            self.assertTrue(r["draft"]["complete"], r["draft"].get("why"))

    def test_without_the_review_reject_the_4_cards_are_refused_as_before(self):
        import job_draft as JD
        if JD._contract() is None:
            self.skipTest("bridge contract not readable here")
        self.go(["S1", "S2", "S3"])
        ec02 = self.mine()[1]["id"]
        self.go(["S1", "S2", "S3", "S4"], rejected={ec02})
        rows = self._gather(set())["cards"]["camp_0901"]                        # remake_ok says nothing: 4 live ECs
        self.assertTrue(rows)
        self.assertTrue(all(not r["draft"]["complete"] and "contract" in r["draft"]["missing"] for r in rows))


class WakeTickWiring(Box):
    def _inputs(self, tests):
        return lambda: {"tests": tests, "rejected": set(), "packs": {}, "task_for": lambda t: "holefm-plan-T901",
                        "model_for": lambda t: "Scarlett",
                        "sources_for": lambda vid, exclude=(): [s for s in ("S1", "S2", "S3", "S4") if s not in exclude]}

    def test_with_stagea_makes_the_cards_after_production_inside_one_limit(self):
        SR.STAGEA_INPUTS_HOOK = self._inputs([TEST])
        rep = {"cards_made": 2, "verdicts": {"k": {"source": "S1"}}, "_cards": self.cards()}
        out = SR.with_stagea(rep, now=NOW, manifest=MAN, dry=False, cfg={**SR.DEFAULTS, "on": True, "require_pack": False})
        self.assertEqual(out["stagea"]["cards_made"], 1)                         # 3 a run, Production made 2
        self.assertEqual([SR._primary(c) for c in self.mine()], ["S2"])          # never the source a slot took this pass
        st = json.loads(SR.STORE.read_text())
        self.assertIn("camp_0901", st["stagea"]["tests"])
        self.assertEqual(len([c for c in out["_cards"] if "camp_0901" in SR._tests_of(c)]), 1)

    def test_switch_stage_a_false_is_production_only(self):
        SR.STAGEA_INPUTS_HOOK = self._inputs([TEST])
        out = SR.with_stagea({"cards_made": 0, "_cards": self.cards()}, now=NOW, manifest=MAN, dry=False,
                             cfg={**SR.DEFAULTS, "on": True, "stage_a": False})
        self.assertEqual(out["stagea"], {"on": False})
        self.assertEqual(self.mine(), [])

    def test_a_stage_a_failure_never_undoes_the_production_result(self):
        SR.STAGEA_INPUTS_HOOK = lambda: 1 / 0
        rep = {"cards_made": 1, "ready": 1, "_cards": self.cards()}
        out = SR.with_stagea(rep, now=NOW, manifest=MAN, dry=False, cfg={**SR.DEFAULTS, "on": True})
        self.assertIn("error", out["stagea"])
        self.assertEqual((out["cards_made"], out["ready"]), (1, 1))

    def test_no_open_stage_a_test_reads_and_writes_nothing(self):
        SR.STAGEA_INPUTS_HOOK = self._inputs([])
        out = SR.with_stagea({"cards_made": 0, "_cards": self.cards()}, now=NOW, manifest=MAN, dry=False, cfg={**SR.DEFAULTS, "on": True})
        self.assertEqual(out["stagea"]["tests"], 0)
        self.assertFalse(SR.STORE.exists())

    def test_tick_runs_the_stage_a_part(self):
        SR.SWITCH.write_text(json.dumps({"on": True, "require_pack": False}))
        SR.STAGEA_INPUTS_HOOK = self._inputs([TEST])
        jd = types.ModuleType("job_draft")
        jd.bridge_jobs = lambda since_days=60, db_path=None, strict=False: []
        jd._model = lambda s: "Scarlett"
        ar = types.ModuleType("production_autorelease")
        ar.rule = lambda: {}
        ar._supply = lambda: {}
        ar.newest_sources = lambda *a, **k: []
        ar.task_for_test = lambda t, c=None: None
        with mock.patch.dict(sys.modules, {"job_draft": jd, "production_autorelease": ar, "reel_workspace": RW}):
            out = SR.tick([], now=NOW, cards=self.cards(), manifest=MAN)
        self.assertNotIn("error", out, out)
        self.assertEqual(out["stagea"]["cards_made"], 3)
        self.assertEqual(len(self.mine()), 3)


if __name__ == "__main__":
    unittest.main()
