"""ap1128 E: R-ENGINE-WAN, the Reel render engine rule (filed Nov 28 by Vincent, binds 2026-11-29T23:00:00Z = Mon Nov 30 06:00 ICT).

Rule (state/rules_of_record.json): "Scarlett Reels render on Wan. A source of 15 to 16 seconds is trimmed to 15 and rendered on
Wan. Kling only with a person OK for that Reel. The server refuses a Reel rendered on a different engine than it chose."
Reason on record: in 30 days Kling gave 4 approved against 7 face or body rejects, Wan 25 against 2.

Rule live = the id is in the table's "rules" list (core/rules_of_record; a pending proposal never counts), the same reading as
R-POST-CAP (core/autopost.post_cap) and R-REPLACE-PROPOSAL (core/autoloop._live). Until then choose() returns exactly
core/higgsfield_step.choose_model's answer, with no trim and no lock.

When live, for a model the rule names (Scarlett, by model name):
  - source <= 16.0 s -> wan3_0; a source over 15.0 s is rendered from a 15.0 s COPY (core/higgsfield_step._trim_clip; the
    original file is never touched). A video_model field on the job / plan / EC card that asks for another engine is a bot's
    or a plan's wish, not a person's OK: it is ignored and the row says so.
  - another engine only with the row field engine_ok {by, words, model} set by a person (Vincent or Elle; `python -m
    core.engine_rule ok`). Same pattern as the row field prerender_override {by, words}.
  - over 16.0 s: today's choice is kept (kling4_0 reference-to-video, no lock); the lead decides (see the dry run).
    launch1202 C-MK03 (PC Claude under Vincent's Dec 2 delegation; his Nov 30 "wan 3.0 can make video mroe than 15 second
    now"): the lock reaches as far as Wan renders: a source up to config wan_max_s + 0.5 s (30 since Nov 30; the same reading
    as choose_model) -> wan3_0, locked, a bot's video_model wish refused. Only a source beyond Wan's limit keeps today's choice.
  - the row carries engine_lock {rule, model, allowed}. The bridge attach (staged kit /root/ap1128/E/bridge_staged), the
    server's /api/factory/attach and the hand-off rescue refuse a render whose engine is not in allowed (attach_problem).
Other models: today's behaviour.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

RULE = "R-ENGINE-WAN"
WAN = "wan3_0"
TRIM_TO_S = 15.0       # rule: "trimmed to 15"
TRIM_MAX_S = 16.0      # rule: "a source of 15 to 16 seconds"
RULE_MODELS = ("Scarlett",)          # rule: "Scarlett Reels"
PEOPLE = ("Vincent", "Elle")         # who may give the per-Reel OK (same people as core/remake_ok.APPROVERS)
PLAYBOOK_LINE = "Render on the row's model. Never switch engine."


def _table():
    try:
        import rules_of_record as RR
        return RR.load()
    except Exception:  # noqa: BLE001
        return None


def rule_live(table=None) -> bool:
    """True only when R-ENGINE-WAN is in force in the rule table ("rules"; "pending" never counts). No table = not live."""
    t = table if table is not None else _table()
    if not isinstance(t, dict):
        return False
    return any(isinstance(r, dict) and r.get("id") == RULE for r in t.get("rules") or [])


def _model_name(model_id) -> str | None:
    try:
        import models as M
        return str(M.get(str(model_id or "")).get("name") or "") or None
    except Exception:  # noqa: BLE001
        return None


def covers(model_id) -> bool:
    return _model_name(model_id) in RULE_MODELS


def _engines() -> tuple:
    import higgsfield_step as HS
    return tuple(HS.MODELS)


def valid_ok(ok) -> dict | None:
    """A person's per-Reel OK for an engine: {by: Vincent|Elle, words: 3+ chars, model: a known video model}. Else None."""
    if not isinstance(ok, dict):
        return None
    by = str(ok.get("by") or "").strip()
    if by.lower() not in {p.lower() for p in PEOPLE} or len(str(ok.get("words") or "").strip()) < 3:
        return None
    if str(ok.get("model") or "") not in _engines():
        return None
    return ok


