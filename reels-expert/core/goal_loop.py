"""goal-loop-1111 (Vincent 2026-11-11: "build and get the loop ready" for "a deterministic, goal driven loop ... both for grokbot
and holebot", after the Imperium read: one Polaris, one tightest step, metrics not acks).

ONE controller, run at the end of every hourly back-plan tick (core/back_plan.run). Per launched model (and the unified
picture when there is one model):
  1. Read the Tightest step from the STORED bird's-eye picture (the same one the pages show, so the loop and the page agree).
  2. Give that step's owner ONE order with the number now, the target and a check time. Where the back-plan already sent that
     bot its daily task, the loop adopts that task (no second wake); it only sends its own order for a step nobody sends.
  3. Every tick, judge the RECORD (the step's number in the picture), never the bot's answer.
  4. Not moved by the check time -> climb one rung: 1 wake the owner again with the number, 2 a card to the COS, 3 one card to
     Vincent with "Default: keep as is" (R-DEFAULTS). Moved, or the mark went elsewhere -> the order closes as moved.
A step no bot can move by the rules is never laddered: it shows as held, with the rule (profile visits = Pixel hold, buyers =
Growth stopped, creators = Vincent only). A grey or stale picture gives no order. Items carry model_id, so a Grok-team model's
Producer / Analyst / Strategist orders go to her Grok list (core/model_team.route) like every other item.

Caps: one new order per model per ICT day; a rung at most every LADDER_H hours; the COS card once per step per day; the
Vincent card once per step per ISO week. State: state/goal_loop.json (the record of every order, rung and outcome)."""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORE = Path(os.environ.get("GOAL_LOOP_STORE") or ROOT / "state" / "goal_loop.json")
ICT = timezone(timedelta(hours=7))
LADDER_H = 6          # hours between rungs (the R-NOACK re-wake gap)
STALE_H = 3           # a picture older than this gives no order
ADD = None            # test hooks: one-off adder, card maker, Grok wake lookup
CARD = None
GROK_WAKE = None

# step -> (owner bot, the system-map stage it holds up, what the order asks). None = no bot may move it (held by a rule).
OWNERS = {
    "sources": ("strategist", "S2 Sources", "get usable sources for the thinnest cluster to the Analyst"),
    "made": ("producer", "S5 Reel factory", "finish the Reels that can start; fix the jobs that died"),
    "review": ("producer", "S5 Reel factory", "make Reels that pass Review the first time: read the last send-back and reject reasons and check each one before the paid render"),
    "posted": ("publisher", "S7 Posting", "get every approved Reel posted; fix the failed or stuck posts"),
    "views": ("strategist", "S8 Views", "pick what moves views per Reel (sources, clusters, Tests) and write it as the next plan"),
}
HELD = {
    "visits": "Profile visits are read by the Pixel (hold lifted Nov 12) and judge the position per test (Strategist), not an hourly order.",   # pixel-lift-1112
    "clicks": "Link visits have no target yet.",
}
# stagea2-1202 C-LH34 (decision A48, Dec 2): a step a PERSON owns shows its owner, never "held"; no bot order and no ladder.
PEOPLE = {"buyers": ("Vincent", "the subscribers step is yours: the chatbot sells the first PPV; the Growth bot stays stopped until "
                                "you restart it")}


def _held_why(key: str, mid: str | None) -> str:
    """stagea2-1202 C-VD07: why a step is held; link visits carry their target worked back from her money goal (views_target)."""
    if key == "clicks":
        try:
            import views_target as VT
            t = VT.link_target(mid)
        except Exception:  # noqa: BLE001 - unreadable = no target shown, never a guessed one
            t = None
        if t:
            return (f"Link visits: need {t['need']:,} a month, worked back from her ${t['goal']:,.0f} goal through the funnel "
                    f"({t.get('kind')}, {t.get('week')}). Her profile (bio + call to action) moves it, not an hourly bot order.")
        return "Link visits have no target yet: no monthly money goal on record for her (views_target works it back once there is one)."
    return HELD.get(key, "no bot owns this step")
