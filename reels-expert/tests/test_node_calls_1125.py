"""calls-1125 (Vincent Nov 25 "yeah", mockup birdseye-v12 on-node boxes): every open decision of the Board ALSO on its own step of the
Bird's-eye map; one decision = one record; the Board unchanged.
 NC1 every Board decision (Money / Tests / POS / Rules cards, test calls, open POS to-dos) is placed on exactly ONE node
 NC2 badge counts = the open calls on that node (a mirror, e.g. drying on the creators step, is drawn but never counted again)
 NC3 placement: money + drying -> Main posting; Stage A test calls -> Stage A (main-posting tests -> Main posting); wardrobe -> persona
     card; profile -> Profile persona; a draft model's next step -> her HERE node; Rules & owners -> the Only-you strip; bank notices
     (newest 6, not undone) -> Cluster bank; labels behind + creator-label conflicts -> Labels
 NC4 Elle gets no calls (live() None; the index carries none); Vincent's index carries the block, his word "Stage A" kept
 NC5 answering clears it in both: the answer routes forget the Today memo the calls read (app.py)
 NC6 one source: the bank rows the Board reads and the calls read are the same function (cluster_bank.bank_rows)
Usage: python tests/test_node_calls_1125.py [core_dir]
"""
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
CORE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core")
sys.path.insert(0, CORE)
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={str(got)[:700]}"))
    if not ok:
        fails.append(name)


try:
    import node_calls as NC
except Exception as e:  # noqa: BLE001
    check("NC0 core/node_calls.py exists", False, e)
    print(f"{len(fails)} FAIL")
    sys.exit(1)


def road(here):
    return [{"key": k, "name": k, "state": "todo", "here": k == here} for k in
            ("built", "accounts", "stage_a", "main_posting", "reel_persona", "profile_persona", "desire", "pays", "fit")]


MODELS = [{"id": "M1", "name": "Scarlett", "status": "live", "road": road("reel_persona")},
          {"id": "M2", "name": "Vivian", "status": "draft", "road": road("built")}]
CAP = {"key": "doctor:render_cap", "kind": "stuck", "title": "Render limit", "options": [], "reels": [{"ec": "C2-PROD-1", "label": "a Reel", "options": []}]}
REMAKE = {"key": "remake:held", "kind": "stuck", "title": "2 Reels need a remake", "rtitle": 1, "reels": [{"ec": "C5-PROD-2", "path": {"tab": "production", "rv": "r", "ec": "e"}}]}
TCARD = {"key": "inbox:t1", "kind": "ask", "title": "Test Helping a stranger: pick next", "options": [{"i": 0, "label": "Yes"}]}
TMAIN = {"key": "inbox:t2", "kind": "ask", "title": "Talking to camera main posting is held by you", "options": [{"i": 0, "label": "Mark done"}]}
PCARD = {"key": "inbox:p1", "kind": "ask", "title": "Her wardrobe: keep the jersey?", "options": [{"i": 0, "label": "Keep"}]}
RULE = {"key": "inbox:r1", "kind": "ask", "title": "Rule change: 2 Reels a day", "options": [{"i": 0, "label": "Yes"}, {"i": 1, "label": "No"}]}
LOOP = {"key": "doctor:goal_ceo_sources", "kind": "stuck", "title": "Sources has not moved since the order", "problem": "PB-1", "options": [{"i": 0, "label": "Keep it"}]}
CALL_SA = {"test_id": "T-sa", "model": "Scarlett", "account": "@scarlett.rose.i", "question": "Helping a stranger · Stage A: ran 13 days past its end with 2 of 6 Reels posted. Stop it, or let it finish?",
           "answers": [{"outcome": "fail", "label": "Stop it"}]}
CALL_PR = {"test_id": "T-pr", "model": "Scarlett", "account": "@scarlett.isz.rose", "question": "Direct address · main posting: ready to judge (9 of 9 Reels). Pass it, change it, or stop?",
           "answers": [{"outcome": "pass", "label": "Pass it"}]}
