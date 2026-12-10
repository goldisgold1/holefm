"""label_corrections (COO HUD plan Task 15, Nov 22): owner relabels of a Reel's cluster, and the Reels fuel bars.

Vincent Nov 22 (mockup v3, "Approve, build it"): the Analyst labels every Reel by itself and stays the only automatic writer.
Vincent or Elle may Relabel a Reel on Sourcing when the Analyst misses: the correction is recorded with who, when and why, wins
over the Analyst's label for good, and the newest corrections are shown to the Analyst as examples (core/reel_labels.prompt).

Where the Analyst's pick lives (checked Nov 22): state/reel_labels.json labels[<code>].cluster_guess (1,086 of 1,891 rows carry
one; "new" = no cluster matched). There is no `cluster` field. This module NEVER writes that file: corrections go to their own
append-only log state/label_corrections.jsonl, one JSON object per line {"code","from","to","by","at","why"}.

fuel(view) turns core/supply_refill.view() into the "needs fuel now" bars of the COO HUD (Sourcing -> Reels).
"""
from __future__ import annotations

import fcntl
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORE = Path(os.environ.get("LABEL_CORRECTIONS_DIR") or ROOT / "state") / "label_corrections.jsonl"
PEOPLE = ("Vincent", "Elle")
CODE_RE = re.compile(r"^[A-Za-z0-9_-]{5,40}$")
FUEL_STATES = ("needs fuel now", "low", "full")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _norm(c) -> str | None:
    s = str(c or "").strip().upper()
    return s or None


def read_rows() -> list[dict]:
    """Every correction, oldest first. A broken line is skipped (never the whole log)."""
    try:
        text = STORE.read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    for line in text.splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and r.get("code") and r.get("to"):
            out.append(r)
    return out


def _live_clusters() -> set:
    import sourcing as SO
    return {str(c["id"]).upper() for c in SO.clusters()}


def relabel(person: str, code: str, cluster: str, why: str, analyst_cluster: str | None, live: set | None = None) -> dict:
    """Vincent or Elle only. `cluster` must be a live cluster of the bank; `why` 3+ characters. Appends one line."""
    if person not in PEOPLE:
        raise PermissionError("only Vincent or Elle relabel a Reel")
    code = str(code or "").strip()
    if not CODE_RE.match(code):
        raise ValueError("unknown Reel")
    to = _norm(cluster)
    live = {str(x).upper() for x in (live if live is not None else _live_clusters())}
    if not to or to not in live:
        raise ValueError(f"{cluster or 'that'} is not a live cluster")
    why = " ".join(str(why or "").split())
    if len(why) < 3:
        raise ValueError("say why in a few words (3+ characters)")
    cur = effective(code, analyst_cluster)["cluster"]
    if cur and cur.upper() == to:
        raise ValueError(f"it is already {to}")
    row = {"code": code, "from": _norm(cur) if cur and cur != "new" else (cur or None), "to": to, "by": person, "at": _now(),
           "why": why[:300]}
    STORE.parent.mkdir(parents=True, exist_ok=True)
    with open(STORE, "a", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())
    return {"ok": True, "correction": row, "effective": effective(code, analyst_cluster)}


def latest(rs: list | None = None) -> dict:
    """code -> its newest correction."""
    out: dict = {}
    for r in (rs if rs is not None else read_rows()):
        out[str(r["code"])] = r
    return out


def effective(code: str, analyst_cluster: str | None, rows: list | None = None, _latest: dict | None = None) -> dict:
    """{"cluster", "by": "Analyst" | person, "was"}: the newest correction wins over the Analyst's label; a later Analyst re-read
    does not undo it (`was` = what the Analyst says now)."""
    lt = _latest if _latest is not None else latest(rows)
    c = lt.get(str(code or ""))
    if c:
        return {"cluster": c["to"], "by": c.get("by") or "owner", "was": analyst_cluster or None}
    return {"cluster": analyst_cluster, "by": "Analyst", "was": None}


def examples(limit: int = 10, rows: list | None = None) -> list[str]:
    """The newest corrections, one line per Reel, newest first, for the Analyst's prompt."""
    seen, out = set(), []
    for r in reversed(rows if rows is not None else read_rows()):   # the log is append-only: last line = newest
        if str(r["code"]) in seen:
            continue
        seen.add(str(r["code"]))
        out.append(f"{r['code']}: not {r.get('from') or 'new'}, it is {r['to']} ({r.get('why') or ''})")
    return out[:max(0, int(limit))]


def _nice(name) -> str:
    s = str(name or "").replace("_", " ").strip()
    return re.sub(r"\b(pov|us|cta|ugc)\b", lambda m: m.group(1).upper(), s)


def _state(have: int, need: int) -> str:
    if have < need:
        return "needs fuel now"
    if have < 1.5 * need:
        return "low"
    return "full"


def fuel(view: dict | None) -> list[dict]:
    """supply_refill.view() -> one bar per cluster: the next Stage A clusters (`next`: have / need) and the Production clusters
    (`production`: fresh / need). Short ones first, then low, then full; the view's own order inside each."""
    view = view or {}
    out = []
    for s in view.get("next") or []:
        have, need = int(s.get("have") or 0), int(s.get("need") or 14)
        out.append({"cluster": s.get("cluster"), "name": _nice(s.get("name")), "have": have, "need": need, "kind": "stage_a",
                    "state": _state(have, need)})
    for s in view.get("production") or []:
        have, need = int(s.get("fresh") or 0), int(s.get("need") or 14)
        out.append({"cluster": s.get("cluster"), "name": _nice(s.get("name")), "have": have, "need": need, "kind": "production",
                    "state": _state(have, need)})
    return sorted(out, key=lambda r: FUEL_STATES.index(r["state"]))
