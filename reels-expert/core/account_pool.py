"""Spare-account pool (PC Claude 2026-11-06; Vincent: "2. Rosie need to tick them with elle", the antifragile plan: a ban or a failed
account never stops production).

Target: 2 READY spares. A spare = a live Instagram account whose launch checklist is complete (every item confirmed by Rosie with
Elle) and that carries no open Test and is not named by the portfolio plan's Qualification list. Read hourly (spares ready / target
goes on the System Tracker box "Spare accounts" via state/account_pool.json "ready").
When a live account FAILS (retired / archived, reads restricted, or a REPLACE decision) while it carried a Test:
  - a ready spare takes its place: the spare is marked assigned here, the portfolio plan then names it (the slot is free) and
    auto_tests opens its Qualification / Stage A card by itself; a Production cluster on the failed account cannot move by
    itself (owner path), so the Chief of Staff gets ONE card naming the spare, with the default "start the cluster on <spare>
    after its Qualification";
  - Rosie + Elle get ONE card "set up the next spare" (owner coo), ticked like any setup item.
No spare ready: the COS card says so and the Rosie + Elle card asks for two. Each failure is acted on once (state/account_pool.json).
Run: python core/account_pool.py [--dry]
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))
OUT = STATE / "account_pool.json"
ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc
TARGET = 2
WORDS = 'Vincent 2026-11-06 (PC Claude chat): spare accounts so a ban never stops production; "Rosie need to tick them with elle"'


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(obj: dict) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".account_pool.", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False, default=str)
    os.chmod(tmp, 0o644)
    os.replace(tmp, OUT)


def _open_tests() -> dict:
    """profile_id -> open Test ids (no decision, no end), Production included."""
    out: dict = {}
    for c in (_load(STATE / "campaigns.json", {}) or {}).get("campaigns") or []:
        if not isinstance(c, dict) or c.get("end") or ((c.get("qualification_read") or {}).get("decision") or {}).get("value"):
            continue
        for pid in [p for p in (c.get("profile_ids") or [c.get("profile_id")]) if p]:
            out.setdefault(pid, []).append({"id": c["id"], "stage": c.get("ofm_stage"),
                                            "cluster": (c.get("strategy_cluster") or {}).get("id") if isinstance(c.get("strategy_cluster"), dict) else c.get("strategy_cluster")})
    return out


def _failed(profiles: list, checks: dict) -> dict:
    """profile_id -> why it failed (retired / archived, reads restricted, REPLACE decision)."""
    out = {}
    for p in profiles:
        pid = p.get("id")
        if p.get("platform") not in (None, "instagram"):
            continue
        if p.get("retired") or p.get("archived") or p.get("discarded"):
            out[pid] = "retired" if p.get("retired") else "archived"
        elif (checks.get(pid) or {}).get("state") == "bad":
            out[pid] = "reads restricted"
    for c in (_load(STATE / "campaigns.json", {}) or {}).get("campaigns") or []:
        d = ((c.get("qualification_read") or {}).get("decision") or {})
        if isinstance(c, dict) and str(d.get("value") or "").upper() == "REPLACE" and c.get("profile_id"):
            out.setdefault(c["profile_id"], "Qualification decided REPLACE")
    return out


def _elle_card(pid: str) -> str | None:
    """acctfail-1201: Elle's ONE card for this failed account (core/autoloop._operator_card, source_key manual:acctfail-<pid>), any
    status. It already tells her to make a new account, so the pool adds no second Elle card."""
    ts = (_load(STATE / "work_planning.json", {}) or {}).get("tasks") or []
    ts = list(ts.values()) if isinstance(ts, dict) else ts
    return next((t.get("id") for t in ts if isinstance(t, dict) and t.get("source_key") == f"manual:acctfail-{pid}"), None)


def compute(now: datetime) -> dict:
    reg = _load(STATE / "accounts.json", {}) or {}
    profiles = [p for p in reg.get("profiles") or [] if isinstance(p, dict) and p.get("id")]
    checks = (_load(STATE / "account_checks.json", {}) or {}).get("accounts") or {}
    tests = _open_tests()
    try:
        import checklist_auto as CA
        cl = {a.get("profile_id"): a for a in CA.cached_all().get("accounts") or []} if hasattr(CA, "cached_all") else \
             {a.get("profile_id"): a for a in CA.all_accounts().get("accounts") or []}
    except Exception:  # noqa: BLE001
        cl = {}
    planned = set(((_load(STATE / "auto_tests.json", {}) or {}).get("planned") or {}).keys())
    failed = _failed(profiles, checks)
    live = [p for p in profiles if p["id"] not in failed and p.get("platform") in (None, "instagram")]
    rows, spares = [], []
    for p in live:
        pid = p["id"]
        a = cl.get(pid) or {}
        complete = bool(a.get("complete")) if a else (p.get("account_origin") != "fresh")
        in_use = bool(tests.get(pid)) or pid in planned
        role = "in use" if in_use else ("spare" if complete else "in setup")
        rows.append({"profile_id": pid, "label": p.get("label"), "handle": a.get("handle") or p.get("ig_handle"), "role": role,
                     "tests": [t["id"] for t in tests.get(pid, [])], "setup_done": a.get("done"), "setup_total": a.get("total")})
        if role == "spare":
            spares.append(pid)
    return {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "target": TARGET, "ready": len(spares), "spares": spares, "accounts": rows,
            "failed": failed, "tests_by_account": tests}


def run(dry: bool = False, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    out = compute(now)
    prev = _load(OUT, {}) or {}
    first = not prev
    known = dict(prev.get("known_failed") or {})
    assigned = dict(prev.get("assigned") or {})
    cards = dict(prev.get("cards") or {})
    actions = []
    free = [s for s in out["spares"] if s not in assigned.values()]
    for pid, why in out["failed"].items():
        if pid in known:
            continue
        known[pid] = {"why": why, "at": out["at"]}
        if first:   # baseline: accounts that failed before the pool existed are not acted on
            continue
        carried = (prev.get("tests_by_account") or {}).get(pid) or []
        if not carried:
            continue
        spare = free.pop(0) if free else None
        if spare:
            assigned[pid] = spare
        label = next((r["label"] for r in (prev.get("accounts") or []) if r["profile_id"] == pid), pid)
        slabel = next((r["label"] for r in out["accounts"] if r["profile_id"] == spare), spare) if spare else None
        actions.append({"failed": pid, "why": why, "tests": [t["id"] for t in carried], "spare": spare})
        if dry:
            continue
        try:
            import auto_verdict as AV
            by = (now.astimezone(ICT).date() + timedelta(days=2)).isoformat()
            prod = [t for t in carried if t.get("stage") == "production"]
            body = (f"{WORDS}. {label} failed ({why}) while carrying {', '.join(t['id'] + ' ' + str(t.get('stage')) + ' ' + str(t.get('cluster') or '') for t in carried)}. "
                    + (f"Spare {slabel} takes its place: its Qualification / Stage A card opens by itself from the portfolio plan. "
                       if spare else "No spare is ready, so the slot waits for the next account Rosie and Elle finish. ")
                    + (f"Production {', '.join(str(t.get('cluster')) for t in prod)} cannot move by itself. Default: start it on "
                       f"{slabel} right after its Qualification passes, by {by}." if prod and spare else
                       "Default: nothing else changes." if not prod else f"Default: Production waits for the next ready account, by {by}."))
            r = AV._card("custom", "chief", f"Account failed: {label} ({why}); spare {'assigned: ' + str(slabel) if spare else 'not ready'}",
                         body, "", f"pool-failed-{pid}", True, links_ok=False)
            cards[f"failed-{pid}"] = (r or {}).get("id")
            need = TARGET - (len(free))
            elle = _elle_card(pid)
            if elle:   # acctfail-1201 (Vincent 2026-12-01): her account card already says "make a new account"; one Elle card, never two
                cards[f"next-spare-{pid}"] = f"in Elle's account card {elle} (one card per failed account, acctfail-1201)"
            else:
                r2 = AV._card("custom", "coo", f"Set up the next spare account ({max(1, need)} needed to keep {TARGET} ready)",
                              f"{WORDS}. {label} failed ({why}){' and spare ' + str(slabel) + ' took its place' if spare else ''}. Rosie: with Elle, "
                              f"create and set up {max(1, need)} new account(s) (logins, email, 2FA, profile look, Account Status, Zernio "
                              "connect). Every checklist item is confirmed by Rosie with Elle; the account becomes a spare when its checklist "
                              "is complete and no Test uses it.", "", f"pool-next-spare-{pid}", True, links_ok=False)
                cards[f"next-spare-{pid}"] = (r2 or {}).get("id")
        except Exception as e:  # noqa: BLE001
            cards[f"error-{pid}"] = f"{type(e).__name__}: {str(e)[:160]}"
    # ctrlfix-1107 (Vincent 2026-11-07 "Yes, fix all"; R-SPARES): every past failure was pre-marked "known", so ready 0 of 2 never
    # raised anything. Below target -> ONE COS card per ICT week, with a default.
    if out["ready"] < TARGET:
        wk = now.astimezone(ICT).strftime("%G-W%V")
        setup = sorted([r for r in out["accounts"] if r["role"] != "spare" and r.get("setup_total")],
                       key=lambda r: -(r.get("setup_done") or 0) / max(1, r.get("setup_total") or 1))
        by = (now.astimezone(ICT).date() + timedelta(days=3)).isoformat()
        names = ", ".join(f"{r['handle'] or r['profile_id']} {r['setup_done']}/{r['setup_total']} ({r['role']})" for r in setup[:6]) or "none"
        body = (f"{WORDS}. R-SPARES: {out['ready']} of {TARGET} spare accounts are ready (checklist complete, no Test, not planned). "
                f"Accounts in setup or planned: {names}. Rosie + Elle finish checklists; an account planned for Qualification is not a spare. "
                f"Default: Rosie and Elle finish the setup checklist of the two closest accounts that no Test or plan uses, by {by}; "
                "no Test moves.")
        if not dry:
            try:
                import auto_verdict as AV
                r = AV._card("custom", "chief", f"Spare accounts: {out['ready']} of {TARGET} ready (R-SPARES)", body, "",
                             f"pool-below-target-{wk}", True, links_ok=False)
                cards[f"below-target-{wk}"] = (r or {}).get("id")
            except Exception as e:  # noqa: BLE001
                cards[f"error-below-target-{wk}"] = f"{type(e).__name__}: {str(e)[:160]}"
        actions.append({"below_target": out["ready"], "target": TARGET, "week": wk})
    out.update(known_failed=known, assigned=assigned, cards=cards, actions=actions,
               rule=f"Target {TARGET} ready spares (checklist complete, no Test, not planned). A failed account that carried a Test "
                    "gets a spare at once plus one COS card; Rosie + Elle get a card to set up the next spare.")
    if not dry:
        _write(out)
    return out


if __name__ == "__main__":
    r = run(dry="--dry" in sys.argv)
    print(json.dumps({k: r[k] for k in ("target", "ready", "spares", "actions", "cards")} |
                     {"accounts": [(a["label"], a["role"], a["tests"], f"{a['setup_done']}/{a['setup_total']}") for a in r["accounts"]],
                      "failed": r["failed"]}, indent=1, ensure_ascii=False, default=str))
