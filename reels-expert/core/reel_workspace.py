"""Shared EC and Reel workspace.

The VPS owns episode_cards.json. Drafts may be incomplete; approval and
production still use the existing Execution Concept validator and spend gates.
Codex can submit one finished update over the configured SSH connection.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import stat
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

try:
    from . import state as S
except ImportError:
    import state as S

ROOT = Path(__file__).resolve().parent.parent
CARDS = ROOT / "state" / "episode_cards.json"
LOCK = ROOT / "state" / ".episode_cards.lock"
MEDIA = ROOT / "uploads" / "reel-workspace"
DNA_FIELDS = ("hook", "situation", "trigger", "central_action", "viewer_question", "payoff")
STAGES_WITH_NINE = {"account_qualification", "stage_a", "stage_b", "usr_repair", "pvr_repair"}


def _matrix(test: dict) -> tuple[int, int]:
    """(ECs, RVs per EC) the test declared: its own Test design, else the historical 3 x 3."""
    design = (test or {}).get("test_design")
    try:
        return int(design["ecs"]), int(design["rvs_per_ec"])
    except (TypeError, KeyError, ValueError):
        return 3, 3
EXTENSIONS = {".mp4", ".mov", ".webm", ".m4v", ".png", ".jpg", ".jpeg", ".webp"}
STATUSES = {"draft", "in_review", "awaiting_operator_ec_approval", "approved", "rejected"}
CREATIVE_EXCLUDED = {"workspace", "status", "created_at", "updated_at", "owned_evidence",
                     "evidence_status", "approved_plan", "approved_plan_id"}
RV_RUNTIME = {"output", "qa_status", "queue_item_id", "completed_at", "published_url",
              "published_at", "linked_at", "publication_sync", "output_history",
              "output_creative_revision", "output_creative_digest"}


class RevisionConflict(ValueError):
    pass


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _id(value) -> str:
    if isinstance(value, dict):
        value = value.get("id") or value.get("label") or value.get("name")
    return str(value or "").strip()


@contextmanager
def _locked():
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    # All account-bound card writes use the same outer lock as Test management.
    # This prevents a Test reassignment between assignment validation and save.
    with S.campaigns_lock(), LOCK.open("a+b") as handle:
        handle.seek(0)
        handle.write(b"0")
        handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == "nt":
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _read() -> dict:
    if not CARDS.exists():
        return {"version": 1, "cards": []}
    value = json.loads(CARDS.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or not isinstance(value.get("cards"), list):
        raise ValueError("episode_cards.json is malformed; no workspace data was changed")
    return value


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


def _write(value: dict) -> None:
    CARDS.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="episode_cards_", suffix=".tmp", dir=CARDS.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        _keep_access(CARDS, name)
        os.replace(name, CARDS)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def creative_payload(card: dict) -> dict:
    """The reviewable content, excluding changing status and measured results."""
    content = {key: copy.deepcopy(value) for key, value in card.items()
               if key not in CREATIVE_EXCLUDED}
    content["variants"] = [{key: copy.deepcopy(value) for key, value in row.items()
                            if key not in RV_RUNTIME} for row in (card.get("variants") or [])]
    work = card.get("workspace") or {}
    content["workspace"] = {key: copy.deepcopy(work.get(key)) for key in
                            ("source_url", "source_media_url", "format_label", "production")
                            if work.get(key) not in (None, "")}
    return content


def creative_digest(card: dict) -> str:
    raw = json.dumps(creative_payload(card), sort_keys=True, ensure_ascii=False,
                     separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _creative_snapshot(card: dict, revision: int, *, migrated: bool = False) -> dict:
    return {"creative_revision": revision, "digest": creative_digest(card),
            "content": creative_payload(card), "captured_at": _now(), "migration_snapshot": migrated}


def get_creative_version(ec_id: str, revision: int) -> dict | None:
    card = get_card(ec_id)
    if not card:
        return None
    return next((copy.deepcopy(row) for row in ((card.get("workspace") or {}).get("creative_versions") or [])
                 if int(row.get("creative_revision") or 0) == int(revision)), None)


def _publication_index() -> dict[str, list[dict]]:
    try:
        from . import reel_lineage as RL
    except ImportError:
        import reel_lineage as RL
    found: dict[str, list[dict]] = {}
    for row in RL.records():
        ec_id = str(row.get("execution_concept_id") or "")
        url = str(row.get("reel_url") or "")
        if ec_id and url and row.get("evidence_domain", "reel") == "reel":
            found.setdefault(ec_id, []).append({"rv_id": row.get("reel_variant_id"), "url": url,
                                                  "published_at": row.get("published_at"),
                                                  "test_id": row.get("test_id"),
                                                  "campaign_version": row.get("campaign_version")})
    return found


def publication_links(ec_id: str) -> list[dict]:
    try:
        from . import reel_lineage as RL
    except ImportError:
        import reel_lineage as RL
    card = get_card(ec_id)
    if not card:
        return []
    links = _publication_index().get(ec_id, [])
    for rv in card.get("variants") or []:
        if rv.get("published_url"):
            links.append({"rv_id": rv.get("id"), "url": rv["published_url"],
                          "published_at": rv.get("published_at")})
    unique = {}
    for row in links:
        key = (row.get("rv_id"), RL.canonical_url(row.get("url")))
        unique[key] = {**unique.get(key, {}), **{k: v for k, v in row.items() if v is not None}}
    return list(unique.values())


def can_purge(ec_id: str) -> bool:
    card = get_card(ec_id)
    if not card or any(row.get("output") or row.get("published_url") for row in (card.get("variants") or [])):
        return False
    if _publication_index().get(ec_id):
        return False
    return not any(row.get("execution_concept_id") == ec_id for row in S.get_gen_queue())


_RO_INDEX = [None, None]   # speed2-1203: [the shared campaigns list, {id: its first row}]
_get_campaign_at_import = S.get_campaign


def _campaign_ro(cid: str):
    """speed2-1203 (40-account stress test: get_campaign copied a Test per lineage row, 8% of slot_plan). A Test for _summary's
    read-only check of its variants' Reels, from one {id: row} index per shared parse of campaigns.json (state.campaigns_readonly,
    v280). READ ONLY. Falls back to S.get_campaign when state.py is older, a test replaced get_campaign, or a row is not a dict."""
    ro = getattr(S, "campaigns_readonly", None)
    if ro is None or S.get_campaign is not _get_campaign_at_import:
        return S.get_campaign(cid)
    camps = ro()
    if _RO_INDEX[0] is not camps:
        if not isinstance(camps, list) or not all(isinstance(c, dict) for c in camps):
            return S.get_campaign(cid)
        idx = {}
        for c in camps:
            try:
                idx.setdefault(c.get("id"), c)
            except TypeError:         # an unhashable id matches nothing, as in get_campaign
                pass
        _RO_INDEX[:] = [camps, idx]
    return _RO_INDEX[1].get(cid)


def _summary(card: dict, lineage_links: list[dict] | None = None) -> dict:
    work = card.get("workspace") or {}
    assignments = work.get("test_assignments") or []
    variants = card.get("variants") or []
    rv_ids = {row.get("id") for row in variants}
    published = {row.get("rv_id") for row in (lineage_links or [])
                 if row.get("url") and row.get("rv_id") in rv_ids}
    published.update(row.get("id") for row in variants if row.get("published_url"))
    outputs = sum(bool(row.get("output")) for row in variants)
    qa_passed = sum(row.get("qa_status") == "passed" for row in variants)
    try:
        from . import reel_lineage as RL
    except ImportError:
        import reel_lineage as RL
    linked = set()
    for row in lineage_links or []:
        test = _campaign_ro(str(row.get("test_id") or ""))   # speed2-1203: read only (its variants' Reels are compared)
        if row.get("rv_id") in rv_ids and test and any(
                RL.canonical_url(row.get("url")) in
                {RL.canonical_url(url) for url in (variant.get("reels") or [])}
                for variant in test.get("variants") or []
                if str(variant.get("version")) == str(row.get("campaign_version"))):
            linked.add(row["rv_id"])
    required = len(variants)
    status = work.get("status") or str(card.get("status") or "draft").lower()
    lifecycle = ("trash" if work.get("deleted_at") else "archived" if work.get("archived_at") else
                 "published" if required and len(published) >= required else
                 "produced" if required and outputs >= required and not published else
                 "in_progress" if outputs or published else "approved" if status == "approved" else
                 "review" if status in {"in_review", "awaiting_operator_ec_approval"} else "draft")
    return {
        "id": card.get("id"), "title": work.get("title") or card.get("premise") or card.get("story") or card.get("id"),
        "status": status, "lifecycle": lifecycle,
        "stage": card.get("stage"), "profile_id": work.get("profile_id"),
        "strategy_cluster": card.get("strategy_cluster"), "format": card.get("format"),
        "test_ids": [row.get("test_id") for row in assignments if row.get("test_id")],
        "variant_count": required, "required_variant_count": required,
        "generated_count": outputs, "produced_count": outputs, "qa_passed_count": qa_passed,
        "published_count": len(published), "published_variant_count": len(published),
        "test_linked_variant_count": len(linked),
        "archived": bool(work.get("archived_at")), "trashed": bool(work.get("deleted_at")),
        "revision": work.get("revision", 0), "updated_at": work.get("updated_at") or card.get("updated_at"),
        "source_url": work.get("source_url"),
        "task_id": work.get("task_id"),          # mk1127: the Production Test's work ticket (bridge_draft_job task_id)
    }


def production_task_id(card: dict) -> str | None:
    """mk1127 (Vincent 2026-11-27 "Yes, fix all"): the HoleOS task (work ticket) of the card's live Production Test, as
    production_autorelease.task_for_test gives it (the task_id the bridge jobs of that Test use). None off Production."""
    for row in (card.get("workspace") or {}).get("test_assignments") or []:
        tid = str((row or {}).get("test_id") or "") if isinstance(row, dict) else ""
        test = S.get_campaign(tid) if tid else None
        if not test or test.get("ofm_stage") != "production" or test.get("archived"):
            continue
        try:
            try:
                from . import production_autorelease as AR
            except ImportError:
                import production_autorelease as AR
            task = AR.task_for_test(tid)
        except Exception:  # noqa: BLE001
            task = None
        if task:
            return task
    return None


def stamp_task_ids(test_ids=None, *, dry: bool = False, actor: str = "mk1127 task stamp") -> dict:
    """mk1127: write workspace.task_id on the live cards of Production Tests through save_card (the creative digest and the
    approval are unchanged: workspace.task_id is not creative content). Idempotent; archived / trashed cards are left alone."""
    want = set(test_ids or [])
    out = {"dry": dry, "stamped": [], "skipped": []}
    for card in _read()["cards"]:
        if not isinstance(card, dict):
            continue
        work = card.get("workspace") or {}
        if work.get("archived_at") or work.get("deleted_at"):
            continue
        tids = {r.get("test_id") for r in work.get("test_assignments") or [] if isinstance(r, dict)}
        if want and not (tids & want):
            continue
        task = production_task_id(card)
        if not task or work.get("task_id") == task:
            continue
        if not dry:
            try:
                save_card({"id": card["id"], "workspace": {"task_id": task}}, expected_revision=int(work.get("revision") or 0),
                          actor=actor)
            except ValueError as exc:
                out["skipped"].append({"id": card["id"], "why": str(exc)[:160]})
                continue
        out["stamped"].append({"id": card["id"], "task_id": task})
    return out


def list_cards(*, test_id: str = "", profile_id: str = "", status: str = "",
               include_archived: bool = False, include_trashed: bool = False) -> list[dict]:
    published = _publication_index()
    rows = [_summary(row, published.get(str(row.get("id") or ""), []))
            for row in _read()["cards"] if isinstance(row, dict)]
    if not include_archived:
        rows = [row for row in rows if not row["archived"]]
    if not include_trashed:
        rows = [row for row in rows if not row["trashed"]]
    if test_id:
        rows = [row for row in rows if test_id in row["test_ids"]]
    if profile_id:
        rows = [row for row in rows if row["profile_id"] == profile_id]
    if status:
        rows = [row for row in rows if row["status"] == status]
    return sorted(rows, key=lambda row: str(row.get("updated_at") or ""), reverse=True)


def query_cards(*, view: str = "active", test_id: str = "", search: str = "",
                page: int = 1, limit: int = 18) -> dict:
    views = {"active", "draft", "review", "approved", "in_progress", "produced", "published", "archived", "trash"}
    if view not in views:
        raise ValueError("unknown workspace filter")
    rows = list_cards(include_archived=True, include_trashed=True)
    counts = {key: sum(row["lifecycle"] == key for row in rows) for key in views if key != "active"}
    counts["active"] = sum(not row["archived"] and not row["trashed"] for row in rows)
    rows = [row for row in rows if ((not row["archived"] and not row["trashed"]) if view == "active"
                                  else row["lifecycle"] == view)]
    if test_id == "__unassigned__":
        rows = [row for row in rows if not row["test_ids"]]
    elif test_id:
        rows = [row for row in rows if test_id in row["test_ids"]]
    term = search.strip().casefold()
    if term:
        rows = [row for row in rows if term in " ".join(str(row.get(key) or "")
                for key in ("id", "title", "strategy_cluster", "format", "profile_id")).casefold()]
    limit = max(1, min(int(limit), 60))
    page = max(1, int(page))
    start = (page - 1) * limit
    return {"cards": rows[start:start + limit], "total": len(rows), "page": page, "limit": limit,
            "has_more": start + limit < len(rows), "counts": counts}


def get_card(ec_id: str) -> dict | None:
    return next((row for row in _read()["cards"] if row.get("id") == ec_id), None)


def set_visibility(ec_id: str, action: str, *, expected_revision: int, actor: str = "operator") -> dict:
    if action not in {"archive", "restore", "trash", "untrash"}:
        raise ValueError("unknown workspace visibility action")
    with _locked():
        data = _read()
        card = next((row for row in data["cards"] if row.get("id") == ec_id), None)
        if not card:
            raise ValueError("EC not found")
        work = dict(card.get("workspace") or {})
        revision = int(work.get("revision") or 0)
        if revision != int(expected_revision):
            raise RevisionConflict(f"EC changed since you opened it (current revision {revision}); reload before changing it")
        if action == "archive":
            if work.get("deleted_at"):
                raise ValueError("restore the EC from Trash before archiving")
            work["archived_at"] = work.get("archived_at") or _now()
        elif action == "restore":
            work.pop("archived_at", None)
        elif action == "trash":
            work["deleted_at"] = work.get("deleted_at") or _now()
        else:
            work.pop("deleted_at", None)
        work["revision"] = revision + 1
        work["updated_at"] = _now()
        work.setdefault("history", []).append({"revision": work["revision"], "at": work["updated_at"],
                                                "actor": actor, "event": action})
        card["workspace"] = work
        card["updated_at"] = work["updated_at"]
        _write(data)
    return card


def _sync_publication(ec_id: str, rv_id: str) -> dict:
    """Retryable two-store handoff; the RV is linked only after Test readback."""
    try:
        from . import funnels as F, reel_lineage as RL
    except ImportError:
        import funnels as F
        import reel_lineage as RL
    card = get_card(ec_id)
    variant = next((row for row in (card or {}).get("variants") or [] if row.get("id") == rv_id), None)
    pending = (variant or {}).get("publication_sync") or {}
    if pending.get("status") != "pending":
        return card
    test = S.get_campaign(pending["test_id"])
    if not test:
        raise ValueError("assigned Test is unavailable; publication remains pending")
    version = str(pending["campaign_version"])
    test_variant = next((row for row in test.get("variants") or []
                         if str(row.get("version")) == version), None)
    if not test_variant:
        raise ValueError("selected Test version is unavailable; publication remains pending")
    extra = {"execution_concept_id": ec_id, "reel_variant_id": rv_id,
             "creative_revision": pending["creative_revision"],
             "creative_digest": pending["creative_digest"],
             "campaign_version": version, "published_at": pending["published_at"],
             "queue_item_id": variant.get("queue_item_id"),
             "delivery_mode": ((card.get("workspace") or {}).get("production") or {}).get("delivery_mode") or card.get("delivery_mode"),
             "paid": ((card.get("workspace") or {}).get("production") or {}).get("paid", card.get("paid"))}
    preview = RL.campaign_payload(test["profile_id"], pending["url"], test,
                                  test_variant, supplemental=extra)
    verdict = RL.validate(preview)
    if not verdict["valid"]:
        raise ValueError("Test lineage is incomplete: " + ", ".join(verdict["missing"]))
    F.add_reels_to_variant(test["id"], version, [pending["url"]],
                           lineage_by_url={pending["url"]: extra})
    bound = RL.get(test["profile_id"], pending["url"])
    current = S.get_campaign(test["id"]) or {}
    included = any(pending["url"] in (row.get("reels") or []) for row in current.get("variants") or []
                   if str(row.get("version")) == version)
    if not bound or not RL.validate(bound)["valid"] or not included:
        missing = (RL.validate(bound)["missing"] if bound else ["Reel lineage"])
        raise ValueError("publication has not reached both Test records; retry the pending link " +
                         str({"missing": missing, "test_sample_included": included}))
    with _locked():
        data = _read()
        card = next(row for row in data["cards"] if row.get("id") == ec_id)
        variant = next(row for row in card.get("variants") or [] if row.get("id") == rv_id)
        current_pending = variant.get("publication_sync") or {}
        if current_pending.get("url") != pending["url"]:
            raise RevisionConflict("publication changed during Test linking")
        variant["published_url"] = pending["url"]
        variant["published_at"] = pending["published_at"]
        variant["publication_sync"] = {**pending, "status": "linked", "linked_at": _now()}
        work = card.setdefault("workspace", {})
        work["revision"] = int(work.get("revision") or 0) + 1
        work["updated_at"] = _now()
        work.setdefault("history", []).append({"revision": work["revision"],
                                                "at": work["updated_at"], "actor": "system",
                                                "event": "test_linked", "rv_id": rv_id,
                                                "test_id": test["id"]})
        card["updated_at"] = work["updated_at"]
        _write(data)
    if (current.get("measurement_policy") or {}).get("schema_version") == "usr-timed.v1":
        try:
            from . import usr_workflow as U
        except ImportError:
            import usr_workflow as U
        current = F.activate_qualification_clock(current, RL.records(test_id=test["id"]))
        U.prepare_jobs(current, RL.records(test_id=test["id"]))
    return card


def mark_published(ec_id: str, rv_id: str, *, url: str, expected_revision: int,
                   test_id: str = "", campaign_version: str = "",
                   published_at: str = "", actor: str = "operator") -> dict:
    try:
        from . import reel_lineage as RL
    except ImportError:
        import reel_lineage as RL
    url = str(url or "").strip()
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("paste the live post's HTTPS URL")
    if not published_at:
        raise ValueError("record the live post timestamp before linking")
    try:
        datetime.fromisoformat(published_at.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("published_at must be an ISO date and time") from None
    with _locked():
        data = _read()
        card = next((row for row in data["cards"] if row.get("id") == ec_id), None)
        if not card:
            raise ValueError("EC not found")
        work = dict(card.get("workspace") or {})
        revision = int(work.get("revision") or 0)
        if revision != int(expected_revision):
            raise RevisionConflict(f"EC changed since you opened it (current revision {revision}); reload before linking the post")
        variant = next((row for row in (card.get("variants") or []) if row.get("id") == rv_id), None)
        if not variant:
            raise ValueError("RV does not belong to this EC")
        if variant.get("published_url") and RL.canonical_url(variant["published_url"]) == RL.canonical_url(url):
            return card
        if variant.get("published_url"):
            raise ValueError("published RV lineage is locked; use an owner-reviewed correction")
        assignments = {row.get("test_id"): row for row in work.get("test_assignments") or []}
        if not test_id:
            if len(assignments) != 1:
                raise ValueError("select the declared Test for this Reel")
            test_id = next(iter(assignments))
        if test_id not in assignments:
            raise ValueError("assign this EC to the declared Test first")
        test = S.get_campaign(test_id)
        if not test or test.get("evidence_domain", "reel") != "reel" or test.get("archived"):
            raise ValueError("select an active Reel Test")
        if test.get("profile_id") != work.get("profile_id"):
            raise ValueError("Test account does not match this EC")
        versions = [str(row.get("version")) for row in test.get("variants") or []]
        if not campaign_version and len(versions) == 1:
            campaign_version = versions[0]
        if not campaign_version or str(campaign_version) not in versions:
            raise ValueError("select the declared Test version")
        if not (assignments[test_id].get("creative_digest") and
                assignments[test_id].get("creative_revision")):
            raise ValueError("Test assignment needs a saved creative version")
        existing_pending = variant.get("publication_sync") or {}
        if existing_pending.get("status") == "pending":
            if existing_pending.get("url") != url:
                raise ValueError("finish the pending publication link before changing its URL")
            # The retry path below is idempotent.
            retry = True
        else:
            retry = False
        linked = _publication_index()
        if any(row.get("rv_id") == rv_id and RL.canonical_url(row.get("url")) != RL.canonical_url(url)
               for row in linked.get(ec_id, [])):
            raise ValueError("this RV has a different scored lineage URL; correct that record first")
        if any(RL.canonical_url(row.get("url")) == RL.canonical_url(url)
               for other_id, rows in linked.items() if other_id != ec_id for row in rows):
            raise ValueError("this post URL is already linked to another EC")
        for other in data["cards"]:
            if other.get("id") != ec_id and any(RL.canonical_url(row.get("published_url")) == RL.canonical_url(url)
                                                 for row in (other.get("variants") or []) if row.get("published_url")):
                raise ValueError("this post URL is already linked to another EC")
        if not retry:
            assignment = assignments[test_id]
            variant["publication_sync"] = {"status": "pending", "url": url,
                                           "test_id": test_id,
                                           "campaign_version": str(campaign_version),
                                           "creative_revision": assignment["creative_revision"],
                                           "creative_digest": assignment["creative_digest"],
                                           "published_at": published_at}
            work["revision"] = revision + 1
            work["updated_at"] = _now()
            work.setdefault("history", []).append({"revision": work["revision"],
                                                    "at": work["updated_at"], "actor": actor,
                                                    "event": "post_link_pending", "rv_id": rv_id,
                                                    "test_id": test_id})
            card["workspace"] = work
            card["updated_at"] = work["updated_at"]
            _write(data)
    return _sync_publication(ec_id, rv_id)


def retry_publications() -> dict:
    linked, pending = [], []
    for card in _read()["cards"]:
        for rv in card.get("variants") or []:
            if (rv.get("publication_sync") or {}).get("status") != "pending":
                continue
            try:
                _sync_publication(card["id"], rv["id"])
                linked.append({"ec_id": card["id"], "rv_id": rv["id"]})
            except (ValueError, RuntimeError, PermissionError, RevisionConflict) as exc:
                pending.append({"ec_id": card["id"], "rv_id": rv["id"],
                                "error": str(exc)[:180]})
    return {"linked": linked, "pending": pending}


def finalize_test_read(test_id: str) -> dict:
    """Project a valid final Reel read into the owned EC bank with source versions."""
    try:
        from . import funnels as F, reel_lineage as RL
    except ImportError:
        import funnels as F
        import reel_lineage as RL
    camp = S.get_campaign(test_id)
    if not camp or camp.get("evidence_domain", "reel") != "reel":
        raise ValueError("select a declared Reel Test")
    payload = F.iterative_campaign_payload(camp)
    decision = F.evaluate_campaign(camp)
    sample = payload.get("sample") or {}
    if decision.get("gate_status") not in {"PASS", "BELOW_TARGET"} or (
            (sample.get("sample_complete", sample.get("complete")) is not True) or
            (sample.get("equal_age_complete", sample.get("equal_age")) is not True)):
        raise ValueError("wait for a valid full-sample, equal-age final Reel read")
    final_day = str(camp.get("final_read_at") or camp.get("end") or "")[:10]
    if not final_day or datetime.fromisoformat(final_day).date() > datetime.now().date():
        raise ValueError("the declared final read date has not arrived")
    attention = ((decision.get("measurements") or {}).get("attention") or {})
    ec_scores = {str(row.get("id")): row for row in attention.get("execution_concepts") or []
                 if row.get("qualified") is True}
    scored_rvs = attention.get("variants") or []
    sample_urls = {RL.canonical_url(url) for variant in camp.get("variants") or []
                   for url in (variant.get("reels") or []) if url}
    lineage = [row for row in RL.records(test_id=test_id)
               if row.get("reel_url") in sample_urls and RL.validate(row)["valid"]]
    eligible = {}
    with _locked():
        data = _read()
        cards = {str(row.get("id")): row for row in data["cards"]}
        for ec_id, score in ec_scores.items():
            card = cards.get(ec_id)
            assignment = next((row for row in ((card or {}).get("workspace") or {}).get("test_assignments") or []
                               if row.get("test_id") == test_id), None)
            if not card or not assignment:
                continue
            version = int(assignment.get("creative_revision") or 0)
            digest = str(assignment.get("creative_digest") or "")
            snapshot = next((row for row in ((card.get("workspace") or {}).get("creative_versions") or [])
                             if int(row.get("creative_revision") or 0) == version and row.get("digest") == digest), None)
            rv_ids = {row.get("id") for row in scored_rvs
                      if row.get("execution_concept_id") == ec_id}
            matched = {row.get("reel_variant_id") for row in lineage
                       if row.get("execution_concept_id") == ec_id and
                       str(row.get("creative_revision") or "") == str(version) and
                       row.get("creative_digest") == digest}
            saved_rvs = {row.get("id") for row in ((snapshot or {}).get("content") or {}).get("variants") or []}
            if snapshot and len(rv_ids) == _matrix(camp)[1] and rv_ids.issubset(saved_rvs) and rv_ids.issubset(matched):
                eligible[ec_id] = {"score": score, "creative_revision": version,
                                   "creative_digest": digest}
        audit = {"test_id": test_id, "test_version": camp.get("test_version") or camp.get("ofm_version"),
                 "stage": camp.get("ofm_stage"), "gate_status": decision.get("gate_status"),
                 "evidence_result": decision.get("evidence_result"),
                 "first_failed_kpi": decision.get("first_failed_kpi"),
                 "final_read_at": final_day, "qualified_ec_ids": sorted(ec_scores),
                 "promoted_ec_ids": sorted(eligible), "unlinked_ec_ids": sorted(set(ec_scores) - set(eligible))}
        read_hash = hashlib.sha256(json.dumps({"audit": audit, "scores": ec_scores,
            "sample_urls": sorted(sample_urls)}, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
        audit["read_id"] = "READ-" + read_hash[:16]
        if any(row.get("read_id") == audit["read_id"] for row in data.get("final_reads") or []):
            return audit
        for card in data["cards"]:
            evidence = card.get("owned_evidence") or {}
            if evidence.get("source") == "final_read" and evidence.get("test_id") == test_id:
                card.pop("owned_evidence", None)
                card.pop("evidence_status", None)
        for ec_id, item in eligible.items():
            card = cards[ec_id]
            card["owned_evidence"] = {
                "source": "final_read", "status": "qualified", "test_id": test_id,
                "read_id": audit["read_id"], "test_gate_status": audit["gate_status"],
                "evidence_result": audit["evidence_result"],
                "creative_revision": item["creative_revision"],
                "creative_digest": item["creative_digest"],
                "measurements": item["score"], "recorded_at": _now(),
            }
            card["evidence_status"] = "qualified"
        data.setdefault("final_reads", []).append({**audit, "recorded_at": _now()})
        _write(data)
    return audit


def purge_card(ec_id: str, *, expected_revision: int) -> dict:
    """Permanently remove only a trashed plan with no production or scored lineage."""
    with _locked():
        data = _read()
        card = next((row for row in data["cards"] if row.get("id") == ec_id), None)
        if not card:
            raise ValueError("EC not found")
        work = card.get("workspace") or {}
        if int(work.get("revision") or 0) != int(expected_revision):
            raise RevisionConflict("EC changed since you opened it; reload before deleting")
        if not work.get("deleted_at"):
            raise ValueError("move the EC to Trash before deleting it permanently")
        if any(row.get("output") or row.get("published_url") for row in (card.get("variants") or [])):
            raise ValueError("produced or published Reels stay in Trash for audit")
        if _publication_index().get(ec_id):
            raise ValueError("published Test lineage protects this EC from permanent deletion")
        if any(row.get("execution_concept_id") == ec_id for row in S.get_gen_queue()):
            raise ValueError("production queue history protects this EC from permanent deletion")
        data["cards"].remove(card)
        _write(data)
    return {"id": ec_id, "deleted": True}


def _format_matches(card: dict, test: dict) -> bool:
    target = _id(test.get("format")).lower().replace(" ", "_")
    actual = _id((card.get("workspace") or {}).get("format_label") or card.get("format")).lower().replace(" ", "_")
    return not target or not actual or target == actual or (target == "talking_head" and "talking_head" in actual)


def _test_assignment(card: dict, test_id: str) -> dict:
    try:
        from . import funnels as F
    except ImportError:
        import funnels as F
    test = S.get_campaign(test_id)
    if not test or not F.is_deterministic_campaign(test) or test.get("archived") or test.get("evidence_domain", "reel") != "reel":
        raise ValueError("select a current deterministic Reel Test ID")
    stage = str(test.get("ofm_stage") or "").strip()
    existing_stage = str(card.get("stage") or "").strip()
    if existing_stage and stage != existing_stage:
        # C1/C2 reuse a parent story through a fresh treatment/Format assignment.
        if stage not in {"c1", "c2"}:
            raise ValueError(f"EC stage {existing_stage} conflicts with Test stage {stage}")
    cluster = _id(test.get("strategy_cluster"))
    if _id(card.get("strategy_cluster")) and cluster and _id(card.get("strategy_cluster")) != cluster:
        raise ValueError("EC vertical conflicts with the selected Test")
    profile = str(test.get("profile_id") or "")
    current_profile = str((card.get("workspace") or {}).get("profile_id") or "")
    if current_profile and profile and current_profile != profile:
        raise ValueError("EC account conflicts with the selected Test")
    if not _format_matches(card, test) and stage != "c2":
        raise ValueError("EC Format conflicts with the selected Test")
    return {
        "test_id": test_id, "stage": stage, "profile_id": profile,
        "strategy_cluster_id": cluster, "format": _id(test.get("format")),
        "test_version": test.get("test_version") or test.get("ofm_version"),
        "assigned_at": _now(), "ec_revision": (card.get("workspace") or {}).get("revision", 0),
        "creative_revision": (card.get("workspace") or {}).get("creative_revision") or 1,
        "creative_digest": (card.get("workspace") or {}).get("creative_digest") or creative_digest(card),
    }


def save_card(payload: dict, *, expected_revision: int | None = None, actor: str = "codex") -> dict:
    if not isinstance(payload, dict):
        raise ValueError("EC update must be an object")
    ec_id = str(payload.get("id") or "").strip() or "EC-DRAFT-" + secrets.token_hex(5).upper()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{1,99}", ec_id):
        raise ValueError("EC ID must be 2-100 letters, numbers, dots, underscores or dashes")
    with _locked():
        data = _read()
        rows = data["cards"]
        current = next((row for row in rows if row.get("id") == ec_id), None)
        old_revision = int(((current or {}).get("workspace") or {}).get("revision") or 0)
        if current and ((current.get("workspace") or {}).get("archived_at") or
                        (current.get("workspace") or {}).get("deleted_at")):
            raise ValueError("restore this EC before editing it")
        if current and expected_revision is None:
            raise RevisionConflict("expected_revision is required when updating an existing EC")
        if expected_revision is not None and int(expected_revision) != old_revision:
            raise RevisionConflict(f"EC changed since you opened it (current revision {old_revision}); reload before saving")
        candidate = copy.deepcopy(current) if current else {"id": ec_id, "schema_version": "execution-concept.v2"}
        if "usr_package" in payload and payload["usr_package"]:
            try:
                from . import usr_workflow as U
            except ImportError:
                import usr_workflow as U
            ref = payload["usr_package"]
            if not isinstance(ref, dict) or U.package(ref) is None:
                raise ValueError("USR package version not found")
        # Existing source reviews and constraints survive a partial UI/Codex update.
        for key, value in payload.items():
            if key in {"id", "workspace"}:
                continue
            if key in {"owned_evidence", "evidence_status", "approved_plan", "approved_plan_id"}:
                if current and value == current.get(key):
                    continue
                raise ValueError(f"{key} is controlled by the evidence or production workflow")
            candidate[key] = value
        if current and "variants" in payload:
            old_by_id = {str(row.get("id")): row for row in (current.get("variants") or [])}
            new_by_id = {str(row.get("id")): row for row in (candidate.get("variants") or [])}
            for rv_id, new in new_by_id.items():
                if rv_id not in old_by_id and any(key in new for key in RV_RUNTIME):
                    raise ValueError("new RV results must come from the output or publication action")
            for rv_id, old in old_by_id.items():
                if not any(old.get(key) for key in RV_RUNTIME):
                    continue
                if rv_id not in new_by_id:
                    raise ValueError("produced or published RVs cannot be removed or renamed")
                new = new_by_id[rv_id]
                if any(key in new and new[key] != old.get(key) for key in RV_RUNTIME):
                    raise ValueError("use the dedicated output or publication action for RV results")
                new.update({key: copy.deepcopy(old[key]) for key in RV_RUNTIME if key in old})
        work = dict(candidate.get("workspace") or {})
        updates = dict(payload.get("workspace") or {})
        if not isinstance(updates, dict):
            raise ValueError("workspace must be an object")
        forbidden = {"revision", "updated_at", "created_at", "history", "test_assignments",
                     "archived_at", "deleted_at", "last_actor", "creative_revision",
                     "creative_digest", "creative_versions", "approved_creative_revisions",
                     "treatment_parent_story", "treatment_parent_payoff"}
        for key in forbidden.intersection(updates):
            if current and updates[key] == work.get(key):
                updates.pop(key)
            else:
                raise ValueError("use assign or the workspace save action for controlled fields")
        prior_status = str(work.get("status") or "draft").lower()
        new_status = str(updates.get("status") or prior_status).lower()
        if new_status not in STATUSES:
            raise ValueError("unknown EC status")
        if prior_status == "approved" and new_status != "approved":
            raise ValueError("approved EC is locked; create a new version for further changes")
        work.update(updates)
        candidate["workspace"] = work
        if work.get("treatment_parent_story") is not None and candidate.get("story") != work["treatment_parent_story"]:
            raise ValueError("same-story treatment cannot change the parent story; make a fresh EC")
        if work.get("treatment_parent_payoff") is not None and (
                (candidate.get("dna") or {}).get("payoff") != work["treatment_parent_payoff"]):
            raise ValueError("a changed payoff needs a fresh EC")
        if prior_status == "approved" and current and creative_digest(candidate) != creative_digest(current):
            raise ValueError("approved EC content is locked; create a new EC or treatment revision")
        if new_status == "approved" and prior_status != "approved":
            try:
                from . import episode_cards as EC
            except ImportError:
                import episode_cards as EC
            verdict = EC.validate_card(candidate, [r for r in rows if r.get("id") != ec_id])
            if not verdict["valid"]:
                raise ValueError(json.dumps({"error": "EC approval validation failed", "verdict": verdict}, ensure_ascii=False))
        versions = list(work.get("creative_versions") or [])
        if current and not versions:
            versions.append(_creative_snapshot(current, 1, migrated=True))
        current_digest = creative_digest(current) if current else None
        changed_creative = current is None or creative_digest(candidate) != current_digest
        creative_revision = int(work.get("creative_revision") or 1)
        if current and changed_creative:
            creative_revision += 1
        work["creative_revision"] = creative_revision
        work["creative_digest"] = creative_digest(candidate)
        if changed_creative:
            versions.append(_creative_snapshot(candidate, creative_revision))
        work["creative_versions"] = versions
        work["status"] = new_status
        work["revision"] = old_revision + 1
        if new_status == "approved":
            approved = {int(value) for value in work.get("approved_creative_revisions") or []}
            approved.add(creative_revision)
            work["approved_creative_revisions"] = sorted(approved)
        if changed_creative and new_status != "approved" and not any(
                row.get("execution_concept_id") == ec_id for row in S.get_gen_queue()):
            for assigned in work.get("test_assignments") or []:
                if int(assigned.get("creative_revision") or 0) == creative_revision - 1:
                    assigned.update({"ec_revision": work["revision"],
                                     "creative_revision": creative_revision,
                                     "creative_digest": work["creative_digest"]})
        if not work.get("task_id"):          # mk1127: a card on a live Production Test names its work ticket
            try:
                _task = production_task_id(candidate)
            except Exception:  # noqa: BLE001
                _task = None
            if _task:
                work["task_id"] = _task
        work.setdefault("created_at", _now())
        work["updated_at"] = _now()
        work["last_actor"] = actor
        work.setdefault("test_assignments", [])
        work.setdefault("history", [])
        work["history"].append({"revision": work["revision"], "at": work["updated_at"],
                                "actor": actor, "event": "saved"})
        candidate["workspace"] = work
        candidate["status"] = {"draft": "DRAFT", "in_review": "AWAITING_OPERATOR_EC_APPROVAL",
                               "awaiting_operator_ec_approval": "AWAITING_OPERATOR_EC_APPROVAL",
                               "approved": "APPROVED", "rejected": "REJECTED"}[new_status]
        candidate["updated_at"] = work["updated_at"]
        if not current:
            rows.append(candidate)
        else:
            rows[rows.index(current)] = candidate
        _write(data)
    return candidate


def assign_test(ec_id: str, test_id: str, *, expected_revision: int, actor: str = "operator") -> dict:
    with _locked():
        data = _read()
        card = next((row for row in data["cards"] if row.get("id") == ec_id), None)
        if not card:
            raise ValueError("EC not found")
        work = dict(card.get("workspace") or {})
        if work.get("archived_at") or work.get("deleted_at"):
            raise ValueError("restore this EC before assigning it to a Test")
        revision = int(work.get("revision") or 0)
        if int(expected_revision) != revision:
            raise RevisionConflict(f"EC changed since you opened it (current revision {revision}); reload before assigning")
        if any(row.get("test_id") == test_id for row in work.get("test_assignments") or []):
            return card
        before_digest = creative_digest(card)
        assignment = _test_assignment(card, test_id)
        test = S.get_campaign(test_id) or {}
        try:
            from . import usr_workflow as U
        except ImportError:
            import usr_workflow as U
        binding = next((b for b in U.read()["bindings"] if b["test_id"] == test_id), None)
        if binding:
            if card.get("usr_package") and card["usr_package"] != binding["package"]:
                raise ValueError("EC and Test must use the same USR package version")
            card["usr_package"] = binding["package"]
        if not card.get("stage"):
            card["stage"] = assignment["stage"]
        if not card.get("strategy_cluster"):
            card["strategy_cluster"] = assignment["strategy_cluster_id"]
        if not card.get("format"):
            card["format"] = assignment["format"]
        if not work.get("profile_id"):
            work["profile_id"] = assignment["profile_id"]
        if not work.get("format_label"):
            work["format_label"] = assignment["format"]
        card["workspace"] = work
        if not work.get("creative_versions"):
            work["creative_versions"] = [_creative_snapshot(card, 1, migrated=True)]
            work["creative_revision"] = 1
            work["creative_digest"] = creative_digest(card)
        if creative_digest(card) != work.get("creative_digest"):
            work["creative_revision"] = int(work.get("creative_revision") or 1) + 1
            work["creative_digest"] = creative_digest(card)
            work["creative_versions"].append(_creative_snapshot(card, work["creative_revision"]))
            if work.get("status") == "approved":
                work["status"] = "in_review"
                card["status"] = "AWAITING_OPERATOR_EC_APPROVAL"
        if before_digest != creative_digest(card) and work.get("status") == "approved":
            work["status"] = "in_review"
            card["status"] = "AWAITING_OPERATOR_EC_APPROVAL"
        assignment["creative_revision"] = work["creative_revision"]
        assignment["creative_digest"] = work["creative_digest"]
        work.setdefault("test_assignments", []).append(assignment)
        if not work.get("task_id"):          # mk1127: assigned to a live Production Test -> its work ticket
            try:
                _task = production_task_id(card)
            except Exception:  # noqa: BLE001
                _task = None
            if _task:
                work["task_id"] = _task
        work["revision"] = revision + 1
        work["updated_at"] = _now()
        work.setdefault("history", []).append({"revision": work["revision"], "at": work["updated_at"],
                                                "actor": actor, "event": "assigned", "test_id": test_id})
        card["workspace"] = work
        card["updated_at"] = work["updated_at"]
        _write(data)
    return card


def new_treatment(ec_id: str, variant: dict, *, expected_revision: int,
                  actor: str = "codex") -> dict:
    """Open a same-story RV revision without mutating the approved version."""
    if not isinstance(variant, dict) or not str(variant.get("id") or "").strip():
        raise ValueError("new treatment needs an RV ID")
    with _locked():
        data = _read()
        card = next((row for row in data["cards"] if row.get("id") == ec_id), None)
        if not card:
            raise ValueError("EC not found")
        work = dict(card.get("workspace") or {})
        if int(work.get("revision") or 0) != int(expected_revision):
            raise RevisionConflict("EC changed; reload before adding a treatment")
        if work.get("status") != "approved" or work.get("archived_at") or work.get("deleted_at"):
            raise ValueError("start a treatment from an active approved EC")
        if any(row.get("id") == variant["id"] for row in card.get("variants") or []):
            raise ValueError("new treatment RV ID already exists")
        if any(key in variant for key in RV_RUNTIME):
            raise ValueError("new treatment cannot set output or publication results")
        prior = int(work.get("creative_revision") or 1)
        if not work.get("creative_versions"):
            work["creative_versions"] = [_creative_snapshot(card, prior, migrated=True)]
        work.setdefault("approved_creative_revisions", [prior])
        work["treatment_parent_story"] = card.get("story")
        work["treatment_parent_payoff"] = (card.get("dna") or {}).get("payoff")
        card.setdefault("variants", []).append(copy.deepcopy(variant))
        work["status"] = "in_review"
        work["creative_revision"] = prior + 1
        work["creative_digest"] = creative_digest(card)
        work.setdefault("creative_versions", []).append(_creative_snapshot(card, prior + 1))
        work["revision"] = int(expected_revision) + 1
        work["updated_at"] = _now()
        work.setdefault("history", []).append({"revision": work["revision"], "at": work["updated_at"],
                                                "actor": actor, "event": "new_treatment",
                                                "rv_id": variant["id"],
                                                "parent_creative_revision": prior})
        card["workspace"] = work
        card["status"] = "AWAITING_OPERATOR_EC_APPROVAL"
        card["updated_at"] = work["updated_at"]
        _write(data)
    return card


def test_workspace(test_id: str) -> dict:
    test = S.get_campaign(test_id)
    if not test:
        raise ValueError("Test not found")
    cards = list_cards(test_id=test_id, include_archived=True)
    stage = str(test.get("ofm_stage") or "")
    n_ecs, n_rvs = _matrix(test)
    slots = [{"ec_slot": f"EC{index}", "rv_slots": [f"RV{index}{chr(65 + rv)}" for rv in range(n_rvs)]}
             for index in range(1, n_ecs + 1)] if stage in STAGES_WITH_NINE and not (stage == "account_qualification" and test.get("qualification_phase") == "v2") else []
    return {"test_id": test_id, "name": test.get("name"), "stage": stage,
            "slots": slots, "cards": cards, "draft_count": len(cards),
            "variant_count": sum(row["variant_count"] for row in cards),
            "generated_count": sum(row["generated_count"] for row in cards),
            "last_final_read": next((row for row in reversed(_read().get("final_reads") or [])
                                     if row.get("test_id") == test_id), None)}


def production_packet(card: dict, test_id: str, rv_id: str) -> dict:
    """One reviewed creative version shared by the workspace and EC queue paths."""
    work = card.get("workspace") or {}
    assignment = next((row for row in (work.get("test_assignments") or [])
                       if row.get("test_id") == test_id), None)
    if not assignment:
        raise ValueError("assign this EC to the selected Test first")
    revision = int(assignment.get("creative_revision") or work.get("creative_revision") or 1)
    snapshot = next((copy.deepcopy(row) for row in work.get("creative_versions") or []
                     if int(row.get("creative_revision") or 0) == revision), None)
    if not snapshot:
        raise ValueError("the assigned creative version has no recoverable snapshot")
    if snapshot["digest"] != (assignment.get("creative_digest") or snapshot["digest"]):
        raise ValueError("the Test assignment points to a different creative version")
    approved = {int(value) for value in work.get("approved_creative_revisions") or []}
    if revision not in approved and not (work.get("status") == "approved" and
                                         revision == int(work.get("creative_revision") or 1)):
        raise ValueError("approve the assigned creative version before production")
    if not any(row.get("id") == rv_id for row in (snapshot.get("content") or {}).get("variants") or []):
        raise ValueError("RV does not belong to this EC")
    return {"ec_id": card["id"], "test_id": test_id, "rv_id": rv_id,
            "creative_revision": revision, "creative_digest": snapshot["digest"],
            "creative": snapshot["content"]}


def queue_fields(card: dict, packet: dict) -> dict:
    content = packet["creative"]
    work = content.get("workspace") or {}
    production = work.get("production") or {}
    variant = next((row for row in content.get("variants") or []
                    if row.get("id") == packet.get("rv_id")), {})
    beats = (variant.get("script_beats") if variant.get("script_beats") is not None else
             [] if variant.get("dialogue_plan") else content.get("script_beats") or [])
    dialogue = variant.get("dialogue_plan") or content.get("dialogue_plan") or {}
    production = {**production, **(variant.get("production") or {})}
    script = "\n".join(" | ".join(str(row.get(key) or "").strip()
                                  for key in ("visual", "dialogue") if row.get(key))
                       for row in beats if isinstance(row, dict))
    story = str(content.get("story") or "").strip()
    prompt = "\n\n".join(part for part in (story, str(variant.get("treatment") or "").strip(),
                                           script or str(dialogue.get("script") or "")) if part)
    return {"ec_packet": packet, "dialogue_plan": dialogue, "script_beats": beats,
            "production_choices": production,
            "character_profile": production.get("identity") or content.get("character_profile"),
            "outfit_instruction": production.get("outfit"),
            "background_instruction": production.get("background"),
            "language_instruction": production.get("language"),
            "music_instruction": production.get("music"),
            "cta_instruction": production.get("cta"),
            "value_drop": production.get("value_drop"),
            "generation_prompt": prompt, "instructions": prompt,
            "source_video": work.get("source_media_url"),
            "ref_url": work.get("source_url")}


def queue_variant(ec_id: str, test_id: str, rv_id: str = "") -> dict:
    """Stage one approved RV in the existing, approval-gated inbox."""
    card = get_card(ec_id)
    if not card:
        raise ValueError("EC not found")
    work = card.get("workspace") or {}
    if work.get("archived_at") or work.get("deleted_at"):
        raise ValueError("restore this EC before sending it to production")
    assignment = next((row for row in (work.get("test_assignments") or [])
                       if row.get("test_id") == test_id), None)
    if not assignment:
        raise ValueError("assign this EC to the selected Test first")
    _test_assignment(card, test_id)
    revision = int(assignment.get("creative_revision") or 1)
    snapshot = next((row for row in work.get("creative_versions") or []
                     if int(row.get("creative_revision") or 0) == revision), None)
    variants = (snapshot or {}).get("content", {}).get("variants") or []
    if not variants or not variants[0].get("id"):
        raise ValueError("add the control RV before queueing the EC master")
    rv_id = rv_id or variants[0]["id"]
    if not any(row.get("id") == rv_id for row in variants):
        raise ValueError("RV does not belong to the Test's creative version")
    existing = next((item for item in S.get_gen_queue()
                     if item.get("execution_concept_id") == ec_id and item.get("test_id") == test_id
                     and item.get("reel_variant_id") == rv_id), None)
    if existing:
        return existing
    test = S.get_campaign(test_id) or {}
    ref = str(work.get("source_url") or "")
    if not ref:
        raise ValueError("source Reel URL is required before production")
    packet = production_packet(card, test_id, rv_id)
    return S.add_gen_item({
        "source": "reel_workspace", "status": "queued", "content_type": "reel",
        "evidence_domain": "reel", "ref_url": ref, "source_video": work.get("source_media_url"),
        "intent": "direct_copy" if assignment["stage"] in {"account_qualification", "stage_a"} else "remix",
        "method": "auto",
        "lane": "auto", "engine_preference": "auto", "engine_policy": "preferred",
        "strategy_cluster": test.get("strategy_cluster") or {},
        "reel_dna": packet["creative"].get("dna") or {}, "dna_mode": "manual",
        "test_id": test_id, "ofm_stage": assignment["stage"],
        "profile_id": assignment["profile_id"], "position_id": _id(test.get("position")),
        "brand_core_id": _id(test.get("brand_core")), "format_id": _id(test.get("format")),
        "format": packet["creative"].get("format"), "execution_concept_id": ec_id,
        "execution_concept_revision": work.get("revision"),
        "reel_variant_id": rv_id, "when": _now(),
        **queue_fields(card, packet),
    })


def queue_master(ec_id: str, test_id: str) -> dict:
    return queue_variant(ec_id, test_id)


def attach_output(ec_id: str, rv_id: str, *, output: str, qa_status: str,
                  expected_revision: int, actor: str = "codex", queue_item_id: str = "",
                  creative_revision: int | None = None, creative_digest_value: str = "") -> dict:
    if qa_status not in {"passed", "failed", "needs_review"}:
        raise ValueError("QA status must be passed, failed or needs_review")
    if not (output.startswith("/api/reel-workspace/media/") or output.startswith("https://")):
        raise ValueError("upload the finished media to the workspace before attaching it")
    with _locked():
        data = _read()
        card = next((row for row in data["cards"] if row.get("id") == ec_id), None)
        if not card:
            raise ValueError("EC not found")
        work = dict(card.get("workspace") or {})
        revision = int(work.get("revision") or 0)
        if revision != int(expected_revision):
            raise RevisionConflict(f"EC changed since you opened it (current revision {revision}); reload before attaching")
        variant = next((row for row in (card.get("variants") or []) if row.get("id") == rv_id), None)
        if not variant:
            raise ValueError("RV does not belong to this EC")
        if variant.get("published_url") or any(row.get("rv_id") == rv_id for row in _publication_index().get(ec_id, [])):
            raise ValueError("published RV output is locked")
        same_output = variant.get("output") == output and variant.get("qa_status") == qa_status
        same_pin = (creative_revision is None or
                    (variant.get("output_creative_revision") == int(creative_revision) and
                     variant.get("output_creative_digest") == creative_digest_value))
        if same_output and same_pin:
            return card
        if creative_revision is not None or creative_digest_value:
            if (int(creative_revision or 0) != int(work.get("creative_revision") or 0) or
                    creative_digest_value != work.get("creative_digest")):
                raise ValueError("production output belongs to a different creative version")
            variant["output_creative_revision"] = int(creative_revision)
            variant["output_creative_digest"] = creative_digest_value
        if variant.get("output") and variant["output"] != output:
            variant.setdefault("output_history", []).append({"output": variant["output"],
                "qa_status": variant.get("qa_status"), "queue_item_id": variant.get("queue_item_id"),
                "replaced_at": _now()})
        variant["output"] = output
        variant["qa_status"] = qa_status
        if queue_item_id:
            variant["queue_item_id"] = queue_item_id
        variant["completed_at"] = _now()
        work["revision"] = revision + 1
        work["updated_at"] = _now()
        work.setdefault("history", []).append({"revision": work["revision"], "at": work["updated_at"],
                                                "actor": actor, "event": "output_attached", "rv_id": rv_id})
        card["workspace"] = work
        card["updated_at"] = work["updated_at"]
        if card.get("usr_package"):
            try:
                from . import usr_workflow as U
            except ImportError:
                import usr_workflow as U
            U.freeze_output(card, rv_id, output, qa_status)
        _write(data)
    return card


def media_path(name: str) -> Path | None:
    if not re.fullmatch(r"[a-f0-9]{24,64}\.(mp4|mov|webm|m4v|png|jpg|jpeg|webp)", name):
        return None
    path = (MEDIA / name).resolve()
    return path if path.parent == MEDIA.resolve() and path.is_file() else None


def store_local_media(path: str) -> str:
    source = Path(path).resolve()
    if not source.is_file() or source.suffix.lower() not in EXTENSIONS:
        raise ValueError("finished media file is unavailable")
    # A server-side queue output must stay inside this project. Operator-provided
    # PC files use upload_to_vps over SSH instead.
    if not source.is_relative_to(ROOT.resolve()):
        raise ValueError("production output must be inside the project")
    checksum = hashlib.sha256()
    with source.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(chunk)
    name = checksum.hexdigest()[:32] + source.suffix.lower()
    MEDIA.mkdir(parents=True, exist_ok=True)
    dest = MEDIA / name
    if not dest.exists():
        shutil.copy2(source, dest)
    return f"/api/reel-workspace/media/{name}"


def sync_completed_queue_item(item: dict) -> dict:
    """Record a completed Reel once; never turn a draft into a scored Test Reel."""
    ec_id = str(item.get("execution_concept_id") or "")
    rv_id = str(item.get("reel_variant_id") or "")
    output = str(item.get("output") or "")
    if item.get("status") != "done" or not (ec_id and rv_id and output):
        return {"saved": False, "reason": "queue item has no completed EC/RV output"}
    remote = os.name == "nt"
    card = _remote("get", {"ec_id": ec_id}) if remote else get_card(ec_id)
    if not card:
        return {"saved": False, "reason": "EC has not been saved to the workspace"}
    media_url = output if output.startswith("/api/reel-workspace/media/") else (
        upload_to_vps(output) if remote else store_local_media(output))
    for _ in range(3):
        card = _remote("get", {"ec_id": ec_id}) if remote else get_card(ec_id)
        try:
            fields = {"ec_id": ec_id, "rv_id": rv_id, "output": media_url,
                      "qa_status": str(item.get("qa_status") or "needs_review"),
                      "expected_revision": int((card.get("workspace") or {}).get("revision") or 0),
                      "actor": "production", "queue_item_id": str(item.get("id") or ""),
                      "creative_revision": (item.get("ec_packet") or {}).get("creative_revision"),
                      "creative_digest_value": (item.get("ec_packet") or {}).get("creative_digest") or ""}
            saved = _remote("attach", fields) if remote else attach_output(
                ec_id, rv_id, output=media_url, qa_status=fields["qa_status"],
                expected_revision=fields["expected_revision"], actor="production",
                queue_item_id=fields["queue_item_id"],
                creative_revision=fields["creative_revision"],
                creative_digest_value=fields["creative_digest_value"])
            return {"saved": True, "ec_id": ec_id, "rv_id": rv_id,
                    "revision": (saved.get("workspace") or {}).get("revision") or saved.get("revision"),
                    "output": media_url}
        except RevisionConflict:
            continue
    raise RevisionConflict("EC changed while recording production output")


def retry_completed_outputs() -> dict:
    updated, pending = [], []
    for item in S.get_gen_queue():
        if item.get("status") != "done" or not item.get("execution_concept_id") or not item.get("reel_variant_id"):
            continue
        if not item.get("workspace_sync_pending"):
            continue
        try:
            result = sync_completed_queue_item(item)
            if result.get("saved"):
                S.update_gen_item(item["id"], {"workspace_sync_pending": False,
                                               "workspace_sync_error": None,
                                               "workspace_revision": result.get("revision")})
                updated.append(item["id"])
            else:
                pending.append({"id": item["id"], "reason": result.get("reason")})
        except Exception as exc:
            pending.append({"id": item["id"], "reason": str(exc)[:160]})
    return {"updated": updated, "pending": pending}


def _remote(command: str, payload: dict) -> dict:
    try:
        from . import vps
    except ImportError:
        import vps
    c = vps.cfg()
    remote_dir = str(c.get("remote_dir") or "/home/admin/reels-expert")
    if command == "get":
        suffix = shlex.quote(str(payload.get("ec_id") or "")) + " --section " + shlex.quote(str(payload.get("section") or "core"))
    elif command == "version":
        suffix = shlex.quote(str(payload.get("ec_id") or "")) + " " + shlex.quote(str(payload.get("creative_revision") or ""))
    elif command == "finalize-read":
        suffix = shlex.quote(str(payload.get("test_id") or ""))
    elif command == "list":
        suffix = "--view " + shlex.quote(str(payload.get("view") or "active"))
    elif command in {"save", "assign", "attach", "archive", "restore", "trash", "untrash", "publish", "purge", "new-treatment", "queue-variant"}:
        suffix = "-"
    else:
        suffix = ""
    cmd = f"cd {shlex.quote(remote_dir)} && python3 -m core.reel_workspace {shlex.quote(command)} {suffix}"
    completed = subprocess.run(vps._argv(cmd), input=json.dumps(payload, ensure_ascii=False),
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if completed.returncode:
        detail = (completed.stderr or completed.stdout or "VPS workspace save failed")[:450]
        if "current revision" in detail:
            raise RevisionConflict(detail)
        raise RuntimeError(detail)
    return json.loads(completed.stdout)


def upload_to_vps(path: str) -> str:
    try:
        from . import vps
    except ImportError:
        import vps
    source = Path(path).resolve()
    if not source.is_file() or source.suffix.lower() not in EXTENSIONS:
        raise ValueError("select a finished Reel or image file")
    checksum = hashlib.sha256()
    with source.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(chunk)
    digest = checksum.hexdigest()[:32]
    name = digest + source.suffix.lower()
    c = vps.cfg()
    remote_dir = str(c.get("remote_dir") or "/home/admin/reels-expert")
    target_dir = remote_dir.rstrip("/") + "/uploads/reel-workspace"
    mkdir = vps.run("mkdir -p " + shlex.quote(target_dir), timeout=25)
    if mkdir.returncode:
        raise RuntimeError("VPS media directory unavailable")
    command = ["scp", "-i", str(vps.key_path()), "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
               "-o", "ConnectTimeout=20", str(source),
               f"{c.get('user','root')}@{c['host']}:{shlex.quote(target_dir + '/' + name)}"]
    copied = subprocess.run(command, capture_output=True, timeout=180,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if copied.returncode:
        raise RuntimeError("VPS media transfer failed")
    return f"/api/reel-workspace/media/{name}"


def _stdin_json(path: str) -> dict:
    raw = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("JSON object required")
    return value


def _section(card: dict | None, section: str) -> dict | None:
    if not card or section == "full":
        return card
    work = card.get("workspace") or {}
    base = {"id": card.get("id"), "stage": card.get("stage"),
            "workspace": {"title": work.get("title"), "status": work.get("status"),
                          "revision": work.get("revision"),
                          "test_assignments": work.get("test_assignments") or []}}
    if section == "summary":
        return base
    if section == "source":
        return {**base, "source_ingredients": card.get("source_ingredients") or [],
                "source_scene_reviews": card.get("source_scene_reviews") or [],
                "source_fidelity": card.get("source_fidelity") or {}}
    if section == "script":
        return {**base, "dna": card.get("dna") or {},
                "script_beats": card.get("script_beats") or [],
                "dialogue_plan": card.get("dialogue_plan") or {}}
    if section == "production":
        return {**base, "production": work.get("production") or {},
                "routing_recommendation": card.get("routing_recommendation") or {},
                "variants": card.get("variants") or []}
    return {**base, "strategy_cluster": card.get("strategy_cluster"),
            "format": card.get("format"), "story": card.get("story"),
            "dna": card.get("dna") or {}, "script_beats": card.get("script_beats") or [],
            "variants": [{k: row.get(k) for k in ("id", "treatment", "output", "qa_status", "published_url")}
                         for row in (card.get("variants") or [])]}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Reel workspace: save completed EC work to the shared VPS")
    parser.add_argument("--vps", action="store_true", help="save or read against the authoritative VPS")
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("save", "assign", "attach", "archive", "restore", "trash", "untrash", "publish", "purge", "new-treatment", "queue-variant"):
        item = sub.add_parser(action)
        item.add_argument("json_file", help="JSON payload file, or - for standard input")
    item = sub.add_parser("get"); item.add_argument("ec_id")
    item.add_argument("--section", choices=("core", "summary", "script", "source", "production", "full"),
                      default="core")
    item = sub.add_parser("version"); item.add_argument("ec_id"); item.add_argument("creative_revision", type=int)
    item = sub.add_parser("finalize-read"); item.add_argument("test_id")
    item = sub.add_parser("list")
    item.add_argument("--view", choices=("active", "draft", "review", "approved", "in_progress", "produced", "published", "archived", "trash"), default="active")
    sub.add_parser("retry-outputs")
    sub.add_parser("retry-publications")
    args = parser.parse_args(argv)
    try:
        if args.action in {"save", "assign", "attach", "archive", "restore", "trash", "untrash", "publish", "purge", "new-treatment", "queue-variant"}:
            payload = _stdin_json(args.json_file)
            if args.vps:
                if args.action == "attach" and payload.get("upload_file"):
                    payload["output"] = upload_to_vps(payload["output"])
                    payload.pop("upload_file", None)
                result = _remote(args.action, payload)
            elif args.action == "save":
                result = save_card(payload.get("card") or payload,
                                   expected_revision=payload.get("expected_revision"),
                                   actor=payload.get("actor") or "codex")
            elif args.action == "assign":
                result = assign_test(payload["ec_id"], payload["test_id"],
                                     expected_revision=payload["expected_revision"],
                                     actor=payload.get("actor") or "codex")
            elif args.action == "attach":
                output = payload["output"]
                if not output.startswith(("/api/reel-workspace/media/", "https://")):
                    output = store_local_media(output)
                result = attach_output(payload["ec_id"], payload["rv_id"], output=output,
                                       qa_status=payload["qa_status"],
                                       expected_revision=payload["expected_revision"],
                                       queue_item_id=payload.get("queue_item_id") or "",
                                       creative_revision=payload.get("creative_revision"),
                                       creative_digest_value=payload.get("creative_digest_value") or "")
            elif args.action in {"archive", "restore", "trash", "untrash"}:
                result = set_visibility(payload["ec_id"], args.action,
                                        expected_revision=payload["expected_revision"],
                                        actor=payload.get("actor") or "codex")
            elif args.action == "publish":
                result = mark_published(payload["ec_id"], payload["rv_id"], url=payload["url"],
                                        expected_revision=payload["expected_revision"],
                                        test_id=payload.get("test_id") or "",
                                        campaign_version=str(payload.get("campaign_version") or ""),
                                        published_at=payload.get("published_at") or "",
                                        actor=payload.get("actor") or "codex")
            elif args.action == "new-treatment":
                result = new_treatment(payload["ec_id"], payload["variant"],
                                       expected_revision=payload["expected_revision"],
                                       actor=payload.get("actor") or "codex")
            elif args.action == "queue-variant":
                result = queue_variant(payload["ec_id"], payload["test_id"],
                                       payload.get("rv_id") or "")
            else:
                result = purge_card(payload["ec_id"], expected_revision=payload["expected_revision"])
        elif args.action == "get":
            result = (_remote("get", {"ec_id": args.ec_id, "section": args.section}) if args.vps
                      else _section(get_card(args.ec_id), args.section))
        elif args.action == "version":
            result = (_remote("version", {"ec_id": args.ec_id,
                                          "creative_revision": args.creative_revision}) if args.vps
                      else get_creative_version(args.ec_id, args.creative_revision))
        elif args.action == "finalize-read":
            result = (_remote("finalize-read", {"test_id": args.test_id}) if args.vps
                      else finalize_test_read(args.test_id))
        elif args.action == "retry-outputs":
            result = retry_completed_outputs()
        elif args.action == "retry-publications":
            result = (_remote("retry-publications", {}) if args.vps else retry_publications())
        else:
            result = _remote("list", {"view": args.view}) if args.vps else query_cards(view=args.view)
        if args.action in {"save", "assign", "attach", "archive", "restore", "trash", "untrash", "publish", "new-treatment"}:
            result = {"id": result.get("id"), "revision": (result.get("workspace") or {}).get("revision"),
                      "status": (result.get("workspace") or {}).get("status"),
                      "test_ids": [row.get("test_id") for row in ((result.get("workspace") or {}).get("test_assignments") or [])]}
        elif args.action == "queue-variant":
            result = {"id": result.get("id"), "test_id": result.get("test_id"),
                      "rv_id": result.get("reel_variant_id"),
                      "creative_revision": (result.get("ec_packet") or {}).get("creative_revision")}
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (ValueError, RuntimeError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
