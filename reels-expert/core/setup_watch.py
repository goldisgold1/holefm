"""L34 new accounts: Rosie ticks every setup item WITH Elle (Vincent 2026-11-06: "Rosie need to tick them with elle"); 7-day limit.
The server no longer saves data-verified items as ticks: they are listed on Rosie's daily card as "looks done in the data: confirm
with Elle"; the 5 ticks it saved earlier on Nov 6 are listed as "ticked by the server: confirm with Elle" until Rosie re-saves them.
Rosie saves each confirmed item with the hole.fm tool marketing_account_setup_update (the normal account-setup path).
(Original v1 text follows.) L34 new accounts: setup ticks itself, Elle + Rosie finish the rest within 7 days (PC Claude 2026-11-06; Vincent: "the setup
items tick for us she will work with rosie for that"; warm-up pass/fail dropped by Vincent the same day).

Hourly (core/ops_watch.py), for every live fresh Instagram account whose launch checklist is not complete:
  1. Save the ticks hole.fm verifies from data (checklist_auto state "auto") as confirmations through the normal
     account-setup path (fresh_accounts.apply, same as the Accounts checklist), so the pinned Qualification gate sees them.
     The planned Qualification card then becomes a real one by itself when the last item is done (auto_tests).
  2. ONE standing card for Elle + Rosie (owner coo), refreshed each ICT day: per account, day N of 7, what is left and who
     does it (Elle: email, 2FA, profile look, Account Status, Zernio connect; Strategist: existing inputs).
  3. Day 7 passed and still incomplete: one card for the Chief of Staff per account. Default: keep the account and keep
     pushing daily; it is retired only on Vincent's or Elle's word.
  4. Qualification bank: an account 2 items or less from done needs 6 banked Reels; if the bank is short, one Analyst card a
     week (record the 48 h evidence of passing Reels so they bank).
Writes state/setup_watch.json. Run: python core/setup_watch.py [--dry]
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))
OUT = STATE / "setup_watch.json"
ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc
LIMIT_DAYS = 7
BANK_NEED = 6
WORDS = 'Vincent 2026-11-06: "the setup items tick for us she will work with rosie for that" / "Rosie need to tick them with elle"'
ROSIE_HOW = ("Rosie: go through each item with Elle (she checks it on the phone / in the account), then save it with the hole.fm tool "
             "marketing_account_setup_update: checks {item: {confirmed: true, evidence: 'Elle confirmed with Rosie <date>: <what she saw>'}}. "
             "Elle's own items (email, 2FA, profile look) can also be one tap in the Conquer COO inbox.")
SERVER_MARK = "(setup watch;"
ELLE_HOW = {"email_verified": "Elle: open the account's inbox once (Email verified)",
            "authenticator_2fa": "Elle: turn on Authenticator 2FA (status only, no codes)",
            "brand_profile": "Elle: profile photo, name and bio match the approved brand",
            "account_status": "Elle: open Instagram > Account Status and confirm it is clean (or the Pixel reader reads it)",
            "identity_verified": "Elle: connect the account to Zernio (then handle, Insights and tracking tick themselves)",
            "insights_ready": "ticks itself once Zernio shows Insights (needs the Zernio connection + a professional account)",
            "tracking_ready": "ticks itself once the Zernio feed and Insights are in",
            "schedule_read_ages": "ticks itself once the account has a Zernio feed",
            "existing_inputs": "Strategist: confirm the approved Position / Brand Core and references are reused",
            "cluster_format": "ticks itself from the planned Qualification card",
            "qualification_matrix": "ticks itself from the Test design setting"}


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(obj: dict) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".setup_watch.", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False, default=str)
    os.chmod(tmp, 0o644)
    os.replace(tmp, OUT)


def _ts(v):
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except (TypeError, ValueError):
        return None


def save_auto_ticks(pid: str, rows: list, dry: bool) -> list:
    """Persist the data-verified ticks through the account-setup path; returns the keys saved."""
    keys = [r for r in rows if r.get("tick") == "auto" and not r.get("confirmed") and r.get("required", True)]
    if not keys or dry:
        return [r["id"] for r in keys]
    import fresh_accounts as FA
    v = FA.view(pid)
    rev = v.get("revision")
    patch = {"checks": {r["id"]: {"confirmed": True, "evidence": (f"Auto-verified from data: {r.get('source') or 'hole.fm data'}"
                                                                   f"{' as of ' + r['as_of_ict'] if r.get('as_of_ict') else ''} "
                                                                   f"(setup watch; {WORDS})")[:1900]} for r in keys}}
    FA.apply(pid, "update", patch=patch, expected_revision=rev,
             request_id=f"setupwatch-{pid}-{int(time.time())}"[:120],
             reason="Setup watch: items verified from data saved as ticks (Vincent: the setup items tick for us)")
    return [r["id"] for r in keys]


def _bank_count() -> int:
    items = (_load(STATE / "qual_bank.json", {}) or {}).get("items") or {}
    vals = items.values() if isinstance(items, dict) else items
    return sum(1 for i in vals if isinstance(i, dict) and str(i.get("status") or "banked") not in ("removed", "archived", "retired"))


def _board_update(task_id: str, patch: dict, why: str) -> None:
    import auto_verdict as AV
    import work_planning as WP
    AV._apply(WP, "update", task_id=task_id, patch=patch, request_id=f"setupwatch-upd-{task_id[-12:]}-{int(time.time())}"[:120],
              reason=why)


def _tagof(x: dict) -> str:
    import re as _re
    m = _re.search(r"\bIG\s?(\d+)\b", str(x.get("label") or ""))
    return f"IG{m.group(1)}" if m else str(x.get("handle") or x.get("profile_id"))


def run(dry: bool = False, now: datetime | None = None) -> dict:
    import checklist_auto as CA
    import fresh_accounts as FA
    now = now or datetime.now(UTC)
    today = now.astimezone(ICT).date().isoformat()
    prev = _load(OUT, {}) or {}
    profiles = {p["id"]: p for p in FA.read_profiles() if not p.get("archived")}
    accts, saved, errors = [], {}, []
    for a in CA.all_accounts()["accounts"]:
        pid = a.get("profile_id")
        p = profiles.get(pid) or {}
        if a.get("error") or not p or p.get("account_origin") != "fresh" or a.get("complete"):
            continue
        # 2026-11-06: no server-saved ticks any more (save_auto_ticks is kept but not called): Rosie confirms with Elle
        try:
            chk = {c.get("id"): c for c in (FA.view(pid).get("checks") or []) if isinstance(c, dict)}
        except Exception as e:  # noqa: BLE001
            chk = {}
            errors.append(f"{pid} view: {type(e).__name__}: {str(e)[:120]}")
        server_ticked = [{"id": k, "label": c.get("label") or k} for k, c in chk.items()
                         if c.get("confirmed") and SERVER_MARK in str(c.get("evidence") or "")]
        confirm = [{"id": r["id"], "label": r.get("label"), "source": r.get("source")} for r in a.get("rows") or []
                   if r.get("required", True) and r.get("tick") == "auto" and not (chk.get(r["id"]) or {}).get("confirmed")]
        created = _ts(p.get("created"))
        day = (now - created).days + 1 if created else None
        left = [r for r in a.get("rows") or [] if r.get("required", True) and r.get("tick") not in ("manual", "auto")
                and not (chk.get(r["id"]) or {}).get("confirmed")]
        accts.append({"profile_id": pid, "handle": a.get("handle"), "label": p.get("label"), "day": day,
                      "over_limit": bool(day and day > LIMIT_DAYS), "done": a.get("done"), "total": a.get("total"),
                      "left": [{"id": r["id"], "label": r.get("label"), "how": ELLE_HOW.get(r["id"], r.get("note") or "")} for r in left]
                      + ([] if (a.get("cooldown") or {}).get("ready") else   # R-QUAL-FLOW: the gate's 12th step
                         [{"id": "cooldown", "label": "Cooldown start confirmed and 24-48 h passed",
                           "how": "Rosie: record the actual cooldown start with Elle's word (24-48 h) on the account checklist"}]),
                      "confirm_with_elle": confirm, "server_ticked": server_ticked,
                      "cooldown_ready": (a.get("cooldown") or {}).get("ready")})
    bank = _bank_count()
    near = [x for x in accts if len(x["left"]) <= 2]
    cards = dict(prev.get("cards") or {})
    if accts and not dry:
        import auto_verdict as AV
        lines = []
        for x in sorted(accts, key=lambda y: (-(y["day"] or 0), y["handle"] or "")):
            lines.append(f"{x['handle']} ({x['label']}): day {x['day']} of {LIMIT_DAYS}{' - OVER THE LIMIT' if x['over_limit'] else ''}, "
                         f"{x['done']} of {x['total']} done."
                         + (" Looks done in the data, confirm with Elle: " + "; ".join(str(i["label"]) for i in x["confirm_with_elle"]) + "."
                            if x["confirm_with_elle"] else "")
                         + (" Ticked by the server on Nov 6, confirm with Elle: " + "; ".join(str(i["label"]) for i in x["server_ticked"]) + "."
                            if x["server_ticked"] else "")
                         + (" Left: " + "; ".join(f"{i['how'] or i['label']}" for i in x["left"][:6]) if x["left"] else ""))
        title = f"New accounts setup: {len(accts)} open, day {max((x['day'] or 0) for x in accts)} of {LIMIT_DAYS} at most ({today})"
        try:   # R-QUAL-FLOW (2026-11-08): ONE clear Elle item: the qualify-now accounts first, the spares after (portfolio plan)
            _roles = {a.get("profile_id"): a.get("role") for a in
                      (((_load(STATE / "qual_flow_status.json", {}) or {}).get("facts") or {}).get("accounts") or [])}
            _q = [x for x in accts if _roles.get(x["profile_id"]) == "qualify"]
            _sp = [x for x in accts if _roles.get(x["profile_id"]) != "qualify"]
            if _q:
                title = (f"Finish {', '.join(_tagof(x) for x in _q)} setup" + (f" (then {', '.join(_tagof(x) for x in _sp)} as spares)" if _sp else "")
                         + f": {sum(len(x['left']) for x in _q)} items left ({today})")
        except Exception:  # noqa: BLE001
            pass
        details = (f"{WORDS}. Rosie works this with Elle every day and ticks every item with her. {ROSIE_HOW} "
                   "An account enters Stage A directly (6 distinct ECs x 1, zero RV2) when its last setup item is done.\n"
                   + "\n".join(lines))[:1990]
        import hashlib
        sig = hashlib.sha1((title + details).encode("utf-8")).hexdigest()[:16]
        try:
            cid = cards.get("standing")
            if cid:   # the card's current status, read from the board file (cheap; WP.view rebuilds the operating state)
                tasks = ((_load(STATE / "work_planning.json", {}) or {}).get("tasks")) or {}
                cur = tasks.get(cid) if isinstance(tasks, dict) else next((t for t in tasks if isinstance(t, dict) and t.get("id") == cid), None)
                if not cur or cur.get("status") in ("done", "cancelled"):
                    cid = None   # closed while accounts are still open: tomorrow's (today's) item is a new card
            if cid and (cards.get("standing_day") != today or cards.get("standing_sig") != sig) and now.astimezone(ICT).hour >= 7:
                # once a day (from 07:00 ICT) or when something changed: a board write rebuilds the operating state, so never hourly
                _board_update(cid, {"title": title[:200], "details": details, "scheduled_date": today},
                              "Setup watch: daily refresh of the new-accounts card")
                cards["standing_day"], cards["standing_sig"] = today, sig
            elif not cid:
                key = "setup-watch-standing" if not cards.get("standing") else f"setup-watch-{today}"
                r = AV._card("custom", "coo", title, details, "", key, True, links_ok=False)
                cards["standing"] = (r or {}).get("id")
                cards["standing_day"], cards["standing_sig"] = today, sig
        except Exception as e:  # noqa: BLE001
            errors.append(f"standing card: {type(e).__name__}: {str(e)[:200]}")
            if "unknown" in str(e).lower() or "not found" in str(e).lower():
                cards.pop("standing", None)   # the card was removed by hand: a new one is made next run
        for x in accts:
            if not x["over_limit"] or f"over-{x['profile_id']}" in cards:
                continue
            try:
                body = (f"{x['handle']} ({x['label']}) is on day {x['day']} of its {LIMIT_DAYS}-day setup limit with {x['done']} of {x['total']} "
                        "checklist items done. Left: " + "; ".join(i["how"] or i["label"] for i in x["left"]) +
                        ". Default: keep the account and keep pushing daily with Elle + Rosie; it is retired only on Vincent's or "
                        f"Elle's word (retiring frees its phone user). Default: keep, by {(now.astimezone(ICT).date() + timedelta(days=3)).isoformat()}.")
                r = AV._card("custom", "chief", f"{x['label'] or x['handle']} setup is over {LIMIT_DAYS} days ({x['done']} of {x['total']})",
                             body, "", f"setup-over7-{x['profile_id']}", True, links_ok=False)
                cards[f"over-{x['profile_id']}"] = (r or {}).get("id")
            except Exception as e:  # noqa: BLE001
                errors.append(f"over-limit card {x['profile_id']}: {type(e).__name__}: {str(e)[:160]}")
        wk = now.strftime("%G-W%V")
        if False and near and bank < BANK_NEED * len(near) and f"bank-{wk}" not in cards:  # drop-qual-1207: qual bank retired
            try:
                body = (f"{len(near)} new account(s) are 2 items or less from Qualification ({', '.join(x['handle'] for x in near)}); each needs "
                        f"{BANK_NEED} banked Qualification Reels, the bank holds {bank}. Record the 48 h evidence (geo basis = accounts "
                        "reached) of Reels that passed US share 30%+ and 100+ views so they bank by themselves (qual bank rule); "
                        "otherwise the Producer makes the Qualification Reels when the card turns real.")
                r = AV._card("custom", "analyst", f"Qualification bank short: {bank} of {BANK_NEED * len(near)} for new accounts", body, "",
                             f"setup-bank-{wk}", True, links_ok=False)
                cards[f"bank-{wk}"] = (r or {}).get("id")
            except Exception as e:  # noqa: BLE001
                errors.append(f"bank card: {type(e).__name__}: {str(e)[:160]}")
    out = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "rule": f"{LIMIT_DAYS}-day setup limit; data ticks save themselves; Elle + Rosie do the rest",
           "accounts": accts, "saved_ticks": saved, "bank": bank, "bank_need_each": BANK_NEED, "cards": cards, "errors": errors}
    if not dry:
        _write(out)
    return out


if __name__ == "__main__":
    print(json.dumps(run(dry="--dry" in sys.argv), indent=1, ensure_ascii=False, default=str)[:6000])
