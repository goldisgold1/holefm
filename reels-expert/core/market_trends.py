"""Market trends from the Sourcing page (Vincent 2026-11-07, "Ok build that"): which desires, formats, positioning cues and clusters
are rising among the creators Vincent watches, from the cheap per-Reel labels (core/reel_labels.py).

- Universe: every labeled Sourcing Reel (state/sourcing.json + state/reel_labels.json), plus the creator-level reads the Analyst
  already saved (state/market_desire.json reads: core_desire, desire_group, pos.remembered_for) rolled up per desire.
- Windows: the last WINDOW days vs the WINDOW days before (post date, never the scrape date). Per bucket of each dimension
  (desire, format, positioning_cue, cluster): Reels, outliers (x >= OUTLIER), lift = the bucket's share of outliers / its share of
  all Reels, distinct creators (crowding), direction (rising / falling / steady / new). A bucket is shown only with MIN_REELS+
  Reels in the window; otherwise "not enough data".
- Market map: desire x position (positioning cue) pairs with lift and creators; "open spot" = enough data, lift >= OPEN_LIFT and
  at most OPEN_MAX_CREATORS creators.
- Feeds (proposals only, nothing approved here):
    weekly_card(): ONE weekly decision card for Vincent through the existing desire-card path (core/market_desire.py cards):
      a hot desire (lift >= HOT_LIFT, enough data) that is not in the approved desire bank, plus a POS-02 idea line for a hot +
      open spot. The proposal is frozen per ISO week in state/market_trends.json.
    cluster_heat(): per-cluster heat for the next-cluster pick (next_test.rank_clusters). Vincent 2026-11-07 ~19:45 ICT said
      "yes" to "With Autopilot on, should heat change which cluster the bots start next?": heat points = min(10, round((lift-1)*5))
      x trend_rank_weight (settings), only with enough data and lift > 1; stale (> STALE_DAYS) or failing data = 0, never blocks.
    deep_reads(): outliers (x >= 3, last 14 days) of Production / in-test clusters go to the Analyst's existing source queue
      through cluster_intelligence.add_reel (the marketing_cluster_reel_add path) with Gemini's cluster_guess; registry
      state/trend_deep_reads.json lets core/source_supply.py give them origin trend_auto and a priority below Vincent's sends.
- Settings: state/trend_settings.json (spend caps, caps, model, prices). trend_rank_weight stays 0 until the rule of record
  R-TREND-HEAT is promoted in the Monday release window (R-RELEASE); its value is the weight from then on (rule_weight()).
- R-SOURCE-RESULTS: deep reads only for outliers whose cluster_guess is a Production or in-test cluster (core/source_allocation.py
  allow_new_pulls), in its order; idle / failing clusters get none; untested-desire exploration is R-EXPLORE, not this queue.

    python -u -m core.market_trends refresh | show | heat | deep [--dry] | card
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import random
import re
import statistics
import sys
import tempfile
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = Path(os.environ.get("MT_STATE_DIR") or ROOT / "state")
LIVE = ROOT / "state"
SETTINGS = STATE / "trend_settings.json"
OUT = STATE / "market_trends.json"
DEEP = STATE / "trend_deep_reads.json"
LOCK = STATE / ".market_trends.lock"
UTC = timezone.utc
WINDOW = 14
MIN_REELS = 20
OUTLIER = 3.0
HOT_LIFT = 2.0
OPEN_LIFT = 2.0
OPEN_MAX_CREATORS = 2
STALE_DAYS = 3
DIMS = ("desire", "format", "positioning_cue", "cluster")
DEFAULTS = {
    "label_model": "gemini-3.1-flash-lite",
    "label_price_in_per_m": 0.25,          # USD per 1M input tokens (Google list price, standard tier, 2026-11-07)
    "label_price_out_per_m": 1.50,         # USD per 1M output tokens (thinking tokens bill as output)
    "label_spend_cap_usd_day": 1.0,
    "label_max_per_run": 6,
    "label_max_per_day": 300,
    "label_max_age_days": 60,
    "deep_read_enabled": True,
    "deep_read_outlier_min": OUTLIER,
    "deep_read_days": WINDOW,
    "deep_read_max_per_day": 6,
    "deep_read_control_per_day": 0,        # R-SOURCE-RESULTS: only outliers of Production / in-test clusters are auto-queued
    "trend_rank_weight": 0,                # R-RELEASE: the rule R-TREND-HEAT (value = weight) sets it once it is active
    # upbank-1125 Task 0.4: ONE auto-read budget for the talking-head route + deep reads (was 30 + 6 = 36 a day MEASURED, two counters)
    "auto_reads_per_day": 36,              # MEASURED: the sum of the two old caps (a restore of an existing limit, one counter)
    "auto_reads_reserve_new": 18,          # GUESS: half kept for non-Production clusters (200 of 201 reads went to C5 Nov 18-25 MEASURED)
    "auto_read_stock_stop": 36,            # TARGET: no auto reads into a cluster with usable - in_use at or above this (2x the gate of 18)
}
PROD_STATUS = ("production_confirmed", "production")   # source_allocation statuses that count as Production for the budget
FORMAT_LABELS = {"talking_to_camera": "Talking to camera", "pov_skit": "POV skit", "mirror": "Mirror", "car": "Car",
                 "dance_trend": "Dance / trend", "couple_skit": "Couple skit", "other": "Other"}
_STOP = {"the", "a", "an", "of", "and", "her", "his", "she", "he", "who", "with", "for", "to", "in", "on", "girl", "woman"}


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime | None = None) -> str:
    return (d or _now()).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts(v) -> float:
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return (t if t.tzinfo else t.replace(tzinfo=UTC)).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


# fixall-1113: one lock for trend_deep_reads.json (the talking-head router writes it too) + one answer for "which cluster".
DEEP_LOCK = STATE / ".trend_deep_reads.lock"
_AC = {"at": 0.0, "v": None}


class deep_lock:
    def __enter__(self):
        self.fh = open(DEEP_LOCK, "a+")
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        try:
            fcntl.flock(self.fh, fcntl.LOCK_UN)
        finally:
            self.fh.close()


def deep_add(code: str, row: dict) -> None:
    """Add one entry to trend_deep_reads.json under the lock (read fresh, merge, write): no writer loses another's entries."""
    with deep_lock():
        cur = _read(DEEP, {"reads": {}}) or {"reads": {}}
        cur.setdefault("reads", {})[code] = row
        _write(DEEP, cur)


