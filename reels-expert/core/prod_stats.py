"""Production Reel stats for the Morning Report (Vincent 2026-11-08: "port over Production Reels Stats that we track ? read iterative OFM
there are some stats that we track on reels after it enter productions ... its like saves and shit").

Read-only. One record per Production cluster x account, following the Iterative OFM order (repair the first miss: Attention -> USR -> PVR):
  scored   the 9-Reel window numbers of core/production_health (frozen reads, policy pm-001): views / reach vs baseline, organic US, PVR.
  signals  Stage A/B KPI READ: skip <=40%, reached/views <=60%, non-followers >=60%, sends >5/1k, saves >10/1k, watch. They diagnose the next
           EC and never score a window. Numbers = Instagram via Zernio (state/my_reels), Reels 72 h+ only, numerator and denominator from the
           same snapshot, summed, never an average of percentages.
  path     profile -> follows (Pixel read), then the account's 30-day money path from core/funnel_period (bio link, bridge card, arrival,
           subscribers, buyers). Those carry their own sample rule: no verdict until the sample is met, so they never show red.
Left out on purpose as outdated: the "new Production version at 40 Reels" (R-PROD: volume, not versions), oopsie.bio (now the bridge card),
Trials and C1/C2 windows (not in use). Non-followers and replays come from the phone's per-Reel reads (state/phone_metrics.json,
making2-1202 C-RR02); a Reel the phone has not read shows "Not read", never 0.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
MATURE_H = 72.0   # R-PROD: Production reads at 72-96 h


def _load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001  a missing or half-written file just means "Not read"
        return default


def _n(v):
    if isinstance(v, bool):
        return None
    try:
        return None if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return None


def _ts(v):
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _txt(v, unit="", digits=1):
    if v is None:
        return "Not read"
    s = f"{v:,.{digits}f}"
    if digits and s.endswith("." + "0" * digits):
        s = s[: -(digits + 1)]
    return s + unit


def _tile(key, label, v, unit="", target=None, mode="min", target_text=None, note=None, digits=1, text=None, scored=True):
    """mode: min = at least the target, gt = above it, max = at most it. ok stays None when not read or when it cannot give a verdict."""
    ok = None
    if v is not None and target is not None and scored:
        ok = v > target if mode == "gt" else (v <= target if mode == "max" else v >= target)
    if target is not None and target_text is None:
        target_text = {"max": "≤", "gt": ">", "min": ""}[mode] + _txt(float(target), unit, digits)
    return {"key": key, "label": label, "value": v, "text": text or _txt(v, unit, digits), "target_text": target_text, "ok": ok, "note": note,
            "miss": "under" if mode == "min" else "needs"}


def _short_ec(ec_id, n):
    m = re.search(r"EC\d+", str(ec_id or ""))
    return m.group(0) if m else (f"Reel {n}" if n else "Reel")


def _posts_by_test() -> dict:
    out = {}
    raw = (_load(STATE / "reel_posts.json", {}) or {}).get("posts") or []
    for p in (raw.values() if isinstance(raw, dict) else raw):
        if isinstance(p, dict) and p.get("test_id") and p.get("status") == "published":
            out.setdefault(p["test_id"], []).append(p)
    return out


def _metrics(profile_id: str) -> dict:
    """post id -> Zernio post of that account (state/my_reels, refreshed by the hourly sync)."""
    d = _load(STATE / "my_reels" / f"{profile_id}.json", {}) or {}
    out = {}
    for x in d.get("reels") or d.get("posts") or []:
        if not isinstance(x, dict):
            continue
        for k in (x.get("late_post_id"), x.get("id"), x.get("post_id")):
            if k:
                out[str(k)] = x
        if x.get("url"):
            out[str(x["url"]).rstrip("/")] = x
    return out


def _pixel(test_ids) -> dict:
    """reel url -> latest Pixel read row of these Tests (follows; bio taps when the screen had them)."""
    out = {}
    for tid in test_ids or []:
        for f in sorted((STATE / "pixel_reads").glob(f"{tid}-*.json")):   # oldest first: the newest read wins
            for r in (_load(f, {}) or {}).get("rows") or []:
                if isinstance(r, dict) and r.get("reel_url") and r.get("status") == "read":
                    out[str(r["reel_url"]).rstrip("/")] = r
    return out


_CODE = re.compile(r"/(?:reel|reels|p)/([A-Za-z0-9_-]+)")


def _phone() -> dict:
    """making2-1202 C-RR02: reel code -> the phone's newest per-Reel read of non-follower share and replays
    (state/phone_metrics.json, core/phone_metrics the only writer). A Reel the phone never read is absent ("Not read")."""
    d = _load(STATE / "phone_metrics.json", {}) or {}
    out = {}
    for day in sorted((d.get("days") or {}) if isinstance(d, dict) else {}):   # oldest first: the newest read wins
        for a in (d["days"][day] or {}).values() if isinstance(d["days"][day], dict) else ():
            for code, e in ((a.get("reels") or {}).items() if isinstance(a, dict) else ()):
                if isinstance(e, dict) and str(e.get("read_at") or "") >= str((out.get(code) or {}).get("read_at") or ""):
                    out[code] = {"read_at": e.get("read_at"), "non_follower_pct": _n(e.get("non_follower_pct")),
                                 "replays": _n(e.get("replays"))}
    return out


def _sum_ratio(rows, key, per):
    use = [r for r in rows if r.get(key) is not None and r.get("reach")]
    den = sum(r["reach"] for r in use)
    return (round(sum(r[key] for r in use) / den * per, 2) if den else None), len(use)


def _reels(g: dict, posts: list, now: datetime) -> list:
    """Every posted Reel of the cluster: frozen read numbers from production_health, live Instagram numbers from Zernio, Pixel follows."""
    tids = g.get("production_test_ids") or []
    zm, px, ph = _metrics(g.get("profile_id") or ""), _pixel(tids), _phone()
    read = {str(r.get("post_id")): r for r in g.get("reels") or [] if r.get("post_id")}
    seen, rows = set(), []
    for r in list(read.values()) + posts:
        pid = str(r.get("post_id") or r.get("late_post_id") or r.get("zernio_post_id") or r.get("id") or "")
        url = str(r.get("reel_url") or r.get("url") or r.get("permalink") or "").rstrip("/")
        z = zm.get(pid) or zm.get(url)
        key = pid or url or r.get("rv_id")
        if not z and not (r.get("post_id") in read):
            z = next((x for x in zm.values() if r.get("rv_id") and r.get("rv_id") == x.get("rv_id")), None)
        if key in seen or (z and str(z.get("late_post_id") or z.get("id")) in seen):
            continue
        seen.add(key)
        if z:
            seen.add(str(z.get("late_post_id") or z.get("id")))
        m = (z or {}).get("metrics") or {}
        fr = read.get(pid) or {}
        url = url or str((z or {}).get("url") or "").rstrip("/")
        pub = _ts(fr.get("published_at") or (z or {}).get("published_at") or r.get("published_at") or r.get("scheduled_for"))
        age = round((now - pub).total_seconds() / 3600, 1) if pub else None
        reach, views = _n(m.get("reach")), _n(m.get("views"))
        fr_reach, pv = _n(fr.get("reach")), _n(fr.get("profile_visits"))
        watch = _n(m.get("igReelsAvgWatchTime"))
        p = px.get(url) or {}
        cm = _CODE.search(url or "")
        q = ph.get(cm.group(1)) if cm else None
        q = q or {}
        rows.append({"non_follower_pct": q.get("non_follower_pct"), "replays": q.get("replays"),
"ec": _short_ec(r.get("ec_id"), r.get("n")), "ec_id": r.get("ec_id"), "rv_id": r.get("rv_id"), "url": url or None,
                     "published_at": pub.isoformat(timespec="seconds") if pub else None, "age_h": age,
                     "mature": age is not None and age >= MATURE_H,
                     "views": views if views is not None else _n(fr.get("views")), "reach": reach if reach is not None else fr_reach,
                     "views_ratio": _n(fr.get("views_vs_baseline")), "us_pct": _n(fr.get("us_pct")),
                     "profile_visits": pv, "pvr": round(pv / fr_reach * 100, 2) if pv is not None and fr_reach else None,
                     "follows": _n(p.get("follows")), "link_taps": _n(p.get("link_clicks")),
                     "shares": _n(m.get("shares")), "saves": _n(m.get("saves")), "likes": _n(m.get("likes")), "comments": _n(m.get("comments")),
                     "skip_pct": _n(m.get("reelsSkipRate")) if m.get("reelsSkipRate") is not None else _n(fr.get("skip_pct")),
                     "watch_s": round(watch / 1000, 1) if watch else None, "length_s": _n(m.get("videoDurationSeconds"))})
    rows.sort(key=lambda x: -(x.get("views") or 0))
    for x in rows:
        x["saves_1k"] = round(x["saves"] / x["reach"] * 1000, 1) if x.get("saves") is not None and x.get("reach") else None
        x["sends_1k"] = round(x["shares"] / x["reach"] * 1000, 1) if x.get("shares") is not None and x.get("reach") else None
    return rows


FUNNEL = (("bio_link", "Bio link ÷ visits"), ("platform_card", "Bridge card"), ("platform_arrival", "Reach Stacked"), ("subscriber_cvr", "Subscribe rate"),
          ("subs_per_1m", "Subs per 1M views"), ("first_buyer_cvr", "First buy rate"), ("buyers_per_1m", "Buyers per 1M views"), ("repeat_buyer_cvr", "Buy-again rate"))


def _path(profile_id: str, funnel: dict | None) -> list:
    """The account's money path; a check that has not met its sample gives no verdict, it only says what it still needs."""
    acc = next((a for a in (funnel or {}).get("accounts") or [] if a.get("profile_id") == profile_id), None)
    if not acc or not acc.get("applicable"):
        return []
    checks, out = {c.get("key"): c for c in acc.get("checks") or []}, []
    for key, label in FUNNEL:
        c = checks.get(key) or {}
        v, unit = _n(c.get("value")), "/1M" if key.endswith("per_1m") else "%"
        s = c.get("sample") or {}
        have, need = _n(s.get("value")), _n(s.get("required"))
        note = f"sample {have:,.0f}/{need:,.0f}" if have is not None and need else None
        t = _tile(key, label, v, unit, c.get("target"), scored=c.get("status") in ("pass", "below", "fail", "passed", "failed"),
                  note=note, digits=0 if unit == "/1M" else 1)
        t["status"] = c.get("status")
        out.append(t)
    return out


