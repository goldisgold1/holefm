"""Account health trigger (judge-1203 part 5).

Vincent, Dec 3 2026: "if the views are really bad for no reason it should trigger a phone read to go check account status immediately ...
the test get invalidated immediately when account status show sth like wont be recommend to non follower"; "and obviously it prompt elle
to go archive it".

Every 15 min (core/sensors_watch "health"), per live Instagram account:
  1 collapse  a Reel's early views (its 48 h Zernio read: the same age for every Reel) under `ratio` x the account's median 48 h views
              of its Reels from the last `window_days`, or the newest `in_a_row` Reels each under `ratio_in_a_row` x that median
              (config in state/account_health.json "config"; the numbers are a START, GUESS, to be set from data) -> an episode opens
              and ONE urgent Account Status read is asked for: a one-off wake to the Chief of Staff (its cos_account_status routine,
              the phone reader), keyed per episode, marked urgent.
  2 the read  a status read newer than the episode (or any bad read on record): post_switch.status_of decides bad / clean (R-STATUS-GUARD,
              the one reader of that screen).
     bad  ->  every running test on the account closes as NO RESULT "no result: account limited" (never a fail; test_close's writer);
              Elle gets ONE task "Archive @account" with the status read's evidence (screenshot); the account is on the limited list
              (limited_accounts(): the Production planner stops filling its slots). Posting is paused and Vincent's one alert is sent by
              the status guard itself (post_switch.status_sweep, R-STATUS-GUARD, every 15 min): not a second time here. Once Elle
              archives it, the retire sweep (R-ACCOUNT-RETIRE) closes its items and capacity (R-CAPACITY) asks for the spare.
     clean -> the episode closes "clean: the test goes on"; nothing else happens.
No read yet -> the episode waits (the tests go on). Never a message to a person from here except Elle's task card; never a fail.
Owner of state/account_health.json.
"""
from __future__ import annotations

import json
import os
import statistics
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
STATE = Path(os.environ.get("ACCOUNT_HEALTH_STATE_DIR") or ROOT / "state")
WORDS = ('Vincent Dec 3 2026: "if the views are really bad for no reason it should trigger a phone read to go check account status '
         'immediately ... the test get invalidated immediately when account status show sth like wont be recommend to non follower"; '
         '"and obviously it prompt elle to go archive it"')
DEFAULT = {"ratio": 0.20, "in_a_row": 2, "ratio_in_a_row": 0.40, "age_key": "48", "window_days": 30, "min_history": 5}   # GUESS start
VOID_BASIS = "no result: account limited"
HOOKS: dict = {}   # tests: profiles, reads, camps, status_of, void, task, wake


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts(s):
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return d if d.tzinfo else d.astimezone()
    except (TypeError, ValueError):
        return None


def _file() -> Path:
    return STATE / "account_health.json"


def load() -> dict:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("config", dict(DEFAULT))
    d.setdefault("accounts", {})
    return d


def _save(d: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".ah-", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, _file())


def cfg(d: dict | None = None) -> dict:
    return {**DEFAULT, **((d or load()).get("config") or {})}


def limited_accounts() -> set:
    """Accounts whose latest status read said limited (until a clean read): planners leave them out."""
    return {a for a, r in (load().get("accounts") or {}).items() if (r or {}).get("limited")}


# ------------------------------------------------------------------ 1 the collapse (pure)
def early_views(reads: dict, age_key: str) -> list:
    """[(published_at, views at the age read, url)] oldest first, from one account's Zernio reel reads."""
    out = []
    for r in (reads or {}).values():
        if not isinstance(r, dict):
            continue
        v = ((r.get("reads") or {}).get(age_key) or {}).get("views")
        t = _ts(r.get("published_at"))
        if v is not None and t:
            out.append((t, float(v), r.get("url")))
    return sorted(out, key=lambda x: x[0])


def collapse(rows: list, now: datetime, c: dict) -> dict | None:
    """Pure. rows from early_views. None = no collapse (or not enough history: never a guess)."""
    if not rows:
        return None
    k = int(c["in_a_row"])
    newest = rows[-max(1, k):]
    hist = [v for t, v, _u in rows[:-len(newest)] if t >= now - timedelta(days=float(c["window_days"]))] if len(rows) > len(newest) else []
    if len(hist) < int(c["min_history"]):
        return None
    med = statistics.median(hist)
    if med <= 0:
        return None
    t, v, url = rows[-1]
    if v < float(c["ratio"]) * med:
        return {"reel": url, "views": v, "median": med, "why": f"{int(v)} views at {c['age_key']} h vs her {int(med)} median "
                f"({v / med:.0%}, under {float(c['ratio']):.0%})"}
    if len(newest) >= k and all(x[1] < float(c["ratio_in_a_row"]) * med for x in newest):
        return {"reel": url, "views": v, "median": med, "why": f"{k} Reels in a row under {float(c['ratio_in_a_row']):.0%} of her "
                f"{int(med)} median at {c['age_key']} h"}
    return None


# ------------------------------------------------------------------ live inputs (hooks in tests)
def _profiles() -> list:
    if "profiles" in HOOKS:
        return HOOKS["profiles"]()
    import funnels as F
    return [p for p in F.profiles(include_archived=False, include_bonus=False) if isinstance(p, dict) and p.get("id")
            and not p.get("archived") and not p.get("discarded")]


def _is_ig(p: dict) -> bool:
    pid, lab = str(p.get("id") or "").lower(), str(p.get("label") or "").lower()
    return (pid.startswith("ig_") or pid.startswith("instagram") or "@" in lab) and not pid.startswith(("fb", "facebook", "bonus"))


