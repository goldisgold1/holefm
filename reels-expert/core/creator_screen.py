"""creator_screen (ap1128 N, owner Nov 28): screen a creator from her profile itself before anyone treats her as a source.

Kinds (the owner's three, plus the honest fourth):
  ai        a paid AI-girl page: bio link to Fanvue / Stacked (or wording such as "AI model", "virtual girl")
  onlyfans  a real girl with a paid page: OnlyFans / Fansly / Fanfix link or wording ("my OF")
  real      no paid page anywhere we can read: bio, bio link AND her highlight titles were read and none hints at one
  unclear   evidence missing or pointing nowhere in particular (link hub, Telegram, "check my highlights", a paid hint without platform)
A paid link often sits in a HIGHLIGHT (link sticker or a "VIP" / "link" cover), so "no bio link" is never "real" unless the highlight
titles were read. Covers and the link stickers INSIDE highlights are never read (that needs opening each highlight: a new kind of burner
request, not built) EXCEPT where core/story_inspo already read them for its own handles (detected.link_sticker): those are used.
ap1128 P: a link-hub or own-site BIO link is opened ONE hop (enrich: a plain GET from the server, 10 s, at most 1 MB, no cookies, a
generic user agent, no JavaScript, never a private / server-local address); only outbound links naming a paid platform (PAID_PLATFORMS,
the one list) count. Results are cached in state/creator_screen_links.json; a failed fetch or a page with no readable links = unclear.
The bio link (externalUrl) of every profile read handed to remember_profiles is kept in state/creator_screen_profiles.json and used
when her sourcing row has none.
Adults only: any hint of under 18 (an age 13-17, "high school", a class-of year still in school) = rejected, no kind.
relevant: yes / no / unclear from data the machine already has (cand_scores closeness against the R-AUTO-ADD bar, or her Reels already
on the market map). How each kind is USED downstream is the owner's call: nothing here is wired to a picker or the approved list.
C-SL02 (Dec 2): every screen also returns funnel = {signs: [{where, sign, what}]} (a bio link / link sticker to a paid page, link page,
chat or her own site, read by its address only, plus paid-page hints in her bio, highlight titles and Reel captions) and fan_page;
core/creator_feed's creator door reads them. relevant stays "looks like ours" (a label once the door acts).
ap1129 F (eyes): eyes() reads her Reels (Reels-reader items) and her grid (profile latest posts) with the nightly fingerprint code
(OpenCLIP pictures, local, .venv-embed): relevance = group_close against the map groups we source from (REL, measured bar), the grid
= post-type shares + one-woman-on-camera share (CLIP zero-shot); Reel captions naming a platform count as kind evidence; an
age-restricted / unreadable profile is skipped with the reason; AI vs real is never judged from pictures (no labelled AI set).
Owner of state/creator_screen.json (written by run(write=True)), state/creator_screen_profiles.json and state/creator_screen_links.json.
CLI: python -m core.creator_screen dry
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
STATE = Path(os.environ.get("CREATOR_SCREEN_STATE_DIR") or ROOT / "state")
OUT = STATE / "creator_screen.json"
KINDS = ("ai", "onlyfans", "real", "unclear")

# ap1128 P: the ONE list of paid platforms (bio links, link stickers and the pages behind a link hub all read it)
PAID_PLATFORMS = {"ai": ("fanvue.com", "stacked.com"),
                  "onlyfans": ("onlyfans.com", "fansly.com", "fanfix.io", "loyalfans.com", "manyvids.com", "fancentro.com", "justfor.fans",
                               "passes.com")}
AI_DOMAINS = PAID_PLATFORMS["ai"]
PAID_DOMAINS = PAID_PLATFORMS["onlyfans"]
HUB_DOMAINS = ("linktr.ee", "beacons.ai", "allmylinks.com", "tapthis.me", "getmysocial.com", "linkin.bio", "hoo.be", "lnk.bio",
               "solo.to", "snipfeed.co", "bio.link", "campsite.bio", "link.me", "linkbio.co", "msha.ke", "komi.io", "fanlink.to",
               "oopsie.bio", "link.boo", "hiiii.me", "linklylo.co")   # the last four: hubs seen on story_inspo's link stickers (Nov 28)
CHAT_DOMAINS = ("t.me", "telegram.me", "wa.me", "snapchat.com")
SOCIAL_DOMAINS = ("instagram.com", "tiktok.com", "youtube.com", "youtu.be", "x.com", "twitter.com", "twitch.tv", "threads.net",
                  "pinterest.com", "spotify.com", "amazon.com", "amzn.to", "liketoknow.it", "shopltk.com")
AI_WORDS = re.compile(r"\b(?:ai|a\.i\.?)[\s-]*(?:girl|model|influencer|creator|generated|art|babe)\b|\bvirtual\s+(?:girl|influencer|model)\b"
                      r"|\bnot\s+real\b|#ai\b|\bfanvue\b|\bstacked\b|🤖", re.I)
PAID_WORDS = re.compile(r"\bonly\s?fans\b|\bfansly\b|\bfanfix\b|\bonlyfans\b", re.I)
OF_TOKEN = re.compile(r"(?<![A-Za-z])OF(?![A-Za-z])")          # "my OF" (case-sensitive, so "of" never counts)
HINT_WORDS = re.compile(r"\bvip\b|\bspicy\b|🌶|🔞|\b18\s?\+|\bexclusive\b|\buncensored\b|\btelegram\b|\btext me\b|\bdm (?:me )?for\b"
                        r"|\bsubscribe\b|\bfree page\b|\bmy page\b|\blink\b|🔗"
                        r"|\b(?:check|look at|see|peek at|find it in|in)\s+(?:out\s+)?(?:my\s+)?(?:highlights?|stor(?:y+|ies))\b"
                        r"|\bhere\s*(?:🌶|🔗|👀|😈|🔥|💕)|\bclick(?:y)?\s+here\b|\byes,?\s+i\s+have\s+one\b|\bon everything\b"
                        r"|\bpenthouse\b|\bplayboy\b|[⤵⬇👇👈]", re.I)
HERE_TITLE = re.compile(r"^\W*(?:it'?s\s+|its\s+|clicky?\s+|click\s+)?here\b", re.I)   # a highlight titled "here" = the link highlight
MINOR = re.compile(r"(?:^|[\s|•·,(])1[3-7]\s*(?:🎂|y/?o\b|yrs?\b|years?\s+old\b|(?=\s*(?:[|•·,]|$)))|\b(?:age|aged)\s*1[3-7]\b"
                   r"|\bhigh\s?school\b|\bminor\b|\bunderage\b|\bjailbait\b|\bfreshman\b|\bsophomore\b|\bmiddle\s?school\b"
                   r"|\bclass\s+of\s+'?(?:20)?(?:2[7-9]|3\d)\b", re.I | re.M)
PROFILES = STATE / "creator_screen_profiles.json"
LINKS = STATE / "creator_screen_links.json"
FETCH_TIMEOUT_S, FETCH_MAX_BYTES, FETCH_MAX_REDIRECTS = 10, 1_000_000, 3
LINK_OK_DAYS, LINK_FAIL_DAYS = 14, 1
UA = "Mozilla/5.0 (compatible; link-check/1.0)"
FETCH_HOOK = None   # tests: fn(url) -> (status_code, final_url, body_bytes); raises on failure
CLOSE_MIN_DEFAULT = 0.8   # the R-AUTO-ADD bar (apify_intake.AUTO_DEFAULT), read from the rule when it carries one; not a new threshold
# C-SL02 (Vincent Nov 30, "true true": a loose door that asks "does she run an adult funnel"): the door's funnel sign. A link counts by
# its ADDRESS only ("the bridge link itself is the signal"; the door never needs the page opened): a paid page, a link page (hub), a
# chat link or her own site. Social and Instagram links say nothing. Text hints (bio, highlight titles, her Reel captions) count too.
FUNNEL_LINK_KINDS = ("ai", "onlyfans", "hub", "chat", "site")
FUNNEL_TEXT_KINDS = ("ai", "onlyfans", "paid")


def _domain(url) -> str | None:
    m = re.search(r"^(?:https?://)?(?:www\.)?([^/?#\s]+)", str(url or "").strip(), re.I)
    return m.group(1).lower() if m and "." in m.group(1) else None


def _in(dom: str | None, lst) -> bool:
    return bool(dom) and any(dom == d or dom.endswith("." + d) for d in lst)


def link_kind(dom: str | None) -> str | None:
    """C-SL02: what a link's address is, without opening it: ai | onlyfans (a paid page) | hub | chat | instagram | social | site."""
    if not dom:
        return None
    for kind, ds in PAID_PLATFORMS.items():
        if _in(dom, ds):
            return kind
    if _in(dom, HUB_DOMAINS):
        return "hub"
    if _in(dom, CHAT_DOMAINS):
        return "chat"
    if "instagram.com" in dom:
        return "instagram"
    if _in(dom, SOCIAL_DOMAINS):
        return "social"
    return "site"


