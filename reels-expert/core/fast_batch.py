"""
core/fast_batch.py — the FAST Motion-Control batch runner.

Speed model (measured live 2026-07-16). A fresh MC reel has two slow phases:
  * element creation (AI Multi-Shot) ~2.5-3 min — heavy client work; parallel tabs overlap ~2.7x, BUT 3-way
    on the CPU-only VPS made 2/3 fail AFTER the paid multishot (resource starvation). So cap it at 2-way.
  * generate -> work-id attach ~3.5-6 min — almost pure WAITING on Kling; safe to overlap.

So this runner:
  - creates elements 2-WAY CONCURRENT via genpool's kling_mc lane (cap 2);
  - serializes the Generate click + work-id capture with a shared gen_lock — concurrent tabs share ONE reel
    stream, so "the newest new card is mine" only holds while one tab generates at a time (bounded wait,
    not the old ~5-min per-reel block);
  - downloads 2-WAY CONCURRENT at the end, each fetch UUID-matched to its own card so it can't mis-target.

Target: ~15-20 min for 6 fresh reels, reliably, vs ~40 min fully serial. Elements are reusable, so a re-run
of the same avatars skips creation entirely.
"""
from __future__ import annotations
import sys, os, threading
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, str(Path(__file__).resolve().parent))
import genpool
import kling_mc as KMC
try:
    import browser_scan as BS
except Exception:
    BS = None


def _wids_now():
    """Snapshot the stream's current work-ids — a baseline so a reel whose work-id didn't attach in time can
    still be identified afterwards as a NEW id (not present before the batch)."""
    close, page = KMC._kling_page()
    try:
        KMC.dismiss_popups(page)
        KMC._wait_stream_hydrated(page, 45000)
        KMC._sleep(page, 1500)
        return set(page.evaluate("() => [...document.querySelectorAll('.item-container[data-work-id]')].map(e=>e.getAttribute('data-work-id'))"))
    finally:
        try:
            close()
        except Exception:
            pass


def _resolve_driving(d):
    if d and os.path.exists(str(d)):
        return str(d)
    if BS:
        try:
            return BS.ensure_video(d, log=lambda m: None)
        except Exception:
            return None
    return None


def resolve_element_ref(ref: str) -> str:
    """A direct element ref (operator speed option) may be a Kling element NAME used verbatim
    (e.g. 'day2a-589dff-011190'), OR one of OUR registered avatar ids (e.g. 'day2a') → resolved to its
    element_name. Lets the operator pass whichever they have on hand."""
    if not ref:
        return ref
    try:
        import state as ST
        reg = (ST.element_for(ref) or {}).get("element_name")
        if reg:
            return reg
    except Exception:
        pass
    return ref                       # not a known avatar id -> treat as a literal Kling element name


