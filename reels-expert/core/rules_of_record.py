"""Rules of record (leaks L02 + L06; Vincent 2026-11-06: "let handle 2345", "fix all").

ONE versioned rule table in hole.fm. Every bot and doc reads it: state/rules_of_record.json is rendered to
state/rules_of_record.md, staged for HoleBot by holefm-sync-stage.sh (Shared/holefm-sync/state/), and HoleBot's
Shared/rules-of-record.md points there.

Antifragile parts (every 10 min, reels-rules.timer):
  release window  a rule change waits in `pending` and applies on the next Monday 06:00 ICT; it only binds Tests that start
                  after it. A hotfix (something broken) applies at once and needs owner words.
  test stamps     every Test is stamped with the table version it started under (state/test_rule_stamps.json).
  change watch    rule-bearing code/config files are hashed; any change is logged to state/rule_changes.jsonl with
                  in_window true/false. Open Tests that see a change are listed with it, so their read is never trusted blind.
  drift check     rules that name a code constant are compared with the live code; a mismatch is a card for the COS.
CLI: python -m core.rules_of_record [run|show|propose RULE_ID --text "..." [--value V] --words "owner words" --reason "..." [--hotfix]
     |rebaseline --words "..."]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = ROOT / "state"
TABLE = STATE / "rules_of_record.json"
MD = STATE / "rules_of_record.md"
STAMPS = STATE / "test_rule_stamps.json"
CHANGES = STATE / "rule_changes.jsonl"
ICT = ZoneInfo("Asia/Bangkok")
WINDOW = {"weekday": 0, "hour": 6, "hours_open": 3}   # Monday 06:00-09:00 ICT
WORDS = 'Vincent 2026-11-06 (PC Claude chat): "let handle 2345", "fix all"'

WATCH = ["core/reel_post.py", "core/source_supply.py", "core/next_test.py", "core/autoloop.py", "core/iterative_ofm.py",
         "core/production_timeline.py", "core/autopost.py", "core/capacity_check.py", "core/test_design.py",
         "state/test_design.json", "state/production_sources.json", "state/autopost_config.json", "state/goals_plan.json"]

V = "Vincent"
SEED_RULES = [
    # area, id, text, value, source, code-check
    ("Content", "R-MIX", "70% direct copy of a source Reel + our USR package; 30% remix of our own winners. No original Reels.", None, f"{V} Nov 6", None),
    ("Content", "R-USR", "USR package = outfit, background/setting, presentation only. Story, words, language, music and CTA come from the source Reel.", None, f"{V}", None),
    ("Content", "R-CAPTION", "Captions = subtitles of the Reel's own spoken words, burned in on the VPS subtitle tool, clean style. Post text = the source Reel's caption. Never write our own captions.", None, f"{V} Nov 6", None),
    ("Quality bars", "R-FRAME-BAR", "First frame: frame score 75+ and US fit 75+ before any paid render. Neutral face (no smile, no open mouth); one candidate, 3 only after a fail.", 75, f"{V}", None),
    ("Quality bars", "R-POST-GATE", "Finished Reel: Analyst pre-publish US fit 70+ (server post gate).", 70, f"{V} Nov 6", ("core/reel_post.py", r"^US_FIT_BAR\s*=\s*(\d+)")),
    ("Quality bars", "R-SOURCE-US", "Source Reels: US 75+ and cluster fit 60+.", 75, f"{V}", None),
    ("Quality bars", "R-SOURCE-C5", "Talking-head sources (vertical C5) have no bar of their own: every vertical passes on English or no speech (R-SOURCE-US); an old read without the language part keeps US 60+.", 60, f"{V} Dec 9 2026", None),
    ("Volume and caps", "R-JOBS", "Bridge jobs: 50 a day (Autopilot mode setting). Wake caps (how often a bot is woken, e.g. Producer 8 wakes a day) are a different thing and never limit jobs.", 50, f"{V} Nov 5", None),
    ("Volume and caps", "R-SPEND", "Spend caps: $50 a day, $200 a month, $30 a job. Job budgets change only through the COS.", None, f"{V}", None),
    ("Volume and caps", "R-PACE", "Production pace per account: C2 2 Reels a day + C5 2 a day (4), released Mon + Thu 07:00 ICT. Weekly volume = 14 per Production cluster.", 4, f"{V}", ("core/capacity_check.py", r"^PACE_PER_ACCOUNT_DAY\s*=\s*(\d+)")),
    ("Pipeline gates", "R-QUAL", "Qualification: 6 Reels (3 ideas x 2), 100+ views each, reach-weighted US share 30%+, read 48 h after the last Reel. One V2, then replace the account.", None, f"{V}", None),
    ("Pipeline gates", "R-STAGEA", "Stage A: 6 Reels. Attention needs 2 strong ideas (tests created from Nov 6; a Test keeps its own design snapshot). Pass = 1 qualified idea (strong + its own US share 30%+) + 3,000 combined reach. Read 48 h after the last Reel.", 2, f"{V} Nov 6", None),
    ("Pipeline gates", "R-REPAIR", "One US-share (USR) repair per Stage A; repair cap 12 Reels (Stage A 6 + repair 6). No PVR repair: a PVR miss = a lesson + the next source.", 12, f"{V} Oct 27", ("core/next_test.py", r"^REPAIR_CAP_REELS\s*=\s*(\d+)")),
    ("Pipeline gates", "R-PROD", "Production / Stage B: 9-Reel windows read at 72-96 h; profile-visit rate 2.5%+ is the positioning test; new version at 40 Reels.", 72, f"{V}", ("core/production_timeline.py", r"^READ_H\s*=\s*(\d+)")),
    ("Pipeline gates", "R-NORESULT", "A Stage A or repair test with no numbers 12 h after its read is due closes as NO RESULT and the next cluster card follows. A Stage A or repair test short of Reels is the Producer's job (Autopilot MAKE_REELS).", 12, f"{V} Nov 6", None),
    ("Accounts", "R-WARMUP", "Warm-up has no pass/fail gate. Launch-checklist items tick themselves from data; Elle works the rest with Rosie.", None, f"{V} Nov 6", None),
    ("Money", "R-NET", "NET = Stacked, calendar month, ICT, the number hole.fm shows (Goals banner / goals_read). Rolling 30-day figures are labelled as such and are never 'NET'. The Analyst owns the monthly close; Finances only logs that number.", None, f"{V} Nov 6 (one NET)", None),
    ("Money", "R-GOAL", "Signed goal: $200K NET Nov 2026 - Apr 2027, path $2K / $7K / $15K / $30K / $55K / $92K.", None, f"{V} Nov 6 \"Sign the 200k\"", None),
    ("Posting", "R-AUTOPOST", "hole.fm autopost (every 15 min) posts every finished Reel that passed QA, the server post check and the Analyst's US fit 70+: subtitles of its own words, source caption, 6:15 pm / 9:15 pm New York, 2 a day per Test. Anything it leaves waiting is in state/autopost.json with the reason; never queue those by hand without the reason fixed.", None, f"{V} Nov 6 (b03)", None),
    ("Learning", "R-LESSONS", "Before planning a Test, a Reel batch or a cluster pick, read the Approved section of lessons_of_record.md. New lessons go to the COS each Monday and count as approved after 48 h unless rejected.", None, f"{V} Nov 6 (b13)", None),
    ("Decisions", "R-DEFAULTS", "Every card or question for Vincent ends with 'Default: <what happens if he does not answer> by YYYY-MM-DD'. Holds, caps, money and signed rules default to 'keep as is'. Past the date, the COS applies the default inside the rules and notes it.", None, f"{V} Nov 6 (b02)", None),
    ("Team", "R-NO-GROK", "Grok is retired for good. Work runs on the HoleBot bots and Claude; nothing routes to Grok.", None, f"{V} Nov 6 \"retire grok for good\"", None),
    ("How rules change", "R-RELEASE", "Rule changes wait for the weekly release window (Monday 06:00-09:00 ICT) and bind only Tests that start after it. A hotfix (something broken) needs owner words and is logged. Every Test is stamped with the version it started under; a Test that sees a rule change mid-window gets it listed on its read.", None, f"{V} Nov 6 (L06)", None),
]
SUPERSEDED = [
    "70/20/10 or 80/20 content mix (now 70/30, R-MIX)",
    "\"8 jobs a day\" (8 is the Producer's wake cap; jobs are 50 a day, R-JOBS)",
    "\"1 strong EC\" for Attention on tests created from Nov 6 (now 2, R-STAGEA)",
    "post bar 75 for finished Reels (now 70, R-POST-GATE; first frames stay 75)",
    "talking-head sources at US 75 (C5 is 70, R-SOURCE-C5)",
    "repair cap 18 and PVR repair in the pinned AGENTS.md / SOP.md and older docs (cap 12, no PVR repair, R-REPAIR)",
    "\"2 Reels a week per cluster\" (Production is 14 a week per cluster, R-PACE)",
    "any NET figure other than Stacked calendar month ICT presented as NET (R-NET)",
    "\"Grok is the default worker\" and grok-* routes (R-NO-GROK)",
    "warm-up pass/fail checks (R-WARMUP)",
]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts(s) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(p: Path, obj) -> None:
    fd, tmp = tempfile.mkstemp(prefix="." + p.name + ".", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        if isinstance(obj, str):
            fh.write(obj)
        else:
            json.dump(obj, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def _log_change(ev: dict) -> None:
    with open(CHANGES, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
    try:
        os.chmod(CHANGES, 0o644)
    except OSError:
        pass


def in_window(t: datetime) -> bool:
    loc = t.astimezone(ICT)
    return loc.weekday() == WINDOW["weekday"] and WINDOW["hour"] <= loc.hour < WINDOW["hour"] + WINDOW["hours_open"]


def next_window(t: datetime) -> datetime:
    loc = t.astimezone(ICT)
    d = loc.replace(hour=WINDOW["hour"], minute=0, second=0, microsecond=0)
    days = (WINDOW["weekday"] - loc.weekday()) % 7
    d = d + timedelta(days=days)
    if d <= loc:
        d = d + timedelta(days=7)
    return d.astimezone(timezone.utc)


def seed(now: datetime) -> dict:
    rules = [{"id": i, "area": a, "text": t, "value": v, "source": s,
              "code": {"file": c[0], "re": c[1]} if c else None} for a, i, t, v, s, c in SEED_RULES]
    ver = now.astimezone(ICT).strftime("%Y.%m.%d") + "-1"
    return {"version": ver, "effective": _iso(now), "window": "Monday 06:00-09:00 ICT", "rules": rules,
            "superseded": SUPERSEDED, "watch": WATCH, "watch_hashes": {}, "pending": [],
            "history": [{"version": ver, "effective": _iso(now), "by": "PC Claude", "words": WORDS,
                         "changes": ["first table: merged HoleBot Shared/rules-of-record.md (Nov 6) with the live code values"]}]}


def load() -> dict:
    t = _load(TABLE, None)
    return t if isinstance(t, dict) and t.get("rules") else None


class TableUnreadable(RuntimeError):
    """AUDIT_ENG fixes3 #1 (Nov 30): the rule table cannot be read. A gate that reads it holds; it never reads this as "the rule is not in force"."""


