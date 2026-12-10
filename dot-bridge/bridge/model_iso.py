"""model-iso-1117 (bridge side): stamp every job with its model once, and check later steps against that stamp.

The bridge cannot read /home, so hole.fm mirrors who-belongs-to-which-model into /var/lib/dot-bridge/model_map.json every
10 min (reels-expert core/model_iso.py --mirror). Mode comes from that file: "off" | "log" | "enforce". In "log" a problem is
written to /var/lib/dot-bridge/model_iso_log.jsonl and the job goes on; in "enforce" the caller refuses it.
Resolution order: the job's own model_id > its Test (marketing_test / test_id / a camp_ id in the brief or plan) > its
account. One model on the server = always her. Two or more and nothing resolves = None (never a guess).
No map file: nothing is stamped or refused (logged once per call as "no model map").
"""
from __future__ import annotations

import json
import os
import re
import time

MAP_FILE = os.environ.get("BRIDGE_MODEL_MAP") or "/var/lib/dot-bridge/model_map.json"
LOG_FILE = os.environ.get("BRIDGE_MODEL_ISO_LOG") or "/var/lib/dot-bridge/model_iso_log.jsonl"
_CAMP = re.compile(r"\bcamp_\d{3,6}\b", re.I)
_cache = {"at": 0.0, "mtime": None, "map": None}


def load(path: str | None = None) -> dict | None:
    path = path or MAP_FILE
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return None
    if _cache["map"] is not None and _cache["mtime"] == mt and _cache.get("path") == path:
        return _cache["map"]
    try:
        with open(path, encoding="utf-8") as fh:
            m = json.load(fh)
    except (OSError, ValueError):
        return None
    _cache.update(map=m, mtime=mt, path=path)
    return m


def _h(v) -> str:
    return str(v or "").strip().lower().lstrip("@")


def resolve(job: dict, m: dict) -> str | None:
    models = list(m.get("models") or [])
    job = job if isinstance(job, dict) else {}
    own = job.get("model_id")
    if own:
        return own if own in models else None
    tests = m.get("tests") or {}
    ids = [str(job.get(k) or "") for k in ("marketing_test", "test_id")]
    ids += _CAMP.findall(str((job.get("brief") or {}).get("text") or "")) + _CAMP.findall(json.dumps(job.get("plan") or {}))
    found = {tests.get(i.lower()) for i in ids if i and tests.get(i.lower())}
    if len(found) > 1:
        return None   # two models' Tests in one job: unknown
    if found:
        return found.pop()
    acct = job.get("account") or (job.get("plan") or {}).get("account_id")
    if isinstance(acct, dict):
        acct = acct.get("id")
    if _h(acct) and _h(acct) not in [_h(x) for x in m.get("shared_accounts") or []]:
        a = (m.get("accounts") or {}).get(_h(acct))
        if a:
            return a
    if len(models) == 1:
        return models[0]
    if not _h(acct) or _h(acct) in [_h(x) for x in m.get("shared_accounts") or []]:
        return m.get("default")   # [p29] a shared / no-account job is the first model's, as core/models.of_job says
    return None


def stamp(job: dict, path: str | None = None) -> tuple[str | None, str | None]:
    """(model_id, problem). problem None = fine."""
    m = load(path)
    if m is None:
        return None, None
    mid = resolve(job, m)
    if mid:
        return mid, None
    return None, ("this job's model cannot be told (its Test and account belong to no single model): "
                  "Vincent or Elle sets the account's model on the Models page")


def mode(path: str | None = None) -> str:
    m = load(path) or {}
    return m.get("mode") if m.get("mode") in ("off", "log", "enforce") else "log"


def flag(where: str, problem: str | None, path: str | None = None, **ctx) -> bool:
    """True = go on. Problems are always written down; only enforce stops."""
    if not problem:
        return True
    md = mode(path)
    if md == "off":
        return True
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "where": where, "problem": problem,
                                 "mode": md, "ctx": {k: (str(v)[:120] if v is not None else None) for k, v in ctx.items()}}) + "\n")
    except OSError:
        pass
    return md != "enforce"


def attach_problem(job_model: str | None, row_model: str | None) -> str | None:
    if job_model and row_model and job_model != row_model:
        return f"this Higgsfield row was made for {row_model} but the job is {job_model}'s: a model's job only takes her own rows"
    return None
