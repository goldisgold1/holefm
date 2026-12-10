"""Evidence-preserving Carousel Intelligence and production-pack compiler.

Carousel evidence is deliberately isolated from Reel Intelligence.  It may
inform carousel Execution Concepts and carousel tests, but it can never award
a Reel Strategy-Cluster pass.
"""
from __future__ import annotations

import hashlib
import json
import time
from copy import deepcopy
from pathlib import Path
from typing import Any

try:
    from . import state as S
except ImportError:
    import state as S


ROOT = Path(__file__).resolve().parent.parent
REGISTRY_PATH = ROOT / "state" / "carousel_intelligence.json"
SCHEMA_VERSION = "carousel-intelligence.v1"
CLUSTER_SCHEMA_VERSION = "carousel-clusters.v1"
PACK_VERSION = "carousel-image-pack.v1"
DNA_FIELDS = ("hook", "situation", "trigger", "central_action", "viewer_question", "payoff")
STATUSES = {"observed", "inferred", "unknown"}
CONFIDENCE = {"high", "medium", "low", "unknown"}
TEXT_MODES = {"render_in_image", "postproduction_overlay", "preserve_source_text", "none"}
# Guide section 5 slide map (owner 2026-10-25): 1 cover, 2 context (same Scarlett, new angle), 3 escalation,
# 4 pattern break (new scene / character turn), 5 payoff, 6 optional CTA; four slides combine roles; no filler.
SLIDE_MAPS = {
    4: [("cover", ("hook",)), ("context", ("situation", "trigger", "viewer_question")),
        ("pattern_break", ("central_action",)), ("payoff", ("payoff",))],
    5: [("cover", ("hook",)), ("context", ("situation",)), ("escalation", ("trigger", "viewer_question")),
        ("pattern_break", ("central_action",)), ("payoff", ("payoff",))],
}
SLIDE_MAPS[6] = SLIDE_MAPS[5] + [("cta", ("cta",))]
# carousel-factory skill modes: direct = replace the person, keep the source slide; full_ref = keep the source
# pose and framing, wear the declared outfit in the declared setting.
CAROUSEL_MODES = {"direct", "full_ref"}


def _text(value: Any) -> str:
    return " ".join(str(value or "").strip().split())


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _block(value: Any, default_status: str = "unknown") -> dict:
    if not isinstance(value, dict):
        value = {"value": value, "status": default_status}
    return {
        "value": _text(value.get("value")),
        "status": _text(value.get("status") or default_status).lower(),
        "confidence": _text(value.get("confidence") or "unknown").lower(),
        "evidence_ref_ids": list(dict.fromkeys(
            _text(ref) for ref in (value.get("evidence_ref_ids") or []) if _text(ref)
        )),
        "note": _text(value.get("note")),
    }


def _read() -> dict:
    if not REGISTRY_PATH.exists():
        return {"schema_version": SCHEMA_VERSION, "records": [], "clusters": []}
    try:
        data = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    return {
        "schema_version": SCHEMA_VERSION,
        "records": list(data.get("records") or []),
        "clusters": list(data.get("clusters") or []),
    }


