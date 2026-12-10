"""stagea-task-1202 ST-3: every Test whose Reels the machine makes (Stage A, repair, Production) gets its OWN open HoleOS task; none
= nothing is drafted.

Cause (measured Dec 2): a Test's job task was the Self copy of its weekly card. Since R-ONE-SCHEDULER (Vincent 2026-11-07 ~23:50 ICT
"Yes please remove any legacy shit", dashboard/task_sync.self_gate) every test:* card goes to Self cancelled: no Test made since Nov 7
has a copy, and every older copy is closed ("Done", camp_0015/0016 included; it passed the bridge only by its capital D). Self never
makes a second copy of a card it already copied. The bridge refuses a done / cancelled / archived task when a job is claimed and
copies the task's test_id onto the job at draft (server.py), so a Test's own open task always matches.
Now: self_gate adds one job ticket row per production_autorelease.ticket_tests() Test, with its OWN id (jt_<test>): Self's import
makes a NEW open Backlog task (no date: no calendar event, no row on his day); old card rows and their Done copies are untouched.
task_for_test = the newest OPEN Self task made for the Test (ticket, then old card), else None. Reverse lookups use any copy.
Temp state, stub Self lookup: nothing live is read or written.
Run: .venv/bin/python -m unittest tests.test_stagea_task_1202 < /dev/null   (STAGEA_TASK_CORE / STAGEA_TASK_DASH = patched dirs first)"""
import json
import os
import sqlite3
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "dashboard"), str(ROOT / "core")]
for env in ("STAGEA_TASK_DASH", "STAGEA_TASK_CORE"):
    if os.environ.get(env):
        sys.path.insert(0, os.environ[env])
import production_autorelease as AR  # noqa: E402
import handoff_rescue as HR  # noqa: E402  (before job_draft: it puts its own folder first on sys.path)
import work_planning as WP  # noqa: E402
import task_sync as TS  # noqa: E402

PID = "ig_scarlett"
CAMPS = [
    {"id": "camp_P", "name": "Prod P", "ofm_stage": "production", "mode": "next_n", "profile_id": PID},   # camp_0015 / 0016
    {"id": "camp_N", "name": "Stage A N", "ofm_stage": "stage_a", "mode": "reels", "profile_id": PID},   # a new Stage A Test
    {"id": "camp_R", "name": "Repair R", "ofm_stage": "usr_repair", "mode": "reels", "profile_id": PID},
    {"id": "camp_E", "ofm_stage": "stage_a", "mode": "reels", "profile_id": PID, "end": "2026-12-01",
     "qualification_read": {"decision": {"value": "NO_RESULT"}}},                                         # ended (camp_0029)
    {"id": "camp_F", "ofm_stage": "usr_repair", "mode": "reels", "profile_id": PID, "failed": True},     # parked (camp_0017)
    {"id": "camp_A", "ofm_stage": "stage_a", "mode": "reels", "profile_id": PID, "archived": True},
    {"id": "camp_C", "ofm_stage": "stage_a", "mode": "carousels", "profile_id": PID},
    {"id": "camp_Q", "ofm_stage": "account_qualification", "mode": "reels", "profile_id": PID},
]
TICKETED = {"camp_P", "camp_N", "camp_R"}


def card(tid):
    return WP._source_id("test:" + tid)


def jt(tid):
    return "jt_" + tid


class Box(unittest.TestCase):
    SELF = {}                                                       # {(owner, feed row id): {"id", "status"}}

    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="stagea-task-"))
        (self.d / "campaigns.json").write_text(json.dumps({"campaigns": CAMPS}))
        self.reads = []
        pl = types.ModuleType("problem_links")
        pl.self_copy = lambda owner, cid: self.reads.append((owner, cid)) or (dict(self.SELF[(owner, cid)]) if (owner, cid) in self.SELF else None)
        self.p = [mock.patch.object(AR, "STATE", self.d), mock.patch.dict(sys.modules, {"problem_links": pl})]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in reversed(self.p):
            x.stop()


