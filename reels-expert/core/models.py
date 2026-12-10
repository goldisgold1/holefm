"""models (models-1111 Phase 1 + 2): which model a thing belongs to, and what each account is for.

Vincent 2026-11-10: "allow for multiple model ... each model get accounts, and those account divided to test ... i might run my
second model on grokbot so get the infrastructure ready".

Until now hole.fm had no "model": one set of active parents (state/business_state.json), character "default", her name in code.
This module is the ONE owner of two facts:
  1. the models that exist (state/models.json "models"): name, status, Brand Core, paid page, team. Pointers only: the ICP,
     position and Brand Core cards themselves stay in state/parent_cards.json (core/parent_cards.py) and are never copied here.
  2. which model an account belongs to and its role (state/models.json "accounts"): tester | money | bonus.
     Set by Vincent or Elle. Where nobody has set it, it is DERIVED and says so: Facebook = bonus; the newest Test's own
     account_role (production = money, else tester); no Test yet = tester. The model is derived only while ONE model exists;
     with two or more, an account nobody assigned has NO model (None) and callers must refuse it, never guess.

core/business_state.py, core/state.py, core/funnels.py and core/parent_cards.py are connector-pinned: this module reads their
files and never edits them. Model M1's active offer is whatever state/business_state.json says (unchanged behaviour); a later
model keeps her own pointers under "offer" in her record here.

With state/models.json missing everything resolves to the built-in M1 exactly as before this module existed.
Run: python -m core.models"""
from __future__ import annotations

import contextvars
from contextlib import contextmanager
import fcntl
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("MODELS_STATE_DIR") or ROOT / "state")
STORE = STATE / "models.json"
LOCK = STATE / ".models.lock"
ROLES = ("tester", "money", "bonus")
STATUSES = ("draft", "launching", "live", "retired")
EXECUTORS = ("claude", "grok")
PEOPLE = ("Vincent", "Elle")
ID_RE = re.compile(r"^M[1-9][0-9]?$")
SEED = {"M1": {"id": "M1", "name": "Scarlett", "status": "live", "character_id": "default", "brand_core": "BC-01",
               "destination": "stacked:/@scarlettrose/membership", "team": {"executor": "claude"},
               "offer_source": "business_state", "refs": {}, "note": "the first model; her offer is state/business_state.json"}}


class UnknownModel(KeyError):
    pass


def _load(name: str, default):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def load() -> dict:
    d = _load("models.json", None)
    if not isinstance(d, dict) or not isinstance(d.get("models"), dict) or not d["models"]:
        return {"v": 1, "models": json.loads(json.dumps(SEED)), "accounts": {}, "default": "M1", "log": [], "stored": False}
    d.setdefault("accounts", {})
    d.setdefault("log", [])
    d.setdefault("default", sorted(d["models"])[0])
    d["stored"] = True
    return d


def all_models(d: dict | None = None) -> list[dict]:
    d = d or load()
    return [dict(m, id=k) for k, m in sorted(d["models"].items())]


def get(model_id: str, d: dict | None = None) -> dict:
    d = d or load()
    m = d["models"].get(str(model_id or ""))
    if not m:
        raise UnknownModel(f"no model {model_id!r} (known: {', '.join(sorted(d['models']))})")
    return dict(m, id=str(model_id))


def default(d: dict | None = None) -> str:
    return (d or load())["default"]


def _campaigns() -> list[dict]:
    shared = _state_campaigns(STATE)
    if shared is not None:
        return shared or []
    c = _load("campaigns.json", [])
    return (c.get("campaigns") if isinstance(c, dict) else c) or []


def _state_campaigns(state_dir):
    """speed-1203: campaigns.json through core.state (its per-process memo) when state_dir is the store core.state reads;
    None = read the file here as before (a test's temp dir, or core.state not importable)."""
    try:
        try:
            from . import state as _S
        except ImportError:
            import state as _S
        if Path(state_dir).resolve() != Path(_S.STATE).resolve():
            return None
        # speed2-1203: the one shared parse, READ ONLY (every caller here only reads the rows); older state.py = a private copy
        return getattr(_S, "campaigns_readonly", _S.get_campaigns)()
    except Exception:  # noqa: BLE001  any doubt = the old direct read
        return None


def _profiles() -> list[dict]:
    shared = _state_profiles(STATE)
    if shared is not None:
        return shared
    return (_load("accounts.json", {}) or {}).get("profiles") or []


def _state_profiles(state_dir):
    """speed2-1203: accounts.json rows from fresh_accounts' per-process memo (READ ONLY: every caller here only reads them) when
    state_dir is the store fresh_accounts reads and the memo holds the file as it is now; None = read the file here as before."""
    try:
        try:
            from . import fresh_accounts as _FA
        except ImportError:
            import fresh_accounts as _FA
        if not hasattr(_FA, "_shared_rows") or (Path(state_dir) / "accounts.json").resolve() != Path(_FA._path()).resolve():
            return None
        rows, shared = _FA._shared_rows()
        return (rows or []) if shared else None
    except Exception:  # noqa: BLE001  any doubt = the old direct read
        return None


def _camps_by_profile(camps: list[dict]):
    """speed2-1203: {profile id: its Tests in file order} for _derived_role, built once per accounts() call; None (= the old scan)
    when a row has an unhashable id or a profile_ids that is not a list."""
    idx: dict = {}
    try:
        for t in camps:
            ids = t.get("profile_ids") or []
            if not isinstance(ids, (list, tuple)):
                return None
            for k in dict.fromkeys([t.get("profile_id"), *ids]):
                idx.setdefault(k, []).append(t)
    except (TypeError, AttributeError):
        return None
    return idx


