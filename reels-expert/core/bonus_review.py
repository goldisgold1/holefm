"""Bonus review queue: R-BONUS-REVIEW (COO HUD plan Task 7, Vincent Nov 22).

Vincent Nov 22: "the probelm with facebook that is overly senstive to sexual content in rrevuiew sthere need a BONUS content pipeline
that get from stage a , productions reel we make for Elle to review and approve which account to post on ( bonus account) and future
snapcaht if needed".

  Feed     every Stage A or Production Reel that passed the Instagram route (a person approved it in Reels Review, or it is live on
           Instagram) and has its media tool BOTH file, not yet decided for THAT file (a new BOTH file = a new decision).
  Decide   Elle (or Vincent) approves it for bonus and ticks the bonus accounts (Facebook now; a Snapchat row shows by itself once
           such an account exists), or rejects it for bonus with a reason or a note. A rejected Reel still posts on Instagram.
  Gate     may_post(ec, rv, profile, media): only approved + that account ticked + the same BOTH file. Read by
           repost_pipeline.fb_plan and reel_post.bonus_check once the rule is in the live table (live()).
  By hand  default until a Facebook poster works: each approved (Reel, account) is a "post by hand" item with the BOTH file link
           and a Done tick; Done adds the day's hand tick (stories.bonus_post_step, state/bonus_posts.json).
  Count    summary(): per bonus account today's Reels (bonus post rows + hand ticks, New York day) and Stories against target.

Store: state/bonus_review.json {"items": {"<ec>|<rv>": {status, accounts, labels, by, at, reasons, note, both, title, done}}}.
"""
from __future__ import annotations

import fcntl
import json
import os
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
STORE = STATE / "bonus_review.json"
RULE = "R-BONUS-REVIEW"
WORDS = ('Vincent 2026-11-22: "the probelm with facebook that is overly senstive to sexual content in rrevuiew sthere need a BONUS '
         'content pipeline that get from stage a , productions reel we make for Elle to review and approve which account to post on '
         '( bonus account) and future snapcaht if needed"')
REASONS = ["Too sexual for Facebook", "Nudity or see-through", "Other"]
DECIDERS = ("Elle", "Vincent")
STAGES = ("stage_a", "production")
PLATFORMS = ("facebook", "snapchat")
FEED_DAYS = 14          # Reels approved / live on Instagram in the last 14 days feed the queue
NY = ZoneInfo("America/New_York")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime | None = None) -> str:
    return (d or _now()).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts(v) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def key(ec_id: str, rv_id: str) -> str:
    return f"{ec_id}|{rv_id}"


def _load() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("items"), dict):
            return d
    except (OSError, ValueError):
        pass
    return {"items": {}}


@contextmanager
def _locked():
    STORE.parent.mkdir(parents=True, exist_ok=True)
    with open(STORE.with_suffix(".lock"), "w") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        d = _load()
        yield d
        tmp = STORE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, STORE)


# ------------------------------------------------------------------------------------------------ accounts + rule
def bonus_accounts() -> list[dict]:
    """Live bonus accounts that can get a Reel: Facebook now, Snapchat once one exists. Fails closed (no account = nothing ticks)."""
    try:
        import funnels as F
        out = []
        for p in F.profiles(include_archived=False, include_bonus=True):
            if not isinstance(p, dict) or not p.get("bonus_of") or p.get("archived") or p.get("discarded"):
                continue
            if p.get("platform") in PLATFORMS:
                out.append({"id": p.get("id"), "label": p.get("label") or p.get("handle") or p.get("id"), "platform": p.get("platform")})
        return out
    except Exception:  # noqa: BLE001
        return []


def live(table: dict | None = None) -> bool:
    """True once R-BONUS-REVIEW is in the live rule table (code gates switch on with the rule, never before)."""
    try:
        if table is None:
            import rules_of_record as RR
            table = RR.load() or {}
        return any(r.get("id") == RULE for r in table.get("rules") or [] if isinstance(r, dict))
    except Exception:  # noqa: BLE001
        return False


# ------------------------------------------------------------------------------------------------ feed
def candidates(reels: list, store: dict) -> list[dict]:
    """Rows {"ec_id","rv_id","stage","both","title","account","thumb","approved"} -> the ones waiting for a bonus decision."""
    items = (store or {}).get("items") or {}
    out = []
    for r in reels or []:
        if r.get("stage") not in STAGES or not r.get("approved") or not r.get("both"):
            continue
        k = key(r.get("ec_id"), r.get("rv_id"))
        d = items.get(k)
        if d and d.get("both") == r["both"]:
            continue
        out.append({**r, "key": k, "again": bool(d), "was": (d or {}).get("status")})
    return out


