"""v184 production source supply (Vincent, direct chat 2026-10-26 19:11 ICT: "if C2 doesnt have new sources, immediately
tell the scraper to go scrapes new sources from the creator that have clusters related to it and find more sources for
it, so for a productions soucre we can assign a few comeptitors handles for it to get from and filter out after
analysts").

1. Each Production cluster has assigned competitor handles in state/production_sources.json. Only Vincent or Elle add a
   handle (R-ADD-SOURCES: the Add-sources box / Sourcing page, logged with who added it by core/source_add.py), which
   writes "source_for: C2" in that creator's watchlist notes; a handle tagged that way joins the list.
   sourcing-fix-1107 (Vincent 2026-11-07 "Yes, fix all"): creators outside the Production / in-test clusters are not
   re-scraped (gate_pauses, R-SOURCE-RESULTS); sources longer than 30 s (video-model limit) and accepted Reels waiting
   for a re-check read are never usable (source_holds / mark_rows).
   v185 (Vincent 19:25 ICT "the target source sghould be unlimited"): no ceiling. Every assigned handle of every
   Production cluster is on a continuous recurring schedule (next scrape = cooldown end, 6 min from any other scan,
   one scan at a time on the same burner); the low-supply rule below is a priority bump on top.
2. Low supply: usable sources = the cluster's saved library Reels with US-fit >= us_fit_min, not on any EC card or in
   the Reel lineage (v201: no brand-fit requirement any more; we direct copy). Below low_supply_threshold (default 14 = 2 Production
   batches: a 9-Reel window is 70% faithful adaptations = 7 new sources) the scraper is told at once: each assigned
   handle, then up to similar_max similar creators (other creators with Reels in this cluster in the library), is put on
   the existing research schedule (research_workspace scheduled_for, 6 min apart), skipping any handle already queued,
   running, scheduled or in its cooldown. Same scan path and scan profile as the Mon/Thu watchlist: no AdsPower,
   login, profile or cap change, no model call, no spend.
3. Every scraped Reel still in Uncategorized is scored for the cluster (c2_candidates: fit 0-100 + confidence) and put
   in the filter queue (state/source_filter_queue.json): checks brand_she_is_not, us_rubric and analyst are pending and
   the Reel is NOT usable until the Strategist / Analyst adds it to the cluster (marketing_cluster_reel_add with its
   US-fit), which this module then records as accepted.
4. The hourly autopilot raises SOURCE_SUPPLY_LOW / SOURCE_FILTER_QUEUE as bot work for the Strategist (no Vincent
   question). reels-source-supply.timer runs this every 15 minutes.
5. v201 (task_v201, Vincent 2026-10-26 18:05-18:49 CDT): ONE scraped pool, every cluster. The Grok Analyst's read
   (core/source_video_fit record) decides: pass = US >= us_fit_min
   (language + culture + hook only) AND fit >= cluster_fit_min in the Reel's BEST cluster; a Reel that misses its queue
   cluster but reaches the bar in another is REROUTED there; rejected only when no cluster reaches it (or US fails).
   noicp-1202 (Vincent Dec 2 2026: "we dont filter anything ... remove that rules"): ICP and positioning are recorded labels, never a gate. No "She is NOT" check. Reels posted more than 90 days ago are not judged (expired).
   Every cluster in the judge's list gets its own usable count, low-supply flag and source list; scrapes are still
   only scheduled for the Production clusters in production_sources.json.
6. v207 (task_v207): ANY Analyst verdict lands on its queue row at once, whatever the row's prior status: the systemd
   path unit reels-source-reads.path (state/source_video_fit.json) runs apply_reads() seconds after each
   marketing_reel_analysis_save (same _pool decision as run(), no new candidates, no scrape scheduling). Every change of
   status / usable / cluster / read stamps queue_updated_at, and every new Grok read gets one VERDICT line in
   state/source_supersede.log. run() and apply_reads() write the queue one at a time (QUEUE_LOCK). The Analyst batch
   card's counts are refreshed from the queue on every queue write (source_video_fit.refresh_card).
7. v209 (task_v209, Vincent 2026-10-27 20:43 ICT "lets solve the bottlekneck"): (a) operator-added UNSCORED cluster
   Reels join the queue (origin operator_added, priority 100), so source_video_fit downloads them on the burner and puts
   them on the Analyst card; their Grok read decides in their library cluster (pass -> accepted + scores written onto the
   library row; reject / reroute -> library add flagged as in v205). (b) dual credit: a Reel in another cluster whose full
   Grok read scores a Production cluster >= cluster_fit_min with US >= us_fit_min (noicp-1202: no ICP / positioning) also counts as that
   cluster's source and stays in its own cluster. (c) a source feeds up to max_uses (4) ECs: use_count = distinct EC
   cards / lineage rows naming it, uses_remaining = max_uses - use_count; usable = uses left (was: on no EC card).
8. vert-labels-1201 (Vincent Dec 1 2026, "ok fix that"; R-VERTICAL "the machine assigns Reels to one"): in verticals mode
   (state/upstream.json switch verticals) the label reader's vertical (core/verticals.assign: format + desire) replaces the Analyst's
   cluster fit everywhere above: the pass / reroute / reject (_decide), dual credit and the re-check hold. Open ground or no format
   = a market miss; no label yet = it waits. Library adds and person picks keep the vertical they were added to. The Analyst's read
   still decides the language (English or no speech). noicp-1202: its ICP / positioning are labels kept on the row, never a gate.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
_T_START = time.monotonic()   # ap1128 C: the run budget counts from the module load (imports are slow under load)
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import c2_candidates as CC  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "state" / "production_sources.json"
STATUS = ROOT / "state" / "source_supply.json"
QUEUE = ROOT / "state" / "source_filter_queue.json"
SUPERSEDE_LOG = ROOT / "state" / "source_supersede.log"   # v205: one line per superseding reject / reroute flip
UNAVAILABLE_MARK = "unavailable to the burner"   # source_fetch's last_error for Instagram HTTP 400 (deleted / private)
QUEUE_LOCK = ROOT / "state" / ".source_filter_queue.lock"   # v207: run() and apply_reads() write the queue one at a time
VERDICT_SINCE = "2026-10-27T05:14:00Z"   # v207: reads judged after the last queue write before v207 get stamped + logged once
FLAG_BUCKETS = {"rejected", "rerouted"}   # v205: cluster-library adds flagged by a superseding read (never usable)
BRAND_FITS = {"native fit", "transferable fit"}   # v201: no longer required for usable
_TAG = re.compile(r"source_for\s*:\s*([A-Za-z0-9,\s-]+)", re.I)
DEFAULTS = {"low_supply_threshold": 14, "us_fit_min": 60, "cluster_fit_min": 60, "similar_max": 3, "spacing_min": 6, "lead_min": 3,
            "bump_after_min": 120, "max_uses": 4}   # v209: one source feeds up to 4 ECs
# sourcing2-1202 E12 (R-SOURCE-US, Dec 2): talking-head sources (C5) have no bar of their own: every vertical's sources pass on English
# or no speech (cluster_bank.source_us_ok); an old read without the language part keeps us_fit_min (60). Was {"C5": 60} (the same
# number as the default since Nov 9: no behaviour change). Readers use .get() / .items(), so an empty map changes nothing for them.
US_MIN_BY_CLUSTER: dict = {}
SCAN_DEFAULTS = {"reel_count": 50, "spacing_min": 6, "lead_min": 3}   # v185: read 50 grid Reels (was 15)
MAX_SOURCE_S = 30.0   # sourcing-fix-1107: the video models take at most 30 s; longer sources blocked jobs c4 + c5 (Nov 7)
DURATIONS = ROOT / "state" / "source_durations.json"   # sourcing-fix-1107: code -> seconds (fetch manifest / ffprobe), cached
TOO_LONG = ROOT / "state" / "source_too_long.json"     # sourcing-fix-1107: library sources marked "too long" (never usable)
VERT_RULE = ("vert-labels-1201 (Vincent Dec 1 2026, 'ok fix that'): one scraped pool for every vertical. The label reader puts each Reel"
             " in its vertical (format + desire, R-VERTICAL); the Grok Analyst watches each Reel once for the language (English or no"
             " speech); ICP and positioning are labels only (noicp-1202, Vincent Dec 2). Pass = a vertical from the labels (rerouted there)"
             " + language -> recommended; open ground or no format = a market miss. The Analyst's cluster_fit numbers are notes. Reels posted > 90 days ago expire. This queue never"
             " makes a Reel usable: an add to the vertical's library does (Add all passed, R-SOURCES-OWNER).")
RECHECK_WHY = ("accepted on an old partial / missing Analyst read that misses the source bars (US or cluster fit): not usable"
               " until one full read (sourcing-fix-1107)")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(v):
    try:
        return datetime.strptime(str(v)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _write(path: Path, data: dict) -> None:
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def h(x) -> str:
    return "@" + str(x or "").strip().lstrip("@").lower()


def config() -> dict:
    import re as _re   # cc-not-reel-1111: a carousel cluster is never a Reel source cluster, whatever the file says
    return {k: v for k, v in (CC._read(CONFIG, {}).get("clusters") or {}).items() if not _re.fullmatch(r"CC\d+", str(k).upper())}


def with_feeders(every: list) -> list:
    """supply-refill-1116 (Vincent "Ok" to Q1, Nov 16): add the founding creators of the next 3 short Stage A clusters
    (core/supply_refill.feeders, already on our watchlist) to the recurring scrape list. Unreadable = list unchanged."""
    try:
        try:
            import supply_refill as _SR
        except ImportError:
            from core import supply_refill as _SR
        return list(every) + [x for x in ("@" + f for f in _SR.feeders()) if x not in every]
    except Exception:  # noqa: BLE001
        return list(every)


def assigned(cluster: str, cfg: dict, workspace: dict) -> list[str]:
    out = [h(x) for x in (cfg.get("handles") or [])]
    rows = workspace.get("creators") or {}
    import vertical_id as _VID
    want = _VID.norm_id(cluster) or str(cluster or "").strip().upper()
    for r in (rows.values() if isinstance(rows, dict) else rows):
        if want in _VID.parse_source_for(str(r.get("notes") or "")) and h(r.get("handle")) not in out:
            out.append(h(r.get("handle")))
    return out


SOURCING = ROOT / "state" / "sourcing.json"   # R-PERSON-PICK: who sent what from the Sourcing page
PICK_PEOPLE = ("Vincent", "Elle")


def person_picks() -> dict:
    """R-PERSON-PICK (Vincent 2026-11-08): code -> {cluster, by, at}, from the last send by Vincent or Elle that names a cluster. Bot sends and Stage A sends are not picks."""
    out = {}
    for code, rows in ((CC._read(SOURCING, {}) or {}).get("sends") or {}).items():
        for e in reversed(rows or []):
            if isinstance(e, dict) and e.get("by") in PICK_PEOPLE and e.get("mode") != "stage_a" and e.get("cluster") and not e.get("dry"):
                out[code] = {"cluster": str(e["cluster"]).upper(), "by": e["by"], "at": e.get("at")}
                break
    return out


def hand_removed(r: dict | None) -> bool:
    """Flagged by a person (the Bank's Remove), not by an Analyst read: a pick never undoes that."""
    return flagged(r) and not str((r or {}).get("flagged_by") or "").startswith("source_supply")


def flagged(r: dict | None) -> bool:
    """v205: a library add flagged rejected / rerouted by a superseding Analyst read (or by hand) is not a source.
    flag_cluster pins the flag to the cluster it was flagged in, so a later Strategist re-add elsewhere counts."""
    if not r or str(r.get("selection_bucket") or "").lower() not in FLAG_BUCKETS:
        return False
    fc = str(r.get("flag_cluster") or "").upper()
    return not fc or fc == str(r.get("normalized_cluster_id") or "").upper()


def unscored_add(r: dict | None) -> bool:
    """v209: an operator-added cluster Reel nobody has read yet (marketing_cluster_reel_add with no scores:
    performance_tag UNSCORED). It joins the filter queue for the Grok Analyst instead of counting as accepted."""
    return (bool(r) and str(r.get("selection_bucket") or "").lower() == "operator-added"
            and str(r.get("performance_tag") or "").upper() == "UNSCORED" and not flagged(r))


def ec_texts(episodes: dict, lineage: dict) -> list[tuple[str, str]]:
    """v209: (EC id, text) for every EC card and every published-Reel lineage row (the same text the old
    'used' check searched)."""
    cards = (episodes or {}).get("cards") or []
    recs = (lineage or {}).get("records") or []
    out = [(str(c.get("id") or i), json.dumps(c)) for i, c in enumerate(cards.values() if isinstance(cards, dict) else cards)
           if isinstance(c, dict)]
    out += [(str(r.get("execution_concept_id") or f"lineage:{k}"), json.dumps(r))
            for k, r in (recs.items() if isinstance(recs, dict) else enumerate(recs)) if isinstance(r, dict)]
    return out


def uses_of(code: str, texts: list[tuple[str, str]]) -> list[str]:
    """v209: the distinct ECs that use a source Reel (its shortcode is on the EC card or its Reel's lineage)."""
    return sorted({ec for ec, t in texts if code in t})


FETCH_MANIFEST = Path("/var/lib/reel-sources/manifest.json")   # source_fetch's download record
_DEAD = {"t": 0.0, "v": frozenset()}


def dead_codes() -> frozenset:
    """[PC Claude 2026-11-07 re-audit] Shortcodes the burner gave up on: no file, 3+ tries, last error "unavailable to
    the burner" (deleted / private / restricted post). Never usable: C5 kept handing the Producer ig:DcgTl7PTSpE as a
    usable source although nobody can download it. Cached 60 s; an unreadable manifest keeps the last answer."""
    if time.time() - _DEAD["t"] < 60:
        return _DEAD["v"]
    out = set()
    try:
        m = json.loads(FETCH_MANIFEST.read_text(encoding="utf-8"))
        items = m.get("items", m) if isinstance(m, dict) else {}
        for k, v in (items.items() if isinstance(items, dict) else []):
            if (isinstance(v, dict) and not v.get("path") and int(v.get("attempts") or 0) >= 3
                    and UNAVAILABLE_MARK in str(v.get("last_error") or "")):
                out.add(str(k).split(":")[-1])
    except Exception:  # noqa: BLE001
        return _DEAD["v"]
    _DEAD.update(t=time.time(), v=frozenset(out))
    return _DEAD["v"]


def _media_on_disk(code: str) -> bool:
    try:
        import reel_observation as RO
        return bool(RO.find_media("ig:" + code))
    except Exception:  # noqa: BLE001
        return False


def dual_credit(cluster: str, lib: list[dict], vfits: dict, cfg: dict) -> list[dict]:
    """v209 (task_v209, Vincent 2026-10-27 20:43 ICT "lets solve the bottlekneck"): a library Reel saved in ANOTHER
    cluster whose full Grok read scores this cluster >= cluster_fit_min and passes US (noicp-1202: ICP / positioning are labels)
    also counts as this cluster's source. It stays in its own cluster (never moved: protects that cluster's Tests).
    vert-labels-1201: in verticals mode its labels put it in this vertical instead of the fit (_in_vertical)."""
    import source_video_fit as SVF
    us_min, fit_min = int(cfg["us_fit_min"]), int(cfg["cluster_fit_min"])
    out = []
    for r in lib:
        home = str(r.get("normalized_cluster_id") or "").upper()
        if home == cluster or flagged(r):
            continue
        c = CC.code(r.get("url")) or str(r.get("content_id") or "").split(":")[-1]
        vf = vfits.get(c)
        if not (SVF.is_grok(vf) and vf.get("complete")):
            continue
        fit, us = (vf.get("fits") or {}).get(cluster), (vf.get("us") or {}).get("score")
        import cluster_bank as CB
        if _in_vertical(c, cluster, vf.get("fits"), fit_min) and CB.source_us_ok(vf.get("us"), media=vf.get("media")):   # vert-labels-1201, lang-1201, noicp-1202
            out.append({**r, "us_fit_score": max(int(r.get("us_fit_score") or 0), int(us or 0)), "dual_credit_from": home,
                        "dual_credit_fit": fit, "dual_credit_read": vf.get("analysis_id")})
    return out


def _resolver():
    """Merged id -> survivor, once per call (no file read per row). Identity until R-BANK-GATE is live."""
    try:
        import cluster_bank as CB
        if CB.bank_on():
            import source_video_fit as SVF
            return CB._resolver(SVF.cluster_state())
    except Exception:  # noqa: BLE001
        pass
    return lambda c: c


_US_READS: dict = {}


def _analyst_rec(code: str):
    """lang-1201: the Analyst's read of this source (its "us" and "media" blocks), or None. Read once a minute at most."""
    hit = _US_READS.get("t")
    if not hit or time.time() - hit > 60:
        import source_video_fit as SVF
        _US_READS.clear()
        _US_READS.update(recs=SVF.load().get("records") or {}, t=time.time())
    r = (_US_READS.get("recs") or {}).get(code)
    return r if isinstance(r, dict) and (isinstance(r.get("us"), dict) or isinstance(r.get("media"), dict)) else None


_LV: dict = {}


def _lv_map() -> dict | None:
    """vert-labels-1201 (Vincent Dec 1 2026, "ok fix that"; R-VERTICAL "the machine assigns Reels to one"): in verticals mode
    {"vl": the closed list's ids, "codes": {code: the vertical the label reader puts it in (core/verticals.assign: format + desire),
    "open:<format|desire>", "unsorted", or None while its label has no format yet}}. None = verticals mode off (the Analyst's cluster
    fit decides, as before). In verticals mode labels that cannot be sorted = no codes (every Reel waits; said on stderr), never the
    old fit. Worked out once a minute at most (a new test hook in core/verticals starts over)."""
    import verticals as VT
    key = (id(VT.MODE_HOOK), id(VT.LABELS_HOOK))
    hit = _LV.get("t")
    if hit is None or time.time() - hit > 60 or _LV.get("key") != key:
        m = None
        try:
            on = VT.mode() == "verticals"
        except Exception:  # noqa: BLE001 - the mode unreadable = off (verticals.mode's own rule)
            on = False
        if on:
            try:
                vl = VT.verticals()
                m = {"vl": {str(k).upper() for k in vl},
                     "codes": {str(c): (VT.assign(lab, str(c), vl) if lab.get("format") or lab.get("lv") == 4 else None)
                               for c, lab in (VT.labels() or {}).items() if isinstance(lab, dict)}}
            except Exception as exc:  # noqa: BLE001
                m = {"vl": {str(k).upper() for k in VT.MAIN}, "codes": {}}
                print(f"source_supply: labels not sorted ({type(exc).__name__}: {str(exc)[:120]}): every Reel waits for its vertical",
                      file=sys.stderr)
        _LV.clear()
        _LV.update(t=time.time(), m=m, key=key)
    return _LV.get("m")


def _label_vertical(code: str, m: dict) -> str | None:
    """vert-labels-1201: the labels' vertical of one Reel from _lv_map() (None = no label with a format yet)."""
    return (m.get("codes") or {}).get(str(code))


def _in_vertical(code: str, cluster: str, fits: dict | None, fit_min: int) -> bool:
    """vert-labels-1201: does this source count for `cluster`? Verticals mode: its labels put it there; off: the Analyst's fit."""
    m = _lv_map()
    if m is not None:
        res = _resolver()
        lv = _label_vertical(code, m)
        return bool(lv) and str(res(str(lv).upper())).upper() == str(res(str(cluster or "").upper())).upper()
    f = (fits or {}).get(cluster)
    return f is not None and f >= fit_min


def _creator_of_url(url) -> str | None:
    m = re.search(r"instagram\.com/([A-Za-z0-9_.]+)/reels?/", str(url or ""))
    return m.group(1).lower() if m else None


def _source_ok(code: str, row_score, us_min: int) -> bool:
    """lang-1201: English or no speech on the Analyst's read (cluster_bank.source_us_ok); no read = the library score vs us_min."""
    rec = _analyst_rec(code)
    if rec is not None:
        import cluster_bank as CB
        return CB.source_us_ok(rec.get("us"), media=rec.get("media"))
    return (row_score or 0) >= us_min


US_TIER_BAR = 30.0   # sourcing2-1202 H17-fix: the Stage A US bar (Dec 1): a creator whose Reels gave us this much US leads her vertical
_CUS = None          # creator_us of this run (one read per process)


def _creator_us() -> dict:
    """H17-fix: {creator: US share %} measured on our own posted Reels (core/source_yield.creator_us: 3+ Reels with a US read).
    A failed read is an empty map: the pick keeps its old order, never stops."""
    global _CUS
    if _CUS is None:
        try:
            import source_yield as SY
            _CUS = {k: v["usr_pct"] for k, v in SY.creator_us().items()}
        except Exception:  # noqa: BLE001 - the yield join is a hint for the order, never a gate
            _CUS = {}
    return _CUS


def _us_tier(creator, cus: dict) -> int:
    v = cus.get(str(creator or "").lstrip("@").lower())
    return 1 if v is None else (0 if v >= US_TIER_BAR else 2)


def supply(cluster: str, lib: list[dict], used_text: str, us_min: int, texts: list[tuple[str, str]] | None = None,
           dual: list[dict] | None = None, max_uses: int = DEFAULTS["max_uses"], holds: dict | None = None,
           creator_us: dict | None = None) -> dict:
    """Usable = the cluster's library sources (+ v209 dual-credit ones) with US >= us_min and uses left. v209: a
    source may feed up to max_uses ECs; uses_remaining = max_uses - use_count (distinct ECs naming it). Without
    `texts` the old check is kept (on any EC card = used up)."""
    ok, used, weak, uses, dual_ids = [], [], [], {}, []
    who: dict = {}    # H17-fix: code -> creator
    held: dict = {}   # sourcing-fix-1107
    picks = person_picks()
    _res = _resolver()   # upbank-1125 Task 2.4 (audit 9): library rows filed under a merged id count for the survivor (bank rule on)
    for r in [x for x in lib if _res(str(x.get("normalized_cluster_id") or "").upper()) == cluster] + list(dual or []):
        if flagged(r):
            continue
        c = CC.code(r.get("url")) or str(r.get("content_id") or "").split(":")[-1]
        if not c or c in uses:
            continue
        who.setdefault(c, str(r.get("creator") or "").lstrip("@").lower() or _creator_of_url(r.get("url")))
        if c in dead_codes() and not _media_on_disk(c):   # [PC Claude 2026-11-07] deleted / private: nobody can download it
            continue
        if holds and c in holds:   # sourcing-fix-1107: over 30 s (video-model limit) or waiting for its re-check read
            held.setdefault(holds[c]["kind"], []).append(c)
            continue
        ecs = uses_of(c, texts) if texts is not None else ([used_text] if c in used_text else [])
        left = max(0, max_uses - len(ecs)) if texts is not None else (0 if ecs else max_uses)
        if r.get("dual_credit_from"):
            dual_ids.append(c)
        if ecs or r.get("dual_credit_from"):
            uses[c] = {"use_count": len(ecs), "uses_remaining": left, "ec_ids": ecs[:8] if texts is not None else [],
                       **({"dual_credit_from": r["dual_credit_from"], "fit": r.get("dual_credit_fit"),
                           "read": r.get("dual_credit_read")} if r.get("dual_credit_from") else {})}
        if not left:
            used.append(c)
        elif _source_ok(c, r.get("us_fit_score"), us_min) or c in picks:   # lang-1201   # v201: no brand-fit (She is NOT) requirement; R-PERSON-PICK: a person's pick skips the US bar
            ok.append(c)
        else:
            weak.append(c)
    cus = _creator_us() if creator_us is None else creator_us
    # R-PERSON-PICK: a person's picks head the list; H17-fix: then creators measured at 30%+ US, then not measured, then measured
    # under 30% (stable: inside each tier the old order stays)
    ok.sort(key=lambda c: (c not in picks, _us_tier(who.get(c), cus)))
    return {"usable": len(ok), "usable_ids": ok, "picks": [c for c in ok if c in picks], "used": len(used), "low_us": len(weak), "max_uses": max_uses,
            "in_use": sum(1 for c in ok if (uses.get(c) or {}).get("use_count")), "dual_credit": len(dual_ids),
            "dual_credit_ids": dual_ids, "uses": uses, "too_long": len(held.get("too_long") or []),
            "too_long_ids": held.get("too_long") or [], "recheck_ids": held.get("recheck") or []}


def vertical_supply(vid: str, rows: list[dict], texts: list[tuple[str, str]] | None, holds: dict | None = None,
                    max_uses: int = DEFAULTS["max_uses"], dead: frozenset | None = None, on_disk=None,
                    creator_us: dict | None = None) -> dict:
    """launch1202 (H01): the supply row of an approved vertical that has no library rows of its own (V-1 and up): its usable sources
    are the bank's (cluster_bank.sources: the label reader put it there, English or no speech, 30 s or shorter, not dead; one definition,
    R-SOURCE-US), with the same use counts, holds and dead check as supply(). Same keys as supply(), so Making reads it as any row."""
    dead = dead if dead is not None else dead_codes()
    on_disk = on_disk or _media_on_disk
    picks = person_picks()
    ok, used, uses, held = [], [], {}, {}
    for r in sorted(rows or [], key=lambda x: -(x.get("posted") or 0)):
        c = r.get("code")
        if not c or c in uses or c in ok or c in used or not r.get("bars"):
            continue
        if c in dead and not on_disk(c):
            continue
        if holds and c in holds:
            held.setdefault(holds[c]["kind"], []).append(c)
            continue
        ecs = uses_of(c, texts) if texts is not None else []
        left = max(0, max_uses - len(ecs))
        if ecs:
            uses[c] = {"use_count": len(ecs), "uses_remaining": left, "ec_ids": ecs[:8]}
        (ok if left else used).append(c)
    cus = _creator_us() if creator_us is None else creator_us   # H17-fix: same order as supply()
    who = {r.get("code"): r.get("creator") for r in rows or []}
    ok.sort(key=lambda c: (c not in picks, _us_tier(who.get(c), cus)))
    return {"usable": len(ok), "usable_ids": ok, "picks": [c for c in ok if c in picks], "used": len(used), "low_us": 0,
            "max_uses": max_uses, "in_use": sum(1 for c in ok if (uses.get(c) or {}).get("use_count")), "dual_credit": 0,
            "dual_credit_ids": [], "uses": uses, "too_long": len(held.get("too_long") or []), "too_long_ids": held.get("too_long") or [],
            "recheck_ids": held.get("recheck") or [], "from": "cluster_bank.sources (labels; launch1202)"}


def _new_vertical_rows(plans: dict, texts, holds) -> dict:
    """launch1202 (H01): {vid: supply row} for approved verticals the cluster loop does not cover (verticals mode only)."""
    import verticals as _VT
    if _VT.mode() != "verticals":
        return {}
    new = [v for v in sorted(_VT.verticals()) if v not in plans]
    if not new:
        return {}
    import cluster_bank as _CB
    inp = {**_CB._live_inputs(), "supply": {}}   # never this file's own last answer (a source that left the vertical drops out)
    return {v: vertical_supply(v, _CB.sources(v, inp), texts, holds, dead=inp.get("dead")) for v in new}


def similar(cluster: str, lib: list[dict], exclude: list[str], limit: int) -> list[str]:
    pri = CC.creator_priors(lib, cluster)
    hits = {}
    for r in lib:
        if str(r.get("normalized_cluster_id") or "").upper() == cluster:
            hits[h(r.get("creator"))] = hits.get(h(r.get("creator")), 0) + 1
    ranked = sorted((c for c in hits if c not in exclude and c != "@"), key=lambda c: (-hits[c], -pri.get(c, 0)))
    return ranked[:max(0, limit)]


def _taken(workspace_rows: dict, now: datetime) -> list[datetime]:
    return sorted(_parse(r.get("scheduled_for")) for r in workspace_rows.values()
                  if r.get("schedule_mode") == "scheduled" and _parse(r.get("scheduled_for"))
                  and _parse(r.get("scheduled_for")) > now)


def _slot(t: datetime, taken: list[datetime], spacing: int) -> datetime:
    """First time >= t at least `spacing` minutes from every scan already scheduled (one scan at a time pacing)."""
    gap = timedelta(minutes=spacing)
    moved = True
    while moved:
        moved = False
        for x in taken:
            if abs(t - x) < gap:
                t, moved = x + gap, True
    return t


def plan_scrapes(handles: list[str], workspace_rows: dict, now: datetime, spacing: int, lead: int,
                 bump_after_min: int | None = None) -> list[dict]:
    """Low-supply plan (pure: no write). New/unscheduled handles get the next free slots after the scans already
    scheduled; with bump_after_min, a handle scheduled later than that is pulled forward (priority bump)."""
    import research_workspace as RW
    taken = _taken(workspace_rows, now)
    t = max([now + timedelta(minutes=lead)] + [f + timedelta(minutes=spacing) for f in taken])
    out = []
    for hd in handles:
        row = workspace_rows.get(hd.lstrip("@"))
        if row:
            st = RW._status(row, now)
            if st.get("status") in ("queued", "running"):
                out.append({"handle": hd, "action": "skip", "why": "scrape already " + st["status"]}); continue
            if st.get("cooldown_remaining_days"):
                out.append({"handle": hd, "action": "skip", "why": "cooldown until " + str(st.get("next_allowed_at"))}); continue
            sf = _parse(st.get("scheduled_for")) if st.get("schedule_mode") == "scheduled" else None
            if sf and (bump_after_min is None or sf <= now + timedelta(minutes=bump_after_min)):
                out.append({"handle": hd, "action": "skip", "why": "already scheduled " + st["scheduled_for"]}); continue
            if sf:   # priority bump: earliest free slot from now
                at = _slot(now + timedelta(minutes=lead), [x for x in taken if x != sf], spacing)
                taken.append(at)
                out.append({"handle": hd, "action": "bump", "at": _iso(at), "was": st["scheduled_for"]}); continue
        out.append({"handle": hd, "action": "schedule" if row else "stage_and_schedule", "at": _iso(t)})
        taken.append(t)
        t += timedelta(minutes=spacing)
    return out


def plan_recurring(handles: list[str], workspace_rows: dict, now: datetime, spacing: int, lead: int,
                   reel_count: int) -> list[dict]:
    """v185 continuous schedule (pure): every assigned handle (all Production clusters) and every creator marked
    recurring stays scheduled at its cooldown end, 6 min from any other scan; failed scans wait 6 h; a login wall
    stops the handle (a person must look)."""
    import research_workspace as RW
    taken = _taken(workspace_rows, now)
    keys = [x.lstrip("@") for x in handles]   # sourcing-fix-1107: only working clusters' handles; other recurring creators are paused (gate_pauses)
    out, seen = [], set()
    for k in keys:
        if k in seen:
            continue
        seen.add(k)
        row = workspace_rows.get(k)
        if not row:
            at = _slot(now + timedelta(minutes=lead), taken, spacing); taken.append(at)
            out.append({"handle": "@" + k, "action": "stage_and_schedule", "at": _iso(at), "recurring": True}); continue
        st = RW._status(row, now)
        fix = {}
        if not row.get("recurring"):
            fix["recurring"] = True
        if int(row.get("reel_count") or 0) < reel_count:
            fix["reel_count"] = reel_count
        sf = _parse(st.get("scheduled_for")) if st.get("schedule_mode") == "scheduled" else None
        if st.get("status") == "login_required":
            out.append({"handle": "@" + k, "action": "skip", "why": "login wall on the last scan: needs a person"}); continue
        if st.get("status") in ("queued", "running"):
            pass
        elif st.get("status") == "error" and sf and sf <= now:
            at = _slot(now + timedelta(hours=6), taken, spacing); taken.append(at)
            fix["scheduled_for"] = _iso(at)
        elif not sf:
            base = _parse(st.get("next_allowed_at")) or now
            at = _slot(max(base, now + timedelta(minutes=lead)), taken, spacing); taken.append(at)
            fix.update(schedule_mode="scheduled", scheduled_for=_iso(at))
        elif any(abs(sf - x) < timedelta(minutes=spacing) for x in taken if x != sf):
            others = [x for x in taken if x != sf]
            at = _slot(sf, others, spacing)
            if at != sf:
                taken.remove(sf); taken.append(at); fix["scheduled_for"] = _iso(at)
        if fix:
            out.append({"handle": "@" + k, "action": "update", "patch": fix})
    return out


def gate_pauses(ws_rows: dict, alloc: dict, live: bool) -> list[dict]:
    """sourcing-fix-1107 (R-SOURCE-RESULTS, Vincent 2026-11-07 "Yes, fix all"): a watchlist creator outside the working clusters
    stops being re-scraped automatically. Its schedule goes to manual (notes, history and Reels kept); it is back on the recurring
    schedule as soon as Vincent or Elle assign it to a Production / in-test cluster (plan_recurring). Logged in
    state/source_rescrape_gate.log."""
    import source_allocation as SA
    if not (alloc or {}).get("clusters"):
        return []
    amap, adds = SA.assigned_map(), SA.person_adds()
    out = []
    for k, r in sorted((ws_rows or {}).items()):
        if not isinstance(r, dict) or r.get("status") in ("queued", "running"):
            continue
        if not (r.get("recurring") or r.get("schedule_mode") == "scheduled"):
            continue
        ok, why = SA.rescrape_gate(k, r, alloc, amap, adds)
        if ok:
            continue
        p = {"handle": "@" + k, "was_scheduled_for": r.get("scheduled_for"), "recurring": bool(r.get("recurring")), "why": why}
        if live:
            import research_workspace as RW
            try:
                RW.update_creator("@" + k, {"schedule_mode": "manual", "scheduled_for": None, "recurring": False})
                SA.gate_log(k, r, why, "source_supply")
                p["paused"] = True
            except Exception as exc:  # noqa: BLE001
                p["error"] = str(exc)[:160]
        out.append(p)
    return out


def _manifest_durations() -> dict:
    try:
        m = json.loads(FETCH_MANIFEST.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    src = m.get("items") if isinstance(m, dict) and isinstance(m.get("items"), dict) else m
    out = {}
    for k, v in (src.items() if isinstance(src, dict) else []):
        if isinstance(v, dict) and v.get("duration_s"):
            mm = re.search(r"/(?:reel|reels|p)/([A-Za-z0-9_-]{5,40})", str(v.get("url") or k or ""))
            if mm:
                try:
                    out[mm.group(1)] = float(v["duration_s"])
                except (TypeError, ValueError):
                    pass
    return out


def _probe(code: str):
    try:
        import reel_observation as RO
        p = RO.find_media("ig:" + code)
    except Exception:  # noqa: BLE001
        p = None
    if not p:
        return None
    try:
        import subprocess
        o = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(p)],
                           capture_output=True, text=True, timeout=20).stdout.strip()
        return round(float(o), 2) if o else None
    except Exception:  # noqa: BLE001
        return None


