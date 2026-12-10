"""persona_reads (upbank-1125 Task 5.2): the read of one persona version, one half at a time (Vincent Nov 25: "two halves judged
separately, one half at a time").

  Reel half    (outfit + hair; face / body never changes)  judge = profile visits per reach   line 2.5%  sample 3,000 reach (GUESS)
                                                            + 9 Reels read (R-PULL-IN-PRODUCTION); the SAME cluster batch is re-run
  Profile half (bio + CTA, avatar, highlights, grid, pins,  judge = link taps per profile visit line 30%  sample 200 profile visits
               Stories, link)                                (Instagram website_clicks; never bridge clicks)
  next gates, each frozen until the one before passes (R-FIT-LADDER: only the gate that is HERE is iterated):
      bridge card taps per bridge visit 90% / 100, arrival (Stacked visitors per card tap) 90% / 100, subscribers per arrival 12% / 500
  cross-check: bridge visits from the bio = bridge visits minus that window's Story sticker taps (state/story_reads.json), or the bio
  link's own visits once Stories carry their own bridge link (owner answer 3). Mixed traffic over 30% (GUESS) is marked on the card gate.
Lines + samples are the rule of record's (R-FIT-LADDER / KPI_SPECS); GUESS numbers are labelled. Nothing here writes a file.

Drop rule (owner, Nov 25; versions count = setting persona_versions_before_drop in state/upstream.json "settings", default 3, his
2-vs-3 answer pending): drop = (a) profile visits fail on that many Reel-half versions and pass on none, or (b) visits pass but
subscribers fail on that many persona versions with the profile fixed and the offer held. Bio taps and bridge numbers never trigger
a drop. Elle never sees any of this.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINES = {"reel": 0.025, "profile": 0.30, "card": 0.90, "arrival": 0.90, "subs": 0.12}
NEED = {"reel": 3000, "reel_reels": 9, "profile": 200, "card": 100, "arrival": 100, "subs": 500}   # 3000 reach = GUESS
MIXED_SHARE = 0.30          # GUESS
SLOW_DAYS = 42              # GUESS: a verdict further away than 6 weeks is flagged before Vincent saves
DROP_DEFAULT = 3            # owner: 3 until he answers 2 vs 3
# ap1129 TR (change 3): R-PERSONA-ONE says "Maximum 3 persona tries" and iterate_view.persona_pick counts tries AFTER her first look
# (4 looks), but diagnose() below counted every failed look INCLUDING the first, so its "drop her: new model" came one look early
# (3 looks). Once R-PERSONA-ONE's words say "the first look is not a try", diagnose counts only tries after the first look.
PERSONA_RULE = "R-PERSONA-ONE"
FIRST_LOOK_VERSION = 1      # version_at() gives 1 to a Reel posted before any saved version: her first look
RULE_HOOK = None            # tests / the market simulator: fn(rule_id) -> rule dict or None


def _rule_in_force(rule_id: str) -> dict | None:
    """The rule as it is in force (state/rules_of_record.json "rules"; a pending proposal never counts). None = not in force."""
    if RULE_HOOK:
        return RULE_HOOK(rule_id)
    import rules_of_record as RR
    t = RR.load_strict()   # AUDIT_ENG fixes3 #1 (Nov 30): an unreadable table raises RR.TableUnreadable (the diagnosis holds), never "not in force"
    return next((r for r in t.get("rules") or [] if isinstance(r, dict) and r.get("id") == rule_id), None)


def first_look_free() -> bool:
    """True only while R-PERSONA-ONE's words in force say the first look is not a try (ap1129 TR, change 3)."""
    import re
    return bool(re.search(r"the first look is not a try", str((_rule_in_force(PERSONA_RULE) or {}).get("text") or ""), re.I))
JUDGE_NAME = {"reel": "profile visits per reach", "profile": "link taps per profile visit"}
ZERNIO_HOOK = None          # tests: fn(zernio_account_id, a, b) -> {"profile_views", "reach"}


def _num(v):
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def _ratio(a, b):
    a, b = _num(a), _num(b)
    return round(a / b, 4) if a is not None and b else None


def _upstream() -> dict:
    try:
        import upstream_switches as US
        p = Path(US.STATE) / "upstream.json"
    except Exception:  # noqa: BLE001
        p = ROOT / "state" / "upstream.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def versions_before_drop() -> int:
    try:
        n = int((_upstream().get("settings") or {}).get("persona_versions_before_drop") or DROP_DEFAULT)
        return max(1, n)
    except (TypeError, ValueError):
        return DROP_DEFAULT


def window(acc: dict, today: str) -> tuple | None:
    """(first day, last day) of one account on one version: from_day .. the day before the next version started (until_day), else
    today. None when the window has not started (a profile version waits for Elle's last tick)."""
    a = (acc or {}).get("from_day")
    if not a:
        return None
    u = (acc or {}).get("until_day")
    b = (date.fromisoformat(str(u)[:10]) - timedelta(days=1)).isoformat() if u else str(today)[:10]
    return (str(a)[:10], b) if b >= str(a)[:10] else None


def pool(entry: dict, by_account: dict) -> dict:
    """Sum the funnel values of the version's OWN accounts (accounts on another version are never pooled)."""
    out: dict = {}
    for a in entry.get("accounts") or []:
        for k, v in (by_account.get(a.get("profile_id")) or {}).items():
            n = _num(v)
            if n is not None:
                out[k] = (out.get(k) or 0) + (int(n) if n == int(n) else n)
    return out


def _gate(name, num, den, line, need, frozen):
    v, n = _ratio(num, den), int(_num(den) or 0)
    verdict = None if frozen or n < need or v is None else ("pass" if v >= line else "fail")
    return {"name": name, "value": v, "n": n, "need": need, "line": line, "frozen": bool(frozen), "verdict": verdict}


def read(entry: dict, vals: dict, reels_read: int | None = None, sticker_taps: float = 0, story_link_visits: float | None = None) -> dict:
    """Pure. The read of one version from its pooled window values."""
    half = entry.get("half")
    pv, taps = _num(vals.get("profile_visits")), _num(vals.get("link_taps"))
    bv, bc = _num(vals.get("bridge_visits")), _num(vals.get("bridge_clicks"))
    sv, subs = _num(vals.get("stacked_visitors")), _num(vals.get("subscribers"))
    if story_link_visits is not None:           # Stories have their own bridge link: the bio link's visits are bio traffic
        bio_bv, share = bv, None
    else:
        st = _num(sticker_taps) or 0
        bio_bv = max(0.0, (bv or 0) - st) if bv is not None else None
        share = round(st / bv, 2) if bv else None
    cross = {"bridge_visits": int(bv) if bv is not None else None, "bio_bridge_visits": int(bio_bv) if bio_bv is not None else None,
             "sticker_taps": int(_num(sticker_taps) or 0), "story_link_visits": story_link_visits}
    if half == "reel":
        reach = _num(vals.get("reach"))
        value, n, need = _ratio(pv, reach), int(reach or 0), NEED["reel"]
        enough = n >= need and (reels_read or 0) >= NEED["reel_reels"]
        verdict = (("pass" if value >= LINES["reel"] else "fail") if enough and value is not None else None)
        note = "" if verdict else (f"not enough data: reach {n:,} of {need:,}" if n < need else
                                   f"not enough data: {reels_read or 0} of {NEED['reel_reels']} Reels read")
        held = [{"name": "link taps per profile visit", "value": _ratio(taps, pv), "held": True}]
        # the profile is fixed during a Reel-look window: subscribers per arrival is read for the drop rule (b), frozen until visits pass
        nxt = [_gate("subscribers per arrival", subs, sv, LINES["subs"], NEED["subs"], verdict != "pass")]
    elif half == "profile":
        value, n, need = _ratio(taps, pv), int(pv or 0), NEED["profile"]
        verdict = (("pass" if value >= LINES["profile"] else "fail") if n >= need and value is not None else None)
        note = "" if verdict else f"not enough data: {n} of {need} profile visits"
        held = [{"name": "profile visits per reach", "value": _ratio(pv, vals.get("reach")), "held": True}]
        card = _gate("bridge card taps per bridge visit", bc, bio_bv if bio_bv is not None else bv, LINES["card"], NEED["card"], verdict != "pass")
        if share is not None:
            card["sticker_share"] = share
            if share > MIXED_SHARE:
                card["mixed"] = True
        arr = _gate("arrival per card tap", sv, bc, LINES["arrival"], NEED["arrival"], card["verdict"] != "pass")
        sub = _gate("subscribers per arrival", subs, sv, LINES["subs"], NEED["subs"], arr["verdict"] != "pass")
        nxt = [card, arr, sub]
    else:
        return {"judge": None, "verdict": None, "note": "the first version is the baseline (nothing to judge)", "held": [], "next_gates": [],
                "cross_check": cross}
    return {"judge": JUDGE_NAME[half], "value": value, "n": n, "need": need, "line": LINES[half], "verdict": verdict, "note": note,
            "held": held, "next_gates": nxt, "cross_check": cross}