def _stage_of(test_id, camps: dict) -> str | None:
    if not test_id:
        return None
    if test_id not in camps:
        try:
            import state as S
            camps[test_id] = S.get_campaign(test_id) or {}
        except Exception:  # noqa: BLE001
            camps[test_id] = {}
    st = str(camps[test_id].get("ofm_stage") or camps[test_id].get("stage") or "")
    if st == "account_qualification":
        return "qual"
    try:
        import review_queue as RQ
        return "stage_a" if st in RQ.STAGE_A else "production" if st in RQ.PRODUCTION else None
    except Exception:  # noqa: BLE001
        return None


def reels_from_records(now: datetime | None = None) -> list[dict]:
    """The feed rows from records (run by the review cache refresher, never inside a request): Reels approved in Reels Review or
    live on Instagram in the last FEED_DAYS, with the BOTH check and a signed video link."""
    import review_queue as RQ
    import reel_workspace as RW
    now = now or _now()
    since = now - timedelta(days=FEED_DAYS)
    rq = (RQ._store().get("items") or {})
    camps: dict = {}
    rows: dict = {}
    for card in RW._read().get("cards") or []:
        for v in card.get("variants") or []:
            out = v.get("output")
            if not out:
                continue
            mine = rq.get(v.get("id")) or {}
            ps = v.get("publication_sync") or {}
            appr = mine.get("state") == "approved" and mine.get("output") == out and (_ts(mine.get("at")) or now) >= since
            on_ig = bool(ps.get("url")) and (_ts(ps.get("published_at")) or since - timedelta(days=1)) >= since
            if not (appr or on_ig):
                continue
            tid = mine.get("test_id") or ps.get("test_id")
            stage = _stage_of(tid, camps) or ("stage_a" if card.get("stage") == "stage_a" else None)
            if stage not in STAGES:
                continue
            rows[key(card["id"], v["id"])] = {"ec_id": card["id"], "rv_id": v["id"], "stage": stage, "both": out,
                                              "title": RQ._clean(card.get("title"), 140), "approved": True,
                                              "account": RQ._handle(None, (card.get("workspace") or {}).get("profile_id") or card.get("profile_id")),
                                              "ig_url": ps.get("url"), "approved_by": mine.get("by") if appr else None,
                                              "cluster": str(card.get("strategy_cluster") or "")}
    out = []
    for r in rows.values():
        why, _sha = RQ._both(r["both"])
        if why:
            continue
        out.append(r)
    return out


def _media(row: dict) -> dict:
    """Signed links for the BOTH file (video + poster); none when the file is not on the server."""
    try:
        import hashlib
        import review_queue as RQ
        p = RQ._local(row.get("both") or "")
        if not p:
            return {"video": None, "poster": None}
        tag = hashlib.sha1(str(p).encode()).hexdigest()[:8]
        return {"video": RQ._sign(RQ._placed(p, f"bonus/{row.get('rv_id')}-{tag}{p.suffix}")),
                "poster": RQ._sign(RQ._thumb(p, f"bonus-{row.get('rv_id')}", video=True))}
    except Exception:  # noqa: BLE001
        return {"video": None, "poster": None}


def hand_items(store: dict, accounts: list | None = None) -> list[dict]:
    """Approved (Reel, account) pairs not ticked Done yet: Elle posts these by hand until a Facebook poster works."""
    labels = {a["id"]: a["label"] for a in (accounts if accounts is not None else bonus_accounts())}
    out = []
    for k, d in sorted(((store or {}).get("items") or {}).items(), key=lambda kv: str(kv[1].get("at") or "")):
        if d.get("status") != "approved":
            continue
        for pid in d.get("accounts") or []:
            if (d.get("done") or {}).get(pid):
                continue
            ec, _, rv = k.partition("|")
            out.append({"key": k, "ec_id": ec, "rv_id": rv, "account": pid,
                        "account_label": labels.get(pid) or (d.get("labels") or {}).get(pid) or pid,
                        "both": d.get("both"), "title": d.get("title") or rv, "approved_by": d.get("by"), "at": d.get("at")})
    return out


