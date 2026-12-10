"""ap1128 I: the iteration pickers follow R-PERSONA-ONE, R-SUBS-LEVERS and R-PROFILE-ONE (filed Nov 28, bind 2026-11-29T23:00Z).
  - each rule is read from the rule table (in force = in "rules"; a pending proposal never counts); not in force = the old way
  - persona: ONE thing per try, outfit first, hair only when the market shows hair matters or an outfit try failed; a hair pick is a
    proposal card to Vincent with a new reference picture; never a look that failed for her; max 3 tries, then a face-and-body
    (new model) card; try number + the one thing are recorded; no valid look = "no option" with the plain reason
  - profile: one part per try in the rule's order, the replacement from winning profiles of creators like her, the live version
    recorded, an item for Elle with no positioning or money numbers; no data for the part = "no option"
  - subs: traffic check first (US share, channel), then her Stacked page one part per try (profile picture, wallpaper, feed), then a
    face-and-body card; desire / positioning is never a step once the rule is live
Usage: python tests/test_one_thing_pickers_ap1128I.py"""
import json, os, re, sys, tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="i1128-"))
os.environ["MARKET_SPACE_STATE_DIR"] = str(TMP)
os.environ["FINGERPRINTS_STATE_DIR"] = str(TMP)
os.environ["PROOF_FRAMES_ROOT"] = str(TMP / "competitors")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={str(got)[:600]!r}"))
    if not ok:
        fails.append(name)


import looks as LK  # noqa: E402
import iterate_view as IV  # noqa: E402

for fn in ("rule_live", "persona_pick", "profile_pick", "subs_pick", "pick", "record"):
    check(f"X0 iterate_view.{fn} exists", hasattr(IV, fn))
if fails:
    print(f"{len(fails)} FAILED")
    sys.exit(1)

NOW = datetime(2026, 11, 30, 12, tzinfo=timezone.utc)
iso = lambda d: (NOW - timedelta(days=d)).isoformat().replace("+00:00", "Z")  # noqa: E731
HERT = {"face": "soft", "build": "slim", "chest": "large", "ethnic": "white", "age": "early_20s"}
G = {
    "ML1": ("White · Light brown · Long hair · Slim · Casual", "ann", 40000),     # where she is now
    "ML2": ("White · Light brown · Long hair · Slim · Gym", "bea", 150000),       # outfit only
    "ML3": ("White · Blonde · Long hair · Slim · Dressy", "cat", 300000),         # outfit + hair combo, top ranked
    "ML4": ("White · Blonde · Long hair · Slim · Casual", "dee", 120000),         # hair only
}
prof = lambda **top: {dim: {v: (0.9 if v == top.get(dim) else 0.1 / (len(vals) - 1)) for v in vals} for dim, vals in LK.DIMS.items()}  # noqa: E731
HANDLES = {
    "ann": {"handle": "ann", "median_views": 40000, "bio": "hi", "profile_side": {"grid": [{"type": "reel"}], "highlights": [], "pinned": [], "has_story": False}},
    "cat": {"handle": "cat", "median_views": 300000, "bio": "come say hi on my story", "grid": {"png": "profile_grids/cat.png"},
            "profile_side": {"grid": [{"type": "carousel"}, {"type": "carousel"}, {"type": "reel"}], "highlights": [{"title": "me"}, {"title": "here"}],
                             "pinned": ["p1", "p2"], "has_story": True}},
    "bea": {"handle": "bea", "median_views": 150000, "bio": "gym girl", "profile_side": {"grid": [{"type": "reel"}], "highlights": [{"title": "gym"}],
                                                                                         "pinned": [], "has_story": False}},
}


def setup(groups, handles=HANDLES):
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
    (TMP / "sourcing.json").write_text(json.dumps({"reels": reels, "handles": handles}))
    (TMP / "fingerprints").mkdir(exist_ok=True)
    (TMP / "fingerprints" / "looks.json").write_text(json.dumps({"reels": rows}))
    (TMP / "look_labels.json").write_text(json.dumps({h: {"chest": "large", "by": "test"} for _n, h, _v in groups.values()}))


