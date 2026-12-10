"""Coder 2026-11-12 (COS): past dayplan-rolled notices close; acctcheck closes only when every account of its Test has a newer Account Status; else stays."""
import sys; sys.path.insert(0, "/home/admin/reels-expert/core")
import notice_cards as NC
NC._load = lambda: {"cards": {}}
def T(i, key, d, test=None): return {"id": i, "source_key": "manual:v231-" + key, "scheduled_date": d, "status": "planned", "owner": "chief",
                                      "history": [{"action": "create"}], "links": {"test_id": test} if test else {}}
tasks = [T("d1", "dayplan-rolled-Elle-ops-2026-11-09", "2026-11-09"), T("d2", "dayplan-rolled-Elle-ops-2026-11-12", "2026-11-12"),
         T("a1", "acctcheck-camp_1-2026-11-10", "2026-11-10", "camp_1"), T("a2", "acctcheck-camp_2-2026-11-10", "2026-11-10", "camp_2"),
         T("a3", "acctcheck-camp_9-2026-11-10", "2026-11-10", "camp_9")]
status = {"camp_1": "2026-11-11T09:00:00", "camp_2": "2026-11-10T20:00:00"}
ok = lambda t, d: (lambda s: bool(s) and s[:10] > d)(status.get(t["links"].get("test_id"), ""))
ids = {c["id"] for c in NC.candidates(tasks, "2026-11-12", acct_ok=ok)}
good = ids == {"d1", "a1"}
print("ALL PASS" if good else "FAIL", sorted(ids)); sys.exit(0 if good else 1)