def durations(codes: list[str], live: bool = True, probe_max: int = 40) -> dict:
    """sourcing-fix-1107: code -> seconds or None. The fetch manifest's duration_s first, else ffprobe of the Reel on disk (cached
    in state/source_durations.json; a miss is retried after a day). probe_max caps ffprobe calls per run."""
    man = _manifest_durations()
    have = dict((CC._read(DURATIONS, {}) or {}).get("codes") or {})
    out, probed, changed = {}, 0, False
    for c in codes:
        if not c or c in out:
            continue
        if c in man:
            out[c] = man[c]
            continue
        hc = have.get(c) or {}
        if hc.get("s") is not None:
            out[c] = float(hc["s"])
            continue
        if (hc and time.time() - float(hc.get("t") or 0) < 86400) or probed >= probe_max:
            out[c] = None
            continue
        probed += 1
        out[c] = _probe(c)
        have[c] = {"s": out[c], "t": int(time.time())}
        changed = True
    if live and changed:
        _write(DURATIONS, {"updated_at": _iso(_now()), "limit_s": MAX_SOURCE_S, "codes": have})
    return out


def _misses_bars(r: dict, vf: dict | None) -> bool:
    """An accepted queue row whose Analyst read is missing or partial (no full v201 read) and misses the source bars."""
    import source_video_fit as SVF
    if SVF.is_grok(vf) and vf.get("complete"):
        return False
    if not SVF.is_grok(vf):
        return True
    cl = str(r.get("cluster") or "").upper()
    fit, us = (vf.get("fits") or {}).get(cl), (vf.get("us") or {}).get("score")
    import cluster_bank as CB
    if _lv_map() is not None:   # vert-labels-1201: an accepted Reel's vertical is its library add; the read gates only the language
        return not CB.source_us_ok(vf.get("us"), media=vf.get("media"))
    return fit is None or fit < DEFAULTS["cluster_fit_min"] or not CB.source_us_ok(vf.get("us"), media=vf.get("media"))   # lang-1201


