"""COO HUD (plan docs/superpowers/plans/2026-11-22-coo-hud.md, Task 5; Vincent Nov 22 "Approve, build it", mockup v3).

Elle's one page, built from records: Review counts, Bonus row, account demand, her accounts, Sourcing badges, latest posts,
Publishing (phone vs Zernio + music list), Story taps, her day, weekly. GET /api/coo/v1 (dashboard/app.py) -> api_get.

Rules this file keeps:
- First paint reads records and snapshots only (sources()). It never calls review_queue.build(), a scraper, or the network.
  Review counts come from review_cache.peek() (no refresh is asked from a request); Review / Sourcing items load in their tabs.
- Elle's view carries no money, no positioning decisions, no chat, no funnel tests. build() copies NAMED fields only, so a
  forbidden key added later to a source record never leaks (test: tests/test_coo_hud_1122.py, recursive key walk).
- A missing record says "not on record" (None in a number), never a guess.
- Vincent may open Elle's view (can_switch); Elle never opens Vincent's (his views keep their own 403).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
NY = ZoneInfo("America/New_York")
ICT = ZoneInfo("Asia/Bangkok")
PEOPLE = ("Vincent", "Elle")
NOR = "not on record"
FORBIDDEN = {"net", "bank", "money", "spend", "revenue", "positioning", "positionings", "fit", "chat", "funnel", "funnel_test"}
# ap1128 Q: the autopilot's shadow record (autopilot_shadow lines) and the "Autopilot today" fold carry positioning numbers
# (builder K's evidence: rates, lines, reads, profile visits). None of these keys ever reaches Elle (elle_strip, server side).
# A separate set: FORBIDDEN is also read as a permission list elsewhere (job_draft), so it is not widened.
SHADOW_FORBIDDEN = {"would_do", "did", "agree", "switch", "ap", "by_look", "shadow", "reach", "profile_visits", "pv_rate",
                    "pv_target", "vpr"}
SHADOW_STEPS = {"autopilot"}   # today_view's "Autopilot today" step (Vincent only)


def elle_strip(obj):
    """ap1128 Q: a copy of an answer for Elle with the shadow record and "Autopilot today" taken out at any depth: SHADOW_FORBIDDEN
    keys, an "evidence" that is a record (a dict; a plain word like "unproven" stays) and any step whose key is in SHADOW_STEPS.
    Never changes its input."""
    if isinstance(obj, dict):
        return {k: elle_strip(v) for k, v in obj.items()
                if k not in SHADOW_FORBIDDEN and not (k == "evidence" and isinstance(v, (dict, list)))}
    if isinstance(obj, list):
        return [elle_strip(v) for v in obj if not (isinstance(v, dict) and v.get("key") in SHADOW_STEPS)]
    return obj
REVIEW_TABS = ("stage_a", "production", "stories", "carousels", "remakes", "qual", "bonus")
REVIEW_LABEL = {"stage_a": "Stage A", "production": "Production", "stories": "Stories", "carousels": "Carousels",
                "remakes": "Remakes", "qual": "Stage A (legacy)", "bonus": "Bonus"}
MINE = {"login", "account_setup", "account_status", "approval", "creator_handles"}   # never funnel_test (CEO-only, Nov 12)
TYPE_LABEL = {"login": "Login", "account_setup": "Account setup", "account_status": "Account Status",
              "approval": "Approval", "creator_handles": "Creator handles", "blocker": "Blocker"}
STAGE = {None: "Setup", "not_started": "Setup", "qualification": "Stage A (legacy)", "qualifying": "Stage A (legacy)",
         "stage_a": "Stage A", "stage_b": "Production", "production": "Production", "bonus": "Bonus"}
FAMILY = {"outfit": "Outfits", "background": "Backgrounds", "us_item": "US items"}
WEEKLY = (("w-review", "Ops numbers before the Monday review", "Monday"), ("w-pulse", "Thursday Pulse (you lead)", "Thursday"),
          ("w-accounts", "Friday account plan with Vincent", "Friday"))
BAD_POST = ("failed", "cancelled", "error", "canceled")
MEMO_S = 60
_MEMO: dict = {}
_MLOCK = threading.Lock()
# [gaps-1122] The first read after a restart took ~10 s. The view is served at once from the last finished one (memory, else
# the disk copy under state/ after a restart) and ONE background thread refreshes it when older than MEMO_S (the
# review_queue.list_payload pattern). Only a person with no view at all waits for the first build.
VIEW_DIR = Path(os.environ.get("COO_VIEW_CACHE_DIR") or STATE / "coo_view_cache")
_VIEW: dict = {}
_VIEW_BUSY: set = set()
TAPS_MAX = 100000


# ------------------------------------------------------------------------------------------------ helpers
def _ts(v) -> datetime | None:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _ny(v) -> str | None:
    d = _ts(v)
    return d.astimezone(NY).strftime("%b %-d %H:%M") if d else None


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _handle(label: str) -> str:
    m = re.search(r"@[\w.]+", label or "")
    return m.group(0) if m else (label or "")


def _short(label: str) -> str:
    """'Scarlett Rose — @scarlett.isz.rose' -> '@scarlett.isz.rose'; 'IG19 scarlett_2_rosie' and
    'Facebook @Scarlett Rose ( FB1)' (a Page name, not a handle) stay as they are."""
    m = re.search(r"(?:^|[—-]\s*)(@[\w.]+)\s*$", label or "")
    return m.group(1) if m else (label or "")


def _read_json(name: str):
    with open(STATE / name, encoding="utf-8") as f:
        return json.load(f)


# ------------------------------------------------------------------------------------------------ readers (records only)
def _read_review(RC=None) -> dict:
    if RC is None:
        import review_cache as RC
    return {t: RC.peek(t) for t in REVIEW_TABS}   # peek only: never builds, never asks for a refresh


def _r_bonus():
    import bonus_review as BR
    return BR.summary(waiting=None)


def _r_demand():
    import account_demand as AD
    return AD.load().get("snapshot") or AD.view()


def _r_gone():
    """Archived or failed Instagram accounts (the pass-rate history) + who marked one "does not count" (Nov 22, lead)."""
    import account_demand as AD
    import funnels as F
    out = []
    for p in F.profiles(include_archived=True):
        if (p.get("platform") or "instagram") != "instagram" or p.get("bonus_of"):
            continue
        qf = p.get("qualification_failure")
        if not (p.get("archived") or qf):
            continue
        out.append({"id": p.get("id"), "label": p.get("label") or p.get("id"), "archived": bool(p.get("archived")),
                    "failed": bool(qf), "why": str((qf.get("reason") if isinstance(qf, dict) else qf) or p.get("archived_reason") or "")})
    return {"profiles": out, "excluded": AD.load().get("excluded") or {}}


def _r_pa_data():
    import post_accounts as PA
    return PA._data()


def _r_barracks():
    return ((_read_json("game_stats.json").get("coo") or {}).get("barracks")) or []


def _r_checklist():
    import checklist_auto as CA
    return CA.cached_all()


def _r_checks():
    import account_checks as AC
    return AC.account_rows(datetime.now(timezone.utc))


def _r_supply():
    import supply_refill as SR
    return SR.view()


def _r_carousel_need():
    import carousel_sourcing as CS
    return CS.needed_by_cluster()


def _r_story_need():
    import story_sources as SS   # storyflow-1125: one Story count for the Board and Sourcing
    return SS.needed_live("M1")


def _r_story_need_old():
    import story_inspo as SI
    import story_sources as SS
    d = SI._read()
    masters = []
    try:
        import repost_pipeline as RPL
        masters = list(((RPL._read() or {}).get("story_masters") or {}).values())
    except Exception:  # noqa: BLE001
        pass
    fin, _line = SS._finished_live("M1")
    return SS.needed("M1", list((d.get("items") or {}).values()), masters, fin)


def _r_looks():
    return _read_json("look_library.json")


def _r_reel_posts():
    return _read_json("reel_posts.json").get("posts") or []


def _r_carousel_posts():
    return _read_json("carousel_posts.json").get("posts") or []


def _r_publish():
    import publish_route as PR
    return PR.table()


def _r_pixel_posts():
    d = _read_json("pixel_story_posts.json")
    return d.get("posts") if isinstance(d, dict) else d


def _r_music():
    import music_list as ML
    return ML.view()


def _r_story_reads():
    return _read_json("story_reads.json")


def _r_mits():
    return _read_json("daily_mits.json")


def _r_plans():
    return _read_json("day_plans.json")


def _r_problems():
    return _read_json("problems.json").get("problems") or []


def _r_ops():
    return _read_json("ops_scorecard.json")


def _r_posting():   # postswitch-1123: the posting switch + AdsPower switch-on state (no AdsPower profile ids)
    import post_switch as PS
    ads = PS._ads()
    return {**PS.load(), "ads": {"live": {k: bool(v) for k, v in (ads.get("live") or {}).items()},
                                 "trials": {k: {"status": (v or {}).get("status")} for k, v in (ads.get("trials") or {}).items()},
                                 "accounts": sorted(set(ads.get("profiles") or {}) | {k.split(":")[0] for k in ads.get("trials") or {}})}}


def _posting(src: dict) -> dict:
    """postswitch-1123: Stop all banner, one row per posting account (paused?, AdsPower state), the last presses."""
    import post_switch as PS
    ps = src.get("posting")
    if not isinstance(ps, dict):
        return {"note": "not on record"}
    ads = ps.get("ads") or {}
    rows, seen = [], set()
    for a in list(src.get("post_accounts") or []) + list(((src.get("bonus") or {}).get("accounts")) or []):
        if not isinstance(a, dict) or not a.get("id") or a["id"] in seen:
            continue
        seen.add(a["id"])
        rows.append({"id": a["id"], "label": a.get("label") or a["id"], "platform": a.get("platform"),
                     "paused": (ps.get("paused") or {}).get(a["id"]),
                     "ads": PS.ads_state(a["id"], ads) if a["id"] in (ads.get("accounts") or []) else None})
    return {"stopped": ps.get("stopped"), "accounts": rows, "log": list(reversed((ps.get("log") or [])[-8:]))}


def posting_post(viewer: str | None, body: dict) -> tuple[dict, int]:
    """POST /api/coo/v1/posting {do: pause|resume|stop_all|resume_all|switch_on, account?, why?}. Elle or Vincent;
    switch_on (an AdsPower account's first go) is Vincent's only."""
    import post_switch as PS
    if viewer not in PEOPLE:
        return {"error": "Sign in to hole.fm as Elle or Vincent."}, 401
    body = body if isinstance(body, dict) else {}
    do, acct, why = str(body.get("do") or ""), str(body.get("account") or "").strip(), str(body.get("why") or "")[:200]
    if do not in ("pause", "resume", "stop_all", "resume_all", "switch_on"):
        return {"error": "do is pause, resume, stop_all, resume_all or switch_on"}, 400
    if do in ("pause", "resume", "switch_on") and not re.fullmatch(r"[\w.:-]{1,120}", acct):
        return {"error": "Pick the account."}, 400
    try:
        if do == "pause":
            PS.pause(acct, viewer, why)
        elif do == "resume":
            PS.resume(acct, viewer)
        elif do == "stop_all":
            PS.stop_all(viewer, why)
        elif do == "resume_all":
            PS.resume_all(viewer, why)
        else:
            PS.switch_on(acct, viewer)
    except PermissionError as exc:
        return {"error": str(exc)}, 403
    except ValueError as exc:
        return {"error": str(exc)}, 400
    _after_write(("posting",))
    return {"ok": True, "allowed": PS.allowed(acct)[0] if acct else None}, 200


def _r_adspower(run=None):   # adsp-1123: AdsPower service state, same check as the System Tracker (systemctl adspower.service)
    if run is None:
        import subprocess

        def run():
            return subprocess.run(["systemctl", "show", "adspower.service", "--no-pager", "-pActiveState", "-pActiveEnterTimestamp"],
                                  capture_output=True, text=True, timeout=10).stdout
    kv = dict(x.split("=", 1) for x in (run() or "").splitlines() if "=" in x)
    st = kv.get("ActiveState")
    return {"up": None if not st else st == "active", "state": st, "since": kv.get("ActiveEnterTimestamp")}


def _r_phone():   # phone-1122: phone presence from the PC heartbeat + phone jobs due (core/phone_watch)
    import phone_watch as PW
    return PW.live_status()


def _r_burners():
    import burner_pool as BP
    return BP.status()


def _auth_for(pids, CC=None, S=None) -> dict:
    """[gaps-1122] Login status per account from control_center._account_auth (read-only). Copies the status words and source
    labels ONLY: no cookie, token, password or reason text ever enters the view. has_reads = Instagram Insights were read for
    the account at all (without them "no failure" is not an ok, it is unknown)."""
    if CC is None:
        import control_center as CC
    if S is None:
        S = CC.S
    out = {}
    for pid in pids:
        try:
            a = CC._account_auth(pid) or {}
        except Exception:  # noqa: BLE001  that account stays unknown
            continue
        try:
            has = bool((S.get_my_reels(pid) or {}).get("reels"))
        except Exception:  # noqa: BLE001
            has = False
        out[pid] = {"login_required": bool(a.get("login_required")), "has_reads": has,
                    "sources": [{"label": str(s.get("label") or s.get("source") or "")[:40]}
                                for s in a.get("sources") or [] if isinstance(s, dict)]}
    return out


READERS = {"review": _read_review, "bonus": _r_bonus, "demand": _r_demand, "gone": _r_gone, "pa_data": _r_pa_data, "barracks": _r_barracks,
           "checklist": _r_checklist, "checks": _r_checks, "supply": _r_supply, "carousel_need": _r_carousel_need,
           "story_need": _r_story_need, "looks": _r_looks, "reel_posts": _r_reel_posts, "carousel_posts": _r_carousel_posts,
           "publish": _r_publish, "pixel_posts": _r_pixel_posts, "music": _r_music, "story_reads": _r_story_reads,
           "mits": _r_mits, "plans": _r_plans, "problems": _r_problems, "ops": _r_ops, "burners": _r_burners, "phone": _r_phone,
           "adspower": _r_adspower, "posting": _r_posting, "outputs": lambda: _r_outputs()}


def _r_outputs():
    """REVIEWER Nov 29: the machine reviewer's outputs of the week (core/machine_review.outputs_card). Records only."""
    import machine_review as MR
    return MR.outputs_card()


def sources(now: datetime | None = None, readers: dict | None = None, memo: bool = True) -> dict:
    """Every record the view needs; a reader that fails gives None (the section says "not on record"). 60 s memo."""
    if memo:
        with _MLOCK:
            hit = _MEMO.get("src")
            if hit and time.time() - hit[0] < MEMO_S:
                return hit[1]
    readers = readers or READERS
    out, errors = {}, {}
    for k, fn in readers.items():
        try:
            out[k] = fn()
        except Exception as exc:  # noqa: BLE001  one unreadable record never breaks the page
            out[k], errors[k] = None, type(exc).__name__
    out["post_accounts"] = out["warming"] = None
    if out.get("pa_data") is not None:   # the posting-account verdicts, from the same read
        try:
            import post_accounts as PA
            out["post_accounts"] = PA.rows(data=out["pa_data"])
            out["warming"] = out["pa_data"].get("warming")
        except Exception as exc:  # noqa: BLE001
            errors["post_accounts"] = type(exc).__name__
    out["auth"] = None
    if isinstance(out.get("post_accounts"), list):   # gaps-1122: login status per account (control_center._account_auth)
        try:
            out["auth"] = _auth_for([r.get("id") for r in out["post_accounts"] if isinstance(r, dict) and r.get("id")])
        except Exception as exc:  # noqa: BLE001
            errors["auth"] = type(exc).__name__
    out.pop("pa_data", None)
    out["now_s"] = time.time()
    out["errors"] = errors
    if memo:
        with _MLOCK:
            _MEMO["src"] = (time.time(), out)
    return out


# ------------------------------------------------------------------------------------------------ sections (pure)
def _review(snaps, now_s: float) -> dict:
    if not isinstance(snaps, dict):
        return {"tabs": [{"key": t, "label": REVIEW_LABEL[t], "waiting": None} for t in REVIEW_TABS], "reels_waiting": None,
                "next_slot_in_min": None, "age_s": None, "warming": True, "note": NOR}
    tabs, ages, nxt, warming = [], [], [], False
    for t in REVIEW_TABS:
        s = snaps.get(t)
        if not isinstance(s, dict) or "built_at" not in s:
            warming = True
            tabs.append({"key": t, "label": REVIEW_LABEL[t], "waiting": None})
            continue
        items = s.get("items") or []
        n = len(items) if t == "qual" else _int(s.get("waiting")) or 0
        tabs.append({"key": t, "label": REVIEW_LABEL[t], "waiting": n})
        ages.append(max(0, int(now_s - float(s.get("built_at") or 0))))
        if t in ("stage_a", "production"):
            nxt += [_int(i.get("slot_in_min")) for i in items if isinstance(i, dict) and _int(i.get("slot_in_min")) is not None]
    reel = [x["waiting"] for x in tabs if x["key"] in ("stage_a", "production") and x["waiting"] is not None]
    return {"tabs": tabs, "reels_waiting": sum(reel) if reel else None, "next_slot_in_min": min(nxt) if nxt else None,
            "age_s": max(ages) if ages else None, "warming": warming}


def _bonus(b) -> dict:
    if not isinstance(b, dict):
        return {"waiting": None, "accounts": [], "note": NOR}
    acc = [{"id": a.get("id"), "label": a.get("label"), "reels_today": _int(a.get("reels_today")),
            "reels_target": _int(a.get("reels_target")), "stories_today": _int(a.get("stories_today")),
            "stories_target": _int(a.get("stories_target")), "route": a.get("route")}
           for a in b.get("accounts") or [] if isinstance(a, dict)]
    return {"waiting": _int(b.get("waiting")), "accounts": acc, "live": bool(b.get("live"))}


def _gone(g) -> dict:
    """The archived / failed accounts with their "does not count" mark (a reason is required to set one)."""
    if not isinstance(g, dict) or not isinstance(g.get("profiles"), list):
        return {"accounts": [], "left_out": None, "note": NOR}
    ex = g.get("excluded") if isinstance(g.get("excluded"), dict) else {}
    rows = []
    for p in g["profiles"]:
        if not isinstance(p, dict):
            continue
        e = ex.get(p.get("id")) if isinstance(ex.get(p.get("id")), dict) else None
        rows.append({"id": p.get("id"), "label": _short(str(p.get("label") or "")) if "@" in str(p.get("label") or "")
                     else p.get("label"), "archived": bool(p.get("archived")), "failed": bool(p.get("failed")),
                     "why": str(p.get("why") or "")[:200] or None,
                     "left_out": {k: e.get(k) for k in ("by", "at", "why")} if e else None})
    return {"accounts": rows, "left_out": sum(1 for r in rows if r["left_out"])}


def _demand(d, gone=None) -> dict:
    hist = _gone(gone)
    if not isinstance(d, dict) or not isinstance(d.get("models"), list):
        return {"models": [], "hidden": [], "at": None, "history": hist, "note": NOR}
    rows, hidden = [], []
    for r in d["models"]:
        if not isinstance(r, dict):
            continue
        if not r.get("show"):
            hidden.append({"model": r.get("model"), "name": r.get("name")})
            continue
        rt = r.get("rate") if isinstance(r.get("rate"), dict) else {}
        ov = r.get("override") if isinstance(r.get("override"), dict) else None
        rows.append({k: r.get(k) for k in ("model", "name", "target", "qualified", "on_way", "need", "raw", "make", "title",
                                           "math", "target_source", "passed_all", "failed_all", "left_out", "results",
                                           "window")}
                    | {"rate": {k: rt.get(k) for k in ("pct", "source", "passed", "failed")},
                       "override": {k: ov.get(k) for k in ("make", "by", "at", "why")} if ov else None})
    return {"models": rows, "hidden": hidden, "at": d.get("at"), "history": hist}


def _logins(a) -> dict:
    """ok / needs login / unknown. "ok" only when Insights were read and no saved login failure exists."""
    if not isinstance(a, dict):
        return {"status": "unknown", "sources": []}
    srcs = [str(s.get("label") or "") for s in a.get("sources") or [] if isinstance(s, dict)]
    if a.get("login_required"):
        return {"status": "needs login", "sources": srcs}
    return {"status": "ok" if a.get("has_reads") else "unknown", "sources": []}


def _burners(b) -> dict:
    """Burner profiles (core/burner_pool.status): how many can work now; names and state words only."""
    if not isinstance(b, dict) or not isinstance(b.get("burners"), list):
        return {"total": None, "ready": None, "needs_sign_in": None, "cooling": None, "rows": [], "note": NOR}
    rows = [{"name": str(x.get("name") or x.get("id") or ""), "state": str(x.get("state") or "")}
            for x in b["burners"] if isinstance(x, dict)]
    return {"total": len(rows), "ready": sum(1 for r in rows if r["state"] == "ready"),
            "needs_sign_in": sum(1 for r in rows if r["state"] == "needs sign-in"),
            "cooling": sum(1 for r in rows if r["state"] == "cooling down"), "rows": rows}


def _accounts(src: dict) -> list:
    pa = src.get("post_accounts")
    if not isinstance(pa, list):
        return []
    bar = [b for b in src.get("barracks") or [] if isinstance(b, dict)]
    cl = {a.get("profile_id"): a for a in ((src.get("checklist") or {}).get("accounts") or []) if isinstance(a, dict)}
    checks = src.get("checks") if isinstance(src.get("checks"), dict) else {}
    auth = src.get("auth") if isinstance(src.get("auth"), dict) else {}
    warming = src.get("warming")
    out = []
    for r in pa:
        pid, label = r.get("id"), r.get("label") or r.get("id")
        b = next((x for x in bar if x.get("handle") and (x["handle"] in label or _short(label) == x["handle"]
                                                          or _short(label) in x["handle"])), {})
        c = cl.get(pid)
        ck = None
        if c and isinstance(c.get("rows"), list):
            req = [x for x in c["rows"] if isinstance(x, dict) and x.get("required", True)]
            ck = {"done": sum(1 for x in req if x.get("confirmed")), "total": len(req),
                  "left": [x.get("label") for x in req if not x.get("confirmed")]}
        elif r.get("platform") != "facebook" and r.get("stage") not in (None, "not_started"):
            ck = {"done": None, "total": None, "left": [], "state": "done"}
        st = checks.get(pid) if isinstance(checks.get(pid), dict) else None
        status = st.get("state") if st else None
        stage = b.get("stage") or STAGE.get(r.get("stage"), str(r.get("stage") or "Setup"))
        lg = _logins(auth.get(pid))
        red = (b.get("state") == "red") or bool(ck and ck.get("left")) or status in ("warn", "flagged", "bad") \
            or lg["status"] == "needs login"
        out.append({"id": pid, "label": _short(label), "platform": r.get("platform"), "stage": stage, "day": _int(b.get("day")),
                    "checklist": ck,
                    "warmup": (warming.get(pid) or "no") if isinstance(warming, dict) and r.get("platform") != "facebook" else None,
                    "logins": lg, "status": status,
                    "status_note": (st.get("server") or {}).get("detail") if st and isinstance(st.get("server"), dict) else None,
                    "carousels": r.get("carousel") is None, "stories": r.get("story") is None,
                    "why_not": {"carousels": r.get("carousel"), "stories": r.get("story")},
                    "next": b.get("next"), "owner": b.get("owner"), "state": "red" if red else "ok"})
    out.sort(key=lambda a: (a["state"] != "red", a["platform"] == "facebook"))
    return out


def _inputs(src: dict) -> dict:
    sup = src.get("supply")
    nxt = (sup or {}).get("next") if isinstance(sup, dict) else None
    short = sum(1 for r in nxt if isinstance(r, dict) and (_int(r.get("have")) or 0) < (_int(r.get("need")) or 0)) \
        if isinstance(nxt, list) else None
    cn = src.get("carousel_need")
    car = sum(_int(r.get("need")) or 0 for r in cn if isinstance(r, dict) and r.get("state") == "confirmed") \
        if isinstance(cn, list) else None
    sn = src.get("story_need")
    sto = _int(sn.get("total")) if isinstance(sn, dict) else None
    looks = []
    ent = (src.get("looks") or {}).get("entries") if isinstance(src.get("looks"), dict) else None
    if isinstance(ent, dict):
        n = {}
        for e in ent.values():
            if isinstance(e, dict) and e.get("status") == "active":
                n[e.get("family")] = n.get(e.get("family"), 0) + 1
        looks = [{"family": FAMILY.get(f, str(f)), "live": n.get(f, 0), "gap": None} for f in FAMILY]
    # coo-board-1122: the rows behind each count (the Board names the clusters and Story types), copied by name only
    reels_rows = [{"cluster": r.get("cluster"), "have": _int(r.get("have")) or 0, "need": _int(r.get("need")) or 0}
                  for r in nxt if isinstance(r, dict) and (_int(r.get("have")) or 0) < (_int(r.get("need")) or 0)] \
        if isinstance(nxt, list) else None
    carousel_rows = [{"cluster": r.get("cluster"), "need": _int(r.get("need")) or 0} for r in cn
                     if isinstance(r, dict) and r.get("state") == "confirmed"] if isinstance(cn, list) else None
    story_rows = [{"type": r.get("type"), "label": r.get("label") or str(r.get("type") or "").replace("_", " "),
                   "need": _int(r.get("need")) or 0, "ready": _int(r.get("ready")), "sent_waiting": _int(r.get("sent_waiting"))}
                  for r in sn.get("types") or [] if isinstance(r, dict)] if isinstance(sn, dict) else None
    return {"reels_short": short, "carousels_needed": car, "stories_needed": sto, "looks": looks,
            "reels_rows": reels_rows, "carousel_rows": carousel_rows, "story_rows": story_rows,
            "stories_next_pick": sn.get("next_pick") if isinstance(sn, dict) else None}


def _post_row(p: dict, names: dict) -> dict:
    when = p.get("published_at") or p.get("scheduled_for") or p.get("sent_at") or p.get("at")
    why = p.get("error") or p.get("reason") or p.get("platform_error") or p.get("cancel_reason")
    return {"account": names.get(p.get("profile_id")) or p.get("profile_id"), "when_ny": _ny(when), "_t": str(_ts(when) or ""),
            "status": str(p.get("status") or "unknown"), "why": str(why)[:160] if why else None, "url": p.get("post_url")}


def _latest(rows: list, n: int = 3) -> list:
    rows = sorted(rows, key=lambda r: r["_t"], reverse=True)[:n]
    rows.sort(key=lambda r: r["status"] not in BAD_POST)
    for r in rows:
        r.pop("_t", None)
    return rows


def _posts(src: dict) -> dict:
    gone = (src.get("gone") or {}).get("profiles") if isinstance(src.get("gone"), dict) else None
    names = {r.get("id"): _short(r.get("label") or "") for r in (gone or []) if isinstance(r, dict)}
    names.update({r.get("id"): _short(r.get("label") or "") for r in src.get("post_accounts") or [] if isinstance(r, dict)})
    rp = src.get("reel_posts")
    if not isinstance(rp, list):
        return {"reels": None, "carousels": None, "stories": None, "facebook": None, "totals": None,
                "snapchat": {"future": True}, "note": NOR}
    reels = [p for p in rp if isinstance(p, dict) and p.get("kind") != "bonus" and p.get("platform", "instagram") != "facebook"]
    stories = [p for p in rp if isinstance(p, dict) and p.get("kind") == "bonus" and p.get("content_type") == "story"]
    fb = [p for p in rp if isinstance(p, dict) and p.get("platform") == "facebook"]
    cp = src.get("carousel_posts")
    tot = {"published": 0, "cancelled": 0, "failed": 0}
    for p in reels:
        s = str(p.get("status") or "")
        k = "published" if s in ("published", "posted") else "cancelled" if s in ("cancelled", "canceled") else \
            "failed" if s in ("failed", "error") else None
        if k:
            tot[k] += 1
    return {"reels": _latest([_post_row(p, names) for p in reels]), "stories": _latest([_post_row(p, names) for p in stories]),
            "carousels": _latest([_post_row(p, names) for p in cp if isinstance(p, dict)]) if isinstance(cp, list) else None,
            "facebook": _latest([_post_row(p, names) for p in fb]), "totals": {"reels": tot}, "snapchat": {"future": True}}


def _publishing(src: dict) -> dict:
    pub = src.get("publish")
    routes = [{k: r.get(k) for k in ("content", "route", "music", "sticker", "state", "color", "why")}
              | {"late": [{k: x.get(k) for k in ("label", "at", "text")} for x in r.get("late") or [] if isinstance(x, dict)]}
              for r in pub if isinstance(r, dict)] if isinstance(pub, list) else None
    pp = src.get("pixel_posts")
    pp = [p for p in pp if isinstance(p, dict)] if isinstance(pp, list) else []
    last = max((p.get("saved_at") or "" for p in pp), default="") or None
    probs = src.get("problems")
    offline = None
    if isinstance(probs, list):
        offline = any(isinstance(p, dict) and p.get("status") == "open" and "phone offline" in str(p.get("title") or "").lower()
                      for p in probs)
    mus = src.get("music")
    music = [{"id": m.get("id"), "track": m.get("track"), "artist": m.get("artist"), "use": m.get("use") or [],
              "last_used": max((v for v in (m.get("last_used") or {}).values() if isinstance(v, str)), default=None), "found": m.get("state"),
              "active": m.get("active", True)}
             for m in mus if isinstance(m, dict)] if isinstance(mus, list) else None
    pw = src.get("phone") if isinstance(src.get("phone"), dict) else None
    if pw and pw.get("known"):   # phone-1122: the PC heartbeat is the record once it reports the phone
        offline = bool(pw.get("offline"))
    return {"routes": routes, "phone": {"online": None if offline is None else not offline, "last_seen": last,
                                        "poster_on": any(not p.get("dry_run") for p in pp), "watch": pw},
            "adspower": src.get("adspower") if isinstance(src.get("adspower"), dict) else {"up": None},   # adsp-1123
            "posting": _posting(src),   # postswitch-1123
            "music": music}


def _taps(src: dict, now: datetime) -> list:
    pa = src.get("post_accounts")
    if not isinstance(pa, list):
        return []
    reads = src.get("story_reads") if isinstance(src.get("story_reads"), dict) else {}
    today = now.astimezone(NY).date().isoformat()
    out = []
    for r in pa:
        if r.get("platform") != "instagram" or r.get("stage") not in ("stage_a", "stage_b"):
            continue
        days = reads.get(r.get("id")) if isinstance(reads.get(r.get("id")), dict) else {}
        own = sorted(d for d, v in days.items() if isinstance(v, dict) and not str(v.get("by") or "").startswith("zernio"))
        last = own[-1] if own else None
        out.append({"id": r.get("id"), "account": _short(r.get("label") or ""), "last_read": last,
                    "last_taps": _int((days.get(last) or {}).get("link_taps")) if last else None,
                    "last_views": _int((days.get(last) or {}).get("views")) if last else None,
                    "due": last != today, "story_on": r.get("story") is None})
    return out


def _day(src: dict, now: datetime, infer) -> dict:
    today = now.astimezone(ICT).date().isoformat()
    m = src.get("mits")
    slots = ((((m or {}).get("days") or {}).get(today) or {}).get("Elle") or {}).get("slots") if isinstance(m, dict) else None
    slots = slots if isinstance(slots, dict) else {}
    mits = [(slots.get(str(i)) or {}).get("text") if isinstance(slots.get(str(i)), dict) else None for i in (1, 2, 3)]
    pl = src.get("plans") if isinstance(src.get("plans"), dict) else {}
    rolled = ((pl.get("rolled") or {}).get("Elle")) or {}
    blocks = []
    for b in (((pl.get("days") or {}).get(today) or {}).get("Elle")) or []:
        if not isinstance(b, dict):
            continue
        t = b.get("card_title") or re.sub(r"\s*\(carried \d+ days?\)", "", str(b.get("title") or ""))
        blocks.append({"start": b.get("start"), "title": t, "carried": _int(rolled.get(b.get("id"))) or 0})
    blocks.sort(key=lambda b: b["start"] or "99")
    dec = []
    for p in src.get("problems") or []:
        if not isinstance(p, dict) or p.get("owner") != "coo" or p.get("status") != "open":
            continue
        try:
            typ = infer(p, "coo")[0]
        except Exception:  # noqa: BLE001
            typ = None
        if typ in MINE or typ == "blocker":
            dec.append({"id": p.get("id"), "title": p.get("title"), "type": TYPE_LABEL.get(typ, typ)})
    return {"mits": mits, "blocks": blocks, "decisions": dec, "day": today}


def _weekly(src: dict) -> dict:
    ops = src.get("ops")
    tiles = [{k: t.get(k) for k in ("label", "value", "note", "bad")} for t in (ops or {}).get("tiles") or [] if isinstance(t, dict)] \
        if isinstance(ops, dict) else None
    pl = src.get("plans") if isinstance(src.get("plans"), dict) else {}
    rolled = ((pl.get("rolled") or {}).get("Elle")) or {}
    steps = [{"key": k, "label": lab, "when": when, "carried": _int(rolled.get(k)) or 0} for k, lab, when in WEEKLY]
    return {"ops": tiles, "steps": steps, "at": (ops or {}).get("at") if isinstance(ops, dict) else None}


def build(src: dict, now: datetime, infer=None) -> dict:
    if infer is None:
        import decision_type as DT
        infer = DT.infer
    src = src or {}
    now_s = float(src.get("now_s") or now.timestamp())
    return {"ok": True, "person": "Elle", "read_ict": now.astimezone(ICT).strftime("%b %-d %H:%M ICT"),
            "review": _review(src.get("review"), now_s), "bonus": _bonus(src.get("bonus")), "demand": _demand(src.get("demand"), src.get("gone")),
            "accounts": _accounts(src), "burners": _burners(src.get("burners")), "inputs": _inputs(src), "posts": _posts(src), "publishing": _publishing(src),
            "taps": _taps(src, now), "day": _day(src, now, infer), "weekly": _weekly(src),
            "outputs": src.get("outputs") if isinstance(src.get("outputs"), dict) else None}


# ------------------------------------------------------------------------------------------------ routes
def api_get(viewer: str | None, load=None, now: datetime | None = None, infer=None) -> tuple[dict, int]:
    """GET /api/coo/v1: Vincent or Elle (signed in); anyone else 401."""
    if viewer not in PEOPLE:
        return {"error": "Sign in to hole.fm as Elle or Vincent."}, 401
    if load is None and now is None and infer is None:   # the live route: served from the cached view (gaps-1122)
        try:
            return view_payload(viewer), 200
        except Exception as exc:  # noqa: BLE001
            return {"error": f"the COO view could not be read ({type(exc).__name__})"}, 500
    now = now or datetime.now(timezone.utc)
    try:
        v = build((load or sources)(), now, infer=infer)
    except Exception as exc:  # noqa: BLE001
        return {"error": f"the COO view could not be read ({type(exc).__name__})"}, 500
    return _decorate(v, viewer), 200


def _decorate(v: dict, viewer: str) -> dict:
    v.update({"viewer": viewer, "can_switch": viewer == "Vincent", "can_set_target": viewer == "Vincent"})
    return v


# ------------------------------------------------------------------------------------------------ view cache (gaps-1122)
def _view_build(person: str) -> dict:
    return _decorate(build(sources(), datetime.now(timezone.utc)), person)


def _view_file(person: str) -> Path:
    return VIEW_DIR / (hashlib.sha256(str(person).encode()).hexdigest()[:16] + ".json")


def _view_store(person: str, payload: dict) -> None:
    with _MLOCK:
        _VIEW[person] = (time.time(), payload)
    try:
        VIEW_DIR.mkdir(parents=True, exist_ok=True)
        f = _view_file(person); tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, default=str), encoding="utf-8"); os.replace(tmp, f)
    except Exception:  # noqa: BLE001  a disk copy that cannot be written only costs a cold start
        pass


