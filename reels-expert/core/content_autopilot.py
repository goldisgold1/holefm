"""content_autopilot (ap1129 CS, Nov 29 2026; first grid + Stories changed by ap1129 GRID the same day): carousels on the autopilot,
built OFF. Stories are NEVER sent by the machine (owner, below).

OWNER Nov 29 (Vincent): "carousel send is automatic base on the other one where elle still need to approve it"; "we are copying
competitor so when we iterate the grid we are iterating her world as well"; "lets make stories send by elle since she only need to do
it every 14 days"; US package on the first grid: "Yes we will". Design: /root/ap1129/GRID/DESIGN.md.
  First grid = ONE world: all 6 carousels from ONE creator, the closest girl like her (her look group on the market map, then guarded
  same-build groups) who has 6 usable carousels, her pins first, then her best grid carousels. A closer girl with fewer than 6 is
  skipped (said in the reason). No single girl with 6 = the old cluster method, marked "mixed, no single world". No girls like her
  on the map = the old cluster method, said so. A stale map = the grid waits. The record keeps the creator (world), the next closest
  creators (candidates for a later try; the later-try trigger is NOT built), her pins and highlight names to mirror (for Elle only).
  Grid sends ask for the US package (copy_mode "usr"); hook H7 is installed (CARHOOKS Nov 29): carousel_sourcing.send carries it.
  A send path without it still refuses in real_send_carousel (held): never sent as a direct copy.
  Hook H1 installed (CARHOOKS Nov 29): carousel_sourcing.send takes this autopilot as the sender only while sender_refusal() is None
  (switch, carousel part, R-CONTENT-AUTO in force, Higgsfield usable). Higgsfield not usable / unknown = every carousel send of the
  run is held with a time (higgsfield_gate, once per run, before any uncertain record).
The text below is the CS build of the same morning; where it says Stories are sent, read: not any more.

What it does when switched on: the one step between "a source is sorted" and "it is made" that only a person does today, the SEND.
  1 First grid   a model's first Instagram account in Stage A or Stage B and no grid record -> 6 carousels from her CONFIRMED carousel
                 clusters (highest market score first, round robin), best sorted source first (Analyst-passed, then the automatic
                 label core/carousel_labels with no text on any slide and every slide on the server; highest outlier x, then likes;
                 a creator not yet in the set first). Each is sent to its cluster with ALL her Stage A + Stage B accounts ticked:
                 the same grid on every account (R-POST-ACCOUNTS gives each ticked account its own copy).
  2 Week need    after the 6 grid sends AND once her grid passed the profile check (R-CONTENT-AUTO 4; SWITCHON2 Nov 29): the
                 existing weekly runway split (carousel_sourcing.needed_by_cluster) is filled with the next best sorted sources.
                 Never above that number. The profile check = her Profile fit gate (R-FIT-LADDER step 3) as the one judge reads it
                 (pmf_ladder.api_get -> fit gates "profile" state "done"); not passed, not read, unknown or unreadable = wait, held.
  3 Story need   story_sources.needed_live (the one Story count): a type short and its next pick due -> that many items of that type,
                 only from creators whose positioning badge "matches" hers or items labelled persona fit yes for her persona; never
                 one labelled "does not fit", a paused creator, an item already sent. Type: call-to-action box -> cta_selfie; format
                 says selfie -> selfie; format says scenery + a picture + no overlay text -> scenery_daily (GUESS on the words).
Everything after the send already runs: the Analyst score and audit, the Carousel Maker, the Story image feed and Image Producer,
the media tool BOTH, Elle's Approve (R-COO-CONTENT-OK, kept), the post gates, Zernio for plain Stories, the phone for carousels and
call-to-action Stories (R-PHONE-PUBLISH).

Sends go ONLY through the existing paths: carousel_sourcing.send(code, person, cluster=, accounts=) and story_inspo.send(item_id,
purpose, by=, model=). Both refuse anyone but Vincent or Elle today (_need_person); that refusal is recorded as "refused" with a hold.
Those two files need a hook (H1, H2) before anything can pass; this module never impersonates a person.

Gates (plan(), pure; any missing one = nothing is sent, with the reason): switch on + the part's switch; the proposed rule RULE in force
in the rule table; the Autopilot master on; the model live; autopilot_scope "profile" = auto for the model (profile, grid and Stories
are the profile half, R-FIT-LADDER).

Once only: each send has a key (carousel:<code> / story:<item>) written "uncertain" and synced BEFORE the call, then "sent" or
"refused". An uncertain key is never sent again by the machine; the run stops at the first doubtful send. The grid is recorded once
per model (before its sends) and never re-planned here.

Caps: none new. Sends are bounded by the existing need numbers (6, the weekly runway, the 14-day Story need). Spend stays with the
bridge caps (spend_caps), the Story image feed's own 2 jobs a day and R-CAROUSEL-PACE.

Switch: state/content_autopilot.json {"on": false, "carousels": false, "stories": false} (each exactly true to act).
Ledger:  state/content_autopilot_ledger.json {"v", "items": {key: rec}, "grids": {model: grid}, "holds": [...]} (this module only).
CLI:  python -m core.content_autopilot plan   read only: what it would send today, per model and account, and why not
      python -m core.content_autopilot run    acts only when the switch is on (as root: the Story store is root-only)
State dir: CONTENT_AUTOPILOT_STATE_DIR (tests)."""
from __future__ import annotations

import fcntl
import json
import os
import statistics as st
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = Path(os.environ.get("CONTENT_AUTOPILOT_STATE_DIR") or ROOT / "state")
UTC = timezone.utc
DEFAULTS = {"on": False, "carousels": False, "stories": False, "persona_grid": False}   # storycar-1203: persona_grid
AUTOPILOT = "hole.fm autopilot"
RULE = "R-CONTENT-AUTO"            # PROPOSED, not filed: the machine may send sorted sources (text in /root/ap1129/CS/REPORT.txt)
SCOPE_STAGE = "profile"           # core/autopilot_scope stage that owns profile, grid and Stories
GRID_SET = 6                      # owner: a grid is 6 carousels (pending R-GRID-TRY)
GRID_STAGES = ("stage_a", "stage_b")
STORY_TYPES = ("cta_selfie", "selfie", "scenery_daily")
TYPE_WORDS = {"cta_selfie": "call-to-action selfie", "selfie": "selfie", "scenery_daily": "scenery / daily life"}
CAROUSEL_KINDS = ("carousel", "photo")
# OWNER Nov 29 (Vincent): "lets make stories send by elle since she only need to do it every 14 days". The machine never sends a Story
# source: Elle sends them (story_inspo.send, her path, unchanged) every 14 days and approves. Only the owner changes this line.
STORIES_BY_MACHINE = True
PIN_SLOTS = 3                     # Instagram pins 3 posts top left
MAP_STALE_DAYS = 7                # GUESS: look groups older than this = stale map, the once-only grid waits
GRID_COPY_MODE = "usr"            # owner Nov 29 "Yes we will": the first grid carries the US package (carousel_sourcing._usr_package)
LIMITS = {"max_age_days": 90, "min_slides": 2, "max_slides": 20}   # carousel_sourcing.MAX_AGE_DAYS / MIN_SLIDES / MAX_SLIDES (read live)
NO_WORLD = "mixed, no single world"
WORLD_TRY_CAP = 3                 # TARGET (owner may change): world tries per model, same as looks; try 4+ = owner decision
# Owner Nov 29: a grid carousel's first purpose is link taps (profile visitor -> link tap / follow); traffic comes second. The grid is
# judged by the EXISTING profile bar (read from the rule table, never copied here): R-FIT-LADDER step 3 "Profile fit" and the try
# judging of R-KPI-GUIDE. No new pass bar, no number in this file.
PROFILE_RULES = ("R-FIT-LADDER", "R-KPI-GUIDE")
JUDGED_HOW = ("by the profile: link taps and follows per profile visit, per account, before and after the grid; never failed on "
              "reach or views (traffic carousels keep the reach rules)")
