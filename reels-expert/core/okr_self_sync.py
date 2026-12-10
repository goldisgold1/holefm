"""Monthly OKRs <-> War Map month objectives in Vincent's Self: ONE set of goals (PC Claude 2026-11-07, Vincent: "Ok merge").

hole.fm's monthly OKRs (state/goals.json "okrs", the Goals page; written only through goals.set_okrs, goals.py is pinned and not
changed) and the War Map's month objectives (Vincent's Self, core/self_link.py) are kept as one set:
  objective  <-> a Self output goal for that calendar month (holefmOkr {month, objective}); title both ways
  key result <-> a Self input goal under it (goalId = the objective's goal; holefmOkr {..., kr, metric, account}); its title is
                 "<metric label>: <target>" and the target moves both ways (edit the number in Self or on the Goals page)
New objectives made on the Goals page appear in Self; a War Map goal ticked "Monthly goal (OKR)" in hole.fm becomes an objective.
An objective removed on the Goals page is archived in Self; a goal archived in Self is not brought back (its OKR stays: bots track
it). When both sides changed since the last sync, Self wins for the title and the targets (Vincent sets month goals there).
Months synced: this month and later. Link state: state/okr_self_links.json. Timer: reels-okr-self-sync.timer (every minute);
the War Map also runs it right after an edit. UNPINNED. CLI: python3 core/okr_self_sync.py sync [--dry] | show
"""
from __future__ import annotations

import argparse
import calendar
import fcntl
import hashlib
import json
import os
import re
import sys
import tempfile
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = Path(os.environ.get("OKR_SYNC_STATE_DIR") or (ROOT / "state"))
LINKS = STATE / "okr_self_links.json"
LOCK = STATE / ".okr_self_sync.lock"
ICT = ZoneInfo("Asia/Bangkok")
EDITOR = "Vincent"
NS = uuid.UUID("6f1c3a52-7d1e-4f4e-9a55-0d2b1e0c7a11")   # same namespace as war_map_v2 (deterministic Self ids)
TAIL = re.compile(r":\s*\$?\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*([kKmM])?\s*$")


def _iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(p: Path, obj) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=p.name + ".", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def _sig(obj) -> str:
    return hashlib.sha1(json.dumps(obj, sort_keys=True).encode()).hexdigest()[:16]


def _month_dates(m: str) -> tuple[str, str]:
    y, mo = int(m[:4]), int(m[5:7])
    return f"{m}-01", f"{m}-{calendar.monthrange(y, mo)[1]:02d}"


def _fmt(metric: str, v: float) -> str:
    s = f"{v:,.0f}" if float(v).is_integer() else f"{v:,.2f}"
    return ("$" + s) if metric == "net" else s


def kr_title(G, kr: dict) -> str:
    label = (G.METRICS.get(kr["metric"]) or (kr["metric"],))[0]
    acct = f" ({kr['account']})" if kr.get("account") else ""
    return f"{label}{acct}: {_fmt(kr['metric'], float(kr.get('target') or 0))}"


def parse_target(title: str) -> float | None:
    m = TAIL.search(str(title or ""))
    if not m:
        return None
    v = float(m.group(1).replace(",", ""))
    return v * {"k": 1e3, "m": 1e6}.get((m.group(2) or "").lower(), 1)


def _goal_rec(G, month: str, o: dict, base: dict | None, gid: str) -> dict:
    start, end = _month_dates(month)
    krs = o.get("krs") or []
    crit = "Every key result hit: " + "; ".join(kr_title(G, k) for k in krs) if krs else f"Done when: {o['title']}"
    r = dict(base or {})
    r.update(id=gid, title=o["title"], status=r.get("status") if r.get("status") in ("Active", "Done", "Paused", "Doing", "Scheduled") else "Active",
             companyScope=r.get("companyScope") or "company", startDate=start, deadline=end, endDate=end, planningPeriodKind="custom",
             planningPeriodCustomized=False, target=max(1, len(krs)), completionCriteria=crit[:300], holefmArea="business",
             holefmSource="Monthly OKR (Goals page)", holefmOkr={"month": month, "objective": o["id"], "macro": o.get("macro")})
    r.setdefault("notes", "Monthly goal = this month's OKR objective. Key results are the numbers hole.fm tracks; change a target "
                          "here (the number after the colon) or on the Goals page.")
    return r


def _input_rec(G, month: str, o: dict, kr: dict, base: dict | None, iid: str, gid: str) -> dict:
    start, end = _month_dates(month)
    r = dict(base or {})
    r.update(id=iid, title=kr_title(G, kr), status=r.get("status") if r.get("status") in ("Active", "Done", "Paused", "Doing", "Scheduled") else "Active",
             companyScope=r.get("companyScope") or "company", startDate=start, deadline=end, endDate=end, planningPeriodKind="custom",
             planningPeriodCustomized=False, goalId=[gid], holefmArea="business", holefmSource="OKR key result",
             holefmOkr={"month": month, "objective": o["id"], "kr": kr["id"], "metric": kr["metric"], "account": kr.get("account"),
                        "target": kr.get("target")})
    r.setdefault("progressMode", "sum_completion")
    return r


