"""Iteration war map (Vincent Nov 26, mockup warmap-iterate-v1 approved): the war map shows an iteration ONLY when a model's step is due
(pmf_ladder persona_ask: the POS gate failed -> change her Reel look), and where she would move: look groups of girls with her build
(fixed), better than her current look on what a Reel there is worth; worse ones greyed; a wild card only when enough same-build looks exist.
Vincent only (Elle gets no positioning numbers). Preview shows it before it is due, marked as a preview.
Usage: python tests/test_iterate_view_mm6.py"""
import json, os, sys, tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="iv-"))
os.environ["MARKET_SPACE_STATE_DIR"] = str(TMP)
os.environ["FINGERPRINTS_STATE_DIR"] = str(TMP)   # ap1128 6.3: the look reads for the fixed-trait guard
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


try:
    import iterate_view as IV  # noqa: E402
except ImportError as exc:
    print("FAIL I0 core/iterate_view.py exists", repr(exc))
    sys.exit(1)

NOW = datetime(2026, 11, 26, 12, tzinfo=timezone.utc)
iso = lambda d: (NOW - timedelta(days=d)).isoformat().replace("+00:00", "Z")
looks = {"ML10": {"level": "fine", "status": "live", "name": "Dark brown · Long hair · Slim · Casual", "members": ["ann", "bea"]},
         "ML6": {"level": "fine", "status": "live", "name": "Black · Shoulder-length hair · Slim · Casual", "members": ["cat", "dee"]},
         "ML12": {"level": "fine", "status": "live", "name": "Black · Long hair · Slim · Dressy", "members": ["eve"]},
         "ML13": {"level": "fine", "status": "live", "name": "Black · Long hair · Curvy · Dressy", "members": ["fay"]}}
(TMP / "market_space.json").write_text(json.dumps({"look": {"groups": looks}, "reel": {"groups": {}}, "creator": {"groups": {}}}))
reels = {}
def add(code, h, views, days):
    reels[code] = {"creator": h, "views": views, "posted_at": iso(days), "x": 1}
for i in range(6): add(f"a{i}", "ann", 40000, 5 + i)          # her look: 40k median
for i in range(6): add(f"c{i}", "cat", 120000, 5 + i)         # better, same build
for i in range(4): add(f"cp{i}", "cat", 30000, 35 + i)        # prior window -> growth
for i in range(6): add(f"e{i}", "eve", 5000, 5 + i)           # worse, same build
for i in range(6): add(f"f{i}", "fay", 900000, 5 + i)         # other build: never offered
(TMP / "sourcing.json").write_text(json.dumps({"reels": reels, "handles": []}))
(TMP / "model_looks.json").write_text(json.dumps({"models": {"M1": {"codes": {"face": "soft", "build": "slim", "chest": "large",
                                                                           "hair_colour": "light_brown", "hair_length": "long"}}},
                                                  "fixed": {"M1": {"ethnic": "white", "age": "early_20s"}}}))
# ap1128 6.3: the girls' look reads, so the guard can compare every fixed trait (face, build, chest, ethnic look, age band)
import looks as LK  # noqa: E402
_p = lambda **top: {d: {v: (0.9 if v == top.get(d) else 0.1 / (len(vs) - 1)) for v in vs} for d, vs in LK.DIMS.items()}  # noqa: E731
_same = dict(face="soft", chest="large", ethnic="white", age="early_20s")
_build = {"ann": "slim", "bea": "slim", "cat": "slim", "dee": "slim", "eve": "slim", "fay": "curvy"}
(TMP / "fingerprints").mkdir(exist_ok=True)
(TMP / "fingerprints" / "looks.json").write_text(json.dumps({"reels": {c: {"look": _p(**_same, build=_build[r["creator"]])} for c, r in reels.items()}}))
# ap1128 P: since ap1128 N the reader never names chest ("unclear", NOT_READABLE); chest comes from Vincent's label (look_labels.json)
_labels = lambda chest: {h: {"chest": chest.get(h, "large"), "by": "test"} for h in _build}  # noqa: E731
(TMP / "look_labels.json").write_text(json.dumps(_labels({})))
(TMP / "conquest.json").write_text(json.dumps({"basis": {"net_per_1m_views_traced": 4000.0, "median_views_per_reel": 144}}))