class TaskForTest(Box):
    SELF = {("ceo", card("camp_P")): {"id": "plan-P-old", "status": "Done"},            # camp_0015: old copy closed ...
            ("ceo", jt("camp_P")): {"id": "plan-P-ticket", "status": "Backlog"},        # ... its job ticket open
            ("ceo", jt("camp_N")): {"id": "plan-N-ticket", "status": "Backlog"},
            ("coo", jt("camp_R")): {"id": "plan-R-ticket", "status": "Scheduled"},
            ("ceo", card("camp_E")): {"id": "plan-E-old", "status": "Scheduled"},       # an old copy still open (pre Nov 7)
            ("ceo", jt("camp_F")): {"id": "plan-F-ticket", "status": "done"},
            ("ceo", card("camp_F")): {"id": "plan-F-old", "status": "Cancelled"},
            ("ceo", jt("camp_A")): {"id": "plan-A-ticket", "status": "ARCHIVED"}}

    def test_the_open_ticket_wins_over_a_done_card_copy(self):
        self.assertEqual(AR.task_for_test("camp_P"), "plan-P-ticket")
        self.assertEqual(AR.task_for_test("camp_N"), "plan-N-ticket")

    def test_no_open_task_means_none_in_any_case(self):
        for t in ("camp_F", "camp_A"):
            self.assertIsNone(AR.task_for_test(t), t)

    def test_an_open_old_card_copy_still_counts(self):
        self.assertEqual(AR.task_for_test("camp_E"), "plan-E-old")

    def test_elles_self_counts(self):
        self.assertEqual(AR.task_for_test("camp_R"), "plan-R-ticket")

    def test_no_copy_means_no_task_never_a_borrowed_one(self):
        self.assertIsNone(AR.task_for_test("camp_Q"))
        self.assertFalse(hasattr(AR, "line_task"))

    def test_reverse_identity_lists_every_copy_whatever_the_status(self):
        self.assertEqual(AR.own_tasks_for_test("camp_P"), ["plan-P-ticket", "plan-P-old"])
        self.assertEqual(AR.own_tasks_for_test("camp_Q"), [])

    def test_one_self_read_per_copy_per_cache(self):
        cache = {}
        for _ in range(3):
            AR.task_for_test("camp_P", cache), AR.own_tasks_for_test("camp_P", cache)
        self.assertEqual(sorted(self.reads), sorted([("ceo", jt("camp_P")), ("ceo", card("camp_P"))]))
        json.dumps(cache)                                                     # wake_events keeps it in its snapshot


class TicketTests(Box):
    def test_open_reel_tests_the_machine_makes(self):
        self.assertEqual(AR.ticket_tests(), {"camp_P": "Prod P", "camp_N": "Stage A N", "camp_R": "Repair R"})
        self.assertEqual(AR.ticket_row_id("camp_P"), "jt_camp_P")
        self.assertNotEqual(AR.ticket_row_id("camp_P"), card("camp_P"))