setup(G)
(TMP / "conquest.json").write_text(json.dumps({"basis": {"net_per_1m_views_traced": 4000.0}}))
ML = {"models": {"M1": {"codes": {"persona": "everyday", "face": "soft", "build": "slim", "chest": "large",
                                  "hair_colour": "light_brown", "hair_length": "long"}}},
      "fixed": {"M1": {"ethnic": "white", "age": "early_20s", "by": "Vincent"}}}
(TMP / "model_looks.json").write_text(json.dumps(ML))
(TMP / "our_proof.json").write_text(json.dumps({"models": {"M1": {"name": "Scarlett", "looks": {}, "personas": {}}}}))
LIB = {"o1": {"id": "o1", "family": "outfit", "status": "active", "tag": "gym leggings and sports bra"},
       "o2": {"id": "o2", "family": "outfit", "status": "active", "tag": "satin dress"}}
IV.LIB_HOOK = lambda: LIB
IV.NOW_HOOK = lambda: NOW
VERS = []
IV.MODELS_HOOK = lambda: {"M1": {"name": "Scarlett", "status": "live", "workshop": {"persona_versions": VERS}}}
PS = {}
IV.PS_HOOK = lambda: PS
IV.ACCOUNTS_HOOK = lambda: [{"profile_id": "ig_a", "handle": "scarlett.a", "platform": "instagram", "model": "M1"},
                            {"profile_id": "fb_1", "handle": "fb", "platform": "facebook", "model": "M1"}]
US = {"ig_a": {"us_pct_est": None, "basis": "not_measurable", "why": "Instagram needs 100+ engagements this week"}}
(TMP / "insights_reader.json").write_text(json.dumps({"accounts": US}))
(TMP / "stacked_fans.json").write_text(json.dumps({"by_account_days": {
    "ig_a": {(NOW - timedelta(days=2)).strftime("%Y-%m-%d"): {"new_members": 3.0}},
    "fb_1": {(NOW - timedelta(days=3)).strftime("%Y-%m-%d"): {"new_members": 1.0}}}}))

PERSONA, PROFILE, SUBS = "R-PERSONA-ONE", "R-PROFILE-ONE", "R-SUBS-LEVERS"
TEXT = {PROFILE: "When link taps are too low, change one profile part per try, in the R-FIT-LADDER order (grid, highlights, bio, avatar, "
                 "Stories, pinned), take the replacement from winning profiles of creators like her, and record which version was live."}
LIVE = set()
IV.RULE_HOOK = lambda rid: ({"id": rid, "text": TEXT.get(rid, ""), "value": None} if rid in LIVE else None)

# ---- rule live is read from the table, a pending proposal never counts (the same read as autoloop._table_rule)
IV.RULE_HOOK = None
import rules_of_record as RR  # noqa: E402
_orig = RR.load
RR.load = lambda: {"rules": [{"id": "R-X"}], "pending": [{"rule": PERSONA}]}
check("R1 a pending proposal is not live", IV.rule_live(PERSONA) is False, IV.rule_live(PERSONA))
RR.load = lambda: {"rules": [{"id": PERSONA, "text": "t"}], "pending": []}
check("R2 a rule in the table is live", IV.rule_live(PERSONA) is True)
RR.load = lambda: (_ for _ in ()).throw(OSError("unreadable"))
check("R3 an unreadable table = not live (the old way)", IV.rule_live(PERSONA) is False)
RR.load = _orig
IV.RULE_HOOK = lambda rid: ({"id": rid, "text": TEXT.get(rid, ""), "value": None} if rid in LIVE else None)

# ---- persona, old way
old = IV.proposal("M1", dry=True)
p = IV.persona_pick("M1")
check("P1 not live = the old proposal, untouched", p["rule_live"] is False and p["old_way"] and p["proposal"]["card"] == old["card"], p)

# ---- persona, live
LIVE |= {PERSONA}
p = IV.persona_pick("M1")
ch = p.get("change") or {}
check("P2 live: try 1 of 3, ONE thing changed", p["rule_live"] and p["try_n"] == 1 and p["max_tries"] == 3 and ch.get("what") == "outfit", p)
check("P3 outfit first; near miss (default) = the closest better look (gym, 1 difference), hair stays", ch.get("to") == "gym" and ch.get("from") == "casual"
      and p["option"]["keeps"] == {"hair_colour": "light_brown", "hair_length": "long"}, p.get("option"))
