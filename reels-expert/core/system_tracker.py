"""System Tracker (brief 2026-11-05 from COS Secretary 2 for Vincent: "Merge it into 1 master 1 and brief my claude on to build
a custom System tracker ( upgrade to the pipeline) to display all my system if anything turn red ... so we could solve
bottlekneck easier"; Vincent to PC Claude: "You build it, stop Coder"). UNPINNED, new file.

Every box of the master flowchart is colored by a check of real OUTPUT (is work flowing, how old is the oldest waiting item),
never by wiring. Thresholds live in ONE file: state/system_tracker_config.json. Zero model calls, no paid provider calls:
it only reads local state files, the bridge queue (read-only sqlite), systemd and df.
  python3 core/system_tracker.py [run|show]
run  -> state/system_tracker.json (snapshot for /api/system-tracker) + state/system_tracker_history.json (since + 14 days)
Read only against the rest of hole.fm: it never changes a rule, cap, hold, switch, login, mapping, Brand Core or message.
Phase 1: no cards, no wakes (phase 2).
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(os.environ.get("ST_ROOT") or Path(__file__).resolve().parents[1])
STATE = Path(os.environ.get("ST_STATE_DIR") or ROOT / "state")
CONFIG = STATE / "system_tracker_config.json"
SNAP = STATE / "system_tracker.json"
HIST = STATE / "system_tracker_history.json"
QUEUE = Path(os.environ.get("ST_QUEUE") or "/var/lib/dot-bridge/queue.sqlite")
ICT = timezone(timedelta(hours=7))
RANK = {"red": 3, "yellow": 2, "green": 1, "grey": 0}

sys.path.insert(0, str(ROOT / "core"))


def now():
    return datetime.now(timezone.utc)


def parse(s):
    if s in (None, ""):
        return None
    try:
        if isinstance(s, (int, float)):
            v = float(s)
            return datetime.fromtimestamp(v / 1000 if v > 1e11 else v, timezone.utc)
        s = str(s).strip().replace("Z", "+00:00")
        if re.fullmatch(r"\d{4}-\d\d-\d\d", s):
            s += "T00:00:00+00:00"
        d = datetime.fromisoformat(s.replace(" ", "T", 1))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def hours_since(dt):
    return None if not dt else max(0.0, (now() - dt).total_seconds() / 3600)


def ict(dt):
    return dt.astimezone(ICT).strftime("%b %-d, %H:%M ICT") if dt else ""


def ago(h):
    if h is None:
        return "never"
    if h < 1:
        return f"{int(h * 60)} min"
    if h < 48:
        return f"{h:.0f} h"
    return f"{h / 24:.0f} days"


class Ctx:
    """Cached readers. A missing file is a finding (grey/red per box), never a crash."""

    def __init__(self):
        self._j = {}
        self._db = None
        self.seen = set()   # L31: the state files the current check read (its inputs)

    def j(self, name):
        self.seen.add(name)
        if name not in self._j:
            p = Path(name) if name.startswith("/") else STATE / name
            try:
                self._j[name] = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                self._j[name] = None
        return self._j[name]

    def mtime_h(self, name):
        self.seen.add(name)
        p = Path(name) if name.startswith("/") else STATE / name
        try:
            return (time.time() - p.stat().st_mtime) / 3600
        except OSError:
            return None

    def q(self, sql, args=()):
        try:
            if self._db is None:
                self._db = sqlite3.connect(f"file:{QUEUE}?mode=ro", uri=True, timeout=5)
            return self._db.execute(sql, args).fetchall()
        except Exception:
            return None

    def unit(self, unit, *props):
        try:
            out = subprocess.run(["systemctl", "show", unit, "--no-pager", *[f"-p{p}" for p in props]],
                                 capture_output=True, text=True, timeout=10).stdout
            return dict(x.split("=", 1) for x in out.splitlines() if "=" in x)
        except Exception:
            return {}

    def timer_last(self, timer):
        """hours since the timer's service last ran (LastTriggerUSec), None if never/unknown."""
        kv = self.unit(timer, "LastTriggerUSecMonotonic", "LastTriggerUSec", "ActiveState")
        v = kv.get("LastTriggerUSec", "")
        m = re.search(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)( \w+)?", v)
        if not m:
            return None, kv.get("ActiveState")
        try:
            out = subprocess.run(["date", "-d", m.group(0), "+%s"], capture_output=True, text=True, timeout=5).stdout.strip()
            return (time.time() - int(out)) / 3600, kv.get("ActiveState")
        except Exception:
            return None, kv.get("ActiveState")


# ---------- result helpers ----------
def R(status, face, *, value=None, threshold="", evidence="", queue=0, oldest_h=None, phase="live"):
    return {"status": status, "face": face, "value": value, "threshold": threshold, "evidence": evidence,
            "queue": queue or 0, "oldest_h": oldest_h, "phase": phase}


def pending(why):
    return R("grey", "not measured yet", evidence=why, phase="pending")


CHECKS = {}


def check(name):
    def deco(fn):
        CHECKS[name] = fn
        return fn
    return deco

# ---- checks are inserted here ----
def L(x):
    return list(x.values()) if isinstance(x, dict) else (x or [])


def banner(cx):
    return ((cx.j("goals_banner_cache.json") or {}).get("data")) or {}


def by_label(rows, label):
    for r in rows or []:
        if str(r.get("label", "")).lower().startswith(label.lower()):
            return r
    return None


def sysmap_node(cx, nid):
    for s in (cx.j("system_map.json") or {}).get("sections") or []:
        for n in s.get("nodes") or []:
            if n.get("id") == nid:
                return n
    return {}


def wakes(cx, bot, states=("woken", "acked", "ready", "held", "failed"), event=None):
    return [w for w in L((cx.j("wake_items.json") or {}).get("items"))
            if w.get("bot") == bot and w.get("state") in states and (event is None or w.get("event") == event)]


def unposted_ready(cx, max_age_days=21):
    """Finished Reels (Publisher post_ready items) that are not posted yet. A wake item marked skipped or held is not a post:
    the Reel still waits (on Nov 5 the 8 C2 Production Reels waiting for captions all went to 'skipped'), so it counts until
    reel_posts.json has its rv_id published (Vincent's review, Nov 6). Items older than max_age_days drop out."""
    ps = L((cx.j("reel_posts.json") or {}).get("posts"))
    posted = {str(p.get("rv_id")) for p in ps if p.get("status") == "published" and p.get("rv_id")}
    seen, out = set(), []
    for w in wakes(cx, "publisher", states=("woken", "ready", "acked", "skipped", "held"), event="post_ready"):
        ref = str(w.get("ref") or w.get("key") or "")
        age = hours_since(parse(w.get("ready_since") or w.get("created_at")))
        if ref in posted or ref in seen or (age is not None and age > max_age_days * 24):
            continue
        seen.add(ref)
        out.append(w)
    return out


def funnel(cx, days="7"):
    """per-step totals across accounts (Production + pre-Production activity) from the funnel cache."""
    c = cx.j("funnel_period_cache.json") or {}
    keys = sorted([k for k in c if k.split("|")[1] == days])
    if not keys:
        return {}, None
    v = c[keys[-1]][1]
    tot = {}
    for a in v.get("accounts") or []:
        for steps in ((a.get("steps") or []), ((a.get("preview") or {}).get("steps") or [])):
            for st in steps:
                if isinstance(st.get("value"), (int, float)):
                    tot[st["key"]] = tot.get(st["key"], 0) + st["value"]
    return tot, v.get("generated_at")


def month_frac():
    t = now().astimezone(ICT)
    first = t.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    nxt = (first + timedelta(days=32)).replace(day=1)
    return (t - first).total_seconds() / (nxt - first).total_seconds()


# ---------------- Goal and money ----------------
@check("net_plan")
def _net_plan(cx, c):
    d = banner(cx)
    net = next((m.get("value") for m in d.get("money") or [] if m.get("id") == "net"), None)
    if net is None:
        return R("grey", "NET not read yet", evidence="goals_banner_cache.json money[net] missing")
    goal = cfg_goal(cx)
    plan = goal * month_frac()
    pct = 100 * net / plan if plan else 0
    st = "red" if pct < c["red_below_pct"] else "yellow" if pct < c["yellow_below_pct"] else "green"
    tr = d.get("tracker") or {}
    return R(st, f"${net:,.0f} this month vs ${plan:,.0f} pro-rated ({pct:.0f}%)", value=pct,
             threshold=f"red under {c['red_below_pct']}% of ${goal:,.0f}/month pro-rated, yellow under {c['yellow_below_pct']}%",
             evidence=f"Stacked calendar month (goals banner). Draft Nov plan on the Goals board: ${tr.get('plan_today', 0):,.0f} expected today of $2,000.")


def cfg_goal(cx):
    # 2026-11-06 PC-Claude: Vincent signed the $200K path ("Sign the 200k"): this month's SIGNED NET goal is the goal;
    # the config default only applies to a month with no signed goal.
    try:
        mk = now().astimezone(ICT).strftime("%Y-%m")
        g = next((x for x in (cx.j("goals_plan.json") or {}).get("goals") or [] if x.get("id") == f"net-{mk}"
                  and x.get("state") == "active" and not x.get("draft") and x.get("target")), None)
        if g:
            return float(g["target"])
    except Exception:  # noqa: BLE001
        pass
    return float((cx.cfg.get("goal") or {}).get("month_net_usd") or 20000)


@check("margin")
def _margin(cx, c):
    m = (cx.j("autoloop.json") or {}).get("money") or {}
    if "margin_pct" not in m:
        return R("grey", "money check not read", evidence="autoloop.json money missing")
    mg, cost, profit = m.get("margin_pct"), m.get("cost_per_net"), m.get("profit")
    st = "red" if (profit or 0) < c["red_below_profit_usd"] else (
        "yellow" if mg < c["yellow_below_margin_pct"] or (cost or 0) > c["yellow_above_cost_per_usd"] else "green")
    cal = {x.get("id"): x.get("value") for x in banner(cx).get("money") or []}
    return R(st, f"margin {mg:.1f}%, {cost * 100:.0f}¢ cost per $1 NET (30 days)", value=mg,
             threshold=f"red if profit under $0; yellow if margin under {c['yellow_below_margin_pct']}% or cost over {c['yellow_above_cost_per_usd'] * 100:.0f}¢ (R7 reads the 30-day number)",
             evidence=f"Autopilot money check: NET ${m.get('net', 0):,.0f}, direct cost ${m.get('direct_cost', 0):,.0f}, profit ${profit or 0:,.0f}. Calendar month: margin {cal.get('margin')}%, cost ${cal.get('cost')} per $1 (fixed costs land on day 1).")


@check("traced_sales")
def _traced(cx, c):
    # L04 2026-11-06 (Vincent: "let handle 2345"): judge on the Stacked per-fan read (stacked_net.json): this ICT month, or since
    # the first account link when the month has under $50 NET. All time stays low for good (September sales predate every link).
    # lights3-1202 C-LH46 (money build Dec 2: "says 100% while it counts same-day guesses"): the face splits traced exactly (a link
    # code or a Stacked paid link) from guessed (Stacked signup on the join day) and estimated (visitor share, never traced). The colour
    # follows R-NET-TRACE (traced includes the join-day guess; Vincent Dec 1 "the guess are enough, we just need rough estimates");
    # the number is the share traced EXACTLY. A read whose links did not answer (stacked_net_health ok false) is not measured.
    sn = cx.j("stacked_net.json") or {}
    hl = cx.j("stacked_net_health.json")
    if isinstance(hl, dict) and hl.get("ok") is False:
        return R("grey", "not measured: the last Stacked read failed (stacked_net_health ok false)", phase="stale_input",
                 evidence=f"stacked_net_health.json at {hl.get('at')}: unread links {hl.get('unread_links')}")
    mo, since, allt = sn.get("coverage_month") or {}, sn.get("coverage_since_links") or {}, sn.get("coverage") or {}
    win = mo if float(mo.get("net") or 0) >= 50 else since
    if win.get("net"):
        net, bb = float(win["net"]), win.get("by_basis") or {}
        if bb:
            ex = float(bb.get("exact") or 0) + float(bb.get("paid_link") or 0)
            gs, es, nt = (float(bb.get(k) or 0) for k in ("signup_guess", "visitor_estimate", "not_traced"))
            p = lambda x: 100 * x / net   # noqa: E731
            face = (f"{p(ex):.0f}% traced exactly, {p(gs):.0f}% guessed (signup on the join day)"
                    + (f", {p(es):.0f}% estimate (visitor share)" if es else "") + (f", {p(nt):.0f}% not traced" if nt else "")
                    + f" of ${net:,.0f} NET {win.get('label')}")
            return R("yellow" if p(ex + gs) < c["yellow_below_pct"] else "green", face, value=round(p(ex), 1),
                     threshold=(f"yellow when traced + guessed is under {c['yellow_below_pct']}% (R-NET-TRACE counts the join-day guess); "
                                "the number is the share traced exactly"),
                     evidence=(f"stacked_net.json {sn.get('built_ict')}: exact ${ex:,.0f} (link code {bb.get('exact')}, paid link "
                               f"{bb.get('paid_link')}), guessed ${gs:,.0f}, estimate ${es:,.0f}, not traced ${nt:,.0f}; all time "
                               f"{allt.get('traced_account_pct')}% (Sept sales predate every link)"))
        pct = float(win.get("traced_account_pct") or 0)
        return R("yellow" if pct < c["yellow_below_pct"] else "green",
                 f"{pct:.0f}% of NET {win.get('label')} traced to one account, exact and guessed not split (old read)",
                 value=pct, threshold=f"yellow under {c['yellow_below_pct']}%", evidence=f"stacked_net.json {sn.get('built_ict')}: no by_basis")
    cov = allt   # ap1128 (owner D3): the all-time Stacked read, not the old click model in net_attribution.json
    tot, att = cov.get("net_total"), float(cov.get("net_traced_account") or 0)
    if not tot:
        return R("grey", "no NET to trace yet", evidence="stacked_net.json coverage empty")
    pct = 100 * att / tot
    return R("yellow" if pct < c["yellow_below_pct"] else "green", f"{pct:.0f}% of NET traced to an account (${att:,.0f} of ${tot:,.0f}), exact and guessed not split",
             value=pct, threshold=f"yellow under {c['yellow_below_pct']}%", evidence=f"stacked_net.json (all time): {cov.get('fans')} fans, by method {cov.get('by_method')}")


# ---- lights3-1202 BOT-4 (Dec 2 bot drill: the connector has no rules read tool; bots read the copy HoleBot pulls every 5 min from
# /var/lib/holefm-sync-out over ssh as fmsync, staged by holefm-sync-stage.sh). The light: the staged copy's version = the live
# table's, and the bot server pulled it recently. The bot-side file itself is on the bot server (not readable from here).
RULES_STAGED = Path("/var/lib/holefm-sync-out/state/rules_of_record.md")
RULES_PULL_HOOK = None   # test hook: fn() -> datetime | None | "unreadable"


def _last_rules_pull():
    """The newest 'Accepted publickey for fmsync' in the sshd journal (3 h back): the bot server's sync pull. None = none seen;
    "unreadable" = the journal could not be read."""
    if RULES_PULL_HOOK:
        return RULES_PULL_HOOK()
    try:
        out = subprocess.run(["journalctl", "-u", "ssh", "-u", "sshd", "--since", "-3h", "-o", "short-iso", "--no-pager",
                              "-g", "Accepted publickey for fmsync"], capture_output=True, text=True, timeout=15)
    except Exception:  # noqa: BLE001
        return "unreadable"
    if out.returncode not in (0, 1):
        return "unreadable"
    last = None
    for ln in out.stdout.splitlines():
        try:
            last = datetime.fromisoformat(ln.split()[0])
        except (IndexError, ValueError):
            continue
    return last


@check("rules_sync")
def _rules_sync(cx, c):
    tab = cx.j("rules_of_record.json") or {}
    live = tab.get("version")
    if not live:
        return R("grey", "rule table not read", evidence="state/rules_of_record.json")
    try:
        head = RULES_STAGED.read_text(encoding="utf-8")[:300]
        m = re.search(r"version (\S+)", head)
        staged = m.group(1) if m else None
    except OSError:
        staged = None
    tab_h = cx.mtime_h("rules_of_record.json")
    pull = _last_rules_pull()
    thr = (f"red when the staged copy's version differs from the table for over {c['stage_red_min']} min, or the bot server's last "
           f"pull is over {c['red_over_min']} min old (none in 3 h = red); yellow over {c['yellow_over_min']} min")
    ev = f"table {live}; staged copy {staged or 'missing'} ({RULES_STAGED}); bot-server pulls from the sshd journal (user fmsync)"
    if staged != live:
        late = tab_h is not None and tab_h * 60 > c["stage_red_min"]
        return R("red" if late else "yellow", f"the bots' copy is version {staged or 'missing'}, the table is {live}"
                 + (" (staging stopped)" if late else " (staging in progress)"), value=None, threshold=thr, evidence=ev)
    if pull == "unreadable":
        return R("grey", f"staged copy is version {live}; the bot server's pulls could not be read", threshold=thr, evidence=ev)
    if pull is None:
        return R("red", f"the bot server has not pulled the rules in 3 h (its copy may be older than {live})", value=None,
                 threshold=thr, evidence=ev)
    mins = max(0.0, (now() - pull).total_seconds() / 60)
    st = "red" if mins > c["red_over_min"] else "yellow" if mins > c["yellow_over_min"] else "green"
    return R(st, f"bots read rules version {live}: the bot server pulled it {mins:.0f} min ago", value=round(mins, 1),
             threshold=thr, evidence=ev)


@check("goal_consistency")
def _goals(cx, c):
    tr = banner(cx).get("tracker") or {}
    month = now().astimezone(ICT).strftime("%Y-%m")
    card = next((x for x in tr.get("cards") or [] if x.get("month") == month), {})
    goal = cfg_goal(cx)
    t = card.get("target")
    if t is None:
        return R("grey", "no month card on the Goals board", evidence="goals banner tracker.cards")
    if abs(float(t) - goal) > 1:
        return R("yellow", f"Goals board says ${t:,.0f} for this month; the business goal is ${goal:,.0f}/month",
                 threshold="yellow on any mismatch until Vincent names the official goal",
                 evidence=f"Goals board month card {card.get('id')} (draft={card.get('draft')}); goal {tr.get('goal')} ${tr.get('stretch', 0):,.0f} {tr.get('period_label', '')}. Self OS goals are not read yet.")
    return R("green", f"month goal ${goal:,.0f} matches the Goals board", evidence="Self OS goals not read yet")


# ---------------- Funnel ----------------
@check("views")
def _views(cx, c):
    r = by_label(banner(cx).get("chain"), "Views")
    if not r or r.get("expected") in (None, 0):
        return R("grey", "no views target", evidence="goals banner chain")
    pct = 100 * (r.get("actual") or 0) / r["expected"]
    st = "red" if pct < c["red_below_pct"] else "yellow" if pct < c["yellow_below_pct"] else "green"
    return R(st, f"{r.get('actual') or 0:,.0f} views this month vs {r['expected']:,.0f} expected by today ({pct:.0f}%)", value=pct,
             threshold=f"red under {c['red_below_pct']}% of plan, yellow under {c['yellow_below_pct']}%",
             evidence=f"Goals banner chain (Zernio); month target {r.get('target') or 0:,.0f}")


@check("funnel_steps")
def _funnel(cx, c):
    # freeze-1115: each step against its mark (funnel_chain / doctor.md Funnel); a step with under min_sample inputs is not judged
    t, gen = funnel(cx, "30")
    if not t:
        return R("grey", "funnel not read", evidence="funnel_period_cache.json")
    marks = c.get("marks") or {"link_taps": 30, "stacked": 81, "subscribers": 12}
    n_min = int(c.get("min_sample") or 30)
    steps = [("link taps", t.get("link_taps"), t.get("profile_visits"), marks["link_taps"], "of profile visits"),
             ("reached Stacked", t.get("stacked_visitors"), t.get("link_taps"), marks["stacked"], "of link taps"),
             ("subscribers", t.get("subscribers"), t.get("stacked_visitors"), marks["subscribers"], "of Stacked visitors")]
    parts, worst = [], None
    for name, num, den, mark, of in steps:
        if not den or den < n_min:
            parts.append(f"{name}: too few to judge ({int(den or 0)} {of.split('of ')[1]})")
            continue
        pct = 100 * (num or 0) / den
        share = pct / mark
        worst = share if worst is None else min(worst, share)
        parts.append(f"{name} {pct:.0f}% of {mark}% {of}")
    st = "grey" if worst is None else "red" if worst < 0.5 else "yellow" if worst < 0.8 else "green"
    return R(st, "30 days: " + "; ".join(parts), value=None if worst is None else round(100 * worst),
             threshold=f"red when a step is under half its mark, yellow under 80%; a step needs {n_min}+ inputs to be judged",
             evidence=f"funnel_period_cache.json (30 days, built {gen}); marks from state/playbooks/doctor.md Funnel")


@check("subscribers")
def _subs(cx, c):
    t, gen = funnel(cx, str(c["red_zero_days"]))
    if not t:
        return R("grey", "funnel not read", evidence="funnel_period_cache.json")
    v, s = t.get("stacked_visitors") or 0, t.get("subscribers") or 0
    t30, _ = funnel(cx, "30")
    face = f"{s:,.0f} subscribers from {v:,.0f} Stacked visitors in {c['red_zero_days']} days ({t30.get('subscribers', 0):,.0f} from {t30.get('stacked_visitors', 0):,.0f} in 30 days)"
    st = "red" if (s == 0 and v > 0) else "yellow" if s == 0 else "green"
    return R(st, face, value=s, threshold=f"red when 0 for {c['red_zero_days']} days while Stacked has visitors",
             evidence=f"funnel_period_cache.json built {gen}; first buyers {t.get('first_buyers', 0):,.0f}")


