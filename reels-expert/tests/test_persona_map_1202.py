"""posmap-1202 (Vincent Dec 2: "The current persona need to be scraps ... look at every creator at once and map out posotioning and
labeling it like sorting intk group not sort into a prewritten list"; "if they exist it merge"; "Face/body also include ehtnicity").
core/persona_map, SHADOW: open reads with cites -> persona fingerprints -> piles of every creator at once -> the reader names each pile
and says "same as X" or "new" -> merge. Profile half from what sourcing stores. Options weighted by market proof + our proof (A66).
Analyst disagreement with his picks kept as a note (A28). Her persona version 1 staged from what is live (A38).
Stubs only: no model, no network, temp dirs. Usage: .venv-embed/bin/python tests/test_persona_map_1202.py"""
import json
import os
import sys
import tempfile
from pathlib import Path

import numpy as np

TMP = Path(tempfile.mkdtemp(prefix="pm-"))
os.environ["PERSONA_MAP_STATE_DIR"] = str(TMP)
os.environ["MARKET_SPACE_STATE_DIR"] = str(TMP)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


try:
    import persona_map as PM  # noqa: E402
except ImportError as exc:
    print("FAIL P0 core/persona_map.py exists", repr(exc))
    sys.exit(1)

# ------------------------------------------------------------------ P1 profile half (code reads, C-PS02)
hr = {"bio": "19 | Miami\nCheck my highlights ;) telegram below", "external_url": "https://www.example.com/x",
      "profile_side": {"highlights": [{"title": "Text me🔥"}, {"title": "life"}], "highlights_count": 2,
                       "grid": [{"type": "reel", "pinned": True}, {"type": "carousel"}, {"type": "reel"}], "has_story": True}}
ph = PM.profile_half(hr)
check("P1 profile half: bio, link host, highlight titles, pinned + grid mix, story ring",
      ph["link_host"] == "example.com" and ph["highlights"] == ["Text me🔥", "life"] and ph["pinned_n"] == 1 and
      ph["grid_mix"] == {"reel": 2, "carousel": 1} and ph["has_story"] is True, ph)
check("P1b call to action found by code (highlight, telegram, link)", {"highlight", "telegram", "link"} <= set(ph["cta"]), ph["cta"])
check("P1c avatar is said to be not captured (never invented)", ph["avatar"] == "not captured", ph["avatar"])
check("P1d an empty profile is empty, not guessed", PM.profile_half({})["bio"] == "" and PM.profile_half({})["cta"] == [], PM.profile_half({}))

# ------------------------------------------------------------------ P2 the pack and the prompt (no list)
src = {"handles": {"amy": hr, "gone": {"removed_at": "2026-11-01"}},
       "reels": {"r1": {"creator": "amy", "x": 9.0, "caption": "hi"}, "r2": {"creator": "amy", "x": 1.0, "caption": "yo"},
                 "r3": {"creator": "gone", "x": 5.0}}}
svf = {"r1": {"complete": True, "dna": {"situation": "car selfie", "central_action": "asks him to pick her"}, "what_happened": "she flirts"}}
labels = {"r2": {"facts": {"what_happened": "outfit reveal"}, "transcript": "which one"}}
frames = {("amy", "r1"): ["/x/r1_2.jpg"], ("amy", "r2"): []}
pk = PM.build_pack("amy", src, svf, labels, lambda h, c: frames.get((h, c), []))
check("P2 pack: her Reels by x with their words, her frames, her profile", [r["code"] for r in pk["reels"]] == ["r1", "r2"] and
      "asks him to pick her" in pk["reels"][0]["text"] and pk["images"] and pk["profile"]["bio"].startswith("19"), pk)
check("P2b a removed creator gets no pack", PM.build_pack("gone", src, svf, labels, lambda h, c: []) is None)
pr = PM.prompt(pk, ["Car flirt who picks him"])
banned = ["girl-next-door", "glamour / model", "goth / alternative", "cosplay", "everyday", "travel / beach", "occupation-coded",
          "fitness / wellness", "anime presentation"]
