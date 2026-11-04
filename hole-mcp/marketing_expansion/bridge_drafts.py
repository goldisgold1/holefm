"""Connector-owned content drafts; no native bridge-write or publication client.

The operator must explicitly initialize/approve this private SQLite store. All
routine reads use mode=ro and never create/repair schema. Business content, audit,
optimistic sequence, and replay receipt commit in one BEGIN IMMEDIATE transaction.
Incomplete drafts remain labeled as such; native validateConfig is a required
future publication gate, not a claim this draft store makes.
"""
from __future__ import annotations

import copy
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit
from uuid import uuid4

from .catalog import BRIDGE_CONTENT


class DraftError(ValueError):
    def __init__(self, message, code="INVALID_REQUEST", status=400):
        super().__init__(message)
        self.code, self.status = code, status


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def _actor(actor):
    if (actor.tenant, actor.owner, actor.role, actor.owner_id) != ("main", "Vincent", "owner", "ceo") or not actor.subject:
        raise DraftError("Private bridge drafts require the existing main-agency owner", "FORBIDDEN", 403)


def validate_content(content):
    from jsonschema import Draft202012Validator, FormatChecker
    if list(Draft202012Validator(BRIDGE_CONTENT, format_checker=FormatChecker()).iter_errors(content)):
        raise DraftError("Draft fields do not match the bounded content schema")
    for field in ("links", "socials"):
        rows = content.get(field, [])
        if len({r["id"] for r in rows}) != len(rows):
            raise DraftError("Draft item IDs must be unique")
    def walk(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if key in {"destination_url", "url"} and child is not None:
                    parsed = urlsplit(child)
                    if parsed.scheme != "https" or not parsed.hostname or parsed.username is not None or parsed.password is not None:
                        raise DraftError("Use HTTPS links without embedded credentials")
                if key.endswith("_path") and isinstance(child, str) and ".." in child.split("/"):
                    raise DraftError("Use an existing local public-image reference")
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)
    walk(content)


