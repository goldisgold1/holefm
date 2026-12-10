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
SOP = ("Producer SOP for every Reel of this batch (v247 record, not new rules): 1) The prompt copies Video 1: one take only if the source is one take, the same cuts if it has cuts, and no clips joined that the source does not have "
       "(Vincent Nov 9: \"the continous take only apply if the reel is a continuous take\"). "
       "2) First-frame audit >= 75 (R-FRAME-BAR; a frame still unscored after the 30-min wait is blocked, never rendered). "
       "3) Analyst pre-publish: US fit >= 70 (R-POST-GATE), identity, transcript vs source, no stitch/join the source does not have (jump cut, "
       "reset or repeat mid-clip, sudden face/body/background change = FAIL). 4) Auto 1080p upscale (server). 5) meta_clean for "
       "originals and for Genjutsu / new Wan render variants; repurpose + meta_clean ONLY for caption-variation variants (Vincent "
       "12:24-12:25 CDT Oct 29). Never our own captions.")
SOP += (" 6) Order (Vincent 2026-11-07 \"Yes, fix all\"): make the ready direct-copy cards first (batch copy_first, the card named on"
        " each open slot); never hold them for a remix or for another EC's approval; a blocked job never blocks the batch.")
SOP += (" 7) R-PERSON-PICK (Vincent 2026-11-08): Reels Vincent or Elle sent (batch picks_first, the source named on the slot) go before the copy cards. Make the EC card yourself from"
        " the Analyst's read; never wait for the read. R-SWAP: score the source frame you pick (attempt 0, your first-frame reply says how); the first-frame row then says whether it keeps the source look or swaps in our package; follow the row.")
MANIFEST = Path("/var/lib/reel-sources/manifest.json")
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


def acct_keys(row: dict) -> set:
    """The row's account ID plus its handle with and without @ (bridge jobs carry either; Nov 7 leak fix: jobs filed under
    the @handle were not counted, so batches over-asked). Same rule as volume_regulator._acct_keys."""
    keys = {str(row.get("profile_id") or "")}
    h = str(row.get("account") or "").strip().lstrip("@").lower()
    if h:
        keys |= {h, "@" + h}
    return keys - {""}


def job_mine(j: dict, keys: set, cid) -> bool:
    a = str(j.get("account") or "").strip()
    c, k = str(j.get("cluster") or "").upper().strip(), str(cid or "").upper()
    return bool(k) and (a in keys or a.lower() in keys) and (c == k or c.startswith(k + " ") or c.startswith(k + "\u00b7"))


def _mine(row: dict, jobs: list) -> list:
    cid, keys = row.get("cluster_id"), acct_keys(row)
    return sorted([j for j in jobs if job_mine(j, keys, cid) and j.get("state") != "cancelled"], key=lambda j: j["created_at"])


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
    return _weekly_src(row)[0]


def _weekly_src(row: dict) -> tuple:
    """(Reels per week, where it came from). judge-1203 part 6: the Strategist's lane volume first (core/prod_planner, her
    LANE_VOLUME lines); then the slot plan; then the weekly number. Caps still bind (the batch never breaks a cap)."""
    try:
        import prod_planner as _PP
        _v = _PP.weekly_for(row["profile_id"], row["cluster_id"])
        if _v is not None:
            return int(_v), "strategist"
    except Exception:  # noqa: BLE001  unreadable = the volume as before
        pass
    return _weekly_old(row)


def _weekly_old(row: dict) -> tuple:
    try:   # ap1129 SLOT: the slot plan's proven slots for this account x cluster (switch off = None = the weekly number)
        import slot_plan as _SP
        _n = _SP.weekly_for(row["profile_id"], row["cluster_id"])
        if _n is not None:
            return int(_n), "slot plan"
    except Exception:  # noqa: BLE001
        pass
    import weekly_number as WN
    return int(WN.weekly(row["profile_id"], row["cluster_id"])["n"]), "weekly number"