def _close_min() -> float:
    try:
        import apify_intake as AI
        cfg = AI._auto_cfg()   # None while R-AUTO-ADD is not live: then its default value
        return float((cfg or AI.AUTO_DEFAULT)["min_closeness"])
    except Exception:  # noqa: BLE001
        return CLOSE_MIN_DEFAULT


def _text_hints(text: str, where: str) -> list:
    """[(kind_hint, where, quote)] from one piece of text: ai / onlyfans / paid (platform unknown)."""
    out, t = [], str(text or "")
    if not t.strip():
        return out
    q = t.strip().replace("\n", " ")[:60]
    if AI_WORDS.search(t):
        out.append(("ai", where, q))
    if PAID_WORDS.search(t) or OF_TOKEN.search(t):
        out.append(("onlyfans", where, q))
    if not out and (HINT_WORDS.search(t) or (where == "highlight" and HERE_TITLE.search(t))):
        out.append(("paid", where, q))
    return out


CAPTION_AI = re.compile(r"\b(?:ai|a\.i\.?)[\s-]*(?:girl|model|influencer|creator|generated|art|babe)\b|\bvirtual\s+(?:girl|influencer|model)\b"
                        r"|#ai(?:girl|model|art|influencer|babe)?\b|\bfanvue\b", re.I)   # captions: no "stacked" (slang there)
HIGHLIGHT_LINE = "link may be in a highlight: not readable without a logged-in read"
AI_LINE = ("AI-made or real is not judged from her pictures: no labelled set of AI girls' Reels exists to check a local detector "
           "against, so AI vs real stays unclear unless a link proves it")


