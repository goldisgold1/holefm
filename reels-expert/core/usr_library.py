"""USR thesis libraries: the controllable package each USR thesis uses, and its frozen per-EC mapping per version.

Follows references/qualification-usr-thesis.md (operator rules 2026-09-30, design owner 2026-10-19):
- A thesis (a shared USR package, keyed by package id across versions) controls Outfit, Background and the
  Presentation RV jobs (owner 2026-10-19: language, music and CTA come from the source Reel). More families can be added.
- Each Reel DNA (EC) gets its own USR record when it is made: its outfit and background (all its RVs share it).
- Each family holds assets (reference link/path + hash, status candidate | approved | qa_passed | excluded, setting
  type for backgrounds, garment requirements for outfits, US-context cue evidence, locale conflicts).
- Before first-frame and storyboard work, every EC of a version gets a mapping: which outfit, background and other
  family choices it uses. Outfit and background must be approved or QA-passed. All RVs of that EC share it.
- When the package version is produced (frozen), its mappings freeze: they are never rewritten. A change is a new
  version (the matched V2) whose diff (old -> new per EC and family) the page shows.
- Assets used by a frozen mapping keep their content; they can only be archived/excluded. Nothing is deleted.
The store is state/usr_library.json.
"""
from __future__ import annotations

import copy
import json
import os
import re
import secrets
import stat
import tempfile
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

try:
    import fcntl
except ImportError:          # Windows development copy: the thread lock alone
    fcntl = None

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "state" / "usr_library.json"
LOCK = ROOT / "state" / ".usr_library.lock"
# Owner 2026-10-19: language/voice, music/audio and CTA come from the source Reel; a USR thesis controls only these.
FAMILIES = {"outfit": "Outfits", "background": "Backgrounds", "presentation": "Presentation RV jobs"}
FIRST_FRAME_FAMILIES = ("outfit", "background")      # must be approved or QA-passed before first frame / storyboard
STATUSES = ("candidate", "approved", "qa_passed", "excluded")
READY = {"approved", "qa_passed"}
CONTENT_FIELDS = {"label", "description", "image_url", "asset_ref", "asset_hash", "setting_type", "garment_notes", "universe_version"}
META_FIELDS = {"tags", "notes", "us_cues", "locale_conflicts", "status"}
KEY = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
EC_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,159}$")
LINK_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,159}$")
STAGES = ("qualification", "stage_a", "stage_b", "c1", "c2", "usr_repair", "pvr_repair", "production")
_THREAD_LOCK = threading.RLock()


