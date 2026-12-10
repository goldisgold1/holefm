"""Self (Transcendence OS) link for hole.fm (PC Claude 2026-11-07). Vincent: "umm the war map suppose to sync with self os task DB ?
cant we reuse that wtf?" and "and the prioties list as well i want u to merge these togethe". One store: Self's own database.

READ  straight from the person's Self workspace SQLite (read-only, WAL): what Self saves is visible here at once. stamp() changes on
      every Self write (the db / -wal mtimes), so callers cache on it.
WRITE through Self's own HTTP API (POST /api/rpc/<channel>, the same actions the Self app uses), signed in as that person exactly
      the way Caddy signs their browser in: the X-Holeai-* identity HoleAI's /__holeai/check gives that person (server/self-sso.ts:
      owner -> modes chatting,marketing,generate,self, money 1, workspace main "hole.fm") plus Self's SSO key from
      /opt/transcendence/env. Self is not changed (its bundle is pinned). The Self session (token + CSRF) is kept root-only in
      /root/.self_link_sessions.json and renewed on 401/403. Writes are allowed for the HoleAI owner only (Vincent); everyone
      else is read-only here. daily-mits-1108 (R-DAILY-MITS): a member's own task list (planning save / archive task only) may
      be written as that member, signed in exactly as /__holeai/check names them (rpc member_ok): Elle's own Self MITs.
UNPINNED. Never logs or prints the key or session tokens."""
from __future__ import annotations

import json
import os
import re
import sqlite3
import time
import urllib.error
import urllib.request
from http.cookies import SimpleCookie
from pathlib import Path

ENV_FILE = Path("/opt/transcendence/env")
PEOPLE_FILE = Path("/etc/dot-bridge/config.json")
SESS_FILE = Path("/root/.self_link_sessions.json")
OWNER_MODES = "chatting,marketing,generate,self"
_CACHE: dict = {}


class SelfError(RuntimeError):
    """Self did not take the change (plain reason, no secrets)."""


def _env() -> dict:
    if "env" not in _CACHE:
        out = {}
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, _, v = line.partition("=")
                out[k.strip()] = v.strip().strip('"')
        _CACHE["env"] = out
    return _CACHE["env"]


def base_url() -> str:
    return f"http://127.0.0.1:{_env().get('TRANSCENDENCE_PORT') or '8796'}"


def data_dir() -> Path:
    return Path(_env().get("TRANSCENDENCE_DATA_DIR") or "/opt/transcendence/data")


def holeai_user(person: str) -> str | None:
    """'main.<id>' for a person name (Vincent / Elle), from the bridge's people map."""
    try:
        people = json.loads(PEOPLE_FILE.read_text(encoding="utf-8")).get("people") or {}
    except (OSError, ValueError):
        return None
    return next((k for k, v in people.items() if v == person), None)


def account_id(person: str) -> str | None:
    """The person's Self account id (= workspace folder), matched on the SSO email Self made for them."""
    key = f"acct:{person}"
    if key in _CACHE:
        return _CACHE[key]
    u = holeai_user(person)
    if not u:
        return None
    con = sqlite3.connect(f"file:{data_dir() / 'server.sqlite'}?mode=ro", uri=True, timeout=5)
    try:
        row = con.execute("select id from accounts where lower(email)=? and status='active'", (f"{u.lower()}@holeai.sso",)).fetchone()
    finally:
        con.close()
    _CACHE[key] = row[0] if row else None
    return _CACHE[key]


def db_path(person: str) -> Path | None:
    a = account_id(person)
    return data_dir() / "workspaces" / a / "transcendence-os.sqlite" if a else None


def stamp(person: str) -> tuple:
    p = db_path(person)
    if not p:
        return (0, 0)
    out = []
    for f in (p, Path(str(p) + "-wal")):
        try:
            out.append(os.stat(f).st_mtime_ns)
        except OSError:
            out.append(0)
    return tuple(out)


def connect(person: str) -> sqlite3.Connection:
    p = db_path(person)
    if not p:
        raise SelfError(f"no Self workspace found for {person}")
    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
    con.execute("pragma query_only=1")
    return con


def records(con: sqlite3.Connection, database_ids: tuple[str, ...]) -> dict[str, list[dict]]:
    """Live (not archived) workspace records per database, flattened the way the Self app sees them."""
    out: dict[str, list[dict]] = {d: [] for d in database_ids}
    q = ",".join("?" * len(database_ids))
    for (dj,) in con.execute(f"select data_json from workspace_records where json_extract(data_json,'$.databaseId') in ({q})", database_ids):
        r = json.loads(dj)
        if r.get("archived"):
            continue
        flat = {**r, **(r.get("values") if isinstance(r.get("values"), dict) else {})}
        out.setdefault(r.get("databaseId"), []).append(flat)
    return out


