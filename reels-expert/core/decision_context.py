"""Who asked + the whole context on every question to Vincent / Elle (R-DECISION-CONTEXT).

Owner words, Vincent 2026-11-08 ~12:30 ICT, about the HoleBot Decisions cards:
  "and add a Owner with the bots name on it so i know who asked"
  "and it have to bring the whole context and what is working on into the decision card so i understand what i am deciding on
   instead of leaving me in the dark"

fields(item, role) -> {"owner": {...}, "context": {...}} for one Inbox item (core/inbox.py shape). Assembled SERVER-SIDE from real
records (problems.json, autoloop.json, work_planning.json, campaigns.json, dash_cache.json, accounts.json, the bridge queue and the
Agents-now strip), never from guesses:
  owner         who asked: the bot's human name (Producer, Analyst, Rosie, Chief of Staff, ...) or the automatic check (Autopilot,
                System map, ...) with the bot that handles that check's answers.
  working_on    what the asker is working on: the bot's own "Working on:" line, the Test (number, account, cluster, stage, day N,
                US share vs target, gate, next step), its bridge jobs, the linked job / EC / board card / account, the same ask for
                other accounts, the asking bot's current activity and any bot that is waiting on this answer.
  led_here      the facts behind the question: the bot's "Why:" line and its own details (one fact per line; Bottleneck / Type /
                Default lines are shown elsewhere), the earlier Test's result, the ask's history. "since" = when it was first asked.
  answers       per answer (same index as the box options): the concrete effect (the bot's words, else the matching numbered part
                of its details), and why the recommended one is recommended. A bot's "(recommended)" mark wins over word overlap.
  if_no_answer  the item's Default line (R-DEFAULTS) with its date.
  links         Tests tab / Reel / Daily Planner / Spend / Reels Review, only where a real URL exists.
  gaps          what the asker did not give ("the bot gave no details"), so the card says so instead of guessing.
  full          the asker's full text + history, for the fold.
missing_context(problem): the R-DECISION-CONTEXT completeness check used by needs_you.missing(): a question a BOT logs after
CONTEXT_FROM must say what it is working on and why; older questions and automatic checks are never sent back for it.
UNPINNED. Read-only. Files are cached by mtime (work_planning.json at most once a minute), the Agents-now rows and bridge jobs
for 60 s, one item's context for 60 s."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc
DASH = "https://dashboard.holeacquisition.com/"
REVIEW = "https://bot.holeacquisition.com/review/"
BRIDGE_DB = Path("/var/lib/dot-bridge/queue.sqlite")
TTL = 60
RULE = "R-DECISION-CONTEXT"
# Questions logged from this moment on must carry "Working on" + "Why" (only new ones are sent back; set at deploy).
CONTEXT_FROM = "2026-11-08T05:09:00Z"
SHOW = {"working_on": 4, "led_here": 3}   # facts per section shown before "Show all context"

# ------------------------------------------------------------------------------------------------ names (who asked)
BOTS = {"chief": "Chief of Staff", "strategist": "Strategist", "producer": "Producer", "publisher": "Publisher",
        "analyst": "Analyst", "growth": "Growth", "rosie": "Rosie", "story_maker": "Story Maker", "carousel_maker": "Carousel Maker",
        "image_producer": "Image Producer", "coder": "Coder", "finances": "Finances", "claude": "Claude"}
_ALIAS = {"chief_of_staff": "chief", "cos": "chief", "dot": "chief", "carousels": "carousel_maker", "carousel": "carousel_maker",
          "image": "image_producer", "images": "image_producer", "engineer": "coder", "growth_bot": "growth", "pc_claude": "claude",
          "claude_worker": "claude", "storymaker": "story_maker", "carouselmaker": "carousel_maker", "imageproducer": "image_producer"}
# request-id prefix -> (name, bot id or None); used when the raiser is only "Board" / "Board card"
_RID = ((re.compile(r"^(grok-)?(chief|cos\d*|wk-plan)[-_]"), "Chief of Staff", "chief"),
        (re.compile(r"^(grok-)?(producer|publisher|analyst|strategist|growth|coder|finances|rosie)[-_]"), None, None),
        (re.compile(r"^(grok-)?(story-?maker|carousel-?maker|image-?producer)[-_]"), None, None),
        (re.compile(r"^(autoloop|v231)-"), "Autopilot", None), (re.compile(r"^v230-tri-"), "Auto-triage", None),
        (re.compile(r"^v227-sysmap"), "System map", None), (re.compile(r"^v226-"), "Open-loops check", None),
        (re.compile(r"^warmup-"), "Warm-up bot", None), (re.compile(r"^weekly-"), "Weekly planner", None),
        (re.compile(r"^fb-feed-"), "FB feed", None), (re.compile(r"^(pcclaude|claude)-"), "Claude", "claude"),
        (re.compile(r"^dayplan-"), "Day planner", None))
# automatic raisers -> the bot that handles their answers (inbox_hygiene.SYSTEM_RAISERS, default the Chief of Staff)
_HANDLER = {"account tracking": None, "warm-up rollup": None, "warm-up bot": None, "desire check": "strategist"}


def _bot_key(s) -> str | None:
    k = re.sub(r"^\s*(mcp:|grok[-_:])", "", str(s or "").strip().lower())
    k = re.sub(r"\s*\(.*?\)\s*", " ", k).strip()
    k2 = re.sub(r"[\s\-]+", "_", k)
    k2 = _ALIAS.get(k2, k2)
    if k2 in BOTS:
        return k2
    try:
        import wake_config as WC
        b = WC.bot_id(k)
        return b if b in BOTS else None
    except Exception:  # noqa: BLE001
        return None


def _check_name(s) -> str:
    n = re.sub(r"^\s*mcp:", "", str(s or "")).strip()
    n = re.sub(r"\s*\((v\d+\w*|R-[\w-]+|auto-[\w -]+|[^)]*routing)\)\s*", " ", n, flags=re.I)
    n = re.sub(r"\s*\(.*?\)\s*", " ", n).strip()
    return n or "a bot"


def _from_rid(rid: str):
    r = str(rid or "").strip().lower()
    for rx, name, key in _RID:
        m = rx.search(r)
        if not m:
            continue
        if name is None:   # the bot named in the request id itself
            key = _bot_key(m.group(2).replace("-", "_"))
            return (BOTS[key], key) if key else None
        return name, key
    return None


def owner_of(it: dict, raw: dict | None) -> dict:
    """{'name', 'kind': bot | check, 'id', 'handled_by'}: who asked, in plain words."""
    raw = raw or {}
    name = str(it.get("bot") or "")
    by = raw.get("raised_by") or name
    key = _bot_key(by) or _bot_key(name)
    if not key and (re.fullmatch(r"(board( card)?|a bot|)", name.strip().lower()) or re.fullmatch(r"(board( card)?|)", str(by).strip().lower())):
        rids = [str(h.get("request_id") or "") for h in (raw.get("history") or [])[:1]] + [str(raw.get("request_id") or ""),
                                                                                           str(raw.get("source_key") or "").replace("manual:", "")]
        hit = next((h for h in (_from_rid(r) for r in rids if r) if h), None)
        if hit:
            if hit[1]:
                return {"name": hit[0], "kind": "bot", "id": hit[1], "handled_by": None}
            by = hit[0]
    if key:
        return {"name": BOTS[key], "kind": "bot", "id": key, "handled_by": None}
    if str(raw.get("source_key") or "").startswith("fresh-setup:"):   # account setup cards (routed by auto-triage)
        return {"name": "Account setup", "kind": "check", "id": None, "handled_by": "Rosie"}
    cname = _check_name(by if str(by).strip().lower() not in ("board card",) else name)
    if cname.lower() in ("board", "board card"):
        cname = "Board card"
    low = cname.lower()
    try:
        import inbox_hygiene as IH
        h = IH.SYSTEM_RAISERS.get(str(by).strip().lower(), IH.SYSTEM_RAISERS.get(low, "chief"))
    except Exception:  # noqa: BLE001
        h = "chief"
    h = _HANDLER.get(low, h)
    return {"name": cname, "kind": "check", "id": None, "handled_by": BOTS.get(h) if h in BOTS else None}


# ------------------------------------------------------------------------------------------------ cached sources
_lock = threading.Lock()
_files: dict = {}


def _cached(name: str, fn=None, min_age: float = 0.0, default=None):
    """Parsed state/<name> (optionally slimmed by fn), re-read only when its mtime changed (and at most every min_age s)."""
    p = STATE / name
    now = time.time()
    with _lock:
        hit = _files.get(name)
    if hit and min_age and now - hit[2] < min_age:
        return hit[1]
    try:
        m = p.stat().st_mtime_ns
    except OSError:
        return default if hit is None else hit[1]
    if hit and hit[0] == m:
        return hit[1]
    try:
        v = json.loads(p.read_text(encoding="utf-8"))
        v = fn(v) if fn else v
    except (OSError, ValueError, TypeError, AttributeError):
        return default if hit is None else hit[1]
    with _lock:
        _files[name] = (m, v, now)
    return v


def _slim_cards(d) -> dict:
    ts = d.get("tasks") or []
    ts = ts.values() if isinstance(ts, dict) else ts
    out = {}
    for t in ts:
        if not isinstance(t, dict) or not t.get("id"):
            continue
        h = t.get("history") or []
        out[t["id"]] = {"title": t.get("title"), "status": t.get("status"), "owner": t.get("owner"), "details": str(t.get("details") or "")[:3000],
                        "scheduled_date": t.get("scheduled_date"), "links": t.get("links") or {}, "source_key": t.get("source_key"),
                        "created_at": t.get("created_at"), "history": [{k: x.get(k) for k in ("at", "action", "request_id", "reason")}
                                                                       for x in (h[:1] + h[-3:] if len(h) > 1 else h) if isinstance(x, dict)]}
    return out


def _slim_camps(d) -> dict:
    out = {}
    for c in d.get("campaigns") or []:
        if isinstance(c, dict) and c.get("id"):
            out[c["id"]] = {"name": c.get("name"), "start": c.get("start"), "ofm_stage": c.get("ofm_stage"), "profile_id": c.get("profile_id"),
                            "cluster": c.get("strategy_cluster") or {}, "supersedes": c.get("supersedes_test_id"),
                            "workflow_status": c.get("workflow_status"), "end": c.get("end")}
    return out


def _problems() -> dict:
    return _cached("problems.json", lambda d: {p["id"]: p for p in d.get("problems") or [] if isinstance(p, dict) and p.get("id")}, default={})


def _exceptions() -> dict:
    return _cached("autoloop.json", lambda d: {str(e.get("n")): e for e in (d.get("exceptions") or {}).values() if isinstance(e, dict)}, default={})


def _cards() -> dict:
    return _cached("work_planning.json", _slim_cards, min_age=TTL, default={})


def _camps() -> dict:
    return _cached("campaigns.json", _slim_camps, default={})


def _test_rows() -> dict:
    return _cached("dash_cache.json", lambda d: {t["id"]: t for t in d.get("tests") or [] if isinstance(t, dict) and t.get("id")}, default={})


def _profiles() -> dict:
    return _cached("accounts.json", lambda d: {p["id"]: p for p in d.get("profiles") or [] if isinstance(p, dict) and p.get("id")}, default={})


# Agents-now rows (core/conquer_view.agents_now, shared 25 s cache there) refreshed in the background, at most once a minute
_ag = {"at": 0.0, "rows": None, "th": None}


def _agents_run():
    rows = {}
    try:
        import conquer_view as CV
        now = datetime.now(UTC)
        r, _ = CV._slowget("agents", lambda: CV.agents_now(now))
        rows = {x.get("key"): x for x in (r or {}).get("rows") or [] if isinstance(x, dict)}
    except Exception:  # noqa: BLE001  no strip = no "now" line, never an error
        rows = _ag["rows"] or {}
    _ag.update(rows=rows, at=time.time())


def _agents(wait: float = 2.0) -> dict:
    with _lock:
        th = _ag["th"]
        if time.time() - _ag["at"] > TTL and not (th and th.is_alive()):
            th = threading.Thread(target=_agents_run, daemon=True, name="dctx-agents")
            _ag["th"] = th
            th.start()
    if _ag["rows"] is None and th:
        th.join(wait)
    return _ag["rows"] or {}


_jobs_cache = {"at": 0.0, "v": None}
_CAMP_IN_JOB = re.compile(r"camp_?(\d{4})", re.I)


def _jobs() -> dict:
    """Bridge jobs of the last 14 days (READ-ONLY): {'by_id': {...}, 'by_test': {camp_00NN: [...]}}, 60 s."""
    if _jobs_cache["v"] is not None and time.time() - _jobs_cache["at"] < TTL:
        return _jobs_cache["v"]
    v = {"by_id": {}, "by_test": {}}
    if BRIDGE_DB.is_file():
        try:
            db = sqlite3.connect(f"file:{BRIDGE_DB}?mode=ro", uri=True, timeout=2)
            cut = time.time() - 14 * 86400
            rows = db.execute("SELECT job_id, state, created_at, updated_at, payload FROM jobs WHERE state != 'archived' AND updated_at >= ? "
                              "ORDER BY updated_at DESC LIMIT 500", (cut,)).fetchall()
            bad = [r[0] for r in rows if r[1] in ("blocked", "failed")]
            why = {}
            if bad:
                q = ",".join("?" * len(bad))
                for jid, data in db.execute(f"SELECT job_id, data FROM events WHERE job_id IN ({q}) AND kind IN ('blocked','failed') ORDER BY id", bad):
                    why[jid] = data
            db.close()
            for jid, state, created, updated, payload in rows:
                try:
                    p = json.loads(payload or "{}")
                except ValueError:
                    p = {}
                mt = p.get("marketing_test")
                tid = (mt.get("test_id") if isinstance(mt, dict) else mt) or (p.get("test_id") if p.get("test_id") not in ("None", None, "") else None)
                m = _CAMP_IN_JOB.search(jid)
                tid = tid or (f"camp_{m.group(1)}" if m else None)
                reason = ""
                if jid in why:
                    try:
                        d = json.loads(why[jid] or "{}")
                    except ValueError:
                        d = {}
                    reason = str(d.get("reason") or "")
                    det = re.sub(r"^#.*\n", "", str(d.get("details") or d.get("error") or d.get("note") or ""))
                    reason = (reason + ": " if reason and det else reason) + det
                j = {"id": jid, "state": state, "updated": updated, "created": created, "test_id": tid, "why": _cut(reason, 140),
                     "account": p.get("account")}
                v["by_id"][jid] = j
                if tid:
                    v["by_test"].setdefault(tid, []).append(j)
        except sqlite3.Error:
            pass
    _jobs_cache.update(at=time.time(), v=v)
    return v


def _job(jid: str) -> dict | None:
    j = _jobs()["by_id"].get(jid)
    if j or not BRIDGE_DB.is_file():
        return j
    try:   # older than 14 days: one direct read
        db = sqlite3.connect(f"file:{BRIDGE_DB}?mode=ro", uri=True, timeout=2)
        r = db.execute("SELECT job_id, state, updated_at FROM jobs WHERE job_id = ?", (jid,)).fetchone()
        db.close()
    except sqlite3.Error:
        return None
    return {"id": r[0], "state": r[1], "updated": r[2], "why": ""} if r else None


# ------------------------------------------------------------------------------------------------ text helpers
_CAMP = re.compile(r"\bcamp_0*(\d{1,4})\b")
_RIDTXT = re.compile(r"\s*\(?\brequest[_ ]id[: ]+[\w.:-]+\)?\.?", re.I)
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(@\"'])")
_NUM_PART = re.compile(r"(?:^|(?<=[.:;!?])\s+|\n\s*)\((\d)\)\s+")   # "(1) ..." at the start or after a sentence end
_SKIP_LINE = re.compile(r"^\s*(bottle-?neck|type|default|working on|why)\s*:", re.I)
_BOILER = re.compile(r"^Problem PB-[0-9A-F]+ \(Problems list[^)]*\)\.\s*Asked by [^.]*\.\s*", re.I)
_GENERIC = re.compile(r"gets this answer and acts on it|nothing else changes$", re.I)
_STOP = {"the", "and", "for", "with", "only", "both", "this", "that", "then", "our", "your", "you", "now", "all", "its", "from", "into",
         "enable", "enabled", "keep", "use", "run", "yes", "not", "one", "two", "new", "set", "turn", "start", "stop", "send", "make"}
STAGE = {"account_qualification": "Qualification", "stage_a": "Stage A", "usr_repair": "USR repair", "pvr_repair": "PVR repair",
         "production": "Production", "stage_b": "Stage B", "funnel": "Funnel"}
GATE = {"PASS": "passed", "BELOW_TARGET": "below target", "UNSCORED": "not scored yet", "FAIL": "failed"}


def _cut(s, n: int = 200) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[:n - 1].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def _tn(s) -> str:
    """camp_0017 -> Test 17 (the Tests tab's own names); request ids out."""
    return _RIDTXT.sub("", _CAMP.sub(lambda m: f"Test {int(m.group(1))}", str(s or "")))


def _ts(v):
    if not v:
        return None
    try:
        if isinstance(v, (int, float)):
            return datetime.fromtimestamp(v, UTC)
        s = str(v)
        if re.fullmatch(r"\d{4}-\d\d-\d\d", s):
            return datetime.fromisoformat(s + "T12:00:00+07:00")
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except ValueError:
        return None


def _day(v, fmt="%a %b %-d") -> str:
    d = _ts(v)
    return d.astimezone(ICT).strftime(fmt) if d else ""


def _today() -> date:
    return datetime.now(ICT).date()


def _dates_plain(s: str) -> str:
    """'by 2026-11-09' -> 'by Mon Nov 9'."""
    return re.sub(r"\b(\d{4}-\d\d-\d\d)\b", lambda m: _day(m.group(1)) or m.group(1), s)


def _words(s) -> set:
    return {w for w in re.findall(r"[a-z][a-z0-9]{2,}", str(s or "").lower()) if w not in _STOP}


def _facts(text: str) -> list:
    """The asker's details as one-fact lines: numbered parts '(1) .. (2) ..' stay whole; otherwise sentence by sentence."""
    t = _BOILER.sub("", str(text or "").strip())
    lines = [ln for ln in t.splitlines() if ln.strip() and not _SKIP_LINE.match(ln)]
    t = " ".join(lines)
    t = re.sub(r"^(Time: [^.]*\.\s*|Day: [^.]*\.\s*)+", "", re.sub(r"\s+", " ", t)).strip()
    t = re.sub(r"\s*Default:\s*[^.]*(\.|$)", " ", t).strip()
    if len(_NUM_PART.findall(t)) >= 2:
        parts = _num_parts(t)
    else:
        parts = [p.strip() for p in _SENT.split(t) if p.strip()]
    # owner-words citations ("Vincent 2026-10-29 07:09 ICT "...") are the rule's source, not a fact: kept in the full text only
    return [_tn(p) for p in parts if len(p) > 12 and not _CITE_ONLY.match(p)]


_CITE_ONLY = re.compile(r"^(Vincent|Elle|Owner|owner words)\b[^\"“]{0,60}\d{4}-\d\d-\d\d[^\"“]{0,40}[\"“]", re.I)


def _num_parts(t: str) -> list:
    t = re.sub(r"\s+", " ", t).strip()
    cuts = [m.start(1) - 1 for m in _NUM_PART.finditer(t)]
    out, prev = [], 0
    for c in cuts + [len(t)]:
        if t[prev:c].strip():
            out.append(t[prev:c].strip())
        prev = c
    return out


def _line(text, key="", url=None, source="server") -> dict:
    d = {"text": _cut(text, 230), "source": source}
    if key:
        d["k"] = key
    if url:
        d["url"] = url
    return d


# ------------------------------------------------------------------------------------------------ facts per thing
def _test_no(tid: str, rows: dict) -> str:
    r = rows.get(tid) or {}
    m = re.search(r"(\d+)$", tid or "")
    return r.get("no") or (f"Test {int(m.group(1))}" if m else str(tid))


def _test_lines(tid: str, rows: dict, camps: dict, profiles: dict, jobs: dict) -> list:
    r, c = rows.get(tid) or {}, camps.get(tid) or {}
    if not (r or c):
        return []
    no = _test_no(tid, rows)
    acct = r.get("account") or ""
    ph = _handle(r.get("profile_id") or c.get("profile_id"), profiles)
    if ph and (not acct or (acct in ph and len(ph) > len(acct))):   # '@scarlett.is.rosee (IG8)' says more than the handle alone
        acct = ph
    cl = r.get("cluster") or c.get("cluster") or {}
    cl_txt = " ".join(x for x in (cl.get("id"), cl.get("label")) if x)
    stage = STAGE.get(r.get("stage") or c.get("ofm_stage") or "", (r.get("stage") or c.get("ofm_stage") or "").replace("_", " "))
    status = r.get("status") or c.get("workflow_status") or ""
    start = _ts(c.get("start"))
    when = ""
    if start:
        n = (_today() - start.astimezone(ICT).date()).days + 1
        when = (f"day {n} (since {_day(start, '%b %-d')})" if status in ("running", "planned", "preparing") and n >= 1
                else f"started {_day(start, '%b %-d')}")
    head = " · ".join(x for x in (no, acct, cl_txt, f"{stage}{', ' + status if status else ''}", when) if x)
    out = [_line(head, "Test", DASH + "#tests")]
    res = []
    if r.get("usr") is not None:
        res.append(f"US share {float(r['usr']):.1f}%" + (f" (target {float(r['usr_target']):.0f}%)" if r.get("usr_target") else ""))
    if r.get("reach"):
        res.append(f"reach {float(r['reach']):,.0f}")
    if r.get("published") is not None and r.get("total") and status not in ("planned", "preparing"):
        res.append(f"{r['published']} of {r['total']} Reels posted")
    gate = GATE.get(r.get("gate") or "", "")
    txt = " · ".join(res)
    if gate:
        txt = (txt + " · " if txt else "") + gate
    if r.get("gate") == "UNSCORED" and r.get("reason"):
        txt += f": {str(r['reason']).rstrip('.')}"
    if r.get("next_label"):
        txt = (txt + ". " if txt else "") + f"Next step: {_caps(r['next_label'])}"
    if txt:
        out.append(_line(txt[:1].upper() + txt[1:], "Result"))
    js = jobs["by_test"].get(tid) or []
    if js:
        cnt = {}
        for j in js:
            cnt[j["state"]] = cnt.get(j["state"], 0) + 1
        word = {"completed": "done", "blocked": "blocked", "failed": "failed", "cancelled": "cancelled", "running": "running",
                "queued": "waiting", "claimed": "running", "offered": "offered"}
        parts = ", ".join(f"{n} {word.get(s, s)}" for s, n in sorted(cnt.items(), key=lambda x: -x[1]))
        last = js[0]
        tail = f"newest {last['id']} {word.get(last['state'], last['state'])} {_day(last['updated'], '%b %-d')}"
        if last["state"] in ("blocked", "failed") and last.get("why"):
            tail += f" ({last['why']})"
        out.append(_line(f"Bridge jobs, last 14 days: {len(js)} ({parts}); {tail}", "Jobs"))
    return out


def _caps(s) -> str:
    return re.sub(r"\b(ecs?|usr|pvr|rvs?)\b", lambda m: m.group(1).upper().replace("ECS", "ECs").replace("RVS", "RVs"), str(s or ""))


def _handle(pid, profiles: dict) -> str:
    p = profiles.get(pid) or {}
    if not p:
        return ""
    try:   # the dashboard's own short names (FB1, @handle (IG8))
        import conquer_view as CV
        h = CV._handle_of(pid, {"profiles": [p]})
        if h:
            return h
    except Exception:  # noqa: BLE001
        pass
    h = str(p.get("ig_handle") or "")
    if h:
        return h if h.startswith("@") else "@" + h
    m = re.search(r"@[\w.]+", str(p.get("label") or ""))
    return m.group(0) if m else str(p.get("label") or pid)


def _prev_test(tid: str, rows: dict, camps: dict) -> dict | None:
    prev = (camps.get(tid) or {}).get("supersedes")
    r = rows.get(prev) if prev else None
    if not r:
        return None
    bits = []
    if r.get("usr") is not None:
        bits.append(f"US share {float(r['usr']):.1f}%" + (f" vs {float(r['usr_target']):.0f}% target" if r.get("usr_target") else ""))
    if r.get("reach"):
        bits.append(f"reach {float(r['reach']):,.0f}")
    g = GATE.get(r.get("gate") or "", "")
    st = STAGE.get(r.get("stage") or "", r.get("stage") or "")
    txt = f"Came from {_test_no(prev, rows)} ({st}, {r.get('status') or g})" + (": " + ", ".join(bits) if bits else "")
    if r.get("next_label"):
        txt += f"; next step then: {_caps(r['next_label'])}"
    return _line(txt, "Before")


_NAMED_TEST = re.compile(r"\b(?:camp_0*(\d{1,4})|Test (\d{1,3}))\b")
_HANDLE = re.compile(r"@[a-z0-9_.]{3,40}[a-z0-9_]", re.I)


def _history(raw: dict, sibs: list) -> list:
    out = []
    hs = raw.get("history") or []
    n = int(raw.get("count") or 1)
    if n > 1:
        out.append(_line(f"Asked {n} times" + (f" (also for {', '.join(sibs)})" if sibs else ""), "History"))
    for h in hs:
        a, at = h.get("action"), _day(h.get("at"), "%b %-d")
        note = _cut(_tn(h.get("note") or ""), 120)
        if a == "park":
            out.append(_line(f"Parked {at}" + (f": {note}" if note else ""), "History"))
        elif a == "bump":
            out.append(_line(f"Fresh evidence {at}: {note}", "History"))
        elif a == "reassign":
            who = {"coo": "Elle", "ceo": "Vincent"}.get(h.get("owner"), h.get("owner") or "")
            out.append(_line(f"Moved to {who} by {_check_name(h.get('by'))} {at}", "History"))
        elif a == "note" and note:
            out.append(_line(f"Note {at}: {note}", "History"))
        elif a == "reopen":
            out.append(_line(f"Reopened {at}" + (f": {note}" if note else ""), "History"))
    return out


# ------------------------------------------------------------------------------------------------ answers
def _answers(it: dict, raw: dict, owner: dict) -> tuple[list, int]:
    opts = it.get("options") or []
    labels = [str(o.get("label") or "") for o in opts]
    norm = lambda s: re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()   # noqa: E731
    lab_n = [norm(x) for x in labels]
    marked = [i for i, x in enumerate(labels) if re.search(r"\(\s*recommended\s*\)", x, re.I)]
    picked = next((i for i, o in enumerate(opts) if o.get("recommended")), None)
    rec_i = marked[0] if marked else picked
    rec_txt = str(it.get("recommendation") or raw.get("recommendation") or "").strip()
    details = str(raw.get("details") or "")
    parts = {}
    if len(_NUM_PART.findall(details)) >= 2:
        for p in _num_parts(details):
            m = re.match(r"\((\d)\)\s+(.*)", p)
            if m:
                parts[m.group(1)] = m.group(2)
    out, gaps = [], 0
    for i, o in enumerate(opts):
        ch = str(o.get("changes") or "").strip()
        src = "bot"
        if o.get("action"):            # Done / Tomorrow / Mark done / Reply: the system's own paths, always specific
            src = "system"
        elif _GENERIC.search(ch) or (ch and norm(ch) in [x for j, x in enumerate(lab_n) if j != i]):
            ch, src = "", "none"
        elif ch and i != rec_i and picked is not None and i == picked and rec_i != picked:
            ch, src = "", "none"       # the recommendation's effect was attached to the wrong answer
        if src == "none" and re.search(r"\b(something else|other|reply|my own)\b", labels[i], re.I):
            ch, src = f"You type your own answer; {owner['name']} acts on your words", "system"
        if src == "none" and re.fullmatch(r"(keep (it |them |both |all )?(off|as is|paused|held)|no|not now|do nothing)\b.*", labels[i].strip(), re.I):
            ch, src = "Nothing starts or changes; things stay as they are now", "derived"
        if src == "none" and parts:    # the matching numbered part of the asker's details
            lw = _words(labels[i])
            scored = sorted(((len(lw & _words(t)) / max(1, len(lw)), k) for k, t in parts.items()), reverse=True)
            best = [k for sc, k in scored if sc >= 0.5 and sc >= scored[0][0] - 0.01]
            if re.search(r"\bboth\b|\ball\b", labels[i], re.I) and len(parts) >= 2:
                best = sorted(parts)
            if best:
                ch = " + ".join(f"({k}) " + _cut(parts[k], 150 if len(best) > 1 else 220) for k in best)
                src = "details"
        if src == "none" and not o.get("action"):
            gaps += 1
        row = {"i": o.get("i", i), "does": _cut(_tn(ch), 260) if ch else "", "source": src, "recommended": i == rec_i}
        if i == rec_i and rec_txt and norm(rec_txt) != norm(ch):
            row["why"] = _cut(_tn(re.sub(r"^\s*(yes|recommend(ed)?|i recommend)[:,]?\s*", "", rec_txt, flags=re.I)), 220)
        out.append(row)
    return out, gaps


# ------------------------------------------------------------------------------------------------ the context
def _raw_for(it: dict) -> dict:
    via, key = it.get("answer_via"), str(it.get("key") or "")
    if via == "card":
        return dict(_cards().get(key) or {})
    if via == "exception" or key.startswith("ex-"):
        e = _exceptions().get(key[3:]) or {}
        tid = e.get("test_id") if e.get("test_id") not in ("-", None) else None
        return {"raised_by": e.get("raised_by") or "Autopilot planner", "details": str(e.get("why") or ""), "title": e.get("question"),
                "links": {"test_id": tid} if tid else {}, "created_at": e.get("since"), "recommendation": e.get("recommendation") or ""}
    return dict(_problems().get(key) or {})


def build(it: dict, role: str | None = None, raw: dict | None = None) -> dict:
    raw = _raw_for(it) if raw is None else raw
    owner = owner_of(it, raw)
    rows, camps, profiles, jobs = _test_rows(), _camps(), _profiles(), _jobs()
    links = dict(raw.get("links") or {})
    lref = (it.get("link") or {}).get("ref")
    if lref and str(lref).startswith("camp_"):
        links.setdefault("test_id", lref)
    details = str(raw.get("details") or "")
    text_all = " ".join(str(x or "") for x in (raw.get("title") or it.get("title"), details))
    working, led, ulinks = [], [], []

    # 1) the asker's own "Working on:" / "Why:" lines win
    m = re.search(r"(?im)^\s*working on\s*:\s*(.+)$", details)
    if m:
        working.append(_line(_tn(m.group(1)), "Bot", source="bot"))
    m = re.search(r"(?im)^\s*why\s*:\s*(.+)$", details)
    if m:
        led.append(_line(_tn(m.group(1)), "Bot", source="bot"))

    # 2) the Test (linked, else named in the question), its result and jobs
    tests = []
    if links.get("test_id"):
        tests.append(links["test_id"])
    for a, b in _NAMED_TEST.findall(text_all):
        t = f"camp_{int(a or b):04d}"
        r0 = rows.get(t) or {}
        named = bool(a) or r0.get("status") in ("running", "planned", "preparing") or (
            r0.get("account") and str(r0["account"]).lower() in text_all.lower())   # "Test 6" in prose can mean six Reels
        if t not in tests and named and (t in rows or t in camps):
            tests.append(t)
    if not tests:   # a cluster/vertical named in the title ("New creator handles for C5 / V-1"): the running Test(s) of that cluster
        for cl in dict.fromkeys(re.findall(r"\b(V-\d{1,3}|N?C\d{1,3})\b", str(raw.get("title") or it.get("title") or ""))):
            for t, r0 in rows.items():
                if (r0.get("cluster") or {}).get("id") == cl and r0.get("status") in ("running", "planned", "preparing") and t not in tests:
                    tests.append(t)
    for t in tests[:2]:
        working += _test_lines(t, rows, camps, profiles, jobs)
        pv = _prev_test(t, rows, camps)
        if pv:
            led.append(pv)
    if tests:
        ulinks.append({"label": f"Open {_test_no(tests[0], rows)} in Tests", "url": DASH + "#tests"})

    # 3) a linked bridge job / EC
    if links.get("job_id"):
        j = _job(str(links["job_id"]))
        if j:
            working.append(_line(f"Bridge job {j['id']}: {j['state']}" + (f" ({j['why']})" if j.get("why") else "")
                                 + (f", updated {_day(j['updated'], '%b %-d %H:%M')}" if j.get("updated") else ""), "Job"))
    if links.get("ec_id"):
        ec = str(links["ec_id"])
        for t in tests or list(rows):
            for e in (rows.get(t) or {}).get("ecs") or []:
                if e.get("id") == ec:
                    rv = next((r for r in reversed(e.get("rvs") or []) if r.get("url")), None)
                    working.append(_line(f"EC {e.get('short') or ec}: {e.get('title') or ''}".strip(" :")
                                         + (f" · US share {float(e['usr']):.1f}%" if e.get("usr") is not None else ""), "EC",
                                         rv.get("url") if rv else None))
                    if rv:
                        ulinks.append({"label": f"Watch the {e.get('short') or 'EC'} Reel", "url": rv["url"]})
                    break

    # 4) the board card behind it (open ones), the same ask for other accounts, the account
    cards = None
    for ck in (links.get("weekly_task_id"),):
        if ck and it.get("answer_via") != "card":
            cards = cards if cards is not None else _cards()
            c = cards.get(ck) or {}
            if c and c.get("status") not in ("done", "cancelled"):
                working.append(_line(f"On the board: {_tn(c.get('title'))} · {str(c.get('status') or '').replace('_', ' ')}"
                                     + (f" · due {_day(c.get('scheduled_date'))}" if c.get("scheduled_date") else ""), "Card"))
    sibs = []
    for a in raw.get("also") or []:
        al = a.get("links") or {}
        m2 = re.search(r"\b(IG ?\d+|FB ?\d+)\b", str(a.get("title") or ""), re.I)
        nm = (m2.group(1).replace(" ", "").upper() if m2 else _handle(al.get("profile_id"), profiles)) or ""
        if al.get("test_id"):
            nm += f" ({_test_no(al['test_id'], rows)})"
        if nm and nm not in sibs:
            sibs.append(nm.strip())
    if sibs:
        working.append(_line(f"Same ask also covers: {', '.join(sibs)}", "Also"))
    if links.get("profile_id") and not tests:
        p = _profiles().get(links["profile_id"]) or {}
        if p:
            working.append(_line(f"Account {_handle(links['profile_id'], profiles)}" + (" · archived" if str(p.get("archived")).lower() == "true" else ""), "Account"))
    elif not tests:
        hs = list(dict.fromkeys(_HANDLE.findall(text_all)))[:2]
        if hs:
            working.append(_line(f"Account{'s' if len(hs) > 1 else ''} named: {', '.join(hs)}", "Account"))

    # 5) what the asker (and anyone waiting on this) is doing right now
    ag = _agents()
    bot_id = owner.get("id")
    row = ag.get(bot_id) if bot_id else None
    now_lines = []
    if row:
        who = BOTS.get(bot_id, row.get("label") or bot_id)
        did = row.get("last_text")
        nxt = row.get("next_text")
        when = str(row.get("last_ict") or "")
        today = datetime.now(ICT).strftime("%a %b %-d ")
        when = when[len(today):] if when.startswith(today) else re.sub(r"^\w{3} ", "", when)
        txt = f"{who} now: {str(row.get('word') or '').lower() or 'no data'}"
        if did:
            txt += f" · last: {_cut(_tn(did), 80)}" + (f" ({when})" if when else "")
        if nxt and not nxt.startswith("Nothing queued"):
            txt += f" · next: {_cut(_tn(nxt), 60)}"
        now_lines.append(_line(txt, "Now"))
    title_key = re.sub(r"[^a-z0-9]+", " ", str(it.get("title") or "").lower()).strip()[:36]
    if len(title_key) >= 16:
        for k, r in ag.items():
            if k == bot_id:
                continue
            for fld in ("next_text", "last_text"):
                t = re.sub(r"[^a-z0-9]+", " ", str(r.get(fld) or "").lower())
                if title_key in t:
                    now_lines.insert(0, _line(f"{BOTS.get(k, r.get('label') or k)}: {_cut(_tn(r.get(fld)), 150)}", "Waiting"))
                    break
    # order: the bot's own line, the Test + its result, who waits on this / what the asker does now, then the rest
    head = [w for w in working if w.get("k") in ("Bot", "Test", "Result", "Job", "EC")]
    rest = [w for w in working if w not in head]
    working = head[:3] + now_lines + head[3:] + rest

    # 6) what led here: the asker's own facts, then the history and since-when
    facts = _facts(details)
    for f in facts:
        led.append(_line(f, "", source="bot"))
    led += _history(raw, sibs)
    created = raw.get("source_at") if str(raw.get("source_at") or "")[:4] > "2000" else raw.get("created_at")
    since = _day(created, "%a %b %-d") if created else ""
    age_d = (datetime.now(UTC) - _ts(created)).days if _ts(created) else None

    # 7) answers, the default, links, gaps
    answers, no_effect = _answers(it, raw, owner)
    dflt = str(it.get("default") or "")
    if_no = _dates_plain(_tn(re.sub(r"^\s*Default:\s*", "", dflt))).strip() if dflt else ""
    if_no = if_no[:1].upper() + if_no[1:]
    if it.get("answer_via") == "card":
        ulinks.append({"label": "Open the War Room", "url": DASH + "#day"})
    if it.get("decision_type") == "money":
        ulinks.append({"label": "Spend page", "url": DASH + "#money/spend"})
    if re.search(r"\b(review|remake|approve (the )?reel)\b", text_all, re.I):
        ulinks.append({"label": "Reels Review", "url": REVIEW})
    links_out = []
    for l in ulinks:
        if l["label"] not in {x["label"] for x in links_out}:
            links_out.append(l)
    gaps = []
    nm = owner["name"] if owner["kind"] == "bot" or owner["name"].lower().endswith("check") else f"The {owner['name']} check"
    no_details = len(details.strip()) < 12
    if not working or all(w.get("k") in ("Now", "Waiting") for w in working):
        gaps.append("what it is working on")
    if no_effect:
        gaps.append(f"what {no_effect} of {len(answers)} answers change" if len(answers) > 1 else "what this answer changes")
    gaps_text = (f"{nm} gave no details" + (f" (also missing: {'; '.join(gaps)})" if gaps else "") if no_details
                 else (f"{nm} did not say: " + "; ".join(gaps)) if gaps else "")
    if no_details:
        gaps.insert(0, "the bot gave no details")
    full_hist = [f"{h.get('at_ict') or ''} {h.get('line') or ''}".strip() for h in it.get("history") or []]
    return {"rule": RULE, "working_on": working[:8], "led_here": led[:10], "since": since,
            "age_days": age_d, "answers": answers, "if_no_answer": if_no, "links": links_out[:3],
            "gaps": gaps, "gaps_text": gaps_text, "show": SHOW,
            "full": {"details": _cut(_tn(details), 4000), "history": full_hist[-6:]}}


# ------------------------------------------------------------------------------------------------ public: list hook + cache
_items: dict = {}


def _sig(it: dict) -> str:
    keep = {k: it.get(k) for k in ("key", "title", "bot", "what_happened", "options", "default", "history", "link", "recommendation",
                                   "decision_type", "answer_via")}
    return hashlib.sha1(json.dumps(keep, sort_keys=True, default=str).encode()).hexdigest()[:16]


def fields(it: dict, role: str | None = None) -> dict:
    """{'owner': ..., 'context': ...} for one Inbox item; never raises (a failure = owner from the item, no context)."""
    try:
        k = (role, str(it.get("key")))
        sig = _sig(it)
        with _lock:
            hit = _items.get(k)
        if hit and hit[0] == sig and time.time() - hit[1] < TTL:
            return hit[2]
        raw = _raw_for(it)
        out = {"owner": owner_of(it, raw), "context": build(it, role, raw)}
        with _lock:
            _items[k] = (sig, time.time(), out)
            if len(_items) > 400:
                for kk in sorted(_items, key=lambda x: _items[x][1])[:200]:
                    _items.pop(kk, None)
        return out
    except Exception as exc:  # noqa: BLE001  the list never breaks on context
        return {"owner": {"name": str(it.get("bot") or "a bot"), "kind": "bot", "id": None, "handled_by": None},
                "context": {"rule": RULE, "error": f"{type(exc).__name__}: {str(exc)[:120]}", "working_on": [], "led_here": [],
                            "answers": [], "gaps": [], "links": []}}


# ------------------------------------------------------------------------------------------------ completeness (needs_you.missing)
_WORK_LINE = re.compile(r"\bworking on\s*:", re.I)
_WHY_LINE = re.compile(r"(?im)^\s*why\s*:|\bbecause\b")
_NAMED = re.compile(r"\b(camp_\d{3,4}|test \d{1,3}|job-[\w-]{6,}|EC-?[\w-]*\d+|wp_[0-9a-f]{8,}|PB-[0-9A-F]{6,}|IG ?\d{1,2}|FB ?\d|"
                    r"V-\d{1,3}|N?C\d{1,3}|RV\d+|stage [ab]|production|qualification)\b|@[\w.]{3,}", re.I)


def missing_context(p: dict) -> list:
    """What a NEW bot question lacks for R-DECISION-CONTEXT ([] = fine). Questions logged before CONTEXT_FROM, automatic checks
    and board cards (no created_at here) are never sent back for this."""
    created = str(p.get("source_at") or p.get("created_at") or "")
    if not created or created < CONTEXT_FROM:
        return []
    if owner_of({"bot": p.get("raised_by")}, p).get("kind") != "bot":
        return []
    det = str(p.get("details") or "")
    text = " ".join(str(x or "") for x in (p.get("title"), det))
    links = p.get("links") or {}
    out = []
    if not (_WORK_LINE.search(det) or any(links.get(k) for k in ("test_id", "job_id", "ec_id", "profile_id", "weekly_task_id", "exception_n"))
            or _NAMED.search(text)):
        out.append("what you are working on (a 'Working on:' line: the job, Test, EC or card this question came from)")
    body = " ".join(ln for ln in det.splitlines() if not _SKIP_LINE.match(ln) or re.match(r"\s*why\s*:", ln, re.I))
    sentences = [s for s in _SENT.split(re.sub(r"\s+", " ", body).strip()) if len(s.strip()) > 8]
    if not (_WHY_LINE.search(det) or (len(sentences) >= 2 and len(body.strip()) >= 80)):
        out.append("why (a 'Why:' line: the facts and numbers that led here, and since when)")
    return out


if __name__ == "__main__":   # read-only check on the live items: python -m core.decision_context [ceo|coo] [key]
    import sys
    sys.path.insert(0, str(ROOT / "core"))
    import inbox as IB
    roles = [sys.argv[1]] if len(sys.argv) > 1 and sys.argv[1] in ("ceo", "coo") else ["ceo", "coo"]
    want = sys.argv[2] if len(sys.argv) > 2 else None
    for role in roles:
        t0 = time.time()
        items = IB.build(role)["items"]
        t1 = time.time()
        for i in items:
            if want and i["key"] != want:
                continue
            f = fields(i, role)
            print(json.dumps({"key": i["key"], "level": i.get("level"), "title": i["title"], **f}, ensure_ascii=False, indent=1))
        t2 = time.time()
        for i in items:
            fields(i, role)
        print(f"# {role}: {len(items)} items · inbox build {int((t1 - t0) * 1000)} ms · context cold {int((t2 - t1) * 1000)} ms · "
              f"warm {int((time.time() - t2) * 1000)} ms", file=sys.stderr)
