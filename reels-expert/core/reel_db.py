"""Reel database view (read only): every Reel (EC x RV) with stage, origin, Test, output link, publication and stats.

Built from the existing stores; it writes nothing and keeps no media:
- episode_cards.json (Reel Workspace): ECs, RVs, outputs, Test assignments, published links
- My Reels (Zernio feed) and each Test's qualification read: stats per published post URL
Published posts that appear in a Test read but are not linked to any EC are listed separately so they can be linked.
"""
from __future__ import annotations

try:
    from . import state as S, reel_lineage as RL, reel_workspace as RW
except ImportError:
    import state as S
    import reel_lineage as RL
    import reel_workspace as RW

ORIGIN = {"direct_copy": "Direct Copy", "adapted": "Reference-led", "reference_led": "Reference-led",
          "faithful_adaptation": "Reference-led", "remix": "Remix", "source_mechanic_remix": "Remix",
          "multi_source_dna_synthesis": "Remix", "original": "Original"}
STAGE = {"account_qualification": "Qualification", "stage_a": "Stage A", "stage_b": "Stage B", "production": "Production",
         "c1": "C1 · Hook", "c2": "C2 · Format", "usr_repair": "USR repair", "pvr_repair": "PVR repair",
         "source_preparation": "Source prep"}
FEED_STATS = {"views": "views", "reach": "reach", "likes": "likes", "comments": "comments", "shares": "shares",
              "saves": "saves", "follows": "follows", "profile_visits": "profileViews", "link_clicks": "websiteClicks",
              "skip_pct": "reelsSkipRate"}


def feed_stats(post: dict | None) -> dict:
    """Zernio post metrics in the read's units (avg watch time arrives in milliseconds)."""
    m = (post or {}).get("metrics") or {}
    out = {k: m.get(z) for k, z in FEED_STATS.items() if m.get(z) is not None}
    if m.get("igReelsAvgWatchTime") is not None:
        out["avg_watch_seconds"] = round(m["igReelsAvgWatchTime"] / 1000, 1)
    return out
READ_STATS = ("views", "reach", "likes", "comments", "shares", "saves", "follows", "profile_visits", "link_clicks",
              "us_pct", "three_second_watch_pct", "skip_pct", "avg_watch_seconds")


def origin(card: dict) -> str:
    sf = card.get("source_fidelity") or {}
    mode = sf.get("adaptation_mode") or sf.get("mode") or card.get("material_origin")
    if card.get("stage") in ("account_qualification", "stage_a") or mode == "direct_copy":
        return "Direct Copy"
    return ORIGIN.get(str(mode or "").lower(), "Unknown")


def _title(card: dict) -> str:
    story = card.get("story")
    if isinstance(story, dict) and story.get("title"):
        return str(story["title"])
    return str(card.get("premise") or (card.get("dna") or {}).get("hook") or card.get("id"))[:90]


