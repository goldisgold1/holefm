"""L24 result metrics for the side channels (PC Claude 2026-11-06; Vincent: "the rest fix all").

Every channel with a quota gets ONE result number, read hourly (core/ops_watch.py) into state/channel_results.json:
  Stories    link taps per Story, last 7 days, per account = link-sticker taps from Instagram's Story insights (the sticker
             carries the account's bridge link in the sticker, never a Stacked link; the bridge card holds the Stacked link — Vincent
             Nov 6), recorded per day as story_reads.json link_taps / Stories posted (Pixel poster, non-dry-run, + the Stories
             counter). No taps recorded = not measured.
  Facebook   tracked-link NET per week per Facebook account (Stacked, ICT weeks): each fan's NET for the week x the fan's
             share on that account's link (state/stacked_net.json, the per-link ledger).
  Carousels  KEEP / ARCHIVE after 9 posts per carousel cluster (each post read at 7 days): KEEP when the posts' median reach is
             >= 1.5x the account's carousel baseline median AND reach-weighted US share >= 30%; else ARCHIVE the cluster and
             start the next proposed one. Under 9 posts = collecting. A verdict puts one card on the Chief of Staff's board.
Run: python core/channel_results.py [--dry]
"""
from __future__ import annotations

import json
import os
import statistics
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))
OUT = STATE / "channel_results.json"
UTC = timezone.utc
CAROUSEL_SAMPLE = 9
CAROUSEL_ATTENTION_X = 1.5
CAROUSEL_USR_MIN = 30.0
RULES = {
    "stories": "Stories: link-sticker taps per Story over 7 days (the sticker carries the bridge link; the bridge card carries the Stacked link). Zernio-posted Stories have no sticker and count as 0 taps by design; phone-posted Stories' taps come from Elle's screenshots or the Pixel.",
    "facebook": "Facebook: tracked-link NET per week per Facebook account (Stacked, ICT weeks).",
    "carousels": (f"Carousels: after {CAROUSEL_SAMPLE} posts in a carousel cluster (each read at 7 days) KEEP when median reach >= "
                  f"{CAROUSEL_ATTENTION_X}x the account's carousel baseline median AND reach-weighted US share >= {CAROUSEL_USR_MIN:.0f}%; "
                  f"else ARCHIVE the cluster and start the next proposed one; under {CAROUSEL_SAMPLE} posts = collecting. "
                  "Since Nov 8 (R-CAROUSEL-*, core/carousel_flow.py): a US miss with attention passed gets ONE USR repair before ARCHIVE; "
                  "Production windows are judged at 1.0x baseline, US 30%, PVR 2.5%."),
}


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _ts(v):
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except (TypeError, ValueError):
        return None


def _write(obj: dict) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".channel_results.", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False, default=str)
    os.chmod(tmp, 0o644)
    os.replace(tmp, OUT)


def stories(now: datetime) -> dict:
    since = now - timedelta(days=7)
    per_day: dict = {}   # (account, ICT day) -> Stories posted; the larger of the two counts per day (never double counted)
    for p in (_load(STATE / "pixel_story_posts.json", {}) or {}).get("posts") or []:
        if p.get("dry_run") or str(p.get("status") or "").startswith("dry"):
            continue
        t = _ts(p.get("posted_at") or p.get("saved_at"))
        if t and t >= since:
            k = (p.get("account"), str(p.get("day") or t.astimezone(timezone(timedelta(hours=7))).date()))
            per_day[k] = per_day.get(k, 0) + 1
    for acct, days in (_load(STATE / "story_reads.json", {}) or {}).items():
        for day, rec in (days or {}).items():
            t = _ts(str(day) + "T12:00:00+07:00")
            if t and t >= since and isinstance(rec, dict):
                per_day[(acct, str(day))] = max(per_day.get((acct, str(day)), 0), int(rec.get("posted") or 0))
    posted: dict = {}
    for (acct, _day), n in per_day.items():
        posted[acct] = posted.get(acct, 0) + n
    taps_by: dict = {}   # link-sticker taps (Instagram Story insights), recorded per account per ICT day
    for acct, days in (_load(STATE / "story_reads.json", {}) or {}).items():
        for day, rec in (days or {}).items():
            t = _ts(str(day) + "T12:00:00+07:00")
            if t and t >= since and isinstance(rec, dict) and rec.get("link_taps") is not None:
                taps_by[acct] = taps_by.get(acct, 0) + int(rec.get("link_taps") or 0)
    hold = (_load(STATE / "stories_hold.json", {}) or {}).get("on")
    rows = {}
    for acct in sorted(set(posted) | set(taps_by)):
        taps = taps_by.get(acct)
        n = posted.get(acct, 0)
        rows[acct] = {"stories_7d": n, "taps_7d": taps,
                      "taps_per_story": round(taps / n, 2) if taps is not None and n else None}
    measured = [r for r in rows.values() if r["taps_per_story"] is not None]
    why = None if measured else ("Stories are on hold" if hold else "no Stories posted in 7 days" if not posted else "no link-sticker taps recorded yet")
    return {"rule": RULES["stories"], "accounts": rows, "hold": bool(hold),
            "result": (round(sum(r["taps_per_story"] for r in measured) / len(measured), 2) if measured else None),
            "result_label": "link taps per Story (7 d)", "not_measured_why": why,
            "posted_7d": sum(posted.values())}


