"""Editable Strategy Cluster intelligence layered over an immutable research snapshot.

The packaged report under ``clusters/report.json`` is REAL COMPETITOR EVIDENCE. Operator edits,
new clusters, and newly attached Reels are stored separately in
``state/cluster_intelligence/overrides.json`` so refreshing the evidence snapshot cannot silently
erase manual decisions. Cached MP4s are discovered from the existing
``competitors/<handle>/videos`` library and exposed through the dashboard's byte-range routes.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import json
import re
import threading
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
SITE_DIR = ROOT / "clusters"
REPORT_PATH = SITE_DIR / "report.json"
STATE_DIR = ROOT / "state" / "cluster_intelligence"
OVERRIDES_PATH = STATE_DIR / "overrides.json"
EVENTS_PATH = STATE_DIR / "events.jsonl"
MEDIA_ROOT = ROOT / "competitors"

_ID = re.compile(r"^[A-Za-z0-9._-]{1,80}$")
_CONTENT_ID = re.compile(r"^[A-Za-z0-9:._-]{1,120}$")
_REEL_CODE = re.compile(r"/(?:reel|reels|p|tv)/([A-Za-z0-9_-]+)", re.I)
_MEDIA_EXTENSIONS = {".mp4", ".webm", ".m4v", ".mov"}
_lock = threading.RLock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return deepcopy(default)


def _base_report() -> dict:
    report = _load_json(REPORT_PATH, {})
    if not isinstance(report, dict):
        return {}
    report.setdefault("clusters", [])
    report.setdefault("reels", [])
    return report


def _empty_state() -> dict:
    return {
        "schema_version": "cluster-intelligence.v1",
        "updated_at": None,
        "cluster_overrides": {},
        "reel_overrides": {},
        "custom_clusters": {},
        "custom_reels": {},
    }


def _load_state() -> dict:
    state = _load_json(OVERRIDES_PATH, _empty_state())
    if not isinstance(state, dict):
        state = _empty_state()
    for key in ("cluster_overrides", "reel_overrides", "custom_clusters", "custom_reels"):
        if not isinstance(state.get(key), dict):
            state[key] = {}
    state.setdefault("schema_version", "cluster-intelligence.v1")
    state.setdefault("updated_at", None)
    return state


def _write_state(state: dict, event: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    state["updated_at"] = _now()
    tmp = OVERRIDES_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(OVERRIDES_PATH)
    event = {"at": state["updated_at"], **event}
    with EVENTS_PATH.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(event, ensure_ascii=False) + "\n")


def _clean_id(value, label: str) -> str:
    value = str(value or "").strip()
    if not _ID.fullmatch(value):
        raise ValueError(f"invalid {label}")
    return value


def _clean_content_id(value) -> str:
    value = str(value or "").strip()
    if not _CONTENT_ID.fullmatch(value):
        raise ValueError("invalid content id")
    return value


def _clean_example_content_ids(values) -> list[str]:
    """Validate an operator-owned, ordered example selection."""
    if values is None:
        return []
    if not isinstance(values, (list, tuple)):
        raise ValueError("example content ids must be a list")
    cleaned: list[str] = []
    for raw in values:
        content_id = _clean_content_id(raw)
        if content_id not in cleaned:
            cleaned.append(content_id)
    if len(cleaned) > 3:
        raise ValueError("a vertical can have at most 3 example Reels")
    return cleaned


def _code(record: dict) -> str:
    content_id = str(record.get("content_id") or record.get("code") or "")
    if content_id.startswith("ig:"):
        content_id = content_id[3:]
    if _ID.fullmatch(content_id):
        return content_id
    match = _REEL_CODE.search(str(record.get("url") or record.get("reel_url") or ""))
    return match.group(1) if match else ""


def _deep_merge(base, override):
    if isinstance(base, dict) and isinstance(override, dict):
        merged = deepcopy(base)
        for key, value in override.items():
            merged[key] = _deep_merge(merged.get(key), value)
        return merged
    return deepcopy(override)


def _media_indexes() -> tuple[dict[str, tuple[str, Path]], dict[str, tuple[str, Path]]]:
    videos: dict[str, tuple[str, Path]] = {}
    posters: dict[str, tuple[str, Path]] = {}
    if not MEDIA_ROOT.is_dir():
        return videos, posters
    for handle_dir in MEDIA_ROOT.iterdir():
        if not handle_dir.is_dir() or not _ID.fullmatch(handle_dir.name):
            continue
        video_dir = handle_dir / "videos"
        if video_dir.is_dir():
            for path in video_dir.iterdir():
                if path.is_file() and path.suffix.lower() in _MEDIA_EXTENSIONS:
                    videos.setdefault(path.stem, (handle_dir.name, path))
        frame_dir = handle_dir / "frames"
        if frame_dir.is_dir():
            for path in frame_dir.glob("*_thumbnail.jpg"):
                posters.setdefault(path.name.removesuffix("_thumbnail.jpg"), (handle_dir.name, path))
    return videos, posters


def _runtime_media(record: dict, videos, posters) -> dict:
    item = deepcopy(record)
    code = _code(item)
    item["code"] = code
    item.setdefault("content_id", f"ig:{code}" if code else "")
    video = videos.get(code)
    poster = posters.get(code)
    item["video"] = f"/videos/{video[0]}/{video[1].name}" if video else None
    item["poster"] = f"/frames/{poster[0]}/{poster[1].name}" if poster else None
    contact = str(item.get("contact_sheet_rel") or "").replace("\\", "/").lstrip("/")
    item["contact_sheet"] = f"/clusters/evidence/{contact}" if contact else None
    item["playable"] = bool(item["video"])
    return item


def dataset() -> dict:
    """Return the evidence snapshot merged with persistent operator overlays and live media paths."""
    with _lock:
        report = _base_report()
        state = _load_state()

    clusters_by_id: dict[str, dict] = {}
    for source in report.get("clusters") or []:
        if not isinstance(source, dict) or not source.get("id"):
            continue
        cluster_id = str(source["id"])
        clusters_by_id[cluster_id] = _deep_merge(source, state["cluster_overrides"].get(cluster_id, {}))
    for cluster_id, source in state["custom_clusters"].items():
        if isinstance(source, dict):
            clusters_by_id[cluster_id] = _deep_merge(source, state["cluster_overrides"].get(cluster_id, {}))

    reels_by_id: dict[str, dict] = {}
    for source in report.get("reels") or []:
        if not isinstance(source, dict):
            continue
        content_id = str(source.get("content_id") or "")
        if content_id:
            reels_by_id[content_id] = _deep_merge(source, state["reel_overrides"].get(content_id, {}))
    for content_id, source in state["custom_reels"].items():
        if isinstance(source, dict):
            reels_by_id[content_id] = _deep_merge(source, state["reel_overrides"].get(content_id, {}))

    videos, posters = _media_indexes()
    reels = [_runtime_media(item, videos, posters) for item in reels_by_id.values()]
    labels = {cluster_id: str(cluster.get("label") or cluster_id)
              for cluster_id, cluster in clusters_by_id.items()}
    for reel in reels:
        cluster_id = str(reel.get("normalized_cluster_id") or "")
        if cluster_id in labels:
            reel["normalized_cluster"] = labels[cluster_id]

    reel_groups: dict[str, list[dict]] = {cluster_id: [] for cluster_id in clusters_by_id}
    for reel in reels:
        reel_groups.setdefault(str(reel.get("normalized_cluster_id") or "unassigned"), []).append(reel)
    for rows in reel_groups.values():
        rows.sort(key=lambda row: (not row.get("playable"), str(row.get("creator") or ""),
                                   str(row.get("content_id") or "")))

    clusters = []
    for cluster_id, cluster in clusters_by_id.items():
        item = deepcopy(cluster)
        item["id"] = cluster_id
        item["source_reels"] = reel_groups.get(cluster_id, [])
        source_by_id = {
            str(row.get("content_id") or ""): row
            for row in item["source_reels"]
            if row.get("content_id")
        }
        try:
            requested_examples = _clean_example_content_ids(item.get("example_content_ids"))
        except ValueError:
            requested_examples = []
        item["example_content_ids"] = [
            content_id for content_id in requested_examples if content_id in source_by_id
        ]
        item["example_reels"] = [source_by_id[content_id] for content_id in item["example_content_ids"]]
        item["reel_count"] = len(item["source_reels"])
        item["playable_count"] = sum(bool(row.get("playable")) for row in item["source_reels"])
        item["creator_count"] = len({row.get("creator") for row in item["source_reels"] if row.get("creator")})
        item["custom"] = cluster_id in state["custom_clusters"]
        clusters.append(item)
    clusters.sort(key=lambda item: (0 if re.fullmatch(r"C\d+", item["id"]) else 1,
                                    int(item["id"][1:]) if re.fullmatch(r"C\d+", item["id"]) else item["id"]))

    coverage = deepcopy(report.get("coverage") or {})
    coverage.update({
        "cluster_count": len(clusters),
        "retained_reels": len(reels),
        "playable_reels": sum(bool(row.get("playable")) for row in reels),
        "operator_updated_at": state.get("updated_at"),
    })
    return {
        "schema_version": "cluster-intelligence.v1",
        "generated_at": report.get("generated_at"),
        "evidence_date": report.get("evidence_date"),
        "target": report.get("target") or {},
        "boundaries": report.get("boundaries") or {},
        "coverage": coverage,
        "clusters": clusters,
        "reels": reels,
        "unassigned_reels": reel_groups.get("unassigned", []),
    }


def create_cluster(payload: dict) -> dict:
    with _lock:
        state = _load_state()
        existing = {str(x.get("id")) for x in _base_report().get("clusters") or [] if isinstance(x, dict)}
        existing.update(state["custom_clusters"])
        requested = str(payload.get("id") or "").strip()
        if requested:
            cluster_id = _clean_id(requested, "vertical id")
        else:
            numbers = [int(value[1:]) for value in existing if re.fullmatch(r"C\d+", value)]
            cluster_id = f"C{max(numbers, default=0) + 1}"
        if cluster_id in existing:
            raise ValueError("vertical id already exists")
        label = str(payload.get("label") or "New vertical").strip()[:220]
        cluster = {
            "id": cluster_id,
            "label": label or "New vertical",
            "fit_grade": str(payload.get("fit_grade") or "PROPOSED CREATIVE CHOICE"),
            "evidence_level": str(payload.get("evidence_level") or "UNSCORED"),
            "original_pattern": str(payload.get("original_pattern") or ""),
            "dna": {key: "" for key in
                    ("hook", "situation", "trigger", "central_action", "viewer_question", "payoff")},
            "position_translation": str(payload.get("position_translation") or ""),
            "guardrail": str(payload.get("guardrail") or ""),
            "example_content_ids": _clean_example_content_ids(payload.get("example_content_ids")),
            "created_at": _now(),
        }
        created = _deep_merge(cluster, payload)
        created["id"] = cluster_id
        created["example_content_ids"] = _clean_example_content_ids(
            created.get("example_content_ids")
        )
        state["custom_clusters"][cluster_id] = created
        _write_state(state, {"action": "create_cluster", "cluster_id": cluster_id})
    return {"ok": True, "cluster": next(x for x in dataset()["clusters"] if x["id"] == cluster_id)}


def update_cluster(cluster_id: str, patch: dict) -> dict:
    cluster_id = _clean_id(cluster_id, "vertical id")
    if not isinstance(patch, dict):
        raise ValueError("vertical patch must be an object")
    patch = deepcopy(patch)
    patch.pop("source_reels", None)
    patch.pop("playable_count", None)
    patch.pop("reel_count", None)
    patch.pop("creator_count", None)
    patch.pop("custom", None)
    patch.pop("example_reels", None)
    if "example_content_ids" in patch:
        patch["example_content_ids"] = _clean_example_content_ids(patch["example_content_ids"])
    patch["id"] = cluster_id
    with _lock:
        state = _load_state()
        known = {str(x.get("id")) for x in _base_report().get("clusters") or [] if isinstance(x, dict)}
        known.update(state["custom_clusters"])
        if cluster_id not in known:
            raise ValueError("vertical not found")
        current = state["cluster_overrides"].get(cluster_id, {})
        state["cluster_overrides"][cluster_id] = _deep_merge(current, patch)
        _write_state(state, {"action": "update_cluster", "cluster_id": cluster_id})
    return {"ok": True, "cluster": next(x for x in dataset()["clusters"] if x["id"] == cluster_id)}


def update_reel(content_id: str, patch: dict) -> dict:
    content_id = _clean_content_id(content_id)
    if not isinstance(patch, dict):
        raise ValueError("reel patch must be an object")
    patch = deepcopy(patch)
    for key in ("video", "poster", "playable", "contact_sheet"):
        patch.pop(key, None)
    patch["content_id"] = content_id
    if patch.get("normalized_cluster_id"):
        patch["normalized_cluster_id"] = _vertical_target(_clean_id(patch["normalized_cluster_id"], "vertical id"))
    with _lock:
        state = _load_state()
        known = {str(x.get("content_id")) for x in _base_report().get("reels") or [] if isinstance(x, dict)}
        known.update(state["custom_reels"])
        if content_id not in known:
            raise ValueError("Reel not found")
        current = state["reel_overrides"].get(content_id, {})
        state["reel_overrides"][content_id] = _deep_merge(current, patch)
        _write_state(state, {"action": "update_reel", "content_id": content_id})
    reel = next(x for x in dataset()["reels"] if x["content_id"] == content_id)
    return {"ok": True, "reel": reel}


def _vertical_target(cluster_id: str) -> str:
    """vert_finish fold (Nov 30, setting vert_ci_resolve in state/upstream.json, verticals mode only; off = the id as given, as before).
    A Reel attached to a cluster id lands on the id it resolves to through the merge alias (a folded variation NC8 -> its vertical C5).
    In verticals mode only a vertical or a cluster in a running test (or in Production) takes new Reels: any other id (archived,
    watching, open ground) is refused with a plain reason. Rule: R-CLUSTER-BIRTH / R-VERTICAL (watching is never supplied)."""
    try:
        import verticals as _VT
        on = _VT.finish_on("vert_ci_resolve")
    except Exception:  # noqa: BLE001 - unreadable setting = as before
        on = False
    if not on:
        return cluster_id
    import cluster_bank as _CB
    st = _CB.load()
    res = _CB._resolver(st)
    target = res(cluster_id)
    if _VT.is_vertical(target, st):
        return target
    camps = (_CB._read(ROOT / "state" / "campaigns.json", {}) or {}).get("campaigns") or []
    camps = list(camps.values()) if isinstance(camps, dict) else camps
    if any(isinstance(t, dict) and res(_CB._cid(t)) == target and _CB.test_result(t) in ("running", "main") for t in camps):
        return target
    raise ValueError(f"{cluster_id} is not a vertical and not in a running test: add the Reel to its vertical")


def add_reel(cluster_id: str, imported: dict) -> dict:
    """Attach a freshly cached Reel to a vertical without mutating the source evidence snapshot."""
    cluster_id = _vertical_target(_clean_id(cluster_id, "vertical id"))
    if not isinstance(imported, dict):
        raise ValueError("imported Reel must be an object")
    code = _code(imported)
    if not code:
        raise ValueError("imported Reel has no valid code")
    content_id = f"ig:{code}"
    with _lock:
        state = _load_state()
        clusters = {str(x.get("id")) for x in _base_report().get("clusters") or [] if isinstance(x, dict)}
        clusters.update(state["custom_clusters"])
        if cluster_id not in clusters:
            raise ValueError("vertical not found")
        base_ids = {str(x.get("content_id")) for x in _base_report().get("reels") or [] if isinstance(x, dict)}
        if content_id in base_ids or content_id in state["custom_reels"]:
            current = state["reel_overrides"].get(content_id, {})
            state["reel_overrides"][content_id] = _deep_merge(current, {
                "normalized_cluster_id": cluster_id,
                "updated_at": _now(),
            })
        else:
            handle = str(imported.get("handle") or imported.get("creator") or "@unknown")
            state["custom_reels"][content_id] = {
                "content_id": content_id,
                "code": code,
                "url": str(imported.get("url") or imported.get("reel_url") or ""),
                "creator": handle if handle.startswith("@") else f"@{handle}",
                "normalized_cluster_id": cluster_id,
                "normalized_cluster": "",
                "selection_bucket": "operator-added",
                "performance_tag": "UNSCORED",
                "performance_limit": "Newly attached source; Reels Intelligence analysis pending.",
                "caption": str(imported.get("summary") or ""),
                "likes": imported.get("likes"),
                "comments": imported.get("comments"),
                "views": imported.get("views"),
                "duration_seconds": imported.get("duration_seconds"),
                "transcription_status": "pending",
                "transcript_text": "",
                "what_happens": "Pending full Reel Intelligence review.",
                "hook": "",
                "situation": "",
                "trigger": "",
                "central_action": "",
                "viewer_question": "",
                "payoff": "",
                "candidate_strategy_cluster": "Pending operator/Codex analysis.",
                "us_fit_score": 0,
                "fit_grade": "Unscored",
                "portability_reason": "Pending analysis.",
                "position_translation": "",
                "guardrail": "",
                "uncertainties": ["Full frames, audio/transcript, and H/S/T/A/Q/P review pending."],
                "added_at": _now(),
            }
        _write_state(state, {"action": "add_reel", "content_id": content_id,
                             "cluster_id": cluster_id})
    reel = next(x for x in dataset()["reels"] if x["content_id"] == content_id)
    return {"ok": True, "reel": reel}
