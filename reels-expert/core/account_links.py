"""Every live Instagram account gets its own Stacked tracking link (L04, PC Claude 2026-11-06; Vincent: "let handle 2345").

Money can only be traced to an account (and from there to its Test and Reels) when the account's bio page sends fans through
a Stacked link no other account uses. Every 30 min (reels-account-links.timer) this queues ONE link per live Instagram account
that has none, through the existing queue (core/stacked_links.enqueue -> reels-stacked-link sends it; v145, first real link
already approved). Name "IG @handle" like the existing ones; request_id "auto-ig-link:<account id>" so it is asked once.
Not touched: archived accounts, Facebook / Snapchat rows (their links come from the bonus-channel flow) and bridge pages
(Elle builds an account's page in the bridge editor and points it at the account's link; stacked_net flags a page that uses
another account's link).
Run: python -m core.account_links [--dry]"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
HANDLE = re.compile(r"@([A-Za-z0-9._]{2,30})")
BARE = re.compile(r"\b([a-z0-9._]*[a-z][a-z0-9._]*_[a-z0-9._]+|[a-z0-9_]*\.[a-z0-9._]+)\b")


def handle_of(p: dict) -> str | None:
    for k in ("handle", "username", "ig_handle"):
        v = str(p.get(k) or "").strip().lstrip("@")
        if v:
            return v
    lab = str(p.get("label") or "")
    m = HANDLE.search(lab)
    if m:
        return m.group(1).rstrip(".")
    m = BARE.findall(lab.lower())
    return m[-1] if m else None


def _has_link(p: dict, names: set[str], reqs: list[dict]) -> bool:
    if any(r.get("account_id") == p["id"] and r.get("status") in ("queued", "sending", "created", "unknown") for r in reqs):
        return True
    for m in p.get("stacked_link_match") or []:
        m = str(m or "").strip()
        if m.lower() in names or "/l/" in m or "tl=" in m:
            return True
    return False


def run(dry: bool = False) -> dict:
    import funnels as F
    import stacked_links as SL
    reqs = SL._read().get("requests") or []
    names = {str(r.get("name") or "").strip().lower() for r in reqs if r.get("status") == "created"}
    try:   # the live Stacked link names, from the last NET read (no extra API call)
        sn = json.loads((ROOT / "state" / "stacked_net.json").read_text(encoding="utf-8"))
        names |= {str(r.get("link") or "").strip().lower() for r in sn.get("by_link") or []}
    except (OSError, ValueError):
        pass
    out = {"queued": [], "skipped": [], "have": []}
    for p in F.profiles(include_archived=False, include_bonus=False):
        if p.get("platform") != "instagram" or p.get("archived") or p.get("discarded") or p.get("bonus_of"):
            continue
        if _has_link(p, names, reqs):
            out["have"].append(p["id"])
            continue
        h = handle_of(p)
        if not h:
            out["skipped"].append({"account": p["id"], "why": "no @handle in the account record"})
            continue
        name = f"IG @{h}"
        if name.lower() in names:
            out["skipped"].append({"account": p["id"], "why": f"a Stacked link named {name} already exists: map it in accounts.json"})
            continue
        if dry:
            out["queued"].append({"account": p["id"], "name": name, "dry": True})
            continue
        try:
            r = SL.enqueue(p["id"], request_id=f"auto-ig-link:{p['id']}", name=name, actor="account_links (L04)")
            out["queued"].append({"account": p["id"], "name": name, "status": r.get("status"), "replayed": r.get("replayed")})
        except ValueError as exc:
            out["skipped"].append({"account": p["id"], "why": str(exc)[:200]})
    return out


if __name__ == "__main__":
    print(json.dumps(run(dry="--dry" in sys.argv), indent=1))
