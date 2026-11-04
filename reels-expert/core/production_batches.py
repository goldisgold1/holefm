"""v247 Production batches (task_v247, COS 00:40 ICT Oct 30). Owner words, Vincent (CEO), CDT 2026-10-29:
  12:31 "We should make reels every half a week in batch for productions the test r plans productioms r plan as well"
  12:30 "Yes raise the cap to 14 jobs today only"   (a one-off the COS applied; nothing here reads or changes a cap value)

Production Reels are made in TWO planned batches a week instead of a weekly drip:
  Monday batch    released Mon 00:00 UTC (07:00 ICT), covers Mon 07:00 -> Thu 07:00 ICT (3 days)
  Thursday batch  released Thu 00:00 UTC (07:00 ICT), covers Thu 07:00 -> Mon 07:00 ICT (4 days)
Count per active Production account x cluster = the factory plan (core/weekly_number: the one weekly number) split by days
(Mon round(n x 3/7), Thu the rest: 14/week -> 6 + 8), minus the Reels already made or queued for that window. A Reel (EC) counts
in ONE window: the window its post is scheduled in, else the window its job was created in; redo jobs of the same EC count once.

Each batch is a planned item like a Test: planned / releasing / making (made X of N) / done / blocked + reason, with the
per-cluster counts and the cap split ("7 today, 5 tomorrow"); the next 2 weeks are listed ahead. A batch never breaks a cap:
core/production_autorelease.headroom() is the bridge's own arithmetic, a spilling batch keeps 1 job a day free for a redo and goes
on the next server day. A fresh-only cluster (C5, Vincent 2026-10-27: C5 only from fresh sources) short of never-used sources
fills the short slots from the account's cluster that has sources; the batch says so (flagged on the timeline).

Pure functions over core/wake_events.snapshot(); no LLM, nothing is drafted here (the Producer drafts each job, as before).
  python3 core/production_batches.py            the batches now + next 2 weeks (JSON)"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc
RELEASE_WEEKDAYS = (0, 3)          # Monday, Thursday; released at the server-day start (00:00 UTC = 07:00 ICT)
HORIZON_DAYS = 14
OWNER_WORDS = [
    {"who": "Vincent (CEO)", "at": "CDT 2026-10-29 12:31 (ICT Oct 30 00:31)",
     "text": "We should make reels every half a week in batch for productions the test r plans productioms r plan as well"},
    {"who": "Vincent (CEO)", "at": "CDT 2026-10-29 12:30 (ICT Oct 30 00:30)", "text": "Yes raise the cap to 14 jobs today only",
     "note": "one-off applied by the COS (hfm-jobcap-revert2 reverts to 8 at 2026-10-30 00:00:30 UTC); v247 changes no cap"},
]
SOP = ("Producer SOP for every Reel of this batch (v247 record, not new rules): 1) ONE continuous-take Wan 3.0 prompt, no stitched "
       "or joined clips (Vincent 12:20 CDT Oct 29: \"Make sure wan 3.0 didnt have that two clip sticthc together like before\"). "
       "2) First-frame audit >= 70. 3) Analyst pre-publish: US fit >= 70, identity, transcript vs source, no stitch/join (jump cut, "
       "reset or repeat mid-clip, sudden face/body/background change = FAIL). 4) Auto 1080p upscale (server). 5) meta_clean for "
       "originals and for Genjutsu / new Wan render variants; repurpose + meta_clean ONLY for caption-variation variants (Vincent "
       "12:24-12:25 CDT Oct 29). Never our own captions.")
STATUS = {"planned": "Planned", "releasing": "Releasing", "making": "Making", "done": "Done", "blocked": "Blocked"}


# ------------------------------------------------------------------ calendar (pure)
def _utc_day(t: datetime) -> datetime:
    return t.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


def release_at(t: datetime) -> datetime:
    """The latest batch release at or before t (00:00 UTC of a Monday or Thursday)."""
    d = _utc_day(t)
    while d.weekday() not in RELEASE_WEEKDAYS:
        d -= timedelta(days=1)
    return d


def next_release(start: datetime) -> datetime:
    d = start + timedelta(days=1)
    while d.weekday() not in RELEASE_WEEKDAYS:
        d += timedelta(days=1)
    return d


def window(t: datetime) -> tuple[datetime, datetime]:
    s = release_at(t)
    return s, next_release(s)


def batch_id(start: datetime) -> str:
    return "pb-" + start.astimezone(UTC).date().isoformat()


def _monday(start: datetime) -> datetime:
    return start - timedelta(days=start.weekday())


def share(weekly_n: int, start: datetime, end: datetime) -> int:
    """This window's part of a weekly number: round(n x cum_end/7) - round(n x cum_start/7), days counted from Monday 00:00
    UTC (Mon 3 days, Thu 4 days: 14 -> 6 + 8; 2 -> 1 + 1). Python's round() is banker's; use half-up so the week adds up."""
    def r(x: float) -> int:
        return int(x + 0.5)
    m = _monday(start)
    a, b = (start - m).days, (end - m).days
    return r(weekly_n * b / 7) - r(weekly_n * a / 7)


def ict(d: datetime, fmt: str = "%a %b %-d %H:%M") -> str:
    return d.astimezone(ICT).strftime(fmt)


def window_text(start: datetime, end: datetime) -> str:
    return f"{ict(start)} -> {ict(end)} ICT"


def label(start: datetime) -> str:
    return f"{ict(start, '%a %b %-d')} batch"


def _iso(d: datetime | None) -> str | None:
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


def _ts(v) -> datetime | None:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except ValueError:
        return None


# ------------------------------------------------------------------ units (one per EC) and slots
def _post_index(posts: list) -> dict:
    """{ec_id: earliest scheduled time} of posts that are not cancelled / failed."""
    out = {}
    for p in posts or []:
        if not isinstance(p, dict) or p.get("status") in ("cancelled", "failed") or not p.get("ec_id"):
            continue
        t = _ts(p.get("scheduled_for"))
        if t and (p["ec_id"] not in out or t < out[p["ec_id"]]):
            out[p["ec_id"]] = t
    return out


def _mine(row: dict, jobs: list) -> list:
    cid = row.get("cluster_id")
    return sorted([j for j in jobs if j.get("account") == row.get("profile_id") and cid
                   and (j.get("cluster") == cid or str(j.get("cluster") or "").startswith(cid + " ")) and j.get("state") != "cancelled"],
                  key=lambda j: j["created_at"])


def units(row: dict, jobs: list, posts: list, bad=lambda j: j.get("state") == "failed") -> list:
    """One unit per Reel (EC) of this account x cluster: {ec, at, good, job}. A unit is good when a job of it is not bad or its post
    is scheduled; at = its post time when scheduled, else its first job's creation."""
    pidx = _post_index(posts)
    by = {}
    for j in _mine(row, jobs):
        key = (j.get("ec_ids") or [None])[0] or j["job_id"]
        by.setdefault(key, []).append(j)
    out = []
    for key, js in by.items():
        good = [j for j in js if not bad(j)]
        posted = pidx.get(key)
        at = posted or datetime.fromtimestamp(js[0]["created_at"], UTC)
        rep = good[-1] if good else js[-1]
        out.append({"ec": key, "at": at, "good": bool(good) or bool(posted), "job": rep, "posted_at": posted,
                    "bad_job": None if good or posted else js[-1]})
    seen = set(by)
    for p in posts or []:       # Reels whose job is older than the job scan but whose post is scheduled into a window
        if (isinstance(p, dict) and p.get("ec_id") and p["ec_id"] not in seen and p.get("test_id") == row.get("test_id")
                and p.get("status") not in ("cancelled", "failed") and pidx.get(p["ec_id"])):
            seen.add(p["ec_id"])
            out.append({"ec": p["ec_id"], "at": pidx[p["ec_id"]], "good": True, "job": None, "posted_at": pidx[p["ec_id"]], "bad_job": None})
    return sorted(out, key=lambda u: u["at"])


