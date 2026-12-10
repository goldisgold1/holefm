"""Team and roles (owner 2026-10-14: "rewrite our company structure for the new dashboard, make it customizable in Settings,
and clearly label the owner of every Today task — my girlfriend is COO and I am the CEO"; "other creators use this dashboard
with their own account: with 0 team members, no owner labels; with team members, labels").

Who does what, as data the dashboard and Codex both read (state/team.json, deploy-safe; Settings → Team & roles edits it):
- members: the human team (any number; none by default). Each has an id, title, optional name, role line, areas of work
  (title + items) and what is not their job. AI tools (Codex + HoleAI) are always there as execution support.
- task_owners: which member (or AI) owns each kind of Today task. Owner labels appear only when the team has a member.
- workflow and decisions (confirmed / in progress / open): the team's working agreement; Codex reads it.
GET /api/team?format=md is the Codex copy. Working titles only: not legal titles, equity or compensation.
SEED_OWNER is this business's own team (CEO + COO), written once by `python -m core.team seed-owner`."""
from __future__ import annotations

import copy
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state" / "team.json"
AI = "ai"

# Kinds of Today task (the id prefix operating_state gives them) and their default owner: "lead" = the first member (or the
# member with id "ceo"), "ops" = the member with id "coo" (else the lead), "ai" = AI tools.
TASK_TYPES = {
    "decide": ("Test calls: Qualify / V2 / Replace, Pass / Fail, removed Reels", "lead"),
    "stage-a": ("Choose the vertical for an account's Stage A (then Codex sets it up)", "lead"),
    "goal:kr": ("A monthly key result behind pace", "lead"),
    "prod-review": ("Review Production performance (account × vertical × Format, when the monitoring policy triggers)", "lead"),
    "route": ("Bio (bridge) page or tracking link for an account", "ops"),
    "bio-link": ("Put the bridge link in an account's Instagram bio (no real visits yet)", "ops"),
    "fill": ("Fill Insights stats at 72 hours (organic US, profile visits, 3-second watch)", "ops"),
    "audience": ("Enter organic US for qualification Reels", "ops"),
    "goal:stories": ("Stories cadence behind this week", "ops"),
    "goal:carousels": ("Carousels cadence behind this week", "ops"),
    "goal:carousel_assets": ("Prepare the week's carousel asset set", "ops"),
    "goal:normal_reels": ("Normal Reels cadence behind this week", "ai"),
    "goal:trial_reels": ("Trial Reels cadence behind this week", "ai"),
    "declare": ("Declare a new account's qualification test", "ai"),
    "batch": ("Build and pre-assign a declared Stage A batch", "ai"),
    "assign": ("Assign scheduled Reels to their test", "ai"),
    "ids": ("Set EC / RV ids on Stage A Reels", "ai"),
    "match": ("Match readings to their posts", "ai"),
    "reach": ("Get missing Zernio numbers", "ai"),
    "publication": ("Read publication from Zernio", "ai"),
    "other": ("Anything else (stored tasks)", "lead"),
}

AI_PROFILE = {"title": "AI", "name": "Codex + HoleAI", "role": "Execution support",
              "areas": [{"title": "Within the approved scope", "items": [
                  "Read the live dashboard before recommending work (python -m core.operating_state --live).",
                  "Research approved sources; prepare source-linked briefs, Episode Cards, Test Briefs and content batches.",
                  "Generate, edit, schedule and publish; pre-assign every scheduled Reel to its test (skill test-reels-tracking).",
                  "Set up tests after the lead's call (declare, stage-a); keep tracking accurate and summarize results.",
                  "Flag missing evidence, mismatched ids and blocked tasks; give each person a next action using existing task names."]}],
              "never": ["Claim a task is done without checking it.", "Invent performance numbers.",
                        "Change the evaluation policy or make the owner's calls.",
                        "Treat a calendar slot as permission to publish or spend."]}

