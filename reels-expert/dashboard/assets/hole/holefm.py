#!/usr/bin/env python3
"""holefm — the hole.fm Marketing CLI and MCP server for Codex (one file, Python 3.9+, standard library only).

An agency account's Codex (or the owner's) works in its own hole.fm Marketing through the API, with a Marketing API token from
Marketing → Settings → Codex access. The token reaches that account's Marketing only. Nothing here changes the dashboard's code.

Setup
  1. Save this file, e.g. ~/.holefm/holefm.py
  2. Token: put it in ~/.holefm/token (one line, chmod 600) or the environment variable HOLEFM_MARKETING_TOKEN.
  3. Check:  python ~/.holefm/holefm.py whoami
  4. Codex MCP (optional, recommended) in ~/.codex/config.toml:
       [mcp_servers.holefm]
       command = "python3"            # "python" on Windows
       args = ["/home/you/.holefm/holefm.py", "mcp"]

CLI
  holefm whoami                         check the token and show the account's current Macro
  holefm brief [--test ID] [--review]   the Today brief (markdown): Macro, the one thing, tasks, tests, this week
  holefm team                           team, task owners, confirmed decisions and open questions
  holefm goals                          this week's targets vs actuals and the month's key results
  holefm reels ACTION k=v ...           test Reels: find account=@h | status test=ID | assign test=ID posts=P1:EC:RV,P2 |
                                        set test=ID n=3 us_pct=31.5 desire=icp | declare account=@h | stage-a account=@h cluster="C2 · …"
  holefm log ACCOUNT KIND [N] [POST_ID] log posts made outside Zernio (KIND: stories | carousels | trial_reels | normal_reels)
  holefm files [NAME]                   list the data files, or print one (JSON)
  holefm file-write NAME FILE.json      replace one data file with FILE.json (a backup is kept on the server)
  holefm get /api/PATH [k=v ...]        any read endpoint (JSON)
  holefm post /api/PATH '{"json":1}'    any write endpoint (JSON body)
  holefm skill                          print the Codex skill (how to use this account's Marketing)
  holefm mcp                            run as an MCP server on stdin/stdout (for Codex)
Environment: HOLEFM_MARKETING_TOKEN, HOLEFM_URL (default https://dashboard.holeacquisition.com)."""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

VERSION = "1.0.0"
BASE = (os.environ.get("HOLEFM_URL") or "https://dashboard.holeacquisition.com").rstrip("/")


class HoleFmError(Exception):
    pass


def token() -> str:
    t = (os.environ.get("HOLEFM_MARKETING_TOKEN") or "").strip()
    if not t:
        f = Path.home() / ".holefm" / "token"
        if f.exists():
            t = f.read_text(encoding="utf-8").strip()
    if not t.startswith("hfm_"):
        raise HoleFmError("No Marketing API token: make one in Marketing → Settings → Codex access, then put it in "
                          "~/.holefm/token or the HOLEFM_MARKETING_TOKEN environment variable.")
    return t


def call(method: str, path: str, body=None, query: dict | None = None, raw: bool = False):
    if not path.startswith("/api/"):
        raise HoleFmError("paths start with /api/")
    url = BASE + path + (("&" if "?" in path else "?") + urllib.parse.urlencode(query) if query else "")
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {token()}", "Accept": "application/json, text/markdown",
        "User-Agent": f"holefm/{VERSION}", **({"Content-Type": "application/json"} if data is not None else {})})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            text = r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:400]
        if e.code == 401:
            raise HoleFmError("401: the token is missing, wrong or revoked. Make a new one in Marketing → Settings → Codex access.") from None
        raise HoleFmError(f"{e.code}: {detail}") from None
    except urllib.error.URLError as e:
        raise HoleFmError(f"could not reach {BASE}: {e.reason}") from None
    if raw:
        return text
    try:
        return json.loads(text)
    except ValueError:
        return text


def _kv(args: list[str]) -> dict:
    out = {}
    for a in args:
        k, sep, v = a.partition("=")
        if not sep:
            raise HoleFmError(f"expected key=value, got {a!r}")
        try:
            out[k] = json.loads(v)
        except ValueError:
            out[k] = v
    return out


def _n(v) -> str:
    return "?" if v is None else (f"{v:g}" if isinstance(v, (int, float)) else str(v))


def goals_text(g: dict) -> str:
    w, m = g.get("week") or {}, g.get("month") or {}
    lines = [f"Week {w.get('label')} · day {w.get('day')} of 7 ({w.get('elapsed_pct')}%) · {m.get('label')}"]
    for r in g.get("output") or []:
        if r.get("target"):
            lines.append(f"- {r['label']}: {_n(r['actual'])} / {_n(r['target'])} ({r['status']})")
    for k in g.get("key_results") or []:
        flow = k.get("kind") == "flow"
        lines.append(f"- KR {k['label']}{' · ' + k['account_handle'] if k.get('account_handle') else ''}: "
                     + (f"{_n(k['week_actual'])} / {_n(k['week_target'])} this week" if flow else f"{_n(k['month_actual'])} / {_n(k['month_target'])} this month")
                     + f" ({k['status']}) — {k.get('objective')}")
    for gap in g.get("gaps") or []:
        lines.append(f"! {gap}")
    return "\n".join(lines)