def _held(row: dict, snap: dict, current: bool = True) -> str | None:
    import wake_events as WE
    try:   # m1freeze-1210: temporary per-model spend freeze (already-made stock continues posting)
        import slot_plan as _SP_FRZ
        import models as _MD_FRZ
        _mid = str(row.get("model") or _MD_FRZ.of_account(row.get("profile_id") or "") or "M1").strip().upper()
        if _SP_FRZ.is_frozen(_mid):
            return f"model {_mid} spend frozen by Vincent: {_SP_FRZ.freeze_reason(_mid)[:140]}"
    except Exception:  # noqa: BLE001
        pass
    if row.get("hold"):
        return f"held by Vincent since {WE.ict_text(WE._ts(row['hold'].get('at')))}: {WE.clean(row['hold'].get('why'))[:160]}"
    if row.get("excluded"):
        return WE.clean(row["excluded"])[:200]
    try:   # judge-1203 part 5/6: an account whose Account Status says limited gets no slots (Elle archives it; capacity replaces it)
        import prod_planner as _PP
        if row.get("profile_id") in _PP.limited():
            return "account limited (Account Status): no new Reels; Elle archives it (R-ACCOUNT-RETIRE), capacity asks for a spare"
    except Exception:  # noqa: BLE001
        pass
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
    """Jobs a future server day can take: the jobs/day cap, the $ caps and (making2-1202 C-MK12) the job starter's credit caps,
    as headroom() reads them for an empty day."""
    room = snap.get("room") or {}
    caps = room.get("caps") or {}
    jpd = int(caps.get("jobs_per_day") or 0) or 99
    by = [int(v) for v in (room.get("per_day_usd_jobs"), room.get("per_day_credit_jobs")) if v is not None]
    return max(0, min([jpd] + by))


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
            _wk, _vsrc = _weekly_src(r)   # judge-1203 part 6: the Strategist's volume first
            target = share(_wk, s, e)
            good, badu = in_window(us[r["test_id"]], s, e)
            b["clusters"].append({"test_id": r["test_id"], "profile_id": r["profile_id"], "account": r["account"],
                                  "cluster_id": r["cluster_id"], "cluster": f"{r['cluster_id']} {r.get('cluster') or ''}".strip(),
                                  "target": target, "made": len(good), "failed": len(badu), "held": held, "volume_from": _vsrc,
                                  "fresh_only": r["cluster_id"].upper() in fresh_only,
                                  "done": sum(1 for u in good if u["job"] is None or u["job"]["state"] == "completed"),
                                  **_model_name(r["profile_id"])})
        if cur and ar.get("carry_over", True) and since and next_release(prev) > since:   # carry-1111
            _carry(b, rows, us, prev, cs)
        _fill(b, rows, supply, fresh_only, cur)
        if cur:
            b["slots"] = _slots(b, rows, us, s, e, snap)
        batches.append(b)
    cur = next(b for b in batches if b["current"])
    room = snap.get("room") or {}
    open_n = sum(1 for x in cur["slots"] if x["open"] or x.get("held_by") == "slot_ready")   # ap1128 C1: still to make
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
            if why and cur.get("carried") and cur.get("carried_from") == b["id"]:   # carry-1111
                why += f"; {cur['carried']} carried to the next batch"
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
                 counts_text=" + ".join((f"{c['model_name']} " if c.get("model_name") else "") + f"{c['cluster_id']} {c.get('make', c['target'])}" + (" (held)" if c["held"] else "")
                                        + (f" (incl. {c['fill_in']} for {c['fill_for']})" if c.get("fill_in") else "")
                                        + (f" (incl. {c['carry']} carried)" if c.get("carry") and not c["held"] else "")
                                        for c in b["clusters"]))
    out = {"current": cur, "batches": batches, "as_of": _iso(now), "sop": SOP, "rule": "v247: Mon + Thu 00:00 UTC (07:00 ICT) batches",
           "reserve": reserve, "per_day": per_day}
    snap["_batch_plan"] = out
    return out


def _model_name(profile_id) -> dict:
    """[models-1111 part 13] {"model", "model_name"} of a batch row once there are two or more models (one model = {} so the
    batch is unchanged). An account with no model says so instead of looking like the first model's."""
    try:
        import model_guard as MG
        if not MG.many():
            return {}
        mid = MG.model_of(profile_id)
        return {"model": mid, "model_name": MG.name_of(mid) if mid else "no model"}
    except Exception:  # noqa: BLE001
        return {}


