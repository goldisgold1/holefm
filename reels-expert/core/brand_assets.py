"""Versioned model look record and production-asset resolver (F19, Vincent Nov 22: the brandcore layer is removed).

The resolver assigns one declared role to every reference used by a Reel job.
Explicit job assets win, then operator-selected core defaults, then approved
core assets.  Missing roles remain visible; the resolver never borrows a
person, outfit, room, or prop from an unrelated reference.
"""
from __future__ import annotations

import argparse
import json
import hashlib
import mimetypes
import re
import threading
import time
from copy import deepcopy
from pathlib import Path
from typing import Any

try:
    from . import business_state as BS
    from . import config_loader as C
except ImportError:
    import business_state as BS
    import config_loader as C


ROOT = Path(__file__).resolve().parent.parent
REGISTRY_PATH = ROOT / "state" / "brand_cores.json"
ASSET_ROLES = {
    "identity", "body", "expression", "hair", "wardrobe", "setting", "prop",
    "supporting_character", "first_frame", "storyboard", "motion", "audio", "teeth",
}
APPROVAL_STATES = {"approved", "experiment", "rejected"}
ROLE_CONTROLS = {
    "identity": "face, skin, permanent traits and approved identity hair",
    "body": "body proportions only",
    "expression": "expression reference only",
    "hair": "temporary hairstyle only",
    "wardrobe": "garment design, fit, coverage, color and accessories only",
    "setting": "background, objects and environmental lighting only",
    "prop": "the named object only",
    "supporting_character": "the named supporting character's identity and traits",
    "first_frame": "opening pose, composition, camera, lighting and source scene",
    "storyboard": "shot order and visual composition",
    "motion": "motion, timing and camera performance",
    "audio": "dialogue, timing and soundtrack",
    "teeth": "mouth and teeth reference for element preparation",
}
_lock = threading.RLock()

ROLE_DIRECTORIES = {
    "identity": "identity", "identities": "identity", "faces": "identity",
    "body": "body", "bodies": "body",
    "expressions": "expression", "expression": "expression",
    "hair": "hair", "hairstyles": "hair", "hairstyle": "hair",
    "wardrobe": "wardrobe", "outfits": "wardrobe", "clothes": "wardrobe",
    "scenes": "setting", "scene": "setting", "settings": "setting", "locations": "setting",
    "props": "prop", "prop": "prop",
    "supporting characters": "supporting_character", "supporting_characters": "supporting_character",
    "characters": "supporting_character",
    "first frames": "first_frame", "first_frames": "first_frame",
    "storyboards": "storyboard", "storyboard": "storyboard",
    "motion": "motion", "videos": "motion",
    "audio": "audio", "teeth": "teeth",
}
MEDIA_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4", ".mov", ".m4v", ".webm",
    ".mp3", ".wav", ".m4a", ".aac",
}


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _text(value: Any) -> str:
    return " ".join(str(value or "").strip().split())


def _read() -> dict:
    try:
        data = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("schema_version", "brand-core-registry.v1")
    data.setdefault("cores", [])
    return data


def _write(data: dict) -> None:
    REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = REGISTRY_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(REGISTRY_PATH)


def _asset(raw: dict, *, character_id: str = "") -> dict:
    if not isinstance(raw, dict):
        raise ValueError("asset must be an object")
    role = _text(raw.get("role")).lower()
    if role not in ASSET_ROLES:
        raise ValueError(f"unknown asset role: {role or '(blank)'}")
    asset_id = _text(raw.get("id"))
    if not asset_id:
        raise ValueError("asset id is required")
    location = _text(raw.get("url") or raw.get("path"))
    if not location:
        raise ValueError(f"asset {asset_id} needs url or path")
    status = _text(raw.get("status") or "experiment").lower()
    if status not in APPROVAL_STATES:
        raise ValueError(f"asset {asset_id} has invalid status {status}")
    return {
        "id": asset_id,
        "role": role,
        "character_id": _text(raw.get("character_id") or character_id),
        "path": _text(raw.get("path")),
        "url": _text(raw.get("url")),
        "mime": _text(raw.get("mime")),
        "status": status,
        "controls": _text(raw.get("controls") or ROLE_CONTROLS[role]),
        "tags": sorted({_text(tag).lower() for tag in (raw.get("tags") or []) if _text(tag)}),
        "version": _text(raw.get("version")),
        "note": _text(raw.get("note")),
    }