check("P2c the prompt shows NO persona list (no codebook or Sept values)", not any(b in pr.lower() for b in banned),
      [b for b in banned if b in pr.lower()])
check("P2d existing names are shown only as things to match: 'same as' or 'new'", "Car flirt who picks him" in pr and
      "new" in pr and "same as" in pr.lower(), pr[-400:])
check("P2e the prompt asks for evidence before the verdict", pr.lower().index("evidence") < pr.lower().index("name"), None)
check("P2f age is adult bands only (no other age words)", all(b in pr for b in PM.AGE_BANDS) and "teen" not in pr.lower(), None)

# rulebook v2 (posmap-1202, from reading all 56 pass-1 reads: look family written as style words 45/56; names built on the trait
# every creator shares 38/56; meanings in business words 34/56)
check("P2g rulebook v2: look family is the ETHNIC look in his words (open: other words allowed), with a 'not this' line",
      all(w in pr for w in ("Latina", "Asian", "White", "Wasian")) and "any other words" in pr and "NOT her style" in pr, None)
check("P2h rulebook v2: names say what sets her apart; the shared trait is a 'not this' line",
      "sets her apart" in pr and "never build the name on that" in pr, None)
check("P2i rulebook v2: who / role in the viewer's experience, never her business words", "never her business" in pr, None)
check("P2j the reader version names rulebook v2 (a new rulebook re-reads every creator)", PM.READ_V == "posmap-read-2", PM.READ_V)
c = PM.checked(dict({"evidence": [{"cite": "bio", "saw": "x"}, {"cite": "reel:r1", "saw": "y"}], "name": "n"},
                    look_family="The girl next door with a provocative edge"), pk)
check("P3g a look family longer than 4 words is style, not a look family -> 'unclear'", c["look_family"] == "unclear", c["look_family"])

# ------------------------------------------------------------------ doubt pass Dec 2
c = PM.checked({"evidence": [{"cite": "bio", "saw": "x"}, {"cite": "bio", "saw": "y"}], "name": "n"}, pk)
check("P15 the same cite twice counts once (2 'bio' cites = 1 real cite -> unsure)", c["evidence_n"] == 1 and c["usable"] is False, c)
c = PM.checked({"evidence": [{"cite": "grid", "saw": "x"}, {"cite": "bio", "saw": "y"}], "name": "n"}, pk)
check("P15b a 'grid' cite counts only when a GRID picture was sent", c["evidence_n"] == 1, c)
check("P16 the prompt never shows view numbers (views only score, never define a pile)", " x9" not in pr and "x =" not in pr, None)
src2 = json.loads(json.dumps(src))
src2["reels"]["r1"]["x"] = 9.7
src2["reels"]["r2"]["x"] = 1.3
pk2 = PM.build_pack("amy", src2, svf, labels, lambda h, c: frames.get((h, c), []))
check("P16b a view-count change alone does not change the pack hash (no daily paid re-read)", pk2["hash"] == pk["hash"], (pk["hash"], pk2["hash"]))
for nat in ("Korean", "Brazilian", "Filipina", "American"):
    c = PM.checked(dict(good_v := {"evidence": [{"cite": "bio", "saw": "x"}, {"cite": "reel:r1", "saw": "y"}], "name": "n"}, look_family=nat), pk)
    check(f"P17 a nationality ({nat}) is never a look family -> 'unclear'", c["look_family"] == "unclear", c["look_family"])
for fam in ("Latina", "East Asian", "White", "Wasian", "Black"):
    c = PM.checked(dict(good_v, look_family=fam), pk)
    check(f"P17b a broad look family ({fam}) is kept", c["look_family"] == fam, c["look_family"])