due = {"id": "M1", "name": "Scarlett", "persona_ask": {"kind": "persona", "half": "reel", "model": "M1"},
       "fit": {"here": "pos", "gates": [{"key": "pos", "state": "here"}, {"key": "profile", "state": "locked"}, {"key": "desire", "state": "locked"}]}}
not_due = dict(due, persona_ask=None)
IV.NOW_HOOK = lambda: NOW

IV.LADDER_HOOK = lambda: [not_due]
r = IV.view("Vincent", {})
check("I1 nothing shows when no step is due", r["models"] == [], r)

IV.LADDER_HOOK = lambda: [due]
r = IV.view("Vincent", {}); m = r["models"][0]
check("I2 a due Reel-look step shows: variable outfit + hair, face/body/desire held", m["variable"] == "outfit + hair" and {"Face", "Body", "Desire"} <= set(m["held"]), m)
check("I3 her current look = same build + closest hair", m["her"]["look"].startswith("Dark brown") and "Slim" in m["her"]["look"], m["her"])
names = [o["look"] for o in m["moves"]]
check("I4 moves are same build and better than now", names == ["Black · Shoulder-length hair · Slim · Casual"], names)
check("I5 a worse same-build look is greyed, not offered", [o["look"] for o in m["worse"]] == ["Black · Long hair · Slim · Dressy"], m["worse"])
check("I6 another build is never offered (only grey context)", all("Curvy" not in o["look"] for o in m["moves"] + m["worse"]), m)
mv = m["moves"][0]
check("I7 a Reel there = median views x our $ per 1M (120k x 4000 = 480)", abs(mv["usd_reel"] - 480) < 0.01 and abs(m["her"]["usd_reel"] - 160) < 0.01, (mv, m["her"]))
check("I8 growth = last 30 days vs the 30 before (720k vs 120k = +500%)", abs(mv["growth"] - 5.0) < 0.01, mv)
check("I9 her own look has no prior Reels -> growth None (not 0)", m["her"]["growth"] is None, m["her"])
check("I10 wild card says 'not enough looks yet' when fewer than 3 same-build options", "not enough looks yet" in (m["wild"] or {}).get("why", ""), m["wild"])
check("I11 later steps are listed locked", [x["key"] for x in m["locked"]] == ["profile", "desire"], m["locked"])
r = IV.view("Elle", {})
check("I12 Elle gets nothing (no positioning numbers)", r.get("models") == [] and r.get("why"), r)
IV.LADDER_HOOK = lambda: [not_due]
r = IV.view("Vincent", {"preview": ["1"]})
check("I13 preview shows it before it is due, marked as a preview", r["models"] and r["models"][0]["preview"] is True, r)
# ap1128 6.3: a same-build look whose girls differ on another fixed trait (chest) is held out with the reason, never a move
(TMP / "fingerprints" / "looks.json").write_text(json.dumps({"reels": {c: {"look": _p(**dict(_same, chest="medium" if r["creator"] == "cat" else "large"),
                                                                                    build=_build[r["creator"]])} for c, r in reels.items()}}))
(TMP / "look_labels.json").write_text(json.dumps(_labels({"cat": "medium"})))   # ap1128 P: chest differs by her label, the only chest source
IV.LADDER_HOOK = lambda: [due]
m = IV.view("Vincent", {})["models"][0]
check("I14 a same-build look that differs on chest is held out (never a move), with why",
      m["moves"] == [] and any(h["id"] == "ML6" and "chest" in " ".join(h["why"]) for h in m["held_out"]), m.get("held_out"))
(TMP / "model_looks.json").write_text(json.dumps({"models": {"M1": {"codes": {"face": "soft", "build": "slim", "chest": "large",
                                                                           "hair_colour": "light_brown", "hair_length": "long"}}}}))
m = IV.view("Vincent", {})["models"][0]
check("I15 her ethnic look / age band not on record -> no move is offered (never assumed)", m["moves"] == [], m["moves"])
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
