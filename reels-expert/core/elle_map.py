"""elle_map (elle-1126, Vincent Nov 26, mockup birdseye-elle-v2): Elle's Bird's-eye = her pipeline as ONE picture-first map.

Read-only. Built from the reads her Board already makes (nothing new is measured here):
  today_view.api_get("Elle")       the Board's "Today, in order" steps (fix, supply, accounts, rounds, review, reel supply)
  decide_view.api_get("Elle")      her Decide cards (answered through the Board's own /api/inbox/answer or /api/decide/v1)
  cluster_bank.api_get(.., "Elle") watch list, main-posting clusters, passed Reels waiting (Add all passed)
  cluster_bank.HEALTH              the hourly upstream snapshot (intake, scrape, labels + their live cause, weekly batch, bank)
  model_sheet sheet (Elle)         her accounts' slots (names, never codes)
  birdseye_pics.live()             the machine's pictures, WITHOUT the market map
pure() is a WHITELIST: only the fields the page draws are copied, and every word goes through clean() (plain names, no codes,
no money, no positioning, "Insights phone" for the phone). Elle's hard rules hold at the API, not only on the page.
Supply low = under SUPPLY_LOW_WEEKS (2) weeks of sources, the Board's "drying" line. No Elle -> Vincent message path exists, so
"Tell Vincent: supply low" is a line, not a button.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUPPLY_LOW_WEEKS = 2.0
OPEN_KEYS = {"sourcing", "review", "publishing", "accounts", "bonus", "posts"}   # the Board's Open map, minus Vincent's pages
CODE_RX = re.compile(r"\(?\b(camp_\d+|wp_[0-9a-f]+|V-\d{1,3}|N?C\d{1,3}|CC\d+|EC\d+|RV\d+|R-[A-Z]{2,}[A-Z-]*|IG\d+|ig_\w+|QB-\w+|LK-\w+|POS-\d+)\b\)?")
MONEY_RX = re.compile(r"\$\s?\d|\bNET\b|\bprofit|\bprices?\b|\bcosts?\b|\brevenue|\bspend|\bpaid render|\bUSD\b|\bbudget|\bpayment", re.I)
POS_RX = re.compile(r"position|market map|\bmarket\b|\bpersona\b", re.I)
PHONE_STEPS = ["Phone on", "Same Wi-Fi as the PC", "Settings > Developer options > Wireless debugging ON"]
PHONE_WHO = "Still offline after this? Send Rosie the screenshots."   # doctor.CAUSES pixel_read fix: "phone online, or send Rosie the screenshots"
ROAD = [("accounts", "Accounts"), ("warmup", "Warm-up"), ("slots", "Slots"), ("making", "Making"), ("review", "Review"), ("posting", "Posting"), ("profile", "Profile")]
MACHINE = [("creators", "intake", "You add creators"), ("scrape", "scrape", "Reels scraped"), ("labels", "labels", "Labels"), ("reader_a", "reader_a", "Weekly batch"),
           ("watch", None, "Watch list"), ("bank", "bank", "Vertical bank")]   # BIRTHGATE round 2: the word Elle reads


def clean(text, names: dict | None = None) -> str:
    """Plain words for Elle: codes -> names (or gone), FB1 -> Facebook 1, the phone by its job, and any part that carries money or
    positioning dropped (parts = ' · ' / '; ' / '(...)' pieces)."""
    t = str(text or "")
    names = names or {}
    t = re.sub(r"\(\s*(Positioning|Persona)[^)]*\)", "", t)
    t = re.sub(r"\([^)]*payment[^)]*\)", "", t, flags=re.I)
    t = re.sub(r"\bFB(\d)\b", r"Facebook \1", t)
    t = re.sub(r"\bthe Pixel's\b", "the Insights phone's", t)
    t = re.sub(r"\b(the )?Pixel\b", "the Insights phone", t)

    def code(m):
        c = m.group(1)
        n = names.get(c) or names.get(c.upper())
        return n if n else ""
    t = CODE_RX.sub(code, t)
    parts = re.split(r"(\s·\s|;\s)", t)
    keep = []
    for i in range(0, len(parts), 2):
        p = parts[i]
        if MONEY_RX.search(p) or POS_RX.search(p):
            continue
        keep.append(p)
    t = " · ".join(x.strip() for x in keep if x.strip())
    t = re.sub(r"\(\s*\)", "", t)
    t = re.sub(r"\s{2,}", " ", t).replace(" ,", ",").replace(" .", ".").strip(" ·;:,")
    try:   # BIRTHGATE: Elle reads "vertical", never "cluster" (the same word rules as plain_names; cluster=Cx and ids untouched)
        import plain_names as _PN
        for a, b in _PN._SUBS:
            if "luster" in a:
                t = re.sub(a, b, t)
    except Exception:  # noqa: BLE001
        pass
    return t


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _step(today: dict, key: str) -> dict:
    return next((s for s in (today or {}).get("steps") or [] if s.get("key") == key), None) or {}


def _opts(c: dict, names) -> list:
    return [{"i": o.get("i"), "label": clean(o.get("label"), names), "does": clean(o.get("does"), names), "rec": bool(o.get("rec"))}
            for o in c.get("options") or [] if o.get("i") is not None]


def _card(c: dict, names) -> dict:
    return {"key": str(c.get("key") or ""), "title": clean(c.get("title"), names), "say": clean(c.get("say"), names),
            "options": _opts(c, names), "problem": c.get("problem") or None, "words": c.get("words") is not False,
            "open": c.get("open") if c.get("open") in OPEN_KEYS else None, "open_label": clean(c.get("open_label") or "Open", names)}


def _phone_card(today: dict) -> dict | None:
    fix = _step(today, "fix")
    for c in fix.get("dcards") or []:
        if re.search(r"phone|pixel|wireless", str(c.get("title") or "") + " " + str(c.get("say") or ""), re.I):
            return c
    return None


def _phone_off(today: dict) -> bool:
    return any(c.get("tile") == "phone" and c.get("tone") == "red" for c in _step(today, "rounds").get("cards") or []) or bool(_phone_card(today))


def today_chips(today: dict, names) -> list:
    steps = [s for s in (today or {}).get("steps") or [] if s.get("key") != "cleared"]
    first = next((i for i, s in enumerate(steps) if s.get("red")), None)
    out, n = [], 0
    for i, s in enumerate(steps):
        no = "!" if s.get("key") == "alerts" else str(n + 1)
        if s.get("key") != "alerts":
            n += 1
        out.append({"key": s.get("key"), "no": no, "title": clean(str(s.get("title") or "").split(" · ")[0], names), "pr": clean(s.get("pr"), names),
                    "red": bool(s.get("red")), "now": i == first})
    return out


def machine(health: list, bank: dict, pics: dict, names, low_names: set) -> dict:
    H = {r.get("key"): r for r in health or [] if isinstance(r, dict)}
    steps = []
    for key, hkey, name in MACHINE:
        r = H.get(hkey) or {}
        steps.append({"key": key, "name": name, "state": r.get("state") or "grey", "value": r.get("value") if isinstance(r.get("value"), (int, float)) else None,
                      "why": clean(r.get("why"), names)})
    th = (pics or {}).get("thumbs") or {}
    watch = sorted([r for r in (bank or {}).get("watch") or [] if not r.get("main")], key=lambda r: -(r.get("have") or 0))
    mains = [r for r in ((bank or {}).get("bank") or []) + ((bank or {}).get("watch") or []) if r.get("main") or r.get("state") == "bank"]
    worst = next((r for r in health or [] if r.get("state") == "red" and r.get("key") in ("intake", "scrape", "labels", "reader_a", "bank")), None) or \
        next((r for r in health or [] if r.get("state") == "yellow" and r.get("key") in ("intake", "scrape", "labels", "reader_a", "bank")), None)
    nw = (pics or {}).get("new_week") or {}
    sc = (pics or {}).get("scraped") or {}
    cr = (bank or {}).get("creators") or {}
    passed = ((bank or {}).get("passed") or {}).get("n")
    return {"steps": steps,
            "creators": {"faces": list(((pics or {}).get("creators") or {}).get("faces") or [])[:3], "can_add": bool(cr.get("can_add")), "suggest": bool(cr.get("suggest"))},
            "scraped": {"thumbs": list(sc.get("thumbs") or [])[:3], "week": sc.get("week") if isinstance(sc.get("week"), int) else None},
            "new_week": {"items": [{"name": clean(x.get("name"), names), "img": x.get("img")} for x in (nw.get("items") or [])[:6]],
                         "more": nw.get("more") if isinstance(nw.get("more"), int) else 0, "span": clean(nw.get("span"))},
            "watch": [{"name": clean(r.get("name") or names.get(r.get("cluster")), names), "have": int(r.get("have") or 0)} for r in watch[:16]],
            "bank": [{"name": clean(r.get("name") or names.get(r.get("cluster")), names), "img": th.get(str(r.get("cluster") or "").upper()),
                      "weeks": r.get("_weeks"), "low": str(r.get("cluster") or "").upper() in low_names} for r in mains],
            "bottleneck": clean(worst.get("why"), names) if worst else "",
            "passed": passed if isinstance(passed, int) else None}


def road(today: dict, decide: dict, bank: dict, slots: list, pics: dict, names, phone_key) -> list:
    th = (pics or {}).get("thumbs") or {}
    acc = _step(today, "accounts")
    qual = next((b for b in acc.get("bars") or [] if str(b.get("label") or "").lower().startswith("qualified")), {})
    q = re.match(r"\s*(\d+)\s*/\s*(\d+)", str(qual.get("value") or ""))
    plan = acc.get("plan") or []
    warming = {str(p.get("handle") or "").lstrip("@") for p in plan}
    setup = {}
    for c in _step(today, "accountsd").get("dcards") or []:
        m = re.match(r"@(\S+) setup\s*·\s*(.+)$", str(c.get("title") or ""))
        if m:
            setup[m.group(1)] = "setup · " + m.group(2)
    pace = next((c for c in _step(today, "accountsd").get("dcards") or [] if str(c.get("key") or "").startswith("elle:pace")), None)
    rows = []
    for a in slots or []:
        h = str(a.get("handle") or "")
        kinds = [s.get("kind") for s in a.get("slots") or []]
        word = "main posting" if "main posting" in kinds else "Stage A" if "Stage A" in kinds else setup.get(h) or ("warm-up" if h in warming else "setup")
        rows.append({"handle": "@" + h, "word": clean(word, names), "state": "bad" if h in setup else "ok"})
    a_cards = [{"key": str(c.get("key") or ""), "title": clean(c.get("title"), names), "btn": "+ Make account" if c.get("key") == "accounts" else clean(c.get("btn"), names),
                "open": c.get("open")} for c in acc.get("cards") or [] if c.get("open")]
    accounts = {"key": "accounts", "name": "Accounts", "count": f"{q.group(1)} of {q.group(2)}" if q else "", "unit": "qualified",
                "state": "bad" if acc.get("red") else "ok", "sub": clean((pace or {}).get("say"), names), "rows": rows, "cards": a_cards[:1]}
    dcards = [_card(c, names) for c in (decide or {}).get("cards") or [] if str(c.get("key") or "") != str(phone_key or "-")]
    warm = {"key": "warmup", "name": "Warm-up", "count": str(len(plan)), "unit": "warming", "state": "bad" if _phone_off(today) else "ok",
            "phone_off": _phone_off(today), "cards": dcards}
    sl_acc, free = [], 0
    for a in slots or []:
        tiles = []
        for s in a.get("slots") or []:
            if s.get("kind") == "free":
                tiles.append({"kind": "free"})
            else:
                tiles.append({"kind": clean(s.get("kind"), names), "name": clean(s.get("name") or names.get(s.get("key")), names), "img": th.get(str(s.get("key") or "").upper())})
        free += int(a.get("free") or 0)
        sl_acc.append({"handle": "@" + str(a.get("handle") or ""), "free": int(a.get("free") or 0), "over": int(a.get("over") or 0), "tiles": tiles})
    slots_n = {"key": "slots", "name": "Slots", "count": str(free), "unit": "free", "state": "bad" if any(x["over"] for x in sl_acc) else "ok", "accounts": sl_acc}
    making = {"key": "making", "name": "Making", "count": "", "unit": "", "state": "grey"}   # the page fills it from the chain read it already makes
    rv = _step(today, "review")
    m = re.match(r"\s*(\d+)", str(rv.get("pr") or ""))
    passed = ((bank or {}).get("passed") or {}).get("n")
    review = {"key": "review", "name": "Review", "count": m.group(1) if m else "", "unit": "waiting", "state": "bad" if rv.get("red") else "ok",
              "passed": passed if isinstance(passed, int) else None,
              "cards": [{"title": clean(c.get("title"), names), "n": c.get("n"), "open": c.get("open"), "btn": clean(c.get("btn"), names),
                         "pics": [p.get("img") for p in c.get("pics") or [] if p.get("img")][:3]} for c in rv.get("cards") or []]}
    rd = _step(today, "rounds").get("rounds") or {}
    routes = [{"content": clean(r.get("content"), names), "route": clean(r.get("route"), names), "state": clean(r.get("state"), names), "color": r.get("color") or "grey"}
              for r in rd.get("routes") or []]
    reds = sum(1 for r in routes if r["color"] == "red")
    posting = {"key": "posting", "name": "Posting", "count": str(reds), "unit": "red", "state": "bad" if reds else "ok", "routes": routes,
               "fb": [{"fb": str(f.get("id") or ""), "label": clean(f.get("label"), names),
                       "tick": {"by": clean(f["tick"].get("by")), "at": clean(f["tick"].get("at"))} if isinstance(f.get("tick"), dict) else None} for f in rd.get("fb") or []]}
    ps = acc.get("psetup") or {}
    prof = {"key": "profile", "name": "Profile", "count": f"{int(ps.get('done') or 0)} of {int(ps.get('total') or 0)}", "unit": "up",
            "state": "ok" if ps.get("total") and ps.get("done") == ps.get("total") else "warn", "model": ps.get("model"),
            "accounts": [{"id": a.get("id"), "handle": clean(a.get("handle"), names)} for a in ps.get("accounts") or []],
            "rows": [{"key": r.get("key"), "label": clean(r.get("label"), names), "cells": {k: {"state": (v or {}).get("state")} for k, v in (r.get("cells") or {}).items()}}
                     for r in ps.get("rows") or []],
            "empty": clean(ps.get("empty"), names)}
    return [accounts, warm, slots_n, making, review, posting, prof]


def pure(inp: dict) -> dict:
    """Pure. inp = {today, decide, bank, health (rows), slots {model id: [...]}, pics, models} -> Elle's map (whitelisted)."""
    today = inp.get("today") or {}
    names = dict(today.get("names") or {})
    models = inp.get("models") or []
    live = next((m for m in models if m.get("status") == "live"), None) or {}
    slots = (inp.get("slots") or {}).get(live.get("id")) or []
    sup = (_step(today, "reelwatch").get("supply") or {}).get("clusters") or []
    weeks = {str(c.get("cluster") or "").upper(): _num(c.get("weeks")) for c in sup}
    low = [{"name": clean(names.get(c) or c, names), "weeks": w} for c, w in weeks.items() if w is not None and w < SUPPLY_LOW_WEEKS]
    low_names = {c for c, w in weeks.items() if w is not None and w < SUPPLY_LOW_WEEKS}
    bank = json.loads(json.dumps(inp.get("bank") or {}))
    for r in (bank.get("bank") or []) + (bank.get("watch") or []):
        r["_weeks"] = weeks.get(str(r.get("cluster") or "").upper())
    phone = _phone_card(today)
    rv = _step(today, "review")
    m = re.match(r"\s*(\d+)", str(rv.get("pr") or ""))
    line = []
    if _phone_off(today):
        line.append("Insights phone offline (no reads, no phone Stories, no carousels)")
    if m and rv.get("red"):
        line.append(f"Review {m.group(1)} waiting")
    fix = None
    if phone:
        fix = dict(_card(phone, names), steps=list(PHONE_STEPS), who=PHONE_WHO)
    sp = _step(today, "supply")
    supply = {"bars": [{"label": clean(b.get("label"), names), "value": clean(b.get("value"), names), "pct": b.get("pct") or 0} for b in sp.get("bars") or []],
              "low": low,
              "cards": [{"title": clean(c.get("title"), names), "say": clean(c.get("say"), names), "open": c.get("open"), "label": clean(c.get("open_label") or "Open", names)}
                        for c in _step(today, "supplyd").get("dcards") or [] if c.get("open")]}
    drafts = [{"name": clean(m2.get("name")), "step": "Build · Vincent"} for m2 in models if m2.get("status") != "live"]
    return {"today": today_chips(today, names),
            "blocking": {"line": " · ".join(line), "fix": fix},
            "machine": machine(inp.get("health") or [], bank, inp.get("pics") or {}, names, low_names),
            "road": road(today, inp.get("decide") or {}, bank, slots, inp.get("pics") or {}, names, (phone or {}).get("key")),
            "supply": supply, "drafts": drafts, "model": live.get("name") or ""}


