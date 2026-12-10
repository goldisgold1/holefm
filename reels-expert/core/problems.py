"""v230 Problems list (CEO / COO) + edge-case-only triage policy (task_v230).

Owner words (Vincent 2026-10-29, ICT):
  06:55 "U call this autopilot but things pile up what the fuck"
  06:56 "Why dont u builf system to handle them urself jesus christ"
  07:05 "1) when we encounter a problem add that to the list , make a ceo and coo list on all view we see both on ceo we only
         see mine and coo u see hers 2)immeditealy add that to calendar and our self to do list and war maps 3) when we solve it
         u check it off make it a skill for u and rosie 4) only edge case for us like blocker and physical thing make it all
         autopilot at this poimt i dont wanma chase you 5) ..."

Store: state/problems.json {revision, updated_at, problems: [...]} (one fcntl lock, atomic writes via problems.json.tmp).
A problem = {id, key, fingerprint, title, details, owner ceo|coo, raised_by, kind, asks_for, recommendation, severity,
             status open|solved|parked, due, links{test_id, profile_id, ec_id, exception_n, weekly_task_id}, also[], count,
             created_at, updated_at, solved_at, resolution_note, solved_by, answer{text, by, at_utc, at_ict},
             cal_event_id, self_task_id, war_map_id, sync{...}, history[]}.
Linked items (Calendar / Self to-do / War Map) are created and checked off by problem_links.py (root timer, every minute,
and at once by the path unit on every write); this module only records what each one should be ("want").
Every automatic step (dedupe, auto-close, route, expiry, bump, park) is one line in state/auto_triage_audit.jsonl.
Never: answers an owner decision, changes rule values / caps / switches / mappings / logins / Brand Core, spends."""
from __future__ import annotations

import builtins
import copy
import fcntl
import hashlib
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
PATH = STATE / "problems.json"
LOCK = STATE / ".problems.lock"
AUDIT = STATE / "auto_triage_audit.jsonl"
POLICY = STATE / "auto_approve_policy.json"
ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc
OWNERS = ("ceo", "coo")
KINDS = ("blocker", "physical", "decision", "signing", "spend", "lock", "other")
SEVERITY = ("low", "normal", "high", "critical")
OWNER_V230 = 'Vincent 2026-10-29 07:05 ICT "only edge case for us like blocker and physical thing make it all autopilot"'
OWNER_LABEL = {"ceo": "Vincent (CEO)", "coo": "Elle (COO)"}


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def ict_text(at: str | None = None) -> str:
    d = _ts(at) or datetime.now(UTC)
    return d.astimezone(ICT).strftime("%Y-%m-%d %H:%M ICT")


def _ts(v):
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except ValueError:
        return None


def _clean(s, n=2000) -> str:
    return re.sub(r"[ \t]+", " ", str(s or "")).strip()[:n]


# ---------------------------------------------------------------- store
def _empty() -> dict:
    return {"schema": 1, "revision": 0, "updated_at": None, "problems": []}


def _read() -> dict:
    try:
        d = json.loads(PATH.read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("problems"), list):
            return d
    except (OSError, ValueError):
        pass
    return _empty()


def _write(d: dict) -> None:
    d["revision"] = int(d.get("revision") or 0) + 1
    d["updated_at"] = _now()
    tmp = PATH.with_name("problems.json.tmp")
    with builtins.open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False, default=str)
    try:
        if PATH.exists():
            st = PATH.stat()
            os.chmod(tmp, st.st_mode & 0o777)
            try:
                os.chown(tmp, st.st_uid, st.st_gid)
            except PermissionError:
                pass
    except OSError:
        pass
    os.replace(tmp, PATH)


class _Locked:
    def __enter__(self):
        self.fh = builtins.open(LOCK, "a")
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        fcntl.flock(self.fh, fcntl.LOCK_UN)
        self.fh.close()


def audit(action: str, item: str, rule: str, evidence: str, actor: str, before=None, after=None, note: str = "") -> dict:
    """One audit line per automatic step (state/auto_triage_audit.jsonl)."""
    row = {"at": _now(), "at_ict": ict_text(), "action": action, "item": item, "rule": rule, "evidence": _clean(evidence, 400),
           "actor": actor, "before": before, "after": after, "note": _clean(note, 400),
           "policy": policy().get("version")}
    with builtins.open(AUDIT, "a", encoding="utf-8") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        fh.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
    return row


