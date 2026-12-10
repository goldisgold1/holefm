"""livemap-1129: the small feed behind the lively Bird's-eye map (Vincent approved the v3 draft, Nov 29).

One light per step of her map and per tile of the line, a heartbeat per bot, her accounts' posts today, and the Reels in flight.
Read-only: it reads timer last-runs (systemctl show), state files, the bridge queue (read-only) and post records, and writes ONE
file, dashboard/assets/hole/livemap.json (served by Caddy as a static asset; no dashboard restart). Run by reels-livemap.timer
about once a minute; a lock stops two runs overlapping and an alarm ends a run after 45 s.

Rules (tests/test_livemap_feed_1129.py):
- a step whose timers never ran, or whose record is missing or broken, is grey (no signal), never green;
- red = a timer failed or has been silent far past its own interval, or the step's own record says it is stopped
  (1080p copy failing on every try, the phone's reads days old); amber = ran but produced less than planned, or late;
- each part is read on its own: one broken file greys only the lights it feeds;
- no money, no positioning, no internal ids: accounts by handle, bots by name.
The page (livemap.js) greys every light when this file is older than 5 minutes.
Every threshold here is a GUESS unless marked TARGET; intervals are MEASURED from the timer files on Nov 29.
"""
from __future__ import annotations

import json
import os
import signal
import sqlite3
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT), str(ROOT / "core")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

ICT = ZoneInfo("Asia/Bangkok")          # team clock
OUT = ROOT / "dashboard" / "assets" / "hole" / "livemap.json"
LOCK = Path("/run/livemap-feed.lock")
ACC_CACHE = Path("/var/tmp/livemap_accounts.json")
ACC_CACHE_S = 600                        # GUESS: account stages change a few times a week; rebuild at most every 10 min
RUN_LIMIT_S = 45
FILE_OWNER = "admin"

# MEASURED (systemctl cat <unit>.timer, Nov 29): minutes between runs
EVERY_MIN = {"reels-autopost": 15, "reels-reel-post": 1, "reels-rv-upscale": 5, "reels-prepub-transcript": 10,
             "reels-prepub-stitch": 10, "reels-zernio-reads": 30, "reels-read-sync": 60, "reels-qual-flow": 15,
             "reels-account-demand": 60, "reels-sourcing": 10, "reels-market-cache": 60, "reels-source-pack": 5,   # fix1201: hourly
             "reels-mcp-jobs": 1, "reels-tests-board": 20, "reels-stacked-net": 60, "reels-sale-feed": 5}
UNITS = {"accounts": ["reels-account-demand", "reels-qual-flow"], "stage_a": ["reels-autopost", "reels-reel-post"],
         "main": ["reels-autopost", "reels-reel-post"], "here": ["reels-zernio-reads", "reels-read-sync"],
         "subs": ["reels-stacked-net"], "money": ["reels-sale-feed"],
         "find": ["reels-sourcing"], "map": ["reels-market-cache"], "src": ["reels-source-pack"], "make": ["reels-mcp-jobs"],
         "chk": ["reels-prepub-transcript", "reels-prepub-stitch"], "post": ["reels-autopost", "reels-reel-post"],
         "num": ["reels-zernio-reads", "reels-read-sync"], "judge": ["reels-tests-board"]}
LINE_KEYS = ("find", "map", "src", "make", "chk", "post", "num", "judge")
OFF_NODES = ("built", "profile", "fit", "look2", "look3", "prof2", "prof3", "stk1", "stk2", "drop1", "drop2")

LATE_X, LATE_PAD = 2, 3                  # GUESS: late when silent > 2x its interval + 3 min
STOP_X, STOP_PAD = 6, 10                 # GUESS: stopped when silent > 6x its interval + 10 min
POST_LATE_MIN = 30                       # GUESS: a queued post this far past its time = late
PHONE_RED_H = 72                         # GUESS (same as the tracker's red line): phone reads older than this = stopped
UPSCALE_FAIL_RUN = 3                     # GUESS: the last 3 tries all failed and none worked since = stopped
WAIT_LATE_H = 24                         # GUESS: oldest item waiting > 24 h at a step = amber
FRESH_H = {"subs": 3, "money": 1}        # GUESS: their own record older than this = late
BOT_OPEN_AMBER_H, BOT_OPEN_RED_H = 1, 6  # GUESS: a wake waiting this long for an answer
BOT_QUIET_AMBER_H = 48                   # GUESS: no answer at all for this long = amber
SLOTS = 4                                # TARGET: R-POST-CAP, 4 Reels a day per account
MAX_DOTS = 24

