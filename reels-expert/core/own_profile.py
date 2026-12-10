"""own_profile (upbank-1125, Vincent's Nov 25 extra): a daily READ-ONLY snapshot of each of OUR live Instagram accounts' profile,
for the model sheet's profile half (what a man sees when he taps through from a Reel).

What: bio, link, display name, avatar, the grid (any post type, pinned first, 12), highlight covers + titles (20), the Story ring flag.
How: the burner path the Sourcing scrape already uses (core/story_inspo.Burner: AdsPower profiles named *burner* from
core/burner_pool; Scarlett's own browser profile story_inspo.BURNER_FORBIDDEN is refused there). It opens the profile page like a
person, parses the page JSON with core/sourcing.profile_of / profile_side_of, and downloads the pictures (Instagram links expire).
It never logs in, follows, likes, opens a Story or posts; login_required / checkpoint / rate_limited stop the whole run (story_inspo.Stop).
Limits: one snapshot per account per ICT day (TARGET), at most MAX_ACCOUNTS a run, 12 + 20 + 1 pictures an account; picture folders
older than KEEP_DAYS are deleted, the index keeps KEEP_SNAPS snapshots per account (GUESS sizes: ~33 pictures x ~100 KB a day).
Waits (no profile load) while another burner user (Sourcing, Story, carousel scrape) is cooling down, blocked or has the browser open.
Owner of state/own_profiles.json + state/own_profiles/ (this module only). Timer: reels-own-profiles.timer, daily.
profread-1201: after the read, core/profile_setup.sync sets / removes Elle's profile ticks the read can judge (that module owns
the ticks); a failing tick sync never fails the snapshot run, and a test run (FETCH_HOOK) never reaches the live ticks.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import shutil
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))
STATE = Path(os.environ.get("OWN_PROFILE_STATE_DIR") or ROOT / "state")
INDEX = STATE / "own_profiles.json"
LOCK = STATE / ".own_profiles.lock"
IMGS = STATE / "own_profiles"
ICT = timezone(timedelta(hours=7))
MAX_ACCOUNTS = 10       # TARGET: profile loads a run
GRID_N, HL_N = 12, 20
KEEP_DAYS, KEEP_SNAPS = 14, 30
FETCH_HOOK = None       # tests: fn(handle) -> {"objs": [...], "html": str}; may raise story_inspo.Stop
DOWNLOAD_HOOK = None    # tests: fn(url, dest) -> bytes written
TICK_HOOK = None        # tests: fn(reads, now, log) -> dict (profread-1201); unset + FETCH_HOOK set = no tick sync
_SAFE = re.compile(r"^[a-z0-9._]{1,60}$")


def _iso(d: datetime | None = None) -> str:
    return (d or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ict_day(now: datetime) -> str:
    return now.astimezone(ICT).strftime("%Y-%m-%d")


def _load() -> dict:
    try:
        d = json.loads(INDEX.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


@contextmanager
def _locked():
    STATE.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = _load()
        d.setdefault("accounts", {})
        d.setdefault("scraper", {})
        yield d
        tmp = INDEX.with_name(".own_profiles.tmp")
        tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
        os.chmod(tmp, 0o644)
        os.replace(tmp, INDEX)


def norm(h) -> str:
    return str(h or "").strip().lstrip("@").lower()


def live_ig(accounts: list, models: dict) -> list:
    """Pure: Instagram accounts of LIVE models (drafts and Facebook never)."""
    out = []
    for a in accounts or []:
        h = norm(a.get("handle"))
        if a.get("platform") == "instagram" and (models.get(a.get("model")) or {}).get("status") == "live" and _SAFE.match(h):
            out.append({"profile_id": a.get("profile_id"), "handle": h, "model": a.get("model")})
    return out


def accounts_live() -> list:
    import models as M
    d = M.load()
    return live_ig(M.accounts(d), d.get("models") or {})


def burner_wait(now: datetime) -> str | None:
    """Same courtesy as the Sourcing scrape: wait while another burner user is paused, cooling down or has the browser open."""
    if FETCH_HOOK:
        return None
    import sourcing as SO
    import story_inspo as SI
    sc = (SO.load().get("scraper") or {})
    if sc.get("cooldown_until") and now.timestamp() < SO._ts(sc["cooldown_until"]):
        return f"the Sourcing scrape is cooling down until {sc['cooldown_until']}"
    if sc.get("blocked"):
        return "the Sourcing scrape reports the burner blocked"
    other = SO._other_burner_users_paused(now)
    if other:
        return other
    try:
        if SI._burner_busy(SI._profile()):
            return "the burner browser is open elsewhere"
    except RuntimeError as e:   # no burner in AdsPower (never another profile)
        return str(e)
    return None


def _download(br, url: str, dest: Path) -> dict:
    rel = str(dest.relative_to(IMGS))
    if not url:
        return {"file": None, "missing": True}
    try:
        if DOWNLOAD_HOOK:
            DOWNLOAD_HOOK(url, dest)
        else:
            br.download(url, dest)
        return {"file": rel}
    except Exception as e:  # noqa: BLE001  the snapshot is kept; the picture is marked missing
        return {"file": None, "missing": True, "why": f"{type(e).__name__}: {str(e)[:80]}"}


def _avatar(objs, h: str) -> str | None:
    import sourcing as SO
    for o in objs or []:
        for x in SO._walk(o):
            if SO.norm_handle(x.get("username")) == h:
                u = x.get("profile_pic_url_hd") or ((x.get("hd_profile_pic_url_info") or {}).get("url")) or x.get("profile_pic_url")
                if u:
                    return str(u)
    return None


def snapshot(br, h: str, now: datetime) -> dict:
    """One account: page JSON -> snapshot + pictures. Raises story_inspo.Stop on login_required / checkpoint / rate_limited."""
    import sourcing as SO
    if FETCH_HOOK:
        r = FETCH_HOOK(h)
        objs, html = r.get("objs") or [], r.get("html") or ""
    else:
        objs, html = br.goto(f"https://www.instagram.com/{h}/")
        objs = objs + list(br.seen)
    if "Sorry, this page isn't available" in html:
        return {"day": ict_day(now), "at": _iso(now), "error": "profile not found"}
    prof = SO.profile_of(objs, h)
    side = SO.profile_side_of(objs, h, now=now.timestamp())
    day = ict_day(now)
    folder = IMGS / h / day
    grid = []
    for i, g in enumerate((side.get("grid") or [])[:GRID_N]):
        grid.append({"code": g.get("code"), "type": g.get("type"), "pinned": bool(g.get("pinned")),
                     **_download(br, g.get("thumb"), folder / f"grid-{i:02d}-{re.sub(r'[^A-Za-z0-9_-]', '', str(g.get('code')))[:40]}.jpg")})
    hls = []
    for i, x in enumerate((side.get("highlights") or [])[:HL_N]):
        hls.append({"title": x.get("title") or "", **_download(br, x.get("cover"), folder / f"hl-{i:02d}.jpg")})
    av = _download(br, _avatar(objs, h), folder / "avatar.jpg")
    return {"day": day, "at": _iso(now), "bio": prof.get("bio") or "", "link": prof.get("external_url") or "",
            "full_name": prof.get("full_name") or "", "avatar": av, "grid": grid, "pinned": side.get("pinned") or [],
            "highlights": hls, "highlights_count": side.get("highlights_count"), "has_story": bool(side.get("has_story"))}


def _prune(now: datetime) -> int:
    cut = (now.astimezone(ICT) - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
    n = 0
    if IMGS.is_dir():
        for hd in IMGS.iterdir():
            for dd in (hd.iterdir() if hd.is_dir() else []):
                if dd.is_dir() and re.match(r"^\d{4}-\d{2}-\d{2}$", dd.name) and dd.name < cut:
                    shutil.rmtree(dd, ignore_errors=True)
                    n += 1
    return n


def run(now: datetime | None = None, log=print, only: str | None = None, dry: bool = False) -> dict:
    now = now or datetime.now(timezone.utc)
    day = ict_day(now)
    accs = accounts_live()
    if only:
        accs = [a for a in accs if a["handle"] == norm(only)]
    idx = _load()
    due = [a for a in accs if ((idx.get("accounts") or {}).get(a["handle"]) or {}).get("last_day") != day][:MAX_ACCOUNTS]
    out = {"day": day, "due": [a["handle"] for a in due], "read": []}
    if not due:
        out["idle"] = True
        return out
    if dry:
        return out
    w = burner_wait(now)
    if w:
        out["waiting"] = w
        log(f"own profiles: waiting ({w})")
        return out
    import story_inspo as SI

    def go(br):
        for a in due:
            h = a["handle"]
            log(f"own profile @{h}")
            snap = snapshot(br, h, now)
            with _locked() as d:
                row = d["accounts"].setdefault(h, {"handle": h, "profile_id": a["profile_id"], "model": a["model"]})
                row["last_day"], row["last_at"] = day, _iso(now)
                row["snaps"] = ((row.get("snaps") or []) + [snap])[-KEEP_SNAPS:]
                d["scraper"].pop("stopped", None)
            out["read"].append({"handle": h, "grid": len(snap.get("grid") or []), "highlights": len(snap.get("highlights") or []),
                                **({"error": snap["error"]} if snap.get("error") else {})})
            if not FETCH_HOOK:
                SI._pause(20, 60)
    try:
        if FETCH_HOOK:
            go(None)
        else:
            with SI.Burner(log) as br:
                br.home()       # raises Stop("login_required") when the burner is signed out: never logs in
                go(br)
    except Exception as s:  # noqa: BLE001
        if type(s).__name__ != "Stop":
            raise
        out["stopped"] = str(s)
        with _locked() as d:
            d["scraper"]["stopped"] = {"reason": str(s), "at": _iso(now),
                                       "action": "Elle: sign the AdsPower burners back in to Instagram; this snapshot never logs in."}
        log(f"own profiles STOPPED: {s}")
    out["pruned"] = _prune(now)
    with _locked() as d:
        d["scraper"]["last_run_at"] = _iso(now)
    out["ticks"] = _tick_sync(now, log)
    return out


def _tick_sync(now: datetime, log) -> dict | None:
    """profread-1201: Elle's profile ticks follow this read: {profile_id: newest snapshot} -> core/profile_setup.sync_from_reads."""
    reads = {r.get("profile_id"): (r.get("snaps") or [None])[-1] for r in (_load().get("accounts") or {}).values()
             if isinstance(r, dict) and r.get("profile_id")}
    try:
        if TICK_HOOK:
            return TICK_HOOK(reads, now, log)
        if FETCH_HOOK:      # a test run: never live ticks
            return None
        import profile_setup as PS
        return PS.sync_from_reads(reads, now=now, log=log)
    except Exception as e:  # noqa: BLE001  the snapshot is saved; the ticks wait for the next read (logged + in the output)
        why = f"{type(e).__name__}: {str(e)[:160]}"
        log(f"own profiles: tick sync failed ({why})")
        return {"error": why}


def latest(handle: str) -> dict | None:
    row = (_load().get("accounts") or {}).get(norm(handle)) or {}
    snaps = row.get("snaps") or []
    return snaps[-1] if snaps else None


def file_path(rel: str) -> Path | None:
    """The sheet's picture route: only files inside state/own_profiles/ (no '..', no absolute paths)."""
    rel = str(rel or "")
    if not re.match(r"^[a-z0-9._]{1,60}/\d{4}-\d{2}-\d{2}/[A-Za-z0-9_.-]{1,80}\.jpg$", rel):
        return None
    p = (IMGS / rel).resolve()
    try:
        p.relative_to(IMGS.resolve())
    except ValueError:
        return None
    return p


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "show"])
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--only")
    a = ap.parse_args(argv)
    if a.cmd == "show":
        for h, r in sorted((_load().get("accounts") or {}).items()):
            s = (r.get("snaps") or [{}])[-1]
            print(h, r.get("last_day"), "grid", len(s.get("grid") or []), "highlights", len(s.get("highlights") or []), "bio", repr(s.get("bio", ""))[:60])
        return 0
    print(json.dumps(run(dry=a.dry, only=a.only), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
