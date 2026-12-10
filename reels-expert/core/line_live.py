"""line_live (Wave V, Nov 28, 2026; owner approved mockup "the line, live" VARIANT A, /root/hudv2/ap1128/birdlive/mock_line.png):
the Bird's-eye block that shows the machine working live, station by station. READ-ONLY: state files only, no model calls,
no outside calls, never writes. Served inside the existing GET /api/chain/v1 payload as "line" (core/chain_view.py), so it rides
the chain's 1-minute page refresh, the view builder's file cache and the route's stale-while-revalidate.

    build(person) -> dict        loads the records, computes, strips for anyone but Vincent
    compute(raw, now) -> dict    pure: every record handed in (tests use fixtures)

Stations, in line order (counting code reused from the mockup builder facts.py and /root/ap1128/R/funnel.py):
  find   Find creators      state/creator_feed.json           in = candidates first seen today, out = adds today, pile = candidates waiting
  map    Market map         state/market_poscards.json        in = cards written today, out = cards counted today, pile = cards not counted
  src    Sources and cards  state/wake_items.json             in = Reel slots offered today, out = slots taken today, pile = slots open
  make   Making             bridge queue.sqlite (read-only)   in = production jobs started today, out = completed today, pile = parked (blocked, not archived) + open
  chk    Checks             episode_cards + review_queue + autopost waiting list
                                                              in = Reels finished today, out = passed + failed today,
                                                              pile = finished Reels with no verdict (14 d) + Reels held before posting
  post   Posting            state/reel_posts.json (no bonus reposts) in = queued today, out = posted today, pile = queued rows already due
  num    Numbers            state/insights_reader.json        in = accounts read today, out = reads with a US share, pile = reads with none
  judge  Judging            state/auto_verdict.json           in = tests checked today, out = decided today, pile = tests with no decision
  Accounts (beside the line) auto_verdict qualified / replaced + accounts that posted a Reel in 14 days
"today" = the ICT calendar day. Alarms = open state/doctor.json causes, mapped to a station by STATION_OF (rules below).

STATUS RULE (display only, not a machine rule; thresholds are TARGET):
  stuck    an open doctor alarm on the station at level 3 and overdue, or its oldest wait >= 72 h
  slow     any other open doctor alarm on it, or its oldest wait >= 24 h
  waiting  none of those, nothing piled at it, and the station before it handed on nothing today (nothing to work on)
  running  otherwise
  "oldest wait" = the oldest of the station's own waiting items and its open doctor alarms.

TIGHTEST-SPOT RULE (computed, never hand-picked; lead's correction Nov 28: the choke is on the path a Reel travels):
  Only the stations a Reel passes through compete (COMPETE): Sources and cards, Making, Checks, Posting.
  Find creators, Market map, Numbers, Judging and Accounts keep their own status but never take the gold frame.
  Measured in Reels over the last 14 days: days_to_clear = Reels piled at the station now / (Reels that left it in 14 days / 14),
  i.e. days of work waiting at its own pace; "left" is floored at 1 Reel so a station that moved nothing gets a finite number.
    Sources and cards: open Reel slots / Reel slots taken     Making: open jobs / Reels finished
    Checks: Reels with no verdict + Reels held / Reels judged  Posting: posts due and not out / Reels posted
  The tightest spot is the competing station with the largest days_to_clear and a pile > 0; ties go to the oldest wait.
  Every station carries its score (days_to_clear, "competes"); "why" lists the four competitors' pile, out and score.

Decisions in the last 24 hours = state/autopilot_shadow.jsonl lines that autopilot_shadow.decided() counts (empty file = the
placeholder "not recorded yet"). Money = Stacked (stacked_month.json; per account stacked_net.json coverage_month.by_account),
goal = game_stats.json bank.target. Cost = money_views.spend() (its own 60 s memo), credits = higgsfield_ledger_mirror.jsonl.
Needs you = the model-sheet index's Only-you count (state/viewcache/sheet.Vincent.json calls.count.you), the same number the
page's Only-you badge shows; the page overrides it with its own live badge when that strip is on screen.

Elle (and anyone but Vincent): no money, no goal, no cost, no credits, no positioning numbers (Market map counts) anywhere in the
payload; stripped here, server-side (tests/test_line_live_1128.py breaks it once).
Plain names only: text goes through core/plain_names.py and a last scrub drops any code left (cluster, test, Reel, rule ids).
UNPINNED."""
from __future__ import annotations

