"""
Automated Reels Agent — chat-native orchestration of the full cycle:

  research(handles)  -> scan + study each competitor -> ranked candidate reels   [FREE]
  plan(candidates)   -> select top, route lane+mode, dry-run cost each, total     [FREE]
  --- spend gate ---
  execute(jobs)      -> recreate approved reels -> finish -> report               [$$$]

Designed to run end-to-end from one chat prompt. Free phases run autonomously; the only stop is
the money gate. Resilient: if live scan can't run (no IG cookie), it falls back to already-
downloaded competitor reels so the agent is still useful today.
"""
from __future__ import annotations
import time
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "clients"))
import config_loader as C
import cost as COST
import state as S
import router as R
import culture as CULT

ROOT = Path(__file__).resolve().parent.parent


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


# ---------------- research (free) ----------------
def research(handles: list[str]) -> dict:
    """Scan + study each handle. Falls back to already-downloaded reels if scan can't run."""
    import browser_scan, study
    out = {"handles": [], "candidates": [], "notes": []}
    for h in handles:
        name = h.lstrip("@")
        try:
            sc = browser_scan.scan(h, when_iso=_now())
            n_out = len(sc["outliers"])
            out["notes"].append(f"{h}: scanned {sc['sampled']}, {n_out} outliers (signal={sc['signal']})")
        except Exception as e:
            out["notes"].append(f"{h}: live scan unavailable ({str(e)[:60]}) — using downloaded reels")
        # study whatever is downloaded (works with or without a fresh scan)
        try:
            st = study.ingest_uncategorized(h, _now(), sc.get("outliers", []))
            for c in st["clustered"]:
                if c.get("format_id") == "uncategorized":
                    continue
                spec = c["spec"]
                out["candidates"].append({
                    "handle": h, "format_id": c["format_id"], "new_format": c["new"],
                    "url": spec.get("_url"), "multiplier": spec.get("_multiplier"),
                    "video": spec.get("_video"), "summary": (spec.get("summary") or "")[:90],
                    "format_guess": spec.get("format_guess"), "beat_count": spec.get("beat_count"),
                    "us_fit": spec.get("us_fit"), "us_band": spec.get("us_band"),
                    "us_levers": spec.get("us_levers", []),
                    "gemini_json": None, "spec": spec,
                })
            out["handles"].append({"handle": h, "formats": len({c['format_id'] for c in st['clustered']})})
        except Exception as e:
            out["notes"].append(f"{h}: study error {str(e)[:70]}")
    # FALLBACK: if a live scan+study yielded no candidates (e.g. running headless on the VPS with no
    # freshly-downloaded reels), source them from the outliers ALREADY studied into formats.json — the
    # market we've built. This is what lets autopilot auto-pick without a live competitor scan every day.
    if not out["candidates"]:
        ours = {("@" + str(x).lstrip("@")).lower() for x in (C.get("market.our_handles", []) or [])}
        for f in S.get_formats().get("formats", []):
            for e in f.get("outlier_examples", []):
                if str(e.get("format_type") or "").lower() == "uncategorized":
                    continue
                h = e.get("handle")
                if not h or ("@" + str(h).lstrip("@")).lower() in ours:
                    continue
                out["candidates"].append({
                    "handle": h, "format_id": f.get("id"), "new_format": False,
                    "url": e.get("url"), "multiplier": e.get("multiplier"),
                    "video": e.get("video") or e.get("_video"),
                    "summary": (e.get("summary") or "")[:90],
                    "format_guess": e.get("format_type") or e.get("format_guess") or f.get("name"),
                    "beat_count": e.get("beat_count"),
                    "us_fit": e.get("us_fit"), "us_band": e.get("us_band"),
                    "us_levers": e.get("us_levers", []), "gemini_json": e.get("gemini_json"),
                    "spec": dict(e, format=e.get("format_type") or f.get("id"),
                                 recommended_lane=f.get("recommended_lane")),
                })
        if out["candidates"]:
            out["notes"].append(f"used {len(out['candidates'])} stored outliers (no live scan needed)")
    # rank: dedup vs history (anti-repeat), then blend virality with US-fit so we prefer reels
    # that pull the RIGHT country (config culture.prefer_us_in_ranking). Pure multiplier if off.
    prefer_us = C.get("culture.prefer_us_in_ranking", True) and C.get("culture.enabled", True)

    def _rank_score(c):
        mult = c.get("multiplier") or 0
        if not prefer_us:
            return mult
        uf = c.get("us_fit")
        uf = 55 if not isinstance(uf, (int, float)) else uf  # neutral if unknown
        return mult * (0.5 + 0.5 * (uf / 100.0))  # virality weighted by how US-targeted it is

    ranked = sorted([c for c in out["candidates"] if not S.already_made(c.get("url") or "")],
                    key=_rank_score, reverse=True)
    out["candidates"] = ranked
    return out


