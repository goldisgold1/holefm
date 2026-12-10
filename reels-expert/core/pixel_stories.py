"""v191 (Vincent 2026-10-26 23:12 ICT "No it run inside pixel"): server side of the Pixel Story poster.

The PC poster (C:/Users/Administrator/.holefm/pixel_reader/story_poster.py) posts IG / FB Stories from inside the apps on
the Pixel (music + link sticker only exist there). This file gives it the plan and keeps the records; it changes nothing
in the v188 pipeline and only calls it.

  python3 core/pixel_stories.py plan --slot N [--day YYYY-MM-DD]
        that NY day's slot N for every Story account (IG Stage B+ and every active FB account, from repost_pipeline.accounts):
        account, platform, NY time, cta (slot == cta_slot), the account's OWN funnel link (only on the CTA slot), and the
        cleaned per-account copy (v188 repurpose + meta_clean). Stories hold ON -> no copy is made, hold returned.
  python3 core/pixel_stories.py record < JSON      one poster result -> state/pixel_story_posts.json (+ bridge event).
        A real post (status posted, dry_run false) also ticks stories.posted_step (+1 for that account/day) and marks the
        v188 slot published, so the Analyst's Stories numbers count it.
  python3 core/pixel_stories.py list [--day YYYY-MM-DD]   records for the Analyst
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "core"), str(ROOT / "tools"), str(ROOT)]
import repost_pipeline as RPL  # noqa: E402

STORE = ROOT / "state" / "pixel_story_posts.json"
KEEP = ("key", "account", "platform", "slot", "day", "device_user", "dry_run", "status", "posted_at", "link_sticker", "url",
        "music", "clip_s", "proxy", "reason", "alert", "final_screen", "screen",
        "music_id", "music_found", "music_by")   # COO HUD Task 19: the named track and whether the phone found it


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {"posts": []}
    except (OSError, ValueError):
        return {"posts": []}


def _write(d: dict) -> None:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(STORE.parent), prefix=".pixel_story_posts.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    os.replace(tmp, STORE)


def _music(account: str, day: str, model: str | None) -> dict | None:
    """R-MUSIC-LIST (COO HUD Task 19): the named track this account uses today; None = the phone picks a trending track."""
    try:
        import music_list as ML
        return ML.pick("story", account, day, model)
    except Exception:  # noqa: BLE001  (no list readable -> trending, as before)
        return None


def sticker_at(box) -> dict | None:
    """storycar-1203: where the phone drops the link sticker = the middle of the source CTA's box label (x, y, w, h as 0-1 of the
    frame, top-left origin; copied from the Story idea's cta label onto the master). No box = None: the phone leaves the sticker
    where Instagram puts it and the record says so."""
    try:
        x, y, w, h = (float(box[k]) for k in "xywh")
    except (TypeError, KeyError, ValueError):
        return None
    if not (0 <= x <= 1 and 0 <= y <= 1 and 0 < w <= 1 and 0 < h <= 1 and x + w <= 1.0001 and y + h <= 1.0001):
        return None
    return {"cx": round(x + w / 2, 4), "cy": round(y + h / 2, 4), "from": "source CTA box"}


def _phone_only() -> bool:
    try:
        import publish_route as PR
        return PR.live()
    except Exception:  # noqa: BLE001
        return False


def _ps():   # postswitch-1123: the one posting switch (pause / Stop all), core/post_switch.py
    try:
        from . import post_switch as PS
    except ImportError:
        import post_switch as PS
    return PS


def plan(slot: int, day: str | None = None) -> dict:
    s = RPL.settings()
    d0 = date.fromisoformat(day) if day else datetime.now(RPL.NY).date()
    held = RPL.hold()
    acc = RPL.accounts()
    targets = [{**a, "platform": "instagram"} for a in acc["instagram_stories"]] + \
              [{**a, "platform": "facebook"} for a in acc["facebook"]]
    st = RPL._read()
    # R-COO-CONTENT-OK + R-MEDIA-BOTH (PC Claude 2026-11-08): only masters whose media tool BOTH version the COO (or Vincent)
    # approved in HoleBot Review -> Stories; each account's copy is made FROM that BOTH file (hold still wins)
    _ready = RPL.story_ready(st)
    masters = _ready["masters"]
    _mmap = dict(masters)
    hhmm = s["story_times_ny"][(slot - 1) % len(s["story_times_ny"])]
    _cta_every = max(1, int(s.get("cta_every_n_days") or 2))
    cta = (slot == s["cta_slot"]) and ((d0.toordinal() % _cta_every) == 0)
    # storycar-1203 (Vincent Dec 3 2026: "Posting is by phone only. Zernio never posts Stories"): every slot is a phone slot.
    rows = []
    for a in targets:
        key = f"{a['id']}|{d0.isoformat()}|{slot}"
        row = {"key": key, "account": a["id"], "label": a["label"], "platform": a["platform"], "slot": slot,
               "at": RPL._slot_time(d0, hhmm), "cta": cta, "link": a.get("link") if cta else None, "file": None,
               "route": "phone", "music": _music(a["id"], d0.isoformat(), a.get("model"))}
        have = (st.get("stories") or {}).get(key) or {}
        if have.get("status") in RPL.POSTED:
            row["blocker"] = f"this slot is already {have.get('status')} (nothing new is made)"
        elif have.get("file") and Path(have["file"]).is_file() and have.get("from_both") \
                and have.get("master") in _mmap and _mmap[have["master"]]["both_sha"] == have["from_both"]:
            row["file"] = have["file"]   # a copy made from the approved BOTH file only (never an older non-BOTH copy)
            if cta:   # storycar-1203: the sticker spot on every CTA row, not only on a fresh copy
                row["cta_box"] = ((st.get("story_masters") or {}).get(have["master"]) or {}).get("cta_box")
        elif not held:
            used = {r.get("master") for r in (st.get("stories") or {}).values() if r.get("account") == a["id"]}
            master = RPL.pick_master(masters, used, cta)   # v194: CTA masters go to the CTA slot
            if master:
                mb = _mmap[master]
                m = RPL.RP.make(Path(mb["both_file"]), a["id"],
                                RPL.MEDIA / "stories" / RPL.RP._slug(a["id"]), strength=s["strength"],
                                log=RPL.LOG.parent / "repurpose.log.jsonl")
                if m["ok"]:
                    import media_gate as MG   # R-MEDIA-BOTH: record the lineage (copy made FROM the BOTH file)
                    MG.record_copy(m["file"], mb["both_sha"], kind="story", master=master, account=a["id"], ref=key, channel="pixel")
                    RPL._set("stories", key, account=a["id"], master=master, file=m["file"], status="ready_pixel",
                             at=row["at"], channel="pixel", from_both=mb["both_sha"])
                    row["file"] = m["file"]
                    row["cta_box"] = st["story_masters"][master].get("cta_box") if cta else None   # v194
            else:
                row["blocker"] = RPL.no_story_msg(_ready)
        if cta:
            row["sticker"] = sticker_at(row.get("cta_box"))
        rows.append(row)
    return {"day": d0.isoformat(), "slot": slot, "at_ny": hhmm, "cta_slot": s["cta_slot"], "hold": held,
            "slots": _ps().gate_rows(rows)}   # postswitch-1123


def record(rec: dict) -> dict:
    if not rec.get("account") or not rec.get("key"):
        raise ValueError("account and key required")
    row = {k: rec.get(k) for k in KEEP if rec.get(k) is not None}
    row["link_sticker"] = bool(rec.get("link_sticker"))
    row["story_id"] = "px-" + hashlib.sha256(f"{rec['key']}|{rec.get('posted_at') or _now()}".encode()).hexdigest()[:16]
    row["saved_at"] = _now()
    row["source"] = "pixel story poster"
    d = _read()
    d["posts"].append(row)
    _write(d)
    live = row.get("status") == "posted" and not row.get("dry_run")
    if not row.get("dry_run") and (row.get("status") in ("ALERT", "not_logged_in") or (rec.get("alert") and row.get("status") != "posted")):
        try:   # launch1202 TRIP (C-PO03): a phone alert screen feeds the Stop-all trip (2 accounts within 60 min)
            _ps().note_checkpoint(row["account"], "phone story poster: " + str(rec.get("alert") or row.get("status"))[:80])
        except Exception:  # noqa: BLE001  the switch file never breaks a record
            pass
    if live:
        import stories as S
        S.posted_step(row["account"], 1, by="pixel-story-poster", day=row.get("day"))
        RPL._set("stories", row["key"], account=row["account"], status="published", channel="pixel",
                 story_id=row["story_id"], posted_at=row.get("posted_at"), link_sticker=row["link_sticker"])
    out = {}
    if rec.get("music_id") and rec.get("music_found") is not None:   # R-MUSIC-LIST: the phone's search answer
        try:
            import music_list as ML
            ML.result(rec["music_id"], row["account"], row.get("day") or RPL._ny_day(), bool(rec["music_found"]), used=live)
        except Exception as exc:  # noqa: BLE001  (the post record is kept either way)
            out["music_error"] = str(exc)[:200]
    try:
        RPL.event(f"pipe-stories-{row.get('day') or RPL._ny_day()}", "activity",
                  f"{row['account']}: Story slot {row.get('slot')} {'POSTED' if live else row.get('status')}"
                  f"{' (dry run)' if row.get('dry_run') else ''}; link sticker {'yes' if row['link_sticker'] else 'no'}",
                  stage="pixel-story")
    except Exception:  # noqa: BLE001  (event stream is best effort)
        pass
    return {"saved": row["story_id"], "counted": live, **out}


def list_posts(day: str | None = None) -> dict:
    posts = _read()["posts"]
    if day:
        posts = [p for p in posts if p.get("day") == day]
    return {"posts": posts, "n": len(posts)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "record", "list"])
    ap.add_argument("--slot", type=int, default=1)
    ap.add_argument("--day")
    a = ap.parse_args(argv)
    if a.cmd == "plan":
        out = plan(a.slot, a.day)
    elif a.cmd == "record":
        out = record(json.loads(sys.stdin.read()))
    else:
        out = list_posts(a.day)
    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
