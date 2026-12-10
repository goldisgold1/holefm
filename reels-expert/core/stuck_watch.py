"""stuck_watch (stuckwatch-1110): the one catch for work that stopped moving. The feedback box of the factory.

Vincent 2026-11-10: "We ran into a lot of problem do something and look at all the logic we keep find new problem everyday" and
"Address these issue to the root use /system-thinking and /imperium-systems, make them antifrsgile".

Every fault of Nov 9-10 was one of five kinds, and each was found by a person noticing something missing:
  1 a once-only key on the container, not the new thing      2 a bot's answer believed instead of the record
  3 a gate nobody can pass in time                           4 one thing under two names        5 a count that cannot match its rows
This module does not fix a kind; it makes every kind VISIBLE within the hour, whatever caused it, by judging the record:
  asks      a wake item a bot took (acked) with nothing since for ASK_STALL_H, sent with no answer, waiting unsent, or failed
  jobs      bridge jobs of the last 48 h by end state and reason (yield = completed / all ended)
  stages    per sub-system (qualification, stage_a, production): Reels needed / with video / posted, and what the unposted wait on
  checks    cross-checks that fail when two parts disagree (kinds 4 and 5)
  doctor    ONE verdict in a fixed order (server -> asks -> jobs -> people -> posting): the first group over its line
Outputs: state/stuck_watch.json (latest), state/stuck_daily.jsonl (one row per ICT day, yesterday's numbers: the daily log),
the STUCK block of the CEO Morning Report (only while something is over its line), and at most ONE one-off a day per bot
listing the asks it parked ("stuck-<bot>-<date>"). Reads only, except its own files and that one-off. Spends nothing.
Off: state/stuck_watch.json {"on": false}. Lines (TARGET) in LINES below. Run: python -m core.stuck_watch [--dry]"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("SW_STATE_DIR") or ROOT / "state")
STORE = STATE / "stuck_watch.json"
DAILY = STATE / "stuck_daily.jsonl"
QUEUE_URI = os.environ.get("SW_QUEUE_URI") or "file:/var/lib/dot-bridge/queue.sqlite?mode=ro"
HEALTH = Path(os.environ.get("SW_HEALTH") or "/var/lib/holefm-health/status.json")
ICT = timezone(timedelta(hours=7))
ASK_STALL_H = 6        # TARGET: an ask taken this long ago with nothing since is parked
SENT_STALL_H = 6       # TARGET: delivered, no answer
WAIT_STALL_H = 3       # TARGET: ready but not delivered (a cap or a dead route)
LINES = {"asks_parked": 5, "job_yield_pct": 50, "reels_waiting_person": 5, "posts_failed_24h": 3}   # TARGET: over (or under) = shown
OWN_KEYS = ("oneoff:stuck-", "oneoff:makereels-")   # our own reminders are never counted as parked asks (no loop)
PERSON = re.compile(r"\b(elle|vincent|owner|coo|ceo)\b", re.I)
WAITS = re.compile(r"\b(wait|waits|waiting|asked|needs|approve|approval|decision|click|answer|confirm)\w*", re.I)
ADD = None             # test hook: fn(task); default review_queue._oneoff_add


def _ts(v) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def classify_asks(items: list, now: datetime) -> list[dict]:
    """Wake items that are not moving. Judged by state + age only; the note only tells whether a named person is awaited."""
    out = []
    for i in items:
        key, st, bot = str(i.get("key") or ""), i.get("state"), str(i.get("bot") or "")
        if not bot or key.startswith(OWN_KEYS):
            continue
        la = i.get("last_ack") or {}
        note = str(la.get("note") or "")
        if st == "acked":
            t, kind, line = _ts(la.get("at")) or _ts(i.get("acked_at")), "taken, nothing since", ASK_STALL_H
        elif st == "woken":
            t, kind, line = _ts(i.get("woken_at")), "sent, no answer", SENT_STALL_H
        elif st == "held" and i.get("held_reason"):   # lights3-1202: held on purpose by a rule (gold check, launch hold, a stopped bot)
            t, kind, line = _ts(i.get("ready_since")) or _ts(i.get("created_at")), "held by a rule", WAIT_STALL_H
            note = str(i.get("held_reason") or "")
        elif st in ("ready", "queued", "held"):
            t, kind, line = _ts(i.get("ready_since")) or _ts(i.get("created_at")), "waiting to be sent", WAIT_STALL_H
        elif st == "failed":
            t, kind, line = _ts(la.get("at")) or _ts(i.get("woken_at")), "bot answered failed", 0
        else:
            continue
        if not t:
            continue
        age = (now - t).total_seconds() / 3600
        if age < line:
            continue
        out.append({"bot": bot, "key": key[-60:], "kind": kind, "age_h": round(age), "note": note[:140],
                    "waits_on_person": bool(st == "acked" and PERSON.search(note) and WAITS.search(note))})
    return sorted(out, key=lambda x: -x["age_h"])


def nudges(asks: list, store: dict, now: datetime) -> list[dict]:
    """At most one one-off a day per bot for the asks it took and parked (not the ones that wait on a named person)."""
    day = now.astimezone(ICT).date().isoformat()
    slot = day + ("-pm" if now.astimezone(ICT).hour >= 13 else "")   # ladder-1112: two nudges a day (morning, afternoon)
    sent = (store.get("nudged") or {}).get(slot) or []
    by: dict = {}
    for a in asks:
        if a["kind"] == "taken, nothing since" and not a["waits_on_person"]:
            by.setdefault(a["bot"], []).append(a)
    out = []
    for bot, rows in sorted(by.items()):
        if bot in sent or bot == "chief":
            continue
        oldest = rows[0]
        out.append({"key": f"stuck-{bot}-{slot}", "bot": bot, "ref": f"{len(rows)} parked asks", "account": "Stuck work (stuck_watch)",
                    "note": (f"You took {len(rows)} ask{'s' if len(rows) != 1 else ''} {ASK_STALL_H} h+ ago with nothing since (oldest {oldest['age_h']} h: "
                             f"{oldest['key'][-44:]}). For each: do it now, or ack with the exact block and who clears it.")[:200],
                    "added_at": _iso(now), "by": "stuck_watch (stuckwatch-1110)", "done": False})
    return out


def doctor(s: dict) -> dict:
    """ONE verdict, fixed order: outside/server first, then upstream before downstream. The first group over its line wins."""
    srv = [a for a in s.get("server_alerts") or []]
    parked = [a for a in s.get("asks") or [] if a["kind"] not in ("bot answered failed", "held by a rule") and not a["waits_on_person"]]
    j = s.get("jobs") or {}
    ended = sum(j.get(k, 0) for k in ("completed", "blocked", "failed", "cancelled"))
    yld = round(100 * j.get("completed", 0) / ended) if ended else None
    person = sum(x.get("waiting_person", 0) for x in (s.get("stages") or {}).values())
    pf = s.get("posts_failed_24h", 0)
    if srv:
        return {"step": "server", "text": f"Server first: {srv[0]}", "n": len(srv)}
    if s.get("checks_failed"):
        return {"step": "checks", "text": f"Two parts disagree: {s['checks_failed'][0]}", "n": len(s["checks_failed"])}
    if len(parked) >= LINES["asks_parked"]:
        top = {}
        for a in parked:
            top[a["bot"]] = top.get(a["bot"], 0) + 1
        b = max(top, key=top.get)
        return {"step": "asks", "text": f"{len(parked)} asks to bots are parked ({b} holds {top[b]}, oldest {parked[0]['age_h']} h)", "n": len(parked)}
    if yld is not None and ended >= 6 and yld < LINES["job_yield_pct"]:
        return {"step": "jobs", "text": f"Only {j.get('completed', 0)} of {ended} Reel jobs finished in 48 h ({yld}%)", "n": ended - j.get("completed", 0)}
    if person >= LINES["reels_waiting_person"]:
        return {"step": "people", "text": f"{person} finished Reels wait on a person (Review / Remakes)", "n": person}
    if pf >= LINES["posts_failed_24h"]:
        return {"step": "posting", "text": f"{pf} posts failed in the last 24 h", "n": pf}
    return {"step": "none", "text": "Nothing is over its line", "n": 0}


# Order matters: a rule stop is named before a person (the R-SOURCE-VIDEO text quotes Vincent, which is not "waiting on Vincent").
# honest-count-1111 (Vincent 2026-11-11 "Yes, fix the count"): a Reel made without the source video, or one that failed QA,
# can never post as it is. It is old stock that needs a remake or a retire, not a finished Reel waiting to post.
BLOCK_CLASS = (("needs_remake", ("R-SOURCE-VIDEO", "QA is failed")),
               ("rule_stop", ("was cancelled", "not from the media tool", "no server job made")),
               ("waiting_person", ("Review ->", "in Review", "Remakes", "QA is needs_review", "cap card", "decision in")),
               ("waiting_analyst", ("Analyst",)),
               ("link", ("download", "HTTP", "expired")))


def _class(blockers: list) -> str:
    text = " | ".join(blockers)
    for name, words in BLOCK_CLASS:
        if any(w in text for w in words):
            return name
    return "other"


def _stages() -> tuple[dict, list]:
    _REMAKE.clear()   # remakelist-1112
    import reel_post as RP
    import reel_workspace as RW
    import state as S
    posts = RP._read()["posts"]
    live = {(p.get("ec_id"), p.get("rv_id")) for p in posts if p.get("status") in ("queued", "scheduled", "sent", "uploading", "published")}
    names = {"account_qualification": "qualification", "stage_a": "stage_a", "usr_repair": "stage_a", "stage_b": "production",
             "c2": "production", "production": "production", "production_usr_repair": "production"}
    out = {k: {"no_video": 0, "video_not_posted": 0, "scheduled_or_posted": 0, "ready_to_post": 0, "held": 0, "needs_remake": 0, "waiting_person": 0, "waiting_analyst": 0,
               "rule_stop": 0, "link": 0, "other": 0} for k in ("qualification", "stage_a", "production")}
    camps: dict = {}
    now = datetime.now(timezone.utc)
    recent = {p.get("test_id") for p in posts if (_ts(p.get("at")) or now - timedelta(days=99)) > now - timedelta(days=14)}   # a Test in play
    held_rv = set()
    try:   # qualification Reels held on purpose (a held account or a held bank Reel) are not "ready with nobody scheduling"
        import qual_autoschedule as QAS
        held_rv = {(h.get("ec_id"), h.get("rv_id")) for h in QAS.run(dry=True).get("held") or []}
    except Exception:  # noqa: BLE001
        pass
    for card in RW._read()["cards"]:
        w = card.get("workspace") or {}
        if w.get("deleted_at") or w.get("archived_at"):
            continue
        tids = sorted({t.get("test_id") for t in w.get("test_assignments") or [] if isinstance(t, dict) and t.get("test_id")})
        if len(tids) != 1:
            continue
        tid = tids[0]
        if tid not in camps:
            camps[tid] = S.get_campaign(tid) or {}
        c = camps[tid]
        sub = names.get(str(c.get("ofm_stage") or c.get("stage") or ""))
        if not sub or c.get("archived") or c.get("verdict") or c.get("closed"):
            continue
        made = _ts(c.get("created"))
        if tid not in recent and not (made and made > now - timedelta(days=21)):
            continue   # an old Test nobody closed: not in play, not counted
        for v in card.get("variants") or []:
            o = out[sub]
            if v.get("published_url") or (card["id"], v.get("id")) in live:
                o["scheduled_or_posted"] += 1
            elif not v.get("output"):
                o["no_video"] += 1
            else:
                if (card["id"], v.get("id")) in held_rv:
                    o["video_not_posted"] += 1
                    o["held"] += 1
                    continue
                try:
                    chk = RP.check(card["id"], v["id"], tid)
                    cls = "ready_to_post" if chk.get("ok") else _class(chk.get("blockers") or [])
                except Exception:  # noqa: BLE001
                    cls = "other"
                if cls == "needs_remake":   # remakelist-1112: remember it for the Remakes list
                    _REMAKE.append({"ec_id": card["id"], "rv_id": v.get("id"), "why": " | ".join(chk.get("blockers") or [])[:200],
                                    "source_url": str(card.get("source_url") or "")})
                if cls != "needs_remake":   # honest-count-1111: old stock is counted apart
                    o["video_not_posted"] += 1
                o[cls] += 1
    return out, posts


def _failed_24h(posts: list, now: datetime) -> int:
    """honest-count-1111: failed posts of the last 24 h that are still a problem. A failed post whose Reel was sent again and
    is now scheduled or posted on the same account is solved, so it is not counted."""
    okst = ("queued", "scheduled", "sent", "uploading", "published")
    good = {(p.get("ec_id"), p.get("rv_id"), p.get("profile_id")) for p in posts if p.get("status") in okst}
    return sum(1 for p in posts if p.get("status") == "failed" and (_ts(p.get("at")) or now - timedelta(days=9)) > now - timedelta(hours=24)
               and (p.get("ec_id"), p.get("rv_id"), p.get("profile_id")) not in good)


def cluster_one_state(st: dict) -> str | None:
    """upbank-1125 Task 0.7, pure: no cluster id may be live and archived (or merged) at once. A plain sentence, or None."""
    import cluster_bank as CB
    bad = CB.one_state_problems(st or {})
    return (f"{len(bad)} cluster(s) are marked live and archived at once: " + ", ".join(bad[:6])) if bad else None


def creators_one_list(ws: dict, src: dict) -> str | None:
    """upbank-1125 Task 0.6, pure: every research-workspace creator must also be on the Sourcing list (the one creator list).
    Returns a plain sentence naming the missing ones, or None."""
    have = {str(k).lstrip("@").lower() for k in ((src or {}).get("handles") or {})}
    miss = sorted(str(k).lstrip("@").lower() for k in ((ws or {}).get("creators") or {}) if str(k).lstrip("@").lower() not in have)
    if not miss:
        return None
    return f"{len(miss)} creator(s) in the research workspace are not on the Sourcing list: " + ", ".join("@" + m for m in miss[:5])


def fingerprints_stale(index: dict | None, now: datetime) -> str | None:
    """market-machine plan1 T4, pure: the nightly fingerprint job (reels-fingerprints, 03:30 ICT) feeds the market map. A plain
    sentence when its last write (state/fingerprints/index.json "at") is over 48 h old or missing, else None."""
    at = (index or {}).get("at")
    if not at:
        return "the market map's fingerprint job has never written (reels-fingerprints timer)"
    try:
        age_h = (now - datetime.fromisoformat(str(at).replace("Z", "+00:00"))).total_seconds() / 3600
    except ValueError:
        return "the market map's fingerprint file has an unreadable date"
    if age_h > 48:
        return f"the market map's fingerprints are {int(age_h)} h old: the nightly job (reels-fingerprints) has not written since {str(at)[:16]}"
    return None


def batch_slot_mismatch(plan: dict | None, wake_items: list | dict | None = None) -> list[str]:
    """Kind 5 cross-check (coder-1205): a batch whose status is done must not leave non-held slots unfinished or batch wake items acked."""
    bad: list[str] = []
    cur = (plan or {}).get("current") or {}
    bid = cur.get("id")
    if cur and cur.get("status") == "done":
        undone = [s for s in (cur.get("slots") or []) if not s.get("done") and not s.get("held")]
        if undone:
            bad.append(f"batch {bid} says done ({cur.get('done')} of {cur.get('total')}), yet {len(undone)} slot(s) are not done")
        rows = (wake_items or {}).values() if isinstance(wake_items, dict) else (wake_items or [])
        prefix = f"batch:{bid}:"
        stale = [i for i in rows if isinstance(i, dict) and str(i.get("key") or "").startswith(prefix) and i.get("state") == "acked"]
        if stale:
            bad.append(f"batch {bid} says done, yet {len(stale)} batch wake item(s) remain acked")
    return bad


def orphaned_story_fix_oneoffs(wake_oneoff: dict, pipe: dict) -> str | None:
    """coder-1208: flag open review-fix-story-* oneoffs whose Story master is missing from story_masters."""
    if not isinstance(wake_oneoff, dict) or not isinstance(pipe, dict) or "story_masters" not in pipe:
        return None
    masters = pipe.get("story_masters") or {}
    bad = 0
    for t in wake_oneoff.get("tasks") or []:
        if not isinstance(t, dict) or t.get("done"):
            continue
        k = str(t.get("key") or "")
        ref = str(t.get("ref") or "")
        if k.startswith("review-fix-story-") and ref.startswith("story:") and ref[6:] not in masters:
            bad += 1
    return f"{bad} open review-fix-story wake(s) point to Story masters missing from story_masters" if bad else None


def _checks(posts: list, items: list | None = None) -> list[str]:
    """Cross-checks between parts (kinds 4 and 5). Each returns a plain sentence when the two sides disagree."""
    bad = []
    try:   # the qualification flow's own count vs the post rows
        import qual_flow as QF
        d = QF._load(QF.STORE, {}) or {}
        ps = QF._posts()
        for pid, st in (d.get("sets") or {}).items():
            b = QF._batch_state(pid, d, ps)
            tid = st.get("test_id")
            real = sum(1 for p in posts if p.get("profile_id") == pid and p.get("status") in ("queued", "scheduled", "sent", "uploading", "published")
                       and (not tid or p.get("test_id") == tid) and str(p.get("request_id") or "").startswith(("qfpost", "qfauto")))
            if b.get("released") and real and b.get("scheduled", 0) < real:
                bad.append(f"qualification count for {pid} says {b.get('scheduled')} scheduled, the post list has {real}")
    except Exception:  # noqa: BLE001
        pass
    try:   # a scheduled post whose Reel file this server cannot find (one file, two names)
        import reel_post as RP
        import reel_workspace as RW
        outs = {(c.get("id"), v.get("id")): str(v.get("output") or "") for c in RW._read()["cards"] for v in c.get("variants") or []}
        for p in posts:
            if p.get("status") not in ("queued", "scheduled"):
                continue
            o = outs.get((p.get("ec_id"), p.get("rv_id")), "")
            if "/api/reel-workspace/media/" in o:
                import media_gate as MG
                name = MG._own_path(o).split("/api/reel-workspace/media/", 1)[-1]
                if MG._own_path(o).startswith("http") or not RW.media_path(name).is_file():
                    bad.append(f"scheduled post {p.get('request_id')} points at a Reel file the server cannot find")
    except Exception:  # noqa: BLE001
        pass
    try:   # upbank-1125: one state per cluster id
        _cs = cluster_one_state(_load(STATE / "source_clusters.json", {}) or {})
        if _cs:
            bad.append(_cs)
    except Exception:  # noqa: BLE001
        pass
    try:   # upbank-1125: one creator list (Sourcing) for people and health
        import cluster_bank as _CBH   # upbank-1125 Task 3.3: upstream faults from the hourly snapshot (state/upstream_health.json)
        from datetime import datetime as _dt, timezone as _tz
        bad.extend(_CBH.health_lines(_load(STATE / "upstream_health.json", {}) or {}, _dt.now(_tz.utc)))
    except Exception:  # noqa: BLE001
        pass
    try:
        _cl = creators_one_list(_load(STATE / "research_workspace.json", {}) or {}, _load(STATE / "sourcing.json", {}) or {})
        if _cl:
            bad.append(_cl)
    except Exception:  # noqa: BLE001
        pass
    try:   # market-machine plan1 T4: the nightly fingerprint job feeds the market map
        _fs = fingerprints_stale(_load(STATE / "fingerprints" / "index.json", {}), datetime.now(timezone.utc))
        if _fs:
            bad.append(_fs)
    except Exception:  # noqa: BLE001
        pass
    try:   # model-iso-1117: new jobs with no model, Higgsfield rows made for another model
        import model_iso as _MI
        bad += _MI.scan_lines()
    except Exception:  # noqa: BLE001
        pass
    try:   # coder-1205 Kind 5: done batch must not leave undone slots or acked batch wake items
        if STATE.resolve() == (ROOT / "state").resolve():
            import production_batches as _PB
            bad.extend(batch_slot_mismatch(_PB.plan(_PB._snap()), items))
    except Exception:  # noqa: BLE001
        pass
    try:   # coder-1208: catch orphaned review-fix-story-* oneoffs pointing to pruned Story masters
        _osf = orphaned_story_fix_oneoffs(_load(STATE / "wake_oneoff.json", {}) or {}, _load(STATE / "repost_pipeline.json", {}) or {})
        if _osf:
            bad.append(_osf)
    except Exception:  # noqa: BLE001
        pass
    return bad[:6]


def scan(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    s: dict = {"at": _iso(now), "v": 1}
    items = list((json.loads((STATE / "wake_items.json").read_text(encoding="utf-8")).get("items") or {}).values())
    s["asks"] = classify_asks(items, now)
    db = sqlite3.connect(QUEUE_URI, uri=True, timeout=5)
    try:
        since = now.timestamp() - 48 * 3600
        s["jobs"] = dict(db.execute("select state, count(*) from jobs where updated_at > ? group by 1", (since,)).fetchall())
        why: dict = {}
        for st, res in db.execute("select state, substr(coalesce(result,''),1,400) from jobs where state in ('blocked','failed') and updated_at > ?", (since,)):
            try:
                r = json.loads(res)
                m = str(r.get("details") or r.get("error") or r.get("reason") or "")
            except ValueError:
                m = res
            m = re.sub(r"[0-9a-f]{8,}|job-[\w-]+|EC\d+|RV\d+|\d+(\.\d+)?", "#", m)[:80]
            why[m] = why.get(m, 0) + 1
        s["job_reasons"] = sorted(([n, m] for m, n in why.items()), reverse=True)[:5]
    finally:
        db.close()
    try:   # loop-1110 Phase 1.1: the fixed outcome classes of core/job_failures (the number that judges the factory)
        import job_failures as JF
        s["job_outcomes"] = JF.ledger(48)
    except Exception:  # noqa: BLE001
        s["job_outcomes"] = {}
    try:   # funnel-1111: the factory's own feedback line
        s["funnel"] = JF.funnel()
    except Exception:  # noqa: BLE001
        s["funnel"] = {}
    s["stages"], posts = _stages()
    s["posts_failed_24h"] = _failed_24h(posts, now)
    s["checks_failed"] = _checks(posts, items)
    try:   # loop-1110 Phase 2: what waits on each person right now (core/person_steps), shown while past its deadline
        import person_steps as PS
        s["people"] = PS.waiting(now.timestamp())
        s["people_lines"] = PS.lines(s["people"])
    except Exception:  # noqa: BLE001
        s["people"], s["people_lines"] = {}, []
    s["unposted"] = _unposted_live(now)   # unposted-1112
    h = _load(HEALTH, {})
    s["server_alerts"] = [str(a.get("title")) for a in h.get("alerts") or [] if str(a.get("level")) == "critical"]
    s["doctor"] = doctor(s)
    return s


def summary(s: dict) -> list[dict]:
    """The lines a person reads: only groups over their line."""
    out = []
    try:   # funnel-1111: always the first line, so the tightest step is read every day
        import job_failures as JF
        fl = JF.funnel_line(s.get("funnel") or {})
        if fl:
            out.append(fl)
    except Exception:  # noqa: BLE001
        pass
    parked = [a for a in s.get("asks") or [] if a["kind"] not in ("bot answered failed", "held by a rule") and not a["waits_on_person"]]
    held = [a for a in s.get("asks") or [] if a["kind"] == "held by a rule"]   # lights3-1202: named apart, never "not moving"
    if len(parked) >= LINES["asks_parked"]:
        by: dict = {}
        for a in parked:
            by[a["bot"]] = by.get(a["bot"], 0) + 1
        hb: dict = {}
        for a in held:
            hb[a["bot"]] = hb.get(a["bot"], 0) + 1
        hl = ", ".join(f"{b} {n}" for b, n in sorted(hb.items(), key=lambda x: -x[1]))
        out.append({"title": f"{len(parked)} asks to bots are not moving",
                    "detail": ", ".join(f"{b} {n}" for b, n in sorted(by.items(), key=lambda x: -x[1])) + f"; oldest {parked[0]['age_h']} h ({parked[0]['bot']})"
                    + (f"; also {len(held)} held by a rule ({hl}), not stuck" if held else "")})
    j = s.get("jobs") or {}
    ended = sum(j.get(k, 0) for k in ("completed", "blocked", "failed", "cancelled"))
    lg = s.get("job_outcomes") or {}
    if lg.get("ended"):   # the ledger counts Reel jobs only (image jobs left out): use it for the line
        j, ended = {**j, "completed": lg.get("completed", 0)}, lg["ended"]
    if ended >= 6 and 100 * j.get("completed", 0) / ended < LINES["job_yield_pct"]:
        top = (s.get("job_reasons") or [[0, ""]])[0]
        bc = {k: v for k, v in ((s.get("job_outcomes") or {}).get("by_class") or {}).items() if k != "completed"}
        out.append({"title": f"Only {j.get('completed', 0)} of {ended} Reel jobs finished in 48 h",
                    "detail": (", ".join(f"{v} {k}" for k, v in list(bc.items())[:5]) if bc else
                               f"{j.get('blocked', 0)} blocked, {j.get('cancelled', 0)} cancelled, {j.get('failed', 0)} failed. Top reason ({top[0]}x): {top[1]}")})
    for name, label in (("qualification", "Qualification"), ("stage_a", "Stage A"), ("production", "Production")):
        st = (s.get("stages") or {}).get(name) or {}
        waits = {k: st.get(k, 0) for k in ("waiting_person", "waiting_analyst", "rule_stop", "held", "link", "other") if st.get(k)}
        old = st.get("needs_remake", 0)
        if st.get("waiting_person", 0) + st.get("waiting_analyst", 0) + st.get("rule_stop", 0) + st.get("link", 0) + st.get("other", 0) >= 3 or st.get("ready_to_post", 0) >= 3:
            words = {"waiting_person": "wait on a person", "waiting_analyst": "wait on the Analyst", "rule_stop": "stopped by a rule", "held": "held on purpose", "link": "broken link", "other": "other"}
            out.append({"title": f"{label}: {st.get('video_not_posted', 0)} finished Reels are not posted",
                        "detail": ", ".join(f"{n} {words[k]}" for k, n in waits.items()) + (f", {st['ready_to_post']} ready with nobody scheduling" if st.get("ready_to_post") else "")
                        + f"; {st.get('no_video', 0)} still have no video" + (f"; {old} old Reels need a remake or a retire" if old else "")})
        elif old >= 3:
            out.append({"title": f"{label}: {old} old Reels need a remake or a retire",
                        "detail": "made without the source video, or failed QA: they cannot post as they are"})
    if s.get("posts_failed_24h", 0) >= LINES["posts_failed_24h"]:
        out.append({"title": f"{s['posts_failed_24h']} posts failed in the last 24 h", "detail": "open the posting list for the reason"})
    for c in s.get("checks_failed") or []:
        out.append({"title": "Two parts of the server disagree", "detail": c})
    ph = s.get("plan_heal") or {}   # planheal-1112
    if ph.get("missing"):
        out.insert(1, {"title": "Today's day plan was missing", "detail": ("rebuilt by the stuck watch at " + str(ph.get("at"))) if ph.get("rebuilt") else ("could not rebuild it: " + str(ph.get("error")))})
    up = s.get("unposted") or []   # unposted-1112: a person approved it; one stuck is enough to say
    if up:
        out.insert(1, {"title": f"{len(up)} approved Reel{'s' if len(up) != 1 else ''} not posting",
                       "detail": "; ".join(f"{u['title'][:50]} ({u['age_h']} h, {u['owner']})" for u in up[:3])})
    out.extend(s.get("people_lines") or [])   # loop-1110 Phase 2
    try:   # loop-1110 Phase 5: a change that was judged "did not help" and nobody handled yet
        import change_log as CL
        out.extend(CL.open_lines())
    except Exception:  # noqa: BLE001
        pass
    hl = hold_line(stale_holds(s.get("holds") or []))   # codefix-1129 FIX B
    if hl:
        out.insert(1, hl)
    return out[:9]


def run(dry: bool = False, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    store = _load(STORE, {}) or {}
    if store.get("on") is False:
        return {"on": False}
    s = scan(now)
    try:   # codefix-1129 FIX B: autopilot holds (content autopilot ledger + slot plan waits) and how long each has held
        s["holds"], s["holds_seen"] = hold_rows(_load(STATE / "content_autopilot_ledger.json", {}), _load(STATE / "auto_tests.json", {}),
                                                store.get("holds_seen") or {}, now)
    except Exception:  # noqa: BLE001
        s["holds"], s["holds_seen"] = [], store.get("holds_seen") or {}
    s["lines"] = summary(s)
    todo = nudges(s["asks"], store, now)
    s["nudges"] = [t["key"] for t in todo]
    if dry:
        return s
    day = now.astimezone(ICT).date().isoformat()
    slot = day + ("-pm" if now.astimezone(ICT).hour >= 13 else "")   # ladder-1112
    nudged = {slot: list((store.get("nudged") or {}).get(slot) or [])}
    for t in todo:
        nudged[slot].append(t["bot"])
    keep = {**s, "on": True, "nudged": nudged, "last_daily": store.get("last_daily")}
    if store.get("last_daily") != day:   # the daily log: one row per ICT day, the numbers at the first run of that day
        j, st = s.get("jobs") or {}, s.get("stages") or {}
        row = {"day": day, "at": s["at"], "asks_not_moving": len(s["asks"]), "jobs_48h": j, "stages": st, "posts_failed_24h": s["posts_failed_24h"],
               "checks_failed": len(s["checks_failed"]), "doctor": s["doctor"]["step"], "job_outcomes": s.get("job_outcomes") or {}}
        with open(DAILY, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
        keep["last_daily"] = day
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps(keep), encoding="utf-8")   # the record first, then the one-offs: a crash costs a nudge, never a flood
    os.replace(tmp, STORE)
    add = ADD
    if todo and add is None:
        import review_queue as RQ
        add = RQ._oneoff_add
    for t in todo:
        try:
            add(t)
        except Exception:  # noqa: BLE001
            pass
    s["unposted_cards"] = unposted_cards(s.get("unposted") or [])   # unposted-1112
    s["ladder_cards"] = ladder_cards(ladder(s.get("asks") or []))   # ladder-1112
    try:   # codefix-1129 FIX B: ONE card per hold older than HOLD_STALE_H (once-only key; no repeat while it holds)
        s["hold_cards"] = hold_cards(stale_holds(s.get("holds") or []))
    except Exception:  # noqa: BLE001
        s["hold_cards"] = []
    s["plan_heal"] = plan_heal(now)   # planheal-1112
    try:   # remakelist-1112
        import remake_ok as RO
        todo = remakes_to_list(list(_REMAKE), RO.entries(), paid=lambda ec: len(RO._paid(ec)))   # remakelist-1112b
        for c in todo:
            RO.register(c["ec_id"], rv_id=c["rv_id"] or "", source_url=c.get("source_url") or "", needs=c["why"], by="stuck_watch (remakelist-1112)",
                        step="cannot post as made")
        s["remakes_listed"] = [c["ec_id"] for c in todo]
    except Exception:  # noqa: BLE001
        s["remakes_listed"] = []
    try:   # stopalarm-1201: alarms when the machine silently stops (failed posts, empty queue, readings, bio link)
        import stop_alarms as _SA
        s["stop_alarms"] = _SA.run(now=now)
    except Exception as exc:  # noqa: BLE001
        s["stop_alarms"] = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    return s


# ------------------------------------------------------------------ unposted-1112: an approved Reel that will not post, one is enough
UNPOSTED_H = 24        # TARGET: approved this long ago and on a dead end
SLOT_WAIT_D = 7        # TARGET: "Waiting for its posting slot" this long = stuck too
UNPOSTED_CARDS_MAX = 5
_LIVE_WORDS = ("posted", "scheduled", "queued", "sent", "uploading", "published")


def unposted(reviewed: list, cancels: dict, now: datetime) -> list[dict]:
    """Pure. reviewed = Review rows {rv_id, ec_id, title, decision, by, at, status, account}; cancels = {rv_id: last cancel reason}."""
    import hashlib
    out = []
    for r in reviewed or []:
        t = _ts(r.get("at"))
        if r.get("decision") != "approved" or not t or (now - t).total_seconds() < UNPOSTED_H * 3600:
            continue
        st = str(r.get("status") or "")
        lo = st.lower()
        if any(lo.startswith(w) for w in _LIVE_WORDS):
            continue
        if lo.startswith("waiting for its posting slot") and (now - t).days < SLOT_WAIT_D:
            continue
        why = str(cancels.get(r.get("rv_id")) or "")
        if "no test" in lo:
            owner, ask = "Strategist", "assign it to a Test on its account so it gets a posting slot"
        elif any(k in why for k in ("SOURCE-VIDEO", "POST-GATE", "QA", "transcript")):
            owner, ask = "Producer", "remake it from the source video (the approved file cannot post under the rules), or tell Vincent to retire it"
        else:
            owner, ask = "Publisher", "find why it is not on the posting list and put it back on, or say what blocks it"
        key = hashlib.sha1(f"{r.get('rv_id')}|{r.get('ec_id')}|{r.get('at')}".encode()).hexdigest()[:12]
        out.append({"key": key, "rv_id": r.get("rv_id"), "ec_id": r.get("ec_id"), "title": str(r.get("title") or r.get("rv_id"))[:90],
                    "account": r.get("account") or "", "by": r.get("by"), "at": r.get("at"), "age_h": int((now - t).total_seconds() // 3600),
                    "status": st, "why": why[:160], "owner": owner, "ask": ask})
    return sorted(out, key=lambda x: -x["age_h"])


def _unposted_live(now: datetime) -> list[dict]:
    try:
        import reel_post as RP
        import review_queue as RQ
        rv = RQ.build().get("reviewed") or {}
        rows = [x for k in ("stage_a", "production") for x in (rv.get(k) or [])] if isinstance(rv, dict) else []
        cancels = {}
        for p in RP._read()["posts"]:
            if p.get("status") == "cancelled" and p.get("rv_id"):
                cancels[p["rv_id"]] = p.get("cancel_reason") or p.get("error") or ""
        return unposted(rows, cancels, now)
    except Exception:  # noqa: BLE001
        return []


def unposted_cards(items: list, live: bool = True, card=None) -> list:
    """ONE COS card per approved Reel that will not post (auto_verdict._card is once-only per key). Max 5 a run."""
    if card is None:
        import auto_verdict as AV
        card = AV._card
    made = []
    for u in items[:UNPOSTED_CARDS_MAX]:
        try:
            r = card("custom", "chief", f"Approved Reel not posting: {u['title']}"[:200],
                     f"{u['by'] or 'A person'} approved this Reel in Review {u['age_h']} h ago ({u['rv_id']}{', ' + u['account'] if u['account'] else ''}), "
                     f"but it is not posting. Review says: {u['status']}." + (f" Last post was cancelled: {u['why']}." if u['why'] else "")
                     + f" Owner: {u['owner']}: {u['ask']}. COS: give it to the {u['owner']} and track it to posted or retired.",
                     "", "unposted-" + u["key"], live, links_ok=False)
            made.append({"key": u["key"], "card": (r or {}).get("id")})
        except Exception:  # noqa: BLE001
            continue
    return made


# ------------------------------------------------------------------ ladder-1112: a parked ask climbs, it never just sits
LADDER_COS_H = 48      # TARGET: parked this long -> the COS gets a card
LADDER_CEO_H = 72      # TARGET: parked this long -> Vincent decides
LADDER_MAX = 5


def ladder(asks: list) -> list[dict]:
    """Pure. Parked asks (taken, nothing since; not waiting on a named person) at 48 h+ -> rung cos, 72 h+ -> rung ceo."""
    out = []
    for a in asks or []:
        if a.get("kind") != "taken, nothing since" or a.get("waits_on_person") or a.get("bot") == "chief":
            continue
        h = int(a.get("age_h") or 0)
        rung = "ceo" if h >= LADDER_CEO_H else "cos" if h >= LADDER_COS_H else None
        if rung:
            out.append({**a, "rung": rung})
    return out


def ladder_cards(items: list, card=None, now: datetime | None = None) -> list:
    """ladder-1112b: ONE card per bot per rung per ICT day, listing that bot's parked asks (never one card per ask)."""
    import hashlib
    if card is None:
        import auto_verdict as AV
        card = AV._card
    day = (now or datetime.now(timezone.utc)).astimezone(ICT).date().isoformat()
    groups: dict = {}
    for a in items or []:
        groups.setdefault((a["bot"], a["rung"]), []).append(a)
    made = []
    for (bot, rung), rows in sorted(groups.items())[:LADDER_MAX]:
        rows = sorted(rows, key=lambda x: -int(x.get("age_h") or 0))
        lst = "; ".join(f"{r['key']} ({r['age_h']} h: {str(r.get('note') or 'no note')[:80]})" for r in rows[:8]) + (f"; +{len(rows) - 8} more" if len(rows) > 8 else "")
        k = hashlib.sha1(f"{bot}|{rung}|{day}".encode()).hexdigest()[:12]
        if rung == "cos":
            title = f"Parked 48 h+: the {bot} took {len(rows)} ask{'s' if len(rows) != 1 else ''} and nothing happened"
            body = (f"The {bot} took these asks 48 h+ ago and nothing has moved: {lst}. COS: check each block against the record (sources on "
                    f"disk, job states); if it cleared, wake the {bot} to do it now; if not, give the block to whoever clears it. At 72 h they go to Vincent.")
            owner = "chief"
        else:
            title = f"Decide: {len(rows)} ask{'s' if len(rows) != 1 else ''} stuck 72 h+ with the {bot}"
            body = (f"These asks have not moved in 72 h+, after the bot reminders and a COS card: {lst}. For each: do it another way, "
                    f"drop it, or clear the block yourself. It stays on your list until someone decides.")
            owner = "ceo"
        try:
            r = card("custom", owner, title[:200], body[:2000], "", f"ladder-{rung}-{k}", True, links_ok=False)
            made.append({"rung": rung, "bot": bot, "n": len(rows), "card": (r or {}).get("id")})
        except Exception:  # noqa: BLE001
            continue
    return made


