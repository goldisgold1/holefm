"""Review that never builds inside a request (COO HUD plan Task 13, Nov 22).

review_queue.build() takes ~12.6 s (ffprobe + thumbnails); built inside a request it made HoleBot /review/ answer HTTP 502. Here every
Review tab is a snapshot on disk (state/review_cache/<tab>.json). A request only READS snapshots; a refresher builds them:
  - run(): the always-on refresher (deploy unit reels-review-cache.service), every tab in turn;
  - get() on a missing or old snapshot asks for ONE background refresh in this process (so Review works before the unit is installed).
One refresh per tab at a time (a lock file); a second caller returns at once. A builder that raises keeps the old snapshot + `error`.
The COO HUD routes (`GET /api/coo/v1/review?tab=`, `POST /api/coo/v1/review`) and HoleBot's token list path read the same snapshots.

  TABS           stage_a, production, stories, carousels, remakes, qual, bonus
  get(tab, who)  {"tab","items","waiting","age_s","warming",...tab extras}   never builds
  counts()       {"tabs": [{"key","label","waiting"}], "next_slot_in_min", "age_s", "warming"}   snapshots only
  refresh(tab)   build that tab now and store it (the refresher; never called by a request)
  patch(tab, k)  drop a decided item from the snapshot so the next one shows without a rebuild
"""
from __future__ import annotations

import fcntl
import json
import os
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
DIR = Path(os.environ.get("REVIEW_CACHE_DIR") or STATE / "review_cache")
TABS = ("stage_a", "production", "stories", "carousels", "remakes", "qual", "bonus")
LABELS = {"stage_a": "Stage A", "production": "Production", "stories": "Stories", "carousels": "Carousels", "remakes": "Remakes",
          "qual": "Qualification", "bonus": "Bonus"}
REELS = ("stage_a", "production")
PEOPLE = ("Vincent", "Elle")
BUILD_AS = "Elle"        # snapshots are built as the COO; person-only fields are set per reader in get()
STALE_S = 120            # an older snapshot is still served, and one background refresh is asked for
ASK_GAP_S = 30
FIND_MAX_AGE_S = 900     # review_queue._find trusts a Reels snapshot up to 15 min old
_ASKED: dict = {}
_ALOCK = threading.Lock()
_PLOCK = threading.Lock()


def _now_s() -> float:
    return time.time()


def _file(tab: str) -> Path:
    return DIR / f"{tab}.json"


