"""ap1128 G: the profile picker's GRID try follows R-GRID-TRY (filed Nov 28, binds 2026-11-29T23:00Z).
  - until R-GRID-TRY is in force (in the rule table's "rules"), the grid part answers the old way (creators to copy from) and
    grid_try_open() is False
  - live: a whole-grid try = one sentence (from what the winning creators' grids like her have in common; no clear story = no option),
    exactly 6 carousels as a set from carousel clusters proven for traffic, made in her current look (fewer than 6 = "no option: only
    N proven carousel formats fit", never padded), and a no-production side list (pins from posts that fit, redo highlight covers,
    clashing tiles in the top 5 rows to archive: a list only)
  - the try is recorded once (sentence, 6 picks, the version live before) and carries the day the whole set went live (live_from)
  - hold: while a grid try is open and not judged, the picker refuses a second grid try (and any other profile change);
    grid_try_open(model_id) tells the carousel planner so
  - Elle's item carries no positioning or money numbers and passes coo_hud.elle_strip unchanged
Usage: python tests/test_grid_try_ap1128G.py"""
import copy, json, os, re, sys, tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="g1128-"))
os.environ["MARKET_SPACE_STATE_DIR"] = str(TMP)
os.environ["FINGERPRINTS_STATE_DIR"] = str(TMP)
os.environ["PROOF_FRAMES_ROOT"] = str(TMP / "competitors")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={str(got)[:700]!r}"))
    if not ok:
        fails.append(name)


import looks as LK  # noqa: E402
import iterate_view as IV  # noqa: E402

for fn in ("grid_try_open", "grid_live_from", "mark_grid_live"):
    check(f"G0 iterate_view.{fn} exists", hasattr(IV, fn))
check("G0 the grid rule id is R-GRID-TRY", getattr(IV, "GRID_RULE", None) == "R-GRID-TRY", getattr(IV, "GRID_RULE", None))
if fails:
    print(f"{len(fails)} FAILED")
    sys.exit(1)

NOW = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
iso = lambda d: (NOW - timedelta(days=d)).isoformat().replace("+00:00", "Z")  # noqa: E731
HERT = {"face": "soft", "build": "slim", "chest": "large", "ethnic": "white", "age": "early_20s"}
G = {
    "ML1": ("White · Light brown · Long hair · Slim · Casual", "ann", 40000),     # her look group
    "ML2": ("White · Light brown · Long hair · Slim · Gym", "bea", 150000),
    "ML3": ("White · Blonde · Long hair · Slim · Dressy", "cat", 300000),
}
prof = lambda **top: {dim: {v: (0.9 if v == top.get(dim) else 0.1 / (len(vals) - 1)) for v in vals} for dim, vals in LK.DIMS.items()}  # noqa: E731


def tiles(h, kinds, pins=()):
    return [{"code": f"{h}T{i}", "type": k, "pinned": i in pins, "taken_ts": 0} for i, k in enumerate(kinds)]


# the winners' grids: cat + bea open with mostly carousels (4-7 slide dumps, a few short sets), ann mostly Reels; cat + bea pin carousels
W_GRIDS = {"cat": tiles("cat", ["carousel"] * 9 + ["reel"] * 3, pins=(0, 1)),
           "bea": tiles("bea", ["carousel"] * 8 + ["reel"] * 4, pins=(0,)),
           "ann": tiles("ann", ["reel"] * 10 + ["carousel"] * 2)}
SLIDES = {}
for h, g in W_GRIDS.items():
    for i, t in enumerate(g):
        if t["type"] == "carousel":
            SLIDES[t["code"]] = 5 if i % 3 else 2       # mostly 5-slide dumps, some 2-slide short sets


def handles(grids):
    return {h: {"handle": h, "median_views": v, "bio": "hi", "profile_side": {"grid": grids.get(h, []), "pinned": [], "has_story": False,
                                                                                "highlights": [{"title": "me"}] if h == "cat" else []}}
            for _g, (_n, h, v) in G.items()}