def normalize_core(raw: dict) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("a model look record must be an object")
    core_id = _text(raw.get("id"))
    character_id = _text(raw.get("character_id"))
    identity_version = _text(raw.get("identity_version"))
    if not core_id or not character_id or not identity_version:
        raise ValueError("a model look record requires id, character_id, and identity_version")
    assets = [_asset(item, character_id=character_id) for item in (raw.get("assets") or [])]
    ids = [item["id"] for item in assets]
    if len(ids) != len(set(ids)):
        raise ValueError("asset ids must be unique inside a model look record")
    defaults = deepcopy(raw.get("defaults") or {})
    known = set(ids)
    for role, selected in list(defaults.items()):
        role = _text(role).lower()
        if role not in ASSET_ROLES:
            raise ValueError(f"unknown default role: {role}")
        values = selected if isinstance(selected, list) else [selected]
        if any(_text(value) not in known for value in values):
            raise ValueError(f"default {role} references an unknown asset")
    return {
        "schema_version": "brand-core.v1",
        "id": core_id,
        "character_id": character_id,
        "identity_version": identity_version,
        "status": _text(raw.get("status") or "draft").lower(),
        "permanent_visual_traits": deepcopy(raw.get("permanent_visual_traits") or {}),
        "behavior": deepcopy(raw.get("behavior") or {}),
        "recurring_world": deepcopy(raw.get("recurring_world") or {}),
        "never_change_without_instruction": list(raw.get("never_change_without_instruction") or []),
        "approved_experiments": list(raw.get("approved_experiments") or []),
        "defaults": defaults,
        "assets": assets,
        "updated_at": _text(raw.get("updated_at")) or _now(),
    }


def _configured_default() -> dict | None:
    identity = _text(C.get("kling.motion_control.character_reference",
                           "assets/refs/scarlett_ref.jpg"))
    teeth = _text(C.get("kling.motion_control.teeth_reference") or
                  C.get("assets.default_teeth_reference"))
    assets = []
    if identity:
        assets.append({
            "id": "default-identity", "role": "identity", "path": identity,
            "status": "approved", "character_id": "default",
        })
    if teeth:
        assets.append({
            "id": "default-teeth", "role": "teeth", "path": teeth,
            "status": "approved", "character_id": "default",
        })
    if not assets:
        return None
    return normalize_core({
        "id": "BC-01", "character_id": "default", "identity_version": "identity-lock-v1",
        "status": "configured", "assets": assets,
        "defaults": {item["role"]: item["id"] for item in assets},
    })


def registry() -> dict:
    with _lock:
        data = _read()
    cores = [normalize_core(row) for row in data.get("cores") or []]
    configured = _configured_default()
    if configured and not any(row["id"] == configured["id"] for row in cores):
        cores.append(configured)
    return {"schema_version": "brand-core-registry.v1", "cores": cores}


def get_core(core_id: str | None = None, *, character_id: str | None = None) -> dict | None:
    active = BS.snapshot().get("active_brand_core") or {}
    wanted = _text(core_id or active.get("id"))
    rows = registry()["cores"]
    if wanted:
        found = next((row for row in rows if row["id"] == wanted), None)
        if found:
            return found
    if character_id:
        found = next((row for row in rows if row["character_id"] == character_id), None)
        if found:
            return found
    return None