def choose(duration_s: float, cfg: dict, override: str | None = None, *, model_id=None, ok=None, table=None) -> dict:
    """{model, why, trim_to (float|None), lock (dict|None), over_16 (bool)} for one Reel."""
    import higgsfield_step as HS
    live = rule_live(table if table is not None else _table())
    if not live or not covers(model_id):
        model, why = HS.choose_model(duration_s, cfg, override)
        return {"model": model, "why": why, "trim_to": None, "lock": None, "over_16": False, "rule_live": live}
    okd = valid_ok(ok)
    d = float(duration_s)
    # trim-1130 (Vincent Nov 30: "Ok drop the rule", after Wan 3.0 began making more than 15 s): the cut to 15 s only where Wan
    # still stops at 15 (config wan_max_s); with a higher limit the source renders at its own length
    trim = TRIM_TO_S if TRIM_TO_S < d <= TRIM_MAX_S and float(cfg.get("wan_max_s") or 15) < TRIM_MAX_S else None
    # audit1-1202 (PC Claude under Vincent's Dec 2 delegation; ledger: 93 of 93 Wan reference renders of 15 s or less attached, the
    # only one asked over 15 s (16.79 s source, 17 s) failed twice on Higgsfield): config wan_ref_max_s caps a Wan reference render
    # (first frame + identity images + source video) by cutting the source window to its first wan_ref_max_s s. None = off.
    _ref = cfg.get("wan_ref_max_s")
    if _ref not in (None, "", 0) and d > float(_ref):
        trim = float(_ref)
    if okd:
        m = str(okd["model"])
        why = f"{RULE}: {m} with {okd['by']}'s OK for this Reel ({str(okd.get('words'))[:120]})"
        t = trim if m == WAN else None
        if t:
            why += f"; source {d:.1f} s trimmed to {t:g} s"
        return {"model": m, "why": why, "trim_to": t, "over_16": False, "rule_live": True,
                "lock": {"rule": RULE, "model": m, "allowed": list(dict.fromkeys([m, WAN])), "ok_by": okd["by"]}}
    wan_limit = max(TRIM_MAX_S, float(cfg.get("wan_max_s") or TRIM_TO_S) + 0.5)    # launch1202 C-MK03
    if d > wan_limit:
        model, why = HS.choose_model(duration_s, cfg, override)
        return {"model": model, "why": why + f" ({RULE}: over {wan_limit:g} s, beyond Wan, keeps today's choice; the lead decides)",
                "trim_to": None, "lock": None, "over_16": True, "rule_live": True}
    why = f"{RULE}: Scarlett Reels render on Wan -> {WAN}"
    if trim:
        why += f"; source {d:.1f} s trimmed to {trim:g} s (a copy; the original is kept)"
    if override and override != WAN:
        why += f"; video_model {override} asked, refused: no person OK for this Reel"
    return {"model": WAN, "why": why, "trim_to": trim, "over_16": False, "rule_live": True,
            "lock": {"rule": RULE, "model": WAN, "allowed": [WAN]}}


def attach_problem(model, lock) -> str | None:
    """Plain reason when a render's engine is not one the server chose for this row; None = fine (or no lock = today)."""
    if not isinstance(lock, dict) or not lock.get("model"):
        return None
    allowed = list(lock.get("allowed") or [lock["model"]])
    m = str(model or "")
    if m in allowed:
        return None
    return (f"{RULE}: this Reel was rendered on {m or 'an unnamed engine'}, but the server chose {lock['model']} for it. It is not"
            f" attached. {PLAYBOOK_LINE} Render it again on {lock['model']}; another engine needs a person's OK for this Reel"
            " first (Vincent or Elle).")


def _records() -> dict:
    import higgsfield_step as HS
    return (HS.load().get("records") or {})


def _ledger() -> list:
    import higgsfield_step as HS
    return HS._ledger()


def _same_version(a, b) -> bool:
    """Version ids come as 'EC-..-RV1', 'RV1' or the placeholder 'NEW-RV1' (renamed later): compare the RVn part; a missing id or
    a placeholder matches any version."""
    import re
    a, b = str(a or ""), str(b or "")
    if not a or not b or a.startswith("NEW") or b.startswith("NEW"):
        return True
    ra, rb = re.findall(r"RV\d+", a), re.findall(r"RV\d+", b)
    return (ra[-1] == rb[-1]) if ra and rb else a == b


def _render_model(job_id: str | None, records: dict | None = None) -> str | None:
    """The model a render was made for: the bridge's stamp on the job, else the Higgsfield row's for_model. None = not known."""
    if not job_id:
        return None
    try:
        import model_iso as MI
        m = MI.job_model(job_id)
        if m:
            return m
    except Exception:  # noqa: BLE001
        pass
    try:
        recs = records if records is not None else _records()
        ms = {r.get("for_model") for r in recs.values() if isinstance(r, dict) and r.get("job_id") == job_id and r.get("for_model")}
        return next(iter(ms)) if len(ms) == 1 else None
    except Exception:  # noqa: BLE001
        return None