_OTHERS = None
# Owner Nov 29: grid carousels need STRICT US cues (a carousel pushed abroad hurts the account's US share for its Reels).
# carousel2-1202 C-CS05 (decision A31, Dec 2: "Carousel creators use the production bar (English or no speech), not US 60. This was
# a code bug behind R-SOURCE-US"; Vincent Dec 1: "remove that US thingy to be a good stage a, thats only for qualifcations if its a
# new and we dont have qualifcations bank"; "we always use the subtle cue anyway"): a creator is eligible as her world (or as a
# fallback grid source) when at least half of her judged source Reels (state/source_video_fit.json) pass the PRODUCTION bar of
# R-SOURCE-US, English or no speech (core/cluster_bank.source_us_ok, the language part LANG_MIN of 30, read live; never copied
# here). The whole US 60 stays only for a new model's Qualification. The grid still asks for the US package (copy_mode usr), so the
# US cue is ours. No reading stored = not eligible (never guessed).


# ------------------------------------------------------------------ switch + ledger
def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _switch_file() -> Path:
    return STATE / "content_autopilot.json"


def _ledger_file() -> Path:
    return STATE / "content_autopilot_ledger.json"


def switch(path: Path | None = None) -> dict:
    """The owner's switch, read only. Anything unexpected reads as off."""
    d = _load(path or _switch_file(), None)
    d = d if isinstance(d, dict) else {}
    out = {k: d.get(k) is True for k in DEFAULTS}
    out["stories"] = out["stories"] and STORIES_BY_MACHINE      # owner Nov 29: Stories are sent by Elle, whatever the file says
    return out


def ledger() -> dict:
    p = _ledger_file()
    d = _load(p, None)
    if d is None and p.exists():
        raise RuntimeError("content autopilot ledger unreadable: nothing is sent until a person looks")
    d = d if isinstance(d, dict) else {}
    d.setdefault("v", 1)
    d.setdefault("items", {})
    d.setdefault("grids", {})
    d.setdefault("holds", [])
    return d


def _save_ledger(d: dict) -> None:
    p = _ledger_file()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False, default=str)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# ------------------------------------------------------------------ pure pickers
def _x_of(posts: dict) -> dict:
    """{code: outlier x} = likes / the creator's median likes (the carousel_sources measure)."""
    by = {}
    for c, p in posts.items():
        if isinstance(p, dict) and isinstance(p.get("likes"), (int, float)):
            by.setdefault(str(p.get("creator") or ""), []).append(float(p["likes"]))
    med = {k: st.median(v) for k, v in by.items() if v}
    out = {}
    for c, p in posts.items():
        if isinstance((p or {}).get("x"), (int, float)):
            out[c] = float(p["x"])                      # the scraper's own stored x (carousel_sources.rescore) wins
            continue
        m = med.get(str((p or {}).get("creator") or ""))
        out[c] = round(float(p["likes"]) / m, 3) if m and isinstance((p or {}).get("likes"), (int, float)) else 0.0
    return out


def carousel_pool(car: dict) -> dict:
    """{cluster: [source rows, best first]} of sorted sources the machine may send, confirmed clusters only.
    A source already in carousel_sourcing (sent by anyone, any status) is never a new send; one that PASSED the Analyst and has no
    copy yet is listed first with from 'passed' (no send needed, it already flows)."""
    clusters = car.get("clusters") or {}
    conf = {k for k, v in clusters.items() if (v or {}).get("status") == "confirmed"}
    posts, labels, items = car.get("posts") or {}, car.get("labels") or {}, car.get("items") or {}
    ready = car.get("media_ready") or {}
    x = _x_of(posts)
    pool: dict = {k: [] for k in conf}
    for code, it in items.items():
        rv = (it or {}).get("review") or {}
        cc = str(rv.get("cluster") or "").upper()
        if rv.get("verdict") == "pass" and it.get("status") != "cancelled" and cc in conf and not (it.get("copy") or {}).get("job_id"):
            p = posts.get(code) or {}
            pool[cc].append({"code": code, "cluster_id": cc, "creator": it.get("creator") or p.get("creator"), "from": "passed",
                             "x": x.get(code, 0.0), "likes": p.get("likes") or 0, "url": it.get("url") or p.get("url")})
    for code, lab in labels.items():
        cc = str((lab or {}).get("cluster_guess") or "").upper()
        p = posts.get(code) or {}
        if cc not in conf or code in items or p.get("kind") not in CAROUSEL_KINDS:
            continue
        if ((lab or {}).get("facts") or {}).get("on_slide_text"):
            continue                                   # no text on any slide, ever (R-CAROUSEL-MIX)
        if not ready.get(code):
            continue                                   # the Analyst and the maker need every slide on the server
        pool[cc].append({"code": code, "cluster_id": cc, "creator": p.get("creator"), "from": "label", "x": x.get(code, 0.0),
                         "likes": p.get("likes") or 0, "url": p.get("url")})
    for cc in pool:
        pool[cc].sort(key=lambda r: (r["from"] != "passed", -float(r["x"] or 0), -float(r["likes"] or 0), str(r["code"])))
    return pool


def _cluster_order(clusters: dict, pool: dict) -> list:
    return sorted(pool, key=lambda k: (-float((clusters.get(k) or {}).get("market_score") or 0), str(k)))


def pick_grid(car: dict, n: int = GRID_SET) -> tuple:
    """(picks, why). Round robin over confirmed clusters by market score; per cluster the best source, a creator not yet in the set
    first. Fewer than n = no grid (a grid is a set), why says how many."""
    clusters = car.get("clusters") or {}
    pool = carousel_pool(car)
    order = _cluster_order(clusters, pool)
    queues = {k: list(pool[k]) for k in order}
    picks, creators = [], set()
    while len(picks) < n and any(queues.values()):
        for k in order:
            q = queues[k]
            if not q or len(picks) >= n:
                continue
            i = next((j for j, r in enumerate(q) if r["creator"] not in creators), 0)
            r = q.pop(i)
            creators.add(r["creator"])
            picks.append({"n": len(picks) + 1, **r, "cluster": (clusters.get(k) or {}).get("name") or k})
    if len(picks) < n:
        return [], (f"only {len(picks)} of {n} sorted carousel sources are ready in her confirmed carousel clusters "
                    f"({', '.join(order) or 'none confirmed'}): a grid is a set of {n}")
    return picks, None


def _ts(s) -> float | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp() if s else None
    except ValueError:
        return None


def _send_refusal(post: dict, limits: dict, now: datetime) -> str | None:
    """The send path's own refusals (carousel_sourcing.send), checked before a grid pick so every pick can really be sent."""
    lim = {**LIMITS, **(limits or {})}
    if (post or {}).get("kind") != "carousel":
        return "a photo post: the send path takes carousels (2+ slides) only"
    n = int(post.get("slides") or 0)
    if n and not lim["min_slides"] <= n <= lim["max_slides"]:
        return f"{n} slides: the send path takes {lim['min_slides']}-{lim['max_slides']}"
    t = _ts(post.get("posted_at"))
    if t and (now.timestamp() - t) / 86400 > lim["max_age_days"]:
        return f"posted {int((now.timestamp() - t) / 86400)} days ago: the send path takes the last {lim['max_age_days']} days"
    return None


