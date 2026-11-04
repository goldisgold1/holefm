"""
factory — the day's reel-order orchestrator. Turns a plain-language brief ("20 reels today, 3 outfits")
into a PLANNED, costed batch and (on go) runs the whole thing:

  brief -> plan():
    1. resolve N avatar+outfit GROUPS (avatars from the library, outfits from the Outfit folder — or
       auto-pick the strongest faces + a spread of outfits)
    2. pick the SOURCE reels to recreate (the top-performing scanned outliers in Kling-MC formats —
       dancing / talking head / thirst trap — highest multiplier first), N of them
    3. DIVIDE the N reels across the groups (round-robin, e.g. 20 over 3 = 7/7/6)
    4. cost it (outfit refs = free GPT-web; Kling MC = flat membership credits, $0 per reel) — dry, no spend

  plan -> run():
    Phase 1  build each group's REF   (avatar -> native GPT-web outfit change -> identity QC -> state/refs/)
    Phase 2  ensure each group's Kling MC ELEMENT (create-once from the ref, registered per avatar, reused)
    Phase 3  recreate every assigned reel on Kling MC with its group's element -> finish -> stage
    Everything lands in state/ + outputs/ and auto-syncs to the VPS + the partner machine.

The operator just talks: `factory.plan("20 reels, 3 outfits")` -> review the table -> `factory.run(plan)`.
Kling MC is the driver, so the driving videos stay SFW; nothing auto-posts (staged for manual review).
"""
from __future__ import annotations
import re, time
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
sys.path.insert(0, str(ROOT / "clients"))
import config_loader as C
import state as S

# formats that route to Kling Motion Control (the driver-video lane this factory generates on)
MC_FORMATS = ["dancing", "talking_head", "cta_virality", "thirst_trap", "captioned_movement"]


def _noop(_m):
    pass


