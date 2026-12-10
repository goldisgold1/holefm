"""ap1128 Wave C wiring (Nov 28, 2026): slot_ready's verdicts reach the batch slots (production_batches), the source check runs before
a job starts (job_preflight), a ready slot drafts complete with its test id (job_draft), and source_supply's auto-accept runs live for
approved creators under a daily cap, filed by map group. Script-style: python3 tests/test_slot_ready_wiring_ap1128.py (temp only)."""
import json
import sys
import tempfile
import types
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, "core")
import slot_ready as SR  # noqa: E402

box = Path(tempfile.mkdtemp(prefix="srw1128_"))
SR.SWITCH, SR.STORE, SR.WAKE_ITEMS = box / "slot_ready.json", box / "slot_ready_state.json", box / "wake_items.json"
UTC = timezone.utc
fails = []


def ok(name, cond, got=None):
    print(("OK   " if cond else "FAIL ") + name + ("" if cond else f"  got={got}"))
    if not cond:
        fails.append(name)


KEY = lambda n: f"batch:pb-2026-11-26:p1:C5:{n}"  # noqa: E731

# ---------------- W1 apply (pure)
it = {"key": KEY(1), "open": True}
ok("W1 ready -> the server's card is suggested", SR.apply(it, {"ready": True, "ec_id": "EC-X", "source": "S1"}, None)
   and it["ec_suggested"] == "EC-X" and it["open"])
it = {"key": KEY(2), "open": True}
ok("W1 not ready -> held with the one reason", SR.apply(it, {"ready": False, "reason": "source S2 has burned-in captions", "hold": True}, "queued")
   and not it["open"] and it["held"] == "not ready: source S2 has burned-in captions" and it["held_by"] == "slot_ready")
it = {"key": KEY(3), "open": True}
ok("W1 not ready but already offered -> only a note, never taken back", not SR.apply(it, {"ready": False, "reason": "r", "hold": False}, "acked")
   and it["open"] and "server check: r" in it["note"] and "held" not in it)
it = {"key": KEY(4), "open": True}
ok("W1 no verdict yet -> held as pending", SR.apply(it, None, None) and it["held"] == SR.PENDING and not it["open"])
it = {"key": KEY(5), "open": True}
ok("W1 no verdict, already offered -> untouched", not SR.apply(it, None, "woken") and it == {"key": KEY(5), "open": True})

# ---------------- W2 production_batches._slots reads the verdicts only when the switch is on
import production_batches as PBT  # noqa: E402
wk = types.ModuleType("wake_events")
wk._bad_why = lambda j: "x"
sys.modules["wake_events"] = wk
S0, E0 = datetime(2026, 11, 26, tzinfo=UTC), datetime(2026, 11, 30, tzinfo=UTC)


def slots():
    b = {"id": "pb-2026-11-26", "label": "Thu", "window": "w", "current": True,
         "clusters": [{"test_id": "camp_0016", "cluster_id": "C5", "target": 3, "held": None, "account": "@a"}]}
    rows = [{"test_id": "camp_0016", "cluster_id": "C5", "cluster": "Direct", "account": "@a", "profile_id": "p1"}]
    snap = {"autorelease": {}, "_copy_ready": {"C5": ["EC-HAND1", "EC-HAND2"]}, "supply": {}}
    return {s["key"]: s for s in PBT._slots(b, rows, {"camp_0016": []}, S0, E0, snap)}


off = slots()
ok("W2 switch off: slots as before (copy cards suggested, nothing held)", off[KEY(1)].get("ec_suggested") == "EC-HAND1"
   and all(s["open"] and not s.get("held") for s in off.values()), off)
SR.SWITCH.write_text(json.dumps({"on": True}), encoding="utf-8")
SR.STORE.write_text(json.dumps({"v": 1, "slots": {KEY(1): {"ready": True, "ec_id": "EC-HAND2", "source": "S1"},
                                                   KEY(2): {"ready": False, "reason": "the source pack for S2 is not built yet", "hold": True}}}), encoding="utf-8")
SR.WAKE_ITEMS.write_text(json.dumps({"items": {}}), encoding="utf-8")
on_ = slots()
ok("W2 on: a ready slot names the server's card", on_[KEY(1)]["ec_suggested"] == "EC-HAND2" and on_[KEY(1)]["open"], on_[KEY(1)])
ok("W2 on: a not-ready slot is held with its reason (not offered)", not on_[KEY(2)]["open"] and "pack" in on_[KEY(2)]["held"])
ok("W2 on: a slot with no verdict yet is held as pending", on_[KEY(3)]["held"] == SR.PENDING)
ok("W2 on: a card claimed by one slot is never suggested to another", all(s.get("ec_suggested") in (None, "EC-HAND2") for s in on_.values())
   and sum(1 for s in on_.values() if s.get("ec_suggested") == "EC-HAND2") == 1)