def load_strict() -> dict:
    """load(), but a missing, half-written or empty table raises TableUnreadable instead of returning None."""
    t = load()
    if t is None:
        raise TableUnreadable(f"the rule table ({TABLE.name}) cannot be read: missing, half-written or no rules")
    return t


def version_at(table: dict, t: datetime | None) -> str:
    if t is None:
        return table["version"]
    best = None
    for h in table.get("history") or []:
        e = _ts(h.get("effective"))
        if e and e <= t:
            best = h["version"]
    return best or "before-table (pre 2026-11-06)"


def _bump(table: dict, now: datetime) -> str:
    day = now.astimezone(ICT).strftime("%Y.%m.%d")
    n = sum(1 for h in table.get("history") or [] if str(h.get("version", "")).startswith(day)) + 1
    return f"{day}-{n}"


def propose(rule_id: str, text: str | None, value, words: str, reason: str, by: str = "COS", hotfix: bool = False,
            area: str | None = None, now: datetime | None = None, dry: bool = False) -> dict:
    """Add one pending rule change (applies in the next release window, or at once as a hotfix). dry=True (C-LH19, Dec 2):
    the same checks and the same item, marked "dry", and nothing is written."""
    now = now or _now()
    if len(str(words or "").strip()) < 3:
        raise ValueError("owner words are required: paste Vincent's own words that ask for this rule change")
    if len(str(reason or "").strip()) < 3:
        raise ValueError("give a reason")
    table = load() or seed(now)
    item = {"rule": rule_id, "text": text, "value": value, "area": area, "words": words, "reason": reason, "by": by,
            "hotfix": bool(hotfix), "proposed": _iso(now), "apply_at": _iso(now if hotfix else next_window(now))}
    if dry:
        return {**item, "dry": True}
    table.setdefault("pending", []).append(item)
    _save(TABLE, table)
    return item