BOTS = {"Producer": None, "Publisher": "publisher", "Analyst": "analyst", "Strategist": "strategist", "Market": "market",
        "Rosie": "rosie", "Chief of staff": "chief"}
AT_NODE = {"production": "main", "stage_a": "stage_a", "failed_qualification": "accounts", "qualifying": "accounts",
           "qualification": "accounts", "setup": "accounts"}
ORDER = ("red", "amber", "green", "grey")


# ------------------------------------------------------------------------------------------------------------- sources
def _systemctl_timers() -> dict:
    """{unit: {"last": utc datetime | None, "ok": bool}} from `systemctl show` (read-only, 15 s cap)."""
    names = sorted(EVERY_MIN)
    out = subprocess.run(["systemctl", "show", "--no-pager", "-p", "Id,LastTriggerUSec,Result,ActiveState"]
                         + [u + ".timer" for u in names] + [u + ".service" for u in names],
                         capture_output=True, text=True, timeout=15).stdout
    recs, cur = {}, {}
    for ln in out.splitlines() + [""]:
        if not ln.strip():
            if cur.get("Id"):
                recs[cur["Id"]] = cur
            cur = {}
            continue
        k, _, v = ln.partition("=")
        cur[k] = v
    res = {}
    for u in names:
        t, s = recs.get(u + ".timer") or {}, recs.get(u + ".service") or {}
        last = None
        raw = (t.get("LastTriggerUSec") or "").split()
        if t.get("ActiveState") == "active" and len(raw) >= 3:
            try:   # "Sun 2026-11-29 12:51:27 CET": server local time; mktime handles summer time
                last = datetime.fromtimestamp(time.mktime(time.strptime(raw[1] + " " + raw[2], "%Y-%m-%d %H:%M:%S")), timezone.utc)
            except (ValueError, OverflowError):
                last = None
        res[u] = {"last": last, "ok": s.get("Result", "success") in ("success", "")}
    return res


def _accounts_live() -> list:
    try:
        c = json.loads(ACC_CACHE.read_text())
        if time.time() - float(c["at"]) < ACC_CACHE_S:
            return c["accounts"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    import account_stage as AS
    accs = [{"handle": str(a.get("handle") or ""), "stage": a.get("stage"), "profile_id": a.get("profile_id")}
            for a in AS.build().get("accounts") or [] if not a.get("archived") and a.get("stage") != "archived"]
    try:
        tmp = ACC_CACHE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"at": time.time(), "accounts": accs}))
        os.replace(tmp, ACC_CACHE)
    except OSError:
        pass
    return accs


def _line_live() -> dict:
    import line_live as LL
    return {s["key"]: s for s in LL.build("Vincent").get("stations") or []}


@dataclass
class Src:
    state_dir: Path = ROOT / "state"
    bridge_db: Path = Path("/var/lib/dot-bridge/queue.sqlite")
    timers: Callable[[], dict] = _systemctl_timers
    accounts: Callable[[], list] = _accounts_live
    line: Callable[[], dict] = _line_live
    handovers: Callable | None = None      # ap1129 MACROMAP: tests pass a stub; None = the cached live reads
    errors: list = field(default_factory=list)


# ------------------------------------------------------------------------------------------------------------- helpers
def P(s):
    if not s:
        return None
    try:
        t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def mins(now, t):
    return None if t is None else max(0, int(round((now - t).total_seconds() / 60)))


def worst(*ls):
    ls = [x for x in ls if x]
    return min(ls, key=ORDER.index) if ls else "grey"


def safe(src: Src, name: str, fn, default=None):
    """Read one part; a fault greys only what it feeds."""
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        src.errors.append(f"{name}: {type(e).__name__}")
        return default


def jload(src: Src, name: str):
    return json.loads((src.state_dir / name).read_text())


def timer_state(now, tm: dict, units: list) -> tuple:
    """(state, minutes since the newest run). state: none (never ran / unknown), failed, stopped, late, ok (worst unit wins)."""
    if tm is None:
        return "none", None
    sts, ages = [], []
    for u in units:
        r = tm.get(u)
        if not r or r.get("last") is None:
            sts.append("none")
            continue
        a = (now - r["last"]).total_seconds() / 60
        ages.append(a)
        ev = EVERY_MIN.get(u, 60)
        if not r.get("ok", True):
            sts.append("failed")
        elif a > STOP_X * ev + STOP_PAD:
            sts.append("stopped")
        elif a > LATE_X * ev + LATE_PAD:
            sts.append("late")
        else:
            sts.append("ok")
    order = ("none", "failed", "stopped", "late", "ok")
    st = min(sts, key=order.index) if sts else "none"
    return st, (int(round(min(ages))) if ages else None)


