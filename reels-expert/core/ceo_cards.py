"""ceo-cards-1111 (PC Claude 2026-11-11; Vincent: "add those from yours" = the six CEO questions under the bird's-eye picture).
Six small cards on Conquer's CEO view, each ONE verdict + at most 4 rows. No new numbers: every value is read from a record
that already exists (named per card). Pure builders (tested on stubs) + get(), which never makes the page wait.

  forecast  Will we hit the goal?      report goal (Stacked NET, calendar month) + state/revenue_daily.json
  learned   What did we learn?         core/tests_report results (the Tests section's own list)
  money     Is the money healthy?      core/money_views.spend() (profit, spend, Reel cost)
  slow      Who is waited on?          state/stuck_watch.json (people + bots holding asks)
  runout    What runs out next?        report source rows, state/account_pool.json, the spend caps
  fixes     Did the last fix work?     state/change_log.json (one number judges each change)

A card whose source cannot be read is grey and says "Not read": never a made-up number, never green."""
from __future__ import annotations

import calendar
import json
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
ICT = timezone(timedelta(hours=7))
TTL = 300
_LOCK = threading.Lock()
_MEMO: dict = {}
_BUSY: set = set()
RANK = {"red": 0, "yellow": 1, "grey": 2, "none": 3, "green": 4}


def _usd(v) -> str:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return "?"
    return ("-" if f < 0 else "") + "$" + f"{abs(f):,.0f}"


def _cut(s, n=64) -> str:
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0] + "…"


def _card(key, title, verdict, tone, rows=None, note="", link="", spark=None) -> dict:
    return {"key": key, "title": title, "verdict": verdict, "tone": tone, "rows": (rows or [])[:4], "note": note, "link": link, "spark": spark}


def _none(key, title, why="Not read") -> dict:
    return _card(key, title, why, "grey")


def _row(label, value, tone="none") -> dict:
    return {"l": str(label), "v": str(value), "tone": tone}


def _age(h) -> str:
    try:
        h = float(h)
    except (TypeError, ValueError):
        return "?"
    return f"{h / 24:.0f} days" if h >= 48 else f"{h:.0f} h"


# ------------------------------------------------------------------------------------------------ 1. forecast
def forecast(goal_month: dict | None, rev_days: list | None, now: datetime) -> dict:
    """Straight line from this month so far (a GUESS, said on the card): where the month ends, and what each day must bring."""
    T = "Will we hit the goal?"
    g = goal_month or {}
    try:
        actual, target = float(g["actual"]), float(g["target"])
    except (KeyError, TypeError, ValueError):
        return _none("forecast", T, "NET or the month goal is not read")
    loc = now.astimezone(ICT)
    days = calendar.monthrange(loc.year, loc.month)[1]
    gone = (loc.day - 1) + (loc.hour * 60 + loc.minute) / 1440
    left = max(0.0, days - gone)
    if gone < 1 or target <= 0:
        return _card("forecast", T, "Too early in the month to project", "grey", [_row("NET so far", _usd(actual)), _row("Goal", _usd(target))])
    end = actual / gone * days
    tone = "green" if end >= target else ("yellow" if end >= 0.7 * target else "red")
    rows = [_row("Month ends at this pace", f"{_usd(end)} of {_usd(target)}", tone),
            _row("Needed per day from now", _usd(max(0.0, target - actual) / left) if left >= 0.5 else "month is over"),
            _row("Per day so far", _usd(actual / gone))]
    by = {d.get("date"): d.get("usd") for d in rev_days or [] if isinstance(d, dict)}
    spark = []
    for i in range(14, 0, -1):
        day = (loc - timedelta(days=i)).date().isoformat()
        spark.append({"d": day[5:], "v": by.get(day)})
    if any(p["v"] is not None for p in spark[-7:]):
        rows.append(_row("Last 7 days", _usd(sum(float(p["v"] or 0) for p in spark[-7:]))))
    word = "On pace" if tone == "green" else f"Ends {_usd(target - end)} short"
    return _card("forecast", T, f"{word}: {_usd(end)} of {_usd(target)}", tone, rows, "Straight line from this month so far. A guess, not a promise.",
                 "#money/fans", spark if any(p["v"] for p in spark) else None)


