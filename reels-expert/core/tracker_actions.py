"""System Tracker phase 2 (brief 2026-11-05 section 2 + 7; built by PC Claude): what a red box sets in motion.

- Problem cards: ONE card per red check (dedupe by check id), refreshed every run (owner, evidence, red since), auto-closed after
  2 green checks in a row. Kept in the tracker's own store (state/system_tracker_actions.json), NOT the CEO/COO Problems list:
  that list turns every item into a Weekly card + Self to-do + Calendar event, and the brief says never create calendar events.
- Escalation: red > 24 h with no ack -> COS; red > 48 h -> Vincent's daily brief (state/system_tracker_brief.json, read by the
  daily brief routine instead of re-deriving status).
- Wakes: one wake per owner bot per hour at most (grouped), under the wake caps in state/wake_config.json and a tracker sub-cap.
  mode "preview" (default) only records the wake it WOULD send; "live" hands candidates to the existing wake system
  (wake_candidates(), wired into core/wake_events.py only when Vincent switches wakes on).
- Acks: tracker_card_ack (goals MCP) lets the owner or COS say "working on it"; that stops escalation for 24 h.
- H05-fix (Dec 2, finish list): a red card whose cause is a paid service paused for payment (its text names the payment pause and
  the outside-services register, core/sensors_watch, has a service down with payment=True) wakes no bot: bots cannot pay. Vincent
  hears it once per outage from the doctor's paid-service cause and the phone alert (core/phone_alerts "paid").
- Causes (Vincent, Nov 6: "Wake only the owner of a cause, not every symptom"): a red card whose check waits on a red upstream
  (core/tracker_causes.py) is a symptom: it keeps its card (the check underneath) but wakes nobody and never escalates. When its
  cause clears, it becomes a cause and wakes its own owner (cause_since starts a new wake key).
Zero model calls, no network. Called at the end of every 5-minute tracker run; a failure here never breaks the tracker.
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(os.environ.get("ST_ROOT") or Path(__file__).resolve().parents[1])
STATE = Path(os.environ.get("ST_STATE_DIR") or ROOT / "state")
STORE = STATE / "system_tracker_actions.json"
BRIEF = STATE / "system_tracker_brief.json"
WAKECFG = STATE / "wake_config.json"
WAKEITEMS = STATE / "wake_items.json"
BOTNAME = {"producer": "Producer", "publisher": "Publisher", "analyst": "Analyst", "strategist": "Strategist", "story_maker": "Story Maker",
           "rosie": "Rosie", "carousel_maker": "Carousel Maker", "chief": "COS"}
ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc

DEFAULTS = {
    "wakes": "preview",                     # preview | live | off  (live only with Vincent's words)
    "close_after_green": 2,
    "escalate_cos_h": 24,
    "brief_h": 48,
    "ack_quiet_h": 24,
    "wake_every_min": 60,
    "wake_cap_per_bot_day": 3,              # tracker sub-cap, on top of the wake system's own caps
    "owner_bots": {"Publisher": "publisher", "Analyst": "analyst", "Producer": "producer", "Strategist": "strategist",
                   "Rosie": "rosie", "COS": "chief", "Story Maker": "story_maker", "Carousel Maker": "carousel_maker"},
}


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime) -> str:
    return d.astimezone(UTC).isoformat(timespec="seconds")


def _ts(v):
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except (TypeError, ValueError):
        return None


def _ict(v) -> str:
    d = _ts(v)
    return d.astimezone(ICT).strftime("%b %-d, %H:%M ICT") if d else ""


def _h(a, b) -> float | None:
    a, b = _ts(a), _ts(b)
    return None if not a or not b else (b - a).total_seconds() / 3600


def _age(a, b, missing: float = 1e9) -> float:
    """Hours from a to b; a missing time counts as very old (never as 0)."""
    h = _h(a, b)
    return missing if h is None else h


def config(cfg: dict | None = None) -> dict:
    if cfg is None:
        try:
            cfg = json.loads((STATE / "system_tracker_config.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cfg = {}
    out = {**DEFAULTS, **(cfg.get("actions") or {})}
    out["owner_bots"] = {**DEFAULTS["owner_bots"], **((cfg.get("actions") or {}).get("owner_bots") or {})}
    return out


def _read() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            d.setdefault("cards", {})
            d.setdefault("wakes", [])
            d.setdefault("acks", [])
            return d
    except (OSError, ValueError):
        pass
    return {"v": 1, "cards": {}, "wakes": [], "acks": []}


def _atomic(path: Path, obj) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    os.replace(tmp, path)


def _bots_for(owner: str, ac: dict) -> list[str]:
    out = []
    for part in re.split(r"[,/&]| and ", str(owner or "")):
        b = ac["owner_bots"].get(part.strip())
        if b and b not in out:
            out.append(b)
    return out


def _wake_caps() -> dict:
    try:
        return json.loads(WAKECFG.read_text(encoding="utf-8")).get("caps") or {}
    except (OSError, ValueError):
        return {}


def _tracker_wake_items() -> list[dict]:
    """The wake system's items for tracker cards (event tracker_red), read only."""
    try:
        it = json.loads(WAKEITEMS.read_text(encoding="utf-8")).get("items") or {}
    except (OSError, ValueError):
        return []
    vals = it.values() if isinstance(it, dict) else it
    return [x for x in vals if isinstance(x, dict) and x.get("event") == "tracker_red"]


