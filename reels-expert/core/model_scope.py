"""[models-1111 part 6] One model at a time on every per-model page.

The dashboard's model switch adds ?model=<id> to its API calls. This module is the ONE place that decides what a page shows
for that model: it drops, from any answer, the rows that belong to another model. It never changes numbers inside a row and
never recomputes a total (a page total on a per-model view is the page's own business; the switch says so).

Whose row is it?
  - a row with its own model / model_id: that model
  - Sourcing pages (/api/sourcing/): by creator. A creator belongs to the model that was selected when it was added
    (state/model_tags.json, written here after a successful add); creators from before the second model = the first model
  - everywhere else: by its account (profile_id / account_id / account / handle) or its Test (test_id / campaign_id / camp_ id)
  - a row that names none of these is shared and stays.

Unified pages (CEO, COO, goals, inbox, planner, money, models ...) are never filtered: they show every model.
One model on the server, or no model chosen ("All models"): the answer is returned untouched.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("MODELS_STATE_DIR") or ROOT / "state")
TAGS = STATE / "model_tags.json"
UNIFIED = ("/api/conquer", "/api/goals", "/api/inbox", "/api/decisions", "/api/day", "/api/money", "/api/models", "/api/auth", "/api/health",
           "/api/calendar", "/api/warmap", "/api/how", "/api/wake", "/api/team", "/api/settings", "/api/setup", "/api/ops", "/api/week", "/api/myweek",
           "/api/roadmap", "/api/system-map", "/api/autoloop", "/api/codex", "/api/media-cleanup", "/api/producer-picks", "/api/dash")
# p31: read-only lists inside a unified page that have their own model picker (Daily Planner: the Tests section)
INSIDE = ("/api/day/v1/tests",)
ACCOUNT_KEYS = ("profile_id", "account_id", "account", "account_handle", "handle", "profile")
TEST_KEYS = ("test_id", "campaign_id", "marketing_test")
CREATOR_KEYS = ("handle", "creator", "username")


def _norm(v) -> str:
    return re.sub(r"\s+", " ", str(v or "").strip().lower().lstrip("@"))


def tags() -> dict:
    try:
        d = json.loads(TAGS.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def tag(kind: str, keys: list, model_id: str, who: str | None = None) -> int:
    d = tags()
    box = d.setdefault(kind, {})
    for k in keys:
        box[_norm(k)] = model_id
    d.setdefault("log", []).append({"kind": kind, "keys": [_norm(k) for k in keys][:40], "model": model_id, "by": who})
    d["log"] = d["log"][-200:]
    STATE.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".model_tags-", suffix=".tmp", dir=STATE)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1)
    os.chmod(name, 0o644)
    os.replace(name, TAGS)
    return len(keys)


def model_from(path: str) -> tuple[str, str | None]:
    u = urlsplit(path or "")
    return u.path, (parse_qs(u.query).get("model") or [None])[0]


class _Who:
    def __init__(self, M, d, sourcing: bool):
        self.M, self.d, self.sourcing = M, d, sourcing
        self.first = M.default(d)
        self.tests = {}
        self.acc = {}
        for a in M.accounts(d, include_archived=True):
            if a.get("model"):
                for k in (a.get("profile_id"), a.get("handle")):
                    if _norm(k):
                        self.acc[_norm(k)] = a["model"]
        self.creators = tags().get("creator") or {}

    def of(self, row: dict) -> str | None:
        for k in ("model_id", "model"):
            if isinstance(row.get(k), str) and row[k] in self.d["models"]:
                return row[k]
        if self.sourcing:
            for k in CREATOR_KEYS:
                if isinstance(row.get(k), str) and row[k].strip():
                    return self.creators.get(_norm(row[k])) or self.first
            return None
        for k in TEST_KEYS + ("id",):
            v = row.get(k)
            if isinstance(v, str) and v.startswith("camp_"):
                if v not in self.tests:
                    self.tests[v] = self.M.of_test(v, self.d)
                if self.tests[v]:
                    return self.tests[v]
        for k in ACCOUNT_KEYS:
            v = row.get(k)
            if isinstance(v, str) and _norm(v) in self.acc:
                return self.acc[_norm(v)]
        return None


TOTAL_BOXES = ("totals", "total", "summary", "sums", "kpis", "stats", "counts")


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _resum(o: dict, out: dict, k: str, rows: list, kept: list, log) -> None:
    """A number on the page that is the SUM or the AVERAGE of a row field is recomputed from the rows that stay.
    It is matched by value (also when rounded to 0, 1 or 2 places); a small whole number must also carry the field's name,
    so a chance match is not rewritten."""
    fields: dict = {}
    for x in rows:
        if isinstance(x, dict):
            for f, v in x.items():
                if _num(v):
                    fields.setdefault(f, [0.0, 0])
                    fields[f][0] += v; fields[f][1] += 1
    boxes = [("", out)] + [(b + ".", out[b]) for b in TOTAL_BOXES if isinstance(out.get(b), dict)]
    for f, (so, no) in fields.items():
        vals = [x[f] for x in kept if isinstance(x, dict) and _num(x.get(f))]
        sn, nn = sum(vals), len(vals)
        for kind, old, new in (("sum", so, sn), ("average", so / no if no else None, sn / nn if nn else None)):
            if old is None or (kind == "average" and no < 2) or (new is not None and abs(old - new) < 1e-9):
                continue
            plain = float(old).is_integer() and abs(old) < 50
            for bn, box in boxes:
                for ck in list(box):
                    cv = box[ck]
                    if not _num(cv) or (box is out and ck == k):
                        continue
                    named = f.lower() in ck.lower() or (len(ck) >= 3 and ck.lower() in f.lower())
                    if plain and not named:
                        continue
                    nd = next((d for d in (None, 2, 1, 0) if abs(cv - (old if d is None else round(old, d))) < 1e-9), "no")
                    if nd == "no":
                        continue
                    if new is None:
                        box[ck] = None
                    elif type(cv) is int:
                        box[ck] = int(round(new))
                    else:
                        box[ck] = new if nd is None else round(new, nd)
                    if log is not None:
                        log.append(f"{bn}{ck} = {kind} of {k}.{f}")


def _prune(o, who: _Who, mid: str, log=None):
    if isinstance(o, list):
        out = []
        for x in o:
            if isinstance(x, dict):
                m = who.of(x)
                if m and m != mid:
                    continue
            out.append(_prune(x, who, mid, log))
        return out
    if isinstance(o, dict):
        out = {k: _prune(v, who, mid, log) for k, v in o.items()}
        for k, v in o.items():   # sums and averages first (they read the numbers as they were), then the counts
            if isinstance(v, list) and len(out[k]) != len(v):
                _resum(o, out, k, v, [x for x in v if not (isinstance(x, dict) and who.of(x) not in (None, "", mid))], log)
        for k, v in o.items():   # a count that was the length of a filtered list is recounted (sums are not: see model_view.note)
            if isinstance(v, list) and len(out[k]) != len(v):
                for box in (out, out.get("totals"), out.get("counts"), out.get("summary")):
                    if not isinstance(box, dict):
                        continue
                    for ck in (k + "_count", k + "_total", "n_" + k, "count", "total", "n", k) if box is not out else (k + "_count", k + "_total", "n_" + k, "count", "total", "n"):
                        if type(box.get(ck)) is int and box[ck] == len(v):
                            box[ck] = len(out[k])
        return out
    return o


SHARED_NOTE = "same for every model"


def tracker(data: dict, mid: str, M, d) -> dict:
    """The System Tracker for ONE model. Boxes that are about a model show HER number (core/model_board); another model's
    account box is greyed; every other box is the shared machine and is marked so. The chart itself is not changed."""
    import copy
    import model_board as MB
    out = copy.deepcopy(data)
    b = MB.build()
    m = next((x for x in b["models"] if x["id"] == mid), None)
    if m is None:
        return out
    name, n, boxes = m["name"], m["numbers"], out.get("boxes") or {}
    who = _Who(M, d, False)

    def put(bid, face, status, value=None):
        if bid in boxes:
            boxes[bid].update(face=face, status=status, value=value, model=mid, evidence=f"{name} only (core/model_board, {b.get('at')})")

    def money(v):
        return "not read yet" if v is None else f"${v:,.0f}"
    goal = m.get("goal_month_usd")
    if m.get("month_net") is None:
        put("net_plan", f"{name}: NET this month not read yet", "grey")
    elif goal:
        import calendar
        from datetime import datetime, timezone
        t = datetime.now(timezone.utc)
        due = goal * t.day / calendar.monthrange(t.year, t.month)[1]
        pct = 100.0 * m["month_net"] / due if due else None
        put("net_plan", f"{name}: {money(m['month_net'])} this month vs {money(due)} pro-rated of her {money(goal)} goal", "red" if pct is not None and pct < 50 else "yellow" if pct is not None and pct < 90 else "green", pct)
    else:
        put("net_plan", f"{name}: {money(m['month_net'])} this month (no goal set for her)", "grey", m["month_net"])
    put("money_sources", f"{name}: {money(m.get('month_net'))} this month, {money(n.get('net_all_time'))} all time", "grey", m.get("month_net"))
    put("views", f"{name}: " + ("views not read yet" if n.get("views_30d") is None else f"{n['views_30d']:,.0f} views in 30 days on her accounts"), "grey", n.get("views_30d"))
    put("funnel_steps", f"{name}: " + ("link visits not read yet" if n.get("link_visits_30d") is None else f"{n['link_visits_30d']:,.0f} link visits, {n.get('link_taps_30d') or 0:,.0f} taps in 30 days"), "grey", n.get("link_visits_30d"))
    cl = m.get("clusters") or []
    if cl:
        low = min(cl, key=lambda c: c["weeks_left"])
        put("source_supply", f"{name}: lowest is {low['id']} with {low['weeks_left']} weeks of sources (2 needed)", "red" if low["weeks_left"] < 1 else "yellow" if low["weeks_left"] < 2 else "green", low["weeks_left"])
    else:
        put("source_supply", f"{name}: no cluster in test or Production yet", "grey")
    put("clusters_in_play", f"{name}: {len(cl)} cluster(s) in play", "grey" if not cl else "green", len(cl))
    put("tests", f"{name}: {m['tests_open']} open Test(s)", "grey", m["tests_open"])
    a = m["accounts"]
    put("pool", f"{name}: {a['total']} account(s): {a['tester']} tester, {a['money']} money, {a['bonus']} bonus", "red" if not a["total"] else "green", a["total"])
    for bid, box in boxes.items():
        if box.get("model"):
            continue
        if bid.startswith("acc_"):
            owner = next((who.acc[t] for t in (_norm(x) for x in str(box.get("label") or "").split()) if t in who.acc), None)
            if owner and owner != mid:
                box.update(status="grey", face=f"{d['models'][owner].get('name')}: not {name}", value=None, other_model=owner)
            elif owner == mid:
                box["model"] = mid
            continue
        box["shared"] = True
        box["shared_note"] = SHARED_NOTE
    out["model_view"] = {"model": mid, "name": name, "note": f"Boxes about a model show {name} only. All other boxes are the shared machine and are the same for every model."}
    return out


def scope(path: str, data, model_id: str | None):
    """The answer for one model. Untouched when there is one model, no model chosen, an unknown model, or a unified page."""
    if not model_id or not isinstance(data, (dict, list)) or (path not in INSIDE and any(path.startswith(p) for p in UNIFIED)):
        return data
    import models as M
    d = M.load()
    if len(d["models"]) < 2 or model_id not in d["models"]:
        return data
    if path == "/api/system-tracker" and isinstance(data, dict):
        return tracker(data, model_id, M, d)
    log: list = []
    out = _prune(data, _Who(M, d, path.startswith("/api/sourcing/")), model_id, log)
    if path == "/api/day/v1/tests" and isinstance(out, dict):   # tests-counts-1111
        if model_id != M.default(d):   # a row that names no account was written before models existed: it is the first model's
            for k in ("ongoing", "planned", "results", "older", "production"):
                if isinstance(out.get(k), list):
                    out[k] = [r for r in out[k] if not isinstance(r, dict) or r.get("account") or r.get("profile_id")]
        og = [r for r in out.get("ongoing") or [] if isinstance(r, dict)]
        out["counts"] = {**{k: len(out.get(k) or []) for k in ("ongoing", "planned", "results", "older")},
                         **{v: sum(1 for r in og if r.get("verdict") == v) for v in ("working", "not_yet", "failing")}}
    if isinstance(out, dict):
        out["model_view"] = {"model": model_id, "name": d["models"][model_id].get("name"), "recomputed": sorted(set(log))[:60],
                             "note": "Rows of other models are hidden. Counts, totals and averages built from those rows are recomputed from this model's rows."}
    return out


def scope_request(raw_path: str, data):
    path, mid = model_from(raw_path)
    return scope(path, data, mid)


def after_post(raw_path: str, body: dict, result, person) -> None:
    """A creator added on Sourcing while a model is selected belongs to that model."""
    path, mid = model_from(raw_path)
    if not mid or not path.startswith("/api/sourcing/") or not isinstance(result, dict):
        return
    import models as M
    d = M.load()
    if len(d["models"]) < 2 or mid not in d["models"]:
        return
    hs = [h for k in ("added", "restored") for h in (result.get(k) or []) if isinstance(h, str)]
    if hs:
        tag("creator", hs, mid, str(person or ""))