def setup(groups=G, grids=W_GRIDS):
    reels, rows = {}, {}
    for g, (name, h, views) in groups.items():
        p = IV._parts(name)
        for i in range(6):
            code = f"{h}{i}"
            reels[code] = {"creator": h, "views": views, "posted_at": iso(3 + i), "x": 2}
            rows[code] = {"look": prof(**{**HERT, "hair_colour": p["colour"] or "black", "hair_length": p["length"] or "long",
                                          "outfit": (p["outfit"] or "casual").lower()})}
            fr = TMP / "competitors" / h / "frames"
            fr.mkdir(parents=True, exist_ok=True)
            (fr / f"{code}_0.jpg").write_bytes(b"x" * 9500)
    (TMP / "market_space.json").write_text(json.dumps({"look": {"groups": {
        g: {"level": "fine", "status": "live", "name": n, "members": [h]} for g, (n, h, _v) in groups.items()}}}))
    (TMP / "sourcing.json").write_text(json.dumps({"reels": reels, "handles": handles(grids)}))
    (TMP / "fingerprints").mkdir(exist_ok=True)
    (TMP / "fingerprints" / "looks.json").write_text(json.dumps({"reels": rows}))
    (TMP / "look_labels.json").write_text(json.dumps({h: {"chest": "large", "by": "test"} for _n, h, _v in groups.values()}))


def src(cid, n, slides):
    out = []
    for i in range(n):
        code = f"{cid}S{i}"
        SLIDES[code] = slides
        out.append({"link": f"https://www.instagram.com/p/{code}/", "account": f"@maker{i}", "metrics": {"likes": str(1000 - i)}})
    return out


REG = {"clusters": {
    "CC4": {"cluster_id": "CC4", "name": "Multi-photo dumps (4-7 slides)", "format": "multi_photo_dumps", "status": "confirmed",
            "market_score": 78, "source_carousels": src("CC4", 4, 5)},
    "CC5": {"cluster_id": "CC5", "name": "Short sets (2-3 slides)", "format": "short_sets", "status": "confirmed",
            "market_score": 75, "source_carousels": src("CC5", 3, 2)},
    "CC6": {"cluster_id": "CC6", "name": "Single photo posts", "format": "single_photo", "status": "confirmed",   # proven, no winner uses it
            "market_score": 70, "source_carousels": src("CC6", 3, 1)},
    "CC7": {"cluster_id": "CC7", "name": "Mirror selfies", "format": "mirror_selfies", "status": "confirmed",        # unproven
            "market_score": 99, "source_carousels": src("CC7", 5, 5)},
}}


def write_carousel_sources():
    (TMP / "carousel_sources.json").write_text(json.dumps({"posts": {c: {"code": c, "slides": s, "creator": "x", "kind": "carousel"}
                                                                     for c, s in SLIDES.items()}}))


def ctest(tid, cid, ok=True, stage="stage_a"):
    return {"id": tid, "evidence_domain": "carousel", "profile_id": "ig_a", "ofm_stage": stage, "strategy_cluster": {"id": cid},
            "created": "2026-11-20T00:00:00", "ofm_validation": {"tracking_valid": True, "account_healthy": True, "fixed_conditions_valid": True},
            "ofm_metrics": {"posts": [{"id": f"{tid}p", "read_age_days": 8, "reach": 900, "us_pct": 45 if ok else 10, "profile_visits": 40,
                                       "posted_at": "2026-11-21T00:00:00Z"}]}}


TESTS = [ctest("camp_a", "CC4"), ctest("camp_b", "CC5"), ctest("camp_c", "CC6"), ctest("camp_d", "CC7", ok=False)]
setup()
(TMP / "carousel_clusters.json").write_text(json.dumps(REG))
write_carousel_sources()
(TMP / "conquest.json").write_text(json.dumps({"basis": {"net_per_1m_views_traced": 4000.0}}))
ML = {"models": {"M1": {"codes": {"persona": "everyday", "face": "soft", "build": "slim", "chest": "large",
                                  "hair_colour": "light_brown", "hair_length": "long"}}},
      "fixed": {"M1": {"ethnic": "white", "age": "early_20s", "by": "Vincent"}}}
(TMP / "model_looks.json").write_text(json.dumps(ML))
(TMP / "our_proof.json").write_text(json.dumps({"models": {"M1": {"name": "Scarlett", "looks": {}, "personas": {}}}}))
LIB = {"o1": {"id": "o1", "family": "outfit", "status": "active", "tag": "casual jeans and tee", "style": "casual"}}
IV.LIB_HOOK = lambda: LIB
IV.NOW_HOOK = lambda: NOW
VERS = [{"n": 1, "half": "first", "by": "Vincent", "fields": {"wardrobe": "LK-a"}, "at": "2026-11-25T00:00:00Z"}]
IV.MODELS_HOOK = lambda: {"M1": {"name": "Scarlett", "status": "live", "workshop": {"persona_versions": VERS}}}
PS = {"M1": {"grid": {"ig_a": {"sha": "abc123", "by": "Elle", "at": "2026-11-26T10:00:00Z"}}}}
IV.PS_HOOK = lambda: PS
IV.ACCOUNTS_HOOK = lambda: [{"profile_id": "ig_a", "handle": "scarlett.a", "platform": "instagram", "model": "M1"}]
IV.CAROUSEL_TESTS_HOOK = lambda: TESTS
# her own grid (latest snap): 12 tiles; the first 9 stay in the top 5 rows once 6 new carousels go in
HER = [{"code": f"her{i}", "type": ("carousel" if i in (1, 4, 10) else "reel"), "pinned": False} for i in range(12)]
OWN = {"accounts": {"scarlett.a": {"handle": "scarlett.a", "profile_id": "ig_a", "model": "M1",
                                   "snaps": [{"day": "2026-11-30", "grid": HER, "highlights": [{"title": "Me"}], "pinned": []}]},
                    "other.girl": {"handle": "other.girl", "profile_id": "ig_z", "model": "M9", "snaps": [{"day": "2026-11-30", "grid": HER}]}}}