reads_x = {"amy": {"usable": True, "read_v": PM.READ_V, "hash": pk["hash"]},
           "old": {"usable": True, "read_v": "posmap-read-1", "hash": "h"},
           "gone": {"usable": True, "read_v": PM.READ_V, "hash": "h"},
           "moved": {"usable": True, "read_v": PM.READ_V, "hash": "stale"}}
cur = PM.current_reads(reads_x, {"amy": pk, "old": {"hash": "h"}, "moved": {"hash": "new"}})
check("P18 the map is built only from reads of this rulebook, for creators still watched, on their current pack",
      sorted(cur) == ["amy"], sorted(cur))
gV = {"MP1": {"members": ["a0", "a1", "a2"], "level": "group", "born_at": "2026-12-01T00:00:00Z", "status": "live", "name": "x", "name_by": "draft"},
      "MP2": {"members": ["b0", "b1", "b2"], "level": "group", "born_at": "2026-12-02T00:00:00Z", "status": "live", "name": "His", "name_by": "Vincent"}}
g4, _ = PM.apply_names(gV, {"groups": [{"id": "MP2", "name": "bot", "same_as": "MP1"}]})
check("P20 Vincent's name survives a merge even when his pile is the newer one", g4["MP1"]["name"] == "His" and g4["MP1"]["name_by"] == "Vincent", g4["MP1"])
piles = {"MP7": {"members": ["a0", "a1", "a2"], "level": "group", "born_at": "2026-12-03T00:00:00Z", "status": "live"},
         "MP8": {"members": ["b0", "b1", "b2"], "level": "group", "born_at": "2026-12-03T00:00:00Z", "status": "live"},
         "MP9": {"members": ["c0", "c1", "c2"], "level": "group", "born_at": "2026-12-03T00:00:00Z", "status": "live"}}
g5, ev5 = PM.reapply_merges(piles, [{"level": "group", "members": ["a0", "a1", "a2", "b0", "b1", "b2"]}])
check("P21 a merge the reader made is remembered: the next build keeps those creators in one pile (no paid re-merge)",
      len([g for g in g5 if g5[g]["level"] == "group"]) == 2 and any(set(r["members"]) == {"a0", "a1", "a2", "b0", "b1", "b2"} for r in g5.values()), g5)


# ------------------------------------------------------------------ P3 the answer check (evidence must exist)
good = {"evidence": [{"cite": "reel:r1", "saw": "asks him to pick her"}, {"cite": "bio", "saw": "Miami"}],
        "who_she_is": "a flirty girl who chooses him", "role_to_him": "she picks him", "presentation": "casual car selfies",
        "outfit_hair": "casual tops, long dark hair", "profile_read": "sends him to her highlights", "look_family": "Wasian",
        "age_band": "early 20s look", "name": "Car flirt who picks him", "meaning": "she chooses the viewer", "same_as": "new"}
c = PM.checked(good, pk)
check("P3 a read with real cites is usable", c["usable"] is True and c["evidence_n"] == 2, c)
bad = dict(good, evidence=[{"cite": "reel:zzz", "saw": "x"}, {"cite": "highlight:nope", "saw": "y"}])
c = PM.checked(bad, pk)
check("P3b cites that are not in her pack are dropped; under 2 real cites the read is unsure (not used)",
      c["usable"] is False and c["evidence_n"] == 0, c)
c = PM.checked(dict(good, age_band="16"), pk)
check("P3c an age band outside the adult bands becomes 'unclear' (silent)", c["age_band"] == "unclear", c["age_band"])
c = PM.checked(dict(good, look_family="Wasian"), pk)
check("P3d look family is open words ('Wasian' kept, not forced into a list)", c["look_family"] == "Wasian", c["look_family"])
c = PM.checked(dict(good, look_family=""), pk)
check("P3e no look family -> 'unclear'", c["look_family"] == "unclear", c["look_family"])
c = PM.checked(dict(good, name="one two three four five six seven eight nine"), pk)
check("P3f a name is at most 6 words", len(c["name"].split()) <= 6, c["name"])

# ------------------------------------------------------------------ P4 reads: once only, cost stop, failures never count
calls = []