def facebook(now: datetime) -> dict:
    sn = _load(STATE / "stacked_net.json", {}) or {}
    loc = now.astimezone(timezone(timedelta(hours=7)))
    week = (loc.date() - timedelta(days=loc.weekday())).isoformat()
    prev_week = (loc.date() - timedelta(days=loc.weekday() + 7)).isoformat()
    fb_ids = {a.get("account_id"): a.get("account") for a in sn.get("by_account") or []
              if str(a.get("account_id") or "").startswith(("fb_", "facebook_", "bonus_"))}
    rows = {aid: {"account": lab, "net_this_week": 0.0, "net_last_week": 0.0} for aid, lab in fb_ids.items()}
    for f in sn.get("fans") or []:
        shares = f.get("account_ids") if isinstance(f.get("account_ids"), dict) else None
        if shares is None:   # older ledger: shares keyed by label
            lab2id = {lab: aid for aid, lab in fb_ids.items()}
            shares = {lab2id[k]: v for k, v in (f.get("accounts") or {}).items() if k in lab2id}
        nbw = f.get("net_by_week") or {}
        for aid, share in (shares or {}).items():
            if aid in rows:
                rows[aid]["net_this_week"] += float(nbw.get(week) or 0) * float(share or 0)
                rows[aid]["net_last_week"] += float(nbw.get(prev_week) or 0) * float(share or 0)
    for r in rows.values():
        r["net_this_week"] = round(r["net_this_week"], 2)
        r["net_last_week"] = round(r["net_last_week"], 2)
    tot = round(sum(r["net_this_week"] for r in rows.values()), 2)
    return {"rule": RULES["facebook"], "week_of": week, "accounts": rows, "result": tot if rows else None,
            "result_last_week": round(sum(r["net_last_week"] for r in rows.values()), 2) if rows else None,
            "result_label": "tracked-link NET this week (all Facebook accounts)",
            "not_measured_why": None if rows else "no Facebook account owns a Stacked link in the ledger", "source": sn.get("built_ict")}


def _carousel_tests() -> list[dict]:
    out = []
    for c in (_load(STATE / "campaigns.json", {}) or {}).get("campaigns") or []:
        if not isinstance(c, dict):
            continue
        fmt = json.dumps([c.get("format"), c.get("platform"), c.get("ofm_stage"), c.get("evidence_domain")]).lower()
        if "carousel" in fmt:
            out.append(c)
    return out


