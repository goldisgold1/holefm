"""test_close (AUDIT_ENG fixes3 #3, Nov 30): three missing links between a test's verdict and its life, each behind its own setting
in state/upstream.json "settings" (absent or anything but true = OFF = exactly as before). The test flow and the verdict bars are the
owner's: nothing here issues, changes or closes a verdict while its setting is off; would() says what each would do today.

  verdict_writes_end   (a) a final verdict written by the autoloop (autoloop._decide) also writes the test's end date, so a decided
                           test stops counting as running for readers that look at "end" (ready_check, production_verdicts).
  open_needs_stock     (b) the hourly card maker (auto_tests) does not open a Stage A on a vertical with fewer usable sources than
                           the R-BANK-GATE stock bar (value "usable", 18 today; state/source_supply.json clusters[<id>].usable).
  noresult_when_short  (c) a Stage A family test still short of Reels past its written time closes as NO RESULT (R-NORESULT) instead
                           of asking the Producer for Reels forever. simfix-1202 (Dec 2, SIM-1): written time = its clock start + the
                           "short of Reels" limit (number setting stagea_short_days, default 10 days, a GUESS). The old time (start +
                           3 posting days + 48 h + 12 h = 5.5 days) counted no making or review time, so tests voided themselves while
                           the Producer was still making their Reels. The read itself stays 48 h after the last Reel (autoloop). The
                           close says "Reels never made: Making" and stores its owner (Making) on the decision, never the vertical.
                           fix1201 (Dec 1): a carousel one-post test (Stage A or its repair) with NO post closes the same way past its
                           written run time = carousel_flow's own clock (start + 2 prep + 1 post day + 7-day read + R-CAROUSEL-NORESULT
                           12 h). Once a post is up, carousel_flow's read clock judges it, as before.
  fix1201 the value    a no-result close is stored as NO_RESULT (its own value, never FAIL) by write_no_result (state's locked writer:
                       reel_schedule.save_read is pinned and takes only PASS / FAIL on a Stage A test, and only Reel tests).
                       backfill_ends() is the one-off for verdicts written before verdict_writes_end (end = the verdict's own date).
  reach_floor_close    (d) simfix-1202 (Dec 2, SIM-2): a Stage A family batch with every Reel posted and read whose combined reach is still
                           under its floor (R-STAGEA 3,000) once its last Reel is N days old (number setting stagea_reach_wait_days,
                           default 7) closes as an attention FAIL and the vertical swaps (autoloop parks it like any attention fail,
                           R-STAGEA-SWAP). Before, it waited for reach forever (AWAIT_REACH) and blocked the account's test slot.

Pure functions take every input as an argument; *_on() read the setting; would() is read-only."""
from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
SETTINGS = ("verdict_writes_end", "open_needs_stock", "noresult_when_short", "reach_floor_close")
FINAL = {"PASS", "FAIL", "REPLACE", "QUALIFY", "PARK", "NO_RESULT"}   # verdict values that end a test (V2 / repairs do not)
ENDS_STAGES = ("stage_a", "usr_repair", "pvr_repair", "account_qualification")   # a Production window verdict never ends its test
STAGE_A = ("stage_a", "usr_repair", "pvr_repair")
DEFAULT_STOCK = 18      # R-BANK-GATE value "usable" when the rule cannot be read (the same default ready_check uses)
DEFAULT_PER_DAY = 2     # Reels a day for one Stage A test when R-POST-CAP cannot be read (R-PACE: 2 a day per vertical)
DEFAULT_READ_H = 48     # R-STAGEA: read 48 h after the last Reel
DEFAULT_GRACE_H = 12    # R-NORESULT value
NO_RESULT = "NO_RESULT"   # fix1201: no result is its own value: never counted as a pass or a fail by any reader
CAROUSEL_ONE_POST = ("stage_a", "usr_repair")   # carousel one-post tests (carousel_flow kinds stage_a / usr_repair)
SHORT_DAYS = "stagea_short_days"   # simfix-1202 SIM-1: days a Stage A family test may stay short of Reels (number setting)
DEFAULT_SHORT_DAYS = 10.0          # GUESS (decided Dec 2 under Vincent's delegation); the sim's measured making + review time sets it
REACH_WAIT_DAYS = "stagea_reach_wait_days"   # simfix-1202 SIM-2: days after the last Reel before an under-floor batch closes
DEFAULT_REACH_WAIT_DAYS = 7.0      # decided Dec 2 (a setting)
MISS_OWNER = "Making"              # SIM-1: who owns a test that never got its Reels (the Producer / Making), never the vertical


