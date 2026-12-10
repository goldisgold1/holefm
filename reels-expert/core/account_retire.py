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
acting on Elle's words, owner_words verbatim). CLI: python3 core/account_retire.py retire ig_12 --reason ... --words ... [--dry]
R-ACCOUNT-RETIRE sweep (2026-11-08, see sweep()): python3 core/account_retire.py sweep [--dry] [--account ig_8|IG8]"""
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
            and _card_hits(t, account, handle, tag)
            and not str(t.get("source_key") or "").startswith(KEEP_OPEN)]   # acctfail-1201: Elle's account card stays open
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


# ====================================================================== R-ACCOUNT-RETIRE sweep (PC Claude 2026-11-08)
# Vincent 2026-11-08 13:05 ICT: "build those so even if an account failed warmup / banned and shit / disqualified those stuff
# disappear and doesnt leave legacy shit". Every hour (reels-account-sweep.timer) and on demand: for every account that is retired /
# archived / discarded (failed qualification + replaced, failed warm-up, banned, restricted and retired, disqualified), EVERY open item
# about it is closed through its store's normal path with one note, never deleted (reversible): Problems (problems.update solve),
# board / COO / setup cards (work_planning request path: cancelled), auto_tests planned cards, open Tests (test_management archive),
# timeline plans (test_timeline.apply cancel), wake one-offs (done), Daily Planner one-off items (off), warm-up live / queued / phone,
# factory plan rows, Qualification bank reservations + queued builds, the Qualification flow set (media queue cancelled). Items that
# also name a LIVE account are left open and listed ("mixed"). Derived views (calendar reads, review queue, production batches,
# the dispatcher's wake items) drop it by themselves once these are closed. The one history place stays: Accounts (archived) and the
# Conquer "Failed / Replaced" column. The portfolio gap recalculates by itself (archived accounts leave portfolio_engine), so a spare
# takes the slot and its own setup / Qualification items appear (auto_tests, setup_watch, qual_flow).
SWEEP_RULE = "R-ACCOUNT-RETIRE"
SWEEP_WORDS = ('Vincent 2026-11-08 13:05 ICT: "build those so even if an account failed warmup / banned and shit / disqualified those '
               'stuff disappear and doesnt leave legacy shit"')
SWEEP_ACTOR = "account sweep (R-ACCOUNT-RETIRE)"
SWEEP_LOG = STATE / "account_sweep.json"
OPEN_PROBLEM = ("open", "parked", "snoozed", "new")
# acctfail-1201 (Vincent 2026-12-01: "if it fail, it prompt elle to remove it from zernios and shit, and tell her to make new account"):
# Elle's ONE card about a failed account (core/autoloop._operator_card, source_key manual:acctfail-<profile id>) is the work this
# sweep leaves behind on purpose; it stays open until she ticks it, and the sweep lists it under "kept".
KEEP_OPEN = ("manual:acctfail-",)


def _ict_day(at: str | None) -> str:
    try:
        from zoneinfo import ZoneInfo
        d = datetime.fromisoformat(str(at).replace("Z", "+00:00"))
        d = d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        return d.astimezone(ZoneInfo("Asia/Bangkok")).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _tag(row: dict) -> str:
    m = re.search(r"\b(IG|FB)\s?(\d+)\b", str(row.get("label") or "") + " " + str(row.get("ig_handle") or ""))
    if m:
        return f"{m.group(1)}{m.group(2)}"
    m = re.fullmatch(r"ig_(\d+)", str(row.get("id") or ""))
    return f"IG{m.group(1)}" if m else ""


def _handle(row: dict) -> str:
    h = str(row.get("ig_handle") or row.get("handle") or "").strip()
    h = re.sub(r"\s*\(.*$", "", h).lstrip("@").strip()
    return h if re.fullmatch(r"[A-Za-z0-9._]{3,40}", h) else ""


def _gone_reason(row: dict) -> str | None:
    r = row.get("retired") or {}
    if r:
        return str(r.get("reason") or "retired")[:160]
    disc = row.get("discarded")
    if isinstance(disc, dict) and disc.get("reason"):
        return f"discarded: {disc['reason']}"[:160]
    if row.get("archived"):
        return "archived (failed / replaced / retired on Accounts)"
    return None


def _test_reasons() -> dict:
    """{profile_id: why its Test ended} from failed Tests and auto_verdict decisions (FAIL / REPLACE), newest wins."""
    out = {}
    camps = (_load(STATE / "campaigns.json", {}).get("campaigns")) or []
    av = (_load(STATE / "auto_verdict.json", {}).get("tests")) or {}
    for c in camps:
        if not isinstance(c, dict):
            continue
        pid = c.get("profile_id")
        f = c.get("failed") if isinstance(c.get("failed"), dict) else None
        v = av.get(c.get("id")) or {}
        if f and f.get("reason"):
            out[pid] = f"{c['id']} failed: {f['reason']}"[:160]
        elif str(v.get("decision") or "").upper() in ("REPLACE", "FAIL"):
            out[pid] = f"{c['id']} {v['decision']} ({v.get('by') or 'rule'}, {_ict_day(v.get('at'))})"[:160]
    return out


def _gone_at(row: dict) -> str | None:
    r = row.get("retired") or {}
    disc = row.get("discarded") if isinstance(row.get("discarded"), dict) else {}
    return r.get("at") or disc.get("at") or row.get("archived_at") or row.get("updated")


def _matcher(rows: list) -> dict:
    """{profile_id: compiled regex} matching an account's id, @handle and IG tag in free text (word bounded)."""
    out = {}
    for row in rows:
        pats = [re.escape(str(row["id"]))]
        h = _handle(row)
        if h:
            pats.append(r"@?" + re.escape(h))
        tg = _tag(row)
        if tg:
            pats.append(re.escape(tg[:2]) + r"\s?" + re.escape(tg[2:]))
        out[row["id"]] = re.compile(r"(?<![\w.])(?:" + "|".join(pats) + r")(?![\w.])", re.I)
    return out


