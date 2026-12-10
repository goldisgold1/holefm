"""System Tracker canvas (Vincent 2026-11-05: "make it a blank canvas and an mcp so my holebot can modify it when we change
systems around"). UNPINNED, new file.

The flowchart is data, not code: state/system_tracker_canvas.json holds lanes, boxes (x, y, width, which live checks they show)
and arrows. The page draws whatever is here; core/system_tracker.py only measures the checks. HoleBot edits the canvas through
the tracker_* tools on the hole.fm goals MCP. Every write needs Vincent's own words, a reason, a new request_id and the
current revision (same guard as the goals tools). Each save keeps the previous version (state/system_tracker_canvas.history/),
so tracker_restore can undo. Colors are never typed: a box's color is the worst of its checks; a box with no check is grey.
Writes here never touch rules, caps, Autopilot, mappings, Brand Core or any other hole.fm file.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(os.environ.get("ST_ROOT") or Path(__file__).resolve().parents[1])
STATE = Path(os.environ.get("ST_STATE_DIR") or ROOT / "state")
CANVAS = STATE / "system_tracker_canvas.json"
HISTDIR = STATE / "system_tracker_canvas.history"
CONFIG = STATE / "system_tracker_config.json"
RANK = {"red": 3, "yellow": 2, "green": 1, "grey": 0}
STYLES = ("solid", "dotted", "loop", "note")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,24}$")
MAX = {"nodes": 120, "lanes": 30, "edges": 300}


class GuardError(ValueError):
    pass


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _rev(c):
    body = {k: c.get(k) for k in ("size", "lanes", "nodes", "edges")}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def _atomic(path, obj):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def config():
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def all_checks(cfg=None):
    cfg = cfg or config()
    out = dict(cfg["boxes"])
    for k, v in (cfg.get("custom_checks") or {}).items():
        out.setdefault(k, {**v, "custom": True})
    return out


def load():
    try:
        c = json.loads(CANVAS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        c = {"version": 1, "size": {"w": 1360, "h": 1200}, "lanes": [], "nodes": [], "edges": [], "log": [], "request_ids": []}
    c["revision"] = _rev(c)
    return c


def public(c):
    return {"revision": c["revision"], "size": c.get("size"), "lanes": c.get("lanes", []), "nodes": c.get("nodes", []),
            "edges": c.get("edges", []), "updated_at": c.get("updated_at"), "updated_by": c.get("updated_by")}


# ---------- guard + save ----------
def _guard(c, a):
    words = str(a.get("owner_instruction") or "").strip()
    if len(words) < 3:
        raise GuardError("owner_instruction is required: copy Vincent's own message asking for this change")
    if not str(a.get("reason") or "").strip():
        raise GuardError("reason is required (one line)")
    rid = str(a.get("request_id") or "").strip()
    if not rid or len(rid) > 100:
        raise GuardError("request_id is required (a new unique id, e.g. a UUID)")
    if rid in (c.get("request_ids") or []):
        raise GuardError(f"request_id {rid} was already used; make a new one")
    if str(a.get("revision") or "") != c["revision"]:
        raise GuardError(f"stale revision: the canvas is at {c['revision']}; call tracker_read again")


def _save(c, a, tool, summary):
    HISTDIR.mkdir(exist_ok=True)
    if CANVAS.exists():
        prev = json.loads(CANVAS.read_text(encoding="utf-8"))
        _atomic(HISTDIR / f"{time.strftime('%Y%m%dT%H%M%S')}-{_rev(prev)}.json", prev)
        for old in sorted(HISTDIR.glob("*.json"))[:-60]:
            old.unlink()
    by = str(a.get("by") or "COS")[:40]
    c["updated_at"], c["updated_by"] = _now(), by
    c.setdefault("log", []).append({"at": c["updated_at"], "by": by, "tool": tool, "summary": summary[:300],
                                    "reason": str(a.get("reason"))[:300], "owner_instruction": str(a.get("owner_instruction"))[:600],
                                    "request_id": str(a.get("request_id"))})
    c["log"] = c["log"][-300:]
    c.setdefault("request_ids", []).append(str(a.get("request_id")))
    c["request_ids"] = c["request_ids"][-1000:]
    c.pop("revision", None)
    _atomic(CANVAS, c)
    c["revision"] = _rev(c)
    return {"ok": True, "revision": c["revision"], "done": summary}


# ---------- validation helpers ----------
def _id(v, what):
    v = str(v or "").strip()
    if not ID_RE.match(v):
        raise ValueError(f"{what} must be 1-24 letters, digits, _ or - (got {v!r})")
    return v


def _num(a, k, lo, hi):
    if k not in a or a[k] is None:
        return None
    try:
        v = int(round(float(a[k])))
    except (TypeError, ValueError):
        raise ValueError(f"{k} must be a number")
    if not lo <= v <= hi:
        raise ValueError(f"{k} must be between {lo} and {hi}")
    return v


def _text(a, k, n=120):
    if k not in a or a[k] is None:
        return None
    v = str(a[k]).strip()
    if len(v) > n:
        raise ValueError(f"{k} is too long (max {n} characters)")
    return v


def _new_id(c, prefix, key):
    used = {x["id"] for x in c.get(key, [])}
    i = 1
    while f"{prefix}{i}" in used:
        i += 1
    return f"{prefix}{i}"


def _point(p):
    if not isinstance(p, (list, tuple)) or len(p) != 2:
        raise ValueError("each via point is [x, y]")
    return [int(round(float(p[0]))), int(round(float(p[1])))]


# ---------- tools ----------
def tracker_read(a=None, snapshot=None):
    """Canvas + every available check with its live status (snapshot passed in by the caller to avoid a second read)."""
    c = load()
    cfg = config()
    snap = snapshot or {}
    boxes = snap.get("boxes") or {}
    checks = [{"id": k, "label": v.get("label"), "owner": v.get("owner"), "measures": v.get("measure"),
               "kind": v.get("kind") if v.get("custom") else "built-in",
               "status": (boxes.get(k) or {}).get("status"), "now": (boxes.get(k) or {}).get("face"),
               "on_canvas": [n["id"] for n in c.get("nodes", []) if k in (n.get("checks") or [])]}
              for k, v in all_checks(cfg).items()]
    try:  # what the 08:30 daily brief should say (written every 5 min by tracker_actions; COS reads it here)
        b = json.loads((STATE / "system_tracker_brief.json").read_text(encoding="utf-8"))
        brief = {k: b.get(k) for k in ("generated_ict", "headline", "causes", "for_vincent", "with_cos", "fixed_24h")}
        brief["new_red_24h"] = (b.get("new_red_24h") or [])[:12]
    except (OSError, ValueError):
        brief = None
    return {"revision": c.get("revision") or _rev(c), "canvas": public(c), "checks": checks, "daily_brief": brief, "check_kinds": KINDS, "counts": snap.get("counts"), "bottleneck": snap.get("bottleneck"), "cards": snap.get("actions"),
            "causes": ({k: snap["causes"].get(k) for k in ("headline", "sub", "top", "more", "waiting_on", "also_waiting_on", "rule", "error")}
                       if isinstance(snap.get("causes"), dict) else None),
            "recent_changes": [{k: x.get(k) for k in ("at", "by", "tool", "summary")} for x in (c.get("log") or [])[-10:]],
            "how": "Coordinates are pixels from the canvas top-left (about 1360 wide). Boxes are ~218 wide, ~70-120 tall; "
                   "leave ~15 px between boxes. A box's color is the worst of its checks; no check = grey. Arrow style: solid "
                   "(work flows), dotted (feeds/supports), loop (learning loop, orange), note (not drawn; written in the box). "
                   "Writes need Vincent's own words + reason + new request_id + this revision. Many edits at once: tracker_batch (one version, one undo). size=big makes a home-view box. A box note shows under its live face (use it for the pass rule). Ladder steps: check kind ladder_step; one box per account: check kind account_stage. Causes: a red with a red upstream is a symptom of it (upstream = the check's "
                   "caused_by, else the solid arrows into its box); only causes wake their owner. When the arrows can't tell which red causes "
                   "which, set caused_by with tracker_threshold_set (key caused_by, value = list of upstream check ids, [] = always a cause, "
                   "null = back to the arrows); key cause = a plain title for the Causes strip."}


def tracker_box_set(a, _c=None):
    c = _c if _c is not None else load()
    if _c is None:
        _guard(c, a)
    cfg = config()
    nodes = c.setdefault("nodes", [])
    nid = a.get("id")
    node = next((n for n in nodes if n["id"] == nid), None) if nid else None
    if node is None:
        if len(nodes) >= MAX["nodes"]:
            raise ValueError("canvas is full (120 boxes)")
        nid = _id(nid, "id") if nid else _new_id(c, "B", "nodes")
        if not a.get("label"):
            raise ValueError("label is required for a new box")
        node = {"id": nid, "label": "", "x": 40, "y": 40, "w": 218, "checks": []}
        nodes.append(node)
        what = f"added box {nid}"
    else:
        what = f"changed box {nid}"
    for k, n in (("label", 80), ("note", 160), ("lane", 24)):
        v = _text(a, k, n)
        if v is not None:
            node[k] = v
    if a.get("size") is not None:
        if a["size"] not in ("big", "normal"):
            raise ValueError("size must be big or normal")
        node["size"] = a["size"]
    for k, lo, hi in (("x", 0, 6000), ("y", 0, 6000), ("w", 90, 1400)):
        v = _num(a, k, lo, hi)
        if v is not None:
            node[k] = v
    if "checks" in a and a["checks"] is not None:
        ch = a["checks"] if isinstance(a["checks"], list) else [a["checks"]]
        bad = [x for x in ch if x not in all_checks(cfg)]
        if bad:
            raise ValueError(f"unknown check(s) {bad}; tracker_read lists the checks")
        node["checks"] = list(dict.fromkeys(ch))[:8]
    return _fin(_c, c, a, "tracker_box_set", f"{what}: {node['label']}")


def tracker_box_remove(a, _c=None):
    c = _c if _c is not None else load()
    if _c is None:
        _guard(c, a)
    nid = _id(a.get("id"), "id")
    before = len(c.get("nodes", []))
    c["nodes"] = [n for n in c.get("nodes", []) if n["id"] != nid]
    if len(c["nodes"]) == before:
        raise ValueError(f"no box {nid}")
    c["edges"] = [e for e in c.get("edges", []) if nid not in (e["from"], e["to"])]
    return _fin(_c, c, a, "tracker_box_remove", f"removed box {nid} and its arrows")


def tracker_arrow_set(a, _c=None):
    c = _c if _c is not None else load()
    if _c is None:
        _guard(c, a)
    f, t = _id(a.get("from"), "from"), _id(a.get("to"), "to")
    ids = {n["id"] for n in c.get("nodes", [])}
    if f not in ids or t not in ids or f == t:
        raise ValueError("from and to must be two different existing boxes")
    st = a.get("style") or "solid"
    if st not in STYLES:
        raise ValueError(f"style must be one of {STYLES}")
    edges = c.setdefault("edges", [])
    e = next((x for x in edges if x["from"] == f and x["to"] == t), None)
    if e is None:
        if len(edges) >= MAX["edges"]:
            raise ValueError("too many arrows")
        e = {"from": f, "to": t}
        edges.append(e)
    e["style"] = st
    lab = _text(a, "label", 60)
    if lab is not None:
        e["label"] = lab
    if "via" in a:
        e["via"] = [_point(p) for p in (a.get("via") or [])][:8]
        if not e["via"]:
            e.pop("via")
    return _fin(_c, c, a, "tracker_arrow_set", f"arrow {f} -> {t} ({st})")


def tracker_arrow_remove(a, _c=None):
    c = _c if _c is not None else load()
    if _c is None:
        _guard(c, a)
    f, t = str(a.get("from")), str(a.get("to"))
    before = len(c.get("edges", []))
    c["edges"] = [e for e in c.get("edges", []) if not (e["from"] == f and e["to"] == t)]
    if len(c["edges"]) == before:
        raise ValueError(f"no arrow {f} -> {t}")
    return _fin(_c, c, a, "tracker_arrow_remove", f"removed arrow {f} -> {t}")


def tracker_lane_set(a, _c=None):
    c = _c if _c is not None else load()
    if _c is None:
        _guard(c, a)
    lanes = c.setdefault("lanes", [])
    lid = a.get("id")
    lane = next((x for x in lanes if x["id"] == lid), None) if lid else None
    if lane is None:
        if len(lanes) >= MAX["lanes"]:
            raise ValueError("too many lanes")
        lid = _id(lid, "id") if lid else _new_id(c, "lane", "lanes")
        lane = {"id": lid, "label": "", "x": 20, "y": 20, "w": 240, "h": 300}
        lanes.append(lane)
        what = f"added lane {lid}"
    else:
        what = f"changed lane {lid}"
    v = _text(a, "label", 60)
    if v is not None:
        lane["label"] = v
    for k, lo, hi in (("x", 0, 6000), ("y", 0, 6000), ("w", 60, 6000), ("h", 40, 6000)):
        v = _num(a, k, lo, hi)
        if v is not None:
            lane[k] = v
    return _fin(_c, c, a, "tracker_lane_set", f"{what}: {lane['label']}")


def tracker_lane_remove(a, _c=None):
    c = _c if _c is not None else load()
    if _c is None:
        _guard(c, a)
    lid = str(a.get("id"))
    before = len(c.get("lanes", []))
    c["lanes"] = [x for x in c.get("lanes", []) if x["id"] != lid]
    if len(c["lanes"]) == before:
        raise ValueError(f"no lane {lid}")
    return _fin(_c, c, a, "tracker_lane_remove", f"removed lane {lid} (its boxes stay)")


def tracker_canvas_set(a, _c=None):
    """Canvas size, or clear everything (confirm='clear') to start from a blank canvas."""
    c = _c if _c is not None else load()
    if _c is None:
        _guard(c, a)
    done = []
    if a.get("clear"):
        if a.get("confirm") != "clear":
            raise ValueError("to clear the canvas pass confirm: \"clear\"")
        c["lanes"], c["nodes"], c["edges"] = [], [], []
        done.append("cleared the canvas (old version kept for tracker_restore)")
    w, h = _num(a, "w", 300, 6000), _num(a, "h", 200, 6000)
    if w or h:
        c["size"] = {"w": w or c["size"]["w"], "h": h or c["size"]["h"]}
        done.append(f"size {c['size']['w']}x{c['size']['h']}")
    if not done:
        raise ValueError("nothing to change: pass clear+confirm, or w/h")
    return _fin(_c, c, a, "tracker_canvas_set", "; ".join(done))


def tracker_history(a=None):
    out = []
    for p in sorted(HISTDIR.glob("*.json"))[-30:]:
        stamp, rev = p.stem.split("-", 1)
        try:
            o = json.loads(p.read_text(encoding="utf-8"))
            last = (o.get("log") or [{}])[-1]
        except ValueError:
            continue
        out.append({"version": p.stem, "saved": stamp, "revision": rev, "boxes": len(o.get("nodes", [])),
                    "last_change": last.get("summary")})
    return {"versions": out[::-1], "current": load()["revision"]}


def tracker_restore(a):
    c = load()
    _guard(c, a)
    v = str(a.get("version") or "")
    p = HISTDIR / f"{v}.json"
    if not re.fullmatch(r"\d{8}T\d{6}-[0-9a-f]{12}", v) or not p.exists():
        raise ValueError("unknown version; tracker_history lists them")
    old = json.loads(p.read_text(encoding="utf-8"))
    for k in ("size", "lanes", "nodes", "edges"):
        c[k] = old.get(k)
    return _save(c, a, "tracker_restore", f"restored version {v}")


THRESH_TEXT = ("label", "owner", "measure", "runbook")


def _owner_guard(key: str) -> None:
    """org-1203: owners live in state/business_map.json only (the one owner list)."""
    if key == "owner":
        raise ValueError("owners live in state/business_map.json (org-1203: one owner list); change the owner there, not on a check")


def tracker_threshold_set(a):
    """Change one threshold (or the label / owner / measure / runbook) of a check in the ONE config file."""
    c = load()
    _guard(c, a)
    cfg = config()
    chk, key = str(a.get("check") or ""), str(a.get("key") or "")
    _owner_guard(key)
    if key in ("caused_by", "cause"):          # causes over symptoms (Vincent, Nov 6); built-in and custom checks
        allc = all_checks(cfg)
        if chk not in allc:
            raise ValueError(f"unknown check {chk}")
        b = cfg["boxes"][chk] if chk in cfg["boxes"] else cfg["custom_checks"][chk]
        old, val = b.get(key), a.get("value")
        if key == "cause":
            val = str(val or "").strip()[:80] or None
        elif val is not None:
            if not isinstance(val, list) or len(val) > 12 or any(not isinstance(x, str) or x not in allc or x == chk for x in val):
                raise ValueError("caused_by must be a list (max 12) of other check ids from tracker_read, [] = always a cause, "
                                 "or null = use the arrows")
            val = list(dict.fromkeys(val))
        if val is None:
            b.pop(key, None)
        else:
            b[key] = val
        bk = CONFIG.with_name(f"system_tracker_config.json.bak-{time.strftime('%Y%m%dT%H%M%S')}")
        bk.write_text(CONFIG.read_text(encoding="utf-8"), encoding="utf-8")
        _atomic(CONFIG, cfg)
        return _save(c, a, "tracker_threshold_set", f"{chk}.{key}: {old} -> {val} (takes effect at the next 5-min check)")
    if chk not in cfg["boxes"]:
        raise ValueError(f"unknown check {chk}")
    b = cfg["boxes"][chk]
    if key not in b:
        raise ValueError(f"check {chk} has no setting {key}; it has: {', '.join(sorted(b))}")
    old, val = b[key], a.get("value")
    if key in THRESH_TEXT:
        val = str(val or "").strip()[:300]
    elif isinstance(old, bool):
        val = bool(val)
    elif isinstance(old, (int, float)):
        try:
            val = float(val)
        except (TypeError, ValueError):
            raise ValueError(f"{key} must be a number")
        val = int(val) if float(val).is_integer() and isinstance(old, int) else val
    else:
        raise ValueError(f"{key} cannot be changed here")
    b[key] = val
    bk = CONFIG.with_name(f"system_tracker_config.json.bak-{time.strftime('%Y%m%dT%H%M%S')}")
    bk.write_text(CONFIG.read_text(encoding="utf-8"), encoding="utf-8")
    _atomic(CONFIG, cfg)
    return _save(c, a, "tracker_threshold_set", f"{chk}.{key}: {old} -> {val} (takes effect at the next 5-min check)")


KINDS = {
    "service_up": "params.unit = a systemd service, e.g. reels-dash.service. Red when it is not running.",
    "timer_ran": "params.unit = a systemd timer. Minutes since it last ran; set red_above / yellow_above in minutes.",
    "file_fresh": "params.file = a hole.fm state file name, e.g. reel_posts.json. Hours since it last changed; red_above / yellow_above in hours.",
    "json_number": "params.file + params.path (dots, list index ok, e.g. counts.ceo) = a number; red_above / red_below / yellow_above / "
                   "yellow_below. params.what = plain words for the box face; params.is_queue=true lets it count as waiting work.",
    "json_count": "params.file + params.path = a list or object; its length is the number. Same limits as json_number.",
    "json_age": "params.file + params.path = a time; hours since then; red_above / yellow_above in hours.",
    "pc_online": "params.pc_id = vps-worker | owner-pc | elle-pc. Minutes since last seen; red_above / yellow_above in minutes.",
    "ladder_step": "params.step = a step of hole.fm's own 12-step journey (1, 2, 3, 3.5, 4 ... 12). Shows how many accounts reached it "
                   "and its pass rule; red when it is the current step, has a gap and nothing is moving; grey until reached.",
    "account_stage": "params.handle = an account handle exactly as hole.fm lists it (e.g. @scarlett.isz.rose or IG18 scarlett_1_rosie). "
                     "Shows its stage, cluster, Reels posted and next step; red_above = hours with no post while its test needs Reels (default 48).",
}
LIMITS = ("red_above", "red_below", "yellow_above", "yellow_below")


def tracker_check_define(a, _c=None):
    """Add or change a custom check (no code): a kind from KINDS, params, limits, label, owner, runbook."""
    c = _c if _c is not None else load()
    if _c is None:
        _guard(c, a)
    cfg = config()
    cid = _id(a.get("check_id"), "check_id")
    if cid in cfg["boxes"]:
        raise ValueError(f"{cid} is a built-in check; change its limits with tracker_threshold_set")
    kind = a.get("kind")
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {sorted(KINDS)}")
    params = a.get("params") or {}
    if not isinstance(params, dict) or len(json.dumps(params)) > 600:
        raise ValueError("params must be a small object")
    if kind in ("service_up", "timer_ran") and not re.match(r"^[A-Za-z0-9@._-]{1,80}\.(service|timer|socket)$", str(params.get("unit", ""))):
        raise ValueError("params.unit must be a systemd unit name like name.service or name.timer")
    if kind in ("file_fresh", "json_number", "json_count", "json_age") and not re.match(r"^[A-Za-z0-9._-]{1,80}\.(json|jsonl|log|txt)$", str(params.get("file", ""))):
        raise ValueError("params.file must be a file name in hole.fm state/ (no folders)")
    if kind in ("json_number", "json_count", "json_age") and not params.get("path"):
        raise ValueError("params.path is required for json checks")
    if kind == "ladder_step" and str(params.get("step")) not in ("1", "2", "3", "3.5", "4", "5", "6", "7", "8", "9", "10", "11", "12"):
        raise ValueError("params.step must be one of 1, 2, 3, 3.5, 4 ... 12")
    if kind == "account_stage" and not (0 < len(str(params.get("handle") or "")) <= 80):
        raise ValueError("params.handle is required (the account handle as hole.fm lists it)")
    spec = {"kind": kind, "params": params, "label": str(a.get("label") or cid)[:60], "owner": str(a.get("owner") or "Coder")[:30],
            "measure": str(a.get("measure") or KINDS[kind].split(".")[0])[:200], "runbook": str(a.get("runbook") or "")[:300]}
    for k in LIMITS:
        if a.get(k) is not None:
            spec[k] = float(a[k])
    cfg.setdefault("custom_checks", {})[cid] = spec
    bk = CONFIG.with_name(f"system_tracker_config.json.bak-{time.strftime('%Y%m%dT%H%M%S')}")
    bk.write_text(CONFIG.read_text(encoding="utf-8"), encoding="utf-8")
    _atomic(CONFIG, cfg)
    return _fin(_c, c, a, "tracker_check_define", f"check {cid} ({kind}) saved; it is measured at the next 5-min run. Put it on a box with tracker_box_set checks.")


def tracker_check_remove(a):
    c = load()
    _guard(c, a)
    cfg = config()
    cid = str(a.get("check_id") or "")
    if cid not in (cfg.get("custom_checks") or {}):
        raise ValueError(f"no custom check {cid} (built-in checks cannot be removed; take them off the box instead)")
    cfg["custom_checks"].pop(cid)
    _atomic(CONFIG, cfg)
    for n in c.get("nodes", []):
        if cid in (n.get("checks") or []):
            n["checks"] = [x for x in n["checks"] if x != cid]
    return _save(c, a, "tracker_check_remove", f"removed custom check {cid}")


BATCHABLE = ('tracker_box_set', 'tracker_box_remove', 'tracker_arrow_set', 'tracker_arrow_remove', 'tracker_lane_set', 'tracker_lane_remove', 'tracker_canvas_set', 'tracker_check_define')


def _fin(_c, c, a, tool, summary):
    """inside tracker_batch (_c given) an edit only changes the in-memory chart; alone it saves."""
    return _save(c, a, tool, summary) if _c is None else summary


def tracker_batch(a):
    """Many chart edits as ONE change: one history version, one undo (tracker_restore). ops = [{"tool": "tracker_box_set", ...its
    arguments}, ...]. All or nothing for the chart: if one edit is wrong, nothing on the chart is saved (a check defined by an
    earlier op stays defined, unused). Same guard as every write: Vincent's words, reason, new request_id, revision."""
    c = load()
    _guard(c, a)
    ops = a.get("ops")
    if not isinstance(ops, list) or not 1 <= len(ops) <= 600:
        raise ValueError("ops must be a list of 1-600 edits")
    done = []
    for i, op in enumerate(ops):
        if not isinstance(op, dict) or op.get("tool") not in BATCHABLE:
            raise ValueError(f"op {i}: tool must be one of {', '.join(BATCHABLE)}")
        try:
            done.append(globals()[op["tool"]]({k: v for k, v in op.items() if k != "tool"}, _c=c))
        except (ValueError, KeyError, TypeError) as e:
            raise ValueError(f"op {i} ({op['tool']}): {e}. Nothing on the chart was saved.")
    return _save(c, a, "tracker_batch", f"{len(done)} edits in one change: " + "; ".join(done[:5]) + (" ..." if len(done) > 5 else ""))


