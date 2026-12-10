"""lights3-1202 URGENT (A60: Elle sees no money; release round 3 finding 1): no money leaves hole.fm on a Company-wide Self record.
Every hole.fm write into Self goes through core/self_link.rpc; a record with companyScope "company" is synced to every Company member
(Self org events) and Self's server does not filter money. Now:
  M1 carries_money(): money key results (NET, subscribers, first buyers, whales), money fields, dollar amounts and money words
  M2 owner_only(): a Company-wide record that carries money is sent owner-only (companyScope personal); others are untouched
  M3 through rpc() (Self's HTTP stubbed: nothing is sent, Self's database is never opened): an OKR key result on NET built by
     core/okr_self_sync leaves as personal; a views key result stays company
  M4 EVERY goal metric hole.fm syncs: no record that leaves with companyScope "company" carries money
Run: .venv/bin/python -m unittest tests.test_l3_selfmoney_1202"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import self_link as SL  # noqa: E402
import okr_self_sync as OS  # noqa: E402  (before goals: a module may put another core folder first on sys.path)

SENT = []
SL._session = lambda person, fresh=False, member_ok=False: {"token": "t", "csrf": "c"}
SL.identity_headers = lambda person, member_ok=False: {}
SL._http = lambda method, path, headers, body=None, timeout=20: (SENT.append((path, json.loads(body))) or
                                                                 (200, {}, json.dumps({"ok": True, "result": None}).encode()))
SL.connect = lambda *a, **k: (_ for _ in ()).throw(AssertionError("Self's database must never be opened"))


class G:   # core/goals' metric table, read from the real module when it imports, else the same money group
    try:
        import goals as _g
        METRICS = _g.METRICS
    except Exception:  # noqa: BLE001
        METRICS = {"net": ("NET", "money"), "views": ("Views", "growth")}


class Money(unittest.TestCase):
    def test_m1_detect(self):
        y = [{"holefmOkr": {"metric": "net"}, "title": "NET: $7,000"}, {"title": "$200K NET · Nov 2026 – Apr 2027 (signed)"},
             {"title": "x", "budget_usd": 50}, {"title": "Raise PPV prices"}, {"title": "Hit 3 whales"},
             {"completionCriteria": "Every key result hit: NET: $7,000; Views: 100,000"}, {"holefmOkr": {"metric": "subs"}, "title": "New subscribers: 40"}]
        n = [{"title": "Views: 100,000"}, {"title": "Reach 5 accounts", "budget_usd": 0}, {"title": "Network check"}, {}, None]
        for r in y:
            self.assertTrue(SL.carries_money(r), r)
        for r in n:
            self.assertFalse(SL.carries_money(r), r)

    def test_m2_owner_only(self):
        rec = {"id": "g1", "title": "NET: $7,000", "companyScope": "company"}
        args, did = SL.owner_only("workspace:save-record", ("db_input_goals", rec))
        self.assertTrue(did)
        self.assertEqual(args[1]["companyScope"], "personal")
        self.assertEqual(rec["companyScope"], "company")                  # the caller's dict is not changed
        for ch, a in (("workspace:save-record", ("db_goals", {"title": "NET: $7,000", "companyScope": "personal"})),
                      ("workspace:save-record", ("db_goals", {"title": "Views: 100,000", "companyScope": "company"})),
                      ("metric:log", ({"title": "NET $5"},))):
            self.assertEqual(SL.owner_only(ch, a), (a, False))
        args, did = SL.owner_only("planning:save-task", ({"title": "Pay $300 rent", "companyScope": "company"},))
        self.assertTrue(did and args[0]["companyScope"] == "personal")

    def test_m3_through_rpc(self):
        SENT.clear()
        o = {"id": "o1", "title": "December money", "krs": []}
        net = OS._input_rec(G, "2026-12", o, {"id": "k1", "metric": "net", "target": 7000}, None, "i1", "g1")
        views = OS._input_rec(G, "2026-12", o, {"id": "k2", "metric": "views", "target": 100000}, None, "i2", "g1")
        SL.rpc("Vincent", "workspace:save-record", "db_input_goals", net)
        SL.rpc("Vincent", "workspace:save-record", "db_input_goals", views)
        sent = [b["args"][1] for _p, b in SENT]
        self.assertEqual(sent[0]["companyScope"], "personal")
        self.assertEqual(sent[1]["companyScope"], "company")

    def test_m4_no_company_record_carries_money(self):
        SENT.clear()
        for mid in G.METRICS:
            o = {"id": f"o-{mid}", "title": f"Objective on {mid}", "krs": [{"id": f"k-{mid}", "metric": mid, "target": 1234}]}
            SL.rpc("Vincent", "workspace:save-record", "db_goals", OS._goal_rec(G, "2026-12", o, None, f"g-{mid}"))
            SL.rpc("Vincent", "workspace:save-record", "db_input_goals",
                   OS._input_rec(G, "2026-12", o, o["krs"][0], None, f"i-{mid}", f"g-{mid}"))
        leaks = [b["args"][1] for _p, b in SENT if b["args"][1].get("companyScope") == "company" and SL.carries_money(b["args"][1])]
        self.assertEqual(leaks, [])
        money = [m for m in G.METRICS if m in SL.MONEY_METRICS]
        self.assertTrue(money)
        for m in money:   # each money key result left owner-only
            rec = next(b["args"][1] for _p, b in SENT if b["args"][1].get("id") == f"i-{m}")
            self.assertEqual(rec["companyScope"], "personal", m)


class Heal(unittest.TestCase):
    """M5: goals synced before the guard (Company-wide, with money) are re-saved once by the OKR sync and leave owner-only; a
    goal Vincent made himself in Self (no hole.fm mark), an archived one, or one with no money is left alone. Stub context only."""

    def test_m5_heal(self):
        import tempfile
        OS.STATE = Path(tempfile.mkdtemp(prefix="l3okr-"))
        OS.LINKS, OS.LOCK = OS.STATE / "okr_self_links.json", OS.STATE / ".okr_self_sync.lock"
        SENT.clear()
        goals = {"g1": {"id": "g1", "title": "$200K NET · Nov 2026 – Apr 2027 (signed)", "companyScope": "company", "holefmSource": "R-GOAL"},
                 "g2": {"id": "g2", "title": "$5K NET side bet", "companyScope": "company"},                       # his own Self goal
                 "g3": {"id": "g3", "title": "$24K NET in Q1", "companyScope": "company", "holefmSource": "R-GOAL", "archived": True},
                 "g4": {"id": "g4", "title": "Views: 100,000", "companyScope": "company", "holefmArea": "business"}}
        inputs = {"i1": {"id": "i1", "title": "NET: $7,000", "companyScope": "company",
                         "holefmOkr": {"month": "2026-12", "metric": "net", "target": 7000}}}

        class Ctx:
            G = G

            def okrs(self):
                return {}

            def self_recs(self):
                return goals, inputs, {"g3"}

            def save(self, dbid, rec):
                SL.rpc("Vincent", "workspace:save-record", dbid, rec)

            def today(self):
                from datetime import date
                return date(2026, 12, 2)

        r = OS.sync(Ctx())
        sent = {b["args"][1]["id"]: b["args"][1] for _p, b in SENT}
        self.assertEqual(set(sent), {"g1", "i1"}, r)
        self.assertTrue(all(x["companyScope"] == "personal" for x in sent.values()))
        SENT.clear()
        self.assertEqual(OS.sync(Ctx(), dry=True)["changes"][:0], [])   # dry: nothing sent
        self.assertEqual(SENT, [])


if __name__ == "__main__":
    unittest.main()