def _who(text: str, links: dict, gone_m: dict, live_m: dict) -> tuple[set, set]:
    gone = {pid for pid, rx in gone_m.items() if rx.search(text)}
    live = {pid for pid, rx in live_m.items() if rx.search(text)}
    for k in ("profile_id", "account_id"):
        v = (links or {}).get(k)
        if v in gone_m:
            gone.add(v)
        elif v in live_m:
            live.add(v)
    return gone, live


def sweep(dry: bool = False, only: str | None = None) -> dict:
    """Close every open item about retired / archived / discarded accounts. Idempotent; dry = list only."""
    import funnels as F
    profiles = [p for p in F.profiles(include_archived=True, include_bonus=True) if isinstance(p, dict) and p.get("id")]
    gone_rows = [p for p in profiles if _gone_reason(p)]
    if only:
        gone_rows = [p for p in gone_rows if p["id"] == only or _tag(p).lower() == only.lower()]
    live_rows = [p for p in profiles if not _gone_reason(p)]
    gone_m, live_m = _matcher(gone_rows), _matcher(live_rows)
    # an id/handle shared by a live account never counts as a retired mention (e.g. a reused handle)
    for pid in list(gone_m):
        row = next(p for p in gone_rows if p["id"] == pid)
        if _handle(row) and any(_handle(l) == _handle(row) for l in live_rows):
            gone_m[pid] = re.compile(r"(?<![\w.])(?:" + re.escape(pid) + r")(?![\w.])")
    tr = _test_reasons()
    info = {p["id"]: {"tag": _tag(p), "handle": _handle(p),
                      "reason": (tr[p["id"]] if p["id"] in tr and str(_gone_reason(p)).startswith("archived") else _gone_reason(p)),
                      "day": _ict_day(_gone_at(p))} for p in gone_rows}

    def note(pids) -> str:
        parts = [f"Account {info[p]['tag'] or ('@' + info[p]['handle'] if info[p]['handle'] else p)} retired: {info[p]['reason']}, "
                 f"{info[p]['day']} ICT" for p in sorted(pids)]
        return ("; ".join(parts) + f" (auto, {SWEEP_RULE})")[:900]

    out = {"at": _now(), "dry_run": dry, "rule": SWEEP_RULE, "accounts": {p: {k: v for k, v in i.items()} for p, i in info.items()},
           "closed": {}, "mixed": [], "errors": []}

    def add(store, row):
        out["closed"].setdefault(store, []).append(row)

    # 1 Problems / Decisions
    try:
        import problems as PB
        for p in (PB._read().get("problems") or []):
            if p.get("status") not in OPEN_PROBLEM:
                continue
            g, l = _who(str(p.get("title") or ""), p.get("links") or {}, gone_m, live_m)
            for a in p.get("also") or []:
                g2, l2 = _who(str(a.get("title") or ""), a.get("links") or {}, gone_m, live_m)
                g |= g2
                l |= l2
            if not g:
                continue
            if l:
                out["mixed"].append({"store": "problems", "id": p.get("id"), "title": str(p.get("title"))[:120], "live": sorted(l)})
                continue
            add("problems", {"id": p.get("id"), "status": p.get("status"), "owner": p.get("owner"), "title": str(p.get("title"))[:140]})
            if not dry:
                try:
                    PB.update(p["id"], action="solve", by=SWEEP_ACTOR, note=note(g))
                except Exception as exc:  # noqa: BLE001
                    out["errors"].append(f"problem {p.get('id')}: {type(exc).__name__}: {str(exc)[:120]}")
    except Exception as exc:  # noqa: BLE001
        out["errors"].append(f"problems: {type(exc).__name__}: {str(exc)[:160]}")

    # 2 board / COO / setup cards (the work_planning request path; the Self copy closes through task_sync)
    try:
        wp = _load(STATE / "work_planning.json", {})
        ts = wp.get("tasks") or []
        ts = list(ts.values()) if isinstance(ts, dict) else ts
        hits = []
        for t in ts:
            if not isinstance(t, dict) or t.get("status") not in CLOSE_FROM:
                continue
            sk = str(t.get("source_key") or "")
            g, l = _who(str(t.get("title") or "") + " " + sk.replace(":", " "), t.get("links") or {}, gone_m, live_m)
            if not g:
                continue
            if sk.startswith(KEEP_OPEN):
                out.setdefault("kept", []).append({"store": "cards", "id": t.get("id"), "title": str(t.get("title"))[:120]})
                continue
            if l:
                out["mixed"].append({"store": "cards", "id": t.get("id"), "title": str(t.get("title"))[:120], "live": sorted(l)})
                continue
            hits.append((t, g))
            add("cards", {"id": t.get("id"), "owner": t.get("owner"), "status": t.get("status"), "title": str(t.get("title"))[:140]})
        if hits and not dry:
            import problem_links as PL
            import work_planning as WP
            for t, g in hits:
                try:
                    PL._apply(WP, "update", task_id=t["id"], patch={"status": "cancelled"},
                              request_id=f"acct-sweep-{t['id']}"[:120], reason=note(g)[:300])
                except Exception as exc:  # noqa: BLE001
                    out["errors"].append(f"card {t.get('id')}: {type(exc).__name__}: {str(exc)[:120]}")
    except Exception as exc:  # noqa: BLE001
        out["errors"].append(f"cards: {type(exc).__name__}: {str(exc)[:160]}")

    # 3 auto_tests planned cards (auto_tests drops them too; moved to "retired" so the record stays)
    try:
        at = _load(STATE / "auto_tests.json", {})
        gone_planned = [k for k in (at.get("planned") or {}) if k in gone_m]
        for k in gone_planned:
            add("auto_tests_planned", {"id": k})
        if gone_planned and not dry:
            for k in gone_planned:
                at.setdefault("retired", {})[k] = {**at["planned"].pop(k), "retired_at": _now(), "why": note([k])}
            _write(STATE / "auto_tests.json", at)
    except Exception as exc:  # noqa: BLE001
        out["errors"].append(f"auto_tests: {type(exc).__name__}: {str(exc)[:160]}")

    # 4 open Tests on retired accounts -> archived (funnels.archive_campaign; data kept, reversible)
    try:
        camps = (_load(STATE / "campaigns.json", {}).get("campaigns")) or []
        for c in camps:
            if not isinstance(c, dict) or c.get("archived") or c.get("end") or c.get("failed"):
                continue
            if (((c.get("qualification_read") or {}).get("decision") or {}).get("value")
                    or str(((_load(STATE / "auto_verdict.json", {}).get("tests") or {}).get(c.get("id")) or {}).get("decision") or "")):
                continue   # a decided Test (REPLACE / FAIL / PASS) is history, not an open item: it keeps the Failed / Replaced column
            pids = {c.get("profile_id"), *(c.get("profile_ids") or [])} - {None, ""}
            if not pids or not pids <= set(gone_m):
                continue
            add("tests", {"id": c.get("id"), "stage": c.get("ofm_stage"), "accounts": sorted(pids)})
            if not dry:
                try:   # the Test management path (revision-checked, audited, reversible with "restore")
                    import test_management as TM
                    TM.apply(c["id"], "archive", expected_revision=TM.view(c["id"])["revision"],
                             request_id=f"acct-sweep-{c['id']}", reason=note(pids & set(gone_m))[:480])
                except Exception as exc:  # noqa: BLE001
                    out["errors"].append(f"test {c.get('id')}: {type(exc).__name__}: {str(exc)[:120]}")
    except Exception as exc:  # noqa: BLE001
        out["errors"].append(f"tests: {type(exc).__name__}: {str(exc)[:160]}")

    # 5 timeline plans (test_timeline.apply cancel)
    try:
        tl = _load(STATE / "test_timeline.json", {})
        for p in tl.get("plans") or []:
            if p.get("status") == "cancelled" or p.get("profile_id") not in gone_m:
                continue
            add("timeline_plans", {"id": p.get("id"), "test_id": p.get("test_id"), "account": p.get("profile_id")})
            if not dry:
                try:
                    import test_timeline as TL
                    TL.apply("cancel", plan_id=p["id"], request_id=f"acct-sweep-{p['id']}", by=SWEEP_ACTOR, reason=note([p["profile_id"]]))
                except Exception as exc:  # noqa: BLE001
                    out["errors"].append(f"timeline {p.get('id')}: {type(exc).__name__}: {str(exc)[:120]}")
    except Exception as exc:  # noqa: BLE001
        out["errors"].append(f"timeline: {type(exc).__name__}: {str(exc)[:160]}")

    # 6 wake one-offs (closed as done with the note; the dispatcher drops the item)
    try:
        import fcntl
        p1 = STATE / "wake_oneoff.json"
        def _oneoff(d):
            n = 0
            for t in d.get("tasks") or []:
                if not isinstance(t, dict) or t.get("done"):
                    continue
                g, l = _who(" ".join(str(t.get(k) or "") for k in ("key", "ref", "account", "note")), {}, gone_m, live_m)
                if not g:
                    continue
                if l:
                    out["mixed"].append({"store": "wake_oneoff", "id": t.get("key"), "live": sorted(l)})
                    continue
                add("wake_oneoffs", {"key": t.get("key"), "bot": t.get("bot"), "note": str(t.get("note") or "")[:120]})
                if not dry:
                    t.update(done=True, done_at=_now(), done_why=note(g)[:300])
                    n += 1
            return n
        if dry:
            _oneoff(_load(p1, {}))
        else:
            with open(STATE / ".wake_oneoff.lock", "w") as lk:
                fcntl.flock(lk, fcntl.LOCK_EX)
                d = _load(p1, None)
                if isinstance(d, dict) and _oneoff(d):
                    _write(p1, d)
    except Exception as exc:  # noqa: BLE001
        out["errors"].append(f"wake_oneoff: {type(exc).__name__}: {str(exc)[:160]}")

    # 7 Daily Planner one-off items from today on ("off": true, the documented drop)
    try:
        import day_planner as DP
        today = _ict_day(_now())
        def _items(d):
            n = 0
            for it in d.get("items") or []:
                if not isinstance(it, dict) or it.get("off") or str(it.get("day") or "") < today:
                    continue
                g, l = _who(str(it.get("title") or "") + " " + " ".join(map(str, it.get("extra") or [])), {}, gone_m, live_m)
                if not g:
                    continue
                if l:
                    out["mixed"].append({"store": "day_items", "id": it.get("id"), "title": str(it.get("title"))[:100], "live": sorted(l)})
                    continue
                add("day_items", {"id": it.get("id"), "person": it.get("person"), "day": it.get("day"), "title": str(it.get("title"))[:120]})
                if not dry:
                    it.update(off=True, off_why=note(g)[:300])
                    n += 1
            return n
        if dry:
            _items(_load(DP.ITEMS, {}))
        else:
            with DP._PlanLock():
                d = DP._load(DP.ITEMS, {}) or {}
                if _items(d):
                    DP._save(DP.ITEMS, d)
    except Exception as exc:  # noqa: BLE001
        out["errors"].append(f"day_items: {type(exc).__name__}: {str(exc)[:160]}")

    # 8 warm-up: live off, queued sessions cancelled, phone user freed (v241 step 2) - only when something is left
    try:
        import warmup as W
        wu = W._read()
        for pid in gone_m:
            live = ((wu.get("live") or {}).get(pid) or {}).get("on")
            queued = [r for r in wu.get("requests") or [] if r.get("account") == pid and r.get("status") == "queued"]
            phone = (wu.get("phones") or {}).get(pid)
            if not (live or queued or phone):
                continue
            add("warmup", {"account": pid, "live_on": bool(live), "queued": [r.get("id") for r in queued],
                           "phone_user": (phone or {}).get("device_user")})
            if not dry:
                _retire_warmup(pid, {"owner_words": SWEEP_WORDS, "at": _now(), "by": SWEEP_ACTOR}, False)
    except Exception as exc:  # noqa: BLE001
        out["errors"].append(f"warmup: {type(exc).__name__}: {str(exc)[:160]}")

    # 9 factory plan rows (v241 step 3)
    try:
        pf = _load(STATE / "production_factory.json", None)
        if isinstance(pf, dict):
            gone_rows_f = []
            for pid in gone_m:
                gone_rows_f += [{"account": pid, **r} for r in _drop_account(json.loads(json.dumps(pf)), pid)]
            for r in gone_rows_f:
                add("factory_rows", {"account": r.get("account"), "list": r.get("list")})
            if gone_rows_f and not dry:
                for pid in gone_m:
                    gone = _drop_account(pf, pid)
                    if gone:
                        pf.setdefault("retired_rows", []).extend(gone)
                _write(STATE / "production_factory.json", pf)
    except Exception as exc:  # noqa: BLE001
        out["errors"].append(f"factory: {type(exc).__name__}: {str(exc)[:160]}")

    # 10 Qualification bank (drop-qual-1207: skipped when qual_bank is retired)
    try:
        import fcntl
        import qual_bank as QB
        if getattr(QB, "RETIRED", False):
            raise StopIteration
        def _bank(b):
            n = 0
            for it in (b.get("items") or {}).values():
                for u in it.get("uses") or []:
                    if u.get("reserved") and u.get("account") in gone_m:
                        add("qual_bank_reservations", {"item": it.get("id"), "account": u.get("account"), "batch": u.get("batch")})
                        if not dry:
                            u.update(reserved=False, released_at=_now(), released_why=note([u["account"]])[:200])
                            n += 1
            for rq in b.get("requests") or []:
                if rq.get("status") == "queued" and rq.get("account") in gone_m:
                    add("qual_bank_requests", {"id": rq.get("id"), "account": rq.get("account")})
                    if not dry:
                        rq.update(status="cancelled", cancelled_at=_now(), cancel_reason=note([rq["account"]])[:200])
                        n += 1
            return n
        if dry:
            _bank(QB._read())
        else:
            with open("/run/reels-qual-bank.lock", "a") as lk:
                fcntl.flock(lk, fcntl.LOCK_EX)
                b = QB._read()
                if _bank(b):
                    QB._write(b)
    except StopIteration:
        pass
    except Exception as exc:  # noqa: BLE001
        out["errors"].append(f"qual_bank: {type(exc).__name__}: {str(exc)[:160]}")

    # 11 the Qualification flow (drop-qual-1207: skipped when qual_flow is retired)
    try:
        import qual_flow as QF
        if getattr(QF, "RETIRED", False):
            raise StopIteration
        def _qf(d):
            n = 0
            for m in (d.get("media") or {}).values():
                if m.get("profile_id") in gone_m and m.get("status") in ("queued", "in_media_tool"):
                    add("qual_flow_media", {"id": m.get("id"), "status": m.get("status")})
                    if not dry:
                        m.update(status="cancelled", cancelled_why=note([m["profile_id"]])[:200])
                        n += 1
            for pid, h in (d.get("holds") or {}).items():
                if pid in gone_m and h.get("on"):
                    add("qual_flow_holds", {"account": pid})
                    if not dry:
                        h.update(on=False, ended_at=_now(), ended_by=SWEEP_ACTOR, end_words=note([pid])[:200])
                        n += 1
            return n
        if dry:
            _qf(QF.store())
        else:
            with QF._Locked():
                d = QF.store()
                if _qf(d):
                    QF._store_save(d)
    except StopIteration:
        pass
    except Exception as exc:  # noqa: BLE001
        out["errors"].append(f"qual_flow: {type(exc).__name__}: {str(exc)[:160]}")

    out["counts"] = {k: len(v) for k, v in out["closed"].items()}
    out["derived"] = ("calendar reads, review queue, production batches, story / carousel plans and the dispatcher's wake items are built "
                      "from the stores above and drop the account by themselves; history stays on Accounts (archived) and the Conquer "
                      "'Failed / Replaced' column")
    if not dry:
        prev = _load(SWEEP_LOG, {"runs": []})
        runs = (prev.get("runs") or [])[-60:]
        if out["counts"] or out["errors"]:
            runs.append({k: out[k] for k in ("at", "counts", "closed", "mixed", "errors")})
        _write(SWEEP_LOG, {"rule": SWEEP_RULE, "words": SWEEP_WORDS, "last": {k: out[k] for k in ("at", "counts", "errors")},
                           "accounts": out["accounts"], "runs": runs})
    return out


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
    sw = sub.add_parser("sweep")
    sw.add_argument("--dry", action="store_true")
    sw.add_argument("--account", default=None)
    a = ap.parse_args(argv)
    if a.cmd == "list":
        out = view()
    elif a.cmd == "sweep":
        out = sweep(dry=a.dry, only=a.account)
    else:
        out = retire(a.account, reason=a.reason, failure_notes=a.notes, owner_words=a.words, by=a.by, decided_by=a.decided_by,
                     lesson=a.lesson, dry_run=a.dry)
    print(json.dumps(out, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