def _carry(b: dict, rows: list, us: dict, ps: datetime, pe: datetime) -> None:
    """carry-1111 (Vincent 2026-11-11, plan "close the Reel factory loop"): the Reels the batch before this one planned and did not
    make are added to this batch, per account x cluster. Only ONE window back and never more than that window's own plan, so a
    bad month cannot pile up. The carried Reels are normal slots: the same daily job cap and money caps spread them (_split).
    A Reel is still counted once: units() puts it in one window, so a carried Reel that gets made lowers what is left, not both."""
    parts = []
    for r, c in zip(rows, b["clusters"]):
        if c["held"]:
            continue
        pt = share(_weekly(r), ps, pe)
        good, _ = in_window(us[r["test_id"]], ps, pe)
        n = min(pt, max(0, pt - len(good)))
        if n:
            c.update(carry=n, own_target=c["target"], target=c["target"] + n)
            parts.append(f"{c['cluster_id']} {n}")
    if parts:
        b["carried"] = sum(c.get("carry", 0) for c in b["clusters"])
        b["carried_from"] = batch_id(ps)
        b["flags"].insert(0, f"{b['carried']} carried over from the {label(ps)} ({', '.join(parts)}): planned there, not made")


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


def remix_note(snap: dict) -> str | None:
    """The R-MIX remix-half pause (state/production_autorelease.json remix_paused), or None when remixes run."""
    rp = _rule(snap).get("remix_paused") or {}
    return str(rp.get("text") or "R-MIX remix half paused") if rp.get("on") else None


def picks_open(snap: dict) -> dict:
    """R-PERSON-PICK: {cluster_id: [source code, ...]} of Reels Vincent or Elle sent that nobody made yet, newest post first. They go before the copy cards."""
    out: dict = {}
    try:
        import production_autorelease as AR
        for cid, c in (snap.get("supply") or {}).items():
            uses = c.get("uses") or {}
            ids = [s for s in c.get("picks") or [] if not int((uses.get(s) or {}).get("use_count") or 0)]
            if ids:
                out[cid] = sorted(ids, key=lambda s: AR.shortcode_time(s) or datetime(2000, 1, 1, tzinfo=UTC), reverse=True)
    except Exception:  # noqa: BLE001
        return {}
    return out


def copy_ready(snap: dict) -> dict:
    """{cluster_id: [ec_id, ...]} that the Producer makes FIRST (Vincent 2026-11-07 "Yes, fix all": 32 C2 cards sat with their
    source on disk and no job while the Producer waited on a remix): direct-copy EC cards of an active Production Test with a
    source file on disk, no finished video and no bridge job that is not failed / cancelled. A hint only: never stops a batch."""
    if "_copy_ready" in snap:
        return snap["_copy_ready"]
    out: dict = {}
    cardmap: dict = {}   # judge-1203 part 6: the cards read once here, for the order below
    try:
        import reel_workspace as RW
        import wake_events as WE
        live = set()
        for j in WE._jobs(0):
            if j.get("state") not in ("failed", "cancelled"):
                live.update(j.get("ec_ids") or [])
        try:
            man = (json.loads(MANIFEST.read_text(encoding="utf-8")) or {}).get("items") or {}
        except (OSError, ValueError):
            man = None
        tests = {r["test_id"]: r["cluster_id"] for r in snap.get("production") or [] if r.get("cluster_id") and r.get("test_id")}
        for c in RW._read().get("cards") or []:
            w = c.get("workspace") or {}
            if w.get("deleted_at") or w.get("archived_at") or c.get("id") in live:
                continue
            if any(v.get("output") for v in c.get("variants") or []) or str(c.get("material_origin") or "").lower() in ("remix", "original"):
                continue
            tids = {t.get("test_id") for t in w.get("test_assignments") or [] if isinstance(t, dict)}
            cid = next((tests[t] for t in sorted(tids, key=str) if t in tests), None)
            if not cid or (c.get("strategy_cluster") and c["strategy_cluster"] != cid):
                continue
            src = [r.get("source_reel_id") for r in c.get("source_references") or [] if isinstance(r, dict) and r.get("source_reel_id")]
            if not src or (man is not None and not any((man.get(x) or {}).get("path") and Path(man[x]["path"]).is_file() for x in src)):
                continue
            try:   # loop-1110 Phase 1.2: a card whose paid steps the server would refuse is not named as ready (core/job_preflight)
                import job_preflight as JP
                _ok, _why, _who = JP.card_ok(c)
                if not _ok:
                    snap.setdefault("_copy_blocked", []).append({"ec": c["id"], "why": _why, "who": _who})
                    continue
            except Exception:  # noqa: BLE001
                pass
            out.setdefault(cid, []).append(c["id"])
            cardmap[c["id"]] = c
    except Exception:  # noqa: BLE001
        out = {}
    try:   # judge-1203 part 6: next fresh sources by predicted virality for her (preflight when scored), else freshness
        import prod_planner as _PP
        out = {k: _PP.rank_ready(v, cardmap) for k, v in out.items()}
    except Exception:  # noqa: BLE001  unreadable = id order, as before
        for v in out.values():
            v.sort()
    snap["_copy_ready"] = out
    return out