def peek(tab: str) -> dict | None:
    """The stored snapshot as it is (no refresh asked)."""
    try:
        d = json.loads(_file(tab).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def _write(tab: str, snap: dict) -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = _file(tab).with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(snap, default=str, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, _file(tab))


def _ts(v) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _is_waiting(it: dict) -> bool:
    st = (it.get("review") or {}).get("state") if isinstance(it.get("review"), dict) else it.get("state")
    return st in (None, "new", "redo_ready", "waiting", "back")


MACHINE = "Machine reviewer"   # core/machine_review.BY


def _in_feed(it: dict) -> bool:
    """A Reel shows in Elle's feed while nobody decided it, and also (reviewer-decides-1201b, Vincent Dec 1: "elle can see rejects
    reels and approve re to correct it") while its only decision is the machine reviewer's own send-back: she may Approve it."""
    rv = it.get("review") if isinstance(it.get("review"), dict) else {}
    return _is_waiting(it) or (rv.get("state") in ("sent_back", "sent_back_dry") and rv.get("by") == MACHINE)


def _reel_order(items: list) -> list:
    """Nearest post slot first, no slot last; each item carries slot_in_min (minutes from now, may be negative = overdue)."""
    now = datetime.now(timezone.utc)
    out = []
    for it in items:
        t = _ts(it.get("slot"))
        out.append({**it, "slot_in_min": int((t - now).total_seconds() // 60) if t else None})
    out.sort(key=lambda i: (i["slot_in_min"] is None, i["slot_in_min"] if i["slot_in_min"] is not None else 0, str(i.get("rv_id"))))
    return out


def _ident(it: dict) -> set:
    ks = {str(it.get("key") or ""), str(it.get("rv_id") or "")}
    if it.get("ec_id") and it.get("rv_id"):
        ks.add(f"{it['ec_id']}|{it['rv_id']}")
    ks.discard("")
    return ks


# ------------------------------------------------------------------------------------------------ builders (refresher only)
_BLOCK = threading.Lock()   # Stage A and Production share one build: the second tab waits for it instead of building again


def _reels(tab: str) -> dict:
    import review_queue as RQ
    with _BLOCK:
        b = RQ.build()
    wb = (b.get("waiting_by_tab") or {}).get(tab)
    return {"items": [i for i in (b.get("tabs") or {}).get(tab) or [] if _in_feed(i)],
            "waiting_override": int(wb) if isinstance(wb, int) else None,
            "reviewed": ((b.get("reviewed") or {}).get(tab) or []),
            "not_ready": [x for x in b.get("not_ready") or [] if x.get("tab") == tab],
            "hold": b.get("hold"), "reasons": b.get("reasons"), "reject_reasons": b.get("reject_reasons"),
            "redo_cap": b.get("redo_cap"), "built": b.get("built")}


def _stories() -> dict:
    import review_queue as RQ
    return RQ.stories_view(BUILD_AS)


def _carousels() -> dict:
    import review_queue as RQ
    return RQ.carousels_view(BUILD_AS)


def _remakes() -> dict:
    import review_queue as RQ
    return RQ.remakes_view(BUILD_AS)


def _qual() -> dict:
    import review_queue as RQ
    return {"items": RQ.qual_bank(), "default": RQ._qual_default(), "count_waiting": False}


def _bonus() -> dict:
    import bonus_review as BR
    v = BR.view(BUILD_AS)
    return {"items": v.pop("waiting"), **v}


BUILDERS = {"stage_a": lambda: _reels("stage_a"), "production": lambda: _reels("production"), "stories": _stories,
            "carousels": _carousels, "remakes": _remakes, "qual": _qual, "bonus": _bonus}


def refresh(tab: str, builders: dict | None = None) -> dict:
    """Build one tab and store it. One at a time per tab (lock file); a second caller gets {"busy": True} at once."""
    if tab not in TABS:
        raise ValueError(f"unknown tab {tab}")
    DIR.mkdir(parents=True, exist_ok=True)
    fn = (builders or BUILDERS).get(tab) or BUILDERS[tab]
    with open(DIR / f".{tab}.lock", "w") as lf:
        try:
            fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return {"tab": tab, "busy": True}
        t0 = _now_s()
        old = peek(tab) or {}
        try:
            raw = dict(fn() or {})
        except Exception as exc:  # noqa: BLE001  keep the last snapshot, say why
            snap = {**old, "tab": tab, "error": f"{type(exc).__name__}: {str(exc)[:200]}", "error_at": _now_s()}
            snap.setdefault("items", []); snap.setdefault("waiting", 0); snap.setdefault("extra", {})
            _write(tab, snap)
            return snap
        items = raw.pop("items", None) or []
        count = raw.pop("count_waiting", True)
        waiting_ov = raw.pop("waiting_override", None)
        raw.pop("waiting", None)
        w_cnt = (int(waiting_ov) if waiting_ov is not None else len(items)) if count else 0
        snap = {"tab": tab, "items": items, "waiting": w_cnt, "extra": raw, "built_at": _now_s(),
                "took_s": round(_now_s() - t0, 2), "error": None}
        with _PLOCK:
            _write(tab, snap)
        return snap


def _ask(tab: str) -> None:
    """One background refresh of this tab in this process (at most once per ASK_GAP_S)."""
    with _ALOCK:
        if _now_s() - _ASKED.get(tab, 0) < ASK_GAP_S:
            return
        _ASKED[tab] = _now_s()

    def _go():
        try:
            refresh(tab)
        except Exception:  # noqa: BLE001
            pass
    threading.Thread(target=_go, name=f"review-cache-{tab}", daemon=True).start()


# ------------------------------------------------------------------------------------------------ reads (requests)
def get(tab: str, person: str) -> dict:
    if tab not in TABS:
        raise ValueError(f"unknown tab {tab}")
    snap = peek(tab)
    if not snap or "built_at" not in snap:
        _ask(tab)
        return {"tab": tab, "label": LABELS[tab], "items": [], "waiting": 0, "age_s": None, "warming": True,
                "error": (snap or {}).get("error"), "person": person}
    age = int(_now_s() - float(snap.get("built_at") or 0))
    if age >= STALE_S:
        _ask(tab)
    items = snap.get("items") or []
    out = {**(snap.get("extra") or {})}
    if tab in REELS:
        items = _reel_order(items)
        nxt = [i["slot_in_min"] for i in items if i.get("slot_in_min") is not None]
        out["next_slot_in_min"] = min(nxt) if nxt else None
    if tab in ("stories", "carousels", "remakes"):
        out["can_approve"] = person in PEOPLE
    if tab == "remakes":
        out["owner_view"] = person != BUILD_AS
    if tab == "bonus":
        out["can_decide"] = person in PEOPLE
    out.update({"tab": tab, "label": LABELS[tab], "items": items, "waiting": int(snap.get("waiting") or 0), "age_s": age,
                "warming": False, "error": snap.get("error"), "person": person})
    if tab in REELS or tab in ("stories", "carousels"):   # REVIEWER Nov 29: optional reason tags (they teach the machine reviewer)
        try:
            import machine_review as _MR
            out["tags"] = _MR.TAGS["reel" if tab in REELS else ("story" if tab == "stories" else "carousel")]
        except Exception:  # noqa: BLE001
            pass
    return out


def counts() -> dict:
    tabs, ages, warming, nxt = [], [], False, []
    for t in TABS:
        s = peek(t)
        if not s or "built_at" not in s:
            warming = True
            _ask(t)
            tabs.append({"key": t, "label": LABELS[t], "waiting": 0, "read": False})
            continue
        age = int(_now_s() - float(s.get("built_at") or 0))
        if age >= STALE_S:
            _ask(t)
        ages.append(age)
        row = {"key": t, "label": LABELS[t], "waiting": int(s.get("waiting") or 0), "read": True}
        if t == "qual":
            row["banked"] = len(s.get("items") or [])
        tabs.append(row)
        if t in REELS:
            nxt += [i["slot_in_min"] for i in _reel_order(s.get("items") or []) if i.get("slot_in_min") is not None]
    return {"tabs": tabs, "next_slot_in_min": min(nxt) if nxt else None, "age_s": max(ages) if ages else None, "warming": warming}


def patch(tab: str, key: str) -> None:
    """Drop a decided item from the snapshot at once (the next refresh confirms it)."""
    with _PLOCK:
        s = peek(tab)
        if not s:
            return
        items = s.get("items") or []
        keep = [i for i in items if str(key) not in _ident(i)]
        if len(keep) == len(items):
            return
        s["items"] = keep
        if s.get("waiting"):
            s["waiting"] = max(0, int(s["waiting"]) - (len(items) - len(keep)))
        _write(tab, s)


def find_reel(rv_id: str, ec_id: str = "") -> dict | None:
    """A waiting Reel from the Stage A / Production snapshots (<= 15 min old), for review_queue._find; None = not there (the
    caller then builds as before)."""
    for t in REELS:
        s = peek(t)
        if not s or _now_s() - float(s.get("built_at") or 0) > FIND_MAX_AGE_S:
            continue
        for i in s.get("items") or []:
            if i.get("rv_id") == rv_id and (not ec_id or i.get("ec_id") == ec_id):
                return i
    return None


def holebot_payload(person: str) -> dict:
    """HoleBot /review/ list in its old shape, assembled from the snapshots (no build)."""
    import review_queue as RQ
    g = {t: get(t, person) for t in TABS}
    sa, pr = g["stage_a"], g["production"]
    content = {}
    for t in ("stories", "carousels", "remakes"):
        x = dict(g[t])
        content[t] = x
    return {"person": person, "built": sa.get("built") or pr.get("built"), "tabs": {"stage_a": sa["items"], "production": pr["items"]},
            "waiting": sa["waiting"] + pr["waiting"], "waiting_by_tab": {"stage_a": sa["waiting"], "production": pr["waiting"]},
            "not_ready": (sa.get("not_ready") or []) + (pr.get("not_ready") or []),
            "hold": pr.get("hold") or sa.get("hold") or {"live": False, "why": "reading"},
            "reasons": pr.get("reasons") or sa.get("reasons") or RQ.REASONS,
            "reject_reasons": pr.get("reject_reasons") or sa.get("reject_reasons") or RQ.REEL_REJECT_REASONS,
            "redo_cap": pr.get("redo_cap") or sa.get("redo_cap") or RQ.REDO_CAP,
            "reviewed": {"stage_a": sa.get("reviewed") or [], "production": pr.get("reviewed") or []},
            "qual": g["qual"]["items"], "qual_default": g["qual"].get("default"), **content, "bonus": g["bonus"],
            "page": RQ.PAGE, "warming": any(x["warming"] for x in g.values())}


# ------------------------------------------------------------------------------------------------ COO HUD routes
def api_get(viewer: str | None, query: dict) -> tuple[dict, int]:
    """GET /api/coo/v1/review?tab=<key> (or ?counts=1). Vincent or Elle only."""
    if viewer not in PEOPLE:
        return {"error": "sign in as Vincent or Elle"}, 401
    q = {k: (v[0] if isinstance(v, list) and v else v) for k, v in (query or {}).items()}
    if q.get("counts"):
        return counts(), 200
    tab = str(q.get("tab") or "")
    if tab not in TABS:
        return {"error": "unknown tab", "tabs": list(TABS)}, 400
    return get(tab, viewer), 200


def _item(tab: str, k: str, ec: str = "") -> dict | None:
    s = peek(tab) or {}
    for i in s.get("items") or []:
        if k in _ident(i) and (not ec or not i.get("ec_id") or i.get("ec_id") == ec):
            return i
    return None


def api_post(viewer: str | None, body: dict) -> tuple[dict, int]:
    """POST /api/coo/v1/review {"tab","action","rv_id","ec_id","reasons","note","slides","accounts"} -> the existing review_queue
    decisions (or bonus_review), then the snapshot drops the item."""
    if viewer not in PEOPLE:
        return {"error": "sign in as Vincent or Elle"}, 401
    b = body if isinstance(body, dict) else {}
    tab, act = str(b.get("tab") or ""), str(b.get("action") or "")
    rv, ec = str(b.get("rv_id") or ""), str(b.get("ec_id") or "")
    reasons = [str(x) for x in b.get("reasons") or [] if isinstance(x, (str, int))] if isinstance(b.get("reasons"), list) else []
    note = str(b.get("note") or "")[:1000]
    slides = b.get("slides") if isinstance(b.get("slides"), list) else []
    accounts = b.get("accounts") if isinstance(b.get("accounts"), list) else None
    allowed = {"stage_a": ("approve", "fix", "reject"), "production": ("approve", "fix", "reject"),
               "stories": ("approve", "fix", "reject"), "carousels": ("approve", "fix", "reject"),
               "remakes": ("approve", "publish", "fix", "reject"), "qual": ("default",), "bonus": ("approve", "reject", "done")}
    if tab == "outputs" and act in ("up", "down", "comment"):   # REVIEWER Nov 29: a look at a machine output; blocks and posts nothing
        import machine_review as _MR
        r = _MR.feedback(viewer, rv, {"up": "up", "down": "down"}.get(act), note, via="coo hud")
        return r, (200 if r.get("ok") else 409)
    if tab not in allowed or act not in allowed[tab]:
        return {"error": "unknown tab or action"}, 400
    tags = [str(x) for x in b.get("tags") or [] if isinstance(x, str)][:12] if isinstance(b.get("tags"), list) else []
    tagged = None
    if tab in REELS or tab in ("stories", "carousels"):   # REVIEWER Nov 29: what she decided on, read BEFORE the item leaves the snapshot
        try:
            tagged = _item(tab, rv, ec)
        except Exception:  # noqa: BLE001
            tagged = None
    # other-1201 (Vincent Dec 1 2026 "Yes, require it"): "Other" alone tells the machine reviewer nothing (6 of 12 rejects on
    # Nov 28 were a bare "Other"). A Reel Reject with only "Other" needs a few words or a reason chip.
    if tab in REELS and act == "reject" and reasons == ["other"] and not note.strip() and not tags:
        return {"error": "Write a few words for Other."}, 409
    import review_queue as RQ
    try:
        if tab in REELS:
            if act == "approve":
                r = RQ.approve(viewer, rv, ec)
            elif act == "fix":
                r = RQ.sendback(viewer, rv, ec, reasons, note)
            else:
                r = RQ.reject_reel(viewer, rv, ec, reasons, note)
            pk = rv
        elif tab in ("stories", "carousels"):
            s = peek(tab) or {}
            ex = s.get("extra") or {}
            view = {"items": s.get("items") or [], "pending": ex.get("pending") or [], "reviewed": ex.get("reviewed") or []} \
                if s.get("built_at") and _now_s() - float(s["built_at"]) < FIND_MAX_AGE_S else None
            r = RQ.content_decide(viewer, rv, ec, act, note, reasons, slides, accounts, view=view)
            pk = rv
        elif tab == "remakes":
            s = peek(tab) or {}
            view = {"items": s.get("items") or []} if s.get("built_at") and _now_s() - float(s["built_at"]) < FIND_MAX_AGE_S else None
            r = RQ.remake_decide(viewer, rv, ec, act, note, reasons, view=view)
            pk = rv
        elif tab == "qual":
            import qual_flow as QF
            ids = [str(x).strip() for x in (b.get("ids") or []) if str(x).strip()]
            r = {"ok": True, **QF.set_default(viewer, ids)}
            pk = None
        else:
            import bonus_review as BR
            if act == "done":
                r = BR.done(viewer, rv, str(b.get("account") or ""))
                _drop_hand(rv, str(b.get("account") or ""))
                return r, 200
            it = _item("bonus", rv)
            if not it:
                return {"ok": False, "error": "This Reel is not in the bonus queue any more."}, 409
            r = BR.decide(viewer, rv, act, accounts=accounts, reasons=reasons, note=note, both=it.get("both"), title=it.get("title") or "")
            pk = rv
    except PermissionError as exc:
        return {"ok": False, "error": str(exc)}, 403
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}, 409
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"review error: {type(exc).__name__}: {str(exc)[:200]}"}, 500
    if not isinstance(r, dict) or r.get("ok", True) is not True:
        return (r if isinstance(r, dict) else {"ok": False}), 409
    if tagged is not None and (tags or note.strip()):   # REVIEWER Nov 29: her tags + note teach the machine reviewer (never blocks)
        try:
            import machine_review as _MR
            kind = "reel" if tab in REELS else ("story" if tab == "stories" else "carousel")
            iid = rv if kind != "carousel" else f"carousel:{str(rv).split(':', 1)[-1]}|{ec}"
            ref = tagged.get("output") if kind == "reel" else list(tagged.get("both") or [])
            _MR.record_tags(viewer, kind, iid, ref, act, tags, note)
        except Exception:  # noqa: BLE001
            pass
    try:
        RQ.list_stale()
    except Exception:  # noqa: BLE001
        pass
    if pk:
        patch(tab, pk)
        if tab in ("stories", "carousels", "remakes"):
            _ask(tab)       # the decided item moves to Reviewed on the next read
    s = peek(tab) or {}
    return {**r, "ok": True, "tab": tab, "waiting": int(s.get("waiting") or 0)}, 200


def _drop_hand(k: str, pid: str) -> None:
    with _PLOCK:
        s = peek("bonus")
        if not s:
            return
        ex = s.get("extra") or {}
        ex["hand"] = [h for h in ex.get("hand") or [] if not (h.get("key") == k and h.get("account") == pid)]
        s["extra"] = ex
        _write("bonus", s)


# ------------------------------------------------------------------------------------------------ refresher
def run(loop_s: int = 45) -> None:
    while True:
        t0 = _now_s()
        for t in TABS:
            try:
                refresh(t)
            except Exception:  # noqa: BLE001  one tab never stops the others
                pass
        time.sleep(max(5, loop_s - (_now_s() - t0)))


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "counts"
    if cmd == "run":
        run(int(argv[1]) if len(argv) > 1 else 45)
    elif cmd == "refresh":
        for t in (argv[1:] or TABS):
            s = refresh(t)
            print(t, "busy" if s.get("busy") else f"{len(s.get('items') or [])} items in {s.get('took_s')} s", s.get("error") or "")
    else:
        print(json.dumps(counts(), indent=1))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())
