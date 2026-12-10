"""COO HUD plan Task 20 (Nov 22): server side of the phone carousel poster (R-PHONE-PUBLISH update, R-MUSIC-LIST).

Vincent Nov 22: "nah carousel posting is still phone automation cause wwe gotta pick music".
Zernio cannot carry music on a carousel (docs.zernio.com: audioConfiguration is Reels only; carousels are rejected with it),
so every carousel posts from the Pixel (PC: .holefm/pixel_reader/carousel_poster.py), with a named track from
core/music_list.py. Same shape as core/pixel_stories.py.

The gate does not move: a carousel is still queued through carousel_post.enqueue() (check(): BOTH files, COO OK, the
Analyst's audit, pace, eligible accounts ticked at review, alerts, caption) and check() runs again here when the phone asks
for its plan. While R-PHONE-PUBLISH is live, carousel_post.run() leaves queued carousels for the phone and never sends one
to Zernio (that path stays in the code, unused).

  python3 core/pixel_carousels.py plan [--day YYYY-MM-DD]
        queued carousels due now (scheduled_for empty or within 20 min): account, its media tool BOTH slides in order, the
        caption, the music pick for that account and day (None = the phone uses a trending track), or the blocker.
  python3 core/pixel_carousels.py record < JSON
        one phone result -> state/pixel_carousel_posts.json. status "posting" (just before the Share tap) holds the post
        (phone_posting, never planned again); "posted" (live) publishes it once in carousel_posts.json, links it to its
        carousel Test and sends found / not found to the music list; "unclear" leaves it on phone_posting for Elle.
  python3 core/pixel_carousels.py list [--day YYYY-MM-DD]

carq-1201 (Dec 1): a grid post (queued by core/carousel_autoqueue.py when its Test is closed) goes to the gate as grid=True for its
own account and is never linked to a Test; a Test that closed while its carousel waited is not linked either (the post becomes a
grid post). R-CAROUSEL-PACE at post time: the plan gives the phone at most ONE carousel per account per New York day (earliest
slot first), and a carousel whose slot passed more than LATE ago (the phone was off) waits for the next 6:45 pm New York window,
where its 20-minute gap is checked again, so a backlog never posts together or at a random hour.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "core"), str(ROOT)]
import carousel_post as CP  # noqa: E402
import post_switch as PS  # noqa: E402  launch1202 PH: the one posting switch (pause, Stop all, account status guard)

STORE = ROOT / "state" / "pixel_carousel_posts.json"
NY = ZoneInfo("America/New_York")
AHEAD = timedelta(minutes=20)
LATE = timedelta(hours=1)   # carq-1201: a slot missed by more than this waits for the next 6:45 pm New York (R-CAROUSEL-PACE)
KEEP = ("key", "request_id", "account", "day", "device_user", "dry_run", "status", "posted_at", "post_url", "music",
        "music_id", "music_found", "music_by", "slides_n", "proxy", "reason", "alert", "final_screen", "screen")
LIVE_STATES = ("posting", "posted", "unclear")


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
    fd, tmp = tempfile.mkstemp(dir=str(STORE.parent), prefix=".pixel_carousel_posts.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    os.replace(tmp, STORE)


def _phone() -> bool:
    try:
        import publish_route as PR
        return PR.live() and PR.route("carousel") == "phone"
    except Exception:  # noqa: BLE001
        return False


def _model(job_id: str | None) -> str | None:
    try:
        import model_iso as MI
        return MI.job_model(job_id)
    except Exception:  # noqa: BLE001
        return None


def _steering(job_id: str | None, request_id: str | None = None) -> dict:
    """Bird's-Eye Cockpit v2 per-carousel steering overrides (preset_music, preset_caption)."""
    try:
        import birdseye_cockpit as BC
        return BC.get_carousel_steering(job_id=job_id, request_id=request_id) or {}
    except Exception:  # noqa: BLE001
        return {}


def _music(account: str, day: str, model: str | None, *, post: dict | None = None,
           job: dict | None = None, steering: dict | None = None) -> dict | None:
    """R-MUSIC-LIST + Cockpit v2: per-carousel preset_music takes priority FIRST (source='carousel_preset'),
    before falling back to core/music_list.py; None = the phone picks a trending track."""
    st = steering if steering is not None else (_steering((post or {}).get("job_id"), (post or {}).get("request_id")) if post else {})
    preset = ""
    artist = ""
    for src in (st or {}, post or {}, job or {}):
        if isinstance(src, dict) and str(src.get("preset_music") or "").strip():
            preset = str(src.get("preset_music")).strip()
            artist = str(src.get("preset_music_artist") or "").strip()
            break
    if preset:
        out = {"track": preset, "source": "carousel_preset"}
        if artist:
            out["artist"] = artist
        return out
    try:
        import music_list as ML
        return ML.pick("carousel", account, day, model)
    except Exception:  # noqa: BLE001
        return None


