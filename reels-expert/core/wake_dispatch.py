"""v236 wake dispatcher: hole.fm wakes a Grok bot only when real work exists for it, with ONE compact payload naming exactly that
work (task_v236). Owner words, Vincent (CEO), 2026-10-29 ICT:
  09:27 "i think the rpoducer make reels every 2 hours is dumb , why dont something automatically schedule on how many reels to be
        made then it only make reels each trigger per week instead of waking up every 2 hours? Why dont we switch over to a trigger
        base instead of making the bot wake up sim confused"
  09:28 "Build this for autopilot instead of relying on the bot to wake up and rereading everything thats so dumb , we need a better
        loop where it onyl wake up when needed and call upon? and you sort of keep track of them but dont rely on routiens"

Flow (no LLM anywhere): core/wake_events.py detectors -> work items in state/wake_items.json (one store; stable keys, never
duplicated, never silently deleted) -> per bot coalescing window -> one POST to the bot's Grok Bot webhook routine (endpoint from
core/wake_config.py, secrets/wake_endpoints.json 0600) -> the bot acks through hole.fm (MCP ops_update action wake_ack) -> done.
Work that shows up in hole.fm (job made, Reel posted, read recorded) closes the item even if the bot forgets to ack.
Safety: daily cap per bot, global kill switch (state/wake_config.json "kill", NOT the Autopilot switch), cooldown, retry with
backoff, 401 = key invalid (no retry), Autopilot OFF = log "would wake" only. Stuck items go to the Chief of Staff through the
hourly autoloop's bot to-dos; only edge cases (key invalid, cap hit twice, blocker stuck > 12 h) reach Vincent's Inbox.

  python3 core/wake_dispatch.py --tick       the 1-minute timer (reels-wakes.timer)
  python3 -m core.wake_dispatch --dry-run    print what WOULD be sent per bot; writes nothing
  python3 core/wake_dispatch.py --status     the panel data (no secrets)
v239: + bot chief (Chief of Staff), woken for stuck items, failed wakes (5 attempts / 400 / 401), cap hits, account alerts (urgent,
the same event Rosie gets) and new CEO blockers (chief_candidates below; the COS to-dos from cos_tasks stay as they were)."""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import wake_events as WE  # noqa: E402

ROOT = HERE.parent
STATE = ROOT / "state"
STORE = STATE / "wake_items.json"
LOCK = STATE / ".wake_items.lock"
TICK_LOCK = STATE / ".wake_tick.lock"
CONFIG = STATE / "wake_config.json"
ICT = WE.ICT
UTC = timezone.utc
BOTS = ("producer", "publisher", "analyst", "strategist", "story_maker", "rosie", "carousel_maker", "chief")   # v238: + Rosie (COO
LABEL = {"producer": "Producer", "publisher": "Publisher", "analyst": "Analyst", "strategist": "Strategist", "story_maker": "Story Maker",
         "rosie": "Rosie", "chief": "Chief of Staff", "carousel_maker": "Carousel Maker"}      # side, relays to Elle); v239: + the Chief
# of Staff; v245: + the Carousel Maker (task_v245: weekly carousel plan, core/carousel_plan.py)
CHIEF = "chief"
OPEN = ("queued", "ready", "woken", "acked", "held", "skipped", "failed")
ACK_STATES = ("acked", "done", "failed", "skipped")
DEFAULTS = {
    "v": 1,
    "kill": False,                       # global kill switch for wakes (the Autopilot switch is separate and never touched here)
    "coalesce_min": 10,                  # wait this long after the first ready item, then ONE wake with everything pending
    "max_ids": 25,                       # ids per POST; overflow = follow-up wakes with "more": true on all but the last
    "timeout_s": 8,
    "backoff_min": [1, 5, 15, 60],       # network error / 5xx / 400 disabled; no retry on 401
    "max_attempts": 5,
    "caps": {"producer": 8, "publisher": 8, "analyst": 6, "strategist": 6, "story_maker": 3, "rosie": 6, "chief": 6,
             "carousel_maker": 6},       # v245: a NEW key only; no other cap changed
    "urgent_events": ["grok_job_offered", "account_alert"],   # bypass the coalescing window + cooldown
    "stuck_h": 3,                        # woken but not acked / done after this many hours
    "blocker_stuck_h": 12,               # an urgent item stuck this long = owner edge case
    "rearm_h": 12,                       # a skipped / failed item is offered again after this long if its detector still says so
    "sweep_hour_ict": 7,                 # daily safety sweep (only bots with open work and no successful wake in 24 h)
    "decide_grace_min": 90,              # the hourly autopilot rules decide first; the Strategist gets what they left
    "http": {"auth_header": "Authorization", "auth_format": "Bearer {key}", "extra_key_headers": ["X-Automation-Key"],
             "success_field": "success", "run_field": "runUuid"},
    "url_allow": ["https://api2.cursor.sh/automations/webhook/"],
    "key_prefix": "crsr_",
}
SWEEP_TEXT = "Safety sweep: check your queue in hole.fm for these items and ack each (wake_ack). Do not scan the board."
ACK_TEXT = " Do only these items, then ack each via hole.fm (ops_update action wake_ack). Do not scan the board."


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime | None) -> str | None:
    return WE.iso(d)


def _ts(v) -> datetime | None:
    return WE._ts(v)


def _ict_hm(v) -> str | None:
    d = _ts(v)
    return d.astimezone(ICT).strftime("%H:%M") if d else None


def _today(now: datetime) -> str:
    return now.astimezone(ICT).date().isoformat()


def config() -> dict:
    cfg = json.loads(json.dumps(DEFAULTS))
    try:
        d = json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    for k, v in (d or {}).items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k].update(v)
        else:
            cfg[k] = v
    return cfg


# ------------------------------------------------------------------ store
def _empty() -> dict:
    return {"v": 1, "items": {}, "wakes": {}, "bots": {b: {} for b in BOTS}, "episodes": {}, "inputs": {}, "cache": {},
            "events": [], "escalations": {}, "sweep_day": None, "updated_at": None}


def _read() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
        if isinstance(d, dict) and d.get("v") == 1:
            base = _empty()
            base.update(d)
            for b in BOTS:
                base["bots"].setdefault(b, {})
            return base
    except (OSError, ValueError):
        pass
    return _empty()


def _write(d: dict) -> None:
    d["updated_at"] = _iso(_now())
    tmp = STORE.with_name(STORE.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, default=str, separators=(",", ":"))
    os.chmod(tmp, 0o644)
    os.replace(tmp, STORE)


@contextmanager
def _locked():
    if not STATE.is_dir():
        STATE.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            d = _read()
            yield d
            _write(d)
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _event(d: dict, now: datetime, bot: str, what: str, **kw) -> None:
    """One log line (never a URL, key or body): bot, what happened, wake id, item count, status code."""
    d["events"] = (d.get("events") or [])[-299:] + [{"at": _iso(now), "bot": bot, "what": what, **kw}]


# ------------------------------------------------------------------ reconcile candidates -> work items
def _label(it: dict) -> str:
    if it.get("label"):                 # v238 Rosie items carry their own line (e.g. "ALERT FOR ELLE: ...")
        return " · ".join(x for x in (WE.clean(it["label"])[:140], it.get("due")) if x)
    return " · ".join(x for x in (WE.clean(it.get("account")), WE.clean(it.get("cluster")), it.get("due")) if x)