ADOPT = {"made": "reels_made", "sources": "sources"}    # steps the back-plan already sends each day (key backplan-<stage>-<day>)


def _iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts(s) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def _num(v):
    """'645' -> 645, 'C5: 0.7 wk' -> 0.7, '1,812' -> 1812, 'Not read' -> None (the last number in the text)."""
    import re
    hits = re.findall(r"\d[\d,]*(?:\.\d+)?", str(v if v is not None else ""))
    try:
        return float(hits[-1].replace(",", "")) if hits else None
    except ValueError:
        return None


def metric(pic: dict, step: str):
    """The step's big number in the picture (higher = better for every step the loop orders: sources weeks, Reels finished,
    Reels approved, Reels posted, views per Reel). None = cannot be judged."""
    for b in (pic or {}).get("blocks") or []:
        for s in b.get("steps") or []:
            if s.get("key") == step:
                return _num(s.get("big"))
    return None


PRODUCER_BLOCKS = ("dropped: nobody on it", "other")   # blocked-job classes that are the Producer's to pick up again
MIN_DECIDED = 5           # the funnel's own floor: a pass share is judged on 5+ Reels
NOJOB_H = 24              # loop-gaps-1119 L8: no Reel job open this long = nothing is being made -> the order climbs
PEOPLE_WAIT_H = 24        # loop-gaps-1119 L7: Reels waiting this long for Review decisions -> a Doctor cause for Elle
REASK_H = 168             # loop-gaps-1119 L4: after the CEO card, Vincent is asked again every 7 days while it has not moved
PIC_ALERT_H = 6           # loop-gaps-1119 L9: no fresh picture this long -> a Doctor cause for code (Fix with Claude)
NOJOB_WHY = "no Reel job is open (between batches): nothing the bot can finish yet"
LADDER_HOURS = {"views": 72}   # views are odds read on a 30-day median: a views order climbs every 3 days, not every 6 h


def judge(o: dict, ev: dict | None, val) -> tuple[str, str]:
    """-> (moved | climb | wait, why). ev = work since the order (evidence()): finished, decided, approved, posted.
    review: 5+ Reels decided in Review since the order -> moved when their approved share beats the share at the order, else
            climb; under 5 decided -> wait while new Reels are being finished (people have not looked yet), climb when nothing
            new was finished (the Producer is not making them).
    made / posted: one new finished / posted Reel since the order = moved, none = climb.
    Other steps, or evidence not readable: the step's number above the number at the order = moved, else climb."""
    s = o.get("step")
    if ev and s == "review":
        dec, ok, fin = ev.get("decided") or 0, ev.get("approved") or 0, ev.get("finished") or 0
        if dec >= MIN_DECIDED:
            share, base = round(100 * ok / dec), o.get("base_rate")
            if base is None or share > base:
                return "moved", f"{ok} of {dec} decided since the order passed ({share}%)"
            return "climb", f"{ok} of {dec} decided since the order passed ({share}%, was {base}%)"
        if fin:
            return "wait", f"{fin} new Reel(s) finished, {dec} decided: waiting for {MIN_DECIDED} decisions"
        if ev.get("open") == 0:
            return "wait", NOJOB_WHY
        return "climb", "no new Reel finished since the order"
    if ev and s == "made":
        if ev.get("finished"):
            return "moved", f"{ev.get('finished')} Reel(s) finished since the order"
        if ev.get("open") == 0:
            return "wait", NOJOB_WHY
        return "climb", "no Reel finished since the order"
    if ev and s == "posted":
        return ("moved", f"{ev.get('posted')} Reel(s) posted since the order") if ev.get("posted") else ("climb", "no Reel posted since the order")
    if val is not None and o.get("baseline") is not None and val > o["baseline"]:
        return "moved", f"number went from {o['baseline']:g} to {val:g}"
    return "climb", "number has not moved"


