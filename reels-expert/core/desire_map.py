"""desire_map (Market Machine Plan 2 + Open Darwinian Desire Engine Dec 9 2026).

A desire is what a Reel SELLS the viewer (his Latent Condition / feeling), never how it looks. Per desire: members (Reels), creators,
views, outlier rate (x >= 3), trend (fix1201: core/market_scores.trend_of on the basis tonight's scores saved: the last two complete
weeks vs the two before, only on fully scraped weeks, else "unknown"), demand (views x (0.5 + outlier rate)),
contrarian_score (((outlier_rate * 100) / ln(max(creators, 2)))), contrarian_pick (uncrowded high-outlier signal), and two-sided
Market x Own-Data truth_tier + verification (ZERO dollar figures in 0644 desire_map.json).
  bank desires   the approved desire bank keys the reader uses today
  new desires    open "other:<label>" desires the reader found by itself; similar wordings merge (word overlap >= 0.5); a new desire
                 counts once 3+ creators share it; rarer = "emerging" (status "new")
                 sourcing2-1202 C-SL12 / decision A30 (Dec 2, under Vincent's delegation "decide the rest yourself all of it base on our
                 goals visions"): at 3+ creators a new desire APPROVES ITSELF as a label (status "approved", approved_at kept from the
                 first night); it changes no step (desire stays a label until 10 tests show it predicts). undo(key, "Vincent") marks it
                 "undone" for good (kept in this file's "undone" block, carried night to night).
  merges         semantic merge aliases in state/desire_merges.json (fallback _DEFAULT_MERGES) let Market Bot or Vincent merge
                 similar Latent Conditions anytime via merge_desire().
  filtered       non-desires (persona traits, raw surface actions, plot/lip-sync/group filler, unsure) are routed to
                 "filtered_non_desires" and blocked from "desires" and A30 auto-approval.
Names: plain words from the key; a bot or Vincent name (state/desire_names.json, core/group_namer) replaces it, Vincent's always wins.
One owner of state/desire_map.json. JSON only.
"""
from __future__ import annotations

import fcntl
import json
import math
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = Path(os.environ.get("MARKET_SPACE_STATE_DIR") or ROOT / "state")
OUTLIER, NEW_MIN_CREATORS, MERGE = 3.0, 3, 0.5
LABELS_HOOK = REELS_HOOK = NOW_HOOK = None   # tests
_STOP = {"a", "an", "the", "of", "to", "and", "her", "him", "his", "as", "by", "who", "she", "he", "with", "for", "on", "in"}

_DEFAULT_MERGES: dict[str, str] = {
    "accepted_by_a_stranger_she_says_yes": "chosen_by_a_woman_who_makes_the_first_move",
    "playful_double_meaning_tease": "uninhibited_sexual_candour",
    "lets_viewer_into_her_day": "adored_and_praised_girlfriend_warmth",
    "other:outfit_rating_and_validation": "asks_viewer_to_choose_her",
    "other:outfit_rating_validation": "asks_viewer_to_choose_her",
    "other:rejection_of_unwanted_pursuer": "makes_viewer_jealous",
}

_PERSONA_TRAITS = frozenset({
    "funny_relatable_girl",
    "shy_and_awkward",
})

_SURFACE_ACTIONS = frozenset({
    "shows_more_of_her_body",
    "flexibility_and_physical_prowess",
})

_PLOT_OR_FILLER_EXACT = frozenset({
    "relatable_study_struggle",
    "sharing_personal_hobbies",
    "absurdist_humor_skit",
    "humorous_dramatic_skit",
    "playful_fitness_challenge",
    "family_disapproval_humor",
    "travel_vlog_lifestyle_envy",
})

_PLOT_OR_FILLER_PREFIXES = (
    "she_lip_syncs_",
    "she_asks_viewers_yes_or_no_",
    "she_defiantly_",
    "she_brutally_",
    "group_of_",
    "group_costume_",
    "unboxing_",
)

_VERDICT_RANK = {
    "whale_driver": 4,
    "buyer_driver": 3,
    "empty_gooner_reach": 2,
    "collecting_sample": 1,
    "untested": 0,
}


