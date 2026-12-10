"""ap1129 FMT: format is the top level, a cluster sits inside one format (owner decision Nov 29). Temp state and stubs only.
Run: sudo -u admin env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python tests/test_format_level_1129.py"""
import importlib
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
TMP = tempfile.mkdtemp(prefix="fmt-")
os.environ["LABEL_CLUSTERS_STATE_DIR"] = TMP + "/lc"
os.environ["FORMAT_LEVEL_STATE_DIR"] = TMP + "/fl"
os.environ["UPBANK_STATE_DIR"] = TMP + "/ub"
os.makedirs(TMP + "/ub", exist_ok=True)
import label_clusters as LC  # noqa: E402
import verticals as _BG_VT  # noqa: E402
import upstream_switches as _BG_US  # noqa: E402
# BIRTHGATE Nov 30: this suite tests the duplicate / format / lane mechanics of a birth and was written before the Nov 30 bind
# (R-CLUSTER-BIRTH gate + 5 / 3 floor). It is pinned to the pre-bind mode here; the birth gate itself is proved in
# tests/test_verticals_1130 (V1-V15).
_BG_SAVED = (_BG_VT.MODE_HOOK, _BG_US.birth_bar, _BG_US.on)
_BG_VT.MODE_HOOK = lambda: None
_BG_US.birth_bar = lambda default: tuple(default)
import format_level as FL  # noqa: E402
import upstream_switches as US  # noqa: E402

bad = []