def _derived_role(p: dict, camps: list[dict], idx: dict | None = None) -> str:
    if str(p.get("platform") or "").lower() != "instagram" or p.get("bonus_of"):
        return "bonus"
    mine = None
    if idx is not None:
        try:
            mine = list(idx.get(p.get("id"), ()))
        except TypeError:             # an unhashable account id: the old scan
            mine = None
    if mine is None:
        mine = [t for t in camps if t.get("profile_id") == p.get("id") or p.get("id") in (t.get("profile_ids") or [])]
    mine.sort(key=lambda t: str(t.get("created") or t.get("id") or ""))
    for t in reversed(mine):
        r = str(t.get("account_role") or "").lower()
        if r == "production":
            return "money"
        if r:
            return "tester"
    return "tester"


def accounts(d: dict | None = None, include_archived: bool = False) -> list[dict]:
    """Every account with its model and role. source = set (a person chose it) | derived."""
    d = d or load()
    camps = _campaigns()
    idx = None   # speed2-1203: built on the first account that needs a derived role
    one = len(d["models"]) == 1
    out = []
    for p in _profiles():
        if p.get("archived") and not include_archived:
            continue
        pid = p.get("id")
        s = d["accounts"].get(pid) or {}
        model = s.get("model") or (default(d) if one else None)
        if not s.get("role") and idx is None:
            idx = _camps_by_profile(camps) or False
        role = s.get("role") or _derived_role(p, camps, idx or None)
        out.append({"profile_id": pid, "handle": p.get("handle") or p.get("ig_handle") or p.get("label") or pid,
                    "platform": p.get("platform"), "model": model, "role": role,
                    "model_source": "set" if s.get("model") else ("derived" if model else "unassigned"),
                    "role_source": "set" if s.get("role") else "derived"})
    return out


SHARED_ACCOUNTS = ("", "none", "null", "stories-shared")   # a job that names no single account (older jobs, the shared Story job)


def is_shared(acct) -> bool:
    return str(acct or "").strip().lower() in SHARED_ACCOUNTS


def _by_handle(acct: str, d: dict) -> str | None:
    """[p29, 2026-11-10] Real bridge jobs name the account by its handle ("@name"), not by its id. Every account with that
    handle must belong to ONE model, else it is unknown (never guessed)."""
    h = str(acct or "").strip().lower().lstrip("@")
    if not h:
        return None
    found = set()
    for p in _profiles():
        if h in {str(p.get(k) or "").strip().lower().lstrip("@") for k in ("ig_handle", "handle")} - {""}:
            m = (d["accounts"].get(str(p.get("id"))) or {}).get("model")
            found.add(m if m in d["models"] else None)
    return next(iter(found)) if len(found) == 1 else None


def of_account(profile_id: str, d: dict | None = None) -> str | None:
    """The model id, or None when it cannot be known (callers refuse; they never guess)."""
    d = d or load()
    s = d["accounts"].get(str(profile_id or "")) or {}
    if s.get("model"):
        return s["model"] if s["model"] in d["models"] else None
    if not s:
        m = _by_handle(str(profile_id or ""), d)
        if m:
            return m
    if len(d["models"]) == 1 and any(p.get("id") == profile_id for p in _profiles()):
        return default(d)
    return None


def role_of(profile_id: str, d: dict | None = None) -> str | None:
    return next((a["role"] for a in accounts(d, include_archived=True) if a["profile_id"] == profile_id), None)


def of_test(test_id: str, d: dict | None = None) -> str | None:
    t = next((c for c in _campaigns() if c.get("id") == test_id), None)
    if not t:
        return None
    if t.get("model_id"):
        return t["model_id"] if t["model_id"] in (d or load())["models"] else None
    sm = stamped_model(test_id, d)   # ap1129 FX2 (simulator M5): the model the Test STARTED with, not the account's owner today
    if sm:
        return sm
    return of_account(t.get("profile_id"), d)


def stamped_model(test_id: str, d: dict | None = None) -> str | None:
    """The model written once on the Test at its start (core/test_meta, write-once). None = not stamped or unreadable. An account
    moved to another model mid-Test must not silently turn the Test (and its Reels) into the other model's."""
    try:   # read from the SAME state folder as models.json (core/test_meta owns and writes the file; this only reads it)
        t = json.loads((STATE / "test_meta.json").read_text(encoding="utf-8"))
        m = ((t.get("tests") or {}).get(str(test_id or "")) or {}).get("model") if isinstance(t, dict) else None
    except (OSError, ValueError, AttributeError):
        return None
    return m if m and m in (d or load())["models"] else None


def job_conflict(payload: dict, d: dict | None = None) -> str | None:
    """ap1129 FX2 (simulator M3c): None when the job's own model, its Test's model and its account's model agree (unknown ones
    are skipped); else a plain reason. A disagreement is refused, never resolved silently to one of them (the other model's
    identity pictures would be used)."""
    payload = payload or {}
    d = d or load()
    seen: dict[str, str] = {}
    if payload.get("model_id") and payload["model_id"] in d["models"]:
        seen["the job"] = payload["model_id"]
    for k in ("marketing_test", "test_id"):
        if payload.get(k):
            m = of_test(str(payload[k]), d)
            if m:
                seen[f"its Test {payload[k]}"] = m
                break
    acct = payload.get("account") or payload.get("profile_id")
    if isinstance(acct, dict):
        acct = acct.get("id")
    if acct and not is_shared(acct):
        m = of_account(str(acct), d)
        if m:
            seen[f"its account {acct}"] = m
    if len(set(seen.values())) <= 1:
        return None

    def nm(mid):
        return str((d["models"].get(mid) or {}).get("name") or mid)
    parts = ", ".join(f"{k} says {nm(v)}" for k, v in seen.items())
    return f"this job's model is not clear ({parts}): nothing is generated until they agree (Vincent or Elle fixes the job or the account)"


