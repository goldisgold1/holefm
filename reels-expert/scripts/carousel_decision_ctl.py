#!/usr/bin/env python3
"""Safe CC4 Carousel queue decision helper (DEV-07 / v1-post-preflight).

Inspects state/carousel_ready.json, state/content_ok.json, and state/carousel_posts.json
for the 3 queued CC4 carousels and provides safe, non-destructive hold/approve actions
for Carousel #2 (c2_drivethru_isz) without deleting any slide artifacts.

Usage:
  .venv/bin/python scripts/carousel_decision_ctl.py --status [--json]
  .venv/bin/python scripts/carousel_decision_ctl.py --hold-c2 [--note "..."]
  .venv/bin/python scripts/carousel_decision_ctl.py --approve-c2 [--note "..."]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))

READY_PATH = ROOT / "state" / "carousel_ready.json"
CONTENT_OK_PATH = ROOT / "state" / "content_ok.json"
POSTS_PATH = ROOT / "state" / "carousel_posts.json"
REVIEW_CACHE_PATH = ROOT / "state" / "review_cache" / "carousels.json"

CC4_CAROUSELS = [
    {
        "alias": "c1_photobooth_isz",
        "num": 1,
        "job_id": "job-20261111-ccopy-cc4-de9sr-ddr4k",
        "ec_id": "EC-1",
        "account": "@scarlett.isz.rose",
    },
    {
        "alias": "c2_drivethru_isz",
        "num": 2,
        "job_id": "job-20261112-ccopy-cc4-dfkvbrxgduk-r2",
        "ec_id": "EC-1",
        "account": "@scarlett.isz.rose",
    },
    {
        "alias": "c3_photobooth_rosei",
        "num": 3,
        "job_id": "job-20261116-ccopy-cc4-de9sr-ddr4k-rosei",
        "ec_id": "EC-1",
        "account": "@scarlett.rose.i",
    },
]

C2 = CC4_CAROUSELS[1]


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_json(path: Path) -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _both_shas_for(job_id: str) -> list[str]:
    # 1. Try review_cache/carousels.json (authoritative BOTH shas shown in Review)
    rc = _load_json(REVIEW_CACHE_PATH)
    for item in rc.get("items") or []:
        if isinstance(item, dict) and item.get("job_id") == job_id and item.get("both"):
            return list(item["both"])
    # 2. Fallback: media_autoclean
    try:
        import media_autoclean as MA
        ready = _load_json(READY_PATH).get("jobs") or {}
        job = ready.get(job_id) or {}
        shas = []
        for sl in job.get("slides") or []:
            p = sl.get("path")
            if p:
                rec = MA.both_of_path(p) if hasattr(MA, "both_of_path") else None
                if rec and rec.get("both_sha"):
                    shas.append(rec["both_sha"])
        if shas:
            return shas
    except Exception:
        pass
    return []


def collect_status() -> dict:
    import carousel_post as CP
    import content_ok as CO

    ready_doc = _load_json(READY_PATH)
    ready_jobs = ready_doc.get("jobs") or {}
    co_doc = CO.load()
    posts_doc = _load_json(POSTS_PATH)
    posts_by_job = {
        p.get("job_id"): p
        for p in (posts_doc.get("posts") or [])
        if isinstance(p, dict) and p.get("job_id")
    }

    rows = []
    for spec in CC4_CAROUSELS:
        jid = spec["job_id"]
        ec = spec["ec_id"]
        key = CO.carousel_key(jid, ec)
        rjob = ready_jobs.get(jid) or {}
        prow = posts_by_job.get(jid) or {}
        both = _both_shas_for(jid)
        co_state, co_rec = CO.state_of(key, both or None, co_doc)
        hold_reason = CP.coo_hold(jid, ec, both or None, co_doc)
        rows.append({
            "num": spec["num"],
            "alias": spec["alias"],
            "job_id": jid,
            "ec_id": ec,
            "account": rjob.get("account") or spec["account"],
            "ready_state": rjob.get("state"),
            "qa": (rjob.get("qa") or {}).get(ec),
            "slides": len(rjob.get("slides") or []),
            "both_count": len(both),
            "content_ok_key": key,
            "content_ok_state": co_state,
            "content_ok_by": co_rec.get("by"),
            "content_ok_at": co_rec.get("at"),
            "coo_hold": hold_reason,
            "queue_request_id": prow.get("request_id"),
            "queue_status": prow.get("status"),
            "scheduled_for": prow.get("scheduled_for"),
            "caption": prow.get("caption"),
        })

    return {
        "at": _now(),
        "carousel_ready_at": ready_doc.get("at"),
        "carousel_posts_enabled": (posts_doc.get("config") or {}).get("enabled"),
        "carousels": rows,
    }


def _update_c2_post_status(new_status: str, note: str) -> dict:
    import carousel_post as CP

    with CP._locked():
        doc = _load_json(POSTS_PATH)
        posts = doc.get("posts") or []
        updated = None
        for p in posts:
            if isinstance(p, dict) and p.get("job_id") == C2["job_id"] and p.get("ec_id") == C2["ec_id"]:
                prev = p.get("status")
                if prev == "published":
                    raise RuntimeError(f"{C2['alias']} is already published; refusing to mutate")
                p["prev_status"] = prev
                p["status"] = new_status
                p["owner_decision_at"] = _now()
                p["owner_decision_note"] = note
                updated = {"request_id": p.get("request_id"), "prev_status": prev, "status": new_status}
                break
        if updated is None:
            return {"updated": False, "reason": "no matching row in state/carousel_posts.json"}
        fd, tmp = tempfile.mkstemp(dir=POSTS_PATH.parent, prefix=".carousel_posts.", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2, ensure_ascii=False)
        os.chmod(tmp, 0o644)
        os.replace(tmp, POSTS_PATH)
        return {"updated": True, **updated}


def hold_c2(note: str) -> dict:
    import content_ok as CO

    jid, ec = C2["job_id"], C2["ec_id"]
    key = CO.carousel_key(jid, ec)
    both = _both_shas_for(jid)
    co_res = CO.decide(
        "Vincent",
        "carousel",
        key,
        "reject",
        both=both,
        note=note,
        meta={"job_id": jid, "ec_id": ec, "alias": C2["alias"]},
    )
    if not co_res.get("ok"):
        raise RuntimeError(f"content_ok.decide failed: {co_res}")
    q_res = _update_c2_post_status("held_by_owner", note)
    return {"action": "hold-c2", "alias": C2["alias"], "content_ok": co_res, "carousel_posts": q_res}


def approve_c2(note: str) -> dict:
    import content_ok as CO

    jid, ec = C2["job_id"], C2["ec_id"]
    key = CO.carousel_key(jid, ec)
    both = _both_shas_for(jid)
    if not both:
        raise RuntimeError(f"No media tool BOTH shas found for {jid}; cannot approve safely")
    co_res = CO.decide(
        "Vincent",
        "carousel",
        key,
        "approve",
        both=both,
        note=note,
        meta={"job_id": jid, "ec_id": ec, "alias": C2["alias"]},
    )
    if not co_res.get("ok"):
        raise RuntimeError(f"content_ok.decide failed: {co_res}")
    q_res = _update_c2_post_status("queued", note)
    return {"action": "approve-c2", "alias": C2["alias"], "content_ok": co_res, "carousel_posts": q_res}


def _print_status_table(st: dict) -> None:
    print(f"CC4 Carousel Queue Status @ {st['at']} (carousel_ready_at={st['carousel_ready_at']}, carousel_posts.enabled={st['carousel_posts_enabled']})")
    print("-" * 110)
    for r in st["carousels"]:
        print(
            f"#{r['num']} {r['alias']:20s} | {r['account']:18s} | slides={r['slides']} (both={r['both_count']}) "
            f"| qa={r['qa']} | content_ok={r['content_ok_state']:8s} | queue={r['queue_status']} | sched={r['scheduled_for']}"
        )
        print(f"    job_id={r['job_id']} | caption={r['caption']!r} | coo_hold={r['coo_hold'] or 'None'}")
    print("-" * 110)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Safe CC4 carousel decision helper (non-destructive).")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--status", action="store_true", help="Show status of the 3 queued CC4 carousels (read-only).")
    g.add_argument("--hold-c2", action="store_true", help="Hold c2_drivethru_isz in content_ok + carousel_posts (no file deletion).")
    g.add_argument("--approve-c2", action="store_true", help="Approve c2_drivethru_isz in content_ok + restore queued status.")
    ap.add_argument("--note", default="", help="Optional decision note recorded in content_ok.json.")
    ap.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = ap.parse_args(argv)

    if args.status:
        st = collect_status()
        if args.json:
            print(json.dumps(st, indent=2, ensure_ascii=False))
        else:
            _print_status_table(st)
        return 0

    if args.hold_c2:
        note = args.note.strip() or "Held via carousel_decision_ctl --hold-c2 (non-destructive)"
        res = hold_c2(note)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    if args.approve_c2:
        note = args.note.strip() or "Approved via carousel_decision_ctl --approve-c2"
        res = approve_c2(note)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    return 2


if __name__ == "__main__":
    sys.exit(main())