src = Path("core/production_batches.py").read_text(encoding="utf-8")
ok("W2 the batch's open count keeps slot_ready holds (still to make)", 'x.get("held_by") == "slot_ready"' in src)

# ---------------- W3 job_preflight: the source check before a job starts (switch on), skipped with source=False
import job_preflight as JP  # noqa: E402
hf = types.ModuleType("higgsfield_step")
hf.ledger_ok, hf.paid_renders, hf.render_cap = (lambda: True), (lambda ec: []), (lambda ec: 2)
ro = types.ModuleType("remake_ok")
ro.entry = lambda ec: {}
sys.modules["higgsfield_step"], sys.modules["remake_ok"] = hf, ro
JP._model_gate = lambda card: ""
JP.STORE = box / "job_preflight.json"
SR.source_of = None
card = {"id": "EC-C1", "stage": "production", "source_references": [{"source_reel_id": "ig:CAPS01"}], "variants": [{"id": "EC-C1-RV1"}]}
SR.check_card = lambda c: {"ok": False, "wait": False, "reason": "source CAPS01 has burned-in captions (2 caption windows): the video model copies them"}
r = JP.check("EC-C1", "EC-C1-RV1", card)
ok("W3 on: a captioned source is refused before the job starts, with who clears it", r[0] is False and "burned-in captions" in r[1]
   and "next source" in r[2], r)
ok("W3 source=False skips the source part (slot_ready judges it itself)", JP.check("EC-C1", "EC-C1-RV1", card, source=False)[0] is True)
SR.SWITCH.write_text(json.dumps({"on": False}), encoding="utf-8")
ok("W3 off: no source check (as before)", JP.check("EC-C1", "EC-C1-RV1", card)[0] is True)
SR.SWITCH.write_text(json.dumps({"on": True}), encoding="utf-8")
SR.check_card = lambda c: {"ok": True, "wait": False, "reason": "ready"}
ok("W3 on: a clean source passes", JP.check("EC-C1", "EC-C1-RV1", card)[0] is True)
SR.check_card = lambda c: {"ok": False, "wait": False, "reason": "captions"}
SR.check_inputs_card = lambda c: {"ok": True, "wait": False, "reason": "inputs ready"}   # blocks-1202: Stage A gets the inputs gate only
ok("W3 on: a non-production card (Stage A, qualification) is not source-checked here", JP.check("EC-C1", "EC-C1-RV1", dict(card, stage="stage_a"))[0] is True)
SR.check_inputs_card = lambda c: {"ok": False, "wait": True, "reason": "the source pack for CAPS01 is not built yet"}
_r = JP.check("EC-C1", "EC-C1-RV1", dict(card, stage="stage_a"))
ok("W3 blocks-1202: a Stage A card waits while its inputs are missing", _r[0] is False and "source pack" in _r[1] and "server finishes" in _r[2], _r)

# ---------------- W4 job_draft: a ready slot drafts complete; the test id comes from the card when the slot lacks it, the task from the Test
sys.modules["job_preflight"] = types.SimpleNamespace(check=lambda ec, rv="", card=None: (True, "can start", ""))
import job_draft as JD  # noqa: E402
JD._CT["m"] = None
f1 = box / "s.mp4"
f1.write_bytes(b"x")
MAN = {"ig:GOOD01": {"path": str(f1), "duration_s": 12.0}}
rc = {"id": "EC-DRAFT-READY00001", "stage": "production", "strategy_cluster": "C5", "source_references": [{"source_reel_id": "ig:GOOD01"}],
      "variants": [{"id": "EC-DRAFT-READY00001-RV1"}],
      "workspace": {"task_id": "holefm-plan-T16", "test_assignments": [{"test_id": "camp_0016"}]}}
s1 = {"key": KEY(1), "event": "reel_job_ready", "bot": "producer", "cluster_id": "C5", "cluster": "C5 Direct", "account": "@a",
      "batch": {"id": "pb-2026-11-26"}, "ec_suggested": "EC-DRAFT-READY00001", "open": True}
# prod-ready-1202 (Dec 2): the task comes from the Test's OPEN task (production_autorelease.task_for_test, asked for the card's Test),
# never from the task stamped on the card (on live cards that stamp is the old weekly-card task, closed in Self since R-ONE-SCHEDULER)
rep = JD.run([s1], cards=[rc], manifest=MAN, jobs=[], task_for=lambda t: "holefm-plan-T16" if t == "camp_0016" else None, cap_usd=20.0,
             model_name="Scarlett")
