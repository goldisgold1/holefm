"""Fresh Instagram setup, explicit elapsed cooldown, and a pre-Qualification gate.

Status and notes only: no passwords, authenticator seeds, recovery codes or provider
actions. Legacy unmarked accounts are exempt. All Fresh state lives with its marker
in accounts.json, using the shared campaign lock to serialize launch and setup edits.
"""
from __future__ import annotations

import copy
import hashlib
import json
import marshal
import os
import re
import stat
import sys
import tempfile
import threading
import time
import types
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path
try:
    from . import owner_workflow as OW
except ImportError:
    import owner_workflow as OW

try:
    from . import state as S
except ImportError:
    import state as S

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = "fresh-account-setup.v1"
DOC = "https://docs.google.com/document/d/1IGm4kj3z8eemHW3xLtJcmEHdnFenKp35eqhAgaTETCU/edit"
SOURCES = {"build": DOC + "?tab=t.8zhs3x4gfoid", "creation": DOC + "?tab=t.mk8svl8il4w6"}
CHECKS = (
    ("identity_verified", "Correct Instagram handle and account ID", "account", "creation"),
    ("email_verified", "Email verified", "account", "creation"),
    ("authenticator_2fa", "Authenticator 2FA confirmed (status only; no secrets)", "account", "creation"),
    ("brand_profile", "Profile is consistent with the approved brand", "account", "build"),
    ("tracked_destination", "Tracked profile → bio page → Platform destination", "account", "build"),
    ("account_status", "Account and Recommendation Status are clean", "account", "build"),
    ("insights_ready", "Insights available; reach, organic US and profile visits can be recorded", "account", "build"),
    ("tracking_ready", "Tracking IDs, attribution and metrics record are ready", "account", "build"),
    ("existing_inputs", "Reuse approved Position/Brand Core and reviewed references/Reel Intelligence", "qualification", "build"),
    ("cluster_format", "Fixed vertical × Format and rationale recorded", "qualification", "build"),
    ("qualification_matrix", "Approved qualification matrix recorded (per the Test design setting)", "qualification", "build"),
    ("schedule_read_ages", "Posting schedule and read ages declared", "qualification", "build"),
)
CHECK_IDS = {row[0] for row in CHECKS}


class Error(ValueError):
    def __init__(self, message, code="INVALID_REQUEST", status=400):
        super().__init__(message)
        self.code, self.status = code, status


def _now():
    return datetime.now(timezone.utc)


def _stamp(value=None):
    return (value or _now()).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def _path():
    return ROOT / "state" / "accounts.json"


