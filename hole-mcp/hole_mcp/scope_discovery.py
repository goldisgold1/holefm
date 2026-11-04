"""Authenticated v8 descriptors and additive, eligible scope challenges only.

No execution principal is widened. No grant, refresh token, login, service
account, network setting or native business record is created or modified.
"""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sqlite3
import time
from types import MappingProxyType
from urllib.parse import urlsplit

import jwt

from .backend import read_guard
from .catalog import Catalog
from .grant_reader import GrantReader
from .oauth import ExistingSSO
from .security import Authenticator, Fault, Principal
from .write_transport import request_authorization

CEILING_SHA256 = "0110bd1ef965629b4e1928ab8fa5f19e91da5d816a40ccad8db2584c089aaf45"
_ROOT = Path(__file__).resolve().parent
_raw = (_ROOT / "v8_discovery_ceiling.json").read_bytes()
if hashlib.sha256(_raw).hexdigest() != CEILING_SHA256:
    raise ValueError("The reviewed v8 metadata ceiling changed")
_ceiling = json.loads(_raw)
if _ceiling.get("release") != "20261017-approved-v8" or _ceiling.get("read_only_metadata_probe") is not True:
    raise ValueError("Only the reviewed live v8 metadata ceiling is supported")
_people = {row["owner"]: row for row in _ceiling["people"]}
if set(_people) != {"Vincent", "Eleanor"} or any(len(_people[n]["tools"]) != count for n, count in (("Vincent", 43), ("Eleanor", 37))):
    raise ValueError("The exact v8 owner/member metadata ceiling is required")
CEILINGS = MappingProxyType({owner: MappingProxyType({t["name"]: (tuple(t["scopes"]), t["readOnlyHint"]) for t in row["tools"]})
    for owner, row in _people.items()})
OWNER_SCOPES = MappingProxyType({owner: frozenset(row["eligible_scopes"]) for owner, row in _people.items()})
V8_SCOPES = frozenset().union(*OWNER_SCOPES.values())
OLD_READ_SCOPES = frozenset(_ceiling["old_read_scopes"])
RUNTIME_FILES = frozenset({"__main__.py", "http_server.py", "catalog.py", "security.py", "oauth.py", "grant_reader.py", "backend.py",
    "extended.py", "extended_backend.py", "write_transport.py", "scope_discovery.py", "v8_discovery_ceiling.json"})
del _raw, _ceiling, _people


@dataclass(frozen=True)
class Eligibility:
    """Internal only. Never serialized into tool metadata or errors."""
    principal: Principal
    scopes: frozenset[str]
    tools: frozenset[str]
    client_id: str


class ReviewedSources:
    def __init__(self, root):
        self.root = Path(root).resolve()
        manifest = json.loads((self.root / "oauth_discovery_sources.json").read_text(encoding="utf-8"))
        if manifest.get("schema") != "oauth-discovery-runtime-pins.v1":
            raise ValueError("The reviewed discovery source manifest is required")
        self.pins = manifest["files"]
        if set(self.pins) != RUNTIME_FILES or any(Path(n).name != n or not isinstance(h, str) or len(h) != 64 for n, h in self.pins.items()):
            raise ValueError("Only fixed local code-source pins are supported")
        self.check()

    def check(self):
        for name, expected in self.pins.items():
            try:
                current = hashlib.sha256((self.root / name).read_bytes()).hexdigest()
            except OSError:
                raise Fault("source_version_changed", "A reviewed discovery source is unavailable", 503) from None
            if current != expected:
                raise Fault("source_version_changed", "Discovery source changed; reverify before enabling it", 503)


