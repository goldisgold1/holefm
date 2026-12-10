"""Automatic carousel cluster labels + new carousel clusters (poscards-1122 Task 13, plan 2026-11-22-positioning-cards.md).

Vincent Nov 22: "carousel also get their own Carousels cluster, same system like reels but for carousels". So the carousel lane
mirrors the Reel cluster system (core/reel_labels.py + core/label_clusters.py):

  LABEL    every scraped source carousel (state/carousel_sources.json, kind carousel, a watched creator, posted in the last
           label_max_age_days; Elle's sends any age, first) whose slides are on our server (the carousel scraper's slide cache,
           core/carousel_sourcing.py media manifest) gets ONE Gemini image call: its slides (at most 10, the small copies) + caption
           + Elle's carousel cluster registry (state/carousel_clusters.json, confirmed clusters) -> format, cluster_fits,
           cluster_guess, new_pattern. Same fit bar as the Reel labels: a CC id only at fit 70+ with situation AND central action
           matched (reel_labels._cluster_pick), else "new" with its own pattern. Failed reads: retried after 6 h, 3 tries, a
           provider outage uses no tries (retry-failed resets them), exactly like the Reel labels.
           The slides read are kept as proof (proof_frames.store_slides: competitors/<handle>/frames/<code>_s<n>.jpg), cited as
           car:<code>#<slide>.
  SPEND    the Reel labels' daily caps are shared: Reel + carousel label spend (and the carousel cluster checks) together stay under
           label_spend_cap_usd_day ($1/day) and label_max_per_day; a reached cap = skip, the rest waits (Reel labels first: this
           runs after them). The Story idea types' reads (core/story_idea_types) count in the same shared spend (fix1201 6).
           4a (Vincent Dec 1 2026): the desire backfill takes its own share, about 10 an hour (carousel_label_share_per_hour),
           even while the Reel labels work; it no longer waits for them to be idle. Still inside the shared daily caps.
  TRUTH    a carousel's cluster = the Analyst's SCORE cluster when there is one (the Analyst stays the only scorer), else the
           automatic label (a confirmed, not retired CC only). Elle's send form is pre-filled with the label; she may change it.
  CLUSTERS run_clusters(): "new" labels grouped by pattern key (label_clusters.groups) -> 3+ carousels from 2+ creators ->
           carousel_plan.cc_dup_check_pure (word overlap with a not-retired CC cluster, or most of its carousels already in one)
           -> ONE Gemini text check (same_as CCn | none) -> the second blind reader (positioning_values.second_read, id
           cluster:carousel:<key>) must answer none -> only while positioning_values.auto_on("cluster") (R-NEW-CLUSTERS-ONLY
           promoted) -> carousel_plan.auto_create_cluster: confirmed + provisional 30 days + one line in Vincent's weekly digest
           (Undo = retired); promoted to live after 30 days by positioning_values.tick. "A Format is never a cluster" is the
           REEL lane's rule only: carousel clusters are format families by design.

Store: state/carousel_labels.json {labels, spend, count, runs, clusters: {decided, pending, days}} (0644, no media, no secrets).
    python3 -m core.carousel_labels tick [--max N] [--codes A,B] [--no-fetch]
    python3 -m core.carousel_labels retry-failed
    python3 -m core.carousel_labels clusters [--dry]
    python3 -m core.carousel_labels show [CODE]
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent

import reel_labels as RL  # noqa: E402

STATE = Path(os.environ.get("CL_STATE_DIR") or ROOT / "state")
STORE = STATE / "carousel_labels.json"
LOCK = STATE / ".carousel_labels.lock"
RUN_LOCK = STATE / ".carousel_labels.run.lock"
CLUSTER_LOCK = STATE / ".carousel_labels.clusters.lock"
SCHEMA = "carousel-labels.v1"
UTC = timezone.utc
LABEL_V = 1
MAX_READ_SLIDES = 10
FETCH_BUDGET = 40                 # slides fetched per run for carousels whose slides are not on our server yet (plain CDN GETs)
RETRY_ERROR_S = RL.RETRY_ERROR_S
MAX_TRIES = RL.MAX_TRIES
FORMAT_RE = re.compile(r"^[a-z0-9_]{3,40}$")
CC_RE = re.compile(r"^CC\d{1,3}$")
GEMINI_HOOK = None                # tests: fn(prompt, images) -> (json_text, usage)
CONFIRM_HOOK = None               # tests: fn(prompt) -> dict
SECOND_READ_HOOK = None           # tests: fn(key, cand, ans) -> {"same_as": id | "none"} | None
AUTO_ON_HOOK = None               # tests: fn() -> bool
SELF_ON_HOOK = None               # tests: fn() -> bool (C-SL17: carousel verticals approve themselves)
READY_HOOK = None                 # tests: fn(codes) -> {code: slides on the server}


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime | None = None) -> str:
    return (d or _now()).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _day(now: datetime) -> str:
    return RL._day(now)


def _h(x) -> str:
    return str(x or "").strip().lstrip("@").lower()


def _read(p: Path, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


# ------------------------------------------------------------------ store
def load() -> dict:
    d = _read(STORE, None)
    if not isinstance(d, dict):
        d = {}
    d.setdefault("schema", SCHEMA)
    for k in ("labels", "spend", "count"):
        d.setdefault(k, {})
    d.setdefault("runs", [])
    cl = d.setdefault("clusters", {})
    for k in ("decided", "pending", "days"):
        cl.setdefault(k, {})
    return d


def _save(d: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".carousel_labels-", suffix=".tmp", dir=str(STATE))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=1, ensure_ascii=False)
            fh.write("\n")
        os.chmod(name, 0o644)
        os.replace(name, STORE)
    except BaseException:
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass
        raise


@contextmanager
def _update():
    """Fresh store under the lock; saved on exit."""
    STATE.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = load()
        yield d
        _save(d)


# ------------------------------------------------------------------ live inputs (read only)
def _settings() -> dict:
    import market_trends as MT
    return MT.settings()


def _reel_spend(now: datetime) -> tuple[float, int]:
    """What the Reel labels and the Story idea types (fix1201 6, core/story_idea_types) used today (the caps are shared)."""
    d = RL.load()
    day = _day(now)
    usd, n = float((d.get("spend") or {}).get(day) or 0.0), int((d.get("count") or {}).get(day) or 0)
    try:
        import story_idea_types as SIT
        u2, n2 = SIT.spent_today(now)
        usd, n = usd + float(u2), n + int(n2)
    except Exception:  # noqa: BLE001  no ledger yet = nothing spent there
        pass
    return usd, n


def _registry() -> dict:
    import carousel_plan as CP
    return CP.load_registry()


def _posts_live() -> dict:
    import carousel_sources as CS
    return CS.load().get("posts") or {}


def _sourcing_live() -> dict:
    import carousel_sourcing as CSG
    return CSG.load()


def _live_creators() -> set:
    import carousel_sourcing as CSG
    return set(CSG._live_creators())


# ------------------------------------------------------------------ what Gemini may answer
def _desire_bank() -> list:
    """BIRTHGATE CD (R-DESIRE-LABEL): the approved desire bank (state/market_desire.json bank_list.approved), the same list the Reel
    labels use. Unreadable = [] (then the label's desire is "")."""
    try:
        md = json.loads((ROOT / "state" / "market_desire.json").read_text(encoding="utf-8"))
        return [{"key": x["key"], "label": x.get("label") or x["key"]}
                for x in (((md.get("bank_list") or {}).get("approved") or {}).get("desires") or []) if isinstance(x, dict) and x.get("key")]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def vocab(reg_clusters: dict) -> dict:
    """The carousel clusters a label may name: Elle's confirmed CC clusters (provisional ones too), never a retired one."""
    rows = []
    for key, c in sorted((reg_clusters or {}).items(), key=lambda kv: int(re.sub(r"\D", "", kv[0]) or 0)):
        if not isinstance(c, dict) or c.get("status") != "confirmed":
            continue
        cid = str(c.get("cluster_id") or key).upper()
        if CC_RE.match(cid):
            rows.append({"id": cid, "name": str(c.get("name") or cid)[:90], "format": str(c.get("format") or ""),
                         "description": str(c.get("description") or "")[:300]})
    return {"clusters": rows, "bank": _desire_bank()}


CAROUSEL_DEF = """A carousel cluster is a FORMAT FAMILY of photo carousels: what the set of slides IS, not who the girl is, her outfit or
her look. Its DNA: situation = where she is / what the set shows (e.g. gym mirror, a week of small moments, a hotel room);
central_action = the format, what the slides do as a set (e.g. several mirror selfies of one outfit, a mixed photo dump, one
pose repeated from new angles). Two carousels are in the same cluster when the situation AND the central action match. The same
set by a blonde or a brunette, in a red or a black outfit, is the same cluster."""


def prompt(post: dict, v: dict, n: int) -> str:
    cl = "\n".join(f"- {c['id']} \"{c['name']}\": format {c['format']}; {c['description']}" for c in v["clusters"]) or "- (none yet)"
    bank = "\n".join(f"  - {b['key']}: {b['label']}" for b in v.get("bank") or []) or "  - (none: answer \"\")"
    return f"""You label one Instagram photo carousel for market research (an adult-creator agency studies which carousel types win).
You get its {n} slides in order (slide 1 = the cover) and the caption. Answer ONLY with JSON matching the schema.
{CAROUSEL_DEF}

The carousel clusters (id "name": format; description):
{cl}

- format: the set's format as a short snake_case name (e.g. mirror_selfies, photo_dump, outfit_angles, gym_set).
- First write this carousel's own DNA (new_pattern: situation, central_action, format, a 3-6 word name and a snake_case key of 2-4
  words naming the format family). Then compare it with every cluster above: cluster_fits = the best 1-2 clusters with fit 0-100 and
  matched = which DNA parts really match (situation, central_action). cluster_guess = that cluster id ONLY when fit is {RL.FIT_MIN}+
  and both situation and central_action match; otherwise "new". When unsure, answer "new": a wrong match hides a new cluster.
- slides_seen: one line per slide, in order: "<n>: what is visible" (place, pose, framing, outfit, other people, text).
- on_slide_text: every text on a slide word for word (up to 6), [] if none.
- us_cues: up to 5 short cues that read as American (places, brands, slang); [] if none.
- confidence: 0 to 1, how sure you are about cluster_guess.
- desire: the viewer fantasy the set sells, ONE key from this approved desire bank, or "none" when none fits (never invent one):
{bank}

Caption: {json.dumps(str(post.get("caption") or "")[:600])}"""


def schema(v: dict) -> dict:
    ids = [c["id"] for c in v["clusters"]]
    fid = {"type": "STRING", "enum": ids} if ids else {"type": "STRING"}
    return {"type": "OBJECT", "properties": {
        "format": {"type": "STRING"},
        "cluster_guess": {"type": "STRING", "enum": ids + ["new"]},
        "cluster_fits": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
            "id": fid, "fit": {"type": "NUMBER"},
            "matched": {"type": "ARRAY", "items": {"type": "STRING", "enum": ["situation", "central_action"]}}},
            "required": ["id", "fit", "matched"]}},
        "new_pattern": {"type": "OBJECT", "properties": {k: {"type": "STRING"} for k in ("name", "key", "situation", "central_action", "format")},
                        "required": ["name", "key", "situation", "central_action", "format"]},
        "slides_seen": {"type": "ARRAY", "items": {"type": "STRING"}},
        "on_slide_text": {"type": "ARRAY", "items": {"type": "STRING"}},
        "us_cues": {"type": "ARRAY", "items": {"type": "STRING"}},
        "confidence": {"type": "NUMBER"},
        "desire": {"type": "STRING", "enum": [b["key"] for b in v.get("bank") or []] + ["none"]}},   # enum-1201: an empty entry is refused by Google (400); "none" is read back as ""
        "required": ["format", "cluster_guess", "cluster_fits", "new_pattern", "slides_seen", "on_slide_text", "us_cues", "confidence"]}