def compare(prev: dict | None, cur: dict | None) -> str | None:
    """Imperium: worse than the last version = go back and iterate another way."""
    a, b = _num((prev or {}).get("value")), _num((cur or {}).get("value"))
    if a is None or b is None or a == b:
        return None
    return "kept" if b > a else "go back"


def expected_verdict(half: str, have: float, per_week: float, today: str) -> dict:
    need = NEED["profile"] if half == "profile" else NEED["reel"]
    left = max(0.0, need - (_num(have) or 0))
    if not per_week or per_week <= 0:
        return {"date": None, "days": None, "slow": True, "note": "no pace yet: no read in the last 14 days"}
    days = math.ceil(left / per_week * 7)
    return {"date": (date.fromisoformat(str(today)[:10]) + timedelta(days=days)).isoformat(), "days": days, "slow": days > SLOW_DAYS}


def drop_status(versions: list, n: int | None = None, guard: dict | None = None) -> dict:
    """Owner drop triggers (Vincent decides; this only says when the rule is met). Bio taps / bridge numbers never count.
    Owner answer 4: money first: while money is on path (guard protected) a met rule is BLOCKED, never a drop."""
    r = _drop_rule(versions, n)
    if r["drop"] and (guard or {}).get("protected") and guard_on():
        return dict(r, drop=False, blocked=True, rule_met=True, rule_why=r["why"], why=PROTECTED, guard=guard)
    return r


def _drop_rule(versions: list, n: int | None = None) -> dict:
    n = n or versions_before_drop()
    reel = [v for v in versions or [] if v.get("half") == "reel" and (v.get("read") or {}).get("verdict") in ("pass", "fail")]   # C-VD06
    if len(reel) >= n and all(v["read"]["verdict"] == "fail" for v in reel):
        return {"drop": True, "why": f"profile visits failed on {len(reel)} Reel looks (setting: {n})", "n": n}
    subs = []
    for v in versions or []:
        g = next((x for x in (v.get("read") or {}).get("next_gates") or [] if "subscri" in str(x.get("name"))), None)
        if g and g.get("verdict") and v.get("offer_held"):
            subs.append(g["verdict"])
    if len(subs) >= n and all(s == "fail" for s in subs):
        return {"drop": True, "why": f"visits pass but subscribers failed on {len(subs)} persona versions with the profile fixed and the offer held (setting: {n})", "n": n}
    return {"drop": False, "why": "", "n": n, "reel_reads": len(reel), "subs_reads": len(subs)}


def _zernio(zid: str, a: str, b: str) -> dict:
    if ZERNIO_HOOK:
        return ZERNIO_HOOK(zid, a, b)
    out = {}
    for metric in ("profile_views", "reach"):
        r = subprocess.run(["zernio", "analytics:get-instagram-account-insights", "--accountId", zid, "--metrics", metric,
                            "--since", a, "--until", b], capture_output=True, text=True, timeout=90)
        d = json.loads(r.stdout or "{}")
        out[metric] = _num(((d.get("metrics") or {}).get(metric) or {}).get("total")) if d.get("success") else None
    return out


def second_source(profile_id: str, a: str, b: str, vals: dict) -> dict:
    """Owner Q14 (off until Vincent says: switch profile_views_zernio): fill EMPTY profile visits / reach from Zernio's account
    insights (counts every profile view, not only Reel-driven ones). A phone or manual read is never overwritten."""
    try:
        import upstream_switches as US
        if not US.on("profile_views_zernio"):
            return vals
    except Exception:  # noqa: BLE001
        return vals
    pid = str(profile_id or "")
    if not pid.startswith("ig_zernio_") or (vals.get("profile_visits") is not None and vals.get("reach") is not None):
        return vals
    try:
        z = _zernio(pid[len("ig_zernio_"):], a, b)
    except Exception:  # noqa: BLE001  the read stays "not enough data"
        return vals
    out = dict(vals)
    if out.get("profile_visits") is None and z.get("profile_views") is not None:
        out["profile_visits"], out["source_profile_visits"] = z["profile_views"], "zernio account profile views"
    if out.get("reach") is None and z.get("reach") is not None:
        out["reach"], out["source_reach"] = z["reach"], "zernio account reach"
    return out