# ---------------- plan (free) ----------------
def plan(candidates: list[dict], max_n: int | None = None, budget: float | None = None,
         mode: str | None = None) -> dict:
    """Select top candidates, route + estimate each, stop within budget. No spend."""
    import pipeline
    max_n = max_n or C.get("agent.max_recreations_per_cycle", 5)
    budget = budget if budget is not None else (C.get("orchestration.run_budget_cap_usd") or COST.balance() or 0)
    # 'auto' (default) = honor the router per format (Seedance only for viral/multi-story, rest Kling MC).
    # Only an EXPLICIT direct_copy/creative forces a Seedance lane. (Was 'direct_copy', which silently
    # forced every reel onto the $-Seedance lane and made the free Kling MC lane unreachable.)
    mode = mode or C.get("modes.default", "auto")

    jobs, total, chosen = [], 0.0, []
    for c in candidates:
        if len(chosen) >= max_n:
            break
        job = {"id": f"job_{c['format_id']}_{len(chosen)+1}",
               "ref_video": c.get("video"), "ref_id": c.get("url") or c["format_id"],
               "mode": (mode if mode in ("direct_copy", "creative") else None),  # else: honor the router
               "spec": {"format": c.get("format_guess"), "scene_count": c.get("beat_count"),
                        "motion_is_point": c.get("format_guess") == "dancing"},
               "us_fit": c.get("us_fit"), "us_band": c.get("us_band"), "us_levers": c.get("us_levers", []),
               "gemini_json": c.get("gemini_json") or "", "_candidate": c}
        # US culture-fit gate (free): soft = advise, hard = block low-fit reels until adapted
        cg = None
        if C.get("culture.enabled", True) and isinstance(c.get("us_fit"), (int, float)):
            cg = CULT.gate(c["us_fit"], C.get("culture.min_us_fit", 55), C.get("culture.gate", "soft"))
            job["culture_gate"] = cg
        try:
            est_plan = pipeline.recreate(job, dry_run=True)
            est = est_plan.get("estimate", 0) or 0
        except Exception as e:
            est_plan, est = {"status": "estimate_error", "error": str(e)[:80]}, 0
        if budget and (total + est) > budget:
            jobs.append({**job, "estimate": est, "status": "over_budget", "route": est_plan.get("lane")})
            continue
        # hard culture gate blocks a low-fit reel from the spend plan (soft gate only advises)
        if cg and cg.get("block"):
            jobs.append({**job, "estimate": est, "status": "culture_block", "route": est_plan.get("lane")})
            continue
        total += est
        chosen.append(c)
        jobs.append({**job, "estimate": est, "status": "planned", "route": est_plan.get("lane"),
                     "segments": est_plan.get("segments"), "duration_s": est_plan.get("duration_s")})
    return {"jobs": jobs, "total_estimate": round(total, 2), "budget": budget,
            "selected": len(chosen), "mode": mode, "balance": COST.balance()}


# ---------------- execute (spend) ----------------
def execute(jobs: list[dict], approved_ids: list[str] | None = None) -> dict:
    """Recreate approved jobs with retry + reroute (H5). Reports outcomes."""
    import pipeline
    guard = COST.BudgetGuard()
    retries = C.get("orchestration.retries_per_reel", 2)
    reroute = C.get("orchestration.reroute_on_repeated_failure", True)
    results = []
    for j in jobs:
        if j.get("status") not in ("planned",):
            continue
        if approved_ids is not None and j["id"] not in approved_ids:
            continue
        clean = {k: v for k, v in j.items() if not k.startswith("_")}
        outcome, last_err = None, ""
        for attempt in range(1, retries + 2):  # initial + retries
            try:
                pr = pipeline.recreate(dict(clean), guard=guard)
                outcome = {"id": j["id"], "status": pr.get("status"), "cost": pr.get("cost"),
                           "final": (pr.get("outputs") or {}).get("final"),
                           "handoff": pr.get("handoff"), "lane": pr.get("lane"), "attempts": attempt}
                # TERMINAL statuses — stop retrying. Includes the ASYNC-SUCCESS ones (submitted / pending_kling
                # / dropped_to_holeai / partial): the work was accepted, so re-running would duplicate videos +
                # burn credits. Only genuine failures (error, and the absence below) fall through to a retry.
                if pr.get("status") in ("done", "human_handoff", "bridge_todo",
                                        "submitted", "pending_kling", "dropped_to_holeai", "partial"):
                    break
            except COST.BudgetError as e:
                outcome = {"id": j["id"], "status": "budget_stop", "error": str(e)}
                break
            except Exception as e:
                last_err = str(e)[:150]
                # reroute after the retries are exhausted: flip mode direct_copy<->creative once
                if reroute and attempt == retries + 1 and "_rerouted" not in clean:
                    clean["mode"] = "creative" if clean.get("mode") != "creative" else "direct_copy"
                    clean["_rerouted"] = True
                    try:
                        pr = pipeline.recreate(dict(clean), guard=guard)
                        outcome = {"id": j["id"], "status": pr.get("status") + "_rerouted",
                                   "cost": pr.get("cost"), "final": (pr.get("outputs") or {}).get("final"),
                                   "lane": pr.get("lane"), "attempts": attempt + 1}
                    except Exception as e2:
                        outcome = {"id": j["id"], "status": "error", "error": str(e2)[:150]}
                else:
                    outcome = {"id": j["id"], "status": "error", "error": last_err, "attempts": attempt}
        if outcome and outcome.get("status") == "budget_stop":
            results.append(outcome); break
        results.append(outcome)
    return {"results": results, "spent": guard.spent}