def of_job(payload: dict, d: dict | None = None) -> str | None:
    """A bridge job: its own model_id, else its Test's, else its account's. ap1129 FX2: when these disagree, None (unknown: the
    caller refuses; job_conflict() says why)."""
    payload = payload or {}
    d = d or load()
    if job_conflict(payload, d):
        return None
    if payload.get("model_id"):
        return payload["model_id"] if payload["model_id"] in d["models"] else None
    for k in ("marketing_test", "test_id"):
        if payload.get(k):
            m = of_test(str(payload[k]), d)
            if m:
                return m
    acct = payload.get("account") or payload.get("profile_id")
    if isinstance(acct, dict):
        acct = acct.get("id")
    if is_shared(acct):
        # [p29] a job with no single account and no model of its own is the first model's, as it always was. Another model's
        # job must carry its own model_id (or her account), so it never lands here.
        return default(d)
    return of_account(str(acct), d)


def offer(model_id: str, d: dict | None = None) -> dict:
    """The ids of the parents in force for this model. M1 reads the live business state; others their own pointers."""
    m = get(model_id, d)
    if m.get("offer_source") == "business_state":
        b = _load("business_state.json", {}) or {}
        ids = {k: (b.get("active_" + k) or {}).get("id") for k in ("icp", "position", "brand_core")}
        ids["face"] = (b.get("active_face") or {}).get("id") or m.get("character_id")
    else:
        o = m.get("offer") or {}
        ids = {k: o.get(k) for k in ("icp", "position", "brand_core", "face")}
        ids.update({k + "_text": o.get(k + "_text") for k in ("icp", "position", "brand_core") if o.get(k + "_text")})
        if not ids.get("brand_core") and ids.get("brand_core_text"):
            ids["brand_core"] = "BC-" + str(model_id)   # her own Brand Core, written on her record
    ids["brand_core"] = ids.get("brand_core") or m.get("brand_core")
    ids["version"] = " x ".join(str(ids.get(k) or "?") for k in ("icp", "position", "brand_core"))
    return ids


def executor_of(model_id: str | None, d: dict | None = None) -> str | None:
    """claude | grok for this model; None = no model known (the caller keeps today's default)."""
    if not model_id:
        return None
    try:
        return (get(model_id, d).get("team") or {}).get("executor") or None
    except UnknownModel:
        return None


REFS_ROOT = Path(os.environ.get("MODELS_REFS_ROOT") or "/var/lib/story-images/refs")
REF_FILES = {"identity": "identity.jpg", "face_close": "face_close.jpg", "sheet": "body_sheet.png"}


def refs_dir(model_id: str) -> Path:
    """Where this model's reference pictures live. The first model keeps today's folder; every other model has her own."""
    return REFS_ROOT if get(model_id).get("offer_source") == "business_state" else REFS_ROOT / str(model_id)


def identity(model_id: str, d: dict | None = None) -> dict | None:
    """Name, hair words and reference pictures for a model. None = the first model (her words stay where they are today:
    core/higgsfield_step.brand_core). ready False = something is missing, so nothing may be generated for her."""
    m = get(model_id, d)
    if m.get("offer_source") == "business_state":
        return None
    folder = REFS_ROOT / str(model_id)
    refs = {k: str(folder / f) for k, f in REF_FILES.items()}
    missing = [k.replace("_", " ") + " picture" for k, f in refs.items() if not Path(f).is_file()]
    hair = str(m.get("hair_words") or "").strip()
    if not hair:
        missing.append("hair words")
    bc = offer(model_id, d).get("brand_core")
    if not bc:
        missing.append("Brand Core")
    return {"model": model_id, "name": str(m.get("name") or model_id), "hair": hair, "hair_avoid": str(m.get("hair_avoid") or "").strip(),
            "id": bc or "?", "refs": refs, "missing": missing, "ready": not missing}


STEPS_PER_MODEL = {"video": True, "first_frame": True, "face_check": True, "stories": True, "carousels": True}   # which paid steps read the model (models-1111)


REEL_STEPS = ("video", "first_frame", "face_check")   # what a Reel needs; Stories need "stories", carousels "carousels"


def may_make(profile_id, step: str, d: dict | None = None) -> tuple[bool, str]:
    """May this kind of paid work ("stories" | "carousels" | a Reel step) start on this account? One model: yes (today).
    Two or more: the account must belong to a model, and she must be set up, launched, and this step must read her own face."""
    d = d or load()
    if len(d["models"]) == 1:
        return True, ""
    m = default(d) if is_shared(profile_id) else of_account(str(profile_id or ""), d)   # [p29] shared Story job = the first model's
    if not m:
        return False, f"account {profile_id or '(none)'} belongs to no model yet: Vincent or Elle sets it on the Models page"
    return can_generate(m, d, (step,))


def can_generate(model_id: str | None, d: dict | None = None, steps=None) -> tuple[bool, str]:
    """May paid work start for this model? The first model: yes (today). Another model: only when she is set up, a person
    has moved her past draft, and every paid step reads her own face. A step still written for the first model = no."""
    if not model_id:
        return False, "no model known for this work"
    idn = identity(model_id, d)
    if idn is None:
        return True, ""
    if not idn["ready"]:
        return False, f"{idn['name']} is not set up yet (missing: {', '.join(idn['missing'])})"
    if get(model_id, d).get("status") not in ("launching", "live"):
        return False, f"{idn['name']} is still a draft: Vincent launches her on the Models page"
    todo = [k.replace("_", " ") for k in (steps or REEL_STEPS) if not STEPS_PER_MODEL.get(k)]
    if todo:
        return False, f"these steps still only know the first model: {', '.join(todo)}. No work starts for {idn['name']} until they are built"
    return True, ""