def _recheck(r: dict, vf: dict | None) -> str | None:
    """'hold' (waits for its re-check read), 'clear' (a full read newer than the re-check arrived) or None."""
    import source_video_fit as SVF
    if r.get("status") != "accepted":
        return None
    rc = r.get("recheck")
    if rc:
        newer = SVF.is_grok(vf) and vf.get("complete") and str(vf.get("judged_at") or "") > str(rc.get("at") or "")
        return "clear" if newer else "hold"
    return "hold" if (not r.get("recheck_done") and _misses_bars(r, vf)) else None


def source_holds(prev_items: list[dict], durs: dict, vfits: dict, lib: list[dict], live: bool, now: datetime) -> dict:
    """sourcing-fix-1107: code -> {kind, ...} for library sources that must not count as usable: longer than MAX_SOURCE_S
    ('too long', registered in state/source_too_long.json) or an accepted Reel waiting for its re-check read."""
    out = {}
    import cluster_bank as CB
    unknown_blocks = CB.unknown_length_blocks()   # AUDIT_ENG fix 4 (setting unknown_length_not_usable, off = as before)
    for c, s in durs.items():
        if s is not None and s > MAX_SOURCE_S:
            out[c] = {"kind": "too_long", "duration_s": s}
        elif s is None and unknown_blocks:
            out[c] = {"kind": "length_unknown"}   # not usable for making until durations() measures it
    for r in prev_items or []:
        code = str(r.get("content_id") or "").split(":")[-1] if isinstance(r, dict) else ""
        if code and code not in out and _recheck(r, vfits.get(code)) == "hold":
            out[code] = {"kind": "recheck"}
    if live:
        reg = CC._read(TOO_LONG, {}) or {}
        codes = dict(reg.get("codes") or {})
        lib_cl = {(CC.code(x.get("url")) or str(x.get("content_id") or "").split(":")[-1]): str(x.get("normalized_cluster_id") or "").upper()
                  for x in lib}
        new = False
        for c, hd in out.items():
            if hd["kind"] == "too_long" and c in lib_cl and c not in codes:
                codes[c] = {"duration_s": hd["duration_s"], "cluster": lib_cl[c], "marked_at": _iso(now), "status": "too long",
                            "why": f"over the {MAX_SOURCE_S:g} s video-model limit: never usable as a source"}
                new = True
        if new or not reg:
            _write(TOO_LONG, {"updated_at": _iso(now), "limit_s": MAX_SOURCE_S, "codes": codes,
                              "rule": "sourcing-fix-1107 (Vincent 2026-11-07 'Yes, fix all'): sources over 30 s blocked jobs c4 / c5"})
    return out


