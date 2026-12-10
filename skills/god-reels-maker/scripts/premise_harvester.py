#!/usr/bin/env python3
"""
2-Stream Angle-Sorted Premise Harvester ($0 spend, ZERO paid APIs, ZERO renders).

Stream 1: Spoken/Text Confessions (Talking, Snapchat Bar, TOC, 1-on-1 Mic Interview)
  - Scrapes $0 public Reddit JSON (r/AskMen, r/AskMenAdvice, r/dating_advice)
    with clean User-Agent, timeout & retry.
  - Graceful deterministic curated seed fallback when Reddit rate-limits or blocks.
  - Strictly classifies every line into ONLY the 4 Proven Angles; discards all else.

Stream 2: Real Viral Skit & Format Anchor Bank
  - Joins live VPS state/reel_labels.json with state/sourcing.json views and
    per-creator median multipliers.
  - Groups by (Format x Angle), extracts verbatim words/transcript, what_happens
    (situation, central_action, payoff), actions[], place, sound_type, views,
    and multiplier.
  - Produces:
    (a) Top 5 Real 500K+ Anchors per Proven Angle
    (b) Proven physical skit blocking skeletons (0s setup -> 3s turn -> 6s payoff)
        for meta_glasses_pov and skit_2p_3p.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import statistics
import sys
import time
import urllib.error
import urllib.request
from collections import defaultdict
from itertools import combinations
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

PROVEN_ANGLES: Tuple[str, ...] = (
    "personal_invite",
    "sweet_gf_warmth",
    "spicy_candour",
    "double_meaning_tease",
)

FORMAT_BLUEPRINTS: Tuple[str, ...] = (
    "talking",
    "meta_glasses_pov",
    "skit_2p_3p",
    "mic_interview",
    "snapchat_toc",
)

# Legacy heuristic pin-counting is permanently retired; kept empty for backwards-compatible imports.
VALID_HEURISTICS: Tuple[str, ...] = ()


def detect_heuristics(text: str, fmt: str = "", angle: str = "") -> List[str]:
    """Retired no-op: returns an empty list (legacy pin-counting permanently disabled)."""
    _ = (text, fmt, angle)
    return []


def build_heuristic_combos_summary(items: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Retired no-op: returns empty combo summary (legacy pin-counting permanently disabled)."""
    total_items = sum(1 for item in items if isinstance(item, dict))
    return {
        "total_items_analyzed": total_items,
        "items_with_3plus_pins": 0,
        "total_unique_3pin_combos": 0,
        "top_3pin_combos": [],
    }


def load_stream3_buyer_triggers(buyer_triggers_path: Optional[Path] = None) -> Dict[str, Any]:
    """
    Load Stream 3 (buyer_triggers.json) if present. Empty-safe list of
    {id, angle, text, whale_usd?, note?}, tagging each entry with heuristics.
    """
    by_angle: Dict[str, List[Dict[str, Any]]] = {a: [] for a in PROVEN_ANGLES}
    items: List[Dict[str, Any]] = []
    loaded = False

    if buyer_triggers_path is not None and buyer_triggers_path.exists() and buyer_triggers_path.is_file():
        try:
            with open(buyer_triggers_path, "r", encoding="utf-8") as fh:
                raw_doc = json.load(fh)
            loaded = True
            if isinstance(raw_doc, list):
                raw_list = raw_doc
            elif isinstance(raw_doc, dict):
                raw_list = raw_doc.get("triggers") or raw_doc.get("items") or []
            else:
                raw_list = []

            for idx, rec in enumerate(raw_list):
                if not isinstance(rec, dict):
                    continue
                text = " ".join(str(rec.get("text") or "").strip().split())
                if not text:
                    continue
                raw_angle = str(rec.get("angle") or "").strip()
                angle = raw_angle if raw_angle in PROVEN_ANGLES else (classify_angle(text) or "")
                fmt = str(rec.get("format") or "talking").strip().lower()
                entry: Dict[str, Any] = {
                    "id": str(rec.get("id") or f"bt_{idx + 1:03d}"),
                    "angle": angle or "unclassified",
                    "text": text,
                    "source_type": "buyer_trigger",
                    "heuristics": detect_heuristics(text, fmt=fmt, angle=angle),
                }
                if "whale_usd" in rec and rec["whale_usd"] is not None:
                    entry["whale_usd"] = rec["whale_usd"]
                if "note" in rec and rec["note"] is not None:
                    entry["note"] = str(rec["note"])
                items.append(entry)
                if angle in by_angle:
                    by_angle[angle].append(entry)
        except (OSError, ValueError):
            loaded = False

    return {
        "loaded": loaded,
        "source_path": str(buyer_triggers_path) if buyer_triggers_path is not None else "",
        "total_triggers": len(items),
        "counts_by_angle": {a: len(by_angle[a]) for a in PROVEN_ANGLES},
        "items": items,
        "by_angle": by_angle,
    }

# Strict mapping from live VPS reel_labels.json `desire` values -> 4 Proven Angles.
# Anything outside these 4 is strictly discarded.
DESIRE_TO_ANGLE: Dict[str, str] = {
    "singled_out_a_personal_invitation_to_him": "personal_invite",
    "adored_and_praised_girlfriend_warmth": "sweet_gf_warmth",
    "uninhibited_sexual_candour": "spicy_candour",
    "playful_double_meaning_tease": "double_meaning_tease",
}

REDDIT_SUBREDDITS: Tuple[str, ...] = (
    "AskMen",
    "AskMenAdvice",
    "dating_advice",
)

REDDIT_USER_AGENT = (
    "python:scarlett.premise.harvester:v1.0 (zero-cost research; contact=ops)"
)