def reconcile(d: dict, cands: list[dict], now: datetime, cfg: dict) -> dict:
    """Idempotent: the same candidates give the same items. New -> ready / queued / held; a hold moves ready -> held and back; work
    seen in hole.fm -> done (auto-ack); an item that leaves its detector is cancelled (never woken) or done (woken: the work product
    showed up). Quota items that leave the plan are cancelled, never deleted."""
    items, eps = d["items"], d.setdefault("episodes", {})
    errored = {c["event"] for c in cands if c.get("error")}
    seen, seen_eps, nowi = set(), set(), _iso(now)
    rep = {"new": 0, "changed": 0, "done": 0, "cancelled": 0, "errors": sorted(errored)}
    for c in cands:
        if c.get("error"):
            continue
        key = c["key"]
        if c.get("episode"):
            ep = eps.setdefault(key, nowi)
            seen_eps.add(key)
            key = f"{key}:{ep}"
        iid = WE.item_id(key)
        seen.add(iid)
        hint = c.get("state_hint")
        it = items.get(iid)
        fields = {k: c.get(k) for k in ("bot", "event", "kind", "ref", "account", "cluster", "due", "test_id", "week", "n", "of", "note", "label",
                                        "sources", "task_id", "redo_note", "us_fit", "us_fit_request_id", "us_fit_below_bar",   # v244
                                        "carousel",                                                   # v245 plan reference
                                        "batch", "fill_for", "stitch_fail")                           # v247
                  if c.get(k) is not None}
        if it is None:
            if hint == "done" and c.get("kind") != "reel_job":
                continue                                  # already handled before hole.fm ever saw it: nothing to track
            st = "done" if hint == "done" else "acked" if hint == "acked" else "held" if c.get("held") else \
                "queued" if hint == "queued" else "ready"
            it = items[iid] = {"id": iid, "key": key, **fields, "state": st, "urgent": bool(c.get("urgent")),
                               "gone_means": c.get("gone_means", "done"), "created_at": nowi, "attempts": 0,
                               "woken_at": None, "acked_at": None, "done_at": nowi if st == "done" else None,
                               "ready_since": nowi if st == "ready" else None, "held_reason": c.get("held"),
                               "run_uuid": None, "wake_id": None, "why": "job made without a wake" if st == "acked" else None}
            rep["new"] += 1
            continue
        before = it["state"]
        it.update(fields)
        it["urgent"] = bool(c.get("urgent"))
        if (c.get("redo") and before in ("acked", "done") and hint in (None, "queued") and not c.get("held")
                and int(it.get("redos") or 0) < int(c.get("redo_max") or 2)):        # v239: the slot's Reel failed: re-queue it
            it.update(state="queued" if hint == "queued" else "ready", redos=int(it.get("redos") or 0) + 1, done_at=None,
                      ready_since=nowi, why=c.get("redo_note") or "re-queued for a redo")
            rep["changed"] += 1
            continue
        if before == "done":
            continue
        if before == "cancelled":
            if hint == "done" or it.get("gone_means") != "cancelled":
                continue
            it["state"] = "held" if c.get("held") else "queued" if hint == "queued" else "ready"   # the plan came back
            it["why"] = "back on the plan"
        elif hint == "done":
            it.update(state="done", done_at=nowi, why="work seen in hole.fm (auto-ack)")
            rep["done"] += 1
        elif hint == "acked":
            if before in ("queued", "ready", "woken", "held", "skipped", "failed"):
                it.update(state="acked", acked_at=it.get("acked_at") or nowi, why="job made (seen in the job queue)")
        elif c.get("held"):
            it["held_reason"] = c["held"]
            if before in ("queued", "ready", "skipped", "failed"):
                it["state"] = "held"
        elif before == "held":
            it.update(state="queued" if hint == "queued" else "ready", held_reason=None)
        elif hint == "queued" and before == "ready":
            it["state"] = "queued"
        elif before == "queued" and hint != "queued":
            it["state"] = "ready"
        elif before in ("skipped", "failed") and (_ts(it.get("rearm_at")) or now) <= now and it.get("attempts", 0) < cfg["max_attempts"]:
            it.update(state="ready", why=f"offered again after {before}")
        if it["state"] == "ready" and before != "ready":
            it["ready_since"] = nowi
        if it["state"] != before:
            rep["changed"] += 1
    for iid, it in items.items():
        if iid in seen or it["state"] in ("done", "cancelled") or it.get("event") in errored:
            continue
        if it["state"] in ("queued", "ready", "held") or it.get("gone_means") == "cancelled":
            it.update(state="cancelled", cancelled_at=nowi,
                      why="week ended" if it.get("week") and it.get("week") != WE.week_key(now) else "left the plan / no longer needed")
            rep["cancelled"] += 1
        else:
            it.update(state="done", done_at=nowi, why="left its detector after the wake: work seen in hole.fm (auto-ack)")
            rep["done"] += 1
    keep = tuple(WE.EPISODE_PREFIX[e] for e in errored if e in getattr(WE, "EPISODE_PREFIX", {}))   # v238: a failed read keeps episodes
    keep += tuple("chief:" + k for k in keep)                                                      # v239: and the COS copies
    for k in list(eps):
        if k not in seen_eps and not (keep and k.startswith(keep)):
            eps.pop(k, None)
    cut = _iso(now - timedelta(days=14))
    for iid in [i for i, it in items.items() if it["state"] in ("done", "cancelled")
                and str(it.get("done_at") or it.get("cancelled_at") or it.get("created_at")) < cut]:
        items.pop(iid, None)
    return rep


# ------------------------------------------------------------------ v239 Chief of Staff candidates
def _chief(key: str, event: str, ref, label: str, account: str, now: datetime, episode: bool = False, urgent: bool = False) -> dict:
    out = {"key": key, "bot": CHIEF, "event": event, "kind": event, "ref": str(ref or event)[:120], "account": WE.clean(account)[:80],
           "cluster": "", "due": _today(now), "label": WE.clean(label)[:200], "gone_means": "done", "urgent": urgent}
    if episode:
        out["episode"] = True
    return out


