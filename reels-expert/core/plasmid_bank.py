"""plasmid_bank (Imperium Upgrade 1207 — Component 4).

Builds state/winning_plasmids.json from:
  - state/verticals.json
  - state/desire_map.json
  - state/reel_posts.json
  - state/models.json
  - state/buyer_triggers.json (seeded with chmod 0600 if absent)

Outputs three structured Darwinian transfer banks:
  1. splicing_cards       Top winning verticals/hooks mapped to Story (ST-04/ST-05 Anti-Bot Realism)
                          and Carousel (Real-World Show n' Tell) cues + any buyer_triggers spliced to Reel angles.
  2. cross_pollinations   Uncrowded Winning Format x High-Contrarian Desire hybrids, strictly stamped
                          petri_dish_only=True, stage_a_allowed=False, unlock_gate="post_gate2_pvr_30pct_originals".
  3. conjugation_packets  Transfer packets pairing approved bank verticals (C5, V-1..V-6) across Scarlett's
                          accounts (@scarlett.isz.rose, @scarlett.rose.i, @scarlett_2_rosie) and draft model
                          M2 (Vivian -> V-1 & V-4 matching her uninhibited_sexual_candour workshop desire).
"""
from __future__ import annotations

import json
import os
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = Path(os.environ.get("MARKET_SPACE_STATE_DIR") or ROOT / "state")

SCARLETT_ACCOUNTS = [
    "@scarlett.isz.rose",
    "@scarlett.rose.i",
    "@scarlett_2_rosie",
]

