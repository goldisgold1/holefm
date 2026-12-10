"""fa2-1129 P2: a Reel attached by the hand-off rescue (or by the bridge's own attach, whose caller sends no test_id) keeps a card
with NO Test, and a card with no Test never posts ("the EC is not assigned to a Test"). Measured Nov 29: 7 such cards, each with a
bridge job that names its Test, 2 already approved in Review. Now the card gets the ONE Test its own job names (payload test_id /
marketing_test, or a live Test's HoleOS task), right after the attach: never over an existing Test, never 0 or 2+ Tests, never when
the model check disagrees; an assign failure never undoes the attach. Stubs only (temp bridge database, fake reel_workspace).
Rescue part: python3 tests/test_handoff_carry_test_1129.py   (the route part needs root: dashboard/app.py reads the root-only .env;
it is skipped when app cannot be imported)"""
import copy
import json
import os
import sqlite3
import sys
import tempfile
import threading
import types
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import handoff_rescue as HR  # noqa: E402
import engine_rule as ER  # noqa: E402

NOW = 1795795000.0
VID = "https://ai.example/bridge/files/abc/EC-A-higgsfield-wan3_0-1111111111.mp4"


def make_db(path, payloads):
    con = sqlite3.connect(path)
    con.executescript("""
    create table handoffs(job_id text, reel text, ec_card text, rv_id text, output_url text, status text, revision text,
      post_url text, request_id text, note text, by text, created_at real, updated_at real, primary key(job_id, reel));
    create table jobs(job_id text primary key, state text, created_at real, updated_at real, payload text);
    create table events(job_id text, kind text, data text);
    """)
    t = NOW - 5 * 3600
    for job, (ec, payload) in payloads.items():
        con.execute("insert into jobs values (?,?,?,?,?)", (job, "completed", t, t, json.dumps(payload)))
        con.execute("insert into events values (?,?,?)", (job, "stage", json.dumps(
            {"stage": "video_master", "url": VID.replace("EC-A", ec), "rv_id": "RV1", "ec_card": ec})))
    con.commit()
    con.close()


class FakeRW(types.ModuleType):
    class RevisionConflict(ValueError):
        pass

    def __init__(self, cards, assign_error=None):
        super().__init__("reel_workspace")
        self.cards, self.assigns, self.attaches, self.assign_error = cards, [], [], assign_error

    def _read(self):
        return {"cards": copy.deepcopy(self.cards)}

    def get_card(self, ec_id):
        return next((copy.deepcopy(c) for c in self.cards if c["id"] == ec_id), None)

    def _card(self, ec_id, rev):
        c = next(c for c in self.cards if c["id"] == ec_id)
        if int(c["workspace"]["revision"]) != int(rev):
            raise self.RevisionConflict("EC changed")
        return c

    def attach_output(self, ec_id, rv_id, *, output, qa_status, expected_revision, actor=""):
        c = self._card(ec_id, expected_revision)
        v = next((x for x in c.get("variants") or [] if x.get("id") == rv_id), None)
        if not v:
            raise ValueError("RV does not belong to this EC")
        v.update(output=output, qa_status=qa_status)
        c["workspace"]["revision"] += 1
        self.attaches.append((ec_id, rv_id))
        return copy.deepcopy(c)

    def assign_test(self, ec_id, test_id, *, expected_revision, actor=""):
        c = self._card(ec_id, expected_revision)
        if self.assign_error:
            raise ValueError(self.assign_error)
        c["workspace"].setdefault("test_assignments", []).append({"test_id": test_id})
        c["workspace"]["revision"] += 1
        self.assigns.append((ec_id, test_id, actor))
        return copy.deepcopy(c)


def card(ec, tests=None):
    return {"id": ec, "workspace": {"revision": 2, "status": "draft", "test_assignments": list(tests or [])},
            "variants": [{"id": f"{ec}-RV1"}]}


CAMPS = [{"id": "camp_0015"}, {"id": "camp_0016"}, {"id": "camp_0009", "archived": True}]
TASKS = {"camp_0015": "task-15", "camp_0016": "task-16", "camp_0009": "task-9"}