(TMP / "own_profiles.json").write_text(json.dumps(OWN))
# post dates of her tiles: her0..her3 before her current look began (2026-11-25), the rest after
RP = {"posts": [{"post_url": f"https://www.instagram.com/reel/her{i}/", "status": "published",
                 "published_at": ("2026-11-20T15:00:00Z" if i < 4 else "2026-11-27T15:00:00Z")} for i in range(12)]}
(TMP / "reel_posts.json").write_text(json.dumps(RP))

PROFILE, GRID = "R-PROFILE-ONE", "R-GRID-TRY"
TEXT = {PROFILE: "When link taps are too low, change one profile part per try, in the R-FIT-LADDER order (grid, highlights, bio, avatar, "
                 "Stories, pinned), take the replacement from winning profiles of creators like her, and record which version was live."}
LIVE = {PROFILE}
IV.RULE_HOOK = lambda rid: ({"id": rid, "text": TEXT.get(rid, ""), "value": None} if rid in LIVE else None)
import coo_hud as CH  # noqa: E402

# ---- the old way until R-GRID-TRY is in force
own_before = (TMP / "own_profiles.json").read_text()
p = IV.profile_pick("M1", fails_before=0, verdict_key="from-2026-11-27")
check("G1 R-GRID-TRY not live: the grid part names creators to copy from (builder I's way, untouched)",
      p["part"] == "grid" and (p.get("option") or {}).get("from") and "grid_try" not in p and "kind" not in (p.get("option") or {}), p)
check("G1b R-GRID-TRY not live: grid_try_open is False", IV.grid_try_open("M1") is False)

# ---- live
LIVE.add(GRID)
p = IV.profile_pick("M1", fails_before=0, verdict_key="from-2026-11-27")
gt = p.get("grid_try") or {}
opt = p.get("option") or {}
check("G2 live: the grid part is a whole-grid try", p["part"] == "grid" and opt.get("kind") == "grid_try" and gt, p)
s = gt.get("sentence") or ""
check("G3 one sentence, from what the winning grids share (mostly carousels, dumps of four to seven photos, carousels pinned)",
      s.count(".") == 1 and s.endswith(".") and "carousel" in s.lower() and "four to seven" in s and "pin" in s.lower(), s)
check("G3b the sentence names the creators it came from (cat and bea lead; ann's Reel grid is the minority)",
      set(gt.get("from") or []) >= {"cat", "bea"}, gt.get("from"))
picks = gt.get("picks") or []
check("G4 exactly 6 carousels as a set", len(picks) == 6 and opt.get("picks") == picks, picks)
check("G5 every pick is from a cluster proven for traffic and used by the winners (CC4 dumps, CC5 short sets)",
      {x["cluster_id"] for x in picks} == {"CC4", "CC5"} and all(x.get("proven_by") for x in picks), picks)
check("G6 never an unproven cluster (CC7 failed its test) or a proven format no winner uses (CC6 single photos)",
      not any(x["cluster_id"] in ("CC6", "CC7") for x in picks), [x["cluster_id"] for x in picks])
check("G7 each source used once, best first", len({x["source"] for x in picks}) == 6 and picks[0]["source"].endswith("/CC4S0/"), picks)
check("G8 each carousel is made in her current look (outfit + hair now)", all(x.get("look", {}).get("outfit") == "casual"
      and x["look"].get("hair_colour") == "light_brown" and x["look"].get("hair_length") == "long" for x in picks), picks[0])
side = gt.get("side") or {}
check("G9 side list: redo highlight covers", "highlight covers" in str(side.get("highlights")).lower(), side)
arch = side.get("archive") or []
check("G10 tiles in the top 5 rows that clash (made before her current look) are listed: her0..her3 only, the first 9 old tiles",
      sorted(t["code"] for t in arch) == ["her0", "her1", "her2", "her3"] and all(t.get("why") for t in arch), arch)
