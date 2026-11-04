from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
import contextvars
import copy
from datetime import date, datetime, timedelta, timezone
import importlib
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import threading
import time
import traceback
from urllib.parse import urlsplit

from .security import Fault, Principal
from .extended_backend import ExtendedBackend
from .mutation_result import project as mutation_result
from .task_origin import task_origin


_READ_GUARD = contextvars.ContextVar("hole_mcp_read_guard", default=None)
_LOCAL_BRIDGE_READ = contextvars.ContextVar("hole_mcp_local_bridge_read", default=False)
_AUDIT_INSTALLED = False
_HELD_READ_LOCKS = contextvars.ContextVar("hole_mcp_read_locks", default=frozenset())


def adapt_read_lock(module):
    """Use an existing lock read-only for pure calls, leaving writes' lock intact.

    Upstream Fresh-account GETs share the write lock helper, which opens a+b and
    mkdirs even on a read. The adapter takes LOCK_SH on that same existing inode.
    It creates no lock file and never changes the application's source.
    """
    original = getattr(module, "campaigns_lock", None)
    if original is None or getattr(original, "_mcp_read_adapted", False):
        return
    @contextmanager
    def locked():
        if _READ_GUARD.get() is None:
            # 2026-10-18: a write that holds the exclusive lock (e.g. the date source
            # commit) may run guarded reads; those must not re-lock the same file.
            try:
                held = str(module.CAMPAIGNS.with_name(".campaigns.lock").resolve())
            except Exception:
                held = None
            with original():
                token = _HELD_READ_LOCKS.set(_HELD_READ_LOCKS.get() | {held}) if held else None
                try:
                    yield
                finally:
                    if token is not None:
                        _HELD_READ_LOCKS.reset(token)
            return
        import fcntl
        path = module.CAMPAIGNS.with_name(".campaigns.lock")
        key = str(path.resolve())
        if key in _HELD_READ_LOCKS.get():
            yield
            return
        with path.open("rb") as stream:
            started=time.monotonic()
            while True:
                try:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic()-started > 1.5:
                        raise Fault("source_busy", "Saved source data is being updated; retry shortly", 503)
                    time.sleep(.01)
            token=_HELD_READ_LOCKS.set(_HELD_READ_LOCKS.get() | {key})
            try:
                yield
            finally:
                _HELD_READ_LOCKS.reset(token)
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
    locked._mcp_read_adapted=True
    module.campaigns_lock=locked


def _audit(event, args):
    denied = _READ_GUARD.get()
    if denied is None:
        return
    if _LOCAL_BRIDGE_READ.get():
        if event == "urllib.Request":
            url=urlsplit(args[0])
            if args[3] != "GET" or url.scheme != "http" or url.netloc != "127.0.0.1:8788" or url.path not in {"/api/config", "/api/stats"}:
                denied.append({"event":"unapproved_http_read"})
                raise PermissionError("Only fixed read-only local bridge APIs are allowed")
        if event == "socket.connect" and args[1] == ("127.0.0.1",8788):
            return
    writing = event == "open" and ((isinstance(args[1], str) and any(c in args[1] for c in "wax+"))
                                   or bool(args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)))
    if writing or event.startswith(("socket.connect", "subprocess.Popen", "os.system")) or event in {
        "os.rename", "os.remove", "os.rmdir", "os.mkdir", "os.chmod", "os.link", "os.symlink", "os.truncate"
    }:
        denied.append({"event": event, "callers": [f"{Path(f.filename).name}:{f.lineno}" for f in traceback.extract_stack(limit=25)[:-1]]})
        raise PermissionError("MCP read guard: side effects denied")


