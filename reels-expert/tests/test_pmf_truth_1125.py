"""upbank-1125 Phase 6b item 2 (one PMF truth): the Board strip (today_view.model_strip), the PMF ladder (pmf_ladder.ladder ->
/api/pmf/v1 -> pmf.html = the HUD PmfCard iframe) and the model sheet road (model_sheet.road) read the SAME flow state from ONE
function, pmf_ladder.flow_state(steps, fit). Each check fails when a surface computes its own HERE.
 F1 flow_state: fit gate HERE wins; ladder HERE otherwise; a cluster gate while main posting runs = Main posting (not Stage A)
 F2 the sheet road, the Board strip and the ladder's own here agree with flow_state on every fixture
 F3 ladder() output carries "flow" and its "here" is flow's ladder step (pmf.html highlights m.here)
 F4 Elle (no fit) gets the same node as Vincent from the setup road
 F5 api_get: Elle's flow is the one worked out from Vincent's inputs (her own lacks money + funnel)
"""
import os
import sys
import types

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import pmf_ladder as PL  # noqa: E402
import model_sheet as MS  # noqa: E402
import today_view as TV  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK  " if ok else "FAIL") + " " + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


def steps(**st):
    keys = ["craft", "accounts", "qualify", "stage_a", "production", "position", "money", "keep"]
    return [{"key": k, "state": st.get(k, "todo"), "value": "", "sub": ""} for k in keys]


def fit(here, started=True):
    order = ["cluster", "pos", "profile", "desire", "first_ppv", "repeat", "money"]
    gates = []
    for k in order:
        s = "done" if here and order.index(k) < order.index(here) else "here" if k == here else "locked"
        if here is None and started:
            s = "done"
        gates.append({"key": k, "name": k, "state": s, "value": ""})
    return {"started": started, "here": here, "gates": gates}


CASES = {
    # name: (steps, fit, expected node, expected strip cell, expected ladder step)
    "scarlett": (steps(craft="done", accounts="active", qualify="active", stage_a="done", production="active", position="active"),
                 fit("pos"), "reel_persona", "pos", "position"),
    "draft": (steps(craft="active"), None, "built", "craft", "craft"),
    "cluster_in_main": (steps(craft="done", accounts="done", qualify="done", stage_a="done", production="active", position="active"),
                        fit("cluster"), "main_posting", "cluster", "production"),
    "cluster_in_stage_a": (steps(craft="done", accounts="done", qualify="done", stage_a="active"), fit("cluster"), "stage_a", "cluster", "stage_a"),
    "qualify_last": (steps(craft="done", accounts="active", qualify="active"), None, "accounts", "qualify", "qualify"),
    "desire": (steps(craft="done", accounts="done", qualify="done", stage_a="done", production="active", position="done", money="active"),
               fit("desire"), "desire", "desire", "money"),
    "all_passed": (steps(craft="done", accounts="done", qualify="done", stage_a="done", production="done", position="done", money="done"),
                   fit(None), "fit", "money", "keep"),
}

# F1
for name, (st, ft, node, cell, lad) in CASES.items():
    f = PL.flow_state(st, ft)
    check(f"F1 {name}: flow node {node}", f.get("node") == node, f)
    check(f"F1 {name}: strip cell {cell}", f.get("strip") == cell, f)
    check(f"F1 {name}: ladder step {lad}", f.get("ladder") == lad, f)

# F2: every surface reads the same node
for name, (st, ft, node, cell, lad) in CASES.items():
    lad_out = {"id": "M1", "name": "S", "status": "live", "steps": st, "fit": ft, "here": PL.flow_state(st, ft)["ladder"]}
    r = MS.road(lad_out, None, "Vincent")
    here = [x["key"] for x in r if x.get("here")]
    check(f"F2 {name}: the sheet road HERE = {node}", here == [node], here)
    s = TV.model_strip([lad_out], False)[0]
    hc = [c["key"] for c in s["cells"] if c["state"] == "here"]
    check(f"F2 {name}: the Board strip HERE = {cell}", hc == [cell], hc)

# F3: ladder() itself (fit_ladder stubbed so the fixture decides the gate) sets here from flow_state and carries flow
real = sys.modules.get("fit_ladder")
stub = types.ModuleType("fit_ladder")
stub.gates = lambda road, fv, note: fit("cluster")
sys.modules["fit_ladder"] = stub
try:
    PL._demand = lambda: {}
    m = {"id": "M1", "name": "Scarlett", "status": "live", "offer_source": "business_state", "workshop": {}}
    flight = {"accounts": {"rows": [{"model": "Scarlett", "step": 3, "handle": "@a"}]},
              "stage_a": [], "production": [{"model": "M1", "cluster": "C5", "mature": 3, "mature_total": 9}],
              "positioning": [{"model": "Scarlett", "pos": "POS-01", "status": "testing", "clusters": [], "rule": {"clusters": 2, "pvr": 2.5}}]}
    out = PL.ladder(m, {}, flight, [], {}, "Vincent", money={}, funnel={})
    check("F3 ladder carries flow", isinstance(out.get("flow"), dict), out.get("flow"))
    check("F3 ladder here = flow ladder step (production while the cluster gate is here)", out.get("here") == "production"
          and (out.get("flow") or {}).get("node") == "main_posting", (out.get("here"), out.get("flow")))
    r = MS.road(out, None, "Vincent")
    check("F3 the sheet built from this ladder agrees", [x["key"] for x in r if x.get("here")] == ["main_posting"], r)
    e = PL.ladder(m, {}, flight, [], {}, "Elle", money={}, funnel={})
    check("F4 Elle: no fit, flow from the setup road", (e.get("flow") or {}).get("node") == "main_posting" and e.get("here") == "production", e.get("flow"))
finally:
    if real is not None:
        sys.modules["fit_ladder"] = real
    else:
        sys.modules.pop("fit_ladder", None)

# F5 (final review): Elle's own ladder has no money and no funnel read, so her own flow could differ from Vincent's;
# api_get gives her the flow worked out from Vincent's inputs (no numbers travel with it).
_saved = (PL.ladders, PL._flight, PL._money, PL._pos_funnel, PL._bank_items)
try:
    PL._flight = lambda person: {}
    PL._money = lambda flight: {}
    PL._pos_funnel = lambda models, accounts: {}
    PL._bank_items = lambda: []
    PL.ladders = lambda models, accounts, flight, bank, picks, person, money=None, funnel=None: [
        {"id": "M1", "here": "position" if person == "Vincent" else "profile",
         "flow": {"node": "reel_persona" if person == "Vincent" else "profile_persona", "strip": "pos" if person == "Vincent" else "profile",
                  "ladder": "position"}}]
    e5 = PL.api_get("Elle")[0]["models"][0]
    check("F5 Elle's flow is Vincent's (one truth for both people)", e5["flow"]["node"] == "reel_persona", e5)
finally:
    PL.ladders, PL._flight, PL._money, PL._pos_funnel, PL._bank_items = _saved
print(f"{len(fails)} FAILED" if fails else "ALL OK")
sys.exit(1 if fails else 0)
