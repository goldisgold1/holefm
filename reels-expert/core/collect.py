"""
/collect — sweep Hole AI's review/output folder, import any finished reels into outputs/collected/,
and log them to history (dedup by source path). Closes the folder-drop loop for reels that Hole AI's
supervisor has already produced (including ones sitting there from before).
"""
from __future__ import annotations
import shutil
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import browser_bridge as B
import state as S

ROOT = Path(__file__).resolve().parent.parent
DEST = ROOT / "outputs" / "collected"


def _collected_sources() -> set:
    return {e.get("source") for e in S.get_history() if e.get("type") == "collected"}


def collect(when_iso: str, prefer: str = "toedit") -> dict:
    """
    Import finished reels from Hole AI review folder. prefer: substring to favor as the 'final'
    (Hole AI bundles have '_toedit' = generated reel, '_original' = source). Returns summary.
    """
    DEST.mkdir(parents=True, exist_ok=True)
    already = _collected_sources()
    found = B.sweep_holeai_review()
    # keep the generated reels (prefer 'toedit'); skip the '_original' source copies
    finals = [p for p in found if prefer in Path(p).name.lower() or "_original" not in Path(p).name.lower()]
    imported = []
    errors = []
    for src in finals:
        if src in already:
            continue
        name = Path(src).name
        dest = DEST / name
        i = 1
        while dest.exists():
            dest = DEST / f"{Path(name).stem}_{i}{Path(name).suffix}"; i += 1
        # IMAGE acquisitions get the Hole AI ISO renoise on import (grain + hash-bust + metadata strip)
        # — the same Post FX carousel slides get. Videos copy through untouched (the video finish chain
        # handles those). config finish_chain.image_post_fx_iso ("" disables).
        import config_loader as C
        iso = C.get("finish_chain.image_post_fx_iso", "ISO 400 (Fine)")
        is_img = Path(src).suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
        fx = False
        if iso and is_img:
            try:
                import finish as F
                dest = dest.with_suffix(".jpg")
                F.image_post_fx(src, str(dest), iso=iso)
                fx = True
            except Exception as e:
                # post-fx failed (corrupt/truncated image, PIL/numpy issue) — DON'T lose the
                # acquisition. Clean up any half-written file and fall back to a plain copy so the
                # reel/image is still imported, and record the miss instead of silently dropping it.
                try:
                    if dest.exists():
                        dest.unlink()
                except Exception:
                    pass
                errors.append({"source": src, "error": str(e)[:120]})
        try:
            if not fx:
                shutil.copyfile(src, dest)
            S.append_history({"type": "collected", "source": src, "final": str(dest),
                              "post_fx": fx, "when": when_iso})
            imported.append(str(dest))
        except Exception as e:
            errors.append({"source": src, "error": str(e)[:120]})
    return {"scanned": len(found), "imported": imported, "skipped_already": len(already),
            "errors": errors, "dest": str(DEST)}


def collect_kling_mc(when_iso: str = "", timeout_ms: int = 120000, finish: bool = True, log=print) -> dict:
    """THE COLLECT PASS for submitted-but-not-downloaded Kling MC reels (audit: 'submitted' work_ids were
    persisted nowhere and stranded forever). Scans history for kling_mc_submitted entries without a matching
    kling_mc_collected, tries download_result on each (short timeout — a reel still rendering just stays
    pending for the next pass), then runs the finish chain (post FX + repurpose + export) on success."""
    import sys as _sys, time as _time
    _sys.path.insert(0, str(ROOT / "core"))
    import kling_mc, state as ST
    when_iso = when_iso or _time.strftime("%Y-%m-%dT%H:%M:%S")
    hist = ST.get_history()
    collected_ids = {e.get("work_id") for e in hist if e.get("type") == "kling_mc_collected" and e.get("work_id")}
    pending = []
    seen = set()
    for e in hist:
        wid = e.get("work_id")
        if e.get("type") == "kling_mc_submitted" and wid and wid not in collected_ids and wid not in seen:
            seen.add(wid)
            pending.append(e)
    log(f"collect_kling_mc: {len(pending)} pending submitted reel(s)")
    got, still = [], []
    for e in pending:
        wid = e["work_id"]
        out_dir = ROOT / "outputs" / (e.get("job_id") or f"kmc_{wid}")
        out_dir.mkdir(parents=True, exist_ok=True)
        try:
            raw = kling_mc.download_result(wid, str(out_dir / "v1_kling_mc.mp4"),
                                           log=log, timeout_ms=timeout_ms, concurrent=True)
        except Exception as ex:
            log(f"  {wid}: download error ({str(ex)[:80]}) — stays pending")
            raw = None
        if not raw:
            still.append(wid)
            continue
        final = raw
        if finish:
            try:
                import pipeline, gen_cli as GC, cost as COST
                final, steps = pipeline._finish_chain(GC.wavespeed(), raw, out_dir, COST.BudgetGuard(),
                                                      {"id": e.get("job_id") or wid}, upscale=False)
                log(f"  {wid}: downloaded + finished -> {final}")
            except Exception as ex:
                log(f"  {wid}: downloaded (finish failed: {str(ex)[:80]}) -> {raw}")
        ST.append_history({"type": "kling_mc_collected", "work_id": wid, "job_id": e.get("job_id"),
                           "final": str(final), "when": when_iso})
        got.append({"work_id": wid, "final": str(final)})
    return {"collected": got, "pending": still, "scanned": len(pending)}


def format_report(res: dict) -> str:
    L = [f"**/collect** — scanned {res['scanned']} files in Hole AI review folder, "
         f"imported {len(res['imported'])} new reel(s) -> {res['dest']}"]
    for p in res["imported"][:20]:
        L.append(f"- {Path(p).name}")
    if not res["imported"]:
        L.append("_(nothing new — all already collected)_")
    return "\n".join(L)


if __name__ == "__main__":
    import time
    print(format_report(collect(time.strftime("%Y-%m-%dT%H:%M:%S"))))
