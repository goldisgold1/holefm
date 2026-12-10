"""creator_feed (ap1128 P, Nov 28): new creators found next to the creators already approved, screened, and added by the machine itself
when she clearly fits (owner Nov 28: "I dont need to approve it check itself"; nothing here is an owner to-do).

For each approved creator (source_supply.approved_creator, owner decision D2) not asked in the last reask_days, the related-profiles
actor (Apify, pay per result: $0.01 per profile) lists accounts Instagram shows next to her. Each new one (never a creator already
watched, already a candidate of apify_intake, removed by a person or by remove(), or rejected here) is stored with the seed(s) that
suggested her (more seeds = ranked higher), gets ONE profile read through apify_intake's profile reader (paid, counted) and is screened by
creator_screen (kind ai | onlyfans | real | unclear, relevant yes | no | unclear; under-18 hints = rejected for good).
auto_add: she is added as a creator (apify_intake.machine_add_creator, added_by "machine:creator_feed", with the seeds and the screen)
ONLY when relevant = yes on her own Reels (the Reels bar) AND her grid guard is met, no under-18 hint, not private / skipped, and she
clears the bar in CFG (GUESS numbers). C-SL02 (Dec 2): with switch creator_door on, the creator door (door()) decides instead: one
woman on her grid, a funnel sign, the right size, public, readable, not a fan page; "looks like ours" becomes a label. The door's
verdict is recorded on every candidate either way (c["door"]). The kind (ai / onlyfans / real / unclear) is recorded, never a gate (lead decision Nov 28). The rest wait
in this file and are re-screened every retry_days, at most max_tries times, then parked. Machine adds count as approved for D2
(source_supply.approved_creator asks machine_approved) and seed the next rounds, but only once her own Reels are fingerprinted.
Growth is capped per run and per week. remove(handle, reason) undoes a machine add and marks her rejected so she never comes back.
Owner of state/creator_feed.json only (written atomically under a lock).
Money: every call goes through apify_intake.call (the day's result + dollar caps, maxTotalChargeUsd, timeouts) and its charge is counted
here against CFG's per-run and per-week caps; a run refuses when a cap is hit. A failed call leaves the seed un-asked (its spend is kept).
Ships OFF: upstream_switches "creator_feed" (switch only). A by-hand run (switch off) adds nobody: it records what auto_add WOULD do.
No timer.
ap1129 F (eyes): every new or re-screened candidate who clears the cheap bars (public, readable, followers between auto_min_followers
and the ceiling auto_max_followers) gets her recent Reels read (the paid Reels reader, reels_per_candidate each, one call per seed,
inside the caps) and creator_screen.eyes measures them against the market map with the nightly fingerprint models (pictures only,
local) and reads her grid; an age-restricted or unreadable profile is skipped with the reason (run result "restricted"). Her Reels'
closeness can stand in for the seeds / look-closeness part of the bar. Needs .venv-embed for the eyes (else no Reels are paid for).
CLI: .venv-embed/bin/python core/creator_feed.py status | run --by-hand [--seeds N] [--max-usd X] | remove <handle> <reason>
     | rescreen <handle>... [--max-usd X] | refresh
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
STATE = Path(os.environ.get("CREATOR_FEED_STATE_DIR") or ROOT / "state")
OUT = STATE / "creator_feed.json"
SWITCH = "creator_feed"
MACHINE = "machine:creator_feed"
ACTOR = "afanasenko~instagram-related-profiles-scraper"
# The hard numbers, in one place. Money and volume caps are conservative; the auto_add bar values are GUESSES (no data behind them yet).
CFG = {"max_seeds_per_run": 2,          # approved creators asked per run
       "per_seed": 10,                  # related accounts asked per seed ($0.01 each)
       "max_candidates_per_run": 20,    # candidates profile-read + screened per run (new + re-screens)
       "max_usd_per_run": 0.50,
       "max_usd_per_week": 10.00,       # rolling 7 days, everything this module spent (inside the Apify day cap)
       "reask_days": 30,                # a seed is asked again after this many days
       "call_timeout_s": 120,           # every outside call
       # auto_add bar (GUESS): relevant = yes AND kind in AUTO_KINDS AND no under-18 hint AND all of:
       "auto_min_seeds": 2,             # suggested by 2+ seeds ... OR
       "auto_min_closeness": None,      # ... a look closeness at or above this (None = the R-AUTO-ADD bar, creator_screen._close_min)
       "auto_min_followers": 10000,
       "auto_min_reels": 3,             # video posts readable in her profile read
       "max_auto_adds_per_run": 3,
       "max_auto_adds_per_week": 10,
       "retry_days": 14,                # a waiting candidate is re-screened (one profile read) this often ...
       "max_tries": 3,                  # ... at most this many screens, then parked
       # ap1129 F: eyes. Her recent Reels (the paid Reels reader, $0.0026 a Reel + $0.001 a call) are read only for a candidate who
       # clears the cheap bars first (public, readable, followers inside floor and ceiling), only inside the run / week / day caps, and
       # only where the fingerprint models are (.venv-embed); else her relevance stays unclear and says why.
       "reels_per_candidate": 6,
       "auto_max_followers": 1_400_000}  # follower ceiling (ap1129 F): the 95th pct of the 49 approved creators with a count
# MEASURED Nov 28: median 155k, p75 306k, p90 787k, p95 1.40M, max 5.0M (46 of 49 at or under 1.5M); cutting at p95 is a GUESS.
FOLLOWER_CEILING_BASIS = "p95 of the approved creators, MEASURED; the cut is a GUESS"
AUTO_KINDS = ("ai", "onlyfans", "real")   # the decided kinds; since the lead decision Nov 28 (ap1129 F) a label only, not an add gate
# C-SL02 (Vincent Nov 30: "the her reel look like ours is dumb cause we are sourcing for all models"; "true true"; decision A29):
# the creator door. Switch creator_door (state/upstream.json switches; absent = off). Off: the look bar (would_add) decides as before
# and the door's verdict is recorded beside it on every candidate (a silent run). On: the door decides; "looks like ours" is a label.
DOOR_SWITCH = "creator_door"
SCREEN_KEYS = ("kind", "relevant", "reasons", "rejected", "skipped", "funnel", "fan_page")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def _dt(s) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(doc: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".creator_feed-", suffix=".tmp", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, OUT)


def _load() -> dict:
    d = _read(OUT, None)
    if d is None and OUT.exists():
        raise RuntimeError("state/creator_feed.json is unreadable: not overwritten")
    d = d if isinstance(d, dict) else {}
    d.setdefault("schema", "creator_feed.v1")
    for k in ("seeds", "candidates"):
        d.setdefault(k, {})
    d.setdefault("spend", [])
    d.setdefault("adds", [])
    for c in d["candidates"].values():   # the first proving run (before auto_add) wrote "for_review": the same as waiting
        if c.get("status") == "for_review":
            c["status"] = "waiting"
            c.setdefault("tries", 1)
            f = _dt(c.get("first_seen")) or _now()
            c.setdefault("next_try_at", _iso(f + timedelta(days=int(CFG["retry_days"]))))
    return d


class _Locked:
    def __enter__(self):
        STATE.mkdir(parents=True, exist_ok=True)
        self.fh = open(STATE / ".creator_feed.lock", "a")
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        self.fh.close()


def _norm(h) -> str:
    return str(h or "").strip().lstrip("@").lower()


# ------------------------------------------------------------------ who
def _sourcing() -> dict:
    import sourcing as SO
    return _read(SO.STORE, {}) or {}


def machine_approved(row: dict | None) -> bool:
    """D2 extension (owner Nov 28): a creator this module added, not removed, counts as approved (source_supply.approved_creator)."""
    return isinstance(row, dict) and row.get("added_by") == MACHINE and not row.get("removed_at")


def fingerprinted(handle: str, src: dict | None = None) -> bool:
    """At least one of her own Reels has a fingerprint (state/fingerprints/index.json, core/fingerprints)."""
    h = _norm(handle)
    src = src if src is not None else _sourcing()
    codes = {c for c, r in (src.get("reels") or {}).items() if _norm((r or {}).get("creator")) == h}
    if not codes:
        return False
    idx = (_read(STATE / "fingerprints" / "index.json", {}) or {}).get("reels") or {}
    return any(c in idx for c in codes)


def seeds(now: datetime, doc: dict) -> list:
    """Approved creators (D2, source_supply.approved_creator) not asked in the last reask_days; a machine-added one only once her own
    Reels are fingerprinted. Never asked first, then the oldest ask, then most followers."""
    import source_supply as SS
    src = _sourcing()
    out = []
    for h, row in (src.get("handles") or {}).items():
        if SS.approved_creator(row) is not None:
            continue
        if (row or {}).get("added_by") == MACHINE and not fingerprinted(h, src):
            continue
        asked = _dt(((doc["seeds"].get(_norm(h)) or {}).get("asked_at")))
        if asked and (now - asked).days < CFG["reask_days"]:
            continue
        out.append((asked or datetime.min.replace(tzinfo=timezone.utc), -int(row.get("followers") or 0), _norm(h)))
    return [h for *_, h in sorted(out)]


def excluded(doc: dict) -> dict:
    """{handle: why} for everyone who must never come back as a new candidate."""
    out = {}
    for h, row in (_sourcing().get("handles") or {}).items():
        out[_norm(h)] = "removed" if (row or {}).get("removed_at") else "already watched"
    for h in ((_read(STATE / "creator_candidates.json", {}) or {}).get("cands") or {}):
        out.setdefault(_norm(h), "already a candidate (apify_intake)")
    for h, c in doc["candidates"].items():
        if str(c.get("status") or "").startswith(("rejected", "added", "known")):
            out[_norm(h)] = c["status"]
    return out


def _cand_of(x: dict) -> dict | None:
    m = re.search(r"instagram\.com/([A-Za-z0-9._]+)", str(x.get("Account") or x.get("url") or ""))
    h = _norm(m.group(1) if m else x.get("username"))
    if not h:
        return None
    na = lambda v: None if v in (None, "", "N/A") else v  # noqa: E731
    try:
        f = int(float(na(x.get("Followers Count")) or 0)) or None
    except (TypeError, ValueError):
        f = None
    return {"handle": h, "followers": f, "full_name": (na(x.get("Full Name")) or "")[:120] or None,
            "bio": (na(x.get("Biography")) or "")[:400] or None, "external_url": na(x.get("External URL"))}


# ------------------------------------------------------------------ money
def week_spent(doc: dict, now: datetime) -> float:
    return round(sum(float(s.get("usd") or 0) for s in doc["spend"] if (_dt(s.get("at")) or now) > now - timedelta(days=7)), 4)


def _spend(doc: dict, now: datetime, what: str, seed: str) -> float:
    import apify_intake as AI
    lc = dict(AI.LAST_CALL)
    if not lc:
        return 0.0
    usd = float(lc.get("usd") or 0)
    doc["spend"].append({"at": _iso(now), "usd": round(usd, 4), "what": what, "seed": seed, "results": lc.get("results"),
                         "exact": bool(lc.get("exact")), "failed": bool(lc.get("failed"))})
    doc["spend"] = doc["spend"][-500:]
    return usd


# ------------------------------------------------------------------ screen + auto_add verdict
def _closeness(h: str):
    sc = ((_read(STATE / "fingerprints" / "cand_scores.json", {}) or {}).get("scores") or {}).get(h) or {}
    return sc.get("closeness")


def _screen_input(c: dict, prof: dict | None, eyes: dict | None = None, read: dict | None = None, skip: str | None = None) -> dict:
    p = prof or {}
    grid = [{"code": x.get("code"), "type": x.get("type")} for x in p.get("latest") or []] or None
    out = {"handle": c["handle"], "bio": p.get("bio") or c.get("bio"), "external_url": p.get("external_url") or c.get("external_url"),
           "highlights": None, "grid": grid, "reels": None, "closeness": _closeness(c["handle"]), "on_map_reels": None,
           "link_stickers": []}
    if eyes:
        out.update(reels_read=eyes.get("reels_read"), grid_read=eyes.get("grid_read"))
    if read:
        out["read"] = read
    if skip and not eyes:
        out["reels_skip"] = skip
    return out


def _prefilter(c: dict, prof: dict | None) -> str | None:
    """ap1129 F: why her Reels are NOT worth paying for (None = read them): unreadable, private, too small or too big."""
    if not prof:
        return "no profile read"
    if prof.get("private"):
        return "private account"
    f = int(prof.get("followers") or c.get("followers") or 0)
    if f < int(CFG["auto_min_followers"]):
        return f"{f} followers (floor {CFG['auto_min_followers']})"
    if f > int(CFG["auto_max_followers"]):
        return f"{f} followers (ceiling {CFG['auto_max_followers']})"
    return None


def _profile_reads(got: list, asked: list) -> tuple:
    """(profiles by handle, read status by handle) from one profile call: an error row or a missing handle is told apart from data."""
    import apify_intake as AI
    rows = [AI.profile_row(x) for x in got if isinstance(x, dict) and not AI.item_error(x)]
    profs = {p["handle"]: p for p in rows if p.get("handle")}
    errs = {h: why for h, why in (AI.item_error(x) for x in got if AI.item_error(x))}
    reads = {}
    for h in asked:
        if h in profs:
            reads[h] = {"status": "ok"}
        elif h in errs:
            reads[h] = {"status": "restricted" if re.search(r"restrict|age|adult|sensitive", errs[h], re.I) else "missing", "why": errs[h]}
        else:
            reads[h] = {"status": "missing", "why": "the profile reader returned nothing for her"}
    return rows, profs, reads


def _read_eyes(doc: dict, now: datetime, cands: dict, profs: dict, cap_left: float, out: dict, seed: str, log) -> dict:
    """ap1129 F: her Reels (one paid Reels-reader call for every candidate who clears _prefilter, cut to what cap_left pays) + her grid,
    through creator_screen.eyes (local fingerprint models). {handle: eyes}. Never raises: a failed call leaves them unmeasured."""
    import apify_intake as AI
    import creator_screen as CS
    if not cands:
        return {}
    if not CS.eyes_ready():
        out.setdefault("eyes_note", "the fingerprint models are not in this Python (run from .venv-embed): no Reels were paid for")
        return {}
    actor, per = AI.settings()["apify_reel_actor"], int(CFG["reels_per_candidate"])
    hs = []
    for h in cands:
        why = _prefilter(cands[h], profs.get(h))
        if why:
            out.setdefault("reels_skipped", {})[h] = why
        else:
            hs.append(h)
    if not hs:
        return {}
    while hs and (AI.estimate_usd(actor, per * len(hs)) > cap_left + 1e-9 or AI.usd_left_today() < AI.estimate_usd(actor, per * len(hs))):
        out.setdefault("reels_skipped", {})[hs[-1]] = "the run's (or the day's) cap left too little for her Reels"
        hs = hs[:-1]
    if not hs:
        return {}
    AI.LAST_CALL.clear()
    try:
        try:
            items = AI.call(actor, {"username": hs, "resultsLimit": per}, per * len(hs), timeout_s=int(CFG["call_timeout_s"]))
        finally:
            out["usd"] += _spend(doc, now, "reels", seed)
    except Exception as exc:  # noqa: BLE001  their relevance stays unclear; the spend is kept
        out["reels_error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
        return {}
    by: dict = {h: [] for h in hs}
    for x in items:
        e = AI.item_error(x)
        h = e[0] if e else _norm(x.get("ownerUsername") or x.get("username"))
        if h in by:
            by[h].append(x)
    res = {}
    for h in hs:
        try:
            res[h] = CS.eyes(by[h], profs.get(h))
        except Exception as exc:  # noqa: BLE001  one candidate's pictures never stop the run
            log(f"creator_feed: eyes @{h} failed: {type(exc).__name__}")
    out.setdefault("reels_read", []).extend(hs)
    return res


def _videos(prof: dict | None, eyes: dict | None = None) -> int | None:
    """Reels readable: her profile's video posts, or (ap1129 F) the Reels the Reels reader gave and the eyes fingerprinted, the most."""
    n_eyes = int(((eyes or {}).get("reels_read") or {}).get("n") or 0)
    if not prof or not prof.get("latest"):
        return n_eyes or None
    n = sum(1 for x in prof["latest"] if str(x.get("type") or "").lower() in ("video", "clips", "reel", "igtv") or x.get("views"))
    return max(n, n_eyes)