@contextmanager
def read_guard(*, allow_local_bridge=False):
    global _AUDIT_INSTALLED
    if not _AUDIT_INSTALLED:
        sys.addaudithook(_audit)
        _AUDIT_INSTALLED = True
    attempts = []
    token = _READ_GUARD.set(attempts)
    bridge_token = _LOCAL_BRIDGE_READ.set(allow_local_bridge)
    try:
        yield
        if attempts:
            if os.environ.get("MCP_DEVELOPER_DIAGNOSTICS") == "1":
                print(json.dumps({"blocked_read_operations": attempts}), file=sys.stderr)
            raise Fault("read_side_effect_blocked", "The current domain function attempted a side effect; this read was blocked", 503)
    finally:
        _READ_GUARD.reset(token)
        _LOCAL_BRIDGE_READ.reset(bridge_token)


def page(rows, args):
    limit, offset = args.get("limit", 20), args.get("offset", 0)
    return {"items": rows[offset:offset+limit], "total": len(rows), "offset": offset,
            "next_offset": offset+limit if offset+limit < len(rows) else None}


def _compact_card(task, text_max=1500, keep_history=3):
    """v226 (task_v226): list rows of the weekly board stay small. One card had a 32 KB history, so even limit=1 was 87 KB and
    the default page was refused as too large. Last 3 history entries + history_count; text over 1,500 chars is cut
    (truncated_fields). marketing_task_detail still returns the full card."""
    if not isinstance(task, dict):
        return task
    out = dict(task)
    history = out.get("history")
    if isinstance(history, list) and len(history) > keep_history:
        out["history"], out["history_count"] = history[-keep_history:], out.get("history_count") or len(history)
    if isinstance(out.get("history"), list):  # v226b: entries carry before/after snapshots; keep who / what / why
        out["history"] = [{k: (str(h.get(k))[:300] if k == "reason" else h.get(k)) for k in ("at", "action", "by", "actor", "reason") if k in h}
                          if isinstance(h, dict) else h for h in out["history"]]
    cut = list(out.get("truncated_fields") or [])
    for key, value in list(out.items()):
        if isinstance(value, str) and len(value) > text_max + 60:
            out[key] = value[:text_max] + " ...[cut: marketing_task_detail has the full text]"
            cut.append(key)
    if cut:
        out["truncated_fields"] = sorted(set(cut))
    return out


def times(value):
    """Preserve observation provenance. Never use a server generation time as a provider read."""
    found = []
    allowed = {"synced_at", "frozen_at", "observed_at", "provider_observed_at", "read_at", "last_read_at", "fetched_at", "zernio_updated_at", "locked_at", "recorded_at", "decision_at"}
    def visit(item, path=""):
        if isinstance(item, dict):
            for key, v in item.items():
                loc = f"{path}.{key}".strip(".")
                if key in allowed and isinstance(v, (str, int, float)):
                    found.append({"field": loc, "value": v})
                elif isinstance(v, (dict, list)):
                    visit(v, loc)
        elif isinstance(item, list):
            for i,v in enumerate(item[:200]):
                visit(v, f"{path}[{i}]")
    visit(value)
    return found[:100]