def chief_candidates(d: dict, cfg: dict, now: datetime, cands: list[dict], snap: dict) -> list[dict]:
    """The Chief of Staff's work (task_v239), from the store as the last tick left it plus this tick's candidates; read only:
      stuck          a wake item of another bot woken and not acked after stuck_h (3 h), or ready with no wake (the COS to-do stays)
      wake_failed    a wake to another bot used its 5 attempts, got 400 (routine paused / Active off) or 401 (key invalid)
      cap_hit        another bot hit its daily wake cap while items still wait
      account_alert  Rosie's account lock / checkpoint candidates, copied to the COS (urgent, no coalescing)
      ceo_blocker    a CEO Problem (Inbox card) with kind blocker or severity high / critical, made in the last 24 h
    The COS's own items never wake the COS (its own stuck / failed / cap cases stay COS to-dos and v236 owner escalations)."""
    out, today = [], _today(now)
    st = stuck_items(d, cfg, now)
    for b in BOTS:
        if b == CHIEF:
            continue
        L, bs = LABEL[b], d["bots"].get(b) or {}
        for it in st[b]:
            if it["state"] == "woken":
                why = f"woken {_ict_hm(it.get('woken_at'))} ICT, no ack after {cfg['stuck_h']} h"
            else:
                why = f"ready since {_ict_hm(it.get('ready_since'))} ICT, no wake sent"
            out.append(_chief(f"chief:stuck:{it['id']}", "stuck", it["id"], f"{L} stuck: {_label(it)} ({why})", L, now))
        fail = None
        if bs.get("key_invalid"):
            fail = ("key_invalid", f"{L} webhook key refused (401): no wakes until the key is set again")
        elif bs.get("failing"):
            fail = ("exhausted", f"{L} wake failed {bs.get('fail_streak')} times (last status {bs.get('last_error_code')}); "
                                 "items kept, retry tomorrow 00:00 ICT")
        elif bs.get("last_error_code") == 400 and int(bs.get("fail_streak") or 0) > 0:
            fail = ("paused", f"{L} webhook answered 400 at {_ict_hm(bs.get('last_error_at'))} ICT: routine paused or Active off")
        if fail:
            out.append(_chief(f"chief:wfail:{b}:{fail[0]}", "wake_failed", b, fail[1], L, now, episode=True))
        if (bs.get("would") or {}).get("why") == "cap":
            waiting = sum(1 for i in d["items"].values() if i.get("bot") == b and i["state"] == "ready")
            if waiting:
                out.append(_chief(f"chief:cap:{b}:{today}", "cap_hit", b,
                                  f"{L} hit its wake cap ({cfg['caps'].get(b, 6)}/day) with {waiting} item(s) waiting", L, now))
    for c in cands:
        if c.get("bot") == "rosie" and c.get("event") == "account_alert" and not c.get("error"):
            lab = str(c.get("label") or "")
            lab = "Account alert" + lab[len("ALERT FOR ELLE"):] if lab.startswith("ALERT FOR ELLE") else lab
            out.append({**_chief("chief:" + c["key"], "account_alert", c.get("ref"), lab, c.get("account") or "", now,
                                 episode=bool(c.get("episode")), urgent=True), "due": c.get("due") or today})
    ceo = snap.get("ceo")
    if isinstance(ceo, dict) and ceo.get("error"):
        out.append({"error": f"ceo_blocker: {ceo['error']}", "event": "ceo_blocker"})
    else:
        for p in ceo or []:
            at = _ts(p.get("created_at"))
            if not (p.get("id") and at and now - at <= timedelta(hours=24)) or                     (p.get("kind") != "blocker" and p.get("severity") not in ("high", "critical")):
                continue
            tag = "blocker" if p.get("kind") == "blocker" else f"{p.get('severity')} severity"
            out.append(_chief(f"chief:ceo:{p['id']}", "ceo_blocker", p["id"], f"New CEO {tag}: {p.get('title')}", "Vincent", now))
    try:   # v249: unclaimed Grok jobs (held after 3 re-offers / blocked unclaimed) + WaveSpeed low (core/grok_recovery)
        import grok_recovery as GR
        out.extend(GR.chief_candidates(now))
    except Exception as exc:  # noqa: BLE001
        out.append({"error": f"grok_recovery: {type(exc).__name__}: {str(exc)[:160]}", "event": "grok_unclaimed"})
    return out


def _detect(d: dict, sn: dict, cfg: dict, now: datetime) -> list[dict]:
    rel = [i["id"] for i in d["items"].values() if i.get("bot") == "producer" and i.get("kind") == "reel_job" and i["state"] == "woken"
           and str(i.get("woken_at") or "") >= _iso(now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0))]
    sn["reel_jobs_woken"], sn["reel_jobs_open"] = set(rel), len(rel)          # v239: released today, job not made yet
    cands = WE.detect(sn, cfg)
    try:
        return cands + chief_candidates(d, cfg, now, cands, sn)
    except Exception as exc:  # noqa: BLE001  the COS's events never stop the other bots' wakes
        return cands + [{"error": f"chief: {type(exc).__name__}: {str(exc)[:160]}", "event": e}
                        for e in ("stuck", "wake_failed", "cap_hit", "ceo_blocker")]


# ------------------------------------------------------------------ Autopilot + HTTP
def autopilot_on() -> tuple[bool, str]:
    """Autopilot mode on AND the rules signed (core/autoloop policy). Read only: never touches the switch."""
    try:
        import autoloop as AL
        pol, md = AL.policy(), AL.mode()
        if not pol.get("live"):
            return False, "rules not signed (preview)"
        if not md.get("on"):
            return False, "Autopilot mode is off"
        return True, "on"
    except Exception as exc:  # noqa: BLE001
        return False, f"Autopilot state unreadable ({type(exc).__name__})"


def http_post(url: str, key: str, body: dict, cfg: dict) -> dict:
    """POST one JSON object; result {ok, code, run_uuid, error} with the status code only (never the URL, key or reply text)."""
    h = cfg["http"]
    headers = {"Content-Type": "application/json", "User-Agent": "holefm-wake/1", h["auth_header"]: h["auth_format"].format(key=key)}
    for x in h.get("extra_key_headers") or []:
        headers[x] = key
    data = json.dumps(body, separators=(",", ":")).encode()
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=float(cfg["timeout_s"])) as r:
            code, raw = r.status, r.read(4096)
    except urllib.error.HTTPError as e:
        code, raw = e.code, (e.read(4096) if hasattr(e, "read") else b"")
    except Exception as e:  # noqa: BLE001  timeout, DNS, refused
        return {"ok": False, "code": 0, "error": type(e).__name__}
    try:
        j = json.loads(raw or b"{}")
    except ValueError:
        j = {}
    ok = code == 200 and isinstance(j, dict) and j.get(h["success_field"]) is True
    out = {"ok": ok, "code": code}
    if ok:
        out["run_uuid"] = str(j.get(h["run_field"]) or "")[:80]
    else:
        out["error"] = "disabled" if code == 400 else "key invalid" if code == 401 else f"http {code}" if code != 200 else "no success"
    return out


def _endpoint(bot: str) -> dict | None:
    try:
        import wake_config as WC
        return WC.endpoint(bot)
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------ choosing + sending wakes
def _payload(bot: str, event: str, items: list[dict], more: bool, now: datetime, instruction: str) -> dict:
    return {"v": 1, "wake_id": str(uuid.uuid4()), "bot": bot, "event": event,
            "sent_at_ict": now.astimezone(ICT).replace(microsecond=0).isoformat(),
            "items": [{"id": i["id"], "kind": i.get("kind"), "ref": i.get("ref"), "account": WE.clean(i.get("account")),
                       "cluster": WE.clean(i.get("cluster")), "due": i.get("due"),
                       **({"label": WE.clean(i["label"])[:200]} if i.get("label") else {}),   # v238: Rosie items only
                       **{k: i[k] for k in ("sources", "task_id") if i.get(k)},       # v239: Production auto-release items only
                       **({k: i.get(k) for k in ("us_fit", "us_fit_request_id", "us_fit_below_bar") if k in i}
                          if i.get("event") == "post_ready" else {}),                    # v244: Analyst pre-publish US fit
                       **({"carousel": i["carousel"]} if i.get("carousel") else {}),   # v245: plan id / week / item / carousel ids
                       **({"batch": i["batch"]} if i.get("batch") else {}),            # v247: Mon / Thu batch (+ SOP on the batch item)
                       **({"fill_for": i["fill_for"]} if i.get("fill_for") else {}),
                       **({"stitch_fail": True} if i.get("stitch_fail") and i.get("event") == "post_ready" else {}),
                       **({"redo": True, "note": WE.clean(i["redo_note"])[:200]} if i.get("redo_note") and i.get("redos") else
                          {"note": WE.clean(i["note"])[:200]} if i.get("note") and i.get("event") in ("post_ready", "reel_job_ready") else {})}   # v243: link expiry; v247 batch notes
                      for i in items],
            "more": more, "instruction": instruction}


