"""ap1129 ENG: the engineering loop (core/eng_loop.py) -- every failure leaves the SYSTEM a memory: a ticket, a test, a recipe
where possible, a map line, and a count per part.
  E1  the three-way sort uses evidence: integrity, never once succeeded, persisted past the limit, a recipe that ran N days without
      clearing -> engineer; a known enabled recipe -> recipe; everything else -> retry. A person's wait is never an engineer fault.
      Every threshold is labelled GUESS or TARGET.
  E2  recipes: data plus thin calls to functions that already exist; only those proven on a real run are on; none may post, spend,
      approve or reject, change a rule or silence an alarm; a call recipe runs at most its cap a day, never in a dry run, and is
      checked afterwards (cleared or not)
  E3  tickets: an engineer alarm opens ONE ticket per cause and part (dedupe across runs), with evidence and what was tried;
      needs_owner for money, posting, rules, accounts, visible pages and a person's cause; a person cannot close a ticket by hand;
      it closes itself after an install once the alarm stayed away a full window; a dry run writes nothing; a broken file is set aside
  E4  the ledger refuses a fix with no scenario and no map update; counts per part (30 days) and per week; a class that comes back
      after a loop fix = "loop failure: same class twice", raised once; a third fix in one part in 30 days = ONE rebuild card
      (default keep as is); the weekly cap stops installs and says so; cards go out once through the doctor's card path
  E5  the fault classes are a fixed list; the seeded history uses only those classes and real proof paths; seeding twice adds nothing
  E6  the doctor's hook never stops the doctor, and a doctor run written elsewhere (a test) never touches the live loop
  E7  the nightly self-attack: a failing simulator scenario opens a ticket; the command carries a fresh seed and runs niced
  E8  what people read (owner cards) carries no internal codes and no money numbers
Stubs and temp folders only (ENG_STATE_DIR); never live state. Run: .venv/bin/python tests/test_eng_loop_1129.py
"""
import json
import os
import re
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
_TMP = tempfile.mkdtemp(prefix="eng-test-")
os.environ["ENG_STATE_DIR"] = _TMP          # before the import: the module never sees the live folder in this test

import eng_loop as EL  # noqa: E402
import doctor as DR  # noqa: E402

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
CODE = re.compile(r"\b(?:EC-[A-Z0-9-]+|camp_\d+|R-[A-Z][A-Z-]+|IG\d+|ig_\w+|job-[\w-]+|reels-[\w-]+|watch_\w+|ENG-\d+)\b")


def cause(cid, owner="code", n=1, oldest_h=0, station="watch", label=None, **kw):
    return {"id": cid, "station": station, "owner": owner, "model": "M1", "n": n, "oldest_h": oldest_h,
            "label": label or f"{cid} label", "fix": "fix it", "refs": ["r1"], "sample": "", "holders": [], **kw}


def wd(rows=(), alarms=(), at=NOW):
    return {"at": at.isoformat(), "stations": list(rows), "alarm_causes": list(alarms), "causes": list(alarms)}


def row(key, status="silent", last_at="2026-11-20T00:00:00+00:00", source="state/x.json at"):
    return {"key": key, "name": key, "kind": "station", "status": status, "last_at": last_at, "source": source, "silent_h": 10}


