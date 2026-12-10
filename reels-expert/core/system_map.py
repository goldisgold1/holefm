"""v227 System map (task_v227; Vincent 2026-10-28 23:04 ICT "Ok good now implement what is necessary so this work", about the
full 11-section system flowchart he approved "Ok good"). UNPINNED.

Every node and arrow of the approved chart, each with a live check against the real hole.fm data / timers / tools / skills:
  status  working | broken | hold | vincent   (+ waiting=True: the part works, its input has not arrived yet)
The timer (reels-system-map.timer, 5 min, root) writes state/system_map.json; the dashboard tab "System map" (/api/system-map)
and the MCP read tool marketing_system_map read that snapshot. `cards` keeps one Weekly-work card per open problem that needs a
person or an owning bot (created once, closed by itself when the node turns working). Read only otherwise: it never changes a
rule, cap, hold, switch, login, mapping or Brand Core.
  python3 core/system_map.py [build|run|cards [--dry]|show]
Loops audit 2026-11-08 (PC Claude; Vincent: "we need to audit our loops if it cover every steps of our business and who in charge
of what rn"): every node also carries `ran` = did its loop actually RUN inside its window (last wake / ack from state/wake_items.json,
timer runs, OpenBot routine failures pushed to state/system_tracker_ext.json), not only "the code exists". A working check whose loop
has not run shows broken ("NOT RUNNING"); `check_status` keeps the code check (map cards use it). Stage B = Production (Vincent Nov 8
"Stage B is production btw"); the Grok, Warmup-bot and $20K-goal texts are gone (R-NO-GROK, R-WARMUP, R-GOAL).
"""
from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(os.environ.get("SM_ROOT") or Path(__file__).resolve().parents[1])
STATE = Path(os.environ.get("SM_STATE_DIR") or ROOT / "state")
SNAP = STATE / "system_map.json"
CARDS = STATE / "system_map_cards.json"
SKILLS = Path(os.environ.get("SM_SKILLS") or "/opt/hole-mcp/skills/files")
TOOLS = Path(os.environ.get("SM_TOOLS") or "/opt/hole-mcp/current/planning_candidate/tools.py")
COORD = Path("/root/fm_coord/log.txt")
SEV = {"broken": 3, "vincent": 2, "hold": 1, "working": 0}
WORDS = ('Vincent 2026-10-28 23:04 ICT "Ok good now implement what is necessary so this work" (the 11-section flowchart,'
         ' approved "Ok good"; task_v227)')

sys.path.insert(0, str(ROOT / "core"))
sys.path.insert(0, str(ROOT))


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(s):
    if not s:
        return None
    try:
        if isinstance(s, (int, float)):
            return datetime.fromtimestamp(float(s), timezone.utc)
        s = str(s).strip().replace("Z", "+00:00")
        d = datetime.fromisoformat(s)
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _ago(dt):
    if not dt:
        return "never"
    h = (_now() - dt).total_seconds() / 3600
    return f"{int(h * 60)} min ago" if h < 1 else f"{h:.0f} h ago" if h < 48 else f"{h / 24:.0f} d ago"