def would_add(c: dict) -> tuple:
    """(yes/no, [why]) by the auto_add bar. Pure: reads only the candidate's stored record."""
    import creator_screen as CS
    s = c.get("screen") or {}
    why_not = []
    if s.get("rejected"):
        return False, ["under-18 hint: rejected for good"]
    if s.get("relevant") != "yes":
        why_not.append(f"relevant is {s.get('relevant') or 'unknown'}, not yes")
    # lead decision Nov 28 (owner: "look at the profile grid, her Reels and bio if they are relevant", "I dont need to approve it,
    # check itself"): the kind is a LABEL recorded on the add, never a gate. The gate: her Reels bar met + her grid guard met.
    ey = c.get("eyes") or {}
    rr, gr = ey.get("reels_read") or {}, ey.get("grid_read") or {}
    rc0 = c.get("reels_close")
    if not (isinstance(rc0, (int, float)) and rc0 >= CS.REL["yes"] and int(rr.get("n") or 0) >= int(CS.REL["min_reels"])):
        why_not.append(f"her Reels bar is not met (Reels closeness {'unknown' if rc0 is None else f'{rc0:.2f}'} on "
                       f"{int(rr.get('n') or 0)} Reels; needs {CS.REL['yes']:g}+ on {CS.REL['min_reels']}+)")
    pn, sh = int(gr.get("people_n") or 0), gr.get("solo_woman_share")
    if pn < int(CS.REL["grid_min_posts"]) or sh is None or sh < float(CS.REL["grid_min_solo"]):
        why_not.append(f"her grid guard is not met ({pn} grid pictures read, one woman on camera in "
                       f"{'unknown' if sh is None else f'{sh:.0%}'}; needs {CS.REL['grid_min_posts']}+ pictures and "
                       f"{CS.REL['grid_min_solo']:.0%}+)")
    if s.get("skipped"):
        why_not.append(f"skipped: {s['skipped']}")
    cm = CFG["auto_min_closeness"] if CFG["auto_min_closeness"] is not None else CS._close_min()
    seeds_ok = len(c.get("via") or []) >= int(CFG["auto_min_seeds"])
    cl = c.get("closeness")
    rc = c.get("reels_close")   # ap1129 F: her Reels' measured closeness to the groups we source from
    close_ok = (isinstance(cl, (int, float)) and cl >= cm) or (isinstance(rc, (int, float)) and rc >= CS.REL["yes"])
    if not (seeds_ok or close_ok):
        why_not.append(f"suggested by {len(c.get('via') or [])} seed(s) (bar {CFG['auto_min_seeds']}), look closeness "
                       f"{'unknown' if cl is None else f'{cl:.2f}'} (bar {cm:g}) and Reels closeness "
                       f"{'unknown' if rc is None else f'{rc:.2f}'} (bar {CS.REL['yes']:g})")
    if int(c.get("followers") or 0) < int(CFG["auto_min_followers"]):
        why_not.append(f"{c.get('followers') or 'unknown'} followers (bar {CFG['auto_min_followers']})")
    if int(c.get("followers") or 0) > int(CFG["auto_max_followers"]):
        why_not.append(f"{c.get('followers')} followers (ceiling {CFG['auto_max_followers']}, {FOLLOWER_CEILING_BASIS})")
    if int(c.get("videos") or 0) < int(CFG["auto_min_reels"]):
        why_not.append(f"{'no' if c.get('videos') is None else c['videos']} Reels readable in her profile (bar {CFG['auto_min_reels']})")
    if c.get("private"):
        why_not.append("private account")
    if why_not:
        return False, why_not
    how = (f"{len(c['via'])} seeds" if seeds_ok else f"look closeness {cl:.2f}" if isinstance(cl, (int, float)) and cl >= cm
           else f"Reels closeness {rc:.2f}")
    return True, [f"kind {s.get('kind') or 'unclear'} (recorded, not a gate), relevant, {how}, grid one woman on camera "
                  f"{float(gr.get('solo_woman_share') or 0):.0%}, {c.get('followers')} followers, {c.get('videos')} Reels readable"]