def _slots(b: dict, rows: list, us: dict, s: datetime, e: datetime, snap: dict) -> list:
    """The current batch's slots as wake items (the quota shape core/wake_dispatch already tracks). Own slots past the Reels made:
    first the ones a donor already covered (done), then the open ones, last the ones short of fresh sources (held; the donor's
    fill slots make them)."""
    import wake_events as WE
    ar = _rule(snap)
    out = []
    byid = {c["test_id"]: c for c in b["clusters"]}
    ready, taken = (copy_ready(snap) if b.get("current") else {}), {}
    picks, taken_p = (picks_open(snap) if b.get("current") else {}), {}
    sr_on, srv, srs, SR = False, {}, {}, None
    if b.get("current"):
        try:   # ap1128 C1 (core/slot_ready, switch state/slot_ready.json): the server makes each open slot ready before it is offered
            import slot_ready as SR
            sr_on = SR.on()
            if sr_on:
                srv, srs = SR.view(), SR._wake_states()
                claimed = {v.get("ec_id") for v in srv.values() if v.get("ec_id")}
                ready = {k: [x for x in v if x not in claimed] for k, v in ready.items()}
        except Exception:  # noqa: BLE001  never the reason a batch is not built
            sr_on, srv, srs = False, {}, {}
    for r in rows:
        c = byid[r["test_id"]]
        good, badu = in_window(us[r["test_id"]], s, e)
        n_own, made = c["target"], min(len(good), c["target"])
        cov, short, own_open = c.get("covered", 0), c.get("short", 0), c.get("own_open", max(0, c["target"] - made))
        total = n_own + c.get("fill_in", 0)
        cname = f"{r['cluster_id']} {r.get('cluster') or ''}".strip()
        # [coder-1205 Kind 5] Replace any non-done unit in good[:total] with a surplus completed unit from good[total:]
        # so slots match c["done"] without reshuffling already-done slots' refs/keys.
        slot_units = list(good[:total])
        surplus_done = [x for x in good[total:] if x.get("job") is None or x["job"].get("state") == "completed"]
        if surplus_done:
            it_surplus = iter(surplus_done)
            slot_units = [x if (x.get("job") is None or x["job"].get("state") == "completed") else next(it_surplus, x)
                          for x in slot_units]
        for n in range(1, total + 1):
            fill = n > n_own
            u = slot_units[n - 1] if len(slot_units) >= n else None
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
            handled = False
            if sr_on:
                try:
                    handled = SR.apply(it, srv.get(key), srs.get(SR.item_id(key)))
                except Exception:  # noqa: BLE001
                    handled = False
            pk, k3 = picks.get(r["cluster_id"]) or [], taken_p.get(r["cluster_id"], 0)
            if handled:
                pass
            elif it["open"] and not redo and k3 < len(pk):   # R-PERSON-PICK: a Reel Vincent or Elle sent goes before the copy cards
                taken_p[r["cluster_id"]] = k3 + 1
                it["source_suggested"] = pk[k3]
                it["note"] = (f"make source {pk[k3]} first: Vincent or Elle sent it (R-PERSON-PICK)" + (f"; {it['note']}" if it.get("note") else ""))[:200]
            elif it["open"] and not redo:   # 2026-11-07 ("Yes, fix all"): the next ready copy card of this cluster, named on the slot
                k2 = taken.get(r["cluster_id"], 0)
                if k2 < len(ready.get(r["cluster_id"]) or []):
                    taken[r["cluster_id"]] = k2 + 1
                    ec = ready[r["cluster_id"]][k2]
                    it["ec_suggested"] = ec
                    it["note"] = (f"make ready copy card {ec} first (source on disk, no job yet)"
                                  + (f"; {it['note']}" if it.get("note") else ""))[:200]
            if redo and badu[-1].get("bad_job"):
                it.update(redo=True, redo_max=int(ar.get("redo_max_per_slot") or 2),
                          redo_note=f"re-queued: the Reel of job {badu[-1]['bad_job']['job_id']} failed "
                                    f"({WE._bad_why(badu[-1]['bad_job'])}) and did not post")
            out.append(it)
    _milker(b, rows, out)
    return out