DEFAULT = {"members": [], "ai": AI_PROFILE, "task_owners": {}, "workflow": [
    "Today shows the current Macro, the one thing to fix, and every task.",
    "Make the decision or approve the direction; AI prepares the brief, the assets or the technical work.",
    "Run the account-side work and enter the Insights numbers; AI records and checks the evidence (72-hour freeze).",
    "Decide once the sample and the read are valid. The calendar reserves time; the dashboard decides the current work."],
    "decisions": {"confirmed": [], "in_progress": [], "open": []}}

# This business's own team (the owner, 2026-10-14). Other creators' accounts start with no members.
SEED_OWNER = {
    "members": [
        {"id": "ceo", "title": "CEO", "name": "", "role": "Founder · Strategy & Product",
         "areas": [
             {"title": "Strategy and decisions", "items": [
                 "Set the month's OKRs and choose the bottleneck (Goals page).",
                 "Decide ICP, Position, Brand Core and verticals from evidence (ICP & Position page).",
                 "Approve sources, creative direction and any change to a test plan.",
                 "Make the calls on tests: Qualify / V2 / Replace, Pass / Fail, Mark failed, Discard (Tests and Accounts pages)."]},
             {"title": "Product and systems", "items": [
                 "Build the in-house AI chatbot (HoleAI).",
                 "Improve the dashboard, automations and SOPs.",
                 "Fix system problems that block operations: tracking links, Zernio connections, bridge setup."]},
             {"title": "Money and management", "items": [
                 "Decide budgets, subscriptions and where resources go.",
                 "Review the week on Today (This week) and choose the next priority.",
                 "Define what done means for each task."]}],
         "never": ["Spend the workday on routine uploads, publishing or generic dashboard checking the system can do."]},
        {"id": "coo", "title": "COO", "name": "", "role": "Operations",
         "areas": [
             {"title": "Account operations", "items": [
                 "Create and set up Instagram accounts with the Account Creation SOP: profile, cooldown, connection readiness.",
                 "Add each account on the Accounts page with its exact handle; connect it in Zernio.",
                 "Publish the account's bio (bridge) page on Bridge links.",
                 "Check Account Status and report restrictions or problems."]},
             {"title": "Qualification execution", "items": [
                 "Prepare or repurpose the approved qualification content; follow the declared plan, never change variables alone.",
                 "When Today shows \"Fill N stats\": enter organic US (and from Stage A, profile visits and 3-second watch) from Insights on the right Reel.",
                 "Missing data stays missing: never enter 0 for a number you don't have."]},
             {"title": "Daily content operations", "items": [
                 "Post Stories, 3 a day per account; log those posted outside Zernio (Today → This week → +1).",
                 "Keep approved assets organized and ready for publishing.",
                 "Confirm what was done and flag blockers on Today."]}],
         "never": ["Invent strategy, diagnose technical problems or make PASS / FAIL calls."]},
    ],
    "workflow": [
        "Today shows the current Macro, the one thing to fix, and every task with its owner.",
        "The CEO makes the decision or approves the direction.",
        "AI prepares the brief, the assets or the technical work.",
        "The COO runs the account-side work and enters the Insights numbers.",
        "AI records and checks the evidence (Zernio polls each Reel until 72 hours, then freezes it).",
        "The CEO decides once the sample and the read are valid.",
        "The calendar reserves time; the dashboard decides the current work. If they conflict, flag it on Today.",
    ],
    "decisions": {
        "confirmed": [
            "Stories cadence: 3 a day per account (CEO, 2026-10-14).",
            "Each Stage A account tests a different vertical: ECs × RVs per the Test design (now 3 distinct ECs × 2 RVs = 6 Reels), its own Test ID.",
            "Account 2 (@scarlett.rose.i) Stage A: vertical C2 with the approved ECs Parking, Mailbox and Fence.",
        ],
        "in_progress": [
            "COO: create 3 new accounts and prepare their qualification content (3 created does not mean 3 qualify).",
            "CEO: keep building the in-house chatbot alongside OFM operations.",
        ],
        "open": [
            "Account 5 (@scarlett.isz.rose) Stage A vertical: C1 or C7.",
            "Formal titles, equity, compensation and reporting lines.",
            "Who owns customer service, sales and chatbot supervision.",
        ],
    },
}