def audit_rows(since_h: float = 24 * 7, limit: int = 4000) -> list:
    try:
        lines = AUDIT.read_text(encoding="utf-8").splitlines()[-limit:]
    except OSError:
        return []
    cut = (datetime.now(UTC) - timedelta(hours=since_h)).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = []
    for ln in lines:
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if str(r.get("at") or "") >= cut:
            out.append(r)
    return out


_POL: dict = {}


def policy() -> dict:
    try:
        m = POLICY.stat().st_mtime
    except OSError:
        return {"version": None}
    if _POL.get("m") != m:
        try:
            _POL.update(m=m, v=json.loads(POLICY.read_text(encoding="utf-8")))
        except ValueError:
            _POL.update(m=m, v={"version": None})
    return _POL["v"]


# ---------------------------------------------------------------- edge-case classifier (policy E1-E9)
_PHYS = re.compile(r"\b(phone|pixel|warm-?up|log ?in|login|sign ?in|2fa|two.factor|adspower|account creation|create (an |the )?account|"
                   r"set ?up (new )?accounts?|replace account|new account|vpn|sim|laptop|hands.on)\b", re.I)
_LOCK = re.compile(r"\b(checkpoint|locked|lock|disabled|suspended|action.blocked|restricted|log into instagram)\b", re.I)
_SPEND = re.compile(r"\b(spend|budget|cap|top.?up|subscription|pay|price|\$\s?\d|usd|money commitment|cost)\b", re.I)
_SIGN = re.compile(r"\b(sign(ing)? (the )?rules?|legal|contract|terms)\b", re.I)
_BRAND = re.compile(r"\bbrand core\b", re.I)
_FAN = re.compile(r"\bfan messages?\b|\bwhale\b|\bchat(ter)?\b.*\bfan\b", re.I)
_OFFLIM = re.compile(r"\b(autopilot (switch|mode)|rule value|gate \d|threshold|mapping|map \d+|stacked|stories hold|carousel (posting )?switch|"
                     r"scraper profile|point the (reel )?scraper)\b", re.I)


def classify(text: str, code: str = "") -> dict:
    """Which policy edge case (if any) an ask is. Returns {edge, kind, owner, rule}. Ambiguous asks stay edge (owner)."""
    t = f"{text} {code}"
    if _LOCK.search(t):
        return {"edge": True, "kind": "lock", "owner": "coo", "rule": "E5", "alert": "ALERT FOR ELLE"}
    if _PHYS.search(t):
        return {"edge": True, "kind": "physical", "owner": "coo", "rule": "E2"}
    if _SIGN.search(t):
        return {"edge": True, "kind": "signing", "owner": "ceo", "rule": "E3"}
    if _BRAND.search(t):
        return {"edge": True, "kind": "decision", "owner": "ceo", "rule": "E6"}
    if _FAN.search(t):
        return {"edge": True, "kind": "decision", "owner": "ceo", "rule": "E7"}
    if _OFFLIM.search(t):
        return {"edge": True, "kind": "decision", "owner": "ceo", "rule": "E8"}
    if _SPEND.search(t):
        return {"edge": True, "kind": "spend", "owner": "ceo", "rule": "E4"}
    try:
        import decision_type as _DT
        if _DT.default_owner({"title": text, "details": code}) == "coo":
            return {"edge": True, "kind": "decision", "owner": "coo", "rule": "E9-COO"}
    except Exception:  # noqa: BLE001
        pass
    return {"edge": True, "kind": "decision", "owner": "ceo", "rule": "E9"}


# ---------------------------------------------------------------- dedupe
_STOPW = {"needs", "vincent", "test", "tests", "reels", "with", "this", "that", "from", "into", "then", "your", "have", "should",
          "decide", "approve", "question", "elle", "please", "now", "run", "turn"}
_ACCT = re.compile(r"\b(fb ?\d|ig ?\d+|bonus_[a-z0-9_]+|facebook_[a-z0-9_]+|instagram_[a-z0-9_]+|@[\w.]+)\b", re.I)


def _words(s: str) -> set:
    s = _ACCT.sub(" ", str(s or "").lower())
    return set(re.findall(r"[a-z][a-z0-9_]{3,}", s)) - _STOPW