def _milker(b: dict, rows: list, items: list) -> None:
    """judge-1203 part 6 (R-MIX, R-WINNER-RECYCLE): 30% of a lane's open slots are winner-milker remixes, only where milking unlocks
    and a winner has room; else they stay fresh copies (said on the lane)."""
    try:
        import prod_planner as _PP
    except Exception:  # noqa: BLE001
        return
    byid = {c["test_id"]: c for c in b["clusters"]}
    for r in rows:
        c = byid.get(r["test_id"]) or {}
        mine = [it for it in items if it.get("test_id") == r["test_id"] and it.get("open") and not it.get("fill_for")
                and not it.get("source_suggested")]
        n = _PP.milker_slots(len(mine))
        if not n:
            continue
        try:
            w = _PP.milker_for(r["profile_id"], c.get("model"))
        except Exception:  # noqa: BLE001
            w = None
        if not w:
            c["milker"] = {"slots": 0, "why": "winner milking locked or no winner with room (R-WINNER-RECYCLE): fresh copies fill them"}
            continue
        for it in mine[-n:]:
            it.pop("ec_suggested", None)
            it.update(slot_kind="milker", milk_winner=w.get("url"),
                      note=f"winner-milker remix of {w.get('url')} (one small change, Trial Reel; R-WINNER-RECYCLE)"[:200])
        c["milker"] = {"slots": n, "winner": w.get("url")}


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
    cr, rx = copy_ready(snap), remix_note(snap)   # 2026-11-07 ("Yes, fix all"): ready copy cards first; remix half paused
    info["copy_first"] = {k: v[:30] for k, v in cr.items() if v}
    info["picks_first"] = {k: v[:30] for k, v in picks_open(snap).items()}   # R-PERSON-PICK
    if snap.get("_copy_blocked"):   # loop-1110 Phase 1.2: cards NOT to start, with the reason and who clears it
        info["not_startable"] = snap["_copy_blocked"][:8]
    if rx:
        info["remix"] = rx
    try:   # mk1127 (Vincent 2026-11-27 "Yes, fix all"): each cluster's work ticket (the HoleOS task_id bridge_draft_job needs)
        import production_autorelease as AR
        tc = snap.setdefault("task_cache", {})
        tids = {c["cluster_id"]: AR.task_for_test(c["test_id"], tc) for c in b["clusters"] if not c["held"] and c.get("test_id")}
        tids = {k: v for k, v in tids.items() if v}
    except Exception:  # noqa: BLE001  the label is extra; the batch wake never depends on it
        tids = {}
    if tids:
        info["task_ids"] = tids
    head = ("Copy cards first: " + "; ".join(f"{k} {len(v)} ready ({', '.join(x.rsplit('-', 1)[-1] for x in v[:4])}..)"
                                             for k, v in info["copy_first"].items()) + ". " if info["copy_first"] else "") + \
        ("Remix paused. " if rx else "")
    if info["picks_first"]:
        head = "Picks first: " + ", ".join(f"{k} {len(v)}" for k, v in info["picks_first"].items()) + ". " + head
    if tids:
        head = "task_id: " + ", ".join(f"{k} {v}" for k, v in tids.items()) + ". " + head
    return {"key": f"pbatch:{b['id']}", "bot": "producer", "event": "production_batch_released", "kind": "batch", "ref": b["id"],
            "account": ", ".join(info["accounts"]), "cluster": " + ".join(f"{k} {v}" for k, v in per.items()),
            "due": datetime.fromisoformat(b["release_at"].replace("Z", "+00:00")).astimezone(ICT).date().isoformat(),
            "label": head + f"{b['label']} ({b['window']}): " + ", ".join(f"{k} {v}" for k, v in per.items())
                     + f"; {b['split_text'] or 'nothing left'}",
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
        "clusters": [{k: c.get(k) for k in ("cluster_id", "account", "target", "made", "held", "make", "fill_in", "fill_for", "short", "covered", "fresh_sources", "model", "model_name", "carry", "own_target", "volume_from", "milker", "profile_id")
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