def view(person: str, reels: list | None = None, store: dict | None = None, accounts: list | None = None) -> dict:
    """The Bonus tab: waiting Reels (with the BOTH video), the bonus accounts (all ticked by default), the reject reasons and the
    'post by hand' list."""
    store = _load() if store is None else store
    accounts = bonus_accounts() if accounts is None else accounts
    reels = reels_from_records() if reels is None else reels
    waiting = []
    for c in candidates(reels, store):
        waiting.append({**c, **_media(c), "accounts": [{**a, "ticked": True} for a in accounts]})
    waiting.sort(key=lambda r: (r.get("stage") != "stage_a", str(r.get("rv_id"))))
    hand = [{**h, "video": _media(h)["video"]} for h in hand_items(store, accounts)]
    return {"waiting": waiting, "accounts": accounts, "reasons": list(REASONS), "hand": hand,
            "can_decide": person in DECIDERS, "live": live(), "rule": RULE,
            "snapchat": any(a.get("platform") == "snapchat" for a in accounts)}


# ------------------------------------------------------------------------------------------------ decisions
def decide(person: str, k: str, action: str, accounts: list | None = None, reasons: list | None = None, note: str = "",
           both: str | None = None, title: str = "") -> dict:
    if person not in DECIDERS:
        raise PermissionError("only Elle (COO) or Vincent decide bonus Reels")
    if action not in ("approve", "reject"):
        raise ValueError("action is approve or reject")
    if "|" not in str(k or ""):
        raise ValueError("unknown Reel")
    if not both:
        row = next((r for r in reels_from_records() if key(r["ec_id"], r["rv_id"]) == k), None)
        if not row:
            raise ValueError("This Reel is not in the bonus queue any more.")
        both, title = row["both"], title or row.get("title") or ""
    note = str(note or "").strip()[:1000]
    rec = {"status": "approved" if action == "approve" else "rejected", "by": person, "at": _iso(), "both": both,
           "title": str(title or "")[:160], "note": note, "reasons": [], "accounts": [], "labels": {}, "done": {}}
    if action == "approve":
        live_acc = {a["id"]: a for a in bonus_accounts()}
        picked = list(dict.fromkeys(str(a or "").strip() for a in accounts or [] if str(a or "").strip()))
        if not picked:
            raise ValueError("Tick at least one bonus account (or Reject for bonus).")
        bad = [a for a in picked if a not in live_acc]
        if bad:
            raise ValueError("not a live bonus account: " + ", ".join(bad))
        rec["accounts"], rec["labels"] = picked, {a: live_acc[a]["label"] for a in picked}
    else:
        rs = [str(r) for r in reasons or [] if str(r) in REASONS]
        if not rs and not note:
            raise ValueError("Pick a reason or write a note.")
        rec["reasons"] = rs
    with _locked() as d:
        old = d["items"].get(k) or {}
        if old.get("history") or old.get("status"):
            rec["history"] = (old.get("history") or [])[-9:] + [{x: old.get(x) for x in ("status", "by", "at", "both", "accounts")}]
        d["items"][k] = rec
    _log({"person": person, "action": f"bonus_{action}", "key": k, "both": both, "accounts": rec["accounts"],
          "reasons": rec["reasons"], "note": note[:300]})
    msg = (f"Approved for bonus on {len(rec['accounts'])} account{'s' if len(rec['accounts']) != 1 else ''}. "
           "Until a Facebook poster works it is on your 'post by hand' list." if action == "approve"
           else "Rejected for bonus. It still posts on Instagram.")
    return {"ok": True, "key": k, "status": rec["status"], "accounts": rec["accounts"], "message": msg}


def _hand_tick(pid: str, by: str) -> None:
    import stories as ST
    ST.bonus_post_step(pid, "reels", 1, by=by)


def done(person: str, k: str, pid: str) -> dict:
    """Elle posted the BOTH file by hand on one ticked account: Done (once; a second click changes nothing)."""
    if person not in DECIDERS:
        raise PermissionError("only Elle (COO) or Vincent tick bonus posts")
    with _locked() as d:
        rec = d["items"].get(k) or {}
        if rec.get("status") != "approved" or pid not in (rec.get("accounts") or []):
            raise ValueError("This account was not ticked for this Reel.")
        if (rec.get("done") or {}).get(pid):
            return {"ok": True, "key": k, "account": pid, "again": True, "message": "Already ticked Done."}
        rec.setdefault("done", {})[pid] = {"by": person, "at": _iso()}
    _hand_tick(pid, person)
    _log({"person": person, "action": "bonus_done", "key": k, "account": pid})
    return {"ok": True, "key": k, "account": pid, "message": "Done: counted as posted today."}