def fingerprint(raised_by, test_id, account, title, options=None) -> str:
    intent = " ".join(sorted(_words(title)))[:400]
    opts = "|".join(sorted(re.sub(r"\b(fb ?\d|ig ?\d+)\b", "", str(o).lower()).strip() for o in options or []))
    base = json.dumps([str(raised_by or "").lower(), str(test_id or "-"), str(account or "-").lower(), intent, opts])
    return hashlib.sha1(base.encode()).hexdigest()[:16]


def sibling_key(raised_by, title, options=None) -> str:
    """Same ask about different accounts (FB1/FB2/FB3 trial): the account names are taken out."""
    return fingerprint(raised_by, "-", "-", title, options)


def similar(a: str, b: str) -> bool:
    """Same ask: Jaccard >= 0.5, or one ask's words almost all inside the other's (FB2 '... mirrors @x' vs FB1). Text in
    (parentheses) is a label, not the ask."""
    A, B = _words(re.sub(r"\([^)]*\)", " ", str(a or ""))), _words(re.sub(r"\([^)]*\)", " ", str(b or "")))
    if not (A and B):
        return False
    return len(A & B) / len(A | B) >= 0.5 or (min(len(A), len(B)) >= 4 and len(A & B) / min(len(A), len(B)) >= 0.8)


# ---------------------------------------------------------------- API
def _pid(key: str) -> str:
    return "PB-" + hashlib.sha1(key.encode()).hexdigest()[:10].upper()


def _find(d, pid):
    return next((x for x in d["problems"] if x["id"] == pid), None)


def _want_links(p: dict) -> None:
    """What the linked Calendar event / Self task / War Map entry should be: open = exists + unchecked, solved = checked."""
    p.setdefault("sync", {})
    p["sync"]["want"] = "checked" if p["status"] == "solved" else ("open" if p["status"] in ("open", "parked") else "checked")
    p["sync"]["want_rev"] = int(p["sync"].get("want_rev") or 0) + 1
    p["sync"]["want_owner"] = p["owner"]


def log(*, title: str, owner: str | None = None, raised_by: str = "", kind: str = "other", details: str = "", asks_for=None, recommendation: str = "",
        severity: str = "normal", due: str | None = None, links: dict | None = None, key: str | None = None,
        actor: str = "", request_id: str = "", account_line: str | None = None, merge: str = "similar") -> dict:
    """Create one problem, or merge into the open one with the same key / fingerprint / similar text (never twice).
    merge="similar" (default, today's dedupe for asks raised in free words by bots and people): key, then fingerprint, then the
    same ask about another account (sibling), then similar words. merge="exact" (ap1129 FX1, for machine-made items whose key IS
    the decision, e.g. one profile part per try): only the same key or the exact same ask (fingerprint) merges; two different keys
    whose titles merely look alike ("...: the highlights" / "...: the bio") stay two items."""
    title = _clean(title, 240)
    if not title:
        raise ValueError("title is required")
    if owner is None:
        try:
            import decision_type as _DT
            owner = _DT.default_owner({"title": title, "details": details, "asks_for": asks_for,
                                       "recommendation": recommendation, "severity": severity})
        except Exception:  # noqa: BLE001
            owner = "ceo"
    if owner not in OWNERS:
        raise ValueError("owner must be ceo or coo")
    if kind not in KINDS:
        raise ValueError("kind must be one of " + ", ".join(KINDS))
    if severity not in SEVERITY:
        raise ValueError("severity must be one of " + ", ".join(SEVERITY))
    if due and not re.fullmatch(r"\d{4}-\d\d-\d\d", str(due)):
        raise ValueError("due must be YYYY-MM-DD")
    links = {k: v for k, v in (links or {}).items() if k in ("test_id", "profile_id", "ec_id", "exception_n", "weekly_task_id",
                                                            "exception_id", "job_id") and v not in (None, "")}
    opts = [_clean(o, 160) for o in (asks_for or []) if _clean(o, 160)][:6]
    fp = fingerprint(raised_by, links.get("test_id"), links.get("profile_id"), title, opts)
    sib = sibling_key(raised_by, title, opts)
    now = _now()
    with _Locked():
        d = _read()
        live = [x for x in d["problems"] if x["status"] in ("open", "parked")]
        if key:   # the same source (exception, card, alert) is one problem forever, open or solved
            same = next((x for x in d["problems"] if x.get("key") == key or any(a.get("key") == key for a in x.get("also") or [])), None)
            if same:
                return {"problem": same, "merged": False, "existing": True}
        hit = next((x for x in live if x.get("fingerprint") == fp), None)
        if merge != "exact":
            hit = hit or next((x for x in live if x.get("sibling") == sib and x["owner"] == owner), None)
            hit = hit or next((x for x in live if x["owner"] == owner and str(x.get("raised_by") or "").lower() == str(raised_by or "").lower()
                               and similar(x["title"], title)), None)
        if hit:
            also = {"at": now, "by": raised_by, "title": title, "key": key, "line": account_line or title, "request_id": request_id,
                    "links": links}
            hit.setdefault("also", []).append(also)
            hit["count"] = int(hit.get("count") or 1) + 1
            hit["updated_at"] = now
            hit.setdefault("history", []).append({"at": now, "action": "merge", "by": actor or raised_by, "note": title[:200]})
            _write(d)
            audit("dedupe", hit["id"], "A1", f"merged '{title[:120]}' into {hit['id']}", actor or raised_by,
                  before={"count": hit["count"] - 1}, after={"count": hit["count"]})
            return {"problem": hit, "merged": True}
        pid = _pid(key or fp + now)
        p = {"id": pid, "key": key, "fingerprint": fp, "sibling": sib, "title": title, "details": _clean(details, 4000),
             "owner": owner, "raised_by": raised_by, "kind": kind, "asks_for": opts, "recommendation": _clean(recommendation, 400),
             "severity": severity, "status": "open", "due": due, "links": links, "also": [], "count": 1,
             "lines": [account_line] if account_line else [], "created_at": now, "updated_at": now, "solved_at": None,
             "resolution_note": None, "solved_by": None, "answer": None, "cal_event_id": None, "self_task_id": None,
             "war_map_id": None, "sync": {}, "request_id": request_id,
             "history": [{"at": now, "action": "log", "by": actor or raised_by, "note": title[:200]}]}
        _want_links(p)
        d["problems"].append(p)
        _write(d)
        return {"problem": p, "merged": False}


