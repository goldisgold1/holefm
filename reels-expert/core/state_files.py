"""Data files over HTTP for a creator's own Codex (owner 2026-10-14: "he will use his Codex to add stuff to the market and all
sections without modifying anything on the dashboard"). The owner's Codex edits this app's state on the server; a creator's
Codex has no server access, so it reads and writes the same JSON data files through GET / POST /api/state-files with its
Marketing API token. Only data under state/ (never code, keys or .env), only listed files and folders, JSON only, 5 MB max,
and every write first keeps a timestamped backup (the last 20 per file) in state/backups/."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
BACKUPS = STATE / "backups"
MAX_BYTES = 5 * 1024 * 1024
KEEP = 20
# Top-level data files a creator's Codex may read and write (market, research, clusters, ECs, Brand Core, ICP / Position, tests,
# accounts, goals, team, tasks, funnel numbers). Run-time files (jobs, caches, sync memos, locks) are not listed.
FILES = {
    "competitors.json": "Market: competitor creators and their scraped / researched Reels",
    "formats.json": "Market: Formats and their examples",
    "format_controls.json": "Market: Format categories and controls",
    "research_workspace.json": "Market research workspace: staged creators and their status",
    "carousel_intelligence.json": "Carousel clusters and carousels",
    "episode_cards.json": "Execution Concepts (EC cards) for the Reels pipeline",
    "storyboard_packages.json": "Storyboard packages",
    "brand_cores.json": "Brand Core records used by production",
    "parent_cards.json": "ICP / Position / Brand Core cards (the ICP & Position page)",
    "business_state.json": "Business state: active ICP / Position / Brand Core, versions, strategy",
    "accounts.json": "Marketing accounts (prefer POST /api/accounts)",
    "campaigns.json": "Tests (prefer the /api/campaign and /api/qualification-read endpoints)",
    "goals.json": "Weekly cadence and monthly OKRs (prefer POST /api/goals)",
    "team.json": "Team & roles (prefer POST /api/team)",
    "marketing_tasks.json": "Stored Today tasks",
    "funnel.json": "Funnel numbers per account",
    "whiteboard_reels.json": "Reel Board library",
}
# Folders whose JSON files may be read and written (one level deep).
FOLDERS = {
    "cluster_intelligence": "Strategy Clusters: clusters and their Reels",
    "research": "Market research evidence per creator",
    "my_reels": "Published Reels per account (Zernio)",
}
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,120}\.json$")


def _path(name: str) -> Path:
    name = str(name or "").strip().lstrip("/")
    parts = name.split("/")
    if len(parts) == 1 and parts[0] in FILES:
        return STATE / parts[0]
    if len(parts) == 2 and parts[0] in FOLDERS and _NAME.match(parts[1]):
        return STATE / parts[0] / parts[1]
    raise ValueError(f"{name!r} is not a data file this API serves (GET /api/state-files lists them)")


def listing() -> dict:
    files = []
    for n, what in FILES.items():
        p = STATE / n
        files.append({"name": n, "about": what, "exists": p.exists(), "bytes": p.stat().st_size if p.exists() else 0})
    for d, what in FOLDERS.items():
        folder = STATE / d
        for p in sorted(folder.glob("*.json")) if folder.exists() else []:
            files.append({"name": f"{d}/{p.name}", "about": what, "exists": True, "bytes": p.stat().st_size})
    return {"files": files, "folders": [{"name": d, "about": w} for d, w in FOLDERS.items()],
            "rules": "JSON only, 5 MB max per file; every write keeps a backup in state/backups/ (last 20 per file)."}


def read(name: str):
    p = _path(name)
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def write(name: str, data) -> dict:
    p = _path(name)
    # The generic file API remains available, but Fresh setup and enrollment
    # use the same account/Test lock as their dedicated commands.
    if p.parent == STATE and p.name in {"accounts.json", "campaigns.json", "business_state.json"}:
        try:
            from . import state as S
        except ImportError:
            import state as S
        with S.campaigns_lock():
            data = _guard_fresh_write(p, data)
            result = _write(p, name, data)
            if p.name == "accounts.json":
                try:
                    from . import config_loader as C
                except ImportError:
                    import config_loader as C
                C.cfg.cache_clear()
            return result
    return _write(p, name, data)


def _guard_fresh_write(path: Path, data):
    """Validate only Fresh metadata and new/changed Test enrollment scopes."""
    try:
        from . import fresh_accounts as FA
    except ImportError:
        import fresh_accounts as FA
    if path.name == "accounts.json":
        # Include configured legacy accounts when this is the registry's first
        # materialization; they are not newly created Instagram accounts.
        current = {"profiles": FA.read_profiles()}
        return FA.validate_registry_replacement(current, data)
    current = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if path.name == "business_state.json":
        try:
            from . import business_state as BS
        except ImportError:
            import business_state as BS
        BS.validate_activation(current, data)
        return data
    if not isinstance(current, dict) or not isinstance(data, dict):
        raise ValueError("campaigns.json must contain an object")
    before, after = current.get("campaigns", []), data.get("campaigns")
    if not isinstance(before, list) or not isinstance(after, list):
        raise ValueError("campaigns.json must contain a campaigns list")
    if any(not isinstance(row, dict) or not row.get("id") for row in before + after):
        raise ValueError("campaigns.json has an invalid Test record")
    previous = {row["id"]: row for row in before}
    if len(previous) != len(before) or len({row["id"] for row in after}) != len(after):
        raise ValueError("campaigns.json has duplicate Test IDs")

    def scope(row):
        return (row.get("profile_id"), tuple(row.get("profile_ids") or []),
                row.get("evidence_domain", "reel"), row.get("ofm_stage"))

    for row in after:
        old = previous.get(row["id"])
        if old is None or scope(old) != scope(row):
            FA.require_campaign_ready(row)
    return data


def _write(p: Path, name: str, data) -> dict:
    raw = json.dumps(data, ensure_ascii=False, indent=1)
    if len(raw.encode("utf-8")) > MAX_BYTES:
        raise ValueError("file is larger than 5 MB")
    p.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    if p.exists():
        BACKUPS.mkdir(parents=True, exist_ok=True)
        stem = name.replace("/", "__")
        backup = BACKUPS / f"{stem}.{time.strftime('%Y%m%d-%H%M%S')}.json"
        backup.write_bytes(p.read_bytes())
        old = sorted(BACKUPS.glob(f"{stem}.*.json"))
        for extra in old[:-KEEP]:
            extra.unlink(missing_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(raw, encoding="utf-8")
    os.replace(tmp, p)
    return {"ok": True, "name": name, "bytes": len(raw), "backup": backup.name if backup else None}