def _fmt(x) -> str:
    f = re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", str(x or "").lower())).strip("_")[:40]
    return f if FORMAT_RE.match(f) else "other"


def clean(raw, v: dict) -> dict:
    """Strict label, the Reel labels' fit bar (reel_labels._cluster_pick: fit 70+ with situation AND central action)."""
    d = raw if isinstance(raw, dict) else json.loads(raw)
    ids = {c["id"].upper(): c["id"] for c in v["clusters"]}
    pick = RL._cluster_pick(d, ids)
    np_raw = d.get("new_pattern") if isinstance(d.get("new_pattern"), dict) else {}
    npat = dict(pick["new_pattern"])
    if npat:
        npat["format"] = _fmt(np_raw.get("format") or d.get("format") or npat.get("key"))
    try:
        conf = max(0.0, min(1.0, float(d.get("confidence"))))
    except (TypeError, ValueError):
        conf = 0.0
    keys = {b["key"] for b in v.get("bank") or []}
    des = str(d.get("desire") or "").strip()
    return {"v": LABEL_V, "desire": des if des in keys else "",   # BIRTHGATE CD: bank keys only, unknown = ""
            "format": _fmt(d.get("format")), "cluster_guess": pick["cluster_guess"], "cluster_fits": pick["cluster_fits"],
            "new_pattern": npat, "confidence": round(conf, 2),
            "us_cues": [str(x).strip()[:40] for x in (d.get("us_cues") or []) if str(x).strip()][:5],
            "facts": {"slides_seen": [str(x).strip()[:220] for x in (d.get("slides_seen") or []) if str(x).strip()][:MAX_READ_SLIDES + 2],
                      "on_slide_text": [str(x).strip()[:160] for x in (d.get("on_slide_text") or []) if str(x).strip()][:6]}}


