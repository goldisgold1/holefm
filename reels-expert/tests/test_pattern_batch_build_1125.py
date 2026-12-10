"""upbank-1125 Task 2.1: the weekly Reader A batch files (core/pattern_batch.py). Stubs + temp dirs only.
 B1 only Reels at 3x+ from the last 7 days (plus routed / carry) are in; a dropped creator's Reels are out
 B2 61 readable Reels -> 2 parts, none over PART_CHARS
 B3 a fifth part's Reels are returned as rolled and head next week's list
 B4 the same week built twice writes the same files (fingerprint equal)
 B5 zero readable Reels -> no file, no wake, wait_labels = n, the label queue gets them first
 B6 card_text is under 7,800 characters with 40 patterns in the table (the table lives in the file, not the card)
 B7 the file has no model name, no money and no positioning text
 B8 an ordinary-views Reel whose label matches a watch pattern is in the batch as routed; one that matches nothing is not
 B9 pregroup puts two Reels with the same situation + central action under different pattern names in one group, no model call
 B10 a bank cluster with 36+ free sources gets no routed ordinary Reels (stock stop); one short on stock does
 B11 clean_facts keeps the open batch's Reels
Usage: python tests/test_pattern_batch_build_1125.py [core_dir]
"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
TMP = Path(tempfile.mkdtemp(prefix="pb-"))
os.environ["UPBANK_STATE_DIR"] = str(TMP)
os.environ["MT_STATE_DIR"] = str(TMP)
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


import pattern_batch as PB  # noqa: E402

NOW = datetime(2026, 11, 29, 15, 30, tzinfo=timezone.utc)   # Sunday 22:30 ICT
WEEK = PB.week_key(NOW)
CALLS = []


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def reel(code, creator, x, days_ago, views=1000):
    return {"code": code, "creator": creator, "views": views, "x": x, "posted_at": iso(NOW - timedelta(days=days_ago)), "duration": 12}


def label(guess="new", sit="she sits on the bed at night", act="she says goodnight to him on the phone", name="bed goodnight"):
    return {"v": 3, "format": "talking_to_camera", "hook": "direct_address", "cluster_guess": guess,
            "cluster_fits": [], "new_pattern": {"name": name, "key": name.replace(" ", "_"), "situation": sit, "central_action": act,
                                                 "payoff": "he feels chosen"},
            "facts": {"what_happened": "She lies in bed and talks to him.", "actions": ["lies down", "talks"], "on_screen_text": ["pov"],
                      "frames_seen": ["0.0s: bed"]}, "transcript": "goodnight babe", "positioning_cue": "girl next door POS-02 Scarlett"}


ST = {"discovered": {"NC30": {"id": "NC30", "name": "car_song", "live": False, "bank": {"state": "watch"},
                              "dna": {"situation": "she drives a car alone", "central_action": "she sings a love song loudly",
                                      "hook": "pov", "payoff": "he laughs"}},
                     "NC31": {"id": "NC31", "name": "dog_walk", "live": True,
                              "dna": {"situation": "she walks the dog in a park", "central_action": "she waves at the camera",
                                      "hook": "x", "payoff": "y"}}},
      "merged": {}, "archived": {}, "catalog_bank": {"C5": {"state": "bank"}}}
CATALOG = [{"id": "C5", "label": "Talking head", "dna": {"situation": "she sits facing the camera", "central_action": "she talks to him"}}]
HANDLES = {"a": {"handle": "a"}, "b": {"handle": "b"}, "gone": {"handle": "gone", "life": {"state": "dropped"}}}


def inputs(reels, labels, st=ST, supply=None):
    return {"src": {"handles": HANDLES, "reels": {r["code"]: r for r in reels}}, "labels": labels, "st": st, "catalog": CATALOG,
            "supply": supply or {"C5": {"usable": 109, "in_use": 0}}, "carry": None}


# ---- B1 + B8
reels = [reel("OUT1", "a", 4.0, 2), reel("OLD1", "a", 5.0, 9), reel("LOW1", "b", 0.8, 1), reel("DROP1", "gone", 6.0, 1),
         reel("ROUT1", "b", 0.9, 3), reel("NOM1", "b", 1.0, 3)]
labels = {c: label() for c in ("OUT1", "OLD1", "LOW1", "DROP1", "NOM1")}
labels["ROUT1"] = label(guess="NC30", sit="she drives a car alone", act="she sings a love song loudly", name="car sing")
try:
    rows = PB.week_reels(inputs(reels, labels)["src"], labels, NOW, carry=[], pats=PB.patterns(ST, CATALOG))
    got = {r["code"]: r["kind"] for r in rows}
except Exception as exc:  # noqa: BLE001
    got = {"error": repr(exc)}
check("B1 only 3x+ outliers of the last 7 days from creators still watched", "OUT1" in got and "OLD1" not in got and "LOW1" not in got
      and "DROP1" not in got, got)
check("B8 an ordinary Reel matching a watch pattern is routed, one matching nothing is not", got.get("ROUT1") == "routed" and "NOM1" not in got, got)

# ---- B10 stock stop for routed bank members
reels10 = [reel("C5A", "a", 0.9, 2), reel("C5B", "b", 0.9, 2)]
lab10 = {c: label(guess="C5") for c in ("C5A", "C5B")}
try:
    full = PB.week_reels(inputs(reels10, lab10)["src"], lab10, NOW, carry=[], pats=PB.patterns(ST, CATALOG, {"C5": {"usable": 109, "in_use": 0}}))
    short = PB.week_reels(inputs(reels10, lab10)["src"], lab10, NOW, carry=[], pats=PB.patterns(ST, CATALOG, {"C5": {"usable": 12, "in_use": 0}}))
    got10 = (len(full), len(short))
except Exception as exc:  # noqa: BLE001
    got10 = repr(exc)
check("B10 a bank cluster with 36+ free sources takes no routed ordinary Reels; one short on stock does", got10 == (0, 2), got10)

# ---- B9
g_reels = [{"code": "G1", "kind": "outlier"}, {"code": "G2", "kind": "outlier"}, {"code": "G3", "kind": "outlier"}]
g_labels = {"G1": label(name="bed goodnight"), "G2": label(name="sleepy phone call"),
            "G3": label(sit="she cooks pasta in a kitchen", act="she tastes the sauce and smiles", name="kitchen")}
import label_clusters as LC  # noqa: E402
LC.CONFIRM_HOOK = lambda prompt: CALLS.append(prompt) or {}
try:
    grp = PB.pregroup(g_reels, g_labels, PB.patterns(ST, CATALOG))
    together = next((g for g in grp if "G1" in g["codes"]), {})
    ok9 = "G2" in together.get("codes", []) and "G3" not in together.get("codes", [])
except Exception as exc:  # noqa: BLE001
    grp, ok9 = repr(exc), False
check("B9 same situation + central action under different names -> one group; no model call", ok9 and not CALLS, grp)

# ---- B2 + B4 + B7
many = [reel(f"R{i:03d}", "a" if i % 2 else "b", 3.5 + i / 100, 1 + (i % 5)) for i in range(61)]
many_lab = {r["code"]: label() for r in many}
try:
    out = PB.build(WEEK, now=NOW, inputs=inputs(many, many_lab))
    files = [TMP / "reel_facts" / p["file"] for p in out["parts"]]
    sizes = [len(f.read_text(encoding="utf-8")) for f in files]
    fp1 = [p["fingerprint"] for p in out["parts"]]
    out2 = PB.build(WEEK, now=NOW, inputs=inputs(many, many_lab))
    fp2 = [p["fingerprint"] for p in out2["parts"]]
    text = "\n".join(f.read_text(encoding="utf-8") for f in files)
except Exception as exc:  # noqa: BLE001
    out, sizes, fp1, fp2, text = {"error": repr(exc)}, [], [1], [2], ""
check("B2 61 readable Reels -> 2 parts, none over PART_CHARS", len(sizes) == 2 and max(sizes) <= PB.PART_CHARS, (len(sizes), sizes, out.get("parts") if isinstance(out, dict) else out))
check("B4 the same week built twice writes the same files", fp1 == fp2 and fp1, (fp1, fp2))
check("B7 no model name, money or positioning text in the file", text and "Scarlett" not in text and "POS-" not in text and "$" not in text
      and "positioning" not in text.lower(), [w for w in ("Scarlett", "POS-", "$", "positioning") if w.lower() in text.lower()])

# ---- B3 rolled
PB.PART_MAX = 5
try:
    wk3 = "2026-W40"
    now3 = datetime(2026, 10, 4, 15, 30, tzinfo=timezone.utc)
    r3 = [reel(f"S{i:02d}", "a", 9 - i / 10, 1) for i in range(22)]
    r3 = [dict(r, posted_at=iso(now3 - timedelta(days=1))) for r in r3]
    l3 = {r["code"]: label(sit=f"place {i} only", act=f"act {i} only", name=f"n{i}") for i, r in enumerate(r3)}
    o3 = PB.build(wk3, now=now3, inputs=inputs(r3, l3))
    rolled = o3.get("rolled") or []
    nxt = PB.week_reels(inputs(r3, l3)["src"], l3, now3 + timedelta(days=7), carry=PB.carry_for("2026-W41"), pats=PB.patterns(ST, CATALOG))
    head = [r["code"] for r in nxt][:len(rolled)]
    got3 = (len(o3.get("parts") or []), rolled, head)
except Exception as exc:  # noqa: BLE001
    got3 = repr(exc)
check("B3 a fifth part's Reels are rolled and head next week's list", isinstance(got3, tuple) and got3[0] == 4 and len(got3[1]) == 2
      and got3[2] == got3[1], got3)
PB.PART_MAX = 60

# ---- B5
none_lab = {}
try:
    pri = []
    PB._prioritise = lambda codes: pri.extend(codes)
    o5 = PB.build("2026-W30", now=datetime(2026, 7, 26, 15, 30, tzinfo=timezone.utc),
                  inputs=inputs([dict(reel("W1", "a", 5, 1), posted_at="2026-07-25T10:00:00Z"),
                                 dict(reel("W2", "b", 5, 1), posted_at="2026-07-25T10:00:00Z")], none_lab))
    got5 = (o5.get("parts"), o5.get("wait_labels"), sorted(pri), sorted(p.name for p in (TMP / "reel_facts").glob("batch-2026-W30*")))
except Exception as exc:  # noqa: BLE001
    got5 = repr(exc)
check("B5 nothing readable -> no file, wait_labels = 2, both sent to the label queue first", got5 == ([], 2, ["W1", "W2"], []), got5)

# ---- B6
pats40 = {f"NC{100 + i}": {"id": f"NC{100 + i}", "name": f"pattern_{i}", "live": False, "bank": {"state": "watch"},
                           "dna": {"situation": f"situation number {i} " * 6, "central_action": f"action number {i} " * 6,
                                   "hook": "h " * 30, "payoff": "p " * 30}} for i in range(40)}
st6 = {"discovered": pats40, "merged": {}, "archived": {}}
try:
    o6 = PB.build("2026-W20", now=datetime(2026, 5, 17, 15, 30, tzinfo=timezone.utc),
                  inputs=inputs([dict(reel("Z1", "a", 5, 1), posted_at="2026-05-16T10:00:00Z")], {"Z1": label()}, st=st6))
    card = PB.card_text("2026-W20", 1)
    ftxt = (TMP / "reel_facts" / o6["parts"][0]["file"]).read_text(encoding="utf-8")
    ok6 = len(card) < 7800 and "#### ig:" not in card and "NC100" not in card and "NC139" not in card and "NC139" in ftxt and "batch-2026-W20-p1.md" in card and "pattern-2026-W20-p1" in card
    got6 = (len(card), "#### ig:" in card, "NC139" in card, "NC139" in ftxt)
except Exception as exc:  # noqa: BLE001
    ok6, got6 = False, repr(exc)
check("B6 card under 7,800 characters names the file + request id; the 40-pattern table is in the file only", ok6, got6)

# ---- B11
import reel_labels as RL  # noqa: E402
fd = TMP / "facts_clean"
fd.mkdir()
for n in ("R001.md", "R001-1.jpg", "GONE.md"):
    (fd / n).write_text("x")
try:
    RL.clean_facts(set(), out_dir=fd)
    left = sorted(p.name for p in fd.glob("*"))
except Exception as exc:  # noqa: BLE001
    left = repr(exc)
check("B11 clean_facts keeps the open batch's Reels (R001 is in this week's batch)", left == ["R001-1.jpg", "R001.md"], left)

print("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