def promote(table: dict, now: datetime) -> list:
    due = [p for p in table.get("pending") or [] if (_ts(p.get("apply_at")) or now) <= now]
    if not due:
        return []
    by_id = {r["id"]: r for r in table["rules"]}
    lines = []
    for p in due:
        r = by_id.get(p["rule"])
        if r is None:
            r = {"id": p["rule"], "area": p.get("area") or "Other", "text": p.get("text") or "", "value": p.get("value"),
                 "source": p.get("words", "")[:120], "code": None}
            table["rules"].append(r)
            by_id[r["id"]] = r
            lines.append(f"{p['rule']} added: {r['text'][:160]}")
        else:
            old = (r.get("text"), r.get("value"))
            if p.get("text"):
                r["text"] = p["text"]
            if p.get("value") is not None:
                r["value"] = p["value"]
            r["source"] = (p.get("words") or "")[:160]
            lines.append(f"{p['rule']}: {old[1]!r} -> {r.get('value')!r}; {r['text'][:120]}")
    ver = _bump(table, now)
    table["version"], table["effective"] = ver, _iso(now)
    table.setdefault("history", []).append({"version": ver, "effective": _iso(now), "by": ", ".join(sorted({p.get("by", "?") for p in due})),
                                            "words": " | ".join(p.get("words", "") for p in due)[:1000],
                                            "hotfix": any(p.get("hotfix") for p in due), "changes": lines})
    table["pending"] = [p for p in table["pending"] if p not in due]
    _log_change({"at": _iso(now), "kind": "table", "version": ver, "changes": lines, "in_window": in_window(now),
                 "hotfix": any(p.get("hotfix") for p in due)})
    return lines


