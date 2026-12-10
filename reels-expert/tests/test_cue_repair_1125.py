"""upbank-1125 Owner answer 8 (Vincent Nov 25: cue repairs launch by themselves; "I don't think we should do background changes at all,
just add new outfits (rated) and add US cues to the background and make it obvious"). Behind switch repair_recipe_v2 (rule R-FIX-SIZE,
value repair_recipe: off until the amendment goes live). Temp files only.
 CR1 pick_repair: the oldest listed repair of the SAME look arm and cluster that is not served yet; none for another cluster
 CR2 claim_cue_repair: switch off -> None (nothing changes); on -> the next main-posting Reel of that arm + cluster carries the repair,
     recorded once (the same Reel claims again = the same repair, never a second one); a Stage A Reel never carries one
 CR3 repair_counts: running = served, its Reel not read yet; waiting for the cap = listed, no Reel of that arm + cluster made yet
 CR4 arm_tracker counts the repair Reel as cue-repaired (arm_verdict repaired)
 CR5 the frame prompt of a repair Reel asks for US cues CLEARLY VISIBLE in the existing background (never "without pulling focus");
     an ordinary Reel keeps today's wording
 CR6 repair_route: with the new recipe a full USR repair = rated outfit + obvious cues (never a background swap); a one-part
     background repair becomes a cue repair; recipe off = today's routes
 CR7 the sheet's persona test carries {running, waiting_cap}
 CR8 an unread carrier older than 7 days counts as stalled (shown), never running forever; the claim records its day
Usage: python tests/test_cue_repair_1125.py [core_dir]
"""
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
TMP = Path(tempfile.mkdtemp(prefix="cr-"))
os.environ["LOOK_STAMPS_FILE"] = str(TMP / "look_stamps.json")
os.environ["CUE_REPAIRS_FILE"] = str(TMP / "cue_repairs.json")
import persona_reads as PRD  # noqa: E402
import usr_frame as UF  # noqa: E402
import model_sheet as MS  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


REP = [{"audit_id": "A1", "arm": "new", "cluster": "C5"}, {"audit_id": "A2", "arm": "new", "cluster": "C2"}, {"audit_id": "A3", "arm": "current", "cluster": "C5"}]
check("CR1 same arm + cluster, oldest first", PRD.pick_repair(REP, {}, "new", "C5") == "A1", PRD.pick_repair(REP, {}, "new", "C5"))
check("CR1 served ones are skipped", PRD.pick_repair(REP, {"A1": "B9"}, "new", "C5") is None)
check("CR1 another cluster gets none", PRD.pick_repair(REP, {}, "new", "C9") is None)

(TMP / "look_stamps.json").write_text(json.dumps({"stamps": {
    "B1": {"model": "M1", "arm": "new", "cluster": "C5", "test_version": 2},
    "B2": {"model": "M1", "arm": "current", "cluster": "C5", "test_version": 2, "stage_a": True}}}))
PRD._switch = lambda name: False
check("CR2 switch off: nothing claimed", PRD.claim_cue_repair({"audit_id": "B1"}, repairs=REP) is None)
PRD._switch = lambda name: name == "repair_recipe_v2"
c1 = PRD.claim_cue_repair({"audit_id": "B1"}, repairs=REP)
c2 = PRD.claim_cue_repair({"audit_id": "B1"}, repairs=REP)
st = json.loads((TMP / "cue_repairs.json").read_text())
check("CR2 switch on: the next Reel of that arm + cluster carries the repair", c1 == "A1" and st.get("served") == {"A1": "B1"}, (c1, st))
check("CR2 once only: the same Reel claims the same repair", c2 == "A1" and len(st["served"]) == 1, (c2, st))
check("CR2 a Stage A Reel never carries one", PRD.claim_cue_repair({"audit_id": "B2"}, repairs=REP) is None)

