"""Scrape triggers (C-SL01, Vincent Dec 1 2026: "lets turn it into auto scraping when theres trigger, trigger 1 is every 4 weeks" +
"put that on the list").

Starts the EXISTING bounded market round (core/apify_intake.market_round) when a trigger fires. Nothing here reads Instagram or buys
anything itself: it decides WHEN a round runs and WHICH creators it reads first; the round keeps its own caps, lock and round log
(apify_usage.json "rounds").

Triggers (one row each on every run; priority 1 is served first):
  1 low_stock      a vertical in Production (cluster_bank.main_posting) has under STOCK_WEEKS of stock: supply_need.json weeks_left,
                   the measure the Board already shows (fresh source uses / the posting pace on record, need_week 14 = R-PACE 2 Reels
                   a day per Production vertical). Not re-measured here. Targets: the creators behind that vertical's usable sources
                   (cluster_bank.sources), most sources first.
  2 views_falling  trigger D: views under the frozen baseline in 2 Production windows of 9 in a row, as next_test.production_notes
                   records it on production_health.build (pm-001). Targets: the creators behind that vertical.
  3 new_model      a live model (cluster_bank.live_models) with no full round since she was added (her record's "created" or her
                   newest status change in models.json log; the founding model has neither and is not new).
  4 few_untested   a live model has under UNTESTED_MIN approved verticals (verticals.verticals) in the bank (cluster_bank.in_bank)
                   with no test for her yet (cluster_bank.squares cell "not tried" or "next first test").
  5 every_4_weeks  EVERY_DAYS since the last FULL round that read anyone, or, before any round, since competitor scraping was
                   switched off (upstream.json switch_log: the scheduled scrape read the whole market until then).
Round shape: the top firing trigger decides it: a target list (1, 2) or a full round (3, 4, 5: targets None, round_plan's own order,
the creators behind the verticals and the open piles). Every firing trigger of that shape is served by the round (lists merged, taking
turns, most urgent first); a trigger of the other shape waits for a later run (its guard is not used).
Guards: ONE market round per run (a run lock, and one call); each trigger at most once in REPEAT_DAYS (armed BEFORE the round starts,
so a round cut off half-way never repeats; un-armed only when the round refused cleanly and bought nothing; the round log's
"[triggers: ...]" tag keeps the guard if this file is lost); max_usd ROUND_MAX_USD (market_round's own cap, TARGET $1.50, is lower
and wins: a caller may only lower it) and its month cap (market_round_month_usd, TARGET $20); never live while market_round would
refuse (its dry plan reads nobody, the month cap, or Apify cannot run); a round the day's Apify cap would cut short waits for a new
day (a cut round would use up the trigger's 7 days on a fraction of the read); a part whose data cannot be read never fires.
Off switch: state/upstream.json settings.scrape_triggers. Absent, anything but exactly true, or unreadable = off: evaluate, log
"would fire", and only ever ask market_round for its dry plan.
File: state/scrape_triggers.json (this module is its one writer): {"served": {trigger: iso}, "log": [one line per live run, last
LOG_KEEP]}, written atomically. dry writes nothing.
CLI: python -m core.scrape_triggers dry   read only: today's rows, the round it would start and its plan; writes nothing
     python -m core.scrape_triggers run   what the hourly hook calls (run(dry=False)): logs; a live round only with the switch on
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
STATE = Path(os.environ.get("SCRAPE_TRIGGERS_STATE_DIR") or ROOT / "state")

EVERY_DAYS = 28          # Vincent Dec 1: "trigger 1 is every 4 weeks"
STOCK_WEEKS = 3.0        # TARGET (C-SL01): under 3 weeks of stock in a Production vertical
STOCK_STALE_H = 3        # GUESS: supply_need.json is rewritten hourly; older than 3 h = stock unknown (never fires on old data)
UNTESTED_MIN = 2         # TARGET (C-SL01): fewer than 2 untested verticals for a model
UNTESTED_CELLS = ("not tried", "next first test")   # cluster_bank.squares: no test for her on it yet
REPEAT_DAYS = 7          # TARGET (C-SL01): the same trigger at most once in 7 days
ROUND_MAX_USD = 2.0      # TARGET (C-SL01): $2 a round asked; market_round_max_usd ($1.50) is lower and wins
LOG_KEEP = 200
SETTING = "scrape_triggers"
BY = "server (scrape triggers)"
PRIORITY = ("low_stock", "views_falling", "new_model", "few_untested", "every_4_weeks")
TAG = re.compile(r"\[triggers: ([a-z_0-9,]+)\]")
DAY_CAP = "the day's Apify dollars left"   # market_round's cap_from words for the day's cap (the one cap that frees up by itself)
INPUTS_HOOK = None       # tests: fn(now) -> the inputs dict gather() makes
ROUND_HOOK = None        # tests: fn(**kw) -> what apify_intake.market_round returns
APIFY_STATE_HOOK = None  # tests: fn() -> {"on", "why"} (apify_intake.state)


class Unreadable(RuntimeError):
    """state/scrape_triggers.json is there but cannot be read: hold (no round, no write) until a person looks."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts(v) -> float | None:
    if v is None or v == "" or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()