def table(con: sqlite3.Connection, name: str) -> list[dict]:
    return [json.loads(dj) for (dj,) in con.execute(f"select data_json from {name}")]


def setting(con: sqlite3.Connection, key: str):
    row = con.execute("select value from app_settings where key=?", (key,)).fetchone()
    return row[0] if row else None


# ------------------------------------------------------------------------------------------------ writes (owner only)
def _holeai_user_record(uid: str) -> dict:
    ddir = None
    for line in os.popen("systemctl show holeai -p Environment --value").read().split():
        if line.startswith("CHATBOT_DATA_DIR="):
            ddir = line.split("=", 1)[1]
    con = sqlite3.connect(f"file:{Path(ddir or '/opt/holeai/data') / 'workspace.sqlite'}?mode=ro", uri=True, timeout=5)
    try:
        row = con.execute("select data from records where kind='user' and id=?", (uid,)).fetchone()
    finally:
        con.close()
    if not row:
        raise SelfError("HoleAI user not found")
    u = json.loads(row[0])
    return {k: u.get(k) for k in ("id", "name", "username", "role", "title", "disabled", "modes")}


REVENUE_TITLES = ("coo", "manager")   # HoleAI server/accounts.ts ROLES[title].revenue = self-sso.ts seesMoney (daily-mits-1108)
MEMBER_CHANNELS = ("planning:save-task", "planning:archive-task", "planning:reorder")   # mrclean-1108: + their own day order (R-HUD-ORDER)   # daily-mits-1108: all a member write may do (their own tasks)


def identity_headers(person: str, member_ok: bool = False) -> dict:
    """The headers Caddy adds for this person's browser (HoleAI /__holeai/check). Owner only, unless member_ok (daily-mits-1108,
    R-DAILY-MITS: Elle's own Self MITs, written as Elle with the role / title / modes / money /__holeai/check gives her)."""
    hu = holeai_user(person)
    if not hu or not hu.startswith("main."):
        raise PermissionError(f"{person} has no HoleAI login on the main workspace")
    u = _holeai_user_record(hu.split(".", 1)[1])
    owner = u.get("role") == "owner"
    if u.get("disabled") or (not owner and not member_ok):
        raise PermissionError("only the HoleAI owner (Vincent) writes to Self from hole.fm")
    modes = [m for m in (u.get("modes") or []) if isinstance(m, str)]
    if not owner and "self" not in modes:   # self-sso.ts canSelf
        raise PermissionError(f"{person} has no Self access in HoleAI")
    title = u.get("title") or ""
    from urllib.parse import quote
    return {"X-Holeai-User": hu, "X-Holeai-Name": quote(u.get("name") or u.get("username") or "", safe=""),
            "X-Holeai-Username": u.get("username") or "", "X-Holeai-Role": "owner" if owner else str(u.get("role") or "member"),
            "X-Holeai-Title": title, "X-Holeai-Money": "1" if owner or not title or title in REVENUE_TITLES else "0",
            "X-Holeai-Modes": OWNER_MODES if owner else ",".join(modes), "X-Holeai-Workspace": "main",
            "X-Holeai-Workspace-Name": quote("hole.fm", safe=""), "X-Holeai-Self-Key": _env()["TRANSCENDENCE_SSO_KEY"]}


