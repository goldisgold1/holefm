from __future__ import annotations

import json
import os
import re
import statistics
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "ab-campaigns.v1"

ROOT = Path(__file__).resolve().parent.parent
STATE_DIR = ROOT / "state"
DEFAULT_STORE_PATH = STATE_DIR / "ab_campaigns.json"
DEFAULT_ZRR_PATH = STATE_DIR / "zernio_reel_reads.json"
DEFAULT_PM_PATH = STATE_DIR / "phone_metrics.json"

_LOCK = threading.RLock()

_IG_URL_RE = re.compile(
    r"(?:https?://)?(?:www\.)?instagram\.com/(?:[^/]+/)?(?:reel|reels|p)/([A-Za-z0-9_-]{5,30})",
    re.IGNORECASE,
)
_SHORTCODE_RE = re.compile(r"^[A-Za-z0-9_-]{5,30}$")

SEED_ARM_A_SHORTCODES = [
    "DgkgpDBBF9L",
    "DgkjC1SQKlJ",
    "DgkZb7lp2dt",
    "DgkXB1yO-uQ",
    "DgkeWSMzwW0",
    "Dgkb1oYA6TJ",
]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _parse_iso(ts: Any) -> datetime | None:
    if not ts or not isinstance(ts, str):
        return None
    s = ts.strip()
    if not s:
        return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def extract_shortcode(url_or_sc: str) -> str | None:
    raw = str(url_or_sc or "").strip()
    if not raw:
        return None
    m = _IG_URL_RE.search(raw)
    if m:
        return m.group(1)
    if _SHORTCODE_RE.match(raw):
        return raw
    return None


def canonical_reel_url(url_or_sc: str) -> tuple[str, str]:
    sc = extract_shortcode(url_or_sc)
    if not sc:
        raise ValueError(f"invalid Instagram reel URL or shortcode: {url_or_sc!r}")
    return f"https://www.instagram.com/reel/{sc}/", sc


def _load_json_safe(path: Path) -> Any:
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.tmp.{os.getpid()}.{threading.get_ident()}"
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(payload)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _build_seed_campaign() -> dict[str, Any]:
    now = _utc_now_iso()
    arm_a_reels = [
        {
            "url": f"https://www.instagram.com/reel/{sc}/",
            "shortcode": sc,
            "label": f"Dec 5 #{idx + 1}",
            "added_at": now,
        }
        for idx, sc in enumerate(SEED_ARM_A_SHORTCODES)
    ]
    return {
        "id": "ab_seed_src_vs_nonsrc_1080p",
        "title": "Source-Video Copy vs Non-Source Prompt-Only (1080p)",
        "hypothesis": (
            "Do non-source prompt_only God Reels Maker skits beat source-video copies "
            "on views, skip %, US %, and PVR without triggering AI-profile labels?"
        ),
        "account_id": "ig_zernio_6ac074bc5e8dfee7dca46e28",
        "handle": "scarlett.isz.rose",
        "read_hours": [48, 72],
        "status": "active",
        "winner": None,
        "created_at": now,
        "updated_at": now,
        "arms": [
            {
                "key": "A",
                "label": "Source-Video Copy (Dec 5 Batch)",
                "notes": "Baseline 6 Reels posted Dec 5 on @scarlett.isz.rose",
                "reels": arm_a_reels,
            },
            {
                "key": "B",
                "label": "Non-Source Prompt-Only (God Reels Maker 1080p)",
                "notes": "Add 1080p prompt-only uploads here to compare head-to-head",
                "reels": [],
            },
        ],
    }


def load_store(store_path: Path | None = None, *, seed_if_empty: bool = True) -> dict[str, Any]:
    path = Path(store_path) if store_path else DEFAULT_STORE_PATH
    with _LOCK:
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    data = {}
            except Exception:
                data = {}
        else:
            data = {}

        campaigns = data.get("campaigns")
        if not isinstance(campaigns, list):
            campaigns = []

        seeded = bool(data.get("seeded"))
        dirty = False
        if seed_if_empty and not campaigns and not seeded:
            campaigns = [_build_seed_campaign()]
            seeded = True
            dirty = True

        out = {
            "schema": SCHEMA_VERSION,
            "seeded": seeded,
            "campaigns": campaigns,
        }
        if dirty or not path.exists():
            _atomic_write_json(path, out)
        return out