@check("chatbot")
def _chatbot(cx, c):
    """Counts only (brief: never fan messages): the global stop flag, replies in the queue and the oldest, AI-paused creators.
    Reads HoleAI's workspace.sqlite read-only; selects status/time fields, never message text."""
    import sqlite3
    p = "/opt/holeai/data/workspace.sqlite"
    try:
        db = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
        stop = db.execute("select json_extract(data,'$.stopped') from records where kind='meta' and id='control'").fetchone()
        demo = c.get("demo_id_contains", "_demo_")  # demo creators are samples, not Scarlett's chat (Vincent's review, Nov 6)
        rows = db.execute("select count(*), min(json_extract(j.data,'$.createdAt')) from records j left join records v "
                          "on v.kind='conversation' and v.id=json_extract(j.data,'$.conversationId') where j.kind='job' and "
                          "json_extract(j.data,'$.status') in ('pending','generating','ready','queued','scheduled') "
                          "and instr(coalesce(json_extract(v.data,'$.creatorId'),''), ?) = 0", (demo,)).fetchone()
        cr = db.execute("select count(*), sum(coalesce(json_extract(data,'$.config.aiPaused'),0)) from records "
                        "where kind='creator' and instr(id, ?) = 0", (demo,)).fetchone()
        nd = db.execute("select count(*) from records where kind='creator' and instr(id, ?) > 0", (demo,)).fetchone()[0]
        db.close()
    except Exception as e:  # noqa: BLE001
        return R("grey", "chatbot database not readable", evidence=f"{type(e).__name__}: {str(e)[:160]}", phase="error")
    stopped = bool(stop and stop[0])
    n, first = rows[0] or 0, rows[1]
    oldest = (time.time() * 1000 - first) / 3.6e6 if first else None
    paused, total = int(cr[1] or 0), int(cr[0] or 0)
    rule = f"red when a reply waits over {c['red_oldest_h']} h; yellow over {c['yellow_oldest_h']} h or global stop on"
    st = "red" if (oldest or 0) > c["red_oldest_h"] else "yellow" if ((oldest or 0) > c["yellow_oldest_h"] or stopped) else "green"
    face = ("global stop ON; " if stopped else "") + (f"{n} repl{'y' if n == 1 else 'ies'} waiting, oldest {ago(oldest)}" if n else "no replies waiting")
    face += (f"; AI paused on {paused} of {total} real chat accounts" if paused else f"; AI on for all {total} real chat accounts")
    return R(st, face, value=n, queue=n, oldest_h=oldest, threshold=rule,
             evidence=f"HoleAI workspace.sqlite (read only): meta control, jobs pending/generating/ready/queued/scheduled, creators aiPaused. "
                      f"{nd} demo creators (id contains {c.get('demo_id_contains', '_demo_')}) and their conversations are left out.")



# ---------------- Supply ----------------
@check("scraper")
def _scraper(cx, c):
    # freeze-1115: the live creator list is sourcing.json (research_workspace.json is an older second list: false reds)
    hs = (cx.j("sourcing.json") or {}).get("handles") or {}
    rows = list(hs.values()) if isinstance(hs, dict) else L(hs)
    if not rows:
        return R("red", "no creator list", evidence="sourcing.json handles missing")
    dead = [x for x in rows if "not found" in str(x.get("error") or "").lower()]
    live = [x for x in rows if x not in dead]
    ages = [hours_since(parse(x.get("last_scrape"))) for x in live]
    fresh = sum(1 for a_ in ages if a_ is not None and a_ <= c["fresh_h"])
    newest = min((a_ for a_ in ages if a_ is not None), default=None)
    # lights2-1201: competitor scraping switched off by the owner (fix1201, upstream.json market_scrape, read by
    # core/apify_intake.scrape_on in the tracker's own state folder) is "off by owner" with the last market round's date
    # (apify_usage.json rounds, the same record `python -m core.apify_intake status` prints), never a drift to overdue
    try:
        import apify_intake as AI
        on = AI.scrape_on(STATE)
    except Exception:  # noqa: BLE001  a switch that cannot be read is judged as before (on)
        on = True
    last = (L((cx.j("apify_usage.json") or {}).get("rounds")) or [None])[-1] if on is False else None
    if on is False:
        when = ict(parse(last.get("at"))) if isinstance(last, dict) else ""
        when = when or "none yet"
        return R("grey", f"off by owner: competitor scraping is switched off; last market round: {when}; newest creator read "
                         f"{ago(newest)} ago", value=None, phase="off",
                 threshold="off by owner while the scraping switch is off (one market round at a time, on demand); judged on the "
                           "re-read schedule when it is on",
                 evidence="state/upstream.json switches.market_scrape (core/apify_intake.scrape_on); last round: "
                          "state/apify_usage.json rounds (python -m core.apify_intake status)")
    pct = 100 * fresh / len(live) if live else 0
    # [Coder 2026-12-01 sched-1201] R-HANDLE-HEALTH: each creator is re-read on her own cadence (72 h / 7 d / 14 d, dropped never,
    # core/sourcing.due_handles). Counting every creator against 72 h showed a healthy scraper red. On time = not overdue by grace_h+.
    sched = None
    try:
        import sourcing as SO
        full = cx.j("sourcing.json") or {}
        if isinstance(full.get("reels"), dict) and isinstance(hs, dict):
            grace = float(c.get("grace_h", 24))
            nw = now()
            keys = [k for k, x in hs.items() if x in live and not x.get("removed_at") and x.get("status") != "suggested"]
            late = set(SO.due_handles(full, nw)) & set(SO.due_handles(full, nw - timedelta(hours=grace))) & set(keys)
            sched = (len(keys) - len(late), len(keys), len(late), grace)
            pct = 100 * sched[0] / len(keys) if keys else 100
    except Exception:  # noqa: BLE001
        sched = None
    st = "red" if pct < c["red_below_pct"] else "yellow" if pct < c["yellow_below_pct"] else "green"
    try:
        import burner_pool as BP
        bs = BP.status()
        burners = f"; burners ready {bs['ready']} of {bs['total']}"
    except Exception:  # noqa: BLE001
        burners = ""
    if sched:
        face = (f"{sched[0]} of {sched[1]} creators on their re-read schedule ({pct:.0f}%; {sched[2]} overdue {sched[3]:.0f} h+); "
                f"{fresh} read in {c['fresh_h']} h; newest {ago(newest)} ago{burners}")
    else:
        face = f"{fresh} of {len(live)} creators scraped in {c['fresh_h']} h ({pct:.0f}%); newest {ago(newest)} ago{burners}"
    if dead:
        face += f"; {len(dead)} dead handle(s) (profile not found) left out"
    return R(st, face, value=pct, threshold=f"red under {c['red_below_pct']}%, yellow under {c['yellow_below_pct']}%",
             evidence="sourcing.json handles[].last_scrape (freeze-1115: the live list); dead = error 'profile not found'; "
                      "on schedule = not overdue by grace_h on sourcing.due_handles cadence (R-HANDLE-HEALTH 72 h / 7 d / 14 d)")


def _bridge_jobs(since: float) -> list:
    """Bridge jobs updated since `since` (epoch) with their result/checkpoint text, read-only."""
    import sqlite3
    try:
        db = sqlite3.connect("file:/var/lib/dot-bridge/queue.sqlite?mode=ro", uri=True, timeout=5)
        rows = db.execute("select job_id, state, updated_at, coalesce(result,'') || ' ' || coalesce(checkpoint,'') from jobs "
                          "where updated_at > ? and state in ('blocked','failed')", (since,)).fetchall()
        db.close()
    except Exception:  # noqa: BLE001
        return []
    return [{"job_id": r[0], "state": r[1], "updated_at": r[2], "text": r[3]} for r in rows]


CREDIT_BLOCK = re.compile(r"balance\s+([\d.]+)\s+credits?\s+is\s+under|credit_floor|insufficient\s+(?:credit|balance)|"
                          r"prepayment credits are depleted|\b402\b", re.I)


VIDEO_MODEL = re.compile(r"wan|kling|seedance|veo|hailuo|minimax|motion", re.I)


def _last_render() -> float | None:
    """Epoch of the newest successful Higgsfield VIDEO attach in the ledger mirror (images don't count)."""
    best = None
    try:
        for line in (STATE / "higgsfield_ledger_mirror.jsonl").read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if isinstance(r, dict) and r.get("kind") == "attached" and VIDEO_MODEL.search(str(r.get("model") or "")):
                t = parse(r.get("at"))
                if t and (best is None or t.timestamp() > best):
                    best = t.timestamp()
    except OSError:
        return None
    return best


PAUSE_REFUSAL = re.compile(r"paused by the owner", re.I)   # lights3-1202: clients/gemini_route's own refusal during the pause


def _gemini_paused() -> bool:
    """lights3-1202: the owner's pause of all Gemini spend. The same switch clients/gemini_route.paused() reads (the file
    .gemini_paused in the state folder, or env GEMINI_PAUSED), read from the tracker's state folder."""
    return bool(os.environ.get("GEMINI_PAUSED")) or (STATE / ".gemini_paused").exists()


@check("labels_health")
def _labels_health(cx, c):
    # freeze-1115 (doctor.md step 3): Gemini out of credit stopped every Reel description for 35 h and no box saw it
    labs = (cx.j("reel_labels.json") or {}).get("labels") or {}
    if _gemini_paused():   # lights3-1202 (C-LH02): during the owner's pause every 402 is the pause, not credit out
        ready, _dead = _labels_backlog(cx, labs)
        return R("yellow", "Gemini paused by the owner (state/.gemini_paused): Reel descriptions wait until he lifts the pause"
                           + (f" · {ready} ready, waiting to be sorted" if ready else ""), value=ready, queue=ready,
                 threshold="yellow while the owner's Gemini pause is on; otherwise red on any out-of-credit refusal in the window",
                 evidence="state/.gemini_paused (clients/gemini_route.paused) + reel_labels.json")
    # lights3-1202: a 402 written during the owner's pause ("Gemini paused by the owner") is no answer and never credit out
    rows = sorted((v for v in labs.values() if isinstance(v, dict) and v.get("at")
                   and not PAUSE_REFUSAL.search(str(v.get("error") or ""))), key=lambda v: str(v["at"]))[-50:]
    if not rows:
        return R("grey", "no label runs read", evidence="reel_labels.json")
    recent = [v for v in rows if (hours_since(parse(v["at"])) or 1e9) <= float(c.get("window_h", 6))]
    paid = [v for v in recent if CREDIT_BLOCK.search(str(v.get("error") or ""))]
    errs = sum(1 for v in rows if v.get("error"))
    since = min((v["at"] for v in labs.values() if isinstance(v, dict) and v.get("at") and CREDIT_BLOCK.search(str(v.get("error") or ""))
                 and not PAUSE_REFUSAL.search(str(v.get("error") or ""))), default=None)
    if paid:
        return R("red", f"Gemini is out of credit: {len(paid)} Reel description(s) refused in the last {c.get('window_h', 6)} h. "
                        "Vincent: SOP Top-ups", value=len(paid),
                 threshold="red on any out-of-credit refusal in the window, yellow when over half of the last 50 labels failed",
                 evidence="reel_labels.json labels[].error")
    # labels-backlog-1120 (Vincent Nov 20 "Yes, do both"): the box said "50 of 50 worked" while Reels with a live link sat unsorted.
    # A source link lives about 35 h, so ready Reels that are not sorted within a day are lost.
    ready, dead = _labels_backlog(cx, labs)
    red_at, yel_at = int(c.get("backlog_red", 150)), int(c.get("backlog_yellow", 60))
    thr = (f"red on any out-of-credit refusal in the window or {red_at}+ ready Reels not sorted (about a day of sorting), "
           f"yellow at {yel_at}+ or when over half of the last 50 labels failed")
    ev = "reel_labels.json labels[] + sourcing.json reels[] (live creator, inside the age limit, link still live)"
    lost = f" · {dead} older ones are fetched by their Instagram link, a few a day" if dead else ""   # labels-link-1120
    blk = (cx.j("reel_labels.json") or {}).get("link_block") or {}
    if dead and ready < red_at and blk.get("at") and (hours_since(parse(blk["at"])) or 1e9) <= 24:
        return R("yellow", f"Instagram refused the burner: {dead} older Reels wait for a fetch by link (it tries again tomorrow). "
                           f"If this repeats: Elle checks the burner login", value=ready, threshold=thr, evidence=ev, queue=ready)
    if ready >= red_at:
        return R("red", f"{ready} source Reels are ready but not sorted: the pile is past a day of sorting and a link lives about 35 h. "
                        f"Coder: is the sorter running? If it is, the daily sorting cap is Vincent's call{lost}",
                 value=ready, threshold=thr, evidence=ev, queue=ready)
    st = "yellow" if (errs > len(rows) / 2 or ready >= yel_at) else "green"
    wait = f" · {ready} ready, waiting to be sorted" if ready else ""
    return R(st, f"{len(rows) - errs} of the last {len(rows)} Reel descriptions worked{wait}{lost}", value=ready,
             threshold=thr, evidence=ev, queue=ready)


def _labels_backlog(cx, labs):
    """(ready, dead): unsorted Reels of live creators inside the age limit, by whether the video link is still live."""
    src = cx.j("sourcing.json") or {}
    try:
        from reel_labels import MAX_TRIES, outage
    except Exception:  # noqa: BLE001
        MAX_TRIES, outage = 3, (lambda e: bool(CREDIT_BLOCK.search(str(e or ""))))
    days = float(((cx.j("trend_settings.json") or {}).get("label_max_age_days")) or 60)
    live = {h for h, x in (src.get("handles") or {}).items() if isinstance(x, dict) and not x.get("removed_at")}
    now, ready, dead = time.time(), 0, 0
    for code, r in (src.get("reels") or {}).items():
        if not isinstance(r, dict) or r.get("creator") not in live:
            continue
        lab = labs.get(code) if isinstance(labs.get(code), dict) else {}
        if lab.get("format"):
            continue
        if lab.get("error") and int(lab.get("tries") or 0) >= MAX_TRIES and not outage(lab.get("error")):
            continue   # the Reel itself cannot be read: not waiting on anyone
        age = hours_since(parse(r.get("posted_at"))) if r.get("posted_at") else None
        if age is None or age > days * 24:
            continue
        m = r.get("media") or {}
        exp = m.get("expires_ts")
        if m.get("video") and not (exp and exp <= now + 300):
            ready += 1
        else:
            dead += 1
    return ready, dead


@check("provider_blocks")
def _provider_blocks(cx, c):
    # freeze-1115 (doctor.md step 3): Higgsfield under its credit floor blocked every Reel for a day while gen_tools stayed green
    # a block stays red until a video render succeeds after it: when the tool is empty nobody sends new jobs, so "no block in 24 h"
    # would turn green while still broken (freeze-1115 break-test)
    jobs = _bridge_jobs(time.time() - 3600 * float(c.get("lookback_h", 168)))
    hits = []
    for j in jobs:
        m = CREDIT_BLOCK.search(j.get("text") or "")
        if m:
            hits.append((j, m.group(1)))
    if not hits:
        return R("green", f"no job blocked by credit in {c.get('window_h', 24)} h", threshold="red on any job blocked by a credit floor or 402",
                 evidence="bridge jobs (blocked / failed) result + checkpoint text")
    last = max(hits, key=lambda x: x[0]["updated_at"])
    rendered = _last_render()
    if rendered and rendered > last[0]["updated_at"]:
        return R("green", f"paid tools recovered: a video rendered {ago((time.time() - rendered) / 3600)} ago, after the last credit block",
                 threshold="red from a credit block until a video render succeeds after it", evidence="higgsfield_ledger_mirror.jsonl")
    bal = next((b for _, b in sorted(hits, key=lambda x: -x[0]["updated_at"]) if b), None)
    face = (f"Higgsfield is out of credit: {len(hits)} job(s) blocked, the last {ict(datetime.fromtimestamp(last[0]['updated_at'], timezone.utc))}"
            + (f", balance {bal} credits under the floor" if bal else "") + ". Vincent: SOP Top-ups")
    return R("red", face, value=len(hits), queue=len(hits), threshold="red on any job blocked by a credit floor or 402",
             evidence=f"bridge job {last[0]['job_id']} ({last[0]['state']})")


@check("adspower")
def _adspower(cx, c):
    kv = cx.unit("adspower.service", "ActiveState", "ActiveEnterTimestamp")
    up = kv.get("ActiveState") == "active"
    return R("green" if up else "red", f"AdsPower service {'up' if up else kv.get('ActiveState', 'unknown')}",
             threshold="red when the service is down", evidence=f"systemctl adspower.service since {kv.get('ActiveEnterTimestamp', '?')}")


@check("handles")
def _handles(cx, c):
    sn = cx.j("supply_need.json") or {}
    rows = sn.get("clusters") or {}
    if rows:   # L16 (2026-11-06): need per week per cluster, weeks of supply left, Rosie card under 2 weeks
        act = {k: v for k, v in rows.items() if v.get("kind") in ("production", "in_test")}
        low = sorted((k for k, v in act.items() if v.get("low")), key=lambda k: act[k].get("weeks_left") or 0)
        cand = sorted(k for k, v in rows.items() if v.get("kind") == "candidate" and v.get("low"))
        det = "; ".join(f"{k} {v['fresh']} fresh / {v['need_week']} a week = {v['weeks_left']} wk" for k, v in sorted(act.items()))
        if not low:
            return R("green", f"every cluster being made has 2+ weeks of sources ({det})"[:300], evidence=sn.get("rule", ""))
        worst = act[low[0]].get("weeks_left") or 0
        st = "red" if worst < 1 else "yellow"
        face = (", ".join(f"{k} {act[k]['weeks_left']} wk (need ~{act[k]['handles_needed']} handles)" for k in low) +
                " of sources left" + (f"; next-Stage-A candidates short: {', '.join(cand)}" if cand else ""))
        return R(st, face[:300], value=len(low), threshold="red under 1 week of sources for a cluster in Production or a running Test, "
                 "yellow under 2 weeks (an Elle + Rosie handle card goes out automatically)",
                 evidence=f"{sn.get('rule', '')} {det}. Cards: {', '.join(str(v) for v in (sn.get('cards') or {}).values())}"[:900])
    cl = (cx.j("source_supply.json") or {}).get("clusters") or {}
    if not cl:
        return R("grey", "source supply not read", evidence="source_supply.json")
    fresh = lambda v: (v.get("usable") or 0) - (v.get("in_use") or 0)
    active = {k: v for k, v in cl.items() if v.get("production") or (v.get("in_use") or 0) > 0}
    low = sorted(k for k, v in active.items() if fresh(v) < (v.get("threshold") or 14))
    if not low:
        return R("green", "every type being made has enough fresh sources", evidence="source_supply.json usable - in_use vs threshold")
    det = "; ".join(f"{k}: {fresh(cl[k])} fresh of {cl[k].get('threshold')}, {len(cl[k].get('assigned_handles') or [])} handles assigned" for k in low)
    return R("yellow", f"{', '.join(low)} need new handles ({det})", value=len(low), threshold="yellow while a Production type is low on sources (waiting on the Strategist)",
             evidence=f"source_supply.json: {det}")


# lights2-1202 C-LH42 (stagea2 build report Dec 2: "_stagea_ready and the Reserves box read the old cluster stores, so V-1 is invisible").
# In verticals mode the light counts what the Stage A picker itself would offer (core/next_test.usable_order: approved verticals with
# R-BANK-GATE's usable floor, not failed / passed / in Production for her), per live model; the Reserves box on the Board reads this value.
STAGEA_BANK_MAX_H = 6     # GUESS: the bank file is rewritten hourly (MEASURED Dec 2: 00:17 CET); older = not measured, never green
STAGEA_VERT_HOOK = None   # tests: fn() -> the dict _stagea_vertical_inputs returns (or raises)


def _stagea_vertical_inputs():
    """None outside verticals mode (the old cluster light stands). Else {"names": {vid: plain name}, "per": {model id: {"name",
    "ready": [(vid, usable)], "skipped": [{"vertical", "why"}]}}}: read only."""
    if STAGEA_VERT_HOOK is not None:
        return STAGEA_VERT_HOOK()
    import verticals as VT
    if VT.mode() != "verticals":
        return None
    import models as M
    import next_test as NT
    import state as S
    vids = list(VT.verticals())
    tests = [t for t in S.get_campaigns() if isinstance(t, dict) and t.get("evidence_domain") in (None, "reel")]
    per = {}
    for m in M.all_models():
        if m.get("status") != "live":
            continue
        keep = NT.usable_order([{"cluster_id": v} for v in vids], m["id"], tests)
        per[m["id"]] = {"name": m.get("name") or m["id"], "ready": [(k["cluster_id"], int(k.get("usable") or 0)) for k in keep],
                        "skipped": [dict(x) for x in NT.RANK_SKIPPED]}
    return {"names": {v: VT.display_name(v) for v in vids}, "per": per}


def stagea_vertical_box(inp: dict, green_at: int, bank_age_h) -> dict:
    """Pure. The light from _stagea_vertical_inputs: value = the fewest ready verticals of any live model (the model that runs out
    first); red 0, yellow under green_at, green at green_at+. No live model, or a bank older than STAGEA_BANK_MAX_H = grey (not measured)."""
    per = (inp or {}).get("per") or {}
    nm = lambda v: ((inp or {}).get("names") or {}).get(v) or v   # noqa: E731
    thr = (f"verticals mode: approved verticals with the usable floor (R-BANK-GATE) not failed, passed or in Production for the "
           f"model; red 0, yellow under {green_at}, green at {green_at}+; the bank file older than {STAGEA_BANK_MAX_H} h is not measured")
    if not per:
        return R("grey", "not measured: no live model to count Stage A verticals for", threshold=thr,
                 evidence="models.json (no model with status live)")
    lines, counts = [], []
    for mid, d in sorted(per.items()):
        ready = d.get("ready") or []
        counts.append(len(ready))
        why = "; ".join(f"{nm(x.get('vertical'))}: {x.get('why')}" for x in (d.get("skipped") or [])[:4])
        lines.append(f"{d.get('name') or mid}: {len(ready)} vertical(s) ready for the next Stage A"
                     + (" (" + ", ".join(f"{nm(v)} {u} usable" for v, u in ready) + ")" if ready else "")
                     + (f"; not offered: {why}" if why else ""))
    n = min(counts)
    face = " · ".join(lines)
    ev = "core/next_test.usable_order over the approved verticals (the Stage A picker's own order); bank: source_clusters.json"
    if bank_age_h is None or bank_age_h > STAGEA_BANK_MAX_H:
        return {**R("grey", f"not measured: the source bank is {ago(bank_age_h)} old (max {STAGEA_BANK_MAX_H} h) · last reading: {face}"[:300],
                    value=n, threshold=thr, evidence=ev, phase="stale_input"), "status_raw": "red" if n == 0 else "yellow" if n < green_at else "green"}
    st = "green" if n >= green_at else "yellow" if n else "red"
    return R(st, face[:300], value=n, threshold=thr, evidence=ev)


