"""postswitch-1123: the one posting switch (Vincent Nov 23: "for each account there a button to pause posting, then one universal
stop all and resume all"). Owns state/post_switch.json; every poster asks allowed(account) right before it calls a provider.

- Pause / Resume one account: Elle or Vincent. A paused account posts nothing; the rest keep posting.
- Stop all: Elle or Vincent, one press, no confirm (the andon cord). Also pressed by the server itself (the trip, below).
- Resume all: Elle or Vincent, with a one-line reason. It only clears the stop, so every account comes back exactly as it was
  before the stop: one paused before stays paused, an AdsPower account never switched on stays off.
- Trip: a login / 2FA / checkpoint screen on 2 different accounts within TRIP_MIN minutes -> the server presses Stop all.
  The server only ever stops, never starts.
- First AdsPower switch-on (state/adspower_poster.json "live"): Vincent only, and only after that account's dry run passed.
- Account status guard (ap1129 D4, status_sweep below, run by autopost every 15 min): an account whose latest Account Status
  read says Instagram can't recommend it to non-followers is paused by the server (one card per account), and released by the
  server when a later read says it can again. Nothing else on that screen, and no old read, stops posting.
A held post stays queued: never failed, never sent. Posts Zernio already accepted with a future time are Zernio's and still go out."""
from __future__ import annotations

import fcntl
import json
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "state" / "post_switch.json"
LOCKF = ROOT / "state" / ".post_switch.lock"
ADS_CFG = ROOT / "state" / "adspower_poster.json"
PHONE_WATCH = ROOT / "state" / "phone_watch.json"
PEOPLE = ("Elle", "Vincent")
OWNER = "Vincent"
TRIP_MIN = 60          # TARGET: Vincent Nov 23 ("2 checkpoint screens in an hour")
TRIP_ACCOUNTS = 2      # TARGET
LOG_KEEP = 200


def _iso(t: datetime | None = None) -> str:
    return (t or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _ts(s) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


# ap1129 FX2 (simulator I10): a half-written switch file used to read as "allowed" (a Stop all was lost) and the next pause /
# resume wrote an empty state over it (the stop was wiped). Now: a MISSING file = nobody pressed anything (allowed, as before);
# an UNREADABLE or half-written file = nothing posts (fails closed) and one card tells Vincent once per broken file; the next edit
# sets the broken file aside (never overwrites it), starts from the last good copy and keeps posting stopped until a person
# presses Resume all. Every write is temp file + fsync + rename, and refreshes the last good copy.
def _good_file() -> Path:
    return FILE.with_name(FILE.stem + ".last-good.json")


def _note_file() -> Path:
    return FILE.with_name("." + FILE.stem + ".broken-told.json")


def _raw(path: Path | None = None) -> tuple:
    """(data, problem). Missing = ({}, ""). Unreadable, half-written or not a JSON object = (None, plain problem)."""
    p = path or FILE
    try:
        txt = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}, ""
    except OSError as exc:
        return None, f"cannot be read ({type(exc).__name__})"
    try:
        d = json.loads(txt)
    except ValueError:
        return None, "is half-written (not valid JSON)"
    if not isinstance(d, dict):
        return None, "has the wrong shape (not a JSON object)"
    return d, ""


def _shape(d: dict) -> dict:
    return {"stopped": d.get("stopped"), "paused": d.get("paused") or {}, "checkpoints": d.get("checkpoints") or [],
            "log": d.get("log") or [], "phone_skips": d.get("phone_skips") or {},
            "status_guard": d.get("status_guard") or {},   # ap1129 D4: the account status guard's episodes (status_sweep)
            "zernio_hold": d.get("zernio_hold") or {}, "zernio_pulled": d.get("zernio_pulled") or {}}   # launch1202 ZH


def _last_good() -> dict:
    g, prob = _raw(_good_file())
    return g if isinstance(g, dict) and not prob else {}


def load() -> dict:
    """The switch state. A broken file reads as its last good copy plus "broken" (allowed() then refuses every post)."""
    d, prob = _raw()
    if d is None:
        return {**_shape(_last_good()), "broken": prob}
    return _shape(d)


