"""Versioned USR specifications and immutable, equal-age organic measurements.

Importing this module never collects data. The store is VPS-owned; the separate
worker is opt-in. Existing Tests without this policy keep their historical reads.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import stat
import secrets
import tempfile
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

try:
    from . import state as S
except ImportError:
    import state as S

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "state" / "usr_workflow.json"
POLICY = "usr-timed.v1"
QUALIFICATION_RULES = "qualification-day5-v2-nine.v1"
_THREAD_LOCK = threading.RLock()


def _keep_access(target, temp) -> None:
    """Carry the store's mode and ACL over to the replacement file. mkstemp makes 0600 files, and the
    connector reads these stores through a named-user ACL; losing it locks the connector out."""
    try:
        os.chmod(temp, stat.S_IMODE(os.stat(target).st_mode))
    except FileNotFoundError:
        return
    try:
        os.setxattr(temp, "system.posix_acl_access", os.getxattr(target, "system.posix_acl_access"))
    except (OSError, AttributeError):          # no ACL on the store, or a platform without xattrs
        pass


class Conflict(ValueError):
    pass


def _design_reels(camp):
    """Normal Reels the test declared (its configurable design), else the legacy nine."""
    design = camp.get("test_design") if isinstance(camp, dict) else None
    try:
        return int(design["ecs"]) * int(design["rvs_per_ec"])
    except (TypeError, KeyError, ValueError):
        return 9


def utcnow():
    return datetime.now(timezone.utc)


def stamp(value=None):
    return (value or utcnow()).astimezone(timezone.utc).isoformat()


def zone(name):
    # Bangkok has no DST; keep the default usable on Windows without tzdata.
    if name == "Asia/Bangkok":
        return timezone(timedelta(hours=7), name)
    if name in {"UTC", "Etc/UTC"}:
        return timezone.utc
    return ZoneInfo(name)


def instant(value, tz="Asia/Bangkok"):
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=zone(tz))
    return parsed.astimezone(timezone.utc)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     allow_nan=False).encode()).hexdigest()


def read():
    if not STORE.exists():
        return {"schema_version": POLICY, "packages": [], "bindings": [],
                "produced": [], "observations": [], "jobs": [], "snapshots": [], "paused": {}}
    value = json.loads(STORE.read_text(encoding="utf-8"))
    if value.get("schema_version") != POLICY:
        raise ValueError("unknown USR store schema; no data changed")
    return value


@contextmanager
def transaction():
    STORE.parent.mkdir(parents=True, exist_ok=True)
    with _THREAD_LOCK, STORE.with_suffix(".lock").open("a+b") as handle:
        handle.seek(0); handle.write(b"0"); handle.flush(); handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            value = read()
            yield value
            fd, name = tempfile.mkstemp(dir=STORE.parent, prefix="usr_", suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as stream:
                    json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
                    stream.flush(); os.fsync(stream.fileno())
                _keep_access(STORE, name)
                os.replace(name, STORE)
            finally:
                if os.path.exists(name):
                    os.unlink(name)
        finally:
            handle.seek(0)
            if os.name == "nt":
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def package(ref, data=None):
    ref = ref or {}
    return next((p for p in (data or read())["packages"]
                 if p["id"] == ref.get("id") and p["version"] == ref.get("version")), None)


def save_package(spec, *, package_id=None, expected_revision=None, new_version=False):
    """Edit a draft or explicitly fork a version. This is not a spend approval."""
    if not isinstance(spec, dict) or not str(spec.get("thesis") or "").strip():
        raise ValueError("a shared USR thesis is required")
    allowed = {"thesis", "brand_core", "strategy_cluster", "format", "stage",
               "families", "constants", "permitted_changes", "ec_assignments", "status", "source_record"}
    if set(spec) - allowed:
        raise ValueError("unknown or workflow-controlled specification fields")
    if spec.get("status", "draft") not in {"draft", "reviewed"}:
        raise ValueError("specification status must be draft or reviewed")
    with transaction() as data:
        versions = [p for p in data["packages"] if p["id"] == package_id]
        old = max(versions, key=lambda p: p["version"]) if versions else None
        if package_id and old is None:
            raise ValueError("USR package not found")
        if old and old["revision"] != expected_revision:
            raise Conflict("USR package changed; reload before saving")
        if old and old.get("frozen_at") and not new_version:
            raise Conflict("produced USR specification is frozen; create a new version")
        version = old["version"] + 1 if old and new_version else (old or {}).get("version", 1)
        row = {"id": package_id or "USR-" + secrets.token_hex(8), "version": version,
               "revision": (old["revision"] + 1 if old and not new_version else 1),
               "spec": copy.deepcopy(spec), "created_at": (old or {}).get("created_at") if old and not new_version else stamp(),
               "updated_at": stamp(), "frozen_at": None}
        row["digest"] = digest(row["spec"])
        if old and not new_version:
            data["packages"][data["packages"].index(old)] = row
        else:
            data["packages"].append(row)
        return copy.deepcopy(row)


def bind_test(camp, ref):
    # Lock order is always campaigns, then USR. Revalidate a caller's snapshot
    # before freezing an account-bound package, including after an interrupted UI.
    with S.campaigns_lock():
        current = S.get_campaign(camp.get("id"))
        if not current or current.get("archived"):
            raise Conflict("Restore or reload the Test before binding a USR package")
        if current.get("profile_id") != camp.get("profile_id"):
            raise Conflict("Test account changed; reload before binding a USR package")
        if (current.get("test_version") or current.get("ofm_version") or 1) != (camp.get("test_version") or camp.get("ofm_version") or 1):
            raise Conflict("Test version changed; reload before binding a USR package")
        return _bind_test_locked(current, ref)


def _bind_test_locked(camp, ref):
    if not camp.get("id") or not camp.get("profile_id") or camp.get("evidence_domain", "reel") != "reel":
        raise ValueError("bind a real, account-scoped Reel Test")
    with transaction() as data:
        row = package(ref, data)
        if row is None:
            raise ValueError("USR package version not found")
        if row["spec"].get("stage") and row["spec"]["stage"] != camp.get("ofm_stage"):
            raise ValueError("USR package stage does not match the Test")
        current = next((b for b in data["bindings"] if b["test_id"] == camp["id"]), None)
        binding = {"test_id": camp["id"], "profile_id": camp["profile_id"],
                   "test_version": camp.get("test_version", 1), "package": dict(ref)}
        if current:
            if current != binding:
                raise Conflict("Test package binding is immutable; create a new Test version")
            return current
        data["bindings"].append(binding)
        return binding


def recipe(card):
    """Capture available source/production fields verbatim; absent controls stay absent."""
    keys = ("id", "story", "dna", "source_reel_id", "source_reel_ids", "source_scene_reviews",
            "strategy_cluster", "format", "position", "brand_core", "identity_lock", "identity",
            "outfit", "background", "language", "music", "cta", "dialogue_plan", "adaptation_plan",
            "asset_bindings", "usr_recipe", "usr_package")
    captured = {k: copy.deepcopy(card[k]) for k in keys if k in card}
    captured["variants"] = [{k: copy.deepcopy(v) for k, v in rv.items() if k not in {
        "output", "qa_status", "queue_item_id", "completed_at", "published_url", "published_at",
        "linked_at", "publication_sync", "output_history", "output_creative_revision", "output_creative_digest"}}
        for rv in card.get("variants") or []]
    work = card.get("workspace") or {}
    captured["production"] = copy.deepcopy(work.get("production") or {})
    captured["source_url"] = work.get("source_url")
    return captured


def freeze_output(card, rv_id, output, qa_status):
    ref = card.get("usr_package")
    if not ref:
        return None  # Historical ECs remain untouched.
    work = card.get("workspace") or {}
    pin = {"ec_id": card["id"], "rv_id": rv_id,
           "creative_revision": work.get("creative_revision"), "creative_digest": work.get("creative_digest"),
           "package": copy.deepcopy(ref), "recipe": recipe(card), "output": output}
    if not pin["creative_revision"] or not pin["creative_digest"]:
        raise ValueError("a produced recipe needs its creative revision and digest")
    pin["id"] = "USR-PRODUCED-" + digest(pin)[:24]
    with transaction() as data:
        p = package(ref, data)
        if not p:
            raise ValueError("USR package version not found")
        p["frozen_at"] = p.get("frozen_at") or stamp()
        pin["package_digest"] = p["digest"]
        existing = next((r for r in data["produced"] if r["id"] == pin["id"]), None)
        if existing is None:
            pin["captured_at"] = stamp()
            data["produced"].append(pin)
        data["observations"].append({"produced_id": pin["id"], "qa_status": qa_status, "at": stamp()})
        return copy.deepcopy(existing or pin)


def changes(before, after, path=""):
    if isinstance(before, dict) and isinstance(after, dict):
        return [item for key in sorted(set(before) | set(after))
                for item in changes(before.get(key), after.get(key), f"{path}.{key}".strip("."))]
    return [] if before == after else [{"field": path, "before": before, "after": after}]


def comparison(first, second):
    a, b = package(first), package(second)
    if not a or not b:
        raise ValueError("both package versions are required")
    data = read()
    produced = lambda ref: [r for r in data["produced"] if r["package"] == ref]
    return {"before": a, "after": b, "changes": changes(a["spec"], b["spec"]),
            "produced_before": produced(first), "produced_after": produced(second),
            "causal_conclusion": None}


def deadline(camp):
    window = camp.get("qualification_window") or {}
    if not window.get("deadline"):
        return None
    tz = camp.get("test_timezone") or "Asia/Bangkok"
    # The deadline (72 h after the last Reel, at least Day 1 + 4) includes the end of that day in the Test's timezone.
    return instant(str(window["deadline"])[:10] + "T00:00:00", tz) + timedelta(days=1)


def read_policy(camp):
    policy = camp.get("measurement_policy") or {}
    if policy.get("schema_version") != POLICY:
        raise ValueError("Test has no declared timed measurement policy")
    minimum = float(policy.get("min_age_hours", 72))
    maximum = float(policy.get("max_age_hours", 73))
    if not 0 <= minimum < maximum or not math.isfinite(maximum):
        raise ValueError("invalid declared read-age window")
    return minimum, maximum


def v2_availability(camp, now=None):
    now = now or utcnow()
    end = deadline(camp)
    minimum, _ = read_policy(camp)
    reasons = []
    if not end:
        reasons.append("Day 1 starts at first publication; deadline is not established")
    # Owner 2026-10-19: a V2 has its own clock (read 72 h after its own last Reel); it is not squeezed into V1's window.
    if int(camp.get("test_version") or 1) >= 2 or int((camp.get("repairs_used") or {}).get("account_qualification") or 0):
        reasons.append("the single V2 retest has already been used")
    return {"available": not reasons, "reasons": reasons, "required_reels": _design_reels(camp),
            "earliest_read_at": stamp(now + timedelta(hours=minimum)), "deadline": stamp(end) if end else None}


def prepare_jobs(camp, lineage):
    minimum, maximum = read_policy(camp)
    if not camp.get("profile_id"):
        raise ValueError("bind the Test to a real account first")
    urls = {url.rstrip("/") for v in camp.get("variants") or [] for url in v.get("reels") or []}
    rows = [r for r in lineage if r.get("test_id") == camp["id"] and
            r.get("profile_id") == camp["profile_id"] and str(r.get("reel_url", "")).rstrip("/") in urls]
    with transaction() as data:
        result = []
        for r in rows:
            if not r.get("published_at") or not r.get("creative_digest") or not r.get("creative_revision"):
                continue
            if str(r.get("test_version")) != str(camp.get("test_version") or 1):
                continue
            published = instant(r["published_at"], camp.get("test_timezone") or "Asia/Bangkok")
            record = {k: copy.deepcopy(r.get(k)) for k in ("test_id", "test_version", "profile_id", "reel_url",
                      "execution_concept_id", "reel_variant_id", "creative_revision", "creative_digest", "published_at")}
            record["published_at"] = stamp(published)
            job_id = "USR-JOB-" + digest(record)[:24]
            old = next((j for j in data["jobs"] if j["id"] == job_id), None)
            if not old:
                due = published + timedelta(hours=minimum)
                expires = published + timedelta(hours=maximum)
                end = deadline(camp)
                if end:
                    expires = min(expires, end - timedelta(microseconds=1))
                old = {**record, "id": job_id, "due_at": stamp(due), "expires_at": stamp(expires),
                       "status": "pending", "attempts": 0, "snapshot_id": None,
                       "delivery_mode": r.get("delivery_mode"), "paid": r.get("paid"),
                       "lineage_valid": all(r.get(k) for k in ("position_id", "brand_core_id", "strategy_cluster_id", "format_id"))}
                data["jobs"].append(old)
            result.append(copy.deepcopy(old))
        return result


def snapshot(job_id, measurement):
    """Select the first valid read; keep every attempt immutable for audit."""
    with transaction() as data:
        job = next((j for j in data["jobs"] if j["id"] == job_id), None)
        if not job:
            raise ValueError("measurement job not found")
        if job.get("snapshot_id"):
            return next(s for s in data["snapshots"] if s["id"] == job["snapshot_id"])
        measured_at = instant(measurement["captured_at"])
        age = (measured_at - instant(job["published_at"])).total_seconds() / 3600
        reach = measurement.get("accounts_reached")
        pct = measurement.get("organic_us_pct")
        valid_num = lambda n: isinstance(n, (int, float)) and not isinstance(n, bool) and math.isfinite(n)
        reasons = []
        if not instant(job["due_at"]) <= measured_at <= instant(job["expires_at"]):
            reasons.append("outside declared read age or deadline")
        if measurement.get("status") != "COMPLETE" or measurement.get("scope") != "per_reel" or measurement.get("audience_basis") != "accounts_reached":
            reasons.append("missing same-read reached-audience geography")
        if not valid_num(reach) or reach <= 0 or not valid_num(pct) or not 0 <= pct <= 100:
            reasons.append("missing valid same-read reach and US percentage")
        if not job.get("lineage_valid") or job.get("delivery_mode") != "normal_reel" or job.get("paid") is not False:
            reasons.append("Normal organic delivery or creative lineage unverified")
        value = {"job_id": job_id, "measurement": copy.deepcopy(measurement), "age_hours": age,
                 "eligible": not reasons, "reasons": reasons, "captured_at": measurement["captured_at"]}
        value["id"] = "USR-READ-" + digest(value)[:24]
        existing = next((s for s in data["snapshots"] if s["id"] == value["id"]), None)
        if existing:
            return existing
        data["snapshots"].append(value)
        job["attempts"] += 1
        if reasons:
            job["next_attempt_at"] = stamp(measured_at + timedelta(minutes=1))
        if not reasons:
            job.update(status="complete", snapshot_id=value["id"])
        elif measurement.get("status") == "LOGIN_REQUIRED":
            data["paused"][job["profile_id"]] = {"reason": "LOGIN_REQUIRED", "at": stamp(measured_at)}
        elif job["attempts"] >= 3:
            job["status"] = "failed"
        return copy.deepcopy(value)


def resume(profile_id):
    with transaction() as data:
        data["paused"].pop(profile_id, None)


def due_jobs(now=None):
    now = now or utcnow()
    with transaction() as data:
        for job in data["jobs"]:
            if job["status"] == "pending" and now > instant(job["expires_at"]):
                job["status"] = "expired"
        return [copy.deepcopy(j) for j in data["jobs"] if j["status"] == "pending" and
                j["attempts"] < 3 and j["profile_id"] not in data["paused"] and
                instant(j.get("next_attempt_at") or j["due_at"]) <= now <= instant(j["expires_at"])]


def evidence(camp):
    read_policy(camp)
    data = read()
    urls = {url.rstrip("/") for v in camp.get("variants") or [] for url in v.get("reels") or []}
    jobs = [j for j in data["jobs"] if j["test_id"] == camp["id"] and j["reel_url"].rstrip("/") in urls and
            j["profile_id"] == camp.get("profile_id") and str(j["test_version"]) == str(camp.get("test_version") or 1)]
    reads = {s["id"]: s for s in data["snapshots"]}
    selected, seen = [], set()
    for job in jobs:
        if job.get("snapshot_id") in reads and job["reel_url"] not in seen:
            selected.append((job, reads[job["snapshot_id"]]))
            seen.add(job["reel_url"])
    count = len(selected)
    design_reels = _design_reels(camp)
    target = (design_reels if isinstance(camp.get("test_design"), dict) else
              max(9, int(camp.get("target_reel_count") or 9)) if camp.get("ofm_stage") == "account_qualification"
              else int(camp.get("target_reel_count") or 9))
    complete = len(urls) >= target and len(jobs) == len(urls) and count == len(jobs)
    numerator = sum(s["measurement"]["accounts_reached"] * s["measurement"]["organic_us_pct"] / 100 for _, s in selected)
    denominator = sum(s["measurement"]["accounts_reached"] for _, s in selected)
    rows = []
    for j, s in selected:
        m = s["measurement"]
        rows.append({"id": j["reel_variant_id"], "execution_concept_id": j["execution_concept_id"],
                     "accounts_reached": m["accounts_reached"], "usr_numerator": m["accounts_reached"] * m["organic_us_pct"] / 100,
                     "usr_denominator": m["accounts_reached"], "snapshot_id": s["id"], "read_age_hours": s["age_hours"],
                     **{k: m[k] for k in ("views", "profile_visits", "three_second_watch_pct", "skip_pct") if k in m}})
    return {"sample": {"reels": count, "combined_reach": denominator or None,
                       "sample_complete": complete, "equal_age_complete": complete},
            "metrics": {"usr_numerator": numerator if complete else None,
                        "usr_denominator": denominator if complete else None,
                        "usr": round(numerator / denominator * 100, 4) if complete and denominator else None,
                        "usr_source": "immutable_timed_reel_snapshots", "reel_variants": rows},
            "jobs": jobs, "selected_reads": [s for _, s in selected],
            "attempts": [s for s in data["snapshots"] if s["job_id"] in {j["id"] for j in jobs}],
            "missing": [j["id"] for j in jobs if not j.get("snapshot_id")] +
                       ["missing_job:" + url for url in sorted(urls - {j["reel_url"].rstrip("/") for j in jobs})],
            "final_read_at": max((s["captured_at"] for _, s in selected), default=None) if complete else None,
            "account_pause": data["paused"].get(camp.get("profile_id"))}


def review_packet(camp):
    data = read()
    binding = next((b for b in data["bindings"] if b["test_id"] == camp["id"]), None)
    ref = (binding or {}).get("package")
    return {"test_id": camp["id"], "profile_id": camp.get("profile_id"), "binding": binding,
            "package": package(ref, data) if ref else None,
            "produced": [r for r in data["produced"] if r["package"] == ref],
            "health_and_setup": copy.deepcopy(camp.get("ofm_validation") or {}),
            "evidence": evidence(camp), "v2": v2_availability(camp) if camp.get("ofm_stage") == "account_qualification" else None,
            "causal_conclusion": None, "automatic_creative_changes": False}