def update(pid: str, *, action: str, by: str, note: str = "", owner: str | None = None, until: str | None = None,
           answer_text: str | None = None, author: str | None = None) -> dict:
    """solve (note required) / reopen / reassign (owner) / snooze (until YYYY-MM-DD) / answer (owner's own words, dashboard)."""
    if action not in ("solve", "reopen", "reassign", "snooze", "answer", "park", "note", "bump"):
        raise ValueError("action must be solve, reopen, reassign, snooze, answer, park, bump or note")
    now = _now()
    with _Locked():
        d = _read()
        p = _find(d, pid)
        if not p:
            raise LookupError(f"problem {pid} not found")
        before = {k: p.get(k) for k in ("status", "owner", "due")}
        if action == "solve":
            if not _clean(note):
                raise ValueError("write the resolution note (what solved it, with the record id)")
            p.update(status="solved", solved_at=now, resolution_note=_clean(note, 1000), solved_by=by)
        elif action == "reopen":
            p.update(status="open", solved_at=None, solved_by=None)
            p.setdefault("sync", {})["reopen_rev"] = int(p.get("sync", {}).get("want_rev") or 0) + 1   # = the want_rev set below
            p["resolution_note"] = None
        elif action == "reassign":
            if owner not in OWNERS:
                raise ValueError("owner must be ceo or coo")
            p["owner"] = owner
        elif action == "snooze":
            if not (until and re.fullmatch(r"\d{4}-\d\d-\d\d", until)):
                raise ValueError("until must be YYYY-MM-DD")
            p["due"] = until
            p["snoozed_until"] = until
        elif action == "park":
            p["status"] = "parked"
            p["parked_at"] = now
        elif action == "bump":
            # A5: the asking bot re-checked the item after 72 h and it still applies: bumped ONCE with fresh evidence
            if p.get("bumped_at"):
                raise ValueError("already bumped once; after the next 72 h it parks and goes on the daily decision card")
            if not _clean(note):
                raise ValueError("write the fresh evidence")
            p["bumped_at"] = now
            p["details"] = (p.get("details") or "") + f"\nFresh evidence ({ict_text(now)}, {by}): {_clean(note, 600)}"
            p["status"] = "open"
        elif action == "answer":
            txt = _clean(answer_text, 2000)
            if not txt:
                raise ValueError("write the answer")
            p["answer"] = {"text": txt, "by": author or by, "at_utc": now, "at_ict": ict_text(now), "via": by}
            p.update(status="solved", solved_at=now, solved_by=author or by,
                     resolution_note=f"Answered by {author or by} ({ict_text(now)}): {txt[:300]}")
        p["updated_at"] = now
        p.setdefault("history", []).append({"at": now, "action": action, "by": by, "note": _clean(note or answer_text, 300),
                                            **({"owner": owner} if owner else {})})
        if action in ("solve", "reopen", "reassign", "answer", "park", "snooze"):
            _want_links(p)
        _write(d)
        return {"problem": p, "before": before}


