"""v182 (Vincent, direct chat 2026-10-26 17:36 ICT: "we are not making any C10 jobs"): clusters excluded from job creation.

state/job_exclusions.json lists the clusters no new work may be made for. The cluster definitions are not changed: an
excluded cluster is skipped by the ranking (next_test.rank_clusters, so R10, the hourly Stage A cards and the cluster
picks never choose it), refused by Stage A creation (test_reels.cmd_stage_a), by the planned test cards
(auto_tests.set_planned) and by the work-planning board for job-making cards, and the dot-bridge refuses a Reel job for it
(the bridge reads the same file). Removing a cluster from the file lifts the exclusion; only the owner's own words do that.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "state" / "job_exclusions.json"
# The dot-bridge service cannot read /home (systemd InaccessiblePaths): it reads this mirror, refreshed by mirror() on
# every hourly autopilot run (and at deploy).
MIRROR = Path("/var/lib/dot-bridge/job_exclusions.json")
_TOKEN = re.compile(r"\bC\d{1,3}\b")


def _load() -> dict:
    try:
        d = json.loads(FILE.read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def clusters() -> dict:
    """{cluster_id: {"by", "words", "at"}} for every cluster excluded from job creation."""
    return {str(k).upper(): v for k, v in (_load().get("no_job_clusters") or {}).items()}


def cluster_id(value) -> str | None:
    """'C10', 'c10', 'C10 · Small Gesture', {'id': 'C10', ...} -> 'C10'."""
    if isinstance(value, dict):
        value = value.get("id") or value.get("cluster_id")
    if value is None:
        return None
    m = _TOKEN.match(str(value).strip().upper())
    return m.group(0) if m else None


def excluded(value) -> str | None:
    """The reason when this cluster is excluded from job creation, else None."""
    cid = cluster_id(value)
    row = clusters().get(cid) if cid else None
    if row is None:
        return None
    return f"cluster {cid} is excluded from job creation ({row.get('by') or 'owner'}: \"{row.get('words') or ''}\")"


def check(value):
    """Raise ValueError when the cluster is excluded from job creation."""
    why = excluded(value)
    if why:
        raise ValueError(why)


def mentioned(text: str) -> list[str]:
    """Excluded clusters named anywhere in a text (a card title or details)."""
    ex = clusters()
    return sorted({t for t in _TOKEN.findall(str(text or "").upper()) if t in ex})


def held_tests() -> dict:
    """v184 (Vincent, direct chat 2026-10-26 19:00 ICT: "No pause that"): {test_id: {"by", "words", "at", "reason"}} for
    every Test on hold: the hourly autopilot plans nothing for it and the dot-bridge refuses its Reel jobs."""
    return {str(k).lower(): v for k, v in (_load().get("no_job_tests") or {}).items()}


def test_held(test_id) -> str | None:
    """The reason when this Test is on hold, else None."""
    row = held_tests().get(str(test_id or "").strip().lower())
    if row is None:
        return None
    return f"Test {test_id} is on hold ({row.get('by') or 'owner'}: \"{row.get('words') or ''}\"; {row.get('reason') or ''})"


def mirror() -> bool:
    """Copy the list to the bridge's own directory when it differs (True when written)."""
    import os
    if not MIRROR.parent.is_dir():
        return False
    text = json.dumps(_load(), indent=1, ensure_ascii=False) + "\n"
    try:
        if MIRROR.is_file() and MIRROR.read_text() == text:
            return False
    except OSError:
        pass
    tmp = MIRROR.with_name(MIRROR.name + ".tmp")
    tmp.write_text(text)
    os.chmod(tmp, 0o644)
    os.replace(tmp, MIRROR)
    return True