def mark_rows(items: list[dict], durs: dict, vfits: dict, now: datetime) -> int:
    """sourcing-fix-1107: queue rows over 30 s get too_long (accepted ones are not usable; pending ones are read last); accepted
    rows on an old partial read that misses the bars get recheck (not usable, back on the Analyst card) until a full read newer
    than the re-check arrives. Returns the number of rows changed."""
    n = 0
    for r in items:
        code = str(r.get("content_id") or "").split(":")[-1]
        before = json.dumps([r.get("usable"), r.get("too_long"), r.get("recheck")], default=str)
        was_held = bool(r.get("too_long") or r.get("recheck"))
        s = durs.get(code)
        if s is not None and s > MAX_SOURCE_S:
            r["too_long"] = {"duration_s": s, "limit_s": MAX_SOURCE_S, "status": "too long",
                             "why": f"{s:.0f} s is over the {MAX_SOURCE_S:g} s video-model limit (blocked jobs c4 / c5, Nov 7)"}
        elif s is not None:
            r.pop("too_long", None)
        rc = _recheck(r, vfits.get(code))
        if rc == "hold":
            r.setdefault("recheck", {"at": _iso(now), "why": RECHECK_WHY})
        elif rc == "clear":
            vf = vfits.get(code) or {}
            r["recheck_done"] = {**r.pop("recheck"), "read": vf.get("analysis_id"), "judged_at": vf.get("judged_at")}
        if r.get("status") == "accepted":
            if r.get("too_long") or r.get("recheck"):
                r["usable"] = False
            elif was_held:
                r["usable"] = True
        if json.dumps([r.get("usable"), r.get("too_long"), r.get("recheck")], default=str) != before:
            r["queue_updated_at"] = _iso(now)
            n += 1
    return n


def _apply_recurring(plan: list[dict]) -> None:
    import research_workspace as RW
    for p in plan:
        if p["action"] == "stage_and_schedule":
            RW.stage_creators([p["handle"]], reel_count=SCAN_DEFAULTS["reel_count"], cooldown_days=3, schedule_mode="manual")
            RW.update_creator(p["handle"], {"schedule_mode": "scheduled", "scheduled_for": p["at"], "recurring": True})
        elif p["action"] == "update":
            RW.update_creator(p["handle"], p["patch"])


def _apply(plan: list[dict], cluster: str) -> None:
    import research_workspace as RW
    for p in plan:
        if p["action"] == "stage_and_schedule":   # manual first, so the workspace defaults are not switched to scheduled
            RW.stage_creators([p["handle"]], reel_count=SCAN_DEFAULTS["reel_count"], cooldown_days=3, schedule_mode="manual")
            RW.update_creator(p["handle"], {"notes": f"source_for: {cluster} (assigned handle, low-supply scrape; similar creators are proposed only since 2026-11-06)"})
        if p["action"] in ("schedule", "stage_and_schedule", "bump"):
            RW.update_creator(p["handle"], {"schedule_mode": "scheduled", "scheduled_for": p["at"], "recurring": True})


def _analyses() -> dict:
    """v186: the Analyst bot's saved video reads of filter-queue Reels (state/reel_observations.json, filter_checks)."""
    try:
        recs = (json.loads((ROOT / "state" / "reel_observations.json").read_text(encoding="utf-8")).get("records") or {}).values()
    except (OSError, ValueError):
        return {}
    out = {}
    for r in recs:
        if isinstance(r, dict) and r.get("filter_checks"):
            for code in r.get("posts") or []:
                if str(r.get("analyzed_at") or "") >= str((out.get(code) or {}).get("analyzed_at") or ""):
                    out[code] = r
    return out


def _video_fits() -> dict:
    """{shortcode: record} from core/source_video_fit.py (state/source_video_fit.json)."""
    return (CC._read(ROOT / "state" / "source_video_fit.json", {}).get("records") or {})


def _migrate(r: dict) -> None:
    """v199: rows queued before v199 carried the metadata pre-score as `fit`; it becomes `priority` (order only)."""
    if "priority" not in r:
        r["priority"] = r.get("fit")
        r["fit"] = None
        r["fit_basis"] = "not watched yet"


def _age(r: dict, now: datetime) -> float | None:
    t, _ = CC.post_time(str(r.get("content_id") or "").split(":")[-1], r.get("created_at"))
    return None if t is None else max(0.0, (now - t).total_seconds() / 86400)



# inv-1113: every Reel is market inventory. ICP / positioning are the ACTIVE model's cards (business_state: ICP-01 / POS-01 today), so
# a miss on them means "not a fit for this model now", never a dead source: it is stamped with the versions it was judged against,
# never counts against its creator (R-HANDLE-HEALTH), and goes back to the Analyst (from its saved facts) when those versions change.
MODEL_FAIL = ("ICP", "positioning", "Fails ICP", "fails ICP")


_AF = {"at": 0.0, "v": None}


def active_fit() -> dict:
    """{"icp": id, "pos": id} of the active model cards (business_state); ICP-01 / POS-01 when it cannot be read. Cached 60 s."""
    if _AF["v"] and time.time() - _AF["at"] < 60:
        return dict(_AF["v"])
    try:
        import business_state as BS
        s = BS.snapshot() or {}
        v = {"icp": str((s.get("active_icp") or {}).get("id") or "ICP-01"), "pos": str((s.get("active_position") or {}).get("id") or "POS-01")}
    except Exception:  # noqa: BLE001
        v = {"icp": "ICP-01", "pos": "POS-01"}
    _AF.update(at=time.time(), v=v)
    return dict(v)


def model_scoped(r: dict) -> bool:
    """A rejected row whose only misses are the model's ICP / positioning (kept as inventory, never a creator's fault)."""
    if r.get("fit_scope"):
        return r.get("fit_scope") == "model"
    parts = [p.strip() for p in str(r.get("rejected_reason") or "").split(";") if p.strip()]
    return bool(parts) and all(p.startswith(MODEL_FAIL) for p in parts)


def _decide(r: dict, vf: dict | None, cfg: dict, now: datetime, ids: list[str], keep: bool = False) -> None:
    """v201: the Grok Analyst's read decides (see the module docstring, point 5). Partial reads (pre-v201 Analyst
    reads that scored only some clusters, no ICP/positioning) can reject on a failed US score but never pass.
    vert-labels-1201 (point 8): in verticals mode the labels decide the vertical (reroute there; open ground = a market miss; no label
    yet = pending). keep = an accepted library Reel re-decided on a newer read keeps the vertical it was added to."""
    import source_video_fit as SVF
    us_min, fit_min = int(cfg["us_fit_min"]), int(cfg["cluster_fit_min"])
    was, was_cluster = r.get("status"), r.get("cluster")
    cur = SVF.resolve(r.get("cluster")) or r.get("cluster")
    if cur != r.get("cluster"):   # the queue cluster was merged into another one
        r.setdefault("rerouted", []).append({"at": _iso(now), "from": r.get("cluster"), "to": cur, "why": "cluster merged"})
        r["cluster"] = cur
    r.pop("unverified_analyst_read", None)
    checks = {"icp_fit": "pending", "positioning_fit": "pending", "us_rubric": "pending", "cluster_fit": "pending",
              "analyst": "pending"}
    fails = []
    if not SVF.is_grok(vf):
        wait = "awaiting the Grok Analyst's read"
        if vf and vf.get("download_error"):
            wait += " (video not downloaded yet: " + str(vf["download_error"])[:100] + ")"
        for k in ("video_fit", "us_fit", "analyst_done", "analyst_fit", "analyst_cluster_fit_note", "suggested_cluster"):
            r.pop(k, None)
        r.update(fit=None, fit_basis="not watched yet (Grok Analyst)", checks=checks, usable=False,
                 analyst_read=None, media={"video": bool(vf and not vf.get("download_error")), "frames": 0})
        checks["analyst"] = wait
        if vf and vf.get("superseded"):
            old = vf["superseded"][-1]
            r["superseded_fit"] = {"model": old.get("model"), "fits": old.get("fits"), "best_cluster": old.get("best_cluster"),
                                   "note": "v199 Codex/Claude read, superseded (comparison only)"}
        status = "pending"
    else:
        fits = {k: v for k, v in (vf.get("fits") or {}).items() if k in ids}
        best = max(fits, key=lambda k: fits[k]) if fits else None
        full = all(i in (vf.get("fits") or {}) for i in ids)
        us = (vf.get("us") or {}).get("score")
        icp, pos = vf.get("icp") or {}, vf.get("positioning") or {}
        quote = lambda c: next((f"{x.get('kind')} @{x.get('at')}: '{x.get('quote')}'" for x in vf.get("reasons") or []
                                if isinstance(x, dict) and str(x.get("cluster") or "").upper() == c), "")   # READY 1130: pattern-batch reasons are strings
        checks["analyst"] = f"Grok Analyst read {vf.get('analysis_id')} {vf.get('judged_at')}" + ("" if vf.get("complete") else " (partial)")
        _thc = str(best or cur or "").upper()
        if _thc in US_MIN_BY_CLUSTER:
            us_min = min(us_min, US_MIN_BY_CLUSTER[_thc])
        if us is not None:
            import cluster_bank as CB
            _lang = ((vf.get("us") or {}).get("parts") or {}).get("language")
            _ok = CB.source_us_ok(vf.get("us"), media=vf.get("media"))   # lang-1201: English or no speech; the cue is ours
            checks["us_rubric"] = f"{us}/100, language {_lang}/30 " + ("passed" if _ok else f"language below {CB.LANG_MIN}")
            if not _ok:
                fails.append(f"language {_lang}/30 < {CB.LANG_MIN} (not English speech)")
        for key, v in (("icp_fit", icp), ("positioning_fit", pos)):   # noicp-1202 (Vincent Dec 2): a label, never a gate
            checks[key] = ("label (not a gate): " + ("fits" if v["pass"] else "misses") + ": " + str(v.get("why") or "")[:200]
                           if isinstance(v.get("pass"), bool) else "label (not a gate): not given")
        target = r.get("cluster")
        lvm = _lv_map()
        if lvm is not None:   # vert-labels-1201: the label reader's vertical (format + desire) decides, never the cluster fit
            lv = _label_vertical(str(r.get("content_id") or "").split(":")[-1], lvm)
            if keep:
                vok, vtxt = True, f"vertical {target}: the one it was added to (library)"
            elif lv is None:
                vok, vtxt = False, "vertical: waiting for the label reader (format + desire)"
            elif str(lv).upper() in lvm["vl"] and str(lv).upper() in {str(i).upper() for i in ids}:
                lv = str(lv).upper()
                if lv != str(target or "").upper():
                    r.setdefault("rerouted", []).append({"at": _iso(now), "from": target, "to": lv,
                                                         "why": f"the labels put it in {lv} (format + desire), not {target}"})
                    r["cluster"] = target = lv
                vok, vtxt = True, f"vertical {lv} from the labels (format + desire): passed"
            elif str(lv).upper() in lvm["vl"]:   # a vertical Vincent added that is not a sourcing cluster yet: it waits, visibly
                vok, vtxt = False, f"vertical {str(lv).upper()} from the labels is not a sourcing vertical yet: it waits"
            else:
                vok = False
                vtxt = "no vertical: the labels sort it to " + ("no format" if lv == "unsorted" else "open ground " + str(lv).split(":", 1)[-1])
                fails.append(vtxt)
            fit = fits.get(target)
            checks["cluster_fit"] = vtxt + (f" (the Analyst's fit {fit}/100 is a note)" if fit is not None else "")
        else:
            tfit = fits.get(target)
            if tfit is not None and tfit >= fit_min:
                pass
            elif best is not None and fits[best] >= fit_min:
                r.setdefault("rerouted", []).append({"at": _iso(now), "from": target, "to": best, "fits": {target: tfit, best: fits[best]},
                                                     "why": f"{target} {tfit} < {fit_min}; best cluster {best} {fits[best]}"})
                r["cluster"] = target = best
                tfit = fits[best]
            elif full:
                fails.append(f"no cluster reaches {fit_min} (best {best} {fits.get(best)}" + (f": {quote(best)[:140]}" if best else "") + ")")
            fit = fits.get(target)
            checks["cluster_fit"] = (f"{fit}/100 in {target} (Grok video) " + ("passed" if fit is not None and fit >= fit_min else
                                     (f"below {fit_min}" if full else "partial read: not every cluster scored yet")))
            vok = fit is not None and fit >= fit_min
        r.update(fit=fit, fit_basis="video (Grok Analyst)", us_fit=us, analyst_done=True, analyst_read=vf.get("analysis_id"),
                 video_fit={"fit": fit, "fits": vf.get("fits"), "best_cluster": best, "judged_at": vf.get("judged_at"),
                            "model": vf.get("model"), "complete": bool(vf.get("complete")), "us": vf.get("us"),
                            "icp": icp or None, "positioning": pos or None, "what_happened": vf.get("what_happened"),
                            "reasons": [x for x in vf.get("reasons") or [] if isinstance(x, dict)
                                        and str(x.get("cluster") or "").upper() in (target, best)][:6]},   # READY 1130
                 media={"video": True, "frames": int((vf.get("media") or {}).get("frames") or 0)})
        for k in ("analyst_cluster_fit_note", "superseded_fit"):
            r.pop(k, None)
        if fails:
            status = "rejected"
        elif vf.get("complete") and vok and us is not None:   # noicp-1202: ICP / positioning never gate
            status = "recommended"
        else:
            status = "pending"
            checks["analyst"] += ": needs a full read (every cluster + US)"
    r["checks"], r["usable"] = checks, False
    r["fit_for"] = dict((vf or {}).get("fit_for") or {"icp": "ICP-01", "pos": "POS-01"}) if SVF.is_grok(vf) else None   # inv-1113
    if status == "rejected":
        if was != "rejected":
            r["rejected_at"] = _iso(now)
        _model = bool(fails) and all(f.startswith(MODEL_FAIL) for f in fails)   # inv-1113: not this model now != a bad Reel
        r.update(status="rejected", rejected_reason="; ".join(fails)[:400], fit_scope="model" if _model else "market",
                 inventory=True)
        return
    r.pop("fit_scope", None)
    if was == "rejected":
        r["reopened"] = {"at": _iso(now), "was_rejected_at": r.pop("rejected_at", None),
                         "was_reason": r.pop("rejected_reason", None), "why": "v201 re-decision (Grok Analyst rules)"}
    r["status"] = status
    if status == "recommended":
        r.setdefault("recommended_at", _iso(now))
        r.update(analyst_fit=r.get("fit"))
    else:
        r.pop("recommended_at", None)
    if was_cluster != r.get("cluster"):
        r["queue_cluster_first"] = r.get("queue_cluster_first") or was_cluster