def in_window(us: list, start: datetime, end: datetime) -> tuple[list, list]:
    w = [u for u in us if start <= u["at"] < end]
    return [u for u in w if u["good"]], [u for u in w if not u["good"]]


# ------------------------------------------------------------------ sources
def fresh_count(cluster_id: str, supply: dict) -> int:
    """Never-used usable sources of a cluster (source_supply uses.use_count == 0)."""
    c = (supply or {}).get(str(cluster_id or "").upper()) or {}
    uses = c.get("uses") or {}
    return sum(1 for s in c.get("usable_ids") or [] if int((uses.get(s) or {}).get("use_count") or 0) == 0)


def usable_count(cluster_id: str, supply: dict) -> int:
    c = (supply or {}).get(str(cluster_id or "").upper()) or {}
    uses = c.get("uses") or {}
    return sum(1 for s in c.get("usable_ids") or [] if (uses.get(s) or {}).get("uses_remaining", 1) > 0)


# ------------------------------------------------------------------ the plan
def _rule(snap: dict) -> dict:
    return snap.get("autorelease") or {}


def _weekly(row: dict) -> int:
    import weekly_number as WN
    return int(WN.weekly(row["profile_id"], row["cluster_id"])["n"])


def _held(row: dict, snap: dict, current: bool = True) -> str | None:
    import wake_events as WE
    if row.get("hold"):
        return f"held by Vincent since {WE.ict_text(WE._ts(row['hold'].get('at')))}: {WE.clean(row['hold'].get('why'))[:160]}"
    if row.get("excluded"):
        return WE.clean(row["excluded"])[:200]
    if snap.get("paid_pause") and current:     # the bridge's paid pause is today's (a cap reached): never a later batch's hold
        return f"paid jobs paused today: {WE.clean(snap['paid_pause'])[:160]}"
    return None