def save_core(raw: dict, *, owner_approved: bool = False) -> dict:
    core = normalize_core(raw)
    with _lock:
        data = _read()
        existing = next((row for row in data["cores"] if row.get("id") == core["id"]), None)
        if existing and existing.get("identity_version") != core["identity_version"] and not owner_approved:
            raise PermissionError("owner approval required to change a model look record's identity_version")
        replaced = False
        for index, row in enumerate(data["cores"]):
            if row.get("id") == core["id"]:
                data["cores"][index] = core
                replaced = True
                break
        if not replaced:
            data["cores"].append(core)
        _write(data)
    return core


def index_library(root: str | Path, *, core_id: str, character_id: str,
                  identity_version: str, core_status: str = "draft",
                  asset_status: str = "experiment", merge_existing: bool = True) -> dict:
    """Index an operator-specified model look folder without generating or uploading anything.

    Top-level folder names determine the asset role.  Optional
    ``asset-metadata.json`` may override status, tags, controls, version and notes
    by path relative to ``root``.
    """
    base = Path(root).expanduser().resolve()
    if not base.is_dir():
        raise ValueError(f"model look library folder not found: {base}")
    if asset_status not in APPROVAL_STATES:
        raise ValueError(f"invalid default asset status: {asset_status}")
    metadata_path = base / "asset-metadata.json"
    metadata: dict = {}
    if metadata_path.is_file():
        try:
            raw_metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            metadata = raw_metadata.get("assets") if isinstance(raw_metadata.get("assets"), dict) else raw_metadata
            metadata = metadata if isinstance(metadata, dict) else {}
        except (json.JSONDecodeError, OSError) as exc:
            raise ValueError(f"invalid asset-metadata.json: {exc}") from exc

    assets = []
    ignored = []
    for top in sorted((p for p in base.iterdir() if p.is_dir()), key=lambda p: p.name.lower()):
        role_key = top.name.lower().replace("-", " ").strip()
        role = ROLE_DIRECTORIES.get(role_key) or ROLE_DIRECTORIES.get(role_key.replace(" ", "_"))
        if not role:
            ignored.append(top.name)
            continue
        for path in sorted((p for p in top.rglob("*") if p.is_file()), key=lambda p: str(p).lower()):
            if path.suffix.lower() not in MEDIA_EXTENSIONS:
                continue
            rel = path.relative_to(base).as_posix()
            meta = metadata.get(rel) or metadata.get(rel.lower()) or {}
            slug = re.sub(r"[^a-z0-9]+", "-", path.stem.lower()).strip("-") or role
            digest = hashlib.sha256(rel.lower().encode("utf-8")).hexdigest()[:8]
            assets.append({
                "id": _text(meta.get("id")) or f"{role}-{slug}-{digest}",
                "role": role, "character_id": character_id, "path": str(path),
                "mime": mimetypes.guess_type(path.name)[0] or "",
                "status": _text(meta.get("status") or asset_status).lower(),
                "controls": _text(meta.get("controls") or ROLE_CONTROLS[role]),
                "tags": list(meta.get("tags") or [part.lower() for part in path.relative_to(top).parts[:-1]]),
                "version": _text(meta.get("version")), "note": _text(meta.get("note")),
            })

    if merge_existing:
        existing = get_core(core_id)
        by_id = {item.get("id"): item for item in ((existing or {}).get("assets") or [])}
        for item in assets:
            by_id[item["id"]] = item
        assets = list(by_id.values())
    core = normalize_core({
        "id": core_id, "character_id": character_id, "identity_version": identity_version,
        "status": core_status, "assets": assets,
        "defaults": deepcopy(((get_core(core_id) or {}).get("defaults") or {})) if merge_existing else {},
        "recurring_world": {
            "library_root": str(base),
            "setting_asset_ids": [item["id"] for item in assets if item["role"] == "setting"],
        },
    })
    return {"core": core, "indexed": len(assets), "ignored_top_level_folders": ignored,
            "library_root": str(base), "saved": False}