def serialized(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        with S.campaigns_lock():
            return function(*args, **kwargs)
    return wrapped


def _fallback_profiles():
    try:
        from . import config_loader as C
    except ImportError:
        import config_loader as C
    return list(C.get("funnels.profiles", []) or [])


def _registry_read(fallback=None):
    try:
        exists = _path().exists()
        value = (json.loads(_path().read_text(encoding="utf-8")) if exists else
                 {"profiles": copy.deepcopy((fallback or _fallback_profiles)())})
        if not isinstance(value, dict) or not isinstance(value.get("profiles"), list):
            raise ValueError("invalid account collection")
        rows = value["profiles"]
        ids = [row.get("id") for row in rows if isinstance(row, dict)]
        if len(ids) != len(rows) or any(not isinstance(pid, str) or not pid for pid in ids) or len(set(ids)) != len(ids):
            raise ValueError("invalid or duplicate account IDs")
        if not exists:
            # Config fallback preserves legacy accounts, but cached Fresh evidence is
            # not authoritative after its registry disappears. Keep the marker and
            # fail closed rather than resurrect a ready checklist from an old cache.
            for row in rows:
                if _marked(row):
                    row["fresh_setup"] = None
        return value if exists else copy.deepcopy(value)   # L43: a fresh json.loads needs no deep copy
    except (OSError, ValueError, TypeError) as exc:
        raise Error("Account registry cannot be read safely", "STORE_UNAVAILABLE", 409) from exc


# speed2-1203 (40-account stress test, Dec 3): funnels.profile() re-parsed the whole accounts.json on every call
# (once per Test in _account_usr_history: 20% of slot_plan at 40 accounts). Reads stay lock-free and never stale (L43).
# One parse per process while the file is unchanged, the same rule as state.py's campaigns memo:
# - keyed on (path, device, inode, size, mtime_ns, ctime_ns). Any write changes ctime (os.replace also the inode) and ctime cannot
#   be set back, so a changed file is always re-read;
# - stored only when the file did not change while being read and has been still for _MEMO_SETTLE_S (two writes in one clock tick
#   cannot hide);
# - _registry() hands every caller its own copy (marshal of plain JSON values), exactly like a fresh json.loads, so a writer
#   that edits what it got cannot touch the memo; read_profile() copies only the row asked for;
# - it lives in sys.modules, so `fresh_accounts` and `core.fresh_accounts` in one process share one parse.
_ACCOUNTS_MEMO = sys.modules.setdefault(
    "_reels_accounts_memo", types.SimpleNamespace(key=None, blob=None, shared=None, lock=threading.Lock()))
_MEMO_SETTLE_S = 1.0

def _memo_key(path):
    try:
        st = os.stat(path)
    except OSError:
        return None, None
    return (str(path), st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns), st


def _registry_blob(fallback=None):
    """(blob, value): blob = the memo's marshal of accounts.json as it is on disk now (value None), or (None, a fresh read)."""
    path = _path()
    key, st = _memo_key(path)
    if key is not None:
        with _ACCOUNTS_MEMO.lock:
            if _ACCOUNTS_MEMO.key == key:
                return _ACCOUNTS_MEMO.blob, None
    value = _registry_read(fallback)
    after, _ = _memo_key(path)
    if key is None or after != key or time.time() - st.st_ctime_ns / 1e9 < _MEMO_SETTLE_S:
        return None, value            # missing (config fallback), changed while reading, or still being written: no memo
    try:
        blob = marshal.dumps(value)
    except ValueError:                # not plain JSON values
        return None, value
    with _ACCOUNTS_MEMO.lock:
        _ACCOUNTS_MEMO.key, _ACCOUNTS_MEMO.blob, _ACCOUNTS_MEMO.shared = key, blob, None
    return None, value


def _registry(fallback=None):
    blob, value = _registry_blob(fallback)
    return marshal.loads(blob) if blob is not None else value


def _shared_rows(fallback=None):
    """(rows, shared): the memo's one parsed profile list (READ ONLY) when it holds the file as it is now, else a fresh read."""
    blob, value = _registry_blob(fallback)
    if blob is None:
        return value["profiles"], False
    memo = _ACCOUNTS_MEMO
    with memo.lock:
        if memo.shared is None or memo.shared[0] is not blob:
            memo.shared = (blob, marshal.loads(blob)["profiles"])
        return memo.shared[1], True


def read_profile(profile_id, fallback=None):
    """speed2-1203: the one account row with this id (a private copy), or None. Same data as read_profiles(); copies one row."""
    if read_profiles is not _read_profiles_real or _registry is not _registry_real:
        return next((row for row in read_profiles(fallback) if row.get("id") == profile_id), None)   # a test replaced a reader
    rows, shared = _shared_rows(fallback)
    row = next((row for row in rows if row.get("id") == profile_id), None)
    return marshal.loads(marshal.dumps(row)) if shared and row is not None else row


def profiles_shared(fallback=None):
    """speed2-1203: every account row as ONE list shared by readers in this process. READ ONLY: never change what it returns
    (read_profiles() gives a private copy)."""
    if read_profiles is not _read_profiles_real or _registry is not _registry_real:
        return read_profiles(fallback)
    return _shared_rows(fallback)[0]


# L43 (2026-11-06, Vincent: "Ok do it"): reads are lock-free. Writes replace accounts.json atomically (os.replace), so a
# read sees one whole committed file; taking the exclusive campaigns lock here made every reader queue behind slow writers.
def read_profiles(fallback=None):
    """Read disk on every call; a stale cached config cannot erase or bypass Fresh."""
    return _registry(fallback)["profiles"]


_read_profiles_real, _registry_real = read_profiles, _registry


def _write(value):
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    previous = path.stat() if path.exists() else None
    fd, name = tempfile.mkstemp(prefix=".accounts-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, indent=2, ensure_ascii=False, allow_nan=False)
            handle.flush()
            if previous:
                if hasattr(os, "fchown"):
                    current = os.fstat(handle.fileno())
                    if (current.st_uid, current.st_gid) != (previous.st_uid, previous.st_gid):
                        os.fchown(handle.fileno(), previous.st_uid, previous.st_gid)
                os.chmod(name, stat.S_IMODE(previous.st_mode))
            os.fsync(handle.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _marked(profile):
    return profile.get("account_origin") == "fresh" or "fresh_setup" in profile


def initial_setup(reason="New Instagram account declared Fresh"):
    now = _stamp()
    return {"schema_version": SCHEMA, "checks": {}, "cooldown": None,
            "history": [{"action": "enroll", "at": now, "by": "owner", "reason": reason}],
            "enrolled_at": now, "updated_at": now}


def validate_registry_replacement(current, incoming):
    """Normalize new accounts, preserve Fresh authority, and invalidate changed facts."""
    if not isinstance(incoming, dict) or not isinstance(incoming.get("profiles"), list):
        raise Error("Account registry needs a profiles list")
    result = copy.deepcopy(incoming)
    old_rows = {row["id"]: row for row in current.get("profiles", [])}
    rows = result["profiles"]
    ids = [row.get("id") for row in rows if isinstance(row, dict)]
    if len(ids) != len(rows) or any(not isinstance(pid, str) or not pid for pid in ids) or len(set(ids)) != len(ids):
        raise Error("Account IDs must be unique nonempty strings")
    for pid, old in old_rows.items():
        if _marked(old) and pid not in ids:
            raise Error("Fresh accounts cannot be removed through a registry replacement", "SETUP_CONFLICT", 409)
    invalidations = {
        "ig_handle": {"identity_verified", "brand_profile", "account_status", "insights_ready", "tracking_ready"},
        "platform": {"identity_verified", "brand_profile", "account_status", "insights_ready", "tracking_ready"},
        "zernio_account_id": {"identity_verified", "tracking_ready", "insights_ready"},
        "analytics_source": {"insights_ready", "tracking_ready"},
        "destination_id": {"tracked_destination", "tracking_ready"},
        "destination_label": {"tracked_destination"},
        "oopsie_pages": {"tracked_destination", "tracking_ready"},
        "stacked_link_match": {"tracked_destination", "tracking_ready"},
    }
    for row in rows:
        old = old_rows.get(row["id"])
        if old is not None and row.get("work_planning_seed") != old.get("work_planning_seed"):
            raise Error("Preserve the account work identity; edit work through the Weekly planner", "SETUP_CONFLICT", 409)
        if old is None:
            if "fresh_setup" in row:
                raise Error("New account setup must start blank through account setup controls")
            origin = row.get("account_origin", "fresh" if row.get("platform") == "instagram" else "existing")
            if origin not in {"fresh", "existing"} or (origin == "fresh" and row.get("platform") != "instagram"):
                raise Error("Choose Fresh Instagram or imported Existing account")
            row["account_origin"] = origin
            if origin == "fresh":
                row["fresh_setup"] = initial_setup()
                try:
                    from . import work_planning as WP
                except ImportError:
                    import work_planning as WP
                row["work_planning_seed"] = WP.account_setup_task_seed(row)
            continue
        if not _marked(old):
            if _marked(row) or row.get("account_origin") != old.get("account_origin"):
                raise Error("Use explicit Fresh enrollment to change an existing account origin", "SETUP_CONFLICT", 409)
            # A different platform is a different account identity; do not disguise a
            # newly created Instagram account as an exempt legacy Facebook entry.
            if old.get("platform") != "instagram" and row.get("platform") == "instagram":
                raise Error("Create the Instagram account separately and choose Fresh or imported Existing")
            continue
        if any(row.get(key) != old.get(key) for key in ("account_origin", "fresh_setup")):
            raise Error("Fresh setup changed; reload and use its setup controls", "SETUP_CONFLICT", 409)
        setup = _setup(row)
        changed = [key for key in invalidations if old.get(key) != row.get(key)]
        bio_fields = {"destination_id", "destination_label", "oopsie_pages", "stacked_link_match"}
        affected = set().union(*(invalidations[key] - {"tracking_ready"}
            if OW.enabled() and key in bio_fields else invalidations[key] for key in changed)) if changed else set()
        if affected:
            now = _stamp()
            for key in affected:
                previous = setup["checks"].get(key, {})
                setup["checks"][key] = {**previous, "confirmed": False,
                                         "evidence": previous.get("evidence", ""), "checked_at": now}
            setup["history"].append({"action": "invalidate_metadata", "at": now, "by": "system",
                "reason": "Account metadata changed; reconfirm affected checks", "checks": sorted(affected),
                "changes": {key: {"before": old.get(key), "after": row.get(key)} for key in changed}})
            setup["updated_at"] = now
    return result


@serialized
def write_profiles(rows):
    """Ordinary registry edits cannot remove/replace an enrolled setup or its marker."""
    data = _registry()
    data = validate_registry_replacement(data, {**data, "profiles": rows})
    data["updated"] = _stamp()
    try:
        _write(data)
    except (OSError, ValueError, TypeError) as exc:
        raise Error("Account registry could not be saved safely", "STORE_UNAVAILABLE", 409) from exc


def _profile(data, profile_id):
    row = next((row for row in data["profiles"] if row["id"] == profile_id), None)
    if row is None:
        raise Error("Account not found", "NOT_FOUND", 404)
    return row


def _setup(profile):
    value = profile.get("fresh_setup")
    if (profile.get("account_origin") != "fresh" or not isinstance(value, dict) or
            value.get("schema_version") != SCHEMA or not isinstance(value.get("checks"), dict) or
            not isinstance(value.get("history"), list) or set(value["checks"]) - CHECK_IDS):
        raise Error("Fresh setup is missing or malformed; Qualification remains blocked", "SETUP_UNAVAILABLE", 409)
    def valid_record_time(raw):
        try:
            moment = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return moment.tzinfo is not None and moment.utcoffset() is not None and moment.astimezone(timezone.utc) <= _now()
        except (ValueError, TypeError, AttributeError):
            return False
    if not value["history"] or any(not isinstance(row, dict) or row.get("action") not in {"enroll", "update", "invalidate_metadata"}
            or not isinstance(row.get("reason"), str) or not row["reason"].strip() or not valid_record_time(row.get("at"))
            for row in value["history"]):
        raise Error("Fresh audit history is malformed; Qualification remains blocked", "SETUP_UNAVAILABLE", 409)
    for key, check in value["checks"].items():
        if (not isinstance(check, dict) or not isinstance(check.get("confirmed"), bool) or
                not isinstance(check.get("evidence", ""), str) or
                (check["confirmed"] and (not check.get("evidence", "").strip() or not valid_record_time(check.get("checked_at")))) or
                (check.get("checked_at") is not None and not valid_record_time(check["checked_at"]))):
            raise Error("Fresh checklist is malformed; Qualification remains blocked", "SETUP_UNAVAILABLE", 409)
    return value


def _cooldown(value, now, *, editing=False):
    empty = {"hours": None, "started_at": None, "timezone": None, "ready_at": None,
             "elapsed_hours": 0, "remaining_hours": None, "confirmed_actual_start": False, "ready": False}
    if value is None:
        return empty
    if not isinstance(value, dict) or set(value) - {"hours", "started_at", "confirmed_actual_start", "recorded_at"}:
        raise Error("Cooldown record is malformed", "INVALID_COOLDOWN", 400)
    hours = value.get("hours")
    if isinstance(hours, bool) or not isinstance(hours, int) or not 24 <= hours <= 48:
        raise Error("Choose a cooldown of 24 to 48 whole hours", "INVALID_COOLDOWN", 400)
    if value.get("confirmed_actual_start") is not True:
        raise Error("Confirm the actual cooldown start", "INVALID_COOLDOWN", 400)
    raw = value.get("started_at")
    try:
        if not isinstance(raw, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2})", raw):
            raise ValueError("explicit offset required")
        started = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if started.tzinfo is None or started.utcoffset() is None:
            raise ValueError("timezone required")
        start_utc = started.astimezone(timezone.utc)
    except (ValueError, TypeError) as exc:
        raise Error("Actual start must be an ISO timestamp with an explicit UTC offset", "INVALID_COOLDOWN", 400) from exc
    if start_utc > now:
        raise Error("Actual cooldown start cannot be in the future", "INVALID_COOLDOWN", 400)
    elapsed = (now - start_utc).total_seconds() / 3600
    return {"hours": hours, "started_at": raw, "timezone": started.strftime("UTC%z"),
            "ready_at": _stamp(start_utc + timedelta(hours=hours)), "elapsed_hours": round(elapsed, 6),
            "remaining_hours": round(max(0, hours - elapsed), 6), "confirmed_actual_start": True,
            "ready": elapsed >= hours}


def _view(profile, now=None):
    now = now or _now()
    enrolled = _marked(profile)
    setup, error = {}, None
    cooldown = _cooldown(None, now)
    if enrolled:
        try:
            setup = _setup(profile)
            cooldown = _cooldown(setup.get("cooldown"), now)
        except Error as exc:
            error = str(exc)
    checks = []
    for key, label, group, source in CHECKS:
        saved = (setup.get("checks") or {}).get(key) or {}
        checks.append({"id": key, "label": label, "group": group, "source_url": SOURCES[source],
                       "confirmed": saved.get("confirmed") is True, "evidence": saved.get("evidence") or "",
                       "checked_at": saved.get("checked_at")})
        if OW.enabled():
            checks[-1]["required_for_qualification"] = key != "tracked_destination"
            if key == "tracked_destination":
                checks[-1]["label"] = "Bio/bridge and Stacked destination links (due after qualification PASS, Stage A and Tester role)"
            elif key == "tracking_ready":
                checks[-1]["label"] = "Reel/Test measurement tracking is ready (posts, reach and Insights; no bio/Stacked link required)"
    required = [row for row in checks if row.get("required_for_qualification", True)]
    missing = [row["label"] for row in required if not row["confirmed"]] if enrolled else []
    if enrolled and not cooldown["ready"]:
        missing.append("Confirm an actual cooldown start and wait for the chosen 24–48 hours")
    if error:
        missing.insert(0, error)
    active = (not profile.get("archived") and not profile.get("discarded") and
              profile.get("active") is not False and profile.get("enabled") is not False)
    if enrolled and not active:
        missing.insert(0, "Account is inactive or discarded")
    account_ready = (not enrolled or (not error and active and cooldown["ready"] and
                     all(row["confirmed"] for row in required if row["group"] == "account")))
    ready = not enrolled or (account_ready and all(row["confirmed"] for row in required))
    if OW.enabled() and OW.qualification_failed(profile):
        account_ready = ready = False
        missing.insert(0, "Account qualification explicitly failed by the owner")
    try:
        has_test = any(profile["id"] in {row.get("profile_id"), *(row.get("profile_ids") or [])}
                       for row in S.read_campaigns_strict()["campaigns"])
    except (ValueError, TypeError, OSError):
        has_test = True
    return {"ok": True, "profile_id": profile["id"], "label": profile.get("label") or profile["id"],
            "revision": _digest(profile), "enrolled": enrolled,
            "can_enroll": not enrolled and active and not has_test and profile.get("platform") == "instagram",
            "enrollment_block_reason": "Account already has Test history" if not enrolled and has_test else None,
            "checks": checks, "cooldown": cooldown, "server_time": _stamp(now),
            "status": {"account_ready": account_ready, "qualification_ready": ready,
                       "exempt": not enrolled, "missing": missing, "error": error},
            "history": copy.deepcopy(setup.get("history") or []), "sources": SOURCES}


def view(profile_id):   # L43: read-only, lock-free like read_profiles
    return _view(_profile(_registry(), profile_id))


def summary(profile_id):
    result = view(profile_id)
    return {**{key: result[key] for key in ("enrolled", "can_enroll", "status", "cooldown", "server_time")},
            **result["status"]}


def require_ready(profile_id):
    result = view(profile_id)
    if not result["status"]["qualification_ready"]:
        raise Error("Fresh account is not ready for Qualification: " + "; ".join(result["status"]["missing"]),
                    "FRESH_ACCOUNT_NOT_READY", 409)
    return result


ensure_qualification_ready = require_ready


def require_campaign_ready(camp):
    if camp.get("evidence_domain", "reel") == "funnel":
        return
    for pid in {camp.get("profile_id"), *(camp.get("profile_ids") or [])} - {None, ""}:
        require_ready(pid)


@serialized
def apply(profile_id, action, patch=None, expected_revision=None, request_id=None, reason=""):
    patch = {} if patch is None else patch
    if action not in {"enroll", "update"} or not isinstance(patch, dict):
        raise Error("Use enroll or update with an object patch")
    if set(patch) - {"checks", "cooldown"} or (action == "enroll" and patch):
        raise Error("Only checklist checks and cooldown are editable; enroll takes no patch")
    if not isinstance(expected_revision, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_revision):
        raise Error("A current account revision is required", "REVISION_REQUIRED", 409)
    if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,120}", request_id):
        raise Error("A unique request_id is required")
    if not isinstance(reason, str) or not reason.strip() or len(reason.strip()) > 500:
        raise Error("Provide a reason of 1 to 500 characters")
    reason = reason.strip()
    data = _registry()
    profile = _profile(data, profile_id)
    fingerprint = _digest({"action": action, "patch": patch, "expected_revision": expected_revision, "reason": reason})
    if _marked(profile):
        existing = _setup(profile)
        prior = next((row for row in existing["history"] if isinstance(row, dict) and row.get("request_id") == request_id), None)
        if prior:
            if prior.get("fingerprint") != fingerprint:
                raise Error("request_id already belongs to another edit", "REQUEST_ID_CONFLICT", 409)
            return {**_view(profile), "replayed": True}
    if _digest(profile) != expected_revision:
        raise Error("The account changed. Reload before saving.", "REVISION_CONFLICT", 409)
    before = copy.deepcopy(profile.get("fresh_setup"))
    now = _now()
    if action == "enroll":
        if not _view(profile, now)["can_enroll"]:
            raise Error("This account cannot be enrolled as Fresh", "ENROLLMENT_CONFLICT", 409)
        profile["account_origin"] = "fresh"
        profile["fresh_setup"] = initial_setup(reason)
        try:
            from . import work_planning as WP
        except ImportError:
            import work_planning as WP
        profile["work_planning_seed"] = WP.account_setup_task_seed(profile)
    elif not _marked(profile):
        raise Error("Explicitly enroll this account as Fresh first", "NOT_ENROLLED", 409)
    setup = _setup(profile)
    if "checks" in patch:
        values = patch["checks"]
        if not isinstance(values, dict) or set(values) - CHECK_IDS:
            raise Error("Unknown checklist item")
        for key, value in values.items():
            if not isinstance(value, dict) or set(value) - {"confirmed", "evidence"} or not isinstance(value.get("confirmed"), bool):
                raise Error("Each check needs a confirmed status and evidence note")
            evidence = value.get("evidence", "")
            if not isinstance(evidence, str) or len(evidence) > 2000 or (value["confirmed"] and not evidence.strip()):
                raise Error("Confirmed checks need a brief evidence/reference note (maximum 2000 characters)")
            setup["checks"][key] = {"confirmed": value["confirmed"], "evidence": evidence.strip(), "checked_at": _stamp(now)}
    if "cooldown" in patch:
        if patch["cooldown"] is None:
            setup["cooldown"] = None
        else:
            _cooldown(patch["cooldown"], now, editing=True)
            setup["cooldown"] = {**copy.deepcopy(patch["cooldown"]), "recorded_at": _stamp(now)}
    changes = {key: {"before": copy.deepcopy((before or {}).get(key)), "after": copy.deepcopy(setup.get(key))}
               for key in ("checks", "cooldown") if (before or {}).get(key) != setup.get(key)}
    if action == "enroll":
        setup["history"] = []  # replace the initialization entry with this idempotent request's audit
    setup["history"].append({"action": action, "at": _stamp(now), "by": "owner", "reason": reason,
                             "request_id": request_id, "fingerprint": fingerprint, "before_revision": expected_revision,
                             "changes": changes})
    setup["updated_at"] = _stamp(now)
    profile["updated"] = _stamp(now)
    data["updated"] = _stamp(now)
    result = {**_view(profile, now), "replayed": False}
    try:
        _write(data)
    except (OSError, ValueError, TypeError) as exc:
        raise Error("Fresh setup could not be saved safely", "STORE_UNAVAILABLE", 409) from exc
    return result