def _split(n_open: int, room_today: int, per_day: int, reserve: int, now: datetime, horizon: int = 10) -> list:
    """[{day, n}] server days (UTC) the open jobs of a batch go out on: today what fits (minus the redo reserve when the batch
    spills), then per_day - reserve each next day while it still spills."""
    out, left, d = [], n_open, _utc_day(now)
    cap = room_today
    for _ in range(horizon):
        if left <= 0:
            break
        take = left if left <= cap else max(0, cap - reserve)
        if take:
            out.append({"day": d.date().isoformat(), "n": take})
        left -= take
        d += timedelta(days=1)
        cap = per_day
    if left > 0:
        out.append({"day": None, "n": left})
    return out


def split_text(split: list, now: datetime) -> str:
    if not split:
        return ""
    today = _utc_day(now).date()
    parts = []
    for s in split:
        if s["day"] is None:
            parts.append(f"{s['n']} later")
            continue
        dd = datetime.fromisoformat(s["day"]).date()
        name = "today" if dd == today else "tomorrow" if dd == today + timedelta(days=1) else dd.strftime("%a")
        parts.append(f"{s['n']} {name}")
    if len(parts) == 1 and parts[0].endswith("today"):
        return f"all {split[0]['n']} today"
    return ", ".join(parts)


def _per_day(snap: dict) -> int:
    """Jobs a future server day can take: the jobs/day cap and the $ caps, as headroom() reads them for an empty day."""
    room = snap.get("room") or {}
    caps = room.get("caps") or {}
    jpd = int(caps.get("jobs_per_day") or 0) or 99
    by_usd = room.get("per_day_usd_jobs")
    return max(0, min(jpd, int(by_usd) if by_usd is not None else jpd))


