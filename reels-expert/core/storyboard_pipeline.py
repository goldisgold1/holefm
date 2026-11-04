"""Eight-panel storyboard planning and provider handoff contracts.

This module prepares reviewable artifacts and never calls a paid provider.  It
preserves the operator's two-identity-picture + eight-source-frame workflow,
while keeping WAN/Seedance selection behind the production-route audit.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import threading
import time
from copy import deepcopy
from pathlib import Path
from typing import Any

try:
    from . import reel_intelligence as RI
    from . import config_loader as C
    from . import cost as COST
except ImportError:
    import reel_intelligence as RI
    import config_loader as C
    import cost as COST


ROOT = Path(__file__).resolve().parent.parent
PACKAGES_PATH = ROOT / "state" / "storyboard_packages.json"
PANEL_COUNT = 8
DNA_FIELDS = RI.DNA_FIELDS
ENGINES = {"unassigned", "seedance", "wan3"}
SEEDANCE_HEADER = (
    "Image 1 is the storyboard to follow. Images 2 and 3 are two views of the same model and define "
    "her identity, face, hair, and body. Use both identity references consistently in every frame. "
    "Follow Image 1's shots, actions, framing, scene order, and pacing."
)
STORYBOARD_STYLE = "amateurish, casual snapshot with smartphone, low contrast and raw look"
_lock = threading.RLock()


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _text(value: Any) -> str:
    return " ".join(str(value or "").strip().split())


def validate_wan_single_take_prompt(prompt: str, *, reference_video: bool = False,
                                    opening_frame: bool = False) -> dict:
    """Reject prompt shapes that previously turned a continuous WAN take into storyboard cuts."""
    text = _text(prompt)
    lower = text.lower()
    errors: list[str] = []
    if not lower.startswith("generate single shot."):
        errors.append('prompt must start with "Generate single shot."')
    for label in ("image 1", "image 2"):
        if label not in lower:
            errors.append(f"prompt must map {label.title()}")
    if opening_frame and "image 3" not in lower:
        errors.append("image-only single-take prompt must map Image 3 as the clean opening frame")
    if reference_video and "video 1" not in lower:
        errors.append("reference-video single-take prompt must map Video 1")
    if not any(term in lower for term in ("one continuous", "one uninterrupted", "continuous real-time")):
        errors.append("prompt must state one continuous or uninterrupted real-time performance")
    if not any(term in lower for term in ("fixed camera", "camera remains fixed", "camera is locked",
                                          "camera remains locked", "stationary phone")):
        errors.append("prompt must lock the camera or stationary phone")
    if "no cuts" not in lower and "no cut" not in lower:
        errors.append("prompt must explicitly exclude cuts")
    forbidden = {
        r"\bpanel\s*\d+": "panel-number instructions",
        r"\bshot\s*\d+": "numbered shot instructions",
        r"\bfollow (?:the )?storyboard": "storyboard-following instructions",
        r"\bstoryboard panels?\b": "storyboard-panel instructions",
        r"\b\d+(?:\.\d+)?\s*(?:s|seconds?)?\s*[-–]\s*\d+(?:\.\d+)?\s*(?:s|seconds?)\b":
            "timestamped shot beats",
    }
    for pattern, label in forbidden.items():
        if re.search(pattern, lower):
            errors.append(f"single-take prompt cannot contain {label}")
    return {"valid": not errors, "errors": errors, "prompt": text}


def validate_wan_multi_shot_prompt(prompt: str) -> dict:
    """Require an explicit multi-shot contract before sending a storyboard grid to WAN."""
    text = _text(prompt)
    lower = text.lower()
    errors: list[str] = []
    if not lower.startswith("generate multi-shot video."):
        errors.append('multi-shot prompt must start with "Generate multi-shot video."')
    for label in ("image 1", "image 2", "image 3"):
        if label not in lower:
            errors.append(f"multi-shot prompt must map {label.title()}")
    if not re.search(r"\bshot\s*1\b", lower):
        errors.append("multi-shot prompt must contain numbered shots")
    if not re.search(r"\b\d+(?:\.\d+)?\s*(?:s|seconds?)?\s*[-–]\s*\d+(?:\.\d+)?\s*(?:s|seconds?)\b", lower):
        errors.append("multi-shot prompt must contain shot timestamps")
    if any(term in lower for term in ("generate single shot", "one uninterrupted take",
                                       "one continuous take")):
        errors.append("multi-shot prompt cannot request a single uninterrupted take")
    return {"valid": not errors, "errors": errors, "prompt": text}


def _read() -> dict:
    try:
        data = json.loads(PACKAGES_PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("schema_version", "storyboard-package-store.v1")
    data.setdefault("packages", [])
    return data


def _write(data: dict) -> None:
    PACKAGES_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PACKAGES_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(PACKAGES_PATH)


def _digest(package: dict) -> str:
    clean = {key: value for key, value in package.items()
             if key not in {"digest", "updated_at", "approval"}}
    raw = json.dumps(clean, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def select_eight_frames(frames: list[dict]) -> list[dict]:
    """Select exactly eight ordered frames while retaining source evidence IDs."""
    rows = [deepcopy(row) for row in frames if isinstance(row, dict) and row.get("id")]
    rows.sort(key=lambda row: (float(row.get("timestamp_seconds") or 0), str(row.get("id"))))
    if len(rows) < PANEL_COUNT:
        raise ValueError(f"storyboard preparation requires at least {PANEL_COUNT} source frames")
    if len(rows) == PANEL_COUNT:
        return rows
    indexes = [round(index * (len(rows) - 1) / (PANEL_COUNT - 1)) for index in range(PANEL_COUNT)]
    return [rows[index] for index in indexes]


def _dialogue_at(record: dict, timestamp: float) -> tuple[str, list[str]]:
    texts, refs = [], []
    for segment in (record.get("transcript") or {}).get("segments") or []:
        start = float(segment.get("start_seconds") or 0)
        end = float(segment.get("end_seconds") or start)
        if start - 0.75 <= timestamp <= end + 0.75 and _text(segment.get("text")):
            texts.append(_text(segment["text"]))
            refs.append(_text(segment.get("id")))
    return " ".join(texts), [ref for ref in refs if ref]


def _identity_refs(values: list[Any]) -> list[dict]:
    refs = []
    for index, raw in enumerate(values or []):
        if isinstance(raw, dict):
            url = _text(raw.get("url") or raw.get("path"))
            ref_id = _text(raw.get("id") or f"identity:{index+1}")
        else:
            url = _text(raw)
            ref_id = f"identity:{index+1}"
        if url:
            refs.append({"id": ref_id, "url": url, "role": "identity"})
    if len(refs) != 2:
        raise ValueError("storyboard image preparation requires exactly two identity pictures")
    if refs[0]["url"] == refs[1]["url"]:
        raise ValueError("the two identity pictures must be distinct")
    return refs


def _visual_ref(value: Any, *, role: str) -> dict:
    if isinstance(value, dict):
        url = _text(value.get("url") or value.get("path"))
        asset_hash = _text(value.get("sha256") or value.get("asset_sha256"))
        status = _text(value.get("status"))
        source_frame_id = _text(value.get("source_frame_id"))
    else:
        url, asset_hash, status, source_frame_id = _text(value), "", "", ""
    return {"role": role, "url": url, "asset_sha256": asset_hash,
            "status": status, "source_frame_id": source_frame_id}


def build_source_package(content_id: str, execution_card: dict, identity_refs: list[Any],
                         *, panel_overrides: list[dict] | None = None,
                         engine: str = "unassigned", duration_seconds: int | None = None,
                         outfit_reference: Any = None,
                         background_reference: Any = None) -> dict:
    """Build an eight-panel package from a complete Reel Intelligence record."""
    record = RI.get(content_id)
    if not record:
        raise ValueError(f"no Reel Intelligence record for {content_id}")
    intelligence = RI.validate(record)
    if not intelligence["valid"] or not intelligence["complete"]:
        raise ValueError("source Reel Intelligence must be complete before storyboard preparation")
    dna = execution_card.get("dna") or execution_card.get("reel_dna") or {}
    missing_dna = [field for field in DNA_FIELDS if not _text(dna.get(field))]
    if missing_dna:
        raise ValueError("Execution Concept is missing: " + ", ".join(missing_dna))
    selected = select_eight_frames(record.get("frames") or [])
    object_locks = []
    source_frames = {str(row.get("id")): row for row in record.get("frames") or []}
    raw_objects = execution_card.get("source_object_locks") or []
    if execution_card.get("prop_lock") and not raw_objects:
        raise ValueError("prop_lock needs a visually confirmed source_object_locks frame")
    for index, item in enumerate(raw_objects, 1):
        frame_id = _text(item.get("source_frame_id"))
        frame = source_frames.get(frame_id)
        panels_for_object = item.get("panel_indices") or []
        if (not frame or not _text(frame.get("path")) or
                not _text(item.get("name")) or not _text(item.get("holder")) or
                item.get("review_status") != "visually_confirmed" or
                not panels_for_object or any(not isinstance(n, int) or n < 1 or n > PANEL_COUNT
                                             for n in panels_for_object)):
            raise ValueError("source object needs a visually confirmed video frame, holder, and panel indices")
        object_locks.append({
            "name": _text(item["name"]), "holder": _text(item["holder"]),
            "source_frame_id": frame_id, "panel_indices": panels_for_object,
            "review_status": "visually_confirmed",
            "reference": {**_visual_ref(frame["path"], role=f"source_object_{index:02d}"),
                          "source_frame_id": frame_id},
        })
    overrides = {int(row.get("index")): row for row in (panel_overrides or [])
                 if isinstance(row, dict) and str(row.get("index") or "").isdigit()}
    duration = int(duration_seconds or record.get("source", {}).get("duration_seconds") or 8)
    duration = max(4, min(duration, 15))
    panels = []
    for index, frame in enumerate(selected, 1):
        override = overrides.get(index, {})
        timestamp = float(frame.get("timestamp_seconds") or 0)
        dialogue, transcript_refs = _dialogue_at(record, timestamp)
        panels.append({
            "index": index,
            "source_frame_id": frame["id"],
            "timestamp_seconds": timestamp,
            "frame_path": _text(frame.get("path")),
            "scene_id": _text(frame.get("scene_id")),
            "composition": _text(override.get("composition") or frame.get("description")),
            "action": _text(override.get("action")),
            "acting": _text(override.get("acting")),
            "camera": _text(override.get("camera")),
            "dialogue_or_audio": _text(override.get("dialogue_or_audio") or dialogue),
            "source_evidence_ref_ids": [frame["id"], *transcript_refs],
        })
    engine = _text(engine or "unassigned").lower()
    if engine not in ENGINES:
        raise ValueError(f"unsupported storyboard engine: {engine}")
    analysis_body = json.dumps({
        "what_happens": record["analysis"]["what_happens"],
        "dna": record["analysis"]["dna"],
        "format": record["analysis"]["format"],
        "mechanism": record["analysis"]["mechanism"],
        "panels": panels,
        "source_object_locks": [{key: value for key, value in row.items() if key != "reference"}
                                for row in object_locks],
    }, ensure_ascii=False, separators=(",", ":"))
    package = {
        "schema_version": "storyboard-package.v1",
        "id": _text(execution_card.get("storyboard_package_id") or
                    f"SB-{_text(execution_card.get('id') or content_id).replace(':', '-')}"),
        "kind": "source_copy",
        "source_reel_id": content_id,
        "execution_concept_id": _text(execution_card.get("id")),
        "engine": engine,
        "route_status": "engine_selection_required" if engine == "unassigned" else "operator_selected",
        "identity_references": _identity_refs(identity_refs),
        "source_frame_references": [
            {**_visual_ref(frame.get("path"), role=f"source_panel_{index:02d}"),
             "source_frame_id": frame["id"]}
            for index, frame in enumerate(selected, 1)
        ],
        "source_object_locks": object_locks,
        "outfit_reference": _visual_ref(outfit_reference, role="approved_outfit"),
        "background_reference": _visual_ref(background_reference, role="approved_background"),
        "panels": panels,
        "analysis_body": analysis_body,
        "storyboard_image_prompt": (
            analysis_body +
            f' + Recreate a Story Board in "{PANEL_COUNT}" scenes, with 1 picture by scene. '
            "Use the references pictures to create the storyboard with the same facial features body "
            f"shape of this girl. The pictures looks {STORYBOARD_STYLE}" +
            " Preserve these observed source objects and their hand ownership in the listed panels: " +
            json.dumps([{key: value for key, value in row.items() if key != "reference"}
                        for row in object_locks], ensure_ascii=False)
        ),
        "continuity_locks": [
            "same approved identity in all panels", "same body proportions in all panels",
            "outfit continuity follows the approved Execution Concept", "setting and prop ownership stay coherent",
            "visually confirmed source objects remain with the same holder through their listed panels",
            "lighting direction stays coherent within each scene", "dialogue ownership and audio timing stay fixed",
        ],
        "storyboard_image_settings": {
            "provider": "wavespeed", "model": C.model("gpt_image_edit"),
            "aspect_ratio": "16:9", "resolution": "2k", "quality": "medium",
            "output_format": "png",
            "panel_composition": "vertical_9:16_reel_frames",
        },
        "output": {
            "duration_seconds": duration, "aspect_ratio": "9:16", "resolution": "720p",
            "generate_audio": True,
        },
        "storyboard_image": {"url": "", "qa_status": "pending", "qa_record": {}},
        "created_at": _now(), "updated_at": _now(),
    }
    package["digest"] = _digest(package)
    return package


def build_creative_package(execution_card: dict, identity_refs: list[Any], panels: list[dict],
                           *, engine: str = "unassigned",
                           duration_seconds: int | None = None) -> dict:
    """Build an eight-panel package for a new concept with no source Reel.

    The returned ``storyboard_image_prompt`` is the image-generation artifact. ``analysis_body`` is
    the JSON authoring artifact later embedded in the selected video model's prompt. This function
    prepares and validates text only; it makes no paid image or video call.
    """
    card = deepcopy(execution_card or {})
    dna = card.get("dna") or card.get("reel_dna") or {}
    missing_dna = [field for field in DNA_FIELDS if not _text(dna.get(field))]
    if missing_dna:
        raise ValueError("Execution Concept is missing: " + ", ".join(missing_dna))
    engine = _text(engine or "unassigned").lower()
    if engine not in ENGINES:
        raise ValueError(f"unsupported storyboard engine: {engine}")
    raw_panels = [deepcopy(row) for row in (panels or []) if isinstance(row, dict)]
    if len(raw_panels) != PANEL_COUNT:
        raise ValueError(f"creative storyboard requires exactly {PANEL_COUNT} panels")
    concept_id = _text(card.get("id") or "creative-concept")
    normalized_panels = []
    for index, raw in enumerate(raw_panels, 1):
        normalized_panels.append({
            "index": index,
            "source_frame_id": f"proposal:{concept_id}:panel:{index}",
            "timestamp_seconds": float(raw.get("timestamp_seconds") or 0),
            "time": _text(raw.get("time") or raw.get("time_range")),
            "frame_path": "", "scene_id": _text(raw.get("scene_id") or f"scene:{index}"),
            "composition": _text(raw.get("composition")),
            "action": _text(raw.get("action")),
            "acting": _text(raw.get("acting")),
            "camera": _text(raw.get("camera")),
            "dialogue_or_audio": _text(raw.get("dialogue_or_audio")),
            "source_evidence_ref_ids": [f"proposal:{concept_id}"],
            "provenance": "proposed_creative",
        })
    missing = [f"panel {row['index']} is missing {field}"
               for row in normalized_panels
               for field in ("composition", "action", "acting", "camera")
               if not _text(row.get(field))]
    if missing:
        raise ValueError("; ".join(missing))
    duration = int(duration_seconds or card.get("duration_seconds") or 8)
    duration = max(4, min(duration, 30 if engine == "wan3" else 15))
    identities = _identity_refs(identity_refs)
    continuity = list(card.get("continuity_locks") or [
        "same approved identity and body proportions in every panel",
        "approved outfit remains consistent unless a panel explicitly changes it",
        "setting, prop ownership, screen direction, and lighting remain coherent",
        "dialogue ownership and listener mouth movement remain unambiguous",
    ])
    authoring = {
        "strategy_cluster": card.get("strategy_cluster") or {},
        "execution_concept": {"id": concept_id, "dna": dna},
        "premise": _text(card.get("premise") or dna.get("situation")),
        "payoff": _text(card.get("payoff") or dna.get("payoff")),
        "assets": [
            {"label": "Image 1", "role": "storyboard", "controls": "shot order and composition"},
            {"label": "Image 2", "role": "identity", "controls": "primary face, hair, skin and body"},
            {"label": "Image 3", "role": "identity", "controls": "alternate view of the same model"},
        ],
        "shots": [{
            "panel": row["index"], "time": row["time"], "composition": row["composition"],
            "action": row["action"], "acting": row["acting"], "camera": row["camera"],
            "dialogue_or_audio": row["dialogue_or_audio"],
        } for row in normalized_panels],
        "continuity_locks": continuity,
        "negative_prompt": _text(card.get("negative_prompt")),
        "output": {"duration_seconds": duration, "aspect_ratio": "9:16", "resolution": "720p",
                   "audio_plan": _text(card.get("audio_plan") or "provider generated audio")},
    }
    analysis_body = json.dumps(authoring, ensure_ascii=False, separators=(",", ":"))
    package = {
        "schema_version": "storyboard-package.v1",
        "id": _text(card.get("storyboard_package_id") or f"SB-{concept_id.replace(':', '-')}") ,
        "kind": "original_creative", "source_reel_id": None,
        "execution_concept_id": concept_id, "engine": engine,
        "route_status": "engine_selection_required" if engine == "unassigned" else "operator_selected",
        "identity_references": identities, "panels": normalized_panels,
        "analysis_body": analysis_body,
        "storyboard_image_prompt": (
            analysis_body +
            f' + Create a storyboard in exactly "{PANEL_COUNT}" panels, one picture per numbered panel. '
            "Identity Images 1 and 2 show the same selected model; reproduce her exact face, hair, skin, "
            "body proportions, and approved wardrobe in every panel. "
            f"Every picture looks {STORYBOARD_STYLE}. Do not add captions, labels, borders, or text inside panels."
        ),
        "continuity_locks": continuity,
        "storyboard_image_settings": {
            "provider": "wavespeed", "model": C.model("gpt_image_edit"),
            "aspect_ratio": "16:9", "resolution": "2k", "quality": "medium",
            "output_format": "png",
            "panel_composition": "vertical_9:16_reel_frames",
        },
        "output": {"duration_seconds": duration, "aspect_ratio": "9:16", "resolution": "720p",
                   "generate_audio": True},
        "storyboard_image": {"url": "", "qa_status": "pending", "qa_record": {}},
        "created_at": _now(), "updated_at": _now(),
    }
    package["digest"] = _digest(package)
    return package


def validate_package(package: dict, *, for_handoff: bool = False) -> dict:
    errors, warnings = [], []
    if package.get("schema_version") != "storyboard-package.v1":
        errors.append("schema_version must be storyboard-package.v1")
    engine = _text(package.get("engine") or "unassigned").lower()
    if engine not in ENGINES:
        errors.append("engine must be unassigned, seedance, or wan3")
    panels = package.get("panels") or []
    if len(panels) != PANEL_COUNT:
        errors.append(f"exactly {PANEL_COUNT} panels are required")
    indexes = [row.get("index") for row in panels if isinstance(row, dict)]
    if indexes != list(range(1, PANEL_COUNT + 1)):
        errors.append("panel indexes must be 1 through 8 in order")
    frame_ids = [row.get("source_frame_id") for row in panels if isinstance(row, dict)]
    if len(frame_ids) != len(set(frame_ids)):
        errors.append("source frame IDs must be unique")
    for row in panels:
        if not isinstance(row, dict):
            errors.append("every panel must be an object")
            continue
        for field in ("source_frame_id", "composition", "action", "acting", "camera"):
            if not _text(row.get(field)):
                errors.append(f"panel {row.get('index')} is missing {field}")
        if not row.get("source_evidence_ref_ids"):
            errors.append(f"panel {row.get('index')} needs source evidence IDs")
    identities = package.get("identity_references") or []
    if len(identities) != 2 or len({_text(row.get("url")) for row in identities}) != 2:
        errors.append("exactly two distinct identity references are required")
    if package.get("kind") == "source_copy":
        for row in package.get("source_object_locks") or []:
            ref = row.get("reference") or {}
            if (not _text(row.get("name")) or not _text(row.get("holder")) or
                    row.get("review_status") != "visually_confirmed" or
                    not row.get("panel_indices") or
                    ref.get("source_frame_id") != row.get("source_frame_id") or
                    not _text(ref.get("url"))):
                errors.append("source object needs a visually confirmed frame reference and holder")
    if not _text(package.get("analysis_body")):
        errors.append("modified analysis_body is required")
    if not _text(package.get("storyboard_image_prompt")):
        errors.append("storyboard image prompt is required")
    if _text(package.get("kind")).lower() == "source_adaptation":
        environment = package.get("environment_reference") or {}
        for field in ("mode", "target_asset_path", "status"):
            if not environment.get(field):
                errors.append(f"source adaptation needs environment_reference.{field}")
        environment_status = _text(environment.get("status")).lower()
        if environment_status not in {"approved", "selected"}:
            warnings.append("resolve and QA the source-matching environment before storyboard generation")
            if for_handoff:
                errors.append("source-matching environment must be approved before provider handoff")
    if engine == "unassigned":
        warnings.append("select WAN or Seedance for this Reel before provider handoff")
    image = package.get("storyboard_image") or {}
    candidate_plan = package.get("storyboard_candidate_plan")
    if candidate_plan and for_handoff:
        selected_id = _text(image.get("candidate_id"))
        selected = next((row for row in package.get("storyboard_candidates") or []
                         if row.get("id") == selected_id), None)
        if not selected or selected.get("qa_status") != "passed" or \
                _text(selected.get("url")) != _text(image.get("url")):
            errors.append("storyboard handoff must use the selected QA-passed candidate")
    if for_handoff:
        if engine == "unassigned":
            errors.append("operator must select WAN or Seedance before handoff")
        if not _text(image.get("url")):
            errors.append("approved storyboard image URL is required")
        if _text(image.get("qa_status")).lower() != "approved":
            errors.append("storyboard image QA must be approved")
    return {"valid": not errors, "errors": errors, "warnings": warnings,
            "status": "ready" if not errors and not warnings else
                      "review_required" if not errors else "invalid"}


def plan_storyboard_image_candidates(package: dict, *, unit_cost_usd: float,
                                     candidate_count: int = 3,
                                     allow_final_attempt: bool = False) -> dict:
    """Prepare exact image requests and a spend ceiling; never submit them.

    Three primary requests are independent and may run concurrently after the
    operator approves this exact plan. A fourth request is conditional: it may
    run only if all three primary candidates fail QA and it was approved here.
    ``candidate_count=1`` preserves the earlier single-image workflow.
    """
    verdict = validate_package(package)
    if not verdict["valid"]:
        raise ValueError("invalid storyboard package: " + "; ".join(verdict["errors"]))
    if _text(package.get("kind")).lower() == "source_adaptation" and \
            _text((package.get("environment_reference") or {}).get("status")).lower() \
            not in {"approved", "selected"}:
        raise ValueError("source-matching environment must be approved before storyboard images")
    if candidate_count not in {1, 3}:
        raise ValueError("candidate_count must be 1 or 3")
    cost = float(unit_cost_usd)
    if not math.isfinite(cost) or cost <= 0:
        raise ValueError("unit_cost_usd must be a positive finite provider price")
    if package.get("storyboard_candidate_plan"):
        raise ValueError("storyboard package already has a candidate plan")
    package_digest = _digest(package)
    settings = deepcopy(package["storyboard_image_settings"])
    references = [
        _visual_ref(row, role=f"identity_{index:02d}")
        for index, row in enumerate(package["identity_references"], 1)
    ]
    if package.get("kind") == "source_copy":
        source_refs = package.get("source_frame_references") or []
        if len(source_refs) != PANEL_COUNT:
            raise ValueError("new source-copy storyboard plan needs all eight source frames")
        references.extend(_visual_ref(row, role=f"source_panel_{index:02d}")
                          for index, row in enumerate(source_refs, 1))
        for key, role in (("outfit_reference", "approved_outfit"),
                          ("background_reference", "approved_background")):
            approved_ref = _visual_ref(package.get(key), role=role)
            if approved_ref["status"].lower() not in {"approved", "qa_passed", "selected"}:
                raise ValueError(f"{role} needs an approved or QA-passed asset status")
            references.append(approved_ref)
        for index, item in enumerate(package.get("source_object_locks") or [], 1):
            references.append(_visual_ref(item.get("reference"), role=f"source_object_{index:02d}"))
    if len(references) > 16 or any(not row["url"] for row in references):
        raise ValueError("storyboard image plan needs complete identity, source, outfit, background, and object refs (max 16)")
    for row in references:
        row["binding_sha256"] = hashlib.sha256(json.dumps(
            {"role": row["role"], "url": row["url"],
             "asset_sha256": row["asset_sha256"],
             "source_frame_id": row["source_frame_id"]},
            ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")).hexdigest()
    image_urls = [row["url"] for row in references]
    estimated_unit = COST.estimate_model(settings["model"], input_images=len(image_urls))
    if estimated_unit and cost + 1e-9 < estimated_unit:
        raise ValueError(
            f"unit_cost_usd ${cost:.3f} is below the configured estimate "
            f"${estimated_unit:.3f} for {len(image_urls)} reference images"
        )
    prompt = package["storyboard_image_prompt"]
    if package.get("kind") == "source_copy":
        prompt += (" Image 1 and Image 2 define only the approved model identity. "
                   "Images 3 through 10 are source panels 1 through 8 in chronological order; "
                   "preserve their action, framing, camera angle, and timing, but do not copy the "
                   "source person's identity, outfit, or background. Image 11 defines the approved "
                   "replacement outfit. Image 12 defines the approved replacement background. "
                   "Use those exact replacements consistently across all eight panels.")
        for index, item in enumerate(package.get("source_object_locks") or [], 13):
            prompt += (f" Image {index} is the visually inspected source frame proving "
                       f"{item['name']} in {item['holder']}'s hand. Preserve that exact object, "
                       f"holder, reveal position, and action in panels {item['panel_indices']}.")

    def request(index: int, *, conditional: bool) -> dict:
        candidate_id = f"{package['id']}-image-{index:02d}"
        if settings["provider"] == "wavespeed":
            exact_input = {"prompt": prompt, "images": image_urls,
                           "aspect_ratio": settings["aspect_ratio"],
                           "resolution": settings["resolution"],
                           "quality": settings["quality"],
                           "output_format": settings["output_format"]}
        elif settings["provider"] == "kie":
            exact_input = {"prompt": prompt, "input_urls": image_urls,
                           "aspect_ratio": settings["aspect_ratio"],
                           "resolution": settings["resolution"],
                           "background": settings["background"]}
        else:
            raise ValueError(f"unsupported storyboard image provider: {settings['provider']}")
        fingerprint = hashlib.sha256(json.dumps(
            {"candidate_id": candidate_id, "provider": settings["provider"],
             "model": settings["model"], "input": exact_input},
            ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")).hexdigest()
        return {"candidate_id": candidate_id, "conditional": conditional,
                "request_fingerprint": fingerprint,
                "provider": settings["provider"], "model": settings["model"],
                "input": exact_input,
                "unit_cost_usd": cost}

    primary = [request(index, conditional=False)
               for index in range(1, candidate_count + 1)]
    final = request(candidate_count + 1, conditional=True) if allow_final_attempt else None
    plan = {"schema_version": "storyboard-candidate-plan.v1",
            "package_id": package["id"], "package_digest": package_digest,
            "status": "awaiting_exact_paid_approval",
            "reference_bindings": references,
            "primary_requests": primary, "final_request": final,
            "max_requests": candidate_count + bool(final),
            "max_cost_usd": math.ceil(cost * (candidate_count + bool(final)) * 100) / 100}
    plan["digest"] = hashlib.sha256(json.dumps(
        {key: value for key, value in plan.items()
         if key not in {"digest", "status", "approval"}},
        ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")).hexdigest()
    return plan


def select_storyboard_image_candidate(package: dict, plan: dict,
                                      reviews: list[dict]) -> dict:
    """Choose the best hard-pass storyboard after all primary results resolve.

    QA evidence is supplied by the reviewer. Provider failures count as
    resolved attempts; unresolved requests never trigger a duplicate request.
    A final attempt is merely returned as eligible here, never dispatched.
    """
    if plan.get("schema_version") != "storyboard-candidate-plan.v1" or \
            plan.get("package_id") != package.get("id") or \
            plan.get("package_digest") != _digest(package):
        raise ValueError("candidate plan does not match the current storyboard package")
    actual_plan_digest = hashlib.sha256(json.dumps(
        {key: value for key, value in plan.items()
         if key not in {"digest", "status", "approval"}},
        ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")).hexdigest()
    if plan.get("digest") != actual_plan_digest:
        raise ValueError("candidate plan changed after preparation")
    expected = {row["candidate_id"]: row for row in plan["primary_requests"]}
    final = plan.get("final_request")
    if final:
        expected[final["candidate_id"]] = final
    by_id = {}
    for row in reviews:
        candidate_id = _text(row.get("candidate_id"))
        if candidate_id not in expected or candidate_id in by_id:
            raise ValueError("unknown or duplicate storyboard candidate review")
        by_id[candidate_id] = deepcopy(row)
    primary_ids = [row["candidate_id"] for row in plan["primary_requests"]]
    if any(candidate_id not in by_id for candidate_id in primary_ids):
        return {"status": "awaiting_primary_results", "package": deepcopy(package),
                "missing_candidate_ids": [candidate_id for candidate_id in primary_ids
                                          if candidate_id not in by_id]}
    if final and final["candidate_id"] in by_id and any(
            _text(by_id[candidate_id].get("qa_status")).lower() == "passed"
            for candidate_id in primary_ids):
        raise ValueError("final attempt is only eligible after all primary candidates fail")

    hard_keys = ("identity", "source_composition", "panel_order",
                 "outfit", "background", "continuity")
    if package.get("source_object_locks"):
        hard_keys += ("source_objects",)
    scored = []
    for candidate_id, review in by_id.items():
        status = _text(review.get("qa_status")).lower()
        if status not in {"passed", "rejected", "provider_failed"}:
            raise ValueError(f"{candidate_id} needs terminal QA status")
        if status == "provider_failed":
            continue
        if not _text(review.get("url")):
            raise ValueError(f"{candidate_id} needs a result URL")
        checks = review.get("hard_checks") or {}
        if any(not isinstance(checks.get(key), bool) for key in hard_keys):
            raise ValueError(f"{candidate_id} needs all boolean hard checks")
        if status == "passed" and not all(checks[key] for key in hard_keys):
            raise ValueError(f"{candidate_id} cannot pass failed hard checks")
        if status != "passed":
            continue
        scores = review.get("scores") or {}
        for key in ("identity", "source_fidelity", "storyboard", "continuity"):
            value = scores.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or \
                    not math.isfinite(value) or not 0 <= value <= 10:
                raise ValueError(f"{candidate_id} needs a 0-10 {key} score")
        rank = (scores["identity"] * 3 + scores["source_fidelity"] * 2 +
                scores["storyboard"] + scores["continuity"])
        scored.append((rank, scores["identity"], candidate_id, review))

    if not scored and final and final["candidate_id"] not in by_id:
        return {"status": "final_attempt_eligible", "package": deepcopy(package),
                "final_request": deepcopy(final)}
    copy = deepcopy(package)
    copy["storyboard_candidate_plan"] = deepcopy(plan)
    copy["storyboard_candidates"] = [
        {"id": candidate_id, **review} for candidate_id, review in by_id.items()
    ]
    if not scored:
        copy["storyboard_image"] = {"url": "", "qa_status": "rejected", "qa_record": {}}
        return {"status": "disqualified", "package": copy, "selected_candidate_id": None}
    _, _, candidate_id, winner = max(scored, key=lambda row: (row[0], row[1], row[2]))
    copy["storyboard_image"] = {
        "url": winner["url"], "candidate_id": candidate_id,
        "qa_status": "approved",
        "qa_record": {"selection_method": "best_hard_pass", "scores": winner["scores"],
                      "hard_checks": winner["hard_checks"],
                      "evidence": winner.get("evidence") or []},
    }
    copy["digest"] = _digest(copy)
    return {"status": "selected", "package": copy,
            "selected_candidate_id": candidate_id}


def save_package(package: dict) -> dict:
    copy = deepcopy(package)
    copy["updated_at"] = _now()
    copy["digest"] = _digest(copy)
    verdict = validate_package(copy)
    with _lock:
        data = _read()
        for index, row in enumerate(data["packages"]):
            if row.get("id") == copy.get("id"):
                data["packages"][index] = copy
                break
        else:
            data["packages"].append(copy)
        _write(data)
    return {"package": copy, "validation": verdict}


def get_package(package_id: str) -> dict | None:
    return next((deepcopy(row) for row in _read()["packages"]
                 if row.get("id") == package_id), None)


def list_packages() -> list[dict]:
    return deepcopy(_read()["packages"])


def compile_handoff(package: dict, *, storyboard_url: str | None = None,
                    identity_url: str | None = None,
                    driving_video_url: str | None = None,
                    opening_frame_url: str | None = None,
                    wardrobe_url: str | None = None,
                    wan_prompt: str | None = None,
                    wan_render_mode: str | None = None) -> dict:
    """Compile a reviewable provider handoff without submitting it."""
    copy = deepcopy(package)
    if storyboard_url:
        copy.setdefault("storyboard_image", {})["url"] = storyboard_url
    if identity_url:
        identities = copy.get("identity_references") or []
        if identities:
            identities[0]["url"] = identity_url
    verdict = validate_package(copy, for_handoff=True)
    if not verdict["valid"]:
        raise ValueError(json.dumps(verdict, ensure_ascii=False))
    storyboard = copy["storyboard_image"]["url"]
    identities = [row["url"] for row in copy["identity_references"]]
    engine = copy["engine"]
    if engine == "seedance":
        output = copy["output"]
        return {
            "schema_version": "provider-handoff.v1",
            "engine": "seedance", "provider": "kie", "ready_to_submit": True,
            "model": "bytedance/seedance-2",
            "input": {
                "prompt": SEEDANCE_HEADER + "\n\n" + copy["analysis_body"],
                "reference_image_urls": [storyboard, *identities],
                "reference_video_urls": [], "reference_audio_urls": [],
                "generate_audio": bool(output.get("generate_audio", True)),
                "resolution": output.get("resolution", "720p"),
                "aspect_ratio": output.get("aspect_ratio", "9:16"),
                "duration": int(output.get("duration_seconds") or 8),
                "web_search": False, "nsfw_checker": False,
            },
            "reference_roles": [
                {"index": 1, "role": "storyboard", "url": storyboard},
                {"index": 2, "role": "identity_front_or_primary", "url": identities[0]},
                {"index": 3, "role": "identity_alternate_view", "url": identities[1]},
            ],
            "source_video_uploaded": False,
        }
    output = copy["output"]
    if engine == "wan3" and opening_frame_url:
        prompt = _text(wan_prompt)
        if not prompt:
            raise ValueError("WAN image-only single-take handoff requires wan_prompt")
        if opening_frame_url == storyboard:
            raise ValueError("WAN continuous single-take opening frame cannot be the eight-panel storyboard grid")
        prompt_verdict = validate_wan_single_take_prompt(prompt, opening_frame=True)
        if not prompt_verdict["valid"]:
            raise ValueError("WAN single-take prompt invalid: " + "; ".join(prompt_verdict["errors"]))
        prompt = prompt_verdict["prompt"]
        reference_images = [*identities, opening_frame_url]
        return {
            "schema_version": "provider-handoff.v1",
            "engine": "wan3", "provider": "kie", "ready_to_submit": True,
            "model": "wan/3-0-video", "method": "reference_images_single_take",
            "input": {
                "prompt": prompt,
                "reference_image_urls": reference_images,
                "reference_video_urls": [], "reference_audio_urls": [],
                "reference_file_urls": [], "reference_link_urls": [],
                "resolution": str(output.get("resolution") or "720p").upper(),
                "aspect_ratio": output.get("aspect_ratio", "9:16"),
                "duration": int(output.get("duration_seconds") or 8),
                "audio": bool(output.get("generate_audio", True)),
                "nsfw_checker": False,
            },
            "reference_roles": [
                {"index": 1, "role": "identity_face", "url": identities[0]},
                {"index": 2, "role": "identity_body", "url": identities[1]},
                {"index": 3, "role": "opening_composition_setting_wardrobe", "url": opening_frame_url},
            ],
            "source_video_uploaded": False,
            "storyboard_input_submitted": False,
        }
    if engine == "wan3" and driving_video_url:
        prompt = _text(wan_prompt)
        if not prompt:
            raise ValueError("WAN single-take reference-video handoff requires wan_prompt")
        prompt_verdict = validate_wan_single_take_prompt(prompt, reference_video=True)
        if not prompt_verdict["valid"]:
            raise ValueError("WAN single-take prompt invalid: " + "; ".join(prompt_verdict["errors"]))
        prompt = prompt_verdict["prompt"]
        reference_images = [*identities]
        reference_roles = [
            {"index": 1, "role": "identity_face", "url": identities[0]},
            {"index": 2, "role": "identity_body", "url": identities[1]},
        ]
        if wardrobe_url:
            reference_images.append(wardrobe_url)
            reference_roles.append({"index": 3, "role": "wardrobe", "url": wardrobe_url})
        return {
            "schema_version": "provider-handoff.v1",
            "engine": "wan3", "provider": "kie", "ready_to_submit": True,
            "model": "wan/3-0-video", "method": "reference_video_single_take",
            "input": {
                "prompt": prompt,
                "reference_image_urls": reference_images,
                "reference_video_urls": [driving_video_url],
                "reference_audio_urls": [], "reference_file_urls": [],
                "reference_link_urls": [],
                "resolution": str(output.get("resolution") or "720p").upper(),
                "aspect_ratio": output.get("aspect_ratio", "9:16"),
                "duration": int(output.get("duration_seconds") or 8),
                "audio": bool(output.get("generate_audio", True)),
                "nsfw_checker": False,
            },
            "reference_roles": reference_roles,
            "video_reference_roles": [
                {"index": 1, "role": "source_motion_scene_camera_pacing", "url": driving_video_url},
            ],
            "source_video_uploaded": True,
            "storyboard_input_submitted": False,
        }
    mode = _text(wan_render_mode or copy.get("wan_render_mode")).lower()
    if mode != "multi_shot":
        raise ValueError(
            "WAN storyboard handoff is blocked until wan_render_mode=multi_shot is explicitly selected. "
            "For a continuous take, use one clean opening frame or an approved reference video; do not send "
            "the eight-panel storyboard grid."
        )
    prompt = _text(wan_prompt or copy.get("wan_prompt"))
    prompt_verdict = validate_wan_multi_shot_prompt(prompt)
    if not prompt_verdict["valid"]:
        raise ValueError("WAN multi-shot prompt invalid: " + "; ".join(prompt_verdict["errors"]))
    return {
        "schema_version": "provider-handoff.v1",
        "engine": "wan3", "provider": "kie", "ready_to_submit": True,
        "model": "wan/3-0-video",
        "input": {
            "prompt": prompt_verdict["prompt"],
            "reference_image_urls": [*identities, storyboard],
            "reference_video_urls": [], "reference_audio_urls": [],
            "reference_file_urls": [], "reference_link_urls": [],
            "resolution": str(output.get("resolution") or "720p").upper(),
            "aspect_ratio": output.get("aspect_ratio", "9:16"),
            "duration": int(output.get("duration_seconds") or 8),
            "audio": bool(output.get("generate_audio", True)),
            "nsfw_checker": False,
        },
        "reference_roles": [
            {"index": 1, "role": "identity_face", "url": identities[0]},
            {"index": 2, "role": "identity_body", "url": identities[1]},
            {"index": 3, "role": "storyboard", "url": storyboard},
        ],
        "source_video_uploaded": False,
        "storyboard_input_submitted": True,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Storyboard package tools")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    p = sub.add_parser("validate"); p.add_argument("package"); p.add_argument("--handoff", action="store_true")
    p = sub.add_parser("save"); p.add_argument("package")
    p = sub.add_parser("handoff"); p.add_argument("package")
    args = parser.parse_args(argv)
    if args.command == "list":
        result = {"packages": list_packages()}
    else:
        payload = json.loads(Path(args.package).read_text(encoding="utf-8"))
        if args.command == "validate":
            result = validate_package(payload, for_handoff=args.handoff)
        elif args.command == "save":
            result = save_package(payload)
        else:
            result = compile_handoff(payload)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
