"""trial_reels (trials-1202, TR-1): the held Trial Reel path. OFF until state/trial_reels.json says {"on": true}.

Vincent: "Umm 2 per productions , the rest are trials" (Nov 4); "6 normal reels per day ( for productions ) and up to 12 trials
reels space out per day" (Nov 17); "trial reel r only unlock when the axcount hit 200 subs" (Nov 28); "12 reel per cluster in
production on the account actually" (Dec 2, the split he is answering now).

- How many a day per account: steer.LIMITS["trial_reels_per_account_day"] (the one home of the number; read, never copied).
- Per-cluster split: ONE value, state/trial_reels.json "per_cluster_day". Default None = today's rule (no split: the account's daily
  number is shared by its clusters). A number caps each cluster's Trial Reels on the account a day, inside the account's number.
- Unlock per account: 200+ followers AND a person's tick that the Trial Reel option shows, through winner_milk.unlock() and its tick
  file state/trial_reel_ticks.json (the one writer is winner_milk.set_tick). No follower record = locked (every account today).
- Followers: state/account_followers.json, written only by record_followers() from Zernio GET /v1/accounts/follower-stats
  (read_followers(), only with the switch on; Zernio refuses while unpaid, so nothing is on record yet).
- Spaced out: the day's slots are evenly spread over window_et (New York, TARGET 09:00-23:00), each 20+ min (send_gate.GAP_MIN)
  from any other post of the account.
- Posting: reel_post.enqueue(..., trial=True, scheduled_for=slot), the existing post gate (checks, posting switch, Zernio pay hold,
  send cap). reel_post._send adds platformSpecificData.trialParams {"graduationStrategy": "MANUAL"} (docs.zernio.com Instagram
  platform fields: "trialParams ... Trial Reels, shown only to non-followers").
Which finished Reel becomes a trial is the caller's choice; nothing here makes, renders or picks a Reel.
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

try:
    from . import send_gate as SG, winner_milk as WM
except ImportError:
    import send_gate as SG
    import winner_milk as WM

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("TRIAL_REELS_STATE_DIR") or ROOT / "state")
CONFIG = STATE / "trial_reels.json"
FOLLOWERS = STATE / "account_followers.json"
NY = ZoneInfo("America/New_York")
DEFAULTS = {"on": False, "per_cluster_day": None, "window_et": ["09:00", "23:00"]}   # window: TARGET (US day), decided by goal
LIVE = SG.WENT + ("queued",)


def _load(p: Path, default):
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, type(default)) else default
    except (OSError, ValueError):
        return default


def _write(p: Path, data: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + p.name + ".", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, p)


def config(path: Path | None = None) -> dict:
    """Missing or unreadable = OFF with the defaults."""
    d = _load(Path(path or CONFIG), {})
    return {**DEFAULTS, **{k: v for k, v in d.items() if k in DEFAULTS}, "on": d.get("on") is True}


def per_day() -> int:
    try:
        from . import steer as ST
    except ImportError:
        import steer as ST
    return int(ST.LIMITS["trial_reels_per_account_day"])


def followers(path: Path | None = None) -> dict:
    """{profile_id: n} from the one record; none on record = {}."""
    acc = _load(Path(path or FOLLOWERS), {}).get("accounts") or {}
    return {k: v["followers"] for k, v in acc.items() if isinstance(v, dict) and isinstance(v.get("followers"), int)}


def record_followers(resp: dict, zmap: dict, now: datetime | None = None, path: Path | None = None) -> dict:
    """Record Zernio follower-stats ({"accounts": [{_id, currentFollowers}]}) for our accounts (zmap = {zernio id: profile_id})."""
    now = now or datetime.now(timezone.utc)
    p = Path(path or FOLLOWERS)
    doc = _load(p, {})
    acc = doc.get("accounts") if isinstance(doc.get("accounts"), dict) else {}
    n = 0
    for r in (resp or {}).get("accounts") or []:
        pid, v = zmap.get(str((r or {}).get("_id") or "")), (r or {}).get("currentFollowers")
        if pid and isinstance(v, (int, float)) and not isinstance(v, bool):
            acc[pid] = {"followers": int(v), "at": now.isoformat(), "zernio_account_id": r["_id"]}
            n += 1
    _write(p, {"source": "Zernio GET /v1/accounts/follower-stats (core/trial_reels.read_followers)", "at": now.isoformat(),
               "accounts": acc})
    return {"read": True, "recorded": n}


def read_followers(call=None, accounts: dict | None = None, cfg: dict | None = None, now: datetime | None = None) -> dict:
    """One Zernio read of our Instagram accounts' follower counts. Only with the switch on; never raises; a refusal records nothing."""
    cfg = cfg or config()
    if not cfg["on"]:
        return {"read": False, "why": "Trial Reels are off (state/trial_reels.json)"}
    now = now or datetime.now(timezone.utc)
    try:
        from . import reel_post as RP
    except ImportError:
        import reel_post as RP
    call = call or RP._call
    accts = accounts if accounts is not None else RP._accounts()
    zmap = {str(a.get("zernio_account_id")): pid for pid, a in (accts or {}).items()
            if isinstance(a, dict) and a.get("platform") == "instagram" and RP.ZID.match(str(a.get("zernio_account_id") or ""))}
    if not zmap:
        return {"read": False, "why": "no Instagram account with a Zernio id"}
    ids, rows = list(zmap), []
    d0, d1 = (now - timedelta(days=7)).date().isoformat(), now.date().isoformat()
    for i in range(0, len(ids), 25):   # Zernio: up to 25 accounts per request
        try:
            st, res = call("GET", f"/accounts/follower-stats?accountIds={','.join(ids[i:i + 25])}&fromDate={d0}&toDate={d1}")
        except Exception as exc:  # noqa: BLE001
            return {"read": False, "why": f"no reply from Zernio ({type(exc).__name__})"}
        if st != 200:
            return {"read": False, "why": f"Zernio HTTP {st}"}
        rows += (res or {}).get("accounts") or []
    return record_followers({"accounts": rows}, zmap, now)


