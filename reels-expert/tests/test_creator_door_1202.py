"""C-SL02 (Vincent Nov 30: "the her reel look like ours is dumb cause we are sourcing for all models"; his "true true" to the loose
door + fast exit; decision A29): the creator door. With switch creator_door on, the machine adds a candidate when she passes the door:
one woman on her grid, a funnel sign (a bio link to a link page, a paid page, a chat link or her own site, read by its ADDRESS only;
or a paid-page hint in her bio, highlight titles or Reel captions), the right size (followers between the floor and the ceiling,
3+ Reels readable), public, readable, not a fan / repost page; the existing adults-only reject stays as it is. "Looks like ours"
(her Reels closeness to the map) is recorded as a label, never a gate. Switch off (default): the look bar acts as before and the
door's verdict is recorded beside it on every candidate (a silent run). Stubs only, temp state dirs, no network, no Apify.
Usage: python tests/test_creator_door_1202.py"""
import json, os, sys, tempfile, types
from datetime import datetime, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="door-"))
for k in ("APIFY_STATE_DIR", "CREATOR_FEED_STATE_DIR", "CREATOR_SCREEN_STATE_DIR", "UPBANK_STATE_DIR", "SOURCING_STATE_DIR"):
    os.environ[k] = str(TMP)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
sys.modules.setdefault("problems", types.SimpleNamespace(log=lambda **k: {"id": "P"}))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


import creator_feed as CF  # noqa: E402
import apify_intake as AI  # noqa: E402
import creator_screen as CS  # noqa: E402
import upstream_switches as US  # noqa: E402
import sourcing as SO  # noqa: E402
import fingerprints as FP  # noqa: E402
import numpy as np  # noqa: E402

# her pictures: a handle with "far" in it looks far from the one map group; everyone else close. Every picture reads as one woman.
FP.IMG_FETCH_HOOK = lambda url: url.rsplit("/", 1)[-1].encode()
FP.IMAGE_HOOK = lambda paths: np.stack([np.eye(8, dtype=np.float32)[7 if b"far" in open(p, "rb").read() else 0] for p in paths])
CS.TEXT_VEC_HOOK = lambda prompts: np.eye(8, dtype=np.float32)[:len(prompts)]
CS.REF_HOOK = lambda: {"groups": {"G1": np.eye(8, dtype=np.float32)[0]}, "gids": ["G1"], "G": np.eye(8, dtype=np.float32)[:1],
                       "S": None, "sourced_owner": [], "meta": {}}
AI.settings = lambda: dict(AI.DEFAULTS)
AI.RUN_COST_HOOK = None
fetched = []
CS.FETCH_HOOK = lambda url: (fetched.append(url), (_ for _ in ()).throw(TimeoutError("no network in tests")))[1]
US.RULES = TMP / "no_rules.json"
SO._log_adds = lambda hs, person, out, target, words="": None
NOW = datetime(2026, 12, 2, 1, 0, tzinfo=timezone.utc)
AI._now = lambda: NOW
check("A0 sourcing in this test reads the temp dir, never the live file", SO.STORE == TMP / "sourcing.json", SO.STORE)


def screen(**kw):
    base = {"handle": "x", "bio": "", "external_url": "", "highlights": None, "grid": None, "reels": None, "closeness": None,
            "on_map_reels": None, "link_stickers": []}
    base.update(kw)
    return CS.screen(base)


# ---- the funnel sign, read by the address only (creator_screen)
s = screen(external_url="https://linktr.ee/amy")
check("P1 a link page (hub) in her bio is a funnel sign",
      [x["sign"] for x in (s.get("funnel") or {}).get("signs") or []] == ["hub"], s.get("funnel"))
s = screen(external_url="https://youtube.com/@amy")
check("P2 a social link only (YouTube) is no funnel sign", (s.get("funnel") or {}).get("signs") == [], s.get("funnel"))
s = screen(external_url="", bio="my OF below")
check("P3 no link, but a paid-page hint in her bio is a funnel sign",
      [x["sign"] for x in (s.get("funnel") or {}).get("signs") or []] == ["onlyfans"], s.get("funnel"))