def hook(parts, model, schema):
    calls.append(model)
    return json.dumps(good), {"promptTokenCount": 1000, "candidatesTokenCount": 200}


PM.CALL_HOOK = hook
packs = {"amy": pk}
r1 = PM.read_all(packs, [], "1", real=True)
check("P4 one call per creator, read stored", len(calls) == 1 and r1["read"] == 1 and PM.load()["reads"]["1"]["amy"]["usable"], r1)
r2 = PM.read_all(packs, [], "1", real=True)
check("P4b same pack, same pass -> not read again (once only)", len(calls) == 1 and r2["skipped"] == 1, r2)
r3 = PM.read_all(packs, [], "1", real=False)
check("P4c dry run calls nothing and prints the plan with an estimate", len(calls) == 1 and r3["dry"] and r3["est_usd"] >= 0, r3)


def broke(parts, model, schema):
    raise PM.NoCredit("Gemini paused by the owner: test run reached its cap")


PM.CALL_HOOK = broke
r4 = PM.read_all({"bob": dict(pk, handle="@bob", hash="h2")}, [], "2", real=True)
check("P4d the cap stops the run; the creator stays unread (never a zero vector)", r4["stopped"] and "bob" not in
      (PM.load()["reads"].get("2") or {}), r4)
PM.CALL_HOOK = hook

# ------------------------------------------------------------------ P5-P6 piles of every creator at once
rng = np.random.default_rng(3)


def blob(center, n, tag):
    return {f"{tag}{i}": np.asarray(center, np.float32) + rng.normal(0, 0.01, len(center)).astype(np.float32) for i in range(n)}


vecs = {**blob([1, 0, 0, 0], 4, "a"), **blob([0, 1, 0, 0], 4, "b"), **blob([0, 0, 1, 0], 2, "c")}
ids = sorted(vecs)
m = np.stack([vecs[i] for i in ids])
res = PM.pile(ids, m, {}, "2026-12-02T00:00:00Z", t_group=0.2, t_family=0.5)
fine = {g: r for g, r in res["groups"].items() if r["level"] == "group"}
check("P6 three tight blobs -> three groups", len(fine) == 3, {g: r["members"] for g, r in fine.items()})
st = {tuple(sorted(r["members"]))[0][0]: r["status"] for r in fine.values()}
check("P6b a group under 3 creators is 'forming', 3+ is 'live'", st == {"a": "live", "b": "live", "c": "forming"}, st)
res2 = PM.pile(ids, m, res["groups"], "2026-12-03T00:00:00Z", t_group=0.2, t_family=0.5)
check("P6c a rebuild keeps every id (stable ids by member overlap)", set(res2["groups"]) == set(res["groups"]), (sorted(res["groups"]), sorted(res2["groups"])))
check("P5 a creator with no usable read has no persona vector (excluded, never zero)", PM.persona_text({"usable": False}) is None, None)
cut = PM.choose_cut(m, 0.4)
lab_share = PM.max_share(m, cut)
check("P6d the cut is chosen without the answer key: biggest group at most the set share", lab_share <= 0.4, (cut, lab_share))

# ------------------------------------------------------------------ P7 the reader names each pile; "same as" merges
groups = {"MP1": {"members": ["a0", "a1", "a2"], "level": "group", "born_at": "2026-12-01T00:00:00Z", "status": "live"},
          "MP2": {"members": ["b0", "b1", "b2"], "level": "group", "born_at": "2026-12-02T00:00:00Z", "status": "live"},
          "MP3": {"members": ["c0", "c1", "c2"], "level": "group", "born_at": "2026-12-02T00:00:00Z", "status": "live",
                  "name": "His own name", "name_by": "Vincent"}}
ans = {"groups": [{"id": "MP1", "name": "Car flirt", "meaning": "she picks him", "same_as": "new"},
                  {"id": "MP2", "name": "Car flirt too", "meaning": "same idea", "same_as": "MP1"},
                  {"id": "MP3", "name": "Bot rename", "meaning": "x", "same_as": "new"}]}