def _first_weak(info: dict, sig: dict, mature_n: int, of: int, group_status: str) -> dict:
    """Iterative OFM: repair the first miss, Attention -> USR -> PVR; skip passing steps; then read the signals for the next EC."""
    usr, pvr, vr, rr = _n(info.get("usr")), _n(info.get("pvr")), _n(info.get("views_ratio")), _n(info.get("reach_ratio"))
    tu, tp = _n(info.get("usr_target")) or 30.0, _n(info.get("pvr_target")) or 2.5
    weak = None
    if vr is not None and vr < 1.0 and (rr is None or rr < 1.0):
        weak = ("attention", f"Views {round(vr, 2):g}× baseline (needs 1×)")
    elif usr is not None and usr < tu:
        weak = ("usr", f"Organic US {round(usr, 1):g}% (needs {tu:g}%)")
    elif pvr is not None and pvr < tp:
        weak = ("pvr", f"PVR {round(pvr, 1):g}% (needs {tp:g}%)")
    hints = []
    skip, sends, saves = sig.get("skip"), sig.get("sends"), sig.get("saves")
    if skip is not None and skip > 40:
        hints.append("Skip over 40%: the first second is the weak part, pick stronger Hooks.")
    elif sends is not None and sends <= 5:
        hints.append("People watch but rarely send: plant one hidden detail worth sending in the next EC, if the story fits.")
    if skip is not None and skip <= 40 and saves is not None and saves <= 10:
        hints.append("Few saves: check the payoff gives a reason to come back.")
    word = "so far" if mature_n < of else "this window"
    if group_status == "within" and not weak:
        verdict = "Holding: keep posting fresh ECs, bank the stories that repeat."
    elif mature_n < of:
        verdict = f"No verdict yet: {mature_n} of {of} Reels read."
    else:
        verdict = "One weak window = Watch; 2 in a row = review."
    return {"key": weak[0] if weak else None, "text": (f"{weak[1]} {word}" if weak else f"Nothing under target {word}"), "verdict": verdict, "hints": hints[:2]}