def reels(action: str, kv: dict) -> dict:
    body = {"action": action, **kv}
    if "posts" in body and not isinstance(body["posts"], list):
        body["posts"] = [p for p in str(body["posts"]).split(",") if p]
    if action == "set":
        fields = {k: v for k, v in kv.items() if k not in ("test", "n")}
        body = {"action": "set", "test": kv.get("test"), "n": kv.get("n"), "fields": fields}
    return call("POST", "/api/test-reels", body)


def log_post(account: str, kind: str, n: int = 1, post_id: str | None = None) -> dict:
    accts = (call("GET", "/api/goals") or {}).get("accounts_os") or []
    want = "@" + account.lstrip("@").lower()
    hit = next((a for a in accts if a.get("id") == account or str(a.get("handle", "")).lower() == want), None)
    if not hit:
        raise HoleFmError(f"no account {account} in this Marketing (accounts: {', '.join(a.get('handle', '') for a in accts) or 'none'})")
    return call("POST", "/api/goals", {"action": "log", "profile_id": hit["id"], "kind": kind, "n": n, "post_id": post_id})


# ---------------- MCP (JSON-RPC 2.0 over stdio, newline-delimited) ----------------
TOOLS = [
    ("holefm_brief", "The Today brief (markdown): current Macro, the one thing to fix, tasks with owners, tests, this week's goals. Start here.",
     {"test": {"type": "string", "description": "Optional test id for one test's detail"}, "review": {"type": "boolean"}}, []),
    ("holefm_team", "Team, who owns each Today task, confirmed decisions and open questions (markdown). Act on confirmed decisions only.", {}, []),
    ("holefm_goals", "This week's targets vs actuals (posting cadence per account) and the month's OKR key results.", {}, []),
    ("holefm_test_reels", "Test Reels commands: find (account), status (test), assign (test, posts: ['POST:EC:RV:N']), set (test, n, fields), declare (account), stage-a (account, cluster), sync.",
     {"action": {"type": "string", "enum": ["find", "status", "assign", "set", "sync", "declare", "stage-a"]}, "account": {"type": "string"},
      "test": {"type": "string"}, "posts": {"type": "array", "items": {"type": "string"}}, "n": {"type": "integer"},
      "fields": {"type": "object"}, "cluster": {"type": "string"}, "format": {"type": "string"}, "day1": {"type": "string"}}, ["action"]),
    ("holefm_log_post", "Log Stories / Carousels / Trial Reels / Normal Reels posted outside Zernio (a Trial Reel's Zernio post id moves it from Normal to Trial).",
     {"account": {"type": "string", "description": "@handle or account id"}, "kind": {"type": "string", "enum": ["stories", "carousels", "trial_reels", "normal_reels"]},
      "n": {"type": "integer", "minimum": 1, "maximum": 50}, "post_id": {"type": "string"}}, ["account", "kind"]),
    ("holefm_file_read", "Read one data file (Market competitors, formats, research, clusters, ECs, Brand Core…). Without a name: the list.",
     {"name": {"type": "string"}}, []),
    ("holefm_file_write", "Replace one data file with the whole new JSON (read it first; change only what you mean to). The server keeps a backup.",
     {"name": {"type": "string"}, "data": {}}, ["name", "data"]),
    ("holefm_get", "Any read endpoint of this Marketing (path starts with /api/).", {"path": {"type": "string"}, "query": {"type": "object"}}, ["path"]),
    ("holefm_post", "Any write endpoint of this Marketing (path starts with /api/, JSON body). Prefer the specific tools above.",
     {"path": {"type": "string"}, "body": {"type": "object"}}, ["path", "body"]),
    ("holefm_skill", "How to work in this Marketing: sections, endpoints, rules (the Codex skill, markdown).", {}, []),
]