class DraftStore:
    def __init__(self, path):
        # Path is fixed by reviewed operator configuration; never a tool argument.
        self.path = Path(path).resolve()

    def initialize(self):
        """Operator activation only. This is never called by a tool or a read."""
        if self.path.exists():
            raise DraftError("Draft store already exists; it will not be replaced", "STORE_EXISTS", 409)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as con:
            con.executescript("""
              PRAGMA journal_mode=DELETE;
              CREATE TABLE meta (id INTEGER PRIMARY KEY CHECK(id=1), sequence INTEGER NOT NULL);
              INSERT INTO meta VALUES(1,0);
              CREATE TABLE drafts (
                id TEXT PRIMARY KEY, tenant TEXT NOT NULL CHECK(tenant='main'),
                owner_id TEXT NOT NULL CHECK(owner_id='ceo'), account_id TEXT NOT NULL,
                page_id TEXT NOT NULL, base_config_revision INTEGER NOT NULL,
                content TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0,
                history TEXT NOT NULL
              );
              CREATE TABLE receipts (request_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL,
                draft_id TEXT NOT NULL REFERENCES drafts(id));
            """)
        self.path.chmod(0o600)

    def _connect(self, write=False):
        # Neither call can silently create an unapproved persistent store.
        try:
            con = sqlite3.connect(self.path.as_uri() + ("?mode=rw" if write else "?mode=ro"), uri=True, timeout=4)
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA foreign_keys=ON")
            if not write:
                con.execute("PRAGMA query_only=ON")
            return con
        except sqlite3.Error as exc:
            raise DraftError("The approved draft store is unavailable", "STORE_UNAVAILABLE", 503) from exc

    @staticmethod
    def _revision(con):
        row = con.execute("SELECT sequence FROM meta WHERE id=1").fetchone()
        if row is None or not isinstance(row[0], int) or row[0] < 0:
            raise DraftError("Draft revision metadata is malformed", "STORE_UNAVAILABLE", 503)
        return digest({"draft_sequence": row[0]})

    @staticmethod
    def _row(con, draft_id):
        return con.execute("SELECT * FROM drafts WHERE id=? AND tenant='main' AND owner_id='ceo'", (draft_id,)).fetchone()

    @staticmethod
    def _public(row):
        return {"draft_id": row["id"], "account_id": row["account_id"], "page_id": row["page_id"],
            "base_config_revision": row["base_config_revision"], "content": json.loads(row["content"]),
            "archived": bool(row["archived"]), "published": False,
            "validation_state": "draft_only_native_validation_required_before_publication"}

    def context(self, actor, native_revision):
        _actor(actor)
        with closing(self._connect()) as con:
            return {"revision": self._revision(con), "base_config_revision": native_revision,
                "published": False, "publication_supported": False, "native_validation_required_before_publication": True}

    def detail(self, actor, draft_id):
        _actor(actor)
        with closing(self._connect()) as con:
            row = self._row(con, draft_id)
            if row is None:
                raise DraftError("Draft not found in this workspace", "NOT_FOUND", 404)
            return {**self._public(row), "revision": self._revision(con)}

    def save(self, action, args, *, actor, native_revision, account_allowed):
        _actor(actor)
        if action not in {"create", "update"}:
            raise DraftError("Only private draft creation/update is available")
        content = args["content"] if action == "create" else args["patch"]
        validate_content(content)
        expected = args["expected_revision"]
        if not re.fullmatch(r"[a-f0-9]{64}", str(expected)):
            raise DraftError("Read the current draft revision first", "REVISION_REQUIRED", 409)
        if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,120}", str(args.get("request_id", ""))):
            raise DraftError("A unique request ID is required")
        reason = args.get("reason")
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 500:
            raise DraftError("Give a reason of 1 to 500 characters")
        fingerprint = digest({"action": action, "args": args, "actor_subject": actor.subject, "owner_id": actor.owner_id})
        con = self._connect(write=True)
        try:
            con.execute("BEGIN IMMEDIATE")
            receipt = con.execute("SELECT fingerprint,draft_id FROM receipts WHERE request_id=?", (args["request_id"],)).fetchone()
            if receipt:
                if receipt["fingerprint"] != fingerprint:
                    raise DraftError("Request ID belongs to another change", "REQUEST_ID_CONFLICT", 409)
                row = self._row(con, receipt["draft_id"])
                if row is None:
                    raise DraftError("The original draft is missing; it will not be recreated", "RECEIPT_TARGET_MISSING", 409)
                return {**self._public(row), "revision": self._revision(con), "replayed": True}
            if self._revision(con) != expected:
                raise DraftError("The private drafts changed; reload before saving", "REVISION_CONFLICT", 409)
            if args["base_config_revision"] != native_revision:
                raise DraftError("The live bridge configuration changed; reload its reference", "BRIDGE_REVISION_CONFLICT", 409)
            if action == "create":
                account_id, page_id, draft_id = args["account_id"], args["page_id"], "draft_" + uuid4().hex
                history, saved = [], copy.deepcopy(content)
            else:
                draft_id = args["draft_id"]
                row = self._row(con, draft_id)
                if row is None:
                    raise DraftError("Draft not found", "NOT_FOUND", 404)
                if row["archived"]:
                    raise DraftError("Restore the private draft before editing", "DRAFT_ARCHIVED", 409)
                account_id, page_id = row["account_id"], row["page_id"]
                history = json.loads(row["history"])
                saved = {**json.loads(row["content"]), **copy.deepcopy(content)}
            if not account_allowed(account_id):
                raise DraftError("The draft account is not active in this workspace", "ACCOUNT_INELIGIBLE", 409)
            validate_content(saved)
            history.append({"request_id": args["request_id"], "fingerprint": fingerprint, "action": action,
                "actor_subject": actor.subject, "owner_id": actor.owner_id, "reason": reason,
                "before_revision": expected, "changed_fields": sorted(content)})
            if action == "create":
                con.execute("INSERT INTO drafts(id,tenant,owner_id,account_id,page_id,base_config_revision,content,history) VALUES(?,'main','ceo',?,?,?,?,?)",
                    (draft_id, account_id, page_id, native_revision, json.dumps(saved), json.dumps(history)))
            else:
                con.execute("UPDATE drafts SET content=?,history=?,base_config_revision=? WHERE id=? AND tenant='main' AND owner_id='ceo'",
                    (json.dumps(saved), json.dumps(history), native_revision, draft_id))
            con.execute("INSERT INTO receipts VALUES(?,?,?)", (args["request_id"], fingerprint, draft_id))
            con.execute("UPDATE meta SET sequence=sequence+1 WHERE id=1")
            result = {**self._public(self._row(con, draft_id)), "revision": self._revision(con), "replayed": False}
            con.commit()
            return result
        except BaseException:
            con.rollback()
            raise
        finally:
            con.close()