def _girl_rows(car: dict, handle: str, now: datetime) -> tuple:
    """(usable rows, held rows) of ONE girl's carousels. Usable = every safeguard of the cluster method (label present, no text on any
    slide, every slide on the server, cluster CONFIRMED (her automatic label, never invented), never sent before) + the send path's
    own refusals. Each row says if it is pinned and if it is still in her visible grid."""
    clusters = car.get("clusters") or {}
    conf = {k for k, v in clusters.items() if (v or {}).get("status") == "confirmed"}
    posts, labels, items = car.get("posts") or {}, car.get("labels") or {}, car.get("items") or {}
    ready = car.get("media_ready") or {}
    prof = (car.get("profiles") or {}).get(handle) or {}
    pins, grid = set(prof.get("pinned") or []), list(prof.get("grid") or [])
    x = _x_of(posts)
    ok, held = [], []
    for code, p in posts.items():
        if str((p or {}).get("creator") or "").lower() != handle:
            continue
        lab = labels.get(code)
        cc = str((lab or {}).get("cluster_guess") or "").upper()
        it = items.get(code)
        rv = (it or {}).get("review") or {}
        passed = bool(it) and rv.get("verdict") == "pass" and it.get("status") != "cancelled" and not (it.get("copy") or {}).get("job_id")
        why = None
        if it and not passed:
            why = f"already sent by {it.get('sent_by') or 'a person'}"
        elif not lab:
            why = "not labelled yet: no proof that no slide carries text"
        elif (lab.get("facts") or {}).get("on_slide_text"):
            why = "text on a slide"
        elif cc not in conf:
            why = f"labelled {cc or 'no cluster'}: not one of the confirmed carousel clusters"
        elif not ready.get(code):
            why = "slides not on the server"
        else:
            why = _send_refusal(p, car.get("limits"), now)
        row = {"code": code, "cluster_id": cc, "creator": handle, "from": "passed" if passed else "label", "x": x.get(code, 0.0),
               "likes": p.get("likes") or 0, "url": p.get("url"), "pinned": code in pins or bool(p.get("pinned")),
               "in_grid": code in grid, "grid_pos": grid.index(code) if code in grid else None,
               "solo": solo_share(lab), "posted_ts": _ts(p.get("posted_at")), "posted_at": p.get("posted_at")}
        if why:
            held.append({"code": code, "creator": handle, "pinned": row["pinned"], "why": why})
        else:
            ok.append(row)
    return ok, held


def solo_share(lab: dict) -> float | None:
    """GUESS: share of slides that show her alone, read from the labeller's own slide words (facts.slides_seen): a slide that names
    other people (two women, friends, a man, a group...) does not present her alone. Lifestyle slides (food, places) still count as
    her world. None = no slide words stored."""
    global _OTHERS
    import re
    if _OTHERS is None:
        _OTHERS = re.compile(r"\b(two|three|four|five|several|group of|2|3|4)\s+(women|girls|people|friends|men|guys)\b|"
                             r"\b(man|men|guy|guys|boyfriend|couple|friends|crowd|people|others|another (woman|girl))\b", re.I)
    seen = [str(x) for x in ((lab or {}).get("facts") or {}).get("slides_seen") or []]
    if not seen:
        return None
    return round(1 - sum(1 for x in seen if _OTHERS.search(x)) / len(seen), 3)


def _world_order(rows: list, n: int) -> list:
    """A real grid, for link taps (owner Nov 29), NEVER ranked by views, likes, reach or outlier x: up to PIN_SLOTS of her pinned
    carousels first, then the posts that present her (her alone on camera: solo_share, GUESS from the slide words), newest first."""
    key = lambda r: (r["from"] != "passed", -(r["solo"] if r["solo"] is not None else 0.5), -(r["posted_ts"] or 0), str(r["code"]))
    pins = sorted([r for r in rows if r["pinned"]], key=key)[:PIN_SLOTS]
    rest = sorted([r for r in rows if r not in pins], key=key)
    return (pins + rest)[:n]


def _cluster_fill(car: dict, n: int, now: datetime) -> list:
    """The cluster method (the CS build's pick_grid: confirmed clusters by market score, round robin, best source first, a new creator
    first) with the send path's own refusals checked too. May return fewer than n."""
    clusters, posts = car.get("clusters") or {}, car.get("posts") or {}
    pool = carousel_pool(car)
    for k in pool:
        pool[k] = [r for r in pool[k] if (r["from"] == "passed" or not _send_refusal(posts.get(r["code"]) or {}, car.get("limits"), now))
                   and us_eligible(car, str(r.get("creator") or ""))[0]]     # strict US on the grid, owner Nov 29
    order = _cluster_order(clusters, pool)
    queues = {k: list(pool[k]) for k in order}
    picks, creators = [], set()
    while len(picks) < n and any(queues.values()):
        for k in order:
            q = queues[k]
            if not q or len(picks) >= n:
                continue
            i = next((j for j, r in enumerate(q) if r["creator"] not in creators), 0)
            r = q.pop(i)
            creators.add(r["creator"])
            picks.append({**r, "cluster": (clusters.get(k) or {}).get("name") or k, "via": "clusters"})
    return picks


def us_eligible(car: dict, handle: str) -> tuple:
    """(eligible, why). C-CS05 / A31: the R-SOURCE-US production bar (English or no speech) on at least half of her judged source
    Reels (car['creator_us'][h]['pass'] of 'n'; car['us_bar'] = cluster_bank.LANG_MIN, read live). No bar or no reading = not
    eligible (never guessed)."""
    bar = car.get("us_bar")
    r = (car.get("creator_us") or {}).get(str(handle).lower()) or {}
    if not isinstance(bar, (int, float)):
        return False, "the R-SOURCE-US production bar could not be read: no creator is eligible"
    if not r.get("n") or not isinstance(r.get("pass"), int):
        return False, "no US reading stored for her (no judged source Reels): not eligible, never guessed"
    if 2 * r["pass"] < r["n"]:
        return False, (f"English or no speech on only {r['pass']} of {r['n']} judged Reels (under half): under the R-SOURCE-US "
                       "production bar")
    return True, f"English or no speech on {r['pass']} of {r['n']} judged Reels: passes the R-SOURCE-US production bar"


def pick_first_grid(car: dict, like_her, now: datetime, n: int = GRID_SET, try_n: int = 1, used=()) -> tuple:
    """(picks, hold_why, record) for grid try `try_n` of one model. One try = one world = ONE creator (owner Nov 29).
    `used` = creators already used for this model in earlier tries: skipped. hold_why set = no grid now (record None)."""
    if int(try_n) > WORLD_TRY_CAP:
        return [], f"{WORLD_TRY_CAP} worlds tried, owner decision needed", None
    used = {str(h).lower() for h in used or ()}
    lh = like_her if isinstance(like_her, dict) else None
    girls = [g for g in ((lh or {}).get("girls") or []) if isinstance(g, dict) and g.get("handle")]
    # closest first; equal closeness keeps the map's order (no invented tiebreak)
    girls = [g for _, g in sorted(enumerate(girls), key=lambda ig: (-float(ig[1].get("closeness") or 0), ig[0]))]
    handles = [str(g["handle"]).lower() for g in girls]
    base = {"try": try_n, "look_group": (lh or {}).get("group"), "look": (lh or {}).get("look"), "girls": handles,
            "map_at": (lh or {}).get("at"), "used_before": sorted(used),
            "judged_by": {"rules": list(PROFILE_RULES), "how": JUDGED_HOW,
                          "note": "no new pass bar: the numbers live only in the rule table (state/rules_of_record.json)"}}

    looked = []

    def looked_now():
        return list(looked)

    def fallback(reason):
        picks = _cluster_fill(car, n, now)
        if len(picks) < n:
            return [], (f"{reason}; the cluster method has only {len(picks)} of {n} sorted carousel sources ready in her confirmed "
                        f"carousel clusters: a grid is a set of {n}"), None
        return picks, None, {**base, "basis": "clusters", "world": None, "candidates": [], "mirror": None, "looked": looked_now(),
                             "why": f"{NO_WORLD}: {reason}; all {n} by the cluster method"}

    if not lh or lh.get("error") or not girls:
        detail = (lh or {}).get("error") or ("her look group has no girls" if lh else "her look is not on the market map")
        return fallback(f"no girls like her on the market map ({detail})")
    t = _ts(lh.get("at"))
    if t is None:
        return [], "the market map's look groups carry no time: treated as stale, the first grid (once only) waits for a fresh map", None
    age = (now.timestamp() - t) / 86400
    if age > MAP_STALE_DAYS:
        return [], (f"the market map's look groups are {int(age)} days old (over {MAP_STALE_DAYS}, GUESS): the first grid is once "
                    "only, so it waits for a fresh map"), None
    looked, held_all, world, rows_w = [], [], None, None
    for h, g in zip(handles, girls):
        if h in used:
            looked.append({"handle": h, "closeness": g.get("closeness"), "usable": None, "skipped": "used in an earlier try"})
            continue
        rows, held = _girl_rows(car, h, now)
        us_ok, us_why = us_eligible(car, h)
        looked.append({"handle": h, "closeness": g.get("closeness"), "usable": len(rows), "us_eligible": us_ok, "us": us_why,
                       "us_reading": (car.get("creator_us") or {}).get(h)})
        held_all += held
        if world is None and us_ok and len(rows) >= n:
            world, rows_w = h, rows
    stop = handles.index(world) if world else len(handles)
    skipped = [r for r in looked if r.get("usable") is not None and handles.index(r["handle"]) < stop]
    us_skipped = [r for r in skipped if not r.get("us_eligible")]
    skip_txt = "; ".join(f"closer girl {handles.index(r['handle']) + 1} skipped: " + (r["us"] if not r.get("us_eligible") else
                         f"only {r['usable']} usable carousels") for r in skipped)
    if us_skipped:
        skip_txt += f"; {len(us_skipped)} closer creator(s) skipped on the US gate (R-SOURCE-US)"
    if world is None:
        return fallback(f"no single girl like her has {n} usable carousels ({len(looked)} looked at"
                        + (f"; {skip_txt}" if skip_txt else "") + ")"
                        + f"; {sum(1 for r in looked if r.get('usable') is not None and not r.get('us_eligible'))} of them not US-eligible")
    picks = [{**r, "cluster": ((car.get("clusters") or {}).get(r["cluster_id"]) or {}).get("name") or r["cluster_id"],
              "via": "girls_like_her"} for r in _world_order(rows_w, n)]
    prof = (car.get("profiles") or {}).get(world) or {}
    rec = {**base, "basis": "girls_like_her", "world": world, "world_us": next(r["us"] for r in looked if r["handle"] == world),
           "looked": looked,
           "candidates": [r for r in looked if r["handle"] != world and r.get("skipped") is None],
           "mirror": {"pins": list(prof.get("pinned") or []), "highlights": list(prof.get("highlights") or []),
                      "note": "pins / highlights to mirror: information for Elle; the machine does nothing with highlights"},
           "held_out": [x for x in held_all if x["creator"] == world][:30],
           "why": (f"one world: all {n} from the girl like her ranked {stop + 1} of {len(girls)} on the market map (look group "
                   f"{base['look_group']}: {base['look'] or ''}), pins first ({sum(1 for p in picks if p['pinned'])} pinned), then "
                   "posts that present her; ranked by: pinned, then one woman on camera (GUESS, read from the labeller's slide words; "
                   f"{sum(1 for p in picks if p['solo'] is None)} with no slide words), then newest; never by views, likes or reach"
                   + (f"; {skip_txt}" if skip_txt else ""))}
    return picks, None, rec


