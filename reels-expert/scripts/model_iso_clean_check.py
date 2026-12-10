"""ap1129 D4 (model isolation, read only): how many isolation lines were written since a time, so "two clean days" before the
switch to enforce can be confirmed. Reads state/model_iso_log.jsonl (hole.fm) and the bridge's /var/lib/dot-bridge/model_iso_log.jsonl;
writes nothing, calls nothing.

  .venv/bin/python scripts/model_iso_clean_check.py --since 2026-11-29T12:00:00Z [--json]

Prints the count per place (where) and problem, the first and last time, and CLEAN when there are none. Exit 0 = clean, 1 = lines
found, 2 = a log could not be read. Note: each log keeps its last 2000 lines, so a count over 2000 is "at least"."""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGS = (Path(os.environ.get("MODEL_ISO_STATE_DIR") or ROOT / "state") / "model_iso_log.jsonl",
        Path(os.environ.get("MODEL_ISO_BRIDGE_LOG") or "/var/lib/dot-bridge/model_iso_log.jsonl"))


def _t(s) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def count(since: datetime, logs=LOGS) -> dict:
    out = {"since": since.strftime("%Y-%m-%dT%H:%M:%SZ"), "lines": 0, "by": {}, "first": None, "last": None, "unreadable": [], "missing": []}
    for p in logs:
        try:
            text = Path(p).read_text(encoding="utf-8")
        except FileNotFoundError:
            out["missing"].append(str(p))
            continue
        except OSError as exc:
            out["unreadable"].append(f"{p}: {type(exc).__name__}")
            continue
        for line in text.splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            t = _t(r.get("at"))
            if t is None or t < since:
                continue
            k = f"{Path(p).parent.name}:{r.get('where')}: {str(r.get('problem'))[:90]}"
            out["by"][k] = out["by"].get(k, 0) + 1
            out["lines"] += 1
            at = t.strftime("%Y-%m-%dT%H:%M:%SZ")
            out["first"] = min(out["first"] or at, at)
            out["last"] = max(out["last"] or at, at)
    out["clean"] = out["lines"] == 0 and not out["unreadable"]
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", required=True, help="UTC time, e.g. 2026-11-29T12:00:00Z")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    since = _t(a.since)
    if since is None:
        print("--since is not a time")
        return 2
    r = count(since)
    if a.json:
        print(json.dumps(r, indent=1))
    else:
        print(f"isolation lines since {r['since']}: {r['lines']}" + (f" (first {r['first']}, last {r['last']})" if r["lines"] else ""))
        for k, n in sorted(r["by"].items(), key=lambda x: -x[1]):
            print(f"  {n:6}  {k}")
        for u in r["unreadable"]:
            print("  UNREADABLE", u)
        for m in r["missing"]:
            print("  (no log yet)", m)
        print("CLEAN" if r["clean"] else "NOT CLEAN")
    return 0 if r["clean"] else (2 if r["unreadable"] else 1)


if __name__ == "__main__":
    sys.exit(main())