def plan(snap: dict, horizon_days: int = HORIZON_DAYS) -> dict:
    """{current, batches}: the batch containing now (with slots) + the planned ones for the next horizon_days + the last one."""
    if "_batch_plan" in snap:
        return snap["_batch_plan"]
    import wake_events as WE
    now = snap["now"]
    ar = _rule(snap)
    jobs = snap.get("batch_jobs") if snap.get("batch_jobs") is not None else snap["jobs"]
    grace = float(ar.get("redo_grace_h") or 6)
    bad = (lambda j: WE._bad_job(j, snap, grace)) if ar.get("on") else (lambda j: j.get("state") == "failed")
    fresh_only = {str(c).upper() for c in (ar.get("fresh_only_clusters") or [])}
    supply = snap.get("supply") or {}
    rows = [r for r in snap["production"] if r.get("cluster_id")]
    us = {r["test_id"]: units(r, jobs, snap.get("posts") or [], bad) for r in rows}
    cs, ce = window(now)
    since = _ts(ar.get("batch_set_at"))
    prev = release_at(cs - timedelta(days=1))
    starts = ([prev] if since and next_release(prev) > since else []) + [cs]   # a window that ended before the rule: not a batch
    while True:
        nx = next_release(starts[-1])
        if nx > now + timedelta(days=horizon_days):
            break
        starts.append(nx)
    batches = []
    for s in starts:
        e = next_release(s)
        cur = s == cs
        b = {"id": batch_id(s), "label": label(s), "release_at": _iso(s), "release_ict": ict(s) + " ICT", "window_start": _iso(s),
             "window_end": _iso(e), "window": window_text(s, e), "days": (e - s).days, "current": cur, "past": e <= now,
             "clusters": [], "slots": [] if cur else None, "flags": []}
        for r in rows:
            held = _held(r, snap, current=cur)
            target = share(_weekly(r), s, e)
            good, badu = in_window(us[r["test_id"]], s, e)
            b["clusters"].append({"test_id": r["test_id"], "profile_id": r["profile_id"], "account": r["account"],
                                  "cluster_id": r["cluster_id"], "cluster": f"{r['cluster_id']} {r.get('cluster') or ''}".strip(),
                                  "target": target, "made": len(good), "failed": len(badu), "held": held,
                                  "fresh_only": r["cluster_id"].upper() in fresh_only,
                                  "done": sum(1 for u in good if u["job"] is None or u["job"]["state"] == "completed")})
        _fill(b, rows, supply, fresh_only, cur)
        if cur:
            b["slots"] = _slots(b, rows, us, s, e, snap)
        batches.append(b)
    cur = next(b for b in batches if b["current"])
    room = snap.get("room") or {}
    open_n = sum(1 for x in cur["slots"] if x["open"])
    left = int(room.get("n") or 0) - int(snap.get("reel_jobs_open") or 0)
    reserve = int(ar.get("redo_reserve") or 1)
    per_day = _per_day(snap)
    for b in batches:
        live = [c for c in b["clusters"] if not c["held"]]
        for c in live:
            c["make"] = c["target"] + c.get("fill_in", 0) - c.get("short", 0) - c.get("covered", 0)
        tot = sum(c["target"] for c in live)
        planned = sum(c["target"] for c in b["clusters"])
        made = sum(min(c["made"], c["target"] + c.get("fill_in", 0)) for c in live)
        done = sum(min(c["done"], c["target"] + c.get("fill_in", 0)) for c in live)
        b.update(total=tot, made=made, done=done, to_make=max(0, tot - made))
        held_all = bool(b["clusters"]) and all(c["held"] for c in b["clusters"])
        if b["current"]:
            b["open"] = open_n
            b["split"] = _split(open_n, max(0, left), per_day, reserve, now)
            b["split_text"] = split_text(b["split"], now)
        else:
            b["open"] = 0
            b["split"] = _split(b["to_make"] if not b["past"] else 0, per_day, per_day, reserve, _ts(b["release_at"]))
            b["split_text"] = split_text(b["split"], now)
        if held_all:
            st, why = "blocked", "; ".join(sorted({f"{c['cluster_id']}: {c['held']}" for c in b["clusters"]}))[:300]
        elif not b["clusters"]:
            st, why = "blocked", "no active Production cluster"
        elif b["past"]:
            st, why = ("done" if done >= tot else "blocked"), (None if done >= tot else f"window ended with {done} of {tot} done")
        elif not b["current"]:
            st, why = "planned", None
        elif open_n:
            st, why = "releasing", None
        elif made < tot:
            st, why = "blocked", "; ".join(b["flags"]) or "slots held"
        elif done < tot:
            st, why = "making", None
        else:
            st, why = "done", None
        part = [f"{c['cluster_id']}: {c['held']}" for c in b["clusters"] if c["held"]] if not held_all else []
        b.update(status=st, status_label=STATUS[st], reason=why, partial_holds=part,
                 progress=(f"made {made} of {tot}" + (f", {done} done" if done and done < made else "")) if live else f"0 of {planned} (held)",
                 counts_text=" + ".join(f"{c['cluster_id']} {c.get('make', c['target'])}" + (" (held)" if c["held"] else "")
                                        + (f" (incl. {c['fill_in']} for {c['fill_for']})" if c.get("fill_in") else "")
                                        for c in b["clusters"]))
    out = {"current": cur, "batches": batches, "as_of": _iso(now), "sop": SOP, "rule": "v247: Mon + Thu 00:00 UTC (07:00 ICT) batches",
           "reserve": reserve, "per_day": per_day}
    snap["_batch_plan"] = out
    return out