TOOLS = {"tracker_batch": tracker_batch, "tracker_check_define": tracker_check_define, "tracker_check_remove": tracker_check_remove, "tracker_box_set": tracker_box_set, "tracker_box_remove": tracker_box_remove, "tracker_arrow_set": tracker_arrow_set,
         "tracker_arrow_remove": tracker_arrow_remove, "tracker_lane_set": tracker_lane_set, "tracker_lane_remove": tracker_lane_remove,
         "tracker_canvas_set": tracker_canvas_set, "tracker_restore": tracker_restore, "tracker_threshold_set": tracker_threshold_set}


# ---------- derive what the page shows ----------
def derive(boxes, c=None):
    """Nodes with live colors, counts over the checks on the canvas, and the bottleneck, from the current canvas."""
    c = c or load()
    cfg_boxes = {}
    try:
        cfg_boxes = all_checks()
    except (OSError, ValueError):
        pass
    nodes = []
    shown = set()
    for n in c.get("nodes", []):
        bs = [boxes[b] for b in n.get("checks") or [] if b in boxes]
        shown.update(b["id"] for b in bs)
        st = max((b["status"] for b in bs), key=lambda s: RANK.get(s, 0), default="grey")
        owners = list(dict.fromkeys(x.strip() for b in bs for x in str(b.get("owner") or "").split(",") if x.strip()))
        worst = max(bs, key=lambda b: RANK.get(b["status"], 0), default=None)
        nodes.append({**n, "status": st, "owner": ", ".join(owners),
                      "face": worst["face"] if worst else (n.get("note") or "no check on this box yet")})
    counts = {k: sum(1 for b in shown if boxes[b]["status"] == k) for k in RANK}
    node_of = {}
    for n in c.get("nodes", []):
        for b in n.get("checks") or []:
            node_of.setdefault(b, n["id"])
    return {"canvas": public(c), "nodes": nodes, "counts": counts, "bottleneck": _bottleneck(boxes, shown, node_of, c, cfg_boxes),
            "off_canvas": sorted(set(boxes) - shown), "known_checks": sorted(cfg_boxes)}


def _bottleneck(boxes, shown, node_of, c, cfg_boxes=None):
    reds = [boxes[b] for b in shown if boxes[b]["status"] == "red" and not ((cfg_boxes or {}).get(b) or {}).get("not_bottleneck")]
    if not reds:
        return None

    def score(b):
        q, a = b.get("queue") or 0, b.get("oldest_h") or 0
        return (1 if q else 0, q * max(a, 1), a)
    b = max(reds, key=score)
    start = node_of.get(b["id"])
    label = {n["id"]: n.get("label") for n in c.get("nodes", [])}
    flow = [e for e in c.get("edges", []) if e.get("style", "solid") in ("solid", "loop")]
    path, seen, cur = [], {start}, start
    for _ in range(5):
        nxt = next((e["to"] for e in flow if e["from"] == cur and e["to"] not in seen), None)
        if not nxt:
            break
        path.append([cur, nxt])
        seen.add(nxt)
        cur = nxt
    return {"box": b["id"], "node": start, "label": b["label"], "face": b["face"], "owner": b.get("owner"), "since": b.get("since"),
            "since_ict": b.get("since_ict"), "queue": b.get("queue"), "oldest_h": b.get("oldest_h"),
            "blocks": [label.get(t, t) for _, t in path], "path": path}
