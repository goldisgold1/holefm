#!/usr/bin/env python3
"""1-Command Multi-Model Go-Live Activator (dry-run by default; writes NOTHING without --apply).

Usage:
  .venv/bin/python scripts/activate_model_live.py --model M2 --account <profile_id> --handle <@handle> \
      [--tg-url https://t.me/+...] [--bridge-page vivian] [--enable-slot-plan] [--apply]
"""
from __future__ import annotations

import argparse
import copy
import json
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/home/admin/reels-expert")
STATE = ROOT / "state"
sys.path.insert(0, str(ROOT / "core"))

import bridge_admin as BA
import models as M
import slot_plan as SP


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _backup(path: Path) -> None:
    if path.exists():
        bak = Path(f"{path}.bak-golive-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}")
        shutil.copy2(path, bak)


def main() -> int:
    ap = argparse.ArgumentParser(description="Activate a premade model (M2+) live in 1 command.")
    ap.add_argument("--model", required=True, help="Model ID (e.g. M2)")
    ap.add_argument("--account", required=True, help="Live Zernio/IG profile_id")
    ap.add_argument("--handle", required=True, help="Instagram @handle")
    ap.add_argument("--tg-url", default="", help="Telegram group/channel invite URL (https://t.me/+...)")
    ap.add_argument("--bridge-page", default="vivian", help="Bridge page_id to bind and enable")
    ap.add_argument("--enable-slot-plan", action="store_true", help="Also flip slot_plan.json on=True for this model")
    ap.add_argument("--apply", action="store_true", help="Actually write changes (omit for safe dry-run)")
    args = ap.parse_args()

    mid = args.model.strip().upper()
    pid = args.account.strip()
    handle = args.handle.strip()
    if not handle.startswith("@"):
        handle = "@" + handle
    dry = not args.apply

    md = M.load()
    if mid not in (md.get("models") or {}):
        print(json.dumps({"ok": False, "error": f"Unknown model {mid}"}))
        return 1

    ident = M.identity(mid)
    if ident is not None and not ident.get("ready"):
        print(json.dumps({"ok": False, "error": f"Model {mid} identity refs not ready", "missing": ident.get("missing")}))
        return 1

    pm_path = STATE / "premade_carousels.json"
    pm_doc = json.loads(pm_path.read_text(encoding="utf-8")) if pm_path.exists() else {"jobs": {}}
    m_jobs = {jid: j for jid, j in (pm_doc.get("jobs") or {}).items() if str((j or {}).get("model") or "").upper() == mid}

    gcode, bcfg = BA.get_config()
    bpage = next((p for p in (bcfg.get("pages") or []) if p.get("id") == args.bridge_page), None) if gcode == 200 else None

    out = {
        "ok": True,
        "dry_run": dry,
        "model": mid,
        "account": pid,
        "handle": handle,
        "identity_ready": True if ident is None else bool(ident.get("ready")),
        "premade_carousels_found": sorted(m_jobs.keys()),
        "bridge_page_found": bool(bpage),
        "bridge_current_rev": bcfg.get("revision") if isinstance(bcfg, dict) else None,
        "enable_slot_plan": bool(args.enable_slot_plan),
    }

    if dry:
        out["would_do"] = [
            f"Bind accounts[{pid}] -> {mid} ({handle}, stage=qualified) and set models[{mid}].status = 'live'",
            f"Update bridge page '{args.bridge_page}': account_id={pid}, enabled=True" + (f", destination_url={args.tg_url}" if args.tg_url else ""),
            f"Assign account={pid} on {len(m_jobs)} premade carousels and register them in state/carousel_ready.json",
            f"slot_plan.json[{mid}].on = True" if args.enable_slot_plan else f"Leave slot_plan.json[{mid}] unchanged (pass --enable-slot-plan to turn on)",
        ]
        print(json.dumps(out, indent=2))
        return 0

    now = _now_iso()
    # 1) Bind IG account + flip model live in state/models.json
    _backup(STATE / "models.json")
    accts = md.setdefault("accounts", {})
    cur_acc = dict(accts.get(pid) or {})
    cur_acc.update({"model": mid, "handle": handle, "stage": "qualified", "bound_at": now, "bound_by": "Vincent"})
    accts[pid] = cur_acc
    M.save(md)
    M.save_model(mid, "Vincent", status="live", **({"destination": args.tg_url} if args.tg_url else {}))

    # 2) Enable Bridge Page
    if bpage is not None:
        bpage = copy.deepcopy(bpage)
        bpage["account_id"] = pid
        bpage["handle"] = handle.lstrip("@")
        bpage["enabled"] = True
        if args.tg_url and bpage.get("links"):
            bpage["links"][0]["destination_url"] = args.tg_url
        bcfg["pages"] = [bpage if p.get("id") == args.bridge_page else p for p in bcfg["pages"]]
        scode, sres = BA.save_config(bcfg)
        if scode != 200:
            raise RuntimeError(f"bridge_admin.save_config failed: {scode} {sres}")
        out["bridge_saved_rev"] = sres.get("revision") if isinstance(sres, dict) else None

    # 3) Stamp account on premade carousels + register in carousel_ready.json
    _backup(pm_path)
    cr_path = STATE / "carousel_ready.json"
    _backup(cr_path)
    cr_doc = json.loads(cr_path.read_text(encoding="utf-8")) if cr_path.exists() else {"at": now, "jobs": {}}
    cr_jobs = cr_doc.setdefault("jobs", {})
    ts_now = time.time()
    for jid, job in m_jobs.items():
        pm_doc["jobs"][jid]["account"] = pid
        pm_doc["jobs"][jid]["updated_at"] = ts_now
        cr_jobs[jid] = {
            "state": "completed",
            "model": mid,
            "account": pid,
            "test_id": None,
            "qa": {"EC-1": "approved"},
            "qa_by": "premade 3-way CEO QA (carousel-god)",
            "updated_at": ts_now,
            "caption": job.get("caption"),
            "preset_caption": job.get("caption"),
            "preset_music": None,
            "title": job.get("title") or jid,
            "slides": job.get("slides") or [],
            "needs_media_both": True,
        }
    pm_path.write_text(json.dumps(pm_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    cr_doc["at"] = now
    cr_path.write_text(json.dumps(cr_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    out["queued_carousels"] = len(m_jobs)

    # 4) Optionally enable slot_plan.json for this model
    if args.enable_slot_plan:
        sp_path = STATE / "slot_plan.json"
        _backup(sp_path)
        sp_doc = json.loads(sp_path.read_text(encoding="utf-8"))
        sp_doc.setdefault("models", {})[mid] = {
            "on": True,
            "by": "Vincent",
            "at": now,
            "words": f"Go-live activation via activate_model_live.py ({handle})",
        }
        sp_path.write_text(json.dumps(sp_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        out["slot_plan_enabled"] = True

    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())