# ---------------- one-shot cycle (research + plan; stops at gate) ----------------
def run(handles: list[str], max_n: int | None = None, mode: str | None = None) -> dict:
    r = research(handles)
    p = plan(r["candidates"], max_n=max_n, mode=mode)
    return {"research": r, "plan": p}


def cycle(handles: list[str], max_n: int | None = None, mode: str | None = None) -> dict:
    """
    Autonomy-aware cycle. autonomy='propose' -> stop at gate. autonomy='auto_under_cap' ->
    auto-execute if total estimate <= agent.auto_cap_usd, else return the plan for approval.
    """
    c = run(handles, max_n=max_n, mode=mode)
    autonomy = C.get("agent.autonomy", "propose")
    cap = C.get("agent.auto_cap_usd", 3.0)
    total = c["plan"]["total_estimate"]
    if autonomy == "auto_under_cap" and total <= cap and c["plan"]["selected"] > 0:
        c["executed"] = execute(c["plan"]["jobs"]); c["auto_ran"] = True
    else:
        c["auto_ran"] = False
        c["gate_reason"] = ("propose mode — awaiting approval" if autonomy != "auto_under_cap"
                            else f"total ${total} over auto-cap ${cap} — awaiting approval")
    return c


# ---------------- chat formatters ----------------
def format_plan(cycle: dict) -> str:
    r, p = cycle["research"], cycle["plan"]
    L = ["**Reels Agent — cycle plan**", ""]
    L += [f"- {n}" for n in r["notes"]]
    L.append(f"\n**{len(r['candidates'])} candidates ranked. Planning {p['selected']} (mode: {p['mode']}).**\n")
    L.append("| # | format | mult | US-fit | lane | clips | est |")
    L.append("|---|---|---|---|---|---|---|")
    low = []
    for i, j in enumerate([x for x in p["jobs"] if x["status"] == "planned"], 1):
        c = j["_candidate"]
        uf = j.get("us_fit")
        uf_cell = f"{uf} {CULT.band(uf)}" if isinstance(uf, (int, float)) else "?"
        flag = " ⚠" if isinstance(uf, (int, float)) and uf < C.get("culture.min_us_fit", 55) else ""
        L.append(f"| {i} | {j['spec']['format']} | {c.get('multiplier')}x | {uf_cell}{flag} | {j['route']} | "
                 f"{j.get('segments','?')} | ${j['estimate']} |")
        if flag:
            low.append((i, (j.get("us_levers") or ["add English hook + US reference"])[0]))
    for i, lever in low:
        L.append(f"\n_⚠ #{i} low US-fit — will pull the wrong country. Lever: {lever}_")
    blocked = [x for x in p["jobs"] if x["status"] == "culture_block"]
    if blocked:
        L.append(f"\n_{len(blocked)} reel(s) hard-blocked by culture gate (us_fit < {C.get('culture.min_us_fit',55)}) — adapt to proceed._")
    over = [x for x in p["jobs"] if x["status"] == "over_budget"]
    if over:
        L.append(f"\n_{len(over)} more skipped (would exceed budget ${p['budget']})._")
    L.append(f"\n**Total: ${p['total_estimate']} · balance ${p['balance']}. Approve to generate.**")
    return "\n".join(L)


def format_results(res: dict) -> str:
    L = [f"**Reels Agent — done. Spent ${res['spent']}.**", ""]
    for r in res["results"]:
        if r.get("final"):
            L.append(f"- ✅ {r['id']} ({r['lane']}) → {r['final']}  (${r.get('cost')})")
        elif r.get("handoff"):
            L.append(f"- 🖐 {r['id']} → needs browser lane (handoff): {r['handoff']['lane']}")
        else:
            L.append(f"- ⚠️ {r['id']} → {r.get('status')} {r.get('error','')}")
    return "\n".join(L)


if __name__ == "__main__":
    print("agent module OK. max/cycle:", C.get("agent.max_recreations_per_cycle", 5))