g2, ev = PM.apply_names(groups, ans)
check("P7 'same as' merges the newer pile into the older id; the other id becomes an alias",
      "MP2" not in g2 and set(g2["MP1"]["members"]) == {"a0", "a1", "a2", "b0", "b1", "b2"} and "MP2" in g2["MP1"]["aliases"], g2.get("MP1"))
check("P7b the merge is an event with its counts", any(e["type"] == "merged" and e["into"] == "MP1" and e["from"] == ["MP2"] for e in ev), ev)
check("P7c the reader's plain name is saved with who named it", g2["MP1"]["name"] == "Car flirt" and g2["MP1"]["name_by"] == "reader", g2["MP1"])
check("P7d Vincent's name is never overwritten by the reader", g2["MP3"]["name"] == "His own name", g2["MP3"])
g3, ev3 = PM.apply_names(groups, {"groups": [{"id": "MP2", "name": "x", "same_as": "MP9"}]})
check("P7e 'same as' an id that does not exist is ignored (no merge, named)", "MP2" in g3 and not [e for e in ev3 if e["type"] == "merged"], ev3)
reads = {"a0": {"usable": True, "name": "Car flirt"}, "a1": {"usable": True, "name": "Car flirt"}, "a2": {"usable": True, "name": "Gym girl"}}
check("P7f with no namer the draft name is the members' most common reader name (name_by draft)",
      PM.draft_name(["a0", "a1", "a2"], reads) == "Car flirt", PM.draft_name(["a0", "a1", "a2"], reads))

# ------------------------------------------------------------------ P8-P9 look families: an open list that merges
lr = {"a": {"usable": True, "look_family": "Latina"}, "b": {"usable": True, "look_family": "latina "},
      "c": {"usable": True, "look_family": "Wasian"}, "d": {"usable": True, "look_family": "unclear"},
      "e": {"usable": False, "look_family": "White"}}
lf = PM.look_families(lr)
check("P9 the same family in different case merges; a new one ('Wasian') is its own family",
      sorted(lf["families"]) == ["latina", "wasian"] and sorted(lf["families"]["latina"]["members"]) == ["a", "b"], lf)
check("P9b 'unclear' is allowed and kept apart; an unusable read is not placed", lf["unclear"] == ["d"] and '"e"' not in json.dumps(lf), lf)

# ------------------------------------------------------------------ P10 scores (A66): market proof + our proof; views only score
reels = {"a0": [12.0, 1.0], "a1": [4.0], "a2": [0.5]}
sc = PM.scores({"MP1": {"members": ["a0", "a1", "a2"], "level": "group"}}, reels, ours={})
s1 = sc["MP1"]
check("P10 market proof: outlier rate (x >= 3) with its count, median x, creators", s1["market"]["outliers"] == 2 and
      s1["market"]["reels"] == 4 and s1["market"]["creators"] == 3, s1)
check("P10b no own result -> weight = market proof only, said so", s1["basis"] == "market only" and s1["weight"] == s1["market"]["outlier_rate"], s1)
sc2 = PM.scores({"MP1": {"members": ["a0", "a1", "a2"], "level": "group"}}, reels, ours={"MP1": {"rate": 1.0, "n": 3000}})
check("P10c with our result over its sample the weight blends both", sc2["MP1"]["basis"] == "market + ours" and
      sc2["MP1"]["weight"] > s1["weight"], sc2["MP1"])
sc3 = PM.scores({"MP1": {"members": ["a0", "a1", "a2"], "level": "group"}}, reels, ours={"MP1": {"rate": 1.0, "n": 10}})
check("P10d our result under its sample is not used (None, never zero)", sc3["MP1"]["basis"] == "market only" and
      sc3["MP1"]["ours"] is None, sc3["MP1"])

