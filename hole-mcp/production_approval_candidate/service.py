"""Browser decisions only; this module defines no model-callable approval tool."""
from contextlib import contextmanager
import hmac
import json
import re
import secrets
import time
import uuid

from .contracts import ApprovalError, MissingReviewSource, PURPOSES, canonical, digest, identifier, sha, token_hash

TOKEN = re.compile(r"^[A-Za-z0-9_-]{43}$")
REVIEW = re.compile(r"^review_[0-9a-f]{32}$")


class ReviewService:
    def __init__(self, store, access, source=None, *, enabled=False, clock=time.time, review_ttl=300, challenge_ttl=120):
        if type(enabled) is not bool: raise ApprovalError("explicit_activation_required", 503)
        if any(type(x) is not int or not 1 <= x <= 900 for x in (review_ttl, challenge_ttl)):
            raise ApprovalError("invalid_review_ttl", 503)
        self.store, self.access, self.source = store, access, source or MissingReviewSource()
        self.enabled, self.clock, self.review_ttl, self.challenge_ttl = enabled, clock, review_ttl, challenge_ttl

    def _ready(self):
        if not self.enabled: raise ApprovalError("approval_component_disabled", 503)

    def _now(self): return int(self.clock())

    def _pending(self, review_id):
        if not isinstance(review_id, str) or not REVIEW.fullmatch(review_id): raise ApprovalError("review_not_found", 404)
        return self.store.pending(review_id)

    def _live_access(self, row, access):
        self.store.owned(row, access)
        if self.clock() >= access.expires_at: raise ApprovalError("current_access_required", 403)

    @contextmanager
    def _fresh(self, row, access, *, phase):
        expected = self.store.package(row).validate(access)
        try:
            with self.source.guard(access, row["purpose"], json.loads(row["target_json"]), phase=phase) as fresh:
                fresh.validate(access)
                if fresh.package_digest != expected.package_digest:
                    # Commit a separate append-only revocation before reporting
                    # stale review; never roll it back with the failed decision.
                    with self.store.transaction() as db: self.store.revoke(db, row, access, "source_changed", self._now())
                    raise ApprovalError("review_source_changed")
                self._live_access(row, access)
                yield fresh
        except ApprovalError: raise
        except Exception: raise ApprovalError("live_source_authority_unavailable", 503) from None

    def prepare(self, principal, purpose, target, request_id):
        """Service-only server proposal construction; never a human proof.

        target is resolved by the fixed native source adapter. There is no
        callable model tool for posting a decision, proof, nonce or approved flag.
        """
        self._ready(); identifier(request_id)
        if purpose not in PURPOSES: raise ApprovalError("unsupported_review_purpose", 400)
        access = self.access.for_principal(principal, purpose)
        try:
            with self.source.guard(access, purpose, target, phase="prepare") as package:
                package.validate(access)
                again = self.access.for_principal(principal, purpose)
                if again != access: raise ApprovalError("current_access_changed", 403)
                now = self._now()
                expiry = min(now + self.review_ttl, access.expires_at)
                if expiry <= now: raise ApprovalError("current_access_required", 403)
                row = self.store.prepare(access, package, request_id, now, expiry)
        except ApprovalError: raise
        except Exception: raise ApprovalError("live_source_authority_unavailable", 503) from None
        return {"review_id": row["id"], "purpose": row["purpose"], "proposal_digest": row["proposal_digest"],
                "expires_at": row["expires"], "decision_recorded": False, "paid_calls": 0}

    def browser_review(self, review_id, cookie_header):
        self._ready()
        row = self._pending(review_id)
        access = self.access.for_browser(cookie_header, row["client_id"], row["purpose"])
        self._live_access(row, access)
        with self._fresh(row, access, phase="review") as package:
            again = self.access.for_browser(cookie_header, row["client_id"], row["purpose"])
            self._live_access(row, again)
            with self.store.transaction() as db:
                if self.store.revoked(db, row["id"]): raise ApprovalError("review_revoked", 403)
                previous = db.execute("SELECT * FROM decisions WHERE review_id=?", (row["id"],)).fetchone()
                if previous:
                    self.store.verified_decision(previous, row)
                    return {"access": access, "row": row, "package": package, "decision": previous["decision"],
                            "reference": previous["reference"], "form": None}
                now = self._now()
                if now >= row["expires"]: raise ApprovalError("review_expired", 410)
                if db.execute("SELECT COUNT(*) FROM challenges WHERE review_id=? AND expires>?", (row["id"], now)).fetchone()[0] >= 4:
                    raise ApprovalError("review_challenge_capacity", 429)
                nonce, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
                challenge = "challenge_" + uuid.uuid4().hex
                context = row["id"] + "\x00" + row["session_hash"] + "\x00"
                expiry = min(now + self.challenge_ttl, row["expires"], access.expires_at)
                db.execute("INSERT INTO challenges VALUES(?,?,?,?,?,?,?)", (challenge, row["id"], row["session_hash"],
                           token_hash("approval-nonce.v1", context + nonce), token_hash("approval-csrf.v1", context + csrf), now, expiry))
                self.store.audit(db, row, "review_opened", access, now, {"challenge_id": challenge})
                return {"access": access, "row": row, "package": package, "decision": None, "reference": None,
                        "form": {"challenge_id": challenge, "nonce": nonce, "csrf": csrf, "proposal_digest": row["proposal_digest"]}}

    def browser_decide(self, review_id, cookie_header, form):
        self._ready()
        if (not isinstance(form, dict) or set(form) != {"challenge_id", "nonce", "csrf", "proposal_digest", "decision"} or
                form["decision"] not in {"approve", "deny"} or any(not isinstance(form[k], str) for k in form)):
            raise ApprovalError("invalid_decision_form", 400)
        if not TOKEN.fullmatch(form["nonce"]) or not TOKEN.fullmatch(form["csrf"]): raise ApprovalError("invalid_browser_challenge", 403)
        identifier(form["challenge_id"]); sha(form["proposal_digest"])
        row = self._pending(review_id)
        access = self.access.for_browser(cookie_header, row["client_id"], row["purpose"])
        self._live_access(row, access)
        if not hmac.compare_digest(form["proposal_digest"], row["proposal_digest"]): raise ApprovalError("review_digest_mismatch", 403)
        with self._fresh(row, access, phase="decision"):
            access = self.access.for_browser(cookie_header, row["client_id"], row["purpose"])
            self._live_access(row, access)
            with self.store.transaction() as db:
                if self.store.revoked(db, row["id"]): raise ApprovalError("review_revoked", 403)
                challenge = db.execute("SELECT * FROM challenges WHERE id=? AND review_id=?", (form["challenge_id"], row["id"])).fetchone()
                context = row["id"] + "\x00" + row["session_hash"] + "\x00"
                if (not challenge or challenge["session_hash"] != access.session_hash or
                        not hmac.compare_digest(challenge["nonce_hash"], token_hash("approval-nonce.v1", context + form["nonce"])) or
                        not hmac.compare_digest(challenge["csrf_hash"], token_hash("approval-csrf.v1", context + form["csrf"]))):
                    raise ApprovalError("invalid_browser_challenge", 403)
                previous = db.execute("SELECT * FROM decisions WHERE review_id=?", (row["id"],)).fetchone()
                now = self._now()
                if previous:
                    material = self.store.verified_decision(previous, row)
                    if previous["decision"] != form["decision"] or material["challenge_id"] != form["challenge_id"]:
                        raise ApprovalError("decision_already_recorded")
                    # A lost response repeats the immutable receipt, never its
                    # expiry or an approval/grant/provider operation.
                    return self._result(row, previous, replay=True)
                if now >= row["expires"] or now >= challenge["expires"]: raise ApprovalError("review_expired", 410)
                expiry = min(row["expires"], access.expires_at, now + self.review_ttl)
                material = {"review_id": row["id"], "tenant": access.tenant, "subject": access.subject, "client_id": access.client_id,
                            "session_hash": access.session_hash, "purpose": row["purpose"], "proposal_digest": row["proposal_digest"],
                            "package_digest": row["package_digest"], "challenge_id": challenge["id"], "decision": form["decision"],
                            "confirmed_at": now, "expires_at": expiry}
                reference = "human_" + digest(material)
                confirmation = ({"reference": reference, **{k: material[k] for k in
                    ("tenant", "subject", "purpose", "proposal_digest", "confirmed_at", "expires_at")}} if form["decision"] == "approve" else None)
                db.execute("INSERT INTO decisions VALUES(?,?,?,?,?,?,?,?)", (row["id"], reference, form["decision"], canonical(material),
                           digest(material), canonical(confirmation) if confirmation else None, now, expiry))
                self.store.audit(db, row, "browser_" + form["decision"], access, now, {"reference": reference})
                decision = db.execute("SELECT * FROM decisions WHERE review_id=?", (row["id"],)).fetchone()
                self.store.verified_decision(decision, row)
                return self._result(row, decision, replay=False)

    def _result(self, row, decision, *, replay):
        return {"review_id": row["id"], "purpose": row["purpose"], "proposal_digest": row["proposal_digest"],
                "decision": decision["decision"], "reference": decision["reference"], "expires_at": decision["expires"],
                "expired": self.clock() >= decision["expires"], "replayed": replay, "dispatch": False, "paid_calls": 0}

    def revoke(self, principal, review_id, reason="owner_revoked"):
        """Internal owner-settings/upstream revocation hook, no MCP tool/route."""
        self._ready()
        row = self._pending(review_id)
        access = self.access.for_principal(principal, row["purpose"])
        self._live_access(row, access)
        with self.store.transaction() as db: self.store.revoke(db, row, access, reason, self._now())