def _analyst_clusters() -> dict:
    """code -> the Analyst's cluster (best fit 60+) or "" (read, no cluster); cached 120 s."""
    import time as _t
    if _AC["v"] is not None and _t.time() - _AC["at"] < 120:
        return _AC["v"]
    out = {}
    try:
        import source_video_fit as SVF
        live = set(SVF.judge_ids())   # retire-1113: fits to retired clusters never count
        for code, r in (SVF.load().get("records") or {}).items():
            if SVF.is_grok(r) and r.get("complete"):
                fits = {k: v for k, v in (r.get("fits") or {}).items() if k in live}
                best = max(fits, key=lambda k: fits[k]) if fits else None
                out[code] = best if best and fits[best] >= 60 else ""
    except Exception:  # noqa: BLE001
        out = {}
    _AC.update(at=_t.time(), v=out)
    return out


def cluster_truth(code: str, lab: dict | None) -> str | None:
    """fixall-1113: the ONE answer for a Reel's cluster. The Analyst's read wins; before it, only a strict label (v2+, a proven DNA
    match) counts as a routing hint; old v1 guesses never count."""
    a = _analyst_clusters().get(code)
    if a is not None:
        return a or None
    try:   # retire-1113: a label guess counts only for a live cluster
        live = _judge_ids()
    except Exception:  # noqa: BLE001
        live = None
    return label_pick(lab, live, _resolve)


def _resolve(g):
    """market-machine plan1 T2: a merged cluster id -> its survivor (source_video_fit.resolve follows chains)."""
    import source_video_fit as SVF
    return SVF.resolve(g)


def label_pick(lab: dict | None, live, resolve=None) -> str | None:
    """The label half of cluster_truth, shared with the Stage A page: a v2+ guess, mapped through merges (NC21 merged into NC24
    counts for NC24), on a live cluster; live=None means the live list could not be read (no live filter, as before)."""
    lab = lab or {}
    g = lab.get("cluster_guess")
    if (lab.get("v") or 1) < 2 or g in (None, "", "none", "new"):
        return None
    try:
        g = (resolve(g) if resolve else g) or g
    except Exception:  # noqa: BLE001
        pass
    if live is not None and g not in live:
        return None
    return g


_JUDGE_MEMO: dict = {}


def _judge_ids():
    """memo-1122: the live cluster ids, read at most once a minute (judge_ids() rebuilds the cluster dataset; the Stage A board
    called it once per Reel and a build took 10+ minutes)."""
    import time as _t
    hit = _JUDGE_MEMO.get("ids")
    if hit and _t.time() - hit[0] < 60:
        return hit[1]
    import source_video_fit as SVF
    ids = SVF.judge_ids()
    _JUDGE_MEMO["ids"] = (_t.time(), ids)
    return ids


def _write(p: Path, d) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="." + p.name + ".", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=1, ensure_ascii=False)
            fh.write("\n")
        os.chmod(name, 0o644)
        os.replace(name, p)
    except BaseException:
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass
        raise


