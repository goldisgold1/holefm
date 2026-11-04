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
        "music", "clip_s", "proxy", "reason", "alert", "final_screen", "screen")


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


def plan(slot: int, day: str | None = None) -> dict:
    s = RPL.settings()
    d0 = date.fromisoformat(day) if day else datetime.now(RPL.NY).date()
    held = RPL.hold()
    acc = RPL.accounts()
    targets = [{**a, "platform": "instagram"} for a in acc["instagram_stories"]] + \
              [{**a, "platform": "facebook"} for a in acc["facebook"]]
    st = RPL._read()
    masters = sorted(st["story_masters"].items(), key=lambda kv: kv[1]["added_at"])
    hhmm = s["story_times_ny"][(slot - 1) % len(s["story_times_ny"])]
    cta = slot == s["cta_slot"]
    rows = []
    for a in targets:
        key = f"{a['id']}|{d0.isoformat()}|{slot}"
        row = {"key": key, "account": a["id"], "label": a["label"], "platform": a["platform"], "slot": slot,
               "at": RPL._slot_time(d0, hhmm), "cta": cta, "link": a.get("link") if cta else None, "file": None}
        have = (st.get("stories") or {}).get(key) or {}
        if have.get("file") and Path(have["file"]).is_file():
            row["file"] = have["file"]
        elif not held:
            used = {r.get("master") for r in (st.get("stories") or {}).values() if r.get("account") == a["id"]}
            master = RPL.pick_master(masters, used, cta)   # v194: CTA masters go to the CTA slot
            if master:
                m = RPL.RP.make(Path(st["story_masters"][master]["file"]), a["id"],
                                RPL.MEDIA / "stories" / RPL.RP._slug(a["id"]), strength=s["strength"],
                                log=RPL.LOG.parent / "repurpose.log.jsonl")
                if m["ok"]:
                    RPL._set("stories", key, account=a["id"], master=master, file=m["file"], status="ready_pixel",
                             at=row["at"], channel="pixel")
                    row["file"] = m["file"]
                    row["cta_box"] = st["story_masters"][master].get("cta_box") if cta else None   # v194
            else:
                row["blocker"] = "no prepared Story left for this account (Story creator)"
        rows.append(row)
    return {"day": d0.isoformat(), "slot": slot, "at_ny": hhmm, "cta_slot": s["cta_slot"], "hold": held, "slots": rows}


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
    if live:
        import stories as S
        S.posted_step(row["account"], 1, by="pixel-story-poster", day=row.get("day"))
        RPL._set("stories", row["key"], account=row["account"], status="published", channel="pixel",
                 story_id=row["story_id"], posted_at=row.get("posted_at"), link_sticker=row["link_sticker"])
    try:
        RPL.event(f"pipe-stories-{row.get('day') or RPL._ny_day()}", "activity",
                  f"{row['account']}: Story slot {row.get('slot')} {'POSTED' if live else row.get('status')}"
                  f"{' (dry run)' if row.get('dry_run') else ''}; link sticker {'yes' if row['link_sticker'] else 'no'}",
                  stage="pixel-story")
    except Exception:  # noqa: BLE001  (event stream is best effort)
        pass
    return {"saved": row["story_id"], "counted": live}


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