d = list(rep["drafts"].values())[0]
ok("W4 the slot's ready card drafts complete", d["complete"], d.get("missing"))
ok("W4 the draft carries the test id from the card when the slot has none", d["args"]["marketing_test"] == "camp_0016", d["args"].get("marketing_test"))
ok("W4 the draft carries the Test's open task (asked for the card's Test) when the slot has none", d["args"]["task_id"] == "holefm-plan-T16")
rep = JD.run([s1], cards=[rc], manifest=MAN, jobs=[], task_for=lambda t: None, cap_usd=20.0, model_name="Scarlett")
d = list(rep["drafts"].values())[0]
ok("W4 no open task for the Test -> not complete; the task stamped on the card is never used",
   not d["complete"] and "task_id" in d["missing"] and d["args"]["task_id"] != "holefm-plan-T16", (d.get("missing"), d["args"].get("task_id")))
rc2 = json.loads(json.dumps(rc))
rc2["workspace"]["test_assignments"] = []
rep = JD.run([dict(s1, test_id=None)], cards=[rc2], manifest=MAN, jobs=[], task_for=lambda t: None, cap_usd=20.0, model_name="Scarlett")
d = list(rep["drafts"].values())[0]
ok("W4 no test id anywhere -> the draft is not complete and says why", not d["complete"] and "test_id" in d["missing"], d.get("missing"))

# ---------------- W5 source_supply auto-accept live: switch, approved creators only, daily cap, filed by map group
import source_supply as SS  # noqa: E402
SS.AA_SWITCH, SS.AA_LOG = box / "auto_accept.json", box / "auto_accept_log.json"
cands = [{"code": c, "cluster": "C5", "creator": h} for c, h in (("A1", "ann"), ("A2", "ann"), ("A3", "ann"), ("B1", "bea"), ("C1", "cat"))]
groups = {"A1": "MR1", "A2": "MR1", "A3": "MR1", "B1": "MR2", "C1": None}
added = []
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
r = SS.auto_accept_step(now=NOW, cands=cands, group_of=groups.get, add=lambda c: added.append(c["code"]))
ok("W5 switch missing = dry: nothing added, the would-add list kept", r["live"] is False and added == [] and len(r["would_add"]) == 5, r)
SS.AA_SWITCH.write_text(json.dumps({"on": True, "max_per_day": 3}), encoding="utf-8")
r = SS.auto_accept_step(now=NOW, cands=cands, group_of=groups.get, add=lambda c: added.append(c["code"]))
ok("W5 on: at most max_per_day added", len(added) == 3 and r["added"] == added, r)
ok("W5 on: spread across map groups first (one per group per round)", added == ["A1", "B1", "C1"], added)
log = json.loads(SS.AA_LOG.read_text(encoding="utf-8"))
ok("W5 each add is filed with its map group", [(x["code"], x["map_group"]) for x in log["adds"]] == [("A1", "MR1"), ("B1", "MR2"), ("C1", "ungrouped")], log)
r = SS.auto_accept_step(now=NOW, cands=cands, group_of=groups.get, add=lambda c: added.append(c["code"]))
ok("W5 the cap holds across runs the same day (safe to run twice)", added == ["A1", "B1", "C1"] and r["added"] == [] and r["left_today"] == 0, r)
r = SS.auto_accept_step(now=datetime(2026, 11, 29, 12, 0, tzinfo=UTC), cands=cands, group_of=groups.get, add=lambda c: added.append(c["code"]))
ok("W5 next day: the next ones, never one already added", added == ["A1", "B1", "C1", "A2", "A3"], added)
bad = []
r = SS.auto_accept_step(now=datetime(2026, 11, 30, 12, 0, tzinfo=UTC), cands=[{"code": "Z9", "cluster": "C5", "creator": "zed"}],
                        group_of=groups.get, add=lambda c: (_ for _ in ()).throw(ValueError("cluster not found")))
ok("W5 an add the library refuses is not logged as added", r["added"] == [] and r["refused"] == ["Z9"], r)
src = Path("core/source_supply.py").read_text(encoding="utf-8")
ok("W5 the candidates come from auto_accept's own approved-creator path (D2)", "auto_accept(now=now, dry=True" in src and "approved_creator" in src)

SS.AA_LOG.unlink()
SS.AA_SWITCH.write_text(json.dumps({"on": True, "max_per_day": 20, "max_per_run": 2}), encoding="utf-8")
added = []
r = SS.auto_accept_step(now=NOW, cands=cands, group_of=groups.get, add=lambda c: added.append(c["code"]))
ok("W5 at most max_per_run in one run (a run stays inside its 300 s)", added == ["A1", "B1"], added)
import time as _t  # noqa: E402
r = SS.auto_accept_step(now=NOW, cands=cands, group_of=groups.get, add=lambda c: added.append(c["code"]), deadline=_t.monotonic() - 1)
ok("W5 past the run's time budget nothing more is added", added == ["A1", "B1"] and r.get("stopped") == "run time budget", r)