@check("stagea_ready")
def _stagea_ready(cx, c):
    try:   # lights2-1202 C-LH42: verticals mode reads the verticals (a broken read is said, never an old-store green)
        vin = _stagea_vertical_inputs()
    except Exception as exc:  # noqa: BLE001
        return R("grey", "not measured: the Stage A verticals could not be read", phase="error",
                 evidence=f"{type(exc).__name__}: {str(exc)[:200]}")
    if vin is not None:
        return stagea_vertical_box(vin, int(c.get("green_at") or 2), cx.mtime_h("source_clusters.json"))
    # [PC Claude 2026-11-15] Vincent "Do" (to: add the one missing check, new clusters ready per week). The cluster step stalled for days
    # unseen (NC8 0/14, NC9 1/14). Ready = a live discovered cluster, not held-old/kept, not archived, not in Production, with fresh
    # sources (usable - in_use) at its threshold. Red 0 ready, yellow under green_at, green at green_at+.
    sup = (cx.j("source_supply.json") or {}).get("clusters")
    if not sup:
        return R("grey", "source supply not read", evidence="source_supply.json")
    sc = cx.j("source_clusters.json") or {}
    hold = cx.j("stage_a_hold.json") or {}
    import cluster_bank as CB   # upbank-1125: per-model hold; the tracker has no model = held for every live model
    skip = CB.held_all(hold) | CB.kept(hold)
    skip |= {str(k).upper() for k in (sc.get("archived") or {})}
    try:   # vert_finish fold (Nov 30, setting vert_tracker_alias, verticals mode only): a variation merged into a vertical is not a new cluster
        import verticals as _VTT
        if _VTT.finish_on("vert_tracker_alias"):
            skip |= {str(k).upper() for k in (sc.get("merged") or {})}
    except Exception:  # noqa: BLE001 - unreadable setting = as before
        pass
    cands = []
    for cid, row in (sc.get("discovered") or {}).items():
        if not isinstance(row, dict) or not row.get("live") or str(cid).upper() in skip:
            continue
        v = sup.get(cid) or {}
        if v.get("production"):
            continue
        fresh = (v.get("usable") or 0) - (v.get("in_use") or 0)
        cands.append((cid, fresh, v.get("threshold") or 14))
    ready = sorted(k for k, f, t in cands if f >= t)
    short = sorted(((k, f, t) for k, f, t in cands if f < t), key=lambda x: (-x[1], x[0]))
    green_at = int(c.get("green_at") or 2)
    st = "green" if len(ready) >= green_at else "yellow" if ready else "red"
    face = f"{len(ready)} new cluster(s) ready for the next Stage A" + (f": {', '.join(ready)}" if ready else "")
    if short:
        face += "; short: " + ", ".join(f"{k} {f}/{t}" for k, f, t in short[:6])
    if not cands:
        face += "; no new live cluster at all"
    return R(st, face[:300], value=len(ready), queue=len(short),
             threshold=f"red when no new cluster has enough fresh sources, yellow under {green_at}, green at {green_at}+",
             evidence="source_clusters.json discovered (live, not archived) minus stage_a_hold old/keep; source_supply.json usable - in_use vs threshold")



@check("upstream")
def _upstream(cx, c):
    # upbank-1125 Task 3.3 (plan docs/superpowers/plans/2026-11-25-upstream-banks.md, feedback loop): the upstream in one box, read from the
    # hourly snapshot core/pattern_batch.py run writes (state/upstream_health.json; one producer). Upstream first: intake, scrape, labels,
    # reader, bank. Red / yellow from the snapshot's rows; a snapshot older than 3 h is yellow (the hourly run stopped).
    import cluster_bank as CB
    d = cx.j("upstream_health.json") or {}
    rows = d.get("rows") or []
    if not rows:
        return R("grey", "upstream numbers not measured yet", evidence="state/upstream_health.json (core/pattern_batch.py run, hourly)")
    try:
        import plain_names as PN
        pl = PN.plain
    except Exception:  # noqa: BLE001
        pl = lambda t, nm=None: t   # noqa: E731
    age = hours_since(parse(d.get("at")))
    red = [r for r in rows if r.get("state") == "red"]
    yel = [r for r in rows if r.get("state") == "yellow"]
    if age is None or age > CB.HEALTH_STALE_H:
        st, face = "yellow", f"upstream numbers {ago(age)} old (the hourly pattern batch run stopped)"
    else:
        st = "red" if red else "yellow" if yel else "green"
        face = (red or yel)[0]["why"] if (red or yel) else f"upstream healthy: {d.get('polaris')} bank cluster(s) open per live model"
    return R(st, pl(face)[:300], value=d.get("polaris"), queue=len(red) + len(yel),
             threshold="red: weekly batch not read by Tuesday, labels waiting over 200, no bank cluster open for a live model, persona reads "
                       "blind 7 days; yellow: intake short on Friday, passed Reels waiting 24 h+, numbers over 3 h old",
             evidence="state/upstream_health.json: " + "; ".join(f"{r.get('name')} {r.get('state')}" for r in rows))


@check("source_judging")
def _judging(cx, c):
    it = L((cx.j("source_filter_queue.json") or {}).get("items"))
    pend = [x for x in it if x.get("status") == "pending"]
    oldest = max((hours_since(parse(x.get("queued_at"))) or 0 for x in pend), default=None)
    cut = now() - timedelta(hours=72)
    dec = [x for x in it if x.get("status") in ("accepted", "rejected", "recommended")
           and (parse(x.get("accepted_at") or x.get("decided_at") or x.get("queue_updated_at")) or cut) > cut]
    passed = sum(1 for x in dec if x.get("status") in ("accepted", "recommended"))
    rate = 100 * passed / len(dec) if dec else None
    st = "yellow" if len(pend) > c["yellow_queue_over"] or (rate is not None and rate < c["yellow_pass_below_pct"]) else "green"
    rt = f"{passed} of {len(dec)} passed in 72 h" if dec else "none judged in 72 h"
    return R(st, f"{len(pend)} sources waiting (oldest {ago(oldest)}); {rt}", value=len(pend), queue=len(pend), oldest_h=oldest,
             threshold=f"yellow when over {c['yellow_queue_over']} waiting or pass rate under {c['yellow_pass_below_pct']}%",
             evidence="source_filter_queue.json items (pending / accepted / rejected)")


@check("source_supply")
def _supply(cx, c):
    f = banner(cx).get("fuel") or {}
    if not f.get("need"):
        return R("grey", "no weekly need set", evidence="goals banner fuel")
    pct = 100 * (f.get("fresh") or 0) / f["need"]
    st = "red" if pct < c["red_below_pct"] else "yellow" if pct < c["yellow_below_pct"] else "green"
    cl = (cx.j("source_supply.json") or {}).get("clusters") or {}
    low = [k for k, v in cl.items() if v.get("low") and v.get("production")]
    return R(st, f.get("text") or f"{f.get('fresh')} of {f['need']} fresh sources", value=pct,
             threshold=f"red under {c['red_below_pct']}% of the week's need, yellow under 100%",
             evidence=f"{f.get('source')}. Usable per type: " + ", ".join(f"{k} {v.get('usable')}" for k, v in sorted(cl.items())) + (f". Low in Production: {', '.join(low)}" if low else ""))


# ---------------- Make ----------------
@check("producer")
def _producer(cx, c):
    w = wakes(cx, "producer", states=("woken",))
    stuck = [x for x in w if (hours_since(parse(x.get("woken_at") or x.get("created_at"))) or 0) > c["red_stuck_h"]]
    oldest = max((hours_since(parse(x.get("woken_at") or x.get("created_at"))) or 0 for x in stuck), default=None)
    held = wakes(cx, "producer", states=("held",))
    pb = ((cx.j("ops_summary.json") or {}).get("production_batches") or {}).get("batches") or []
    cur = next((b for b in pb if b.get("status") in ("releasing", "running", "open")), None)
    ended = next((b for b in pb if b.get("status") == "blocked"), None)
    st = "red" if stuck else "green"
    face = (f"{len(stuck)} wake item(s) not picked up, oldest {ago(oldest)}" if stuck else "no stuck wake items")
    if cur:
        face += f"; {cur.get('label')}: {cur.get('progress')}"
    return R(st, face, queue=len(stuck), oldest_h=oldest, threshold=f"red when a woken item waits over {c['red_stuck_h']} h",
             evidence=(f"{len(held)} held (" + "; ".join(sorted({str(x.get('held_reason'))[:60] for x in held})[:2]) + "). " if held else "")
             + (f"Previous batch {ended.get('label')}: {ended.get('reason')}." if ended else ""))


@check("gen_tools")
def _gen(cx, c):
    jobs = ((cx.j("ops_summary.json") or {}).get("caps") or {}).get("jobs") or []
    import job_failures as JF
    qa = JF.quality_ids([j.get("job_id") for j in jobs if j.get("state") == "failed"])   # quality stops go to Review, not to the Coder
    fin = [j for j in jobs if j.get("state") in ("completed", "failed") and j.get("job_id") not in qa]
    run = 0
    for j in reversed(fin):
        if j.get("state") != "failed":
            break
        run += 1
    nfail = sum(1 for j in jobs if j.get("state") == "failed" and j.get("job_id") not in qa)
    st = "red" if run >= c["red_failed_in_row"] else "yellow" if nfail else "green"
    return R(st, f"{run} failed in a row now; {nfail} failed of {len(jobs)} jobs today" + (f"; {len(qa)} stopped on quality" if qa else ""), value=run,
             threshold=f"red at {c['red_failed_in_row']} failed in a row (R8), yellow on any failure",
             evidence="ops_summary caps.jobs (today, ICT 07:00). Provider balances (WaveSpeed, Higgsfield, Kling) are not read yet.")


def openbot_status(cx, part):
    """Phase 3: counts pushed from the OpenBot host every 5 min (tracker-status-push.timer there -> goals MCP tracker_status_push)."""
    e = (cx.j("system_tracker_ext.json") or {}).get("openbot") or {}
    st = e.get("status") or {}
    h = hours_since(parse(st.get("at") or e.get("received_at")))
    if h is None:
        return None, pending("Waiting for the first status from the OpenBot host (tracker-status-push.timer there).")
    if h > 0.34:
        return None, R("grey", f"OpenBot status is {ago(h)} old", oldest_h=h, phase="stale",
                       evidence="state/system_tracker_ext.json; check tracker-status-push.timer on the OpenBot host")
    p = st.get(part) or {}
    if p.get("error"):
        return None, R("grey", "OpenBot status part failed", evidence=p["error"][:200], phase="error")
    return p, None


@check("prepub_audit")
def _audit(cx, c):
    p, bad = openbot_status(cx, "prepub")
    if bad:
        return bad
    ids = [f.get("id") for f in p.get("files") or [] if f.get("id")]
    w = wakes(cx, "publisher", states=("woken", "ready", "acked"), event="post_ready")
    miss = [x for x in w if not any(str(x.get("ref") or "").startswith(i + "-") or str(x.get("ref") or "") == i for i in ids)]
    rule = f"red when a finished Reel waits over {c['red_oldest_h']} h without an audit, yellow over {c['yellow_oldest_h']} h"
    if not miss:
        return R("green", f"all {len(w)} finished Reels have a pre-publish audit" if w else "no finished Reels waiting",
                 threshold=rule, evidence=f"OpenBot analyst/prepublish-audits ({len(ids)} files) vs wake_items publisher post_ready")
    oldest = max((hours_since(parse(x.get("ready_since") or x.get("created_at"))) or 0) for x in miss)
    st = "red" if oldest > c["red_oldest_h"] else "yellow" if oldest > c["yellow_oldest_h"] else "green"
    return R(st, f"{len(miss)} finished Reels with no audit, oldest {ago(oldest)}", value=len(miss), queue=len(miss), oldest_h=oldest,
             threshold=rule, evidence="no audit file for: " + ", ".join(sorted(str(x.get("ref"))[-24:] for x in miss)[:8]))


@check("media_tool")
def _media(cx, c):
    p, bad = openbot_status(cx, "media")
    if bad:
        return bad
    rule = f"red when the watcher is down or a file waits over {c['red_wait_h']} h; yellow over {c['yellow_wait_min']} min or files in failed/"
    oldest = p.get("inbox_oldest_h")
    if p.get("watcher") != "active":
        return R("red", f"media watcher {p.get('watcher') or 'unknown'}", threshold=rule, evidence="systemctl media-watcher (OpenBot host)")
    st = "red" if (oldest or 0) > c["red_wait_h"] else "yellow" if ((oldest or 0) * 60 > c["yellow_wait_min"] or p.get("failed")) else "green"
    face = f"watcher up; {p.get('inbox', 0)} waiting" + (f", oldest {ago(oldest)}" if oldest else "") + (f"; {p['failed']} in failed/" if p.get("failed") else "")
    return R(st, face, value=p.get("inbox"), queue=p.get("inbox") or 0, oldest_h=oldest, threshold=rule,
             evidence="OpenBot Shared/media-folders inbox + failed, media-watcher.service")


@check("captions")
def _captions(cx, c):
    w = unposted_ready(cx, c.get("max_age_days", 21))
    oldest = max((hours_since(parse(x.get("ready_since") or x.get("created_at"))) or 0 for x in w), default=None)
    if not w:
        return R("green", "no finished Reels waiting", threshold=f"red when the oldest waits over {c['red_oldest_h']} h, yellow when any wait")
    st = "red" if oldest > c["red_oldest_h"] else "yellow"
    return R(st, f"{len(w)} finished Reels waiting for captions and posting, oldest {ago(oldest)}", value=len(w), queue=len(w), oldest_h=oldest,
             threshold=f"red when the oldest waits over {c['red_oldest_h']} h, yellow when any wait",
             evidence="wake_items.json publisher post_ready not yet in reel_posts.json as published (skipped items still count; "
                      "no caption flag exists yet; the caption tool should set one). "
                      + ", ".join(sorted(str(x.get("ref") or x.get("key"))[-24:] for x in w)[:8]))


# ---------------- Post ----------------
NOT_REEL = ("story", "saved_story", "spotlight")   # the same list as core/stop_alarms.NOT_REEL


def is_reel(p):
    """lights2-1201: a Reel row of reel_posts.json. Stories ride the same file (content_type story, kind bonus, actor
    repost_pipeline) and never count as Reels posted (the audit's "17 of 21" was 10 Reels + 7 Stories)."""
    return (isinstance(p, dict) and str(p.get("content_type") or "").lower() not in NOT_REEL and p.get("kind") != "bonus"
            and p.get("actor") != "repost_pipeline")


def last_post_h(cx):
    ps = [p for p in L((cx.j("reel_posts.json") or {}).get("posts")) if is_reel(p)]
    pub = [parse(p.get("published_at")) for p in ps if p.get("status") == "published"]
    pub = [p for p in pub if p]
    return (hours_since(max(pub)) if pub else None), (max(pub) if pub else None), ps


@check("publisher")
def _publisher(cx, c):
    h, last, _ = last_post_h(cx)
    w = unposted_ready(cx, c.get("max_age_days", 21))
    oldest = max((hours_since(parse(x.get("ready_since") or x.get("created_at"))) or 0 for x in w), default=None)
    red = (w and oldest > c["red_ready_h"]) or (w and (h is None or h > c["red_no_post_h"]))
    st = "red" if red else "yellow" if (w and oldest > c["yellow_ready_h"]) else "green"
    return R(st, (f"{len(w)} finished Reels not posted yet (waiting for captions)" if w else "no finished Reels waiting") + f"; last post {ago(h)} ago ({ict(last) or 'never'})", value=len(w), queue=len(w),
             oldest_h=max(oldest or 0, h or 0) if w else None,
             threshold=f"red when ready over {c['red_ready_h']} h or no post in {c['red_no_post_h']} h while ready ones exist; yellow ready over {c['yellow_ready_h']} h",
             evidence="wake_items.json publisher post_ready not yet published in reel_posts.json (skipped items still count) + reel_posts.json published_at")


@check("ig_posting")
def _ig(cx, c):
    h, last, ps = last_post_h(cx)
    st = "red" if h is None or h > c["red_no_post_h"] else "yellow" if h > c["yellow_no_post_h"] else "green"
    nf = sum(1 for p in ps if p.get("status") == "failed")
    # 2026-11-06 PC-Claude: posts Zernio has ACCEPTED for the next 24 h mean posting is flowing again: yellow, not red. A scheduled
    # post that passes its time without going live no longer counts, so the box turns red again by itself.
    soon = []
    for p in ps:
        if p.get("status") == "scheduled" and p.get("kind") != "bonus":
            t = parse(p.get("scheduled_for"))
            if t and now() <= t <= now() + timedelta(hours=24):
                soon.append(t)
    extra = ""
    if soon:
        nxt = min(soon)
        extra = f"; {len(soon)} accepted by Zernio for the next 24 h, next {ict(nxt)}"
        if st == "red":
            st = "yellow"
    return R(st, f"last Reel went out {ago(h)} ago ({ict(last) or 'never'}){extra}", value=h, oldest_h=h,
             threshold=f"red over {c['red_no_post_h']} h, yellow over {c['yellow_no_post_h']} h",
             evidence=f"reel_posts.json: {sum(1 for p in ps if p.get('status') == 'published')} published, {nf} failed in total")


@check("zernio")
def _zernio(cx, c):
    # lights2-1201: green every day since Nov 5, also through the Dec 1 payment pause (every read run: "Account paused: payment
    # required", 402). Now red on a payment pause in the read run's own result (state/zernio_reads_run.json, core/zernio_reads_ingest),
    # and nothing older than yellow_sync_h shows green: the health check's age and the read run's age are both judged.
    hs = cx.j("/var/lib/holefm-health/status.json") or {}
    ch = hs.get("checks") or {}
    stale = ch.get("zernio_stale") or []
    age = (time.time() - float(hs.get("checked_at") or 0)) / 3600
    run = cx.j("zernio_reads_run.json")
    run = run if isinstance(run, dict) else None
    if not hs and not run:
        return R("grey", "health checker not read", evidence="/var/lib/holefm-health/status.json")
    lim = float(c.get("yellow_sync_h") or 6)
    run_h = hours_since(parse((run or {}).get("at")))
    good_h = hours_since(parse((run or {}).get("newest_read_at") or (run or {}).get("last_ok_at")))   # the newest read in the data
    good = f"last good read {ago(good_h)} ago" if good_h is not None else "no good read on record"
    thr = (f"red on a payment pause (402) or when an account cannot post; yellow when a read run failed, or the health check or "
           f"the last read run is over {lim:g} h old")
    ev = (f"holefm-health (checked {ago(age) if hs else 'never'} ago): zernio_stale {stale[:3]}; archived skipped "
          f"{len(ch.get('zernio_archived_skipped') or [])}. Read run (zernio_reads_run.json): "
          + (f"{ago(run_h)} ago, {run.get('reels_rows')} Reels read, {len(run.get('errors') or [])} account error(s); {good}"
             if run else "no result on record") + ". Token expiry not read yet.")
    if run and run.get("payment"):
        return R("red", f"Zernio account paused for payment: {run.get('why') or 'payment required'}; {good}",
                 value=len(run.get("errors") or []), oldest_h=good_h, threshold=thr, evidence=ev)
    if stale:
        return R("red", f"{len(stale)} account(s) failing", value=len(stale), threshold=thr, evidence=ev)
    if not hs or age > lim:
        return R("yellow", f"not known: the health check is {ago(age) if hs else 'missing'} old", value=0, threshold=thr, evidence=ev)
    if not run:
        return R("yellow", "accounts syncing, but the read run's result is not on record", value=0, threshold=thr, evidence=ev)
    if run_h is None or run_h > lim:
        return R("yellow", f"the last read run was {ago(run_h)} ago", value=0, oldest_h=run_h, threshold=thr, evidence=ev)
    if not run.get("ok"):
        return R("yellow", f"the last read run failed: {run.get('why') or 'it read no Reels'}", value=len(run.get("errors") or []),
                 threshold=thr, evidence=ev)
    return R("green", f"all connected accounts syncing; last read run {ago(run_h)} ago read {run.get('reels_rows')} Reels",
             value=0, threshold=thr, evidence=ev)


@check("facebook")
def _fb(cx, c):
    fb = cx.j("fb_feed.json") or {}
    go = (fb.get("settings") or {}).get("fb_go")
    if not go:
        return R("yellow", "held: waiting for Vincent's go switch", threshold="yellow while held; red when live and 0 posts in a day",
                 evidence="fb_feed.json settings.fb_go is off")
    return R("green", "live", evidence="fb_feed.json fb_go on (per-day post count not wired yet)")


@check("stories")
def _stories(cx, c):
    rw = (cx.j("story_images.json") or {}).get("runway") or {}
    d = rw.get("min_days_left")
    if d is None:
        return R("grey", "runway not read", evidence="story_images.json runway")
    st = "red" if d < c["red_below_days"] else "yellow" if d < c["yellow_below_days"] else "green"
    return R(st, f"{d:.0f} days of Stories ready (target {rw.get('target_days', 14)})", value=d,
             threshold=f"red under {c['red_below_days']} days, yellow under {c['yellow_below_days']}",
             evidence=f"story_images.json runway: {len(rw.get('accounts') or [])} accounts, {rw.get('per_day')} a day each")


@check("carousels")
def _carousels(cx, c):
    cp = cx.j("carousel_posts.json") or {}
    posts = L(cp.get("posts"))
    wk = [p for p in posts if (hours_since(parse(p.get("published_at") or p.get("sent_at") or p.get("at"))) or 1e9) < 168]
    on = (cp.get("config") or {}).get("enabled")
    if not on:
        return R("yellow", "posting switched off (on hold); 0 posted this week", threshold="yellow while off on purpose",
                 evidence="carousel_posts.json config.enabled = false")
    st = "red" if not posts or all((hours_since(parse(p.get("published_at") or p.get("at"))) or 1e9) > 24 * c["red_zero_days"] for p in posts) else (
        "yellow" if len(wk) < c["weekly_target"] else "green")
    return R(st, f"{len(wk)} posted in 7 days (target {c['weekly_target']})", value=len(wk), evidence="carousel_posts.json")


