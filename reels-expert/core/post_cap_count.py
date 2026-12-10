"""launch1202 CNT (C-PO01; Vincent Dec 1: "every part shows its feedback loop"): Reels posted per Instagram account per New York
day, counted against the cap (R-POST-CAP, read by core/autopost.post_cap; 4 today). The cap itself is enforced where slots are
picked (autopost.next_slot); this is the feedback that shows when an account ran AT or OVER it.

  count(posts, cap, now) -> {"cap", "rows": [{account, day, posted, planned, cap, state}]}   pure
      posted  = Reel rows that went to Zernio (uploading / sent / scheduled / published / unknown), on the New York day they went
      planned = queued Reel rows, on the New York day of their slot
      state   = "over" posted > cap | "at" posted == cap | "planned over" posted + planned > cap | "ok" | "no cap" (no cap live)
  run(cap) writes state/autopost_cap_count.json (the last BACK days and the next AHEAD days) and one card per account-day that went
  over the cap (never twice). Called by core/autopost.run every 15 minutes; it never holds or moves a post."""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "state" / "autopost_cap_count.json"   # matches the autopost.* store in core/store_register
NY = ZoneInfo("America/New_York")
WENT = ("uploading", "sent", "scheduled", "published", "unknown")
BACK, AHEAD = 14, 7   # TARGET: days kept in the log


def _ts(v):
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def count(posts: list, cap, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(NY).date()
    cells: dict = {}
    for p in posts or []:
        if not isinstance(p, dict) or p.get("kind") == "bonus" or not p.get("profile_id"):
            continue
        if p.get("trial"):   # picker-1202: a Trial Reel counts against the trial number (send_gate), never the normal cap
            continue
        st = p.get("status")
        if st in WENT:
            t, key = _ts(p.get("published_at") or p.get("sent_at") or p.get("scheduled_for") or p.get("at")), "posted"
        elif st == "queued":
            t, key = _ts(p.get("scheduled_for")), "planned"
        else:
            continue
        if t is None:
            continue
        day = t.astimezone(NY).date()
        if not today - timedelta(days=BACK) <= day <= today + timedelta(days=AHEAD):
            continue
        c = cells.setdefault((str(p["profile_id"]), day.isoformat()), {"posted": 0, "planned": 0})
        c[key] += 1
    rows = []
    for (acct, day), c in sorted(cells.items()):
        if not cap:
            state = "no cap"
        elif c["posted"] > cap:
            state = "over"
        elif c["posted"] == cap:
            state = "at"
        elif c["posted"] + c["planned"] > cap:
            state = "planned over"
        else:
            state = "ok"
        rows.append({"account": acct, "day": day, **c, "cap": cap, "state": state})
    return {"cap": cap, "rows": rows}


def label(account: str) -> str:
    """The account's plain name (its label or handle), never the id (no codes on the Board). Falls back to the id."""
    try:
        import reel_post as RP
        a = RP._accounts().get(account) or {}
        return str(a.get("label") or ("@" + str(a["ig_handle"]) if a.get("ig_handle") else "") or account)
    except Exception:  # noqa: BLE001
        return account


def _card(row: dict) -> None:
    try:
        import problems as PB
    except ImportError:
        from core import problems as PB
    PB.log(title=f"{label(row['account'])} posted {row['posted']} Reels on {row['day']} (New York): over the cap of {row['cap']}",
           owner="ceo", kind="other", severity="normal", raised_by="Posting cap count (core/post_cap_count, launch1202)",
           actor="core/post_cap_count", details="R-POST-CAP allows " + str(row["cap"]) + " Reels per account per New York day. "
           "Look at what posted that day (state/reel_posts.json) and why the slot pick let it through.",
           key=f"post-cap-over-{row['account']}-{row['day']}", merge="exact")


def run(cap, posts: list | None = None, now: datetime | None = None, dry: bool = False) -> dict:
    now = now or datetime.now(timezone.utc)
    path, cards = FILE, True
    if posts is None:
        import reel_post as RP
        posts = RP._read()["posts"]
        # beside the posts file: a caller whose posts file is a temp file (a test) keeps its count in temp too, and makes no card
        path = Path(RP.STATE).parent / FILE.name
        cards = Path(RP.STATE).resolve() == (ROOT / "state" / "reel_posts.json").resolve()
    out = count(posts, cap, now)
    try:
        prev = json.loads(path.read_text(encoding="utf-8"))
        told = set(prev.get("carded") or []) if isinstance(prev, dict) else set()
    except (OSError, ValueError):
        told = set()
    new = [r for r in out["rows"] if r["state"] == "over" and f"{r['account']}|{r['day']}" not in told]
    out["at"] = now.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    out["over"] = [f"{r['account']}|{r['day']}" for r in out["rows"] if r["state"] == "over"]
    if dry:
        return {**out, "would_card": [f"{r['account']}|{r['day']}" for r in new]}
    for r in new if cards else []:
        try:
            _card(r)
            told.add(f"{r['account']}|{r['day']}")
        except Exception:  # noqa: BLE001  the count is written whatever the card does
            pass
    out["carded"] = sorted(told)[-200:]
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".autopost_cap_count.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)
    return {k: out[k] for k in ("cap", "over", "at")}
