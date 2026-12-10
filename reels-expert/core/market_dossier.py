"""market_dossier (marketbot-1202). Code supplies the facts, the Market bot judges, an answer key proves it.

Vincent, Dec 2 2026: "how do i make the market bot use the fingerprint and 4a systems to output crazy good positioning, persona, and
body/face labels". Rules of record 2026.12.02-25: ICP and positioning are creator-level labels (the Market bot labels each creator when
she is added and re-checks every 2 weeks against the whole market), never a Reel filter. Order (Vincent via the coordinator, Dec 2):
Labeller -> Sorter (verticals) -> market map and positioning, so only creators whose Reels are labelled AND sorted are labelled here.

  dossier()     one creator's facts, read from their single homes (nothing is copied into a second store):
                her market-map group with hit rate, supply, trend, crowding (state/market_space.json, market_scores.json); her 5
                nearest carded creators by fingerprint with their labels (state/fingerprints via core/market_space.vectors); her top
                outlier Reels (x = views vs her own normal, state/sourcing.json) with frame + video links; grid, bio, funnel signs
                (core/creator_screen.screen); her verticals from the Sorter (core/market_bot.her_clusters); her last card.
  eligible      MIN_LABELLED+ labelled Reels in her pack (core/market_pack.MIN_LABELED) AND MIN_SORTED_VERTICALS+ vertical from the
                Sorter (3+ of her Reels each, codebook cluster_min_reels). Below it she waits; the reason is recorded in the plan.
  plan()        who is due (never labelled, or labelled RELABEL_DAYS+ ago), in BIG batches judged against each other: one batch per
                WHOLE market-map group (or the whole market, scope market), who waits and why. Persona and positioning need
                MIN_LABELLED_FOR_POSITION (20) labelled Reels of hers, cited; below it the label is "not_enough_data". Owner of state/market_label_plan.json.
  codebook()    the closed lists, read from their existing homes: verticals = the live bank (positioning_codebook.clusters); look
                family + age band = the look codebook (core/looks.DIMS ethnic / age, adult bands only); face, build, chest, hair =
                positioning_codebook; persona = the open persona map's groups (core/persona_map, named like a human, merged when the
                same; a new group only as "new" with its name, its nearest group and why). "unsure" always allowed.
  check_labels()  the save check (market_bot.check_card, card block "labels"): codebook values only, evidence present and real (a
                Reel of her dossier + the second, a grid post, or a bio quote), a confidence, a reason when a value differs from
                her nearest neighbours' majority, and the changes since her last card flagged. A bad save is refused with the reason.
  score()       the answer key: Vincent's labels (face/body in state/look_labels.json via looks.label_save; persona, position and
                verticals in state/positioning_gold.json "label_key" via positioning_gold.label_key_save) against the bot's labels,
                per field with counts; bar 80%. Persona and position are open names, so they are scored pairwise.
CLI: python -m core.market_dossier dry <handle> [<handle> ...] | plan | pick20 | score   (dry writes nothing, wakes nothing)"""
from __future__ import annotations