def story_type(it: dict) -> str | None:
    lab = (it or {}).get("labels") or {}
    fmt = str(lab.get("format") or "").lower()
    if ((lab.get("cta") or {}).get("box")):
        return "cta_selfie"
    if "selfie" in fmt:
        return "selfie"
    if "scenery" in fmt and it.get("media_type") == "image" and not lab.get("overlay_text"):
        return "scenery_daily"
    return None


def story_pool(sto: dict, persona: str | None) -> dict:
    """{type: [item ids, oldest-sent order irrelevant: newest first]} the machine may send for this model."""
    items, badges, paused = sto.get("items") or {}, sto.get("badges") or {}, set(sto.get("paused") or [])
    out = {t: [] for t in STORY_TYPES}
    for iid, it in sorted(items.items(), key=lambda kv: str((kv[1] or {}).get("taken_at") or ""), reverse=True):
        if not isinstance(it, dict) or it.get("sent") or it.get("skipped") or it.get("handle") in paused:
            continue
        if it.get("media_type") != "image":
            continue                                   # image jobs and the scenery repost take pictures only
        pf = (it.get("labels") or {}).get("persona_fit") or {}
        if pf.get("fit") == "no" or (pf.get("persona") and persona and pf.get("persona") != persona):
            continue
        fit_yes = pf.get("fit") == "yes" and persona and pf.get("persona") == persona
        if badges.get(it.get("handle")) != "matches" and not fit_yes:
            continue                                   # Story sources = creators whose positioning matches hers (R-STORY-ROLE)
        t = story_type(it)
        if t:
            out[t].append(iid)
    return out


# ------------------------------------------------------------------ the planner (pure)
def _dec(part, model, key, action, why, args):
    return {"part": part, "model": model, "key": key, "action": action, "why": why, "args": args}


def profile_check_of(data, code=200) -> dict:
    """Pure. pmf_ladder.api_get(...) answer -> {model id: {"passed": True | False | None, "why": plain words}}. Only the gate's state
    is kept (no rate, no count). passed True only when the Profile fit gate reads "done"; no fit / no gate = None (not read)."""
    if code != 200 or not isinstance(data, dict):
        return {}
    out = {}
    for m in data.get("models") or []:
        if not isinstance(m, dict) or not m.get("id"):
            continue
        fit = m.get("fit") if isinstance(m.get("fit"), dict) else None
        g = next((x for x in (fit or {}).get("gates") or [] if isinstance(x, dict) and x.get("key") == "profile"), None)
        st = (g or {}).get("state")
        if g is None:
            out[str(m["id"])] = {"passed": None, "why": "her Profile fit is not read yet"}
        elif st == "done":
            out[str(m["id"])] = {"passed": True, "why": "her Profile fit passed"}
        elif st == "here":
            out[str(m["id"])] = {"passed": False, "why": "her Profile fit has not passed yet"}
        else:
            out[str(m["id"])] = {"passed": False, "why": "her Profile fit is not reached yet (a step above it has not passed)"}
    return out


PERSONA_GRID_PART = "persona_grid"


def _pg_key(mid: str, n) -> str:
    return f"{mid}#persona{n}"


def persona_grids(mid: str, m: dict, car: dict, accs: list, led_grids: dict, now: datetime, why_off: list, led_items: dict,
                  sent_items: dict) -> dict:
    """storycar-1203 (Vincent Dec 3 2026: "Carousels work with the grid builder when a link-tap persona is picked for her (persona
    gate 3; the Strategist runs it). The grid is ONE world from that creator (6 first)"). For each running profile-half persona
    version (m["profile_tests"]: {n, accounts, creator}) without a grid record: the creator the Strategist chose (creator) or, if
    none, the closest girl like her not used by an earlier grid (pick_first_grid's world method). Recorded under <model>#persona<n>;
    each pick is a send decision of part persona_grid to the test's accounts with the US package; skipped with the reasons while
    any gate or the persona_grid switch is off."""
    out = {"decisions": [], "holds": [], "grids": {}}
    used = {str(g.get("world") or "").lower() for g in led_grids.values() if g.get("world")}
    for tst in m.get("profile_tests") or []:
        n, gk = tst.get("n"), _pg_key(mid, tst.get("n"))
        acc_ids = sorted(set(tst.get("accounts") or []) & {a["id"] for a in accs}) or sorted(a["id"] for a in accs)
        if not acc_ids:
            out["holds"].append({"model": mid, "part": PERSONA_GRID_PART, "why": f"persona test {n}: no Instagram account in Stage A/B"})
            continue
        grid = led_grids.get(gk)
        if grid is None:
            lh = m.get("like_her")
            if tst.get("creator"):   # the Strategist's chosen creator: her world only
                h = str(tst["creator"]).lstrip("@").lower()
                lh = dict(lh or {}, girls=[{"handle": h, "closeness": 1.0}], at=(lh or {}).get("at") or _iso(now))
            tries = 1 + sum(1 for k in led_grids if k == mid or str(k).startswith(mid + "#persona"))   # her first grid is try 1
            picks, why, meta = pick_first_grid(car, lh, now, try_n=tries, used=() if tst.get("creator") else used)
            if not why and (meta or {}).get("basis") != "girls_like_her":   # one world only (Vincent Dec 3): never a mixed grid
                why = ("no single creator like her has " + str(GRID_SET) + " usable carousels (" + str((meta or {}).get("why") or "")[:200]
                       + "): the persona test grid waits; the Strategist can name a creator (fields.grid @handle)")
            if why or (tst.get("creator") and (meta or {}).get("world") != str(tst["creator"]).lstrip("@").lower()):
                out["holds"].append({"model": mid, "part": PERSONA_GRID_PART, "why": f"persona test {n}: " + (why or (
                    f"@{str(tst['creator']).lstrip('@')} has not {GRID_SET} usable carousels: her world cannot fill a grid"))})
                continue
            grid = {"model": mid, "persona_test": n, "planned_at": _iso(now), "accounts": acc_ids, **meta,
                    "picks": [{**pk, "n": i + 1} for i, pk in enumerate(picks)], "new": True,
                    "judged_by": {"gate": "persona gate 3: link taps per profile visit", "line": 0.30, "sample": "200 profile visits",
                                  "rule": "R-FIT-LADDER / persona_reads profile half"}}
        out["grids"][gk] = grid
        for pk in grid.get("picks") or []:
            key = f"carousel:{pk['code']}"
            why = list(why_off)
            rec = led_items.get(key)
            if rec and rec.get("status") != "refused":
                why.append(f"already {rec.get('status')} by the autopilot at {rec.get('at')}")
            elif pk["code"] in sent_items:
                why.append(f"already sent by {(sent_items[pk['code']] or {}).get('sent_by') or 'a person'}")
            out["decisions"].append(_dec(PERSONA_GRID_PART, mid, key, "skip" if why else "send", why,
                                         {"code": pk["code"], "cluster": pk["cluster_id"], "accounts": list(grid.get("accounts") or acc_ids),
                                          "copy_mode": GRID_COPY_MODE, "grid_key": gk,
                                          "words": f"persona test {n} grid, carousel {pk['n']} of {GRID_SET} (world @{grid.get('world')})"}))
    return out