check("P4 the market read says hair matters (the top combo changes hair) but outfit still goes first", p.get("hair_matters") is True, p.get("hair_matters"))
a = p.get("action") or {}
check("P5 output is a proposal card to Vincent, default hold, try number named, never applied",
      a.get("kind") == "proposal" and a.get("always_proposal")
      and "try 1 of 3" in (a.get("proposal") or {}).get("details", "") and p["applied"] is False, a)
check("P6 the outfit maps to a look store item", p["option"].get("library", {}).get("outfit") == "o1", p["option"])
pc = IV.persona_pick("M1", miss="clear")
check("P6b clear miss = the furthest better look: outfit from blonde + dressy (2 differences), still ONE thing",
      (pc.get("change") or {}).get("what") == "outfit" and pc["change"]["to"] == "dressy" and pc["option"]["distance"] == 2 and pc["miss"] == "clear", pc.get("option"))
pu = IV.persona_pick("M1", miss=None)
check("P6c unknown miss size = near", pu["miss"] == "near" and pu["change"]["to"] == "gym", pu.get("change"))
check("P6d near and clear give different single changes", pc["change"] != pu["change"], (pc["change"], pu["change"]))

# an outfit try failed -> hair goes next, as a proposal with a new reference picture and Vincent's approval
VERS[:] = [{"n": 1, "half": "first", "by": "Vincent", "fields": {"wardrobe": "LK-a", "hair_ref": ""}},
           {"n": 2, "half": "reel", "by": "Vincent", "fields": {"wardrobe": "LK-b", "hair_ref": ""}, "look_pick": {"group": "ML3"}}]
(TMP / "our_proof.json").write_text(json.dumps({"models": {"M1": {"name": "Scarlett", "looks": {}, "personas": {"2": {"tested": 1, "passed": 0, "failed": 1}}}}}))
p = IV.persona_pick("M1")
ch = p.get("change") or {}
check("P7 after a failed outfit try: try 2 changes hair only", p["try_n"] == 2 and ch.get("what") == "hair" and ch.get("to") == "blonde, long", p)
check("P8 a hair pick needs a new reference picture and Vincent's approval (proposal, never applied)",
      p["option"].get("needs_ref_picture") is True and p["action"]["kind"] == "proposal" and "reference picture" in p["action"]["proposal"]["details"], p.get("option"))
check("P9 the failed try is recorded as one thing: outfit -> dressy", any(t["n"] == 2 and t["changed"] == "outfit" and t["to"] == "dressy" and t["failed"]
                                                                       for t in p["tries"]), p["tries"])
check("P10 a look that failed for her is never offered again (ML3 dressy)", all("dressy" not in json.dumps(o) for o in [p["option"]]), p["option"])

# hair does not matter and no outfit failed -> only a hair option exists -> no option, with why
setup({"ML1": G["ML1"], "ML4": G["ML4"]})
VERS[:] = []
(TMP / "our_proof.json").write_text(json.dumps({"models": {"M1": {"name": "Scarlett", "looks": {}, "personas": {}}}}))
p = IV.persona_pick("M1")
check("P11 hair-only option while outfit is untried and hair_matters is from the market -> hair allowed (market says hair matters)",
      p.get("hair_matters") is True and (p.get("change") or {}).get("what") == "hair", p)
setup({"ML1": G["ML1"], "ML2": ("White · Light brown · Long hair · Slim · Gym", "bea", 30000), "ML4": ("White · Blonde · Long hair · Slim · Casual", "dee", 41000)})
IV.LIB_HOOK = lambda: LIB
p = IV.persona_pick("M1")
check("P12 hair-only winner but no outfit option better than now: hair counts as mattering only when the top winner changes hair",
      p.get("hair_matters") is True, p)

# an open (unjudged) try -> no option
setup(G)
VERS[:] = [{"n": 1, "half": "first", "by": "Vincent", "fields": {"wardrobe": "LK-a"}},
           {"n": 2, "half": "reel", "by": "Vincent", "fields": {"wardrobe": "LK-b"}, "look_pick": {"group": "ML2"}}]