def screen(c: dict, close_min: float | None = None) -> dict:
    """c: {handle, bio, external_url, highlights: [{title, cover}] | None (None = not read), grid: [...] | None, reels: int | None,
    closeness: float | None (cand_scores), on_map_reels: int | None, link_stickers: [{url, where: highlight | story}] (story_inspo),
    ap1129 F: reels_read (eyes()["reels_read"]), grid_read (eyes()["grid_read"]), read: {status: ok | restricted | missing, why}}.
    Returns {kind, relevant, reasons, evidence[, rejected][, skipped]}."""
    bio, link = c.get("bio"), str(c.get("external_url") or "").strip()
    hls = c.get("highlights")
    titles = [str((h or {}).get("title") or "") for h in hls] if isinstance(hls, list) else None
    dom = _domain(link)
    stickers = [{"where": str(x.get("where") or "story"), "dom": _domain(x.get("url")) or str(x.get("url") or "")[:60]}
                for x in c.get("link_stickers") or [] if isinstance(x, dict) and x.get("url")]
    stickers = list({(x["where"], x["dom"]): x for x in stickers}.values())   # one line per place + site
    grid = c.get("grid") if isinstance(c.get("grid"), list) else None
    reels = c.get("reels") if isinstance(c.get("reels"), int) else None
    ev = {"bio_link": link or None, "bio": (str(bio)[:200] if bio else None),
          "highlights": {"read": titles is not None, "titles": (titles or [])[:12], "covers_read": False,
                         "link_stickers_read": bool(stickers), "link_stickers": [f"{x['where']}: {x['dom']}" for x in stickers][:8]},
          "grid_sample": {"n": len(grid) if grid is not None else None,
                          "types": sorted({str(p.get("type")) for p in grid or [] if isinstance(p, dict) and p.get("type")})},
          "reel_sample": {"n": reels, "on_map": c.get("on_map_reels"), "closeness": c.get("closeness")}}
    rr = c.get("reels_read") if isinstance(c.get("reels_read"), dict) else None
    gr = c.get("grid_read") if isinstance(c.get("grid_read"), dict) else None
    if rr is not None:
        ev["reels_read"] = {k: rr.get(k) for k in ("n", "group_close", "creator_close", "share_close", "near_group", "source", "asked",
                                                    "covers_failed")}
    if gr is not None:
        ev["grid_read"] = gr
    reasons: list = []
    # adults only, first
    minor = [w for w, t in [("bio", bio)] + [("highlight", t) for t in titles or []] if t and MINOR.search(str(t))]
    if minor:
        return {"kind": None, "relevant": "no", "rejected": True, "evidence": ev,
                "reasons": [f"rejected: the {minor[0]} could suggest under 18 (adults only; no kind is given)"]}
    rd = c.get("read") if isinstance(c.get("read"), dict) else {}
    if rd.get("status") in ("restricted", "missing"):   # ap1129 F: an unreadable profile is skipped with the reason, never guessed
        why = str(rd.get("why") or "the profile reader returned nothing for her")
        sk = (f"age-restricted: {why} (Instagram shows it only to a signed-in adult; needs a logged-in read)" if rd["status"] == "restricted"
              else f"not readable logged out: {why} (age-restricted, deleted or renamed; a logged-in read would tell)")
        return {"kind": "unclear", "relevant": "unclear", "skipped": sk, "evidence": ev, "reasons": [f"skipped: {sk}"]}
    hints = _text_hints(bio, "bio")
    for t in titles or []:
        hints += _text_hints(t, "highlight")
    for cap in (rr or {}).get("captions") or []:   # ap1129 F: her own Reel captions, platform names only (never tags / mentions)
        t = str(cap or "")
        q = t.strip().replace("\n", " ")[:60]
        if CAPTION_AI.search(t):
            hints.append(("ai", "reel caption", q))
        if PAID_WORDS.search(t):
            hints.append(("onlyfans", "reel caption", q))
    links = ([("bio link", dom, link)] if link else []) + [(f"{x['where']} link sticker", x["dom"], x["dom"]) for x in stickers]
    # C-SL02: the door's funnel signs, by each link's address (never the opened page) and the paid-page hints in her own words
    signs = [{"where": w, "sign": link_kind(d), "what": d} for w, d, _ in links if link_kind(d) in FUNNEL_LINK_KINDS]
    signs += [{"where": w, "sign": k, "what": q} for k, w, q in hints if k in FUNNEL_TEXT_KINDS]
    lf = c.get("link_follow") if isinstance(c.get("link_follow"), dict) else None
    for where, d, raw in links:
        if where == "bio link" and lf and lf.get("status") == "ok" and not _in(d, AI_DOMAINS + PAID_DOMAINS):
            fd = lf.get("found") or []
            for f in fd:
                hints.append((f["kind"], "bio link page", f["dom"]))
            reasons.append(f"the bio link ({d}) was opened one hop: " + (
                "it links " + ", ".join(sorted({f["dom"] for f in fd})) if fd else "no paid platform linked on it"))
            continue
        if _in(d, AI_DOMAINS):
            hints.append(("ai", where, d))
        elif _in(d, PAID_DOMAINS):
            hints.append(("onlyfans", where, d))
        elif _in(d, HUB_DOMAINS):
            hints.append(("hub", where, d))
        elif _in(d, CHAT_DOMAINS):
            hints.append(("paid", where, d + " (a chat link, often how a paid page is sold)"))
        elif d and "instagram.com" in d:
            continue   # Instagram's own redirect wrapper / profile link: says nothing
        elif not _in(d, SOCIAL_DOMAINS):
            hints.append(("site", where, d or str(raw)[:60]))
    kinds = {k for k, *_ in hints if k in ("ai", "onlyfans")}
    if len(kinds) == 1:
        kind = kinds.pop()
        src = [h for h in hints if h[0] == kind]
        reasons += [f"{kind}: {w} says so ({q!r})" for _, w, q in src[:3]]
        if all(w.startswith("highlight") for _, w, _ in src):
            reasons.append("the kind rests on a highlight" + (" link sticker" if any("sticker" in w for _, w, _ in src) else
                                                                " title only (its link sticker is not read)"))
    elif len(kinds) > 1:
        kind = "unclear"
        reasons.append("conflicting hints: " + "; ".join(f"{k} from the {w} ({q!r})" for k, w, q in hints if k in ("ai", "onlyfans"))[:300])
    else:
        kind = "unclear"
        for k, w, q in hints:
            hl = " (rests on a highlight)" if w.startswith("highlight") else ""
            failed = w == "bio link" and lf and lf.get("status") != "ok"
            how = (f"it could not be opened ({lf.get('why')})" if failed else
                   "it is not followed" if w != "bio link" else "it was not opened")
            if k == "hub":
                reasons.append(f"the {w} is a link hub ({q}); {how}, so the page behind it is unknown{hl}")
            elif k == "site":
                reasons.append(f"the {w} goes to her own site ({q}); {how}, so whether it sells a page is unknown{hl}")
            elif k == "paid":
                reasons.append(f"the {w} hints at a paid page ({q!r}) but names no platform{hl}")
        if not hints:
            missing = []
            if not bio:
                missing.append("no bio was read")
            if titles is None:
                missing.append("her highlights could not be read (a paid link often sits in a highlight)")
            if grid is None and reels is None and not (rr and int(rr.get("n") or 0) > 0):
                missing.append("no grid or Reels were read")
            if missing:
                reasons += missing
            else:
                kind = "real"
                reasons.append(f"no paid-page hint in the bio, the bio link or {len(titles)} highlight title(s)")
                reasons.append("not checked: highlight covers, " + ("" if stickers else "link stickers inside highlights, ")
                               + "and whether the pictures are AI-made")
    if kind != "real" and titles is None and not any("highlights could not be read" in r for r in reasons):
        reasons.append("her highlights could not be read")
    if kind == "unclear" and titles is None:
        reasons.append(HIGHLIGHT_LINE)
    if kind == "unclear":
        reasons.append(AI_LINE)
    # relevance: her Reels against the map (ap1129 F) first, else data the machine already has
    cm = _close_min() if close_min is None else close_min
    cl, om = c.get("closeness"), c.get("on_map_reels")
    fan = FANPAGE.search(str(bio or ""))
    if fan:
        relevant = "no"
        reasons.append(f"relevance: no: the bio says this is a fan / repost page ({fan.group(0)!r}), not a creator posting herself")
    elif rr is not None and int(rr.get("n") or 0) > 0:
        relevant, why = relevance_verdict(rr, gr)
        reasons.append("relevance: " + why)
    elif isinstance(cl, (int, float)):
        relevant = "yes" if cl >= cm else "no"
        reasons.append(f"relevance: her look is {cl:.2f} close to our market (bar {cm:g})")
    elif isinstance(om, int) and om > 0:
        relevant = "yes"
        reasons.append(f"relevance: {om} of her Reels already sit on the market map")
    else:
        relevant = "unclear"
        if c.get("reels_skip"):   # ap1129 F: her Reels were not paid for (creator_feed's cheap bars or caps)
            reasons.append(f"relevance: not measured: her Reels were not read ({c['reels_skip']})")
        elif rr is not None:
            reasons.append("relevance: none of her Reels could be fingerprinted" + (f" ({rr['why']})" if rr.get("why") else ""))
        else:
            reasons.append("relevance: no look closeness and none of her Reels on the market map yet")
    return {"kind": kind, "relevant": relevant, "reasons": list(dict.fromkeys(reasons)), "evidence": ev,
            "funnel": {"signs": signs[:8]}, "fan_page": bool(fan)}