def door_on() -> bool:
    """C-SL02: the creator door decides adds (switch creator_door exactly on); anything unreadable = off (the look bar decides)."""
    try:
        import upstream_switches as US
        return bool(US.on(DOOR_SWITCH))
    except Exception:  # noqa: BLE001
        return False


def door(c: dict) -> tuple:
    """C-SL02 the creator door: (yes/no, [why]) from the candidate's stored record. Pure. Through the door = one woman on her grid
    (the grid guard), a funnel sign (creator_screen funnel: a bio link to a paid page, link page, chat or her own site by its address,
    or a paid-page hint in her own words), the right size (followers between the floor and the ceiling, enough Reels readable), public,
    readable, not a fan / repost page. Her Reels' closeness to the map ("looks like ours"), her kind and her seeds are labels."""
    import creator_screen as CS
    s = c.get("screen") or {}
    if s.get("rejected"):
        return False, ["rejected for good (adults only)"]
    why_not = []
    gr = ((c.get("eyes") or {}).get("grid_read")) or {}
    pn, sh = int(gr.get("people_n") or 0), gr.get("solo_woman_share")
    if pn < int(CS.REL["grid_min_posts"]) or sh is None or sh < float(CS.REL["grid_min_solo"]):
        why_not.append(f"one woman on her grid is not shown ({pn} grid pictures read, one woman on camera in "
                       f"{'unknown' if sh is None else f'{sh:.0%}'}; needs {CS.REL['grid_min_posts']}+ pictures and "
                       f"{CS.REL['grid_min_solo']:.0%}+)")
    signs = [x for x in ((s.get("funnel") or {}).get("signs") or []) if isinstance(x, dict)]
    if not signs:
        why_not.append("no funnel sign: no bio link to a link page, paid page, chat or her own site, and no paid-page hint in her bio, "
                       "highlights or Reel captions")
    f, v = int(c.get("followers") or 0), int(c.get("videos") or 0)
    if f < int(CFG["auto_min_followers"]):
        why_not.append(f"{c.get('followers') or 'unknown'} followers (floor {CFG['auto_min_followers']})")
    if f > int(CFG["auto_max_followers"]):
        why_not.append(f"{f} followers (ceiling {CFG['auto_max_followers']}, {FOLLOWER_CEILING_BASIS})")
    if v < int(CFG["auto_min_reels"]):
        why_not.append(f"{'no' if c.get('videos') is None else v} Reels readable (needs {CFG['auto_min_reels']})")
    if c.get("private"):
        why_not.append("private account")
    if s.get("skipped"):
        why_not.append(f"skipped: {s['skipped']}")
    if s.get("fan_page"):
        why_not.append("a fan / repost page, not a creator posting herself")
    if why_not:
        return False, why_not
    rc, x = c.get("reels_close"), signs[0]
    return True, [f"door: one woman on camera in {float(sh):.0%} of her grid, funnel sign {x.get('sign')} ({x.get('where')}: "
                  f"{str(x.get('what'))[:40]}), {f} followers, {v} Reels readable; looks like ours: {s.get('relevant') or 'unclear'}"
                  + (f" (Reels {rc:.2f})" if isinstance(rc, (int, float)) else "") + ", a label, not a gate; kind "
                  f"{s.get('kind') or 'unclear'} (a label); {len(c.get('via') or [])} seed(s)"]


