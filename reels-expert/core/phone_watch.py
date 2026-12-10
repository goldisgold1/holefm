"""phone-1122: the phone going offline is a COO task (Vincent Nov 22: "Phone is COO stuff, thats suppose to be a task when phone
go offline").

Presence: the PC uploader (.holefm/pixel_reader/pc_uploader.py, every 5 min, existing loop) now adds {"phone": {"seen": bool}}
from a read-only `adb devices` (no serial / address is sent). core/dash_live.ingest stamps state/pixel_reader_ingest.json
"phone_seen_at" each time seen is true and carries it over otherwise. Before the PC sends the field, presence is unknown and
nothing fires (no guess).

A phone job is due when R-PHONE-PUBLISH is live (core/publish_route.live) and today's CTA Story slot (New York day) is not
posted and its time is within DUE_AHEAD of now or past. Carousels have no phone queue on record yet, so they are not counted.

offline = phone not seen for > SEEN_MIN. task = offline and a phone job due. Then:
  - Elle's Do now (core/coo_hud._do_now): "Bring the phone online" (live, from status()).
  - ONE Rosie card (owner coo, work board, auto_verdict._card keyed per offline spell), never a second while one is open.
  - Seen again -> the spell ends: the card is closed (done, evidence = the seen time) and the Do now item goes away.
run() is called by core/sensors_watch every 15 min; state in state/phone_watch.json.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))
STATE = ROOT / "state"
INGEST = STATE / "pixel_reader_ingest.json"
OUT = STATE / "phone_watch.json"
SEEN_MIN = 30
DUE_AHEAD = timedelta(minutes=30)
POSTED = ("published", "posted", "sent")
WORDS = 'Vincent 2026-11-22: "Phone is COO stuff, thats suppose to be a task when phone go offline"'
HOW = ("Elle: unlock the Pixel, check it is on the home Wi-Fi with battery above 15%, then Settings > Developer options > Wireless "
       "debugging ON. The PC reconnects by itself (adb mdns) and the phone shows as seen within 5 minutes; this card then closes itself.")


def _ts(s) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _iso(t: datetime | None) -> str | None:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def due_jobs(pub: dict | None, now: datetime) -> list:
    """Phone jobs due now (publish_route.sources() shape): unposted CTA slots at or before now + DUE_AHEAD, rule live only."""
    pub = pub if isinstance(pub, dict) else {}
    if not pub.get("live"):
        return []
    posted = {p.get("key") for p in pub.get("posts") or [] if isinstance(p, dict) and p.get("status") == "posted" and not p.get("dry_run")}
    out = []
    for c in pub.get("cta") or []:
        if not isinstance(c, dict) or c.get("status") in POSTED or c.get("key") in posted:
            continue
        at = _ts(c.get("at"))
        if at and at <= now + DUE_AHEAD:
            out.append({"kind": "CTA Story", "label": c.get("label") or c.get("account"), "at": _iso(at)})
    return out


def status(ingest: dict | None, pub: dict | None, now: datetime) -> dict:
    """Pure. known = the PC sends phone presence at all; offline = not seen for > SEEN_MIN (None when unknown)."""
    ing = ingest if isinstance(ingest, dict) else {}
    known = isinstance(ing.get("phone"), dict)
    seen = _ts(ing.get("phone_seen_at"))
    away = round((now - seen).total_seconds() / 60) if seen else None
    offline = None if not known else (seen is None or away > SEEN_MIN)
    due = due_jobs(pub, now) if offline else []
    return {"known": known, "seen_at": _iso(seen), "away_min": away, "offline": offline, "due": due, "task": bool(offline and due),
            "pc_at": ing.get("received_at")}


def live_status(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    ing = _load(INGEST, {})
    pub = None
    if isinstance((ing or {}).get("phone"), dict):
        try:
            import publish_route as PR
            pub = PR.sources(now)
        except Exception:  # noqa: BLE001  no due list -> no task (never a guess)
            pub = None
    return status(ing, pub, now)


def do_now_item(st: dict | None) -> dict | None:
    """Elle's Do now row (coo_hud._do_now shape), or None."""
    if not isinstance(st, dict) or not st.get("task"):
        return None
    due = st.get("due") or []
    away = f"not seen for {st['away_min']} min" if st.get("away_min") is not None else "not seen since the PC started reporting it"
    first = due[0]
    when = (_ts(first.get("at")) or datetime.now(timezone.utc)).astimezone(timezone(timedelta(hours=7))).strftime("%H:%M ICT")
    return {"key": "phone", "n": len(due), "label": "Bring the phone online", "title": "Bring the phone online",
            "sub": f"Phone {away} · {len(due)} phone job{'s' if len(due) != 1 else ''} due ({first['kind']} {first['label']} {when})",
            "btn": "Publishing", "open": "publishing", "tone": "red"}


# carousel2-1202 C-LH17 ("The phone was offline 78 h before anyone acted"; Vincent Dec 1: "clearly it havent been checking account
# status and shit sicne the phone is offline"): once the phone has been offline TAG_AFTER_MIN (12 h, the item's number, TARGET) the
# watch puts ONE tag on Vincent's HUD blockers (state/blocking_tags.json, the file core/hud_focus reads; key per offline spell, so his
# tick on one spell never hides the next). Seen again = the watch removes its own tags (never one a person wrote). Unknown presence
# changes nothing.
TAGS = STATE / "blocking_tags.json"
TAG_PREFIX = "phone_offline_"
TAG_BY = "phone_watch (C-LH17)"
TAG_AFTER_MIN = 12 * 60