def run_fast_batch(jobs: list[dict], teeth: str, out_dir: str, log=print,
                   workid_timeout_ms: int = 180000, verify_elements: bool = False) -> list[dict]:
    """jobs: [{'id', 'avatar' (path), 'driving' (ig url or local path),
              'element' | 'reuse_element' (optional)}].
    Returns [{'id','work_id','element','file'}]. generate is lock-serialized; downloads are 2-way and
    UUID-matched. submit=True — this SPENDS generation credits (gated by caller).

    SPEED OPTION — DIRECT ELEMENTS: give a job an `element` (a Kling element id you ALREADY created, or a
    registered avatar id). It's used verbatim → element creation is SKIPPED → straight to submit. This is
    the fastest path (no ~3-min multishot). Only jobs WITHOUT an element fall through to auto-create.
    verify_elements=True: one ZERO-SPEND pre-check that every supplied element id is real + MC-usable
    (facial) before spending, so a typo/deleted id is caught up front instead of failing per-reel."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    gen_lock = threading.Lock()
    import state as ST

    # DIRECT ELEMENTS first: resolve `element`/`reuse_element` (avatar-id OR raw element-name) verbatim.
    for j in jobs:
        ref = j.get("reuse_element") or j.get("element")
        if ref:
            j["reuse_element"] = resolve_element_ref(ref)
            j["_direct"] = True

    # optional zero-spend pre-verify of the supplied ids (one sample upload, search each in the MC dialog)
    if verify_elements:
        direct = [j for j in jobs if j.get("_direct") and j.get("reuse_element")]
        svid = _resolve_driving(direct[0]["driving"]) if direct else None
        sample = next((j for j in direct if j.get("avatar")), None)
        if direct and svid and sample:
            log(f"=== FAST BATCH · verify {len({j['reuse_element'] for j in direct})} supplied element(s) (zero spend) ===")
            try:
                found = KMC.verify_elements_mc([j["reuse_element"] for j in direct], svid, sample["avatar"], log=log)
                for j in direct:
                    if found.get(j["reuse_element"]) is False:
                        log(f"  ⚠ {j['id']}: element '{j['reuse_element']}' not usable in MC — skipping it (pre-spend)")
                        j["_skip"] = True
            except Exception as e:
                log(f"  (element verify skipped: {str(e)[:80]})")

    # PHASE 0 — for jobs with NO direct element: reuse the registry, else PRE-CREATE on the assets page.
    need = []
    for j in jobs:
        if j.get("reuse_element") or j.get("_skip"):
            continue
        reg = (ST.element_for(j["id"]) or {}).get("element_name")
        if reg:
            j["reuse_element"] = reg
        else:
            need.append((j["id"], j["avatar"]))
    if need:
        log(f"=== FAST BATCH · phase 0 · pre-create {len(need)} element(s) on the assets page (serial) ===")
        made = KMC.ensure_elements(need, teeth, log=log)
        for j in jobs:
            if not j.get("reuse_element") and j["id"] in made:
                j["reuse_element"] = made[j["id"]]
    # remember any DIRECT element under its job id, so a later run auto-reuses without re-specifying it
    for j in jobs:
        if j.get("_direct") and j.get("reuse_element") and j.get("id"):
            try:
                if (ST.element_for(j["id"]) or {}).get("element_name") != j["reuse_element"]:
                    ST.register_element(j["id"], j["reuse_element"], __import__("time").strftime("%Y-%m-%dT%H:%M:%S"),
                                        identity_img=str(j.get("avatar") or ""))
            except Exception:
                pass
    missing_el = [j["id"] for j in jobs if not j.get("reuse_element") and not j.get("_skip")]
    if missing_el:
        log(f"  ⚠ no element for {missing_el} — those jobs will fail cleanly (no in-composer creation fallback)")

    baseline = set()
    try:
        baseline = _wids_now()
        log(f"baseline: {len(baseline)} existing reels in the stream")
    except Exception as e:
        log(f"baseline snapshot failed ({e}); work-id resolve will be best-effort")

    def submit_one(job):
        if job.get("_skip"):        # pre-verify said this supplied element isn't MC-usable — don't spend
            return {"id": job["id"], "work_id": None, "element": job.get("reuse_element"),
                    "error": "element not usable in Motion Control (failed pre-verify)"}
        vid = _resolve_driving(job["driving"])
        if not vid:
            return {"id": job["id"], "work_id": None, "element": None, "error": "driving download failed"}
        # AUTO-REUSE from the registry (audit fix): if this job id already paid for an element, use it —
        # a re-run after a partial batch never re-pays the multishot.
        reuse = job.get("reuse_element")
        if not reuse:
            try:
                import state as ST
                reuse = (ST.element_for(job["id"]) or {}).get("element_name") or None
                if reuse:
                    log(f"  [{job['id']}] registry reuse -> {reuse}")
            except Exception:
                pass
        res = KMC.run_motion_control(vid, job["avatar"], teeth, element_name=job["id"],
                                     reuse_element=reuse, submit=True, concurrent=True,
                                     gen_lock=gen_lock, workid_timeout_ms=workid_timeout_ms,
                                     log=lambda m: log(f"  [{job['id']}] {m}"))
        return {"id": job["id"], "work_id": res.get("work_id"), "element": res.get("element")}

    # PHASE 1 — submit: element creation 2-way (genpool kling_mc lane), generate lock-serialized
    log(f"=== FAST BATCH · phase 1 · submit {len(jobs)} (element ×{genpool.lane_cap('kling_mc')} · generate serialized) ===")
    for j in jobs:
        j["lane"] = "kling_mc"
    sub = genpool.run_batch(jobs, submit_one, log=log)
    submitted = [r["result"] for r in sub if r.get("ok") and r.get("result")]

    # PHASE 1.5 — resolve a work-id that didn't attach within the bounded wait, from the stream diff.
    # SAFETY (pipeline audit): positional zip(missing, sorted(new_unclaimed)) mis-assigns when a job spent nothing
    # (element never became ready -> no card, work_id None) yet still occupies a slot, OR when fewer ids have
    # attached than there are missing jobs. Silent mis-assignment posts a reel under the WRONG model. So only
    # auto-resolve the UNAMBIGUOUS 1:1 case; otherwise refuse to guess and leave work_id=None (that reel just
    # isn't downloaded — a missing reel is recoverable; a swapped identity is not).
    missing = [s for s in submitted if not s.get("work_id")]
    if missing:
        try:
            after = _wids_now()
            captured = {s["work_id"] for s in submitted if s.get("work_id")}
            new_unclaimed = sorted(after - baseline - captured)   # ids increase with time -> newest last
            if len(missing) == 1 and len(new_unclaimed) == 1:
                missing[0]["work_id"] = new_unclaimed[0]
                log(f"  resolved {missing[0]['id']} -> {new_unclaimed[0]} (unambiguous 1:1)")
            else:
                log(f"  REFUSING to resolve {len(missing)} missing work-id(s) against {len(new_unclaimed)} "
                    f"unclaimed stream id(s) — ambiguous, will NOT risk a swap. Leaving them un-downloaded: "
                    f"{[s['id'] for s in missing]}")
        except Exception as e:
            log(f"  resolve failed ({e})")

    # PHASE 2 — download 2-way concurrent, each UUID-matched to its own card
    log(f"=== FAST BATCH · phase 2 · download ×{genpool.lane_cap('kling_mc')} (uuid-matched) ===")

    def dl_one(s):
        if not s.get("work_id"):
            log(f"  ✗ {s['id']}: no work-id")
            return {**s, "file": None}
        dst = str(out / (s["id"] + ".mp4"))
        try:                                   # a per-reel failure must NEVER abort the whole download map
            f = KMC.download_result(s["work_id"], dst, concurrent=True, log=lambda m: log(f"  [{s['id']}] {m}"))
        except Exception as e:
            log(f"  ✗ {s['id']} download raised: {str(e)[:90]}")
            f = None
        log(f"  {'✓' if f else '✗'} {s['id']} -> {f}")
        return {**s, "file": f}

    results = []
    with ThreadPoolExecutor(max_workers=genpool.lane_cap("kling_mc")) as ex:
        for r in ex.map(dl_one, submitted):
            results.append(r)
    done = sum(1 for r in results if r.get("file"))
    log(f"=== FAST BATCH done: {done}/{len(jobs)} reels ===")
    return results


def run_direct(pairs: list, teeth: str, out_dir: str, avatar: str | None = None,
               verify: bool = True, log=print, **kw) -> list[dict]:
    """SPEED ENTRYPOINT — submit straight to Motion Control using elements you ALREADY created (no creation).
    pairs: list of {'element' (id/name), 'driving' (video path/url), 'avatar'? (first-frame img), 'id'?}
           or a simple (element, driving) / (element, driving, avatar) tuple.
    `avatar` = a default first-frame image for pairs that don't set their own. verify=True does the one
    zero-spend MC-usability pre-check. SPENDS reel credits (gated by the caller)."""
    jobs = []
    for i, p in enumerate(pairs):
        if isinstance(p, (list, tuple)):
            el, drv = p[0], p[1]
            av = p[2] if len(p) > 2 else avatar
            jid = f"d{i+1}"
        else:
            el, drv, av = p.get("element") or p.get("reuse_element"), p.get("driving"), p.get("avatar") or avatar
            jid = p.get("id") or f"d{i+1}"
        jobs.append({"id": jid, "element": el, "driving": drv, "avatar": av})
    return run_fast_batch(jobs, teeth, out_dir, log=log, verify_elements=verify, **kw)


if __name__ == "__main__":
    # CLI: python -m core.fast_batch direct <teeth> <out_dir> <element>=<driving> [<element>=<driving> ...] [--avatar PATH] [--no-verify]
    import sys
    a = sys.argv[1:]
    if a and a[0] == "direct":
        rest = a[1:]
        avatar = None
        verify = True
        specs = []
        i = 0
        while i < len(rest):
            t = rest[i]
            if t == "--avatar":
                avatar = rest[i + 1]; i += 2; continue
            if t == "--no-verify":
                verify = False; i += 1; continue
            specs.append(t); i += 1
        teeth, out_dir, pair_specs = specs[0], specs[1], specs[2:]
        pairs = []
        for s in pair_specs:
            el, drv = s.split("=", 1)
            pairs.append({"element": el, "driving": drv})
        res = run_direct(pairs, teeth, out_dir, avatar=avatar, verify=verify)
        import json as _j
        print(_j.dumps(res, indent=2, default=str))
    else:
        print("usage: python -m core.fast_batch direct <teeth.jpg> <out_dir> <element>=<driving.mp4> ... "
              "[--avatar first_frame.jpg] [--no-verify]")