def drift(table: dict) -> list:
    out = []
    for r in table["rules"]:
        c = r.get("code")
        if not c or r.get("value") is None:
            continue
        try:
            src = (ROOT / c["file"]).read_bytes().decode("utf-8", "replace")
        except OSError:
            out.append({"rule": r["id"], "file": c["file"], "table": r["value"], "code": "file missing"})
            continue
        m = re.search(c["re"], src, re.M)
        live = m.group(1) if m else None
        if live is None or float(live) != float(r["value"]):
            out.append({"rule": r["id"], "file": c["file"], "table": r["value"], "code": live})
    return out


def watch(table: dict, now: datetime) -> list:
    old = table.setdefault("watch_hashes", {})
    events = []
    for rel in table.get("watch") or WATCH:
        p = ROOT / rel
        try:
            h = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
        except OSError:
            h = None
        prev = old.get(rel)
        if rel in old and h != prev:
            ev = {"at": _iso(now), "kind": "file", "file": rel, "old": prev, "new": h, "in_window": in_window(now)}
            _log_change(ev)
            events.append(ev)
        old[rel] = h
    return events


def _tests() -> list:
    """Every Test with its start; 'decided' = closed (a decision, an end date, or every account it ran on is archived)."""
    camps = (_load(STATE / "campaigns.json", {}) or {}).get("campaigns") or []
    gone = {p.get("id") for p in (_load(STATE / "accounts.json", {}) or {}).get("profiles") or []
            if isinstance(p, dict) and (p.get("archived") or p.get("discarded"))}
    out = []
    for c in camps:
        if not isinstance(c, dict) or not c.get("id"):
            continue
        dec = ((c.get("qualification_read") or {}).get("decision") or {})
        start = None
        try:
            start = datetime.fromisoformat(str(c.get("start"))).replace(tzinfo=ICT).astimezone(timezone.utc)
        except ValueError:
            start = _ts(c.get("created"))
        pids = [p for p in (c.get("profile_ids") or [c.get("profile_id")]) if p]
        closed = bool(dec.get("value")) or bool(c.get("end")) or bool(pids and all(p in gone for p in pids))
        out.append({"id": c["id"], "stage": c.get("ofm_stage") or c.get("stage"), "start": start,
                    "decided": closed, "decided_at": _ts(dec.get("at") or dec.get("recorded_at"))})
    return out