def _view_refresh(person: str) -> None:
    try:
        _view_store(person, _view_build(person))
    except Exception:  # noqa: BLE001  keep the last view
        pass
    finally:
        with _MLOCK:
            _VIEW_BUSY.discard(person)


def view_payload(person: str) -> dict:
    """The COO view for one viewer: at once from memory / disk; ONE background refresh when older than MEMO_S."""
    with _MLOCK:
        hit = _VIEW.get(person)
    if hit is None:
        try:
            hit = (0.0, json.loads(_view_file(person).read_text(encoding="utf-8")))   # age 0 = refresh at once
            with _MLOCK:
                _VIEW[person] = hit
        except Exception:  # noqa: BLE001
            hit = None
    if hit is None:
        payload = _view_build(person)
        _view_store(person, payload)
        return payload
    with _MLOCK:
        if time.time() - hit[0] >= MEMO_S and person not in _VIEW_BUSY:
            _VIEW_BUSY.add(person)
            threading.Thread(target=_view_refresh, args=(person,), name="coo-view-refresh", daemon=True).start()
    return hit[1]


def _after_write(keys) -> None:
    """A write changed these records: re-read only them into the last sources and rebuild the cached views now (build() is
    pure and fast), so the next read shows the new number. Without a last sources, every view counts as old."""
    with _MLOCK:
        hit = _MEMO.get("src")
    if not hit:
        with _MLOCK:
            for k, (t, v) in list(_VIEW.items()):
                _VIEW[k] = (0.0, v)
        return
    src = dict(hit[1])
    for k in keys:
        try:
            src[k] = READERS[k]()
        except Exception:  # noqa: BLE001
            src[k] = None
    with _MLOCK:
        _MEMO["src"] = (hit[0], src)
        people = list(_VIEW)
    now = datetime.now(timezone.utc)
    for p in people:
        try:
            _view_store(p, _decorate(build(src, now), p))
        except Exception:  # noqa: BLE001
            with _MLOCK:
                _VIEW.pop(p, None)