def settings() -> dict:
    s = dict(DEFAULTS)
    f = _read(SETTINGS, {}) or {}
    s.update({k: v for k, v in f.items() if not k.startswith("_")})
    try:
        s["trend_rank_weight"] = float(s.get("trend_rank_weight") or 0)
    except (TypeError, ValueError):
        s["trend_rank_weight"] = 0.0
    w = rule_weight()
    if w is not None:            # R-RELEASE: an active rule of record wins over the settings file
        s["trend_rank_weight"], s["trend_rank_weight_from"] = w, RULE_ID
    return s


RULE_ID = "R-TREND-HEAT"


def rule_weight() -> float | None:
    """The weight from the rules of record once R-TREND-HEAT is active (promoted in the Monday window); None before that."""
    try:
        t = _read(LIVE / "rules_of_record.json", {}) or {}
        r = next((x for x in t.get("rules") or [] if x.get("id") == RULE_ID), None)
        return float(r["value"]) if r and r.get("value") is not None else (1.0 if r else None)
    except (TypeError, ValueError):
        return None


def label_name(dim: str, key: str | None) -> str:
    if not key:
        return "—"
    if dim == "format":
        return FORMAT_LABELS.get(key, key)
    if dim == "desire":
        if key.startswith("other:"):
            return key[6:].replace("_", " ").strip().capitalize() + " (new)"
        bank = {x["key"]: x["label"] for x in _bank()}
        return bank.get(key) or key.replace("_", " ").capitalize()
    if dim == "positioning_cue":
        return key.replace("_", " ")
    return key


def cue_key(text) -> str | None:
    """Bucket a free 'remembered for' phrase: lower-case content words, at most 4 (so 'The girl next door' = 'next door')."""
    words = [w for w in re.findall(r"[a-z0-9']+", str(text or "").lower()) if w not in _STOP][:4]
    return "_".join(words) or None


_BANK = {"sig": None, "val": []}


def _bank() -> list:
    p = LIVE / "market_desire.json"
    try:
        st = p.stat()
        sig = (st.st_mtime_ns, st.st_size)
    except OSError:
        sig = None
    if sig != _BANK["sig"]:
        md = _read(p, {}) or {}
        _BANK.update(sig=sig, val=list(((md.get("bank_list") or {}).get("approved") or {}).get("desires") or []))
    return _BANK["val"]


# ------------------------------------------------------------------ the universe (labeled Sourcing Reels)
def universe(src: dict | None = None, labels: dict | None = None) -> list[dict]:
    src = src if src is not None else (_read(STATE / "sourcing.json", {}) or {})
    labels = labels if labels is not None else ((_read(STATE / "reel_labels.json", {}) or {}).get("labels") or {})
    live = {h for h, r in (src.get("handles") or {}).items() if not r.get("removed_at")}
    out = []
    for code, r in (src.get("reels") or {}).items():
        lab = labels.get(code) or {}
        if r.get("creator") not in live or not lab.get("format"):
            continue
        t = _ts(r.get("posted_at"))
        if not t:
            continue
        out.append({"code": code, "creator": r.get("creator"), "x": r.get("x"), "views": r.get("views"), "t": t,
                    "desire": lab.get("desire"), "format": lab.get("format"), "positioning_cue": cue_key(lab.get("positioning_cue")),
                    "cue_text": lab.get("positioning_cue"), "cluster": cluster_truth(code, lab)})
    return out


def _stats(rows: list[dict], dim: str) -> dict:
    """{key: {reels, outliers, creators}} plus totals; lift is filled in by _lift."""
    b = defaultdict(lambda: {"reels": 0, "outliers": 0, "creators": set(), "outlier_codes": []})
    for r in rows:
        k = r.get(dim)
        if not k:
            continue
        b[k]["reels"] += 1
        b[k]["creators"].add(r["creator"])
        if isinstance(r.get("x"), (int, float)) and r["x"] >= OUTLIER:
            b[k]["outliers"] += 1
            b[k]["outlier_codes"].append(r["code"])
    tot_r = sum(v["reels"] for v in b.values())
    tot_o = sum(v["outliers"] for v in b.values())
    out = {}
    for k, v in b.items():
        lift = None
        if tot_o and tot_r and v["reels"]:
            lift = round((v["outliers"] / tot_o) / (v["reels"] / tot_r), 2)
        out[k] = {"reels": v["reels"], "outliers": v["outliers"], "creators": len(v["creators"]), "lift": lift,
                  "creator_list": sorted(v["creators"])[:12], "outlier_codes": v["outlier_codes"][:12]}
    return {"buckets": out, "total_reels": tot_r, "total_outliers": tot_o}