class Ctx:
    """Cached readers. Every probe goes through these, so a missing file is a finding, never a crash."""

    def __init__(self):
        self._j, self._t, self._md = {}, {}, None
        self.used = set()
        self.ny = datetime.now(_tz("America/New_York"))

    def j(self, name):
        self.used.add("live")
        if name not in self._j:
            try:
                self._j[name] = json.loads((STATE / name).read_text(encoding="utf-8"))
            except Exception:
                self._j[name] = {}
        return self._j[name]

    def age_h(self, name):
        self.used.add("live")
        try:
            return (time.time() - (STATE / name).stat().st_mtime) / 3600
        except OSError:
            return None

    def text(self, path):
        p = Path(path)
        if p not in self._t:
            try:
                self._t[p] = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                self._t[p] = ""
        return self._t[p]

    def code(self, rel, token):
        self.used.add("code")
        return token in self.text(ROOT / rel)

    def skill(self, name, token):
        self.used.add("code")
        return token.lower() in self.text(SKILLS / name).lower()

    def tool(self, name):
        self.used.add("code")
        ext = TOOLS.parents[1] / "hole_mcp" / "extended.py"
        return f'Tool("{name}"' in self.text(TOOLS) or f'"{name}"' in self.text(ext)

    def unit(self, unit):
        """(active, last trigger datetime or None, last result) for a .timer (or its .service)."""
        self.used.add("live")
        try:
            out = subprocess.run(["systemctl", "show", unit, "-p", "ActiveState", "-p", "LastTriggerUSec", "--no-pager"],
                                 capture_output=True, text=True, timeout=10).stdout
            kv = dict(x.split("=", 1) for x in out.splitlines() if "=" in x)
            last = None
            m = re.search(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)", kv.get("LastTriggerUSec", ""))
            if m:
                last = datetime.fromtimestamp(time.mktime(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")), timezone.utc)
            svc = unit.replace(".timer", ".service")
            res = subprocess.run(["systemctl", "show", svc, "-p", "Result", "--value", "--no-pager"],
                                 capture_output=True, text=True, timeout=10).stdout.strip()
            return kv.get("ActiveState") == "active", last, res
        except Exception:
            return False, None, "unknown"

    def tasks(self):
        t = self.j("work_planning.json").get("tasks") or []
        return list(t.values()) if isinstance(t, dict) else t

    def checkin(self, owner, pattern):
        """Latest date of a Grok routine check-in card 'Routine check-in: <name> (<YYYY-MM-DD>)' (grok-team-rules v185)."""
        best = None
        rx = re.compile(r"Routine check-in: (.+) \((\d{4}-\d\d-\d\d)\)")
        rx2 = re.compile(r"(.+?) \(?(\d{4}-\d\d-\d\d)\)?$")   # [Coder 2026-11-03, Vincent OK] "Daily brief 2026-11-03" written via the MCP: counts when DONE
        for x in self.tasks():
            m = rx.match(x.get("title") or "")
            if not m and x.get("status") == "done":
                m = rx2.match(x.get("title") or "")
            if m and (owner is None or x.get("owner") == owner) and re.search(pattern, m.group(1), re.I):
                best = max(best or "", m.group(2))
        return best

    def last_write(self, bot):
        """Latest board write by a Grok bot (history request_id grok-<bot>-...)."""
        best = None
        for x in self.tasks():
            for h in x.get("history") or []:
                if str(h.get("request_id") or "").startswith((f"grok-{bot}-",) + (("cos2-",) if bot == "chief" else ())):   # [Coder 2026-11-03, Vincent OK] COS Secretary 2 writes cos2-...
                    best = max(best or "", str(h.get("at") or ""))
        return _parse(best)

    def open_card(self, *words):
        for x in self.tasks():
            if x.get("status") in ("done", "cancelled"):
                continue
            t = (x.get("title") or "").lower()
            if all(w.lower() in t for w in words):
                return x
        return None

    def md(self):
        self.used.add("live")
        if self._md is None:
            try:
                import market_desire as M
                self._md = M.overview()
            except Exception as exc:
                self._md = {"error": str(exc)[:200]}
        return self._md


def _tz(name):
    from zoneinfo import ZoneInfo
    return ZoneInfo(name)


def ok(t, waiting=False):
    return {"status": "working", "text": t, "waiting": waiting}


def bad(t):
    return {"status": "broken", "text": t}


def held(t):
    return {"status": "hold", "text": t}


def vin(t):
    return {"status": "vincent", "text": t}


def _days_since(date_s, ny):
    if not date_s:
        return None
    try:
        return (ny.date() - datetime.strptime(date_s, "%Y-%m-%d").date()).days
    except ValueError:
        return None


def _routine(C, owner, pattern, max_days, label):
    d = C.checkin(owner, pattern)
    n = _days_since(d, C.ny)
    if n is not None and n <= max_days:
        return ok(f"{label}: last check-in {d}")
    return bad(f"{label}: no routine check-in card" + (f" since {d}" if d else " yet") +
               f" (expected within {max_days} d; owner {owner})")


def _timer(C, unit, max_h, label):
    act, last, res = C.unit(unit)
    if not act:
        return bad(f"{label}: {unit} not active")
    if last and (_now() - last).total_seconds() / 3600 > max_h:
        return bad(f"{label}: {unit} last ran {_ago(last)}")
    if res not in ("success", "", "unknown"):
        return bad(f"{label}: {unit} last result {res}")
    return ok(f"{label}: {unit} ran {_ago(last)}")


# ------------------------------------------------------------------------------------------------ node probes
def p1(C):
    ok_ = C.j("goals.json").get("okrs") or {}
    nxt = (C.ny.replace(day=1) + timedelta(days=32)).strftime("%Y-%m")
    cur = C.ny.strftime("%Y-%m")
    have = [k for k in (cur, nxt) if k in ok_]
    if cur not in ok_:
        return bad(f"no OKR for {cur} on the Goals page")
    objs = ok_.get(nxt) or ok_.get(cur) or {}
    n = len(objs.get("objectives") or []) if isinstance(objs, dict) else len(objs or [])
    return ok(f"OKRs set for {', '.join(have)} ({n} objectives in {have[-1]})")


def p2(C):
    a = C.age_h("goals_cache.json")
    if a is None or a > 3:
        return bad(f"weekly targets not recomputed ({'missing' if a is None else f'{a:.0f} h old'}; reels-read-sync hourly)")
    return ok(f"weekly targets computed {a * 60:.0f} min ago (goals.view, hourly)")


def _week_view(C):
    v = C.j("goals_cache.json").get("views") or {}
    if not v:
        return None
    x = v[sorted(v)[-1]]
    return x[1] if isinstance(x, list) and len(x) > 1 else x


def _p3_old(C):
    w = _week_view(C)
    if not isinstance(w, dict):
        return bad("no pace check in goals_cache.json")
    rows = (w.get("output") or []) + (w.get("key_results") or [])
    behind = [r.get("label") or r.get("metric") for r in rows if r.get("status") == "behind"]
    return ok(f"week {w.get('week', {}).get('start')}: {len(behind)} behind of {len(rows)}"
              + (f" ({', '.join(str(b) for b in behind[:3])})" if behind else ""))


def _ritual(C, rid, pat, days, label):
    """v226 weekly_loop ritual card (done = it ran) or a routine check-in: either counts. Reuses v226, builds nothing new."""
    link = None
    try:
        import weekly_loop as WL
        link = next((x for x in WL.chain()["links"] if x["id"] == rid), None)
    except Exception:
        pass
    r = _routine(C, "chief", pat, days, label)
    if r["status"] == "working" or not link:
        return r
    if link["status"] == "ok":
        return ok(f"{label}: {link['evidence']} (v226 ritual card)")
    if link["status"] == "waiting":
        return ok(f"{label}: not due yet ({link.get('due_at')})", waiting=True)
    return bad(f"{label}: v226 ritual {link['status']}: {link['evidence']}")


def p4(C):
    return _ritual(C, "friday_plan", r"friday plan", 8, "Friday plan 15:00 NY (Chief of Staff)")


def _p5_old(C):
    t = C.tasks()
    open_ = [x for x in t if x.get("status") not in ("done", "cancelled")]
    no_owner = [x for x in open_ if not x.get("owner")]
    a = C.age_h("work_planning.json")
    if no_owner:
        return bad(f"{len(no_owner)} open tasks without an owner")
    by = {}
    for x in open_:
        by[x.get("status")] = by.get(x.get("status"), 0) + 1
    return ok("board: " + ", ".join(f"{k} {v}" for k, v in sorted(by.items())) + f"; updated {a:.0f} h ago")


def p6(C):
    return _routine(C, "chief", r"daily brief", 1, "Daily brief 08:00 NY (Chief of Staff)")


def p7(C):
    g = C.j("goals_cache.json")
    monday = (C.ny.date() - timedelta(days=C.ny.weekday())).isoformat()
    pushed = g.get("pushed_week") == monday
    r = _ritual(C, "monday_report", r"monday report|weekly report", 7, "Monday report 09:00 NY (Chief of Staff)")
    if r["status"] != "working":
        r["text"] += f"; server Monday push {'sent' if pushed else 'not sent'} for {monday}"
    return r


def m1(C):
    """C-LH23 (cleanup-1202, staged by sourcing2-1202): the scraper box reads the Sourcing store (state/sourcing.json, core/sourcing),
    the one list of watched creators, and the competitor-scraping switch; never research_workspace.json (the old watchlist,
    retired with the Add-sources box Nov 7). Switched off (Vincent Dec 1: monthly rounds + triggers only) = hold, never broken."""
    hs = C.j("sourcing.json").get("handles") or {}
    live = [r for r in (hs.values() if isinstance(hs, dict) else hs)
            if isinstance(r, dict) and not r.get("removed_at") and r.get("status") != "suggested"]
    last = max((_parse(r.get("last_scrape")) for r in live if r.get("last_scrape")), default=None)
    run = (C.j("sourcing.json").get("scraper") or {}).get("last_run_at")
    try:
        import apify_intake as _AI   # the competitor-scraping off switch, read from the same state folder as this map
        scrape_on = _AI.scrape_on(STATE)
    except Exception:  # noqa: BLE001
        scrape_on = None
    if scrape_on is False:
        return held(f"competitor scraping is switched off (Dec 1, monthly rounds + triggers only); {len(live)} creators watched, "
                    f"last read {_ago(last)}")
    if not last or (_now() - last).days > 5:
        return bad(f"creator reads last {_ago(last)} ({len(live)} creators watched; scraper run {_ago(_parse(run))})")
    return ok(f"{len(live)} creators watched, last read {_ago(last)}")


def _market_owned(C) -> bool:
    return (C.j("market_owner.json") or {}).get("owner") == "market"


def _market_card_hold(C) -> tuple[bool, str]:
    mb = C.j("market_bot.json") or {}
    if mb.get("on", True) is False:
        return True, "Market bot is switched off (state/market_bot.json)"
    if mb.get("hold_while_gate_closed", True) is False:
        return False, ""
    try:
        import positioning_gold as _PG
        g = _PG.gate_pure((C.j("positioning_gold.json") or {}).get("checks") or {})
        if g.get("counting") is True:
            return False, ""
        return True, g.get("why") or "gold check under the bar"
    except Exception as exc:  # noqa: BLE001
        return True, f"gold check unreadable ({type(exc).__name__})"


def m2(C):
    if not _market_owned(C):
        md = C.md()
        if "error" in md:
            return bad("market_desire overview failed: " + md["error"])
        c = md.get("competitors") or {}
        rc, pr = c.get("read_current", 0), c.get("processable", 0)
        if pr and not rc:
            return bad(f"Analyst competitor ICP + POS reads: 0 of {pr} processable done")
        reads = C.j("market_desire.json").get("reads") or {}
        reads = list(reads.values()) if isinstance(reads, dict) else reads
        stamps = [d for d in (_parse(r.get("saved_at") or r.get("read_at") or r.get("at") or r.get("updated_at")) for r in reads if isinstance(r, dict)) if d]
        newest = max(stamps) if stamps else None
        if pr and rc < pr and newest and (_now() - newest).days > 14:
            return bad(f"Analyst competitor reads: {rc} of {pr} current, newest {newest.date()}: Monday Routine C reads up to 5 due")
        return ok(f"Analyst competitor reads: {rc} of {pr} processable current" + (f", newest {newest.date()}" if newest else ""))

    md_raw = C.j("market_desire.json")
    if not md_raw and not (STATE / "market_desire.json").exists():
        return bad("market_desire.json missing/unreadable")
    cards = ((md_raw.get("market") or {}).get("cards") or {}) if isinstance(md_raw, dict) else {}
    hs = C.j("sourcing.json").get("handles") or {}
    active = {str(k).strip().lstrip("@").lower() for k, r in (hs.items() if isinstance(hs, dict) else [])
              if isinstance(r, dict) and not r.get("removed_at") and r.get("status") != "suggested"}
    card_handles = {str(h).strip().lstrip("@").lower() for h, c in cards.items() if isinstance(c, dict)}
    total_cards = len(card_handles)
    v3 = sum(1 for c in cards.values() if isinstance(c, dict) and (c.get("v") or 1) >= 3)
    v2 = sum(1 for c in cards.values() if isinstance(c, dict) and c.get("v") == 2)
    newest = max((d for d in (_parse(c.get("at")) for c in cards.values() if isinstance(c, dict)) if d), default=None)
    covered = len(active & card_handles) if active else total_cards
    scope_lbl = f"{covered}/{len(active)} watched" if active else f"{total_cards} cards"
    detail = f"{scope_lbl} ({v3} v3, {v2} v2" + (f", newest {newest.date()}" if newest else "") + ")"

    is_held, hold_why = _market_card_hold(C)
    if is_held:
        return held(f"Market bot holds new cards ({hold_why}); {detail}")

    if (active and covered == 0) or (not active and total_cards == 0):
        return bad(f"Market bot competitor cards: 0 of {len(active)} watched creators done")

    items = C.j("wake_items.json").get("items") or {}
    items = list(items.values()) if isinstance(items, dict) else items
    now = _now()
    stuck = []
    for it in items:
        if not isinstance(it, dict) or it.get("bot") != "market" or it.get("event") != "market_competitor":
            continue
        st = it.get("state")
        if st == "failed":
            stuck.append(it)
        elif st in ("ready", "queued"):
            ts = _parse(it.get("updated_at") or it.get("created_at"))
            if ts and (now - ts).total_seconds() > 48 * 3600:
                stuck.append(it)
    if stuck:
        return bad(f"Market bot competitor cards behind ({len(stuck)} failed/stalled >48 h); {detail}")
    return ok(f"Market bot competitor cards: {detail}")


def m3(C):
    md = C.md()
    b = md.get("bank") or {}
    if b.get("state") == "approved":
        return ok(f"desire bank v{(b.get('approved') or {}).get('version')} approved")
    if b.get("state") == "proposed":
        return vin(f"desire bank v{(b.get('proposal') or {}).get('version')} proposed: waiting for Vincent (decision card)")
    return ok("no bank list yet: waits for the Analyst's competitor reads (M2), then Vincent approves", waiting=True)


def m4(C):
    m = (C.md().get("model") or {})
    if m.get("suspected"):
        return vin("model suspected: Vincent decides (decision card)")
    met = sum(1 for x in m.get("conditions") or [] if x.get("met"))
    return ok(f"model check runs: {m.get('status') or 'not suspected'} ({met}/4 conditions)")


def _batch_readers_on(C) -> bool:
    sw = C.j("upstream.json").get("switches") or {}
    if isinstance(sw, dict) and "batch_readers" in sw:
        return bool(sw["batch_readers"])
    ror = C.j("rules_of_record.json").get("rules")
    if isinstance(ror, list):
        return any(isinstance(x, dict) and x.get("id") == "R-BATCH-READERS" for x in ror)
    return isinstance(ror, dict) and "R-BATCH-READERS" in ror


def m5(C):
    raw_recs = C.j("source_video_fit.json").get("records") or {}
    recs = list(raw_recs.values()) if isinstance(raw_recs, dict) else raw_recs
    by_code = {str(k).split(":")[-1]: v for k, v in raw_recs.items() if isinstance(v, dict)} if isinstance(raw_recs, dict) else {}
    for r in recs:
        if isinstance(r, dict) and r.get("content_id"):
            by_code.setdefault(str(r.get("content_id")).split(":")[-1], r)
    last = max((_parse(r.get("judged_at")) for r in recs if isinstance(r, dict) and r.get("judged_at")), default=None)
    q = C.j("source_filter_queue.json").get("items") or C.j("source_filter_queue.json").get("queue") or []
    q = list(q.values()) if isinstance(q, dict) else q
    pend = 0
    for x in q:
        if not isinstance(x, dict) or str(x.get("status") or "").lower() not in ("pending", "queued", "waiting"):
            continue
        code = str(x.get("content_id") or x.get("code") or "").split(":")[-1]
        r = by_code.get(code)
        if not (isinstance(r, dict) and r.get("judged_at")):
            pend += 1
    max_h = 8 * D if _batch_readers_on(C) else 48
    if not last or (_now() - last).total_seconds() > max_h * 3600:
        return bad(f"no Analyst source read for {_ago(last)} ({pend} waiting)")
    return ok(f"source keep rule US 75+ / fit 60+ applied; last Analyst read {_ago(last)}; {pend} waiting")


def c1(C):
    import fresh_accounts as F
    prof = C.j("accounts.json").get("profiles") or []
    prof = list(prof.values()) if isinstance(prof, dict) else prof
    open_ = []
    for p in prof:
        if p.get("account_origin") != "fresh" or p.get("archived") or p.get("discarded"):
            continue
        v = F._view(p)
        miss = " ".join(v["status"].get("missing") or [])
        if "explicitly failed" in miss or "inactive or discarded" in miss:
            continue   # a failed / retired account is not waiting on its launch checklist
        if v["enrolled"] and not v["status"]["qualification_ready"]:
            done = sum(1 for c in v["checks"] if c["confirmed"])
            open_.append(f"{p.get('label') or p.get('id')} {done}/{len(v['checks'])}")
    if open_:
        return vin("launch checklist open (Elle): " + ", ".join(open_[:4]))
    return ok("no new account waiting on the 12-item launch checklist")


def _cloud_activity_ts(C, bot):
    """Latest activity timestamp for a cloud-migrated agent (wake_items.json + assistant_mcp_audit.jsonl)."""
    best = None
    b = (C.j("wake_items.json").get("bots") or {}).get(bot) or {}
    for k in ("last_cloud_ack_at", "last_cloud_poll_at", "last_ok_at"):
        ts = _parse(b.get(k))
        if ts and (not best or ts > best):
            best = ts
    want_role = "ceo" if bot == "chief" else ("coo" if bot == "rosie" else "")
    if want_role:
        ap = Path("/home/admin/reels-expert/state/assistant_mcp_audit.jsonl")
        if ap.exists():
            try:
                for line in ap.read_text(encoding="utf-8", errors="replace").splitlines()[-80:]:
                    row = json.loads(line)
                    if row.get("role") == want_role and row.get("ok"):
                        ts = _parse(row.get("at"))
                        if ts and (not best or ts > best):
                            best = ts
            except Exception:
                pass
    return best


def c2(C):
    """Loops audit Nov 8 + cloud-cutover-1208: Rosie runs in Antigravity Cloud reading wake_items inbox."""
    ca = (C.j("wake_config.json").get("cloud_agents") or {})
    if "rosie" in ca:
        return ok("Rosie runs in Antigravity Cloud (reads wake_items inbox: coo_card, elle_input, account_alert); checklist items tick "
                  "themselves (R-WARMUP, no warm-up gate)")
    ep = (C.j("wake_items.json").get("bots") or {}).get("rosie") or {}
    if not ep.get("configured"):
        return bad("Rosie has no hole.fm wake endpoint")
    return ok("Rosie plans setup + Qualification (wakes: coo_card, elle_input, account_alert, plan rows); checklist items tick "
              "themselves (R-WARMUP, no warm-up gate)")


def _c2_warmup_old(C):
    w = C.j("warmup.json").get("accounts") or {}
    live = C.j("warmup_settings.json").get("live") or C.j("warmup.json").get("live") or {}
    real = []
    for pid, a in w.items():
        if a.get("retired_at") or a.get("enrolled") is False:
            continue   # coder 2026-11-04: retired/archived accounts (ig_12/13/14) are not warm-up status
        s = [x for x in a.get("sessions") or [] if not x.get("dry_run")]
        if s:
            real.append((pid, s[-1]))
    if not real and not live:
        return held("warm-up held per account (no account live)")
    done = [p for p, s in real if s.get("status") == "done"]
    stuck = [f"{p[-6:]}: {s.get('stop_reason') or s.get('status')}" for p, s in real if s.get("status") != "done"]
    if stuck and not done:
        return bad("warm-up sessions not completing: " + "; ".join(stuck[:3]))
    hl = len((C.j("warmup.json").get("handles") or {}).get("list") or [])
    return ok(f"warm-up: {len(done)} accounts with a completed session; day-2 handle list {hl}")


def c3(C):
    d = (C.j("test_design.json").get("stages") or {}).get("account_qualification") or {}
    n = (d.get("ecs") or 0) * (d.get("rvs_per_ec") or 0)
    if not C.code("core/reel_schedule.py", "usr"):
        return bad("qualification policy missing")
    live = [c for c in (C.j("campaigns.json").get("campaigns") or []) if isinstance(c, dict)
            and c.get("stage") == "account_qualification" and not (c.get("qualification_read") or {}).get("decision")]
    return ok(f"qualification = {n} Reels (test design), USR 30%+, 100+ views, read 48 h after the last Reel; {len(live)} open")


def c4(C):
    if C.code("core/next_test.py", "QUALIFICATION_V2"):
        return ok("retest once (V2) then REPLACE: next_test QUALIFICATION_V2 -> REPLACE_ACCOUNT")
    return bad("no retest/replace step in next_test")


def c5(C):
    prof = C.j("accounts.json").get("profiles") or []
    prof = list(prof.values()) if isinstance(prof, dict) else prof
    live = [p for p in prof if not p.get("archived") and str(p.get("platform") or "instagram").startswith("insta")
            and p.get("zernio_account_id")]
    fresh = [p for p in live if (s := _parse((p.get("account_status") or {}).get("at"))) and (_now() - s).total_seconds() < 26 * 3600]
    if len(fresh) == len(live):
        return ok(f"{len(fresh)}/{len(live)} IG accounts status-checked in 26 h (COS read 19:30 ICT; FB1-3 in the same read)")
    return bad(f"{len(fresh)}/{len(live)} IG accounts status-checked in 26 h (COS read 19:30 ICT; Pixel reader / Rosie fallback "
               "via Elle; FB1-3 in the same read)")


def k1(C):
    cl = C.md().get("clusters") or []
    conf = [c for c in cl if (c.get("desire") or {}).get("confirmed") if isinstance(c.get("desire"), dict)]
    if conf:
        return ok(f"{len(conf)}/{len(cl)} clusters carry a confirmed desire tag")
    return ok(f"0/{len(cl)} clusters tagged: tags wait for the desire bank (M3)", waiting=True)


def k2(C):
    p = ((C.md().get("pos") or {}).get("POS-01")) or {}
    if not p:
        return bad("POS-01 not computed")
    return ok(f"POS-01 {p.get('status')}: {', '.join(p.get('members') or [])}")


def k3(C):
    s = (C.j("test_design.json").get("stages") or {}).get("stage_a") or {}
    if s.get("ecs") == 3 and s.get("rvs_per_ec") == 2:
        return ok("Stage A design 3 ECs x 2 versions; Strategist picks (marketing_next_cluster_confirm)")
    return bad(f"Stage A design is {s.get('ecs')} x {s.get('rvs_per_ec')}, chart says 3 x 2")


def r1(C):
    u = C.j("usr_frame.json")
    if not (u.get("config") or {}).get("enabled"):
        return held("first-frame audit off")
    r = _timer(C, "usr-frame.timer", 1, "first-frame audit")
    a = u.get("audits") or []
    r["text"] += f"; {len(a)} audits so far"
    rows = list(a.values()) if isinstance(a, dict) else list(a)   # R-SWAP: a green box here must mean frames are really being scored, not timing out into the source look
    done = [x for x in rows if x.get("skill_flow") and (x.get("source_score") is not None or "usr_source_unscored" in (x.get("flags") or []))][-20:]
    late = sum(1 for x in done if x.get("source_score") is None)
    if done:
        r["text"] += f"; last {len(done)} source frames: {len(done) - late} scored, {late} timed out"
    if len(done) >= 5 and late > len(done) - late:
        return bad(f"source frames are timing out unscored ({late} of the last {len(done)}), so they keep the source look: the Producer must score them (R-SWAP)")
    return r


def _r2_old(C):
    return ok("Frame score 75+ -> Scarlett swapped into the source look, 2-3 US cues from Brand Core, rotating (R-SWAP)") \
        if C.code("core/usr_frame.py", "def _skill_keep") and C.code("core/usr_frame.py", "least_used") else bad("R-SWAP keep path not in usr_frame")


def _r3_old(C):
    if not C.tool("marketing_reel_brief_save"):
        return bad("no Reel brief tool")
    n = len(C.j("reel_briefs.json").get("briefs") or {})
    if not (C.code("core/usr_frame.py", "us_under_bar_swap") and C.code("core/usr_frame.py", "frame_under_bar_swap")):
        return bad("R-SWAP swap not in usr_frame")
    return ok(f"Under 75, or read under its US bar -> our package: Brand Core outfit + location, plus presentation and US item once stored; {n} briefs saved", waiting=not n)


def r4(C):
    if not C.code("core/reel_factory.py", "nano_banana_2_1"):
        return bad("Nano Banana 2.1 not configured")
    n = len(C.j("higgsfield_step.json").get("records") or {})
    return ok(f"Nano Banana 2.1 first frame on Higgsfield first (Producer connector), WaveSpeed fallback once (v229);"
              f" refs identity / outfit / background / key objects; {n} Higgsfield records", waiting=not n)


def _r5_old(C):
    return ok("length rule: <= 15 s -> Wan 3.0, longer -> Kling 4.0 (higgsfield_step wan_max_s 15)") \
        if C.code("core/higgsfield_step.py", '"wan_max_s": 15') else bad("wan_max_s 15 rule not found")


def _r6_old(C):
    return ok("Wan 3.0 (short_model wan3_0)") if C.code("core/higgsfield_step.py", '"short_model": "wan3_0"') else bad("wan3_0 missing")


def _r7_old(C):
    return ok("Kling 4.0 (long_model kling4_0)") if C.code("core/higgsfield_step.py", '"long_model": "kling4_0"') else bad("kling4_0 missing")


def r8(C):
    try:
        caps = json.loads(Path("/var/lib/hfm-spend/caps.json").read_text())
    except Exception:
        return bad("spend caps file missing (/var/lib/hfm-spend/caps.json)")
    c = caps.get("caps") or {}
    at = _parse(caps.get("at"))
    job = "MAX_SPEND_USD = 30" in C.text("/opt/dot-bridge/bridge/contract.py")
    t = (f"Higgsfield step every 2 min; caps ${c.get('daily_usd'):.0f}/day ${c.get('monthly_usd'):.0f}/month"
         f"{' $30/job' if job else ''}; caps refreshed {_ago(at)}")
    if not at or (_now() - at).total_seconds() > 900:
        return bad(t)
    r = _timer(C, "higgsfield-step.timer", 1, "Higgsfield step")
    return ok(t) if r["status"] == "working" else r


def r9(C):
    if not C.code("core/reel_factory.py", '"genjutsu_lite"'):
        return bad("Genjutsu Lite variants not configured")
    n = len(C.j("reel_factory.json").get("variants") or {})
    return ok(f"variants = Genjutsu Lite outfit change only; {n} made", waiting=not n)


def r10(C):
    if not C.code("core/reel_post.py", "v227 post gate"):
        return bad("no audit + US-fit gate before posting (reel_post.check only checks QA)")
    mode = "block" if C.code("core/reel_post.py", 'POST_GATE_MODE = "block"') else "warn"
    scores = _r10_scores()
    if C.code("core/reel_post.py", "def post_gate_block") and C.code("core/reel_post.py", "def post_gate_sweep"):   # R-POST-GATE blocks whatever POST_GATE_MODE says (Nov 7); that setting only covers older flags
        return ok("R-POST-GATE blocks posting without the Analyst's read of the finished Reel, 70+ (a pick with US cues skips the score); the sweep holds queued posts that fail" + scores)
    if mode == "warn":
        return vin("audit + US-fit gate built in WARN mode (flags, does not stop posts); switching to block = Vincent's call"
                   + scores)
    return ok("audit + US-fit gate blocks posting without it" + scores)


def _r10_scores() -> str:
    """v244 (task_v244): the Analyst's pre-publish US-fit score per ready RV, as the post gate sees it (score + request id)."""
    try:
        import reel_post as RP
        cards = json.loads((STATE / "episode_cards.json").read_text(encoding="utf-8")).get("cards") or []
        rows = []
        for c in cards:
            for v in c.get("variants") or []:
                if v.get("output") and v.get("qa_status") == "passed" and not v.get("published_url"):
                    a = RP.analyst_us_fit(str(v.get("id")), str(c.get("id")))
                    if a:
                        tag = str(v.get("id")).replace("EC-DRAFT-", "")
                        rows.append(f"{tag} {a['score']}{' SKIP' if a['score'] < RP.US_FIT_BAR else ''} [{a['request_id']}]")
        return (f". Analyst pre-publish US fit (bar {RP.US_FIT_BAR}): " + "; ".join(rows)) if rows else             ". No Analyst pre-publish US-fit score on any ready Reel yet"
    except Exception:  # noqa: BLE001
        return ""


def _u1_old(C):
    posts = C.j("reel_posts.json").get("posts") or []
    pub = [p for p in posts if p.get("status") in ("published", "scheduled")]
    last = max((_parse(p.get("at")) for p in pub), default=None)
    r = _timer(C, "reels-reel-post.timer", 0.25, "Zernio queue")
    if r["status"] != "working":
        return r
    a = _timer(C, "reels-autopost.timer", 0.5, "autopost")
    if a["status"] != "working":
        return a
    return ok(f"autopost every 15 min (R-AUTOPOST, 2 a day per Test); the Publisher fixes late / failed posts; Zernio queue each"
              f" minute; {len(pub)} posts sent, last {_ago(last)}")


def u2(C):
    posts = C.j("reel_posts.json").get("posts") or []
    n = sum(1 for p in posts if p.get("status") == "published")
    return ok(f"{n} Instagram Reels published via Zernio") if n else bad("no Instagram Reel published")


def u3(C):
    """Loops audit Nov 8: Stories (Story Maker) and carousels (Carousel Maker) post only what Elle approved in HoleBot Review as BOTH
    files (R-COO-CONTENT-OK, R-MEDIA-BOTH); FB1-3 reposts wait for Vincent's fb_go; Snapchat is not connected."""
    fb = bool((C.j("fb_feed.json").get("settings") or {}).get("fb_go"))
    st_on = not C.j("stories_hold.json").get("on")
    car_on = bool((C.j("carousel_posts.json").get("config") or {}).get("enabled"))
    prof = C.j("accounts.json").get("profiles") or []
    prof = list(prof.values()) if isinstance(prof, dict) else prof
    snap = any(str(p.get("platform")) == "snapchat" for p in prof)
    t = (f"Stories {'post after Elle approves in Review' if st_on else 'held'} · carousels "
         f"{'post after Elle approves in Review' if car_on else 'off'} · FB1-3 reposts {'on (fb_go)' if fb else 'held (fb_go off, Vincent)'}"
         f" · Snapchat {'connected' if snap else 'not connected'}")
    return ok(t) if fb else held(t)


def _u3_old(C):
    on = []
    if (C.j("fb_feed.json").get("settings") or {}).get("fb_go"):
        on.append("FB feed fb_go")
    if C.j("adspower_poster.json").get("live"):
        on.append("AdsPower poster live")
    if not C.j("stories_hold.json").get("on"):
        on.append("Stories hold lifted")
    if (C.j("carousel_posts.json").get("config") or {}).get("enabled"):
        on.append("Carousel posting on")
    prof = C.j("accounts.json").get("profiles") or []
    prof = list(prof.values()) if isinstance(prof, dict) else prof
    snap = any(str(p.get("platform")) == "snapchat" for p in prof)
    t = (f"FB1-3 reposts hold, Snapchat {'connected' if snap else 'not connected'}, Stories hold, Carousels off"
         if not on else "changed by an owner: " + ", ".join(on))
    return held(t)


def u4(C):
    r8_ = (C.j("autoloop_policy.json").get("rules") or {}).get("R8") or {}
    if r8_.get("post_late_hours") != 2:
        return bad(f"late-post rule is {r8_.get('post_late_hours')} h, chart says 2 h")
    last = _parse(C.j("autoloop.json").get("last_run"))
    if not last or (_now() - last).total_seconds() > 3 * 3600:
        return bad(f"autoloop last ran {_ago(last)}")
    return ok(f"late-post alert at 2 h (autoloop R8), autoloop ran {_ago(last)}")


def a1(C):
    a = C.age_h("read_sync.json")
    if a is None or a > 3:
        return bad(f"read sync stale ({'missing' if a is None else f'{a:.0f} h'})")
    return ok(f"reads at set ages (R-QUAL 48 h, R-PROD 72-96 h), synced {a * 60:.0f} min ago")


def a2(C):
    recs = C.j("reel_observations.json").get("records") or C.j("reel_observations.json").get("observations") or []
    recs = list(recs.values()) if isinstance(recs, dict) else recs
    a = C.age_h("reel_observations.json")
    if a is None or a > 72:
        return bad(f"no Analyst read saved for {a or 0:.0f} h")
    return ok(f"the Analyst is the only scorer: {len(recs)} reads saved; last save {a:.0f} h ago")


def sa(C):
    r = _timer(C, "reels-auto-tests.timer", 2, "Stage A gate")
    if r["status"] != "working":
        return r
    return ok("attention + US 30%+, fair test 6 Reels / 3,000+ reach (iterative_ofm + test design); auto-tests hourly")


def sa1(C):
    if C.code("core/next_test.py", "RUN_USR_REPAIR"):
        return ok("low USR -> 1 repair (6 Reels), sized by R-FIX-SIZE: 24-29.9% = scene stays, one more cue; 12-24% = outfit, background, cues; under 12% or repair used = the cluster closes (next_test)")
    return bad("no USR repair step")


def sa2(C):
    return ok("low attention -> PARK, next cluster from the library (next_test PARK_AND_NEXT_CLUSTER)") \
        if C.code("core/next_test.py", "PARK_AND_NEXT_CLUSTER") else bad("no park step")


def _desire_rows(C):
    return C.md().get("desires") or []


def d1(C):
    v = [d for d in _desire_rows(C) if d.get("status") == "validated"]
    if not _desire_rows(C):
        return ok("rule live (2 clusters pass Stage A); no desire bank yet", waiting=True)
    return ok(f"{len(v)} desires validated")


def d2(C):
    w = [d for d in _desire_rows(C) if d.get("status") == "weak"]
    if not _desire_rows(C):
        return ok("rule live (3 fair low-attention parks = weak, never deleted, USR never counts); no bank yet", waiting=True)
    return ok(f"{len(w)} desires weak (kept)")


def _prod_tests(C):
    return [c.get("id") for c in (C.j("campaigns.json").get("campaigns") or []) if isinstance(c, dict)
            and "production" in f"{c.get('ofm_stage')} {c.get('stage')}" and not c.get("archived")]


def _sb_old(C):
    ids = set(_prod_tests(C))
    posts = [p for p in C.j("reel_posts.json").get("posts") or [] if p.get("test_id") in ids]
    if ids and not posts:
        return bad(f"Production (= Stage B) gets no PVR: 0 Reels posted on Production tests {', '.join(sorted(ids))}")
    return ok(f"PVR 2.5%+ read on Production (= Stage B, one stage) of Stage-A-passed clusters; {len(posts)} Production Reels posted")


def pb1(C):
    p = ((C.md().get("pos") or {}).get("POS-01")) or {}
    return ok(f"POS-01 {p.get('status')}: {p.get('plain') or ''}"[:200], waiting=p.get("status") == "testing")


def pb2(C):
    return pb1(C)


def pb3(C):
    p = ((C.md().get("pos") or {}).get("POS-02")) or {}
    if not C.tool("marketing_pos02_draft_save"):
        return bad("no POS-02 draft tool")
    st = p.get("status") or p.get("state") or "none"
    if st == "submitted":
        return vin("POS-02 draft submitted: Vincent decides (decision card)")
    return ok(f"POS-02 {st}: Strategist drafts after POS-01 fails, back through Stage A", waiting=st == "none")


def mc(C):
    return m4(C)


def i2(C):
    return ok("ICP-02 probe: 1.5x reach at equal / better PVR, 3+ tagged Reels each side (operating_state)", waiting=True) \
        if C.code("core/operating_state.py", "1.5") else bad("ICP-02 probe rule not found")


def f1(C):
    pf = C.j("production_factory.json")
    # 2026-11-06 fork C (Vincent: "we dont really test new versions with production we just spam volume"): no 40-Reel versions
    r = sb(C)
    if r["status"] == "broken":
        return bad("Production plan exists, but " + r["text"])
    return ok(f"Production scaling: volume on winning clusters, cycling their ECs ({len(pf.get('accounts') or {})} account plans)")


def f2(C):
    try:
        import telegram_funnel as TGF
        tg = TGF.get_compact_chain(days=7) or {}
        t = tg.get("totals") or {}
        return ok(
            f"Bio/Bridge -> TG Group Joins (7d): {t.get('visits', 0)} visits -> {t.get('clicks', 0)} clicks "
            f"({t.get('card_ctr_pct', 0)}% CTR) -> +{t.get('joins', 0)} joins ({t.get('current_subscribers', 0)} TG subs)"
        )
    except Exception:  # noqa: BLE001
        s = _timer(C, "reels-stacked-link.timer", 0.5, "Stacked link queue")
        if s["status"] != "working":
            return s
        return ok("Bio/Bridge -> TG Group Joins funnel active; " + s["text"])


def f3(C):
    r5_ = (C.j("autoloop_policy.json").get("rules") or {}).get("R5") or {}
    if not r5_:
        return bad("no PPV band rule (R5)")
    try:
        import telegram_funnel as TGF
        tg = TGF.get_compact_chain(days=7) or {}
        t = tg.get("totals") or {}
        return ok(
            f"TG DMs to Scarlett -> PPV Sold (read-only HoleAI): {t.get('dm_fans', 0)} DM fans 7d "
            f"({t.get('dm_fans_all_time', 0)} total) -> ${float(t.get('ppv_revenue_usd') or 0):,.0f} PPV 7d "
            f"({t.get('ppv_buyers', 0)}b) / ${float(t.get('ppv_revenue_30d_usd') or 0):,.0f} 30d ({t.get('ppv_buyers_30d', 0)}b); R5 $10-$80 signed"
        )
    except Exception:  # noqa: BLE001
        return ok("PPV band rule R5 signed ($10-$80); TG DMs + PPV read-only from HoleAI")


def f4(C):
    """Loops audit Nov 8: one NET (Stacked, calendar month: the goals banner, R-NET) vs this month's SIGNED goal on the $200K path
    (goals_plan.json net-YYYY-MM, R-GOAL), like the System Tracker's net_plan. The old $20K/month line is gone."""
    mk = datetime.now(_tz("Asia/Bangkok")).strftime("%Y-%m")
    net = next((m.get("value") for m in ((C.j("goals_banner_cache.json").get("data") or {}).get("money") or []) if m.get("id") == "net"), None)
    a = C.age_h("goals_banner_cache.json")
    if net is None or a is None or a > 3:
        return bad(f"NET not read (goals banner cache {'missing' if a is None else f'{a:.0f} h old'})")
    g = next((x for x in C.j("goals_plan.json").get("goals") or [] if x.get("id") == f"net-{mk}" and x.get("state") == "active"
              and not x.get("draft") and x.get("target")), None)
    if not g:
        return vin(f"{mk}: NET ${net:,.0f}; no signed month goal on the $200K path (Goals board)")
    t = float(g["target"])
    return ok(f"{mk}: NET ${net:,.0f} of ${t:,.0f} signed for the month on the $200K path ({100 * net / t:.0f}%)")


def _f4_old(C):
    m = C.j("autoloop.json").get("money") or {}
    last = _parse(C.j("autoloop.json").get("last_run"))
    if not m or not last or (_now() - last).total_seconds() > 3 * 3600:
        return bad(f"money check stale (autoloop {_ago(last)})")
    net = m.get("net") or 0
    return ok(f"{m.get('month')}: NET ${net:,.0f} vs $20,000; margin {m.get('margin_pct', '?')}%;"
              f" cost {m.get('cost_per_net', '?')} per $1 NET -> {'pass' if net >= 20000 else 'not yet'}")


def f5(C):
    if not C.code("core/autoloop.py", "_scale_up"):
        return bad("no pool +1 step (R7)")
    pt = (((C.j("goals.json").get("modes") or {}).get("ramp_up") or {}).get("pool_target"))
    return ok(f"pool +1 at money pass (R7: max 8, once per 30 days); pool target now {pt}", waiting=True)


def f6(C):
    return _ritual(C, "monthly_review", r"monthly review", 35, "Monthly review 25-27th (Chief of Staff)")


def o1(C):
    return ok("Vincent = CEO (team.json ceo): direction, money, rule calls")


def o2(C):
    return ok("Elle = COO (team.json coo): accounts, content, Pixel")


def o3(C):
    last = C.last_write("chief")
    cloud_ts = _cloud_activity_ts(C, "chief")
    best = max([x for x in (last, cloud_ts) if x], default=None)
    ca = (C.j("wake_config.json").get("cloud_agents") or {})
    mode = " (Antigravity Cloud)" if "chief" in ca else ""
    if not best or (_now() - best).total_seconds() > 30 * 3600:
        return bad(f"Chief of Staff{mode} last activity {_ago(best)}")
    return ok(f"Chief of Staff{mode} routes work; last activity {_ago(best)}")


BOTS = [("chief", "COS"), ("strategist", "Strategist"), ("analyst", "Analyst"), ("producer", "Producer"), ("publisher", "Publisher"),
        ("story_maker", "Story Maker"), ("image_producer", "Image Producer"), ("carousel_maker", "Carousel Maker"),
        ("growth", "Growth"), ("rosie", "Rosie"), ("coder", "Coder")]   # loops audit Nov 8: the hole.fm-woken bots (Warmup + Grok retired)


def _o4_old(C):
    w = C.j("wake_items.json").get("bots") or {}
    miss = [n for k, n in BOTS if not (w.get(k) or {}).get("configured")]
    if miss:
        return bad(f"no hole.fm wake endpoint: {', '.join(miss)}")
    quiet = [n for k, n in BOTS if not (_parse((w.get(k) or {}).get("last_ok_at")) and
                                        (_now() - _parse(w[k]["last_ok_at"])).total_seconds() < 72 * 3600)]
    return ok(f"all {len(BOTS)} bots have a hole.fm wake + a playbook (Finances runs its own routines)"
              + (f"; not woken in 72 h: {', '.join(quiet)}" if quiet else ""))


def o5(C):
    try:
        last = C.text(COORD).strip().splitlines()[-1][:16]
        return ok(f"Claude builds (F.M / F.M-2 sessions); last coordination entry {last} ICT")
    except Exception:
        return ok("Claude builds (F.M / F.M-2 sessions)")


# ------------------------------------------------------------------------------------------------ the map
# Carousels (R-CAROUSEL-*, section 12). Vincent 2026-11-08: "remember the flowchart and shit?"; "Ok lets keep that rule". Read-only, like the rest of this file.
def _cr_items(C):
    return (C.j("carousel_sourcing.json").get("items") or {})


def _cr_flow(C):
    return C.j("carousel_flow.json")


def _cr_codes(C):
    return [str((v or {}).get("code") or "") for v in (_cr_flow(C).get("decisions") or {}).values()]


def _cr1_old(C):
    from carousel_sourcing import cc_list
    reg = cc_list()
    n = sum(1 for v in reg.values() if v.get("status") == "confirmed")
    if n:
        return ok(f"{n} of {len(reg)} carousel clusters confirmed by Elle")
    return ok(f"0 of {len(reg)} carousel clusters confirmed: nothing can be sent or tested until Elle confirms via Rosie", waiting=True)


def cr2(C):
    d = C.j("carousel_sourcing.json")
    items = d.get("items") or {}
    line = (d.get("runway") or {}).get("line") or "runway not read yet"
    return ok(f"{len(items)} sent so far. {line}. A send with no confirmed cluster is refused.", waiting=not items)


def cr3(C):
    st = [str(i.get("status")) for i in _cr_items(C).values()]
    passed = sum(1 for s in st if s in ("pass", "copy_sent", "copy_done", "copy_failed"))
    return ok(f"{passed} passed, {st.count('fail')} failed, {st.count('queued')} with the Analyst; hole.fm checks the bars itself", waiting=not st)


def _cr_lane_count(C, *stages):
    return sum(1 for a in (_cr_flow(C).get("lanes") or {}).values() for ln in (a or {}).get("lanes") or [] if ln.get("stage") in stages)


def cr4(C):
    if not C.code("core/carousel_sourcing.py", 'return "usr" if stage in ("production", "usr_repair") else "direct"'):
        return bad("the stage no longer picks the copy in carousel_sourcing._mode_for")
    n = _cr_lane_count(C, "stage_a")
    return ok(f"direct copy on a Test (R-CAROUSEL-MIX); {n} open carousel Test lanes; up to 3 open per account", waiting=not n)


def cr5(C):
    if not C.code("core/carousel_sourcing.py", 'return "usr" if stage in ("production", "usr_repair") else "direct"'):
        return bad("the stage no longer picks the copy in carousel_sourcing._mode_for")
    n = _cr_lane_count(C, "production")
    made = sum(1 for i in _cr_items(C).values() if ((i.get("copy") or {}).get("mode") == "usr"))
    return ok(f"our USR package on every Production post, no score check (R-CAROUSEL-MIX); {n} Production lanes, {made} USR jobs so far", waiting=not n)


def crb(C):
    es = (C.j("look_library.json").get("entries") or {}).values()
    ready = lambda fam: sum(1 for e in es if e.get("family") == fam and e.get("status") == "active" and e.get("image_status") == "ready")
    o, b = ready("outfit"), ready("background")
    if not o or not b:
        return bad(f"{o} outfits and {b} locations ready: a Production carousel or a repair cannot be made without both")
    return ok(f"{o} outfits, {b} locations, {ready('presentation')} presentation, {ready('us_item')} US items ready (Brand Core page)")


def cr6(C):
    if not C.code("core/carousel_post.py", "def _audit_blockers"):
        return bad("the post gate no longer reads the Analyst's audit")
    done = sum(1 for i in _cr_items(C).values() if i.get("status") == "copy_done")
    return ok(f"gate is in core/carousel_post.check; {done} finished jobs so far", waiting=not done)


def _cr7_old(C):
    codes = [c for c in _cr_codes(C) if c]
    return ok(f"{len(codes)} carousel decisions so far ({codes.count('PASS')} passed)", waiting=not codes)


def cr8(C):
    n = sum(1 for c in _cr_codes(C) if c.startswith("USR_REPAIR"))
    return ok(f"{n} repairs so far; cap 2 posts per cluster x account", waiting=not n)


def cr9(C):
    n = sum(1 for c in _cr_codes(C) if c in ("ARCHIVE", "REJECT_PACKAGE", "NO_RESULT", "LOW_REACH"))
    return ok(f"{n} clusters archived on an account so far", waiting=not n)


def cr10(C):
    if not C.code("core/carousel_flow.py", "def _decide_window"):
        return bad("the Production window check is missing")
    n = _cr_lane_count(C, "production")
    return ok(f"{n} lanes in windows; attention -> fresh sources, US -> one repair, PVR -> lesson + fresh sources", waiting=not n)


def cr11(C):
    if not C.code("core/carousel_sourcing.py", "def plan_remixes"):
        return bad("the remix lane is missing")
    n = sum(1 for i in _cr_items(C).values() if i.get("remix_of"))
    return ok(f"{n} remixes so far; a winner = 2x+ the account's median reach, 3,000+ reach, US 30%+; 2 per winner, up to 30% of a lane", waiting=not n)


N = lambda i, label, owner, fn, **kw: {"id": i, "label": label, "owner": owner, "fn": fn, **kw}
# ------------------------------------------------------------------------------------------------ break-test fixes
# Vincent 2026-11-09: "so when we build we use systemt hinking". /root/sm_break.py broke every box on purpose; these stayed green with
# the feature stopped (swaps were off from Nov 3 while R2/R3 stayed green), so they now read real rows. Failing tests: /root/test_sm_fix.py.
SWAP_LIVE_AT = "2026-11-08T17:27:00Z"   # R-SWAP in the skill flow went live (backup .bak-gaps-20261108-182632)
CORE_BOTS = ("chief", "analyst", "producer", "strategist")   # GUESS: Growth is stopped on purpose and makers wake on demand, so these four only
LABEL_BOXES = ("O1", "O2", "O5")   # a person or team named on the chart, nothing to run


def _evidence(nid, used, ran):
    if nid in LABEL_BOXES:
        return "label"
    return "code" if used == {"code"} and not ran else "live"


def _frames_since_fix(C):
    st = C.j("usr_frame.json")
    since = _parse(SWAP_LIVE_AT)
    audits = st.get("audits") or {}
    rows = [a for a in (audits.values() if isinstance(audits, dict) else audits)
            if isinstance(a, dict) and isinstance(a.get("audit"), dict) and a.get("status") != "skipped"]
    rows = [a for a in rows if (_parse(a.get("created_at")) or since - timedelta(days=1)) >= since]
    no_store = {e.get("audit_id") for e in st.get("log") or [] if isinstance(e, dict) and e.get("event") == "swap_not_possible"}
    return rows, no_store


def r2(C):
    if not (C.code("core/usr_frame.py", "def _skill_keep") and C.code("core/usr_frame.py", "least_used")):
        return bad("R-SWAP keep path not in usr_frame")
    rows, no_store = _frames_since_fix(C)
    keep = [a for a in rows if a["audit"].get("mode") == "keep"]
    # [coder-1112] a straight copy (Vincent Nov 10 "C1 is straight copy", usr_frame._skill_straight) keeps the source look on purpose; it has no R-SWAP score to show
    blind = [a for a in keep if a["audit"].get("source_score") is None and a["audit"].get("policy") != "straight_copy" and "usr_source_unscored" not in (a.get("flags") or []) and a.get("audit_id") not in no_store]
    if blind:
        return bad(f"{len(blind)} frame(s) kept the source look with no frame score since Nov 9, e.g. {blind[-1].get('ec_id')}: R-SWAP is not what ran")
    recent = sorted(keep, key=lambda a: str(a.get("created_at")))[-8:]
    cues = {str((c.get("refs") or [c.get("label")])[0]) for a in recent for c in a["audit"].get("changes") or [] if c.get("family") == "us_cue"}
    if len(recent) >= 8 and len(cues) < 3:
        return bad(f"US details are not rotating: the last {len(recent)} kept frames used only {', '.join(sorted(cues)) or 'none'}")
    txt = "Frame score 75+ -> Scarlett swapped into the source look, 2-3 US cues from Brand Core, rotating (R-SWAP); "
    return ok(txt + (f"{len(keep)} frames kept since Nov 9, {len(cues)} different details in the last {len(recent)}" if keep else "no real frame has run through it yet"), waiting=not keep)


BANDS_AT = "2026-11-09T08:19:36Z"   # the score rules went live (Vincent 2026-11-09 "yeah switch it on after")
_OLD_SWAPS = ("us_under_bar_swap", "frame_under_bar_swap", "swap_first_frame_v220")


def r3(C):
    if not C.tool("marketing_reel_brief_save"):
        return bad("no Reel brief tool")
    if not (C.code("core/usr_frame.py", "under_50_static_background") and C.code("core/usr_frame.py", "bands_live")):
        return bad("the score rules are not in usr_frame")
    rows, _ = _frames_since_fix(C)
    since = _parse(BANDS_AT)
    rows = [a for a in rows if (_parse(a.get("created_at")) or since - timedelta(days=1)) >= since]
    wrong = [a for a in rows if a["audit"].get("policy") in _OLD_SWAPS]
    if wrong:
        return bad(f"{len(wrong)} frame(s) went through the old package swap since the score rules went live, e.g. {wrong[-1].get('ec_id')}: a moving scene can break")
    n = sum(a["audit"].get("policy") == "under_50_static_background" for a in rows)
    return ok("Under 50, static, not a story -> background swap + cues; every other frame keeps its scene. No person is asked; " + (f"{n} swapped since it went live" if n else "no background swap has run yet"), waiting=not n)


def _r3_v2(C):
    if not C.tool("marketing_reel_brief_save"):
        return bad("no Reel brief tool")
    if not (C.code("core/usr_frame.py", "us_under_bar_swap") and C.code("core/usr_frame.py", "frame_under_bar_swap")):
        return bad("R-SWAP swap not in usr_frame")
    rows, no_store = _frames_since_fix(C)
    missed = [a for a in rows if a["audit"].get("mode") == "keep" and a["audit"].get("source_score") is not None
              and float(a["audit"]["source_score"]) < 75 and a.get("audit_id") not in no_store]
    if missed:
        return bad(f"{len(missed)} frame(s) scored under 75 and kept the source look since Nov 9, e.g. {missed[-1].get('ec_id')} ({missed[-1]['audit'].get('source_score')}): R-SWAP is not what ran")
    swaps = [a for a in rows if a["audit"].get("mode") == "swap"]
    txt = "Under 75, or read under its US bar -> our package: Brand Core outfit + location, plus presentation and US item once stored; "
    return ok(txt + (f"{len(swaps)} swapped since Nov 9, {len(no_store)} with nothing ready in the store" if swaps else "no real swap has run yet"), waiting=not swaps)


def _renders(C):
    rec = C.j("higgsfield_step.json").get("records") or {}
    out = []
    for r in (rec.values() if isinstance(rec, dict) else rec):
        if not isinstance(r, dict):
            continue
        p = r.get("params") or {}
        m = r.get("model") or p.get("model")
        if not m:
            continue
        hit = re.search(r"source ([0-9.]+) s", str(r.get("model_rule") or ""))
        try:
            secs = float(hit.group(1)) if hit else float(r.get("duration") or p.get("duration"))
        except (TypeError, ValueError):
            secs = None
        out.append((r.get("key"), m, secs))
    return out


PROMPT_AT = "2026-11-09T10:56:30Z"   # server-built video prompt went live (Vincent 2026-11-09 "just prompt it properly and repeat NO CAPTIONS so it know")
FINAL_AT = "2026-11-09T07:23:00Z"    # final frame check went live (R-FRAME-BAR)


def _opened_since(C, since):
    t0 = _parse(since)
    recs = (C.j("higgsfield_step.json").get("records") or {}).values()
    return [r for r in recs if isinstance(r, dict) and r.get("prompt") and (_parse(r.get("prepared_at")) or t0 - timedelta(days=1)) >= t0]


def r11(C):
    r = _timer(C, "reels-source-pack.timer", 1, "source view")
    if r["status"] != "working":
        return r
    packs = C.j("source_packs.json").get("packs") or {}
    new = sum(1 for p in packs.values() if isinstance(p, dict) and p.get("version", 1) >= 2)
    return ok(f"Server reads each source: cuts, people per shot, words from the audio, captions on the picture; {new} of {len(packs)} source views on the new version", waiting=not new)


def r12(C):
    rows = _opened_since(C, FINAL_AT)
    a = C.j("usr_frame.json").get("audits") or []
    by = {x.get("audit_id"): x for x in (a.values() if isinstance(a, dict) else a) if isinstance(x, dict)}
    since = _parse(FINAL_AT)
    late = []
    for x in by.values():
        n = x.get("final_attempt")
        at = next((t for t in x.get("attempts") or [] if t.get("n") == n), {}) if n else {}
        t0 = _parse(x.get("awaiting_since"))
        if n and x.get("status") == "awaiting_score" and at.get("score") is None and t0 and t0 >= since and (_now() - t0).total_seconds() > 4 * 3600:
            late.append(x)
    if late:
        return bad(f"{len(late)} first frame(s) waiting over 4 h for the Analyst's final check, e.g. {late[-1].get('ec_id')}: the paid video can't start")
    aud = [(r, by.get((r.get("usr_audit") or {}).get("audit_id"))) for r in rows]
    no_final = [r for r, x in aud if x is not None and not x.get("final_attempt")]
    if no_final:
        return bad(f"{len(no_final)} video job(s) opened on a frame with no final check, e.g. {no_final[-1].get('ec_id')}: R-FRAME-BAR is not what ran")
    bad_face = [r for r, x in aud if x is not None and (x.get("face_check") or {}).get("ok") is False]
    if bad_face:
        return bad(f"{len(bad_face)} video job(s) opened after a failed face check, e.g. {bad_face[-1].get('ec_id')}")
    checked = sum(1 for _, x in aud if x is not None)
    return ok("Analyst clears the final frame (face, body, setting, US cue) + free face check; no person ticks a frame; "
              + (f"{checked} video jobs since it went live, all checked" if checked else "no real video job has run through it yet"), waiting=not checked)


# [coder-1112] Logged exceptions only (COS 2026-11-12, option b; rule values and window unchanged): already-rendered jobs whose hand prompt
# is accepted. EC-DRAFT-332D9F3047: row prepared 2026-11-10T10:43Z before its DcO8FqDPQ6X source pack (11:51Z); one paid render, Analyst PASS 72.
R13_LOGGED_EXCEPTIONS = {"EC-DRAFT-332D9F3047": "COS 2026-11-12: hand prompt accepted, row predates its source pack; one paid render, Analyst PASS 72"}


def r13(C):
    rows = _opened_since(C, PROMPT_AT)
    hand = [r for r in rows if not (str(r.get("prompt_source") or "").startswith("server") or r.get("prompt_source") == "worker (checked)") and r.get("ec_id") not in R13_LOGGED_EXCEPTIONS]
    if hand:
        return bad(f"{len(hand)} video job(s) got a prompt the server did not build, e.g. {hand[-1].get('ec_id')}: its source view is missing or old (R-SOURCE-VIDEO)")
    nocap = [r for r in rows if "NO CAPTIONS" not in str(r.get("prompt"))]
    if nocap:
        return bad(f"{len(nocap)} video prompt(s) without NO CAPTIONS, e.g. {nocap[-1].get('ec_id')}")
    tail = "; reads the prompt the job offered, not what the worker pasted or what the video shows"
    return ok("Server writes the video prompt from the source, shot by shot, NO CAPTIONS repeated; Reel Worker on Opus 5.5 medium; "
              + (f"{len(rows)} video jobs since it went live" if rows else "no real video job has used it yet") + tail, waiting=not rows)


LOOP_AT = "2026-11-09T14:00:00Z"   # Monday loop live (Vincent 2026-11-09 "close the loop")


def _card_status(card_id):
    import lessons_weekly as LW
    return LW.card_state(card_id)


def o6(C):
    cards = C.j("failure_log.json").get("cards") or {}
    now = _now().astimezone(ZoneInfo("Asia/Bangkok"))
    if not cards:
        return bad("no Monday card has ever been made")
    week = max(cards)
    last = cards[week]
    monday = now.date() - timedelta(days=now.weekday())
    due = monday - timedelta(days=7) if (now.weekday() > 0 or now.hour >= 9) else monday - timedelta(days=14)
    if week < due.isoformat():
        return bad(f"no Monday card for the week of {due.isoformat()}: the newest is {week}")
    at = _parse(last.get("at"))
    if at and at >= _parse(LOOP_AT) and "rejections" not in last:
        return bad(f"the Monday card for {week} left out rejections: the review is not what ran")
    st = _card_status(last.get("card"))
    age = (_now() - at).total_seconds() / 3600 if at else 0
    if st not in ("done", "cancelled") and age > 72:
        return bad(f"the Monday card for {week} has been open {age:.0f} h: nobody picked an owner and a fix")
    return ok(f"Monday card: failures, rejections and funnel read; COS picks one owner and one fix; next card shows if it helped. Newest: week of {week}, {last.get('rejections', 'no')} rejections, status {st}", waiting=at is None or at < _parse(LOOP_AT))


def sa3(C):
    if not C.code("state/playbooks/doctor.md", "## Attention") or not C.code("state/playbooks/strategist.md", "doctor.md"):   # [coder-1116] doctor pages merged into doctor.md (Vincent Nov 15, R-DOCTOR)
        return bad("the Attention check page is missing, or the Strategist's playbook doesn't name it")
    return ok("Written order of checks when a Test misses; the Strategist picks one variable. Code check only: nothing yet proves a decision used it", waiting=True)


def r5(C):
    if not C.code("core/higgsfield_step.py", '"wan_max_s"'):
        return bad("wan_max_s rule not found")
    rows = _renders(C)
    # wanlong-1130: the limit is config (state/higgsfield_step.json config.wan_max_s); a render made before config.wan_max_since
    # is judged by the old 15. higgsfield_step._pick: whole seconds, so a 15.4 s source is a 15 s Wan generation
    _d = C.j("higgsfield_step.json")
    _cfg = _d.get("config") or {}
    try:
        limit = float(_cfg.get("wan_max_s") or 15)
    except (TypeError, ValueError):
        limit = 15.0
    since = str(_cfg.get("wan_max_since") or "")
    _rec = _d.get("records") or {}
    made = {r.get("key"): str(r.get("created_at") or r.get("prepared_at") or "")
            for r in (_rec.values() if isinstance(_rec, dict) else _rec) if isinstance(r, dict)}

    def _lim(x):
        return limit if since and made.get(x[0], "") >= since else 15.0
    wrong = [x for x in rows if x[2] is not None and ((x[2] <= _lim(x) + 0.5 and x[1] != "wan3_0") or (x[2] > _lim(x) + 0.5 and x[1] != "kling4_0"))]
    if wrong:
        return bad(f"{len(wrong)} render(s) on the wrong model for their length, e.g. {wrong[-1][1]} at {wrong[-1][2]:g} s ({wrong[-1][0]})")
    n = sum(1 for x in rows if x[2] is not None)
    return ok(f"length rule: <= {limit:g} s -> Wan 3.0, longer -> Kling 4.0; {n} real renders checked, all on the right model", waiting=not n)


def r6(C):
    if not C.code("core/higgsfield_step.py", '"short_model": "wan3_0"'):
        return bad("wan3_0 missing")
    n = sum(1 for x in _renders(C) if x[1] == "wan3_0")
    return ok(f"Wan 3.0 (short_model wan3_0); {n} real renders", waiting=not n)


def r7(C):
    if not C.code("core/higgsfield_step.py", '"long_model": "kling4_0"'):
        return bad("kling4_0 missing")
    n = sum(1 for x in _renders(C) if x[1] == "kling4_0")
    return ok(f"Kling 4.0 (long_model kling4_0); {n} real renders", waiting=not n)


def sb(C):
    ids = set(_prod_tests(C))
    rows = [p for p in C.j("reel_posts.json").get("posts") or [] if p.get("test_id") in ids]
    pub = [p for p in rows if p.get("status") == "published"]
    if ids and not pub:
        return bad(f"Production (= Stage B) gets no PVR: 0 Reels posted on Production tests {', '.join(sorted(ids))} ({len(rows)} tried, none published)")
    last = max((d for d in (_parse(p.get("published_at") or p.get("at")) for p in pub) if d), default=None)
    if ids and last and (_now() - last).days >= 7:   # GUESS: Production batches run Mon + Thu
        return bad(f"Production (= Stage B) gets no PVR: last Production Reel published {_ago(last)}")
    other = {k: sum(1 for p in rows if p.get("status") == k) for k in ("cancelled", "failed")}
    return ok(f"PVR 2.5%+ read on Production (= Stage B, one stage) of Stage-A-passed clusters; {len(pub)} Production Reels published, last {_ago(last)} "
              f"({other['cancelled']} cancelled, {other['failed']} failed)", waiting=not ids)


def o4(C):
    r = _o4_old(C)
    if r["status"] != "working":
        return r
    w = C.j("wake_items.json").get("bots") or {}
    quiet = [k for k in CORE_BOTS if not (_parse((w.get(k) or {}).get("last_ok_at")) and (_now() - _parse(w[k]["last_ok_at"])).total_seconds() < 72 * 3600)]
    return bad(f"core bots not woken in 72 h: {', '.join(quiet)}") if quiet else r


def p3(C):
    a = C.age_h("goals_cache.json")
    if a is None or a > 24:
        return bad(f"pace check is stale: goals_cache.json {'missing' if a is None else f'{a:.0f} h old'}")
    return _p3_old(C)


def p5(C):
    a = C.age_h("work_planning.json")
    if a is None or a > 72:
        return bad(f"the task board has not changed: work_planning.json {'missing' if a is None else f'{a:.0f} h old'}")
    return _p5_old(C)


def cr1(C):
    from carousel_sourcing import cc_list
    if not cc_list():
        return bad("the carousel cluster list is empty or unreadable")
    return _cr1_old(C)


def cr7(C):
    r = _cr7_old(C)
    try:
        from carousel_flow import read_candidates
        due = read_candidates()
    except Exception as exc:  # noqa: BLE001
        return bad(f"carousel reads due cannot be read: {type(exc).__name__}")
    now = _now()
    late = [x for x in due if (_parse((x.get("carousel") or {}).get("read_due")) or now) < now - timedelta(hours=12)]
    return bad(f"{len(late)} carousel read(s) over 12 h late, so those Tests close NO RESULT") if late else r


def u1(C):
    now = _now()
    stuck = [p for p in C.j("reel_posts.json").get("posts") or [] if p.get("status") in ("uploading", "unknown")
             and (now - (_parse(p.get("at")) or now)).total_seconds() > 1800 and not p.get("zernio_post_id")]
    if stuck:
        return bad(f"{len(stuck)} post(s) with an unclear result: Zernio gave no reply, so it may or may not be live, e.g. {stuck[-1].get('rv_id') or stuck[-1].get('request_id')}")
    return _u1_old(C)


def _needs_md(fn):
    def run(C):
        md = C.md()
        if not isinstance(md, dict) or md.get("error"):
            return bad(f"market desire data not readable: {str((md or {}).get('error'))[:120]}")
        return fn(C)
    run.__name__ = fn.__name__
    return run


m3, m4, k1, d1, d2, pb1, pb3 = (_needs_md(f) for f in (m3, m4, k1, d1, d2, pb1, pb3))   # pb2 and mc call pb1 and m4


MAP = [
    {"id": "S1", "title": "1 · Productivity: OKR → week → plan", "nodes": [
        N("P1", "Monthly OKR (Goals page)", "Vincent", p1, key=True),
        N("P2", "Weekly targets (computed)", "server", p2),
        N("P3", "Pace check: on pace / behind", "server", p3),
        N("P4", "Friday plan 15:00 NY", "chief", p4),
        N("P5", "Weekly task board", "chief", p5),
        N("P6", "Daily brief 08:30 ICT + Today tasks", "chief", p6),
        N("P7", "Weekly plan Mon 08:30 ICT: 3 priorities", "chief", p7)],
     "edges": [("P1", "P2", "", ("code", "core/goals.py", "okrs")), ("P2", "P3", "", ("code", "core/goals.py", "behind")),
               ("P3", "P4", "", ("playbook", "chief_of_staff.md", "Friday plan")), ("P4", "P5", "", ("tool", "marketing_weekly_task_assign")),
               ("P5", "P6", "", ("playbook", "chief_of_staff.md", "brief")), ("P3", "P7", "behind", ("playbook", "chief_of_staff.md", "weekly plan")),
               ("P7", "P5", "", ("tool", "marketing_task_create"))]},
    {"id": "S2", "title": "2 · Market intel → model", "nodes": [
        N("M1", "Watchlist: competitors, re-scraped Mon + Thu", "strategist", m1),
        N("M2", "Market bot watches competitors (cards + labels)", "market", m2),
        N("M3", "Desire bank: 3-6 core desires, Vincent approves", "Vincent", m3, key=True),
        N("M4", "Model: sub-niche · archetype · POS · ICP-01", "Vincent", m4),
        N("M5", "Source Reels kept if ICP + POS fit, US 60+, fit 60+; a pick by Vincent or Elle goes straight in", "analyst", m5)],
     "edges": [("M1", "M2", "", ("tool", "marketing_market_card_save")), ("M2", "M3", "", ("tool", "marketing_desire_bank_propose")),
               ("M3", "M4", "", ("tool", "marketing_model_check")), ("M2", "M5", "", ("code", "core/source_video_fit.py", "FIT_MIN"))]},
    {"id": "S3", "title": "3 · Accounts", "nodes": [
        N("C1", "Elle creates account: 12-item launch checklist", "Elle", c1),
        N("C2", "Rosie plans setup + Qualification; checklist ticks itself (no warm-up gate)", "rosie", c2),
        N("C3", "Qualification: 6 Reels, USR 30%+, 100+ views, read 48 h", "rosie · analyst", c3),
        N("C4", "Retest once → still under 30% = replace", "strategist", c4, loop=True),
        N("C5", "Daily status check 19:30 ICT (IG + FB1-3), lock = alert for Elle via Rosie", "chief", c5)],
     "edges": [("C1", "C2", "", ("code", "core/checklist_auto.py", "def all_accounts")), ("C2", "C3", "", ("code", "core/auto_tests.py", "qualification")),
               ("C3", "C4", "fail", ("code", "core/next_test.py", "QUALIFICATION_V2")), ("C4", "C1", "replace", ("code", "core/next_test.py", "REPLACE")),
               ("C5", "C1", "alert", ("playbook", "rosie.md", "ALERT FOR ELLE"))]},
    {"id": "S4", "title": "4 · Vertical pick", "nodes": [
        N("K1", "Cluster library tagged desire + POS", "analyst", k1),
        N("K2", "POS-01 = chosen cluster set + bio, grid, Stories", "strategist", k2),
        N("K3", "Strategist: cluster + 3 ECs x 2 versions", "strategist", k3)],
     "edges": [("K1", "K2", "", ("tool", "marketing_cluster_tags_confirm")), ("K2", "K3", "", ("tool", "marketing_next_cluster_confirm"))]},
    {"id": "S5", "title": "5 · Reel factory", "nodes": [
        N("R11", "Server reads the source: cuts, people, words, captions", "server", r11),
        N("R1", "Producer scores the source frame it picked, 0-100", "producer", r1),
        N("R2", "75+ → source look stays, 2-3 US cues, rotating", "producer", r2),
        N("R3", "Under 50, static, not a story → background swap + cues; else keep the scene, 3 frames, then skip", "producer", r3),
        N("R4", "Nano Banana 2.1 first frame", "producer", r4),
        N("R12", "Final frame check: face, body, setting, US cue; no person ticks", "analyst", r12),
        N("R5", "Reel length", "server", r5),
        N("R6", "Wan 3.0 (≤15 s)", "producer", r6),
        N("R7", "Kling 4.0 (longer)", "producer", r7),
        N("R13", "Server writes the prompt from the source; NO CAPTIONS; Opus 5.5 worker", "server", r13),
        N("R8", "Higgsfield connector only; caps $50/day $200/month $30/job", "producer", r8),
        N("R9", "Variants: Genjutsu Lite, outfit only", "producer", r9),
        N("R10", "Audit + US fit 70+: nothing posts without it; a pick with US cues skips the score", "analyst", r10, key=True)],
     "edges": [("R11", "R1", "", ("code", "core/source_pack.py", "def video_prompt")), ("R1", "R2", "75+", ("code", "core/usr_frame.py", "KEEP_ORIGINAL_MIN")), ("R2", "R4", "", ("code", "core/reel_factory.py", "image_model")),
               ("R1", "R3", "<50", ("tool", "marketing_reel_brief")), ("R3", "R4", "", ("code", "core/reel_factory.py", "brief_wait_min")),
               ("R4", "R12", "", ("code", "core/usr_frame.py", "def _begin_final")), ("R12", "R5", "", ("code", "core/higgsfield_step.py", "duration_s")), ("R5", "R6", "≤15 s", ("code", "core/higgsfield_step.py", "wan_max_s")),
               ("R5", "R7", "longer", ("code", "core/higgsfield_step.py", "long_model")), ("R6", "R13", "", ("code", "core/higgsfield_step.py", "SP.prompt_for")),
               ("R7", "R13", "", ("code", "core/higgsfield_step.py", "SP.prompt_for")), ("R13", "R8", "", ("code", "core/higgsfield_step.py", "credit")), ("R8", "R9", "", ("tool", "marketing_outfit_variant_prep")),
               ("R9", "R10", "", ("code", "core/reel_post.py", "v227 post gate"))]},
    {"id": "S6", "title": "6 · Publish", "nodes": [
        N("U1", "Autopost every 15 min via Zernio, adds our clean subtitles; Publisher fixes late posts", "publisher", u1),
        N("U2", "Instagram Reels", "publisher", u2),
        N("U3", "Stories (Story Maker) · Carousels (Carousel Maker): Elle approves in Review · FB1-3 (fb_go) · Snapchat", "story_maker · carousel_maker", u3, held=True),
        N("U4", "Late-post alert: 2 h late = flag", "server", u4)],
     "edges": [("U1", "U2", "", ("tool", "marketing_reel_post")), ("U1", "U3", "held", None), ("U4", "U1", "", ("code", "core/autoloop.py", "post_late_hours"))]},
    {"id": "S7", "title": "7 · Analyst reads", "nodes": [
        N("A1", "Reads at set ages; under 100 reach = not measurable", "analyst", a1),
        N("A2", "Analyst is the only scorer ↩ lessons + looks to 5, digest to 1", "analyst", a2, loop=True)],
     "edges": [("A1", "A2", "", ("tool", "marketing_reel_observations")),
               ("A2", "R1", "↩ lessons + winning looks", ("timer", "usr-lessons.timer")),
               ("A2", "P1", "↩ weekly digest", ("timer", "hole-mcp-weekly-digest.timer"))]},
    {"id": "S8", "title": "8 · Stage A (attention + desire)", "nodes": [
        N("SA", "Attention + US 30%+, fair test 6 Reels, 3,000+ reach", "analyst", sa, key=True),
        N("SA1", "Low USR → 24-29.9%: one more cue · 12-24%: outfit, background, cues · 1 repair, re-read ↩ 5", "producer", sa1, loop=True),
        N("SA2", "Low attention → park cluster ↩ next from 4", "strategist", sa2, loop=True),
        N("SA3", "Test missed → check page → the Strategist changes one variable", "strategist", sa3),
        N("D1", "Desire validated = 2 clusters pass Stage A", "server", d1),
        N("D2", "Desire failed = 3 fair low-attention parks, weak, never deleted ↩ 2", "server", d2, loop=True)],
     "edges": [("SA", "SA1", "low USR", ("code", "core/next_test.py", "RUN_USR_REPAIR")), ("SA", "SA2", "low attention", ("code", "core/next_test.py", "PARK")), ("SA", "SA3", "any miss", ("playbook", "strategist.md", "doctor.md")),
               ("SA2", "D2", "", ("code", "core/market_desire.py", "fair_low_attention")), ("SA", "D1", "pass", ("code", "core/market_desire.py", "validated")),
               ("SA1", "R1", "↩ factory", ("code", "core/next_test.py", "USR_REPAIR")), ("SA2", "K1", "↩ next cluster", ("code", "core/next_test.py", "rank_clusters")),
               ("D2", "M3", "↩ desire bank", ("code", "core/market_desire.py", "weak"))]},
    {"id": "S9", "title": "9 · Production read: PVR + POS (Stage B = Production)", "nodes": [
        N("SB", "Production PVR 2.5%+? (= Stage B) only Stage-A-passed clusters", "analyst", sb, key=True),
        N("PB1", "POS validated = 2+ clusters at 2.5%+", "server", pb1),
        N("PB2", "POS failed = 2 passing clusters both under 2.5%", "server", pb2),
        N("PB3", "POS-02 = new cluster set ↩ 4, then Stage A", "strategist", pb3, loop=True),
        N("MC", "Model check → Vincent decides", "Vincent", mc, key=True),
        N("I2", "ICP-02 probe: 1.5x reach at equal / better PVR", "strategist", i2)],
     "edges": [("SB", "PB1", "yes", ("code", "core/market_desire.py", "pos")), ("SB", "PB2", "no", ("code", "core/market_desire.py", "pos")),
               ("PB2", "PB3", "", ("tool", "marketing_pos02_draft_save")), ("PB3", "MC", "also fails", ("tool", "marketing_model_flag_answer")),
               ("PB3", "K1", "↩ cluster pick", ("tool", "marketing_cluster_tags_confirm")), ("MC", "M4", "↩ model", ("tool", "marketing_model_check"))]},
    {"id": "S10", "title": "10 · Production → funnel → money", "nodes": [
        N("F1", "Production (= Stage B): Mon + Thu batches, the COS plans, the Producer makes", "chief · producer", f1),
        N("F2", "Bio/Bridge clicks → Telegram Group Joins (live t.me + bridge)", "chief", f2),
        N("F3", "Telegram DMs to Scarlett → PPV Sold ($ & buyers, $10-$80 band)", "HoleAI", f3),
        N("F4", "Money: NET vs the signed month goal ($200K path)", "analyst", f4, key=True),
        N("F5", "Pool target +1 account (max 8, once / 30 days) ↩ 3", "server", f5, loop=True),
        N("F6", "Monthly review 25-27th ↩ next month OKR", "chief", f6, loop=True)],
     "edges": [("F1", "F2", "", ("playbook", "growth.md", "funnel")), ("F2", "F3", "", ("tool", "marketing_stacked_link_create")),
               ("F3", "F4", "", ("code", "core/money.py", "net")), ("F4", "F5", "pass", ("code", "core/autoloop.py", "_scale_up")),
               ("F4", "F6", "", ("playbook", "chief_of_staff.md", "monthly OKR")), ("F5", "C1", "↩ accounts", ("code", "core/autoloop.py", "pool_target")),
               ("F6", "P1", "↩ next OKR", ("tool", "marketing_okr_month_create"))]},
    {"id": "S11", "title": "11 · People + system", "nodes": [
        N("O1", "Vincent (CEO): direction, money, rule calls", "Vincent", o1),
        N("O2", "Elle (COO): accounts, content, Pixel", "Elle", o2),
        N("O3", "COS: routes work, plans Production; decisions in HoleBot Decisions", "chief", o3),
        N("O4", "Bots: COS · Strategist · Analyst · Producer · Publisher · Story Maker · Image Producer · Carousel Maker · Growth · Rosie · Coder · Finances", "chief", o4),
        N("O5", "Claude: all building", "Claude", o5),
        N("O6", "Monday loop: failures + rejections + funnel, one owner, one fix, did it help ↩ next Monday", "chief", o6, loop=True)],
     "edges": [("O1", "O3", "", None), ("O3", "O4", "", ("playbook", "README.md", "Who does what")), ("O3", "O2", "", ("playbook", "README.md", "Only Elle")),
               ("O3", "O5", "", ("playbook", "chief_of_staff.md", "PC Claude")), ("O3", "O6", "", ("code", "core/failure_log.py", "def rejections")), ("O6", "O3", "↩ check pages", ("playbook", "doctor.md", "## Ops"))]},
    {"id": "S12", "title": "12 · Carousels (their own lane)", "nodes": [
        N("CR1", "Strategist proposes carousel clusters; Elle confirms", "strategist · Elle", cr1, key=True),
        N("CR2", "Elle picks a confirmed cluster and sends a carousel", "Elle", cr2),
        N("CR3", "Analyst scores the source: 70+, US 75+, brand, copyable, no slide text", "analyst", cr3),
        N("CR4", "Test (Stage A): direct copy, source look stays, 1 post", "strategist · carousel_maker", cr4, key=True),
        N("CR5", "Production: our USR package on every post, fresh sources, 3 a week per lane", "chief · carousel_maker", cr5, key=True),
        N("CRB", "Brand Core store: outfits, locations, presentation, US items", "Vincent · Elle", crb),
        N("CR6", "Analyst audit (US fit 70+), media tool BOTH, Elle approves, Publisher posts", "analyst · Elle · publisher", cr6),
        N("CR7", "Read at 7 days: reach 1.5x + US 30%+ → Production", "analyst", cr7, key=True),
        N("CR8", "Reach held, US under 30% → 1 USR repair, same source ↩", "strategist", cr8, loop=True),
        N("CR9", "Reach under 1.5x → archive on this account ↩ next cluster", "server", cr9, loop=True),
        N("CR10", "Production windows: 9 posts; 2 weak in a row = review", "chief", cr10, loop=True),
        N("CR11", "Winners → remix: switch the outfit, up to 30% of a lane", "carousel_maker", cr11, loop=True)],
     "edges": [("CR1", "CR2", "", ("code", "core/carousel_sourcing.py", "confirm a carousel cluster first")),
               ("CR2", "CR3", "", ("playbook", "analyst.md", "carousel_source_review_due")),
               ("CR3", "CR2", "fail ↩ next source", ("code", "core/carousel_sourcing.py", "def verdict_of")),
               ("CR3", "CR4", "pass, Test open", ("code", "core/carousel_sourcing.py", "def _active_account")),
               ("CR3", "CR5", "pass, Production lane", ("code", "core/carousel_sourcing.py", "def _mode_for")),
               ("CRB", "CR5", "every post", ("code", "core/carousel_sourcing.py", "def _usr_package")),
               ("CRB", "CR8", "new package", ("code", "core/carousel_sourcing.py", "def _usr_package")),
               ("CR4", "CR6", "", ("code", "core/carousel_post.py", "def check")),
               ("CR5", "CR6", "", ("code", "core/carousel_post.py", "def check")),
               ("CR6", "U3", "posts", ("code", "core/carousel_post.py", "def check")),
               ("CR6", "CR7", "", ("code", "core/wake_events.py", "carousel_read_due")),
               ("CR7", "CRB", "↩ US on carousels", ("code", "core/carousel_sourcing.py", "def look_results")),
               ("CR7", "CR5", "pass", ("code", "core/carousel_flow.py", "promote: the COS plans this lane")),
               ("CR7", "CR8", "low US", ("code", "core/carousel_flow.py", "USR_REPAIR")),
               ("CR7", "CR9", "low reach", ("code", "core/carousel_flow.py", "ARCHIVE")),
               ("CR8", "CR6", "", ("code", "core/carousel_sourcing.py", "def plan_repairs")),
               ("CR9", "CR1", "↩ next cluster", ("code", "core/carousel_flow.py", "next confirmed carousel cluster")),
               ("CR5", "CR10", "", ("code", "core/carousel_flow.py", "def review_candidates")),
               ("CR7", "CR11", "winner", ("code", "core/carousel_sourcing.py", "def winners")),
               ("CR11", "CR6", "", ("code", "core/carousel_sourcing.py", "def plan_remixes")),
               ("CR10", "CR2", "weak ↩ fresh sources", ("code", "core/carousel_flow.py", "def _decide_window"))]},
]
SECTION_FLOW = [(MAP[i]["id"], MAP[i + 1]["id"]) for i in range(len(MAP) - 1)]


def _edge_ev(C, ev):
    if ev is None:
        return True, "declared"
    kind = ev[0]
    if kind == "code":
        return C.code(ev[1], ev[2]), f"{ev[1]}: {ev[2]}"
    if kind == "skill":
        return C.skill(ev[1], ev[2]), f"skill {ev[1]}: {ev[2]}"
    if kind == "tool":
        return C.tool(ev[1]), f"tool {ev[1]}"
    if kind == "timer":
        act, last, _ = C.unit(ev[1])
        return act, f"{ev[1]} {'active' if act else 'NOT active'}, last {_ago(last)}"
    if kind == "playbook":                    # loops audit Nov 8: the bots' playbooks (state/playbooks, synced to HoleBot)
        return ev[2].lower() in C.text(STATE / "playbooks" / ev[1]).lower(), f"playbook {ev[1]}: {ev[2]}"
    return False, "unknown evidence"


# ------------------------------------------------------------------------------------------------ did the loop RUN (loops audit Nov 8)
# node -> probes (all must pass). ("wake", bot, events|None, key prefixes|None, max_h, label): last wake sent / ack for that bot's
# items in state/wake_items.json (kept 14 days); ("timer", unit, max_h); ("routine", OpenBot routine name prefix): only failures
# reach hole.fm (state/system_tracker_ext.json), so it can say "failed" or "no failure", never "ran"; ("post", max_h): last Reel.
D = 24
RUNS = {
    "P4": [("wake", "chief", ("cos_friday_plan",), None, 8 * D, "COS Friday plan wake")],
    "P6": [("routine", "Daily brief")],
    "P7": [("routine", "Weekly plan")],
    "M1": [("timer", "reels-sourcing.timer", 1), ("wake", "strategist", ("strategist_routine",), ("research_a",), 4 * D, "Strategist research A",
            "2026-11-09T15:00:00Z")],
    "M2": [("wake", "analyst", ("analyst_routine", "desire_bank_change"), None, 30, "Analyst routine")],
    "M5": [("wake", "analyst", ("source_review_due",), None, 72, "Analyst source reads")],
    "C1": [("wake", "rosie", ("coo_card", "elle_input", "account_alert"), None, 48, "Rosie setup / Elle wakes")],
    "C2": [("wake", "rosie", None, None, 48, "Rosie (any wake)")],
    "C3": [("timer", "reels-qual-bank-fill.timer", 3), ("timer", "reels-auto-tests.timer", 2)],
    "C5": [("wake", "chief", ("cos_account_status",), None, 30, "COS 19:30 ICT status read")],
    "K3": [("wake", "strategist", ("test_decide_due", "stage_a_slot_free", "oneoff_task"), ("decide:", "slotfree:", "decide-", "plan-rows-strategist"),
            7 * D, "Strategist Stage A plan / decide wakes")],
    "R4": [("wake", "producer", ("reel_job_ready", "production_batch_released", "grok_job_offered"), None, 96, "Producer job wakes")],
    "R10": [("wake", "analyst", ("oneoff_task",), ("postgate-",), 72, "Analyst post-gate reads")],
    "U1": [("timer", "reels-autopost.timer", 0.5)],
    "U2": [("post", 48)],
    "U3": [("timer", "story-zernio-run.timer", 2), ("wake", "story_maker", None, None, 72, "Story Maker"),
           ("wake", "image_producer", None, None, 7 * D, "Image Producer (Story images)"), ("wake", "carousel_maker", None, None, 8 * D, "Carousel Maker")],
    "U4": [("wake", "publisher", None, None, 7 * D, "Publisher")],
    "A1": [("timer", "reels-zernio-reads.timer", 3), ("wake", "analyst", ("read_due", "cohort_decide_due", "phone_read_due"), None, 7 * D, "Analyst read wakes")],
    "A2": [("wake", "analyst", ("analyst_routine",), ("routine_b",), 30, "Analyst Routine B")],
    "SA": [("timer", "reels-auto-tests.timer", 2)],
    "F1": [("wake", "producer", ("production_batch_released",), None, 108, "Producer batch wake"),
           ("wake", "chief", ("oneoff_task",), ("cos-prodplan-",), 108, "COS Production plan (Mon + Thu 05:00 ICT)", "2026-11-08T22:00:00Z")],
    "F2": [("wake", "growth", ("growth_funnel_check", "growth_stage_b"), None, 30, "Growth funnel check")],
    "F4": [("wake", "analyst", ("analyst_routine",), ("routine_c",), 8 * D, "Analyst Routine C (money)", "2026-11-09T13:30:00Z")],
    "O3": [("wake", "chief", None, None, 24, "COS (any wake)")],
}


RUNS.update({   # break-test fixes Nov 9: these boxes had no check that their engine ever runs
    "C4": [("timer", "reels-auto-tests.timer", 2)],
    "SA1": [("timer", "reels-auto-tests.timer", 2)],
    "SA2": [("timer", "reels-auto-tests.timer", 2)],
    "CR1": [("timer", "reels-carousel-plan.timer", 2)],
    "CR2": [("timer", "reels-carousel-sources.timer", 1)],
    "CR3": [("timer", "reels-carousel-sourcing.timer", 1)],
    "CR4": [("timer", "reels-carousel-sourcing.timer", 1), ("timer", "reels-carousel-flow.timer", 2)],
    "CR5": [("timer", "reels-carousel-sourcing.timer", 1), ("timer", "reels-carousel-flow.timer", 2)],
    "CR6": [("timer", "reels-carousel-post.timer", 1)],
    "CR7": [("timer", "reels-carousel-flow.timer", 2)],
    "CR8": [("timer", "reels-carousel-flow.timer", 2)],
    "CR9": [("timer", "reels-carousel-flow.timer", 2)],
    "CR10": [("timer", "reels-carousel-flow.timer", 2)],
    "CR11": [("timer", "reels-carousel-sourcing.timer", 1)],
})


def _wake_probe(C, bot, events, prefixes, max_h, label, first_due=None):
    items = C.j("wake_items.json").get("items") or {}
    items = list(items.values()) if isinstance(items, dict) else items
    mine = []
    for it in items:
        if not isinstance(it, dict) or it.get("bot") != bot or (events and it.get("event") not in events):
            continue
        k = str(it.get("key") or "")
        k = k[len("oneoff:"):] if k.startswith("oneoff:") else k
        if prefixes and not k.startswith(tuple(prefixes)):
            continue
        mine.append(it)
    woke = max((d for d in (_parse(i.get("woken_at")) for i in mine) if d), default=None)
    ack = max((d for d in (_parse((i.get("last_ack") or {}).get("at")) for i in mine) if d), default=None)
    last = max((d for d in (woke, ack) if d), default=None)
    unwoken = sum(1 for i in mine if i.get("state") == "cancelled" and not i.get("woken_at"))
    waiting = sum(1 for i in mine if i.get("state") in ("ready", "queued"))
    stopped = (C.j("push_config.json").get("stopped_bots") or {}).get(bot)
    if isinstance(stopped, dict):
        by = stopped.get("by") or "Vincent"
        return {"ok": None, "at": _iso(last) if last else None,
                "text": f"{label}: stopped by {by}" + (f" (last {_ago(last)})" if last else "")}
    if not last and first_due and _parse(first_due) and _now() < _parse(first_due):
        due = _parse(first_due).astimezone(_tz("Asia/Bangkok")).strftime("%a %b %d %H:%M ICT")
        return {"ok": None, "at": None, "text": f"{label}: new loop, first run due {due}"}
    if not last:
        txt = f"{label}: never woken in 14 days" + (f" ({unwoken} item(s) cancelled before a wake)" if unwoken else "") + \
              (f", {waiting} waiting now" if waiting else "")
        return {"ok": False, "at": None, "text": txt}
    good = (_now() - last).total_seconds() <= max_h * 3600
    txt = f"{label}: woken {_ago(woke)}, last ack {_ago(ack)}" + ("" if good else f" (expected within {max_h:g} h)") + \
          (f", {waiting} waiting now" if waiting else "")
    return {"ok": good, "at": _iso(last), "text": txt}


def _probe(C, p):
    kind = p[0]
    if kind == "wake":
        return _wake_probe(C, *p[1:])
    if kind == "timer":
        act, last, res = C.unit(p[1])
        good = bool(act and last and (_now() - last).total_seconds() <= p[2] * 3600 and res in ("success", "", "unknown"))
        return {"ok": good, "at": _iso(last) if last else None, "text": f"{p[1]} ran {_ago(last)}" + ("" if act else " (timer NOT active)")
                + (f", last result {res}" if res not in ("success", "", "unknown") else "")}
    if kind == "routine":
        st = ((C.j("system_tracker_ext.json").get("openbot") or {}).get("status") or {})
        fails = [f for f in ((st.get("agents") or {}).get("failed_routines_24h") or []) if str(f.get("routine") or "").startswith(p[1])]
        if fails:
            return {"ok": False, "at": None, "text": f"OpenBot routine '{p[1]}...' failed in 24 h (last {fails[-1].get('at')})"}
        return {"ok": None, "at": None, "text": f"OpenBot routine '{p[1]}...': no failure in 24 h (runs are only on HoleBot)"}
    if kind == "post":
        posts = [x for x in C.j("reel_posts.json").get("posts") or [] if x.get("status") == "published"]
        last = max((d for d in (_parse(x.get("at")) for x in posts) if d), default=None)
        good = bool(last and (_now() - last).total_seconds() <= p[1] * 3600)
        return {"ok": good, "at": _iso(last) if last else None, "text": f"last Reel published {_ago(last)}"}
    return {"ok": None, "at": None, "text": "unknown probe"}


def _ran(C, nid):
    ps = RUNS.get(nid)
    if nid == "M2" and _market_owned(C):
        ps = [("timer", "reels-market-cache.timer", 2),
              ("wake", "market", ("market_competitor", "market_gold", "market_memo", "market_merge", "market_pair",
                                  "market_options", "market_labels", "oneoff_task"), None, 8 * D, "Market bot wakes")]
    elif nid == "M5" and _batch_readers_on(C):
        ps = [("timer", "reels-pattern-batch.timer", 2),
              ("wake", "analyst", ("oneoff_task", "source_review_due"), ("pattern-", "srcreview:"), 8 * D, "Analyst batch/source reads")]
    if not ps:
        return None
    parts = []
    for p in ps:
        try:
            res = _probe(C, p)
        except Exception as exc:  # noqa: BLE001  a probe never breaks the map
            res = {"ok": None, "at": None, "text": f"run probe failed: {type(exc).__name__}"}
        if nid == "M2" and _market_owned(C) and p[0] == "wake" and res.get("ok") is False and _market_card_hold(C)[0]:
            res = {"ok": None, "at": res.get("at"), "text": res.get("text", "") + " (cards held)"}
        parts.append(res)
    oks = [x["ok"] for x in parts]
    okv = False if False in oks else True if True in oks else None
    return {"ok": okv, "text": " · ".join(x["text"] for x in parts)[:400],
            "at": max((x["at"] for x in parts if x["at"]), default=None)}


def build() -> dict:
    C = Ctx()
    nodes, sections = {}, []
    for s in MAP:
        out = []
        for n in s["nodes"]:
            try:
                C.used = set()
                r = n["fn"](C)
            except Exception as exc:
                r = bad(f"check failed: {type(exc).__name__}: {str(exc)[:160]}")
            ran = _ran(C, n["id"])
            st, txt = r["status"], r["text"]
            ev = _evidence(n["id"], C.used, ran)
            if ev == "code" and st == "working":
                txt = "Rule is in the code, but this box cannot see it run: " + txt
            if ran and ran["ok"] is False and st == "working":
                st, txt = "broken", "NOT RUNNING: " + ran["text"] + " | check: " + r["text"]
            node_label, node_owner = n["label"], n["owner"]
            if n["id"] == "M2" and not _market_owned(C):
                node_label, node_owner = "Analyst watches competitor Reels (ICP + POS)", "analyst"
            row = {"id": n["id"], "section": s["id"], "label": node_label, "owner": node_owner, "status": st,
                   "check_status": r["status"], "ran": ran, "evidence": ev,
                   "text": txt[:400], "waiting": bool(r.get("waiting")), "key": bool(n.get("key")),
                   "loop": bool(n.get("loop")), "held": bool(n.get("held"))}
            nodes[n["id"]] = row
            out.append(row)
        sections.append({"id": s["id"], "title": s["title"], "nodes": out})
    edges = []
    for s in MAP:
        for a, b, label, ev in s["edges"]:
            good, txt = _edge_ev(C, ev)
            st = "broken" if not good else nodes[a]["status"]   # an arrow flows when its link exists and its source works
            if label == "held":
                st = "hold"
            edges.append({"from": a, "to": b, "label": label, "section": s["id"], "status": st,
                          "evidence": ("" if good else "MISSING: ") + txt})
    for s in sections:
        s["status"] = max((n["status"] for n in s["nodes"]), key=lambda x: SEV[x])
    count = {k: sum(1 for n in nodes.values() if n["status"] == k) for k in SEV}
    ecount = {k: sum(1 for e in edges if e["status"] == k) for k in SEV}
    rr = [n["ran"] for n in nodes.values() if n.get("ran")]
    rcount = {"loops": len(rr), "ran": sum(1 for x in rr if x["ok"] is True), "not_running": sum(1 for x in rr if x["ok"] is False),
              "no_data": sum(1 for x in rr if x["ok"] is None),
              "not_running_ids": [n["id"] for n in nodes.values() if (n.get("ran") or {}).get("ok") is False]}
    return {"schema": "system_map.v1", "built_at": _iso(_now()), "owner_words": WORDS, "sections": sections, "edges": edges,
            "section_flow": SECTION_FLOW, "counts": {"nodes": count, "edges": ecount, "total_nodes": len(nodes), "total_edges": len(edges),
                                                     "evidence": {k: sum(1 for n in nodes.values() if n.get("evidence") == k) for k in ("live", "code", "label")},
                                                     "ran": rcount},
            "legend": {"working": "working (and its loop ran inside its window)", "broken": "broken, or NOT RUNNING (code exists, loop did not run)",
                       "hold": "on hold (kept off on purpose)",
                       "vincent": "needs Vincent / Elle", "waiting": "hollow dot: works, waiting for its input"}}


def _keep_access(target: Path, temp: Path) -> None:
    ref = target if target.exists() else STATE / "market_desire.json"
    try:
        st = os.stat(ref)
        os.chmod(temp, stat.S_IMODE(st.st_mode))
        if os.geteuid() == 0:
            os.chown(temp, st.st_uid, st.st_gid)
        os.setxattr(temp, "system.posix_acl_access", os.getxattr(ref, "system.posix_acl_access"))
    except (OSError, AttributeError):
        pass


def _write(path: Path, obj) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")
    _keep_access(path, tmp)
    tmp.replace(path)


def snapshot(max_age_s: int = 900) -> dict:
    """The last built map (+ age). Readers (dashboard, MCP) never run the checks themselves."""
    try:
        d = json.loads(SNAP.read_text(encoding="utf-8"))
    except Exception:
        return {"error": "system map not built yet (reels-system-map.timer)", "sections": [], "edges": []}
    b = _parse(d.get("built_at"))
    d["age_s"] = int((_now() - b).total_seconds()) if b else None
    d["stale"] = d["age_s"] is None or d["age_s"] > max_age_s
    try:
        d["cards"] = json.loads(CARDS.read_text(encoding="utf-8")).get("cards") or {}
    except Exception:
        d["cards"] = {}
    return d


# ------------------------------------------------------------------------------------------------ cards
# One card per open problem that a person or an owning bot must act on. Created once (request_id stable per key), closed
# (done, with evidence) by this timer when the node turns working. Cards already made by other releases are linked, not copied.
CARD_RULES = [
    # key, node ids (any broken / vincent opens it), owner, title, details, existing-card keywords
    ("chief-routines", ["P6", "O3"], "chief", "System map: daily routines leave no check-in (Chief of Staff)",
     "These Chief of Staff routines leave no check-in card, so the System map shows them broken: {why}\nFix: run each routine on"
     " its schedule and check in on your routine card (grok-team-rules 'Routine check-ins'; names: Daily brief, Daily account"
     " status check). Friday plan / Monday report / Monthly review have their own v226 ritual cards. This card closes itself"
     " when they check in.", None),
    ("growth-funnel", ["F2"], "growth", "System map: Growth funnel routine has no check-in",
     "{why}\nRun Routine A (funnel, daily 12:00 New York) and check in as 'Funnel'. Closes itself when it checks in.", None),
    ("production-posts", ["SB"], "producer", "System map: Production tests have 0 Reels posted",
     "{why}\nProduction (= Stage B) PVR cannot be read until Production Reels post. Make the Production"
     " Reels in the plan (marketing_production_factory) and hand them to the Publisher; caps unchanged. Closes itself when the"
     " first Production Reel posts.", None),
    ("post-unclear", ["U1"], "publisher", "System map: autopost problem or a post with an unclear result",
     "{why}\nIf a post is unclear, look at the account on Instagram. Live: link it with marketing_reel_mark_published. Not live: send it again as a new post. It is never resent automatically, because that could double-post. Closes itself when this clears.", None),
    ("post-gate", ["R10"], "you", "Decide: block posts without audit + US fit score?",
     "{why}\nYour chart says nothing posts without an audit + US fit score. v227 built the check into reel_post (every post check"
     " shows it) in WARN mode, because switching it to BLOCK today would stop Reels that were made before the audit existed."
     " Reply in your own words: block now / keep warn. The Chief of Staff passes it to Claude. Closes itself when it blocks.", None),
    ("competitor-reads", ["M2"], "market", "System map: competitor cards / reads behind",
     "{why}\nRead the due creators (marketing_market_pack / marketing_market_card_save)."
     " Closes itself when cards are current or held.", ["competitor"]),
]


def _wanted(snap):
    from zoneinfo import ZoneInfo
    today = datetime.now(ZoneInfo("Asia/Bangkok")).date().isoformat()
    nodes = {n["id"]: n for s in snap["sections"] for n in s["nodes"]}
    out = {}
    for key, ids, owner, title, details, _ in CARD_RULES:
        bad_ = [nodes[i] for i in ids if i in nodes and nodes[i].get("check_status", nodes[i]["status"]) in ("broken", "vincent")]
        if not bad_:
            continue
        card_owner = bad_[0]["owner"] if key == "competitor-reads" and bad_[0].get("owner") else owner
        why = "\n".join(f"- {n['id']} {n['label']}: {n['text']}" for n in bad_)
        out[key] = {"title": title[:200], "details": (details.format(why=why) + "\nDashboard: System map (#systemmap). " + WORDS)[:7900],
                    "kind": "custom", "owner": card_owner, "scheduled_date": today, "links": {}}
    return out


def sync_cards(snap: dict, dry: bool = False) -> list:
    import work_planning as WP
    try:
        state = json.loads(CARDS.read_text(encoding="utf-8"))
    except Exception:
        state = {"cards": {}}
    cards = state.setdefault("cards", {})
    want = _wanted(snap)
    C = Ctx()
    acts = []

    def apply(action, **kw):
        for attempt in range(3):
            try:
                return WP.apply(action, expected_revision=WP.view(include_all=True)["revision"], **kw)
            except WP.WorkPlanningError as exc:
                if getattr(exc, "code", "") == "revision_conflict" and attempt < 2:
                    continue
                raise
    rules = {r[0]: r for r in CARD_RULES}
    for key, patch in want.items():
        if cards.get(key, {}).get("status") == "open":
            continue
        words = rules[key][5]
        other = C.open_card(*words) if words else None
        if other and not str(other.get("source_key") or "").startswith("manual:v227-"):
            cards[key] = {"task_id": other["id"], "status": "linked", "title": other.get("title"), "at": _iso(_now())}
            acts.append(("link", key, other["id"]))
            continue
        n = int(cards.get(key, {}).get("n") or 0) + (1 if key in cards else 0)
        rid = f"v227-sysmap-{key}" + (f"-{n}" if n else "")
        acts.append(("create", key, patch["title"]))
        if dry:
            continue
        try:
            r = apply("create", patch=patch, request_id=rid, reason="v227 System map: open problem for its owner")
            cards[key] = {"task_id": r["task"]["id"], "status": "open", "title": patch["title"], "owner": patch["owner"], "n": n,
                          "at": _iso(_now())}
        except WP.WorkPlanningError as exc:
            if getattr(exc, "code", "") == "request_conflict":
                cards[key] = {"task_id": WP._source_id("manual:" + rid), "status": "open", "title": patch["title"], "n": n,
                              "at": _iso(_now())}
            else:
                acts.append(("error", key, str(exc)[:200]))
    board = None
    for key, c in cards.items():
        if c.get("status") != "open" or key in want:
            continue
        acts.append(("close", key, c["task_id"]))
        if dry:
            continue
        if board is None:
            board = {x["id"]: x for x in WP.view(include_all=True).get("all_tasks") or []}
        t = board.get(c["task_id"])
        if t and t.get("status") not in ("done", "cancelled"):
            try:
                apply("status", task_id=c["task_id"], patch={"status": "done", "done_evidence": "System map: the node(s) now show working ("
                                                                 + _iso(_now()) + ")"},
                      request_id=f"v227-sysmap-done-{key}-{c.get('n') or 0}", reason="v227 System map: fixed")
            except WP.WorkPlanningError as exc:
                acts.append(("error", key, str(exc)[:200]))
                continue
        c.update(status="closed", closed_at=_iso(_now()))
    if not dry:
        state["updated_at"] = _iso(_now())
        _write(CARDS, state)
    return acts


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "show"
    if cmd in ("build", "run"):
        snap = build()
        _write(SNAP, snap)
        print("system map:", json.dumps(snap["counts"]))
        if cmd == "run":
            for a in sync_cards(snap):
                print("card", *a)
    elif cmd == "cards":
        snap = snapshot(10 ** 9)
        for a in sync_cards(snap, dry="--dry" in argv):
            print("card", *a)
    else:
        snap = build()
        for s in snap["sections"]:
            print(f"== {s['id']} {s['title']} [{s['status']}]")
            for n in s["nodes"]:
                print(f"  {n['id']:4} {n['status']:8}{' (waiting)' if n['waiting'] else ''} {n['text']}")
        for e in snap["edges"]:
            if e["status"] != "working":
                print(f"  edge {e['from']}->{e['to']} {e['status']} {e['evidence']}")
        print(json.dumps(snap["counts"]))


if __name__ == "__main__":
    main(sys.argv)