def _fill(b: dict, rows: list, supply: dict, fresh_only: set, cur: bool) -> None:
    """Fresh-only clusters short of never-used sources: the short slots go to the account's cluster with the most usable sources.
    A donor's Reels beyond its own target count as fill already made (covered), so nothing is made twice."""
    for c in b["clusters"]:
        if not c["fresh_only"] or c["held"]:
            continue
        donors = [d for d in b["clusters"] if d is not c and d["profile_id"] == c["profile_id"] and not d["held"]
                  and not d["fresh_only"] and usable_count(d["cluster_id"], supply) > 0]
        donor = max(donors, key=lambda d: usable_count(d["cluster_id"], supply)) if donors else None
        own_open = max(0, c["target"] - c["made"])
        covered = min(max(0, donor["made"] - donor["target"] - donor.get("fill_in", 0)), own_open) if donor else 0
        need = own_open - covered
        fresh = fresh_count(c["cluster_id"], supply)
        short = max(0, need - fresh) if not b["past"] else 0
        c.update(fresh_sources=fresh, covered=covered, short=short, own_open=own_open)
        if donor and (covered or short):
            donor["fill_in"] = donor.get("fill_in", 0) + covered + short
            donor["fill_for"] = c["cluster_id"]
            c["donor"] = donor["cluster_id"]
        if short:
            b["flags"].append(f"{c['cluster_id']} short of fresh sources ({fresh} fresh for {need} Reels): "
                              + (f"{short} made as {donor['cluster_id']}" if donor else
                                 f"{short} not made (no other cluster on {c['account']} has sources)")
                              + f" (Vincent 2026-10-27: {c['cluster_id']} only from fresh sources)")


def _slots(b: dict, rows: list, us: dict, s: datetime, e: datetime, snap: dict) -> list:
    """The current batch's slots as wake items (the quota shape core/wake_dispatch already tracks). Own slots past the Reels made:
    first the ones a donor already covered (done), then the open ones, last the ones short of fresh sources (held; the donor's
    fill slots make them)."""
    import wake_events as WE
    ar = _rule(snap)
    out = []
    byid = {c["test_id"]: c for c in b["clusters"]}
    for r in rows:
        c = byid[r["test_id"]]
        good, badu = in_window(us[r["test_id"]], s, e)
        n_own, made = c["target"], min(len(good), c["target"])
        cov, short, own_open = c.get("covered", 0), c.get("short", 0), c.get("own_open", max(0, c["target"] - made))
        total = n_own + c.get("fill_in", 0)
        cname = f"{r['cluster_id']} {r.get('cluster') or ''}".strip()
        for n in range(1, total + 1):
            fill = n > n_own
            u = good[n - 1] if len(good) >= n else None
            k = n - made                                   # 1.. = the own slots not made in this cluster
            held, note = c["held"], None
            if not fill and u is None and not held and k >= 1:
                if k <= cov:
                    note = f"made as {c.get('donor')} (fresh {r['cluster_id']} sources short)"
                elif k > own_open - short:
                    held = (f"short of fresh {r['cluster_id']} sources: made as {c['donor']} instead" if c.get("donor") else
                            f"short of fresh {r['cluster_id']} sources and no other cluster on {r['account']} has sources")
            job = (u or {}).get("job")
            done = bool(u and (job is None or job["state"] == "completed")) or bool(note)
            redo = bool(badu) and u is None and not note and not held and n <= len(good) + len(badu)
            key = f"batch:{b['id']}:{r['profile_id']}:{r['cluster_id']}:" + (f"fill{n - n_own}" if fill else str(n))
            it = {"key": key, "bot": "producer", "event": "reel_job_ready", "kind": "reel_job",
                  "ref": job["job_id"] if job else (u["ec"] if u else r["test_id"]), "job_id": job["job_id"] if job else None,
                  "job_state": job["state"] if job else None, "account": r["account"], "cluster": cname, "test_id": r["test_id"],
                  "due": s.astimezone(ICT).date().isoformat(), "ready_at": _iso(s), "n": n, "of": total, "held": held,
                  "week": b["id"], "done": done, "in_progress": bool(u and job and job["state"] != "completed"),
                  "gone_means": "cancelled", "cluster_id": r["cluster_id"],
                  "batch": {"id": b["id"], "label": b["label"], "window": b["window"]},
                  "open": not (held or done or u is not None)}
            if fill:
                it.update(fill_for=c.get("fill_for"), note=f"fills a {c.get('fill_for')} slot (fresh {c.get('fill_for')} sources short)")
            if note:
                it["note"] = note
            if redo and badu[-1].get("bad_job"):
                it.update(redo=True, redo_max=int(ar.get("redo_max_per_slot") or 2),
                          redo_note=f"re-queued: the Reel of job {badu[-1]['bad_job']['job_id']} failed "
                                    f"({WE._bad_why(badu[-1]['bad_job'])}) and did not post")
            out.append(it)
    return out


