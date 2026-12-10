"""v198 (task_v198, 2026-10-27): read-only view of the source filter queue (state/source_filter_queue.json) for the
Analyst bot, served by the connector tool marketing_source_filter_queue. Never writes anything.

Ages use the Reel's REAL post date, not the scrape date: the scraped created_at when the scrape had one, else the
date encoded in the Instagram shortcode (media id >> 23 = ms since the IG epoch; accurate to the minute). The queue's
own "N days old" reason was frozen at queue time from created_at-or-scrape-time, so some July Reels read "0 days old".

The queue's fit is c2_candidates' metadata-only score (creator history, watchlist tag, views multiplier, recency; it
never looks at the Reel), so it is shown as fit_metadata with the age error taken out, and the Analyst's video read
(fit_analyst) wins whenever one exists.

v201 (task_v201): fit_score = the Grok Analyst's read (the only video reader); one pool for every cluster (an item's
cluster is where the read routed it); default window 90 days (Vincent 2026-10-26 18:24 CDT). judge_clusters lists the
clusters the Analyst scores in one read; judge_pattern_keys the new-pattern keys already used (reuse them).
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import c2_candidates as CC  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
QUEUE = ROOT / "state" / "source_filter_queue.json"
FORMATS = ROOT / "state" / "formats.json"
SOURCES = ROOT / "state" / "production_sources.json"
WORKSPACE = ROOT / "state" / "research_workspace.json"
_AGE = re.compile(r"(\d+) days? old")
_FIT = re.compile(r"^\s*(\d+)\s*/\s*100")
REVIEW = {"pending": "unreviewed", "rejected": "reviewed_rejected", "recommended": "reviewed_recommended",
          "accepted": "reviewed_accepted", "expired": "expired_unreviewed",
          "unavailable": "unavailable_no_video"}   # v205: Instagram refuses the post and no copy on the server
METADATA_BASIS = ("metadata_only: creator history + watchlist tag + views multiplier + recency; nobody has looked at"
                  " the Reel yet, so treat it as a sort key, not a verdict")


def _read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _iso(t: datetime | None) -> str | None:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def _parse(v) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _h(x) -> str:
    x = str(x or "").strip().lower()
    return x if x.startswith("@") or not x else "@" + x


def created_map() -> dict:
    """{shortcode: scraped created_at} from the Uncategorized outlier examples the queue was built from."""
    out = {}
    for f in (_read(FORMATS, {}).get("formats") or []):
        for it in f.get("outlier_examples") or []:
            c = CC.code(it.get("url"))
            if c and it.get("created_at"):
                out[c] = it["created_at"]
    return out


def assigned_handles() -> dict:
    """{cluster: [@handles]} assigned as Production sources (production_sources.json + 'source_for: Cx' watchlist notes)."""
    clusters = (_read(SOURCES, {}).get("clusters") or {})
    rows = _read(WORKSPACE, {}).get("creators") or {}
    rows = list(rows.values() if isinstance(rows, dict) else rows)
    import vertical_id as _VID
    out = {k: [_h(x) for x in (v.get("handles") or [])] for k, v in clusters.items()}
    for r in rows:
        for c in _VID.parse_source_for(str(r.get("notes") or "")):
            if _h(r.get("handle")) not in out.setdefault(c, []):
                out[c].append(_h(r.get("handle")))
    return out


def _recency(age) -> float:   # c2_candidates.score's recency term
    return 1.0 if age is not None and age <= 45 else 0.4 if age is not None and age <= 120 else 0.0


def row(r: dict, created: dict, now: datetime) -> dict:
    code = str(r.get("content_id") or "").split(":")[-1]
    t, basis = CC.post_time(code, created.get(code))
    age = round((now - t).total_seconds() / 86400, 1) if t else None
    qt = _parse(r.get("queued_at"))
    stated = next((int(m.group(1)) for m in (_AGE.search(str(x)) for x in r.get("reasons") or []) if m), None)
    real_at_queue = (qt - t).total_seconds() / 86400 if t and qt else None
    wrong = stated is not None and real_at_queue is not None and abs(real_at_queue - stated) > 2
    fit = r.get("priority") if "priority" in r else r.get("fit")   # v199: the metadata pre-score is the review order
    fit_fixed = fit
    if isinstance(fit, (int, float)) and stated is not None and real_at_queue is not None:
        fit_fixed = max(0, min(100, round(fit - 10 * (_recency(stated) - _recency(real_at_queue)))))
    vbasis = r.get("fit_basis") if "priority" in r else None
    fit_v = r.get("fit") if str(vbasis or "").startswith("video") else None
    checks = r.get("checks") or {}
    reviewed = r.get("status") in ("rejected", "recommended", "accepted") and not r.get("dna_due")   # v201: pending = waiting for a full Grok read; R-PERSON-PICK: a pick waits for its DNA
    url = str(r.get("url") or "").split("?")[0]
    if url.startswith("/"):
        url = "https://www.instagram.com" + url
    return {"id": r.get("content_id"), "handle": r.get("handle"), "url": url, "cluster": r.get("cluster"),
            "post_date": _iso(t), "post_date_basis": basis, "age_days": age,
            "queue_age_label": stated, "queue_age_label_wrong": wrong,
            "fit_score": fit_v, "fit_basis": vbasis or "not watched yet",
            "video_fit": r.get("video_fit"), "priority": fit_fixed, "priority_basis": "metadata pre-score (order only)",
            "analyst_cluster_fit_note": r.get("analyst_cluster_fit_note"), "reopened": r.get("reopened"),
            "confidence": r.get("confidence"), "band": r.get("band"),
            "views": r.get("views"), "multiplier": r.get("multiplier"),
            "review_status": REVIEW.get(r.get("status"), r.get("status")), "reviewed": bool(reviewed),
            "queue_status": r.get("status"), "checks": checks, "usable": bool(r.get("usable")),
            "rejected_reason": r.get("rejected_reason"), "queued_at": r.get("queued_at"),
            "media": r.get("media"), "us_fit": r.get("us_fit"), "analyst_read": r.get("analyst_read"),
            "rerouted": r.get("rerouted"), "queue_cluster_first": r.get("queue_cluster_first"),
            "expired_reason": r.get("expired_reason"), "superseded_fit": r.get("superseded_fit"),
            "unavailable_reason": r.get("unavailable_reason"), "superseded_accept": r.get("superseded_accept"),
            "origin": r.get("origin"), "reread_after": r.get("reread_after"), "person_pick": r.get("person_pick"), "dna_due": r.get("dna_due"),   # v209; R-PERSON-PICK
            "dual_credit": r.get("dual_credit"), "source_uses": r.get("source_uses")}


def read_waiting() -> dict:
    """clrq-1115: code -> why for every Reel source_video_fit.todo() counts as waiting for a full read: re_judge (rejected,
    flagged after a cluster or model-card change), person_pick (accepted, needs its Reel DNA), recheck (accepted on an old
    partial read), new (pending / recommended, not read yet). The queue tool's status unreviewed used to hide the first three,
    so the Analyst saw 0 waiting while the clear loop counted 230."""
    try:
        import source_video_fit as SVF
        out = {}
        for it in SVF.todo():
            code = str(it.get("content_id") or "").split(":")[-1]
            st = it.get("status")
            out[code] = ("re_judge" if st == "rejected" else "person_pick" if st == "accepted" and it.get("person_pick")
                         else "recheck" if st == "accepted" else "new")
        return out
    except Exception:  # noqa: BLE001  never break the read
        return {}


def overview(cluster=None, source_for=None, status=None, max_age_days=90, handle=None, limit=50, offset=0,
             sort="newest", now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    q = _read(QUEUE, {})
    items = [x for x in (q.get("items") or []) if isinstance(x, dict)]
    created = created_map()
    rows = [row(x, created, now) for x in items]
    waiting = read_waiting()   # clrq-1115: what clear_loop counts as waiting for a read
    for r in rows:
        why = waiting.get(str(r["id"] or "").split(":")[-1])
        r["read_waiting"], r["read_why"] = bool(why), why
    src = assigned_handles()
    if status not in (None, "all", "reviewed", "unreviewed"):
        raise ValueError("status must be reviewed, unreviewed or all")
    if sort not in ("newest", "fit"):
        raise ValueError("sort must be newest or fit")
    want_src = None
    if source_for:
        want_src = set(src.get(str(source_for).upper()) or [])
    hd = _h(handle) if handle else None
    out = []
    for r in rows:
        if cluster and str(r["cluster"] or "").upper() != str(cluster).upper():
            continue
        if want_src is not None and _h(r["handle"]) not in want_src:
            continue
        if hd and _h(r["handle"]) != hd:
            continue
        if status == "reviewed" and not r["reviewed"]:
            continue
        if status == "unreviewed" and not r["read_waiting"] and (r["reviewed"] or r["queue_status"] == "unavailable"):   # v205: nothing to watch; clrq-1115: + re-judge / pick / recheck
            continue
        if max_age_days and (r["age_days"] is None or r["age_days"] > max_age_days):
            continue
        out.append(r)
    if sort == "fit":
        out.sort(key=lambda r: (-(r["fit_score"] if r["fit_score"] is not None else -1), -(r["priority"] or 0)))
    else:
        out.sort(key=lambda r: (r["age_days"] if r["age_days"] is not None else 1e9, -(r["fit_score"] or 0)))
    by_review = {}
    for r in out:
        by_review[r["review_status"]] = by_review.get(r["review_status"], 0) + 1
    limit = max(1, min(int(limit or 50), 200))
    offset = max(0, int(offset or 0))
    try:
        import source_video_fit as SVF
        judge = [{"id": c["id"], "label": c.get("label"), "pattern": str(c.get("pattern") or "")[:500],
                  "guardrail": str(c.get("guardrail") or "")[:400], "origin": c.get("origin"),
                  "also_covers": [x["id"] for x in c.get("also_covers") or []]} for c in SVF.clusters()]
        keys = sorted({(r.get("new_pattern") or {}).get("label") or (r.get("new_pattern") or {}).get("key")
                       for r in SVF.load()["records"].values() if (r.get("new_pattern") or {}).get("key")} - {None})[:60]
    except Exception as exc:   # never break the read
        judge, keys = [{"error": str(exc)[:200]}], []
    sup = _read(ROOT / "state" / "source_supply.json", {})   # v209: what Production counts as its sources
    # slim-1119: counts only. The id lists + per-source uses were ~13k chars on EVERY page (60% of a limit-2 page) and the
    # Analyst workers stopped on cost (Nov 18); each item already carries its own source_uses / dual_credit.
    prod = {cl: {k: c.get(k) for k in ("usable", "used", "in_use", "max_uses", "low", "threshold")}
            | {"dual_credit": len(c.get("dual_credit_ids") or [])}
            for cl, c in (sup.get("clusters") or {}).items() if c.get("production")}
    return {"queue_updated_at": q.get("updated_at"), "rule": q.get("rule"),
            "production_sources": {"generated_at": sup.get("generated_at"), "rule": sup.get("source_rule"), "clusters": prod},
            "judge_clusters": judge, "judge_pattern_keys": keys,
            "filters": {"cluster": cluster, "source_for": source_for, "status": status or "all", "handle": hd,
                        "max_age_days": max_age_days or None, "sort": sort},
            "counts": {"queue_total": len(rows), "matched": len(out), "returned": len(out[offset:offset + limit]),
                       "matched_by_review_status": by_review,
                       "waiting_for_read": sum(1 for r in out if r["read_waiting"]),   # clrq-1115
                       "waiting_for_read_by_why": {w: sum(1 for r in out if r["read_why"] == w)
                                                   for w in sorted({r["read_why"] for r in out if r["read_why"]})},
                       "queue_age_labels_wrong": sum(1 for r in rows if r["queue_age_label_wrong"])},
            "source_handles": ({str(source_for).upper(): sorted(want_src)} if want_src is not None else src),
            "notes": ["age_days and post_date come from the real post date (scraped created_at, else the shortcode); the"
                      " queue's own 'N days old' reason (queue_age_label) was frozen at queue time and is wrong where"
                      " queue_age_label_wrong is true.",
                      "v201: fit_score = the Grok Analyst's read of the Reel in the item's cluster (video_fit has every"
                      " cluster's fit, US, ICP, positioning and quoted reasons); null = waiting for the Analyst (never"
                      " rejected for that). Pass = ICP + positioning + US >= 60 (language + culture + hook) + fit >= 60 in"
                      " the best cluster; an item that fits another cluster better is rerouted there (rerouted). No She is"
                      " NOT check. priority = the metadata pre-score (" + METADATA_BASIS + "), a review order only."
                      " superseded_fit = the old v199 Codex/Claude read, comparison only.",
                      "Read only. A Reel becomes usable only when the Strategist adds it with marketing_cluster_reel_add;"
                      " save a video read with marketing_reel_analysis_save."],
            "offset": offset, "limit": limit, "items": out[offset:offset + limit]}


if __name__ == "__main__":
    print(json.dumps(overview(*sys.argv[1:2]), indent=1)[:4000])