def gate_verdict(c: dict, door_live: bool | None = None) -> tuple:
    """The verdict of the gate that acts now: the creator door when switch creator_door is on, else the look bar (would_add)."""
    return door(c) if (door_on() if door_live is None else door_live) else would_add(c)


def _screen_into(c: dict, prof: dict | None, now: datetime, eyes: dict | None = None, read: dict | None = None,
                 skip: str | None = None) -> dict:
    import creator_screen as CS
    if eyes:   # ap1129 F: kept, so a later screen without a new paid Reels read still uses what her Reels showed
        c["eyes"] = {**eyes, "at": _iso(now)}
    ey = eyes or c.get("eyes")
    s = CS.screen(CS.enrich(_screen_input(c, prof, ey, read, skip)))
    rr = (s.get("evidence") or {}).get("reels_read") or {}
    c.update({"followers": (prof or {}).get("followers") or c.get("followers"),
              "external_url": (prof or {}).get("external_url") or c.get("external_url"),
              "private": bool((prof or {}).get("private")), "videos": _videos(prof, ey) if prof else (c.get("videos") or _videos(None, ey)),
              "closeness": _closeness(c["handle"]),
              "profile_read_at": _iso(now) if prof else c.get("profile_read_at"),
              "reels_close": rr.get("group_close"),
              "screen": {k: s.get(k) for k in SCREEN_KEYS},
              "read": read or c.get("read"),
              "tries": int(c.get("tries") or 0) + 1, "next_try_at": _iso(now + timedelta(days=int(CFG["retry_days"])))})
    if s.get("rejected"):
        c["status"] = "rejected (adults only)"
    elif c["tries"] >= int(CFG["max_tries"]) and not gate_verdict(c)[0]:
        c["status"] = "parked (max tries)"
    else:
        c["status"] = "waiting"
    return c