def _direction(cur: dict | None, prev: dict | None) -> str:
    if not cur or cur["reels"] < MIN_REELS:
        return "not enough data"
    if not prev or prev["reels"] < MIN_REELS or prev.get("lift") is None:
        return "new"
    a, b = cur.get("lift"), prev.get("lift")
    if a is None:
        return "steady"
    if a >= b * 1.2 and a - b >= 0.2:
        return "rising"
    if a <= b / 1.2 and b - a >= 0.2:
        return "falling"
    return "steady"


def compute(rows: list[dict], now: datetime | None = None, reads: dict | None = None) -> dict:
    """The whole trends picture for `now` (pure: rows from universe(), reads from market_desire)."""
    now = now or _now()
    t1, t0, tp = now.timestamp(), (now - timedelta(days=WINDOW)).timestamp(), (now - timedelta(days=2 * WINDOW)).timestamp()
    cur = [r for r in rows if t0 <= r["t"] <= t1]
    prev = [r for r in rows if tp <= r["t"] < t0]
    dims = {}
    for dim in DIMS:
        c, p = _stats(cur, dim), _stats(prev, dim)
        items = []
        for k in sorted(set(c["buckets"]) | set(p["buckets"])):
            cb, pb = c["buckets"].get(k), p["buckets"].get(k)
            enough = bool(cb and cb["reels"] >= MIN_REELS)
            items.append({"key": k, "label": label_name(dim, k), "reels": (cb or {}).get("reels", 0), "outliers": (cb or {}).get("outliers", 0),
                          "lift": (cb or {}).get("lift") if enough else None, "raw_lift": (cb or {}).get("lift"),
                          "creators": (cb or {}).get("creators", 0), "creator_list": (cb or {}).get("creator_list", []),
                          "prev_reels": (pb or {}).get("reels", 0), "prev_lift": (pb or {}).get("lift") if pb and pb["reels"] >= MIN_REELS else None,
                          "enough": enough, "direction": _direction(cb, pb),
                          "status": "ok" if enough else f"not enough data ({(cb or {}).get('reels', 0)} of {MIN_REELS} Reels)"})
        items.sort(key=lambda x: (not x["enough"], -(x["lift"] or 0), -x["reels"]))
        dims[dim] = {"items": items, "reels": c["total_reels"], "outliers": c["total_outliers"], "prev_reels": p["total_reels"]}
    # desire x position (the market map)
    pair = defaultdict(lambda: {"reels": 0, "outliers": 0, "creators": set(), "cue_text": None})
    tot_r = tot_o = 0
    for r in cur:
        if not r.get("desire") or not r.get("positioning_cue"):
            continue
        k = (r["desire"], r["positioning_cue"])
        pair[k]["reels"] += 1
        pair[k]["creators"].add(r["creator"])
        pair[k]["cue_text"] = pair[k]["cue_text"] or r.get("cue_text")
        tot_r += 1
        if isinstance(r.get("x"), (int, float)) and r["x"] >= OUTLIER:
            pair[k]["outliers"] += 1
            tot_o += 1
    reads = reads if reads is not None else ((_read(LIVE / "market_desire.json", {}) or {}).get("reads") or {})
    by_desire = defaultdict(list)
    to_bank = {g: b["key"] for b in _bank() for g in (b.get("source_groups") or [])}   # a group the bank was built from = that desire
    for h, rd in reads.items():
        gk = rd.get("group_key") or re.sub(r"[^a-z0-9]+", "_", str(rd.get("desire_group") or "").lower()).strip("_")
        gk = to_bank.get(gk, gk)
        if gk:
            by_desire[gk].append({"handle": rd.get("handle") or "@" + h, "remembered_for": ((rd.get("pos") or {}).get("remembered_for") or "")[:240],
                                  "core_desire": (rd.get("core_desire") or "")[:200]})
    pairs = []
    for (dk, pk), v in pair.items():
        lift = round((v["outliers"] / tot_o) / (v["reels"] / tot_r), 2) if tot_o and tot_r else None
        enough = v["reels"] >= MIN_REELS
        pairs.append({"desire": dk, "desire_label": label_name("desire", dk), "position": pk, "position_label": v["cue_text"] or pk,
                      "reels": v["reels"], "outliers": v["outliers"], "lift": lift if enough else None, "raw_lift": lift,
                      "creators": len(v["creators"]), "creator_reads": len(by_desire.get(dk, [])), "enough": enough,
                      "open_spot": bool(enough and lift is not None and lift >= OPEN_LIFT and len(v["creators"]) <= OPEN_MAX_CREATORS),
                      "status": "ok" if enough else f"not enough data ({v['reels']} of {MIN_REELS} Reels)"})
    pairs.sort(key=lambda x: (not x["enough"], -(x["lift"] or 0), -x["reels"]))
    bank_keys = {x["key"] for x in _bank()}
    desires_seen = {i["key"] for i in dims["desire"]["items"]} | set(by_desire)
    creator_level = [{"desire": k, "desire_label": label_name("desire", k), "in_bank": k in bank_keys, "creators": by_desire.get(k, [])}
                     for k in sorted(desires_seen, key=lambda k: (-len(by_desire.get(k, [])), k))]
    rising = [dict(i, dim=d) for d in DIMS for i in dims[d]["items"] if i["direction"] == "rising" or (i["direction"] == "new" and (i["lift"] or 0) >= HOT_LIFT)]
    falling = [dict(i, dim=d) for d in DIMS for i in dims[d]["items"] if i["direction"] == "falling"]
    rising.sort(key=lambda x: -(x["lift"] or 0))
    falling.sort(key=lambda x: (x["lift"] or 0))
    return {"generated_at": _iso(now), "window_days": WINDOW, "min_reels": MIN_REELS, "outlier": OUTLIER,
            "reels_now": len(cur), "reels_prev": len(prev), "creators_now": len({r["creator"] for r in cur}),
            "dims": dims, "pairs": pairs, "creator_level": creator_level, "rising": rising[:8], "falling": falling[:8],
            "rule": (f"lift = the bucket's share of outliers (x >= {OUTLIER:g}) / its share of all Reels, last {WINDOW} days vs the "
                     f"{WINDOW} before; shown with {MIN_REELS}+ Reels; open spot = lift >= {OPEN_LIFT:g} and <= {OPEN_MAX_CREATORS} creators")}


