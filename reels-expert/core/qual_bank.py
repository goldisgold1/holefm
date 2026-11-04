"""v196 Qualification bank (Vincent 2026-10-27 01:05/01:06 ICT, task_v196 B): recycle high-USR Reels to qualify new accounts.

"for qualifcations whenever we have a high USR reels we store that and keep a copy of it so when qualfications come we put it
throguh repurposer at 100% and clean metadata ... we just recycle them to qualify the accounts so we save time instead of
spending credits and money on qualfiying the accounts"

ZERO credits: this module never creates a bridge / Kling / generation / production job. It only copies already-posted
media, runs tools/repurpose.py (strength "maximum" = the app's 100 %: strength_of(1.0) -> "maximum") + meta_clean, and hands
the files to the Publisher on a card. It posts nothing.

Bank criterion (state/qual_bank_settings.json; proposed, owner can edit): a posted Reel from ANY stage whose OWN current
reading has USR >= 30 % (the Qualification usr_target), >= 100 views (min_views), read age >= 48 h (the Qualification read),
traceable US geography (usr_evidence: basis accounts_reached or owner-verified), valid lineage (usr_evidence tracking),
not removed, and an account status that is not flagged. A Reel that later stops passing becomes inactive (kept, unused).
The bank keeps its OWN media copy (/var/lib/qual-bank/<id>/), so archiving the Reel on its account changes nothing here.

  python3 core/qual_bank.py sync [--dry]            evidence -> bank (auto-add / deactivate); the "hook on reads" (timer)
  python3 core/qual_bank.py list                     bank items
  python3 core/qual_bank.py build ACCOUNT [--live]   the qualification batch (dry by default); --live queues it
  python3 core/qual_bank.py process                  run queued adds (media copy) + queued builds (repurpose, card)
Tools (connector): qual_bank_list, qual_bank_add (queues), qual_batch_build (dry_run default true; live = queued).

v228 auto-bank (task_v228; Vincent 2026-10-28 23:06 ICT "performing usr get save to qualifcations folder arrow back to
qualifixatuons u need to make relations like that", 23:12 ICT "Yes" to automatic saving to the Qualification bank):
sync runs on every read that lands (reels-qual-bank.path watches state/usr_library.json = the Analyst's 48 h USR evidence
and state/campaigns.json = the 48 h qualification read) plus the 15-min timer. A Reel whose 48 h read meets the bank
criterion above (rule values unchanged, from state/qual_bank_settings.json) is banked with no hand-add: source account,
cluster, EC and read values. One item per (account, Reel URL): repeated syncs never duplicate. A 48 h qualification read
whose numbers pass but whose USR evidence is missing / unverified is listed as reads_waiting (not banked).
  python3 core/qual_bank.py sync [--dry] [--trigger T]   T = path / timer / backfill / cli
  python3 core/qual_bank.py summary                      bank count + newest (dashboard /api/qual-bank)
"""
from __future__ import annotations

import argparse
import copy
import glob
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "core"), str(ROOT / "tools")]

