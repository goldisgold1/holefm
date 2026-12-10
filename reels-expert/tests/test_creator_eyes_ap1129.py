"""ap1129 F (owner Nov 28: "every candidate must be screened on her profile grid, her Reels and her bio"; "he does not approve
creators, the machine checks itself"): creator_screen gets eyes. Her recent Reels (paid Reels reader) are fingerprinted with the
nightly fingerprint code (pictures only, CLIP) and measured against the market-map groups we source from and the approved creators'
sourced Reels; her grid is read (Reels / carousels / photos, solo woman on camera) with local models only; the kind rests on evidence
(paid platform from the bio link or its one-hop page, bio and caption words; AI-vs-real never guessed without a proof); a highlight-only
link is said plainly; an age-restricted or unreadable profile is skipped with the reason and counted; creator_feed reads Reels only
inside its caps, only for candidates that clear the cheap bars first, and has a follower ceiling. Stubs only, temp state dirs, no
network, no models. Usage: python tests/test_creator_eyes_ap1129.py"""
import json
import os
import sys
import tempfile
import types
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

TMP = Path(tempfile.mkdtemp(prefix="eyes-"))
for k in ("APIFY_STATE_DIR", "CREATOR_FEED_STATE_DIR", "CREATOR_SCREEN_STATE_DIR", "UPBANK_STATE_DIR", "SOURCING_STATE_DIR",
          "FINGERPRINTS_STATE_DIR", "MARKET_SPACE_STATE_DIR"):
    os.environ[k] = str(TMP)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
sys.modules.setdefault("problems", types.SimpleNamespace(log=lambda **k: {"id": "P"}))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


import creator_screen as CS  # noqa: E402
import creator_feed as CF  # noqa: E402
import apify_intake as AI  # noqa: E402
import fingerprints as FP  # noqa: E402
import upstream_switches as US  # noqa: E402
import sourcing as SO  # noqa: E402

D = 8
E = np.eye(D, dtype=np.float32)


def unit(v):
    v = np.asarray(v, np.float32)
    return v / np.linalg.norm(v)


def near(i, j=None, w=0.15):
    v = E[i].copy()
    if j is not None:
        v = v + w * E[j]
    return unit(v)


# ---------------------------------------------------------------- 1. the reference and the Reels measure (pure)
BASE = {"vec": {"a1": near(0, 1), "a2": near(0, 2), "b1": near(0, 3), "b2": near(0, 4), "x1": near(5), "x2": near(5, 6),
                "z1": near(7)},
        "owner": {"a1": "ann", "a2": "ann", "b1": "bea", "b2": "bea", "x1": "xen", "x2": "xen", "z1": "zed"},
        "groups": {"G1": ["a1", "a2", "b1", "b2"], "G2": ["x1", "x2"], "G3": ["z1"]},
        "sourced": {"a1", "b1"}, "approved": {"ann", "bea", "xen"}}
ref = CS.reference(base=BASE)
check("R1 groups we source from = live map groups holding a sourced Reel (G1 only; G2 has none, G3 none)", sorted(ref["groups"]) == ["G1"],
      sorted(ref["groups"]))
check("R2 the creator reference = sourced Reels of approved creators only", sorted(ref["sourced_owner"]) == ["ann", "bea"], ref["sourced_owner"])
rr = CS.reels_relevance([near(0, 5), near(0, 6), near(0, 1), near(0, 2)], ref)
check("R3 her Reels close to G1: high group closeness, nearest group G1, n counted", rr["n"] == 4 and rr["group_close"] > 0.9
      and rr["near_group"] == "G1", rr)
rf = CS.reels_relevance([near(5), near(6), near(7)], ref)
check("R4 her Reels far from every sourced group: low closeness", rf["group_close"] < 0.2, rf)
lo = CS.reference(exclude_creator="ann", base=BASE)
check("R5 leave-one-out: her own Reels are not in the reference she is scored against",
      "ann" not in lo["sourced_owner"] and "G1" in lo["groups"], lo["sourced_owner"])
lo2 = CS.reference(exclude_creator="bea", base=dict(BASE, sourced={"b1"}))
check("R6 ... and a group whose only sourced Reel was hers is no longer a group we source from", lo2["groups"] == {}, sorted(lo2["groups"]))
check("R7 no Reels = nothing measured (n 0, closeness None)", CS.reels_relevance([], ref)["group_close"] is None)