def _evidence_live(o: dict, now: datetime) -> dict | None:
    """Work since the order, read-only: Reel jobs finished (bridge queue updated_at), Review decisions, published posts. Per model
    when the order is a model's (core/model_kpis.who). None when a part cannot be read (judge() then uses the number)."""
    try:
        import sqlite3
        import job_failures as JF
        import reel_post as RP
        import review_queue as RQ
        t0 = _ts(o.get("at"))
        if t0 is None:
            return None
        mid, w = o.get("model"), None
        if mid not in (None, "all"):
            import model_kpis as MK
            w = MK.who()
        db = sqlite3.connect(JF.QUEUE, uri=True, timeout=5)
        try:
            rows = db.execute("select job_id, payload from jobs where state='completed' and updated_at > ? and job_id not like '%-img-%'",
                              (t0.timestamp(),)).fetchall()
            # work the PRODUCER can do now (Nov 12 fix): running / queued jobs, plus blocked jobs whose reason is the Producer's own
            # (job_failures classes "dropped: nobody on it" / "other"); a job blocked on a person, the Analyst, a tool fault or bad
            # input is not his to finish. Open batch slots with no job yet are added below.
            raw = db.execute("select payload, state, substr(coalesce(result,''),1,600) from jobs where state not in ('completed','failed','cancelled')"
                             " and archived_at is null and job_id not like '%-img-%'").fetchall()
            open_rows = [(p,) for p, st, res in raw if st != "blocked" or JF.outcome(st, res) in PRODUCER_BLOCKS]
        finally:
            db.close()
        fin = set()
        for jid, payload in rows:
            try:
                pl = json.loads(payload) or {}
            except (TypeError, ValueError):
                pl = {}
            if w is not None and w["of_job"](pl) != mid:
                continue
            rc = pl.get("reel_cards") or []
            r0 = rc[0] if isinstance(rc, list) and rc else None
            fin.add(str((r0.get("rv_id") or r0.get("ec_id")) if isinstance(r0, dict) else (r0 or jid)))
        rv = RQ.build().get("reviewed") or {}
        dec = [x for k in ("stage_a", "production") for x in (rv.get(k) or []) if (_ts(x.get("at")) or t0) > t0
               and (w is None or w["of_account"](str(x.get("account") or "")) in (mid, None))]
        posts = [p for p in RP._read()["posts"] if isinstance(p, dict) and p.get("status") == "published"
                 and (_ts(p.get("published_at") or p.get("at")) or t0) > t0 and (w is None or w["of_account"](str(p.get("profile_id") or "")) == mid)]
        n_open = 0
        for (payload,) in open_rows:
            try:
                pl = json.loads(payload) or {}
            except (TypeError, ValueError):
                pl = {}
            if w is None or w["of_job"](pl) == mid:
                n_open += 1
        try:   # open Production batch slots that have no job yet (core/production_batches, the same plan the Producer is woken from)
            import production_batches as PBT
            import wake_events as WE
            n_open += sum(1 for s in PBT.plan(WE.snapshot())["current"]["slots"] if not (s.get("job_id") or s.get("ref")))
        except Exception:  # noqa: BLE001
            pass
        return {"finished": len(fin), "open": n_open, "decided": len(dec), "approved": sum(1 for x in dec if x.get("decision") == "approved"), "posted": len(posts)}
    except Exception:  # noqa: BLE001
        return None


evidence = _evidence_live   # test hook


def pictures(be: dict) -> list:
    """[(model id or 'all', name, picture)]: each launched model's own picture when there are models, else the unified one."""
    ms = [m for m in (be or {}).get("models") or [] if m.get("launched") and m.get("pic")]
    if ms:
        return [(m["id"], m.get("name") or m["id"], m["pic"]) for m in ms]
    return [("all", "All", be)] if be and be.get("blocks") else []


