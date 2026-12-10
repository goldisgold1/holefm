"""winner_milk (ap1129 BE): winner milking state, read-only, from existing records (R-WINNER-RECYCLE, filed Nov 29, pending until
it binds Mon Nov 30 06:00 ICT). Nothing here posts, makes or queues a variant.

UNLOCK per account, all three (re-filed Nov 28 20:34Z): her profile-visit step passed in Production (pmf_ladder fit gate "pos"),
200+ followers, and a person's tick that the Trial Reel option shows on that account.
WINNER: a Reel under 7 days old, views 5x+ that account's own 30-day median, 3,000+ views, US share 30%+ (unknown = not a winner).
VARIANTS: one small change each (filter, timing, first frame, outfit colour within her current look), Trial Reels only, at most 3 a day per account, each read at 72 h.
STOP: views decline (two read variants in a row under her median), a variant under US 30%, or 6 variants.
Numbers are the rule's defaults (to be reset from our own readings).

Records (MEASURED Nov 28): views from the publisher (state/my_reels/<profile>.json); US share per Reel only from the phone
(state/pixel_reads/*.json, last read Nov 7); followers: no record holds our accounts' follower counts today, so every account
reads "followers not on record" and stays locked; variants: no record exists yet (state/winner_variants.json is read if it ever
appears; this module never writes it).

The ONE writer here: set_tick() owns state/trial_reel_ticks.json (the Trial Reel option tick, Vincent or Elle only). No button
is wired to it yet.
"""
from __future__ import annotations

import json
import os
import statistics
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = Path(os.environ.get("WINNER_MILK_STATE_DIR") or ROOT / "state")
TICKS = STATE / "trial_reel_ticks.json"
RULE = "R-WINNER-RECYCLE"
WIN_X, MIN_VIEWS, MAX_AGE_D, US_LINE = 5.0, 3000, 7, 30.0
MAX_A_DAY, READ_H, MAX_VARIANTS, UNLOCK_FOLLOWERS = 3, 72, 6, 200
WINDOW_DAYS, MIN_MEDIAN_N = 30, 3
TICKERS = ("Vincent", "Elle")


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _ts(s):
    try:
        t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def median30(reels: list, now: datetime):
    v = [_num(r.get("views")) for r in reels if _ts(r.get("published_at")) and now - _ts(r.get("published_at")) <= timedelta(days=WINDOW_DAYS)]
    v = [x for x in v if x is not None]
    return float(statistics.median(v)) if len(v) >= MIN_MEDIAN_N else None


def winner_check(reel: dict, median, now: datetime) -> dict:
    """fails = conditions read and not met; missing = readings we do not hold. winner only when nothing fails or is missing.
    would_be = nothing fails and the US share is the only missing reading."""
    fails, missing = [], []
    views, at, us, med = _num(reel.get("views")), _ts(reel.get("published_at")), _num(reel.get("us_pct")), _num(median)
    if views is None:
        missing.append("views")
    if at is None:
        missing.append("post date")
    elif now - at >= timedelta(days=MAX_AGE_D):
        fails.append("7 days or older")
    if med is None:
        missing.append("her 30-day median")
    elif views is not None and views < WIN_X * med:
        fails.append("views under 5x her median")
    if views is not None and views < MIN_VIEWS:
        fails.append("under 3,000 views")
    if us is None:
        missing.append("US share")
    elif us < US_LINE:
        fails.append("US share under 30%")
    return {"winner": not fails and not missing, "would_be": not fails and missing == ["US share"], "fails": fails, "missing": missing,
            "x_median": round(views / med, 1) if views is not None and med else None}


def visits_step(mid: str, ladder: dict | None) -> dict:
    """Condition 1: her profile-visit step (the PMF ladder's fit gate "pos", the same record the Bird's-eye road reads as
    "Reel persona"). done = passed; any other state = not passed; no ladder / no gate = not read yet."""
    m = next((x for x in (ladder or {}).get("models") or [] if isinstance(x, dict) and x.get("id") == mid), None)
    g = next((x for x in ((m or {}).get("fit") or {}).get("gates") or [] if isinstance(x, dict) and x.get("key") == "pos"), None)
    if not g or not g.get("state"):
        return {"state": "not read yet", "value": None}
    return {"state": "passed" if g.get("state") == "done" else "not passed", "value": g.get("value") or None}