class RescueCarriesTheJobsTest(unittest.TestCase):
    def go(self, payloads, cards, dry=False, model=None, assign_error=None):
        tmp = tempfile.mkdtemp(prefix="fa2p2_")
        db = os.path.join(tmp, "q.sqlite")
        make_db(db, payloads)
        self.rw = FakeRW(cards, assign_error)
        S = types.ModuleType("state")
        S.get_campaigns = lambda: copy.deepcopy(CAMPS)
        PA = types.ModuleType("production_autorelease")
        PA.task_for_test = lambda tid, cache=None: TASKS.get(tid)
        PA.own_tasks_for_test = lambda tid, cache=None: [TASKS[tid]] if TASKS.get(tid) else []   # stagea-task-1202
        RVR = types.ModuleType("rv_rename")
        RVR.sweep = lambda **k: {}
        self.model_calls = []
        p = [mock.patch.object(HR, "DB", f"file:{db}?mode=ro"), mock.patch.object(HR, "STATE", Path(tmp) / "st.json"),
             mock.patch.dict(sys.modules, {"reel_workspace": self.rw, "state": S, "production_autorelease": PA, "rv_rename": RVR}),
             mock.patch.object(HR, "captions", lambda *a, **k: {}),
             mock.patch.object(ER, "factory_problem", lambda *a, **k: None),
             mock.patch.object(ER, "model_problem", lambda ec, **k: self.model_calls.append((ec, k)) or model)]
        for x in p:
            x.start()
        try:
            return HR.run(dry=dry, now=NOW, log=lambda *a: None)
        finally:
            for x in reversed(p):
                x.stop()

    def assigned_tests(self, ec):
        return [a["test_id"] for a in self.rw.get_card(ec)["workspace"].get("test_assignments") or []]

    def test_card_without_test_gets_the_test_its_job_names(self):
        res = self.go({"job-a": ("EC-A", {"marketing_test": "camp_0016", "task_id": "task-16"})}, [card("EC-A")])
        self.assertEqual(self.rw.attaches, [("EC-A", "EC-A-RV1")])
        self.assertEqual(self.assigned_tests("EC-A"), ["camp_0016"])
        self.assertEqual(res["attached"][0].get("test"), "camp_0016")
        self.assertEqual(self.model_calls, [("EC-A", {"job_id": "job-a", "test_id": "camp_0016"})])   # the existing model check

    def test_task_only_job_maps_through_the_live_tests_task(self):
        self.go({"job-a": ("EC-A", {"task_id": "task-15"})}, [card("EC-A")])
        self.assertEqual(self.assigned_tests("EC-A"), ["camp_0015"])

    def test_existing_test_is_never_overwritten(self):
        res = self.go({"job-a": ("EC-A", {"marketing_test": "camp_0016"})}, [card("EC-A", [{"test_id": "camp_0015"}])])
        self.assertEqual(self.rw.attaches, [("EC-A", "EC-A-RV1")])
        self.assertEqual(self.rw.assigns, [])
        self.assertEqual(self.assigned_tests("EC-A"), ["camp_0015"])
        self.assertNotIn("test", res["attached"][0])

    def test_two_tests_named_is_not_guessed(self):
        res = self.go({"job-a": ("EC-A", {"marketing_test": "camp_0015", "task_id": "task-16"})}, [card("EC-A")])
        self.assertEqual(self.rw.assigns, [])
        self.assertIn("2 Tests", res["attached"][0]["test_left"])

    def test_no_test_named_leaves_it(self):
        res = self.go({"job-a": ("EC-A", {"task_id": "task-unknown"})}, [card("EC-A")])
        self.assertEqual(self.rw.assigns, [])
        self.assertIn("names no Test", res["attached"][0]["test_left"])

    def test_archived_test_task_does_not_count(self):
        res = self.go({"job-a": ("EC-A", {"task_id": "task-9"})}, [card("EC-A")])
        self.assertEqual(self.rw.assigns, [])
        self.assertIn("names no Test", res["attached"][0]["test_left"])

    def test_model_disagreement_never_assigns_across_models(self):
        res = self.go({"job-a": ("EC-A", {"marketing_test": "camp_0016"})}, [card("EC-A")],
                      model="this Reel was rendered for Vivian (job job-a) but its Test camp_0016 is Scarlett's")
        self.assertEqual(self.rw.assigns, [])
        self.assertEqual(self.rw.attaches, [("EC-A", "EC-A-RV1")])     # the attach itself is as before
        self.assertIn("rendered for Vivian", res["attached"][0]["test_left"])

    def test_assign_refusal_never_undoes_the_attach(self):
        res = self.go({"job-a": ("EC-A", {"marketing_test": "camp_0016"})}, [card("EC-A")],
                      assign_error="EC account conflicts with the selected Test")
        self.assertEqual(self.rw.attaches, [("EC-A", "EC-A-RV1")])
        self.assertIn("account conflicts", res["attached"][0]["test_left"])

    def test_dry_run_says_what_it_would_do_and_writes_nothing(self):
        res = self.go({"job-a": ("EC-A", {"marketing_test": "camp_0016"})}, [card("EC-A")], dry=True)
        self.assertEqual((self.rw.assigns, self.rw.attaches), ([], []))
        self.assertEqual(res["attached"][0]["would_test"], "camp_0016")