# ---------------- Accounts ----------------
@check("pool")
def _pool(cx, c):
    s = ((cx.j("ops_summary.json") or {}).get("accounts") or {}).get("summary") or {}
    if not s:
        return R("grey", "accounts not read", evidence="ops_summary accounts")
    q, t = s.get("qualified_ever", 0), s.get("target") or 0
    st = "yellow" if q < t else "green"
    return R(st, f"{q} qualified of {t}; {s.get('production', 0)} in Production, {s.get('stage_a', 0)} in Stage A, {s.get('not_started', 0)} not started",
             value=q, threshold="red on a lock, checkpoint or restriction (not read yet); yellow when behind the target",
             evidence=f"ops_summary accounts.summary ({s.get('active')} active)")


@check("daily_status")
def _daily(cx, c):
    us = (cx.j("pixel_reader_ingest.json") or {}).get("users") or []
    if not us:
        return R("red", "no status reads recorded", evidence="pixel_reader_ingest.json users")
    ages = [(hours_since(parse(u.get("last_read"))), u.get("account")) for u in us]
    worst = max(a for a, _ in ages if a is not None)
    st = "red" if worst > c["red_over_h"] else "yellow" if worst > c["yellow_over_h"] else "green"
    return R(st, f"oldest status read {ago(worst)} old ({len(us)} accounts)", value=worst, oldest_h=worst,
             threshold=f"red over {c['red_over_h']} h, yellow over {c['yellow_over_h']} h",
             evidence="pixel_reader_ingest.json users[].last_read: " + ", ".join(f"{a} {ago(h)}" for h, a in ages))


@check("new_accounts")
def _new(cx, c):
    n = sysmap_node(cx, "C1")
    if not n:
        return R("grey", "launch checklists not read", evidence="system_map.json C1")
    txt = n.get("text") or ""
    done = n.get("status") == "working"
    return R("green" if done else "yellow", txt[:120] or "checklists open", threshold=f"yellow while a checklist is incomplete over {c['yellow_incomplete_days']} days",
             evidence="System map node C1 (launch checklists, 12 items each)")


# ---------------- Learn ----------------
@check("results_feed")
def _results(cx, c):
    z = cx.j("zernio_reel_reads.json") or {}
    best = [None]

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k == "read_at":
                    d = parse(v)
                    if d and (best[0] is None or d > best[0]):
                        best[0] = d
                else:
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(z)
    # 2026-11-06 PC-Claude: the feed's freshness is its latest pull (latest_at, every 2 h); read_at only appears when a
    # 48 h / 72 h read freezes, which needs new posts. Using read_at alone showed the healthy feed red on a posting gap.
    pulled = [None]
    def walk2(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k == "latest_at":
                    d = parse(v)
                    if d and (pulled[0] is None or d > pulled[0]):
                        pulled[0] = d
                else:
                    walk2(v)
        elif isinstance(o, list):
            for v in o:
                walk2(v)
    walk2(z)
    h = hours_since(pulled[0] or best[0])
    fh = hours_since(best[0])
    st = "red" if h is None or h > c["red_over_h"] else "yellow" if h > c["yellow_over_h"] else "green"
    return R(st, f"last Zernio results pull {ago(h)} ago; newest frozen 48/72 h read {ago(fh)} ago", value=h, oldest_h=h,
             threshold=f"red over {c['red_over_h']} h, yellow over {c['yellow_over_h']} h (latest pull)",
             evidence="zernio_reel_reads.json newest latest_at (pull) and read_at (frozen read)")


def pc_seen(cx):
    # Coder 2026-11-09: a worker only heartbeats between jobs, so a PC with every slot on a job read as offline.
    # A running job with a live lease owned by that PC ("<pc_id>:<worker>") is proof of life too.
    rows = cx.q("select pc_id, label, last_seen from pcs") or []
    now = time.time()
    leases = cx.q("select substr(lease_owner, 1, instr(lease_owner, ':') - 1), max(updated_at) from jobs "
                  "where state = 'running' and lease_until > ? and instr(lease_owner, ':') > 0 group by 1", (now,)) or []
    lease = {r[0]: float(r[1]) for r in leases if r[1]}
    out = {}
    for r in rows:
        seen = max([float(x) for x in (r[2], lease.get(r[0])) if x], default=None)
        out[r[0]] = (r[1], (now - seen) / 3600 if seen else None)
    return out


@check("pixel_reads")
def _pixel(cx, c):
    ro = next((r for r in (cx.j("ops_summary.json") or {}).get("routines") or [] if "pixel" in str(r.get("routine", "")).lower()), {})
    # pixelfix-1210: the Oct-29 OpenBot "reader" routine was retired in favor of Vincent's PC pixel_bridge/uploader daemon.
    # Only treat routine paused as a red blocker when the PC uploader itself is NOT pushing fresh reads.
    raw_paused = bool(ro.get("paused"))
    us = (cx.j("pixel_reader_ingest.json") or {}).get("users") or []
    last = max((parse(u.get("last_read")) for u in us if parse(u.get("last_read"))), default=None)
    h = hours_since(last)
    push = hours_since(parse((cx.j("pixel_reader_ingest.json") or {}).get("received_at")))
    pc_active = push is not None and push <= 2.0 and h is not None and h <= c["red_over_h"]
    paused = raw_paused and not pc_active
    red = paused or h is None or h > c["red_over_h"]
    st = "red" if red else "yellow" if h > c["yellow_over_h"] else "green"
    face = ("routine OFF; " if paused else "") + f"newest read {ago(h)} old; Vincent's PC push {ago(push)} ago"
    return R(st, face, value=h, oldest_h=h, threshold=f"red when the routine is off (and PC bridge idle) or reads are over {c['red_over_h']} h old; yellow over {c['yellow_over_h']} h",
             evidence=f"ops_summary routines ({ro.get('routine')}: {ro.get('note', '')}); pixel_reader_ingest users; bridge pcs")


@check("tests")
def _tests(cx, c):
    ts = (cx.j("ops_summary.json") or {}).get("tests") or []
    # [loops audit 2026-11-08] a decision recorded in auto_verdict.json (e.g. camp_0010 FAIL by Vincent, Nov 6) is not overdue
    decided = {k for k, v in ((cx.j("auto_verdict.json") or {}).get("tests") or {}).items() if isinstance(v, dict) and v.get("decision")}
    over = [(hours_since(parse(t.get("decide_at"))), t) for t in ts
            if parse(t.get("decide_at")) and parse(t.get("decide_at")) < now() and t.get("status") not in ("passed", "failed", "decided")
            and t.get("id") not in decided]
    pr = by_label(banner(cx).get("pipeline"), "Tests decided") or {}
    tail = f" ({pr.get('actual', 0):.0f} of {pr.get('target', 0):.0f} decided this month)" if pr else ""
    if not over:
        return R("green", "no test past its decide-by date" + tail, threshold=f"red when one is over {c['red_over_h']} h late, yellow when any is late")
    worst = max(h for h, _ in over)
    st = "red" if worst > c["red_over_h"] else "yellow"
    return R(st, f"{len(over)} test(s) past decide-by, oldest {ago(worst)} late" + tail, value=len(over), queue=len(over), oldest_h=worst,
             threshold=f"red when one is over {c['red_over_h']} h late, yellow when any is late",
             evidence="ops_summary tests[].decide_at: " + ", ".join(f"{t.get('name')} due {ict(parse(t.get('decide_at')))}" for _, t in over))


@check("lessons")
def _lessons(cx, c):
    tl = cx.j("test_learnings.json") or {}
    dec = [t for t in (cx.j("dash_cache.json") or {}).get("tests") or [] if t.get("status") in ("passed", "failed")]
    miss = [t.get("id") for t in dec if t.get("id") not in tl]
    st = "red" if len(miss) > c["red_over"] else "yellow" if miss else "green"
    return R(st, f"{len(miss)} decided test(s) without a lesson ({len(dec)} decided)", value=len(miss), queue=len(miss),
             threshold=f"red over {c['red_over']} missing, yellow when any is missing",
             evidence="test_learnings.json vs dash_cache tests. Not measured yet: whether lessons reach the next Producer brief." + (f" Missing: {', '.join(miss)}" if miss else ""))


DUE_MAX_H = 1.0     # lights2-1201: the reads-due list is rebuilt every 15 min; older than 1 h it is not read as "nothing due"
PHONE_PARTS = ("US share", "profile visits")


def due_reads(cx, max_h=DUE_MAX_H):
    """lights2-1201: the ONE reads-due list (core/sensors_watch.reads_due, stored as pixel.due_reels with pixel.due_at). Every Reel
    of a live Test past its 48 h read window, with what is missing. -> (rows, age_h); rows None when missing or older than max_h."""
    px = (cx.j("sensors_watch.json") or {}).get("pixel") or {}
    h = hours_since(parse(px.get("due_at")))
    if h is None or h > max_h or not isinstance(px.get("due_reels"), list):
        return None, h
    return [r for r in px["due_reels"] if isinstance(r, dict)], h


def _due_unread(h):
    return R("grey", f"not measured: the reads-due list is {ago(h) + ' old' if h is not None else 'missing'}", phase="stale_input",
             evidence="state/sensors_watch.json pixel.due_reels / due_at (core/sensors_watch.reads_due, every 15 min)")


@check("analyst_reads")
def _reads(cx, c):
    # lights2-1201: was the dashboard's own reads_due (empty on Dec 1 while 6 Reels were due); now the one shared list
    rows, h = due_reads(cx)
    if rows is None:
        return _due_unread(h)
    rd = [r for r in rows if r.get("missing")]
    over = [max(0.0, float(r.get("age_h") or 0) - 48) for r in rd]
    thr = f"red over {c['red_over_h']} h overdue, yellow when any is overdue (a Reel's read is due 48 h after it posts)"
    ev = "the one reads-due list: state/sensors_watch.json pixel.due_reels (core/sensors_watch.reads_due)"
    if not rd:
        return R("green", f"no reads overdue ({len(rows)} Reel(s) in their read window, all read)", threshold=thr, evidence=ev)
    worst = max(over)
    parts = sorted({m for r in rd for m in r.get("missing") or []})
    st = "red" if worst > c["red_over_h"] else "yellow"
    return R(st, f"{len(rd)} Reel read(s) overdue on {len({r.get('test_id') for r in rd})} test(s), worst {ago(worst)} late; missing: "
                 + ", ".join(parts), value=len(rd), queue=len(rd), oldest_h=worst, threshold=thr, evidence=ev)


# ---------------- Planning and people ----------------
def inbox(cx, who, c):
    ib = (((cx.j("ops_summary.json") or {}).get("inbox") or {}).get(who) or {})
    op = ib.get("open") or []
    try:   # small-self-1113 R-SMALL-SELF: only big questions wait on the person (small ones are the COS's / Rosie's)
        import inbox_hygiene as _IH
        _pm = {p.get("id"): p for p in ((cx.j("problems.json") or {}).get("problems") or []) if isinstance(p, dict)}
        op = [x for x in op if x.get("id") not in _pm or _IH.small_item_level({**_pm[x["id"]], "owner": _pm[x["id"]].get("owner") or who})[0] == "high"]
    except Exception:  # noqa: BLE001
        pass
    ages = [x.get("age_h") for x in op if isinstance(x.get("age_h"), (int, float)) and x.get("age_h") < 24 * 365]
    bad = len(op) - len(ages)
    worst = max(ages, default=None)
    if not op:
        return R("green", "no cards waiting", threshold=f"red when the oldest is over {c['red_over_h']} h, yellow over {c['yellow_over_h']} h")
    st = "red" if worst and worst > c["red_over_h"] else "yellow" if worst and worst > c["yellow_over_h"] else "green"
    old = max((x for x in op if x.get("age_h") == worst), key=lambda x: 0, default={})
    un = ((cx.j("ops_summary.json") or {}).get("inbox_counts") or {}).get(who) or {}
    return R(st, f"{len(op)} card(s) waiting, oldest {ago(worst)}", value=len(op), queue=len(op), oldest_h=worst,
             threshold=f"red when the oldest is over {c['red_over_h']} h, yellow over {c['yellow_over_h']} h",
             evidence=f"Problems inbox ({who}): oldest {old.get('id', '')} \"{str(old.get('title', ''))[:80]}\"; unanswered {un.get('unanswered')}, blockers {un.get('blockers')}"
                      + (f"; {bad} card(s) with a broken date ignored" if bad else ""))


@check("wait_vincent")
def _wv(cx, c):
    return inbox(cx, "ceo", c)


@check("wait_elle")
def _we(cx, c):
    return inbox(cx, "coo", c)


@check("routines")
def _routines(cx, c):
    missed = [(nid, n) for nid in ("P4", "P6", "P7") for n in [sysmap_node(cx, nid)] if n and n.get("status") not in ("working", None)]
    paused = [r.get("routine") for r in (cx.j("ops_summary.json") or {}).get("routines") or [] if r.get("paused")]
    st = "red" if len(missed) >= c["red_missed"] else "yellow" if missed or paused else "green"
    face = (f"{len(missed)} routine check-in(s) late; " if missed else "routine check-ins on time; ") + (f"{len(paused)} paused on purpose" if paused else "none paused")
    return R(st, face, value=len(missed), threshold=f"red when {c['red_missed']} are late, yellow when one is late or a routine is paused",
             evidence="System map P4/P6/P7 (" + "; ".join(f"{i}: {str(n.get('text'))[:60]}" for i, n in missed) + f"). Paused: {', '.join(paused) or 'none'}")


@check("board_hygiene")
def _board(cx, c):
    t = L((cx.j("work_planning.json") or {}).get("tasks"))
    today = now().astimezone(ICT).strftime("%Y-%m-%d")
    od = [x for x in t if x.get("status") in ("planned", "in_progress", "waiting") and x.get("scheduled_date") and str(x["scheduled_date"])[:10] < today]
    st = "red" if len(od) > c["red_over"] else "yellow" if od else "green"
    oldest = min((str(x["scheduled_date"])[:10] for x in od), default=None)
    return R(st, f"{len(od)} open task(s) past their date" + (f", oldest {oldest}" if oldest else ""), value=len(od), queue=len(od),
             threshold=f"red over {c['red_over']}, yellow when any", evidence=f"work_planning.json: {sum(1 for x in t if x.get('status') in ('planned', 'in_progress', 'waiting'))} open tasks")


@check("calendar_clutter")
def _cal(cx, c):
    """Vincent's Google Calendar, read only (Vincent, Nov 6 00:20 ICT: "Yes" to read-only calendar access), through the copy the Self
    desktop calendar bridge keeps in his Self (app_settings desktop_calendar_public_cache_v1: main calendar, the day's agenda, sync time).
    Counts and times only, never event names (bots read the tracker too). Plus the events hole.fm itself adds (one per Problem)."""
    d = cx.j("problems.json")
    per, made = {}, set()
    for p in (L(d.get("problems") if isinstance(d, dict) else d) if d is not None else []):
        cid = str(p.get("cal_event_id") or "")
        if not cid:
            continue
        if not cid.startswith("pending:"):
            made.add(cid)
        t = parse(p.get("created_at"))
        if t:
            k = t.astimezone(ICT).strftime("%Y-%m-%d")
            per[k] = per.get(k, 0) + 1
    days7 = [(now().astimezone(ICT) - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(7)]
    worst = max(per.get(k, 0) for k in days7)
    made_note = (f"hole.fm added {per.get(days7[0], 0)} event(s) today, at most {worst} a day this week (problems.json)"
                 if d is not None else "hole.fm's own events not read (problems.json missing or unreadable)")
    src = c.get("self_db") or "/opt/transcendence/data/workspaces/620d8cd2-359f-413b-8de2-de7be90f492d/transcendence-os.sqlite"
    try:
        db = sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=3)
        try:
            row = db.execute("select value from app_settings where key = 'desktop_calendar_public_cache_v1'").fetchone()
        finally:
            db.close()
        cal = json.loads(row[0]) if row and row[0] else None
    except (sqlite3.Error, ValueError, TypeError) as e:
        return R("grey", "Your calendar not read", evidence=f"Self's calendar copy could not be read ({type(e).__name__}). {made_note}.")
    if not isinstance(cal, dict) or cal.get("status") != "connected":
        st_ = cal.get("status") if isinstance(cal, dict) else "missing"
        return R("grey", "Your calendar not read: Self's calendar link is not connected",
                 evidence=f"Self's calendar copy: {st_}. {made_note}.")
    synced = parse(cal.get("lastSyncedAt"))
    age = hours_since(synced)
    grey_h, stale_h, busy = c.get("grey_after_h", 72), c.get("stale_yellow_h", 12), c.get("busy_yellow_over", 12)
    if age is None or age > grey_h:
        return R("grey", f"Your calendar copy is too old to judge (last synced {ict(synced) or 'never'})",
                 threshold=f"grey when the copy is over {grey_h} h old",
                 evidence=f"Self's desktop app refreshes the copy when it runs. {made_note}.")

    def day_of(e):
        s = str(e.get("start") or "")
        if len(s) == 10:
            return s
        t = parse(s)
        return t.astimezone(ICT).strftime("%Y-%m-%d") if t else None

    sday = synced.astimezone(ICT).strftime("%Y-%m-%d")
    evs = [e for e in L(cal.get("agenda")) if isinstance(e, dict) and day_of(e) == sday]
    timed = [e for e in evs if not e.get("allDay")]
    hours = 0.0
    for e in timed:
        a, b = parse(e.get("start")), parse(e.get("end"))
        if e.get("transparency") != "transparent" and a and b and b > a:
            hours += (b - a).total_seconds() / 3600
    hf = sum(1 for e in evs if str(e.get("id")) in made or str(e.get("remoteId")) in made)
    ov = int(cal.get("overlapCount") or 0)
    failed = len(L(cal.get("failedCalendarIds")))
    loc = synced.astimezone(ICT)
    when = "today" if sday == days7[0] else f"on {loc:%b} {loc.day} (latest copy)"
    issues = []
    if len(evs) > busy:
        issues.append(f"over {busy} events")
    if ov:
        issues.append(f"{ov} overlap(s)")
    if worst > c.get("yellow_over_per_day", 8):
        issues.append(f"hole.fm added {worst} in one day")
    if age > stale_h:
        issues.append(f"copy {age:.0f} h old: open Self on your computer to refresh it")
    if failed:
        issues.append(f"{failed} calendar(s) failed to sync")
    face = (f"{len(evs)} events {when}: {len(timed)} timed ({hours:.1f} h booked), {len(evs) - len(timed)} all-day, {hf} added by hole.fm"
            + (" · " + ", ".join(issues) if issues else ""))
    return R("yellow" if issues else "green", face, value=len(evs),
             threshold=(f"yellow over {busy} events a day, any overlap, hole.fm adding over {c.get('yellow_over_per_day', 8)} a day, "
                        f"or a copy over {stale_h} h old; grey over {grey_h} h"),
             evidence=(f"Your main Google Calendar, read only, through Self's calendar copy (last synced {ict(synced)}; "
                       f"{len(L(cal.get('selectedCalendarIds')))} calendar read). Counts and times only, no event names. {made_note}."))


# ---------------- Systems ----------------
@check("holefm_tools")
def _tools(cx, c):
    up = cx.unit("hole-mcp.service", "ActiveState").get("ActiveState") == "active"
    hs = cx.j("/var/lib/holefm-health/status.json") or {}
    ch = hs.get("checks") or {}
    age = (time.time() - float(hs.get("checked_at") or 0)) / 60
    last = None
    try:
        lines = (STATE / "health_check.log.jsonl").read_text(encoding="utf-8").strip().splitlines()
        last = json.loads(lines[-1]) if lines else None
    except Exception:
        pass
    err = (last or {}).get("error")
    down = ch.get("services_down") or []
    red = (not up) or bool(down) or bool(err) or age > 30
    st = "red" if red else "yellow" if hs.get("alerts") else "green"
    face = ("hole-mcp up" if up else "hole-mcp DOWN") + (f"; services down: {', '.join(down)}" if down else "") + ("; last health check failed" if err else "; health check ok")
    return R(st, face, threshold="red when hole-mcp or a service is down, or the health check failed",
             evidence=f"systemctl hole-mcp; holefm-health {age:.0f} min ago (alerts {hs.get('alerts')}); health_check.log.jsonl last {str((last or {}).get('at') or (last or {}).get('ts') or '')[:25]}")


@check("write_worker")
def _write(cx, c):
    units = ["hole-mcp-write-marketing.service", "hole-mcp-write-self.service", "hole-mcp-write-authorize.service"]
    down = [u.split(".")[0] for u in units if cx.unit(u, "ActiveState").get("ActiveState") != "active"]
    return R("red" if down else "green", f"{len(units) - len(down)} of {len(units)} write workers up", threshold="red when a write worker is down",
             evidence=f"systemctl {', '.join(units)}" + (f"; down: {', '.join(down)}" if down else "") + ". A save probe is phase 3.")


@check("openbot_agents")
def _openbot(cx, c):
    p, bad = openbot_status(cx, "agents")
    if bad:
        return bad
    run = p.get("running") or []
    top = run[0] if run else None
    oldest = top.get("age_h") if top else None
    fails = p.get("failed_routines_24h") or []
    rule = f"red when a bot works over {c['red_stuck_h']} h on one turn; yellow over {c['yellow_stuck_h']} h, a failed routine in 24 h, or a paused queue"
    st = "red" if (oldest or 0) > c["red_stuck_h"] else "yellow" if ((oldest or 0) > c["yellow_stuck_h"] or fails or p.get("paused_queues")) else "green"
    face = f"{len(run)} bot(s) working" + (f", longest {top.get('agent')} {ago(oldest)}" if top else "")
    if fails:
        names = sorted({f.get("routine") or "a routine" for f in fails})
        face += f"; {len(fails)} routine run(s) failed in 24 h ({', '.join(names[:3])})"
    if p.get("paused_queues"):
        face += f"; {p['paused_queues']} queue(s) paused"
    return R(st, face, value=len(run), oldest_h=oldest, threshold=rule,
             evidence="OpenBot openbot.db turns not completed (7 days) + routine runs failed (24 h) + queue state")


@check("workers_pcs")
def _pcs(cx, c):
    pcs = pc_seen(cx)
    if not pcs:
        return R("grey", "bridge PCs not read", evidence=str(QUEUE))
    lim = c["offline_min"] / 60
    off = {k: v for k, v in pcs.items() if v[1] is None or v[1] > lim}
    st = "red" if "vps-worker" in off else "yellow" if off else "green"
    face = "all online" if not off else "offline: " + ", ".join(f"{v[0].split(' (')[0]} {ago(v[1])}" for k, v in off.items())
    return R(st, face, threshold=f"red when the VPS worker is offline over {c['offline_min']} min; yellow when a PC or laptop is",
             evidence="bridge queue pcs.last_seen or live job lease: " + ", ".join(f"{k} {ago(v[1])} ago" for k, v in pcs.items()))


@check("pixel_phone")
def _phone(cx, c):
    # 2026-11-06: PC on = fresh PC push (pc_uploader, every 5 min) or the owner-pc job worker; the worker alone said
    # "PC is off" for 3 days while the PC was on. no_device only updates when the reader runs, so no read for 24 h = not confirmed.
    pr = cx.j("pixel_reader_ingest.json") or {}
    pc = pc_seen(cx).get("owner-pc", ("", None))[1]
    push = hours_since(parse(pr.get("received_at")))
    runs = [parse(r.get("at")) for r in pr.get("runs") or [] if isinstance(r, dict) and parse(r.get("at"))]
    run_h = hours_since(max(runs)) if runs else None
    rows, _dh = due_reads(cx)   # lights2-1201: the one shared list; phone reads due = US share or profile visits missing
    due = None if rows is None else sum(1 for r in rows if set(r.get("missing") or []) & set(PHONE_PARTS))
    pc_on = (push is not None and push <= 0.5) or (pc is not None and pc <= 0.5)
    if not pc_on:
        face = f"offline (Vincent's PC not reporting; last push {ago(push)} ago)"
    elif pr.get("no_device"):
        face = "offline (PC on; phone not connected to it)"
    elif run_h is None or run_h > 24:
        face = f"not confirmed (PC on; no phone read for {ago(run_h)})"
    else:
        face = None
    off = face is not None
    st = "red" if off and due else "yellow" if off else "green"
    return R(st, (face or "connected") + (f"; {due} phone read(s) due" if due else "; reads due: not known" if due is None else ""),
             threshold="red when offline or not confirmed while reads are due; yellow when offline or not confirmed",
             evidence=f"PC push {pr.get('received_at')} from {pr.get('pc')} ({ago(push)} ago); newest phone read run {ago(run_h)} ago; "
                      f"no_device={pr.get('no_device')} (set by reader runs only); owner-pc job worker last seen {ago(pc)} ago")


@check("spend_caps")
def _spend(cx, c):
    cp = cx.j("/var/lib/hfm-spend/caps.json") or {}
    caps = cp.get("caps") or {}
    if not caps:
        return R("grey", "caps not read", evidence="/var/lib/hfm-spend/caps.json")
    td = max((cp.get("today") or {}).get("factory_reports", 0), (cp.get("today") or {}).get("wavespeed_ledger", 0))
    mo = max((cp.get("month") or {}).get("factory_reports", 0), (cp.get("month") or {}).get("wavespeed_ledger", 0))
    dp, mp = 100 * td / caps["daily_usd"], 100 * mo / caps["monthly_usd"]
    jobs = (cp.get("jobs_today") or 0, caps.get("jobs_per_day") or 0)
    worst = max(dp, mp, 100 * jobs[0] / jobs[1] if jobs[1] else 0)
    st = "red" if worst >= 100 else "yellow" if worst >= c["yellow_at_pct"] else "green"
    return R(st, f"${td:.2f} today of ${caps['daily_usd']:.0f}, ${mo:.2f} this month of ${caps['monthly_usd']:.0f}, {jobs[0]} of {jobs[1]} jobs", value=worst,
             threshold=f"red at a cap (new jobs refused), yellow at {c['yellow_at_pct']}%", evidence=f"caps.json {cp.get('at')} (signed caps, read only)")


@check("proxies_billing")
def _bill(cx, c):
    """Rosie's proxy top-up / bills reminder routines on the OpenBot host: next run = the renewal date (phase 3 status push)."""
    p, bad = openbot_status(cx, "renewals")
    if bad:
        return bad
    items = p.get("items") or []
    if not items:
        return R("grey", "no renewal reminders found", evidence="OpenBot routines named top-up / renew / bill")
    rule = f"red when a reminder is off, failed its last run or is past due; yellow when one is due within {c['yellow_within_days']} days"
    bad_, soon = [], []
    for it in items:
        nxt = parse(it.get("next_at"))
        h = (now() - nxt).total_seconds() / 3600 if nxt else None          # positive = past, negative = still to come
        if not it.get("active") or it.get("last_status") == "failed" or (h is not None and h > 1):
            bad_.append(it["name"])
        elif h is not None and -h <= c["yellow_within_days"] * 24:
            soon.append(f"{it['name']} {ict(nxt)}")
    st = "red" if bad_ else "yellow" if soon else "green"
    face = (f"{len(bad_)} reminder(s) off, failed or past due: {', '.join(bad_[:3])}" if bad_ else
            f"due within {c['yellow_within_days']} days: {'; '.join(soon[:3])}" if soon else f"{len(items)} renewal reminders on schedule")
    return R(st, face, value=len(bad_) or len(soon), threshold=rule, evidence="OpenBot projection_agent_routines + triggers + runs (names and times only)")


@check("expense_feed")
def _expense_feed(cx, c):
    """Finances bot ledger (finances/finances-ledger.csv on the OpenBot host, "expenses" part of the phase 3 push): new rows keep
    coming. Nov 17: the Daily money log (Gmail) routine failed from Nov 10 (Google token expired) and the ledger sat on Nov 9."""
    p, bad = openbot_status(cx, "expenses")
    if bad:
        return bad
    if not p:
        return pending("The OpenBot status push has no expenses part yet (tracker-status-push.py on the OpenBot host).")
    red = c.get("red_days", 3)
    rule = f"red when the newest ledger row is {red} or more days old; green otherwise"
    run = p.get("last_run") or {}
    why = f"; last {run.get('name') or 'money log'} run {run.get('status')}" + (f": {str(run.get('error'))[:140]}" if run.get("error") else "") if run else ""
    try:
        newest = datetime.strptime(str(p.get("newest_row_date") or "")[:10], "%Y-%m-%d").date()
    except ValueError:
        newest = None
    if newest is None:
        return R("red", f"ledger has no dated rows ({p.get('rows') or 0} rows){why}", value=None, threshold=rule,
                 evidence="OpenBot host finances/finances-ledger.csv (row count + newest date only, no amounts)")
    days = (now().astimezone(ICT).date() - newest).days
    st = "red" if days >= red else "green"
    face = f"newest ledger row {newest.isoformat()} ({days} days old), {p.get('rows') or 0} rows" + (why if st == "red" or run.get("status") == "failed" else "")
    # empire-hud-1117 Task 5d: rows booked into Self's Business book (core/expense_books.py, reels-expense-books.timer)
    eb = cx.j("expense_books.json") or {}
    ebs = eb.get("summary") or {}
    ages = []
    for r_ in (eb.get("rows") or {}).values():
        if r_.get("state") in ("new", "pending", "uncertain", "held"):
            ages.append(hours_since(parse(r_.get("received_at"))) or 0.0)
    wait_h = max(ages) if ages else None
    last = parse(ebs.get("last_booked_at"))
    face += f"; booked into Self: {ebs.get('booked') or 0}" + (f" (last {ict(last)})" if last else "")
    if ages:
        face += f"; {len(ages)} waiting, oldest {ago(wait_h)}"
    if st == "green" and wait_h is not None and wait_h > 1:
        st = "yellow"
    rule += "; yellow when a ledger row waits over 1 h to be booked into Self"
    return R(st, face, value=days, oldest_h=days * 24, queue=len(ages), threshold=rule,
             evidence="OpenBot host finances/finances-ledger.csv (row count + newest date only, no amounts) + Daily money log (Gmail) last run"
                      + f"; state/expense_books.json: {ebs.get('backfill') or 0} back-fill rows held for the owner, {ebs.get('skipped') or 0} skipped (not business expenses / need a rate)")


@check("servers_sync")
def _servers(cx, c):
    try:
        st_ = os.statvfs("/")
        disk = 100 * (1 - st_.f_bavail / st_.f_blocks)
    except Exception:
        disk = None
    sync_h, _ = cx.timer_last("holefm-sync-stage.timer")
    bk = cx.j("/var/lib/holefm-backup/status.json") or {}
    nb = bk.get("nightly") or {}
    bh = (time.time() - float(nb.get("at") or 0)) / 3600 if nb.get("at") else None
    probs = []
    if disk is not None and disk > c["red_disk_pct"]:
        probs.append("disk")
    if sync_h is None or sync_h * 60 > c["red_sync_min"]:
        probs.append("sync")
    if not nb.get("ok") or bh is None or bh > c["red_backup_h"]:
        probs.append("backup")
    st = "red" if probs else "yellow" if disk and disk > c["yellow_disk_pct"] else "green"
    return R(st, f"disk {disk:.0f}% used; sync {ago(sync_h)} ago; nightly backup {ago(bh)} ago{' ok' if nb.get('ok') else ' FAILED'}", value=disk,
             threshold=f"red when disk is over {c['red_disk_pct']}%, sync is over {c['red_sync_min']} min old or the nightly backup is missing; yellow when disk is over {c['yellow_disk_pct']}%",
             evidence=f"df /; holefm-sync-stage.timer; holefm-backup status (weekly ok={ (bk.get('weekly') or {}).get('ok') })")


@check("security")
def _sec(cx, c):
    try:
        out = subprocess.run(["sshd", "-T"], capture_output=True, text=True, timeout=10).stdout
        m = re.search(r"^passwordauthentication (\w+)", out, re.M)
        v = m.group(1) if m else "unknown"
    except Exception:
        v = "unknown"
    if v == "yes":
        return R("yellow", "password login over SSH is allowed", threshold="yellow until Vincent decides", evidence="sshd -T passwordauthentication yes")
    return R("green" if v == "no" else "grey", f"password SSH login: {v}", evidence="sshd -T")


# ---------- engine ----------
# ======================================================================================================================
# Whole-business remap (Vincent 2026-11-05: "Ok heres your task u need to look at my business systems and remap my entir
# business?"; brief from COS Secretary 2). Read-only checks for the ladder (hole.fm's own 12-step journey), each account, the
# Autopilot, Positioning, Stage B, Production Health, money sources and the hole.fm bottleneck note. They only import hole.fm's
# own read functions (operating_state.build, account_stage.build, portfolio_engine.build); nothing here writes outside
# state/system_tracker_os.json (our cache). Plain words on every face: tests are named account · cluster · date, never by id.
# ======================================================================================================================
OS_CACHE = STATE / "system_tracker_os.json"


def bcfg(cx):
    return cx.cfg.get("business") or {}


def _ctrlfix_tests(tests):
    """ctrlfix-1107 (Vincent 2026-11-07 "Yes, fix all"). operating_state (pinned) falls back to the ACCOUNT's scoreboard for a
    Test with no post ledger of its own, so a repair Test showed its parent's posts (camp_0017 showed camp_0010's 6 posts and
    6,177 reach). Here, on our cache only: (1) a non-Qualification Test counts only its own posts (next_test.sample_coverage);
    with none, its reach / USR / PVR are blank; (2) a Production Test is in progress from its start date (ICT), posts or not;
    (3) a Test with a recorded decision shows that decision instead of 'in progress'."""
    import state as _S
    import next_test as _NT
    today = datetime.now(ICT).date().isoformat()
    for t in tests or []:
        if not isinstance(t, dict):
            continue
        try:
            c = _S.get_campaign(t.get("id")) or {}
        except Exception:  # noqa: BLE001
            continue
        try:
            if t.get("stage") != "account_qualification" and not t.get("read"):
                own = _NT.sample_coverage(c or {"id": t.get("id")})["published"]
                if isinstance(t.get("published"), (int, float)) and t["published"] > own:
                    t["published_inherited"] = t["published"]
                    t["published"] = own
                    if own == 0:
                        for k in ("combined_reach", "usr", "pvr"):
                            t[k] = None
                        t["own_posts_note"] = "no Reels of its own yet; the account's earlier numbers are not credited to it"
            start = str(c.get("start") or t.get("start") or "")[:10]
            if (t.get("stage") == "production" and t.get("phase") == "planned" and start and start <= today
                    and not c.get("failed") and not c.get("end")):
                t["phase"], t["phase_source"] = "in_progress", "production start date"
                t["phase_reason"] = f"Production runs from its start date {start}, posted or not"
            dec = (c.get("qualification_read") or {}).get("decision") or {}
            if dec.get("value") and t.get("phase") not in ("failed",):
                v = str(dec["value"]).upper()
                t["phase"] = "failed" if v in ("FAIL", "REPLACE", "RETIRE") else "decided"   # fix1201: NO_RESULT is decided, never failed
                t["phase_source"], t["phase_at"], t["decision"] = "recorded decision", dec.get("at"), v
                t["phase_reason"] = f"{v} by {dec.get('by') or '?'} on {str(dec.get('at') or '')[:10]}"
        except Exception:  # noqa: BLE001
            continue
    return tests


def _build_os_cache():
    """Build hole.fm's operating state + account stages + portfolio into state/system_tracker_os.json (slow: 1-3+ min under load)."""
    import operating_state as OS
    import account_stage as AS
    import portfolio_engine as PE
    s = OS.build(include_work_plan=False)
    _ctrlfix_tests(s.get("tests"))   # ctrlfix-1107
    o = {k: s.get(k) for k in ("journey", "bottleneck", "tests", "account_progress", "production_health", "parent_review",
                               "macro", "test_summary", "strategy")}
    o["accounts_stage"] = AS.build()
    o["portfolio"] = PE.build()
    o["_t"] = time.time()
    tmp = OS_CACHE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(o, ensure_ascii=False, default=str), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, OS_CACHE)
    return o


