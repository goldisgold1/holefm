"""elle-1125 (Vincent Nov 25 "approved", mockup docs/mockups/elle_decide_v1): Elle's decisions on top of her Today, in the SAME
card schema and renderer as Vincent's dcards (board.html drow): Fix requests, Posting decisions, Supply decisions, Account
decisions, then a folded "Cleared today" line. Her existing sections stay below, unchanged.

Owner of nothing new. Reads: Station-doctor items (game_stats.json), her Inbox items (core/inbox.py), autopost's posting-check
holds (state/autopost.json last.waiting), the COO view (inputs, setups), the account demand snapshot (its daily pace), and the
auto-triage log of old asks (state/auto_triage.json elle_old). Answers only through writes that already exist: a card's options
are the Inbox options of the ask it carries (POST /api/inbox/answer); a card with no such write shows its fix line and an Open link.

The old-ask rule (route_old, run by core/auto_triage hourly): an Elle ask older than 7 days goes back to the bot that raised it
through the existing route-card path (auto_triage.step_route_tasks, key elle-old-<id>, idempotent by key); while that card is
open the ask leaves her Inbox (core/inbox.collect, "sent back"). A funnel-test ask is never Elle's: it moves to Vincent through
the existing owner path (work_planning update owner=ceo, the A3 route). Each one is logged in auto_triage.json elle_old.
Merged asks (the phone ask, a setup ask) are never sent back: their card above carries them."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

STATE = Path(__file__).resolve().parent.parent / "state"
ICT = timezone(timedelta(hours=7))
OLD_H = 7 * 24
PHONE = re.compile(r"wireless debugging|insights phone|\bpixel\b|phone read", re.I)
SETUP = re.compile(r"^\s*set ?up (?:new )?account", re.I)
FUNNEL = re.compile(r"\bfunnel test\b", re.I)
MONEY = re.compile(r"\$|\bNET\b|\bspend|\bbudget|top.?up|paid render|\bUSD\b|\brevenue\b", re.I)


def _f(name: str, held: bool = False, done: bool = False) -> dict:
    return {"name": name, "held": held, "done": done}


def _card(key, who, title, say, flow, default, tone="gold", tag="", options=None, open_=None, open_label=None, detail="",
          age_h=None, kind="stuck") -> dict:
    """Vincent's dcard schema (decide_view.cards) + the Elle look: tag, tone, the step strip, an Open link."""
    return {"key": key, "kind": kind, "who": who, "age_h": age_h, "title": title, "say": say, "flow": flow,
            "options": options or [], "default": default, "pics": [], "turn": "you", "thread": None, "reels": [], "problem": None,
            "tag": tag, "tone": tone, "strip": True, "open": open_, "open_label": open_label, "detail": detail,
            "words": bool(options)}


def _safe(title: str) -> str:
    """Elle never sees money: a money-worded title is named, not shown."""
    t = " ".join(str(title or "").split())
    return "a money question (Vincent's)" if MONEY.search(t) else t


# ---------------------------------------------------------------- which asks are merged, moved or sent back
def _src(x: dict) -> bool:
    try:
        import decide_view as DV
        return bool(DV._src(x))
    except Exception:  # noqa: BLE001
        return False


def is_phone(x: dict) -> bool:
    return bool(PHONE.search(str(x.get("title") or "")))


def is_setup(x: dict) -> bool:
    return x.get("decision_type") == "account_setup" or bool(SETUP.search(str(x.get("title") or "")))


def is_funnel(x: dict) -> bool:
    return x.get("decision_type") == "funnel_test" or bool(FUNNEL.search(str(x.get("title") or "")))


def old_asks(items: list, old_h: float = OLD_H) -> list:
    """Pure. [{key, title, bot, age_d, via, to: vincent|bot}]: a funnel-test ask (any age) goes to Vincent; any other ask older
    than 7 days goes back to its raiser. Never: a source request (Sourcing), the phone ask or a setup ask (merged into a card)."""
    out = []
    for x in items or []:
        if not isinstance(x, dict) or not x.get("key") or _src(x) or is_phone(x) or is_setup(x):
            continue
        age = float(x.get("age_h") or 0)
        to = "vincent" if is_funnel(x) else "bot" if age > old_h else None
        if to:
            out.append({"key": x["key"], "title": str(x.get("title") or ""), "bot": x.get("bot") or "a bot", "age_d": round(age / 24),
                        "via": x.get("answer_via") or "card", "to": to})
    return out


