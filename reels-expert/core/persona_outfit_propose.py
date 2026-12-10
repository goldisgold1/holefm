"""stagea-pvr-1207 (Track 4): Auto Outfit-Proposal Trigger.

Reads fit_ladder / pmf_ladder + state/models.json (workshop.persona_versions) +
state/persona_map.json + state/look_library.json + state/persona_reads.json.

Respects:
  - R-MONEY-GUARD: never proposes a look/wardrobe change while guard.protected is True.
  - R-MODEL-AFTER: strictly read-only; NEVER mutates state/models.json.

Triggers when (and not protected by R-MONEY-GUARD):
  (a) A live model has a confirmed vertical <1.5% PVR on 3,000+ reach (Gate 2 fail via fit_ladder.visits_band), OR
  (b) A live model in Stage A / Production has empty `wardrobe` in her active `workshop.persona_versions`.

Produces ONE clean CEO picture-decision payload (`Pick A / B / C` + creator evidence + ready look_library ref + default).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

ROOT = Path("/home/admin/reels-expert")
STATE = ROOT / "state"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))

import fit_ladder as FL

PVR_FAIL_LINE = float(FL.VISIT_BAND.get("watch", 1.5))
MIN_REACH = int(FL.MIN_READ_REACH)
LOOK_DIMS = ("face", "build", "chest", "hair_colour", "hair_length", "ethnic", "age")
CHOICES = ("A", "B", "C")


def _load_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _active_persona_version(model: dict) -> dict:
    versions = ((model.get("workshop") or {}).get("persona_versions") or [])
    if not versions:
        return {}
    # Pick highest version number `n`
    return max(versions, key=lambda v: int(v.get("n") or 0))


def _money_guard_protected(model_id: str, persona_reads: dict) -> tuple[bool, str]:
    m_read = ((persona_reads or {}).get("models") or {}).get(model_id) or {}
    guard = m_read.get("guard") or {}
    return bool(guard.get("protected")), str(guard.get("why") or "")


def _failed_pvr_verticals(pos: dict | None) -> list[dict]:
    """Return confirmed verticals that fail Gate 2 (<1.5% PVR on 3,000+ reach)."""
    if not isinstance(pos, dict):
        return []
    out = []
    for cl in pos.get("clusters") or []:
        if not isinstance(cl, dict):
            continue
        pvr = cl.get("pvr")
        reach = cl.get("reach")
        if pvr is None or reach is None:
            continue
        band = FL.visits_band(pvr, reach, min_reach=MIN_REACH)
        if band.get("problem") is True or band.get("band") == "problem":
            out.append({
                "vertical": str(cl.get("id") or ""),
                "pvr": float(pvr),
                "reach": int(reach),
                "attention": bool(cl.get("attention")),
            })
    return out


def _creator_market_stats(persona_map: dict) -> dict[str, dict]:
    """Map creator handle -> best group market stats from persona_map.json."""
    groups = persona_map.get("groups_pass2") or persona_map.get("groups") or {}
    scores = persona_map.get("scores") or {}
    out: dict[str, dict] = {}
    for gid, grp in groups.items():
        if not isinstance(grp, dict):
            continue
        mkt = (scores.get(gid) or {}).get("market") or {}
        for handle in grp.get("members") or []:
            cur = out.get(handle)
            rate = float(mkt.get("outlier_rate") or 0.0)
            if cur is None or rate > cur.get("outlier_rate", 0.0):
                out[handle] = {
                    "group_id": gid,
                    "outlier_rate": rate,
                    "median_x": mkt.get("median_x"),
                    "reels": mkt.get("reels"),
                    "outliers": mkt.get("outliers"),
                }
    return out


def _similarity_score(model_look: dict, creator_look: dict) -> float:
    """Compute similarity in [0, 1] between model's target look dict and creator's probability look dict."""
    if not model_look or not isinstance(creator_look, dict):
        return 0.0
    lk = creator_look.get("look") if isinstance(creator_look.get("look"), dict) else creator_look
    if not isinstance(lk, dict):
        return 0.0
    weights = {"face": 1.5, "build": 1.5, "chest": 1.2, "hair_colour": 1.3, "hair_length": 1.0, "ethnic": 1.0, "age": 0.8}
    total_w = 0.0
    score = 0.0
    for dim in LOOK_DIMS:
        target = model_look.get(dim)
        if not target:
            continue
        dist = lk.get(dim)
        if not isinstance(dist, dict):
            continue
        w = weights.get(dim, 1.0)
        total_w += w
        score += w * float(dist.get(target, 0.0))
    return round(score / total_w, 4) if total_w > 0 else 0.0


def _ready_library_outfits(look_library: dict) -> list[dict]:
    entries = (look_library or {}).get("entries") or {}
    out = []
    for eid, e in entries.items():
        if not isinstance(e, dict):
            continue
        if e.get("family") != "outfit":
            continue
        if e.get("status") != "active" or e.get("image_status") != "ready":
            continue
        out.append({
            "id": str(e.get("id") or eid),
            "tag": str(e.get("tag") or ""),
            "description": str(e.get("description") or ""),
            "image_path": ((e.get("image") or {}).get("path") if isinstance(e.get("image"), dict) else None),
            "image_src": e.get("image_src"),
        })
    out.sort(key=lambda x: x["id"])
    return out


def _match_library_ref(outfit_text: str, ready_outfits: list[dict], used_ids: set[str]) -> dict | None:
    """Pick the best unused ready look_library outfit matching the creator's outfit_hair text."""
    if not ready_outfits:
        return None
    words = {w.strip(".,;:!?()").lower() for w in str(outfit_text or "").split() if len(w) >= 4}
    best = None
    best_score = (-1, -1)
    for o in ready_outfits:
        unused = 1 if o["id"] not in used_ids else 0
        blob = f"{o['tag']} {o['description']}".lower()
        overlap = sum(1 for w in words if w in blob)
        key = (unused, overlap)
        if key > best_score:
            best_score = key
            best = o
    if best:
        used_ids.add(best["id"])
    return best