check("G11 nothing is archived by code (a list only; her grid file unchanged)", side.get("archived_by_code") is False
      and (TMP / "own_profiles.json").read_text() == own_before, side)
pins = side.get("pins") or []
check("G12 pins are re-picked from her posts that fit (the winners pin carousels; her carousels that do not clash)",
      [t["code"] for t in pins] == ["her4", "her10"], pins)
check("G13 the live-from field is exposed (empty until the whole set is live)", "live_from" in gt and gt["live_from"] is None, gt.get("live_from"))
check("G14 the version that was live before is carried (setup tick + her grid before)",
      p["live_version"].get("ig_a", {}).get("sha") == "abc123" and (gt.get("grid_before") or {}).get("scarlett.a", [])[:2] == ["her0", "her1"], gt.get("grid_before"))
check("G14b another model's account is not hers", "other.girl" not in (gt.get("grid_before") or {}), gt.get("grid_before"))
a = p.get("action") or {}
it = a.get("item") or {}
txt = it.get("title", "") + " " + it.get("details", "")
bare = re.sub(r"https?://\S+", "", txt)
check("G15 an item for Elle (coo_item) naming the grid try", a.get("kind") == "coo_item" and "grid" in it.get("title", "").lower(), a)
check("G16 Elle's item: no positioning or money numbers (no digits outside links, no %, $, views, visits, rate, reach, NET)",
      not re.search(r"\d|%|\$|views|visits|\brate\b|reach|\bnet\b", bare, re.I), bare)
check("G17 Elle's item passes elle_strip unchanged", CH.elle_strip(a) == a, a)
check("G17b the sentence and all six sources are in Elle's item", s in it.get("details", "") and all(x["source"] in it["details"] for x in picks), it)
p_again = IV.profile_pick("M1", fails_before=0, verdict_key="from-2026-11-27")
check("G18 the same call twice gives the same try", p_again.get("grid_try") == gt and p_again.get("action") == a)

# ---- fewer than 6 proven sources -> no option, never padded
REG2 = copy.deepcopy(REG)
REG2["clusters"]["CC4"]["source_carousels"] = REG2["clusters"]["CC4"]["source_carousels"][:2]
(TMP / "carousel_clusters.json").write_text(json.dumps(REG2))
p = IV.profile_pick("M1", fails_before=0, verdict_key="from-2026-11-27")
check("G19 fewer than 6 fit -> no option: only N proven carousel formats fit (no padding with unproven ones)",
      p.get("option") is None and (p.get("no_option") or "").startswith("only 5 proven carousel formats fit") and p.get("action") is None, p.get("no_option"))
TESTS_SAVE = list(TESTS)
TESTS[:] = []
p = IV.profile_pick("M1", fails_before=0, verdict_key="from-2026-11-27")
check("G20 no carousel cluster proven for traffic -> no option: only 0 ...", p.get("option") is None
      and (p.get("no_option") or "").startswith("only 0 proven carousel formats fit"), p.get("no_option"))
TESTS[:] = TESTS_SAVE
(TMP / "carousel_clusters.json").write_text(json.dumps(REG))

# ---- the data cannot support a sentence -> no option with the plain reason
setup(grids={"cat": W_GRIDS["cat"], "ann": W_GRIDS["ann"]})
p = IV.profile_pick("M1", fails_before=0, verdict_key="from-2026-11-27")
check("G21 under three winners with a scraped grid -> no option, plain reason", p.get("option") is None
      and "scraped grid" in (p.get("no_option") or ""), p.get("no_option"))
setup(grids={"cat": tiles("cat", ["reel"] * 12), "bea": tiles("bea", ["reel"] * 11 + ["carousel"]), "ann": W_GRIDS["ann"]})
p = IV.profile_pick("M1", fails_before=0, verdict_key="from-2026-11-27")
check("G22 the winners open with Reels -> no option (a carousel grid try would not match them)", p.get("option") is None
      and "Reels" in (p.get("no_option") or ""), p.get("no_option"))
setup()
p = IV.profile_pick("M1", fails_before=0, verdict_key="from-2026-11-27")

VERS_SAVE = list(VERS)
VERS[:] = []
pn = IV.profile_pick("M1", fails_before=0, verdict_key="from-2026-11-27")
check("G12b no start date for her current look: nothing marked as old-look, and the pins say they were picked by type only",
      "start date" in (pn["grid_try"]["side"].get("archive_why") or "") and "type only" in (pn["grid_try"]["side"].get("pins_why") or ""), pn["grid_try"]["side"])