class Conflict(ValueError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _empty() -> dict:
    return {"schema_version": "usr-library.v2", "libraries": {}}


def _read() -> dict:
    try:
        data = json.loads(STORE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return _empty()
    if not isinstance(data, dict) or not isinstance(data.get("libraries"), dict):
        raise ValueError("usr_library.json is malformed; nothing was changed")
    return data


def _keep_access(target, temp) -> None:
    try:
        os.chmod(temp, stat.S_IMODE(os.stat(target).st_mode))
    except FileNotFoundError:
        return
    try:
        os.setxattr(temp, "system.posix_acl_access", os.getxattr(target, "system.posix_acl_access"))
    except (OSError, AttributeError):
        pass


def _write(data: dict) -> None:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".usr_library-", suffix=".tmp", dir=STORE.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        _keep_access(STORE, name)
        os.replace(name, STORE)
    finally:
        if os.path.exists(name):
            os.unlink(name)


@contextmanager
def _locked():
    with _THREAD_LOCK:
        LOCK.parent.mkdir(parents=True, exist_ok=True)
        with LOCK.open("a+b") as handle:
            if fcntl:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                if fcntl:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _versions(package_id: str) -> list[dict]:
    try:
        from . import usr_workflow as U
    except ImportError:
        import usr_workflow as U
    return sorted((p for p in U.read().get("packages") or [] if p.get("id") == package_id), key=lambda p: p["version"])


def _library(data: dict, package_id: str, *, create: bool = False) -> dict:
    lib = data["libraries"].get(package_id)
    if lib is None:
        lib = {"package_id": package_id, "revision": 0,
               "families": {k: {"label": v, "items": []} for k, v in FAMILIES.items()}, "mappings": {}, "history": []}
        if create:
            data["libraries"][package_id] = lib
    return lib


def _frozen_versions(package_id: str) -> set[str]:
    return {str(v["version"]) for v in _versions(package_id) if v.get("frozen_at")}


def _locked_items(lib: dict, frozen: set[str]) -> set[str]:
    out = set()
    for version, ecs in (lib.get("mappings") or {}).items():
        if version in frozen:
            for m in ecs.values():
                out.update(s["item_id"] for s in (m.get("selections") or {}).values())
    return out


def _view(lib: dict, package_id: str) -> dict:
    out = copy.deepcopy(lib)
    frozen = _frozen_versions(package_id)
    locked = _locked_items(lib, frozen)
    for fam in out["families"].values():
        for item in fam["items"]:
            item["locked"] = item["id"] in locked
    out["frozen_versions"] = sorted(frozen, key=int)
    out["counts"] = {k: {s: sum(1 for i in v["items"] if i.get("status", "candidate") == s and not i.get("archived")) for s in STATUSES}
                     for k, v in lib["families"].items()}
    return out


def get(package_id: str) -> dict:
    if not isinstance(package_id, str) or not package_id:
        raise ValueError("select a USR thesis")
    if not _versions(package_id):
        raise ValueError(f"unknown USR thesis {package_id}")
    with _THREAD_LOCK:
        return _view(_library(_read(), package_id), package_id)


def summary() -> list[dict]:
    """Every USR thesis (shared USR package), with or without library assets yet."""
    try:
        from . import usr_workflow as U
    except ImportError:
        import usr_workflow as U
    latest = {}
    for p in U.read().get("packages") or []:
        if p.get("id") and (p["id"] not in latest or p["version"] > latest[p["id"]]["version"]):
            latest[p["id"]] = p
    data = _read()
    out = []
    for pid in list(latest) + [k for k in data["libraries"] if k not in latest]:
        lib = _library(data, pid)
        pk = latest.get(pid) or {}
        ready = {k: sum(1 for i in v["items"] if i.get("status") in READY and not i.get("archived")) for k, v in lib["families"].items()}
        out.append({"package_id": pid, "thesis": (pk.get("spec") or {}).get("thesis"), "latest_version": pk.get("version"),
                    "latest_frozen": bool(pk.get("frozen_at")), "revision": lib["revision"], "ready": ready,
                    "mapped_ecs": {ver: len(ecs) for ver, ecs in (lib.get("mappings") or {}).items()}})
    return out


def _change(package_id: str, expected_revision, actor: str, event: str, work) -> dict:
    if not isinstance(package_id, str) or not package_id:
        raise ValueError("select a USR thesis")
    with _locked():
        data = _read()
        if package_id not in data["libraries"] and not _versions(package_id):
            raise ValueError("USR thesis not found")
        lib = _library(data, package_id, create=True)
        if expected_revision is None or int(expected_revision) != int(lib["revision"]):
            raise Conflict(f"This USR library changed (current revision {lib['revision']}); reload before saving")
        detail = work(lib)
        lib["revision"] = int(lib["revision"]) + 1
        lib["updated_at"] = _now()
        lib.setdefault("history", []).append({"revision": lib["revision"], "at": lib["updated_at"], "actor": str(actor)[:80], "event": event, **(detail or {})})
        lib["history"] = lib["history"][-300:]
        _write(data)
        return _view(lib, package_id)


def _cues(value) -> list[dict]:
    if not isinstance(value, list) or len(value) > 20:
        raise ValueError("us_cues is a list of up to 20 cue records")
    out = []
    for cue in value:
        if not isinstance(cue, dict) or not str(cue.get("cue") or "").strip():
            raise ValueError("each US-context cue needs cue (what it is)")
        out.append({k: str(cue.get(k) or "").strip()[:500] for k in ("cue", "evidence", "expected_visibility", "actual_visibility", "frame_ref")})
    return out


def _clean_item(raw: dict, old: dict | None, locked: bool) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("an asset must be an object")
    unknown = set(raw) - CONTENT_FIELDS - META_FIELDS - {"id"}
    if unknown:
        raise ValueError("unknown asset fields: " + ", ".join(sorted(unknown)))
    if locked and any(k in raw and raw[k] != (old or {}).get(k) for k in CONTENT_FIELDS):
        raise Conflict("This asset is part of a produced version's frozen mapping; add a new asset (a new version) instead of editing it")
    item = dict(old or {})
    for key in (CONTENT_FIELDS | META_FIELDS) & set(raw):
        value = raw[key]
        if key == "tags":
            if not isinstance(value, list) or len(value) > 20 or any(not isinstance(t, str) or len(t) > 40 for t in value):
                raise ValueError("tags is a list of up to 20 short words")
            item["tags"] = [t.strip() for t in value if t.strip()]
        elif key == "us_cues":
            item["us_cues"] = _cues(value)
        elif key == "status":
            if value not in STATUSES:
                raise ValueError("status is candidate, approved, qa_passed or excluded")
            item["status"] = value
        elif key == "image_url":
            value = str(value or "").strip()
            if value and not re.fullmatch(r"https://[^\s]{4,1990}", value):
                raise ValueError("image_url must be an https link")
            item["image_url"] = value or None
        elif key == "asset_hash":
            value = str(value or "").strip().lower()
            if value and not re.fullmatch(r"[0-9a-f]{16,64}", value):
                raise ValueError("asset_hash is a hex digest")
            item["asset_hash"] = value or None
        else:
            item[key] = str(value or "").strip()[:120 if key == "label" else 2000]
    item.setdefault("status", "candidate")
    if not item.get("label"):
        raise ValueError("an asset needs a label")
    return item


def save_item(package_id: str, family: str, item: dict, *, expected_revision, actor: str = "dashboard") -> dict:
    """Add an asset (no id) or edit one. Assets in a frozen mapping keep their content (status/notes may change)."""
    def work(lib):
        fam = lib["families"].get(family)
        if fam is None:
            raise ValueError("unknown family; add it first")
        items = fam["items"]
        old = next((i for i in items if i["id"] == item.get("id")), None) if item.get("id") else None
        if item.get("id") and old is None:
            raise ValueError("asset not found")
        locked = bool(old) and old["id"] in _locked_items(lib, _frozen_versions(package_id))
        row = _clean_item(item, old, locked)
        if any(i["label"].lower() == row["label"].lower() and i["id"] != (old or {}).get("id") and not i.get("archived") for i in items):
            raise ValueError("an active asset with this label already exists")
        if old:
            row["updated_at"] = _now()
            items[items.index(old)] = row
            return {"family": family, "item_id": row["id"], "action": "edited"}
        row.update(id=f"{family}_{secrets.token_hex(4)}", archived=False, created_at=_now(), created_by=str(actor)[:80])
        items.append(row)
        return {"family": family, "item_id": row["id"], "action": "added"}
    return _change(package_id, expected_revision, actor, "asset_saved", work)


def archive_item(package_id: str, family: str, item_id: str, archived: bool = True, *, expected_revision, actor: str = "dashboard") -> dict:
    def work(lib):
        item = next((i for i in (lib["families"].get(family) or {}).get("items") or [] if i["id"] == item_id), None)
        if item is None:
            raise ValueError("asset not found")
        item["archived"] = bool(archived)
        item["updated_at"] = _now()
        return {"family": family, "item_id": item_id, "action": "archived" if archived else "restored"}
    return _change(package_id, expected_revision, actor, "asset_archived", work)


def add_family(package_id: str, key: str, label: str, *, expected_revision, actor: str = "dashboard") -> dict:
    def work(lib):
        if not KEY.fullmatch(str(key or "")):
            raise ValueError("family key is 2-40 lowercase letters, digits or _")
        if key in lib["families"]:
            raise ValueError("this family already exists")
        if len(lib["families"]) >= 20:
            raise ValueError("a thesis can have up to 20 families")
        name = str(label or "").strip()[:60]
        if not name:
            raise ValueError("the family needs a label")
        lib["families"][key] = {"label": name, "items": []}
        return {"family": key, "action": "family_added"}
    return _change(package_id, expected_revision, actor, "family_added", work)


def _links(raw) -> dict:
    """Optional links from an EC's USR to the bridge job, the Reel Workspace card and the stage (bridge HUD)."""
    if raw in (None, {}):
        return {}
    if not isinstance(raw, dict) or set(raw) - {"job_id", "reel_id", "stage"}:
        raise ValueError("links take job_id, reel_id and stage only")
    out = {}
    for k in ("job_id", "reel_id"):
        if raw.get(k) not in (None, ""):
            if not LINK_ID.fullmatch(str(raw[k])):
                raise ValueError(f"{k} is not a valid id")
            out[k] = str(raw[k])
    if raw.get("stage") not in (None, ""):
        if raw["stage"] not in STAGES:
            raise ValueError("stage is one of " + ", ".join(STAGES))
        out["stage"] = raw["stage"]
    return out


def map_ec(package_id: str, version: int, ec_id: str, selections: dict, *, expected_revision, actor: str = "dot", note: str = "",
           links: dict | None = None) -> dict:
    """Set one EC's package for one thesis version (before first frame / storyboard). All its RVs share it.
    Outfit and background must be approved or QA-passed. A produced (frozen) version's mappings never change."""
    def work(lib):
        versions = {str(v["version"]): v for v in _versions(package_id)}
        key = str(int(version)) if str(version).isdigit() else None
        if key is None or key not in versions:
            raise ValueError("USR thesis version not found")
        if versions[key].get("frozen_at"):
            raise Conflict("This version is produced and frozen; its EC mappings are never rewritten. Fork a new version (the matched V2)")
        if not EC_ID.fullmatch(str(ec_id or "")):
            raise ValueError("ec_id is required")
        if not isinstance(selections, dict) or not selections:
            raise ValueError("choose the EC's assets")
        missing = [f for f in FIRST_FRAME_FAMILIES if f not in selections]
        if missing:
            raise ValueError("an EC mapping needs " + " and ".join(missing) + " (they decide the first frame and storyboard)")
        picked = {}
        for family, item_id in selections.items():
            item = next((i for i in (lib["families"].get(family) or {}).get("items") or [] if i["id"] == item_id), None)
            if item is None:
                raise ValueError(f"{family}: asset not found in this thesis library")
            if item.get("archived") or item.get("status") == "excluded":
                raise ValueError(f"{family}: {item['label']} is archived or excluded")
            if family in FIRST_FRAME_FAMILIES and item.get("status") not in READY:
                raise ValueError(f"{family}: {item['label']} is {item.get('status', 'candidate')}; first frame and storyboard need approved or QA-passed assets")
            picked[family] = {"item_id": item_id, "label": item["label"], "status": item.get("status"), "asset_hash": item.get("asset_hash")}
        linked = _links(links)
        mapping = lib.setdefault("mappings", {}).setdefault(key, {})
        before = mapping.get(ec_id)
        mapping[ec_id] = {"selections": picked, "at": _now(), "by": str(actor)[:80], "note": str(note or "")[:500],
                          "previous": (before or {}).get("selections"), "links": linked or (before or {}).get("links") or {}}
        return {"version": int(key), "ec_id": ec_id, "action": "ec_mapped" if not before else "ec_remapped", "families": sorted(picked)}
    return _change(package_id, expected_revision, actor, "ec_mapped", work)


def diff(package_id: str, from_version: int, to_version: int) -> dict:
    """What changed between two versions' EC mappings, per EC and family (the declared V2 diff)."""
    lib = _library(_read(), package_id)
    a = (lib.get("mappings") or {}).get(str(from_version)) or {}
    b = (lib.get("mappings") or {}).get(str(to_version)) or {}
    rows = []
    for ec in sorted(set(a) | set(b)):
        sa, sb = (a.get(ec) or {}).get("selections") or {}, (b.get(ec) or {}).get("selections") or {}
        for fam in sorted(set(sa) | set(sb)):
            old, new = (sa.get(fam) or {}).get("label"), (sb.get(fam) or {}).get("label")
            rows.append({"ec_id": ec, "family": fam, "from": old, "to": new, "changed": old != new})
    changed = sorted({r["family"] for r in rows if r["changed"]})
    return {"package_id": package_id, "from_version": from_version, "to_version": to_version, "rows": rows,
            "changed_families": changed, "held_constant": sorted({r["family"] for r in rows} - set(changed))}