Y, N = CS.REL["yes"], CS.REL["no"]
check("R8 the bar is labelled and ordered (no < yes, with the measure named and where it was measured)",
      isinstance(Y, float) and isinstance(N, float) and N < Y and CS.REL["measure"] == "group_close" and CS.REL.get("basis"), CS.REL)
v, why = CS.relevance_verdict({"n": 5, "group_close": Y + 0.01})
check("R9 enough Reels at or above the yes bar = relevant yes, with the number and the bar in the reason", v == "yes" and f"{Y:g}" in why, (v, why))
v, why = CS.relevance_verdict({"n": 5, "group_close": N - 0.01})
check("R10 below the no bar = no", v == "no", (v, why))
v, why = CS.relevance_verdict({"n": 5, "group_close": (Y + N) / 2})
check("R11 between the bars = unclear (said so)", v == "unclear" and "between" in why, (v, why))
v, why = CS.relevance_verdict({"n": CS.REL["min_reels"] - 1, "group_close": 0.99})
check("R12 too few Reels read = unclear, never yes", v == "unclear" and "Reels" in why, (v, why))
v, why = CS.relevance_verdict({"n": 6, "group_close": Y + 0.05}, {"n": 12, "solo_woman_share": 0.1})
check("R13 close Reels but her grid shows almost no solo woman on camera = unclear (grid guard)", v == "unclear" and "grid" in why, (v, why))

# ---------------------------------------------------------------- 2. the grid read (local zero-shot, stubbed text vectors)
CS.TEXT_VEC_HOOK = lambda prompts: np.stack([E[i] for i in range(len(prompts))])   # prompt i = axis i
labels = CS.grid_people(np.stack([E[0], E[0], E[1], E[3]]))
check("G1 zero-shot people labels follow the prompts' order", labels == [CS.PEOPLE[0][0], CS.PEOPLE[0][0], CS.PEOPLE[1][0], CS.PEOPLE[3][0]],
      labels)
posts = [{"type": "Video"}, {"type": "Video"}, {"type": "Sidecar"}, {"type": "Image"}]
g = CS.grid_read(posts, labels)
check("G2 grid shares: 2 Reels, 1 carousel, 1 photo of 4; solo woman 2 of 4", g["n"] == 4 and g["reels_share"] == 0.5
      and g["carousel_share"] == 0.25 and g["photo_share"] == 0.25 and g["solo_woman_share"] == 0.5, g)
g0 = CS.grid_read(posts, None)
check("G3 no pictures readable: the type shares still count, the people read says it was not done", g0["solo_woman_share"] is None
      and g0["reels_share"] == 0.5 and "not" in (g0.get("people_note") or ""), g0)

# ---------------------------------------------------------------- 3. the kind, from evidence only
base_c = {"handle": "k", "bio": "", "external_url": "", "highlights": None, "grid": [{"type": "Video"}] * 4, "reels": 4}
s = CS.screen(dict(base_c, bio="check my highlights 🔗"), close_min=0.8)
check("K1 bio points at a highlight, highlights unread: unclear, 'link may be in a highlight: not readable without a logged-in read'",
      s["kind"] == "unclear" and any("link may be in a highlight: not readable without a logged-in read" in r for r in s["reasons"]), s["reasons"])
s = CS.screen(dict(base_c, reels_read={"n": 6, "group_close": Y + 0.02, "captions": ["new set on my onlyfans 💕"]}), close_min=0.8)
check("K2 a paid platform named in her Reel captions counts as evidence (onlyfans, 'reel caption' in the reason)",
      s["kind"] == "onlyfans" and any("reel caption" in r for r in s["reasons"]), s["reasons"])
s = CS.screen(dict(base_c, external_url="https://fanvue.com/k", reels_read={"n": 6, "group_close": Y + 0.02, "captions": []}), close_min=0.8)
check("K3 a Fanvue bio link = ai, and relevance now comes from her Reels (yes)", s["kind"] == "ai" and s["relevant"] == "yes"
      and any("Reels" in r and "group" in r for r in s["reasons"]), s)
s = CS.screen(dict(base_c, bio="gym, travel, coffee", reels_read={"n": 6, "group_close": Y + 0.02, "captions": ["morning run"]}), close_min=0.8)
check("K4 no paid hint anywhere readable but highlights unread: still unclear (never 'real' by guess), highlight line said",
      s["kind"] == "unclear" and any("link may be in a highlight" in r for r in s["reasons"]), s["reasons"])