try:
    from dashboard import app  # noqa: E402
except Exception:  # noqa: BLE001  not root: the route part is skipped
    app = None


@unittest.skipIf(app is None, "dashboard/app.py needs root (.env)")
class RouteCarriesTheJobsTest(unittest.TestCase):
    """The bridge's own attach (POST /api/factory/attach without test_id) on a card with no Test: the job of this hand-off names
    the Test, so the card gets it after the attach (it never blocks the attach)."""
    def setUp(self):
        import reel_workspace as RW
        import rv_resolve as RVR
        self.calls, self.carry = [], []
        self.cards = [card("EC-A")]
        self.p = [mock.patch.object(app, "_DASH_PASS", ""),
                  mock.patch.object(RW, "_read", lambda: {"cards": copy.deepcopy(self.cards)}),
                  mock.patch.object(RW, "assign_test", lambda *a, **k: self.calls.append(("assign", a, k)) or self.cards[0]),
                  mock.patch.object(RW, "attach_output", lambda *a, **k: self.calls.append(("attach", a, k)) or self.cards[0]),
                  mock.patch.object(ER, "factory_problem", lambda *a, **k: None),
                  mock.patch.object(RVR, "load_log", lambda path: []),
                  mock.patch.object(HR, "job_for_output", lambda ec, out, db=None: "job-a"),
                  mock.patch.object(HR, "carry_test", lambda ec, job, **k: self.carry.append((ec, job)) or {"test": "camp_0016"})]
        for x in self.p:
            x.start()
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        for x in reversed(self.p):
            x.stop()

    def post(self, test=""):
        body = {"ec_id": "EC-A", "rv_id": "RV1", "output": VID, "test_id": test}
        req = urllib.request.Request(f"http://127.0.0.1:{self.srv.server_address[1]}/api/factory/attach",
                                     data=json.dumps(body).encode(), method="POST", headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read())

    def test_no_test_id_and_no_test_on_the_card_carries_the_jobs_test(self):
        code, d = self.post()
        self.assertEqual(code, 200, d)
        self.assertEqual([c[0] for c in self.calls], ["attach"])
        self.assertEqual(self.carry, [("EC-A", "job-a")])
        self.assertEqual(d.get("test"), "camp_0016")

    def test_a_given_test_id_is_used_as_before_and_nothing_is_carried(self):
        code, d = self.post("camp_0015")
        self.assertEqual(code, 200, d)
        self.assertEqual([c[0] for c in self.calls], ["assign", "attach"])
        self.assertEqual(self.carry, [])


if __name__ == "__main__":
    unittest.main(verbosity=1)