def light(ran: str, produced: str | None) -> str:
    """ran: timer state. produced: what the step's own record says (green/amber/red, or None = no record)."""
    if ran == "none" or produced is None:
        return "grey"
    if ran in ("failed", "stopped"):
        return "red"
    if ran == "late":
        return worst("amber", produced)
    return produced


def node(lt, age=None, done=None, plan=None):
    return {"light": lt, "age_min": age, "done": done, "plan": plan}


# ------------------------------------------------------------------------------------------------------------- parts
def short(handle: str) -> str:
    h = handle.split()[-1].lstrip("@") if handle else "?"
    return h.split("scarlett", 1)[-1].lstrip("._") or h if "scarlett" in h else h


def posts_part(now, src, accs):
    day0 = now.astimezone(ICT).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    day1 = day0 + timedelta(days=1)
    posts = jload(src, "reel_posts.json")["posts"]
    reels = [p for p in posts if p.get("kind") != "bonus" and p.get("content_type") in (None, "reel")]
    per = {}
    for a in accs:
        pid, hd = a.get("profile_id"), a.get("handle")
        mine = [p for p in reels if p.get("profile_id") == pid]
        pub = [P(p.get("published_at")) for p in mine if p.get("status") == "published"]
        today = [t for t in pub if t and day0 <= t < day1]
        q = sorted(t for t in (P(p.get("scheduled_for")) for p in mine if p.get("status") == "queued") if t)
        due_today = [t for t in q if day0 <= t < day1]
        overdue = [t for t in q if t < now - timedelta(minutes=POST_LATE_MIN)]
        failed = [p for p in mine if p.get("status") == "failed" and (lambda t: t and day0 <= t < day1)(P(p.get("scheduled_for")) or P(p.get("at")))]
        nxt = next((t for t in q if t >= now), None)
        per[hd] = {"posted": len(today), "plan": len(today) + len([t for t in due_today if t >= now - timedelta(minutes=POST_LATE_MIN)])
                   + len(overdue) + len(failed), "late": len(overdue) + len(failed),
                   "next_min": None if nxt is None else int(round((nxt - now).total_seconds() / 60)), "times": today}
    return per


def produced_posts(rows):
    if not rows:
        return None
    if any(r["late"] for r in rows):
        return "amber"
    if sum(r["posted"] for r in rows) < sum(r["plan"] for r in rows):
        return "green"   # the rest are still ahead today; nothing is late
    return "green"


def phone_part(now, src):
    us = jload(src, "pixel_reader_ingest.json").get("users") or []
    last = max((t for t in (P(u.get("last_read")) for u in us) if t), default=None)
    return last


def upscale_part(now, src):
    raw = jload(src, "rv_upscale.json")
    if isinstance(raw, dict) and (raw.get("config") or {}).get("enabled", True) is False:
        return None, None
    log = raw.get("log") or []
    tries = [x for x in log if x.get("status") in ("upscaled", "error")]
    tries.sort(key=lambda x: str(x.get("at")))
    if not tries:
        return None, None
    tail = tries[-UPSCALE_FAIL_RUN:]
    last_at = P(tries[-1].get("at"))
    if len(tail) >= UPSCALE_FAIL_RUN and all(x.get("status") == "error" for x in tail):
        return "red", last_at
    return "green", last_at


def bridge_part(now, src, accs):
    if not Path(src.bridge_db).is_file():
        raise FileNotFoundError("bridge db")
    db = sqlite3.connect(f"file:{src.bridge_db}?mode=ro", uri=True, timeout=3)
    try:
        ev = db.execute("select max(ts) from events where kind in ('progress','claimed','stage','activity')").fetchone()[0]
        jobs = db.execute("select state, payload from jobs where archived_at is null").fetchall()
    finally:
        db.close()
    who = {}
    for a in accs:
        for k in (a.get("handle"), a.get("profile_id")):
            if k:
                who[str(k)] = a.get("stage")
    fl = {"stage_a": {"moving": 0, "pile": 0}, "production": {"moving": 0, "pile": 0}}
    waiting = 0
    for st, pl in jobs:
        try:
            p = json.loads(pl or "{}")
        except ValueError:
            continue
        if p.get("workstream") not in ("production", "stage_a"):
            continue
        stg = who.get(str(p.get("account") or ""))
        if st in ("running", "claimed", "queued", "offered", "pending", "approved"):
            waiting += 1
        if stg not in fl:
            continue
        if st in ("running", "claimed", "queued", "offered", "pending", "approved"):
            fl[stg]["moving"] += 1
        elif st == "blocked":
            fl[stg]["pile"] += 1
    last = datetime.fromtimestamp(float(ev), timezone.utc) if ev else None
    return fl, last, waiting


