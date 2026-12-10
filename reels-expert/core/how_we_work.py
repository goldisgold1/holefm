"""How we work: the study hub for Vincent and Elle (Vincent 2026-11-06: "port the artifact of my systems and all the flow chart into
hole.fm and it link to the agent rule book and playbook so me and the team can study it religiously, i want it to only show the
latest systems" / "these act as a place for me and elle to study so we integrate these system into our blood").

One source each, current state only:
  systems + flowcharts  state/system_cards.json   (text edited only via `card-set` / `chart-set` with Vincent's words; logged)
  rules                 state/rules_of_record.json (core/rules_of_record.py, versioned, Monday window)
  playbooks             state/playbooks/*.md       (the bots read the same files: synced to HoleBot Shared/playbooks via holefm-sync)
  live status           state/system_tracker.json  (each card shows its tracker boxes)
Derived every 15 min (reels-how.timer) into state/how_we_work.json: cross-links, the weekly 'What changed' digest (since the last
Monday 06:00 ICT window), the weekly 5-question check, the glossary. Per-person read ticks and check scores: state/study_reads.json.
Lane 0 "How we run it" (Vincent 2026-11-07 "add this into the study rn": the productivity system) also reads live from
state/week_scorecard.json (inputs + service levels), state/day_plans.json (today's blocks) and study_reads.json (read + check).
CLI: python -m core.how_we_work build | card-set ID FIELD --value V [--json] --words "..." --reason "..." | chart-set ID --file F --words ...
     | card-add --file cards.json | lane-add ID --value LABEL [--first] | chart-add ID --value LABEL --file SRC [--name N] [--first]
     | terms-set --file terms.json      (every add / change needs --words "<Vincent's words>" --reason "..."; logged in What changed)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
CARDS = STATE / "system_cards.json"
OUT = STATE / "how_we_work.json"
READS = STATE / "study_reads.json"
# Vincent 2026-11-07: "make this tickable instead of auto like this": {person: {card_id: iso}}, ticked by hand on the hub.
STUDY_TICKS = STATE / "study_ticks.json"
PLAYBOOKS = STATE / "playbooks"
ICT = ZoneInfo("Asia/Bangkok")
PEOPLE = ("Vincent", "Elle")
RANK = {"red": 0, "yellow": 1, "grey": 2, "green": 3}
# tracker boxes added after the canvas map: matched by title
BOX_TITLES = {"spare accounts": "8.4", "weekly volume": "5.1", "outside services": "9.4", "qualification bank": "4.7",
              "instagram buyers": "7.3", "diminishing returns": "10.3", "funnel math": "7.1", "account checks": "8.3",
              "pixel fallback": "6.2", "source need": "4.1"}
BOT_NAMES = {"chief_of_staff": "Chief of Staff", "strategist": "Strategist", "analyst": "Analyst", "producer": "Producer",
             "publisher": "Publisher", "story_maker": "Story Maker", "image_producer": "Image Producer",
             "carousel_maker": "Carousel Maker", "growth": "Growth", "rosie": "Rosie", "coder": "Coder", "finances": "Finances"}
GLOSSARY = [
 ("EC", "Episode concept: one source Reel's story we copy. A cluster holds many ECs; Production cycles through them."),
 ("RV", "Reel version: one finished Reel made from an EC (an EC can have several RVs)."),
 ("Cluster", "A story type that works for one desire (e.g. C2 'Familiar stranger or neighbor'). We test clusters, then scale the winners."),
 ("USR", "US share of reach: the % of a Reel's viewers in the US. The bar is 30%."),
 ("USR package", "The only things we change when copying: outfit, background and presentation. Story, words, music and CTA stay the source's."),
 ("PVR", "Profile-visit rate: profile visits / reach. 2.5%+ in Production means the Position works."),
 ("ICP", "Ideal customer profile: the market's core desire (ICP-01 is locked)."),
 ("POS", "Position: what she is remembered as. POS-01 is active; a Stage A pass counts toward it only after Production holds it."),
 ("Brand Core", "BC-01, locked Nov 6: who Scarlett is, how she talks, dresses and behaves, and the always / never rules."),
 ("Qualification", "A new account's first 6 Reels (3 ideas x 2) from the zero-credit bank; US share 30%+ at 48 h qualifies it."),
 ("Stage A", "A new vertical's 6-Reel test, run beside main posting on her accounts, read 48 h after the last Reel. Pass = each Reel 1.5x her normal views, 2 strong + 1 qualified, 3,000 combined reach, US 30%+."),
 ("Production", "A passing cluster at volume: 14 Reels a week per account, cycling its ECs, 30% winner remixes. No versions."),
 ("Stage B", "The same as Production here: volume on a proven cluster plus funnel work."),
 ("Fix size", "How a US-share miss is repaired: one look part (24-29.9%), the full package (12-24%), or close the cluster (<12%)."),
 ("Exploration slot", "1 in every 10 Stage A picks tests an untested desire, so the next winner is found before the current one fades."),
 ("Account roles", "None: every account runs main posting and Stage A side by side (no tester or money accounts, R-TESTER)."),
 ("Spare account", "A ready account (setup complete, no test) that replaces a failed test account at once. Target: 2."),
 ("Source / handle", "A source Reel is the real creator Reel we copy; a handle is a creator account we scrape for them. New creators are added only by Vincent."),
 ("Bridge link", "The link in the bio and the Story sticker. It opens our bridge page."),
 ("Bridge card", "The card on the bridge page that carries the account's own Stacked link."),
 ("Stacked", "The membership platform where fans subscribe and pay. Each account has its own tracked link."),
 ("NET", "Money after fees from Stacked, by calendar month in ICT. The only money number."),
 ("Autopost", "The server job (every 15 min) that subtitles and schedules passing Reels: 2 a day per test."),
 ("Wake", "A ping that starts a bot on a specific job (an event or a charted schedule). Bots never poll."),
 ("COS", "Chief of Staff: the bot that runs the team, plans the week and asks Vincent only with a default."),
 ("Default", "What happens if Vincent doesn't answer a question by its date. Holds, caps, money and signed rules default to 'keep as is'."),
 ("R-...", "A rule id in the rule book (e.g. R-POST-GATE). Rules change only in the Monday 06:00 ICT window."),
 ("Release window", "Monday 06:00-09:00 ICT: the only time rule changes apply, and only to tests that start after it."),
 ("Pixel", "The phone that reads Instagram's own numbers (US share, profile visits, account status). When silent, Elle sends screenshots."),
 ("Tracker", "The System Tracker: every box green / yellow / red / grey, with root causes and who fixes them."),
 ("Gate", "A pass mark a Reel, test or step must meet before the next step (e.g. first frame 75, US fit 70)."),
 ("Capacity lever", "The monthly scale choice: more views per Reel, more accounts, or a second model."),
]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(p: Path, obj) -> None:
    fd, tmp = tempfile.mkstemp(prefix="." + p.name + ".", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def _ts(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def week_start(now: datetime) -> datetime:
    loc = now.astimezone(ICT)
    d = loc.replace(hour=6, minute=0, second=0, microsecond=0) - timedelta(days=loc.weekday())
    if d > loc:
        d -= timedelta(days=7)
    return d.astimezone(timezone.utc)


def week_key(now: datetime) -> str:
    return week_start(now).astimezone(ICT).strftime("%G-W%V")


def _tracker() -> dict:
    t = _load(STATE / "system_tracker.json", {}) or {}
    out = {}
    for key in ("nodes", "boxes"):   # canvas nodes + the checks added later (boxes keyed by id)
        rows = t.get(key) or {}
        rows = [dict(v, id=v.get("id") or k) for k, v in rows.items() if isinstance(v, dict)] if isinstance(rows, dict) else rows
        for n in rows:
            if isinstance(n, dict) and n.get("id") and n["id"] not in out:
                out[n["id"]] = {"id": n["id"], "title": str(n.get("title") or n.get("label") or n["id"]),
                                "status": n.get("status") or n.get("color") or "grey"}
    return out


def _run_live(now: datetime) -> dict:
    """Live rows for lane 0 (How we run it), keyed by card id. A stale input is grey, never green (R-TRACKER)."""
    out = {}
    ws = _load(STATE / "week_scorecard.json", {}) or {}
    at = _ts(ws.get("at"))
    stale = not at or (now - at).total_seconds() > 2 * 3600
    st = (lambda s: "grey" if stale else (s or "grey"))
    sc = ws.get("scorecard") or []
    svc = (ws.get("service") or {}).get("rows") or []
    if sc or svc:
        rows = [{"id": "sc:" + str(r.get("key")), "status": st(r.get("status")),
                 "title": f"{r.get('label')}: {r.get('value_label')} · target {r.get('target')} · {r.get('owner')}"} for r in sc]
        rows += [{"id": f"svc:{i}", "status": st(s.get("status")),
                  "title": f"{s.get('label')}: {str(s['pct']) + '%' if s.get('pct') is not None else 'nothing due'} · target {s.get('target')} · {s.get('owner')}"}
                 for i, s in enumerate(svc)]
        out["0.6"] = rows
        sm = ws.get("summary") or {}
        wst = "red" if sm.get("red") else "yellow" if sm.get("yellow") else "green" if sm.get("green") else "grey"
        out.setdefault("0.4", []).append({"id": "week:inputs", "status": st(wst),
                                          "title": f"Week {(ws.get('week') or {}).get('label') or ''} inputs: {sm.get('red', 0)} red · "
                                                   f"{sm.get('yellow', 0)} yellow · {sm.get('green', 0)} green"})
    reads = (_load(READS, {}) or {}).get(week_key(now)) or {}
    done = [p for p in PEOPLE if (reads.get(p) or {}).get("read_at")]
    parts = []
    for p in PEOPLE:
        r = reads.get(p) or {}
        q = r.get("quiz") or {}
        parts.append(f"{p} {'read' if r.get('read_at') else 'not read'}" + (f", check {q.get('score')}/{q.get('of')}" if q else ""))
    out.setdefault("0.4", []).append({"id": "week:study", "status": "green" if len(done) == len(PEOPLE) else "yellow",
                                      "title": "What changed + check: " + " · ".join(parts)})
    loc = now.astimezone(ICT)
    days = (_load(STATE / "day_plans.json", {}) or {}).get("days") or {}
    today, yday = loc.date().isoformat(), (loc - timedelta(days=1)).date().isoformat()
    early = (loc.hour, loc.minute) < (6, 45)   # the plan is built at 06:30 ICT
    day = today if days.get(today) else (yday if early and days.get(yday) else today)
    plans = days.get(day) or {}
    for p in PEOPLE:
        blocks = [b for b in plans.get(p) or [] if isinstance(b, dict)]
        mins = sum(int(b.get("minutes") or 0) for b in blocks)
        if blocks:
            row = {"status": "green", "title": f"{p}'s plan for {day}: {len(blocks)} blocks · {mins} min"}
        elif early:
            row = {"status": "grey", "title": f"{p}: today's plan is built at 06:30 ICT"}
        else:
            row = {"status": "red", "title": f"{p}: no plan for {day}"}
        out.setdefault("0.3", []).append(dict(row, id=f"day:{p}"))
    return out


def _playbooks() -> list:
    out = []
    for bid, name in BOT_NAMES.items():
        p = PLAYBOOKS / f"{bid}.md"
        if p.exists():
            md = p.read_text(encoding="utf-8")
            out.append({"id": bid, "name": name, "md": md, "rules": sorted(set(re.findall(r"\bR-[A-Z][A-Z0-9-]*[A-Z0-9]\b", md)))})
    readme = PLAYBOOKS / "README.md"
    return out, (readme.read_text(encoding="utf-8") if readme.exists() else "")


def _quiz(wk: str, rules: list, changed_ids: list) -> list:
    pool = [r for r in rules if r["id"] in changed_ids] or rules
    rng = random.Random(int(hashlib.sha256(wk.encode()).hexdigest()[:12], 16))
    pick = rng.sample(pool, min(5, len(pool)))
    if len(pick) < 5:
        pick += rng.sample([r for r in rules if r not in pick], 5 - len(pick))

    def gist(r):
        s = re.split(r"(?<=[.;])\s", r["text"], maxsplit=1)[0]
        return s if len(s) <= 170 else s[:167].rsplit(" ", 1)[0] + "…"
    qs = []
    for r in pick:
        others = [x for x in rules if x["id"] != r["id"] and x.get("area") != r.get("area")] or [x for x in rules if x["id"] != r["id"]]
        opts = [gist(r)] + [gist(x) for x in rng.sample(others, 3)]
        order = list(range(4))
        rng.shuffle(order)
        qs.append({"rule": r["id"], "q": f"Which one is {r['id']} ({r.get('area', '')})?", "options": [opts[i] for i in order],
                   "answer": order.index(0)})
    return qs


TRACKS = STATE / "study_tracks.json"


def _tracks(cards: list, now: datetime) -> dict:
    """[PC Claude 2026-11-07] Vincent: "you need to divide what the CEO and COO need to learn as well , cause CEO need to learn how to
    run the company and the coo need to learn what she need to learn". Ordered cards per role (state/study_tracks.json) with each
    person's study history from the day planner (state/day_plans.json "study": a card counts as studied once its daily study block
    was planned on an earlier day; today's block = "today"; the first card not reached yet = next)."""
    t = _load(TRACKS, {}) or {}
    plans = _load(STATE / "day_plans.json", {}) or {}
    today = now.astimezone(ICT).date().isoformat()
    by = {c["id"]: c for c in cards if isinstance(c, dict) and c.get("id")}
    out = {}
    for role in ("CEO", "COO"):
        tr = t.get(role)
        if not isinstance(tr, dict):
            continue
        person = tr.get("person")
        hist = set(((_load(STUDY_TICKS, {}) or {}).get(person) or {}).keys())   # ticked by hand only (was: planned before)
        todays = {str(b.get("subject") or "")[6:] for b in (((plans.get("days") or {}).get(today) or {}).get(person) or [])
                  if isinstance(b, dict) and str(b.get("subject") or "").startswith("study:")}
        rows = []
        for cid in tr.get("cards") or []:
            c = by.get(str(cid))
            if not c:
                continue
            state = "studied" if c["id"] in hist else "today" if c["id"] in todays else "todo"
            rows.append({"n": len(rows) + 1, "id": c["id"], "name": c.get("name"), "lane": c.get("lane"),
                         "why": ((tr.get("why") or {}).get(c["id"]) or c.get("intention") or ""), "state": state})
        nxt = next((r["id"] for r in rows if r["state"] == "today"), None) or next((r["id"] for r in rows if r["state"] == "todo"), None)
        out[role] = {"role": role, "person": person, "title": tr.get("title") or role, "lead": tr.get("lead") or "", "cards": rows,
                     "studied": sum(1 for r in rows if r["state"] == "studied"), "of": len(rows), "next": nxt}
    return out



