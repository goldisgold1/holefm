"""post_signals (ap1129 BE, read-only): per-post signal guides read next to views (R-REEL-SIGNALS, filed Nov 29, pending until it binds
Mon Nov 30 06:00 ICT) and the one plain "why" line for a post that got low views. Nothing here judges a post: the guides explain,
they never pass or fail (the test chain and R-KPI-GUIDE judge).

Where each reading comes from (MEASURED Nov 28):
  views, reach, sends (shares), saves, average watch time, video length -> the publisher's numbers in state/my_reels/<profile>.json
  profile visits, follows, US share                                     -> the phone's per-Reel reads, state/pixel_reads/*.json
                                                                           (one file, Nov 7; the phone has sent nothing for 17 days)
  replays, non-follower share of reach                                  -> read by nothing today (None = "not read yet")
The publisher reports profileViews 0 and completionRate 0 on every one of 133 posts and follows None: those three are never used.
Missing data is None and shows "not read yet", never 0.

"Low" and "good" for reach and watch time mean below / at-or-above that account's own 30-day median (GUESS: the rule gives no
number for them; to be reset from real readings). Guides are the rule's numbers, copied as written.
One reader, no writer: this module never writes a file.
"""
from __future__ import annotations

import json
import os
import statistics
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = Path(os.environ.get("POST_SIGNALS_STATE_DIR") or ROOT / "state")
NOT_READ = "not read yet"
RULE = "R-REEL-SIGNALS"

