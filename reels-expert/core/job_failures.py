"""Why a bridge job failed: quality or tool. A render that came out wrong (QA fail, NSFW flag, the render cap) or a job somebody dropped is
not broken machinery: remakes go back to Review -> Remakes for Elle (core/remake_ok.failed_back). Only tool failures (timeouts, lost connections,
missing deliverables, code errors) belong to the Coder. Used by the System Tracker gen_tools check and the Factory jobs tile, so a Push never
asks the Coder to re-queue a paid render past its cap."""
from __future__ import annotations

import re
import sqlite3

QUEUE = "file:/var/lib/dot-bridge/queue.sqlite?mode=ro"
QUALITY_RE = re.compile(r"\bQA[ -]?fail|flagged nsfw|render cap|R-RENDER-CAP|\bdropped:|\bcancelled:", re.I)


def is_quality(result) -> bool:
    return bool(QUALITY_RE.search(str(result or "")))


def quality_ids(job_ids) -> set:
    """The ids among job_ids whose failure was quality, not a tool. Unreadable queue = none (the old count stands)."""
    ids = [str(j) for j in job_ids or [] if j]
    if not ids:
        return set()
    try:
        db = sqlite3.connect(QUEUE, uri=True, timeout=3)
        try:
            rows = db.execute(f"select job_id, result from jobs where job_id in ({','.join('?' * len(ids))})", ids).fetchall()
        finally:
            db.close()
    except sqlite3.Error:
        return set()
    return {j for j, res in rows if is_quality(res)}


# ---------------------------------------------------------------- outcome ledger (loop-1110, Phase 1.1)
# Vincent 2026-11-10: "if we set okrs i want the team of bots and hole.fm deterministic about reaching the goals". The factory is
# judged by ONE number: Reel jobs completed / Reel jobs ended. Every ended job gets one of these fixed classes, so the
# long tail of reasons can be counted day by day instead of read one by one. Order matters: the first match wins.
OUTCOMES = (
    ("completed", None),
    ("cancelled", None),
    ("dropped: nobody on it", ("not claimed", "no heartbeat", "dropped mid-job")),
    ("waits on a person", ("r-remake-ok", "r-render-cap", "cap card", "awaiting_owner_ok", "owner ok", "review -> remakes")),
    ("waits on the analyst", ("unscored", "analyst has not", "waiting for the analyst")),
    ("provider refused", ("nsfw", "moderation", "safety filter")),
    ("render failed qa", ("qa fail", "qa: fail", "video_master qa", "lip sync", "hair drift", "cuts test")),
    ("tool or server fault", ("frame_path", "audit cannot start", "no first_frame", "bound to job", "write guar", "refused video_path", "stay status=await",
                              "cannot read its list", "server fault")),
    ("network or worker crash", ("remote end closed", "connection", "timed out", "timeout")),
    ("input not usable", ("over the", "not reachable", "no ready outfit", "unavailable to the burner", "source reel", "deliverables_missing")),
)


def outcome(state, result) -> str:
    """The fixed class of one ended job. Unknown text = "other" (a new kind: worth a look, then a new line above)."""
    st = str(state or "")
    if st in ("completed", "cancelled"):
        return st
    t = str(result or "").lower()
    for name, words in OUTCOMES[2:]:
        if any(w in t for w in words):
            return name
    return "other"


# funnel-1111 (Vincent 2026-11-11, plan "close the Reel factory loop"): the factory's own feedback line. The share that passes each
# step, so the tightest step is found by the system every day (Imperium: yield is limited by the worst step).
FUNNEL_DAYS = 7
FUNNEL_MIN = 5       # a step with fewer Reels going in is not judged (too few to call)
# funnel-split-1118 (Vincent 2026-11-18 "lets do 30 ... we have to catch things early", after a 36-day replay): Made has the volume
# for the mentor's 30-Reel sample, so it is judged on its last 30 Reels (window 7 -> 21 days). Review and Posting see 5-18 Reels a
# week: a 30 bar would never judge them, so they keep 5 and say "early read" under 30.
MADE_MIN = 30
MADE_MAX_DAYS = 21
SOLID_N = 30
STEPS = (("started", "finished", "started -> finished (the Producer and the render)"),
         ("decided", "approved", "decided -> approved (Review)"),   # revrate-1113: of the Reels a person reviewed, not of all finished
         ("postable", "posted", "approved -> posted (posting)"))   # funnel-split-1118: cancelled re-drafts left out