def _supersede(r: dict, vf: dict | None, lib: dict | None, cfg: dict, now: datetime, ids: list[str], events: list) -> None:
    """v205 (task_v205): an accepted row (Reel in a cluster library) is re-decided when a NEWER Grok Analyst read
    arrives. Superseding reject -> queue row rejected, usable false, library add flagged rejected. Superseding pass in
    another cluster (reroute) -> row recommended in the new cluster (usable false until the Strategist adds it there),
    old library add flagged rerouted. A newer read that still passes in the library cluster keeps the row accepted."""
    import source_video_fit as SVF
    judged = str((vf or {}).get("judged_at") or "")
    if not SVF.is_grok(vf) or not judged or judged <= str(r.get("accepted_at") or "") or judged == r.get("supersede_checked"):
        return
    lib_cluster = str((lib or {}).get("normalized_cluster_id") or r.get("cluster") or "").upper()
    trial = json.loads(json.dumps(r))
    trial.update(status="recommended", cluster=lib_cluster)
    _decide(trial, vf, cfg, now, ids, keep=True)   # vert-labels-1201: a library Reel keeps its vertical; the read gates the rest
    kind = ("reject" if trial["status"] == "rejected" else
            "reroute" if trial["status"] == "recommended" and trial.get("cluster") != lib_cluster else None)
    if not kind:
        r["supersede_checked"] = judged
        return
    trial.update(superseded_accept={"at": _iso(now), "kind": kind, "accepted_at": r.get("accepted_at"),
                                    "library_cluster": lib_cluster, "queue_cluster": r.get("cluster"),
                                    "read": vf.get("analysis_id"), "judged_at": judged},
                 usable=False, queue_updated_at=_iso(now), supersede_checked=judged)
    trial.pop("accepted_at", None)
    r.clear()
    r.update(trial)
    events.append({"kind": kind, "content_id": r["content_id"], "from": lib_cluster, "to": r.get("cluster"),
                   "status": r["status"], "read": vf.get("analysis_id"), "judged_at": judged,
                   "why": (r.get("rejected_reason") if kind == "reject" else (r.get("rerouted") or [{}])[-1].get("why")) or "",
                   "lib": lib})


def _flag_library(events: list, now: datetime) -> list[str]:
    """v205: flag (never delete) the cluster-library add of every superseded Reel and append one audit line each."""
    import cluster_intelligence as CI
    lines = []
    for e in events:
        lib, flag = e.get("lib"), ("rejected" if e["kind"] == "reject" else "rerouted")
        done = "library add not found"
        if lib and e["kind"] == "pick":   # R-PERSON-PICK: back in its cluster if an old read flagged it; the read's "what happens" goes on the row
            try:
                CI.update_reel(e["content_id"], {
                    "normalized_cluster_id": e["from"], "selection_bucket": "operator-added", "flag_cluster": None, "fit_grade": "Person pick",
                    "performance_tag": f"Person pick ({e.get('by')}): {e['from']}", "performance_limit": "A person's pick: the Analyst reads it for its Reel DNA, never pass or fail (R-PERSON-PICK).",
                    **({"what_happens": str(e["what_happened"])[:500]} if e.get("what_happened") else {}), **{k: str(v)[:600] for k, v in (e.get("dna") or {}).items() if k in ("hook", "situation", "trigger", "central_action", "viewer_question", "payoff") and v},
                    "scored_at": _iso(now), "scored_by": "source_supply R-PERSON-PICK"})
                done = f"library add in {e['from']}: {e.get('by')}'s pick"
            except (ValueError, OSError) as x:
                done = f"library pick FAILED: {x}"
        elif lib and e["kind"] == "score":   # v209: operator add passed its Grok read -> the read's scores on the library row
            try:
                CI.update_reel(e["content_id"], {
                    "us_fit_score": int(e.get("us") or 0), "fit_grade": "Grok read pass",
                    "performance_tag": f"Grok Analyst read {e['read']}: passed in {e['from']} (fit {e.get('fit')}, US {e.get('us')})",
                    "performance_limit": "Operator-added; scored by the Grok Analyst's video read (task_v209).",
                    **({"what_happens": str(e["what_happened"])[:500]} if e.get("what_happened") else {}),
                    "scored_at": _iso(now), "scored_by": "source_supply v209 (Grok Analyst read)"})
                done = f"library add in {e['from']} scored (usable as a source)"
            except (ValueError, OSError) as x:
                done = f"library score FAILED: {x}"
        elif lib:
            if flagged(lib) and str(lib.get("selection_bucket")).lower() == flag:
                done = f"library add already flagged {flag}"
            else:
                try:
                    CI.update_reel(e["content_id"], {
                        "selection_bucket": flag, "flag_cluster": e["from"], "fit_grade": "NO FIT" if flag == "rejected" else lib.get("fit_grade"),
                        "performance_tag": ("Rejected" if flag == "rejected" else f"Rerouted to {e['to']}") + (f": Grok Analyst read {e['read']} (operator add, task_v209)" if e.get("operator") else f": superseding Analyst read {e['read']}"),
                        "flagged_at": _iso(now), "flagged_by": "source_supply v205 (superseding Analyst read)"})
                    done = f"library add in {e['from']} flagged {flag}"
                except (ValueError, OSError) as x:
                    done = f"library flag FAILED: {x}"
        lines.append(f"{now.astimezone(timezone(timedelta(hours=7))).strftime('%Y-%m-%d %H:%M ICT')} "
                     f"{'OPERATOR' if e.get('operator') else 'SUPERSEDE'} {e['kind'].upper()} "
                     f"{e['content_id']} {e['from']} -> {e['to']} status={e['status']} usable={'true' if e['status'] == 'accepted' else 'false'} read={e['read']} "
                     f"judged_at={e['judged_at']}; {done}; why: {str(e['why'])[:240]}")
    if lines:
        with SUPERSEDE_LOG.open("a", encoding="utf-8") as f:
            f.write("".join(x + "\n" for x in lines))
    return lines


def _unavailable(r: dict, vf: dict | None, code: str, now: datetime) -> bool:
    """v205: a Reel nobody can watch (no Grok read yet, the burner download failed as "unavailable to the burner" and
    no copy on this server) leaves pending as status "unavailable" so it stops counting as waiting on the Analyst.
    Returns False (row untouched) as soon as a video is on disk or the Analyst has read it."""
    import reel_observation as RO
    import source_video_fit as SVF
    err = str((vf or {}).get("download_error") or "")
    if SVF.is_grok(vf) or UNAVAILABLE_MARK not in err:
        return False
    try:
        if RO.find_media("ig:" + code):
            return False
    except Exception:
        return False
    if r.get("status") != "unavailable":
        r.update(unavailable_at=_iso(now), queue_updated_at=_iso(now))
    r.update(status="unavailable", usable=False, fit=None, analyst_read=None,
             unavailable_reason="no video: Instagram refuses the post to the burner (deleted, private or restricted) and"
                                " there is no copy on this server; " + err[:220],
             media={"video": False, "frames": int((r.get("media") or {}).get("frames") or 0)})
    r.pop("recommended_at", None)
    return True


def _sig(r: dict) -> tuple:
    return (r.get("status"), bool(r.get("usable")), r.get("cluster"), r.get("analyst_read"))


def _stamp(r: dict, before: tuple, vf: dict | None, now: datetime, verdicts: list) -> None:
    """v207: any change of status / usable / cluster / read stamps queue_updated_at; a NEW Grok Analyst read that the
    row now reflects (decided, superseded or kept accepted) is stamped and gets one VERDICT audit entry. Reads judged
    before VERDICT_SINCE were already on their rows before v207: they are only remembered (no stamp, no line)."""
    import source_video_fit as SVF
    if _sig(r) != before:
        r["queue_updated_at"] = _iso(now)
    if not SVF.is_grok(vf):
        return
    judged = str(vf.get("judged_at") or "")
    key = f"{vf.get('analysis_id')}@{judged}"
    if r.get("verdict_read") == key:
        return
    applied = (r.get("analyst_read") == vf.get("analysis_id") or r.get("supersede_checked") == judged
               or (r.get("status") == "accepted" and judged <= str(r.get("accepted_at") or "")))
    if not applied:
        return
    old = "verdict_read" not in r and judged < VERDICT_SINCE
    r["verdict_read"] = key
    if old:
        return
    r["queue_updated_at"] = _iso(now)
    if (r.get("superseded_accept") or {}).get("judged_at") == judged:
        return   # v205 SUPERSEDE line already written by _flag_library
    verdicts.append({"content_id": r["content_id"], "from": before[0], "to": r.get("status"), "usable": bool(r.get("usable")),
                     "cluster": r.get("cluster"), "read": vf.get("analysis_id"), "judged_at": judged,
                     "why": r.get("rejected_reason") or ((r.get("rerouted") or [{}])[-1].get("why") if r.get("status") == "recommended" else "") or ""})


def _verdict_log(verdicts: list, now: datetime) -> list[str]:
    lines = [f"{now.astimezone(timezone(timedelta(hours=7))).strftime('%Y-%m-%d %H:%M ICT')} VERDICT {v['content_id']} "
             f"{v['from']} -> {v['to']} usable={str(v['usable']).lower()} cluster={v['cluster']} read={v['read']} "
             f"judged_at={v['judged_at']}; why: {str(v['why'])[:240]}" for v in verdicts]
    if lines:
        with SUPERSEDE_LOG.open("a", encoding="utf-8") as f:
            f.write("".join(x + "\n" for x in lines))
    return lines


