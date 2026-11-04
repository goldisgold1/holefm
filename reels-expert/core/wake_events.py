"""v236 wake events: WHEN a Grok bot has work, decided by hole.fm with zero LLM cost (task_v236, Vincent 2026-10-29 09:27 ICT
"why dont something automatically schedule on how many reels to be made then it only make reels each trigger per week instead of
waking up every 2 hours?"; 09:28 "Build this for autopilot instead of relying on the bot to wake up and rereading everything").

snapshot() reads what already exists (read only): the Production rows (ops_view.production_rows, v230), the bridge job queue and the
Grok offers (v187), finished Reels ready to post (the prod_runway rule: output + QA passed + not posted), the post queue
(reel_posts.json), holds (job_exclusions v182/v184, the Production hold v214, the Stories hold, the paid pause R4), the Story runway
snapshot (story_images v194), the Test rows (ops_summary v230) and what the hourly autoloop saw (Reads due, Autopilot to-dos,
qualified accounts without a role). Every detector below is a pure function snapshot -> candidates; EVENTS is the registry
(a new event = one entry). Candidates carry a stable dedupe key; core/wake_dispatch.py turns them into work items and wakes."""
from __future__ import annotations

import json
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
QUEUE_DB = Path("/var/lib/dot-bridge/queue.sqlite")
GROK_DB = Path("/var/lib/dot-bridge/grok.sqlite")
PAUSE = Path("/var/lib/dot-bridge/paid_pause.json")
ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc
REELS_PER_CLUSTER = 2          # Vincent's rule: 2 Reels per cluster per Production account per week (Tests have no quota)
CAMP = re.compile(r"\bcamp_\d+\b")


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _ts(v) -> datetime | None:
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(float(v), UTC)
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except ValueError:
        return None


def iso(d: datetime | None) -> str | None:
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


def ict_text(d: datetime | None, fmt: str = "%a %d %b %H:%M ICT") -> str:
    return d.astimezone(ICT).strftime(fmt) if d else "—"


def week_start(now: datetime) -> datetime:
    """The plan week starts Sunday 00:00 ICT (the quota is computed Sunday 00:05 ICT)."""
    t = now.astimezone(ICT)
    sun = (t - timedelta(days=(t.weekday() + 1) % 7)).replace(hour=0, minute=0, second=0, microsecond=0)
    return sun


def week_key(now: datetime) -> str:
    return "wk" + week_start(now).date().isoformat()


def test_name(test_id) -> str:
    m = re.match(r"camp_0*(\d+)$", str(test_id or ""))
    return f"Test {m.group(1)}" if m else "a test"


def clean(s) -> str:
    return CAMP.sub(lambda m: test_name(m.group(0)), str(s or ""))


# ------------------------------------------------------------------ snapshot (read only)
def _ro(path: Path):
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)


def _jobs(since: float) -> list[dict]:
    if not QUEUE_DB.exists():
        return []
    try:
        db = _ro(QUEUE_DB)
        try:
            rows = db.execute("select job_id, state, payload, created_at, result, updated_at from jobs where created_at > ?",
                              (since,)).fetchall()
        finally:
            db.close()
    except sqlite3.Error:
        return []
    out = []
    for jid, st, pl, at, res, upd in rows:
        try:
            p = json.loads(pl or "{}")
        except ValueError:
            p = {}
        try:
            outcome = (json.loads(res) or {}).get("outcome") if res else None
        except (ValueError, AttributeError):
            outcome = None
        if (p.get("plan") or {}).get("image_job"):
            continue                       # Story image jobs are not Reel jobs
        out.append({"job_id": jid, "state": st, "account": p.get("account"), "cluster": str(p.get("cluster") or ""),
                    "test_id": p.get("test_id") or p.get("campaign_id"), "created_at": float(at or 0),
                    "updated_at": float(upd or at or 0), "outcome": outcome,                       # v239: redo check
                    "rv_ids": [str(c.get("rv_id")) for c in p.get("reel_cards") or [] if isinstance(c, dict) and c.get("rv_id")],
                    "ec_ids": [str(c.get("ec_id")) for c in p.get("reel_cards") or [] if isinstance(c, dict) and c.get("ec_id")]})   # v247
    return out


def _offers(since: float) -> list[dict]:
    if not GROK_DB.exists():
        return []
    try:
        db = _ro(GROK_DB)
        try:
            rows = db.execute("select job_id, status, kind, offered_at, bot, step from offers where offered_at > ?",
                              (since,)).fetchall()
        finally:
            db.close()
    except sqlite3.Error:
        return []
    return [{"job_id": j, "status": s, "kind": k, "offered_at": float(o or 0), "bot": b, "step": st or ""}   # v250: + step
            for j, s, k, o, b, st in rows]


def _ready_rvs(cache: dict) -> list[dict]:
    """Finished Reels ready to post (dashboard/prod_runway.py rule). episode_cards.json is ~10 MB: parsed only when it changed."""
    p = STATE / "episode_cards.json"
    try:
        m = p.stat().st_mtime_ns
    except OSError:
        return []
    c = cache.get("ready_rvs") or {}
    if c.get("mtime") == m and "passed" in c and c.get("v") == 243:     # v243: rows carry the output link
        return c.get("rows") or []
    rows, passed = [], []
    for card in (_load(p, {}) or {}).get("cards") or []:
        sc = card.get("strategy_cluster")
        cl = sc if isinstance(sc, dict) else {"id": sc}
        tests = [a.get("test_id") for a in (card.get("workspace") or {}).get("test_assignments") or [] if isinstance(a, dict)]
        for v in card.get("variants") or []:
            if v.get("qa_status") == "passed" and v.get("output"):
                passed.append(str(v.get("rv_id") or v.get("id")))
            if v.get("output") and v.get("qa_status") == "passed" and not v.get("published_url"):
                rows.append({"rv_id": v.get("id"), "ec_id": card.get("id"), "cluster_id": str(cl.get("id") or ""),
                             "cluster": str(cl.get("label") or cl.get("id") or ""), "tests": [t for t in tests if t],
                             "output": str(v.get("output") or "")})
    cache["ready_rvs"] = {"mtime": m, "rows": rows, "passed": passed, "v": 243}
    return rows


def _campaigns() -> list[dict]:
    try:
        import state as S
        return [c for c in S.get_campaigns() if isinstance(c, dict)]
    except Exception:  # noqa: BLE001
        d = _load(STATE / "campaigns.json", {})
        c = d.get("campaigns") if isinstance(d, dict) else d
        return list(c.values()) if isinstance(c, dict) else (c or [])


def _hold_of(c: dict) -> dict | None:
    """The Production hold exactly as the Production timeline reads it (core/ops_view.production_rows)."""
    h = c.get("production_hold_lifted") if isinstance(c.get("production_hold_lifted"), dict) else None
    return h if (h and h.get("on") is False) else None