STUDY_MEDIA = STATE / "study_media"


def _where_ok(href: str) -> bool:
    """Study media where-links: a dashboard hash, an https page, or tab:<name> for dashboard tabs with no hash route."""
    return href.startswith(("#", "https://")) or re.fullmatch(r"tab:[a-z0-9_-]{1,40}", href) is not None

def _study_media() -> dict:
    """[PC Claude 2026-11-07] Vincent: "fill in embeds and screenshots ... so when we study we understand". One file per lane,
    state/study_media/<lane>.json = {card_id: {shots, example, where, steps}}. Sanitized here; a broken file is skipped, never fatal."""
    out = {}
    try:
        files = sorted(STUDY_MEDIA.glob("*.json"))
    except OSError:
        return out
    for f in files:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue
        for cid, m in d.items():
            if not isinstance(m, dict):
                continue
            shots = []
            for sh in (m.get("shots") or [])[:6]:
                if not isinstance(sh, dict) or not str(sh.get("src") or "").startswith("/assets/hole/study/"):
                    continue
                try:
                    w, h = int(sh.get("w") or 0), int(sh.get("h") or 0)
                except (TypeError, ValueError):
                    w, h = 0, 0
                shots.append({"src": str(sh["src"])[:200], "w": w, "h": h, "alt": str(sh.get("alt") or "")[:300],
                              "caption": str(sh.get("caption") or "")[:300]})
            where = [{"label": str(x.get("label") or "")[:80], "href": str(x.get("href") or "")[:300]}
                     for x in (m.get("where") or [])[:4]
                     if isinstance(x, dict) and _where_ok(str(x.get("href") or "")) and x.get("label")]
            steps = [str(x)[:300] for x in (m.get("steps") or [])[:8] if str(x or "").strip()]
            ex = str(m.get("example") or "")[:1500]
            if shots or ex or where or steps:
                out[str(cid)] = {"shots": shots, "example": ex, "where": where, "steps": steps}
    return out