# ------------------------------------------------------------------------------------------------ 2. learned
def learned(tests: dict | None) -> dict:
    T = "What did we learn?"
    if not isinstance(tests, dict) or "results" not in tests:
        return _none("learned", T, "Test results are not read")
    res = [r for r in tests.get("results") or [] if isinstance(r, dict)]
    days = tests.get("window_days") or 7
    if not res:
        return _card("learned", T, f"No Test was decided in the last {days} days", "yellow",
                     [_row("Running now", len(tests.get("ongoing") or [])), _row("Planned", len(tests.get("planned") or []))],
                     "Nothing decided = nothing learned yet.", "#tests")
    tone_of = {"passing": "green", "passed": "green", "winning": "green", "failing": "red", "failed": "red"}
    rows = []
    for r in res[:3]:
        name = " · ".join(x for x in (r.get("stage_label"), _cut(r.get("cluster") or r.get("account"), 34)) if x)
        rows.append(_row(name, r.get("verdict_word") or "Decided", tone_of.get(str(r.get("verdict")), "none")))
    nxt = (res[0].get("next_test") or {}).get("label")
    if nxt:
        rows.append(_row("Next", _cut(nxt, 44)))
    good = sum(1 for r in res if tone_of.get(str(r.get("verdict"))) == "green")
    bad = sum(1 for r in res if tone_of.get(str(r.get("verdict"))) == "red")
    return _card("learned", T, f"{len(res)} decided in {days} days: {good} worked, {bad} did not", "none", rows, _cut(res[0].get("outcome"), 90), "#tests")


# ------------------------------------------------------------------------------------------------ 3. money
def money(spend: dict | None) -> dict:
    T = "Is the money healthy?"
    p = (spend or {}).get("profit") or {}
    try:
        net, sp, profit = float((p.get("net") or {}).get("net")), float(p.get("spend")), float(p.get("profit"))
    except (TypeError, ValueError):
        return _none("money", T, "The money view is not read")
    tone = "green" if profit >= 0 else "red"
    rows = [_row("NET this month", _usd(net)), _row("Spend this month", _usd(sp), "none")]
    try:
        rows.append(_row("of it monthly bills", _usd(float(p.get("bills")))))
    except (TypeError, ValueError):
        pass
    r = (spend or {}).get("reels") or {}
    if r.get("finished") and r.get("hf_credits_per_reel") is not None:
        rows.append(_row("One finished Reel", f"{float(r['hf_credits_per_reel']):,.0f} Higgsfield credits"))
    un = [x for x in ((spend or {}).get("coverage") or {}).get("untracked") or [] if "kling" not in str(x).lower()]
    return _card("money", T, ("Profit " if profit >= 0 else "Loss ") + _usd(abs(profit)) + " this month", tone, rows,
                 ("Spend is a floor: " + ", ".join(str(x) for x in un[:3]) + " not counted.") if un else "", "#money/spend")


# ------------------------------------------------------------------------------------------------ 4. slow
BOT_NAME = {"chief": "COS", "producer": "Producer", "analyst": "Analyst", "strategist": "Strategist", "publisher": "Publisher", "growth": "Growth"}