PERSONA_VARIABLES = ("persona:profile", "persona:cues", "persona:world", "persona:reel")   # the Test's variables row names a persona test
# upbank-1125 Task 5.1: persona:reel = a new Reel look (outfit + hair) re-running the SAME cluster batch (owner answer 1)


def changed_variables(test: dict) -> list[str]:
    """The names of what this Test changes (rows are {"name", "role"}; role "fixed" = a constant), lower case."""
    out = []
    for v in test.get("variables") or [] if isinstance(test.get("variables"), list) else []:
        if isinstance(v, dict):
            if str(v.get("role") or "changed").lower() != "fixed" and v.get("name"):
                out.append(str(v["name"]).strip().lower())
        elif v:
            out.append(str(v).strip().lower())
    return out


def check_test(test: dict, d: dict | None = None) -> tuple[bool, str]:
    """May work start for this Test? Refuses a Test whose account belongs to no model, or to another model than the Test says."""
    d = d or load()
    acct = test.get("profile_id")
    m = of_account(acct, d)
    if not m:
        return False, f"account {acct} belongs to no model yet: Vincent or Elle sets it on the Models page"
    if test.get("model_id") and test["model_id"] != m:
        return False, f"this Test is for model {test['model_id']} but account {acct} belongs to {m}"
    ok, why = can_generate(m, d)
    if not ok:
        return False, why
    bad = next((x for x in link_issues(d) if x["profile_id"] == acct), None)
    if bad:
        return False, bad["why"]
    try:  # steer-1116: once a new Position is live, no new work on a Test stamped with an older one (core/steer.py)
        try:
            import steer as _ST
        except ImportError:
            from core import steer as _ST
        ok, why = _ST.may_start(test)
        if not ok:
            return False, why
    except Exception:  # noqa: BLE001 - the steer record never invents a block
        pass
    variables = changed_variables(test)
    persona = [v for v in variables if v in PERSONA_VARIABLES]
    if persona:
        if len(variables) > 1:
            return False, "a persona test changes ONE thing; this Test lists " + ", ".join(variables)
        halves = False
        try:   # upbank-1125 (R-MODEL-AFTER / R-TESTER): once live, a persona test re-runs the same clusters on any account
            import upstream_switches as _US
            halves = _US.on("persona_halves")
        except Exception:  # noqa: BLE001
            halves = False
        if not halves and role_of(acct, d) != "tester":
            return False, ("persona tests run as an arm on main-posting Reels once the persona_halves switch is on (R-PERSONA-TEST, "
                           "no account roles); it is off")
    return True, ""


# ------------------------------------------------------------------ writes (people only)
def _save(d: dict) -> None:
    d = {k: v for k, v in d.items() if k != "stored"}
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    os.replace(tmp, STORE)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _write(fn, who: str):
    if who not in PEOPLE:
        raise PermissionError("only Vincent or Elle change models and account roles")
    with open(LOCK, "a+") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        try:
            d = load()
            note = fn(d)
            d["log"] = (d.get("log") or [])[-199:] + [{"at": _now(), "by": who, "what": note}]
            _save(d)
            return d
        finally:
            fcntl.flock(lf, fcntl.LOCK_UN)


def set_account(profile_id: str, who: str, model: str | None = None, role: str | None = None) -> dict:
    if not any(p.get("id") == profile_id for p in _profiles()):
        raise ValueError(f"no account {profile_id!r}")
    if role is not None and role not in ROLES:
        raise ValueError("role is one of " + ", ".join(ROLES))
    if who not in PEOPLE:
        raise PermissionError("only Vincent or Elle change models and account roles")
    if model is not None:
        get(model)
    left = _keep_test_models(profile_id, model, who) if model is not None else []

    def fn(d):
        if model is not None:
            get(model, d)
        row = dict(d["accounts"].get(profile_id) or {})
        if model is not None:
            row["model"] = model
        if role is not None:
            row["role"] = role
        row.update(by=who, at=_now())
        d["accounts"][profile_id] = row
        note = f"account {profile_id}: model {row.get('model')}, role {row.get('role')}"
        if left:
            note += (f"; {len(left)} open Test(s) of another model stay hers ({', '.join(t['id'] for t in left[:5])}): their Reels"
                     " are not attached or posted on this account")
        return note
    out = _write(fn, who)
    if left:
        _tell_moved(profile_id, model, left, out)
    return out


_ENDED = ("done", "ended", "closed", "archived", "killed", "cancelled", "complete", "completed")


def _keep_test_models(profile_id: str, new_model: str, who: str) -> list[dict]:
    """ap1129 FX2 (simulator M5): before an account moves to another model, every Test on it is stamped (write-once, core/test_meta)
    with the model it was made for, so the move never silently turns the Test and its Reels into the new model's. Returns the
    open Tests of another model left on the account. Never raises."""
    try:
        d = load()
        try:
            import test_meta as _TM
        except ImportError:
            from core import test_meta as _TM
        left = []
        for c in _campaigns():
            if c.get("profile_id") != profile_id or not c.get("id"):
                continue
            old = of_test(str(c["id"]), d)
            if not old:
                continue
            same_store = Path(str(_TM.STATE)).resolve() == STATE.resolve()   # never stamp another folder's file (tests, sandboxes)
            if same_store and not stamped_model(str(c["id"]), d) and not c.get("model_id"):
                try:
                    _TM.stamp(c["id"], model=old, by=f"{who} (account moved: core/models.set_account)")
                except Exception:  # noqa: BLE001
                    pass
            ended = str(c.get("status") or c.get("phase") or "").lower() in _ENDED or \
                ((c.get("qualification_read") or {}).get("decision") or {}).get("value")
            if old != new_model and not ended:
                left.append({"id": c["id"], "model": old})
        return left
    except Exception:  # noqa: BLE001
        return []