def save_store(data: dict[str, Any], store_path: Path | None = None) -> dict[str, Any]:
    path = Path(store_path) if store_path else DEFAULT_STORE_PATH
    with _LOCK:
        out = {
            "schema": SCHEMA_VERSION,
            "seeded": bool(data.get("seeded", True)),
            "campaigns": list(data.get("campaigns") or []),
        }
        _atomic_write_json(path, out)
        return out


def _index_zrr(zrr: Any, preferred_account_id: str | None = None) -> dict[str, dict[str, Any]]:
    """Index zernio_reel_reads.json entries by Instagram shortcode."""
    index: dict[str, dict[str, Any]] = {}
    if not isinstance(zrr, dict):
        return index

    ordered_accounts: list[tuple[str, Any]] = []
    for k, v in zrr.items():
        if k == preferred_account_id:
            continue
        ordered_accounts.append((k, v))
    if preferred_account_id and preferred_account_id in zrr:
        ordered_accounts.append((preferred_account_id, zrr[preferred_account_id]))

    for acct_key, acct_val in ordered_accounts:
        if not isinstance(acct_val, dict):
            continue
        if "url" in acct_val or "reads" in acct_val or "latest" in acct_val:
            sc = extract_shortcode(str(acct_val.get("url") or acct_key))
            if sc:
                index[sc] = acct_val
            continue
        for post_key, entry in acct_val.items():
            if not isinstance(entry, dict):
                continue
            sc = extract_shortcode(str(entry.get("url") or post_key))
            if sc:
                index[sc] = entry
    return index


def _index_pm(pm: Any, preferred_account_id: str | None = None) -> dict[str, dict[str, Any]]:
    """Index phone_metrics.json reel entries by shortcode (latest day wins)."""
    index: dict[str, dict[str, Any]] = {}
    if not isinstance(pm, dict):
        return index

    days = pm.get("days")
    if isinstance(days, dict):
        for day_key in sorted(days.keys()):
            day_obj = days.get(day_key)
            if not isinstance(day_obj, dict):
                continue
            acct_keys = [k for k in day_obj.keys() if k != preferred_account_id]
            if preferred_account_id and preferred_account_id in day_obj:
                acct_keys.append(preferred_account_id)
            for ak in acct_keys:
                acct_obj = day_obj.get(ak)
                if not isinstance(acct_obj, dict):
                    continue
                reels = acct_obj.get("reels")
                if not isinstance(reels, dict):
                    continue
                for sc_raw, rdata in reels.items():
                    if not isinstance(rdata, dict):
                        continue
                    sc = extract_shortcode(sc_raw) or sc_raw
                    index[sc] = rdata
        return index

    for k, v in pm.items():
        if isinstance(v, dict) and any(
            fld in v for fld in ("us_pct", "profile_visits", "profile_visits_total", "link_clicks", "link_taps")
        ):
            sc = extract_shortcode(k) or k
            index[sc] = v
    return index


def _to_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _to_int(val: Any) -> int | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        return int(round(float(val)))
    except (TypeError, ValueError):
        return None


def _pick_zrr_snapshot(entry: dict[str, Any]) -> dict[str, Any]:
    latest = entry.get("latest")
    if isinstance(latest, dict) and latest:
        return latest
    reads = entry.get("reads")
    if isinstance(reads, dict) and reads:
        def _sort_k(k: str) -> tuple[int, str]:
            try:
                return (int(k), k)
            except ValueError:
                return (-1, k)
        best_k = sorted(reads.keys(), key=_sort_k)[-1]
        snap = reads.get(best_k)
        if isinstance(snap, dict):
            return snap
    return entry