def bots_part(now, src):
    wi = jload(src, "wake_items.json")
    items = wi.get("items")
    items = items if isinstance(items, list) else list((items or {}).values())
    by = {}
    for it in items:
        b = it.get("bot")
        if not b:
            continue
        r = by.setdefault(b, {"last": None, "open_h": None})
        t = P(it.get("acked_at"))
        if t and (r["last"] is None or t > r["last"]):
            r["last"] = t
        if it.get("state") == "woken" and it.get("woken_at") and not it.get("acked_at"):
            h = (now - P(it["woken_at"])).total_seconds() / 3600 if P(it["woken_at"]) else 0
            r["open_h"] = max(r["open_h"] or 0, h)
    return by


def bot_light(r):
    if not r or (r.get("last") is None and not r.get("open_h")):
        return "grey"
    if (r.get("open_h") or 0) > BOT_OPEN_RED_H:
        return "red"
    if (r.get("open_h") or 0) > BOT_OPEN_AMBER_H:
        return "amber"
    return r["_quiet"]


# ------------------------------------------------------------------------------------------------------------- build
def build(now: datetime, src: Src) -> dict:
    tm = safe(src, "timers", src.timers)
    accs = safe(src, "accounts", src.accounts, []) or []
    line = safe(src, "line", src.line, {}) or {}
    per = safe(src, "posts", lambda: posts_part(now, src, accs))
    phone = safe(src, "phone", lambda: phone_part(now, src))
    phone_known = "phone" not in " ".join(src.errors)
    up = safe(src, "upscale", lambda: upscale_part(now, src), (None, None))
    br = safe(src, "bridge", lambda: bridge_part(now, src, accs))
    wb = safe(src, "bots", lambda: bots_part(now, src))
    demand = safe(src, "demand", lambda: next((m.get("pace") or {} for m in jload(src, "account_demand.json")["snapshot"]["models"]
                                               if m.get("model") == "M1"), None))
    fresh = {"subs": safe(src, "subs", lambda: P(jload(src, "stacked_fans.json").get("at"))),
             "money": safe(src, "money", lambda: (lambda d: P(d.get("read_at")) if d.get("ok") else "bad")(jload(src, "sale_feed_health.json")))}

    def ran(k):
        return timer_state(now, tm, UNITS[k])

    M, L = {}, {}
    # her map ---------------------------------------------------------------------------------------------------------
    st, age = ran("accounts")
    if demand:
        d, p = int(demand.get("started_today") or 0), int(demand.get("per_day") or 0)
        M["accounts"] = node(light(st, "amber" if d < p else "green"), age, d, p)
    else:
        M["accounts"] = node("grey", age)
    for k, stage in (("stage_a", "stage_a"), ("main", "production")):
        st, age = ran(k)
        rows = [per[a["handle"]] for a in accs if a.get("stage") == stage and per and a["handle"] in per]
        if per is None or not rows:
            M[k] = node("grey", age)
        else:
            M[k] = node(light(st, produced_posts(rows)), age, sum(r["posted"] for r in rows), sum(r["plan"] for r in rows))
    st, age = ran("here")
    ph_age = mins(now, phone)
    if phone is None:
        M["here"] = node("red" if phone_known and st != "none" else "grey", None)
    else:
        M["here"] = node(light(st, "red" if ph_age > PHONE_RED_H * 60 else "green"), ph_age)
    for k in ("subs", "money"):
        st, age = ran(k)
        f = fresh[k]
        if f == "bad":
            M[k] = node(light(st, "red"), age)
        elif f is None:
            M[k] = node("grey", age)
        else:
            M[k] = node(light(st, "green" if mins(now, f) <= FRESH_H[k] * 60 else "amber"), age)
    for k in OFF_NODES:
        M[k] = {"light": "off"}

    # the line ------------------------------------------------------------------------------------------------------------
    for k in LINE_KEYS:
        st, age = ran(k)
        s = line.get(k)
        out = None
        if s:
            out = "green"
            if (s.get("out_today") or 0) == 0 and ((s.get("pile") or 0) > 0 or (s.get("in_today") or 0) > 0):
                out = "amber"
            elif s.get("status") == "stuck" or ((s.get("oldest_h") or 0) > WAIT_LATE_H and (s.get("pile") or 0) > 0):
                out = "amber"
        L[k] = node(light(st, out), age, s.get("out_today") if s else None)
        L[k]["done"] = None
    st, age = ran("chk")
    upl, up_at = up
    base = L["chk"]["light"] if line.get("chk") else ("green" if upl else None)
    L["chk"] = node(light(st, worst(upl, base) if upl else base), age)
    if per is not None:
        live = [per[a["handle"]] for a in accs if a.get("stage") in ("production", "stage_a") and a["handle"] in per]
        st, age = ran("post")
        L["post"] = node(light(st, produced_posts(live)) if live else "grey", age,
                         sum(r["posted"] for r in live) if live else None, sum(r["plan"] for r in live) if live else None)
    else:
        L["post"] = node("grey", ran("post")[1])
    st, age = ran("num")
    L["num"] = node(M["here"]["light"] if phone else ("grey" if not phone_known else light(st, "red")), ph_age if phone else age)

    # bots -----------------------------------------------------------------------------------------------------------------
    B = {}
    fl, ev_last, waiting = br if br else (None, None, 0)
    for name, key in BOTS.items():
        if key is None:
            if br is None or ev_last is None:
                B[name] = {"light": "grey", "age_min": None}
                continue
            a = (now - ev_last).total_seconds() / 3600
            lt = ("red" if a > BOT_OPEN_RED_H else "amber" if a > BOT_OPEN_AMBER_H else "green") if waiting else \
                 ("green" if a < BOT_QUIET_AMBER_H else "amber")
            B[name] = {"light": lt, "age_min": mins(now, ev_last)}
            continue
        r = (wb or {}).get(key)
        if wb is None or not r:
            B[name] = {"light": "grey", "age_min": None}
            continue
        q = mins(now, r["last"])
        r["_quiet"] = "green" if q is not None and q <= BOT_QUIET_AMBER_H * 60 else "amber"
        B[name] = {"light": bot_light(r), "age_min": q}
    if L["make"]["light"] != "grey" and B["Producer"]["age_min"] is not None:
        L["make"]["age_min"] = B["Producer"]["age_min"]

    # accounts on the map + Reels in flight -------------------------------------------------------------------------------
    A = []
    for a in accs:
        at = AT_NODE.get(a.get("stage"))
        if not at:
            continue
        r = (per or {}).get(a["handle"]) or {}
        A.append({"name": short(a["handle"]), "at": at, "posted": r.get("posted") if per is not None else None, "slots": SLOTS,
                  "next_min": r.get("next_min"), "live": a.get("stage") in ("production", "stage_a"),
                  "doing": DOING.get(a.get("stage"))})   # ap1129 MACROMAP: what it is doing now
    out_today = [t for a in accs if a.get("stage") in ("production", "stage_a") for t in ((per or {}).get(a["handle"]) or {}).get("times", [])]
    unread = len([t for t in out_today if phone is None or t > phone]) if per is not None else 0
    if per is not None and phone is not None:
        pids = {a.get("profile_id") for a in accs if a.get("stage") in ("production", "stage_a")}
        posts = safe(src, "posts2", lambda: jload(src, "reel_posts.json")["posts"], [])
        unread = sum(1 for p in posts if p.get("profile_id") in pids and p.get("status") == "published" and p.get("kind") != "bonus"
                     and p.get("content_type") in (None, "reel") and (P(p.get("published_at")) or phone) > phone)
    F = {"into_stage_a": dict((fl or {}).get("stage_a") or {"moving": 0, "pile": 0}),
         "into_main": dict((fl or {}).get("production") or {"moving": 0, "pile": 0}),
         "to_here": {"moving": len(out_today), "pile": unread}}
    for v in F.values():
        v["moving"], v["pile"] = min(v["moving"], MAX_DOTS), v["pile"]

    return {"v": 1, "at_utc": now.isoformat(timespec="seconds"), "stale_after_min": 5, "map": M, "line": L, "bots": B,
            "accounts": A, "flow": F, "macro": macro_part(now, src, accs, up, phone), "faults": len(src.errors)}


