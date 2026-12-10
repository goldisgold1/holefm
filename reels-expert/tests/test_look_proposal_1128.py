"""ap1128 Task 6.3 (proposal): the sourcing machine proposes her next outfit + hair.
  - every look group is guarded on all five fixed traits (looks.guard); a group that differs, or cannot be read, is dropped with why
  - a look or persona version that failed for THIS model is never proposed again (our_proof looks / personas, per model)
  - a pick maps to USR look store ids (outfit, hair); no matching item = a request to the COO, never a silent skip
  - a NEW look is never applied: it is one owner card (two near options + one wild when 3+ pass, else "not enough looks yet"),
    pictures that resolve on disk, "Default: keep as is (hold)"
  - switching back to a look he ALREADY approved may be planned automatically only when the look scope is auto
  - nothing is written unless picks_look is on (missing = off) and the look scope is not manual; dry = never writes
Usage: python tests/test_look_proposal_1128.py"""
import json, os, sys, tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="lp-"))
os.environ["MARKET_SPACE_STATE_DIR"] = str(TMP)
os.environ["FINGERPRINTS_STATE_DIR"] = str(TMP)
os.environ["PROOF_FRAMES_ROOT"] = str(TMP / "competitors")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


import looks as LK  # noqa: E402
import iterate_view as IV  # noqa: E402

for fn in ("proposal", "run", "to_library"):
    check(f"P0 iterate_view.{fn} exists", hasattr(IV, fn))
if fails:
    print(f"{len(fails)} FAILED")
    sys.exit(1)

NOW = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)
iso = lambda d: (NOW - timedelta(days=d)).isoformat().replace("+00:00", "Z")  # noqa: E731
HERT = {"face": "soft", "build": "slim", "chest": "large", "ethnic": "white", "age": "early_20s"}
G = {  # id: (name, member, views, top-trait overrides)
    "ML1": ("White · Light brown · Long hair · Slim · Casual", "ann", 40000, {}),               # where she is now
    "ML2": ("White · Blonde · Long hair · Slim · Dressy", "bea", 150000, {}),                   # passes (2 lever changes)
    "ML3": ("White · Dark brown · Long hair · Slim · Casual", "cat", 120000, {}),                # passes (1 change)
    "ML10": ("White · Light brown · Long hair · Slim · Dressy", "jo", 110000, {}),              # passes (1 change)
    "ML11": ("White · Blonde · Shoulder-length hair · Slim · Gym", "kim", 200000, {}),         # passes (3 changes)
    "ML4": ("White · Blonde · Long hair · Slim · Casual", "dee", 300000, {"chest": "medium"}),   # dropped: chest
    "ML5": ("Latina · Black · Long hair · Slim · Casual", "eve", 300000, {"ethnic": "latina"}),  # dropped: ethnic
    "ML6": ("Red · Long hair · Slim · Casual", "fay", 300000, {"age": "30s_plus"}),             # dropped: age band differs (A39: unclear no longer drops)
    "ML7": ("White · Red · Long hair · Slim · Casual", "gia", 300000, {}),                      # dropped: failed look for M1
    "ML12": ("White · Black · Long hair · Slim · Casual", "lu", 300000, {}),                    # dropped: failed persona version
    "ML8": ("White · Black · Short hair · Slim · Casual", "hal", 5000, {}),                     # dropped: worth less than now
    "ML9": ("White · Blonde · Long hair · Curvy · Dressy", "ivy", 900000, {"build": "curvy"}),  # dropped: build
}
prof = lambda **top: {dim: {v: (0.9 if v == top.get(dim) else 0.1 / (len(vals) - 1)) for v in vals} for dim, vals in LK.DIMS.items()}  # noqa: E731


def setup(groups):
    reels, looks_rows = {}, {}
    for g, (name, h, views, over) in groups.items():
        p = IV._parts(name)
        for i in range(6):
            code = f"{h}{i}"
            reels[code] = {"creator": h, "views": views, "posted_at": iso(3 + i), "x": 2}
            looks_rows[code] = {"look": prof(**{**HERT, "hair_colour": p["colour"] or "black", "hair_length": p["length"] or "long",
                                                "outfit": (p["outfit"] or "casual").lower(), **over})}
            fr = TMP / "competitors" / h / "frames"
            fr.mkdir(parents=True, exist_ok=True)
            (fr / f"{code}_0.jpg").write_bytes(b"x" * 9500)
    (TMP / "market_space.json").write_text(json.dumps({"look": {"groups": {
        g: {"level": "fine", "status": "live", "name": n, "members": [h]} for g, (n, h, _v, _o) in groups.items()}}}))
    (TMP / "sourcing.json").write_text(json.dumps({"reels": reels, "handles": {}}))
    (TMP / "fingerprints").mkdir(exist_ok=True)
    (TMP / "fingerprints" / "looks.json").write_text(json.dumps({"reels": looks_rows}))