# ------------------------------------------------------------------ P11 the Analyst's disagreement is a note, never a block (A28)
items = [{"content_id": "ig:K1", "status": "accepted", "person_pick": {"by": "Vincent", "at": "2026-11-20"}},
         {"content_id": "ig:K2", "status": "accepted", "person_pick": {"by": "Elle", "at": "2026-11-21"}},
         {"content_id": "ig:K3", "status": "accepted", "person_pick": {"by": "Vincent", "at": "2026-11-21"}},
         {"content_id": "ig:K4", "status": "rejected"}]
fit = {"K1": {"icp": {"pass": False, "why": "seeks an opinion"}, "positioning": {"pass": True}},
       "K2": {"icp": {"pass": True}, "positioning": {"pass": True}}, "K4": {"icp": {"pass": False}}}
before = json.dumps(items, sort_keys=True)
notes = PM.analyst_notes(items, fit)
check("P11 a pick the Analyst fails is one 'disagree' note with the field and its why",
      notes["K1"]["kind"] == "disagree" and notes["K1"]["fields"] == ["icp"] and "opinion" in notes["K1"]["why"], notes.get("K1"))
check("P11b an agreeing read is an 'agree' note; no Analyst read = no note; not a pick = no note",
      notes["K2"]["kind"] == "agree" and "K3" not in notes and "K4" not in notes, sorted(notes))
check("P11c the pick itself is never changed (status stays accepted)", json.dumps(items, sort_keys=True) == before, None)
check("P11d the note never says block", all(n.get("blocks") is False for n in notes.values()), notes)

# ------------------------------------------------------------------ P12 her persona version 1 from what is live (A38)
models_doc = {"models": {"M1": {"id": "M1", "name": "Scarlett", "offer_source": "business_state"}}}
looks_doc = {"models": {"M1": {"codes": {"persona": "everyday", "face": "soft", "build": "slim", "chest": "large",
                                         "hair_colour": "light_brown", "hair_length": "long"}, "by": "Vincent"}}, "fixed": {}}
brand_doc = {"cores": [{"id": "BC-01", "never_change_without_instruction": ["Scarlett identity-lock-v1 face", "long honey-brown hair with bangs"]}]}
own_doc = {"accounts": {"s.one": {"model": "M1", "snaps": [{"day": "2026-11-30", "bio": "Hi cutie", "link": "https://l.ink/a",
                                                               "highlights": [], "pinned": [], "grid": [{"code": "G1", "type": "reel"}],
                                                               "avatar": {"file": "s.one/a.jpg"}, "has_story": False}]},
                        "other": {"model": "M2", "snaps": [{"day": "2026-11-30", "bio": "not hers"}]}}}
e = PM.seed_v1("M1", models_doc, looks_doc, brand_doc, own_doc)
check("P12 version 1 = what is live: look record, hair from her brand core, profile as the daily read saw it",
      e["n"] == 1 and e["half"] == "first" and e["fields"]["hairstyle"] == "long honey-brown hair with bangs" and
      e["profile_by_account"]["s.one"]["bio"] == "Hi cutie" and e["look"]["build"] == "slim", e)
check("P12b no new text: a field not on record stays empty (wardrobe, hair_ref)", e["fields"]["wardrobe"] == "" and
      e["fields"]["hair_ref"] == "", e["fields"])
check("P12c another model's account never enters her version", "other" not in e["profile_by_account"], e["profile_by_account"])
check("P12d face/body are carried as locked, never as a lever", e["locked"] == ["face", "build", "chest", "ethnic", "age"], e.get("locked"))
check("P12e the seed is staged (not written to models.json)", e["staged"] is True and not (TMP / "models.json").exists(), e.get("staged"))

# ------------------------------------------------------------------ P13 exam input + shadow
eg = {"MPF1": {"level": "family", "members": ["x", "y"]}, "MP1": {"level": "group", "members": ["x"], "parent": "MPF1"},
      "MP2": {"level": "group", "members": ["y"], "parent": "MPF1"}}