# Regex patterns for strict 4-angle classification of Stream 1 human confessions.
# Order of scoring is deterministic; lines with zero match or tie with low confidence are discarded.
ANGLE_PATTERNS: Dict[str, Tuple[re.Pattern[str], ...]] = {
    "personal_invite": (
        re.compile(r"\b(approach|come up to|walk up to|talk to me|say hi|make the first move)\b", re.I),
        re.compile(r"\b(ask(ed)? me out|ask(ed)? for my number|give you my number|text me first|dm me)\b", re.I),
        re.compile(r"\b(eye contact|smil(e|ing) at you|staring at you|looking at you|picked you|choose you)\b", re.I),
        re.compile(r"\b(come over|sit next to me|buy me a drink|invite|invited|notice you|noticed you)\b", re.I),
        re.compile(r"\b(if a girl|if she (likes|wants) you|green light|shoot your shot|say yes)\b", re.I),
    ),
    "sweet_gf_warmth": (
        re.compile(r"\b(compliment|proud of (you|him)|appreciate|appreciated|safe with you)\b", re.I),
        re.compile(r"\b(head on (his|my) chest|hold(ing)? (his|my) hand|cuddle|hug|forehead kiss)\b", re.I),
        re.compile(r"\b(cook(ed|ing)? for (him|me)|take care of|peace|warmth|gentle|loyal|loyalty)\b", re.I),
        re.compile(r"\b(girlfriend|partner|wife|remember(ed|s)? (the )?little things|check(s|ed)? on me)\b", re.I),
        re.compile(r"\b(makes? (me|him) feel (wanted|loved|special|valued|heard)|sweetest thing)\b", re.I),
    ),
    "spicy_candour": (
        re.compile(r"\b(in bed|bedroom|turn(s|ed)? (me|her|him) on|instant turn on|attract(ed|ion))\b", re.I),
        re.compile(r"\b(kiss(ing)?|neck|grab(bing)?|pin(ned)?|eye contact in bed|whisper|breath)\b", re.I),
        re.compile(r"\b(confident|take(s)? control|lead(ing)?|bold|honest about what (she|i) want)\b", re.I),
        re.compile(r"\b(late night|2 ?am|stay the night|don'?t leave|undress|tension|chemistry)\b", re.I),
        re.compile(r"\b(intima(te|cy)|desire|crave|hands on my waist|pull(s|ed)? me closer)\b", re.I),
    ),
    "double_meaning_tease": (
        re.compile(r"\b(double meaning|innuendo|phrasing|dirty mind|get your mind out of the gutter)\b", re.I),
        re.compile(r"\b(teas(e|ing)|banter|flirt(y|ing)?|playful|smirk|wink|misread|took it the wrong way)\b", re.I),
        re.compile(r"\b(that'?s what she said|didn'?t mean it like that|depends what you mean|wrong idea)\b", re.I),
        re.compile(r"\b(innocent(ly)?|sound(ed|s)? wrong|came out wrong|both ways|read between the lines)\b", re.I),
        re.compile(r"\b(two meanings|cheeky|naughty|sly|half joking|joke(d)? about)\b", re.I),
    ),
}

# Hard reject patterns for off-topic / spam / noise in Stream 1.
STREAM1_REJECT_RE = re.compile(
    r"\b(crypto|bitcoin|stock market|mortgage|tax return|lawyer|divorce court|"
    r"suicide|self[- ]harm|prescription|medication|politics|election|tariff|"
    r"coding bootcamp|resume|linkedin|salary negotiation)\b",
    re.I,
)