def build(now: datetime | None = None) -> dict:
    now = now or _now()
    data = _load(CARDS, {}) or {}
    rot = _load(STATE / "rules_of_record.json", {}) or {}
    rules = [{"id": r["id"], "area": r.get("area"), "text": r.get("text"), "source": r.get("source"), "value": r.get("value")}
             for r in rot.get("rules") or []]
    tr = _tracker()
    pbs, readme = _playbooks()
    cards = data.get("cards") or []
    title_map = {}
    for nid, n in tr.items():
        for key, cid in BOX_TITLES.items():
            if key in n["title"].lower():
                title_map.setdefault(cid, []).append(nid)
    extra = _run_live(now)
    for c in cards:
        ids = list(dict.fromkeys((c.get("tracker") or []) + title_map.get(c["id"], [])))
        boxes = [tr[i] for i in ids if i in tr] + extra.get(c["id"], [])
        c["live"] = boxes
        c["status"] = min((b["status"] for b in boxes), key=lambda s: RANK.get(s, 2)) if boxes else "none"
    media = _study_media()
    for c in cards:
        if c["id"] in media:
            c["media"] = media[c["id"]]
    used_cards, used_bots = {}, {}
    for c in cards:
        for rid in c.get("rules") or []:
            used_cards.setdefault(rid, []).append(c["id"])
    for b in pbs:
        for rid in b["rules"]:
            used_bots.setdefault(rid, []).append(b["id"])
        b["cards"] = [c["id"] for c in cards if b["id"] in (c.get("bots") or [])]
    for r in rules:
        r["cards"] = used_cards.get(r["id"], [])
        r["bots"] = used_bots.get(r["id"], [])
    ws = week_start(now)
    wk = week_key(now)
    changes = []
    for h in rot.get("history") or []:
        at = _ts(h.get("effective"))
        if at and at >= ws:
            for line in h.get("changes") or []:
                m = re.match(r"(R-[A-Z0-9-]+)", line)
                changes.append({"at": h["effective"], "kind": "rule", "id": m.group(1) if m else None, "version": h.get("version"),
                                "text": line, "words": (h.get("words") or "")[:300]})
    for e in data.get("log") or []:
        at = _ts(e.get("at"))
        if at and at >= ws:
            changes.append({"at": e["at"], "kind": e.get("kind") or "system", "id": e.get("card"), "text": e.get("change"),
                            "words": (e.get("words") or "")[:300]})
    gl = {a: b for a, b in GLOSSARY}
    order = [a for a, _ in GLOSSARY]
    for t in data.get("glossary") or []:   # terms added with Vincent's words (terms-set); same term overrides the built-in text
        if isinstance(t, dict) and t.get("term") and t.get("plain"):
            if t["term"] not in gl:
                order.append(t["term"])
            gl[t["term"]] = t["plain"]
    changes.sort(key=lambda x: x["at"], reverse=True)
    changed_ids = [c["id"] for c in changes if c["kind"] == "rule" and c.get("id")]
    quiz = _quiz(wk, rules, changed_ids) if rules else []
    bundle = {"built_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "built_ict": now.astimezone(ICT).strftime("%a %b %-d %H:%M ICT"),
              "rules_version": rot.get("version"), "rules_effective": rot.get("effective"), "release_window": rot.get("window"),
              "lanes": data.get("lanes") or [], "cards": cards, "charts": data.get("charts") or [], "rules": rules,
              "superseded": rot.get("superseded") or [], "playbooks": pbs, "operating_map": readme, "glossary": [{"term": a, "plain": gl[a]} for a in order],
              "tracks": _tracks(cards, now),
              "week": {"key": wk, "start": ws.strftime("%Y-%m-%dT%H:%M:%SZ"), "start_ict": ws.astimezone(ICT).strftime("%a %b %-d %H:%M ICT"),
                       "changes": changes, "quiz": [{k: v for k, v in q.items() if k != "answer"} for q in quiz]},
              "_answers": [q["answer"] for q in quiz]}
    _save(OUT, bundle)
    return bundle