# ------------------------------------------------------------------ ap1129 F: eyes (her Reels + her grid), local models only
# Relevance = how close her Reels sit to the market-map groups we source from, measured with the nightly fingerprint code (core/
# fingerprints: OpenCLIP ViT-B-32 picture vectors; nothing is stored in a second store). A candidate's Reel is one cover picture (the
# Reels reader's thumbnail); a map Reel's picture vector is the mean of its kept frames.
#   groups we source from = LIVE fine Reel groups of the map (state/market_space.json) holding at least one Reel that passed the source
#   checks (state/source_filter_queue.json status accepted / recommended); group centre = mean picture vector of its members.
#   group_close = the median, over her Reels, of the best cosine to a group centre   <- the measure that decides
#   creator_close = the median, over her Reels, of the mean cosine to the 5 nearest sourced Reels of approved creators (shown only)
SOURCED = ("accepted", "recommended")
# MEASURED Nov 28 (ap1129 F calib3): 45 approved creators, each scored leave-one-out on up to 8 of her own real Reel thumbnails (360
# covers): median 0.704, 10th pct 0.638, 5th pct 0.621, lowest 0.537 (then 0.598). yes = 0.63 (41 of 45 approved creators pass);
# no = under 0.58 (1 of 45 sits there). No labelled non-fitting creators exist, so the no side is a GUESS; between = unclear.
# The grid guard: one-woman-on-camera share of the approved creators' covers (CLIP zero-shot, calib2): lowest creator 0.25, 10th pct
# 0.375, median 0.75 -> guard 0.25 (no approved creator is under it). A real-thumbnail check (domain.json) ran 0.02-0.09 lower than
# the first-frame proxy, which is why the bar is set on real thumbnails.
REL = {"measure": "group_close", "yes": 0.63, "no": 0.58, "min_reels": 3, "grid_min_solo": 0.25, "grid_min_posts": 6,
       "basis": "MEASURED on 45 approved creators' real Reel covers, no-side GUESS"}
PEOPLE = (("solo_woman", "a photo of one young woman"), ("man", "a photo of a man"), ("group", "a photo of a group of people"),
          ("no_person", "a photo with no people in it, such as food, a car, a place, a product or text"))
REF_HOOK = None        # tests: fn() -> reference dict
TEXT_VEC_HOOK = None   # tests: fn(prompts) -> np.ndarray[k, d]
_REF_MEMO: dict = {}


def _np():
    import numpy as np
    return np


def _unit_v(v):
    np = _np()
    v = np.asarray(v, dtype=np.float32)
    n = float(np.linalg.norm(v))
    return v / n if n > 0 else None