def _load() -> dict:
    try:
        d = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    out = copy.deepcopy(DEFAULT)
    for k in ("members", "ai", "task_owners", "workflow", "decisions"):
        if k in d:
            out[k] = d[k]
    out["updated"] = d.get("updated")
    return out


def _resolve(default: str, members: list[dict]) -> str:
    ids = [m["id"] for m in members]
    if default == AI or not ids:
        return AI
    if default == "ops":
        return "coo" if "coo" in ids else ("ceo" if "ceo" in ids else ids[0])
    return "ceo" if "ceo" in ids else ids[0]


def _owners(d: dict) -> dict:
    ids = {m["id"] for m in d["members"]} | {AI}
    return {k: (d["task_owners"].get(k) if d["task_owners"].get(k) in ids else _resolve(v[1], d["members"]))
            for k, v in TASK_TYPES.items()}


def label(owner: str, d: dict | None = None) -> str:
    d = d or _load()
    if owner == AI:
        return (d.get("ai") or AI_PROFILE).get("name") or "AI"
    m = next((m for m in d["members"] if m["id"] == owner), None)
    if not m:
        return owner.upper()
    return f"{m['title']} · {m['name']}" if (m.get("name") or "").strip() else m["title"]


def view() -> dict:
    d = _load()
    owners = _owners(d)
    return {**d, "enabled": bool(d["members"]), "owners": owners,
            "task_types": [{"id": k, "label": v[0], "owner": owners[k], "owner_label": label(owners[k], d)} for k, v in TASK_TYPES.items()]}


def task_type(task: dict) -> str:
    tid = str(task.get("id") or "")
    if tid.startswith("goal:kr:"):
        return "goal:kr"
    if tid.startswith("goal:"):
        return tid if tid in TASK_TYPES else "goal:kr"
    prefix = tid.split(":", 1)[0]
    return prefix if prefix in TASK_TYPES else "other"


def assign(tasks: list[dict]) -> list[dict]:
    """With a team: every Today task gets its owner (member id or "ai") and label. With no members (a creator working alone):
    tasks are returned unlabeled (owner_label empty) — the dashboard shows no owner badges."""
    d = _load()
    if not d["members"]:
        return [{**t, "owner_label": ""} for t in tasks]
    owners = _owners(d)
    out = []
    for t in tasks:
        kind = task_type(t)
        owner = owners[kind]
        if kind == "other" and str(t.get("owner")) == "codex":
            owner = AI  # a stored task Codex wrote for itself
        row = {**t, "owner": owner, "owner_label": label(owner, d)}
        if isinstance(t.get("planning_items"), list):   # v166: each planning item has its own owner (e.g. carousel assets)
            items = []
            for i in t["planning_items"]:
                k = ":".join(str((i or {}).get("id") or "").split(":")[:2]) if isinstance(i, dict) else ""
                if isinstance(i, dict) and k in TASK_TYPES and k != kind:
                    i = {**i, "owner": owners[k], "owner_label": label(owners[k], d)}
                items.append(i)
            row["planning_items"] = items
        out.append(row)
    return out


def _slug(s: str, taken: set) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:20] or "member"
    out, i = base, 2
    while out in taken or out == AI:
        out, i = f"{base}-{i}", i + 1
    return out