p = IV.persona_pick("M1")
check("P13 a try still being judged -> no option, plain why", p["option"] is None and "still being judged" in (p.get("no_option") or ""), p)
p = IV.persona_pick("M1", current_version=2)
check("P14 the version the verdict just failed counts as failed -> try 2", p["try_n"] == 2 and p["option"] is not None, p)

# three failed tries -> face and body = a new-model card to Vincent, card only
VERS[:] = [{"n": 1, "half": "first", "by": "Vincent", "fields": {"wardrobe": "LK-a", "hair_ref": ""}}] + [
    {"n": i, "half": "reel", "by": "Vincent", "fields": {"wardrobe": f"LK-{i}", "hair_ref": ""}, "look_pick": {"group": "ML2"}} for i in (2, 3, 4)]
(TMP / "our_proof.json").write_text(json.dumps({"models": {"M1": {"name": "Scarlett", "looks": {}, "personas": {
    str(i): {"tested": 1, "passed": 0, "failed": 1} for i in (2, 3, 4)}}}}))
before = json.dumps(IV.MODELS_HOOK())
p = IV.persona_pick("M1")
check("P15 after 3 failed tries the verdict is face and body", p["verdict"] == "face_and_body" and p["option"] is None, p)
check("P16 it is a new-model card to Vincent, default hold, and no model is created",
      p["action"]["kind"] == "proposal" and "new model" in p["action"]["proposal"]["title"].lower() and json.dumps(IV.MODELS_HOOK()) == before, p["action"])

# no valid look: her ethnic look / age band not on record
VERS[:] = []
(TMP / "our_proof.json").write_text(json.dumps({"models": {"M1": {"name": "Scarlett", "looks": {}, "personas": {}}}}))
(TMP / "model_looks.json").write_text(json.dumps({"models": ML["models"]}))
p = IV.persona_pick("M1")
check("P17 no look keeps her fixed traits -> no option with the plain reason (never invented)",
      p["option"] is None and "ethnic look is not on record" in (p.get("no_option") or "") and p.get("action") is None, p)
(TMP / "model_looks.json").write_text(json.dumps(ML))

# record: try number + the one thing; twice = once
p = IV.persona_pick("M1", verdict_key="v1")
r1 = IV.record(p)
r2 = IV.record(p)
led = json.loads((TMP / "iteration_tries.json").read_text())
rows = [x for x in led["tries"] if x["model"] == "M1" and x["step"] == "persona"]
check("P18 record keeps try number and the one thing changed; safe to run twice", len(rows) == 1 and rows[0]["try_n"] == 1
      and rows[0]["change"]["what"] == "outfit" and r2.get("again") is True, (rows, r2))
d = IV.pick("M1", "look", miss="clear")
check("P19 pick(step='look') passes the miss size through", d.get("miss") == "clear" and d["step"] == "persona", d)

# ---- profile
p = IV.profile_pick("M1", fails_before=1, order=["profile grid", "highlights", "bio CTA", "avatar", "Stories", "pinned Reels"])
check("Q1 not live = the old way (order[fails_before])", p["rule_live"] is False and p["old_way"] and p["part"] == "highlights", p)
LIVE |= {PROFILE}
PS.update({"M1": {"grid": {"ig_a": {"sha": "abc123", "by": "Elle", "at": "2026-11-29T10:00:00Z"}}}})
p = IV.profile_pick("M1", fails_before=0, verdict_key="from-2026-11-29")
check("Q2 live: try 1 = the grid (rule order from R-PROFILE-ONE)", p["rule_live"] and p["part"] == "grid" and p["try_n"] == 1, p)
check("Q3 the replacement comes from winning profiles of creators like her (best first)", (p["option"] or {}).get("from") and p["option"]["from"][0]["handle"] == "cat", p.get("option"))
check("Q4 the live version of that part is recorded (setup tick)", p["live_version"].get("ig_a", {}).get("sha") == "abc123", p.get("live_version"))
it = (p.get("action") or {}).get("item") or {}
check("Q5 an item for Elle naming ONE part, no positioning or money numbers", p["action"]["kind"] == "coo_item" and "grid" in it.get("title", "").lower()
      and not re.search(r"\d|%|\$|views|visits|rate", it.get("details", "") + it.get("title", "")), it)
