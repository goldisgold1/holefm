"""Talking-head Reels on the Sourcing page go to C5's Analyst queue by themselves (Vincent 2026-11-08 ~17:35 ICT via COS: "source those reel
into cluster any talking head automatically"). Routing only: the cheap label (core/reel_labels.py, format talking_to_camera) picks the
Reel, cluster_intelligence.add_reel makes it UNSCORED in C5, core/source_supply.py queues it, and the Analyst still judges every Reel
(R-SOURCE-C5 bar 70, it can reroute). Same path and queue priority as the trend analyzer's sends (origin trend_auto, below Vincent's own).
Off switch: state/talking_head_route.json {"on": false}. Run: python -m core.talking_head_route [--dry] (reels-talking-head-route.timer)."""
from __future__ import annotations
import json, sys
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
CFG = ROOT / "state" / "talking_head_route.json"
DEFAULT = {"on": True, "cluster": "C5", "format": "talking_to_camera", "min_confidence": 0.7, "max_per_run": 10, "max_per_day": 30}   # fixall-1113: daily cap


def cfg() -> dict:
    try:
        return {**DEFAULT, **json.loads(CFG.read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        return dict(DEFAULT)


def run(dry: bool = False, ci=None) -> dict:
    c = cfg()
    if c["on"] is not True:
        return {"on": False}
    import market_trends as MT
    import reel_labels as RL
    import sourcing as SO
    now = datetime.now(timezone.utc)
    labels = RL.load().get("labels") or {}
    d = SO.load()
    reg = MT._read(MT.DEEP, {}) or {}
    reg.setdefault("reads", {})
    lib = SO._library()
    queue = SO._queue()
    out = {"eligible": 0, "sent": [], "skipped": {"too_old": 0, "already": 0, "not_talking": 0, "low_conf": 0}}
    picks = []
    for code, r in d["reels"].items():
        lab = labels.get(code) or {}
        if lab.get("format") != c["format"]:
            out["skipped"]["not_talking"] += 1
            continue
        if float(lab.get("confidence") or 0) < float(c["min_confidence"]):
            out["skipped"]["low_conf"] += 1
            continue
        if code in reg["reads"] or code in lib or code in queue or d["sends"].get(code):
            out["skipped"]["already"] += 1
            continue
        t, _ = SO.post_time(code, SO._ts(r.get("posted_at")) or None)
        if t is None or (now - t).total_seconds() / 86400 > SO.ANALYST_MAX_AGE_DAYS:
            out["skipped"]["too_old"] += 1
            continue
        picks.append((code, r))
    out["eligible"] = len(picks)
    picks.sort(key=lambda p: -(p[1].get("x") or 0))
    picks = picks[: int(c["max_per_run"])]
    # upbank-1125 Task 0.4: ONE auto-read budget shared with the trend deep reads (market_trends.auto_read_room), ICT day; the target
    # cluster's Production share is capped so the reserve stays for new patterns; no reads into a cluster with plenty of free stock
    s = MT.settings()
    import upstream_switches as _US
    budget = _US.on("auto_read_budget", MT.STATE)   # held until R-SOURCE-RESULTS (amended) is live
    _today = MT.ict_day(now) if budget else now.date().isoformat()
    prod = MT.production_ids()
    is_p = str(c["cluster"]).upper() in prod or str(c["cluster"]).upper() == "C5"
    _room = MT.auto_read_room(reg, _today, s, is_p, prod) if budget else 10 ** 6
    _sent = sum(1 for v in reg["reads"].values() if isinstance(v, dict) and v.get("why") == "talking_head_auto" and str(v.get("day")) == _today)
    if budget and MT.stocked(c["cluster"], s):
        out["stock_stop"] = {"cluster": c["cluster"], "free": MT.stock_free(c["cluster"]), "stop_at": int(s["auto_read_stock_stop"])}
        _room = 0
    picks = picks[: max(0, min(_room, int(c.get("max_per_day", 30)) - _sent))]
    out["today"] = ({"sent": _sent, "room": _room, "cap": int(s["auto_reads_per_day"])} if budget
                    else {"sent": _sent, "cap": int(c.get("max_per_day", 30))})
    if dry:
        out["would_send"] = [{"code": k, "creator": r.get("creator"), "x": r.get("x")} for k, r in picks]
        return out
    import source_supply as SS
    if ci is None:
        import cluster_intelligence as ci
    for code, r in picks:
        reel = MT._payload(code, r)
        with SS._queue_lock():
            try:
                ci.add_reel(c["cluster"], reel)
            except ValueError as exc:
                out["sent"].append({"code": code, "error": str(exc)[:200]})
                continue
        reg["reads"][code] = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "day": _today, "cluster": c["cluster"],
                              "why": "talking_head_auto", "origin": "trend_auto", "production": is_p}
        MT.deep_add(code, reg["reads"][code])   # fixall-1113: locked merge (deep reads write the same file)
        with SO._locked() as sd:
            sd["sends"].setdefault(code, []).append({"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "by": "talking_head_auto", "mode": "trend_auto",
                                                     "cluster": c["cluster"], "content_id": "ig:" + code})
        out["sent"].append({"code": code})
    return out


if __name__ == "__main__":
    print(json.dumps(run(dry="--dry" in sys.argv), indent=1, default=str))