def _wake_acks_into_cards(cards: dict) -> None:
    """A bot's wake_ack on a tracker item counts as action on its card (shown on the card, pauses escalation)."""
    for x in _tracker_wake_items():
        la = x.get("last_ack") or {}
        if la.get("state") not in ("acked", "done") or not la.get("at"):
            continue
        card = cards.get(str(x.get("ref") or ""))
        if not card or card.get("state") != "open" or (la["at"] < (card.get("opened_at") or "")):
            continue
        rid = f"wake:{x.get('id')}:{la['at']}"
        if any(a.get("request_id") == rid for a in card.get("acks") or []):
            continue
        card.setdefault("acks", []).append({"at": la["at"], "by": BOTNAME.get(x.get("bot"), x.get("bot") or "bot"),
                                            "note": (la.get("note") or "acked the tracker wake")[:400], "request_id": rid})
        card["acks"] = card["acks"][-20:]


def run(boxes: dict, nodes: list | None = None, cfg: dict | None = None, now: datetime | None = None, causes: dict | None = None) -> dict:
    """One pass after each tracker run. Returns the summary that goes into the snapshot."""
    now = now or _now()
    nowi = _iso(now)
    ac = config(cfg)
    d = _read()
    cards = d["cards"]
    on_canvas = {c for n in nodes or [] for c in (n.get("checks") or [])}
    opened, closed = [], []
    for cid, b in boxes.items():
        st = b.get("status")
        card = cards.get(cid)
        if st == "red":
            if not card or card.get("state") == "closed":
                card = {"id": f"TR-{cid}", "check": cid, "state": "open", "opened_at": nowi, "acks": [],
                        "reopened": (card or {}).get("reopened", -1) + 1 if card else 0}
                cards[cid] = card
                opened.append(cid)
            card.update({"label": b.get("label"), "owner": b.get("owner"), "bots": _bots_for(b.get("owner"), ac),
                         "face": b.get("face"), "evidence": b.get("evidence"), "runbook": b.get("runbook"),
                         "since": b.get("since") or card.get("since") or nowi, "since_text": b.get("since_ict"), "last_red_at": nowi, "greens": 0,
                         "on_canvas": cid in on_canvas})
            card.pop("now", None)
        elif card and card.get("state") == "open":
            card["greens"] = card.get("greens", 0) + 1 if st == "green" else 0
            card["now"] = {"status": st, "face": b.get("face")}
            if card["greens"] >= ac["close_after_green"]:
                card.update({"state": "closed", "closed_at": nowi, "closed_why": f"{ac['close_after_green']} green checks in a row"})
                card.pop("now", None)
                closed.append(cid)
    # causes over symptoms: a symptom card keeps its card but wakes nobody (bots []) and never escalates
    ok = isinstance(causes, dict) and not causes.get("error") and isinstance(causes.get("waiting_on"), dict)
    rows = {x["check"]: x for x in ((causes or {}).get("top") or []) + ((causes or {}).get("more") or [])} if ok else {}
    for cid, card in cards.items():
        if card.get("state") != "open" or card.get("last_red_at") != nowi:
            continue
        w = causes["waiting_on"].get(cid) if ok else None
        if w:
            card.update(role="symptom", waiting_on=w, bots=[])
            card.pop("explains", None)
            card.pop("symptoms", None)
        elif ok:
            if card.get("role") == "symptom":
                card["cause_since"] = nowi               # its cause cleared: now it is the cause and wakes its own owner
            x = rows.get(cid) or {}
            card.update(role="cause", explains=x.get("explains", 1), symptoms=[s.get("label") for s in x.get("symptoms") or []][:20])
            card.pop("waiting_on", None)
        else:                                            # causes not computed this run: every red card wakes its owner (old rule)
            card.update(role=None)
            card.pop("waiting_on", None)
    _wake_acks_into_cards(cards)
    # escalation
    for card in cards.values():
        if card.get("state") != "open":
            card.pop("escalation", None)
            continue
        if card.get("last_red_at") != nowi:          # yellow/green now, waiting for the 2nd green: no escalation
            card["escalation"] = None
            continue
        red_h = _h(card.get("since"), nowi) or 0
        last_ack = max((a.get("at") for a in card.get("acks") or []), default=None)
        quiet = last_ack and _age(last_ack, nowi) < ac["ack_quiet_h"]
        card["red_h"] = round(red_h, 1)
        card["escalation"] = None if quiet or card.get("role") == "symptom" else ("vincent" if red_h >= ac["brief_h"] else "cos" if red_h >= ac["escalate_cos_h"] else None)
    # wakes (grouped per bot, at most one per wake_every_min, under both caps)
    caps, today = _wake_caps(), now.astimezone(ICT).strftime("%Y-%m-%d")
    d["wakes"] = [w for w in d["wakes"] if _age(w.get("at"), nowi) < 72][-400:]
    planned = []
    want: dict[str, list] = {}
    for card in cards.values():
        if card.get("state") != "open" or card.get("last_red_at") != nowi:
            continue
        last_ack = max((a.get("at") for a in card.get("acks") or []), default=None)
        if last_ack and _age(last_ack, nowi) < ac["ack_quiet_h"]:
            continue
        for bot in card.get("bots") or []:
            want.setdefault(bot, []).append(card)
        if card.get("escalation") == "cos" and "chief" not in (card.get("bots") or []):
            want.setdefault("chief", []).append(card)
    if ac["wakes"] != "preview":
        want = {}                                    # live: the wake system sends (det_tracker_red); off: nothing
    for bot, cs in sorted(want.items()):
        mine = [w for w in d["wakes"] if w.get("bot") == bot]
        last = max((w.get("at") for w in mine), default=None)
        if last and _age(last, nowi) * 60 < ac["wake_every_min"]:
            continue
        n_today = sum(1 for w in mine if _ts(w.get("at")).astimezone(ICT).strftime("%Y-%m-%d") == today)
        cap = min(ac["wake_cap_per_bot_day"], int(caps.get(bot, ac["wake_cap_per_bot_day"])))
        if n_today >= cap:
            continue
        # wake again only when something is new for this bot since its last tracker wake
        if last and not any((c.get("opened_at") or "") > last or (c.get("escalation") == "cos" and bot == "chief") for c in cs):
            continue
        items = [{"check": c["check"], "label": c.get("label"), "face": c.get("face"), "since": c.get("since_text") or _ict(c.get("since")),
                  "next": c.get("runbook"), "escalated": c.get("escalation")} for c in cs][:8]
        text = ("System Tracker: " + "; ".join(f"{i['label']} is red ({i['face']})" for i in items)
                + ". Do the next step on each, then ack it with tracker_card_ack (goals MCP).")
        w = {"at": nowi, "bot": bot, "mode": ac["wakes"], "checks": [i["check"] for i in items], "items": items, "text": text[:1500],
             "sent": False}
        d["wakes"].append(w)
        planned.append(w)
    d.update({"v": 1, "updated_at": nowi, "mode": ac["wakes"]})
    _atomic(STORE, d)
    brief = brief_build(d, boxes, now, ac, causes)
    _atomic(BRIEF, brief)
    return summary(d, now, ac, opened=opened, closed=closed, planned=planned)