def funnel_counts(jobs: list, reviewed: list, posts: list, now: float, days: int = FUNNEL_DAYS) -> dict:
    """Pure. jobs = [(reel key, state, created_at, result)], reviewed = [{decision, at}], posts = [{status, at, ec_id, content_type}].
    Counts of the last `days`: Reels a job was started for, the ones with a finished job, Reels approved in Review, Reels posted."""
    from datetime import datetime
    t0 = now - days * 86400

    def ts(v):
        try:
            return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
        except (TypeError, ValueError):
            return 0.0
    by: dict = {}
    for key, st, made, res in jobs:
        if float(made or 0) > t0:
            by.setdefault(key, []).append((st, res))
    started = len(by)
    finished = sum(1 for js in by.values() if any(st == "completed" for st, _ in js))
    lost: dict = {}
    for js in by.values():
        if not any(st == "completed" for st, _ in js) and js[-1][0] in ("failed", "cancelled", "blocked"):
            k = outcome(*js[-1])
            lost[k] = lost.get(k, 0) + 1
    approved = sum(1 for r in reviewed if isinstance(r, dict) and r.get("decision") == "approved" and ts(r.get("at")) > t0)
    # funnel-1111b: only Reels that went through Review (approved at any time), so bonus reposts and qualification bank Reels
    # are not mixed into the factory's number
    ok_keys = {(r.get("ec_id"), r.get("rv_id")) for r in reviewed if isinstance(r, dict) and r.get("decision") == "approved"}
    posted = len({(p.get("ec_id"), p.get("rv_id")) for p in posts if isinstance(p, dict) and p.get("ec_id")
                  and (p.get("ec_id"), p.get("rv_id")) in ok_keys and p.get("kind") != "bonus"
                  and str(p.get("content_type") or "reel") == "reel" and p.get("status") in ("scheduled", "sent", "uploading", "published")
                  and ts(p.get("at")) > t0})
    # unposted-1112: one Reel, two names: a post row filed under another EC id still counts when Review says it posted
    posted += len({(r.get("ec_id"), r.get("rv_id")) for r in reviewed if isinstance(r, dict) and r.get("decision") == "approved"
                   and str(r.get("status") or "").startswith("Posted") and ts(r.get("at")) > t0}
                  - {(p.get("ec_id"), p.get("rv_id")) for p in posts if isinstance(p, dict)
                     and p.get("status") in ("scheduled", "sent", "uploading", "published")})
    decided = sum(1 for r in reviewed if isinstance(r, dict) and r.get("decision") and ts(r.get("at")) > t0)   # revrate-1113
    # funnel-split-1118: an approved Reel whose latest post row was CANCELLED on purpose (a re-approved old draft) never posts, so
    # it is not Posting's input. A FAILED row stays in: that is a real posting problem.
    last_post: dict = {}
    for p in posts:
        if isinstance(p, dict) and p.get("ec_id"):
            k = (p.get("ec_id"), p.get("rv_id"))
            if k not in last_post or ts(p.get("at")) >= ts(last_post[k].get("at")):
                last_post[k] = p
    postable = sum(1 for r in reviewed if isinstance(r, dict) and r.get("decision") == "approved" and ts(r.get("at")) > t0
                   and (last_post.get((r.get("ec_id"), r.get("rv_id"))) or {}).get("status") != "cancelled")
    n = {"started": started, "finished": finished, "decided": decided, "approved": approved, "posted": posted,
         "postable": postable, "waiting_review": max(0, finished - decided)}
    # funnel-split-1118: Made on its last 30 Reels (the window widens from `days` up to MADE_MAX_DAYS)
    made_n = made_ok = made_days = None
    for w in range(days, max(days, MADE_MAX_DAYS) + 1):
        tw = now - w * 86400
        keys: dict = {}
        for key, st, made, res in jobs:
            if float(made or 0) > tw:
                keys.setdefault(key, []).append(st)
        if len(keys) >= MADE_MIN:
            made_n, made_ok, made_days = len(keys), sum(1 for s in keys.values() if "completed" in s), w
            break
    rates, tight = {}, None
    for a, b, label in STEPS:
        if a == "started":
            if made_n:
                rates[label] = min(100, round(100 * made_ok / made_n))
        elif n[a] >= FUNNEL_MIN and n[a] > 0:
            rates[label] = min(100, round(100 * n[b] / n[a]))
        if label in rates and (tight is None or rates[label] < rates[tight]):
            tight = label
    early = {k: n[a] for k, a in (("review", "decided"), ("posted", "postable")) if FUNNEL_MIN <= n[a] < SOLID_N}
    return {"days": days, **n, "rates": rates, "tightest": tight, "tightest_pct": rates.get(tight) if tight else None,
            "made_n": made_n, "made_days": made_days, "early": early,
            "lost": dict(sorted(lost.items(), key=lambda x: -x[1]))}


def funnel_line(f: dict) -> dict | None:
    """The one line a person reads. None when nothing was started."""
    if not f or not f.get("started"):
        return None
    top = next(iter(f.get("lost") or {}), None)
    return {"title": f"Reel factory, {f['days']} days: {f['started']} started, {f['finished']} finished, {f['approved']} approved, {f['posted']} posted",
            "detail": (f"Tightest step: {f['tightest']}, {f['tightest_pct']}% pass." if f.get("tightest") else "Too few Reels to name the tightest step.")
                      + (f" Most Reels were lost to: {top} ({f['lost'][top]})." if top else "")}


def funnel(queue: str | None = None, now: float | None = None) -> dict:
    """The live numbers (read-only). Any part that cannot be read = {} (no line, never a made-up number)."""
    import time
    now = now or time.time()
    try:
        jobs, reviewed, posts = _funnel_rows(queue, now)
        return funnel_counts([j[:4] for j in jobs], reviewed, posts, now)
    except Exception:  # noqa: BLE001
        return {}