# ------------------------------------------------------------------------------------------------------------- macro
# ap1129 MACROMAP (Vincent Nov 29, lean Bird's-eye "Good job" + "build without waiting"): the facts behind the commander marks
# that are safe for everyone who can open this file (no money, no positioning numbers, no internal ids). The money, her step and
# her number are read by the page from the signed-in routes (/api/chain/v1, /api/pmf/v1, /api/money/v1/spend, /api/inbox).
#   handovers  7-day in -> out per line station, same record definitions as core/line_live.py (only the window differs)
#   doctor     per line station: the first open cause in state/doctor.json order (the doctor writes upstream first) and, for
#              Checks, the 1080p copy's own record when it fails on every try (state/rv_upscale.json)
#   tests      open Stage A tests (state/campaigns.json), one bar per cluster, x accounts carrying it
#   locks      winner milking per account (core/winner_milk.model_state: three chips)
#   slot_plan  the switch per model (state/slot_plan.json; missing = off)
# accounts[].doing (in the accounts list): what each account is doing now, from its stage.
HANDOVER_CACHE = Path("/var/tmp/livemap_handovers.json")
HANDOVER_S = 600                         # GUESS: 7-day counts move slowly; rebuild at most every 10 min (the reads are heavy)
HANDOVER_D = 7                           # TARGET (owner brief): the hand-over window
TEST_OPEN_D = 21                         # GUESS: an open Stage A test older than this with no final read is not shown as in flight
DOING = {"production": "main", "stage_a": "test", "failed_qualification": "lost", "qualifying": "qualification",
         "qualification": "qualification", "setup": "warm-up"}