def _changes_since(t: datetime) -> list:
    out = []
    try:
        with open(CHANGES, encoding="utf-8") as fh:
            for line in fh:
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                at = _ts(ev.get("at"))
                if at and at >= t:
                    out.append(ev)
    except OSError:
        pass
    return out


def stamp(table: dict, now: datetime) -> dict:
    stamps = _load(STAMPS, {}) or {}
    for t in _tests():
        s = stamps.get(t["id"]) or {}
        if not s.get("version"):
            s["version"] = version_at(table, t["start"])
            s["stamped_at"] = _iso(now)
        s["start"] = _iso(t["start"]) if t["start"] else None
        s["stage"], s["open"] = t["stage"], not t["decided"]
        if t["start"] and not t["decided"]:
            mid = [e for e in _changes_since(max(t["start"], _ts(table["history"][0]["effective"]) or t["start"]))
                   if not e.get("in_window")]
            s["changed_mid_test"] = [{"at": e["at"], "what": e.get("file") or e.get("version")} for e in mid][-20:]
        stamps[t["id"]] = s
    _save(STAMPS, stamps)
    return stamps


def render(table: dict, stamps: dict, dr: list) -> str:
    loc = (_ts(table["effective"]) or _now()).astimezone(ICT)
    lines = [f"# Rules of record — version {table['version']}",
             "",
             f"Effective {loc:%a %b %-d %H:%M} ICT. Source of truth: hole.fm state/rules_of_record.json (this file is generated from it every 10 min).",
             "These rules OVERRIDE any older number in a skill, SKILL.md, AGENTS.md, SOP.md, playbook or memory. If a file disagrees, this file wins.",
             f"Release window: {table['window']}. See 'How rules change' at the end.", ""]
    areas = []
    for r in table["rules"]:
        _a = r.get("area") or "Other"
        if _a not in areas:
            areas.append(_a)
    for a in areas:
        lines.append(f"## {a}")
        for r in table["rules"]:
            if (r.get("area") or "Other") == a:
                _txt = r.get("text") or r.get("rule") or r.get("title") or ""
                _src = r.get("source") or r.get("by") or ""
                lines.append(f"- **{r['id']}** {_txt} _({_src})_")
        lines.append("")
    lines.append("## Superseded (ignore wherever you still see them)")
    lines += [f"- {s}" for s in table.get("superseded") or []]
    lines.append("")
    if table.get("pending"):
        lines.append("## Waiting for the next release window")
        for p in table["pending"]:
            pl = (_ts(p["apply_at"]) or _now()).astimezone(ICT)
            lines.append(f"- {p['rule']}: {p.get('text') or p.get('value')} — applies {pl:%a %b %-d %H:%M} ICT ({p['reason']})")
        lines.append("")
    if dr:
        lines.append("## Code disagrees with this table (COS card raised)")
        lines += [f"- {d['rule']}: table {d['table']} vs {d['file']} {d['code']}" for d in dr]
        lines.append("")
    open_t = {k: v for k, v in stamps.items() if v.get("open")}
    if open_t:
        lines.append("## Open Tests and the rule version they run under")
        for k, v in sorted(open_t.items()):
            mid = v.get("changed_mid_test") or []
            lines.append(f"- {k} ({v.get('stage')}): {v.get('version')}" + (f" — {len(mid)} rule change(s) during the test, last {mid[-1]['what']} at {mid[-1]['at']}" if mid else ""))
        lines.append("")
    lines += ["## How rules change",
              "- Propose a change with Vincent's own words: `python -m core.rules_of_record propose RULE_ID --text ... --words ... --reason ...` (or ask PC Claude / the Coder).",
              "- It waits for Monday 06:00 ICT and binds only Tests that start after it. Running Tests keep the version they started under.",
              "- Hotfix (something is broken): `--hotfix` with owner words; logged and listed on every running Test it touches.",
              "- Code or config changes to rule-bearing files are logged automatically (state/rule_changes.jsonl); outside the window they are listed on open Tests.",
              ""]
    return "\n".join(lines)


