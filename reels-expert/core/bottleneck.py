"""Bottleneck for every question to Vincent / Elle (Vincent 2026-11-07: "i want u to upgrade the decision, so when the bot
ask it need to cite what bottlekneck is it causing from the flowcharts, cause i dont want really no context question
coming in").

for_item(question) -> {"section": "S5", "title": "5 · Reel factory", "number": "7 of 28 Production Reels this week",
                       "source": "bot" | "inferred"}  or None.

* The stages are the 11 sections of the approved system map (state/system_map.json, core/system_map.py).
* A bot cites one in its question: a line like "Bottleneck: S5 ..." (or the stage name). Without one, the stage is inferred
  from the question's own words; a question with neither goes back to the bot for a rewrite (needs_you.missing).
* The number is read live from the server (never the bot's text), so it is current when the question is shown.
UNPINNED. Pure reads; cached 60 s."""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"

FALLBACK = {f"S{i}": t for i, t in enumerate(
    ["", "1 · Productivity: OKR → week → plan", "2 · Market intel → model", "3 · Accounts", "4 · Vertical pick",
     "5 · Reel factory", "6 · Publish", "7 · Analyst reads", "8 · Stage A (attention + desire)", "9 · Stage B (POS)",
     "10 · Production → funnel → money", "11 · People + system"]) if i}

# words -> stage, checked in this order (first match wins); plain words a question would use
KEYWORDS = [
    ("S3", r"\b(accounts?|ig ?\d+|fb ?\d+|warm-?up|spares?|logins?|pixel|account status|2fa|adspower|zernio connect)\b"),
    ("S2", r"\b(creators?|handles?|sources?|scrap\w*|watchlist|competitors?|desire bank|icp|market)\b"),
    ("S9", r"\b(stage b|pos-?0?\d|positioning|position)\b"),
    ("S8", r"\b(stage a|qualif\w*|attention|usr repair|repair)\b"),
    ("S4", r"\b(cluster pick|next cluster|which cluster|c\d+ cluster|clusters?)\b"),
    ("S5", r"\b(first frames?|jobs?|renders?|higgsfield|wavespeed|batch\w*|producer|remix|outfit|ec\d+|reels? made|make reels)\b"),
    ("S6", r"\b(post\w*|publish\w*|autopost|schedul\w*|stories|story|carousels?|facebook)\b"),
    ("S7", r"\b(reads?|analyst|us share|us%|lessons?)\b"),
    ("S10", r"(\$|\b(net|money|spend|budget|whales?|fans?|ppv|prices?|pricing|funnel|stacked|renewals?|telegram|buyers?|scale)\b)"),
    ("S1", r"\b(okrs?|goals?|targets?|weekly plan|plan|week|pace)\b"),
    ("S11", r"\b(bots?|cos|chief of staff|rosie|wakes?|coder|hire|people|elle|vincent|rules?)\b"),
]
_CITE = re.compile(r"\bbottle-?neck\s*[:\-]\s*(?:S\s?(1[01]|[1-9])\b|(\d{1,2})\s*[·.)])", re.I)
_CITE_S = re.compile(r"\bS(1[01]|[1-9])\b")

_cache = {"at": 0.0, "titles": None, "numbers": None}


def _load(name, default=None):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def titles() -> dict:
    m = _load("system_map.json", {}) or {}
    t = {s.get("id"): s.get("title") for s in m.get("sections") or [] if s.get("id")}
    return t or dict(FALLBACK)


def _age_h(iso) -> float | None:
    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(str(iso).replace("Z", "+00:00"))).total_seconds() / 3600
    except (TypeError, ValueError):
        return None