# Deterministic curated seed fallback grounded in real r/AskMen, r/AskMenAdvice,
# and r/dating_advice recurring confession themes. Used when Reddit blocks/rate-limits
# datacenter IPs (HTTP 403/429) or in --offline mode.
CURATED_SEED_CONFESSIONS: List[Dict[str, Any]] = [
    # --- personal_invite (10) ---
    {
        "id": "seed_pi_01",
        "subreddit": "AskMen",
        "text": "When a girl holds eye contact twice across the room, she is literally waiting for you to walk up and say hi.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "snapchat_toc"],
    },
    {
        "id": "seed_pi_02",
        "subreddit": "AskMenAdvice",
        "text": "Guys think they are bothering us, meanwhile I sat at the empty table next to you hoping you would talk to me.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "snapchat_toc"],
    },
    {
        "id": "seed_pi_03",
        "subreddit": "dating_advice",
        "text": "If I ask you what you are doing after this, that is your green light to invite me over.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "mic_interview"],
    },
    {
        "id": "seed_pi_04",
        "subreddit": "AskMen",
        "text": "A shy guy walking up and asking for my number beats every smooth pickup line I have ever heard.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "mic_interview"],
    },
    {
        "id": "seed_pi_05",
        "subreddit": "AskMenAdvice",
        "text": "If she keeps finding excuses to stand near you and smiles when you look over, shoot your shot.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "snapchat_toc"],
    },
    {
        "id": "seed_pi_06",
        "subreddit": "dating_advice",
        "text": "I will never be mad if a polite guy approaches me at the grocery store and asks me out.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "mic_interview"],
    },
    {
        "id": "seed_pi_07",
        "subreddit": "AskMen",
        "text": "Half the time I am not even busy, I am just waiting for you to text me first.",
        "source_type": "curated_seed",
        "suggested_formats": ["snapchat_toc", "talking"],
    },
    {
        "id": "seed_pi_08",
        "subreddit": "AskMenAdvice",
        "text": "If I say I have no plans tonight, I am not making small talk, I am asking you to pick me up.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "snapchat_toc"],
    },
    {
        "id": "seed_pi_09",
        "subreddit": "dating_advice",
        "text": "Yes, I noticed you staring at me in the gym, and yes, I wanted you to come say hi.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "snapchat_toc"],
    },
    {
        "id": "seed_pi_10",
        "subreddit": "AskMen",
        "text": "The easiest way to get me to say yes is to actually make the first move instead of overthinking it.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "mic_interview"],
    },
    # --- sweet_gf_warmth (10) ---
    {
        "id": "seed_gf_01",
        "subreddit": "AskMen",
        "text": "Most men remember a genuine compliment from a girl for years because nobody tells them they are appreciated.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "mic_interview"],
    },
    {
        "id": "seed_gf_02",
        "subreddit": "AskMen",
        "text": "Putting my head on his chest after a long day and telling him I am proud of him fixes everything.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "snapchat_toc"],
    },
    {
        "id": "seed_gf_03",
        "subreddit": "AskMenAdvice",
        "text": "A good girlfriend makes you feel safe enough to drop the tough act the second you walk through the door.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "mic_interview"],
    },
    {
        "id": "seed_gf_04",
        "subreddit": "dating_advice",
        "text": "Cooking for him and remembering the little things he mentioned weeks ago is my favorite way to show love.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "snapchat_toc"],
    },
    {
        "id": "seed_gf_05",
        "subreddit": "AskMen",
        "text": "Holding his hand in the car without saying a word makes him feel more wanted than any big speech.",
        "source_type": "curated_seed",
        "suggested_formats": ["snapchat_toc", "talking"],
    },
    {
        "id": "seed_gf_06",
        "subreddit": "AskMenAdvice",
        "text": "Men do not want perfection, they just want a loyal partner who checks on them and brings peace home.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "mic_interview"],
    },
    {
        "id": "seed_gf_07",
        "subreddit": "dating_advice",
        "text": "The sweetest thing you can do for a guy is actually listen when he opens up and give him a long hug.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "mic_interview"],
    },
    {
        "id": "seed_gf_08",
        "subreddit": "AskMen",
        "text": "A forehead kiss before he leaves for work and a text saying I am proud of you hits different.",
        "source_type": "curated_seed",
        "suggested_formats": ["snapchat_toc", "talking"],
    },
    {
        "id": "seed_gf_09",
        "subreddit": "AskMenAdvice",
        "text": "When a guy works hard all week, he just wants to come home to warmth and feel valued.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "mic_interview"],
    },
    {
        "id": "seed_gf_10",
        "subreddit": "dating_advice",
        "text": "I love taking care of my boyfriend when he is tired because he never asks for anything for himself.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "snapchat_toc"],
    },
    # --- spicy_candour (10) ---
    {
        "id": "seed_sc_01",
        "subreddit": "AskMen",
        "text": "Hands on my waist while pulling me closer in the kitchen is an instant turn on every single time.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "snapchat_toc"],
    },
    {
        "id": "seed_sc_02",
        "subreddit": "AskMenAdvice",
        "text": "When a guy stops hesitating and just kisses my neck like he knows what he wants, I melt.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "mic_interview"],
    },
    {
        "id": "seed_sc_03",
        "subreddit": "dating_advice",
        "text": "Eye contact in bed when neither of you looks away creates more tension than anything else.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "mic_interview"],
    },
    {
        "id": "seed_sc_04",
        "subreddit": "AskMen",
        "text": "A quiet guy who suddenly takes control behind closed doors is honestly my biggest weakness.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "snapchat_toc"],
    },
    {
        "id": "seed_sc_05",
        "subreddit": "AskMenAdvice",
        "text": "Whispering what you want to do to me later while we are still in public ruins my focus for the whole night.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "snapchat_toc"],
    },
    {
        "id": "seed_sc_06",
        "subreddit": "dating_advice",
        "text": "Nothing beats that late night chemistry when you both know neither of you is going to sleep early.",
        "source_type": "curated_seed",
        "suggested_formats": ["snapchat_toc", "talking"],
    },
    {
        "id": "seed_sc_07",
        "subreddit": "AskMen",
        "text": "I am always honest about what I want in the bedroom because guessing games waste a good night.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "mic_interview"],
    },
    {
        "id": "seed_sc_08",
        "subreddit": "AskMenAdvice",
        "text": "When he grabs my chin gently before kissing me, my brain completely turns off.",
        "source_type": "curated_seed",
        "suggested_formats": ["snapchat_toc", "talking"],
    },
    {
        "id": "seed_sc_09",
        "subreddit": "dating_advice",
        "text": "Staying the night hits way better when he pulls me closer at 2am without even waking up.",
        "source_type": "curated_seed",
        "suggested_formats": ["snapchat_toc", "talking"],
    },
    {
        "id": "seed_sc_10",
        "subreddit": "AskMen",
        "text": "Confidence and real chemistry in private beat a six-pack every single day of the week.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "mic_interview"],
    },
    # --- double_meaning_tease (10) ---
    {
        "id": "seed_dm_01",
        "subreddit": "AskMen",
        "text": "I said I need help stretching after my workout, get your mind out of the gutter unless you are volunteering.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "snapchat_toc"],
    },
    {
        "id": "seed_dm_02",
        "subreddit": "AskMenAdvice",
        "text": "That sounded way more innocent in my head, and now your smirk tells me it came out wrong.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "snapchat_toc"],
    },
    {
        "id": "seed_dm_03",
        "subreddit": "dating_advice",
        "text": "Playful banter where a sentence works two ways is still the fastest way to tell if we have chemistry.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "mic_interview"],
    },
    {
        "id": "seed_dm_04",
        "subreddit": "AskMen",
        "text": "I told him I am really good with my hands because I bake, and he completely took it the wrong way.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "mic_interview"],
    },
    {
        "id": "seed_dm_05",
        "subreddit": "AskMenAdvice",
        "text": "When she drops a cheeky double meaning and then acts totally innocent, she knows exactly what she is doing.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "snapchat_toc"],
    },
    {
        "id": "seed_dm_06",
        "subreddit": "dating_advice",
        "text": "I asked if he wanted to come over and help me finish a bottle of wine, read between the lines.",
        "source_type": "curated_seed",
        "suggested_formats": ["snapchat_toc", "talking"],
    },
    {
        "id": "seed_dm_07",
        "subreddit": "AskMen",
        "text": "You have a dirty mind, I was literally just talking about how long I can last on the treadmill.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "snapchat_toc"],
    },
    {
        "id": "seed_dm_08",
        "subreddit": "AskMenAdvice",
        "text": "Half joking flirty teasing is how I test if a guy can keep up without freezing up.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "mic_interview"],
    },
    {
        "id": "seed_dm_09",
        "subreddit": "dating_advice",
        "text": "I did not mean it like that, well maybe ten percent like that, depends what you mean.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "snapchat_toc"],
    },
    {
        "id": "seed_dm_10",
        "subreddit": "AskMen",
        "text": "Bad phrasing on a first date turns into the best playful teasing if neither of you gets awkward.",
        "source_type": "curated_seed",
        "suggested_formats": ["talking", "mic_interview"],
    },
]