# ------------------------------------------------------------------ live inputs (read-only)
def _read(p: Path, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def live(models: list) -> dict:
    """Elle's map from the live reads. A part that cannot be read draws empty (and says so in 'missing')."""
    inp, miss = {"models": models}, []
    try:
        import today_view as TV
        inp["today"] = TV.api_get("Elle")[0]
    except Exception as e:  # noqa: BLE001
        miss.append("today " + type(e).__name__)
    try:
        import decide_view as DV
        inp["decide"] = DV.api_get("Elle")[0]
    except Exception as e:  # noqa: BLE001
        miss.append("decide " + type(e).__name__)
    try:
        import cluster_bank as CB
        inp["bank"] = CB.api_get("/api/bank/v1", {}, "Elle")[0]
        inp["health"] = (_read(CB.HEALTH, {}) or {}).get("rows") or []
    except Exception as e:  # noqa: BLE001
        miss.append("bank " + type(e).__name__)
    try:
        import model_sheet as MS
        inp["slots"] = {}
        for m in models or []:
            if m.get("status") == "live":
                s, c = MS.api_get({"model": m.get("id")}, "Elle")
                inp["slots"][m.get("id")] = s.get("slots") or [] if c == 200 else []
    except Exception as e:  # noqa: BLE001
        miss.append("slots " + type(e).__name__)
    try:
        import birdseye_pics as BP
        px = BP.live()
        inp["pics"] = {k: px.get(k) for k in ("creators", "scraped", "new_week", "thumbs")}   # never the market map
    except Exception as e:  # noqa: BLE001
        miss.append("pictures " + type(e).__name__)
    out = pure(inp)
    out["missing"] = [clean(x) for x in miss]
    return out


# ------------------------------------------------------------------ Bird's-Eye Cockpit v2 COO whitelisters (Elle ONLY sees operational fields)
_STRICT_CODE_RX = re.compile(
    r"\(?\b(camp_\d+|wp_[0-9a-f]+|ML\d+|V-\d{1,3}|N?C\d{1,3}|CC\d+|EC-?\d+|RV\d+|R-[A-Z]{2,}[A-Z-]*|IG\d+|ig_\w+|QB-\w+|LK-[A-Za-z0-9_]+|POS-\d+)\b\)?"
)
_STRICT_MONEY_RX = re.compile(r"\$|\bNET\b|\bprofit\b|\bprices?\b|\bcosts?\b|\brevenue\b|\bspend\b|\bUSD\b|\bbudget\b", re.I)


def clean_elle_text(text, names: dict | None = None) -> str:
    """Extra-strict text scrubber for Elle's Cockpit v2 operational views: zero CEO codes (ML*, V-*, C*, NC*, CC*, EC*, LK*),
    zero money/spend/NET/$, zero positioning/strategy jargon."""
    t = clean(text, names)
    t = _STRICT_CODE_RX.sub("", t)
    t = _STRICT_MONEY_RX.sub("", t)
    t = re.sub(r"\(\s*\)", "", t)
    t = re.sub(r"\s{2,}", " ", t).strip(" ·;:,")
    return t


def clean_elle_multiline(text, names: dict | None = None) -> str:
    """Line-preserving strict scrubber for IG bios shown read-only to Elle."""
    lines = []
    for raw in str(text or "").splitlines():
        s = _STRICT_CODE_RX.sub("", raw)
        s = _STRICT_MONEY_RX.sub("", s)
        s = re.sub(r"\s{2,}", " ", s).strip()
        if s:
            lines.append(s)
    return "\n".join(lines)


def _safe_handle(h) -> str:
    s = str(h or "").strip().lstrip("@")
    if not s or s.startswith("ig_"):
        return ""
    return "@" + s


def _safe_media_url(u) -> str | None:
    s = str(u or "").strip()
    if s.startswith("/api/birdseye/v2/media?"):
        return s
    return None


def _clean_carousel_slot(s: dict) -> dict:
    if not isinstance(s, dict):
        return {}
    slides = [u for u in (s.get("our_slides") or []) if isinstance(u, str) and u.startswith("/api/birdseye/v2/media?kind=slide&slot=")]
    return {
        "slot_id": str(s.get("slot_id") or ""),
        "slot_index": int(s.get("slot_index") or 0),
        "account": _safe_handle(s.get("account")),
        "stage": str(s.get("stage") or "picked"),
        "approval_state": str(s.get("approval_state") or "awaiting_tick"),
        "approval_by": str(s.get("approval_by") or "") or None,
        "approval_at": str(s.get("approval_at") or "") or None,
        "title": clean_elle_text(s.get("title")),
        "preset_caption": clean_elle_text(s.get("preset_caption")),
        "preset_music": clean_elle_text(s.get("preset_music")),
        "preset_music_artist": clean_elle_text(s.get("preset_music_artist")),
        "source_code": str(s.get("source_code") or ""),
        "source_creator": str(s.get("source_creator") or "").lstrip("@"),
        "source_thumb_url": _safe_media_url(s.get("source_thumb_url")),
        "our_slides": slides,
        "slides_n": int(s.get("slides_n") or len(slides) or 0),
        "qa_note": clean_elle_text(s.get("qa_note")),
        "custom": bool(s.get("custom")),
        "updated_at": str(s.get("updated_at") or "") or None,
    }


def whitelist_carousels(payload: dict) -> dict:
    """Strictly whitelisted COO operational view for Carousel Studio (zero CEO money/codes/strategy/job_ids)."""
    c = payload.get("counts") or {}
    return {
        "ok": bool(payload.get("ok", True)),
        "model_id": str(payload.get("model_id") or ""),
        "viewer": "Elle",
        "role": "coo",
        "making_hold": bool(payload.get("making_hold")),
        "counts": {k: int(c.get(k) or 0) for k in ("picked", "making", "ready", "posted", "total")},
        "slots": [_clean_carousel_slot(x) for x in (payload.get("slots") or [])],
        "queue": [_clean_carousel_slot(x) for x in (payload.get("queue") or [])],
        "music_suggestions": [
            {
                "id": str(m.get("id") or ""),
                "track": clean_elle_text(m.get("track")),
                "artist": clean_elle_text(m.get("artist")),
                "state": clean_elle_text(m.get("state")),
            }
            for m in (payload.get("music_suggestions") or []) if isinstance(m, dict)
        ],
    }


def whitelist_market_carousels(payload: dict) -> dict:
    """Strictly whitelisted 795-carousel browser for Elle: preserves best-match visual order, strips strategy/similarity/money codes."""
    def item(r: dict) -> dict:
        if not isinstance(r, dict):
            return {}
        return {
            "code": str(r.get("code") or ""),
            "creator": str(r.get("creator") or "").lstrip("@"),
            "caption": clean_elle_text(r.get("caption")),
            "slides_n": int(r.get("slides_n") or 0),
            "likes": int(r.get("likes") or 0),
            "comments": int(r.get("comments") or 0),
            "posted_at": str(r.get("posted_at") or "") or None,
            "url": str(r.get("url") or ""),
            "thumb_url": _safe_media_url(r.get("thumb_url")),
            "slide_thumbs": [u for u in (r.get("slide_thumbs") or []) if _safe_media_url(u)],
            "recommended": bool(r.get("recommended")),
        }
    return {
        "ok": bool(payload.get("ok", True)),
        "model_id": str(payload.get("model_id") or ""),
        "viewer": "Elle",
        "role": "coo",
        "scope": str(payload.get("scope") or "all"),
        "q": str(payload.get("q") or ""),
        "limit": int(payload.get("limit") or 48),
        "offset": int(payload.get("offset") or 0),
        "total": int(payload.get("total") or 0),
        "cached_slide_count": int(payload.get("cached_slide_count") or 0),
        "recommended": [item(x) for x in (payload.get("recommended") or [])],
        "items": [item(x) for x in (payload.get("items") or [])],
    }


def whitelist_profile_panel(payload: dict) -> dict:
    """Strictly whitelisted COO operational view for Highlights (editable) + Bio & Default Links (strictly read-only)."""
    hls = []
    for h in payload.get("highlights") or []:
        if not isinstance(h, dict):
            continue
        hls.append({
            "id": str(h.get("id") or ""),
            "title": clean_elle_text(h.get("title")),
            "order": int(h.get("order") or 0),
            "cover_url": _safe_media_url(h.get("cover_url")),
            "custom_cover": bool(h.get("custom_cover")),
            "accounts": [a for a in (_safe_handle(x) for x in (h.get("accounts") or [])) if a],
            "updated_by": str(h.get("updated_by") or "") or None,
            "updated_at": str(h.get("updated_at") or "") or None,
        })
    bios = []
    for b in payload.get("recommended_bios") or []:
        if not isinstance(b, dict):
            continue
        txt = clean_elle_multiline(b.get("bio"))
        if txt:
            bios.append({"handle": _safe_handle(b.get("handle")), "bio": txt})
    accs = []
    for a in payload.get("accounts") or []:
        if not isinstance(a, dict):
            continue
        accs.append({
            "handle": _safe_handle(a.get("handle")),
            "default_bridge_url": str(a.get("default_bridge_url") or ""),
            "live_ig_link": str(a.get("live_ig_link") or ""),
            "link_matches": bool(a.get("link_matches")),
            "live_bio": clean_elle_multiline(a.get("live_bio")),
            "live_highlights_count": int(a.get("live_highlights_count") or 0),
            "last_read_day": str(a.get("last_read_day") or "") or None,
        })
    return {
        "ok": bool(payload.get("ok", True)),
        "model_id": str(payload.get("model_id") or ""),
        "model_name": clean_elle_text(payload.get("model_name")),
        "viewer": "Elle",
        "role": "coo",
        "can_edit_highlights": True,
        "can_edit_bio": False,
        "highlights": hls,
        "bio": clean_elle_multiline(payload.get("bio")),
        "bio_cta": clean_elle_text(payload.get("bio_cta")),
        "recommended_bios": bios,
        "accounts": accs,
    }