def _tell_moved(profile_id: str, new_model: str, left: list[dict], d: dict) -> None:
    """One card for Vincent per (account, new model): the open Tests of the old model on it are held. Never raises."""
    try:
        try:
            import problems as PB
        except ImportError:
            from core import problems as PB
        names = sorted({str((d["models"].get(t["model"]) or {}).get("name") or t["model"]) for t in left})
        new = str((d["models"].get(new_model) or {}).get("name") or new_model)
        PB.log(title=f"Account moved to {new}: {len(left)} open Test(s) of {', '.join(names)} are held"[:200], owner="ceo",
               kind="decision", raised_by="Models (core/models.set_account)", actor="core/models account move",
               details=(f"Account {profile_id} now belongs to {new}. These Tests were made for {', '.join(names)} and stay hers: "
                        + ", ".join(t["id"] for t in left[:10])
                        + ". Their Reels are not attached or posted on this account. Close or move those Tests, or move the account"
                          " back. Default: keep them held."),
               asks_for=["Keep them held (default)", "Close those Tests", "Move the account back"],
               links={"profile_id": profile_id}, key=f"acctmove-{profile_id}-{new_model}")
    except Exception:  # noqa: BLE001
        pass


def _resolve_desire_key_safe(key: str) -> str:
    k = str(key or "").strip()
    if not k:
        return ""
    try:
        import desire_map as _DM
        return str(_DM.resolve_desire_key(k) or k).strip()
    except Exception:  # noqa: BLE001
        return k