def summary(d: dict | None = None, now: datetime | None = None, ac: dict | None = None, **extra) -> dict:
    d = d or _read()
    now = now or _now()
    ac = ac or config()
    open_ = sorted((c for c in d["cards"].values() if c.get("state") == "open"),
                   key=lambda c: (c.get("role") == "symptom", -(c.get("explains") or 1), c.get("since") or ""))
    recent_closed = [c for c in d["cards"].values() if c.get("state") == "closed" and _age(c.get("closed_at"), _iso(now)) < 48]
    keep = ("id", "check", "label", "owner", "face", "since", "red_h", "escalation", "greens", "runbook", "on_canvas", "now",
            "role", "waiting_on", "explains", "symptoms")
    wk = [w for w in d["wakes"] if _age(w.get("at"), _iso(now)) < 24]
    if ac["wakes"] == "live":
        wk = []
        for x in sorted(_tracker_wake_items(), key=lambda x: x.get("woken_at") or x.get("created_at") or ""):
            at = x.get("woken_at") or x.get("created_at")
            if _age(at, _iso(now)) >= 48:
                continue
            la = x.get("last_ack") or {}
            wk.append({"at": at, "bot": x.get("bot"), "mode": "live", "sent": bool(x.get("woken_at")), "checks": [x.get("ref")],
                       "text": (x.get("label") or "") + (f" | {x.get('state')}" if x.get("state") else "")
                               + (f" | ack: {la.get('note')}" if la.get("note") else "")})
    out = {"mode": ac["wakes"],
           "mode_text": {"preview": "Wakes are in preview: shown here, not sent. Vincent switches them on.",
                         "live": "Wakes are live: only a cause wakes its owner bot, once, through the wake system (wake caps apply); a red that is waiting on a cause wakes nobody. A cause red over 24 h with no ack also wakes COS. A bot's wake ack shows on the card.", "off": "Wakes are off."}.get(ac["wakes"], ""),
           "cards": [{**{k: c.get(k) for k in keep}, "since_ict": c.get("since_text") or _ict(c.get("since")),
                      "last_ack": (c.get("acks") or [{}])[-1] if c.get("acks") else None} for c in open_],
           "closed_48h": [{"id": c["id"], "label": c.get("label"), "closed_ict": _ict(c.get("closed_at"))} for c in recent_closed],
           "wakes_24h": [{"at_ict": _ict(w["at"]), "bot": w["bot"], "mode": w.get("mode"), "sent": w.get("sent"),
                          "checks": w.get("checks"), "text": w.get("text")} for w in wk][-30:],
           "escalated": {"cos": [c["id"] for c in open_ if c.get("escalation") == "cos"],
                         "vincent": [c["id"] for c in open_ if c.get("escalation") == "vincent"]}}
    for k, v in extra.items():
        out["this_run_" + k] = [x if isinstance(x, str) else x.get("bot") for x in v]
    return out


