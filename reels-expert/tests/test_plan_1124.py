"""plan-1124 (Vincent Nov 24 "Yes, build it", mockup plan_v1): plan an account's next first test from the Board's Next box.
 L1 pool: live new clusters with have = usable - in_use of 14; ready first; held / archived / Production clusters left out
 L2 pool: a cluster tested before is never ready ("tested before"), even with 14 sources
 L3 refuse: a Production account, a cluster short of sources, a tested cluster, an unknown cluster -> a plain reason
 L4 refuse: Elle plans warm-up accounts only; Vincent plans any test account; nobody else plans
 L5 plan: a good pick goes through the one write (the Tests board pick) and nothing is written on a refusal
 L6 overlay: a person's unused pick shows on the lane's Next box at once (the Board's feed is rebuilt only every 20 min)
 L7 undo: puts the previous pick back (or removes the pick when there was none); only the person who planned it, or Vincent
 L8 Elle's rows: one per warm-up account with its planned first test (or none yet); other accounts left out
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import test_plan as TP  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


SRC = {"source_clusters": {"discovered": {
    "NC1": {"live": True, "name": "mirror_outfit_check"},
    "NC9": {"live": True, "name": "bed_goodnight_pov"},
    "NC4": {"live": True, "name": "old_one"},
    "NC5": {"live": True, "name": "held_one"},
    "NC6": {"live": False, "name": "dead"},
    "NC7": {"live": True, "name": "in_production"},
    "NC8": {"live": True, "name": "archived_one"}},
    "archived": {"NC8": {}}},
    "source_supply": {"NC1": {"usable": 16, "in_use": 2, "threshold": 14}, "NC9": {"usable": 1, "in_use": 0},
                      "NC4": {"usable": 20, "in_use": 0}, "NC7": {"usable": 30, "production": True}},
    "stage_a_hold": {"old": ["NC5"]}}
NAMES = {"NC1": "Mirror outfit check", "NC9": "Bed goodnight POV"}

p = TP.pool(SRC, {"NC4"}, NAMES)
ids = [o["cluster"] for o in p]
check("L1 only live, not held / archived / Production", sorted(ids) == ["NC1", "NC4", "NC9"], ids)
check("L1 ready first", ids[0] == "NC1" and p[0]["ready"] and p[0]["have"] == 14 and p[0]["need"] == 14 and p[0]["name"] == "Mirror outfit check", p[0])
nc9 = next(o for o in p if o["cluster"] == "NC9")
check("L1 short says what it needs", not nc9["ready"] and nc9["have"] == 1 and nc9["why"] == "needs 13 more sources", nc9)
nc4 = next(o for o in p if o["cluster"] == "NC4")
check("L2 tested before is never ready", not nc4["ready"] and nc4["why"] == "tested before", nc4)
check("L1 a cluster with no plain name gets words, never a code", nc4["name"] == "Old one", nc4)

opt = {o["cluster"]: o for o in p}
check("L3 production account refused", "test accounts" in (TP.refuse("production", "Vincent", opt["NC1"]) or ""), TP.refuse("production", "Vincent", opt["NC1"]))
check("L3 short cluster refused", (TP.refuse("stage_a", "Vincent", nc9) or "").startswith("Bed goodnight POV has 1 of 14 sources"), TP.refuse("stage_a", "Vincent", nc9))
check("L3 tested cluster refused", "tested before" in (TP.refuse("stage_a", "Vincent", nc4) or ""), TP.refuse("stage_a", "Vincent", nc4))
check("L3 unknown cluster refused", "from the list" in (TP.refuse("stage_a", "Vincent", None) or ""))
check("L3 a good pick passes", TP.refuse("stage_a", "Vincent", opt["NC1"]) is None and TP.refuse("qualified", "Vincent", opt["NC1"]) is None)
check("L4 Elle on a first-test account refused", "warm-up" in (TP.refuse("stage_a", "Elle", opt["NC1"]) or ""))
check("L4 Elle on a warm-up account passes", TP.refuse("qualifying", "Elle", opt["NC1"]) is None)
check("L4 a bot is refused", "Vincent or Elle" in (TP.refuse("stage_a", "Rosie", opt["NC1"]) or ""))
check("L4 plannable", TP.plannable("stage_a", "Vincent") and not TP.plannable("stage_a", "Elle") and TP.plannable("qualifying", "Elle")
      and not TP.plannable("production", "Vincent"))

writes = []
acct = {"handle": "@a", "profile_id": "p1", "model": "M1", "state": "stage_a"}
r = TP.plan("Vincent", acct, "nc1", p, lambda *a: writes.append(a) or {"ok": True, "switched_test": None})
check("L5 good pick written once through the pick", writes == [("M1", "p1", "NC1", "Vincent")] and r["ok"] and r["planned"]["name"] == "Mirror outfit check", (writes, r))
writes.clear()
r = TP.plan("Vincent", acct, "NC9", p, lambda *a: writes.append(a))
check("L5 refusal writes nothing", writes == [] and not r["ok"] and "1 of 14" in r["error"], (writes, r))

feed = [{"model": "M1", "lanes": [{"handle": "@a", "state": "stage_a", "next": {"cluster": "NC4", "by": "system ranking"}},
                                  {"handle": "@b", "state": "production", "next": None},
                                  {"handle": "@c", "state": "qualifying", "next": None}]}]
ch = {"pick:p1": {"cluster_id": "NC1", "by": "Vincent", "at": "2026-11-24T10:00:00Z"}, "pick:p2": {"cluster_id": "NC9", "by": "Vincent"},
      "pick:p3": {"cluster_id": "NC9", "by": "Elle", "used_at": "x"}}
out = TP.overlay(feed, ch, {"@a": "p1", "@b": "p2", "@c": "p3"}, NAMES)
ln = out[0]["lanes"]
check("L6 person pick shows on the Next box", ln[0]["next"]["cluster"] == "NC1" and ln[0]["next"]["by"] == "Vincent" and ln[0]["next"]["label"] == "Mirror outfit check", ln[0])
check("L6 production lane untouched", ln[1]["next"] is None, ln[1])
check("L6 a used pick is not shown again", ln[2]["next"] is None, ln[2])
check("L6 input not changed", feed[0]["lanes"][0]["next"]["cluster"] == "NC4")

ch = {"pick:p1": {"cluster_id": "NC1", "by": "Vincent", "at": "t2", "previous": {"cluster_id": "NC4", "by": "Elle", "at": "t1"}}}
new, back = TP.undo_choice(ch, "p1", "Vincent")
check("L7 undo restores the previous pick", new["pick:p1"]["cluster_id"] == "NC4" and new["pick:p1"]["by"] == "Elle" and back == "NC4", new)
new, back = TP.undo_choice({"pick:p1": {"cluster_id": "NC1", "by": "Elle"}}, "p1", "Elle")
check("L7 undo with no previous removes the pick", "pick:p1" not in new and back is None, new)
try:
    TP.undo_choice({"pick:p1": {"cluster_id": "NC1", "by": "Vincent"}}, "p1", "Elle")
    check("L7 Elle cannot undo Vincent's plan", False)
except PermissionError:
    check("L7 Elle cannot undo Vincent's plan", True)
try:
    TP.undo_choice({}, "p1", "Vincent")
    check("L7 nothing to undo", False)
except ValueError:
    check("L7 nothing to undo", True)

rows = TP.warmup_rows(out)
check("L8 warm-up rows only", rows == [{"handle": "@c", "next": None}], rows)
rows = TP.warmup_rows([{"lanes": [{"handle": "@c", "state": "qualifying", "next": {"cluster": "NC1", "label": "Mirror outfit check"}}]}])
check("L8 planned name shown", rows == [{"handle": "@c", "next": "Mirror outfit check"}], rows)

import threading  # noqa: E402
import types  # noqa: E402
forgot = []
_tb = types.SimpleNamespace(_LOCK=threading.Lock(), _MEMO={}, pick=lambda m, pid, c, who: {"ok": True, "switched_test": None})
_cc = types.SimpleNamespace(_read=lambda: {"pick:p1": {"cluster_id": "NC1", "by": "Vincent"}}, _write=lambda ch: None, choose=lambda *a, **k: None)
_tv = types.SimpleNamespace(forget=lambda: forgot.append(1))
_saved = {k: sys.modules.get(k) for k in ("tests_board", "cluster_choice", "today_view")}
sys.modules.update(tests_board=_tb, cluster_choice=_cc, today_view=_tv)
TP.account_live, TP.options_live = (lambda h: dict(acct)), (lambda *a, **k: p)   # upbank-1125: options_live(model)
r, code = TP.api_post({"handle": "@a", "cluster": "NC1"}, "Vincent")
check("L9 a saved plan clears the Board's cache (the box shows it at once)", code == 200 and r["ok"] and forgot == [1], (r, forgot))
forgot.clear()
r, code = TP.api_post({"handle": "@a", "undo": True}, "Vincent")
check("L9 an undo clears it too", code == 200 and forgot == [1], (r, forgot))
forgot.clear()
r, code = TP.api_post({"handle": "@a", "cluster": "NC9"}, "Vincent")
check("L9 a refusal leaves the cache alone", code == 400 and forgot == [], (r, forgot))
for k, v in _saved.items():
    if v is not None:
        sys.modules[k] = v
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
