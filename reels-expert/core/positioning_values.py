"""positioning_values (poscards-1122, Task 8): new codebook values and new clusters are handled automatically.

Vincent Nov 22: "But i want automatic not me babysitting it" (values) and "Nah , the clustersis the same , it can make new colsuter
but check itself if its creating duplicates" (clusters). A whole new DIMENSION stays his: only core/rules_of_record.propose().

Store: state/positioning_values.json {"proposals": {id: {...}}, "second_reads": {id: {...}}, "events": [...], "checks": {...},
"shares": {...}} (one lock: state/.positioning_values.lock). Codebook writes go to state/positioning_codebook.json (+ codebook.md).

Decision rules (exact, plan Task 8):
  1 merge first: label + definition + must_see word overlap 0.5+ with an existing value (or the labels alone 0.5+), OR the second
    reader (CURRENT codebook, proposal hidden = the "blind" pass) picks one existing value for 2/3+ of the creators -> merge into it.
  2 add: 3+ creators each with 3+ cites from 2+ surfaces, AND the second reader's "shown" pass (the proposed entry shown) agrees on
    that value for 80%+ of the creators and at least 3 -> added PROVISIONAL with a full entry (definition, must_see, never, 2
    examples with stored frames; refused without all four).
  3 otherwise wait (the greyed pending column).
  4 provisional 30 days: agreement under 80% on 5+ reads (record_agreement: gold check, second reads) -> rollback (cards back to
    unclear / cant_tell, re-read due); 30 days without a rollback -> promoted to fixed.
  5 the second reader is a different agent from the proposer (request_id second-...).
  6 dim must be a codebook dimension or "cluster"; anything else is a rules-of-record change by Vincent.
Nothing is applied while auto_on(dim) is false (the rules R-POSITIONING-CODEBOOK / R-NEW-CLUSTERS-ONLY are promoted on Monday).
Every applied change is one event in the weekly digest; undo(event_id, "Vincent") reverses that one event.

CLI: python3 -m core.positioning_values [tick|show|digest [YYYY-Www]]"""
from __future__ import annotations

import copy
import fcntl
import json
import os
import re
import sys
import tempfile
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import positioning_codebook as PC  # noqa: E402

LIVE = not os.environ.get("POSITIONING_VALUES_FILE")      # tests point both files at a temp dir: no live card / cluster writes
STORE = Path(os.environ.get("POSITIONING_VALUES_FILE") or ROOT / "state" / "positioning_values.json")
BOOK_PATH = Path(os.environ.get("POSITIONING_CODEBOOK_FILE") or PC.PATH)
LOCK = STORE.parent / ".positioning_values.lock"
SWITCH = ROOT / "state" / "market_bot.json"   # "second_read_on": the Analyst's second-read wake rows (true at the Task 12 release)
ICT = timezone(timedelta(hours=7))
CLUSTER = "cluster"
MERGE_MIN = 0.5            # word overlap that makes a proposal the same as an existing value
BLIND_MERGE_NUM, BLIND_MERGE_DEN = 2, 3   # the blind pass names one existing value for 2/3+ of the creators -> merge
SHOWN_AGREE_PCT = 80       # the shown pass agrees on the new value for 80%+ of the creators (and at least auto_min_creators)
REVIEW_MIN_READS = 5       # a provisional value is judged on 5+ reads
RULE_CLUSTERS, RULE_CODEBOOK = "R-NEW-CLUSTERS-ONLY", "R-POSITIONING-CODEBOOK"
NEW_DIM = ("a new dimension is a rules-of-record change by Vincent (core/rules_of_record.propose); "
           "a bot may only flag one with evidence")
FRAME_SURFACES = ("reel", "grid", "pin")
KIND_OF = {"merge": "merged", "add": "added", "rollback": "rolled_back", "promote": "promoted"}
AUTO_ON_HOOK = None        # tests: fn(dim) -> bool
CARDS_HOOK = None          # tests: fn(dim, key) -> [handles] (cards set back to unclear)


# ------------------------------------------------------------------ small helpers
def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts(v) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _norm(v) -> str:
    return PC._norm(v)


def _h(v) -> str:
    return str(v or "").strip().lstrip("@").lower()


def _txt(v, n=300) -> str:
    return " ".join(str(v if v is not None else "").split())[:n]


def _list(v, n=5, m=200) -> list:
    if isinstance(v, str):
        v = [v]
    return [_txt(x, m) for x in (v or []) if _txt(x, m)][:n]


def week_of(t: datetime) -> str:
    y, w, _ = t.astimezone(ICT).isocalendar()
    return "%d-W%02d" % (y, w)


def _agent(by) -> str:
    """The agent family of a by / request id: 'market-worker-3' -> 'market'."""
    parts = [p for p in re.split(r"[^a-z]+", str(by or "").lower()) if p]
    return parts[0] if parts else ""


def _book() -> dict:
    return PC.load(BOOK_PATH)


def _rule(book: dict | None, name: str, default: int) -> int:
    try:
        return PC.rule(book if book is not None else _book(), name)
    except Exception:  # noqa: BLE001
        return default


def _surface(cite_id) -> str | None:
    s = str(cite_id or "").strip()
    if s == "bio" or s.startswith("bio:"):
        return "bio"
    m = re.match(r"^(reel|grid|pin|highlight|story):", s)
    return m.group(1) if m else None


def _cite_ids(creator: dict) -> list:
    out = []
    for c in (creator or {}).get("cites") or []:
        cid = str((c.get("id") if isinstance(c, dict) else c) or "").strip()
        if cid and cid not in out:
            out.append(cid)
    return out