def _write(data: dict) -> None:
    REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    REGISTRY_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def normalize(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("Carousel Intelligence payload must be an object")
    source = deepcopy(payload.get("source") or {})
    content_id = _text(payload.get("content_id") or source.get("content_id"))
    source["content_id"] = content_id
    slides = []
    for index, raw in enumerate(payload.get("slides") or []):
        if not isinstance(raw, dict):
            continue
        slides.append({
            "id": _text(raw.get("id") or f"slide:{index + 1}"),
            "index": int(raw.get("index") or index + 1),
            "path": _text(raw.get("path") or raw.get("url")),
            "description": _text(raw.get("description")),
            "visible_text": _text(raw.get("visible_text")),
        })
    analysis_in = payload.get("analysis") or {}
    analysis = {
        "hook": _block(analysis_in.get("hook")),
        "sequence": [_block(item, "observed") for item in (analysis_in.get("sequence") or [])],
        "payoff": _block(analysis_in.get("payoff")),
        "format": _block(analysis_in.get("format")),
        "context": _block(analysis_in.get("context")),
        "core_tension": _block(analysis_in.get("core_tension")),
        "strategy_cluster": _block(analysis_in.get("strategy_cluster")),
        "visual_patterns": [_block(item, "observed")
                            for item in (analysis_in.get("visual_patterns") or [])],
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "evidence_domain": "carousel",
        "content_id": content_id,
        "source": source,
        "slides": sorted(slides, key=lambda row: row["index"]),
        "analysis": analysis,
        "uncertainties": [_text(x) for x in (payload.get("uncertainties") or []) if _text(x)],
        "analyzer": deepcopy(payload.get("analyzer") or {}),
        "proposed_adaptation": deepcopy(payload.get("proposed_adaptation") or {}),
        "reel_cluster_pass_eligible": False,
    }


def validate(payload: dict, *, require_complete: bool = True) -> dict:
    record = normalize(payload)
    errors: list[str] = []
    warnings: list[str] = []
    if not record["content_id"]:
        errors.append("content_id is required")
    if not _text(record["source"].get("url")):
        errors.append("source.url is required")
    if len(record["slides"]) < 2:
        errors.append("a carousel requires at least two ordered slides")
    evidence_ids: set[str] = set()
    indexes: set[int] = set()
    for index, slide in enumerate(record["slides"]):
        if not slide["id"] or slide["id"] in evidence_ids:
            errors.append(f"slides[{index}] needs a unique id")
        evidence_ids.add(slide["id"])
        if slide["index"] in indexes:
            errors.append(f"slides[{index}] duplicates slide index {slide['index']}")
        indexes.add(slide["index"])
        if not slide["path"] and not slide["description"]:
            errors.append(f"slides[{index}] needs a path or description")

    def check(name: str, block: dict, observed_only: bool = False) -> None:
        if block["status"] not in STATUSES:
            errors.append(f"{name}.status is invalid")
        if block["confidence"] not in CONFIDENCE:
            errors.append(f"{name}.confidence is invalid")
        if block["status"] == "unknown":
            if block["value"]:
                errors.append(f"{name} cannot have a value when unknown")
            return
        if observed_only and block["status"] != "observed":
            errors.append(f"{name} must be observed or unknown")
        if not block["value"]:
            errors.append(f"{name}.value is required")
        if not block["evidence_ref_ids"]:
            errors.append(f"{name} needs slide evidence")
        missing = [ref for ref in block["evidence_ref_ids"] if ref not in evidence_ids]
        if missing:
            errors.append(f"{name} references missing slides: {', '.join(missing)}")

    for field in ("hook", "payoff", "format"):
        check(f"analysis.{field}", record["analysis"][field], observed_only=True)
    for field in ("context", "core_tension", "strategy_cluster"):
        check(f"analysis.{field}", record["analysis"][field])
    if not record["analysis"]["sequence"]:
        errors.append("analysis.sequence needs at least one observed beat")
    for index, block in enumerate(record["analysis"]["sequence"]):
        check(f"analysis.sequence[{index}]", block, observed_only=True)
    for index, block in enumerate(record["analysis"]["visual_patterns"]):
        check(f"analysis.visual_patterns[{index}]", block, observed_only=True)

    complete = not errors and all(record["analysis"][field]["status"] != "unknown"
                                  for field in ("hook", "payoff", "format", "strategy_cluster"))
    if require_complete:
        if not _text(record["analyzer"].get("provider")):
            errors.append("analyzer.provider is required")
        if not _text(record["analyzer"].get("model")):
            errors.append("analyzer.model is required")
        complete = complete and not errors
    if require_complete and not complete and not errors:
        errors.append("complete Carousel Intelligence requires Hook, sequence, Payoff, Format and Strategy Cluster")
    return {"valid": not errors, "complete": complete, "errors": errors,
            "warnings": warnings, "record": record}


def save(payload: dict, *, require_complete: bool = True) -> dict:
    verdict = validate(payload, require_complete=require_complete)
    if not verdict["valid"]:
        raise ValueError(json.dumps({"errors": verdict["errors"], "warnings": verdict["warnings"]},
                                    ensure_ascii=False))
    record = verdict["record"]
    record["status"] = "complete" if verdict["complete"] else "draft"
    record["updated_at"] = _now()
    data = _read()
    for index, row in enumerate(data["records"]):
        if str(row.get("content_id")) == str(record["content_id"]):
            record.setdefault("created_at", row.get("created_at") or _now())
            data["records"][index] = record
            break
    else:
        record["created_at"] = _now()
        data["records"].append(record)
    _write(data)
    return record


def records() -> list[dict]:
    return deepcopy(_read()["records"])


def clusters() -> list[dict]:
    """Return the independent Carousel Cluster taxonomy.

    Carousel clusters never inherit Reel cluster definitions. Older carousel records that already
    carry a cluster value are surfaced as evidence-derived carousel clusters so existing work is not
    orphaned during migration.
    """
    data = _read()
    by_id: dict[str, dict] = {}
    for raw in data.get("clusters") or []:
        if not isinstance(raw, dict) or not _text(raw.get("id")):
            continue
        cluster_id = _text(raw.get("id"))
        by_id[cluster_id] = deepcopy(raw)
        by_id[cluster_id]["id"] = cluster_id
    for record in data.get("records") or []:
        block = ((record.get("analysis") or {}).get("strategy_cluster") or {})
        cluster_id = _text(block.get("value")) if block.get("status") != "unknown" else ""
        if cluster_id and cluster_id not in by_id:
            by_id[cluster_id] = {
                "id": cluster_id,
                "label": cluster_id,
                "evidence_level": "EVIDENCE DERIVED",
                "original_pattern": "",
                "dna": {key: "" for key in DNA_FIELDS},
                "position_translation": "",
                "guardrail": "",
                "created_from_existing_evidence": True,
            }
    rows = list(by_id.values())
    rows.sort(key=lambda row: str(row.get("id") or ""))
    return rows


def _birth_closed() -> bool:
    """F19 (release4-1202): verticals mode = carousel verticals are a closed list (R-CLUSTER-BIRTH). Read as carousel_plan's own
    write point reads it (label_clusters._vt_mode); a missing module = not closed, as there."""
    try:
        from . import label_clusters as _LC
    except ImportError:
        try:
            import label_clusters as _LC
        except ImportError:
            return False
    return _LC._vt_mode() == "verticals"


def _registry_dup(payload: dict) -> dict:
    """F19: the duplicate check of Elle's carousel registry (carousel_plan.cc_dup_check_pure, state/carousel_clusters.json)."""
    try:
        from . import carousel_plan as _CP
    except ImportError:
        import carousel_plan as _CP
    dna = payload.get("dna") or {}
    cand = {"name": _text(payload.get("label")), "format": _text(payload.get("format")),
            "description": " ".join(x for x in [_text(payload.get("original_pattern")), _text(payload.get("position_translation"))]
                                    + [_text(dna.get(k)) for k in DNA_FIELDS] if x), "codes": []}
    return _CP.cc_dup_check_pure(cand, (_CP.load_registry() or {}).get("clusters") or {}, [])


def create_cluster(payload: dict) -> dict:
    """Create a Carousel Cluster in its own namespace (CC1, CC2, ...).
    F19 (release4-1202): this is the connector's marketing_carousel_cluster_save path, so it obeys the same gate as
    carousel_plan.auto_create_cluster: refused in verticals mode (a new carousel vertical is born only at the birth gate,
    core/carousel_labels; R-CLUSTER-BIRTH), and a duplicate of a cluster in Elle's registry returns that CC id, creating nothing."""
    if not isinstance(payload, dict):
        raise ValueError("carousel cluster must be an object")
    if _birth_closed():
        raise ValueError("carousel verticals are a closed list (R-CLUSTER-BIRTH): no new carousel cluster here; a new one is born"
                         " only when its pile passes the birth gate (core/carousel_labels)")
    dup = _registry_dup(payload)
    if dup.get("dup_of"):
        known = next((row for row in clusters() if _text(row.get("id")).upper() == dup["dup_of"]), None)
        return {"ok": True, "created": False, "duplicate_of": dup["dup_of"], "why": dup.get("why"),
                "cluster": deepcopy(known) if known else {"id": dup["dup_of"]}}
    data = _read()
    existing = {_text(row.get("id")) for row in clusters()}
    requested = _text(payload.get("id"))
    if requested:
        if not requested.replace("-", "").replace("_", "").isalnum():
            raise ValueError("invalid carousel cluster id")
        cluster_id = requested
    else:
        numbers = [int(value[2:]) for value in existing
                   if value.startswith("CC") and value[2:].isdigit()]
        cluster_id = f"CC{max(numbers, default=0) + 1}"
    if cluster_id in existing:
        raise ValueError("carousel cluster id already exists")
    cluster = {
        "id": cluster_id,
        "label": _text(payload.get("label")) or "New Carousel Cluster",
        "fit_grade": _text(payload.get("fit_grade")) or "PROPOSED CREATIVE CHOICE",
        "evidence_level": _text(payload.get("evidence_level")) or "UNSCORED",
        "original_pattern": _text(payload.get("original_pattern")),
        "dna": {key: _text((payload.get("dna") or {}).get(key)) for key in DNA_FIELDS},
        "position_translation": _text(payload.get("position_translation")),
        "guardrail": _text(payload.get("guardrail")),
        "created_at": _now(),
        "evidence_domain": "carousel",
    }
    data["clusters"].append(cluster)
    _write(data)
    return {"ok": True, "cluster": deepcopy(cluster)}


def update_cluster(cluster_id: str, patch: dict) -> dict:
    cluster_id = _text(cluster_id)
    if not cluster_id or not isinstance(patch, dict):
        raise ValueError("carousel cluster id and patch are required")
    data = _read()
    found = False
    for index, row in enumerate(data.get("clusters") or []):
        if _text(row.get("id")) != cluster_id:
            continue
        merged = deepcopy(row)
        for key in ("label", "fit_grade", "evidence_level", "original_pattern",
                    "position_translation", "guardrail"):
            if key in patch:
                merged[key] = _text(patch.get(key))
        if isinstance(patch.get("dna"), dict):
            merged["dna"] = {key: _text(patch["dna"].get(key)) for key in DNA_FIELDS}
        merged["id"] = cluster_id
        merged["evidence_domain"] = "carousel"
        merged["updated_at"] = _now()
        data["clusters"][index] = merged
        found = True
        break
    if not found:
        raise ValueError("carousel cluster not found")
    _write(data)
    return {"ok": True, "cluster": deepcopy(data["clusters"][index])}


def assign_carousel(content_id: str, cluster_id: str) -> dict:
    """Assign one saved carousel to one independent Carousel Cluster."""
    content_id, cluster_id = _text(content_id), _text(cluster_id)
    if cluster_id not in {_text(row.get("id")) for row in clusters()}:
        raise ValueError("carousel cluster not found")
    data = _read()
    for index, record in enumerate(data.get("records") or []):
        if _text(record.get("content_id")) != content_id:
            continue
        refs = [_text(slide.get("id")) for slide in (record.get("slides") or []) if _text(slide.get("id"))]
        record = deepcopy(record)
        record.setdefault("analysis", {})["strategy_cluster"] = {
            "value": cluster_id,
            "status": "inferred",
            "confidence": "high",
            "evidence_ref_ids": refs,
            "note": "Operator-approved Carousel Cluster assignment.",
        }
        record["updated_at"] = _now()
        data["records"][index] = record
        _write(data)
        return {"ok": True, "carousel": deepcopy(record)}
    raise ValueError("carousel not found")


def cluster_dataset() -> dict:
    rows = market_rows()
    groups: dict[str, list[dict]] = {}
    for row in rows:
        groups.setdefault(_text(row.get("normalized_cluster_id")), []).append(row)
    output = []
    for cluster in clusters():
        item = deepcopy(cluster)
        item["source_carousels"] = groups.get(_text(item.get("id")), [])
        item["carousel_count"] = len(item["source_carousels"])
        item["creator_count"] = len({row.get("creator") for row in item["source_carousels"]
                                     if row.get("creator")})
        output.append(item)
    return {
        "schema_version": CLUSTER_SCHEMA_VERSION,
        "evidence_domain": "carousel",
        "clusters": output,
        "carousels": rows,
        "unassigned_carousels": groups.get("", []),
        "coverage": {"cluster_count": len(output), "carousel_count": len(rows)},
    }


def market_rows() -> list[dict]:
    """Project carousel records into the Carousel side of Market Intelligence."""
    rows = []
    for record in records():
        source = record.get("source") or {}
        analysis = record.get("analysis") or {}
        cluster = analysis.get("strategy_cluster") or {}
        slides = sorted(record.get("slides") or [], key=lambda row: int(row.get("index") or 0))
        first = slides[0] if slides else {}
        rows.append({
            "content_id": record.get("content_id"), "content_type": "carousel",
            "url": source.get("url"),
            "creator": source.get("creator") or source.get("handle") or record.get("creator"),
            "handle": source.get("handle") or source.get("creator") or record.get("handle"),
            "post_date": source.get("post_date") or source.get("created_at") or source.get("posted_at"),
            "caption": source.get("caption"), "views": source.get("views"),
            "poster": first.get("path") or first.get("url"), "slides": slides,
            "slide_count": len(slides), "status": record.get("status") or "draft",
            "normalized_cluster_id": (cluster.get("value") if cluster.get("status") != "unknown" else ""),
            "normalized_cluster": cluster.get("value") if cluster.get("status") != "unknown" else "",
            "format": (analysis.get("format") or {}).get("value") or "carousel",
            "what_happens": " → ".join(str(x.get("value") or "") for x in
                                         (analysis.get("sequence") or []) if x.get("value")),
            "reel_cluster_pass_eligible": False,
        })
    return rows


def get(content_id: str) -> dict | None:
    return next((row for row in records() if str(row.get("content_id")) == str(content_id)), None)


def ingredient_bank(cluster_id: str) -> dict:
    """Return carousel-only, source-linked ingredients for one Strategy Cluster."""
    buckets = {key: [] for key in
               ("hooks", "sequence_beats", "payoffs", "formats", "contexts",
                "core_tensions", "visual_patterns")}
    sources = []
    for record in records():
        analysis = record.get("analysis") or {}
        cluster = analysis.get("strategy_cluster") or {}
        if record.get("status") != "complete" or _text(cluster.get("value")) != str(cluster_id):
            continue
        source_id = record.get("content_id")
        sources.append(source_id)

        def add(bucket: str, block: dict) -> None:
            if not block or block.get("status") == "unknown" or not _text(block.get("value")):
                return
            buckets[bucket].append({
                "value": _text(block.get("value")), "source_carousel_id": source_id,
                "status": block.get("status"), "confidence": block.get("confidence"),
                "evidence_ref_ids": list(block.get("evidence_ref_ids") or []),
            })

        add("hooks", analysis.get("hook"))
        add("payoffs", analysis.get("payoff"))
        add("formats", analysis.get("format"))
        add("contexts", analysis.get("context"))
        add("core_tensions", analysis.get("core_tension"))
        for block in analysis.get("sequence") or []:
            add("sequence_beats", block)
        for block in analysis.get("visual_patterns") or []:
            add("visual_patterns", block)
    return {
        "schema_version": "carousel-ingredient-bank.v1",
        "evidence_domain": "carousel", "strategy_cluster_id": str(cluster_id),
        "source_carousel_ids": sources, "ingredients": buckets,
        "reel_cluster_pass_eligible": False,
    }


def validate_execution_concept(card: dict) -> dict:
    dna = card.get("dna") or {}
    missing = [field for field in DNA_FIELDS if not _text(dna.get(field))]
    for field in ("id", "story", "strategy_cluster", "brand_fit", "position_proof",
                  "icp_desire", "production_requirements"):
        if not card.get(field):
            missing.append(field)
    if not (card.get("source_ingredients") or card.get("original_material")):
        missing.append("source_ingredients_or_original_material")
    if _text(card.get("format")).lower() not in {"carousel", "static_carousel", "image_carousel"}:
        missing.append("carousel_format")
    return {"valid": not missing, "missing": sorted(set(missing)),
            "evidence_domain": "carousel", "reel_cluster_pass_eligible": False}


def build_slide_storyboard(card: dict, *, slide_count: int | None = None) -> dict:
    """Compile one validated carousel EC into the guide's slide map (cover, context, escalation, pattern break,
    payoff, optional CTA) without generating images. 4-6 slides; 7-10 only with card.additional_slides (no filler)."""
    verdict = validate_execution_concept(card)
    if not verdict["valid"]:
        raise ValueError(json.dumps(verdict, ensure_ascii=False))
    dna = {**(card.get("dna") or {}), "cta": _text(card.get("cta"))}
    slide_count = int(slide_count or (6 if dna["cta"] else 5))
    if slide_count < 4 or slide_count > 10:
        raise ValueError("slide_count must be between 4 and 10 (guide: 4-6 strong images)")
    extras = [row for row in (card.get("additional_slides") or []) if _text(row.get("content") if isinstance(row, dict) else row)]
    if slide_count == 6 and not dna["cta"] and not extras:
        raise ValueError("slide 6 is the optional CTA: give card.cta or use 5 slides (no filler)")
    base = 6 if dna["cta"] else 5
    if slide_count > base and len(extras) < slide_count - base:
        raise ValueError(f"{slide_count} slides need {slide_count - base} card.additional_slides (each must add story, "
                         "visual information or character proof)")
    plan = list(SLIDE_MAPS[min(slide_count, base)])
    canonical = [(role, " / ".join(_text(dna.get(f)) for f in fields if _text(dna.get(f))), fields) for role, fields in plan]
    if slide_count > base:
        at = [r for r, _, _ in canonical].index("payoff")
        canonical[at:at] = [(_text(row.get("role") if isinstance(row, dict) else "") or "escalation",
                             _text(row.get("content") if isinstance(row, dict) else row), ("additional",))
                            for row in extras[:slide_count - base]]
    visual = card.get("visual_directions") or {}
    slides = [{
        "n": index + 1, "role": role, "content": content, "dna_fields": list(fields),
        "visual_direction": _text(visual.get(role) or next((visual.get(f) for f in fields if visual.get(f)), "")),
        "continuity": _text(card.get("continuity")),
    } for index, (role, content, fields) in enumerate(canonical)]
    raw = json.dumps({"card": card.get("id"), "slides": slides}, sort_keys=True, ensure_ascii=False)
    return {
        "schema_version": "carousel-storyboard.v1", "evidence_domain": "carousel",
        "id": f"CSB-{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:12]}",
        "execution_concept_id": card.get("id"), "strategy_cluster": card.get("strategy_cluster"),
        "slides": slides, "reel_cluster_pass_eligible": False,
    }


def _reference_contract(asset_ids: dict) -> str:
    ownership = {
        "identity": "face, hair, skin, and approved permanent identity traits only",
        "body": "body proportions only",
        "outfit": "garment design, fit, coverage, color, and accessories only",
        "setting": "background, objects, and environmental lighting only",
        "pose": "pose, framing, and camera relationship only",
        "composition": "layout, framing, and camera relationship only",
        "style": "palette, texture, and visual medium only",
    }
    lines = []
    for role, ids in asset_ids.items():
        if not ids:
            continue
        lines.append(f"- {role}: {', '.join(str(value) for value in ids)}; controls "
                     f"{ownership.get(role, role + ' only')}")
    return "\n".join(lines) or "- No visual reference supplied; do not infer a character identity."


def _slide_prompt(slide: dict, *, total: int, asset_ids: dict, cfg: dict) -> tuple[str, str]:
    """Create a GPT Image artifact spec while keeping API settings outside the prompt."""
    mode = _text(cfg.get("text_mode") or "postproduction_overlay").lower()
    if mode not in TEXT_MODES:
        raise ValueError("text_mode must be render_in_image, postproduction_overlay, preserve_source_text, or none")
    copy = _text(slide.get("display_text") or slide.get("content"))
    if mode == "render_in_image":
        text_contract = ("Render this exact text once, verbatim, with no extra characters:\n"
                         f'"{copy}"\nUse readable typography, clean kerning, and strong mobile contrast.')
        overlay_text = ""
    elif mode == "postproduction_overlay":
        text_contract = ("Do not render text, letters, logos, or watermarks. Reserve a clean, uncluttered "
                         "text-safe area for the postproduction overlay described below.")
        overlay_text = copy
    elif mode == "preserve_source_text":
        text_contract = ("Preserve the supplied source slide text exactly. Do not rewrite, translate, "
                         "move, duplicate, or add text.")
        overlay_text = ""
    else:
        text_contract = "Do not render text, letters, logos, captions, or watermarks."
        overlay_text = ""
    carousel_mode = _text(cfg.get("carousel_mode")).lower()
    if carousel_mode == "direct":
        mode_contract = ("\n\nMODE: DIRECT REPLACEMENT\nReplace the person on the source slide (pose reference) entirely with the "
                         "identity reference. Recreate the source scene, pose and outfit exactly; no blending of features.")
    elif carousel_mode == "full_ref":
        mode_contract = ("\n\nMODE: FULL REFERENCE\nCopy only the source slide's body pose, head angle, hands, framing, crop and "
                         "camera from the pose reference - not its person, clothes or room. Dress her exactly as the outfit "
                         "reference and place her in the setting reference.")
    else:
        mode_contract = ""
    canvas = _text(cfg.get("canvas") or cfg.get("aspect_ratio") or "portrait Instagram carousel canvas")
    visual_system = _text(cfg.get("visual_system") or
                          "consistent subject identity, palette, spacing, lighting language, and text-safe margins")
    prompt = f"""DELIVERABLE
Create one finished {canvas} slide: slide {slide['n']} of {total}, serving the {slide['role']} role.

CONTENT INTENT
{_text(slide.get('content'))}

COMPOSITION AND HIERARCHY
{_text(slide.get('visual_direction')) or 'Make the intended beat immediately readable on a phone screen.'}

REFERENCE ROLES
{_reference_contract(asset_ids)}
Each reference controls only its declared role. Do not inherit unrelated identity, clothing, setting, or style.{mode_contract}

CONTINUITY LOCK
Across the carousel, preserve {visual_system}.
{_text(slide.get('continuity')) or 'Keep the approved carousel visual system unchanged.'}

TEXT CONTRACT
{text_contract}

IMAGE CONSTRAINTS
Use polished spacing and a clear focal hierarchy. Keep the result readable at mobile size. Avoid decorative
clutter, generic stock-photo treatment, blended identities, malformed anatomy, and unrequested objects.
Change only what this slide specification requests."""
    return prompt, overlay_text


def build_image_pack(storyboard: dict, asset_plan: dict, *, settings: dict | None = None) -> dict:
    """Compile a reviewable image-generation pack; this function makes no provider call."""
    if storyboard.get("schema_version") != "carousel-storyboard.v1" or not storyboard.get("slides"):
        raise ValueError("a carousel-storyboard.v1 with slides is required")
    if (asset_plan or {}).get("status") != "ready":
        raise ValueError("the model look asset plan must be ready before image-pack compilation")
    resolved = asset_plan.get("resolved") or {}
    asset_ids = {role: [row.get("id") for row in rows] for role, rows in resolved.items()}
    cfg = {
        "dimensions": "operator_confirm_before_generation",
        "aspect_ratio": "3:4",
        "provider": "operator_selected",
        "text_mode": "postproduction_overlay",
        "prompt_profile": "gpt-image-official-2026-09-19-v1",
        "model_policy": "operator_default_gpt_image_2_5_sunburst_via_kie",
    }
    cfg.update(settings or {})
    mode = _text(cfg.get("carousel_mode")).lower()
    if mode and mode not in CAROUSEL_MODES:
        raise ValueError("carousel_mode must be direct or full_ref")
    if mode and not asset_ids.get("pose"):
        raise ValueError(f"carousel_mode {mode} needs the source slides as pose references")
    if mode == "full_ref" and not (asset_ids.get("outfit") and asset_ids.get("setting")):
        raise ValueError("full_ref needs an outfit and a setting reference (look / world lock); never invented")
    jobs = []
    total = len(storyboard["slides"])
    for slide in storyboard["slides"]:
        prompt, overlay_text = _slide_prompt(slide, total=total, asset_ids=asset_ids, cfg=cfg)
        jobs.append({
            "slide": slide["n"], "role": slide["role"], "copy": slide["content"],
            "prompt": prompt, "overlay_text": overlay_text, "asset_ids": asset_ids,
            "qa_contract": [
                "required copy is exact and legible or preserved for the declared overlay mode",
                "reference identity and role-owned details remain intact",
                "only the requested slide content changed",
                "cross-slide visual continuity remains consistent",
                "composition is readable at mobile size",
            ],
        })
    return {
        "schema_version": PACK_VERSION, "evidence_domain": "carousel",
        "storyboard_id": storyboard.get("id"),
        "execution_concept_id": storyboard.get("execution_concept_id"),
        "jobs": jobs, "settings": cfg, "status": "ready_for_plan_review",
        "reel_cluster_pass_eligible": False,
    }


def measurement_boundary() -> dict:
    return {
        "evidence_domain": "carousel", "reel_cluster_pass_eligible": False,
        "permitted_rollups": ["carousel_slide", "carousel_ec", "carousel_cluster_format"],
        "prohibited_rollups": ["reel_rv", "reel_ec", "reel_cluster_pass"],
    }