def snapshot(inputs: dict | None = None, cache: dict | None = None, now: datetime | None = None, rvs: bool = True,
             coo: bool = True, ceo: bool = True) -> dict:
    now = now or datetime.now(UTC)
    cache = cache if cache is not None else {}
    import job_exclusions as JX
    camps = _campaigns()
    handles = ((_load(STATE / "dash_cache.json", {}) or {}).get("handles")) or {}
    held_tests = {k: v for k, v in JX.held_tests().items()}
    excluded = JX.clusters()
    tests, production = {}, []
    for c in camps:
        tid = c.get("id")
        if not tid:
            continue
        cl = c.get("strategy_cluster") if isinstance(c.get("strategy_cluster"), dict) else {}
        h = _hold_of(c)
        jx = held_tests.get(str(tid).lower())
        hold = None
        if jx:
            hold = {"why": jx.get("reason") or jx.get("words") or "on hold", "by": jx.get("by"), "at": jx.get("at")}
        elif h:
            hold = {"why": h.get("reason") or "held by Vincent", "by": h.get("by"), "at": h.get("at")}
        row = {"test_id": tid, "profile_id": c.get("profile_id"), "account": handles.get(c.get("profile_id")) or c.get("profile_id"),
               "cluster_id": str(cl.get("id") or ""), "cluster": str(cl.get("label") or ""), "stage": c.get("ofm_stage"),
               "archived": bool(c.get("archived")) or c.get("status") in ("discarded",), "hold": hold,
               "excluded": JX.excluded(cl.get("id")) if cl.get("id") else None}
        tests[tid] = row
        if row["stage"] == "production" and not row["archived"]:
            production.append(row)
    pause = _load(PAUSE, None) if PAUSE.exists() else None
    try:
        import stories as ST
        stories_hold = bool(ST.hold())
    except Exception:  # noqa: BLE001
        stories_hold = True                     # cannot read the hold: treat it as on (never wake the Story Maker by mistake)
    runway = (_load(STATE / "story_images.json", {}) or {}).get("runway") or {}
    try:
        import story_images as SI
        target_days = SI.TARGET_DAYS
    except Exception:  # noqa: BLE001
        target_days = runway.get("target_days") or 14
    ws = week_start(now)
    since = (ws - timedelta(days=1)).timestamp()
    pol = _load(STATE / "autoloop_policy.json", {})
    try:
        coo = coo_inputs(cache, handles) if coo else {}
    except Exception as exc:  # noqa: BLE001  Rosie's reads never stop the other bots' detectors
        coo = {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    try:
        ceo = ceo_inputs() if ceo else []
    except Exception as exc:  # noqa: BLE001  v239: the Chief of Staff's CEO read never stops the other detectors
        ceo = {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    try:
        import production_autorelease as AR
        ar = AR.rule()
        room = AR.headroom(now, ar.get("est_job_usd")) if ar.get("on") else None
        supply = AR._supply() if ar.get("on") else {}
    except Exception as exc:  # noqa: BLE001  v239: an unreadable rule = the pre-v239 plan (Producer woken, no auto-release fields)
        ar, room, supply = {"on": False, "error": f"{type(exc).__name__}: {str(exc)[:120]}"}, None, {}
    rv_rows = _ready_rvs(cache) if rvs else []
    batch_jobs = None
    if ar.get("batch_mode"):                    # v247: a batch window can start before the plan week (Thu -> Mon over Sunday)
        try:
            import production_batches as PBT
            batch_jobs = _jobs((PBT.release_at(now) - timedelta(days=7)).timestamp())
        except Exception:  # noqa: BLE001
            batch_jobs = None
    return {"now": now, "week_start": ws, "week": week_key(now), "production": production, "tests": tests, "coo": coo, "ceo": ceo,
            "batch_jobs": batch_jobs,
            "autorelease": ar, "room": room, "supply": supply, "task_cache": {},
            "passed_rvs": set((cache.get("ready_rvs") or {}).get("passed") or []) if rvs else None,
            "jobs": _jobs(since), "offers": _offers(now.timestamp() - 2 * 86400),
            "ready_rvs": rv_rows, "posts": (_load(STATE / "reel_posts.json", {}) or {}).get("posts") or [],
            "excluded": excluded, "paid_pause": (pause or {}).get("reason") or ("paid jobs paused" if pause else None),
            "stories_hold": stories_hold, "runway": runway, "runway_target": target_days,
            "ops_tests": (_load(STATE / "ops_summary.json", {}) or {}).get("tests") or [],
            "post_late_h": float((((pol.get("rules") or {}).get("R8")) or {}).get("post_late_hours") or 2),
            "inputs": inputs or {}, "handles": handles}


# ------------------------------------------------------------------ the weekly plan (quota)
def _due_days(k: int) -> list[int]:
    return [max(1, min(6, round(7 * n / (k + 1)))) for n in range(1, k + 1)]


def quota(snap: dict) -> list[dict]:
    """2 Reel jobs per cluster per Production account this week (Vincent's rule). Tests have no quota (approved Test plans make
    their own jobs). A held Production row (Vincent's hold, a hold on the Test, an excluded cluster, the paid pause) gets its items
    as 'held' with the reason: the hold is never changed or lifted here. An existing bridge job for the same account + cluster made
    this week is REFERENCED by the item (ref = job id), never duplicated."""
    ws, out = snap["week_start"], []
    ar = snap.get("autorelease") or {}
    if ar.get("batch_mode"):    # v247: the current Mon / Thu batch's slots (core/production_batches), same item shape
        import production_batches as PBT
        return [dict(s) for s in PBT.plan(snap)["current"]["slots"]]
    for r in snap["production"]:
        mine = sorted([j for j in snap["jobs"] if j["account"] == r["profile_id"] and r["cluster_id"]
                       and (j["cluster"] == r["cluster_id"] or j["cluster"].startswith(r["cluster_id"] + " "))
                       and j["created_at"] >= ws.timestamp() and j["state"] != "cancelled"], key=lambda j: j["created_at"])
        if ar.get("on"):     # v239 auto-release: a job whose Reel failed (job failed, or QA / audit not passed) never fills a slot
            bad = [j for j in mine if _bad_job(j, snap, float(ar.get("redo_grace_h") or 6))]
            jobs = [j for j in mine if j not in bad]
        else:
            bad, jobs = [], [j for j in mine if j["state"] != "failed"]
        held = None
        if r["hold"]:
            held = f"held by Vincent since {ict_text(_ts(r['hold'].get('at')))}: {clean(r['hold'].get('why'))[:160]}"
        elif r["excluded"]:
            held = clean(r["excluded"])[:200]
        elif snap.get("paid_pause"):
            held = f"paid jobs paused: {clean(snap['paid_pause'])[:160]}"
        import weekly_number as WN   # v240 S5: the factory plan's weekly number (rule 2 while the plan differs)
        k = REELS_PER_CLUSTER if held else WN.weekly(r["profile_id"], r["cluster_id"])["n"]
        for n, dd in enumerate(_due_days(k), 1):
            due = ws + timedelta(days=dd, hours=12)
            job = jobs[n - 1] if len(jobs) >= n else None
            redo = bool(bad) and job is None and n <= len(jobs) + len(bad)
            out.append({"key": f"quota:{snap['week']}:{r['profile_id']}:{r['cluster_id']}:{n}", "bot": "producer",
                        "event": "reel_job_ready", "kind": "reel_job", "ref": job["job_id"] if job else r["test_id"],
                        "job_id": job["job_id"] if job else None, "job_state": job["state"] if job else None,
                        "account": r["account"], "cluster": f"{r['cluster_id']} {r['cluster']}".strip(), "test_id": r["test_id"],
                        "due": due.astimezone(ICT).date().isoformat(), "ready_at": iso(ws if n == 1 else max(ws, due - timedelta(days=2))),
                        "n": n, "of": k, "held": held, "week": snap["week"],
                        "done": bool(job and job["state"] == "completed"), "in_progress": bool(job and job["state"] != "completed"),
                        "gone_means": "cancelled", "cluster_id": r["cluster_id"],
                        **({"redo": True, "redo_max": int(ar.get("redo_max_per_slot") or 2),
                            "redo_note": f"re-queued: the Reel of job {bad[-1]['job_id']} failed ({_bad_why(bad[-1])}) and did not post"}
                           if redo else {})})
    return out


def _bad_job(j: dict, snap: dict, grace_h: float) -> bool:
    """v239: the job's Reel failed: the job failed, ended with another outcome than complete (qa_fail / exhausted ...), or
    completed with RVs none of which passed QA after grace_h (RV QA read from episode_cards; unknown = not bad)."""
    if j["state"] == "failed":
        return True
    if j["state"] != "completed":
        return False
    if j.get("outcome") not in (None, "", "complete"):
        return True
    passed = snap.get("passed_rvs")
    if passed is None or not j.get("rv_ids"):
        return False
    done_at = datetime.fromtimestamp(float(j.get("updated_at") or j["created_at"]), UTC)
    return snap["now"] - done_at > timedelta(hours=grace_h) and not any(r in passed for r in j["rv_ids"])


def _bad_why(j: dict) -> str:
    if j["state"] == "failed":
        return "job failed"
    if j.get("outcome") not in (None, "", "complete"):
        return str(j["outcome"])
    return "no Reel passed the audit"


def plan_rows(snap: dict, items: dict | None = None) -> list[dict]:
    """This week's jobs per account · cluster (GET /api/wake/plan). Money / NET only at account and cluster level elsewhere."""
    rows = {}
    for c in quota(snap):
        k = (c["account"], c["cluster"])
        row = rows.setdefault(k, {"account": c["account"], "cluster": c["cluster"], "week": c["week"], "jobs_planned": 0,
                                  "jobs_made": 0, "jobs_done": 0, "held": c["held"], "owner": "Producer", "items": []})
        row["jobs_planned"] += 0 if c["held"] else 1      # a held row plans zero jobs (the hold is Vincent's)
        row["jobs_held"] = row.get("jobs_held", 0) + (1 if c["held"] else 0)
        row["jobs_made"] += 1 if c["job_id"] else 0
        row["jobs_done"] += 1 if c["done"] else 0
        it = (items or {}).get(item_id(c["key"])) or {}
        row["items"].append({"id": item_id(c["key"]), "n": c["n"], "due": c["due"], "state": it.get("state") or ("held" if c["held"] else "queued"),
                             "ref": c["ref"]})
    return list(rows.values())


def item_id(key: str) -> str:
    import hashlib
    return "wi_" + hashlib.sha1(key.encode()).hexdigest()[:14]


# ------------------------------------------------------------------ detectors (pure: snapshot -> candidates)
def det_reel_job_ready(snap: dict) -> list[dict]:
    """PRODUCER reel_job_ready: a quota job whose slot is due this week (ready_at passed), not held, not made yet."""
    out = []
    ar = snap.get("autorelease") or {}
    room = snap.get("room") or {}
    left = int(room.get("n") or 0) - int(snap.get("reel_jobs_open") or 0)     # v239: released (woken) items not made yet count
    woken, taken = set(snap.get("reel_jobs_woken") or ()), set()
    qs = quota(snap)
    split = ""
    if ar.get("on") and ar.get("batch_mode"):  # v247: a batch that spills keeps redo_reserve job(s) free today, the rest go tomorrow
        pend = [c for c in qs if not (c["done"] or c["held"] or c["in_progress"]) and _ts(c["ready_at"]) <= snap["now"]
                and item_id(c["key"]) not in woken]
        if len(pend) > left:
            left = max(0, left - int(ar.get("redo_reserve") or 1))
        try:
            import production_batches as PBT
            split = PBT.plan(snap)["current"].get("split_text") or ""
        except Exception:  # noqa: BLE001
            split = ""
    for c in sorted(qs, key=lambda c: (str(c["due"]), c["n"], str(c["account"]), str(c["cluster"]))):
        if c["done"]:
            out.append({**c, "state_hint": "done"})
        elif c["held"]:
            out.append(c)                          # a hold wins over a job already made (the job stays referenced)
        elif c["in_progress"]:
            out.append({**c, "state_hint": "acked"})
        elif _ts(c["ready_at"]) <= snap["now"]:
            if ar.get("on"):                       # v239 Production auto-release (Vincent Oct 29 14:08 ICT): no CEO ask
                c = _release(c, snap, ar, taken)
                if item_id(c["key"]) not in woken:
                    if left <= 0:
                        out.append({**c, "state_hint": "queued", "next_day": True,
                                    "note": f"waits for the next day: {room.get('why') or 'no room under the caps (1 job kept free for a redo)'} "
                                            f"(caps reset {room.get('resets_ict') or '07:00 ICT'})" + (f"; batch split: {split}" if split else "")})
                        continue
                    left -= 1
            out.append(c)
        else:
            out.append({**c, "state_hint": "queued"})
    return out


def _release(c: dict, snap: dict, ar: dict, taken: set) -> dict:
    """v239: the newest usable sources of the cluster (not already handed to another item this tick) + the Test's HoleOS task."""
    try:
        import production_autorelease as AR
        fresh = str(c.get("cluster_id") or "").upper() in {str(x).upper() for x in (ar.get("fresh_only_clusters") or [])}   # v247
        k = int(ar.get("sources_per_item") or 3)
        if fresh:                                  # v247: the fresh pool is shared by the cluster's open items (one each at least)
            import production_batches as PBT
            n_open = sum(1 for x in quota(snap) if x.get("cluster_id") == c.get("cluster_id") and x.get("open", True)
                         and not (x["done"] or x["held"] or x["in_progress"]))
            k = max(1, min(k, PBT.fresh_count(c.get("cluster_id"), snap.get("supply") or {}) // max(1, n_open)))
        srcs = AR.newest_sources(c.get("cluster_id"), exclude=taken, k=k, supply=snap.get("supply") or {}, fresh_only=fresh)
        task = AR.task_for_test(c.get("test_id"), snap.setdefault("task_cache", {})) if c.get("test_id") else None
    except Exception:  # noqa: BLE001
        srcs, task = [], None
    taken.update(srcs)
    return {**c, "sources": srcs, **({"task_id": task} if task else {})}


def det_production_batch_released(snap: dict) -> list[dict]:
    """v247 PRODUCER production_batch_released: ONE item per Mon / Thu batch once it is released (batch id, window, per-cluster
    counts, cap split, fresh-source flags, the SOP); done when nothing is left to make. Off unless batch mode is on."""
    ar = snap.get("autorelease") or {}
    if not (ar.get("on") and ar.get("batch_mode")):
        return []
    import production_batches as PBT
    c = PBT.released_candidate(snap)
    return [c] if c else []


def det_grok_job_offered(snap: dict) -> list[dict]:
    """PRODUCER: a bridge job routed to the Grok Producer (v187 offer) waits to be claimed (urgent, no coalescing wait).
    v249: every offer AND every re-offer wakes the Producer: a re-offer after a lost claim keeps offers.bot = "grok-producer",
    which this filter used to skip (Oct 30 b5 / ec04: re-offered, nobody woken, withdrawn 10 min later). The label says which
    re-offer it is (worker notes, core/grok_recovery.offer_info); a job held on grok (fallback refused) is one item per hold."""
    out = []
    try:
        import grok_recovery as GR
        info = GR.offer_info([o["job_id"] for o in snap["offers"] if o.get("status") == "offered"])
    except Exception:  # noqa: BLE001  the label is extra; the wake itself never depends on it
        info = {}
    for o in snap["offers"]:
        if o.get("bot") not in (None, "", "producer", "grok-producer"):
            continue
        j = next((x for x in snap["jobs"] if x["job_id"] == o["job_id"]), {})
        t = snap["tests"].get(j.get("test_id")) or {}
        n = info.get(o["job_id"]) or {}
        key = f"grok:{o['job_id']}:{int(o['offered_at'])}"
        label = "new offer: claim it now (bridge_grok_claim)"
        if n.get("held_why"):
            key = f"grok:{o['job_id']}:held:{int(n.get('held_since') or o['offered_at'])}"
            label = f"PRIORITY: held for you after {n.get('reoffers', 0)} re-offers ({n['held_why']}); claim it now"
        elif n.get("reoffers"):
            label = f"PRIORITY re-offer {n['reoffers']}: not claimed yet; claim it now (bridge_grok_claim)"
        elif n.get("lease_reoffers"):
            label = "PRIORITY: your claim lapsed (no heartbeat 15 min) and the job was offered again; claim it now"
        cand = {"key": key, "bot": "producer", "event": "grok_job_offered", "kind": "grok_job",
                "ref": o["job_id"], "account": t.get("account") or snap["handles"].get(j.get("account")) or j.get("account") or "",
                "cluster": j.get("cluster") or t.get("cluster_id") or "", "due": datetime.fromtimestamp(o["offered_at"], ICT).date().isoformat(),
                "urgent": True, "gone_means": "done", "label": clean(label)[:200]}
        if o["status"] != "offered":
            cand["state_hint"] = "done"
        out.append(cand)
    return out



# v250 (Grok COS build order item 1, Vincent 2026-11-01 "finish the architecture"): a claimed job that waits on another bot wakes
# that bot at once. The waiting text is the job's own heartbeat step (offers.step, e.g. "first_frame: waiting on Analyst Reel brief
# for the swap row"). Before this the Analyst only got a planning card and the job sat until its next reads pass (EC04, Nov 1).
WAITING_ON = re.compile(r"waiting (?:on|for) (?:the )?(analyst|strategist|publisher|story maker|rosie|elle)\b\W*(.*)", re.I)
WAITING_BOT = {"analyst": "analyst", "strategist": "strategist", "publisher": "publisher", "story maker": "story_maker",
               "rosie": "rosie", "elle": "rosie"}


def det_job_waiting(snap: dict) -> list[dict]:
    """ANALYST / STRATEGIST / PUBLISHER / STORY MAKER / ROSIE: a claimed bridge job says it waits on this bot (urgent). One item per
    job + bot + what; it closes when the step moves on (gone_means done)."""
    out = []
    for o in snap["offers"]:
        if o.get("status") != "claimed":
            continue
        m = WAITING_ON.search(o.get("step") or "")
        if not m:
            continue
        bot = WAITING_BOT[m.group(1).lower()]
        what = re.sub(r"\s*\(\d+ calls?\)\s*$", "", m.group(2)).strip(" :;,.-") or "your step"
        j = next((x for x in snap["jobs"] if x["job_id"] == o["job_id"]), {})
        t = snap["tests"].get(j.get("test_id")) or {}
        ecs = ", ".join(j.get("ec_ids") or [])
        out.append({"key": f"wait:{o['job_id']}:{bot}:{what.lower()[:80]}", "bot": bot, "event": "job_waiting", "kind": "job_waiting",
                    "ref": o["job_id"], "account": t.get("account") or snap["handles"].get(j.get("account")) or j.get("account") or "",
                    "cluster": j.get("cluster") or t.get("cluster_id") or "",
                    "due": datetime.now(ICT).date().isoformat(), "urgent": True, "gone_means": "done",
                    "label": clean(f"job {o['job_id']}{f' ({ecs})' if ecs else ''} waits on you: {what}")[:200]})
    return out

def _held_test(snap: dict, tid) -> str | None:
    t = snap["tests"].get(tid) or {}
    if t.get("hold"):
        return f"held by Vincent since {ict_text(_ts(t['hold'].get('at')))}"
    if t.get("excluded"):
        return clean(t["excluded"])[:160]
    return None


def det_post_ready(snap: dict) -> list[dict]:
    """PUBLISHER post_ready: a finished Reel (output + QA passed, not posted) assigned to a live, unheld Test and not already in the
    post queue. Held Tests (e.g. Vincent's C2 hold: b1-b6 stay unsent) and excluded clusters never wake the Publisher."""
    # v244: a cancelled row keeps the RV out of the wake too (re-queue needs reason "resend-approved", reel_post.check)
    queued = {p.get("rv_id") for p in snap["posts"] if p.get("rv_id") and p.get("status") != "failed"}
    out = []
    for r in snap["ready_rvs"]:
        if not r.get("rv_id") or r["rv_id"] in queued:
            continue
        live = [t for t in r["tests"] if t in snap["tests"] and not snap["tests"][t]["archived"]]
        if not live:
            continue                                   # prepared inventory (no Test): nothing to post
        tid = live[0]
        t = snap["tests"][tid]
        held = next((h for h in (_held_test(snap, x) for x in live) if h), None)
        if not held and r.get("cluster_id") and r["cluster_id"] in snap["excluded"]:
            held = f"cluster {r['cluster_id']} is excluded from job creation"
        out.append({"key": f"post:{r['rv_id']}", "bot": "publisher", "event": "post_ready", "kind": "post", "ref": r["rv_id"],
                    "test_id": tid, "account": t["account"], "cluster": f"{t['cluster_id']} {t['cluster']}".strip(),
                    "due": snap["now"].astimezone(ICT).date().isoformat(), "held": held, "gone_means": "done",
                    **_us_fit(r), **_st_fail(r),
                    "note": "; ".join(x for x in (_st_note(r), _tx_note(r), _us_note(r), _link_note(r.get("output"), snap["now"])) if x)})
    return out


def _stitch(r: dict) -> dict:
    try:
        import reel_post as RP
        return RP.stitch_check(str(r.get("rv_id") or ""), str(r.get("output") or ""))
    except Exception:  # noqa: BLE001  a flag only: never stops the detector
        return {}


def _st_fail(r: dict) -> dict:
    """v247 item 6: a hard cut (two clips joined) = stitch_fail; the Publisher skips it."""
    return {"stitch_fail": True} if _stitch(r).get("verdict") == "stitch" else {}


def _st_note(r: dict) -> str:
    t = _stitch(r)
    if t.get("verdict") == "stitch":
        return "skip, FAIL " + str(t.get("summary") or "")[:110]
    return ("FLAG " + str(t.get("summary") or "")[:110]) if t.get("flag") else ""


def _us_fit(r: dict) -> dict:
    """v244 (task_v244): the Analyst's pre-publish US-fit score of this RV (reel_post.analyst_us_fit), for the Publisher."""
    try:
        import reel_post as RP
        a = RP.analyst_us_fit(str(r.get("rv_id") or ""), str(r.get("ec_id") or ""))
        if not a:
            return {"us_fit": None}
        return {"us_fit": a["score"], "us_fit_request_id": a["request_id"], "us_fit_below_bar": a["score"] < RP.US_FIT_BAR}
    except Exception:  # noqa: BLE001  a flag only: never stops the detector
        return {}


def _tx_note(r: dict) -> str:
    """v246 item 6: the transcript-vs-source flag first (spoken lines changed / missing / not checked yet); '' when they match."""
    try:
        import reel_post as RP
        t = RP.transcript_check(str(r.get("rv_id") or ""), str(r.get("output") or ""))
    except Exception:  # noqa: BLE001
        return ""
    return ("FLAG " + str(t.get("summary") or "")[:110]) if t.get("flag") else ""


def _us_note(r: dict) -> str:
    u = _us_fit(r)
    if u.get("us_fit_below_bar"):
        return f"skip, Analyst score {u['us_fit']} (below 75, {u.get('us_fit_request_id')})"
    if u.get("us_fit") is not None:
        return f"Analyst score {u['us_fit']} ({u.get('us_fit_request_id')})"
    return "no Analyst US-fit score yet"


def _link_note(output, now: datetime) -> str:
    """v243 (task_v243): bridge output links expire 48 h after hosting; flag one with <= 8 h left or expired on the wake."""
    if "/bridge/files/" not in str(output or ""):
        return ""
    try:
        import reel_post as RP
        return RP.link_note(str(output), now.timestamp())
    except Exception:  # noqa: BLE001  a flag only: never stops the detector
        return ""


def det_post_slot_due(snap: dict) -> list[dict]:
    """PUBLISHER post_slot_due: a scheduled post is past its slot (+ R8 post_late_hours) and not confirmed live."""
    out = []
    for p in snap["posts"]:
        at = _ts(p.get("scheduled_for"))
        if p.get("status") not in ("scheduled", "sent", "unknown", "queued") or not at:
            continue
        if snap["now"] - at < timedelta(hours=snap["post_late_h"]):
            continue
        tid = p.get("test_id") or p.get("requested_test_id")
        t = snap["tests"].get(tid) or {}
        out.append({"key": f"slot:{p.get('request_id') or p.get('zernio_post_id')}", "bot": "publisher", "event": "post_slot_due",
                    "kind": "post_check", "ref": p.get("zernio_post_id") or p.get("request_id"), "test_id": tid,
                    "account": t.get("account") or snap["handles"].get(p.get("profile_id")) or "",
                    "cluster": f"{t.get('cluster_id', '')} {t.get('cluster', '')}".strip(), "due": at.astimezone(ICT).date().isoformat(),
                    "held": _held_test(snap, tid), "gone_means": "done"})
    return out


def det_read_due(snap: dict) -> list[dict]:
    """ANALYST read_due: a Test's 48-hour read is due (the hourly autoloop's ENTER_READINGS step, next_test.guide)."""
    out = []
    for r in (snap["inputs"].get("reads") or []):
        tid = r.get("test_id")
        t = snap["tests"].get(tid) or {}
        out.append({"key": f"read:{tid}", "episode": True, "bot": "analyst", "event": "read_due", "kind": "read", "ref": tid,
                    "test_id": tid, "account": t.get("account") or "", "cluster": f"{t.get('cluster_id', '')} {t.get('cluster', '')}".strip(),
                    "due": snap["now"].astimezone(ICT).date().isoformat(), "held": _held_test(snap, tid), "gone_means": "done"})
    return out


def _decide_rows(snap: dict, grace_min: float) -> list[dict]:
    rows = []
    for t in snap["ops_tests"]:
        at = _ts(t.get("decide_at"))
        if not at or t.get("plan") or t.get("status") in ("passed", "failed", "cancelled", "done"):
            continue
        if (t.get("total") and (t.get("published") or 0) < t["total"]):
            continue                                   # not every Reel is posted: the decision waits (auto_verdict decide_hold)
        if snap["now"] < at + timedelta(minutes=grace_min):
            continue
        rows.append((t, at))
    return rows


def det_cohort_decide_due(snap: dict) -> list[dict]:
    """ANALYST cohort_decide_due: a Test with every Reel posted reached decide time: record the read the decision needs."""
    out = []
    for t, at in _decide_rows(snap, 0):
        tid = t.get("id")
        out.append({"key": f"cohort:{tid}:{iso(at)}", "bot": "analyst", "event": "cohort_decide_due", "kind": "cohort_read", "ref": tid,
                    "test_id": tid, "account": t.get("account") or "", "cluster": (snap["tests"].get(tid) or {}).get("cluster_id", ""),
                    "due": at.astimezone(ICT).date().isoformat(), "held": _held_test(snap, tid), "gone_means": "done"})
    return out


def det_test_decide_due(snap: dict, grace_min: float = 90) -> list[dict]:
    """STRATEGIST test_decide_due: a Test passed decide_at with every Reel posted and the hourly autopilot rules did not decide it
    within the grace window (rule decisions stay with autoloop; the Strategist gets only what the rules left)."""
    out = []
    for t, at in _decide_rows(snap, grace_min):
        tid = t.get("id")
        out.append({"key": f"decide:{tid}:{iso(at)}", "bot": "strategist", "event": "test_decide_due", "kind": "test_decision",
                    "ref": tid, "test_id": tid, "account": t.get("account") or "",
                    "cluster": (snap["tests"].get(tid) or {}).get("cluster_id", ""), "due": at.astimezone(ICT).date().isoformat(),
                    "held": _held_test(snap, tid), "gone_means": "done"})
    return out


def det_stage_a_slot_free(snap: dict) -> list[dict]:
    """STRATEGIST stage_a_slot_free: an account qualified and has no Stage A / Production role yet (core/account_stage), so a
    Stage A test can be built."""
    out = []
    for a in (snap["inputs"].get("slots") or []):
        pid = a.get("profile_id")
        out.append({"key": f"slotfree:{pid}", "episode": True, "bot": "strategist", "event": "stage_a_slot_free", "kind": "stage_a_plan",
                    "ref": pid, "account": a.get("handle") or snap["handles"].get(pid) or pid, "cluster": "",
                    "due": snap["now"].astimezone(ICT).date().isoformat(), "gone_means": "done"})
    return out


def det_story_runway_low(snap: dict) -> list[dict]:
    """STORY MAKER story_runway_low (v241, Vincent 2026-10-29 14:54 ICT "Yes, add the Story runway wake"): one item per Story
    account whose ready runway is under the target (14 days), batched into one wake by the dispatcher (coalesce + cap). While
    Vincent's Stories hold is on ("Don't make the Stories for now", Oct 25) the items are HELD with that reason (shown in
    ops_summary view=wakes, never sent); lifting the hold sends them. Retired accounts never count."""
    rw = snap["runway"] or {}
    target = float(snap["runway_target"])
    day = snap["now"].astimezone(ICT).date().isoformat()
    try:
        import account_retire as AR
        gone = AR.retired_ids()
    except Exception:  # noqa: BLE001
        gone = set()
    held = None
    if snap["stories_hold"]:
        h = snap["stories_hold"] if isinstance(snap["stories_hold"], dict) else {}
        if not h:
            try:
                import stories as ST
                h = ST.hold() or {}
            except Exception:  # noqa: BLE001
                h = {}
        held = clean(f"Stories hold on (by {h.get('by') or 'Vincent'} since {h.get('since') or '?'}: {h.get('words') or 'hold'}); "
                     "lifting it sends this wake")[:200]
    out = []
    for a in rw.get("accounts") or []:
        left = a.get("days_left")
        if a.get("account") in gone or left is None or float(left) >= target:
            continue
        row = {"key": f"story:{day}:{a.get('account')}", "bot": "story_maker", "event": "story_runway_low", "kind": "story_images",
               "ref": str(a.get("account")), "account": clean(a.get("label") or snap["handles"].get(a.get("account")) or a.get("account"))[:80],
               "cluster": "", "due": day, "gone_means": "done",
               "note": f"{left} days of Stories ready (target {int(target)}); short by {a.get('short_by_stories')} Stories"}
        if held:
            row["held"] = held
        out.append(row)
    if not out and rw.get("min_days_left") is not None and float(rw["min_days_left"]) < target and not rw.get("accounts"):
        out.append({"key": f"story:{day}", "bot": "story_maker", "event": "story_runway_low", "kind": "story_images", "ref": "runway",
                    "account": "all Story accounts", "cluster": "", "due": day, "gone_means": "done",
                    "note": f"{rw['min_days_left']} days of Stories left (target {int(target)})", **({"held": held} if held else {})})
    return out


def det_revenue_content(snap: dict) -> list[dict]:
    """STRATEGIST revenue_content_ready (v241): the weekly per-cluster table (Reels posted, views, fans in, NET, NET per Reel) made
    by the Mon 07:45 ICT NET read; one item per week until the Strategist acks it. Proposal only."""
    d = _load(STATE / "revenue_content.json", {}) or {}
    if not d.get("week_of") or d["week_of"] != _wk_ict(snap["now"]) or not str(d.get("built_ict") or "").startswith("Mon"):
        return []                          # only the Monday 07:45 ICT read wakes the Strategist (before the Monday review)
    n_up = sum(1 for r in d.get("table") or [] if r.get("flag") == "up")
    n_rev = sum(1 for r in d.get("table") or [] if r.get("flag") == "positioning_icp_review")
    return [{"key": f"rc:{d['week_of']}", "bot": "strategist", "event": "revenue_content_ready", "kind": "revenue_content",
             "ref": f"revenue_content:{d['week_of']}", "account": "all accounts", "cluster": "", "due": d["week_of"], "gone_means": "done",
             "note": f"{len(d.get('table') or [])} clusters: {n_up} up, {n_rev} positioning/ICP review"}]


def _wk_ict(now: datetime) -> str:
    x = now.astimezone(ICT).date()
    return (x - timedelta(days=x.weekday())).isoformat()


TODO_BOTS = {"Producer": "producer", "Publisher": "publisher", "Analyst": "analyst", "Strategist": "strategist"}


def det_autopilot_todo(snap: dict) -> list[dict]:
    """The hourly Autopilot to-dos for a bot (autoloop st['bot_tasks'], already Weekly-board cards): at most one wake per to-do per
    ICT day while it stays on the list."""
    day = snap["now"].astimezone(ICT).date().isoformat()
    out = []
    for t in (snap["inputs"].get("bot_tasks") or []):
        b = TODO_BOTS.get(str(t.get("bot") or ""))
        if not b or not t.get("id"):
            continue
        tid = t.get("test_id") if str(t.get("test_id") or "").startswith("camp_") else None
        tr = snap["tests"].get(tid) or {}
        cm = re.search(r"C\d{1,3}", str(t["id"]))
        what = str(t.get("code") or "to-do").replace("_", " ").capitalize()
        out.append({"key": f"todo:{t['id']}:{day}", "bot": b, "event": "autopilot_todo", "kind": "todo", "ref": str(t["id"])[:120],
                    "test_id": tid, "account": tr.get("account") or what, "cluster": tr.get("cluster_id") or (cm.group(0) if cm else ""), "due": day,
                    "held": _held_test(snap, tid) if tid else None, "gone_means": "done"})
    return out


# ------------------------------------------------------------------ v238 Rosie (COO side)
# task_v238, Vincent 2026-10-29 ICT: 09:48 "talk to rosie as well and figure out what routine to turn off or needed"; 09:28 "we need a
# better loop where it onyl wake up when needed". Rosie is woken only for COO work that already shows up in hole.fm (read only, no
# LLM): account flags + phone / warm-up alerts (auto_triage.account_alerts, the same list the COO Problems use), warm-up sessions
# (state/warmup.json), the Pixel reader push (state/pixel_reader_ingest.json), COO board cards (state/work_planning.json) and the
# COO Inbox (core/inbox.collect: problems + bot-owned cards that need Elle). Rosie relays to Elle; she never acts on an account.
DEVICE_ERR = re.compile(r"no_adb_endpoint|no_device|device '.*' not found|device offline|no devices/emulators|device not found|"
                        r"cannot connect|failed to connect|unauthorized|wireless debugging", re.I)
NO_HOME = re.compile(r"no_home|home not shown", re.I)
OPEN_CARD = ("planned", "in_progress", "waiting", "blocked")
EPISODE_PREFIX = {"account_alert": "ralert:", "pixel_offline": "pixel:", "coo_card": "coocard:", "elle_input": "elle:"}


def _inbox_coo(cache: dict) -> list[dict]:
    """The COO Inbox items that are NOT Elle's own board cards (those are coo_card): open problems for Elle and bot-owned cards that
    need her. Bot questions not yet on the Problems list (ex-N) wait for the hourly triage so one ask never wakes twice."""
    import inbox as IB
    fp = IB.fingerprint()
    c = cache.get("coo_inbox") or {}
    if c.get("fp") == fp:
        return c.get("rows") or []
    locks = {p.get("id") for p in ((_load(STATE / "problems.json", {}) or {}).get("problems") or []) if p.get("kind") == "lock"}
    rows = []
    for x in IB.collect("coo").get("items") or []:
        k = str(x.get("key") or "")
        if not k or k.startswith("ex-") or k in locks or (x.get("kind") == "task" and x.get("card_owner") == "coo"):
            continue
        rows.append({"key": k, "title": str(x.get("title") or "")[:200], "group": x.get("group"), "due": (x.get("deadline") or {}).get("date")})
    cache["coo_inbox"] = {"fp": fp, "rows": rows}
    return rows


def coo_inputs(cache: dict, handles: dict) -> dict:
    """What Rosie's detectors read. Raises when a source cannot be read (the dispatcher then keeps Rosie's items as they are)."""
    import auto_triage as AT
    alerts = [a for a in AT.account_alerts() if a.get("kind") == "lock"]
    wu = _load(STATE / "warmup.json", {}) or {}
    who = {r.get("id"): r for r in wu.get("requests") or [] if isinstance(r, dict)}
    sessions, wu_alerts = [], []
    for acct, rec in (wu.get("accounts") or {}).items():
        for s in (rec or {}).get("sessions") or []:
            if s.get("dry_run") or not s.get("request_id"):
                continue
            r = who.get(s["request_id"]) or {}
            sessions.append({"request_id": s["request_id"], "account": acct, "handle": r.get("handle") or handles.get(acct) or acct,
                             "status": s.get("status"), "ended_at": s.get("ended_at"), "actions": sum((s.get("actions") or {}).values()),
                             "reason": s.get("stop_reason") or s.get("skipped_reason") or ""})
        for al in (rec or {}).get("alerts") or []:
            r = who.get(al.get("request_id")) or {}
            wu_alerts.append({"request_id": al.get("request_id"), "account": acct, "handle": r.get("handle") or handles.get(acct) or acct,
                              "phrase": al.get("phrase"), "at": al.get("at")})
    ing = _load(STATE / "pixel_reader_ingest.json", {}) or {}
    wp = _load(STATE / "work_planning.json", None)
    if not isinstance(wp, dict):
        raise RuntimeError("work_planning.json unreadable")
    ts = wp.get("tasks") or []
    ts = list(ts.values()) if isinstance(ts, dict) else ts
    cards = [{"id": t.get("id"), "title": str(t.get("title") or "")[:200], "status": t.get("status"), "scheduled_date": t.get("scheduled_date"),
              "created_at": t.get("created_at"), "profile_id": (t.get("links") or {}).get("profile_id")}
             for t in ts if isinstance(t, dict) and t.get("owner") == "coo" and t.get("status") in OPEN_CARD and t.get("id")]
    return {"account_alerts": alerts, "warmup_sessions": sessions, "warmup_alerts": wu_alerts,
            "pixel": {"no_device": bool(ing.get("no_device")), "received_at": ing.get("received_at"), "pc": ing.get("pc")},
            "cards": cards, "inbox": _inbox_coo(cache)}


def _coo(snap: dict) -> dict:
    c = snap.get("coo") or {}
    if c.get("error"):
        raise RuntimeError(c["error"])
    return c


def _rosie(snap: dict, key: str, event: str, ref, label: str, account: str = "Elle", due: str | None = None, episode: bool = False) -> dict:
    out = {"key": key, "bot": "rosie", "event": event, "kind": event, "ref": str(ref or event)[:120], "account": clean(account)[:80],
           "cluster": "", "due": due or snap["now"].astimezone(ICT).date().isoformat(), "label": clean(label)[:200], "gone_means": "done"}
    if episode:
        out["episode"] = True
    return out


def _recent(v, now: datetime, hours: float) -> bool:
    d = _ts(v)
    return bool(d and now - d <= timedelta(hours=hours))


def det_account_alert(snap: dict) -> list[dict]:
    """ROSIE account_alert (urgent): an IG/FB account lock, checkpoint or restriction (account tracking flags + what the phone
    reader saw today, the COO 'lock' list of auto_triage) or a warm-up session that hit an alert screen in the last 72 h."""
    c, out = _coo(snap), []
    seen = set()
    try:  # v241: never an alert for a retired account or one hole.fm does not know (test fixtures showed up as "@h")
        import account_retire as AR
        gone = AR.retired_ids()
    except Exception:  # noqa: BLE001
        gone = set()
    for a in c.get("account_alerts") or []:
        pid = a.get("profile_id")
        if pid in gone or (pid and pid not in snap["handles"]):
            continue
        seen.add(str(pid))
        h = snap["handles"].get(pid) or pid or "an account"
        out.append(_rosie(snap, f"ralert:{a.get('key')}", "account_alert", pid, f"ALERT FOR ELLE: {a.get('title')}", h, episode=True))
    for a in c.get("warmup_alerts") or []:
        if str(a.get("account")) in gone or str(a.get("account")) not in snap["handles"]:
            continue
        if str(a.get("account")) in seen or not _recent(a.get("at"), snap["now"], 72):
            continue                                # the same account is already on the alert list above
        out.append(_rosie(snap, f"ralert:wu:{a.get('request_id')}", "account_alert", a.get("request_id"),
                          f"ALERT FOR ELLE: {a.get('handle')} warm-up saw “{a.get('phrase')}”", a.get("handle")))
    for x in out:
        x["urgent"] = True
    return out


def det_warmup_fail(snap: dict) -> list[dict]:
    """ROSIE warmup_fail: a live warm-up session (last 72 h) that ended with 0 actions or without the Instagram home screen.
    A phone connection error is pixel_offline instead; an alert screen is account_alert."""
    out = []
    try:  # v241: a retired account's old sessions never wake Rosie again
        import account_retire as AR
        gone = AR.retired_ids()
    except Exception:  # noqa: BLE001
        gone = set()
    for s in _coo(snap).get("warmup_sessions") or []:
        if s.get("account") in gone:
            continue
        if s.get("status") not in ("done", "stopped") or not _recent(s.get("ended_at"), snap["now"], 72) or DEVICE_ERR.search(s["reason"]):
            continue
        if not (s.get("actions") == 0 or NO_HOME.search(s["reason"])):
            continue
        why = "no Instagram home screen" if NO_HOME.search(s["reason"]) else "0 actions"
        out.append(_rosie(snap, f"wufail:{s['request_id']}", "warmup_fail", s["request_id"],
                          f"Warm-up {s['status']} for {s['handle']}: {why} ({ict_text(_ts(s.get('ended_at')))})", s["handle"]))
    return out


def det_pixel_offline(snap: dict) -> list[dict]:
    """ROSIE pixel_offline: the Pixel reader's last run found no phone (wireless debugging off / new IP or pairing needed), or a
    warm-up session in the last 24 h stopped on a phone connection error."""
    c, out = _coo(snap), []
    px = c.get("pixel") or {}
    if px.get("no_device"):
        out.append(_rosie(snap, "pixel:no_device", "pixel_offline", "pixel",
                          "Pixel offline: the last phone read found no device (Wireless debugging off or a new Wireless debugging IP / pairing "
                          f"is needed; push {ict_text(_ts(px.get('received_at')))})", "Pixel", episode=True))
    for s in c.get("warmup_sessions") or []:
        if s.get("status") in ("stopped", "skipped") and DEVICE_ERR.search(s["reason"]) and _recent(s.get("ended_at"), snap["now"], 24):
            out.append(_rosie(snap, f"pixel:wu:{s['request_id']}", "pixel_offline", s["request_id"],
                              f"Pixel connection lost during {s['handle']} warm-up: {s['reason'][:120]}", "Pixel"))
    return out


def det_coo_card(snap: dict) -> list[dict]:
    """ROSIE coo_card: a COO-owned board card created in the last 24 h, blocked, or past its date (ICT)."""
    today, out = snap["now"].astimezone(ICT).date().isoformat(), []
    for t in _coo(snap).get("cards") or []:
        acct = snap["handles"].get(t.get("profile_id")) or "Elle"
        if _recent(t.get("created_at"), snap["now"], 24):
            out.append(_rosie(snap, f"coocard:new:{t['id']}", "coo_card", t["id"], f"New COO card: {t['title']}", acct, t.get("scheduled_date")))
        if t.get("status") == "blocked":
            out.append(_rosie(snap, f"coocard:blocked:{t['id']}", "coo_card", t["id"], f"COO card blocked: {t['title']}", acct,
                              t.get("scheduled_date"), episode=True))
        sd = str(t.get("scheduled_date") or "")
        if re.fullmatch(r"\d{4}-\d\d-\d\d", sd) and sd < today:
            out.append(_rosie(snap, f"coocard:late:{t['id']}:{sd}", "coo_card", t["id"], f"COO card overdue since {sd}: {t['title']}", acct, sd))
    return out


def det_elle_input(snap: dict) -> list[dict]:
    """ROSIE elle_input: something waits on Elle's input (her open Problems, e.g. a Zernio id or logins done, and bot cards that
    need her), from the COO Inbox."""
    return [_rosie(snap, f"elle:{x['key']}", "elle_input", x["key"], f"Waiting on Elle: {x['title']}", "Elle", x.get("due"), episode=True)
            for x in _coo(snap).get("inbox") or []]


# v245 (task_v245, Vincent 2026-10-29 21:04-21:07 ICT): the weekly carousel plan (core/carousel_plan.py). The plan store is read
# here (pure); candidates are computed once per snapshot. A sandbox (STATE redirected) sees them only with CP_STATE_DIR set.
def _v245(event):
    def det(snap):
        import os
        if STATE != ROOT / "state" and not os.environ.get("CP_STATE_DIR"):
            return []
        if "_carousel" not in snap:
            import carousel_plan as CP
            snap["_carousel"] = CP.candidates(snap["now"])
        return [dict(c) for c in snap["_carousel"] if c["event"] == event]
    det.__name__ = f"det_{event}"
    return det


# The registry: one entry per event. instruction = the one-line instruction sent with the wake.
def _v240(name):
    """v240 (task_v240): lazy detectors from core/loops_desire_source.py; a broken module only errors these 4 events."""
    def det(snap):
        if STATE != ROOT / "state":
            return []                      # tests / sandboxes redirect STATE: these loops read the real hole.fm files
        import loops_desire_source as LDS
        return getattr(LDS, name)(snap)
    det.__name__ = name
    return det


EVENTS = [
    {"event": "reel_job_ready", "bot": "producer", "detector": det_reel_job_ready, "urgent": False,
     "instruction": "Make these Reel jobs per the Producer flow (one job per item), then ack each. Production auto-release (Vincent, "
                    "Oct 29 14:08 ICT): do not ask the CEO; build each job from the item's sources (newest scraped first) and task_id; "
                    "a redo item replaces a Reel that failed the audit / US-fit check. v247: items belong to the Mon / Thu batch named "
                    "in the item; an item with fill_for is made in its own cluster for the short fresh-source cluster."},
    {"event": "production_batch_released", "bot": "producer", "detector": det_production_batch_released, "urgent": False,
     "instruction": "v247 Production batch released (Vincent CDT Oct 29 12:31: \"We should make reels every half a week in batch for "
                    "productions\"): the batch item has the batch id, window, per-cluster counts, today's cap split and any fresh-source "
                    "flag. Make its reel_job_ready items (today's share; the rest come tomorrow), follow the SOP on the item, then ack "
                    "the batch item."},
    {"event": "grok_job_offered", "bot": "producer", "detector": det_grok_job_offered, "urgent": True,
     "instruction": "Claim these Grok Reel jobs now (bridge_grok_claim) and run them; do not ack skipped while one is still offered. "
                    "Heartbeat at least every 5 min while you wait on anything (a lapsed claim is re-offered). Not claimed in 30 min -> "
                    "3 re-offers 10 min apart, then the Chief of Staff is woken; Claude takes over only when WaveSpeed covers the job."},
    {"event": "job_waiting", "bot": None, "detector": det_job_waiting, "urgent": True,
     "instruction": "A running Reel job is waiting on you (each item says the job, its ECs and what it waits for, e.g. a source-frame "
                    "score, a Reel brief or a US-fit score). Do that step now through hole.fm so the job can go on, then ack each. "
                    "The item also closes by itself once the job moves past it."},
    {"event": "post_ready", "bot": "publisher", "detector": det_post_ready, "urgent": False,
     "instruction": "Schedule these finished Reels per the posting rules and cadence, then ack each. Skip (ack, do not queue) any"
                    " item with us_fit_below_bar true: its note says 'skip, Analyst score N' (v244). Skip any item with stitch_fail"
                    " true: its note says 'skip, FAIL stitch/join' (v247: two clips joined; the Producer redoes it)."},
    {"event": "post_slot_due", "bot": "publisher", "detector": det_post_slot_due, "urgent": False,
     "instruction": "These posts are past their slot and not confirmed live: check and fix each, then ack."},
    {"event": "read_due", "bot": "analyst", "detector": det_read_due, "urgent": False,
     "instruction": "Enter the 48-hour reads for these Tests, then ack each."},
    {"event": "cohort_decide_due", "bot": "analyst", "detector": det_cohort_decide_due, "urgent": False,
     "instruction": "These Tests reached decide time: record the reads the decision needs, then ack each."},
    {"event": "test_decide_due", "bot": "strategist", "detector": det_test_decide_due, "urgent": False,
     "instruction": "These Tests passed decide time and the rules did not decide them: decide per your rules, then ack each."},
    {"event": "stage_a_slot_free", "bot": "strategist", "detector": det_stage_a_slot_free, "urgent": False,
     "instruction": "A Stage A slot is free on these accounts: build the Stage A test plan per your rules, then ack."},
    {"event": "story_runway_low", "bot": "story_maker", "detector": det_story_runway_low, "urgent": False,
     "instruction": "The Story runway is under target: make Story images per your flow, then ack."},
    {"event": "revenue_content_ready", "bot": "strategist", "detector": det_revenue_content, "urgent": False,
     "instruction": "Monday revenue -> content table is ready (state/revenue_content.json; ops_summary net_weekly.revenue_content): per "
                    "cluster Reels, views, fans in, NET, NET per Reel. Put clusters flagged 'up' higher in this week's plan proposal and "
                    "open a positioning / ICP review for clusters flagged 'positioning_icp_review'. Proposal only: the plan still follows the "
                    "approval rules. Ack."},
    {"event": "autopilot_todo", "bot": None, "detector": det_autopilot_todo, "urgent": False,
     "instruction": "Do these Autopilot to-dos (also on your Weekly cards), then ack each."},
    # v238 Rosie (COO side): she relays to Elle (Vietnamese, only when Elle must act); she never acts on an account herself
    {"event": "account_alert", "bot": "rosie", "detector": det_account_alert, "urgent": True,
     "instruction": "ALERT FOR ELLE: relay each account alert (lock, checkpoint or restriction) to Elle at once; nothing on the account changes until she checks it. Ack each."},
    {"event": "warmup_fail", "bot": "rosie", "detector": det_warmup_fail, "urgent": False,
     "instruction": "These warm-up sessions ended with 0 actions or no Instagram home: tell Elle only if she must check the phone, then ack each."},
    {"event": "pixel_offline", "bot": "rosie", "detector": det_pixel_offline, "urgent": False,
     "instruction": "The Pixel is offline or needs a new Wireless debugging IP: ask Elle to reconnect it, then ack."},
    {"event": "coo_card", "bot": "rosie", "detector": det_coo_card, "urgent": False,
     "instruction": "These COO cards are new, blocked or overdue: handle each per your COO flow, then ack each."},
    {"event": "elle_input", "bot": "rosie", "detector": det_elle_input, "urgent": False,
     "instruction": "These items wait on Elle's input: ask Elle for exactly what is missing, then ack each."},
    # v240 (task_v240, Vincent 2026-10-29 14:30 ICT): desire / POS / source loops (core/loops_desire_source.py)
    {"event": "desire_tag_confirm", "bot": "strategist", "detector": _v240("det_desire_tag_confirm"), "urgent": False,
     "instruction": "These clusters got a Stage A result but their proposed desire tag is under the auto-confirm bar: confirm it or retag "
                    "it with a reason (marketing_cluster_tags_confirm), then ack each."},
    {"event": "pos_review", "bot": "strategist", "detector": _v240("det_pos_review"), "urgent": False,
     "instruction": "Clusters pass Stage A but median PVR stays under the bar: draft a POS-02 cluster set as a Stage A hypothesis "
                    "(marketing_pos02_draft_save, then submit); Vincent approves on the decision card. Ack."},
    {"event": "desire_bank_change", "bot": "analyst", "detector": _v240("det_desire_bank_change"), "urgent": False,
     "instruction": "Competitor reads point to a desire not in the bank or a share shift: propose the change with "
                    "marketing_desire_bank_propose (it goes to Vincent's decision card / monthly OKR review; the bank changes only on his "
                    "approval), or ack with why no change."},
    {"event": "source_review_due", "bot": "analyst", "detector": _v240("det_source_review_due"), "urgent": False,
     "instruction": "Scraped source Reels are waiting over the threshold: watch them (marketing_source_filter_queue status unreviewed, "
                    "marketing_reel_media_link, one marketing_reel_analysis_save kind=source_filter each), then ack."},
    # v245 weekly carousel plan (core/carousel_plan.py): commands go in the wake_ack note, one per line, VERB key=value | text
    {"event": "carousel_plan_confirmed", "bot": "carousel_maker", "detector": _v245("carousel_plan_confirmed"), "urgent": False,
     "instruction": "The weekly carousel plan is confirmed. Make one girl photo carousel per item (its account, its carousel cluster and "
                    "format, due day) following the item's Brand Core + POS refs and Elle's training (ops_summary view=wakes -> "
                    "carousels): a carousels bridge job with the item id in the brief, 2-10 real-looking phone photos, NO text on any "
                    "slide (no hook text; the caption goes in the post caption only). Then ack with note 'SUBMIT item=<n> job=<job id>'. "
                    "You never score your own carousel."},
    {"event": "carousel_weekly_under_target", "bot": "carousel_maker", "detector": _v245("carousel_weekly_under_target"), "urgent": False,
     "instruction": "This account is behind the 3-carousels-a-week pace: make the next due carousel of the plan now, then ack."},
    {"event": "carousel_redo", "bot": "carousel_maker", "detector": _v245("carousel_redo"), "urgent": False,
     "instruction": "This carousel failed (job failed, or the Analyst's audit: identity, brand / POS fit, realism, cluster match, slide "
                    "count, text on a slide; the item says what): make a new one for the same plan item, then ack with "
                    "'SUBMIT item=<n> job=<new job id>'."},
    {"event": "carousel_training_added", "bot": "carousel_maker", "detector": _v245("carousel_training_added"), "urgent": False,
     "instruction": "Elle added or changed carousel training (ops_summary view=wakes -> carousels.training): read it and apply it to "
                    "every carousel from now on, then ack."},
    {"event": "carousel_cluster_research_due", "bot": "strategist", "detector": _v245("carousel_cluster_research_due"), "urgent": False,
     "instruction": "Carousel clusters are their own set (not Reel clusters). Research top-performing GIRL carousels on IG (competitor / "
                    "source / market scan data first: v246 ops_summary view=wakes -> carousels.sources = the watchlist creators' "
                    "carousels + photo posts with slides / likes / comments / views / date and x = likes vs the creator's median; "
                    "add a post you found with 'SOURCE link=https://www.instagram.com/p/<code>/ | why') and propose format-based carousel clusters (selfie dumps, mirror selfies, photo "
                    "dumps ... whatever the market shows) with their source carousels: ack with lines 'CLUSTER_PROPOSE name='...' "
                    "format=<snake_case> score=<0-100> [desire=<bank key>] source=<url>;@account;views:N,likes:N;YYYY-MM-DD (repeat source=) "
                    "| how the score was computed' (id=CCn adds sources / a score to an existing proposal). Elle confirms them."},
    {"event": "carousel_cluster_proposed", "bot": "rosie", "detector": _v245("carousel_cluster_proposed"), "urgent": False,
     "instruction": "Carousel clusters wait for Elle's brand check (Brand Core + positioning; see ops_summary view=wakes -> "
                    "carousels.clusters with their source carousels). Relay her answer verbatim in the ack note: 'CLUSTER_CONFIRM "
                    "id=CCn brand=pass | her words', 'CLUSTER_EDIT id=CCn name='...' format=... desire=<bank key|none> | her words' or "
                    "'CLUSTER_RETIRE id=CCn | her words'. Only a cluster Elle confirms can be planned. Only Elle's words, never your own. "
                    "v246: when Elle sends a carousel source link, add it with 'SOURCE link=https://www.instagram.com/p/<code>/ | her "
                    "words' (one line per link) in the note of any wake sent to you."},
    {"event": "carousel_plan_review", "bot": "strategist", "detector": _v245("carousel_plan_review"), "urgent": False,
     "instruction": "The automatic carousel pick wrote this week's plan (ops_summary view=wakes -> carousels.plan). Review it against "
                    "carousel KPIs / OKRs before the deadline; to change it ack with lines like 'PROPOSE swap item=2 cluster=CC3 | reason', "
                    "'PROPOSE add account=@handle cluster=CC2 | reason' or 'PROPOSE remove item=3 | reason' (confirmed carousel clusters "
                    "only; Elle's edits win). No change: ack done."},
    {"event": "carousel_plan_elle", "bot": "rosie", "detector": _v245("carousel_plan_elle"), "urgent": False,
     "instruction": "A carousel plan waits for Elle's brand check (Brand Core + positioning); it auto-confirms at the time shown. Show "
                    "Elle the items (ops_summary view=wakes -> carousels.plan) and relay her answer verbatim in the ack note: "
                    "'CONFIRM brand=pass | her words', 'EDIT item=<n> cluster=<CCn> | her words', 'DROP item=<n> | her words' or "
                    "'ADD cluster=<CCn> count=1 | her words'. Her carousel training: 'TRAIN | the material' (or link=https://...). "
                    "Only Elle's words, never your own."},
    {"event": "carousel_audit_due", "bot": "analyst", "detector": _v245("carousel_audit_due"), "urgent": False,
     "instruction": "Audit this carousel (you are the only scorer): identity (looks like Scarlett, the existing identity QC), brand / POS "
                    "fit (the item's refs), realism (a real phone photo: no AI artifacts, natural proportions, hands, lighting), cluster "
                    "match (the item's carousel cluster format), 2-10 slides, any text on a slide (always a fail). Ack with 'AUDIT "
                    "job=<id> identity=pass|fail brand=pass|fail realism=pass|fail cluster=pass|fail slides=<n> overlay=none|found "
                    "verdict=approve|redo | note'. Approve hands it to the Publisher; redo sends it back to the Carousel Maker."},
    {"event": "carousel_ready_to_publish", "bot": "publisher", "detector": _v245("carousel_ready_to_publish"), "urgent": False,
     "instruction": "An Analyst-approved carousel is ready: prepare it with marketing_carousel_post_check only. While the carousel post "
                    "switch is OFF the item stays held: queue or send nothing."},
]
BY_EVENT = {e["event"]: e for e in EVENTS}


# ------------------------------------------------------------------ v239 Chief of Staff (COS)
# task_v239 (extends v236/v238). The Chief of Staff is woken when the OTHER bots need watching. Its events come from the dispatcher's
# own store (stuck items, failed wakes, caps: core/wake_dispatch.chief_candidates), Rosie's account_alert candidates (the same event,
# also sent to the COS, urgent) and new CEO blockers (ceo_inputs below, read only). They are not in EVENTS (which maps one event to
# one bot); the dispatcher picks the COS text from CHIEF_EVENTS. The COS acks with ops_update action wake_ack bot=chief.
CHIEF_EVENTS = {
    "stuck": {"instruction": "These bot wake items got no ack in 3 h (or no wake went out): check each bot's run in hole.fm "
                             "(ops_summary view=wakes), nudge or re-run it, then ack each."},
    "wake_failed": {"instruction": "A wake to these bots failed (5 attempts used, 400 = routine paused / Active off, 401 = key invalid): "
                                   "fix the routine or ask Vincent for a new key, then ack each."},
    "cap_hit": {"instruction": "These bots hit their daily wake cap with items still waiting: decide what waits for tomorrow (raise a cap "
                               "only with Vincent's words), then ack each."},
    "account_alert": {"instruction": "Account alert (lock / checkpoint): make sure Rosie relays it to Elle now and nothing on the account "
                                     "changes until she checks it, then ack each."},
    "ceo_blocker": {"instruction": "New blocker / high-severity card in Vincent's Inbox: prepare it (what happened, options, your pick) "
                                  "or solve it if it is yours, then ack each."},
    # v249 (task_v249): never lose a Production day to unclaimed Grok jobs or a low WaveSpeed balance
    "grok_unclaimed": {"instruction": "A Grok Reel job was not claimed by the Producer after 3 re-offers (held on grok) or ended blocked "
                                      "unclaimed: get the Producer to claim it now (check its routine / wake log: ops_summary view=wakes), "
                                      "or have it re-queued with bridge_draft_job (same brief, -r2 job id). Never leave it blocked; ack each."},
    "wavespeed_low": {"instruction": "WaveSpeed balance is below what today's jobs need: Claude fallback jobs are held (they would stop at "
                                     "the video master). Make sure the CEO decision item 'Top up WaveSpeed' is on Vincent's card and keep "
                                     "the jobs with the Grok Producer (Higgsfield path) meanwhile; never pay or change caps. Ack each."},
}


def ceo_inputs() -> list[dict]:
    """New CEO Inbox blockers for the COS: open v230 Problems owned by the CEO with kind blocker or severity high / critical, made in
    the last 24 h (state/problems.json, read only). Raises when the file cannot be read."""
    d = _load(STATE / "problems.json", None)
    if not isinstance(d, dict):
        raise RuntimeError("problems.json unreadable")
    out = []
    for p in d.get("problems") or []:
        if not isinstance(p, dict) or p.get("owner") != "ceo" or p.get("status") != "open":
            continue
        if p.get("kind") != "blocker" and p.get("severity") not in ("high", "critical"):
            continue
        out.append({"id": p.get("id"), "title": str(p.get("title") or "")[:200], "kind": p.get("kind"), "severity": p.get("severity"),
                    "created_at": p.get("created_at"), "raised_by": p.get("raised_by")})
    return out


def detect(snap: dict, cfg: dict | None = None) -> list[dict]:
    cfg = cfg or {}
    out = []
    for e in EVENTS:
        try:
            if e["event"] == "test_decide_due":
                rows = e["detector"](snap, float(cfg.get("decide_grace_min", 90)))
            else:
                rows = e["detector"](snap)
        except Exception as exc:  # noqa: BLE001  one broken detector never stops the others
            out.append({"error": f"{e['event']}: {type(exc).__name__}: {str(exc)[:160]}", "event": e["event"]})
            continue
        for r in rows:
            r.setdefault("urgent", e["urgent"])
            out.append(r)
    return out
