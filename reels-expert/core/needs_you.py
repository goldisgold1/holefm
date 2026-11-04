"""v234 "Needs you" box (task_v234; Vincent 2026-10-29 08:28 ICT "theres so many widget on the conquer but i feel like we need
to merge or cut, cause u added the decisiom card is good but is so ugly im tellijg u i need a bird eye view so lets audit what
meeded"; 08:35 ICT "Ok rebuild it build a coo vers for elle as wrll"; bot questions must not be vague).

One merged list per owner (ceo = Vincent, coo = Elle) from the SAME records as v230/v231: state/problems.json (Problems +
Inbox questions) and the daily decision card. Read-only here; answers still go through the v230 path (dashboard Inbox answer ->
problems.update -> owning agent). The only write is auto_triage's existing route-card step (rewrite asks to the raiser).

Blockers (blocker / physical / lock kinds) come first, then Decisions. A Decision is shown to its owner only when it has all of
  (a) what happened  - details, 1-2 plain sentences (we show the first two)
  (b) 2-3 options    - asks_for, answered in place
  (c) recommendation - the COS / raiser recommendation, marked
  (d) what changes   - a what_changes field, or option / detail text that says what follows the answer
A Decision missing any of these is "Needs rewrite: missing <what>": shown only to its raiser (System page count + a route card
through the v230 triage path). The record is never deleted or answered. Sorted by deadline, then impact (severity)."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc
BLOCKER_KINDS = ("blocker", "physical", "lock")
SEV_RANK = {"critical": 0, "high": 1, "normal": 2, "low": 3}
# (d) "what changes": words that say what follows an answer
_CHANGE = re.compile(r"(\bwhat changes\b|\bso (that )?\w|\bthen\b|->|→|\bmeans\b|\bunblocks?\b|\bstarts?\b|\bstops?\b|\bkeeps?\b|"
                     r"\bif (yes|no|you)\b|\bwill\b|\bcan (post|run|start)\b|\bnext\b)", re.I)
_CAMP = re.compile(r"\bcamp_\d{3,8}\b")
_SENT = re.compile(r"(?<=[.!?])\s+")
_TAG = re.compile(r"^(Q\d+ \([A-Z_]+\)\.\s*|OWNER:[^.]*\.\s*|v\d+ \([^)]*\):\s*)")


def _ts(v):
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).astimezone(UTC)
    except Exception:  # noqa: BLE001
        return None


def plain(text: str, names: dict | None = None) -> str:
    """No Test IDs in visible text: camp_00XX -> its readable name (account · idea · date) or 'the test'."""
    names = names or {}
    return _CAMP.sub(lambda m: names.get(m.group(0)) or "the test", str(text or ""))


def what_happened(p: dict, names: dict | None = None) -> str:
    d = _TAG.sub("", str(p.get("details") or "").strip().replace("\n", " "))
    d = re.sub(r"\s+", " ", d)
    s = [x for x in _SENT.split(d) if x.strip()][:2]
    out = plain(" ".join(s), names)
    return out if len(out) <= 220 else out[:217].rsplit(" ", 1)[0] + "…"


def is_blocker(p: dict) -> bool:
    return str(p.get("kind") or "") in BLOCKER_KINDS and not (p.get("asks_for") and len(p.get("asks_for")) >= 2)


def missing(p: dict) -> list:
    """What a Decision lacks among (a)-(d); [] = complete. Blockers only need a title + what happened."""
    out = []
    if len(str(p.get("details") or "").strip()) < 12:
        out.append("what happened")
    if is_blocker(p):
        return out
    opts = [o for o in (p.get("asks_for") or []) if str(o).strip()]
    if len(opts) < 2:
        out.append("2-3 options")
    if not str(p.get("recommendation") or "").strip():
        out.append("recommendation")
    wc = str(p.get("what_changes") or "").strip()
    if not wc and not _CHANGE.search(" ".join([str(p.get("title") or "")] + [str(o) for o in opts] + [str(p.get("recommendation") or "")])):
        out.append("what changes")
    return out


_W = re.compile(r"[a-z0-9$]+")


def _best_option(rec: str, opts: list):
    """The option the recommendation picks (word overlap), or None when it is not clearly one of them."""
    rw = set(_W.findall(str(rec or "").lower())) - {"the", "a", "on", "then", "it", "to", "first", "now", "of", "and"}
    best, score = None, 0.0
    for i, o in enumerate(opts):
        ow = set(_W.findall(o.lower())) - {"the", "a", "on", "then", "it", "to", "first", "now", "of", "and"}
        if not ow or not rw:
            continue
        sc = len(ow & rw) / len(ow)
        if sc > score:
            best, score = i, sc
    return best if score >= 0.5 else None


def _due_key(p: dict):
    d = p.get("due") or "9999-12-31"
    return (d, SEV_RANK.get(p.get("severity") or "normal", 2), str(p.get("created_at") or ""))


def card(p: dict, names: dict | None = None) -> dict:
    opts = [plain(o, names) for o in (p.get("asks_for") or []) if str(o).strip()][:3]
    rec = plain(p.get("recommendation") or "", names)
    rec_i = _best_option(rec, opts)
    wc = plain(p.get("what_changes") or "", names)
    if not wc:
        m = re.search(r"\bso (that )?(.+)$", plain(p.get("title"), names), re.I)
        wc = ("So " + m.group(2)) if m else next((x for x in [rec] + opts if _CHANGE.search(x or "")), "")
    created = _ts(p.get("source_at") or p.get("created_at"))
    return {"id": p["id"], "kind": "blocker" if is_blocker(p) else "decision", "title": plain(p.get("title"), names)[:200],
            "what_happened": what_happened(p, names), "options": opts, "recommendation": rec[:300], "recommended_option": rec_i,
            "what_changes": wc[:300], "owner": p.get("owner"), "raised_by": p.get("raised_by") or "", "severity": p.get("severity") or "normal",
            "due": p.get("due"), "status": p.get("status"), "count": int(p.get("count") or 1),
            "asked_ict": created.astimezone(ICT).strftime("%a %b %-d %H:%M ICT") if created else None,
            "answer": p.get("answer"), "test_ref": (p.get("links") or {}).get("test_id") and "test" or None}


def build(problems: list, owner: str, names: dict | None = None) -> dict:
    """The merged box for one owner: blockers first, then complete decisions; vague decisions go to needs_rewrite."""
    mine = [p for p in problems if p.get("owner") == owner and p.get("status") == "open"]
    blockers, decisions, rewrite = [], [], []
    for p in sorted(mine, key=_due_key):
        miss = missing(p)
        if miss:
            rewrite.append({"id": p["id"], "title": plain(p.get("title"), names)[:200], "raiser": p.get("raised_by") or "unknown",
                            "missing": miss, "reason": f"Needs rewrite: missing {', '.join(miss)}", "owner": owner})
            continue
        (blockers if is_blocker(p) else decisions).append(card(p, names))
    return {"owner": owner, "blockers": blockers, "decisions": decisions, "needs_rewrite": rewrite,
            "count": len(blockers) + len(decisions), "rewrite_n": len(rewrite),
            "empty_text": "Nothing needs you" if not (blockers or decisions) else None}


def rewrite_route_tasks(problems: list, bot_of) -> list:
    """Route-card specs for auto_triage step_route_tasks (existing v230 path): one per vague open decision, to its raiser."""
    out = []
    for owner in ("ceo", "coo"):
        for r in build(problems, owner)["needs_rewrite"]:
            who = bot_of(r["raiser"]) or "chief"
            out.append({"owner": who, "key": f"v234-rw-{r['id']}",
                        "title": f"Needs rewrite: {r['title'][:150]}",
                        "details": (f"{r['reason']}. {'Vincent' if owner == 'ceo' else 'Elle'} does not see this ask until it has: what happened"
                                    f" (1-2 sentences), 2-3 options, your recommendation, and what changes with each answer. Re-raise it with"
                                    f" problems_log (same title merges) or close it if it is no longer needed. Problem {r['id']}"
                                    f" (record kept, nothing answered). Rule: task_v234 Needs you box.")})
    return out