class Ctx:
    """What one sync pass needs (swappable in tests)."""

    def __init__(self):
        import goals as G
        import self_link as SL
        import war_map_v2 as W
        self.G, self.SL, self.W = G, SL, W

    def okrs(self) -> dict:
        return self.G._load().get("okrs") or {}

    def set_okrs(self, month: str, objectives: list) -> None:
        self.G.set_okrs(month, objectives)

    def self_recs(self) -> tuple[dict, dict, set]:
        snap = self.W.self_snapshot()
        goals = {r["id"]: r for r in snap["recs"].get("db_goals") or []}
        inputs = {r["id"]: r for r in snap["recs"].get("db_input_goals") or []}
        con = self.SL.connect(EDITOR)
        try:
            archived = {i for (i, a) in con.execute("select json_extract(data_json,'$.id'), json_extract(data_json,'$.archived') from workspace_records "
                                                   "where json_extract(data_json,'$.databaseId') in ('db_goals','db_input_goals')") if a}
        finally:
            con.close()
        return goals, inputs, archived

    def save(self, dbid: str, rec: dict) -> None:
        self.SL.rpc(EDITOR, "workspace:save-record", dbid, {k: v for k, v in rec.items() if k not in ("recordId", "databaseId", "workspaceId", "values", "createdAt", "updatedAt", "archived")})

    def archive(self, dbid: str, rid: str) -> None:
        self.SL.rpc(EDITOR, "workspace:archive-record", dbid, rid)

    def today(self) -> date:
        return datetime.now(ICT).date()


def _self_side(G, link: dict, goals: dict, inputs: dict) -> dict | None:
    g = goals.get(link.get("gid"))
    if not g:
        return None
    targets = {}
    for kid, iid in (link.get("krs") or {}).items():
        i = inputs.get(iid)
        if i:
            t = parse_target(i.get("title"))
            targets[kid] = t if t is not None else (i.get("holefmOkr") or {}).get("target")
    return {"title": str(g.get("title") or "").strip(), "targets": targets}