STEPS = [
    {"key": "money", "dcards": [CAP, REMAKE]},
    {"key": "tests", "dcards": [TCARD, TMAIN], "battle": {"calls": [CALL_SA, CALL_PR], "models": [{"name": "Scarlett", "rows": [
        {"handle": "@scarlett.rose.i", "state": "stage_a", "test": {"id": "T-sa"}}, {"handle": "@scarlett.isz.rose", "state": "production", "test": {"id": "T-pr"}}]}]}},
    {"key": "production", "prod": {"rows": [{"cluster": "C2", "weeks": 1.2, "low": True, "off": True, "model": "Scarlett"},
                                            {"cluster": "C5", "weeks": 4.6, "low": False, "off": False, "model": "Scarlett"}]}},
    {"key": "pos", "dcards": [PCARD], "items": [{"label": "Scarlett · Pick her wardrobe + hairstyle", "done": False, "open": "persona"},
                                                {"label": "Scarlett · Write her profile (0 of 7) · Elle puts it up", "done": False, "open": "persona"},
                                                {"label": "Scarlett · Something done", "done": True},
                                                {"label": "Vivian · Open the studio: Face & body", "done": False, "open": "positioning"}]},
    {"key": "rules", "dcards": [RULE, LOOP]},
]
NOTICES = [{"id": f"a{i}", "title": f"move {i}", "undone": i == 1, "can_undo": True} for i in range(8)]
HEALTH = [{"key": "labels", "state": "yellow", "value": 68, "why": "68 Reels wait for labels; failing: video download blocked by Instagram 9"},
          {"key": "scrape", "state": "yellow", "value": 87, "why": "46 of 53"}]
GOLD = [{"handle": "@a", "gold": "everyday", "read": "glamour", "state": "open"}, {"handle": "@b", "gold": "x", "read": "y", "state": "open"},
        {"handle": "@c", "gold": "x", "read": "y", "state": "settled"}]
BANK = [{"cluster": "C2", "name": "Neighbor run-in", "main": True, "flow_low": True, "weeks": [5, 3, 2]},
        {"cluster": "C9", "name": "Quiet one", "main": True, "flow_low": True, "weeks": [1, 1]},
        {"cluster": "NC4", "name": "Watch only", "main": False, "flow_low": True, "weeks": [0]}]

out = NC.place(STEPS, MODELS, NOTICES, HEALTH, GOLD, BANK, {"C2": "Neighbor run-in", "C5": "Direct everyday address"})
items = out["items"]
where = {i["id"]: i["where"] for i in items}
ids = [i["id"] for i in items]

# NC1 every Board decision exactly once
board = [f"card:{c['key']}" for s in STEPS for c in s.get("dcards") or []] + [f"test:{c['test_id']}" for c in (CALL_SA, CALL_PR)] + \
        [f"pos:{i['label']}" for i in STEPS[3]["items"] if not i["done"]]
check("NC1 every Board decision is on the map", all(b in where for b in board), [b for b in board if b not in where])
check("NC1 each record placed once (no duplicate ids)", len(ids) == len(set(ids)), ids)
check("NC1 a done to-do is not a call", "pos:Scarlett · Something done" not in where, where)

# NC2 counts
from collections import Counter  # noqa: E402
cnt = Counter(i["where"] for i in items)
check("NC2 badge count per node = calls placed there", out["count"] == dict(cnt) and out["total"] == len(items), (out["count"], dict(cnt)))
dry = [i for i in items if i["kind"] == "creators"]
check("NC2 drying: one call per main-posting cluster, mirrored on the creators step, counted once",
      sorted(i["id"] for i in dry) == ["dry:C2", "dry:C9"] and all(i["where"] == "M1:main_posting" and i["also"] == ["machine:creators"] for i in dry)
      and "machine:creators" not in out["count"], dry)

# NC3 placement
check("NC3 money cards -> Main posting", where["card:doctor:render_cap"] == "M1:main_posting" and where["card:remake:held"] == "M1:main_posting", where)
check("NC3 Stage A test call -> Stage A, flagged overdue; slot tile keeps the test id",
      where["test:T-sa"] == "M1:stage_a" and next(i for i in items if i["id"] == "test:T-sa")["tag"] == "Overdue test"
      and next(i for i in items if i["id"] == "test:T-sa").get("slot_test") == "T-sa", items)
check("NC3 a main-posting test call -> Main posting", where["test:T-pr"] == "M1:main_posting", where)
check("NC3 test cards: Stage A unless it names main posting", where["card:inbox:t1"] == "M1:stage_a" and where["card:inbox:t2"] == "M1:main_posting", where)
check("NC3 wardrobe + hair -> persona card; POS cards -> persona card", where["pos:Scarlett · Pick her wardrobe + hairstyle"] == "M1:persona"
      and where["card:inbox:p1"] == "M1:persona", where)