def _hot(t: dict) -> tuple[dict | None, dict | None]:
    bank_keys = {x["key"] for x in _bank()}
    hot = [i for i in t["dims"]["desire"]["items"] if i["enough"] and (i["lift"] or 0) >= HOT_LIFT and i["key"] not in bank_keys]
    spot = [p for p in t["pairs"] if p["open_spot"]]
    return (max(hot, key=lambda i: i["lift"]) if hot else None), (max(spot, key=lambda p: p["lift"]) if spot else None)


def _week(now: datetime) -> str:
    y, w, _ = now.astimezone(timezone(timedelta(hours=7))).isocalendar()
    return f"{y}-W{w:02d}"


def refresh(now: datetime | None = None) -> dict:
    """Recompute and store; freeze this ISO week's proposal the first time one appears (at most one a week)."""
    now = now or _now()
    t = compute(universe(), now)
    STATE.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        prev = _read(OUT, {}) or {}
        proposals = dict(prev.get("proposals") or {})
        wk = _week(now)
        if wk not in proposals:
            hot, spot = _hot(t)
            if hot or spot:
                proposals[wk] = {"at": _iso(now), "desire": hot and {k: hot[k] for k in ("key", "label", "lift", "reels", "outliers", "creators")},
                                 "pos02_idea": spot and {k: spot[k] for k in ("desire", "desire_label", "position", "position_label", "lift", "reels", "creators")}}
        t["proposals"] = dict(sorted(proposals.items())[-12:])
        _write(OUT, t)
    return t


def load() -> dict:
    return _read(OUT, {}) or {}


# ------------------------------------------------------------------ feeds
def weekly_card(md: dict | None = None, now: datetime | None = None) -> dict:
    """{card key: patch} for core/market_desire._wanted: this week's frozen proposal, if any. Never approves anything."""
    now = now or _now()
    t = load()
    wk = _week(now)
    p = (t.get("proposals") or {}).get(wk)
    if not p:
        return {}
    lines, title = [], None
    if p.get("desire"):
        d = p["desire"]
        title = f"Decide: a hot desire outside the bank - {d['label']} (lift {d['lift']:.1f}x)"
        lines.append(f"Hot desire (not in the approved bank): {d['label']} - {d['reels']} Reels, {d['outliers']} outliers, lift "
                     f"{d['lift']:.1f}x, {d['creators']} creators, last {WINDOW} days of the Sourcing creators.")
        lines.append("If you want it in the bank: say so; the Analyst proposes a new bank version (marketing_desire_bank_propose)"
                     " and you approve it as usual. Nothing changes until you decide.")
    if p.get("pos02_idea"):
        s = p["pos02_idea"]
        title = title or f"Decide: an open spot in the market - {s['position_label'][:60]} (lift {s['lift']:.1f}x)"
        lines.append(f"POS-02 idea (hot + open spot): {s['desire_label']} x \"{s['position_label']}\" - lift {s['lift']:.1f}x, only "
                     f"{s['creators']} creator(s). For the Strategist to draft as a POS-02 hypothesis (marketing_pos02_draft_save) and"
                     " for you to decide. Nothing is approved automatically.")
    lines.append(f"Source: Sourcing page -> Market map (#sourcing). Rule: {t.get('rule', '')}. One proposal a week at most ({wk}).")
    return {f"trend:{wk}": {"title": title, "details": "\n".join(lines)}}


