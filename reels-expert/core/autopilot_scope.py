"""ap1128 Task 3.1: the autopilot scope, per model and per stage: manual | shadow | auto.

  STAGES                              the eight stages of a model's road
  mode_for(model, stage) -> mode      what the hourly run may do for this model at this stage
  set_mode(model, stage, mode, by, override=None)   Vincent only; anyone else raises
  snapshot() -> dict                  the whole scope for state/autopilot_effective.json (that file is autoloop's; this module
                                      never writes it) and for the wake payload

Not wired yet: core/autoloop.py (rule-guarded) does not read this file today, so nothing here changes what the machine does.
The global autoloop mode stays the master: off stops everything, whatever this file says (the caller combines them).

Rules (tests/test_autopilot_scope_1128.py breaks each once):
 C1 nothing stored = exactly today: qualification, stage_a and review = auto (passed Reels already post with nobody looking);
    every other stage = manual. ap1129 D4: this holds for the models on record before Nov 29 (M1, M2); a model added after
    that starts on auto for every stage except scale (tests/test_d4_new_model_auto_1129.py)
 C2 an unknown model (not in state/models.json, or that file unreadable) or an unknown stage is always manual
 C3 only "Vincent" may set a mode; anyone else raises PermissionError and nothing is written
 C4 a stage may be set to auto only if autopilot_shadow.ready(model, stage) or an override reason is given; the reason is kept
 C5 a stored mode that is not one of the three reads as manual, and a half-written or unreadable file reads as manual for
    every stage (it never falls back to the auto defaults); the next write keeps the broken file aside
 C6 writes are atomic; setting the same mode twice changes nothing
State: state/autopilot_scope.json = {"v": 1, "models": {model: {stage: {mode, by, at, override?}}}, "log": [...]}.
Paths follow AUTOPILOT_SCOPE_STATE_DIR (tests use temp dirs)."""
from __future__ import annotations

import fcntl
import json
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = Path(os.environ.get("AUTOPILOT_SCOPE_STATE_DIR") or ROOT / "state")
STAGES = ("qualification", "stage_a", "look", "profile", "production", "review", "sourcing", "scale")
MODES = ("manual", "shadow", "auto")
OWNER = "Vincent"
DEFAULTS = {s: ("auto" if s in ("qualification", "stage_a", "review") else "manual") for s in STAGES}
# ap1129 D4 (Vincent Nov 29): "a new model DEFAULTS TO AUTO for every step that can be auto for a live model today". Scale stays
# manual (standing owner rule: scaling is Vincent's call). The models on record when he decided keep the defaults above
# exactly (Scarlett M1, Vivian M2: nothing is stored for them, so changing DEFAULTS would have changed them). A stored cell
# always wins; set_mode (Vincent only) changes any cell of any model as before.
ALWAYS_MANUAL = ("scale",)
NEW_MODEL_DEFAULTS = {s: ("manual" if s in ALWAYS_MANUAL else "auto") for s in STAGES}
MODELS_BEFORE_D4 = ("M1", "M2")


def defaults_for(model) -> dict:
    """The nothing-stored modes of one model: today's DEFAULTS for the models on record before the Nov 29 decision, else the
    new-model defaults (auto everywhere but scale)."""
    return DEFAULTS if str(model or "") in MODELS_BEFORE_D4 else NEW_MODEL_DEFAULTS
LOG_MAX = 200


def _file() -> Path:
    return STATE / "autopilot_scope.json"


def _models_file() -> Path:
    return STATE / "models.json"


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _known_models() -> set:
    """The models on record (core/models.py owns the file; read only). Unreadable = none known = everything manual."""
    d = _json(_models_file())
    m = d.get("models") if isinstance(d, dict) else None
    return {str(k) for k in m} if isinstance(m, dict) else set()


def _read() -> tuple:
    d = _json(_file()) if _file().exists() else {"v": 1, "models": {}, "log": []}
    if not isinstance(d, dict) or not isinstance(d.get("models"), dict):
        return {"v": 1, "models": {}, "log": []}, _file().exists()
    d.setdefault("log", [])
    return d, False