def step(state: dict, mid: str, name: str, pic: dict, now: datetime, bp_sent: dict, report_at) -> list:
    """Pure decision for one model. Returns actions [{do: order|adopt|rewake|cos|ceo|held|moved|none, ...}] and updates state."""
    m = state.setdefault("models", {}).setdefault(mid, {})
    day = now.astimezone(ICT).date().isoformat()
    week = "%d-W%02d" % now.astimezone(ICT).date().isocalendar()[:2]
    fix = (pic or {}).get("fix") or {}
    at = _ts(report_at)
    if not fix.get("step"):
        m["status"] = "no step behind" if pic and pic.get("blocks") else "picture not read"
        return [{"do": "none", "why": m["status"]}]
    if at is None or now - at > timedelta(hours=STALE_H):
        m["status"] = "picture stale: no order"
        return [{"do": "none", "why": "stale"}]
    key = fix["step"]
    acts = []
    o = m.get("order")
    val = metric(pic, key)
    # 1. judge the open order on the record: NEW work since the order (judge()), so a rolling window that drops old Reels, or
    #    a person who has not looked yet, never reads as the bot failing
    if o and not o.get("closed"):
        verdict, why = ("moved", "mark moved to another step") if o["step"] != key else judge(o, evidence(o, now) if callable(evidence) else None, val)
        o["value_now"], o["judged"] = val, why
        if verdict == "moved":
            o.update(closed=_iso(now), outcome="moved" if o["step"] == key else why, value_at_close=val)
            m.setdefault("history", []).append(o)
            m["history"] = m["history"][-30:]
            m["order"] = o = None
            acts.append({"do": "moved", "step": key, "why": why})
        if verdict == "wait":   # loop-gaps-1119: remember since when it waits, and on what (people deciding / no job open)
            kind = "nojob" if why == NOJOB_WHY else "people"
            if o.get("wait_kind") != kind:
                o["wait_kind"], o["wait_since"] = kind, _iso(now)
            ws = _ts(o.get("wait_since")) or now
            if kind == "nojob" and now - ws >= timedelta(hours=NOJOB_H):
                verdict, why = "climb", f"no Reel job open for {int((now - ws).total_seconds() // 3600)} h: nothing is being made"
                o["judged"] = why
        elif o:
            o.pop("wait_kind", None)
            o.pop("wait_since", None)
        if verdict == "moved":
            pass
        elif verdict == "wait":
            m["status"] = f"order open, rung {o.get('rung', 0)}: {why}"
            return [{"do": "none", "why": why}]
        else:
            last = _ts(o.get("rung_at") or o.get("at"))
            if last and now - last >= timedelta(hours=LADDER_HOURS.get(key, LADDER_H)) and o.get("rung", 0) < 3:
                o["rung"] = o.get("rung", 0) + 1
                o["rung_at"] = _iso(now)
                r = o["rung"]
                if r == 1:
                    acts.append({"do": "rewake", "step": key, "bot": o["bot"], "key": f"{o['key']}-r1"})
                elif r == 2:
                    ck = f"goalloop-cos-{mid}-{key}-{day}"
                    if m.get("cos_card") != ck:
                        m["cos_card"] = ck
                        acts.append({"do": "cos", "step": key, "key": ck})
                elif r == 3:
                    vk = f"goalloop-ceo-{mid}-{key}-{week}"
                    if m.get("ceo_card") != vk:
                        m["ceo_card"] = vk
                        acts.append({"do": "ceo", "step": key, "key": vk})
            elif last and o.get("rung", 0) >= 3 and now - last >= timedelta(hours=REASK_H):   # L4: never silent after the CEO card
                vk = f"goalloop-ceo-{mid}-{key}-{week}"
                if m.get("ceo_card") != vk:
                    m["ceo_card"] = vk
                    o["rung_at"], o["reasks"] = _iso(now), o.get("reasks", 0) + 1
                    acts.append({"do": "ceo", "step": key, "key": vk, "reask": o["reasks"]})
            m["status"] = f"order open, rung {o.get('rung', 0)}"
            return acts or [{"do": "none", "why": "waiting for the check time"}]
    # 2. a step no bot may move: held by its rule, shown, never laddered
    if key in PEOPLE:   # stagea2-1202 C-LH34: a person's step shows its owner (never laddered, no bot order)
        who, ask = PEOPLE[key]
        m["status"] = f"owner {who}: {ask}"
        return acts + [{"do": "owner", "step": key, "who": who, "why": ask}]
    if key not in OWNERS:
        why = _held_why(key, mid)
        m["status"] = "held: " + why
        return acts + [{"do": "held", "step": key, "why": why}]
    ordered = {k: v for k, v in (m.get("ordered") or {}).items() if v == day}   # loop-gaps-1119 L6: per step, today only
    bot, stage, ask = OWNERS[key]
    if key in ordered:
        prev = next((h for h in reversed(m.get("history") or []) if h.get("step") == key and str(h.get("key", "")).endswith(day)), None)
        if prev is None:
            m["status"] = "today's order already given"
            return acts + [{"do": "none", "why": "one order a step a day"}]
        o = {k: v for k, v in prev.items() if k not in ("closed", "outcome", "value_at_close", "judged", "value_now", "wait_kind", "wait_since")}
        o.update(at=_iso(now), baseline=metric(pic, key), resumed=True)
        m["order"] = o
        m["status"] = "order resumed (the mark came back to this step today)"
        return acts + [{"do": "resume", "step": key, "bot": bot, "key": o["key"]}]
    adopt = ADOPT.get(key)
    if adopt and bp_sent.get(adopt) == day:
        okey, do = f"backplan-{adopt}-{day}", "adopt"
    else:
        okey, do = f"goalloop-{mid}-{key}-{day}", "order"
    rate = next((s.get("rate") for b in (pic or {}).get("blocks") or [] for s in b.get("steps") or [] if s.get("key") == key), None)
    m["order"] = {"key": okey, "step": key, "bot": bot, "stage": stage, "ask": ask, "at": _iso(now), "baseline": val, "base_rate": rate, "rung": 0,
                  "text": f"{fix.get('title')}: {fix.get('text')}", "model": mid, "name": name, "adopted": do == "adopt"}
    m["ordered_day"] = day
    m["ordered"] = dict(ordered, **{key: day})
    m["status"] = "order given" if do == "order" else "back-plan task adopted as the order"
    return acts + [{"do": do, "step": key, "bot": bot, "key": okey}]


