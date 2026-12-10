"""ap1129 TW: both cluster writers run ONE duplicate check (format_level.birth_decision), one owner card per possible twin, his answer
consumed once, the unanswered default. Temp state and stubs only (no live file is written; cards go to a temp problems file).
Run: sudo -u admin env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python tests/test_format_twins_1129.py"""
import importlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
TMP = tempfile.mkdtemp(prefix="tw-")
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
import source_video_fit as SVF  # noqa: E402
import upstream_switches as US  # noqa: E402
import plain_names as PN  # noqa: E402
import needs_you as NY  # noqa: E402

LIVE = {p: (ROOT / "state" / p).read_bytes() if (ROOT / "state" / p).exists() else None
        for p in ("source_clusters.json", "label_clusters.json", "problems.json", "format_twins.json")}
bad = []


def ok(name, cond, extra=""):
    print(("OK   " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        bad.append(name)


D = lambda s, a: {"situation": s, "central_action": a}  # noqa: E731
NOW = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
NC21 = D("She is in a public or private space, dressed in or preparing a costume.",
         "She poses, reveals the costume, or asks the viewer to guess her identity to create a flirtatious or teasing interaction.")
NC24 = D("She is alone in a private space like a bedroom or hotel room preparing for an outing or event.",
         "She performs a quick transition, adjustment, or reveal of her outfit to show off her body and style to the camera.")
NC22 = D("She is alone at a social event, party, or dinner setting.", "She asks the viewer to rate her dress or appearance.")
GYM = D("gym floor between sets", "asks the viewer which exercise she should do next")
NAMES = {"NC21": "Costume reveal or tease", "NC22": "Outfit rating request"}
PN.names = lambda: dict(NAMES)   # hermetic plain names
KNOWN = [{"id": "NC21", "name": "Costume Reveal or Tease x Personal-Choice Meaning", "dna": NC21},
         {"id": "NC22", "name": "Outfit Rating Request x Viewer Validation", "dna": NC22}]


def lab(fmt, guess="new", fits=(), key=None, dna=None):
    out = {"v": 3, "format": fmt, "cluster_guess": guess, "cluster_fits": list(fits)}
    if key:
        out["new_pattern"] = {"key": key, "name": key.replace("_", " "), **(dna or {})}
    return out


def fit(cid, f=40, matched=("central_action",)):
    return {"id": cid, "fit": f, "matched": list(matched)}


LBANK = {"b1": lab("mirror", "NC21"), "b2": lab("mirror", "NC21"), "b3": lab("mirror", "NC21"),
         "r1": lab("talking_to_camera", "NC22"), "r2": lab("talking_to_camera", "NC22")}
REELS = {f"{p}{i}": {"creator": f"h{i}"} for p in "tyuda" for i in range(8)}
# auto twin (3 of 4 fit NC21, mirror) / grey lower half (2 of 6) / grey upper half (3 of 7) / other format (talking, fits 90)
LTW = {**LBANK, **{f"t{i}": lab("mirror", fits=[fit("NC21")] if i < 3 else [], key="outfit_reveal", dna=NC24) for i in range(4)}}
LGR = {**LBANK, **{f"y{i}": lab("mirror", fits=[fit("NC21")] if i < 2 else [], key="half_twin", dna=GYM) for i in range(6)}}
LGU = {**LBANK, **{f"u{i}": lab("mirror", fits=[fit("NC21")] if i < 3 else [], key="upper_twin", dna=GYM) for i in range(7)}}
LDF = {**LBANK, **{f"d{i}": lab("talking_to_camera", fits=[fit("NC21", 90, ("situation", "central_action"))], key="costume_talk", dna=NC21)
                   for i in range(4)}}
calls = []
BD = []


def setup(on):
    for k in ("LABEL_CLUSTERS_STATE_DIR", "FORMAT_LEVEL_STATE_DIR"):
        os.environ[k] = tempfile.mkdtemp(prefix=k[:5].lower() + "-", dir=TMP)
    importlib.reload(LC)
    importlib.reload(FL)
    calls.clear()
    BD.clear()
    LC.CONFIRM_HOOK = lambda prompt: calls.append(prompt) or {"same_as": "none", "name": "Outfit reveal", "dna": NC24, "guardrail": "x"}
    LC.CREATE_HOOK = lambda cid, c: calls.append(("create", cid))
    LC.SECOND_READ_HOOK = lambda key, c, a: {"same_as": "none"}
    LC.AUTO_ON_HOOK = lambda: True
    LC.FORMAT_ON_HOOK = (lambda: on) if on is not None else None
    FL.ON_HOOK = (lambda: on) if on is not None else None
    real = FL.birth_decision

    def spy(*a, **k):
        BD.append(k.get("meta", {}).get("origin"))
        return real(*a, **k)
    FL.birth_decision = spy


def lrun(labels, now=NOW, dry=False):
    return LC.run(labels=labels, reels=REELS, known=list(KNOWN), now=now, dry=dry)


def cards():
    PB = FL._pb()
    return [p for p in PB._read()["problems"] if str(p.get("key") or "").startswith("fmt-twin:")]


def answer(pid, text, author="Vincent"):
    FL._pb().update(pid, action="answer", by="owner (dashboard)", answer_text=text, author=author)


# ---------------------------------------------------------------- the Analyst's discover path, in a temp folder
BAR = US.birth_bar
US.birth_bar = lambda d: d    # the writers' own default bar (3 Reels, 2 creators) in this test


def svf_setup(mod, codes_key: dict, labels: dict):
    """codes_key: {pattern key: [codes]}; every code an Analyst read with no fit, its DNA, 2+ creators."""
    d = tempfile.mkdtemp(prefix="svf-", dir=TMP)
    mod.STORE, mod.QUEUE, mod.CLUSTERS = Path(d) / "store.json", Path(d) / "queue.json", Path(d) / "clusters.json"
    mod.CLUSTER_LOG, mod.LOCK = Path(d) / "clusters.log", Path(d) / ".lock"
    mod._board_note = lambda *a, **k: "card-x"
    mod.catalog_row = lambda *a, **k: None
    mod._flag_rejudge = lambda *a, **k: 0
    mod._format_inputs = lambda: (labels, list(KNOWN))
    recs, items = {}, []
    for key, codes in codes_key.items():
        dna = {"outfit_reveal_a": NC24, "half_twin_a": GYM, "costume_talk_a": NC21}.get(key, GYM)
        for i, c in enumerate(codes):
            recs[c] = {"reader": "grok-analyst", "status": "judged", "complete": True, "fits": {"C5": 30}, "judged_against": ["C5"],
                       "new_pattern": {"key": key, "label": key.replace("_", " "), "premise": "a premise"}, "dna": dict(dna),
                       "what_happened": "x"}
            items.append({"content_id": f"ig:{c}", "handle": f"h{i % 3}"})
    mod.STORE.write_text(json.dumps({"records": recs}))
    mod.QUEUE.write_text(json.dumps({"items": items}))
    mod.CLUSTERS.write_text(json.dumps({"discovered": {"NC21": {"id": "NC21", "key": "costume_reveal_tease", "name": "Costume reveal",
                                                                "live": True, "examples": [{"code": "b1"}]}}, "merged": {}, "archived": {}}))
    return d


def snap(mod):
    st = json.loads(mod.CLUSTERS.read_text())
    for c in st["discovered"].values():
        c.pop("created_at", None)
    log = re.sub(r"\d{4}-\d\d-\d\d[T ][\d:]+Z?", "", mod.CLUSTER_LOG.read_text()) if mod.CLUSTER_LOG.exists() else ""
    return json.dumps(st, sort_keys=True), log


A_TW = {"outfit_reveal_a": ["t0", "t1", "t2", "t3"]}
A_GR = {"half_twin_a": ["y0", "y1", "y2", "y3", "y4", "y5"]}
A_DF = {"costume_talk_a": ["d0", "d1", "d2", "d3"]}
q = lambda *a, **k: None  # noqa: E731

# ---------------------------------------------------------------- T1 both writers run the one check
setup(True)
lrun(LTW)
svf_setup(SVF, A_TW, LTW)
SVF.discover(log=q)
ok("T1 switch on: BOTH writers run format_level.birth_decision (labels + Analyst)", sorted(set(BD)) == ["analyst", "labels"], str(BD))
setup(False)
lrun(LTW)
svf_setup(SVF, A_TW, LTW)
SVF.discover(log=q)
ok("T1 switch off: neither writer runs it", BD == [], str(BD))

# ---------------------------------------------------------------- T2 the Analyst path: a duplicate is "same as", not a new row
setup(True)
svf_setup(SVF, A_TW, LTW)
m1 = SVF.discover(log=q)
st1, log1 = snap(SVF)
ok("T2 Analyst duplicate (same format, the same bit): no new cluster row", m1 == [] and list(json.loads(st1)["discovered"]) == ["NC21"], st1[:200])
ok("T2 ... recorded as 'same as' that cluster (one row, one log line, an alias like the merge-1113 join)",
   (FL.same_as_of("analyst:outfit_reveal_a") or {}).get("into") == "NC21" and log1.count("SAME pattern") == 1
   and "outfit_reveal_a" in json.loads(st1)["discovered"]["NC21"].get("aliases", []), log1)
m2 = SVF.discover(log=q)
ok("T2 a second run writes nothing more (no second log line, no row)", m2 == [] and snap(SVF)[1].count("SAME pattern") == 1)
setup(True)
svf_setup(SVF, A_TW, LTW)
md = SVF.discover(log=q, dry=True)
ok("T2 a dry run records nothing", md == [] and FL.same_as_of("analyst:outfit_reveal_a") is None and "SAME" not in snap(SVF)[1]
   and not FL.TWINS.exists())

# ---------------------------------------------------------------- T3 / T6 grey band: one card per twin, both writers, many runs
setup(True)
svf_setup(SVF, A_GR, LGR)
for _ in range(3):
    m = SVF.discover(log=q)
ok("T3 Analyst grey band: nothing made, the twin waits", m == [] and list(json.loads(snap(SVF)[0])["discovered"]) == ["NC21"]
   and "analyst:half_twin_a" in FL.twins()["twins"])
for _ in range(3):
    lrun(LGR)
cs = cards()
tws = FL.twins()["twins"]
ok("T6 one card per twin, never one per run (3 runs of each writer: 2 twins of the same bit = the same ask = ONE card, both point at it)",
   len(cs) == 1 and tws["half_twin"]["card_id"] == tws["analyst:half_twin_a"]["card_id"] == cs[0]["id"]
   and len(cs[0].get("also") or []) == 1, json.dumps([(c["key"], len(c.get("also") or [])) for c in cs]))
c0 = cs[0]
ok("T6 the card is complete for the Inbox (never sent back for a rewrite)", NY.missing(c0) == [], str(NY.missing(c0)))
ok("T6 plain words: both plain names, no cluster code in the title or the first lines", "Costume reveal or tease" in c0["title"]
   and not re.search(r"\b(NC\d+|C\d+)\b", c0["title"] + " " + NY.what_happened(c0)), c0["title"])
FL._NAME_MEMO["st"] = {"discovered": {"NC25": {"examples": [{"code": "Dc-VpK_NK_b"}]}}}
ok("T6 plain names never carry a code: a Reel code at the start of a name and the 'x <payoff>' half are dropped",
   FL.plain_cluster("NC25", {"NC25": "Dc VpK NK b bedroom ladies repeat after me advice"}, []) == "Bedroom ladies repeat after me advice"
   and FL.plain_cluster("NC22", {}, [{"id": "NC22", "name": "Outfit Rating Request x Viewer Validation"}]) == "Outfit Rating Request")
FL._NAME_MEMO.clear()
links = re.findall(r"instagram\.com/reel/(\w+)/", c0["details"])
ok("T6 two example Reels of each side", links[:2] == ["y0", "y1"] and len(links) == 4 and set(links[2:]) <= {"b1", "b2", "b3"}, str(links))
ok("T6 the three answers: same / new / it is this other one", [o.split(":")[0] for o in c0["asks_for"]] ==
   ["Same cluster", "New cluster", "Another cluster"] and c0["owner"] == "ceo" and c0["kind"] == "decision")
ok("T6 the card says what happens with no answer (lower half: it waits and comes back)", "comes back to you" in c0["details"])
import decision_type as DT  # noqa: E402
import inbox_hygiene as IH  # noqa: E402
ok("T6 it stays Vincent's (Type: positioning = on his list, so R-SMALL-SELF never hands it to the COS)",
   DT.infer(c0, "ceo")[0] == "brand" and DT.level(DT.infer(c0, "ceo")[0], "ceo")[0] == "high", str(DT.infer(c0, "ceo")))
dfl = IH.default_of(c0)
ok("T6 the hourly R-DEFAULT-RUNS closer reads 'keep it waiting' (closes it as it is, never hands it to a bot to carry out)",
   bool(dfl) and IH.STATUS_QUO.search(dfl["action"]) and not IH.SPENDS.search(dfl["action"]), str(dfl))
answer(c0["id"], "Same cluster: they join Costume reveal or tease")
lrun(LGR)
SVF.discover(log=q)
ok("T6 ... and his one answer settles both twins", FL.twin_answer("half_twin") == "NC21" and FL.twin_answer("analyst:half_twin_a") == "NC21")
setup(True)
lrun(LGR)
FL.TWINS.unlink()
lrun(LGR)
ok("T6 a lost twin row never makes a second card (the key is one problem forever)", len(cards()) == 1)

# ---------------------------------------------------------------- T7 his answer is consumed once
setup(True)
lrun(LGR)
pid = cards()[0]["id"]
answer(pid, "Same cluster: they join Costume reveal or tease", author="Elle")
lrun(LGR)
ok("T7 only the owner's own answer counts (an answer by someone else is not consumed)", FL.twin_answer("half_twin") is None)
setup(True)
lrun(LGR)
pid = cards()[0]["id"]
answer(pid, "Same cluster: they join Costume reveal or tease")
r = lrun(LGR)
ok("T7 'Same' on the card: read at the next run, the group is remembered as its twin, nothing made, no paid check",
   [(x["id"], x["by"]) for x in r["same_as"]] == [("NC21", "person_twin")] and not calls and r["twin_tick"]["answered"], json.dumps(r)[:300])
row = FL.twins()["twins"]["half_twin"]
P = FL._pb()
dd = P._read()
next(p for p in dd["problems"] if p["id"] == pid)["answer"]["text"] = "New cluster: a different bit"
P._write(dd)
FL.tick(known=KNOWN, now=NOW)
ok("T7 consumed once: a later change on the card changes nothing", FL.twins()["twins"]["half_twin"]["answer"] == "NC21"
   and FL.twins()["twins"]["half_twin"]["by"] == "Vincent (card)")
try:
    FL.resolve_twin("half_twin", "none", by="Vincent")
    ok("T7 an answered twin cannot be answered again", False)
except ValueError:
    ok("T7 an answered twin cannot be answered again", True)
setup(True)
lrun(LGR)
answer(cards()[0]["id"], "New cluster: a different bit, check it as new")
r = lrun(LGR)
ok("T7 'New' on the card: the normal checks go on (paid check, second read, rule)", any(isinstance(c, str) for c in calls)
   and len(r["created"]) == 1, json.dumps(r)[:300])
setup(True)
lrun(LGR)
answer(cards()[0]["id"], "Another cluster: write its name in the box — it is the outfit rating one")
r = lrun(LGR)
ok("T7 'Another cluster' + its plain name: remembered as that cluster", [x["id"] for x in r["same_as"]] == ["NC22"], json.dumps(r)[:300])
setup(True)
lrun(LGR)
answer(cards()[0]["id"], "Another cluster: write its name in the box — not sure")
r = lrun(LGR)
cs = cards()
ok("T7 an unclear answer: still waiting, ONE new card asks again", FL.twin_answer("half_twin") is None and r["created"] == []
   and len([c for c in cs if c["status"] == "open"]) == 1 and len(cs) == 2, [c["key"] for c in cs])
lrun(LGR)
ok("T7 ... and only one (the next run adds none)", len(cards()) == 2)
setup(True)
svf_setup(SVF, A_GR, LGR)
SVF.discover(log=q)
answer(cards()[0]["id"], "Same cluster: they join Costume reveal or tease")
SVF.discover(log=q)
ok("T7 Analyst path: 'Same' on the card -> recorded as the same, no row", (FL.same_as_of("analyst:half_twin_a") or {}).get("into") == "NC21"
   and list(json.loads(snap(SVF)[0])["discovered"]) == ["NC21"])
setup(True)
svf_setup(SVF, A_GR, LGR)
SVF.discover(log=q)
answer(cards()[0]["id"], "New cluster: a different bit, check it as new")
m = SVF.discover(log=q)
ok("T7 Analyst path: 'New' on the card -> born as today (its own create path)", len(m) == 1 and m[0]["id"] == "NC22")
setup(True)
lrun(LGR)
env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
cp = subprocess.run([sys.executable, "-m", "core.format_level", "twin-answer", "half_twin", "same", "--by", "Vincent"], cwd=str(ROOT),
                    env=env, capture_output=True, text=True, timeout=300)
ok("T7 the CLI stand-in answers once and closes the card", cp.returncode == 0 and FL.twin_answer("half_twin") == "NC21"
   and cards()[0]["status"] == "solved", (cp.stdout + cp.stderr)[-300:])
cp2 = subprocess.run([sys.executable, "-m", "core.format_level", "twin-answer", "half_twin", "new", "--by", "Vincent"], cwd=str(ROOT),
                     env=env, capture_output=True, text=True, timeout=300)
ok("T7 ... a second CLI answer is refused", cp2.returncode == 2 and FL.twin_answer("half_twin") == "NC21", cp2.stderr[-200:])

# ---------------------------------------------------------------- T8 the unanswered default
setup(True)
lrun(LGU)
pu = cards()[0]
ok("T8 upper half of the ask band (3 of 7 fit, same format): its card says the default is 'same'", FL.twins()["twins"]["upper_twin"]["upper"]
   and "count as Costume reveal or tease" in pu["details"])
r6 = lrun(LGU, now=NOW + timedelta(days=6))
ok("T8 before the wait (6 days): still waiting", r6["same_as"] == [] and FL.twin_answer("upper_twin") is None)
r8 = lrun(LGU, now=NOW + timedelta(days=8))
ok("T8 after 7 days unanswered, upper half: treated as 'same', no paid check, the card closed with the note",
   [(x["id"], x["by"]) for x in r8["same_as"]] == [("NC21", "twin_default")] and not calls and cards()[0]["status"] == "solved"
   and "default applied" in str(cards()[0].get("resolution_note")), json.dumps(r8)[:300])
setup(True)
lrun(LGR)
for dd_ in (8, 9, 15):
    r = lrun(LGR, now=NOW + timedelta(days=dd_))
cs = cards()
ok("T8 lower half: never decided by itself, re-raised (the open card bumped ONCE in two periods)", FL.twin_answer("half_twin") is None
   and r["created"] == [] and r["same_as"] == [] and len(cs) == 1 and cs[0].get("bumped_at")
   and sum(1 for h in cs[0]["history"] if h["action"] == "bump") == 1, json.dumps(cs[0].get("history"))[:300])
FL._pb().update(cs[0]["id"], action="solve", by="auto triage", note="closed without an answer")
r = lrun(LGR, now=NOW + timedelta(days=22))
cs = cards()
ok("T8 a card that left the list without an answer: ONE new card in the next period", len(cs) == 2
   and len([c for c in cs if c["status"] == "open"]) == 1 and FL.twin_answer("half_twin") is None, [c["key"] for c in cs])
setup(True)
LGU2 = {**LBANK, **{f"u{i}": lab("other", fits=[fit("NC21")] if i < 3 else [], key="upper_twin", dna=GYM) for i in range(7)}}
lrun(LGU2)
lrun(LGU2, now=NOW + timedelta(days=8))
ok("T8 a twin with no one format never gets the default (dup_check gives it no automatic merge)", FL.twin_answer("upper_twin") is None)

# ---------------------------------------------------------------- T9 never a new cluster from the grey band
setup(True)
svf_setup(SVF, A_GR, LGR)
made = []
for dd_ in range(0, 40, 3):
    made += lrun(LGR, now=NOW + timedelta(days=dd_))["created"]
    made += SVF.discover(log=q)
ok("T9 40 days of runs, nobody answers: no cluster is ever made from the grey band (both writers)", made == [] and not calls
   and list(json.loads(snap(SVF)[0])["discovered"]) == ["NC21"])
try:
    FL.resolve_twin("half_twin", "none", by="machine", default=True)
    ok("T9 the default can only ever be 'same'", False)
except ValueError:
    ok("T9 the default can only ever be 'same'", True)

# ---------------------------------------------------------------- T10 a different format never merges (both writers)
setup(True)
r = lrun(LDF)
svf_setup(SVF, A_DF, LDF)
m = SVF.discover(log=q)
ok("T10 different format, identical words and 90 fits: the label writer checks it as new", r["same_as"] == [] and calls, json.dumps(r)[:200])
ok("T10 ... and the Analyst writer births it (no 'same as')", len(m) == 1 and FL.same_as_of("analyst:costume_talk_a") is None)
setup(True)
ok("T10 a different format is never a twin either (no card)", FL.birth_decision("x", {"key": "x", "dna": NC21, "codes": [f"d{i}" for i in range(4)]},
                                                                                 KNOWN, LDF, FL.bank_formats(LDF, ["NC21", "NC22"], {}))["verdict"] == "new"
   and cards() == [])

# ---------------------------------------------------------------- T11 a tie is no one format (the NC9 replay)
ok("T11 a 1-1 tie (skit + talking) has no one format (was: the alphabet picked skit)",
   FL.match_format(FL.format_of_codes(["a", "b"], {"a": lab("pov_skit"), "b": lab("talking_to_camera")})) == FL.DOES_NOT_FIT)

# ---------------------------------------------------------------- T5 switch off = exactly today
setup(None)
os.environ["UPBANK_STATE_DIR"] = tempfile.mkdtemp(prefix="ub-", dir=TMP)
importlib.reload(US)
US.birth_bar = lambda d: d
OLD = os.environ.get("OLD_SVF") or str(ROOT / "core" / "source_video_fit.py.bak-ap1129TW")
if not Path(OLD).exists():
    ok("T5 switch off: the Analyst writer is byte-for-byte today's (old copy to compare with)", False, f"no {OLD}")
else:
    import importlib.machinery
    ldr = importlib.machinery.SourceFileLoader("svf_old", OLD)
    OLDM = importlib.util.module_from_spec(importlib.util.spec_from_loader("svf_old", ldr))
    ldr.exec_module(OLDM)
    for name, ck, labels in (("twin", A_TW, LTW), ("grey", A_GR, LGR), ("other format", A_DF, LDF)):
        svf_setup(SVF, ck, labels)
        a = SVF.discover(log=q)
        sa = snap(SVF)
        svf_setup(OLDM, ck, labels)
        b = OLDM.discover(log=q)
        sb = snap(OLDM)
        strip = lambda m: json.dumps([{k: v for k, v in x.items() if k != "created_at"} for x in m], sort_keys=True)  # noqa: E731
        ok(f"T5 switch off: the Analyst writer = today's code ({name}: same births, same cluster file, same log)",
           strip(a) == strip(b) and sa == sb, f"{strip(a)[:120]} / {strip(b)[:120]}")
ok("T5 switch off writes no twin list and no card", not FL.TWINS.exists() and cards() == [])

US.birth_bar = BAR
after = {p: (ROOT / "state" / p).read_bytes() if (ROOT / "state" / p).exists() else None for p in LIVE}
ok("T0 no live state file was written by this test (twins file absent as before; no twin card in the live problems)",
   after["format_twins.json"] == LIVE["format_twins.json"] and b"fmt-twin:" not in (after["problems.json"] or b""))
for p in ("source_clusters.json", "label_clusters.json"):   # live services may write these meanwhile: shown, not judged here
    print(f"INFO {p} {'unchanged' if after[p] == LIVE[p] else 'CHANGED during the run (check the md5 proof)'}")
print("ALL PASS" if not bad else f"{len(bad)} FAILED: " + "; ".join(bad))
sys.exit(1 if bad else 0)