def slot_window(now: datetime) -> bool:
    """carq-1201: True from AHEAD before to LATE after the carousel slot of this New York day (carousel_flow RULES slot_ny,
    6:45 pm)."""
    try:
        import carousel_flow as CF
        h, m = (int(x) for x in str(CF.RULES.get("slot_ny") or "18:45").split(":"))
    except Exception:  # noqa: BLE001  the rule's own default
        h, m = 18, 45
    ny = now.astimezone(NY)
    base = ny.replace(hour=h, minute=m, second=0, microsecond=0)
    return base - AHEAD <= ny <= base + LATE


def _open(test: dict) -> bool:
    """carq-1201: carousel_autoqueue.test_open, the one definition of an open carousel Test; unreadable = open (the old way)."""
    try:
        import carousel_autoqueue as CAQ
        return CAQ.test_open(test)
    except Exception:  # noqa: BLE001
        return True


def posted_today(posts: list, day) -> set:
    """carq-1201, R-CAROUSEL-PACE: the accounts that already have a carousel posted, or being posted, this New York day."""
    out = set()
    for p in posts or []:
        if p.get("status") not in ("phone_posting", "uploading", "sent", "published"):
            continue
        for k in ("phone_started_at", "published_at", "sent_at"):
            t = CP._when(p.get(k))
            if t and t.astimezone(NY).date() == day:
                out.add(p.get("profile_id"))
                break
    return out


def _slot(p: dict) -> datetime:
    return CP._when(p.get("scheduled_for")) or datetime.min.replace(tzinfo=timezone.utc)