def route_old(s: dict, items: list, bot_of, move, dry: bool, now: datetime | None = None, errors: list | None = None) -> list:
    """Idempotent. Route-card specs for auto_triage.step_route_tasks (the existing send-back path) + move() for funnel asks.
    s = auto_triage state; s['elle_old'][ask key] logs each one once (who, when, to whom)."""
    now = now or datetime.now(timezone.utc)
    log = s.setdefault("elle_old", {}) if not dry else dict(s.get("elle_old") or {})
    routes = s.get("route_cards") or {}
    specs = []
    for x in old_asks(items):
        k, rk = x["key"], f"elle-old-{x['key']}"
        if k in log or rk in routes:
            continue
        rec = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "title": x["title"][:200], "age_d": x["age_d"]}
        if x["to"] == "vincent":
            if dry:
                continue
            try:
                move(x)
            except Exception as exc:  # noqa: BLE001  one bad card never stops the rest; tried again next hour
                if errors is not None:
                    errors.append(f"elle-old move {k}: {type(exc).__name__}: {str(exc)[:160]}")
                continue
            rec.update(to="Vincent", bot="ceo")
        else:
            bot = bot_of(x["bot"]) or "chief"
            specs.append({"owner": bot, "key": rk, "title": f"Elle's ask waited {x['age_d']} days: {x['title'][:140]}",
                          "details": (f"This ask has waited {x['age_d']} days on Elle's board without an answer, so it comes back to you "
                                      f"(rule: an Elle ask older than 7 days goes back to the bot that raised it; Vincent 2026-11-25). "
                                      f"Check it against today's facts, then do it yourself, rewrite it as one short decision with "
                                      f"options for Elle, or close card {k} if it no longer applies. While this card is open the ask is "
                                      f"off Elle's list; closing this card puts it back as it is.")})
            rec.update(to=x["bot"], bot=bot)
        if not dry:
            log[k] = rec
    return specs


def sent_back(key: str, routes: dict, cards: dict) -> bool:
    """Pure. True while the ask's elle-old route card is open (the ask is off Elle's list)."""
    cid = (routes or {}).get(f"elle-old-{key}")
    if not cid:
        return False
    return ((cards or {}).get(cid) or {}).get("status") not in ("done", "cancelled")


# ---------------------------------------------------------------- cards
_DAYS = re.compile(r"newest read (\d+) days? old", re.I)


def phone_card(doctor: list, asks: list) -> dict | None:
    """Pure. The phone's doctor items + the wireless-debugging ask as ONE card. Answers = that ask's own Inbox options."""
    docs = [d for d in doctor or [] if isinstance(d, dict) and d.get("owner") == "Elle" and not d.get("cleared")
            and (d.get("station") == "pvr" or PHONE.search(f"{d.get('label')} {d.get('fix')}"))]
    ask = next((a for a in asks or [] if isinstance(a, dict) and is_phone(a)), None)
    if not docs and not ask:
        return None
    days = max([int(m.group(1)) for d in docs for m in [_DAYS.search(str(d.get("label") or ""))] if m], default=None)
    n = len(docs) + (1 if ask else 0)
    fixes = []
    for d in sorted(docs, key=lambda d: -(d.get("level") or 0)):
        f = str(d.get("fix") or "").strip()
        if f and f not in fixes:
            fixes.append(f)
    say = (f"Newest read is {days} days old. " if days is not None else "The newest reads are not back. ") + \
        "Tests can't be judged without US viewers and profile visits." + (f" Fix: {'; '.join(fixes)}." if fixes else "")
    opts = []
    if ask:
        for i, o in enumerate(ask.get("options") or []):
            act = (o or {}).get("action")
            if act == "done":
                opts.append({"i": i, "label": "It's back on", "does": "you turned wireless debugging back on; the ask closes", "rec": True})
            elif act == "tomorrow":
                opts.append({"i": i, "label": "Tomorrow", "does": "the ask comes back tomorrow; reads stay missing", "rec": False})
    return _card(ask["key"] if ask else "elle:phone", f"Doctor · {n} alert{'s' if n != 1 else ''} merged into 1",
                 "The Insights phone stopped reading", say, [_f("Posted", done=True), _f("Read", held=True), _f("Judged")],
                 "the reads stay missing and the tests wait for them", tone="red",
                 tag=f"Urgent · {days} days" if days is not None else "Urgent", options=opts,
                 open_=None if opts else "publishing", open_label="Open phone", age_h=(ask or {}).get("age_h"),
                 kind="ask" if ask else "stuck")