def non_desire_reason(key: str) -> str | None:
    """Return filter reason if key is a persona trait, raw surface action, plot/filler, or unsure instead of a male desire."""
    raw = str(key or "").strip().lower()
    if raw.startswith("other:"):
        raw = raw[6:].strip()
    if not raw:
        return "plot_or_filler"
    if raw in _PERSONA_TRAITS:
        return "persona_trait"
    if raw in _SURFACE_ACTIONS:
        return "surface_action"
    if raw in _PLOT_OR_FILLER_EXACT or any(raw.startswith(p) for p in _PLOT_OR_FILLER_PREFIXES):
        return "plot_or_filler"
    if raw.startswith("she_") or raw.startswith("her_"):
        return "surface_action"
    if raw == "unsure":
        return "unsure"
    return None


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _ts(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def _words(key: str) -> set:
    w = set(re.findall(r"[a-z]+", key.replace("other:", "").lower())) - _STOP
    return {x[:-3] if x.endswith("ing") and len(x) > 5 else x for x in w}


def plain(key: str) -> str:
    t = key.replace("other:", "").replace("_", " ").strip()
    t = re.sub(r"\s+", " ", t)
    t = t.replace(" a personal", ", a personal").replace(" she says", ", she says")
    return t[:1].upper() + t[1:]


def load_merges(state_dir: Path | None = None) -> dict[str, str]:
    """Load semantic desire merge aliases from state/desire_merges.json merged over _DEFAULT_MERGES."""
    sdir = Path(state_dir) if state_dir is not None else STATE
    out = dict(_DEFAULT_MERGES)
    doc = _read(sdir / "desire_merges.json", {}) or {}
    raw = doc.get("merges") if isinstance(doc, dict) and isinstance(doc.get("merges"), dict) else (doc if isinstance(doc, dict) else {})
    for src, val in raw.items():
        s = str(src or "").strip()
        if not s:
            continue
        dst = str(val.get("into") if isinstance(val, dict) else val or "").strip()
        if dst and dst != s:
            out[s] = dst
    return out


def resolve_desire_key(key: str, merges: dict[str, str] | None = None, state_dir: Path | None = None) -> str:
    """Resolve a desire key through merge chains safely (stopping on any cycle)."""
    cur = str(key or "").strip()
    if not cur:
        return ""
    m = merges if merges is not None else load_merges(state_dir)
    seen = {cur}
    while cur in m:
        nxt = str(m[cur] or "").strip()
        if not nxt or nxt in seen:
            break
        seen.add(nxt)
        cur = nxt
    return cur


def _save_json_0644(path: Path, data: dict, prefix: str = ".dm-") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=prefix, dir=str(path.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def merge_desire(src_key: str, into_key: str, why: str, by: str = "market", state_dir: Path | None = None) -> dict:
    """Record a semantic merge alias src_key -> into_key in state/desire_merges.json. Resolves chains and refuses self-cycles."""
    src = str(src_key or "").strip()
    dst_raw = str(into_key or "").strip()
    reason = str(why or "").strip()
    if not src or not dst_raw:
        raise ValueError("src_key and into_key are required")
    if src == dst_raw:
        raise ValueError("cannot merge a desire into itself")
    sdir = Path(state_dir) if state_dir is not None else STATE
    now = NOW_HOOK() if NOW_HOOK else datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with _lock(sdir):
        merges = load_merges(sdir)
        # Check for cycle if we add src -> dst_raw
        cur = dst_raw
        seen = {src}
        while cur in merges:
            if cur in seen:
                raise ValueError(f"merge cycle detected: {src!r} -> {dst_raw!r}")
            seen.add(cur)
            cur = merges[cur]
        if cur in seen:
            raise ValueError(f"merge cycle detected: {src!r} -> {dst_raw!r}")
        resolved_dst = cur
        if resolved_dst == src:
            raise ValueError(f"merge cycle detected: {src!r} -> {dst_raw!r}")
        p = sdir / "desire_merges.json"
        doc = _read(p, {}) or {}
        if not isinstance(doc, dict):
            doc = {}
        entries = doc.get("merges") if isinstance(doc.get("merges"), dict) else {}
        rec = {"into": resolved_dst, "why": reason, "by": str(by or "market"), "at": now}
        entries[src] = rec
        doc["updated_at"] = now
        doc["merges"] = entries
        _save_json_0644(p, doc, prefix=".dmerge-")
    return {"src": src, **rec}


def _scores():
    import sys
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import market_scores as SC
    return SC


SELF_APPROVED_BY = "machine (A30: a new desire 3+ creators share approves itself as a label; Vincent can Undo)"


def _lock(state_dir: Path | None = None):
    sdir = Path(state_dir) if state_dir is not None else STATE
    sdir.mkdir(parents=True, exist_ok=True)
    try:
        fh = open(sdir / ".desire_map.lock", "a+")
    except PermissionError:   # a lock file made by another user: a read fd locks just as well
        fh = open(sdir / ".desire_map.lock", "r")
    fcntl.flock(fh, fcntl.LOCK_EX)
    return fh


def _save(out: dict) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".dm-", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(out, fh, separators=(",", ":"))
    os.chmod(tmp, 0o644)
    os.replace(tmp, STATE / "desire_map.json")



_WARM_POLARITY_TOKENS = (
    "warmth",
    "girlfriend",
    "adored",
    "praised",
    "tender",
    "sweet",
    "affection",
    "comfort",
    "loving",
)

_HOSTILE_POLARITY_TOKENS = (
    "humiliation",
    "findom",
    "rejection",
    "degrad",
    "bully",
    "insult",
    "cruel",
    "shame",
    "paypig",
    "mock",
)


def _has_polarity_clash(key_a: str, key_b: str) -> bool:
    """Hard polarity guard against opposite emotional poles (e.g., warm GF vs humiliation/findom/rejection)."""
    a = str(key_a or "").strip().lower()
    b = str(key_b or "").strip().lower()
    if not a or not b or a == b:
        return False
    a_warm = any(tok in a for tok in _WARM_POLARITY_TOKENS)
    b_warm = any(tok in b for tok in _WARM_POLARITY_TOKENS)
    a_hostile = any(tok in a for tok in _HOSTILE_POLARITY_TOKENS)
    b_hostile = any(tok in b for tok in _HOSTILE_POLARITY_TOKENS)
    return (a_warm and b_hostile) or (b_warm and a_hostile)


def _build_compatibility_and_stacks(
    creator_desires: dict[str, dict[str, int]],
    active_keys: list[str],
    names: dict[str, str | dict] | None = None,
    verification: dict[str, dict] | None = None,
) -> tuple[dict[str, dict[str, dict]], list[dict], list[dict]]:
    """Deterministic creator co-occurrence compatibility graph & auto-clustered market desire stacks (0 LLM calls, 0 USD)."""
    ordered_keys: list[str] = []
    seen_k: set[str] = set()
    for k in active_keys or []:
        ks = str(k or "").strip()
        if ks and ks not in seen_k:
            seen_k.add(ks)
            ordered_keys.append(ks)
    active_set = set(ordered_keys)
    names = names or {}
    verification = verification or {}

    def _disp_name(k: str) -> str:
        val = names.get(k)
        if isinstance(val, dict):
            return str(val.get("name") or plain(k))
        if isinstance(val, str) and val.strip():
            return val.strip()
        return plain(k)

    # Normalize creator_desires to active_keys only
    norm_cd: dict[str, dict[str, int]] = {}
    creators_by_desire: dict[str, set[str]] = {k: set() for k in ordered_keys}
    for cr_raw, dmap in (creator_desires or {}).items():
        cr = str(cr_raw or "").strip().lower().lstrip("@")
        if not cr or not isinstance(dmap, dict):
            continue
        filtered: dict[str, int] = {}
        for dk, cnt in dmap.items():
            c_int = int(cnt or 0)
            if dk in active_set and c_int > 0:
                filtered[dk] = filtered.get(dk, 0) + c_int
                creators_by_desire[dk].add(cr)
        if filtered:
            norm_cd[cr] = filtered

    # 1. Pairwise compatibility graph
    compatibility: dict[str, dict[str, dict]] = {k: {} for k in ordered_keys}
    adj: dict[str, list[str]] = {k: [] for k in ordered_keys}
    for i, a in enumerate(ordered_keys):
        sa = creators_by_desire[a]
        for b in ordered_keys[i + 1:]:
            sb = creators_by_desire[b]
            shared = len(sa & sb)
            denom = min(len(sa), len(sb))
            overlap_pct = round((shared / denom) * 100.0, 1) if denom > 0 else 0.0
            if _has_polarity_clash(a, b):
                tier = "clash_or_unproven"
            elif overlap_pct >= 65.0 and shared >= 5:
                tier = "proven_stack"
            elif overlap_pct < 35.0 or shared < 3:
                tier = "clash_or_unproven"
            else:
                tier = "thin_proof"
            edge_ab = {"shared_creators": shared, "overlap_pct": overlap_pct, "tier": tier}
            edge_ba = {"shared_creators": shared, "overlap_pct": overlap_pct, "tier": tier}
            compatibility[a][b] = edge_ab
            compatibility[b][a] = edge_ba
            if tier == "proven_stack":
                adj[a].append(b)
                adj[b].append(a)

    # 2. Connected-component stacks over "proven_stack" edges
    key_order = {k: idx for idx, k in enumerate(ordered_keys)}
    visited: set[str] = set()
    raw_stacks: list[dict] = []
    for start_k in ordered_keys:
        if start_k in visited:
            continue
        comp: list[str] = []
        queue = [start_k]
        visited.add(start_k)
        while queue:
            cur = queue.pop(0)
            comp.append(cur)
            for nxt in adj.get(cur, ()):
                if nxt not in visited:
                    visited.add(nxt)
                    queue.append(nxt)
        if len(comp) < 2:
            continue
        comp.sort(key=lambda k: key_order[k])
        comp_set = set(comp)
        comp_names = [_disp_name(k) for k in comp]
        shared_2plus = 0
        shared_3plus = 0
        creator_scores: list[tuple[int, int, str]] = []
        for cr, dmap in norm_cd.items():
            in_comp = {k: v for k, v in dmap.items() if k in comp_set and v > 0}
            nd = len(in_comp)
            if nd >= 2:
                shared_2plus += 1
            if nd >= 3:
                shared_3plus += 1
            if nd >= 1:
                creator_scores.append((nd, sum(in_comp.values()), cr))
        # Prefer creators with >=2 desires in stack, ranked by distinct desires then total reels in stack
        multi_scores = [x for x in creator_scores if x[0] >= 2]
        pool = multi_scores if multi_scores else creator_scores
        pool.sort(key=lambda x: (-x[0], -x[1], x[2]))
        top_creators = [f"@{cr}" for _nd, _tot, cr in pool[:5]]
        has_buyers = any(
            bool(((verification.get(k) or {}).get("own") or {}).get("has_verified_buyers"))
            for k in comp
        )
        label = " + ".join(comp_names[:3]) + (f" (+{len(comp_names) - 3})" if len(comp_names) > 3 else "")
        raw_stacks.append({
            "label": label,
            "desire_keys": comp,
            "desire_names": comp_names,
            "shared_creators_2plus": shared_2plus,
            "shared_creators_3plus": shared_3plus,
            "has_verified_buyers": has_buyers,
            "top_creators": top_creators,
        })

    raw_stacks.sort(key=lambda s: (-len(s["desire_keys"]), -s["shared_creators_2plus"], s["desire_keys"][0]))
    stacks: list[dict] = []
    for idx, s in enumerate(raw_stacks, 1):
        stacks.append({"id": f"STK-{idx}", **s})

    # 3. Top 10 multi-desire creators sorted by total labelled reels across active desires
    top_creator_rows: list[dict] = []
    for cr, dmap in norm_cd.items():
        if len(dmap) < 2:
            continue
        des_items = [
            {"key": k, "name": _disp_name(k), "count": int(cnt)}
            for k, cnt in sorted(dmap.items(), key=lambda kv: (-kv[1], kv[0]))
        ]
        tot = sum(item["count"] for item in des_items)
        top_creator_rows.append({
            "handle": f"@{cr}",
            "total_reels": tot,
            "desire_count": len(des_items),
            "desires": des_items,
        })
    top_creator_rows.sort(key=lambda r: (-r["total_reels"], -r["desire_count"], r["handle"]))
    top_creator_stacks = top_creator_rows[:10]

    return compatibility, stacks, top_creator_stacks


def compute_truth_tier(
    *,
    reels_n: int,
    creators: int,
    orate: float | None,
    total_credited_net_usd: float,
    own_verdict: str,
    own_pvr_pct: float,
    own_reach: int,
    stage_a_passed: int,
    stage_a_failed: int,
) -> str:
    """Two-sided Market x Own-Data truth verification ladder."""
    if total_credited_net_usd > 0.0 or own_verdict in ("buyer_driver", "whale_driver"):
        return "verified_real_buyer_desire"
    if (own_pvr_pct >= 2.5 and own_reach >= 3000) or stage_a_passed >= 1:
        return "validated_attention_or_pvr"
    if own_verdict == "empty_gooner_reach" or stage_a_failed >= 3:
        return "empty_reach_or_weak"
    if creators >= 3 and reels_n >= 15 and (orate or 0.0) >= 0.22:
        return "market_proven"
    if creators >= 3:
        return "market_signal"
    return "emerging"


def _load_own_verification(sdir: Path, merges: dict[str, str]) -> dict[str, dict]:
    """Read own-data signals from state/desire_money.json (if readable) and state/our_proof.json.
    NOTE: Caller MUST NEVER emit raw dollar fields into 0644 desire_map.json."""
    own: dict[str, dict] = {}

    def _slot(k: str) -> dict:
        return own.setdefault(k, {
            "posts": 0,
            "reach": 0,
            "profile_visits": 0,
            "total_net": 0.0,
            "verdict": "untested",
            "stage_a_passed": 0,
            "stage_a_failed": 0,
        })

    dmoney = _read(sdir / "desire_money.json", {}) or {}
    for row in (dmoney.get("by_desire") or []) if isinstance(dmoney, dict) else []:
        if not isinstance(row, dict) or not row.get("key"):
            continue
        k = resolve_desire_key(str(row["key"]), merges)
        s = _slot(k)
        s["posts"] += int(row.get("posts") or 0)
        s["reach"] += int(row.get("reach") or 0)
        s["profile_visits"] += int(row.get("profile_visits") or 0)
        s["total_net"] += float(row.get("total_credited_net_usd") or 0.0)
        v = str(row.get("verdict") or "untested")
        if _VERDICT_RANK.get(v, 0) > _VERDICT_RANK.get(s["verdict"], 0):
            s["verdict"] = v

    proof = _read(sdir / "our_proof.json", {}) or {}
    models = proof.get("models") if isinstance(proof, dict) and isinstance(proof.get("models"), dict) else {}
    for _mid, mdata in models.items():
        if not isinstance(mdata, dict):
            continue
        mdes = mdata.get("desires") if isinstance(mdata.get("desires"), dict) else {}
        for dk, dstat in mdes.items():
            if not isinstance(dstat, dict):
                continue
            k = resolve_desire_key(str(dk), merges)
            s = _slot(k)
            s["stage_a_passed"] += int(dstat.get("passed") or 0)
            s["stage_a_failed"] += int(dstat.get("failed") or 0)

    return own


def undo(key: str, person: str) -> dict:
    """Vincent undoes a self-approved desire: it stays a plain reader word and never approves itself again."""
    if person != "Vincent":
        raise PermissionError("Only Vincent undoes a desire label.")
    now = NOW_HOOK() if NOW_HOOK else datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with _lock():
        d = _read(STATE / "desire_map.json", {}) or {}
        d.setdefault("undone", {})[key] = {"by": person, "at": now}
        for x in d.get("desires") or []:
            if x.get("key") == key and x.get("status") == "approved":
                x["status"] = "undone"
        _save(d)
    return d["undone"][key]


def build() -> dict:
    with _lock():
        return _build()


def _build() -> dict:
    labels = LABELS_HOOK() if LABELS_HOOK else ((_read(ROOT / "state" / "reel_labels.json", {}) or {}).get("labels") or {})
    reels = REELS_HOOK() if REELS_HOOK else ((_read(ROOT / "state" / "sourcing.json", {}) or {}).get("reels") or {})
    now = NOW_HOOK() if NOW_HOOK else datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    SC = _scores()
    basis = SC.basis(_ts(now))   # fix1201: this week's fully scraped weeks from tonight's scores (none / another week = "unknown")
    merges = load_merges(STATE)
    own_by_key = _load_own_verification(STATE, merges)
    groups: dict = {}   # canonical key -> codes
    other_keys: list = []
    for code, lab in labels.items():
        raw_k = str((lab or {}).get("desire") or "").strip()
        if not raw_k or code not in reels:
            continue
        k = resolve_desire_key(raw_k, merges)
        if k.startswith("other:"):
            w = _words(k)
            hit = next((o for o in other_keys if w and len(w & _words(o)) / len(w | _words(o)) >= MERGE), None)
            if hit is None:
                other_keys.append(k)
                hit = k
            groups.setdefault(hit, []).append(code)
        else:
            groups.setdefault(k, []).append(code)
    names = _read(STATE / "desire_names.json", {}) or {}
    prev = _read(STATE / "desire_map.json", {}) or {}
    undone = dict(prev.get("undone") or {})
    since = {d.get("key"): d.get("approved_at") for d in prev.get("desires") or [] if isinstance(d, dict) and d.get("approved_at")}
    desires, emerging, filtered_non_desires = [], [], []
    for k, codes in groups.items():
        rows = [reels.get(c) or {} for c in codes]
        creators = len({str(r.get("creator") or "").lower() for r in rows} - {""})
        views = sum(int(r.get("views") or 0) for r in rows)
        xs = [float(r["x"]) for r in rows if r.get("x") is not None]
        orate = round(sum(1 for x in xs if x >= OUTLIER) / len(xs), 2) if xs else None
        cscore = round(((orate or 0.0) * 100.0) / math.log(max(creators, 2)), 2)
        cpick = bool(len(codes) >= 10 and creators >= 3 and (orate or 0.0) >= 0.25 and creators <= 35)
        nm = names.get(k) or {}
        row = {
            "key": k,
            "name": nm.get("name") or plain(k),
            "name_by": nm.get("by") or "draft",
            "sells": nm.get("sells"),
            "reels": len(codes),
            "creators": creators,
            "views": views,
            "outlier_rate": orate,
            "trend": SC.trend_of(rows, basis),
            "demand": round(views * (0.5 + (orate or 0))),
            "contrarian_score": cscore,
            "contrarian_pick": cpick,
            "members": sorted(codes),
            "status": "new" if k.startswith("other:") else "bank",
        }
        reason = non_desire_reason(k)
        if reason is not None:
            row["status"] = "filtered_non_desire"
            row["reason"] = reason
            row["contrarian_pick"] = False
            filtered_non_desires.append(row)
            continue
        if k.startswith("other:") and creators >= NEW_MIN_CREATORS:   # C-SL12 / A30
            if k in undone:
                row["status"] = "undone"
            else:
                row.update(status="approved", approved_by=SELF_APPROVED_BY, approved_at=since.get(k) or now)
        oslot = own_by_key.get(k) or {}
        own_posts = int(oslot.get("posts") or 0)
        own_reach = int(oslot.get("reach") or 0)
        own_pvisits = int(oslot.get("profile_visits") or 0)
        own_pvr_pct = round((own_pvisits / own_reach) * 100.0, 2) if own_reach > 0 else 0.0
        total_net = float(oslot.get("total_net") or 0.0)
        own_verdict = str(oslot.get("verdict") or "untested")
        stage_a_passed = int(oslot.get("stage_a_passed") or 0)
        stage_a_failed = int(oslot.get("stage_a_failed") or 0)
        row["truth_tier"] = compute_truth_tier(
            reels_n=len(codes),
            creators=creators,
            orate=orate,
            total_credited_net_usd=total_net,
            own_verdict=own_verdict,
            own_pvr_pct=own_pvr_pct,
            own_reach=own_reach,
            stage_a_passed=stage_a_passed,
            stage_a_failed=stage_a_failed,
        )
        row["verification"] = {
            "market": {
                "reels": len(codes),
                "creators": creators,
                "outlier_rate": orate,
                "contrarian_pick": cpick,
            },
            "own": {
                "posts": own_posts,
                "reach": own_reach,
                "pvr_pct": own_pvr_pct,
                "has_verified_buyers": bool(total_net > 0.0),
                "verdict": own_verdict,
            },
        }
        (emerging if k.startswith("other:") and creators < NEW_MIN_CREATORS else desires).append(row)
    desires.sort(key=lambda d: -d["demand"])
    emerging.sort(key=lambda d: (-d["creators"], -d["reels"]))
    filtered_non_desires.sort(key=lambda d: (-d["reels"], d["key"]))
    active_keys = [d["key"] for d in desires]
    active_set = set(active_keys)
    creator_desires: dict[str, dict[str, int]] = {}
    for d in desires:
        dk = d["key"]
        for code in d.get("members") or []:
            cr = str((reels.get(code) or {}).get("creator") or "").strip().lower().lstrip("@")
            if not cr:
                continue
            slot = creator_desires.setdefault(cr, {})
            slot[dk] = slot.get(dk, 0) + 1
    names_for_compat = {d["key"]: d["name"] for d in desires}
    verif_for_compat = {d["key"]: d.get("verification") or {} for d in desires}
    compatibility, stacks, top_creator_stacks = _build_compatibility_and_stacks(
        creator_desires,
        active_keys,
        names_for_compat,
        verif_for_compat,
    )
    out = {
        "at": now,
        "desires": desires,
        "emerging": emerging,
        "filtered_non_desires": filtered_non_desires,
        "undone": undone,
        "compatibility": compatibility,
        "stacks": stacks,
        "top_creator_stacks": top_creator_stacks,
    }
    _save(out)
    return out


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "build":
        o = build()
        print(json.dumps({
            "desires": [(d["name"], d["reels"], d["creators"], d["outlier_rate"], d["truth_tier"], d["contrarian_score"], d["contrarian_pick"]) for d in o["desires"]][:12],
            "emerging": len(o["emerging"]),
            "filtered_non_desires": len(o["filtered_non_desires"]),
        }))