# ------------------------------------------------------------------ one carousel
def slide_paths(code: str, media: dict) -> list[tuple[int, str]]:
    """[(slide n, path)] of the slides on our server (the small copy when there is one), in order."""
    out = []
    for s in ((media or {}).get(code) or {}).get("slides") or []:
        for f in (s.get("thumb"), s.get("file")):
            if f and Path(f).is_file():
                out.append((int(s.get("n") or 0), str(f)))
                break
    return sorted(out)


def _gemini(text: str, images: list[bytes], model: str, sch: dict) -> tuple[str, dict]:
    if GEMINI_HOOK:
        return GEMINI_HOOK(text, images)
    return RL.gemini(text, images, model, sch)


def label_one(code: str, post: dict, paths: list[tuple[int, str]], s: dict, v: dict) -> dict:
    imgs = [(n, Path(f).read_bytes()) for n, f in paths[:MAX_READ_SLIDES]]
    if not imgs:
        raise RuntimeError("no slide on our server")
    try:   # the slides read are the proof (never pruned with the scraper's slide cache); a failure never fails the label
        import proof_frames as PF
        PF.store_slides(post.get("creator"), code, imgs)
    except Exception:  # noqa: BLE001
        pass
    raw, usage = _gemini(prompt(post, v, len(imgs)), [b for _, b in imgs], s["label_model"], schema(v))
    lab = clean(raw, v)
    return {**lab, "slides_read": len(imgs), "creator": _h(post.get("creator")), "model": s["label_model"],
            "tokens": {"in": usage.get("promptTokenCount"), "out": usage.get("candidatesTokenCount")},
            "cost_usd": RL.cost(usage, s), "at": _iso()}


def todo(posts: dict, d: dict, media: dict, live: set, s: dict, now: datetime, queued=frozenset(), codes=None) -> list[tuple[str, dict]]:
    """Carousels to label: Elle's sends first (any age), then the newest; only with slides on our server."""
    t0 = (now - timedelta(days=int(s["label_max_age_days"]))).timestamp()
    live = {_h(x) for x in live or ()}
    rows = []
    for code, p in (posts or {}).items():
        if not isinstance(p, dict) or p.get("kind") != "carousel" or (codes and code not in codes):
            continue
        prev = d["labels"].get(code) or {}
        if prev.get("v") == LABEL_V and prev.get("cluster_guess") and not codes:
            continue
        if prev.get("error") and not codes:
            if now.timestamp() - RL._ts(prev.get("at")) < RETRY_ERROR_S:
                continue
            if int(prev.get("tries") or 0) >= MAX_TRIES and not RL.outage(prev.get("error")):
                continue
        q = code in queued
        if _h(p.get("creator")) not in live and not q and not codes:
            continue
        if not slide_paths(code, media):
            continue
        if RL._ts(p.get("posted_at")) < t0 and not q and not codes:
            continue
        rows.append((code, p))
    rows.sort(key=lambda cp: (cp[0] not in queued, bool((d["labels"].get(cp[0]) or {}).get("error")), -RL._ts(cp[1].get("posted_at"))))
    return rows


def retry_failed_pure(d: dict) -> dict:
    return RL.retry_failed_pure(d)


def retry_failed(log=print) -> dict:
    with _update() as d:
        out = retry_failed_pure(d)
    log(f"reset {out['reset']} failed carousel reads (provider out of credit / down)")
    return {"reset": out["reset"]}


def _fetch_missing(posts: dict, media: dict, live: set, s: dict, now: datetime, log) -> dict:
    """Carousels with fresh slide links but no slide on our server: the carousel scraper's own download (plain CDN GETs)."""
    import carousel_sourcing as CSG
    t0 = (now - timedelta(days=int(s["label_max_age_days"]))).timestamp()
    want = [c for c, p in posts.items() if p.get("kind") == "carousel" and _h(p.get("creator")) in live and not slide_paths(c, media)
            and RL._ts(p.get("posted_at")) >= t0 and CSG._fresh(p, now.timestamp())]
    if not want:
        return {"carousels": 0}
    return CSG.fetch_media(log=log, budget=FETCH_BUDGET, only=want, now=now)