def plan(snap: dict, state: dict, now: datetime) -> dict:
    """-> {"decisions": [...], "holds": [...], "grids": {model: grid}}. Reads only its arguments."""
    sw = state.get("switch") or dict(DEFAULTS)
    led = state.get("ledger") or {}
    led_items, led_grids = led.get("items") or {}, led.get("grids") or {}
    glob = []
    if not snap.get("rule_live"):
        glob.append("the rule that lets the machine send sorted sources is not in force (proposed, waits for the owner)")
    if not snap.get("autoloop_on"):
        glob.append("Autopilot mode is off (the master switch)")
    car = snap.get("carousel") or {}
    sent_items = car.get("items") or {}
    today = now.astimezone(UTC).strftime("%Y-%m-%d")
    out, holds, grids = [], [], {}
    week_left = {str(k).upper(): int(v or 0) for k, v in (car.get("need_by_cluster") or {}).items()}
    # Antifragile: the autopilot's own sends that the stores do not show yet still count against the need (a late or stale read
    # never makes it send the same need twice). Only "sent" / "uncertain" records count; a refusal made nothing.
    for k, r in led_items.items():
        a = (r or {}).get("args") or {}
        if (r or {}).get("status") in ("sent", "uncertain") and r.get("part") == "carousel_week" and a.get("code") not in sent_items:
            cc = str(a.get("cluster") or "").upper()
            if cc in week_left:
                week_left[cc] = max(0, week_left[cc] - 1)
    for mid, m in sorted((snap.get("models") or {}).items()):
        if (m or {}).get("status") != "live":
            continue
        gates = list(glob)
        try:   # m1freeze-1210: temporary per-model spend freeze (already-made stock still posts)
            import slot_plan as _SP_FRZ
            if _SP_FRZ.is_frozen(mid):
                gates.append(f"model {mid} spend frozen by Vincent: {_SP_FRZ.freeze_reason(mid)[:140]}")
        except Exception:  # noqa: BLE001
            pass
        if m.get("scope") != "auto":
            gates.append(f"the profile stage is {m.get('scope') or 'manual'} for this model (autopilot scope: only auto sends)")
        accs = [a for a in snap.get("accounts") or [] if a.get("model") == mid and a.get("platform") == "instagram"
                and a.get("stage") in GRID_STAGES]
        acc_ids = sorted(a["id"] for a in accs)

        # ---- carousels: first grid, then the weekly need
        cwhy = gates + ([] if sw.get("on") and sw.get("carousels") else ["carousel autopilot switch is off"])
        grid = led_grids.get(mid)
        grid_sent = False
        if accs:
            if grid is None:
                picks, why, meta = pick_first_grid(car, m.get("like_her"), now)
                if why:
                    holds.append({"model": mid, "part": "grid", "why": why})
                else:
                    picks = [{**pk, "n": i + 1} for i, pk in enumerate(picks)]
                    grid = {"model": mid, "planned_at": _iso(now), "accounts": acc_ids, **meta, "picks": picks, "new": True}
                    if isinstance(grid.get("judged_by"), dict):
                        grid["judged_by"] = {**grid["judged_by"], "in_force_now": snap.get("profile_rules_in_force")}
            if grid is not None:
                grids[mid] = grid
                missing = [a for a in acc_ids if a not in (grid.get("accounts") or [])]
                if missing and not grid.get("new"):
                    holds.append({"model": mid, "part": "grid", "why": (
                        f"account(s) {', '.join(missing)} entered Stage A after her grid was sent; adding an account to a source "
                        "already sent needs a step in core/carousel_sourcing that does not exist yet (hook H4)")})
                done = 0
                for pk in grid.get("picks") or []:
                    key = f"carousel:{pk['code']}"
                    rec = led_items.get(key)
                    why = list(cwhy)
                    if rec and rec.get("status") != "refused":      # a clear refusal made nothing: it may be tried again
                        why.append(f"already {rec.get('status')} by the autopilot at {rec.get('at')}"
                                   + (" (uncertain: never re-sent; a person checks carousel_sourcing)" if rec.get("status") == "uncertain" else ""))
                        done += rec.get("status") == "sent"
                    elif pk["code"] in sent_items:
                        why.append(f"already sent by {(sent_items[pk['code']] or {}).get('sent_by') or 'a person'}")
                        done += 1
                    elif pk.get("from") == "passed":
                        why.append("already passed the Analyst: it flows without a send")
                        done += 1
                    out.append(_dec("grid", mid, key, "skip" if why else "send", why,
                                    {"code": pk["code"], "cluster": pk["cluster_id"], "accounts": list(grid.get("accounts") or acc_ids),
                                     "copy_mode": GRID_COPY_MODE,
                                     "words": f"first grid, carousel {pk['n']} of {GRID_SET} (content autopilot)"}))
                grid_sent = done >= len(grid.get("picks") or [])
        # ---- storycar-1203: a link-tap persona test (gate 3) gets its own grid: one creator's world, 6 carousels
        pg = persona_grids(mid, m, car, accs, led_grids, now, gates + ([] if sw.get("on") and sw.get("persona_grid") else
                                                                       ["persona grid switch is off (storycar-1203, built off)"]),
                           led_items, sent_items)
        holds += pg["holds"]
        out += pg["decisions"]
        grids.update(pg["grids"])
        # weekly need: only once the grid is fully sent AND her grid passed the profile check (R-CONTENT-AUTO 4)
        need = week_left                               # shared by all models: one need number, never sent twice
        pchk = (snap.get("profile_check") or {}) if isinstance(snap.get("profile_check"), dict) else {}
        pc = pchk.get(mid) if isinstance(pchk.get(mid), dict) else {}
        if grid_sent and any(v > 0 for v in need.values()) and pc.get("passed") is not True:
            holds.append({"model": mid, "part": "carousel_week", "why": (
                "traffic carousels wait until her grid passes the profile check (R-CONTENT-AUTO 4): "
                + str(pc.get("why") or "the profile check could not be read"))})
        elif grid_sent and any(v > 0 for v in need.values()):
            taken = {p["code"] for g in list(led_grids.values()) + list(grids.values()) for p in (g.get("picks") or [])}
            taken |= {k.split(":", 1)[1] for k in led_items if k.startswith("carousel:")}
            pool = carousel_pool(car)
            for cc, n in sorted(need.items()):
                rows = [r for r in pool.get(cc) or [] if r["code"] not in taken and r["from"] == "label"][:max(0, n)]
                if len(rows) < n:
                    holds.append({"model": mid, "part": "carousel_week",
                                  "why": f"{cc}: {n} needed this week, only {len(rows)} sorted sources ready"})
                need[cc] = max(0, n - len(rows))
                for r in rows:
                    taken.add(r["code"])
                    out.append(_dec("carousel_week", mid, f"carousel:{r['code']}", "skip" if cwhy else "send", list(cwhy),
                                    {"code": r["code"], "cluster": cc, "accounts": acc_ids, "words": "weekly carousel need (content autopilot)"}))

        # ---- Stories: the 14-day need per type
        swhy = gates + ([] if sw.get("on") and sw.get("stories") else ["Story autopilot switch is off"])
        sto = (snap.get("story") or {}).get(mid) if STORIES_BY_MACHINE else None   # owner Nov 29: Stories are sent by Elle
        if sto:
            due = str(sto.get("next_pick") or "9999") <= today
            pool = story_pool(sto, m.get("persona"))
            sitems = sto.get("items") or {}
            for t in STORY_TYPES:
                n = int((sto.get("need") or {}).get(t) or 0)
                n -= sum(1 for k, r in led_items.items() if k.startswith("story:") and (r or {}).get("status") in ("sent", "uncertain")
                         and ((r.get("args") or {}).get("model"), (r.get("args") or {}).get("purpose")) == (mid, t)
                         and not ((sitems.get(k.split(":", 1)[1]) or {}).get("sent")))   # own sends the store does not show yet
                if n <= 0 or not due:
                    continue
                ids = [i for i in pool[t] if f"story:{i}" not in led_items][:n]
                if len(ids) < n:
                    holds.append({"model": mid, "part": "story", "why": (
                        f"{TYPE_WORDS[t]}: {n} needed, only {len(ids)} items from creators whose positioning matches hers")})
                for i in ids:
                    out.append(_dec("story", mid, f"story:{i}", "skip" if swhy else "send", list(swhy),
                                    {"item_id": i, "purpose": t, "model": mid}))
    return {"decisions": out, "holds": holds, "grids": grids}