def sync(ctx: Ctx | None = None, dry: bool = False) -> dict:
    ctx = ctx or Ctx()
    G = ctx.G
    with open(LOCK, "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        links = _load(LINKS, {}) or {}
        okrs = ctx.okrs()
        goals, inputs, archived = ctx.self_recs()
        this_month = ctx.today().strftime("%Y-%m")
        acts: list[str] = []
        months = sorted(m for m in set(okrs) | {r.get("holefmOkr", {}).get("month") for r in goals.values() if isinstance(r.get("holefmOkr"), dict)}
                        if m and re.match(r"^\d{4}-\d{2}$", str(m)) and m >= this_month)
        for month in months:
            objs = [dict(o) for o in ((okrs.get(month) or {}).get("objectives") or [])]
            ml = links.setdefault(month, {})
            okr_dirty = False
            # 1) a War Map goal ticked "Monthly goal (OKR)" in hole.fm: becomes a new objective
            for gid, g in goals.items():
                h = g.get("holefmOkr") if isinstance(g.get("holefmOkr"), dict) else None
                if not h or h.get("month") != month or h.get("objective"):
                    continue
                if len(objs) >= 6:
                    acts.append(f"{month}: '{g.get('title')}' not added (6 objectives is the Goals page limit)")
                    continue
                oid = uuid.uuid4().hex[:8]
                objs.append({"id": oid, "title": str(g.get("title") or "").strip()[:200], "macro": None, "krs": []})
                ml[oid] = {"gid": gid, "krs": {}}
                okr_dirty = True
                acts.append(f"{month}: new objective from the War Map: {g.get('title')}")
                if not dry:
                    ctx.save("db_goals", {**g, "holefmOkr": {"month": month, "objective": oid, "macro": None}})
            # 2) each objective vs its Self goal
            for o in objs:
                link = ml.get(o["id"])
                hole = {"title": o["title"], "krs": [[k["id"], k["metric"], k.get("target"), k.get("account")] for k in o.get("krs") or []]}
                if not link:
                    gid = str(uuid.uuid5(NS, f"okr:{month}:{o['id']}"))
                    link = ml[o["id"]] = {"gid": gid, "krs": {}}
                    if gid in archived:
                        link["self_archived"] = True
                        continue
                    acts.append(f"{month}: objective -> Self: {o['title']}")
                    if not dry:
                        ctx.save("db_goals", _goal_rec(G, month, o, goals.get(gid), gid))
                        for k in o.get("krs") or []:
                            iid = str(uuid.uuid5(NS, f"okr-kr:{month}:{k['id']}"))
                            link["krs"][k["id"]] = iid
                            ctx.save("db_input_goals", _input_rec(G, month, o, k, inputs.get(iid), iid, gid))
                    link.update(hole_sig=_sig(hole), last={"title": o["title"], "targets": {k["id"]: k.get("target") for k in o.get("krs") or []}})
                    continue
                if link.get("self_archived") or link["gid"] in archived and link["gid"] not in goals:
                    link["self_archived"] = True
                    continue
                side = _self_side(G, link, goals, inputs)
                if side is None:
                    continue
                last = link.get("last") or {"title": None, "targets": {}}
                hole_changed = _sig(hole) != link.get("hole_sig")
                self_changed = False
                # Vincent changed the title or a target in Self (or in hole.fm's War Map) since the last sync: into the OKR.
                # Only what changed on the Self side moves, so a target changed on the Goals page at the same time survives.
                if side["title"] and side["title"] != last.get("title") and side["title"] != o["title"]:
                    acts.append(f"{month}: title from Self: '{o['title']}' -> '{side['title']}'")
                    o["title"] = side["title"][:200]
                    okr_dirty = self_changed = True
                for k in o.get("krs") or []:
                    t = side["targets"].get(k["id"])
                    lt = (last.get("targets") or {}).get(k["id"])
                    if t is not None and t >= 0 and (lt is None or float(t) != float(lt)) and float(t) != float(k.get("target") or 0):
                        acts.append(f"{month}: {k['metric']} target from Self: {k.get('target')} -> {t}")
                        k["target"] = float(t)
                        okr_dirty = self_changed = True
                if hole_changed or self_changed:   # bring Self in line with the (merged) objective: title, KRs added / removed
                    g = goals.get(link["gid"])
                    if not dry:
                        ctx.save("db_goals", _goal_rec(G, month, o, g, link["gid"]))
                    keep = set()
                    for k in o.get("krs") or []:
                        iid = link["krs"].get(k["id"]) or str(uuid.uuid5(NS, f"okr-kr:{month}:{k['id']}"))
                        keep.add(k["id"])
                        if iid in archived and iid not in inputs:
                            continue
                        rec = _input_rec(G, month, o, k, inputs.get(iid), iid, link["gid"])
                        old = inputs.get(iid)
                        if not old or old.get("title") != rec["title"] or (old.get("holefmOkr") or {}).get("target") != k.get("target"):
                            acts.append(f"{month}: key result -> Self: {rec['title']}")
                            if not dry:
                                ctx.save("db_input_goals", rec)
                        link["krs"][k["id"]] = iid
                    for kid in [x for x in link["krs"] if x not in keep]:
                        acts.append(f"{month}: key result removed on the Goals page -> archived in Self")
                        if not dry and link["krs"][kid] in inputs:
                            ctx.archive("db_input_goals", link["krs"][kid])
                        link["krs"].pop(kid)
                hole = {"title": o["title"], "krs": [[k["id"], k["metric"], k.get("target"), k.get("account")] for k in o.get("krs") or []]}
                link.update(hole_sig=_sig(hole), last={"title": o["title"], "targets": {k["id"]: k.get("target") for k in o.get("krs") or []}})
            # 3) objectives removed on the Goals page: archive their Self goal + inputs
            for oid in [x for x in ml if x not in {o["id"] for o in objs}]:
                link = ml.pop(oid)
                if link.get("gid") in goals:
                    acts.append(f"{month}: objective removed on the Goals page -> archived in Self")
                    if not dry:
                        ctx.archive("db_goals", link["gid"])
                        for iid in (link.get("krs") or {}).values():
                            if iid in inputs:
                                ctx.archive("db_input_goals", iid)
            if okr_dirty and not dry:
                ctx.set_okrs(month, objs)
        # 4) lights3-1202 (A60; release round 3 finding 1): a goal hole.fm made that carries money and is still Company-wide (synced
        #    to every member as an org event) is saved once more; core/self_link.rpc sends it owner-only. Archived ones are left alone.
        import self_link as _SLM
        for dbid, recs in (("db_goals", goals), ("db_input_goals", inputs)):
            for rid, r in recs.items():
                if (isinstance(r, dict) and r.get("companyScope") == "company" and not r.get("archived") and rid not in archived
                        and (r.get("holefmSource") or r.get("holefmOkr") or r.get("holefmArea")) and _SLM.carries_money(r)):
                    acts.append(f"owner only (carries money): {str(r.get('title'))[:80]}")
                    if not dry:
                        ctx.save(dbid, r)
        if not dry:
            links["_meta"] = {"synced_at": _iso(), "last": acts[-20:]}
            _save(LINKS, links)
    return {"ok": True, "dry": dry, "changes": acts}


def links_by_goal() -> dict:
    """{self goal id: {month, objective}} for the War Map's OKR badges."""
    out = {}
    for month, ml in (_load(LINKS, {}) or {}).items():
        if month.startswith("_"):
            continue
        for oid, link in ml.items():
            if link.get("gid"):
                out[link["gid"]] = {"month": month, "objective": oid}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["sync", "show"])
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    if a.cmd == "sync":
        print(json.dumps(sync(dry=a.dry), indent=1, ensure_ascii=False))
    else:
        print(json.dumps(_load(LINKS, {}), indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
