"""grok-handoff-1111 (Vincent 2026-11-11: "we write a handoff to import into grokbot, we write a master prompt with all sections
and rules book to paste over to it"; team = Producer, Analyst, Strategist).

Builds, from the files the Claude bots work from TODAY, the texts a person pastes into Grokbot for ONE model's Grok team:
  master  = who the team works for + her facts + how to read our files + the operating map + the whole rule book
  bots    = one prompt per bot (its playbook, with a header that binds it to her)
Read-only. Nothing is sent anywhere: a person copies the text. The texts are built on every read, so they are never older than
the rules; the rules version is in the header and on the screen, so a pasted copy that fell behind can be seen.
"""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("MODELS_STATE_DIR") or ROOT / "state")
BOTS = (("producer", "Producer", "makes her Reels, carousels and Stories through bridge jobs"),
        ("analyst", "Analyst", "reads her sources and finished Reels, scores US fit, writes lessons"),
        ("strategist", "Strategist", "plans her Tests, keeps her source supply, reads her results"))
CONNECTOR = "https://ai.holeacquisition.com/mcp"
CLIENT = "holefm-grok"
MISSING = "NOT SET YET"


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8").replace("\r\n", "\n").strip()
    except OSError:
        return ""


def rules_version(rules: str) -> str:
    m = re.search(r"version\s+([0-9][0-9A-Za-z.\-]+)", rules[:300])
    return m.group(1) if m else ""


def facts(m: dict, idn: dict | None, offer: dict, accounts: list, first_name: str) -> tuple[str, list]:
    """Her facts as lines + the list of what is still missing (plain words)."""
    idn, offer = idn or {}, offer or {}
    missing = []

    def v(label, val, need=True):
        val = str(val or "").strip()
        if not val and need:
            missing.append(label)
        return f"- {label}: {val or MISSING}"
    acc = [a for a in accounts if a.get("model") == m.get("id")]
    lines = [v("Name", m.get("name")), f"- Model id in hole.fm: {m.get('id')}",
             v("Hair words", idn.get("hair")),
             v("Hair tones to avoid", idn.get("hair_avoid"), need=False),
             v("Who it is for", offer.get("icp_text") or offer.get("icp")),
             v("Who she is (position)", offer.get("position_text") or offer.get("position")),
             v("How she shows up (Brand Core)", offer.get("brand_core_text") or offer.get("brand_core")),
             v("Her own paid page", m.get("destination")),
             f"- Monthly goal: ${float(m.get('goal_month_usd') or 0):,.0f}" if m.get("goal_month_usd") else "- Monthly goal: none set",
             "- Her accounts: " + (", ".join(f"{a.get('handle') or a.get('profile_id')} ({a.get('role') or 'role not set'})" for a in acc) if acc else MISSING)]
    if not acc:
        missing.append("Her accounts")
    lines.append(f"- Her reference pictures are on the hole.fm server under her model id. Never use {first_name}'s pictures.")
    return "\n".join(lines), missing


def header(name: str, first_name: str, version: str) -> str:
    return f"""## How to read everything below
- The texts below are the working files of the hole.fm team. They were written for {first_name}, the first model. For your work, every "{first_name}" means **{name}**: her face, her hair, her pictures, her accounts, her paid page.
- You work for **{name} only**. Never read, change, make or post anything for {first_name} or for an account that is not {name}'s. If you cannot tell which model an item is for, do nothing and ask.
- Paths that start with /data/OpenBot/ and skills such as "spawn-reel-worker" belong to the other bot app. You do not have them. Everything you need is in this text and in the hole.fm connector tools.
- Bot ids: where a tool asks for a bot id, use your own (grok-producer, grok-analyst, grok-strategist).
- Wake caps, spend caps and quality bars in the rule book apply to you unchanged. A rule you cannot follow with your tools = stop and say so, never work around it.
- These texts are rules version {version or 'unknown'}. If hole.fm shows a newer version, ask Vincent to paste the new handoff."""


def master(name: str, first_name: str, facts_text: str, missing: list, readme: str, rules: str, version: str) -> str:
    hold = ("\n\n**Her setup is not finished: " + ", ".join(missing) + ". Make nothing and post nothing for her until Vincent or Elle fills these in on the Models page.**") if missing else ""
    return f"""# {name}'s team: master prompt (hole.fm, rules version {version or 'unknown'})

## 1 Who you are
You are the Grok team for **{name}**, a model of HoleA.I. The team is three bots: Producer, Analyst, Strategist. Each has its own prompt after this one.
People: Vincent (CEO, owner) and Elle (COO). The Claude bots (COS, Rosie, Publisher and others) work for {first_name} and run the shared steps (posting, Review, money). You never do their work and they never do yours.

## 2 {name}: her facts
{facts_text}{hold}

## 3 How you connect
- hole.fm connector: {CONNECTOR} (client id {CLIENT}). Vincent signs you in once. You never ask a person for a password, a key or a code.
- Work reaches you as a wake message "model_team" with the items to do for {name}. Do only those items.
- Close every item you were given: done, skipped or failed, with one line of why.

## 4 How you ask and report
- Ask Vincent or Elle only when a rule says so or you are truly blocked. Story first: what it is, what happened, what each choice does, your pick. Short plain words, no internal ids.
- Every finished Reel goes to Review first; a person approves it. You never post by yourself.
- You never spend outside the caps in the rule book, never add creators, never change a rule.

{header(name, first_name, version)}

---

# PART A: the operating map

{readme}

---

# PART B: the rule book (rules of record)

{rules}
"""