import coo_hud as CH  # noqa: E402
check("Q6 Elle's item passes elle_strip unchanged", CH.elle_strip(p["action"]) == p["action"], p["action"])
p = IV.profile_pick("M1", fails_before=3)
check("Q7 a part with no data among creators like her (avatar) -> no option with why", p["part"] == "avatar" and p["option"] is None
      and "avatar" in (p.get("no_option") or "") and p.get("action") is None, p)
p = IV.profile_pick("M1", fails_before=6)
check("Q8 every part tried once -> no option", p["option"] is None and "every profile part" in (p.get("no_option") or ""), p)
p = IV.profile_pick("M1", fails_before=2)
check("Q9 bio: Vincent writes the new text (Elle puts it up)", p["part"] == "bio" and "Vincent writes" in p["action"]["item"]["details"], p.get("action"))

# ---- subs
p = IV.subs_pick("M1")
check("S1 not live = the old way (no one-part ladder; desire variables listed)", p["rule_live"] is False and p["old_way"] and p.get("change_now"), p)
LIVE |= {SUBS}
p = IV.subs_pick("M1", verdict_key="s1")
check("S2 live: traffic first; US share not measurable -> no option, plain why", p["rung"] == "traffic" and p["option"] is None
      and "not measurable" in (p.get("no_option") or ""), p)
US["ig_a"] = {"us_pct_est": 12.0, "basis": "account_engaged_audience_7d"}
(TMP / "insights_reader.json").write_text(json.dumps({"accounts": US}))
p = IV.subs_pick("M1", verdict_key="s1")
check("S3 US share under the line -> wrong traffic: fix traffic, no Stacked change", p["rung"] == "traffic" and p["traffic"]["right"] is False
      and p.get("part") is None, p)
check("S4 the channel split is read (Instagram vs other)", p["traffic"]["channel"] == {"instagram": 3, "facebook": 1, "other": 0}, p["traffic"])
US["ig_a"] = {"us_pct_est": 55.0, "basis": "account_engaged_audience_7d"}
(TMP / "insights_reader.json").write_text(json.dumps({"accounts": US}))
p = IV.subs_pick("M1", verdict_key="s1")
check("S5 right traffic -> the Stacked page, try 1 = profile picture, one part", p["rung"] == "stacked" and p["part"] == "profile picture" and p["try_n"] == 1, p)
check("S6 the live version of each part is recorded", p["live_version"] == {"profile picture": 1, "wallpaper": 1, "feed": 1}, p.get("live_version"))
check("S7 output is a card naming the one part (done by a person)", p["action"]["kind"] == "proposal" and "profile picture" in p["action"]["proposal"]["title"], p["action"])
IV.record(p)
p2 = IV.subs_pick("M1", verdict_key="s1")
check("S8 the same verdict twice = the same try", p2["try_n"] == 1 and p2["part"] == "profile picture", p2)
p = IV.subs_pick("M1", verdict_key="s2")
check("S9 next verdict -> wallpaper; profile picture is now version 2", p["part"] == "wallpaper" and p["live_version"]["profile picture"] == 2, p)
IV.record(p)
IV.record(IV.subs_pick("M1", verdict_key="s3"))
p = IV.subs_pick("M1", verdict_key="s4")
check("S10 after the 3 Stacked parts -> face and body = a new-model card", p["verdict"] == "face_and_body" and "new model" in p["action"]["proposal"]["title"].lower(), p)
d = IV.pick("M1", "desire", verdict_key="s4")
check("S11 'desire' is no longer a step when the rule is live: it maps to the subs ladder", d["step_asked"] == "desire" and d["rule"] == SUBS
      and "desire" not in json.dumps(d.get("action")).lower() and "positioning" not in d.get("steps", []), d)
LIVE.discard(SUBS)
d = IV.pick("M1", "desire")
check("S12 not live: desire stays the old step", d["rule_live"] is False and d["old_way"], d)

print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