def released_candidate(snap: dict) -> dict | None:
    """The ONE Producer wake item per batch (event production_batch_released): batch id, window, per-cluster counts, split, flags
    and the SOP. Done once nothing is left to make."""
    p = plan(snap)
    b = p["current"]
    if b["status"] == "blocked" and not b["open"]:
        return None
    room = snap.get("room") or {}
    left = int(room.get("n") or 0) - int(snap.get("reel_jobs_open") or 0)
    if b["open"] > left:
        left -= int(_rule(snap).get("redo_reserve") or 1)
    now_n = max(0, min(b["open"], left))         # what goes out this tick: the batch wake rides with these Reel items
    per = {c["cluster_id"]: c.get("make", c["target"]) for c in b["clusters"] if not c["held"]}
    info = {"id": b["id"], "label": b["label"], "window": b["window"], "per_cluster": per, "total": b["total"], "made": b["made"],
            "open": b["open"], "split": b["split_text"], "flags": b["flags"][:4], "sop": SOP,
            "accounts": sorted({c["account"] for c in b["clusters"] if not c["held"]})}
    return {"key": f"pbatch:{b['id']}", "bot": "producer", "event": "production_batch_released", "kind": "batch", "ref": b["id"],
            "account": ", ".join(info["accounts"]), "cluster": " + ".join(f"{k} {v}" for k, v in per.items()),
            "due": datetime.fromisoformat(b["release_at"].replace("Z", "+00:00")).astimezone(ICT).date().isoformat(),
            "label": f"{b['label']} ({b['window']}): " + ", ".join(f"{k} {v}" for k, v in per.items()) + f"; {b['split_text'] or 'nothing left'}",
            "batch": info, "gone_means": "done",
            **({"state_hint": "done"} if not b["open"] else {"state_hint": "queued"} if not now_n else {})}


# ------------------------------------------------------------------ readers (dashboard / ops_summary / CLI)
def _snap(now: datetime | None = None) -> dict:
    import wake_events as WE
    sn = WE.snapshot({}, {}, now, rvs=False, coo=False, ceo=False)
    try:
        import wake_dispatch as WD
        d = WD._read()
        t0 = WD._iso(sn["now"].astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0))
        sn["reel_jobs_open"] = sum(1 for i in d["items"].values() if i.get("bot") == "producer" and i.get("kind") == "reel_job"
                                   and i["state"] == "woken" and str(i.get("woken_at") or "") >= t0)
    except Exception:  # noqa: BLE001
        pass
    return sn


def compact_batch(b: dict) -> dict:
    return {k: b.get(k) for k in ("id", "label", "release_at", "window_start", "window_end", "release_ict", "window", "days", "status", "status_label", "reason", "progress",
                                  "total", "made", "done", "counts_text", "split_text", "flags", "partial_holds", "current")} | {
        "clusters": [{k: c.get(k) for k in ("cluster_id", "account", "target", "made", "held", "make", "fill_in", "fill_for", "short", "covered", "fresh_sources")
                      if c.get(k) not in (None, 0, False) or k in ("target", "made")} for c in b["clusters"]]}


def build(now: datetime | None = None, snap: dict | None = None) -> dict:
    sn = snap or _snap(now)
    if not (_rule(sn).get("batch_mode")):
        return {"on": False, "batches": [], "note": "v247 batch mode is off (state/production_autorelease.json batch_mode)"}
    p = plan(sn)
    return {"on": True, "as_of": p["as_of"], "rule": p["rule"], "sop": SOP, "owner_words": OWNER_WORDS,
            "batches": [compact_batch(b) for b in p["batches"]], "reserve": p["reserve"], "per_day": p["per_day"]}


def compact(now: datetime | None = None) -> dict:
    """ops_summary.production_batches: the current batch + the next 2 weeks (planned), short."""
    d = build(now)
    if not d.get("on"):
        return d
    return {"on": True, "as_of": d["as_of"], "rule": d["rule"],
            "batches": [{k: b.get(k) for k in ("id", "label", "window", "status", "reason", "progress", "counts_text", "split_text", "flags")}
                        for b in d["batches"] if b["status"] != "done" or b["current"]]}


def main(argv=None) -> int:
    print(json.dumps(build(), indent=1, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