def carousels(now: datetime) -> dict:
    lanes = {}
    for c in _carousel_tests():
        om = c.get("ofm_metrics") or {}
        posts = [p for p in om.get("posts") or [] if isinstance(p, dict) and p.get("read_at")]
        base = [p for p in om.get("baseline_posts") or [] if isinstance(p, dict)]
        cl = c.get("strategy_cluster")
        cl = (cl.get("id") if isinstance(cl, dict) else cl) or c.get("id")
        reach = [float(p.get("reach") or (p.get("metrics") or {}).get("reach") or 0) for p in posts]
        breach = [float(p.get("reach") or (p.get("metrics") or {}).get("reach") or 0) for p in base]
        usw = [(float(p.get("reach") or (p.get("metrics") or {}).get("reach") or 0), float(p.get("us_pct"))) for p in posts
               if p.get("us_pct") is not None]
        med = statistics.median(reach) if reach else None
        bmed = statistics.median(breach) if breach else None
        usr = (sum(r * u for r, u in usw) / sum(r for r, _ in usw)) if usw and sum(r for r, _ in usw) else None
        n = len(posts)
        if n < CAROUSEL_SAMPLE:
            verdict = "collecting"
        elif med is None or bmed is None or usr is None:
            verdict = "not measured"
        else:
            verdict = "KEEP" if med >= CAROUSEL_ATTENTION_X * bmed and usr >= CAROUSEL_USR_MIN else "ARCHIVE"
        if c.get("evidence_domain") == "carousel":
            try:   # [cartest-1108] R-CAROUSEL-* (Vincent 2026-11-08): the flow decides on the same 7-day reads (one USR repair before
                import carousel_flow as CF   # ARCHIVE, baseline / Production windows, NO RESULT); the old KEEP / ARCHIVE stays as fallback
                _w = CF.verdict_word(c, [x for x in _carousel_tests() if x.get("evidence_domain") == "carousel"])
                if _w:
                    verdict = _w
            except Exception:  # noqa: BLE001
                pass
        lanes[str(cl)] = {"test_id": c.get("id"), "posts_read": n, "median_reach": med, "baseline_median": bmed,
                          "usr_pct": round(usr, 1) if usr is not None else None, "verdict": verdict}
    cp = _load(STATE / "carousel_posts.json", {}) or {}
    return {"rule": RULES["carousels"], "lanes": lanes, "posting_on": bool((cp.get("config") or {}).get("enabled")),
            "result": {v["verdict"]: sum(1 for x in lanes.values() if x["verdict"] == v["verdict"]) for v in lanes.values()} or None,
            "result_label": "carousel clusters by verdict", "not_measured_why": None if lanes else "no carousel Test has posts yet"}


def run(dry: bool = False, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    out = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "stories": stories(now), "facebook": facebook(now), "carousels": carousels(now)}
    prev = _load(OUT, {}) or {}
    cards = dict(prev.get("cards") or {})
    for cl, v in out["carousels"]["lanes"].items():
        if v["verdict"] not in ("KEEP", "ARCHIVE", "USR_REPAIR", "NO_RESULT", "REVIEW", "LOW_REACH"):   # [cartest-1108]
            continue
        key = f"carousel-verdict-{cl}-{v['test_id']}"
        if key in cards or dry:
            continue
        try:
            import auto_verdict as AV
            body = (f"{RULES['carousels']}\nCarousel cluster {cl} (Test {v['test_id']}): {v['posts_read']} posts read; median reach "
                    f"{v['median_reach']} vs baseline {v['baseline_median']} (needs {CAROUSEL_ATTENTION_X}x); US share {v['usr_pct']}% "
                    f"(needs {CAROUSEL_USR_MIN:.0f}%). Verdict: {v['verdict']}. " +
                    {"KEEP": "Carousel Stage A passed: the lane goes to carousel Production (the COS plans the Mon + Thu batches, 3 a week; "
                             "R-CAROUSEL-PROD); hole.fm opens the Production window card.",
                     "ARCHIVE": "Archive this carousel cluster on this account; hole.fm opens the Stage A card for the next confirmed cluster "
                                "(R-CAROUSEL-STAGEA).",
                     "USR_REPAIR": "ONE USR repair: the same 9 source carousels with a new US package (outfit / background / presentation); "
                                   "hole.fm opens the repair card (R-CAROUSEL-REPAIR).",
                     "NO_RESULT": "No numbers 12 h after the read was due: closed as NO RESULT; the next card follows (R-CAROUSEL-NORESULT).",
                     "REVIEW": "Two weak carousel Production windows in a row: the Strategist reviews (R-CAROUSEL-PROD).",
                     "LOW_REACH": "All 9 read but under 3,000 summed reach: owner call. Default: archive this cluster on this account and "
                                  "take the next one."}.get(v["verdict"], ""))
            r = AV._card("custom", "chief", f"Carousel cluster {cl}: {v['verdict']} after {v['posts_read']} posts", body, v["test_id"] or "",
                         key, True, links_ok=str(v["test_id"] or "").startswith("camp_"))
            cards[key] = (r or {}).get("id")
        except Exception as e:  # noqa: BLE001
            cards[key] = f"error: {type(e).__name__}: {str(e)[:120]}"
    out["cards"] = dict(list(cards.items())[-60:])
    if not dry:
        _write(out)
    return out


if __name__ == "__main__":
    print(json.dumps(run(dry="--dry" in sys.argv), indent=1, ensure_ascii=False, default=str)[:5000])
