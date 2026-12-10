"""watchdog (ap1129 W, Nov 29, 2026): no station of the machine goes silent without the owner being told the same day.

Why (measured Nov 28): the carousel publisher posted nothing for three weeks (6 tests waiting since Nov 10) and nothing raised it;
the Insights phone went offline and nothing raised it; Reels carried another Reel's video and nobody was told why they were held.

READ-ONLY over the machine's own records (state files, the bridge queue read-only, `systemctl show`). It never writes another
module's fact; its only file is state/watchdog.json (its last result, written by the doctor's run when not dry).

    STATIONS / TIMERS     the one config: every station of both lines, expected output, max silent time, source of its count.
                          Each number is labelled TARGET (a rule, a setting or an existing doctor limit) or GUESS (Claude's pick).
    compute(raw, now)     pure: every record handed in (tests use fixtures) -> stations, integrity, trace, causes
    load_raw(now)         reads the live records (a missing or unreadable record is None = "unknown", never zero, never fine)
    run(now, dry)         compute(load_raw()) and, when not dry, store it in state/watchdog.json
    doctor_causes(now, dry)  the causes the doctor adds to its run (core/doctor.py watch_causes): its existing path does the rest
                          (owner "code" = one Fix-with-Claude card a day on Vincent's list + his HUD text; once-a-day keys in
                          state/doctor_sent.json; a cause that is gone is cleared by itself)
    status(fresh=False)   plain data for line_live (later): the stored result, or a fresh compute when none is stored

Speaks ONLY through the doctor's causes (station "watch": core/line_live.STATION_OF maps it to no station, so the Bird's-eye line
does not change). More than GROUP_OVER alarms at once -> ONE summary cause (its sample holds one line per alarm).
What people read (label, fix, sample) carries no money and no positioning numbers (Elle reads the same Doctor picture) and no
internal codes: ids live in refs only. Status words: ok, low (under the expected count, inside the limit: no alarm), idle (nothing
to do: no alarm), off (off by switch: no alarm), unknown (one grouped alarm), silent (alarm).
UNPINNED. Spec: brief ap1129 W."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))
STATE = Path(os.environ.get("WATCHDOG_STATE_DIR") or ROOT / "state")
OUT = STATE / "watchdog.json"
BRIDGE_DB = Path(os.environ.get("WATCHDOG_BRIDGE_DB") or "/var/lib/dot-bridge/queue.sqlite")
MEDIA = ROOT / "uploads" / "reel-workspace"   # core/reel_workspace.MEDIA

GROUP_OVER = 5        # brief: more than 5 alarms at once -> one summary alarm
TRACE_DAYS = 3        # GUESS: the end-to-end trace window
REEL_STAGES = ("production", "stage_a", "usr_repair")   # the Reel path (qualification bank copies may share a file by rule)
VIDEO = re.compile(r"\.(mp4|mov|webm|m4v)$", re.I)
MEDIA_NAME = re.compile(r"/api/reel-workspace/media/([A-Za-z0-9]+\.[A-Za-z0-9]+)")

# ------------------------------------------------------------------------------------------------------------- the config
# per_day: expected output per day (None = "at least one inside max_silent_h"); max_silent_h: past this with no output = alarm.
STATIONS = [
    {"key": "creator_feed", "name": "Creator feed", "line": "Reels", "verb": "found", "per_day": None, "per_day_label": None,
     "max_silent_h": 48, "limit_label": "GUESS", "switch": "upstream switch creator_feed",
     "source": "state/creator_feed.json candidates first_seen + adds at", "fix": "check the creator feed run and its seeds"},
    {"key": "sources_added", "name": "Sources added", "line": "Reels", "verb": "added", "per_day": 1, "per_day_label": "GUESS",
     "max_silent_h": 48, "limit_label": "GUESS", "source": "state/sourcing.json reels first_seen_at",
     "fix": "check the source scraper and the creator list"},
    {"key": "cards_made", "name": "Cards made", "line": "Reels", "verb": "made", "per_day": 1, "per_day_label": "GUESS",
     "max_silent_h": 48, "limit_label": "GUESS", "source": "state/episode_cards.json cards workspace.created_at",
     "fix": "check why the Strategist makes no new cards"},
    {"key": "reels_started", "name": "Reels started", "line": "Reels", "verb": "started", "per_day": 1, "per_day_label": "GUESS",
     "max_silent_h": 48, "limit_label": "GUESS", "source": "bridge queue jobs (workstream production) created_at",
     "fix": "check why no production job starts"},
    {"key": "reels_finished", "name": "Reels finished", "line": "Reels", "verb": "finished", "per_day": 1, "per_day_label": "GUESS",
     "max_silent_h": 48, "limit_label": "GUESS", "source": "state/episode_cards.json variants completed_at (with an output)",
     "fix": "check the open production jobs"},
    {"key": "reels_attached_real", "name": "Reels attached with a real video", "line": "Reels", "verb": "attached", "per_day": 1,
     "per_day_label": "GUESS", "max_silent_h": 48, "limit_label": "GUESS",
     "source": "state/episode_cards.json variants completed_at whose output is a video file (a local file that exists, or a video link)",
     "fix": "check the attach step: finished jobs must land a video file on their own card"},
    {"key": "review_decisions", "name": "Review decisions", "line": "Reels", "verb": "decided", "per_day": None, "per_day_label": None,
     "max_silent_h": 48, "limit_label": "GUESS", "source": "state/review_queue.json items approved/rejected at; demand = finished "
     "Reels marked needs_review in 14 days with no decision", "fix": "Review the waiting Reels or let the machine check pass them"},
    {"key": "checks_cleared", "name": "Checks cleared", "line": "Reels", "verb": "cleared the checks", "per_day": None,
     "per_day_label": None, "max_silent_h": 48, "limit_label": "GUESS",
     "source": "state/reel_posts.json rows queued by autopost (at); demand = state/autopost.json waiting list",
     "fix": "clear the top hold reason"},
    {"key": "reels_posted", "name": "Reels posted", "line": "Reels", "verb": "posted", "per_day": 4, "per_day_label": "TARGET",
     "per_day_note": "4 per posting account per day (rule table, owner D4)", "max_silent_h": 30, "limit_label": "TARGET",
     "limit_note": "the doctor's content loop limit", "switch": "autopost on",
     "source": "state/reel_posts.json published rows (no bonus reposts) published_at", "fix": "post today's Reels; clear the top hold"},
    {"key": "carousels_posted", "name": "Carousels", "line": "Carousels and Stories", "verb": "posted", "per_day": None,
     "per_day_label": None, "max_silent_h": 72, "limit_label": "GUESS", "switch": "carousel publisher enabled",
     "source": "state/carousel_posts.json published rows published_at; demand = open carousel tests (state/carousel_flow.json lanes) "
     "with no published post", "fix": "find why the carousel publisher queues nothing for the waiting tests"},
    {"key": "stories_posted", "name": "Stories", "line": "Carousels and Stories", "verb": "posted", "per_day": 3, "per_day_label": "TARGET",
     "per_day_note": "the Story runway setting (state/story_images.json runway.per_day)", "max_silent_h": 30, "limit_label": "GUESS",
     "switch": "Stories hold (state/stories_hold.json)", "source": "state/repost_pipeline.json stories published at",
     "fix": "check the Story posting run"},
    {"key": "phone_readings", "name": "Phone readings", "line": "Numbers", "verb": "received", "per_day": None, "per_day_label": None,
     "max_silent_h": 30, "limit_label": "TARGET", "limit_note": "the doctor's positioning loop limit",
     "source": "state/pixel_reader_ingest.json users last_read + state/insights_reader.json reads with a US share or profile visits",
     "fix": "bring the Insights phone back online, or send Rosie the screenshots"},
    {"key": "stacked_money_read", "name": "Stacked money read", "line": "Numbers", "verb": "read", "per_day": None, "per_day_label": None,
     "max_silent_h": 12, "limit_label": "TARGET", "limit_note": "the doctor's money loop limit", "source": "state/stacked_net.json at",
     "fix": "check the Stacked read (stacked_net run and the sale feed)"},
    {"key": "hourly_judge", "name": "Hourly judge run", "line": "Numbers", "verb": "run", "per_day": 24, "per_day_label": "TARGET",
     "per_day_note": "hourly", "max_silent_h": 3, "limit_label": "GUESS", "source": "state/auto_verdict.json runs[].at + last_run.at",
     "fix": "check the judge run (autoloop)"},
]

# (unit, plain name, schedule as read from its timer file, max hours since its last run, label of the max)
TIMERS = [
    ("reels-autoloop", "the hourly machine loop", "hourly at :35", 2.5, "GUESS"),
    ("reels-autopost", "the Reel post picker", "every 15 min", 1, "GUESS"),
    ("reels-reel-post", "the Reel post sender", "every minute", 0.5, "GUESS"),
    ("reels-carousel-post", "the carousel publisher", "every minute", 0.5, "GUESS"),
    ("reels-carousel-flow", "the carousel test planner", "hourly at :20", 2.5, "GUESS"),
    # story-zernio-run retired Dec 3 2026 (Vincent: Stories post by phone only, never Zernio); timer disabled on purpose
    ("reels-wakes", "the bot wake sender", "every minute", 0.5, "GUESS"),
    ("reels-handoff-rescue", "the hand-off rescue", "every 30 min", 1.5, "GUESS"),
    ("reels-source-pack", "the source pack builder", "5 min after each run", 1, "GUESS"),
    ("reels-sourcing", "the source scraper", "5 to 10 min after each run", 1, "GUESS"),
    ("reels-source-video-fit", "the source judge", "10 min after each run", 1, "GUESS"),
    ("reels-tests-board", "the tests board", "20 min after each run", 1.5, "GUESS"),
    ("reels-zernio-reads", "the post numbers reader", "at :20 and :50", 1.5, "GUESS"),
    ("reels-stacked-net", "the Stacked money read", "hourly at :12", 2.5, "GUESS"),
    ("reels-stacked-month", "the Stacked month read", "hourly at :30", 2.5, "GUESS"),
    ("reels-sale-feed", "the sale feed", "every 5 min", 0.5, "GUESS"),
    ("reels-sensors-watch", "the sensors watch", "every 15 min", 1, "GUESS"),
    ("reels-stuck-watch", "the stuck watch", "hourly", 2.5, "GUESS"),
    ("reels-auto-tests", "the test maker", "hourly at :20", 2.5, "GUESS"),
    ("reels-auto-triage", "the triage run", "hourly at :40", 2.5, "GUESS"),
    ("reels-fingerprints", "the nightly market run", "nightly 20:30 UTC", 30, "GUESS"),
    ("holefm-backup-nightly", "the nightly backup", "nightly 03:15", 30, "GUESS"),
]
TIMER_FIX = "check the timer and its last run's log"
FAILED = ("exit-code", "signal", "timeout", "core-dump", "watchdog", "start-limit-hit", "resources", "failed")


# lights2-1201: "the timer fired" is not "ok". A reads service is ok only when its own record says its last run read something
# with no error: the Zernio reads service exits "success" on every 402, and the sale feed's unit ignores its own exit code.
# unit -> fn(raw, now, max_h) -> (True | False | None, plain words); None = its record cannot be read (unknown, never fine)
def o_zernio(raw, now, max_h):
    r = raw.get("zernio_run")
    if not isinstance(r, dict):
        return None, "its last run left no result on record"
    h = _hours(now, P(r.get("at")))
    if h is None or h > max_h:
        return False, f"its last recorded result is {age_text(h)} old"
    n = int(r.get("reels_rows") or 0)
    if r.get("errors"):
        what = "read nothing" if not n else f"read {n} Reels but failed on {len(r['errors'])} account(s)"
        return False, f"its last run {what}: {r.get('why') or 'errors'}"
    if not n:
        return False, "its last run read no Reels"
    return True, f"read {n} Reels"


def o_sale_feed(raw, now, max_h):
    r = raw.get("sale_feed_health")
    if not isinstance(r, dict):
        return None, "its health record cannot be read"
    h = _hours(now, P(r.get("read_at")))
    if r.get("ok") is False:
        return False, f"its last read failed ({str(r.get('error') or 'no reason given')[:80]}); last good read {age_text(h)} ago"
    if h is None or h > max_h:
        return False, f"its last good read is {age_text(h)} old"
    return True, "read Stacked"


TIMER_OUTPUT = {"reels-zernio-reads": o_zernio, "reels-sale-feed": o_sale_feed}

STAGE_WORD = {"source": "the source", "card": "the card", "made": "making", "reviewed": "review", "checked": "the checks", "posted": "posting"}


# ------------------------------------------------------------------------------------------------------------- helpers
def _d(x) -> dict:
    return x if isinstance(x, dict) else {}


def _l(x) -> list:
    return x if isinstance(x, list) else []


def P(s) -> datetime | None:
    if s in (None, "", "None"):
        return None
    if isinstance(s, datetime):
        return s if s.tzinfo else s.replace(tzinfo=timezone.utc)
    if isinstance(s, (int, float)):
        try:
            return datetime.fromtimestamp(float(s), timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    t = str(s).strip()
    try:
        d = datetime.fromisoformat(t.replace("Z", "+00:00"))
    except ValueError:
        m = re.match(r"(\d{4}-\d\d-\d\d)[ T](\d\d:\d\d(?::\d\d)?)\s*UTC$", t)
        if not m:
            return None
        try:
            d = datetime.fromisoformat(f"{m.group(1)}T{m.group(2)}+00:00")
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _hours(now: datetime, t: datetime | None) -> float | None:
    return round((now - t).total_seconds() / 3600, 1) if t else None


def age_text(h) -> str:
    if h is None:
        return "an unknown time"
    if h < 1:
        return f"{max(1, round(h * 60))} min"
    if h < 48:
        return f"{round(h)} hour" + ("" if round(h) == 1 else "s")
    return f"{round(h / 24)} days"


def _many(n: int, one: str, more: str) -> str:
    return f"{n} {one if n == 1 else more}"


def _media_name(url) -> str | None:
    m = MEDIA_NAME.search(str(url or ""))
    return m.group(1) if m else None


def _out_key(url) -> str:
    """One file, whatever host serves it: the media name, else the link without host or query."""
    u = str(url or "").split("?", 1)[0]
    return _media_name(u) or re.sub(r"^https?://[^/]+", "", u)


def is_video(url, media: dict | None = None) -> bool:
    """A video file: a local media file (that exists, when the file list is known) or a link to a file ending in a video type.
    A link to a bridge job page (…/bridge/jobs/…) is not a file."""
    u = str(url or "").split("?", 1)[0]
    if not u or "/bridge/jobs/" in u:
        return False
    name = _media_name(u)
    if name:
        return bool(VIDEO.search(name)) and (media is None or name in media)
    return bool(VIDEO.search(u))


def _variants(cards) -> list:
    """[(card, variant)] for every card variant."""
    return [(c, v) for c in _l(cards) if isinstance(c, dict) for v in _l(c.get("variants")) if isinstance(v, dict)]


def _factory_posts(rp) -> list:
    return [p for p in _l(_d(rp).get("posts")) if isinstance(p, dict) and p.get("actor") != "repost_pipeline" and p.get("kind") != "bonus"]


# ------------------------------------------------------------------------------------------------------------- readers
# Each returns {"events": [datetime] | None (None = unknown), "switch": False when off, "demand": (n, text, oldest) | None,
#               "likely": str | None, "why_unknown": str, "per_day": override}
def r_creator_feed(raw, now):
    sw = raw.get("creator_switch")
    if sw is False:
        return {"switch": False}
    doc = raw.get("creator_feed")
    if sw is None or not isinstance(doc, dict):
        return {"events": None, "why_unknown": "its switch or its record cannot be read"}
    ev = [P(c.get("first_seen")) for c in _d(doc.get("candidates")).values() if isinstance(c, dict)]
    ev += [P(a.get("at")) for a in _l(doc.get("adds")) if isinstance(a, dict)]
    return {"events": [t for t in ev if t]}


def r_sources(raw, now):
    doc = raw.get("sourcing")
    if not isinstance(doc, dict) or not isinstance(doc.get("reels"), dict):
        return {"events": None, "why_unknown": "the source list cannot be read"}
    return {"events": [t for t in (P(r.get("first_seen_at")) for r in doc["reels"].values() if isinstance(r, dict)) if t]}


def r_cards(raw, now):
    cards = raw.get("cards")
    if not isinstance(cards, list):
        return {"events": None, "why_unknown": "the card file cannot be read"}
    return {"events": [t for t in (P(_d(c.get("workspace")).get("created_at")) for c in cards if isinstance(c, dict)) if t]}


def _open_jobs(raw) -> list:
    return [j for j in _l(raw.get("jobs")) if isinstance(j, dict) and j.get("workstream") == "production" and not j.get("archived")
            and j.get("state") not in ("completed", "cancelled", "failed")]


def r_started(raw, now):
    jobs = raw.get("jobs")
    if not isinstance(jobs, list):
        return {"events": None, "why_unknown": "the job queue cannot be read"}
    ev = [P(j.get("created")) for j in jobs if isinstance(j, dict) and j.get("workstream") == "production"]
    op = _open_jobs(raw)
    blocked = sum(1 for j in op if j.get("state") == "blocked")
    return {"events": [t for t in ev if t],
            "likely": (f"{_many(len(op), 'job is', 'jobs are')} still open ({blocked} blocked)" if op else "no job is open")}


def r_finished(raw, now):
    cards = raw.get("cards")
    if not isinstance(cards, list):
        return {"events": None, "why_unknown": "the card file cannot be read"}
    ev = [P(v.get("completed_at")) for _c, v in _variants(cards) if v.get("output")]
    op = _open_jobs(raw) if isinstance(raw.get("jobs"), list) else None
    return {"events": [t for t in ev if t],
            "likely": None if op is None else (f"{_many(len(op), 'production job is', 'production jobs are')} open and none finished"
                                               if op else "no production job is open")}


def r_attached(raw, now):
    cards = raw.get("cards")
    if not isinstance(cards, list):
        return {"events": None, "why_unknown": "the card file cannot be read"}
    media = raw.get("media")
    ev, bad = [], 0
    for _c, v in _variants(cards):
        t = P(v.get("completed_at"))
        if not (t and v.get("output")):
            continue
        if is_video(v.get("output"), media):
            ev.append(t)
        elif t >= now - timedelta(days=14):
            bad += 1
    return {"events": ev, "likely": (f"{_many(bad, 'finished Reel', 'finished Reels')} in 14 days carry a link that is not a video file"
                                     if bad else None)}


def r_review(raw, now):
    rq = raw.get("review_queue")
    cards = raw.get("cards")
    if not isinstance(rq, dict) or not isinstance(cards, list):
        return {"events": None, "why_unknown": "the Review list or the card file cannot be read"}
    items = _d(rq.get("items"))
    ev = [P(i.get("at")) for i in items.values() if isinstance(i, dict) and i.get("state") in ("approved", "rejected")]
    wait = [(v, P(v.get("completed_at"))) for _c, v in _variants(cards) if v.get("qa_status") == "needs_review"
            and (P(v.get("completed_at")) or now - timedelta(days=99)) >= now - timedelta(days=14)
            and _d(items.get(v.get("id"))).get("state") not in ("approved", "rejected")]
    oldest = min([t for _v, t in wait if t], default=None)
    return {"events": [t for t in ev if t], "demand": (len(wait), _many(len(wait), "Reel waits", "Reels wait") + " for a look", oldest)}


def _holds(raw) -> list:
    return [w for w in _l(_d(_d(raw.get("autopost")).get("last")).get("waiting")) if isinstance(w, dict)]


def _top_reason(holds) -> str | None:
    c = Counter(str(w.get("reason") or "no recorded reason") for w in holds)
    return c.most_common(1)[0][0] if c else None


def r_checks(raw, now):
    rp = raw.get("reel_posts")
    if not isinstance(rp, dict) or not isinstance(raw.get("autopost"), dict):
        return {"events": None, "why_unknown": "the post list or the autopost record cannot be read"}
    ev = [P(p.get("at")) for p in _factory_posts(rp) if p.get("actor") == "autopost"]
    holds = _holds(raw)
    oldest = min([t for t in (P(w.get("since")) for w in holds) if t], default=None)
    top = _top_reason(holds)
    return {"events": [t for t in ev if t], "demand": (len(holds), _many(len(holds), "Reel is", "Reels are") + " held before posting", oldest),
            "likely": f"most holds: {top}" if top else None}


def r_posted(raw, now):
    rp, ap = raw.get("reel_posts"), raw.get("autopost")
    if not isinstance(rp, dict) or not isinstance(ap, dict):
        return {"events": None, "why_unknown": "the post list or the autopost record cannot be read"}
    if _d(ap.get("last")).get("on") is False:
        return {"switch": False}
    pub = [p for p in _factory_posts(rp) if p.get("status") == "published"]
    accounts = {p.get("profile_id") for p in pub if (P(p.get("published_at")) or now - timedelta(days=99)) >= now - timedelta(days=14)
                and p.get("profile_id")}
    holds = _holds(raw)
    queued = [p for p in _factory_posts(rp) if p.get("status") == "queued"]
    top = _top_reason(holds)
    bits = []
    if holds:
        bits.append(_many(len(holds), "Reel is", "Reels are") + " held" + (f" (most: {top})" if top else ""))
    if queued:
        bits.append(_many(len(queued), "post is", "posts are") + " queued")
    return {"events": [t for t in (P(p.get("published_at")) for p in pub) if t], "per_day": 4 * max(1, len(accounts)),
            "likely": "; ".join(bits) or "nothing is queued or held"}


def r_carousels(raw, now):
    cp, cf = raw.get("carousel_posts"), raw.get("carousel_flow")
    if not isinstance(cp, dict) or not isinstance(cf, dict):
        return {"events": None, "why_unknown": "the carousel post list or the carousel test record cannot be read"}
    if _d(cp.get("config")).get("enabled") is False:
        return {"switch": False}
    posts = [p for p in _l(cp.get("posts")) if isinstance(p, dict)]
    pub = [p for p in posts if p.get("status") == "published"]
    done = {p.get("test_id") for p in pub}
    tests = []
    for acc in _d(cf.get("lanes")).values():
        for ln in _l(_d(acc).get("lanes")):
            if isinstance(ln, dict) and ln.get("test_id") and ln["test_id"] not in done and ln["test_id"] not in tests:
                tests.append(ln["test_id"])
    made = {c.get("test_id"): P(c.get("at")) for c in _l(cf.get("created")) if isinstance(c, dict)}
    oldest = min([made[t] for t in tests if made.get(t)], default=None)
    if not posts:
        likely = "the publisher is on but has posted nothing"
    else:
        fails = [p for p in posts if p.get("status") == "failed"]
        likely = (f"the publisher is on; {_many(len(fails), 'try', 'tries')} failed" if fails else "the publisher is on; nothing new was queued")
    return {"events": [t for t in (P(p.get("published_at")) for p in pub) if t],
            "demand": (len(tests), _many(len(tests), "test", "tests") + " waiting", oldest), "likely": likely}


def r_stories(raw, now):
    rp = raw.get("repost_pipeline")
    if _d(raw.get("stories_hold")).get("on") is True:
        return {"switch": False}
    if not isinstance(rp, dict):
        return {"events": None, "why_unknown": "the Story post record cannot be read"}
    st = [s for s in _d(rp.get("stories")).values() if isinstance(s, dict)]
    ev = [min(t, now) for t in (P(s.get("at")) for s in st if s.get("status") == "published") if t]
    q = sum(1 for s in st if s.get("status") == "queued")
    per = _d(_d(raw.get("story_images")).get("runway")).get("per_day")
    return {"events": ev, "per_day": per if isinstance(per, (int, float)) else None,
            "likely": f"{_many(q, 'Story is', 'Stories are')} queued" if q else "no Story is queued"}


STOP_WORDS = {"exit_country_unknown": "the phone's connection country could not be read"}


def r_phone(raw, now):
    ing, ins = raw.get("pixel_ingest"), raw.get("insights")
    if not isinstance(ing, dict) and not isinstance(ins, dict):
        return {"events": None, "why_unknown": "neither the phone record nor the Insights record can be read"}
    ev = [P(u.get("last_read")) for u in _l(_d(ing).get("users")) if isinstance(u, dict)]
    ev += [P(a.get("at")) for a in _d(_d(ins).get("accounts")).values() if isinstance(a, dict) and a.get("us_pct_est") is not None]
    ev += [P(t.get("at")) for t in _d(_d(ins).get("tests")).values() if isinstance(t, dict) and t.get("profile_visits_phone") is not None]
    bits = []
    pw = _d(raw.get("phone_watch"))
    if pw.get("offline"):
        bits.append(f"the Insights phone is offline (last seen {age_text(_hours(now, P(pw.get('seen_at'))))} ago)")
    stops = Counter(k for r in _l(_d(ing).get("runs")) if isinstance(r, dict) for k in _d(r.get("counts")))
    if stops:
        k = stops.most_common(1)[0][0]
        bits.append(f"its last reads stopped: {STOP_WORDS.get(k, k.replace('_', ' '))}")
    nm = [a for a in _d(_d(ins).get("accounts")).values() if isinstance(a, dict) and a.get("basis") == "not_measurable"]
    if nm and not bits:
        bits.append("Instagram gives no country split for these accounts yet")
    return {"events": [t for t in ev if t], "likely": "; ".join(bits) or None}


def r_money(raw, now):
    sn = raw.get("stacked_net")
    if not isinstance(sn, dict):
        return {"events": None, "why_unknown": "the Stacked record cannot be read"}
    bits = []
    sf = _d(raw.get("sale_feed_health"))
    if sf and sf.get("ok") is False:
        bits.append("the sale feed reports an error")
    sm = P(_d(raw.get("stacked_month")).get("read_at"))
    if sm:
        bits.append(f"the month read is {age_text(_hours(now, sm))} old")
    return {"events": [t for t in [P(sn.get("at"))] if t], "likely": "; ".join(bits) or None}


def r_judge(raw, now):
    av = raw.get("auto_verdict")
    if not isinstance(av, dict):
        return {"events": None, "why_unknown": "the judge record cannot be read"}
    ev = [P(r.get("at")) for r in _l(av.get("runs")) if isinstance(r, dict)] + [P(_d(av.get("last_run")).get("at"))]
    errs = _l(_d(av.get("last_run")).get("errors"))
    return {"events": [t for t in ev if t], "likely": f"its last run had {_many(len(errs), 'error', 'errors')}" if errs else None}


READERS = {"creator_feed": r_creator_feed, "sources_added": r_sources, "cards_made": r_cards, "reels_started": r_started,
           "reels_finished": r_finished, "reels_attached_real": r_attached, "review_decisions": r_review, "checks_cleared": r_checks,
           "reels_posted": r_posted, "carousels_posted": r_carousels, "stories_posted": r_stories, "phone_readings": r_phone,
           "stacked_money_read": r_money, "hourly_judge": r_judge}


# ------------------------------------------------------------------------------------------------------------- rules
def evaluate(cfg: dict, rd: dict, now: datetime) -> dict:
    row = {"key": cfg["key"], "name": cfg["name"], "line": cfg["line"], "kind": "station", "source": cfg["source"],
           "per_day": rd.get("per_day", cfg.get("per_day")), "per_day_label": cfg.get("per_day_label"),
           "max_silent_h": cfg["max_silent_h"], "limit_label": cfg["limit_label"], "fix": cfg["fix"],
           "last_at": None, "silent_h": None, "n_24h": None, "waiting": None, "likely": rd.get("likely")}
    if rd.get("switch") is False:
        return {**row, "status": "off", "sentence": f"{cfg['name']}: off by switch"}
    ev = rd.get("events")
    if ev is None:
        return {**row, "status": "unknown", "sentence": f"{cfg['name']}: count unknown ({rd.get('why_unknown') or 'its record cannot be read'})"}
    last = max(ev, default=None)
    n24 = sum(1 for t in ev if t >= now - timedelta(hours=24))
    dem = rd.get("demand")
    since = last or (dem[2] if dem else None)
    sh = _hours(now, since)
    row.update(last_at=last.isoformat() if last else None, silent_h=sh, n_24h=n24, waiting=dem[0] if dem else None)
    if last is None or (sh is not None and sh > cfg["max_silent_h"]):
        if dem and dem[0] == 0:
            return {**row, "status": "idle", "sentence": f"{cfg['name']}: nothing to do"}
        head = f"{cfg['name']}: none {cfg['verb']} " + (f"for {age_text(sh)}" if since else "on record")
        parts = [head] + ([dem[1]] if dem else []) + ([rd["likely"]] if rd.get("likely") else [])
        return {**row, "status": "silent", "sentence": "; ".join(parts)}
    per = row["per_day"]
    if per and n24 < per:
        return {**row, "status": "low", "sentence": f"{cfg['name']}: {n24} in the last day, {per} expected"}
    return {**row, "status": "ok", "sentence": f"{cfg['name']}: last one {age_text(sh)} ago"}


def evaluate_timer(t: tuple, timers, now: datetime, raw: dict | None = None) -> dict:
    unit, name, every, max_h, label = t
    row = {"key": f"timer_{unit}", "name": name[:1].upper() + name[1:], "line": "Timers", "kind": "timer", "unit": unit,
           "source": f"systemctl show {unit}.timer / .service", "per_day": None, "per_day_label": None, "max_silent_h": max_h,
           "limit_label": label, "fix": TIMER_FIX, "schedule": every, "last_at": None, "silent_h": None, "n_24h": None, "waiting": None,
           "likely": None}
    cap = row["name"]
    if not isinstance(timers, dict) or not isinstance(timers.get(unit), dict):
        return {**row, "status": "unknown", "sentence": f"{cap}: count unknown (its timer cannot be read)"}
    s = timers[unit]
    last = P(s.get("last"))
    sh = _hours(now, last)
    row.update(last_at=last.isoformat() if last else None, silent_h=sh)
    if s.get("timer_active") != "active":
        return {**row, "status": "silent", "sentence": f"{cap}: the timer is not running (it should run {every})"}
    if last is None:
        return {**row, "status": "silent", "sentence": f"{cap}: has never run (it should run {every})"}
    if sh > max_h:
        return {**row, "status": "silent", "sentence": f"{cap}: has not run for {age_text(sh)} (it should run {every})"}
    if str(s.get("result") or "success") in FAILED:
        return {**row, "status": "silent", "sentence": f"{cap}: its last run failed ({s.get('result')})"}
    chk = TIMER_OUTPUT.get(unit) if raw is not None else None
    if chk:   # lights2-1201: ok only on the run's own output
        try:
            good, why = chk(raw, now, max_h)
        except Exception as exc:  # noqa: BLE001  a broken reader is "unknown", never fine
            good, why = None, f"its record could not be read ({type(exc).__name__})"
        if good is None:
            return {**row, "status": "unknown", "sentence": f"{cap}: count unknown ({why})"}
        if not good:
            return {**row, "status": "silent", "sentence": f"{cap}: ran {age_text(sh)} ago, but {why}"}
        return {**row, "status": "ok", "sentence": f"{cap}: ran {age_text(sh)} ago and {why}"}
    return {**row, "status": "ok", "sentence": f"{cap}: ran {age_text(sh)} ago"}


# ------------------------------------------------------------------------------------------------------------- integrity
def integrity(raw: dict, now: datetime) -> list[dict]:
    out = []
    cards, media = raw.get("cards"), raw.get("media")
    # 1 a video file attached to more than one Reel (same file on any host, or the same file content)
    if isinstance(cards, list):
        groups: dict = defaultdict(set)
        for c, v in _variants(cards):
            if c.get("stage") not in REEL_STAGES or not v.get("output"):
                continue
            ref = f"{c.get('id')}:{v.get('id')}"
            groups["f:" + _out_key(v["output"])].add(ref)
            name = _media_name(v["output"])
            sha = _d(_d(media).get(name)).get("sha") if name else None
            if sha:
                groups["s:" + sha].add(ref)
        for h in _l(raw.get("handoffs")):
            if isinstance(h, dict) and h.get("status") in ("attached", "published") and h.get("output_url") and h.get("ec_card"):
                groups["h:" + _out_key(h["output_url"])].add(f"{h['ec_card']}:{h.get('rv_id') or h.get('reel')}")
        # a variant file shared by two Reels; a hand-off link attached to two different cards (one card's own re-sends are not)
        shared = sorted({r for k, refs in groups.items() for r in refs
                         if (len({x.split(":")[0] for x in refs}) > 1 if k.startswith("h:") else len(refs) > 1)})
        if shared:
            out.append({"id": "watch_shared_video", "n": len(shared), "refs": shared,
                        "label": f"{_many(len(shared), 'Reel carries', 'Reels carry')} another Reel's video (the same file is attached "
                                 "to more than one Reel)",
                        "fix": "give each Reel its own finished video; hold the copies until then"})
    # 2 a hand-off (or an attached output) that is not a video file. Carousel hand-offs are images: not Reels.
    # Counted per Reel card; a hand-off is fine again once its card got a real video at or after it.
    ws = {j.get("job_id"): j.get("workstream") for j in _l(raw.get("jobs")) if isinstance(j, dict)}
    video_at: dict = {}
    for c, v in _variants(cards):
        t = P(v.get("completed_at"))
        if t and v.get("output") and is_video(v["output"], media):
            video_at[c.get("id")] = max(t, video_at.get(c.get("id")) or t)
    bad = set()
    for h in _l(raw.get("handoffs")):
        if not isinstance(h, dict) or h.get("status") == "failed" or not h.get("output_url"):
            continue
        reel = ws.get(h.get("job_id")) == "production" or (h.get("job_id") not in ws and "RV" in str(h.get("reel") or ""))
        at = P(h.get("created_at")) or now
        if reel and at >= now - timedelta(days=14) and not is_video(h["output_url"]) and not (video_at.get(h.get("ec_card")) or at - timedelta(1)) >= at:
            bad.add(str(h.get("ec_card")))
    for c, v in _variants(cards):
        t = P(v.get("completed_at"))
        if c.get("stage") in REEL_STAGES and v.get("output") and t and t >= now - timedelta(days=14) and not is_video(v["output"], media):
            bad.add(str(c.get("id")))
    bad = sorted(bad)
    if bad:
        out.append({"id": "watch_handoff_not_video", "n": len(bad), "refs": bad,
                    "label": f"{_many(len(bad), 'finished Reel was', 'finished Reels were')} handed on with a link that is not a video file",
                    "fix": "attach the real video file from the job's output"})
    # 3 a Reel waiting to post with no recorded reason
    nr = [str(w.get("rv_id")) for w in _holds(raw) if not w.get("reason") or w.get("reason") == "other"]
    if nr:
        out.append({"id": "watch_hold_no_reason", "n": len(nr), "refs": nr,
                    "label": f"{_many(len(nr), 'Reel waits', 'Reels wait')} to post with no recorded reason",
                    "fix": "give each hold its reason in the post picker, or clear it"})
    return out


# ------------------------------------------------------------------------------------------------------------- the trace
def trace(raw: dict, now: datetime, days: int = TRACE_DAYS) -> dict:
    cards, rp = raw.get("cards"), raw.get("reel_posts")
    if not isinstance(cards, list) or not isinstance(rp, dict):
        return {"ok": None, "days": days, "sentence": "The daily trace: unknown (the cards or the post list cannot be read)"}
    by_card = {c.get("id"): c for c in cards if isinstance(c, dict)}
    rq = _d(_d(raw.get("review_queue")).get("items"))
    posts = _factory_posts(rp)
    rows_by_rv = defaultdict(list)
    for p in posts:
        rows_by_rv[p.get("rv_id")].append(p)
    holds = {w.get("rv_id"): w for w in _holds(raw)}

    def steps(c, v) -> dict:
        rv = v.get("id") if v else None
        rows = [p for p in rows_by_rv.get(rv, []) if p.get("status") not in ("failed", "cancelled")] if rv else []
        return {"source": bool(c.get("source_url") or c.get("source_references")), "card": True,
                "made": bool(v and v.get("output") and v.get("completed_at")),
                "reviewed": bool(v and (v.get("qa_status") == "passed" or _d(rq.get(rv)).get("state") == "approved")),
                "checked": bool(rows), "posted": any(p.get("status") == "published" for p in rows)}

    cut = now - timedelta(days=days)
    full = []
    for p in posts:
        t = P(p.get("published_at"))
        if p.get("status") != "published" or not t or t < cut:
            continue
        c = by_card.get(p.get("ec_id"))
        v = next((v for v in _l(_d(c).get("variants")) if isinstance(v, dict) and v.get("id") == p.get("rv_id")), None)
        if c and all(steps(c, v).values()):
            full.append((t, p.get("rv_id")))
    if full:
        t, rv = max(full, key=lambda x: x[0])
        return {"ok": True, "days": days, "full": [r for _t, r in full], "newest_posted_h": _hours(now, t),
                "sentence": f"At least one Reel went the whole way from source to posted in {days} days (the newest {age_text(_hours(now, t))} ago)"}
    reel_cards = [c for c in cards if isinstance(c, dict) and c.get("stage") in REEL_STAGES and P(_d(c.get("workspace")).get("created_at"))]
    if not reel_cards:
        return {"ok": False, "days": days, "latest": None,
                "sentence": f"No Reel went the whole way from source to posted in {days} days; no Reel card is on record"}
    c = max(reel_cards, key=lambda c: P(_d(c.get("workspace")).get("created_at")))
    vs = [v for v in _l(c.get("variants")) if isinstance(v, dict)]
    v = max(vs, key=lambda v: str(v.get("completed_at") or ""), default=None)
    st = steps(c, v)
    stage = next((k for k in ("source", "card", "made", "reviewed", "checked", "posted") if not st[k]), "posted")
    why = {"source": "no source Reel is recorded on its card", "card": "no card", "made": "not made yet",
           "reviewed": "waits for a look", "posted": "queued, not posted yet"}.get(stage, "")
    if stage == "checked":
        w = holds.get((v or {}).get("id"))
        why = str(w.get("reason") or "held with no recorded reason") if w else "not picked for posting yet"
    return {"ok": False, "days": days, "latest": {"ref": f"{c.get('id')}:{(v or {}).get('id')}", "stage": stage, "text": why,
                                                   "card_age_h": _hours(now, P(_d(c.get("workspace")).get("created_at")))},
            "sentence": f"No Reel went the whole way from source to posted in {days} days; the newest one stopped at {STAGE_WORD[stage]}: {why}"}


# ------------------------------------------------------------------------------------------------------------- compute
def _cause(cid: str, n: int, oldest_h, label: str, fix: str, refs=(), sample: str = "") -> dict:
    return {"id": cid, "station": "watch", "owner": "code", "recheck": None, "model": "M1", "n": max(1, int(n)),
            "oldest_h": int(round(float(oldest_h or 0))), "label": label, "fix": fix, "refs": [str(r) for r in list(refs)[:20]],
            "sample": str(sample)[:1500], "holders": [], "display": False, "watch": True}


def compute(raw: dict, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    raw = _d(raw)
    rows = []
    for cfg in STATIONS:
        try:
            rd = READERS[cfg["key"]](raw, now)
        except Exception as exc:  # noqa: BLE001  one broken reader is "unknown", never a crash
            rd = {"events": None, "why_unknown": f"its reader failed ({type(exc).__name__})"}
        rows.append(evaluate(cfg, rd, now))
    rows += [evaluate_timer(t, raw.get("timers"), now, raw) for t in TIMERS]
    integ = integrity(raw, now)
    tr = trace(raw, now)

    alarms = []
    for r in rows:
        if r["status"] == "silent":
            alarms.append(_cause(f"watch_{r['key']}", r.get("waiting") or 1, r.get("silent_h"), r["sentence"], r["fix"],
                                 [r.get("unit") or r["key"]], f"source: {r['source'] if r['kind'] == 'station' else 'its timer'}"))
    unknown = [r for r in rows if r["status"] == "unknown"]
    if unknown:
        alarms.append(_cause("watch_unknown", len(unknown), 0,
                             "The watchdog cannot count: " + ", ".join(r["name"] for r in unknown),
                             "make each record readable again", [r["key"] for r in unknown], "\n".join(r["sentence"] for r in unknown)))
    for f in integ:
        alarms.append(_cause(f["id"], f["n"], 0, f["label"], f["fix"], f["refs"]))
    if tr.get("ok") is False:
        alarms.append(_cause("watch_trace", 1, (tr.get("latest") or {}).get("card_age_h"), tr["sentence"],
                             "follow the newest Reel from where it stopped", [(tr.get("latest") or {}).get("ref") or ""]))
    grouped = len(alarms) > GROUP_OVER
    causes = alarms
    if grouped:
        names = [a["label"].split(":")[0] if ":" in a["label"][:40] else a["label"][:40] for a in alarms]
        causes = [_cause("watch_summary", len(alarms), max(a["oldest_h"] for a in alarms),
                         f"{len(alarms)} parts of the machine are silent or broken: " + ", ".join(names),
                         "open the card: one line per part, each with its most likely cause",
                         [a["id"] for a in alarms], "\n".join(a["label"] for a in alarms))]
    # ap1129 ENG: alarm_causes = every alarm before grouping (core/eng_loop opens one ticket per alarm, also when grouped)
    return {"v": 1, "at": now.isoformat(), "stations": rows, "integrity": integ, "trace": tr,
            "alarms": [a["label"] for a in alarms], "would_fire": len(alarms), "grouped": grouped, "causes": causes,
            "alarm_causes": alarms}


# ------------------------------------------------------------------------------------------------------------- live reads
def _load(name: str):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _bridge() -> tuple:
    """(jobs, handoffs) from the bridge queue, read-only; (None, None) when it cannot be read."""
    try:
        db = sqlite3.connect(f"file:{BRIDGE_DB}?mode=ro", uri=True, timeout=5)
        try:
            jr = db.execute("select job_id, state, archived_at, payload, created_at, updated_at from jobs").fetchall()
            hr = db.execute("select job_id, reel, ec_card, rv_id, output_url, status, created_at from handoffs").fetchall()
        finally:
            db.close()
    except sqlite3.Error:
        return None, None
    jobs = []
    for jid, st, arch, pl, ca, ua in jr:
        try:
            w = json.loads(pl or "{}").get("workstream")
        except (ValueError, AttributeError):
            w = None
        jobs.append({"job_id": jid, "state": st, "archived": bool(arch), "created": ca, "updated": ua, "workstream": w})
    keys = ("job_id", "reel", "ec_card", "rv_id", "output_url", "status", "created_at")
    return jobs, [dict(zip(keys, r)) for r in hr]


def parse_systemctl(text: str) -> dict:
    """`systemctl show -p Id,ActiveState,LastTriggerUSec,Result` blocks (TZ=UTC) -> {unit: {timer_active, last, result}}."""
    out: dict = {}
    for block in str(text or "").split("\n\n"):
        kv = dict(ln.split("=", 1) for ln in block.strip().splitlines() if "=" in ln)
        uid = kv.get("Id") or ""
        if uid.endswith(".timer"):
            u = out.setdefault(uid[:-6], {})
            u["timer_active"] = kv.get("ActiveState")
            m = re.match(r"\w{3} (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) UTC", kv.get("LastTriggerUSec") or "")
            u["last"] = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc) if m else None
        elif uid.endswith(".service"):
            out.setdefault(uid[:-8], {})["result"] = kv.get("Result")
    return out


def _timers():
    units = [u for u, *_ in TIMERS]
    try:
        r = subprocess.run(["systemctl", "show", "-p", "Id,ActiveState,LastTriggerUSec,Result",
                            *[f"{u}.timer" for u in units], *[f"{u}.service" for u in units]],
                           capture_output=True, text=True, timeout=15, env={**os.environ, "TZ": "UTC"})
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_systemctl(r.stdout) if r.returncode == 0 else None


def _media(cards) -> dict | None:
    """{media name: {size, sha}} for the Reel-path outputs that are local files. sha only where two files have the same size
    (the only way two files can be the same), read from the media gate's own cache when it has the file, else hashed here."""
    if not isinstance(cards, list):
        return None
    names = {_media_name(v.get("output")) for c, v in _variants(cards) if c.get("stage") in REEL_STAGES}
    out = {}
    for n in filter(None, names):
        p = MEDIA / n
        try:
            st = p.stat()
        except OSError:
            continue
        out[n] = {"size": st.st_size, "mtime": int(st.st_mtime), "path": str(p)}
    by_size = defaultdict(list)
    for n, m in out.items():
        by_size[m["size"]].append(n)
    cache = _load("media_gate_cache.json") or {}
    for same in by_size.values():
        if len(same) < 2:
            continue
        for n in same:
            m = out[n]
            sha = cache.get(f"{m['path']}|{m['size']}|{m['mtime']}") if isinstance(cache, dict) else None
            if not sha:
                h = hashlib.sha256()
                try:
                    with open(m["path"], "rb") as fh:
                        for b in iter(lambda: fh.read(1 << 20), b""):
                            h.update(b)
                    sha = h.hexdigest()
                except OSError:
                    sha = None
            m["sha"] = sha
    return out


