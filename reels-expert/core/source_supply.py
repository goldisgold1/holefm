"""v184 production source supply (Vincent, direct chat 2026-10-26 19:11 ICT: "if C2 doesnt have new sources, immediately
tell the scraper to go scrapes new sources from the creator that have clusters related to it and find more sources for
it, so for a productions soucre we can assign a few comeptitors handles for it to get from and filter out after
analysts").

1. Each Production cluster has assigned competitor handles in state/production_sources.json. The Strategist adds a
   handle without a code change by writing "source_for: C2" in that creator's watchlist notes
   (marketing_research_creator_update, notes only); a handle tagged that way joins the list.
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
   (core/source_video_fit record) decides: pass = ICP-01 desire fit AND POS-01 positioning fit AND US >= us_fit_min
   (language + culture + hook only) AND fit >= cluster_fit_min in the Reel's BEST cluster; a Reel that misses its queue
   cluster but reaches the bar in another is REROUTED there; rejected only when no cluster reaches it (or ICP /
   positioning / US fail). No "She is NOT" check. Reels posted more than 90 days ago are not judged (expired).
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
   Grok read scores a Production cluster >= cluster_fit_min with ICP + positioning + US >= us_fit_min also counts as that
   cluster's source and stays in its own cluster. (c) a source feeds up to max_uses (4) ECs: use_count = distinct EC
   cards / lineage rows naming it, uses_remaining = max_uses - use_count; usable = uses left (was: on no EC card).
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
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
_TAG = re.compile(r"source_for\s*:\s*([C0-9,\s]+)", re.I)
DEFAULTS = {"low_supply_threshold": 14, "us_fit_min": 75, "cluster_fit_min": 60, "similar_max": 3, "spacing_min": 6, "lead_min": 3,
            "bump_after_min": 120, "max_uses": 4}   # v209: one source feeds up to 4 ECs
SCAN_DEFAULTS = {"reel_count": 50, "spacing_min": 6, "lead_min": 3}   # v185: read 50 grid Reels (was 15)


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
    return CC._read(CONFIG, {}).get("clusters") or {}


def assigned(cluster: str, cfg: dict, workspace: dict) -> list[str]:
    out = [h(x) for x in (cfg.get("handles") or [])]
    rows = workspace.get("creators") or {}
    for r in (rows.values() if isinstance(rows, dict) else rows):
        for m in _TAG.findall(str(r.get("notes") or "")):
            if cluster in {x.strip().upper() for x in m.split(",")} and h(r.get("handle")) not in out:
                out.append(h(r.get("handle")))
    return out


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


def dual_credit(cluster: str, lib: list[dict], vfits: dict, cfg: dict) -> list[dict]:
    """v209 (task_v209, Vincent 2026-10-27 20:43 ICT "lets solve the bottlekneck"): a library Reel saved in ANOTHER
    cluster whose full Grok read scores this cluster >= cluster_fit_min and passes ICP + positioning + US >= us_fit_min
    also counts as this cluster's source. It stays in its own cluster (never moved: protects that cluster's Tests)."""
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
        if (fit is not None and fit >= fit_min and us is not None and us >= us_min
                and (vf.get("icp") or {}).get("pass") is True and (vf.get("positioning") or {}).get("pass") is True):
            out.append({**r, "us_fit_score": max(int(r.get("us_fit_score") or 0), int(us)), "dual_credit_from": home,
                        "dual_credit_fit": fit, "dual_credit_read": vf.get("analysis_id")})
    return out


def supply(cluster: str, lib: list[dict], used_text: str, us_min: int, texts: list[tuple[str, str]] | None = None,
           dual: list[dict] | None = None, max_uses: int = DEFAULTS["max_uses"]) -> dict:
    """Usable = the cluster's library sources (+ v209 dual-credit ones) with US >= us_min and uses left. v209: a
    source may feed up to max_uses ECs; uses_remaining = max_uses - use_count (distinct ECs naming it). Without
    `texts` the old check is kept (on any EC card = used up)."""
    ok, used, weak, uses, dual_ids = [], [], [], {}, []
    for r in [x for x in lib if str(x.get("normalized_cluster_id") or "").upper() == cluster] + list(dual or []):
        if flagged(r):
            continue
        c = CC.code(r.get("url")) or str(r.get("content_id") or "").split(":")[-1]
        if not c or c in uses:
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
        elif (r.get("us_fit_score") or 0) >= us_min:   # v201: no brand-fit (She is NOT) requirement
            ok.append(c)
        else:
            weak.append(c)
    return {"usable": len(ok), "usable_ids": ok, "used": len(used), "low_us": len(weak), "max_uses": max_uses,
            "in_use": sum(1 for c in ok if (uses.get(c) or {}).get("use_count")), "dual_credit": len(dual_ids),
            "dual_credit_ids": dual_ids, "uses": uses}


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
    keys = [x.lstrip("@") for x in handles] + [k for k, r in workspace_rows.items() if r.get("recurring")]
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
            RW.update_creator(p["handle"], {"notes": f"source_for: {cluster} (v184 low-supply trigger, similar creator)"})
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


def _decide(r: dict, vf: dict | None, cfg: dict, now: datetime, ids: list[str]) -> None:
    """v201: the Grok Analyst's read decides (see the module docstring, point 5). Partial reads (pre-v201 Analyst
    reads that scored only some clusters, no ICP/positioning) can reject on a failed US score but never pass."""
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
                                if str(x.get("cluster") or "").upper() == c), "")
        checks["analyst"] = f"Grok Analyst read {vf.get('analysis_id')} {vf.get('judged_at')}" + ("" if vf.get("complete") else " (partial)")
        if us is not None:
            checks["us_rubric"] = f"{us}/100 (language+culture+hook) " + ("passed" if us >= us_min else f"below {us_min}")
            if us < us_min:
                fails.append(f"US {us} < {us_min} (language+culture+hook)")
        for key, v, name in (("icp_fit", icp, "ICP"), ("positioning_fit", pos, "positioning")):
            if isinstance(v.get("pass"), bool):
                checks[key] = ("passed: " if v["pass"] else "failed: ") + str(v.get("why") or "")[:200]
                if not v["pass"]:
                    fails.append(f"{name}: " + str(v.get("why") or "failed")[:160])
        target = r.get("cluster")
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
        r.update(fit=fit, fit_basis="video (Grok Analyst)", us_fit=us, analyst_done=True, analyst_read=vf.get("analysis_id"),
                 video_fit={"fit": fit, "fits": vf.get("fits"), "best_cluster": best, "judged_at": vf.get("judged_at"),
                            "model": vf.get("model"), "complete": bool(vf.get("complete")), "us": vf.get("us"),
                            "icp": icp or None, "positioning": pos or None, "what_happened": vf.get("what_happened"),
                            "reasons": [x for x in vf.get("reasons") or [] if str(x.get("cluster") or "").upper() in (target, best)][:6]},
                 media={"video": True, "frames": int((vf.get("media") or {}).get("frames") or 0)})
        for k in ("analyst_cluster_fit_note", "superseded_fit"):
            r.pop(k, None)
        if fails:
            status = "rejected"
        elif vf.get("complete") and fit is not None and fit >= fit_min and us is not None and icp.get("pass") and pos.get("pass"):
            status = "recommended"
        else:
            status = "pending"
            checks["analyst"] += ": needs a full v201 read (every cluster, ICP, positioning)"
    r["checks"], r["usable"] = checks, False
    if status == "rejected":
        if was != "rejected":
            r["rejected_at"] = _iso(now)
        r.update(status="rejected", rejected_reason="; ".join(fails)[:400])
        return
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
    _decide(trial, vf, cfg, now, ids)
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
        if lib and e["kind"] == "score":   # v209: operator add passed its Grok read -> the read's scores on the library row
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
    vfits = video_fits if video_fits is not None else _video_fits()
    ids = SVF.judge_ids()
    max_age = int(cfg.get("max_age_days") or SVF.MAX_AGE_DAYS)
    events = events if events is not None else []
    verdicts = verdicts if verdicts is not None else []

    def operator(r: dict, code: str, vf: dict | None, lib: dict) -> None:
        """v209: an operator-added UNSCORED library Reel waits for its Grok read in its library cluster (never
        auto-accepted). Pass there -> accepted + the read's scores written onto the library row; reject / reroute ->
        the library add is flagged like a v205 superseding read."""
        home = str(lib.get("normalized_cluster_id") or r.get("cluster") or "").upper()
        r.update(origin="operator_added", priority=100 if home in prod_ids else 90)   # Production cluster picks first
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
    return sorted(items, key=lambda r: (r.get("status") != "pending", -((r.get("priority") if "priority" in r else r.get("fit")) or 0)))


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
        changed = sum(1 for r in items if r.get("queue_updated_at") == _iso(now)) + sum(
            1 for r in items if "verdict_read" in r) - sum(1 for r in (prev.get("items") or []) if "verdict_read" in r)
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
    for cl, c in cfg_all.items():
        every += [x for x in assigned(cl, c or {}, ws) if x not in every]
    rec = plan_recurring(every, ws_rows, now, int(scan["spacing_min"]), int(scan["lead_min"]), int(scan["reel_count"]))
    if live and rec:
        _apply_recurring(rec)
        ws = CC._read(CC.WORKSPACE, {}); ws_rows = ws.get("creators") or {}
    out["recurring"] = {"handles": every, "changes": rec}
    ids = SVF.judge_ids()
    base = {**DEFAULTS, **(next(iter(cfg_all.values()), None) or {})}
    texts = ec_texts(CC._read(CC.EPISODES, {}), CC._read(CC.LINEAGE, {}))   # v209: use counts per source
    vfits = _video_fits()
    cands, plans = {}, {}
    for cluster in sorted(set(ids) | set(cfg_all)):
        prod = cluster in cfg_all
        cfg = {**DEFAULTS, **(cfg_all.get(cluster) or {})}
        dual = dual_credit(cluster, lib, vfits, cfg) if prod else []   # v209: Production clusters only
        sup = supply(cluster, lib, used_text, int(cfg["us_fit_min"]), texts=texts, dual=dual, max_uses=int(cfg["max_uses"]))
        hand = assigned(cluster, cfg, ws) if prod else []
        low = sup["usable"] < int(cfg["low_supply_threshold"])
        plan, sim = [], []
        if prod and low:   # scrapes are only scheduled for Production clusters (one burner, 6-min pacing)
            sim = similar(cluster, lib, hand, int(cfg["similar_max"]))
            plan = plan_scrapes(hand + sim, ws_rows, now, int(cfg["spacing_min"]), int(cfg["lead_min"]), int(cfg["bump_after_min"]))
            if live and plan:
                _apply(plan, cluster)
                ws_rows = CC._read(CC.WORKSPACE, {}).get("creators") or {}
        if prod:
            cands[cluster] = CC.build(_iso(now), cluster)
        plans[cluster] = (sup, cfg, hand, sim, plan, low, prod)
    events: list = []
    verdicts: list = []
    items = _pool(cands, lib_codes, prev_q, now, base, events=events, verdicts=verdicts)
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
                          " cluster whose full Grok read scores a Production cluster >= 60 with ICP + positioning + US >= 75"
                          " also counts there (dual_credit_ids), without leaving its own cluster")
    for cluster, (sup, cfg, hand, sim, plan, low, prod) in plans.items():
        rows = [r for r in items if r.get("cluster") == cluster]
        out["clusters"][cluster] = {
            **sup, "threshold": int(cfg["low_supply_threshold"]), "low": low, "production": prod, "in_judge": cluster in ids,
            "assigned_handles": hand, "similar_handles": sim, "scrape_plan": plan,
            "source_list": sup["usable_ids"] + [r["content_id"].split(":")[-1] for r in rows if r["status"] == "recommended"]
                           + ([r["content_id"].split(":")[-1] for r in items if prod and r["status"] == "recommended"   # v209 dual
                               and r.get("cluster") != cluster and ((r.get("video_fit") or {}).get("fits") or {}).get(cluster, 0)
                               >= int(cfg["cluster_fit_min"])]),
            "filter_queue": _fq(rows, cluster)}
    out["pool"] = _pool_counts(items)
    queue = {"schema_version": "source-filter-queue.v2", "updated_at": _iso(now),
             "rule": "v201 (Vincent 2026-10-26 CDT): one scraped pool for every cluster. The Grok Analyst watches each Reel"
                     " once and scores every cluster, US (language + culture + hook, /75 -> 0-100), ICP-01 and POS-01."
                     " Pass = ICP + positioning + US >= 75 + fit >= 60 in the best cluster (rerouted there) -> recommended"
                     " to the Strategist; rejected only when no cluster reaches 60 or ICP / positioning / US fail. No"
                     " 'She is NOT' check. Reels posted > 90 days ago expire. priority = metadata pre-score, review order"
                     " only. This queue never makes a Reel usable: the Strategist's marketing_cluster_reel_add does.",
             "judge_clusters": ids,
             "items": _order(items)}
    if live:
        _write(QUEUE, queue)
        _after_write(out, events, verdicts, now)
        _write(STATUS, out)
    return out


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
                          "summary": f"{cl}: {q['recommended']} scraped Reels pass the Grok Analyst's read (ICP, positioning, "
                                     "US >= 75, fit >= 60 in this cluster): review them and marketing_cluster_reel_add the "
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
    r = run(live="--dry" not in sys.argv)
    print(json.dumps({"recurring": r.get("recurring"),
                      **{c: {k: v for k, v in s.items() if k != "usable_ids"} for c, s in r["clusters"].items()}}, indent=1))