def find_by(**links) -> list:
    d = _read()
    return [p for p in d["problems"] if all(str((p.get("links") or {}).get(k)) == str(v) for k, v in links.items())]


def set_link_ids(pid: str, **ids) -> None:
    """problem_links.py stores the created ids + sync state (cal_event_id, self_task_id, war_map_id, sync{...})."""
    with _Locked():
        d = _read()
        p = _find(d, pid)
        if not p:
            return
        sync = ids.pop("sync", None) or {}
        changed = False
        for k, v in ids.items():
            if k in ("cal_event_id", "self_task_id", "war_map_id") and p.get(k) != v:
                p[k] = v
                changed = True
        cur = p.setdefault("sync", {})
        if any(cur.get(k) != v for k, v in sync.items()):
            cur.update(sync)
            changed = True
        if changed:   # write only on a real change: the path unit watches this file (no self-trigger loop)
            _write(d)


def _age_h(at) -> float:
    d = _ts(at)
    return round((datetime.now(UTC) - d).total_seconds() / 3600, 1) if d else 0.0


def slim(p: dict) -> dict:
    return {"id": p["id"], "title": p["title"], "owner": p["owner"], "who": OWNER_LABEL.get(p["owner"]), "kind": p["kind"],
            "raised_by": p.get("raised_by"), "status": p["status"], "severity": p.get("severity"), "asks_for": p.get("asks_for") or [],
            "recommendation": p.get("recommendation") or None, "age_h": _age_h(p.get("source_at") if str(p.get("source_at") or "")[:4] > "2000" else p.get("created_at")), "created_at": p.get("created_at"),
            "due": p.get("due"), "count": p.get("count") or 1, "lines": (p.get("lines") or []) + [a.get("line") for a in p.get("also") or []],
            "links": p.get("links") or {}, "alert": p.get("alert"),
            "linked": {"calendar": p.get("cal_event_id"), "self": p.get("self_task_id"), "war_map": p.get("war_map_id"),
                       "state": (p.get("sync") or {}).get("state")},
            **({"answer": p["answer"]} if p.get("answer") else {}),
            **({"resolution_note": p.get("resolution_note"), "solved_at": p.get("solved_at")} if p["status"] == "solved" else {})}


def summary(view: str = "all", since: str | None = None, solved_days: int = 2) -> dict:
    d = _read()
    cut = (datetime.now(UTC) - timedelta(days=solved_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ps = [p for p in d["problems"] if p["status"] in ("open", "parked") or str(p.get("solved_at") or "") >= cut]
    if since:
        ps = [p for p in ps if str(p.get("updated_at") or "") >= since]
    lists = {}
    for o in OWNERS:
        if view not in ("all", o):
            continue
        mine = [p for p in ps if p["owner"] == o]
        lists[o] = {"open": [slim(p) for p in sorted(mine, key=lambda p: (SEVERITY.index(p.get("severity") or "normal") * -1, p["created_at"])) if p["status"] == "open"],
                    "parked": [slim(p) for p in mine if p["status"] == "parked"],
                    "solved_recent": [slim(p) for p in mine if p["status"] == "solved"][-8:]}
        lists[o]["open_n"] = len(lists[o]["open"])
    return {"revision": d.get("revision"), "updated_at": d.get("updated_at"), "view": view, "lists": lists}


if __name__ == "__main__":
    import sys
    print(json.dumps(summary(sys.argv[1] if len(sys.argv) > 1 else "all"), indent=1, ensure_ascii=False, default=str))