# ---------------- W6 the wake tick: job_draft.run(write=True) lets slot_ready make the slot ready first, then drafts it
JD.COMPARE, JD.MODE_FILE = box / "jd_compare.json", box / "jd_mode.json"
newc = json.loads(json.dumps(rc))
newc["id"], newc["variants"] = "EC-DRAFT-NEWTICK001", [{"id": "EC-DRAFT-NEWTICK001-RV1"}]
seen = {}


def fake_tick(cands, **kw):
    seen["cands"] = [c["key"] for c in cands]
    return {"on": True, "slots": 1, "ready": 1, "cards_made": 1, "_cards": (kw.get("cards") or []) + [newc],
            "verdicts": {KEY(9): {"ready": True, "ec_id": "EC-DRAFT-NEWTICK001"}}}


SR.tick = fake_tick
s9 = {"key": KEY(9), "event": "reel_job_ready", "bot": "producer", "cluster_id": "C5", "cluster": "C5 Direct", "account": "@a",
      "batch": {"id": "pb-2026-11-26"}, "test_id": "camp_0016", "task_id": "holefm-plan-T16", "open": True}
rep = JD.run([s9], cards=[], manifest=MAN, jobs=[], task_for=lambda t: None, cap_usd=20.0, model_name="Scarlett", write=True, slot_ready=True)
d9 = list(rep["drafts"].values())[0]
ok("W6 the tick's slots reach slot_ready", seen.get("cands") == [KEY(9)])
ok("W6 the card slot_ready made this tick drafts complete in the same tick", d9["complete"] and d9["ec_id"] == "EC-DRAFT-NEWTICK001", d9)
ok("W6 the report says what slot_ready did", rep.get("slot_ready", {}).get("cards_made") == 1, rep.get("slot_ready"))
rep = JD.run([s9], cards=[], manifest=MAN, jobs=[], task_for=lambda t: None, cap_usd=20.0, model_name="Scarlett", write=False)
ok("W6 a dry job_draft run never calls slot_ready", "slot_ready" not in rep)
rep = JD.run([s9], cards=[], manifest=MAN, jobs=[], task_for=lambda t: None, cap_usd=20.0, model_name="Scarlett", write=True)
ok("W6 a write run with inputs handed in (tests, tools) never calls slot_ready: only the live tick does", "slot_ready" not in rep)

# ---------------- W7 which tick slots slot_ready looks at
import importlib  # noqa: E402
SR2 = importlib.reload(SR)
SR2.SWITCH, SR2.STORE, SR2.WAKE_ITEMS = box / "slot_ready.json", box / "slot_ready_state.json", box / "wake_items.json"
base = {"event": "reel_job_ready", "bot": "producer", "open": True}
cs = [dict(base, key="a"), dict(base, key="b", done=True), dict(base, key="c", job_id="job-1"), dict(base, key="d", held="Vincent's hold", open=False),
      dict(base, key="e", held=SR2.PENDING, held_by="slot_ready", open=False), dict(base, key="f", state_hint="acked"), dict(base, key="g", bot="analyst")]
ok("W7 open slots and slot_ready's own holds only (never another hold, a done slot or one with a job)",
   [c["key"] for c in SR2.tick_slots(cs)] == ["a", "e"], [c["key"] for c in SR2.tick_slots(cs)])

# ---------------- W8 the source-supply step builds at most one pack, only with time left
built = []
SR2._build_pack = lambda code, secs: built.append((code, secs)) or True
SR2.SWITCH.write_text(json.dumps({"on": True, "pack_min_s": 150}), encoding="utf-8")
SR2.STORE.write_text(json.dumps({"v": 1, "slots": {KEY(1): {"source": "P1", "reason": "the source pack for P1 is not built yet"},
                                                    KEY(2): {"source": "P2", "reason": "the source pack for P2 is not built yet"}}}), encoding="utf-8")
r = SR2.step(deadline=_t.monotonic() + 60)
ok("W8 too little of the run left: no build", built == [] and r.get("built") is None, r)
r = SR2.step(deadline=_t.monotonic() + 250)
ok("W8 enough time: ONE pack built with the existing builder", [b[0] for b in built] == ["P1"] and r["built"] == "P1", r)
SR2.SWITCH.write_text(json.dumps({"on": False}), encoding="utf-8")
ok("W8 switch off: nothing", SR2.step(deadline=_t.monotonic() + 250) == {"on": False})

print("\nALL OK" if not fails else f"\n{len(fails)} failed")
sys.exit(1 if fails else 0)