def _why(why: str) -> str:
    w = str(why or "")
    out = []
    m = re.search(r"transcript match ([\d.]+) is under the ([\d.]+)", w)
    if m:
        out.append(f"her spoken words match the source {int(float(m.group(1)) * 100 + 0.5)}% (needs {int(float(m.group(2)) * 100 + 0.5)}%)")
    m = re.search(r"US fit (\d+) is under (\d+)", w)
    if m:
        out.append(f"US-fit read {m.group(1)} (needs {m.group(2)})")
    if re.search(r"pre-publish read of this Reel missing", w):
        out.append("no US-fit read of this Reel yet")
    if "R-SOURCE-VIDEO" in w:
        out.append("made without the source video, needs a remake")
    return "; ".join(out) or "the posting check holds it"


# rv1128 (Vincent Nov 28: new Reels never post): a hold whose only reason is "no Analyst pre-publish read" or "not from the media
# tool" is the Analyst's check still to come, not a failed Reel, so it is never a paid remake on Vincent's Money card. A remake is
# only a Reel that really failed a check: words under the transcript bar, a US-fit read under the bar, no source video, a stitch FAIL.
_REMAKE = re.compile(r"transcript match [\d.]+ is under|US fit \d+ is under|R-SOURCE-VIDEO|(?-i:\bFAIL\b)|stitch\S* fail", re.I)


def hold_kind(why: str) -> str:
    """Pure. "remake" (failed a check), "analyst" (waiting for the Analyst's check) or "other" (not a posting-check hold)."""
    w = str(why or "")
    if "R-POST-GATE" not in w and "R-SOURCE-VIDEO" not in w:
        return "other"
    return "remake" if _REMAKE.search(w) else "analyst"


def posting_section(held: list) -> dict | None:
    rows = [r for r in held or [] if isinstance(r, dict) and "R-POST-GATE" in str(r.get("why") or "")]
    if not rows:
        return None
    n = len(rows)
    card = _card("elle:posting", "Posting check", f"{n} Reel{'s' if n != 1 else ''} held by the posting check",
                 "They post only after the Analyst's new read passes, or once you fix or reject them in Review.",
                 [_f("Making", done=True), _f("Review", done=True), _f("Posting", held=True)],
                 "they stay held; nothing posts by itself", tag="Held", open_="review", open_label="Open Review")
    items = [{"label": f"{r.get('name') or 'A Reel'}" + (f" on {r['account']}" if r.get("account") else "") + f": {_why(r.get('why'))}",
              "done": False} for r in rows[:6]]
    if n > 6:
        items.append({"label": f"and {n - 6} more in Review", "done": False})
    return {"key": "posting", "title": "Posting decisions", "why": "posts the posting check holds", "pr": str(n), "dcards": [card],
            "items": items, "red": True}


