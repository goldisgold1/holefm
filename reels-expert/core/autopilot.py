"""
Autopilot (core/autopilot.py) — the autonomous daily loop + Telegram approval, layered over agent.py.

Flow (daily, on the VPS):
  build()      -> agent.run(handles): scan+study competitors -> rank -> plan+cost the top N   [FREE]
  run_daily()  -> approval mode: Telegram the plan with [Approve]/[Skip] and WAIT for a tap
               -> auto mode:     if est <= daily $ cap, execute now; else fall back to approval
  on approve   -> agent.execute(jobs): recreate via the validated CLI lanes -> STAGE the reels
               -> Telegram a result summary + each staged reel video for the operator to review

HARD RULES (operator): never posts (stages only — you publish); WaveSpeed spend is $-capped
(daily_usd_cap); Kling is membership credits (KPI-gated, no $). Everything is logged + reversible.
The bot only ever messages the operator; approvals gate SPEND, never publishing.
"""
from __future__ import annotations
import json, time
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config_loader as C
import state as S
import agent as AG
import telegram as TG

ROOT = Path(__file__).resolve().parent.parent
PENDING = ROOT / "state" / "autopilot_pending.json"


def _caps() -> dict:
    return {"usd": float(C.get("autopilot.daily_usd_cap", C.get("agent.auto_cap_usd", 3.0)) or 3.0),
            "reels": int(C.get("autopilot.daily_reel_cap", 5))}


def _handles() -> list[str]:
    wl = C.get("watchlist.handles") or []
    if wl:
        return wl
    ours = {("@" + str(x).lstrip("@")).lower() for x in (C.get("market.our_handles", []) or [])}
    return [h for h in S.scanned_handles() if ("@" + str(h).lstrip("@")).lower() not in ours]


def _our_handle() -> str:
    return (C.get("market.our_handles") or ["your model"])[0]


def _save_pending(c: dict):
    PENDING.parent.mkdir(parents=True, exist_ok=True)
    PENDING.write_text(json.dumps(c, default=str, indent=1), encoding="utf-8")


def _load_pending() -> dict:
    try:
        return json.loads(PENDING.read_text(encoding="utf-8"))
    except Exception:
        return {}


# ---------------- planning ----------------
def _current_metric(metric: str):
    """Latest value of a funnel KPI (subs / revenue / link_clicks) across our profiles, for KPI gating.
    Returns None if funnel data isn't available (headless), so the caller falls back to the daily cap."""
    key = {"subs_per_week": "subs", "revenue_per_week": "revenue", "clicks_per_week": "link_clicks"}.get(metric)
    if not key:
        return None
    try:
        import state as ST
        tot = 0.0
        # get_all_funnels() -> {"profiles": {pid: {subs, revenue, link_clicks, ...}}}  (was the non-existent
        # ST.all_funnels(), so KPI-gated volume for subs/revenue/clicks was a silent no-op).
        for pid, fn in (ST.get_all_funnels().get("profiles", {}) or {}).items():
            tot += float((fn or {}).get(key, 0) or 0)
        return tot
    except Exception:
        return None