STORE = ROOT / "state" / "qual_bank.json"
SETTINGS = ROOT / "state" / "qual_bank_settings.json"
MEDIA = Path(os.environ.get("QUAL_BANK_MEDIA", "/var/lib/qual-bank"))
ARTIFACTS = ("/var/lib/dot-bridge/artifacts/*/{rv}-final.mp4", "/home/reels/.dot-bridge/work/*/output/{rv}-final.mp4")
ICT = ZoneInfo("Asia/Bangkok")
DEFAULTS = {
    "usr_min": 30.0, "views_min": 100.0, "read_age_min_h": 48.0,
    "require_verified_geo": True, "require_valid_lineage": True, "require_clean_account": True,
    "strength": "maximum",                    # tools/repurpose.py strength_of(1.0) == "maximum" (the app's 100 %)
    "mode": "design",                         # design = test_design account_qualification (3 ECs x 2); six_ecs = 6 distinct ECs
    "publisher_owner": "publisher",
    "note": "v196 proposed bank criterion; rule values mirror QUALIFICATION_POLICY (usr_target 30, min_views 100, 48 h read).",
}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def settings() -> dict:
    try:
        s = json.loads(SETTINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        s = {}
    return {**DEFAULTS, **{k: v for k, v in s.items() if k in DEFAULTS}}


def _empty() -> dict:
    return {"schema": "qual-bank.v1", "items": {}, "requests": [], "batches": {}, "updated_at": None}


def _read() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and "items" in d else _empty()
    except (OSError, ValueError):
        return _empty()


def _write(d: dict) -> None:
    d["updated_at"] = _now()
    STORE.parent.mkdir(parents=True, exist_ok=True)
    prev = STORE.stat() if STORE.exists() else None
    fd, tmp = tempfile.mkstemp(dir=str(STORE.parent), prefix=".qual_bank-", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    if prev:
        os.chmod(tmp, prev.st_mode & 0o777)
    os.replace(tmp, STORE)       # the hole-mcp-state-acl watcher re-applies the gateway read ACL


def _accounts() -> dict:
    try:
        return {p["id"]: p for p in json.loads((ROOT / "state" / "accounts.json").read_text(encoding="utf-8"))["profiles"]}
    except (OSError, ValueError, KeyError):
        return {}


def _num(v):
    try:
        return None if v in (None, "") else float(v)
    except (TypeError, ValueError):
        return None


def _item_id(profile_id: str, reel_url: str) -> str:
    return "QB-" + hashlib.sha256(f"{profile_id}::{reel_url.rstrip('/')}".encode()).hexdigest()[:12]


# ------------------------------------------------------------------------------------------------ criterion
def criterion(row: dict, accounts: dict | None = None, s: dict | None = None) -> dict:
    """row = usr_evidence.view(entry). Returns {ok, reasons, usr, views, read_age_h}."""
    s = s or settings()
    accounts = accounts if accounts is not None else _accounts()
    r = row.get("current_reading") or {}
    usr, views, age = _num(r.get("us_pct")), _num(r.get("views")), _num(r.get("read_age_hours"))
    reasons = []
    if not r:
        reasons.append("no_reading")
    if usr is None:
        reasons.append("usr_missing")
    elif usr < s["usr_min"]:
        reasons.append("usr_below_%g" % s["usr_min"])
    if views is None or views < s["views_min"]:
        reasons.append("views_below_%g" % s["views_min"])
    if age is None:
        reasons.append("read_age_undeclared")
    elif age < s["read_age_min_h"]:
        reasons.append("read_younger_than_%gh" % s["read_age_min_h"])
    basis = r.get("geo_basis") or "unknown"
    if s["require_verified_geo"] and usr is not None and not (basis == "accounts_reached" or (row.get("review") or {}).get("basis_verified")):
        reasons.append("us_geography_not_traceable")
    if s["require_valid_lineage"] and not (row.get("tracking") or {}).get("valid"):
        reasons.append("lineage_invalid")
    if (row.get("flags") or {}).get("removed"):
        reasons.append("post_removed")
    acct = accounts.get(row.get("profile_id")) or {}
    st = acct.get("account_status") or {}
    if s["require_clean_account"] and ((st.get("value") not in (None, "ok")) or st.get("flags")):
        reasons.append("account_status_not_clean")
    return {"ok": not reasons, "reasons": reasons, "usr": usr, "views": views, "read_age_h": age}


def _evidence_rows() -> list[dict]:
    import usr_evidence as U
    return U.history(limit=100000)["rows"]


def _cards() -> list:
    try:
        return json.loads((ROOT / "state" / "episode_cards.json").read_text(encoding="utf-8")).get("cards") or []
    except (OSError, ValueError):
        return []


def _rv_output(rv_id: str, cards=None) -> dict:
    for c in cards if cards is not None else _cards():
        for v in c.get("variants") or []:
            if isinstance(v, dict) and v.get("id") == rv_id:
                return {"output": v.get("output"), "history": [h.get("output") for h in v.get("output_history") or []],
                        "caption": v.get("caption"), "ec_id": c.get("id")}
    return {}


def find_media(rv_id: str | None, cards=None) -> dict:
    """The original master if it exists (bridge artifact / job output), else the posted copy's URL."""
    if not rv_id or rv_id == "unknown":
        return {"kind": None, "reason": "no RV id on the evidence (imported or hand-recorded post)"}
    for pat in ARTIFACTS:
        hits = sorted(glob.glob(pat.format(rv=rv_id)), key=lambda p: os.path.getmtime(p), reverse=True)
        if hits:
            return {"kind": "master", "path": hits[0]}
    out = _rv_output(rv_id, cards)
    for u in [out.get("output")] + list(out.get("history") or []):
        if isinstance(u, str) and u.startswith("/api/reel-workspace/media/"):
            p = ROOT / "state" / "reel_workspace_media" / u.rsplit("/", 1)[-1]
            if p.is_file():
                return {"kind": "posted_copy", "path": str(p)}
        if isinstance(u, str) and u.startswith("https://"):
            return {"kind": "posted_copy", "url": u}
    return {"kind": None, "reason": "no master or posted file found for " + rv_id}


def _meta(row: dict, cards=None) -> dict:
    ctx = row.get("context") or {}
    r = row.get("current_reading") or {}
    out = _rv_output(ctx.get("rv_id") or "", cards)
    return {"profile_id": row["profile_id"], "account": ctx.get("account"), "reel_url": row["reel_url"],
            "read_captured_at": r.get("captured_at"), "read_source": (r.get("source") or "")[:300] or None,
            "stage": ctx.get("stage"), "test_id": ctx.get("test_id"), "cluster": ctx.get("cluster"),
            "ec_id": ctx.get("ec_id") if ctx.get("ec_id") not in (None, "unknown") else out.get("ec_id"),
            "rv_id": ctx.get("rv_id"), "usr": _num(r.get("us_pct")), "views": _num(r.get("views")),
            "read_age_h": _num(r.get("read_age_hours")), "geo": r.get("geo"), "geo_basis": r.get("geo_basis"),
            "evidence_id": row.get("id"), "reading_id": r.get("id"), "caption": out.get("caption"),
            "audio_note": ((row.get("elements") or {}).get("music") or {}).get("value"),
            "published_at": row.get("published_at")}


# ------------------------------------------------------------------------------------------------ sync / add
def _canon(url: str) -> str:
    return str(url or "").strip().rstrip("/")


def reads_waiting(d: dict, ok_keys: set, s: dict, accts: dict) -> list:
    """v228: 48 h qualification reads (state/campaigns.json, the Analyst's marketing_qualification_read_save) whose numbers
    meet the bank rule but whose Reel is not banked because its USR evidence is missing or does not pass yet."""
    try:
        camps = json.loads((ROOT / "state" / "campaigns.json").read_text(encoding="utf-8")).get("campaigns") or []
    except (OSError, ValueError):
        return []
    out = []
    for camp in camps:
        if camp.get("evidence_domain", "reel") != "reel" or not camp.get("profile_id"):
            continue
        for row in (camp.get("qualification_read") or {}).get("rows") or []:
            usr, views, age = _num(row.get("us_pct")), _num(row.get("views")), _num(row.get("read_age_hours"))
            if row.get("status") == "removed" or not row.get("reel_url"):
                continue
            if usr is None or usr < s["usr_min"] or views is None or views < s["views_min"] or age is None or age < s["read_age_min_h"]:
                continue
            key = (camp["profile_id"], _canon(row["reel_url"]))
            iid = _item_id(*key)
            if key in ok_keys or iid in d["items"]:
                continue
            out.append({"id": iid, "test_id": camp["id"], "n": row.get("n"), "reel_url": key[1], "profile_id": camp["profile_id"],
                        "account": (accts.get(camp["profile_id"]) or {}).get("label"), "usr": usr, "views": views, "read_age_h": age,
                        "why": "USR evidence missing or not passing (record it: marketing_usr_evidence_record, geo_basis accounts_reached)"})
    return out


def sync(dry: bool = False, trigger: str = "cli") -> dict:
    """Auto-add every evidence Reel that passes; deactivate bank items that no longer pass. Manual items keep their state
    unless their numbers drop below the USR / views floor. v228: idempotent (one item per account + Reel URL), records
    who/what banked it, merges into a fresh read of the store right before writing (a hand-add in between is kept)."""
    s, accts, cards = settings(), _accounts(), _cards()
    d = _read()
    rows = _evidence_rows()
    added, deactivated, near, ok_keys = {}, {}, [], set()
    now = _now()
    for row in rows:
        c = criterion(row, accts, s)
        iid = _item_id(row["profile_id"], row["reel_url"])
        have = d["items"].get(iid)
        if c["ok"]:
            ok_keys.add((row["profile_id"], _canon(row["reel_url"])))
        if c["ok"] and not have and iid not in added:
            added[iid] = {"id": iid, **_meta(row, cards), "status": "pending_media", "origin": "auto", "added_at": now,
                          "banked_by": "auto: its 48 h read meets the Qualification-bank rule (v228)", "trigger": trigger,
                          "uses": [], "criterion": c}
        elif have and have.get("status") in ("active", "pending_media"):
            numbers_ok = not [x for x in c["reasons"] if x.startswith(("usr_", "views_", "post_removed"))]
            if (have.get("origin") == "auto" and not c["ok"]) or not numbers_ok:
                deactivated[iid] = c["reasons"]
        if not c["ok"] and c["usr"] is not None and c["usr"] >= s["usr_min"] and (c["views"] or 0) >= s["views_min"]:
            near.append({"id": iid, "reel_url": row["reel_url"], "usr": c["usr"], "views": c["views"], "missing": c["reasons"]})
    waiting = reads_waiting(d, ok_keys, s, accts)
    if not dry:
        d = _read()                                   # fresh copy: keep anything written since (hand-add, media copy)
        for iid, item in added.items():
            if iid in d["items"]:
                continue
            d["items"][iid] = item
            d.setdefault("events", []).append({"at": now, "event": "banked", "id": iid, "trigger": trigger,
                                               "reel_url": item["reel_url"], "account": item.get("account"), "usr": item.get("usr")})
        for iid, reasons in deactivated.items():
            have = d["items"].get(iid)
            if have and have.get("status") in ("active", "pending_media"):
                have.update(status="inactive", inactive_at=now, inactive_reasons=reasons)
                d.setdefault("events", []).append({"at": now, "event": "deactivated", "id": iid, "trigger": trigger, "reasons": reasons})
        d["events"] = (d.get("events") or [])[-200:]
        d["last_sync"] = {"at": now, "trigger": trigger, "evidence_rows": len(rows), "added": sorted(added),
                          "deactivated": sorted(deactivated), "near_misses": len(near), "reads_waiting": waiting[:30]}
        _write(d)
    active = [i for i in d["items"].values() if i.get("status") == "active"]
    return {"dry_run": dry, "trigger": trigger, "evidence_rows": len(rows), "added": sorted(added), "deactivated": sorted(deactivated),
            "bank_active": len(active), "bank_total": len(d["items"]) + (len(added) if dry else 0),
            "near_misses": near, "reads_waiting": waiting,
            "criterion": {k: s[k] for k in ("usr_min", "views_min", "read_age_min_h", "require_verified_geo",
                                            "require_valid_lineage", "require_clean_account")}}


def add(profile_id: str, reel_url: str, *, by: str, owner_instruction: str = "", note: str = "") -> dict:
    """Manual add (queued; the root timer copies the media). Numbers must pass (USR, views, read age); the traceable-geo
    and lineage checks can be waived only with owner_instruction (Vincent's words), which is recorded."""
    s = settings()
    rows = [r for r in _evidence_rows() if r["profile_id"] == profile_id and r["reel_url"].rstrip("/") == reel_url.rstrip("/")]
    if not rows:
        raise LookupError("this Reel has no USR evidence in hole.fm (record its read first)")
    row = rows[0]
    c = criterion(row, None, s)
    hard = [x for x in c["reasons"] if x.startswith(("usr_", "views_", "read_", "no_reading", "post_removed", "account_status"))]
    if hard:
        raise ValueError("not bankable: " + ", ".join(hard))
    soft = [x for x in c["reasons"] if x not in hard]
    if soft and len(owner_instruction.strip()) < 8:
        raise ValueError("needs owner_instruction (Vincent's words) to bank without: " + ", ".join(soft))
    d = _read()
    iid = _item_id(profile_id, reel_url)
    if iid in d["items"] and d["items"][iid].get("status") in ("active", "pending_media"):
        return {"item": d["items"][iid], "already": True}
    d["items"][iid] = {"id": iid, **_meta(row), "status": "pending_media", "origin": "manual", "added_at": _now(),
                       "added_by": by, "owner_instruction": owner_instruction.strip()[:400], "note": note[:400],
                       "waived": soft, "uses": [], "criterion": c}
    _write(d)
    return {"item": d["items"][iid], "already": False}


def _copy_media(item: dict) -> dict:
    m = find_media(item.get("rv_id"))
    if not m.get("kind"):
        item.update(status="media_missing", media_reason=m.get("reason"))
        return item
    dest_dir = MEDIA / item["id"]
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / "master.mp4"
    if m.get("path"):
        shutil.copy2(m["path"], dest)
    else:
        with urllib.request.urlopen(urllib.request.Request(m["url"], headers={"User-Agent": "Mozilla/5.0"}), timeout=300) as r, \
                open(dest, "wb") as f:
            shutil.copyfileobj(r, f)
    h = hashlib.sha256(dest.read_bytes()).hexdigest()
    item.update(status="active", media={"file": str(dest), "kind": m["kind"], "from": m.get("path") or m.get("url"),
                                        "sha256": h, "bytes": dest.stat().st_size, "copied_at": _now()})
    return item


# ------------------------------------------------------------------------------------------------ batch build
def _design() -> dict:
    try:
        q = json.loads((ROOT / "state" / "test_design.json").read_text(encoding="utf-8"))["stages"]["account_qualification"]
        return {"ecs": int(q.get("ecs") or 3), "rvs_per_ec": int(q.get("rvs_per_ec") or 2)}
    except (OSError, ValueError, KeyError, TypeError):
        return {"ecs": 3, "rvs_per_ec": 2}


def _posted_by(account: str, d: dict) -> set:
    """Bank items this account already got (any batch) or posted itself (its own Reels)."""
    used = {iid for iid, it in d["items"].items() if it.get("profile_id") == account}
    for b in d["batches"].get(account, []):
        used |= {p["item_id"] for p in b.get("picks") or []}
    return used


def plan_batch(account: str, d: dict | None = None) -> dict:
    d = d or _read()
    s, design = settings(), _design()
    accts = _accounts()
    blockers = []
    a = accts.get(account)
    if not a:
        blockers.append("account not in the account registry")
    elif a.get("archived") or a.get("discarded"):
        blockers.append("account is archived/discarded")
    mine = _posted_by(account, d)
    pool = [it for it in d["items"].values() if it.get("status") == "active" and it["id"] not in mine
            and (it.get("media") or {}).get("file")]
    other_accounts = lambda it: len({u["account"] for u in it.get("uses") or [] if u.get("account") != account})
    pool.sort(key=lambda it: (other_accounts(it), -(it.get("usr") or 0), it["id"]))
    by_ec: dict[str, list] = {}
    for it in pool:
        by_ec.setdefault(it.get("ec_id") or it["id"], []).append(it)
    picks = []
    if s["mode"] == "six_ecs":
        n = design["ecs"] * design["rvs_per_ec"]
        for ec, items in list(by_ec.items())[:n]:
            picks.append({"item_id": items[0]["id"], "ec_slot": len(picks) + 1, "version": "V1", "copy": 1})
        need = n
    else:
        ecs = sorted(by_ec.items(), key=lambda kv: (min(other_accounts(i) for i in kv[1]), -max(i.get("usr") or 0 for i in kv[1])))
        for slot, (ec, items) in enumerate(ecs[:design["ecs"]], 1):
            for v in range(design["rvs_per_ec"]):
                if v < len(items):
                    picks.append({"item_id": items[v]["id"], "ec_slot": slot, "version": f"V{v + 1}", "copy": 1})
                else:   # one banked Reel only: a second, distinct repurpose of the same one (another seed)
                    picks.append({"item_id": items[0]["id"], "ec_slot": slot, "version": f"V{v + 1}", "copy": v + 1})
        need = design["ecs"] * design["rvs_per_ec"]
        if len(ecs) < design["ecs"]:
            blockers.append(f"bank too small: {len(ecs)} usable EC(s) for this account, the design needs {design['ecs']} "
                            f"(active items {len(pool)})")
    if len(picks) < need and not blockers:
        blockers.append(f"bank too small: {len(picks)} of {need} Reels")
    for p in picks:
        it = d["items"][p["item_id"]]
        p.update(usr=it.get("usr"), views=it.get("views"), ec_id=it.get("ec_id"), source_reel=it.get("reel_url"),
                 source_account=it.get("profile_id"), reused_by_other_accounts=other_accounts(it))
    return {"account": account, "design": design, "mode": s["mode"], "strength": s["strength"],
            "picks": picks, "ok": not blockers, "blockers": blockers, "credits": 0,
            "note": "Zero credits: banked Reels -> repurpose (maximum = 100 %) + meta_clean. No generation or bridge job."}


def batch_build(account: str, *, dry_run: bool = True, by: str = "cli") -> dict:
    d = _read()
    plan = plan_batch(account, d)
    if dry_run or not plan["ok"]:
        return {**plan, "dry_run": True if dry_run else False, "queued": False}
    rid = "QBB-" + hashlib.sha256(f"{account}|{time.time()}".encode()).hexdigest()[:10]
    d["requests"].append({"id": rid, "kind": "build", "account": account, "plan": plan, "by": by, "at": _now(), "status": "queued"})
    for p in plan["picks"]:      # reserve now, so a second account's build prefers other items
        d["items"][p["item_id"]].setdefault("uses", []).append({"account": account, "batch": rid, "at": _now(), "reserved": True})
    _write(d)
    return {**plan, "dry_run": False, "queued": True, "request_id": rid}


def _make_copy(item: dict, account: str, copy_n: int, out_dir: Path, strength: str) -> dict:
    import repurpose as RP
    tag = account if copy_n == 1 else f"{account}.c{copy_n}"
    m = RP.make(Path(item["media"]["file"]), tag, out_dir, strength=strength, log=out_dir / "repurpose.log.jsonl")
    left = RP.leftover(Path(m["file"])) if m.get("ok") else {"error": "make failed"}
    if left:
        raise RuntimeError(f"metadata left on {m.get('file')}: {json.dumps(left)[:300]}")
    return {"file": m["file"], "sha256": hashlib.sha256(Path(m["file"]).read_bytes()).hexdigest(), "seed_tag": tag}


def _run_build(req: dict, d: dict) -> dict:
    s = settings()
    acct, plan = req["account"], req["plan"]
    out_dir = MEDIA / "batches" / acct / req["id"]
    out_dir.mkdir(parents=True, exist_ok=True)
    picks = []
    for p in plan["picks"]:
        c = _make_copy(d["items"][p["item_id"]], acct, p["copy"], out_dir, s["strength"])
        picks.append({**p, **c})
    if len({p["sha256"] for p in picks}) != len(picks):
        raise RuntimeError("two copies in the batch are identical")
    batch = {"id": req["id"], "account": acct, "picks": picks, "made_at": _now(), "strength": s["strength"],
             "design": plan["design"], "credits": 0}
    d["batches"].setdefault(acct, []).append(batch)
    for p in plan["picks"]:
        for u in d["items"][p["item_id"]].get("uses") or []:
            if u.get("batch") == req["id"]:
                u.pop("reserved", None)
    batch["card"] = _publisher_card(batch)
    return batch


def _publisher_card(batch: dict) -> str | None:
    """Hand the 6 to the Publisher: one Weekly-work card (existing qualification schedule / read-age path)."""
    try:
        import work_planning as WP
    except Exception:  # noqa: BLE001
        return None
    lines = [f"{p['version']} EC{p['ec_slot']}: {p['file']} (bank {p['item_id']}, source USR {p.get('usr')}%, {p.get('views'):.0f} views)"
             for p in batch["picks"]]
    patch = {"kind": "custom", "owner": settings()["publisher_owner"], "scheduled_date": datetime.now(ICT).date().isoformat(),
             "title": f"Qualification batch ready: {batch['account']} ({len(batch['picks'])} recycled Reels)"[:200],
             "details": ("Recycled high-USR Reels from the Qualification bank (zero credits): repurposed at 100 % (maximum) + "
                         "metadata cleaned, one unique copy per account. Put them on this account's Qualification Test with the "
                         "usual schedule and read-age declaration (48 h read), captions your own. Do not post them anywhere else.\n"
                         + "\n".join(lines))[:2000], "links": {}}
    for attempt in range(3):
        try:
            r = WP.apply("create", patch=patch, request_id=f"qual-bank-{batch['id']}", reason="v196 qualification bank batch",
                         expected_revision=WP.view(include_all=True)["revision"])
            return r["task"]["id"]
        except WP.WorkPlanningError as exc:
            if getattr(exc, "code", "") == "revision_conflict" and attempt < 2:
                continue
            if getattr(exc, "code", "") == "request_conflict":
                return WP._source_id(f"manual:qual-bank-{batch['id']}")
            raise


def process() -> dict:
    """Root timer: copy media of pending items, run queued builds."""
    d = _read()
    done = []
    for it in d["items"].values():
        if it.get("status") == "pending_media":
            try:
                _copy_media(it)
            except Exception as exc:  # noqa: BLE001
                it.update(status="pending_media", media_error=str(exc)[:200])
            done.append((it["id"], it["status"]))
    for req in d["requests"]:
        if req.get("status") != "queued":
            continue
        try:
            b = _run_build(req, d)
            req.update(status="done", batch=b["id"], done_at=_now())
        except Exception as exc:  # noqa: BLE001
            req.update(status="failed", error=str(exc)[:300], done_at=_now())
        done.append((req["id"], req["status"]))
    _write(d)
    return {"processed": done}


def _counts(d: dict) -> dict:
    out = {}
    for i in d["items"].values():
        k = i.get("status") or "unknown"
        out[k] = out.get(k, 0) + 1
    return out


def _newest(d: dict, n: int = 8) -> list:
    keep = ("id", "status", "origin", "account", "profile_id", "reel_url", "cluster", "ec_id", "rv_id", "test_id", "stage", "usr",
            "views", "read_age_h", "added_at", "trigger", "banked_by")
    items = sorted(d["items"].values(), key=lambda i: i.get("added_at") or "", reverse=True)[:n]
    return [{**{k: i.get(k) for k in keep}, "uses": len(i.get("uses") or [])} for i in items]


def listing(status: str | None = None) -> dict:
    d = _read()
    items = [i for i in d["items"].values() if status in (None, i.get("status"))]
    items.sort(key=lambda i: -(i.get("usr") or 0))
    return {"items": items, "n": len(items), "active": sum(1 for i in d["items"].values() if i.get("status") == "active"),
            "counts": _counts(d), "newest": _newest(d), "last_sync": d.get("last_sync"),
            "requests": d["requests"][-20:], "batches": {k: v[-3:] for k, v in d["batches"].items()}, "settings": settings()}


def summary() -> dict:
    """v228 dashboard card (/api/qual-bank): bank count + newest entries, from the bank store only (fast, read only)."""
    d = _read()
    s = settings()
    c = _counts(d)
    return {"total": len(d["items"]), "active": c.get("active", 0), "counts": c, "newest": _newest(d),
            "last_sync": d.get("last_sync"), "events": (d.get("events") or [])[-10:],
            "batches": sum(len(v) for v in d["batches"].values()),
            "criterion": {k: s[k] for k in ("usr_min", "views_min", "read_age_min_h", "require_verified_geo",
                                            "require_valid_lineage", "require_clean_account")},
            "design": _design(), "updated_at": d.get("updated_at")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["sync", "list", "build", "process", "add", "summary"])
    ap.add_argument("account", nargs="?")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--reel")
    ap.add_argument("--owner-instruction", default="")
    ap.add_argument("--trigger", default="cli", choices=["cli", "path", "timer", "backfill", "sandbox"])
    a = ap.parse_args(argv)
    if a.cmd == "sync":
        out = sync(dry=a.dry, trigger=a.trigger)
    elif a.cmd == "list":
        out = listing()
    elif a.cmd == "summary":
        out = summary()
    elif a.cmd == "build":
        out = batch_build(a.account, dry_run=not a.live)
    elif a.cmd == "add":
        out = add(a.account, a.reel, by="cli", owner_instruction=a.owner_instruction)
    else:
        out = process()
    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