def brief_build(d: dict, boxes: dict, now: datetime, ac: dict, causes: dict | None = None) -> dict:
    """What Vincent's daily brief shows from the tracker (plain words, ICT, no ids on faces)."""
    open_ = [c for c in d["cards"].values() if c.get("state") == "open"]
    cnt = {k: sum(1 for b in boxes.values() if b.get("status") == k) for k in ("red", "yellow", "green", "grey")}
    nowi = _iso(now)
    new24 = [c for c in open_ if _age(c.get("opened_at"), nowi) < 24]
    closed24 = [c for c in d["cards"].values() if c.get("state") == "closed" and _age(c.get("closed_at"), nowi) < 24]
    line = lambda c: (f"{c.get('label')}: {c.get('face')} (red since {c.get('since_text') or _ict(c.get('since'))}, owner {c.get('owner')})"
                      + (f" - waiting on {c['waiting_on'].get('title')}" if c.get("role") == "symptom" and c.get("waiting_on") else ""))
    cz = causes if isinstance(causes, dict) and not causes.get("error") and causes.get("headline") else None
    return {"generated_at": nowi, "generated_ict": _ict(nowi),
            "headline": (f"{cz['headline']} ({cnt['yellow']} yellow, {cnt['green']} green, {cnt['grey']} grey)" if cz
                         else f"{cnt['red']} red, {cnt['yellow']} yellow, {cnt['green']} green, {cnt['grey']} grey"),
            "causes": [f"{x.get('title')}: {x.get('face')} (owner {x.get('owner')}; explains {x.get('explains')} red; clears it: {x.get('clears')})"
                       for x in (cz or {}).get("top") or []],
            "for_vincent": [line(c) for c in sorted(open_, key=lambda c: c.get("since") or "") if c.get("escalation") == "vincent"],
            "with_cos": [line(c) for c in open_ if c.get("escalation") == "cos"],
            "new_red_24h": [line(c) for c in new24], "fixed_24h": [c.get("label") for c in closed24],
            "how": "Causes first: a red with a red upstream is a symptom of it and waits on it. A cause red over 48 h with no ack -> for_vincent; "
                   "over 24 h -> with_cos; symptoms never escalate. Open the System page (#tracker) for evidence."}