s = screen(external_url="abbykbaee.com")
check("P4 her own site is a funnel sign (a bridge page often sits on its own address)",
      [(x["sign"], x["what"]) for x in (s.get("funnel") or {}).get("signs") or []] == [("site", "abbykbaee.com")], s.get("funnel"))
s = screen(external_url="https://beacons.ai/amy", link_follow={"status": "fail", "why": "TimeoutError"})
check("P5 the door reads the address: a link page that could not be opened is still a funnel sign",
      [x["sign"] for x in (s.get("funnel") or {}).get("signs") or []] == ["hub"], s.get("funnel"))
s = screen(external_url="https://t.me/amy")
check("P6 a chat link (Telegram) is a funnel sign", [x["sign"] for x in (s.get("funnel") or {}).get("signs") or []] == ["chat"],
      s.get("funnel"))
s = screen(bio="fan page of amy, reposts daily", external_url="https://linktr.ee/amyfans")
check("P7 a fan / repost page is marked (fan_page)", s.get("fan_page") is True, s)
s = screen(bio="just me", external_url="https://instagram.com/amy2")
check("P8 an Instagram link says nothing (no funnel sign)", (s.get("funnel") or {}).get("signs") == [], s.get("funnel"))


# ---- the door verdict (creator_feed.door), pure on a stored candidate record
def cand(**kw):
    c = {"handle": "amy", "via": ["vin1"], "followers": 50000, "videos": 6, "private": False, "reels_close": 0.40, "closeness": None,
         "screen": {"kind": "unclear", "relevant": "no", "reasons": [], "rejected": None, "skipped": None, "fan_page": False,
                    "funnel": {"signs": [{"where": "bio link", "sign": "hub", "what": "linktr.ee"}]}},
         "eyes": {"reels_read": {"n": 6, "group_close": 0.40}, "grid_read": {"n": 12, "people_n": 12, "solo_woman_share": 0.9}}}
    for k, v in kw.items():
        if k in ("screen", "eyes"):
            c[k] = {**c[k], **v}
        else:
            c[k] = v
    return c


ok, why = CF.door(cand())
check("D1 she passes the door although her Reels look far from ours (looks like ours = no): a label, not a gate",
      ok is True and "looks like ours: no" in why[0] and "label" in why[0], (ok, why))
ok, why = CF.would_add(cand())
check("D1b the look bar (switch off) would NOT add the same girl: her Reels are far", ok is False, (ok, why))
ok, why = CF.door(cand(screen={"funnel": {"signs": []}}))
check("D2 no funnel sign: not through the door, and it says why", ok is False and any("funnel sign" in w for w in why), (ok, why))
ok, why = CF.door(cand(eyes={"grid_read": {"n": 12, "people_n": 12, "solo_woman_share": 0.1}}))
check("D3 her grid does not show one woman (10%): not through the door", ok is False and any("one woman" in w for w in why), (ok, why))
ok, why = CF.door(cand(eyes={"grid_read": {"n": 2, "people_n": 2, "solo_woman_share": 1.0}}))
check("D3b too few grid pictures read to tell: not through the door (waits)", ok is False and any("one woman" in w for w in why), (ok, why))
ok, why = CF.door(cand(followers=5000))
check("D4 too small (under the follower floor): not through the door", ok is False and any("followers" in w for w in why), (ok, why))
ok, why = CF.door(cand(followers=2_000_000))
check("D5 too big (over the follower ceiling): not through the door", ok is False and any("ceiling" in w for w in why), (ok, why))
ok, why = CF.door(cand(videos=2))
check("D6 fewer than 3 Reels readable: not through the door", ok is False and any("Reels readable" in w for w in why), (ok, why))
ok, why = CF.door(cand(private=True))
check("D7 a private account: not through the door", ok is False and any("private" in w for w in why), (ok, why))
ok, why = CF.door(cand(screen={"skipped": "not readable logged out"}))
check("D8 an unreadable profile: not through the door", ok is False and any("skipped" in w for w in why), (ok, why))
ok, why = CF.door(cand(screen={"fan_page": True}))
check("D9 a fan / repost page: not through the door", ok is False and any("fan" in w for w in why), (ok, why))
ok, why = CF.door(cand(screen={"rejected": True}))
check("D10 a screen rejected for good stays out", ok is False, (ok, why))
ok, why = CF.door(cand(seeds=None, via=["vin1"], screen={"relevant": "unclear"}))
check("D11 one seed is enough (seed count is not part of the door)", ok is True, (ok, why))