def _ref_base() -> dict:
    """What the map already knows, read-only: picture vectors of the fingerprinted Reels, their creators, the live fine groups, the
    sourced Reels, the approved creators."""
    import fingerprints as FP
    import source_supply as SS
    src = FP._sources(fresh=True)
    reels = src["sourcing"].get("reels") or {}
    handles = src["sourcing"].get("handles") or {}
    approved = {str(h).lower() for h, r in handles.items() if SS.approved_creator(r) is None}
    st = FP._load_store()["vec"]
    vec = {c: v["img"] for c, v in st.items() if v.get("img") is not None and c in reels}
    owner = {c: str((reels[c] or {}).get("creator") or "").lower() for c in vec}
    ms = _read(ROOT / "state" / "market_space.json", {}) or {}
    groups = {g: [m for m in (r.get("members") or []) if m in vec] for g, r in (((ms.get("reel") or {}).get("groups")) or {}).items()
              if r.get("level") == "fine" and r.get("status") == "live"}
    q = (_read(ROOT / "state" / "source_filter_queue.json", {}) or {}).get("items") or []
    sourced = {str(x.get("content_id") or "").split(":", 1)[-1] for x in q if isinstance(x, dict) and x.get("status") in SOURCED}
    return {"vec": vec, "owner": owner, "groups": groups, "sourced": sourced & set(vec), "approved": approved}


def reference(exclude_creator: str | None = None, base: dict | None = None) -> dict:
    """The reference her Reels are measured against: {groups: {gid: centre}, gids, G, S, sourced_owner, meta}. exclude_creator takes
    one creator's Reels out first (leave-one-out, for measuring the bar on our own creators)."""
    np = _np()
    if base is None:
        base = _REF_MEMO.get("base") or _REF_MEMO.setdefault("base", _ref_base())
    ex = str(exclude_creator or "").lower().lstrip("@") or None
    vec, owner, sourced = base["vec"], base["owner"], set(base["sourced"])
    groups = {}
    for g, mem in base["groups"].items():
        keep = [m for m in mem if m in vec and owner.get(m) != ex]
        if not keep or not any(m in sourced for m in keep):
            continue
        cv = _unit_v(np.mean([vec[m] for m in keep], axis=0))
        if cv is not None:
            groups[g] = cv
    s_codes = [m for m in sorted(sourced) if owner.get(m) in base["approved"] and owner.get(m) != ex and m in vec]
    gids = sorted(groups)
    return {"groups": groups, "gids": gids, "G": np.stack([groups[g] for g in gids]) if gids else None,
            "S": np.stack([_unit_v(vec[m]) for m in s_codes]) if s_codes else None, "sourced_owner": [owner[m] for m in s_codes],
            "meta": {"groups": len(gids), "sourced_reels": len(s_codes), "excluded": ex}}


def _ref() -> dict:
    return REF_HOOK() if REF_HOOK else reference()


def reels_relevance(vecs, ref: dict) -> dict:
    """Her Reels' picture vectors against the reference: {n, group_close, creator_close, share_close, near_group}. Pure."""
    np = _np()
    vs = [u for u in (_unit_v(v) for v in vecs or []) if u is not None]
    out = {"n": len(vs), "group_close": None, "creator_close": None, "share_close": None, "near_group": None}
    if not vs:
        return out
    V = np.stack(vs)
    if ref.get("G") is not None:
        sims = V @ ref["G"].T
        best = sims.max(axis=1)
        out["group_close"] = round(float(np.median(best)), 3)
        out["share_close"] = round(float(np.mean(best >= REL["yes"])), 3)
        ids = [ref["gids"][i] for i in sims.argmax(axis=1)]
        out["near_group"] = max(set(ids), key=ids.count)
    if ref.get("S") is not None:
        s2 = np.sort(V @ ref["S"].T, axis=1)[:, ::-1][:, :5]
        out["creator_close"] = round(float(np.median(s2.mean(axis=1))), 3)
    return out


def relevance_verdict(rr: dict, grid: dict | None = None) -> tuple:
    """(yes | no | unclear, why) from her Reels' measure against REL, with the grid guard."""
    n, gc = int(rr.get("n") or 0), rr.get("group_close")
    if gc is None or n < REL["min_reels"]:
        return "unclear", f"only {n} of her Reels could be fingerprinted (at least {REL['min_reels']} needed), so her fit is not measured"
    txt = (f"her Reels sit {gc:.2f} close to the map groups we source from (median of {n} Reels, picture fingerprint; "
           f"yes at {REL['yes']:g}+, no under {REL['no']:g}; {REL['basis']})")
    if rr.get("near_group"):
        txt += f", nearest group {rr['near_group']}"
    if gc >= REL["yes"]:
        v = "yes"
    elif gc < REL["no"]:
        return "no", txt
    else:
        return "unclear", txt + ": between the two bars"
    sh = (grid or {}).get("solo_woman_share")
    if sh is not None and int((grid or {}).get("people_n") or (grid or {}).get("n") or 0) >= REL["grid_min_posts"] and sh < REL["grid_min_solo"]:
        return "unclear", txt + (f"; but her grid shows one woman on camera in only {sh:.0%} of the posts read (guard "
                                 f"{REL['grid_min_solo']:.0%}, GUESS), so she may not be a solo-girl creator")
    return v, txt


def _text_vecs(prompts: list):
    np = _np()
    if TEXT_VEC_HOOK:
        t = np.asarray(TEXT_VEC_HOOK(prompts), dtype=np.float32)
    else:
        import fingerprints as FP
        import open_clip
        model, _, torch = FP._clip()
        with torch.no_grad():
            t = model.encode_text(open_clip.get_tokenizer("ViT-B-32")(list(prompts))).float().numpy()
    return t / np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-9)


def _zero_shot(vecs, prompts: list):
    """CLIP zero-shot: probabilities [n, k] of each picture vector for each prompt (logit scale 100, as CLIP is trained)."""
    np = _np()
    V = np.asarray(vecs, dtype=np.float32)
    V = V / np.maximum(np.linalg.norm(V, axis=1, keepdims=True), 1e-9)
    z = 100.0 * V @ _text_vecs(prompts).T
    z = np.exp(z - z.max(axis=1, keepdims=True))
    return z / z.sum(axis=1, keepdims=True)