def _sessions() -> dict:
    try:
        return json.loads(SESS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _keep_session(person: str, rec: dict | None) -> None:
    s = _sessions()
    if rec:
        s[person] = rec
    else:
        s.pop(person, None)
    fd = os.open(str(SESS_FILE) + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(s, fh)
    os.replace(str(SESS_FILE) + ".tmp", SESS_FILE)


def _http(method: str, path: str, headers: dict, body: bytes | None = None, timeout: float = 20):
    req = urllib.request.Request(base_url() + path, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def _session(person: str, fresh: bool = False, member_ok: bool = False) -> dict:
    if not fresh:
        s = _sessions().get(person)
        if s and s.get("token") and s.get("csrf"):
            return s
    h = identity_headers(person, member_ok)
    code, hdrs, raw = _http("GET", "/api/auth/status", {**h, "Accept": "application/json"})
    if code != 200:
        raise SelfError(f"Self sign-in answered {code}")
    tok = None
    for line in hdrs.get_all("Set-Cookie") or []:
        c = SimpleCookie()
        c.load(line)
        if "tos_session" in c and c["tos_session"].value:
            tok = c["tos_session"].value
    st = json.loads(raw or b"{}")
    if not tok or not st.get("csrf") or not st.get("authenticated"):
        raise SelfError("Self did not open a session")
    rec = {"token": tok, "csrf": st["csrf"], "at": int(time.time()), "account": (st.get("account") or {}).get("id")}
    _keep_session(person, rec)
    return rec


def _decode(text: str):
    def hook(o):
        if len(o) == 1:
            if "__tos_undefined" in o:
                return None
            if "__tos_date" in o:
                return o["__tos_date"]
            if "__tos_number" in o:
                return float(o["__tos_number"])
        return o
    return json.loads(text or "null", object_hook=hook)


# ---- lights3-1202 (decision A60: Elle sees no money; release round 3 finding 1, Dec 2): a record hole.fm saves into Self with
# companyScope "company" is synced to every Company member as an org event, and Self's server does not filter money out of them.
# Money never leaves hole.fm on a Company-wide record: a record that carries money is saved for the owner only (companyScope
# "personal"). Money = a money key result (core/goals.METRICS group "money": NET, subscribers, first buyers, whales), a money field,
# or money words / dollar amounts in its text. Pure checks; every write channel that carries a record goes through owner_only().
MONEY_METRICS = ("net", "subs", "first_buyers", "whales")
MONEY_KEYS = ("net", "net_usd", "revenue", "revenue_usd", "price", "prices", "usd", "amount", "amount_usd", "money", "profit",
              "margin", "spend", "budget_usd", "ppv", "ppv_usd")
MONEY_TEXT = re.compile(r"\$\s?\d|\d\s?(?:USD|usd)\b|\bNET\b|\b(?:revenue|profit|margin|price[sd]?|PPV|whales?|payout|income|"
                        r"earn(?:ed|ings)?|salary|budget|subscribers?|buyers?)\b", re.I)
RECORD_CHANNELS = {"workspace:save-record": 1, "planning:save-task": 0, "entity:upsert": 1}   # channel -> index of the record arg
OWNER_ONLY_NOTE = "owner only: carries money (hole.fm A60)"


def carries_money(rec) -> bool:
    """Pure: does this record carry money (a money metric, a money field with a value, money words or a dollar amount)?"""
    if not isinstance(rec, dict):
        return False
    okr = rec.get("holefmOkr") if isinstance(rec.get("holefmOkr"), dict) else {}
    if str(okr.get("metric") or "") in MONEY_METRICS or str(rec.get("holefmMetric") or "") in MONEY_METRICS:
        return True
    for k, v in rec.items():
        if str(k).lower() in MONEY_KEYS and v not in (None, "", 0, [], {}):
            return True
    txt = " ".join(str(rec.get(k) or "") for k in ("title", "name", "notes", "description", "completionCriteria", "text", "body"))
    return bool(MONEY_TEXT.search(txt)) if txt.strip() else False


def owner_only(channel: str, args: tuple) -> tuple[tuple, bool]:
    """Pure: the args to send. A Company-wide record (companyScope "company") that carries money comes back owner-only."""
    i = RECORD_CHANNELS.get(channel)
    if i is None or len(args) <= i or not isinstance(args[i], dict):
        return args, False
    rec = args[i]
    if rec.get("companyScope") != "company" or not carries_money(rec):
        return args, False
    out = list(args)
    out[i] = {**rec, "companyScope": "personal", "holefmPrivacy": OWNER_ONLY_NOTE}
    return tuple(out), True


def rpc(person: str, channel: str, *args, timeout: float = 30, member_ok: bool = False):
    """One Self action as the person (owner only; member_ok = a member's own task save / archive, daily-mits-1108). Returns its
    result or raises SelfError / PermissionError. lights3-1202: a Company-wide record that carries money is sent owner-only."""
    if member_ok and channel not in MEMBER_CHANNELS:
        raise PermissionError(f"a member write may only use {', '.join(MEMBER_CHANNELS)}")
    args, _scoped = owner_only(channel, args)
    body = json.dumps({"args": list(args)}).encode()
    for attempt in (0, 1):
        s = _session(person, fresh=attempt == 1, member_ok=member_ok)
        h = {**identity_headers(person, member_ok), "Cookie": f"tos_session={s['token']}", "X-CSRF-Token": s["csrf"],
             "Content-Type": "application/json", "X-Client-Id": "holefm-warmap"}
        code, _, raw = _http("POST", f"/api/rpc/{channel}", h, body, timeout)
        if code in (401, 403) and attempt == 0:
            continue
        out = _decode(raw.decode("utf-8", "replace")) if raw else None
        if code == 200 and isinstance(out, dict) and out.get("ok"):
            return out.get("result")
        msg = (out or {}).get("error") if isinstance(out, dict) else None
        raise SelfError(f"Self said: {msg or f'HTTP {code}'}")
    raise SelfError("Self refused the session")