def load_raw(now: datetime | None = None) -> dict:
    cards_doc = _load("episode_cards.json")
    cards = cards_doc.get("cards") if isinstance(cards_doc, dict) else None
    jobs, handoffs = _bridge()
    try:
        import upstream_switches as US
        sw = bool(US.on("creator_feed"))
    except Exception:  # noqa: BLE001
        sw = None
    return {"creator_switch": sw, "creator_feed": _load("creator_feed.json"), "sourcing": _load("sourcing.json"), "cards": cards,
            "jobs": jobs, "handoffs": handoffs, "review_queue": _load("review_queue.json"), "reel_posts": _load("reel_posts.json"),
            "autopost": _load("autopost.json"), "carousel_posts": _load("carousel_posts.json"), "carousel_flow": _load("carousel_flow.json"),
            "carousel_ready": _load("carousel_ready.json"), "repost_pipeline": _load("repost_pipeline.json"),
            "stories_hold": _load("stories_hold.json"), "story_images": _load("story_images.json"),
            "pixel_ingest": _load("pixel_reader_ingest.json"), "insights": _load("insights_reader.json"), "phone_watch": _load("phone_watch.json"),
            "stacked_net": _load("stacked_net.json"), "stacked_month": _load("stacked_month.json"),
            "sale_feed_health": _load("sale_feed_health.json"), "auto_verdict": _load("auto_verdict.json"),
            "zernio_run": _load("zernio_reads_run.json"),   # lights2-1201: the Zernio read run's own result
            "timers": _timers(), "media": _media(cards)}


def _save(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    os.replace(tmp, p)


def run(now: datetime | None = None, dry: bool = False) -> dict:
    now = now or datetime.now(timezone.utc)
    res = compute(load_raw(now), now)
    if not dry:
        _save(OUT, res)
    return res


def doctor_causes(now: datetime | None = None, dry: bool = False) -> list[dict]:
    return run(now, dry)["causes"]


def status(fresh: bool = False) -> dict:
    """Plain data: the last stored result (the doctor's run writes it), or a fresh read-only compute when none is stored."""
    if not fresh:
        try:
            return json.loads(OUT.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    return json.loads(json.dumps(run(dry=True), default=str))


if __name__ == "__main__":
    r = run(dry=True)
    for s in r["stations"]:
        print(f"{s['status']:8} {s['sentence']}")
    print("integrity:", [(f["id"], f["n"]) for f in r["integrity"]])
    print("trace:", r["trace"]["sentence"])
    print(f"would fire {r['would_fire']} alarm(s); grouped={r['grouped']}; causes sent to the doctor: {[c['id'] for c in r['causes']]}")