class NodeBridge:
    """One fixed code-only domain reader, not a shell or caller-selected executable."""
    def __init__(self, root: Path, self_root=None, chat_root=None, self_data=None, chat_data=None):
        script = root / self.script_name
        env = {**{k:v for k,v in os.environ.items() if k in {"PATH","SystemRoot","HOME","LANG","LC_ALL","TZ","TEMP","TMP","MCP_DEVELOPER_DIAGNOSTICS"}}, "MCP_SELF_APP": self_root or "/opt/transcendence/app",
               "MCP_CHAT_APP": chat_root or "/opt/holeai/app",
               "MCP_SELF_DATA": self_data or "/opt/transcendence/data",
               "MCP_CHAT_DATA": chat_data or "/opt/holeai/data", **self.extra_env()}
        # Node 24 strips Store's type-only TypeScript syntax natively. Loading a
        # transpiler for the 1 MB Self bundle is unnecessary and can be slow.
        argv = ["node", "--disable-warning=ExperimentalWarning"]
        argv += [str(script)]
        self._argv, self._env = argv, env
        self.lock, self.counter = threading.Lock(), 0
        self._spawn()

    def _spawn(self):
        # v226 (2026-10-28, task_v226): one timed-out read used to kill the reader for good ("The isolated read adapter is
        # unavailable" until a hole-mcp restart). A dead reader now starts again on the next call, with its own reply queue.
        self.process = subprocess.Popen(self._argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=None if os.environ.get("MCP_DEVELOPER_DIAGNOSTICS")=="1" else subprocess.DEVNULL,
                                        text=True, encoding="utf-8", env=self._env)
        self._fresh = True
        process, replies = self.process, queue.Queue()
        self.replies = replies
        def reader():
            for line in process.stdout:
                replies.put(line)
            replies.put(None)
        threading.Thread(target=reader, daemon=True).start()

    def call(self, op, principal, args):
        with self.lock:
            if self.process.poll() is not None:
                try:
                    self._spawn()
                except OSError:
                    raise Fault("domain_reader_unavailable", "The isolated read adapter is unavailable", 503) from None
            self.counter += 1
            req = {"id": self.counter, "op": op, "identity": {
                "subject": principal.subject, "tenant": principal.tenant, "owner": principal.owner,
                "account_id": principal.self_account_id, "creator_ids": list(principal.creator_ids),
                "role": principal.role,"scopes":sorted(principal.scopes)}, "args": args}
            from .write_transport import SELF_MEMBER as _SELF_MEMBER
            _m = _SELF_MEMBER.get()
            if _m is not None:
                req["identity"].update(subject=_m["subject"], owner=_m["owner"], role=_m["role"],
                                       account_id=_m["self_account_id"], creator_ids=[])
            self.process.stdin.write(json.dumps(req) + "\n")
            self.process.stdin.flush()
            try:
                line = self.replies.get(timeout=20 if self._fresh else 8)  # v226: a just-started reader loads the Self bundle first
            except queue.Empty:
                self.close()
                raise Fault("deadline_exceeded", "The isolated domain read timed out", 504) from None
            if not line:
                raise Fault("domain_reader_unavailable", "The isolated read adapter stopped", 503)
            self._fresh = False
            result = json.loads(line)
            if result.get("id") != req["id"]:
                self.close()
                raise Fault("domain_reader_unavailable", "Domain response mismatch", 503)
            if not result.get("ok"):
                raise Fault(result.get("code", "domain_error"), result.get("error", "Domain read failed"), result.get("status", 503))
            return result["data"]

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:  # v226: wait, so the next call sees a dead reader and starts a new one
                self.process.wait(timeout=3)
            except Exception:
                self.process.kill()

    script_name="node_reader.mjs"

    def extra_env(self):
        return {}


class NodeWriter(NodeBridge):
    script_name="node_writer.mjs"

    def __init__(self,root,bindings,*,attested_worker=False,**node):
        if not bindings or any(p.get("tenant")!="main" or p.get("owner") not in {"Vincent","Eleanor"} or not p.get("self_account_id") for p in bindings.values()):
            raise ValueError("Explicit approved Self write bindings are required")
        self.bindings=bindings
        self.attested_worker=attested_worker
        super().__init__(root,**node)

    def extra_env(self):
        return {"MCP_ENABLE_SELF_WRITES":"1","MCP_SELF_WRITE_BINDINGS":json.dumps(self.bindings),"MCP_WORKER_ATTESTED_IDENTITY":"1" if self.attested_worker else "0"}