def broken_reason(prob: str) -> str:
    return (f"the posting switch file (state/{FILE.name}) {prob}: nothing posts until a person checks it and presses Resume all"
            " (fails closed; the broken file and the last good copy are kept)")


def _atomic_write(path: Path, data: dict) -> None:
    import os
    import tempfile
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix="." + path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=1, ensure_ascii=False)
            fh.flush()
            os.fsync(fh.fileno())
        try:
            os.chmod(tmp, path.stat().st_mode & 0o777 if path.exists() else 0o644)
        except OSError:
            pass
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _tell_once(prob: str) -> None:
    """One card for Vincent per broken file (keyed by the broken bytes). Never raises; a read path must not fail on it."""
    try:
        import hashlib
        try:
            sig = hashlib.sha256(FILE.read_bytes()).hexdigest()[:12]
        except OSError:
            sig = "unreadable"
        note, _p = _raw(_note_file())
        if (note or {}).get("sig") == sig:
            return
        try:
            _atomic_write(_note_file(), {"sig": sig, "at": _iso(), "problem": prob})
        except OSError:
            pass
        try:
            import problems as PB
        except ImportError:
            from core import problems as PB
        PB.log(title="Posting is stopped: the posting switch file is broken", owner="ceo", kind="blocker", severity="high",
               raised_by="Posting switch (core/post_switch)", actor="core/post_switch fail-closed",
               details=broken_reason(prob) + ". Look at the file, then press Resume all on the Publishing card when it is safe.",
               key=f"postswitch-broken-{sig}")
    except Exception:  # noqa: BLE001
        pass


@contextmanager
def _edit():
    LOCKF.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCKF, "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        raw, prob = _raw()
        if raw is None:   # never write an empty state over a broken file: set it aside, start from the last good copy, stay stopped
            aside = FILE.with_name(f"{FILE.stem}.broken-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json")
            try:
                FILE.replace(aside)
            except OSError:
                raise RuntimeError(broken_reason(prob) + "; it could not be set aside, so nothing was changed") from None
            d = _shape(_last_good())
            if not d["stopped"]:
                why = f"the posting switch file {prob}; set aside as {aside.name}"
                d["stopped"] = {"by": "server", "at": _iso(), "why": why[:200], "auto": True}
                _log(d, "stop_all", "server", why)
            _atomic_write(FILE, d)   # written at once: an error in the change below must not leave no file (= allowed)
            d = _shape(dict(d))
        else:
            d = _shape(raw)
        yield d
        d["log"] = d["log"][-LOG_KEEP:]
        _atomic_write(FILE, d)
        try:
            _atomic_write(_good_file(), d)
        except OSError:
            pass


def _who(by: str) -> str:
    if by not in PEOPLE:
        raise PermissionError("Only Elle or Vincent can change posting.")
    return by


def _log(d: dict, act: str, by: str, why: str = "", account: str | None = None, now: datetime | None = None) -> None:
    d["log"].append({"at": _iso(now), "act": act, "by": by, "why": str(why or "")[:200], **({"account": account} if account else {})})