def tick(max_n: int | None = None, codes: list[str] | None = None, log=print, now: datetime | None = None, posts: dict | None = None,
         media: dict | None = None, live: set | None = None, queued: set | None = None, fetch: bool = True, desire_only: bool = False) -> dict:
    """posts / media / live / queued: tests only (else carousel_sources.json, carousel_sourcing.json, the watched creators)."""
    now = now or _now()
    s = _settings()
    out = {"labeled": [], "errors": [], "skipped": None}
    STATE.mkdir(parents=True, exist_ok=True)
    with open(RUN_LOCK, "a+") as rl:
        try:
            fcntl.flock(rl, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"busy": "another carousel labels run"}
        pure = posts is not None
        if not pure:
            posts = _posts_live()
            live = _live_creators()
            sg = _sourcing_live()
            media = sg.get("media") or {}
            queued = {c for c, it in (sg.get("items") or {}).items() if it.get("status") != "cancelled"}
            if fetch:
                try:
                    out["fetch"] = _fetch_missing(posts, media, live, s, now, log)
                    media = (_sourcing_live().get("media") or {})
                except Exception as exc:  # noqa: BLE001
                    out["fetch"] = {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}
        queued = set(queued or ())
        d = load()
        day = _day(now)
        spent, count = float(d["spend"].get(day) or 0.0), int(d["count"].get(day) or 0)
        r_spent, r_count = _reel_spend(now)
        cap_usd, cap_n = float(s["label_spend_cap_usd_day"]), int(s["label_max_per_day"])
        rows = todo(posts, d, media or {}, live or set(), s, now, queued, codes)
        per_run = int(max_n or s.get("carousel_label_max_per_run") or s["label_max_per_run"])
        if spent + r_spent >= cap_usd:
            out["skipped"] = f"daily spend cap reached (${spent + r_spent:.4f} of ${cap_usd:.2f}, Reel + carousel labels share it)"
        elif count + r_count >= cap_n:
            out["skipped"] = f"daily label cap reached ({count + r_count}, Reel + carousel labels)"
        elif rows:
            v = vocab(_registry().get("clusters") or {})
            for code, p in rows[:per_run]:
                if spent + r_spent >= cap_usd or count + r_count >= cap_n:
                    out["skipped"] = "a daily cap was reached during the run"
                    break
                try:
                    lab = label_one(code, p, slide_paths(code, media or {}), s, v)
                except Exception as exc:  # noqa: BLE001 - one carousel failing does not stop the run
                    with _update() as dd:
                        prev = dd["labels"].get(code) or {}
                        if desire_only and prev.get("v") == LABEL_V and not prev.get("error"):
                            # 4a: a failed desire read never costs the label: the failure sits beside it (an outage uses no try)
                            dd["labels"][code] = {**prev, "desire_error": f"{type(exc).__name__}: {str(exc)[:200]}", "desire_error_at": _iso(now),
                                                  "desire_tries": int(prev.get("desire_tries") or 0) + (0 if RL.outage(exc) else 1)}
                        else:
                            dd["labels"][code] = {"error": f"{type(exc).__name__}: {str(exc)[:200]}", "tries": int(prev.get("tries") or 0) + 1,
                                                  "at": _iso()}
                    out["errors"].append({"code": code, "error": str(exc)[:200]})
                    if RL.outage(exc):
                        out["skipped"] = "the label provider is out of credit or down: the rest waits for the next run"
                        break
                    continue
                spent += lab["cost_usd"]
                count += 1
                with _update() as dd:
                    prev = dd["labels"].get(code) or {}
                    if desire_only and prev.get("v") == LABEL_V and not prev.get("error"):   # CD backfill: only the desire is new
                        keep = {k: x for k, x in prev.items() if k not in ("desire_error", "desire_error_at", "desire_tries")}
                        dd["labels"][code] = {**keep, "desire": lab.get("desire") or "", "desire_at": _iso(), "desire_cost_usd": lab["cost_usd"]}
                    else:
                        dd["labels"][code] = lab
                    dd["spend"][day] = round(float(dd["spend"].get(day) or 0.0) + lab["cost_usd"], 6)
                    dd["count"][day] = int(dd["count"].get(day) or 0) + 1
                out["labeled"].append({"code": code, "format": lab["format"], "cluster": lab["cluster_guess"], "cost_usd": lab["cost_usd"]})
                log(f"labeled carousel {code}: {lab['format']} / {lab['cluster_guess']} (${lab['cost_usd']:.5f})")
        out["left"] = max(0, len(rows) - len(out["labeled"]) - len(out["errors"]))
        out["spend_today"] = round(spent, 6)
        with _update() as dd:
            dd["runs"] = (dd.get("runs") or [])[-19:] + [{"at": _iso(now), "labeled": len(out["labeled"]), "errors": len(out["errors"]),
                                                          "skipped": out["skipped"], "left": out["left"], "spend_today": out["spend_today"]}]
    return out


# ------------------------------------------------------------------ BIRTHGATE CD: the desire backfill of old carousel labels
# 4a (fix1201 batchB, Vincent Dec 1 2026, part B review: "Carousel labels get a fixed share of labelling time (about 10 an hour)
# even while Reel labels run"). MEASURED Dec 1: the backfill waited for the Reel labels to be idle and was skipped every run
# ("they go first"), 231 carousel labels without a desire. Now it takes at most SHARE_PER_HOUR desire reads in any rolling hour
# (setting carousel_label_share_per_hour) whatever the Reel labels do, always inside the shared daily caps (tick()).
BACKFILL_SWITCH = "carousel_desire_backfill"
SHARE_PER_HOUR = 10       # TARGET (owner Dec 1: "about 10 an hour")


def _share_left(d: dict, now: datetime, s: dict | None = None) -> int:
    """Desire reads still allowed in this rolling hour: the share minus the reads stamped (desire_at) in the last 60 minutes."""
    share = int((s or {}).get("carousel_label_share_per_hour") or SHARE_PER_HOUR)
    t0 = now.timestamp() - 3600
    used = sum(1 for l in (d.get("labels") or {}).values() if isinstance(l, dict) and l.get("desire_at") and RL._ts(l["desire_at"]) > t0)
    return max(0, share - used)


PROVIDER_FRESH_S = 1800   # the Reel labels' last run counts as "the provider is out" only this fresh


