"""decide-1124 (Vincent Nov 24 "Build it", mockup decide-v1): the Board's Decide-now widget, picture first.

One read-only list per person, the SAME list it counts (the old "7 waiting" came from a different count than the list):
  - ask   = the person's Inbox items (core/inbox.py; answered through the existing POST /api/inbox/answer path, never a new writer)
  - stuck = Station-doctor items that belong to this person and are not cleared (state/game_stats.json doctor; they open the page)
Each card: who asked + age, a plain title, the chain step it holds (held here), one sentence, its answers with what each does,
what happens with no answer, and up to 3 pictures (the source Reels of the cluster it names; none on record = none shown).
Owner of nothing: it only reads. Cached 60 s per person; pictures 10 min per cluster.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

STATE = Path(__file__).resolve().parent.parent / "state"
PEOPLE = {"Vincent": "ceo", "Elle": "coo"}
CHAIN = ["sources", "plan", "made", "review", "posted", "views", "pvr"]
STEP = {"sources": "Sources", "plan": "Planning", "made": "Making", "review": "Review", "posted": "Posting", "views": "Views",
        "pvr": "Reads", "cluster": "Vertical pick", "stage_a": "Stage A", "production": "Production", "money": "Sales"}
_CL = re.compile(r"\b(V-\d{1,3}|NC\d{1,3}|C\d{1,2})\b")
_LOCK = threading.Lock()
_MEMO: dict = {}
_PICS: dict = {}
TTL, PIC_TTL = 60, 600
_BUILDING: dict = {}   # speed1127: one build lock per person (single flight)
_GEN = [0]             # speed1127: forget() bumps it; a build that started before a save is not kept


def _step_of(text: str, station: str | None) -> str | None:
    if station:
        return station
    t = (text or "").lower()
    m = re.search(r"\bS(\d{1,2})\b", text or "")
    by_s = {"1": "sources", "2": "sources", "3": "sources", "4": "cluster", "5": "made", "6": "review", "7": "posted",
            "8": "views", "9": "pvr", "10": "production", "11": "money"}
    if m and m.group(1) in by_s:
        return by_s[m.group(1)]
    for k, w in (("sources", "source"), ("cluster", "cluster"), ("made", "render"), ("review", "review"), ("posted", "post")):
        if w in t:
            return k
    return None


def _flow(step: str | None) -> list:
    """The chain strip around the held step: [{name, held}] (3-4 boxes)."""
    if not step:
        return []
    order = ["sources", "cluster", "stage_a", "plan", "made", "review", "posted", "views", "pvr", "production", "money"]
    if step not in order:
        return [{"name": STEP.get(step, step), "held": True}]
    i = order.index(step)
    lo, hi = max(0, i - 1), min(len(order), i + 3)
    return [{"name": STEP.get(k, k), "held": k == step} for k in order[lo:hi]]


def _clean(t, n=220) -> str:
    t = re.sub(r"\s*-?\s*Bottleneck:\s*S\d+[^-.]*[-.]?", " ", str(t or ""))
    t = re.sub(r"\(R-[A-Z0-9-]+(?:, R-[A-Z0-9-]+)*\)", "", t)
    t = " ".join(t.split())
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "…"


def _deadline(d) -> str:
    """actions-1124: the Inbox deadline is a dict {date, label, late}; plain words, nothing when there is no date."""
    if isinstance(d, dict):
        return f"Default by {d['date']}" if d.get("date") else ""
    return f"Default by {d}" if d else ""


CAP_OPTS = [{"i": 0, "label": "Remake once more", "does": "one extra paid render, then it goes to Review", "rec": False},
            {"i": 1, "label": "Skip this source", "does": "no more renders for this Reel", "rec": False},
            {"i": 2, "label": "Park", "does": "nothing more is spent until you choose (default)", "rec": True}]
LOOP_OPTS = [{"i": 0, "label": "Keep it", "does": "the order stays open; the loop re-checks every hour (default)", "rec": True},
             {"i": 1, "label": "Hand it on", "does": "the Strategist passes the order to the next owner", "rec": False}]


# sourcing-1124 (Vincent: source requests show up in Sourcing, not in Decide)
_SRC = re.compile(r"^\s*(?:(?P<a>[A-Z]+\d+) needs (?P<n>\d+) more sources"
                  r"|New creator handles for (?P<b>[A-Z]+\d+)\b(?:.*?need ~?(?P<m>\d+))?"
                  r"|Send new (?P<c>[A-Z]+\d+) source Reel links)", re.I)


NOT_DECISIONS = {"wake_cap"}


def _src(i) -> tuple | None:
    """(cluster, need or None) when an inbox item is a request for more sources, else None."""
    m = _SRC.match(str((i or {}).get("title") or ""))
    if not m:
        return None
    n = m.group("n") or m.group("m")
    return (m.group("a") or m.group("b") or m.group("c")).upper(), (int(n) if n else None)


def sourcing_asks(items: list) -> list:
    """Pure. One row per cluster: {cluster, need, keys[], done{key: Mark-done option index}}, in inbox order."""
    out: dict = {}
    for i in items or []:
        s = _src(i)
        if not s:
            continue
        row = out.setdefault(s[0], {"cluster": s[0], "need": None, "keys": [], "done": {}})
        if s[1] is not None:
            row["need"] = max(row["need"] or 0, s[1])
        k = i.get("key")
        row["keys"].append(k)
        opts = [o for o in (i.get("options") or []) if isinstance(o, dict)]
        n = next((x for x, o in enumerate(opts) if o.get("action") == "done" or str(o.get("label") or "").lower() == "mark done"), None)
        if n is not None:
            row["done"][k] = n
    return list(out.values())


def cards(person: str, inbox_items: list, doctor: list, pics=None, thread=None, held=None, loops=None) -> dict:
    """Pure. -> {count, cards[]} (asks first, oldest first; then this person's stuck items, worst first).
    thread(key) -> the card's conversation (core/decide_thread.view) or None; a card waiting on its bot is not the person's turn."""
    pics = pics or (lambda text: [])
    thread = thread or (lambda key: None)
    out = []
    for i in inbox_items or []:
        if _src(i):   # sourcing-1124: lives in the Sourcing step
            continue
        title = _clean(i.get("title"), 140)
        text = " ".join(str(i.get(k) or "") for k in ("title", "what_happened"))
        st = _step_of(text, None)
        ctx = (i.get("context") or {}) if isinstance(i.get("context"), dict) else {}
        out.append({"key": i.get("key"), "kind": "ask", "who": str(i.get("bot") or (i.get("owner") or {}).get("name") or "a bot"),
                    "age_h": i.get("age_h"), "title": title, "say": _clean(i.get("what_happened") or i.get("why")),
                    "flow": _flow(st), "big": i.get("level") == "high",
                    "options": [{"i": n, "label": _clean(o.get("label"), 60), "does": _clean(o.get("changes"), 140),
                                 "rec": bool(o.get("recommended"))} for n, o in enumerate(i.get("options") or []) if isinstance(o, dict)],
                    "default": _clean(ctx.get("if_no_answer") or _deadline(i.get("deadline")), 140),
                    "pics": pics(text), "thread": thread(i.get("key"))})
        th = out[-1]["thread"]
        out[-1]["turn"] = "bot" if th and th.get("waiting_on") == "bot" else "you"
    # held-1124: status notes are not decisions (the wake cap clears itself at midnight)
    stuck = [d for d in doctor or [] if isinstance(d, dict) and d.get("owner") == person and not d.get("cleared")
             and d.get("id") not in NOT_DECISIONS and not (d.get("id") == "render_cap" and held is not None and not held)]
    stuck.sort(key=lambda d: (-(d.get("level") or 0), -(d.get("oldest_h") or 0)))
    try:   # ap1129 OWNER1: a doctor row shows only to the person who owns its step now (core/autopilot_scope.keep)
        import autopilot_scope as _AS
        stuck = _AS.keep(person, stuck, text_fn=lambda d: str(d.get("label") or ""))
    except Exception:  # noqa: BLE001
        pass
    for d in stuck:
        did = str(d.get("id") or "")
        c = {"key": f"doctor:{did}", "kind": "stuck", "who": "Doctor", "age_h": d.get("oldest_h"),
             "title": _clean(d.get("label"), 140), "say": _clean(d.get("fix")), "flow": _flow(d.get("station")),
             "n": d.get("n"), "big": True, "options": [], "default": "", "pics": pics(str(d.get("label") or "")),
             "thread": None, "turn": "you", "reels": [], "problem": None}
        if did == "render_cap":   # actions-1124: each held Reel with its own Remake / Skip / Park (the cap card the bots read)
            c["reels"] = [dict(r, options=CAP_OPTS) for r in (held or [])]
            n = len(c["reels"])
            c["say"] = (f"{n} Reel{'s are' if n != 1 else ' is'} at its paid-render limit and waits on you" if n == 1 else f"{n} Reels are at their paid-render limit and wait on you") if n else "No Reel is held at the limit any more"
            c["default"] = "nothing more is spent (Park)"
        elif did.startswith("goal_ceo_") and loops:
            pb = loops[0]
            c["problem"] = pb.get("id")
            c["say"] = _clean(pb.get("what"), 260) or c["say"]
            c["options"] = LOOP_OPTS
            c["default"] = _clean(pb.get("default"), 140)
        out.append(c)
    # sourcing-1124b (Vincent: "it still show here"): a card held at the Sources step lives in the Sourcing step
    src = [c for c in out if any(f.get("held") and f.get("name") == STEP["sources"] for f in c.get("flow") or [])]
    out = [c for c in out if c not in src]
    return {"count": len(out), "asks": sum(1 for c in out if c["kind"] == "ask"),
            "yours": sum(1 for c in out if c["turn"] == "you"), "cards": out, "sourcing_cards": src}


def _cluster_pics(code: str) -> list:
    now = time.time()
    with _LOCK:
        hit = _PICS.get(code)
    if hit and now - hit[0] < PIC_TTL:
        return hit[1]
    pics = []
    try:
        import stagea_page as SP
        reels, labels = SP._store()
        analyst, live = SP._truth_parts()
        rows = (SP.sources(code, reels, labels, analyst, live) or {}).get("reels") or []
        for r in rows[:3]:
            m = r.get("media") or r
            pics.append({"thumb": m.get("thumb"), "embed": m.get("embed") or (f"https://www.instagram.com/reel/{r.get('code')}/embed/"),
                         "label": f"@{r.get('creator') or r.get('handle') or '?'}", "views": r.get("views")})
    except Exception:  # noqa: BLE001  no pictures on record = none shown (never a placeholder that looks like data)
        pics = []
    with _LOCK:
        _PICS[code] = (now, pics)
    return pics


def _pics(text: str) -> list:
    m = _CL.search(text or "")
    return _cluster_pics(m.group(1)) if m else []


def _why(e: dict) -> str | None:
    """held-1124: the newest words of a person (Elle / Vincent) on this Reel, plain: 'Elle: redo it without the caption'."""
    for h in reversed(e.get("history") or []):
        who = str(h.get("by") or "")
        for p in ("Elle", "Vincent"):
            if who.startswith(p) and h.get("note"):
                return f"{p}: " + re.sub(r"\s*\(.*$", "", str(h["note"])).strip()
    return None


def answered_caps(problems: list) -> dict:
    """Pure. parked-1125 (Vincent Nov 25 "bad design man"): {ec_id: answer} for render-limit questions already answered (solved)."""
    out = {}
    for p in problems or []:
        if isinstance(p, dict) and str(p.get("key") or "").startswith("hfcap-") and p.get("status") == "solved":
            ec = (p.get("links") or {}).get("ec_id")
            if ec:
                note = str(p.get("resolution_note") or "")
                out[ec] = note.rsplit(":", 1)[-1].strip() or "answered"
    return out


def held_from(d: dict, paid_cap, answered: dict | None = None) -> list:
    """Pure. Reels still waiting on a remake answer whose paid renders reached the cap. paid_cap(ec) -> (paid, cap).
    held-1124: a Reel the server already default-skipped (no answer in 24 h, the Producer moved on) is not asked again."""
    out = []
    for ec, e in (d.items() if isinstance(d, dict) else []):
        if not isinstance(e, dict) or e.get("state") not in ("waiting", "fix") or e.get("default_skipped_at"):
            continue
        if ec in (answered or {}):   # parked-1125: answered (Park / Skip / Remake) = not a decision any more
            continue
        try:
            paid, cap = paid_cap(ec)
        except Exception:  # noqa: BLE001
            continue
        if paid >= cap:
            out.append({"ec": ec, "paid": paid, "cap": cap, "label": re.sub(r"-PROD-|-REPAIR-", " · ", ec), "why": _why(e)})
    return out[:12]


def held_reels() -> list:
    """Reels waiting (remake OK pending) whose paid renders reached their cap (higgsfield_step.render_cap)."""
    try:
        import remake_ok as RO
        import higgsfield_step as HS
        d = json.loads((STATE / "remake_ok.json").read_text(encoding="utf-8"))
        d = (d.get("ecs") or d.get("items") or d) if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return []
    try:
        ans = answered_caps((json.loads((STATE / "problems.json").read_text(encoding="utf-8")) or {}).get("problems") or [])
    except (OSError, ValueError):
        ans = {}
    return held_from(d, lambda ec: (len(RO._paid(ec)), HS.render_cap(ec)), ans)


def loop_cards(person: str) -> list:
    """Open 'Loop: ...' decision cards owned by this person (goal loop), newest first."""
    role = PEOPLE.get(person or "")
    try:
        d = json.loads((STATE / "problems.json").read_text(encoding="utf-8")).get("problems") or []
    except (OSError, ValueError):
        return []
    rows = [p for p in d if p.get("status") == "open" and p.get("owner") == role and str(p.get("title") or "").startswith("Loop:")]
    out = []
    for p in sorted(rows, key=lambda x: str(x.get("created_at") or ""), reverse=True):
        det = str(p.get("details") or "")
        what = re.search(r"What happened: (.*?)(?:\n|$)", det)
        dflt = re.search(r"Default: (.*?)(?:\n|$)", det)
        out.append({"id": p.get("id"), "title": p.get("title"), "what": what.group(1) if what else "", "default": dflt.group(1) if dflt else ""})
    return out


def api_get(person: str | None) -> tuple:
    role = PEOPLE.get(person or "")
    if not role:
        return {"ok": False, "error": "Sign in as Vincent or Elle."}, 403
    now = time.time()
    with _LOCK:
        hit = _MEMO.get(person)
        lk = _BUILDING.setdefault(person, threading.Lock())
    if hit and now - hit[0] < TTL:
        return hit[1], 200
    # speed1127 (Vincent Nov 27 "every hud take a while to load"): the Decide part, the Today part and the model sheet asked at the
    # same moment and each built this list (18-19 s each, measured). Now the first caller builds; the others wait and share it.
    with lk:
        with _LOCK:
            hit, gen = _MEMO.get(person), _GEN[0]
        if hit and time.time() - hit[0] < TTL:
            return hit[1], 200
        now = time.time()
        out = _build(person, role)
        with _LOCK:
            if gen == _GEN[0]:   # a forget() (a save) during the build: this answer may predate it, so it is not kept
                _MEMO[person] = (now, out)
        return out, 200


def _build(person: str, role: str) -> dict:
    try:
        import inbox as IB
        items = ((IB.get(role, wait_s=8) or {}).get("payload") or {}).get("items") or []
    except Exception:  # noqa: BLE001
        items = []
    try:
        doc = (json.loads((STATE / "game_stats.json").read_text(encoding="utf-8")) or {}).get("doctor") or []
    except (OSError, ValueError):
        doc = []
    th = None
    try:
        import decide_thread as DT
        DT.sync()
        th = DT.view
    except Exception:  # noqa: BLE001  the cards still show; a thread that can't be read shows none
        th = None
    return {"ok": True, "person": person, **cards(person, items, doc, _pics, th, held_reels(), loop_cards(person)),
            "sourcing": sourcing_asks(items)}


def forget(person: str | None = None) -> None:
    with _LOCK:
        _GEN[0] += 1
        if person:
            _MEMO.pop(person, None)
        else:
            _MEMO.clear()