cnt = PRD.repair_counts(REP, {"A1": "B1"}, read_ids=set())
check("CR3 running 1 (served, not read), waiting for the cap 2", cnt == {"running": 1, "waiting_cap": 2, "stalled": 0}, cnt)
check("CR3 a read repair Reel is no longer running", PRD.repair_counts(REP, {"A1": "B1"}, read_ids={"B1"}) == {"running": 0, "waiting_cap": 2, "stalled": 0})

LIN = [{"execution_concept_id": "EC1", "test_id": "T1", "reel_url": "https://www.instagram.com/reel/AAA/"}]
STAMPS = {"stamps": {"B1": {"model": "M1", "arm": "new", "cluster": "C5", "test_version": 2, "ec_id": "EC1", "test_id": "T1", "at": "2026-11-25"}}}
EV = {"AAA": {"readings": [{"us_pct": 31, "profile_visits": 3, "reach": 100, "status": "current"}]}}
M = {"workshop": {"persona_versions": [{"n": 1, "half": "first", "accounts": []}, {"n": 2, "half": "reel", "accounts": [{"profile_id": "ig_a", "from_day": "2026-11-20"}], "read": None, "arm": "all"}]}}
t = PRD.arm_tracker("M1", M, stamps=STAMPS, lineage=LIN, evidence=EV, today="2026-11-26", served={"A1": "B1"})
check("CR4 the repair Reel counts as cue-repaired", ((t or {}).get("by_look") or {}).get("new", {}).get("repaired") == 1, t)

base = {"changes": [{"family": "us_cue", "action": "add", "label": "flag", "prompt": "a small American flag"}], "picks": {}}
p0 = UF._skill_swap_prompt_m1(dict(base), [])
p1 = UF._skill_swap_prompt_m1(dict(base, cue_repair={"kind": "cue"}), [])
check("CR5 an ordinary Reel keeps today's wording", "without pulling focus" in p0, p0)
check("CR5 a repair Reel: cues clearly visible in the existing background", "clearly visible" in p1 and "existing background" in p1 and "without pulling focus" not in p1, p1)

check("CR6 recipe on: full = outfit + obvious cues (no background swap)", UF.repair_route({"size": "full"}, True) == "outfit_cues")
check("CR6 recipe on: one part background = cue repair", UF.repair_route({"size": "one_part", "family": "background"}, True) == "more_cues")
check("CR6 recipe on: one part outfit stays an outfit change", UF.repair_route({"size": "one_part", "family": "outfit"}, True) == "one_part")
check("CR6 recipe off: today's routes", UF.repair_route({"size": "full"}, False) == "full" and UF.repair_route({"size": "one_part", "family": "background"}, False) == "one_part")

inp = {"model": {"id": "M1", "name": "S", "workshop": {}}, "looks": {}, "squares": {"rows": []}, "accounts": [],
       "arm": {"version": 2, "by_look": {}, "repairs": REP, "repair_counts": {"running": 1, "waiting_cap": 2}}}
sh = MS.sheet_pure(inp, "Vincent")
check("CR7 the sheet's persona test carries running / waiting for the cap", (sh.get("persona_test") or {}).get("repairs") == {"running": 1, "waiting_cap": 2}, sh.get("persona_test"))
# CR8 (final review): a carrier Reel that never gets read (rejected, failed, redone) does not show "running" forever: after
# RELEASE_DAYS it counts as stalled (shown); nothing is launched again by itself (no extra spend)
c8 = PRD.repair_counts(REP, {"A1": "B1"}, read_ids=set(), at={"A1": "2026-11-10T00:00:00Z"}, today="2026-11-25")
check("CR8 an unread carrier older than 7 days = stalled, not running", c8 == {"running": 0, "waiting_cap": 2, "stalled": 1}, c8)
st8 = json.loads((TMP / "cue_repairs.json").read_text())
check("CR8 the claim records when the repair was carried", (st8.get("at") or {}).get("A1"), st8)
print("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
