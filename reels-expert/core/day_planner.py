"""Day planner (Vincent 2026-11-06: "we need a loop where it plan on my calendar cause we have no idea what to do", then "Ok lets
implement all these" and "do we add this to the loop as our routine or add this to dashboard ... do we need a daily checkin and it
sync with our calendar" -> all three).

Deterministic, no model calls. One plan per person per day, as hole.fm Weekly cards dated that day (owner ceo = Vincent,
coo = Elle). The existing Self sync (dashboard/task_sync.py <-> Self holefm.ts) puts each card on that person's Self list and Self
Calendar and syncs ticks both ways: Done in Self -> the card is done; done (or cancelled) here -> the Self copy closes. Self imports
a card as a whole-day item, so the time slot is in the title ("09:00-09:15 · Decide ..."); exact calendar times would need a Self
release (its bundle is pinned).

  plan     (06:30 ICT)  collect -> rank (decisions, traffic blockers, sourcing, study) -> size (15/20/30/45 min, each with a
                        "done means") -> place inside working hours (Vincent 09:00-10:00 + 14:00-14:30, Elle 10:00-12:00, ICT;
                        defaults: no working hours are stored in Self) -> cards.
                        Vincent (CEO, ~1 h): Decide, Source, Unblock, Study. Weekly: Tue new creators, Fri handle cleanup.
                        Elle (COO, ~2 h; Vincent Nov 6 "Elle is coo as well": she owns execution and ops health): Ops with Rosie 60,
                        Approvals 20, Quality check 20 (3 of yesterday's Reels vs BC-01; drift -> COS card), Study 15.
                        Weekly: Mon ops numbers 15 (prefilled scorecard); Thu Pulse she leads 30.
                        Shared (same slot on both calendars, from 14:30 ICT): Mon review 30, Thu pulse, Fri account plan 30,
                        monthly review on the 1st 90 (Elle's part: account pipeline, spares, ops cost + quality).
                        Writes state/day_plans.json + state/day_plan.md (synced to HoleBot) and a one-off wake for the COS.
  scorecard             Elle's Ops scorecard (state/ops_scorecard.json): accounts live / qualified, setup days, Reels posted vs
                        plan, posts on time, account health, approval turnaround.
  evening  (23:30 ICT)  each block: done (card or check-in) or not; not done -> the card is cancelled with "rolled to tomorrow"
                        and tomorrow's plan carries it; the same block rolled 2 days -> one COS card with a default. The day's
                        check-in "what blocked you" goes to the COS in the next morning's wake.
  tick / checkin        from the Daily Planner (#day) (signed-in Vincent / Elle): a tick closes the card (and so the Self copy).
CLI: python -m core.day_planner {plan|evening|show|health} [--dry] [--date YYYY-MM-DD]"""
from __future__ import annotations

import argparse
import json
import re
import os
import sys
import tempfile
import threading
from datetime import date, datetime, time as dtime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = ROOT / "state"
PLANS = STATE / "day_plans.json"
CHECKINS = STATE / "day_checkins.json"
MD = STATE / "day_plan.md"
HEALTH = STATE / "handle_health.json"
ICT = ZoneInfo("Asia/Bangkok")
DASH = "https://dashboard.holeacquisition.com/"
HOLEBOT_DECISIONS = "https://bot.holeacquisition.com/decisions/"   # merge-1107: decisions are answered there only
WORDS = 'Vincent 2026-11-06 (PC Claude chat): "we need a loop where it plan on my calendar", "Ok lets implement all these"'
PEOPLE = {"Vincent": {"owner": "ceo", "windows": [("09:00", "10:00"), ("14:00", "14:30")], "cap": 60, "page": "conquer/ceo"},
          "Elle": {"owner": "coo", "windows": [("10:00", "12:00")], "cap": 120, "page": "conquer/coo"}}
CHECK_AT = "18:30"   # PC Claude 2026-11-07: 21:00 fell inside Vincent's sleep (20:00-04:00); the COS moved it to 18:30 by hand
AFTERNOON = "14:30"
AFTERNOON_ORDER = ("w-review", "w-pulse", "w-creators", "w-cleanup", "w-accounts", "m-review")
SCORE = STATE / "ops_scorecard.json"
ITEMS = STATE / "day_items.json"
# srcurgent-1108 (R-SOURCE-URGENT; Vincent 2026-11-08 ~14:50 ICT "URGENT: Get more source/ approve more reels under the sourcing task
# everyday", "COS plan it"): while source Reels are short Vincent's plan has a `src-urgent` block every day (never cut by the cap);
# the COS times it with `sources=HH:MM` on its PLAN_TIMES line, else it takes the first free gap in his windows. refresh() keeps
# today's block in step with the live read (core/source_urgent.py): added when short, numbers updated, gone when supply is back.
URGENT_MIN = 20
URGENT_DM = ("new creators for the short cluster are added on Sourcing (Add creator) and the good Reels you found are sent to the Analyst "
             "for it; or the check-in says why not")
OPEN = ("planned", "in_progress", "blocked", "waiting")
_LOCK = threading.Lock()
_SC_LOCK = threading.Lock()