def _provider_out(now: datetime) -> str | None:
    """The Reel labels' last run (30 min or newer) found the label provider (the same Gemini key) out of credit or down: no call."""
    try:
        runs = (RL.load() or {}).get("runs") or []
    except Exception:  # noqa: BLE001  unreadable = no proof of an outage
        return None
    if runs and now.timestamp() - RL._ts(runs[-1].get("at")) < PROVIDER_FRESH_S and "out of credit or down" in str(runs[-1].get("skipped") or ""):
        return "the label provider is out of credit or down (the Reel labels' last run): no desire read now"
    return None


def _desire_retry_ok(l: dict, now: datetime) -> bool:
    """A label whose desire read failed waits RETRY_ERROR_S; after MAX_TRIES failures of its own (outages use none) it is left."""
    if not l.get("desire_error"):
        return True
    if now.timestamp() - RL._ts(l.get("desire_error_at")) < RETRY_ERROR_S:
        return False
    return int(l.get("desire_tries") or 0) < MAX_TRIES


def backfill_desire(max_n: int = 10, now: datetime | None = None, log=print, **tick_kw) -> dict:
    """Old carousel labels without a desire get one: up to the hour's carousel share (4a), inside the shared daily caps (tick).
    Switch off = nothing."""
    now = now or _now()
    try:
        import upstream_switches as US
        if not US.on(BACKFILL_SWITCH):
            return {"off": True}
    except Exception:  # noqa: BLE001 - unreadable = off
        return {"off": True}
    why_out = _provider_out(now)
    if why_out:
        return {"skipped": why_out}
    d = load()
    s = _settings()
    left = _share_left(d, now, s)
    if left <= 0:
        return {"skipped": f"this hour's carousel label share is used ({int(s.get('carousel_label_share_per_hour') or SHARE_PER_HOUR)} an hour)"}
    codes = [c for c, l in sorted((d.get("labels") or {}).items()) if isinstance(l, dict) and l.get("v") == LABEL_V
             and not l.get("error") and "desire" not in l and _desire_retry_ok(l, now)][:max(0, min(int(max_n), left))]
    if not codes:
        return {"done": "every carousel label carries a desire"}
    out = tick(max_n=len(codes), codes=codes, log=log, now=now, desire_only=True, fetch=False, **tick_kw)
    return {"asked": len(codes), **{k: out.get(k) for k in ("labeled", "errors", "skipped", "spend_today")}}


# ------------------------------------------------------------------ truth: which CC cluster a carousel is in
def _live_ids(reg_clusters: dict) -> set:
    return {str(c.get("cluster_id") or k).upper() for k, c in (reg_clusters or {}).items()
            if isinstance(c, dict) and c.get("status") == "confirmed"}


def truth_map(labels: dict, items: dict, reg_clusters: dict) -> dict:
    """{code: CCn}. The Analyst's SCORE cluster wins (a scored carousel without a cluster is in none); else the automatic label,
    a confirmed (not retired) CC cluster only."""
    live = _live_ids(reg_clusters)
    out, scored = {}, set()
    for code, it in (items or {}).items():
        if not isinstance(it, dict) or it.get("status") == "cancelled" or it.get("copy_of") or it.get("remix_of") or it.get("repair_of"):
            continue
        rv = it.get("review") or {}
        if rv:
            scored.add(code)
            c = str(rv.get("cluster") or "").upper()
            if c in live:
                out[code] = c
    for code, lab in (labels or {}).items():
        if code in scored or not isinstance(lab, dict) or lab.get("v") != LABEL_V:
            continue
        g = str(lab.get("cluster_guess") or "").upper()
        if g in live:
            out[code] = g
    return out


_CACHE: dict = {}


def _mt(p: Path) -> float:
    try:
        return p.stat().st_mtime
    except OSError:
        return 0.0


def _cached(name: str, paths: list, build):
    key = tuple(_mt(p) for p in paths)
    hit = _CACHE.get(name)
    if hit and hit[0] == key:
        return hit[1]
    val = build()
    _CACHE[name] = (key, val)
    return val


def auto_map() -> dict:
    """{code: {id, name, fit}}: the automatic label of every labelled carousel (confirmed CC clusters only). For the send form."""
    import carousel_plan as CP

    def build():
        reg = (CP.load_registry().get("clusters") or {})
        live = _live_ids(reg)
        out = {}
        for code, lab in (load().get("labels") or {}).items():
            g = str((lab or {}).get("cluster_guess") or "").upper()
            if (lab or {}).get("v") == LABEL_V and g in live:
                fit = next((f.get("fit") for f in lab.get("cluster_fits") or [] if str(f.get("id") or "").upper() == g), None)
                out[code] = {"id": g, "name": (reg.get(g) or {}).get("name") or g, "fit": fit}
        return out
    return _cached("auto", [STORE, CP.CLUSTERS], build)


def auto_for(code: str) -> dict | None:
    return auto_map().get(str(code or ""))


def drill_inputs() -> tuple[dict, dict]:
    """(cars, truth) for the market map's carousel lane: cars = {code: {code, creator, likes, views, x, url, slides}}."""
    import carousel_plan as CP
    import carousel_sources as CS
    import carousel_sourcing as CSG

    def build():
        posts = _posts_live()
        cars = {c: {"code": c, "creator": _h(p.get("creator")), "likes": p.get("likes"), "views": p.get("views"), "x": p.get("x"),
                    "url": p.get("url"), "slides": p.get("slides")} for c, p in posts.items() if isinstance(p, dict) and p.get("kind") == "carousel"}
        t = truth_map(load().get("labels") or {}, CSG.load().get("items") or {}, CP.load_registry().get("clusters") or {})
        return cars, t
    return _cached("drill", [STORE, CP.CLUSTERS, CSG.STORE, CS.STORE], build)


def her_carousels(handle: str) -> list[dict]:
    """[{code, cluster}] of her source carousels that are in a CC cluster (for the card's carousel lane)."""
    h = _h(handle)
    cars, t = drill_inputs()
    return [{"code": c, "cluster": t[c]} for c, r in cars.items() if r.get("creator") == h and t.get(c)]