def _select_candidates(
    model_look: dict,
    persona_map: dict,
    look_library: dict,
    creator_look_fn: Callable[[str], dict] | None = None,
    limit: int = 3,
) -> list[dict]:
    reads_root = (persona_map or {}).get("reads") or {}
    reads = reads_root.get("2") or reads_root.get("1") or {}
    mkt_stats = _creator_market_stats(persona_map or {})
    ready_outfits = _ready_library_outfits(look_library or {})

    if creator_look_fn is None:
        try:
            import looks as _LK
            creator_look_fn = _LK.creator_look
        except Exception:
            creator_look_fn = lambda _h: {}

    ranked = []
    for handle, rec in reads.items():
        if not isinstance(rec, dict):
            continue
        if rec.get("usable") is False:
            continue
        outfit_hair = str(rec.get("outfit_hair") or "").strip()
        if not outfit_hair:
            continue
        try:
            clook = creator_look_fn(handle) or {}
        except Exception:
            clook = {}
        sim = _similarity_score(model_look, clook)
        mkt = mkt_stats.get(handle) or {}
        outlier_rate = float(mkt.get("outlier_rate") or 0.0)
        # Combined ranking: look similarity primary, market outlier rate tie-breaker
        combined = round(sim * 0.8 + min(outlier_rate, 0.5) * 0.4, 4)
        ranked.append((combined, sim, outlier_rate, handle, rec, mkt))

    ranked.sort(key=lambda t: (-t[0], -t[1], -t[2], t[3]))
    picked = ranked[: max(2, min(limit, 3))]

    used_lib: set[str] = set()
    options = []
    for idx, (combined, sim, outlier_rate, handle, rec, mkt) in enumerate(picked):
        choice = CHOICES[idx]
        lib_ref = _match_library_ref(rec.get("outfit_hair") or "", ready_outfits, used_lib)
        ev_items = [
            f"{e.get('cite')}: {e.get('saw')}"
            for e in (rec.get("evidence") or [])[:2]
            if isinstance(e, dict) and e.get("saw")
        ]
        outfit_summary = str(rec.get("outfit_hair") or "").strip()
        if lib_ref:
            label = f"{choice}: {lib_ref['tag']} (inspired by @{handle})"
        else:
            label = f"{choice}: @{handle} style — {outfit_summary[:70]}"
        options.append({
            "choice": choice,
            "label": label,
            "outfit_set": outfit_summary,
            "creator_evidence": {
                "handle": handle,
                "look_similarity": sim,
                "combined_score": combined,
                "who_she_is": str(rec.get("who_she_is") or "")[:160],
                "outfit_hair": outfit_summary,
                "market_outlier_rate": outlier_rate if mkt else None,
                "market_group": mkt.get("group_id"),
                "evidence": ev_items,
            },
            "library_ref": lib_ref,
        })
    return options