def _spawn_os_rebuild():
    """L31 (2026-11-06): the build can outlast the tracker's 120 s run budget under load (every run then timed out and no snapshot
    was written). A stale cache now rebuilds in its own transient unit (systemd refuses a second unit of the same name, so it is
    single flight) and this run keeps the last good cache; the stale gate greys the boxes that read it once it is over 3 h old."""
    try:
        subprocess.run(["systemd-run", "--no-block", "--quiet", "--collect", "--unit=reels-tracker-oscache",
                        "--property=TimeoutStartSec=1200", "--property=Nice=10", f"--working-directory={ROOT}",
                        sys.executable, str(Path(__file__).resolve()), "os-cache"], capture_output=True, timeout=15)
    except Exception:  # noqa: BLE001
        pass


def biz(cx):
    """hole.fm's operating state + account stages + portfolio, from state/system_tracker_os.json. Rebuilt in the background when older
    than business.cache_min minutes (stale cache beats a timeout); built inline only when no cache exists at all."""
    if hasattr(cx, "seen"):
        cx.seen.add("system_tracker_os.json")
    if getattr(cx, "_biz", None) is not None:
        return cx._biz
    keep = float(bcfg(cx).get("cache_min", 15))
    o = None
    try:
        o = json.loads(OS_CACHE.read_text(encoding="utf-8"))
    except Exception:
        o = None
    if o is not None:
        if (time.time() - float(o.get("_t", 0))) / 60 > keep:
            _spawn_os_rebuild()
    else:
        try:
            o = _build_os_cache()
        except Exception as e:  # noqa: BLE001
            o = {"_err": f"{type(e).__name__}: {str(e)[:160]}"}
    cx._biz = o
    return o


def short(h):
    """'@scarlett.isz.rose' -> 'isz.rose'; 'IG18 scarlett_1_rosie' -> 'IG18'."""
    h = str(h or "").strip()
    m = re.match(r"^(IG\d+|FB\d+)\b", h)
    if m:
        return m.group(1)
    h = h.lstrip("@")
    return h[len("scarlett."):] if h.startswith("scarlett.") else h


def ccode(cx, name):
    """cluster name or code -> 'C2'; unknown -> the name cut short."""
    n = str(name or "")
    import vertical_id as _VID
    if re.fullmatch(r"(?:V-?\d+|N?C\d+)", n, re.I):
        return _VID.norm_id(n) or n
    for code, c in (bcfg(cx).get("clusters") or {}).items():
        if any(k.lower() in n.lower() for k in c.get("match") or []):
            return code
    return n[:24]


def day(s):
    d = parse(s)
    return d.astimezone(ICT).strftime("%b %-d") if d else ""


def tname(cx, t):
    """a test in plain words: account · cluster · stage · date."""
    stage = {"usr_repair": "US-share repair", "stage_a": "Stage A", "stage_b": "Stage B", "production": "Production",
             "account_qualification": "qualification"}.get(t.get("stage"), str(t.get("stage") or "test").replace("_", " "))
    bits = [short(t.get("handle")), ccode(cx, t.get("cluster")) if t.get("cluster") else "", stage, day(t.get("start") or t.get("planned_start"))]
    return " · ".join(b for b in bits if b)


def test_by_id(cx, tid):
    return next((t for t in biz(cx).get("tests") or [] if t.get("id") == tid), None)


def pacct(cx, handle=None, pid=None):
    for a in (biz(cx).get("portfolio") or {}).get("accounts") or []:
        if (pid and a.get("profile_id") == pid) or (handle and str(a.get("handle", "")).lower() == str(handle).lower()):
            return a
    return None


def posts_since(cx, hours, pids=None):
    ps = L((cx.j("reel_posts.json") or {}).get("posts"))
    out = []
    for p in ps:
        d = parse(p.get("published_at"))
        if (p.get("status") == "published" and is_reel(p) and d and hours_since(d) <= hours
                and (pids is None or p.get("profile_id") in pids)):
            out.append(p)
    return out


def last_post_for(cx, pid):
    ps = [parse(p.get("published_at")) for p in L((cx.j("reel_posts.json") or {}).get("posts"))
          if p.get("status") == "published" and p.get("profile_id") == pid and is_reel(p)]
    ps = [p for p in ps if p]
    return max(ps) if ps else None


def _cache_note(cx):
    b = biz(cx)
    if b.get("_err"):
        return None, R("grey", "hole.fm operating state not read", evidence=b["_err"], phase="error")
    age = (time.time() - float(b.get("_t", 0))) / 60
    return f"hole.fm operating state read {age:.0f} min ago" + (f" (rebuild failed: {b['_stale_err']})" if b.get("_stale_err") else ""), None


# ---------------- the ladder: one no-code check kind per step (custom kind "ladder_step") ----------------
STEP_RULES = {
    "1": "Tracking: every account's results, profile visits and link taps can be read.",
    "2": "Positioning: ICP, Position, Brand Core and Reel Intelligence written and signed.",
    "3": "6 Reels (3 ideas x 2 versions), read 48 h after the last; 100+ views each; QUALIFY at organic US share 30%+.",
    "3.5": "Tester until Stage A passes, Production after.",
    "4": "6 Reels (3 ideas x 2 versions) read at 48 h: 1 strong idea + US 30% + 3,000 reach = PASS; one US-share repair.",
    "5": "The Stage A winner on that account, up to 3 clusters, about 3 normal + 1-2 trial Reels a day.",
    "6": "Windows of 9 Reels read at 72-96 h; 2 weak windows in a row = review; stable = 1 week on target.",
    "7": "Bio-link taps 30% of profile visits; card 90%; Stacked arrival 90%.",
    "8": "Subscribers 12% of visits and 400 per 1M views.",
    "9": "First buyers 12% of new subs; repeat buyers 30% (HoleAI + Vincent).",
    "10": "30-day NET per 1M views from a mature cohort (400 subs aged 30 days).",
    "11": "Views, Reels and accounts needed for $20K a month.",
    "12": "R7: all accounts stable, margin 50%+, cost 50c or less per $1, pool +1, max 8 accounts, once in 30 days.",
}


POS_HOOK = None   # tests: fn() -> {"live": [model names], "positions": [{"model", "status"}]}


def _positions_now() -> dict:
    """Read only: the live models (models.json status live) and each one's position row as the PMF ladder reads it
    (core/tests_flight positioning: status testing | passed | failed; pmf_ladder marks its position step done only on passed)."""
    if POS_HOOK is not None:
        return POS_HOOK()
    import models as M
    import tests_flight as TF
    data, _code = TF.api_get("Vincent")
    return {"live": [m.get("name") or m["id"] for m in M.all_models() if m.get("status") == "live"],
            "positions": [p for p in (data or {}).get("positioning") or [] if isinstance(p, dict)]}


POS_WORD = {"testing": "on test (the views read has not passed yet)", "failed": "failed (the next position is drafted on the market maps)"}


def step2_box(inp: dict, rule: str, note: str) -> dict:
    """Pure. Green only when every live model's position passed; red when a live model has no position or its position failed;
    yellow while one is on test; no live model = grey."""
    live = list((inp or {}).get("live") or [])
    if not live:
        return R("grey", "not measured: no live model", threshold=rule, evidence=f"models.json · {note}")
    pos = {}
    for p in (inp or {}).get("positions") or []:
        pos.setdefault(p.get("model"), p)
    rows = [(m, (pos.get(m) or {}).get("status")) for m in live]
    ev = f"each live model's position (tests_flight positioning, the PMF ladder's position step) · {note}"
    thr = "green only when every live model's position passed; red when one has none or it failed; yellow while one is on test"
    if all(s == "passed" for _m, s in rows):
        return R("green", "done: " + ", ".join(f"{m}'s position passed" for m, _s in rows), value=len(rows), threshold=thr, evidence=ev)
    face = "; ".join(f"{m}: position " + (POS_WORD.get(s) or (s or "not set")) for m, s in rows)
    bad = any(s in (None, "failed") for _m, s in rows)
    return R("red" if bad else "yellow", face[:300], value=sum(1 for _m, s in rows if s == "passed"), threshold=thr, evidence=ev)


