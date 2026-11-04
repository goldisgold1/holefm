"""v241 retire + archive an account, never delete (task_v241 section 4). Owner words, Vincent 2026-10-29 15:06 ICT: "we dont delete
acocunt but log them as retires and archive them so we know what fails and learn from it".

retire(account, reason=, failure_notes=, owner_words=, by=, decided_by=) does, and records, each step:
  1 accounts.json row: archived = true + retired {at, by, decided_by, reason, failure_notes, owner_words, bindings}; the Zernio
    account id moves into retired.bindings (the row no longer binds the Zernio account). Every other field and history stays.
  2 warm-up (state/warmup.json): live hold back ON with the words, the Pixel phone user unbound (kept under retired_phones, so the
    user can serve a new account), queued sessions cancelled, accounts[acct].retired_at. Sessions, alerts and outcomes stay.
    core/warmup.py (v241) never queues, hands out or rolls out to a retired account (the v240 canary -> "all" step included).
  3 planning: open Weekly cards about only this account (setup, warm-up, Zernio prep) -> cancelled with the reason;
    auto_tests planned entry -> moved to auto_tests.retired; the factory plan rows for it (if any) -> removed (kept in the record).
  4 learning: one line in state/warmup_learning.jsonl (what failed and why: sessions, failure classes, stop reasons, alerts).
  5 registry: state/account_retirements.json (append-only list; unretire is not offered: a new account is created instead).
Nothing is deleted: sessions, alerts, Tests and problems stay. Who may call it: the owner (Vincent) or the COO side (Rosie / the COS
acting on Elle's words, owner_words verbatim). CLI: python3 core/account_retire.py retire ig_12 --reason ... --words ... [--dry]"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = ROOT / "state"
REG = STATE / "account_retirements.json"
LEARN = STATE / "warmup_learning.jsonl"
CLOSE_FROM = ("planned", "in_progress", "blocked", "waiting")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(p: Path, d) -> None:
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    if p.exists():
        st = p.stat()
        os.chmod(tmp, st.st_mode & 0o777)
        try:
            os.chown(tmp, st.st_uid, st.st_gid)
        except OSError:
            pass
    else:
        os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def is_retired(row: dict | None) -> bool:
    return bool((row or {}).get("retired"))


def retired_ids() -> set:
    d = _load(STATE / "accounts.json", {})
    return {p.get("id") for p in d.get("profiles") or [] if isinstance(p, dict) and is_retired(p)}


def _words(w: str) -> str:
    w = str(w or "").strip()
    if len(w) < 2:
        raise ValueError("owner_words: the owner's or Elle's own words are required (verbatim)")
    return w[:1000]


# ------------------------------------------------------------------ 1 registry row
def _retire_row(account: str, rec: dict, dry: bool) -> dict:
    import fresh_accounts as FA
    import funnels as F

    @FA.serialized
    def work():
        rows = F.profiles(include_archived=True, include_bonus=True)
        row = next((r for r in rows if str(r.get("id")) == account), None)
        if row is None:
            raise LookupError(f"unknown account {account}")
        if is_retired(row):
            return {"already": True, "retired": row["retired"]}
        before = {"archived": bool(row.get("archived")), "zernio_account_id": row.get("zernio_account_id")}
        if dry:
            return {"before": before, "dry_run": True}
        b = {"zernio_account_id": row.get("zernio_account_id")}
        row.pop("zernio_account_id", None)
        row["archived"] = True
        row["retired"] = {**rec, "bindings": b}
        row["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        F._write_profiles(rows)
        return {"before": before}
    return work()


# ------------------------------------------------------------------ 2 warm-up
def _retire_warmup(account: str, rec: dict, dry: bool) -> dict:
    import warmup as W
    d = W._read()
    live = (d.get("live") or {}).get(account) or {}
    ph = (d.get("phones") or {}).get(account)
    queued = [r for r in d.get("requests") or [] if r.get("account") == account and r.get("status") == "queued"]
    out = {"live_was_on": bool(live.get("on")), "phone_user": (ph or {}).get("device_user"), "cancelled_requests": [r.get("id") for r in queued]}
    if dry:
        return out
    d.setdefault("live", {})[account] = {"on": False, "owner_words": rec["owner_words"], "at": rec["at"], "by": rec["by"], "retired": True,
                                         "history": (live.get("history") or [])[-19:] + ([{k: live.get(k) for k in ("on", "owner_words", "at", "by")}]
                                                                                       if live else [])}
    if ph:
        d.setdefault("retired_phones", {})[account] = {**ph, "unbound_at": rec["at"], "why": "account retired"}
        d["phones"].pop(account, None)
    for r in queued:
        r["status"], r["cancelled_at"], r["cancel_reason"] = "cancelled", rec["at"], "account retired"
    a = d.setdefault("accounts", {}).setdefault(account, {"sessions": []})
    a["retired_at"] = rec["at"]
    W._write(d)
    return out


# ------------------------------------------------------------------ 3 planning
def _card_hits(t: dict, account: str, handle: str, tag: str) -> bool:
    if (t.get("links") or {}).get("profile_id") == account:
        return True
    sk, title = str(t.get("source_key") or ""), str(t.get("title") or "")
    if re.search(rf"(^|[:\-_]){re.escape(account)}($|[:\-_])", sk):
        return True
    return bool((handle and ("@" + handle) in title) or (tag and re.search(rf"\b{re.escape(tag)}\b", title)))


def _retire_planning(account: str, handle: str, tag: str, rec: dict, dry: bool) -> dict:
    import problem_links as PL
    import work_planning as WP
    wp = _load(STATE / "work_planning.json", {})
    ts = wp.get("tasks") or []
    ts = list(ts.values()) if isinstance(ts, dict) else ts
    hits = [t for t in ts if isinstance(t, dict) and t.get("status") in CLOSE_FROM and t.get("owner") != "ceo"
            and _card_hits(t, account, handle, tag)]
    out = {"cards": [{"id": t.get("id"), "status": t.get("status"), "title": str(t.get("title") or "")[:120]} for t in hits]}
    if not dry:
        for t in hits:
            try:
                PL._apply(WP, "update", task_id=t["id"], patch={"status": "cancelled"},
                          request_id=f"v241-retire-{account}-{t['id']}", reason=f"v241 account retired: {rec['reason'][:150]}")
            except Exception as exc:  # noqa: BLE001  a card that cannot close is reported, never blocks the retire
                out.setdefault("errors", []).append(f"{t['id']}: {type(exc).__name__}: {str(exc)[:120]}")
    at = _load(STATE / "auto_tests.json", {})
    if account in (at.get("planned") or {}):
        out["auto_tests_planned"] = True
        if not dry:
            at.setdefault("retired", {})[account] = {**at["planned"].pop(account), "retired_at": rec["at"]}
            _write(STATE / "auto_tests.json", at)
    pf = _load(STATE / "production_factory.json", None)
    if isinstance(pf, dict):
        gone = _drop_account(pf, account)
        out["factory_rows_removed"] = gone
        if gone and not dry:
            pf.setdefault("retired_rows", []).extend(gone)
            _write(STATE / "production_factory.json", pf)
    return out


def _drop_account(pf: dict, account: str) -> list:
    """Remove plan rows bound to this account from any list in the factory plan (returned so they are kept in the record)."""
    gone = []
    for k, v in pf.items():
        if isinstance(v, list) and k != "retired_rows":
            keep = []
            for r in v:
                if isinstance(r, dict) and account in (r.get("profile_id"), r.get("account"), r.get("account_id")):
                    gone.append({"list": k, **r})
                else:
                    keep.append(r)
            if len(keep) != len(v):
                pf[k] = keep
    return gone


# ------------------------------------------------------------------ 4 learning
def _learning(account: str, handle: str, rec: dict) -> dict:
    import warmup as W
    a = (W._read().get("accounts") or {}).get(account) or {}
    ss = a.get("sessions") or []
    live = [s for s in ss if not s.get("dry_run")]
    classes, reasons = {}, {}
    for s in live:
        c = s.get("failure_class") or s.get("status")
        classes[c] = classes.get(c, 0) + 1
        r = str(s.get("stop_reason") or s.get("skipped_reason") or "")[:120]
        if r:
            reasons[r] = reasons.get(r, 0) + 1
    acts = sum(sum((s.get("actions") or {}).values()) for s in live)
    return {"at": rec["at"], "account": account, "handle": handle, "event": "retired", "reason": rec["reason"],
            "failure_notes": rec["failure_notes"], "decided_by": rec["decided_by"], "owner_words": rec["owner_words"],
            "warmup": {"enrolled_at": a.get("enrolled_at"), "live_sessions": len(live), "actions_total": acts,
                       "failure_classes": classes, "stop_reasons": reasons, "alerts": len(a.get("alerts") or []),
                       "diagnosis": next((s.get("diagnosis_v240") for s in reversed(live) if s.get("diagnosis_v240")), None)},
            "lesson": rec.get("lesson") or None}


# ------------------------------------------------------------------ entry point
def retire(account: str, *, reason: str, failure_notes: str = "", owner_words: str, by: str, decided_by: str = "",
           lesson: str = "", dry_run: bool = False) -> dict:
    reason = str(reason or "").strip()
    if len(reason) < 3:
        raise ValueError("reason is required")
    acc = {p.get("id"): p for p in (_load(STATE / "accounts.json", {}).get("profiles") or []) if isinstance(p, dict)}
    row = acc.get(account)
    if not row:
        raise LookupError(f"unknown account {account}")
    handle = row.get("ig_handle") or row.get("handle") or ""
    m = re.search(r"\((IG\d+|FB\d+)\)", str(row.get("label") or ""))
    tag = m.group(1) if m else ""
    rec = {"at": _now(), "by": str(by)[:80], "decided_by": str(decided_by or by)[:80], "reason": reason[:500],
           "failure_notes": str(failure_notes or "")[:2000], "owner_words": _words(owner_words), "lesson": str(lesson or "")[:500]}
    if is_retired(row):
        return {"account": account, "already_retired": row["retired"], "dry_run": dry_run}
    out = {"account": account, "handle": handle, "dry_run": dry_run, "record": rec}
    out["registry"] = _retire_row(account, rec, dry_run)
    out["warmup"] = _retire_warmup(account, rec, dry_run)
    out["planning"] = _retire_planning(account, handle, tag, rec, dry_run)
    learn = _learning(account, handle, rec)
    out["learning"] = learn["warmup"]
    if not dry_run:
        with open(LEARN, "a", encoding="utf-8") as f:
            f.write(json.dumps(learn, ensure_ascii=False) + "\n")
        reg = _load(REG, {"schema": "account_retirements.v1", "retired": []})
        reg["retired"].append({**rec, "account": account, "handle": handle,
                               "steps": {k: out[k] for k in ("registry", "warmup", "planning")}})
        _write(REG, reg)
    return out


def view() -> dict:
    reg = _load(REG, {"retired": []})
    return {"retired": [{k: r.get(k) for k in ("account", "handle", "at", "decided_by", "reason", "failure_notes")} for r in reg.get("retired") or []]}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("retire")
    r.add_argument("account")
    r.add_argument("--reason", required=True)
    r.add_argument("--notes", default="")
    r.add_argument("--words", required=True)
    r.add_argument("--by", default="cli")
    r.add_argument("--decided-by", default="")
    r.add_argument("--lesson", default="")
    r.add_argument("--dry", action="store_true")
    sub.add_parser("list")
    a = ap.parse_args(argv)
    if a.cmd == "list":
        out = view()
    else:
        out = retire(a.account, reason=a.reason, failure_notes=a.notes, owner_words=a.words, by=a.by, decided_by=a.decided_by,
                     lesson=a.lesson, dry_run=a.dry)
    print(json.dumps(out, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