# ------------------------------------------------------------------ new carousel clusters (the label_clusters logic, lane carousel)
def _confirm_prompt(cand: dict, g: dict, reg_clusters: dict) -> str:
    v = vocab(reg_clusters)
    kl = "\n".join(f"- {c['id']} \"{c['name']}\": format {c['format']}; {c['description']}" for c in v["clusters"]) or "- (none)"
    pats = "\n".join("- " + "; ".join(f"{k}: {p[k]}" for k in ("name", "situation", "central_action", "format") if p.get(k))
                     for p in g["patterns"][:12])
    return f"""You decide whether a group of Instagram photo carousels is a NEW carousel cluster for an adult-creator agency's market research.
{CAROUSEL_DEF}

Existing carousel clusters (id "name": format; description):
{kl}

The group: {len(g['codes'])} carousels from {len(g['handles'])} creators. Each carousel's own pattern:
{pats}

1. Is this group the SAME format family as an existing cluster (situation AND central action match)? same_as = that id, else "none".
2. If "none": its name (2-5 words, like "Mirror selfies"), its format (short snake_case) and a one-sentence description of what the
   slides show and do. Answer ONLY with JSON."""


def _confirm(cand: dict, g: dict, reg_clusters: dict) -> tuple[dict, float]:
    p = _confirm_prompt(cand, g, reg_clusters)
    if CONFIRM_HOOK:
        return CONFIRM_HOOK(p), 0.0
    s = _settings()
    ids = sorted(_live_ids(reg_clusters) | {str(c.get("cluster_id") or k).upper() for k, c in reg_clusters.items()
                                            if isinstance(c, dict) and c.get("status") != "retired"})
    sch = {"type": "OBJECT", "properties": {"same_as": {"type": "STRING", "enum": ids + ["none"]}, "name": {"type": "STRING"},
                                            "format": {"type": "STRING"}, "description": {"type": "STRING"}},
           "required": ["same_as", "name", "format", "description"]}
    raw, usage = RL.gemini(p, [], s["label_model"], sch)
    return json.loads(raw), RL.cost(usage, s)


def _second_read(g: dict, cand: dict, ans: dict):
    if SECOND_READ_HOOK:
        return SECOND_READ_HOOK(g["key"], cand, ans)
    try:
        import positioning_values as PV
        return PV.second_read("cluster", "carousel:" + g["key"], {
            "codes": g["codes"], "handles": g["handles"],
            "dna": {"lane": "carousel", "situation": cand.get("description"), "central_action": cand.get("format")},
            "name": ans.get("name"), "proposed_dna": {"format": ans.get("format"), "description": ans.get("description")}})
    except Exception:  # noqa: BLE001 - no answer yet: the group waits
        return None


def _auto_on() -> bool:
    if AUTO_ON_HOOK:
        return bool(AUTO_ON_HOOK())
    import label_clusters as LC
    return LC._auto_on()


# carousel2-1202 C-SL17 (A01 / R-CLUSTER-BIRTH; Vincent Dec 2 2026: "Wtf those we dont need approval it approve themself , you know what
# decide the rest yourself all of it base on our goals visions"): in verticals mode a carousel pile that passes the ONE birth gate
# (R-BANK-GATE numbers, read live from cluster_bank.gate_cfg: usable carousels, creators, new usable a week) becomes a carousel vertical
# by itself, exactly like a Reel pile (core/verticals.self_approve), under the same setting (state/upstream.json vert_self_approve).
# No Gemini check (no paid call): the pure duplicate check only. Undo = Vincent's digest Undo (positioning_values -> cc_set_state
# rolled back: status retired); a decided pile is never created again. Usable = labelled, no text on any slide, every slide on the
# server (the content autopilot's own usable test), counted by the week it was posted.
def _self_on() -> bool:
    if SELF_ON_HOOK is not None:
        return bool(SELF_ON_HOOK())
    try:
        import verticals as VT
        return bool(VT.finish_on(VT.SELF_SETTING))
    except Exception:  # noqa: BLE001 - unreadable = off (watching only, as before)
        return False


def _ready_of(codes: list, posts: dict) -> dict:
    if READY_HOOK is not None:
        return READY_HOOK(codes)
    try:
        import carousel_sourcing as CSG
        d = CSG.load()
        return {c: bool(CSG.media_state(c, d, posts.get(c))["ready"]) for c in codes}
    except Exception:  # noqa: BLE001 - unknown = not usable (never guessed)
        return {}


def carousel_birth(g: dict, labels: dict, posts: dict, ready: dict, now: datetime) -> dict:
    """The birth gate on one carousel pile: cluster_bank.gate on {usable, creators, weeks} -> {pass, have, miss, codes, handles}."""
    import cluster_bank as CB
    usable = [c for c in g["codes"] if isinstance(labels.get(c), dict) and not ((labels[c].get("facts") or {}).get("on_slide_text"))
              and ready.get(c)]
    hs = sorted({_h((posts.get(c) or {}).get("creator")) for c in usable} - {"", None})
    weeks: dict = {}
    for c in usable:
        t = (posts.get(c) or {}).get("posted_at")
        try:
            wk = CB.week_key(datetime.fromisoformat(str(t).replace("Z", "+00:00")))
        except (TypeError, ValueError):
            continue
        weeks[wk] = weeks.get(wk, 0) + 1
    row = {"have": {"usable": len(usable), "creators": len(hs)}, "weeks": weeks, "first_week": min(weeks) if weeks else None}
    return {**CB.gate(row, CB.gate_cfg(), now), "codes": usable, "handles": hs}


def _scored(labels: dict, items: dict, reg: dict) -> list[dict]:
    """Carousels already in a CC cluster (the truth), plus a label fit of 60+ with both parts matched (the Reel rule (b))."""
    import label_clusters as LC
    t = truth_map(labels, items, reg)
    out = [{"code": c, "cluster": cid} for c, cid in t.items()]
    for code, lab in (labels or {}).items():
        if code in t or not isinstance(lab, dict):
            continue
        for f in lab.get("cluster_fits") or []:
            if float(f.get("fit") or 0) >= LC.DUP_FIT_MIN and all(k in (f.get("matched") or []) for k in RL.MUST_MATCH):
                out.append({"code": code, "cluster": str(f.get("id") or "").upper()})
                break
    return out