VERS[:] = VERS_SAVE
# ---- record: one row per try; twice = once
r1 = IV.record(p)
r2 = IV.record(p)
led = json.loads((TMP / "iteration_tries.json").read_text())
rows = [x for x in led["tries"] if x["model"] == "M1" and x["step"] == "profile"]
g = (rows[0].get("grid_try") or {}) if rows else {}
check("G23 one row with the sentence, the 6 picks and the version live before; safe twice",
      len(rows) == 1 and r1.get("written") and r2.get("again") and g.get("sentence") == p["grid_try"]["sentence"]
      and len(g.get("picks") or []) == 6 and rows[0]["live_version"].get("ig_a") and g.get("grid_before") and g.get("live_from") is None, rows)

# ---- hold
check("G24 an open, unjudged grid try -> grid_try_open True", IV.grid_try_open("M1") is True)
check("G24b another model has no grid try open", IV.grid_try_open("M9") is False)
p2 = IV.profile_pick("M1", fails_before=0, verdict_key="from-2026-11-29")
check("G25 a second grid try is refused while one is open", p2.get("option") is None and p2.get("action") is None
      and "being judged" in (p2.get("no_option") or ""), p2.get("no_option"))
p3 = IV.profile_pick("M1", fails_before=1, verdict_key="from-2026-11-29")
check("G26 no other profile change while the grid try is held (a verdict from before it went live)", p3.get("option") is None
      and "being judged" in (p3.get("no_option") or ""), p3.get("no_option"))

# ---- live from: the day the whole set is live
check("G27 live_from is empty until the set is live (no grid tick after the try)", IV.grid_live_from("M1") is None)
PS["M1"]["grid"]["ig_a"] = {"sha": "new456", "by": "Elle", "at": "2026-12-02T09:00:00Z"}
check("G28 Elle's grid tick after the try = the day the set is live", IV.grid_live_from("M1") == "2026-12-02", IV.grid_live_from("M1"))
m1 = IV.mark_grid_live("M1", "2026-12-03")
m2 = IV.mark_grid_live("M1", "2026-12-04")
check("G29 mark_grid_live records the day once (a second, different day does not move it)", m1.get("written") and not m2.get("written")
      and IV.grid_live_from("M1") == "2026-12-03", (m1, m2, IV.grid_live_from("M1")))
check("G29b a bad date is refused", IV.mark_grid_live("M1", "soon").get("written") is False)
row = [x for x in json.loads((TMP / "iteration_tries.json").read_text())["tries"] if x["model"] == "M1"][0]
check("G30 the record carries live_from", (row.get("grid_try") or {}).get("live_from") == "2026-12-03", row.get("grid_try"))

# ---- judged: a profile verdict whose window starts on/after live_from (autoloop's done key)
(TMP / "autoloop.json").write_text(json.dumps({"done": {"road:M1:profile:from-2026-11-29:fail": "x"}}))
check("G31 a verdict on a window from before the set was live does not judge it", IV.grid_try_open("M1") is True)
p4 = IV.profile_pick("M1", fails_before=1, verdict_key="from-2026-12-04")
check("G32 the verdict that judges the try is not held: the next part (highlights) comes", p4.get("part") == "highlights"
      and p4.get("option") is not None, (p4.get("part"), p4.get("no_option")))
(TMP / "autoloop.json").write_text(json.dumps({"done": {"road:M1:profile:from-2026-12-04:pass": "x"}}))
check("G33 a judged try (pass or fail) is no longer open", IV.grid_try_open("M1") is False)
p5 = IV.profile_pick("M1", fails_before=0, verdict_key="from-2026-12-20")
check("G34 after it is judged a new grid try may be made", (p5.get("option") or {}).get("kind") == "grid_try", p5.get("no_option"))

# ---- the switch: rule not in force -> no hold, old way
(TMP / "autoloop.json").write_text(json.dumps({"done": {}}))
LIVE.discard(GRID)
check("G35 rule not in force: grid_try_open False even with an open try row", IV.grid_try_open("M1") is False)
p6 = IV.profile_pick("M1", fails_before=0, verdict_key="from-2026-12-20")
check("G36 rule not in force: the old grid part again", "grid_try" not in p6 and (p6.get("option") or {}).get("from"), p6)
LIVE.discard(PROFILE)
p7 = IV.profile_pick("M1", fails_before=0)
check("G37 neither rule live: builder I's old way (order[fails_before])", p7["rule_live"] is False and p7["part"] == "grid", p7)
d = IV.pick("M1", "profile", fails_before=0)
check("G38 pick(step='profile') still works", d["step"] == "profile", d)

print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