def _write(d: dict, broken: bool) -> None:
    p = _file()
    p.parent.mkdir(parents=True, exist_ok=True)
    if broken and p.exists():
        os.replace(p, p.with_name(f"{p.name}.broken-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}"))
    tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(d, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(tmp, p)


@contextmanager
def _locked():
    STATE.mkdir(parents=True, exist_ok=True)
    with open(STATE / ".autopilot_scope.lock", "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _mode(stored: dict, model: str, stage: str, broken: bool = False) -> str:
    if broken:   # a file we cannot read never falls back to the auto defaults
        return "manual"
    cell = ((stored.get("models") or {}).get(model) or {}).get(stage)
    if isinstance(cell, dict) and "mode" in cell:
        return cell["mode"] if cell["mode"] in MODES else "manual"
    if cell is not None:   # anything else stored for the cell is not a setting: manual, never a fall-back to an auto default
        return "manual"
    return defaults_for(model)[stage]


def mode_for(model, stage) -> str:
    model, stage = str(model or ""), str(stage or "")
    if stage not in STAGES or not model or model not in _known_models():
        return "manual"
    stored, broken = _read()
    return _mode(stored, model, stage, broken)


def set_mode(model, stage, mode, by, override=None) -> dict:
    """Vincent sets one cell. auto needs shadow readiness or his written reason. Returns the cell."""
    if by != OWNER:
        raise PermissionError(f"autopilot_scope.set_mode: only {OWNER} sets the autopilot scope (asked by {by!r})")
    model, stage = str(model or ""), str(stage or "")
    if stage not in STAGES:
        raise ValueError(f"autopilot_scope.set_mode: unknown stage {stage!r}")
    if mode not in MODES:
        raise ValueError(f"autopilot_scope.set_mode: mode must be one of {MODES}")
    if model not in _known_models():
        raise ValueError(f"autopilot_scope.set_mode: unknown model {model!r}")
    reason = str(override or "").strip()
    if mode == "auto" and not reason:
        import autopilot_shadow as SH
        if not SH.ready(model, stage):
            raise ValueError(f"autopilot_scope.set_mode: {model} {stage} has not been shadowed long enough "
                             f"({SH.READY_DAYS} days and {SH.READY_DECISIONS} decisions); give an override reason to set auto anyway")
    with _locked():
        d, broken = _read()
        was = _mode(d, model, stage)
        cell = ((d["models"].get(model) or {}).get(stage))
        if was == mode and isinstance(cell, dict) and not broken and (not reason or cell.get("override") == reason):
            return dict(cell)
        now = _now()
        new = {"mode": mode, "by": by, "at": now}
        if mode == "auto" and reason:
            new["override"] = reason
        d["models"].setdefault(model, {})[stage] = new
        line = {"at": now, "by": by, "model": model, "stage": stage, "was": was, "now": mode, **({"override": reason} if "override" in new else {})}
        d["log"] = (d["log"] + [line])[-LOG_MAX:]
        _write(d, broken)
    try:   # AUDIT_ENG fixes3 #4 (Nov 30): the same change in the change log (change_log.add, the one writer); a failure is on the cell, never silent
        import change_log as CL
        r = CL.scope_row(line, _file().parent / "change_log.json")
        if not r.get("ok"):
            raise ValueError(r.get("error"))
    except Exception as exc:  # noqa: BLE001
        new = {**new, "change_log_error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    return dict(new)


def snapshot() -> dict:
    """Read only. Every known model x every stage, with where the mode came from."""
    stored, broken = _read()
    known = sorted(_known_models())
    models = {}
    for m in known:
        row = {}
        for s in STAGES:
            cell = ((stored.get("models") or {}).get(m) or {}).get(s)
            row[s] = {"mode": _mode(stored, m, s, broken), "source": "unreadable" if broken else "set" if cell is not None else "default"}
            if isinstance(cell, dict):
                row[s].update({k: cell[k] for k in ("by", "at", "override") if k in cell})
        models[m] = row
    return {"v": 1, "stages": list(STAGES), "defaults": dict(DEFAULTS), "new_model_defaults": dict(NEW_MODEL_DEFAULTS),
            "models_before_d4": list(MODELS_BEFORE_D4), "unknown": "manual", "readable": not broken, "models": models}


import re as _re   # noqa: E402  (ap1129 OWNER1)


# ---------------------------------------------------------------- ap1129 OWNER1 (audit /root/ap1129/HISWORK/AUDIT.txt, Nov 29)
# ONE owner check every list asks before it shows an item (read only; it never writes, ticks, rewrites or resolves anything).
#   owner_of(model, step) -> "autopilot" | "Vincent" | "Elle" | "Vincent+Elle" | "bot" | "exception card only" | "unsettled" | None
#   step_of(text)         -> the step an item is about, from STEP_WORDS (the ONE pattern table; first match wins) or None
#   checker()             -> show(person, text, step=None, model=None, hold=None) -> {show, owner, step, why} on ONE scope read
#   keep(person, rows, text_fn, ...)   the rows the person should see (a failure anywhere = every row kept, today's behaviour)
# Rules (tests/test_owner_check_1129.py breaks each once):
#  O1 a human step returns its owner from OWNER_STEPS in every mode; O2 a step tied to a scope stage returns its auto owner when
#  mode_for(model, stage) == "auto", else its manual owner (no model = auto only when every model on record runs it on auto);
#  O3 unknown step = None = shown; "unsettled" (records disagree) = shown; O4 an item reaches a step only through STEP_WORDS;
#  O5 nothing is cached: a scope flip re-checks every old item at the next build; holds: Vincent's own active hold is always shown,
#  a hold that was lifted or released (and nothing else) is not his any more.
# Who gets "exception card only": the exception cards are their own steps (replace_account, stop_line, render_cap, posting_pause,
# money_alarm) owned by Vincent in every mode, so a card about them always reaches him; the routine step itself does not.
# Columns: step: (scope stage or None, owner when manual / no stage, owner when the stage is auto, rule of record it comes from).
OWNER_STEPS = {
    "start_model":     (None, "Vincent", None, "R-NICHE 'when Vincent approves it as a War Map bet'; memory start-model-1122 'Vincent only'"),
    "face_body":       (None, "Vincent", None, "R-SUBS-LEVERS (TONIGHT) 'face and body, which means a new model'; R-MODEL-AFTER (TONIGHT)"),
    "positioning":     (None, "Vincent", None, "R-LOOP-OWNERS 'Vincent approves bank and position changes'; R-DESIRE-MAP (TONIGHT)"),
    "look_version":    (None, "Vincent", None, "R-MODEL-AFTER (TONIGHT) 'Only Vincent saves a version'; R-PERSONA-ONE (TONIGHT)"),
    "profile_version": (None, "Vincent", None, "R-MODEL-AFTER (TONIGHT) 'Only Vincent saves a version'; R-PROFILE-ONE (TONIGHT)"),
    "accounts":        (None, "Elle", None, "R-LOOP-OWNERS 'Accounts + setup: Rosie plans, Elle does'; R-NEW-ACCOUNTS"),
    "qualification":   ("qualification", "Vincent", "exception card only", "R-LOOP-OWNERS 'the Autopilot rules call it (R1)'; R-REPLACE-PROPOSAL (TONIGHT)"),
    "find_creators":   (None, "Vincent+Elle", None, "R-ADD-SOURCES 'Only signed-in Vincent or Elle add creators'; R-LOOP-OWNERS"),
    "handle_cleanup":  (None, "Vincent", None, "R-HANDLE-HEALTH (TONIGHT) 'replaced at Vincent's Friday handle cleanup'"),
    "add_sources":     (None, "Elle", None, "R-SOURCES-OWNER 'added to their cluster by Elle (Vincent covers)'"),
    "stage_a":         ("stage_a", "Vincent", "autopilot", "R-LOOP-OWNERS 'Vincent approves or swaps it (no tap = it starts by itself)'"),
    "look":            ("look", "Vincent", "exception card only", "iterate_view + autoloop K4: a NEW look is a card to Vincent in every mode"),
    "profile":         ("profile", "Vincent", "exception card only", "R-MODEL-AFTER (TONIGHT); R-PROFILE-ONE (TONIGHT)"),
    "production":      ("production", "Vincent", "exception card only", "autoloop K4: stopping a Production line is always a card to Vincent"),
    "review":          (None, "Elle", None, "R-REEL-REVIEW; R-COO-OPS 'Reels Review 20'"),
    "remake":          (None, "Elle", None, "R-REMAKE-OK 'waits for Elle's (COO) decision ... nothing waits on him'"),
    "stories":         (None, "Elle", None, "R-STORY-SOURCING; R-COO-CONTENT-OK"),
    "carousels":       (None, "Elle", None, "R-LOOP-OWNERS 'Elle approves each in Review'; R-COO-CONTENT-OK"),
    "archive":         (None, "Elle", None, "R-ARCHIVE-BY-HAND (TONIGHT) 'Elle archives the listed posts by hand on Instagram'"),
    "phone_reads":     (None, "unsettled", None, "RECORDS DISAGREE: SOP hub 'Pixel: Elle (Rosie chases)'; READY st.8 + ledger 4.9 'only his hands'; R-PIXEL-FALLBACK"),
    "funnel":          (None, "Vincent", None, "memory funnel-tests-ceo-only; R-BRIDGE-SPLIT (TONIGHT); R-LOOP-OWNERS 'only he lifts it'"),
    "sales":           (None, "Vincent", None, "R-SELL-SHIFTS 'chatting fans and whales and selling PPVs is his'"),
    "money":           (None, "Vincent", None, "R-SPEND; R-NET; R-WHALE-LOG"),
    "rules":           (None, "Vincent", None, "R-RELEASE; SOP hub 'Approve rule changes: Vincent, Sundays 20:00'"),
    "week_plan":       (None, "Vincent", None, "R-WEEK-FLOW; R-LOOP-OWNERS 'Goals + week: the COS plans, Vincent signs'"),
    "code":            (None, "bot", None, "R-LOOP-OWNERS 'Services, wakes, tracker, code: the Coder'"),
    # the exception cards he still gets from the micro machine, in every mode
    "money_alarm":     (None, "Vincent", None, "SOP hub 'Top-ups: Vincent ... same day'; R-SPEND"),
    "render_cap":      (None, "Vincent", None, "R-RENDER-CAP 'Vincent gets ONE decision card'"),
    "replace_account": (None, "Vincent", None, "R-REPLACE-PROPOSAL (TONIGHT) 'always a proposal to Vincent, in every mode'"),
    "posting_pause":   (None, "Vincent", None, "R-STATUS-GUARD (TONIGHT) 'Vincent gets one card for it'"),
    "stop_line":       (None, "Vincent", None, "autoloop K4: stopping a Production line is always a card to Vincent"),
}
# The ONE table that maps an item's words to its step (PATTERN-BASED: no list carries a step field today). First match wins, so
# the order matters: code faults before alarms ("Fix with Claude: Gemini ..." is the Coder's), alarms before everything else,
# qualification before accounts, creators before Stage A ("NC9 needs 13 more sources for Stage A").
STEP_WORDS = (
    ("code", r"^\s*fix with claude\b|\bfix loop\b|\bkeep patching\b|\bfix limit\b|\bwakes? never sent\b|\bwake (?:cap|system|route)s?\b|\bhealth check\b"),
    ("money_alarm", r"\btop[ -]?up\b|\bsign[ -]?in\b|\blog (?:\w+ ){0,3}in(?:to)?\b|\blogin\b|\breconnect\b|\bcredits? under\b"),
    ("render_cap", r"\brender (?:cap|limit)\b|\bpaid[- ]render limit\b"),
    ("replace_account", r"\breplace (?:the |this |an? )?account\b"),
    ("posting_pause", r"\bpause (?:all )?posting\b|\bposting (?:is )?paused\b"),
    ("stop_line", r"\bstop (?:the |this )?(?:production )?line\b"),
    ("archive", r"^\s*archived? (?:these |this |\d+ )(?:\d+ )?posts?\b"),   # SWITCHON2: her Rounds row "Archive these N posts"
    ("phone_reads", r"\bphone read|\bpixel\b|\breads? back\b|\binsights phone\b|\bwireless debugging\b"),
    ("remake", r"\bremakes?\b"),
    ("week_plan", r"\bweek plan\b|\bplan (?:the|next) week\b|\bweekly review\b"),
    ("sales", r"\bchat review\b|\bsales? shift\b|\bwhale\b"),
    ("money", r"\bnet\b|\bspend\b|\bbudget\b"),
    ("face_body", r"\bface (?:&|and|\+) body\b|\bphotos\b.*\bhair words\b"),
    ("look_version", r"\bwardrobe\b|\bhairstyle\b|\bnew look\b"),
    ("profile_version", r"\bwrite her profile\b|\bprofile text\b"),
    ("positioning", r"\bposition(?:ing)?\b|\bwho she is for\b"),
    ("handle_cleanup", r"\bflagged\b"),
    ("find_creators", r"\badd (?:\w+ ){0,2}creators?\b|\bcreator (?:handles?|suggestions?)\b|\bnew handles\b|\bmore sources\b|\bcreators this week\b"),
    ("add_sources", r"\bsource reels?\b|\bapprove (?:good |more )?(?:source )?reels\b|\badd all passed\b"),
    ("qualification", r"\bqualif\w*"),
    ("stage_a", r"\bstage a\b|\bfirst test\b"),
    ("accounts", r"\bset ?up account\b|\bnew accounts?\b|\baccounts? to make\b|\bstart \d+ accounts?\b|\bher accounts\b|\bzernio\b"),
    ("review", r"\breels? review\b|\btick or fix\b"),
    ("stories", r"\bstor(?:y|ies)\b"),
    ("carousels", r"\bcarousels?\b"),
    ("rules", r"\brule changes?\b"),
    ("funnel", r"\bfunnel tests?\b|\bbridge page\b"),
)
_STEP_RX = tuple((s, _re.compile(p, _re.I)) for s, p in STEP_WORDS)
HIDDEN = ("autopilot", "bot", "exception card only")


def step_of(text) -> str | None:
    t = str(text or "")
    return next((s for s, rx in _STEP_RX if rx.search(t)), None)


def _mode_reader():
    """mode_for on ONE read of the scope and the models (a list build asks for many items; never one file read per item)."""
    known = _known_models()
    stored, broken = _read()

    def mode(model, stage):
        model, stage = str(model or ""), str(stage or "")
        if stage not in STAGES or not model or model not in known:
            return "manual"
        return _mode(stored, model, stage, broken)
    return mode, sorted(known)


def owner_of(model, step, _reader=None) -> str | None:
    """Read only. Who owns this step for this model now (see the table above). Unknown step = None (the caller shows the item)."""
    row = OWNER_STEPS.get(str(step or ""))
    if not row:
        return None
    stage, manual, auto, _rule = row
    if not stage:
        return manual
    mode, known = _reader or _mode_reader()
    models = [model] if model else known
    return auto if models and all(mode(m, stage) == "auto" for m in models) else manual


def _allowed(person: str, owner) -> bool:
    if owner is None or owner == "unsettled":
        return True
    if owner in HIDDEN:
        return False
    return person in str(owner).split("+")


def checker():
    """-> show(person, text, step=None, model=None, hold=None) -> {show, owner, step, why}. One scope read for the whole list.
    hold = today_view.hold_of(...) of the item's record ({"on", "active"}) or None."""
    rd = _mode_reader()

    def show(person, text="", step=None, model=None, hold=None) -> dict:
        st = step or step_of(text)
        if isinstance(hold, dict) and hold.get("active") and person == OWNER:
            return {"show": True, "owner": OWNER, "step": st, "why": "his own hold, still on"}
        if isinstance(hold, dict) and not hold.get("active") and person == OWNER:
            return {"show": False, "owner": None, "step": st, "why": f"his hold of {hold.get('on')} was lifted; nothing waits on him"}
        ow = owner_of(model, st, rd)
        ok = _allowed(person, ow)
        why = "unknown step: shown as before" if ow is None else ("records disagree on the owner: shown" if ow == "unsettled"
                                                                   else f"{st}: {ow} ({OWNER_STEPS[st][3]})")
        return {"show": ok, "owner": ow, "step": st, "why": why}
    return show


def keep(person, rows, text_fn=None, model_fn=None, hold_fn=None, hidden=None) -> list:
    """The rows this person should see, in order. hidden (a list) collects what was left out with why. Any failure = all rows."""
    rows = list(rows or [])
    try:
        show = checker()
        text_fn = text_fn or (lambda r: (r or {}).get("title") or (r or {}).get("label") or (r or {}).get("text") or "")
        out = []
        for r in rows:
            v = show(person, text_fn(r), model=model_fn(r) if model_fn else None, hold=hold_fn(r) if hold_fn else None)
            if v["show"]:
                out.append(r)
            elif hidden is not None:
                hidden.append({"title": str(text_fn(r))[:160], "owner": v["owner"], "step": v["step"], "why": v["why"]})
        return out
    except Exception:  # noqa: BLE001  a check that cannot run never hides anything
        return rows


if __name__ == "__main__":
    print(json.dumps(snapshot(), indent=1))