def _note(o: dict, head: str) -> str:
    who = "" if o.get("model") in (None, "all") else f"For {o.get('name')} only. "
    s = f"{head}{who}Tightest step {o['text']} Your job: {o['ask']}. hole.fm re-checks the number at {LADDER_H} h."
    return s if len(s) <= 200 else s[:197].rstrip() + "..."


BOT_NAME = {"producer": "the Producer", "strategist": "the Strategist", "publisher": "the Publisher"}


def _card_text(o: dict, rung: int, now: datetime) -> tuple[str, str]:
    by = (now.astimezone(ICT) + timedelta(days=2)).date().isoformat()
    t = (f"Loop: {o['stage']} has not moved in {LADDER_H * rung} h" + ("" if o.get("model") in (None, "all") else f" ({o.get('name')})"))
    bot = BOT_NAME.get(o["bot"], o["bot"])
    at = _ts(o.get("at"))
    when = at.astimezone(ICT).strftime("%a %b %d %H:%M ICT") if at else o.get("at")
    n = lambda v: f"{v:g}" if isinstance(v, (int, float)) else str(v)
    body = (f"Asked by: the goal loop (hole.fm, automatic), on behalf of {bot}.\nBottleneck: {o['stage']}, {o['text']}\n"
            f"What happened: hole.fm gave {bot} one order on {when} ({o['ask']}). The number was {n(o.get('baseline'))} and is "
            f"{n(o.get('value_now'))} now; since the order: {o.get('judged') or 'no change'}. {'The bot was woken again.' if rung >= 2 else ''}\n"
            f"Default: keep as is (the loop keeps the order open and re-checks every hour) by {by}.")
    return t, body