class NativeHumanBridge:
    """Exact seven-field native protocol; only reads browser-created decisions."""
    def __init__(self, service, *, enabled=False): self.service, self.enabled = service, enabled

    def _ready(self):
        if self.enabled is not True: raise ApprovalError("native_human_bridge_disabled", 503)
        self.service._ready()

    def confirmation(self, principal, purpose, proposal_digest):
        self._ready(); sha(proposal_digest)
        if purpose not in PURPOSES: raise ApprovalError("unsupported_review_purpose", 400)
        access = self.service.access.for_principal(principal, purpose)
        with self.service.store.read() as db:
            rows = db.execute("SELECT p.id FROM pending p JOIN decisions d ON d.review_id=p.id WHERE p.tenant=? AND p.subject=? "
                              "AND p.client_id=? AND p.session_hash=? AND p.purpose=? AND p.proposal_digest=? AND d.decision='approve' "
                              "AND d.expires>? ORDER BY d.created DESC,p.id DESC LIMIT 4", (access.tenant, access.subject, access.client_id,
                              access.session_hash, purpose, proposal_digest, self.service._now())).fetchall()
        for entry in rows:
            row = self.service._pending(entry["id"])
            with self.service.store.read() as db:
                if self.service.store.revoked(db, row["id"]): continue
                decision = db.execute("SELECT * FROM decisions WHERE review_id=?", (row["id"],)).fetchone()
                self.service.store.verified_decision(decision, row)
                confirmation = json.loads(decision["confirmation_json"])
            if self.current(principal, confirmation): return confirmation
        raise ApprovalError("exact_browser_confirmation_missing", 403)

    def current(self, principal, confirmation):
        try:
            self._ready()
            if not isinstance(confirmation, dict) or set(confirmation) != {"reference", "tenant", "subject", "purpose", "proposal_digest", "confirmed_at", "expires_at"}:
                return False
            purpose = confirmation["purpose"]
            if purpose not in PURPOSES: return False
            access = self.service.access.for_principal(principal, purpose)
            if confirmation["tenant"] != access.tenant or confirmation["subject"] != access.subject: return False
            with self.service.store.read() as db:
                decision = db.execute("SELECT * FROM decisions WHERE reference=? AND decision='approve'", (confirmation["reference"],)).fetchone()
                if not decision: return False
                row = db.execute("SELECT * FROM pending WHERE id=?", (decision["review_id"],)).fetchone()
                self.service._live_access(row, access)
                self.service.store.package(row)
                self.service.store.verified_decision(decision, row)
                if json.loads(decision["confirmation_json"]) != confirmation or self.service.store.revoked(db, row["id"]): return False
            if purpose == "paid_batch" and self.service.clock() >= decision["expires"]: return False
            # Binding is a durable owner instruction after storage; its UI TTL
            # does not become a paid approval nor survive session/source revoke.
            with self.service._fresh(row, access, phase="current"):
                again = self.service.access.for_principal(principal, purpose)
                self.service._live_access(row, again)
                # Recheck after slow native/grant preflight. A revocation that
                # committed during that preflight must not return current.
                with self.service.store.read() as db:
                    if self.service.store.revoked(db, row["id"]): return False
                    if purpose == "paid_batch" and self.service.clock() >= decision["expires"]: return False
                return True
        except Exception: return False