def remake_card(held: list, in_review: dict) -> dict | None:
    """elle-1125b (Vincent Nov 25 "Yeah"): the Reels the posting check holds failed on how they were made; fixing one is a paid
    remake = Vincent's money call. ONE card for his Money decisions. in_review = {rv_id: Review tab} for the Reels in the Review
    snapshot: only those get the whole-card buttons (Review Fix = one remake, Reject = drop, POST /api/coo/v1/review). A Reel not in
    Review has no write that reaches it, so no button. Default: they stay held, nothing is spent.
    rv1128: only Reels that failed a check (hold_kind "remake"); Analyst-pending holds are the Analyst's, never listed here."""
    rows = [r for r in held or [] if isinstance(r, dict) and hold_kind(r.get("why")) == "remake"]
    if not rows:
        return None
    reels = []
    for r in rows:
        rv = str(r.get("rv_id") or "")
        ec = re.sub(r"-RV\d+$", "", rv)
        m = re.search(r"-RV(\d+)$", rv)
        tab = (in_review or {}).get(rv)
        label = (r.get("name") or "A Reel") + (f" · version {m.group(1)}" if m and int(m.group(1)) > 1 else "")
        reels.append({"ec_id": ec, "label": label, "why": _why(r.get("why")) + ("" if tab else " · not in Review, no button reaches it"),
                      "path": {"tab": tab, "rv": rv, "ec": ec} if tab else None})
    sv = sum(1 for r in rows if "R-SOURCE-VIDEO" in str(r.get("why") or ""))
    n, k = len(reels), sum(1 for r in reels if r["path"])
    say = (f"Root cause: {sv} were made without their source video; the Producer must send the source video with every render. "
           if sv else "They failed the posting check on how they were made. ") + "A remake is one paid render each."
    bulk = [{"action": "fix", "label": f"Remake the {k} in Review", "rec": False,
             "does": "one paid render each, through Review's Fix: the Producer remakes it and it comes back to Review"},
            {"action": "reject", "label": f"Drop the {k} in Review", "rec": False, "does": "they never post; nothing is spent"}] if k else []
    c = _card("money:remake", "Posting check", f"{n} Reel{'s' if n != 1 else ''} need{'s' if n == 1 else ''} a remake", say,
              [_f("Making", held=True), _f("Review"), _f("Posting")], "they stay held; nothing is spent", tag="")
    c.update(strip=False, rtitle=True, reels=reels, bulk=bulk, tone="", words=False)
    return c


def supply_section(inputs: dict | None) -> dict | None:
    inp = inputs or {}
    st, ca = inp.get("stories_needed"), inp.get("carousels_needed")
    if not st and not ca:
        return None
    rows = [f"{r.get('need')} {r.get('label')}" for r in inp.get("story_rows") or [] if isinstance(r, dict) and (r.get("need") or 0) > 0]
    say = " · ".join(x for x in (f"Stories for 14 days: {st} short" + (f" ({', '.join(rows)})" if rows else "") if st else "",
                                 f"Carousel sources: {ca} short" if ca else "") if x)
    card = _card("elle:supply", "Supply", "Stories and carousel sources are short", say,
                 [_f("Supply", held=True), _f("Making"), _f("Posting")], "the bots make only from what is there; the gap stays",
                 tag="Today", open_="sourcing", open_label="Open Sourcing")
    return {"key": "supplyd", "title": "Supply decisions", "why": "you source and pick these", "pr": f"{(st or 0) + (ca or 0)} short",
            "dcards": [card], "red": True}


def _handle(label: str) -> str:
    m = re.match(r"^\s*IG\d+\s+@?([A-Za-z0-9_.]+)", str(label or ""))
    return f"@{m.group(1)}" if m else str(label or "")