def model_problem(ec_id: str, job_id: str | None = None, output: str | None = None, test_id: str | None = None,
                  records: dict | None = None) -> str | None:
    """ap1129 FX2 (simulator M3a/M3b/M5): the ONE attach-time model check (the /api/factory/attach route and the hand-off rescue
    both reach it through factory_problem). A plain reason when what is known disagrees: the render was made for another model
    than the Reel's Test, or the Test's model is not the model that owns its account now (account moved mid-Test). Unknown values
    are skipped (one model on the server: always None). Refused in every model_iso mode: an attach of a known-wrong model is never
    right; the post check keeps following state/model_iso.json. Each refusal is written to state/model_iso_log.jsonl."""
    try:
        import model_guard as G
        import models as M
        d = M.load()
        if len(d["models"]) <= 1:
            return None
        import reel_workspace as RW
        card = RW.get_card(ec_id) or {}
        tas = [t for t in (card.get("workspace") or {}).get("test_assignments") or [] if isinstance(t, dict) and t.get("test_id")]
        if test_id and not any(t.get("test_id") == test_id for t in tas):
            tas.append({"test_id": test_id, "profile_id": next((c.get("profile_id") for c in M._campaigns() if c.get("id") == test_id), None)})
        if not job_id and output:
            try:
                import reel_post as RP
                job_id = RP.lineage_job({"output": output})
            except Exception:  # noqa: BLE001
                job_id = None
        rm = _render_model(job_id, records)
        nm = lambda m: G.name_of(m, d)  # noqa: E731
        why = None
        for t in tas:
            tm = M.of_test(str(t["test_id"]), d)
            am = G.model_of(t.get("profile_id"), d) if t.get("profile_id") else None
            if rm and tm and rm != tm:
                why = (f"this Reel was rendered for {nm(rm)} (job {job_id}) but its Test {t['test_id']} is {nm(tm)}'s: it is not"
                       " attached (a model's Reel only goes to her own Tests and accounts)")
            elif tm and am and tm != am:
                why = (f"the Test {t['test_id']} is {nm(tm)}'s but its account {t.get('profile_id')} now belongs to {nm(am)}: it is not"
                       " attached (close or move the Test, or move the account back)")
            elif rm and am and rm != am:
                why = (f"this Reel was rendered for {nm(rm)} (job {job_id}) but its account {t.get('profile_id')} is {nm(am)}'s: it"
                       " is not attached")
            if why:
                break
        if why:
            try:
                import model_iso as MI
                MI._append(MI.LOG, {"at": MI._now(), "where": "attach", "problem": why, "mode": "refused at attach (every mode)",
                                    "ctx": {"ec_id": ec_id, "job_id": job_id, "test_id": test_id}})
            except Exception:  # noqa: BLE001
                pass
        return why
    except Exception:  # noqa: BLE001
        return None


def factory_problem(ec_id: str, rv_id: str = "", job_id: str | None = None, records: dict | None = None,
                    ledger: list | None = None, output: str | None = None, test_id: str | None = None) -> str | None:
    """Why this Reel's render may not be attached, else None: ap1129 FX2 the model check first (model_problem), then the newest
    attached video render of this Reel (job / EC / version) vs the engine its row was locked to. Never raises: a store that
    cannot be read = None (today's behaviour)."""
    mp = model_problem(ec_id, job_id=job_id, output=output, test_id=test_id, records=records)
    if mp:
        return mp
    return _engine_problem(ec_id, rv_id, job_id, records, ledger)


def _engine_problem(ec_id: str, rv_id: str = "", job_id: str | None = None, records: dict | None = None,
                    ledger: list | None = None) -> str | None:
    try:
        recs = records if records is not None else _records()
        led = ledger if ledger is not None else _ledger()
        rows = {k: r for k, r in recs.items() if isinstance(r, dict) and r.get("ec_id") == ec_id and (r.get("step") or "video") == "video"
                and (not job_id or r.get("job_id") == job_id)
                and _same_version(r.get("rv_id"), rv_id)}
        locked = {k: r for k, r in rows.items() if isinstance(r.get("engine_lock"), dict)}
        if not locked:
            return None
        hits = [e for e in led if isinstance(e, dict) and e.get("kind") == "attached" and (e.get("step") or "video") == "video"
                and f"{e.get('job_id')}|{e.get('ec_id')}" in rows]
        if not hits:
            return None
        last = sorted(hits, key=lambda e: str(e.get("at") or ""))[-1]
        r = locked.get(f"{last.get('job_id')}|{last.get('ec_id')}")
        return attach_problem(last.get("model"), r.get("engine_lock")) if r else None
    except Exception:  # noqa: BLE001
        return None


def ok_changed(cur) -> bool:
    """A ready row whose person OK names another engine than the row has: prepare() runs again so the OK takes effect."""
    if not isinstance(cur, dict) or cur.get("status") != "awaiting_higgsfield_generation":
        return False
    ok = valid_ok(cur.get("engine_ok"))
    return bool(ok and ok.get("model") != cur.get("model"))