def card_ack(a: dict) -> dict:
    """tracker_card_ack: the owner or COS says what is being done; stops escalation and re-wakes for ack_quiet_h hours."""
    cid = str(a.get("check_id") or a.get("check") or "")
    note = str(a.get("note") or "").strip()
    rid = str(a.get("request_id") or "").strip()
    if len(note) < 3:
        raise ValueError("note is required: what is being done about it")
    if not rid:
        raise ValueError("request_id is required")
    d = _read()
    card = d["cards"].get(cid)
    if not card or card.get("state") != "open":
        raise ValueError(f"no open card for {cid}; tracker_read lists open cards")
    if rid in {x.get("request_id") for x in d["acks"]}:
        raise ValueError(f"request_id {rid} was already used; make a new one")
    ack = {"at": _iso(_now()), "by": str(a.get("by") or "COS")[:40], "note": note[:400], "request_id": rid[:80]}
    card.setdefault("acks", []).append(ack)
    card["acks"] = card["acks"][-20:]
    card["escalation"] = None
    d["acks"] = (d["acks"] + [{**ack, "check": cid}])[-1000:]
    _atomic(STORE, d)
    return {"ok": True, "card": card["id"], "summary": f"acked {card.get('label')}: {note[:120]}"}


EXT = STATE / "system_tracker_ext.json"