def plan(day: str | None = None, now: datetime | None = None, ready: dict | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    d0 = day or now.astimezone(NY).date().isoformat()
    if not _phone():
        return {"day": d0, "rows": [], "route": "zernio: R-PHONE-PUBLISH is not live yet (carousel_post.run sends them)"}
    rows = []
    posts = CP._read()["posts"]
    busy = posted_today(posts, now.astimezone(NY).date())   # carq-1201, R-CAROUSEL-PACE: one carousel a New York day per account
    for p in sorted((x for x in posts if x.get("status") == "queued"), key=_slot):   # earliest slot first
        at = CP._when(p.get("scheduled_for"))
        if at and at > now + AHEAD:
            continue
        late = bool(at and at < now - LATE)   # carq-1201: its slot passed while the phone was off
        if late and not slot_window(now):
            continue                          # it waits for the next 6:45 pm New York, never posts at a random hour
        grid = bool(p.get("grid"))   # carq-1201: a grid post has no Test; the gate checks it for the account it was made for
        snap_jobs = ((ready if ready is not None else CP._ready()).get("jobs") or {})
        job_dict = snap_jobs.get(p["job_id"]) if isinstance(snap_jobs, dict) else None
        st = _steering(p.get("job_id"), p.get("request_id"))
        preset_cap = str(st.get("preset_caption") or p.get("preset_caption") or (job_dict or {}).get("preset_caption") or "").strip()
        eff_caption = CP.plain_caption(preset_cap) if preset_cap else (p.get("caption") or "")
        c = CP.check(p["job_id"], p["ec_id"], p.get("test_id") or "", caption=eff_caption, request_id=p["request_id"],
                     ready=ready, grid=grid, account=str(p.get("profile_id") or "") if grid else "")
        # as the Zernio sender: an on-time row's 20-minute gap was checked when it was queued; a late row's is checked now
        blockers = [b for b in c.get("blockers") or [] if late or not b.startswith("slot under")]
        files = list(c.get("both_files") or [])
        acct = c.get("profile_id") or p.get("profile_id")
        sw_ok, sw_why = PS.allowed(acct)   # launch1202 PH (R-STATUS-GUARD, Stop all, pause): a held account gets no slides
        if not sw_ok:
            blockers.insert(0, "posting switch: " + sw_why)
        if not blockers and (not files or len(files) != len(c.get("slides") or [])):
            blockers.append("the media tool BOTH slides are missing (R-MEDIA-BOTH)")
        if not blockers and acct in busy:   # carq-1201: slots that passed while the phone was off never post together
            blockers.append("this account already has its carousel this New York day: the next one waits for tomorrow (R-CAROUSEL-PACE)")
        row = {"key": p["request_id"], "request_id": p["request_id"], "account": acct, "handle": c.get("handle"),
               "job_id": p["job_id"], "ec_id": p["ec_id"], "test_id": p.get("test_id"), "caption": eff_caption,
               "at": p.get("scheduled_for"), "route": "phone", "slides": [], "music": None}
        if preset_cap:
            row["preset_caption"] = preset_cap
        if blockers:
            row["blocker"] = "; ".join(blockers)
        else:
            busy.add(acct)
            row["slides"] = files
            row["music"] = _music(acct, d0, _model(p["job_id"]), post=p, job=job_dict, steering=st)
        rows.append(row)
    return {"day": d0, "rows": rows, "route": "phone"}


def post_row(row: dict) -> dict:
    """The carousel Test's post row for a phone post: id phone:<request_id> (the phone does not read the post link)."""
    return {"ec_id": row["ec_id"], "id": row.get("post_url") or "phone:" + row["request_id"], "post_url": row.get("post_url"),
            "posted_at": row.get("published_at"), "note": "posted by the phone (pixel_carousels) " + row["request_id"]}


def _link(row: dict) -> dict:
    """A live phone carousel becomes a post row on its carousel Test (the 7-day read scores it); never a Reel row."""
    try:
        import carousel_ofm as CO
        S = CP._state()
        test = S.get_campaign(row["test_id"]) or {}
        if not _open(test):   # carq-1201: its Test closed while it waited: a post on her grid, the closed Test is never touched
            return CP._save(row["request_id"], linked=False, grid=True, from_test=row["test_id"], test_id=None,
                            link_skipped="its Test closed before it posted: a post on her grid, the Test untouched")
        metrics = CO.apply_post(test.get("ofm_metrics"), {k: v for k, v in post_row(row).items() if v},
                                stage=CP._stage(test))   # cleanup-1202 R4-3 (F19): one post on Stage A, 6 on a Production window
        S.upsert_campaign({"id": row["test_id"], "ofm_metrics": metrics, "updated": datetime.now().strftime("%Y-%m-%dT%H:%M:%S")})
        return CP._save(row["request_id"], linked=True)
    except Exception as exc:  # noqa: BLE001
        return CP._save(row["request_id"], linked=False, link_error=str(exc)[:300])


def record(rec: dict) -> dict:
    rid = str(rec.get("request_id") or rec.get("key") or "")
    if not rid or not rec.get("account"):
        raise ValueError("request_id and account required")
    post = next((p for p in CP._read()["posts"] if p.get("request_id") == rid), None)
    if not post:
        raise ValueError(f"no queued carousel {rid}")
    if post.get("profile_id") != rec["account"]:
        raise ValueError(f"carousel {rid} is for {post.get('profile_id')}, not {rec['account']}: right carousel, right account")
    status = str(rec.get("status") or "")
    dry = bool(rec.get("dry_run"))
    live = status == "posted" and not dry
    if status == "posting" and not dry:   # launch1202 PH: the last call before the Share tap; a held account backs out
        sw_ok, sw_why = PS.allowed(rec["account"])
        if not sw_ok:
            raise ValueError(f"posting is held for {rec['account']}: {sw_why}: do not tap Share")
    if not dry and status == "posting" and post.get("status") != "queued":
        raise ValueError(f"carousel {rid} is {post.get('status')}, not queued: never post twice")
    if live and post.get("status") not in ("queued", "phone_posting"):
        raise ValueError(f"carousel {rid} is already {post.get('status')}: never post twice")
    row = {k: rec.get(k) for k in KEEP if rec.get(k) is not None}
    row.update(request_id=rid, saved_at=_now(), source="pixel carousel poster")
    d = _read()
    d["posts"].append(row)
    _write(d)
    note = {"status": status, "dry_run": dry, "reason": rec.get("reason") or rec.get("alert"), "at": row["saved_at"]}
    if not dry and status == "posting":
        CP._save(rid, status="phone_posting", channel="phone", phone_started_at=row["saved_at"], phone_last=note)
    elif live:
        done = CP._save(rid, status="published", channel="phone", published_at=rec.get("posted_at") or row["saved_at"],
                        sent_at=rec.get("posted_at") or row["saved_at"], post_url=rec.get("post_url"), music=rec.get("music"),
                        music_id=rec.get("music_id"), music_found=rec.get("music_found"), music_by=rec.get("music_by"),
                        phone_last=note)
        if not done.get("grid"):   # carq-1201: a grid post belongs to no Test
            _link(done)
    else:
        CP._save(rid, phone_last=note)      # dry run / skipped / alert / unclear: the queue state does not move
    out = {"saved": rid, "counted": live}
    if not dry and (status in ("ALERT", "not_logged_in") or (rec.get("alert") and status != "posted")):
        try:   # launch1202 TRIP (C-PO03): a phone alert screen feeds the Stop-all trip (2 accounts within 60 min)
            out["tripped"] = PS.note_checkpoint(rec["account"], "phone carousel poster: " + str(rec.get("alert") or status)[:80])
        except Exception as exc:  # noqa: BLE001  the switch file never breaks a record
            out["trip_error"] = str(exc)[:200]
    if rec.get("music_id") and rec.get("music_found") is not None and status not in ("posting", "unclear"):
        try:
            import music_list as ML
            ML.result(rec["music_id"], rec["account"], rec.get("day") or datetime.now(NY).date().isoformat(),
                      bool(rec["music_found"]), used=live)
        except Exception as exc:  # noqa: BLE001  (the post record is kept either way)
            out["music_error"] = str(exc)[:200]
    return out


def list_posts(day: str | None = None) -> dict:
    posts = _read()["posts"]
    if day:
        posts = [p for p in posts if p.get("day") == day]
    return {"posts": posts, "n": len(posts)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "record", "list"])
    ap.add_argument("--day")
    a = ap.parse_args(argv)
    if a.cmd == "plan":
        out = plan(a.day)
    elif a.cmd == "record":
        out = record(json.loads(sys.stdin.read()))
    else:
        out = list_posts(a.day)
    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
