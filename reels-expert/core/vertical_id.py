"""Canonical Vertical / Legacy Cluster ID helpers (p0b-verticals-1204).

Supports both modern Vertical IDs (V-1, V1 -> V-1) and legacy Cluster IDs (C5, NC9)
without breaking any existing pipeline contract.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERTICALS_PATH = ROOT / "state" / "verticals.json"

# Leading ID match (used on explicit cluster/vertical fields like "V-1 · Name", "V1", "c5 doorstep", "NC9")
ID_MATCH_RE = re.compile(r"^\s*(V-?\d+|N?C\d+)(?!\d)", re.I)
# Free-text ID search (requires hyphen for V-N so "V2" test versions in prose are not misread as V-2)
ID_SEARCH_RE = re.compile(r"\b(V-\d+|N?C\d+)\b", re.I)
# Exact full-token check
ID_FULL_RE = re.compile(r"^(?:V-?\d+|N?C\d+)$", re.I)
# Watchlist tag: "source_for: V-1, C5, NC9" (stops at non-id punctuation / newlines)
SOURCE_FOR_RE = re.compile(r"source_for\s*:\s*([A-Za-z0-9,\s-]+)", re.I)


def _canon(tok: str) -> str:
    t = tok.strip().upper()
    if t.startswith("V") and not t.startswith("V-"):
        return "V-" + t[1:]
    return t


def norm_id(raw) -> str | None:
    """Normalize a vertical or legacy cluster id ('V-1', 'V1', 'v-1 · Foo', 'c5', 'NC9', dict) -> 'V-1' | 'C5' | 'NC9' | None."""
    if isinstance(raw, dict):
        if "strategy_cluster" in raw:
            raw = raw.get("strategy_cluster")
        if isinstance(raw, dict):
            raw = raw.get("id") or raw.get("cluster_id") or raw.get("label")
    if raw is None:
        return None
    m = ID_MATCH_RE.match(str(raw))
    return _canon(m.group(1)) if m else None


def search_id(text) -> str | None:
    """Find the first vertical (V-N) or legacy cluster (CN / NCN) id in free text."""
    m = ID_SEARCH_RE.search(str(text or ""))
    return _canon(m.group(1)) if m else None


def findall_ids(text) -> list[str]:
    """Return deduplicated vertical/cluster ids found in free text, preserving order."""
    out: list[str] = []
    for m in ID_SEARCH_RE.findall(str(text or "")):
        c = _canon(m)
        if c not in out:
            out.append(c)
    return out


def is_vertical_id(raw) -> bool:
    """True when raw is an exact vertical or legacy cluster id ('V-1', 'V1', 'C5', 'NC9')."""
    return bool(ID_FULL_RE.match(str(raw or "").strip()))


def parse_source_for(text) -> list[str]:
    """Parse 'source_for: V-1, C5, NC9' tags from watchlist creator notes -> deduplicated canonical IDs."""
    out: list[str] = []
    for m in SOURCE_FOR_RE.findall(str(text or "")):
        for part in m.split(","):
            cid = norm_id(part)
            if cid and cid not in out:
                out.append(cid)
    return out


def approved_verticals(path: Path | None = None) -> dict[str, dict]:
    """Read state/verticals.json['approved'] -> {canonical_id: entry_dict}."""
    p = path or VERTICALS_PATH
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    app = data.get("approved") if isinstance(data, dict) else None
    if not isinstance(app, dict):
        return {}
    out: dict[str, dict] = {}
    for k, v in app.items():
        if isinstance(v, dict):
            cid = norm_id(k) or str(k).strip().upper()
            out[cid] = v
    return out