def ladder_step(cx, c):
    step = str((c.get("params") or {}).get("step") or "")
    note, bad = _cache_note(cx)
    if bad:
        return bad
    st_ = next((s for s in biz(cx).get("journey") or [] if str(s.get("n")) == step), None)
    if not st_:
        return R("grey", f"no step {step} in hole.fm's journey", evidence="operating_state journey")
    p = st_.get("progress") or {}
    done, need, of = p.get("done") or 0, p.get("needed"), p.get("of")
    moving = (p.get("in_progress") or 0) + (p.get("preparing") or 0)
    who = biz(cx).get("accounts_stage") or {}
    accs = [a for a in who.get("accounts") or [] if not a.get("archived")]
    extra = ""
    if step == "3":
        extra = f" · mode {(biz(cx).get('portfolio') or {}).get('mode_label') or (biz(cx).get('portfolio') or {}).get('mode') or '?'}"
    if step == "4":
        names = [f"{short(a['handle'])} {a.get('stage_a_cluster') or ''}".strip() for a in accs if a.get("stage") == "stage_a"]
        extra = (" · in Stage A now: " + ", ".join(names)) if names else ""
    if step == "5":
        names = [f"{short(a['handle'])} ({' + '.join(ccode(cx, x) for x in (pacct(cx, pid=a['profile_id']) or {}).get('production_cluster_ids') or []) or a.get('production_clusters')})"
                 for a in accs if a.get("stage") == "production"]
        extra = (" · " + ", ".join(names)) if names else ""
    lab = p.get("label") or "reached"
    base = f"{done} {lab}" + (f" of {need} needed" if need else (f" of {of} accounts" if of else "")) + (f", {moving} on the way" if moving else "")
    rule = STEP_RULES.get(step, "")
    state = st_.get("state")
    if step == "2":   # lights2-1202 C-LH43: done only when each live model's ladder position step is done (never the journey alone)
        try:
            return step2_box(_positions_now(), rule, note)
        except Exception as exc:  # noqa: BLE001  unreadable = not measured, never the journey's "done"
            return R("grey", "not measured: the live models' positions could not be read", phase="error", threshold=rule,
                     evidence=f"{type(exc).__name__}: {str(exc)[:200]}")
    if state == "done":
        return R("green", "done" + (f" ({base})" if p else ""), threshold=rule, evidence=note)
    if state == "current":
        gap = (need or 0) - done
        if gap > 0 and not moving:
            return R("red", f"current step: {base}; nothing is moving toward the other {gap}" + extra, value=done,
                     threshold="red when the current step has a gap and no account is on the way; yellow with a gap", evidence=f"{rule} · {note}")
        return R("yellow" if gap > 0 else "green", f"current step: {base}" + extra, value=done, threshold=rule, evidence=note)
    if done or moving:
        return R("green", f"{base}" + extra, value=done, threshold="reached by at least one account; the boxes beside it show if it flows",
                 evidence=f"{rule} · {note}")
    return R("grey", "not reached yet", threshold=rule, evidence=f"hole.fm journey step {step}: {st_.get('name')} ({state}) · {note}")


# ---------------- one box per account (custom kind "account_stage") ----------------
SETUP_WORDS = {"email": "email", "2fa": "2FA", "profile": "profile", "zernio": "Zernio connect", "adspower": "AdsPower profile",
               "tracking": "tracking", "insights": "Insights", "brand": "brand match", "schedule": "posting schedule"}


def account_stage(cx, c):
    h = str((c.get("params") or {}).get("handle") or "")
    note, bad = _cache_note(cx)
    if bad:
        return bad
    a = next((x for x in (biz(cx).get("accounts_stage") or {}).get("accounts") or [] if str(x.get("handle", "")).lower() == h.lower()), None)
    if not a:
        return R("grey", f"{h} is not in hole.fm's account list", evidence="account_stage.build")
    if a.get("archived"):
        return R("grey", f"{short(h)}: archived" + (" (replaced)" if a.get("replaced") else ""), evidence=note)
    pa = pacct(cx, pid=a.get("profile_id")) or {}
    prog = next((x for x in biz(cx).get("account_progress") or [] if x.get("id") == a.get("profile_id")), {})
    t = test_by_id(cx, prog.get("test_id")) if prog.get("test_id") else None
    last = last_post_for(cx, a.get("profile_id"))
    lh = hours_since(last)
    stage = a.get("stage")
    red_h = float(c.get("red_above") or 48)
    if stage == "not_started":
        miss = pa.get("launch_missing") or []
        face = f"{short(h)}: ready, no test yet" if not miss else f"{short(h)}: setup has {len(miss)} items open (first: {str(miss[0])[:48]})"
        return R("yellow", face + f" · next: {prog.get('next') or 'declare its qualification test'}",
                 threshold="yellow until its qualification test starts", evidence=f"account_stage + portfolio launch checklist · {note}")
    if stage == "production":
        cl = " + ".join(ccode(cx, x) for x in pa.get("production_cluster_ids") or []) or f"{a.get('production_clusters')} clusters"
        n7 = len(posts_since(cx, 168, {a.get("profile_id")}))
        need = float(bcfg(cx).get("reels_per_day", 3)) * 7
        st = "red" if (lh is None or lh > red_h) else "yellow" if n7 < need * 0.75 else "green"
        return R(st, f"{short(h)}: Production {cl} · {n7} of {need:.0f} Reels in 7 days · last post {ago(lh)} ago · stable {pa.get('stable_days') or 0} of 7 days",
                 value=n7, oldest_h=lh, threshold=f"red when no post for {red_h:.0f} h; yellow under 75% of {need:.0f} a week",
                 evidence=f"next: {prog.get('next') or '-'} · reel_posts.json · {note}")
    if stage in ("stage_a", "qualifying", "stage_b"):
        what = {"stage_a": f"Stage A {a.get('stage_a_cluster') or ''}".strip(), "qualifying": "qualifying", "stage_b": "Stage B"}[stage]
        tt = ""
        if t:
            tt = f" · {('repair: ' if t.get('stage') == 'usr_repair' else '')}{t.get('published') or 0} of {t.get('total') or 6} Reels posted"
            if t.get("gate_status") == "UNSCORED":
                tt += " · UNSCORED (readings missing)"
        st = "red" if (t and (t.get("published") or 0) < (t.get("total") or 6) and (lh is None or lh > red_h)) else "yellow" if t and t.get("gate_status") == "UNSCORED" else "green"
        return R(st, f"{short(h)}: {what}{tt} · next: {prog.get('next') or '-'}", value=lh, oldest_h=lh,
                 threshold=f"red when its test still needs Reels and nothing posted for {red_h:.0f} h; yellow when the test cannot be scored",
                 evidence=f"last post {ago(lh)} ago · {note}")
    return R("yellow", f"{short(h)}: {a.get('stage_label') or stage} · next: {prog.get('next') or '-'}", evidence=note)


# ---------------- Autopilot ----------------
@check("autopilot_run")
def _ap_run(cx, c):
    al = cx.j("autoloop.json") or {}
    eff = cx.j("autopilot_effective.json") or {}
    pol = cx.j("autoloop_policy.json") or {}
    h = hours_since(parse(al.get("last_run")))
    live = al.get("mode") == "live" and bool(eff.get("rules_live"))
    if h is None:
        return R("red", "Autopilot state missing or no run recorded", evidence="autoloop.json last_run (file missing, unreadable or empty)")
    st = "red" if h > c["red_over_h"] else "yellow" if (h > c["yellow_over_h"] or not live) else "green"
    sg = pol.get("signed") or {}
    signed = day(sg.get("at") if isinstance(sg, dict) else sg)
    return R(st, f"{'LIVE' if live else 'OFF'} · last run {ago(h)} ago ({ict(parse(al.get('last_run')))}) · rules R1-R13 signed {signed or '?'}",
             value=h, oldest_h=h, threshold=f"red when the hourly run is over {c['red_over_h']} h late; yellow over {c['yellow_over_h']} h or when switched off",
             evidence=f"Signed limits: ${eff.get('daily_spend_usd')}/day, {eff.get('jobs_per_day')} jobs/day, PPV band ${(eff.get('ppv_band') or ['?', '?'])[0]}-${(eff.get('ppv_band') or ['?', '?'])[1]}, funnel tests: {eff.get('funnel_tests')}")


def open_questions(cx, c):
    ex = (cx.j("autoloop.json") or {}).get("exceptions") or {}
    chat = bcfg(cx).get("answered_in_chat") or {}
    out, answered = [], []
    for n, e in (ex.items() if isinstance(ex, dict) else enumerate(ex)):
        if e.get("status") not in c.get("open_states", ["open", "merged"]):
            continue
        num = str(e.get("n") or n)
        q = re.sub(r"camp_\d+", lambda m: tname(cx, test_by_id(cx, m.group(0)) or {"handle": "", "stage": "test"}) or "a test", str(e.get("question") or ""))
        item = {"n": num, "q": q, "age_h": hours_since(parse(e.get("since"))), "by": e.get("raised_by") or ""}
        (answered if num in chat else out).append({**item, "chat": chat.get(num)})
    return out, answered


@check("autopilot_questions")
def _ap_q(cx, c):
    if cx.j("autoloop.json") is None:
        return R("grey", "Autopilot state not read", evidence="autoloop.json missing or unreadable")
    out, answered = open_questions(cx, c)
    if not out and not answered:
        return R("green", "no open questions for you", threshold=f"red when one waits over {c['red_over_h']} h; yellow when any waits")
    worst = max((x["age_h"] or 0 for x in out), default=0)
    st = "red" if out and worst > c["red_over_h"] else "yellow" if out else "green"
    fb = [x for x in out if re.match(r"FB\d", x["q"])]
    other = [x for x in out if x not in fb]
    parts = []
    if fb:
        fbs = ", ".join(x["q"][:3] for x in fb)
        parts.append(f"Facebook trials {fbs} ({ago(max(x['age_h'] or 0 for x in fb))})")
    parts += [f"{x['q'][:70]} ({ago(x['age_h'])})" for x in other]
    face = (f"{len(out)} waiting on you: " + "; ".join(parts)) if out else "none waiting on you"
    if answered:
        face += f" · {len(answered)} answered in chat (not asked again)"
    return R(st, face, value=len(out), oldest_h=worst or None,
             threshold=f"red when one waits over {c['red_over_h']} h; yellow when any waits",
             evidence=" | ".join(f"Q{x['n']}: {x['q'][:110]}" for x in out) + (" | answered in chat: " + "; ".join(f"Q{x['n']}: {x['chat']}" for x in answered) if answered else ""))


@check("autopilot_alerts")
def _ap_alerts(cx, c):
    if cx.j("autoloop.json") is None:
        return R("grey", "Autopilot state not read", evidence="autoloop.json missing or unreadable")
    al = (cx.j("autoloop.json") or {}).get("alerts") or []
    if not al:
        return R("green", "no alerts", threshold="red on an error alert, yellow on a warning")

    def plain(a):
        d = re.sub(r"camp_\d+", lambda m: tname(cx, test_by_id(cx, m.group(0)) or {}) or "a test", str(a.get("detail") or ""))
        return f"{a.get('title')}" + (f": {d}" if d else "") + (f" ({a.get('owner')})" if a.get("owner") else "")
    st = "red" if any(a.get("level") in ("error", "critical", "stop") for a in al) else "yellow"
    return R(st, f"{len(al)} alert(s): " + "; ".join(plain(a) for a in al)[:200], value=len(al),
             threshold="red on an error or stop alert, yellow on a warning (R8 stops: no job 24 h while tests wait, 3 failed jobs, post 2 h late, read overdue, worker down)",
             evidence="autoloop.json alerts")


# ---------------- Positioning ----------------
@check("positioning")
def _positioning(cx, c):
    note, bad = _cache_note(cx)
    if bad:
        return bad
    pr = biz(cx).get("parent_review") or {}
    md = cx.j("market_desire.json") or {}
    pos = (md.get("pos_sets") or {})
    v = str(pr.get("verdict") or "").upper()
    st = "green" if v == "KEEP" else "red" if v in ("CHANGE", "REPLACE") else "yellow"
    if md.get("model_flag"):
        st = "yellow" if st == "green" else st
    pair = pr.get("pair") or {}
    pword = str((pr.get('position') or {}).get('status') or '')
    if pword.lower() not in ("validated", "proven", "locked", "confirmed"):   # L31: the rule says POS-01 is under test until Production's PVR test passes
        pword = "testing (Stage A passed; the Production profile-visit test at 2.5%+ decides)" if pword.lower() in ("working", "keep") else (pword or "testing")
    face = (f"{(pr.get('headline') or v)[:90]} · Position {pair.get('position')}: {pword} · "
            f"ICP: {str((pr.get('icp') or {}).get('status') or '?').replace('_', ' ')} · POS-02: {(pos.get('POS-02') or {}).get('state') or 'none'}")
    return R(st, face, threshold="green while hole.fm's parent review says KEEP; yellow on review or a model-check flag; red on change. Vincent decides; no bot edits ICP, Position or Brand Core.",
             evidence=f"{pr.get('why') or ''} · model check: {md.get('model_flag') or 'not raised'} · {note}")


@check("desire_bank")
def _desire(cx, c):
    if cx.j("market_desire.json") is None:
        return R("grey", "desire bank not read", evidence="market_desire.json missing or unreadable")
    bl = ((cx.j("market_desire.json") or {}).get("bank_list") or {}).get("approved") or {}
    ds = bl.get("desires") or []
    n = len(ds)
    st = "green" if bl.get("state") == "approved" and c["min"] <= n <= c["max"] else "yellow"
    try:   # L31: the bank is only as current as the competitor reads behind it
        import market_desire as MD
        cnt = MD.competitors()["counts"]
    except Exception:  # noqa: BLE001
        cnt = {}
    stale, cur = int(cnt.get("stale") or 0), int(cnt.get("read_current") or 0)
    if st in ("green", "yellow") and (stale + cur) and stale > cur:
        return R("grey", f"not measured: {stale} of {stale + cur} competitor reads are stale (their dossiers refreshed since); the {n} "
                 "approved desires stand, the evidence behind them needs re-reading", value=n, phase="stale_input",
                 threshold=f"grey while most competitor reads are stale; green when the approved bank holds {c['min']}-{c['max']} desires",
                 evidence=f"market_desire.competitors(): {cnt}; approved: " + "; ".join(d.get("label", "") for d in ds))
    return R(st, f"{n} market desires in Vincent's approved bank (fixed; changes need his approval)", value=n,
             threshold=f"green when the approved bank holds {c['min']}-{c['max']} desires",
             evidence="market_desire.json bank_list.approved: " + "; ".join(d.get("label", "") for d in ds))


@check("market_store")
def _market_store(cx, c):
    """poscards-1122 (Task 5): market_bot.due() fails closed when it cannot read state/market_desire.json and writes
    state/market_due_error.json; red while that note is under 1 h old (measured Nov 22: 40 false due items as admin before)."""
    e = cx.j("market_due_error.json")
    at = parse((e or {}).get("at"))
    age = hours_since(at) if at else None
    thr = "red while market_bot.due() could not read state/market_desire.json in the last hour (it then lists nothing)"
    if age is not None and age < 1:
        return R("red", "The Market bot cannot read its record (file rights): Coder", value=round(age, 2), threshold=thr,
                 evidence=f"market_due_error.json at {e.get('at')}: {str(e.get('why') or '')[:300]}")
    return R("green", "The Market bot reads its record", threshold=thr,
             evidence=f"market_due_error.json: last at {e.get('at')}" if e else "market_due_error.json: never written")


@check("codebook_gap")
def _codebook_gap(cx, c):
    """poscards-1122 (Task 8): share of v2 positioning cards that could not be placed (persona unclear, face / build can't tell,
    persona pending a new value), from state/positioning_values.json "shares" (written by positioning_values.tick via
    market_bot.due). Yellow at 25%, red at 40%, only with 20+ v2 cards."""
    sh = (cx.j("positioning_values.json") or {}).get("shares")
    thr = "with 20+ v2 cards: yellow when unclear, can't tell or pending reaches 25%, red at 40%"
    if not sh:
        return pending("no v2 card shares yet (positioning_values.tick has not run on v2 cards)")
    top, m = max(sh.get("unclear_pct", 0), sh.get("cant_tell_pct", 0), sh.get("pending_pct", 0)), sh.get("n", 0)
    k = round(top * m / 100)
    ev = (f"positioning_values.json shares at {sh.get('at')}: {m} v2 cards; unclear {sh.get('unclear_pct')}%, "
          f"can't tell {sh.get('cant_tell_pct')}%, pending {sh.get('pending_pct')}%")
    if m < 20:
        return R("grey", f"{m} v2 cards: the alarm starts at 20", value=top, threshold=thr, evidence=ev, phase="pending")
    lvl = sh.get("level") if sh.get("level") in ("green", "yellow", "red") else "grey"
    if lvl in ("yellow", "red"):
        return R(lvl, f"{k} of {m} cards could not be placed: the rulebook may be missing a value. Open the pending column.",
                 value=top, threshold=thr, evidence=ev)
    return R(lvl, f"{m} v2 cards; the codebook places them", value=top, threshold=thr, evidence=ev)


@check("clusters_in_play")
def _clusters(cx, c):
    note, bad = _cache_note(cx)
    if bad:
        return bad
    names = bcfg(cx).get("clusters") or {}
    rows = []
    for a in (biz(cx).get("portfolio") or {}).get("accounts") or []:
        for cl in a.get("production_cluster_ids") or []:
            rows.append((ccode(cx, cl), "Production", short(a.get("handle"))))
        if a.get("state") == "stage_a" and a.get("stage_a_cluster"):
            rows.append((a["stage_a_cluster"], "Stage A", short(a.get("handle"))))
    if not rows:
        return R("yellow", "no cluster in play", evidence=note)
    face = " · ".join(f"{cl} {(names.get(cl) or {}).get('name', '')} ({stg}, {acc})" for cl, stg, acc in rows)
    return R("green", face[:220], value=len(rows), threshold="green while at least one cluster is in Stage A or Production",
             evidence="portfolio accounts (Production cluster ids, Stage A cluster). Merged into others: C4, C7, C10. " + note)


# ---------------- Stage B, Production, Recheck ----------------
@check("stage_b")
def _stage_b(cx, c):
    note, bad = _cache_note(cx)
    if bad:
        return bad
    live = [t for t in biz(cx).get("tests") or [] if t.get("stage") == "stage_b"]
    if live:
        return R("green", "Stage B running: " + ", ".join(tname(cx, t) for t in live), evidence=note)
    if cx.j("autoloop.json") is None:
        return R("grey", "Autopilot state not read", evidence="autoloop.json missing or unreadable")
    done = (cx.j("autoloop.json") or {}).get("done") or {}
    starts = [(k.split(":")[0], parse(v)) for k, v in done.items() if ":PRODUCTION_STAGE_B" in k]
    if not starts:
        return R("grey", "no Stage A pass yet, so no Stage B", evidence=note)
    tid, at = min(starts, key=lambda x: x[1] or now())
    h = hours_since(at)
    t = test_by_id(cx, tid) or {}
    st = "red" if h and h > c["red_over_days"] * 24 else "yellow"
    return R(st, f"not started: {short(t.get('handle')) or 'an account'} passed Stage A {day(at.isoformat()) if at else ''} ({ago(h)} ago); no Stage B test yet",
             value=h, oldest_h=h, threshold=f"Stage B (3 new ideas x 2 versions; 2 strong ideas, US 30%, profile visits 2.5%) starts by itself after a pass (R6). Red after {c['red_over_days']} days without one.",
             evidence=f"autoloop done (Production + Stage B recorded) · {note}")


@check("production_posts")
def _prod_posts(cx, c):
    note, bad = _cache_note(cx)
    if bad:
        return bad
    accs = [a for a in (biz(cx).get("accounts_stage") or {}).get("accounts") or [] if a.get("stage") == "production" and not a.get("archived")]
    if not accs:
        return R("grey", "no account in Production yet", evidence=note)
    pids = {a["profile_id"] for a in accs}
    n7 = len(posts_since(cx, 168, pids))
    need = float(bcfg(cx).get("reels_per_day", 3)) * 7 * len(accs)
    pct = 100 * n7 / need if need else 0
    last = max((d for d in (last_post_for(cx, p) for p in pids) if d), default=None)
    st = "red" if pct < c["red_below_pct"] else "yellow" if pct < c["yellow_below_pct"] else "green"
    return R(st, f"{n7} of {need:.0f} Production Reels posted in 7 days · last {ago(hours_since(last))} ago ({ict(last) or 'never'})",
             value=pct, oldest_h=hours_since(last), threshold=f"target {bcfg(cx).get('reels_per_day', 3)} normal Reels a day per Production account; red under {c['red_below_pct']}%, yellow under {c['yellow_below_pct']}%",
             evidence=f"reel_posts.json published, accounts: {', '.join(short(a['handle']) for a in accs)} · {note}")


@check("recheck")
def _recheck(cx, c):
    note, bad = _cache_note(cx)
    if bad:
        return bad
    ph = biz(cx).get("production_health") or {}
    gs = ph.get("groups") or []
    if not gs:
        return R("grey", "no Production cluster to recheck", evidence=note)
    parts = [f"{short(g.get('handle'))} {ccode(cx, g.get('cluster'))}: {str(g.get('status_label') or g.get('status')).lower()}" + (f" ({g.get('why')})" if g.get("why") else "") for g in gs]
    sts = {g.get("status") for g in gs}
    st = "red" if sts & set(c["red_states"]) else "yellow" if sts & set(c["yellow_states"]) else "green"
    stable = [a for a in (biz(cx).get("portfolio") or {}).get("accounts") or [] if a.get("production_cluster_ids")]
    tail = " · stable " + ", ".join(f"{short(a['handle'])} {a.get('stable_days') or 0} of 7 days" for a in stable) if stable else ""
    return R(st, ("; ".join(parts) + tail)[:240], value=len(gs), threshold=f"red on {', '.join(c['red_states'])}; yellow on {', '.join(c['yellow_states'])} (two weak 9-Reel windows in a row = review)",
             evidence=f"Production Health summary {ph.get('summary')} · {note}")