setup(G)
# fix1201 7 (Vincent Dec 1 2026): the reader never names chest (ap1128 N); a group's chest differs only by Vincent's label (look_labels),
# and an unreadable chest now passes the guard. ML4's girl carries his "medium" label.
(TMP / "look_labels.json").write_text(json.dumps({"dee": {"chest": "medium", "by": "Vincent"}}))
(TMP / "conquest.json").write_text(json.dumps({"basis": {"net_per_1m_views_traced": 4000.0}}))
(TMP / "model_looks.json").write_text(json.dumps({
    "models": {"M1": {"codes": {"persona": "everyday", "face": "soft", "build": "slim", "chest": "large",
                                "hair_colour": "light_brown", "hair_length": "long"}}},
    "fixed": {"M1": {"ethnic": "white", "age": "early_20s", "by": "Vincent"}}}))
(TMP / "our_proof.json").write_text(json.dumps({"models": {
    "M1": {"name": "Scarlett", "looks": {"ML7": {"tested": 1, "passed": 0, "failed": 1}},
           "personas": {"3": {"tested": 1, "passed": 0, "failed": 1}}},
    "M2": {"name": "Vivian", "looks": {"ML3": {"tested": 1, "passed": 0, "failed": 1}}}}}))   # Vivian's fail is not Scarlett's
VERS = [{"n": 1, "half": "first", "by": "Vincent", "fields": {"wardrobe": "LK-aaaaaaaaaa", "hair_ref": ""}},
        {"n": 2, "half": "reel", "by": "Vincent", "fields": {"wardrobe": "LK-bbbbbbbbbb", "hair_ref": ""}, "look_pick": {"group": "ML3"}},
        {"n": 3, "half": "reel", "by": "Vincent", "fields": {"wardrobe": "LK-cccccccccc", "hair_ref": ""}, "look_pick": {"group": "ML12"}}]
IV.MODELS_HOOK = lambda: {"M1": {"name": "Scarlett", "status": "live", "workshop": {"persona_versions": VERS}}}
LIB = {"LK-dress00001": {"id": "LK-dress00001", "family": "outfit", "status": "active", "tag": "Black satin mini dress", "description": "going-out dress"},
       "LK-tee0000001": {"id": "LK-tee0000001", "family": "outfit", "status": "active", "tag": "Gray jersey + white shorts", "description": "sneakers"},
       "LK-old0000001": {"id": "LK-old0000001", "family": "outfit", "status": "retired", "tag": "Gym leggings set", "description": ""}}
IV.LIB_HOOK = lambda: LIB
IV.NOW_HOOK = lambda: NOW
calls = []
IV.LOG_HOOK = lambda **k: calls.append(k) or {"problem": {"id": "p1", "key": k.get("key")}}
IV.SWITCH_HOOK = lambda name: False
IV.MODE_HOOK = lambda mid: "auto"

pr = IV.proposal("M1", dry=True)
drop = {d["id"]: " ".join(d["why"]) for d in pr["dropped"]}
check("P1 her stored fixed traits are shown (all five)", pr["her_fixed"] == HERT, pr["her_fixed"])
check("P2 chest differs -> dropped", "chest" in drop.get("ML4", ""), drop)
check("P3 ethnic look differs -> dropped", "ethnic" in drop.get("ML5", ""), drop)
check("P4 age band differs (a clear value) -> dropped", "age" in drop.get("ML6", ""), drop)
check("P5 build differs -> dropped", "build" in drop.get("ML9", ""), drop)
check("P6 a look that failed for her is never proposed again", "failed" in drop.get("ML7", ""), drop)
check("P7 the look of a persona version that failed for her is never proposed again", "failed" in drop.get("ML12", ""), drop)
check("P8 Vivian's fail is hers only: Scarlett may still get that look", "ML3" not in drop, drop)
check("P9 worse than her look now -> dropped (greyed, never offered)", "ML8" in drop, drop)
near = [o["id"] for o in pr["options"] if o["kind"] == "near"]
wild = [o["id"] for o in pr["options"] if o["kind"] == "wild"]
check("P10 two near options = fewest changes of outfit + hair", sorted(near) == ["ML10", "ML3"], pr["options"])
check("P11 one wild option when 3+ looks pass", len(wild) == 1 and wild[0] in ("ML2", "ML11"), pr["options"])
check("P12 every option keeps all five fixed traits (guard re-checked on the result)",
      all(LK.guard(HERT, o["fixed"]) == [] for o in pr["options"]), pr["options"])
