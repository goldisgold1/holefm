"""Test Reels from the command line (owner 2026-10-14) — what the Codex skill `test-reels-tracking` runs on the VPS:

    python -m core.test_reels find --account <profile id or @handle>
    python -m core.test_reels status --test <test id>
    python -m core.test_reels assign --test <test id> --post <zernio post id>[:<EC id>:<RV id>[:<n>]] [--post ...]
    python -m core.test_reels set --test <test id> --n <reel #> us_pct=31.5 profile_visits=12 ...
    python -m core.test_reels sync [--test <test id>]
    python -m core.test_reels declare --account <profile id> [--day1 YYYY-MM-DD]
    python -m core.test_reels stage-a --account <@handle> --cluster "<vertical>" [--format "<Format>"] [--day1 YYYY-MM-DD]

Same functions as the Tests page (core/reel_schedule.py), so no dashboard password is needed: run it on the VPS from
/home/admin/reels-expert (from the PC: core.vps.run). Zernio fills views/reach/engagement until each Reel is 72 hours old,
then freezes them; organic US, profile visits and (Stage A on) 3-second watch are the owner's, from Instagram Insights."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT / "core", ROOT / "clients"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import funnels as F
import reel_schedule as RS
import state as S

# starter-1202 (Dec 2 2026): cmd_stage_a counts as running only what core/account_stage.stage_a_running does (up-1129 B, the one
# shared check): a Stage A family test with a recorded verdict (PASS, FAIL, NO_RESULT: decided, closed or voided) no longer
# holds the account. core/auto_tests reads this flag. One running Stage A per account is unchanged (several = release F02).
SHARED_RUNNING_CHECK = True


def _profile(ref: str) -> dict:
    ref = str(ref or "").strip().lstrip("@").lower()
    hits = [p for p in F.profiles(include_archived=True)
            if ref in (str(p.get("id", "")).lower(), str(p.get("ig_handle") or "").lower())]
    if not hits:
        raise SystemExit(f"no account {ref!r}")
    # A handle can have an archived twin (an old account record): the live one wins.
    return sorted(hits, key=lambda p: bool(p.get("archived") or p.get("discarded")))[0]


def _tests_for(pid: str) -> list[dict]:
    out = []
    for c in S.get_campaigns():
        if c.get("profile_id") != pid or c.get("archived") or c.get("evidence_domain") not in (None, "reel"):
            continue
        out.append({"id": c["id"], "stage": c.get("ofm_stage"), "failed": (c.get("failed") or {}).get("reason"),
                    "reels": len((c.get("qualification_read") or {}).get("rows") or []), "created": c.get("created")})
    return sorted(out, key=lambda t: t.get("created") or "")


def cmd_find(a):
    p = _profile(a.account)
    tests = _tests_for(p["id"])
    live = [t for t in tests if not t["failed"]]
    print(json.dumps({"account": p["id"], "handle": p.get("ig_handle"), "discarded": p.get("discarded"),
                      "current_test": live[-1]["id"] if live and not p.get("archived") else None, "tests": tests}, indent=1))


def cmd_status(a):
    camp = S.get_campaign(a.test) or {}
    s = RS.read_summary(camp) or {}
    rows = (camp.get("qualification_read") or {}).get("rows") or []
    needs = {x["n"]: x for x in s.get("row_needs") or []}
    print(json.dumps({"test": a.test, "stage": camp.get("ofm_stage"), "failed": camp.get("failed"),
                      "stage_fields": s.get("stage_fields"), "usr": s.get("usr"), "combined_reach": s.get("combined_reach"),
                      "reels": [{"n": r.get("n"), "post_id": r.get("post_id"), "url": r.get("reel_url"),
                                 "published_at": r.get("published_at"), "state": (needs.get(r.get("n")) or {}).get("state"),
                                 "missing_auto": (needs.get(r.get("n")) or {}).get("auto"),
                                 "missing_manual": (needs.get(r.get("n")) or {}).get("manual"),
                                 "missing_ids": (needs.get(r.get("n")) or {}).get("ids"),
                                 "frozen": bool(r.get("locked_at"))} for r in rows]}, indent=1, default=str))


def cmd_assign(a):
    camp = S.get_campaign(a.test) or {}
    if camp.get("failed"):
        raise SystemExit(f"{a.test} is marked failed ({camp['failed'].get('reason')}); do not assign Reels to it")
    refs = []
    for spec in a.post:
        parts = spec.split(":")
        ref = {"post_id": parts[0]}
        if len(parts) > 2:
            ref.update(ec_id=parts[1], rv_id=parts[2])
        if len(parts) > 3:
            ref["n"] = int(parts[3])
        refs.append(ref)
    res = RS.assign_posts(a.test, a.profile or camp.get("profile_id"), refs)
    print(json.dumps({k: res[k] for k in ("added", "updated", "planned")}))


def cmd_set(a):
    row = {"match_n": a.n}
    for kv in a.fields:
        k, _, v = kv.partition("=")
        row[k.strip()] = v.strip()
    d = RS.save_row(a.test, row)
    print(json.dumps({"gate": d.get("gate_status"), "next_action": d.get("next_action"), "reason": d.get("reason")}))


def cmd_sync(a):
    if a.test:
        print(json.dumps({k: v for k, v in RS.sync_from_zernio(a.test).items() if k != "decision"}))
    else:
        import read_sync
        for r in read_sync.run():
            print(json.dumps(r, default=str))


def cmd_declare(a):
    p = _profile(a.account)
    live = [t for t in _tests_for(p["id"]) if not t["failed"]]
    if live:
        raise SystemExit(f"{p['id']} already has test {live[-1]['id']}; assign to it, or mark it failed first")
    c = F.create_campaign({"name": f"@{p.get('ig_handle') or p['id']} - Account qualification", "profile_id": p["id"],
                           "ofm_stage": "account_qualification", "test_timezone": "America/New_York",
                           **({"start": a.day1, "qualification_window": {"day1": a.day1}} if a.day1 else {})})
    print(json.dumps({"test": c["id"], "account": p["id"]}))


def stage_a_qualification_passes(camp):
    call = ((camp.get("qualification_read") or {}).get("decision") or {}).get("value")
    return call == "QUALIFY" or str(F.evaluate_campaign(camp).get("gate_status") or "").upper() == "PASS"


def stage_a_saved_attention_rows(qualified):
    return [{"source": qualified["id"], "n": r.get("n"), "post_id": r.get("post_id"), "published_at": r.get("published_at"),
             "views": RS._num(r.get("views")), "reach": RS._num(r.get("reach"))}
            for r in (qualified.get("qualification_read") or {}).get("rows") or []
            if r.get("status") != "removed" and RS._num(r.get("reach")) is not None]


def stage_a_frozen_attention_baseline(qualified, base, *, frozen_at=None):
    import statistics
    views = [b["views"] for b in base if b["views"] is not None]
    baseline = {"frozen": True, "frozen_at": time_stamp() if frozen_at is None else frozen_at, "reels": len(base),
                "views_median": statistics.median(views) if views else None,
                "reach_median": statistics.median(b["reach"] for b in base),
                "source": f"preceding nine: {qualified['id']} qualification Reels at 72 hours"
                          + (" + Zernio" if any(b["source"] == "zernio" for b in base) else ""),
                "reels_detail": base}
    return baseline


def cmd_stage_a(a):
    """Stage A on a qualified account: freeze the preceding-nine attention baseline from its qualification Reels (their
    numbers frozen at 72 hours; a removed Reel is topped up with the account's next most recent Zernio Reel), then declare
    the Stage A test: Tester role, the Cluster x Format under test, the three validity checks set (the owner unticks one on
    the test panel if it breaks)."""
    import statistics
    p = _profile(a.account)
    if p.get("discarded") or p.get("archived"):
        raise SystemExit(f"{p['id']} is discarded")
    camps = [c for c in S.get_campaigns() if c.get("profile_id") == p["id"] and not c.get("archived")
             and c.get("evidence_domain") in (None, "reel") and not c.get("failed")]
    qualified = None
    for c in reversed([c for c in camps if c.get("ofm_stage") == "account_qualification"]):
        if stage_a_qualification_passes(c):
            qualified = c
            break
    if not qualified:
        raise SystemExit(f"{p['id']} is not qualified yet (needs a qualification PASS or the owner's Qualify call)")
    import account_stage as AS   # starter-1202: the one "still running" check
    running = [c for c in camps if AS.stage_a_running(c)]
    if running:
        raise SystemExit(f"{p['id']} already runs {running[-1]['id']} ({running[-1]['ofm_stage']}); mark it failed first")
    base = stage_a_saved_attention_rows(qualified)
    # Owner 2026-10-19: a designed qualification's baseline is its own Reels (e.g. 6); historical ones keep nine.
    want = F.TD.reels(qualified)
    if len(base) < want:
        import time
        import zernio_insights as Z
        have = {str(b.get("post_id")) for b in base}
        try:
            posts = Z.test_candidates(p["id"], 90, fresh=True)["posts"]
        except Exception as exc:
            raise SystemExit(f"the baseline has {len(base)}/{want} Reels and Zernio could not top it up: {exc}")
        cutoff = time.time() - 72 * 3600
        extra = []
        for post in posts:
            m = post.get("metrics") or {}
            at = RS._hours_since(post.get("published_at"))
            if str(post.get("id")) in have or str(post.get("late_post_id")) in have or at is None or at < 72 or m.get("reach") is None:
                continue
            extra.append({"source": "zernio", "post_id": post.get("id"), "published_at": post.get("published_at"),
                          "views": RS._num(m.get("views")), "reach": RS._num(m.get("reach"))})
        extra.sort(key=lambda x: str(x.get("published_at") or ""), reverse=True)
        base += extra[:want - len(base)]
    if len(base) < want:
        raise SystemExit(f"the baseline has {len(base)}/{want} Reels with reach; enter the missing reach first")
    baseline = stage_a_frozen_attention_baseline(qualified, base)
    fmt = a.format or ((qualified.get("format") or {}).get("label")) or ""
    c = F.create_campaign({"name": f"@{p.get('ig_handle') or p['id']} - Stage A - {a.cluster}", "profile_id": p["id"],
                           "ofm_stage": "stage_a", "account_role": "tester", "test_timezone": "America/New_York",
                           "strategy_cluster": {"id": a.cluster.lower().replace(" ", "_")[:60], "label": a.cluster},
                           **({"format": {"id": fmt.lower().replace(" ", "_")[:60], "label": fmt}} if fmt else {}),
                           **({"start": a.day1} if a.day1 else {}),
                           "ofm_metrics": {"attention_baseline": baseline},
                           "ofm_validation": {"tracking_valid": True, "account_healthy": True, "fixed_conditions_valid": True}})
    print(json.dumps({"test": c["id"], "account": p["id"], "qualified_by": qualified["id"],
                      "baseline": {k: baseline[k] for k in ("reels", "views_median", "reach_median", "source")}}))


def time_stamp() -> str:
    import time
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m core.test_reels", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("find"); s.add_argument("--account", required=True); s.set_defaults(fn=cmd_find)
    s = sub.add_parser("status"); s.add_argument("--test", required=True); s.set_defaults(fn=cmd_status)
    s = sub.add_parser("assign"); s.add_argument("--test", required=True); s.add_argument("--profile")
    s.add_argument("--post", action="append", required=True); s.set_defaults(fn=cmd_assign)
    s = sub.add_parser("set"); s.add_argument("--test", required=True); s.add_argument("--n", type=int, required=True)
    s.add_argument("fields", nargs="+"); s.set_defaults(fn=cmd_set)
    s = sub.add_parser("sync"); s.add_argument("--test"); s.set_defaults(fn=cmd_sync)
    s = sub.add_parser("declare"); s.add_argument("--account", required=True); s.add_argument("--day1"); s.set_defaults(fn=cmd_declare)
    s = sub.add_parser("stage-a"); s.add_argument("--account", required=True); s.add_argument("--cluster", required=True)
    s.add_argument("--format"); s.add_argument("--day1"); s.set_defaults(fn=cmd_stage_a)
    a = ap.parse_args(argv)
    try:
        a.fn(a)
    except ValueError as exc:
        raise SystemExit(str(exc))


def api(payload: dict) -> dict:
    """The same commands over HTTP (POST /api/test-reels), for a creator's Codex that has no server access:
    {"action": "find" | "status" | "assign" | "set" | "sync" | "declare" | "stage-a", ...the CLI's flags as keys}.
    assign: {"test", "posts": ["POST_ID" | "POST_ID:EC:RV[:N]", ...], "profile"?}; set: {"test", "n", "fields": {k: v}};
    declare: {"account", "day1"?}; stage-a: {"account", "cluster", "format"?, "day1"?}."""
    import contextlib
    import io
    act = str((payload or {}).get("action") or "")
    p = payload or {}
    argv = {"find": lambda: ["find", "--account", str(p.get("account") or "")],
            "status": lambda: ["status", "--test", str(p.get("test") or "")],
            "assign": lambda: ["assign", "--test", str(p.get("test") or "")] + (["--profile", str(p["profile"])] if p.get("profile") else [])
                              + [x for post in (p.get("posts") or []) for x in ("--post", str(post))],
            "set": lambda: ["set", "--test", str(p.get("test") or ""), "--n", str(int(p.get("n") or 0))]
                           + [f"{k}={v}" for k, v in (p.get("fields") or {}).items()],
            "sync": lambda: ["sync"] + (["--test", str(p["test"])] if p.get("test") else []),
            "declare": lambda: ["declare", "--account", str(p.get("account") or "")] + (["--day1", str(p["day1"])] if p.get("day1") else []),
            "stage-a": lambda: ["stage-a", "--account", str(p.get("account") or ""), "--cluster", str(p.get("cluster") or "")]
                               + (["--format", str(p["format"])] if p.get("format") else []) + (["--day1", str(p["day1"])] if p.get("day1") else [])}
    if act not in argv:
        raise ValueError("action must be one of: " + ", ".join(argv))
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            main(argv[act]())
    except SystemExit as exc:
        if exc.code not in (None, 0):
            raise ValueError(str(exc.code)) from None
    text = out.getvalue().strip()
    lines = [x for x in text.splitlines() if x.strip()]
    try:
        return json.loads(text)
    except ValueError:
        return {"results": [json.loads(x) for x in lines if x.startswith("{")]} if lines else {"ok": True}


if __name__ == "__main__":
    main()