def group(g: dict, posts: list, funnel: dict | None, now: datetime) -> dict:
    info, nw, counts, queue = g.get("informational") or {}, g.get("next_window") or {}, g.get("counts") or {}, g.get("queue") or {}
    base = g.get("baseline") or {}
    rows = _reels(g, posts, now)
    posted = [r for r in rows if r.get("published_at")]
    grown = [r for r in posted if r["mature"] and r.get("reach")]
    young = len(posted) - len([r for r in posted if r["mature"]])
    of = int(nw.get("of") or 9)
    mature_n = int(counts.get("mature") or 0)

    views = sum(r["views"] for r in grown if r.get("views") is not None)
    reach = sum(r["reach"] for r in grown)
    sends, sends_n = _sum_ratio(grown, "shares", 1000)
    saves, saves_n = _sum_ratio(grown, "saves", 1000)
    comments, _c = _sum_ratio(grown, "comments", 1000)
    weighted = [r for r in grown if r.get("skip_pct") is not None and r.get("views")]
    wv = sum(r["views"] for r in weighted)
    skip = round(sum(r["skip_pct"] * r["views"] for r in weighted) / wv, 1) if wv else None
    watched = [r for r in grown if r.get("watch_s") and r.get("views")]
    wv2 = sum(r["views"] for r in watched)
    watch = round(sum(r["watch_s"] * r["views"] for r in watched) / wv2, 1) if wv2 else None
    length = [r for r in watched if r.get("length_s")]
    wv3 = sum(r["views"] for r in length)
    clip = round(sum(r["length_s"] * r["views"] for r in length) / wv3, 1) if wv3 else None
    rv = round(reach / views * 100, 1) if views else None
    # making2-1202 C-RR02: the phone's non-follower share, weighted by reach (= non-follower reach / reach, summed), and replays per
    # 1K views (summed replays / summed views); only Reels the phone read count, none read = "Not read"
    nfr = [r for r in grown if r.get("non_follower_pct") is not None and r.get("reach")]
    nfd = sum(r["reach"] for r in nfr)
    nonf = round(sum(r["non_follower_pct"] * r["reach"] for r in nfr) / nfd, 1) if nfd else None
    rpl = [r for r in grown if r.get("replays") is not None and r.get("views")]
    rpd = sum(r["views"] for r in rpl)
    replays = round(sum(r["replays"] for r in rpl) / rpd * 1000, 1) if rpd else None
    visits = [r for r in grown if r.get("profile_visits") is not None and r.get("follows") is not None]
    vsum = sum(r["profile_visits"] for r in visits)
    follows = sum(r["follows"] for r in visits) if visits else None
    fpv = round(follows / vsum * 100, 1) if follows is not None and vsum else None

    scored = [
        _tile("views_ratio", "Views vs baseline", _n(info.get("views_ratio")), "×", 1.0, digits=2,
              note=None if _n(info.get("views_median")) is None else f"median {info['views_median']:,.0f}"),
        _tile("reach_ratio", "Reach vs baseline", _n(info.get("reach_ratio")), "×", digits=2, note="views or reach, either holds it"),
        _tile("usr", "Organic US", _n(info.get("usr")), "%", _n(info.get("usr_target")) or 30.0),
        _tile("pvr", "PVR", _n(info.get("pvr")), "%", _n(info.get("pvr_target")) or 2.5),
    ]
    signals = [
        _tile("saves", "Saves per 1K", saves, "", 10, "gt"),
        _tile("sends", "Sends per 1K", sends, "", 5, "gt"),
        _tile("skip", "Skip rate", skip, "%", 40, "max"),
        _tile("reach_views", "Reach ÷ views", rv, "%", 60, "max"),
        _tile("watch", "Average watch", watch, " s", note=(f"on a {clip:g} s clip, so they rewatch" if watch and clip and watch > clip else (f"on a {clip:g} s clip" if clip else None))),
        _tile("comments", "Comments per 1K", comments),
        _tile("non_followers", "Non-followers", nonf, "%", 60,
              note=f"phone read, {len(nfr)} Reel{'' if len(nfr) == 1 else 's'}" if nfr else None),
        _tile("replays", "Replays", replays, note=f"per 1K views, phone read, {len(rpl)} Reel{'' if len(rpl) == 1 else 's'}" if rpl else None),
    ]
    path = []
    if follows is not None:
        path.append(_tile("follows", "Follows ÷ visits", fpv, "%", 8, note=f"{follows:,.0f} follows, target 8–15%"))
    path += _path(g.get("profile_id"), funnel)
    fw = _first_weak(info, {"skip": skip, "sends": sends, "saves": saves}, mature_n, of, g.get("status") or "")

    # One line for the row: only what is wrong or what is next. Details stay under the row.
    bits = [f"{len(posted)} posted", f"{young} under 72 h" if young else ""]
    if queue.get("produced_unpublished"):
        bits.append(f"{queue['produced_unpublished']} made, not posted")
    value = " · ".join(x for x in (f"US {round(info['usr'], 1):g}%" if _n(info.get("usr")) is not None else "", f"PVR {round(info['pvr'], 1):g}%" if _n(info.get("pvr")) is not None else "",
                                   f"Saves {round(saves, 1):g}/1K" if saves is not None else "") if x)
    return {"key": g.get("key"), "handle": g.get("handle"), "cluster": g.get("cluster"), "format": g.get("format"), "profile_id": g.get("profile_id"),
            "test_ids": g.get("production_test_ids") or [], "status": g.get("status"), "status_label": g.get("status_label"), "why": g.get("why"),
            "posted": len(posted), "mature": mature_n, "of": of, "young": young, "line": " · ".join(x for x in bits if x), "value": " · ".join(x for x in (value, f"{mature_n} of {of} read") if x), "first_weak": fw,
            "baseline": {"views": _n(base.get("views_median")), "reach": _n(base.get("reach_median")), "reels": base.get("reels"), "ok": bool(base.get("configured")),
                         "problems": base.get("problems") or []},
            "scored": scored, "signals": [t for t in signals if t["value"] is not None], "path": [t for t in path if t["value"] is not None],
            "not_read": [t["label"] + (f" (target {t['target_text']})" if t.get("target_text") else "") for t in signals if t["value"] is None],
            "path_not_read": [t["label"] for t in path if t["value"] is None], "reels": rows,
            "signal_reels": len(grown), "signal_note": f"{len(grown)} Reel{'' if len(grown) == 1 else 's'} 72 h+, Instagram totals now" if grown else "No Reel is 72 h old yet"}


def build(state: dict, now: datetime | None = None) -> list:
    now = now or datetime.now(timezone.utc)
    groups = ((state or {}).get("production_health") or {}).get("groups") or []
    if not groups:
        return []
    try:
        import funnel_period as FP
        funnel = FP.cached("30")
    except Exception:  # noqa: BLE001  the money path is optional; the Reel stats still show
        funnel = None
    by_test = _posts_by_test()
    out = []
    for g in groups:
        posts = [p for tid in g.get("production_test_ids") or [] for p in by_test.get(tid, [])]
        out.append(group(g, posts, funnel, now))
    return out


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(ROOT / "core"))
    import production_health as PH
    print(json.dumps(build({"production_health": PH.build() if hasattr(PH, "build") else {}}), indent=1, ensure_ascii=False)[:6000])