def cached(max_age_s: int = 900) -> dict:
    b = _load(OUT, None)
    if not b or (_now() - (_ts(b.get("built_at")) or _now() - timedelta(days=1))).total_seconds() > max_age_s:
        b = build()
    return b


def for_person(person: str | None) -> dict:
    b = dict(cached())
    answers = b.pop("_answers", [])
    reads = _load(READS, {}) or {}
    wk = b["week"]["key"]
    w = (reads.get(wk) or {})
    b["reads"] = {p: (w.get(p) or {}).get("read_at") for p in PEOPLE}
    b["scores"] = {p: (w.get(p) or {}).get("quiz") for p in PEOPLE}
    b["me"] = person
    try:   # ticks show at once: the tracks are re-read live (3 small files), not from the 10-min build
        b["tracks"] = _tracks((_load(CARDS, {}) or {}).get("cards") or [], _now())
    except Exception:  # noqa: BLE001
        pass
    if person and (w.get(person) or {}).get("quiz"):
        b["my_answers"] = {"answers": w[person]["quiz"].get("answers"), "correct": answers}
    return b


def study_tick(person: str, card: str, done: bool) -> dict:
    """The signed-in Vincent / Elle ticks (or unticks) a card of their own track as studied."""
    if person not in PEOPLE:
        raise ValueError("only Vincent and Elle tick their study cards")
    tr = _load(TRACKS, {}) or {}
    mine = next((t.get("cards") or [] for t in tr.values() if isinstance(t, dict) and t.get("person") == person), [])
    card = str(card or "").strip()
    if card not in mine:
        raise ValueError("that card is not on your track")
    ticks = _load(STUDY_TICKS, {}) or {}
    me = ticks.setdefault(person, {})
    if done:
        me[card] = _now().strftime("%Y-%m-%dT%H:%M:%SZ")
    else:
        me.pop(card, None)
    _save(STUDY_TICKS, ticks)
    return {"ok": True, "person": person, "card": card, "done": bool(done)}


