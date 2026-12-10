"""stagea2-1202 C-RR05 (decision A40, Dec 2: "each posted Reel's features stored beside its real US share"; Vincent Dec 1, part 3: US fit
is learned over time from our own posted Reels, the rubric is a starting guess, not the judge).

The US-fit learner's INPUT, nothing more: one row per Reel of ours that has a REAL US share read (state/campaigns.json read rows,
us_pct, from the Insights phone or the owner's readings), with what the Reel was (vertical, format, stage, account, the Episode Card's
changed fields and treatment, caption length, posting hour in US Eastern) and how it did (views, reach, watch time, skip rate). Missing
is missing (None), never 0. No model and no verdict here: the learner itself is not built (it needs many more rows; 2-3 of 36 posted
Reels had a US share on Dec 1).

Sources (read only): state/campaigns.json, state/reel_posts.json, state/episode_cards.json. One writer: state/us_fit_rows.json
(snapshot(write=True), atomic). Run: python core/us_fit_rows.py [--write]"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("US_FIT_ROWS_STATE_DIR") or ROOT / "state")
OUT = "us_fit_rows.json"
NOT_STORED = ("outfit", "hair", "background", "US cues placed in the frame", "spoken language of our Reel")   # not on the post or its card


def _num(v):
    try:
        return None if v is None or v == "" or isinstance(v, bool) else float(v)
    except (TypeError, ValueError):
        return None


def _shortcode(url) -> str | None:
    m = re.search(r"/(?:reel|reels|p)/([A-Za-z0-9_-]+)", str(url or ""))
    return m.group(1) if m else None


def _vertical(t: dict) -> str | None:
    sc = t.get("strategy_cluster") or {}
    raw = str((sc.get("id") if isinstance(sc, dict) else sc) or "")
    m = re.match(r"^\s*((?:n?c|v-)\d+)\b", raw, re.I)
    return m.group(1).upper() if m else (raw or None)


def _hour_et(iso) -> int | None:
    try:
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return None
    try:
        from zoneinfo import ZoneInfo
        return d.astimezone(ZoneInfo("America/New_York")).hour
    except Exception:  # noqa: BLE001 - no tz database: the hour is missing, never guessed
        return None


def join(camps: list, posts: list, cards: list, now: datetime) -> dict:
    """Pure. -> {"at", "rows", "counts", "not_stored"}. A read row joins its post by the Zernio post id or the Instagram shortcode, the
    post joins its Episode Card by ec_id and its Reel version by rv_id. A row that joins nothing keeps the test-level features only."""
    post_by = {}
    for p in posts or []:
        if not isinstance(p, dict) or p.get("status") != "published" or p.get("kind") == "bonus":
            continue
        for k in (p.get("zernio_post_id"), _shortcode(p.get("post_url"))):
            if k:
                post_by.setdefault(str(k), p)
    card_by = {c.get("id"): c for c in cards or [] if isinstance(c, dict) and c.get("id")}
    rows = []
    for t in camps or []:
        if not isinstance(t, dict):
            continue
        fmt_t = (t.get("format") or {}).get("id") if isinstance(t.get("format"), dict) else t.get("format")
        for r in ((t.get("qualification_read") or {}).get("rows") or []):
            if not isinstance(r, dict) or r.get("status") == "removed" or _num(r.get("us_pct")) is None:
                continue
            p = post_by.get(str(r.get("post_id") or "")) or post_by.get(str(_shortcode(r.get("reel_url")) or ""))
            card = card_by.get((p or {}).get("ec_id")) or {}
            v = next((x for x in card.get("variants") or [] if isinstance(x, dict) and (p or {}).get("rv_id") in (x.get("id"), x.get("rv_id"))), {})
            cap = r.get("caption") if r.get("caption") is not None else (p or {}).get("caption")
            rows.append({
                "test_id": t.get("id"), "stage": t.get("ofm_stage"), "account": t.get("profile_id"),
                "reel_url": r.get("reel_url") or (p or {}).get("post_url"), "published_at": r.get("published_at") or (p or {}).get("published_at"),
                "us_pct": _num(r.get("us_pct")), "read_age_hours": _num(r.get("read_age_hours")),
                "views": _num(r.get("views")), "reach": _num(r.get("reach")), "avg_watch_seconds": _num(r.get("avg_watch_seconds")),
                "skip_pct": _num(r.get("skip_pct")),
                "features": {"vertical": _vertical(t), "format": card.get("format") or fmt_t, "changed": v.get("changed"),
                             "treatment": v.get("treatment"), "caption_chars": len(cap) if isinstance(cap, str) else None,
                             "posted_hour_et": _hour_et(r.get("published_at") or (p or {}).get("published_at"))},
                "ec_id": (p or {}).get("ec_id"), "rv_id": (p or {}).get("rv_id"), "joined_post": bool(p), "joined_card": bool(card)})
    rows.sort(key=lambda x: str(x.get("published_at") or ""))
    return {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "rows": rows, "not_stored": list(NOT_STORED),
            "counts": {"rows": len(rows), "with_post": sum(1 for x in rows if x["joined_post"]),
                       "with_card": sum(1 for x in rows if x["joined_card"])}}


def _read(name: str, default):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def snapshot(write: bool = False, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    camps = (_read("campaigns.json", {}) or {}).get("campaigns") or []
    camps = list(camps.values()) if isinstance(camps, dict) else camps
    rp = _read("reel_posts.json", {}) or {}
    posts = rp.get("posts") if isinstance(rp.get("posts"), list) else [p for p in rp.values() if isinstance(p, dict)] if isinstance(rp, dict) else []
    ec = _read("episode_cards.json", {}) or {}
    cards = ec.get("cards") if isinstance(ec, dict) and "cards" in ec else ec
    cards = list(cards.values()) if isinstance(cards, dict) else cards
    out = join(camps, posts, cards, now)
    if write:
        tmp = STATE / (OUT + ".tmp")
        tmp.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, STATE / OUT)
    return out


if __name__ == "__main__":
    o = snapshot(write="--write" in sys.argv)
    print(json.dumps({"counts": o["counts"], "not_stored": o["not_stored"], "first": o["rows"][:1]}, indent=1, ensure_ascii=False))