def cluster_heat(max_age_days: float = STALE_DAYS, now: datetime | None = None) -> dict:
    """{cluster_id: {points, lift, enough, reels, direction, hint}} - points before the weight. Stale / missing / failing = {}."""
    try:
        t = load()
        now = now or _now()
        if not t or now.timestamp() - _ts(t.get("generated_at")) > max_age_days * 86400:
            return {}
        out = {}
        for i in ((t.get("dims") or {}).get("cluster") or {}).get("items") or []:
            lift = i.get("lift")
            pts = min(10, round((lift - 1) * 5)) if i.get("enough") and lift is not None and lift > 1 else 0
            out[str(i["key"]).upper()] = {"points": max(0, int(pts)), "lift": lift, "enough": i.get("enough"), "reels": i.get("reels"),
                                         "direction": i.get("direction")}
        return out
    except Exception:  # noqa: BLE001 - never block a pick
        return {}


def annotate_heat(rows: list[dict], weight: float | None = None, heat: dict | None = None) -> list[dict]:
    """Adds heat to ranked cluster rows (next_test.rank_clusters). Score += round(weight x points). Hint text on every row."""
    try:
        w = settings()["trend_rank_weight"] if weight is None else float(weight)
    except Exception:  # noqa: BLE001
        w = 0.0
    heat = cluster_heat() if heat is None else heat
    for x in rows:
        h = heat.get(str(x.get("cluster_id") or "").upper())
        pts = int(round(w * h["points"])) if h and h.get("points") else 0
        x["heat"] = {"points": pts, "raw_points": (h or {}).get("points", 0), "lift": (h or {}).get("lift"),
                     "enough": bool((h or {}).get("enough")), "reels": (h or {}).get("reels", 0), "direction": (h or {}).get("direction"),
                     "weight": w}
        if pts:
            x["score"] = x.get("score", 0) + pts
            x["heat_points"] = pts
            x["heat_hint"] = f"+{pts} hot (lift {h['lift']:.1f}×)"
        elif h and h.get("enough") and h.get("lift") is not None:
            x["heat_hint"] = f"market lift {h['lift']:.1f}× (no heat points)"
        else:
            x["heat_hint"] = "market heat: not enough data" if heat else "market heat: no recent data"
    return rows


def _payload(code: str, r: dict) -> dict:
    p = {"url": r.get("url") or f"https://www.instagram.com/{r.get('creator')}/reel/{code}/", "handle": "@" + str(r.get("creator") or "unknown"),
         "summary": (r.get("caption") or "")[:1000]}
    for a, b in (("views", "views"), ("likes", "likes"), ("comments", "comments"), ("duration", "duration_seconds")):
        if isinstance(r.get(a), (int, float)):
            p[b] = r[a]
    return p


def planned_clusters(board_cache: dict, mix_cfg: dict, now: datetime) -> set:
    """cands-reads-1112, pure: the clusters planned for any tester's next Stage A (Tests board cache), from the 2:1 mix switch date on
    (state/stage_a_mix.json "from"); before it, or with the mix switched off, none."""
    start = _ts(mix_cfg.get("from")) if mix_cfg.get("on") else 0
    if not start or now.timestamp() < start:
        return set()
    out = set()
    for rec in (board_cache or {}).values():
        for l in ((rec or {}).get("board") or {}).get("lanes") or []:
            c = str(((l or {}).get("pick") or {}).get("cluster_id") or "").upper()
            if c:
                out.add(c)
    return out