def _day(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d")


def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _read(p: Path, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _file() -> Path:
    return STATE / "scrape_triggers.json"


def switch_on(state_dir: Path | None = None) -> bool:
    """The ONE off switch: upstream.json settings.scrape_triggers exactly true. Read fresh on every call."""
    try:
        d = json.loads((Path(state_dir or STATE) / "upstream.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    s = d.get("settings") if isinstance(d, dict) else None
    return isinstance(s, dict) and s.get(SETTING) is True


def _interleave(lists: list) -> list:
    """Round-robin merge, first list first, each creator once."""
    out, seen = [], set()
    for i in range(max((len(x) for x in lists), default=0)):
        for x in lists:
            if i < len(x) and x[i] and x[i] not in seen:
                seen.add(x[i])
                out.append(x[i])
    return out


def _creators(rows: list) -> list:
    cnt = Counter(r.get("creator") for r in rows or [] if isinstance(r, dict) and r.get("creator"))
    return [h for h, _ in sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))]


def _row(tid: str, fire: bool, why: str, targets=None, counts=None, state: str | None = None) -> dict:
    return {"id": tid, "priority": PRIORITY.index(tid) + 1, "fire": bool(fire), "state": state or ("fires" if fire else "quiet"),
            "why": why, "targets": (list(targets) if isinstance(targets, list) else None) if fire else None, "counts": counts or {}}


# ------------------------------------------------------------------ the five triggers (pure)
def _low_stock(inp: dict, err: dict, n: float) -> dict:
    if err.get("production"):
        return _row("low_stock", False, f"stock unknown ({err['production']})", state="unknown")
    prod = inp.get("production") or {}
    if not prod:
        return _row("low_stock", False, "no vertical in Production")
    at = _ts(inp.get("stock_at"))
    if at is None or n - at > STOCK_STALE_H * 3600:
        age = "missing" if at is None else f"{(n - at) / 3600:.1f} h old"
        return _row("low_stock", False, f"stock unknown: supply_need.json is {age} (limit {STOCK_STALE_H} h)", state="unknown")
    counts = {v: _num((p or {}).get("weeks_left")) for v, p in sorted(prod.items())}
    unknown = [v for v, w in counts.items() if w is None]
    low = sorted((w, v) for v, w in counts.items() if w is not None and w < STOCK_WEEKS)
    tail = f"; stock unknown for {', '.join(unknown)}" if unknown else ""
    if not low:
        have = ", ".join(f"{v} {w:.1f}" for v, w in counts.items() if w is not None)
        return _row("low_stock", False, f"no Production vertical under {STOCK_WEEKS:g} weeks of stock ({have or 'none known'}){tail}",
                    counts=counts)
    parts = [f"{v}: {w:.1f} weeks of stock left ({prod[v].get('fresh')} source uses at {prod[v].get('need_week')} Reels a week, "
             f"{prod[v].get('usable')} usable sources)" for w, v in low]
    tg = _interleave([list(prod[v].get("creators") or []) for _, v in low])
    return _row("low_stock", True, "; ".join(parts) + ("" if tg else " (no creators known behind it: a full round)") + tail,
                tg or None, counts)


def _views_falling(inp: dict, err: dict) -> dict:
    if err.get("falling"):
        return _row("views_falling", False, f"Production views unknown ({err['falling']})", state="unknown")
    rows = [x for x in inp.get("falling") or [] if isinstance(x, dict)]
    if not rows:
        return _row("views_falling", False, "no Production account has views under its baseline in 2 windows of 9 in a row")
    why = "; ".join(f"{x.get('handle') or x.get('account')} on {x.get('vertical') or 'an unmapped vertical'}: views under the frozen "
                    f"baseline in {x.get('run')} Production windows of 9 in a row" for x in rows)
    tg = _interleave([list(x.get("creators") or []) for x in rows])
    return _row("views_falling", True, why + ("" if tg else " (no creators known behind it: a full round)"), tg or None,
                {"accounts": len(rows)})


def _new_model(inp: dict, err: dict, full: list) -> dict:
    if err.get("models"):
        return _row("new_model", False, f"models unknown ({err['models']})", state="unknown")
    new, counts = [], {}
    for mid, m in sorted((inp.get("models") or {}).items()):
        a = _ts((m or {}).get("added_at"))
        counts[mid] = _day(a) if a else None
        if a is not None and not any(t >= a for t in full):
            new.append(f"{(m or {}).get('name') or mid} (added {_day(a)})")
    if new:
        return _row("new_model", True, "no full market round since " + ", ".join(new) + " was added", None, counts)
    return _row("new_model", False, "every live model has had a full round since she was added (the founding model has no added date)",
                counts=counts)


def _few_untested(inp: dict, err: dict) -> dict:
    if err.get("untested"):
        return _row("few_untested", False, f"untested verticals unknown ({err['untested']})", state="unknown")
    u = inp.get("untested") or {}
    if not u:
        return _row("few_untested", False, "no live model", state="unknown")
    counts = {mid: len((r or {}).get("untested") or []) for mid, r in sorted(u.items())}
    short = [(mid, r or {}) for mid, r in sorted(u.items()) if counts[mid] < UNTESTED_MIN]
    words = "; ".join(f"{r.get('name') or mid}: {counts[mid]} untested vertical(s) in the bank ({', '.join(r.get('untested') or []) or 'none'}"
                      f" of {len(r.get('bank') or [])} in the bank)" for mid, r in (short or sorted(u.items())))
    if short:
        return _row("few_untested", True, words + f"; needs {UNTESTED_MIN}", None, counts)
    return _row("few_untested", False, words, counts=counts)


def _every_4_weeks(inp: dict, err: dict, n: float, full: list) -> dict:
    if err.get("rounds"):
        return _row("every_4_weeks", False, f"round log unknown ({err['rounds']})", state="unknown")
    last = full[-1] if full else None
    off = _ts(inp.get("switch_off_at"))
    anchor = max([t for t in (last, off) if t is not None], default=None)
    if anchor is None:
        return _row("every_4_weeks", True, "no full market read on record (no full round, no switch-off date)")
    days = (n - anchor) / 86400
    src = "the last full market round" if anchor == last else "competitor scraping was switched off"
    fire = days >= EVERY_DAYS
    why = f"{days:.1f} days since {src} ({_day(anchor)}); due every {EVERY_DAYS} days"
    return _row("every_4_weeks", fire, why + ("" if fire else f", next on {_day(anchor + EVERY_DAYS * 86400)}"), None,
                {"days": round(days, 1)})


def evaluate(inputs: dict, now: datetime) -> list[dict]:
    """Pure. Every trigger's row in priority order: {id, priority, fire, state (fires | quiet | unknown), why, targets, counts}.
    targets: a list of creators (read in that order) or None (a full round). Missing data is unknown, never a fire."""
    inp = inputs if isinstance(inputs, dict) else {}
    err = inp.get("errors") or {}
    n = now.timestamp()
    full = sorted(t for t in (_ts(r.get("at")) for r in inp.get("rounds") or []
                              if isinstance(r, dict) and r.get("targets") is None and int(r.get("creators") or 0) >= 1) if t is not None)
    return [_low_stock(inp, err, n), _views_falling(inp, err), _new_model(inp, err, full), _few_untested(inp, err),
            _every_4_weeks(inp, err, n, full)]


def served_at(doc: dict | None, rounds: list | None) -> dict:
    """{trigger: iso} of the last round each trigger was served by: this file's record, else the round log's tag."""
    out = dict((doc or {}).get("served") or {})
    for r in rounds or []:
        if not isinstance(r, dict) or r.get("by") != BY:
            continue
        m = TAG.search(str(r.get("reason") or ""))
        t = _ts(r.get("at"))
        if not m or t is None:
            continue
        for k in m.group(1).split(","):
            if t > (_ts(out.get(k)) or 0):
                out[k] = r.get("at")
    return out


def choose(rows: list, served: dict, now: datetime) -> dict:
    """Pure. The one round this run: {"top", "shape" (list | full), "serve", "targets", "wait", "held"}; top None = no round."""
    n, held, ready = now.timestamp(), {}, []
    for r in sorted((r for r in rows if r.get("fire")), key=lambda r: r["priority"]):
        t = _ts(served.get(r["id"]))
        if t is not None and n - t < REPEAT_DAYS * 86400:
            held[r["id"]] = f"served {(n - t) / 86400:.1f} days ago (at most once in {REPEAT_DAYS} days)"
            continue
        ready.append(r)
    if not ready:
        return {"top": None, "shape": None, "serve": [], "targets": None, "wait": [], "held": held}
    is_list = isinstance(ready[0]["targets"], list)
    serve = [r for r in ready if isinstance(r["targets"], list) == is_list]
    return {"top": ready[0]["id"], "shape": "list" if is_list else "full", "serve": [r["id"] for r in serve],
            "targets": _interleave([r["targets"] for r in serve]) if is_list else None,
            "wait": [r["id"] for r in ready if r not in serve], "held": held}


# ------------------------------------------------------------------ live inputs (read only)
def gather(now: datetime) -> dict:
    """The live inputs, read only. A part that cannot be read goes into errors (its trigger is unknown); the rest go on."""
    if INPUTS_HOOK is not None:
        return INPUTS_HOOK(now)
    out = {"errors": {}, "rounds": [], "switch_off_at": None, "stock_at": None, "production": {}, "untested": {}, "models": {},
           "falling": []}

    def part(name, fn):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001  one unreadable part = that trigger unknown (never fires); the others still count
            out["errors"][name] = f"{type(exc).__name__}: {str(exc)[:160]}"

    def rounds():
        import apify_intake as AI
        out["rounds"] = [r for r in (AI.usage().get("rounds") or []) if isinstance(r, dict)]
        up = _read(STATE / "upstream.json", {}) or {}
        offs = [x.get("at") for x in (up.get("switch_log") or []) if isinstance(x, dict) and x.get("name") == "market_scrape"
                and x.get("now") is False and _ts(x.get("at"))]
        out["switch_off_at"] = max(offs, key=_ts) if offs else None
    part("rounds", rounds)
    try:
        import cluster_bank as CB
        inp = CB._live_inputs()
        md = inp.get("models")
        if md is None:
            import models as M
            md = M.load()
        live = CB.live_models(md)
    except Exception as exc:  # noqa: BLE001
        for k in ("production", "untested", "models", "falling"):
            out["errors"][k] = f"bank inputs: {type(exc).__name__}: {str(exc)[:140]}"
        return out

    def production():
        sn = _read(STATE / "supply_need.json", None)
        if not isinstance(sn, dict):
            raise ValueError("supply_need.json cannot be read")
        out["stock_at"] = sn.get("at")
        need = sn.get("clusters") or {}
        for vid in sorted(CB.main_posting(camps=inp.get("camps"))):
            rows = CB.sources(vid, inp)
            out["production"][vid] = {**{k: (need.get(vid) or {}).get(k) for k in ("weeks_left", "fresh", "need_week")},
                                      "usable": len(rows), "creators": _creators(rows)}

    def untested():
        import verticals as V
        st = inp.get("st") or {}
        bank = sorted((v for v in V.verticals() if CB.in_bank(v, st)), key=lambda c: (len(c), c))
        picks = _read(STATE / "cluster_choices.json", {}) or {}
        sq = CB.squares(inp.get("camps") or [], md, st, picks, inp.get("hold") or {}, {}, accounts=inp.get("accounts") or [])
        cells = {r.get("cluster"): r.get("cells") or {} for r in sq.get("rows") or []}
        for m in live:
            unt = [v for v in bank if ((((cells.get(v) or {}).get(m) or {}).get("state")) or "not tried") in UNTESTED_CELLS]
            out["untested"][m] = {"name": CB.model_name(m, md), "bank": bank, "untested": unt}

    def models():
        log = [x for x in md.get("log") or [] if isinstance(x, dict)]
        for m in live:
            rec = (md.get("models") or {}).get(m) or {}
            pat = re.compile(rf"^(new )?model {re.escape(m)}: .*\bstatus\b")
            ts = [t for t in [rec.get("created")] + [x.get("at") for x in log if pat.match(str(x.get("what") or ""))] if _ts(t)]
            out["models"][m] = {"name": CB.model_name(m, md), "added_at": max(ts, key=_ts) if ts else None}

    def falling():
        import production_health as PH
        import next_test as NT
        ph = PH.build(now=now)
        notes = [x for x in NT.production_notes(ph) if isinstance(x, dict) and x.get("kind") == "views_falling"]
        groups = {g.get("key"): g for g in ph.get("groups") or [] if isinstance(g, dict)}
        camps = {str(c.get("id")): c for c in inp.get("camps") or [] if isinstance(c, dict)}
        res = CB._resolver(inp.get("st") or {})
        for x in notes:
            g = groups.get(x.get("group")) or {}
            vids = sorted({res(CB._cid(camps[t])) for t in g.get("production_test_ids") or [] if t in camps and CB._cid(camps[t])})
            vid = vids[0] if len(vids) == 1 else None
            cr = (out["production"].get(vid) or {}).get("creators") if vid else None
            if vid and cr is None:
                cr = _creators(CB.sources(vid, inp))
            out["falling"].append({"vertical": vid, "account": x.get("account"), "handle": x.get("handle"), "run": x.get("run"),
                                   "windows": x.get("windows"), "creators": cr or []})
    part("production", production)
    part("untested", untested)
    part("models", models)
    part("falling", falling)
    return out


# ------------------------------------------------------------------ the round
def _round_fn():
    if ROUND_HOOK is not None:
        return ROUND_HOOK
    import apify_intake as AI
    return AI.market_round


def _apify_state() -> dict:
    try:
        if APIFY_STATE_HOOK is not None:
            return dict(APIFY_STATE_HOOK())
        import apify_intake as AI
        return dict(AI.state())
    except Exception as exc:  # noqa: BLE001  unknown = cannot run
        return {"on": False, "why": f"state unknown ({type(exc).__name__})"}


def _reason(pick: dict, rows: list) -> str:
    top = next(r for r in rows if r["id"] == pick["top"])
    return f"[triggers: {','.join(pick['serve'])}] {top['why']}"[:200]


def _refusal(plan: dict, apify: dict) -> str | None:
    """Why market_round would refuse (or a money guard stops it); None = it would run."""
    if not plan.get("would_read"):
        if plan.get("eligible"):
            return (f"market_round would read nobody: {plan.get('cap_from')} (${float(plan.get('cap_usd') or 0):.2f}) does not cover "
                    "one creator")
        return f"market_round would read nobody: no creator to read ({len(plan.get('skipped') or {})} skipped: read lately, empty or not watched)"
    if int(plan.get("left_out") or 0) > 0 and plan.get("cap_from") == DAY_CAP:
        n = len(plan.get("would_read") or [])
        return (f"{DAY_CAP} (${float(plan.get('cap_usd') or 0):.2f}) would cut the round to {n} of {plan.get('eligible')} creators: "
                "waits for a new day (a cut round would use up the trigger's week)")
    left = float(plan.get("month_cap_usd") or 0) - float(plan.get("month_spent_usd") or 0)
    est = float(plan.get("est_usd") or 0)
    if est > left + 1e-9:
        return f"the month's Apify cap: ${max(0.0, left):.2f} left of ${float(plan.get('month_cap_usd') or 0):.2f}"
    if est > ROUND_MAX_USD + 1e-9:
        return f"over ${ROUND_MAX_USD:.2f} a round"
    if not apify.get("on"):
        return f"Apify cannot run: {apify.get('why') or 'unknown'}"
    return None


def _plan_slim(plan: dict | None) -> dict | None:
    if not isinstance(plan, dict):
        return None
    wr = list(plan.get("would_read") or [])
    return {"would_read_n": len(wr), "would_read": wr[:20], "est_usd": plan.get("est_usd"), "cap_usd": plan.get("cap_usd"),
            "cap_from": plan.get("cap_from"), "month_spent_usd": plan.get("month_spent_usd"), "month_cap_usd": plan.get("month_cap_usd"),
            "eligible": plan.get("eligible"), "left_out": plan.get("left_out"), "skipped_n": len(plan.get("skipped") or {})}


def _row_slim(r: dict) -> dict:
    return {"id": r["id"], "fire": r["fire"], "state": r["state"], "why": str(r["why"])[:300],
            "targets_n": len(r["targets"]) if isinstance(r["targets"], list) else None, "counts": r.get("counts") or {}}


def _decide(now: datetime, doc: dict | None, log=print) -> dict:
    """Evaluate, guard, pick the one round and ask market_round for its dry plan (never live). -> the log line (and private keys)."""
    inputs = gather(now)
    rows = evaluate(inputs, now)
    pick = choose(rows, served_at(doc, inputs.get("rounds")), now)
    line = {"at": _iso(now), "switch": "on" if switch_on() else "off", "rows": [_row_slim(r) for r in rows], "held": pick["held"],
            "errors": inputs.get("errors") or {}}
    if not pick["top"]:
        line["result"] = "held by the 7-day guard" if pick["held"] else "nothing fires"
        return line
    reason = _reason(pick, rows)
    tg = pick["targets"]
    line["round"] = {"top": pick["top"], "shape": pick["shape"], "serve": pick["serve"], "wait": pick["wait"], "reason": reason,
                     "targets_n": len(tg) if tg is not None else None, "targets": tg[:30] if tg is not None else None}
    try:
        plan = _round_fn()(reason=reason, by=BY, targets=tg, max_usd=ROUND_MAX_USD, dry=True, now=now, log=log)
    except Exception as exc:  # noqa: BLE001  no plan = no round
        line["result"] = f"would refuse: the round's plan failed ({type(exc).__name__}: {str(exc)[:120]})"
        return line
    line["plan"] = _plan_slim(plan)
    apify = _apify_state()
    line["apify"] = {"on": bool(apify.get("on")), "why": str(apify.get("why") or "")[:160]}
    why = _refusal(plan, apify)
    line["result"] = f"would refuse: {why}" if why else "would fire"
    line["_go"] = {"reason": reason, "targets": tg, "serve": pick["serve"]} if not why else None
    return line


def _save(doc: dict) -> None:
    p = _file()
    p.parent.mkdir(parents=True, exist_ok=True)
    doc["log"] = list(doc.get("log") or [])[-LOG_KEEP:]
    fd, tmp = tempfile.mkstemp(prefix=".scrape_triggers-", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=1, ensure_ascii=False)
        os.chmod(tmp, 0o644)
        try:
            st = (p if p.exists() else p.parent).stat()
            os.chown(tmp, st.st_uid, st.st_gid)
        except (OSError, AttributeError):
            pass
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


def _load() -> dict:
    p = _file()
    if not p.exists():
        return {"served": {}, "log": []}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Unreadable(f"{p.name} cannot be read ({type(exc).__name__})") from None
    if not isinstance(d, dict) or not isinstance(d.get("served", {}), dict) or not isinstance(d.get("log", []), list):
        raise Unreadable(f"{p.name} is not a trigger log")
    d.setdefault("served", {})
    d.setdefault("log", [])
    return d


def run(dry: bool = True, now: datetime | None = None, log=print) -> dict:
    """dry: read only, writes nothing. dry=False (the hourly hook): one log line per run; with the switch on and no refusal, ONE live
    market round (guard armed first, un-armed only on a clean refusal)."""
    now = now or _now()
    if dry:
        try:
            doc, note = _load(), None
        except Unreadable as exc:
            doc, note = None, str(exc)
        line = _decide(now, doc, log=log)
        line.pop("_go", None)
        return {"mode": "dry (writes nothing)", **line, **({"note": note} if note else {})}
    STATE.mkdir(parents=True, exist_ok=True)
    lk = STATE / ".scrape_triggers.lock"
    new_lock = not lk.exists()
    fh = open(lk, "a+")
    try:
        if new_lock:
            try:
                st = STATE.stat()
                os.chown(lk, st.st_uid, st.st_gid)
            except (OSError, AttributeError):
                pass
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return {"held": "another scrape-trigger run is going", "at": _iso(now)}
        try:
            doc = _load()
        except Unreadable as exc:
            return {"held": f"{exc}: nothing fired, nothing written; fix or move the file", "at": _iso(now)}
        line = _decide(now, doc, log=log)
        go = line.pop("_go", None)
        doc["log"] = list(doc["log"]) + [line]
        if not go or line["switch"] != "on":
            _save(doc)
            return line
        prev = {k: doc["served"].get(k) for k in go["serve"]}
        doc["served"].update({k: _iso(now) for k in go["serve"]})     # armed BEFORE the round: a round cut off half-way never repeats
        line["result"] = "starting"
        _save(doc)
        try:
            res = _round_fn()(reason=go["reason"], by=BY, targets=go["targets"], max_usd=ROUND_MAX_USD, dry=False, now=now, log=log)
        except Exception as exc:  # noqa: BLE001  it may have spent: the guard stays armed
            line["result"] = f"round error: {type(exc).__name__}: {str(exc)[:160]} (guard kept: no repeat for {REPEAT_DAYS} days)"
            _save(doc)
            return line
        res = res if isinstance(res, dict) else {}
        if not res.get("ran"):
            for k, v in prev.items():                                   # a clean refusal bought nothing: the next run may try again
                if v is None:
                    doc["served"].pop(k, None)
                else:
                    doc["served"][k] = v
            line["result"] = f"refused at run: {str(res.get('why') or 'no reason given')[:200]}"
        else:
            line["result"] = (f"fired: {res.get('creators')} creator(s), {res.get('reels')} Reels, ${float(res.get('usd') or 0):.2f}"
                              + (f" (stopped: {res.get('stopped')})" if res.get("stopped") else ""))
        _save(doc)
        log(f"scrape triggers: {line['result']}")
        return line
    finally:
        try:
            fcntl.flock(fh, fcntl.LOCK_UN)
        finally:
            fh.close()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["dry", "run"])
    a = ap.parse_args()
    out = run(dry=(a.cmd == "dry"), log=lambda *_: None)
    print(json.dumps(out, indent=1, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
