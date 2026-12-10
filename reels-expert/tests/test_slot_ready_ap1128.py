"""ap1128 Wave C1 + C2 (Nov 28, 2026): the server makes every open Reel slot ready BEFORE it is offered (card with test id + task id
through the Reel Workspace's own save_card + assign_test, source pack, source check), else ONE plain reason and the slot is held.
Script-style like its neighbours: python3 tests/test_slot_ready_ap1128.py  (temp files and stubs only; never the live state)."""
import json
import sys
import tempfile
import types
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, "core")
import reel_workspace as RW  # noqa: E402  (pinned: only its own functions are called, on a temp file)
import slot_ready as SR  # noqa: E402

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
box = Path(tempfile.mkdtemp(prefix="sr1128_"))
RW.CARDS, RW.LOCK = box / "episode_cards.json", box / ".episode_cards.lock"
SR.SWITCH, SR.STORE = box / "slot_ready.json", box / "slot_ready_state.json"
TESTS = {"camp_0016": {"id": "camp_0016", "ofm_stage": "production", "strategy_cluster": {"id": "C5"}, "format": {"label": "Talking Head"},
                       "profile_id": "ig_p1", "evidence_domain": "reel"}}
RW.S.get_campaign = lambda t: TESTS.get(t)
RW.S.get_gen_queue = lambda: []
import funnels  # noqa: E402
funnels.is_deterministic_campaign = lambda t: True
uw = types.ModuleType("usr_workflow")
uw.read = lambda: {"bindings": []}
uw.package = lambda ref: None
sys.modules["usr_workflow"] = uw

fails = []


def ok(name, cond, got=None):
    print(("OK   " if cond else "FAIL ") + name + ("" if cond else f"  got={got}"))
    if not cond:
        fails.append(name)


def f(name):
    p = box / name
    p.write_bytes(b"x")
    return str(p)


sheet = f("timeline.jpg")
MAN = {"ig:GOOD01": {"path": f("g1.mp4"), "duration_s": 12.0}, "ig:GOOD02": {"path": f("g2.mp4"), "duration_s": 14.0},
       "ig:LONG01": {"path": f("l1.mp4"), "duration_s": 41.0}, "ig:CAPS01": {"path": f("c1.mp4"), "duration_s": 20.0},
       "ig:DEAD01": {"attempts": 3, "last_error": "unavailable to the burner (deleted)"}, "ig:WAIT01": {"attempts": 1},
       "ig:NOPK01": {"path": f("n1.mp4"), "duration_s": 9.0}, "ig:USED01": {"path": f("u1.mp4"), "duration_s": 9.0},
       "ig:CAPW01": {"path": f("cw.mp4"), "duration_s": 10.0}}
PACKS = {c: {"sheet": sheet, "captions": []} for c in ("GOOD01", "GOOD02", "LONG01", "USED01")}
PACKS["CAPS01"] = {"sheet": sheet, "captions": [{"text": "hey you"}, {"text": "app"}]}
PACKS["CAPW01"] = {"sheet": sheet, "captions": [{"text": "hey"}]}

TEMPLATE = {"id": "EC-DRAFT-TEMPLATE01", "schema_version": "execution-concept.v2", "stage": "production", "target_stage": "production",
            "strategy_cluster": "C5", "format": "Talking Head", "context": "Direct Everyday Address", "core_tension": "Chosen-Viewer Invitation",
            "story": "Placeholder: the Reel Worker watches the source pack and fills the story. Direct copy, only Scarlett and US cues change.",
            "material_origin": "adapted", "constraints": {"icp_id": "ICP-01", "position_id": "POS-01", "brand_core_id": "BC-01",
                                                          "delivery": "Normal", "stage_launch_authorized": True},
            "source_fidelity": {"adaptation_mode": "direct_copy", "replace_only": ["identity"], "story_dialogue_lock": "kept"},
            "source_references": [{"source_reel_id": "ig:OLD001", "role": "primary"}],
            "variants": [{"id": "EC-DRAFT-TEMPLATE01-RV1", "treatment": "Normal Reel: source meaning, story, outfit, setting, music fixed.",
                          "changed_fields": [], "output": "/x.mp4"}],
            "workspace": {"status": "draft", "revision": 2, "created_at": "2026-11-26T01:00:00+0100", "profile_id": "ig_p1",
                          "format_label": "Talking Head", "test_assignments": [{"test_id": "camp_0016"}]}}