def qualifies(creator: dict, book: dict | None = None) -> bool:
    """A creator counts toward the auto-add bar with 3+ cites from 2+ surfaces (the persona rule numbers)."""
    ids = _cite_ids(creator)
    surf = {_surface(i) for i in ids} - {None}
    return len(ids) >= _rule(book, "persona_min_cites", 3) and len(surf) >= _rule(book, "persona_min_surfaces", 2)


def _frames(creator: dict) -> list:
    return [i for i in _cite_ids(creator) if _surface(i) in FRAME_SURFACES]


def _card_value(card: dict, dim: str):
    if dim == "persona":
        return (card.get("persona") or {}).get("value")
    fb = card.get("face_body") or {}
    if dim in ("face", "build", "chest"):
        return (fb.get(dim) or {}).get("value")
    if dim in ("hair_colour", "hair_length"):
        return (fb.get("hair") or {}).get("colour" if dim == "hair_colour" else "length")
    return None


def _card_candidates(card: dict, dim: str) -> list:
    blk = card.get("persona") if dim == "persona" else ((card.get("face_body") or {}).get(dim) or {})
    return [_norm(x) for x in ((blk or {}).get("candidates") or [])]


# ------------------------------------------------------------------ store
def load_store() -> dict:
    try:
        st = json.loads(STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    if not isinstance(st, dict):
        st = {}
    st.setdefault("schema", "positioning-values.v1")
    for k in ("proposals", "second_reads", "checks"):
        st.setdefault(k, {})
    st.setdefault("events", [])
    return st


def _atomic(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.stem}-", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(obj, fh, indent=1, ensure_ascii=False)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _save_store(st: dict) -> None:
    st["events"] = st["events"][-500:]
    st["updated_at"] = _iso(_now())
    _atomic(STORE, st)


@contextmanager
def _lock():
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _save_book(book: dict) -> None:
    _atomic(BOOK_PATH, book)
    PC._BANNED = None
    if BOOK_PATH == PC.PATH:
        try:   # every playbook links codebook.md: re-render it on each change
            PC.write_md()
        except Exception:  # noqa: BLE001 - the JSON is the source; the .md is re-rendered on the next change or by hand
            pass


# ------------------------------------------------------------------ switches
def auto_on(dim: str) -> bool:
    """cluster: true only when the promoted R-NEW-CLUSTERS-ONLY value has auto_create true; other dims: true once the rule
    R-POSITIONING-CODEBOOK is promoted (in the table's rules, not pending)."""
    if AUTO_ON_HOOK:
        return bool(AUTO_ON_HOOK(dim))
    try:
        import rules_of_record as RR
        rules = {r.get("id"): r for r in ((RR.load() or {}).get("rules") or [])}
    except Exception:  # noqa: BLE001 - fails closed: nothing auto-applies
        return False
    if dim == CLUSTER:
        v = (rules.get(RULE_CLUSTERS) or {}).get("value")
        return isinstance(v, dict) and v.get("auto_create") is True
    return dim in PC.DIMS and RULE_CODEBOOK in rules


def second_read_on() -> bool:
    """state/market_bot.json "second_read_on" (default false): the Analyst's second-read wake rows start once its save tool
    (marketing_codebook_second_read_save, connector release Task 12) exists."""
    try:
        return json.loads(SWITCH.read_text(encoding="utf-8")).get("second_read_on", False) is True
    except Exception:  # noqa: BLE001
        return False


def _carousel_second_read_retired() -> bool:
    """In verticals mode, carousel clusters use carousel_birth + cc_dup_check_pure (core/carousel_labels) and never second_read."""
    try:
        import label_clusters as LC
        return LC._vt_mode() == "verticals"
    except Exception:  # noqa: BLE001
        return False


# ------------------------------------------------------------------ pure rules
def propose_check(dim: str, label: str) -> str:
    """-> the proposal key; raises PC.Refused (a new dimension, a banned word, a Format as a cluster, an always-allowed value)."""
    if dim != CLUSTER and dim not in PC.DIMS:
        raise PC.Refused(f"{dim!r} is not a codebook dimension: {NEW_DIM}")
    key = _norm(label)
    if len(key) < 3:
        raise PC.Refused("label: 3+ characters")
    if dim in PC.ALWAYS and key == PC.ALWAYS[dim]:
        raise PC.Refused(f"{key!r} is always allowed; it is never a new value")
    bad = PC.banned(label)
    if bad:
        raise PC.Refused(f"label holds banned word(s) {', '.join(bad)}: ethnicity, nationality and age are never a value")
    if PC.is_format(label):
        raise PC.Refused(f"{label!r} is a Format: a Format is never a cluster or a persona")
    return key


def merge_first_pure(prop: dict, book: dict) -> str | None:
    """The existing value a proposal duplicates (word overlap 0.5+ of label + definition + must_see, or of the labels alone)."""
    import market_bot as MB
    dim = prop.get("dim")
    if dim not in PC.DIMS:
        return None
    skip = set(prop.get("not_into") or [])   # an Undo of a merge keeps it apart from that value
    a_all = {"label": prop.get("label"), "description": " ".join([str(prop.get("definition") or "")] + list(prop.get("must_see") or []))}
    best = None
    for k, v in ((book.get("dims") or {}).get(dim) or {}).get("values", {}).items():
        if k == PC.ALWAYS[dim] or k in skip or (v or {}).get("state", "fixed") not in ("fixed", "provisional"):
            continue
        b_all = {"label": v.get("label"), "description": " ".join([str(v.get("definition") or "")] + list(v.get("must_see") or []))}
        s = max(MB.similarity({"label": prop.get("label")}, {"label": v.get("label")}), MB.similarity(a_all, b_all))
        if s >= MERGE_MIN and (best is None or s > best[1]):
            best = (k, s)
    return best[0] if best else None


def decide_pure(prop: dict, second: dict | None, book: dict, now: datetime) -> dict:
    """-> {"action": "merge", "into"} | {"action": "add", "key", "entry"} | {"action": "wait", "why"}."""
    dim = prop.get("dim")
    key = prop.get("key") or _norm(prop.get("label"))
    into = merge_first_pure(prop, book)
    if into:
        return {"action": "merge", "into": into}
    second = second or {}
    existing = PC.values(book, dim) - {PC.ALWAYS.get(dim)} - set(prop.get("not_into") or [])
    blind = (second.get("blind") or {}).get("answers") or []
    if blind:
        cnt: dict = {}
        for a in blind:
            v = _norm(a.get("value"))
            if v in existing:
                cnt[v] = cnt.get(v, 0) + 1
        top = max(cnt.items(), key=lambda x: (x[1], x[0]), default=None)
        if top and top[1] * BLIND_MERGE_DEN >= BLIND_MERGE_NUM * len(blind):
            return {"action": "merge", "into": top[0]}
    need = _rule(book, "auto_min_creators", 3)
    qual = [c for c in prop.get("creators") or [] if qualifies(c, book)]
    if len(qual) < need:
        return {"action": "wait", "why": f"{len(qual)} of {need} creators with {_rule(book, 'persona_min_cites', 3)}+ cites "
                                         f"from {_rule(book, 'persona_min_surfaces', 2)}+ surfaces"}
    if not blind:
        return {"action": "wait", "why": "waiting for the second blind reader (current codebook, proposal hidden)"}
    shown = (second.get("shown") or {}).get("answers") or []
    if not shown:
        return {"action": "wait", "why": "waiting for the second reader's pass with the proposed value shown"}
    agree = sum(1 for a in shown if _norm(a.get("value")) == key)
    n = max(len(shown), len(qual))
    if agree < need or agree * 100 < SHOWN_AGREE_PCT * n:
        return {"action": "wait", "why": f"second reader agrees on {agree} of {n} creators (needs {SHOWN_AGREE_PCT}%+ and {need}+)"}
    examples = [{"handle": "@" + _h(c.get("handle")), "frames": _frames(c)[:6]} for c in qual if _frames(c)][:2]
    miss = [f for f in ("definition", "must_see", "never") if not prop.get(f)] + (["2 examples with stored frames"] if len(examples) < 2 else [])
    if miss:
        return {"action": "wait", "why": "entry incomplete: " + ", ".join(miss)}
    entry = {"label": _txt(prop.get("label"), 80), "definition": _txt(prop.get("definition"), 400),
             "must_see": _list(prop.get("must_see")), "never": _list(prop.get("never")), "examples": examples,
             "state": "provisional", "until": _iso(now + timedelta(days=_rule(book, "provisional_days", 30))),
             "added_at": _iso(now), "proposal": prop.get("id"), "proposed_by": prop.get("by"),
             "second_reader": (second.get("shown") or {}).get("by")}
    return {"action": "add", "key": key, "entry": entry}


def review_pure(entry: dict, agree_pct: float | None, n: int, now: datetime) -> str:
    """"keep" | "promote" | "rollback" for one value. Only provisional values move."""
    if (entry or {}).get("state") != "provisional":
        return "keep"
    if agree_pct is not None and n >= REVIEW_MIN_READS and agree_pct < _rule(None, "gold_min_agree_pct", 80):
        return "rollback"
    until = _ts(entry.get("until"))
    if until and now >= until:
        return "promote"
    return "keep"


def second_read_check(prop: dict, *, by: str, request_id: str) -> None:
    if not str(request_id or "").startswith("second-"):
        raise PC.Refused("request_id must start with second- (the second reader's own id)")
    me = _agent(by)
    if not me:
        raise PC.Refused("by: name the second reader")
    proposers = {_agent(prop.get("by"))} | {_agent(x) for x in prop.get("bys") or []}
    if me in proposers:
        raise PC.Refused(f"the second reader must be a different agent from the proposer ({', '.join(sorted(proposers - {''}))})")


def rereads(store: dict, cards: dict) -> set:
    """Handles to re-read: cards whose block is unclear and that were named in an applied proposal (or list the value among
    their candidates), and cards using a rolled-back / undone value. A card saved after the event is not due again."""
    out = set()
    for ev in store.get("events") or []:
        kind, dim, val = ev.get("kind"), ev.get("dim"), ev.get("value")
        if dim not in PC.DIMS or kind not in ("added", "merged", "rolled_back", "undone"):
            continue
        named = {_h(x) for x in ev.get("cards") or []}
        at = _ts(ev.get("at"))
        for h, c in (cards or {}).items():
            if not isinstance(c, dict) or c.get("v") != 2:
                continue
            ca = _ts(c.get("at"))
            if at and ca and ca >= at:
                continue
            cur = _card_value(c, dim)
            if kind in ("added", "merged"):
                if cur == PC.ALWAYS[dim] and (_h(h) in named or val in _card_candidates(c, dim)):
                    out.add(_h(h))
            elif cur == val or _h(h) in named:
                out.add(_h(h))
    return out


def shares(cards: dict, book: dict | None = None) -> dict:
    """Share of v2 cards that could not be placed: persona unclear, face or build can't tell, persona pending (a proposal)."""
    v2 = [c for c in (cards or {}).values() if isinstance(c, dict) and c.get("v") == 2]
    n = len(v2)
    unc = sum(1 for c in v2 if _card_value(c, "persona") == "unclear")
    cant = sum(1 for c in v2 if "cant_tell" in (_card_value(c, "face"), _card_value(c, "build")))
    pend = sum(1 for c in v2 if _card_value(c, "persona") == "unclear" and ((c.get("persona") or {}).get("proposed")
                                                                          or _card_candidates(c, "persona")))
    pct = lambda x: round(100.0 * x / n, 1) if n else 0.0  # noqa: E731
    out = {"n": n, "unclear_pct": pct(unc), "cant_tell_pct": pct(cant), "pending_pct": pct(pend)}
    top = max(out["unclear_pct"], out["cant_tell_pct"], out["pending_pct"])
    if n < _rule(book, "alarm_min_cards", 20):
        out["level"] = "green"
    elif top >= _rule(book, "alarm_red_pct", 40):
        out["level"] = "red"
    elif top >= _rule(book, "alarm_yellow_pct", 25):
        out["level"] = "yellow"
    else:
        out["level"] = "green"
    return out


def _line_text(ev: dict) -> str:
    dim, val = ev.get("dim"), ev.get("label") or ev.get("value")
    k = ev.get("kind")
    if k == "added":
        return f"New {dim} '{val}' added (provisional) from {len(ev.get('cards') or [])} creators"
    if k == "merged":
        return f"Proposed {dim} '{val}' merged into '{ev.get('into')}' (same value)"
    if k == "rolled_back":
        return f"{dim} '{val}' rolled back (second reads disagreed); {len(ev.get('cards') or [])} cards re-read"
    if k == "promoted":
        return f"{dim} '{val}' kept: provisional -> fixed after 30 days"
    if k == "undone":
        return f"Undo by {ev.get('by')}: {ev.get('of_kind')} {dim} '{val}'"
    return f"{k} {dim} '{val}'"


def digest_pure(store: dict, week: str) -> list:
    out = []
    for ev in store.get("events") or []:
        at = _ts(ev.get("at"))
        if not at or week_of(at) != week:
            continue
        out.append({"event_id": ev.get("id"), "at": ev.get("at"), "kind": ev.get("kind"), "dim": ev.get("dim"),
                    "value": ev.get("value"), "into": ev.get("into"), "text": _line_text(ev),
                    "undo": ev.get("kind") in ("added", "merged", "rolled_back", "promoted") and not ev.get("undone")})
    return out


def look_clean(look: dict, book: dict | None = None) -> dict:
    """Our model's look (market_supply.look_save): codebook keys only; ethnicity / race / age / nationality refused."""
    if not isinstance(look, dict):
        raise PC.Refused("look must be an object")
    book = book or _book()
    bad = [k for k in look if k in PC.NEVER_DIMS]
    if bad:
        raise PC.Refused(f"{', '.join(bad)} refused: ethnicity, nationality and age are never read or written")
    unknown = [k for k in look if k not in PC.DIMS]
    if unknown:
        raise PC.Refused(f"unknown look field(s) {', '.join(unknown)}; allowed: {', '.join(PC.DIMS)}")
    return {k: PC.check_value(book, k, v) for k, v in look.items() if v not in (None, "")}


def check_read_persona(text, book: dict | None = None) -> str:
    """A competitor read's pos.persona: empty, or a codebook persona key / label -> that value's label."""
    if not _txt(text):
        return ""
    book = book or _book()
    key = PC.check_value(book, "persona", text)
    return str(book["dims"]["persona"]["values"][key].get("label") or key)


# ------------------------------------------------------------------ live: proposals
def _add_creator(st: dict, dim, label, definition, must_see, never, creator, by, request_id, now) -> dict:
    key = propose_check(dim, label)
    for t in [definition] + list(must_see or []) + list(never or []):
        bad = PC.banned(t)
        if bad:
            raise PC.Refused(f"banned word(s) {', '.join(bad)} in the proposed entry")
    pid = f"{dim}:{key}"
    p = st["proposals"].setdefault(pid, {"id": pid, "dim": dim, "key": key, "label": _txt(label, 80), "definition": "",
                                         "must_see": [], "never": [], "creators": [], "by": _txt(by, 80), "bys": [],
                                         "request_ids": [], "at": _iso(now), "state": "open"})
    for f, v in (("definition", _txt(definition, 400)), ("must_see", _list(must_see)), ("never", _list(never))):
        if v and not p.get(f):
            p[f] = v
    if by and _txt(by, 80) not in p["bys"]:
        p["bys"].append(_txt(by, 80))
    if request_id and request_id not in p["request_ids"]:
        p["request_ids"] = (p["request_ids"] + [_txt(request_id, 90)])[-30:]
    c = creator or {}
    h = _h(c.get("handle"))
    if h:
        row = {"handle": "@" + h, "cites": [{"id": i} for i in _cite_ids(c)][:12], "at": _iso(now), "by": _txt(by, 80)}
        p["creators"] = [x for x in p["creators"] if _h(x.get("handle")) != h] + [row]
    p["updated_at"] = _iso(now)
    return p


def propose(dim: str, label: str, definition: str = "", must_see=(), never=(), creator: dict | None = None, *, by: str,
            request_id: str = "", now: datetime | None = None) -> dict:
    """One proposal per normalised label; creators accumulate (creator = {"handle", "cites": [...]}). An existing value is not a
    proposal ({"existing": key}). Clusters are never proposed here: they come from the Analyst pipeline's Reel labels."""
    now = now or _now()
    if dim == CLUSTER:
        raise PC.Refused("new clusters come from the Analyst pipeline's Reel labels: flag the Reels as outside_patterns on the card")
    propose_check(dim, label)
    try:
        return {"existing": PC.check_value(_book(), dim, label)}
    except PC.Refused:
        pass
    with _lock():
        st = load_store()
        p = _add_creator(st, dim, label, definition, must_see, never, creator, by, request_id, now)
        _save_store(st)
    _decide_apply(p["id"], now)
    return copy.deepcopy(load_store()["proposals"].get(p["id"]) or p)


def needs_second_read(store: dict, book: dict | None = None) -> list:
    """What the second reader owes: per proposal its blind pass, then its shown pass; per cluster group its blind same-as read."""
    book = book or _book()
    out = []
    for pid, p in sorted((store.get("proposals") or {}).items()):
        if p.get("state") != "open" or p.get("dim") not in PC.DIMS or merge_first_pure(p, book):
            continue
        qual = [c for c in p.get("creators") or [] if qualifies(c, book)]
        if len(qual) < _rule(book, "auto_min_creators", 3):
            continue
        sr = (store.get("second_reads") or {}).get(pid) or {}
        handles = [c["handle"] for c in qual]
        if not sr.get("blind"):
            out.append({"id": pid, "dim": p["dim"], "stage": "blind", "handles": handles, "proposer": p.get("by")})
        elif not sr.get("shown") and decide_pure(p, sr, book, _now()).get("action") == "wait":
            out.append({"id": pid, "dim": p["dim"], "stage": "shown", "handles": handles, "proposer": p.get("by"), "key": p["key"],
                        "label": p.get("label"), "definition": p.get("definition"), "must_see": p.get("must_see"),
                        "never": p.get("never")})
    car_ret = _carousel_second_read_retired()
    for rid, r in sorted((store.get("second_reads") or {}).items()):
        if rid.startswith(CLUSTER + ":") and not r.get("answer") and not r.get("retired"):
            if car_ret and rid.startswith(CLUSTER + ":carousel:"):
                continue
            q = r.get("request") or {}
            out.append({"id": rid, "dim": CLUSTER, "stage": CLUSTER, "codes": q.get("codes") or [], "handles": q.get("handles") or [],
                        "dna": q.get("dna") or {}, "proposer": r.get("by")})
    return out


def second_read(dim: str, key: str, payload: dict) -> dict | None:
    """label_clusters: ask the second blind reader whether a group is an existing cluster. -> {"same_as": id | "none", "by"} once
    answered, else None (the request is filed; the Analyst gets a wake row once second_read_on is true)."""
    if dim != CLUSTER:
        raise PC.Refused("only cluster groups ask for a second read this way; values go through propose()")
    rid = f"{CLUSTER}:{_txt(key, 120)}"
    with _lock():
        st = load_store()
        r = st["second_reads"].get(rid)
        if not r:
            pl = payload or {}
            r = st["second_reads"][rid] = {
                "request": {"codes": [str(c) for c in pl.get("codes") or []][:30], "handles": [str(h) for h in pl.get("handles") or []][:20],
                            "dna": {k: _txt(v, 220) for k, v in (pl.get("dna") or {}).items()}},
                # the Gemini check's own answer is kept for the record and never shown to the blind reader
                "hidden": {"name": _txt(pl.get("name"), 120), "dna": {k: _txt(v, 220) for k, v in (pl.get("proposed_dna") or {}).items()}},
                "by": "label-clusters", "at": _iso(_now())}
            _save_store(st)
    a = r.get("answer")
    return {"same_as": a["same_as"], "by": a.get("by")} if a else None


def second_read_save(prop_id: str, answers: list, *, by: str, request_id: str, now: datetime | None = None) -> dict:
    """The second reader's answers. A value proposal: first the blind pass (current codebook values only), then the shown pass
    (the proposed key allowed too); answers = [{"handle", "value"}], one per creator. A cluster group: [{"same_as": id | "none"}]."""
    now = now or _now()
    if not isinstance(answers, list) or not answers:
        raise PC.Refused("answers: a list")
    with _lock():
        st = load_store()
        if str(prop_id).startswith(CLUSTER + ":"):
            r = st["second_reads"].get(prop_id)
            if not r:
                raise PC.Refused(f"{prop_id}: no second read was asked for")
            second_read_check({"by": r.get("by")}, by=by, request_id=request_id)
            a = answers[0] if isinstance(answers[0], dict) else {}
            same = _txt(a.get("same_as") or a.get("value"), 20)
            same = "none" if same.lower() == "none" else same.upper()
            if not same:
                raise PC.Refused("answer same_as: an existing cluster id or none")
            r["answer"] = {"same_as": same, "by": _txt(by, 80), "request_id": _txt(request_id, 90), "at": _iso(now)}
            _save_store(st)
            return {"saved": True, "id": prop_id, "answer": r["answer"]}
        p = st["proposals"].get(prop_id)
        if not p:
            raise PC.Refused(f"{prop_id}: no such proposal")
        if p.get("state") != "open":
            raise PC.Refused(f"{prop_id} is already {p.get('state')}")
        second_read_check(p, by=by, request_id=request_id)
        book = _book()
        qual = {_h(c["handle"]) for c in p.get("creators") or [] if qualifies(c, book)}
        if len(qual) < _rule(book, "auto_min_creators", 3):
            raise PC.Refused("not enough creators for a second read yet")
        sr = st["second_reads"].setdefault(prop_id, {})
        stage = "blind" if not sr.get("blind") else "shown" if not sr.get("shown") else None
        if not stage:
            raise PC.Refused("both passes are saved")
        clean = {}
        for a in answers:
            h = _h((a or {}).get("handle"))
            if h not in qual:
                raise PC.Refused(f"@{h}: not one of the creators of this proposal ({', '.join('@' + x for x in sorted(qual))})")
            v = (a or {}).get("value")
            clean[h] = p["key"] if stage == "shown" and _norm(v) == p["key"] else PC.check_value(book, p["dim"], v)
        miss = qual - set(clean)
        if miss:
            raise PC.Refused("answer every creator: missing " + ", ".join("@" + x for x in sorted(miss)))
        sr[stage] = {"by": _txt(by, 80), "request_id": _txt(request_id, 90), "at": _iso(now),
                     "answers": [{"handle": "@" + h, "value": v} for h, v in sorted(clean.items())]}
        _save_store(st)
    d, applied = _decide_apply(prop_id, now)
    return {"saved": True, "stage": stage, "decision": d, "applied": applied}


def record_agreement(dim: str, value: str, agree: bool, *, by: str = "", now: datetime | None = None) -> None:
    """One check of a value (the monthly gold check or a second read): did a second reader land on the same value?"""
    with _lock():
        st = load_store()
        rows = st["checks"].setdefault(f"{dim}:{_norm(value)}", [])
        rows.append({"at": _iso(now or _now()), "agree": bool(agree), "by": _txt(by, 80)})
        st["checks"][f"{dim}:{_norm(value)}"] = rows[-50:]
        _save_store(st)


def _agreement(st: dict, dim: str, key: str, since: str | None) -> tuple[float | None, int]:
    s = _ts(since)
    rows = [r for r in st["checks"].get(f"{dim}:{key}") or [] if not s or (_ts(r.get("at")) or s) >= s]
    return (round(100.0 * sum(1 for r in rows if r.get("agree")) / len(rows), 1) if rows else None), len(rows)


# ------------------------------------------------------------------ live: apply / review / undo
def _unset_cards(dim: str, key: str, why: str) -> list:
    """Cards using a removed value go back to unclear / cant_tell for that block (the map drops them the same build)."""
    if CARDS_HOOK:
        return list(CARDS_HOOK(dim, key) or [])
    if not LIVE:
        return []
    import market_desire as MD
    if not MD.readable():
        return []
    out = []
    with MD._flock():
        d = MD.load()
        for h, c in ((d.get("market") or {}).get("cards") or {}).items():
            if not isinstance(c, dict) or c.get("v") != 2 or _card_value(c, dim) != key:
                continue
            if dim == "persona":
                c["persona"] = dict(c.get("persona") or {}, value=PC.ALWAYS[dim], cites=[])
            elif dim in ("hair_colour", "hair_length"):
                hair = c.setdefault("face_body", {}).setdefault("hair", {})
                hair["colour" if dim == "hair_colour" else "length"] = PC.ALWAYS[dim]
            else:
                c.setdefault("face_body", {})[dim] = {"value": PC.ALWAYS[dim], "cites": []}
            ck = c.setdefault("checks", {})
            ck["counted"] = False
            ck["why_not"] = list(ck.get("why_not") or []) + [why]
            out.append("@" + _h(h))
        if out:
            d.setdefault("history", []).append({"at": _iso(_now()), "event": "codebook_value_removed", "dim": dim, "value": key,
                                                "cards": out, "by": "positioning_values"})
            MD._dump(d)
    return out


def _event(kind: str, dim: str, value: str, now: datetime, **kw) -> dict:
    return dict({"id": "e" + uuid.uuid4().hex[:10], "at": _iso(now), "kind": kind, "dim": dim, "value": value}, **kw)


def apply(decision: dict, prop: dict, now: datetime, *, store: dict | None = None) -> dict:
    """Applies one decision (merge / add / rollback / promote) and logs one event. With store: inside the caller's lock."""
    own = store is None
    if own:
        with _lock():
            st = load_store()
            ev = apply(decision, prop, now, store=st)
            _save_store(st)
        return ev
    st = store
    act = decision.get("action")
    dim = prop.get("dim")
    key = decision.get("key") or prop.get("key") or _norm(prop.get("label"))
    handles = sorted({"@" + _h(c.get("handle")) for c in prop.get("creators") or [] if c.get("handle")})
    if act == "merge":
        ev = _event("merged", dim, key, now, into=decision.get("into"), cards=handles, proposal=prop.get("id"), label=prop.get("label"))
        if prop.get("id") in st["proposals"]:
            st["proposals"][prop["id"]].update(state="merged", into=decision.get("into"), decided_at=_iso(now), event=ev["id"])
    elif act == "add":
        book = _book()
        vals = book["dims"][dim]["values"]
        before = copy.deepcopy(vals.get(key))
        vals[key] = dict(decision["entry"])
        book["version"] = int(book.get("version") or 0) + 1
        _save_book(book)
        ev = _event("added", dim, key, now, cards=handles, proposal=prop.get("id"), label=decision["entry"].get("label"),
                    before=before, until=decision["entry"].get("until"))
        if prop.get("id") in st["proposals"]:
            st["proposals"][prop["id"]].update(state="added", decided_at=_iso(now), event=ev["id"])
    elif act in ("rollback", "promote"):
        book = _book()
        entry = book["dims"][dim]["values"].get(key)
        if not entry:
            raise PC.Refused(f"{dim} {key!r} is not in the codebook")
        before = copy.deepcopy(entry)
        if act == "promote":
            entry.update(state="fixed", promoted_at=_iso(now))
            cards = []
        else:
            entry.update(state="rolled_back", rolled_back_at=_iso(now))
        book["version"] = int(book.get("version") or 0) + 1
        _save_book(book)
        if act == "rollback":
            cards = _unset_cards(dim, key, f"{dim} '{key}' rolled back from the codebook")
        ev = _event(KIND_OF[act], dim, key, now, cards=cards, label=entry.get("label"), before=before)
    else:
        raise PC.Refused(f"nothing to apply for action {act!r}")
    st["events"].append(ev)
    return ev


def _decide_apply(pid: str, now: datetime) -> tuple[dict, bool]:
    with _lock():
        st = load_store()
        p = st["proposals"].get(pid)
        if not p or p.get("state") != "open":
            return {"action": "wait", "why": "closed"}, False
        d = decide_pure(p, st["second_reads"].get(pid), _book(), now)
        p["last_decision"] = dict(d, at=_iso(now)) if d["action"] == "wait" else {"action": d["action"], "at": _iso(now),
                                                                                    "into": d.get("into")}
        applied = False
        if d["action"] in ("merge", "add"):
            if auto_on(p["dim"]):
                apply(d, p, now, store=st)
                applied = True
            else:
                p["last_decision"]["held"] = f"waits for the promoted rule {RULE_CODEBOOK} (Monday window)"
        _save_store(st)
    return d, applied


def log_event(kind: str, dim: str, value: str, *, cards=(), note: str = "", now: datetime | None = None) -> dict:
    """label_clusters: a created cluster is one digest line (Undo archives it)."""
    with _lock():
        st = load_store()
        ev = _event(kind, dim, value, now or _now(), cards=list(cards)[:20], label=_txt(note, 120) or value)
        st["events"].append(ev)
        _save_store(st)
    return ev


def _cluster_set(cid: str, *, promote: bool, now: datetime, who: str) -> None:
    if PC.CC_RE.match(str(cid or "").upper()):   # poscards-1122 T13: a carousel cluster lives in Elle's carousel registry
        import carousel_plan as CP
        CP.cc_set_state(cid, promote=promote, now=now, who=who)
        return
    import source_video_fit as SVF
    cs = SVF.cluster_state()
    row = cs["discovered"].get(cid)
    if not isinstance(row, dict):
        raise PC.Refused(f"{cid}: not a discovered cluster")
    if promote:
        row.update(state="live", provisional=False, promoted_at=_iso(now))
    else:
        row.update(state="rolled_back", live=False, rolled_back_at=_iso(now))
        cs["archived"][cid] = {"at": _iso(now), "by": who, "why": "provisional cluster undone / rolled back (positioning_values)"}
    SVF._dump(SVF.CLUSTERS, cs)
    try:
        SVF._log_cluster(f"{'PROMOTE' if promote else 'ROLLBACK'} {cid} by {who} (positioning_values)")
    except Exception:  # noqa: BLE001
        pass


def undo(event_id: str, person: str, now: datetime | None = None) -> dict:
    """Vincent only: reverses ONE event (its value goes back to how it was before it; cards using it are re-read)."""
    if _norm(person) != "vincent":
        raise PermissionError("Undo is Vincent's only")
    now = now or _now()
    with _lock():
        st = load_store()
        ev = next((e for e in st["events"] if e.get("id") == event_id), None)
        if not ev:
            raise PC.Refused(f"{event_id}: no such event")
        if ev.get("undone") or ev.get("kind") == "undone":
            raise PC.Refused(f"{event_id} cannot be undone (already undone or an Undo itself)")
        dim, key, kind = ev.get("dim"), ev.get("value"), ev.get("kind")
        cards = []
        if dim == CLUSTER:
            if kind not in ("added", "promoted"):
                raise PC.Refused(f"nothing to undo for a cluster {kind}")
            if LIVE:
                _cluster_set(key, promote=False, now=now, who="Vincent (digest Undo)")
        elif kind == "merged":
            p = st["proposals"].get(ev.get("proposal") or "")
            if p:
                p.update(state="open", not_into=sorted(set(p.get("not_into") or []) | {ev.get("into")}))
                st["second_reads"].pop(p["id"], None)
        else:
            book = _book()
            vals = book["dims"][dim]["values"]
            if kind == "added":
                vals[key] = dict(vals.get(key) or {}, state="undone", undone_at=_iso(now))
                p = st["proposals"].get(ev.get("proposal") or "")
                if p:
                    p.update(state="undone")   # never re-added automatically
            elif kind == "rolled_back":
                vals[key] = dict(ev.get("before") or vals.get(key) or {}, state="provisional",
                                 until=_iso(now + timedelta(days=_rule(book, "provisional_days", 30))))
                st["checks"].pop(f"{dim}:{key}", None)
            elif kind == "promoted":
                vals[key] = dict(vals.get(key) or {}, state="provisional",
                                 until=_iso(now + timedelta(days=_rule(book, "provisional_days", 30))))
            book["version"] = int(book.get("version") or 0) + 1
            _save_book(book)
            if kind == "added":
                cards = _unset_cards(dim, key, f"{dim} '{key}' undone by Vincent")
        ev["undone"] = {"by": "Vincent", "at": _iso(now)}
        st["events"].append(_event("undone", dim, key, now, of=event_id, of_kind=kind, by="Vincent", cards=cards,
                                   label=ev.get("label")))
        _save_store(st)
    return {"undone": event_id, "kind": kind, "dim": dim, "value": key}


def _ingest_cards(st: dict, cards: dict, now: datetime) -> None:
    """persona.proposed left on saved cards (e.g. the write worker could not reach this store) becomes a proposal row."""
    for h, c in (cards or {}).items():
        if not isinstance(c, dict) or c.get("v") != 2:
            continue
        per = c.get("persona") or {}
        prop = per.get("proposed")
        if not isinstance(prop, dict) or per.get("value") != "unclear" or not prop.get("label"):
            continue
        pid = f"persona:{_norm(prop['label'])}"
        if any(_h(x.get("handle")) == _h(h) for x in (st["proposals"].get(pid) or {}).get("creators") or []):
            continue
        try:
            PC.check_value(_book(), "persona", prop["label"])
            continue   # already a value: nothing to propose
        except PC.Refused:
            pass
        try:
            _add_creator(st, "persona", prop["label"], prop.get("definition"), prop.get("must_see"), prop.get("never"),
                         {"handle": "@" + _h(h), "cites": per.get("cites") or []}, c.get("by") or "market",
                         c.get("request_id") or "", now)
        except PC.Refused:
            continue


def tick(now: datetime | None = None, cards: dict | None = None) -> dict:
    """The periodic pass (market_bot.due): pick up card proposals, decide open proposals, review provisional values and
    clusters, store the placement shares for the codebook_gap box."""
    now = now or _now()
    out = {"decided": [], "reviewed": [], "clusters": []}
    with _lock():
        st = load_store()
        if cards is not None:
            _ingest_cards(st, cards, now)
            st["shares"] = dict(shares(cards, _book()), at=_iso(now))
        _save_store(st)
        open_ids = [pid for pid, p in st["proposals"].items() if p.get("state") == "open"]
    for pid in open_ids:
        d, applied = _decide_apply(pid, now)
        if d["action"] != "wait":
            out["decided"].append({"id": pid, "action": d["action"], "applied": applied})
    book = _book()
    for dim in PC.DIMS:
        for key, e in (book["dims"][dim]["values"] or {}).items():
            if (e or {}).get("state") != "provisional":
                continue
            st = load_store()
            pct, n = _agreement(st, dim, key, e.get("added_at"))
            r = review_pure(e, pct, n, now)
            if r != "keep" and auto_on(dim):
                apply({"action": r, "key": key}, {"dim": dim, "key": key, "label": e.get("label")}, now)
                out["reviewed"].append({"dim": dim, "value": key, "result": r})
    if LIVE and auto_on(CLUSTER):
        try:
            import source_video_fit as SVF
            for cid, row in (SVF.cluster_state().get("discovered") or {}).items():
                until = _ts((row or {}).get("provisional_until"))
                if (row or {}).get("state") == "provisional" and row.get("live") is not False and until and now >= until:
                    _cluster_set(cid, promote=True, now=now, who="positioning_values (30 days, no rollback)")
                    log_event("promoted", CLUSTER, cid, note=str(row.get("name") or cid), now=now)
                    out["clusters"].append(cid)
        except Exception as e:  # noqa: BLE001
            out["cluster_error"] = f"{type(e).__name__}: {str(e)[:120]}"
        try:   # poscards-1122 T13: provisional carousel clusters (CC) the same way
            import carousel_plan as CP
            reg = CP.load_registry()
            for cid in CP.cc_due_promotions(reg, now):
                _cluster_set(cid, promote=True, now=now, who="positioning_values (30 days, no rollback)")
                log_event("promoted", CLUSTER, cid, note=str((reg["clusters"].get(cid) or {}).get("name") or cid), now=now)
                out["clusters"].append(cid)
        except Exception as e:  # noqa: BLE001
            out["carousel_cluster_error"] = f"{type(e).__name__}: {str(e)[:120]}"
    return out


# ------------------------------------------------------------------ digest, wake rows, API
def digest(week: str | None = None) -> list:
    return digest_pure(load_store(), week or week_of(_now()))


def api_digest(week: str | None = None) -> dict:
    """GET /api/market/v1/digest"""
    wk = week or week_of(_now())
    st = load_store()
    return {"week": wk, "lines": digest_pure(st, wk), "pending": [
        {"id": p["id"], "dim": p["dim"], "label": p.get("label"), "creators": len(p.get("creators") or []),
         "why": (p.get("last_decision") or {}).get("why") or (p.get("last_decision") or {}).get("held")}
        for p in st["proposals"].values() if p.get("state") == "open"], "shares": st.get("shares")}


def api_undo(person: str, body: dict) -> dict:
    """POST /api/market/v1/digest/undo {event_id} (Vincent only)."""
    return undo(str((body or {}).get("event_id") or ""), person)


def wake_rows(now: datetime | None = None) -> list:
    """One Analyst wake row per pending second read (off until second_read_on)."""
    if not second_read_on():
        return []
    now = now or _now()
    rows = []
    for x in needs_second_read(load_store())[:10]:
        if x["stage"] == CLUSTER:
            note = (f"Second blind read, cluster group {x['id']}: Reels {', '.join(x['codes'][:6])}. Is it an existing cluster? "
                    "marketing_codebook_second_read_save same_as id or none, request_id second-...")
        elif x["stage"] == "blind":
            note = (f"Second blind read {x['id']}: read {', '.join(x['handles'][:5])} with the CURRENT codebook (codebook.md), "
                    "one value each; marketing_codebook_second_read_save, request_id second-...")
        else:
            note = (f"Second read (shown) {x['id']}: proposed '{x.get('label')}'. Does it fit {', '.join(x['handles'][:5])}? "
                    "marketing_codebook_second_read_save, request_id second-...")
        rows.append({"key": f"codebook:second:{x['id']}:{x['stage']}", "bot": "analyst", "event": "codebook_second_read",
                     "kind": "routine", "ref": x["id"], "test_id": None, "account": "the market", "cluster": "",
                     "due": now.astimezone(ICT).date().isoformat(), "gone_means": "done", "note": note[:200]})
    return rows


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "show"
    if cmd == "tick":
        print(json.dumps(tick(), indent=1, default=str))
    elif cmd == "digest":
        print(json.dumps(digest(sys.argv[2] if len(sys.argv) > 2 else None), indent=1, ensure_ascii=False))
    else:
        st = load_store()
        print(json.dumps({"proposals": {k: {"state": v.get("state"), "creators": len(v.get("creators") or [])}
                                        for k, v in st["proposals"].items()}, "events": len(st["events"]),
                          "second_reads": len(st["second_reads"]), "shares": st.get("shares"),
                          "auto_on": {d: auto_on(d) for d in ("persona", CLUSTER)}}, indent=1))