check("NC3 write her profile -> Profile persona", where["pos:Scarlett · Write her profile (0 of 7) · Elle puts it up"] == "M1:profile_persona", where)
check("NC3 a draft model's next step -> her HERE node (Vivian Built)", where["pos:Vivian · Open the studio: Face & body"] == "M2:built", where)
check("NC3 Rules & owners (rule changes + Doctor/loop cards) -> Only you", where["card:inbox:r1"] == "you" and where["card:doctor:goal_ceo_sources"] == "you", where)
bk = sorted(i["id"] for i in items if i["kind"] == "bank")
check("NC3 bank: the Board's newest 6 notices, undone ones left out", bk == [f"bank:a{i}" for i in (0, 2, 3, 4, 5)], bk)
lab = [i for i in items if i["where"] == "machine:labels"]
check("NC3 labels behind (cause in words) + open creator-label conflicts on Labels",
      sorted(i["kind"] for i in lab) == ["gold", "labels"] and "Instagram" in next(i for i in lab if i["kind"] == "labels")["src"]["why"]
      and next(i for i in lab if i["kind"] == "gold")["src"]["n"] == 2, lab)
ok_labels = NC.place([], MODELS, [], [{"key": "labels", "state": "green", "value": 0}], [], [], {})
check("NC3 labels on time = no call", ok_labels["total"] == 0, ok_labels)

# break tests
dup = NC.place([{"key": "money", "dcards": [CAP]}, {"key": "rules", "dcards": [CAP]}], MODELS)
check("NC1 break: the same card in two sections is placed once", dup["total"] == 1 and dup["items"][0]["where"] == "M1:main_posting", dup)
odd = NC.place([{"key": "brand_new_section", "dcards": [{"key": "x", "title": "?"}]}], MODELS)
check("NC1 break: a card from a section the map doesn't know still shows (Only you)", odd["items"][0]["where"] == "you", odd)
nolive = NC.place([{"key": "money", "dcards": [CAP]}], [{"id": "M2", "name": "Vivian", "status": "draft", "road": road("built")}])
check("NC1 break: no live model -> nothing dropped (placed, node unknown model '?')", nolive["total"] == 1, nolive)

# NC4 Elle none; Vincent's index carries the block
check("NC4 Elle: no calls", NC.live(MODELS, "Elle") is None)
fake_pl = types.ModuleType("pmf_ladder")
fake_pl.api_get = lambda person: ({"models": [{"id": "M1", "name": "Scarlett", "status": "live", "steps": [], "fit": {}, "flow": {"node": "stage_a", "strip": "pos"}}]}, 200)
fake_pl.flow_state = lambda steps, fit: {"node": "stage_a", "strip": "pos"}
fake_bp = types.ModuleType("birdseye_pics")
fake_bp.live = lambda: {}
sys.modules["pmf_ladder"], sys.modules["birdseye_pics"] = fake_pl, fake_bp
import model_sheet as MS  # noqa: E402
real_live = NC.live
NC.live = lambda models, person: None if person != "Vincent" else NC.place([{"key": "tests", "dcards": [{"key": "k", "kind": "ask", "title": "Next first test pick"}]}], models)
v, _ = MS.api_get({}, "Vincent")
e, _ = MS.api_get({}, "Elle")
NC.live = real_live
check("NC4 Vincent's model-sheet index carries the calls block", isinstance(v.get("calls"), dict) and v["calls"]["total"] == 1, v.get("calls"))
check("NC4 his word Stage A kept in the calls", "Stage A" in str(v.get("calls")) and "first test" not in str(v.get("calls")), v.get("calls"))
check("NC4 Elle's index has no calls", "calls" not in e, list(e))

# NC5 answering clears it in both
app = open(os.path.join(CORE, "..", "dashboard", "app.py"), encoding="utf-8").read()
check("NC5 the answer routes forget the Today memo (inbox, decide, test decide, bank)", "def _calls_forget" in app and app.count("self._calls_forget()") >= 4,
      app.count("self._calls_forget()"))
import today_view as TV  # noqa: E402
TV._MEMO["Vincent"] = (9e18, {"x": 1})
TV.forget()
check("NC5 today_view.forget clears the memo", "Vincent" not in TV._MEMO, TV._MEMO)

# NC6 one source for the bank rows
cb = open(os.path.join(CORE, "cluster_bank.py"), encoding="utf-8").read()
check("NC6 cluster_bank.bank_rows is the one row builder (the Board's /api/bank/v1 uses it)", "def bank_rows(" in cb and "rows = bank_rows(st, nm)" in cb, None)

print("ALL OK" if not fails else f"{len(fails)} FAIL")
sys.exit(1 if fails else 0)
