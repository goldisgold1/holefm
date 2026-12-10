"""steer (steer-1116): the steering wheel, throttle and gauge records. Vincent 2026-11-16: "we need to add a steering and throttle
system that control downstream", "the game now is us steering and the bot follow".

The wheel itself already exists and stays where it is: core/business_state.py start_parent_version -> freeze_parent_version
(owner freezes POS-02 / ICP-02), cards in state/parent_cards.json. Both are connector-pinned: this module only READS
business_state.snapshot(). What it adds:
  1. Changeover. When the frozen pair differs from the live version, sync() opens ONE changeover with four to-do cards
     (producer: ref pic, coo: profile, strategist: clusters, chief: brief every bot). The new version goes live only when all
     four are ticked. Until then the old version stays live.
  2. The gate. After go-live, may_start(test) refuses new work on a Test stamped with an older Position (jobs already made are
     untouched). Unknown or unreadable = allowed; the gate never invents a block.
  3. Throttle. One record (accounts cap, Reels per account a month, spend cap, mode). Written by Vincent only.
  4. Gauge inputs. version_on(day) for the daily log; record_pv() for Elle's hand-typed profile visits until the Pixel is back.

Files (all under state/): steer.json, throttle.json, profile_visits.json.
    python3 -m core.steer [--sync] [--dry]
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("STEER_STATE_DIR") or ROOT / "state")
STORE = STATE / "steer.json"
THROTTLE = STATE / "throttle.json"
PV = STATE / "profile_visits.json"
LOCK = STATE / ".steer.lock"
ICT = timezone(timedelta(hours=7))
PEOPLE = ("Vincent", "Elle")
WORDS = 'Vincent 2026-11-16 "we need to add a steering and throttle system that control downstream"'

TODO = (  # item, owner, title, details
    ("ref_pic", "producer", "New positioning {to}: check her ref pic fits it",
     "The owner froze {to} (was {frm}). If the hair or look changed, swap the reference picture; if not, confirm the current one fits. "
     "Close this card when done."),
    ("profile", "coo", "New positioning {to}: rewrite bio, pins, highlights, Story themes",
     "The owner froze {to} (was {frm}). Rewrite her profile layer to the new Position card on every account. Close when done."),
    ("clusters", "strategist", "New positioning {to}: re-check which clusters fit",
     "The owner froze {to} (was {frm}). Mark clusters that no longer fit the new Position; plan the next Tests from ones that do. Close when done."),
    ("brief", "chief", "New positioning {to}: brief every bot",
     "The owner froze {to} (was {frm}). Send each bot one short brief on what changed, collect each acknowledgement, close when all have."),
)
THROTTLE_DEFAULT = {"reels_per_day": None, "reels_per_account_month": 30, "spend_cap_month": 200, "mode": "ramp-up"}
# [cap-1117] Vincent 2026-11-17: "We shouldnt just have account cap" -> no account cap. Accounts follow from clusters and Reels.
# reels_per_day None = no business Reel cap (the accounts' own limits below set it). Per-account limits are rules, not throttle:
# ap1129 L1, Nov 29 decision (owner pick through the lead, ap1129 L1): the rule table's newer number wins, R-PACE / R-POST-CAP = 4 a day per account:
# Production 6 -> 4 a day per account (R-CAPACITY said 6 on Nov 17; R-PACE says 4 and R-POST-CAP makes 4 the posting cap).
# picker-1202, Dec 2 (Vincent, work tracker, trial Reels): "B: 6 normal + 12 trials for the whole account" (per account a day):
# Production 4 -> 6. This dict is the ONE home of the number: capacity_check, autopost.post_cap (the cap once R-POST-CAP is live;
# slot_plan, job_starter and the send step read it there), views_target and business_map read it here; the rules only describe it.
LIMITS = {"prod_reels_per_account_day": 6, "trial_reels_per_account_day": 12, "clusters_per_account": 3}
LIMITS_WORDS = ('Vincent 2026-11-17: "6 normal reels per day ( for productions ) and up to 12 trials reels space out per day"; '
                'Nov 29 (owner pick, the rule table\'s newer number wins): 4 Production Reels a day per account (R-PACE, R-POST-CAP); '
                'Dec 2 (work tracker): "B: 6 normal + 12 trials for the whole account"')
STARTER_SHARE = {"reels_per_day": 6, "spend_cap_month": 50}   # TARGET: a launching / live model gets this until Vincent sets hers
MODES = ("ramp-up", "steady", "scale")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


@contextmanager
def _locked():
    STATE.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lf, fcntl.LOCK_UN)


def load() -> dict:
    return _read(STORE, {})


def _M():
    try:
        import models as M
    except ImportError:   # python -m core.x
        from core import models as M
    return M


def _first_id() -> str:
    try:
        return _M().default()
    except Exception:  # noqa: BLE001
        return "M1"


def _models_default() -> list[dict]:
    """[steer-models-1117] Every model: id, name, first, status; a model other than the first carries her own frozen pair
    (her model record's offer: position / icp / brand_core). The first model's pair stays business_state's (sync reads it)."""
    M = _M()
    d = M.load()
    out = []
    for m in M.all_models(d):
        first = m["id"] == M.default(d)
        row = {"id": m["id"], "name": str(m.get("name") or m["id"]), "first": first, "status": m.get("status")}
        if not first:
            o = M.offer(m["id"], d)
            row["pair"] = {"pos": str(o.get("position") or ""), "icp": str(o.get("icp") or ""), "bc": str(o.get("brand_core") or "")}
        out.append(row)
    return out


def _models_safe(models=None) -> list[dict]:
    try:
        ms = (models or _models_default)() or []
    except Exception:  # noqa: BLE001 - models unreadable: the first model alone, as before
        ms = []
    if not any(m.get("first") for m in ms):
        ms = [{"id": _first_id(), "name": "", "first": True, "status": "live"}] + [m for m in ms if not m.get("first")]
    return ms


def _slot_of(s: dict, model: str | None) -> dict:
    """The first model's wheel lives at the top of steer.json (unchanged since steer-1116); every other model's under models.<id>."""
    if model and model in (s.get("models") or {}):
        return s["models"][model]
    return s


def _pair(snap: dict) -> dict:
    g = lambda k: str(((snap or {}).get(k) or {}).get("id") or "")
    return {"pos": g("active_position"), "icp": g("active_icp"), "bc": g("active_brand_core")}


def _default_snapshot() -> dict:
    sys.path.insert(0, str(ROOT / "core"))
    import business_state as BS
    return BS.snapshot()


def _default_card(owner: str, title: str, details: str, key: str):
    sys.path.insert(0, str(ROOT / "core"))
    import auto_verdict as AV
    return AV._card("custom", owner, title, details, "", key, True)


def _default_status() -> dict:
    sys.path.insert(0, str(ROOT / "core"))
    import auto_verdict as AV
    _wp, _rev, tasks = AV._board()
    return {k: v.get("status") for k, v in tasks.items()}


def _maybe_live(s: dict) -> None:
    ch = s.get("change")
    if ch and all(r.get("done_at") for r in ch["todo"]):
        now = _now()
        s.setdefault("history", []).append({**ch, "live_at": now, "prev_live": s.get("live")})
        s["live"] = {**ch["to"], "live_at": now}
        s.pop("change", None)
        s.setdefault("log", []).append({"at": now, "what": f"{ch['to']['pos']} live"})


def _sync_one(slot: dict, pair: dict, m: dict, mk, status_fn, cache: dict, dry: bool) -> None:
    """One model's wheel: adopt, open a changeover when her frozen pair moved, make her 4 cards, tick them from the board."""
    first = m.get("first", True)
    tag = "" if first else f"{m.get('name') or m['id']}: "        # [steer-models-1117] her cards say whose they are
    kp = "steer-" if first else f"steer-{m['id']}-"
    if not slot.get("live"):
        slot["live"] = {**pair, "live_at": _now(), "adopted": True}
        slot.setdefault("log", []).append({"at": _now(), "what": f"adopted {pair['pos']}x{pair['icp']} as live"})
    else:
        live = {k: slot["live"].get(k, "") for k in ("pos", "icp", "bc")}
        ch = slot.get("change")
        if live != pair and not (ch and ch.get("to") == pair):
            cid = f"{pair['pos']}x{pair['icp']}-{_now()[:10]}"
            slot["change"] = {"id": cid, "from": live, "to": pair, "opened_at": _now(),
                              "todo": [{"item": it, "owner": ow, "card": None, "done_by": None, "done_at": None} for it, ow, _t, _d in TODO]}
            slot.setdefault("log", []).append({"at": _now(), "what": f"changeover {live['pos']} -> {pair['pos']} opened"})
    ch = slot.get("change")
    if ch and not dry:
        for row, (it, ow, title, details) in zip(ch["todo"], TODO):
            if row.get("card") or row.get("done_at"):
                continue
            fmt = {"to": ch["to"]["pos"], "frm": ch["from"]["pos"]}
            tick = f"steer.tick('{it}')" if first else f"steer.tick('{it}', model='{m['id']}')"
            try:
                r = mk(ow, tag + title.format(**fmt), tag + details.format(**fmt) + f"\n\nTick: {tick}. {WORDS}", f"{kp}{ch['id']}-{it}")
                row["card"] = (r or {}).get("id")
            except Exception as exc:  # noqa: BLE001 - retried next sync
                row["card_error"] = str(exc)[:200]
        try:  # Q11: the owner closing the card is the tick; a cancelled card is flagged, never counted
            if "st" not in cache:
                cache["st"] = status_fn() or {}
            st = cache["st"]
            for row in ch["todo"]:
                if row.get("card") and not row.get("done_at"):
                    if st.get(row["card"]) == "done":
                        row.update(done_by=row["owner"], done_at=_now(), card_cancelled=False)
                    elif st.get(row["card"]) == "cancelled":
                        row["card_cancelled"] = True
            _maybe_live(slot)
        except Exception as exc:  # noqa: BLE001 - board unreadable: ticks wait for the next sync
            slot.setdefault("log", []).append({"at": _now(), "what": f"card status unreadable: {str(exc)[:120]}"})
            slot["log"] = slot["log"][-200:]


def sync(snapshot=None, make_card=None, dry: bool = False, card_status=None, models=None) -> dict:
    """Every model's wheel (steer-models-1117): compare her frozen pair with her live version; open her changeover (4 cards)
    when they differ. The first model's pair is business_state's; another model's is her model record's offer. Idempotent."""
    ms = _models_safe(models)
    pairs = []
    for m in ms:
        if m.get("first"):
            pairs.append((m, _pair((snapshot or _default_snapshot)())))
        else:
            pairs.append((m, {k: str((m.get("pair") or {}).get(k) or "") for k in ("pos", "icp", "bc")}))
    if not any(p["pos"] for _m, p in pairs):
        return load()
    with _locked():
        s = load()
        cache: dict = {}
        for m, pair in pairs:
            if not pair["pos"]:
                continue   # a model with no frozen positioning has no wheel yet
            slot = s if m.get("first") else s.setdefault("models", {}).setdefault(m["id"], {})
            _sync_one(slot, pair, m, make_card or _default_card, card_status or _default_status, cache, dry)
        if not dry:
            _write(STORE, s)
        return s


def tick(item: str, who: str, model: str | None = None) -> dict:
    """An owner's to-do is done. All four done = the new version goes live. model: whose changeover (none = the first model)."""
    with _locked():
        s = load()
        slot = _slot_of(s, model)
        ch = slot.get("change")
        if not ch:
            raise ValueError("no changeover is open")
        row = next((r for r in ch["todo"] if r["item"] == item), None)
        if not row:
            raise ValueError(f"unknown to-do {item!r}; one of " + ", ".join(r["item"] for r in ch["todo"]))
        if not row.get("done_at"):
            row.update(done_by=str(who)[:40], done_at=_now())
        _maybe_live(slot)
        _write(STORE, s)
        return s


def _test_model(test: dict, model_of_test=None) -> str | None:
    test = test or {}
    if test.get("model_id"):
        return str(test["model_id"])
    tid = str(test.get("id") or test.get("test_id") or "")
    if not tid:
        return None
    try:
        return (model_of_test or _M().of_test)(tid)
    except Exception:  # noqa: BLE001
        return None


def may_start(test: dict, model_of_test=None) -> tuple[bool, str]:
    """May new work start for this Test? No only when it is stamped with a Position older than ITS model's live one
    (steer-models-1117: a second model's Test is never judged against the first model's positioning)."""
    try:
        s = load()
        mid = _test_model(test, model_of_test)
        if mid and mid != _first_id() and mid not in (s.get("models") or {}):
            return True, ""   # her wheel has no live positioning yet: nothing to be old against
        slot = _slot_of(s, mid)
        live = (slot.get("live") or {}).get("pos")
        mine = str(((test or {}).get("position") or {}).get("id") or "")
        if not live or not mine or mine == live:
            return True, ""
        return False, (f"this Test is on {mine}, but {live} is live since {(slot.get('live') or {}).get('live_at', '')[:10]}: "
                       f"no new work on the old positioning. Plan the next Test on {live}.")
    except Exception:  # noqa: BLE001 - never invent a block
        return True, ""


def version_on(day: str, model: str | None = None) -> dict:
    """The version that was live on this ICT day (YYYY-MM-DD) for this model (none = the first), for the daily log."""
    s = _slot_of(load(), model)
    cur = dict(s.get("live") or {})
    for h in reversed(s.get("history") or []):
        if str(h.get("live_at", ""))[:10] > day:
            cur = dict(h.get("prev_live") or h.get("from") or {})
        else:
            break
    out = {k: cur.get(k, "") for k in ("pos", "icp", "bc")}
    ch = s.get("change")
    if ch and str(ch.get("opened_at", ""))[:10] <= day and (cur.get("pos") == (s.get("live") or {}).get("pos")):
        out["changeover"] = True
    return out


SHARE_KEYS = ("reels_per_day", "reels_per_account_month", "spend_cap_month")
CAPPED = ("reels_per_day", "spend_cap_month")   # shares of these never add up past the business number


def _num(v):
    return int(v) if isinstance(v, float) and v.is_integer() else v


def _statuses(models=None) -> dict:
    try:
        return {m["id"]: m.get("status") for m in _models_safe(models)}
    except Exception:  # noqa: BLE001
        return {}


def _effective_shares(d: dict, models=None) -> dict:
    """[cap-1117] Every model other than the first: her set share, else the starter share once she is launching or live,
    else nothing (a draft is not posting)."""
    first, st, set_ = _first_id(), _statuses(models), d.get("shares") or {}
    out = {}
    for mid in set(st) | set(set_):
        if mid == first:
            continue
        if set_.get(mid):
            out[mid] = {**set_[mid], "_set": True}
        elif st.get(mid) in ("launching", "live"):
            out[mid] = {**STARTER_SHARE, "_starter": True}
        else:
            out[mid] = {"reels_per_day": 0, "spend_cap_month": 0, "_draft": True}
    return out


def throttle(model: str | None = None, models=None) -> dict:
    """No model: the business throttle (Vincent's numbers; no account cap since cap-1117). A model: her share of it.
    A launching / live model has the starter share until Vincent sets hers; a draft has nothing; the first model has the rest."""
    d = _read(THROTTLE, {})
    t = {**THROTTLE_DEFAULT, **{k: v for k, v in d.items() if k in THROTTLE_DEFAULT}, "limits": dict(LIMITS)}
    if not model:
        return t
    eff = _effective_shares(d, models)
    first = _first_id()
    if model != first:
        sh = eff.get(model) or {"reels_per_day": 0, "spend_cap_month": 0, "_draft": True}
        return {**t, "model": model, "reels_per_day": _num(sh.get("reels_per_day", 0)), "spend_cap_month": _num(sh.get("spend_cap_month", 0)),
                "reels_per_account_month": _num(sh.get("reels_per_account_month", t["reels_per_account_month"])),
                "share_set": bool(sh.get("_set")), "starter": bool(sh.get("_starter")), "draft": bool(sh.get("_draft"))}
    used = lambda k: sum(float((v or {}).get(k) or 0) for mid, v in eff.items() if mid != first)
    rpd = None if t["reels_per_day"] is None else _num(max(0.0, float(t["reels_per_day"]) - used("reels_per_day")))
    return {**t, "model": model, "reels_per_day": rpd, "spend_cap_month": _num(max(0.0, float(t["spend_cap_month"]) - used("spend_cap_month"))),
            "share_set": False, "starter": False, "draft": False}


def set_throttle(who: str, **fields) -> dict:
    if who != "Vincent":
        raise PermissionError("only Vincent sets the throttle (Dot only on his words in chat)")
    bad = set(fields) - set(THROTTLE_DEFAULT) - {"shares"}
    if bad:
        raise ValueError("unknown throttle fields: " + ", ".join(sorted(bad)))
    for k in SHARE_KEYS:
        if k == "reels_per_day" and k in fields and fields[k] is None:
            continue   # no business Reel cap
        if k in fields and (not isinstance(fields[k], (int, float)) or fields[k] < 0 or fields[k] > 10000):
            raise ValueError(f"{k} must be a number from 0 to 10000")
    if "mode" in fields and fields["mode"] not in MODES:
        raise ValueError("mode is one of " + ", ".join(MODES))
    new_shares = fields.pop("shares", None)
    with _locked():
        d = _read(THROTTLE, {})
        shares = dict(d.get("shares") or {})
        if new_shares is not None:   # [steer-models-1117] a model's share of the business throttle
            if not isinstance(new_shares, dict):
                raise ValueError("shares is {model id: {accounts_cap, reels_per_account_month, spend_cap_month}}")
            first = _first_id()
            for mid, sh in new_shares.items():
                if mid == first:
                    raise ValueError(f"{mid} is the first model: she has what the other shares leave")
                if not isinstance(sh, dict) or set(sh) - set(SHARE_KEYS):
                    raise ValueError("a share sets only " + ", ".join(SHARE_KEYS))
                for k, v in sh.items():
                    if not isinstance(v, (int, float)) or v < 0 or v > 10000:
                        raise ValueError(f"{mid} {k} must be a number from 0 to 10000")
                shares[str(mid)] = {**(shares.get(str(mid)) or {}), **sh}
        biz = {**THROTTLE_DEFAULT, **{k: v for k, v in d.items() if k in THROTTLE_DEFAULT}, **fields}
        eff = _effective_shares({**d, "shares": shares})
        for k in CAPPED:
            if biz.get(k) is None:
                continue
            total = sum(float((v or {}).get(k) or 0) for v in eff.values())
            if total > float(biz[k]):
                raise ValueError(f"the models' shares of {k} add up to {_num(total)}, above the business cap {biz[k]}")
        d.update(fields)
        if new_shares is not None:
            d["shares"] = shares
        d["log"] = (d.get("log") or [])[-99:] + [{"at": _now(), "by": who, "set": {**fields, **({"shares": new_shares} if new_shares else {})}}]
        _write(THROTTLE, d)
    return throttle()


def record_pv(account: str, day: str, visits: int, who: str) -> dict:
    """Elle types yesterday's profile visits per account until the Pixel is back."""
    if who not in PEOPLE:
        raise PermissionError("only Elle or Vincent record profile visits")
    datetime.strptime(day, "%Y-%m-%d")
    if not isinstance(visits, int) or visits < 0 or visits > 1_000_000:
        raise ValueError("visits must be a whole number")
    with _locked():
        d = _read(PV, {})
        d.setdefault(day, {})[str(account)] = visits
        d.setdefault("_log", []).append({"at": _now(), "by": who, "day": day, "account": account, "visits": visits})
        d["_log"] = d["_log"][-500:]
        _write(PV, d)
    return d[day]


def pv_on(day: str) -> dict:
    return dict(_read(PV, {}).get(day) or {})


AFFECTS = {  # what a changeover touches, shown on the cockpit before and during a turn
    "ref_pic": "Reels: her reference picture is checked or swapped",
    "profile": "Profile: bio, pins, highlights and Story themes rewritten on every account",
    "clusters": "Content: clusters that no longer fit are dropped, next Tests planned from ones that do",
    "brief": "Bots: every bot gets one brief and acknowledges it",
}
GATE_LINE = "After go-live, new work on a Test made for the old positioning is refused. Reels already being made still post."


def _cards() -> dict:
    try:
        sys.path.insert(0, str(ROOT / "core"))
        import parent_cards as PC
        return (PC._load().get("cards") or {})
    except Exception:  # noqa: BLE001
        return {}


def _name(cards: dict, cid: str) -> str:
    c = cards.get(cid) or {}
    return str(c.get("name") or "")


def _accounts() -> list[dict]:
    try:
        a = json.loads((ROOT / "state" / "accounts.json").read_text(encoding="utf-8")).get("profiles") or []
    except (OSError, ValueError):
        return []
    a = a if isinstance(a, list) else list(a.values())
    out = []
    for p in a:
        if isinstance(p, dict) and p.get("platform") == "instagram" and not p.get("archived"):
            lab = str(p.get("label") or p.get("id"))
            out.append({"id": p["id"], "label": lab.split("—")[-1].strip() or lab})
    return out


def _gauge(days: int = 7, today: str | None = None) -> list[dict]:
    """Last N daily-log days: posts, views, typed profile visits, version."""
    base = datetime.strptime(today, "%Y-%m-%d") if today else datetime.now(ICT).replace(tzinfo=None)
    out = []
    for i in range(days, 0, -1):
        d = (base - timedelta(days=i)).strftime("%Y-%m-%d")
        posts = views = 0
        pv, ver = None, None
        try:
            for line in (ROOT / "state" / "daily_log" / f"{d}.jsonl").read_text(encoding="utf-8").splitlines():
                r = json.loads(line)
                if r.get("account"):
                    posts += r.get("posts") or 0
                    views += r.get("views_48h") or 0
                    if r.get("profile_visits") is not None:
                        pv = (pv or 0) + r["profile_visits"]
                    ver = ver or (r.get("version") or {}).get("pos")
        except (OSError, ValueError):
            pass
        typed = pv_on(d)
        if typed and pv is None:
            pv = sum(typed.values())
        out.append({"day": d, "posts": posts, "views": views, "profile_visits": pv, "version": ver or version_on(d).get("pos")})
    return out


LAMPS = (("labels_health", "Gemini"), ("provider_blocks", "Generators"), ("pixel_reads", "Pixel"), ("views", "Views"))


def _tracker() -> dict:
    return _read(ROOT / "state" / "system_tracker.json", {})


def lamps(tr: dict | None = None) -> list[dict]:
    """Warning lamps from the System Tracker's own checks (no new check, no new source)."""
    tr = tr if tr is not None else _tracker()
    boxes = tr.get("boxes") or {}
    out = []
    for key, name in LAMPS:
        b = boxes.get(key) or {}
        st = b.get("status") or "grey"
        out.append({"key": key, "name": name, "status": st, "face": str(b.get("face") or "")[:200],
                    "word": {"red": "Needs you", "yellow": "Watch", "green": "OK"}.get(st, "No read")})
    s = load()
    ok = bool(s.get("live"))
    out.append({"key": "steer", "name": "Steer sync", "status": "green" if ok else "grey", "face": "", "word": "OK" if ok else "Not run"})
    return out


def readings(tr: dict | None = None, gauge: list | None = None) -> dict:
    """Profile visits per view over days where someone typed visits, views per Reel (capacity check), the derived mode."""
    import re
    tr = tr if tr is not None else _tracker()
    g = gauge if gauge is not None else _gauge()
    typed = [d for d in g if d.get("profile_visits") is not None and d.get("views")]
    pv_rate = round(100 * sum(d["profile_visits"] for d in typed) / sum(d["views"] for d in typed), 2) if typed else None
    cc = _read(ROOT / "state" / "capacity_check.json", {})
    face = " ".join(str(b.get("face") or "") for b in (tr.get("boxes") or {}).values() if isinstance(b, dict))
    m = re.search(r"mode (Ramp-up|Steady|Scale)", face)
    return {"pv_rate": pv_rate, "pv_days": len(typed), "pv_target": 2.5, "vpr": cc.get("median_views_per_reel"),
            "mode": m.group(1) if m else None, "tracker_at": tr.get("generated_ict")}


_VAL = {"at": 0.0, "v": None}


def validation(md=None, ttl: float = 300, pc=None) -> dict:
    """Positioning validation progress from the rule owner (core/market_desire.py pos_rows + model_check; called, never edited).
    Steps for the live Position: clusters tested -> passed attention (Stage A) -> held in Production -> profile-visit read at
    3,000+ reach, and the verdict (2 clusters at 2.5%+ = validated, 2 under = failed). Cached 5 min (the evidence read ~2 s)."""
    import time
    if md is None and _VAL["v"] is not None and time.time() - _VAL["at"] < ttl:
        return _VAL["v"]
    try:
        if md is None:
            sys.path.insert(0, str(ROOT / "core"))
            import market_desire as md
        ev = md.cluster_evidence()
        rows = md.pos_rows(None, ev)
        mc = md.model_check()
        P, M = md.POS, md.MODEL
        try:   # steer-detail-1118: each cluster's Production hold (pos_confirm), so a Production fail never reads "waiting"
            if pc is None:
                sys.path.insert(0, str(ROOT / "core"))
                import pos_confirm as pc
            prod = pc.rows() or {}
        except Exception:  # noqa: BLE001
            prod = {}
    except Exception as exc:  # noqa: BLE001
        return {"error": f"validation not readable ({type(exc).__name__})"}
    out = {"rules": {"clusters": P["clusters"], "pvr": P["pvr"], "reach": P["reach"]}, "sets": {}}
    for pid, r in rows.items():
        tested = list(r.get("tested") or [])
        att = list(r.get("attention_pass") or [])
        held = [c["cluster"] for c in r.get("passing") or []]
        awaiting = list(r.get("awaiting_production_confirmation") or [])
        not_held = [c for c in awaiting if (prod.get(c) or {}).get("status") == "not_held"]

        def _num(v, nd=0):
            return None if v is None else (round(float(v), nd) if nd else int(round(float(v))))

        def _detail(c):
            e, p = ev.get(c) or {}, prod.get(c) or {}
            st = p.get("status") or ("pending" if e.get("passed_stage_a") else "not_started")
            return {"reach": _num(e.get("reach")), "attention_pass": bool(e.get("attention_pass")), "passed_stage_a": bool(e.get("passed_stage_a")),
                    "pvr": _num(e.get("pvr"), 2), "pvr_reach": _num(e.get("pvr_reach")), "test": e.get("pvr_test"),
                    "production": {"status": st, "reels": p.get("window_reels"), "median": p.get("window_median"), "baseline": p.get("baseline_views")}}
        out["sets"][pid] = {
            "status": r.get("status"), "plain": r.get("plain"),
            "tested": tested, "attention": att, "attention_failed": [c for c in tested if c not in att],
            "held": held, "awaiting": awaiting, "not_held": not_held, "pending": [c for c in awaiting if c not in not_held],
            "detail": {c: _detail(c) for c in tested},
            "high": list(r.get("pvr_high") or []), "low": list(r.get("pvr_low") or []),
            "need": P["clusters"]}
    conds = mc.get("conditions") or []
    out["model"] = {"suspected": bool(mc.get("suspected")), "met": sum(1 for c in conds if c.get("met")), "total": len(conds),
                    "conditions": [{"label": c.get("label"), "met": bool(c.get("met")), "detail": c.get("detail")} for c in conds]}
    if md is not None and not hasattr(md, "_is_stub"):
        _VAL.update(at=time.time(), v=out)
    return out


def supply(sr=None) -> dict:
    """Source supply for the cockpit: next Stage A clusters x/14 and Production clusters' fresh sources (core/supply_refill)."""
    try:
        if sr is None:
            try:
                import supply_refill as sr
            except ImportError:
                from core import supply_refill as sr
        v = sr.view()
        return {"next": [{k: s.get(k) for k in ("cluster", "have", "need", "name")} for s in v.get("next") or []],
                "production": v.get("production") or [], "feeders": len(v.get("feeders") or [])}
    except Exception as exc:  # noqa: BLE001
        return {"error": f"supply not readable ({type(exc).__name__})"}


def accounts_plan(models=None, pe=None, sr=None, model_of=None, goals=None, month: str | None = None, demand: bool = True) -> dict:
    """[cap-1117] Accounts each model needs, worked out (never capped): her clusters in work (Production clusters + running
    Stage A Tests + new clusters ready for Stage A) / 3 per account, rounded up, never fewer than the accounts already working.
    Ready clusters carry no model yet, so they count for the first model. Reads core/portfolio_engine + core/supply_refill."""
    import math
    try:
        if pe is None:
            try:
                import portfolio_engine as pe
            except ImportError:
                from core import portfolio_engine as pe
        accts = (pe.build() or {}).get("accounts") or []
    except Exception as exc:  # noqa: BLE001
        return {"error": f"accounts not readable ({type(exc).__name__})"}
    ready = 0
    try:
        nxt = ((sr.view() or {}).get("next") if sr is not None else supply().get("next")) or []
        ready = sum(1 for s in nxt or [] if (s.get("have") or 0) >= (s.get("need") or 14))
    except Exception:  # noqa: BLE001
        ready = 0
    mo = model_of or (lambda pid: _M().of_account(str(pid)))
    first = _first_id()
    per = LIMITS["clusters_per_account"]
    rows = {}
    for m in _models_safe(models):
        rows[m["id"]] = {"model": m["id"], "name": m.get("name") or m["id"], "production_clusters": 0, "stage_a": 0,
                         "ready_clusters": ready if m["id"] == first else 0, "accounts_in_work": 0, "accounts_waiting": 0}
    for a in accts:
        mid = mo(a.get("profile_id")) or first
        r = rows.get(mid)
        if r is None:
            continue
        pc, sa = int(a.get("production_clusters") or 0), 1 if a.get("stage_a_test") else 0
        r["production_clusters"] += pc
        r["stage_a"] += sa
        if pc or sa:
            r["accounts_in_work"] += 1
        elif a.get("qualified"):
            r["accounts_waiting"] += 1   # qualified, no cluster on it: a free slot
    gl = goals_by_model(goals, month)
    mp = None
    try:   # [model-plan-1117] several models carry the path, each on her own ramp after Production; testing = her kit
        try:
            import model_plan as _MP
        except ImportError:
            from core import model_plan as _MP
        mm = [{"id": m["id"], "name": m.get("name"), "status": m.get("status")} for m in _models_safe(models)]
        mp = _MP.plan(models=mm, goals=goals)
        if mp.get("error"):
            mp = None
    except Exception:  # noqa: BLE001 - the plain goal path below still answers
        mp = None
    if mp:
        mon = gl.get("_month") or datetime.now(ICT).strftime("%Y-%m")
        nxt_m = f"{int(mon[:4]) + (mon[5:7] == '12')}-{int(mon[5:7]) % 12 + 1:02d}"
        for mid, pm in mp["per_model"].items():
            gl[mid] = {"now": {"accounts": pm["accounts"].get(mon)}, "next": {"accounts": pm["accounts"].get(nxt_m)},
                       "stage": pm["stage"], "net_now": pm["net"].get(mon), "net_next": pm["net"].get(nxt_m)}
    for r in rows.values():
        clusters = r["production_clusters"] + r["stage_a"] + r["ready_clusters"]
        r["clusters_in_work"] = clusters
        g = gl.get(r["model"]) or {}
        r["goal"] = g   # {month: {accounts, reels_per_day, views, net}} for this month and next
        cur, nxt = g.get("now") or {}, g.get("next") or {}
        # [cap-1117b] Vincent 2026-11-17: "decide from our goals ... dont assume from our views". The target comes from her
        # goal path (accounts producing this month and next), never from today's thin stats; the clusters only tell the work.
        tgt = cur.get("accounts")
        tgt_next = nxt.get("accounts")
        r["accounts_target"] = tgt
        r["accounts_target_next"] = tgt_next
        r["accounts_needed"] = tgt if tgt is not None else max(r["accounts_in_work"], math.ceil(clusters / per)) if clusters else r["accounts_in_work"]
        # accounts1-1203 (Vincent Dec 3: "ok fix that"): ONE "how many accounts to make" number. new_accounts_* are core/account_demand's
        # make (set below), never a second count here; capacity_check republishes these rows. None = demand not read.
        r["new_accounts_needed"] = r["new_accounts_to_start"] = None
        r["clusters_needed"] = int(max(tgt or 0, tgt_next or 0) or r["accounts_needed"] or 0) * per
        r["clusters_short"] = max(0, r["clusters_needed"] - clusters)
        r["sources_needed"] = r["clusters_short"] * 14
        r["reels_per_day_target"] = cur.get("reels_per_day")
        r["prod_reels_per_day_max"] = r["accounts_in_work"] * LIMITS["prod_reels_per_account_day"]
        r["trial_reels_per_day_max"] = r["accounts_in_work"] * LIMITS["trial_reels_per_account_day"]
        r["stage"] = g.get("stage")
        r["net_now"], r["net_next"] = g.get("net_now"), g.get("net_next")
        r["no_goal"] = tgt is None and tgt_next is None
    if demand:   # [coo-1122] the same account demand as Elle's COO HUD card (core/account_demand.py); a failure never breaks this
        for r in rows.values():
            r["demand"] = None
        try:
            try:
                import account_demand as _AD
            except ImportError:
                from core import account_demand as _AD
            _dv = _AD.view(src=_AD.sources(accounts=accts, plan=list(rows.values()), model_of=mo))
            _by = {d["model"]: d for d in _dv.get("models") or []}
            for r in rows.values():
                r["demand"] = _by.get(r["model"])
                if r["demand"] is not None:
                    r["new_accounts_needed"] = r["new_accounts_to_start"] = int(r["demand"].get("make") or 0)
        except Exception:  # noqa: BLE001
            pass
    for r in rows.values():
        r["held_by"] = ("draft" if r["stage"] == "draft" else "goal" if r["no_goal"] else "accounts" if r["new_accounts_to_start"] else
                        "clusters" if r["clusters_short"] else "none")
    return {"limits": dict(LIMITS), "words": LIMITS_WORDS, "month": gl.get("_month"), "models": list(rows.values()),
            "path": ({k: mp.get(k) for k in ("months", "models_needed", "tests_needed", "tests_running", "start_now",
                                             "earliest_production_month", "plain", "settings", "labels", "rounds")} if mp else None)}


def goals_by_model(goals=None, month: str | None = None) -> dict:
    """[cap-1117b] The goal path per model for this month and next: accounts_producing, reels_per_day, views, net.
    A goal with no model field is the first model's (every goal today); goals_plan.json is the one home (COS plans, Vincent signs)."""
    if goals is None:
        try:
            goals = (json.loads((ROOT / "state" / "goals_plan.json").read_text(encoding="utf-8")) or {}).get("goals") or []
        except (OSError, ValueError):
            goals = []
    month = month or datetime.now(ICT).strftime("%Y-%m")
    y, m = int(month[:4]), int(month[5:7])
    nxt = f"{y + (m == 12)}-{(m % 12) + 1:02d}"
    first = _first_id()
    out: dict = {"_month": month}
    keys = {"accounts_producing": "accounts", "reels_per_day": "reels_per_day", "views": "views", "net": "net"}
    plan_id = lambda g: bool(re.match(r"^[a-z_]+-\d{4}-\d{2}$", str(g.get("id") or "")))   # the path's own goals win over OKR copies
    for g in sorted(goals, key=plan_id):
        per = g.get("period") or {}
        metric, gm = str(g.get("metric") or ""), str(per.get("month") or "")
        if per.get("kind") != "month" or metric not in keys or g.get("state") not in (None, "active"):
            continue
        acct = str(g.get("account") or "")
        if acct and not acct.startswith("model:"):
            continue   # an account goal is not a model's path
        which = "now" if gm == month else "next" if gm == nxt else None
        if not which:
            continue
        mid = g.get("model") or (acct[6:] if acct.startswith("model:") else first)
        try:
            out.setdefault(mid, {}).setdefault(which, {})[keys[metric]] = float(g.get("target"))
        except (TypeError, ValueError):
            continue
    for mid, v in out.items():
        if mid != "_month":
            for w in v.values():
                for k in list(w):
                    w[k] = _num(w[k])
    return out


def view(snapshot=None, model: str | None = None, models=None) -> dict:
    """Everything the War Room cockpit shows, read-only. model: whose wheel (none = the first model, as before)."""
    root = load()
    ms = _models_safe(models)
    first = next(m for m in ms if m.get("first"))
    mid = model if model and any(m["id"] == model for m in ms) else first["id"]
    is_first = mid == first["id"]
    s = root if is_first else ((root.get("models") or {}).get(mid) or {})
    cards = _cards()
    try:
        snap = (snapshot or _default_snapshot)() if is_first else {}
    except Exception:  # noqa: BLE001
        snap = {}
    drafts = [d for d in (snap.get("parent_drafts") or []) if d.get("status") == "draft"]
    live = dict(s.get("live") or {})
    for k in ("pos", "icp", "bc"):
        live[k + "_name"] = _name(cards, live.get(k, ""))
    ch = s.get("change")
    change = None
    if ch:
        rows = [{**r, "affects": AFFECTS.get(r["item"], "")} for r in ch["todo"]]
        change = {"id": ch["id"], "from": ch["from"], "to": {**ch["to"], "pos_name": _name(cards, ch["to"].get("pos", ""))},
                  "opened_at": ch["opened_at"], "todo": rows, "done": sum(1 for r in rows if r.get("done_at")), "total": len(rows)}
    draft = None
    if drafts:
        d = drafts[0]
        draft = {"id": d["id"], "kind": d.get("kind"), "to": d.get("to"), "reason": d.get("reason"), "started_at": d.get("started_at"),
                 "pos_name": _name(cards, (d.get("to") or {}).get("position", ""))}
    tr, gauge = _tracker(), _gauge()
    roster = []
    for m in ms:   # [steer-models-1117] the switch: every model, her live positioning and whether she is mid-turn
        sl = root if m.get("first") else ((root.get("models") or {}).get(m["id"]) or {})
        roster.append({"id": m["id"], "name": m.get("name") or m["id"], "first": bool(m.get("first")), "status": m.get("status"),
                       "pos": (sl.get("live") or {}).get("pos") or "", "changing": bool(sl.get("change")),
                       "share": throttle(model=m["id"])})
    val = validation() if is_first else {"note": f"{first.get('name') or 'The first model'}'s positioning rules read her own Tests; "
                                                  "this model has no scored Tests yet, so there is nothing to validate."}
    return {"model": mid, "model_name": next((m.get("name") for m in ms if m["id"] == mid), mid), "models": roster,
            "live": live, "draft": draft, "change": change, "affects": AFFECTS, "gate": GATE_LINE, "throttle": throttle(),
            "share": throttle(model=mid), "plan": accounts_plan(models), "accounts": _accounts(), "gauge": gauge, "lamps": lamps(tr), "readings": readings(tr, gauge),
            "validation": val, "supply": supply(),
            "set_on": "cockpit" if is_first else "Models page (her offer: position, ICP, Brand Core)",
            "history": [{"to": h.get("to"), "live_at": h.get("live_at")} for h in (s.get("history") or [])][-5:]}


def act(person: str, body: dict, bs=None, snapshot=None, make_card=None, card_status=None) -> dict:
    """Cockpit writes, as the signed-in person. start / freeze / cancel / throttle: Vincent only. pv: Elle or Vincent."""
    a = str((body or {}).get("action") or "")
    if a in ("start", "freeze", "cancel", "throttle") and person != "Vincent":
        raise PermissionError("only Vincent turns the wheel or sets the throttle")
    if a == "pv":
        try:
            n = int(body.get("visits"))
        except (TypeError, ValueError):
            raise ValueError("visits must be a whole number")
        return {"pv": record_pv(str(body.get("account") or ""), str(body.get("day") or ""), n, person)}
    if a in ("start", "freeze", "cancel") and body.get("model") and str(body.get("model")) != _first_id():
        raise ValueError("this model's positioning is set on the Models page (her offer); her wheel follows it within 10 min")
    if a == "throttle":
        f = {k: body[k] for k in THROTTLE_DEFAULT if k in body}
        if isinstance(body.get("shares"), dict):   # [steer-models-1117] {model id: {share fields}}
            sh = {}
            for mid, v in body["shares"].items():
                try:
                    sh[str(mid)] = {k: int(v[k]) for k in SHARE_KEYS if k in (v or {})}
                except (TypeError, ValueError):
                    raise ValueError("share fields must be whole numbers")
            f["shares"] = sh
        if "reels_per_day" in f and f["reels_per_day"] in (None, ""):
            f["reels_per_day"] = None   # [cap-1117] blank = no business Reel cap
        for k in ("reels_per_day", "reels_per_account_month", "spend_cap_month"):
            if k in f and f[k] is not None:
                try:
                    f[k] = int(f[k])
                except (TypeError, ValueError):
                    raise ValueError(f"{k} must be a whole number")
        return {"throttle": set_throttle(person, **f)}
    if bs is None:
        sys.path.insert(0, str(ROOT / "core"))
        import business_state as bs
    if a == "start":
        return {"draft": bs.start_parent_version(str(body.get("kind") or "POS"), str(body.get("reason") or ""))}
    if a == "freeze":
        if load().get("change"):
            raise ValueError("a changeover is still running: finish it before freezing another version")
        bs.freeze_parent_version(str(body.get("id") or ""))
        s = sync(snapshot=snapshot, make_card=make_card, card_status=card_status)   # the 4 cards open now, not in 10 min
        return {"ok": True, "change": s.get("change")}
    if a == "cancel":
        bs.cancel_parent_version(str(body.get("id") or ""))
        return {"ok": True}
    raise ValueError("action is start, freeze, cancel, throttle or pv")


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--sync", action="store_true")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)
    if a.sync:
        s = sync(dry=a.dry)
        print(json.dumps({"live": s.get("live"), "change": s.get("change")}, indent=1, ensure_ascii=False))
    else:
        print(json.dumps({"live": load().get("live"), "change": load().get("change"), "throttle": throttle()}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