def account_section(demand: list, setups: list) -> dict | None:
    cards = []
    for m in demand or []:
        p = (m or {}).get("pace")
        if not p:
            continue
        left = p.get("today_left") or 0
        title = f"Start {left} account{'s' if left != 1 else ''} today" if left else "Today's accounts are started"
        # accounts1-1203: the one demand line (Make N, the math, pass rate + sample, cap); the test length replaces the warm-up guess
        lead = f"a qualification test takes {p['lead_days']} days" + (" (GUESS)" if p.get("lead_source") == "guess" else "")
        detail = (f"{m['line']} · last start {datetime.fromisoformat(p['last_start']).strftime('%b %-d')}: {lead}" if m.get("line") else
                  f"Goal: {p['goal']} qualified by {p['label']} · {m.get('qualified')} qualified, {m.get('on_way')} on the way · "
                  f"{p.get('rate_pct')}% pass · last start {datetime.fromisoformat(p['last_start']).strftime('%b %-d')}: {lead}")
        cards.append(_card(f"elle:pace:{m.get('model') or ''}", "Accounts", title, p["line"].split(" · ", 1)[-1],
                           [_f("Start", held=True), _f("Setup"), _f("Warm-up"), _f("Qualified")],
                           "the rest spreads over the days left, more each day", tag=f"{p['days_left']} days left",
                           open_="accounts", open_label="Start accounts", detail=detail))
    for a in setups or []:
        left = ((a.get("checklist") or {}).get("left")) or []
        if not left:
            continue
        h = _handle(a.get("label"))
        cards.append(_card(f"elle:setup:{a.get('id')}", "Accounts", f"{h} setup · {len(left)} step{'s' if len(left) != 1 else ''} left",
                           f"Next: {left[0]}", [_f("Made", done=True), _f("Setup", held=True), _f("Profile"), _f("Warm-up")],
                           "it stays in Setup and can't warm up", tag=f"{a['day']} days" if a.get("day") is not None else "Setup",
                           open_="accounts", open_label="Checklist"))
    if not cards:
        return None
    return {"key": "accountsd", "title": "Account decisions", "why": "start new accounts on pace; finish setups", "pr": str(len(cards)),
            "dcards": cards, "red": True}


def cleared_section(cleared: list, asks: list, doctor: list) -> dict | None:
    items = [{"label": (f"Moved to Vincent: {_safe(c.get('title'))}" if c.get("to") == "Vincent"
                        else f"Sent back to {c.get('to') or 'the bot that asked'}: {_safe(c.get('title'))}"), "done": True}
             for c in cleared or []]
    nd = sum(1 for d in doctor or [] if isinstance(d, dict) and d.get("owner") == "Elle" and not d.get("cleared") and d.get("station") == "pvr")
    ph = [a for a in asks or [] if is_phone(a)]
    if nd or ph:
        items.append({"label": "Merged above: " + " + ".join(x for x in (f"{nd} phone alert{'s' if nd != 1 else ''}" if nd else "",
                                                                       "the wireless debugging ask" if ph else "") if x), "done": True})
    st = [a for a in asks or [] if is_setup(a)]
    if st:
        items.append({"label": f"Merged above: {len(st)} setup ask{'s' if len(st) != 1 else ''} (on its setup card)", "done": True})
    if not items:
        return None
    n = len(cleared or [])
    return {"key": "cleared", "title": "Cleared today", "why": "old asks went back to the bot that asked; funnel tests are Vincent's",
            "pr": f"{n} old ask{'s' if n != 1 else ''}", "items": items, "red": False, "fold": True}


def sections(doctor, asks, held, inputs, demand, setups, cleared, now=None) -> list:
    """Pure. Elle's decision sections, in order; a section with nothing in it is left out."""
    ph = phone_card(doctor, asks)
    fix = {"key": "fix", "title": "Fix requests", "why": "what is stuck on you, merged into one card each",
           "pr": "1" if ph else "0", "dcards": [ph], "red": True} if ph else None
    # elle-1125b: posting-check holds are a paid remake = Vincent's Money card (remake_card); Elle keeps no posting card
    return [s for s in (fix, supply_section(inputs), account_section(demand, setups),
                        cleared_section(cleared, asks, doctor)) if s]


# ---------------------------------------------------------------- I/O
def _j(name: str, default=None):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def cleared_today(now: datetime | None = None) -> list:
    day = (now or datetime.now(timezone.utc)).astimezone(ICT).date().isoformat()
    out = []
    for k, r in ((_j("auto_triage.json", {}) or {}).get("elle_old") or {}).items():
        try:
            at = datetime.fromisoformat(str(r.get("at")).replace("Z", "+00:00")).astimezone(ICT).date().isoformat()
        except ValueError:
            continue
        if at == day:
            out.append(dict(r, key=k))
    return sorted(out, key=lambda r: r.get("at") or "")