ei = PM.exam_input(eg)
check("P13 exam input: each creator's family and group", ei == {"x": {"family": "MPF1", "group": "MP1"}, "y": {"family": "MPF1", "group": "MP2"}}, ei)
check("P13b shadow: the switch persona_open is off by default", PM.is_on() is False, PM.is_on())

# ------------------------------------------------------------------ P14 the namer and the all-at-once sort (one call each)
seen = {}


def namer_hook(parts, model, schema):
    seen["prompt"] = parts[0]["text"]
    return json.dumps({"groups": [{"id": "MP2", "name": "Same car flirt", "meaning": "m", "same_as": "MP1"}]}), {}


PM.CALL_HOOK = namer_hook
rd = {h: {"usable": True, "name": "n " + h, "meaning": "m"} for h in ["a0", "a1", "a2", "b0", "b1", "b2", "c0", "c1", "c2"]}
gN, evN = PM.name_piles(groups, rd, real=True)
check("P14 the namer sees every pile at once and its merge is applied", "MP2" not in gN and "MP1" in seen["prompt"] and
      "MP3" in seen["prompt"], sorted(gN))
check("P14b the namer prompt shows no persona list", not any(b in seen["prompt"].lower() for b in banned), None)


def sort_hook(parts, model, schema):
    return json.dumps({"groups": [{"name": "Car flirts", "meaning": "m", "members": ["a0", "a1", "zz"], "family": "Flirts"},
                                  {"name": "Gym", "meaning": "m", "members": ["a1", "b0"], "family": "Flirts"}]}), {}


PM.CALL_HOOK = sort_hook
so = PM.sort_all(rd, real=True)
check("P14c all-at-once sort: unknown handles dropped, a creator sits in one group only (first)",
      so["groups"]["S1"]["members"] == ["a0", "a1"] and so["groups"]["S2"]["members"] == ["b0"], so)
check("P14d its families are the reader's own words, members unioned", sorted(so["families"]["Flirts"]["members"]) == ["a0", "a1", "b0"], so)
PM.CALL_HOOK = hook

# P19 the run: refuses without a test-run name; stops at its own cap; a stopped pass makes no Pro call and still writes its record
PM.packs_live = lambda: {"amy": pk, "bob": dict(pk, handle="@bob", hash="hb")}
os.environ.pop("GEMINI_TEST_RUN", None)
calls.clear()
rc = PM.main(["x", "run"])
check("P19 'run' refuses without GEMINI_TEST_RUN and calls nothing", rc == 2 and calls == [], (rc, calls))
d0 = PM.load()
d0["reads"] = {}
PM.save(d0)
r5 = PM.read_all({"amy": pk, "bob": dict(pk, handle="@bob", hash="hb")}, [], "9", real=True, cap=0.0005)
check("P19b the run's own cap stops it (read 1, then stopped on the cap)", r5["read"] == 1 and "cap" in (r5["stopped"] or ""), r5)
pro_calls = []


def cap_hook(parts, model, schema):
    pro_calls.append(model)
    if model == PM.MODEL_READ:
        raise PM.NoCredit("Gemini 402: test run reached its cap")
    return json.dumps({"groups": []}), {}


PM.CALL_HOOK = cap_hook
d0 = PM.load()
d0["reads"] = {}
PM.save(d0)
os.environ["GEMINI_TEST_RUN"] = "unit-test"
rc = PM.main(["x", "run"])
os.environ.pop("GEMINI_TEST_RUN", None)
check("P19c a stopped pass -> no Pro namer or sort call, and the run record is still written",
      PM.MODEL_NAME not in pro_calls and PM.load()["runs"] and PM.load()["runs"][-1]["result"]["pass1"]["stopped"], (pro_calls, PM.load()["runs"][-1:]))
PM.CALL_HOOK = hook

print()
print("FAILED: " + ", ".join(fails) if fails else "ALL OK")
sys.exit(1 if fails else 0)