def grid_people(vecs) -> list:
    """One PEOPLE label per picture (solo_woman | man | group | no_person)."""
    if vecs is None or len(vecs) == 0:
        return []
    p = _zero_shot(vecs, [t for _, t in PEOPLE])
    return [PEOPLE[i][0] for i in p.argmax(axis=1)]


def _post_type(p: dict) -> str:
    t = str((p or {}).get("type") or "").lower().replace("graph", "")
    return "reel" if t in ("video", "clips", "reel", "igtv") else "carousel" if t in ("sidecar", "carousel") else "photo"


def grid_read(posts: list, labels: list | None) -> dict:
    """What her grid is: share of Reels / carousels / photos (post types) and, when her pictures were read, the share showing one
    woman on camera (local CLIP zero-shot)."""
    posts = [p for p in posts or [] if isinstance(p, dict)]
    n = len(posts)
    ty = [_post_type(p) for p in posts]
    sh = lambda k: round(ty.count(k) / n, 3) if n else None  # noqa: E731
    out = {"n": n, "reels_share": sh("reel"), "carousel_share": sh("carousel"), "photo_share": sh("photo")}
    if labels:
        out["people"] = {k: labels.count(k) for k, _ in PEOPLE if labels.count(k)}
        out["people_n"] = len(labels)
        out["solo_woman_share"] = round(labels.count("solo_woman") / len(labels), 3)
    else:
        out["solo_woman_share"] = None
        out["people_note"] = "her pictures were not read (none could be fetched)"
    return out


def eyes_ready() -> bool:
    """The fingerprint models are here (.venv-embed) or stubbed; else no Reels are paid for (they could not be measured)."""
    try:
        import fingerprints as FP
        if FP.IMAGE_HOOK is not None:
            return True
        import importlib.util
        return importlib.util.find_spec("open_clip") is not None and importlib.util.find_spec("torch") is not None
    except Exception:  # noqa: BLE001
        return False


def _embed_urls(urls: list) -> list:
    """Picture vector (or None) per URL: fetched by the fingerprint code's own fetcher into a temp folder, embedded by its CLIP,
    deleted at once (Instagram's links expire; nothing is kept)."""
    import shutil
    import fingerprints as FP
    out = [None] * len(urls)
    d = Path(tempfile.mkdtemp(prefix="cs-eyes-"))
    try:
        paths, idx = [], []
        for i, u in enumerate(urls):
            b = FP._fetch(u) if u else None
            if b:
                p = d / f"{i}.jpg"
                p.write_bytes(b)
                paths.append(str(p))
                idx.append(i)
        if not paths:
            return out
        try:
            vs = FP.embed_images(paths)
            for i, v in zip(idx, vs):
                out[i] = _unit_v(v)
        except Exception:  # noqa: BLE001  one bad picture: embed one by one, the bad one stays None
            for i, p in zip(idx, paths):
                try:
                    out[i] = _unit_v(FP.embed_images([p])[0])
                except Exception:  # noqa: BLE001
                    pass
        return out
    finally:
        shutil.rmtree(d, ignore_errors=True)


def eyes(reel_items: list, prof: dict | None, ref: dict | None = None) -> dict:
    """Her Reels (the Reels reader's items for her) and her grid (her profile read's latest posts), read with local models only.
    {reels_read: {n, group_close, creator_close, share_close, near_group, source, asked, covers_failed, captions}, grid_read: {...}}."""
    import apify_intake as AI
    errs = [AI.item_error(x) for x in reel_items or [] if AI.item_error(x)]
    rows = [r for r in (AI.reel_row(x) for x in reel_items or [] if isinstance(x, dict) and not AI.item_error(x)) if r and r.get("thumb")]
    source = "the Reels reader"
    posts = [p for p in ((prof or {}).get("latest") or []) if isinstance(p, dict)]
    if not rows:
        rows = [{"code": p.get("code"), "thumb": p.get("img"), "caption": p.get("caption")} for p in posts
                if _post_type(p) == "reel" and p.get("img")]
        source = ("her profile's own video posts (the Reels reader returned none" + (f": {errs[0][1]}" if errs else "") + ")")
    cv = _embed_urls([r["thumb"] for r in rows])
    ok = [v for v in cv if v is not None]
    rr = reels_relevance(ok, ref or _ref())
    rr.update(source=source, asked=len(rows), covers_failed=len(rows) - len(ok),
              captions=[str(r.get("caption"))[:300] for r in rows if r.get("caption")][:12])
    if not rows:
        rr["why"] = "no Reels came back and her profile shows no video posts"
    elif not ok:
        rr["why"] = "none of her Reel covers could be fetched"
    pv = _embed_urls([p.get("img") for p in posts])
    pk = [v for v in pv if v is not None]
    gr = grid_read(posts, grid_people(_np().stack(pk)) if pk else None)
    return {"reels_read": rr, "grid_read": gr}


# ------------------------------------------------------------------ the inputs we already hold for watched creators
def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + p.stem + "-", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


class _Lock:
    def __init__(self, name):
        self.p = STATE / f".{name}.lock"

    def __enter__(self):
        import fcntl
        STATE.mkdir(parents=True, exist_ok=True)
        self.fh = open(self.p, "a")
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        self.fh.close()


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# ------------------------------------------------------------------ ap1128 P (a): bio links from profile reads
def remember_profiles(profs: list) -> int:
    """Keep the bio link (externalUrl), bio and followers of EVERY profile read given (apify_intake.profile_row shape). An empty link is
    kept as None (read, she has none), so it is told apart from never read. Returns how many were kept."""
    rows = [p for p in profs or [] if isinstance(p, dict) and p.get("handle")]
    if not rows:
        return 0
    with _Lock("creator_screen_profiles"):
        doc = _read(PROFILES, {}) or {}
        pr = doc.setdefault("profiles", {})
        for p in rows:
            h = str(p["handle"]).lower().lstrip("@")
            pr[h] = {"external_url": (str(p.get("external_url") or "").strip() or None), "bio": p.get("bio"),
                     "followers": p.get("followers"), "private": bool(p.get("private")), "at": _now_iso()}
        doc["schema"] = "creator_screen_profiles.v1"
        _write_json(PROFILES, doc)
    return len(rows)