def save(payload: dict) -> dict:
    """Settings → Team & roles. Anything left out keeps its current value. members=[] turns owner labels off."""
    d = _load()
    clean = lambda xs, n=40, ln=400: [str(x).strip()[:ln] for x in (xs or []) if str(x).strip()][:n]

    def person(p: dict, cur: dict) -> dict:
        return {"title": str(p.get("title", cur.get("title")) or "").strip()[:40],
                "name": str(p.get("name", cur.get("name")) or "").strip()[:60],
                "role": str(p.get("role", cur.get("role")) or "").strip()[:80],
                "areas": [{"title": str(a.get("title") or "").strip()[:80] or "Area", "items": clean(a.get("items"))}
                          for a in (p.get("areas", cur.get("areas")) or [])][:8],
                "never": clean(p.get("never", cur.get("never")), 12),
                # Their HoleAI username: Self Transcendence shows this member's Today tasks as "mine" to that login.
                "login": re.sub(r"[^a-z0-9._-]", "", str(p.get("login", cur.get("login")) or "").strip().lower())[:32]}
    if "members" in payload:
        if not isinstance(payload["members"], list) or len(payload["members"]) > 10:
            raise ValueError("at most 10 team members")
        old = {m["id"]: m for m in d["members"]}
        members, taken = [], set()
        for i, p in enumerate(payload["members"], 1):
            p = p or {}
            mid = str(p.get("id") or "").strip()
            mid = mid if mid in old and mid not in taken else _slug(str(p.get("title") or p.get("name") or "member"), taken | set(old))
            m = {"id": mid, **person(p, old.get(mid) or {})}
            if not m["title"]:
                raise ValueError(f"member {i} needs a title (e.g. CEO, COO, Editor)")
            taken.add(mid)
            members.append(m)
        d["members"] = members
    if "ai" in payload:
        d["ai"] = person(payload["ai"] or {}, d.get("ai") or AI_PROFILE)
        d["ai"]["title"] = d["ai"]["title"] or "AI"
    if "workflow" in payload:
        d["workflow"] = clean(payload["workflow"], 12)
    if "decisions" in payload:
        d["decisions"] = {k: clean((payload["decisions"] or {}).get(k), 30) for k in ("confirmed", "in_progress", "open")}
    if "task_owners" in payload:
        ids = {m["id"] for m in d["members"]} | {AI}
        own = {}
        for k, v in (payload["task_owners"] or {}).items():
            if k not in TASK_TYPES:
                raise ValueError(f"unknown task type {k}")
            if v not in ids:
                raise ValueError(f"unknown owner {v}")
            own[k] = v
        d["task_owners"] = own
    d["updated"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps({k: d[k] for k in ("members", "ai", "task_owners", "workflow", "decisions", "updated")},
                              indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, STATE)
    return view()


def markdown() -> str:
    v = view()
    out = ["# Team and roles (hole.fm Marketing)", "",
           "Working titles, not legal titles, equity or compensation. Edited in Settings → Team & roles.", ""]
    if not v["members"]:
        out += ["No team members are set: the creator works alone with AI tools, and Today's tasks carry no owner labels.", ""]
    for m in v["members"] + [{"id": AI, **(v.get("ai") or AI_PROFILE)}]:
        out += [f"## {label(m['id'], v)} — {m.get('role') or ''}".rstrip(" —"), ""]
        for a in m.get("areas") or []:
            out += [f"**{a['title']}**"] + [f"- {x}" for x in a.get("items") or []] + [""]
        if m.get("never"):
            out += ["**Not this role's job**"] + [f"- {x}" for x in m["never"]] + [""]
    if v["workflow"]:
        out += ["## How we work", ""] + [f"{i}. {x}" for i, x in enumerate(v["workflow"], 1)] + [""]
    if v["members"]:
        out += ["## Who owns which Today task", ""] + [f"- {t['label']}: **{t['owner_label']}**" for t in v["task_types"]] + [""]
    for k, title in (("confirmed", "Confirmed decisions"), ("in_progress", "In progress"), ("open", "Open questions")):
        if v["decisions"].get(k):
            out += [f"## {title}", ""] + [f"- {x}" for x in v["decisions"][k]] + [""]
    return "\n".join(out)


def seed_owner() -> dict:
    """Write this business's own team (CEO + COO) unless a team is already saved."""
    if STATE.exists():
        return view()
    return save(copy.deepcopy(SEED_OWNER))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "show"
    if cmd == "seed-owner":
        print(json.dumps({"members": [m["id"] for m in seed_owner()["members"]]}))
    else:
        print(markdown())