def mark_read(person: str) -> dict:
    if person not in PEOPLE:
        raise ValueError("only Vincent and Elle tick 'read'")
    b = cached()
    reads = _load(READS, {}) or {}
    reads.setdefault(b["week"]["key"], {}).setdefault(person, {})["read_at"] = _now().strftime("%Y-%m-%dT%H:%M:%SZ")
    _save(READS, reads)
    return {"ok": True, "week": b["week"]["key"], "person": person}


def submit_quiz(person: str, answers: list) -> dict:
    if person not in PEOPLE:
        raise ValueError("only Vincent and Elle take the weekly check")
    b = cached()
    key = b.get("_answers") or []
    ans = [int(a) if str(a).lstrip("-").isdigit() else -1 for a in (answers or [])][:len(key)]
    score = sum(1 for a, k in zip(ans, key) if a == k)
    reads = _load(READS, {}) or {}
    reads.setdefault(b["week"]["key"], {}).setdefault(person, {})["quiz"] = {"score": score, "of": len(key), "answers": ans,
                                                                            "at": _now().strftime("%Y-%m-%dT%H:%M:%SZ")}
    _save(READS, reads)
    return {"ok": True, "score": score, "of": len(key), "correct": key}


def card_set(card_id: str, field: str, value, words: str, reason: str, by: str = "COS") -> dict:
    if len(str(words or "").strip()) < 3 or len(str(reason or "").strip()) < 3:
        raise ValueError("Vincent's own words and a reason are required")
    if field not in ("name", "owners", "intention", "now", "inputs", "process", "outputs", "feedback", "environment", "constants",
                     "why", "rules", "bots", "tracker"):
        raise ValueError("unknown field")
    data = _load(CARDS, {}) or {}
    c = next((x for x in data.get("cards") or [] if x["id"] == card_id), None)
    if not c:
        raise ValueError(f"no system card {card_id}")
    before = c.get(field)
    c[field] = value
    data.setdefault("log", []).append({"at": _now().strftime("%Y-%m-%dT%H:%M:%SZ"), "card": card_id, "field": field, "by": by,
                                       "words": words, "reason": reason, "change": f"{card_id} {field} changed",
                                       "before": before if len(json.dumps(before, ensure_ascii=False)) < 2000 else "(long)"})
    data["updated"] = _now().strftime("%Y-%m-%dT%H:%M:%SZ")
    _save(CARDS, data)
    build()
    return {"ok": True, "card": card_id, "field": field}


