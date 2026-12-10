"""story_sources (COO HUD plan Task 17, Nov 22): Sourcing -> Stories on the COO HUD.

Vincent Nov 22 (mockup v3, "Approve, build it"; R-STORY-ROLE / R-STORY-SOURCING): Elle controls her Story source list; the market
map suggests creators whose positioning card matches ours; our own burner scraper reads their Stories (core/story_inspo.tick,
never a paid scraping service); needed for 14 days = 14 Scenery / daily life, 14 Selfie, 14 CTA selfie (3 a day, 1 of each);
Elle picks every 2 weeks.

- suggested(): counted v2 positioning cards (state/market_desire.json market.cards, via market_poscards._cards_live) whose persona
  equals the model's saved persona pick (state/model_looks.json, via market_poscards._ours_live); same face / build first.
- needed(): per Story type, ready = finished-unused masters + scheduled slots (story_images runway snapshot) + items Elle sent
  that no master was made from yet; need = 14 - ready.
- add() / remove(): Elle or Vincent; core/story_inspo.add_handle / remove_handle.
- api(): GET / POST behind /api/sourcing/v1/stories (core/sourcing.api_get / api_post). The queue itself (send / skip / unskip)
  stays on /api/story-inputs/v1 (core/story_inspo.api).
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
PEOPLE = ("Vincent", "Elle")
DAYS = 14
PICK_EVERY_DAYS = 14
LOW_DAYS = 5
TYPES = ("scenery_daily", "selfie", "cta_selfie")          # page order (mockup v3)
LABEL = {"scenery_daily": "Scenery / daily life", "selfie": "Selfie", "cta_selfie": "CTA selfie"}
OLD = {"cta": "cta_selfie", "regular": "selfie", "highlight": "selfie"}


def _val(block):
    return block.get("value") if isinstance(block, dict) else block


def _h(x) -> str:
    return str(x or "").strip().lstrip("@").lower()


def _need_person(person) -> None:
    if person not in PEOPLE:
        raise PermissionError("only Vincent or Elle change the Story source list (R-STORY-SOURCING)")


def _codes(model: str, ours) -> dict:
    if isinstance(ours, dict):
        return dict(ours.get("codes") if "codes" in ours else ours)
    for m in ours or []:
        if m.get("id") == model:
            return dict(m.get("codes") or {})
    return {}


def suggested(model: str, cards: dict, ours, mine: set, paused: set) -> dict:
    """-> {"rows": [{"handle","persona","look","why","same_body"}], "reason": str | None}."""
    codes = _codes(model, ours)
    persona = codes.get("persona")
    if not persona:
        return {"rows": [], "reason": "her persona pick is not saved"}
    mine = {_h(x) for x in mine or ()}
    paused = {_h(x) for x in paused or ()}
    counted = 0
    rows = []
    for h, c in (cards or {}).items():
        if not isinstance(c, dict) or c.get("v") != 2 or (c.get("checks") or {}).get("counted") is not True:
            continue
        counted += 1
        hh = _h(h)
        if _val(c.get("persona")) != persona or hh in mine or hh in paused:
            continue
        fb = c.get("face_body") or {}
        diffs = [f"{k} {_val(fb.get(k))} vs {codes[k]}" for k in ("face", "build")
                 if codes.get(k) and _val(fb.get(k)) and _val(fb.get(k)) not in (codes[k], "cant_tell")]
        rows.append({"handle": hh, "persona": persona, "look": c.get("look") or None, "same_body": not diffs,
                     "why": f"same persona ({persona}); " + ("same face and body" if not diffs else "differs: " + ", ".join(diffs))})
    rows.sort(key=lambda r: (not r["same_body"], r["handle"]))
    reason = None
    if not rows:
        reason = ("no counted positioning card on the market map yet (0 v2 cards), so no creator can match her persona"
                  if not counted else f"no counted creator card has her persona ({persona}) and is not on your list")
    return {"rows": rows, "reason": reason}


def _ts_day(s) -> date | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).date()
    except (TypeError, ValueError):
        return None


def needed(model: str, items: list, masters: list, finished: dict | None = None, days: int = DAYS,
           today: date | None = None) -> dict:
    """Per Story type: ready = finished[type] (unused masters + scheduled) + items sent for this model with no master made from
    them yet; need = max(0, days - ready). next_pick = 14 days after her last sitting, or today when a type has under 5 days."""
    today = today or datetime.now(timezone.utc).date()
    finished = finished or {}
    made = {str(m.get("source")) for m in masters or [] if isinstance(m, dict) and m.get("source")}
    sent = {t: 0 for t in TYPES}
    last = None
    for it in items or []:
        s = (it or {}).get("sent") or {}
        if not s or s.get("model") not in (None, model):
            continue
        d = _ts_day(s.get("at"))
        if d and (last is None or d > last):
            last = d
        t = OLD.get(s.get("purpose"), s.get("purpose"))
        if t in sent and str(it.get("id")) not in made:
            sent[t] += 1
    rows = []
    for t in TYPES:
        ready = int(finished.get(t) or 0) + sent[t]
        rows.append({"type": t, "label": LABEL[t], "ready": ready, "sent_waiting": sent[t], "need": max(0, days - ready)})
    if any(r["ready"] < LOW_DAYS for r in rows) or last is None:
        nxt = today
    else:
        nxt = max(today, last + timedelta(days=PICK_EVERY_DAYS))
    return {"types": rows, "total": sum(r["need"] for r in rows), "next_pick": nxt.isoformat(),
            "last_sitting": last.isoformat() if last else None, "days": days}


def add(person, handle, si=None) -> dict:
    _need_person(person)
    if si is None:
        import story_inspo as si
    return si.add_handle(handle, by=person)


def remove(person, handle, si=None) -> dict:
    _need_person(person)
    if si is None:
        import story_inspo as si
    return si.remove_handle(handle, by=person)


# ------------------------------------------------------------------ live reads (records only, no scraping)
def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _finished_live(model: str) -> tuple[dict, dict]:
    """(finished per type for the model's Instagram Story account(s), Facebook line) from the story_images runway snapshot.
    Several Instagram accounts: the shortest one counts."""
    rw = (_read(STATE / "story_images.json", {}) or {}).get("runway") or {}
    acc = rw.get("accounts") or []
    try:
        import models as M
        mine = {str(a.get("profile_id")) for a in M.accounts(M.load()) if a.get("model") == model}
    except Exception:  # noqa: BLE001
        mine = set()
    ig = [a for a in acc if a.get("platform") == "instagram"]
    ig = [a for a in ig if a.get("account") in mine] or ig
    fin = {}
    for t in TYPES:
        vals = [int(((a.get("types") or {}).get(t) or {}).get("finished") or 0) + int(((a.get("types") or {}).get(t) or {}).get("scheduled") or 0)
                for a in ig]
        fin[t] = min(vals) if vals else 0
    fb = [a for a in acc if a.get("platform") == "facebook"]
    line = {"accounts": [a.get("label") for a in ig], "facebook": len(fb),
            "facebook_ready_each": min((int(a.get("finished") or 0) for a in fb), default=None),
            "facebook_days": min((a.get("days_left") for a in fb if a.get("days_left") is not None), default=None),
            "snapshot_at": rw.get("at")}
    return fin, line


def view(model: str = "M1", person=None) -> dict:
    import story_inspo as SI
    d = SI._read()
    handles = d.get("handles") or {}
    creators = []
    for h, r in sorted(handles.items(), key=lambda kv: str(kv[1].get("added_at") or "")):
        if not r.get("active", True):
            continue
        n = sum(1 for i in (d.get("items") or {}).values() if i.get("handle") == h)
        creators.append({"handle": h, "added_by": r.get("added_by"), "added_at": r.get("added_at"), "status": r.get("status"),
                         "last_read": r.get("last_scrape_at"), "error": str(r.get("error") or (r.get("last_result") or {}).get("error") or "")[:200] or None
                         if r.get("status") == "error" else None,
                         "reading": r.get("status") != "error", "items": n,
                         "paused": (r.get("paused") or {}).get("reason") if r.get("paused") else None})
    mine = {c["handle"] for c in creators}
    paused = {h for h, r in handles.items() if r.get("paused")}
    try:
        import market_poscards as MP
        cards, ours = MP._cards_live(), MP._ours_live()
        sug = suggested(model, cards, ours, mine, paused)
    except Exception as exc:  # noqa: BLE001 - the map can be unreadable for this user: say so, never a guess
        ours = []
        sug = {"rows": [], "reason": f"the market map could not be read ({type(exc).__name__})"}
    masters = []
    try:
        import repost_pipeline as RPL
        masters = list(((RPL._read() or {}).get("story_masters") or {}).values())
    except Exception:  # noqa: BLE001
        pass
    fin, line = _finished_live(model)
    try:   # storyflow-1125: the one Story count (bars, batches, Elle's Redo / Replace calls)
        nd = needed_live(model)
    except Exception as exc:  # noqa: BLE001 - the old count, said so on the page
        nd = needed(model, list((d.get("items") or {}).values()), masters, fin)
        nd["error"] = f"the Story flow could not be read ({type(exc).__name__}); old count shown"
    waiting = [i for i in (d.get("items") or {}).values() if not i.get("sent") and not i.get("skipped")
               and (handles.get(i.get("handle")) or {}).get("active", True) and not (handles.get(i.get("handle")) or {}).get("paused")]
    scenery = {"photos": sum(1 for i in waiting if i.get("media_type") == "image"),
               "videos": sum(1 for i in waiting if i.get("media_type") != "image"),
               "how": "Pick a photo of a place, a scene or a daily-life moment without her from your Story sources; "
                      "it is reposted as is. Videos cannot be reposted as Scenery yet."}
    name = next((m.get("name") for m in ours if m.get("id") == model), None) if isinstance(ours, list) else None
    return {"model": model, "model_name": name or model, "can_edit": person in PEOPLE, "creators": creators,
            "reading": sum(1 for c in creators if c["reading"] and not c["paused"]),
            "not_reading": sum(1 for c in creators if not c["reading"]), "paused": sorted(paused),
            "suggested": sug, "needed": nd, "accounts": line, "scenery": scenery,
            "scraper": {"blocked": (d.get("scraper") or {}).get("blocked"), "how": "our burner scraper (no paid service)"},
            "cadence": {"every_days": PICK_EVERY_DAYS, "next_pick": nd["next_pick"], "last_sitting": nd["last_sitting"],
                        "per_day": "1 Scenery / daily life + 1 Selfie + 1 CTA selfie"}}


def queue(model: str, limit: int = 30, offset: int = 0, si=None) -> dict:
    """core/story_inspo.queue_view (badges, our positioning header, sent this week) + a 15-minute signed preview link per item
    (story_inspo.media_link, served by /media/s/). Send / skip / unskip stay on /api/story-inputs/v1."""
    if si is None:
        import story_inspo as si
    q = si.queue_view(model, limit=limit, offset=offset)
    items = []
    for it in q.get("items") or []:
        try:
            link = si.media_link(it["id"])["url"]
        except Exception:  # noqa: BLE001 - not downloaded yet: the row shows without a preview
            link = None
        items.append({**it, "preview": link})
    return {**q, "items": items}


def api(method: str, person, body: dict | None = None) -> tuple[int, dict]:
    body = body or {}
    if person not in PEOPLE:
        return 403, {"error": "Vincent or Elle only (R-STORY-SOURCING)"}
    try:
        if str(method).upper() == "GET":
            if body.get("part") == "picks":   # storycar-1203: the Story Picker's 14 days on Elle's HUD
                import story_picker as SP
                return 200, SP.pipeline()
            if body.get("part") == "queue":
                return 200, queue(str(body.get("model") or "M1"), limit=max(1, min(int(body.get("limit") or 30), 100)),
                                  offset=max(0, int(body.get("offset") or 0)))
            return 200, view(str(body.get("model") or "M1"), person)
        act = body.get("action")
        if act == "add":
            return 200, add(person, body.get("handle"))
        if act == "remove":
            return 200, remove(person, body.get("handle"))
        if act == "overrule":   # storycar-1203: Elle rejects one Story Picker pick; the Picker refills it
            import story_picker as SP
            return 200, SP.overrule(str(body.get("account") or ""), str(body.get("day") or ""), str(body.get("slot") or ""),
                                    by=person, reason=str(body.get("reason") or ""))
        if act in ("redo", "replace"):   # storyflow-1125
            model = str(body.get("model") or "M1")
            return 200, _flow_act(person, act, str(body.get("item_id") or ""), stage_of=lambda i: stage_live(i, model))
        return 400, {"error": "action must be add, remove, overrule, redo or replace"}
    except PermissionError as exc:
        return 403, {"error": str(exc)}
    except LookupError as exc:
        return 404, {"error": str(exc)}
    except ValueError as exc:
        return 400, {"error": str(exc)}


# ------------------------------------------------------------------ storyflow-1125: one status bar per Story type + batch Review
# Vincent Nov 25 "Yeah do it" on: "status bar for each one above ... she only reviews when the stories finish all stories queues and
# counts drop off for Elle to select and fill in, some will fail and she can either send to redo or fill in new one".
#   item_stage   one sent item -> sent | making | review | done | rejected | failed | replaced (records only)
#   review_hold  Review opens per sitting (her sends less than SITTING_GAP_H apart): its Stories are held until every Story sent in
#                it is made or failed; BATCH_STALL_H after the first one was made it opens anyway (a stuck job never blocks posting)
#   flow         per type: posted / scheduled / ready / review / making / sent / needed (+ rejected, failed) and Elle's calls
#   act          Redo (same source, one wake for its maker through review_queue's one-off wake, at most REDO_CAP) or Replace
#                (story_inspo.mark: the sent record says replaced; its slot counts as needed again)
SITTING_GAP_H = 6       # TARGET: sends further apart than this start a new sitting
BATCH_STALL_H = 72      # TARGET: a sitting opens for Review this long after its first Story was made, even if some still make
REDO_STALL_H = 24       # TARGET: a Redo with nothing back after this is a call again
REDO_CAP = 2            # same cap as a Review Fix (R-COO-CONTENT-OK FIX_CAP)
JOB_OVER = ("completed", "failed", "cancelled", "blocked")
REDO_WORDS = ('Vincent 2026-11-25: "Yeah do it" on "some will fail and she can either send to redo or fill in new one"')


def _dt(s) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _type_of(it: dict) -> str:
    p = ((it or {}).get("sent") or {}).get("purpose")
    return OLD.get(p, p) if OLD.get(p, p) in TYPES else "selfie"


def item_stage(it: dict, masters: list, jobs: list, now: datetime) -> dict:
    """masters = [{sha, added_at, decision: None|approved|skipped|fix|changed, both: ready|pending|failed, why}] made from this item;
    jobs = [{state, ts}] image jobs that carried it. -> {stage, why, redos, type, made}."""
    s = (it or {}).get("sent") or {}
    t = _type_of(it)
    redos = [r for r in s.get("redo") or [] if isinstance(r, dict)]
    out = {"type": t, "redos": len(redos), "why": "", "made": bool(masters)}
    if s.get("replaced"):
        return {**out, "stage": "replaced"}
    r_at = max((d for d in (_dt(r.get("at")) for r in redos) if d), default=None)
    ms = sorted((m for m in masters or [] if r_at is None or (_dt(m.get("added_at")) or now) > r_at),
                key=lambda m: str(m.get("added_at") or ""))
    if ms:
        m = ms[-1]
        dec = m.get("decision")
        if dec in ("approved", "changed"):
            return {**out, "stage": "done"}
        if dec == "skipped":
            return {**out, "stage": "rejected", "why": m.get("why") or "rejected in Review"}
        if dec == "fix":
            return {**out, "stage": "making", "why": "Fix sent in Review: remake in progress"}
        if m.get("both") == "failed":
            return {**out, "stage": "failed", "why": "the media tool could not make its posting file"}
        if m.get("both") == "ready":
            return {**out, "stage": "review"}
        return {**out, "stage": "making", "why": "made, the media tool is making its posting file"}
    if r_at is not None:
        if (now - r_at).total_seconds() > REDO_STALL_H * 3600:
            return {**out, "stage": "failed", "why": f"Redo {len(redos)} asked, nothing came back in {REDO_STALL_H} h"}
        return {**out, "stage": "making", "why": f"Redo {len(redos)} asked"}
    if it.get("media_type") != "image" or not it.get("path"):
        return {**out, "stage": "failed", "why": "a video or a missing picture cannot be made into a Story"}
    js = [j for j in jobs or [] if isinstance(j, dict)]
    if any(j.get("state") not in JOB_OVER for j in js):
        return {**out, "stage": "making", "why": "in an image job"}
    if js:
        last = max(js, key=lambda j: float(j.get("ts") or 0))
        return {**out, "stage": "failed", "why": f"its image job ended ({last.get('state')}) without a Story that passed the check"}
    return {**out, "stage": "sent"}


def _sent_items(items: dict, model: str | None) -> list:
    rows = []
    for iid, it in (items or {}).items():
        s = (it or {}).get("sent") or {}
        if not s or (model and s.get("model") not in (None, model)) or not _dt(s.get("at")):
            continue
        rows.append({**it, "id": it.get("id") or iid})
    return sorted(rows, key=lambda it: _dt(it["sent"]["at"]))


def sittings(items: dict, model: str | None = None) -> list:
    """Sent items (replaced ones left out) grouped by sitting: a gap over SITTING_GAP_H starts a new one. Oldest first."""
    out, last = [], None
    for it in _sent_items(items, model):
        if it["sent"].get("replaced"):
            continue
        at = _dt(it["sent"]["at"])
        if last is None or (at - last).total_seconds() > SITTING_GAP_H * 3600:
            out.append([])
        out[-1].append(it)
        last = at
    return out


def review_hold(items: dict, masters_by_src: dict, jobs_by_src: dict, now: datetime, model: str | None = None) -> dict:
    """-> {"hold": {master sha: sitting index}, "batches": [{sitting, made, total, open, why, first_sent}]}. A sitting opens when
    every item in it was made at least once (any master), failed, or was rejected; or BATCH_STALL_H after its first master."""
    hold, batches = {}, []
    for k, group in enumerate(sittings(items, model)):
        made, waiting, first_made = 0, [], None
        for it in group:
            ms = masters_by_src.get(it["id"]) or []
            st = item_stage(it, ms, jobs_by_src.get(it["id"]) or [], now)
            ever = any(m.get("both") in ("ready", "failed") or m.get("decision") for m in ms)
            if ever or st["stage"] in ("failed", "rejected", "done"):
                made += 1
            for m in ms:
                d = _dt(m.get("added_at"))
                if d and (first_made is None or d < first_made):
                    first_made = d
                if not m.get("decision") and m.get("both") == "ready":
                    waiting.append(m["sha"])
        total = len(group)
        is_open, why = made >= total, ""
        if not is_open and first_made and (now - first_made).total_seconds() > BATCH_STALL_H * 3600:
            is_open, why = True, f"opened after {BATCH_STALL_H} h: {total - made} still making"
        if not is_open:
            hold.update({sha: k for sha in waiting})
        batches.append({"sitting": k, "made": made, "total": total, "open": is_open, "why": why,
                        "first_sent": group[0]["sent"]["at"] if group else None})
    return {"hold": hold, "batches": batches}


def flow(model: str, items: dict, masters_by_src: dict, jobs_by_src: dict, base: dict, now: datetime, days: int = DAYS) -> dict:
    """base[type] = {posted, scheduled, ready, review, fix_making} from the records for every Story of the model (old auto-picks
    too): posted since the cycle start, scheduled slots, approved unused, made and waiting in Review (held ones included), old Review
    Fixes still being remade. Sent items add making / sent; held ones move from review to making. needed = days - the rest."""
    held = review_hold(items, masters_by_src, jobs_by_src, now, model)
    rows = {t: {"type": t, "label": LABEL[t], "posted": 0, "scheduled": 0, "ready": 0, "review": 0, "making": 0, "sent": 0,
                "rejected": 0, "failed": 0} for t in TYPES}
    for t in TYPES:
        b = (base or {}).get(t) or {}
        for k in ("posted", "scheduled", "ready", "review"):
            rows[t][k] = int(b.get(k) or 0)
        rows[t]["making"] = int(b.get("fix_making") or 0)
    calls, last = [], None
    for it in _sent_items(items, model):
        ms = masters_by_src.get(it["id"]) or []
        st = item_stage(it, ms, jobs_by_src.get(it["id"]) or [], now)
        d = _dt(it["sent"]["at"])
        last = d.date() if last is None or d.date() > last else last
        r = rows[st["type"]]
        if st["stage"] == "making":
            r["making"] += 1
        elif st["stage"] == "sent":
            r["sent"] += 1
        elif st["stage"] == "review" and any(m["sha"] in held["hold"] for m in ms):
            n = sum(1 for m in ms if m["sha"] in held["hold"])
            r["review"] -= n
            r["making"] += n
        elif st["stage"] in ("rejected", "failed"):
            r[st["stage"]] += 1
            calls.append({"item_id": it["id"], "handle": it.get("handle"), "type": st["type"], "label": LABEL[st["type"]],
                          "stage": st["stage"], "why": st["why"], "redos": st["redos"], "media_type": it.get("media_type"),
                          "can_redo": st["type"] != "scenery_daily" and st["redos"] < REDO_CAP and it.get("media_type") == "image",
                          "sent_at": it["sent"].get("at")})
    out = []
    for t in TYPES:
        r = rows[t]
        r["review"] = max(0, r["review"])
        have = sum(r[k] for k in ("posted", "scheduled", "ready", "review", "making", "sent"))
        r["needed"] = r["need"] = max(0, days - have)
        r["sent_waiting"] = r["sent"]
        out.append(r)
    today = now.date()
    if any(r["needed"] > days - LOW_DAYS for r in out) or last is None:
        nxt = today
    else:
        nxt = max(today, last + timedelta(days=PICK_EVERY_DAYS))
    open_b = [b for b in held["batches"] if not b["open"]]
    return {"types": out, "total": sum(r["needed"] for r in out), "days": days, "calls": calls, "batches": held["batches"],
            "making": ({"made": sum(b["made"] for b in open_b), "total": sum(b["total"] for b in open_b)} if open_b else None),
            "held": len(held["hold"]), "next_pick": nxt.isoformat(), "last_sitting": last.isoformat() if last else None}


def act(person, action: str, item_id: str, *, stage_of, si=None, wake=None) -> dict:
    """Redo or Replace one failed / rejected Story (Elle or Vincent). Replace = the sent record says replaced (slot needed again).
    Redo = the sent record gets a redo entry FIRST (a crash after it costs one missing wake; REDO_STALL_H brings the call back),
    then one one-off wake for the Image Producer: make it again from the same source."""
    _need_person(person)
    if action not in ("redo", "replace"):
        raise ValueError("action must be redo or replace")
    st = stage_of(item_id)
    if not st or st.get("stage") not in ("rejected", "failed"):
        raise ValueError("only a failed or rejected Story can be redone or replaced; this one is "
                         + (st or {}).get("stage", "not a sent Story"))
    if si is None:
        import story_inspo as si
    if action == "replace":
        return {"ok": True, "action": "replace", **si.mark(item_id, "replaced", by=person),
                "message": "Replaced: its slot counts as needed again. Pick a new one below."}
    if st.get("type") == "scenery_daily":
        raise ValueError("a Scenery / daily life Story is the original reposted as is: nothing to remake. Replace it.")
    if int(st.get("redos") or 0) >= REDO_CAP:
        raise ValueError(f"{REDO_CAP} redos used for this Story: Replace it.")
    n = int(st.get("redos") or 0) + 1
    rec = si.mark(item_id, "redo", by=person)
    safe = "".join(c if c.isalnum() else "-" for c in str(item_id))[:60]
    head = (f"Story redo {n}/{REDO_CAP} by {person}: make ONE {LABEL.get(st.get('type'), 'Story')} image again from the same source "
            f"{item_id} (it {st.get('stage')}: {str(st.get('why') or '')[:50]}).")
    task = {"key": f"review-fix-story-src-{safe}-{n}", "bot": "image_producer", "ref": f"storysrc:{item_id}"[:120],
            "account": "Review Fix (R-COO-CONTENT-OK)", "note": head[:200], "added_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "by": f"story_sources ({person}: Redo on Sourcing -> Stories)", "done": False}
    if wake is None:
        import review_queue as RQ
        task["note"] = RQ._note200(head)
        wake = RQ._oneoff_add
    key = wake(task)
    return {"ok": True, "action": "redo", **rec, "wake": key,
            "message": f"Redo {n} of {REDO_CAP} sent: the Image Producer makes it again from the same source."}


# ------------------------------------------------------------------ live inputs for flow / review_hold (records only)
def _decisions() -> dict:
    import content_ok as CO
    co = CO.load()
    out = {}
    for k, r in (co.get("items") or {}).items():
        if k.startswith("story:"):
            out[k[6:]] = r
    return out


def live_inputs(model: str = "M1", now: datetime | None = None) -> dict:
    """{items, masters_by_src, jobs_by_src, base, masters} from story_inspo, repost_pipeline, content_ok, media_gate, the image-job
    ledger and the story_images runway snapshot."""
    import story_inspo as SIN
    now = now or datetime.now(timezone.utc)
    items = (SIN._read().get("items") or {})
    try:
        import repost_pipeline as RPL
        rp = RPL._read() or {}
    except Exception:  # noqa: BLE001
        rp = _read(STATE / "repost_pipeline.json", {}) or {}
    masters = {k: m for k, m in (rp.get("story_masters") or {}).items() if not m.get("hold")}
    mine = lambda m: model is None or m.get("for_model") in (None, model)   # noqa: E731
    dec = _decisions()
    try:
        import media_gate as MG
        reg = MG.registry()
    except Exception:  # noqa: BLE001
        MG, reg = None, {}

    def both(sha, m):
        if MG is None:
            return "ready"
        f = Path(str(m.get("file") or ""))
        src = (MG.sha_of(f) if f.is_file() else None) or sha
        if MG.both_image(src, reg):
            return "ready"
        return "failed" if MG.both_state(src).get("state") == "failed" else "pending"

    sent_ids = {iid for iid, it in items.items() if (it or {}).get("sent")}
    mb, base = {}, {t: {"posted": 0, "scheduled": 0, "ready": 0, "review": 0, "fix_making": 0} for t in TYPES}
    import story_images as STI
    by_src = {}
    for sha, m in masters.items():
        if m.get("source"):
            by_src.setdefault(str(m["source"]), []).append((sha, m))
    for sha, m in masters.items():
        if not mine(m):
            continue
        r = dec.get(sha) or {}
        st = r.get("state")
        b = None if st else both(sha, m)
        t = STI.story_type(m)
        if not st and b == "ready":
            base[t]["review"] += 1
        if st == "fix":
            asked = str((r.get("fix") or {}).get("asked_at") or "")
            back = any(str(m2.get("added_at") or "") > asked and STI.story_type(m2) == t
                       for _s, m2 in by_src.get(str(m.get("source")), []))
            if not back and str(m.get("source")) not in sent_ids:
                base[t]["fix_making"] += 1
        if str(m.get("source")) in sent_ids:
            why = "; ".join([*(r.get("labels") or r.get("reasons") or []), r.get("note") or ""]).strip("; ") if st == "skipped" else ""
            mb.setdefault(str(m["source"]), []).append({"sha": sha, "added_at": m.get("added_at"), "decision": st,
                                                        "both": b or "ready", "why": why})
    jb = {}
    for j in (_read(STATE / "story_source_ledger.json", {}) or {}).get("jobs") or []:
        for s in j.get("sources") or []:
            if s.get("inspo_id") in sent_ids:
                jb.setdefault(s["inspo_id"], []).append({"state": j.get("state"), "ts": j.get("ts")})
    # posted / scheduled / ready for the model's Instagram Story account (the shortest one, like _finished_live)
    rw = (_read(STATE / "story_images.json", {}) or {}).get("runway") or {}
    try:
        import models as M
        acc_ids = {str(a.get("profile_id")) for a in M.accounts(M.load()) if a.get("model") == model}
    except Exception:  # noqa: BLE001
        acc_ids = set()
    ig = [a for a in rw.get("accounts") or [] if a.get("platform") == "instagram"]
    ig = [a for a in ig if a.get("account") in acc_ids] or ig
    acct = min(ig, key=lambda a: float(a.get("days_left") or 0)) if ig else None
    last = None
    for it in items.values():
        s = (it or {}).get("sent") or {}
        d = _dt(s.get("at")) if s and (model is None or s.get("model") in (None, model)) else None
        last = d if d and (last is None or d > last) else last
    start = last if last and (now - last).days < DAYS else now
    if acct:
        for t in TYPES:
            ty = (acct.get("types") or {}).get(t) or {}
            base[t]["ready"] = int(ty.get("finished") or 0)
            base[t]["scheduled"] = int(ty.get("scheduled") or 0)
        all_m = rp.get("story_masters") or {}
        for r in (rp.get("stories") or {}).values():
            if r.get("account") != acct.get("account") or r.get("status") != "published":
                continue
            at = _dt(r.get("at"))
            if at and at >= start and r.get("master") in all_m:
                base[STI.story_type(all_m[r["master"]])]["posted"] += 1
    return {"items": items, "masters_by_src": mb, "jobs_by_src": jb, "base": base, "now": now,
            "account": (acct or {}).get("label"), "cycle_start": start.isoformat(timespec="seconds")}


def needed_live(model: str = "M1") -> dict:
    """The one Story count (Sourcing -> Stories bars, the COO HUD / Board Supply and Do now rows all read this)."""
    li = live_inputs(model)
    out = flow(model, li["items"], li["masters_by_src"], li["jobs_by_src"], li["base"], li["now"])
    out.update(account=li["account"], cycle_start=li["cycle_start"])
    return out


def hold_live(now: datetime | None = None) -> dict:
    """review_queue: {master sha: sitting} held from Review + the open batches (all models)."""
    li = live_inputs(None, now)
    return review_hold(li["items"], li["masters_by_src"], li["jobs_by_src"], li["now"], None)


def stage_live(item_id: str, model: str = "M1") -> dict | None:
    li = live_inputs(model)
    it = li["items"].get(str(item_id))
    if not it or not it.get("sent"):
        return None
    return item_stage(it, li["masters_by_src"].get(str(item_id)) or [], li["jobs_by_src"].get(str(item_id)) or [], li["now"])


_flow_act = act


# ------------------------------------------------------------------ storycar-1203: automatic Story sources
AUTO_BY = "auto: positioning match"
AUTO_MAX_PER_RUN = 10        # TARGET: the burner reads each new creator once; a few a run keeps it human-paced


def auto_add(model: str = "M1", dry: bool = False, cards=None, ours=None, si=None) -> dict:
    """Vincent Dec 3 2026: creators whose positioning matches ours are added to the Story sources without Elle's approve; she can
    still remove one. The suggestion list above (same persona on a counted v2 card) is the match. A creator ever on the list (a row
    in story_inspo handles, removed by Elle or paused) is never added again by this."""
    if si is None:
        import story_inspo as si
    d = si._read()
    known = {_h(h) for h in (d.get("handles") or {})}
    if cards is None or ours is None:
        import market_poscards as MP
        cards, ours = MP._cards_live(), MP._ours_live()
    sug = suggested(model, cards, ours, known, set())
    rows = [r for r in sug["rows"] if r["handle"] not in known][:AUTO_MAX_PER_RUN]
    out = {"model": model, "dry": dry, "added": [], "reason": sug.get("reason") if not rows else None}
    for r in rows:
        if not dry:
            si.add_handle(r["handle"], by=AUTO_BY, note=("auto: " + r["why"])[:400])
        out["added"].append({"handle": r["handle"], "why": r["why"]})
    return out


if __name__ == "__main__":
    import argparse
    import json as _json
    _ap = argparse.ArgumentParser(prog="story_sources")
    _ap.add_argument("cmd", choices=["auto"])
    _ap.add_argument("--model", action="append")
    _ap.add_argument("--dry", action="store_true")
    _a = _ap.parse_args()
    _models = _a.model
    if not _models:
        import market_poscards as _MP
        _models = [m.get("id") for m in (_MP._ours_live() or []) if isinstance(m, dict) and m.get("id")]
    print(_json.dumps([auto_add(m, dry=_a.dry) for m in _models], indent=1))