def ranked(doc: dict) -> list:
    rows = [c for c in doc["candidates"].values() if c.get("status") == "waiting"]
    return [c["handle"] for c in sorted(rows, key=lambda c: (-len(c.get("via") or []), -int(c.get("followers") or 0), c["handle"]))]


def _week_adds(doc: dict, now: datetime) -> int:
    return sum(1 for a in doc["adds"] if a.get("kind") == "add" and (_dt(a.get("at")) or now) > now - timedelta(days=7))


def _decide(doc: dict, now: datetime, allow_add: bool, out: dict, log, max_adds: int | None = None) -> None:
    """auto_add over every waiting candidate: the verdict is recorded on each; adds only when allowed and inside the caps."""
    import apify_intake as AI
    room = min(int(CFG["max_auto_adds_per_run"]), int(CFG["max_auto_adds_per_week"]) - _week_adds(doc, now))
    if max_adds is not None:   # ap1129 F: a run may only LOWER the cap (the proving run adds one)
        room = min(room, max(0, int(max_adds)))
    door_live = door_on()
    gate = "creator door" if door_live else "look bar"
    for h in ranked(doc):
        c = doc["candidates"][h]
        dv = door(c)   # C-SL02: always recorded (with the switch off it is the silent run beside the look bar)
        c["door"] = {"pass": dv[0], "why": dv[1], "acting": door_live, "at": _iso(now)}
        ok, why = dv if door_live else would_add(c)
        c["auto_add"] = {"would": ok, "why": why, "gate": gate, "at": _iso(now)}
        if not ok:
            continue
        out["would_add"].append(h)
        if not allow_add:
            c["auto_add"]["note"] = "by-hand run: nobody is added"
            continue
        if room <= 0:
            c["auto_add"]["note"] = "the auto-add cap (run / week) is reached; she waits"
            continue
        s = c["screen"]
        rr = ((c.get("eyes") or {}).get("reels_read")) or {}
        gr = ((c.get("eyes") or {}).get("grid_read")) or {}
        res = AI.machine_add_creator(h, MACHINE, {"rule": "creator_feed", "gate": gate, "seeds": c.get("via"), "kind": s.get("kind"),
                                                   "relevant": s.get("relevant"),
                                                   "looks_like_ours": {"relevant": s.get("relevant"), "reels_close": c.get("reels_close")},
                                                   "funnel": ((s.get("funnel") or {}).get("signs") or [])[:4],
                                                   "reasons": (s.get("reasons") or [])[:8],
                                                   "reels": {k: rr.get(k) for k in ("n", "group_close", "creator_close", "near_group")},
                                                   "grid": {k: gr.get(k) for k in ("n", "reels_share", "solo_woman_share")},
                                                   "why": why, "at": _iso(now)}, now)
        c["auto_add"]["result"] = res
        if res == "added":
            c.update(status="added", added_at=_iso(now))
            doc["adds"].append({"at": _iso(now), "kind": "add", "handle": h, "seeds": c.get("via"), "why": why})
            out["added"].append(h)
            room -= 1
            log(f"creator_feed: added @{h} ({why[0]})")
        else:
            c["status"] = f"known ({res})"   # watched or removed meanwhile: never added twice