class Backend(ExtendedBackend):
    def __init__(self, config: dict | None = None):
        self.config = config or {}
        self.root = Path(__file__).resolve().parents[1]
        self.marketing_root = Path(self.config.get("marketing_root", "/home/admin/reels-expert"))
        self.node = NodeBridge(self.root, **self.config.get("node", {})) if self.config.get("enable_node_reads") else None
        from .write_transport import WriteClient
        self.write_client=WriteClient(self.config['delegate_write_sockets']) if self.config.get('delegate_write_sockets') else None
        self.writer=NodeWriter(self.root,self.config.get("self_write_bindings"),attested_worker=self.config.get('attested_write_worker',False),**self.config.get("node",{})) if self.config.get("enable_self_mutations") and not self.write_client else None
        self.cache = {}
        self.cache_lock = threading.RLock()
        sys.dont_write_bytecode = True

    def supported(self, name, p):
        try:
            from planning_candidate.tools import NAMES as _PLANNING, supported as _planning_supported
        except ImportError:
            _PLANNING = frozenset()
        if name in _PLANNING:
            return _planning_supported(self, name, p)
        if name.startswith("bridge_") or name.startswith("image_job_"):   # v194b: image jobs live in bridge_candidate
            from bridge_candidate.tools import NAMES as _BRIDGE, supported as _bridge_supported
            if name in _BRIDGE:
                return _bridge_supported(self, name, p)
        if name.startswith("holefm_skill") or name == "holefm_weekly_digest":
            from skills_candidate.tools import NAMES as _SKILLS, supported as _skills_supported
            if name in _SKILLS:
                return _skills_supported(self, name, p)
        if name.startswith("org_marketing_"):
            from org_candidate.tools import NAMES as _ORG, supported as _org_supported
            if name in _ORG:
                return _org_supported(self, name, p)
        if name.startswith("marketing_funnel_"):
            from funnel_api_candidate.tools import NAMES as _FUNNEL_API, supported as _funnel_api_supported
            if name in _FUNNEL_API:
                return _funnel_api_supported(self, name, p)
        if name.startswith("chatting_"):
            from chat_http_candidate.tools import NAMES as _CHAT_HTTP, supported as _chat_http_supported
            if name in _CHAT_HTTP:
                return _chat_http_supported(self, name, p)
        from .marketing_combined import BY_NAME as COMBINED, supported as combined_supported
        if name in COMBINED:
            return self.marketing_root.exists() and combined_supported(self.config,p,name)
        try:
            from chat_admin_candidate.catalog_install import READ_TOOLS as _ADMIN_READS, supported as _admin_supported
        except ImportError:
            _ADMIN_READS = {}
        if name in _ADMIN_READS:
            return _admin_supported(self, name, p)
        try:
            from chat_admin_candidate.chat_parity_bridge import NAMES as _CP_NAMES, supported as _cp_supported
        except ImportError:
            _CP_NAMES = frozenset()
        if name in _CP_NAMES:
            return _cp_supported(self, name, p)
        from .extended import READS,WRITES
        if name in READS or name in WRITES:
            if not self.config.get("enable_extended_catalog",False):return False
            if name in WRITES and not self.config.get("enable_self_mutations" if name.startswith("self_") else "enable_marketing_mutations",False):return False
            if name.startswith("marketing_"):return p.marketing and p.tenant=="main" and self.marketing_root.exists()
            if name.startswith("self_"):return bool(((self.writer or self.write_client) if name in WRITES else self.node) and p.self_account_id and p.owner in {"Vincent","Eleanor"})
            if name.startswith("chatting_"):return bool(self.node and p.creator_ids)
        if name == "holefm_weekly_overview":
            return p.marketing or bool(p.self_account_id and self.node)
        if name.startswith("marketing_"):
            write=name in {"marketing_task_update","marketing_account_status_record"}
            return p.marketing and p.tenant == "main" and self.marketing_root.exists() and (not write or self.config.get("enable_marketing_mutations", False))
        if name.startswith("self_"):
            return bool(p.self_account_id and p.owner in {"Vincent", "Eleanor"} and self.node)
        if name.startswith("chatting_"):
            return bool(self.node and p.creator_ids)
        return False

    def _m(self, module):
        for p in [self.marketing_root, self.marketing_root / "core"]:
            if str(p) not in sys.path:
                sys.path.insert(0, str(p))
        # The connector never needs the generation/chat provider credentials in
        # Marketing's .env. Only two existing bridge credentials may be supplied
        # to this service after explicit access approval. This replaces the
        # in-process loader, not the application's files or service behavior.
        for name in ("config_loader","core.config_loader"):
            config=importlib.import_module(name)
            if not getattr(config.load_env,"_mcp_scoped",False):
                def scoped_env():
                    return {k:os.environ[k] for k in ("BRIDGE_ADMIN_TOKEN","BRIDGE_STATS_TOKEN") if os.environ.get(k)}
                scoped_env._mcp_scoped=True
                config.load_env=scoped_env
                config.cfg.cache_clear()
        for name in ("state", "core.state"):
            adapt_read_lock(importlib.import_module(name))
        bridge=importlib.import_module("bridge_admin")
        if not getattr(bridge._call,"_mcp_bounded",False):
            original=bridge._call
            def bounded_bridge(method,path,**kwargs):
                if _READ_GUARD.get() is not None or self.config.get('native_write_worker'):
                    from .write_guard import granted as _granted
                    allowed=method=="GET" or (method=="PUT" and urlsplit(path).path=="/api/config" and _granted("bridge_config") and _READ_GUARD.get() is None)
                    if not allowed or urlsplit(path).path not in {"/api/config","/api/stats"} or bridge._base()!="http://127.0.0.1:8788":
                        if _READ_GUARD.get() is not None:_READ_GUARD.get().append({"event":"unapproved_bridge_operation"})
                        raise PermissionError("Only fixed local bridge reads are available")
                    kwargs["timeout"]=min(float(kwargs.get("timeout",12)),1.5)
                return original(method,path,**kwargs)
            bounded_bridge._mcp_bounded=True
            bridge._call=bounded_bridge
        return importlib.import_module(module)

    _page=staticmethod(page)

    def _read_context(self):
        return read_guard(allow_local_bridge=self.config.get("allow_local_bridge_reads",False))

    def _market(self, p):
        if not p.marketing or p.tenant != "main":
            raise Fault("forbidden", "This connection has no access to that Marketing workspace", 403)
        if self.config.get('native_write_worker') and self.config.get('attested_write_worker'):
            # Only the fixed private worker uses this config, after the original
            # OAuth request and current SSO/mode/role were checked by the private
            # verifier. This prevents granting root-worker access to SSO secrets.
            return
        if not self.node:
            raise Fault("identity_check_unavailable", "Live backend ownership validation is required", 503)
        self.node.call("identity.check", p, {"mode": "marketing"})

    def _snapshot(self, p):
        self._market(p)
        with self.cache_lock:
            hit = self.cache.get((p.tenant, "snapshot"))
            if hit and time.monotonic()-hit[0] < 10:
                return copy.deepcopy(hit[1])
            with read_guard(allow_local_bridge=self.config.get("allow_local_bridge_reads", False)):
                state=self._m("state")
                with state.campaigns_lock():
                    snapshot = self._m("operating_state").build(include_work_plan=False)
                    if {"control","camps"}.intersection(snapshot.get("errors",{})):
                        raise Fault("source_unavailable","The current account or Test projection is unavailable; no provider refresh was attempted",503)
                    snapshot["_raw_campaigns"]={c["id"]:c for c in state.get_campaigns()}
            self.cache[(p.tenant, "snapshot")] = (time.monotonic(), snapshot)
            return copy.deepcopy(snapshot)

    def marketing_snapshot(self, p, a):
        s = self._snapshot(p)
        return {k: s.get(k) for k in ["macro", "journey", "bottleneck", "strategy", "account_progress", "qualified_count", "qualified_needed", "test_summary", "testing_map"]} | {
            "account_status_note":"Account progress is the current backend projection. A Test FAIL is not an explicit account qualification failure; saved account status is available separately.",
            "_freshness": {"projection_generated_at": s.get("generated_at"), "provider_observed_at": None,
                           "note": "Projection time is not evidence observation time"}}

    def marketing_recent_tests(self, p, a):
        s = self._snapshot(p)
        tests = s.get("tests", [])
        since, until = a.get("since"), a.get("until")
        rows, undated = [], 0
        for t in tests:
            raw=s.get("_raw_campaigns",{}).get(t["id"],{})
            observed = times(raw)
            observation_dates = [str(x["value"])[:10] for x in observed if isinstance(x["value"], str)]
            result_at=(raw.get("qualification_read") or {}).get("decision",{}).get("at") if isinstance((raw.get("qualification_read") or {}).get("decision"),dict) else None
            result_at=result_at or (t.get("read") or {}).get("decision_at")
            published = (t.get("read") or {}).get("first_published_at") or t.get("first_published_at")
            # Publication is an observed event, but is not called a result date.
            dates = observation_dates + ([str(result_at)[:10]] if result_at else []) + ([str(published)[:10]] if published else [])
            if (since or until) and not dates:
                undated += 1
                continue
            if dates and not any((not since or d >= since) and (not until or d <= until) for d in dates):
                continue
            rows.append({k: t.get(k) for k in ["id", "name", "profile_id", "stage", "evidence_domain", "phase", "gate_status", "evidence_result", "gate_reason", "gate_missing", "next_action", "cluster", "format", "planned_start", "first_published_at", "published", "total", "combined_reach", "usr", "pvr"]} | {
                "observation_times": observed, "result_observed_at": result_at,
                "views": ((t.get("read") or {}).get("totals") or {}).get("views"),
                "note": "Test result does not set account qualification status"})
        return {**page(rows, a), "undated_excluded": undated,
                "_freshness": {"projection_generated_at": s.get("generated_at"), "provider_observed_at": None}}

    def marketing_test_detail(self, p, a):
        s = self._snapshot(p)
        t = next((t for t in s.get("tests", []) if t.get("id") == a["test_id"]), None)
        with read_guard(allow_local_bridge=self.config.get("allow_local_bridge_reads", False)):
            raw = self._m("state").get_campaign(a["test_id"])
            if raw is None:
                raise Fault("not_found", "Test not found in this workspace", 404)
            evaluation = self._m("funnels").evaluate_campaign(raw)
        evidence = {key: raw.get(key) for key in ["qualification_read", "ofm_inputs", "attention_baseline", "baseline", "failed", "archived", "failure_reason", "owner_exception"] if key in raw}
        design = raw.get("test_design") if isinstance(raw.get("test_design"), dict) else None
        import hashlib as _h
        test_revision = _h.sha256(json.dumps(raw, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()
        return {"test": t, "evaluation": evaluation, "saved_evidence": evidence,
                "test_design": design or {"label": "No saved Test design (created before the setting): legacy 9 Normal Reels", "reels": 9, "legacy": True},
                "target_reel_count": raw.get("target_reel_count"), "revision": test_revision,
                "history_count": len(raw.get("qualification_read_history", [])),
                "_freshness": {"observation_times": times(raw), "provider_observed_at": None}}

    def marketing_weekly_tasks(self, p, a):
        self._market(p)
        snapshot=self._snapshot(p)
        with read_guard(allow_local_bridge=self.config.get("allow_local_bridge_reads", False)):
            data = self._m("work_planning").view(week=a.get("week"),rules={key:snapshot.get(key) for key in ["tasks","accounts","tests","reads","generated_at"]},include_all=bool(a.get("include_done")))
        tasks = [_compact_card(t) for t in data.pop("tasks", [])]
        if a.get("include_done"):  # owner 2026-10-25: finished cards stay readable for the Grok team
            data["done"]=page([_compact_card(t) for t in data.pop("all_tasks",None) or tasks if t.get("status") in ("done","cancelled")],a)
        data.pop("all_tasks",None)
        for key in ("unscheduled","waiting"):
            data[key]=page([_compact_card(t) for t in data.get(key,[])],a)
        data["today"]={key:page([_compact_card(t) for t in value],a) if isinstance(value,list) else value for key,value in data.get("today",{}).items()}
        data.pop("choices",None)
        result = {**data, "tasks": page(tasks, a), "_freshness": {"provider_observed_at": None, "source": "canonical saved work plan"}}
        budget = a.get("_budget", 200000)
        size = lambda: len(json.dumps(result, ensure_ascii=False, default=str).encode())
        SUMMARY = ("id", "title", "status", "owner", "kind", "scheduled_date", "is_overdue", "updated_at")
        def rows(keys, fn):
            for key in keys:
                block = result.get("today", {}).get(key[6:]) if key.startswith("today:") else result.get(key)
                if isinstance(block, dict) and isinstance(block.get("items"), list):
                    block["items"] = [fn(t) for t in block["items"]]
        LISTS = ("tasks", "unscheduled", "waiting", "done")
        TODAY = tuple("today:" + k for k, v in result.get("today", {}).items() if isinstance(v, dict))
        if size() > budget:  # v226: today lists repeat the board -> summaries
            rows(TODAY, lambda t: {k: t.get(k) for k in SUMMARY} if isinstance(t, dict) else t); result["today_summarised"] = True
        if size() > budget:  # v226: shorter text, last history entry
            rows(LISTS, lambda t: _compact_card(t, 400, 1)); result["text_shortened"] = True
        if size() > budget:  # v226b: rows as summaries (marketing_task_detail has the full card)
            rows(LISTS, lambda t: {k: t.get(k) for k in SUMMARY} if isinstance(t, dict) else t); result["rows_summarised"] = True
        return result

    def marketing_task_detail(self, p, a):
        self._market(p)
        snapshot=self._snapshot(p)
        try:
            with read_guard(allow_local_bridge=self.config.get("allow_local_bridge_reads", False)):
                data = self._m("work_planning").view(task_id=a["task_id"],rules={key:snapshot.get(key) for key in ["tasks","accounts","tests","reads","generated_at"]})
        except ValueError as exc:
            raise Fault(getattr(exc, "code", "not_found"), "Task not found in this workspace", getattr(exc, "status", 404)) from None
        return {"task": data.get("task"), "revision": data.get("revision"), "_freshness": {"provider_observed_at": None}}

    def marketing_accounts(self, p, a):
        self._market(p)
        with read_guard(allow_local_bridge=self.config.get("allow_local_bridge_reads", False)):
            rows = self._m("funnels").profiles(include_archived=a.get("include_archived", False))
        allowed = {"id", "label", "ig_handle", "platform", "archived", "discarded", "discard_reason", "qualification_status", "qualification_failed", "role", "updated", "created"}
        return page([{k:v for k,v in row.items() if k in allowed} for row in rows], a)

    def marketing_team(self, p, a):
        self._market(p)
        with read_guard(allow_local_bridge=self.config.get("allow_local_bridge_reads", False)):
            return self._m("team").view()

    def marketing_goals(self, p, a):
        self._market(p)
        with read_guard(allow_local_bridge=self.config.get("allow_local_bridge_reads", False)):
            data = self._m("goals").cached_view()
        return {"cache_available": data is not None, "goals": data,
                "_freshness": {"observation_times": times(data), "provider_observed_at": None,
                               "source": "existing goals cache; never goals.view()"}}

    def marketing_account_setup(self, p, a):
        self._market(p)
        with read_guard(allow_local_bridge=self.config.get("allow_local_bridge_reads", False)):
            return self._m("fresh_accounts").view(a["account_id"])

    def marketing_task_update(self, p, a):
        if self.write_client:return self.write_client.call('marketing_task_update',a)
        self._market(p)
        # Ongoing write access must be approved separately from building the connector.
        if not self.config.get("enable_marketing_mutations", False):
            raise Fault("activation_required", "Task mutation grants have not been activated", 403)
        try:
            current = self.marketing_task_detail(p, {"task_id": a["task_id"]})
            task = current.get("task") or {}
            # Strict personal owner boundary, even though the main portfolio is shared.
            if not p.task_owner_id:
                raise Fault("activation_required","An explicit subject-to-task-owner binding is required",403)
            # v187 owner 2026-10-26 (X2): the owner identity (ceo = Vincent) may edit any card, so the Chief of Staff keeps
            # the dev list and launch cards current; every other identity still edits only its own cards.
            if task.get("owner") != p.task_owner_id and not (p.tenant == "main" and p.role == "owner" and p.task_owner_id == "ceo"):
                raise Fault("forbidden", "Only the authenticated task owner can edit this task", 403)
            with self._m("state").campaigns_lock():
                planner=self._m('work_planning')
                with task_origin(planner,p,a):result=planner.apply('update',**a)
            with self.cache_lock:
                self.cache.clear()
            return mutation_result(result,'task')
        except ValueError as exc:
            raise Fault(getattr(exc, "code", "invalid_edit"), "The task edit was rejected by the canonical backend", getattr(exc, "status", 400)) from None

    def marketing_account_status_record(self,p,a):
        if self.write_client:return self.write_client.call('marketing_account_status_record',a)
        self._market(p)
        if p.role!="owner" or not self.config.get("enable_marketing_mutations",False):
            raise Fault("forbidden","Account-status writes have not been granted to this identity",403)
        try:
            result=self._m("fresh_accounts").apply(a["account_id"],"update",patch={"checks":{"account_status":{"confirmed":a["confirmed"],"evidence":a["evidence"]}}},
                expected_revision=a["expected_revision"],request_id=a["request_id"],reason=a["reason"])
            with self.cache_lock:
                self.cache.clear()
            return mutation_result(result,'account')
        except ValueError as exc:
            raise Fault(getattr(exc,"code","invalid_edit"),"The account-status record was rejected by the canonical backend",getattr(exc,"status",400)) from None

    def self_war_map(self, p, a):
        return self.node.call("self.war_map", p, a)

    def self_task_detail(self, p, a):
        return self.node.call("self.task", p, a)

    def self_workspace_index(self, p, a):
        return self.node.call("self.index", p, a)

    def self_records(self, p, a, dbid):
        return self.node.call("self.records", p, {**a, "database_id": dbid})

    def chatting_creators(self, p, a):
        return self.node.call("chat.creators", p, a)

    def chatting_conversations(self, p, a):
        return self.node.call("chat.conversations", p, a)

    def chatting_conversation_detail(self, p, a):
        return self.node.call("chat.conversation", p, a)

    def chatting_records(self, p, a, kind):
        return self.node.call("chat.records", p, {**a, "kind": kind})

    def chatting_notifications(self, p, a):
        return self.node.call("chat.notifications", p, a)

    def weekly_overview(self, p, a):
        week = date.fromisoformat(a["week"]) if a.get("week") else datetime.now(timezone.utc).date()
        monday = week - timedelta(days=week.weekday())
        previous = monday - timedelta(days=7)
        result = {"week_start": monday.isoformat(), "previous_week_start": previous.isoformat(), "owner": p.owner}
        if p.marketing and "marketing.read" in p.scopes:
            result["marketing"] = self.marketing_snapshot(p, {})
            result["last_week_tests"] = self.marketing_recent_tests(p, {"since": previous.isoformat(), "until": (monday-timedelta(days=1)).isoformat(), "limit": a.get("limit", 20)})
            result["weekly_tasks"] = self.marketing_weekly_tasks(p, {"week": monday.isoformat(), "limit": a.get("limit", 20), "_budget": 90000})  # v226b
            result["kpis"] = self.marketing_goals(p, {})
        if p.self_account_id and "self.read" in p.scopes and self.node:
            result["self_war_map"] = self.self_war_map(p, {"date": week.isoformat(), "limit": a.get("limit", 20)})
        result["_freshness"] = {"provider_observed_at": None, "note": "Each component retains its saved evidence timestamps; the week is a planning window, not proof of publication"}
        return result

    def close(self):
        if self.node:
            self.node.close()
        if self.writer:
            self.writer.close()