def _known_desire_catalog() -> dict[str, dict]:
    """Return {resolved_key: {key, name, sells}} from state/desire_map.json and labeller.live_desires()."""
    cat: dict[str, dict] = {}
    dm_path = STATE / "desire_map.json"
    if not dm_path.is_file():
        dm_path = ROOT / "state" / "desire_map.json"
    try:
        dm = json.loads(dm_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        dm = {}
    if isinstance(dm, dict):
        for bucket in ("desires", "emerging"):
            items = dm.get(bucket)
            if isinstance(items, dict):
                iter_items = [dict(v, key=k) if isinstance(v, dict) else {"key": k} for k, v in items.items()]
            elif isinstance(items, list):
                iter_items = [x for x in items if isinstance(x, dict)]
            else:
                iter_items = []
            for row in iter_items:
                rk = _resolve_desire_key_safe(row.get("key") or "")
                if rk and rk not in cat:
                    cat[rk] = {
                        "key": rk,
                        "name": row.get("name") or rk.replace("_", " "),
                        "sells": row.get("sells") or "",
                    }
    try:
        import labeller as _LAB
        ld = _LAB.live_desires() or {}
        if isinstance(ld, dict):
            for k, v in ld.items():
                rk = _resolve_desire_key_safe(k)
                if rk and rk not in cat:
                    info = v if isinstance(v, dict) else {}
                    cat[rk] = {
                        "key": rk,
                        "name": info.get("name") or rk.replace("_", " "),
                        "sells": info.get("why") or info.get("sells") or "",
                    }
    except Exception:  # noqa: BLE001
        pass
    return cat


def starting_desires(model_id: str, d: dict | None = None) -> list[str]:
    """Return up to 3 deduplicated, resolved starting desire keys for a model (Wire #1)."""
    if not model_id:
        return []
    d = d or load()
    m = (d.get("models") or {}).get(str(model_id))
    if not isinstance(m, dict):
        return []
    w = m.get("workshop") if isinstance(m.get("workshop"), dict) else {}
    raw = w.get("starting_desires")
    if isinstance(raw, list) and raw:
        seq = raw
    else:
        dk = (w.get("desire") or {}).get("key") if isinstance(w.get("desire"), dict) else None
        seq = [dk] if dk else []
    out: list[str] = []
    seen: set[str] = set()
    for item in seq:
        rk = _resolve_desire_key_safe(str(item or ""))
        if rk and rk not in seen:
            seen.add(rk)
            out.append(rk)
            if len(out) >= 3:
                break
    return out


def set_starting_desires(model_id: str, keys: list[str], who: str) -> list[str]:
    """Atomically set 1-3 starting desire keys for a model without touching refs or M1 locked face/body."""
    if who not in PEOPLE:
        raise PermissionError("only Vincent or Elle change models and account roles")
    if not isinstance(keys, (list, tuple)):
        raise ValueError("starting_desires must be a list of 1 to 3 desire keys")
    d = load()
    m = get(model_id, d)  # validates model exists (raises UnknownModel if missing)
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in keys:
        rk = _resolve_desire_key_safe(str(raw or ""))
        if rk and rk not in seen:
            seen.add(rk)
            cleaned.append(rk)
    if not (1 <= len(cleaned) <= 3):
        raise ValueError("starting_desires must contain between 1 and 3 unique desire keys")
    catalog = _known_desire_catalog()
    unknown = [k for k in cleaned if k not in catalog]
    if unknown:
        raise ValueError(f"unknown desire key(s): {', '.join(unknown)}")
    w = dict(m.get("workshop") or {})
    first = catalog[cleaned[0]]
    w["starting_desires"] = list(cleaned)
    w["desire"] = {
        "key": cleaned[0],
        "name": first.get("name") or cleaned[0],
        "sells": first.get("sells") or "",
    }
    w["by"] = who
    w["at"] = _now()
    save_model(model_id, who, workshop=w)
    return cleaned



def check_desire_stack_coherence(keys: list[str], desire_map: dict | None = None) -> dict:
    """Check pairwise co-occurrence coherence of a model's desire stack (0 LLM calls, 0 USD).

    Returns {"status": "ok"|"warn", "clashes": [...], "thin": [...], "proven_pairs": [...]}.
    """
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in (keys or []):
        rk = _resolve_desire_key_safe(str(raw or ""))
        if rk and rk not in seen:
            seen.add(rk)
            cleaned.append(rk)

    if len(cleaned) <= 1:
        return {"status": "ok", "clashes": [], "thin": [], "proven_pairs": []}

    dm = desire_map
    if dm is None:
        dm_path = STATE / "desire_map.json"
        if not dm_path.is_file():
            dm_path = ROOT / "state" / "desire_map.json"
        try:
            dm = json.loads(dm_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            dm = {}
    compat = (dm.get("compatibility") if isinstance(dm, dict) else None) or {}

    try:
        import desire_map as _DM
        _polarity_clash = getattr(_DM, "_has_polarity_clash", None)
    except Exception:  # noqa: BLE001
        _polarity_clash = None

    clashes: list[dict] = []
    thin: list[dict] = []
    proven_pairs: list[dict] = []

    for i, a in enumerate(cleaned):
        for b in cleaned[i + 1:]:
            edge = None
            if isinstance(compat, dict):
                ea = compat.get(a)
                if isinstance(ea, dict) and isinstance(ea.get(b), dict):
                    edge = ea[b]
                else:
                    eb = compat.get(b)
                    if isinstance(eb, dict) and isinstance(eb.get(a), dict):
                        edge = eb[a]
            if edge is not None:
                tier = str(edge.get("tier") or "clash_or_unproven")
                if callable(_polarity_clash) and _polarity_clash(a, b):
                    tier = "clash_or_unproven"
                entry = {
                    "pair": [a, b],
                    "shared_creators": int(edge.get("shared_creators") or 0),
                    "overlap_pct": float(edge.get("overlap_pct") or 0.0),
                    "tier": tier,
                }
            else:
                entry = {
                    "pair": [a, b],
                    "shared_creators": 0,
                    "overlap_pct": 0.0,
                    "tier": "clash_or_unproven",
                }
            if entry["tier"] == "proven_stack":
                proven_pairs.append(entry)
            elif entry["tier"] == "thin_proof":
                thin.append(entry)
            else:
                clashes.append(entry)

    status = "warn" if (clashes or thin) else "ok"
    return {
        "status": status,
        "clashes": clashes,
        "thin": thin,
        "proven_pairs": proven_pairs,
    }


def save_model(model_id: str, who: str, **fields) -> dict:
    """Create or change a model record. A new model starts as a draft; launching it is its own step (core/model_launch)."""
    if not ID_RE.match(model_id or ""):
        raise ValueError("model id looks like M2, M3 ...")
    allowed = {"name", "status", "character_id", "brand_core", "destination", "team", "offer", "refs", "note", "hair_words", "hair_avoid", "links", "launch_override", "goal_month_usd", "about",
               "workshop"}   # workshop-1111: the positioning workshop's own picks (core/market_workshop.py)
    bad = set(fields) - allowed
    if bad:
        raise ValueError("unknown fields: " + ", ".join(sorted(bad)))
    if "status" in fields and fields["status"] not in STATUSES:
        raise ValueError("status is one of " + ", ".join(STATUSES))
    ex = (fields.get("team") or {}).get("executor") if "team" in fields else None
    if "team" in fields and ex not in EXECUTORS:
        raise ValueError("team.executor is one of " + ", ".join(EXECUTORS))

    def fn(d):
        new = model_id not in d["models"]
        row = dict(d["models"].get(model_id) or {"id": model_id, "status": "draft", "team": {"executor": "claude"},
                                                 "offer_source": "own", "offer": {}, "refs": {}, "created": _now()})
        if new and not fields.get("name"):
            raise ValueError("a new model needs a name")
        if new and fields.get("status") not in (None, "draft"):
            raise ValueError("a new model starts as a draft")
        row.update(fields)
        d["models"][model_id] = row
        return ("new model " if new else "model ") + model_id + ": " + ", ".join(sorted(fields))
    return _write(fn, who)


def next_id(d: dict | None = None) -> str:
    d = d or load()
    n = 1
    while f"M{n}" in d["models"]:
        n += 1
    return f"M{n}"


def pin_accounts(who: str) -> int:
    """Before a second model exists: write down that every account of today belongs to the one model of today. Without this,
    adding a model would leave her accounts with no model and stop their work."""
    def fn(d):
        if len(d["models"]) != 1:
            return "accounts already pinned"
        only = default(d)
        n = 0
        for p in _profiles():
            row = dict(d["accounts"].get(p.get("id")) or {})
            if not row.get("model"):
                row.update(model=only, by=who, at=_now())
                d["accounts"][p.get("id")] = row
                n += 1
        fn.n = n
        return f"{n} accounts written down as {only}'s before a second model is added"
    fn.n = 0
    _write(fn, who)
    return fn.n


def _is_first(m: dict) -> bool:
    return m.get("offer_source") == "business_state"


def link_issues(d: dict | None = None) -> list[dict]:
    """Accounts whose bridge link / paid page is not their own model's (Vincent 2026-11-10: "the new model also have her own
    bridge links"). One model on the server: nothing to mix up. The shared page counts as the first model's."""
    d = d or load()
    if len(d["models"]) < 2:
        return []
    prof = {p.get("id"): p for p in _profiles()}
    out = []
    for a in accounts(d):
        if not a["model"]:
            continue
        m = d["models"][a["model"]]
        have = (prof.get(a["profile_id"]) or {}).get("destination_id") or None
        want = m.get("destination") or None
        ok = (have == want and want) or (_is_first(m) and have in (None, "platform:shared"))
        if not ok:
            name = m.get("name") or a["model"]
            out.append({"profile_id": a["profile_id"], "handle": a["handle"], "model": a["model"],
                        "why": (f"{name} has no paid page set yet, so {a['handle']} has nowhere to send men" if not want else
                                f"the link on {a['handle']} does not go to {name}'s own paid page: set this account's paid page and bridge link to hers first")})
    return out


IMG_MAX = 15 * 1024 * 1024
IMG_MIN_SIDE = 512


def save_ref(model_id: str, kind: str, data: bytes, who: str) -> dict:
    """One reference picture of a model (identity = full photo, face_close = face close-up, sheet = body sheet), into HER folder.
    People only. The first model's pictures are not changed here (they are the approved Brand Core files)."""
    if who not in PEOPLE:
        raise PermissionError("only Vincent or Elle upload a model's pictures")
    if kind not in REF_FILES:
        raise ValueError("picture is one of: " + ", ".join(REF_FILES))
    m = get(model_id)
    if _is_first(m):
        raise ValueError(f"{m.get('name')}'s pictures are the approved Brand Core files and are not changed here")
    if not data or len(data) > IMG_MAX:
        raise ValueError("the picture is empty or over 15 MB")
    import io
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception as exc:  # noqa: BLE001
        raise ValueError("that file is not a picture (JPG or PNG)") from exc
    if min(im.size) < IMG_MIN_SIDE:
        raise ValueError(f"the picture is too small ({im.size[0]}x{im.size[1]}): the short side needs {IMG_MIN_SIDE}+ pixels")
    folder = REFS_ROOT / str(model_id)
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / REF_FILES[kind]
    tmp = out.with_name(out.name + ".tmp")
    if out.suffix == ".png":
        im.save(tmp, "PNG")
    else:
        im.convert("RGB").save(tmp, "JPEG", quality=95)
    os.replace(tmp, out)
    os.chmod(out, 0o644)
    _write(lambda d: f"model {model_id}: {kind} picture uploaded ({im.size[0]}x{im.size[1]})", who)
    return {"kind": kind, "size": list(im.size), "bytes": out.stat().st_size}


def _team_note(m: dict) -> str:
    if (m.get("team") or {}).get("executor") != "grok":
        return "Claude bots"
    try:
        import model_team as MT
        n = len(MT.held(m.get("id")))
    except Exception:  # noqa: BLE001
        n = 0
    return f"Grok bots: not switched on yet (Vincent's word). {n} task(s) waiting for them; the Claude bots never take her Producer, Analyst or Strategist work"


def setup(model_id: str, d: dict | None = None) -> dict:
    """The checklist for a model, in the order a person does it. Every row: done or what is missing, in plain words."""
    d = d or load()
    m = get(model_id, d)
    if _is_first(m):
        return {"first": True, "steps": [], "ready": True, "can_start": True, "why": ""}
    idn = identity(model_id, d)
    o = offer(model_id, d)
    acc = [a for a in accounts(d) if a["model"] == model_id]
    links = [x for x in link_issues(d) if x["model"] == model_id]
    pics = {"identity": "Full photo (face and body)", "face_close": "Face close-up", "sheet": "Body sheet (all angles)"}
    steps = [{"key": "pic:" + k, "label": label, "ok": Path(idn["refs"][k]).is_file(), "note": "" if Path(idn["refs"][k]).is_file() else "not uploaded yet"}
             for k, label in pics.items()]
    steps += [
        {"key": "hair", "label": "Hair words", "ok": bool(idn["hair"]), "note": idn["hair"] or "not written yet"},
        {"key": "brand_core", "label": "Brand Core (how she shows up)", "ok": bool(o.get("brand_core") or o.get("brand_core_text")), "note": o.get("brand_core") or str(o.get("brand_core_text") or "")[:90] or "not chosen yet"},
        {"key": "position", "label": "Position (who she is)", "ok": bool(o.get("position") or o.get("position_text")), "note": o.get("position") or str(o.get("position_text") or "")[:90] or "not chosen yet"},
        {"key": "icp", "label": "Who it is for", "ok": bool(o.get("icp") or o.get("icp_text")), "note": o.get("icp") or str(o.get("icp_text") or "")[:90] or "not chosen yet"},
        {"key": "paid_page", "label": "Her own paid page", "ok": bool(m.get("destination")), "note": m.get("destination") or "not set yet"},
        {"key": "accounts", "label": "Her accounts", "ok": bool(acc), "note": f"{len(acc)} account(s)" if acc else "none yet: give her accounts in the table below"},
        {"key": "links", "label": "Her accounts link to her page", "ok": bool(acc) and not links, "note": "; ".join(x["why"] for x in links)[:300] if links else ("" if acc else "no accounts yet")},
        {"key": "team", "label": "Team", "ok": True, "note": _team_note(m)},
    ]
    ready = all(x["ok"] for x in steps)
    ok, why = can_generate(model_id, d)
    return {"first": False, "steps": steps, "ready": ready, "can_start": ok, "why": why}


class NoModel(Exception):
    pass


_CUR = contextvars.ContextVar("hole_model", default=None)
_M1_HAIR_LINE = "Copy the hair colour of image 2 exactly: cool ash honey-brown, even all over, never orange, copper, ginger or red."


@contextmanager
def working_for(model_id: str | None):
    """Everything made inside this block is for ONE model: reference pictures (ref_path, face_refs) and fixed prompt lines
    (renamed) are hers. No model given: the only model when there is one; with two or more, NoModel (nothing is made)."""
    d = load()
    if not model_id:
        if len(d["models"]) > 1:
            raise NoModel("cannot tell which model this work is for, so nothing is made: Vincent or Elle sets the account's model on the Models page")
        model_id = default(d)
    get(model_id, d)
    tok = _CUR.set(model_id)
    try:
        yield model_id
    finally:
        _CUR.reset(tok)


def current() -> str | None:
    return _CUR.get()


def _other() -> dict | None:
    """The model being worked for, when she is NOT the first model; else None (today's files and words apply)."""
    mid = _CUR.get()
    if not mid:
        return None
    m = get(mid)
    return None if _is_first(m) else m


def ref_path(kind: str, default_path):
    """identity | face_close | sheet for the model being worked for. The first model (or no block): default_path, unchanged.
    Another model: her own file; a picture she does not have is "", never the first model's."""
    m = _other()
    if m is None:
        return default_path
    f = REF_FILES.get(kind)
    return str(REFS_ROOT / m["id"] / f) if f else ""


def face_refs(defaults) -> tuple:
    m = _other()
    if m is None:
        if _CUR.get() is None and len(load()["models"]) > 1:   # model-iso-1117: no model set used to mean the first model's face
            try:
                import model_iso as _MI
            except ImportError:
                from core import model_iso as _MI
            if not _MI.flag("face_check", "a face check ran with no model set, so it used the first model's pictures",
                            refs=str(tuple(defaults)[:1])):
                raise NoModel("a face check needs its model (models.working_for): nothing is compared with the wrong face")
        return tuple(defaults)
    return tuple(str(REFS_ROOT / m["id"] / REF_FILES[k]) for k in ("identity", "face_close"))


def renamed(text):
    """Fixed prompt lines are written for the first model; inside working_for(another model) they carry her name and hair."""
    m = _other()
    if not text or m is None:
        return text
    idn = identity(m["id"])
    import higgsfield_step as _HS
    hair_line = "Copy the hair colour of image 2 exactly: " + idn["hair"] + ", even all over" + ((", never " + idn["hair_avoid"]) if idn["hair_avoid"] else "") + "."
    return _HS._renamed(str(text).replace(_M1_HAIR_LINE, hair_line), {"id": idn["id"], "name": idn["name"], "hair": idn["hair"], "hair_avoid": idn["hair_avoid"]})


def first_name(d: dict | None = None) -> str:
    d = d or load()
    return str(d["models"][default(d)].get("name") or SEED["M1"]["name"])


def name_now() -> str:
    """The name of the model being worked for (inside working_for); outside a block, the first model's."""
    m = _other()
    return str(m["name"]) if m else first_name()


def names_text(d: dict | None = None) -> str:
    """Every model that is not a draft, for a text that is about all of them. One model: her name, as before."""
    d = d or load()
    names = [str(m.get("name")) for m in d["models"].values() if m.get("status") != "draft" and m.get("name")] or [first_name(d)]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


def for_audit(au: dict, card: dict | None = None, d: dict | None = None) -> str | None:
    """The model a first-frame audit is for: its own model_id, its Test, its EC card's account, its job. One model on the
    server: her. None = cannot be known (callers make nothing)."""
    d = d or load()
    if len(d["models"]) == 1:
        return default(d)
    au, card = au or {}, card or {}
    if au.get("model_id") in d["models"]:
        return au["model_id"]
    for t in (au.get("test_id"), (card.get("assignment") or {}).get("test_id")):
        m = of_test(str(t), d) if t else None
        if m:
            return m
    for pid in (card.get("profile_id"), (card.get("assignment") or {}).get("profile_id")):
        m = of_account(str(pid), d) if pid else None
        if m:
            return m
    jid = str(au.get("job_id") or "")
    if jid:
        try:
            import sqlite3
            db = sqlite3.connect("file:" + os.environ.get("MODELS_QUEUE_DB", "/var/lib/dot-bridge/queue.sqlite") + "?mode=ro", uri=True, timeout=5)
            try:
                row = db.execute("select payload from jobs where job_id=?", (jid,)).fetchone()
            finally:
                db.close()
            if row:
                return of_job(json.loads(row[0]) or {}, d)
        except Exception:  # noqa: BLE001
            return None
    return None


def summary() -> dict:
    d = load()
    acc = accounts(d)
    return {"stored": d["stored"], "default": d["default"],
            "models": [dict(m, offer=offer(m["id"], d), accounts=[a for a in acc if a["model"] == m["id"]]) for m in all_models(d)],
            "unassigned": [a for a in acc if not a["model"]]}


if __name__ == "__main__":
    s = summary()
    for m in s["models"]:
        print(f"{m['id']} {m['name']} [{m['status']}] offer {m['offer']['version']} team {m['team']['executor']} paid page {m.get('destination')}")
        for a in m["accounts"]:
            print(f"   {a['role']:<7} {a['handle']:<28} {a['profile_id']}  (model {a['model_source']}, role {a['role_source']})")
    if s["unassigned"]:
        print("NO MODEL:", ", ".join(a["handle"] for a in s["unassigned"]))
