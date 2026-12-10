"""Decision type of every question to Vincent / Elle (Vincent 2026-11-08 ~00:05 ICT "Fix", answering: "big or small is still decided
by keywords in the title ... I can fix that too"). Big or small now follows WHO decides, from the playbooks README owner lists
(state/playbooks/README.md "Only Vincent" / "Only Elle"), not the title's words:

  Vincent (ceo): rules, money caps, money above caps, the Autopilot switch, Brand Core / ICP / positioning / model, fb_go, holds,
                 overrides, his logins, goals / OKRs, creators, funnel tests (CEO-only, coo-1122).
  Elle (coo):    IG / FB / AdsPower logins, account setup, Account Status, Story / carousel approvals, creator handles.
  Both:          blocker, critical.
Anything else is "ops": the COS (Rosie for Elle) decides it, and it shows only as a small item. lights2-1202 E22 (decision A61, Dec 2):
caps that spend nothing (wake, queue, run, retry, digest caps) are ops, the COS's; money caps stay Vincent's.

A bot states it on its own line under the Bottleneck line: "Type: <type>" (playbooks README "Asking Vincent or Elle"). Missing =
inferred from the question's own words (title first, then details and options), else from its bottleneck stage (core/bottleneck.py).
inbox.level() uses it; the old title-keyword regexes stay only as a last fallback (no type at all).
UNPINNED. Pure function (bottleneck.for_item is cached 60 s)."""
from __future__ import annotations

import re

LABEL = {
    "rules": "a rule", "caps": "a money cap", "money": "money above caps", "autopilot": "the Autopilot switch",
    "brand": "Brand Core / ICP / positioning / model", "fb_go": "fb_go (Facebook)", "hold": "a hold", "override": "an override",
    "login": "a login", "goals": "goals / OKRs", "creators": "creators",
    "account_setup": "account setup", "account_status": "Account Status", "approval": "a Story / carousel approval",
    "creator_handles": "creator handles", "funnel_test": "a funnel test",
    "blocker": "a hands-on blocker", "critical": "critical", "ops": "an operating choice",
}
# [coo-1122] funnel tests are CEO-only (Vincent 2026-11-12: "only ceo can launch funnel test"; R-DECISION-TYPE)
ONLY = {"ceo": {"rules", "caps", "money", "autopilot", "brand", "fb_go", "hold", "override", "login", "goals", "creators", "funnel_test"},
        "coo": {"login", "account_setup", "account_status", "approval", "creator_handles"}}
NAME = {"ceo": "Vincent", "coo": "Elle"}
DECIDER = {"ceo": "the COS", "coo": "Rosie"}

_SYN = {
    "rule": "rules", "signed_rule": "rules", "cap": "caps", "money_cap": "caps", "spend_cap": "caps", "money_above_caps": "money",
    "spend": "money",
    # lights2-1202 E22 (A61): caps that spend nothing are the COS's
    "wake_cap": "ops", "wake_caps": "ops", "queue_cap": "ops", "run_cap": "ops", "retry_cap": "ops", "digest_cap": "ops",
    "budget": "money", "price": "money", "autopilot_switch": "autopilot", "brand_core": "brand", "icp": "brand", "positioning": "brand",
    "position": "brand", "pos": "brand", "model": "brand", "holds": "hold", "overrides": "override", "logins": "login", "sign_in": "login",
    "okr": "goals", "okrs": "goals", "goal": "goals", "creator": "creators", "setup": "account_setup", "account": "account_setup",
    "accounts": "account_setup", "status": "account_status", "approvals": "approval", "story_approval": "approval",
    "carousel_approval": "approval", "handles": "creator_handles", "creator_handle": "creator_handles", "funnel": "funnel_test",
    "funnel_tests": "funnel_test", "operating": "ops", "operational": "ops", "detail": "ops", "small": "ops", "blockers": "blocker",
}
_TYPE_LINE = re.compile(r"(?:^|\n)\s*(?:decision\s+)?type\s*:\s*([A-Za-z_/ +-]{2,40})", re.I)