# ------------------------------------------------------------------ live reads (read only) and the real send paths
def _path():
    for p in (str(HERE), str(ROOT)):
        if p not in sys.path:
            sys.path.insert(0, p)


def gather(now: datetime) -> dict:
    """Every input of plan() from the live server, read only."""
    _path()
    import autopilot_scope as AS
    import carousel_labels as CL
    import carousel_plan as CP
    import carousel_sourcing as CSG
    import models as MD
    import post_accounts as PA
    try:
        import iterate_view as IV
        rule_live = bool(IV.rule_live(RULE))
    except Exception:  # noqa: BLE001
        rule_live = False
    try:
        import autoloop as AL
        auto_on = bool(AL.mode().get("on"))
    except Exception:  # noqa: BLE001
        auto_on = False
    import story_inspo as SIN
    models = {}
    looks = None
    for m in MD.all_models():
        mid = m.get("id")
        persona = (SIN.model_picks(mid) or {}).get("persona")
        models[mid] = {"status": m.get("status"), "scope": AS.mode_for(mid, SCOPE_STAGE), "persona": persona,
                       "profile_tests": profile_tests(m)}   # storycar-1203
        if m.get("status") == "live":
            if looks is None:
                looks = _looks_safe()
            models[mid]["like_her"] = like_her(mid, looks)
    of = {a.get("profile_id"): a.get("model") for a in MD.accounts()}
    accounts = []
    for kind in ("carousel", "story"):
        for r in PA.eligible(kind, now):
            if not any(x["id"] == r["id"] for x in accounts):
                accounts.append({"id": r["id"], "model": of.get(r["id"]), "platform": r["platform"], "stage": r["stage"]})
    d = CSG.load()
    posts = CSG._posts()
    labels = CL.load().get("labels") or {}
    want = {c for c, lab in labels.items() if (lab or {}).get("cluster_guess")}
    ready = {c: bool(CSG.media_state(c, d, posts.get(c))["ready"]) for c in want if c in posts}
    reg = (CP.load_registry().get("clusters") or {})
    try:
        nbc = {r["cluster"]: r["need"] for r in CSG.needed_by_cluster(now) if r.get("need")}
    except Exception:  # noqa: BLE001
        nbc = {}
    girls = {g["handle"] for mm in models.values() for g in ((mm.get("like_her") or {}).get("girls") or [])}
    for c, p in posts.items():                       # her girls' carousels need their slide state too (not only labelled ones)
        if c not in ready and str((p or {}).get("creator") or "").lower() in girls:
            ready[c] = bool(CSG.media_state(c, d, p)["ready"])
    car = {"clusters": {k: {"status": v.get("status"), "market_score": v.get("market_score"), "name": v.get("name")} for k, v in reg.items()},
           "labels": labels, "posts": posts, "media_ready": ready, "items": d.get("items") or {}, "need_by_cluster": nbc,
           "profiles": _profiles(girls), "creator_us": _creator_us(posts), "us_bar": _us_bar(),
           "limits": {"max_age_days": CSG.MAX_AGE_DAYS, "min_slides": CSG.MIN_SLIDES, "max_slides": CSG.MAX_SLIDES}}
    story = {}
    import story_sources as SS
    raw = SIN._read()
    for mid, m in models.items():
        if m["status"] != "live":
            continue
        try:
            n = SS.needed_live(mid)
            cards, codes = SIN._cards(), SIN.model_picks(mid)      # the same badge queue_view shows Elle, for every handle
            badges = {h: (SIN.handle_source_check(h, cards.get(h), codes) or {}).get("badge") for h in raw.get("handles") or {}}
        except Exception as exc:  # noqa: BLE001
            story[mid] = {"need": {}, "error": f"{type(exc).__name__}: {exc}"}
            continue
        paused = sorted(h for h, r in (raw.get("handles") or {}).items() if not SIN.scrapable(r))
        story[mid] = {"need": {r["type"]: r.get("need") for r in n.get("types") or []}, "next_pick": n.get("next_pick"),
                      "items": raw.get("items") or {}, "badges": badges, "paused": paused}
    try:
        import iterate_view as IV2
        prof_rules = {r: bool(IV2.rule_live(r)) for r in PROFILE_RULES}
    except Exception:  # noqa: BLE001
        prof_rules = {}
    try:   # SWITCHON2: the grid's profile check, from the one judge (as autoloop._ladder_nodes reads it); a failure = {} = wait
        import pmf_ladder as PL
        profile_check = profile_check_of(*PL.api_get("Vincent"))
    except Exception:  # noqa: BLE001
        profile_check = {}
    return {"rule_live": rule_live, "autoloop_on": auto_on, "models": models, "accounts": accounts, "carousel": car, "story": story,
            "profile_rules_in_force": prof_rules, "profile_check": profile_check}


def profile_tests(m: dict) -> list:
    """storycar-1203: the model's running link-tap persona tests = profile-half persona versions with no verdict yet
    (models.json workshop.persona_versions). accounts = the profile ids the version names; creator = the world the Strategist chose
    (fields.grid when it names an @handle)."""
    out = []
    for e in ((m or {}).get("workshop") or {}).get("persona_versions") or []:
        if e.get("half") != "profile" or (e.get("read") or {}).get("verdict") or e.get("outcome") or e.get("ended"):
            continue
        g = str((e.get("fields") or {}).get("grid") or "").strip()
        out.append({"n": e.get("n"), "accounts": [a.get("profile_id") for a in e.get("accounts") or [] if a.get("profile_id")],
                    "creator": g if g.startswith("@") and " " not in g else None})
    return out


def _looks_safe():
    try:
        import sheet_picks as SP
        return SP._looks()                            # the Bird's-eye "girls like her" source (market_space look groups)
    except Exception as exc:  # noqa: BLE001
        return exc


def like_her(mid: str, looks) -> dict | None:
    """Her look neighbourhood, read from the market map the Bird's-eye uses: ring 1 = her own look group (iterate_view._her_look,
    closeness sheet_picks.NEAR_OWN), ring 2 = same-build look groups that pass the five fixed-trait guard (iterate_view._guarded,
    closeness sheet_picks.NEAR_BUILD; a guard that cannot run lets none through). None = her look is not on the map."""
    if isinstance(looks, Exception):
        return {"error": f"market map unreadable ({type(looks).__name__})"}
    try:
        import iterate_view as IV
        import sheet_picks as SP
        her = IV._her_look(mid, looks)
        if not her:
            return None
        girls, seen = [], set()
        for h in her.get("members") or []:
            h = str(h).lower()
            if h not in seen:
                seen.add(h)
                girls.append({"handle": h, "closeness": SP.NEAR_OWN, "group": her.get("id")})
        same = [l for l in looks if l.get("build") == her.get("build") and l.get("id") != her.get("id")]
        try:
            kept, _ = IV._guarded(mid, same) if same else ([], [])
        except Exception:  # noqa: BLE001
            kept = []
        for l in kept:
            for h in l.get("members") or []:
                h = str(h).lower()
                if h not in seen:
                    seen.add(h)
                    girls.append({"handle": h, "closeness": SP.NEAR_BUILD, "group": l.get("id")})
        at = ((IV._read("market_space.json", {}) or {}).get("look") or {}).get("at")
        return {"group": her.get("id"), "look": her.get("look"), "girls": girls, "at": at}
    except Exception as exc:  # noqa: BLE001
        return {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}