def _pool(cands: dict, lib_codes: set, prev: dict, now: datetime, cfg: dict, video_fits: dict | None = None,
          events: list | None = None, verdicts: list | None = None) -> list[dict]:
    """v201: one pool for every cluster. New scraped Reels enter under the Production cluster they were scored for
    (their queue cluster = a first guess); the Grok read moves them to their best cluster."""
    import source_video_fit as SVF
    rows = {r["content_id"]: r for r in (prev.get("items") or []) if isinstance(r, dict) and r.get("content_id")}
    for cluster, cand in cands.items():
        for c in cand.get("candidates") or []:
            if c["status"] != "needs_review" or c["content_id"] in rows:
                continue
            rows[c["content_id"]] = {"content_id": c["content_id"], "cluster": cluster, "url": c["url"], "handle": c["handle"],
                                     "views": c.get("views"), "multiplier": c.get("multiplier"), "fit": None,
                                     "priority": c["c2_fit"], "fit_basis": "not watched yet",
                                     "confidence": c["confidence"], "band": c["band"], "reasons": c["reasons"], "media": c["media"],
                                     "queued_at": _iso(now), "status": "pending", "usable": False, "checks": {}}
    prod_ids = {str(k).upper() for k in config()}
    try:   # [PC Claude 2026-11-07 trends] Sourcing trend deep reads (core/market_trends.py): origin trend_auto, priority 85 / 75 (Vincent's sends: 100 / 90)
        import market_trends as _MT
        trend = _MT.trend_codes()
    except Exception:  # noqa: BLE001
        trend = set()
    if isinstance(lib_codes, dict):   # v209: operator-added UNSCORED cluster Reels join the queue (Analyst reads them first)
        for code, lr in lib_codes.items():
            cid = f"ig:{code}"
            if cid in rows or not unscored_add(lr) or not re.match(r"^[A-Za-z0-9_-]{5,40}$", code):
                continue
            rows[cid] = {"content_id": cid, "cluster": str(lr.get("normalized_cluster_id") or "").upper(),
                         "url": lr.get("url") or f"https://www.instagram.com/reel/{code}/", "handle": lr.get("creator") or "@unknown",
                         "views": lr.get("views"), "multiplier": None, "fit": None,
                         "priority": 100 if str(lr.get("normalized_cluster_id") or "").upper() in prod_ids else 90,
                         "fit_basis": "not watched yet", "confidence": None, "band": "operator",
                         "reasons": ["operator-added to the cluster library (UNSCORED): the Grok Analyst reads it first"],
                         "media": {}, "queued_at": _iso(now), "status": "pending", "usable": False, "checks": {},
                         "origin": "operator_added", "queue_updated_at": _iso(now)}
            if code in trend:
                rows[cid].update(origin="trend_auto", priority=85 if rows[cid]["cluster"] in prod_ids else 75,
                                 reasons=["sent by the Sourcing trend analyzer (an outlier of a Production / in-test cluster): the Analyst reads it"
                                          " after the owner's own sends"])
    vfits = video_fits if video_fits is not None else _video_fits()
    ids = SVF.judge_ids()
    max_age = int(cfg.get("max_age_days") or SVF.MAX_AGE_DAYS)
    events = events if events is not None else []
    verdicts = verdicts if verdicts is not None else []
    picks = person_picks()

    def picked(r: dict, code: str, vf: dict | None, lib: dict | None, pick: dict) -> None:
        """R-PERSON-PICK: in that cluster and usable, whatever a read says. The read still lands on the row (what happens, transcript, fits): that is its DNA; its opinion is kept as a note.
        A Reel with no video to work from stays unavailable; over 30 s stays held (source_holds)."""
        home = pick["cluster"]
        if r.get("status") == "unavailable" and _unavailable(r, vf, code, now):
            return
        trial = json.loads(json.dumps(r))
        trial.update(cluster=home, status="pending")
        _decide(trial, vf, cfg, now, ids)
        note = trial.get("rejected_reason")
        for k in ("rejected_reason", "rejected_at", "recommended_at", "reopened", "recheck", "expired_reason", "superseded_accept"):
            trial.pop(k, None)
        checks = dict(trial.get("checks") or {})
        checks["analyst"] = str(checks.get("analyst") or "") + " (a person's pick: read for its Reel DNA, never pass or fail)"
        trial.update(status="accepted", usable=True, cluster=home, origin="person_pick", priority=100 if home in prod_ids else 90, person_pick=pick,
                     analyst_note=note, recheck_done=True, checks=checks, accepted_at=r.get("accepted_at") or _iso(now))
        read_id = (vf or {}).get("analysis_id") if SVF.is_grok(vf) else None
        dna = (vf or {}).get("dna") or {}
        trial["dna_due"] = not dna
        want = f"{pick['by']}|{home}|{read_id or ''}|{len(dna)}"
        synced = trial.get("pick_synced")
        trial["pick_synced"] = want
        r.clear()
        r.update(trial)
        if synced != want and lib is not None:
            events.append({"kind": "pick", "operator": True, "content_id": r["content_id"], "from": home, "to": home, "status": "accepted", "read": read_id, "judged_at": (vf or {}).get("judged_at"),
                           "us": r.get("us_fit"), "fit": r.get("fit"), "what_happened": (vf or {}).get("what_happened"), "why": f"{pick['by']} sent it to {home}", "lib": lib, "by": pick["by"], "dna": dna})

    def operator(r: dict, code: str, vf: dict | None, lib: dict) -> None:
        """v209: an operator-added UNSCORED library Reel waits for its Grok read in its library cluster (never
        auto-accepted). Pass there -> accepted + the read's scores written onto the library row; reject / reroute ->
        the library add is flagged like a v205 superseding read."""
        home = str(lib.get("normalized_cluster_id") or r.get("cluster") or "").upper()
        r.update(origin="operator_added", priority=100 if home in prod_ids else 90)   # Production cluster picks first
        if code in trend:   # trend analyzer adds: after Vincent's own sends
            r.update(origin="trend_auto", priority=85 if home in prod_ids else 75)
        if r["status"] == "accepted":   # accepted before v209 without any read
            r.pop("accepted_at", None)
            r.update(status="pending", usable=False)
        if r["status"] == "unavailable":
            if _unavailable(r, vf, code, now):
                return
            r.update(status="pending")
        if r["status"] == "expired" and "expired_reason" not in r:
            r["status"] = "pending"
        if r["status"] not in ("pending", "recommended", "rejected"):
            return
        age = _age(r, now)
        if age is not None and age > max_age:
            r.update(status="expired", expired_reason=f"posted {age:.0f} days ago (> {max_age}; v201 age limit)",
                     age_days=round(age, 1))
            return
        added = str(lib.get("added_at") or "")[:19]
        if SVF.is_grok(vf) and added and str(vf.get("judged_at") or "")[:19] < added:
            r["reread_after"] = added   # read before the operator's add: the Analyst reads it again (SVF.todo)
            vf = None
        else:
            r.pop("reread_after", None)
        if r["status"] == "pending" and _unavailable(r, vf, code, now):
            return
        r["cluster"] = home
        _decide(r, vf, cfg, now, ids)
        kind = ("reject" if r["status"] == "rejected" else "score" if r["status"] == "recommended" and r["cluster"] == home
                else "reroute" if r["status"] == "recommended" else None)
        if not kind:
            return
        if kind == "score":
            r.update(status="accepted", usable=True, accepted_at=_iso(now))
            r.pop("recommended_at", None)
        events.append({"kind": kind, "operator": True, "content_id": r["content_id"], "from": home, "to": r.get("cluster"),
                       "status": r["status"], "read": vf.get("analysis_id"), "judged_at": vf.get("judged_at"),
                       "us": r.get("us_fit"), "fit": r.get("fit"), "what_happened": vf.get("what_happened"),
                       "why": (r.get("rejected_reason") if kind == "reject" else
                               (r.get("rerouted") or [{}])[-1].get("why") if kind == "reroute" else
                               f"Grok read passed in {home}: fit {r.get('fit')}, US {r.get('us_fit')}, ICP + positioning") or "",
                       "lib": lib})

    def step(r: dict, code: str, vf: dict | None) -> None:
        lib = lib_codes.get(code) if isinstance(lib_codes, dict) else None
        if code in picks and not hand_removed(lib):   # R-PERSON-PICK
            picked(r, code, vf, lib, picks[code])
            return
        if unscored_add(lib):   # v209
            operator(r, code, vf, lib)
            return
        if r["status"] == "accepted":   # v205: a newer Grok read can still reject / reroute an accepted Reel
            _supersede(r, vf, lib, cfg, now, ids, events)
            return   # still accepted, or just flipped by _supersede (already decided; the library flag lands after)
        if r["status"] in ("pending", "recommended", "rejected") and code in lib_codes and not flagged(lib):
            r.update(status="accepted", usable=True, accepted_at=_iso(now),
                     checks={k: "passed (added to the cluster)" for k in (r.get("checks") or {"analyst": 1})})
            return
        if r["status"] == "unavailable":   # v205
            if _unavailable(r, vf, code, now):
                return
            r["reopened"] = {"at": _iso(now), "was_unavailable_at": r.pop("unavailable_at", None),
                             "was_reason": r.pop("unavailable_reason", None), "why": "video now on disk or read by the Analyst"}
            r.update(status="pending", queue_updated_at=_iso(now))
        if r["status"] == "expired" and "expired_reason" not in r:
            r["status"] = "pending"   # v201: Reels wait for the Analyst in order; only the 90-day age expires them
        if r["status"] not in ("pending", "recommended", "rejected"):
            return
        age = _age(r, now)
        if age is not None and age > max_age:
            r.update(status="expired", expired_reason=f"posted {age:.0f} days ago (> {max_age}; v201 age limit)",
                     age_days=round(age, 1))
            return
        if r["status"] == "pending" and _unavailable(r, vf, code, now):   # v205
            return
        _decide(r, vf, cfg, now, ids)

    for r in rows.values():
        code = r["content_id"].split(":")[-1]
        _migrate(r)
        before, vf = _sig(r), vfits.get(code)
        step(r, code, vf)
        _stamp(r, before, vf, now, verdicts)   # v207
    return list(rows.values())