@check("readings_missing")
def _readings(cx, c):
    note, bad = _cache_note(cx)
    if bad:
        return bad
    # lights2-1201: green every day Nov 18 - Dec 1, because no test ever carries the word UNSCORED (they read WAIT). Now: any live
    # test with a Reel past its 48 h read window that still misses a read, from the one reads-due list (core/sensors_watch.reads_due)
    rows, dh = due_reads(cx)
    if rows is None:
        return _due_unread(dh)
    miss: dict = {}
    for r in rows:
        if r.get("missing") and r.get("test_id"):
            miss.setdefault(r["test_id"], []).append(r)
    ts = [t for t in biz(cx).get("tests") or [] if t.get("gate_status") == "UNSCORED" and t.get("stage") not in ("archived",)
          and (t.get("published") or 0) > 0 and t.get("id") not in miss]   # nothing posted = nothing to read; the posting checks own that
    gs = [g for g in (biz(cx).get("production_health") or {}).get("groups") or [] if g.get("status") == "unscored"]
    thr = (f"red when a live test has missed a read for over {c['red_over_h']} h past its 48 h read window; yellow when any "
           "live test past its read window misses a read")
    if not miss and not ts and not gs:
        return R("green", f"every live test past its read window has its reads ({len(rows)} Reel(s) in the window)", threshold=thr,
                 evidence="state/sensors_watch.json pixel.due_reels (core/sensors_watch.reads_due)")
    pc = pc_seen(cx).get("owner-pc", ("", None))[1]

    def who(tid, rs):
        t = test_by_id(cx, tid)
        return tname(cx, t) if t else f"a test on @{str(rs[0].get('account') or '').lstrip('@')}"
    items = [f"{who(tid, rs)}: {len(rs)} Reel(s) without " + ", ".join(sorted({m for r in rs for m in r.get('missing') or []}))
             for tid, rs in sorted(miss.items(), key=lambda kv: -max(float(r.get('age_h') or 0) for r in kv[1]))] + \
            [f"{tname(cx, t)} ({t.get('published') or 0} of {t.get('total') or 6} posted)" for t in ts] + \
            [f"{short(g.get('handle'))} {ccode(cx, g.get('cluster'))} Production ({g.get('why')})" for g in gs]
    late = [max(0.0, float(r.get("age_h") or 0) - 48) for rs in miss.values() for r in rs]
    ages = [hours_since(parse(t.get("phase_at") or t.get("start"))) for t in ts]
    worst = max([a for a in late + ages if a is not None] or [0])
    st = "red" if worst > c["red_over_h"] or gs else "yellow"
    return R(st, f"{len(items)} can't be decided: " + "; ".join(items)[:240], value=len(items), queue=len(items), oldest_h=worst or None,
             threshold=thr,
             evidence=f"the one reads-due list (sensors_watch.json pixel.due_reels, {len(rows)} Reel(s) past 48 h). Cause: views come "
                      f"from Zernio, US share and profile visits from the phone or screenshots. Vincent's PC last seen {ago(pc)} ago. "
                      f"'Tests decided 0 of N' on the plan is this, not a missing decider: the Autopilot decides. {note}")


@check("holefm_bottleneck")
def _os_bn(cx, c):
    note, bad = _cache_note(cx)
    if bad:
        return bad
    bn = biz(cx).get("bottleneck") or {}
    if not bn:
        return R("green", "hole.fm reports no bottleneck", evidence=note)
    acts = (cx.j("autoloop.json") or {}).get("actions") or []
    done = (cx.j("autoloop.json") or {}).get("done") or {}
    steps, stale = [], 0
    for s in bn.get("steps") or []:
        m = re.match(r"(camp_\d+)", str(s))
        t = test_by_id(cx, m.group(1)) if m else None
        acted = m and (any(a.get("test_id") == m.group(1) for a in acts) or any(k.startswith(m.group(1) + ":") for k in done)
                       or (t and t.get("stage") == "production"))
        stale += 1 if acted else 0
        txt = re.sub(r"camp_\d+\s*·\s*@?[\w.]+:\s*", "", str(s))
        steps.append(f"{tname(cx, t) if t else '?'}: {txt}" + (" (already acted on)" if acted else ""))
    title = bn.get("title") or ""
    if steps and stale == len(steps):
        return R("yellow", f"looks stale: hole.fm still says '{title}', but the Autopilot already acted on all {stale}", value=stale,
                 threshold="yellow when hole.fm's own bottleneck note names tests the Autopilot already acted on",
                 evidence=" | ".join(steps) + f" · {note}")
    return R("yellow", f"hole.fm says: {title}", threshold="yellow while hole.fm names a bottleneck", evidence=" | ".join(steps) + f" · {note}")


# ---------------- Money and goal ----------------
@check("money_sources")
def _money_src(cx, c):
    m = {x.get("id"): x for x in banner(cx).get("money") or []}
    gb = ((cx.j("goals_board_cache.json") or {}).get("data") or {})
    month = now().astimezone(ICT).strftime("%Y-%m")
    cards = gb.get("cards") or []
    card = next((x for x in cards if month in str(x.get("month") or x.get("id") or "")), cards[0] if cards else {})
    kr = next((k for k in card.get("krs") or [] if str(k.get("label")) == "NET"), None)
    n30, nm = (m.get("net30") or {}).get("value"), (m.get("net") or {}).get("value")
    if n30 is None and nm is None:
        return R("grey", "NET not read yet", evidence="goals_banner_cache money")
    board = f"OKR board ${kr.get('actual') or 0:,.0f} of ${kr.get('target') or 0:,.0f}" if kr else "OKR board: no NET row"
    agree = kr is not None and nm is not None and abs(float(kr.get("actual") or 0) - float(nm)) < 1
    return R("green" if agree else "yellow", f"Stacked last 30 days ${n30 or 0:,.2f} (R7 reads this) · Stacked this month ${nm or 0:,.2f} · {board}",
             value=nm, threshold="yellow when the OKR board's month NET differs from Stacked's calendar month",
             evidence=f"Sources: Stacked earnings (goals banner money net30 / net), goals board KR. Telegram is reported gross, separately. {(m.get('net') or {}).get('note', '')}")


@check("official_goal")
def _official(cx, c):
    g = (cx.cfg.get("goal") or {})
    if g.get("official_named_by_vincent"):
        return R("green", f"official goal: {g.get('official_text')}", evidence="named by Vincent")
    cands = g.get("candidates") or []
    return R("yellow", "not named yet: " + " · ".join(cands)[:200], threshold="yellow until Vincent names the one official goal",
             evidence="Vincent names it; COS then aligns hole.fm settings, the Goals board, the OKRs and Self OS. " + (g.get("conflict_note") or ""))


@check("ppv_band")
def _ppv(cx, c):
    eff = cx.j("autopilot_effective.json") or {}
    b = eff.get("ppv_band")
    if not b:
        return R("grey", "PPV band not read", evidence="autopilot_effective.json")
    return R("green", f"PPV prices ${b[0]}-${b[1]} (R5); Growth sets prices inside it (R13)", threshold="signed band; changes only with Vincent's words",
             evidence="autopilot_effective.json ppv_band")


# ---------------- Systems: wake system ----------------
@check("wake_system")
def _wakes(cx, c):
    if cx.j("wake_items.json") is None:
        return R("grey", "wake list not read", evidence="wake_items.json missing or unreadable")
    it = L((cx.j("wake_items.json") or {}).get("items"))
    cfgw = cx.j("wake_config.json") or {}
    if cfgw.get("kill"):
        return R("red", "wake system switched off (kill)", evidence="wake_config.json kill")
    stuck = [x for x in it if x.get("state") == "woken" and (hours_since(parse(x.get("woken_at"))) or 0) > c["red_stuck_h"]]
    try:   # lights3-1202 C-LH24: a bot woken (delivered) with no answer in 45 min is silent; a bot whose wakes fail is not delivered
        import bot_beats as BB
        silent = [r for r in BB.beats(cx.j("wake_items.json"), (cx.j("push_config.json") or {}).get("stopped_bots") or {}).values()
                  if r["state"] in ("silent", "not delivered")]
    except Exception:  # noqa: BLE001  the heartbeat read never breaks the box
        silent = []
    held = [x for x in it if x.get("state") == "held"]
    ready = [x for x in it if x.get("state") == "ready"]
    oldest_ready = max((hours_since(parse(x.get("ready_since") or x.get("created_at"))) or 0 for x in ready), default=0)
    st = "red" if stuck or silent else "yellow" if (held or oldest_ready > c["yellow_ready_h"]) else "green"
    by = {}
    for x in stuck:
        by[x.get("bot")] = by.get(x.get("bot"), 0) + 1
    hr = {}
    for x in held:
        hr[x.get("held_reason") or "held"] = hr.get(x.get("held_reason") or "held", 0) + 1
    face = (f"{', '.join(r['label'] + ' ' + r['state'] for r in silent)} · " if silent else "") + \
           (f"{len(stuck)} woken but not answered over {c['red_stuck_h']} h ({', '.join(f'{b} {n}' for b, n in by.items())}) · " if stuck else "") + \
           (f"{len(held)} held ({'; '.join(f'{n}: {r[:50]}' for r, n in hr.items())}) · " if held else "") + f"{len(ready)} waiting to wake (oldest {ago(oldest_ready)})"
    return R(st, face, value=len(stuck) + len(silent), queue=0, oldest_h=oldest_ready or None,
             threshold=(f"red when a bot got a delivered wake and answered nothing in 45 min (core/bot_beats), or an item woken over "
                        f"{c['red_stuck_h']} h has no answer; yellow on held items or a wake waiting over {c['yellow_ready_h']} h"),
             evidence=f"wake_items.json; caps per bot per day {cfgw.get('caps')}")


def _bm_owner(bid: str) -> str:
    """org-1203: a check's owner comes from state/business_map.json only (the one owner list); "" when the map does not name it."""
    try:
        import business_map as _BMO
        return _BMO.owner_label("checks", bid, "")
    except Exception:  # noqa: BLE001
        return ""


def load_config():
    return json.loads(CONFIG.read_text(encoding="utf-8"))


# ---------- generic checks HoleBot can define through the MCP (state/system_tracker_config.json "custom_checks") ----------
SAFE_UNIT = re.compile(r"^[A-Za-z0-9@._-]{1,80}\.(service|timer|socket)$")
SAFE_FILE = re.compile(r"^[A-Za-z0-9._-]{1,80}\.(json|jsonl|log|txt)$")


def _getpath(o, path):
    for part in [p for p in str(path or "").split(".") if p]:
        if isinstance(o, list):
            o = o[int(part)] if part.lstrip("-").isdigit() and -len(o) <= int(part) < len(o) else None
        elif isinstance(o, dict):
            o = o.get(part)
        else:
            return None
    return o


def _limits(v, c, unit=""):
    """red/yellow by red_above / red_below / yellow_above / yellow_below."""
    rule = []
    for k, cmp_ in (("red_above", lambda a, b: a > b), ("red_below", lambda a, b: a < b)):
        if c.get(k) is not None:
            rule.append(f"red {k.split('_')[1]} {c[k]}{unit}")
            if cmp_(v, c[k]):
                return "red", "; ".join(rule)
    for k, cmp_ in (("yellow_above", lambda a, b: a > b), ("yellow_below", lambda a, b: a < b)):
        if c.get(k) is not None:
            rule.append(f"yellow {k.split('_')[1]} {c[k]}{unit}")
            if cmp_(v, c[k]):
                return "yellow", "; ".join(rule)
    return "green", "; ".join(rule)


def custom(cx, c):
    kind, p = c.get("kind"), c.get("params") or {}
    if kind == "ladder_step":
        return ladder_step(cx, c)
    if kind == "account_stage":
        return account_stage(cx, c)
    if kind == "service_up":
        u = p.get("unit", "")
        if not SAFE_UNIT.match(u):
            return R("grey", "bad unit name", evidence=u)
        st = cx.unit(u, "ActiveState").get("ActiveState", "unknown")
        return R("green" if st == "active" else "red", f"{u.rsplit('.', 1)[0]} {'up' if st == 'active' else st}",
                 threshold="red when not running", evidence=f"systemctl {u}")
    if kind == "timer_ran":
        u = p.get("unit", "")
        if not SAFE_UNIT.match(u):
            return R("grey", "bad unit name", evidence=u)
        h, act = cx.timer_last(u)
        m = None if h is None else h * 60
        st, rule = ("red", "never ran") if m is None else _limits(m, c, " min")
        return R(st, f"last ran {ago(h)} ago" if h is not None else "never ran", value=m, oldest_h=h, threshold=rule,
                 evidence=f"systemctl {u} ({act})")
    if kind == "file_fresh":
        f = p.get("file", "")
        if not SAFE_FILE.match(f):
            return R("grey", "bad file name", evidence=f)
        h = cx.mtime_h(f)
        st, rule = ("red", "file missing") if h is None else _limits(h, c, " h")
        return R(st, f"{f} updated {ago(h)} ago" if h is not None else f"{f} missing", value=h, oldest_h=h, threshold=rule,
                 evidence=f"state/{f} modified time")
    if kind in ("json_number", "json_age", "json_count"):
        f = p.get("file", "")
        if not SAFE_FILE.match(f) or not f.endswith(".json"):
            return R("grey", "bad file name", evidence=f)
        v = _getpath(cx.j(f), p.get("path"))
        if kind == "json_count":
            v = len(v) if isinstance(v, (list, dict)) else None
        if kind == "json_age":
            h = hours_since(parse(v))
            if h is None:
                return R("red", f"no time at {p.get('path')}", evidence=f"state/{f}")
            st, rule = _limits(h, c, " h")
            return R(st, f"{p.get('what') or p.get('path')}: {ago(h)} ago", value=h, oldest_h=h, threshold=rule,
                     evidence=f"state/{f} {p.get('path')}")
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            return R("grey", f"no number at {p.get('path')}", evidence=f"state/{f}")
        st, rule = _limits(v, c)
        q = int(v) if p.get("is_queue") else 0
        return R(st, f"{p.get('what') or p.get('path')}: {v:g}", value=v, queue=q, threshold=rule, evidence=f"state/{f} {p.get('path')}")
    if kind == "pc_online":
        pcs = pc_seen(cx)
        pid = p.get("pc_id", "")
        if pid not in pcs:
            return R("grey", f"no PC {pid}", evidence=f"known: {', '.join(pcs)}")
        lab, h = pcs[pid]
        m = None if h is None else h * 60
        st, rule = ("red", "never seen") if m is None else _limits(m, c, " min")
        return R(st, f"{lab.split(' (')[0]} last seen {ago(h)} ago", value=m, threshold=rule, evidence="bridge pcs.last_seen")
    return R("grey", f"unknown check kind {kind}", phase="error")


# ---------- L31 (2026-11-06, Vincent "the rest fix all"): a box whose input is stale is not measured ----------
# Max age (hours) of the PERIODIC state files a check reads; event logs and configs (reel_posts, wake_items, goals_plan,
# market_desire, carousel_posts, problems, work_planning, pixel_reader_ingest whose content age the checks read themselves) are not
# listed. A box config may override with "inputs_max_h": {"file": hours}. Only a green or yellow box turns grey (a red stays red),
# and the face says which input is stale.
INPUT_MAX_H = {
    "goals_banner_cache.json": 6, "goals_board_cache.json": 6, "funnel_period_cache.json": 12, "net_attribution.json": 6,
    "source_supply.json": 6, "ops_summary.json": 2, "system_tracker_ext.json": 2, "/var/lib/holefm-health/status.json": 1,
    "fb_feed.json": 72, "story_images.json": 48, "system_map.json": 12, "zernio_reel_reads.json": 12, "dash_cache.json": 2,
    "autoloop.json": 6, "autopilot_effective.json": 24, "/var/lib/holefm-backup/status.json": 30, "research_workspace.json": 72,
    "account_checks.json": 3, "supply_need.json": 3, "channel_results.json": 3, "funnel_chain.json": 3, "setup_watch.json": 3,
    "stacked_net.json": 6, "system_tracker_os.json": 3,
}


def stale_gate(cx, bc, r):
    if not isinstance(r, dict) or r.get("status") not in ("green", "yellow"):
        return r
    lim = {**INPUT_MAX_H, **(bc.get("inputs_max_h") or {})}
    old = []
    for f in sorted(getattr(cx, "seen", set()) or set()):
        m = lim.get(f)
        if not m:
            continue
        p = Path(f) if f.startswith("/") else STATE / f
        try:
            h = (time.time() - p.stat().st_mtime) / 3600
        except OSError:
            continue   # a missing file is the check's own finding
        if h > m:
            old.append((f, h, m))
    if not old:
        return r
    f, h, m = max(old, key=lambda x: x[1] / x[2])
    return {**r, "status": "grey", "status_raw": r["status"], "phase": "stale_input",
            "face": f"not measured: input stale ({Path(f).name} {ago(h)} old, max {ago(m)}) · last reading: {r.get('face')}"[:300],
            "evidence": (str(r.get("evidence") or "") + " · stale inputs: " +
                         ", ".join(f"{Path(a).name} {ago(b)} (max {ago(c)})" for a, b, c in old))[:900]}


def _cr(cx):
    return cx.j("channel_results.json") or {}


def channel_result(cx, bid, r):
    """L24: every channel with a quota shows its ONE result number next to its quota (core/channel_results.py)."""
    if bid not in ("stories", "facebook", "carousels") or not isinstance(r, dict):
        return r
    d = _cr(cx).get(bid) or {}
    if not d:
        return r
    if bid == "stories":
        extra = (f"result: {d['result']} link taps per Story (7 d)" if d.get("result") is not None
                 else f"result not measured ({d.get('not_measured_why') or 'no data'})")
    elif bid == "facebook":
        extra = (f"result: ${d['result']:,.2f} tracked-link NET this week (last week ${d.get('result_last_week') or 0:,.2f})"
                 if d.get("result") is not None else f"result not measured ({d.get('not_measured_why') or 'no data'})")
    else:
        lanes = d.get("lanes") or {}
        extra = ("result: " + ", ".join(f"{k} {v['verdict']} ({v['posts_read']} of 9 read)" for k, v in sorted(lanes.items()))
                 if lanes else f"result not measured ({d.get('not_measured_why') or 'no data'})")
    return {**r, "face": f"{r.get('face')} · {extra}"[:300], "evidence": f"{r.get('evidence') or ''} · {d.get('rule') or ''}"[:900]}


@check("account_checks")
def _account_checks(cx, c):
    """L18: running Tests on an account with no clean check in 72 h are INVALID (core/account_checks.py, hourly)."""
    d = cx.j("account_checks.json")
    if not d:
        return R("grey", "account checks not run yet", evidence="state/account_checks.json (core/account_checks.py via ops_watch)")
    t = d.get("tests") or {}
    bad = {k: v for k, v in t.items() if v.get("validity") == "INVALID"}
    warn = {k: v for k, v in t.items() if v.get("validity") == "WARN"}
    acc = d.get("accounts") or {}
    old_phone = [a["handle"] for a in acc.values() if a.get("state") in ("server_only", "stale", "never") and a.get("zernio_connected")]
    if bad:
        face = f"{len(bad)} running Test(s) INVALID: " + "; ".join(f"{v['name'][:40]} ({'; '.join(v['why'])[:90]})" for v in bad.values())
        st = "red"
    elif warn:
        face = f"{len(warn)} running Test(s) on WARN: " + "; ".join(f"{v['name'][:40]} ({'; '.join(v['why'])[:90]})" for v in warn.values())
        st = "yellow"
    else:
        face, st = f"{len(t)} running Test(s), every account checked within {d.get('max_check_h', 72)} h", "green"
    return R(st, face[:300], value=len(bad), threshold="red when a running Test's account has no clean check in 72 h or reads restricted; "
             "yellow on a reach-collapse / status-flag signal or when only the server read is fresh",
             evidence=f"{d.get('rule')} Accounts: " + ", ".join(f"{a['handle']} {a['state']} ({a.get('check_h')} h)" for a in acc.values()) +
             (f". Phone Account Status reads old for: {', '.join(old_phone)}" if old_phone else ""))


@check("funnel_math")
def _funnel_math(cx, c):
    """L32: the step pass marks must multiply to 400 new subscribers per 1M views (core/funnel_chain.py, hourly)."""
    d = cx.j("funnel_chain.json")
    if not d:
        return R("grey", "funnel chain not computed yet", evidence="state/funnel_chain.json (core/funnel_chain.py via ops_watch)")
    subs = d.get("subscribers_per_1m")
    st = "green" if d.get("multiplies") else "red"
    face = (f"marks multiply to {subs:g} subscribers per 1M views at {d.get('plan_reach_pct'):g}% reach (target {d.get('target_per_1m')}); "
            f"at 45% reach the same marks give {d.get('subscribers_at_45pct_reach')}") if subs is not None else "a step has no mark"
    return R(st, face[:300], value=subs, threshold=f"red when the step marks no longer multiply to {d.get('target_per_1m')} per 1M views",
             evidence=" → ".join(f"{r['step']} {r['count']:,.0f}" if r.get("count") is not None else f"{r['step']} ?" for r in d.get("rows") or [])
             + f". Guardrail: {d.get('guardrail')}.")