def run_tool(name: str, a: dict):
    if name == "holefm_brief":
        q = {**({"test": a["test"]} if a.get("test") else {}), **({"review": "1"} if a.get("review") else {})}
        return call("GET", "/api/operating-state", query={"format": "md", **q}, raw=True)
    if name == "holefm_team":
        return call("GET", "/api/team", query={"format": "md"}, raw=True)
    if name == "holefm_goals":
        return goals_text(call("GET", "/api/goals"))
    if name == "holefm_test_reels":
        kv = {k: v for k, v in a.items() if k != "action"}
        if a.get("action") == "set":
            return call("POST", "/api/test-reels", {"action": "set", "test": a.get("test"), "n": a.get("n"), "fields": a.get("fields") or {}})
        return call("POST", "/api/test-reels", {"action": a.get("action"), **kv})
    if name == "holefm_log_post":
        return log_post(str(a["account"]), str(a["kind"]), int(a.get("n") or 1), a.get("post_id"))
    if name == "holefm_file_read":
        return call("GET", "/api/state-files", query={"name": a["name"]} if a.get("name") else None)
    if name == "holefm_file_write":
        return call("POST", "/api/state-files", {"name": a["name"], "data": a["data"]})
    if name == "holefm_get":
        return call("GET", a["path"], query=a.get("query"))
    if name == "holefm_post":
        return call("POST", a["path"], a.get("body") or {})
    if name == "holefm_skill":
        return call("GET", "/api/codex-skill", raw=True)
    raise HoleFmError(f"unknown tool {name}")


def mcp() -> None:
    def send(msg):
        sys.stdout.write(json.dumps(msg) + "\n")
        sys.stdout.flush()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        mid, method = msg.get("id"), msg.get("method")
        if mid is None:  # notifications (initialized, cancelled): nothing to answer
            continue
        try:
            if method == "initialize":
                ver = (msg.get("params") or {}).get("protocolVersion") or "2024-11-05"
                result = {"protocolVersion": ver, "capabilities": {"tools": {}},
                          "serverInfo": {"name": "holefm", "version": VERSION},
                          "instructions": "hole.fm Marketing for this account. Start with holefm_brief; read holefm_skill for the rules."}
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": [{"name": n, "description": d,
                                     "inputSchema": {"type": "object", "properties": p, "required": r}} for n, d, p, r in TOOLS]}
            elif method == "tools/call":
                params = msg.get("params") or {}
                try:
                    out = run_tool(params.get("name", ""), params.get("arguments") or {})
                    text = out if isinstance(out, str) else json.dumps(out, indent=1, ensure_ascii=False)
                    result = {"content": [{"type": "text", "text": text[:200_000]}]}
                except HoleFmError as e:
                    result = {"content": [{"type": "text", "text": str(e)}], "isError": True}
            else:
                send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"unknown method {method}"}})
                continue
            send({"jsonrpc": "2.0", "id": mid, "result": result})
        except Exception as e:  # never crash the server on one bad call
            send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": str(e)[:300]}})


def main(argv: list[str]) -> int:
    for s in (sys.stdin, sys.stdout, sys.stderr):  # pipes (Codex, MCP) are UTF-8 even on Windows
        try:
            if not s.isatty():
                s.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError, OSError):
            pass
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    cmd, rest = argv[0], argv[1:]
    try:
        if cmd == "mcp":
            mcp()
            return 0
        if cmd == "whoami":
            s = call("GET", "/api/operating-state")
            m = (s or {}).get("macro") or {}
            print(f"OK · {BASE} · Macro {m.get('n')} · {m.get('name')} · {len(s.get('accounts') or [])} accounts")
        elif cmd == "brief":
            q = {"format": "md"}
            if "--test" in rest:
                q["test"] = rest[rest.index("--test") + 1]
            if "--review" in rest:
                q["review"] = "1"
            print(call("GET", "/api/operating-state", query=q, raw=True))
        elif cmd == "team":
            print(call("GET", "/api/team", query={"format": "md"}, raw=True))
        elif cmd == "goals":
            print(goals_text(call("GET", "/api/goals")))
        elif cmd == "reels":
            print(json.dumps(reels(rest[0], _kv(rest[1:])), indent=1, ensure_ascii=False))
        elif cmd == "log":
            print(json.dumps(log_post(rest[0], rest[1], int(rest[2]) if len(rest) > 2 else 1, rest[3] if len(rest) > 3 else None), indent=1))
        elif cmd == "files":
            print(json.dumps(call("GET", "/api/state-files", query={"name": rest[0]} if rest else None), indent=1, ensure_ascii=False))
        elif cmd == "file-write":
            data = json.loads(Path(rest[1]).read_text(encoding="utf-8"))
            print(json.dumps(call("POST", "/api/state-files", {"name": rest[0], "data": data}), indent=1))
        elif cmd == "get":
            print(json.dumps(call("GET", rest[0], query=_kv(rest[1:]) or None), indent=1, ensure_ascii=False))
        elif cmd == "post":
            print(json.dumps(call("POST", rest[0], json.loads(rest[1]) if len(rest) > 1 else {}), indent=1, ensure_ascii=False))
        elif cmd == "skill":
            print(call("GET", "/api/codex-skill", raw=True))
        else:
            print(f"unknown command {cmd!r}; run: holefm help", file=sys.stderr)
            return 2
        return 0
    except (HoleFmError, IndexError, ValueError, OSError) as e:
        print(f"holefm: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