WHO_NAME = {"Vincent": "Vincent", "Elle": "Elle", "code": "the machine (a code fix)", "chief": "Chief of staff", "producer": "Producer",
            "analyst": "Analyst", "rosie": "Rosie", "market": "Market", "strategist": "Strategist", "publisher": "Publisher"}


def handovers_from_raw(raw: dict, now: datetime, days: int = HANDOVER_D) -> dict:
    """Pure. {station: {"in": n, "out": n}} over the last `days`, with the record definitions of core/line_live.py."""
    import line_live as LL
    _d, _l, P = LL._d, LL._l, LL.P      # line_live's own time reader (bridge jobs carry epoch seconds)
    d0 = now - timedelta(days=days)

    def since(t):
        t = P(t)
        return bool(t and t >= d0)
    H = {}
    cf = _d(raw.get("creator_feed"))
    cands = [c for c in _d(cf.get("candidates")).values() if isinstance(c, dict)]
    H["find"] = (sum(1 for c in cands if since(c.get("first_seen"))), sum(1 for a in _l(cf.get("adds")) if isinstance(a, dict) and since(a.get("at"))))
    cards = [c for c in _d(_d(raw.get("poscards")).get("cards")).values() if isinstance(c, dict)]
    H["map"] = (sum(1 for c in cards if since(c.get("at"))), sum(1 for c in cards if c.get("counted") and since(c.get("at"))))
    slots = [v for v in _d(_d(raw.get("wake_items")).get("items")).values() if isinstance(v, dict) and v.get("event") == "reel_job_ready"]
    H["src"] = (sum(1 for s in slots if since(s.get("created_at"))), sum(1 for s in slots if since(s.get("done_at") or s.get("acked_at"))))
    jobs = [j for j in _l(raw.get("jobs")) if isinstance(j, dict)]
    H["make"] = (sum(1 for j in jobs if since(j.get("created"))), sum(1 for j in jobs if j.get("state") == "completed" and since(j.get("updated"))))
    var = [v for v in _l(raw.get("variants")) if isinstance(v, (list, tuple)) and len(v) == 3]
    rq = _d(_d(raw.get("review_queue")).get("items"))
    H["chk"] = (sum(1 for _, _, ca in var if since(ca)),
                sum(1 for i in rq.values() if isinstance(i, dict) and i.get("state") in ("approved", "rejected") and since(i.get("at"))))
    posts = [p for p in _l(_d(raw.get("reel_posts")).get("posts")) if isinstance(p, dict) and p.get("actor") != "repost_pipeline" and p.get("kind") != "bonus"]
    pub = [p for p in posts if p.get("status") == "published" and since(p.get("published_at"))]
    H["post"] = (sum(1 for p in posts if since(p.get("at"))), len(pub))
    reads = raw.get("phone_last") or {}
    H["num"] = (len(pub), sum(1 for p in pub if P(reads.get(p.get("profile_id"))) and P(p.get("published_at"))
                              and P(reads.get(p.get("profile_id"))) > P(p.get("published_at"))))
    tests = [t for t in _d(_d(raw.get("verdicts")).get("tests")).values() if isinstance(t, dict)]
    H["judge"] = (sum(1 for t in tests if since(t.get("checked_at"))), sum(1 for t in tests if t.get("decision") and since(t.get("at"))))
    return {k: {"in": int(a), "out": int(b)} for k, (a, b) in H.items()}