def _cards(table: dict, dr: list, stamps: dict, now: datetime, live: bool) -> list:
    made = []
    if not live:
        return made
    import auto_verdict as AV
    for d in dr:
        key = f"rules-drift-{d['rule']}-{d['code']}"
        body = (f"The rules of record (version {table['version']}) say {d['rule']} = {d['table']}, but {d['file']} has {d['code']}. "
                "One of them is wrong. Fix the code to match the table, or propose a table change with Vincent's words "
                "(python -m core.rules_of_record propose ...). Default: the table value stands and the Coder aligns the code by "
                f"{(now.astimezone(ICT).date() + timedelta(days=2)).isoformat()}.")
        r = AV._card("custom", "chief", f"Rule drift: {d['rule']} table {d['table']} vs code {d['code']}", body, "", key, True, links_ok=False)
        made.append((r or {}).get("id"))
    day = now.astimezone(ICT).strftime("%Y-%m-%d")
    hit = {k: v for k, v in stamps.items() if v.get("open") and any((_ts(c["at"]) or now) > now - timedelta(minutes=15)
                                                                     for c in v.get("changed_mid_test") or [])}
    if hit:
        what = sorted({c["what"] for v in hit.values() for c in v["changed_mid_test"]})
        body = (f"Rule-bearing files changed outside the Monday release window while these Tests run: {', '.join(sorted(hit))}. "
                f"Changed: {', '.join(what)[:600]}. Their reads list the change (state/test_rule_stamps.json); judge them with that in mind. "
                "Default: the reads go ahead with the change noted; no action needed unless the change touched what the Test measures.")
        r = AV._card("custom", "chief", f"Rules changed during running Tests ({day})", body, "", f"rules-midtest-{day}", True, links_ok=False, notice=True)
        made.append((r or {}).get("id"))
    return made


PULL_FROM = datetime(2026, 11, 15, 23, 0, tzinfo=timezone.utc)   # pull-1112: the Monday window the R-NEXT-CLUSTER exception starts


def next_cluster_ok(prod_clusters: int, now: datetime) -> bool:
    """R-TESTER exception (R-NEXT-CLUSTER, Vincent Nov 12): a Production account with fewer than 3 fortresses runs its own next
    Stage A. Stability (1 week, views + US + profile visits) is the Strategist's check before opening it; this guard only stops
    flagging it."""
    return now >= PULL_FROM and prod_clusters < 3


def tester_guard(now: datetime, live: bool) -> list:
    """L17 (Vincent 2026-11-06 "handle l17l23"): new clusters test on tester accounts; the money account (any account that carries a
    Production Test) only runs clusters that passed Stage A. Flags, once per Test, a Stage A / repair on a Production account and a
    Production cluster with no Stage A pass (owner override). The Test keeps running; its result doesn't count toward the POS."""
    camps = [c for c in (_load(STATE / "campaigns.json", {}) or {}).get("campaigns") or [] if isinstance(c, dict)]
    open_ids = {t["id"] for t in _tests() if not t["decided"]}
    prod_accts = {c.get("profile_id") for c in camps if c.get("ofm_stage") == "production" and c["id"] in open_ids}
    prod_n = {}
    for c in camps:   # pull-1112: open Production clusters per account (R-NEXT-CLUSTER: under 3 = room for its own Stage A)
        if c.get("ofm_stage") == "production" and c["id"] in open_ids:
            prod_n.setdefault(c.get("profile_id"), set()).add((c.get("strategy_cluster") or {}).get("id"))
    prod_n = {k: len(v) for k, v in prod_n.items()}
    passed = {(c.get("strategy_cluster") or {}).get("id") for c in camps
              if ((c.get("qualification_read") or {}).get("decision") or {}).get("value") == "PASS"
              and c.get("ofm_stage") in ("stage_a", "usr_repair")}
    flags = []
    for c in camps:
        if c["id"] not in open_ids:
            continue
        cid = (c.get("strategy_cluster") or {}).get("id")
        if (c.get("ofm_stage") in ("stage_a", "usr_repair", "pvr_repair") and c.get("profile_id") in prod_accts
                and not next_cluster_ok(prod_n.get(c.get("profile_id"), 0), now)):
            flags.append((c["id"], f"{c['id']} runs a {c.get('ofm_stage')} test of {cid} on an account that already runs 3 Production "
                          "clusters.", "full"))
        elif c.get("ofm_stage") == "production" and cid and cid not in passed:
            flags.append((c["id"], f"{c['id']} runs {cid} in Production with no Stage A pass (owner override).", "override"))
    made = []
    if live:
        import auto_verdict as AV
        by = (now.astimezone(ICT).date() + timedelta(days=7)).isoformat()
        for tid, why, kind in flags:   # ap1129 BACKLOG 2: plain words, no account roles (R-TESTER amend, binds Nov 29 23:00Z)
            if kind == "full":
                body = (f"{why} No account roles: new clusters test in the Stage A share of her accounts' slots, and an account "
                        "with 3 Production clusters has no Stage A turn today. The test keeps running as is; "
                        f"no action by {by} keeps that.")
            else:
                body = (f"{why} No account roles: a cluster in Production that never passed Stage A keeps running (your override "
                        "stands) but does not count toward the POS or the desire bank until a Stage A on another of her accounts "
                        f"confirms it. That Stage A is planned automatically; no action by {by} keeps that.")
            r = AV._card("custom", "chief", f"Stage A check: {why[:150]}", body, tid, f"l17-{tid}", True)
            made.append((r or {}).get("id"))
    return [{"test": t, "why": w} for t, w, _k in flags] + ([{"cards": made}] if made else [])