def status_push(a: dict) -> dict:
    """tracker_status_push: counts from another host (only source "openbot" for now: /usr/local/bin/tracker-status-push.py on the
    OpenBot host, every 5 min). Stored as data for the media tool, OpenBot bots and pre-publish audit checks; changes no chart,
    rule or setting."""
    src = str(a.get("source") or "")
    if src not in ("openbot",):
        raise ValueError("source must be openbot")
    st = a.get("status")
    if not isinstance(st, dict):
        raise ValueError("status must be an object")
    raw = json.dumps(st, ensure_ascii=False, default=str)
    if len(raw) > 65536:
        raise ValueError("status too large (64 KB max)")
    try:
        d = json.loads(EXT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    exp = st.get("expenses") if isinstance(st.get("expenses"), dict) else None
    rows = exp.pop("new_rows", None) if exp else None      # empire-hud-1117 Task 5d: ledger rows -> core/expense_books
    if exp is not None and rows is not None:
        exp["new_rows_n"] = len(rows) if isinstance(rows, list) else None
    d[src] = {"received_at": _iso(_now()), "status": st}
    _atomic(EXT, d)
    out = {"ok": True, "summary": f"stored {src} status ({len(raw)} bytes)"}
    if rows:   # stored BEFORE the answer: the host marks a row sent only when its hash comes back in expense_stored
        import expense_books as EB  # noqa: PLC0415
        try:
            res = EB.ingest(rows)
        except ValueError as e:
            raise ValueError(f"status stored, expense rows refused: {e}") from None
        out["expense_stored"] = res["stored"]
        out["summary"] += f"; expense rows: {res['added']} new, {res['known']} known, {res['bad']} bad, {res['capped']} over the cap"
    return out


PAYMENT_TEXT = re.compile(r"\b402\b|payment required|paused for payment|\(payment\)|account paused|prepa(?:id|yment) credits?|"
                          r"out of credit|insufficient (?:credit|balance)", re.I)   # = sensors_watch.PAYMENT + the box's "(payment)"
REGISTER_FRESH_H = 1.0   # = doctor.PAID_FRESH_H: the register is rewritten every 15 min; older is not a reading


def paid_pause(now: datetime) -> list[str]:
    """H05-fix: the paid services the outside-services register (state/outside_services.json) reads as down for payment now.
    [] when none, or when the register is missing, unreadable or older than REGISTER_FRESH_H (then the old wake rule stands)."""
    try:
        reg = json.loads((STATE / "outside_services.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(reg, dict) or _age(reg.get("at"), _iso(now)) > REGISTER_FRESH_H:
        return []
    return [str(s.get("id")) for s in reg.get("services") or [] if isinstance(s, dict) and s.get("payment") is True]


def _payment_card(c: dict, paused: list) -> bool:
    """H05-fix: this red card is about a paid service paused for payment (bots cannot pay)."""
    return bool(paused) and bool(PAYMENT_TEXT.search(f"{c.get('face') or ''} {c.get('label') or ''}"))


def wake_candidates(now: datetime | None = None) -> list[dict]:
    """Live wakes (core/wake_events.det_tracker_red, every minute in the wake tick). One item per open red card per owner bot, keyed by
    the card's opening time: woken once per card, never re-woken while it stays red (no wake storms). Red over 24 h with no ack adds
    one COS item. An item leaves when its card closes or is acked (gone_means done). Empty unless actions.wakes == "live".
    Only causes: a card waiting on a cause wakes nobody; when it becomes a cause, cause_since gives it a new key (one new wake)."""
    cfg = config()
    if cfg.get("wakes") != "live":
        return []
    now = now or _now()
    out = []
    paused = paid_pause(now)
    for c in _read()["cards"].values():
        if c.get("state") != "open" or not c.get("last_red_at") or _age(c["last_red_at"], _iso(now)) > 0.5:
            continue                                  # stale card store (tracker stopped) or not red now: wake nobody
        if c.get("role") == "symptom":
            continue                                  # waiting on a cause: only the cause's owner is woken (Vincent, Nov 6)
        if _payment_card(c, paused):
            continue                                  # H05-fix: a payment pause wakes no bot (Vincent's, via the doctor + phone alert)
        ep = c.get("cause_since") or c.get("opened_at")
        acks = [a.get("at") for a in c.get("acks") or [] if not str(a.get("request_id") or "").startswith("wake:")]
        base = {"event": "tracker_red", "kind": "tracker", "ref": c["check"], "account": "", "cluster": "", "urgent": False,
                "due": now.astimezone(ICT).date().isoformat(), "gone_means": "done"}
        what = (f"System Tracker cause of {c['explains']} reds: " if (c.get("explains") or 1) > 1 else "System Tracker: ") + f"{c.get('label')} is red: {c.get('face')} (red since {c.get('since_text') or _ict(c.get('since'))})"
        nxt = f" Next step: {c.get('runbook')}" if c.get("runbook") else ""
        if _box_class(c["check"]) == "instrument":   # R-LADDER (freeze-1115): a tool or login down climbs until it is fixed
            out.extend(_instrument_ladder(c, ep, acks, base, what + nxt, cfg, now))
            continue
        for bot in c.get("bots") or []:
            out.append({**base, "key": f"tracker:{c['check']}:{bot}:{ep}", "bot": bot, "label": (what + nxt)[:200]})
        if c.get("escalation") in ("cos", "vincent") and not (acks and _age(max(acks), _iso(now)) < 24) and "chief" not in (c.get("bots") or []):
            out.append({**base, "key": f"tracker:{c['check']}:chief:esc:{ep}", "bot": "chief",
                        "label": (f"Red {c.get('red_h')} h with no ack, owner {c.get('owner')}: " + what + nxt)[:200]})
    return out


def _box_class(check: str) -> str:
    """instrument (a tool or login: R-LADDER), chain (a flow step: the goal loop's ladder) or other; default chain."""
    try:
        boxes = json.loads((STATE / "system_tracker_config.json").read_text(encoding="utf-8")).get("boxes") or {}
    except (OSError, ValueError):
        return "chain"
    return str((boxes.get(check) or {}).get("class") or "chain")


def _instrument_ladder(c: dict, ep: str, acks: list, base: dict, text: str, cfg: dict, now: datetime) -> list[dict]:
    """R-LADDER: an ack quiets the owner for ack_quiet_h only; the owner is woken again every rewake_h; the COS joins at
    cos_after_h even with an ack; Vincent (through the COS) at vincent_after_h. Keys carry the rung, so each rung wakes once."""
    every = float(cfg.get("rewake_h") or 12)
    quiet = float(cfg.get("ack_quiet_h") or 12)
    red_h = max(0.0, _age(ep, _iso(now), 0.0))
    n = int(red_h // every)
    out = []
    last_ack = max(acks) if acks else None
    if not (last_ack and _age(last_ack, _iso(now)) < quiet):
        for bot in c.get("bots") or []:
            out.append({**base, "key": f"tracker:{c['check']}:{bot}:{ep}:r{n}", "bot": bot, "label": text[:200]})
    cos_h, vin_h = float(cfg.get("cos_after_h") or 24), float(cfg.get("vincent_after_h") or 72)
    if red_h >= cos_h:
        out.append({**base, "key": f"tracker:{c['check']}:chief:esc:{ep}:r{int((red_h - cos_h) // every)}", "bot": "chief",
                    "label": (f"Red {red_h:.0f} h, still not fixed (owner {c.get('owner')}): " + text)[:200]})
    if red_h >= vin_h:
        out.append({**base, "key": f"tracker:{c['check']}:vincent:{ep}", "bot": "chief",
                    "label": (f"For Vincent: red {red_h:.0f} h, put it to him today. " + text)[:200]})
    return out


if __name__ == "__main__":
    print(json.dumps(summary(), ensure_ascii=False, indent=1)[:4000])