import itertools
import json
import math
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for _p in (str(HERE), str(ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
STATE = Path(os.environ.get("MARKET_DOSSIER_STATE_DIR") or ROOT / "state")

MIN_LABELLED = 5            # = market_pack.MIN_LABELED: labelled Reels in her pack before the Market bot labels her
MIN_SORTED_VERTICALS = 1    # verticals from the Sorter (each 3+ of her Reels, codebook cluster_min_reels)
RELABEL_DAYS = 14           # Vincent / rules 2026.12.02-25: re-checked every 2 weeks against the whole market
# Vincent, Dec 2 2026 (via the coordinator): "whatever maps the positioning needs to look at a huge amount of Reels for a specific
# creator, and creators in BATCH at once like the whole market, bird's-eye; LLMs look at a few Reels and start labelling her".
MIN_LABELLED_FOR_POSITION = 20   # persona / positioning label only on 20+ labelled Reels of hers, cited; below: "not enough data"
NOT_ENOUGH = "not_enough_data"
SUMMARY_DAYS = 90           # the summary covers ALL her labelled Reels of the last 90 days (and the 30-day slice)
WIN_X = 2.0                 # a winner = 2x+ her own normal views (x in sourcing.json; GUESS, same scale as the outliers)
TYPICAL = 3                 # typical Reels (x nearest 1.0) the bot watches beside her top winners
NEIGHBOURS = 5
TOP_OUTLIERS = 5
UNSURE = "unsure"
CONF = ("low", "medium", "high")
WHY_MIN = 20                # characters for "why she differs from her neighbours" / "why a new persona group"
NEIGHBOUR_MAJORITY = 3      # of 5: a neighbour value counts as "the neighbourhood" at 3+ agreeing
# field -> minimum evidence items for a value that is not unsure (codebook rules where one exists)
MIN_EVIDENCE = {"verticals": 1, "look_family": 2, "age_band": 2, "face": 3, "build": 2, "chest": 2, "hair_colour": 2,
                "hair_length": 2, "persona": 3, "positioning": 0}
VALUE_FIELDS = ("look_family", "age_band", "face", "build", "chest", "hair_colour", "hair_length")
FIELDS = ("verticals",) + VALUE_FIELDS + ("persona", "positioning")
NEIGHBOUR_FIELDS = ("look_family", "age_band", "face", "build", "persona")
_YOUTH = re.compile(r"\b(teen\w*|school\s?girl\w*|high[- ]school\w*|underage|minor|child\w*|kid\w*|1[0-7]\s?(y/?o|years?))\b", re.I)


class Refused(ValueError):
    """A label save the server refuses; the message is the plain reason."""


def _h(handle) -> str:
    return str(handle or "").strip().lstrip("@").lower()


def _s(v, n: int = 300) -> str:
    return " ".join(str(v if v is not None else "").split())[:n]


def _read(p: Path, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _ts(v) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _nationality():
    try:
        import persona_map as PM
        return PM.NATIONALITY
    except Exception:  # noqa: BLE001
        return re.compile(r"\b(american|mexican|brazilian|korean|japanese|chinese|vietnamese|thai|filipin[oa]|russian|indian)\b", re.I)


def clean_text(where: str, text) -> str:
    """Free text the bot writes: never a nationality, never anything that suggests under 18."""
    t = _s(text)
    if _YOUTH.search(t):
        raise Refused(f"{where}: adults only; a word that suggests under 18 is never written")
    if _nationality().search(t):
        raise Refused(f"{where}: a nationality is never written (a broad look family is the field look_family)")
    return t


# ------------------------------------------------------------------ the codebook (closed lists, from their existing homes)
def codebook_pure(pc_book: dict, clusters: dict, persona_groups: dict, look_dims: dict) -> dict:
    """Pure. pc_book = positioning_codebook.load(); clusters = positioning_codebook.clusters(); persona_groups = persona_map groups;
    look_dims = looks.DIMS. -> {field: {values: {key: label}, unsure, open?}}"""
    def pc_vals(dim):
        vals = ((pc_book.get("dims") or {}).get(dim) or {}).get("values") or {}
        return {k: (v or {}).get("label") or k for k, v in vals.items()
                if (v or {}).get("state", "fixed") in ("fixed", "provisional") and k not in ("cant_tell", "unclear")}
    age_label = {"early_20s": "Early 20s look", "late_20s": "Late 20s look", "30s_plus": "30s+ mature look"}
    book = {
        "verticals": {"values": {cid: f"{c.get('name') or cid} ({c.get('lane') or 'reel'}, {c.get('state') or 'live'})"
                                 for cid, c in sorted((clusters or {}).items()) if (c or {}).get("state") in ("live", "provisional")}},
        "look_family": {"values": {k: k.replace("_", " ").title() for k in look_dims.get("ethnic") or []},
                        "note": "broad look family only; never a nationality"},
        "age_band": {"values": {k: age_label.get(k, k) for k in look_dims.get("age") or []},
                     "note": "adult bands only; nothing may suggest under 18"},
        "persona": {"values": {gid: _s(g.get("name"), 80) or gid for gid, g in sorted((persona_groups or {}).items())
                               if isinstance(g, dict) and g.get("level", "group") == "group" and g.get("status") != "merged"},
                    "open": "an existing group id, or value new with name (3-7 words), nearest (an existing group id) and why_new"},
        "positioning": {"values": {}, "open": "a plain 3-7 word name; the cell (look family x persona x verticals) is computed"},
    }
    for dim in ("face", "build", "chest", "hair_colour", "hair_length"):
        book[dim] = {"values": pc_vals(dim)}
    for f in book.values():
        f["unsure"] = UNSURE
    return book


def codebook() -> dict:
    import positioning_codebook as PC
    import looks as LK
    try:
        import persona_map as PM
        groups = PM.load().get("groups") or {}
    except Exception:  # noqa: BLE001 - no persona map = only "new" / unsure personas
        groups = {}
    return codebook_pure(PC.load(), PC.clusters(), groups, LK.DIMS)


# ------------------------------------------------------------------ eligibility, due, batches
def eligible_pure(pack: dict | None, verticals: list) -> tuple[bool, str]:
    if not pack:
        return False, "not a watched creator"
    if pack.get("feed_stale"):
        return False, f"feed stale: newest scrape {pack.get('feed_age_h')} h old (over 7 days)"
    lab = int(pack.get("labeled") or 0)
    if lab < MIN_LABELLED:
        return False, f"waits for the Labeller: {lab} of {pack.get('picked')} pack Reels labelled (needs {MIN_LABELLED})"
    reel_v = [v for v in verticals or [] if (v or {}).get("lane", "reel") == "reel"]
    if len(verticals or []) < MIN_SORTED_VERTICALS:
        return False, f"waits for the Sorter: no vertical holds 3+ of her Reels yet (needs {MIN_SORTED_VERTICALS})"
    return True, f"{lab} labelled Reels, {len(reel_v)} Reel vertical(s) from the Sorter"


def labels_at(card: dict | None) -> datetime | None:
    return _ts(((card or {}).get("labels") or {}).get("at"))


def labels_due(card: dict | None, now: datetime) -> bool:
    at = labels_at(card)
    return at is None or now - at >= timedelta(days=RELABEL_DAYS)


def due_pure(rows: list, cards: dict, now: datetime) -> tuple[list, list]:
    """rows = [{handle, ok, why, group}]. -> (due rows, waiting rows). Due = eligible and never labelled or labelled RELABEL_DAYS+ ago."""
    due, wait = [], []
    for r in rows:
        h = _h(r["handle"])
        if not r.get("ok"):
            wait.append({"handle": "@" + h, "why": r.get("why")})
            continue
        if not cards.get(h):
            wait.append({"handle": "@" + h, "why": "waits for her first card (competitor card job); labels sit on her card"})
            continue
        if labels_due(cards.get(h), now):
            at = labels_at(cards.get(h))
            due.append(dict(r, handle="@" + h, last=_iso(at) if at else None))
    return due, wait


def batches_pure(due: list, scope: str = "group") -> list:
    """Big batches, judged against each other (Vincent: "creators in BATCH at once like the whole market"). scope group = one batch
    per WHOLE market-map group (her creator group; no group = 'unmapped'), never split; scope market = every due creator in one batch.
    Key market:labels:<group|market>:<hash of the sorted handles>, so a batch is once-only."""
    import hashlib
    by: dict = {}
    for r in due:
        by.setdefault("market" if scope == "market" else (r.get("group") or "unmapped"), []).append(r["handle"])
    out = []
    for g, hs in sorted(by.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        hs = sorted(hs)
        k = hashlib.sha256("|".join(hs).encode()).hexdigest()[:8]
        out.append({"kind": "labels", "key": f"market:labels:{g}:{k}", "group": g, "handles": hs})
    return out


def summary_pure(h: str, reels: dict, labels: dict, now: datetime, days: int = SUMMARY_DAYS) -> dict:
    """ALL her labelled Reels, not a sample: format and desire mix, winners vs her normal, posting rhythm, look and persona signals
    (the Labeller's positioning cue words), over the last `days` and the 30-day slice. labelled_all counts every labelled Reel of hers
    (any date): the persona / positioning minimum reads it."""
    from collections import Counter
    mine = [r for r in (reels or {}).values() if isinstance(r, dict) and _h(r.get("creator")) == h]
    lab = lambda r: (labels or {}).get(r.get("code")) if isinstance((labels or {}).get(r.get("code")), dict) else None  # noqa: E731
    labelled_all = [r for r in mine if lab(r) and lab(r).get("format")]
    cut, cut30 = now - timedelta(days=days), now - timedelta(days=30)
    win = [r for r in mine if (_ts(r.get("posted_at")) or datetime.min.replace(tzinfo=timezone.utc)) >= cut]
    lw = [r for r in win if r in labelled_all]
    fmt, des, cue, clu = Counter(), Counter(), Counter(), Counter()
    for r in lw:
        lb = lab(r)
        fmt[str(lb.get("format") or "?")] += 1
        if lb.get("desire"):
            des[str(lb["desire"])] += 1
        if lb.get("positioning_cue") and not _YOUTH.search(str(lb["positioning_cue"])):   # adult words only reach the bot
            cue[_s(lb["positioning_cue"], 80).lower()] += 1
        if lb.get("cluster_guess") not in (None, "", "none", "new"):
            clu[str(lb["cluster_guess"])] += 1
    xs = [float(r["x"]) for r in win if isinstance(r.get("x"), (int, float))]
    winners = [r for r in win if isinstance(r.get("x"), (int, float)) and r["x"] >= WIN_X]
    wfmt = Counter(str((lab(r) or {}).get("format") or "?") for r in winners)
    dates = sorted(t for t in (_ts(r.get("posted_at")) for r in win) if t)
    gaps = [(b - a).total_seconds() / 86400 for a, b in zip(dates, dates[1:])]
    n30 = sum(1 for t in dates if t >= cut30)
    med = lambda v: sorted(v)[len(v) // 2] if v else None  # noqa: E731
    return {"window_days": days, "reels_in_window": len(win), "labelled_in_window": len(lw), "labelled_all": len(labelled_all),
            "reels_30d": n30, "per_week_30d": round(n30 / 30 * 7, 1), "per_week_window": round(len(win) / days * 7, 1),
            "median_gap_days": round(med(gaps), 1) if gaps else None,
            "format_mix": dict(fmt.most_common()), "desire_mix": dict(des.most_common(8)), "label_cluster_mix": dict(clu.most_common(5)),
            "winners": {"n": len(winners), "of": len(xs), "share": round(len(winners) / len(xs), 2) if xs else None, "bar_x": WIN_X,
                        "median_x": round(med(xs), 2) if xs else None, "winner_formats": dict(wfmt.most_common())},
            "look_persona_cues": dict(cue.most_common(8)),
            "labelled_codes": sorted(r.get("code") for r in labelled_all if r.get("code"))}


def typical_pure(h: str, reels: dict, labels: dict, n: int = TYPICAL) -> list:
    """Her typical labelled Reels (x nearest 1.0 = her normal), so the bot never judges her on winners alone."""
    mine = [r for r in (reels or {}).values() if isinstance(r, dict) and _h(r.get("creator")) == h and isinstance(r.get("x"), (int, float))
            and isinstance((labels or {}).get(r.get("code")), dict)]
    mine.sort(key=lambda r: (abs(math.log(max(float(r["x"]), 0.01))), str(r.get("code"))))
    return [{"code": r.get("code"), "x": round(float(r["x"]), 2), "duration_s": r.get("duration"), "url": r.get("url"),
             "video": (r.get("media") or {}).get("video_small") or (r.get("media") or {}).get("video")} for r in mine[:n]]


# ------------------------------------------------------------------ dossier pieces (pure)
def group_of_pure(h: str, space: dict, scores: dict) -> dict | None:
    """Her creator group on the market map (fine level) + its numbers from market_scores (hit rate = outlier_rate)."""
    groups = ((space.get("creator") or {}).get("groups") or {})
    for gid, g in sorted(groups.items()):
        if (g or {}).get("level") == "fine" and h in (g.get("members") or []):
            s = ((scores or {}).get("creator") or {}).get(gid) or {}
            fam = groups.get(g.get("parent")) or {}
            return {"id": gid, "name": g.get("name"), "status": g.get("status"), "creators": g.get("creators"),
                    "family": g.get("parent"), "family_name": fam.get("name"),
                    "hit_rate": s.get("outlier_rate"), "median_x": s.get("median_x"), "weekly_supply": s.get("weekly_supply"),
                    "trend": s.get("trend"), "crowding": s.get("crowding"), "reels": s.get("reels"),
                    "basis": "market_scores.json creator; hit_rate = share of the group's Reels that are outliers"}
    return None


def look_group_pure(h: str, space: dict) -> dict | None:
    for gid, g in sorted(((space.get("look") or {}).get("groups") or {}).items()):
        if (g or {}).get("level") == "fine" and h in (g.get("members") or []):
            return {"id": gid, "name": g.get("name"), "creators": g.get("creators"), "by": g.get("name_by")}
    return None


def card_labels(card: dict | None) -> dict:
    """The labels one card carries: the new labels block, else the legacy v2 / v3 values that share a codebook (face, build, chest,
    hair, verticals). Legacy persona keys come from the scrapped prewritten list: shown, never used for the neighbour majority."""
    c = card or {}
    lb = c.get("labels") or {}
    if lb:
        out = {f: (lb.get(f) or {}).get("value") for f in VALUE_FIELDS + ("persona",)}
        out["verticals"] = list((lb.get("verticals") or {}).get("values") or [])
        out["positioning"] = (lb.get("positioning") or {}).get("name")
        out["source"] = "labels"
        return out
    fb = c.get("face_body") or {}
    out = {"face": (fb.get("face") or {}).get("value"), "build": (fb.get("build") or {}).get("value"),
           "chest": (fb.get("chest") or {}).get("value"), "hair_colour": (fb.get("hair") or {}).get("colour"),
           "hair_length": (fb.get("hair") or {}).get("length"),
           "verticals": [x.get("id") for x in c.get("clusters") or [] if x.get("id")],
           "persona_old": (c.get("persona") or {}).get("value"), "source": "legacy card v%s" % (c.get("v") or 1)}
    return {k: v for k, v in out.items() if v not in (None, "", "cant_tell", "unclear")} if c else {}


def neighbours_pure(h: str, ids: list, matrix, cards: dict, k: int = NEIGHBOURS) -> list:
    """Her k nearest creators that carry a card, by cosine of the creator fingerprints (unit rows), with their labels."""
    import numpy as np
    if h not in ids:
        return []
    m = np.asarray(matrix, dtype=np.float32)
    i = ids.index(h)
    sims = m @ m[i]
    out = []
    for j in np.argsort(-sims):
        o = ids[j]
        if o == h or not cards.get(o):
            continue
        out.append({"handle": "@" + o, "similarity": round(float(sims[j]), 3), "labels": card_labels(cards.get(o))})
        if len(out) >= k:
            break
    return out


def outliers_pure(h: str, reels: dict, frames_of=lambda h, code: [], n: int = TOP_OUTLIERS) -> list:
    """Her Reels by x (views vs her own normal), biggest first."""
    mine = [r for r in (reels or {}).values() if isinstance(r, dict) and _h(r.get("creator")) == h and isinstance(r.get("x"), (int, float))]
    mine.sort(key=lambda r: -r["x"])
    out = []
    for r in mine[:n]:
        md = r.get("media") or {}
        out.append({"code": r.get("code"), "x": round(float(r["x"]), 2), "views": r.get("views"), "duration_s": r.get("duration"),
                    "posted_at": r.get("posted_at"), "url": r.get("url"), "video": md.get("video_small") or md.get("video"),
                    "thumb": md.get("thumb"), "frames": sorted(int(x) for x in frames_of(h, r.get("code")) or [])})
    return out


def majority(neigh: list, field: str) -> tuple[str | None, int]:
    vals = [((n.get("labels") or {}).get(field)) for n in neigh]
    vals = [v for v in vals if v and v != UNSURE]
    if not vals:
        return None, 0
    best = max(set(vals), key=lambda v: (vals.count(v), v))
    return (best, vals.count(best)) if vals.count(best) >= NEIGHBOUR_MAJORITY else (None, vals.count(best))


def dossier_pure(h: str, pack: dict, verticals: list, group: dict | None, look_group: dict | None, neigh: list, outl: list,
                 screen: dict | None, card: dict | None, now: datetime, summary: dict | None = None, typical: list | None = None,
                 her_reels: dict | None = None) -> dict:
    """her_reels = {code: duration} of ALL her Reels (any of them may be cited)."""
    ok, why = eligible_pure(pack, verticals)
    prof = pack.get("profile") or {}
    reels = dict(her_reels or {})
    reels.update({r.get("code"): r.get("duration") for r in (pack.get("recent") or []) + (pack.get("outliers") or [])})
    reels.update({r["code"]: r.get("duration_s") for r in outl})
    summary = summary or {}
    enough = int(summary.get("labelled_all") or 0) >= MIN_LABELLED_FOR_POSITION
    return {"handle": "@" + h, "at": _iso(now), "eligible": ok, "why": why,
            "minimum": {"labelled_reels": MIN_LABELLED, "sorted_verticals": MIN_SORTED_VERTICALS,
                        "labelled_reels_for_persona_positioning": MIN_LABELLED_FOR_POSITION},
            "persona_positioning": "ok" if enough else
            f"{NOT_ENOUGH}: {summary.get('labelled_all') or 0} labelled Reels of hers (needs {MIN_LABELLED_FOR_POSITION})",
            "summary": {k: v for k, v in summary.items() if k != "labelled_codes"},
            "labelled_codes": summary.get("labelled_codes") or [], "typical": typical or [],
            "pack": {"fingerprint": pack.get("fingerprint"), "labelled": pack.get("labeled"), "picked": pack.get("picked"),
                     "feed_age_h": pack.get("feed_age_h")},
            "market_group": group, "look_group": look_group,
            "verticals": [{"id": v.get("id"), "lane": v.get("lane"), "n": v.get("n"), "reels": (v.get("reels") or v.get("posts") or [])[:6]}
                          for v in verticals or []],
            "neighbours": neigh, "neighbour_majority": {f: majority(neigh, f)[0] for f in NEIGHBOUR_FIELDS},
            "outliers": outl,
            "profile": {"bio": prof.get("bio") or (pack.get("creator") or {}).get("bio") or "", "link_host": prof.get("link_host"),
                        "highlights": [x.get("title") for x in prof.get("highlights") or []], "pinned": prof.get("pinned") or [],
                        "grid": [g.get("code") for g in prof.get("grid") or pack.get("grid") or []],
                        "followers": (pack.get("creator") or {}).get("followers"), "median_views": (pack.get("creator") or {}).get("median_views")},
            "funnel": {"kind": (screen or {}).get("kind"), "signs": ((screen or {}).get("funnel") or {}).get("signs") or []} if screen else None,
            "last_card": {"at": (card or {}).get("at"), "v": (card or {}).get("v"), "labels": card_labels(card),
                          "labels_at": ((card or {}).get("labels") or {}).get("at")} if card else None,
            "reel_seconds": {c: d for c, d in reels.items() if c}}


# ------------------------------------------------------------------ the save check
def _evidence(where: str, raw, dossier: dict) -> list:
    if raw in (None, ""):
        return []
    if not isinstance(raw, list):
        raise Refused(f"{where}: evidence is a list of {{reel, at_s, saw}} / {{grid, saw}} / {{bio}}")
    secs = dossier.get("reel_seconds") or {}
    grid = set((dossier.get("profile") or {}).get("grid") or []) | set((dossier.get("profile") or {}).get("pinned") or [])
    bio = " ".join(re.sub(r"[^a-z0-9&@#]+", " ", str((dossier.get("profile") or {}).get("bio") or "").lower()).split())
    out, seen = [], set()
    for e in raw[:12]:
        if not isinstance(e, dict):
            raise Refused(f"{where}: each evidence item is an object")
        saw = clean_text(f"{where} evidence", e.get("saw"))
        if e.get("reel"):
            code = str(e["reel"]).strip()
            if code not in secs:
                raise Refused(f"{where}: Reel {code} is not in her dossier (her pack or her top outliers)")
            try:
                at = float(e.get("at_s"))
            except (TypeError, ValueError):
                raise Refused(f"{where}: Reel {code} needs at_s, the second you saw it") from None
            dur = secs.get(code)
            if at < 0 or (isinstance(dur, (int, float)) and at > float(dur) + 1):
                raise Refused(f"{where}: Reel {code} at {at:g}s is outside the Reel (it lasts {dur}s)")
            if len(saw) < 3:
                raise Refused(f"{where}: Reel {code}: say what you saw at {at:g}s")
            key, item = f"reel:{code}@{int(at)}", {"reel": code, "at_s": round(at, 1), "saw": saw}
        elif e.get("grid"):
            code = str(e["grid"]).strip()
            if code not in grid:
                raise Refused(f"{where}: {code} is not a post on her grid")
            key, item = f"grid:{code}", {"grid": code, "saw": saw}
        elif e.get("bio"):
            q = " ".join(re.sub(r"[^a-z0-9&@#]+", " ", str(e["bio"]).lower()).split())
            if len(q) < 3 or q not in bio:
                raise Refused(f"{where}: the bio quote is not in her bio")
            key, item = f"bio:{q}", {"bio": _s(e["bio"], 200)}
        else:
            raise Refused(f"{where}: evidence names a reel (with at_s), a grid post or a bio quote")
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def _rests_on(where: str, raw, codes: set) -> list:
    """The labelled Reels of hers a persona / positioning label rests on: MIN_LABELLED_FOR_POSITION+ distinct codes, each one of
    her labelled Reels."""
    if not isinstance(raw, list):
        raise Refused(f"{where}: rests_on, the list of her labelled Reel codes this label rests on ({MIN_LABELLED_FOR_POSITION}+)")
    out = []
    for c in raw:
        c = str(c or "").strip()
        if c not in codes:
            raise Refused(f"{where}: rests_on {c or '?'} is not one of her labelled Reels")
        if c not in out:
            out.append(c)
    if len(out) < MIN_LABELLED_FOR_POSITION:
        raise Refused(f"{where}: rests on {len(out)} of her labelled Reels; cite {MIN_LABELLED_FOR_POSITION}+")
    return out


def _conf(where: str, v) -> str:
    c = str(v or "").lower()
    if c not in CONF:
        raise Refused(f"{where}: confidence low / medium / high")
    return c


def _norm_key(v) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(v or "").strip().lower()).strip("_")


def check_labels(labels: dict, dossier: dict, book: dict, last: dict | None = None) -> dict:
    """Pure. labels = what the bot sent; dossier = her dossier (dossier_pure); book = codebook(); last = her last card's labels
    block. -> the record to store under card["labels"], with "changes" flagged. Raises Refused with the plain reason."""
    if not isinstance(labels, dict):
        raise Refused("labels must be an object")
    unknown = set(labels) - set(FIELDS) - {"differs"}
    if unknown:
        raise Refused("labels: unknown field(s) " + ", ".join(sorted(unknown)) + "; fields: " + ", ".join(FIELDS))
    if not dossier.get("eligible"):
        raise Refused(f"{dossier.get('handle')}: not ready for labels ({dossier.get('why')})")
    miss = [f for f in FIELDS if f not in labels]
    if miss:
        raise Refused("labels: every field is required (unsure is always allowed): missing " + ", ".join(miss))
    differs = labels.get("differs") or {}
    if not isinstance(differs, dict):
        raise Refused("differs: {field: why} for each value that is not her neighbours' majority")
    out: dict = {}
    # verticals
    v = labels["verticals"] if isinstance(labels["verticals"], dict) else {}
    vals = v.get("values")
    if vals == UNSURE or vals == [UNSURE]:
        out["verticals"] = {"values": [], "unsure": True, "evidence": [], "confidence": None}
    else:
        if not isinstance(vals, list) or not 1 <= len(vals) <= 3:
            raise Refused("verticals.values: 1-3 vertical ids from the codebook, or unsure")
        allowed = (book.get("verticals") or {}).get("values") or {}
        clean = []
        for x in vals:
            x = str(x or "").strip().upper()
            if x not in allowed:
                raise Refused(f"verticals: {x} is not a live vertical; allowed: {', '.join(sorted(allowed))}")
            if x not in clean:
                clean.append(x)
        ev = _evidence("verticals", v.get("evidence"), dossier)
        if len({e.get("reel") for e in ev if e.get("reel")}) < len(clean):
            raise Refused("verticals: one Reel (with its second) per vertical you name")
        sorter = [x.get("id") for x in dossier.get("verticals") or []]
        out["verticals"] = {"values": clean, "evidence": ev, "confidence": _conf("verticals", v.get("confidence")),
                            "sorter": sorter, "matches_sorter": bool(set(clean) & set(sorter))}
    # value fields
    for f in VALUE_FIELDS:
        blk = labels[f] if isinstance(labels[f], dict) else {"value": labels[f]}
        val = _norm_key(blk.get("value"))
        if f == "age_band" and _YOUTH.search(str(blk.get("value") or "")):
            raise Refused("age_band: adult bands only (early_20s, late_20s, 30s_plus) or unsure")
        if val in ("", UNSURE, "unclear", "cant_tell"):
            out[f] = {"value": UNSURE, "evidence": [], "confidence": None}
            continue
        allowed = (book.get(f) or {}).get("values") or {}
        if val not in allowed:
            labels_map = {_norm_key(lbl): k for k, lbl in allowed.items()}
            val = labels_map.get(val, val)
        if val not in allowed:
            raise Refused(f"{f}: {blk.get('value')!r} is not in the codebook; allowed: {', '.join(sorted(allowed))} or unsure")
        ev = _evidence(f, blk.get("evidence"), dossier)
        need = MIN_EVIDENCE[f]
        if f in ("face", "build", "chest", "hair_colour", "hair_length", "look_family", "age_band"):
            ev_n = sum(1 for e in ev if e.get("reel") or e.get("grid"))
        else:
            ev_n = len(ev)
        if ev_n < need:
            raise Refused(f"{f} {val}: {need}+ evidence frames (Reel + second, or grid post) needed ({ev_n} given); else unsure")
        out[f] = {"value": val, "evidence": ev, "confidence": _conf(f, blk.get("confidence"))}
    # persona (open groups: an existing id, or new with name + nearest + why)
    p = labels["persona"] if isinstance(labels["persona"], dict) else {"value": labels["persona"]}
    pv = str(p.get("value") or "").strip()
    groups = (book.get("persona") or {}).get("values") or {}
    codes = set(dossier.get("labelled_codes") or [])
    have = int((dossier.get("summary") or {}).get("labelled_all") or 0)
    enough = have >= MIN_LABELLED_FOR_POSITION and len(codes) >= MIN_LABELLED_FOR_POSITION
    pos_raw = labels["positioning"] if isinstance(labels["positioning"], dict) else {"name": labels["positioning"]}
    if not enough:   # Vincent Dec 2: an LLM that saw a few Reels never labels her persona or position
        for f, v in (("persona", pv), ("positioning", str(pos_raw.get("name") or ""))):
            if _norm_key(v) not in ("", UNSURE, NOT_ENOUGH, "unclear"):
                raise Refused(f"{f}: not enough data: {have} labelled Reels of hers, a {f} label needs "
                              f"{MIN_LABELLED_FOR_POSITION}+ (send {NOT_ENOUGH})")
        out["persona"] = {"value": NOT_ENOUGH, "labelled_reels": have}
        pv = NOT_ENOUGH
    else:
        rests = _rests_on("persona", p.get("rests_on"), codes) if pv.lower() not in ("", UNSURE, "unclear") else []
    if pv == NOT_ENOUGH:
        pass
    elif pv.lower() in ("", UNSURE, "unclear"):
        out["persona"] = {"value": UNSURE, "evidence": [], "confidence": None}
    else:
        ev = _evidence("persona", p.get("evidence"), dossier)
        surfaces = {"reel" if e.get("reel") else "grid" if e.get("grid") else "bio" for e in ev}
        if len(ev) < MIN_EVIDENCE["persona"] or len(surfaces) < 2:
            raise Refused(f"persona: {MIN_EVIDENCE['persona']}+ evidence from 2+ surfaces (Reels, grid, bio) needed "
                          f"({len(ev)} from {', '.join(sorted(surfaces)) or 'none'}); else unsure")
        rec = {"evidence": ev, "confidence": _conf("persona", p.get("confidence"))}
        if pv.lower() == "new":
            name = clean_text("persona.name", p.get("name"))
            nearest = str(p.get("nearest") or "").strip()
            why = clean_text("persona.why_new", p.get("why_new"))
            if not 3 <= len(name.split()) <= 7:
                raise Refused("persona new: a plain name of 3-7 words")
            if groups and nearest not in groups:
                raise Refused(f"persona new: nearest must be the closest existing group id ({', '.join(sorted(groups)[:12])} ...)")
            if len(why) < 30:
                raise Refused("persona new: why_new, 30+ characters on what no existing group covers (merge when it is the same)")
            if _norm_key(name) in {_norm_key(n) for n in groups.values()}:
                raise Refused(f"persona new: {name!r} is already a group name: use that group's id")
            rec.update(value="new", name=name, nearest=nearest, why_new=why)
        else:
            if pv not in groups:
                raise Refused(f"persona: {pv} is not a persona group; use a group id, new (with name, nearest, why_new) or unsure")
            rec.update(value=pv, name=groups[pv])
        rec["rests_on"] = rests
        out["persona"] = rec
    # positioning: the cell is computed; the bot gives the plain name and the Reels it rests on
    pos = pos_raw
    pname = clean_text("positioning.name", pos.get("name"))
    if not enough:
        out["positioning"] = {"name": NOT_ENOUGH, "cell": None, "labelled_reels": have}
    elif pname.lower() in ("", UNSURE):
        out["positioning"] = {"name": UNSURE, "cell": None}
    else:
        if not 3 <= len(pname.split()) <= 7:
            raise Refused("positioning.name: a plain 3-7 word name, or unsure")
        out["positioning"] = {"name": pname, "cell": cell(out), "confidence": _conf("positioning", pos.get("confidence")),
                              "rests_on": _rests_on("positioning", pos.get("rests_on"), codes)}
    # differs from the neighbourhood: a reason, never silence
    maj = dossier.get("neighbour_majority") or {}
    why_d = {}
    for f in NEIGHBOUR_FIELDS:
        mine = (out.get(f) or {}).get("value")
        m = maj.get(f)
        if m and mine not in (None, UNSURE, NOT_ENOUGH) and mine != m:
            why = clean_text(f"differs.{f}", differs.get(f))
            if len(why) < WHY_MIN:
                raise Refused(f"{f} {mine}: her nearest neighbours mostly say {m}; say why she differs (differs.{f}, {WHY_MIN}+ characters)")
            why_d[f] = {"neighbours": m, "why": why}
    out["differs"] = why_d
    out["changes"] = changes(out, last)
    return out


def cell(rec: dict) -> str | None:
    """Position = face/body x persona x content (Vincent Nov 26): look family | persona | first vertical; None while any is unsure."""
    lf = (rec.get("look_family") or {}).get("value")
    pe = (rec.get("persona") or {}).get("value")
    pe = (rec.get("persona") or {}).get("name") if pe == "new" else pe
    vs = (rec.get("verticals") or {}).get("values") or []
    if not vs or lf in (None, UNSURE) or pe in (None, UNSURE):
        return None
    return f"{lf}|{pe}|{vs[0]}"


def _val(rec: dict, f: str):
    b = (rec or {}).get(f) or {}
    if f == "verticals":
        return sorted(b.get("values") or [])
    if f == "positioning":
        return b.get("cell")
    return b.get("value")


def changes(new: dict, last: dict | None) -> list:
    if not last:
        return []
    return [{"field": f, "was": _val(last, f), "now": _val(new, f)} for f in FIELDS if _val(last, f) != _val(new, f)]


# ------------------------------------------------------------------ answer key + scorer
def pairwise(key: dict, got: dict) -> dict:
    """Open names: of the creator pairs he put together, how many the bot put together; of those he kept apart, how many apart."""
    hs = sorted(h for h in key if h in got and key[h] and got[h] and got[h] not in (UNSURE, NOT_ENOUGH))
    t_n = t_ok = a_n = a_ok = 0
    for a, b in itertools.combinations(hs, 2):
        same_k, same_g = _norm_key(key[a]) == _norm_key(key[b]), got[a] == got[b]
        if same_k:
            t_n += 1
            t_ok += same_g
        else:
            a_n += 1
            a_ok += not same_g
    pct = lambda x, n: round(100 * x / n) if n else None  # noqa: E731
    return {"creators": len(hs), "together": {"agree": t_ok, "n": t_n, "pct": pct(t_ok, t_n)},
            "apart": {"agree": a_ok, "n": a_n, "pct": pct(a_ok, a_n)}}


def score_pure(look_key: dict, label_key: dict, cards: dict, bar: int = 80) -> dict:
    """Per field, with counts. look_key = his look labels (looks.look_labels: face, build, chest, hair_colour, hair_length, ethnic,
    age); label_key = positioning_gold "label_key" rows (persona_name, position_name, verticals). The bot's unsure on a creator he
    labelled is a miss and is also counted apart. Bot-written key rows never count (answer_key.bot_write)."""
    try:
        from answer_key import bot_write
    except ImportError:
        from core.answer_key import bot_write
    look_key = {_h(h): r for h, r in (look_key or {}).items() if isinstance(r, dict) and not bot_write(r)}
    label_key = {_h(h): r for h, r in (label_key or {}).items() if isinstance(r, dict) and not bot_write(r)}
    bot = {_h(h): (c or {}).get("labels") or {} for h, c in (cards or {}).items()}
    out = {}
    pairs = {"look_family": "ethnic", "age_band": "age", "face": "face", "build": "build", "chest": "chest",
             "hair_colour": "hair_colour", "hair_length": "hair_length"}
    for f, kf in pairs.items():
        n = agree = unsure = 0
        misses = []
        for h, row in look_key.items():
            his = row.get(kf)
            if not his or not bot.get(h):
                continue
            n += 1
            mine = _val(bot[h], f)
            unsure += mine == UNSURE
            if mine == his:
                agree += 1
            else:
                misses.append({"handle": "@" + h, "his": his, "bot": mine})
        out[f] = _verdict(agree, n, bar, unsure=unsure, misses=misses)
    n = agree = 0
    misses = []
    for h, row in label_key.items():
        his = {str(x).upper() for x in row.get("verticals") or []}
        if not his or not bot.get(h):
            continue
        n += 1
        mine = set(_val(bot[h], "verticals") or [])
        if his & mine:
            agree += 1
        else:
            misses.append({"handle": "@" + h, "his": sorted(his), "bot": sorted(mine)})
    out["verticals"] = _verdict(agree, n, bar, misses=misses, rule="one shared vertical id")
    for f, kf in (("persona", "persona_name"), ("positioning", "position_name")):
        key = {h: r.get(kf) for h, r in label_key.items() if r.get(kf)}
        got = {}
        for h in key:
            b = bot.get(h) or {}
            if f == "persona":
                p = b.get("persona") or {}
                got[h] = (p.get("name") if p.get("value") == "new" else p.get("value")) or None
            else:
                got[h] = ((b.get("positioning") or {}).get("cell")) or None
        pw = pairwise(key, got)
        ok = None
        if pw["together"]["n"] and pw["apart"]["n"]:
            ok = pw["together"]["pct"] >= bar and pw["apart"]["pct"] >= bar
        out[f] = dict(pw, bar=bar, pass_=ok, rule="pairwise: together and apart both at the bar")
    return out


def _verdict(agree: int, n: int, bar: int, **extra) -> dict:
    pct = round(100 * agree / n) if n else None
    return {"agree": agree, "n": n, "pct": pct, "bar": bar, "pass_": None if not n else pct >= bar,
            **{k: (v[:10] if isinstance(v, list) else v) for k, v in extra.items()}}


def pick20_pure(rows: list, n: int = 20) -> list:
    """rows = [{handle, ok, group, look_group, verticals}]. Spread first: round-robin over market-map groups, preferring a look group
    and a vertical not yet in the list; eligible creators only; deterministic."""
    pool = [r for r in rows if r.get("ok")]
    by: dict = {}
    for r in sorted(pool, key=lambda r: r["handle"]):
        by.setdefault(r.get("group") or "unmapped", []).append(r)
    out, looks_seen, vert_seen = [], set(), set()
    order = sorted(by, key=lambda g: (-len(by[g]), g))
    while len(out) < n and any(by.values()):
        for g in order:
            if not by[g] or len(out) >= n:
                continue
            best = max(by[g], key=lambda r: ((r.get("look_group") not in looks_seen) + len(set(r.get("verticals") or []) - vert_seen),
                                             r["handle"] == min(x["handle"] for x in by[g])))
            by[g].remove(best)
            out.append(best)
            looks_seen.add(best.get("look_group"))
            vert_seen |= set(best.get("verticals") or [])
    return out


# ------------------------------------------------------------------ live (read-only except plan(write=True))
class _Ctx:
    """Everything a batch of dossiers reads, loaded once."""
    def __init__(self):
        import market_pack as MP
        import market_bot as MB
        self.MP, self.MB = MP, MB
        self.src = _read(STATE / "sourcing.json", {}) or {}
        self.space = _read(STATE / "market_space.json", {}) or {}
        self.scores = _read(STATE / "market_scores.json", {}) or {}
        try:
            self.cards = {_h(k): v for k, v in (MB.view().get("cards") or {}).items() if isinstance(v, dict)}
        except Exception:  # noqa: BLE001
            self.cards = {}
        self.labels = MP._labels() or {}
        self._vec = None
        self._screen = None
        self._book = None

    def book(self):
        if self._book is None:
            try:
                self._book = codebook()
            except Exception as e:  # noqa: BLE001
                self._book = {"error": f"codebook unavailable ({type(e).__name__})"}
        return self._book

    def vectors(self):
        if self._vec is None:
            try:
                import market_space as MS
                ids, m, _ = MS.vectors("creator")
                self._vec = (list(ids), m)
            except Exception:  # noqa: BLE001 - no fingerprints = no neighbours (said in the dossier)
                self._vec = ([], None)
        return self._vec

    def screen(self, h: str):
        try:
            import creator_screen as CS
            if self._screen is None:
                self._screen = {_h(r.get("handle")): r for r in CS.watched_inputs()}
            row = self._screen.get(h)
            return CS.screen(row) if row else None
        except Exception:  # noqa: BLE001
            return None


def dossier(handle: str, ctx: _Ctx | None = None, now: datetime | None = None, with_screen: bool = True,
            pack: dict | None = None) -> dict | None:
    """pack: her pack when the caller already has it (market_pack.pack attaches the dossier to the pack the bot reads)."""
    ctx = ctx or _Ctx()
    h = _h(handle)
    now = now or datetime.now(timezone.utc)
    pack = pack if pack is not None else ctx.MP.pack(h, dossier=False)
    if not pack:
        return None
    try:
        vert = ctx.MB.her_clusters(h)
    except Exception:  # noqa: BLE001
        vert = []
    ids, m = ctx.vectors()
    neigh = neighbours_pure(h, ids, m, ctx.cards) if m is not None else []
    try:
        import proof_frames as PF
        fr = PF.have
    except Exception:  # noqa: BLE001
        fr = lambda h, c: []  # noqa: E731
    outl = outliers_pure(h, ctx.src.get("reels") or {}, fr)
    try:
        import carousel_sourcing as CS
        base = ROOT / "competitors" / h / "frames"
        for r in outl:
            r["frame_links"] = [CS.link(base / f"{r['code']}_{n}.jpg") for n in r["frames"]]
    except Exception:  # noqa: BLE001 - a link is never worth a failed dossier
        pass
    reels = ctx.src.get("reels") or {}
    her = {c: r.get("duration") for c, r in reels.items() if isinstance(r, dict) and _h(r.get("creator")) == h}
    out = dossier_pure(h, pack, vert, group_of_pure(h, ctx.space, ctx.scores), look_group_pure(h, ctx.space), neigh, outl,
                       ctx.screen(h) if with_screen else None, ctx.cards.get(h), now,
                       summary=summary_pure(h, reels, ctx.labels, now), typical=typical_pure(h, reels, ctx.labels), her_reels=her)
    out["codebook"] = ctx.book()   # the closed lists her labels are checked against
    return out


def rows_live(ctx: _Ctx | None = None) -> list:
    ctx = ctx or _Ctx()
    out = []
    for p in ctx.MP.watched():
        h = _h(p["handle"])
        if ((ctx.src.get("handles") or {}).get(h) or {}).get("removed_at"):
            continue
        try:
            vert = ctx.MB.her_clusters(h) if p.get("ready") else []
        except Exception:  # noqa: BLE001
            vert = []
        ok, why = eligible_pure(p, vert)
        g = group_of_pure(h, ctx.space, ctx.scores) or {}
        lg = look_group_pure(h, ctx.space) or {}
        out.append({"handle": h, "ok": ok, "why": why, "group": g.get("id"), "look_group": lg.get("id"),
                    "verticals": [v.get("id") for v in vert]})
    return out


def plan(now: datetime | None = None, write: bool = False, ctx: _Ctx | None = None, scope: str = "group") -> dict:
    ctx = ctx or _Ctx()
    now = now or datetime.now(timezone.utc)
    rows = rows_live(ctx)
    due, wait = due_pure(rows, ctx.cards, now)
    out = {"at": _iso(now), "minimum": {"labelled_reels": MIN_LABELLED, "sorted_verticals": MIN_SORTED_VERTICALS},
           "relabel_days": RELABEL_DAYS, "scope": scope, "batches": batches_pure(due, scope), "waiting": wait,
           "counts": {"watched": len(rows), "eligible": sum(1 for r in rows if r["ok"]), "due": len(due), "waiting": len(wait)}}
    if write:
        fd, tmp = tempfile.mkstemp(prefix=".mlp-", dir=str(STATE))
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        os.chmod(tmp, 0o644)
        os.replace(tmp, STATE / "market_label_plan.json")
    return out


def score_live() -> dict:
    import looks as LK
    import positioning_gold as PG
    ctx_cards = {_h(k): v for k, v in ((__import__("market_bot").view().get("cards")) or {}).items()}
    return score_pure(LK.look_labels(), PG.load().get("label_key") or {}, ctx_cards)


def summary(d: dict) -> dict:
    """Counts only (no media links): what the dry run prints."""
    g = d.get("market_group") or {}
    return {"handle": d["handle"], "eligible": d["eligible"], "why": d["why"],
            "group": g.get("id"), "group_hit_rate": g.get("hit_rate"), "group_supply_wk": g.get("weekly_supply"),
            "group_trend": g.get("trend"), "group_creators": g.get("creators"),
            "verticals": [f"{v['id']}({v['n']})" for v in d.get("verticals") or []],
            "neighbours": len(d.get("neighbours") or []), "neighbours_labelled_new": sum(1 for n in d.get("neighbours") or []
                                                                                       if (n.get("labels") or {}).get("source") == "labels"),
            "neighbour_majority": d.get("neighbour_majority"),
            "summary": {k: v for k, v in (d.get("summary") or {}).items() if k in ("reels_in_window", "labelled_in_window",
                        "labelled_all", "per_week_30d", "median_gap_days", "winners")},
            "format_mix_n": len((d.get("summary") or {}).get("format_mix") or {}),
            "desire_mix_n": len((d.get("summary") or {}).get("desire_mix") or {}),
            "persona_positioning": d.get("persona_positioning"), "typical": len(d.get("typical") or []),
            "outliers": len(d.get("outliers") or []), "outlier_x": [o["x"] for o in d.get("outliers") or []],
            "outlier_frames": sum(len(o.get("frames") or []) for o in d.get("outliers") or []),
            "outlier_video_links": sum(1 for o in d.get("outliers") or [] if o.get("video")),
            "grid_posts": len((d.get("profile") or {}).get("grid") or []), "highlights": len((d.get("profile") or {}).get("highlights") or []),
            "bio_chars": len((d.get("profile") or {}).get("bio") or ""),
            "funnel_kind": (d.get("funnel") or {}).get("kind"), "funnel_signs": len((d.get("funnel") or {}).get("signs") or []),
            "codebook_fields": {f: len((v or {}).get("values") or {}) for f, v in (d.get("codebook") or {}).items() if isinstance(v, dict)},
            "last_card": (d.get("last_card") or {}).get("at"), "last_card_v": (d.get("last_card") or {}).get("v")}


def main(argv: list) -> int:
    cmd = argv[0] if argv else "plan"
    if cmd == "dry":
        ctx = _Ctx()
        for h in argv[1:]:
            d = dossier(h, ctx)
            print(json.dumps(summary(d) if d else {"handle": h, "missing": "not watched"}, ensure_ascii=False))
        return 0
    if cmd == "plan":
        p = plan(write="--write" in argv)
        print(json.dumps({"counts": p["counts"], "batches": [(b["group"], len(b["handles"])) for b in p["batches"]],
                          "waiting": p["waiting"]}, ensure_ascii=False, indent=1))
        return 0
    if cmd == "pick20":
        print(json.dumps(pick20_pure(rows_live()), ensure_ascii=False, indent=1))
        return 0
    if cmd == "score":
        print(json.dumps(score_live(), ensure_ascii=False, indent=1))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