# ------------------------------------------------------------------ remakelist-1112: a Reel that cannot post reaches a person
_REMAKE: list = []
REMAKE_LIST_MAX = 20


def remakes_to_list(cands: list, entries: dict, paid=None) -> list:
    """Pure. One per EC, only ECs with NO remake entry at all (a past decision is never reopened) and, remakelist-1112b, at least
    one PAID render (0 paid = not a remake: an entry would block its first render). Max 20."""
    out, seen = [], set()
    for c in cands or []:
        ec = c.get("ec_id")
        if not ec or ec in seen or ec in (entries or {}) or (paid is not None and not paid(ec)):
            continue
        seen.add(ec)
        out.append(c)
    return out[:REMAKE_LIST_MAX]


# ------------------------------------------------------------------ planheal-1112: no day without a plan
PLAN_DUE_HOUR = 7   # ICT: the plan is built at 06:30; an hour later it must exist


def plan_missing(plans: dict, now: datetime) -> bool:
    """Pure. True after 07:00 ICT when today's ICT day has no plan."""
    t = now.astimezone(ICT)
    return t.hour >= PLAN_DUE_HOUR and not ((plans or {}).get("days") or {}).get(t.date().isoformat())


def plan_heal(now: datetime, build=None) -> dict:
    try:
        plans = _load(STATE / "day_plans.json", {}) or {}
        if not plan_missing(plans, now):
            return {}
        if build is None:
            import day_planner as DP
            build = DP.plan
        build()
        return {"missing": True, "rebuilt": True, "at": now.astimezone(ICT).strftime("%H:%M ICT")}
    except Exception as exc:  # noqa: BLE001
        return {"missing": True, "rebuilt": False, "error": f"{type(exc).__name__}: {str(exc)[:120]}"}