def _pixel_offline() -> tuple[bool, str]:
    """Vincent Dec 4: if the Pixel phone is offline (cannot check Account Status), pause posting and prioritize reconnecting Pixel."""
    try:
        pw = json.loads(PHONE_WATCH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False, ""
    if isinstance(pw, dict) and pw.get("offline") is True:
        away = pw.get("away_min")
        hrs = f" ({round(float(away) / 60, 1)}h)" if away is not None else ""
        return True, f"Pixel phone offline{hrs} — cannot verify Account Status; reconnect Pixel first"
    return False, ""


def allowed(account: str | None, *, check_pixel: bool = True) -> tuple[bool, str]:
    """(True, "") when this account may post right now; else (False, the reason shown on the held record)."""
    d = load()
    if d.get("broken"):   # ap1129 FX2: unreadable = not allowed (fails closed), one person told
        _tell_once(d["broken"])
        return False, broken_reason(d["broken"])
    st = d["stopped"]
    if st:
        return False, f"all posting stopped by {st.get('by')} at {st.get('at')}" + (f": {st['why']}" if st.get("why") else "")
    p = d["paused"].get(str(account or ""))
    if p:
        return False, f"posting paused for this account by {p.get('by')} at {p.get('at')}" + (f": {p['why']}" if p.get("why") else "")
    if check_pixel:
        off, why = _pixel_offline()
        if off:
            return False, why
    return True, ""


def held(rec: dict, account: str | None) -> dict | None:
    """For a poster: None when it may post; else the record unchanged (still queued) plus why it is held."""
    ok, why = allowed(account)
    return None if ok else {**rec, "held": why, "replayed": False}


def gate_rows(rows: list) -> list:
    """Phone plan rows: a stopped/paused account, or a slot cancelled on the Content calendar, gets a blocker and no file, so the
    phone posts nothing for it."""
    skips = load().get("phone_skips") or {}
    out = []
    for r in rows:
        ok, why = allowed(r.get("account"))
        if ok and r.get("key") in skips:
            sk = skips[r["key"]]
            ok, why = False, f"cancelled on the Content calendar by {sk.get('by')}" + (f": {sk['why']}" if sk.get("why") else "")
        out.append(r if ok else {**r, "blocker": why, "file": None})
    return out


def skip_phone(key: str, by: str, why: str = "") -> dict:
    """content-1123: cancel one phone Story slot (account|day|slot) from the Content calendar."""
    _who(by)
    with _edit() as d:
        d.setdefault("phone_skips", {})[key] = {"by": by, "at": _iso(), "why": str(why or "")[:200]}
        _log(d, "phone_skip", by, why, key)
    return load()


def pause(account: str, by: str, why: str = "") -> dict:
    _who(by)
    with _edit() as d:
        d["paused"][account] = {"by": by, "at": _iso(), "why": str(why or "")[:200]}
        _log(d, "pause", by, why, account)
    return load()


def resume(account: str, by: str) -> dict:
    _who(by)
    with _edit() as d:
        d["paused"].pop(account, None)
        _log(d, "resume", by, "", account)
    return load()


def stop_all(by: str, why: str = "", auto: bool = False, now: datetime | None = None) -> dict:
    if not auto:
        _who(by)
    with _edit() as d:
        if not d["stopped"]:
            d["stopped"] = {"by": by, "at": _iso(now), "why": str(why or "")[:200], "auto": bool(auto)}
            _log(d, "stop_all", by, why, now=now)
    return load()


def resume_all(by: str, why: str) -> dict:
    _who(by)
    if not str(why or "").strip():
        raise ValueError("Say in one line why it is safe to post again.")
    with _edit() as d:
        d["stopped"] = None
        d["checkpoints"] = []
        _log(d, "resume_all", by, why)
    return load()


def _model_accounts() -> tuple[dict[str, str], dict[str, list[str]], int]:
    """Return (account->model, model->[accounts], live_model_count). Safe fallback = ({}, {}, 1)."""
    a2m, m2a = {}, {}
    try:
        ac = json.loads((ROOT / "state" / "accounts.json").read_text(encoding="utf-8"))
        alist = ac.get("accounts", ac.get("profiles", ac)) if isinstance(ac, dict) else ac
        for a in (alist.values() if isinstance(alist, dict) else alist):
            if isinstance(a, dict) and a.get("id"):
                m = str(a.get("model") or a.get("model_id") or "M1")
                a2m[a["id"]] = m
                m2a.setdefault(m, []).append(a["id"])
    except Exception:
        pass
    live_n = 1
    try:
        md = json.loads((ROOT / "state" / "models.json").read_text(encoding="utf-8"))
        mlist = md.get("models", md) if isinstance(md, dict) else md
        live_n = sum(1 for m in (mlist.values() if isinstance(mlist, dict) else mlist)
                     if isinstance(m, dict) and m.get("status") == "live") or 1
    except Exception:
        pass
    return a2m, m2a, live_n


def note_checkpoint(account: str, source: str, now: datetime | None = None, *, model_map: tuple | None = None) -> bool:
    """A poster hit a login / 2FA / checkpoint screen. True when this press tripped Stop all (or isolated a model).
    Single-model fleet: 2 accounts in TRIP_MIN -> Stop all (unchanged V1 behavior).
    Multi-model fleet (>1 live model): 2 accounts in the same model -> pause only that model's accounts;
    global Stop all fires only when >=2 different models hit checkpoints within TRIP_MIN."""
    now = now or datetime.now(timezone.utc)
    a2m, m2a, live_n = model_map if model_map is not None else _model_accounts()
    with _edit() as d:
        d["checkpoints"] = [c for c in d["checkpoints"] if (_ts(c.get("at")) or now) > now - timedelta(minutes=TRIP_MIN)]
        entry = {"account": account, "source": source, "at": _iso(now)}
        if entry not in d["checkpoints"]:   # launch1202 TRIP: the same read (account, source, time) is counted once
            d["checkpoints"].append(entry)
        accts = {c["account"] for c in d["checkpoints"]}
        if live_n <= 1:
            trip = len(accts) >= TRIP_ACCOUNTS and not d["stopped"]
            if trip:
                why = f"login/checkpoint screens on {len(accts)} accounts within {TRIP_MIN} min ({', '.join(sorted(accts))})"
                d["stopped"] = {"by": "server", "at": _iso(now), "why": why, "auto": True}
                _log(d, "stop_all", "server", why, now=now)
            return trip
        by_model = {}
        for a in accts:
            by_model.setdefault(a2m.get(a, "M1"), set()).add(a)
        if len(by_model) >= TRIP_ACCOUNTS and not d["stopped"]:
            why = f"login/checkpoint screens across {len(by_model)} models within {TRIP_MIN} min ({', '.join(sorted(accts))})"
            d["stopped"] = {"by": "server", "at": _iso(now), "why": why, "auto": True}
            _log(d, "stop_all", "server", why, now=now)
            return True
        tripped_model = False
        for m, maccts in by_model.items():
            if len(maccts) >= TRIP_ACCOUNTS:
                why = f"model {m} isolated: checkpoint screens on {len(maccts)} accounts within {TRIP_MIN} min ({', '.join(sorted(maccts))})"
                for pid in (m2a.get(m) or list(maccts)):
                    if pid not in d["paused"]:
                        d["paused"][pid] = {"by": "server", "at": _iso(now), "why": why, "auto": True, "model": m}
                        _log(d, "pause", "server", why, pid, now=now)
                        tripped_model = True
        return tripped_model


# ------------------------------------------------------------------------------ AdsPower first switch-on (Vincent only)
def _ads() -> dict:
    try:
        return json.loads(ADS_CFG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def ads_state(account: str, cfg: dict | None = None) -> str:
    c = cfg if cfg is not None else _ads()
    if (c.get("live") or {}).get(account):
        return "live"
    if any(k.split(":")[0] == account and (v or {}).get("status") == "dry_run_ok" for k, v in (c.get("trials") or {}).items()):
        return "dry run passed"
    return "not tested"


def switch_on(account: str, by: str) -> dict:
    if by != OWNER:
        raise PermissionError("Only Vincent switches an account on for the first time.")
    with _edit() as d:
        c, prob = _raw(ADS_CFG)   # ap1129 FX2: a broken AdsPower file is never overwritten (it would wipe the other accounts)
        if c is None:
            raise ValueError(f"state/{ADS_CFG.name} {prob}: nothing was switched on; a person checks the file first.")
        if ads_state(account, c) == "not tested":
            raise ValueError("This account has no passed dry run yet.")
        c.setdefault("live", {})[account] = {"on": True, "by": by, "at": _iso()}
        _atomic_write(ADS_CFG, c)
        _log(d, "switch_on", by, "AdsPower first switch-on", account)
    return load()


# ------------------------------------------------------------------------------ ap1129 D4: account status guard (owner decision)
# Vincent Nov 29 (D4 item 4, in substance): "if an account has a status problem, posting to it stops until it is fixed". The one
# status that counts: Instagram's Account Status says the account can't be recommended to non-followers. Nothing else stops
# posting here: not the age of the last read, not other notices (removed content, monetization, a link flag ...).
#  S1 the latest status read on record (profile.account_status, written by core/tracking_check.record_account_status) carrying
#     STATUS_FIELD = False pauses THAT account through the per-account pause above (by "server", auto "account_status"), with the
#     reason in plain words; every poster already asks allowed() (Reels, carousels, Stories, phone rows).
#  S2 one card to Vincent per account and episode (key = account + the read that started it), never one per run.
#  S3 a LATER read that says STATUS_FIELD = True releases the server's pause by itself. A read without the field, a "not read"
#     attempt or an old read never stops and never releases (unknown = no stop; the status line says the read is old).
#  S4 a person's pause is never overwritten or released by the guard; a person who resumes a guarded account wins for that
#     episode (no re-pause until a clean read ends it, then a new bad read starts a new episode).
#  S5 Stop all / Resume all are unchanged: Resume all clears only the stop, a guarded account stays paused.
STATUS_FIELD = "recommended_to_non_followers"   # bool on account_status; False = Instagram can't recommend it to non-followers
# launch1202 FB (C-PO06; FB1 was read "restricted" Nov 8 and nothing paused it): a read whose value is a restriction (same list as
# core/tracking_check.RESTRICTED) is a status problem too: that account is paused like S1, one card per episode, and a LATER read
# with value "ok" releases it (S3 for this cause). A not-recommended pause is still released only by STATUS_FIELD = True.
RESTRICTED_VALUES = ("restricted", "action_blocked", "shadowbanned", "disabled", "suspended", "checkpoint")
STATUS_AUTO = "account_status"
# preflight1203 C-PO11: no status read writes STATUS_FIELD (45 stored reads, 0 carry it). The phone reader writes Instagram's
# "can't be recommended" / recommendation warning as the flag NOT_REC_FLAG, and the connector stores the flags list as read. So a
# read without the field: NOT_REC_FLAG in its flags = can't be recommended (S1); a flags list without it and value "ok" = can be
# recommended (S3); no flags list = the read does not say (unknown, no stop). The field, when a read carries it, still decides.
NOT_REC_FLAG = "not_recommendable"
BAD_STATUS_FLAGS = ("not_recommendable", "unrecommended", "ai_label", "ai_generated", "ai_info")
STATUS_OLD_H = 26                               # TARGET: same as tracking_check.DAILY_DUE_HOURS (a daily read is due)
STATUS_WORDS = "Vincent 2026-11-29 (D4): an account with a status problem stops posting until it is fixed"


def _read_time(at) -> datetime | None:
    """account_status 'at' is server-local time without a zone (tracking_check); a zone-less time is read as local, like there."""
    t = _ts(at)
    if t is None:
        return None
    return t.astimezone() if t.tzinfo is None else t


def status_of(profile: dict, now: datetime | None = None) -> dict:
    """Pure. {bad, clean, unknown, at, age_h, old, line} for one account's latest status read on record."""
    now = now or datetime.now(timezone.utc)
    st = profile.get("account_status") if isinstance(profile, dict) else None
    st = st if isinstance(st, dict) else {}
    at = st.get("at")
    t = _read_time(at)
    age = round((now - t).total_seconds() / 3600, 1) if t else None
    old = age is None or age > STATUS_OLD_H
    v = st.get(STATUS_FIELD)
    val = str(st.get("value") or "").strip().lower()
    restricted = val in RESTRICTED_VALUES   # launch1202 FB
    fl = st.get("flags")
    flags = {str(f).strip().lower() for f in fl} if isinstance(fl, list) else None   # preflight1203 C-PO11
    if v is None and flags is not None:
        v = False if any(bf in flags for bf in BAD_STATUS_FLAGS) else (True if val == "ok" else None)
    bad, clean = v is False or restricted, v is True and not restricted
    when = (t.astimezone(timezone.utc).strftime("%b %d %H:%M UTC") if t else "never")
    age_txt = "" if age is None else (f", {age / 24:.0f} days old" if age >= 48 else f", {age:.0f} h old")
    if not st:
        line = "no Account Status read on record: no stop"
    elif restricted:
        line = f"Account Status read {when}{age_txt}: {val.replace('_', ' ')}: posting stopped"
    elif bad:
        line = f"Account Status read {when}{age_txt}: Instagram can't recommend this account to non-followers: posting stopped"
    elif clean:
        line = f"Account Status read {when}{age_txt}: can be recommended to non-followers"
    else:
        line = f"Account Status read {when}{age_txt}: the read does not say whether non-followers can be shown it (unknown): no stop"
    if st and old and not bad:
        line += " (the read is old: an old read never stops posting)"
    return {"bad": bad, "clean": clean, "unknown": not (bad or clean), "at": at, "age_h": age, "old": old, "line": line,
            "restricted": restricted, "ok_value": val == "ok" and v is not False, "value": val}


def _status_card(account: str, label: str, at, by_person: dict | None, what: str = "") -> None:
    """S2: one card per account and episode. Never raises (the sweep must not stop on a card)."""
    try:
        try:
            import problems as PB
        except ImportError:
            from core import problems as PB
        extra = (f" It was already paused by {by_person.get('by')}, so that pause stays as it is." if by_person else
                 " The server paused posting to it (Reels, carousels and Stories); every other account keeps posting.")
        PB.log(title=f"Posting stopped on {label}: " + (what or "Instagram can't recommend it to non-followers"),
               owner="ceo", kind="blocker", severity="high", raised_by="Posting switch (core/post_switch account status guard)",
               actor="core/post_switch status_sweep",
               details=(f"The Account Status read of {label} ({at}) says " + (what or "the account can't be recommended to non-followers")
                        + "." + extra + " Posting comes back by itself when a later Account Status read says "
                        + ("ok" if what else "it can be recommended again") + ";"
                        " Resume on the Publishing card overrides it now. " + STATUS_WORDS + "."),
               key=f"acct-status-norec-{account}-{str(at or '')[:19]}", links={"profile_id": account}, merge="exact")
    except Exception:  # noqa: BLE001
        pass


def _profiles() -> list:
    try:
        import funnels as F   # call-only (pinned file): the account registry
    except ImportError:
        from core import funnels as F
    return F.profiles(include_archived=False, include_bonus=True)


def status_sweep(profiles: list | None = None, now: datetime | None = None, dry: bool = False) -> dict:
    """S1-S5 for every live account of every model alike. Writes only state/post_switch.json (under its lock) and cards.
    Returns {paused, released, kept, lines}. A broken switch file is left alone (posting is already stopped by it)."""
    now = now or datetime.now(timezone.utc)
    rows = [p for p in (profiles if profiles is not None else _profiles()) if isinstance(p, dict) and p.get("id")
            and not p.get("archived") and not p.get("discarded")]
    out = {"paused": [], "released": [], "kept": [], "lines": {}}
    if load().get("broken"):
        out["skipped"] = "the posting switch file is broken: nothing posts anyway; the guard waits until it is readable"
        return out
    seen = {str(p["id"]): (p, status_of(p, now)) for p in rows}
    out["lines"] = {a: s["line"] for a, (p, s) in seen.items()}
    todo = []
    snap = load()
    for a, (p, s) in seen.items():
        g = (snap.get("status_guard") or {}).get(a)
        cur = (snap.get("paused") or {}).get(a)
        if s["bad"] or g or (cur and cur.get("auto") == STATUS_AUTO):
            todo.append(a)
    if not todo or dry:
        out["dry"] = dry
        out["would"] = todo
        return out
    cards = []
    with _edit() as d:
        guard = d.setdefault("status_guard", {})
        for a in todo:
            p, s = seen[a]
            g = guard.get(a)
            cur = d["paused"].get(a)
            server_pause = bool(cur and cur.get("auto") == STATUS_AUTO)
            label = str(p.get("label") or p.get("ig_handle") or p.get("handle") or a)
            if s["bad"]:
                if g is None:   # a new episode
                    if cur and not server_pause:   # S4: a person's pause is kept as it is
                        guard[a] = {"read_at": s["at"], "state": "person_paused", "since": _iso(now)}
                        out["kept"].append(a)
                    else:
                        why = (f"Account Status read {s['at']} says {s['value'].replace('_', ' ')}" if s.get("restricted") else
                               f"Instagram can't recommend this account to non-followers (Account Status read {s['at']})")
                        d["paused"][a] = {"by": "server", "at": _iso(now), "why": why[:200], "auto": STATUS_AUTO, "read_at": s["at"]}
                        guard[a] = {"read_at": s["at"], "state": "paused", "since": _iso(now)}
                        _log(d, "pause", "server", why, a, now=now)
                        out["paused"].append(a)
                    guard[a]["cause"] = "restricted" if s.get("restricted") else "not_recommended"   # launch1202 FB
                    cards.append((a, label, s["at"], cur if cur and not server_pause else None,
                                  ("its Account Status read says " + s["value"].replace("_", " ")) if s.get("restricted") else ""))
                elif g.get("state") == "paused" and not cur:   # S4: a person pressed Resume: theirs for this episode
                    g.update(state="person_resumed", resumed_seen=_iso(now))
                    _log(d, "status_override", "server", "a person resumed an account the status guard paused; kept until a clean read", a, now=now)
                    out["kept"].append(a)
                else:
                    g["last_bad_read"] = s["at"]   # same episode: no new card, no new pause
                continue
            freed = s["clean"] or (s.get("ok_value") and (g or {}).get("cause") == "restricted")   # launch1202 FB: "ok" ends a restriction
            if freed and str(s["at"]) != str((g or {}).get("read_at")):   # S3: a later read says it is clean
                if server_pause:
                    d["paused"].pop(a, None)
                    _log(d, "resume", "server", f"Account Status read {s['at']} says it can be recommended to non-followers again", a, now=now)
                    out["released"].append(a)
                guard.pop(a, None)
    for c in cards:
        _status_card(*c)
    return out


# ------------------------------------------------------------------------------ launch1202 ZH (C-PO02): Stop all and Zernio
# Our server never leaves a post at Zernio with a future time (R-HOLD-TILL-TIME: sent with publishNow when due). A post scheduled
# straight in Zernio would still go out after Stop all, so while posting is stopped reel_post.stop_all_zernio_sweep pulls them
# (copy kept here, then deleted at Zernio). The server never re-creates them: after Resume all a person re-schedules from the copy.
def zernio_hold_note(pulled: list, checked_at: str, skipped: str = "", kept: list | None = None) -> dict:
    with _edit() as d:
        d["zernio_hold"] = {"checked_at": checked_at, "skipped": skipped[:200], "kept": (kept or [])[:20], "pulled_n": len(pulled)}
        store = d.setdefault("zernio_pulled", {})
        for p in pulled:
            store[str(p.get("zernio_post_id"))] = p
            _log(d, "zernio_pull", "server", f"Stop all: pulled the post Zernio held for {p.get('scheduled_for')}",
                 ",".join(p.get("accounts") or []))
    if pulled:
        try:
            try:
                import problems as PB
            except ImportError:
                from core import problems as PB
            PB.log(title=f"Stop all: {len(pulled)} post(s) Zernio held for later were pulled", owner="ceo", kind="blocker",
                   severity="high", raised_by="Posting switch (core/post_switch, launch1202 ZH)", actor="core/reel_post stop_all_zernio_sweep",
                   details=("Posting is stopped, so posts scheduled straight in Zernio were deleted there before their time: "
                            + "; ".join(f"{', '.join(p.get('accounts') or [])} at {p.get('scheduled_for')}" for p in pulled[:10])
                            + ". A copy of each (text, media links, time) is kept in state/post_switch.json zernio_pulled;"
                            " after Resume all, schedule again only what should still go out."),
                   key=f"zernio-pulled-{checked_at[:16]}", merge="exact")
        except Exception:  # noqa: BLE001  a card never stops the stop
            pass
    return load()


def status_view(profiles: list | None = None, now: datetime | None = None) -> dict:
    """Read only: one status line per live account (and whether the guard holds it)."""
    now = now or datetime.now(timezone.utc)
    d = load()
    rows = [p for p in (profiles if profiles is not None else _profiles()) if isinstance(p, dict) and p.get("id") and not p.get("archived")]
    return {str(p["id"]): {**status_of(p, now), "guard": (d.get("status_guard") or {}).get(str(p["id"])),
                           "paused": (d.get("paused") or {}).get(str(p["id"]))} for p in rows}


if __name__ == "__main__":
    import sys as _sys
    if "--status" in _sys.argv:
        print(json.dumps(status_view(), indent=1, default=str))
    elif "--sweep" in _sys.argv:
        print(json.dumps(status_sweep(dry="--dry" in _sys.argv), indent=1, default=str))
    else:
        print(json.dumps(load(), indent=1, default=str))