def run(live: bool = True) -> dict:
    now = _now()
    table = load()
    first = table is None
    if first:
        table = seed(now)
    promoted = promote(table, now)
    events = watch(table, now)   # first run only records the baseline
    dr = drift(table)
    _save(TABLE, table)
    stamps = stamp(table, now)
    _save(MD, render(table, stamps, dr))
    try:   # a busy board (revision conflict) must never stop the table run; the next run retries the card
        cards = _cards(table, dr, stamps, now, live and not first)
    except Exception as exc:
        cards = [{"error": str(exc)[:200], "retry": "next run"}]
    try:
        tg = tester_guard(now, live and not first)
    except Exception as exc:   # a guard error never stops the table
        tg = [{"error": str(exc)[:200]}]
    return {"version": table["version"], "first_run": first, "promoted": promoted, "file_changes": events, "drift": dr,
            "open_tests": sorted(k for k, v in stamps.items() if v.get("open")), "cards": cards, "tester_guard": tg}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "show", "propose", "rebaseline"])
    ap.add_argument("rule", nargs="?")
    ap.add_argument("--text")
    ap.add_argument("--value")
    ap.add_argument("--words", default="")
    ap.add_argument("--reason", default="")
    ap.add_argument("--by", default="COS")
    ap.add_argument("--area")
    ap.add_argument("--hotfix", action="store_true")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    if a.cmd == "show":
        print(MD.read_text(encoding="utf-8") if MD.exists() else "no table yet")
    elif a.cmd == "propose":
        val = a.value
        if val is not None:
            try:
                val = float(val) if "." in val else int(val)
            except ValueError:
                pass
        print(json.dumps(propose(a.rule, a.text, val, a.words, a.reason, a.by, a.hotfix, a.area, dry=a.dry), indent=1,
                         ensure_ascii=False))
    elif a.cmd == "rebaseline":
        if len(a.words.strip()) < 3:
            sys.exit("rebaseline needs --words (a release with owner words)")
        now = _now()
        table = load() or seed(now)
        table["watch_hashes"] = {}
        watch(table, now)
        ver = _bump(table, now)
        table["version"], table["effective"] = ver, _iso(now)
        table["history"].append({"version": ver, "effective": _iso(now), "by": a.by, "words": a.words, "hotfix": True,
                                 "changes": [a.reason or "release: code baseline re-taken"]})
        _save(TABLE, table)
        _log_change({"at": _iso(now), "kind": "release", "version": ver, "changes": [a.reason], "in_window": in_window(now), "hotfix": True})
        print(json.dumps(run(live=not a.dry), indent=1, ensure_ascii=False))
    else:
        try:   # state-memo-1128 (Coder): this timer process only; parse each state file once per change, not ~1,200x
            import state_memo
            state_memo.install()
        except Exception:  # noqa: BLE001  no memo = the old slow reads
            pass
        print(json.dumps(run(live=not a.dry), indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