check("K5 the AI-vs-real call is never made from pictures (no labelled set): said in the reasons when the kind is unclear",
      any("AI-made" in r for r in s["reasons"]), s["reasons"])
s = CS.screen(dict(base_c, read={"status": "restricted", "why": "Instagram shows this profile only to signed-in adults"}), close_min=0.8)
check("K6 an age-restricted profile: skipped with the reason, kind and relevance unclear, flagged for the count",
      s.get("skipped") and "age-restricted" in s["skipped"] and s["kind"] == "unclear" and s["relevant"] == "unclear", s)
s = CS.screen(dict(base_c, bio="16 | high school", read={"status": "ok"}), close_min=0.8)
check("K7 the adults-only rule still comes first", s.get("rejected") is True, s)
s = CS.screen(dict(base_c, closeness=0.9), close_min=0.8)
check("K8 without a Reels read the old look closeness still decides (watched creators keep working)", s["relevant"] == "yes", s)

s = CS.screen(dict(base_c, bio="Brooke Monk Fanpage 💕 #1 Fanpage DM for Promo",
                   reels_read={"n": 6, "group_close": Y + 0.05, "captions": []}), close_min=0.8)
check("K9 a fan / repost page is not a creator: relevant no, said so, even when its Reels look close", s["relevant"] == "no"
      and any("fan" in r.lower() and "page" in r.lower() for r in s["reasons"]), s)
pg = CS._read_page(200, "https://www.someone.boo/", b'<html><a href="https://cdn.other.net/app">x</a></html>')
check("K10 an own-site / hub page with under 3 readable outbound links is 'not readable without JavaScript', never 'no paid platform'",
      pg["status"] == "no_links", pg)

# ---------------------------------------------------------------- 4. eyes(): fetch + embed through the fingerprint code (stubbed)
VEC_OF = {b"close": near(0, 1), b"far": near(7), b"solo": E[0]}
FP.IMG_FETCH_HOOK = lambda url: url.split("/")[-1].encode() if "dead" not in url else None
FP.IMAGE_HOOK = lambda paths: np.stack([VEC_OF.get(Path(p).read_bytes(), E[2]) for p in paths])
CS.REF_HOOK = lambda: ref
CS.TEXT_VEC_HOOK = lambda prompts: np.stack([E[i] for i in range(len(prompts))])
reel_items = [{"shortCode": f"r{i}", "type": "Video", "displayUrl": "https://cdn/x/close", "caption": "hi"} for i in range(5)] + \
             [{"shortCode": "rd", "type": "Video", "displayUrl": "https://cdn/dead"}]
prof = {"latest": [{"code": f"p{i}", "type": "Video", "img": "https://cdn/solo"} for i in range(6)]}
ey = CS.eyes(reel_items, prof)
check("E1 eyes: 5 of 6 Reel covers fetched + fingerprinted (a dead link is counted, not guessed)", ey["reels_read"]["n"] == 5
      and ey["reels_read"]["covers_failed"] == 1 and ey["reels_read"]["group_close"] > 0.9, ey["reels_read"])
check("E2 eyes: the grid read from the profile's posts (6 Reels, all solo woman)", ey["grid_read"]["n"] == 6
      and ey["grid_read"]["solo_woman_share"] == 1.0 and ey["grid_read"]["reels_share"] == 1.0, ey["grid_read"])
check("E3 no temp picture is left behind", not list(TMP.glob("**/eyes-*/*.jpg")) and not any(Path(tempfile.gettempdir()).glob("cs-eyes-*/*.jpg")))
ey2 = CS.eyes([{"error": "no_items", "errorDescription": "Empty or private data for provided input"}], prof)
check("E4 the Reels reader returned none: her profile's own video posts are used, and that is said", ey2["reels_read"]["n"] == 6
      and "profile" in ey2["reels_read"]["source"], ey2["reels_read"])

# ---------------------------------------------------------------- 5. apify_intake: errors in the readers' items
check("A1 an error item names the handle and the reason", AI.item_error({"inputUrl": "https://www.instagram.com/abc", "error": "restricted_page",
                                                                          "errorDescription": "Age restricted"}) == ("abc", "Age restricted"))
check("A2 a normal item is not an error", AI.item_error({"username": "abc", "followersCount": 3}) is None)

