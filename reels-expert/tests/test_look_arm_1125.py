"""upbank-1125 Owner answer 5 (Vincent Nov 25): the new look is a TEST ARM on main-posting Reels, not a slot; no account roles.
 A1 switch look_arm on: main-posting Reels on an armed account alternate new look / current look (stamped per Reel)
 A2 Stage A Reels always wear the current look
 A3 ticked accounts only: an account Vincent did not tick keeps the current look
 A4 the same Reel (audit) asked twice gets the same stamp (once only)
 A5 switch off: nothing is chosen or stamped (today's per-account version stays)
 A6 the stamp carries cluster + look version (+ test / concept ids) so profile visits are read per Reel
 U1 a new look that lifts profile visits but drops US share FAILS ("good USR and PVR, not PVR alone")
 U2 USR holds (not worse than current, at/above the line) and PVR beats current -> passes
 U3 Reels under the USR line are left out of the PVR comparison
 U4 only clusters that ran in BOTH looks are compared (same cluster)
 U5 too few held Reels -> no verdict, progress n of need
 U6 (Owner answer 6) a persona-test Reel under 30% is excluded and listed for a CUE repair only (outfit + hair kept)
 U7 a cue-repaired Reel at 30%+ counts again
 U8 a version whose Reels keep missing 30% after the cue repair fails on USR, whatever its PVR
 W1 usr_frame applies the arm's look to the frame (_persona follows the per-Reel choice)
Usage: python tests/test_look_arm_1125.py [core_dir]
"""
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = Path(tempfile.mkdtemp(prefix="la-"))
os.environ["UPBANK_STATE_DIR"] = str(TMP)
os.environ["LOOK_STAMPS_FILE"] = str(TMP / "look_stamps.json")
(TMP / "upstream.json").write_text(json.dumps({"switches": {"look_arm": True}}))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
import persona_reads as PR  # noqa: E402
import upstream_switches as US  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


V1F = {"wardrobe": "LK-aaaaaa", "hair_ref": "LK-hhhhhh"}
V2F = {"wardrobe": "LK-bbbbbb", "hair_ref": "LK-hhhhhh"}
MODELS = {"models": {"M1": {"name": "Scarlett", "status": "live", "workshop": {"persona": V2F, "persona_versions": [
    {"n": 1, "half": "first", "fields": V1F, "accounts": [{"profile_id": "A"}, {"profile_id": "B"}]},
    {"n": 2, "half": "reel", "fields": V2F, "accounts": [{"profile_id": "A", "from_day": "2026-11-25"}], "arm": ["A"], "read": None}]}}},
    "accounts": {"A": {"model": "M1"}, "B": {"model": "M1"}}}


def au(i, pid="A", stage="production", cluster="C5"):
    return {"audit_id": f"UFA-{i}", "profile_id": pid, "stage": stage, "cluster": cluster, "test_id": "camp_1", "ec_id": f"EC{i}"}


arms = [PR.arm_for(au(i), models=MODELS)["arm"] for i in range(4)]
check("A1 main-posting Reels alternate new / current", arms == ["new", "current", "new", "current"], arms)
r = PR.arm_for(au(9, stage="stage_a"), models=MODELS)
check("A2 Stage A Reels wear the current look", r["arm"] == "current" and r["fields"]["wardrobe"] == "LK-aaaaaa", r)
r = PR.arm_for(au(10, pid="B"), models=MODELS)
check("A3 an account not ticked keeps the current look", r is None or r["arm"] == "current", r)
again = PR.arm_for(au(0), models=MODELS)
check("A4 the same Reel twice -> the same stamp", again["arm"] == "new" and len(json.loads((TMP / "look_stamps.json").read_text())["stamps"]) == 6,
      again)
st = json.loads((TMP / "look_stamps.json").read_text())["stamps"]["UFA-1"]
check("A6 the stamp carries cluster + look version + ids", st["cluster"] == "C5" and st["version"] == 1 and st["arm"] == "current"
      and st["ec_id"] == "EC1" and st["test_version"] == 2, st)
(TMP / "upstream.json").write_text(json.dumps({"switches": {"look_arm": False}}))
US.forget()
check("A5 switch off: nothing chosen or stamped", PR.arm_for(au(20), models=MODELS) is None
      and "UFA-20" not in json.loads((TMP / "look_stamps.json").read_text())["stamps"])


def reels(arm, n, us, pv, reach=1000, cluster="C5"):
    return [{"arm": arm, "cluster": cluster, "us_pct": us, "profile_visits": pv, "reach": reach} for _ in range(n)]


LINE = 30.0
v = PR.arm_verdict(reels("current", 6, 40, 15) + reels("new", 6, 31, 40), LINE, need=6)
check("U1 more visits but US share drops (40% -> 31%) -> FAIL", v["verdict"] == "fail" and "US share" in v["why"], v)
v = PR.arm_verdict(reels("current", 6, 40, 15) + reels("new", 6, 41, 30), LINE, need=6)
check("U2 USR holds and PVR beats current -> PASS", v["verdict"] == "pass", v)
v = PR.arm_verdict(reels("current", 6, 40, 15) + reels("new", 6, 36, 30), LINE, need=6)
check("U2b USR worse than current (36 < 40) -> FAIL even above the line", v["verdict"] == "fail", v)
mix = reels("current", 6, 40, 15) + reels("new", 6, 41, 20) + reels("new", 3, 10, 900)
v = PR.arm_verdict(mix, LINE, need=6)
check("U3 Reels under the line are left out of PVR", v["by_look"]["new"]["usr_held"] == 6 and v["by_look"]["new"]["reels"] == 9
      and v["by_look"]["new"]["pvr"] == 0.02, v["by_look"])
