#!/usr/bin/env python3
"""Read-only overnight sales & HoleAI chat health audit for Morning Brief.

Reads ONLY local read-only sources (never edits /opt/holeai or /etc/caddy, never reads secrets):
  - /opt/holeai/data/workspace.sqlite (SQLite URI ?mode=ro)
  - /home/admin/reels-expert/state/sale_feed.jsonl + sale_feed_health.json
  - /home/admin/reels-expert/state/whale_log.jsonl (optional, if present)
  - systemctl is-active holeai (fast status probe)

Outputs compact JSON in <3s:
  {overnight_sales_usd, paying_buyers, chat_health: {status, msgs_24h, errors_24h, summary, breakdown}}
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HOLEAI_DB = Path("/opt/holeai/data/workspace.sqlite")
STATE_DIR = Path("/home/admin/reels-expert/state")
SALE_FEED = STATE_DIR / "sale_feed.jsonl"
SALE_FEED_HEALTH = STATE_DIR / "sale_feed_health.json"
WHALE_LOG = STATE_DIR / "whale_log.jsonl"

AUDIT_CHUNK_SIZE = 15_000
MAX_AUDIT_CHUNKS = 20  # covers ~300k rows (~25 days at ~12k audits/day)


def _iso_utc(ms: float | int | None) -> str | None:
    if not ms:
        return None
    try:
        return datetime.fromtimestamp(float(ms) / 1000.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return None


def _parse_iso_ms(val: Any) -> int | None:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return int(val if val > 1e11 else val * 1000)
    s = str(val).strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000)
    except Exception:
        return None


def _load_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    out: list[dict[str, Any]] = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                if isinstance(obj, dict):
                    out.append(obj)
            except Exception:
                continue
    except Exception:
        return []
    return out


def _service_active(unit: str = "holeai") -> bool:
    try:
        proc = subprocess.run(
            ["systemctl", "is-active", unit],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
        return proc.stdout.strip() == "active"
    except Exception:
        return False


def _resolve_buyer(
    conv_id: str | None,
    buyer_user_id: str | None,
    convs_by_id: dict[str, dict[str, Any]],
    convs_by_fan_uid: dict[str, dict[str, Any]],
) -> tuple[str, str, str]:
    conv = convs_by_id.get(conv_id or "") or convs_by_fan_uid.get(buyer_user_id or "")
    if conv:
        plat = conv.get("platform") or {}
        fan = conv.get("fan") or {}
        pkind = str(plat.get("kind") or "unknown")
        uid = str(plat.get("fanUserId") or plat.get("chatId") or buyer_user_id or conv.get("id") or "unknown")
        handle = (
            plat.get("fanUsername")
            or fan.get("nickname")
            or fan.get("name")
            or uid
        )
        if pkind == "telegram" and plat.get("fanUsername") and not str(handle).startswith("@"):
            handle = f"@{handle}"
        return uid, str(handle), pkind
    uid = str(buyer_user_id or conv_id or "unknown")
    return uid, uid, "stacked" if (buyer_user_id or "").startswith("user_") else "unknown"


def run_audit(hours: float = 24.0) -> dict[str, Any]:
    now_ms = int(time.time() * 1000)
    cut_ms = int(now_ms - hours * 3600.0 * 1000.0)
    service_active = _service_active("holeai")

    # Read sale_feed health (Stacked API read-only feed maintained by reels-sale-feed.timer)
    sf_health = _load_json(SALE_FEED_HEALTH)
    sf_ok = bool(sf_health.get("ok")) if sf_health else None
    sf_read_ms = _parse_iso_ms(sf_health.get("read_at"))
    sf_age_s = int((now_ms - sf_read_ms) / 1000) if sf_read_ms else None

    if not HOLEAI_DB.exists():
        return {
            "window_hours": hours,
            "generated_at_utc": _iso_utc(now_ms),
            "overnight_sales_usd": 0.0,
            "paying_buyers": [],
            "chat_health": {
                "status": "DEGRADED",
                "msgs_24h": 0,
                "errors_24h": 1,
                "summary": f"HoleAI SQLite missing at {HOLEAI_DB}; service_active={service_active}.",
                "breakdown": {"service_active": service_active, "db_missing": True},
            },
        }

    conn = sqlite3.connect(f"file:{HOLEAI_DB}?mode=ro", uri=True, timeout=4.0)
    try:
        cur = conn.cursor()

        # 1. Load all conversations (tiny: ~80-200 rows)
        convs_by_id: dict[str, dict[str, Any]] = {}
        convs_by_fan_uid: dict[str, dict[str, Any]] = {}
        recent_cids: list[str] = []
        for cid, ds, upd in cur.execute("SELECT id, data, updated_at FROM records WHERE kind='conversation'"):
            try:
                d = json.loads(ds)
            except Exception:
                continue
            convs_by_id[cid] = d
            fan_uid = (d.get("platform") or {}).get("fanUserId")
            if fan_uid:
                convs_by_fan_uid[str(fan_uid)] = d
            if upd >= cut_ms:
                recent_cids.append(cid)

        # 2. Load messages & jobs for recently updated conversations via by_conversation index
        fan_msgs = 0
        ai_msgs = 0
        human_msgs = 0
        active_msg_convs: set[str] = set()
        offers_sent = 0
        msg_platforms: Counter[str] = Counter()

        for cid in recent_cids:
            pkind = str((convs_by_id.get(cid, {}).get("platform") or {}).get("kind") or "unknown")
            for (ds, upd) in cur.execute(
                "SELECT data, updated_at FROM records WHERE kind='message' AND json_extract(data,'$.conversationId')=? AND updated_at >= ?",
                (cid, cut_ms),
            ):
                try:
                    m = json.loads(ds)
                except Exception:
                    continue
                ts = _parse_iso_ms(m.get("at")) or upd
                if ts < cut_ms:
                    continue
                role = m.get("role")
                if role == "fan":
                    fan_msgs += 1
                elif role == "ai":
                    ai_msgs += 1
                else:
                    human_msgs += 1
                active_msg_convs.add(cid)
                msg_platforms[pkind] += 1
                offer = m.get("offer")
                if isinstance(offer, dict) and float(offer.get("price") or 0) > 0:
                    offers_sent += 1

        failed_jobs = 0
        timeout_jobs = 0
        cancelled_replier = 0
        held_for_review = 0
        for cid in recent_cids:
            for (ds, upd) in cur.execute(
                "SELECT data, updated_at FROM records WHERE kind='job' AND json_extract(data,'$.conversationId')=? AND updated_at >= ?",
                (cid, cut_ms),
            ):
                try:
                    j = json.loads(ds)
                except Exception:
                    continue
                st = j.get("status")
                err = str(j.get("error") or "")
                if st == "failed":
                    failed_jobs += 1
                    if "timed out" in err.lower() or "timeout" in err.lower():
                        timeout_jobs += 1
                elif st == "cancelled" and j.get("kind") == "reply" and "upstream usage" in err.lower():
                    cancelled_replier += 1
                elif st == "needs_review":
                    held_for_review += 1

        # 3. Outbox records (Telegram + Stacked) in window
        outbox_sent = 0
        outbox_failed = 0
        for kind in ("telegram_outbox", "outbox"):
            for (ds, upd) in cur.execute(
                "SELECT data, updated_at FROM records WHERE kind=? AND updated_at >= ?",
                (kind, cut_ms),
            ):
                try:
                    ob = json.loads(ds)
                except Exception:
                    continue
                st = ob.get("status")
                if st in ("sent", "done"):
                    outbox_sent += 1
                elif st in ("failed", "error", "refused"):
                    outbox_failed += 1

        # 4. Payment records from SQLite (all rows: <200 total, ~10ms)
        # Keep lookup maps by tx id for enriching sale_feed.jsonl with buyer info
        sqlite_tx_info: dict[str, dict[str, Any]] = {}
        sqlite_sales_in_window: dict[str, dict[str, Any]] = {}

        for kind, rid, ds, upd in cur.execute(
            "SELECT kind, id, data, updated_at FROM records WHERE kind IN ('stacked_tx','tip','tg_paid_link_sale','purchase','dropfans_sale')"
        ):
            try:
                d = json.loads(ds)
            except Exception:
                continue

            if kind == "stacked_tx":
                tx = d.get("transaction") or {}
                tx_id = str(rid)
                at_ms = _parse_iso_ms(tx.get("occurredAt")) or upd
                net_usd = float(tx.get("netCreatorUnitAmount") or 0) / 100.0
                gross_usd = float(tx.get("paidUnitAmount") or 0) / 100.0
                uid, handle, plat = _resolve_buyer(None, tx.get("buyerUserId"), convs_by_id, convs_by_fan_uid)
                sqlite_tx_info[tx_id] = {
                    "buyer_id": uid,
                    "handle": handle,
                    "platform": plat,
                    "net_usd": net_usd,
                    "gross_usd": gross_usd,
                    "kind": str(tx.get("type") or d.get("kind") or "stacked"),
                    "at_ms": at_ms,
                }
                if at_ms >= cut_ms and net_usd > 0:
                    sqlite_sales_in_window[f"stacked:{tx_id}"] = {
                        "tx_id": f"stacked:{tx_id}",
                        "buyer_id": uid,
                        "handle": handle,
                        "platform": plat,
                        "amount_usd": round(net_usd, 2),
                        "kind": str(tx.get("type") or d.get("kind") or "stacked"),
                        "timestamp_utc": _iso_utc(at_ms),
                    }

            elif kind == "tip":
                if d.get("simulated"):
                    continue
                tx_id = str(d.get("transactionId") or rid)
                at_ms = _parse_iso_ms(d.get("at")) or upd
                amt = float(d.get("amountUsd") or 0)
                uid, handle, plat = _resolve_buyer(d.get("conversationId"), None, convs_by_id, convs_by_fan_uid)
                sqlite_tx_info.setdefault(tx_id, {})
                sqlite_tx_info[tx_id].update({
                    "buyer_id": uid,
                    "handle": handle,
                    "platform": plat,
                    "gross_usd": amt,
                    "kind": "tip",
                    "at_ms": at_ms,
                })
                if at_ms >= cut_ms and amt > 0:
                    sqlite_sales_in_window.setdefault(f"stacked:{tx_id}", {
                        "tx_id": f"stacked:{tx_id}",
                        "buyer_id": uid,
                        "handle": handle,
                        "platform": plat,
                        "amount_usd": round(amt, 2),
                        "kind": "tip",
                        "timestamp_utc": _iso_utc(at_ms),
                    })

            elif kind == "tg_paid_link_sale":
                tx_id = str(rid)
                at_ms = _parse_iso_ms(d.get("at")) or upd
                amt = float(d.get("cents") or 0) / 100.0
                uid, handle, plat = _resolve_buyer(d.get("conversationId"), None, convs_by_id, convs_by_fan_uid)
                sqlite_tx_info.setdefault(tx_id, {})
                sqlite_tx_info[tx_id].update({
                    "buyer_id": uid,
                    "handle": handle,
                    "platform": plat,
                    "gross_usd": amt,
                    "kind": "tg_paid_link",
                    "at_ms": at_ms,
                })
                if at_ms >= cut_ms and amt > 0:
                    sqlite_sales_in_window.setdefault(f"stacked:{tx_id}", {
                        "tx_id": f"stacked:{tx_id}",
                        "buyer_id": uid,
                        "handle": handle,
                        "platform": plat,
                        "amount_usd": round(amt, 2),
                        "kind": "tg_paid_link",
                        "timestamp_utc": _iso_utc(at_ms),
                    })

            elif kind == "dropfans_sale":
                at_ms = _parse_iso_ms(d.get("at")) or upd
                amt = float(d.get("cents") or 0) / 100.0
                uid, handle, plat = _resolve_buyer(d.get("conversationId"), None, convs_by_id, convs_by_fan_uid)
                key = f"dropfans:{rid}"
                if at_ms >= cut_ms and amt > 0:
                    sqlite_sales_in_window[key] = {
                        "tx_id": key,
                        "buyer_id": uid,
                        "handle": handle,
                        "platform": plat,
                        "amount_usd": round(amt, 2),
                        "kind": "dropfans_ppv",
                        "timestamp_utc": _iso_utc(at_ms),
                    }

            elif kind == "purchase":
                if d.get("simulated"):
                    continue
                at_ms = _parse_iso_ms(d.get("at")) or upd
                amt = float(d.get("price") or 0)
                tx_ref = str(d.get("transactionId") or f"purchase:{rid}")
                uid, handle, plat = _resolve_buyer(d.get("conversationId"), None, convs_by_id, convs_by_fan_uid)
                if tx_ref.startswith("stacked:"):
                    raw_tx = tx_ref.split(":", 1)[1]
                    sqlite_tx_info.setdefault(raw_tx, {})
                    sqlite_tx_info[raw_tx].setdefault("buyer_id", uid)
                    sqlite_tx_info[raw_tx].setdefault("handle", handle)
                    sqlite_tx_info[raw_tx].setdefault("platform", plat)
                if at_ms >= cut_ms and amt > 0:
                    sqlite_sales_in_window.setdefault(tx_ref, {
                        "tx_id": tx_ref,
                        "buyer_id": uid,
                        "handle": handle,
                        "platform": plat,
                        "amount_usd": round(amt, 2),
                        "kind": "dropfans_ppv" if tx_ref.startswith("dropfans:") else "ppv",
                        "timestamp_utc": _iso_utc(at_ms),
                    })

        # 5. Polling / heartbeat metadata (NEVER touches secret rows)
        meta_rows = {
            mid: json.loads(ds)
            for mid, ds in cur.execute(
                "SELECT id, data FROM records WHERE kind='meta' AND id IN ('telegram','stacked','sales_watch_heartbeat')"
            )
        }
        tg_meta = meta_rows.get("telegram") or {}
        st_meta = meta_rows.get("stacked") or {}
        tg_poll_age_s = int((now_ms - int(tg_meta["lastPollAt"])) / 1000) if tg_meta.get("lastPollAt") else None
        st_poll_age_s = int((now_ms - int(st_meta["lastPollAt"])) / 1000) if st_meta.get("lastPollAt") else None
        tg_last_error = tg_meta.get("lastError")
        st_last_error = st_meta.get("lastError")

        # 6. Tail-scan clustered rowid for 24h audit events (fast: ~250ms, skips *_config_changed JSON transfer)
        audit_counts: Counter[str] = Counter()
        pipeline_cancel_audits = 0
        pipeline_hard_audits = 0
        max_rid = cur.execute("SELECT MAX(rowid) FROM records").fetchone()[0] or 0
        hi = max_rid
        chunks = 0
        while hi > 0 and chunks < MAX_AUDIT_CHUNKS:
            lo = max(0, hi - AUDIT_CHUNK_SIZE)
            rows = cur.execute(
                """
                SELECT kind, updated_at,
                       CASE WHEN kind='audit' AND updated_at >= ? AND data NOT LIKE '%config_changed%' THEN data ELSE NULL END
                FROM records WHERE rowid > ? AND rowid <= ?
                """,
                (cut_ms, lo, hi),
            ).fetchall()
            chunks += 1
            saw_audit = False
            hit_window = 0
            for k, upd, ds in rows:
                if k == "audit":
                    saw_audit = True
                    if upd >= cut_ms:
                        hit_window += 1
                        if ds is not None:
                            try:
                                ad = json.loads(ds)
                            except Exception:
                                continue
                            act = str(ad.get("action") or "unknown")
                            audit_counts[act] += 1
                            if act == "pipeline_failed":
                                err_s = str(ad.get("error") or "")
                                if err_s.startswith("Canceled"):
                                    pipeline_cancel_audits += 1
                                else:
                                    pipeline_hard_audits += 1
            if saw_audit and hit_window == 0:
                break
            hi = lo
    finally:
        conn.close()

    # 7. Merge & deduplicate sales from sale_feed.jsonl (authoritative Stacked NET) + SQLite + optional whale_log
    merged_sales: dict[str, dict[str, Any]] = {}
    refunds_usd = 0.0

    for row in _load_jsonl(SALE_FEED):
        at_ms = _parse_iso_ms(row.get("at"))
        if not at_ms or at_ms < cut_ms:
            continue
        net = float(row.get("net") or 0.0)
        tx_raw = str(row.get("tx") or row.get("id") or "")
        if row.get("kind") == "refund" or net < 0:
            refunds_usd += abs(net)
            continue
        if net <= 0:
            continue
        key = f"stacked:{tx_raw}"
        info = sqlite_tx_info.get(tx_raw) or {}
        merged_sales[key] = {
            "tx_id": key,
            "buyer_id": info.get("buyer_id") or f"stacked_tx:{tx_raw}",
            "handle": info.get("handle") or str(row.get("account") or "untraced"),
            "platform": info.get("platform") or "stacked",
            "amount_usd": round(net, 2),
            "kind": str(row.get("type") or row.get("kind") or "stacked"),
            "timestamp_utc": _iso_utc(at_ms),
        }

    # Add SQLite-only sales (e.g., DropFans Telegram sales or very recent Stacked sales not yet in sale_feed)
    for key, sale in sqlite_sales_in_window.items():
        if key not in merged_sales:
            merged_sales[key] = sale

    # Optional off-platform whale log
    for idx, row in enumerate(_load_jsonl(WHALE_LOG)):
        at_ms = _parse_iso_ms(row.get("at") or row.get("date"))
        if not at_ms or at_ms < cut_ms:
            continue
        amt = float(row.get("usd") or row.get("amount_usd") or row.get("net") or 0.0)
        if amt <= 0:
            continue
        key = f"whale_log:{row.get('id') or idx}"
        merged_sales[key] = {
            "tx_id": key,
            "buyer_id": str(row.get("fan_id") or row.get("buyer_id") or row.get("fan") or "off_platform"),
            "handle": str(row.get("handle") or row.get("fan") or row.get("note") or "off_platform_whale"),
            "platform": str(row.get("platform") or "off_platform"),
            "amount_usd": round(amt, 2),
            "kind": "off_platform_whale",
            "timestamp_utc": _iso_utc(at_ms),
        }

    paying_buyers = sorted(
        [s for s in merged_sales.values() if s["amount_usd"] > 0],
        key=lambda x: x.get("timestamp_utc") or "",
    )
    overnight_sales_usd = round(max(0.0, sum(s["amount_usd"] for s in paying_buyers) - refunds_usd), 2)

    # 8. Compute operational errors & stability verdict
    tg_poll_failed = audit_counts.get("telegram_poll_failed", 0)
    st_poll_failed = audit_counts.get("stacked_poll_failed", 0)
    flush_tick_errs = (
        audit_counts.get("engine_tick_failed", 0)
        + audit_counts.get("stacked_flush_failed", 0)
        + audit_counts.get("telegram_flush_failed", 0)
        + audit_counts.get("learning_cycle_failed", 0)
    )
    outbox_audit_errs = (
        audit_counts.get("outbox_failed", 0)
        + audit_counts.get("outbox_refused", 0)
        + audit_counts.get("telegram_unlock_in_chat_failed", 0)
    )
    brain_fallback = audit_counts.get("brain_fallback", 0)
    draft_rejected = audit_counts.get("writer_draft_rejected", 0)
    grounding_missed = audit_counts.get("grounding_missed", 0)
    rewrite_or_salvage = audit_counts.get("reply_safe_rewrite", 0) + audit_counts.get("reply_salvaged", 0)
    fan_cap_held = max(held_for_review, audit_counts.get("fan_cap_held", 0))

    hard_job_errs = max(failed_jobs, pipeline_hard_audits)
    total_outbox_errs = outbox_failed + outbox_audit_errs
    errors_24h = tg_poll_failed + st_poll_failed + flush_tick_errs + total_outbox_errs + hard_job_errs + brain_fallback

    msgs_24h = fan_msgs + ai_msgs + human_msgs
    tg_poll_stale = bool(tg_meta.get("pollSeconds")) and (tg_poll_age_s is None or tg_poll_age_s > 900)
    st_poll_stale = bool(st_meta.get("pollSeconds")) and (st_poll_age_s is None or st_poll_age_s > 900)

    degraded_reasons: list[str] = []
    if not service_active:
        degraded_reasons.append("holeai.service inactive")
    if tg_poll_stale:
        degraded_reasons.append(f"telegram poll stale ({tg_poll_age_s}s)")
    if st_poll_stale:
        degraded_reasons.append(f"stacked poll stale ({st_poll_age_s}s)")
    if tg_last_error:
        degraded_reasons.append("telegram lastError active")
    if st_last_error:
        degraded_reasons.append("stacked lastError active")
    if hard_job_errs > 0:
        degraded_reasons.append(f"{hard_job_errs} failed jobs")
    if total_outbox_errs > 0:
        degraded_reasons.append(f"{total_outbox_errs} outbox errors")
    if flush_tick_errs > 0:
        degraded_reasons.append(f"{flush_tick_errs} flush/tick errors")
    if (tg_poll_failed + st_poll_failed) >= 20:
        degraded_reasons.append(f"{tg_poll_failed + st_poll_failed} poll failures")
    if brain_fallback >= 3:
        degraded_reasons.append(f"{brain_fallback} brain fallbacks")

    if degraded_reasons:
        status = "DEGRADED"
    elif fan_msgs == 0:
        status = "QUIET"
    else:
        status = "HEALTHY"

    plat_str = ", ".join(f"{k}:{v}" for k, v in msg_platforms.most_common()) or "none"
    summary_parts = [
        f"{fan_msgs} fan / {ai_msgs} AI msgs ({len(active_msg_convs)} active convs [{plat_str}], {outbox_sent}/{outbox_sent + outbox_failed} outbox sent, {offers_sent} paid offers, {len(paying_buyers)} sales)",
    ]
    if degraded_reasons:
        summary_parts.append("degraded: " + "; ".join(degraded_reasons))
    summary_parts.append(
        f"ops: {tg_poll_failed} tg_poll_fail, {hard_job_errs} job_fail ({max(cancelled_replier, pipeline_cancel_audits)} double-text cancels), {brain_fallback} brain_fallback, {fan_cap_held} fan_cap_held; guardrails: {draft_rejected} draft_rej, {grounding_missed} grounding_miss, {rewrite_or_salvage} rewrite/salvage"
    )

    return {
        "window_hours": hours,
        "generated_at_utc": _iso_utc(now_ms),
        "overnight_sales_usd": overnight_sales_usd,
        "paying_buyers": paying_buyers,
        "chat_health": {
            "status": status,
            "msgs_24h": msgs_24h,
            "errors_24h": errors_24h,
            "summary": " | ".join(summary_parts),
            "breakdown": {
                "fan_msgs_24h": fan_msgs,
                "ai_msgs_24h": ai_msgs,
                "human_msgs_24h": human_msgs,
                "active_convs_24h": len(active_msg_convs),
                "outbox_sent_24h": outbox_sent,
                "outbox_failed_24h": total_outbox_errs,
                "offers_sent_24h": offers_sent,
                "failed_jobs_24h": hard_job_errs,
                "timeout_jobs_24h": timeout_jobs,
                "cancelled_replier_24h": max(cancelled_replier, pipeline_cancel_audits),
                "telegram_poll_failed_24h": tg_poll_failed,
                "stacked_poll_failed_24h": st_poll_failed,
                "flush_tick_errors_24h": flush_tick_errs,
                "brain_fallback_24h": brain_fallback,
                "held_for_review_24h": fan_cap_held,
                "draft_rejected_24h": draft_rejected,
                "grounding_missed_24h": grounding_missed,
                "rewrite_or_salvage_24h": rewrite_or_salvage,
                "service_active": service_active,
                "telegram_poll_age_s": tg_poll_age_s,
                "stacked_poll_age_s": st_poll_age_s,
                "sale_feed_ok": sf_ok,
                "sale_feed_age_s": sf_age_s,
            },
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Read-only overnight sales & HoleAI chat health audit.")
    ap.add_argument("--hours", type=float, default=24.0, help="Lookback window in hours (default: 24)")
    ap.add_argument("--pretty", action="store_true", help="Pretty-print JSON output")
    args = ap.parse_args()

    result = run_audit(hours=args.hours)
    if args.pretty:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(json.dumps(result, separators=(",", ":"), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