def slow(stuck: dict | None, now: datetime) -> dict:
    """Who work waits on, longest first. People: stuck_watch 'people'; bots: the asks they hold that do not wait on a person."""
    T = "Who is waited on?"
    if not isinstance(stuck, dict) or not stuck.get("at"):
        return _none("slow", T, "The stuck-work watch is not read")
    try:
        age_h = (now - datetime.fromisoformat(str(stuck["at"]).replace("Z", "+00:00"))).total_seconds() / 3600
    except ValueError:
        age_h = 99
    if age_h > 3:
        return _none("slow", T, f"The stuck-work watch has not run for {age_h:.0f} h")
    rows = []
    for who, items in (stuck.get("people") or {}).items():
        its = [x for x in items or [] if isinstance(x, dict) and x.get("n")]
        if its:
            old = max((float(x.get("oldest_h") or 0) for x in its), default=0)
            top = max(its, key=lambda x: float(x.get("oldest_h") or 0))
            rows.append((old, f"{who}: {sum(int(x.get('n') or 0) for x in its)} waiting", _cut(top.get("what"), 40)))
    bots: dict = {}
    for a in stuck.get("asks") or []:
        if isinstance(a, dict) and not a.get("waits_on_person"):
            b = bots.setdefault(str(a.get("bot")), [0, 0.0])
            b[0] += 1
            b[1] = max(b[1], float(a.get("age_h") or 0))
    for b, (n, old) in bots.items():
        rows.append((old, f"{BOT_NAME.get(b, b.capitalize())}: {n} asks held", ""))
    if not rows:
        return _card("slow", T, "Nobody is waited on", "green")
    rows.sort(key=lambda r: -r[0])
    tone = "red" if rows[0][0] >= 48 else ("yellow" if rows[0][0] >= 24 else "green")
    out = [_row(lbl, _age(old), "red" if old >= 48 else ("yellow" if old >= 24 else "none")) for old, lbl, _ in rows]
    return _card("slow", T, f"Longest wait: {rows[0][1].split(':')[0]}, {_age(rows[0][0])}", tone, out,
                 (rows[0][2] and f"Oldest: {rows[0][2]}.") or "", "#inbox")


# ------------------------------------------------------------------------------------------------ 5. runs out
def runout(src_rows: list | None, pool: dict | None, caps: dict | None) -> dict:
    T = "What runs out next?"
    rows = []
    for r in src_rows or []:
        try:
            wks = float(r.get("weeks_left"))
        except (TypeError, ValueError):
            continue
        rows.append((wks * 7, _row(f"{r.get('cluster')} sources", f"{wks * 7:.0f} days left", "red" if wks < 1 else ("yellow" if wks < 2 else "green"))))
    if isinstance(pool, dict) and pool.get("target") is not None and pool.get("ready") is not None:
        rd, tg = int(pool.get("ready") or 0), int(pool.get("target") or 0)
        rows.append((0 if rd == 0 else 30 if rd < tg else 999, _row("Spare accounts", f"{rd} of {tg} ready", "red" if rd == 0 and tg else ("yellow" if rd < tg else "green"))))
    for k, lbl in (("day", "Spend cap today"), ("month", "Spend cap this month")):
        c = (caps or {}).get(k) or {}
        try:
            used, cap = float(c.get("used")), float(c.get("cap"))
        except (TypeError, ValueError):
            continue
        share = used / cap if cap else 0
        rows.append((999 if share < 0.8 else (3 if share < 1 else 0), _row(lbl, f"{_usd(used)} of {_usd(cap)}", "red" if share >= 1 else ("yellow" if share >= 0.8 else "green"))))
    if not rows:
        return _none("runout", T, "Sources, spares and caps are not read")
    rows.sort(key=lambda r: (RANK.get(r[1]["tone"], 3), r[0]))
    worst = rows[0][1]
    tone = worst["tone"] if worst["tone"] in ("red", "yellow") else "green"
    return _card("runout", T, f"{worst['l']}: {worst['v']}" if tone != "green" else "Nothing is close to running out", tone, [r[1] for r in rows], "", "#sourcing")


# ------------------------------------------------------------------------------------------------ 6. fixes
def fixes(log: dict | None, now: datetime) -> dict:
    T = "Did the last fix work?"
    ch = [c for c in (log or {}).get("changes") or [] if isinstance(c, dict)]
    if not isinstance(log, dict):
        return _none("fixes", T, "The change log is not read")
    if not ch:
        return _card("fixes", T, "No change is on record", "grey", [], "A change is judged by one number, read on a set date.")
    ch.sort(key=lambda c: str(c.get("at") or ""), reverse=True)
    rows, bad, good, wait = [], 0, 0, 0
    for c in ch:
        v = str(c.get("verdict") or "")
        if v == "did not help":
            bad += 1
            tone, val = "red", f"did not help ({c.get('baseline')} to {c.get('value_at_read')})"
        elif v == "helped":
            good += 1
            tone, val = "green", f"helped ({c.get('baseline')} to {c.get('value_at_read')})"
        elif v:
            tone, val = "none", v
        else:
            wait += 1
            try:
                due = datetime.fromisoformat(str(c.get("read_on")).replace("Z", "+00:00")).astimezone(ICT)
                val = f"read on {due:%b} {due.day}"
            except ValueError:
                val = "waiting"
            tone = "none"
        rows.append((RANK.get(tone, 3), _row(_cut(c.get("what"), 46), val, tone)))
    rows.sort(key=lambda r: r[0])
    tone = "red" if bad else ("green" if good else "grey")
    verdict = f"{bad} did not help" if bad else (f"{good} helped" if good else f"{wait} waiting for their read date")
    if bad and good:
        verdict = f"{good} helped, {bad} did not"
    return _card("fixes", T, verdict, tone, [r[1] for r in rows], "Undo or retry a change that did not help." if bad else "")