def run_clusters(dry: bool = False, log=print, now: datetime | None = None, labels: dict | None = None, posts: dict | None = None,
                 items: dict | None = None) -> dict:
    """labels / posts / items: tests only. Never creates while R-NEW-CLUSTERS-ONLY is not promoted (ready_waiting_rule)."""
    import carousel_plan as CP
    import label_clusters as LC
    now = now or _now()
    day = _day(now)
    out = {"groups": 0, "ready": 0, "created": [], "same_as": [], "waiting_second_read": [], "ready_waiting_rule": [], "waiting": [],
           "skipped": None}
    STATE.mkdir(parents=True, exist_ok=True)
    with open(CLUSTER_LOCK, "a+") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"busy": "another carousel cluster run"}
        d = load()
        cs = d["clusters"]
        decided, pend = cs["decided"], cs["pending"]
        cnt = cs["days"].setdefault(day, {"confirms": 0, "creates": 0, "usd": 0.0})
        pure = labels is not None
        labels = labels if pure else d["labels"]
        posts = posts if posts is not None else _posts_live()
        items = items if items is not None else ({} if pure else (_sourcing_live().get("items") or {}))
        reg = CP.load_registry().get("clusters") or {}
        gs = LC.groups(labels, lambda code: _h((posts.get(code) or {}).get("creator")) or None, label_v=LABEL_V)
        out["groups"] = len(gs)
        scored = _scored(labels, items, reg)
        not_retired = {str(c.get("cluster_id") or k).upper() for k, c in reg.items() if isinstance(c, dict) and c.get("status") != "retired"}
        spent_now = 0.0

        def decide(g, result, cid, by, why=""):
            decided[g["key"]] = {"result": result, "id": cid, "at": _iso(now), "posts": len(g["codes"]), "by": by, "why": str(why)[:200]}
            pend.pop(g["key"], None)

        for g in gs:
            if g["key"] in decided:
                continue
            if LC._vt_mode() == "verticals":   # BIRTHGATE: carousel verticals are a closed list too (no paid check, no new CC row)
                born = carousel_birth(g, labels, posts, _ready_of(g["codes"], posts), now) if _self_on() else None
                if not (born and born["pass"]):   # C-SL17: only a pile past the birth gate approves itself
                    out.setdefault("watching", []).append({"key": g["key"], "posts": len(g["codes"]), "creators": len(g["handles"]),
                                                           **({"miss": born["miss"]} if born else {})})
                    continue
                rep = next((p for p in g["patterns"] if p.get("key") == g["key"]), g["patterns"][0])
                cand = {"key": g["key"], "name": rep.get("name") or g["key"], "format": rep.get("format") or g["key"],
                        "description": "; ".join(x for x in (rep.get("situation"), rep.get("central_action")) if x),
                        "codes": born["codes"], "handles": born["handles"],
                        "sources": [{"link": (posts.get(c) or {}).get("url") or f"https://www.instagram.com/p/{c}/",
                                     "account": "@" + _h((posts.get(c) or {}).get("creator")), "code": c} for c in born["codes"]]}
                dup = CP.cc_dup_check_pure(cand, reg, scored)
                if dup["dup_of"]:
                    out["same_as"].append({"key": g["key"], "id": dup["dup_of"], "by": "dup_check", "why": dup["why"]})
                    if not dry:
                        decide(g, "same_as", dup["dup_of"], "dup_check", dup["why"])
                    continue
                if dry:
                    out.setdefault("self_approve", []).append({"key": g["key"], "usable": born["have"]["usable"],
                                                               "creators": born["have"]["creators"]})
                    continue
                if cnt["creates"] >= LC.CREATE_MAX_DAY:
                    out["skipped"] = f"{LC.CREATE_MAX_DAY} new clusters today (cap); the rest wait for tomorrow"
                    break
                try:
                    cid = CP.auto_create_cluster(cand, second=None, now=now, provisional_days=LC._provisional_days(), self_approved=True)
                except CP.Refused as exc:
                    out.setdefault("errors", []).append({"key": g["key"], "error": str(exc)[:200]})
                    decide(g, "skipped", None, "create", str(exc))
                    continue
                cnt["creates"] += 1
                try:   # one line in Vincent's weekly digest (his Undo retires it)
                    import positioning_values as PV
                    PV.log_event("added", "cluster", cid, cards=["@" + h for h in born["handles"][:20]], note=cand["name"], now=now)
                except Exception:  # noqa: BLE001
                    pass
                decided[g["key"]] = {"result": "created", "id": cid, "at": _iso(now), "posts": len(born["codes"]),
                                     "creators": born["handles"][:12], "name": cand["name"], "state": "provisional", "by": "self_approve"}
                pend.pop(g["key"], None)
                out["created"].append({"key": g["key"], "id": cid, "name": cand["name"], "by": "self_approve"})
                log(f"carousel vertical {cid} '{cand['name']}' approved itself at the birth gate (provisional; Undo retires it)")
                reg = CP.load_registry().get("clusters") or {}
                not_retired.add(cid)
                continue
            if not LC.ready(g):
                out["waiting"].append({"key": g["key"], "posts": len(g["codes"]), "creators": len(g["handles"])})
                continue
            out["ready"] += 1
            rep = next((p for p in g["patterns"] if p.get("key") == g["key"]), g["patterns"][0])
            cand = {"key": g["key"], "name": rep.get("name") or g["key"], "format": rep.get("format") or g["key"],
                    "description": "; ".join(x for x in (rep.get("situation"), rep.get("central_action")) if x),
                    "codes": g["codes"], "handles": g["handles"]}
            p = pend.get(g["key"])
            if not p:
                dup = CP.cc_dup_check_pure(cand, reg, scored)
                if dup["dup_of"]:
                    out["same_as"].append({"key": g["key"], "id": dup["dup_of"], "by": "dup_check", "why": dup["why"]})
                    if not dry:
                        decide(g, "same_as", dup["dup_of"], "dup_check", dup["why"])
                    continue
                if cnt["confirms"] >= LC.CONFIRM_MAX_DAY:
                    out["skipped"] = f"{LC.CONFIRM_MAX_DAY} checks today (cap)"
                    break
                if dry:
                    out["created"].append({"key": g["key"], "would_check": True, "posts": len(g["codes"]), "creators": len(g["handles"])})
                    continue
                try:
                    ans, usd = _confirm(cand, g, reg)
                except Exception as exc:  # noqa: BLE001  tried again next run
                    out.setdefault("errors", []).append({"key": g["key"], "error": f"{type(exc).__name__}: {str(exc)[:160]}"})
                    continue
                cnt["confirms"] += 1
                cnt["usd"] = round(float(cnt.get("usd") or 0) + usd, 6)
                spent_now += usd
                same = str(ans.get("same_as") or "none").upper()
                if same != "NONE" and same in not_retired:
                    out["same_as"].append({"key": g["key"], "id": same, "by": "gemini_check"})
                    decide(g, "same_as", same, "gemini_check")
                    continue
                p = pend[g["key"]] = {"stage": "waiting_second_read", "ans": ans, "at": _iso(now)}
            if dry:
                out[p["stage"]].append(g["key"])
                continue
            sr = _second_read(g, cand, p["ans"])
            if not sr:
                p["stage"] = "waiting_second_read"
                out["waiting_second_read"].append(g["key"])
                continue
            same = str(sr.get("same_as") or "none").upper()
            if same != "NONE":
                if same in not_retired:
                    out["same_as"].append({"key": g["key"], "id": same, "by": "second_read"})
                    decide(g, "same_as", same, "second_read")
                else:
                    out["waiting_second_read"].append(g["key"])
                continue
            if not _auto_on():
                p.update(stage="ready_waiting_rule", second_read=sr)
                out["ready_waiting_rule"].append(g["key"])
                continue
            if cnt["creates"] >= LC.CREATE_MAX_DAY:
                out["skipped"] = f"{LC.CREATE_MAX_DAY} new clusters today (cap); the rest wait for tomorrow"
                break
            ans = p["ans"]
            new = dict(cand, name=str(ans.get("name") or cand["name"])[:80], format=ans.get("format") or cand["format"],
                       description=str(ans.get("description") or cand["description"])[:400],
                       sources=[{"link": (posts.get(c) or {}).get("url") or f"https://www.instagram.com/p/{c}/",
                                 "account": "@" + _h((posts.get(c) or {}).get("creator")), "code": c} for c in g["codes"]])
            try:
                cid = CP.auto_create_cluster(new, second=sr, now=now, provisional_days=LC._provisional_days())
            except CP.Refused as exc:
                out.setdefault("errors", []).append({"key": g["key"], "error": str(exc)[:200]})
                decide(g, "skipped", None, "create", str(exc))
                continue
            cnt["creates"] += 1
            try:   # one line in Vincent's weekly digest (Undo retires it)
                import positioning_values as PV
                PV.log_event("added", "cluster", cid, cards=["@" + h for h in g["handles"][:20]], note=new["name"], now=now)
            except Exception:  # noqa: BLE001
                pass
            decided[g["key"]] = {"result": "created", "id": cid, "at": _iso(now), "posts": len(g["codes"]), "creators": g["handles"][:12],
                                 "name": new["name"], "state": "provisional"}
            pend.pop(g["key"], None)
            out["created"].append({"key": g["key"], "id": cid, "name": new["name"]})
            log(f"created carousel cluster {cid} '{new['name']}' (provisional)")
            reg = CP.load_registry().get("clusters") or {}
            not_retired.add(cid)
        cs["last_run"] = {"at": _iso(now), **{k: (len(v) if isinstance(v, list) else v) for k, v in out.items()}}
        if not dry:
            with _update() as dd:   # labels may have been written meanwhile: only the cluster part + the check spend
                dd["clusters"] = cs
                if spent_now:
                    dd["spend"][day] = round(float(dd["spend"].get(day) or 0.0) + spent_now, 6)
    return out