def chart_set(chart_id: str, src: str, words: str, reason: str, by: str = "COS") -> dict:
    if len(str(words or "").strip()) < 3 or len(str(reason or "").strip()) < 3:
        raise ValueError("Vincent's own words and a reason are required")
    data = _load(CARDS, {}) or {}
    ch = next((x for x in data.get("charts") or [] if x["id"] == chart_id), None)
    if not ch:
        raise ValueError(f"no chart {chart_id}")
    ch["src"] = src
    data.setdefault("log", []).append({"at": _now().strftime("%Y-%m-%dT%H:%M:%SZ"), "card": chart_id, "field": "chart", "by": by,
                                       "words": words, "reason": reason, "change": f"flowchart {chart_id} changed"})
    _save(CARDS, data)
    build()
    return {"ok": True, "chart": chart_id}


CARD_FIELDS = ("id", "lane", "name", "owners", "intention", "now", "inputs", "process", "outputs", "feedback", "environment",
               "constants", "why", "rules", "bots", "tracker")


def _need_words(words: str, reason: str) -> None:
    if len(str(words or "").strip()) < 3 or len(str(reason or "").strip()) < 3:
        raise ValueError("Vincent's own words and a reason are required")


def _log(data: dict, kind: str, ref, change: str, words: str, reason: str, by: str) -> None:
    data.setdefault("log", []).append({"at": _now().strftime("%Y-%m-%dT%H:%M:%SZ"), "kind": kind, "card": ref, "field": "add",
                                       "by": by, "words": words, "reason": reason, "change": change})
    data["updated"] = _now().strftime("%Y-%m-%dT%H:%M:%SZ")