# key, plain label, low guide, high guide, unit. Copied from the rule text; owner may reset them from our own readings.
GUIDES = [
    ("sends", "Sends", 5, None, "per 1,000 reach"),
    ("saves", "Saves", 10, None, "per 1,000 reach"),
    ("visits", "Profile visits", 20, 40, "per 1,000 reach"),
    ("follows", "Follows", 8, 15, "% of profile visits"),
    ("nonfollower", "Non-followers", 60, None, "% of reach"),
    ("watch", "Watch time", None, None, "seconds, vs her usual"),
    ("replays", "Replays", None, None, "vs her usual"),
]
COO_HIDDEN = {"visits", "follows"}   # profile visits per reach is the look's fit number: Elle sees no positioning numbers
WINDOW_DAYS = 30
MIN_BASE = 3


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _ts(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def per_k(n, reach):
    n, reach = _num(n), _num(reach)
    if n is None or not reach:
        return None
    return round(1000.0 * n / reach, 1)


def readings(m: dict | None, phone: dict | None) -> dict:
    """One post's readings from the publisher's metrics + the phone's row. None = not read."""
    m, phone = m or {}, phone or {}
    ms = _num(m.get("igReelsAvgWatchTime"))
    return {"views": _num(m.get("views")), "reach": _num(m.get("reach")),
            "sends": _num(m.get("shares")), "saves": _num(m.get("saves")),
            "watch_s": (int(ms / 100 + 0.5) / 10) if ms else None, "duration_s": _num(m.get("videoDurationSeconds")),
            "replays": _num(phone.get("replays")), "nonfollower_pct": _num(phone.get("nonfollower_pct")),
            "visits": _num(phone.get("profile_visits")), "follows": _num(phone.get("follows")),
            "us_pct": _num(phone.get("us_pct"))}


def _state(v, lo, hi):
    if v is None:
        return "not read"
    if lo is not None and v < lo:
        return "under"
    if hi is not None and v > hi:
        return "over"
    return "meets"


def against_guides(r: dict, base: dict | None = None, person: str | None = "Vincent") -> list:
    base = base or {}
    reach = r.get("reach")
    vals = {"sends": per_k(r.get("sends"), reach), "saves": per_k(r.get("saves"), reach), "visits": per_k(r.get("visits"), reach),
            "follows": (round(100.0 * r["follows"] / r["visits"], 1) if r.get("follows") is not None and r.get("visits") else None),
            "nonfollower": r.get("nonfollower_pct"), "watch": r.get("watch_s"), "replays": r.get("replays")}
    out = []
    for key, label, lo, hi, unit in GUIDES:
        if person == "Elle" and key in COO_HIDDEN:
            continue
        v = vals[key]
        if key in ("watch", "replays"):
            b = base.get("watch_s" if key == "watch" else "replays")
            st = "not read" if v is None else "no usual yet" if b is None else ("meets" if v >= b else "under")
            out.append({"key": key, "label": label, "value": v, "guide": None, "usual": b, "unit": unit, "state": st})
            continue
        out.append({"key": key, "label": label, "value": v, "guide": [lo, hi], "unit": unit, "state": _state(v, lo, hi)})
    return out


def why(r: dict, base: dict | None) -> dict:
    """The one plain line: why this post got low views. Three patterns from the rule; anything unreadable says so."""
    base = base or {}
    reach, watch, br, bw = r.get("reach"), r.get("watch_s"), base.get("reach"), base.get("watch_s")
    if reach is None or br is None:
        return {"pattern": NOT_READ, "line": "reach not read yet" if reach is None else "her usual reach not read yet (under 3 posts)"}
    if reach >= br:
        return {"pattern": "held up", "line": "reach at or above her usual · nothing to explain"}
    if watch is None or bw is None:
        return {"pattern": NOT_READ, "line": "low reach · watch time not read yet"}
    if watch < bw:
        return {"pattern": "hook", "line": "the hook: low reach and short watch time, people swipe away at the start"}
    rp, brp, sends = r.get("replays"), base.get("replays"), per_k(r.get("sends"), reach)
    if rp is not None and (rp == 0 or (brp is not None and rp < brp)):
        return {"pattern": "payoff", "line": "the payoff: they watch it through but do not replay it"}
    if sends is not None and sends < GUIDES[0][2]:
        return {"pattern": "nothing to point out", "line": "nothing to point out: good watch time, but few send it to anyone"
                + (" (replays not read yet)" if rp is None else "")}
    if rp is None and sends is None:
        return {"pattern": NOT_READ, "line": "good watch time · replays and sends not read yet"}
    return {"pattern": "no clear reason", "line": "good watch time, replays and sends · no clear reason in the readings"}


def _canon(u) -> str:
    u = str(u or "").split("?")[0].rstrip("/")
    return u.replace("://instagram.com", "://www.instagram.com").lower()


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def phone_rows(state_dir: Path) -> dict:
    """Newest phone row per Reel url (files sorted by name: <test>-<YYYYmmdd-HHMMSS>.json, newest wins)."""
    out = {}
    d = Path(state_dir) / "pixel_reads"
    for f in sorted(d.glob("*.json")) if d.is_dir() else []:
        for row in (_load(f, {}) or {}).get("rows") or []:
            if isinstance(row, dict) and row.get("reel_url"):
                out[_canon(row["reel_url"])] = row
    return out


def _base(rs: list, now: datetime) -> dict:
    win = [x for x in rs if x["at"] and now - x["at"] <= timedelta(days=WINDOW_DAYS)]
    def med(k):
        v = [x["r"][k] for x in win if x["r"].get(k) is not None]
        return statistics.median(v) if len(v) >= MIN_BASE else None
    return {"reach": med("reach"), "watch_s": med("watch_s"), "replays": med("replays"), "views": med("views"), "n": len(win)}


def model_posts(accounts: list, state_dir: Path | None = None, now: datetime | None = None, n: int = 6, person: str | None = "Vincent") -> dict:
    """accounts = [{profile_id, handle}] of one model. Returns her latest n posts across accounts with readings, guides and the
    why line, plus per account its usual (30-day medians) and whether anything was read."""
    sd = Path(state_dir or STATE)
    now = now or datetime.now(timezone.utc)
    phone = phone_rows(sd)
    posts, accs = [], []
    for a in accounts or []:
        doc = _load(sd / "my_reels" / f"{a.get('profile_id')}.json", None)
        reels = (doc or {}).get("reels") or []
        rs = []
        for x in reels:
            if not isinstance(x, dict) or str(x.get("media_type") or "video") not in ("video", "reel", "reels"):
                continue
            r = readings(x.get("metrics"), phone.get(_canon(x.get("url"))))
            rs.append({"x": x, "r": r, "at": _ts(x.get("published_at"))})
        base = _base(rs, now)
        accs.append({"profile_id": a.get("profile_id"), "handle": a.get("handle"), "base": base,
                     "state": "read" if rs else NOT_READ, "read_at": (doc or {}).get("updated_at")})
        for e in rs:
            posts.append({"handle": a.get("handle"), "profile_id": a.get("profile_id"), "url": e["x"].get("url"),
                          "thumb": e["x"].get("thumbnail_url") or None, "published_at": e["x"].get("published_at"), "_at": e["at"],
                          "readings": r_for(e["r"], person), "guides": against_guides(e["r"], base, person), "why": why(e["r"], base)})
    posts.sort(key=lambda p: p["_at"] or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    for p in posts:
        p.pop("_at", None)
    never = [g[1] for g in GUIDES if g[0] in ("replays", "nonfollower")]
    return {"rule": RULE, "posts": posts[:n], "accounts": accs, "never_read": never,
            "phone_rows": len(phone), "person": person}


def r_for(r: dict, person) -> dict:
    if person == "Elle":
        return {k: v for k, v in r.items() if k not in ("visits", "follows")}
    return r


def live(mid: str, person: str | None = "Vincent", n: int = 6) -> dict:
    """Read-only live feed for one model (instagram accounts on record for her)."""
    import sys
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import models as M
    md = M.load()
    accs = [{"profile_id": a["profile_id"], "handle": str(a.get("handle") or "").lstrip("@")} for a in M.accounts(md)
            if a.get("model") == mid and a.get("platform") == "instagram"]
    return dict(model_posts(accs, n=n, person=person), model=mid)


# ------------------------------------------------------------------ read route (ships OFF; not registered in the dashboard)
SWITCH = STATE / "birdseye_signals.json"   # {"on": true} turns the read route on; missing or unreadable = OFF


def _switch_on(path=None) -> bool:
    try:
        return bool(json.loads(Path(path or SWITCH).read_text(encoding="utf-8")).get("on"))
    except (OSError, ValueError, AttributeError):
        return False


def api_get(q: dict, person, switch_path=None) -> tuple[dict, int]:
    """GET ?model=M1 for Vincent or Elle. Read-only. OFF until the switch file says on (and the lead registers the route)."""
    if not _switch_on(switch_path):
        return {"ok": False, "off": True, "error": "switched off"}, 404
    if person not in ("Vincent", "Elle"):
        return {"ok": False, "error": "Sign in as Vincent or Elle."}, 403
    mid = (q or {}).get("model")
    mid = str((mid[0] if isinstance(mid, list) and mid else mid) or "")
    if not mid:
        return {"ok": False, "error": "model missing"}, 400
    return dict(live(mid, person), ok=True), 200


if __name__ == "__main__":
    import sys
    print(json.dumps(live(sys.argv[1] if len(sys.argv) > 1 else "M1"), indent=1, default=str)[:6000])
