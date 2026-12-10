"""format_resort (ap1129 BACKLOG 3, Vincent accepted "go with ur pick" Nov 29, ledger 3.3): re-sort the Reels the label reader put
in its catch-all "other" into the CLOSED format list of R-FORMAT-LEVEL (Talking to camera, Skit, Mirror selfie, Dance or lip-sync).
Anything still unclear stays "other" (= does not fit); the proposed body-led formats (pose, walk, outfit, activity, captions) are
never written: only Vincent adds a format.

Free pass first (no model call): core/format_level.free_sort on fields already on the label, kept strict:
  dance words -> dance; her own speech (sound "talking", 12+ words) -> talking or skit (a man / a date / a POV set-up = skit);
  a voice-over is not "to camera" and stays other.
Paid pass: only through the existing reader (core/reel_labels.tick with codes) and its own spend guards; see paid_candidates().

The reader's labels are never changed. The one file here is state/format_resort.json (one writer: write()). A row counts only
while the label it was made from is still the label (same "at"): a new read wins. core/format_level.format_of_label(lab, code)
reads it.

    python -m core.format_resort counts | free [--write] | paid-list
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import format_level as FL  # noqa: E402

READER_OTHER = "other"
FREE_MOVE = {"dance": "dance", "talking": "talking", "skit": "skit"}   # free-sort buckets that ARE on the closed list
SPEECH_MIN = 12


def path() -> Path:
    return FL.STATE / "format_resort.json"


def _iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def free_pass(labels: dict) -> dict:
    """{code: {format, how, bucket, label_at}} for "other" labels the free sort places on the closed list. Pure."""
    out = {}
    for code, lab in sorted((labels or {}).items()):
        if not isinstance(lab, dict) or lab.get("format") != READER_OTHER:
            continue
        b = FL.free_sort(lab)
        fmt = FREE_MOVE.get(b)
        if not fmt:
            continue
        if fmt in ("talking", "skit") and (str(lab.get("sound_type") or "") != "talking" or FL._speech_words(lab) < SPEECH_MIN):
            continue
        out[code] = {"format": fmt, "how": "free", "bucket": b, "label_at": lab.get("at")}
    return out


_CACHE: dict = {}   # (path, mtime_ns) -> the file; a write changes mtime, so a cached copy is never older than the file


def read() -> dict:
    p = path()
    try:
        key = (str(p), p.stat().st_mtime_ns)
    except OSError:
        return {"rows": {}}
    if key not in _CACHE:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            d = d if isinstance(d, dict) and isinstance(d.get("rows"), dict) else {"rows": {}}
        except (OSError, ValueError):
            d = {"rows": {}}
        _CACHE.clear()
        _CACHE[key] = d
    return _CACHE[key]   # read-only for callers; write() works on a copy


def write(rows: dict, by: str = "PC Claude (ap1129 BACKLOG 3)") -> dict:
    """Merge rows into the file (same code = replaced). Refuses any format that is not on the closed list."""
    for code, r in rows.items():
        if r.get("format") not in FL.FORMATS:
            raise ValueError(f"{code}: {r.get('format')!r} is not on the closed format list")
    d = json.loads(json.dumps(read()))
    d["rows"].update({c: dict(r) for c, r in rows.items()})
    d["rule"] = "R-FORMAT-LEVEL closed list; anything unclear stays other (does not fit)"
    d["at"], d["by"] = _iso(), by
    p = path()
    fd, tmp = tempfile.mkstemp(prefix=".format_resort.", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, sort_keys=True)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)
    return d


def row_for(code, lab) -> str | None:
    """The re-sorted format for this code, or None (no row, or the label was read again since)."""
    if not code or not isinstance(lab, dict) or lab.get("format") != READER_OTHER:
        return None
    r = read()["rows"].get(code)
    if not r or r.get("label_at") != lab.get("at") or r.get("format") not in FL.FORMATS:
        return None
    return r["format"]


def counts(labels: dict) -> dict:
    """The reader's "other" pile: formats before (all does-not-fit) and after the re-sort."""
    pile = {c: l for c, l in (labels or {}).items() if isinstance(l, dict) and l.get("format") == READER_OTHER}
    return {"pile": len(pile), "before": dict(Counter(FL.format_of_label(l) for l in pile.values())),
            "after": dict(Counter(FL.format_of_label(l, c) for c, l in pile.items()))}


def paid_candidates(labels: dict) -> list:
    """Still "other" after the free pass AND too thin to judge or a free-sort does-not-fit: what a re-read could still place.
    Body-led buckets (pose, walk, outfit, activity, captions) are clear already: they stay other, no money spent on them."""
    done = read()["rows"]
    return sorted(c for c, l in (labels or {}).items() if isinstance(l, dict) and l.get("format") == READER_OTHER
                  and c not in done and FL.free_sort(l) in ("too_thin", "does_not_fit"))


def _labels() -> dict:
    import reel_labels as RL
    return RL.load().get("labels") or {}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("counts", "free", "paid-list"))
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args(argv)
    labels = _labels()
    if a.cmd == "free":
        rows = free_pass(labels)
        print(json.dumps({"rows": len(rows), "by_format": dict(Counter(r["format"] for r in rows.values()))}))
        if a.write:
            write(rows)
    elif a.cmd == "paid-list":
        print(json.dumps(paid_candidates(labels)))
    print(json.dumps(counts(labels)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