def unlock(profile_id: str, fol: dict | None = None, tk: dict | None = None) -> dict:
    """200+ followers and the Trial Reel option tick, judged by winner_milk.unlock (its profile-visits condition is for winner
    milking, not for Trial Reels themselves: "if the account doens thace trial reels yet we wont unlock winner milking")."""
    fol = followers() if fol is None else fol
    tk = WM.ticks() if tk is None else tk
    u = WM.unlock(fol.get(profile_id), tk.get(profile_id))
    chips = [c for c in u["chips"] if c["key"] in ("followers", "tick")]
    miss = [c["text"] for c in chips if not c["ok"]]
    return {"unlocked": not miss, "why": " · ".join(miss) if miss else "200+ followers and the Trial Reel option ticked", "chips": chips}


def slot_times(n: int, day: date, window=None) -> list:
    """n times evenly spread over the New York window of that day."""
    w = window or DEFAULTS["window_et"]
    (h0, m0), (h1, m1) = ((int(x) for x in str(s).split(":")) for s in w[:2])
    a = datetime(day.year, day.month, day.day, h0, m0, tzinfo=NY)
    b = datetime(day.year, day.month, day.day, h1, m1, tzinfo=NY)
    if n <= 0 or b <= a:
        return []
    step = (b - a) / n
    return [a + step * i for i in range(n)]


def slot_hm(cfg: dict | None = None) -> list:
    """The day's trial slot times as "HH:MM" (the send cap's reschedule times for a Trial Reel)."""
    c = cfg or config()
    return [t.strftime("%H:%M") for t in slot_times(per_day(), datetime.now(NY).date(), c["window_et"])]


def next_slot(profile_id: str, posts: list, now: datetime, cfg: dict | None = None, cluster: str | None = None, days: int = 3):
    """The first free spaced Trial Reel time on this account (ISO), under the day's number (and the cluster value when set)."""
    c = cfg or config()
    n = per_day()
    mine = [p for p in posts or [] if p.get("profile_id") == profile_id and p.get("status") in LIVE]
    times = [t for t in (SG.day_time(p) for p in mine) if t]
    pc = c.get("per_cluster_day")
    for k in range(days + 1):
        d = now.astimezone(NY).date() + timedelta(days=k)
        today = [p for p in mine if p.get("trial") and SG.day_time(p) and SG.day_time(p).astimezone(NY).date() == d]
        if len(today) >= n:
            continue
        if pc is not None and cluster and sum(1 for p in today if p.get("trial_cluster") == cluster) >= int(pc):
            continue
        for at in slot_times(n, d, c["window_et"]):
            if at > now and not any(abs((at - t).total_seconds()) < SG.GAP_MIN * 60 for t in times):
                return at.isoformat()
    return None


def _enqueue():
    try:
        from . import reel_post as RP
    except ImportError:
        import reel_post as RP
    return RP.enqueue


def queue(ec_id: str, rv_id: str, *, caption: str, request_id: str, profile_id: str, cluster: str | None = None,
          now: datetime | None = None, posts: list | None = None, cfg: dict | None = None, enqueue=None) -> dict:
    """Queue one finished Reel as a Trial Reel at the next spaced slot. Off, locked or no slot = nothing queued."""
    c = cfg or config()
    if not c["on"]:
        return {"queued": False, "held": "Trial Reels are off (state/trial_reels.json on=false)"}
    u = unlock(profile_id)
    if not u["unlocked"]:
        return {"queued": False, "held": "account locked for Trial Reels: " + u["why"]}
    now = now or datetime.now(timezone.utc)
    if posts is None:
        try:
            from . import reel_post as RP
        except ImportError:
            import reel_post as RP
        posts = RP._read()["posts"]
    slot = next_slot(profile_id, posts, now, c, cluster)
    if not slot:
        return {"queued": False, "held": f"no free Trial Reel slot on {profile_id} in the next days"}
    rec = (enqueue or _enqueue())(ec_id, rv_id, caption=caption, request_id=request_id, trial=True, scheduled_for=slot,
                                  actor="trial_reels")
    if cluster and enqueue is None and not rec.get("replayed"):
        try:
            from . import reel_post as RP
        except ImportError:
            import reel_post as RP
        rec = RP._set_post(request_id, trial_cluster=str(cluster)[:60])
    return {"queued": True, "slot": slot, "row": rec}