def _log(row: dict) -> None:
    try:
        with open(STATE / "review_log.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": _iso(), "label": "bonus_review", **row}, ensure_ascii=False) + "\n")
    except OSError:
        pass


# ------------------------------------------------------------------------------------------------ gate
def _same_file(rv_id: str, media: str, both: str) -> bool:
    if not media or media == both:
        return True
    try:
        import reel_post as RP
        return RP._captioned_from(str(rv_id), str(media)) == both
    except Exception:  # noqa: BLE001  cannot prove it is the same file = not the approved file
        return False


def may_post(ec_id: str, rv_id: str, profile_id: str, media: str, store: dict | None = None) -> tuple[bool, str]:
    d = ((store if store is not None else _load()).get("items") or {}).get(key(ec_id, rv_id))
    if not d:
        return False, "not approved for bonus"
    if d.get("status") == "rejected":
        return False, "rejected for bonus: " + (", ".join(d.get("reasons") or []) or str(d.get("note") or "no reason given"))
    if d.get("status") != "approved":
        return False, "not approved for bonus"
    if profile_id not in (d.get("accounts") or []):
        return False, f"{(d.get('labels') or {}).get(profile_id) or profile_id} was not ticked"
    if not _same_file(rv_id, media, d.get("both")):
        return False, "new file since the approval: review it again"
    return True, f"approved for bonus by {d.get('by')}"


# ------------------------------------------------------------------------------------------------ HUD
def _ny_day(v) -> str | None:
    t = _ts(v)
    return t.astimezone(NY).date().isoformat() if t else None


def summary(now: datetime | None = None, rows: list | None = None, ticks: dict | None = None, accounts: list | None = None,
            daily: dict | None = None, store: dict | None = None, waiting: int | None = None) -> dict:
    """For the COO HUD: how many Reels wait for a bonus decision, and per bonus account today's Reels and Stories vs target."""
    now = now or _now()
    today = now.astimezone(NY).date().isoformat()
    if rows is None:
        try:
            rows = (json.loads((STATE / "reel_posts.json").read_text(encoding="utf-8")) or {}).get("posts") or []
        except (OSError, ValueError):
            rows = []
    if ticks is None:
        try:
            ticks = json.loads((STATE / "bonus_posts.json").read_text(encoding="utf-8")) or {}
        except (OSError, ValueError):
            ticks = {}
    accounts = bonus_accounts() if accounts is None else accounts
    if daily is None:
        try:
            import stories as ST
            daily = ST.bonus_daily()
        except Exception:  # noqa: BLE001
            daily = {}
    store = _load() if store is None else store
    tgt = (daily or {}).get("targets") or {}
    ch = {c.get("id"): c for c in (daily or {}).get("channels") or []}
    out = []
    for a in accounts:
        pid = a["id"]
        n = sum(1 for r in rows if r.get("kind") == "bonus" and r.get("profile_id") == pid and r.get("content_type") != "story"
                and r.get("status") not in ("failed", "cancelled", "error")
                and _ny_day(r.get("published_at") or r.get("sent_at") or r.get("scheduled_for") or r.get("at")) == today)
        n += int(((ticks or {}).get(pid) or {}).get(today) or 0)
        c = ch.get(pid) or {}
        via = c.get("via")
        route = "Zernio" if via == "zernio" else "AdsPower poster" if via == "adspower" else "AdsPower poster waiting"
        out.append({"id": pid, "label": a.get("label") or pid, "platform": a.get("platform"), "reels_today": n,
                    "reels_target": int(tgt.get("reels", 3)), "stories_today": int(((c.get("stories") or {}).get("today")) or 0),
                    "stories_target": int(tgt.get("stories", 3)), "route": route})
    if waiting is None:   # the Bonus tab's last snapshot (read only: never builds, never asks for a refresh)
        try:
            import review_cache as RC
            waiting = int((RC.peek("bonus") or {}).get("waiting") or 0)
        except Exception:  # noqa: BLE001
            waiting = 0
    return {"waiting": waiting, "accounts": out, "hand": len(hand_items(store, accounts)), "live": live(), "rule": RULE}


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    print(json.dumps(summary(), indent=1, default=str))