# ---- a whole run on stubs: switch off = silent run (old bar acts, door recorded); switch on = the door acts
SRC = {"handles": {"vin1": {"handle": "vin1", "added_by": "Vincent", "followers": 900}}, "reels": {}}
(TMP / "sourcing.json").write_text(json.dumps(SRC))
(TMP / "fingerprints").mkdir(exist_ok=True)
acc = lambda h: {"Account": f"https://instagram.com/{h}", "Followers Count": 1, "Biography": "", "External URL": "N/A"}  # noqa: E731
LINK = {"farhub": "https://linktr.ee/farhub", "nolink": ""}
RELATED = {"vin1": [acc("farhub"), acc("nolink")]}


def hook(actor, payload, m):
    if actor == CF.ACTOR:
        return RELATED.get(payload["startUsernames"][0], [])[:m]
    if "username" in payload:   # the Reels reader
        return [{"shortCode": f"{h}r{i}", "type": "Video", "ownerUsername": h, "displayUrl": f"https://cdn/{h}"}
                for h in payload["username"] for i in range(int(payload["resultsLimit"]))][:m]
    return [{"username": h, "biography": "hi", "followersCount": 50000, "externalUrl": LINK.get(h, ""),
             "latestPosts": [{"displayUrl": f"https://cdn/{h}", "type": "Video", "shortCode": f"{h}{i}"} for i in range(6)]}
            for h in payload["usernames"]][:m]


AI.CALL_HOOK = hook
US.set_switch("creator_feed", True, by="test", why="test", state_dir=TMP)
US.forget()
r = CF.run(now=NOW)
doc = json.loads((TMP / "creator_feed.json").read_text())
cs = doc["candidates"]
check("R1 switch creator_door off (default): the look bar acts: the close girl without a funnel sign is added, the far one is not",
      r["added"] == ["nolink"], r)
check("R2 ... and the door's verdict is recorded beside it on every candidate (silent run): far + link page = would pass, "
      "no funnel sign = would not", (cs["farhub"].get("door") or {}).get("pass") is True and (cs["nolink"].get("door") or {}).get("pass") is False
      and (cs["farhub"].get("door") or {}).get("acting") is False, (cs["farhub"].get("door"), cs["nolink"].get("door")))
check("R3 the door reads the address: her link page could not be opened (no network here) and she still passes the door",
      any("farhub" in u for u in fetched) and (cs["farhub"].get("door") or {}).get("pass") is True, (fetched, cs["farhub"].get("door")))

# fresh store, switch on
for p in ("sourcing.json", "creator_feed.json"):
    (TMP / p).unlink(missing_ok=True)
(TMP / "sourcing.json").write_text(json.dumps(SRC))
up = json.loads((TMP / "upstream.json").read_text())
up["switches"]["creator_door"] = True   # an explicit switch in state/upstream.json (absent = off)
(TMP / "upstream.json").write_text(json.dumps(up))
US.forget()
r = CF.run(now=NOW)
src = json.loads((TMP / "sourcing.json").read_text())
check("R4 switch creator_door on: the door acts: the far girl with a link page is added, the close girl with no funnel sign is not",
      r["added"] == ["farhub"] and "nolink" not in src["handles"], (r, list(src["handles"])))
row = (src["handles"].get("farhub") or {}).get("auto") or {}
check("R5 the add row says which gate added her and keeps 'looks like ours' and the funnel sign as labels",
      row.get("gate") == "creator door" and (row.get("looks_like_ours") or {}).get("relevant") == "no"
      and [x.get("sign") for x in row.get("funnel") or []] == ["hub"], row)
doc = json.loads((TMP / "creator_feed.json").read_text())
check("R6 the one who waits says why (no funnel sign)", any("funnel sign" in w for w in doc["candidates"]["nolink"]["auto_add"]["why"]),
      doc["candidates"]["nolink"].get("auto_add"))
check("R7 status shows whether the door acts", CF.status().get("door_on") is True, CF.status().get("door_on"))
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