class SelfGate(Box):
    def rows(self, status="cancelled", eligible=False):
        return [{"id": card(t["id"]), "title": f"Test: {t['id']}", "details": "", "scheduled_date": "2026-12-03", "status": status,
                 "kind": "test", "owner": "codex", "owner_label": "Codex", "login": "", "owner_title": "AI agent (not a person)",
                 "source_eligible": eligible, "done_checks": [], "done_evidence": ""}
                for t in CAMPS] + [{"id": "wp_manual", "title": "Day block", "status": "planned", "scheduled_date": "2026-12-03",
                                    "login": "vincent", "owner_title": "CEO"}]

    def gate(self, rows, tickets=True, orphans=None):
        TS._TICKETS.update(key=None, map={})
        with mock.patch.object(TS, "STATE", self.d if tickets else self.d / "missing"), \
                mock.patch.object(TS, "_source_keys", lambda: {"wp_manual": "manual:work-1"}), \
                mock.patch.object(TS, "_self_orphans", lambda: dict(orphans or {})):
            return {r["id"]: r for r in TS.self_gate({"plan": {"tasks": rows}, "tasks": []})["plan"]["tasks"]}

    def test_each_ticket_test_gets_its_own_open_dateless_row(self):
        out = self.gate(self.rows())
        for t in TICKETED:
            r = out[jt(t)]
            self.assertEqual((r["status"], r["source_eligible"], r["scheduled_date"], r["login"], r["owner_title"], r["job_ticket"],
                              r["test_id"]), ("planned", True, None, "", "", True, t), t)
            self.assertNotIn("calendar_policy", r)
            self.assertTrue(r["title"].startswith("Job ticket: "))
        self.assertEqual({k for k in out if k.startswith("jt_")}, {jt(t) for t in TICKETED})

    def test_old_card_rows_go_out_exactly_as_before(self):
        for status, eligible in (("cancelled", False), ("planned", True)):
            with_t, without = self.gate(self.rows(status, eligible)), self.gate(self.rows(status, eligible), tickets=False)
            self.assertEqual({k: v for k, v in with_t.items() if not k.startswith("jt_")}, without)
            for t in CAMPS:
                self.assertEqual(with_t[card(t["id"])]["status"], "cancelled")
        self.assertEqual(with_t["wp_manual"]["status"], "planned")

    def test_a_ticket_whose_test_ended_is_closed_by_the_orphan_sweep(self):
        out = self.gate(self.rows(), orphans={jt("camp_E"): "Job ticket: E", jt("camp_N"): "Job ticket: N"})
        self.assertEqual(out[jt("camp_E")]["status"], "cancelled")
        self.assertEqual(out[jt("camp_N")]["status"], "planned")             # still emitted: never swept

    def test_self_import_makes_a_new_backlog_task_and_leaves_the_done_copy(self):
        out = self.gate(self.rows())
        existing = {"plan:" + card("camp_P")}                               # Self already holds the old (Done) copy
        # Self's own rules (transcendence server index.js): ensureAssignedPlanTasks imports a row that is mine (no login, no title ->
        # the owner), source_eligible not false, status planned / in_progress / blocked / waiting, and whose ref plan:<id> is new;
        # status Backlog without a date, calendarSyncStatus local_only, no scheduledStart. The plan pass closes a copy only when its
        # row is not open and the copy is not Done yet.
        r = out[jt("camp_P")]
        mine = not r["login"] and str(r["owner_title"]).strip().lower() in ("", "ceo", "owner")
        imported = mine and r["source_eligible"] is not False and r["status"] in ("planned", "in_progress", "blocked", "waiting") \
            and ("plan:" + r["id"]) not in existing
        status = "Backlog" if r.get("calendar_policy") == "war_map_only" else ("Scheduled" if r["scheduled_date"] else "Backlog")
        cal = "pending" if r["scheduled_date"] else "local_only"
        self.assertTrue(imported)
        self.assertEqual((status, cal, r["scheduled_date"]), ("Backlog", "local_only", None))
        old = out[card("camp_P")]
        self.assertFalse(old["status"] in ("planned", "in_progress", "blocked", "waiting"))   # old row closed, its copy is Done: no change


class ReverseLookup(Box):
    SELF = {("ceo", card("camp_P")): {"id": "plan-P-old", "status": "Done"},
            ("ceo", jt("camp_P")): {"id": "plan-P-ticket", "status": "Backlog"}}

    def test_a_jobs_task_names_its_test_through_any_copy(self):
        db = self.d / "queue.sqlite"
        con = sqlite3.connect(db)
        con.executescript("create table jobs(job_id text primary key, state text, created_at real, updated_at real, payload text);")
        now = time.time()
        con.executemany("insert into jobs values (?,?,?,?,?)", [
            ("j1", "completed", now, now, json.dumps({"task_id": "plan-P-old"})),
            ("j2", "completed", now, now, json.dumps({"task_id": "plan-P-ticket"})),
            ("j3", "completed", now, now, json.dumps({"task_id": "plan-OTHER", "marketing_test": "camp_N"}))])
        con.commit()
        con.close()
        st = types.ModuleType("state")
        st.get_campaigns = lambda: json.loads(json.dumps(CAMPS))
        with mock.patch.dict(sys.modules, {"state": st, "production_autorelease": AR}):
            self.assertEqual(HR.job_tests("j1", f"file:{db}?mode=ro"), {"camp_P"})
            self.assertEqual(HR.job_tests("j2", f"file:{db}?mode=ro"), {"camp_P"})
            self.assertEqual(HR.job_tests("j3", f"file:{db}?mode=ro"), {"camp_N"})


if __name__ == "__main__":
    unittest.main()