def set_ok(key: str, model: str, by: str, words: str) -> dict:
    """A person's OK for one Reel (row '<job_id>|<ec_id>') to render on `model`. Run as root by the person (or for them, with
    their own words). Written under the higgsfield_step lock; the next prep pass makes the row with that engine."""
    import higgsfield_step as HS
    ok = {"by": str(by or "").strip(), "words": str(words or "").strip(), "model": str(model or "").strip(),
          "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    if not valid_ok(ok):
        raise ValueError(f"an engine OK needs by = one of {', '.join(PEOPLE)}, their words, and model = one of {', '.join(_engines())}")
    with HS._flock(HS.LOCK):
        d = HS.load()
        rec = (d.get("records") or {}).get(key)
        if not isinstance(rec, dict):
            raise ValueError(f"no Higgsfield row {key!r} (use '<job_id>|<ec_id>' as bridge_higgsfield_jobs lists it)")
        rec["engine_ok"] = ok
        d.setdefault("log", []).append({"at": ok["at"], "key": key, "event": "engine_ok", "message": f"{ok['by']}: {ok['model']} ({ok['words'][:160]})"})
        HS._save(d)
    return ok


# ---------------------------------------------------------------- read-only dry run (live data, nothing written)
def dry_run(days: int = 30) -> dict:
    import higgsfield_step as HS
    cfg = HS.config(HS.load())
    recs = _records()
    on, off = dict(LIVE_TABLE), {"rules": [], "pending": []}
    now = datetime.now(timezone.utc).timestamp()
    bands = {"<=15": set(), "15-16": set(), ">16": set()}
    for r in recs.values():
        if (r.get("step") or "video") != "video":
            continue
        d = (r.get("source") or {}).get("original_duration_s") or (r.get("source") or {}).get("duration_s")
        code = (r.get("source") or {}).get("code")
        if not d or not code or now - HS._parse(r.get("prepared_at") or r.get("created_at")) > days * 86400:
            continue
        bands["<=15" if d <= TRIM_TO_S else "15-16" if d <= TRIM_MAX_S else ">16"].add(code)
    open_rows = []
    for job in HS._live_jobs():
        try:
            mid = HS.model_of(job["payload"])
        except Exception:  # noqa: BLE001
            mid = None
        for c in job["cards"]:
            key = f"{job['job_id']}|{c['ec_id']}"
            cur = recs.get(key) or {}
            card = HS._card(c["ec_id"])
            dur = (cur.get("source") or {}).get("original_duration_s") or (cur.get("source") or {}).get("duration_s")
            if not dur:
                try:
                    code = HS._code(card.get("source_url") or "")
                    src = HS._ro().find_media("ig:" + code) if code else None
                    dur = HS.ffprobe(Path(src))["duration_s"] if src else None
                except Exception:  # noqa: BLE001
                    dur = None
            row = {"key": key, "model_id": mid, "model_name": _model_name(mid), "status": cur.get("status"), "source_s": dur,
                   "row_model_now": cur.get("model")}
            if dur:
                ov = HS._override(job["payload"], c["ec_id"], card)
                for name, t in (("rule_not_live", off), ("rule_live", on)):
                    try:
                        p = choose(dur, cfg, ov, model_id=mid, ok=cur.get("engine_ok"), table=t)
                        row[name] = {"model": p["model"], "trim_to": p["trim_to"], "locked": bool(p["lock"]), "over_16": p["over_16"]}
                    except Exception as exc:  # noqa: BLE001
                        row[name] = {"error": str(exc)[:160]}
            open_rows.append(row)
    return {"rule_live_now": rule_live(), "open_rows": open_rows,
            f"sources_last_{days}d": {k: len(v) for k, v in bands.items()},
            f"sources_last_{days}d_codes": {k: sorted(v) for k, v in bands.items() if k != "<=15"}}


LIVE_TABLE = {"rules": [{"id": RULE}], "pending": []}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="python -m core.engine_rule")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("dry-run")
    o = sub.add_parser("ok", help="a person's OK for one Reel to render on another engine")
    o.add_argument("key", help="'<job_id>|<ec_id>' as bridge_higgsfield_jobs lists it")
    o.add_argument("--model", required=True)
    o.add_argument("--by", required=True, choices=PEOPLE)
    o.add_argument("--words", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "status":
        print(json.dumps({"rule": RULE, "live": rule_live(), "playbook_line": PLAYBOOK_LINE}, indent=1))
    elif a.cmd == "dry-run":
        print(json.dumps(dry_run(), indent=1, default=str))
    else:
        print(json.dumps(set_ok(a.key, a.model, a.by, a.words), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