def classify_angle(text: str) -> Optional[str]:
    """
    Strictly classify a human confession / premise line into ONE of the 4 Proven Angles.
    Returns None (discard) if it does not cleanly fit or hits a reject filter.
    """
    if not text or not isinstance(text, str):
        return None
    cleaned = " ".join(text.strip().split())
    if len(cleaned) < 15 or len(cleaned) > 320:
        return None
    if STREAM1_REJECT_RE.search(cleaned):
        return None

    scores: Dict[str, int] = {}
    for angle in PROVEN_ANGLES:
        score = 0
        for pat in ANGLE_PATTERNS[angle]:
            if pat.search(cleaned):
                score += 1
        scores[angle] = score

    best_angle = max(PROVEN_ANGLES, key=lambda a: scores[a])
    best_score = scores[best_angle]
    if best_score <= 0:
        return None

    # Require clean winner (no ambiguous multi-way tie at score 1 unless clearly dominant)
    tied = [a for a in PROVEN_ANGLES if scores[a] == best_score]
    if len(tied) > 1 and best_score == 1:
        return None
    return best_angle


def _fetch_reddit_endpoint(url: str, timeout: float = 6.0, retries: int = 2) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Fetch a $0 public Reddit JSON endpoint with clean User-Agent, timeout & retry."""
    last_err: Optional[str] = None
    for attempt in range(retries):
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": REDDIT_USER_AGENT,
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return json.loads(raw), None
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, ValueError) as exc:
            last_err = f"{type(exc).__name__}: {exc}"
            if attempt + 1 < retries:
                time.sleep(0.4 * (attempt + 1))
    return None, last_err


def _extract_reddit_lines(payload: Dict[str, Any], subreddit: str) -> List[Dict[str, Any]]:
    """Extract clean human confession / question lines from a Reddit listing JSON."""
    out: List[Dict[str, Any]] = []
    children = (payload.get("data") or {}).get("children") or []
    for child in children:
        data = child.get("data") or {}
        if data.get("stickied") or data.get("over_18"):
            continue
        title = " ".join(str(data.get("title") or "").split()).strip()
        if not title:
            continue
        out.append(
            {
                "id": f"reddit_{subreddit.lower()}_{data.get('id', '')}",
                "subreddit": subreddit,
                "text": title,
                "upvotes": int(data.get("ups") or 0),
                "num_comments": int(data.get("num_comments") or 0),
                "permalink": f"https://www.reddit.com{data.get('permalink', '')}" if data.get("permalink") else "",
                "source_type": "reddit_live",
                "suggested_formats": ["talking", "mic_interview", "snapchat_toc"],
            }
        )
    return out


def harvest_stream1(
    offline: bool = False,
    timeout: float = 6.0,
    retries: int = 2,
) -> Dict[str, Any]:
    """
    Harvest Stream 1 (Spoken/Text Confessions) from $0 public Reddit JSON,
    with graceful deterministic curated seed fallback when rate-limited/offline.
    """
    raw_items: List[Dict[str, Any]] = []
    endpoint_logs: List[Dict[str, Any]] = []
    live_hits = 0

    if not offline:
        for sub in REDDIT_SUBREDDITS:
            for listing in ("top.json?t=month&limit=40", "hot.json?limit=40"):
                url = f"https://www.reddit.com/r/{sub}/{listing}"
                payload, err = _fetch_reddit_endpoint(url, timeout=timeout, retries=retries)
                if payload is None:
                    # Try old.reddit.com mirror once before falling back
                    alt_url = f"https://old.reddit.com/r/{sub}/{listing}"
                    payload, alt_err = _fetch_reddit_endpoint(alt_url, timeout=timeout, retries=1)
                    err = alt_err if payload is None else None
                if payload is not None:
                    extracted = _extract_reddit_lines(payload, sub)
                    raw_items.extend(extracted)
                    live_hits += len(extracted)
                    endpoint_logs.append({"subreddit": sub, "listing": listing, "status": "ok", "count": len(extracted)})
                else:
                    endpoint_logs.append({"subreddit": sub, "listing": listing, "status": "fallback", "error": err})

    used_fallback = False
    if live_hits == 0:
        used_fallback = True
        raw_items.extend(CURATED_SEED_CONFESSIONS)
    else:
        # Also ensure every angle has minimum floor coverage if live Reddit skews to 1-2 angles
        # by keeping live items first and only supplementing empty angles from curated seeds.
        pass

    by_angle: Dict[str, List[Dict[str, Any]]] = {a: [] for a in PROVEN_ANGLES}
    seen_norm: set[str] = set()
    discarded = 0

    for item in raw_items:
        text = str(item.get("text") or "").strip()
        norm = re.sub(r"\W+", " ", text.lower()).strip()
        if not norm or norm in seen_norm:
            continue
        angle = classify_angle(text)
        if angle is None:
            discarded += 1
            continue
        seen_norm.add(norm)
        entry = dict(item)
        entry["angle"] = angle
        sfmts = entry.get("suggested_formats") or []
        primary_fmt = str(sfmts[0]) if isinstance(sfmts, list) and sfmts else "talking"
        entry["heuristics"] = detect_heuristics(text, fmt=primary_fmt, angle=angle)
        by_angle[angle].append(entry)

    # Guarantee every angle is populated even if live Reddit returned sparse coverage for one angle
    for seed in CURATED_SEED_CONFESSIONS:
        angle = classify_angle(seed["text"])
        if angle and len(by_angle[angle]) < 6:
            norm = re.sub(r"\W+", " ", seed["text"].lower()).strip()
            if norm not in seen_norm:
                seen_norm.add(norm)
                entry = dict(seed)
                entry["angle"] = angle
                sfmts = entry.get("suggested_formats") or []
                primary_fmt = str(sfmts[0]) if isinstance(sfmts, list) and sfmts else "talking"
                entry["heuristics"] = detect_heuristics(seed["text"], fmt=primary_fmt, angle=angle)
                by_angle[angle].append(entry)
                used_fallback = True

    counts = {a: len(by_angle[a]) for a in PROVEN_ANGLES}
    return {
        "source_mode": "curated_seed_fallback" if live_hits == 0 else ("reddit_live+seed_floor" if used_fallback else "reddit_live"),
        "live_reddit_fetched": live_hits,
        "used_fallback": used_fallback,
        "discarded_off_angle": discarded,
        "counts_by_angle": counts,
        "total_accepted": sum(counts.values()),
        "endpoint_logs": endpoint_logs,
        "by_angle": by_angle,
    }


def map_reel_format(lab: Dict[str, Any]) -> str:
    """
    Map a live VPS reel_labels entry to one of the 5 Format Blueprints:
    talking, meta_glasses_pov, skit_2p_3p, mic_interview, snapchat_toc.
    """
    raw_fmt = str(lab.get("format") or "").strip().lower()
    fmt_closed = str(lab.get("format_closed") or "").strip().lower()
    sound_type = str(lab.get("sound_type") or "").strip().lower()
    hook = str(lab.get("hook") or "").strip().lower()
    with_man = bool(lab.get("with_man"))

    facts = lab.get("facts") if isinstance(lab.get("facts"), dict) else {}
    new_pat = lab.get("new_pattern") if isinstance(lab.get("new_pattern"), dict) else {}
    wh = lab.get("what_happens") if isinstance(lab.get("what_happens"), dict) else {}

    blob = " ".join(
        str(x or "")
        for x in (
            lab.get("positioning_cue"),
            hook,
            new_pat.get("name"),
            new_pat.get("situation"),
            wh.get("situation"),
            facts.get("what_happened"),
        )
    ).lower()

    if any(k in blob for k in ("street interview", "mic interview", "holds a mic", "mini mic", "interviewer", "microphone")):
        return "mic_interview"
    if raw_fmt == "pov_skit" or hook == "pov_setup" or "first-person pov" in blob or "meta glasses" in blob:
        return "meta_glasses_pov"
    if raw_fmt == "couple_skit" or (fmt_closed == "skit" and with_man):
        return "skit_2p_3p"
    if fmt_closed == "skit":
        return "meta_glasses_pov" if "pov" in blob else "skit_2p_3p"

    on_screen = facts.get("on_screen_text") or []
    transcript = str(lab.get("words") or lab.get("transcript") or "").strip()
    if sound_type in ("trending_song", "none", "original_music") and (on_screen or not transcript):
        return "snapchat_toc"
    if raw_fmt in ("car", "mirror", "dance_trend") and sound_type != "talking":
        return "snapchat_toc"
    if raw_fmt == "talking_to_camera" or fmt_closed == "talking" or sound_type == "talking":
        return "talking"
    return "snapchat_toc" if not transcript else "talking"


def _extract_what_happens(lab: Dict[str, Any]) -> Dict[str, str]:
    wh = lab.get("what_happens") if isinstance(lab.get("what_happens"), dict) else {}
    np = lab.get("new_pattern") if isinstance(lab.get("new_pattern"), dict) else {}
    facts = lab.get("facts") if isinstance(lab.get("facts"), dict) else {}

    situation = str(wh.get("situation") or np.get("situation") or facts.get("what_happened") or "").strip()
    central_action = str(wh.get("central_action") or np.get("central_action") or "").strip()
    payoff = str(wh.get("payoff") or np.get("payoff") or "").strip()
    return {
        "situation": situation,
        "central_action": central_action,
        "payoff": payoff,
    }


def _extract_actions(lab: Dict[str, Any]) -> List[str]:
    actions = lab.get("actions")
    if isinstance(actions, list) and actions:
        return [str(a).strip() for a in actions if str(a).strip()]
    facts = lab.get("facts") if isinstance(lab.get("facts"), dict) else {}
    f_actions = facts.get("actions")
    if isinstance(f_actions, list) and f_actions:
        return [str(a).strip() for a in f_actions if str(a).strip()]
    return []


def _extract_place(lab: Dict[str, Any]) -> str:
    place = str(lab.get("place") or "").strip()
    if place:
        return place
    raw_fmt = str(lab.get("format") or "").strip().lower()
    if raw_fmt == "car":
        return "car"
    if raw_fmt == "mirror":
        return "bedroom_mirror"
    cues = lab.get("us_cues")
    if isinstance(cues, list) and cues:
        return str(cues[0]).strip()
    return "unspecified"


def _build_blocking_skeleton(reel: Dict[str, Any]) -> Dict[str, Any]:
    """Build a 0s setup -> 3s turn -> 6s payoff physical blocking skeleton from a real viral reel."""
    wh = reel.get("what_happens") or {}
    actions = reel.get("actions") or []
    setup_0s = wh.get("situation") or (actions[0] if len(actions) > 0 else "")
    turn_3s = wh.get("central_action") or (actions[1] if len(actions) > 1 else "")
    payoff_6s = wh.get("payoff") or (actions[-1] if len(actions) > 2 else "")
    return {
        "code": reel["code"],
        "creator": reel["creator"],
        "format": reel["format"],
        "angle": reel["angle"],
        "views": reel["views"],
        "multiplier": reel["multiplier"],
        "place": reel["place"],
        "sound_type": reel["sound_type"],
        "beats": {
            "0s_setup": setup_0s,
            "3s_turn": turn_3s,
            "6s_payoff": payoff_6s,
        },
        "actions": actions[:6],
        "words": reel.get("words") or reel.get("transcript") or "",
    }


def harvest_stream2(
    labels_path: Path,
    sourcing_path: Path,
    max_per_cell: int = 15,
    top_anchors_per_angle: int = 5,
    skeletons_per_cell: int = 5,
) -> Dict[str, Any]:
    """
    Join live VPS state/reel_labels.json with state/sourcing.json.
    Strictly keeps ONLY reels matching the 4 Proven Angles.
    """
    with open(labels_path, "r", encoding="utf-8") as fh:
        labels_doc = json.load(fh)
    with open(sourcing_path, "r", encoding="utf-8") as fh:
        sourcing_doc = json.load(fh)

    labels: Dict[str, Any] = labels_doc.get("labels") if isinstance(labels_doc, dict) else {}
    sourcing_reels: Dict[str, Any] = sourcing_doc.get("reels") if isinstance(sourcing_doc, dict) else {}

    # Compute per-creator median views across all sourced reels
    creator_views: Dict[str, List[float]] = defaultdict(list)
    for rec in sourcing_reels.values():
        if not isinstance(rec, dict):
            continue
        creator = str(rec.get("creator") or "").strip()
        views = rec.get("views")
        if creator and isinstance(views, (int, float)) and views > 0:
            creator_views[creator].append(float(views))

    creator_medians: Dict[str, float] = {
        c: float(statistics.median(vs)) for c, vs in creator_views.items() if vs
    }

    joined: List[Dict[str, Any]] = []
    discarded_off_angle = 0
    unmatched_sourcing = 0

    for code, lab in labels.items():
        if not isinstance(lab, dict):
            continue
        desire = str(lab.get("desire") or "").strip()
        angle = DESIRE_TO_ANGLE.get(desire)
        if angle is None:
            discarded_off_angle += 1
            continue
        src = sourcing_reels.get(code)
        if not isinstance(src, dict):
            unmatched_sourcing += 1
            continue

        views = int(src.get("views") or 0)
        creator = str(src.get("creator") or "").strip()
        c_med = creator_medians.get(creator, 0.0)
        multiplier = round(views / c_med, 2) if c_med > 0 else 0.0

        fmt = map_reel_format(lab)
        words = str(lab.get("words") or "").strip()
        transcript = str(lab.get("transcript") or "").strip()
        facts = lab.get("facts") if isinstance(lab.get("facts"), dict) else {}
        on_screen_text = facts.get("on_screen_text") if isinstance(facts.get("on_screen_text"), list) else []

        what_happens = _extract_what_happens(lab)
        actions = _extract_actions(lab)
        place = _extract_place(lab)
        text_for_h = " ".join(
            part
            for part in (
                words,
                transcript,
                " ".join(str(t) for t in on_screen_text if str(t).strip()),
                what_happens.get("situation", ""),
                what_happens.get("central_action", ""),
                what_happens.get("payoff", ""),
                place,
            )
            if part
        )

        entry = {
            "code": code,
            "url": str(src.get("url") or ""),
            "creator": creator,
            "angle": angle,
            "desire": desire,
            "format": fmt,
            "raw_format": str(lab.get("format") or lab.get("format_closed") or ""),
            "views": views,
            "creator_median": round(c_med, 1),
            "multiplier": multiplier,
            "likes": int(src.get("likes") or 0),
            "comments": int(src.get("comments") or 0),
            "duration": src.get("duration"),
            "words": words,
            "transcript": transcript,
            "on_screen_text": [str(t) for t in on_screen_text if str(t).strip()],
            "what_happens": what_happens,
            "actions": actions,
            "place": place,
            "sound_type": str(lab.get("sound_type") or ""),
            "heuristics": detect_heuristics(text_for_h, fmt=fmt, angle=angle),
        }
        if "icp_us60" in lab:
            entry["icp_us60"] = bool(lab["icp_us60"])
        elif "us_pct" in lab:
            entry["us_pct"] = lab["us_pct"]
        joined.append(entry)

    # Sort globally by views desc, multiplier desc
    joined.sort(key=lambda r: (r["views"], r["multiplier"], r["code"]), reverse=True)

    # Group by (Format x Angle)
    by_format_x_angle: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        fmt: {ang: [] for ang in PROVEN_ANGLES} for fmt in FORMAT_BLUEPRINTS
    }
    counts_by_format: Dict[str, int] = {fmt: 0 for fmt in FORMAT_BLUEPRINTS}
    counts_by_angle: Dict[str, int] = {ang: 0 for ang in PROVEN_ANGLES}
    counts_by_format_x_angle: Dict[str, Dict[str, int]] = {
        fmt: {ang: 0 for ang in PROVEN_ANGLES} for fmt in FORMAT_BLUEPRINTS
    }

    for r in joined:
        fmt = r["format"]
        ang = r["angle"]
        counts_by_format[fmt] += 1
        counts_by_angle[ang] += 1
        counts_by_format_x_angle[fmt][ang] += 1
        if len(by_format_x_angle[fmt][ang]) < max_per_cell:
            by_format_x_angle[fmt][ang].append(r)

    # (a) Top 5 Real 500K+ Anchors per Proven Angle
    top_5_anchors_500k_by_angle: Dict[str, List[Dict[str, Any]]] = {}
    counts_500k_by_angle: Dict[str, int] = {}
    for ang in PROVEN_ANGLES:
        pool_500k = [r for r in joined if r["angle"] == ang and r["views"] >= 500_000]
        counts_500k_by_angle[ang] = len(pool_500k)
        # Prefer anchors that have verbatim words/transcript or clear what_happens
        pool_500k.sort(
            key=lambda r: (
                1 if (r["words"] or r["transcript"] or r["on_screen_text"]) else 0,
                r["views"],
                r["multiplier"],
            ),
            reverse=True,
        )
        top_5_anchors_500k_by_angle[ang] = pool_500k[:top_anchors_per_angle]

    # (b) Proven physical skit blocking skeletons (0s setup -> 3s turn -> 6s payoff)
    # for meta_glasses_pov & skit_2p_3p
    skit_blocking_skeletons: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        "meta_glasses_pov": {ang: [] for ang in PROVEN_ANGLES},
        "skit_2p_3p": {ang: [] for ang in PROVEN_ANGLES},
    }
    for fmt in ("meta_glasses_pov", "skit_2p_3p"):
        for ang in PROVEN_ANGLES:
            candidates = [
                r
                for r in joined
                if r["format"] == fmt
                and r["angle"] == ang
                and (
                    r["what_happens"].get("situation")
                    or r["what_happens"].get("central_action")
                    or r["actions"]
                )
            ]
            skit_blocking_skeletons[fmt][ang] = [
                _build_blocking_skeleton(r) for r in candidates[:skeletons_per_cell]
            ]

    # Collect source transcripts/words for downstream 4-gram anti-clone gating
    source_transcripts: List[str] = []
    seen_tx: set[str] = set()
    for r in joined:
        for candidate in (r["words"], r["transcript"]):
            c = candidate.strip()
            if c and len(c.split()) >= 4 and c not in seen_tx:
                seen_tx.add(c)
                source_transcripts.append(c)

    return {
        "total_joined_reels": len(joined),
        "discarded_off_angle": discarded_off_angle,
        "unmatched_sourcing": unmatched_sourcing,
        "counts_by_angle": counts_by_angle,
        "counts_by_format": counts_by_format,
        "counts_by_format_x_angle": counts_by_format_x_angle,
        "counts_500k_by_angle": counts_500k_by_angle,
        "top_5_anchors_500k_by_angle": top_5_anchors_500k_by_angle,
        "skit_blocking_skeletons": skit_blocking_skeletons,
        "by_format_x_angle": by_format_x_angle,
        "source_transcripts_for_4gram_gate": source_transcripts,
    }


def _empty_stream2() -> Dict[str, Any]:
    return {
        "total_joined_reels": 0,
        "discarded_off_angle": 0,
        "unmatched_sourcing": 0,
        "counts_by_angle": {ang: 0 for ang in PROVEN_ANGLES},
        "counts_by_format": {fmt: 0 for fmt in FORMAT_BLUEPRINTS},
        "counts_by_format_x_angle": {fmt: {ang: 0 for ang in PROVEN_ANGLES} for fmt in FORMAT_BLUEPRINTS},
        "counts_500k_by_angle": {ang: 0 for ang in PROVEN_ANGLES},
        "top_5_anchors_500k_by_angle": {ang: [] for ang in PROVEN_ANGLES},
        "skit_blocking_skeletons": {
            "meta_glasses_pov": {ang: [] for ang in PROVEN_ANGLES},
            "skit_2p_3p": {ang: [] for ang in PROVEN_ANGLES},
        },
        "by_format_x_angle": {fmt: {ang: [] for ang in PROVEN_ANGLES} for fmt in FORMAT_BLUEPRINTS},
        "source_transcripts_for_4gram_gate": [],
    }


def _enrich_stream2_item(item: Dict[str, Any]) -> Dict[str, Any]:
    wh = item.get("what_happens") if isinstance(item.get("what_happens"), dict) else {}
    ost = item.get("on_screen_text") if isinstance(item.get("on_screen_text"), list) else []
    text_for_h = " ".join(
        part
        for part in (
            str(item.get("words") or ""),
            str(item.get("transcript") or ""),
            " ".join(str(t) for t in ost if str(t).strip()),
            str(wh.get("situation") or ""),
            str(wh.get("central_action") or ""),
            str(wh.get("payoff") or ""),
            str(item.get("place") or ""),
        )
        if part
    )
    item["heuristics"] = detect_heuristics(
        text_for_h,
        fmt=str(item.get("format") or ""),
        angle=str(item.get("angle") or ""),
    )
    return item


def _enrich_existing_stream2(stream2: Dict[str, Any]) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Enrich preserved stream2 items from an existing premise_bank.json with heuristics."""
    seen_codes: Dict[str, Dict[str, Any]] = {}
    bfxa = stream2.get("by_format_x_angle") or {}
    for fmt_dict in bfxa.values():
        if not isinstance(fmt_dict, dict):
            continue
        for items in fmt_dict.values():
            if not isinstance(items, list):
                continue
            for rec in items:
                if isinstance(rec, dict):
                    _enrich_stream2_item(rec)
                    code = str(rec.get("code") or "")
                    if code and code not in seen_codes:
                        seen_codes[code] = rec

    top5 = stream2.get("top_5_anchors_500k_by_angle") or {}
    for items in top5.values():
        if not isinstance(items, list):
            continue
        for rec in items:
            if isinstance(rec, dict):
                _enrich_stream2_item(rec)
                code = str(rec.get("code") or "")
                if code and code not in seen_codes:
                    seen_codes[code] = rec

    skels = stream2.get("skit_blocking_skeletons") or {}
    for fmt_dict in skels.values():
        if not isinstance(fmt_dict, dict):
            continue
        for items in fmt_dict.values():
            if not isinstance(items, list):
                continue
            for rec in items:
                if isinstance(rec, dict):
                    beats = rec.get("beats") if isinstance(rec.get("beats"), dict) else {}
                    text_for_h = " ".join(
                        str(x or "")
                        for x in (
                            rec.get("words"),
                            beats.get("0s_setup"),
                            beats.get("3s_turn"),
                            beats.get("6s_payoff"),
                            rec.get("place"),
                        )
                    )
                    rec["heuristics"] = detect_heuristics(
                        text_for_h,
                        fmt=str(rec.get("format") or ""),
                        angle=str(rec.get("angle") or ""),
                    )

    return stream2, list(seen_codes.values())