# words -> type, first match wins; the title is checked first, then the details and options
INFER = [
    ("autopilot", r"\bautopilot\b[^.\n]{0,30}\b(switch|on|off)\b|\b(turn|switch)\w*\s+(on|off)\s+the\s+autopilot\b"),
    ("fb_go", r"\bfb_go\b"),
    ("override", r"\b(resend-approved|hand-file-approved|owner[_ ]override)\b"),
    ("hold", r"\b(lift|keep|end|set|release)\w*\b[^.\n]{0,25}\bholds?\b"),
    ("rules", r"\b(sign|change|lift|approve|update|new)\w*\b[^.\n]{0,30}\b(signed )?rules?\b|\brule change\b"),
    # lights2-1202 E22 (A61): a cap that spends nothing (wake, queue, run, retry, digest) is the COS's, before the money-cap words
    ("ops", r"\b(wake|queue|run|retry|digest)s?[ -]caps?\b|\bcaps? on (wakes|runs|queues|retries)\b"),
    ("caps", r"\b(raise|lift|increase|change|keep)\w*\b[^.\n]{0,30}\bcaps?\b|\bcaps? (raise|increase)\b|\babove (the |its )?caps?\b|"
             r"\b(hit|reached) (its |the )?(daily )?(wake )?caps?\b"),
    ("money", r"(\$\s?\d|\b(spend|budget|prices?|pricing|paid renders?|credits?|top-?ups?|purchase|subscriptions?|payouts?|whales?)\b)"),
    ("brand", r"\b(brand core|icp|positioning|pos-?\d+|new model|model \d)\b"),
    ("login", r"\b(log ?-?in|sign ?-?in|password|2fa|authenticator|signed out)\b"),
    ("goals", r"\b(okrs?|goals?|key results?|monthly targets?)\b"),
    ("account_status", r"\baccount status\b"),
    ("account_setup", r"\b(set ?up|setup|prepare|replace)\b[^.\n]{0,30}\baccounts?\b|\bnew accounts?\b|\bspare accounts?\b"),
    ("approval", r"\bapprov\w*\b[^.\n]{0,40}\b(carousels?|carousel lanes?|story (images?|slots?|posts?))\b"),
    ("funnel_test", r"\bfunnel tests?\b"),
    ("creators", r"\b(creators?|creator handles?)\b"),
]
STAGE = {"S1": "goals", "S2": "creators", "S9": "brand"}


def _norm(w: str) -> str | None:
    k = re.sub(r"[^a-z]+", "_", str(w or "").strip().lower()).strip("_")
    if k in LABEL:
        return k
    if k in _SYN:
        return _SYN[k]
    head = k.split("_")[0]
    return _SYN.get(head) or (head if head in LABEL else None)


def stated(text: str) -> str | None:
    """The type a bot wrote ("Type: caps"), or None."""
    m = _TYPE_LINE.search(str(text or ""))
    return _norm(m.group(1)) if m else None


def _texts(p: dict) -> tuple[str, str]:
    title = str(p.get("title") or "")
    opts = [o if isinstance(o, str) else (o or {}).get("label") for o in (p.get("asks_for") or p.get("options") or [])]
    rest = " ".join(str(x) for x in [p.get("details"), p.get("what_happened"), p.get("recommendation"), *opts] if x)
    return title, rest


def _for_role(t: str | None, role: str | None, inferred: bool) -> str | None:
    if inferred and role == "coo" and t == "creators":
        return "creator_handles"
    return t


def infer(p: dict, role: str | None = None) -> tuple[str | None, str]:
    """(type, source): source 'bot' (a Type: line), 'words', 'stage' or 'none' (then type is None)."""
    title, rest = _texts(p)
    t = stated(rest) or stated(title)
    if t:
        return t, "bot"
    if p.get("severity") == "critical":
        return "critical", "words"
    for text in (title, title + " " + rest[:1200]):
        for typ, rx in INFER:
            if re.search(rx, text, re.I):
                return _for_role(typ, role, True), "words"
    try:
        import bottleneck as BN
        bn = BN.for_item(p)
    except Exception:  # noqa: BLE001
        bn = None
    if bn:
        return _for_role(STAGE.get(bn["section"], "ops"), role, True), "stage"
    return None, "none"


def level(t: str | None, role: str | None) -> tuple[str, str] | None:
    """('high' | 'low', plain why) from the type, or None when there is no type (the caller falls back)."""
    if not t or role not in ONLY:
        return None
    if t in ("blocker", "critical"):
        return "high", LABEL[t]
    if t in ONLY[role]:
        return "high", f"{LABEL.get(t, t)}: only {NAME[role]} decides"
    other = "coo" if role == "ceo" else "ceo"
    if t in ONLY[other]:
        return "low", f"{LABEL.get(t, t)}: on {NAME[other]}'s list, not {NAME[role]}'s (the COS routes it)"
    return "low", f"{LABEL.get(t, t)}: {DECIDER[role]} decides (not on {NAME[role]}'s list)"


COO_ONLY_TYPES = ONLY["coo"] - ONLY["ceo"]


def default_owner(p: dict) -> str:
    """Return default problem owner ('coo' for COO-only decision types, else 'ceo')."""
    t, _ = infer(p)
    if t in COO_ONLY_TYPES:
        return "coo"
    return "ceo"