@contextmanager
def _queue_lock():
    import fcntl
    with open(QUEUE_LOCK, "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lk, fcntl.LOCK_UN)


def _fq(rows: list[dict], cluster: str) -> dict:
    pend = [r for r in rows if r["status"] == "pending"]
    return {"pending": len(pend), "medium": sum(1 for r in pend if r.get("band") == "medium"),
            "awaiting_grok": sum(1 for r in pend if not r.get("analyst_read")),
            "accepted": sum(1 for r in rows if r["status"] == "accepted"),
            "recommended": sum(1 for r in rows if r["status"] == "recommended"),
            "rejected": sum(1 for r in rows if r["status"] == "rejected"),
            "expired": sum(1 for r in rows if r["status"] == "expired"),
            "unavailable": sum(1 for r in rows if r["status"] == "unavailable"),
            "rerouted_in": sum(1 for r in rows if (r.get("rerouted") or [{}])[-1].get("to") == cluster)}


def _pool_counts(items: list[dict]) -> dict:
    return {"items": len(items), "awaiting_grok": sum(1 for r in items if r["status"] == "pending" and not r.get("analyst_read")),
            "unavailable": sum(1 for r in items if r["status"] == "unavailable")}


def _order(items: list[dict]) -> list[dict]:
    # 2026-11-06: the Analyst reads pending Reels cluster by cluster in the results order (state/source_allocation.json), then priority
    try:
        import source_allocation as SA
        alloc, amap = SA._load(SA.OUT, {}) or {}, SA.assigned_map()
        key = lambda r: tuple(SA.read_key(r, alloc, amap))   # sourcing-fix-1107: rank, then owner sends / assigned creators first
    except Exception:  # noqa: BLE001
        key = lambda r: (0, 0, -((r.get("priority") if "priority" in r else r.get("fit")) or 0))
    return sorted(items, key=lambda r: (r.get("status") != "pending",) + key(r))


def _after_write(out: dict, events: list, verdicts: list, now: datetime) -> None:
    if events:
        out["superseded_log"] = _flag_library(events, now)
    if verdicts:
        out["verdict_log"] = _verdict_log(verdicts, now)
    try:   # v207: the Analyst batch card shows live counts from the queue just written
        import source_video_fit as SVF
        out["card"] = SVF.refresh_card()
    except Exception as exc:
        out["card"] = {"error": str(exc)[:200]}


def apply_reads(now: datetime | None = None) -> dict:
    """v207 (task_v207): put every new Analyst read on its queue row at once, whatever the row's prior status. Same
    _pool decision as run() over the existing rows only (no new candidates, no scrape scheduling). Run by
    reels-source-reads.service (path unit on state/source_video_fit.json) seconds after each marketing_reel_analysis_save."""
    import cluster_intelligence as CI
    now = now or _now()
    with _queue_lock():
        lib_codes = {CC.code(r.get("url")) or str(r.get("content_id") or "").split(":")[-1]: r
                     for r in (CI.dataset().get("reels") or [])}
        cfg_all = {k.upper(): v for k, v in config().items()}
        base = {**DEFAULTS, **(next(iter(cfg_all.values()), None) or {})}
        prev = CC._read(QUEUE, {})
        events, verdicts = [], []
        items = _pool({}, lib_codes, json.loads(json.dumps(prev)), now, base, events=events, verdicts=verdicts)
        _vf = _video_fits()   # sourcing-fix-1107: too-long / re-check marks (manifest + cached durations only, no ffprobe here)
        marked = mark_rows(items, durations([str(r.get("content_id") or "").split(":")[-1] for r in items], live=False, probe_max=0), _vf, now)
        changed = sum(1 for r in items if r.get("queue_updated_at") == _iso(now)) + sum(
            1 for r in items if "verdict_read" in r) - sum(1 for r in (prev.get("items") or []) if "verdict_read" in r)
        changed += marked
        out = {"applied_at": _iso(now), "rows": len(items), "changed": changed,
               "verdicts": [{k: v for k, v in x.items()} for x in verdicts],
               "superseded": [{k: v for k, v in e.items() if k != "lib"} for e in events]}
        if not changed and not events:
            return out
        _write(QUEUE, {**prev, "updated_at": _iso(now), "items": _order(items)})
        st = CC._read(STATUS, {})
        if st:
            st["pool"] = _pool_counts(items)
            for cl, c in (st.get("clusters") or {}).items():
                c["filter_queue"] = _fq([r for r in items if r.get("cluster") == cl], cl)
            st["reads_applied_at"] = _iso(now)
            _write(STATUS, st)
        _after_write(out, events, verdicts, now)
    return out


AUTO_ACCEPT_H = 24


def approved_creator(row: dict | None) -> str | None:
    """ap1128 N, owner decision D2 (Nov 28): the machine adds sources only from creators already approved. None = approved, else why
    not. Approved = on the watched list, not removed, and a person stands behind her: added by Vincent / Elle, approved_by Vincent /
    Elle, or a bot add that carries the owner's recorded words (owner_words). A Market-machine add is not approved until a person says."""
    if not isinstance(row, dict):
        return "not a watched creator"
    if row.get("removed_at"):
        return "removed by a person"
    if row.get("added_by") in PICK_PEOPLE or row.get("approved_by") in PICK_PEOPLE or str(row.get("owner_words") or "").strip():
        return None
    try:   # ap1128 P (owner Nov 28: "I dont need to approve it check itself"): creator_feed's own screened adds count as approved
        import creator_feed as CF
        if CF.machine_approved(row):
            return None
    except Exception:  # noqa: BLE001  unreadable = not approved
        pass
    return f"added by {row.get('added_by') or 'nobody on record'}, not approved by a person"


def auto_accept(now: datetime | None = None, dry: bool = False, ci=None, skipped: list | None = None, only: set | None = None) -> list[str]:
    """fixall-1113: a 'recommended' Reel (passed fit, US, ICP and positioning) in a Production cluster waits at most 24 h for the
    Strategist, then joins the cluster library itself (the same marketing_cluster_reel_add path), so it counts as supply.
    ap1128 N (D2): only Reels of approved creators (approved_creator); the rest go to `skipped` with the reason."""
    import market_trends as MT
    now = now or _now()
    prod = {str(k).upper() for k in (config().get("clusters") or {})}
    try:   # aa-fix-1113: the Production clusters are the hold's keep list (C2, C5); config() lists none today
        prod |= {str(c).upper() for c in (json.loads((ROOT / "state" / "stage_a_hold.json").read_text(encoding="utf-8")).get("keep") or [])}
    except (OSError, ValueError):
        pass
    q = (json.loads(QUEUE.read_text(encoding="utf-8")) or {}).get("items") or []
    sdoc = json.loads((ROOT / "state" / "sourcing.json").read_text(encoding="utf-8")) or {}
    src = sdoc.get("reels") or {}
    handles = {str(k).lower().lstrip("@"): v for k, v in (sdoc.get("handles") or {}).items()}
    skipped = skipped if skipped is not None else []
    done = []
    for r in q:
        code = str(r.get("content_id") or "").split(":")[-1]
        if r.get("status") != "recommended" or str(r.get("cluster") or "").upper() not in prod or r.get("too_long"):
            continue
        if only is not None and code not in only:   # ap1128 C3: the live step adds the day's capped picks only
            continue
        at = _parse(r.get("recommended_at"))
        if not at or (now - at).total_seconds() < AUTO_ACCEPT_H * 3600:
            continue
        row = src.get(code) or {"url": r.get("url") or f"https://www.instagram.com/reel/{code}/",
                                "creator": str(r.get("handle") or "unknown").lstrip("@")}   # aa-fix-1113: from the queue row
        who = str(row.get("creator") or r.get("handle") or "").lower().lstrip("@")
        no = approved_creator(handles.get(who))
        if no:   # D2
            skipped.append({"code": code, "creator": who or None, "why": no})
            continue
        if dry:
            done.append(code)
            continue
        if ci is None:
            import cluster_intelligence as ci
        with _queue_lock():
            try:
                ci.add_reel(str(r.get("cluster")).upper(), MT._payload(code, row))
                done.append(code)
            except ValueError:
                pass
    return done


# ------------------------------------------------------------------ ap1128 C3 (owner decision D2, Nov 28): auto-accept runs live
AA_SWITCH = ROOT / "state" / "auto_accept.json"       # {"on": false, "max_per_day": 20}; missing / unreadable = off (dry, as before)
AA_LOG = ROOT / "state" / "auto_accept_log.json"      # every live add, filed by its market-map group
AA_MAX_PER_DAY = 20   # GUESS (ap1128 C3): a day's cap so one run cannot flood a cluster library; the switch file can lower it
AA_MAX_PER_RUN = 4    # MEASURED Nov 28: one add is about 5 s (cluster library write); 20 in one run pushed the 300 s run over its limit
MAP_SPACE = ROOT / "state" / "market_space.json"


def aa_settings() -> dict:
    try:
        d = json.loads(AA_SWITCH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    try:
        cap = max(0, int(d.get("max_per_day", AA_MAX_PER_DAY)))
    except (TypeError, ValueError):
        cap = AA_MAX_PER_DAY
    try:
        per_run = max(0, int(d.get("max_per_run", AA_MAX_PER_RUN)))
    except (TypeError, ValueError):
        per_run = AA_MAX_PER_RUN
    return {"on": d.get("on") is True, "max_per_day": cap, "max_per_run": per_run}


def map_groups() -> dict:
    """code -> market-map Reel group id (state/market_space.json reel.groups[*].members), read only."""
    try:
        g = ((json.loads(MAP_SPACE.read_text(encoding="utf-8")) or {}).get("reel") or {}).get("groups") or {}
    except (OSError, ValueError):
        return {}
    out = {}
    for gid, v in g.items():
        for code in (v or {}).get("members") or []:
            out.setdefault(str(code), gid)
    return out


def _aa_candidates(now: datetime) -> tuple[list, list]:
    """auto_accept's own dry pass (24 h wait, Production cluster, approved creator D2) as rows {code, cluster, creator}."""
    sk: list = []
    codes = auto_accept(now=now, dry=True, skipped=sk)
    q = (json.loads(QUEUE.read_text(encoding="utf-8")) or {}).get("items") or []
    by = {str(r.get("content_id") or "").split(":")[-1]: r for r in q}
    return [{"code": c, "cluster": str((by.get(c) or {}).get("cluster") or "").upper(),
             "creator": str((by.get(c) or {}).get("handle") or "").lstrip("@").lower() or None} for c in codes], sk


def _by_group(cands: list, group_of) -> list:
    """Round robin over map groups (first-seen order), so one group cannot take the whole day's cap."""
    order, buckets = [], {}
    for c in cands:
        g = (group_of(c["code"]) if group_of else None) or "ungrouped"
        if g not in buckets:
            buckets[g] = []
            order.append(g)
        buckets[g].append({**c, "map_group": g})
    out = []
    while any(buckets.values()):
        for g in order:
            if buckets[g]:
                out.append(buckets[g].pop(0))
    return out


def auto_accept_step(now: datetime | None = None, cands: list | None = None, group_of=None, add=None,
                     deadline: float | None = None) -> dict:
    """The reels-source-supply run: switch off = the dry list only (as before); on = adds up to max_per_day a day (UTC), spread
    over map groups, each add through auto_accept's own path (approved creator re-checked at the add) and logged with its group.
    Safe to run twice: a code in the log is never added again and the day's count holds across runs."""
    now = now or _now()
    cfg = aa_settings()
    skipped: list = []
    if cands is None:
        cands, skipped = _aa_candidates(now)
    if group_of is None:
        idx = map_groups()
        group_of = idx.get
    try:
        log = json.loads(AA_LOG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        log = {}
    log = log if isinstance(log, dict) and isinstance(log.get("adds"), list) else {"adds": []}
    seen = {a.get("code") for a in log["adds"]}
    day = now.astimezone(timezone.utc).date().isoformat()
    left = max(0, cfg["max_per_day"] - sum(1 for a in log["adds"] if a.get("day") == day))
    order = _by_group([c for c in cands if c.get("code") not in seen], group_of)
    rep = {"live": cfg["on"], "max_per_day": cfg["max_per_day"], "would_add": [c["code"] for c in order], "added": [], "refused": [],
           "skipped_d2": len(skipped), "left_today": left}
    if not cfg["on"]:
        return rep
    if add is None:
        def add(c):
            if c["code"] not in auto_accept(now=now, dry=False, only={c["code"]}):
                raise ValueError("not added (no longer passing, or the cluster library refused it)")
    for c in order:
        if len(rep["added"]) >= min(left, cfg["max_per_run"]):
            break
        if deadline is not None and time.monotonic() > deadline:   # the run's own time limit comes first; the rest next run
            rep["stopped"] = "run time budget"
            break
        try:
            add(c)
        except ValueError:
            rep["refused"].append(c["code"])
            continue
        rep["added"].append(c["code"])
        log["adds"].append({"at": _iso(now), "day": day, "code": c["code"], "cluster": c.get("cluster"), "creator": c.get("creator"),
                            "map_group": c["map_group"], "by": "source_supply.auto_accept (ap1128 C3, D2)"})
    if rep["added"]:
        log["adds"] = log["adds"][-2000:]
        log["updated_at"] = _iso(now)
        _write(AA_LOG, log)
    rep["left_today"] = left - len(rep["added"])
    return rep


def _passed_rows(queue: list, st: dict, main: set, lib: list) -> list:
    """Queue rows that passed every bar ("recommended") in a bank or main-posting cluster, not over 30 s, not removed by a person."""
    import cluster_bank as CB
    res = CB._resolver(st or {})
    gone = {CC.code(r.get("url")) or str(r.get("content_id") or "").split(":")[-1] for r in lib or [] if hand_removed(r)}
    out = []
    for r in queue or []:
        code = str(r.get("content_id") or "").split(":")[-1]
        cid = res(str(r.get("cluster") or "").upper())
        if r.get("status") != "recommended" or r.get("too_long") or not code or code in gone:
            continue
        if cid in main or CB.state_of(cid, st or {}) == "bank":
            out.append((code, cid, r))
    return out


def add_all_passed(person: str, queue: list | None = None, src: dict | None = None, st: dict | None = None, main: set | None = None,
                   lib: list | None = None, ci=None, now: datetime | None = None, dry: bool = False) -> dict:
    """upbank-1125 Task 2.6, Owner answer 10 (keep the Nov 15 rule; Elle gets the Add all passed button): a person (Elle or Vincent)
    adds every passed Reel of a bank / main-posting cluster to its library in one go, through the same marketing_cluster_reel_add path
    (cluster_intelligence.add_reel, pinned: call only). Bots never add sources (R-SOURCES-OWNER)."""
    import market_trends as MT
    if person not in PICK_PEOPLE:
        raise PermissionError("Only Elle or Vincent add sources (R-SOURCES-OWNER).")
    import cluster_bank as CB
    if queue is None:
        queue = (json.loads(QUEUE.read_text(encoding="utf-8")) or {}).get("items") or []
    if src is None:
        src = (json.loads(SOURCING.read_text(encoding="utf-8")) or {}).get("reels") or {}
    st = st if st is not None else CB.load()
    main = main if main is not None else CB.main_posting()
    if ci is None:
        import cluster_intelligence as ci
    if lib is None:
        lib = [r for c in (ci.dataset().get("clusters") or []) for r in (c.get("source_reels") or []) if isinstance(r, dict)]
    added, failed, rows = [], [], []
    for code, cid, r in _passed_rows(queue, st, main, lib):
        row = src.get(code) or {"url": r.get("url") or f"https://www.instagram.com/reel/{code}/", "creator": str(r.get("handle") or "unknown").lstrip("@")}
        if dry:
            added.append(code)
            rows.append({"code": code, "cluster": cid})
            continue
        with _queue_lock():
            try:
                ci.add_reel(cid, MT._payload(code, row))
                added.append(code)
                rows.append({"code": code, "cluster": cid})   # Phase 6: the Board's Undo removes exactly these (bank remove)
            except ValueError as e:
                failed.append({"code": code, "why": str(e)[:160]})
    return {"ok": True, "by": person, "added": added, "rows": rows, "failed": failed, "dry": dry}


def passed_waiting(queue: list, st: dict, main: set, now: datetime, lib: list | None = None, hours: float = 24) -> str | None:
    """Stuck check (Owner answer 10 fallback): passed Reels of bank / main-posting clusters waiting 24 h+ for Elle's Add all passed."""
    old = [c for c, cid, r in _passed_rows(queue, st, main, lib or []) if (_parse(r.get("recommended_at")) or now) <= now - timedelta(hours=hours)]
    if not old:
        return None
    return f"{len(old)} passed source Reel{'s wait' if len(old) > 1 else ' waits'} {hours:g} h+ for Elle's Add all passed (R-SOURCES-OWNER)."


def run(live: bool = True, now: datetime | None = None) -> dict:
    if not live:
        return _run(live, now)
    with _queue_lock():   # v207
        return _run(live, now)


def _run(live: bool = True, now: datetime | None = None) -> dict:
    import cluster_intelligence as CI
    import research_workspace as RW
    import source_video_fit as SVF
    now = now or _now()
    ds = CI.dataset()
    lib = list(ds.get("reels") or [])
    lib_codes = {CC.code(r.get("url")) or str(r.get("content_id") or "").split(":")[-1]: r for r in lib}   # v205: code -> library row
    used_text = json.dumps(CC._read(CC.EPISODES, {})) + json.dumps(CC._read(CC.LINEAGE, {}))
    ws = CC._read(CC.WORKSPACE, {})
    ws_rows = ws.get("creators") or {}
    prev_q = CC._read(QUEUE, {})
    out = {"generated_at": _iso(now), "live": live, "clusters": {}, "rule": "v201"}
    # v185 continuous schedule first (Vincent 19:25 ICT: "the target source sghould be unlimited")
    cfg_all = {k.upper(): v for k, v in config().items()}
    scan = {**SCAN_DEFAULTS, **(CC._read(CONFIG, {}).get("scan") or {})}
    every = []
    import source_allocation as SA   # 2026-11-06: scraping follows results (state/source_allocation.json)
    alloc = SA._load(SA.OUT, {}) or {}
    _keep = _keep_ids()
    _all = "*ALL*" in _keep
    _dem = {cl for cl in cfg_all if not _all and _demoted(cl, True, _keep)}   # vert_finish vert_supply_scrape (off = empty)
    out["not_vertical_demoted"] = sorted(_dem)
    for cl, c in cfg_all.items():
        if cl in _dem:
            continue
        if not SA.allows_pulls(cl, alloc):   # a failing / idle cluster gets no new pulls (its scans pause, nothing is deleted)
            continue
        every += [x for x in assigned(cl, c or {}, ws) if x not in every]
    every = with_feeders(every)   # supply-refill-1116: next Stage A clusters' founding creators (Q1)
    rec = plan_recurring(every, ws_rows, now, int(scan["spacing_min"]), int(scan["lead_min"]), int(scan["reel_count"]))
    if live and rec:
        _apply_recurring(rec)
        ws = CC._read(CC.WORKSPACE, {}); ws_rows = ws.get("creators") or {}
    out["recurring"] = {"handles": every, "changes": rec}
    out["rescrape_gate"] = gate_pauses(ws_rows, alloc, live)   # sourcing-fix-1107 (R-SOURCE-RESULTS)
    if live and any(p.get("paused") for p in out["rescrape_gate"]):
        ws = CC._read(CC.WORKSPACE, {}); ws_rows = ws.get("creators") or {}
    ids = SVF.judge_ids()
    base = {**DEFAULTS, **(next(iter(cfg_all.values()), None) or {})}
    texts = ec_texts(CC._read(CC.EPISODES, {}), CC._read(CC.LINEAGE, {}))   # v209: use counts per source
    vfits = _video_fits()
    cands, plans = {}, {}
    _lc = lambda r: CC.code(r.get("url")) or str(r.get("content_id") or "").split(":")[-1]   # sourcing-fix-1107: 30 s limit + re-checks
    _codes = ([_lc(r) for r in lib if str(r.get("normalized_cluster_id") or "").upper() in cfg_all]
              + [str(r.get("content_id") or "").split(":")[-1] for r in (prev_q.get("items") or [])
                 if isinstance(r, dict) and r.get("status") in ("pending", "accepted", "recommended")]
              + [_lc(r) for r in lib])
    durs = durations(_codes, live=live)
    holds = source_holds(prev_q.get("items") or [], durs, vfits, lib, live, now)
    out["source_holds"] = {"limit_s": MAX_SOURCE_S, "recheck": sorted(c for c, x in holds.items() if x["kind"] == "recheck"),
                           "too_long_known": sum(1 for x in holds.values() if x["kind"] == "too_long"),
                           "durations_unknown": sum(1 for c in set(_codes) if durs.get(c) is None),
                           "length_unknown_held": sum(1 for x in holds.values() if x["kind"] == "length_unknown")}
    for cluster in sorted(set(ids) | set(cfg_all)):
        prod = cluster in cfg_all
        work = prod and cluster not in _dem   # vert_finish: scraping + low card follow work; candidates + dual credit keep prod
        cfg = {**DEFAULTS, **(cfg_all.get(cluster) or {})}
        dual = dual_credit(cluster, lib, vfits, cfg) if prod else []   # v209: Production clusters only
        sup = supply(cluster, lib, used_text, min(int(cfg["us_fit_min"]), US_MIN_BY_CLUSTER.get(str(cluster).upper(), 999)), texts=texts, dual=dual, max_uses=int(cfg["max_uses"]), holds=holds)
        hand = assigned(cluster, cfg, ws) if prod else []
        low = sup["usable"] < int(cfg["low_supply_threshold"])
        if cfg.get("fresh_only"):   # 2026-11-06 PC-Claude: C5 uses fresh sources only (Vincent Oct 27), so reusable ones don't count
            low = (sup["usable"] - int(sup.get("in_use") or 0)) < int(cfg["low_supply_threshold"])
        plan, sim = [], []
        if work and low and SA.allows_pulls(cluster, alloc):   # scrapes are only scheduled for Production clusters (one burner, 6-min pacing)
            # 2026-11-06 (Vincent: "Automatic creator discovery only when i do it"): similar creators are only PROPOSED (listed in
            # similar_handles; core/source_allocation.py puts them on a weekly card for Vincent); only assigned handles are scraped
            sim = similar(cluster, lib, hand, max(int(cfg["similar_max"]), 3))
            plan = plan_scrapes(hand, ws_rows, now, int(cfg["spacing_min"]), int(cfg["lead_min"]), int(cfg["bump_after_min"]))
            if live and plan:
                _apply(plan, cluster)
                ws_rows = CC._read(CC.WORKSPACE, {}).get("creators") or {}
        if prod:
            cands[cluster] = CC.build(_iso(now), cluster)
        plans[cluster] = (sup, cfg, hand, sim, plan, low, work)
    try:   # launch1202 (H01): an approved vertical (V-1 and up) gets its supply row, so a Stage A on it finds its sources
        for _v, _sup in _new_vertical_rows(plans, texts, holds).items():
            plans[_v] = (_sup, dict(DEFAULTS), [], [], [], _sup["usable"] < int(DEFAULTS["low_supply_threshold"]), False)
    except Exception as exc:  # noqa: BLE001 - said in the status file; the other rows are written as before
        out["vertical_rows_error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
    events: list = []
    verdicts: list = []
    items = _pool(cands, lib_codes, prev_q, now, base, events=events, verdicts=verdicts)
    out["marked"] = mark_rows(items, durs, vfits, now)   # sourcing-fix-1107
    out["superseded"] = [{k: v for k, v in e.items() if k != "lib"} for e in events]
    by_id = {r["content_id"]: r for r in items}
    for cluster, (sup, *_rest) in plans.items():   # v209: dual-credit + use counts shown on the queue rows too
        for c in sup.get("dual_credit_ids") or []:
            r = by_id.get(f"ig:{c}")
            if r is not None and cluster not in (r.get("dual_credit") or []):
                r["dual_credit"] = sorted(set(r.get("dual_credit") or []) | {cluster})
                r["queue_updated_at"] = _iso(now)
        for c, u in (sup.get("uses") or {}).items():
            r = by_id.get(f"ig:{c}")
            if r is not None:
                r["source_uses"] = {"use_count": u["use_count"], "uses_remaining": u["uses_remaining"], "max_uses": sup["max_uses"]}
    out["source_rule"] = ("v209: a source feeds up to max_uses ECs (uses_remaining = max_uses - use_count); a Reel in another"
                          " cluster whose full Grok read scores a Production cluster >= 60 with US >= 60 (noicp-1202: no ICP / positioning)"
                          " also counts there (dual_credit_ids), without leaving its own cluster")
    for cluster, (sup, cfg, hand, sim, plan, low, prod) in plans.items():
        rows = [r for r in items if r.get("cluster") == cluster]
        out["clusters"][cluster] = {
            **sup, "threshold": int(cfg["low_supply_threshold"]), "low": low, "production": prod, "in_judge": cluster in ids,
            "assigned_handles": hand, "similar_handles": sim, "scrape_plan": plan,
            "source_list": sup["usable_ids"] + [r["content_id"].split(":")[-1] for r in rows if r["status"] == "recommended"]
                           + ([r["content_id"].split(":")[-1] for r in items if prod and r["status"] == "recommended"   # v209 dual
                               and r.get("cluster") != cluster and _in_vertical(r["content_id"].split(":")[-1], cluster,   # vert-labels-1201
                                                                                (r.get("video_fit") or {}).get("fits"),
                                                                                int(cfg["cluster_fit_min"]))]),
            "filter_queue": _fq(rows, cluster)}
    out["pool"] = _pool_counts(items)
    queue = {"schema_version": "source-filter-queue.v2", "updated_at": _iso(now),
             "rule": "v201 (Vincent 2026-10-26 CDT): one scraped pool for every cluster. The Grok Analyst watches each Reel"
                     " once and scores every cluster and US (language + culture + hook, /75 -> 0-100); ICP / positioning are labels only"
                     " (noicp-1202). Pass = US + fit >= 60 in the best cluster (rerouted there) -> recommended"
                     " to the Strategist; rejected only when no cluster reaches 60 or US fails. No"
                     " 'She is NOT' check. Reels posted > 90 days ago expire. priority = metadata pre-score, review order"
                     " only. This queue never makes a Reel usable: the Strategist's marketing_cluster_reel_add does.",
             "judge_clusters": ids,
             "items": _order(items)}
    if _lv_map() is not None:   # vert-labels-1201: the rule the queue's readers (the Analyst's tool) see
        queue["rule"] = VERT_RULE
    if live:
        _write(QUEUE, queue)
        _after_write(out, events, verdicts, now)
        _write(STATUS, out)
    return out


def _demoted(cluster: str, prod: bool, keep: set, st: dict | None = None) -> bool:
    """vert_finish setting vert_supply_scrape (R-SOURCE-RESULTS, R-CLUSTER-BIRTH "never a supply card"): a scraped cluster that is
    not a vertical and not in a running / Production test gets no Production scraping and no low-supply card. Its Reels still go
    through the one pool (filter queue, Analyst) unchanged. Off = False = as before."""
    if not prod or str(cluster).upper() in keep:
        return False
    try:
        import verticals as VT
        return VT.finish_on("vert_supply_scrape") and not VT.is_vertical(cluster, st)
    except Exception:  # noqa: BLE001 - unreadable = as before
        return False


def _keep_ids() -> set:
    """Clusters with a running or Production test (supply_need, the one reader of that): never demoted."""
    try:
        import supply_need as SN
        return {str(k).upper() for k in SN._in_test()} | {str(k).upper() for k in SN._production()}
    except Exception:  # noqa: BLE001 - unreadable = keep everything (nothing is demoted)
        return {"*ALL*"}


def bot_tasks(status: dict | None = None) -> list[dict]:
    """The autopilot's Strategist / Analyst work from the last run (no Vincent question)."""
    st = status if status is not None else CC._read(STATUS, {})
    tasks = []
    for p in (st.get("recurring") or {}).get("changes") or []:
        if p.get("action") == "skip" and "login" in str(p.get("why")):
            tasks.append({"id": f"sources:{p['handle']}:SCAN_LOGIN_WALL", "test_id": "-", "code": "SCAN_LOGIN_WALL",
                          "bot": "Chief of Staff", "summary": f"{p['handle']}: last scan hit a login wall; recurring scans "
                          "stopped for this handle. Needs a person (no login is done by bots)", "why": "v185"})
    waiting = (st.get("pool") or {}).get("awaiting_grok") or 0
    if waiting:
        tasks.append({"id": "sources:ALL:SOURCE_FILTER_QUEUE", "test_id": "-", "code": "SOURCE_FILTER_QUEUE", "bot": "Analyst",
                      "summary": f"{waiting} scraped Reels wait for your video read (all clusters, one pool): take the open "
                                 "'Watch source Reels (v201)' card (or marketing_source_filter_queue status unreviewed), "
                                 "marketing_reel_media_link, watch, then ONE marketing_reel_analysis_save kind=source_filter per "
                                 "Reel: cluster_fit for every cluster, US breakdown (language, cultural_specificity, "
                                 "non_primitive_hook), icp_fit, positioning_fit, frames + transcript. No She is NOT check.",
                      "why": "v201 (Vincent 2026-10-26: the Grok Analyst watches the source Reels; no other model)"})
    for cl, s in (st.get("clusters") or {}).items():
        sched = [p for p in s.get("scrape_plan") or [] if p.get("action") != "skip"]
        if s.get("low") and s.get("production"):
            tasks.append({"id": f"sources:{cl}:SOURCE_SUPPLY_LOW", "test_id": "-", "code": "SOURCE_SUPPLY_LOW", "bot": "Strategist",
                          "summary": f"{cl}: {s.get('usable')} usable sources, below {s.get('threshold')}; scrapes scheduled: "
                                     + (", ".join(f"{p['handle']} {p['at']}" for p in sched) or "none due (all scheduled or in cooldown)"),
                          "why": "v184 low-supply rule (Vincent 2026-10-26 19:11 ICT)"})
        q = s.get("filter_queue") or {}
        if q.get("recommended"):
            tasks.append({"id": f"sources:{cl}:SOURCE_RECOMMENDED", "test_id": "-", "code": "SOURCE_RECOMMENDED", "bot": "Strategist",
                          "summary": f"{cl}: {q['recommended']} scraped Reels pass the Grok Analyst's read ("
                                     "US >= 60, fit >= 60 in this cluster): review them and marketing_cluster_reel_add the "
                                     "keepers (state/source_filter_queue.json, status recommended)",
                          "why": "v201 pass rule (Vincent 2026-10-26 18:29 CDT); only the Strategist's add makes a source usable"})
    return tasks


def watched(rec: dict | None) -> bool:
    """v199 helper kept for callers: an Analyst read counts only with frames + a transcript attached."""
    if not rec or not str(rec.get("evidence_basis") or "").startswith(("video", "frames+transcript")):
        return False
    return bool(rec.get("frames")) and rec.get("transcription_status") in ("completed", "no_speech")


if __name__ == "__main__":
    if "--reads" in sys.argv:   # v207: reels-source-reads.service; again while saves keep landing during a pass
        svf = ROOT / "state" / "source_video_fit.json"
        for _ in range(6):
            m0 = svf.stat().st_mtime_ns if svf.exists() else 0
            res = apply_reads()
            print(json.dumps({k: res.get(k) for k in ("applied_at", "changed", "verdict_log", "superseded_log", "card")}, default=str)[:3000])
            if (svf.stat().st_mtime_ns if svf.exists() else 0) == m0:
                break
        sys.exit(0)
    _t0 = _T_START
    r = run(live="--dry" not in sys.argv)
    try:   # fixall-1113 + ap1128 C3: Production Reels that passed everything join their cluster after 24 h (approved creators, D2)
        if "--dry" in sys.argv:
            _sk: list = []
            print("auto_accept (dry):", auto_accept(dry=True, skipped=_sk))
        else:
            _aa = auto_accept_step(deadline=_t0 + 200)
            print("auto_accept " + ("LIVE" if _aa["live"] else "(switch off: state/auto_accept.json)") + ":",
                  json.dumps({k: (v[:40] if isinstance(v, list) else v) for k, v in _aa.items()}))
    except Exception as _exc:  # noqa: BLE001
        print("auto_accept failed:", type(_exc).__name__, str(_exc)[:200])
    if "--dry" not in sys.argv:
        try:   # ap1128 C1: the server makes open Reel slots ready (switch state/slot_ready.json; off = nothing)
            import slot_ready as _SR
            print("slot_ready:", json.dumps(_SR.step(deadline=_t0 + 280), default=str))
        except Exception as _exc:  # noqa: BLE001
            print("slot_ready failed:", type(_exc).__name__, str(_exc)[:200])
    print(json.dumps({"recurring": r.get("recurring"),
                      **{c: {k: v for k, v in s.items() if k != "usable_ids"} for c, s in r["clusters"].items()}}, indent=1))