# ------------------------------------------------------------------ the run
def run(by_hand: bool = False, max_seeds: int | None = None, max_usd: float | None = None, now: datetime | None = None,
        log=print, max_adds: int | None = None) -> dict:
    import apify_intake as AI
    import creator_screen as CS
    import upstream_switches as US
    now = now or _now()
    if not AI.scrape_on(STATE):   # fix1201 (owner Dec 1): competitor scraping is switched off; the feed asks Apify nothing
        return {"ran": False, "why": "competitor scraping is off (switch market_scrape): nothing was asked"}
    switch_on = US.on(SWITCH)
    if not (by_hand or switch_on):
        return {"ran": False, "why": f"switched off (upstream switch {SWITCH!r}); nothing was asked"}
    allow_add = switch_on and not by_hand
    st = AI.state()
    if not st["on"]:
        return {"ran": False, "why": f"Apify is off: {st['why']}"}
    out = {"ran": True, "asked": [], "new": [], "again": [], "rescreened": [], "skipped": {}, "usd": 0.0, "stopped": None,
           "would_add": [], "added": [], "adds_allowed": allow_add, "restricted": {}}
    with _Locked():
        doc = _load()
        run_cap = min(float(CFG["max_usd_per_run"]), float(max_usd) if max_usd is not None else 1e9)
        week_left = float(CFG["max_usd_per_week"]) - week_spent(doc, now)
        if week_left <= 0:
            return {"ran": False, "why": f"the week's cap (${CFG['max_usd_per_week']:.2f}) is used up"}
        run_cap = min(run_cap, week_left)
        prof_actor = AI.settings()["apify_profile_actor"]
        per, tmo = int(CFG["per_seed"]), int(CFG["call_timeout_s"])
        n_seeds = min(int(CFG["max_seeds_per_run"]), int(max_seeds) if max_seeds is not None else 10 ** 6)
        new_left = int(CFG["max_candidates_per_run"])
        for seed in seeds(now, doc)[:n_seeds]:
            est = AI.estimate_usd(ACTOR, per) + AI.estimate_usd(prof_actor, min(per, new_left))
            if out["usd"] + est > run_cap + 1e-9:
                out["stopped"] = f"the run's cap (${run_cap:.2f}) would be passed by the next seed (about ${est:.2f})"
                break
            if AI.usd_left_today() < est:
                out["stopped"] = "the day's Apify cap would be passed"
                break
            payload = {"startUsernames": [seed], "searchDepth": "1", "maxCountExpansion": per, "extractEmail": False,
                       "extractWebsiteUrl": True, "extractPhoneNumber": False, "extractPhysicalAddress": False,
                       "extractBusinessCategory": False, "includeAboutSection": False, "analyzeQuality": False, "extractPosts": False,
                       "searchContactsInPosts": False, "maxBudgetUsd": round(AI.estimate_usd(ACTOR, per) + 0.005, 3)}
            try:
                AI.LAST_CALL.clear()   # a call refused before it starts leaves no charge behind
                try:
                    items = AI.call(ACTOR, payload, per, timeout_s=tmo)
                finally:
                    out["usd"] += _spend(doc, now, "related", seed)
                ex = excluded(doc)
                cands = {}
                for x in items:
                    c = _cand_of(x)
                    if not c or c["handle"] == seed:
                        continue
                    if c["handle"] in ex:
                        out["skipped"][c["handle"]] = ex[c["handle"]]
                        continue
                    cands[c["handle"]] = c
                again = [h for h in cands if h in doc["candidates"]]
                fresh = [h for h in cands if h not in doc["candidates"]][:max(0, new_left)]
                profs, reads = {}, {}
                if fresh:
                    AI.LAST_CALL.clear()
                    try:
                        got = AI.call(prof_actor, {"usernames": fresh}, len(fresh), timeout_s=tmo)
                    finally:
                        out["usd"] += _spend(doc, now, "profile", seed)
                    rows, profs, reads = _profile_reads(got, fresh)
                    CS.remember_profiles(rows)
            except Exception as exc:  # noqa: BLE001  the seed stays un-asked; what Apify charged is kept
                _write(doc)
                out["stopped"] = f"@{seed}: {type(exc).__name__}: {str(exc)[:120]} (seed left un-asked)"
                log(f"creator_feed: {out['stopped']}")
                break
            # one commit per seed: the seed, its candidates, the spend
            for h in again:
                c = doc["candidates"][h]
                c["via"] = sorted(set(c.get("via") or []) | {seed})
                c["last_seen"] = _iso(now)
            ey = _read_eyes(doc, now, {h: cands[h] for h in fresh if (reads.get(h) or {}).get("status") == "ok"}, profs,
                            run_cap - out["usd"], out, seed, log)
            for h in fresh:
                c = {**cands[h], "via": [seed], "first_seen": _iso(now), "last_seen": _iso(now)}
                doc["candidates"][h] = _screen_into(c, profs.get(h), now, ey.get(h), reads.get(h), (out.get("reels_skipped") or {}).get(h))
                if (reads.get(h) or {}).get("status") != "ok":
                    out["restricted"][h] = (reads.get(h) or {}).get("why")
            new_left -= len(fresh)
            doc["seeds"][seed] = {"asked_at": _iso(now), "returned": len(items), "new": len(fresh), "again": len(again)}
            doc["ranked"], doc["at"] = ranked(doc), _iso(now)
            _write(doc)
            out["asked"].append(seed)
            out["new"] += fresh
            out["again"] += again
            if new_left <= 0:
                out["stopped"] = f"the run's candidate cap ({CFG['max_candidates_per_run']}) is reached"
                break
        # re-screen waiting candidates whose retry is due (one profile read each), inside what is left of the caps
        due = [h for h, c in doc["candidates"].items() if c.get("status") == "waiting" and int(c.get("tries") or 0) < int(CFG["max_tries"])
               and (_dt(c.get("next_try_at")) or now) <= now and h not in out["new"]][:max(0, new_left)]
        while due and out["usd"] + AI.estimate_usd(prof_actor, len(due)) > run_cap + 1e-9:
            due = due[:-1]
        if due and AI.usd_left_today() >= AI.estimate_usd(prof_actor, len(due)):
            _rescreen_into(doc, now, due, run_cap, out, log)
        _decide(doc, now, allow_add, out, log, max_adds)
        doc["ranked"], doc["at"] = ranked(doc), _iso(now)
        _write(doc)
        out["usd"] = round(out["usd"], 4)
        out["week_usd"] = week_spent(doc, now)
    return out