def _us_bar():
    """The R-SOURCE-US production bar (C-CS05 / A31): the language part's LANG_MIN, read live with its checker. None = unreadable."""
    _path()
    try:
        import cluster_bank as CB
        return CB.LANG_MIN if callable(getattr(CB, "source_us_ok", None)) else None
    except Exception:  # noqa: BLE001 - no bar = no creator eligible
        return None


def _creator_us(posts: dict) -> dict:
    """{handle: {n, median, pass}} from her judged source Reels (state/source_video_fit.json), read only. n = judged Reels with a US
    read (or no speech); pass = those passing the R-SOURCE-US production bar (cluster_bank.source_us_ok: English or no speech, C-CS05);
    median = the whole US score, shown for information only (never a gate here). Carousel creators are matched by handle (a
    carousel-only creator has no Reel reading = not eligible)."""
    _path()
    try:
        import cluster_bank as CB
        import iterate_view as IV
        import source_video_fit as SVF
        recs = SVF.load().get("records") or {}
        reels = (IV._read("sourcing.json", {}) or {}).get("reels") or {}
        bar = _us_bar()
    except Exception:  # noqa: BLE001
        return {}
    by: dict = {}
    for code, r in recs.items():
        if not isinstance(r, dict) or r.get("status") != "judged":
            continue
        us = r.get("us") if isinstance(r.get("us"), dict) else {}
        score = us.get("score")
        quiet = (r.get("media") or {}).get("transcription_status") == "no_speech" if isinstance(r.get("media"), dict) else False
        h = str((reels.get(code) or {}).get("creator") or "").lower()
        if not h or not (isinstance(score, (int, float)) or quiet):
            continue
        row = by.setdefault(h, {"scores": [], "n": 0, "pass": 0})
        row["n"] += 1
        if isinstance(score, (int, float)):
            row["scores"].append(float(score))
        if bar is not None and CB.source_us_ok(us, media=r.get("media")):
            row["pass"] += 1
    return {h: {"n": v["n"], "median": round(st.median(v["scores"]), 1) if v["scores"] else None, "pass": v["pass"]}
            for h, v in by.items()}


def _profiles(handles) -> dict:
    """Their pins, visible grid (last 12, grid order) and highlight names: state/sourcing.json handles[h].profile_side, read only."""
    if not handles:
        return {}
    import iterate_view as IV
    hs = (IV._read("sourcing.json", {}) or {}).get("handles") or {}
    out = {}
    for h in handles:
        ps = (hs.get(h) or {}).get("profile_side") or {}
        out[h] = {"pinned": list(ps.get("pinned") or []), "grid": [g.get("code") for g in ps.get("grid") or [] if isinstance(g, dict)],
                  "highlights": [x.get("title") for x in ps.get("highlights") or [] if isinstance(x, dict)], "at": ps.get("at")}
    return out


def real_send_carousel(args: dict):
    """The existing send path (Elle's Sourcing -> Carousels send). Only run() calls it, only with the switch on.
    A grid send asks for the US package (copy_mode). carousel_sourcing.send cannot carry it yet (staged hook H7): it is then refused
    here (LookupError, recorded "refused" + a hold), never sent as a direct copy."""
    _path()
    import inspect
    import carousel_sourcing as CSG
    kw = {}
    if args.get("copy_mode"):
        if "copy_mode" not in inspect.signature(CSG.send).parameters:
            raise LookupError("the send path cannot carry the US package yet (hook H7 staged in /root/ap1129/GRID/staged): "
                              "the first grid is not sent as a direct copy")
        kw["copy_mode"] = args["copy_mode"]
    return CSG.send(args["code"], AUTOPILOT, words=args.get("words") or "", cluster=args["cluster"], accounts=args.get("accounts"), **kw)


def real_send_story(args: dict):
    """Send a Story inspiration item through story_inspo.send (enabled by Vincent Dec 9 2026)."""
    _path()
    import story_inspo as SI
    return SI.send(args["item_id"], args["purpose"], by=AUTOPILOT, model=args.get("model"))


# ap1129 CARHOOKS (Nov 29): hooks H1 + H7 installed in carousel_sourcing.send. The send-time condition: Higgsfield usable (carousels are
# made Higgsfield-first: Nano Banana 2.1 edit, GPT Image 2.5 backup; WaveSpeed only the recorded fallback, carousel_sourcing copy job).
# Not usable / unknown = every carousel send of the run is held with a time (hold rows carry since; core/stuck_watch ages them),
# never a silent fall-through to WaveSpeed. Reading: core/provider_health.higgsfield (read only).
def higgsfield_gate(now: datetime) -> str | None:
    """None = Higgsfield usable now; else the hold words (with the WaveSpeed reading)."""
    try:
        import provider_health as PH
        r = PH.higgsfield(now)
    except Exception as exc:  # noqa: BLE001
        return f"carousel sends held: the Higgsfield reading failed ({type(exc).__name__})"
    if r.get("state") == "usable":
        return None
    try:
        w = PH.wavespeed(now)
    except Exception as exc:  # noqa: BLE001
        w = {"state": "unknown", "why": f"WaveSpeed reading failed ({type(exc).__name__})"}
    tail = ("; WaveSpeed is under its floor, so it is never the silent fallback" if w.get("state") == "under_floor" else
            "; the WaveSpeed fallback is never used in Higgsfield's place by the autopilot")
    return f"carousel sends held: Higgsfield not usable ({r.get('why')}); {w.get('why')}{tail}"


def sender_refusal(now: datetime | None = None) -> str | None:
    """Hook H1: may the autopilot be the sender in carousel_sourcing.send right now? None = yes. Asked by carousel_sourcing itself
    (the plan's gates stay in plan(); these are the ones the send path re-checks: switch, carousel part, the rule, Higgsfield)."""
    now = now or datetime.now(UTC)
    why = _refusal(switch())
    if why:
        return why
    try:
        _path()
        import iterate_view as IV
        live = bool(IV.rule_live(RULE))
    except Exception:  # noqa: BLE001
        live = False
    if not live:
        return f"rule {RULE} is not in force"
    return globals()["higgsfield_gate"](now)


# ------------------------------------------------------------------ the runner
REFUSALS = (PermissionError, ValueError, LookupError)   # the send path said no: nothing was sent


def _refused_types():
    try:
        _path()
        import carousel_sourcing as CSG
        return REFUSALS + (CSG.Refused,)
    except Exception:  # noqa: BLE001
        return REFUSALS


def _refusal(sw: dict) -> str | None:
    if not sw["on"]:
        return "switch off (state/content_autopilot.json on is not true): nothing sent"
    if not sw["carousels"] and not sw["stories"]:
        return "both carousels and stories parts off in state/content_autopilot.json: nothing sent"
    return None


def _hold_rows(old: list, new: list, now: datetime) -> list:
    """codefix-1129 FIX B: `since` = when this (model, part) went on hold, kept while its words change (a reason that holds counts
    changes every run, so first_at, keyed on the words, never grows old); an old row without since reads its first_at; nothing
    on record = first seen now. core/stuck_watch.hold_rows reads it (HOLD_STALE_H)."""
    rows = {(h["model"], h["part"], h["why"]): h for h in old or [] if isinstance(h, dict)}
    since = {}
    for h in old or []:
        if isinstance(h, dict) and (h.get("since") or h.get("first_at")):
            k2, s = (h.get("model"), h.get("part")), str(h.get("since") or h.get("first_at"))
            if k2 not in since or s < since[k2]:
                since[k2] = s
    out = []
    for h in new:
        k = (h["model"], h["part"], h["why"])
        prev = rows.get(k) or {}
        out.append({**h, "first_at": prev.get("first_at") or _iso(now), "last_at": _iso(now),
                    "since": since.get((h["model"], h["part"])) or _iso(now)})
    return out[-200:]