USERS = [{"id": f"EC-USE-{i}", "source_references": [{"source_reel_id": "ig:USED01"}], "workspace": {}} for i in range(4)]
RW._write({"version": 1, "cards": [TEMPLATE] + USERS})


def slot(n, **kw):
    return {"key": f"batch:pb-2026-11-26:ig_p1:C5:{n}", "test_id": "camp_0016", "cluster_id": "C5", "n": n, "open": True,
            "batch": {"id": "pb-2026-11-26"}, "task_id": "holefm-plan-T16", **kw}


def go(slots, srcs, dry, store=None, wake=None, build=None, cfg=None, ready=None):
    cards = RW._read()["cards"]
    return SR.run(slots, now=NOW, cards=cards, manifest=MAN, packs=PACKS, jobs_ec=set(), ready_cards=ready or {},
                  sources_for=lambda cid, exclude=(): [s for s in srcs if s not in exclude], wake_states=wake or {}, RW=RW,
                  build_pack=build, dry=dry, cfg=cfg or {"on": True}, store=store, model_name="Scarlett")


# S0 switch
ok("S0 switch missing = off, view() is empty", SR.on() is False and SR.view() == {})
SR.SWITCH.write_text("{half", encoding="utf-8")
ok("S0 half-written switch = off", SR.on() is False)
SR.SWITCH.write_text(json.dumps({"on": "yes"}), encoding="utf-8")
ok("S0 only true switches it on", SR.on() is False)

# S1 dry pass writes nothing
before = RW.CARDS.read_bytes()
r = go([slot(1)], ["GOOD01"], dry=True)
v = r["verdicts"][slot(1)["key"]]
ok("S1 dry: a good source is ready (planned card)", v["ready"] and v["planned"] and v["source"] == "GOOD01", v)
ok("S1 dry: the cards file is unchanged and no state file is written", RW.CARDS.read_bytes() == before and not SR.STORE.exists())

# S2 live: the card through save_card + assign_test, with the test id, task id, RV id and the template's fields
st = {"v": 1, "slots": {}, "runs": []}
r = go([slot(1)], ["GOOD01"], dry=False, store=st)
v = r["verdicts"][slot(1)["key"]]
c = RW.get_card(v["ec_id"]) or {}
w = c.get("workspace") or {}
ok("S2 live: ready with a real card", v["ready"] and c.get("id") == SR.card_id("camp_0016", "GOOD01"), v)
ok("S2 card carries the test id (assign_test)", [t.get("test_id") for t in w.get("test_assignments") or []] == ["camp_0016"], w.get("test_assignments"))
ok("S2 card carries the batch's task id", w.get("task_id") == "holefm-plan-T16", w.get("task_id"))
ok("S2 card RV is <EC>-RV1 with no video", [x.get("id") for x in c.get("variants") or []] == [c.get("id") + "-RV1"]
   and not any(x.get("output") for x in c["variants"]))
ok("S2 card fields copied from the Test's earlier card", all(c.get(k) == TEMPLATE[k] for k in ("context", "core_tension", "constraints", "source_fidelity", "format", "stage")))
ok("S2 card is a DRAFT on the slot's source, written by the server", c.get("status") == "DRAFT" and c.get("source_url", "").endswith("/GOOD01")
   and w.get("history", [{}])[0].get("actor") == SR.ACTOR and w.get("profile_id") == "ig_p1")
ok("S2 story stays a placeholder for the worker (model judgement)", "Placeholder" in str(c.get("story")))