import calendar
import json
import os
import re
import sqlite3
import sys
import threading
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))
STATE = Path(os.environ.get("LINE_LIVE_STATE_DIR") or ROOT / "state")
BRIDGE_DB = Path(os.environ.get("LINE_LIVE_BRIDGE_DB") or "/var/lib/dot-bridge/queue.sqlite")
ICT = ZoneInfo("Asia/Bangkok")
OWNER = "Vincent"

WINDOW_D = 14          # TARGET (owner brief): throughput window
STUCK_H, SLOW_H = 72, 24   # TARGET: display thresholds for the status words

ORDER = ("find", "map", "src", "make", "chk", "post", "num", "judge")
NAME = {"find": "Find creators", "map": "Market map", "src": "Sources and cards", "make": "Making", "chk": "Checks",
        "post": "Posting", "num": "Numbers", "judge": "Judging"}
IO = {"find": ("found", "added"), "map": ("written", "counted"), "src": ("offered", "taken"), "make": ("started", "finished"),
      "chk": ("in", "judged"), "post": ("queued", "posted"), "num": ("read", "usable"), "judge": ("checked", "decided")}
PILE_WORD = {"find": "creators wait to be screened", "map": "cards not counted yet", "src": "Reel slots open", "make": "jobs parked or open",
             "chk": "Reels wait for a verdict or are held", "post": "posts due and not out", "num": "reads with no US share",
             "judge": "tests with no decision"}
WHO = {"find": [("code", "feed")], "map": [("code", "nightly"), ("bot", "Market")], "src": [("code", "slots"), ("bot", "Strategist")],
       "make": [("bot", "Producer"), ("code", "render")], "chk": [("person", "Elle"), ("code", "gates"), ("bot", "Analyst")],
       "post": [("code", "autopost")], "num": [("person", "Elle"), ("bot", "Rosie")], "judge": [("code", "rules")]}
BOT = {"producer": "Producer", "analyst": "Analyst", "rosie": "Rosie", "market": "Market", "strategist": "Strategist",
       "chief": "Chief of staff", "publisher": "Publisher"}
PEOPLE = ("Vincent", "Elle")
THUMB = ("make", "chk", "post")


def STATION_OF(c: dict) -> str | None:
    """Doctor alarm -> line station. made: Making, except the Strategist's "no task" cards (Sources and cards); sources: Sources
    and cards; review and posted (Reels held before posting): Checks; pvr and views: Numbers; plan by the Market bot: Market map.
    Other plan alarms (story, carousel, bot jobs) are not on the Reel line."""
    st, ow = str(c.get("station") or ""), str(c.get("owner") or "")
    if st == "made":
        return "src" if ow == "strategist" else "make"
    if st == "sources":
        return "src"
    if st in ("review", "posted"):
        return "chk"
    if st in ("pvr", "views"):
        return "num"
    if st == "plan" and ow == "market":
        return "map"
    return None


# ------------------------------------------------------------------------------------------------------------- helpers
def _d(x) -> dict:
    return x if isinstance(x, dict) else {}


def _l(x) -> list:
    return x if isinstance(x, list) else []