def run(dry: bool = True, *, send_carousel=None, send_story=None, gather=None, now: datetime | None = None, hf=None) -> dict:
    """dry=True: the plan only, nothing written or sent. dry=False: records the grid once, then each send 'uncertain' BEFORE its
    call. Refuses before reading anything when the switch is off."""
    now = now or datetime.now(UTC)
    sw = switch()
    why = _refusal(sw)
    if why:
        return {"at": _iso(now), "refused": why, "switch": sw, "decisions": [], "sent": []}
    gather = gather or globals()["gather"]
    send_carousel = send_carousel or real_send_carousel
    send_story = send_story or real_send_story
    if dry:
        try:
            led = ledger()
        except RuntimeError as exc:
            return {"at": _iso(now), "refused": str(exc), "switch": sw, "decisions": [], "sent": []}
        p = plan(gather(now), {"switch": sw, "ledger": led}, now)
        return {"at": _iso(now), "dry": True, "switch": sw, **p, "sent": []}
    STATE.mkdir(parents=True, exist_ok=True)
    with open(STATE / ".content_autopilot.lock", "a") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return {"at": _iso(now), "refused": "another content autopilot run holds the lock", "switch": sw, "decisions": [], "sent": []}
        try:
            led = ledger()
        except RuntimeError as exc:
            return {"at": _iso(now), "refused": str(exc), "switch": sw, "decisions": [], "sent": []}
        p = plan(gather(now), {"switch": sw, "ledger": led}, now)
        rep = {"at": _iso(now), "dry": False, "switch": sw, **p, "sent": [], "stopped": None}
        holds = list(p["holds"])
        for mid, g in p["grids"].items():
            if g.get("new") and any(d["action"] == "send" and d["part"] in ("grid", PERSONA_GRID_PART)
                                    and (d.get("args") or {}).get("grid_key", d["model"]) == mid for d in p["decisions"]):
                led["grids"][mid] = {k: v for k, v in g.items() if k != "new"}
        _save_ledger(led)
        refused = _refused_types()
        sends = [x for x in p["decisions"] if x["action"] == "send"]
        # CARHOOKS: Higgsfield read ONCE per run, at send time, only when a carousel send is planned; held = no uncertain record
        hf_why = (hf or globals()["higgsfield_gate"])(now) if any(x["key"].startswith("carousel:") for x in sends) else None
        hf_held = set()
        for d in sends:
            if d["key"].startswith("story:") and not STORIES_BY_MACHINE:
                continue                                    # owner Nov 29: never, even if a decision slipped through
            if hf_why and d["key"].startswith("carousel:"):
                if (d["model"], d["part"]) not in hf_held:
                    hf_held.add((d["model"], d["part"]))
                    holds.append({"model": d["model"], "part": d["part"], "why": hf_why})
                continue
            if d["part"] in ("grid", PERSONA_GRID_PART) and (d.get("args") or {}).get("copy_mode") != GRID_COPY_MODE:
                holds.append({"model": d["model"], "part": "grid", "why": (
                    f"{d['key']}: a grid carousel without the US package is never sent (owner Nov 29): not sent")})
                continue
            led["items"][d["key"]] = {"status": "uncertain", "part": d["part"], "model": d["model"], "args": d["args"], "at": _iso(now)}
            _save_ledger(led)                                   # recorded BEFORE the call
            fn = send_carousel if d["key"].startswith("carousel:") else send_story
            try:
                res = fn(d["args"])
            except refused as exc:
                rec = led["items"][d["key"]]
                rec.update(status="refused", error=f"{type(exc).__name__}: {str(exc)[:300]}")
                holds.append({"model": d["model"], "part": d["part"], "why": f"the send path refused the autopilot: {str(exc)[:200]}"})
                _save_ledger(led)
                continue
            except Exception as exc:  # noqa: BLE001
                led["items"][d["key"]]["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
                _save_ledger(led)                               # stays uncertain: a person checks
                rep["stopped"] = f"send {d['key']} uncertain ({type(exc).__name__}): run stopped"
                break
            led["items"][d["key"]].update(status="sent", result={k: res.get(k) for k in list(res)[:6]} if isinstance(res, dict)
                                          else str(res)[:200])
            _save_ledger(led)
            rep["sent"].append(d["key"])
        led["holds"] = _hold_rows(led.get("holds"), holds, now)
        _save_ledger(led)
        rep["holds"] = led["holds"]
        return rep


# ------------------------------------------------------------------ the dry-run printer
def _story_day(now: datetime) -> list:
    """Today's Story slots per account from the existing dealer (repost_pipeline.stories_plan, read path)."""
    _path()
    import repost_pipeline as RPL
    try:
        p = RPL.stories_plan(days=1)
    except Exception as exc:  # noqa: BLE001
        return [{"error": f"{type(exc).__name__}: {exc}"}]
    rows = []
    for s in p.get("slots") or []:
        rows.append({"account": s.get("account_label"), "platform": s.get("platform"), "slot": s.get("slot"), "at": s.get("at"),
                     "master": (s.get("master") or "")[:12] or None, "status": s.get("status"),
                     "route": "phone (link sticker + music)" if s.get("link_sticker") else "Zernio"})
    return rows + [{"why_none": p.get("no_story_why"), "masters_ready": p.get("masters_ready"),
                    "waiting_review": p.get("masters_waiting_review")}]


def report(now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    sw = switch()
    snap = gather(now)
    try:
        led = ledger()
    except RuntimeError as exc:
        led = {"items": {}, "grids": {}, "error": str(exc)}
    # the dry run shows what it WOULD do with every switch on (gates still apply and are listed)
    p = plan(snap, {"switch": {"on": True, "carousels": True, "stories": True}, "ledger": led}, now)
    pool = carousel_pool(snap["carousel"])
    try:   # CARHOOKS: the send-time reading, shown in the dry run
        import provider_health as PH
        hf_now = {"higgsfield": PH.higgsfield(now), "wavespeed": PH.wavespeed(now), "gate": higgsfield_gate(now),
                  "sender_refusal": sender_refusal(now)}
    except Exception as exc:  # noqa: BLE001
        hf_now = {"error": f"{type(exc).__name__}: {exc}"}
    return {"at": _iso(now), "switch_now": sw, "run_would": _refusal(sw) or "act on the 'send' rows below", "send_gate": hf_now,
            "gates": {"rule_live": snap["rule_live"], "autoloop_on": snap["autoloop_on"],
                      "models": {k: {kk: v.get(kk) for kk in ("status", "scope")} for k, v in snap["models"].items()}},
            "accounts": snap["accounts"],
            "sorted_carousel_sources_ready": {k: len(v) for k, v in pool.items()},
            "girls_like_her": {k: v.get("like_her") for k, v in snap["models"].items() if v.get("status") == "live"},
            "grids": p["grids"], "decisions": p["decisions"], "holds": p["holds"],
            "stories": "automatic Story sending ON (Vincent Dec 9 2026)",
            "story_need": {m: s.get("need") for m, s in snap["story"].items()},
            "story_creator_badges": {m: {str(b): sum(1 for x in (s.get("badges") or {}).values() if x == b)
                                         for b in set((s.get("badges") or {}).values())} for m, s in snap["story"].items()},
            "story_persona_fit_labels": {m: sum(1 for i in (s.get("items") or {}).values()
                                                if ((i or {}).get("labels") or {}).get("persona_fit")) for m, s in snap["story"].items()},
            "story_pool": {m: {t: len(v) for t, v in story_pool(s, snap["models"][m].get("persona")).items()}
                           for m, s in snap["story"].items() if s.get("items")},
            "story_slots_today": _story_day(now)}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "plan"
    if cmd == "plan":
        print(json.dumps(report(), indent=1, ensure_ascii=False, default=str))
        return 0
    if cmd == "run":
        rep = run(dry="--dry" in argv)
        print(json.dumps(rep, indent=1, ensure_ascii=False, default=str))
        return 0
    print("usage: python -m core.content_autopilot plan | run [--dry]")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