# ---------------------------------------------------------------- 6. creator_feed: Reels read inside the caps, ceiling, restricted count
SO._log_adds = lambda *a, **k: None
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
AI._now = lambda: NOW
AI.settings = lambda: dict(AI.DEFAULTS)
AI.RUN_COST_HOOK = None
CS.FETCH_HOOK = lambda url: (_ for _ in ()).throw(TimeoutError("no network in tests"))
US.RULES = TMP / "no_rules.json"
(TMP / "sourcing.json").write_text(json.dumps({"handles": {"vin1": {"handle": "vin1", "added_by": "Vincent", "followers": 900}}, "reels": {}}))
acc = lambda h: {"Account": f"https://instagram.com/{h}", "Followers Count": 1, "Biography": "", "External URL": "N/A"}  # noqa: E731
FOL = {"good": 50000, "huge": 9_000_000, "small": 900, "agey": 40000, "priv": 30000}
calls = []


def hook(actor, payload, m):
    calls.append((actor, payload))
    if actor == CF.ACTOR:
        return [acc(h) for h in ("good", "huge", "small", "agey", "priv")][:m]
    if actor == AI.settings()["apify_reel_actor"]:
        return [{"shortCode": f"{h}{i}", "type": "Video", "ownerUsername": h, "displayUrl": "https://cdn/x/close",
                 "caption": "my fansly 💕"} for h in payload["username"] for i in range(int(payload["resultsLimit"]))][:m]
    out = []
    for h in payload["usernames"]:
        if h == "agey":
            out.append({"inputUrl": f"https://www.instagram.com/{h}", "error": "restricted_page", "errorDescription": "Age restricted profile"})
            continue
        out.append({"username": h, "biography": "", "followersCount": FOL[h], "externalUrl": "", "private": h == "priv",
                    "latestPosts": [{"displayUrl": "https://cdn/solo", "type": "Video", "shortCode": f"{h}p{i}"} for i in range(6)]})
    return out[:m]


AI.CALL_HOOK = hook
r = CF.run(by_hand=True, now=NOW)
doc = json.loads((TMP / "creator_feed.json").read_text())
reel_asked = [h for a, p in calls if a == AI.settings()["apify_reel_actor"] for h in p["username"]]
check("F1 Reels are read only for candidates that clear the cheap bars (public, not restricted, followers inside floor and ceiling)",
      reel_asked == ["good"], reel_asked)
check("F2 her screen now has relevance from her Reels (yes) and kind onlyfans from her Reel captions",
      doc["candidates"]["good"]["screen"]["relevant"] == "yes" and doc["candidates"]["good"]["screen"]["kind"] == "onlyfans",
      doc["candidates"]["good"]["screen"])
check("F3 the age-restricted profile is skipped with the reason and counted in the run", "agey" in (r.get("restricted") or {})
      and "restricted" in (doc["candidates"]["agey"]["screen"].get("skipped") or ""), (r.get("restricted"), doc["candidates"]["agey"]))
check("F4 the follower ceiling is one labelled config value and stops the huge account", isinstance(CF.CFG["auto_max_followers"], int)
      and any("ceiling" in w for w in doc["candidates"]["huge"]["auto_add"]["why"]), doc["candidates"]["huge"].get("auto_add"))
check("F4b a candidate whose Reels were not paid for says why in her relevance (over the ceiling: not measured)",
      any("not measured" in x and "ceiling" in x for x in doc["candidates"]["huge"]["screen"]["reasons"]), doc["candidates"]["huge"]["screen"])
check("F5 the Reels read is counted in the run's spend (related + profile + reels)", abs(r["usd"] - round(5 * 0.01 + 5 * 0.0026 + 0.001
      + CF.CFG["reels_per_candidate"] * 0.0026, 4)) < 1e-6 and any(s["what"] == "reels" for s in doc["spend"]), (r["usd"], doc["spend"]))
check("F6 the by-hand run adds nobody but records she would be added", r["added"] == [] and "good" in r["would_add"], r)
calls.clear()
r2 = CF.run(by_hand=True, now=NOW, max_usd=0.001)
check("F7 a run whose cap cannot pay the Reels read reads none and says so", not [1 for a, p in calls if a == AI.settings()["apify_reel_actor"]], calls)
rs = CF.rescreen(["good", "agey"], max_usd=0.5, now=NOW)
check("F8 rescreen: given waiting candidates get a fresh profile read + eyes inside the caps, the result says what moved",
      rs["rescreened"] == ["good", "agey"] and "moves" in rs, rs)
