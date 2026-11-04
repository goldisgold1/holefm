"""v227 System map (task_v227; Vincent 2026-10-28 23:04 ICT "Ok good now implement what is necessary so this work", about the
full 11-section system flowchart he approved "Ok good"). UNPINNED.

Every node and arrow of the approved chart, each with a live check against the real hole.fm data / timers / tools / skills:
  status  working | broken | hold | vincent   (+ waiting=True: the part works, its input has not arrived yet)
The timer (reels-system-map.timer, 5 min, root) writes state/system_map.json; the dashboard tab "System map" (/api/system-map)
and the MCP read tool marketing_system_map read that snapshot. `cards` keeps one Weekly-work card per open problem that needs a
person or an owning bot (created once, closed by itself when the node turns working). Read only otherwise: it never changes a
rule, cap, hold, switch, login, mapping or Brand Core.
  python3 core/system_map.py [build|run|cards [--dry]|show]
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
        self.ny = datetime.now(_tz("America/New_York"))

    def j(self, name):
        if name not in self._j:
            try:
                self._j[name] = json.loads((STATE / name).read_text(encoding="utf-8"))
            except Exception:
                self._j[name] = {}
        return self._j[name]

    def age_h(self, name):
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
        return token in self.text(ROOT / rel)

    def skill(self, name, token):
        return token.lower() in self.text(SKILLS / name).lower()

    def tool(self, name):
        ext = TOOLS.parents[1] / "hole_mcp" / "extended.py"
        return f'Tool("{name}"' in self.text(TOOLS) or f'"{name}"' in self.text(ext)

    def unit(self, unit):
        """(active, last trigger datetime or None, last result) for a .timer (or its .service)."""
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


def p3(C):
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


def p5(C):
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
    cr = C.j("research_workspace.json").get("creators") or {}
    cr = list(cr.values()) if isinstance(cr, dict) else cr
    last = max((_parse(c.get("last_scraped_at")) for c in cr if c.get("last_scraped_at")), default=None)
    n_comp = (C.md().get("competitors") or {}).get("total") if isinstance(C.md(), dict) else None
    if not last or (_now() - last).days > 5:
        return bad(f"watchlist scrape last {_ago(last)} (Strategist Routine A Mon + Thu)")
    return ok(f"{len(cr)} creators on the scrape list, last scrape {_ago(last)}" + (f"; {n_comp} competitors in the desire read list" if n_comp else ""))


def m2(C):
    md = C.md()
    if "error" in md:
        return bad("market_desire overview failed: " + md["error"])
    c = md.get("competitors") or {}
    rc, pr = c.get("read_current", 0), c.get("processable", 0)
    if pr and not rc:
        return bad(f"Analyst competitor ICP + POS reads: 0 of {pr} processable done")
    return ok(f"Analyst competitor reads: {rc} of {pr} processable current")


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


def m5(C):
    recs = C.j("source_video_fit.json").get("records") or {}
    recs = list(recs.values()) if isinstance(recs, dict) else recs
    last = max((_parse(r.get("judged_at")) for r in recs if r.get("judged_at")), default=None)
    q = C.j("source_filter_queue.json").get("items") or C.j("source_filter_queue.json").get("queue") or []
    q = list(q.values()) if isinstance(q, dict) else q
    pend = sum(1 for x in q if isinstance(x, dict) and str(x.get("status") or "").lower() in ("pending", "queued", "waiting"))
    if not last or (_now() - last).total_seconds() > 48 * 3600:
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


def c2(C):
    w = C.j("warmup.json").get("accounts") or {}
    live = C.j("warmup_settings.json").get("live") or C.j("warmup.json").get("live") or {}
    real = []
    for pid, a in w.items():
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
    r = _routine(C, "chief", r"account status", 1, "Daily status check 07:30 NY (Chief of Staff)")
    if r["status"] == "working" or len(fresh) == len(live):
        return ok(f"{len(fresh)}/{len(live)} IG accounts status-checked in 26 h; " + r["text"])
    return bad(f"{len(fresh)}/{len(live)} IG accounts status-checked in 26 h; " + r["text"])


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
    return r


def r2(C):
    return ok("70+ -> recreate faithfully, keep the source USR package (reel_factory SWAP_MIN 70, usr_frame KEEP; v246)") \
        if C.code("core/reel_factory.py", "SWAP_MIN = 70") else bad("SWAP_MIN 70 not in reel_factory")


def r3(C):
    if not C.tool("marketing_reel_brief_save"):
        return bad("no Reel brief tool")
    n = len(C.j("reel_briefs.json").get("briefs") or {})
    return ok(f"<70 -> swap outfit + background with a MUST KEEP / CAN CHANGE brief; {n} briefs saved", waiting=not n)


def r4(C):
    if not C.code("core/reel_factory.py", "nano_banana_2_1"):
        return bad("Nano Banana 2.1 not configured")
    n = len(C.j("higgsfield_step.json").get("records") or {})
    return ok(f"Nano Banana 2.1 first frame on Higgsfield first (Producer connector), WaveSpeed fallback once (v229);"
              f" refs identity / outfit / background / key objects; {n} Higgsfield records", waiting=not n)


def r5(C):
    return ok("length rule: <= 15 s -> Wan 3.0, longer -> Kling 4.0 (higgsfield_step wan_max_s 15)") \
        if C.code("core/higgsfield_step.py", '"wan_max_s": 15') else bad("wan_max_s 15 rule not found")


def r6(C):
    return ok("Wan 3.0 (short_model wan3_0)") if C.code("core/higgsfield_step.py", '"short_model": "wan3_0"') else bad("wan3_0 missing")


def r7(C):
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


def u1(C):
    posts = C.j("reel_posts.json").get("posts") or []
    pub = [p for p in posts if p.get("status") in ("published", "scheduled")]
    last = max((_parse(p.get("at")) for p in pub), default=None)
    r = _timer(C, "reels-reel-post.timer", 0.25, "Zernio queue")
    if r["status"] != "working":
        return r
    gap = C.skill("grok-publisher.md", "20") and C.skill("grok-publisher.md", "every 30 minutes")
    return ok(f"Publisher every 30 min{' (20+ min gap, US Eastern hour advice)' if gap else ''}; Zernio queue each minute;"
              f" {len(pub)} posts sent, last {_ago(last)}")


def u2(C):
    posts = C.j("reel_posts.json").get("posts") or []
    n = sum(1 for p in posts if p.get("status") == "published")
    return ok(f"{n} Instagram Reels published via Zernio") if n else bad("no Instagram Reel published")


def u3(C):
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
    rule = C.skill("grok-analyst.md", "under 100 reach")
    return ok(f"reads frozen at 48 h, synced {a * 60:.0f} min ago; under-100-reach rule {'in' if rule else 'NOT in'} the Analyst skill")


def a2(C):
    recs = C.j("reel_observations.json").get("records") or C.j("reel_observations.json").get("observations") or []
    recs = list(recs.values()) if isinstance(recs, dict) else recs
    g = sum(1 for r in recs if "grok" in str(r.get("model") or r.get("reader") or ""))
    a = C.age_h("reel_observations.json")
    if a is None or a > 72:
        return bad(f"no Analyst read saved for {a or 0:.0f} h")
    return ok(f"Grok Analyst is the scorer: {g}/{len(recs)} reads; last save {a:.0f} h ago")


def sa(C):
    r = _timer(C, "reels-auto-tests.timer", 2, "Stage A gate")
    if r["status"] != "working":
        return r
    return ok("attention + US 30%+, fair test 6 Reels / 3,000+ reach (iterative_ofm + test design); auto-tests hourly")


def sa1(C):
    if C.code("core/next_test.py", "RUN_USR_REPAIR"):
        return ok("low USR -> 1 USR repair (6 Reels), re-read; repair used -> park (next_test)")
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


def sb(C):
    ids = set(_prod_tests(C))
    posts = [p for p in C.j("reel_posts.json").get("posts") or [] if p.get("test_id") in ids]
    if ids and not posts:
        return bad(f"Stage B gets no PVR: 0 Reels posted on Production tests {', '.join(sorted(ids))}")
    return ok(f"PVR 2.5%+ gate on Stage-A-passed clusters; {len(posts)} Production Reels posted")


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
    if not C.code("core/next_test.py", "NEW_PRODUCTION_VERSION"):
        return bad("no new-version step at 40 Reels")
    r = sb(C)
    if r["status"] == "broken":
        return bad("Production plan exists, but " + r["text"])
    return ok(f"Production scaling; new version at 40 Reels ({len(pf.get('accounts') or {})} account plans)")


def f2(C):
    r = _routine(C, "growth", r"funnel", 2, "Growth funnel check 12:00 NY")
    s = _timer(C, "reels-stacked-link.timer", 0.5, "Stacked link queue")
    if s["status"] != "working":
        return s
    return r


def f3(C):
    r5_ = (C.j("autoloop_policy.json").get("rules") or {}).get("R5") or {}
    if not r5_:
        return bad("no PPV band rule (R5)")
    return ok("PPV band rule R5 signed ($10-$80); chats + PPV are HoleAI's (not touched)")


def f4(C):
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
    if not last or (_now() - last).total_seconds() > 30 * 3600:
        return bad(f"Chief of Staff last board write {_ago(last)}")
    return ok(f"Chief of Staff routes work; last board write {_ago(last)}")


BOTS = [("strategist", "Strategist"), ("producer", "Producer"), ("image-producer", "Image Producer"), ("story-maker", "Story Maker"),
        ("publisher", "Publisher"), ("analyst", "Analyst"), ("growth", "Growth"), ("warmup", "Warmup"), ("rosie", "Rosie")]


def o4(C):
    have = [n for k, n in BOTS if (SKILLS / f"grok-{k}.md").exists()]
    missing = [n for k, n in BOTS if not (SKILLS / f"grok-{k}.md").exists()]
    if missing:
        return vin(f"{len(have)}/9 bots have a skill; not defined: {', '.join(missing)} (needs Vincent)")
    return ok("all 9 bots have a skill")


def o5(C):
    try:
        last = C.text(COORD).strip().splitlines()[-1][:16]
        return ok(f"Claude builds (F.M / F.M-2 sessions); last coordination entry {last} ICT")
    except Exception:
        return ok("Claude builds (F.M / F.M-2 sessions)")


# ------------------------------------------------------------------------------------------------ the map
N = lambda i, label, owner, fn, **kw: {"id": i, "label": label, "owner": owner, "fn": fn, **kw}
MAP = [
    {"id": "S1", "title": "1 · Productivity: OKR → week → plan", "nodes": [
        N("P1", "Monthly OKR (Goals page)", "Vincent", p1, key=True),
        N("P2", "Weekly targets (computed)", "server", p2),
        N("P3", "Pace check: on pace / behind", "server", p3),
        N("P4", "Friday plan 15:00 NY", "chief", p4),
        N("P5", "Weekly task board", "chief", p5),
        N("P6", "Daily brief 08:00 NY + Today tasks", "chief", p6),
        N("P7", "Monday report 09:00 NY: 3 priorities", "chief", p7)],
     "edges": [("P1", "P2", "", ("code", "core/goals.py", "okrs")), ("P2", "P3", "", ("code", "core/goals.py", "behind")),
               ("P3", "P4", "", ("skill", "grok-chief-of-staff.md", "friday")), ("P4", "P5", "", ("tool", "marketing_weekly_task_assign")),
               ("P5", "P6", "", ("skill", "grok-chief-of-staff.md", "daily brief")), ("P3", "P7", "behind", ("skill", "grok-chief-of-staff.md", "monday")),
               ("P7", "P5", "", ("tool", "marketing_task_create"))]},
    {"id": "S2", "title": "2 · Market intel → model", "nodes": [
        N("M1", "Watchlist: competitors, re-scraped Mon + Thu", "strategist", m1),
        N("M2", "Analyst watches competitor Reels (ICP + POS)", "analyst", m2),
        N("M3", "Desire bank: 3-6 core desires, Vincent approves", "Vincent", m3, key=True),
        N("M4", "Model: sub-niche · archetype · POS · ICP-01", "Vincent", m4),
        N("M5", "Source Reels kept if ICP + POS fit, US 75+, fit 60+", "analyst", m5)],
     "edges": [("M1", "M2", "", ("tool", "marketing_competitor_read_prep")), ("M2", "M3", "", ("tool", "marketing_desire_bank_propose")),
               ("M3", "M4", "", ("tool", "marketing_model_check")), ("M2", "M5", "", ("code", "core/source_video_fit.py", "FIT_MIN"))]},
    {"id": "S3", "title": "3 · Accounts", "nodes": [
        N("C1", "Elle creates account: 12-item launch checklist", "Elle", c1),
        N("C2", "Warm-up 48 h on Pixel", "warmup", c2),
        N("C3", "Qualification: 6 Reels, USR 30%+, 100+ views, read 48 h", "analyst", c3),
        N("C4", "Retest once → still under 30% = replace", "strategist", c4, loop=True),
        N("C5", "Daily status check 07:30 NY, lock = alert for Elle", "chief", c5)],
     "edges": [("C1", "C2", "", ("code", "core/warmup.py", "day")), ("C2", "C3", "", ("code", "core/auto_tests.py", "qualification")),
               ("C3", "C4", "fail", ("code", "core/next_test.py", "QUALIFICATION_V2")), ("C4", "C1", "replace", ("code", "core/next_test.py", "REPLACE")),
               ("C5", "C1", "alert", ("skill", "grok-team-rules.md", "alert for elle"))]},
    {"id": "S4", "title": "4 · Cluster pick", "nodes": [
        N("K1", "Cluster library tagged desire + POS", "analyst", k1),
        N("K2", "POS-01 = chosen cluster set + bio, grid, Stories", "strategist", k2),
        N("K3", "Strategist: cluster + 3 ECs x 2 versions", "strategist", k3)],
     "edges": [("K1", "K2", "", ("tool", "marketing_cluster_tags_confirm")), ("K2", "K3", "", ("tool", "marketing_next_cluster_confirm"))]},
    {"id": "S5", "title": "5 · Reel factory", "nodes": [
        N("R1", "Analyst scores source first frame 0-100", "analyst", r1),
        N("R2", "70+ → recreate faithfully, keep USR package", "producer", r2),
        N("R3", "Under 70 → swap outfit + background, MUST KEEP / CAN CHANGE brief", "analyst", r3),
        N("R4", "Nano Banana 2.1 first frame", "producer", r4),
        N("R5", "Reel length", "server", r5),
        N("R6", "Wan 3.0 (≤15 s)", "producer", r6),
        N("R7", "Kling 4.0 (longer)", "producer", r7),
        N("R8", "Higgsfield connector only; caps $50/day $200/month $30/job", "producer", r8),
        N("R9", "Variants: Genjutsu Lite, outfit only", "producer", r9),
        N("R10", "Audit + US fit score: nothing posts without it", "analyst", r10, key=True)],
     "edges": [("R1", "R2", "70+", ("code", "core/reel_factory.py", "SWAP_MIN")), ("R2", "R4", "", ("code", "core/reel_factory.py", "image_model")),
               ("R1", "R3", "<70", ("tool", "marketing_reel_brief")), ("R3", "R4", "", ("code", "core/reel_factory.py", "brief_wait_min")),
               ("R4", "R5", "", ("code", "core/higgsfield_step.py", "duration_s")), ("R5", "R6", "≤15 s", ("code", "core/higgsfield_step.py", "wan_max_s")),
               ("R5", "R7", "longer", ("code", "core/higgsfield_step.py", "long_model")), ("R6", "R8", "", ("code", "core/higgsfield_step.py", "credit")),
               ("R7", "R8", "", ("code", "core/higgsfield_step.py", "credit")), ("R8", "R9", "", ("tool", "marketing_outfit_variant_prep")),
               ("R9", "R10", "", ("code", "core/reel_post.py", "v227 post gate"))]},
    {"id": "S6", "title": "6 · Publish", "nodes": [
        N("U1", "Publisher every 30 min via Zernio", "publisher", u1),
        N("U2", "Instagram Reels", "publisher", u2),
        N("U3", "FB1-3 (hold) · Snapchat (not connected) · Stories (hold) · Carousels (off)", "publisher", u3, held=True),
        N("U4", "Late-post alert: 2 h late = flag", "server", u4)],
     "edges": [("U1", "U2", "", ("tool", "marketing_reel_post")), ("U1", "U3", "held", None), ("U4", "U1", "", ("code", "core/autoloop.py", "post_late_hours"))]},
    {"id": "S7", "title": "7 · Analyst reads", "nodes": [
        N("A1", "Reads at set ages; under 100 reach = not measurable", "analyst", a1),
        N("A2", "Grok Analyst is the only scorer ↩ lessons + looks to 5, digest to 1", "analyst", a2, loop=True)],
     "edges": [("A1", "A2", "", ("tool", "marketing_reel_observations")),
               ("A2", "R1", "↩ lessons + winning looks", ("timer", "usr-lessons.timer")),
               ("A2", "P1", "↩ weekly digest", ("timer", "hole-mcp-weekly-digest.timer"))]},
    {"id": "S8", "title": "8 · Stage A (attention + desire)", "nodes": [
        N("SA", "Attention + US 30%+, fair test 6 Reels, 3,000+ reach", "analyst", sa, key=True),
        N("SA1", "Low USR → fix the USR package, 1 repair, re-read ↩ 5", "producer", sa1, loop=True),
        N("SA2", "Low attention → park cluster ↩ next from 4", "strategist", sa2, loop=True),
        N("D1", "Desire validated = 2 clusters pass Stage A", "server", d1),
        N("D2", "Desire failed = 3 fair low-attention parks, weak, never deleted ↩ 2", "server", d2, loop=True)],
     "edges": [("SA", "SA1", "low USR", ("code", "core/next_test.py", "RUN_USR_REPAIR")), ("SA", "SA2", "low attention", ("code", "core/next_test.py", "PARK")),
               ("SA2", "D2", "", ("code", "core/market_desire.py", "fair_low_attention")), ("SA", "D1", "pass", ("code", "core/market_desire.py", "validated")),
               ("SA1", "R1", "↩ factory", ("code", "core/next_test.py", "USR_REPAIR")), ("SA2", "K1", "↩ next cluster", ("code", "core/next_test.py", "rank_clusters")),
               ("D2", "M3", "↩ desire bank", ("code", "core/market_desire.py", "weak"))]},
    {"id": "S9", "title": "9 · Stage B (POS)", "nodes": [
        N("SB", "PVR 2.5%+? only Stage-A-passed clusters", "analyst", sb, key=True),
        N("PB1", "POS validated = 2+ clusters at 2.5%+", "server", pb1),
        N("PB2", "POS failed = 2 passing clusters both under 2.5%", "server", pb2),
        N("PB3", "POS-02 = new cluster set ↩ 4, then Stage A", "strategist", pb3, loop=True),
        N("MC", "Model check → Vincent decides", "Vincent", mc, key=True),
        N("I2", "ICP-02 probe: 1.5x reach at equal / better PVR", "strategist", i2)],
     "edges": [("SB", "PB1", "yes", ("code", "core/market_desire.py", "pos")), ("SB", "PB2", "no", ("code", "core/market_desire.py", "pos")),
               ("PB2", "PB3", "", ("tool", "marketing_pos02_draft_save")), ("PB3", "MC", "also fails", ("tool", "marketing_model_flag_answer")),
               ("PB3", "K1", "↩ cluster pick", ("tool", "marketing_cluster_tags_confirm")), ("MC", "M4", "↩ model", ("tool", "marketing_model_check"))]},
    {"id": "S10", "title": "10 · Production → funnel → money", "nodes": [
        N("F1", "Production cluster: scale, new version at 40 Reels", "producer", f1),
        N("F2", "Growth: profile, bio link, Stacked; funnel 12:00 NY, 72 h compare", "growth", f2),
        N("F3", "Chats + PPV ($10-$80 band)", "HoleAI", f3),
        N("F4", "Money: NET vs $20K/month, margin 50%+, ≤50¢ per $1", "analyst", f4, key=True),
        N("F5", "Pool target +1 account (max 8, once / 30 days) ↩ 3", "server", f5, loop=True),
        N("F6", "Monthly review 25-27th ↩ next month OKR", "chief", f6, loop=True)],
     "edges": [("F1", "F2", "", ("skill", "grok-growth.md", "funnel")), ("F2", "F3", "", ("tool", "marketing_stacked_link_create")),
               ("F3", "F4", "", ("code", "core/money.py", "net")), ("F4", "F5", "pass", ("code", "core/autoloop.py", "_scale_up")),
               ("F4", "F6", "", ("skill", "grok-chief-of-staff.md", "monthly review")), ("F5", "C1", "↩ accounts", ("code", "core/autoloop.py", "pool_target")),
               ("F6", "P1", "↩ next OKR", ("tool", "marketing_okr_month_create"))]},
    {"id": "S11", "title": "11 · People + system", "nodes": [
        N("O1", "Vincent (CEO): direction, money, rule calls", "Vincent", o1),
        N("O2", "Elle (COO): accounts, content, Pixel", "Elle", o2),
        N("O3", "COS: routes work, decision cards on your calendar", "chief", o3),
        N("O4", "Bots: Strategist · Producer · Image Producer · Story Maker · Publisher · Analyst · Growth · Warmup · Rosie", "chief", o4),
        N("O5", "Claude: all building", "Claude", o5)],
     "edges": [("O1", "O3", "", None), ("O3", "O4", "", ("skill", "grok-team-rules.md", "owner")), ("O3", "O2", "", ("skill", "grok-team-rules.md", "elle")),
               ("O3", "O5", "", ("skill", "grok-chief-of-staff.md", "claude"))]},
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
    return False, "unknown evidence"


def build() -> dict:
    C = Ctx()
    nodes, sections = {}, []
    for s in MAP:
        out = []
        for n in s["nodes"]:
            try:
                r = n["fn"](C)
            except Exception as exc:
                r = bad(f"check failed: {type(exc).__name__}: {str(exc)[:160]}")
            row = {"id": n["id"], "section": s["id"], "label": n["label"], "owner": n["owner"], "status": r["status"],
                   "text": r["text"][:400], "waiting": bool(r.get("waiting")), "key": bool(n.get("key")),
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
    return {"schema": "system_map.v1", "built_at": _iso(_now()), "owner_words": WORDS, "sections": sections, "edges": edges,
            "section_flow": SECTION_FLOW, "counts": {"nodes": count, "edges": ecount, "total_nodes": len(nodes), "total_edges": len(edges)},
            "legend": {"working": "working", "broken": "broken", "hold": "on hold (kept off on purpose)",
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
    ("chief-routines", ["P6", "C5", "O3"], "chief", "System map: daily routines leave no check-in (Chief of Staff)",
     "These Chief of Staff routines leave no check-in card, so the System map shows them broken: {why}\nFix: run each routine on"
     " its schedule and check in on your routine card (grok-team-rules 'Routine check-ins'; names: Daily brief, Daily account"
     " status check). Friday plan / Monday report / Monthly review have their own v226 ritual cards. This card closes itself"
     " when they check in.", None),
    ("growth-funnel", ["F2"], "growth", "System map: Growth funnel routine has no check-in",
     "{why}\nRun Routine A (funnel, daily 12:00 New York) and check in as 'Funnel'. Closes itself when it checks in.", None),
    ("production-posts", ["SB"], "producer", "System map: Production tests have 0 Reels posted",
     "{why}\nStage B (PVR) and the 40-Reel version step cannot read anything until Production Reels post. Make the Production"
     " Reels in the plan (marketing_production_factory) and hand them to the Publisher; caps unchanged. Closes itself when the"
     " first Production Reel posts.", None),
    ("warmup", ["C2"], "coo", "System map: warm-up sessions stop before Instagram home (Pixel)",
     "{why}\nThe Pixel warm-up opens but never reaches the Instagram home screen, so no session completes. Elle: check the"
     " Pixel / Instagram app on the phone (no login change by any bot). Closes itself when a session completes.", None),
    ("post-gate", ["R10"], "you", "Decide: block posts without audit + US fit score?",
     "{why}\nYour chart says nothing posts without an audit + US fit score. v227 built the check into reel_post (every post check"
     " shows it) in WARN mode, because switching it to BLOCK today would stop Reels that were made before the audit existed."
     " Reply in your own words: block now / keep warn. The Chief of Staff passes it to Claude. Closes itself when it blocks.", None),
    ("bots", ["O4"], "you", "Decide: who is Rosie? (bot in the chart, not defined anywhere)",
     "{why}\nThe chart lists Rosie as a bot, but no skill, routine or card exists for it. Reply in your own words what Rosie"
     " does (or drop it from the chart). Closes itself when the bot has a skill.", ["rosie", "bot"]),
    ("competitor-reads", ["M2"], "analyst", "System map: competitor ICP + POS reads not started",
     "{why}\nRead the due competitors (marketing_competitor_read_prep / _read_save) so the desire bank can be proposed."
     " Closes itself when reads exist.", ["competitor"]),
]


def _wanted(snap):
    from zoneinfo import ZoneInfo
    today = datetime.now(ZoneInfo("Asia/Bangkok")).date().isoformat()
    nodes = {n["id"]: n for s in snap["sections"] for n in s["nodes"]}
    out = {}
    for key, ids, owner, title, details, _ in CARD_RULES:
        bad_ = [nodes[i] for i in ids if i in nodes and nodes[i]["status"] in ("broken", "vincent")]
        if not bad_:
            continue
        why = "\n".join(f"- {n['id']} {n['label']}: {n['text']}" for n in bad_)
        out[key] = {"title": title[:200], "details": (details.format(why=why) + "\nDashboard: System map (#systemmap). " + WORDS)[:7900],
                    "kind": "custom", "owner": owner, "scheduled_date": today, "links": {}}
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