def _load(p: Path, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def on(name: str, state_dir: Path | None = None) -> bool:
    d = _load((state_dir or STATE) / "upstream.json", {}) or {}
    return ((d.get("settings") or {}) if isinstance(d, dict) else {}).get(name) is True


SETTING_MAX_DAYS = 365   # simfix-1202: a day setting above this (or Infinity) is a typo, never a clock: the default applies


def setting_num(name: str, default: float, state_dir: Path | None = None) -> float:
    """simfix-1202: a number setting in state/upstream.json "settings". Absent, not a number, a true/false, not above 0, not finite or
    above SETTING_MAX_DAYS = the default."""
    d = _load((state_dir or STATE) / "upstream.json", {}) or {}
    v = ((d.get("settings") or {}) if isinstance(d, dict) else {}).get(name)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not 0 < v <= SETTING_MAX_DAYS:
        return float(default)
    return float(v)


def _ts(v) -> datetime | None:
    """A stored time as UTC (simfix-1202: converted, so every "UTC" label is true); a time without a zone is read as UTC."""
    if not v:
        return None
    try:
        t = datetime.fromisoformat(str(v).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


# ---- (a) the end date written with a verdict
def end_for(camp: dict, value: str, now: datetime) -> str | None:
    """Pure. The end date (YYYY-MM-DD, UTC) a verdict writes on its test, or None (not a final verdict, not a test this ends,
    or the test already has an end)."""
    if not isinstance(camp, dict) or camp.get("end") or str(value or "").upper() not in FINAL or camp.get("ofm_stage") not in ENDS_STAGES:
        return None
    return now.astimezone(timezone.utc).strftime("%Y-%m-%d")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def write_end(test_id: str, value: str, now: datetime | None = None, S=None) -> str | None:
    """(a) live hook, called by autoloop._decide right after the verdict is saved. Setting off = nothing. Returns the date written."""
    if not on("verdict_writes_end"):
        return None
    if S is None:
        import state as S
    camp = S.get_campaign(test_id) or {}
    e = end_for(camp, value, now or _now())
    if e:   # state.upsert_campaign merges; a test with a management history must carry it unchanged (its own stale-write guard)
        S.upsert_campaign({"id": test_id, "end": e, **({"management_history": camp["management_history"]} if camp.get("management_history") else {})})
    return e


def open_refusal(cluster_id: str | None) -> str | None:
    """(b) live hook for auto_tests: why this Stage A must not open (setting on only); None = open as before."""
    if not on("open_needs_stock"):
        return None
    why = stock_refusal_live(cluster_id)
    return f"not opened: {why} (setting open_needs_stock)" if why else None


# ---- (b) refuse to open a Stage A under its stock bar
def stock_bar(rule_value: dict | None) -> int:
    try:
        return int((rule_value or {}).get("usable") or DEFAULT_STOCK)
    except (TypeError, ValueError):
        return DEFAULT_STOCK


def stock_refusal(cluster_id: str | None, supply: dict | None, bar: int) -> str | None:
    """Pure. Why a Stage A on this vertical would not open (None = it has the stock). Unknown stock refuses (never a guess)."""
    if not cluster_id:
        return None
    row = ((supply or {}).get("clusters") or {}).get(str(cluster_id).upper())
    usable = (row or {}).get("usable") if isinstance(row, dict) else None
    if usable is None:
        return f"{cluster_id} has no usable-source count in source_supply.json (stock unknown; the stock bar is {bar})"
    if int(usable) < bar:
        return f"{cluster_id} has {int(usable)} usable sources, under the stock bar of {bar} (R-BANK-GATE)"
    return None


def stock_refusal_live(cluster_id: str | None) -> str | None:
    try:
        import upstream_switches as US
        rv = US.rule_value("R-BANK-GATE")
    except Exception:  # noqa: BLE001  the default bar is the rule's own number today
        rv = None
    return stock_refusal(cluster_id, _load(STATE / "source_supply.json", {}), stock_bar(rv))


# ---- (c) the no-result rule for a test short of Reels
def clock_start(camp: dict) -> datetime | None:
    """simfix-1202: when a test's own clock starts: the later of its start day and its creation time (a test planned to start later is
    not charged for the days before; a bare start day is not charged for the hours before it was made). A creation time without a zone
    is read as UTC (the server writes it in CET: at most 1 h later, never earlier). None = neither on record."""
    ts = [t for t in (_ts(camp.get("start")), _ts(camp.get("created") or camp.get("created_at"))) if t is not None]
    return max(ts) if ts else None


def written_due(camp: dict, days: float) -> datetime | None:
    """Pure. simfix-1202 (SIM-1): when R-NORESULT fires for a Stage A family test still short of Reels: its clock start + the
    "short of Reels" limit in days. The read itself (48 h after the last Reel) is not this clock. None = no start or no Reel design on
    record (never guessed)."""
    start = clock_start(camp)
    n = (camp.get("test_design") or {}).get("reels") or camp.get("target_reel_count")
    try:
        n, days = int(n), float(days)
    except (TypeError, ValueError):
        return None
    if start is None or n <= 0 or days <= 0:
        return None
    return start + timedelta(days=days)


def _rule_numbers() -> tuple:
    try:
        import upstream_switches as US
        import re
        t = US._cached(("rules", str(US.RULES)), lambda: US._read(US.RULES)) or {}
        rules = {r.get("id"): r for r in t.get("rules") or [] if isinstance(r, dict)}
        cap = (rules.get("R-POST-CAP") or {}).get("value")
        per_day = min(int(cap), DEFAULT_PER_DAY) if cap else DEFAULT_PER_DAY   # one test gets at most 2 a day (R-PACE per vertical)
        m = re.search(r"read (\d+) h after the last Reel", str((rules.get("R-STAGEA") or {}).get("text") or ""))
        read_h = int(m.group(1)) if m else DEFAULT_READ_H
        grace = (rules.get("R-NORESULT") or {}).get("value")
        return per_day, read_h, float(grace) if grace is not None else DEFAULT_GRACE_H
    except Exception:  # noqa: BLE001  the rules' own numbers today
        return DEFAULT_PER_DAY, DEFAULT_READ_H, DEFAULT_GRACE_H


def short_past_due(camp: dict, now: datetime, made: int | None = None) -> tuple:
    """(past due?, due datetime or None, why) for a Stage A family reel test short of Reels. Past due = "Reels never made": Making
    owns the miss (MISS_OWNER), never the vertical. made = its Reels posted, sent or made and waiting for their posting slot
    (reels_made): a test whose Reels are all made is never closed this way. None = not counted: the clock alone answers here (would()
    previews); the hourly close never acts on an uncounted test (autoloop holds it and says so)."""
    days = setting_num(SHORT_DAYS, DEFAULT_SHORT_DAYS)
    read_h = _rule_numbers()[1]
    due = written_due(camp, days)
    if due is None:
        return False, None, "no start date or no Reel design on record"
    rule = (f"start + {days:g} days to get its Reels, due {due:%Y-%m-%d %H:%M} UTC; the read itself is {read_h:.0f} h after its last "
            "Reel")
    want = _design_reels(camp)
    if made is not None and want and made >= want:
        return False, due, f"its Reels are made ({made} of {want} posted, sent or waiting for their posting slot): not short ({rule})"
    if now < due:
        return False, due, f"short of Reels, not past its written time yet ({rule})"
    have = f"{made} of {want} Reels made" if made is not None else "its made Reels could not be counted"
    return True, due, (f"Reels never made: {MISS_OWNER}. Short of Reels ({have}) {((now - due).total_seconds() / 3600):.0f} h past its "
                       f"written time ({rule})")


def _design_reels(camp: dict) -> int:
    try:
        return int((camp.get("test_design") or {}).get("reels") or camp.get("target_reel_count") or 0)
    except (TypeError, ValueError):
        return 0


def reels_made(camp: dict) -> int | None:
    """simfix-1202 SIM-1: the Reels a test has: published + sent (next_test.sample_coverage, the one count of a test's sample) + made
    and waiting for their posting slot (ready_rvs over its own cards, minus those held or rejected in Review). A review queue that
    cannot be read holds nothing back (autopost's own rule). Read-only. None = the sample or the cards could not be read (a missing or
    broken post queue or card store is never counted as zero: sample_coverage and the card reader would read those as empty)."""
    try:
        import next_test as NT
        import reel_workspace as RW
        for p in (NT.ROOT / "state" / "reel_posts.json", RW.CARDS):
            json.loads(Path(p).read_text(encoding="utf-8"))
        cov = NT.sample_coverage(camp)
        try:
            import review_queue as RQ
            held = RQ.autopost_view()[0]
        except Exception:  # noqa: BLE001  the review queue never stops posting, so it never hides a made Reel either
            held = {}
        counted = set(cov.get("published_rvs") or []) | set(cov.get("scheduled_rvs") or [])
        return int(cov["published"]) + int(cov["scheduled"]) + len(ready_rvs(camp.get("id"), RW._read()["cards"], held, counted))
    except Exception:  # noqa: BLE001  said in the close's basis ("could not be counted"), never a guess
        return None


def ready_rvs(test_id: str, cards: list, held: dict, counted: set) -> list:
    """Pure. simfix-1202: the RVs of this test that are made and waiting for their posting slot: a finished output on a card assigned to
    this test only (autopost posts nothing else), not posted, not failed at its check, not held or rejected in Review (held), and not
    already counted as published or sent (counted)."""
    out = []
    for c in cards or []:
        work = (c.get("workspace") or {}) if isinstance(c, dict) else {}
        tids = {a.get("test_id") for a in work.get("test_assignments") or [] if isinstance(a, dict) and a.get("test_id")}
        if tids != {test_id} or work.get("archived_at") or work.get("deleted_at"):
            continue
        for v in c.get("variants") or []:
            rv = v.get("id") if isinstance(v, dict) else None
            if (rv and v.get("output") and not v.get("published_url") and v.get("qa_status") != "failed"
                    and rv not in (held or {}) and rv not in (counted or set())):
                out.append(rv)
    return sorted(set(out))


# ---- (d) simfix-1202 SIM-2: a batch that never reaches its reach floor
def last_post_at(rows: list) -> datetime | None:
    """The newest publication time of a test's read rows (removed Reels left out). None = nothing posted."""
    ts = [_ts(r.get("published_at")) for r in rows or [] if isinstance(r, dict) and r.get("status") != "removed"]
    ts = [t for t in ts if t is not None]
    return max(ts) if ts else None


def reach_floor_due(last_post: datetime | None, combined_reach, floor, now: datetime, wait_days: float,
                    read_h: float = DEFAULT_READ_H) -> tuple:
    """Pure. (past?, due datetime or None, why) for a Stage A family batch whose Reels are all posted and read. Past = its combined
    reach is under the floor and its last Reel is wait_days old (never before its own read_h read): a batch that never reaches the
    reach floor did not win attention, so it closes as an attention FAIL and the vertical swaps (R-STAGEA, R-STAGEA-SWAP).
    Nothing posted, an unread reach or no floor = never past (never a guess)."""
    try:
        reach, floor = float(combined_reach), float(floor)
    except (TypeError, ValueError):
        return False, None, "combined reach or its floor is not read"
    if last_post is None:
        return False, None, "no Reel posted"
    if reach >= floor:
        return False, None, f"combined reach {reach:,.0f} meets the {floor:,.0f} floor"
    wait_h = max(float(read_h), float(wait_days) * 24)
    due = last_post + timedelta(hours=wait_h)
    if now < due:
        return False, due, (f"combined reach {reach:,.0f} under the {floor:,.0f} floor; it closes {due:%Y-%m-%d %H:%M} UTC, "
                            f"{wait_h / 24:g} days after the last Reel, if still under")
    return True, due, (f"attention FAIL: combined reach {reach:,.0f} still under the {floor:,.0f} floor {wait_h / 24:g} days after "
                       f"the last Reel. A batch that never reaches the reach floor did not win attention (R-STAGEA): swap the "
                       f"vertical (R-STAGEA-SWAP)")


# ---- (c) fix1201: the same close for a carousel one-post test that never got its post (carousel_flow's own clock)
def carousel_written_due(camp: dict, prep_days: float, post_days: float, read_h: float, grace_h: float) -> datetime | None:
    """Pure. When a carousel one-post test with NO post is past its written run time: its start (planned_start, else created, else
    start: the clock carousel_flow writes on the Test timeline) + prep + post days + the 7-day read + R-CAROUSEL-NORESULT's grace.
    None = no start on record (never guessed)."""
    start = _ts(camp.get("planned_start") or camp.get("created") or camp.get("start"))
    if start is None:
        return None
    return start + timedelta(days=prep_days + post_days, hours=read_h + grace_h)


def _carousel_numbers() -> tuple:
    try:
        import carousel_flow as CF
        return CF.PREP_DAYS, CF.POST_DAYS, CF.READ_HOURS, float(CF.RULES["no_result_h"])
    except Exception:  # noqa: BLE001  carousel_flow's own numbers today
        return 2, 1, 168, 12.0


def carousel_posts(camp: dict) -> int:
    """Posts on the test as carousel_flow counts them (valid, organic rows of ofm_metrics.posts)."""
    try:
        import carousel_flow as CF
        return int(CF.measure(camp)["posts"])
    except Exception:  # noqa: BLE001  the same count without the module
        return sum(1 for p in (camp.get("ofm_metrics") or {}).get("posts") or []
                   if isinstance(p, dict) and p.get("valid") is not False and p.get("organic") is not False)


def carousel_no_post_past_due(camp: dict, now: datetime) -> tuple:
    """(past due?, due datetime or None, why) for an open carousel one-post test (Stage A or its repair) with no post yet."""
    if not isinstance(camp, dict) or camp.get("evidence_domain") != "carousel" or camp.get("ofm_stage") not in CAROUSEL_ONE_POST:
        return False, None, "not a carousel one-post test"
    if camp.get("archived") or camp.get("failed") or camp.get("end") or \
            ((camp.get("qualification_read") or {}).get("decision") or {}).get("value"):
        return False, None, "already closed"
    n = carousel_posts(camp)
    if n:
        return False, None, f"{n} post(s) up: carousel_flow's read clock judges it (R-CAROUSEL-NORESULT)"
    prep, post, read_h, grace = _carousel_numbers()
    due = carousel_written_due(camp, prep, post, read_h, grace)
    if due is None:
        return False, None, "no start date on record"
    rule = f"start + {prep + post:g} days to post + {read_h:.0f} h read + {grace:.0f} h, due {due:%Y-%m-%d %H:%M} UTC"
    if now < due:
        return False, due, f"no post yet, not past its written run time ({rule})"
    return True, due, f"no post {((now - due).total_seconds() / 3600):.0f} h past its written run time ({rule})"


# ---- fix1201: the no-result record (its own value) and the one-off end dates
_TAG = "; no result (core/test_close)"


def no_result_read(camp: dict, basis: str, by: str, now: datetime, replace=(), at: str | None = None, note: str = "",
                   owner: str | None = None) -> tuple | None:
    """Pure. (new qualification_read, new qualification_read_history) recording NO_RESULT in the shape reel_schedule.save_read writes
    (version + 1; readings, policy and override kept; the previous read appended to the history, last 20). None = already NO_RESULT.
    A verdict already recorded is never overwritten unless its value is named in replace (the one-off correction of a FAIL-stored
    no result). simfix-1202: owner = who owns the miss (e.g. Making), stored on the decision; absent = as before."""
    prev = camp.get("qualification_read") or {}
    old = str((prev.get("decision") or {}).get("value") or "").upper()
    if old == NO_RESULT:
        return None
    if old and old not in {str(x).upper() for x in replace}:
        raise ValueError(f"{camp.get('id')} already has the verdict {old}: a no-result close never overwrites a verdict")
    stamp = now.astimezone(timezone.utc).isoformat()
    text = str(basis or "").strip() + (f" [{note}]" if note else "")
    src = str(prev.get("source") or "autopilot")
    read = {"version": int(prev.get("version") or 0) + 1, "recorded_at": stamp,
            "source": src if _TAG in src else src[:300 - len(_TAG)] + _TAG,
            "rows": prev.get("rows") or [], "policy": prev.get("policy") or {},
            "decision": {"value": NO_RESULT, "by": str(by or "rule")[:60], "at": str(at or stamp)[:40], "basis": text[:500],
                         **({"owner": str(owner)[:40]} if owner else {})},
            "unmapped_readings": prev.get("unmapped_readings") or [], "override": prev.get("override")}
    hist = (list(camp.get("qualification_read_history") or []) + ([prev] if prev else []))[-20:]
    return read, hist


def _mh(camp: dict) -> dict:
    """state.upsert_campaign's own stale-write guard: a test with a management history must carry it unchanged."""
    return {"management_history": camp["management_history"]} if camp.get("management_history") else {}


def write_no_result(test_id: str, basis: str, by: str, now: datetime | None = None, S=None, replace=(), at: str | None = None,
                    note: str = "", owner: str | None = None) -> dict | None:
    """The no-result close through state's locked writer (campaigns_lock + upsert_campaign, atomic replace). Returns the decision
    written; None when the test already held NO_RESULT (safe twice). Refuses an archived or unknown test."""
    if S is None:
        import state as S
    now = now or _now()
    with S.campaigns_lock():
        camp = S.get_campaign(test_id)
        if not camp:
            raise ValueError(f"{test_id}: test not found")
        if camp.get("archived"):
            raise ValueError(f"{test_id} is archived: restore it before recording a verdict")
        new = no_result_read(camp, basis, by, now, replace, at, note, owner)
        if new is None:
            return None
        read, hist = new
        S.upsert_campaign({"id": test_id, "qualification_read": read, "qualification_read_history": hist,
                           "updated": now.astimezone(timezone.utc).isoformat(), **_mh(camp)})
    return read["decision"]


def backfill_ends(S=None, dry: bool = True) -> list:
    """One-off (fix1201): a decided test with no end gets the date of its verdict (UTC day, end_for's rule), through state's locked
    writer. verdict_writes_end only works going forward. dry = the list only. Safe twice (a test with an end is skipped)."""
    if S is None:
        import state as S
    out = []
    with S.campaigns_lock():
        for c in S.get_campaigns():
            if not isinstance(c, dict) or c.get("archived"):
                continue
            dec = (c.get("qualification_read") or {}).get("decision") or {}
            at = _ts(dec.get("at"))
            e = end_for(c, dec.get("value"), at) if (dec.get("value") and at) else None
            if not e:
                continue
            out.append({"test": c["id"], "stage": c.get("ofm_stage"), "verdict": dec.get("value"), "verdict_at": str(dec.get("at")),
                        "end_before": c.get("end"), "end_after": e})
            if not dry:
                S.upsert_campaign({"id": c["id"], "end": e, **_mh(c)})
    return out


# ---- what each setting would do today (read-only)
def _camps() -> list:
    d = _load(STATE / "campaigns.json", {}) or {}
    c = d.get("campaigns") if isinstance(d, dict) else d
    return list(c.values()) if isinstance(c, dict) else (c or [])


def reels_posted(test_id: str, posts: list) -> int:
    return sum(1 for p in posts if isinstance(p, dict) and p.get("test_id") == test_id and p.get("status") == "published"
               and p.get("kind") != "bonus")


def would(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    rp = _load(STATE / "reel_posts.json", {}) or {}
    posts = rp.get("posts") if isinstance(rp.get("posts"), list) else list(rp.values())
    out = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "settings": {k: on(k) for k in SETTINGS}, "a_end": [], "b_stock": [], "c_noresult": [],
           "d_reach_floor": []}
    for t in _camps():
        if not isinstance(t, dict) or t.get("archived"):
            continue
        dec = ((t.get("qualification_read") or {}).get("decision") or {})
        e = end_for(t, dec.get("value"), _ts(dec.get("at")) or now) if dec.get("value") else None
        if e:
            out["a_end"].append({"test": t["id"], "stage": t.get("ofm_stage"), "verdict": dec.get("value"), "verdict_at": str(dec.get("at"))[:10],
                                 "end_would_be": (_ts(dec.get("at")) or now).strftime("%Y-%m-%d") if dec.get("at") else e,
                                 "failed_mark": bool(t.get("failed"))})
        if t.get("ofm_stage") in STAGE_A and not t.get("failed") and not t.get("end") and not dec.get("value"):
            cid = (t.get("strategy_cluster") or {}).get("id")
            n = reels_posted(t["id"], posts)
            if t.get("evidence_domain") in (None, "reel"):
                why = stock_refusal_live(cid)
                out["b_stock"].append({"test": t["id"], "vertical": cid, "would_not_have_opened": bool(why), "why": why or "has the stock"})
                need = int((t.get("test_design") or {}).get("reels") or t.get("target_reel_count") or 0)
                if n < need:
                    past, due, w = short_past_due(t, now, made=reels_made(t))
                    out["c_noresult"].append({"test": t["id"], "reels": f"{n}/{need}", "would_close": past,
                                              "due": due.strftime("%Y-%m-%dT%H:%MZ") if due else None, "why": w})
                elif need:   # simfix-1202 (d): every Reel posted: the reach floor's own wait (the read's own reach and floor,
                    try:     # reel_schedule.read_summary, as the hourly close reads them; holds and the guide step are autoloop's)
                        import reel_schedule as RS
                        s = RS.read_summary(t) or {}
                        past, due, w = reach_floor_due(last_post_at((t.get("qualification_read") or {}).get("rows")),
                                                       s.get("combined_reach"), s.get("reach_floor"), now,
                                                       setting_num(REACH_WAIT_DAYS, DEFAULT_REACH_WAIT_DAYS), RS.read_age_for(t) or DEFAULT_READ_H)
                    except Exception as exc:  # noqa: BLE001  one unreadable read never stops the report
                        past, due, w = False, None, f"read unreadable ({type(exc).__name__})"
                    out["d_reach_floor"].append({"test": t["id"], "would_close": past,
                                                 "due": due.strftime("%Y-%m-%dT%H:%MZ") if due else None, "why": w})
            else:   # fix1201: a carousel one-post test with no post past its written run time closes the same way
                past, due, w = carousel_no_post_past_due(t, now)
                out["c_noresult"].append({"test": t["id"], "reels": f"{carousel_posts(t)} posts", "would_close": past,
                                          "due": due.strftime("%Y-%m-%dT%H:%MZ") if due else None, "why": w})
    return out


if __name__ == "__main__":
    print(json.dumps(would(), indent=1, default=str))