def lane_add(lane_id: str, label: str, words: str, reason: str, first: bool = False, by: str = "COS") -> dict:
    _need_words(words, reason)
    data = _load(CARDS, {}) or {}
    lanes = data.setdefault("lanes", [])
    if any(l["id"] == lane_id for l in lanes):
        raise ValueError(f"lane {lane_id} exists")
    lanes.insert(0 if first else len(lanes), {"id": lane_id, "label": label})
    _log(data, "lane", lane_id, f"New lane: {label}", words, reason, by)
    _save(CARDS, data)
    build()
    return {"ok": True, "lane": lane_id}


def card_add(cards: list, words: str, reason: str, by: str = "COS") -> dict:
    """Add new system cards (full card format). Ids must be new; their lane must exist. One log line per card."""
    _need_words(words, reason)
    data = _load(CARDS, {}) or {}
    have = {c["id"] for c in data.get("cards") or []}
    lanes = [l["id"] for l in data.get("lanes") or []]
    for c in cards:
        if not isinstance(c, dict) or not all(c.get(k) for k in ("id", "lane", "name", "intention", "now", "process")):
            raise ValueError("each card needs id, lane, name, intention, now and process")
        if c["id"] in have:
            raise ValueError(f"card {c['id']} exists (use card-set)")
        if c["lane"] not in lanes:
            raise ValueError(f"no lane {c['lane']}")
        bad = set(c) - set(CARD_FIELDS)
        if bad:
            raise ValueError(f"unknown fields {sorted(bad)}")
    allc = data.setdefault("cards", [])
    for c in cards:
        card = {k: c.get(k, [] if k in ("owners", "inputs", "process", "environment", "constants", "rules", "bots", "tracker") else "")
                for k in CARD_FIELDS}
        # keep lane order: insert after the last card of the same lane, or where the lane sits among the lanes
        idx = max([i for i, x in enumerate(allc) if x.get("lane") == card["lane"]], default=-1) + 1
        if idx == 0:
            li = lanes.index(card["lane"])
            later = set(lanes[li + 1:])
            idx = next((i for i, x in enumerate(allc) if x.get("lane") in later), len(allc))
        allc.insert(idx, card)
        have.add(card["id"])
        _log(data, "system", card["id"], f"New system {card['id']}: {card['name']}", words, reason, by)
    _save(CARDS, data)
    build()
    return {"ok": True, "added": [c["id"] for c in cards]}


