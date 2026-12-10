"""[Coder 2026-11-05] Elle's per-item approval for Stories (COS operating decision, Nov 5 ~23:15 ICT).

state/story_approvals.json = {"items": {inspo_id: rec}, "masters": {sha: rec}, "log": [...]}
rec = {"by": "Elle (via Rosie)", "words": <Elle's exact words>, "at_ict": "...", "caller": "Rosie"}
- the image feed (core/story_image_feed.py) only takes APPROVED library items;
- stories-run (core/repost_pipeline.py) and the Pixel plan (core/pixel_stories.py) only use APPROVED masters (hold still wins).
Nothing is approved by default. Separate file so the Story-library scraper and the masters writer never overwrite it.
[PC Claude 2026-11-08] R-COO-CONTENT-OK (Vincent ~11:30 ICT): a MASTER posts only after Elle (or Vincent) approves its media tool
BOTH version in HoleBot Review -> Stories (core/content_ok.py). A master record here is kept as history only and no longer makes
a Story postable; items (the inspo library) are unchanged.

CLI: python3 core/story_approvals.py status
     python3 core/story_approvals.py approve item|master <id>... --words "<Elle's exact words>" [--caller Rosie]
     python3 core/story_approvals.py clear   item|master <id>... [--caller Rosie]
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
PATH = ROOT / "state" / "story_approvals.json"
LOCK = ROOT / "state" / ".story_approvals.lock"
ID = re.compile(r"^[A-Za-z0-9_.:@-]{3,120}$")
APPROVER = "Elle (via Rosie)"


def load() -> dict:
    try:
        d = json.loads(PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("items", {}); d.setdefault("masters", {}); d.setdefault("log", [])
    return d


def item_approved(inspo_id: str, d: dict | None = None) -> bool:
    return str(inspo_id) in (d or load())["items"]


def master_approved(sha: str, d: dict | None = None) -> bool:
    return str(sha) in (d or load())["masters"]


def _save(d: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=PATH.parent, prefix=".story_approvals.")
    with os.fdopen(fd, "w") as f:
        json.dump(d, f, indent=1)
    os.chmod(tmp, 0o644)
    os.replace(tmp, PATH)


def _known(kind: str, ids: list[str]) -> list[str]:
    if kind == "item":
        idx = json.loads(Path("/var/lib/story-inspo/index.json").read_text(encoding="utf-8"))
        known = {i.get("id") for i in idx.get("items") or []}
    else:
        known = set(json.loads((ROOT / "state" / "repost_pipeline.json").read_text(encoding="utf-8")).get("story_masters") or {})
    return [i for i in ids if i not in known]


def change(action: str, kind: str, ids: list[str], words: str = "", caller: str = "Rosie") -> dict:
    if kind not in ("item", "master") or action not in ("approve", "clear"):
        raise ValueError("kind item|master, action approve|clear")
    bad = [i for i in ids if not ID.fullmatch(i)]
    if bad or not ids:
        raise ValueError(f"bad ids: {bad or 'none given'}")
    if action == "approve" and not words.strip():
        raise ValueError("approve needs --words with Elle's exact words")
    unknown = _known(kind, ids)
    if unknown:
        raise ValueError(f"unknown {kind} ids: {unknown}")
    now_ict = datetime.now(ZoneInfo("Asia/Bangkok")).strftime("%Y-%m-%d %H:%M ICT")
    key = "items" if kind == "item" else "masters"
    with open(LOCK, "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = load()
        for i in ids:
            if action == "approve":
                d[key][i] = {"by": APPROVER, "words": words.strip()[:500], "at_ict": now_ict, "caller": caller[:40]}
            else:
                d[key].pop(i, None)
        d["log"] = (d["log"] + [{"at_ict": now_ict, "action": action, "kind": kind, "ids": ids, "caller": caller[:40],
                                 "words": words.strip()[:500]}])[-2000:]
        _save(d)
    out = {"ok": True, "action": action, "kind": kind, "ids": ids, **counts()}
    if kind == "master":   # R-COO-CONTENT-OK (2026-11-08)
        out["note"] = ("Saved as history only: a Story posts after Elle approves its media tool BOTH version in HoleBot Review -> "
                       "Stories (bot.holeacquisition.com/review/#stories), R-COO-CONTENT-OK")
    return out


def counts() -> dict:
    d = load()
    try:
        items = json.loads(Path("/var/lib/story-inspo/index.json").read_text(encoding="utf-8")).get("items") or []
        n_items = len(items)
    except (OSError, ValueError):
        n_items = None
    try:
        masters = json.loads((ROOT / "state" / "repost_pipeline.json").read_text(encoding="utf-8")).get("story_masters") or {}
    except (OSError, ValueError):
        masters = {}
    live = [k for k, m in masters.items() if not m.get("hold")]
    return {"items_approved": len(d["items"]), "items_total": n_items,
            "masters_approved": sum(1 for k in live if k in d["masters"]), "masters_usable": len(live),
            "masters_held": len(masters) - len(live)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="story_approvals")
    ap.add_argument("cmd", choices=["status", "approve", "clear"])
    ap.add_argument("kind", nargs="?", choices=["item", "master"])
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--words", default="")
    ap.add_argument("--caller", default="Rosie")
    a = ap.parse_args(argv)
    try:
        out = counts() if a.cmd == "status" else change(a.cmd, a.kind or "", a.ids, a.words, a.caller)
        if a.cmd == "status":
            d = load()
            out["approved_items"] = sorted(d["items"])[:200]
            out["approved_masters"] = sorted(d["masters"])[:200]
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)[:300]}))
        return 1
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
