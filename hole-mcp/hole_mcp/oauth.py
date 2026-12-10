"""Optional OAuth authorization-code/PKCE broker over the existing hole.fm login.

Development is safe without activation: tests use :memory:, and the CLI never
enables this broker by default. Production storage/key/client configuration must
be explicitly approved and provisioned separately. No DCR, wildcard redirects,
password collection, backend service token, or client-selected tenant.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager,closing
import hashlib
import hmac
from http.cookies import SimpleCookie
import json
import logging
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time
from urllib.parse import urlencode, urlsplit

import jwt
from cryptography.hazmat.primitives import serialization

from .security import Fault


def sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


def challenge(verifier):
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


# Owner 2026-10-25: Grok Bot (xAI, built on Cursor) - its published OAuth callbacks (client document
# https://cursor.com/oauth/mcp-client.json, plus the cursor:// desktop callback its registration sends). Only these.
GROK_CLIENT = "holefm-grok"
GROK_CIMD = "https://cursor.com/oauth/mcp-client.json"
GROK_REDIRECTS = ("https://grok.com/connectors-oauth-exchange-code/", "https://www.cursor.com/bot/mcp/oauth/callback",
                  "https://www.cursor.com/agents/mcp/oauth/callback", "cursor://anysphere.cursor-mcp/oauth/callback",
                  "http://localhost:8787/callback", "http://127.0.0.1:8787/callback")

class OAuthError(Fault):
    pass


class _Refused(Exception):
    """L42: why a refresh was refused, for the audit row the health check alerts on. Never leaves the broker."""
    def __init__(self,reason,grant_id=None):
        super().__init__(reason)
        self.reason,self.grant_id=reason,grant_id


class ExistingSSO:
    """Read-only validation of an existing signed-in browser/session and account.

    The hash already used by HoleAI binds the grant to that same session. Logout,
    expiry, disabled/removal or mode revocation therefore closes OAuth access.
    This adapter never creates or touches a login/session/device record.
    """
    def __init__(self, principals, tenant_databases):
        self.principals=principals
        self.paths={k:Path(v) for k,v in tenant_databases.items()}

    ORG_ROOT=Path("/run/hole-mcp-org")

    def _db(self,tenant):
        # 2026-10-19 agency accounts: a tenant that has an active principal signs in from its own HoleAI DB, bound into the
        # gateway at /run/hole-mcp-org/<tenant>/. tenant_databases (self.paths) stays exactly the main workspace.
        if tenant in self.paths:
            return self.paths[tenant]
        if tenant=="main" or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}",str(tenant or "")):
            return None
        if not any(p.get("tenant")==tenant and p.get("active") for p in self.principals.values()):
            return None
        return self.ORG_ROOT/tenant/"workspace.sqlite"

    def _read(self,tenant,kind,key):
        path=self._db(tenant)
        if not path or not path.is_file():
            return None
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=1.5)) as db:
            row=db.execute("SELECT data FROM records WHERE kind=? AND id=?",(kind,key)).fetchone()
            return json.loads(row[0]) if row else None

    def current(self,subject,binding):
        approved=self.principals.get(subject)
        if not approved or not approved.get("active"):
            return None
        tenant=approved["tenant"]
        if not subject.startswith(tenant+"."):
            return None
        user=self._read(tenant,"user",subject[len(tenant)+1:])
        session=self._read(tenant,"session",binding)
        if not user or user.get("disabled") or user.get("removed") or user.get("role")!=approved.get("role"):
            return None
        if not session or session.get("expires",0)<=time.time()*1000:
            return None
        user_id=session.get("userId")
        if user_id and user_id!=user["id"] or not user_id and user.get("role")!="owner":
            return None
        actual_modes={"self","marketing","chatting"} if user.get("role")=="owner" else set(user.get("modes",[]))
        scopes={s for s in approved["scopes"] if s=="overview.read" or s.split(".")[0] in actual_modes}
        return {"subject":subject,"tenant":tenant,"owner":approved["owner"],"scopes":sorted(scopes),"session_expires_at":session["expires"]/1000}

    def browser(self,cookie):
        if len(cookie)>8192:
            return None
        try:
            jar=SimpleCookie();jar.load(cookie)
            tenant=jar["holeai_t"].value if "holeai_t" in jar else "main"
            token=jar["holeai_session"].value
        except Exception:
            return None
        if self._db(tenant) is None or not re.fullmatch(r"[A-Za-z0-9_-]{32,200}",token):
            return None
        binding=sha(token)
        session=self._read(tenant,"session",binding)
        if not session:
            return None
        for subject,p in self.principals.items():
            if p["tenant"]!=tenant:
                continue
            if session.get("userId") and subject!=tenant+"."+session["userId"]:
                continue
            identity=self.current(subject,binding)
            if identity:
                return identity,binding
        return None


class OAuthStore:
    """Connector-owned grant journal. No production initialization by accident."""
    def __init__(self,path=":memory:",*,initialize=False):
        if path!=":memory:" and not Path(path).is_file() and not initialize:
            raise RuntimeError("OAuth grant storage has not been provisioned after approval")
        self.db=sqlite3.connect(path,check_same_thread=False,isolation_level=None)
        self.db.row_factory=sqlite3.Row
        self.lock=threading.RLock()
        self.db.execute("PRAGMA busy_timeout=1500")
        if path==":memory:" or initialize:
            self.db.executescript('''
            CREATE TABLE IF NOT EXISTS grants(id TEXT PRIMARY KEY,subject TEXT NOT NULL,binding TEXT NOT NULL,client_id TEXT NOT NULL,redirect_uri TEXT NOT NULL,resource TEXT NOT NULL,scope TEXT NOT NULL,expires REAL NOT NULL,revoked INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS codes(hash TEXT PRIMARY KEY,grant_id TEXT NOT NULL,challenge TEXT NOT NULL,expires REAL NOT NULL,used INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS refresh_tokens(hash TEXT PRIMARY KEY,grant_id TEXT NOT NULL,expires REAL NOT NULL,used INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS oauth_audit(at REAL NOT NULL,subject TEXT,grant_id TEXT,event TEXT NOT NULL);
            ''')
        else:
            tables={r[0] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"grants","codes","refresh_tokens","oauth_audit"}<=tables:
                self.db.close()
                raise RuntimeError("OAuth grant schema has not been provisioned after approval")
        # 2026-11-06 (L42, Vincent: "we need login to never sign out"): when each refresh token was rotated, so a reply lost
        # in transit can be recovered (OAuthBroker._recoverable). Only hashes and times; no token value is ever stored.
        self.db.execute("CREATE TABLE IF NOT EXISTS refresh_rotations(hash TEXT PRIMARY KEY,at REAL NOT NULL)")

    @contextmanager
    def transaction(self):
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                yield self.db
                self.db.execute("COMMIT")
            except Exception:
                self.db.execute("ROLLBACK")
                raise


class OAuthBroker:
    def __init__(self,config,store:OAuthStore,sso,private_key,*,clock=time.time):
        self.config,self.store,self.sso,self.key,self.clock=config,store,sso,private_key,clock
        if isinstance(self.key,(str,bytes)):
            self.key=serialization.load_pem_private_key(self.key.encode() if isinstance(self.key,str) else self.key,password=None)
        self.public_key=self.key.public_key()
        self.pending={}
        self.authorization_field_shapes=set()
        self.lock=threading.Lock()
        issuer=config["issuer"]
        if not issuer.startswith("https://") or not config["resource"].startswith("https://") or not config.get("client_id") or not config.get("redirect_uris"):
            raise RuntimeError("Exact HTTPS issuer/resource/client/redirect configuration is required")
        for uri in config["redirect_uris"]:
            p=urlsplit(uri)
            if p.scheme!="https" or p.netloc!="chatgpt.com" or p.query or p.fragment or "*" in uri:
                raise RuntimeError("Only exact management-page ChatGPT HTTPS callback URIs may be registered")
        # 2026-10-18 owner-approved: pre-registered public PKCE clients (headless Claude Code) with exact
        # loopback callbacks and a fixed scope subset. Tokens for them carry azp; tool limits apply on auth.
        for client,spec in (config.get("extra_clients") or {}).items():
            if not (re.fullmatch(r"[a-z0-9-]{3,64}",client) or client==GROK_CIMD) or client==config["client_id"] or set(spec)-{"redirect_uris","scopes"}:
                raise RuntimeError("Invalid extra OAuth client")
            grok=client in (GROK_CLIENT,GROK_CIMD)
            for uri in spec["redirect_uris"]:
                if not (re.fullmatch(r"http://(localhost|127\.0\.0\.1):[0-9]{4,5}/callback",uri) or (grok and uri in GROK_REDIRECTS)):
                    raise RuntimeError("Extra clients may only use an exact loopback /callback URI (Grok: its published callbacks)")
            if not spec.get("scopes") or not set(spec["scopes"])<=set(config["scopes"]):
                raise RuntimeError("Extra client scopes must be a subset of the server scopes")

    def clients(self):
        return {self.config["client_id"]:{"redirect_uris":self.config["redirect_uris"]},**(self.config.get("extra_clients") or {})}

    def redirect_allowed(self,uri):
        return any(uri in spec["redirect_uris"] for spec in self.clients().values())

    def metadata(self):
        root=self.config["issuer"]
        return {"issuer":root,"authorization_endpoint":root+"/authorize","token_endpoint":root+"/token",
                "revocation_endpoint":root+"/revoke","response_types_supported":["code"],
                "grant_types_supported":["authorization_code","refresh_token"],"token_endpoint_auth_methods_supported":["none"],
                "code_challenge_methods_supported":["S256"],"authorization_response_iss_parameter_supported":True,
                "scopes_supported":sorted(self.config["scopes"]),
                **({"registration_endpoint":root+"/register"} if GROK_CLIENT in (self.config.get("extra_clients") or {}) else {}),
                **({"client_id_metadata_document_supported":True} if GROK_CIMD in (self.config.get("extra_clients") or {}) else {})}

    def register(self,body):
        """Dynamic client registration for Grok Bot only (owner 2026-10-25): every requested redirect URI must be one of
        Grok's published callbacks; the answer is the static holefm-grok public client. Nothing is stored."""
        spec=(self.config.get("extra_clients") or {}).get(GROK_CLIENT)
        if not spec:
            raise OAuthError("invalid_request","Client registration is not open",404)
        if not isinstance(body,dict):
            raise OAuthError("invalid_client_metadata","Client metadata must be a JSON object")
        uris=body.get("redirect_uris")
        if not isinstance(uris,list) or not uris or len(uris)>12 or any(not isinstance(u,str) or u not in spec["redirect_uris"] for u in uris):
            raise OAuthError("invalid_redirect_uri","Only Grok Bot's published callback URIs can register here")
        if body.get("token_endpoint_auth_method") not in (None,"none"):
            raise OAuthError("invalid_client_metadata","This server issues public PKCE clients only (token_endpoint_auth_method none)")
        logging.getLogger("hole_mcp.oauth").warning(json.dumps({"event":"oauth_grok_registration","redirect_uris":len(uris)}))
        return {"client_id":GROK_CLIENT,"client_id_issued_at":int(self.clock()),"redirect_uris":list(uris),
                "token_endpoint_auth_method":"none","grant_types":["authorization_code","refresh_token"],"response_types":["code"],
                "client_name":"Grok Bot (hole.fm)","scope":" ".join(sorted(spec["scopes"]))}

    def consent(self,params,identity,binding):
        # RFC 6749 section 3.1 requires ignoring unrecognized authorization
        # parameters. Only these core values can affect a grant. Optional client
        # hints never select an identity, expand scope, or alter expiry/resource.
        core={"response_type","client_id","redirect_uri","resource","scope","state","code_challenge","code_challenge_method"}
        if set(params)&{"tenant","tenant_id","owner","subject","user_id","account_id","self_account_id","creator_id","creator_ids","role"}:
            raise OAuthError("invalid_request","Identity scope comes only from the existing signed-in account")
        extras=set(params)-core
        if extras:
            known={"nonce","prompt","response_mode","max_age","login_hint","id_token_hint","display","acr_values","claims","access_type","audience","client_info","include_granted_scopes"}
            fields=tuple(sorted(extras&known));shape=(fields,len(extras-known))
            with self.lock:
                if shape not in self.authorization_field_shapes and len(self.authorization_field_shapes)<32:
                    self.authorization_field_shapes.add(shape)
                    logging.getLogger('hole_mcp.oauth').warning(json.dumps({"event":"oauth_authorization_field_names","standard_extension_fields":list(fields),"unrecognized_field_count":len(extras-known)}))
        params={key:value for key,value in params.items() if key in core}
        client=self.clients().get(params.get("client_id"))
        if client is None or params.get("redirect_uri") not in client["redirect_uris"]:
            raise OAuthError("invalid_request","OAuth client or exact redirect URI is unrecognized")
        if params["client_id"]!=self.config["client_id"]:
            # Extra public clients (Claude Code) may omit resource/scope; they default to this server and the client scopes.
            params.setdefault("resource",self.config["resource"])
            if not params.get("scope"):params["scope"]=" ".join(sorted(set(client["scopes"])&set(identity["scopes"])))
        if params.get("response_type")!="code" or params.get("code_challenge_method")!="S256" or not re.fullmatch(r"[A-Za-z0-9_-]{43}",params.get("code_challenge","")):
            raise OAuthError("invalid_request","Authorization-code PKCE S256 is required")
        if params.get("resource")!=self.config["resource"] or not 1<=len(params.get("state",""))<=512:
            raise OAuthError("invalid_request","Exact resource and client state are required")
        scopes=set(params.get("scope","").split())
        allowed=set(identity["scopes"]) & set(self.config["scopes"])
        # 2026-10-19: a client's saved scope list can name scopes this person lacks (ChatGPT keeps the list from app
        # creation). It only has to overlap the approved set; the grant below is the approved set, never more.
        if not scopes or not scopes&allowed:
            raise OAuthError("invalid_scope","Requested scopes exceed this person's approved access")
        # Owner 2026-10-18: ChatGPT keeps requesting the scope list saved when the app was created.
        # Offer every scope this person is approved for; the consent page lists them all.
        scopes=set(allowed)
        if params["client_id"]!=self.config["client_id"]:
            scopes&=set(client["scopes"])
            if not scopes:
                raise OAuthError("invalid_scope","This person has none of this client's scopes")
        nonce=secrets.token_urlsafe(32)
        now=self.clock()
        with self.lock:
            self.pending={k:v for k,v in self.pending.items() if v["expires"]>now}
            if len(self.pending)>=100:
                raise OAuthError("temporarily_unavailable","Too many authorization requests",429)
            self.pending[nonce]={"params":dict(params),"identity":dict(identity),"binding":binding,"scope":" ".join(sorted(scopes)),"expires":now+300}
        return nonce,{"owner":identity["owner"],"scopes":sorted(scopes),"resource":self.config["resource"]}

    def decide(self,nonce,identity,binding,approve):
        # 2026-10-18: a double-clicked consent form re-sends the same nonce. Within 60 s, the same
        # signed-in browser and decision get the same redirect (same single-use code), not an error.
        decided=getattr(self,"_decided",None)
        if decided is None:decided=self._decided={}
        with self.lock:
            pending=self.pending.pop(nonce,None)
            for key in [k for k,v in decided.items() if v["expires"]<=self.clock()]:decided.pop(key,None)
            prior=decided.get(nonce) if not pending else None
        if prior and prior["subject"]==identity["subject"] and hmac.compare_digest(prior["binding"],binding) and prior["approve"]==approve:
            return prior["redirect"]
        if not pending or pending["expires"]<=self.clock() or pending["identity"]["subject"]!=identity["subject"] or not hmac.compare_digest(pending["binding"],binding):
            raise OAuthError("invalid_request","Consent expired or changed identity")
        params=pending["params"]
        response={"state":params["state"],"iss":self.config["issuer"]}
        if not approve:
            response["error"]="access_denied"
        else:
            live=self.sso.current(identity["subject"],binding)
            scopes=set(pending["scope"].split())
            if not live or not scopes<=set(live["scopes"]):
                raise OAuthError("access_denied","The original login or permissions are no longer active",403)
            grant=secrets.token_hex(16);code=secrets.token_urlsafe(32);now=self.clock()
            expiry=min(now+self.config.get("grant_ttl",86400),live["session_expires_at"])
            grant_binding=binding
            days=(self.config.get("long_lived_clients") or {}).get(params["client_id"])
            if days:
                grant_binding,expiry=self._durable_login(identity,binding,scopes,int(days))
            with self.store.transaction() as db:
                db.execute("INSERT INTO grants VALUES(?,?,?,?,?,?,?,?,0)",(grant,identity["subject"],grant_binding,params["client_id"],params["redirect_uri"],params["resource"],pending["scope"],expiry))
                db.execute("INSERT INTO codes VALUES(?,?,?,?,0)",(sha(code),grant,params["code_challenge"],now+60))
                db.execute("INSERT INTO oauth_audit VALUES(?,?,?,?)",(now,identity["subject"],grant,"consented"))
            response["code"]=code
        redirect=params["redirect_uri"]+"?"+urlencode(response)
        with self.lock:
            decided[nonce]={"subject":identity["subject"],"binding":binding,"approve":approve,"redirect":redirect,"expires":self.clock()+60}
        return redirect

    def _durable_login(self,identity,binding,scopes,days):
        # Owner 2026-10-19: long-lived connections. A new HoleAI login record for the same user, bound only to this grant.
        # Its key is random and no browser token exists for it, so it can't sign anyone in to HoleAI itself.
        if not 1<=days<=366:
            raise OAuthError("server_error","long_lived_clients days must be 1-366",500)
        base=self.sso
        while hasattr(base,"base"):
            base=base.base
        path=base._db(identity["tenant"])
        if not path or not Path(path).is_file():
            raise OAuthError("temporarily_unavailable","The login store is unavailable",503)
        now=self.clock();until=now+days*86400
        with closing(sqlite3.connect(Path(path).resolve().as_uri(),uri=True,timeout=5)) as db:
            row=db.execute("SELECT data,creator_id FROM records WHERE kind='session' AND id=?",(binding,)).fetchone()
            if not row:
                raise OAuthError("access_denied","The original login is no longer active",403)
            source=json.loads(row[0]);key=hashlib.sha256(secrets.token_bytes(32)).hexdigest()
            data={"expires":int(until*1000),"csrf":secrets.token_hex(24),"key":key,"connector_grant":True}
            if "userId" in source:
                data["userId"]=source["userId"]
            with db:
                db.execute("INSERT INTO records VALUES('session',?,?,?,?)",(key,row[1],json.dumps(data),int(now*1000)))
        live=self.sso.current(identity["subject"],key)
        if not live or not scopes<=set(live["scopes"]):
            raise OAuthError("access_denied","The original login or permissions are no longer active",403)
        logging.getLogger('hole_mcp.oauth').warning(json.dumps({"event":"oauth_long_lived_login","subject":identity["subject"],"days":days}))
        return key,min(until,live["session_expires_at"])

    def _valid_grant(self,grant):
        if not grant or grant["revoked"] or grant["expires"]<=self.clock():
            raise OAuthError("invalid_grant","The grant is expired or revoked")
        live=self.sso.current(grant["subject"],grant["binding"])
        if not live or not set(grant["scope"].split())<=set(live["scopes"]):
            raise OAuthError("invalid_grant","The original login or permissions are no longer active")
        return live

    def _issue(self,db,grant,identity):
        now=int(self.clock());ttl=min(300,max(1,int(grant["expires"]-now)))
        claims={"iss":self.config["issuer"],"aud":self.config["resource"],"sub":grant["subject"],"tenant":identity["tenant"],"owner":identity["owner"],
                "iat":now,"exp":now+ttl,"jti":secrets.token_hex(16),"grant_id":grant["id"],"scope":grant["scope"]}
        if grant["client_id"]!=self.config["client_id"]:
            claims["azp"]=grant["client_id"]
        token=jwt.encode(claims,self.key,algorithm="RS256",headers={"kid":self.config["key_id"]})
        refresh=secrets.token_urlsafe(48)
        db.execute("INSERT INTO refresh_tokens VALUES(?,?,?,0)",(sha(refresh),grant["id"],grant["expires"]))
        return {"access_token":token,"token_type":"Bearer","expires_in":ttl,"refresh_token":refresh,"scope":grant["scope"]}

    def token(self,params):
        allowed={"grant_type","client_id","redirect_uri","code","code_verifier","resource","refresh_token"}
        # 2026-10-18 (v68): RFC 6749 s6 lets a refresh request repeat `scope` (Codex/rmcp does). It is accepted only as a
        # bounded scope string and never used: the new token always carries the grant's own consented scope, so a
        # refresh can never widen access. Every other unknown field is still refused.
        if params.get("grant_type")=="refresh_token" and "scope" in params:
            if not re.fullmatch(r"[a-z][a-z0-9._:-]{0,63}( [a-z][a-z0-9._:-]{0,63}){0,63}",params.get("scope") or ""):
                raise OAuthError("invalid_scope","Requested scope is malformed")
            params={k:v for k,v in params.items() if k!="scope"}
        if set(params)-allowed:
            # Field names only (never values) so a refused client is diagnosable.
            print(json.dumps({"oauth_token_rejected":{"unknown_fields":sorted(k for k in set(params)-allowed if re.fullmatch(r"[a-z_]{1,40}",k))[:12],
                "grant_type":params.get("grant_type") if params.get("grant_type") in {"authorization_code","refresh_token"} else "other"}}),flush=True)
        if params.get("client_id") in (self.config.get("extra_clients") or {}):params={**params,"resource":params.get("resource") or self.config["resource"]}
        if set(params)-allowed or params.get("client_id") not in self.clients() or params.get("resource")!=self.config["resource"]:
            raise OAuthError("invalid_request","Exact client and resource are required")
        try:
            return self._token(params)
        except _Refused as refused:
            # L42 (c): the refusal itself rolled back; only this audit row is kept, and the hole.fm health check alerts on
            # refused refreshes of the bot clients within minutes.
            try:
                with self.store.transaction() as db:
                    db.execute("INSERT INTO oauth_audit VALUES(?,?,?,?)",(self.clock(),None,refused.grant_id,
                               "refresh_refused:"+str(params.get("client_id"))+":"+refused.reason))
            except Exception:
                pass
            logging.getLogger("hole_mcp.oauth").warning(json.dumps({"event":"oauth_refresh_refused","client":params.get("client_id"),"reason":refused.reason}))
            raise OAuthError("invalid_grant","The refresh token is invalid or already rotated") from None

    def _token(self,params):
        with self.store.transaction() as db:
            if params.get("grant_type")=="authorization_code":
                row=db.execute("SELECT * FROM codes WHERE hash=?",(sha(params.get("code","")),)).fetchone()
                verifier=params.get("code_verifier","")
                if not row or row["used"] or row["expires"]<=self.clock() or not re.fullmatch(r"[A-Za-z0-9._~-]{43,128}",verifier) or not hmac.compare_digest(challenge(verifier),row["challenge"]):
                    raise OAuthError("invalid_grant","The authorization code or PKCE verifier is invalid")
                grant=db.execute("SELECT * FROM grants WHERE id=?",(row["grant_id"],)).fetchone()
                live=self._valid_grant(grant)
                if params.get("redirect_uri")!=grant["redirect_uri"] or params["client_id"]!=grant["client_id"]:
                    raise OAuthError("invalid_grant","The authorization binding changed")
                db.execute("UPDATE codes SET used=1 WHERE hash=?",(row["hash"],))
            elif params.get("grant_type")=="refresh_token":
                # 2026-11-06 (L42): a refresh whose reply was lost (server busy, connection dropped) left the client holding the
                # rotated token and never the successor, and the next refresh was refused: the HoleBot bots were signed out.
                # Now a rotated token is still exchanged while its successor was never redeemed (see _recoverable); the
                # unredeemed successor is retired (used=2) and a fresh pair issued. A redeemed successor still refuses (theft guard).
                row=db.execute("SELECT rowid AS rid,* FROM refresh_tokens WHERE hash=?",(sha(params.get("refresh_token","")),)).fetchone()
                if not row or row["expires"]<=self.clock():
                    raise _Refused("unknown_token" if not row else "expired",row["grant_id"] if row else None)
                grant=db.execute("SELECT * FROM grants WHERE id=?",(row["grant_id"],)).fetchone()
                if grant is not None and params["client_id"]!=grant["client_id"]:
                    raise _Refused("client_binding_changed",row["grant_id"])
                try:
                    live=self._valid_grant(grant)
                except OAuthError:
                    raise _Refused("grant_inactive",row["grant_id"]) from None
                now=self.clock()
                if row["used"]:
                    tip=self._recoverable(db,row,grant,now)
                    db.execute("UPDATE refresh_tokens SET used=2 WHERE hash=?",(tip["hash"],))
                    db.execute("INSERT OR REPLACE INTO refresh_rotations VALUES(?,?)",(tip["hash"],now))
                    db.execute("INSERT INTO oauth_audit VALUES(?,?,?,?)",(now,grant["subject"],grant["id"],"refresh_recovered:"+grant["client_id"]))
                    logging.getLogger("hole_mcp.oauth").warning(json.dumps({"event":"oauth_refresh_recovered","client":grant["client_id"]}))
                else:
                    db.execute("UPDATE refresh_tokens SET used=1 WHERE hash=?",(row["hash"],))
                    db.execute("INSERT OR REPLACE INTO refresh_rotations VALUES(?,?)",(row["hash"],now))
            else:
                raise OAuthError("unsupported_grant_type","Only authorization_code and refresh_token are supported")
            return self._issue(db,grant,live)

    # L42: how long a rotated refresh token stays exchangeable while its successor is unredeemed. The server-side bot clients
    # (HoleBot, headless Claude Code) refresh only when they next work, so they get days; every other client a short grace.
    RECOVERY_CLIENTS=("holefm-openbot","holefm-claude-code")
    RECOVERY_WINDOW_BOTS=7*86400
    RECOVERY_GRACE=120
    RECOVERY_CAP_PER_DAY=24

    def _recoverable(self,db,row,grant,now):
        """The unredeemed tip of this token's chain, or _Refused. Chains are per grant in insert (rowid) order: every refresh
        marks one token and inserts its successor in the same transaction."""
        client=grant["client_id"]
        trusted=client in (self.config.get("refresh_recovery_clients") or self.RECOVERY_CLIENTS)
        rotated=db.execute("SELECT at FROM refresh_rotations WHERE hash=?",(row["hash"],)).fetchone()
        if rotated is None and not trusted:
            raise _Refused("rotated",grant["id"])
        if rotated is not None and now-rotated["at"]>(self.RECOVERY_WINDOW_BOTS if trusted else self.RECOVERY_GRACE):
            raise _Refused("rotated_long_ago",grant["id"])
        for nxt in db.execute("SELECT hash,used FROM refresh_tokens WHERE grant_id=? AND rowid>? ORDER BY rowid",(grant["id"],row["rid"])):
            if nxt["used"]==2:
                continue                              # retired by an earlier recovery, never redeemed
            if nxt["used"]:
                raise _Refused("successor_redeemed",grant["id"])   # the chain moved on: possible replay of a stolen token
            recent=db.execute("SELECT count(*) FROM oauth_audit WHERE grant_id=? AND event LIKE 'refresh_recovered:%' AND at>?",
                              (grant["id"],now-86400)).fetchone()[0]
            if recent>=self.RECOVERY_CAP_PER_DAY:
                raise _Refused("recovery_cap",grant["id"])
            return nxt
        raise _Refused("no_successor",grant["id"])

    def active(self,claims):
        with self.store.lock:
            grant=self.store.db.execute("SELECT * FROM grants WHERE id=?",(claims.get("grant_id",""),)).fetchone()
            try:
                self._valid_grant(grant)
                return grant["subject"]==claims["sub"] and grant["resource"]==claims["aud"] and set(claims.get("scope","").split())<=set(grant["scope"].split())
            except OAuthError:
                return False

    def revoke(self,params):
        if set(params)-{"token","client_id","token_type_hint"} or params.get("client_id") not in self.clients():
            raise OAuthError("invalid_request","Registered client is required")
        # Possession of a refresh token can revoke its grant. No token lookup data
        # is returned, and source sessions/accounts are never modified.
        with self.store.transaction() as db:
            row=db.execute("SELECT grant_id FROM refresh_tokens WHERE hash=?",(sha(params.get("token","")),)).fetchone()
            if row is None:
                try:
                    claims=jwt.decode(params.get("token",""),self.public_key,algorithms=["RS256"],issuer=self.config['issuer'],audience=self.config['resource'],options={'verify_exp':False})
                    row={'grant_id':claims['grant_id']}
                except Exception:
                    row=None
            if row:
                db.execute("UPDATE grants SET revoked=1 WHERE id=? AND client_id=?",(row["grant_id"],params["client_id"]))
                db.execute("INSERT INTO oauth_audit VALUES(?,?,?,?)",(self.clock(),None,row["grant_id"],"revoked"))


def grok_clients(config):
    """Owner 2026-10-25: the Grok Bot client joins the approved existing clients when its tool list is configured; only its
    https callbacks count (loopback and cursor:// grants stay out)."""
    from hole_mcp.oauth import GROK_CLIENT, GROK_REDIRECTS
    limits = ((config or {}).get("auth") or {}).get("client_tool_limits") or {}
    if GROK_CLIENT not in limits:
        return [], []
    return [GROK_CLIENT], [u for u in GROK_REDIRECTS if u.startswith("https://")]