def _job_assets(job: dict) -> list[dict]:
    rows: list[dict] = []
    for raw in job.get("reference_assets") or []:
        if not isinstance(raw, dict):
            continue
        role = _text(raw.get("role") or "").lower()
        if role not in ASSET_ROLES:
            continue
        rows.append(_asset({
            **raw,
            "id": raw.get("id") or raw.get("asset_id") or f"job-{role}-{len(rows)+1}",
            "status": raw.get("status") or "approved",
        }, character_id=_text(job.get("character_profile"))))
    for index, value in enumerate(job.get("identity_images") or []):
        if value:
            rows.append(_asset({"id": f"job-identity-{index+1}", "role": "identity",
                                "url": value, "status": "approved"}))
    scalar_roles = {
        "first_frame": job.get("first_frame"),
        "storyboard": job.get("storyboard"),
        "motion": job.get("source_video") or job.get("ref_url"),
        "audio": job.get("audio_reference"),
        "wardrobe": job.get("outfit_reference"),
        "setting": job.get("setting_reference"),
    }
    for role, value in scalar_roles.items():
        if value:
            location = value.get("url") if isinstance(value, dict) else value
            rows.append(_asset({"id": f"job-{role}", "role": role, "url": location,
                                "status": "approved"}))
    return rows


def required_roles(job: dict, route: dict) -> list[str]:
    required = []
    if "identity_reference" in (route.get("required_inputs") or []):
        required.append("identity")
    if job.get("body_required") or job.get("body_reference"):
        required.append("body")
    if job.get("outfit_instruction") or job.get("outfit_reference"):
        required.append("wardrobe")
    if job.get("background_instruction") or job.get("setting_reference"):
        required.append("setting")
    if job.get("prop_instruction") or job.get("prop_reference"):
        required.append("prop")
    characters = int(job.get("characters") or (2 if job.get("multi_character") else 1) or 1)
    if characters >= 2:
        required.append("supporting_character")
    for provider_key, role in (
        ("approved_first_frame", "first_frame"), ("source_video", "motion"),
        ("storyboard", "storyboard"), ("audio_reference", "audio"),
    ):
        if provider_key in (route.get("required_inputs") or []):
            required.append(role)
    for role in job.get("required_reference_roles") or []:
        if _text(role).lower() in ASSET_ROLES:
            required.append(_text(role).lower())
    for role in (job.get("asset_requirements") or {}):
        if _text(role).lower() in ASSET_ROLES:
            required.append(_text(role).lower())
    return list(dict.fromkeys(required))