def _instruction(items: list[dict]) -> tuple[str, str]:
    evs = []
    for i in items:
        if i.get("event") not in evs:
            evs.append(i.get("event"))
    reg = WE.CHIEF_EVENTS if items and items[0].get("bot") == CHIEF else WE.BY_EVENT   # v239: the COS has its own texts
    text = " ".join(reg[e]["instruction"] for e in evs if e in reg)
    return (evs[0] if len(evs) == 1 else "batch"), (text + ACK_TEXT).strip()


def plan_wakes(d: dict, cfg: dict, now: datetime, endpoints: dict, autopilot: tuple[bool, str]) -> tuple[list[dict], list[dict]]:
    """-> (to_send, notes). Coalescing: one batch per bot, sent coalesce_min after its first ready item (urgent: at once), not
    within coalesce_min of the last wake (cooldown), never over the daily cap, never while the bot is not configured / disabled /
    key invalid / backing off, the kill switch is on or Autopilot is off (then 'would wake' is recorded, nothing is sent)."""
    to_send, notes, today = [], [], _today(now)
    for b in BOTS:
        win = timedelta(minutes=float((cfg.get("coalesce_min_by_bot") or {}).get(b, cfg["coalesce_min"])))   # [Coder] per-bot window
        bs = d["bots"].setdefault(b, {})
        ep = endpoints.get(b)
        bs["configured"], bs["enabled"] = bool(ep), bool(ep and ep.get("enabled"))
        ready = sorted([i for i in d["items"].values() if i.get("bot") == b and i["state"] == "ready"],
                       key=lambda i: (not i.get("urgent"), str(i.get("due") or ""), str(i.get("ready_since") or "")))
        if not ready:
            bs.pop("would", None)
            continue
        urgent = any(i.get("urgent") or i.get("event") in cfg["urgent_events"] for i in ready)
        first = min((_ts(i.get("ready_since")) or now) for i in ready)
        why = None
        if not ep:
            why = "not configured"
        elif not ep.get("enabled"):
            why = "endpoint disabled"
        elif bs.get("key_invalid"):
            why = "key invalid"
        elif cfg.get("kill"):
            why = "kill switch on"
        elif not autopilot[0]:
            why = autopilot[1]
        elif (bs.get("wakes_day") == today and int(bs.get("wakes_today") or 0) >= int(cfg["caps"].get(b, 6))):
            why = "cap"
        elif _ts(bs.get("next_try_at")) and _ts(bs["next_try_at"]) > now:
            why = "backing off"
        elif not urgent and now - first < win:
            why = "coalescing"
        elif not urgent and _ts(bs.get("last_ok_at")) and now - _ts(bs["last_ok_at"]) < win:
            why = "cooldown"
        if why:
            bs["would"] = {"at": _iso(now), "why": why, "items": len(ready), "event": _instruction(ready)[0]}
            notes.append({"bot": b, "why": why, "items": len(ready)})
            continue
        bs.pop("would", None)
        cap_left = int(cfg["caps"].get(b, 6)) - (int(bs.get("wakes_today") or 0) if bs.get("wakes_day") == today else 0)
        n = int(cfg["max_ids"])
        chunks = [ready[i:i + n] for i in range(0, len(ready), n)][:max(1, cap_left)]
        for k, ch in enumerate(chunks):
            ev, text = _instruction(ch)
            more = k < len(chunks) - 1 or len(ready) > n * len(chunks)
            to_send.append({"bot": b, "payload": _payload(b, ev, ch, more, now, text), "item_ids": [i["id"] for i in ch]})
    return to_send, notes


def sweep_wakes(d: dict, cfg: dict, now: datetime, endpoints: dict, autopilot: tuple[bool, str], errors: list[str],
                skip=None) -> list[dict]:
    """Daily 07:00 ICT: wake a bot ONLY if no successful wake in 24 h AND it has open work (or its detector failed). No work and no
    wake for 24 h is normal: nothing is sent."""
    t = now.astimezone(ICT)
    if t.hour != int(cfg["sweep_hour_ict"]) or d.get("sweep_day") == t.date().isoformat():
        return []                                   # 07:00-07:59 ICT only (a deploy at 15:00 does not sweep)
    d["sweep_day"] = t.date().isoformat()
    out = []
    bad_bots = {WE.BY_EVENT[e]["bot"] for e in errors if e in WE.BY_EVENT and WE.BY_EVENT[e]["bot"]}
    for b in BOTS:
        if b in (skip or ()):
            continue                                # a normal wake goes out for this bot this minute
        ep, bs = endpoints.get(b), d["bots"].get(b) or {}
        if not (ep and ep.get("enabled")) or bs.get("key_invalid") or cfg.get("kill") or not autopilot[0]:
            continue
        last = _ts(bs.get("last_ok_at"))
        if last and now - last < timedelta(hours=24):
            continue
        open_ = [i for i in d["items"].values() if i.get("bot") == b and i["state"] in ("queued", "ready", "woken")]
        if not open_ and b not in bad_bots:
            continue
        ch = open_[: int(cfg["max_ids"])]
        out.append({"bot": b, "sweep": True, "item_ids": [i["id"] for i in ch],
                    "payload": _payload(b, "safety_sweep", ch, len(open_) > len(ch), now, SWEEP_TEXT)})
    return out