def stored_profile(handle: str) -> dict | None:
    return ((_read(PROFILES, {}) or {}).get("profiles") or {}).get(str(handle or "").lower().lstrip("@"))


def with_stored_link(row: dict) -> dict:
    """Her screen input with the stored bio link (and bio) filled in where her own row has none."""
    sp = stored_profile(row.get("handle"))
    if not sp:
        return row
    out = dict(row)
    if not str(out.get("external_url") or "").strip() and sp.get("external_url"):
        out["external_url"] = sp["external_url"]
    if not out.get("bio") and sp.get("bio"):
        out["bio"] = sp["bio"]
    return out


def reread_profiles(handles: list, max_usd: float, log=print) -> dict:
    """Profile reads through the existing reader (apify_intake.call + profile_row, under its day caps), cut to max_usd, kept by
    remember_profiles. {read, asked, usd, exact}."""
    import apify_intake as AI
    actor = AI.settings()["apify_profile_actor"]
    hs = [str(h).lower().lstrip("@") for h in handles if h]
    while hs and AI.estimate_usd(actor, len(hs)) > float(max_usd) + 1e-9:
        hs = hs[:-1]
    if not hs:
        return {"read": 0, "asked": 0, "usd": 0.0}
    items = AI.call(actor, {"usernames": hs}, len(hs), timeout_s=120)
    profs = [AI.profile_row(x) for x in items]
    n = remember_profiles(profs)
    log(f"creator_screen: re-read {n} profile(s)")
    return {"read": n, "asked": len(hs), "usd": float(AI.LAST_CALL.get("usd") or 0), "exact": AI.LAST_CALL.get("exact")}


# ------------------------------------------------------------------ ap1128 P (b): one hop behind a link hub / own site
THIN_PAGE = 2   # ap1129 F: fewer readable outbound links than this = not readable without JavaScript (GUESS; seen Nov 28: .boo /
#                own-site pages showed 1 link, the page's own furniture)
FANPAGE = re.compile(r"\bfan\s?page\b|\bfan\s?account\b|\bfanacc\b|\brepost(?:s|ing)?\b|\bnot\s+(?:the\s+)?real\s+(?:her|account)\b",
                     re.I)   # ap1129 F: a page re-posting someone else is not a creator
ASSET = re.compile(r"\.(?:js|css|png|jpe?g|gif|svg|webp|ico|woff2?|ttf|map|json)(?:[?#]|$)", re.I)
ASSET_HOSTS = ("googleapis.com", "gstatic.com", "cloudflare.com", "jsdelivr.net", "unpkg.com", "w3.org", "schema.org", "sentry.io",
               "googletagmanager.com", "google-analytics.com", "cloudfront.net", "fbcdn.net", "cdninstagram.com", "linktr.ee/s/")


def _paid_kind(dom: str | None) -> str | None:
    for kind, ds in PAID_PLATFORMS.items():
        if _in(dom, ds):
            return kind
    return None


def _should_open(dom: str | None) -> bool:
    """Only a link hub or her own site is opened; social, chat, paid and Instagram links never are."""
    if not dom or "instagram.com" in dom or _paid_kind(dom):
        return False
    return not _in(dom, SOCIAL_DOMAINS) and not _in(dom, CHAT_DOMAINS)


def _safe_url(url: str) -> str | None:
    """None when the URL may be fetched, else why not: http(s) only, ports 80/443, and every address it resolves to is public."""
    import ipaddress
    import socket
    from urllib.parse import urlsplit
    try:
        u = urlsplit(str(url or "").strip())
    except ValueError:
        return "not a link"
    if u.scheme not in ("http", "https") or not u.hostname:
        return "not an http(s) link"
    if u.port not in (None, 80, 443):
        return "an unusual port"
    try:
        addrs = {a[4][0] for a in socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80), proto=socket.IPPROTO_TCP)}
    except OSError:
        return "the site name does not resolve"
    for a in addrs:
        ip = ipaddress.ip_address(a.split("%")[0])
        if not ip.is_global or ip.is_multicast:
            return "a private or server-local address"
    return None


def _get(url: str):
    """(status, final_url, body) by a plain GET: redirects followed by hand (each one re-checked), no cookies, 10 s in all, 1 MB."""
    if FETCH_HOOK:
        return FETCH_HOOK(url)
    import requests
    from urllib.parse import urljoin
    t_end, cur = time.time() + FETCH_TIMEOUT_S, url
    for _ in range(FETCH_MAX_REDIRECTS + 1):
        why = _safe_url(cur)
        if why:
            raise ValueError(why)
        left = max(1.0, t_end - time.time())
        r = requests.get(cur, headers={"User-Agent": UA, "Accept": "text/html,*/*;q=0.5"}, timeout=(min(5.0, left), left),
                         allow_redirects=False, stream=True)
        try:
            if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                cur = urljoin(cur, r.headers["location"])
                if _paid_kind(_domain(cur)):
                    return 200, cur, b""
                continue
            body = b""
            for chunk in r.iter_content(65536):
                body += chunk
                if len(body) >= FETCH_MAX_BYTES or time.time() > t_end:
                    break
            return r.status_code, cur, body[:FETCH_MAX_BYTES]
        finally:
            r.close()
    raise RuntimeError("too many redirects")


