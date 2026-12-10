"""Task 0.2 (autopilot wiring, Nov 28): decision routes check who is asking.

The routes: POST /api/autoloop, POST /api/qualification-read/decision, POST /api/campaign (decision actions). Who is asking =
Handler._ops_person(), the same signed-in person check _inbox_answer uses (HoleAI's X-Holeai-Mkt-User for a browser session;
a Marketing API token or the dashboard password alone resolves to no person).
  - sign, rules, mode / caps, costs, Slack, answering a numbered question: Vincent only;
  - run now, lessons reviewed: Vincent or Elle;
  - qualification decision; test create / new version / fail / unfail: Vincent, or Elle on a qualifying test (war_decide parity);
  - start Production, activate, anything marked owner_approved: Vincent only;
  - plain data edits (update without owner_approved, metrics, scope, variants) are unchanged;
  - the real person is recorded (the pinned writers keep by="owner", so the person goes into by= text / basis / reason).
Bots never call these routes: the connector runs the same core functions in-process. The last test shows how a token caller
looks to the check (no person).
Run: .venv/bin/python -m unittest tests.test_decision_routes_who_1128
"""
import json
import sys
import threading
import types
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
from dashboard import app  # noqa: E402
import autoloop as AL  # noqa: E402
import reel_schedule as RS  # noqa: E402
import funnels as F  # noqa: E402
import state as ST  # noqa: E402
import board_data as BD  # noqa: E402
import money as MO  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.stage = "account_qualification"

        def rec(name, ret=None):
            def f(*a, **k):
                self.calls.append((name, a, k))
                return ret if ret is not None else {"ok": name}
            return f
        camp = lambda cid=None, *a, **k: {"id": cid or "camp_1", "ofm_stage": self.stage}  # noqa: E731
        self.p = [mock.patch.object(app, "_DASH_PASS", ""),
                  mock.patch.object(app.Handler, "_ops_person", lambda h: h.headers.get("X-Test-Person") or None),
                  mock.patch.object(AL, "sign", rec("sign")), mock.patch.object(AL, "save_rules", rec("save_rules")),
                  mock.patch.object(AL, "unsign", rec("unsign")), mock.patch.object(AL, "answer", rec("answer")),
                  mock.patch.object(AL, "set_mode", rec("set_mode")), mock.patch.object(AL, "set_slack", rec("set_slack")),
                  mock.patch.object(AL, "lessons_reviewed", rec("lessons_reviewed")),
                  mock.patch.object(AL, "run", rec("run", {"mode": "preview", "did": [], "would": []})),
                  mock.patch.object(AL, "_slack_send", lambda text: None),
                  mock.patch.object(MO, "save_costs", rec("save_costs")),
                  mock.patch.object(RS, "set_decision", rec("set_decision")),
                  mock.patch.object(F, "fail_campaign", rec("fail_campaign", {"id": "camp_1"})),
                  mock.patch.object(F, "create_campaign", rec("create_campaign", {"id": "camp_9"})),
                  mock.patch.object(F, "create_campaign_version", rec("create_campaign_version", {"id": "camp_2"})),
                  mock.patch.object(F, "start_production_from_a", rec("start_production", {"id": "camp_3"})),
                  mock.patch.object(F, "update_campaign", rec("update_campaign", {"id": "camp_1"})),
                  mock.patch.object(ST, "get_campaign", camp),
                  mock.patch.object(ST, "get_business_state", lambda: {"test_id": "camp_1"}),
                  mock.patch.object(BD, "campaign", lambda cid: {"id": cid})]
        for x in self.p:
            x.start()
        import business_state as BS
        self.p2 = [mock.patch.object(BS, "bind_campaign", rec("bind_campaign"))]
        for x in self.p2:
            x.start()
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        for x in reversed(self.p + self.p2):
            x.stop()

    def post(self, path, body, person):
        req = urllib.request.Request(f"http://127.0.0.1:{self.srv.server_address[1]}{path}", data=json.dumps(body).encode(),
                                     method="POST", headers={"X-Test-Person": person or "", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"null")

    def called(self, name):
        return [c for c in self.calls if c[0] == name]


class Autoloop(Base):
    VINCENT_ONLY = [{"action": "sign", "words": "I sign", "rules": {}}, {"action": "save_rules", "rules": {}}, {"action": "unsign"},
                    {"action": "answer", "n": 3, "text": "hold"}, {"action": "mode", "on": True, "daily_spend_usd": 50},
                    {"action": "costs", "items": []}, {"action": "slack", "webhook": ""}, {"action": "slack_test"}]

    def test_vincent_only_actions(self):
        for body in self.VINCENT_ONLY:
            for person in ("Elle", None):
                code, d = self.post("/api/autoloop", body, person)
                self.assertEqual(403, code, (body["action"], person, d))
            self.calls.clear()
            code, d = self.post("/api/autoloop", body, "Vincent")
            self.assertEqual(200, code, (body["action"], d))

    def test_nothing_runs_when_refused(self):
        self.post("/api/autoloop", {"action": "mode", "on": True}, "Elle")
        self.post("/api/autoloop", {"action": "sign", "words": "I sign"}, None)
        self.assertEqual([], self.calls)

    def test_the_person_is_recorded(self):
        self.post("/api/autoloop", {"action": "mode", "on": False}, "Vincent")
        by = self.called("set_mode")[0][2]["by"]
        self.assertTrue(by.startswith("owner (dashboard"), by)   # autoloop reads answered_by.startswith("owner")
        self.assertIn("Vincent", by)
        self.post("/api/autoloop", {"action": "answer", "n": 3, "text": "hold"}, "Vincent")
        self.assertIn("Vincent", self.called("answer")[0][2]["by"])

    def test_run_and_lessons_for_vincent_or_elle(self):
        for body in ({"action": "run"}, {"action": "lessons_reviewed"}):
            self.assertEqual(200, self.post("/api/autoloop", body, "Elle")[0], body)
            self.assertEqual(200, self.post("/api/autoloop", body, "Vincent")[0], body)
            self.assertEqual(403, self.post("/api/autoloop", body, None)[0], body)


class QualDecision(Base):
    def test_vincent_and_elle_on_qualifying(self):
        for person in ("Vincent", "Elle"):
            self.calls.clear()
            code, d = self.post("/api/qualification-read/decision", {"test_id": "camp_1", "value": "QUALIFY", "basis": "ok"}, person)
            self.assertEqual(200, code, d)
            a = self.called("set_decision")[0][1]
            self.assertEqual(("camp_1", "QUALIFY"), a[:2])
            self.assertTrue(a[2].startswith(person + ":"), a[2])

    def test_elle_not_outside_qualifying_nobody_never(self):
        self.stage = "stage_a"
        self.assertEqual(403, self.post("/api/qualification-read/decision", {"test_id": "camp_1", "value": "REPLACE"}, "Elle")[0])
        self.stage = "account_qualification"
        self.assertEqual(403, self.post("/api/qualification-read/decision", {"test_id": "camp_1", "value": "REPLACE"}, None)[0])
        self.assertEqual([], self.called("set_decision"))


class Campaign(Base):
    def test_fail_unfail(self):
        for act in ("fail", "unfail"):
            self.assertEqual(403, self.post("/api/campaign", {"action": act, "id": "camp_1", "reason": "x"}, None)[0])
            self.assertEqual(200, self.post("/api/campaign", {"action": act, "id": "camp_1", "reason": "x"}, "Elle")[0])
            self.stage = "stage_a"
            self.assertEqual(403, self.post("/api/campaign", {"action": act, "id": "camp_1", "reason": "x"}, "Elle")[0])
            self.assertEqual(200, self.post("/api/campaign", {"action": act, "id": "camp_1", "reason": "x"}, "Vincent")[0])
            self.stage = "account_qualification"
        reasons = [c[1][1] for c in self.called("fail_campaign") if c[1][2]]
        self.assertTrue(all(r.startswith(("Elle:", "Vincent:")) for r in reasons), reasons)

    def test_create_and_new_version(self):
        q = {"action": "create", "name": "t", "ofm_stage": "account_qualification"}
        s = {"action": "create", "name": "t", "ofm_stage": "stage_a"}
        self.assertEqual(403, self.post("/api/campaign", q, None)[0])
        self.assertEqual(200, self.post("/api/campaign", q, "Elle")[0])
        self.assertEqual(403, self.post("/api/campaign", s, "Elle")[0])
        self.assertEqual(200, self.post("/api/campaign", s, "Vincent")[0])
        nv = {"action": "new_version", "id": "camp_1", "patch": {}}
        self.assertEqual(403, self.post("/api/campaign", nv, None)[0])
        self.assertEqual(200, self.post("/api/campaign", nv, "Elle")[0])
        self.assertEqual(403, self.post("/api/campaign", {**nv, "owner_approved": True}, "Elle")[0])
        self.assertEqual(200, self.post("/api/campaign", {**nv, "owner_approved": True}, "Vincent")[0])

    def test_start_production_and_activate_vincent_only(self):
        for body in ({"action": "start_production", "id": "camp_1"}, {"action": "activate", "id": "camp_1"}):
            self.assertEqual(403, self.post("/api/campaign", body, "Elle")[0], body)
            self.assertEqual(403, self.post("/api/campaign", body, None)[0], body)
            self.assertEqual(200, self.post("/api/campaign", body, "Vincent")[0], body)

    def test_owner_approved_update_vincent_only_plain_edit_unchanged(self):
        up = {"action": "update", "id": "camp_1", "patch": {"stage": "x"}}
        self.assertEqual(200, self.post("/api/campaign", up, None)[0], "plain data edit: unchanged")
        self.assertEqual(403, self.post("/api/campaign", {**up, "owner_approved": True}, "Elle")[0])
        self.assertEqual(200, self.post("/api/campaign", {**up, "owner_approved": True}, "Vincent")[0])


class TokenCallerIsNobody(unittest.TestCase):
    """How a token caller (Marketing API token through HoleAI, or the dashboard password alone) looks to the check: no person."""

    def test_bearer_without_session_is_no_person(self):
        h = types.SimpleNamespace(headers={"Authorization": "Bearer hfm_test", "Cookie": ""}, _decisions_person=None)
        self.assertIsNone(app.Handler._ops_person(h))
        h = types.SimpleNamespace(headers={"Authorization": "Basic dTpw"}, _decisions_person=None)
        self.assertIsNone(app.Handler._ops_person(h))


if __name__ == "__main__":
    unittest.main()