def _reads() -> dict:
    if "reads" in HOOKS:
        return HOOKS["reads"]()
    try:
        return json.loads((STATE / "zernio_reel_reads.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _camps() -> list:
    if "camps" in HOOKS:
        return HOOKS["camps"]()
    import state as S
    return [c for c in S.get_campaigns() if isinstance(c, dict)]


def _status_of(p: dict, now: datetime) -> dict:
    if "status_of" in HOOKS:
        return HOOKS["status_of"](p, now)
    import post_switch as PS
    return PS.status_of(p, now)


def _void(test_id: str, why: str) -> str:
    if "void" in HOOKS:
        return HOOKS["void"](test_id, why)
    import test_close as TC
    TC.write_no_result(test_id, f"{VOID_BASIS}: {why}"[:500], "rule R-ACCOUNT-HEALTH (account limited)")
    return f"{test_id}: NO_RESULT"


def _task(account: str, label: str, st: dict, key: str) -> str | None:
    if "task" in HOOKS:
        return HOOKS["task"](account, label, st, key)
    import auto_verdict as AV
    ev = st.get("evidence") or st.get("screenshot") or st.get("note") or ""
    r = AV._card("custom", "coo", f"Archive {label}", (f"The Account Status read of {label} ({st.get('at')}) says it is limited "
                 f"({st.get('line') or st.get('value')}). Archive it on Accounts; its tests closed as {VOID_BASIS!r} (never a fail) and "
                 f"posting is paused. Status screenshot / evidence: {ev}. {WORDS}")[:2000], "", key, True, links_ok=False)
    return (r or {}).get("id")


def _wake(account: str, label: str, why: str, key: str) -> bool:
    if "wake" in HOOKS:
        return HOOKS["wake"](account, label, why, key)
    import sensors_watch as SW
    return SW.oneoff(key, "chief", "cos_account_status", label, f"URGENT Account Status read for {label} now (ahead of the queue): {why}",
                     False)


# ------------------------------------------------------------------ the run
TEST_STAGES = ("account_qualification", "stage_a", "usr_repair", "pvr_repair", "stage_b", "c1", "c2", "production_usr_repair")


def running_tests(camps: list, account: str) -> list:
    """Open tests on the account (Production is volume, not a test: it stops with the posting pause and the archive)."""
    return [c["id"] for c in camps if c.get("profile_id") == account and not c.get("archived") and c.get("ofm_stage") in TEST_STAGES
            and not ((c.get("qualification_read") or {}).get("decision") or {}).get("value")]


def run(now: datetime | None = None, dry: bool = False) -> dict:
    now = now or _now()
    d = load()
    c = cfg(d)
    out = {"at": _iso(now), "opened": [], "asked": [], "limited": [], "voided": [], "tasks": [], "clean": [], "errors": []}
    reads = _reads()
    camps = None
    for p in _profiles():
        if not _is_ig(p):
            continue
        a = str(p["id"])
        label = "@" + str(p.get("label") or a).split("@")[-1].strip(" )") if "@" in str(p.get("label") or "") else str(p.get("label") or a)
        rec = d["accounts"].setdefault(a, {})
        try:
            st = _status_of(p, now)
            st_at = _ts((p.get("account_status") or {}).get("at") or st.get("at"))
            ep = rec.get("episode")
            # 1 the collapse opens an episode and asks for the urgent read (once per episode)
            if not ep and not rec.get("limited"):
                col = collapse(early_views(reads.get(a) or {}, str(c["age_key"])), now, c)
                if col:
                    ep = rec["episode"] = {"opened_at": _iso(now), **col, "asked": False}
                    out["opened"].append(a)
            if ep and not ep.get("asked"):
                key = f"acct_status_urgent:{a}:{ep['opened_at'][:16]}"
                if not dry:
                    _wake(a, label, ep["why"], key)
                ep["asked"], ep["ask_key"] = True, key
                out["asked"].append(a)
            # 2 the read: bad -> limited (void tests, Elle's task); clean after an episode -> the test goes on
            if st.get("bad"):
                read_key = str(st.get("at"))
                if rec.get("limited_read") != read_key:
                    camps = camps if camps is not None else _camps()
                    vo = []
                    for tid in running_tests(camps, a):
                        vo.append(tid if dry else _void(tid, st.get("line") or "account limited"))
                    tkey = f"archive-limited-{a}-{read_key[:19]}"
                    tid_task = None if dry else _task(a, label, {**(p.get("account_status") or {}), "line": st.get("line")}, tkey)
                    rec.update(limited=True, limited_read=read_key, limited_at=_iso(now), voided=vo, elle_task=tid_task,
                               line=st.get("line"))
                    rec.pop("episode", None)
                    out["limited"].append(a)
                    out["voided"] += vo
                    out["tasks"].append(tid_task or f"(would) Archive {label}")
            elif st.get("clean"):
                if ep and st_at and st_at >= (_ts(ep["opened_at"]) or now):
                    rec.setdefault("history", []).append({**ep, "closed_at": _iso(now), "result": "clean: the test goes on"})
                    rec["history"] = rec["history"][-20:]
                    rec.pop("episode", None)
                    out["clean"].append(a)
                if rec.get("limited"):
                    rec.update(limited=False, cleared_at=_iso(now))
        except Exception as exc:  # noqa: BLE001  one account never stops the others; said in the report
            out["errors"].append((a, f"{type(exc).__name__}: {str(exc)[:200]}"))
    d["last_run"] = {k: (len(v) if isinstance(v, list) else v) for k, v in out.items()}
    if not dry:
        _save(d)
    return out


if __name__ == "__main__":
    print(json.dumps(run(dry="--dry" in sys.argv), indent=1, default=str))