def unlock(followers, tick: dict | None, visits: dict | None = None) -> dict:
    """All three (re-filed Nov 28 20:34Z): (1) her profile visits passed in Production, (2) 200+ followers, (3) the Trial Reel tick.
    chips: one per condition, profile visits first; why: every unmet condition, in that order."""
    vs = (visits or {}).get("state") or "not read yet"
    f = _num(followers)
    on = bool((tick or {}).get("on"))
    chips = [{"key": "visits", "ok": vs == "passed",
              "text": "profile visits at target" + ("" if vs == "passed" else " · not passed yet" if vs == "not passed" else " · not read yet")},
             {"key": "followers", "ok": f is not None and f >= UNLOCK_FOLLOWERS,
              "text": "200+ followers · not on record" if f is None else f"{int(f)} of 200 followers" if f < UNLOCK_FOLLOWERS else "200+ followers"},
             {"key": "tick", "ok": on, "text": "Trial Reel option · " + ("ticked" if on else "not ticked")}]
    miss = [c["text"] for c in chips if not c["ok"]]
    return {"unlocked": not miss, "why": " · ".join(miss) if miss else "all three hold", "chips": chips}


def stop_state(variants: list, median) -> dict:
    """Variants in posting order. Only read variants (72 h) count; an unread one never counts as a decline."""
    med = _num(median)
    n = len(variants or [])
    read = [v for v in variants or [] if v.get("read") and _num(v.get("views")) is not None]
    for v in read:
        us = _num(v.get("us_pct"))
        if us is not None and us < US_LINE:
            return {"stop": True, "why": "a variant fell under US 30%", "count": n}
    if med is not None and len(read) >= 2 and all(_num(v["views"]) < med for v in read[-2:]):
        return {"stop": True, "why": "views declined: two in a row under her median", "count": n}
    if n >= MAX_VARIANTS:
        return {"stop": True, "why": "6 variants: enough samples", "count": n}
    return {"stop": False, "why": None, "count": n}


def room_today(variants: list, now: datetime) -> dict:
    day = now.date()
    k = sum(1 for v in variants or [] if _ts(v.get("posted_at")) and _ts(v["posted_at"]).date() == day)
    return {"today": k, "may_post": k < MAX_A_DAY}


# ------------------------------------------------------------------ the one writer: the Trial Reel option tick
def _load(p: Path, default):
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        return d if isinstance(d, type(default)) else default
    except (OSError, ValueError):
        return default


def ticks(path: Path | None = None) -> dict:
    a = _load(path or TICKS, {}).get("accounts")
    return a if isinstance(a, dict) else {}


def set_tick(person, profile_id: str, on: bool, path: Path | None = None) -> dict:
    """Vincent or Elle confirms (or takes back) that the Trial Reel option shows on this account. Atomic; a repeat is a no-op."""
    if person not in TICKERS:
        raise PermissionError("Only Vincent or Elle can tick the Trial Reel option.")
    p = Path(path or TICKS)
    doc = _load(p, {})
    accs = doc.setdefault("accounts", {})
    cur = accs.get(profile_id) or {"history": []}
    if cur.get("on") == bool(on):
        return cur
    at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    cur.update(on=bool(on), by=person, at=at)
    cur["history"] = (cur.get("history") or []) + [{"on": bool(on), "by": person, "at": at}]
    accs[profile_id] = cur
    doc["rule"] = RULE
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".trial_reel_ticks.", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    os.replace(tmp, p)
    return cur


# ------------------------------------------------------------------ read-only live state
def _canon(u) -> str:
    u = str(u or "").split("?")[0].rstrip("/")
    return u.replace("://instagram.com", "://www.instagram.com").lower()


def _phone(sd: Path) -> dict:
    out = {}
    d = sd / "pixel_reads"
    for f in sorted(d.glob("*.json")) if d.is_dir() else []:
        for row in (_load(f, {}) or {}).get("rows") or []:
            if isinstance(row, dict) and row.get("reel_url"):
                out[_canon(row["reel_url"])] = row
    return out