def P(s) -> datetime | None:
    if s in (None, "", "None"):
        return None
    if isinstance(s, (int, float)):
        try:
            return datetime.fromtimestamp(float(s), timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    try:
        t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _h(now: datetime, t: datetime | None) -> float | None:
    return round((now - t).total_seconds() / 3600, 1) if t else None


def age_text(h) -> str:
    if h is None:
        return "–"
    if h < 1:
        return f"{max(1, round(h * 60))} min"
    return f"{round(h)} h" if h < 48 else f"{round(h / 24)} days"


_CODE = re.compile(r"\b(?:V-\d+(?:-[A-Z0-9-]+)?|N?C\d+(?:-[A-Z0-9-]+)?|CC\d+|EC-?[A-Z0-9-]+|camp_\d+|R-[A-Z][A-Z-]+|IG\d+|M\d|S\d|POS-\d+|wp_[0-9a-f]+|job-[\w-]+)\b")


def scrub(text) -> str:
    """Last guard: no code or raw id reaches the screen (plain_names does the real work)."""
    t = _CODE.sub("", str(text or ""))
    return re.sub(r"\s{2,}", " ", re.sub(r"\(\s*\)", "", t)).strip(" ·:-")


_MEMO: dict = {}
_LOCK = threading.Lock()


def _load(name: str, default):
    """A state file, memoised on (mtime, size): unchanged files are not parsed again inside one process."""
    p = STATE / name
    try:
        st = p.stat()
    except OSError:
        return default
    key = (str(p), st.st_mtime_ns, st.st_size)
    with _LOCK:
        hit = _MEMO.get(str(p))
        if hit and hit[0] == key:
            return hit[1]
    try:
        v = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
    with _LOCK:
        _MEMO[str(p)] = (key, v)
    return v


def _jsonl(name: str) -> list:
    out = []
    try:
        for ln in (STATE / name).read_text(encoding="utf-8").splitlines():
            ln = ln.strip()
            if not ln:
                continue
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if isinstance(r, dict):
                out.append(r)
    except OSError:
        pass
    return out


def _bridge_jobs() -> list:
    """Production jobs from the bridge queue, read-only: [{state, archived, created, updated}]."""
    if not BRIDGE_DB.exists():
        return []
    try:
        db = sqlite3.connect(f"file:{BRIDGE_DB}?mode=ro", uri=True, timeout=2)
        try:
            rows = db.execute("select state, archived_at, payload, created_at, updated_at from jobs").fetchall()
        finally:
            db.close()
    except sqlite3.Error:
        return []
    out = []
    for st, arch, pl, ca, ua in rows:
        try:
            ws = json.loads(pl or "{}").get("workstream")
        except ValueError:
            ws = None
        if ws == "production":
            out.append({"state": st, "archived": bool(arch), "created": ca, "updated": ua})
    return out


def _finished_variants(cards_doc) -> list:
    """[(rv_id, qa_status, completed_at iso)] of finished Reels, memoised on the cards file (10 MB)."""
    out = []
    for c in _l(_d(cards_doc).get("cards")):
        for v in _l(_d(c).get("variants")):
            if isinstance(v, dict) and v.get("output") and v.get("completed_at"):
                out.append((v.get("id"), v.get("qa_status"), v.get("completed_at")))
    return out


def _variants() -> list:
    p = STATE / "episode_cards.json"
    try:
        st = p.stat()
    except OSError:
        return []
    key = ("variants", st.st_mtime_ns, st.st_size)
    with _LOCK:
        hit = _MEMO.get("variants")
        if hit and hit[0] == key:
            return hit[1]
    try:
        v = _finished_variants(json.loads(p.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return []
    with _LOCK:
        _MEMO["variants"] = (key, v)
    return v


def _spend():
    """money_views.spend() (its own 60 s memo): month spend; None when it cannot be read."""
    try:
        import money_views as MV
        s = MV.spend()
        return s if isinstance(s, dict) else None
    except Exception:  # noqa: BLE001
        return None


def _plain():
    try:
        import plain_names as PN
        return PN, PN.names()
    except Exception:  # noqa: BLE001
        return None, {}


def load_raw() -> dict:
    """Every record compute() reads. A missing or half-written file is its default."""
    return {
        "doctor": _load("doctor.json", {}), "creator_feed": _load("creator_feed.json", {}), "poscards": _load("market_poscards.json", {}),
        "wake_items": _load("wake_items.json", {}), "jobs": _bridge_jobs(), "variants": _variants(),
        "review_queue": _load("review_queue.json", {}), "autopost": _load("autopost.json", {}), "reel_posts": _load("reel_posts.json", {}),
        "insights": _load("insights_reader.json", {}), "verdicts": _load("auto_verdict.json", {}), "tracker": _load("system_tracker.json", {}),
        "stacked_month": _load("stacked_month.json", {}), "stacked_net": _load("stacked_net.json", {}), "game_stats": _load("game_stats.json", {}),
        "accounts": _load("accounts.json", {}), "models": _load("models.json", {}), "sheet": _load("viewcache/sheet.Vincent.json", {}),
        "ledger": _jsonl("higgsfield_ledger_mirror.jsonl"), "shadow": _jsonl("autopilot_shadow.jsonl"), "spend": _spend(),
    }


# ------------------------------------------------------------------------------------------------------------- rules
def status_of(alarms: list, oldest_h, pile: int, upstream_out, in_today) -> str:
    if any(int(a.get("level") or 0) >= 3 and a.get("overdue") for a in alarms) or (oldest_h is not None and oldest_h >= STUCK_H):
        return "stuck"
    if alarms or (oldest_h is not None and oldest_h >= SLOW_H):
        return "slow"
    if not pile and (upstream_out == 0 if upstream_out is not None else not in_today):
        return "waiting"
    return "running"


COMPETE = ("src", "make", "chk", "post")   # the stations a Reel passes through: the only ones that can be the tightest spot


def tightest(stations: list) -> dict | None:
    """The Reel-path station (COMPETE) with the largest days_to_clear and a pile > 0; ties go to the oldest wait.
    None when no Reel-path station has anything piled."""
    cand = [s for s in stations if s.get("key") in COMPETE and (s.get("pile") or 0) > 0 and s.get("days_to_clear") is not None]
    if not cand:
        return None
    return max(cand, key=lambda s: (s["days_to_clear"], s.get("oldest_h") or 0))


def days_to_clear(pile: int, out_14: int, window_d: float = WINDOW_D) -> float:
    """Days of work waiting: Reels piled now / (Reels that left in the window / window days); left floored at 1."""
    w = max(1.0, min(float(WINDOW_D), float(window_d)))
    return round(pile / (max(1, out_14) / w), 1)


# ------------------------------------------------------------------------------------------------------------- compute
def compute(raw: dict, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    raw = _d(raw)
    old = now - timedelta(days=9999)
    day0 = now.astimezone(ICT).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    d14, h24 = now - timedelta(days=WINDOW_D), now - timedelta(hours=24)
    PN, nm = _plain()

    def plain(t):
        try:
            t = PN.plain(t, nm) if PN else t
        except Exception:  # noqa: BLE001
            pass
        return scrub(t)

    def since(t, a):
        t = P(t)
        return bool(t and t >= a)

    def win_days(times) -> float:   # the station's record age in days (its window when younger than 14 days)
        ts = [t for t in (P(x) for x in times) if t]
        return (now - min(ts)).total_seconds() / 86400 if ts else WINDOW_D

    # doctor alarms per station
    alarms = {k: [] for k in ORDER}
    for c in _l(_d(raw.get("doctor")).get("causes")):
        if isinstance(c, dict) and not c.get("cleared"):
            k = STATION_OF(c)
            if k:
                alarms[k].append(c)

    S = {}

    def put(k, i, o, pile, out_w, window, oldest_h, now_text, upstream=None, big=None, extra_old=True):
        al = alarms[k]
        a_old = max([float(a.get("oldest_h") or 0) for a in al], default=None) if extra_old else None
        oh = max([x for x in (oldest_h, a_old) if x is not None], default=None)
        who = list(WHO[k])
        for a in al:
            ow = str(a.get("owner") or "")
            ent = ("person", ow) if ow in PEOPLE else ("bot", BOT[ow.lower()]) if ow.lower() in BOT else None
            if ent and ent not in who:
                who.append(ent)
        top = max(al, key=lambda a: (int(a.get("level") or 0), int(a.get("n") or 0)), default=None)
        if k in COMPETE:   # Reel-path stations are measured over the full 14 days
            window = WINDOW_D
        S[k] = {"key": k, "name": NAME[k], "in_today": i, "out_today": o, "in_word": IO[k][0], "out_word": IO[k][1], "big": big,
                "pile": int(pile), "pile_word": PILE_WORD[k], "out_14": int(out_w), "window_d": round(max(1.0, min(WINDOW_D, window)), 1),
                "days_to_clear": days_to_clear(int(pile), int(out_w), window), "competes": k in COMPETE, "oldest_h": oh, "oldest": age_text(oh),
                "now": plain(now_text), "alarm": plain(f"{top.get('n') or ''} {top.get('label') or ''}") if top else None,
                "who": [{"kind": a, "name": b} for a, b in who], "_alarms": al, "_up": upstream}

    # 1 Find creators
    cf = _d(raw.get("creator_feed"))
    cands = [c for c in _d(cf.get("candidates")).values() if isinstance(c, dict)]
    waiting = [c for c in cands if c.get("status") == "waiting"]
    adds = [a for a in _l(cf.get("adds")) if isinstance(a, dict)]
    unsure = sum(1 for c in waiting if str(_d(c.get("screen")).get("kind") or "unclear") == "unclear")
    put("find", sum(1 for c in cands if since(c.get("first_seen"), day0)), sum(1 for a in adds if since(a.get("at"), day0)),
        len(waiting), sum(1 for a in adds if since(a.get("at"), d14)), win_days([c.get("first_seen") for c in cands]),
        _h(now, min([t for t in (P(c.get("first_seen")) for c in waiting) if t], default=None)),
        (f"{len(waiting)} wait · screen unsure on {'all' if unsure == len(waiting) else unsure}" if waiting and unsure else
         f"{len(waiting)} wait to be screened" if waiting else "nothing waiting"))
    # 2 Market map
    pc = _d(raw.get("poscards"))
    cards = [c for c in _d(pc.get("cards")).values() if isinstance(c, dict)]
    counted = [c for c in cards if c.get("counted")]
    notc = [c for c in cards if not c.get("counted")]
    why = Counter(w for c in notc for w in _l(c.get("why")) if isinstance(w, str))
    gold = sum(1 for c in notc if any("gold" in str(w) for w in _l(c.get("why"))))
    put("map", sum(1 for c in cards if since(c.get("at"), day0)), sum(1 for c in counted if since(c.get("at"), day0)),
        len(notc), sum(1 for c in counted if since(c.get("at"), d14)), win_days([c.get("at") for c in cards]),
        _h(now, min([t for t in (P(c.get("at")) for c in notc) if t], default=None)),
        (f"{gold} cards wait for the gold check" if gold else f"{len(notc)} cards not counted ({why.most_common(1)[0][0]})" if why else "every card counted"),
        big=f"{len(counted)}/{len(cards)}")
    S["map"]["in_word"], S["map"]["out_word"] = "on the map", "cards"
    # 3 Sources and cards
    slots = [v for v in _d(_d(raw.get("wake_items")).get("items")).values() if isinstance(v, dict) and v.get("event") == "reel_job_ready"]
    opn = [s for s in slots if s.get("state") in ("ready", "queued")]
    taken = lambda s, a: since(s.get("done_at") or s.get("acked_at"), a)  # noqa: E731
    notask = next((a for a in alarms["src"] if str(a.get("owner")) == "strategist"), None)
    put("src", sum(1 for s in slots if since(s.get("created_at"), day0)), sum(1 for s in slots if taken(s, day0)),
        len(opn), sum(1 for s in slots if taken(s, d14)), win_days([s.get("created_at") for s in slots]),
        _h(now, min([t for t in (P(s.get("ready_since") or s.get("created_at")) for s in opn) if t], default=None)),
        f"{len(opn)} slots open" + (f" · {notask.get('n')} cards without a task" if notask else ""), upstream="map")
    # 4 Making
    jobs = [j for j in _l(raw.get("jobs")) if isinstance(j, dict)]
    parked = [j for j in jobs if not j.get("archived") and j.get("state") not in ("completed", "cancelled", "failed")]
    producer = next((a for a in alarms["make"] if str(a.get("owner")) == "producer"), None)
    var = [v for v in _l(raw.get("variants")) if isinstance(v, (list, tuple)) and len(v) == 3]
    put("make", sum(1 for j in jobs if since(j.get("created"), day0)), sum(1 for j in jobs if j.get("state") == "completed" and since(j.get("updated"), day0)),
        len(parked), sum(1 for _, _, ca in var if since(ca, d14)), win_days([j.get("created") for j in jobs]),   # left = Reels finished
        _h(now, min([t for t in (P(j.get("created")) for j in parked) if t], default=None)),
        (f"{len(parked)} jobs open" if parked else "no job open") + (f" · {producer.get('n')} parked by the Producer" if producer else ""), upstream="src")
    # 5 Checks
    rq = _d(_d(raw.get("review_queue")).get("items"))
    var = [v for v in _l(raw.get("variants")) if isinstance(v, (list, tuple)) and len(v) == 3]
    judged = lambda a: sum(1 for i in rq.values() if isinstance(i, dict) and i.get("state") in ("approved", "rejected") and since(i.get("at"), a))  # noqa: E731
    nr = [(rv, P(ca)) for rv, qa, ca in var if qa == "needs_review" and since(ca, d14) and _d(rq.get(rv)).get("state") not in ("approved", "rejected")]
    held = [w for w in _l(_d(_d(raw.get("autopost")).get("last")).get("waiting")) if isinstance(w, dict)]
    held_h = [float(w["age_h"]) for w in held if isinstance(w.get("age_h"), (int, float))]
    put("chk", sum(1 for _, _, ca in var if since(ca, day0)), judged(day0), len(nr) + len(held), judged(d14),
        win_days([i.get("at") for i in rq.values() if isinstance(i, dict)]),
        max([_h(now, t) for _, t in nr if t] + held_h, default=None),
        f"{len(held)} Reels held before posting" + (f" · {len(nr)} wait for a look" if nr else ""), upstream="make")
    # 6 Posting (factory posts: no bonus reposts)
    posts = [p for p in _l(_d(raw.get("reel_posts")).get("posts")) if isinstance(p, dict) and p.get("actor") != "repost_pipeline" and p.get("kind") != "bonus"]
    pub = [p for p in posts if p.get("status") == "published"]
    queued = [p for p in posts if p.get("status") == "queued"]
    due = [p for p in queued if (P(p.get("scheduled_for")) or old) <= now]
    lastpub = max([t for t in (P(p.get("published_at")) for p in pub) if t], default=None)
    put("post", sum(1 for p in posts if since(p.get("at"), day0)), sum(1 for p in pub if since(p.get("published_at"), day0)),
        len(due), sum(1 for p in pub if since(p.get("published_at"), d14)), win_days([p.get("at") for p in posts]),
        _h(now, min([t for t in (P(p.get("scheduled_for")) for p in due) if t], default=None)),
        f"{len(queued)} in the queue" + (f" · last post {age_text(_h(now, lastpub))} ago" if lastpub else ""), upstream="chk")
    # 7 Numbers
    ins = _d(raw.get("insights"))
    accs = [a for a in _d(ins.get("accounts")).values() if isinstance(a, dict)]
    box = next((b for b in (_l(_d(raw.get("tracker")).get("boxes")) or list(_d(_d(raw.get("tracker")).get("boxes")).values()))
                if isinstance(b, dict) and b.get("id") == "pixel_reads"), {})
    try:
        phone_h = float(box.get("oldest_h"))
    except (TypeError, ValueError):
        phone_h = None
    usable = [a for a in accs if a.get("us_pct_est") is not None]
    put("num", sum(1 for a in accs if since(a.get("at"), day0)), sum(1 for a in usable if since(a.get("at"), day0)),
        len(accs) - len(usable), sum(1 for a in usable if since(a.get("at"), d14)), win_days([a.get("at") for a in accs]),
        phone_h, (f"phone's newest read is {age_text(phone_h)} old" if phone_h and phone_h >= 24 else f"{len(usable)} of {len(accs)} reads usable"),
        upstream="post", extra_old=False)
    # 8 Judging
    tests = [t for t in _d(_d(raw.get("verdicts")).get("tests")).values() if isinstance(t, dict)]
    undec = [t for t in tests if not t.get("decision")]
    put("judge", sum(1 for t in tests if since(t.get("checked_at"), day0)), sum(1 for t in tests if since(t.get("at"), day0)),
        len(undec), sum(1 for t in tests if since(t.get("at"), d14)), win_days([t.get("checked_at") for t in tests]),
        _h(now, min([t for t in (P(x.get("checked_at")) for x in undec) if t], default=None)),
        "waits for the numbers" if S["num"]["out_today"] == 0 else f"{len(undec)} tests wait for a decision", upstream="num")

    for k in ORDER:
        s = S[k]
        up = S[s["_up"]]["out_today"] if s["_up"] else None
        s["status"] = status_of(s.pop("_alarms"), s["oldest_h"], s["pile"], up, s["in_today"])
        s.pop("_up")
        s["tight"] = False
    stations = [S[k] for k in ORDER]
    T = tightest(stations)
    if T:
        T["tight"] = True

    # thumbnails: the live model's existing picture (the page already shows it)
    mods = _d(raw.get("models")).get("models")
    mods = [m for m in (mods if isinstance(mods, list) else _d(mods).values()) if isinstance(m, dict)]
    live = [m for m in mods if m.get("status") == "live"]
    pic = f"/api/models/v1/pic?model={live[0]['id']}&kind=face_close" if live and live[0].get("id") else None
    for k in THUMB:
        S[k]["thumb"] = pic
        S[k]["thumb_alt"] = str(live[0].get("name") or "") if live else ""

    # accounts, beside the line
    dec = Counter(str(t.get("decision")) for t in tests if t.get("stage") == "account_qualification")
    posting = {p.get("profile_id") for p in pub if since(p.get("published_at"), d14) and p.get("profile_id")}
    accounts = {"name": "Accounts", "qualified": dec.get("QUALIFY", 0), "tried": sum(dec.values()), "posting_14": len(posting),
                "text": f"{dec.get('QUALIFY', 0)} of {sum(dec.values())} qualified · {len(posting)} posted Reels in 14 days",
                "who": [{"kind": "person", "name": "Elle"}, {"kind": "code", "name": "switch"}]}

    # money (Stacked is the truth)
    sm = _d(raw.get("stacked_month"))
    mkey = now.astimezone(ICT).strftime("%Y-%m")
    tx = [t for m in _d(sm.get("months")).values() for t in _l(_d(m).get("transactions")) if isinstance(t, dict)]
    seen, txu = set(), []
    for t in tx:
        if t.get("id") in seen and t.get("id") is not None:
            continue
        seen.add(t.get("id"))
        txu.append(t)

    def net_between(a, b):
        return round(sum(float(t.get("net") or 0) for t in txu if (P(t.get("at")) or old) >= a and (P(t.get("at")) or old) < b), 2)
    bank = _d(_d(raw.get("game_stats")).get("bank"))
    net_m = _d(_d(sm.get("months")).get(mkey)).get("net")
    if net_m is None and bank.get("month") == mkey:
        net_m = bank.get("net")
    goal = bank.get("target")
    loc = now.astimezone(ICT)
    l7, p7 = net_between(now - timedelta(days=7), now), net_between(now - timedelta(days=14), now - timedelta(days=7))
    money = None
    if isinstance(net_m, (int, float)):
        money = {"net": round(float(net_m)), "goal": round(float(goal)) if isinstance(goal, (int, float)) and goal else None,
                 "pct": round(100 * float(net_m) / float(goal), 1) if isinstance(goal, (int, float)) and goal else None,
                 "line_pct": round(100 * loc.day / calendar.monthrange(loc.year, loc.month)[1], 1),
                 "last7": round(l7), "prev7": round(p7), "up": l7 >= p7, "dir_pct": round((l7 / p7 - 1) * 100) if p7 else None}

    # needs you (the page's Only-you count) + how many of those are fixes Claude can do
    sh = _d(raw.get("sheet"))
    calls = _d(_d(sh.get("data")).get("calls"))
    needs = None
    if calls:
        mine = [i for i in _l(calls.get("items")) if isinstance(i, dict) and i.get("where") == "you"]
        needs = {"n": int(_d(calls.get("count")).get("you") or 0),
                 "claude": sum(1 for i in mine if str(_d(i.get("src")).get("title") or "").lower().startswith("fix with claude")),
                 "age_min": round((time.time() - float(sh.get("built_at") or time.time())) / 60) if sh.get("built_at") else None}

    # last 24 hours
    led = [x for x in _l(raw.get("ledger")) if isinstance(x, dict) and x.get("kind") == "attached"]
    lt = lambda x: P(x.get("at") or x.get("ts") or x.get("created_at"))  # noqa: E731
    cr24 = round(sum(float(x.get("credits_used") or 0) for x in led if (lt(x) or old) >= h24))
    cr14 = round(sum(float(x.get("credits_used") or 0) for x in led if x.get("step") in ("video", "first_frame") and (lt(x) or old) >= d14))
    fin14 = sum(1 for _, _, ca in var if since(ca, d14))
    shadow = [r for r in _l(raw.get("shadow")) if isinstance(r, dict) and since(r.get("at"), h24)]
    try:
        import autopilot_shadow as APS
        shadow = [r for r in shadow if APS.decided(r)]
    except Exception:  # noqa: BLE001
        pass
    decisions = [{"what": plain(f"{r.get('stage') or ''}: {r.get('would_do') or ''}"), "why": plain(r.get("evidence") or ""),
                  "agree": r.get("would_do") == r.get("did"), "at": r.get("at")} for r in sorted(shadow, key=lambda r: str(r.get("at")), reverse=True)[:5]]
    last24 = [
        {"key": "creators", "n": sum(1 for c in cands if since(c.get("first_seen"), h24)), "label": "creators found", "tone": "find"},
        {"key": "started", "n": sum(1 for j in jobs if since(j.get("created"), h24)), "label": "Reels started", "tone": "make"},
        {"key": "finished", "n": sum(1 for _, _, ca in var if since(ca, h24)), "label": "Reels finished", "tone": "make"},
        {"key": "passed", "n": sum(1 for i in rq.values() if isinstance(i, dict) and i.get("state") == "approved" and since(i.get("at"), h24)), "label": "passed", "tone": "ok"},
        {"key": "failed", "n": sum(1 for i in rq.values() if isinstance(i, dict) and i.get("state") == "rejected" and since(i.get("at"), h24)), "label": "failed", "tone": "bad"},
        {"key": "posted", "n": sum(1 for p in pub if since(p.get("published_at"), h24)), "label": "posted", "tone": "post"},
        {"key": "credits", "n": cr24, "label": "credits spent", "tone": ""},
    ]
    n24 = net_between(h24, now)
    last24.append({"key": "money", "n": n24, "label": "new money", "tone": "ok" if n24 > 0 else "bad", "money": True})

    # is each dollar coming back
    sp = _d(raw.get("spend"))
    spend_total = _d(sp.get("profit")).get("spend")
    m0 = loc.replace(day=1, hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    posted_m = sum(1 for p in pub if since(p.get("published_at"), m0))
    PNmod = PN
    profiles = _l(_d(raw.get("accounts")).get("profiles"))
    by_acc = _d(_d(_d(raw.get("stacked_net")).get("coverage_month")).get("by_account"))

    def acc_name(k):
        try:
            n = PNmod.account_label(k, profiles) if PNmod and hasattr(PNmod, "account_label") else None
        except Exception:  # noqa: BLE001
            n = None
        return n or "an account"
    back = {"cost_per_post": round(float(spend_total) / posted_m) if isinstance(spend_total, (int, float)) and posted_m else None,
            "spend": round(float(spend_total)) if isinstance(spend_total, (int, float)) else None, "posted_month": posted_m,
            "credits_per_reel": round(cr14 / fin14) if fin14 else None, "credits_14": cr14, "finished_14": fin14,
            "models": [{"name": str(m.get("name") or ""), "live": m.get("status") == "live",
                        "net": round(float(net_m)) if m.get("status") == "live" and len(live) == 1 and isinstance(net_m, (int, float)) else None,
                        "pic": f"/api/models/v1/pic?model={m['id']}&kind=face_close" if m.get("status") == "live" and m.get("id") else None}
                       for m in mods],
            "accounts": [{"name": acc_name(k), "net": round(float(v))} for k, v in sorted(by_acc.items(), key=lambda kv: -float(kv[1] or 0))
                         if isinstance(v, (int, float))]}

    rule = ("Tightest spot = of the stations a Reel passes through (Sources and cards, Making, Checks, Posting), the one with the most "
            "days of work waiting: Reels piled there now ÷ Reels that left it per day over the last 14 days; ties to the oldest wait.")
    tight = None
    if T:
        tight = {"key": T["key"], "name": T["name"],
                 "text": f"{T['pile']} {T['pile_word']} · oldest {T['oldest']} · {T['out_14']} {IO[T['key']][1]} in {round(T['window_d'])} days",
                 "days": T["days_to_clear"]}
    why = [{"key": s["key"], "name": s["name"], "pile": s["pile"], "out": s["out_14"], "window_d": s["window_d"], "days": s["days_to_clear"]}
           for s in sorted((s for s in stations if s["key"] in COMPETE), key=lambda s: -(s["days_to_clear"] if s["pile"] else -1))]
    return {"v": 1, "read_ict": now.astimezone(ICT).strftime("%b %-d %H:%M"), "stations": stations, "accounts": accounts,
            "tight": tight, "rule": rule, "why": why, "money": money, "needs": needs, "last24": last24,
            "decisions": {"n": len(shadow), "items": decisions, "recorded": bool(_l(raw.get("shadow")))}, "back": back}


# ------------------------------------------------------------------------------------------------------------- strip
MONEY_KEYS = ("money", "back")


def strip_for(person: str, out: dict) -> dict:
    """Anyone but Vincent: no money, goal, cost, credits or positioning numbers (Market map counts) in the payload."""
    if person == OWNER:
        return out
    out = json.loads(json.dumps(out, default=str))
    for k in MONEY_KEYS:
        out[k] = None
    out["needs"] = None
    out["last24"] = [t for t in out.get("last24") or [] if t.get("key") not in ("credits", "money")]
    for s in out.get("stations") or []:
        if s.get("key") == "map":
            for k in ("in_today", "out_today", "big", "pile", "out_14", "days_to_clear", "oldest_h", "window_d"):
                s[k] = None
            s["oldest"], s["now"], s["alarm"] = "–", "positioning stays with Vincent", None
    out["why"] = [w for w in out.get("why") or [] if w.get("key") != "map"]
    if (out.get("tight") or {}).get("key") == "map":
        out["tight"] = {"key": "map", "name": "Market map", "text": "positioning stays with Vincent", "days": None}
    return out


def build(person: str, now: datetime | None = None) -> dict:
    t0 = time.perf_counter()
    try:
        out = compute(load_raw(), now)
    except Exception as e:  # noqa: BLE001  the page renders as today when the block cannot be built
        return {"v": 1, "error": f"line not built: {type(e).__name__}"}
    out = strip_for(person, out)
    out["person"] = person
    out["built_ms"] = round((time.perf_counter() - t0) * 1000)
    return out


if __name__ == "__main__":
    who = sys.argv[1] if len(sys.argv) > 1 else OWNER
    r = build(who)
    print(json.dumps(r, indent=1, default=str)[:6000])