# ------------------------------ resolving the inputs ------------------------------
def _avatar_library() -> list[str]:
    """Candidate avatar images: the configured avatar library, else the model identity set."""
    for key in ("assets.avatar_library", "assets.model_identity_set"):
        d = C.get(key, "")
        if d and Path(d).is_dir():
            imgs = [str(p) for p in sorted(Path(d).glob("*")) if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")]
            if imgs:
                return imgs
    return []


def _outfit_library() -> list[str]:
    d = C.get("assets.outfit_references", "")
    if d and Path(d).is_dir():
        return [str(p) for p in sorted(Path(d).glob("*")) if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")]
    return []


def _resolve_avatar_img(x: str | None) -> str | None:
    """Accept a full path, or a filename/stem from the avatar library, or a registered avatar_id."""
    if not x:
        return None
    p = Path(str(x))
    if p.is_file():
        return str(p)
    lib = _avatar_library()
    for a in lib:                                     # match by filename or stem (case-insensitive)
        if Path(a).name.lower() == str(x).lower() or Path(a).stem.lower() == str(x).lower():
            return a
    hit = [a for a in lib if str(x).lower() in Path(a).name.lower()]
    return hit[0] if hit else None


def _resolve_outfit_img(x: str | None) -> str | None:
    if not x:
        return None
    p = Path(str(x))
    if p.is_file():
        return str(p)
    lib = _outfit_library()
    for o in lib:
        if Path(o).name.lower() == str(x).lower() or Path(o).stem.lower() == str(x).lower():
            return o
    hit = [o for o in lib if str(x).lower() in Path(o).name.lower()]
    return hit[0] if hit else None


# ------------------------------ KPI assignment (auto-distribute drivers across avatars) ------------------------------
def _avatar_id(spec: str, i: int = 0) -> str:
    """A STABLE avatar id from a path/filename/id — the sanitized stem, so the same avatar always maps to the
    same element in state (create-once, reuse)."""
    stem = Path(str(spec)).stem or f"avatar{i}"
    return re.sub(r"[^a-z0-9_]+", "", stem.lower()) or f"avatar{i}"


def assign(drivers: list[str], avatars: list[str], kpi: int, done=()) -> list[tuple]:
    """Distribute `kpi` reels across `avatars` per the operator's rules:
      - each avatar recreates DIFFERENT driving reels (never the same driver twice for one avatar)
      - every (avatar, driver) combo is unique across the batch
      - per-avatar counts as even as possible; driver usage spread evenly (least-used driver first)
      - combos already in `done` (iterable of (avatar, driver)) are skipped, and counted toward balance
    Returns [(avatar, driver), …]. Never exceeds the distinct combos available."""
    done = set(done)
    M = max(1, len(avatars))
    base, rem = divmod(max(0, kpi), M)
    target = {a: base + (1 if i < rem else 0) for i, a in enumerate(avatars)}
    use = {d: 0 for d in drivers}
    for (_a, d) in done:
        if d in use:
            use[d] += 1
    out = []
    for a in avatars:
        used = {d for (x, d) in done if x == a}
        have = sum(1 for (x, _d) in done if x == a)
        need = max(0, target[a] - have)
        cands = sorted([d for d in drivers if d not in used], key=lambda d: (use[d], drivers.index(d)))
        for d in cands[:need]:
            out.append((a, d)); used.add(d); use[d] += 1
    return out


def plan_kpi(avatars: list[str], drivers: list[str], kpi: int | None = None,
             done=(), premade: bool = True, faceswap: bool = False, captions: bool = False, log=_noop) -> dict:
    """Operator-friendly entry: give AVATARS (paths/stems/ids) + DRIVER reel URLs + a KPI count; the factory
    auto-distributes (each avatar DIFFERENT drivers, spread evenly, unique combos) then plans it — no manual
    order needed. `kpi` defaults to the full matrix (len(avatars)*len(drivers)). `done` = combos already made
    as (avatar_id, driver_url) so re-runs skip finished reels. Returns plan_order's shape + `assignment`/`kpi`."""
    ids, id2spec = [], {}
    for i, spec in enumerate(avatars):
        aid = _avatar_id(spec, i)
        ids.append(aid); id2spec[aid] = spec
    kpi = kpi if kpi is not None else len(ids) * len(drivers)
    pairs = assign(drivers, ids, kpi, done)
    order = []
    for aid in ids:
        reels = [d for (x, d) in pairs if x == aid]
        if reels:
            order.append({"avatar": id2spec[aid], "avatar_id": aid, "reels": reels,
                          "premade": premade, "faceswap": faceswap, "captions": captions})
    plan = plan_order(order, log=log)
    plan["assignment"] = [{"avatar": a, "driver": d} for (a, d) in pairs]
    plan["kpi"] = kpi
    return plan


def plan_order(order: list[dict], log=_noop) -> dict:
    """THE operator-driven path: you hand me the assignment and I plan it — no auto-picking. `order` is a
    list of groups, each: {"avatar": <path|filename|id>, "outfit": <path|filename> (optional),
    "reels": [<instagram reel urls>]}. Each reel is recreated on Kling MC with THAT group's avatar
    faceswapped into the reel's first frame (in the chosen outfit). Nothing is picked for you."""
    groups = []
    for i, g in enumerate(order or [], 1):
        av = _resolve_avatar_img(g.get("avatar"))
        of = _resolve_outfit_img(g.get("outfit"))
        aid = g.get("avatar_id") or re.sub(r"[^a-z0-9_]+", "",
                                           ("g%d_" % i + (Path(av).stem[:12] if av else "model")).lower())
        reels = [{"url": u, "handle": _handle(u), "format": g.get("format")} for u in (g.get("reels") or [])]
        groups.append({"group": i, "avatar_id": aid, "avatar_img": av, "outfit_img": of, "reels": reels,
                       "premade": bool(g.get("premade")), "faceswap": bool(g.get("faceswap")),
                       "captions": bool(g.get("captions")),
                       "edits": g.get("edits") or [],
                       "per_reel_edits": g.get("per_reel_edits") or []})
        if not av:
            log(f"  ⚠ group {i}: avatar '{g.get('avatar')}' not found in the library")
        if g.get("outfit") and not of:
            log(f"  ⚠ group {i}: outfit '{g.get('outfit')}' not found in the Outfit folder")
    total = sum(len(g["reels"]) for g in groups)
    return {
        "mode": "operator", "n_reels": total,
        "groups": [{"group": g["group"], "avatar_id": g["avatar_id"],
                    "avatar": Path(g["avatar_img"]).name if g["avatar_img"] else "(MISSING)",
                    "premade": g["premade"],
                    "outfit": Path(g["outfit_img"]).name if g["outfit_img"] else "(none)",
                    "edits": [e.get("op") for e in g["edits"]],
                    "per_reel_edits": [[e.get("op") for e in pr] for pr in g["per_reel_edits"]],
                    "reels_assigned": len(g["reels"]), "reel_urls": [r["url"] for r in g["reels"]]}
                   for g in groups],
        "lane": "kling_mc",
        "estimate_usd": {"outfit_refs_usd": 0.0, "kling_mc_usd": 0.0, "finish_upscale_usd": round(total * 0.02, 2)},
        "_groups_full": groups,
        "warnings": [f"group {g['group']}: avatar not found" for g in groups if not g["avatar_img"]],
        "ready": total > 0 and all(g["avatar_img"] for g in groups),
    }


def _resolve_groups(n_groups: int, avatars=None, outfits=None) -> list[dict]:
    """N groups, each an {avatar image, outfit image, avatar_id}. Given lists are honored; anything
    missing is auto-filled from the libraries (distinct avatars, a spread of outfits)."""
    av = list(avatars or [])
    of = list(outfits or [])
    if len(av) < n_groups:
        av += [a for a in _avatar_library() if a not in av]
    if len(of) < n_groups:
        of += [o for o in _outfit_library() if o not in of]
    groups = []
    for i in range(n_groups):
        avatar = av[i] if i < len(av) else (av[i % len(av)] if av else None)
        outfit = of[i] if i < len(of) else (of[i % len(of)] if of else None)
        aid = f"day_{i+1}_" + (Path(avatar).stem[:10] if avatar else "model")
        aid = re.sub(r"[^a-zA-Z0-9_]+", "", aid).lower()
        groups.append({"group": i + 1, "avatar_id": aid, "avatar_img": avatar, "outfit_img": outfit})
    return groups


def _pick_source_reels(n: int, fmt: str | None = None) -> list[dict]:
    """The N best source reels to recreate — top-performing scanned outliers in Kling-MC formats,
    highest view-multiplier first, deduped by URL. Only reels with a real driving video/frames on disk."""
    import board_data as B
    mk = B.market()
    want = {"dancing": "Dancing", "talking_head": "Talking Head", "thirst_trap": "Thirst Trap",
            "cta_virality": "Talking Head", "captioned_movement": "Captioned Movement"}
    picks, seen = [], set()
    buckets = mk.get("formats", [])
    if fmt:
        buckets = [b for b in buckets if b.get("name") == want.get(fmt, fmt.title())]
    # round-robin across the hot buckets so the day isn't all one format, best-multiplier first
    pools = [sorted(b.get("embeds", []), key=lambda e: e.get("multiplier") or 0, reverse=True) for b in buckets]
    idx = 0
    while len(picks) < n and any(idx < len(p) for p in pools):
        for p in pools:
            if idx < len(p) and len(picks) < n:
                e = p[idx]
                u = e.get("reel_url") or e.get("url")
                if u and u not in seen:
                    seen.add(u)
                    picks.append({"url": u, "handle": (e.get("handle") or "").lstrip("@"),
                                  "format": e.get("format"), "multiplier": e.get("multiplier")})
        idx += 1
    return picks


# ------------------------------ plan (dry, no spend) ------------------------------
def plan(brief: str | None = None, n_reels: int | None = None, n_groups: int | None = None,
         avatars=None, outfits=None, source_reels=None, fmt: str | None = None) -> dict:
    """Build the day's plan WITHOUT spending: resolve groups, pick + divide source reels, cost it.
    `brief` is plain language ('20 reels today, 3 outfits'); explicit kwargs override what it parses."""
    if brief:
        b = brief.lower()
        m = re.search(r"(\d+)\s*(?:reels?|vids?|videos?)", b)
        if m and n_reels is None:
            n_reels = int(m.group(1))
        m = re.search(r"(\d+)\s*(?:outfits?|avatars?|looks?|groups?)", b)
        if m and n_groups is None:
            n_groups = int(m.group(1))
        for f in MC_FORMATS:
            if f.replace("_", " ") in b or f in b:
                fmt = fmt or f
    n_reels = int(n_reels or 20)
    n_groups = int(n_groups or 3)

    groups = _resolve_groups(n_groups, avatars, outfits)
    reels = ([{"url": u, "handle": _handle(u), "format": fmt} for u in source_reels]
             if source_reels else _pick_source_reels(n_reels, fmt))
    # divide reels round-robin across the groups (20 over 3 -> 7/7/6)
    for g in groups:
        g["reels"] = []
    for i, r in enumerate(reels):
        groups[i % len(groups)]["reels"].append(r)

    have_source = len(reels)
    per = [len(g["reels"]) for g in groups]
    # cost: outfit refs are free (GPT-web), Kling MC gen is flat membership credits ($0/reel), finishing
    # (upscale) is the only $ and it's cents. So the day is ~free beyond membership.
    est = {"outfit_refs_usd": 0.0, "kling_mc_usd": 0.0,
           "finish_upscale_usd": round(have_source * 0.02, 2)}
    return {
        "brief": brief, "n_reels_requested": n_reels, "n_reels_available": have_source,
        "groups": [{"group": g["group"], "avatar_id": g["avatar_id"],
                    "avatar": Path(g["avatar_img"]).name if g["avatar_img"] else None,
                    "outfit": Path(g["outfit_img"]).name if g["outfit_img"] else None,
                    "reels_assigned": len(g["reels"]),
                    "reel_urls": [r["url"] for r in g["reels"]]} for g in groups],
        "division": per, "lane": "kling_mc", "estimate_usd": est,
        "_groups_full": groups,            # internal: carries the resolved image paths for run()
        "warnings": ([] if have_source >= n_reels else
                     [f"only {have_source} suitable source reels are scanned; scan more competitors to reach {n_reels}"]),
        "ready": have_source > 0 and all(g["avatar_img"] and g["outfit_img"] for g in groups),
    }


def _handle(url: str) -> str:
    m = re.search(r"instagram\.com/([^/]+)/(?:reel|p|tv)/", str(url or ""))
    return (m.group(1) if m else "").lstrip("@")


# ------------------------------ run (spends) ------------------------------
def run(plan_obj: dict, dry_run: bool = False, log=print) -> dict:
    """Execute an approved plan: build each group's ref + element, then recreate every assigned reel on
    Kling MC. Returns per-group results. Idempotent per element (create-once, reused). Never posts."""
    import refpic, pipeline, genqueue
    groups = plan_obj.get("_groups_full") or []
    results = {"groups": [], "reels": [], "when": time.strftime("%Y-%m-%dT%H:%M:%S")}
    for g in groups:
        gid, aid = g["group"], g["avatar_id"]
        log(f"── group {gid}  avatar={aid}  premade={bool(g.get('premade'))}  "
            f"edits={len(g.get('edits') or [])}  outfit={Path(g['outfit_img']).name if g.get('outfit_img') else '—'}")
        # Phase 1: build the group's shared REF via the composable edit chain.
        #   - premade avatar  -> start from the avatar image as-is (skip faceswap), apply the edits.
        #   - otherwise       -> build_ref (faceswap + outfit + QC) as the base.
        # A bare `outfit_img` (no explicit edits) is treated as a single outfit edit for convenience.
        edits = list(g.get("edits") or [])
        if g.get("outfit_img") and not any((e.get("op") == "outfit") for e in edits):
            edits = [{"op": "outfit", "ref": g["outfit_img"]}] + edits
        ref_path = None
        if not dry_run:
            try:
                if g.get("premade"):
                    ref_path = g["avatar_img"]
                    if edits:
                        ref_path = refpic.apply_edits(ref_path, edits, log=log)["image"]
                    q = refpic.qc(ref_path, avatar={"id": aid}, log=log)      # still identity-QC the result
                else:
                    fr = refpic.build_ref(g["avatar_img"], avatar={"id": aid},
                                          outfit=None, log=log)               # base faceswap only
                    ref_path = refpic.apply_edits(fr.get("ref_path"), edits, log=log)["image"] if edits else fr.get("ref_path")
            except Exception as e:
                log(f"  ref build failed for group {gid}: {str(e)[:120]}")
        results["groups"].append({"group": gid, "avatar_id": aid, "ref": ref_path, "edits": [e.get("op") for e in edits]})
        # Phase 2+3: recreate each assigned reel on Kling MC with this avatar faceswapped into the reel's
        # FIRST FRAME. per_reel_edits[i] (e.g. a different background per reel) refine THIS reel's ref.
        per_reel = g.get("per_reel_edits") or []
        for i, r in enumerate(g["reels"]):
            code = re.search(r"/(reel|p|tv)/([A-Za-z0-9_-]+)", r["url"])
            jid = f"day_{gid}_{code.group(2) if code else int(time.time())}"
            if dry_run:
                results["reels"].append({"group": gid, "ref_url": r["url"], "status": "planned",
                                         "per_reel_edits": [e.get("op") for e in (per_reel[i] if i < len(per_reel) else [])]})
                continue
            try:
                reel_ref = ref_path or C.get("kling.motion_control.character_reference")
                if i < len(per_reel) and per_reel[i]:                        # per-reel creative variation
                    reel_ref = refpic.apply_edits(reel_ref, per_reel[i], log=log)["image"]
                vid = genqueue._resolve_video({"handle": r.get("handle", ""), "ref_url": r["url"]}, log=log)
                job = {"id": jid, "ref_video": vid, "ref_id": r["url"], "avatar": aid,
                       "identity_img": reel_ref, "spec": {"format": r.get("format") or "dancing"},
                       "faceswap": bool(g.get("faceswap")),   # default False: avatar IS the element (no faceswap)
                       "captions": bool(g.get("captions")),   # default False: captions only when the batch asks
                       "force_lane": "kling_mc"}
                p = pipeline.recreate(job, dry_run=False)
                results["reels"].append({"group": gid, "ref_url": r["url"], "status": p.get("status"),
                                         "work_id": p.get("work_id"),           # audit: was discarded here
                                         "final": (p.get("outputs") or {}).get("final"), "element": p.get("element")})
                log(f"  reel {jid}: {p.get('status')}" + (f" work_id={p.get('work_id')}" if p.get("work_id") else ""))
            except Exception as e:
                results["reels"].append({"group": gid, "ref_url": r["url"], "status": "error", "error": str(e)[:120]})
                log(f"  reel {jid} error: {str(e)[:120]}")
    done = sum(1 for r in results["reels"] if r.get("status") in ("done", "partial"))
    submitted = sum(1 for r in results["reels"] if r.get("status") == "submitted")
    errors = [r for r in results["reels"] if r.get("status") == "error"]
    log(f"✅ factory run: {done} done + {submitted} submitted of {len(results['reels'])} across {len(groups)} groups"
        + (f" · {len(errors)} errors" if errors else ""))
    # PERSIST THE FULL RUN (audit: failures were swallowed into a returned-but-never-saved dict, and
    # 'submitted' was silently counted as made — the 7/14-15 made:0 days left zero forensic evidence).
    try:
        import json as _json
        logp = ROOT / "state" / "logs" / f"factory_run_{results['when'].replace(':','-')}.json"
        logp.parent.mkdir(parents=True, exist_ok=True)
        logp.write_text(_json.dumps(results, indent=1, default=str), encoding="utf-8")
    except Exception:
        pass
    S.append_history({"type": "factory_day", "requested": plan_obj.get("n_reels_requested"),
                      "groups": len(groups), "made": done, "submitted": submitted,
                      "errors": [f"{e.get('ref_url','')[-30:]}: {e.get('error','')[:60]}" for e in errors[:10]],
                      "dry_run": dry_run, "when": results["when"]})
    results["made"] = done
    results["submitted"] = submitted
    return results


if __name__ == "__main__":
    import json
    pl = plan(" ".join(sys.argv[1:]) or "20 reels, 3 outfits")
    pl.pop("_groups_full", None)
    print(json.dumps(pl, indent=2))
