"""COO HUD plan Task 19 (Nov 22): which route posts what (R-PHONE-PUBLISH, pending).

Vincent Nov 22: "cta stories are posted from the phone automation as well , with music obviously , we need to buld thjat".

The phone automation (PC: .holefm/pixel_reader/story_poster.py, server side core/pixel_stories.py) posts what only the app
can do: the link sticker and named music. So a CTA selfie Story goes through the phone, and every carousel goes through the
phone (Task 20, Vincent Nov 22: "nah carousel posting is still phone automation cause wwe gotta pick music"; Zernio rejects
audio on carousels). Everything else stays on Zernio. A CTA Story never falls back to Zernio: if the phone has not posted
it 3 hours after its slot, it shows red on the COO HUD ("not posted: phone offline").

The gate switches on when R-PHONE-PUBLISH is in the live rules table (core/rules_of_record.py), not before.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

RULE = "R-PHONE-PUBLISH"
KINDS = ("story", "carousel", "reel")
CTA = ("cta", "cta_selfie")
LATE = timedelta(hours=3)
POSTED = ("published", "posted", "sent")


def route(kind: str, purpose: str | None = None, music: bool = False) -> str:
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    if kind == "story" and (purpose or "") in CTA:
        return "phone"
    if kind == "carousel":   # Task 20: music is picked in the app, so every carousel posts from the phone
        return "phone"
    return "zernio"


def live(table: dict | None = None) -> bool:
    """True once R-PHONE-PUBLISH is in the live table (promoted), not while it is only pending."""
    if table is None:
        try:
            import rules_of_record as ROR
            table = ROR.load() or {}
        except Exception:  # noqa: BLE001  (no table readable -> the rule is not live)
            return False
    return any(r.get("id") == RULE for r in (table or {}).get("rules") or [])


def _ts(s) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def sources(now: datetime | None = None) -> dict:
    """Today's (New York day) CTA slots for every Story account, their state, and the phone's records."""
    import repost_pipeline as RPL
    import pixel_stories as PS
    s = RPL.settings()
    day = (now or datetime.now(timezone.utc)).astimezone(RPL.NY).date()
    n = int(s.get("cta_slot") or 2)
    hhmm = s["story_times_ny"][(n - 1) % len(s["story_times_ny"])]
    acc = RPL.accounts()
    st = (RPL._read().get("stories") or {})
    cta = []
    for a in list(acc.get("instagram_stories") or []) + list(acc.get("facebook") or []):
        key = f"{a['id']}|{day.isoformat()}|{n}"
        cta.append({"key": key, "account": a["id"], "label": a.get("label") or a["id"], "at": RPL._slot_time(day, hhmm),
                    "status": (st.get(key) or {}).get("status")})
    return {"live": live(), "day": day.isoformat(), "cta": cta, "posts": PS.list_posts(day.isoformat())["posts"]}


def _late(src: dict, now: datetime) -> tuple[list, int]:
    posts = {}
    for p in src.get("posts") or []:
        if p.get("key"):
            posts.setdefault(p["key"], []).append(p)
    late, done = [], 0
    for c in src.get("cta") or []:
        mine = sorted(posts.get(c["key"]) or [], key=lambda p: p.get("saved_at") or "")
        if c.get("status") in POSTED or any(p.get("status") == "posted" and not p.get("dry_run") for p in mine):
            done += 1
            continue
        at = _ts(c.get("at"))
        if at and now - at >= LATE:
            why = next((p.get("reason") or p.get("alert") for p in reversed(mine)
                        if not p.get("dry_run") and (p.get("reason") or p.get("alert"))), None)
            late.append({"account": c["account"], "label": c.get("label") or c["account"], "at": c.get("at"),
                         "text": f"not posted: {why or 'phone offline'}"})
    return late, done


def table(now: datetime | None = None, src: dict | None = None) -> list:
    """Rows for the COO HUD Publishing sheet: content, route, music, sticker, state today, why."""
    now = now or datetime.now(timezone.utc)
    src = src if src is not None else sources(now)
    on = bool(src.get("live"))
    cta_n = len(src.get("cta") or [])
    if on:
        late, done = _late(src, now)
        state = f"{done} of {cta_n} posted today" + (f", {len(late)} late" if late else "")
        color = "red" if late else ("green" if cta_n and done == cta_n else "grey")
    else:
        late, color = [], "grey"
        state = "rule pending: CTA Stories still go out through Zernio with no link sticker and no music"
    return [
        {"content": "CTA selfie Story", "route": "phone", "music": True, "sticker": True, "state": state, "color": color,
         "late": late, "why": "the link sticker and named music only exist inside the app; never sent to Zernio"},
        {"content": "Scenery / daily life Story", "route": "zernio", "music": False, "sticker": False, "state": "",
         "color": "grey", "late": [], "why": "reposted as is; no sticker needed"},
        {"content": "Selfie Story", "route": "zernio", "music": False, "sticker": False, "state": "", "color": "grey",
         "late": [], "why": "no sticker needed"},
        {"content": "Carousel", "route": "phone", "music": True, "sticker": False,
         "state": "" if on else "rule pending: carousels still go out through Zernio with no music", "color": "grey",
         "late": [], "why": "music is picked inside the Instagram app; Zernio rejects audio on carousels"},
        {"content": "Reel", "route": "zernio", "music": False, "sticker": False, "state": "", "color": "grey", "late": [],
         "why": "the Reel file carries its own sound"},
    ]