def build(*, test_id: str = "", profile_id: str = "") -> dict:
    cards = RW._read()["cards"]
    reads = {}
    for camp in S.get_campaigns():
        for row in (camp.get("qualification_read") or {}).get("rows") or []:
            if row.get("reel_url") and row.get("status") != "removed":
                reads.setdefault(RL.canonical_url(row["reel_url"]), {**row, "_test": camp.get("id"), "_profile": camp.get("profile_id")})
    feeds: dict = {}

    def feed(pid):
        if pid not in feeds:
            data = S.get_my_reels(pid) if pid else {}
            feeds[pid] = {RL.canonical_url(r.get("url")): r for r in (data or {}).get("reels") or [] if r.get("url")}
        return feeds[pid]

    rows = []
    for card in cards:
        work = card.get("workspace") or {}
        if work.get("deleted_at") or work.get("archived_at"):
            continue
        tests = [t.get("test_id") for t in work.get("test_assignments") or []]
        pid = work.get("profile_id") or ""
        if (test_id and test_id not in tests) or (profile_id and profile_id != pid):
            continue
        for v in card.get("variants") or []:
            url = v.get("published_url")
            key = RL.canonical_url(url) if url else None
            post = feed(pid).get(key) if key else None
            read = reads.get(key) if key else None
            stats = feed_stats(post)
            if read:
                stats.update({k: read[k] for k in READ_STATS if read.get(k) is not None and k not in stats})
            lin = RL.get(pid, url) if url else None
            removed = bool((lin or {}).get("post_status") == "removed")
            state = ("removed" if removed else "published" if url else "produced" if v.get("output")
                     else "approved" if work.get("status") == "approved" else "in_review" if work.get("status") in ("in_review", "awaiting_operator_ec_approval") else "draft")
            rows.append({"ec_id": card.get("id"), "rv_id": v.get("id"), "title": _title(card), "stage": card.get("stage"),
                         "stage_label": STAGE.get(card.get("stage") or "", card.get("stage") or "—"), "origin": origin(card),
                         "cluster": card.get("strategy_cluster"), "tests": tests, "profile_id": pid, "state": state,
                         "output": v.get("output"), "qa": v.get("qa_status"), "url": url, "published_at": v.get("published_at"),
                         "linked": (v.get("publication_sync") or {}).get("status") == "linked",
                         "thumb": (post or {}).get("thumbnail_url") or (read or {}).get("thumbnail_url"), "stats": stats or None})
    linked = {RL.canonical_url(r["url"]) for r in rows if r.get("url")}
    unlinked = []
    for u, r in reads.items():
        if u in linked or (test_id and r["_test"] != test_id):
            continue
        post = feed(r["_profile"]).get(u)
        stats = feed_stats(post)   # fresh Zernio numbers first, then the Test read (e.g. hand-entered organic US %)
        stats.update({k: r[k] for k in READ_STATS if r.get(k) is not None and k not in stats})
        unlinked.append({"url": u, "test_id": r["_test"], "profile_id": r["_profile"], "n": r.get("n"),
                         "thumb": (post or {}).get("thumbnail_url") or r.get("thumbnail_url"), "published_at": r.get("published_at"),
                         "caption": r.get("caption"), "stats": stats or None, "stats_from_feed": bool(post)})
    # Owner 2026-10-19: published posts exactly matched to Zernio but without EC/RV lineage (core/imported_posts.py).
    try:
        try:
            from . import imported_posts as IPS
        except ImportError:
            import imported_posts as IPS
        imported = IPS.records()
    except Exception:
        imported = []
    seen = {RL.canonical_url(x["url"]) for x in unlinked} | linked
    by_url = {RL.canonical_url(x["url"]): x for x in unlinked}
    for rec in imported:
        if profile_id and rec.get("profile_id") != profile_id:
            continue
        u = rec["instagram_url"]
        manual = {k: v["value"] for k, v in (rec.get("manual") or {}).items()}
        extra = {"imported_id": rec["id"], "reported": manual, "reported_meta": {k: {"source": v.get("source"), "at": v.get("at"), "by": v.get("by")}
                 for k, v in (rec.get("manual") or {}).items()}, "provider_post_id": rec["provider_post_id"], "status": (rec.get("status") or {}).get("value")}
        if u in by_url:
            by_url[u].update(extra)
            continue
        if u in linked:
            continue
        post = feed(rec["profile_id"]).get(u)
        unlinked.append({"url": u, "test_id": None, "profile_id": rec["profile_id"], "n": None,
                         "thumb": (post or {}).get("thumbnail_url"), "published_at": rec.get("published_at"), "caption": (post or {}).get("caption"),
                         "stats": feed_stats(post) or None, "stats_from_feed": bool(post), **extra})
    counts = {k: sum(1 for r in rows if r["state"] == k) for k in ("draft", "in_review", "approved", "produced", "published", "removed")}
    mix = {}
    for r in rows:
        mix[r["origin"]] = mix.get(r["origin"], 0) + 1
    try:
        import json as _json
        from pathlib import Path as _P
        profs = _json.loads((_P(__file__).resolve().parent.parent / "state" / "accounts.json").read_text(encoding="utf-8")).get("profiles") or []
    except Exception:
        profs = []
    handles = {x.get("id"): "@" + str(x.get("ig_handle")).lstrip("@") for x in profs if x.get("id") and x.get("ig_handle")}
    return {"reels": rows, "counts": counts, "origin_mix": mix, "unlinked_posts": unlinked, "accounts": handles,
            "note": "Read only. Stats come from the Zernio feed, else the Test read for the same post. No media is stored."}