# ------------------------------------------------------------------------------------------------ 7. the market (studio-1112)
def market(mb: dict | None, score: dict | None, packs: list | None, live: bool) -> dict:
    """The outer loop that feeds the content loops (Imperium: the market is the environment). The Market bot's newest memo (top bet,
    crowding), its own score (bets judged by our Stage A reads) and how fresh its feed is. Proposals only: people decide."""
    T = "What is the market doing?"
    if mb is None:
        return _none("market", T, "The market record is not read")
    memos = mb.get("memos") or {}
    m = memos[max(memos)] if memos else None
    rows = []
    if packs is not None:
        fresh = sum(1 for p in packs if not p.get("feed_stale"))
        rows.append(_row("Creators watched", f"{fresh} of {len(packs)} fresh", "green" if packs and fresh * 2 >= len(packs) else "yellow"))
    if score:
        rows.append(_row("Bot's bets in Stage A", f"{score['backed']['pass_pct']}% pass vs {score['other']['pass_pct']}%" if score.get("enough")
                         else f"score after 3+ judged each side ({score['backed']['n']} vs {score['other']['n']})",
                         ("green" if score.get("verdict") == "beats the rest" else "red") if score.get("enough") else "none"))
    if not m:
        return _card("market", T, "No market memo yet", "grey", rows,
                     "" if live else "The Market bot starts after Monday's release window.", "#workshop")
    bets = m.get("bets") or []
    for b in bets[:2]:
        rows.insert(0, _row(f"Bet: {b.get('kind')} {b.get('target')}", f"n {b.get('n')}"))
    if m.get("crowding"):
        rows.append(_row("Getting crowded", _cut(m["crowding"], 40), "yellow"))
    return _card("market", T, _cut(m.get("changed") or (f"Top bet: {bets[0]['kind']} {bets[0]['target']}" if bets else "Memo written"), 90),
                 "none", rows, f"Week {m.get('week')}. The bot proposes; you decide.", "#workshop")


# ------------------------------------------------------------------------------------------------ 8. Stage A picks (studio-1112)
def stage_a(boards: dict | None) -> dict:
    """Where the outer loops hand off to the content loops: each model's next Stage A picks (core/tests_board), who proposed them,
    and picks that repeat a cluster already running on another of her accounts."""
    T = "What do we test next?"
    if not boards:
        return _none("stage_a", T, "The Tests board is not read")
    rows, picks, mine, rep, building = [], 0, 0, 0, False
    for name, b in boards.items():
        if not isinstance(b, dict) or b.get("building"):
            building = True
            rows.append(_row(name, "reading…"))
            continue
        L = b.get("lanes") or []
        nx = [l for l in L if l.get("pick")]
        run = sum(1 for l in L if l.get("state") == "stage_a")
        r = sum(1 for l in nx if (l["pick"].get("in_use") or []))
        picks, mine, rep = picks + len(nx), mine + sum(1 for l in nx if l["pick"].get("source") == "person"), rep + r
        rows.append(_row(name, f"{run} running · {len(nx)} next" + (f" · {r} repeat" if r else ""), "yellow" if r else "none"))
    if building and not picks:
        return _card("stage_a", T, "Reading the Tests board", "grey", rows, "", "#workshop")
    tone = "yellow" if rep else ("green" if picks and mine == picks else "none")
    verdict = f"{picks} next pick{'s' if picks != 1 else ''}, {mine} yours" + (f", {rep} repeat a running cluster" if rep else "")
    return _card("stage_a", T, verdict, tone, rows, "No tap = the shown pick starts by itself. Your pick goes first.", "#workshop")