def build_premise_bank(
    labels_path: Path,
    sourcing_path: Path,
    offline: bool = False,
    timeout: float = 6.0,
    buyer_triggers_path: Optional[Path] = None,
    existing_bank_path: Optional[Path] = None,
) -> Dict[str, Any]:
    stream1 = harvest_stream1(offline=offline, timeout=timeout)

    stream2_items_for_summary: List[Dict[str, Any]] = []
    if labels_path.exists() and sourcing_path.exists():
        stream2 = harvest_stream2(labels_path=labels_path, sourcing_path=sourcing_path)
        _, stream2_items_for_summary = _enrich_existing_stream2(stream2)
    elif existing_bank_path is not None and existing_bank_path.exists():
        try:
            with open(existing_bank_path, "r", encoding="utf-8") as fh:
                prev_bank = json.load(fh)
            prev_s2 = prev_bank.get("stream2_viral_anchors")
            if isinstance(prev_s2, dict):
                stream2, stream2_items_for_summary = _enrich_existing_stream2(prev_s2)
            else:
                stream2 = _empty_stream2()
        except (OSError, ValueError):
            stream2 = _empty_stream2()
    else:
        stream2 = _empty_stream2()

    # Default buyer_triggers_path to <state_dir>/buyer_triggers.json if present
    resolved_bt_path = buyer_triggers_path
    if resolved_bt_path is None:
        candidate_bt = labels_path.parent / "buyer_triggers.json"
        if candidate_bt.exists():
            resolved_bt_path = candidate_bt
        elif existing_bank_path is not None:
            alt_bt = existing_bank_path.parent / "buyer_triggers.json"
            if alt_bt.exists():
                resolved_bt_path = alt_bt
    stream3 = load_stream3_buyer_triggers(resolved_bt_path)

    # Aggregate all enriched items for Lollapalooza 3-pin combo ranking
    all_items: List[Dict[str, Any]] = []
    for ang_items in (stream1.get("by_angle") or {}).values():
        if isinstance(ang_items, list):
            all_items.extend(ang_items)
    all_items.extend(stream2_items_for_summary)
    all_items.extend(stream3.get("items") or [])

    heuristic_combos_summary = build_heuristic_combos_summary(all_items)

    return {
        "schema": "premise-bank.v1",
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "cost_usd": 0.0,
        "proven_angles": list(PROVEN_ANGLES),
        "format_blueprints": list(FORMAT_BLUEPRINTS),
        "valid_heuristics": list(VALID_HEURISTICS),
        "stream1_confessions": stream1,
        "stream2_viral_anchors": stream2,
        "stream3_buyer_triggers": stream3,
        "heuristic_combos_summary": heuristic_combos_summary,
    }