v = PR.arm_verdict(reels("current", 6, 40, 15) + reels("new", 6, 41, 30, cluster="C2"), LINE, need=6)
check("U4 different clusters only -> no comparison", v["verdict"] is None and "same cluster" in v["note"], v)
v = PR.arm_verdict(reels("current", 6, 40, 15) + reels("new", 3, 41, 30), LINE, need=6)
check("U5 too few held Reels -> no verdict, progress shown", v["verdict"] is None and v["progress"] == {"have": 3, "need": 6}, v)

r6 = reels("current", 6, 40, 15) + reels("new", 6, 41, 30) + [{"arm": "new", "cluster": "C5", "us_pct": 26, "profile_visits": 50, "reach": 1000,
                                                                "audit_id": "UFA-x"}]
v = PR.arm_verdict(r6, LINE, need=6)
check("U6 a Reel under 30% is excluded and needs a cue repair (outfit + hair kept)", v["by_look"]["new"]["excluded"] == 1
      and v["repairs"] == [{"audit_id": "UFA-x", "arm": "new", "cluster": "C5", "repair": "cue", "keeps": "outfit and hair"}], (v["by_look"]["new"], v.get("repairs")))
r7 = reels("current", 6, 40, 15) + reels("new", 5, 41, 30) + [{"arm": "new", "cluster": "C5", "us_pct": 33, "profile_visits": 30, "reach": 1000,
                                                                "cue_repaired": True}]
v = PR.arm_verdict(r7, LINE, need=6)
check("U7 a cue-repaired Reel at 30%+ counts", v["by_look"]["new"]["usr_held"] == 6 and v["by_look"]["new"]["repaired"] == 1 and v["verdict"] == "pass", v)
r8 = reels("current", 6, 40, 15) + reels("new", 6, 41, 60) + [{"arm": "new", "cluster": "C5", "us_pct": 27, "profile_visits": 90, "reach": 1000,
                                                                "cue_repaired": True} for _ in range(3)]
v = PR.arm_verdict(r8, LINE, need=6)
check("U8 Reels still under 30% after the cue repair -> the version fails on USR", v["verdict"] == "fail" and "after the cue repair" in v["why"]
      and v["by_look"]["new"]["repaired_missed"] == 3, v)
# W1 usr_frame follows the per-Reel choice
(TMP / "upstream.json").write_text(json.dumps({"switches": {"look_arm": True}}))
US.forget()
import usr_frame as UF  # noqa: E402
uf = TMP / "uf" / "state"
uf.mkdir(parents=True)
(uf / "models.json").write_text(json.dumps(MODELS))
UF.ROOT = TMP / "uf"
PR._models_live = lambda: MODELS
card = {"profile_id": "A", "stage": "production", "strategy_cluster": "C5"}
UF._arm(card, au(30))
ids1 = UF._wardrobe_ids(card)
card2 = {"profile_id": "A", "stage": "production", "strategy_cluster": "C5"}
UF._arm(card2, au(31))
ids2 = UF._wardrobe_ids(card2)
check("W1 consecutive main-posting frames get the two looks", sorted([ids1, ids2]) == [["LK-aaaaaa"], ["LK-bbbbbb"]], (ids1, ids2))
# T arm_tracker: stamps -> lineage (concept + test) -> per-Reel readings -> verdict + ETA (inputs injected)
ST = {"stamps": {f"UFA-{i}": {"profile_id": "A", "model": "M1", "cluster": "C5", "test_id": "camp_1", "ec_id": f"EC{i}", "stage_a": False,
                              "version": 2 if i % 2 == 0 else 1, "arm": "new" if i % 2 == 0 else "current", "test_version": 2,
                              "at": f"2026-11-{20 + i // 2:02d}T00:00:00Z"} for i in range(8)}}
LIN = [{"execution_concept_id": f"EC{i}", "test_id": "camp_1", "reel_url": f"https://www.instagram.com/reel/R{i}/"} for i in range(8)]
EVID = {f"R{i}": {"reel_url": f"https://www.instagram.com/reel/R{i}/", "readings": [{"us_pct": 35 if i != 6 else 20, "profile_visits": 10 + i,
                                                                                     "reach": 1000, "status": "current"}]} for i in range(7)}
trk = PR.arm_tracker("M1", MODELS["models"]["M1"], stamps=ST, lineage=LIN, evidence=EVID, today="2026-11-25", need=6)
check("T4 tracker counts Reels per look from the stamps", trk["by_look"]["new"]["reels"] == 4 and trk["by_look"]["current"]["reels"] == 4, trk)
check("T4b the 20% Reel is excluded and listed for a cue repair", trk["by_look"]["new"]["excluded"] == 1 and trk["repairs"][0]["audit_id"] == "UFA-6", trk)
check("T4c a Reel with no reading yet is waiting (not counted)", trk["waiting_reads"] == 1, trk.get("waiting_reads"))
check("T4d ETA from the stamp pace", (trk.get("eta") or {}).get("date") is not None and trk["version"] == 2, trk.get("eta"))
check("T4e Stage A stamps never enter the tracker", PR.arm_tracker("M1", MODELS["models"]["M1"], stamps={"stamps": {"X": dict(ST["stamps"]["UFA-0"], stage_a=True)}},
                                                                    lineage=LIN, evidence=EVID, today="2026-11-25")["by_look"]["new"]["reels"] == 0)
print("ALL OK" if not fails else f"{len(fails)} FAIL")
sys.exit(1 if fails else 0)