def deep_reads(now: datetime | None = None, dry: bool = False, ci=None) -> dict:
    """Outliers (x >= deep_read_outlier_min, last deep_read_days) + a control sample (deep_read_control_per_day, normal Reels) go to
    the Analyst's source queue through cluster_intelligence.add_reel(cluster_guess, reel); at most deep_read_max_per_day.
    Skips Reels already in the library or already in the queue. dry=True returns the calls and writes nothing."""
    import sourcing as SO
    now = now or _now()
    s = settings()
    if not s.get("deep_read_enabled") and not dry:
        return {"off": True}
    src = _read(STATE / "sourcing.json", {}) or {}
    labels = (_read(STATE / "reel_labels.json", {}) or {}).get("labels") or {}
    reg = _read(DEEP, {"reads": {}}) or {"reads": {}}
    today = now.astimezone(timezone(timedelta(hours=7))).date().isoformat()
    import source_allocation as SA   # R-SOURCE-RESULTS: Production clusters first, then clusters in a running Test; idle / failing: none
    alloc = SA._load(SA.OUT, {}) or {}
    rows = alloc.get("clusters") or {}
    prod = production_ids(alloc)
    import upstream_switches as _US
    budget = _US.on("auto_read_budget", STATE)   # upbank-1125: held until R-SOURCE-RESULTS (amended) is live
    if budget:   # Task 0.4: one shared budget with the talking-head route; Production capped, reserve kept
        done_today = sum(1 for v in reg["reads"].values() if isinstance(v, dict) and str(v.get("day")) == today and not v.get("undone"))
        room = auto_read_room(reg, today, s, False, prod)
        room_p = auto_read_room(reg, today, s, True, prod)
    else:        # the rule in force: its own counter (fixall-1113)
        done_today = sum(1 for v in reg["reads"].values() if str(v.get("day")) == today and v.get("why") != "talking_head_auto")
        room = room_p = max(0, int(s["deep_read_max_per_day"]) - done_today)
    if not room:
        return {"room": 0, "done_today": done_today}
    lib, queue = SO._library(), SO._queue()
    sup = _read(STATE / "source_supply.json", {}) or {}
    live = {c["id"].upper() for c in SO.clusters() if (rows.get(c["id"].upper()) or {}).get("allow_new_pulls")
            and (rows.get(c["id"].upper()) or {}).get("status") in ("production_confirmed", "production", "in_test")}
    live |= planned_clusters(_read(STATE / "tests_board_cache.json", {}) or {}, _read(STATE / "stage_a_mix.json", {}) or {}, now)   # cands-reads-1112
    t0 = (now - timedelta(days=int(s["deep_read_days"]))).timestamp()
    cands = []
    for code, r in (src.get("reels") or {}).items():
        lab = labels.get(code) or {}
        cl = str(cluster_truth(code, lab) or "").upper()
        if code in reg["reads"] or code in lib or code in queue or cl not in live or _ts(r.get("posted_at")) < t0:
            continue
        if budget and stocked(cl, s, sup):   # upbank-1125: a cluster with plenty of free stock gets no auto reads
            continue
        cands.append((code, r, cl))
    outl = sorted([c for c in cands if (c[1].get("x") or 0) >= float(s["deep_read_outlier_min"])],
                  key=lambda c: (SA.rank_of(c[2], alloc), -(c[1].get("x") or 0)))
    ctl_today = sum(1 for v in reg["reads"].values() if str(v.get("day")) == today and v.get("why") == "control")
    rng = random.Random(today)
    normal = [c for c in cands if c[1].get("x") is not None and c[1]["x"] < 1.5]
    rng.shuffle(normal)
    picks = []
    for c in outl:   # upbank-1125: Production picks stop at their share; the reserved rest goes to non-Production clusters
        if len(picks) >= room:
            break
        if c[2] in prod:
            if room_p <= 0:
                continue
            room_p -= 1
        picks.append((c, f"outlier {c[1]['x']:.1f}x"))
    left = room - len(picks)
    picks += [(c, "control") for c in normal[:max(0, min(left, int(s["deep_read_control_per_day"]) - ctl_today))]]
    calls = [{"code": c[0], "cluster": c[2], "why": why, "production": c[2] in prod, "reel": _payload(c[0], c[1])} for c, why in picks]
    if dry or not calls:
        return {"dry_run": dry, "calls": calls, "room": room, "done_today": done_today}
    import source_supply as SS
    CI = ci
    if CI is None:
        import cluster_intelligence as CI
    done = []
    for call in calls:
        with SS._queue_lock():                          # one library writer at a time with the source-supply run
            try:
                CI.add_reel(call["cluster"], call["reel"])
            except ValueError as exc:
                done.append({**call, "error": str(exc)[:200]})
                continue
        reg["reads"][call["code"]] = {"at": _iso(now), "day": today, "cluster": call["cluster"], "why": call["why"], "origin": "trend_auto",
                                      "production": call["production"]}
        deep_add(call["code"], reg["reads"][call["code"]])
        done.append({k: call[k] for k in ("code", "cluster", "why")})
    try:
        with SO._locked() as sd:
            for c in done:
                if not c.get("error"):
                    sd["sends"].setdefault(c["code"], []).append({"at": _iso(now), "by": "trend_auto", "mode": "trend_auto", "cluster": c["cluster"],
                                                                 "content_id": "ig:" + c["code"]})
    except Exception:  # noqa: BLE001
        pass
    return {"sent": done, "room": room, "done_today": done_today}


def ict_day(now: datetime | None = None) -> str:
    return (now or _now()).astimezone(timezone(timedelta(hours=7))).date().isoformat()


def production_ids(alloc: dict | None = None) -> set:
    """upbank-1125: clusters in Production (source_allocation rows), upper case."""
    if alloc is None:
        import source_allocation as SA
        alloc = SA._load(SA.OUT, {}) or {}
    return {str(k).upper() for k, v in ((alloc or {}).get("clusters") or {}).items() if (v or {}).get("status") in PROD_STATUS}