o3 = next(o for o in pr["options"] if o["id"] == "ML3")
o10 = next(o for o in pr["options"] if o["id"] == "ML10")
check("P13 a casual pick maps to the casual outfit in the look store", o3["library"]["outfit"] == "LK-tee0000001", o3["library"])
check("P14 a dressy pick maps to the dress", o10["library"]["outfit"] == "LK-dress00001", o10["library"])
check("P15 hair unchanged = no hair item needed (not a request)", o10["library"]["hair"] is None and "hair" not in o10["library"]["missing"], o10)
check("P16 a hair change with no hairstyle picture in the store = a COO request, not a silent skip",
      "hair" in o3["library"]["missing"] and any(r["owner"] == "coo" and "hair" in r["title"].lower() for r in pr["requests"]), pr["requests"])
reqtxt = json.dumps(pr["requests"])
check("P17 COO requests carry no money or positioning numbers", "$" not in reqtxt and "%" not in reqtxt and "usd" not in reqtxt.lower(), reqtxt)
check("P18 a retired library item is never used", all("LK-old0000001" not in json.dumps(o["library"]) for o in pr["options"]))
card = pr["card"]
check("P19 one owner decision card: ceo, decision, Default keep as is (hold)",
      card["owner"] == "ceo" and card["kind"] == "decision" and "Default: keep as is (hold) by" in card["details"]
      and card["asks_for"][-1].lower().startswith("keep as is"), card)
check("P20 every option has pictures that resolve on disk", pr["pics_ok"] and all(o["pics"] for o in pr["options"]), pr["options"])
check("P21 the card says the face, body, ethnic look and age band stay hers", "stay" in card["details"].lower() and "age band" in card["details"].lower(), card["details"])
try:
    import needs_you as NY
    miss = NY.missing(dict(card, created_at="2026-11-28T12:00:00Z"))
    check("P22 the card is complete for the Decide step (needs_you.missing is empty)", miss == [], miss)
except Exception as exc:  # noqa: BLE001
    check("P22 needs_you importable", False, repr(exc))
check("P23 a dry pass writes nothing", calls == [])
check("P24 a new look is never applied: the action is a proposal", pr["action"] == "propose" and not pr.get("applied"), pr["action"])

r = IV.run("M1", dry=False)
check("P25 picks_look off (or missing) -> nothing written, says so", calls == [] and "picks_look" in r["why"], r)
IV.SWITCH_HOOK = lambda name: name == "picks_look"
IV.MODE_HOOK = lambda mid: "manual"
r = IV.run("M1", dry=False)
check("P26 look scope manual -> nothing written", calls == [] and "manual" in r["why"], r)
IV.MODE_HOOK = lambda mid: "auto"
r = IV.run("M1", dry=False)
cards = [c for c in calls if c["owner"] == "ceo"]
reqs = [c for c in calls if c["owner"] == "coo"]
check("P27 on + scope auto -> exactly one owner card and the COO requests", len(cards) == 1 and len(reqs) == len(pr["requests"]) and reqs, calls)
k1 = cards[0]["key"]
calls.clear()
IV.run("M1", dry=False)
check("P28 safe twice: the same options carry the same keys (problems.log merges by key)",
      [c["key"] for c in calls if c["owner"] == "ceo"] == [k1], calls)
calls.clear()
(TMP / "competitors" / "cat" / "frames" / "cat0_0.jpg").unlink()
for i in range(1, 6):
    (TMP / "competitors" / "cat" / "frames" / f"cat{i}_0.jpg").unlink()
r = IV.run("M1", dry=False)
check("P29 a picture that does not resolve -> no card (and says why)", not [c for c in calls if c["owner"] == "ceo"] and "picture" in r["why"], r)
calls.clear()

# swap back to a look he already approved (version 2 = ML3) only when the look scope is auto
IV.SWITCH_HOOK = lambda name: name == "picks_look"
sw = IV.proposal("M1", dry=True, current_version=3)
check("P30 scope auto + current version failed -> plan a swap to his approved version 2", (sw.get("swap") or {}).get("to_version") == 2, sw.get("swap"))
IV.MODE_HOOK = lambda mid: "shadow"
sw = IV.proposal("M1", dry=True, current_version=3)
check("P31 scope shadow -> no swap planned", not sw.get("swap"), sw.get("swap"))

# not enough looks for a wild option
setup({k: G[k] for k in ("ML1", "ML3", "ML10", "ML9")})
IV.MODE_HOOK = lambda mid: "auto"
pr2 = IV.proposal("M1", dry=True)
check("P32 fewer than 3 passing looks -> no wild option, 'not enough looks yet'",
      not [o for o in pr2["options"] if o["kind"] == "wild"] and "not enough looks yet" in pr2["wild_note"], pr2.get("wild_note"))
(TMP / "model_looks.json").write_text(json.dumps({"models": {"M1": {"codes": {"face": "soft", "build": "slim", "chest": "large"}}}}))
pr3 = IV.proposal("M1", dry=True)
check("P33 her ethnic look / age band not on record -> nothing passes, card not ready, says what is missing",
      pr3["options"] == [] and pr3["card"] is None and "not on record" in json.dumps(pr3["dropped"]), pr3)
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