def _read_page(status: int, final: str, body: bytes) -> dict:
    if int(status or 0) >= 400:
        return {"status": "fail", "why": f"the page answered {status}"}
    text = (body or b"").decode("utf-8", "replace").replace("\\/", "/").replace("&amp;", "&")
    own = _domain(final) or ""
    found, outbound = {}, 0
    k = _paid_kind(own)
    if k:
        found[own] = k
    for u in re.findall(r"https?://[^\s\"'<>\\)]+", text):
        d = _domain(u)
        if not d or d == own or d.endswith("." + own) or ASSET.search(u) or any(h in u for h in ASSET_HOSTS):
            continue
        outbound += 1
        k = _paid_kind(d)
        if k:
            found[d] = k
    if found:
        return {"status": "ok", "found": [{"kind": v, "dom": d} for d, v in sorted(found.items())], "outbound": outbound}
    if outbound < THIN_PAGE:   # ap1129 F: 1-2 links = the page's own furniture; its real links need JavaScript (GUESS)
        return {"status": "no_links", "why": "the page shows no links we can read without JavaScript"
                + (f" (only {outbound} outbound)" if outbound else ""), "found": [], "outbound": outbound}
    return {"status": "ok", "found": [], "outbound": outbound}


def follow_link(url: str) -> dict:
    """The one-hop result for one bio link, from the cache when fresh. {status: ok | fail | no_links, found: [{kind, dom}], why, at}."""
    url = str(url or "").strip()
    cache = (_read(LINKS, {}) or {}).get("links") or {}
    hit = cache.get(url)
    if hit:
        try:
            import calendar
            age = (time.time() - calendar.timegm(time.strptime(hit["at"], "%Y-%m-%dT%H:%M:%SZ"))) / 86400
        except (KeyError, ValueError, TypeError):
            age = 1e9
        if age < (LINK_OK_DAYS if hit.get("status") == "ok" else LINK_FAIL_DAYS):
            return hit
    try:
        res = _read_page(*_get(url if re.match(r"^https?://", url, re.I) else "https://" + url))
    except Exception as exc:  # noqa: BLE001  a failed fetch is "unclear", never a guess
        res = {"status": "fail", "why": f"{type(exc).__name__}: {str(exc)[:80]}"}
    res["at"] = _now_iso()
    with _Lock("creator_screen_links"):
        doc = _read(LINKS, {}) or {}
        doc.setdefault("links", {})[url] = res
        doc["schema"] = "creator_screen_links.v1"
        _write_json(LINKS, doc)
    return res


def enrich(c: dict) -> dict:
    """Her screen input with the stored bio link and, for a hub / own-site bio link, the one-hop result (link_follow)."""
    c = with_stored_link(c) if c.get("handle") else dict(c)
    link = str(c.get("external_url") or "").strip()
    if link and _should_open(_domain(link)):
        c = dict(c, link_follow=follow_link(link))
    return c


def _highlights_of(row: dict):
    """The burner's highlight titles (sourcing.profile_side_of). [] counts as read only when the tray count is known to be 0; an Apify-only
    profile side has a count but never titles (the profile reader returns none), so it is NOT read."""
    ps = row.get("profile_side") or {}
    hl = ps.get("highlights")
    if isinstance(hl, list) and hl:
        return hl
    if isinstance(hl, list) and ps.get("highlights_count") == 0 and row.get("via") != "apify":
        return []
    return None


def watched_inputs() -> list:
    """Screen inputs for every hand-added watched creator, from sourcing.json + the map files (read-only)."""
    sj = _read(ROOT / "state" / "sourcing.json", {}) or {}
    handles, reels = sj.get("handles") or {}, sj.get("reels") or {}
    per: dict = {}
    for code, r in reels.items():
        h = str((r or {}).get("creator") or "").lower()
        if h:
            per.setdefault(h, []).append(code)
    ms = _read(ROOT / "state" / "market_space.json", {}) or {}
    on_map = {m for g in ((ms.get("reel") or {}).get("groups") or {}).values() for m in (g.get("members") or [])}
    sc = ((_read(ROOT / "state" / "fingerprints" / "cand_scores.json", {}) or {}).get("scores") or {})
    stick: dict = {}   # link stickers story_inspo already read from her Stories / Highlights (its own handles only)
    si = (_read(ROOT / "state" / "story_inspo.json", {}) or {}).get("items") or {}
    for it in (si.values() if isinstance(si, dict) else si):
        u = ((((it or {}).get("detected") or {}).get("link_sticker") or {}).get("url")) if isinstance(it, dict) else None
        if u:
            stick.setdefault(str(it.get("handle") or "").lstrip("@").lower(), []).append(
                {"url": u, "where": "highlight" if it.get("highlights") else "story"})
    out = []
    for h, row in handles.items():
        if row.get("removed_at") or row.get("added_by") == "Market machine":
            continue
        hk = str(h).lower()
        codes = per.get(hk) or []
        out.append({"handle": hk, "bio": row.get("bio"), "external_url": row.get("external_url") or (stored_profile(hk) or {}).get("external_url"),
                    "highlights": _highlights_of(row),
                    "grid": (row.get("profile_side") or {}).get("grid"), "reels": len(codes) or None,
                    "on_map_reels": sum(1 for c in codes if c in on_map) if codes else None,
                    "closeness": (sc.get(hk) or {}).get("closeness"), "link_stickers": stick.get(hk) or []})
    return out


def run(write: bool = False, inputs: list | None = None, follow: bool = False) -> dict:
    rows = inputs if inputs is not None else watched_inputs()
    res = {r["handle"]: screen(enrich(r) if follow else r) for r in rows}
    doc = {"schema": "creator_screen.v1", "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "screens": res}
    if write:
        STATE.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".cs-", dir=str(STATE))
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=1, ensure_ascii=False)
        os.chmod(tmp, 0o644)
        os.replace(tmp, OUT)
    return doc


if __name__ == "__main__":
    a = sys.argv[1:]
    print(json.dumps(run(write="write" in a, follow="follow" in a), indent=1, ensure_ascii=False)[:20000])