# ------------------------------------------------------------------ codefix-1129 FIX B: an autopilot hold nobody watched
# Audit /root/ap1129/CODEAUDIT/AUDIT.txt risk 1: the content autopilot's hold (e.g. M1 carousel grid) and the slot plan's "waits"
# lines had no watcher. Each hold now carries `since` (content_autopilot._hold_rows, auto_tests.slot_wait_since); a hold with no
# since anywhere is "first seen now" and remembered here (stuck_watch.json holds_seen). Tests: tests/test_hold_watch_1129.py.
HOLD_STALE_H = 48      # DEFAULT (builder pick, not an owner number): a hold this old raises ONE card to the step's owner
HOLD_CARDS_MAX = 5
_HOLD_STEP = {"grid": "carousels", "carousel_week": "carousels", "story": "stories"}
_HOLD_PART = {"grid": "carousel grid", "carousel_week": "carousels for the week", "story": "Stories"}
# autopilot_scope.owner_of -> card owner; "autopilot" / "bot" / "unsettled" / unknown -> the COS (chief), who routes it
_HOLD_CARD_OWNER = {"Elle": "coo", "Vincent+Elle": "coo", "Vincent": "ceo", "exception card only": "ceo"}


def hold_rows(ledger: dict, auto_log: dict, seen: dict, now: datetime) -> tuple[list, dict]:
    """Pure. The autopilot holds on record NOW -> (rows, seen). Ledger holds + the slot plan waits of the LAST auto_tests run (older
    runs are history, not a hold). since = the row's own since (or first_at), else this watch's first sighting, else now.
    seen = {key: since} of the current holds only: a hold that clears and comes back starts a new age."""
    rows: dict = {}

    def add(r):
        k = r["key"]
        if k in rows:   # the same hold under two reasons: one row, the earliest since
            if r.get("since") and (not rows[k].get("since") or str(r["since"]) < str(rows[k]["since"])):
                rows[k]["since"] = r["since"]
            return
        rows[k] = r
    for h in (ledger or {}).get("holds") or []:
        if not isinstance(h, dict):
            continue
        m, part = str(h.get("model") or ""), str(h.get("part") or "")
        add({"key": f"content_autopilot|{m}|{part}", "source": "content autopilot", "model": m or None, "part": part,
             "step": _HOLD_STEP.get(part), "why": str(h.get("why") or "")[:300], "since": h.get("since") or h.get("first_at")})
    lr = (auto_log or {}).get("last_run")
    for e in (auto_log or {}).get("errors") or []:
        if (not isinstance(e, dict) or e.get("via") != "slot plan" or " waits:" not in str(e.get("error") or "")
                or not lr or e.get("at") != lr):
            continue
        add({"key": f"slot_plan|{e.get('profile_id')}|{e.get('cluster')}", "source": "slot plan", "model": None, "part": "stage_a lane",
             "step": "stage_a", "account": e.get("account"), "cluster": e.get("cluster"), "why": str(e.get("error") or "")[:300],
             "since": e.get("since")})
    seen = seen or {}
    out, new_seen = [], {}
    for k, r in rows.items():
        since = str(r.get("since") or seen.get(k) or _iso(now))
        t = _ts(since) or now
        new_seen[k] = since
        out.append({**r, "since": since, "age_h": max(0, int((now - t).total_seconds() // 3600))})
    return sorted(out, key=lambda r: (-r["age_h"], r["key"])), new_seen


def stale_holds(rows: list, line_h: float | None = None) -> list:
    """Pure. The holds at or over the line (HOLD_STALE_H, a default)."""
    line = HOLD_STALE_H if line_h is None else line_h
    return [r for r in rows or [] if int(r.get("age_h") or 0) >= line]


def _model_name(mid) -> str:
    try:
        import models as _MD
        return str(((_MD.load().get("models") or {}).get(mid) or {}).get("name") or "the model")
    except Exception:  # noqa: BLE001
        return "the model"


def _plain(t: str) -> str:
    try:
        import plain_names as _PN
        return _PN.plain_text(t)
    except Exception:  # noqa: BLE001
        return t


def _hold_words(r: dict) -> tuple[str, str]:
    age, line = r.get("age_h"), HOLD_STALE_H
    tail = (f" The {line} h line is a default (not an owner number). One card per hold: a new card only if it clears and comes back.")
    if r.get("source") == "content autopilot":
        who, part = _model_name(r.get("model")), _HOLD_PART.get(r.get("part"), str(r.get("part") or "content"))
        title = f"{who}'s {part} has been on hold {age} h: the autopilot sends nothing for it"
        body = (f"The content autopilot has held {who}'s {part} since {r.get('since')} ({age} h). Its reason now: {r.get('why')}. "
                f"Clear what it names, or say it should stay held; the autopilot picks it up on its next hourly run." + tail)
    else:
        acct = r.get("account") or "an account"
        title = f"A Stage A lane on {acct} has waited {age} h"
        body = (f"The slot plan's lane has waited since {r.get('since')} ({age} h): {r.get('why')}. "
                f"Clear the block it names, or drop the lane." + tail)
    return _plain(title), _plain(body)


def hold_cards(stale: list, card=None) -> list:
    """ONE card per hold episode (key = hold + since, auto_verdict._card is once-only per key), owner from core/autopilot_scope.
    Max HOLD_CARDS_MAX a run."""
    import hashlib
    if card is None:
        import auto_verdict as AV
        card = AV._card
    try:
        import autopilot_scope as AS
        rd = AS._mode_reader()
    except Exception:  # noqa: BLE001
        AS, rd = None, None
    made = []
    for r in (stale or [])[:HOLD_CARDS_MAX]:
        try:
            ow = AS.owner_of(r.get("model"), r.get("step"), rd) if AS else None
        except Exception:  # noqa: BLE001
            ow = None
        title, body = _hold_words(r)
        k = "hold-" + hashlib.sha1(f"{r['key']}|{r['since']}".encode()).hexdigest()[:12]
        try:
            c = card("custom", _HOLD_CARD_OWNER.get(ow, "chief"), title[:200], body[:2000], "", k, True, links_ok=False)
            made.append({"key": r["key"], "owner": ow, "card": (c or {}).get("id")})
        except Exception:  # noqa: BLE001
            continue
    return made


def hold_line(stale: list) -> dict | None:
    """The STUCK line (Morning Report) while any hold is over the line; None otherwise."""
    if not stale:
        return None
    n = len(stale)
    return {"title": f"{n} autopilot hold{'s' if n != 1 else ''} older than {HOLD_STALE_H} h (default line)",
            "detail": _plain("; ".join(f"{_hold_words(r)[0]}" for r in stale[:3]))}


if __name__ == "__main__":
    sys.path[:0] = [str(ROOT / "core"), str(ROOT)]
    r = run(dry="--dry" in sys.argv)
    print(json.dumps({k: r.get(k) for k in ("at", "doctor", "lines", "nudges", "jobs", "stages", "checks_failed", "stop_alarms")}, indent=1))