def evaluate_models(
    *,
    models_data: dict,
    persona_map: dict,
    look_library: dict,
    persona_reads: dict,
    positioning_by_model: dict[str, dict],
    active_stage_models: set[str],
    creator_look_fn: Callable[[str], dict] | None = None,
) -> list[dict]:
    """Pure, read-only evaluation across models. NEVER mutates models_data or disk."""
    models = (models_data or {}).get("models") or {}
    proposals: list[dict] = []

    for mid, m in sorted(models.items()):
        if not isinstance(m, dict):
            continue
        if str(m.get("status") or "").lower() != "live":
            continue

        # Respect R-MONEY-GUARD
        protected, guard_why = _money_guard_protected(mid, persona_reads)
        if protected:
            continue

        pv = _active_persona_version(m)
        pv_n = int(pv.get("n") or 1)
        fields = pv.get("fields") or {}
        wardrobe = str(fields.get("wardrobe") or "").strip()
        model_look = pv.get("look") or {}

        triggers: list[str] = []
        reasons: list[str] = []

        # Trigger (a): confirmed vertical <1.5% PVR on 3,000+ reach (Gate 2 fail)
        failed_verts = _failed_pvr_verticals(positioning_by_model.get(mid))
        if failed_verts:
            triggers.append("pvr_gate2_fail")
            v_str = ", ".join(f"{v['vertical']} ({v['pvr']:.2f}% PVR on {v['reach']:,} reach)" for v in failed_verts)
            reasons.append(f"Gate 2 PVR fail (<{PVR_FAIL_LINE:g}% on {MIN_REACH:,}+ reach): {v_str}")

        # Trigger (b): empty wardrobe on a live model in Stage A / Production
        if not wardrobe and mid in active_stage_models:
            triggers.append("empty_wardrobe")
            reasons.append(f"V{pv_n} wardrobe is empty on live Stage A/Production model")

        if not triggers:
            continue

        options = _select_candidates(
            model_look=model_look,
            persona_map=persona_map,
            look_library=look_library,
            creator_look_fn=creator_look_fn,
            limit=3,
        )
        if len(options) < 2:
            continue

        name = str(m.get("name") or mid)
        default_opt = options[0]
        what_happened = f"{name} ({mid}, V{pv_n}): " + "; ".join(reasons) + "."
        decision_card = {
            "title": f"Pick {name} V{pv_n} Outfit Set (A / B / C)",
            "what_happened": what_happened,
            "options": options,
            "default": default_opt["choice"],
            "default_reason": (
                f"Pick {default_opt['choice']} (@{default_opt['creator_evidence']['handle']}, "
                f"look match {default_opt['creator_evidence']['look_similarity']:.2f}"
                + (f", ready ref {default_opt['library_ref']['id']}" if default_opt.get("library_ref") else "")
                + ") — closest visual match with ready reference."
            ),
            "rule_note": "R-MODEL-AFTER: read-only proposal; Vincent picks A/B/C before models.json is updated.",
        }
        proposals.append({
            "model_id": mid,
            "model_name": name,
            "version_n": pv_n,
            "triggers": triggers,
            "failed_verticals": failed_verts,
            "money_guard_protected": False,
            "decision_card": decision_card,
        })

    return proposals


def _live_inputs() -> dict:
    """Load live state from disk + pmf_ladder flight (read-only)."""
    models_data = _load_json(STATE / "models.json", {})
    persona_map = _load_json(STATE / "persona_map.json", {})
    look_library = _load_json(STATE / "look_library.json", {})
    persona_reads = _load_json(STATE / "persona_reads.json", {})

    positioning_by_model: dict[str, dict] = {}
    active_stage_models: set[str] = set()
    try:
        import pmf_ladder as PL
        flight = PL._flight("Vincent") or {}
        name_to_id = {
            str(m.get("name") or "").lower(): mid
            for mid, m in ((models_data or {}).get("models") or {}).items()
            if isinstance(m, dict)
        }
        for row in (flight.get("stage_a") or []) + (flight.get("production") or []):
            if isinstance(row, dict) and row.get("model"):
                active_stage_models.add(str(row["model"]))
        for pos in flight.get("positioning") or []:
            if not isinstance(pos, dict):
                continue
            mkey = str(pos.get("model") or "")
            mid = mkey if mkey in (models_data.get("models") or {}) else name_to_id.get(mkey.lower())
            if mid:
                positioning_by_model[mid] = pos
    except Exception:
        pass

    return {
        "models_data": models_data,
        "persona_map": persona_map,
        "look_library": look_library,
        "persona_reads": persona_reads,
        "positioning_by_model": positioning_by_model,
        "active_stage_models": active_stage_models,
    }


def propose_live(model_id: str | None = None) -> list[dict]:
    inp = _live_inputs()
    proposals = evaluate_models(**inp)
    if model_id:
        proposals = [p for p in proposals if p["model_id"] == model_id]
    return proposals


def wake_candidates(now: datetime | None = None) -> list[dict]:
    """Build Strategist wake items for core/wake_events.py."""
    proposals = propose_live()
    out = []
    for p in proposals:
        mid = p["model_id"]
        vn = p["version_n"]
        card = p["decision_card"]
        opts_short = " | ".join(
            f"{o['choice']}=@{o['creator_evidence']['handle']}"
            + (f"({o['library_ref']['id']})" if o.get("library_ref") else "")
            for o in card["options"]
        )
        out.append({
            "key": f"persona_outfit_propose:{mid}:v{vn}",
            "bot": "strategist",
            "event": "persona_outfit_propose",
            "kind": "outfit_propose",
            "ref": mid,
            "model": mid,
            "triggers": p["triggers"],
            "label": f"{p['model_name']} V{vn} outfit card ({', '.join(p['triggers'])}): {opts_short}; default {card['default']}"[:240],
            "decision_card": card,
        })
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Auto outfit-proposal trigger (read-only, R-MODEL-AFTER).")
    ap.add_argument("--model", default=None, help="Filter to a single model id, e.g. M1")
    ap.add_argument("--dry-run", action="store_true", help="Print JSON proposals without writing anything")
    args = ap.parse_args(argv)
    proposals = propose_live(model_id=args.model)
    print(json.dumps({"ok": True, "dry_run": True, "count": len(proposals), "proposals": proposals}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