def held_label(ec: str, stage: str | None, nm: dict, card: dict | None = None) -> str:
    """Pure. A held Reel's plain name. Old draft Reels have no Reel number: name them by their test's stage
    (fix-1125, Vincent "Isnt that in review": main-posting Reels were called first-test Reels).
    rv1128: when the card is known, a draft Reel is named by its test's cluster and its source Reel, never "An old ... Reel"."""
    import plain_names as PN
    if re.search(r"-EC\d+$", str(ec or "")):
        return PN.reel_name(ec, nm)
    if card:
        w = card.get("workspace") or {}
        src = re.search(r"/(?:reel|p)/([\w-]+)", str(w.get("source_url") or card.get("source_url") or ""))
        cl = str(card.get("strategy_cluster") or "")
        cname = (nm or {}).get(cl) or ""
        kind = "first-test" if stage in ("stage_a", "usr_repair", "pvr_repair") else "main-posting"
        if src or cname:
            return ((f"{cname} copy" if cname else f"A {kind} copy") + (f" of source Reel {src.group(1)}" if src else "")
                    + (f" · {kind}" if cname else ""))
    return "An old first-test Reel" if stage in ("stage_a", "usr_repair", "pvr_repair") else "An old main-posting Reel"


def drop_rejected(rows: list, rejected: set) -> list:
    """Pure. A Reel dropped in Review never posts: it is not a remake decision any more."""
    return [r for r in rows or [] if str(r.get("rv_id") or "") not in (rejected or set())]


def held_posts() -> list:
    last = (_j("autopost.json", {}) or {}).get("last") or {}
    rows = [dict(w) for w in last.get("waiting") or [] if isinstance(w, dict) and "R-POST-GATE" in str(w.get("why") or "")]
    try:
        import plain_names as PN
        import state as S
        nm = PN.names()
        cards = {}
        if any(not re.search(r"-EC\d+-RV\d+$", str(r.get("rv_id") or "")) for r in rows):   # rv1128: draft Reels named from their card
            try:
                import reel_workspace as RW
                cards = {c.get("id"): c for c in RW._read()["cards"] if isinstance(c, dict)}
            except Exception:  # noqa: BLE001  no cards = the old names
                cards = {}
        for r in rows:
            ec = r.get("ec_id") or re.sub(r"-RV\d+$", "", str(r.get("rv_id") or ""))
            camp = S.get_campaign(r.get("test_id")) or {}
            r["name"] = held_label(ec, camp.get("ofm_stage") or camp.get("stage"), nm, card=cards.get(ec))
            pid = camp.get("profile_id")
            r["account"] = PN.plain(str(pid), nm) if pid else None
            if r["account"] == str(pid):
                r["account"] = None
    except Exception:  # noqa: BLE001  the reasons still show
        pass
    try:   # fix-1125: a Reel rejected in Review stays out even before autopost's next run
        st = (_j("review_queue.json", {}) or {}).get("items") or {}
        rows = drop_rejected(rows, {k for k, v in st.items() if isinstance(v, dict) and v.get("state") == "rejected"})
    except Exception:  # noqa: BLE001
        pass
    return rows


def vincent_remake() -> dict | None:
    """Vincent's "N Reels need a remake" card from autopost's holds + which of them sit in the Review snapshot (their write path)."""
    held = held_posts()
    inr = {}
    try:
        import review_cache as RC
        for r in held:
            rv = str(r.get("rv_id") or "")
            hit = RC.find_reel(rv, re.sub(r"-RV\d+$", "", rv))
            if hit and hit.get("tab") in ("stage_a", "production") and ((hit.get("review") or {}).get("state") not in ("rejected",)):
                inr[rv] = hit["tab"]
    except Exception:  # noqa: BLE001  no snapshot = no buttons (never a button with nothing behind it)
        inr = {}
    return remake_card(held, inr)


def asks() -> list:
    try:
        import inbox as IB
        return ((IB.get("coo", wait_s=8) or {}).get("payload") or {}).get("items") or []
    except Exception:  # noqa: BLE001
        return []


def build(v: dict | None) -> list:
    """Elle's decision sections from the COO view v (coo_hud.api_get) + the records above."""
    v = v or {}
    import coo_hud as C
    import account_demand as AD
    doctor = (_j("game_stats.json", {}) or {}).get("doctor") or []
    dm = ((AD.load().get("snapshot") or {}).get("models")) or []
    return sections(doctor, asks(), held_posts(), v.get("inputs"), dm, C._setups(v), cleared_today())