def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(path: Path, data: Any, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".pb-", dir=str(path.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def ensure_buyer_triggers(state_dir: Path | None = None) -> dict[str, Any]:
    """Seed state/buyer_triggers.json (chmod 0600) if absent; return its contents."""
    sdir = state_dir or STATE
    p = sdir / "buyer_triggers.json"
    if not p.exists():
        seed = {
            "owner_only": "Vincent only",
            "updated_at": _now(),
            "triggers": [],
        }
        _write_json(p, seed, mode=0o600)
        return seed
    # Enforce 0600 permissions even if already present
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass
    return _read_json(p, {"owner_only": "Vincent only", "updated_at": _now(), "triggers": []})


def _story_cue(desire_key: str, label: str) -> dict[str, Any]:
    return {
        "templates": ["ST-04", "ST-05"],
        "anti_bot_realism": True,
        "execution": (
            f"ST-04 warm candid daily-life check-in + ST-05 casual Story-Highlight nudge aligned to '{label}' "
            f"({desire_key}): real-world US Smart HDR texture, natural conversational tone, zero robotic link spam."
        ),
    }


def _carousel_cue(desire_key: str, label: str) -> dict[str, Any]:
    return {
        "framework": "Anti-Bot Realism Show n' Tell",
        "anti_bot_realism": True,
        "execution": (
            f"Real-world Show n' Tell (Remove Doubt) carousel for '{label}' ({desire_key}): "
            "candid real-world US texture, handwritten/phone-screen proof frame, zero glossy AI-plastic vibe, "
            "explicit male-itch payoff on slide 1 and final CTA slide."
        ),
    }


def build(state_dir: Path | None = None) -> dict[str, Any]:
    sdir = state_dir or STATE
    now = _now()

    verticals_doc = _read_json(sdir / "verticals.json", {}) or {}
    desire_map_doc = _read_json(sdir / "desire_map.json", {}) or {}
    reel_posts_doc = _read_json(sdir / "reel_posts.json", {}) or {}
    models_doc = _read_json(sdir / "models.json", {}) or {}
    buyer_triggers_doc = ensure_buyer_triggers(sdir)

    approved_verts: dict[str, dict[str, Any]] = dict(verticals_doc.get("approved") or {})
    desires_list = desire_map_doc.get("desires") or []
    desire_by_key = {d.get("key"): d for d in desires_list if isinstance(d, dict) and d.get("key")}

    # Count published posts per vertical/cluster prefix from reel_posts.json
    posts = reel_posts_doc.get("posts") if isinstance(reel_posts_doc, dict) else []
    post_counts: Counter[str] = Counter()
    for p in posts or []:
        if not isinstance(p, dict):
            continue
        ec = str(p.get("ec_id") or "")
        if ec.startswith("C5-"):
            post_counts["C5"] += 1
        elif "-" in ec:
            prefix = ec.split("-", 1)[0].upper()
            if prefix in approved_verts or prefix == "C5":
                post_counts[prefix] += 1

    # 1. Splicing cards: C5 + approved bank verticals (V-1..V-6) + buyer_triggers
    splicing_cards: list[dict[str, Any]] = []

    # Include C5 (Scarlett's proven direct-address bank cluster)
    c5_desire = "singled_out_a_personal_invitation_to_him"
    c5_dm = desire_by_key.get(c5_desire) or {}
    splicing_cards.append({
        "plasmid_id": "PLASMID-C5",
        "source_type": "winning_vertical",
        "vertical_id": "C5",
        "vertical_name": "Direct Everyday Address × Chosen-Viewer Invitation",
        "format": "talking",
        "desire": c5_desire,
        "desire_name": c5_dm.get("name") or "Singled out (personal invitation)",
        "contrarian_score": c5_dm.get("contrarian_score"),
        "published_posts": post_counts.get("C5", 0),
        "story_cue": _story_cue(c5_desire, "C5 Direct Everyday Address"),
        "carousel_cue": _carousel_cue(c5_desire, "C5 Direct Everyday Address"),
    })

    for vid in sorted(approved_verts.keys()):
        v = approved_verts[vid] or {}
        dkey = str(v.get("desire") or "")
        dm = desire_by_key.get(dkey) or {}
        vname = str(v.get("name") or vid)
        splicing_cards.append({
            "plasmid_id": f"PLASMID-{vid}",
            "source_type": "winning_vertical",
            "vertical_id": vid,
            "vertical_name": vname,
            "format": v.get("format") or "",
            "desire": dkey,
            "desire_name": dm.get("name") or dkey,
            "contrarian_score": dm.get("contrarian_score"),
            "published_posts": post_counts.get(vid, 0),
            "story_cue": _story_cue(dkey, vname),
            "carousel_cue": _carousel_cue(dkey, vname),
        })

    # Splice any CEO buyer triggers into Reel angles
    for idx, trig in enumerate(buyer_triggers_doc.get("triggers") or [], 1):
        if isinstance(trig, str):
            phrase = trig
            desire_hint = "singled_out_a_personal_invitation_to_him"
        elif isinstance(trig, dict):
            phrase = str(trig.get("trigger") or trig.get("text") or trig.get("phrase") or "").strip()
            desire_hint = str(trig.get("desire") or "singled_out_a_personal_invitation_to_him")
        else:
            continue
        if not phrase:
            continue
        splicing_cards.append({
            "plasmid_id": f"PLASMID-BT-{idx:02d}",
            "source_type": "buyer_trigger",
            "trigger": phrase,
            "desire": desire_hint,
            "reel_angle": f"Open with buyer-validated hook '{phrase}' in first 2s; keep US everyday framing.",
            "story_cue": _story_cue(desire_hint, phrase),
            "carousel_cue": _carousel_cue(desire_hint, phrase),
        })

    # 2. Cross-pollinations: ONLY existing approved market verticals (state/verticals.json)
    # backed by usable >= 14 real market Reels AND creators >= 5 distinct market creators.
    # ZERO invented/fictional Format x Desire combos ever!
    cross_pollinations: list[dict[str, Any]] = []
    try:
        from core import stimulus_dna as SDNA
    except ImportError:
        import stimulus_dna as SDNA

    supply_doc = _read_json(sdir / "source_supply.json", {}) or {}
    supply_clusters = supply_doc.get("clusters") if isinstance(supply_doc.get("clusters"), dict) else {}
    cbank_doc = _read_json(sdir / "cluster_bank.json", {}) or {}
    cbank_clusters = cbank_doc.get("clusters") if isinstance(cbank_doc.get("clusters"), dict) else {}

    for vid in sorted(approved_verts.keys()):
        v = approved_verts[vid] or {}
        fmt = str(v.get("format") or "").strip().lower()
        dkey = str(v.get("desire") or "").strip()
        if not fmt or not dkey:
            continue
        srow = supply_clusters.get(vid) if isinstance(supply_clusters.get(vid), dict) else {}
        crow = cbank_clusters.get(vid) if isinstance(cbank_clusters.get(vid), dict) else {}
        ch = crow.get("have") if isinstance(crow.get("have"), dict) else {}
        vol = v.get("volume_at_approval") if isinstance(v.get("volume_at_approval"), dict) else {}
        usable = int(srow.get("usable") or ch.get("usable") or 0)
        creators = int(ch.get("creators") or vol.get("creators") or 0)
        if usable < 14 or creators < 5:
            continue
        dm = desire_by_key.get(dkey) or {}
        dna = SDNA.encode_genotype(fmt, dkey)
        cross_pollinations.append({
            "hybrid_id": f"MKT-{vid}",
            "vertical_id": vid,
            "vertical_name": str(v.get("name") or vid),
            "format": fmt,
            "desire": dkey,
            "desire_name": dm.get("name") or dkey,
            "usable": usable,
            "creators": creators,
            "contrarian_score": dm.get("contrarian_score"),
            "contrarian_pick": bool(dm.get("contrarian_pick")),
            "dna_id": dna["dna_id"],
            "valid_genotype": dna["valid_genotype"],
            "pitch": f"Market-proven approved vertical {vid} ({fmt} x {dm.get('name') or dkey}; {usable} usable Reels, {creators} creators).",
            "petri_dish_only": True,
            "stage_a_allowed": False,
            "unlock_gate": "post_gate2_pvr_30pct_originals",
        })

    # 3. Conjugation packets: transfer approved bank verticals (C5, V-1..V-6) across Scarlett's accounts + M2 Vivian
    bank_ids = ["C5"] + sorted(approved_verts.keys())
    conjugation_packets: list[dict[str, Any]] = []

    for acct in SCARLETT_ACCOUNTS:
        conjugation_packets.append({
            "packet_id": f"CONJ-M1-{acct.lstrip('@').replace('.', '_')}",
            "target_model_id": "M1",
            "target_model_name": "Scarlett",
            "target_account": acct,
            "model_status": "live",
            "verticals": bank_ids,
            "transfer_mode": "cross_account_bank_conjugation",
            "stage_a_allowed": True,
            "note": "Approved bank verticals (C5, V-1..V-6) ready for Stage A / Production rotation.",
        })

    models_map = (models_doc.get("models") or {}) if isinstance(models_doc, dict) else {}
    for mid, mdata in sorted(models_map.items()):
        if mid == "M1" or not isinstance(mdata, dict):
            continue
        w_desire = ((mdata.get("workshop") or {}).get("desire") or {}).get("key") or ""
        matched_verts = [
            vid for vid in sorted(approved_verts.keys())
            if str((approved_verts[vid] or {}).get("desire") or "") == w_desire
        ]
        if w_desire and matched_verts:
            conjugation_packets.append({
                "packet_id": f"CONJ-{mid}-{(mdata.get('name') or mid).lower()}",
                "target_model_id": mid,
                "target_model_name": mdata.get("name") or mid,
                "target_account": None,
                "model_status": mdata.get("status") or "draft",
                "workshop_desire": w_desire,
                "verticals": matched_verts,
                "transfer_mode": "cross_model_desire_conjugation",
                "stage_a_allowed": True,
                "note": f"Matched {mdata.get('name') or mid}'s workshop desire ({w_desire}) to approved bank verticals {matched_verts}.",
            })

    out = {
        "updated_at": now,
        "sources": {
            "verticals": len(approved_verts),
            "desires": len(desires_list),
            "reel_posts": len(posts or []),
            "models": len(models_map),
            "buyer_triggers": len(buyer_triggers_doc.get("triggers") or []),
        },
        "splicing_cards": splicing_cards,
        "cross_pollinations": cross_pollinations,
        "conjugation_packets": conjugation_packets,
    }
    _write_json(sdir / "winning_plasmids.json", out, mode=0o644)
    return out


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "build":
        res = build()
        print(json.dumps({
            "updated_at": res["updated_at"],
            "splicing_cards": len(res["splicing_cards"]),
            "cross_pollinations": len(res["cross_pollinations"]),
            "conjugation_packets": len(res["conjugation_packets"]),
            "packets": [(p["packet_id"], p["target_model_name"], p["target_account"], p["verticals"]) for p in res["conjugation_packets"]],
        }))