def _handovers_live(now: datetime) -> dict:
    try:
        c = json.loads(HANDOVER_CACHE.read_text())
        if time.time() - float(c["at"]) < HANDOVER_S:
            return c["h"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    import line_live as LL
    raw = LL.load_raw()
    try:
        raw["phone_last"] = {u.get("profile_id"): u.get("last_read") for u in
                             json.loads((ROOT / "state" / "pixel_reader_ingest.json").read_text()).get("users") or [] if isinstance(u, dict)}
    except (OSError, ValueError):
        raw["phone_last"] = {}
    h = handovers_from_raw(raw, now)
    try:
        tmp = HANDOVER_CACHE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"at": time.time(), "h": h}))
        os.replace(tmp, HANDOVER_CACHE)
    except OSError:
        pass
    return h


def _hours(now, t):
    t = P(t)
    return None if t is None else round(max(0.0, (now - t).total_seconds() / 3600), 1)


def doctor_part(now, src, up=(None, None)) -> dict:
    """Per line station: the first open doctor cause (doctor.json order) -> {what, since, cause, who, fix}. Checks also gets the
    1080p copy's own record when the last tries all failed (the doctor has no cause for it). Read only."""
    import line_live as LL
    import re as _re
    doc = jload(src, "doctor.json")
    out, rank = {}, {}
    outside = _re.compile(r"phone|pixel|offline|credits|top.?up|sign.?in|log.?in|reconnect|insufficient|not connected", _re.I)
    for c in doc.get("causes") or []:
        if not isinstance(c, dict) or c.get("cleared"):
            continue
        k = LL.STATION_OF(c)
        if not k:
            continue
        cid, txt = str(c.get("id") or ""), f"{c.get('label') or ''} {c.get('sample') or ''}"
        # the doctor's fixed order: an outside event first, then the rest in its own (upstream-first) order, a bot's parked note last
        r = 0 if (outside.search(txt) or cid.startswith("lamp_")) else (2 if cid.startswith("parked:") else 1)
        if k in out and rank[k] <= r:
            continue
        rank[k] = r
        ow = str(c.get("owner") or "")
        out[k] = {"what": f"{int(c.get('n') or 1)} waiting", "since": c.get("first_seen"), "age_h": c.get("oldest_h"),
                  "cause": str(c.get("label") or "")[:160], "who": WHO_NAME.get(ow, ow or "not named in the records"),
                  "fix": str(c.get("fix") or "")[:160], "kind": "doctor"}
    upl, _ = up or (None, None)
    if upl == "red":
        log = [x for x in (jload(src, "rv_upscale.json").get("log") or []) if x.get("status") in ("upscaled", "error")]
        log.sort(key=lambda x: str(x.get("at")))
        last_ok = max((P(x.get("at")) for x in log if x.get("status") == "upscaled" and P(x.get("at"))), default=None)
        errs = [x for x in log if x.get("status") == "error" and (last_ok is None or (P(x.get("at")) or now) > last_ok)]
        import re as _re
        msg = ""
        if errs:
            m = _re.search(r'"message"\s*:\s*"([^"(]+)', str(errs[-1].get("error") or ""))
            msg = (m.group(1) if m else str(errs[-1].get("error") or "").splitlines()[0])[:120].strip()
        held = {x.get("rv_id") for x in errs if x.get("rv_id")}
        out["chk"] = {"what": f"1080p copy failing on every try · {len(held)} Reels wait", "since": errs[0].get("at") if errs else None,
                      "age_h": _hours(now, errs[0].get("at")) if errs else None,
                      "cause": ("Outside: the upscale service says: " + msg) if msg else "the 1080p copy fails on every try",
                      "worked_until": last_ok.isoformat() if last_ok else None, "who": "not named in the records",
                      "fix": "after the fix, each held Reel needs one re-run (it used its tries)", "kind": "record"}
    return out