def _watch_seconds(snap: dict[str, Any]) -> float | None:
    if snap.get("watch_s") is not None:
        w = _to_float(snap.get("watch_s"))
        return round(w, 2) if w is not None else None
    raw_ms = _to_float(snap.get("igReelsAvgWatchTime"))
    if raw_ms is None:
        return None
    secs = raw_ms / 1000.0 if raw_ms > 200.0 else raw_ms
    return round(secs, 2)


def _score_reel(
    reel: dict[str, Any],
    zrr_idx: dict[str, dict[str, Any]],
    pm_idx: dict[str, dict[str, Any]],
    now_utc: datetime,
) -> dict[str, Any]:
    sc = str(reel.get("shortcode") or extract_shortcode(str(reel.get("url") or "")) or "")
    url = str(reel.get("url") or (f"https://www.instagram.com/reel/{sc}/" if sc else ""))

    z_entry = zrr_idx.get(sc)
    p_entry = pm_idx.get(sc)

    views = reach = likes = shares = saves = None
    skip_pct = watch_s = age_hours = None
    published_at = None
    mature_48h = False
    mature_72h = False

    if isinstance(z_entry, dict):
        snap = _pick_zrr_snapshot(z_entry)
        views = _to_int(snap.get("views"))
        reach = _to_int(snap.get("reach"))
        likes = _to_int(snap.get("likes"))
        shares = _to_int(snap.get("shares"))
        saves = _to_int(snap.get("saves"))
        skip_raw = snap.get("reelsSkipRate") if snap.get("reelsSkipRate") is not None else snap.get("skip_pct")
        skip_f = _to_float(skip_raw)
        skip_pct = round(skip_f, 2) if skip_f is not None else None
        watch_s = _watch_seconds(snap)
        published_at = z_entry.get("published_at")
        age_f = _to_float(z_entry.get("age_hours"))
        if age_f is None and published_at:
            pub_dt = _parse_iso(published_at)
            if pub_dt is not None:
                age_f = max(0.0, (now_utc - pub_dt).total_seconds() / 3600.0)
        age_hours = round(age_f, 1) if age_f is not None else None
        reads_map = z_entry.get("reads") if isinstance(z_entry.get("reads"), dict) else {}
        mature_48h = bool((age_hours is not None and age_hours >= 48.0) or ("48" in reads_map))
        mature_72h = bool((age_hours is not None and age_hours >= 72.0) or ("72" in reads_map))

    us_pct = None
    profile_visits = None
    link_clicks = None
    pm_views = None

    if isinstance(p_entry, dict):
        us_f = _to_float(p_entry.get("us_pct"))
        us_pct = round(us_f, 2) if us_f is not None else None
        pv_raw = p_entry.get("profile_visits_total")
        if pv_raw is None:
            pv_raw = p_entry.get("profile_visits")
        profile_visits = _to_int(pv_raw)
        lc_raw = p_entry.get("link_clicks_total")
        if lc_raw is None:
            lc_raw = p_entry.get("link_clicks")
        if lc_raw is None:
            lc_raw = p_entry.get("link_taps")
        link_clicks = _to_int(lc_raw)
        pm_views = _to_int(p_entry.get("views"))

    if views is None and pm_views is not None:
        views = pm_views

    pvr_pct = None
    denom_views = views if (views is not None and views > 0) else (pm_views if (pm_views is not None and pm_views > 0) else None)
    if profile_visits is not None and denom_views:
        pvr_pct = round((profile_visits / denom_views) * 100.0, 2)

    return {
        "url": url,
        "shortcode": sc,
        "label": str(reel.get("label") or ""),
        "added_at": str(reel.get("added_at") or ""),
        "metrics": {
            "views": views,
            "reach": reach,
            "likes": likes,
            "shares": shares,
            "saves": saves,
            "skip_pct": skip_pct,
            "watch_s": watch_s,
            "published_at": published_at,
            "age_hours": age_hours,
            "mature_48h": mature_48h,
            "mature_72h": mature_72h,
            "us_pct": us_pct,
            "profile_visits": profile_visits,
            "link_clicks": link_clicks,
            "pvr_pct": pvr_pct,
            "has_zernio": z_entry is not None,
            "has_phone": p_entry is not None,
        },
    }