def model_state(accounts: list, state_dir: Path | None = None, now: datetime | None = None, followers: dict | None = None,
                visits: dict | None = None) -> dict:
    """accounts = [{profile_id, handle}] of one model. followers = {profile_id: n} when a record exists (none today)."""
    sd = Path(state_dir or STATE)
    now = now or datetime.now(timezone.utc)
    phone, tk = _phone(sd), ticks(sd / "trial_reel_ticks.json")
    var_doc = _load(sd / "winner_variants.json", {})
    out = []
    for a in accounts or []:
        pid = a.get("profile_id")
        doc = _load(sd / "my_reels" / f"{pid}.json", {})
        reels = []
        for x in doc.get("reels") or []:
            if not isinstance(x, dict):
                continue
            ph = phone.get(_canon(x.get("url"))) or {}
            reels.append({"url": x.get("url"), "thumb": x.get("thumbnail_url") or None, "published_at": x.get("published_at"),
                          "views": _num((x.get("metrics") or {}).get("views")), "us_pct": _num(ph.get("us_pct"))})
        med = median30(reels, now)
        fol = (followers or {}).get(pid)
        u = unlock(fol, tk.get(pid), visits)
        winners, would, past = [], [], []
        for r in reels:
            c = winner_check(r, med, now)
            row = dict(r, check=c, age_d=round((now - _ts(r["published_at"])).total_seconds() / 86400, 1) if _ts(r["published_at"]) else None)
            if c["winner"]:
                vs = [v for v in ((var_doc.get("winners") or {}).get(_canon(r["url"])) or {}).get("variants") or [] if isinstance(v, dict)]
                row.update(variants=vs, stop=stop_state(vs, med), room=room_today(vs, now), milking=u["unlocked"])
                winners.append(row)
            elif c["would_be"]:
                would.append(row)
            elif (r["views"] or 0) >= MIN_VIEWS and med and r["views"] >= WIN_X * med and "7 days or older" in c["fails"]:
                past.append(row)   # popped, but too old to milk (shown only as the honest empty state)
        past.sort(key=lambda r: r["published_at"] or "", reverse=True)
        out.append({"profile_id": pid, "handle": a.get("handle"), "followers": fol, "tick": tk.get(pid), "unlock": u, "median": med,
                    "reels_30d": sum(1 for r in reels if _ts(r["published_at"]) and now - _ts(r["published_at"]) <= timedelta(days=WINDOW_DAYS)),
                    "winners": winners, "would_be": would, "past": past[:1]})
    return {"rule": RULE, "accounts": out, "visits": visits or {"state": "not read yet", "value": None}, "variants_on_record": bool(var_doc),
            "phone_rows": len(phone)}


def live(mid: str, now: datetime | None = None) -> dict:
    import sys
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import models as M
    md = M.load()
    accs = [{"profile_id": a["profile_id"], "handle": str(a.get("handle") or "").lstrip("@")} for a in M.accounts(md)
            if a.get("model") == mid and a.get("platform") == "instagram"]
    try:
        import pmf_ladder as PL
        lad = PL.api_get("Vincent")[0]
    except Exception:  # noqa: BLE001  unreadable ladder = condition 1 not read yet = locked
        lad = None
    return dict(model_state(accs, now=now, visits=visits_step(mid, lad)), model=mid)


# ------------------------------------------------------------------ read route (ships OFF; not registered in the dashboard)
SWITCH = STATE / "birdseye_signals.json"   # {"on": true} turns the read route on; missing or unreadable = OFF


def _switch_on(path=None) -> bool:
    try:
        return bool(json.loads(Path(path or SWITCH).read_text(encoding="utf-8")).get("on"))
    except (OSError, ValueError, AttributeError):
        return False


def api_get(q: dict, person, switch_path=None) -> tuple[dict, int]:
    """GET ?model=M1 for Vincent or Elle. Read-only. OFF until the switch file says on (and the lead registers the route)."""
    if not _switch_on(switch_path):
        return {"ok": False, "off": True, "error": "switched off"}, 404
    if person not in ("Vincent", "Elle"):
        return {"ok": False, "error": "Sign in as Vincent or Elle."}, 403
    mid = (q or {}).get("model")
    mid = str((mid[0] if isinstance(mid, list) and mid else mid) or "")
    if not mid:
        return {"ok": False, "error": "model missing"}, 400
    return dict(live(mid), ok=True), 200


if __name__ == "__main__":
    import sys
    print(json.dumps(live(sys.argv[1] if len(sys.argv) > 1 else "M1"), indent=1, default=str)[:6000])