def resolve_assets(job: dict, route: dict) -> dict:
    """Resolve a reviewable role map for one immutable generation plan."""
    core = get_core(job.get("brand_core_id"), character_id=job.get("character_profile"))
    explicit = _job_assets(job)
    by_role: dict[str, list[dict]] = {}
    for item in explicit:
        by_role.setdefault(item["role"], []).append({**item, "source": "job"})

    core_assets = (core or {}).get("assets") or []
    defaults = (core or {}).get("defaults") or {}
    selections = job.get("asset_selections") or {}
    requirements = job.get("asset_requirements") or {}
    warnings: list[str] = []
    conflicts: list[str] = []
    resolved: dict[str, list[dict]] = {}
    required = required_roles(job, route)
    roles_to_consider = list(dict.fromkeys(required + list(by_role) +
                                           [_text(role).lower() for role in selections]))

    for role in roles_to_consider:
        candidates = list(by_role.get(role) or [])
        requirement = requirements.get(role) or {}
        if isinstance(requirement, str):
            requirement = {"description": requirement}
        required_tags = {_text(tag).lower() for tag in (requirement.get("tags") or []) if _text(tag)}
        selected_ids = selections.get(role)
        selected_ids = selected_ids if isinstance(selected_ids, list) else (
            [selected_ids] if selected_ids else [])
        if not candidates and selected_ids:
            candidates = [{**item, "source": "operator_selection"} for item in core_assets
                          if item["id"] in {_text(value) for value in selected_ids}]
            if len(candidates) != len({_text(value) for value in selected_ids}):
                conflicts.append(f"{role} selection references an unknown asset")
        if not candidates and required_tags:
            candidates = [{**item, "source": "brand_core_tag_match"} for item in core_assets
                          if item["role"] == role and item["status"] == "approved"
                          and required_tags.issubset(set(item.get("tags") or []))]
        if not candidates and not required_tags:
            default_ids = defaults.get(role)
            default_ids = default_ids if isinstance(default_ids, list) else (
                [default_ids] if default_ids else [])
            candidates = [{**item, "source": "brand_core_default"} for item in core_assets
                          if item["id"] in {_text(value) for value in default_ids}
                          and item["role"] == role and item["status"] == "approved"]
        if not candidates and not required_tags:
            first = next((item for item in core_assets
                          if item["role"] == role and item["status"] == "approved"), None)
            candidates = [{**first, "source": "brand_core_approved"}] if first else []
        if candidates:
            for item in candidates:
                if item["role"] != role:
                    conflicts.append(f"asset {item['id']} is {item['role']} but selected as {role}")
                if item["status"] == "rejected":
                    conflicts.append(f"asset {item['id']} is rejected")
                elif item["status"] == "experiment":
                    warnings.append(f"asset {item['id']} is experimental")
            resolved[role] = candidates

    missing = [role for role in required if not resolved.get(role)]
    generation_briefs = [{
        "role": role,
        "required_tags": sorted({_text(tag).lower() for tag in
                                 (((requirements.get(role) or {}).get("tags") or [])
                                  if isinstance(requirements.get(role) or {}, dict) else []) if _text(tag)}),
        "description": _text((requirements.get(role) or {}).get("description")
                             if isinstance(requirements.get(role) or {}, dict)
                             else requirements.get(role)),
        "control_boundary": ROLE_CONTROLS[role],
        "status": "MISSING_ASSET",
    } for role in missing]
    status = ("conflict" if conflicts else "missing_assets" if missing else
              "review_required" if warnings else "ready")
    return {
        "schema_version": "brand-asset-plan.v1",
        "brand_core": {
            "id": (core or {}).get("id"), "character_id": (core or {}).get("character_id"),
            "identity_version": (core or {}).get("identity_version"),
        },
        "required_roles": required,
        "resolved": resolved,
        "missing_roles": missing,
        "result_code": "MISSING_ASSET" if missing else None,
        "generation_briefs": generation_briefs,
        "conflicts": conflicts,
        "warnings": warnings,
        "status": status,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Model look record registry and reference resolver")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    p = sub.add_parser("save"); p.add_argument("core"); p.add_argument("--owner-approved", action="store_true")
    p = sub.add_parser("resolve"); p.add_argument("job"); p.add_argument("route")
    p = sub.add_parser("index"); p.add_argument("root"); p.add_argument("--core-id", required=True)
    p.add_argument("--character-id", required=True); p.add_argument("--identity-version", required=True)
    p.add_argument("--asset-status", default="experiment", choices=sorted(APPROVAL_STATES))
    p.add_argument("--save", action="store_true"); p.add_argument("--owner-approved", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "list":
        result = registry()
    elif args.command == "save":
        result = save_core(json.loads(Path(args.core).read_text(encoding="utf-8")),
                           owner_approved=args.owner_approved)
    elif args.command == "resolve":
        result = resolve_assets(json.loads(Path(args.job).read_text(encoding="utf-8")),
                                json.loads(Path(args.route).read_text(encoding="utf-8")))
    else:
        result = index_library(args.root, core_id=args.core_id, character_id=args.character_id,
                               identity_version=args.identity_version, asset_status=args.asset_status)
        if args.save:
            result["core"] = save_core(result["core"], owner_approved=args.owner_approved)
            result["saved"] = True
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