def _avg(vals: list[float], digits: int = 2) -> float | None:
    if not vals:
        return None
    return round(sum(vals) / len(vals), digits)


def score_campaign(
    camp: dict[str, Any],
    zrr: Any,
    pm: Any,
    *,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    now = now_utc or datetime.now(timezone.utc)
    acct_id = str(camp.get("account_id") or "")
    zrr_idx = _index_zrr(zrr, preferred_account_id=acct_id or None)
    pm_idx = _index_pm(pm, preferred_account_id=acct_id or None)

    scored_arms: list[dict[str, Any]] = []
    arm_by_key: dict[str, dict[str, Any]] = {}

    for arm in camp.get("arms") or []:
        key = str(arm.get("key") or "").upper()
        reels_in = arm.get("reels") or []
        scored_reels = [_score_reel(r, zrr_idx, pm_idx, now) for r in reels_in]

        views_vals = [r["metrics"]["views"] for r in scored_reels if r["metrics"]["views"] is not None]
        skip_vals = [r["metrics"]["skip_pct"] for r in scored_reels if r["metrics"]["skip_pct"] is not None]
        watch_vals = [r["metrics"]["watch_s"] for r in scored_reels if r["metrics"]["watch_s"] is not None]
        us_vals = [r["metrics"]["us_pct"] for r in scored_reels if r["metrics"]["us_pct"] is not None]
        pvr_vals = [r["metrics"]["pvr_pct"] for r in scored_reels if r["metrics"]["pvr_pct"] is not None]

        summary = {
            "reel_count": len(scored_reels),
            "scored_count": len(views_vals),
            "mature_48h": sum(1 for r in scored_reels if r["metrics"]["mature_48h"]),
            "mature_72h": sum(1 for r in scored_reels if r["metrics"]["mature_72h"]),
            "total_views": int(sum(views_vals)) if views_vals else 0,
            "median_views": round(float(statistics.median(views_vals)), 1) if views_vals else None,
            "avg_views": _avg([float(v) for v in views_vals], 1),
            "avg_skip_pct": _avg(skip_vals, 2),
            "avg_watch_s": _avg(watch_vals, 2),
            "avg_us_pct": _avg(us_vals, 2),
            "avg_pvr_pct": _avg(pvr_vals, 2),
        }

        arm_out = {
            "key": key,
            "label": str(arm.get("label") or f"Arm {key}"),
            "notes": str(arm.get("notes") or ""),
            "reels": scored_reels,
            "summary": summary,
        }
        scored_arms.append(arm_out)
        arm_by_key[key] = arm_out

    arm_a = arm_by_key.get("A")
    arm_b = arm_by_key.get("B")
    leading_arm: str | None = None
    if arm_a and arm_b:
        med_a = arm_a["summary"]["median_views"]
        med_b = arm_b["summary"]["median_views"]
        if med_a is not None and med_b is not None:
            if med_a > med_b:
                leading_arm = "A"
            elif med_b > med_a:
                leading_arm = "B"
            else:
                leading_arm = "tie"

    status = str(camp.get("status") or "active")
    winner = camp.get("winner")
    if status == "completed" or winner in ("A", "B", "tie"):
        verdict_state = "completed"
    elif not arm_a or not arm_b or arm_a["summary"]["reel_count"] == 0 or arm_b["summary"]["reel_count"] == 0:
        verdict_state = "waiting_reels"
    elif arm_a["summary"]["mature_48h"] == 0 or arm_b["summary"]["mature_48h"] == 0:
        verdict_state = "waiting_48h"
    else:
        verdict_state = "ready_for_call"

    return {
        "id": str(camp.get("id") or ""),
        "title": str(camp.get("title") or ""),
        "hypothesis": str(camp.get("hypothesis") or ""),
        "account_id": acct_id,
        "handle": str(camp.get("handle") or ""),
        "read_hours": list(camp.get("read_hours") or [48, 72]),
        "status": status,
        "winner": winner,
        "created_at": str(camp.get("created_at") or ""),
        "updated_at": str(camp.get("updated_at") or ""),
        "arms": scored_arms,
        "leading_arm": leading_arm,
        "verdict_state": verdict_state,
    }


def list_campaigns(
    *,
    store_path: Path | None = None,
    zrr_path: Path | None = None,
    pm_path: Path | None = None,
    include_archived: bool = True,
) -> dict[str, Any]:
    store = load_store(store_path=store_path)
    zrr = _load_json_safe(Path(zrr_path) if zrr_path else DEFAULT_ZRR_PATH)
    pm = _load_json_safe(Path(pm_path) if pm_path else DEFAULT_PM_PATH)

    scored = []
    for camp in store.get("campaigns") or []:
        if not include_archived and camp.get("status") == "archived":
            continue
        scored.append(score_campaign(camp, zrr, pm))

    return {
        "ok": True,
        "schema": SCHEMA_VERSION,
        "campaigns": scored,
    }


def _find_campaign(campaigns: list[dict[str, Any]], cid: str) -> dict[str, Any]:
    for c in campaigns:
        if c.get("id") == cid:
            return c
    raise ValueError(f"campaign not found: {cid}")


def _find_arm(camp: dict[str, Any], arm_key: str) -> dict[str, Any]:
    key = str(arm_key or "").strip().upper()
    if key not in ("A", "B"):
        raise ValueError(f"arm must be 'A' or 'B', got {arm_key!r}")
    for arm in camp.get("arms") or []:
        if str(arm.get("key") or "").upper() == key:
            return arm
    raise ValueError(f"arm {key!r} not found in campaign {camp.get('id')}")


def mutate_campaign(
    payload: dict[str, Any],
    *,
    store_path: Path | None = None,
    zrr_path: Path | None = None,
    pm_path: Path | None = None,
) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("request body must be a JSON object")

    action = str(payload.get("action") or "").strip().lower()
    if action not in ("create", "add_reel", "remove_reel", "set_winner", "archive", "delete"):
        raise ValueError(f"unsupported action: {action!r}")

    zrr = _load_json_safe(Path(zrr_path) if zrr_path else DEFAULT_ZRR_PATH)
    pm = _load_json_safe(Path(pm_path) if pm_path else DEFAULT_PM_PATH)

    with _LOCK:
        store = load_store(store_path=store_path)
        campaigns: list[dict[str, Any]] = store.get("campaigns") or []
        now = _utc_now_iso()
        target_camp: dict[str, Any] | None = None

        if action == "create":
            title = str(payload.get("title") or "").strip()
            if not title:
                raise ValueError("title is required")
            hypothesis = str(payload.get("hypothesis") or "").strip()
            account_id = str(payload.get("account_id") or "").strip()
            handle = str(payload.get("handle") or "").strip().lstrip("@")
            read_hours_raw = payload.get("read_hours")
            if isinstance(read_hours_raw, list) and read_hours_raw:
                read_hours = [int(x) for x in read_hours_raw]
            else:
                read_hours = [48, 72]

            arm_a_label = str(payload.get("arm_a_label") or "Arm A").strip() or "Arm A"
            arm_b_label = str(payload.get("arm_b_label") or "Arm B").strip() or "Arm B"
            arm_a_notes = str(payload.get("arm_a_notes") or "").strip()
            arm_b_notes = str(payload.get("arm_b_notes") or "").strip()

            def _parse_init_reels(raw_list: Any) -> list[dict[str, Any]]:
                out: list[dict[str, Any]] = []
                seen: set[str] = set()
                if not isinstance(raw_list, list):
                    return out
                for item in raw_list:
                    if isinstance(item, dict):
                        u_in = item.get("url") or item.get("shortcode") or ""
                        lbl = str(item.get("label") or "").strip()
                    else:
                        u_in = str(item or "")
                        lbl = ""
                    if not str(u_in).strip():
                        continue
                    url, sc = canonical_reel_url(str(u_in))
                    if sc in seen:
                        continue
                    seen.add(sc)
                    out.append({"url": url, "shortcode": sc, "label": lbl, "added_at": now})
                return out

            new_camp = {
                "id": f"ab_{uuid.uuid4().hex[:12]}",
                "title": title,
                "hypothesis": hypothesis,
                "account_id": account_id,
                "handle": handle,
                "read_hours": read_hours,
                "status": "active",
                "winner": None,
                "created_at": now,
                "updated_at": now,
                "arms": [
                    {
                        "key": "A",
                        "label": arm_a_label,
                        "notes": arm_a_notes,
                        "reels": _parse_init_reels(payload.get("arm_a_reels")),
                    },
                    {
                        "key": "B",
                        "label": arm_b_label,
                        "notes": arm_b_notes,
                        "reels": _parse_init_reels(payload.get("arm_b_reels")),
                    },
                ],
            }
            campaigns.insert(0, new_camp)
            target_camp = new_camp

        elif action == "add_reel":
            cid = str(payload.get("campaign_id") or payload.get("id") or "").strip()
            camp = _find_campaign(campaigns, cid)
            arm = _find_arm(camp, str(payload.get("arm") or ""))
            url_in = str(payload.get("url") or payload.get("shortcode") or "").strip()
            url, sc = canonical_reel_url(url_in)
            label = str(payload.get("label") or "").strip()
            reels = arm.setdefault("reels", [])
            if any(r.get("shortcode") == sc for r in reels):
                raise ValueError(f"reel {sc} is already in Arm {arm['key']}")
            reels.append({"url": url, "shortcode": sc, "label": label, "added_at": now})
            camp["updated_at"] = now
            target_camp = camp

        elif action == "remove_reel":
            cid = str(payload.get("campaign_id") or payload.get("id") or "").strip()
            camp = _find_campaign(campaigns, cid)
            arm = _find_arm(camp, str(payload.get("arm") or ""))
            sc_in = str(payload.get("shortcode") or payload.get("url") or "").strip()
            sc = extract_shortcode(sc_in) or sc_in
            reels = arm.get("reels") or []
            new_reels = [r for r in reels if r.get("shortcode") != sc]
            if len(new_reels) == len(reels):
                raise ValueError(f"reel {sc} not found in Arm {arm['key']}")
            arm["reels"] = new_reels
            camp["updated_at"] = now
            target_camp = camp

        elif action == "set_winner":
            cid = str(payload.get("campaign_id") or payload.get("id") or "").strip()
            camp = _find_campaign(campaigns, cid)
            w_raw = payload.get("winner")
            if w_raw is None or str(w_raw).strip() == "":
                camp["winner"] = None
                if camp.get("status") == "completed":
                    camp["status"] = "active"
            else:
                w = str(w_raw).strip()
                w_norm = w.upper() if w.lower() in ("a", "b") else w.lower()
                if w_norm not in ("A", "B", "tie"):
                    raise ValueError(f"winner must be 'A', 'B', 'tie', or null; got {w_raw!r}")
                camp["winner"] = w_norm
                camp["status"] = "completed"
            camp["updated_at"] = now
            target_camp = camp

        elif action == "archive":
            cid = str(payload.get("campaign_id") or payload.get("id") or "").strip()
            camp = _find_campaign(campaigns, cid)
            archived = payload.get("archived", True)
            if archived:
                camp["status"] = "archived"
            else:
                camp["status"] = "completed" if camp.get("winner") in ("A", "B", "tie") else "active"
            camp["updated_at"] = now
            target_camp = camp

        elif action == "delete":
            cid = str(payload.get("campaign_id") or payload.get("id") or "").strip()
            before = len(campaigns)
            campaigns = [c for c in campaigns if c.get("id") != cid]
            if len(campaigns) == before:
                raise ValueError(f"campaign not found: {cid}")
            store["campaigns"] = campaigns

        store["campaigns"] = campaigns
        save_store(store, store_path=store_path)

    scored_all = [score_campaign(c, zrr, pm) for c in store["campaigns"]]
    scored_target = score_campaign(target_camp, zrr, pm) if target_camp is not None else None
    return {
        "ok": True,
        "schema": SCHEMA_VERSION,
        "action": action,
        "campaign": scored_target,
        "campaigns": scored_all,
    }