before = json.loads((TMP / "creator_feed.json").read_text())["spend"]
US.on = lambda name: name == "creator_feed"
r3 = CF.run(now=NOW, max_seeds=0, max_adds=1)
check("F9 switch on, max_adds 1: at most one add, through the machine add path", r3["added"] == ["good"], r3)
src = json.loads((TMP / "sourcing.json").read_text())
check("F10 her Sourcing row carries the screen evidence (kind, relevance measure)", src["handles"]["good"]["added_by"] == CF.MACHINE
      and src["handles"]["good"]["auto"]["kind"] == "onlyfans", src["handles"]["good"])
u = CF.remove("good", "proof undo")
src = json.loads((TMP / "sourcing.json").read_text())
check("F11 undo: soft-removed by the machine, row kept", u["sourcing"] == "removed" and src["handles"]["good"].get("removed_at"), u)
d = json.loads((TMP / "creator_feed.json").read_text())
d["candidates"]["fanp"] = {"handle": "fanp", "via": ["vin1"], "status": "waiting", "tries": 1, "followers": 40000, "videos": 6,
                           "bio": "Brooke Fanpage, DM for promo", "eyes": {"reels_read": {"n": 6, "group_close": Y + 0.05, "captions": []}},
                           "screen": {"kind": "unclear", "relevant": "yes"}}
(TMP / "creator_feed.json").write_text(json.dumps(d))
n = len(calls)
rf = CF.refresh(now=NOW)
d = json.loads((TMP / "creator_feed.json").read_text())
check("F12 refresh: stored candidates are screened again from what is stored (no paid call, tries kept); the fan page is now no",
      len(calls) == n and d["candidates"]["fanp"]["screen"]["relevant"] == "no" and d["candidates"]["fanp"]["tries"] == 1
      and rf["moves"].get("fanp") == "unclear/yes -> unclear/no", (rf, d["candidates"]["fanp"]["screen"]))
check("F13 Reels readable = the most of her profile's video posts and the Reels the Reels reader gave (fingerprinted)",
      CF._videos({"latest": [{"type": "Video"}, {"type": "Image"}]}, {"reels_read": {"n": 6}}) == 6
      and CF._videos({"latest": [{"type": "Video"}] * 4}, None) == 4 and CF._videos(None, None) is None)
# ---------------------------------------------------------------- 7. lead decision Nov 28: the kind is a label, not a gate
G_OK = {"n": 12, "people_n": 12, "solo_woman_share": 0.8}
W = lambda **k: {**{"handle": "w", "via": ["vin1"], "followers": 50000, "videos": 6, "private": False, "reels_close": Y + 0.05,  # noqa: E731
                    "eyes": {"reels_read": {"n": 6, "group_close": Y + 0.05}, "grid_read": G_OK},
                    "screen": {"kind": "unclear", "relevant": "yes"}}, **k}
ok, why = CF.would_add(W())
check("W1 relevant yes on her Reels + grid guard met + inside the follower range + public: added with kind 'unclear' recorded",
      ok is True and "unclear" in why[0] and "not a gate" in why[0], (ok, why))
ok, why = CF.would_add(W(eyes={"reels_read": {"n": 6, "group_close": Y + 0.05}, "grid_read": {"n": 2, "people_n": 2, "solo_woman_share": 1.0}}))
check("W2 grid guard not met (fewer than grid_min_posts pictures read): not added, grid named", ok is False and any("grid" in w for w in why), why)
ok, why = CF.would_add(W(eyes=None, reels_close=None, closeness=0.95))
check("W3 relevant yes from look closeness only (no Reels read): not added, the Reels bar named", ok is False
      and any("Reels bar" in w for w in why), why)
ok, why = CF.would_add(W(screen={"kind": "unclear", "relevant": "no"}))
check("W4 relevant no (a fan / repost page, or far Reels): not added", ok is False, why)
ok, why = CF.would_add(W(followers=2_000_000))
check("W5 over the follower ceiling: not added", ok is False and any("ceiling" in w for w in why), why)
ok, why = CF.would_add(W(screen={"kind": None, "relevant": "no", "rejected": True}))
check("W6 an under-18 hint is still rejected for good", ok is False, why)
ok, why = CF.would_add(W(private=True))
check("W7 a private account is not added", ok is False and any("private" in w for w in why), why)
s = CS.screen({"handle": "q", "bio": "hi", "highlights": None, "grid": None, "reels": None,
               "reels_read": {"n": 6, "group_close": Y + 0.05, "captions": []}}, close_min=0.8)
check("W8 a screen with her Reels read never says 'no grid or Reels were read'", not any("no grid or Reels" in r for r in s["reasons"]), s["reasons"])
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
