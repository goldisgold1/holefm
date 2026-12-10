"""plain-1124 (Vincent Nov 24: "I hate IDS an jargon"): the words the Board shows instead of codes.

Cluster codes (C1, NC9) -> their recorded label, short and in sentence case; jargon in record text -> plain words.
Read-only: labels come from the records that already hold them (cluster_choices.json, auto_tests.json, source_clusters.json).
Codes stay in the data (popups open by them); only the words people read change.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

STATE = Path(__file__).resolve().parent.parent / "state"
_LOCK = threading.Lock()
_MEMO: dict = {}
# BIRTHGATE round 2 (Vincent Nov 30: Elle sees no positioning): who is looking. A vertical's name carries its desire word for Vincent only
# ("Talking · Singled out · Direct address"); everyone else, and any build with no signed-in person (background caches), reads
# "Talking · Direct address". dashboard/app.py sets the viewer per request (viewer_wrap); the default is the safe one.
_VIEW = threading.local()


def set_viewer(person) -> None:
    _VIEW.p = person or None


def viewer():
    return getattr(_VIEW, "p", None)


def viewer_wrap(fn, reset: bool = False):
    """A request method wrapped so the viewer is right: reset=True clears it at the start of a request; otherwise the wrapped
    "who is signed in" method sets it from its answer."""
    def w(self, *a, **k):
        if reset:
            set_viewer(None)
            return fn(self, *a, **k)
        p = fn(self, *a, **k)
        try:
            set_viewer(p)
        except Exception:  # noqa: BLE001
            pass
        return p
    w.__wrapped__ = fn
    return w
TTL = 600


def _short(label: str) -> str:
    s = re.split(r"\s+(?:×|x)\s+", str(label or "").strip())[0].strip(" ·-")
    if "_" in s and " " not in s:   # a snake_case label reads as words
        return _words(s)
    return s[:1].upper() + s[1:].lower() if s else ""


def _strip_reel_code(s: str) -> str:
    """BIRTHGATE E11: a name made from a key that starts with an Instagram Reel code ('Dd_8VPOvC56_misheard_...') drops the code.
    A code = the first 11 characters ([A-Za-z0-9_-]) before a '_', holding a digit, a '-' or a capital after the first letter."""
    s = str(s or "")
    head = s[:11]
    if len(s) > 12 and s[11] == "_" and re.fullmatch(r"[A-Za-z0-9_-]{11}", head) and (re.search(r"[0-9-]", head) or re.search(r"[A-Z]", head[1:])):
        return s[12:]
    return s


def _words(snake: str) -> str:
    snake = _strip_reel_code(snake)   # E11: no Reel code inside a name a person reads
    w = " ".join(str(snake or "").replace("-", "_").split("_")).strip()
    w = re.sub(r"\bpov\b", "POV", w, flags=re.I)
    return w[:1].upper() + w[1:] if w else ""


def names_from(docs: list, discovered: dict | None) -> dict:
    """Pure. {cluster code: plain name}. docs = any JSON records holding {cluster|cluster_id, label}; discovered = source_clusters."""
    out: dict = {}

    def walk(o):
        if isinstance(o, dict):
            code = o.get("cluster_id") or o.get("cluster")
            if isinstance(code, str) and re.fullmatch(r"V-\d+|N?C\d+", code) and isinstance(o.get("label"), str) and code not in out:
                n = _short(o["label"])
                if n:
                    out[code] = n
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    for d in docs or []:
        walk(d)
    for code, v in (discovered or {}).items():
        if code not in out and isinstance(v, dict) and v.get("name"):
            out[code] = _words(v["name"])
    return out


def account_names(accounts: list) -> dict:
    """Pure. Account codes the records use (IG19 = profile ig_19) -> the handle people know (@scarlett_2_rosie)."""
    out = {}
    for a in accounts or []:
        m = re.fullmatch(r"ig_(\d+)", str(a.get("profile_id") or ""))
        if m and a.get("handle"):
            out["IG" + m.group(1)] = "@" + str(a["handle"]).lstrip("@")
    return out


def account_label(key, profiles: list) -> str | None:
    """Pure (ap1128 V, Bird's-eye "line, live"). A money or posting account key (an accounts.json profile id, or channel_<name>)
    -> the name people know: "Facebook 1", "@scarlett.isz.rose", "Instagram main", "Telegram". None when the key is unknown."""
    k = str(key or "")
    if k.startswith("channel_") and len(k) > 8:
        return _words(k[8:])
    rec = next((p for p in profiles or [] if isinstance(p, dict) and str(p.get("id") or p.get("profile_id") or "") == k), None)
    if not rec:
        return None
    lab = " ".join(str(rec.get(x) or "") for x in ("label", "handle"))
    m = re.search(r"\bf(?:ace)?b(?:ook)?\s*(\d+)\b", lab, re.I) or re.search(r"\(\s*FB\s*(\d+)\s*\)", lab, re.I)
    if m:
        return f"Facebook {m.group(1)}"
    m = re.search(r"@([a-z0-9][a-z0-9._]{2,})", lab)
    if m:
        return "@" + m.group(1)
    m = re.match(r"\s*IG\s*\d+\s+([a-z0-9._]{3,})", str(rec.get("label") or ""))
    if m:
        return "@" + m.group(1)
    tail = re.split(r"\s+[—-]\s+", str(rec.get("label") or ""))[-1].strip()
    m = re.fullmatch(r"IG\s*(main|\d+)", tail, re.I)
    if m:
        return "Instagram " + m.group(1).lower()
    return tail or None


def carousel_names(doc: dict | None) -> dict:
    """Pure. Carousel cluster codes (CC4) -> the name carousel_clusters.json records ("Multi-photo dumps (4-7 slides)")."""
    return {str(k): str(v["name"]) for k, v in ((doc or {}).get("clusters") or {}).items() if isinstance(v, dict) and v.get("name")}


def names() -> dict:
    """{code: plain name} for the person looking now (viewer()): the desire word in a vertical's name is Vincent's only."""
    return names_for(viewer())


def names_for(person) -> dict:
    v, other = _names_both()
    return v if person == "Vincent" else other


def _names_both() -> tuple:
    now = time.time()
    with _LOCK:
        hit = _MEMO.get("n")
    if hit and now - hit[0] < TTL:
        return hit[1], hit[2]
    docs = []
    for f in ("cluster_choices.json", "auto_tests.json", "back_plan.json", "tests_board_cache.json"):
        try:
            docs.append(json.loads((STATE / f).read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    try:
        disc = (json.loads((STATE / "source_clusters.json").read_text(encoding="utf-8")) or {}).get("discovered") or {}
    except (OSError, ValueError):
        disc = {}
    v = names_from(docs, disc)
    try:
        v.update(carousel_names(json.loads((STATE / "carousel_clusters.json").read_text(encoding="utf-8"))))
    except (OSError, ValueError):
        pass
    vt_v, vt_o = {}, {}
    try:   # BIRTHGATE phase B: a vertical reads "format · desire · the bit" (core/verticals.display_name); C2 / C5 keep their ids
        import verticals as _VT
        vt_v = {k: _VT.display_name(k) for k in _VT.verticals()}
        vt_o = {k: _VT.display_name(k, desire=False) for k in _VT.verticals()}   # round 2: no desire word for anyone but Vincent
    except Exception:  # noqa: BLE001 - the recorded names stay
        pass
    try:   # tomorrow-1124: account codes (IG19) read as their handle
        import models as M
        v.update(account_names(M.accounts(M.load())))
    except Exception:  # noqa: BLE001
        pass
    other = {**v, **vt_o}
    v.update(vt_v)
    with _LOCK:
        _MEMO["n"] = (now, v, other)
    return v, other


_SUBS = [
    (r"\bPVR\b", "profile visits"),
    (r"\bUS (\d)", r"US viewers \1"),
    (r"\bS\d{1,2}\s+(?=[A-Z])", ""),
    (r"\s*\(full ladder ran\)", ""),
    (r"\bthe loop's order\b", "the order"),
    (r"\bStage A\b", "first test"),
    (r"\bUSR\b", "look"),
    (r"\bPOS-\d+\b", "her position"),
    (r"\bcamp_\d+\b", "the test"),
    (r"\(owner override\)", "(your call)"),
    (r"\bEC0*(\d+)\b", r"Reel \1"),
    (r"\bIG(\d+)\b", r"account \1"),
    (r"\bR-POST-GATE\b", "posting check"),
    (r"\bR-[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*\b", "the rule"),
    (r"(@([\w.]+))\s+\2\b", r"\1"),   # "@scarlett_2_rosie scarlett_2_rosie" reads once
    # BIRTHGATE phase B (Vincent Nov 30: "competitors call it verticals", "rename it to vertical"; rule R-VERTICAL): the level a person
    # reads is a vertical. Only the English word: cluster_id, cluster=C2, CLUSTER_CONFIRM and the ids stay (bots and pages parse them).
    (r"\bcluster famil(?:y|ies)\b", "vertical"),
    (r"\bClusters\b(?!=)", "Verticals"), (r"\bclusters\b(?!=)", "verticals"),
    (r"\bCluster\b(?!=)", "Vertical"), (r"\bcluster\b(?!=)", "vertical"),
]

TEXT_KEYS = ("title", "say", "default", "why", "window", "label", "sub", "value", "pr", "question", "if_nothing", "ready_face",
             "next", "note", "text", "rows", "name")


def _subs(t: str, nm: dict | None) -> str:
    if nm:
        t = re.sub(r"\b(V-\d+|N?C\d+|CC\d+|IG\d+)\b", lambda m: nm.get(m.group(1), m.group(1)), t)
    for a, b in _SUBS:
        t = re.sub(a, b, t)
    return t


def plain(text, nm: dict | None = None) -> str:
    """Pure. Jargon in a record's text -> plain words (numbers and their meaning kept); nm = cluster names for codes in the text."""
    return re.sub(r"\s{2,}", " ", _subs(str(text or ""), nm)).strip()


# hud-plain-1125 (Vincent: "fix" -- the HUD objective list still read "Start Stage A on NC8 or NC9"): the HUD feed and the HUD
# renderer use these. Links keep their codes (a page opens by them); everything else a person reads loses them.
_URL = re.compile(r"""(https?://[^\s"'<>]+)""")
HUD_KEYS = TEXT_KEYS + ("body", "line", "fix", "how", "handle", "target", "target_sub")


def plain_text(text, nm: dict | None = None) -> str:
    """Pure. plain(), but a URL inside the text stays exactly as written."""
    parts = _URL.split(str(text or ""))
    return re.sub(r"\s{2,}", " ", "".join(p if i % 2 else _subs(p, nm) for i, p in enumerate(parts))).strip()


def client_rules(nm: dict | None = None) -> dict:
    """The names and the word rules in a form the HUD renderer (JavaScript) applies the same way: replacements use $1, not \\1."""
    return {"names": dict(nm if nm is not None else names()),
            "subs": [[a, re.sub(r"\\(\d)", r"$\1", b)] for a, b in _SUBS]}


def api_get(person, nm: dict | None = None) -> tuple[dict, int]:
    """GET /api/plain/v1 (read-only): a signed-in person only (handles are not public)."""
    if not person:
        return {"ok": False, "error": "Sign in to hole.fm first."}, 401
    return {"ok": True, **client_rules(nm if nm is not None else names_for(person))}, 200


def reel_name(ec: str, nm: dict | None = None) -> str:
    """Pure. 'C2-PROD-20261027-EC14' -> 'Reel 14 · Familiar stranger or neighbor'."""
    m = re.match(r"^(V-\d+|N?C\d+)-.*?EC0*(\d+)", str(ec or ""))
    if not m:
        return "this Reel"
    n = (nm or {}).get(m.group(1))
    return f"Reel {m.group(2)}" + (f" · {n}" if n else "")


def plain_tree(d, nm: dict | None = None, keys=TEXT_KEYS):
    """Pure. A copy of a page's data where the words people read (keys) lose their codes; ids and keys stay (pages open by them)."""
    import copy
    out = copy.deepcopy(d)

    def walk(o):
        if isinstance(o, dict):
            for k, v in list(o.items()):
                if k in keys and isinstance(v, str):
                    o[k] = plain(v, nm)
                elif k in keys and isinstance(v, list) and all(isinstance(x, str) for x in v):
                    o[k] = [plain(x, nm) for x in v]
                elif k == "reels" and isinstance(v, list):
                    for r in v:
                        if isinstance(r, dict) and r.get("ec") and "label" in r:
                            r["label"] = reel_name(r["ec"], nm)
                    walk(v)
                else:
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(out)
    return out