def tag_for(st: dict | None, now: datetime) -> tuple:
    """Pure. (key, tag) when the phone is offline 12 h+, else (None, None)."""
    st = st if isinstance(st, dict) else {}
    away = st.get("away_min")
    if st.get("offline") is not True or away is None or away < TAG_AFTER_MIN:
        return None, None
    since = st.get("seen_at") or _iso(now)
    key = TAG_PREFIX + since[:13].replace("-", "").replace("T", "")
    hours = int(away // 60)
    return key, {"title": "Phone offline", "owner": "Vincent", "since": since[:10], "minutes": 5,
                 "blocks": f"phone not seen for {hours} h: reads, link Stories and carousels wait",
                 "by": TAG_BY, "auto": "phone_watch", "seen_at": st.get("seen_at")}


def sync_tag(st: dict | None, now: datetime, path: Path | None = None) -> str | None:
    """Adds this spell's tag / removes the watch's own tags once the phone is seen. -> "added" | "removed" | None."""
    import fcntl
    p = path or TAGS
    key, tag = tag_for(st, now)
    seen = isinstance(st, dict) and st.get("offline") is False
    if not tag and not seen:
        return None
    with open(str(p) + ".lock", "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        except (OSError, ValueError):
            return None                                   # an unreadable tag file is never overwritten
        if not isinstance(d, dict):
            return None
        mine = [k for k, v in d.items() if isinstance(v, dict) and v.get("auto") == "phone_watch"]
        if tag and key not in d:
            d[key] = tag
            res = "added"
        elif seen and mine:
            for k in mine:
                d.pop(k, None)
            res = "removed"
        else:
            return None
        fd, tmp = tempfile.mkstemp(prefix=".blocking_tags.", dir=str(p.parent))
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=1, ensure_ascii=False)
        os.chmod(tmp, 0o644)
        try:
            st0 = os.stat(p)
            os.chown(tmp, st0.st_uid, st0.st_gid)
        except OSError:
            pass
        os.replace(tmp, p)
    return res


def _card(title: str, body: str, key: str):
    import auto_verdict as AV
    r = AV._card("custom", "coo", title, body, "", key, True, links_ok=False)
    return (r or {}).get("id")


def _close(task_id: str, evidence: str) -> None:
    import auto_verdict as AV
    import work_planning as WP
    AV._apply(WP, "status", task_id=task_id, patch={"status": "done", "done_evidence": evidence[:500]},
              request_id=f"phonewatch-done-{task_id[-12:]}", reason="phone watch: the phone is seen again")


def run(now: datetime | None = None, prev: dict | None = None, dry: bool = False, card_fn=None, close_fn=None,
        st: dict | None = None) -> dict:
    """One pass. prev = the last output (state/phone_watch.json). Returns the new output (saved unless dry)."""
    now = now or datetime.now(timezone.utc)
    prev = prev if prev is not None else _load(OUT, {}) or {}
    st = st if st is not None else live_status(now)
    spell = prev.get("spell") if isinstance(prev.get("spell"), dict) else None
    made = closed = None
    errors = []
    if st.get("offline") is False and spell:
        if spell.get("card") and not dry:
            try:
                (close_fn or _close)(spell["card"], f"Phone seen again at {st.get('seen_at')} (PC adb heartbeat, phone_watch)")
                closed = spell["card"]
            except Exception as exc:  # noqa: BLE001  the card stays; Rosie closes it by hand
                errors.append(f"close: {type(exc).__name__}: {str(exc)[:160]}")
        spell = None
    elif st.get("task") and not spell:
        since = st.get("seen_at") or _iso(now)
        key = "phone-offline-" + since.replace("-", "").replace(":", "")[:13]
        first = st["due"][0]
        title = f"Bring the phone online: {len(st['due'])} phone job(s) due"
        body = (f"{WORDS}. The Pixel has not been seen by the PC since {since} ({st.get('away_min')} min) and {first['kind']} "
                f"{first['label']} is due at {first['at']}. {HOW} Rosie: make sure Elle sees this now; one card per offline spell.")
        cid = None
        if not dry:
            try:
                cid = (card_fn or _card)(title, body, key)
                made = cid
            except Exception as exc:  # noqa: BLE001
                errors.append(f"card: {type(exc).__name__}: {str(exc)[:160]}")
        spell = {"since": since, "key": key, "card": cid, "at": _iso(now)} if (cid or dry) else None
    tag = None
    if not dry:
        try:   # C-LH17: Vincent's HUD blocker after 12 h offline
            tag = sync_tag(st, now)
        except Exception as exc:  # noqa: BLE001  said in the output, never hidden
            errors.append(f"tag: {type(exc).__name__}: {str(exc)[:160]}")
    out = {"at": _iso(now), **{k: st.get(k) for k in ("known", "seen_at", "away_min", "offline", "due", "task")},
           "spell": spell, "made": made, "closed": closed, "tag": tag, "errors": errors}
    if not dry:
        fd, tmp = tempfile.mkstemp(prefix=".phone_watch.", dir=str(OUT.parent))
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=1)
        os.chmod(tmp, 0o644)
        os.replace(tmp, OUT)
    return out


if __name__ == "__main__":
    print(json.dumps(run(dry="--dry" in sys.argv), indent=1))