def _funnel_rows(queue: str | None, now: float) -> tuple:
    """ONE read for funnel() and funnel_by_model(): (jobs [(reel key, state, created_at, result, payload)], reviewed, posts)."""
    import json
    db = sqlite3.connect(queue or QUEUE, uri=True, timeout=5)
    try:
        rows = db.execute("select job_id, state, created_at, payload, substr(coalesce(result,''),1,900) from jobs where created_at > ?"
                          " and job_id not like '%-img-%'", (now - max(FUNNEL_DAYS, MADE_MAX_DAYS) * 86400,)).fetchall()
    finally:
        db.close()
    jobs = []
    for jid, st, made, payload, res in rows:
        try:
            pl = json.loads(payload) or {}
        except (TypeError, ValueError):
            pl = {}
        rc = (pl.get("reel_cards") if isinstance(pl, dict) else None) or []
        r0 = rc[0] if isinstance(rc, list) and rc else None
        key = str((r0.get("rv_id") or r0.get("ec_id") or r0.get("id")) if isinstance(r0, dict) else r0) if r0 else jid
        jobs.append((key, st, made, res, pl if isinstance(pl, dict) else {}))
    import reel_post as RP
    import review_queue as RQ
    rv = RQ.build().get("reviewed") or {}
    reviewed = [x for k in ("stage_a", "production") for x in (rv.get(k) or [])] if isinstance(rv, dict) else []
    return jobs, reviewed, RP._read()["posts"]


def split_by_model(jobs: list, reviewed: list, posts: list, w: dict, now: float) -> dict:
    """birdseye-models-1111 (Vincent 2026-11-11: one bird's-eye picture per model). Pure. The same count as funnel(), per model.
    Every Reel lands in exactly ONE model, so the models add up to the total:
      a job = core/models.of_job (its own model, its Test's, its account's; unknown = the first model, as everywhere);
      all jobs of one Reel follow that Reel's first job; a Review row follows its Reel, else its account;
      a post follows its Review row (so approved -> posted is counted inside one model), else its account."""
    ids = [m["id"] for m in w.get("models") or []]
    first = w.get("first") if w.get("first") in ids else (ids[0] if ids else None)
    if not first:
        return {}

    def ok(m):
        return m if m in ids else first

    def acct(v):
        try:
            return ok(w["of_account"](str(v))) if v else first
        except Exception:  # noqa: BLE001
            return first
    reel: dict = {}
    js = {i: [] for i in ids}
    for key, st, made, res, pl in jobs:
        if key not in reel:
            try:
                reel[key] = ok(w["of_job"](pl))
            except Exception:  # noqa: BLE001
                reel[key] = first
        js[reel[key]].append((key, st, made, res))
    rs, rv_of = {i: [] for i in ids}, {}
    for r in reviewed:
        if not isinstance(r, dict):
            continue
        m = next((reel[str(k)] for k in (r.get("rv_id"), r.get("ec_id")) if k and str(k) in reel), None) or acct(r.get("account"))
        rv_of.setdefault((r.get("ec_id"), r.get("rv_id")), m)
        rs[rv_of[(r.get("ec_id"), r.get("rv_id"))]].append(r)
    ps = {i: [] for i in ids}
    for p in posts:
        if not isinstance(p, dict):
            continue
        ps[rv_of.get((p.get("ec_id"), p.get("rv_id"))) or acct(p.get("profile_id"))].append(p)
    return {i: funnel_counts(js[i], rs[i], ps[i], now) for i in ids}


def funnel_by_model(w: dict, queue: str | None = None, now: float | None = None) -> dict:
    """The live per-model numbers (read-only). {} when a part cannot be read."""
    import time
    now = now or time.time()
    try:
        jobs, reviewed, posts = _funnel_rows(queue, now)
        return split_by_model(jobs, reviewed, posts, w, now)
    except Exception:  # noqa: BLE001
        return {}


def ledger(hours: float = 48, queue: str | None = None) -> dict:
    """Reel jobs (not image jobs) that ENDED in the last `hours`: counts per class + the yield. Unreadable queue = {} (no number)."""
    import time
    try:
        db = sqlite3.connect(queue or QUEUE, uri=True, timeout=5)
        try:
            rows = db.execute("select job_id, state, substr(coalesce(result,''),1,900) from jobs where updated_at > ? and job_id not like '%-img-%'"
                              " and state in ('completed','failed','cancelled','blocked')", (time.time() - hours * 3600,)).fetchall()
        finally:
            db.close()
    except Exception:  # noqa: BLE001
        return {}
    counts: dict = {}
    for _j, st, res in rows:
        k = outcome(st, res)
        counts[k] = counts.get(k, 0) + 1
    ended = len(rows)
    return {"hours": hours, "ended": ended, "completed": counts.get("completed", 0),
            "yield_pct": round(100 * counts.get("completed", 0) / ended) if ended else None, "by_class": dict(sorted(counts.items(), key=lambda x: -x[1]))}