def apply(acts: list, state: dict, mid: str, now: datetime, live: bool) -> list:
    m = state["models"][mid]
    o = m.get("order") or {}
    done = []
    for a in acts:
        d = a["do"]
        if not live or d in ("none", "held", "owner", "moved", "adopt", "resume"):
            done.append(a)
            continue
        try:
            if d in ("order", "rewake"):
                n = lambda v: f"{v:g}" if isinstance(v, (int, float)) else str(v)
                head = "LOOP ORDER " if d == "order" else f"LOOP: NOT MOVED: {o.get('judged') or 'number has not moved'}. "
                task = {"key": a["key"], "bot": a["bot"], "ref": "goal-loop", "account": "Goal loop (the Tightest step)",
                        "note": _note(o, head), "added_at": _iso(now), "by": "goal_loop (goal-loop-1111)", "done": False}
                if mid not in (None, "all"):
                    task["model_id"] = mid
                add = ADD
                if add is None:
                    import review_queue as RQ
                    add = RQ._oneoff_add
                add(task)
            elif d in ("cos", "ceo"):
                t, body = _card_text(o, 2 if d == "cos" else 3, now)
                card = CARD
                if card is None:
                    import auto_verdict as AV
                    card = lambda owner, title, det, k: AV._card("custom", owner, title, det, "", k, True, links_ok=False)
                card("chief" if d == "cos" else "ceo", t, body, a["key"])
            done.append(a)
        except Exception as exc:  # noqa: BLE001  the record stays; the next tick retries nothing twice
            done.append(dict(a, error=f"{type(exc).__name__}: {str(exc)[:120]}"))
    return done


def grok_check(state: dict, models: list, now: datetime, live: bool) -> list:
    """A launched Grok-team model with no wake link: said ONCE (one Vincent card), never daily."""
    out = []
    try:
        import models as M
        d = M.load()
    except Exception:  # noqa: BLE001
        return out
    look = GROK_WAKE
    if look is None:
        import wake_config as WC
        look = WC.endpoint
    launched = {mid for mid, _n, _p in models}
    for mid, mm in d["models"].items():
        t = mm.get("team") or {}
        if t.get("executor") != "grok" or not t.get("on") or mid not in launched:
            continue
        missing = [b for b in ("grok_producer", "grok_analyst", "grok_strategist") if not ((look(b) or {}).get("url"))]
        g = state.setdefault("grok", {}).setdefault(mid, {})
        g["missing"] = missing
        if missing and not g.get("told"):
            g["told"] = _iso(now)
            out.append({"do": "ceo", "model": mid, "key": f"goalloop-grokwake-{mid}", "missing": missing})
            if live:
                try:
                    card = CARD
                    if card is None:
                        import auto_verdict as AV
                        card = lambda owner, title, det, k: AV._card("custom", owner, title, det, "", k, True, links_ok=False)
                    by = (now.astimezone(ICT) + timedelta(days=7)).date().isoformat()
                    card("ceo", f"{mm.get('name')}'s Grok team cannot be woken", (
                        f"Asked by: the goal loop (hole.fm, automatic).\nBottleneck: S5 Reel factory for {mm.get('name')}.\n"
                        f"What happened: her team is Grok, but hole.fm has no wake link for {', '.join(missing)}, so her orders wait "
                        f"in her Grok list. Add each bot's wake link and key on the Wakes panel.\nDefault: her orders keep waiting by {by}."),
                         f"goalloop-grokwake-{mid}")
                except Exception as exc:  # noqa: BLE001
                    out[-1]["error"] = str(exc)[:120]
    return out