# ------------------------------------------------------------------ CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Automatic carousel cluster labels + new carousel clusters (poscards-1122 T13)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("tick")
    t.add_argument("--max", type=int)
    t.add_argument("--codes")
    t.add_argument("--no-fetch", action="store_true")
    sub.add_parser("retry-failed")
    b = sub.add_parser("backfill")   # BIRTHGATE CD + 4a: old labels get a desire, the hour's carousel share (switch carousel_desire_backfill)
    b.add_argument("--max", type=int, default=10)
    c = sub.add_parser("clusters")
    c.add_argument("--dry", action="store_true")
    sh = sub.add_parser("show")
    sh.add_argument("code", nargs="?")
    a = ap.parse_args(argv)
    if a.cmd == "tick":
        print(json.dumps(tick(a.max, [x for x in (a.codes or "").split(",") if x] or None, fetch=not a.no_fetch), indent=1, default=str))
    elif a.cmd == "retry-failed":
        print(json.dumps(retry_failed()))
    elif a.cmd == "backfill":
        print(json.dumps(backfill_desire(max_n=a.max), indent=1, default=str))
    elif a.cmd == "clusters":
        print(json.dumps(run_clusters(dry=a.dry), indent=1, default=str, ensure_ascii=False))
    else:
        d = load()
        if a.code:
            print(json.dumps(d["labels"].get(a.code), indent=1, ensure_ascii=False))
        else:
            labs = [x for x in d["labels"].values() if isinstance(x, dict)]
            print(json.dumps({"labels": len(labs), "errors": sum(1 for x in labs if x.get("error")),
                              "in_cluster": sum(1 for x in labs if str(x.get("cluster_guess") or "").startswith("CC")),
                              "new": sum(1 for x in labs if x.get("cluster_guess") == "new"), "spend": d["spend"],
                              "runs": d["runs"][-3:], "clusters": d["clusters"].get("last_run")}, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