def build(rep: dict | None, spend: dict | None, stuck: dict | None, log: dict | None, tests: dict | None, rev: dict | None,
          pool: dict | None, now: datetime | None = None, mkt: dict | None = None, boards: dict | None = None) -> dict:
    """Pure: the cards from already-loaded records. One failing card never blanks the others."""
    now = now or datetime.now(timezone.utc)
    rep = rep or {}
    mkt = mkt or {}
    jobs = (("forecast", "Will we hit the goal?", lambda: forecast((rep.get("goal") or {}).get("month"), (rev or {}).get("days"), now)),
            ("stage_a", "What do we test next?", lambda: stage_a(boards)),
            ("market", "What is the market doing?", lambda: market(mkt.get("view"), mkt.get("score"), mkt.get("packs"), bool(mkt.get("live")))),
            ("slow", "Who is waited on?", lambda: slow(stuck, now)),
            ("runout", "What runs out next?", lambda: runout((rep.get("source_alert") or {}).get("rows"), pool, (spend or {}).get("caps"))),
            ("money", "Is the money healthy?", lambda: money(spend)),
            ("learned", "What did we learn?", lambda: learned(tests)),
            ("fixes", "Did the last fix work?", lambda: fixes(log, now)))
    cards = []
    for key, title, fn in jobs:
        try:
            cards.append(fn())
        except Exception as exc:  # noqa: BLE001
            cards.append(_none(key, title, f"Could not be built ({type(exc).__name__})"))
    return {"v": 1, "at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "cards": cards}


def _j(name):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _live() -> dict:
    import sys
    import morning_report as MR
    try:
        import money_views as MV
        spend = MV.spend()
    except Exception:  # noqa: BLE001
        spend = None
    tests = None
    try:   # the Tests section's own cached list lives in the dashboard process (dashboard.app._push_tests)
        fn = getattr(sys.modules.get("__main__"), "_push_tests", None)
        tests = fn() if fn else None
    except Exception:  # noqa: BLE001
        tests = None
    mkt = {}
    try:   # studio-1112: the market record (core/market_bot, market_pack) and whether the Market bot can be woken yet
        import market_bot as MB
        import market_pack as MP
        import wake_config as WC
        mkt = {"view": MB.view(), "score": MB.judge_bets(), "packs": MP.watched(), "live": bool((WC.endpoint("market") or {}).get("url"))}
    except Exception:  # noqa: BLE001
        mkt = {}
    boards = None
    try:   # studio-1112: each live model's Tests board (core/tests_board, cached, never waits)
        import models as M
        import tests_board as TB
        boards = {m.get("name") or mid: TB.cached(mid) for mid, m in M.load()["models"].items() if m.get("status") in ("live", "launching")}
    except Exception:  # noqa: BLE001
        boards = None
    return build(MR.cached("Vincent"), spend, _j("stuck_watch.json"), _j("change_log.json") or ({} if not (STATE / "change_log.json").exists() else None),
                 tests, _j("revenue_daily.json"), _j("account_pool.json"), mkt=mkt, boards=boards)


def get() -> dict | None:
    """Conquer's entry: the last cards at once, a fresh set built in the background every 5 min. None until the first set."""
    now = time.time()
    with _LOCK:
        hit = _MEMO.get("v")
        start = not (hit and now - hit[0] < TTL) and "v" not in _BUSY
        if start:
            _BUSY.add("v")

    def run():
        try:
            d = _live()
            with _LOCK:
                _MEMO["v"] = (time.time(), d)
        except Exception:  # noqa: BLE001  the old cards stay
            pass
        finally:
            with _LOCK:
                _BUSY.discard("v")
    if start:
        threading.Thread(target=run, daemon=True, name="ceo-cards").start()
    with _LOCK:
        hit = _MEMO.get("v")
    return hit[1] if hit else None