def _kpi_plan_n(caps: dict) -> tuple[int, str]:
    """KPI-GATED VOLUME (set in the dashboard). Returns (n_reels_today, why). Modes:
      • reels_per_week  -> pace to the weekly target: ceil(target/7)/day, capped by daily_reel_cap.
      • subs/revenue/clicks_per_week -> push to the daily cap while BELOW target; throttle to 1 once met.
    Falls back to the daily_reel_cap when KPI is off or the live metric is unavailable."""
    cap = caps["reels"]
    kpi = C.get("autopilot.kpi", {}) or {}
    if not kpi.get("enabled"):
        return cap, f"fixed cap {cap}/day (KPI off)"
    metric = kpi.get("metric", "reels_per_week")
    target = float(kpi.get("target", 0) or 0)
    if target <= 0:
        return cap, f"fixed cap {cap}/day (no target set)"
    if metric == "reels_per_week":
        per_day = max(1, -(-int(target) // 7))          # ceil(target / 7)
        n = max(0, min(cap, per_day))
        return n, f"pace {n}/day to hit {int(target)} reels/week"
    cur = _current_metric(metric)
    if cur is None:
        return cap, f"cap {cap}/day (no live {metric} yet)"
    if cur < target:
        return cap, f"{metric} {cur:g}<{target:g} — push {cap}/day"
    return min(cap, 1), f"{metric} {cur:g}≥{target:g} — throttle to maintenance"


def _pillar_mix() -> dict:
    """Our RECENT posted-content pillar mix (from generation history specs), as {pillar: share%}."""
    try:
        hist = S.get_history()[-40:]
    except Exception:
        hist = []
    counts = {}
    for h in hist:
        p = (h.get("pillar") or (h.get("spec") or {}).get("pillar") or "").lower()
        if p:
            counts[p] = counts.get(p, 0) + 1
    tot = sum(counts.values())
    return {k: round(100.0 * v / tot, 1) for k, v in counts.items()} if tot else {}


def _pillar_boost(candidates: list[dict]) -> list[dict]:
    """Content-pillar balancing (SFW grid mix): keep the grid near lifestyle 30 / fashion 25 /
    personality 25 / teaser 20. Candidates in the most-DEFICIT pillar are ranked first (stable within)."""
    targets = C.get("autopilot.pillars", {}) or {"lifestyle": 30, "fashion": 25, "personality": 25, "teaser": 20}
    mix = _pillar_mix()
    if not mix:
        return candidates
    deficit = {p: targets.get(p, 0) - mix.get(p, 0) for p in targets}          # + = underweight
    return sorted(candidates, key=lambda c: -deficit.get((c.get("pillar") or (c.get("spec") or {}).get("pillar") or ""), 0))


def _prioritize(candidates: list[dict]) -> list[dict]:
    """Re-rank the day's candidates: pillar-balance the SFW grid first, then (when the dashboard KPI is
    set to prioritize 'converting') bring formats that ACTUALLY convert to the front."""
    candidates = _pillar_boost(candidates)
    if (C.get("autopilot.kpi", {}) or {}).get("prioritize") != "converting":
        return candidates
    try:
        import state as ST
        weights = ST.format_performance() if hasattr(ST, "format_performance") else {}
    except Exception:
        weights = {}
    if not weights:
        return candidates
    return sorted(candidates, key=lambda c: weights.get(c.get("format_guess") or c.get("format_id"), 0), reverse=True)


def build() -> dict:
    """Research + plan the day's reels (FREE). Volume is KPI-DRIVEN (set in the dashboard Settings → Autopilot):
    pace to a weekly reel target, or push to a funnel KPI. Kling gen has no $ cost, so no dollar cap."""
    caps = _caps()
    n, why = _kpi_plan_n(caps)
    r = AG.research(_handles())
    r["candidates"] = _prioritize(r["candidates"])
    p = AG.plan(r["candidates"], max_n=n, budget=1e9)   # no $ cap: gen is Kling credits
    c = {"research": r, "plan": p, "kpi": {"n_today": n, "why": why}}
    _save_pending(c)
    return c


def _planned(c: dict) -> list[dict]:
    return [j for j in c.get("plan", {}).get("jobs", []) if j.get("status") == "planned"]


def _tg_plan_summary(c: dict) -> str:
    p, caps = c["plan"], _caps()
    planned = _planned(c)
    L = [f"🎬 <b>Autopilot plan · {time.strftime('%b %d')}</b>",
         f"For @{_our_handle()}: <b>{len(planned)}</b> reel(s) to recreate.\n"]
    for i, j in enumerate(planned, 1):
        cd = j.get("_candidate", {}) or {}
        uf = j.get("us_fit")
        uf_s = f"US-fit {uf}" if isinstance(uf, (int, float)) else "US-fit ?"
        flag = " ⚠️" if isinstance(uf, (int, float)) and uf < C.get("culture.min_us_fit", 55) else ""
        L.append(f"{i}. {j['spec'].get('format', '?')} · {cd.get('multiplier', '?')}x · {uf_s}{flag} · "
                 f"{j.get('route', '?')} · ${j.get('estimate', 0)}")
    blocked = [j for j in c["plan"]["jobs"] if j.get("status") == "culture_block"]
    if blocked:
        L.append(f"\n🚫 {len(blocked)} skipped (US-fit too low — would pull the wrong country).")
    L.append(f"\n💳 Generates on <b>Kling credits</b> (no cash) · up to {caps['reels']}/day.")
    L.append("Generates + <b>stages</b> only — never posts. You publish manually.")
    return "\n".join(L)


def _tg_result_summary(res: dict) -> str:
    rs = res.get("results", [])
    done = [r for r in rs if r and str(r.get("status", "")).startswith("done")]
    hand = [r for r in rs if r and r.get("status") == "human_handoff"]
    err = [r for r in rs if r and r.get("status") in ("error", "budget_stop")]
    L = [f"✅ <b>Autopilot done</b> — spent ${res.get('spent', 0)}",
         f"{len(done)} generated · {len(hand)} need a manual web step · {len(err)} failed.",
         "Staged reels below — review + post when you're ready."]
    return "\n".join(L)


# ---------------- generation (Kling = membership credits, no $ — the autonomous gen lane) ----------------
def _identity_ref() -> str | None:
    """Her reference image for gen. Prefers CURATED refs in assets/refs (operator-picked, high quality),
    then falls back to an avatar from the identity set. Never uses throwaway test outputs."""
    import glob
    refs = sorted(glob.glob(str(ROOT / "assets" / "refs" / "*.jpg")) + glob.glob(str(ROOT / "assets" / "refs" / "*.png")))
    if refs:
        return refs[0]
    mis = C.get("assets.model_identity_set") or ""
    imgs = sorted(glob.glob(str(Path(mis) / "*.png")) + glob.glob(str(Path(mis) / "*.jpg"))) if mis else []
    return imgs[0] if imgs else None


def _format_prompt(fmt: str) -> str:
    """A motion/scene prompt for the winning FORMAT, applied to her identity (an original reel, not a copy).
    Structured as a curiosity-gap reel: HOOK 0-2s (pattern interrupt: fast motion or direct eye contact),
    PAYOFF 3-5s (the aesthetic beat), quick exit — retention is the algorithm's Polaris metric."""
    base = ("amateur handheld selfie video, soft natural daylight, realistic skin texture, vertical 9:16. "
            "She starts with a sudden movement and direct eye contact into the lens (the first 2 seconds "
            "must interrupt scrolling), then settles into the scene with subtle natural motion and gentle "
            "blinking; the clip ends on a beat, not a fade")
    f = (fmt or "").lower()
    if "car" in f:
        m = "she sits in a car seat, looks at the camera and smiles, softly tosses her hair"
    elif "grwm" in f or "ready" in f or "makeup" in f or "mirror" in f:
        m = "she gets ready in front of a mirror, glancing at the camera with a soft playful smile"
    elif "gym" in f or "fitness" in f or "workout" in f:
        m = "she smiles confidently at the camera, a little out of breath after a workout"
    elif "dance" in f or "danc" in f:
        m = "she sways and moves playfully to music, smiling at the camera"
    elif "outfit" in f or "fashion" in f:
        m = "she shows off her outfit, turning slightly and smiling at the camera"
    else:
        m = "she looks directly at the camera and smiles warmly, subtle head movement"
    return f"{m}, {base}"


def _make_reel(job: dict, idx: int) -> dict | None:
    """Generate ONE original reel in the job's winning format from her identity, via the Kling CLI
    (membership credits — no $), then finish (export) to a post-ready file. Returns {final, format}."""
    import gen_cli, finish, time, router as R
    ref = job.get("ref_pic") or _identity_ref()
    if not ref:
        return None
    fmt = (job.get("spec") or {}).get("format") or job.get("route") or "talking head"
    # Taxonomy guard: autopilot auto-generates only the KLING-CREDIT formats (no cash). Viral / multi-story
    # routes to Seedance ($-capped WaveSpeed) and static images to a carousel — neither should fire silently
    # in the autonomous loop. Flag those for the operator's /recreate (with a real driving video) instead.
    route = R.route({**(job.get("spec") or {}), "format": fmt})
    if route.get("engine") == "seedance" or route.get("lane") == "seedance_storyboard":
        return {"final": None, "format": fmt, "handoff": "seedance",
                "note": "viral/multi-story — recreate manually via /recreate with a driving video (Seedance is $-capped)"}
    if route.get("lane") == "carousel" or "static" in fmt.lower():
        return {"final": None, "format": fmt, "handoff": "carousel",
                "note": "static image — build as a carousel (image lane), not an autopilot video"}
    r = gen_cli.kling_run("image_to_video", _format_prompt(fmt), image=ref,
                          extra={"aspect_ratio": "9:16", "resolution": "1080p"},
                          poll=C.get("kling.poll_seconds", 300))
    outs = r.get("outputs") or []
    if not outs:
        return {"final": None, "format": fmt, "generation_id": r.get("generation_id"), "pending": True}
    raw = finish.download(outs[0], str(ROOT / "outputs" / f"auto_{idx}_{int(time.time())}.mp4"))
    try:
        final = finish.export(raw, "instagram", str(ROOT / "outputs" / f"auto_{idx}_ig.mp4"))
    except Exception:
        final = raw
    S.append_history({"job_id": f"auto_{idx}", "ref": job.get("_candidate", {}).get("url"),
                      "lane": "kling", "final": final, "format_id": job.get("spec", {}).get("format"),
                      "pillar": (job.get("spec") or {}).get("pillar")})
    return {"final": final, "format": fmt}


def _execute_and_report(c: dict) -> dict:
    planned = _planned(c)[: _caps()["reels"]]
    TG.send_message(f"👍 Generating <b>{len(planned)}</b> reel(s) via Kling (membership credits)… a few min each.")
    made = 0
    for i, job in enumerate(planned, 1):
        try:
            res = _make_reel(job, i)
        except Exception as e:
            res = {"final": None, "error": str(e)[:140]}
        if res and res.get("final"):
            made += 1
            TG.send_video(res["final"], caption=f"🎞️ #{i} · {res.get('format', '')} — post-ready. Review &amp; post it yourself.")
        elif res and res.get("pending"):
            TG.send_message(f"⏳ #{i} · {res.get('format', '')} submitted to Kling — will arrive shortly.")
        elif res and res.get("handoff"):
            TG.send_message(f"↪️ #{i} · {res.get('format', '')} — {res.get('note', 'needs the operator recreate path')}")
        else:
            fmt = (job.get("spec") or {}).get("format", "")
            TG.send_message(f"⚠️ #{i} · {fmt} skipped — {((res or {}).get('error') or 'gen returned nothing')[:90]}")
    TG.send_message(f"✅ <b>Autopilot done</b> — {made}/{len(planned)} reel(s) generated + staged. Post the ones you like.")
    return {"status": "executed", "made": made, "planned": len(planned)}


# ---------------- the daily entrypoint ----------------
def run_daily(mode: str | None = None) -> dict:
    mode = (mode or C.get("autopilot.mode", "approval")).lower()
    if not TG.chat_id():
        return {"status": "no_chat_id", "note": "operator must /start the bot (telegram.capture_chat_id)"}
    c = build()
    planned = _planned(c)
    caps = _caps()
    if not planned:
        TG.send_message("🤖 Autopilot: nothing new worth recreating today. Standing by.")
        return {"status": "empty"}
    # gen runs on Kling membership credits (no $), so volume is gated by daily_reel_cap, not a dollar cap.
    if mode == "auto":
        TG.send_message(f"🤖 Autopilot auto-run — {min(len(planned), caps['reels'])} reel(s) on Kling credits. Generating…")
        return _execute_and_report(c)
    TG.send_message(_tg_plan_summary(c),
                    TG.buttons([("✅ Approve all", "ap:approve"), ("❌ Skip today", "ap:skip")]))
    return {"status": "awaiting_approval", "planned": len(planned)}


# ---------------- Telegram button handling ----------------
def on_callback(data: str, cb: dict):
    if data == "ap:approve":
        pend = _load_pending()
        if pend.get("_demo"):
            TG.send_message("✅ Nice — that was a <b>sample</b> to show you the flow (no reels generated, "
                            "nothing spent). Your real plan with actual competitor reels arrives at 9am, "
                            "or just say the word and I'll run one now.")
            return
        TG.send_message("👍 Approved — generating now (a few minutes)…")
        _execute_and_report(pend)
    elif data == "ap:skip":
        TG.send_message("⏭️ Skipped today. I'll bring a fresh plan tomorrow.")


def _welcome(msg):
    TG.send_message(f"👋 <b>Autopilot connected.</b>\nI'll send @{_our_handle()}'s daily reel plan here "
                    f"(mode: <b>{C.get('autopilot.mode', 'approval')}</b>, cap ${_caps()['usd']}/day). "
                    f"You approve with a tap; I generate + stage; you post. I never post for you.")


def serve(rounds: int | None = None):
    """Long-poll for approval taps + auto-onboard the operator. rounds=None = the VPS approval daemon."""
    return TG.poll_callbacks(on_callback, long_poll=30, rounds=rounds, on_start=_welcome)


# ---------------- demo (no research/spend — proves the phone flow) ----------------
def demo_plan() -> dict:
    """Send a SAMPLE plan to Telegram so the operator sees the approve flow, without running research."""
    sample = {"_demo": True, "plan": {"total_estimate": 4.6, "balance": None, "jobs": [
        {"status": "planned", "route": "seedance_keep", "estimate": 2.3, "us_fit": 78,
         "spec": {"format": "talking_head"}, "_candidate": {"multiplier": 6.2}},
        {"status": "planned", "route": "kling_web", "estimate": 0.0, "us_fit": 71,
         "spec": {"format": "get_ready_with_me"}, "_candidate": {"multiplier": 4.1}},
    ]}}
    _save_pending(sample)
    return TG.send_message(_tg_plan_summary(sample),
                           TG.buttons([("✅ Approve all", "ap:approve"), ("❌ Skip today", "ap:skip")]))


if __name__ == "__main__":
    import sys as _s
    cmd = _s.argv[1] if len(_s.argv) > 1 else "run"
    if cmd == "demo":
        print(demo_plan())
    elif cmd == "serve":
        print("polling for approvals... (Ctrl-C to stop)")
        serve(rounds=None)
    else:
        print(run_daily())