ACTIONS = ("start_account", "override", "set_target", "exclude")


def api_post(viewer: str | None, body: dict, ad_post=None) -> tuple[dict, int]:
    """POST /api/coo/v1 {action: start_account | override | set_target | exclude, ...} -> core/account_demand.api_post."""
    if viewer not in PEOPLE:
        return {"error": "Sign in to hole.fm as Elle or Vincent."}, 401
    body = body if isinstance(body, dict) else {}
    act = str(body.get("action") or "")
    if act not in ACTIONS:
        return {"error": "action is start_account, override, set_target or exclude"}, 400
    if act == "set_target" and viewer != "Vincent":
        return {"error": "Only Vincent sets the account target."}, 403
    if ad_post is None:
        import account_demand as AD
        ad_post = AD.api_post
    out, code = ad_post(viewer, body)
    if code < 400:
        _after_write(("demand", "gone"))   # the card shows the new number on the next read
    return out, code


def _known_story_accounts() -> set:
    import funnels as F
    return {p.get("id") for p in F.profiles() if (p.get("platform") or "instagram") == "instagram" and p.get("id")}


def taps_post(viewer: str | None, body: dict, now: datetime | None = None, record=None, read=None, known=None) -> tuple[dict, int]:
    """POST /api/coo/v1/taps {profile_id, day: YYYY-MM-DD (New York day, not in the future), taps: 0-100000}.
    R-STORY-TAPS: phone Story link-sticker taps read from Instagram's Story insights. Saved through core/stories.record (the
    one store, state/story_reads.json); the day's other numbers (posted, views, replies) are carried over and the old row
    goes to its history. Records who ("<name> (COO HUD)") and when (record's "at"). Vincent or Elle only."""
    if viewer not in PEOPLE:
        return {"error": "Only Vincent or Elle enter Story taps."}, 403
    body = body if isinstance(body, dict) else {}
    pid = str(body.get("profile_id") or "").strip()
    if not pid or not re.fullmatch(r"[\w.-]{1,80}", pid):
        return {"error": "Pick the account."}, 400
    raw = body.get("taps")
    n = None
    if isinstance(raw, int) and not isinstance(raw, bool):
        n = raw
    elif isinstance(raw, str) and re.fullmatch(r"\d{1,6}", raw.strip()):
        n = int(raw.strip())
    if n is None or not 0 <= n <= TAPS_MAX:
        return {"error": f"Taps is a whole number from 0 to {TAPS_MAX:,}."}, 400
    d = str(body.get("day") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
        return {"error": "The day is YYYY-MM-DD."}, 400
    try:
        day = datetime.strptime(d, "%Y-%m-%d").date()
    except ValueError:
        return {"error": "The day is YYYY-MM-DD."}, 400
    today = (now or datetime.now(timezone.utc)).astimezone(NY).date()
    if day > today:
        return {"error": "That day has not happened yet in New York."}, 400
    try:
        ok_ids = (known or _known_story_accounts)()
    except Exception as exc:  # noqa: BLE001
        return {"error": f"the accounts could not be read ({type(exc).__name__})"}, 500
    if pid not in ok_ids:
        return {"error": "That is not an Instagram account on record."}, 400
    if record is None or read is None:
        import stories as ST
        record, read = record or ST.record, read or ST._read
    try:
        old = ((read() or {}).get(pid) or {}).get(day.isoformat()) or {}
    except Exception:  # noqa: BLE001
        old = {}
    keep = {k: old.get(k) for k in ("posted", "views", "replies") if isinstance(old, dict) and old.get(k) is not None}
    try:
        row = record(pid, day.isoformat(), by=f"{viewer} (COO HUD)", **keep, link_taps=n)
    except ValueError as exc:
        return {"error": str(exc)}, 400
    _after_write(("story_reads",))
    return {"ok": True, **row}, 200


# ------------------------------------------------------------------------------------------------ COO Board (coo-board-1122)
# Vincent Nov 22 ("And start making these now u have my approval", mockup docs/mockups/coo-board-v4.html): Elle's home. Do now
# (one button each), Your top 3 (Rosie's MITs, R-DAILY-MITS), Your workflow (Inputs -> Making -> Review -> Posting -> Accounts,
# the stuck step red, causes with owner, lanes), Your day (her day-plan blocks, R-COO-OPS, Open + Done) and This week.
# board() is pure: it reads the COO view above, her Daily Planner day (game_events.build_planner) and the pipeline card
# (pipeline_view, Elle's causes). Nothing new is stored; a Done tick is day_planner.tick (the check-in store, R-CHECKIN).
BOARD_MEMO_S = 15
_BOARD: dict = {}
HOLE_URL = re.compile(r"^https://(dashboard|bot)\.holeacquisition\.com/")
DASH = "https://dashboard.holeacquisition.com/"
WEEKDAY = {"Monday": 0, "Thursday": 3, "Friday": 4}
STEP_NAME = {"inputs": "Inputs", "making": "Making", "review": "Review", "posting": "Posting", "accounts": "Accounts"}
_PIPE_STEP = {"sourcing": "inputs", "making": "making", "review": "review", "posting": "posting", "views": "posting"}


def _plan_tile(v: dict):
    """(posted, planned, bad) from the weekly ops tile "Reels posted vs plan", else None."""
    t = next((t for t in ((v.get("weekly") or {}).get("ops") or []) if isinstance(t, dict) and re.search(r"Reels posted", str(t.get("label") or ""))), None)
    m = re.match(r"\s*(\d+)\s*/\s*(\d+)", str((t or {}).get("value") or ""))
    return (int(m.group(1)), int(m.group(2)), bool(t.get("bad"))) if m else None


def _ig(label: str) -> str:
    m = re.match(r"(IG\d+)\b", label or "")
    return m.group(1) if m else (label or "")


def _setups(v: dict) -> list:
    """Accounts in Setup that are Elle's, with the checklist items left."""
    return [a for a in v.get("accounts") or [] if isinstance(a, dict) and a.get("stage") == "Setup" and a.get("owner") in ("Elle", None)
            and ((a.get("checklist") or {}).get("left"))]


def _steps(v: dict, pipe: dict | None) -> list:
    rv, inp = v.get("review") or {}, v.get("inputs") or {}
    tabs = {t.get("key"): t.get("waiting") for t in rv.get("tabs") or [] if isinstance(t, dict)}
    reels, stories = rv.get("reels_waiting"), tabs.get("stories")
    out = []
    # 1 Inputs (Elle sources: Reel clusters, Stories, carousels)
    vals = [inp.get(k) for k in ("reels_short", "stories_needed", "carousels_needed")]
    st = "na" if all(x is None for x in vals) else "warn" if any((x or 0) > 0 for x in vals) else "ok"
    out.append({"key": "inputs", "name": "Inputs", "value": None if inp.get("reels_short") is None else str(inp["reels_short"]),
                "small": " short", "sub": f"clusters · Stories {NOR if inp.get('stories_needed') is None else inp['stories_needed']} needed",
                "state": st, "owner": "Elle"})
    # 2 Making (the bots; the pipeline card's own number and stuck flag)
    ps = next((s for s in (pipe or {}).get("strip") or [] if isinstance(s, dict) and s.get("key") == "making"), None)
    stuck = (pipe or {}).get("stuck") if isinstance((pipe or {}).get("stuck"), dict) else None
    row = next((r for r in (pipe or {}).get("rows") or [] if isinstance(r, dict) and r.get("key") == "making"), None)
    own = (stuck or {}).get("owner") if (stuck or {}).get("key") == "making" else (row or {}).get("owner")
    out.append({"key": "making", "name": "Making", "value": ps.get("value") if ps else None, "small": "",
                "sub": f"{ps.get('sub') or ''} · Producer, Image, Carousel bots".strip(" ·") if ps else NOR,
                "state": "na" if not ps else "stuck" if ps.get("stuck") else "ok", "owner": own if ps else None})
    # 3 Review (waits on Elle)
    out.append({"key": "review", "name": "Review", "value": None if reels is None else str(reels + (stories or 0)), "small": "",
                "sub": "waiting on you", "owner": "Elle",
                "state": "na" if reels is None else "stuck" if reels > 0 else "warn" if (stories or 0) > 0 else "ok"})
    # 4 Posting (Reels posted vs plan this week)
    pt = _plan_tile(v)
    prow = next((r for r in (pipe or {}).get("rows") or [] if isinstance(r, dict) and r.get("key") == "posting"), None)
    out.append({"key": "posting", "name": "Posting", "value": str(pt[0]) if pt else None, "small": f"/{pt[1]}" if pt else "",
                "sub": "Reels posted vs plan", "state": "na" if not pt else "stuck" if pt[2] else "ok",
                "owner": (prow or {}).get("owner") if pt else None})
    # 5 Accounts (qualified vs target; make more)
    dm = [m for m in (v.get("demand") or {}).get("models") or [] if isinstance(m, dict)]
    q = sum(_int(m.get("qualified")) or 0 for m in dm)
    tg = sum(_int(m.get("target")) or 0 for m in dm)
    make = sum(_int(m.get("make")) or 0 for m in dm)
    out.append({"key": "accounts", "name": "Accounts", "value": str(q) if dm else None, "small": f"/{tg}" if dm else "",
                "sub": f"Stage A ready · make {make}" if dm else NOR, "owner": "Elle",
                "state": "na" if not dm else "warn" if make > 0 or _setups(v) else "ok" if q >= tg else "warn"})
    return out


def _stuck(steps: list, v: dict, pipe: dict | None) -> dict | None:
    red = [s for s in steps if s["state"] == "stuck"]
    if not red:
        return None
    pick = next((s for s in red if s["owner"] == "Elle"), red[0])
    rv = v.get("review") or {}
    tabs = {t.get("key"): t.get("waiting") for t in rv.get("tabs") or [] if isinstance(t, dict)}
    pt = _plan_tile(v)
    if pick["key"] == "review":
        title = f"{pick['value']} items wait: {rv.get('reels_waiting')} Reels, {tabs.get('stories') or 0} Stories"
    elif pick["key"] == "posting" and pt:
        title = f"{pt[0]} of {pt[1]} Reels posted this week"
    elif pick["key"] == "making" and ((pipe or {}).get("stuck") or {}).get("key") == "making":
        title = str(pipe["stuck"].get("text") or "")
    else:
        title = f"{pick['name']}: {pick['value']}{pick['small']} {pick['sub']}"
    i = steps.index(pick)
    nxt = next((s for s in steps[i + 1:] if s["state"] == "stuck"), None)
    down = None
    if nxt and nxt["key"] == "posting" and pt:
        down = f"Posting waits on it: {pt[0]} of {pt[1]} Reels out this week"
    elif nxt:
        down = f"{nxt['name']} waits on it: {nxt['value']}{nxt['small']} {nxt['sub']}"
    return {"key": pick["key"], "name": pick["name"], "title": title, "owner": pick["owner"] or NOR, "downstream": down}


def _cause(text: str, owner) -> dict:
    o = owner or NOR
    return {"text": text, "owner": o, "yours": o in ("you", "you + Vincent")}


def _causes(v: dict, pipe: dict | None) -> list:
    rv, inp = v.get("review") or {}, v.get("inputs") or {}
    tabs = {t.get("key"): t.get("waiting") for t in rv.get("tabs") or [] if isinstance(t, dict)}
    out = []
    if rv.get("reels_waiting"):
        out.append(_cause(f"Review · {rv['reels_waiting']} Reels (Stage A {tabs.get('stage_a') or 0}, Production {tabs.get('production') or 0})", "you"))
    if tabs.get("stories") or tabs.get("remakes"):
        out.append(_cause(f"Review · {tabs.get('stories') or 0} Stories · {tabs.get('remakes') or 0} remakes", "you"))
    if inp.get("reels_rows"):
        out.append(_cause("Inputs · Reels clusters short: " + " · ".join(f"{r['cluster']} {r['have']}/{r['need']}" for r in inp["reels_rows"]),
                          "you + Vincent"))
    need = [r for r in inp.get("story_rows") or [] if (r.get("need") or 0) > 0]
    if need:
        out.append(_cause("Inputs · Stories: " + " + ".join(f"{r['need']} {r['label']}" for r in need) + " needed", "you"))
    if inp.get("carousels_needed"):
        cr = " · ".join(f"{r['cluster']} {r['need']}" for r in inp.get("carousel_rows") or [])
        out.append(_cause(f"Inputs · Carousels: {inp['carousels_needed']} needed" + (f" ({cr})" if cr else ""), "you"))
    seen = set()
    for r in (pipe or {}).get("rows") or []:
        if not isinstance(r, dict):
            continue
        step = _PIPE_STEP.get(str(r.get("key") or ""))
        if not step or (r.get("key") in ("views", "sourcing") and not r.get("yours")):
            continue   # a Views / Sourcing cause that is not hers stays on Vincent's pipeline card
        t = f"{STEP_NAME[step]} · {r.get('text')}"
        if t in seen:
            continue
        seen.add(t)
        out.append(_cause(t, "you" if r.get("yours") else r.get("owner")))
    for d in (v.get("day") or {}).get("decisions") or []:
        if isinstance(d, dict) and d.get("title"):
            out.append(_cause(f"Decide · {d['title']}", "you"))
    for a in _setups(v):
        out.append(_cause(f"Accounts · {_ig(a.get('label') or '')} setup: {len(a['checklist']['left'])} left", "you"))
    for m in (v.get("demand") or {}).get("models") or []:
        if isinstance(m, dict) and (_int(m.get("make")) or 0) > 0:
            out.append(_cause(f"Accounts · {m.get('name')}: make {m['make']} more ({m.get('qualified')} of {m.get('target')} Stage A ready)", "you"))
    return out[:14]


def _own_elle(rows: list) -> list:
    """ap1129 OWNER1: Elle's do-now rows whose step she owns now (core/autopilot_scope.keep). Any failure keeps every row."""
    try:
        import autopilot_scope as _AS
        return _AS.keep("Elle", rows, text_fn=lambda r: str(r.get("title") or r.get("label") or ""))
    except Exception:  # noqa: BLE001
        return rows


def _do_now(v: dict) -> list:
    rv, inp, bonus = v.get("review") or {}, v.get("inputs") or {}, v.get("bonus") or {}
    tabs = {t.get("key"): t.get("waiting") for t in rv.get("tabs") or [] if isinstance(t, dict)}
    out = []
    try:   # phone-1122: phone offline while a phone job is due -> first in Do now
        import phone_watch as PW
        ph = PW.do_now_item(((v.get("publishing") or {}).get("phone") or {}).get("watch"))
    except Exception:  # noqa: BLE001
        ph = None
    if ph:
        out.append(ph)
    car = _int(tabs.get("carousels")) or 0   # ap1129 DAILY: carousels to approve are her daily part of Review
    if rv.get("reels_waiting") or car:
        rw = rv.get("reels_waiting") or 0
        out.append({"key": "review", "n": rw or car, "label": "Reels to review",
                    "title": f"{rw} Reels wait for you" if rw else f"{car} carousel{'s' if car != 1 else ''} wait for you",
                    "sub": f"Stage A {tabs.get('stage_a') or 0} · Production {tabs.get('production') or 0} · carousels {car}",
                    "btn": "Review", "open": "review", "tone": "red"})
    if inp.get("stories_needed"):
        rows = [r for r in inp.get("story_rows") or [] if (r.get("need") or 0) > 0]
        out.append({"key": "stories", "n": inp["stories_needed"], "label": "Stories to send (14 days)", "title": "Send Stories for 14 days",
                    "sub": " · ".join([f"{r['need']} {r['label']}" for r in rows] + [f"{inp['stories_needed']} needed for the next 14 days"]),
                    "btn": "Sourcing", "open": "sourcing", "tone": "red"})
    for m in (v.get("demand") or {}).get("models") or []:
        make = (_int(m.get("make")) or 0) if isinstance(m, dict) else 0
        # accounts1-1203: one line ("Make N" + the math, pass rate + sample, cap), also when the verticals cap it to 0
        if isinstance(m, dict) and (make > 0 or (m.get("capped") and (_int(m.get("need")) or 0) > 0)):
            rate = (m.get("rate") or {}).get("pct")
            pc = m.get("pace") if isinstance(m.get("pace"), dict) else None   # elle-1125: the daily pace toward this month's end
            if m.get("line"):
                sub = f"{m.get('name')}: {m['line']}" + (f" · {pc['line']}" if pc and pc.get("line") else "")
            else:   # a snapshot written before accounts1-1203 (until the next hourly run)
                sub = (f"{m.get('name')}: {pc['line']}" if pc and pc.get("line") else
                       f"{m.get('name')}: {make} to reach {m.get('target')} Stage A ready" + (f" · {rate}% pass rate" if rate is not None else ""))
            out.append({"key": "accounts", "n": make, "label": "Accounts to make", "title": "Make new accounts", "sub": sub,
                        "btn": "+ Start" if make else "Accounts", "open": "accounts", "tone": "gold" if make else ""})
            break
    for a in _setups(v):
        left = a["checklist"]["left"]
        out.append({"key": f"setup:{a.get('id')}", "n": len(left), "label": f"{_ig(a.get('label') or '')} setup steps left", "title": f"{_ig(a.get('label') or '')} setup: {len(left)} step{'s' if len(left) != 1 else ''} left",
                    "sub": (f"day {a['day']} in Setup · " if a.get("day") is not None else "in Setup · ") + str(left[0])[:70],
                    "btn": "Checklist", "open": "accounts", "tone": ""})
    if bonus.get("waiting"):
        out.append({"key": "bonus", "n": bonus["waiting"], "label": "Bonus Reels to clear", "title": f"Bonus: {bonus['waiting']} Reels to clear for Facebook",
                    "sub": "tick the accounts each goes to", "btn": "Bonus", "open": "bonus", "tone": ""})
    return out


def _lanes(v: dict) -> list:
    rv, inp, bonus = v.get("review") or {}, v.get("inputs") or {}, v.get("bonus") or {}
    tabs = {t.get("key"): t.get("waiting") for t in rv.get("tabs") or [] if isinstance(t, dict)}
    pt = _plan_tile(v)
    dm = [m for m in (v.get("demand") or {}).get("models") or [] if isinstance(m, dict)]
    cta = next((r for r in inp.get("story_rows") or [] if r.get("type") == "cta_selfie"), None)
    phone = ((v.get("publishing") or {}).get("phone") or {}).get("online")
    taps = [t for t in v.get("taps") or [] if isinstance(t, dict)]
    def n(x):
        return NOR if x is None else x
    return [
        {"key": "reels", "name": "Reels", "value": f"{pt[0]} / {pt[1]} posted" if pt else None, "open": "review",
         "sub": f"{n(rv.get('reels_waiting'))} wait in Review · {n(inp.get('reels_short'))} clusters short", "state": "red" if pt and pt[2] else ""},
        {"key": "stories", "name": "Stories", "value": None if inp.get("stories_needed") is None else f"{inp['stories_needed']} needed", "open": "sourcing",
         "sub": (f"{cta['ready']} CTA ready{' (phone off)' if phone is False else ''} · " if cta and cta.get("ready") is not None else "")
         + f"{n(tabs.get('stories'))} to review", "state": "red" if (inp.get("stories_needed") or 0) > 0 else ""},
        {"key": "carousels", "name": "Carousels", "value": None if inp.get("carousels_needed") is None else f"{inp['carousels_needed']} needed",
         "open": "sourcing", "sub": f"{n(tabs.get('carousels'))} to review", "state": "gold" if (inp.get("carousels_needed") or 0) > 0 else ""},
        {"key": "bonus", "name": "Bonus (Facebook)", "value": None if bonus.get("waiting") is None else f"{bonus['waiting']} to clear", "open": "bonus",
         "sub": "by hand: the bonus rule is not live yet" if bonus.get("waiting") is not None and not bonus.get("live") else "tick the accounts each goes to",
         "state": ""},
        {"key": "accounts", "name": "Accounts", "open": "accounts",
         "value": f"{sum(_int(m.get('qualified')) or 0 for m in dm)} / {sum(_int(m.get('target')) or 0 for m in dm)} qualified" if dm else None,
         "sub": f"{sum(1 for a in v.get('accounts') or [] if isinstance(a, dict) and a.get('stage') == 'Setup')} in setup · "
                f"{n(((v.get('demand') or {}).get('history') or {}).get('left_out'))} left out", "state": ""},
        {"key": "taps", "name": "Story taps", "open": "taps", "value": f"{sum(1 for t in taps if t.get('due'))} to enter" if taps else None,
         "sub": f"{len(taps)} accounts · from phone insights" if taps else NOR, "state": "gold" if any(t.get("due") for t in taps) else ""},
    ]


def _block_open(s: dict):
    if s.get("id") == "review":   # R-COO-OPS: Review lives on the COO HUD (#review)
        return {"key": "review"}
    link = str(s.get("link") or "").strip()
    if link.startswith("#"):
        link = DASH + link
    return {"url": link, "title": s.get("title")} if HOLE_URL.match(link) else None


def _board_day(planner: dict | None, viewer: str) -> dict:
    if not isinstance(planner, dict) or not isinstance(planner.get("steps"), list):
        return {"blocks": [], "done": 0, "of": 0, "minutes": 0, "minutes_done": 0, "now_id": None, "note": NOR}
    blocks = [{"id": s.get("id"), "title": s.get("title"), "time": s.get("time") or "", "minutes": _int(s.get("minutes")) or 0,
               "how": s.get("how") or "", "done": s.get("done") is True, "open": _block_open(s)}
              for s in planner["steps"] if isinstance(s, dict) and s.get("part") == "day" and s.get("id")]
    return {"blocks": blocks, "done": sum(1 for b in blocks if b["done"]), "of": len(blocks), "minutes": sum(b["minutes"] for b in blocks),
            "minutes_done": sum(b["minutes"] for b in blocks if b["done"]), "now_id": next((b["id"] for b in blocks if not b["done"]), None),
            "date": planner.get("date"), "note": "" if blocks else "no blocks planned today"}


def _week(v: dict, now: datetime) -> list:
    today = now.astimezone(ICT).date()
    out = []
    for s in (v.get("weekly") or {}).get("steps") or []:
        if not isinstance(s, dict):
            continue
        wd = WEEKDAY.get(str(s.get("when")))
        d = None if wd is None else today + timedelta(days=(wd - today.weekday()) % 7)
        out.append({"key": s.get("key"), "label": f"{str(s.get('when') or '')[:3]} · {s.get('label')}", "when": s.get("when"),
                    "date": d.strftime("%b %-d") if d else None, "today": d == today, "carried": _int(s.get("carried")) or 0})
    inp = v.get("inputs") or {}
    sn = inp.get("stories_needed")
    out.append({"key": "stories", "label": "Every 2 weeks · Story inputs (14 days)", "date": None, "today": bool(sn), "carried": 0,
                "when": "now" if sn else (inp.get("stories_next_pick") or NOR) if sn is not None else NOR})
    return out


def _review_nums(v: dict) -> dict:
    """Board v8: Review waiting as big numbers (Reels, Stories, remakes, bonus)."""
    rv = v.get("review") or {}
    tabs = {t.get("key"): t.get("waiting") for t in rv.get("tabs") or [] if isinstance(t, dict)}
    return {"reels": rv.get("reels_waiting"), "stories": tabs.get("stories"), "remakes": tabs.get("remakes"),
            "carousels": tabs.get("carousels"), "bonus": (v.get("bonus") or {}).get("waiting"), "age_s": rv.get("age_s")}


def _accounts_card(v: dict) -> dict:
    """Board v8: the Accounts card (qualified / target, on the way, pass rate, setups left)."""
    dm = [m for m in (v.get("demand") or {}).get("models") or [] if isinstance(m, dict)]
    rates = [(m.get("rate") or {}).get("pct") for m in dm if (m.get("rate") or {}).get("pct") is not None]
    return {"qualified": sum(_int(m.get("qualified")) or 0 for m in dm) if dm else None,
            "target": sum(_int(m.get("target")) or 0 for m in dm) if dm else None,
            "on_way": sum(_int(m.get("on_way")) or 0 for m in dm) if dm else None,
            "make": sum(_int(m.get("make")) or 0 for m in dm) if dm else None,
            "rate_pct": rates[0] if len(rates) == 1 else None,
            "setups": [{"label": _ig(a.get("label") or ""), "left": len(a["checklist"]["left"]), "day": a.get("day")} for a in _setups(v)]}


def _folds(v: dict) -> list:
    """Board v8 folds: Sourcing, Posts and publishing, Bonus, Story taps, Music list. One line each; the rows open in place."""
    inp, pub, bonus = v.get("inputs") or {}, v.get("publishing") or {}, v.get("bonus") or {}

    def n(x):
        return NOR if x is None else x
    src_rows = [f"Reels clusters short: {r['cluster']} {r['have']}/{r['need']}" for r in inp.get("reels_rows") or []] \
        + [f"Stories: {r['need']} {r['label']}" for r in inp.get("story_rows") or [] if (r.get("need") or 0) > 0] \
        + [f"Carousels: {r['cluster']} {r['need']}" for r in inp.get("carousel_rows") or []] \
        + [f"Looks live: {lk.get('family')} {lk.get('live')}" for lk in inp.get("looks") or [] if isinstance(lk, dict)]
    pt = _plan_tile(v)
    phone = (pub.get("phone") or {}).get("online")
    posts = v.get("posts") or {}
    post_rows = [f"Reel · {p.get('account')} · {p.get('when_ny')} · {p.get('status')}" for p in posts.get("reels") or [] if isinstance(p, dict)] \
        + [f"Story · {p.get('account')} · {p.get('when_ny')} · {p.get('status')}" for p in posts.get("stories") or [] if isinstance(p, dict)] \
        + [f"{r.get('content')}: {r.get('route')}" + (f" · {r.get('state')}" if r.get("state") else "")
           for r in pub.get("routes") or [] if isinstance(r, dict)]
    taps = [t for t in v.get("taps") or [] if isinstance(t, dict)]
    music = pub.get("music")
    return [
        {"key": "sourcing", "title": "Sourcing", "open": "sourcing",
         "sum": f"{n(inp.get('reels_short'))} clusters short · {n(inp.get('carousels_needed'))} carousels", "rows": src_rows},
        {"key": "posts", "title": "Posts · publishing", "open": "posts",
         "sum": (f"{pt[0]}/{pt[1]}" if pt else NOR) + (" · phone off" if phone is False else " · phone on" if phone else ""), "rows": post_rows},
        {"key": "bonus", "title": "Bonus · Facebook", "open": "bonus", "sum": f"{n(bonus.get('waiting'))} to clear",
         "rows": [f"{a.get('label')}: Reels {n(a.get('reels_today'))}/{n(a.get('reels_target'))} · Stories "
                  f"{n(a.get('stories_today'))}/{n(a.get('stories_target'))} · {a.get('route')}"
                  for a in bonus.get("accounts") or [] if isinstance(a, dict)]},
        {"key": "taps", "title": "Story taps", "open": "taps",
         "sum": f"{sum(1 for t in taps if t.get('due'))} to enter today" if taps else NOR,
         "rows": [f"{t.get('account')}: last read {n(t.get('last_read'))} · taps {n(t.get('last_taps'))}" for t in taps]},
        {"key": "music", "title": "Music list", "open": "publishing",
         "sum": f"{len(music)} tracks" if isinstance(music, list) else NOR,
         "rows": [f"{m.get('track')} · {m.get('artist')}" for m in music or [] if isinstance(m, dict)]},
    ]


def board(v: dict, planner: dict | None, pipe: dict | None, now: datetime) -> dict:
    v = v if isinstance(v, dict) else {}
    viewer = v.get("viewer") or "Elle"
    rv, inp, bonus = v.get("review") or {}, v.get("inputs") or {}, v.get("bonus") or {}
    tabs = {t.get("key"): t.get("waiting") for t in rv.get("tabs") or [] if isinstance(t, dict)}
    make = sum(_int(m.get("make")) or 0 for m in (v.get("demand") or {}).get("models") or [] if isinstance(m, dict))
    strip = [x for x in (
        f"Review {rv['reels_waiting']} Reels + {tabs.get('stories') or 0} Stories" if rv.get("reels_waiting") is not None else None,
        f"Make {make} accounts" if (v.get("demand") or {}).get("models") else None,
        f"Stories {inp['stories_needed']} needed" if inp.get("stories_needed") is not None else None,
        f"Bonus {bonus['waiting']}" if bonus.get("waiting") is not None else None) if x]
    steps = _steps(v, pipe)
    mits = list((v.get("day") or {}).get("mits") or [])[:3]
    return {"ok": True, "person": "Elle", "viewer": viewer, "can_tick": viewer == "Elle",
            "read_ict": v.get("read_ict") or now.astimezone(ICT).strftime("%b %-d %H:%M ICT"), "strip": strip, "do_now": _own_elle(_do_now(v)),
            "top3": {"by": "Rosie", "items": mits + [None] * (3 - len(mits))},   # R-DAILY-MITS: Rosie owns Elle's MITs
            "workflow": {"steps": steps, "stuck": _stuck(steps, v, pipe), "causes": _causes(v, pipe)},
            "review": _review_nums(v), "accounts": _accounts_card(v), "lanes": _lanes(v), "day": _board_day(planner, viewer),
            "week": _week(v, now), "folds": _folds(v)}


def _planner_elle():
    import game_events as GE
    GE._PLAN_CACHE.pop("Elle", None)   # the Board shows a tick at once; the HUD feed re-reads the same day on its next build
    return GE._planner("Elle")


def _pipe_elle():
    import pipeline_view as PV
    out, code = PV.api_get("Elle")
    return out if code == 200 else None


def board_get(viewer: str | None, view_fn=None, planner_fn=None, pipe_fn=None, now: datetime | None = None) -> tuple[dict, int]:
    """GET /api/coo/v1/board: Elle's COO Board. Vincent or Elle (signed in); only Elle may tick (can_tick)."""
    if viewer not in PEOPLE:
        return {"error": "Sign in to hole.fm as Elle or Vincent."}, 401
    live = view_fn is None and planner_fn is None and pipe_fn is None and now is None
    if live:   # the HUD frames up to six cards at once: one build serves them all for BOARD_MEMO_S
        with _MLOCK:
            hit = _BOARD.get(viewer)
        if hit and time.time() - hit[0] < BOARD_MEMO_S:
            return hit[1], 200
    try:
        v = (view_fn or view_payload)(viewer)
    except Exception as exc:  # noqa: BLE001
        return {"error": f"the COO view could not be read ({type(exc).__name__})"}, 500
    out = []
    for fn in (planner_fn or _planner_elle, pipe_fn or _pipe_elle):
        try:
            out.append(fn())
        except Exception:  # noqa: BLE001  that section says "not on record"
            out.append(None)
    res = board(v, out[0], out[1], now or datetime.now(timezone.utc))
    if live:
        with _MLOCK:
            _BOARD[viewer] = (time.time(), res)
    return res, 200


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    t = time.time()
    v, c = api_get("Elle")
    print(json.dumps(v, indent=1, default=str)[:4000])
    print("status", c, "seconds", round(time.time() - t, 2))