def sticker_taps(profile_ids: list, a: str, b: str, reads: dict | None = None) -> int:
    """Story sticker link taps on these accounts in the window (state/story_reads.json, per account per day)."""
    if reads is None:
        try:
            reads = json.loads((ROOT / "state" / "story_reads.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            reads = {}
    n = 0
    for pid in profile_ids or []:
        for day, row in ((reads or {}).get(pid) or {}).items():
            if a <= str(day)[:10] <= b and isinstance(row, dict):
                n += int(_num(row.get("link_taps")) or 0)
    return n


def version_at(model: dict, profile_id: str, day: str) -> dict:
    """Q5 (derived, never stored): the persona version this account carried on that day -> {persona_version, half} or {}."""
    halves = {"first": "First version", "reel": "Reel look", "profile": "Profile", "mixed": "Both halves (before the rule)"}
    d = str(day or "")[:10]
    for e in reversed(((model or {}).get("workshop") or {}).get("persona_versions") or []):
        for a in e.get("accounts") or []:
            if a.get("profile_id") == profile_id and a.get("from_day") and str(a["from_day"])[:10] <= d and                     (not a.get("until_day") or d < str(a["until_day"])[:10]):
                return {"persona_version": e.get("n"), "half": halves.get(e.get("half"), e.get("half"))}
    return {}


# ------------------------------------------------------------------ the live reads (one writer: state/persona_reads.json)
STORE = Path(os.environ.get("PERSONA_READS_FILE") or ROOT / "state" / "persona_reads.json")
MAX_WINDOWS = 6             # TARGET: funnel window reads a run (each ~7 s of provider calls MEASURED Nov 25)
PACE_DAYS = 14
# carousel2-1202 C-VD06 (R-NORESULT + R-US-GATE: "Unknown: no verdict and no question; the test waits for the phone read, at most 7 days,
# then it is voided as NO RESULT"): a Reel-look try (the look half of a persona version) whose readings do not move for NO_RESULT_DAYS
# (no window opened, or its reach / Reels read unchanged) closes as no_result: never a pass or a fail, never one of her 3 tries
# (R-PERSONA-ONE), never counted by the drop rule; the look may be tried again. Stamping stops on it (arm_for / arm_tracker).
NO_RESULT_DAYS = 7
NO_RESULT = "no_result"
FUNNEL_HOOK = None          # tests: fn(a, b) -> {profile_id: values}
GUARD_HOOK = None           # tests: fn(model_id) -> money_guard dict


def load_store() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_store(d: dict) -> None:
    import fcntl
    STORE.parent.mkdir(parents=True, exist_ok=True)
    with open(str(STORE) + ".lock", "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        tmp = STORE.with_name("." + STORE.name + ".tmp")
        tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
        os.chmod(tmp, 0o644)
        os.replace(tmp, STORE)


def _age_days(since, now) -> float:
    from datetime import datetime
    try:
        t = datetime.fromisoformat(str(since).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return 0.0
    return (now - t).total_seconds() / 86400


def no_result_closed(model_id, store: dict | None = None) -> set:
    """C-VD06: the version numbers (as str) of this model's look tries closed as no result (persona_reads.json)."""
    st = (((store if store is not None else load_store()).get("models") or {}).get(str(model_id)) or {})
    return {k for k, v in st.items() if isinstance(v, dict) and (v.get("read") or {}).get("verdict") == NO_RESULT}


def _void(r: dict, why: str, now) -> dict:
    return dict(r or {}, verdict=NO_RESULT, note=why, closed_at=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                rule="R-NORESULT / R-US-GATE (at most 7 days waiting for readings)")


def with_reads(model_id: str, m: dict, store: dict | None = None) -> dict:
    """The model record with each version's stored read merged in (entry["read"] only once a verdict is in; the running numbers
    sit in entry["progress"]). Pure on the given store."""
    st = (((store if store is not None else load_store()).get("models") or {}).get(model_id) or {})
    w = dict((m or {}).get("workshop") or {})
    vers = []
    for e in w.get("persona_versions") or []:
        e = dict(e)
        r = (st.get(str(e.get("n"))) or {})
        if r.get("read", {}).get("verdict") and not e.get("read"):
            e["read"], e["outcome"] = r["read"], r.get("outcome")
        elif r.get("read"):
            e["progress"] = r["read"]
        if r.get("from_days"):
            e["accounts"] = [dict(a, from_day=a.get("from_day") or r["from_days"].get(a.get("profile_id"))) for a in e.get("accounts") or []]
        if r.get("expected"):
            e["expected"] = r["expected"]
        vers.append(e)
    if vers:
        w["persona_versions"] = vers
    return dict(m or {}, workshop=w)


def _funnel(a: str, b: str) -> dict:
    """{profile_id: values} for one date window (funnel_period custom read; pinned module: call only)."""
    if FUNNEL_HOOK:
        return FUNNEL_HOOK(a, b)
    import funnel_period as FP
    data = FP.build("custom", a, b)
    return {x.get("profile_id"): dict(x.get("values") or {}) for x in data.get("accounts") or [] if x.get("profile_id")}


def refresh(now=None, dry: bool = False, models: dict | None = None, ticks: dict | None = None, reads: dict | None = None) -> dict:
    """Read every open Reel-look / Profile version (at most MAX_WINDOWS funnel windows a run). A verdict is stored once."""
    from datetime import datetime, timezone
    now = now or datetime.now(timezone.utc)
    today = now.date().isoformat()
    if models is None:
        import models as M
        models = M.load()
    if ticks is None:
        try:
            ticks = json.loads((ROOT / "state" / "profile_setup.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            ticks = {}
    import market_workshop as MW
    store = load_store()
    out = {"read": [], "skipped": []}
    cache: dict = {}
    windows = 0

    def fun(a, b):
        nonlocal windows
        if (a, b) not in cache:
            if windows >= MAX_WINDOWS:
                return None
            windows += 1
            cache[(a, b)] = _funnel(a, b)
        return cache[(a, b)]

    for mid, m in sorted((models.get("models") or {}).items()):
        vers = ((m.get("workshop") or {}).get("persona_versions")) or []
        mst = store.setdefault("models", {}).setdefault(mid, {})
        prev_read = None
        for e in vers:
            row = mst.get(str(e.get("n"))) or {}
            if e.get("half") not in ("reel", "profile") or e.get("closed_at") or (row.get("read") or {}).get("verdict"):
                prev_read = (row.get("read") if (row.get("read") or {}).get("verdict") in ("pass", "fail") else prev_read)   # C-VD06
                continue
            from_days, per_acc = dict(row.get("from_days") or {}), {}
            for acc in e.get("accounts") or []:
                pid = acc.get("profile_id")
                fd = acc.get("from_day") or from_days.get(pid)
                if not fd and e["half"] == "profile":
                    fd = MW.profile_live_since(e, pid, (ticks or {}).get(mid))
                if fd:
                    from_days[pid] = fd
                win = window(dict(acc, from_day=fd), today)
                if not win:
                    continue
                f = fun(*win)
                if f is None:
                    out["skipped"].append(f"{mid} v{e.get('n')} {pid}: window cap")
                    continue
                per_acc[pid] = second_source(pid, win[0], win[1], f.get(pid) or {})
            if not per_acc:
                first = row.get("first_seen") or now.strftime("%Y-%m-%dT%H:%M:%SZ")
                if e["half"] == "reel" and _age_days(first, now) >= NO_RESULT_DAYS:   # C-VD06: the look try never got readings
                    why = (f"no result: no reading window opened in {NO_RESULT_DAYS} days (first seen {first[:10]}); voided, never a "
                           "fail and never one of her tries; the look may be tried again")
                    mst[str(e["n"])] = {**row, "from_days": from_days, "first_seen": first, "half": "reel",
                                        "read": _void({"judge": JUDGE_NAME["reel"], "n": 0}, why, now), "at": now.strftime("%Y-%m-%dT%H:%M:%SZ")}
                    out["read"].append({"model": mid, "version": e.get("n"), "verdict": NO_RESULT, "note": why})
                    continue
                out["skipped"].append(f"{mid} v{e.get('n')}: no window open yet")
                mst[str(e["n"])] = {**row, "from_days": from_days, "first_seen": first}
                continue
            vals = pool(e, per_acc)
            ids = list(per_acc)
            lo = min(from_days.get(p) for p in ids if from_days.get(p))
            r = read(e, vals, reels_read=int(_num(vals.get("posts")) or 0), sticker_taps=sticker_taps(ids, lo, today, reads))
            pace = fun((date.fromisoformat(today) - timedelta(days=PACE_DAYS)).isoformat(), today) or {}
            key = "reach" if e["half"] == "reel" else "profile_visits"
            per_week = sum(_num((pace.get(p) or {}).get(key)) or 0 for p in ids) / PACE_DAYS * 7
            exp = expected_verdict(e["half"], r.get("n") or 0, per_week, today) if not r.get("verdict") else None
            rec = {"read": r, "at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "from_days": from_days, "expected": exp, "half": e["half"],
                   "first_seen": row.get("first_seen") or now.strftime("%Y-%m-%dT%H:%M:%SZ")}
            if e["half"] == "reel" and not r.get("verdict"):   # C-VD06: readings that stop moving for 7 days close the try as no result
                cur_p = [int(r.get("n") or 0), int(_num(vals.get("posts")) or 0)]
                old = row.get("progress") or {}
                since = old.get("since") if old.get("have") == cur_p else now.strftime("%Y-%m-%dT%H:%M:%SZ")
                rec["progress"] = {"have": cur_p, "since": since}
                if _age_days(since, now) >= NO_RESULT_DAYS:
                    r = _void(r, f"no result: readings stuck at reach {cur_p[0]:,} and {cur_p[1]} Reels for {NO_RESULT_DAYS} days "
                                 f"(since {since[:10]}); voided, never a fail and never one of her tries; the look may be tried again", now)
                    rec.update(read=r, expected=None)
            if r.get("verdict") and r.get("verdict") != NO_RESULT:
                rec["outcome"] = compare(prev_read, r)
                prev_read = r
            mst[str(e["n"])] = rec
            out["read"].append({"model": mid, "version": e.get("n"), "verdict": r.get("verdict"), "note": r.get("note")})
        mst["guard"] = live_money_guard(mid, models, now) if not GUARD_HOOK else GUARD_HOOK(mid)
        mst["drop"] = drop_status([dict(e, read=(mst.get(str(e.get("n"))) or {}).get("read"), offer_held=e.get("half") == "reel")
                                   for e in vers if (mst.get(str(e.get("n"))) or {}).get("read", {}).get("verdict")], guard=mst["guard"])
    if not dry:
        store["at"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        _save_store(store)
    out["windows"] = windows
    return out


def main(argv=None) -> int:
    import argparse
    import sys
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="refresh", choices=["refresh", "show"])
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "show":
        print(json.dumps(load_store(), indent=1)[:4000])
        return 0
    print(json.dumps(refresh(dry=a.dry), indent=1))
    sys.stdout.flush()
    return 0



# ------------------------------------------------------------------ money guard (Owner answer 4, Vincent Nov 25)
# "we don't mess with a system if it produces money and is within North Stars": before a persona version starts and before any drop,
# money is checked first. Protected = this month's NET is on the R-POLARIS path to date, and/or her money fit (R-MONEY-FIT) passes.
# Protected -> iteration is optional, a drop is blocked; a low profile-visit rate alone never forces either.
# wrapup-1202 C-MN12: the path is the model's OWN monthly goal (state/models.json goal_month_usd; Vincent Nov 26: "4 models that each
# do 5k per months, we aim for 20k per months"), pro-rata to the day. It replaces the hard-coded R-POLARIS table ($2K Nov, $7K Dec ...).
# No goal on record = no path (never on path, never a guessed number).
PROTECTED = "Protected: making money on path"


def _goal(v):
    g = _num(v)
    return g if g is not None and g > 0 else None


def money_guard(net, month: str, day_share: float, money_verdict, month_target=None) -> dict:
    """Pure. net = the calendar-month NET so far (ICT, the Goals banner number); day_share = share of the month gone (0-1);
    money_verdict = R-MONEY-FIT verdict for her live position ("pass" / "fail" / None); month_target = her monthly goal
    (models.json goal_month_usd), the same every month, so it is next month's target too."""
    target = _goal(month_target)
    to_date = round(target * max(0.0, min(1.0, float(day_share or 0)))) if target else None
    n = _num(net)
    on_path = bool(target and n is not None and n >= to_date)
    fit = str(money_verdict or "") == "pass"
    notes = [f"NET {int(n):,} vs {to_date:,} on the path to date" if n is not None and to_date is not None else
             ("NET not read" if n is None else "no monthly goal on record for this model"),
             "money fit passes" if fit else ("money fit not read" if money_verdict is None else f"money fit: {money_verdict}")]
    prot = on_path or fit
    return {"protected": prot, "why": PROTECTED if prot else "", "on_path": on_path, "money_fit": fit, "net": n,
            "path_to_date": to_date, "month_target": target, "next_target": target, "month": str(month),
            "goal_source": "state/models.json goal_month_usd" if target else None, "note": "; ".join(notes)}


def money_fit_for(entry: dict | None, mf: dict | None) -> dict:
    """6b item 3: money fit is read per POSITION version (the chat app's fans of that position). A fit read under another position
    than the one this persona version ran under is not this version's: "not on record". A version saved before the link existed
    (no position_version) keeps the fit as read."""
    mf = mf or {}
    pv = (entry or {}).get("position_version")
    if pv and mf.get("pos") and str(mf.get("pos")) != str(pv):
        return {"verdict": "not on record", "pos": mf.get("pos"),
                "text": f"money fit on record is for another position version ({mf.get('pos')}); this version ran under {pv}"}
    return mf


def live_money_guard(model_id: str, models: dict | None = None, now=None) -> dict:
    """Live inputs: the business calendar-month NET counts for the first model (NET traces to accounts, not to a second model yet);
    her money fit from the chat app (pmf_ladder._money). judge-1203 part 4: unreadable = PROTECTED (fails closed), with the reason."""
    from datetime import datetime, timezone, timedelta
    import calendar
    now = now or datetime.now(timezone.utc)
    ict = now.astimezone(timezone(timedelta(hours=7)))
    month = ict.strftime("%Y-%m")
    share = ict.day / calendar.monthrange(ict.year, ict.month)[1]
    if models is None:
        import models as M
        models = M.load()
    m = (models.get("models") or {}).get(model_id) or {}
    net = None
    unreadable = []   # judge-1203 part 4: the money guard fails CLOSED: a money read that errors protects her (with the reason)
    if m.get("offer_source") == "business_state":
        try:
            import money_views as MV
            net = MV._net_month(now).get("net")
        except Exception as exc:  # noqa: BLE001
            net = None
            unreadable.append(f"NET ({type(exc).__name__})")
    verdict = None
    try:
        import pmf_ladder as PL
        mf = (PL._money(PL._flight("Vincent")) or {}).get(model_id) or {}
        vers = [e for e in ((m.get("workshop") or {}).get("persona_versions") or []) if isinstance(e, dict)]
        verdict = money_fit_for(vers[-1] if vers else None, mf).get("verdict")   # 6b item 3: this version's fans only
    except Exception as exc:  # noqa: BLE001
        verdict = None
        unreadable.append(f"money fit ({type(exc).__name__})")
    g = money_guard(net, month, share, verdict, month_target=m.get("goal_month_usd"))   # wrapup-1202 C-MN12: her own goal
    if unreadable:
        g.update(protected=True, why=PROTECTED + " (fails closed: could not read " + ", ".join(unreadable) + ")", unreadable=unreadable,
                 note=(g.get("note") or "") + "; could not read " + ", ".join(unreadable) + ": the guard holds")
    return g


# ------------------------------------------------------------------ Owner answers 5 + 6 (Vincent Nov 25): the look as a TEST ARM
# No account roles: every account runs main posting + Stage A side by side. The new Reel look runs as an arm on MAIN-POSTING Reels,
# alternating with the current look, on all accounts (default) or the accounts Vincent ticks (entry["arm"]). Stage A Reels wear the
# current look. Every Reel is stamped (state/look_stamps.json, one writer: arm_for) with its cluster and look version, so profile
# visits are read per Reel. Verdict (arm_verdict): V2 Reels vs V1 Reels in the SAME cluster; only Reels at US share 30%+ count
# ("it's a valid read if it's a 30% USR reel"); a Reel under 30% is left out and gets a CUE repair only (R-FIX-SIZE's cue step:
# +1 US cue per frame, the version's outfit and hair kept: a full USR repair would swap the variable under test); a version whose
# Reels keep missing 30% after the cue repair fails on USR. V2 wins only if its USR holds (at/above the line and not worse than V1)
# and its PVR beats V1 ("we are looking for good USR and PVR, not PVR alone"). Behind switch look_arm (rule R-PERSONA-TEST).
STAMPS = Path(os.environ.get("LOOK_STAMPS_FILE") or ROOT / "state" / "look_stamps.json")
USR_LINE = 30.0               # R-QUAL / R-STAGEA-ATTENTION / R-NEXT-CLUSTER: US share 30%
ARM_NEED = 6                  # GUESS: USR-held Reels per look (same clusters) before a verdict
REPAIR_FAIL_N = 3             # GUESS: cue-repaired Reels still under 30% that fail a version on USR
USR_TOLERANCE = 2.0           # GUESS: "not worse than V1" allows this many US-share points of noise
STAGE_A = ("stage_a", "stagea", "stage a")


def _models_live() -> dict:
    import models as M
    return M.load()


CUE_REPAIRS = Path(os.environ.get("CUE_REPAIRS_FILE") or ROOT / "state" / "cue_repairs.json")   # one writer: claim_cue_repair


def _switch(name: str) -> bool:
    try:
        import upstream_switches as US
        return bool(US.on(name))
    except Exception:  # noqa: BLE001
        return False


def _load_served() -> dict:
    try:
        d = json.loads(CUE_REPAIRS.read_text(encoding="utf-8"))
        return (d.get("served") or {}) if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _load_at() -> dict:
    try:
        d = json.loads(CUE_REPAIRS.read_text(encoding="utf-8"))
        return (d.get("at") or {}) if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def pick_repair(repairs: list, served: dict, arm: str, cluster) -> str | None:
    """Pure. Owner answer 8: the oldest listed cue repair of the same look arm and cluster that no Reel carries yet."""
    used = set(served or {})
    for r in repairs or []:
        if r.get("audit_id") and r["audit_id"] not in used and r.get("arm") == arm and r.get("cluster") in (None, cluster):
            return r["audit_id"]
    return None


RELEASE_DAYS = 7   # GUESS: a carrier Reel unread this long (rejected, failed, redone) is shown as stalled, never "running" forever


def repair_counts(repairs: list, served: dict, read_ids: set, at: dict | None = None, today: str | None = None) -> dict:
    """Pure. running = a Reel carries the repair and is not read yet; waiting_cap = listed, no Reel of that arm + cluster made yet
    (it rides on the next main-posting Reel inside the render caps, so it waits for the cap); stalled = carried RELEASE_DAYS+ ago and
    still unread (shown; nothing is launched again by itself)."""
    from datetime import date as _d
    srv, at = served or {}, at or {}
    t = _d.fromisoformat(today) if today else None
    run = stalled = 0
    for under, new in srv.items():
        if new in (read_ids or set()):
            continue
        a = str(at.get(under) or "")[:10]
        if t and a and (t - _d.fromisoformat(a)).days >= RELEASE_DAYS:
            stalled += 1
        else:
            run += 1
    return {"running": run, "waiting_cap": sum(1 for r in repairs or [] if r.get("audit_id") and r["audit_id"] not in srv), "stalled": stalled}


def claim_cue_repair(au: dict, repairs: list | None = None) -> str | None:
    """Owner answer 8 (switch repair_recipe_v2 <- R-FIX-SIZE value repair_recipe): the next MAIN-POSTING Reel of the same look arm +
    cluster carries one listed cue repair (scene and outfit kept, US cues made obvious). Once only per Reel (keyed by its audit id);
    no new spend path: it is the Reel that was being made anyway. Returns the repaired Reel's audit id, or None."""
    if not _switch("repair_recipe_v2"):
        return None
    import fcntl
    aid = str((au or {}).get("audit_id") or "")
    s = (_load_stamps().get("stamps") or {}).get(aid) or {}
    if not aid or not s or s.get("stage_a") or s.get("arm") not in ("new", "current"):
        return None
    CUE_REPAIRS.parent.mkdir(parents=True, exist_ok=True)
    with open(str(CUE_REPAIRS) + ".lock", "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        served = _load_served()
        old = next((u for u, n in served.items() if n == aid), None)
        if old:
            return old
        if repairs is None:
            m = (_models_live().get("models") or {}).get(s.get("model")) or {}
            repairs = (arm_tracker(s.get("model"), m) or {}).get("repairs") or []
        under = pick_repair(repairs, served, s.get("arm"), s.get("cluster"))
        if under:
            from datetime import datetime, timezone
            served[under] = aid
            at = _load_at()
            at[under] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            tmp = CUE_REPAIRS.with_suffix(".tmp")
            tmp.write_text(json.dumps({"served": served, "at": at}, indent=1), encoding="utf-8")
            os.replace(tmp, CUE_REPAIRS)
        return under


def _load_stamps() -> dict:
    try:
        d = json.loads(STAMPS.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _arm_open(m: dict, closed=()) -> tuple:
    """(open Reel-look version, the version before it) or (None, None). closed = version numbers closed as no result (C-VD06)."""
    vers = [v for v in ((m or {}).get("workshop") or {}).get("persona_versions") or [] if isinstance(v, dict)]
    for i in range(len(vers) - 1, 0, -1):
        e = vers[i]
        if e.get("half") == "reel" and not e.get("read") and not e.get("closed_at") and str(e.get("n")) not in set(closed or ()):
            return e, vers[i - 1]
        if e.get("half") == "reel":
            break
    return None, None


def arm_for(au: dict, models: dict | None = None, now=None) -> dict | None:
    """The look of ONE Reel (an audit of core/usr_frame) when switch look_arm is on: {version, arm new|current, fields}; stamped once."""
    try:
        import upstream_switches as US
        if not US.on("look_arm"):
            return None
    except Exception:  # noqa: BLE001
        return None
    import fcntl
    from datetime import datetime, timezone
    models = models if models is not None else _models_live()
    pid = str((au or {}).get("profile_id") or "")
    mid = ((models.get("accounts") or {}).get(pid) or {}).get("model")
    m = (models.get("models") or {}).get(mid) or {}
    new, cur = _arm_open(m, no_result_closed(mid))   # C-VD06: a try closed as no result is never stamped again
    if not new:
        return None
    try:   # ap1129 SLOT: several looks at once for a model with the slot plan on (switch off = the one-arm test below)
        import slot_plan as _SP
        if _SP.on(mid):
            return _arm_multi(au, m, mid, pid, now, _SP)
    except Exception:  # noqa: BLE001  the one-arm test runs
        pass
    ticked = new.get("arm")
    on_arm = (not ticked or ticked == "all" or pid in (ticked or []))
    STAMPS.parent.mkdir(parents=True, exist_ok=True)
    with open(str(STAMPS) + ".lock", "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = _load_stamps()
        st = d.setdefault("stamps", {})
        aid = str((au or {}).get("audit_id") or "")
        if aid and aid in st:
            s = st[aid]
            return {"version": s["version"], "arm": s["arm"], "fields": (new if s["arm"] == "new" else cur).get("fields") or {}}
        stage_a = str((au or {}).get("stage") or "").lower() in STAGE_A
        if stage_a or not on_arm:
            arm = "current"
        else:
            mine = [s for s in st.values() if s.get("profile_id") == pid and s.get("test_version") == new.get("n") and not s.get("stage_a")]
            n_new = sum(1 for s in mine if s.get("arm") == "new")
            arm = "new" if n_new <= len(mine) - n_new else "current"
        e = new if arm == "new" else cur
        if aid:
            st[aid] = {"profile_id": pid, "model": mid, "cluster": str((au or {}).get("cluster") or "").upper(), "test_id": au.get("test_id"),
                       "ec_id": au.get("ec_id"), "stage_a": stage_a, "version": e.get("n"), "arm": arm, "test_version": new.get("n"),
                       "at": (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")}
            tmp = STAMPS.with_name("." + STAMPS.name + ".tmp")
            tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
            os.chmod(tmp, 0o644)
            os.replace(tmp, STAMPS)
    return {"version": e.get("n"), "arm": arm, "fields": e.get("fields") or {}}


def _arms_open(m: dict) -> tuple:
    """ap1129 SLOT: ([open Reel-look versions, oldest first], the version before the first of them) or ([], None)."""
    vers = [v for v in ((m or {}).get("workshop") or {}).get("persona_versions") or [] if isinstance(v, dict)]
    open_ = [(i, v) for i, v in enumerate(vers) if i > 0 and v.get("half") == "reel" and not v.get("read") and not v.get("closed_at")]
    if not open_:
        return [], None
    return [v for _, v in open_], vers[open_[0][0] - 1]


def _arm_multi(au: dict, m: dict, mid, pid: str, now, SP) -> dict | None:
    """ap1129 SLOT: the look of ONE Reel when several looks run at once. Arms = slot_plan.arms_for(her production views per day,
    open looks); the current look is always an arm; Stage A Reels wear the current look. Balanced per account (fewest Reels first);
    a current-look Reel is stamped for the open version with the fewest current Reels on this account, so every version keeps its
    own comparison set (arm_tracker reads stamps per version). Stamped once per audit, as arm_for."""
    import fcntl
    from datetime import datetime, timezone
    opens, cur = _arms_open(m)
    if not opens:
        return None
    try:
        arm_names = list((SP.plan_for(mid) or {}).get("arms") or [])
    except Exception:  # noqa: BLE001
        arm_names = []
    if not arm_names:
        arm_names = ["current", f"v{opens[-1].get('n')}"]
    by_n = {f"v{v.get('n')}": v for v in opens}
    arm_names = [a for a in arm_names if a == "current" or a in by_n] or ["current"]
    STAMPS.parent.mkdir(parents=True, exist_ok=True)
    with open(str(STAMPS) + ".lock", "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = _load_stamps()
        st = d.setdefault("stamps", {})
        aid = str((au or {}).get("audit_id") or "")
        if aid and aid in st:
            s = st[aid]
            e = by_n.get(f"v{s.get('version')}") if s.get("arm") == "new" else cur
            return {"version": s["version"], "arm": s["arm"], "fields": (e or {}).get("fields") or {}}
        stage_a = str((au or {}).get("stage") or "").lower() in STAGE_A
        mine = [s for s in st.values() if s.get("profile_id") == pid and not s.get("stage_a")
                and s.get("test_version") in {v.get("n") for v in opens}]
        counts = {}
        for s in mine:
            k = "current" if s.get("arm") == "current" else f"v{s.get('version')}"
            counts[k] = counts.get(k, 0) + 1
        pick = "current" if stage_a else SP.arm_choice(counts, arm_names)
        if pick == "current":
            cur_n = {v.get("n"): sum(1 for s in mine if s.get("arm") == "current" and s.get("test_version") == v.get("n")) for v in opens}
            tv = min(cur_n, key=lambda n: (cur_n[n], -int(n or 0)))
            arm, e = "current", cur
        else:
            e = by_n[pick]
            arm, tv = "new", e.get("n")
        if aid:
            st[aid] = {"profile_id": pid, "model": mid, "cluster": str((au or {}).get("cluster") or "").upper(), "test_id": au.get("test_id"),
                       "ec_id": au.get("ec_id"), "stage_a": stage_a, "version": (e or {}).get("n"), "arm": arm, "test_version": tv,
                       "arms": arm_names, "at": (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")}
            tmp = STAMPS.with_name("." + STAMPS.name + ".tmp")
            tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
            os.chmod(tmp, 0o644)
            os.replace(tmp, STAMPS)
    return {"version": (e or {}).get("n"), "arm": arm, "fields": (e or {}).get("fields") or {}}


def arm_verdict(reels: list, line: float = USR_LINE, need: int = ARM_NEED) -> dict:
    """Pure. reels = [{arm new|current, cluster, us_pct, profile_visits, reach, cue_repaired?, audit_id?}] of ONE test version."""
    by = {"current": [], "new": []}
    for r in reels or []:
        if r.get("arm") in by and _num(r.get("us_pct")) is not None:
            by[r["arm"]].append(r)
    shared = {r.get("cluster") for r in by["current"]} & {r.get("cluster") for r in by["new"]}
    look, repairs = {}, []
    for arm, rs in by.items():
        held = [r for r in rs if float(r["us_pct"]) >= line]
        under = [r for r in rs if float(r["us_pct"]) < line]
        missed = [r for r in under if r.get("cue_repaired")]
        repairs += [{"audit_id": r.get("audit_id"), "arm": arm, "cluster": r.get("cluster"), "repair": "cue", "keeps": "outfit and hair"}
                    for r in under if not r.get("cue_repaired") and r.get("audit_id")]
        both = [r for r in held if r.get("cluster") in shared]
        # AUDIT_ENG fix 1 (Nov 30): a Reel with no visit number (or no reach) is left OUT of the visit rate and of the sample,
        # never counted as 0 visits on its reach; the left-out count is shown as no_visits.
        cmp_ = [r for r in both if _num(r.get("profile_visits")) is not None and _num(r.get("reach")) is not None]
        reach = sum(_num(r.get("reach")) for r in cmp_)
        pv = sum(_num(r.get("profile_visits")) for r in cmp_)
        look[arm] = {"reels": len(rs), "usr_held": len(held), "excluded": len(under), "repaired": sum(1 for r in rs if r.get("cue_repaired")),
                     "repaired_missed": len(missed), "compared": len(cmp_), "no_visits": len(both) - len(cmp_),
                     "pvr": round(pv / reach, 4) if reach else None,
                     "us_mean": round(sum(float(r["us_pct"]) for r in rs) / len(rs), 1) if rs else None}
    out = {"by_look": look, "repairs": repairs, "line": line, "verdict": None, "why": "", "note": "",
           "progress": {"have": min(look["current"]["compared"], look["new"]["compared"]), "need": need}}
    if look["new"]["repaired_missed"] >= REPAIR_FAIL_N:
        out.update(verdict="fail", why=f"{look['new']['repaired_missed']} Reels of the new look stayed under US {line:g}% after the cue repair: "
                                         "the look costs US share")
        return out
    if not shared:
        out["note"] = "no cluster ran in both looks yet (the verdict compares the same cluster)"
        return out
    if out["progress"]["have"] < need:
        out["note"] = f"not enough data: {out['progress']['have']} of {need} USR-held Reels per look in the same clusters"
        return out
    nu, cu = look["new"]["us_mean"], look["current"]["us_mean"]
    if nu is None or nu < line or (cu is not None and nu < cu - USR_TOLERANCE):
        out.update(verdict="fail", why=f"US share did not hold ({nu}% vs {cu}% on the current look, line {line:g}%): good USR and PVR, not PVR alone")
    elif (look["new"]["pvr"] or 0) > (look["current"]["pvr"] or 0):
        out.update(verdict="pass", why=f"US share held ({nu}%) and profile visits beat the current look ({look['new']['pvr']} vs {look['current']['pvr']})")
    else:
        out.update(verdict="fail", why=f"profile visits did not beat the current look ({look['new']['pvr']} vs {look['current']['pvr']})")
    return out


def _code(url) -> str:
    import re as _re
    m = _re.search(r"/(?:reel|p)/([A-Za-z0-9_-]+)", str(url or ""))
    return m.group(1) if m else ""


def arm_tracker(model_id: str, m: dict, stamps: dict | None = None, lineage: list | None = None, evidence: dict | None = None,
                today: str | None = None, need: int = ARM_NEED, served: dict | None = None, line: float = USR_LINE) -> dict | None:
    """The persona test tracker (Owner answer 5): the open Reel-look version's stamped main-posting Reels -> their Reel (lineage by
    concept + test) -> their current reading (state/usr_library.json evidence: US share, profile visits, reach; the Insights phone
    or Elle's manual read) -> arm_verdict, + an expected date from the stamping pace. None when no Reel-look version is open."""
    from datetime import date, datetime, timezone
    new, _cur = _arm_open(m, no_result_closed(model_id))   # C-VD06
    if not new:
        return None
    today = today or datetime.now(timezone.utc).date().isoformat()
    if stamps is None:
        stamps = _load_stamps()
    if lineage is None:
        try:
            lineage = json.loads((ROOT / "state" / "reel_lineage.json").read_text(encoding="utf-8")).get("records") or []
        except (OSError, ValueError):
            lineage = []
    if evidence is None:
        try:
            ev = (json.loads((ROOT / "state" / "usr_library.json").read_text(encoding="utf-8")).get("evidence") or {}).get("reels") or {}
        except (OSError, ValueError):
            ev = {}
        evidence = {_code(e.get("reel_url") or k): e for k, e in ev.items()}
    url_of = {(r.get("execution_concept_id"), r.get("test_id")): r.get("reel_url") for r in lineage or []}
    if served is None:
        served = _load_served()
    carriers = set((served or {}).values())   # Owner answer 8: Reels that carry a cue repair
    mine = [(aid, s) for aid, s in (stamps.get("stamps") or {}).items()
            if s.get("model") == model_id and s.get("test_version") == new.get("n") and not s.get("stage_a")]
    reels, waiting, batch = [], 0, []
    for aid, s in mine:
        e = evidence.get(_code(url_of.get((s.get("ec_id"), s.get("test_id")))))
        rs = [r for r in (e or {}).get("readings") or [] if r.get("us_pct") is not None and r.get("status", "current") == "current"]
        if s.get("arm") == "new":   # ap1128 J: the new look's batch (R-US-GATE excellent record, R-KPI-GUIDE visits per try)
            batch.append({"audit_id": aid, "test_id": s.get("test_id"), "account": (e or {}).get("profile_id"),
                          "cues": [str(c.get("cue")) for c in (e or {}).get("us_cues") or [] if isinstance(c, dict) and c.get("cue")],
                          "us_pct": rs[-1].get("us_pct") if rs else None,
                          "profile_visits": rs[-1].get("profile_visits") if rs else None,
                          "views": rs[-1].get("views") if rs else None,
                          "reach": rs[-1].get("reach") if rs else None})   # ap1129 TR: the try's reach (R-KPI-GUIDE subs rate)
        if not rs:
            waiting += 1
            reels.append({"arm": s.get("arm"), "cluster": s.get("cluster"), "us_pct": None, "audit_id": aid})
            continue
        r = rs[-1]
        reels.append({"arm": s.get("arm"), "cluster": s.get("cluster"), "us_pct": r.get("us_pct"), "profile_visits": r.get("profile_visits"),
                      "reach": r.get("reach"), "cue_repaired": bool(r.get("cue_repaired") or (e or {}).get("cue_repaired") or aid in carriers), "audit_id": aid})
    v = arm_verdict(reels, line, need)
    for arm in ("current", "new"):   # Reels stamped but not read yet are still Reels of the look
        v["by_look"][arm]["reels"] = sum(1 for r in reels if r["arm"] == arm)
    days = sorted(str(s.get("at") or "")[:10] for _, s in mine if s.get("at"))
    eta = None
    if days and not v.get("verdict"):
        span = max(1, (date.fromisoformat(today) - date.fromisoformat(days[0])).days)
        per_day = len(days) / span / 2            # two looks alternate: each look gets half the Reels
        left = max(0, need - v["progress"]["have"])
        eta = expected_verdict("reel", 0, 0, today) if per_day <= 0 else {
            "date": (date.fromisoformat(today) + timedelta(days=math.ceil(left / per_day) + 3)).isoformat(),   # + 72 h for the read
            "days": math.ceil(left / per_day) + 3}
    read_ids = {r["audit_id"] for r in reels if r.get("us_pct") is not None}
    return dict(v, version=new.get("n"), waiting_reads=waiting, eta=eta, repair_counts=repair_counts(v.get("repairs"), served, read_ids, _load_at(), today),
                batch=batch)


def _evidence_live() -> dict:
    try:
        ev = (json.loads((ROOT / "state" / "usr_library.json").read_text(encoding="utf-8")).get("evidence") or {}).get("reels") or {}
    except (OSError, ValueError):
        ev = {}
    return {_code(e.get("reel_url") or k): e for k, e in ev.items()}


def look_verdict(model_id: str, m: dict, line: float, need: int, wait_h: float, evidence: dict | None = None,
                 us_gate_lines: dict | None = None, **kw) -> dict | None:
    """ap1128 K (Task 2.3): the Look step's verdict for the hourly autopilot run. arm_tracker with the rule table's US line and
    sample (R-PERSONA-TEST usr_line / cell_need, passed in by the caller), counting only readings taken wait_h+ after the Reel was
    published (read_age_hours). No verdict without the full sample: the cue-repair early fail also waits for it. None = no look
    test is open. Display callers keep arm_tracker as it was."""
    if evidence is None:
        evidence = _evidence_live()
    aged = {}
    for code, e in (evidence or {}).items():
        rs = [r for r in (e or {}).get("readings") or [] if (_num(r.get("read_age_hours")) or 0) >= float(wait_h)]
        aged[code] = {**(e or {}), "readings": rs}
    tr = arm_tracker(model_id, m, evidence=aged, need=need, line=line, **kw)
    if tr and tr.get("verdict") and (tr.get("progress") or {}).get("have", 0) < need:
        tr = dict(tr, verdict=None, note=f"not enough data: {(tr.get('progress') or {}).get('have', 0)} of {need} Reels per look "
                                         f"read {wait_h:g} h+ in the same clusters (an early miss waits for the sample)", early=tr.get("why"))
    if tr and us_gate_lines is not None:
        tr = _look_us_gate(tr, us_gate_lines, need)
    return tr


# ------------------------------------------------------------------ ap1128 J: R-US-GATE (Vincent Nov 28: "we set it at 30% at least,
# below 30% is trash, 40%+ are excellent"). US share is a gate, not a persuasion lever: under the low line or unknown the batch is
# NOT judged (fix the US cues or the account first); from the low line up it is judged as normal on its own number (profile visits),
# never on US share; at the excellent line and up the verdict also records which cues and which account produced it. The caller
# passes the lines (autoloop.us_gate_lines) only while the rule is in force, so with no lines every verdict is as before.
US_GATE_NEXT = "fix the US cues or the account first"


def us_gate(us, lines: dict | None) -> dict:
    """Pure. us = the batch's US share in % (None = unknown); lines = {"low": 30, "excellent": 40} from the rule table, or
    {"why": ...} when the rule is in force but its numbers cannot be read (= not judged, hold)."""
    n = _num(us)
    lines = lines or {}
    if lines.get("why") or lines.get("low") is None or lines.get("excellent") is None:
        return {"judged": False, "status": "unreadable", "us": n, "next": "hold",
                "reason": f"the US gate's lines cannot be read ({lines.get('why') or 'no lines'})"}
    lo, ex = float(lines["low"]), float(lines["excellent"])
    if n is None:
        return {"judged": False, "status": "unknown", "us": None, "next": US_GATE_NEXT, "reason": "US share unknown"}
    if n < lo:
        return {"judged": False, "status": "too_low", "us": n, "next": US_GATE_NEXT, "reason": f"US share too low ({n:g}%, under {lo:g}%)"}
    st = "excellent" if n >= ex else "ok"
    return {"judged": True, "status": st, "us": n, "next": "", "reason": f"US share {n:g}% ({'excellent' if st == 'excellent' else 'OK'})"}


def look_try_count(tr: dict | None, field: str) -> tuple:
    """(sum of `field` over this look try, partial): the new look's read Reels only. A read Reel with no count makes it partial (the
    known sum is then a floor); no known count at all = None. Unknown is never 0 (R-KPI-GUIDE sample and hold limit)."""
    batch = [b for b in (tr or {}).get("batch") or [] if b.get("us_pct") is not None]
    vals = [b.get(field) for b in batch]
    known = [float(x) for x in vals if _num(x) is not None]
    return (sum(known) if known else None), len(known) < len(vals)


def _look_us_gate(tr: dict, lines: dict, need: int) -> dict:
    """The Look verdict under R-US-GATE. The batch = the new look's Reels read at the rule's age (by_look new us_mean). Gate shut =
    not judged. Gate open = judged on profile visits per reach against the current look in the same clusters (the full sample still
    needed), never on US share (no 'US share did not hold' fail, no early cue-repair fail). try_visits = the new look's profile visits
    on this try (the known ones; None when none is known, try_visits_partial when some are unknown: unknown is never 0)."""
    look = tr.get("by_look") or {}
    new, cur = look.get("new") or {}, look.get("current") or {}
    g = us_gate(new.get("us_mean"), lines)
    batch = [b for b in tr.get("batch") or [] if b.get("us_pct") is not None]
    tv, part = look_try_count(tr, "profile_visits")
    tw, wpart = look_try_count(tr, "views")
    tr = dict(tr, try_visits=tv, try_visits_partial=part, try_views=tw, try_views_partial=wpart)
    if not g["judged"]:
        return dict(tr, verdict=None, why="", us_gate=g, early=tr.get("early") or tr.get("why") or None,
                    note=f"not judged: {g['reason']}; next: {g['next']}")
    if g["status"] == "excellent":
        g = dict(g, cues=sorted({c for b in batch for c in b.get("cues") or []}),
                 accounts=sorted({b["account"] for b in batch if b.get("account")}))
    have = (tr.get("progress") or {}).get("have", 0)
    if have < need or new.get("pvr") is None or cur.get("pvr") is None:
        return dict(tr, verdict=None, why="", us_gate=g,
                    note=tr.get("note") or f"not enough data: {have} of {need} Reels per look in the same clusters")
    if (new.get("pvr") or 0) > (cur.get("pvr") or 0):
        return dict(tr, verdict="pass", us_gate=g, note="",
                    why=f"profile visits beat the current look ({new['pvr']} vs {cur['pvr']}); {g['reason']}")
    return dict(tr, verdict="fail", us_gate=g, note="",
                why=f"profile visits did not beat the current look ({new['pvr']} vs {cur['pvr']}); {g['reason']}")


GUARD_WHY = None   # AUDIT_ENG fixes3 #1 (Nov 30): why the money guard holds when its switch could not be read (None = it was read)


def guard_on() -> bool:
    """The money guard acts once its rule R-MONEY-GUARD is live (Monday window); until then it is shown, never applied.
    AUDIT_ENG fixes3 #1 (Nov 30): a switch that cannot be read HOLDS (True: no forced iteration, no drop while money is on path), with GUARD_WHY."""
    global GUARD_WHY
    GUARD_WHY = None
    try:
        import upstream_switches as US
        return US.on_strict("money_guard")
    except Exception as exc:  # noqa: BLE001  unreadable = the guard holds, with the reason
        GUARD_WHY = f"the money guard switch (rule table) could not be read ({type(exc).__name__}: {str(exc)[:100]}), so the guard holds"
        return True


# ------------------------------------------------------------------ diagnosis grid (Vincent Nov 25, on the model sheet)
CELL_NEED = 9          # TARGET: USR-held Reels read 72 h+ per cell (the R-PROD 9-Reel window)
PV_LINE = 0.025        # R-FIT-LADDER gate 2 target: profile visits 2.5% of reach (judge-1203: the band in fit_ladder decides)
import fit_ladder as FL  # noqa: E402  judge-1203 part 3: the visits band + the 3,000-reach floor
MIN_CLUSTERS = 2       # R-FIT-LADDER gate 2: 2 confirmed clusters


def diag_grid(reels: list, line: float = USR_LINE) -> dict:
    """Pure. reels = [{cluster, version, us_pct, reach, profile_visits, read_72h}] -> {cluster: {version: cell}}; a cell counts only
    Reels at US share 30%+ read 72 h+; PVR = their profile visits / their reach."""
    g: dict = {}
    for r in reels or []:
        c = g.setdefault(str(r.get("cluster") or "").upper(), {}).setdefault(r.get("version"), {"n": 0, "excluded": 0, "waiting": 0, "_pv": 0.0, "_reach": 0.0})
        us = _num(r.get("us_pct"))
        pv_r, reach_r = _num(r.get("profile_visits")), _num(r.get("reach"))
        if us is None or us < line:
            c["excluded"] += 1
        elif not r.get("read_72h"):
            c["waiting"] += 1
        elif pv_r is None or reach_r is None:
            c["no_visits"] = c.get("no_visits", 0) + 1     # AUDIT_ENG fix 1: no visit number = left out of the rate and of n (never 0)
        else:
            c["n"] += 1
            c["_pv"] += pv_r
            c["_reach"] += reach_r
    for row in g.values():
        for c in row.values():
            pv, reach = c.pop("_pv"), c.pop("_reach")
            c["pvr"] = round(pv / reach, 4) if reach else None
            c["reach"] = reach
            # judge-1203 part 3: a vertical read counts only with 3,000+ reach (Vincent's "ok", Dec 3), besides its 9 Reels
            c["enough"] = c["n"] >= CELL_NEED and reach >= FL.MIN_READ_REACH
            c["need"] = CELL_NEED
            c["band"] = FL.visits_band(100 * c["pvr"] if c["pvr"] is not None else None, reach)["band"]
    return g


def diagnose(grid: dict, versions: list, guard: dict | None = None, n_drop: int | None = None, held=None) -> dict:
    """verdicts5 change 6 (Vincent 2026-12-01 "Aight implement the fix"): held = the verticals core/pos_confirm says held in Production
    for this model (diag_live passes them). A vertical counts toward POS fit (R-FIT-LADDER gate 2: 2 confirmed verticals, profile visits
    2.5%+) only when it held; the others are left out of every verdict and named in "not_counted". held None = every vertical counts."""
    if held is None:
        return _diagnose(grid, versions, guard, n_drop)
    keep = {str(c).upper() for c in held}
    left = sorted(c for c in grid if str(c).upper() not in keep)
    g = {c: row for c, row in grid.items() if str(c).upper() in keep}
    if left and not g:
        return {"verdict": "wait", "why": f"no vertical counts yet: {', '.join(left)} did not hold in Production or is not read yet "
                "(R-POS-CONFIRM: a vertical counts toward POS fit only once its first 9 Production Reels held)",
                "action": "get a vertical that holds in Production", "not_counted": left}
    out = _diagnose(g, versions, guard, n_drop)
    return {**out, "not_counted": left} if left else out


def _held_verticals(model_id: str) -> tuple:
    """(held verticals, error) from core/pos_confirm for this model. Unreadable = (empty, why): nothing counts, so the diagnosis waits."""
    try:
        import pos_confirm as PC
        return set(PC.held_for(model_id)), None
    except Exception as exc:  # noqa: BLE001
        return set(), f"the Production check (pos_confirm) could not be read ({type(exc).__name__})"


def _band(cell: dict) -> str:
    return FL.visits_band(100 * cell["pvr"] if cell.get("pvr") is not None else None, cell.get("reach"))["band"]


def _low(cell: dict) -> bool:
    """judge-1203 part 3: low = the problem band (under 1.5% of reach on a counted read)."""
    return _band(cell) == "problem"


def _diagnose(grid: dict, versions: list, guard: dict | None = None, n_drop: int | None = None) -> dict:
    """Pure. The verdict, in order: wait (not enough proof) -> cluster (swap the low one) -> look (next version, same clusters) ->
    drop (face / body; every version up to the setting low) unless the money guard protects her."""
    n_drop = n_drop or versions_before_drop()
    vs = [v for v in versions or [] if any(v in row for row in grid.values())]
    if not vs:
        return {"verdict": "wait", "why": "no USR-held Reels read yet", "action": "get a 2nd cluster into main posting"}
    cur = vs[-1]
    needed = {c: row[cur] for c, row in grid.items() if cur in row}
    short = sorted(c for c, cell in needed.items() if not cell["enough"])
    measured = {c: cell for c, cell in needed.items() if cell["enough"]}
    if short:
        return {"verdict": "wait", "why": f"not enough proof: {', '.join(short)} under {CELL_NEED} USR-held Reels read 72 h+ "
                f"or under {FL.MIN_READ_REACH:,} reach", "action": "wait", "version": cur}
    if len(measured) < MIN_CLUSTERS:
        return {"verdict": "wait", "why": f"only {len(measured)} cluster measured (R-FIT-LADDER: 2 confirmed clusters)",
                "action": "get a 2nd cluster into main posting", "version": cur}
    # judge-1203 part 3 (Vincent Dec 3): the band, not a hard 2.5%. Only "problem" (under 1.5%) is low and triggers the persona visits
    # test; 1.5-2% is watched (no action); about 2%+ fits.
    low = sorted(c for c, cell in measured.items() if _low(cell))
    if not low:
        watch = sorted(c for c, cell in measured.items() if _band(cell) == "watch")
        if watch:
            return {"verdict": "watch", "why": f"{', '.join(watch)} in the watch band (1.5-2% of reach); none under 1.5%",
                    "action": "keep the look and keep reading", "watch": watch, "version": cur}
        return {"verdict": "fits", "why": f"every measured cluster at {FL.VISIT_BAND['fine']:g}%+ on this look (target "
                f"{FL.VISIT_BAND['target']:g}%)", "action": "keep the look", "version": cur}
    if len(low) < len(measured):
        return {"verdict": "cluster", "why": "the same look reaches the line on another cluster: these clusters do not fit her",
                "action": "swap the low cluster", "swap": low, "version": cur}
    tried = [v for v in vs if all(v in row and row[v]["enough"] and _low(row[v]) for row in grid.values() if v in row)]
    try:
        free = first_look_free()   # ap1129 TR change 3: R-PERSONA-ONE's tries come after her first look
    except Exception as exc:  # noqa: BLE001  AUDIT_ENG fixes3 #1 (Nov 30): R-PERSONA-ONE unreadable = the diagnosis holds, never "drop" by default
        return {"verdict": "wait", "why": f"the rule table could not be read ({type(exc).__name__}): R-PERSONA-ONE's try count is "
                "unknown, so this diagnosis holds", "action": "wait", "version": cur}
    counted = [v for v in tried if v != FIRST_LOOK_VERSION] if free else tried
    if len(counted) >= n_drop:
        why = (f"every measured cluster under {FL.VISIT_BAND['watch']:g}% on {len(tried)} looks (setting {n_drop}): the face / body does not pull" if not free
               else f"every measured cluster under {FL.VISIT_BAND['watch']:g}% on {len(tried)} looks: {len(counted)} persona tries after her first look "
                    f"(R-PERSONA-ONE, setting {n_drop}) all failed: the face / body does not pull")
        if (guard or {}).get("protected") and guard_on():
            return {"verdict": "protected", "why": guard.get("why") or "Protected: making money on path", "rule_met": "drop", "rule_why": why,
                    "action": "keep her (money on path); iteration optional", "version": cur}
        return {"verdict": "drop", "why": why, "action": "drop her: new model", "version": cur}
    out = {"verdict": "look", "why": f"every measured cluster under {FL.VISIT_BAND['watch']:g}% on this look", "action": "next look version on the same clusters",
           "version": cur, "looks_tried": len(tried), "before_drop": n_drop}
    if free:
        out["tries_failed"] = len(counted)   # ap1129 TR: tries after her first look (R-PERSONA-ONE)
    return out


def diag_live(model_id: str, m: dict, accounts: list, main: set, lineage: list | None = None, evidence: dict | None = None,
              today: str | None = None, guard: dict | None = None, held=None) -> dict:
    """The grid from live records: her Reels (state/reel_lineage.json) on her accounts and main-posting clusters, each in the look
    version her account wore on its post day (version_at), with its current reading (state/usr_library.json evidence: US share,
    profile visits, reach; the Insights phone or Elle's manual read). Read 72 h+ = posted 3+ days before today."""
    from datetime import date, datetime, timezone, timedelta as _td
    today = today or datetime.now(timezone.utc).date().isoformat()
    if lineage is None:
        try:
            lineage = json.loads((ROOT / "state" / "reel_lineage.json").read_text(encoding="utf-8")).get("records") or []
        except (OSError, ValueError):
            lineage = []
    if evidence is None:
        try:
            ev = (json.loads((ROOT / "state" / "usr_library.json").read_text(encoding="utf-8")).get("evidence") or {}).get("reels") or {}
        except (OSError, ValueError):
            ev = {}
        evidence = {_code(e.get("reel_url") or k): e for k, e in ev.items()}
    cut = (date.fromisoformat(today) - _td(days=3)).isoformat()
    main = {str(c).upper() for c in main or ()}
    reels = []
    for r in lineage or []:
        c = str(r.get("strategy_cluster_id") or "").upper()
        if r.get("profile_id") not in accounts or c not in main:
            continue
        day = str(r.get("published_at") or "")[:10]
        v = version_at(m, r.get("profile_id"), day).get("persona_version") or 1
        rs = [x for x in ((evidence.get(_code(r.get("reel_url"))) or {}).get("readings") or [])
              if x.get("us_pct") is not None and x.get("status", "current") == "current"]
        x = rs[-1] if rs else {}
        reels.append({"cluster": c, "version": v, "us_pct": x.get("us_pct"), "reach": x.get("reach"), "profile_visits": x.get("profile_visits"),
                      "read_72h": bool(day) and day <= cut})
    grid = diag_grid(reels)
    versions = sorted({v for row in grid.values() for v in row})
    held_err = None
    if held is None:   # verdicts5 change 6: only verticals that held in Production (core/pos_confirm) count toward POS fit
        held, held_err = _held_verticals(model_id)
    diag = diagnose(grid, versions, guard, held=held)
    if held_err:
        diag = {**diag, "held_error": held_err}
    return {"grid": grid, "versions": versions, "diagnosis": diag, "held": sorted(held)}


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(ROOT / "core"))
    raise SystemExit(main())