def _rescreen_into(doc: dict, now: datetime, due: list, run_cap: float, out: dict, log) -> None:
    """One profile read for `due` (+ the Reels read inside what is left of run_cap), then each is screened again. Never raises."""
    import apify_intake as AI
    import creator_screen as CS
    prof_actor = AI.settings()["apify_profile_actor"]
    AI.LAST_CALL.clear()
    try:
        try:
            got = AI.call(prof_actor, {"usernames": due}, len(due), timeout_s=int(CFG["call_timeout_s"]))
        finally:
            out["usd"] += _spend(doc, now, "re-screen", "")
        rows, profs, reads = _profile_reads(got, due)
        CS.remember_profiles(rows)
        ey = _read_eyes(doc, now, {h: doc["candidates"][h] for h in due if reads[h]["status"] == "ok"}, profs, run_cap - out["usd"],
                        out, "", log)
        for h in due:
            _screen_into(doc["candidates"][h], profs.get(h), now, ey.get(h), reads.get(h), (out.get("reels_skipped") or {}).get(h))
            if reads[h]["status"] != "ok":
                out.setdefault("restricted", {})[h] = reads[h].get("why")
        out["rescreened"] = list(due)
    except Exception as exc:  # noqa: BLE001  they stay as they were (tries not counted); the spend is kept
        out["rescreen_error"] = f"{type(exc).__name__}: {str(exc)[:120]}"


def _verdict(c: dict) -> str:
    s = c.get("screen") or {}
    return f"{s.get('kind')}/{s.get('relevant')}" + (" (skipped)" if s.get("skipped") else "")