def _default_paths() -> Tuple[Path, Path, Path]:
    here = Path(__file__).resolve()
    # VPS layout: /home/admin/reels-expert/core/premise_harvester.py
    root = here.parent.parent
    vps_labels = root / "state" / "reel_labels.json"
    vps_sourcing = root / "state" / "sourcing.json"
    vps_out = root / "state" / "premise_bank.json"
    if vps_labels.exists() and vps_sourcing.exists():
        return vps_labels, vps_sourcing, vps_out
    # Local plugin layout fallback
    local_out = root / "references" / "premise_bank.json"
    if local_out.exists():
        return vps_labels, vps_sourcing, local_out
    # Fallback explicit VPS paths
    return (
        Path("/home/admin/reels-expert/state/reel_labels.json"),
        Path("/home/admin/reels-expert/state/sourcing.json"),
        Path("/home/admin/reels-expert/state/premise_bank.json"),
    )


def main(argv: Optional[List[str]] = None) -> int:
    def_labels, def_sourcing, def_out = _default_paths()
    parser = argparse.ArgumentParser(
        description="3-Stream Angle-Sorted Premise Harvester ($0 spend, zero paid APIs)"
    )
    parser.add_argument("--run", action="store_true", help="Execute harvest and write premise_bank.json")
    parser.add_argument("--labels", type=Path, default=def_labels, help="Path to reel_labels.json")
    parser.add_argument("--sourcing", type=Path, default=def_sourcing, help="Path to sourcing.json")
    parser.add_argument("--output", "--out", dest="output", type=Path, default=def_out, help="Output path for premise_bank.json")
    parser.add_argument("--buyer-triggers-path", type=Path, default=None, help="Optional path to buyer_triggers.json (Stream 3)")
    parser.add_argument("--offline", action="store_true", help="Skip live Reddit HTTP requests and use curated seed fallback")
    parser.add_argument("--timeout", type=float, default=6.0, help="HTTP timeout in seconds per Reddit request")
    args = parser.parse_args(argv)

    if not args.run:
        parser.print_help()
        return 0

    bank = build_premise_bank(
        labels_path=args.labels,
        sourcing_path=args.sourcing,
        offline=args.offline,
        timeout=args.timeout,
        buyer_triggers_path=args.buyer_triggers_path,
        existing_bank_path=args.output if args.output.exists() else None,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = args.output.with_suffix(args.output.suffix + ".tmp")
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(bank, fh, ensure_ascii=False, indent=2)
    os.replace(tmp_path, args.output)

    s1 = bank["stream1_confessions"]
    s2 = bank["stream2_viral_anchors"]
    s3 = bank["stream3_buyer_triggers"]
    hc = bank["heuristic_combos_summary"]
    summary = {
        "output": str(args.output),
        "cost_usd": 0.0,
        "stream1_mode": s1["source_mode"],
        "stream1_counts_by_angle": s1["counts_by_angle"],
        "stream1_discarded": s1["discarded_off_angle"],
        "stream2_total_joined": s2["total_joined_reels"],
        "stream2_counts_by_angle": s2["counts_by_angle"],
        "stream2_counts_by_format": s2["counts_by_format"],
        "stream2_500k_by_angle": s2["counts_500k_by_angle"],
        "stream3_total_triggers": s3["total_triggers"],
        "heuristic_combos_ranked": hc["total_unique_3pin_combos"],
        "source_transcripts_indexed": len(s2["source_transcripts_for_4gram_gate"]),
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