def auto_read_room(reg: dict, day: str, cfg: dict, cluster_is_production: bool, prod: set | None = None) -> int:
    """upbank-1125 Task 0.4, pure: how many more auto reads (both routes) may go out today. One cap (auto_reads_per_day); Production
    clusters may use at most cap - auto_reads_reserve_new of it, so the reserve is kept for non-Production patterns. A logged read is
    Production by its own "production" flag; older rows: the talking-head route, or a cluster in `prod`. Undone reads do not count."""
    cap = int(cfg.get("auto_reads_per_day", DEFAULTS["auto_reads_per_day"]))
    reserve = int(cfg.get("auto_reads_reserve_new", DEFAULTS["auto_reads_reserve_new"]))
    rows = [v for v in ((reg or {}).get("reads") or {}).values() if isinstance(v, dict) and str(v.get("day")) == day and not v.get("undone")]

    def _p(v):
        if "production" in v:
            return bool(v["production"])
        return v.get("why") == "talking_head_auto" or (prod is not None and str(v.get("cluster") or "").upper() in prod)
    room = max(0, cap - len(rows))
    if cluster_is_production:
        room = min(room, max(0, cap - reserve - sum(1 for v in rows if _p(v))))
    return room


def stock_free(cluster: str, sup: dict | None = None) -> int:
    """usable - in_use for a cluster from state/source_supply.json (0 when unknown)."""
    sup = sup if sup is not None else (_read(STATE / "source_supply.json", {}) or {})
    row = ((sup.get("clusters") or {}).get(str(cluster or "").upper()) or {})
    try:
        return max(0, int(row.get("usable") or 0) - int(row.get("in_use") or 0))
    except (TypeError, ValueError):
        return 0


def stocked(cluster: str, cfg: dict, sup: dict | None = None) -> bool:
    return stock_free(cluster, sup) >= int(cfg.get("auto_read_stock_stop", DEFAULTS["auto_read_stock_stop"]))


def trend_codes() -> set:
    """Codes the trend analyzer sent (core/source_supply.py gives them origin trend_auto and a lower priority)."""
    return {c for c, v in ((_read(DEEP, {}) or {}).get("reads") or {}).items() if not (v or {}).get("undone")}


# ------------------------------------------------------------------ the page
def page(now: datetime | None = None) -> dict:
    """What the Sourcing page shows: Rising / Falling chips + the market map (stored picture; refreshed by the labels timer)."""
    t = load()
    now = now or _now()
    if not t:
        return {"empty": True, "rule": "no labels yet: the labels timer fills this in"}
    age_h = (now.timestamp() - _ts(t.get("generated_at"))) / 3600
    lab = _read(STATE / "reel_labels.json", {}) or {}
    s = settings()
    day = now.astimezone(timezone(timedelta(hours=7))).date().isoformat()
    return {"generated_at": t.get("generated_at"), "age_h": round(age_h, 1), "rule": t.get("rule"), "window_days": t.get("window_days"),
            "min_reels": t.get("min_reels"), "reels_now": t.get("reels_now"), "reels_prev": t.get("reels_prev"),
            "creators_now": t.get("creators_now"), "rising": t.get("rising") or [], "falling": t.get("falling") or [],
            "dims": {d: (t.get("dims") or {}).get(d, {}).get("items", [])[:30] for d in DIMS}, "pairs": (t.get("pairs") or [])[:60],
            "creator_level": t.get("creator_level") or [], "labeled": len(lab.get("labels") or {}),
            "spend_today": round(((lab.get("spend") or {}).get(day) or 0.0), 4), "spend_cap": s["label_spend_cap_usd_day"],
            "model": s["label_model"], "proposals": t.get("proposals") or {}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("refresh")
    sub.add_parser("show")
    sub.add_parser("heat")
    sub.add_parser("card")
    d = sub.add_parser("deep")
    d.add_argument("--dry", action="store_true")
    ns = ap.parse_args(argv)
    if ns.cmd == "refresh":
        t = refresh()
        print(json.dumps({k: t[k] for k in ("generated_at", "reels_now", "reels_prev", "creators_now", "rising", "falling", "proposals")}, indent=1, default=str))
    elif ns.cmd == "show":
        print(json.dumps(page(), indent=1, default=str)[:20000])
    elif ns.cmd == "heat":
        print(json.dumps({"weight": settings()["trend_rank_weight"], "heat": cluster_heat()}, indent=1))
    elif ns.cmd == "card":
        print(json.dumps(weekly_card(), indent=1, ensure_ascii=False))
    elif ns.cmd == "deep":
        print(json.dumps(deep_reads(dry=ns.dry), indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
