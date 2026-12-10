"""desire_money (Imperium Upgrade 1207 — Component 5, CEO-only).

Links Stacked NET revenue to Desires, Verticals, and Accounts/Channels using the
Antifragile Step 4.1 input-cohort date (join_ts = joined or first_tx) and a 72-hour
view-weighted attribution window across BOTH active Tests AND all Reels posted on
the resolved account in (join_ts - 72h .. join_ts].

STRICT SECURITY:
  - CEO-only: api_get(person) returns ({"ok": False, "error": "CEO only"}, 403)
    for anyone except exact "Vincent".
  - Output file state/desire_money.json is ALWAYS chmod 0600.
  - ZERO writes to /opt/holeai.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = Path(os.environ.get("MARKET_SPACE_STATE_DIR") or ROOT / "state")

WINDOW_SECONDS = 72 * 3600
WHALE_THRESHOLD_USD = 200.0

_LEGACY_CLUSTER_DESIRE = {
    "C1": "chosen_by_a_woman_who_makes_the_first_move",
    "C2": "chosen_by_a_woman_who_makes_the_first_move",
    "C3": "uninhibited_sexual_candour",
    "C5": "singled_out_a_personal_invitation_to_him",
}


def _desire_map_mod():
    import sys
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import desire_map as DM
    return DM

_GUESS_BASES = frozenset({
    "signup_guess",
    "visitor_estimate",
    "guess",
    "estimate",
    "low_guess",
})


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json_0600(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".dmoney-", dir=str(path.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    os.chmod(path, 0o600)


def _parse_ts(val: Any) -> float | None:
    if val is None or val == "":
        return None
    if isinstance(val, (int, float)):
        return float(val)
    try:
        s = str(val).strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        return datetime.fromisoformat(s).timestamp()
    except (TypeError, ValueError):
        return None


def _is_traced_basis(fan: dict[str, Any]) -> bool:
    basis = str(fan.get("basis") or "").strip().lower()
    if basis in ("traced", "exact", "confirmed", "direct", "click_traced", "signup_traced"):
        return True
    if basis in _GUESS_BASES or basis == "not_traced":
        return False
    conf = str(fan.get("confidence") or "").strip().lower()
    if conf == "high":
        return True
    return False


def _extract_shortcode(url: str) -> str:
    m = re.search(r"/(?:reel|p)/([A-Za-z0-9_-]+)", str(url or ""))
    return m.group(1) if m else ""


def _latest_read(reads_dict: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(reads_dict, dict) or not reads_dict:
        return {}
    best_k = None
    best_num = -1
    for k in reads_dict:
        try:
            n = int(str(k))
        except ValueError:
            n = 0
        if n >= best_num:
            best_num = n
            best_k = k
    return reads_dict.get(best_k) if best_k is not None and isinstance(reads_dict.get(best_k), dict) else {}


def _verdict(posts: int, reach: int, views: int, total_net: float, whales: float) -> str:
    if whales >= 1.0 and total_net >= WHALE_THRESHOLD_USD:
        return "whale_driver"
    if total_net > 0.0:
        return "buyer_driver"
    if views >= 50000 or reach >= 30000 or (posts >= 10 and views >= 10000):
        return "empty_gooner_reach"
    return "collecting_sample"


def _finalize_bucket(key: str, b: dict[str, Any], extra: dict[str, Any] | None = None) -> dict[str, Any]:
    posts = int(b["posts"])
    reach = int(b["reach"])
    views = int(b["views"])
    pvisits = int(b["profile_visits"])
    pvr_pct = round((pvisits / reach) * 100.0, 2) if reach > 0 else 0.0
    traced = round(float(b["traced_net_usd"]), 2)
    guess = round(float(b["guess_net_usd"]), 2)
    total = round(traced + guess, 2)
    fans_credited = round(float(b["fans_credited"]), 3)
    whales = round(float(b["whales_200_plus"]), 3)
    net_per_1m = round((total / views) * 1_000_000.0, 2) if views > 0 else 0.0
    row = {
        "key": key,
        "posts": posts,
        "reach": reach,
        "views": views,
        "profile_visits": pvisits,
        "pvr_pct": pvr_pct,
        "fans_credited": fans_credited,
        "whales_200_plus": whales,
        "traced_net_usd": traced,
        "guess_net_usd": guess,
        "total_credited_net_usd": total,
        "net_per_1m_views": net_per_1m,
        "verdict": _verdict(posts, reach, views, total, whales),
    }
    if extra:
        row.update(extra)
    return row


def _empty_bucket() -> dict[str, Any]:
    return {
        "posts": 0,
        "reach": 0,
        "views": 0,
        "profile_visits": 0,
        "fans_credited": 0.0,
        "whales_200_plus": 0.0,
        "traced_net_usd": 0.0,
        "guess_net_usd": 0.0,
    }


def build(
    state_dir: Path | None = None,
    posts_override: list[dict[str, Any]] | None = None,
    stacked_override: dict[str, Any] | None = None,
    write_file: bool = True,
) -> dict[str, Any]:
    """Build CEO-only desire_money attribution report and write state/desire_money.json (0600)."""
    sdir = state_dir or STATE
    now = _now()

    stacked_doc = stacked_override if stacked_override is not None else (_read_json(sdir / "stacked_net.json", {}) or {})
    verticals_doc = _read_json(sdir / "verticals.json", {}) or {}
    labels_doc = (_read_json(sdir / "reel_labels.json", {}) or {}).get("labels") or {}
    accounts_doc = _read_json(sdir / "accounts.json", {}) or {}
    campaigns_doc = _read_json(sdir / "campaigns.json", {}) or {}
    zernio_reads = _read_json(sdir / "zernio_reel_reads.json", {}) or {}
    cluster_bank_doc = _read_json(sdir / "cluster_bank.json", {}) or {}
    market_desire_doc = _read_json(sdir / "market_desire.json", {}) or {}
    reel_prod_doc = _read_json(sdir / "reel_production.json", {}) or {}
    worker_prompts_doc = _read_json(sdir / "worker_prompts.json", {}) or {}
    DM = _desire_map_mod()
    merges = DM.load_merges(sdir)
    desire_names = _read_json(sdir / "desire_names.json", {}) or {}
    desire_map_doc = _read_json(sdir / "desire_map.json", {}) or {}
    proof_doc = _read_json(sdir / "our_proof.json", {}) or {}

    if posts_override is not None:
        raw_posts = list(posts_override)
    else:
        rp = _read_json(sdir / "reel_posts.json", {}) or {}
        raw_posts = rp.get("posts") if isinstance(rp, dict) else (rp if isinstance(rp, list) else [])

    def _extract_desire_val(val: Any) -> str:
        if isinstance(val, dict):
            raw = val.get("confirmed") or val.get("key") or val.get("proposed") or ""
        else:
            raw = val or ""
        s = str(raw).strip()
        return "" if s.lower() == "unmapped" else s

    def _norm_desire(raw_key: Any) -> str:
        s = _extract_desire_val(raw_key)
        if not s:
            return ""
        return DM.resolve_desire_key(s, merges)

    # Build lookup maps: verticals, cluster_bank aliases/merges, market_desire cluster_tags
    approved_verts = verticals_doc.get("approved") or {}
    vert_to_desire: dict[str, str] = {
        k: DM.resolve_desire_key(v, merges) for k, v in _LEGACY_CLUSTER_DESIRE.items()
    }
    for vid, vdata in approved_verts.items():
        if isinstance(vdata, dict) and vdata.get("desire"):
            dk = _norm_desire(vdata["desire"])
            if dk:
                vert_to_desire[str(vid).strip().upper()] = dk

    cluster_aliases: dict[str, str] = {}
    if isinstance(cluster_bank_doc, dict):
        for map_key in ("merges", "aliases", "redirects"):
            m = cluster_bank_doc.get(map_key)
            if isinstance(m, dict):
                for src_c, dst_c in m.items():
                    if src_c and dst_c:
                        cluster_aliases[str(src_c).strip().upper()] = str(dst_c).strip().upper()
        c_entries = cluster_bank_doc.get("clusters")
        c_iter = (
            list(c_entries.values()) if isinstance(c_entries, dict)
            else (c_entries if isinstance(c_entries, list) else [])
        )
        for cdata in c_iter:
            if not isinstance(cdata, dict):
                continue
            cid = str(cdata.get("id") or cdata.get("cluster_id") or "").strip().upper()
            if not cid:
                continue
            merged_into = str(cdata.get("merged_into") or cdata.get("alias_of") or "").strip().upper()
            if merged_into and merged_into != cid:
                cluster_aliases[cid] = merged_into
            for al in (cdata.get("aliases") or []):
                if al:
                    cluster_aliases[str(al).strip().upper()] = cid
            if cdata.get("desire") and cid not in vert_to_desire:
                dk = _norm_desire(cdata["desire"])
                if dk:
                    vert_to_desire[cid] = dk

    cluster_tag_to_desire: dict[str, str] = {}
    if isinstance(market_desire_doc, dict):
        ctags = market_desire_doc.get("cluster_tags") or {}
        if isinstance(ctags, dict):
            for cid, tag in ctags.items():
                if not isinstance(tag, dict):
                    continue
                dk = _norm_desire(tag.get("key") or tag.get("desire"))
                if dk:
                    c_up = str(cid).strip().upper()
                    cluster_tag_to_desire[c_up] = dk
                    vert_to_desire.setdefault(c_up, dk)

    def _resolve_cluster_alias(cid: str) -> str:
        cur = str(cid or "").strip().upper()
        seen: set[str] = set()
        while cur and cur in cluster_aliases and cur not in seen:
            seen.add(cur)
            cur = cluster_aliases[cur]
        return cur

    def _cluster_to_desire(cid: str) -> str:
        c_up = str(cid or "").strip().upper()
        if not c_up or c_up == "UNMAPPED":
            return ""
        c_canon = _resolve_cluster_alias(c_up)
        for cand in (c_up, c_canon):
            if cand in vert_to_desire:
                return vert_to_desire[cand]
            if cand in cluster_tag_to_desire:
                return cluster_tag_to_desire[cand]
        return ""

    # Source shortcode lookup from state/reel_production.json and state/worker_prompts.json
    ec_to_source_code: dict[str, str] = {}
    job_to_source_code: dict[str, str] = {}

    def _index_source_record(rec_obj: Any, fallback_ec: str = "", fallback_job: str = "") -> None:
        if not isinstance(rec_obj, dict):
            return
        sc = (
            str(rec_obj.get("source_code") or rec_obj.get("source_shortcode") or "").strip()
            or _extract_shortcode(str(rec_obj.get("source_url") or rec_obj.get("source_reel") or ""))
        )
        if not sc:
            return
        ec = str(rec_obj.get("ec_id") or fallback_ec or "").strip()
        jid = str(rec_obj.get("job_id") or fallback_job or "").strip()
        if ec and ec not in ec_to_source_code:
            ec_to_source_code[ec] = sc
        if jid and jid not in job_to_source_code:
            job_to_source_code[jid] = sc

    if isinstance(reel_prod_doc, dict):
        for container_k in ("jobs", "reels", "items", "records"):
            cont = reel_prod_doc.get(container_k)
            if isinstance(cont, dict):
                for ck, cv in cont.items():
                    _index_source_record(cv, fallback_ec=str(ck), fallback_job=str(ck))
            elif isinstance(cont, list):
                for cv in cont:
                    _index_source_record(cv)

    if isinstance(worker_prompts_doc, dict):
        wp_reels = worker_prompts_doc.get("reels") or {}
        if isinstance(wp_reels, dict):
            for rk, rdata in wp_reels.items():
                if not isinstance(rdata, dict):
                    continue
                parts = str(rk).split("|", 1)
                jid = parts[0] if len(parts) == 2 else ""
                ec = parts[1] if len(parts) == 2 else str(rk)
                for pl in reversed(rdata.get("plans") or []):
                    if isinstance(pl, dict) and isinstance(pl.get("data"), dict):
                        _index_source_record(pl["data"], fallback_ec=ec, fallback_job=jid)
                        break

    # Campaigns: test_to_cluster + per-account active campaign windows for Hop 4
    test_to_cluster: dict[str, str] = {}
    acct_campaigns: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in (campaigns_doc.get("campaigns") or []):
        if not isinstance(c, dict) or not c.get("id"):
            continue
        sc = c.get("strategy_cluster") or {}
        cid = str(sc.get("id") or "").strip().upper()
        if cid:
            test_to_cluster[str(c["id"])] = cid
        if c.get("archived") or str(c.get("status") or "").strip().lower() in ("discarded", "cancelled", "retired"):
            continue
        c_desire = _cluster_to_desire(cid) if cid else ""
        if not c_desire:
            continue
        pids: set[str] = set()
        if c.get("profile_id"):
            pids.add(str(c["profile_id"]).strip())
        for pid_item in (c.get("profile_ids") or []):
            if pid_item:
                pids.add(str(pid_item).strip())
        if not pids:
            continue
        raw_start = c.get("start") or c.get("start_date") or c.get("started_at") or c.get("created") or c.get("created_at")
        raw_end = c.get("end") or c.get("end_date") or c.get("closed_at")
        start_ts = _parse_ts(raw_start)
        end_ts = _parse_ts(raw_end)
        if end_ts is not None and isinstance(raw_end, str) and len(raw_end.strip()) == 10:
            end_ts += 86399.0
        stage_s = str(c.get("ofm_stage") or "").strip().lower()
        stage_rank = 0 if stage_s == "production" else (1 if stage_s == "stage_a" else 2)
        dom_s = str(c.get("evidence_domain") or "reel").strip().lower()
        dom_rank = 0 if dom_s == "reel" else 1
        c_entry = {
            "id": str(c["id"]),
            "cluster_id": cid,
            "desire": c_desire,
            "start_ts": start_ts,
            "end_ts": end_ts,
            "sort_key": (stage_rank, dom_rank, start_ts if start_ts is not None else float("inf"), str(c["id"])),
        }
        for pid in pids:
            acct_campaigns[pid].append(c_entry)

    for pid in acct_campaigns:
        acct_campaigns[pid].sort(key=lambda x: x["sort_key"])

    acct_labels: dict[str, str] = {}
    acct_platforms: dict[str, str] = {}
    for prof in (accounts_doc.get("profiles") or []):
        if not isinstance(prof, dict) or not prof.get("id"):
            continue
        pid = str(prof["id"])
        acct_labels[pid] = prof.get("ig_handle") or prof.get("label") or pid
        acct_platforms[pid] = str(prof.get("platform") or "unknown").lower()

    # Index zernio_reel_reads by zernio_post_id and by post_url
    reads_by_zpid: dict[str, dict[str, Any]] = {}
    reads_by_url: dict[str, dict[str, Any]] = {}
    if isinstance(zernio_reads, dict):
        for _acct_id, rmap in zernio_reads.items():
            if not isinstance(rmap, dict):
                continue
            for zpid, rdata in rmap.items():
                if not isinstance(rdata, dict):
                    continue
                latest = _latest_read(rdata.get("reads") or {})
                if latest:
                    reads_by_zpid[str(zpid)] = latest
                    u = str(rdata.get("url") or "").strip()
                    if u:
                        reads_by_url[u] = latest

    # Normalize posts
    norm_posts: list[dict[str, Any]] = []
    posts_by_account: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for p in raw_posts or []:
        if not isinstance(p, dict):
            continue
        status = str(p.get("status") or "published").lower()
        if status in ("cancelled", "failed", "draft", "held"):
            continue
        pub_ts = (
            _parse_ts(p.get("published_at"))
            or _parse_ts(p.get("sent_at"))
            or _parse_ts(p.get("scheduled_for"))
            or _parse_ts(p.get("at"))
        )
        if pub_ts is None:
            continue

        acct_id = str(p.get("profile_id") or p.get("account_id") or "").strip()
        if not acct_id:
            continue

        # Metrics: explicit on post (for overrides/tests) or enriched from zernio_reel_reads
        zread = reads_by_zpid.get(str(p.get("zernio_post_id") or "")) or reads_by_url.get(str(p.get("post_url") or "")) or {}
        views = int(p.get("views") if p.get("views") is not None else (zread.get("views") or 0))
        reach = int(p.get("reach") if p.get("reach") is not None else (zread.get("reach") or 0))
        pvisits = int(
            p.get("profile_visits")
            if p.get("profile_visits") is not None
            else (zread.get("profileViews") or zread.get("profile_visits") or 0)
        )

        # Resolve vertical / cluster ID on post
        ec_id = str(p.get("ec_id") or "").strip()
        job_id = str(p.get("job_id") or "").strip()
        test_id = str(p.get("test_id") or "").strip()
        vertical = str(p.get("vertical") or p.get("cluster_id") or p.get("cluster") or "").strip().upper()
        if not vertical and test_id in test_to_cluster:
            vertical = test_to_cluster[test_id]
        if not vertical and ec_id:
            m = re.match(r"^([A-Za-z]+-?\d+)-", ec_id)
            if m:
                vertical = m.group(1).upper()
        if not vertical:
            vertical = "UNMAPPED"

        # Deterministic 4-hop post -> desire resolution (zero guessing)
        desire = ""
        # Hop 1: Explicit p.get("desire") or (p.get("stimulus_dna") or {}).get("desire")
        dna_obj = p.get("stimulus_dna") if isinstance(p.get("stimulus_dna"), dict) else {}
        desire = _norm_desire(p.get("desire")) or _norm_desire(dna_obj.get("desire"))

        # Hop 2: Vertical / cluster ID -> vert_to_desire + cluster_bank alias/merge + market_desire cluster_tags
        if not desire and vertical != "UNMAPPED":
            desire = _cluster_to_desire(vertical)

        # Hop 3: Source Reel shortcode (or post_url shortcode) -> reel_labels.json labels[code]["desire"]
        if not desire:
            cand_codes = [
                str(p.get("source_code") or "").strip(),
                str(p.get("source_shortcode") or "").strip(),
                _extract_shortcode(str(p.get("source_url") or "")),
                ec_to_source_code.get(ec_id, ""),
                job_to_source_code.get(job_id, ""),
                _extract_shortcode(str(p.get("post_url") or "")),
            ]
            for sc in cand_codes:
                if sc and sc in labels_doc and isinstance(labels_doc[sc], dict):
                    dk = _norm_desire(labels_doc[sc].get("desire"))
                    if dk:
                        desire = dk
                        break

        # Hop 4: Account's active campaign/test running on acct_id covering pub_ts
        if not desire:
            for c_entry in acct_campaigns.get(acct_id, []):
                st_ts = c_entry["start_ts"]
                en_ts = c_entry["end_ts"]
                if (st_ts is None or st_ts <= pub_ts) and (en_ts is None or pub_ts <= en_ts):
                    desire = c_entry["desire"]
                    if vertical == "UNMAPPED" and c_entry["cluster_id"]:
                        vertical = c_entry["cluster_id"]
                    break

        if not desire:
            desire = "unmapped"

        rec = {
            "post_id": str(p.get("rv_id") or p.get("zernio_post_id") or p.get("request_id") or p.get("ec_id") or f"post_{len(norm_posts)}"),
            "account_id": acct_id,
            "test_id": str(p.get("test_id") or ""),
            "published_ts": pub_ts,
            "views": views,
            "reach": reach,
            "profile_visits": pvisits,
            "vertical": vertical,
            "desire": desire,
        }
        norm_posts.append(rec)
        posts_by_account[acct_id].append(rec)

    # Accumulate post exposure stats into by_desire, by_vertical, by_account
    desire_buckets: dict[str, dict[str, Any]] = defaultdict(_empty_bucket)
    vertical_buckets: dict[str, dict[str, Any]] = defaultdict(_empty_bucket)
    account_buckets: dict[str, dict[str, Any]] = defaultdict(_empty_bucket)

    for rec in norm_posts:
        for bmap, key in (
            (desire_buckets, rec["desire"]),
            (vertical_buckets, rec["vertical"]),
            (account_buckets, rec["account_id"]),
        ):
            b = bmap[key]
            b["posts"] += 1
            b["reach"] += rec["reach"]
            b["views"] += rec["views"]
            b["profile_visits"] += rec["profile_visits"]

    # Credit fans inside (join_ts - 72h .. join_ts]
    fans = stacked_doc.get("fans") or []
    channel_unlinked: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"traced_net_usd": 0.0, "guess_net_usd": 0.0, "total_net_usd": 0.0, "fans": 0.0, "reason": ""}
    )
    total_fan_net = 0.0
    credited_net_total = 0.0
    unlinked_net_total = 0.0
    traced_net_total = 0.0
    guess_net_total = 0.0

    for fan in fans:
        if not isinstance(fan, dict):
            continue
        net = float(fan.get("net") or 0.0)
        if net <= 0.0:
            continue
        total_fan_net += net
        is_traced = _is_traced_basis(fan)
        is_whale = net >= WHALE_THRESHOLD_USD
        join_ts = _parse_ts(fan.get("joined")) or _parse_ts(fan.get("first_tx"))

        # Resolve account weights: prefer account_ids, fallback to accounts
        acct_weights = fan.get("account_ids") or {}
        if not acct_weights and isinstance(fan.get("accounts"), dict):
            acct_weights = fan["accounts"]

        if not acct_weights or join_ts is None:
            bucket = channel_unlinked["not_traced_or_no_account"]
            if is_traced:
                bucket["traced_net_usd"] += net
                traced_net_total += net
            else:
                bucket["guess_net_usd"] += net
                guess_net_total += net
            bucket["total_net_usd"] += net
            bucket["fans"] += 1.0
            bucket["reason"] = "no_account_mapping_or_missing_join_ts"
            unlinked_net_total += net
            continue

        for acct_id, raw_share in acct_weights.items():
            share = float(raw_share or 0.0)
            if share <= 0.0:
                continue
            acct_net = net * share
            acct_whale = (1.0 * share) if is_whale else 0.0

            # Always credit account_buckets for the resolved account
            ab = account_buckets[str(acct_id)]
            ab["fans_credited"] += share
            ab["whales_200_plus"] += acct_whale
            if is_traced:
                ab["traced_net_usd"] += acct_net
                traced_net_total += acct_net
            else:
                ab["guess_net_usd"] += acct_net
                guess_net_total += acct_net

            # Find all posts on this account inside (join_ts - 72h .. join_ts]
            window_start = join_ts - WINDOW_SECONDS
            eligible = [
                rec for rec in posts_by_account.get(str(acct_id), [])
                if window_start < rec["published_ts"] <= join_ts
            ]

            if not eligible:
                # Transparently report non-IG/FB/Telegram or out-of-window unlinked net
                ch_key = str(acct_id)
                ub = channel_unlinked[ch_key]
                if is_traced:
                    ub["traced_net_usd"] += acct_net
                else:
                    ub["guess_net_usd"] += acct_net
                ub["total_net_usd"] += acct_net
                ub["fans"] += share
                plat = acct_platforms.get(ch_key, "")
                if "facebook" in ch_key.lower() or "fb" in ch_key.lower() or plat == "facebook":
                    ub["reason"] = "non_ig_channel_facebook_no_reel_posts"
                elif "telegram" in ch_key.lower() or plat == "telegram":
                    ub["reason"] = "non_ig_channel_telegram_no_reel_posts"
                else:
                    ub["reason"] = "no_account_reels_in_72h_cohort_window"
                unlinked_net_total += acct_net
                continue

            credited_net_total += acct_net
            total_w = sum(max(rec["views"], 1) for rec in eligible)
            for rec in eligible:
                w = max(rec["views"], 1) / total_w
                post_net = acct_net * w
                post_fan = share * w
                post_whale = acct_whale * w
                for bmap, key in (
                    (desire_buckets, rec["desire"]),
                    (vertical_buckets, rec["vertical"]),
                ):
                    b = bmap[key]
                    b["fans_credited"] += post_fan
                    b["whales_200_plus"] += post_whale
                    if is_traced:
                        b["traced_net_usd"] += post_net
                    else:
                        b["guess_net_usd"] += post_net

    market_by_key: dict[str, dict[str, Any]] = {}
    for drow in (desire_map_doc.get("desires") or []) + (desire_map_doc.get("emerging") or []):
        if isinstance(drow, dict) and drow.get("key"):
            market_by_key[DM.resolve_desire_key(str(drow["key"]), merges)] = drow
    proof_by_key: dict[str, dict[str, int]] = defaultdict(lambda: {"passed": 0, "failed": 0})
    for _mid, mdata in ((proof_doc.get("models") or {}) if isinstance(proof_doc, dict) else {}).items():
        if not isinstance(mdata, dict):
            continue
        for dk, dstat in (mdata.get("desires") or {}).items():
            if isinstance(dstat, dict):
                rk = DM.resolve_desire_key(str(dk), merges)
                proof_by_key[rk]["passed"] += int(dstat.get("passed") or 0)
                proof_by_key[rk]["failed"] += int(dstat.get("failed") or 0)

    def _desire_row(k: str, b: dict[str, Any]) -> dict[str, Any]:
        row = _finalize_bucket(k, b)
        nm = desire_names.get(k) if isinstance(desire_names, dict) and isinstance(desire_names.get(k), dict) else {}
        mrow = market_by_key.get(k) or {}
        prow = proof_by_key.get(k) or {}
        row["name"] = str(nm.get("name") or mrow.get("name") or ("Unmapped" if k == "unmapped" else DM.plain(k)))
        row["truth_tier"] = DM.compute_truth_tier(
            reels_n=int(mrow.get("reels") or 0),
            creators=int(mrow.get("creators") or 0),
            orate=mrow.get("outlier_rate"),
            total_credited_net_usd=float(row["total_credited_net_usd"]),
            own_verdict=str(row["verdict"]),
            own_pvr_pct=float(row["pvr_pct"]),
            own_reach=int(row["reach"]),
            stage_a_passed=int(prow.get("passed") or 0),
            stage_a_failed=int(prow.get("failed") or 0),
        )
        return row

    by_desire = sorted(
        (_desire_row(k, b) for k, b in desire_buckets.items()),
        key=lambda r: (-r["total_credited_net_usd"], -r["views"], r["key"]),
    )
    by_vertical = sorted(
        (_finalize_bucket(k, b, {"desire": vert_to_desire.get(k, "unmapped")}) for k, b in vertical_buckets.items()),
        key=lambda r: (-r["total_credited_net_usd"], -r["views"], r["key"]),
    )
    by_account = sorted(
        (
            _finalize_bucket(
                k,
                b,
                {"label": acct_labels.get(k, k), "platform": acct_platforms.get(k, "unknown")},
            )
            for k, b in account_buckets.items()
        ),
        key=lambda r: (-r["total_credited_net_usd"], -r["views"], r["key"]),
    )
    unlinked_rows = {
        k: {
            "traced_net_usd": round(v["traced_net_usd"], 2),
            "guess_net_usd": round(v["guess_net_usd"], 2),
            "total_net_usd": round(v["total_net_usd"], 2),
            "fans": round(v["fans"], 3),
            "reason": v["reason"],
        }
        for k, v in sorted(channel_unlinked.items(), key=lambda kv: -kv[1]["total_net_usd"])
    }

    out = {
        "updated_at": now,
        "owner_only": "Vincent only",
        "window_hours": 72,
        "rule": "Antifragile Step 4.1 input-cohort date (joined or first_tx); view-weighted across active Tests + all Reels on account in (join_ts - 72h .. join_ts]",
        "summary": {
            "fans_total": len(fans),
            "posts_indexed": len(norm_posts),
            "total_fan_net_usd": round(total_fan_net, 2),
            "reel_credited_net_usd": round(credited_net_total, 2),
            "channel_unlinked_net_usd": round(unlinked_net_total, 2),
            "traced_net_usd": round(traced_net_total, 2),
            "guess_net_usd": round(guess_net_total, 2),
        },
        "by_desire": by_desire,
        "by_vertical": by_vertical,
        "by_account": by_account,
        "channel_unlinked": unlinked_rows,
    }
    if write_file:
        _write_json_0600(sdir / "desire_money.json", out)
    return out


def api_get(person: str | None, state_dir: Path | None = None) -> tuple[dict[str, Any], int]:
    """Strictly CEO-only getter. Returns ({"ok": False, "error": "CEO only"}, 403) for anyone except "Vincent"."""
    if person != "Vincent":
        return ({"ok": False, "error": "CEO only"}, 403)
    sdir = state_dir or STATE
    p = sdir / "desire_money.json"
    data = _read_json(p, None)
    if data is None:
        data = build(state_dir=sdir, write_file=True)
    return ({"ok": True, "data": data}, 200)


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "build":
        res = build()
        print(json.dumps({
            "updated_at": res["updated_at"],
            "summary": res["summary"],
            "by_desire_count": len(res["by_desire"]),
            "by_vertical_count": len(res["by_vertical"]),
            "by_account_count": len(res["by_account"]),
            "channel_unlinked_keys": list(res["channel_unlinked"].keys()),
        }))