# S3 twice = same card, nothing new
n0 = len(RW._read()["cards"])
r2 = go([slot(1)], ["GOOD01"], dry=False, store=st)
ok("S3 second run: same card, no new card", len(RW._read()["cards"]) == n0 and r2["cards_made"] == 0
   and r2["verdicts"][slot(1)["key"]]["ec_id"] == v["ec_id"], r2)

# S4 two slots never share a source; sources that fail are skipped for the next one
st2 = {"v": 1, "slots": {}, "runs": []}
r = go([slot(2), slot(3)], ["DEAD01", "LONG01", "CAPS01", "USED01", "GOOD02"], dry=True, store=st2)
a, b = r["verdicts"][slot(2)["key"]], r["verdicts"][slot(3)["key"]]
ok("S4 dead / long / captions / used sources skipped, the next good one taken", a["ready"] and a["source"] == "GOOD02", a)
ok("S4 the other slot gets ONE plain reason and is held", not b["ready"] and b["hold"] and b["reason"].startswith("no usable source: 4 checked"), b)

# S5 each failing check has its own plain reason
chk = lambda code, **kw: SR.source_check(code, manifest=MAN, packs=PACKS, cards=RW._read()["cards"], **kw)  # noqa: E731
ok("S5 not downloadable", "could not be downloaded" in chk("DEAD01")["reason"] and not chk("DEAD01")["wait"])
ok("S5 download on the way = wait", chk("WAIT01")["wait"] and "not downloaded yet" in chk("WAIT01")["reason"])
ok("S5 over 30 s", "over the 30 s" in chk("LONG01")["reason"])
ok("S5 used 4 times", "already used 4 times" in chk("USED01")["reason"])
ok("S5 pack missing = wait", chk("NOPK01")["wait"] and chk("NOPK01")["step"] == "pack")
ok("S5 burned-in captions", chk("CAPS01")["step"] == "captions" and not chk("CAPS01")["ok"])
# prod-ready-1202: the 'kling' rule reads the Wan limit from its one home (core/higgsfield_step config wan_max_s), not a 15 s copy:
# Vincent Nov 30 "wan 3.0 can make video mroe than 15 second now so we dont have to route to kling4.0 anymore" (wan_max_s 30)
_hs = sys.modules.get("higgsfield_step")
sys.modules["higgsfield_step"] = types.SimpleNamespace(config=lambda: {"wan_max_s": 30})
ok("S5 captions rule 'kling', Wan limit 30: captioned 10 s and 20 s sources pass (the clean step removes captions on Wan)",
   chk("CAPW01", cfg={"captions": "kling"})["ok"] and chk("CAPS01", cfg={"captions": "kling"})["ok"])
sys.modules["higgsfield_step"] = types.SimpleNamespace(config=lambda: {"wan_max_s": 15})
ok("S5 captions rule 'kling', Wan limit 15: the 10 s source passes, the 20 s one (it would render on Kling) is held",
   chk("CAPW01", cfg={"captions": "kling"})["ok"] and not chk("CAPS01", cfg={"captions": "kling"})["ok"])
if _hs is None:
    sys.modules.pop("higgsfield_step", None)
else:
    sys.modules["higgsfield_step"] = _hs
ok("S5 own card does not count as a use", SR.source_check("USED01", manifest=MAN, packs=PACKS, cards=USERS[:3] + [{"id": "MINE", "source_references": [{"source_reel_id": "ig:USED01"}]}], own_ec="MINE")["ok"])

# S6 pack missing: the card is made, the pack builder runs once, the slot is held with the reason until the pack exists
calls = []
st3 = {"v": 1, "slots": {}, "runs": []}
r = go([slot(4)], ["NOPK01"], dry=False, store=st3, build=lambda code, s: calls.append(code) or False)
v4 = r["verdicts"][slot(4)["key"]]
ok("S6 pack missing: card made, builder asked once, held with the pack reason", v4["ec_id"] and calls == ["NOPK01"] and not v4["ready"]
   and v4["hold"] and "source pack" in v4["reason"], (v4, calls))
