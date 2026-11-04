from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import time


class Fault(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.status = code, status


@dataclass(frozen=True)
class Principal:
    subject: str
    tenant: str
    owner: str
    scopes: frozenset[str]
    self_account_id: str | None = None
    creator_ids: tuple[str, ...] = ()
    marketing: bool = False
    role: str = "member"
    task_owner_id: str | None = None
    allowed_tools: frozenset[str] | None = None

    def require(self, scope: str):
        if scope not in self.scopes:
            raise Fault("insufficient_scope", "This connection has not been granted that capability", 403)


class Authenticator:
    """Resource server only. Does not mint tokens, grants, users, or backend credentials.

    Signing keys are supplied out of band after action-time approval. No network
    JWKS fetch, token passthrough, unverified JWT claims, or client-selected tenant.
    """
    def __init__(self, config: dict | None = None, grant_checker=None):
        self.config = config or {}
        self.grant_checker=grant_checker
        self.ready = bool(self.config.get("issuer") and self.config.get("audience")
                          and self.config.get("public_keys") and self.config.get("principals"))

    def authenticate(self, authorization: str) -> Principal:
        if not self.ready:
            raise Fault("activation_required", "Connector authentication has not been activated", 503)
        if not re.fullmatch(r"Bearer [A-Za-z0-9_.-]{40,16000}", authorization or ""):
            raise Fault("invalid_token", "A valid OAuth access token is required", 401)
        token = authorization[7:]
        try:
            import jwt
            header = jwt.get_unverified_header(token)
            if header.get("alg") != "RS256" or header.get("crit") or header.get("jku") or header.get("x5u"):
                raise ValueError("Unsupported JWT header")
            key = self.config["public_keys"][header["kid"]]
            claims = jwt.decode(token, key, algorithms=["RS256"],
                                audience=self.config["audience"], issuer=self.config["issuer"],
                                leeway=5, options={"require": ["exp", "iat", "sub", "iss", "aud"]})
            if claims["exp"] - claims["iat"] > self.config.get("max_token_lifetime_seconds", 3600):
                raise ValueError("Token lifetime")
            if claims.get("jti") in self.config.get("revoked_jti", []):
                raise ValueError("Revoked")
            if self.grant_checker is not None and not self.grant_checker(claims):
                raise ValueError("Grant is no longer active")
            identity = self.config["principals"][claims["sub"]]
            if not identity.get("active", False):
                raise ValueError("Inactive")
            if claims.get("tenant") != identity["tenant"] or claims.get("owner") != identity["owner"]:
                raise ValueError("Identity binding")
            scope = claims.get("scope", "")
            if not isinstance(scope, str):
                raise ValueError("Scope shape")
            scopes = frozenset(scope.split()) & frozenset(identity["scopes"])
            allowed = frozenset(identity["allowed_tools"]) if "allowed_tools" in identity else None
            # 2026-10-18: tokens of a pre-registered extra client (azp) are limited to that client's tool list.
            if "azp" in claims:
                limit = (self.config.get("client_tool_limits") or {}).get(claims["azp"])
                if not isinstance(limit, list) or not limit:
                    raise ValueError("Unknown client")
                allowed = frozenset(limit) & (allowed if allowed is not None else frozenset(limit))
            return Principal(claims["sub"], identity["tenant"], identity["owner"], scopes,
                             identity.get("self_account_id"), tuple(identity.get("creator_ids", [])),
                             bool(identity.get("marketing", False)), identity.get("role", "member"), identity.get("task_owner_id"),
                             allowed)
        except Exception:
            raise Fault("invalid_token", "The access token is invalid, expired, or outside this connection", 401) from None


SENSITIVE = re.compile(r"password|secret|(?:^|_)token(?:$|_)|api.?key|csrf|cookie|authorization|credential|private.?key", re.I)


def clean(value):
    if isinstance(value, dict):
        return {str(k): clean(v) for k,v in value.items() if not SENSITIVE.search(str(k))}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if isinstance(value, str):
        # Never relay known credential formats, even when embedded in free text.
        return re.sub(r"\b(?:hfm_|hd_|sk-)[A-Za-z0-9_-]{20,}\b", "[credential removed]", value)
    return value


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


class Audit:
    def __init__(self, path: Path | None = None):
        self.path = path
        self.events = []

    def record(self, principal: Principal, tool: str, outcome: str, request_id=None, target_id=None):
        row = {"at": time.time(), "subject": principal.subject, "tenant": principal.tenant,
               "owner": principal.owner, "tool": tool, "outcome": outcome,
               "request_id": request_id, "target_id": target_id}
        self.events.append(row)
        if self.path:
            # Connector-owned audit only; no request bodies, headers, or credentials.
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(row, separators=(",", ":")) + "\n")