class Base(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.dir = Path(self.td.name)
        self.p = mock.patch.multiple(EL, STATE=self.dir, TICKETS=self.dir / "eng_tickets.json", LEDGER=self.dir / "eng_ledger.json",
                                     LOCK=self.dir / ".eng_loop.lock", MODULES_MD=self.dir / "MODULES.md")
        self.p.start()
        (self.dir / "MODULES.md").write_text("### Hand-off and rescue (core/handoff_rescue.py, run())\n### Pre-post checks (x)\n"
                                             "### Autopost and posting (x)\n### Job draft and render (x)\n", encoding="utf-8")
        self.scn = self.dir / "test_repro.py"
        self.scn.write_text("# reproduces the fault\n", encoding="utf-8")

    def tearDown(self):
        self.p.stop()
        self.td.cleanup()

    def tickets(self):
        return json.loads((self.dir / "eng_tickets.json").read_text())["tickets"]

    def ledger(self):
        return json.loads((self.dir / "eng_ledger.json").read_text())


class Sort(Base):
    def kind(self, c, w=None, mem=None, attempts=0):
        return EL.sort_cause(c, EL._row_for(c, w or wd()), mem or {}, NOW, attempts)

    def test_e1_integrity_is_engineer(self):
        for cid in ("watch_shared_video", "watch_handoff_not_video", "watch_hold_no_reason"):
            s = self.kind(cause(cid))
            self.assertEqual("engineer", s["kind"], cid)
            self.assertIn("integrity", s["why"])

    def test_e1_never_once_succeeded_is_engineer(self):
        w = wd([row("carousels_posted", last_at=None)])
        s = self.kind(cause("watch_carousels_posted", oldest_h=1), w)
        self.assertEqual("engineer", s["kind"])
        self.assertIn("never", s["why"])

    def test_e1_persisted_past_limit_is_engineer(self):
        lim = EL.cfg("persist_h")
        self.assertEqual("retry", self.kind(cause("watch_phone_readings", oldest_h=lim - 1), wd([row("phone_readings")]))["kind"])
        self.assertEqual("engineer", self.kind(cause("watch_phone_readings", oldest_h=lim + 1), wd([row("phone_readings")]))["kind"])
        mem = {"first_seen": (NOW - timedelta(hours=lim + 2)).isoformat()}
        self.assertEqual("engineer", self.kind(cause("caption_gate", oldest_h=0, station="made"), mem=mem)["kind"],
                         "the loop's own first-seen time counts, not only the cause's age")

    def test_e1_recipe_and_attempts(self):
        r = EL.recipe_for("handoff_24h")
        self.assertTrue(r and r["enabled"])
        self.assertEqual("recipe", self.kind(cause("handoff_24h", station="review", oldest_h=3))["kind"])
        s = self.kind(cause("handoff_24h", station="review", oldest_h=3), attempts=EL.cfg("max_attempts"))
        self.assertEqual("engineer", s["kind"])
        self.assertIn("did not clear", s["why"])

    def test_e1_bot_retry_and_person_never_engineer(self):
        self.assertEqual("retry", self.kind(cause("parked:producer", owner="producer", station="made", oldest_h=3))["kind"])
        s = self.kind(cause("render_cap", owner="Vincent", station="made", oldest_h=500))
        self.assertEqual("retry", s["kind"])
        self.assertTrue(s.get("waits_on_person"))

    def test_e1_thresholds_labelled(self):
        for k, v in EL.CONFIG.items():
            self.assertIn(v["label"], ("GUESS", "TARGET"), k)
            self.assertTrue(v.get("why"), k)
        for k in ("persist_h", "max_attempts", "clear_window_h", "ledger_days", "rebuild_after", "week_cap", "recipe_cap_day"):
            self.assertIn(k, EL.CONFIG)
        self.assertEqual(5, EL.cfg("week_cap"))
        self.assertEqual(3, EL.cfg("rebuild_after"))


class Recipes(Base):
    def test_e2_registry_points_at_existing_code(self):
        for r in EL.recipes():
            if r["kind"] == "function":
                mod, fn = r["fn"].split(":")
                m = __import__(mod)
                self.assertTrue(callable(getattr(m, fn, None)), r["fn"])
            else:
                self.assertTrue(r["fn"].startswith("/"), r["name"])
            self.assertIn(r["proven"], ("real", "tests"), r["name"])
            self.assertTrue(r["proof"], r["name"])

    def test_e2_only_proven_on_real_are_on_and_none_forbidden(self):
        rs = EL.recipes()
        self.assertTrue(any(r["enabled"] for r in rs))
        for r in rs:
            if r["enabled"]:
                self.assertEqual("real", r["proven"], r["name"])
                self.assertFalse(set(r["does"]) & EL.FORBIDDEN, r["name"])
            else:
                self.assertTrue(r["off_why"], r["name"])
            if r["proven"] == "tests":
                self.assertFalse(r["enabled"])
                self.assertIn("not proven", r["off_why"])
        aa = next(r for r in rs if r["fn"].endswith("auto_accept_step"))
        self.assertFalse(aa["enabled"], "accepting sources is approving content: never a recipe")

    def test_e2_bad_recipe_refused(self):
        bad = {"name": "x", "kind": "function", "fn": "m:f", "causes": ["c"], "mode": "call", "proven": "real", "proof": "p",
               "does": ["post"], "on": True}
        with mock.patch.object(EL, "RECIPES", [bad]):
            r = EL.recipes()[0]
        self.assertFalse(r["enabled"])
        self.assertIn("may never", r["off_why"])

    def test_e2_call_cap_dry_and_cleared(self):
        calls = []
        fn = lambda **kw: calls.append(kw) or {"restore": [1]}   # noqa: E731
        rec = {"name": "put back", "kind": "function", "fn": "fakemod:fix", "causes": ["watch_shared_video"], "mode": "call",
               "args": {"dry": False}, "proven": "real", "proof": "p", "does": ["restore a file"], "on": True}
        fake = types.SimpleNamespace(fix=fn)
        c = [cause("watch_shared_video")]
        with mock.patch.object(EL, "RECIPES", [rec]), mock.patch.dict(sys.modules, {"fakemod": fake}):
            EL.sync(c, now=NOW, dry=True, wd=wd())
            self.assertEqual([], calls, "a dry run never calls a recipe")
            EL.sync(c, now=NOW, wd=wd())
            EL.sync(c, now=NOW + timedelta(minutes=10), wd=wd())
            self.assertEqual(1, len(calls), "cap 1 a day")
            EL.sync([], now=NOW + timedelta(minutes=20), wd=wd())
        log = json.loads((self.dir / "eng_tickets.json").read_text())["recipe_log"]
        self.assertEqual(True, log[0]["cleared"])
        t = list(self.tickets().values())[0]
        self.assertEqual("put back", t["tried"][0]["recipe"])


class Tickets(Base):
    def test_e3_one_ticket_per_cause_and_part(self):
        c = [cause("watch_handoff_not_video", n=4, refs=["EC-DRAFT-1"])]
        EL.sync(c, now=NOW, wd=wd())
        EL.sync(c, now=NOW + timedelta(hours=1), wd=wd())
        ts = self.tickets()
        self.assertEqual(1, len(ts))
        t = list(ts.values())[0]
        for k in ("id", "title", "part", "since", "evidence", "tried", "status", "needs_owner"):
            self.assertIn(k, t)
        self.assertEqual("open", t["status"])
        self.assertEqual("hand-off and rescue", t["part"])
        self.assertEqual(4, t["evidence"]["n"])
        self.assertIn("EC-DRAFT-1", t["evidence"]["refs"])

    def test_e3_needs_owner(self):
        EL.sync([cause("watch_carousels_posted", oldest_h=400), cause("watch_handoff_not_video"),
                 cause("watch_stacked_money_read", oldest_h=400), cause("source_video_record", owner="chief", station="posted",
                                                                       oldest_h=400)],
                now=NOW, wd=wd([row("carousels_posted", last_at=None)]))
        by = {t["part"]: t["needs_owner"] for t in self.tickets().values()}
        self.assertTrue(by["carousel plan, flow and post"])
        self.assertTrue(by["Stacked money"])
        self.assertTrue(by["autopost and posting"])
        self.assertFalse(by["hand-off and rescue"])

    def test_e3_status_and_auto_close(self):
        c = [cause("watch_handoff_not_video")]
        EL.sync(c, now=NOW, wd=wd())
        tid = list(self.tickets())[0]
        with self.assertRaises(EL.Refused):
            EL.set_status(tid, "closed", by="someone")
        with self.assertRaises(EL.Refused):
            EL.set_status(tid, "made up", by="someone")
        EL.set_status(tid, "picked up", by="fixer", now=NOW)
        EL.set_status(tid, "installed on trial", by="fixer", now=NOW + timedelta(hours=1))
        win = EL.cfg("clear_window_h")
        at = lambda h: NOW + timedelta(hours=h)   # noqa: E731
        EL.sync([], now=at(2), wd=wd(at=at(2)))
        self.assertEqual("installed on trial", self.tickets()[tid]["status"])
        EL.sync(c, now=at(3), wd=wd(at=at(3)))            # the alarm came back inside the window
        EL.sync([], now=at(3 + win - 1), wd=wd(at=at(3 + win - 1)))
        self.assertEqual("installed on trial", self.tickets()[tid]["status"], "not a full window since it was last seen")
        EL.sync([], now=at(3 + win + 1), wd=wd(at=at(1)))
        self.assertEqual("installed on trial", self.tickets()[tid]["status"], "a stale watchdog result judges nothing")
        EL.sync([], now=at(3 + win + 1), wd=wd(at=at(3 + win + 1)))
        self.assertEqual("closed", self.tickets()[tid]["status"])

    def test_e3_open_ticket_not_closed_without_install(self):
        EL.sync([cause("watch_handoff_not_video")], now=NOW, wd=wd())
        EL.sync([], now=NOW + timedelta(days=5), wd=wd(at=NOW + timedelta(days=5)))
        t = list(self.tickets().values())[0]
        self.assertEqual("open", t["status"])
        self.assertTrue(t.get("quiet_since"))

    def test_e3_dry_writes_nothing_and_reports(self):
        r = EL.sync([cause("watch_handoff_not_video")], now=NOW, dry=True, wd=wd())
        self.assertFalse((self.dir / "eng_tickets.json").exists())
        self.assertEqual(1, len(r["would_open"]))

    def test_e3_broken_file_set_aside(self):
        (self.dir / "eng_tickets.json").write_text('{"tickets": {"ENG-001": ', encoding="utf-8")
        EL.sync([cause("watch_handoff_not_video")], now=NOW, wd=wd())
        self.assertEqual(1, len(self.tickets()))
        self.assertTrue(list(self.dir.glob("eng_tickets.json.bad-*")), "the broken file is kept aside, never lost")

    def test_e3_summary_is_expanded(self):
        alarms = [cause("watch_carousels_posted", oldest_h=400), cause("watch_handoff_not_video")]
        summ = cause("watch_summary", n=6)
        EL.sync([summ], now=NOW, wd=wd([row("carousels_posted", last_at=None)], alarms))
        self.assertEqual({"carousel plan, flow and post", "hand-off and rescue"}, {t["part"] for t in self.tickets().values()})


class Ledger(Base):
    def rec(self, part="hand-off and rescue", fc="wrong_link", at=None, **kw):
        a = dict(ticket_id="ENG-001", part=part, fault_class=fc, what_changed="x", scenario_added=str(self.scn), recipe_added="",
                 map_updated="docs/MODULES.md: " + part, proof_path=str(self.scn), by="fixer", now=at or NOW)
        a.update(kw)
        return EL.record_fix(**a)

    def test_e4_refuses_without_scenario_or_map(self):
        with self.assertRaises(EL.Refused):
            self.rec(scenario_added="")
        with self.assertRaises(EL.Refused):
            self.rec(scenario_added=str(self.dir / "missing.py"))
        with self.assertRaises(EL.Refused):
            self.rec(map_updated="")
        with self.assertRaises(EL.Refused):
            self.rec(map_updated="docs/MODULES.md", part="no such part")
        with self.assertRaises(EL.Refused):
            self.rec(fc="something new")
        self.assertFalse((self.dir / "eng_ledger.json").exists())
        e = self.rec()
        self.assertTrue(e["id"])

    def test_e4_counts(self):
        self.rec(at=NOW - timedelta(days=40))
        self.rec(fc="shared_key")
        self.rec(part="pre-post checks", fc="wait_no_clock")
        st = EL.stats(NOW)
        self.assertEqual(1, st["per_part_30d"]["hand-off and rescue"])
        self.assertEqual(1, st["per_part_30d"]["pre-post checks"])
        self.assertEqual(2, sum(st["per_week"].values()) - 1)

    def test_e4_loop_failure_same_class_twice_raised_once(self):
        self.rec(fc="wrong_link")
        self.rec(part="pre-post checks", fc="wrong_link", at=NOW + timedelta(hours=1))
        L = self.ledger()
        self.assertEqual("loop failure: same class twice", L["fixes"][-1]["loop"])
        notes = [n for n in L["notices"] if n["kind"] == "loop_failure"]
        self.assertEqual(1, len(notes))
        cards = []
        EL.sync([], now=NOW + timedelta(hours=2), wd=wd(), card=lambda *a: cards.append(a))
        EL.sync([], now=NOW + timedelta(hours=3), wd=wd(), card=lambda *a: cards.append(a))
        self.assertEqual(1, len(cards), "raised once")
        self.assertEqual("dev", cards[0][0])

    def test_e4_seeded_repeats_are_history_not_cards(self):
        self.rec(fc="wrong_link", seeded=True)
        self.rec(fc="wrong_link", seeded=True)
        self.assertEqual([], self.ledger()["notices"])
        self.assertEqual(2, len(EL.stats(NOW)["repeats"]["wrong_link"]))

    def test_e4_third_fix_in_part_one_rebuild_card(self):
        self.rec(fc="wrong_link", seeded=True)
        self.rec(fc="shared_key")
        self.assertEqual([], [n for n in self.ledger()["notices"] if n["kind"] == "rebuild"])
        self.rec(fc="missing_input")
        self.rec(fc="gate_disagree")
        reb = [n for n in self.ledger()["notices"] if n["kind"] == "rebuild"]
        self.assertEqual(1, len(reb), "ONE card, not one per further fix")
        self.assertIn("rebuild it or keep patching", reb[0]["title"])
        self.assertIn("Default: keep as is", reb[0]["body"])

    def test_e4_week_cap(self):
        cap = EL.cfg("week_cap")
        parts = ["hand-off and rescue", "pre-post checks", "autopost and posting", "job draft and render"]
        classes = list(EL.FAULT_CLASSES)
        for i in range(cap):
            self.assertTrue(EL.can_install(NOW)[0])
            self.rec(part=parts[i % 4], fc=classes[i], at=NOW + timedelta(minutes=i))
        ok, why = EL.can_install(NOW + timedelta(hours=1))
        self.assertFalse(ok)
        self.assertIn("cap", why)
        self.assertEqual(1, len([n for n in self.ledger()["notices"] if n["kind"] == "week_cap"]))
        self.assertTrue(EL.can_install(NOW + timedelta(days=8))[0], "a new week")

    def test_e4_card_failure_retried(self):
        self.rec(fc="wrong_link")
        self.rec(part="pre-post checks", fc="wrong_link")
        EL.sync([], now=NOW, wd=wd(), card=lambda *a: False)
        self.assertFalse([n for n in self.ledger()["notices"] if n.get("sent_at")])
        EL.sync([], now=NOW, wd=wd(), card=lambda *a: None)
        self.assertTrue(all(n.get("sent_at") for n in self.ledger()["notices"]))

    def test_e4_record_links_ticket(self):
        EL.sync([cause("watch_handoff_not_video")], now=NOW, wd=wd())
        tid = list(self.tickets())[0]
        e = self.rec(ticket_id=tid)
        self.assertIn(e["id"], self.tickets()[tid]["fixes"])


class Classes(Base):
    def test_e5_fixed_list_and_seed(self):
        self.assertGreaterEqual(len(EL.FAULT_CLASSES), 6)
        self.assertLessEqual(len(EL.FAULT_CLASSES), 12)
        for k, v in EL.FAULT_CLASSES.items():
            self.assertTrue(re.match(r"^[a-z_]+$", k))
            self.assertTrue(v)
        for s in EL.SEED:
            self.assertIn(s["fault_class"], EL.FAULT_CLASSES, s["id"])
            self.assertIn(s["part"], EL.PARTS, s["id"])
            self.assertTrue(s["proof_path"] and s["scenario_added"], s["id"])
        n = EL.seed_history(now=NOW)
        self.assertEqual(len(EL.SEED), n)
        self.assertEqual(0, EL.seed_history(now=NOW), "seeding twice adds nothing")
        self.assertTrue(all(f["seeded"] for f in self.ledger()["fixes"]))
        self.assertEqual([], self.ledger()["notices"], "seeding raises no card")


class Hook(unittest.TestCase):
    def test_e6_hook_never_stops_doctor_and_test_runs_are_cut(self):
        broken = types.SimpleNamespace(sync=mock.Mock(side_effect=RuntimeError("boom")))
        with mock.patch.dict(sys.modules, {"eng_loop": broken}), mock.patch.object(DR, "OUT", DR.LIVE / "doctor.json"), \
                mock.patch.object(DR, "_live_fns", lambda dry: {"card": None}):
            self.assertIsNone(DR.eng_sync([], NOW, True))
        broken.sync.assert_called_once()
        ok = types.SimpleNamespace(sync=mock.Mock(return_value={"ok": 1}))
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(sys.modules, {"eng_loop": ok}), \
                mock.patch.object(DR, "OUT", Path(td) / "doctor.json"):
            self.assertIsNone(DR.eng_sync([], NOW, True), "a doctor run written elsewhere never touches the live loop")
        ok.sync.assert_not_called()
        src = (ROOT / "core" / "doctor.py").read_text(encoding="utf-8")
        self.assertIn("eng_sync(causes, now, dry)", src, "run() hands its causes to the engineering loop")

    def test_e6_watchdog_keeps_ungrouped_alarms(self):
        import watchdog as WD
        r = WD.compute({}, NOW)
        self.assertIn("alarm_causes", r)
        self.assertEqual(r["would_fire"], len(r["alarm_causes"]))


class SelfAttack(Base):
    def test_e7_failing_scenario_opens_ticket(self):
        res = self.dir / "results.json"
        res.write_text(json.dumps({"summary": {"pass": 1, "fail": 1}, "results": [
            {"id": "I05_handoff_job_page", "status": "FAIL", "reason": "the job page was attached"},
            {"id": "I06_two_reels_one_file", "status": "PASS"}]}), encoding="utf-8")
        r = EL.selfattack_file(res, seed=123, now=NOW)
        self.assertEqual(1, len(r["opened"]))
        t = list(self.tickets().values())[0]
        self.assertEqual("hand-off and rescue", t["part"])
        self.assertIn("123", json.dumps(t["evidence"]))
        EL.selfattack_file(res, seed=124, now=NOW + timedelta(days=1))
        self.assertEqual(1, len(self.tickets()), "the same failing scenario is the same ticket")

    def test_e7_missing_results_is_a_ticket(self):
        r = EL.selfattack_file(self.dir / "nothing", seed=5, now=NOW, exit_code=1)
        self.assertEqual(1, len(r["opened"]))

    def test_e7_command_fresh_seed_niced(self):
        seen = []
        EL.selfattack_run(out=self.dir / "o", group="I", runner=lambda cmd, **kw: seen.append(cmd) or types.SimpleNamespace(returncode=0))
        EL.selfattack_run(out=self.dir / "o2", group="I", runner=lambda cmd, **kw: seen.append(cmd) or types.SimpleNamespace(returncode=0))
        self.assertEqual(["nice", "-n", "19"], seen[0][:3])
        self.assertIn("--seed", seen[0])
        self.assertIn("--group", seen[0])
        s1, s2 = seen[0][seen[0].index("--seed") + 1], seen[1][seen[1].index("--seed") + 1]
        self.assertNotEqual(s1, s2)
        self.assertEqual(s1, (self.dir / "o" / "seed.txt").read_text().strip())


class Plain(Base):
    def test_e8_owner_cards_plain(self):
        self.rec = Ledger.rec.__get__(self)
        self.rec(fc="wrong_link")
        self.rec(part="pre-post checks", fc="wrong_link")
        self.rec(fc="shared_key")
        self.rec(fc="missing_input")
        for n in self.ledger()["notices"]:
            txt = n["title"] + " " + n["body"]
            self.assertIsNone(CODE.search(txt), txt)
            self.assertNotIn("$", txt)
            self.assertNotIn("_", n["title"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