def _apply_result(d: dict, w: dict, res: dict, now: datetime, cfg: dict) -> None:
    b, p, nowi, today = w["bot"], w["payload"], _iso(now), _today(now)
    bs = d["bots"].setdefault(b, {})
    rec = {"wake_id": p["wake_id"], "bot": b, "event": p["event"], "item_ids": w["item_ids"], "sent_at": nowi, "more": p["more"],
           "code": res.get("code"), "ok": bool(res.get("ok")), "run_uuid": res.get("run_uuid"), "error": res.get("error"),
           "sweep": bool(w.get("sweep"))}
    d["wakes"][p["wake_id"]] = rec
    if len(d["wakes"]) > 300:
        for k in sorted(d["wakes"], key=lambda k: d["wakes"][k].get("sent_at") or "")[:len(d["wakes"]) - 300]:
            d["wakes"].pop(k, None)
    bs.update(last_wake_at=nowi, last_event=p["event"], last_wake_id=p["wake_id"], last_items=w["item_ids"][:25])
    if res.get("ok"):
        if bs.get("wakes_day") != today:
            bs.update(wakes_day=today, wakes_today=0)
        bs["wakes_today"] = int(bs.get("wakes_today") or 0) + 1
        bs.update(last_ok_at=nowi, run_uuid=res.get("run_uuid"), fail_streak=0, next_try_at=None, last_error_code=None, failing=False)
        for iid in w["item_ids"]:
            it = d["items"].get(iid)
            if it and it["state"] in ("ready", "queued", "woken"):
                it.update(state="woken", woken_at=nowi, wake_id=p["wake_id"], run_uuid=res.get("run_uuid"),
                          attempts=int(it.get("attempts") or 0) + 1)
            elif it:
                it["wake_id"] = it.get("wake_id") or p["wake_id"]
        _event(d, now, b, "woken" + (" (safety sweep)" if w.get("sweep") else ""), wake_id=p["wake_id"], items=len(w["item_ids"]), code=200)
        return
    bs["last_error_code"] = res.get("code")
    bs["last_error_at"] = nowi
    if res.get("code") == 401:
        bs["key_invalid"] = True                      # no retry storm: wait for the key to be set again (wake_config set)
        _event(d, now, b, "key invalid (401): no retry", wake_id=p["wake_id"], code=401)
        return
    streak = int(bs.get("fail_streak") or 0) + 1
    bo = cfg["backoff_min"]
    bs["fail_streak"] = streak
    if streak >= int(cfg["max_attempts"]):
        nxt = (now.astimezone(ICT) + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        bs.update(failing=True, next_try_at=_iso(nxt))
    else:
        bs["next_try_at"] = _iso(now + timedelta(minutes=float(bo[min(streak - 1, len(bo) - 1)])))
    _event(d, now, b, f"wake failed ({res.get('error')}); items kept, retry {bs['next_try_at']}", wake_id=p["wake_id"],
           code=res.get("code"))


# ------------------------------------------------------------------ stuck + exceptions
def stuck_items(d: dict, cfg: dict, now: datetime) -> dict:
    """{bot: [items]}: woken but not acked / done after stuck_h; or ready longer than 2 x the coalescing window with no wake while
    the bot could be woken (configured, enabled, key ok, not capped / backing off)."""
    out = {b: [] for b in BOTS}
    win2 = timedelta(minutes=2 * float(cfg["coalesce_min"]))
    for it in d["items"].values():
        b = it.get("bot")
        if b not in out:
            continue
        bs = d["bots"].get(b) or {}
        if it["state"] == "woken" and _ts(it.get("woken_at")) and now - _ts(it["woken_at"]) > timedelta(hours=float(cfg["stuck_h"])):
            out[b].append(it)
        elif (it["state"] == "ready" and bs.get("configured") and bs.get("enabled") and not bs.get("key_invalid")
              and (bs.get("would") or {}).get("why") in (None, "coalescing", "cooldown")
              and _ts(it.get("ready_since")) and now - _ts(it["ready_since"]) > win2):
            out[b].append(it)
    return out


def cos_tasks(d: dict | None = None, now: datetime | None = None) -> list[dict]:
    """Autopilot to-dos for the Chief of Staff (autoloop bot_tasks -> COS Weekly card): stuck items, cap reached, key invalid,
    failing endpoint. Never Vincent or Elle (edge cases go through escalate())."""
    d = d or _read()
    now = now or _now()
    cfg, out, today = config(), [], _today(now)
    st = stuck_items(d, cfg, now)
    for b in BOTS:
        bs, L = d["bots"].get(b) or {}, LABEL[b]
        if st[b]:
            labels = "; ".join(_label(i) for i in st[b][:4])
            out.append({"id": f"wake:{b}:stuck", "test_id": "-", "code": "WAKE_STUCK", "bot": "Chief of Staff",
                        "summary": f"{L}: {len(st[b])} wake item(s) stuck (woken, no ack after {cfg['stuck_h']} h, or ready with no wake): "
                                   f"{labels}. Check the {L} run (ops_summary view=wakes) and nudge or re-run it.", "why": "v236 wakes"})
        if (bs.get("would") or {}).get("why") == "cap":
            waiting = sum(1 for i in d["items"].values() if i.get("bot") == b and i["state"] == "ready")
            out.append({"id": f"wake:{b}:cap:{today}", "test_id": "-", "code": "WAKE_CAP", "bot": "Chief of Staff",
                        "summary": f"{L} wake cap reached: {waiting} item(s) waiting (cap {cfg['caps'].get(b)}/day). They wake tomorrow; "
                                   "raise the cap in state/wake_config.json only with Vincent's words.", "why": "v236 wakes"})
        if bs.get("key_invalid"):
            out.append({"id": f"wake:{b}:key", "test_id": "-", "code": "WAKE_KEY_INVALID", "bot": "Chief of Staff",
                        "summary": f"{L} webhook key was refused (401). Wakes stopped for {L}; ask Vincent to re-copy the key from the "
                                   f"'{L} wake' routine panel and run python3 -m core.wake_config set {b} on the server.", "why": "v236 wakes"})
        if bs.get("failing"):
            out.append({"id": f"wake:{b}:failing", "test_id": "-", "code": "WAKE_FAILING", "bot": "Chief of Staff",
                        "summary": f"{L} webhook failed {bs.get('fail_streak')} times (last status {bs.get('last_error_code')}; 400 = routine "
                                   f"paused or Active off). Items kept; retry tomorrow 00:00 ICT. Check the '{L} wake' routine is Active.",
                        "why": "v236 wakes"})
    return out


def escalate(d: dict, cfg: dict, now: datetime, live: bool) -> list[str]:
    """Edge cases only, to Vincent's Inbox (v230 problems.log, repeats merge): a key refused, a cap hit on 2 days in a week, an
    urgent (blocker) item stuck > blocker_stuck_h. Written in full: what happened, options, recommendation, what changes."""
    sent, esc = [], d.setdefault("escalations", {})
    week_ago = _today(now - timedelta(days=7))
    for b in BOTS:
        bs, L = d["bots"].get(b) or {}, LABEL[b]
        if (bs.get("would") or {}).get("why") == "cap":
            days = sorted(set((bs.get("cap_days") or []) + [_today(now)]))
            bs["cap_days"] = [x for x in days if x >= week_ago]
        cases = []
        if bs.get("key_invalid"):
            cases.append((f"key:{b}:{bs.get('last_error_at')}", f"{L} webhook key refused: {L} gets no wakes",
                          f"hole.fm called the '{L} wake' routine at {_ict_hm(bs.get('last_error_at'))} ICT and Grok answered 401 Invalid API key. "
                          f"Wakes for {L} stopped (no retries); its work items stay queued and nothing is lost.",
                          [f"Re-copy the key from the '{L} wake' routine panel and run python3 -m core.wake_config set {b} on the server",
                           f"Switch {L} wakes off for now (python3 -m core.wake_config disable {b}); its old timed routine keeps running",
                           "Leave it: no wakes for this bot until someone fixes the key"],
                          f"Re-copy the key (option 1): 2 minutes, wakes resume on the next minute.",
                          f"{L} is woken again for its waiting items within a minute of the new key."))
        if len(bs.get("cap_days") or []) >= 2:
            cases.append((f"cap:{b}:{_today(now)[:8]}", f"{L} hit its daily wake cap twice this week",
                          f"{L} reached {cfg['caps'].get(b)} wakes/day on {', '.join(bs['cap_days'][-3:])} (ICT). Extra items waited for the next day.",
                          [f"Raise {L}'s cap (state/wake_config.json caps.{b}) to {int(cfg['caps'].get(b, 6)) + 4}",
                           "Keep the cap: items wait a day when it is hit",
                           "Lengthen the coalescing window so each wake carries more items"],
                          "Keep the cap and lengthen the window to 20 min (option 3): fewer, fuller wakes, same daily cost.",
                          "Waiting items are batched more; no extra wakes."))
        for it in d["items"].values():
            if b == CHIEF:
                break                                   # v239: a COS copy (account alert) is escalated through Rosie's own item
            if it.get("bot") == b and it.get("urgent") and it["state"] in ("ready", "woken"):
                since = _ts(it.get("woken_at") or it.get("ready_since"))
                if since and now - since > timedelta(hours=float(cfg["blocker_stuck_h"])) and b == "rosie":   # v238: an alert, not a job
                    cases.append((f"stuck:{it['id']}", f"Rosie: ALERT FOR ELLE not relayed for {int((now - since).total_seconds() // 3600)} h ({_label(it)})",
                                  f"hole.fm handed this account alert to Rosie at {_ict_hm(since)} ICT and she has not acked it. The Chief of "
                                  "Staff was told after 3 h. Nothing on the account was changed.",
                                  ["Tell Elle yourself now (the alert line above is what she needs)", "Ask the Chief of Staff to re-run Rosie on this item",
                                   "Cancel this item (the account is fine)"],
                                  "Tell Elle yourself (option 1): only she has the logins.", "Elle checks the account today; the wake log shows the ack."))
                elif since and now - since > timedelta(hours=float(cfg["blocker_stuck_h"])):
                    cases.append((f"stuck:{it['id']}", f"{L}: urgent item stuck {int((now - since).total_seconds() // 3600)} h ({_label(it)})",
                                  f"The {it.get('kind', 'item').replace('_', ' ')} for {_label(it)} was handed to {L} at {_ict_hm(since)} ICT and "
                                  "nothing has happened since. The Chief of Staff was told after 3 h.",
                                  [f"Ask the Chief of Staff to re-run {L} on this item", "Let Claude take the job over (bridge executor claude)",
                                   "Cancel this item"],
                                  "Let Claude take it over (option 2): the job finishes today.", "The item is done by Claude; the wake log shows it."))
        for key, title, what, opts, rec, change in cases:
            if key in esc:
                continue
            esc[key] = _iso(now)
            if not live:
                continue
            try:
                import problems as PB
                PB.log(title=title, owner="ceo", raised_by="Chief of Staff", kind="blocker",
                       details=f"What happened: {what}\nWhat changes: {change}", asks_for=opts, recommendation=rec,
                       severity="high", actor="wake_dispatch", request_id=f"v236-wake-{key}"[:120])
                sent.append(key)
            except Exception as exc:  # noqa: BLE001
                _event(d, now, b, f"escalation not logged ({type(exc).__name__})")
    return sent


# ------------------------------------------------------------------ the tick
def tick(dry: bool = False, now: datetime | None = None, post=None, endpoints: dict | None = None,
         autopilot: tuple[bool, str] | None = None, snap: dict | None = None) -> dict:
    """Evaluate every detector, reconcile the items, send what is due. dry: compute and return what WOULD be sent; write nothing."""
    now = now or _now()
    cfg = config()
    post = post or http_post
    endpoints = endpoints if endpoints is not None else {b: _endpoint(b) for b in BOTS}
    autopilot = autopilot or autopilot_on()
    if not STATE.is_dir():
        STATE.mkdir(parents=True, exist_ok=True)
    tl = open(TICK_LOCK, "a")
    try:
        fcntl.flock(tl, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        tl.close()
        return {"skipped": "another tick is running"}
    try:
        t0 = time.time()
        if dry:
            d = _read()
            sn = snap or WE.snapshot(d.get("inputs") or {}, d.get("cache") or {}, now - timedelta(minutes=5))
            sn["now"] = now
            rep = reconcile(d, _detect(d, sn, cfg, now), now, cfg)
            send, notes = plan_wakes(d, cfg, now, endpoints, autopilot)
            send += sweep_wakes(d, cfg, now, endpoints, autopilot, rep["errors"], skip={w["bot"] for w in send})
            return {"dry_run": True, "autopilot": autopilot[1], "kill": cfg.get("kill"), "reconcile": rep, "would_send": [
                {"bot": w["bot"], "payload": w["payload"]} for w in send], "waiting": notes,
                "configured": {b: bool(endpoints.get(b)) for b in BOTS}, "ms": int(1000 * (time.time() - t0))}
        with _locked() as d:
            _carousel_cmds(d, now)
            sn = snap or WE.snapshot(d.get("inputs") or {}, d.setdefault("cache", {}), now - timedelta(minutes=5))
            sn["now"] = now
            rep = reconcile(d, _detect(d, sn, cfg, now), now, cfg)
            send, notes = plan_wakes(d, cfg, now, endpoints, autopilot)
            send += sweep_wakes(d, cfg, now, endpoints, autopilot, rep["errors"], skip={w["bot"] for w in send})
            for w in send:
                for iid in w["item_ids"]:
                    if iid in d["items"]:
                        d["items"][iid]["sending"] = w["payload"]["wake_id"]
            d["last_tick"] = {"at": _iso(now), "ms": None, "reconcile": rep, "autopilot": autopilot[1], "kill": bool(cfg.get("kill"))}
        results = []
        for w in send:                                       # POSTs outside the store lock (acks are never blocked by a slow bot)
            ep = endpoints.get(w["bot"]) or {}
            results.append((w, post(ep.get("url"), ep.get("key"), w["payload"], cfg)))
        with _locked() as d:
            for w, res in results:
                for iid in w["item_ids"]:
                    (d["items"].get(iid) or {}).pop("sending", None)
                _apply_result(d, w, res, now, cfg)
            esc = escalate(d, cfg, now, live=True)
            d["last_tick"]["ms"] = int(1000 * (time.time() - t0))
        return {"reconcile": rep, "sent": [{"bot": w["bot"], "event": w["payload"]["event"], "items": len(w["item_ids"]),
                                            "code": r.get("code"), "ok": r.get("ok")} for w, r in results],
                "waiting": notes, "escalated": esc, "autopilot": autopilot[1], "ms": int(1000 * (time.time() - t0))}
    finally:
        fcntl.flock(tl, fcntl.LOCK_UN)
        tl.close()


def _carousel_cmds(d: dict, now: datetime) -> None:
    """v245: apply the carousel commands bots sent in wake_ack notes (core/carousel_plan.py, root). Never stops the tick."""
    pend = [c for c in d.get("carousel_cmds") or [] if c.get("state") == "queued"]
    if not pend:
        return
    try:
        import carousel_plan as CP
        r = CP.tick(now=now, cmds=pend, wake_items=d.get("items") or {})
        res = {x.get("id"): x for x in r.get("cmds") or []}
        for c in pend:
            x = res.get(c["id"]) or {}
            c.update(state="applied" if x.get("ok") else "refused", done_at=_iso(now),
                     result=("; ".join(x.get("result") or []) if x.get("ok") else str(x.get("error") or "not applied"))[:300])
            _event(d, now, c["bot"], f"carousel command {c['state']}: {c['result'][:120]}")
    except Exception as exc:  # noqa: BLE001
        _event(d, now, "carousel_maker", f"carousel commands not applied yet ({type(exc).__name__})")


def from_autoloop(guide: dict, bot_tasks: list, write: bool, now_iso: str | None = None) -> list[dict]:
    """Called by core/autoloop.run() every hour: saves what the guide says (Reads due, the bots' to-dos, qualified accounts with no
    role) as detector inputs, and returns the Chief of Staff's wake to-dos (stuck / cap / key / failing) for the same card path.
    No LLM, no POST here (the 1-minute timer sends)."""
    reads = sorted({str(g.get("test_id")) for g in guide.get("tests") or [] for s in g.get("steps") or []
                    if s.get("code") == "ENTER_READINGS" and g.get("test_id") and not str(g.get("test_id")).startswith("plan:")})
    slots = []
    try:
        import account_stage as AS
        for a in AS.build().get("accounts") or []:
            if a.get("stage") == "qualified":
                slots.append({"profile_id": a.get("profile_id"), "handle": a.get("handle") or a.get("label")})
    except Exception:  # noqa: BLE001
        pass
    inputs = {"at": now_iso or _iso(_now()), "reads": [{"test_id": t} for t in reads], "slots": slots,
              "bot_tasks": [{k: t.get(k) for k in ("id", "test_id", "code", "bot")} for t in bot_tasks or []
                            if not str(t.get("id") or "").startswith("wake:")]}
    if not write:
        return cos_tasks()
    with _locked() as d:
        d["inputs"] = inputs
        tasks = cos_tasks(d)
    try:                                   # v239: CEO asks made obsolete by the Production auto-release rule close themselves
        import production_autorelease as AR
        if AR.rule().get("on"):
            AR.cards()
    except Exception:  # noqa: BLE001  never stops the hourly run
        pass
    return tasks


# ------------------------------------------------------------------ ack (MCP ops_update action wake_ack)
def ack(wake_id: str, item_ids: list, state: str, bot: str, note: str = "", by: str = "") -> dict:
    """A bot reports back. wake_id must exist and belong to this bot; every item must be in that wake (a bot cannot ack another
    bot's item). Re-delivered acks for done items are no-ops."""
    import wake_config as WC
    b = WC.bot_id(bot)
    if not b:
        raise ValueError("bot must be one of: " + ", ".join(LABEL.values()))
    if state not in ACK_STATES:
        raise ValueError("state must be one of " + ", ".join(ACK_STATES))
    ids = [str(x) for x in (item_ids or [])][:50]
    if not ids:
        raise ValueError("item_ids is empty")
    now, cfg = _now(), config()
    cmds, refused, cid = None, None, None
    try:                                   # v245: a carousel command in the note (CONFIRM / EDIT / ... / AUDIT / SUBMIT), role-checked
        import carousel_plan as CP
        if CP.is_command(note):
            cmds = CP.check(b, note)
    except ValueError as exc:
        refused = str(exc)[:200]
    if refused:
        with _locked() as d:
            _event(d, now, b, f"carousel command refused: {refused}", wake_id=wake_id)
        raise ValueError("carousel command refused: " + refused)
    with _locked() as d:
        w = d["wakes"].get(str(wake_id or ""))
        if not w:
            raise ValueError("unknown wake_id")
        if w.get("bot") != b:
            raise ValueError("this wake was not sent to " + LABEL[b])
        foreign = [i for i in ids if i not in (w.get("item_ids") or [])]
        if foreign:
            raise ValueError(f"{len(foreign)} item(s) are not in this wake")
        nowi, res = _iso(now), {}
        for iid in ids:
            it = d["items"].get(iid)
            if not it:
                res[iid] = "gone"
                continue
            if it["state"] in ("done", "cancelled"):
                res[iid] = f"no-op ({it['state']})"
                continue
            it["last_ack"] = {"at": nowi, "state": state, "note": str(note or "")[:200], "by": str(by or b)[:60]}
            if state == "acked":
                it.update(state="acked", acked_at=nowi)
            elif state == "done":
                it.update(state="done", done_at=nowi, acked_at=it.get("acked_at") or nowi, why="acked done by " + LABEL[b])
            else:
                it.update(state=state, rearm_at=_iso(now + timedelta(hours=float(cfg["rearm_h"]))),
                          why=f"{state} by {LABEL[b]}: {str(note or '')[:120]}")
            res[iid] = it["state"]
        w.setdefault("acks", []).append({"at": nowi, "state": state, "n": len(ids)})
        _event(d, now, b, f"ack {state}", wake_id=wake_id, items=len(ids))
        if cmds:                           # v245: applied by the 1-minute root tick (this worker may write wake_items.json only)
            cid = "cc_" + uuid.uuid4().hex[:10]
            d["carousel_cmds"] = (d.get("carousel_cmds") or [])[-99:] + [{"id": cid, "bot": b, "note": str(note)[:1000], "by": str(by or b)[:60],
                                                                          "at": nowi, "wake_id": wake_id, "state": "queued"}]
            _event(d, now, b, f"carousel command queued ({', '.join(c['verb'] for c in cmds)})", wake_id=wake_id)
    out = {"wake_id": wake_id, "bot": LABEL[b], "items": res}
    if cmds:
        out["carousel_command"] = {"id": cid, "state": "queued", "applies": "within 1 minute (ops_summary view=wakes carousels.commands)"}
    return out


def endpoint_changed(bot: str, what: str) -> None:
    with _locked() as d:
        bs = d["bots"].setdefault(bot, {})
        if what in ("set", "enabled", "cleared"):
            bs.update(key_invalid=False, fail_streak=0, next_try_at=None, failing=False)
        _event(d, _now(), bot, f"endpoint {what}")


def probe(bot: str) -> dict:
    """One harmless POST {"v":1,"event":"probe"} to a configured bot (Vincent runs it after setting the key). Not counted."""
    if bot not in BOTS:
        return {"ok": False, "error": "unknown bot"}
    ep = _endpoint(bot)
    if not ep:
        return {"ok": False, "error": "not configured"}
    res = http_post(ep["url"], ep["key"], {"v": 1, "event": "probe"}, config())
    with _locked() as d:
        bs = d["bots"].setdefault(bot, {})
        bs["last_probe"] = {"at": _iso(_now()), "code": res.get("code"), "ok": res.get("ok")}
        if res.get("code") == 401:
            bs.update(key_invalid=True, last_error_code=401, last_error_at=_iso(_now()))
        _event(d, _now(), bot, "probe", code=res.get("code"))
    return {"ok": res.get("ok"), "code": res.get("code"), "run_uuid": res.get("run_uuid"), "error": res.get("error")}


# ------------------------------------------------------------------ views (panel, COS log, plan) - never a secret
def _bot_view(d: dict, b: str, cfg: dict, now: datetime, st: dict) -> dict:
    bs = d["bots"].get(b) or {}
    mine = [i for i in d["items"].values() if i.get("bot") == b]
    cnt = {s: sum(1 for i in mine if i["state"] == s) for s in OPEN}
    today = _today(now)
    n_today = int(bs.get("wakes_today") or 0) if bs.get("wakes_day") == today else 0
    open_n = sum(cnt[s] for s in ("queued", "ready", "woken", "acked"))
    if bs.get("key_invalid"):
        status = "key_invalid"
    elif st[b]:
        status = "stuck"
    elif not bs.get("configured"):
        status = "not_configured"
    elif not bs.get("enabled"):
        status = "off"
    elif bs.get("failing") or (bs.get("would") or {}).get("why") in ("cap", "backing off"):
        status = "waiting"
    elif cnt["ready"] or cnt["woken"]:
        status = "waiting"
    else:
        status = "ok"
    owner = WE._load(STATE / "wake_teams.json", {}).get(b) or {}     # v250: which team owns the bot (wake-team writes it)
    return {"bot": b, "label": LABEL[b], "team": owner.get("team"), "team_since": owner.get("since"),
            "configured": bool(bs.get("configured")), "enabled": bool(bs.get("enabled")), "status": status,
            "last_wake_at": bs.get("last_wake_at"), "last_wake_ict": _ict_hm(bs.get("last_wake_at")), "last_event": bs.get("last_event"),
            "last_items": (bs.get("last_items") or [])[:10], "run_uuid": bs.get("run_uuid"), "last_ok_ict": _ict_hm(bs.get("last_ok_at")),
            "last_ok_at": bs.get("last_ok_at"), "last_error_code": bs.get("last_error_code"), "key_invalid": bool(bs.get("key_invalid")),
            "open": open_n, "counts": {k: v for k, v in cnt.items() if v}, "stuck": [i["id"] for i in st[b]][:10],
            "today": n_today, "cap": int(cfg["caps"].get(b, 6)), "waiting_why": (bs.get("would") or {}).get("why")}


def status(now: datetime | None = None) -> dict:
    """GET /api/wake/status: one row per bot for the Wakes panel."""
    now = now or _now()
    d, cfg = _read(), config()
    st = stuck_items(d, cfg, now)
    lt = d.get("last_tick") or {}
    return {"as_of": d.get("updated_at"), "as_of_ict": _ict_hm(d.get("updated_at")), "tick_at": lt.get("at"), "tick_ms": lt.get("ms"),
            "teams_note": "team = who answers this bot's wakes: grok (Grok Bot routine) or claude (OpenBot agent). One team per bot; "
                          "the other team's copy keeps its wake and job routines off, so nothing runs twice.",
            "autopilot": lt.get("autopilot"), "kill": bool(cfg.get("kill")), "coalesce_min": cfg["coalesce_min"],
            "bots": [_bot_view(d, b, cfg, now, st) for b in BOTS],
            "note": "Bots wake only when hole.fm has work for them. Not configured = no webhook key yet (Vincent sets it with "
                    "core.wake_config); items wait, nothing is lost."}


def wake_log(now: datetime | None = None) -> dict:
    """The Chief of Staff's read (MCP ops_summary view=wakes): per bot configured yes/no (never the key), last wake + event + item
    ids + run_uuid, item states, open counts, stuck items, wakes today vs cap, last success, last error (status code only)."""
    now = now or _now()
    d, cfg = _read(), config()
    st = stuck_items(d, cfg, now)
    bots = {}
    for b in BOTS:
        v = _bot_view(d, b, cfg, now, st)
        items = sorted([i for i in d["items"].values() if i.get("bot") == b and i["state"] in OPEN],
                       key=lambda i: (b in ("rosie", CHIEF) and not i.get("urgent"), str(i.get("due") or "")))[:4 if b in ("rosie", CHIEF) else 8]   # v238/v239: Rosie + COS lines are longer
        v["items"] = [{"id": i["id"], "state": i["state"], "kind": i.get("kind"), "ref": i.get("ref"),
                       "label": _label(i)[:80] if i.get("label") else _label(i),
                       **({"held": WE.clean(i.get("held_reason"))[:90]} if i["state"] == "held" else {})} for i in items]
        for k in ("last_wake_at", "last_ok_at", "enabled", "label", "bot"):
            v.pop(k, None)
        bots[b] = v
    out = {"as_of_ict": _ict_hm(d.get("updated_at")), "autopilot": (d.get("last_tick") or {}).get("autopilot"),
           "kill": bool(cfg.get("kill")), "coalesce_min": cfg["coalesce_min"], "stuck_h": cfg["stuck_h"], "bots": bots,
           "ack": "ops_update action=wake_ack wake_id item_ids state(acked|done|failed|skipped) bot"}
    try:                                   # v245: this week's carousel plan + Elle's training (the Carousel Maker's read)
        import carousel_plan as CP
        out["carousels"] = CP.summary(now, compact=True)
        out["carousels"]["commands"] = [{k: c.get(k) for k in ("id", "bot", "state", "result", "at")}
                                        for c in (d.get("carousel_cmds") or [])[-5:]]
        if out["carousels"].get("plan") or out["carousels"].get("clusters"):
            out["carousels"]["how"] = CP.HOW
    except Exception as exc:  # noqa: BLE001  additive only
        out["carousels"] = {"error": type(exc).__name__}
    return out


_CACHE: dict = {}
_CLOCK = threading.Lock()


def cached(name: str, fn, ttl: float, key=None):
    """Single-flight cache for the dashboard routes: one build at a time, others wait and share it (v233 lesson)."""
    with _CLOCK:
        c = _CACHE.get(name)
        if c and c["key"] == key and time.time() - c["at"] < ttl:
            return c["v"]
        v = fn()
        _CACHE[name] = {"key": key, "at": time.time(), "v": v}
        return v


def plan_view(now: datetime | None = None) -> dict:
    """GET /api/wake/plan: this week's Reel jobs per account · cluster (2 per cluster per Production account), state, owner."""
    now = now or _now()
    d = _read()
    sn = WE.snapshot(d.get("inputs") or {}, {}, now - timedelta(minutes=5), rvs=False, coo=False, ceo=False)   # the plan needs no finished-Reel / COO / CEO scan
    sn["now"] = now
    rows = WE.plan_rows(sn, d["items"])
    ws = sn["week_start"]
    return {"week": sn["week"], "week_ict": f"{ws.strftime('%a %d %b')} - {(ws + timedelta(days=6)).strftime('%a %d %b')} ICT",
            "rule": "2 Reels per cluster per Production account per week (Vincent); Tests have no quota", "rows": rows,
            "as_of": _iso(now)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="v236 wake dispatcher")
    ap.add_argument("--tick", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="print what WOULD be sent; write nothing")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--log", action="store_true")
    ap.add_argument("--plan", action="store_true")
    a = ap.parse_args(argv)
    if a.dry_run:
        r = tick(dry=True)
    elif a.tick:
        r = tick()
    elif a.log:
        r = wake_log()
    elif a.plan:
        r = plan_view()
    else:
        r = status()
    print(json.dumps(r, indent=1, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