# ------------------------------------------------------------------------------------------------ io
def _now() -> datetime:
    return datetime.now(timezone.utc)


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(p: Path, obj) -> None:
    fd, tmp = tempfile.mkstemp(prefix="." + p.name + ".", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        if isinstance(obj, str):
            fh.write(obj)
        else:
            json.dump(obj, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def _ict_day(now: datetime) -> date:
    return now.astimezone(ICT).date()


class _PlanLock:
    """Cross-process lock for state/day_plans.json (plan / refresh / evening run from separate timers)."""
    def __enter__(self):
        import fcntl
        self.fh = open(STATE / ".day_plans.lock", "a+")
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        import fcntl
        fcntl.flock(self.fh, fcntl.LOCK_UN)
        self.fh.close()


# ------------------------------------------------------------------------------------------------ inputs
def _decisions(owner: str) -> list[dict]:
    try:
        import problems as PB
        d = PB._read()
    except Exception:
        return []
    rows = d.get("problems") if isinstance(d, dict) else d
    rows = list(rows.values()) if isinstance(rows, dict) else (rows or [])
    out = [p for p in rows if isinstance(p, dict) and p.get("status") in ("open", "waiting", "new", None)
           and (p.get("owner") == owner or p.get("for") == owner)]
    try:   # small-self-1113 R-SMALL-SELF: only big questions wait on the person; small ones are the COS's / Rosie's
        import inbox_hygiene as IH
        out = [p for p in out if IH.small_item_level({**p, "owner": p.get("owner") or owner})[0] == "high"]
    except Exception:  # noqa: BLE001
        pass
    return out


def _red(now: datetime) -> list[dict]:
    try:
        import conquer_view as CV
        r = CV.red_now(now)
        r = r[0] if isinstance(r, tuple) else r
        return list((r or {}).get("rows") or [])
    except Exception:
        return []


def _supply() -> list[dict]:
    sn = (_load(STATE / "supply_need.json", {}) or {}).get("clusters") or {}
    rows = [{"id": k, **v} for k, v in sn.items() if v.get("low") and v.get("kind") in ("production", "in_test")]
    return sorted(rows, key=lambda r: (r.get("kind") != "production", r.get("weeks_left") or 0))


HANDLE_TARGET = 10   # the Week scorecard's rule: 10 active handles per Production cluster


def _handle_needs() -> tuple[list[dict], list[dict]]:
    """Handles to add per Production cluster, read from the Week scorecard (state/week_scorecard.json capacity.sources) so the
    Source block and #week show the same numbers. Returns (short clusters, low-supply clusters whose handle count is already met)."""
    sn = (_load(STATE / "supply_need.json", {}) or {}).get("clusters") or {}
    rows = ((_load(STATE / "week_scorecard.json", {}) or {}).get("capacity") or {}).get("sources") or [
        {"cluster": k, "kind": v.get("kind"), "handles": v.get("assigned_handles")} for k, v in sn.items()]
    short, met = [], []
    for s in rows:
        if s.get("kind") != "production":
            continue
        h = int(s.get("handles") or 0)
        wk = (sn.get(s.get("cluster")) or {}).get("weeks_left")
        row = {"id": s.get("cluster"), "handles": h, "need": max(0, HANDLE_TARGET - h), "weeks_left": wk}
        if h < HANDLE_TARGET:
            short.append(row)
        elif (sn.get(s.get("cluster")) or {}).get("low"):
            met.append(row)
    return sorted(short, key=lambda r: r["handles"]), met


def _volume() -> list[dict]:
    vr = _load(STATE / "volume_regulator.json", {}) or {}
    return [r for r in vr.get("rows") or [] if r.get("behind")]


def _setup() -> list[dict]:
    sw = _load(STATE / "setup_watch.json", {}) or {}
    return [a for a in sw.get("accounts") or [] if (a.get("left") or [])]


def _pixel_request() -> bool:
    sw = _load(STATE / "sensors_watch.json", {}) or {}
    pf = sw.get("pixel_fallback") or sw.get("pixel") or {}
    # ctrlfix-1107: sensors_watch writes "silent" / "gap_h" (never silent_h), so this was never true and Elle's Ops block never
    # carried the R-PIXEL-FALLBACK ask.
    return bool(pf.get("requested") or pf.get("active") or pf.get("silent") or (pf.get("gap_h") or pf.get("silent_h") or 0) >= 6) \
        if isinstance(pf, dict) else False


def _pixel_ask_text() -> str:
    sw = _load(STATE / "sensors_watch.json", {}) or {}
    pf = sw.get("pixel") or {}
    gap = pf.get("gap_h")
    days = f"{round(gap / 24)} days" if isinstance(gap, (int, float)) and gap >= 48 else f"{gap} h" if gap else "a while"
    n_acc, n_due = len(pf.get("status_accounts") or []), len(pf.get("due_reels") or [])
    return (f"Pixel offline {days}: send Rosie Account Status screenshots ({n_acc} accounts)"
            + (f" + Top countries / Profile activity of {n_due} due Reel(s)" if n_due else "") + ", or reconnect the phone")


def _study(history: list, person: str | None = None) -> dict | None:
    """[PC Claude 2026-11-07] Vincent: "you need to divide what the CEO and COO need to learn": the next card comes from the
    person's own track in state/study_tracks.json (CEO = Vincent, COO = Elle), in that order; without a track, every card in order."""
    cards = (_load(STATE / "system_cards.json", {}) or {}).get("cards") or []
    cards = cards if isinstance(cards, list) else list(cards.values())
    if person:
        tracks = _load(STATE / "study_tracks.json", {}) or {}
        track = next((t.get("cards") for t in tracks.values() if isinstance(t, dict) and t.get("person") == person), None)
        if track:
            by = {c.get("id"): c for c in cards}
            mine = [by[i] for i in track if i in by]
            if mine:
                cards = mine
    seen = set(history or [])
    if person:   # Vincent 2026-11-07: "make this tickable instead of auto": the same card stays until the person ticks it
        seen = set(((_load(STATE / "study_ticks.json", {}) or {}).get(person) or {}).keys())
    for c in cards:
        if c.get("id") not in seen:
            return c
    return cards[len(seen) % len(cards)] if cards else None


def _health_rows(now: datetime) -> list[dict]:
    try:
        import conquer_view as CV
        return CV.account_health(now)[0].get("rows") or []
    except Exception:
        return []


def _ts(v) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(v).strip().replace("Z", "+00:00").replace(" ICT", "+07:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _approvals_waiting() -> int:
    """What waits on Elle: open COO questions / problems + Story images waiting for approval."""
    sa = (_load(STATE / "story_approvals.json", {}) or {}).get("items") or {}
    rows = sa.values() if isinstance(sa, dict) else sa
    pend = sum(1 for r in rows if isinstance(r, dict) and str(r.get("status") or "pending") in ("pending", "waiting", "asked"))
    return len([p for p in _decisions("coo") if p.get("status") != "parked"]) + pend


def _qc_posts(day: date, n: int = 3) -> list[dict]:
    """Elle's quality check: 3 of yesterday's posted Reels, one per account first, newest first; tops up from the newest."""
    regf = _load(STATE / "accounts.json", {}) or {}
    reg = {p.get("id"): p for p in regf.get("profiles") or [] if isinstance(p, dict)}
    try:
        import conquer_view as CV
        name = lambda pid: CV._handle_of(pid, regf)   # noqa: E731
    except Exception:
        name = lambda pid: (reg.get(pid) or {}).get("name") or pid   # noqa: E731
    y0 = datetime.combine(day - timedelta(days=1), dtime(0), ICT)
    y1 = y0 + timedelta(days=1)
    rows = []
    for f in (STATE / "my_reels").glob("*.json"):
        p = reg.get(f.stem) or {}
        if p.get("archived") or p.get("discarded"):
            continue
        for r in (_load(f, {}) or {}).get("reels") or []:
            t = _ts(r.get("published_at")) if isinstance(r, dict) and r.get("url") else None
            if t and t < y1:
                rows.append({"t": t, "url": r["url"], "pid": f.stem, "y": y0 <= t < y1})
    rows.sort(key=lambda r: r["t"], reverse=True)
    pick, seen = [], set()
    for pool in ([r for r in rows if r["y"]], rows):
        for r in pool:
            if len(pick) < n and r["pid"] not in seen and r not in pick:
                pick.append(r)
                seen.add(r["pid"])
        for r in pool:
            if len(pick) < n and r not in pick:
                pick.append(r)
    return [{"url": r["url"], "account": name(r["pid"]), "posted_ict": r["t"].astimezone(ICT).strftime("%b %-d %H:%M"),
             "yesterday": r["y"]} for r in pick]


def ops_scorecard(now: datetime | None = None, write: bool = True) -> dict:
    """Elle's COO scorecard (Vincent 2026-11-06 "Elle is coo as well"): accounts live / qualified, setup days, Reels posted vs plan,
    posts on time, account health, approval turnaround. Read-only, from the same records the Conquer page uses."""
    now = now or _now()
    tiles = []

    def tile(key, label, fn):
        try:
            tiles.append({"key": key, "label": label, **fn()})
        except Exception as exc:  # noqa: BLE001  (one bad source must not hide the others)
            tiles.append({"key": key, "label": label, "value": "?", "note": f"not read ({type(exc).__name__})", "bad": True})

    import conquer_view as CV

    def accounts():
        s = CV._stage_build().get("summary") or {}
        return {"value": f"{s.get('active', 0)} / {s.get('qualified_ever', 0)}", "bad": False,
                "note": f"live / qualified (target {s.get('target') or 5}); {s.get('production', 0)} Production, {s.get('stage_a', 0)} Stage A"}

    def setup():
        su = _setup()
        if not su:
            return {"value": "0", "note": "no account in setup", "bad": False}
        days = [int(a.get("day") or 0) for a in su]
        return {"value": f"{len(su)} in setup", "bad": max(days) > 7,
                "note": f"day {min(days)}-{max(days)} of 7, {sum(len(a.get('left') or []) for a in su)} items left"}

    def reels():
        wk = CV.week_plan(now)[0]
        return {"value": f"{wk['posted']} / {wk['planned']}", "bad": wk["planned"] > 0 and wk["posted"] < wk["expected"],
                "note": f"posted / planned this week; {wk['expected']} due by now"}

    def on_time():
        due = on = 0
        for p in (_load(STATE / "reel_posts.json", {}) or {}).get("posts") or []:
            s = _ts(p.get("scheduled_for")) if isinstance(p, dict) else None
            if not s or not (now - timedelta(days=7) <= s <= now - timedelta(minutes=30)) or p.get("status") == "cancelled":
                continue
            due += 1
            pub = _ts(p.get("published_at"))
            if pub and pub - s <= timedelta(minutes=60):
                on += 1
        return {"value": f"{on} / {due}" if due else "-", "bad": due > 0 and on < due,
                "note": "published within 60 min of the slot, last 7 days" if due else "no scheduled posts in the last 7 days"}

    def health():
        rows = _health_rows(now)
        bad = [r["account"] for r in rows if r.get("bad")]
        due = sum(1 for r in rows if "status read due" in str(r.get("issue")))
        return {"value": f"{len(bad)} flagged", "bad": bool(bad),
                "note": (", ".join(bad[:3]) + "; " if bad else "") + f"{len(rows)} live accounts, {due} status read(s) due"}

    def approvals():
        pb = _load(STATE / "problems.json", {}) or {}
        rows = pb.get("problems") if isinstance(pb, dict) else pb
        rows = list(rows.values()) if isinstance(rows, dict) else (rows or [])
        hrs, oldest = [], None
        for p in rows:
            if not isinstance(p, dict) or p.get("owner") != "coo":
                continue
            c = _ts(p.get("created_at"))
            if p.get("status") == "solved":
                s = _ts(p.get("solved_at"))
                if c and s and s >= now - timedelta(days=14):
                    hrs.append((s - c).total_seconds() / 3600)
            elif p.get("status") == "open" and c:
                oldest = min(oldest, c) if oldest else c
        hrs.sort()
        med = hrs[len(hrs) // 2] if hrs else None
        wait = _approvals_waiting()
        old_h = (now - oldest).total_seconds() / 3600 if oldest else 0
        return {"value": f"{med:.0f} h" if med is not None else "-", "bad": old_h > 24,
                "note": f"median ask to answer, 14 days ({len(hrs)} answered); {wait} waiting now"
                        + (f", oldest {old_h:.0f} h" if oldest else "")}

    tile("accounts", "Accounts live / qualified", accounts)
    tile("setup", "Setup days", setup)
    tile("reels", "Reels posted vs plan", reels)
    tile("on_time", "Posts on time", on_time)
    tile("health", "Account health", health)
    tile("approvals", "Approval turnaround", approvals)
    out = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "tiles": tiles}
    if write:
        _save(SCORE, out)
    return out


def _scorecard_cached(max_age_s: int = 600) -> dict:
    """The dashboard read: the saved scorecard; refreshed in the background when older than 10 minutes (single-flight)."""
    sc = _load(SCORE, {}) or {}
    t = _ts(sc.get("at")) if sc else None
    if (not t or (_now() - t).total_seconds() > max_age_s) and _SC_LOCK.acquire(blocking=False):
        def run():
            try:
                ops_scorecard()
            except Exception:  # noqa: BLE001
                pass
            finally:
                _SC_LOCK.release()
        threading.Thread(target=run, daemon=True).start()
    return sc


# ------------------------------------------------------------------------------------------------ handle health
def handle_health(now: datetime | None = None, write: bool = True) -> dict:
    """Handles to replace (listed on the Friday block): quiet = newest scraped Reel older than 14 days (or scraped and no Reel);
    failing = 5+ decided Reels in the filter queue and under 20% usable; profile not found = the scraper could not open her page.
    upbank-1125 Task 0.6: ONE creator list, state/sourcing.json (every watched creator; the workspace covered 18 of 53 MEASURED).
    research_workspace.json (pinned owner) is read only for its cluster tags."""
    import re
    now = now or _now()
    ws = (_load(STATE / "research_workspace.json", {}) or {}).get("creators") or {}
    ws = {str(k).lstrip("@").lower(): v for k, v in ws.items()}
    srcd = _load(STATE / "sourcing.json", {}) or {}
    people = {str(k).lstrip("@").lower(): (v or {}) for k, v in (srcd.get("handles") or {}).items()}
    import vertical_id as _VID
    tag = _VID.SOURCE_FOR_RE
    newest, decided, usable = {}, {}, {}
    for r in (srcd.get("reels") or {}).values():
        if not isinstance(r, dict):
            continue
        h = str(r.get("creator") or "").lstrip("@").lower()
        try:
            t = datetime.fromisoformat(str(r.get("posted_at"))[:19].replace("Z", "")).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if h and (h not in newest or t > newest[h]):
            newest[h] = t
    q = _load(STATE / "source_filter_queue.json", {}) or {}
    rows = q.get("rows") or q.get("items") or q
    rows = list(rows.values()) if isinstance(rows, dict) else (rows if isinstance(rows, list) else [])
    for r in rows:
        if not isinstance(r, dict):
            continue
        h = str(r.get("handle") or "").lstrip("@").lower()
        st = str(r.get("status") or "")
        if st in ("pending", "", "queued"):
            continue
        try:   # inv-1113: "not a fit for this model now" never counts against the creator (R-HANDLE-HEALTH)
            import source_supply as _SS
            if st == "rejected" and _SS.model_scoped(r):
                continue
        except Exception:  # noqa: BLE001
            pass
        decided[h] = decided.get(h, 0) + 1
        if r.get("usable") or st in ("accepted", "usable", "assigned"):
            usable[h] = usable.get(h, 0) + 1
    flagged = []
    for h, r in people.items():
        cls = _VID.parse_source_for(str((ws.get(h) or {}).get("notes") or ""))
        _life = r.get("life") if isinstance(r.get("life"), dict) else {}
        if _life.get("state") == "dropped":   # a dropped creator is not watched any more (Phase 1 life cycle)
            continue
        why = []
        nt = newest.get(h)
        nf = "not found" in str(r.get("error") or "").lower() and r.get("status") == "error"
        if nf and not nt:
            why.append("profile not found" + (f" ({int(r.get('not_found_runs'))} scrapes in a row)" if r.get("not_found_runs") else ""))
        elif nt and now - nt > timedelta(days=14):
            why.append(f"quiet: newest Reel {nt:%b %-d}{'' if nt.year == now.year else f' {nt.year}'} ({(now - nt).days} days)")
        elif not nt and r.get("last_scrape") and r.get("status") == "ok":
            why.append("quiet: scraped but no Reel found")
        if decided.get(h, 0) >= 5 and usable.get(h, 0) / decided[h] < 0.2:
            why.append(f"failing: {usable.get(h, 0)} of {decided[h]} Reels usable")
        if why:
            flagged.append({"handle": "@" + h, "clusters": cls, "why": "; ".join(why)})
    out = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "flagged": flagged, "checked": len(people),
           "rule": "every watched creator (Sourcing list): quiet = newest Reel older than 14 days; failing = 5+ decided Reels and under "
                   "20% usable; profile not found = her page could not be opened"}
    if write:
        _save(HEALTH, out)
    return out


# ------------------------------------------------------------------------------------------------ plan building
def _stagea_fails(hours: int = 72) -> list:
    """map-1112: Stage A Tests judged FAIL in the last `hours` -> 'C1 failed on @handle' (her map shows what to drag next)."""
    try:
        import json as _json
        from datetime import datetime as _dt, timezone as _tz, timedelta as _td
        import models as _M
        import next_test as _NT
        import state as _S
        av = (_json.loads((STATE / "auto_verdict.json").read_text(encoding="utf-8")).get("tests") or {})
        since = _dt.now(_tz.utc) - _td(hours=hours)
        hand = {str(a.get("profile_id")): "@" + str(a.get("handle") or "").lstrip("@") for a in _M.accounts(_M.load())}
        out = []
        for t in _S.get_campaigns() or []:
            v = av.get(t.get("id")) or {}
            if t.get("ofm_stage") != "stage_a" or str(v.get("decision") or "").upper() != "FAIL":
                continue
            try:
                at = _dt.fromisoformat(str(v.get("at")).replace("Z", "+00:00"))
            except ValueError:
                continue
            if at >= since:
                out.append(f"{_NT._cluster_id(t) or t.get('id')} failed Stage A on {hand.get(str(t.get('profile_id')), t.get('profile_id'))}")
        return out
    except Exception:  # noqa: BLE001  the Decide block stands without it
        return []


def _blk(bid, title, minutes, done_means, link, prio, subject=None) -> dict:
    # merge-1107: an absolute link (HoleBot Decisions) is kept as it is; anything else is a dashboard page
    return {"id": bid, "title": title, "minutes": minutes, "done_means": done_means,
            "link": link if str(link).startswith(("http://", "https://")) else DASH + "#" + link,
            "prio": prio, "subject": subject or bid}


_CARRIED = re.compile(r"\s*\(carried \d+ days?\)")


def _card_title(b: dict) -> str:
    """plain-1121 (Vincent Nov 21: "when i look at task idk what it talking about"): a card title is the plain action. The clock,
    the minutes and "carried N days" are not part of it (the clock and the finish line are in the card details)."""
    return _CARRIED.sub("", str(b.get("title") or "")).strip()[:200]


def source_block(proposals: int, stage_a: list, prod_low: list) -> dict | None:
    """srcstep-1119 (Vincent Nov 19: "if source is low does it show up as a task for me to go source?" -> "Yes, both"): the Source
    step names what is really short: Stage A's next clusters (supply_refill.next_short, never a held one) and Production clusters
    whose supply is low; the move is the Analyst's cluster-bank proposals first (new clusters from Reels we already have), then
    creators who post those formats. None when nothing is short and no proposal waits."""
    parts = [f"{x['cluster']} {int(x.get('have') or 0)}/{int(x.get('need') or 14)}" for x in (stage_a or [])[:3]]
    prod = [f"{x['id']} {x.get('weeks_left')} wk left" for x in (prod_low or [])[:2]]
    short = (("Stage A " + ", ".join(parts)) if parts else "") + ("; " if parts and prod else "") + (("Production " + ", ".join(prod)) if prod else "")
    if proposals:
        title = f"Answer {proposals} new cluster proposal{'s' if proposals != 1 else ''}"
        return {**_blk("source", title, 15, "each cluster proposal answered in Decisions (yes = it joins the bank and its Reels count)",
                       HOLEBOT_DECISIONS, 2), "info": ("Short of sources: " + short) if short else "",
                "extra": ["Then add creators only where a cluster is still short."] if short else []}
    if not short:
        return None
    return {**_blk("source", "Add creators for the clusters short of sources", 20,
                   "creators that post these formats again and again are added on the Sourcing page (they scrape by themselves)",
                   "sourcing", 2), "info": "Short of sources: " + short, "extra": ["The Analyst groups the cluster bank too: its proposals land in Decisions."]}


def _cluster_proposals(owner: str) -> int:
    """Open cluster-bank proposals in the person's Decisions (cluster-bank-1119)."""
    try:
        return sum(1 for d in _decisions(owner) if re.search(r"cluster", str(d.get("title") or ""), re.I)
                   and re.search(r"propos|new cluster|cluster bank", str(d.get("title") or "") + " " + str(d.get("type") or ""), re.I))
    except Exception:  # noqa: BLE001
        return 0


def _source_inputs() -> tuple[list, list]:
    try:
        import supply_refill as _SR
        sa = _SR.next_short()
    except Exception:  # noqa: BLE001
        sa = []
    prod = [{"id": r["id"], "weeks_left": r.get("weeks_left")} for r in _supply() if r.get("kind") == "production"]
    return sa, prod


def blocks_for(person: str, day: date, now: datetime, plans: dict) -> list[dict]:
    p = PEOPLE[person]
    out = []
    rolled = ((plans.get("rolled") or {}).get(person) or {})
    try:   # models-1111: this person's work per model (2+ models only): setup, launch, sources per model and cluster
        import model_board as MB
        for _t in MB.tasks_for(person)[:4]:
            out.append(_blk("model-" + _t["stage"].replace(":", "-"), _t["title"], 15, _t["done_means"], "models", 2, subject="model:" + _t["model"]))
            out[-1]["extra"] = [_t["text"]]
    except Exception:  # noqa: BLE001
        pass
    # decisions
    dec = _decisions(p["owner"])
    if person == "Vincent":
        out.append(_blk("decide", "Answer your Decisions inbox" if dec else "Skim the red list (no questions waiting)",
                        15, "HoleBot Decisions has nothing waiting (each box answered or left to its default)", HOLEBOT_DECISIONS, 1))
        _fails = _stagea_fails()   # map-1112: a failed Stage A -> drag the next cluster on her map
        if _fails:
            out[-1]["extra"] = list(out[-1].get("extra") or []) + [f"{x}: pick the next cluster (Positioning studio > Stage A picks)" for x in _fails[:3]]
        try:   # battle-1112: the field's orders (Battle brief act / watch lines) in Vincent's Decide block
            import battle_brief as _BB
            _bl = [l for l in _BB.for_report("Vincent")["lines"] if l["level"] in ("act", "watch")]
            if _bl:
                out[-1]["extra"] = list(out[-1].get("extra") or []) + [f"Field: {l['text']} (Battle map)" for l in _bl[:4]]
        except Exception:  # noqa: BLE001
            pass
        su = _source_urgent()
        if su.get("short"):   # srcurgent-1108: the URGENT sourcing block, every day while short (R-SOURCE-URGENT)
            out.append(_urgent_block(su, _SRC_AT.get(person)))
        _sa, _prod = _source_inputs()   # srcstep-1119: what is really short, and the cluster bank first
        src = source_block(_cluster_proposals(p["owner"]), _sa, _prod)
        if src:
            out.append(src)
        mine = [r for r in _red(now) if "vincent" in str(r.get("owner") or "").lower() and "question" not in str(r.get("title") or "").lower()]
        vol = [c for r in _volume() for c in r.get("causes") or [] if c.get("cause") in ("sources",)]
        if su.get("short"):   # srcurgent-1108: the URGENT block covers the source shortage; no second "Unblock" line for it
            mine = [r for r in mine if "source" not in str(r.get("title") or "").lower()]
            vol = []
        if mine:
            out.append(_blk("unblock", f"Fix what is stuck: {mine[0].get('title')}", 15, f"'{mine[0].get('title')}' moves (fixed, or handed on with a default)",
                            "sysmap", 3, subject="unblock:" + str(mine[0].get("title"))))
        elif vol:
            out.append(_blk("unblock", f"Fix what is stuck: {vol[0].get('text')}", 15, "the cause is fixed or handed on", p["page"], 3))
    else:
        # Elle = COO (Vincent 2026-11-06 "Elle is coo as well"): she owns execution and ops health, not a task list
        su = _setup()
        bits = []
        if su:
            left = sum(len(a.get("left") or []) for a in su)
            bits.append(f"{left} setup items (" + ", ".join((a.get("handle") or a.get("profile_id")) + f" day {a.get('day')}/7" for a in su[:3])
                        + (f" +{len(su) - 3}" if len(su) > 3 else "") + ")")
        logins = [r["account"] for r in _health_rows(now) if r.get("login") == "needed"]
        if logins:
            bits.append("logins: " + ", ".join(logins[:3]))
        if _pixel_request():
            bits.append(_pixel_ask_text())
        bits.append("spares")
        out.append(_blk("ops", "Accounts and logins with Rosie", 60,
                        "every account is live or has its next step: setup items ticked with Rosie, logins fixed, spares ready "
                        "(or written down why not)", p["page"], 1, subject="ops"))
        out[-1]["info"] = "; ".join(bits)
        n = _approvals_waiting()
        out.append(_blk("approvals", f"Approve {n} Stories, carousels and questions" if n
                        else "Check for Stories, carousels and questions to approve", 20,
                        "nothing waits on you: each Story / carousel / question is approved, rejected or answered",
                        "https://bot.holeacquisition.com/decisions/", 2))   # ctrlfix-1107: HoleBot Decisions (Elle's login)
        try:   # battle-1112: units in training are Elle's posting work (training ground on the Battle map)
            import battle_brief as _BB
            _tl = _BB.for_report("Elle")["lines"]
            if _tl:
                _b = _blk("training", f"Check {len(_tl)} training account{'s' if len(_tl) != 1 else ''}: posts and replacements", 15,
                          "each unit in training has today's Reels posted; a failed unit has a replacement", "workshop/map?focus=zoom:content", 2)
                _b["extra"] = [l["text"] for l in _tl[:5]]
                out.append(_b)
        except Exception:  # noqa: BLE001
            pass
        posts = _qc_posts(day)
        yest = sum(1 for x in posts if x["yesterday"])
        qc = _blk("qc", f"Watch {len(posts)} of " + ("yesterday's Reels" if yest == len(posts) and posts else "the newest Reels")
                  + " against the Brand Core", 20,
                  "each Reel watched against BC-01 always / never (identity, US feel, no foreign tells); any drift written in the "
                  "check-in drift line (it becomes a COS card)", "how/systems/2.5", 3)
        qc["posts"] = posts
        qc["extra"] = [f"Reel: {x['url']} ({x['account']}, posted {x['posted_ict']} ICT)" for x in posts] or ["No posted Reels found."]
        out.append(qc)
    hist = (plans.get("study") or {}).get(person) or []
    c = _study(hist, person)
    if c:
        out.append(_blk("study", f"Read the how-to card: {c.get('name')}", 15 if person == "Elle" else 10,
                        "read the card + this week's changes, tick Read in the hub", f"how/systems/{c.get('id')}", 4, subject="study:" + str(c.get("id"))))
    # weekly / monthly
    # weekly / monthly (runsheets-1112: each links to its run sheet on #week); shared blocks (both calendars, same time) are w-review, w-pulse, w-accounts, m-review
    wd = day.weekday()
    if person == "Vincent":
        if wd == 0:
            out.append(_blk("w-review", "Weekly review with Elle"
                            "", 30,
                            "lessons approved (or left to default), one fix each picked, the check taken", "week/monday", 5))
        try:
            import daily_mits as _DMC
            _weekly = _DMC.weekly_on()
        except Exception:  # noqa: BLE001
            _weekly = False
        if wd == 1 and not _weekly:   # the rule in force until R-ADD-SOURCES (amended) is live
            out.append(_blk("w-creators", "Add 5-10 new creators for Stage A", 45,
                            "5-10 handles added as 'New creator (Stage A)' on the Sourcing page (Creators -> Add)", "sourcing", 5))
        # Removed stale Nov 25 auto-MIT rule ("Add 20 new creators on Sourcing") on 2026-12-06.
        if wd == 3:
            out.append(_blk("w-pulse", "Pulse check with Elle: are Reels on plan?", 15,
                            "you know which cluster is behind and who fixes it", "week/thursday", 5))
        if wd == 4:
            fl = (handle_health(now, write=False).get("flagged") or [])
            names = ", ".join(f["handle"] for f in fl[:6])
            out.append(_blk("w-cleanup", f"Replace {len(fl)} flagged creator handle{'s' if len(fl) != 1 else ''}", 30,
                            "flagged handles replaced on the Sourcing page (Creators)", "sourcing", 5))
            out[-1]["info"] = names
            out.append(_blk("w-accounts", "Agree next week's accounts and spares with Elle", 30,
                            "next week's account list + spares agreed", "week/friday", 5))
    else:
        if wd == 0:
            sc = ops_scorecard(now, write=True)
            b = _blk("w-opsnum", "Check your ops numbers for the review"
                     "", 15, "the numbers are checked and one line on what moved is ready for the review",
                     "week/monday", 5)
            b["extra"] = [f"{t['label']}: {t['value']} ({t['note']})" for t in sc.get("tiles") or []]
            out.append(b)
            out.append(_blk("w-review", "Weekly review with Vincent", 30,
                            "your numbers presented, one fix each picked", "week/monday", 5))
        if wd == 3:
            out.append(_blk("w-pulse", "Lead the pulse check: Reels, accounts, blockers", 30,
                            "each blocker has an owner and a COS card", "week/thursday", 5))
        if wd == 4:
            out.append(_blk("w-accounts", "Agree next week's accounts and spares with Vincent", 30,
                            "next week's account list + spares agreed", "week/friday", 5))
    if day.day == 1:
        out.append(_blk("m-review", "Monthly review with Elle"
                        "" if person == "Vincent" else
                        "Monthly review with Vincent", 90,
                        "the month's decisions are written down (lever, clusters, OKRs, handles to cut, accounts + spares)", "week/monthly", 6))
    # weekly / monthly blocks not done yesterday come back today (once more; after 2 days the COS has a card)
    yplan = ((plans.get("days") or {}).get((day - timedelta(days=1)).isoformat()) or {}).get(person) or []
    have = {b["id"] for b in out}
    for yb in yplan:
        if (yb["id"].startswith(("w-", "m-")) and yb["id"] not in have and 0 < rolled.get(yb.get("subject") or yb["id"], 0) < 3):
            b = _blk(yb["id"], yb["title"].split(" (carried")[0], yb["minutes"], yb["done_means"], yb["link"].split("#", 1)[-1],
                     yb.get("prio", 5), subject=yb.get("subject"))
            out.append(b)
    try:   # sharpen-1112: Review, all decisions, the tightest step first, one sourcing block, overdue review, Monday memo
        _inp = _sharpen_inputs(now)
        out = sharpen(person, out, _inp, rolled, wd)
        try:   # fixblocks-1112: why Reels fail Review (Elle), decide a funnel test (Vincent)
            out = fix_blocks(person, out, {**_inp, **_fix_inputs(now)})
        except Exception:  # noqa: BLE001
            pass
    except Exception:  # noqa: BLE001  the day still builds as before
        pass
    for b in out:   # carried from yesterday
        n = rolled.get(b["subject"], 0)
        if n:
            b["title"] += f" (carried {n} day{'s' if n > 1 else ''})"
    for i in _items(day, person):   # one-off items from state/day_items.json (merged into a block or their own block)
        tgt = next((b for b in out if b["id"] == i.get("merge_into")), None) if i.get("merge_into") else None
        if tgt:
            _merge_item(tgt, i)
        else:
            out.append(_item_block(i))
    return out


# ------------------------------------------------------------------------------------------------ one-off items
def _link(x) -> str:
    x = str(x or "").strip()
    return x if x.startswith("http") else DASH + "#" + (x.lstrip("#") or "conquer/ceo")


def _items(day: date, person: str | None = None) -> list[dict]:
    """One-off items (state/day_items.json, editable by hand or `add-item`): {id, person, day, title, minutes, done_means, link,
    rank: "top" | number, at: "HH:MM", merge_into: block id, replace: bool, extra: [lines], auto: check name, note}."""
    rows = (_load(ITEMS, {}) or {}).get("items") or []
    return [i for i in rows if isinstance(i, dict) and i.get("id") and i.get("day") == day.isoformat() and not i.get("off")
            and (person is None or i.get("person") == person)]


def _item_block(i: dict) -> dict:
    rank = i.get("rank")
    b = _blk("x-" + str(i["id"]), str(i["title"])[:160], int(i.get("minutes") or 10), i.get("done_means") or "done",
             _link(i.get("link")).split("#", 1)[-1], 0 if rank == "top" else float(rank if rank is not None else 3.5),
             subject="item:" + str(i["id"]))
    b["link"] = _link(i.get("link"))
    for k in ("extra", "at", "note", "auto"):
        if i.get(k):
            b[k] = list(i[k]) if k == "extra" else i[k]
    b["item"] = i["id"]
    return b


def _merge_item(b: dict, i: dict) -> None:
    """Fold an item into an existing block: replace (title / done means) or add to it."""
    if i.get("replace"):
        b["title"] = str(i["title"])[:160]
        b["done_means"] = i.get("done_means") or b["done_means"]
        if i.get("link"):
            b["link"] = _link(i["link"])
    else:
        b["title"] = f"{b['title']} + {i['title']}"[:170]
        if i.get("done_means"):
            b["done_means"] = f"{b['done_means']}; {i['done_means']}"
    b["extra"] = list(b.get("extra") or []) + list(i.get("extra") or [])
    if i.get("auto"):
        b["auto"] = i["auto"]
    b.setdefault("items", []).append(i["id"])


def place(person: str, blocks: list[dict], at: dict | None = None) -> list[dict]:
    """Fit blocks into the person's windows in priority order; the daily part stops at the cap. Weekly / monthly blocks go on the
    shared afternoon timeline (`at`, the same slot on both calendars for a shared block) or right after the person's windows;
    the check-in is always last at CHECK_AT (18:30)."""
    at = at or {}
    p = PEOPLE[person]
    fixed = [b for b in blocks if b.get("at")]           # one-off items with their own time
    tops = [b for b in blocks if b["prio"] == 0 and not b.get("at")]   # "top of the list": just before the first window
    blocks = [b for b in blocks if b not in fixed and b not in tops]
    daily = [b for b in sorted(blocks, key=lambda b: b["prio"]) if b["prio"] < 5 and b["id"] not in ("study", "src-urgent")]
    study = [b for b in blocks if b["id"] == "study"]   # study is always kept (10-15 min, outside the cap)
    extra = [b for b in sorted(blocks, key=lambda b: b["prio"]) if b["prio"] >= 5]
    first = datetime.strptime(p["windows"][0][0], "%H:%M")
    for b in reversed(tops):
        b["start"] = first - timedelta(minutes=b["minutes"])
        b["end"] = first
        first = b["start"]
    for b in fixed:
        b["start"] = datetime.strptime(b["at"], "%H:%M")
        b["end"] = b["start"] + timedelta(minutes=b["minutes"])
    used, kept = 0, []
    for b in daily:
        if used + b["minutes"] > p["cap"]:
            b["minutes"] = max(10, p["cap"] - used) if p["cap"] - used >= 10 else 0
        if b["minutes"]:
            kept.append(b)
            used += b["minutes"]
    kept = sorted(kept + [b for b in blocks if b["id"] == "src-urgent"], key=lambda b: b["prio"]) + study   # srcurgent-1108: outside the cap
    slots = [[datetime.strptime(a, "%H:%M"), datetime.strptime(z, "%H:%M")] for a, z in p["windows"]]
    placed = []
    for b in kept:
        for s in slots:
            if s[0] + timedelta(minutes=b["minutes"]) <= s[1]:
                b["start"], b["end"] = s[0], s[0] + timedelta(minutes=b["minutes"])
                s[0] = b["end"]
                placed.append(b)
                break
    t = max(s[0] for s in slots)
    t = max(t, datetime.strptime("14:30" if person == "Vincent" else "11:30", "%H:%M"))
    for b in extra:
        if b["id"] in at:
            b["start"] = at[b["id"]]
        else:
            b["start"] = t
            t = b["start"] + timedelta(minutes=b["minutes"])
        b["end"] = b["start"] + timedelta(minutes=b["minutes"])
        placed.append(b)
    ck = {"id": "checkin", "title": "Evening check-in: tick what you did", "minutes": 5,
          "done_means": "the check-in is saved in the Daily Planner", "link": DASH + "#day/evening",
          "prio": 9, "subject": "checkin", "start": datetime.strptime(_CHECK_BY.get(person, CHECK_AT), "%H:%M")}
    ck["end"] = ck["start"] + timedelta(minutes=5)
    placed.append(ck)
    for i, (a, z) in enumerate(_SELL_AT.get(person) or []):   # sell-1113 (R-SELL-SHIFTS): the COS's sales shifts, fixed times
        s0, e0 = datetime.strptime(a, "%H:%M"), datetime.strptime(z, "%H:%M")
        placed.append({"id": f"sell-{i + 1}", "title": "Sales shift: chat fans + whales, send PPVs",
                       "minutes": int((e0 - s0).total_seconds() // 60),
                       "done_means": "the shift is worked in the chat app; today's NET shows on the War Room Sales desk",
                       "link": DASH + "#day", "prio": 1, "subject": f"sell-{i + 1}", "start": s0, "end": e0})
    placed += tops + fixed
    for b in placed:
        b["start"], b["end"] = b["start"].strftime("%H:%M"), b["end"].strftime("%H:%M")
        b["card_title"] = _card_title(b)
    return sorted(placed, key=lambda b: b["start"])


_CHECK_BY: dict = {}
_SELL_AT: dict = {}   # sell-1113: the COS's sales shifts (PLAN_TIMES sell=, Vincent's line)
_SRC_AT: dict = {}   # srcurgent-1108: the COS's time for the URGENT sourcing block (PLAN_TIMES sources=HH:MM, Vincent's line)


def _source_urgent() -> dict:
    """srcurgent-1108: the sourcing bottleneck read (core/source_urgent.py); {} when it cannot be read (never stops a plan)."""
    try:
        import source_urgent as SU
        return SU.status("Vincent")
    except Exception:  # noqa: BLE001
        return {}


def _urgent_block(su: dict, at: str | None = None) -> dict:
    b = _blk("src-urgent", su.get("title") or "URGENT: Get more sources / approve more Reels", URGENT_MIN, URGENT_DM, "sourcing", 1.5,
             subject="src-urgent")
    b["extra"], b["sig"] = list(su.get("extra") or []), su.get("sig")
    if at:
        b["at"] = at
    return b


def build(day: date, now: datetime | None = None) -> dict:
    """[PC Claude 2026-11-07] The COS sets Vincent's times and Rosie (or the COS) Elle's, from their real calendars
    (core/plan_times.py; Vincent: "Nah we need cos and rosie to plan it"). Without a line the built-in windows, CHECK_AT and
    AFTERNOON stay. A bad or missing times file never stops the plan."""
    global AFTERNOON
    saved = {p: list(PEOPLE[p]["windows"]) for p in PEOPLE}
    saved_aft = AFTERNOON
    try:
        try:
            import plan_times as PT
            for person in PEOPLE:
                t = PT.times(person, day) or {}
                if t.get("windows"):
                    PEOPLE[person]["windows"] = [tuple(w) for w in t["windows"]]
                if t.get("checkin"):
                    _CHECK_BY[person] = t["checkin"]
                if person == "Vincent" and t.get("meetings"):
                    AFTERNOON = t["meetings"]
                if person == "Vincent" and t.get("sources"):
                    _SRC_AT[person] = t["sources"]   # srcurgent-1108: the COS times the URGENT sourcing block
                if person == "Vincent" and t.get("sell"):
                    _SELL_AT[person] = [tuple(w) for w in t["sell"]]   # sell-1113
        except Exception:  # noqa: BLE001
            pass
        return _build_core(day, now)
    finally:
        for p, w in saved.items():
            PEOPLE[p]["windows"] = w
        _CHECK_BY.clear()
        _SRC_AT.clear()
        _SELL_AT.clear()
        AFTERNOON = saved_aft


def _build_core(day: date, now: datetime | None = None) -> dict:
    now = now or _now()
    plans = _load(PLANS, {}) or {}
    raw = {person: blocks_for(person, day, now, plans) for person in PEOPLE}
    # afternoon timeline from 14:30 ICT (right after Vincent's afternoon window): weekly / monthly blocks in a fixed order; a shared
    # block (in both people's lists) gets the same slot on both calendars, sized to the longer of the two
    t, at = datetime.strptime(AFTERNOON, "%H:%M"), {}
    for bid in AFTERNOON_ORDER:
        mins = [b["minutes"] for bl in raw.values() for b in bl if b["id"] == bid]
        if mins:
            at[bid] = t
            t += timedelta(minutes=max(mins))
    people = {}
    for person in PEOPLE:   # daycaps-1122 (R-DAY-PLAN): Top 3 + ONE workflow block + capped tasks >= 30 min, the rest spread / Later
        shaped = None
        try:
            import day_shape as DS
            if DS.enabled():
                shaped = DS.plan_today(person, day, raw[person], now)
        except Exception:  # noqa: BLE001  the day still builds the old way
            shaped = None
        people[person] = shaped if shaped is not None else place(person, raw[person], at)
    try:   # clock-1121: a person's own move or wake time (War Map clock, core/week_clock.py) wins over the planner's time
        import week_clock as WC
        for person, blocks in people.items():
            if WC.apply_blocks(person, day, blocks, WC.planned_wake(person, day)):
                blocks.sort(key=lambda b: str(b.get("start") or ""))
    except Exception:  # noqa: BLE001  the plan never breaks over the clock
        pass
    return {"date": day.isoformat(), "built_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "people": people}


# ------------------------------------------------------------------------------------------------ board
def _details(day: date, b: dict) -> str:
    extra = (str(b["info"]) + "\n" if b.get("info") else "") + "".join(x + "\n" for x in b.get("extra") or [])
    shared = " · same slot on both calendars (CEO + COO)" if b["id"] in ("w-review", "w-pulse", "w-accounts", "m-review") else ""
    return (f"Done means: {b['done_means']}\n{extra}Open: {b['link']}\n"
            f"Day plan {day:%a %b %-d} · {b['start']}-{b['end']} ICT{shared} · hole.fm day planner ({WORDS}).")[:2000]


def _wp_update(card_id: str, patch: dict, why: str) -> dict:
    import hashlib
    import auto_verdict as AV
    import work_planning as WP
    rid = f"dayplan-upd-{card_id}-{hashlib.sha1(json.dumps(patch, sort_keys=True).encode()).hexdigest()[:12]}"
    for attempt in range(6):
        try:
            return AV._apply(WP, "update", task_id=card_id, patch=patch, request_id=rid, reason=why[:500])
        except WP.WorkPlanningError as exc:
            if "revision" in str(exc).lower() or "changed" in str(exc).lower():
                import time
                time.sleep(8)
                continue
            if "request" in str(exc).lower() and "conflict" in str(exc).lower():
                return {}
            raise
    return {}


def _wp_create(person: str, day: date, b: dict) -> str | None:
    import auto_verdict as AV
    import work_planning as WP
    rid = f"dayplan-{day.isoformat()}-{PEOPLE[person]['owner']}-{b['id']}"
    _wp, _rev, tasks = AV._board()
    hit = next((t for t in tasks.values() if t.get("source_key") == f"manual:{rid}"), None)
    if hit:
        return hit["id"]
    patch = {"kind": "custom", "owner": PEOPLE[person]["owner"], "title": b["card_title"], "details": _details(day, b),
             "scheduled_date": day.isoformat(), "links": {}}
    for attempt in range(6):
        try:
            r = AV._apply(WP, "create", patch=patch, request_id=rid, reason=f"day planner ({WORDS})"[:500])
            return r["task"]["id"]
        except WP.WorkPlanningError as exc:
            if "revision" in str(exc).lower() or "changed" in str(exc).lower():
                import time
                time.sleep(10)
                continue
            raise
    return None


def _wp_status(card_id: str, status: str, evidence: str) -> dict:
    import auto_verdict as AV
    import work_planning as WP
    patch = {"status": status}
    if status == "done":
        patch["done_evidence"] = evidence[:4000]
    for attempt in range(6):
        try:
            return AV._apply(WP, "status", task_id=card_id, patch=patch, request_id=f"dayplan-{status}-{card_id}-{int(_now().timestamp())}",
                             reason=evidence[:500])
        except WP.WorkPlanningError as exc:
            if "revision" in str(exc).lower() or "changed" in str(exc).lower():
                import time
                time.sleep(8)
                continue
            if "already" in str(exc).lower() or "same" in str(exc).lower():
                return {}
            raise
    return {}


_STATES = {"mtime": None, "map": {}, "tasks": []}


def _board_raw() -> list[dict]:
    """The board's cards, read straight from the file (WP.view takes ~9 s; this is ~0.2 s and cached until the file changes)."""
    p = STATE / "work_planning.json"
    try:
        m = p.stat().st_mtime
        if _STATES["mtime"] != m:
            d = json.loads(p.read_text(encoding="utf-8"))
            ts = [t for t in d.get("tasks") or [] if isinstance(t, dict)]
            _STATES.update(mtime=m, tasks=ts, map={t.get("id"): t.get("status") for t in ts})
    except (OSError, ValueError):
        pass
    return _STATES["tasks"]


def _card_states(ids: list[str]) -> dict:
    _board_raw()
    return {i: _STATES["map"].get(i) for i in ids if i}


# ------------------------------------------------------------------------------------------------ one list with Self
# Self's list for the day = every board card owned by ceo / coo dated that day (Self imports them; a company task made in Self is
# pushed to the board by Self itself, "Made in Self Transcendence"). So the planner's day list shows those cards too, under the
# block they belong to (or "Also on your list"), never as a second copy: one card, one state, ticks either side.
_DEFAULT_DM = ("Complete this work in hole.fm Marketing.", "Marketing closes this by itself when it is done.")


def _card_done_means(t: dict) -> str | None:
    det = str(t.get("details") or "").strip()
    for line in det.splitlines():
        if line.lower().startswith("done means:"):
            return line.split(":", 1)[1].strip() or None
    if t.get("done_checks"):
        return "; ".join(str(c.get("text") if isinstance(c, dict) else c) for c in t["done_checks"])[:300]
    if str(t.get("source_key") or "").startswith("manual:self-co-"):
        return None if (not det or det in _DEFAULT_DM) else det.splitlines()[0][:300]
    return None   # other cards: only an explicit "Done means:" line counts (their first line is usually a reference, not a goal)


def _guess_link(person: str, title: str) -> str:
    import re
    t = title.lower()
    page = PEOPLE[person]["page"]
    for pat, link in ((r"handle|creator|source", "sourcing"), (r"needs vincent|decision|question", HOLEBOT_DECISIONS),
                      (r"story|carousel|approv", HOLEBOT_DECISIONS), (r"review|pulse|week", "week"),
                      (r"fb\d|facebook|adspower|account|login|setup|warm", "conquer/coo")):
        if re.search(pat, t):
            return link if link.startswith("https://") else DASH + "#" + link
    return DASH + "#" + page


def _home_block(person: str, t: dict, ids: set) -> str | None:
    import re
    title, sk = str(t.get("title") or "").lower(), str(t.get("source_key") or "")
    ask = "v230-pb" in sk or "v230-tri" in sk or title.startswith(("needs vincent", "decisions today"))
    if person == "Vincent":
        rules = (("decide", ask), ("source", bool(re.search(r"handle|creator|source", title))))
    else:
        rules = (("approvals", ask or bool(re.search(r"story|carousel|approv", title))),
                 ("ops", bool(re.search(r"\bfb\d|facebook|adspower|account|login|setup|warm|spare", title))))
    return next((bid for bid, hit in rules if hit and bid in ids), None)


def attached(person: str, day: date, blocks: list[dict]) -> dict:
    """The person's other open cards for the day (and up to 7 days overdue) grouped under the planner block they belong to."""
    owner = PEOPLE[person]["owner"]
    ids = {b["id"] for b in blocks}
    mine = {b.get("card") for b in blocks}
    lo, d = (day - timedelta(days=7)).isoformat(), day.isoformat()
    out = {"by_block": {}, "more": []}
    for t in _board_raw():
        sd, sk = str(t.get("scheduled_date") or ""), str(t.get("source_key") or "")
        if (t.get("owner") != owner or t.get("status") not in OPEN + ("done",) or not sd or sd > d or sd < lo
                or sk.startswith("manual:dayplan-") or t.get("id") in mine):
            continue
        if t.get("status") == "done" and sd != d:
            continue   # yesterday's finished cards are not today's list
        row = {"card": t["id"], "title": str(t.get("title") or "")[:200], "status": t.get("status"), "done": t.get("status") == "done",
               "self": sk.startswith("manual:self-co-"), "since": sd if sd != d else None,
               "done_means": _card_done_means(t), "link": _guess_link(person, str(t.get("title") or ""))}
        home = _home_block(person, t, ids)
        (out["by_block"].setdefault(home, []) if home else out["more"]).append(row)
    out["more"].sort(key=lambda r: (not r["self"], r["since"] or "9", r["title"]))
    return out


# ------------------------------------------------------------------------------------------------ morning / evening
def _md(plan: dict, blockers: dict) -> str:
    lines = [f"# Day plan {plan['date']} (hole.fm day planner)", "",
             "Built by hole.fm (no model calls). The COS owns it: adjust any block by editing / adding board cards for ceo / coo; "
             "other ceo / coo cards show in the Daily Planner panel only: Vincent's and Elle's Self lists and calendars get only these "
             "blocks (R-ONE-SCHEDULER).", ""]
    day = date.fromisoformat(plan["date"])
    for person, blocks in plan["people"].items():
        lines.append(f"## {person}")
        att = attached(person, day, blocks)
        for b in blocks:
            lines.append(f"- {b['start']}-{b['end']} · {b['title']} ({b['minutes']} min) — done means: {b['done_means']} — {b['link']}")
            lines += [f"  - {x}" for x in b.get("extra") or []]
            lines += [f"  - card: {r['title']} ({r['status']})" for r in att["by_block"].get(b["id"]) or []]
        if att["more"]:
            lines.append("- Also on the list today (board / Self cards): " + "; ".join(
                f"{r['title']} ({r['status']}{', from Self' if r['self'] else ''})" for r in att["more"][:12]))
        lines.append("")
    if blockers:
        lines.append("## Yesterday's check-in: what blocked them (make each a card with a default)")
        for person, txt in blockers.items():
            lines.append(f"- {person}: {txt}")
        lines.append("")
    try:   # daily-mits-1108 (R-DAILY-MITS): today's MITs, the COS owns Vincent's and Rosie owns Elle's
        import daily_mits as DM
        lines += DM.md_lines(plan["date"])
    except Exception:  # noqa: BLE001  never stops the plan
        pass
    return "\n".join(lines)


def _oneoff(day: date, blockers: dict) -> None:
    p = STATE / "wake_oneoff.json"
    d = _load(p, {}) or {}
    tasks = d.setdefault("tasks", [])
    key = f"dayplan-{day.isoformat()}"
    if any(t.get("key") == key for t in tasks):
        return
    note = ("Today's plan for Vincent + Elle: /data/OpenBot/Shared/holefm-sync/state/day_plan.md. Adjust via ceo/coo board cards"
            + ("; turn yesterday's check-in blockers into cards with defaults." if blockers else "."))
    tasks.append({"key": key, "bot": "chief", "ref": f"day plan {day.isoformat()}", "account": "Vincent + Elle", "note": note[:200]})
    d["tasks"] = tasks[-200:]
    _save(p, d)


def _daily_mits(day: date) -> dict:
    """daily-mits-1108 (R-DAILY-MITS; Vincent 2026-11-08 "why is today mit not planned itself? did the COS miss it and Rosie miss
    it?"): with the 06:30 plan (and the 10-min refresh as catch-up), a person with no MIT today gets up to 3 written into their Self
    MITs by their planner bot's name (the COS: Vincent, Rosie: Elle). Never overwrites MITs the person set. core/daily_mits.py."""
    try:
        import daily_mits as DM
        return DM.morning(day.isoformat())
    except Exception as exc:  # noqa: BLE001  never stops the plan
        return {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}


def plan(day: date | None = None, dry: bool = False, force: bool = False) -> dict:
    now = _now()
    day = day or _ict_day(now)
    if not dry:   # Coder 2026-11-12: dated notice cards past their date close themselves (notice_cards.py); never blocks the plan
        try:
            import notice_cards as NC
            NC.sweep(dry=False, max_seconds=240)
        except Exception:  # noqa: BLE001
            pass
    try:   # [PC Claude 2026-11-07] newest PLAN_TIMES lines from the COS / Rosie before building
        import plan_times as PT
        PT.apply_from_acks(replan=False)
    except Exception:  # noqa: BLE001
        pass
    have = ((_load(PLANS, {}) or {}).get("days") or {}).get(day.isoformat())
    if have and not dry and not force:
        # already planned (the cards are on Self): keep it as it is, so Self and the dashboard show the same blocks
        return {"date": day.isoformat(), "kept": True, "people": have}
    built = build(day, now)
    if dry:
        return built
    with _LOCK, _PlanLock():
        plans = _load(PLANS, {}) or {}
        prev = (plans.get("days") or {}).get(day.isoformat()) or {}
        for person, blocks in built["people"].items():
            old = {b["id"]: b for b in (prev.get(person) or [])}
            for b in blocks:
                if old.get(b["id"], {}).get("card"):
                    b["card"] = old[b["id"]]["card"]
                    continue
                b["card"] = _wp_create(person, day, b)
            st = plans.setdefault("study", {}).setdefault(person, [])
            for b in blocks:
                if b["subject"].startswith("study:") and b["subject"][6:] not in st:
                    st.append(b["subject"][6:])
        plans.setdefault("days", {})[day.isoformat()] = built["people"]
        plans["days"] = dict(sorted(plans["days"].items())[-21:])
        _save(PLANS, plans)
    if day == _ict_day(now):
        built["mits"] = _daily_mits(day)   # daily-mits-1108: before day_plan.md, which lists them
    ck = _load(CHECKINS, {}) or {}
    yday = (day - timedelta(days=1)).isoformat()
    blockers = {p: (ck.get(yday) or {}).get(p, {}).get("blocked") for p in PEOPLE if (ck.get(yday) or {}).get(p, {}).get("blocked")}
    _save(MD, _md(built, blockers))
    _oneoff(day, blockers)
    handle_health(now)
    try:   # daycaps-1122: planner_doctor self-test (both people, next 7 days) + one "week is full" card per person per week
        import day_shape as DS
        if DS.enabled():
            st = DS.self_test(day)
            for person, r in (st.get("people") or {}).items():
                DS.decision_cards(person, day, r.get("decisions") or [])
    except Exception:  # noqa: BLE001  never stops the plan
        pass
    return built


def _slot(person: str, blocks: list[dict], b: dict) -> None:
    """A time for an item added to a day that is already planned: its own time, top of the list, else the first free gap inside
    the person's windows, else after their last block."""
    fmt = "%H:%M"
    p = PEOPLE[person]
    if b.get("at"):
        s = datetime.strptime(b["at"], fmt)
    elif b["prio"] == 0:
        s = min([datetime.strptime(p["windows"][0][0], fmt)] + [datetime.strptime(x["start"], fmt) for x in blocks
                 if x["id"] != "checkin"]) - timedelta(minutes=b["minutes"])
    else:
        busy = sorted((datetime.strptime(x["start"], fmt), datetime.strptime(x["end"], fmt)) for x in blocks if x["id"] != "checkin")
        s = None
        for a, z in p["windows"]:
            t, z = datetime.strptime(a, fmt), datetime.strptime(z, fmt)
            for bs, be in busy:
                if be <= t or bs >= z:
                    continue
                if bs - t >= timedelta(minutes=b["minutes"]):
                    break
                t = max(t, be)
            if t + timedelta(minutes=b["minutes"]) <= z:
                s = t
                break
        if s is None:
            s = max([be for _, be in busy] or [datetime.strptime(p["windows"][-1][1], fmt)])
    e = s + timedelta(minutes=b["minutes"])
    b["start"], b["end"] = s.strftime(fmt), e.strftime(fmt)
    b["card_title"] = _card_title(b)


def _auto_done(check: str, since: datetime) -> str | None:
    """Evidence that an item finished by itself, or None. holebot_mcp_signin = a new hole.fm OAuth consent from the HoleBot app
    (client holefm-openbot) after the item was added (read-only look at the MCP grant store)."""
    if check != "holebot_mcp_signin":
        return None
    import sqlite3
    try:
        c = sqlite3.connect("file:/opt/hole-mcp/private/oauth-grants.sqlite?mode=ro", uri=True, timeout=5)
        r = c.execute("select a.at, a.grant_id from oauth_audit a join grants g on g.id = a.grant_id where g.client_id = 'holefm-openbot' "
                      "and a.event = 'consented' and g.revoked = 0 and a.at >= ? order by a.at desc limit 1", (since.timestamp(),)).fetchone()
        c.close()
    except sqlite3.Error:
        return None
    if not r:
        return None
    at = datetime.fromtimestamp(r[0], timezone.utc).astimezone(ICT)
    return f"hole.fm saw the HoleBot app sign in (OAuth consent {at:%b %-d %H:%M} ICT, grant {str(r[1])[:8]}); the COS can read hole.fm cards."


def refresh(day: date | None = None, dry: bool = False) -> dict:
    """Every 10 min: fold new one-off items into a day that is already planned (merge -> the card's title / details update, so the
    Self copy follows; own item -> a new card in a free slot), run the auto checks, rewrite day_plan.md."""
    now = _now()
    day = day or _ict_day(now)
    out = {"date": day.isoformat(), "applied": [], "auto_done": []}
    with _LOCK, _PlanLock():
        plans = _load(PLANS, {}) or {}
        today = (plans.get("days") or {}).get(day.isoformat())
        if not today:
            return out   # the morning plan folds in that day's items when it is built
        done_ids = {i for bl in today.values() for b in bl for i in (b.get("items") or []) + ([b["item"]] if b.get("item") else [])}
        changed = False
        for i in _items(day):
            if i["id"] in done_ids or i.get("person") not in today:
                continue
            blocks = today[i["person"]]
            tgt = next((b for b in blocks if b["id"] == i.get("merge_into")), None) if i.get("merge_into") else None
            how = None
            if not tgt and any(b.get("shape") for b in blocks):   # daycaps-1122: a shaped day takes new items through the cap
                try:
                    import day_shape as DS
                    how, hit = DS.admit(i["person"], day, i, blocks)
                except Exception:  # noqa: BLE001
                    how, hit = "skip", None
                if how == "attach":   # already on today's plan as a task: the item ticks it, no second card
                    hit.setdefault("items", []).append(i["id"])
                    out["applied"].append(i["id"])
                    changed = True
                    continue
                if how == "skip":     # a bot's item (Later), over the cap, or planned on another day (the forward plan shows it)
                    continue
                i = {**i, "minutes": max(int(i.get("minutes") or 0), DS.caps()["min_block"])}
            if tgt:
                _merge_item(tgt, i)
                tgt["card_title"] = _card_title(tgt)
                if not dry and tgt.get("card"):
                    _wp_update(tgt["card"], {"title": tgt["card_title"], "details": _details(day, tgt)}, f"day planner: one-off item {i['id']}")
            else:
                b = _item_block(i)
                if any(x.get("shape") for x in blocks):
                    import day_shape as DS
                    b.update(shape="task", key=DS.item_key(i), source=DS.source_of(i.get("by")))
                    if how == "insert":   # planflow-1122: a bot's bottleneck task, today's one insert (outside the cap)
                        b["insert"] = True
                _slot(i["person"], blocks, b)
                if not dry:
                    b["card"] = _wp_create(i["person"], day, b)
                blocks.append(b)
                blocks.sort(key=lambda x: x["start"])
            out["applied"].append(i["id"])
            changed = True
        try:   # srcurgent-1108 (R-SOURCE-URGENT): today's URGENT sourcing block follows the live read
            changed = _urgent_sync(day, today, out, dry) or changed
        except Exception as exc:  # noqa: BLE001  never stops the refresh
            out["urgent_error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
        if changed and not dry:
            _save(PLANS, plans)
    # auto checks (a card done here closes the Self copy too)
    added = {i["id"]: i.get("added_at") for i in _items(day)}
    for person, blocks in today.items():
        for b in blocks:
            if not b.get("auto") or not b.get("card") or _card_states([b["card"]]).get(b["card"]) == "done":
                continue
            src = (b.get("items") or [b.get("item")])[-1]
            since = _ts(added.get(src)) or datetime.combine(day, dtime(0), ICT)
            ev = _auto_done(b["auto"], since)
            if ev:
                out["auto_done"].append({"person": person, "block": b["id"], "evidence": ev})
                if not dry:
                    _wp_status(b["card"], "done", ev)
    if not dry:
        if day == _ict_day(now):
            out["mits"] = _daily_mits(day)   # daily-mits-1108: catch-up (once a day; retried while Self did not take them)
        ck = _load(CHECKINS, {}) or {}
        yday = (day - timedelta(days=1)).isoformat()
        blockers = {p: (ck.get(yday) or {}).get(p, {}).get("blocked") for p in PEOPLE if (ck.get(yday) or {}).get(p, {}).get("blocked")}
        _save(MD, _md({"date": day.isoformat(), "people": today}, blockers))
    return out


def _urgent_sync(day: date, today: dict, out: dict, dry: bool) -> bool:
    """srcurgent-1108 (R-SOURCE-URGENT): every 10 min, today's URGENT sourcing block follows the live read.
    Short and no block yet -> add it (the COS's sources= time, else the first free gap in Vincent's windows) with its card.
    Short and the numbers moved -> new extra lines (and the card's details). Back above target and not ticked -> the card is
    cancelled ("supply back above target") and the block leaves today's plan: the item goes away by itself. Not measured -> as is."""
    blocks = today.get("Vincent")
    if blocks is None:
        return False
    su = _source_urgent()
    if not su.get("measured"):
        return False
    b = next((x for x in blocks if x["id"] == "src-urgent"), None)
    if su.get("short"):
        if b is None:
            t = {}
            try:
                import plan_times as PT
                t = PT.times("Vincent", day) or {}
            except Exception:  # noqa: BLE001
                pass
            b = _urgent_block(su, t.get("sources"))
            # the COS's windows for the day (refresh runs outside build(), so they are applied here); added during the day, the
            # block starts after now, never in the past
            saved = list(PEOPLE["Vincent"]["windows"])
            try:
                wins = [tuple(w) for w in (t.get("windows") or saved)]
                if day == _ict_day(_now()):
                    nm = _now().astimezone(ICT)
                    cut = f"{nm + timedelta(minutes=(5 - nm.minute % 5) % 5):%H:%M}"
                    wins = [(max(a, cut), z) for a, z in wins if z > max(a, cut)] or wins
                PEOPLE["Vincent"]["windows"] = wins
                _slot("Vincent", blocks, b)
            finally:
                PEOPLE["Vincent"]["windows"] = saved
            if not dry:
                b["card"] = _wp_create("Vincent", day, b)
                if b["card"] and _card_states([b["card"]]).get(b["card"]) == "cancelled":   # short again the same day
                    _wp_status(b["card"], "planned", "Source Reels are short again (R-SOURCE-URGENT): the URGENT item is back on today's plan.")
            blocks.append(b)
            blocks.sort(key=lambda x: x["start"])
            out["urgent"] = f"added {b['start']}-{b['end']}"
            return True
        if b.get("sig") != su.get("sig"):
            b["extra"], b["sig"] = list(su.get("extra") or []), su.get("sig")
            if not dry and b.get("card"):
                _wp_update(b["card"], {"details": _details(day, b)}, "day planner: live sourcing numbers (R-SOURCE-URGENT)")
            out["urgent"] = "numbers updated"
            return True
        return False
    if b is None:
        return False
    state = _card_states([b["card"]]).get(b["card"]) if b.get("card") else None
    ticked = ((((_load(CHECKINS, {}) or {}).get(day.isoformat()) or {}).get("Vincent") or {}).get("blocks") or {}).get("src-urgent") is True
    if state == "done" or ticked:
        return False   # done today stays on today's list as done
    if not dry and b.get("card") and state != "cancelled":
        _wp_status(b["card"], "cancelled", "Source supply is back above target (R-SOURCE-URGENT): the URGENT sourcing item is off today's plan.")
    blocks.remove(b)
    out["urgent"] = "removed: supply back above target"
    return True


def add_item(person: str, day: date, title: str, minutes: int = 10, done_means: str = "", link: str = "", rank=None,
             at: str | None = None, merge_into: str | None = None, replace: bool = False, extra: list | None = None,
             auto: str | None = None, note: str = "", by: str = "") -> dict:
    """Add a one-off item (the planner folds it in at its next plan / refresh run)."""
    import hashlib
    if person not in PEOPLE:
        raise ValueError("person must be Vincent or Elle")
    it = {"id": hashlib.sha1(f"{person}|{day}|{title}|{merge_into}".encode()).hexdigest()[:10], "person": person, "day": day.isoformat(),
          "title": title, "minutes": int(minutes), "done_means": done_means, "link": link, "added_at": _now().strftime("%Y-%m-%dT%H:%M:%SZ"),
          "by": by or "PC Claude"}
    for k, v in (("rank", rank), ("at", at), ("merge_into", merge_into), ("replace", replace), ("extra", extra), ("auto", auto), ("note", note)):
        if v:
            it[k] = v
    with _PlanLock():
        d = _load(ITEMS, {}) or {}
        rows = [r for r in d.get("items") or [] if r.get("id") != it["id"]]
        rows.append(it)
        d["items"] = rows[-500:]
        d["help"] = ("One-off day items. Fields: person, day, title, minutes, done_means, link (dashboard hash or URL), rank 'top' or a "
                     "number (0 top .. 4 study), at 'HH:MM', merge_into a block id (decide, source, unblock, ops, approvals, qc, study), "
                     "replace true to rewrite that block, extra [lines], auto (holebot_mcp_signin), off true to drop. Applied within 10 min.")
        _save(ITEMS, d)
    return it


def evening(day: date | None = None, dry: bool = False) -> dict:
    now = _now()
    day = day or _ict_day(now)
    with _PlanLock():
        return _evening(day, now, dry)


def _evening(day: date, now: datetime, dry: bool) -> dict:
    plans = _load(PLANS, {}) or {}
    today = (plans.get("days") or {}).get(day.isoformat()) or {}
    ck = (_load(CHECKINS, {}) or {}).get(day.isoformat()) or {}
    ids = [b.get("card") for bl in today.values() for b in bl if b.get("card")]
    states = _card_states(ids)
    out = {"date": day.isoformat(), "people": {}}
    rolled = plans.setdefault("rolled", {})
    for person, blocks in today.items():
        ticks = (ck.get(person) or {}).get("blocks") or {}
        prev = rolled.get(person) or {}
        rp = rolled[person] = {b["subject"]: prev[b["subject"]] for b in blocks if b["subject"] in prev}   # only today's blocks carry
        att = attached(person, day, blocks)
        res = []
        # tasks Vincent / Elle made in Self for today (company tasks; Self pushes them to the board): same rules as blocks, but a
        # not-done one moves to tomorrow (its Self copy moves with it) instead of being cancelled
        for r in [r for rows in att["by_block"].values() for r in rows] + att["more"]:
            if not r["self"]:
                continue
            subj = "self:" + r["card"]
            if r["done"]:
                continue
            rp[subj] = prev.get(subj, 0) + 1
            res.append({"id": subj, "done": False})
            if not dry:
                _wp_update(r["card"], {"scheduled_date": (day + timedelta(days=1)).isoformat()},
                           f"Not done on {day.isoformat()}: moved to tomorrow (day planner, same rule as the day's blocks).")
            if rp[subj] >= 2 and not dry:
                import auto_verdict as AV
                AV._card("custom", "chief", f"{person}'s Self task rolled 2 days: {r['title']}"[:200],
                         f"{WORDS}. {person} added '{r['title']}' in Self and it has not been done for 2 days"
                         + (f" (done means: {r['done_means']})" if r.get("done_means") else " (no done-means written)")
                         + f". Ask what blocks it, or drop it. Default: it stays on {person}'s list and you check in by "
                         f"{(day + timedelta(days=2)).isoformat()}.", "", f"dayplan-rolled-{person}-{subj}-{day.isoformat()}", True, links_ok=False, notice=True)
        shaped = any(b.get("shape") for b in blocks)
        for b in blocks:
            done = states.get(b.get("card")) == "done" or ticks.get(b["id"]) is True
            if b.get("shape") == "flow" and not done and b.get("steps"):   # the workflow block = every step ticked
                done = all(ticks.get(st_.get("id")) is True for st_ in b["steps"] if st_.get("id") != "checkin")
            res.append({"id": b["id"], "done": done})
            if shaped:   # daycaps-1122 (R-CHECKIN): routine steps do not roll; a task carried 2 days -> ONE COS / Rosie card (day_shape.carry)
                rp.pop(b["subject"], None)
                if done:
                    if b.get("card") and states.get(b["card"]) != "done" and not dry:
                        _wp_status(b["card"], "done", f"Ticked done in {person}'s Daily Planner {day.isoformat()}.")
                    if str(b.get("note") or "").startswith("weektask:") and not b.get("item") and not dry:
                        try:   # a Week Board task planned without a day item (last week's) is ticked on its own week
                            import week_targets as WT
                            WT.save(person, {"op": "tick", "week": b.get("wt_week"), "id": b["note"].split(":", 1)[1].split()[0]}, day)
                        except Exception:  # noqa: BLE001
                            pass
                elif b["id"] != "checkin" and not dry and b.get("card") and states.get(b["card"]) not in ("done", "cancelled"):
                    _wp_status(b["card"], "cancelled", f"Not done on {day.isoformat()}: the planner puts it on the next day with room (day planner).")
                continue
            if done:
                rp.pop(b["subject"], None)
                if b.get("card") and states.get(b["card"]) not in ("done",) and not dry:
                    _wp_status(b["card"], "done", f"Ticked done in {person}'s dashboard check-in {day.isoformat()}.")
                continue
            if b["id"] == "checkin":
                continue
            rp[b["subject"]] = rp.get(b["subject"], 0) + 1
            if not dry and b.get("card") and states.get(b["card"]) not in ("done", "cancelled"):
                _wp_status(b["card"], "cancelled", f"Not done on {day.isoformat()}: rolled to tomorrow's plan (day planner).")
            if rp[b["subject"]] >= 2 and not dry:
                import auto_verdict as AV
                AV._card("custom", "chief", f"{person}'s block rolled 2 days: {b['title']}"[:200],
                         f"{WORDS}. {person} has not done '{b['title']}' for 2 days (done means: {b['done_means']}). Ask what blocks it, "
                         f"or take it off their plan. Default: it stays on {person}'s plan and you check in with them by "
                         f"{(day + timedelta(days=2)).isoformat()}.", "", f"dayplan-rolled-{person}-{b['subject']}-{day.isoformat()}",
                         True, links_ok=False, notice=True)
        out["people"][person] = res
        if any(b.get("shape") for b in blocks):
            try:
                import day_shape as DS
                done_map = {r["id"]: r["done"] for r in res}
                out.setdefault("carried_cards", {})[person] = DS.carry(person, day, blocks, done_map, dry=dry)
            except Exception as exc:  # noqa: BLE001
                out.setdefault("errors", []).append(f"carry {person}: {type(exc).__name__}: {str(exc)[:160]}")
        try:   # ctrlfix-1107 (R-CHECKIN): Inbox items waiting 2+ days -> ONE COS card per person, each with its default
            import inbox as IB
            role = "ceo" if person == "Vincent" else "coo" if person == "Elle" else None
            if role:
                out.setdefault("inbox_rolled", {})[person] = (IB.rolled_card(role, live=not dry) or {}).get("id")
        except Exception as exc:  # noqa: BLE001
            out.setdefault("errors", []).append(f"inbox_rolled {person}: {type(exc).__name__}: {str(exc)[:160]}")
    if not dry:
        _save(PLANS, plans)
    return out


# ------------------------------------------------------------------------------------------------ machine check
_MC: dict = {"t": 0.0, "v": None}


def _age_text(h) -> str:
    if h is None:
        return "never"
    return f"{max(1, round(h * 60))} min" if h < 1 else f"{h:.0f} h" if h < 48 else f"{h / 24:.0f} days"


def machine_check(now: datetime | None = None) -> dict:
    """ctrlfix-1107 (Vincent 2026-11-07 "Yes, fix all"): the four machine numbers at the top of both Daily Planners: Production Reels
    this week vs plan, the Analyst source queue, the Pixel's last phone read, factory jobs blocked / failed in 24 h. state "bad" = red,
    "stale" = grey "not measured" (its input is too old, R-TRACKER), "ok". Read-only, cached 60 s."""
    import time as _time
    if _MC["v"] is not None and _time.time() - _MC["t"] < 60:
        return _MC["v"]
    now = now or _now()

    def age_h(v):
        d = _ts(v)
        return (now - d).total_seconds() / 3600 if d else None

    def stale(tid, label, href, why):
        return {"id": tid, "label": label, "value": "", "sub": why, "state": "stale", "word": "Not measured", "href": href,
                "say": f"{label}: not measured, {why}. Opens the page."}

    tiles = []
    # 1. Production Reels this week vs plan (core/volume_regulator.py, hourly)
    try:
        vr = _load(STATE / "volume_regulator.json", {}) or {}
        a = age_h(vr.get("at"))
        rows = [r for r in vr.get("rows") or [] if isinstance(r, dict) and r.get("stage") == "production"]
        if a is None or a > 3 or not rows:
            tiles.append(stale("production", "Production Reels this week", "#week",
                               f"the volume check is {_age_text(a)} old" if rows or a is None else "no Production row in the volume check"))
        else:
            plan = sum(int(r.get("plan") or 0) for r in rows)
            done = sum(int(r.get("posted_or_scheduled") or 0) for r in rows)
            posted = sum(int(r.get("posted") or 0) for r in rows)
            exp = sum(int(r.get("expected_by_now") or 0) for r in rows)
            per = ", ".join(f"{r.get('cluster')} {r.get('posted_or_scheduled')}/{r.get('plan')}" for r in rows)
            bad = done < exp
            tiles.append({"id": "production", "label": "Production Reels this week", "value": f"{done} / {plan}",
                          "sub": f"{posted} posted · {exp} due by now · {per}", "state": "bad" if bad else "ok",
                          "word": "Behind" if bad else "On pace", "href": "#week",
                          "say": f"Production Reels this week: {done} of {plan} planned are posted or scheduled ({posted} posted, {exp} due by now), "
                                 f"{'behind' if bad else 'on pace'}. Opens the Week page."})
    except Exception as exc:  # noqa: BLE001
        tiles.append(stale("production", "Production Reels this week", "#week", f"could not read ({type(exc).__name__})"))
    # 2. Analyst source queue (state/source_filter_queue.json: items waiting for the Analyst's video read)
    try:
        q = _load(STATE / "source_filter_queue.json", {}) or {}
        a = age_h(q.get("updated_at"))
        if a is None or a > 6:
            tiles.append(stale("queue", "Analyst source queue", "#sourcing", f"the queue file is {_age_text(a)} old"))
        else:
            pend = [x for x in q.get("items") or [] if isinstance(x, dict) and x.get("status") == "pending"]
            oldest = max((h for h in (age_h(x.get("queued_at")) for x in pend) if h is not None), default=None)
            bad = len(pend) > 40 or (oldest or 0) > 48
            tiles.append({"id": "queue", "label": "Analyst source queue", "value": f"{len(pend)} waiting",
                          "sub": f"oldest {_age_text(oldest)}" if pend else "nothing waiting", "state": "bad" if bad else "ok",
                          "word": "Backed up" if bad else "Moving", "href": "#sourcing",
                          "say": f"Analyst source queue: {len(pend)} source Reels waiting for the Analyst"
                                 + (f", the oldest for {_age_text(oldest)}" if pend else "") + f", {'backed up' if bad else 'moving'}. Opens Sourcing."})
    except Exception as exc:  # noqa: BLE001
        tiles.append(stale("queue", "Analyst source queue", "#sourcing", f"could not read ({type(exc).__name__})"))
    # 3. Pixel: last phone read (Account Status read by the Pixel, or the reader's last Reel read); R-PIXEL-FALLBACK at 6 h
    try:
        ing = _load(STATE / "pixel_reader_ingest.json", {}) or {}
        reads = [_ts(u.get("last_read")) for u in ing.get("users") or [] if isinstance(u, dict)]
        for p in (_load(STATE / "accounts.json", {}) or {}).get("profiles") or []:
            st = p.get("account_status") if isinstance(p, dict) and not (p.get("archived") or p.get("discarded") or p.get("retired")) else None
            if isinstance(st, dict) and str(st.get("source") or "").startswith("pixel"):
                reads.append(_ts(st.get("at")))
        newest = max((r for r in reads if r), default=None)
        hb = age_h(ing.get("received_at"))
        if hb is None or hb > 2:
            tiles.append(stale("pixel", "Pixel phone read", "#accounts", f"the PC uploader last reported {_age_text(hb)} ago"))
        else:
            h = age_h(newest)
            bad = h is None or h > 6
            tiles.append({"id": "pixel", "label": "Pixel phone read", "value": f"{_age_text(h)} ago" if h is not None else "never",
                          "sub": ("last " + newest.astimezone(ICT).strftime("%a %b %-d %H:%M ICT")) if newest else "no phone read on record",
                          "state": "bad" if bad else "ok", "word": "Silent" if bad else "Reading", "href": "#accounts",
                          "say": f"Pixel: last phone read {_age_text(h)} ago, {'silent, Elle sends screenshots instead' if bad else 'reading'}. Opens Accounts."})
    except Exception as exc:  # noqa: BLE001
        tiles.append(stale("pixel", "Pixel phone read", "#accounts", f"could not read ({type(exc).__name__})"))
    # 4. factory jobs blocked or failed in 24 h (bridge queue, read-only, not archived)
    try:
        import sqlite3
        db = sqlite3.connect("file:/var/lib/dot-bridge/queue.sqlite?mode=ro", uri=True, timeout=3)
        rows = dict(db.execute("select state, count(*) from jobs where state in ('blocked','failed') and archived_at is null "
                               "and updated_at > ? group by state", (now.timestamp() - 86400,)).fetchall())
        import job_failures as JF   # a render stopped on quality is back in Review -> Remakes, not stuck machinery (and never a Coder push)
        q = sum(1 for (res,) in db.execute("select result from jobs where state='failed' and archived_at is null and updated_at > ?",
                                           (now.timestamp() - 86400,)).fetchall() if JF.is_quality(res))
        db.close()
        b, f = int(rows.get("blocked") or 0), max(0, int(rows.get("failed") or 0) - q)
        tiles.append({"id": "jobs", "label": "Factory jobs, 24 h", "value": f"{b + f} stuck" if b + f else "0 stuck",
                      "sub": f"{b} blocked · {f} failed" + (f" · {q} in Review" if q else ""), "state": "bad" if b + f else "ok", "word": "Stuck" if b + f else "Clear",
                      "href": "#bridge", "say": f"Factory jobs in the last 24 hours: {b} blocked and {f} failed" + (f", {q} stopped on quality and went to Review" if q else "") + ". Opens the bridge jobs."})
    except Exception as exc:  # noqa: BLE001
        tiles.append(stale("jobs", "Factory jobs, 24 h", "#bridge", f"job queue unreadable ({type(exc).__name__})"))
    v = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "at_ict": now.astimezone(ICT).strftime("%H:%M ICT"), "tiles": tiles,
         "rule": "red = bad; grey = not measured (input stale, R-TRACKER)"}
    _MC.update(t=_time.time(), v=v)
    return v


# ------------------------------------------------------------------------------------------------ dashboard API
def for_person(person: str | None) -> dict:
    now = _now()
    day = _ict_day(now)
    plans = _load(PLANS, {}) or {}
    today = (plans.get("days") or {}).get(day.isoformat()) or {}
    ck = ((_load(CHECKINS, {}) or {}).get(day.isoformat()) or {})
    ids = [b.get("card") for bl in today.values() for b in bl if b.get("card")]
    states = _card_states(ids)
    people, more = {}, {}
    for p, blocks in today.items():
        ticks = (ck.get(p) or {}).get("blocks") or {}
        att = attached(p, day, blocks)
        people[p] = [{**{k: b.get(k) for k in ("id", "start", "end", "title", "minutes", "done_means", "link", "card", "posts", "extra",
                                               "shape", "source", "top", "pinned")},
                      "steps": [{"id": s_.get("id"), "title": s_.get("title"), "minutes": s_.get("minutes"), "link": s_.get("link"),
                                 "done": ticks.get(s_.get("id")) is True} for s_ in b.get("steps") or []],
                      "shared": b.get("id") in ("w-review", "w-pulse", "w-accounts", "m-review"),
                      "done": states.get(b.get("card")) == "done" or ticks.get(b["id"]) is True,
                      "state": states.get(b.get("card")), "subs": att["by_block"].get(b["id"]) or []} for b in blocks]
        more[p] = att["more"]
    try:   # My day (PC Claude 2026-11-07): morning / evening checklists, win + streak (core/day_sop.py); never breaks the panel
        import day_sop
        sop = day_sop.view(now)
    except Exception as exc:  # noqa: BLE001
        sop = {"error": f"checklists could not load: {exc}"[:300], "people": {}}
    try:   # ctrlfix-1107: Machine check strip (both Daily Planners)
        machine = machine_check(now)
    except Exception as exc:  # noqa: BLE001
        machine = {"error": f"{type(exc).__name__}: {str(exc)[:160]}", "tiles": []}
    su = _source_urgent()   # srcurgent-1108: live numbers for the URGENT item under "Source Reels" (hf-myday.js)
    return {"date": day.isoformat(), "person": person, "people": people, "more": more, "scorecard": _scorecard_cached(), "machine": machine,
            "checkin": {p: (ck.get(p) or {}) for p in PEOPLE}, "planned": bool(today), "sop": sop, "source_urgent": su,
            "note": "Your blocks are the only automatic items on your Self list and calendar (R-ONE-SCHEDULER); other cards for "
                    "you today show here only. Ticking a block here or in Self is the same tick (the time is in the title)."}


def _own_card(person: str, card: str) -> dict:
    t = next((x for x in _board_raw() if x.get("id") == card), None)
    if not t or t.get("owner") != PEOPLE[person]["owner"]:
        raise ValueError("not a card on your list")
    return t


def tick_card(person: str | None, card: str, done: bool) -> dict:
    """A tick on a card from the person's Self list (one card, one state: Self follows the card)."""
    if person not in PEOPLE:
        raise PermissionError("sign in as Vincent or Elle")
    _own_card(person, card)
    threading.Thread(target=_wp_status, args=(card, "done" if done else "planned",
                     f"Ticked {'done' if done else 'not done'} by {person} in the Daily Planner."), daemon=True).start()
    return {"ok": True, "card": card, "done": bool(done)}


def set_done_means(person: str | None, card: str, text: str) -> dict:
    """The done-means prompt for a task made in Self without one: written on the card's first line."""
    if person not in PEOPLE:
        raise PermissionError("sign in as Vincent or Elle")
    t = _own_card(person, card)
    text = " ".join(str(text or "").split())[:300]
    if len(text) < 3:
        raise ValueError("write what done looks like")
    det = "\n".join(line for line in str(t.get("details") or "").splitlines() if not line.lower().startswith("done means:"))
    if det.strip() in _DEFAULT_DM:
        det = ""
    threading.Thread(target=_wp_update, args=(card, {"details": (f"Done means: {text}\n" + det).strip()[:4000]},
                     f"Done means written by {person} in the Daily Planner."), daemon=True).start()
    return {"ok": True, "card": card, "done_means": text}


def tick(person: str | None, block_id: str, done: bool) -> dict:
    if person not in PEOPLE:
        raise PermissionError("sign in as Vincent or Elle")
    if str(block_id).startswith("sop:"):   # My day checklist step (core/day_sop.py), same signed-in path as a block tick
        import day_sop
        return day_sop.tick(person, str(block_id)[4:], done)
    day = _ict_day(_now())
    plans = _load(PLANS, {}) or {}
    blocks = ((plans.get("days") or {}).get(day.isoformat()) or {}).get(person, [])
    b = next((x for x in blocks if x["id"] == block_id), None)
    flow = None
    if not b:   # daycaps-1122: a step inside the day's workflow block is ticked on its own
        flow = next((x for x in blocks if x.get("shape") == "flow" and any(s_.get("id") == block_id for s_ in x.get("steps") or [])), None)
        if not flow:
            raise ValueError("no such block today")
    with _LOCK:
        ck = _load(CHECKINS, {}) or {}
        rec = ck.setdefault(day.isoformat(), {}).setdefault(person, {})
        rec.setdefault("blocks", {})[block_id] = bool(done)
        rec["updated_at"] = _now().strftime("%Y-%m-%dT%H:%M:%SZ")
        _save(CHECKINS, ck)
    if flow is not None:
        ticks = rec.get("blocks") or {}
        all_done = all(ticks.get(s_.get("id")) is True for s_ in flow.get("steps") or [] if s_.get("id") != "checkin")
        if flow.get("card") and (all_done or not done):
            threading.Thread(target=_wp_status, args=(flow["card"], "done" if all_done else "planned",
                             f"Workflow steps {'all ticked' if all_done else 'not all ticked'} by {person} in the Daily Planner."), daemon=True).start()
        return {"ok": True, "block": block_id, "done": bool(done), "workflow_done": all_done}
    if b.get("card"):
        threading.Thread(target=_wp_status, args=(b["card"], "done" if done else "planned",
                         f"Ticked {'done' if done else 'not done'} by {person} in the Daily Planner."), daemon=True).start()
    return {"ok": True, "block": block_id, "done": bool(done)}


def checkin(person: str | None, blocks: dict, blocked: str, drift: str = "", review=None) -> dict:
    if person not in PEOPLE:
        raise PermissionError("sign in as Vincent or Elle")
    if review is not None:   # My day (2026-11-07): the evening day review (core/day_sop.py) is checked before anything is saved
        import day_sop
        day_sop.check_review(review)
    day = _ict_day(_now())
    with _LOCK:
        old = (((_load(CHECKINS, {}) or {}).get(day.isoformat()) or {}).get(person) or {}).get("blocks") or {}
    for bid, done in (blocks or {}).items():
        if old.get(str(bid)) is bool(done):
            continue   # unchanged: no board write
        try:
            tick(person, str(bid), bool(done))
        except ValueError:
            pass
    drift = str(drift or "").strip()[:500]
    with _LOCK:
        ck = _load(CHECKINS, {}) or {}
        rec = ck.setdefault(day.isoformat(), {}).setdefault(person, {})
        new_drift = bool(drift) and drift != rec.get("drift")
        rec["blocked"] = str(blocked or "").strip()[:500]
        rec["drift"] = drift
        rec["checked_in_at"] = _now().strftime("%Y-%m-%dT%H:%M:%SZ")
        ck = dict(sorted(ck.items())[-60:])
        _save(CHECKINS, ck)
    if new_drift:   # quality drift (Elle's BC-01 check) -> a COS card at once
        import hashlib

        def card():
            try:
                import auto_verdict as AV
                AV._card("custom", "chief", f"Quality drift from {person}'s BC-01 check: {drift}"[:200],
                         f"{person} watched posted Reels against Brand Core BC-01 (always / never: identity, US feel, no foreign tells) and "
                         f"wrote: \"{drift}\". Find the Reel(s), name the cause (first frame, USR package, caption, edit) and fix the "
                         f"recipe. Default: the cause is fixed in the next batch and {person} re-checks 3 Reels tomorrow.", "",
                         f"dayplan-drift-{day.isoformat()}-{hashlib.sha1(drift.encode()).hexdigest()[:10]}", True, links_ok=False)
            except Exception:  # noqa: BLE001
                pass
        threading.Thread(target=card, daemon=True).start()
    rv = None
    if review is not None:   # My day: stored with the day's ticks (state/day_sop_ticks.json)
        import day_sop
        rv = day_sop.save_review(person, review)
    return {"ok": True, "saved": rec, "drift_card": new_drift, "review": rv}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "evening", "show", "health", "scorecard", "refresh", "add-item"])
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--force", action="store_true", help="rebuild a day that is already planned")
    ap.add_argument("--date")
    for k in ("person", "title", "done-means", "link", "rank", "at", "merge-into", "auto", "note", "by"):
        ap.add_argument("--" + k)
    ap.add_argument("--minutes", type=int, default=10)
    ap.add_argument("--replace", action="store_true")
    ap.add_argument("--extra", action="append")
    a = ap.parse_args()
    day = date.fromisoformat(a.date) if a.date else None
    if a.cmd == "add-item":
        print(json.dumps(add_item(a.person, day or _ict_day(_now()), a.title, a.minutes, a.done_means or "", a.link or "",
                                  a.rank, a.at, a.merge_into, a.replace, a.extra, a.auto, a.note or "", a.by or ""), indent=1, ensure_ascii=False))
        return
    if a.cmd == "refresh":
        print(json.dumps(refresh(day, dry=a.dry), indent=1, ensure_ascii=False))
        return
    if a.cmd == "plan":
        r = plan(day, dry=a.dry, force=a.force)
        for person, blocks in r["people"].items():
            print(f"{person}:")
            for b in blocks:
                print(f"  {b['card_title']}  -> {b['link']}" + (f"  [card {b.get('card')}]" if b.get("card") else ""))
    elif a.cmd == "evening":
        print(json.dumps(evening(day, dry=a.dry), indent=1))
    elif a.cmd == "health":
        print(json.dumps(handle_health(write=not a.dry), indent=1, ensure_ascii=False))
    elif a.cmd == "scorecard":
        print(json.dumps(ops_scorecard(write=not a.dry), indent=1, ensure_ascii=False))
    else:
        print(json.dumps(for_person(None), indent=1, ensure_ascii=False))




# ------------------------------------------------------------------ sharpen-1112: finishing the day = moving the business
REVIEW_URL = "https://bot.holeacquisition.com/review/"


def sharpen(person: str, out: list, inp: dict, rolled: dict, weekday: int) -> list:
    """Pure. inp = {step, step_text, step_age_h, review_waiting, questions, picks, bank_pending}. Returns the day's blocks."""
    out = list(out)
    step, n = str(inp.get("step") or ""), int(inp.get("review_waiting") or 0)
    rm = int(inp.get("remakes_waiting") or 0)   # remakeblock-1112: Review -> Remakes waiting for a decision
    # 1 + 3: Review
    if person == "Elle" and (n or rm):
        t = " + ".join(([f"{n} finished Reel{'s' if n != 1 else ''}"] if n else []) + ([f"{rm} remake{'s' if rm != 1 else ''} to decide"] if rm else []))
        b = _blk("review", f"Review {t}: tick or send back each one", 20 + min(rm, 12) * 2,
                 "every finished Reel in HoleBot Review is ticked or sent back with a reason", REVIEW_URL, 0 if step == "review" else 1, subject="review")
        b["extra"] = ([f"Tightest step in the business today: Review. {inp.get('step_text') or ''}".strip()] if step == "review" else [])
        out.insert(0, b)
    if person == "Vincent" and n and step == "review" and float(inp.get("step_age_h") or 0) >= 24:
        out.insert(0, _blk("review-backup", f"Help clear Review: {n} Reel{'s' if n != 1 else ''} waiting",
                           15, "the waiting Reels are ticked or sent back (by Elle or by you)", REVIEW_URL, 1, subject="review-backup"))
    # 2: Decide counts all of Vincent's decisions
    if person == "Vincent":
        q, pk, bank = int(inp.get("questions") or 0), int(inp.get("picks") or 0), bool(inp.get("bank_pending"))
        tot = q + pk + (1 if bank else 0)
        for b in out:
            if b.get("id") == "decide" and tot:
                parts = ([f"{q} question{'s' if q != 1 else ''}"] if q else []) + ([f"{pk} Stage A pick{'s' if pk != 1 else ''}"] if pk else []) \
                        + (["the desire bank"] if bank else [])
                b["title"], b["info"] = "Answer your Decisions inbox", f"{tot} waiting ({', '.join(parts)})"
    # 3: Sources / Views lead on Vincent's day
    if person == "Vincent" and step in ("sources", "views"):
        for b in out:
            if b.get("id") in ("src-urgent", "source"):
                b["prio"] = 0
                break
    # 4: one sourcing block
    if person == "Vincent" and any(b.get("id") == "src-urgent" for b in out):
        urg = next(b for b in out if b.get("id") == "src-urgent")
        folded = [b for b in out if b.get("id") in ("source", "w-creators")]
        if folded:
            urg.setdefault("extra", [])
            urg["extra"] = list(urg.get("extra") or []) + ["Also: " + str(b.get("title")).split(" (carried")[0] for b in folded]
            out = [b for b in out if b not in folded]
    # 5: a weekly review carried 2+ days goes to the top
    for b in out:
        if b.get("id") == "w-review" and int(rolled.get(b.get("subject") or "w-review", 0) or 0) >= 2:
            b["prio"] = 0
            if not str(b.get("title")).startswith("Overdue: "):
                b["title"] = "Overdue: " + b["title"]
    # 6: Mondays, the Market bot's memo
    if person == "Vincent" and weekday == 0 and not any(b.get("id") == "market-memo" for b in out):
        out.append(_blk("market-memo", "Read the Market bot memo", 5,
                        "the memo is read; any creator it names is added on Sourcing or left out on purpose", "workshop", 5, subject="market-memo"))
    return out


def _sharpen_inputs(now: datetime) -> dict:
    inp = {}
    try:
        gl = _load(STATE / "goal_loop.json", {}) or {}
        o = (((gl.get("models") or {}).get("M1") or {}).get("order") or {})
        inp["step"], inp["step_text"] = o.get("step"), o.get("text")
        t = _ts(o.get("at"))
        inp["step_age_h"] = (now - t).total_seconds() / 3600 if t else 0
    except Exception:  # noqa: BLE001
        pass
    try:
        import review_queue as RQ
        inp["review_waiting"] = int(RQ.build().get("waiting") or 0)
    except Exception:  # noqa: BLE001
        inp["review_waiting"] = 0
    try:   # remakeblock-1112
        import remake_ok as RO
        inp["remakes_waiting"] = sum(1 for e in RO.entries().values() if e.get("state") == "waiting")
    except Exception:  # noqa: BLE001
        inp["remakes_waiting"] = 0
    inp["questions"] = len(_decisions("ceo"))
    try:
        import models as M
        import tests_board as TB
        boards = {}
        for mid, m in (M.load().get("models") or {}).items():
            if m.get("status") in ("live", "launching"):
                b = TB.peek(mid)
                if b:
                    boards[m.get("name") or mid] = b
        inp["picks"] = len(TB.decision_items(boards))
    except Exception:  # noqa: BLE001
        inp["picks"] = 0
    try:
        import market_desire as MD
        inp["bank_pending"] = bool(((MD.load().get("bank_list") or {}).get("proposal")))
    except Exception:  # noqa: BLE001
        inp["bank_pending"] = False
    return inp


# ------------------------------------------------------------------ fixblocks-1112: fix why Reels fail, decide the funnel
def fix_blocks(person: str, out: list, inp: dict) -> list:
    """Pure. inp adds: reject_reasons [[label, n, example note]], buyers (int|None), link_visits (int|None), production [handles]."""
    out = list(out)
    rs = inp.get("reject_reasons") or []
    if person == "Elle" and inp.get("step") == "review" and rs and not any(b.get("id") == "why-fail" for b in out):
        b = _blk("why-fail", "Send the top Review fail reason to the Producer", 15,
                 "the top reason goes to the Producer through the COS as ONE fix with an example Reel; the next finished Reels are checked for it",
                 REVIEW_URL, 0.5, subject="why-fail")
        b["extra"] = ["Sent back or rejected in the last 14 days: " + ", ".join(f"{r[0]} {r[1]}" for r in rs[:4])] \
            + ([f'Example: "{rs[0][2]}"'] if len(rs[0]) > 2 and rs[0][2] else [])
        i = next((k + 1 for k, x in enumerate(out) if x.get("id") == "review"), 0)
        out.insert(i, b)
    # funnelsample-1112: per Production account, judged only once that account alone has the sample (300 link visits, 30 days)
    due = [p for p in (inp.get("prod_funnel") or []) if (p.get("visits") or 0) >= FUNNEL_SAMPLE and p.get("buyers") == 0]
    if person == "Vincent" and due and not any(b.get("id") == "funnel-decide" for b in out):
        p = due[0]
        b = _blk("funnel-decide", f"Decide a funnel test for {p['handle']}", 15,
                 f"you launch ONE funnel test on {p['handle']} (one change: link page, offer or price; {FUNNEL_SAMPLE} visits a side) or write why not",
                 "money/fans", 1.2, subject="funnel-decide")
        b["info"] = f"{p['visits']:,} link visits and 0 buyers in 30 days"
        b["extra"] = [f"Sample reached: {FUNNEL_SAMPLE}+ link visits on this one account."] + \
                     [f"Also due: {x['handle']} ({x['visits']:,} visits, 0 buyers)" for x in due[1:3]] + ["Only you launch funnel tests; nothing starts by itself."]
        out.append(b)
    return out


def _fix_inputs(now: datetime) -> dict:
    cp = STATE / "day_fix_inputs.json"
    c = _load(cp, {}) or {}
    t = _ts(c.get("at"))
    if t and (now - t).total_seconds() < 3600:
        return c.get("inp") or {}
    inp = {}
    try:   # A: Reel send-back / reject reasons, last 14 days
        import collections
        import review_queue as RQ
        cut, cnt, ex = now - timedelta(days=14), collections.Counter(), {}
        for line in (STATE / "review_log.jsonl").read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("action") not in ("sendback", "reject", "remake_reject"):
                continue
            rt = _ts(r.get("at"))
            if not rt or rt < cut:
                continue
            for k in (r.get("reasons") or ["other"]):
                cnt[k] += 1
                if str(r.get("note") or "").strip():
                    ex[k] = str(r.get("note")).strip()[:90]
        inp["reject_reasons"] = [[RQ.REEL_REJECT_REASONS.get(k, k), n, ex.get(k, "")] for k, n in cnt.most_common()]
    except Exception:  # noqa: BLE001
        inp["reject_reasons"] = []
    try:   # B: buyers (yesterday's Morning Report snapshot), link visits (model board), Production accounts (tests board cache)
        sn = _load(STATE / "morning_report_snapshots.json", {}) or {}
        d = max((sn.get("days") or {}), default=None)
        v = ((((sn.get("days") or {}).get(d) or {}).get("Vincent") or {}).get("kpis") or {}).get("ig_buyers") or {}
        inp["buyers"] = v.get("v")
    except Exception:  # noqa: BLE001
        inp["buyers"] = None
    try:
        import model_board as MB
        inp["link_visits"] = (((MB.build().get("all") or {}).get("numbers") or {}).get("link_visits_30d"))
    except Exception:  # noqa: BLE001
        inp["link_visits"] = None
    try:
        tb = _load(STATE / "tests_board_cache.json", {}) or {}
        inp["production"] = [l.get("account") or l.get("handle") for m in tb.values() for l in ((m.get("board") or {}).get("lanes") or [])
                             if l.get("state") == "production" and (l.get("account") or l.get("handle"))]
    except Exception:  # noqa: BLE001
        inp["production"] = []
    try:   # funnelsample-1112: link visits and buyers per Production account, last 30 full days
        import bridge_admin as BA
        import funnel_tests as FT
        fans, d_to = FT._fans(), (now.date() - timedelta(days=1)).isoformat()
        d_from = (now.date() - timedelta(days=30)).isoformat()
        rows = []
        for pid, h in FT.production_accounts().items():
            s = BA.account_stats(pid, d_from, d_to) or {}
            rows.append({"handle": h, "profile_id": pid, "visits": int(s.get("visits") or 0) if s else None,
                         "buyers": FT.buyers_in(fans, pid, d_from, d_to)})
        inp["prod_funnel"] = rows
    except Exception:  # noqa: BLE001
        inp["prod_funnel"] = []
    try:
        _save(cp, {"at": now.isoformat(), "inp": inp})
    except Exception:  # noqa: BLE001
        pass
    return inp

FUNNEL_SAMPLE = 300   # funnelsample-1112: link visits on ONE Production account before a funnel decision is due (funnel_tests.DEFAULT_SAMPLE)


if __name__ == "__main__":
    main()