def rescreen(handles: list, max_usd: float | None = None, now: datetime | None = None, log=print) -> dict:
    """ap1129 F: screen the given waiting candidates again now (fresh profile read + eyes), inside the run / week / day caps. Adds
    nobody (the auto_add verdict is refreshed, by-hand). {rescreened, moves: {handle: "before -> after"}, usd, restricted}."""
    import apify_intake as AI
    now = now or _now()
    st = AI.state()
    if not st["on"]:
        return {"ran": False, "why": f"Apify is off: {st['why']}"}
    out = {"ran": True, "rescreened": [], "usd": 0.0, "restricted": {}, "would_add": [], "added": []}
    with _Locked():
        doc = _load()
        run_cap = min(float(CFG["max_usd_per_run"]), float(max_usd) if max_usd is not None else 1e9,
                      float(CFG["max_usd_per_week"]) - week_spent(doc, now))
        hs = [_norm(h) for h in handles if (doc["candidates"].get(_norm(h)) or {}).get("status") == "waiting"]
        hs = hs[:int(CFG["max_candidates_per_run"])]
        prof_actor = AI.settings()["apify_profile_actor"]
        while hs and AI.estimate_usd(prof_actor, len(hs)) > run_cap + 1e-9:
            hs = hs[:-1]
        if not hs:
            return {**out, "ran": False, "why": "nobody waiting to re-screen, or the caps left too little"}
        before = {h: _verdict(doc["candidates"][h]) for h in hs}
        _rescreen_into(doc, now, hs, run_cap, out, log)
        _decide(doc, now, False, out, log)
        out["moves"] = {h: f"{before[h]} -> {_verdict(doc['candidates'][h])}" for h in hs}
        doc["ranked"], doc["at"] = ranked(doc), _iso(now)
        _write(doc)
        out["usd"] = round(out["usd"], 4)
        out["week_usd"] = week_spent(doc, now)
    return out


def refresh(now: datetime | None = None, log=print) -> dict:
    """ap1129 F: screen every waiting candidate again from what is stored (her bio, bio link, stored eyes, read status): no paid
    call (only the free one-hop link GET), tries and dates kept; the auto_add verdict is refreshed (adds nobody). For a screen-rule
    change. {moves: {handle: "before -> after"}}."""
    import creator_screen as CS
    now = now or _now()
    out = {"would_add": [], "added": []}
    with _Locked():
        doc = _load()
        moves = {}
        for h, c in doc["candidates"].items():
            if c.get("status") != "waiting":
                continue
            before = _verdict(c)
            s = CS.screen(CS.enrich(_screen_input(c, None, c.get("eyes"), c.get("read"))))
            rr = (s.get("evidence") or {}).get("reels_read") or {}
            c["screen"] = {k: s.get(k) for k in SCREEN_KEYS}
            c["reels_close"] = rr.get("group_close")
            c["videos"] = max(int(c.get("videos") or 0), int(_videos(None, c.get("eyes")) or 0)) or c.get("videos")
            if s.get("rejected"):
                c["status"] = "rejected (adults only)"
            if _verdict(c) != before:
                moves[h] = f"{before} -> {_verdict(c)}"
        _decide(doc, now, False, out, log)
        doc["ranked"], doc["at"] = ranked(doc), _iso(now)
        _write(doc)
    return {"moves": moves, "would_add": out["would_add"]}


def remove(handle: str, reason: str, now: datetime | None = None) -> dict:
    """Undo a machine add (soft remove in Sourcing, her row stays) and mark her rejected here so no seed ever brings her back."""
    import apify_intake as AI
    now = now or _now()
    h = _norm(handle)
    if not str(reason or "").strip():
        raise ValueError("a reason is required")
    res = AI.machine_remove_creator(h, MACHINE, reason, now)
    with _Locked():
        doc = _load()
        c = doc["candidates"].setdefault(h, {"handle": h, "via": [], "first_seen": _iso(now)})
        c.update(status=f"rejected (removed: {str(reason)[:120]})", removed_at=_iso(now), removed_result=res)
        doc["adds"].append({"at": _iso(now), "kind": "remove", "handle": h, "why": str(reason)[:300], "result": res})
        doc["ranked"] = ranked(doc)
        _write(doc)
    return {"handle": h, "sourcing": res, "status": c["status"]}


def status() -> dict:
    import upstream_switches as US
    d = _read(OUT, {}) or {}
    now = _now()
    st = {}
    for c in (d.get("candidates") or {}).values():
        k = str(c.get("status") or "").split(" (")[0]
        st[k] = st.get(k, 0) + 1
    return {"switch_on": US.on(SWITCH), "door_on": door_on(), "cfg": CFG, "seeds_asked": len(d.get("seeds") or {}), "candidates": st,
            "ranked": (d.get("ranked") or [])[:20], "week_usd": week_spent({"spend": d.get("spend") or []}, now) if d else 0.0,
            "at": d.get("at")}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["status", "run", "remove", "rescreen", "refresh"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--by-hand", action="store_true", help="run once although the switch is off; adds nobody (proving run)")
    ap.add_argument("--seeds", type=int)
    ap.add_argument("--max-usd", type=float)
    a = ap.parse_args()
    if a.cmd == "status":
        print(json.dumps(status(), indent=1))
    elif a.cmd == "remove":
        print(json.dumps(remove(a.args[0], " ".join(a.args[1:])), indent=1))
    elif a.cmd == "refresh":
        print(json.dumps(refresh(), indent=1, default=str))
    elif a.cmd == "rescreen":
        print(json.dumps(rescreen(a.args, max_usd=a.max_usd), indent=1, default=str))
    else:
        print(json.dumps(run(by_hand=a.by_hand, max_seeds=a.seeds, max_usd=a.max_usd), indent=1, default=str))


if __name__ == "__main__":
    main()