def tests_part(now, src, phone_last) -> list:
    """Open Stage A tests: one bar per cluster, x accounts carrying it. have = Reels in the test, need = its Reel target."""
    camps = jload(src, "campaigns.json")
    camps = camps.get("campaigns", camps) if isinstance(camps, dict) else camps
    rows = camps if isinstance(camps, list) else list((camps or {}).values())
    try:
        import plain_names as PN
        nm = PN.names()
    except Exception:  # noqa: BLE001
        PN, nm = None, {}
    by = {}
    for c in rows:
        if not isinstance(c, dict) or c.get("ofm_stage") != "stage_a" or c.get("final_read_at") or c.get("end")                 or str(c.get("evidence_domain") or "reel") != "reel":   # carousel tests are not Reel tests
            continue
        made = P(c.get("created"))
        if made is None or now - made > timedelta(days=TEST_OPEN_D):
            continue
        cl = (c.get("strategy_cluster") or {}) if isinstance(c.get("strategy_cluster"), dict) else {}
        cid = str(cl.get("id") or "")
        name = cid
        try:
            name = PN.plain(cid, nm) if PN and cid else cid
        except Exception:  # noqa: BLE001
            pass
        smp = c.get("ofm_sample") if isinstance(c.get("ofm_sample"), dict) else {}
        td = c.get("test_design") if isinstance(c.get("test_design"), dict) else {}
        need = int(td.get("reels") or c.get("target_reel_count") or 6)
        r = by.setdefault(cid or name, {"at": "stage_a", "name": name, "have": 0, "need": need, "accounts": 0})
        r["have"] += int(smp.get("reels") or 0)
        r["accounts"] += 1
    out = []
    phone_old = phone_last is None or (now - phone_last) > timedelta(hours=PHONE_RED_H)
    for r in by.values():
        r["state"] = "waiting" if r["have"] == 0 else ("no_read" if phone_old else "running")
        out.append(r)
    return out


def locks_part(src, accs) -> dict:
    import winner_milk as WM
    mine = [{"profile_id": a.get("profile_id"), "handle": a.get("handle")} for a in accs if a.get("stage") in ("production", "stage_a")]
    st = WM.model_state(mine, state_dir=src.state_dir)
    per = []
    for a in st.get("accounts") or []:
        u = a.get("unlock") or {}
        per.append({"name": short(str(a.get("handle") or "")), "open": bool(u.get("unlocked")),
                    "chips": [{"text": str(ch.get("text") or "").split(" · ")[0], "ok": bool(ch.get("ok"))} for ch in u.get("chips") or []]})
    return {"milking": {"open": any(p["open"] for p in per), "accounts": per}}


def slot_part(src) -> dict:
    try:
        d = jload(src, "slot_plan.json")
    except FileNotFoundError:
        return {}
    return {m: {"on": bool((v or {}).get("on")), "since": (v or {}).get("at")} for m, v in (d.get("models") or {}).items()}


def _scrub(o):
    """No money on this public file: any $ figure in a record's text is cut out."""
    import re as _re
    if isinstance(o, str):
        return _re.sub(r"\$\s?[\d,.]+[kKmM]?", "", o).replace("$", "").strip()
    if isinstance(o, dict):
        return {k: _scrub(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_scrub(v) for v in o]
    return o


def macro_part(now, src, accs, up, phone) -> dict:
    live_dir = Path(src.state_dir).resolve() == (ROOT / "state").resolve()
    hand = src.handovers or (_handovers_live if live_dir else (lambda _n: {}))   # tests never read the live records
    return _scrub({"handovers": safe(src, "handovers", lambda: hand(now), {}) or {},
            "doctor": safe(src, "doctor", lambda: doctor_part(now, src, up), {}) or {},
            "tests": safe(src, "tests", lambda: tests_part(now, src, phone), []) or [],
            "locks": safe(src, "locks", lambda: locks_part(src, accs), {}) or {},
            "slot_plan": safe(src, "slot_plan", lambda: slot_part(src), {}) or {}})


# ------------------------------------------------------------------------------------------------------------- run
def run(out: Path = OUT, lock: Path = LOCK, src: Src | None = None, now: datetime | None = None) -> str:
    import fcntl
    lock.parent.mkdir(parents=True, exist_ok=True)
    fh = open(lock, "a")
    try:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return "busy"
        src = src or Src()
        feed = build(now or datetime.now(timezone.utc), src)
        tmp = out.with_name(out.name + ".tmp")
        tmp.write_text(json.dumps(feed, separators=(",", ":"), default=str))
        try:   # the timer runs as root; the file belongs to the dashboard owner like the rest of the page
            import pwd
            pw = pwd.getpwnam(FILE_OWNER)
            os.chown(tmp, pw.pw_uid, pw.pw_gid)
        except (OSError, KeyError):
            pass
        os.chmod(tmp, 0o644)
        os.replace(tmp, out)
        if src.errors:
            print("livemap: parts with no signal:", ", ".join(src.errors))
        return "written"
    finally:
        fh.close()


def _alarm(*_):
    raise TimeoutError(f"livemap feed ran over {RUN_LIMIT_S} s")


if __name__ == "__main__":
    signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(RUN_LIMIT_S)
    t0 = time.time()
    r = run(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT)
    print(f"livemap: {r} in {time.time() - t0:.1f} s")
