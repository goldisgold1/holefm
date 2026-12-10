"""loops2-1203 Loop 3: Story & Carousel outcome feedback -> Idea Library / Source Picker (Stations S1 & C1).

Reads Story/Carousel outcome metrics (views, link_taps, likes, saves, shares from state/story_reads.json,
state/story_picks.json, state/story_inspo.json, state/story_source_ledger.json, state/carousel_posts.json,
state/zernio_reel_reads.json, and state/carousel_sources.json), scores which Story idea types/creators and
Carousel source creators perform best, and atomically writes state/sc_feedback.json (0644).

Consumed by:
  - core/story_picker.py (Station S1): prefers winning creators & idea types, pushes 14-day repeats to bottom
  - core/carousel_sources.py (Station C1): ranks winning creators first in summary() and due_handles()

CLI:
    python -m core.sc_feedback build    # recompute and write state/sc_feedback.json
    python -m core.sc_feedback show     # print current weights
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SCHEMA = "sc-feedback.v1"
SLOTS = ("cta_selfie", "scenery_daily", "selfie")
PRIOR_N = 3.0
STORY_MIN_W, STORY_MAX_W = 0.5, 2.0
CAR_OWN_MIN_W, CAR_OWN_MAX_W = 0.5, 2.5
CAR_MKT_MIN_W, CAR_MKT_MAX_W = 0.6, 1.8
REJ_PENALTY = 0.1


def _state(state_dir: str | Path | None = None) -> Path:
    return Path(state_dir or os.environ.get("SC_FEEDBACK_STATE_DIR") or ROOT / "state")


def _iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_json(path: Path, default):
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, type(default)) else default
    except (OSError, ValueError):
        return default


def _norm_handle(h) -> str:
    return str(h or "").strip().lstrip("@").lower()


def _norm_url(u) -> str:
    s = str(u or "").strip().split("?", 1)[0].rstrip("/")
    return s.lower()


def _num(v) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _shrunk_weight(total: float, n: int, global_mean: float, lo: float, hi: float) -> float:
    if n <= 0 or global_mean <= 0:
        return 1.0
    raw = (total + PRIOR_N * global_mean) / ((n + PRIOR_N) * global_mean)
    return round(_clamp(raw, lo, hi), 3)


def _score_story(sd: Path) -> dict:
    reads = _read_json(sd / "story_reads.json", {})
    picks = _read_json(sd / "story_picks.json", {})
    inspo = _read_json(sd / "story_inspo.json", {})
    ledger = _read_json(sd / "story_source_ledger.json", {})

    items = inspo.get("items") or {}
    accounts_picks = picks.get("accounts") or {}

    # Fallback attribution when story_picks.json lacks older days
    sent_by_day: dict[str, list[tuple[str | None, str]]] = {}
    for it in items.values():
        if not isinstance(it, dict):
            continue
        s = it.get("sent") or {}
        day = str(s.get("at") or "")[:10]
        h = _norm_handle(it.get("handle"))
        if day and h:
            slot = s.get("purpose") if s.get("purpose") in SLOTS else (it.get("type") if it.get("type") in SLOTS else None)
            sent_by_day.setdefault(day, []).append((slot, h))

    ledger_by_day: dict[str, list[tuple[str | None, str]]] = {}
    for job in ledger.get("jobs") or []:
        if not isinstance(job, dict) or job.get("state") != "completed":
            continue
        day = str(job.get("at") or "")[:10]
        if not day:
            continue
        for src in job.get("sources") or []:
            if not isinstance(src, dict):
                continue
            h = _norm_handle(src.get("handle"))
            iid = src.get("inspo_id")
            if not h and iid and iid in items:
                h = _norm_handle((items[iid] or {}).get("handle"))
            if h:
                slot = (items.get(iid) or {}).get("type") if iid else None
                ledger_by_day.setdefault(day, []).append((slot if slot in SLOTS else None, h))

    type_acc: dict[str, dict] = {s: {"n": 0, "views": 0.0, "link_taps": 0.0, "score": 0.0} for s in SLOTS}
    creator_acc: dict[str, dict] = {}
    all_scores: list[float] = []
    obs_count = 0

    for acc, days in reads.items():
        if not isinstance(days, dict):
            continue
        acc_picks = accounts_picks.get(acc) or {}
        for day, rec in days.items():
            if not isinstance(rec, dict):
                continue
            views = _num(rec.get("views"))
            taps = _num(rec.get("link_taps"))
            if views is None and taps is None:
                continue  # missing data is missing, never zero
            v = views or 0.0
            t = taps or 0.0
            score = v + 10.0 * t
            obs_count += 1

            attrs: list[tuple[str | None, str]] = []
            day_slots = acc_picks.get(day) or {}
            if isinstance(day_slots, dict) and day_slots:
                for sl, prec in day_slots.items():
                    if not isinstance(prec, dict):
                        continue
                    iid = str(prec.get("item") or "")
                    h = _norm_handle((items.get(iid) or {}).get("handle"))
                    attrs.append((sl if sl in SLOTS else None, h))
            elif day in sent_by_day:
                attrs = sent_by_day[day]
            elif day in ledger_by_day:
                attrs = ledger_by_day[day]

            if not attrs:
                continue
            all_scores.append(score)
            for sl, h in attrs:
                if sl in type_acc:
                    b = type_acc[sl]
                    b["n"] += 1
                    b["views"] += v
                    b["link_taps"] += t
                    b["score"] += score
                if h:
                    c = creator_acc.setdefault(h, {"n": 0, "views": 0.0, "link_taps": 0.0, "score": 0.0, "rejections": 0})
                    c["n"] += 1
                    c["views"] += v
                    c["link_taps"] += t
                    c["score"] += score

    # Elle/Vincent rejections gently penalize that creator
    for rj in picks.get("rejections") or []:
        if not isinstance(rj, dict):
            continue
        iid = str(rj.get("item") or "")
        h = _norm_handle((items.get(iid) or {}).get("handle") or rj.get("handle"))
        if h:
            c = creator_acc.setdefault(h, {"n": 0, "views": 0.0, "link_taps": 0.0, "score": 0.0, "rejections": 0})
            c["rejections"] += 1

    global_mean = (sum(all_scores) / len(all_scores)) if all_scores else 0.0
    idea_types = {}
    for sl, b in type_acc.items():
        w = _shrunk_weight(b["score"], b["n"], global_mean, STORY_MIN_W, STORY_MAX_W)
        idea_types[sl] = {
            "n": b["n"],
            "views": round(b["views"], 1),
            "link_taps": round(b["link_taps"], 1),
            "avg_score": round(b["score"] / b["n"], 2) if b["n"] else None,
            "weight": w,
        }

    creators = {}
    for h, c in sorted(creator_acc.items()):
        w = _shrunk_weight(c["score"], c["n"], global_mean, STORY_MIN_W, STORY_MAX_W)
        if c["rejections"] > 0:
            w = round(_clamp(w - REJ_PENALTY * c["rejections"], STORY_MIN_W, STORY_MAX_W), 3)
        creators[h] = {
            "n": c["n"],
            "views": round(c["views"], 1),
            "link_taps": round(c["link_taps"], 1),
            "rejections": c["rejections"],
            "avg_score": round(c["score"] / c["n"], 2) if c["n"] else None,
            "weight": w,
        }

    return {"observations": obs_count, "attributed": len(all_scores), "idea_types": idea_types, "creators": creators}


def _latest_read(rec: dict) -> dict:
    reads = rec.get("reads") or {}
    if not isinstance(reads, dict) or not reads:
        return {}
    if "48" in reads and isinstance(reads["48"], dict):
        return reads["48"]
    best = sorted(reads.keys(), key=lambda k: int(k) if str(k).isdigit() else -1)
    return reads[best[-1]] if best and isinstance(reads[best[-1]], dict) else {}


def _score_carousel(sd: Path) -> dict:
    cs = _read_json(sd / "carousel_sources.json", {})
    cp = _read_json(sd / "carousel_posts.json", {})
    zr = _read_json(sd / "zernio_reel_reads.json", {})

    posts_map = cs.get("posts") or {}
    code_to_creator: dict[str, str] = {}
    mkt_acc: dict[str, dict] = {}
    mkt_xs: list[float] = []

    for code, r in posts_map.items():
        if not isinstance(r, dict):
            continue
        h = _norm_handle(r.get("creator"))
        if not h:
            continue
        code_to_creator[str(code).lower()] = h
        xv = _num(r.get("x"))
        if xv is not None and xv > 0:
            lx = math.log1p(min(xv, 50.0))
            b = mkt_acc.setdefault(h, {"n": 0, "sum_x": 0.0, "sum_lx": 0.0})
            b["n"] += 1
            b["sum_x"] += xv
            b["sum_lx"] += lx
            mkt_xs.append(lx)

    zernio_by_url: dict[str, dict] = {}
    zernio_by_id: dict[str, dict] = {}
    for acc, posts in zr.items():
        if not isinstance(posts, dict):
            continue
        for pid, rec in posts.items():
            if not isinstance(rec, dict):
                continue
            rd = _latest_read(rec)
            if not rd:
                continue
            u = _norm_url(rec.get("url"))
            if u:
                zernio_by_url[u] = rd
            zernio_by_id[str(pid)] = rd

    own_acc: dict[str, dict] = {}
    own_scores: list[float] = []
    for p in cp.get("posts") or []:
        if not isinstance(p, dict):
            continue
        h = _norm_handle(p.get("source_creator"))
        if not h:
            sc = str(p.get("source_code") or "").strip().lower()
            if sc and sc in code_to_creator:
                h = code_to_creator[sc]
        if not h:
            jid = str(p.get("job_id") or "").lower()
            for tok in re.split(r"[^a-z0-9_]+", jid):
                if len(tok) >= 6 and tok in code_to_creator:
                    h = code_to_creator[tok]
                    break
        if not h:
            continue

        rd = zernio_by_url.get(_norm_url(p.get("url"))) or zernio_by_id.get(str(p.get("zernio_post_id") or "")) or {}
        views = _num(p.get("views")) if _num(p.get("views")) is not None else _num(rd.get("views"))
        likes = _num(p.get("likes")) if _num(p.get("likes")) is not None else _num(rd.get("likes"))
        saves = _num(p.get("saves")) if _num(p.get("saves")) is not None else _num(rd.get("saves"))
        shares = _num(p.get("shares")) if _num(p.get("shares")) is not None else _num(rd.get("shares"))
        if views is None and likes is None and saves is None and shares is None:
            continue
        v, l, s, sh = views or 0.0, likes or 0.0, saves or 0.0, shares or 0.0
        eng = v + 15.0 * l + 40.0 * s + 25.0 * sh
        b = own_acc.setdefault(h, {"n": 0, "views": 0.0, "likes": 0.0, "saves": 0.0, "score": 0.0})
        b["n"] += 1
        b["views"] += v
        b["likes"] += l
        b["saves"] += s
        b["score"] += eng
        own_scores.append(eng)

    own_mean = (sum(own_scores) / len(own_scores)) if own_scores else 0.0
    mkt_mean = (sum(mkt_xs) / len(mkt_xs)) if mkt_xs else 0.0

    creators = {}
    for h in sorted(set(own_acc) | set(mkt_acc)):
        o = own_acc.get(h) or {"n": 0, "views": 0.0, "likes": 0.0, "saves": 0.0, "score": 0.0}
        m = mkt_acc.get(h) or {"n": 0, "sum_x": 0.0, "sum_lx": 0.0}
        own_w = _shrunk_weight(o["score"], o["n"], own_mean, CAR_OWN_MIN_W, CAR_OWN_MAX_W) if o["n"] else None
        mkt_w = _shrunk_weight(m["sum_lx"], m["n"], mkt_mean, CAR_MKT_MIN_W, CAR_MKT_MAX_W) if m["n"] else None
        if own_w is not None and mkt_w is not None:
            w = round(0.7 * own_w + 0.3 * mkt_w, 3)
        elif own_w is not None:
            w = own_w
        elif mkt_w is not None:
            w = mkt_w
        else:
            w = 1.0
        creators[h] = {
            "own_n": o["n"],
            "own_views": round(o["views"], 1),
            "own_likes": round(o["likes"], 1),
            "own_saves": round(o["saves"], 1),
            "market_n": m["n"],
            "market_avg_x": round(m["sum_x"] / m["n"], 2) if m["n"] else None,
            "weight": w,
        }

    return {"own_observations": len(own_scores), "market_creators": len(mkt_acc), "creators": creators}


def build(state_dir: str | Path | None = None) -> dict:
    """Compute Story & Carousel feedback weights and atomically write state/sc_feedback.json (0644)."""
    sd = _state(state_dir)
    sd.mkdir(parents=True, exist_ok=True)
    out = {
        "schema": SCHEMA,
        "updated_at": _iso(),
        "story": _score_story(sd),
        "carousel": _score_carousel(sd),
    }
    fd, tmp = tempfile.mkstemp(dir=str(sd), prefix=".sc_feedback.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, sd / "sc_feedback.json")
    return out


def _empty() -> dict:
    return {"schema": SCHEMA, "updated_at": None, "story": {"idea_types": {}, "creators": {}}, "carousel": {"creators": {}}}


def load_weights(state_dir: str | Path | None = None) -> dict:
    sd = _state(state_dir)
    d = _read_json(sd / "sc_feedback.json", {})
    if not d or not isinstance(d.get("story"), dict) or not isinstance(d.get("carousel"), dict):
        return _empty()
    d["story"].setdefault("idea_types", {})
    d["story"].setdefault("creators", {})
    d["carousel"].setdefault("creators", {})
    return d


def story_creator_weight(fb: dict | None, handle) -> float:
    h = _norm_handle(handle)
    rec = (((fb or {}).get("story") or {}).get("creators") or {}).get(h) or {}
    w = _num(rec.get("weight"))
    return w if w is not None else 1.0


def story_slot_order(fb: dict | None, slots=SLOTS) -> list[str]:
    types = ((fb or {}).get("story") or {}).get("idea_types") or {}
    def _w(s: str) -> float:
        w = _num((types.get(s) or {}).get("weight"))
        return w if w is not None else 1.0
    return sorted(list(slots), key=lambda s: (-_w(s), list(slots).index(s)))


def carousel_creator_weight(fb: dict | None, handle) -> float:
    h = _norm_handle(handle)
    rec = (((fb or {}).get("carousel") or {}).get("creators") or {}).get(h) or {}
    w = _num(rec.get("weight"))
    return w if w is not None else 1.0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="sc_feedback")
    ap.add_argument("cmd", choices=["build", "show"])
    ap.add_argument("--state-dir")
    ns = ap.parse_args(argv)
    res = build(ns.state_dir) if ns.cmd == "build" else load_weights(ns.state_dir)
    print(json.dumps(res, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