def run(be: dict | None, report_at, bp_sent: dict, now: datetime | None = None, live: bool = True) -> dict:
    now = now or datetime.now(timezone.utc)
    try:
        state = json.loads(STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    if state.get("on") is False:
        return {"on": False}
    pics = pictures(be or {})
    at = _ts(report_at)
    mark_picture(state, fresh=bool(pics) and at is not None and now - at <= timedelta(hours=STALE_H), now=now)
    log = []
    for mid, name, pic in pics:
        _fx = (pic or {}).get("fix") if isinstance((pic or {}).get("fix"), dict) else None   # lights2-1202 C-LH05: the one mark, kept
        state.setdefault("models", {}).setdefault(mid, {})["tight"] = (
            {"step": _fx.get("step"), "title": _fx.get("title"), "text": _fx.get("text"), "name": name,
             "owner": (OWNERS.get(_fx.get("step")) or PEOPLE.get(_fx.get("step")) or (None,))[0],
             "at": _iso(at) if at else None} if _fx and _fx.get("step") else None)
        acts = step(state, mid, name, pic, now, bp_sent or {}, report_at)
        log += [dict(a, model=mid) for a in apply(acts, state, mid, now, live)]
    log += grok_check(state, pics, now, live)
    state.update(v=1, at=_iso(now), on=True)
    state["log"] = (state.get("log") or [])[-200:] + [dict(a, at=_iso(now)) for a in log if a.get("do") != "none"]
    if live:
        tmp = STORE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
        os.replace(tmp, STORE)
    return {"at": _iso(now), "actions": log, "models": {k: v.get("status") for k, v in (state.get("models") or {}).items()}}


def mark_picture(state: dict, fresh: bool, now: datetime) -> None:
    """L9: the last time the loop had a fresh picture to judge (pic_ok_at); first_stale_at = since when it has none."""
    if fresh:
        state["pic_ok_at"] = _iso(now)
        state.pop("pic_bad_at", None)
    elif not state.get("pic_bad_at"):
        state["pic_bad_at"] = _iso(now)


def _cause(cid, station, owner, mid, hours, label, fix):
    return {"id": cid, "station": station, "owner": owner, "recheck": None, "model": "M1" if mid in (None, "all") else mid, "n": 1,
            "oldest_h": max(0, int(hours)), "label": label, "fix": fix, "refs": [], "sample": "", "holders": []}


def doctor_causes(state: dict, now: datetime) -> list:
    """loop-gaps-1119: where the loop itself is stuck, as Doctor causes (owner, due time, level, HUD text, the one COS card):
    L9 no fresh picture for PIC_ALERT_H -> code; L4 an order that ran the full ladder -> Vincent; L7 Reels waiting for Review
    decisions PEOPLE_WAIT_H -> Elle."""
    out = []
    state = state or {}
    ok, bad = _ts(state.get("pic_ok_at")), _ts(state.get("pic_bad_at"))
    if bad and (ok is None or bad > ok):
        h = (now - (ok or bad)).total_seconds() / 3600
        if h >= PIC_ALERT_H:
            out.append(_cause("goal_picture_stale", "plan", "code", "all", h, f"goal loop has no fresh bottleneck picture for {int(h)} h (no orders)",
                              "check the Morning Report build (morning_report.cached) and the back-plan timer"))
    for mid, m in (state.get("models") or {}).items():
        o = m.get("order") or {}
        if not o or o.get("closed"):
            continue
        t0 = _ts(o.get("at")) or now
        if o.get("rung", 0) >= 3:
            out.append(_cause(f"goal_ceo_{o.get('step')}", o.get("step") or "plan", "Vincent", mid, (now - t0).total_seconds() / 3600,
                              f"{o.get('stage')} has not moved since the loop's order (full ladder ran)",
                              "answer the loop card: change the plan, hand it on, or keep it"))
        ws = _ts(o.get("wait_since"))
        if o.get("step") == "review" and o.get("wait_kind") == "people" and ws and now - ws >= timedelta(hours=PEOPLE_WAIT_H):
            out.append(_cause("goal_review_waiting", "review", "Elle", mid, (now - ws).total_seconds() / 3600,
                              "Reels finished but waiting for Review decisions", "decide the Reels in Review (Approve / Fix / Reject)"))
    return out


def status(mid: str | None = None) -> dict | None:
    """For the picture: who is on the Tightest step, since when, which rung."""
    try:
        st = json.loads(STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    m = (st.get("models") or {}).get(mid or "all") or {}
    o = m.get("order") or {}
    return {"status": m.get("status"), "bot": o.get("bot"), "since": o.get("at"), "rung": o.get("rung"), "baseline": o.get("baseline"),
            "check_h": LADDER_H, "step": o.get("step")} if m else None


if __name__ == "__main__":
    sys.path[:0] = [str(ROOT / "core"), str(ROOT)]
    import morning_report as MR
    rep = MR.cached("Vincent") or {}
    bp = json.loads((ROOT / "state" / "back_plan.json").read_text(encoding="utf-8"))
    print(json.dumps(run(rep.get("birdseye"), rep.get("at") or rep.get("built_at"), bp.get("sent") or {}, live="--live" in sys.argv), indent=1, default=str))