PACKS["NOPK01"] = {"sheet": sheet, "captions": []}
r = go([slot(4)], ["NOPK01"], dry=False, store=st3)
ok("S6 pack built: the same card turns ready", r["verdicts"][slot(4)["key"]]["ready"] and r["verdicts"][slot(4)["key"]]["ec_id"] == v4["ec_id"])

# S7 an offered slot (Producer already woken) is never held
r = go([slot(5)], ["LONG01"], dry=True, wake={SR.item_id(slot(5)["key"]): "acked"})
ok("S7 an offered slot is not taken back (no hold, reason kept)", not r["verdicts"][slot(5)["key"]]["hold"]
   and not r["verdicts"][slot(5)["key"]]["ready"])

# S8 a ready hand-made card of the Test is used before a new source
hand = dict(TEMPLATE, id="EC-DRAFT-HANDMADE01", source_references=[{"source_reel_id": "ig:GOOD02"}],
            variants=[{"id": "EC-DRAFT-HANDMADE01-RV1"}])
d = RW._read()
d["cards"].append(hand)
RW._write(d)
n0 = len(RW._read()["cards"])
r = go([slot(6)], ["GOOD01"], dry=False, store={"v": 1, "slots": {}, "runs": []}, ready={"C5": ["EC-DRAFT-HANDMADE01"]})
ok("S8 the hand-made ready card is used, no new card", r["verdicts"][slot(6)["key"]]["ec_id"] == "EC-DRAFT-HANDMADE01"
   and len(RW._read()["cards"]) == n0, r["verdicts"])
ok("S8 reusable_cards lists a test card with no job and no video only", SR.reusable_cards(RW._read()["cards"], [slot(6)], set()) ==
   {"C5": sorted(["EC-DRAFT-HANDMADE01", SR.card_id("camp_0016", "GOOD01"), SR.card_id("camp_0016", "NOPK01")])}, SR.reusable_cards(RW._read()["cards"], [slot(6)], set()))

# S9 no template card for the Test: one reason, no card
r = go([slot(7, test_id="camp_9999")], ["GOOD02"], dry=False, store={"v": 1, "slots": {}, "runs": []})
ok("S9 a Test with no earlier card: not ready, plain reason, nothing saved", not r["verdicts"][slot(7)["key"]]["ready"]
   and "no earlier card" in r["verdicts"][slot(7)["key"]]["reason"])

# S11 require_pack false (until source_pack builds slot sources before the job): a missing pack does not hold the slot
v = chk("NOPK02", cfg={"require_pack": False}) if False else None
MAN["ig:NOPK02"] = {"path": f("n2.mp4"), "duration_s": 9.0}
v = chk("NOPK02", cfg={"require_pack": False})
ok("S11 require_pack false: ready, pack pending, captions checked later", v["ok"] and v.get("pack_pending") and "still to build" in v["reason"], v)
ok("S11 require_pack default: a missing pack waits", chk("NOPK02")["wait"])
ok("S11 a captioned source is still out with require_pack false", not chk("CAPS01", cfg={"require_pack": False})["ok"])
r = go([slot(8)], ["NOPK02"], dry=True, cfg={"on": True, "require_pack": False})
ok("S11 the slot is ready and offered, its source listed for a pack", r["verdicts"][slot(8)["key"]]["ready"] and not r["verdicts"][slot(8)["key"]]["hold"])

# S10 the live store is written atomically and view() follows the switch
SR.SWITCH.write_text(json.dumps({"on": True}), encoding="utf-8")
r = go([slot(1)], ["GOOD01"], dry=False)
ok("S10 store written, no temp file left, view() shows the verdict", SR.STORE.exists() and not (box / "slot_ready_state.json.tmp").exists()
   and SR.view()[slot(1)["key"]]["ready"] is True)
SR.SWITCH.write_text(json.dumps({"on": False}), encoding="utf-8")
ok("S10 switch off: view() is empty again", SR.view() == {})

print("\nALL OK" if not fails else f"\n{len(fails)} failed")
sys.exit(1 if fails else 0)