def bot_prompt(bot: str, title: str, job: str, name: str, first_name: str, playbook: str, version: str) -> str:
    return f"""# {name}'s {title} (bot id grok-{bot})

You are the {title} on {name}'s Grok team: you {job}. Read the team's master prompt first; it holds her facts, the operating map and the rule book. The rule book wins over this playbook.

{header(name, first_name, version)}

---

{playbook}
"""


def build(model_id: str, M=None, state: Path | None = None, endpoint=None) -> dict:
    """The whole handoff for one model. Raises KeyError / ValueError for an unknown model or a model whose team is not Grok."""
    if M is None:
        import models as M   # noqa: N811
    state = state or STATE
    d = M.load()
    m = M.get(model_id, d)
    team = m.get("team") or {}
    if team.get("executor") != "grok":
        raise ValueError("Her team is the Claude bots. The handoff is only for a Grok team.")
    first = M.first_name(d)
    name = str(m.get("name") or model_id)
    rules = _read(state / "rules_of_record.md")
    readme = _read(state / "playbooks" / "README.md")
    version = rules_version(rules)
    ftxt, missing = facts(m, M.identity(model_id, d), M.offer(model_id, d), M.accounts(d), first)
    problems = [w for w, t in (("the rule book", rules), ("the operating map", readme)) if not t]
    bots, wake = [], {}
    if endpoint is None:
        import wake_config as WC
        endpoint = WC.endpoint
    for bot, title, job in BOTS:
        pb = _read(state / "playbooks" / f"{bot}.md")
        if not pb:
            problems.append(f"the {title} playbook")
        try:
            ep = endpoint("grok_" + bot)
        except Exception:  # noqa: BLE001
            ep = None
        wake[bot] = bool(ep and ep.get("enabled", True))
        text = bot_prompt(bot, title, job, name, first, pb, version)
        bots.append({"bot": bot, "title": f"{name}'s {title}", "text": text, "chars": len(text), "file": f"{name.lower()}-{bot}.md", "wake_set": wake[bot]})
    mtext = master(name, first, ftxt, missing, readme, rules, version)
    if problems:   # a handoff with a hole in it is refused, never handed over half empty
        return {"ok": False, "error": "The handoff cannot be built: " + ", ".join(problems) + " could not be read on the server."}
    stamp = hashlib.sha256((mtext + "".join(b["text"] for b in bots)).encode("utf-8")).hexdigest()[:10]
    steps = [
        {"t": "Finish her setup", "d": ("Still missing: " + ", ".join(missing) + ".") if missing else "Done.", "ok": not missing},
        {"t": "Make 3 bots in Grokbot", "d": f"Name them {name} Producer, {name} Analyst, {name} Strategist.", "ok": None},
        {"t": "Paste the master prompt", "d": "Into the shared team instructions. If Grokbot has no shared box, paste it at the top of each bot.", "ok": None},
        {"t": "Paste each bot's own prompt", "d": "One per bot, after the master prompt.", "ok": None},
        {"t": "Connect hole.fm", "d": f"In each bot add the connector {CONNECTOR} and sign in as Vincent.", "ok": None},
        {"t": "Give Claude each bot's wake address", "d": "So hole.fm can send her work. " + (f"{sum(wake.values())} of 3 saved." if any(wake.values()) else "None saved yet: until then no work reaches the bots."), "ok": all(wake.values())},
        {"t": "Switch her Grok team on", "d": "Vincent only, with the button in Her setup." + (" It is on." if team.get("on") else ""), "ok": bool(team.get("on"))},
    ]
    return {"ok": True, "model": {"id": m.get("id"), "name": name}, "rules_version": version, "stamp": stamp, "missing": missing,
            "master": {"title": "Master prompt", "text": mtext, "chars": len(mtext), "file": f"{name.lower()}-master.md"},
            "bots": bots, "steps": steps, "team_on": bool(team.get("on")), "wake": wake}


if __name__ == "__main__":
    import json
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    h = build(sys.argv[1] if len(sys.argv) > 1 else "M2")
    if not h.get("ok"):
        print(json.dumps(h)); sys.exit(1)
    print(json.dumps({"model": h["model"], "rules_version": h["rules_version"], "stamp": h["stamp"], "missing": h["missing"],
                      "master_chars": h["master"]["chars"], "bots": {b["bot"]: b["chars"] for b in h["bots"]},
                      "steps": [(s["t"], s["ok"]) for s in h["steps"]]}, indent=1))