def numbers() -> dict:
    """One live number per stage (missing data = no number, never a guess)."""
    out = {}
    v = _load("volume_regulator.json", {}) or {}
    if v.get("production_plan"):
        made = f"{v.get('production_done', 0)} of {v.get('production_plan')} Production Reels this week"
        out["S5"] = made
        out["S10"] = made
    q = _load("source_filter_queue.json", {}) or {}
    rows = q.get("rows") or q.get("items") or q.get("queue") or []
    pend = [r for r in rows if isinstance(r, dict) and r.get("status") == "pending"]
    if rows:
        ages = [a for a in (_age_h(r.get("queued_at")) for r in pend) if a is not None]
        txt = f"{len(pend)} sources waiting for the Analyst" + (f", oldest {max(ages) / 24:.0f} days" if ages else "")
        out["S2"] = txt
        out["S7"] = txt
    pool = _load("account_pool.json", {}) or {}
    px = _load("pixel_reader_ingest.json", {}) or {}
    bits = []
    if pool.get("target") is not None:
        bits.append(f"{pool.get('ready', 0)} of {pool.get('target')} spare accounts ready")
    a = _age_h(px.get("received_at"))
    if a is not None:
        bits.append(f"Pixel last heard {a:.0f} h ago" if a >= 1 else "Pixel live")
    if bits:
        out["S3"] = " · ".join(bits)
    ap = _load("autopost.json", {}) or {}
    rv = ap.get("rvs") or {}
    if isinstance(rv, dict) and rv:
        waiting = sum(1 for x in rv.values() if isinstance(x, dict) and str(x.get("state") or x.get("status") or "").lower()
                      in ("waiting", "held", "blocked", "skipped"))
        out["S6"] = f"{waiting} finished Reels waiting to post"
    sm = _load("stacked_month.json", {}) or {}
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    net = ((sm.get("months") or {}).get(month) or {}).get("net")
    goal = None
    g = _load("goals.json", {}) or {}
    for o in (((g.get("okrs") or {}).get(month) or {}).get("objectives") or []):
        for kr in o.get("krs") or []:
            if kr.get("metric") == "net":
                goal = kr.get("target")
    if net is not None:
        money = f"NET ${net:,.0f}" + (f" of ${goal:,.0f} this month" if goal else " this month")
        out["S10"] = out.get("S10", "") + (" · " if out.get("S10") else "") + money
        out["S1"] = money
    return out


def _cached():
    now = time.time()
    if _cache["titles"] is None or now - _cache["at"] > 60:
        _cache.update(at=now, titles=titles(), numbers=numbers())
    return _cache["titles"], _cache["numbers"]


def _text(p: dict) -> str:
    parts = [p.get("title"), p.get("details"), p.get("what_happened"), p.get("recommendation"), p.get("what_changes")]
    parts += [o if isinstance(o, str) else (o or {}).get("label") for o in (p.get("asks_for") or p.get("options") or [])]
    return " ".join(str(x) for x in parts if x)


def for_item(p: dict) -> dict | None:
    """The bottleneck a question holds up, or None when nothing in it names a stage."""
    if not isinstance(p, dict):
        return None
    t, n = _cached()
    text = _text(p)
    sec, src = None, "bot"
    m = _CITE.search(text)
    if m:
        sec = f"S{m.group(1) or m.group(2)}"
    elif re.search(r"\bbottle-?neck\b", text, re.I) and _CITE_S.search(text):
        sec = f"S{_CITE_S.search(text).group(1)}"
    if sec not in t:
        sec, src = None, "inferred"
        for low in (str(p.get("title") or "").lower(), text.lower()):   # the title decides first, then the details
            for s, rx in KEYWORDS:
                if re.search(rx, low):
                    sec = s
                    break
            if sec:
                break
    if not sec or sec not in t:
        return None
    return {"section": sec, "title": t.get(sec) or FALLBACK.get(sec, sec), "number": n.get(sec) or "", "source": src}


if __name__ == "__main__":
    import sys
    print(json.dumps({"numbers": numbers(), "test": for_item({"title": " ".join(sys.argv[1:]) or "Find more C5 source Reels"})},
                     ensure_ascii=False, indent=1))