def chart_add(chart_id: str, label: str, src: str, words: str, reason: str, name: str = "", first: bool = False, by: str = "COS") -> dict:
    _need_words(words, reason)
    data = _load(CARDS, {}) or {}
    charts = data.setdefault("charts", [])
    if any(c["id"] == chart_id for c in charts):
        raise ValueError(f"chart {chart_id} exists (use chart-set)")
    ch = {"id": chart_id, "label": label, "src": src}
    if name:
        ch["name"] = name
    charts.insert(0 if first else len(charts), ch)
    _log(data, "chart", chart_id, f"New flowchart: {name or chart_id}", words, reason, by)
    _save(CARDS, data)
    build()
    return {"ok": True, "chart": chart_id}


def terms_set(terms: list, words: str, reason: str, by: str = "COS") -> dict:
    """Add or change glossary terms ([{term, plain}]); one log line for the batch."""
    _need_words(words, reason)
    data = _load(CARDS, {}) or {}
    gl = data.setdefault("glossary", [])
    names = []
    for t in terms:
        if not isinstance(t, dict) or not str(t.get("term") or "").strip() or not str(t.get("plain") or "").strip():
            raise ValueError("each term needs term and plain")
        row = next((x for x in gl if x.get("term") == t["term"]), None)
        if row:
            row["plain"] = t["plain"]
        else:
            gl.append({"term": t["term"], "plain": t["plain"]})
        names.append(t["term"])
    _log(data, "term", names[0] if names else None, f"Glossary: {len(names)} term(s) added or changed ({', '.join(names)})",
         words, reason, by)
    _save(CARDS, data)
    build()
    return {"ok": True, "terms": names}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["build", "card-set", "chart-set", "card-add", "lane-add", "chart-add", "terms-set", "show"])
    ap.add_argument("--first", action="store_true")
    ap.add_argument("--name", default="")
    ap.add_argument("id", nargs="?")
    ap.add_argument("field", nargs="?")
    ap.add_argument("--value")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--file")
    ap.add_argument("--words", default="")
    ap.add_argument("--reason", default="")
    ap.add_argument("--by", default="COS")
    a = ap.parse_args()
    if a.cmd == "build":
        b = build()
        print(json.dumps({"cards": len(b["cards"]), "rules": len(b["rules"]), "playbooks": len(b["playbooks"]),
                          "week": b["week"]["key"], "changes": len(b["week"]["changes"]), "quiz": len(b["week"]["quiz"])}))
    elif a.cmd == "card-set":
        v = json.loads(a.value) if a.json else a.value
        print(json.dumps(card_set(a.id, a.field, v, a.words, a.reason, a.by)))
    elif a.cmd == "chart-set":
        print(json.dumps(chart_set(a.id, Path(a.file).read_text(encoding="utf-8"), a.words, a.reason, a.by)))
    elif a.cmd == "card-add":
        v = json.loads(Path(a.file).read_text(encoding="utf-8"))
        print(json.dumps(card_add(v if isinstance(v, list) else [v], a.words, a.reason, a.by)))
    elif a.cmd == "lane-add":
        print(json.dumps(lane_add(a.id, a.value, a.words, a.reason, a.first, a.by)))
    elif a.cmd == "chart-add":
        print(json.dumps(chart_add(a.id, a.value, Path(a.file).read_text(encoding="utf-8"), a.words, a.reason, a.name, a.first, a.by)))
    elif a.cmd == "terms-set":
        print(json.dumps(terms_set(json.loads(Path(a.file).read_text(encoding="utf-8")), a.words, a.reason, a.by)))
    else:
        b = cached()
        print(json.dumps({k: b[k] for k in ("built_ict", "rules_version")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