class CurrentGrantEligibility:
    """Read-only original-Bearer -> grant/client -> current native SSO resolver."""
    def __init__(self, auth_config, grant_path, sso, *, client_id, resource, server_scopes, source_check):
        if not isinstance(sso, ExistingSSO) or sso.principals != auth_config.get("principals"):
            raise ValueError("The existing native SSO and resource identities must agree")
        parsed = urlsplit(resource)
        if (parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password or
                parsed.path != "/mcp" or parsed.query or parsed.fragment or not isinstance(client_id, str) or not client_id):
            raise ValueError("The existing exact HTTPS MCP resource/client is required")
        if auth_config.get("audience") != resource:
            raise ValueError("Resource audience changed")
        self.reader = GrantReader(grant_path, sso)
        self.auth = Authenticator(auth_config, self.reader.active)
        if not self.auth.ready:
            raise ValueError("Existing OAuth public verification configuration is required")
        self.sso, self.client_id, self.resource = sso, client_id, resource
        self.server_scopes = frozenset(server_scopes)
        if not self.server_scopes or not self.server_scopes <= V8_SCOPES:
            raise ValueError("Only current approved v8 OAuth scopes are supported")
        self.source_check = source_check
        self.resource_metadata = parsed.scheme + "://" + parsed.netloc + "/.well-known/oauth-protected-resource/mcp"

    def current(self, incoming):
        self.source_check()
        with read_guard():
            authorization = request_authorization.get()
            resolved = self.auth.authenticate(authorization)
            if resolved != incoming or resolved.allowed_tools is None:
                raise Fault("forbidden", "The authenticated request binding changed", 403)
            expected = {"Vincent": ("owner", "ceo"), "Eleanor": ("member", "coo")}
            if resolved.tenant != "main" or expected.get(resolved.owner) != (resolved.role, resolved.task_owner_id):
                raise Fault("forbidden", "This discovery profile is unavailable", 403)
            # Authenticate first, then independently decode with the same public
            # verification key to obtain only the checked grant reference.
            header = jwt.get_unverified_header(authorization[7:])
            claims = jwt.decode(authorization[7:], self.auth.config["public_keys"][header["kid"]],
                algorithms=["RS256"], audience=self.resource, issuer=self.auth.config["issuer"], leeway=5,
                options={"require": ["exp", "iat", "sub", "iss", "aud"]})
            with closing(sqlite3.connect(self.reader.path.as_uri() + "?mode=ro", uri=True, timeout=1.5)) as db:
                db.row_factory = sqlite3.Row
                grant = db.execute("SELECT subject,binding,client_id,resource,scope,expires,revoked FROM grants WHERE id=?",
                    (claims.get("grant_id", ""),)).fetchone()
            if (not grant or grant["revoked"] or grant["expires"] <= time.time() or grant["subject"] != resolved.subject or
                    grant["client_id"] != self.client_id or grant["resource"] != self.resource):
                raise Fault("invalid_token", "The original grant/client is no longer active", 401)
            live = self.sso.current(grant["subject"], grant["binding"])
            scopes = frozenset(claims.get("scope", "").split())
            if (not live or live.get("subject") != resolved.subject or live.get("tenant") != resolved.tenant or
                    live.get("owner") != resolved.owner or scopes != resolved.scopes or not scopes <= self.server_scopes or
                    not scopes <= frozenset(grant["scope"].split()) <= frozenset(live["scopes"])):
                raise Fault("invalid_token", "Current native permissions rejected the grant", 401)
            eligible = frozenset(live["scopes"]) & OWNER_SCOPES[resolved.owner] & self.server_scopes
            tools = resolved.allowed_tools & frozenset(CEILINGS[resolved.owner])
            return Eligibility(resolved, eligible, tools, self.client_id)


class DiscoveryCatalog:
    """Metadata may request consent; actual calls keep the original principal."""
    def __init__(self, base, resolver, *, enabled=False):
        self.base, self.resolver, self.enabled = base, resolver, enabled is True

    def _eligible(self, identity, name):
        declared = CEILINGS[identity.principal.owner].get(name)
        tool = self.base.tools.get(name)
        if (declared is None or tool is None or name not in identity.tools or declared != ((tool.scope,), tool.read_only) or
                tool.scope not in identity.scopes):
            return False
        # supported() only checks the existing activated server/domain boundary.
        # It receives the unchanged principal, never synthetic widened scopes.
        with read_guard():
            return self.base.backend.supported(name, identity.principal)

    def list(self, principal):
        if not self.enabled:
            return self.base.list(principal)
        identity = self.resolver.current(principal)
        return [tool.metadata() for name, tool in self.base.tools.items() if self._eligible(identity, name)]

    @staticmethod
    def _failure(exc):
        return {"content": [{"type": "text", "text": str(exc)}], "isError": True,
            "_meta": {"error_code": exc.code}}

    def call_result(self, principal, name, arguments):
        identity = None
        try:
            if self.enabled:
                identity = self.resolver.current(principal)
            data = self.base.call(principal, name, arguments)
            return {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, default=str)}],
                "structuredContent": data, "isError": False}
        except Fault as exc:
            result = self._failure(exc)
            if (self.enabled and identity is not None and exc.code == "insufficient_scope" and
                    self._eligible(identity, name) and self.base.tools[name].scope not in principal.scopes):
                # Recheck after the failure too: revocation/mode changes between
                # admission and challenge must not expose a stale eligible scope.
                try:
                    fresh = self.resolver.current(principal)
                    if not self._eligible(fresh, name):
                        return result
                except Fault as recheck:
                    return self._failure(recheck)
                requested = sorted((principal.scopes & fresh.scopes) | {self.base.tools[name].scope})
                result["content"] = [{"type": "text", "text": "Additional permission is required for this approved tool. Review the listed access before consenting."}]
                result["_meta"]["mcp/www_authenticate"] = [
                    'Bearer error="insufficient_scope", error_description="Additional approved tool permission requires your consent", '
                    'resource_metadata="' + self.resolver.resource_metadata + '", scope="' + " ".join(requested) + '"']
            return result

    def call(self, principal, name, arguments):
        if self.enabled:
            self.resolver.current(principal)
        return self.base.call(principal, name, arguments)


def build(base, authenticator, broker, options):
    """Use only existing server-owned public config, SSO and journal location."""
    if not isinstance(options, dict) or options.get("enabled") is not True:
        return base
    if set(options) != {"enabled"} or not isinstance(base, Catalog) or broker is None:
        raise ValueError("Only the exact reviewed v8 gateway discovery wrapper can be enabled")
    if broker.config.get("issuer") != authenticator.config.get("issuer") or broker.config.get("resource") != authenticator.config.get("audience"):
        raise ValueError("Existing OAuth issuer/resource bindings changed")
    reviewed = ReviewedSources(_ROOT)
    resolver = CurrentGrantEligibility(authenticator.config, broker.config["grant_store_path"], broker.sso,
        client_id=broker.config["client_id"], resource=broker.config["resource"], server_scopes=broker.config["scopes"], source_check=reviewed.check)
    return DiscoveryCatalog(base, resolver, enabled=True)