def ok(name, cond, extra=""):
    print(("OK   " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        bad.append(name)


D = lambda s, a: {"situation": s, "central_action": a}  # noqa: E731
NOW = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
# The real near-twins (DNA text as in the bank today): NC21 and NC24
NC21 = D("She is in a public or private space, dressed in or preparing a costume.",
         "She poses, reveals the costume, or asks the viewer to guess her identity to create a flirtatious or teasing interaction.")
NC24 = D("She is alone in a private space like a bedroom or hotel room preparing for an outing or event.",
         "She performs a quick transition, adjustment, or reveal of her outfit to show off her body and style to the camera.")
GOODNIGHT = D("In bed at night, lying facing the camera", "Says goodnight and tells the viewer to go to sleep, as if lying next to him")
GYM = D("gym floor between sets", "asks the viewer which exercise she should do next")


def lab(fmt, guess="new", fits=(), key=None, dna=None):
    out = {"v": 3, "format": fmt, "cluster_guess": guess, "cluster_fits": list(fits)}
    if key:
        out["new_pattern"] = {"key": key, "name": key.replace("_", " "), **(dna or {})}
    return out


def fit(cid, f=40, matched=("central_action",)):
    return {"id": cid, "fit": f, "matched": list(matched)}


# ---------------------------------------------------------------- 1 closed list
ok("F1 the closed list is exactly talking / skit / mirror / dance", [r["key"] for r in FL.table()] == ["talking", "skit", "mirror", "dance"])
ok("F1 reader labels map: talking_to_camera -> talking, pov_skit + couple_skit -> skit, mirror, dance_trend -> dance",
   [FL.assign(x) for x in ("talking_to_camera", "pov_skit", "couple_skit", "mirror", "dance_trend")] == ["talking", "skit", "skit", "mirror", "dance"])
ok("F1 an unknown format is refused: lands in does-not-fit", FL.assign("hair_flip_trend") == FL.DOES_NOT_FIT)
ok("F1 car (a place) and other land in does-not-fit, never guessed", FL.assign("car") == FL.DOES_NOT_FIT and FL.assign("other") == FL.DOES_NOT_FIT)
ok("F1 a proposed format is not in the closed list (only the owner adds one)", FL.assign("pose") == FL.DOES_NOT_FIT and FL.assign("outfit") == FL.DOES_NOT_FIT)
n0 = len(FL.FORMATS)
FL.assign("brand_new"); FL.format_of_codes(["x"], {"x": lab("brand_new")})
ok("F1 assigning never adds a format", len(FL.FORMATS) == n0)

# ---------------------------------------------------------------- 2 route per format
ok("F2 routes: talking + skit skill_possible, mirror + dance copy_only",
   [FL.route_of(k) for k in ("talking", "skit", "mirror", "dance")] == ["skill_possible", "skill_possible", "copy_only", "copy_only"])
ok("F2 does-not-fit and unknown names have no route", FL.route_of(FL.DOES_NOT_FIT) is None and FL.route_of("zzz") is None)
ok("F2 every proposed format carries a route from the three", all(v["route"] in FL.ROUTES for v in FL.PROPOSED.values()))

# ---------------------------------------------------------------- 3 cluster format + splits
L = {"a1": lab("talking_to_camera", "C5"), "a2": lab("talking_to_camera", "C5"), "a3": lab("car", "C5"),
     "s1": lab("pov_skit", "C3"), "s2": lab("talking_to_camera", "C3"), "s3": lab("other", "C3"), "s4": lab("mirror", "C3")}
f5, f3 = FL.format_of_cluster("C5", L, {}), FL.format_of_cluster("C3", L, {})
ok("F3 a cluster's format = the majority of its labelled Reels", f5["format"] == "talking" and not f5["split"], json.dumps(f5))
ok("F3 a cluster split across formats is flagged (suspect)", f3["split"] and FL.match_format(f3) == FL.DOES_NOT_FIT, json.dumps(f3))
ok("F3 merged ids count for the survivor", FL.format_of_cluster("C5", {**L, "m1": lab("talking_to_camera", "C7")},
                                                                {"merged": {"C7": {"into": "C5"}}})["n"] == 4)

# ---------------------------------------------------------------- 4 the merge bar (pure)
BANK = [{"id": "NC21", "dna": NC21}, {"id": "NC9", "dna": GOODNIGHT}]
BF = {"NC21": {"format": "mirror", "split": False}, "NC9": {"format": "talking", "split": False}}
# candidate = NC24's bit: 4 mirror Reels, 3 of them fit NC21 at 40 with the central action matched (as the real NC24 Reels do)
LT = {f"t{i}": lab("mirror", fits=[fit("NC21")] if i < 3 else [], key="outfit_reveal", dna=NC24) for i in range(4)}
cand = {"key": "outfit_reveal", "dna": NC24, "codes": list(LT)}
old = LC.dup_check_pure(cand, BANK, [LT[c]["cluster_fits"] for c in LT])
new = FL.dup_check(cand, BANK, LT, BF)
ok("F4 twin pair in one format: today's 0.5 word bar misses it", old["dup_of"] is None, old["why"])
ok("F4 ... the new bar catches it (same format, the same bit)", new["dup_of"] == "NC21", json.dumps(new))
LD = {k: {**v, "format": "talking_to_camera"} for k, v in LT.items()}
newd = FL.dup_check({**cand, "codes": list(LD)}, BANK, LD, BF)
ok("F4 different format is never a duplicate (same DNA, same fits, other format)", newd["dup_of"] is None and newd["twin_of"] is None, json.dumps(newd))
same_dna_other_fmt = FL.dup_check({"key": "x", "dna": NC21, "codes": list(LD)}, BANK, LD, BF)
ok("F4 ... even when today's bar would call it a duplicate (identical words)", same_dna_other_fmt["dup_of"] is None
   and LC.dup_check_pure({"key": "x", "dna": NC21, "codes": list(LD)}, BANK, [[]] * 4)["dup_of"] == "NC21", json.dumps(same_dna_other_fmt))
LG = {f"g{i}": lab("talking_to_camera", key="gym_q", dna=GYM) for i in range(4)}
diff = FL.dup_check({"key": "gym_q", "dna": GYM, "codes": list(LG)}, BANK, LG, BF)
ok("F4 a clearly different bit in the same format is NOT merged and not a twin", diff["dup_of"] is None and diff["twin_of"] is None, json.dumps(diff))
LY = {f"y{i}": lab("mirror", fits=[fit("NC21")] if i < 2 else [], key="half", dna=GYM) for i in range(6)}
grey = FL.dup_check({"key": "half", "dna": GYM, "codes": list(LY)}, BANK, LY, BF)
ok("F4 the grey band (2 of 6 Reels fit) is a possible twin, not a duplicate", grey["dup_of"] is None and grey["twin_of"] == "NC21", json.dumps(grey))
LU = {k: {**v, "format": "other"} for k, v in LT.items()}
unk = FL.dup_check({**cand, "codes": list(LU)}, BANK, LU, BF)
ok("F4 a group with no format gets no new automatic merge: a person looks", unk["dup_of"] is None and unk["twin_of"] == "NC21", json.dumps(unk))
ok("F4 merged-away bank rows are never matched", FL.dup_check(cand, [{"id": "NC21", "dna": NC21, "state": "merged"}], LT, BF)["dup_of"] is None)
ok("F4 place words are stripped, wardrobe words read as one", FL.bit_words("in her bedroom she reveals her costume") ==
   FL.bit_words("in the hotel room she reveals the outfit"))

# ---------------------------------------------------------------- 5 the birth path (label_clusters.run) behind the switch
calls = []


def setup(on):
    os.environ["LABEL_CLUSTERS_STATE_DIR"] = tempfile.mkdtemp(prefix="lc-")
    os.environ["FORMAT_LEVEL_STATE_DIR"] = tempfile.mkdtemp(prefix="fl-")
    importlib.reload(LC); importlib.reload(FL)
    calls.clear()
    LC.CONFIRM_HOOK = lambda prompt: calls.append(prompt) or {"same_as": "none", "name": "Outfit reveal", "dna": NC24, "guardrail": "x"}
    LC.CREATE_HOOK = lambda cid, c: calls.append(("create", cid))
    LC.SECOND_READ_HOOK = lambda key, c, a: {"same_as": "none"}
    LC.AUTO_ON_HOOK = lambda: True
    LC.FORMAT_ON_HOOK = (lambda: on) if on is not None else None


REELS = {f"t{i}": {"creator": f"h{i}"} for i in range(6)} | {f"y{i}": {"creator": f"h{i}"} for i in range(6)}
KNOWN = [{"id": "NC21", "name": "Costume reveal", "dna": NC21}]
LBANK = {"b1": lab("mirror", "NC21"), "b2": lab("mirror", "NC21"), "b3": lab("mirror", "NC21")}
LTW = {**LBANK, **{f"t{i}": lab("mirror", fits=[fit("NC21")] if i < 3 else [], key="outfit_reveal", dna=NC24) for i in range(4)}}
setup(False)
r_off = LC.run(labels=LTW, reels=REELS, known=list(KNOWN), now=NOW)
ok("F5 switch off: the twin is born as a new cluster (today's behaviour)", len(r_off["created"]) == 1
   and "possible_twin" not in r_off, json.dumps(r_off)[:300])
setup(True)
r_on = LC.run(labels=LTW, reels=REELS, known=list(KNOWN), now=NOW)
ok("F5 switch on: the twin is remembered as the bank cluster, nothing created, no paid check", r_on["created"] == []
   and [x["id"] for x in r_on["same_as"]] == ["NC21"] and not calls, json.dumps(r_on)[:300])
LGR = {**LBANK, **{f"y{i}": lab("mirror", fits=[fit("NC21")] if i < 2 else [], key="half_twin", dna=GYM) for i in range(6)}}
setup(True)
r_g = LC.run(labels=LGR, reels=REELS, known=list(KNOWN), now=NOW)
tw = FL.twins()["twins"]
ok("F6 grey band: goes to the person list, no cluster made, no paid check", r_g["created"] == [] and r_g.get("possible_twin")
   and "half_twin" in tw and not calls, json.dumps(r_g)[:300])
r_g2 = LC.run(labels=LGR, reels=REELS, known=list(KNOWN), now=NOW)
ok("F6 a second run waits for the person (one row, still nothing made)", len(FL.twins()["twins"]) == 1 and r_g2["created"] == [] and not calls)
FL.resolve_twin("half_twin", "none", by="Vincent", now=NOW)
r_g3 = LC.run(labels=LGR, reels=REELS, known=list(KNOWN), now=NOW)
ok("F6 a person says 'new': the normal checks go on (paid check, second read, rule)", any(isinstance(c, str) for c in calls)
   and len(r_g3["created"]) == 1, json.dumps(r_g3)[:300])
setup(True)
LC.run(labels=LGR, reels=REELS, known=list(KNOWN), now=NOW)
FL.resolve_twin("half_twin", "same", by="Vincent", now=NOW)
r_g4 = LC.run(labels=LGR, reels=REELS, known=list(KNOWN), now=NOW)
ok("F6 a person says 'same': remembered as its twin, by a person", [(x["id"], x["by"]) for x in r_g4["same_as"]] == [("NC21", "person_twin")]
   and not calls, json.dumps(r_g4)[:300])
try:
    FL.resolve_twin("half_twin", "none", by="")
    ok("F6 only a named person answers", False)
except ValueError:
    ok("F6 only a named person answers", True)
LDF = {**LBANK, **{f"t{i}": lab("talking_to_camera", fits=[fit("NC21", 70, ("situation", "central_action"))], key="costume_talk", dna=NC21)
                   for i in range(4)}}
setup(False)
d_off = LC.run(labels=LDF, reels=REELS, known=list(KNOWN), now=NOW)
setup(True)
d_on = LC.run(labels=LDF, reels=REELS, known=list(KNOWN), now=NOW)
ok("F7 different format in the birth path: today it is a duplicate, with the switch on it is checked as new",
   [x["id"] for x in d_off["same_as"]] == ["NC21"] and d_on["same_as"] == [] and calls, json.dumps(d_on)[:300])

# ---------------------------------------------------------------- 8 switch off = identical to today
os.environ["UPBANK_STATE_DIR"] = tempfile.mkdtemp(prefix="ub-")
importlib.reload(US)
ok("F8 the switch is absent = off", US.on("format_level") is False)
US.set_switch("format_level", True, by="test", why="test")
ok("F8 the switch can be set (repo pattern: state/upstream.json)", US.on("format_level") is True)
US.set_switch("format_level", False, by="test", why="test")
for name, labels in (("twin", LTW), ("grey", LGR), ("other format", LDF)):
    setup(None)          # no hook: the real switch (off)
    a = LC.run(labels=labels, reels=REELS, known=list(KNOWN), now=NOW)
    ca = list(calls)
    setup(False)
    b = LC.run(labels=labels, reels=REELS, known=list(KNOWN), now=NOW)
    ok(f"F8 switch off: run() output identical to the old path ({name})", json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)
       and len(ca) == len(calls))
ok("F8 switch off writes no twin list", not FL.TWINS.exists())

# ---------------------------------------------------------------- 9 the dry-run bank report: protections
import cluster_bank as CB  # noqa: E402
ok("F9 a main-posting cluster is never a merge source", FL._merge_survivor("NC25", "C5", {"C5"}, {"NC25": 99, "C5": 1})[:2] == ("C5", "NC25"))
ok("F9 two main-posting clusters are never merged", FL._merge_survivor("C2", "C5", {"C2", "C5"}, {})[0] is None)
camps = [{"strategy_cluster": "NC21", "failed": True}, {"strategy_cluster": "NC24", "ofm_stage": "stage_a"}]
eff = FL.merge_effect("NC21", "NC24", "NC21", "NC24", {"discovered": {"NC21": {}, "NC24": {}}, "merged": {}, "archived": {}},
                      {"camps": camps, "accounts": [], "hold": {}, "recs": {}, "reels": {}, "supply": {}, "picks": {}}, set(), NOW)
ok("F9 a merge that joins a failed cluster with a running one is flagged", any("FAILED" in f for f in eff["flags"]), json.dumps(eff)[:300])
st0 = {"discovered": {"NC21": {"dna": NC21, "examples": [{"code": "b1"}]}, "NC24": {"dna": NC24, "examples": [{"code": "t0"}]}},
       "merged": {}, "archived": {}}
snap = json.dumps(st0, sort_keys=True)
FL.pair_report(st0, {**LTW}, None, {})
ok("F9 the report writes nothing (the cluster file it was given is unchanged)", json.dumps(st0, sort_keys=True) == snap)

# ---------------------------------------------------------------- 10 free sort
ok("F10 free sort: an outfit change is outfit, a walk away is walk, a song with no words and two captions is captions",
   FL.free_sort({"new_pattern": {"name": "costume transition"}}) == "outfit"
   and FL.free_sort({"new_pattern": {"central_action": "she walks away and looks back"}}) == "walk"
   and FL.free_sort({"sound_type": "trending_song", "transcript": "la la la la la la la la la la la la la", "facts": {"on_screen_text": ["a", "b"]},
                     "new_pattern": {"name": "x"}}) == "captions")
ok("F10 a car Reel is sorted by what she does, not the car", FL.free_sort({"new_pattern": {"name": "car seat pose", "central_action": "she poses in the car"}},
                                                                        drop_place=True) == "pose")

print("ALL PASS" if not bad else f"{len(bad)} FAILED: " + "; ".join(bad))
sys.exit(1 if bad else 0)
