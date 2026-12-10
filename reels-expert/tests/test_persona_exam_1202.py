"""posmap-1202 C-PS03 (Vincent Dec 2: "The latest one i set tecently"; Nov 26 plan Task 13): the exam for the open persona map.
His September groups (state/positioning_gold.json "creators", codes like E1a in "notes") are the answer key. The new grouping is
scored PAIRWISE (are creators he put together put together, and the ones he kept apart kept apart), per field, with the count
beside every rate. Bar 80% on BOTH sides of every gated field; a grouping that puts everyone together (or nobody) must fail.
Bot writes (request ids market-, gold-, grok-; decision A34) are never part of the key.
Usage: .venv/bin/python tests/test_persona_exam_1202.py"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


try:
    import persona_exam as PE  # noqa: E402
except ImportError as exc:
    print("FAIL E0 core/persona_exam.py exists", repr(exc))
    sys.exit(1)

GOLD = {
    "creators": {
        "a1": {"persona": "everyday", "notes": "Sept position group E1a"},
        "a2": {"persona": "everyday", "notes": "Sept position group E1a"},
        "a3": {"persona": "everyday", "notes": "Sept position group E1b"},
        "b1": {"persona": "everyday", "notes": "Sept position group E2a"},
        "b2": {"persona": "everyday", "notes": "Sept position group E2c"},
        "g1": {"persona": "glamour", "notes": "Sept position group G3"},
        "g2": {"persona": "glamour", "notes": "Sept position group G3"},
        "bot": {"persona": "glamour", "notes": "Sept position group G3", "by": "mcp:Vincent", "request_id": "gold-2026-11-bot-1"},
        "nocode": {"persona": "everyday", "notes": ""},
    },
    "unmapped": [{"handle": "@c1", "persona_label_sheet": "College-coded lifestyle"}],
    "reads": {"2026-11": {"a1": {"persona": "glamour", "by": "mcp:Vincent", "request_id": "gold-2026-11-a1-1"}}},
}

key = PE.load_key(GOLD)
check("E1 a bot-signed row (request id gold-/market-/grok-) is never in the key (A34)", "bot" not in key, sorted(key))
check("E1b the monthly bot reads never change a key row", key["a1"]["family"] == "E", key.get("a1"))
check("E2 family = letter, group = letter + number, sub = full code",
      (key["a1"]["family"], key["a1"]["group"], key["a1"]["sub"]) == ("E", "E1", "E1a"), key.get("a1"))
check("E2b a row without a Sept code is not in the key", "nocode" not in key, sorted(key))
check("E2c an unmapped row enters only with a code given from the same Sept doc", "c1" not in key, sorted(key))
key2 = PE.load_key(GOLD, doc_codes={"c1": "C2"})
check("E2d unmapped + doc code -> in the key, marked from the doc", key2.get("c1", {}).get("group") == "C2" and
      key2["c1"].get("source") == "sept_doc", key2.get("c1"))

perfect = {h: {"family": r["family"], "group": r["group"]} for h, r in key.items()}
s = PE.pairs(key, perfect, "family", "family")
check("E3 a perfect grouping keeps 100% together and 100% apart", s["together"]["rate"] == 1.0 and s["apart"]["rate"] == 1.0, s)
one = {h: {"family": "X", "group": "X"} for h in key}
s = PE.pairs(key, one, "family", "family")
check("E3b everyone in one group: together 100%, apart 0%, FAILS (the always-pass trap)",
      s["together"]["rate"] == 1.0 and s["apart"]["rate"] == 0.0 and s["pass"] is False, s)
solo = {h: {"family": h, "group": h} for h in key}
s = PE.pairs(key, solo, "family", "family")
check("E4 everyone alone: together 0%, FAILS", s["together"]["rate"] == 0.0 and s["pass"] is False, s)

part = {h: v for h, v in perfect.items() if h != "g2"}
s = PE.pairs(key, part, "family", "family")
check("E5 a key creator the map has not read is left out and counted", s["creators"] == len(key) - 1 and s["missing"] == ["g2"], s)
check("E7 every rate carries its count (n and kept)", all(k in s["together"] for k in ("n", "kept", "rate")) and
      all(k in s["apart"] for k in ("n", "kept", "rate")), s)
s = PE.pairs(key, perfect, "group", "group", min_together=50)
check("E6 too few together-pairs -> no verdict (None) with the reason", s["pass"] is None and "too few" in s["why"], s)

ra = {"a1": {"family": "F1"}, "a2": {"family": "F1"}, "b1": {"family": "F2"}}
rb = {"a1": {"family": "Z9"}, "a2": {"family": "Z9"}, "b1": {"family": "Q"}}
r = PE.repeat(ra, rb, "family")
check("E8 two runs with the same split but different ids agree 100% (ids never matter)", r["rate"] == 1.0 and r["n"] == 3, r)
rc = {"a1": {"family": "Z9"}, "a2": {"family": "Q"}, "b1": {"family": "Q"}}
r = PE.repeat(ra, rc, "family")
check("E8b a changed split lowers repeatability (1 of 3 pairs same)", r["kept"] == 1 and r["n"] == 3, r)

ex = PE.score(key, perfect, min_together=1)
check("E9 the exam passes only when every gated field passes", ex["pass"] is True and set(ex["fields"]) >= {"family", "group"}, ex)
mixed = {h: {"family": key[h]["family"], "group": "X"} for h in key}
ex = PE.score(key, mixed, min_together=1)
check("E9b one failing field fails the exam and is named", ex["pass"] is False and "group" in ex["failing"], ex)
check("E10 face/body fields with no key are reported as not scored, never as passed",
      ex["not_scored"].get("look_family", "").startswith("no answer key"), ex.get("not_scored"))

notes = {"K1": {"kind": "disagree", "fields": ["icp"]}, "K2": {"kind": "agree", "fields": []}, "K3": {"kind": "disagree", "fields": ["positioning"]}}
af = PE.analyst_field(notes)
check("E11 the Analyst's notes feed the exam as their own field: agree n of N with the rate, gated at the bar",
      af["agree"] == 1 and af["n"] == 3 and af["pass"] is False and af["blocks_picks"] is False, af)
check("E11b no notes = no verdict (None), never a pass", PE.analyst_field({})["pass"] is None, PE.analyst_field({}))
mp = {"groups": {"MPF1": {"level": "family", "members": ["a1", "a2", "a3"]}, "MP1": {"level": "group", "members": ["a1", "a2", "a3"], "parent": "MPF1"}},
      "groups_pass2": {"MPF1": {"level": "family", "members": ["a1", "a2", "a3"]}, "MP1": {"level": "group", "members": ["a1", "a2"], "parent": "MPF1"},
                       "MP2": {"level": "group", "members": ["a3"], "parent": "MPF1"}},
      "sort_all": {"groups": {"S1": {"members": ["a1", "a2"], "family": "F"}, "S2": {"members": ["a3"], "family": "F"}}},
      "analyst_notes": notes}
full = PE.exam_from_map(key, mp, min_together=1)
check("E12 the exam record: the map of record, its repeat run, the all-at-once sort beside it, the Analyst field",
      set(full) >= {"map", "repeat", "sort_all", "analyst", "pass", "failing"} and full["repeat"]["group"]["n"] == 3, sorted(full))
check("E12b the record passes only when the map of record AND its second read pass (the sort and the Analyst never decide it)",
      full["pass"] is bool(full["map"]["pass"] and (full["map_pass2"] or {}).get("pass")), (full["pass"], full["failing"]))

# ------------------------------------------------------------------ doubt pass Dec 2: coverage, a bar per cluster, twice, stamp
part = {h: v for h, v in perfect.items() if h != "a2"}
s = PE.pairs(key, PE.with_solos(key, part, watched={"a1", "a2", "a3", "b1", "b2", "g1", "g2"}), "family", "family", min_together=1)
check("E13 a watched key creator with no usable read counts as alone (her together-pairs are NOT kept), never dropped",
      s["creators"] == len(key) and s["together"]["kept"] < s["together"]["n"], s)
big = {f"e{i}": {"family": "E", "group": "E1", "sub": "E1a"} for i in range(7)}
big.update({f"g{i}": {"family": "G", "group": "G3", "sub": "G3"} for i in range(3)})
ours_b = {h: {"family": ("X" if h.startswith("e") else h), "group": h} for h in big}
s = PE.pairs(big, ours_b, "family", "family", min_together=1)
check("E14 every Sept cluster with 3+ creators must clear the bar itself: all E together but G scattered FAILS",
      s["together"]["rate"] >= 0.8 and s["pass"] is False and "G" in s["why"], s)
mp2 = dict(mp, groups_pass2={"X": {"level": "family", "members": list(key)}, "Y": {"level": "group", "members": list(key)}})
mp2["groups"] = {"F": {"level": "family", "members": []}}
for h, r in key.items():
    mp2["groups"].setdefault("F" + r["family"], {"level": "family", "members": []})["members"].append(h)
    mp2["groups"].setdefault("G" + r["group"], {"level": "group", "members": []})["members"].append(h)
r2 = PE.exam_from_map(key, mp2, min_together=1)
check("E15 twice: the second read fails -> the exam fails and names it", r2["map"]["pass"] is True and r2["pass"] is False and
      any(f.startswith("pass2:") for f in r2["failing"]), r2["failing"])
import json as _j
import tempfile as _t
from pathlib import Path as _P
d = _P(_t.mkdtemp(prefix="pe-"))
PE.STATE = d
(d / "persona_map.json").write_text(_j.dumps({"groups": mp2["groups"]}))
(d / "persona_exam.json").write_text(_j.dumps({"pass": True, "min_together": PE.MIN_TOGETHER, "map_stamp": PE.map_stamp(mp2["groups"])}))
check("E16 passed(): true only for a passing record on THIS map", PE.passed() is True, PE.last())
(d / "persona_map.json").write_text(_j.dumps({"groups": dict(mp2["groups"], NEW={"level": "group", "members": ["zz"]})}))
check("E16b the map was rebuilt after the exam -> passed() is false (an old pass never outlives its map)", PE.passed() is False)
(d / "persona_exam.json").write_text(_j.dumps({"pass": True, "min_together": 1, "map_stamp": PE.map_stamp(mp2["groups"])}))
(d / "persona_map.json").write_text(_j.dumps({"groups": mp2["groups"]}))
check("E16c a pass scored on fewer pairs than the floor never counts", PE.passed() is False)

print()
print("FAILED: " + ", ".join(fails) if fails else "ALL OK")
sys.exit(1 if fails else 0)