# ---- fork B (2026-11-06, Vincent "5. Yes", "6. Ok", "7. ... account status through the Pixel"): core/sensors_watch.py every 15 min
@check("outside_services")
def _outside_services(cx, c):
    """Outside services (Zernio, Stacked, Higgsfield, WaveSpeed, HoleAI, wake bridge, bots' sign-in): status, fallback, who acts."""
    d = cx.j("sensors_watch.json")
    sv = ((d or {}).get("services") or {}).get("state") or {}
    if not sv:
        return R("grey", "outside services not checked yet", evidence="state/sensors_watch.json (core/sensors_watch.py)")
    # lights2-1201: the list is only as good as its last check (every 15 min); off on purpose is "off by owner", never "up";
    # a service that cannot be read is "not known", never "up"; a payment pause is named as one
    chk_h = hours_since(parse((d or {}).get("at")))
    nm = lambda k, v: v.get("name") or k   # noqa: E731
    down = {k: v for k, v in sv.items() if v.get("status") == "down"}
    warn = {k: v for k, v in sv.items() if v.get("status") == "warn"}
    unk = {k: v for k, v in sv.items() if v.get("status") == "unknown"}
    off = {k: v for k, v in sv.items() if v.get("status") == "off"}
    up = [k for k, v in sv.items() if v.get("status") == "ok"]
    long = {k: v for k, v in down.items() if (v.get("down_min") or 0) >= 30}
    parts = []
    if down:
        parts.append("down: " + "; ".join(f"{nm(k, v)} {v['down_min']} min" + (" (payment)" if v.get("payment") else "") + f" ({v['detail']})"
                                          for k, v in down.items()))
    if warn:
        parts.append("watch: " + "; ".join(f"{nm(k, v)} ({v['detail']})" for k, v in warn.items()))
    if unk:
        parts.append("not known: " + "; ".join(f"{nm(k, v)} ({v['detail']})" for k, v in unk.items()))
    if not (down or warn or unk):
        parts.append(f"all {len(up)} outside services in use are up")
    if off:
        parts.append("off by owner: " + ", ".join(nm(k, v) for k, v in off.items()))
    if chk_h is None or chk_h > 1:
        return R("grey", f"not measured: outside services last checked {ago(chk_h)} ago · last reading: " + " · ".join(parts)[:200],
                 value=len(down), phase="stale_input", threshold="checked every 15 min; older than 1 h is not shown as a colour",
                 evidence="state/sensors_watch.json at (core/sensors_watch.py)")
    st = "red" if long else "yellow" if down or warn or unk else "green"
    return R(st, " · ".join(parts)[:300], value=len(down),
             threshold="red when a service is down 30+ min (the Coder is woken; a payment pause goes to Vincent); yellow when one is "
                       "degraded or cannot be read; off by owner is shown, not coloured",
             evidence="register: state/outside_services.json (what each affects, its fallback, who acts). Account status for IG and FB "
                      "comes from the Pixel, not this box.")


@check("pixel_fallback")
def _pixel_fallback(cx, c):
    """Pixel silent 6 h+: Elle's screenshots stand in (Rosie item); due Tests wait instead of reading blind."""
    d = cx.j("sensors_watch.json")
    px = (d or {}).get("pixel") or {}
    if "silent" not in px:
        return R("grey", "Pixel fallback not checked yet", evidence="state/sensors_watch.json (core/sensors_watch.py)")
    pend = px.get("pending_tests") or []
    if not px.get("silent"):
        return R("green", f"Pixel reading (last read {px.get('gap_h')} h ago); no Test waits", value=0)
    face = (f"Pixel silent {px.get('gap_h')} h: {len(pend)} Test(s) wait for reads ({', '.join(pend) or 'none due'}); "
            f"Elle asked for screenshots of {len(px.get('due_reels') or [])} Reel(s) + {len(px.get('status_accounts') or [])} account statuses")
    return R("yellow" if (px.get("gap_h") or 0) < 48 else "red", face[:300], value=len(pend),
             threshold="yellow while the Pixel is silent 6 h+ and Elle's screenshots stand in; red after 48 h",
             evidence=f"{px.get('profile_visits_note')}. List for Elle: holefm-sync/state/pixel_fallback_request.md; pending: state/reads_pending.json")


@check("diminishing_returns")
def _diminishing_returns(cx, c):
    """Per Production cluster: marginal traced NET of the extra Reels vs their job cost; 2 weeks under = scaling holds."""
    d = cx.j("sensors_watch.json")
    rt = (d or {}).get("returns") or {}
    cl = rt.get("clusters") or {}
    if not cl:
        return R("grey", "returns not computed yet", evidence="state/sensors_watch.json (core/sensors_watch.py)")
    holds = rt.get("holds") or []
    prod = {k: v for k, v in cl.items() if v.get("status") != "not_production"}
    if holds:
        return R("yellow", f"scaling on hold for {', '.join(holds)}: extra Reels return under their ${rt.get('job_usd')} job cost", value=len(holds),
                 threshold="a cluster holds after 2 weeks of extra Reels returning under their job cost", evidence="state/scale_holds.json")
    measured = [k for k, v in prod.items() if v.get("status") == "pays"]
    st = "green" if measured else "grey"
    face = (f"{', '.join(measured)} still pay per extra Reel" if measured else
            "not measurable yet: " + "; ".join(f"{k} {v.get('status').replace('_', ' ')}" for k, v in prod.items()))
    return R(st, face[:300], value=len(holds), threshold="yellow when a Production cluster's extra Reels stop paying for 2 weeks",
             evidence=f"job cost ${rt.get('job_usd')} ({rt.get('job_src')}); weeks {', '.join(rt.get('weeks') or [])}")


@check("instagram_buyers")
def _instagram_buyers(cx, c):
    """Paying fans credited mostly to an Instagram account's bridge-card Stacked link (the core bet: Instagram views -> money)."""
    d = cx.j("sensors_watch.json")
    fn = (d or {}).get("funnel") or {}
    if "instagram_buyers" not in fn:
        return R("grey", "Instagram buyers not counted yet", evidence="state/sensors_watch.json (core/sensors_watch.py)")
    n = fn.get("instagram_buyers") or 0
    part = fn.get("partial") or []
    face = (f"{n} Instagram buyer(s)" if n else "0 Instagram buyers yet") + (
        f"; partial Instagram credit on {len(part)} fan(s) (${sum(p.get('ig_net') or 0 for p in part):.2f})" if part else "")
    return R("green" if n else "yellow", face[:300], value=n,
             threshold="yellow until the first paying fan comes mostly through an Instagram account's link (Growth + COS are told the path)",
             evidence=fn.get("rule") or "")


# empire-hud-1117 Task 6: the Stacked webhook (core/stacked_webhook.py) is shown on the sale_feed box; the poll stays the reconciler
WEBHOOK_SECRET = Path("/root/stacked-webhook.secret")
WEBHOOK_HEALTH = STATE / "stacked_webhook_health.json"


def _webhook_line():
    try:
        if not (WEBHOOK_SECRET.exists() and WEBHOOK_SECRET.read_text().strip()):
            return "webhook: not set up"
    except OSError:
        return "webhook: not set up"
    try:
        le = parse(json.loads(WEBHOOK_HEALTH.read_text(encoding="utf-8")).get("last_event_at"))
    except (OSError, ValueError, AttributeError):
        le = None
    return f"webhook: last event {(now() - le).total_seconds() / 60:.0f}m ago" if le else "webhook: set up, no event yet"


@check("sale_feed")
def _sale_feed(cx, c):
    # empire-hud-1117: the Self HUD pops real Stacked sales from state/sale_feed.jsonl (core/sale_feed.py, reels-sale-feed.timer,
    # every 5 min). read_at = the last GOOD read (kept while Stacked is down), so its age is the box.
    h = cx.j("sale_feed_health.json") or {}
    ra = parse(h.get("read_at"))
    if not ra:
        return R("grey", "the sale feed has not read Stacked yet; " + _webhook_line(), evidence="state/sale_feed_health.json has no read_at "
                 f"(last error: {h.get('error') or 'none'})")
    age = (now() - ra).total_seconds() / 60
    st = "red" if age > c["red_over_min"] else "yellow" if age > c["yellow_over_min"] else "green"
    face = f"Stacked sales read {age:.0f} min ago; {_webhook_line()}" + (f"; last error: {h.get('error')}" if st != "green" and h.get("error") else "")
    return R(st, face[:300], value=round(age, 1), threshold=f"yellow over {c['yellow_over_min']} min, red over {c['red_over_min']} min",
             evidence=(f"sale_feed_health.json: {h.get('listed')} succeeded sales since {h.get('window_from')}, {h.get('rows')} rows logged, "
                       f"capped {h.get('capped')}, ledger error {h.get('ledger_error')}; failed at {h.get('failed_at') or 'never'}")[:900])


# ---- lights2-1202 C-LH16 (audit part I: "One burner does all scraping and profile capture: a single point of failure")
BURNERS_MIN = 2           # Vincent Nov 25: "apify plus 3 burner for profile grid"; the finish list item: red under 2 usable
BURNERS_LIST_MAX_H = 24   # GUESS: the pool re-lists AdsPower at most every 5 min while a scraper runs; a day-old list is not measured


@check("burners")
def _burners(cx, c):
    """Read only: state/burner_pool.json (core/burner_pool: profiles listed from AdsPower, status per burner). Ready = not cooling
    down and not blocked for a sign-in (burner_pool._usable). Red under BURNERS_MIN ready, whatever the list's age (a red stays red)."""
    d = cx.j("burner_pool.json")
    if not isinstance(d, dict) or not d.get("profiles"):
        return R("red", f"no burner on record (need {BURNERS_MIN})", value=0,
                 threshold=f"red under {BURNERS_MIN} burners that can work", evidence="state/burner_pool.json (core/burner_pool)")
    import burner_pool as BP
    t = time.time()
    st = d.get("status") or {}
    rows = []
    for pr in d["profiles"]:
        s_ = st.get(pr.get("id")) or {}
        rows.append((pr.get("name") or "burner", "ready" if BP._usable(s_, t) else
                     "cooling down" if float(s_.get("cooldown_until") or 0) > t else "needs sign-in"))
    ready = sum(1 for _n, w in rows if w == "ready")
    age = (t - float(d.get("listed_at") or 0)) / 3600 if d.get("listed_at") else None
    face = f"{ready} of {len(rows)} burner(s) can work (need {BURNERS_MIN})" + "".join(f"; {n}: {w}" for n, w in rows if w != "ready")
    thr = f"red under {BURNERS_MIN} burners that can work; the AdsPower list older than {BURNERS_LIST_MAX_H} h is not measured"
    ev = "state/burner_pool.json profiles + status (core/burner_pool); listed " + ago(age)
    if ready < BURNERS_MIN:
        return R("red", face + ". Vincent: add and sign in burners in AdsPower (name holds \"burner\")", value=ready, threshold=thr, evidence=ev)
    if age is None or age > BURNERS_LIST_MAX_H:
        return R("grey", f"not measured: the burner list is {ago(age)} old · last reading: {face}", value=ready, threshold=thr,
                 evidence=ev, phase="stale_input")
    return R("green", face, value=ready, threshold=thr, evidence=ev)


# ---- lights2-1202 C-LH03 (Vincent Nov 30 "did u include the feedback loop into the system"; audit Dec 2: at least 10 of 26 green
# lights read a process or overstate). One light per audit part: the part's ONE output number with its freshness. A part whose box
# reads a process (a queue, a timer, a record that exists) or overstates is not mapped: it is grey "no output number" until its reader
# is built, never green. Mapped parts inherit their box's colour, which is grey when its inputs are stale (L31 stale_gate).
PARTS = [
    ("1", "Sourcing", "upstream"), ("2", "Label reader", "labels_health"), ("3", "US fit of sources", "source_judging"),
    ("4", "Vertical sort", None), ("5", "Stage A pick", "stagea_ready"), ("6", "Reel making", "@render"),
    ("7", "Captions and 1080p", None), ("8", "Check before posting", None), ("9", "Posting", "ig_posting"),
    ("10", "Reading results", "results_feed"), ("11", "Test verdicts", "readings_missing"), ("12", "PMF ladder", "lad_2"),
    ("13", "Profile and link", None), ("14", "Chatbot", None), ("15", "Money tracing", "traced_sales"),   # lights3-1202 C-LH46
    ("A", "Market map", None), ("B", "Carousels and Stories", "carousels"), ("C", "Analyst judgments", "analyst_reads"),
    ("D", "Lights and control", "@measured"), ("E", "Wake loop", "wake_system"), ("F", "Market bot", None),
    ("G", "Connector", "holefm_tools"), ("H", "Phone posting", "pixel_phone"), ("I", "Burner pool", "burners"),
    ("J", "Bonus poster and posting switch", "facebook"), ("K", "Look reader", None), ("L", "Persona reads and profile setup", None),
    ("M", "Face and body lock", None), ("N", "Telegram selling", None),
]
NO_NUMBER = {   # why a part has no light yet (what its box reads instead), from the Dec 2 audit and the boxes on Dec 2
    "4": "no box counts Reels sorted into verticals", "7": "the captions box reads a queue, not Reels finished at 1080p",
    "8": "the pre-publish box reads a queue, not checks passed", "13": "the funnel box shows green while link taps are too few to judge",
    "14": "the chatbot box reads replies waiting and a switch, not sales from chats", "A": "no box reads the market map's freshness",
    "F": "the Market bot box reads that its record exists", "K": "no box reads the look reader", "L": "no box reads persona reads",
    "M": "no face-check light (guard cards fire only on a fault)", "N": "no box reads Telegram sales"}
RENDER_RED_H, RENDER_YELLOW_H = 48, 24   # GUESS: the factory makes Reels daily when it runs


def _render_light(last_epoch) -> dict:
    h = None if last_epoch is None else max(0.0, (time.time() - float(last_epoch)) / 3600)
    if h is None:
        return {"status": "grey", "number": None, "unit": "h since the last Reel video rendered", "face": "no Reel video render on record"}
    st = "red" if h > RENDER_RED_H else "yellow" if h > RENDER_YELLOW_H else "green"
    return {"status": st, "number": round(h, 1), "unit": "h since the last Reel video rendered", "face": f"last Reel video rendered {ago(h)} ago",
            "at": datetime.fromtimestamp(float(last_epoch), timezone.utc).isoformat()}


def station_lights(boxes: dict, now=None) -> dict:
    """org-1203: one light per business-map station from its result number against its band (core/owner_numbers.py): this run's
    boxes for check numbers, the scorecard / Morning Report rows for the rest. Missing = grey "not measured"; older than the
    number's max age = grey, never green."""
    import owner_numbers as _ON
    now = now or datetime.now(timezone.utc)
    src = _ON.sources()
    src["check"] = {"at": now.isoformat(), "rows": boxes or {}}
    return _ON.build(now, src=src)


def part_lights(boxes: dict, render_last=None) -> list:
    """Pure over the boxes. [{part, name, status, number, face, at, checked, source}] for the 29 audit parts. A mapped box that is
    missing or grey = grey; a green or yellow box with no number = grey (a red stays red); an unmapped part = grey with why. Part D
    (Lights and control) is the count of the other parts that have a light with a number: green only when all of them do."""
    out = []
    for pid, name, src in PARTS:
        row = {"part": pid, "name": name, "source": src}
        if src is None:
            out.append({**row, "status": "grey", "number": None, "face": "no output number yet: " + NO_NUMBER.get(pid, "no reader")})
            continue
        if src == "@render":
            out.append({**row, **_render_light(render_last), "source": "Higgsfield ledger mirror (video attached)"})
            continue
        if src == "@measured":
            out.append(row)   # filled in below, once every other part is known
            continue
        b = (boxes or {}).get(src)
        if not isinstance(b, dict):
            out.append({**row, "status": "grey", "number": None, "face": f"its box ({src}) did not run"})
            continue
        num = b.get("value")
        st = b.get("status") or "grey"
        if st in ("green", "yellow") and (num is None or isinstance(num, bool)):
            st = "grey"   # never green (or yellow) without its number; a red stays red
        out.append({**row, "status": st, "number": num, "face": str(b.get("face") or "")[:200], "at": b.get("since"),
                    "checked": b.get("checked_ict"), "phase": b.get("phase")})
    others = [r for r in out if r["source"] != "@measured"]
    n = sum(1 for r in others if r["status"] != "grey")
    for r in out:
        if r["source"] == "@measured":
            r.update(status="green" if n == len(others) else "yellow" if 2 * n >= len(others) else "red", number=n,
                     face=f"{n} of {len(others)} other parts have a light with a number", source="these part lights")
    return out


# ---- lights2-1202 C-LH05 (decision A35): the tracker's bottleneck is the doctor's one field (state/doctor.json "bottleneck");
# the old pick (the red box with the biggest queue: "Waiting on Vincent") stays as bottleneck_queue
def doctor_bottleneck(doc, old=None) -> dict:
    """Pure. The doctor's field in the shape the tracker page reads (label, face, owner, since_ict); no step named = says why."""
    b = (doc or {}).get("bottleneck") if isinstance(doc, dict) else None
    if not isinstance(b, dict):
        return {"label": "Not named yet", "face": "the doctor has not written its bottleneck field", "owner": "-", "source": "doctor",
                "node": None, "path": []}
    if not b.get("step"):
        return {"label": "Not named yet", "face": str(b.get("why") or "no step named"), "owner": "-", "source": "doctor", "node": None,
                "path": []}
    return {"label": str(b.get("title") or b.get("step")), "face": str(b.get("text") or ""), "owner": str(b.get("owner") or "-"),
            "since": b.get("at"), "since_ict": ict(parse(b.get("at"))), "step": b.get("step"), "model": b.get("model"),
            "source": "doctor", "node": None, "path": []}


def _doctor_doc():
    try:
        return json.loads((STATE / "doctor.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def all_checks(cfg):
    out = dict(cfg["boxes"])
    for k, v in (cfg.get("custom_checks") or {}).items():
        out.setdefault(k, {**v, "custom": True})
    return out


def run_checks(cfg):
    cx = Ctx()
    cx.cfg = cfg
    out = {}
    for bid, bc in all_checks(cfg).items():
        fn = CHECKS.get(bid)
        cx.seen = set()
        try:
            r = custom(cx, bc) if bc.get("custom") else fn(cx, bc) if fn else pending("no check written yet")
            r = channel_result(cx, bid, r)
        except Exception as e:  # a broken check is visible, never silent
            r = R("grey", "check failed", evidence=f"{type(e).__name__}: {str(e)[:200]}", phase="error")
        out[bid] = stale_gate(cx, bc, r)
    return out


def build(cfg, results):
    t = now()
    try:
        hist = json.loads(HIST.read_text(encoding="utf-8"))
    except Exception:
        hist = {}
    since = hist.setdefault("since", {})
    days = hist.setdefault("days", {})
    today = t.astimezone(ICT).strftime("%Y-%m-%d")
    first = hist.setdefault("first_run", t.isoformat())
    keep = cfg.get("history_days", 14)
    boxes = {}
    allc = all_checks(cfg)
    for bid, r in results.items():
        bc = allc[bid]
        prev = since.get(bid) or {}
        if prev.get("status") != r["status"]:
            since[bid] = prev = {"status": r["status"], "at": t.isoformat()}
        d = days.setdefault(bid, {})
        if RANK.get(r["status"], 0) >= RANK.get(d.get(today), -1):
            d[today] = r["status"]
        for k in sorted(d)[:-keep]:
            d.pop(k, None)
        boxes[bid] = {**r, "id": bid, "label": bc["label"], "owner": _bm_owner(bid), "measure": bc.get("measure", ""),
                      "runbook": bc.get("runbook", ""), "since": prev["at"],
                      "since_ict": (("before " if prev["at"] == first else "") + ict(parse(prev["at"]))), "checked_ict": ict(t),
                      "history": [{"d": k, "s": d[k]} for k in sorted(d)]}
    import tracker_canvas as TC
    snap = {"generated_at": t.isoformat(), "generated_ict": ict(t), "boxes": boxes,
            "about": "System Tracker: live output checks every 5 min, zero model calls. Thresholds: state/system_tracker_config.json; "
                     "chart: state/system_tracker_canvas.json (HoleBot edits it through the tracker_* MCP tools)."}
    snap.update(TC.derive(boxes))
    snap["bottleneck_queue"], snap["bottleneck"] = snap.get("bottleneck"), doctor_bottleneck(_doctor_doc())   # lights2-1202 C-LH05
    try:   # lights2-1202 C-LH03: one light per audit part (never breaks the tracker)
        snap["part_lights"] = part_lights(boxes, _last_render())
    except Exception as e:  # noqa: BLE001
        snap["part_lights"] = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
    snap["stale_inputs"] = sorted(b for b, x in boxes.items() if x.get("phase") == "stale_input")   # L31
    try:   # org-1203: the station lights (Supervisor), each from its owner's result number (never breaks the tracker)
        snap["station_lights"] = station_lights(boxes, t)
    except Exception as e:  # noqa: BLE001
        snap["station_lights"] = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
    try:  # causes over symptoms (Vincent, Nov 6: "22 reds are really about 5 causes"); never breaks the tracker
        import tracker_causes as TCa
        snap["causes"] = TCa.compute(boxes, {"nodes": snap.get("nodes") or [], "edges": (snap.get("canvas") or {}).get("edges") or []}, allc)
    except Exception as e:  # noqa: BLE001
        snap["causes"] = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
    try:  # phase 2: cards, escalation, wakes (LIVE since Nov 5 on Vincent's words: a cause wakes its owner); never breaks the tracker
        import tracker_actions as TA
        snap["actions"] = TA.run(boxes, snap.get("nodes"), cfg, now=t, causes=snap.get("causes"))
    except Exception as e:  # noqa: BLE001
        snap["actions"] = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
    hist["updated"] = t.isoformat()
    return snap, hist


def write_atomic(path, obj):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def snapshot():
    """For the dashboard: the last snapshot, marked stale if the timer stopped (> 15 min)."""
    o = json.loads(SNAP.read_text(encoding="utf-8"))
    import tracker_canvas as TC
    o.update(TC.derive(o.get("boxes") or {}))
    o["bottleneck_queue"], o["bottleneck"] = o.get("bottleneck"), doctor_bottleneck(_doctor_doc())   # lights2-1202 C-LH05
    g = parse(o.get("generated_at"))
    o["stale"] = bool(g and (now() - g).total_seconds() > 900)
    return o


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "os-cache":   # L31: the background rebuild (see _spawn_os_rebuild)
        _build_os_cache()
        return
    cfg = load_config()
    results = run_checks(cfg)
    snap, hist = build(cfg, results)
    if cmd == "run":
        write_atomic(SNAP, snap)
        write_atomic(HIST, hist)
    rows = sorted(snap["boxes"].values(), key=lambda b: -RANK[b["status"]])
    print(json.dumps(snap["counts"]), "bottleneck:", (snap["bottleneck"] or {}).get("label"), "| off the chart:", snap.get("off_canvas"))
    for b in rows:
        print(f'{b["status"]:6} {b["id"]:17} {b["face"]}' + (f'   [{b["evidence"][:90]}]' if cmd == "show" else ""))


if __name__ == "__main__":
    main(sys.argv)
