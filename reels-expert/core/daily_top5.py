"""Single Source of Truth for per-person Daily Top 5 priorities + Excel-Style Month War Map.

Shared by:
  - reels-dash HTTP API (/api/daily-top5, /api/month-warmap)
  - Ctrl+Alt+F Focus HUD (Tab 1 editable YOUR TOP 5 TODAY + Today | Tomorrow switcher)
  - Full-screen Excel Month War Map (/assets/hole/warmap.html & /warmap)
  - Role-Scoped Assistant MCP (/opt/hole-assistant-mcp/assistant_mcp.py: COS & Rosie)

Security invariant:
  - Strictly partitioned at top level by person ("vincent" vs "elle").
  - Every read/write takes an authenticated person and ONLY accesses data["people"][person].
  - Zero cross-person reads or writes are possible through this module.
"""
from __future__ import annotations

import calendar
import fcntl
import json
import os
import re
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = ROOT / "state"
ICT = ZoneInfo("Asia/Bangkok")

MAX_SLOTS = 5
MAX_ROCKS = 20
_TIME_RX = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_MONTH_RX = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_COO_SENSITIVE_RX = re.compile(
    r"(\$\s*\d|\bnet\b|\brevenue\b|\bstacked\b|\byoutube\b|\bpositioning\b|\bfunnel\b|\bbank\b|\bprofit\b|\bspend\b|\bpayout\b|\bstripe\b|\bmargin\b|\bmrr\b|\barr\b|\bautopilot\b|\bwhale\w*\b|\bcash\b|\busd\b|\bdollar\w*\b|\bbudget\b)",
    re.IGNORECASE,
)
_DOW_LABELS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def store_path() -> Path:
    env = os.environ.get("DAILY_TOP5_STATE", "").strip()
    return Path(env) if env else (STATE / "daily_top5.json")


def lock_path() -> Path:
    sp = store_path()
    return sp.with_suffix(".lock")


def now_ict() -> datetime:
    return datetime.now(ICT)


def today_str() -> str:
    return now_ict().date().isoformat()


def tomorrow_str() -> str:
    return (now_ict().date() + timedelta(days=1)).isoformat()


def iso_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def norm_person(person: str | None) -> str:
    p = str(person or "").strip().lower()
    if p in ("vincent", "ceo"):
        return "vincent"
    if p in ("elle", "eleanor", "coo"):
        return "elle"
    raise PermissionError("Unauthorized person: must be Vincent or Elle")


def display_person(person_key: str) -> str:
    return "Vincent" if norm_person(person_key) == "vincent" else "Elle"


def parse_day(val: str | None, default_today: bool = True) -> str:
    s = str(val or "").strip().lower()
    td = now_ict().date()
    if not s:
        if default_today:
            return td.isoformat()
        raise ValueError("day is required")
    if s == "today":
        return td.isoformat()
    if s in ("tomorrow", "tmrw"):
        return (td + timedelta(days=1)).isoformat()
    if s == "yesterday":
        return (td - timedelta(days=1)).isoformat()
    m = re.fullmatch(r"\+(\d{1,3})d", s)
    if m:
        return (td + timedelta(days=int(m.group(1)))).isoformat()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:[t ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:z|[+-]\d{2}:?\d{2})?)?", s):
        raise ValueError("day must be YYYY-MM-DD, 'today', 'tomorrow', or '+Nd'")
    try:
        return date.fromisoformat(s[:10]).isoformat()
    except ValueError as exc:
        raise ValueError("day must be YYYY-MM-DD, 'today', 'tomorrow', or '+Nd'") from exc


def parse_month(val: str | None) -> str:
    s = str(val or "").strip()
    if not s:
        return now_ict().date().strftime("%Y-%m")
    if not _MONTH_RX.fullmatch(s):
        raise ValueError("month must be YYYY-MM (e.g. '2026-12')")
    return s


def norm_time(val: Any) -> str | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s:
        return None
    if not _TIME_RX.fullmatch(s):
        raise ValueError("time must be HH:MM in 24-hour format (e.g. '14:00')")
    return s


def _empty_store() -> dict[str, Any]:
    return {
        "v": 1,
        "people": {
            "vincent": {"days": {}, "months": {}},
            "elle": {"days": {}, "months": {}},
        },
    }


def _read_store() -> dict[str, Any]:
    p = store_path()
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(d, dict):
            return _empty_store()
    except (OSError, ValueError):
        return _empty_store()
    people = d.get("people")
    if not isinstance(people, dict):
        people = {}
    for pk in ("vincent", "elle"):
        rec = people.get(pk)
        if not isinstance(rec, dict):
            rec = {}
        if not isinstance(rec.get("days"), dict):
            rec["days"] = {}
        if not isinstance(rec.get("months"), dict):
            rec["months"] = {}
        people[pk] = rec
    d["v"] = 1
    d["people"] = people
    return d


def _write_store(d: dict[str, Any]) -> None:
    p = store_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".tmp.{os.getpid()}")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


@contextmanager
def _locked():
    lp = lock_path()
    lp.parent.mkdir(parents=True, exist_ok=True)
    with open(lp, "a+", encoding="utf-8") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _norm_slot_obj(slot_num: int, item: Any, existing: dict[str, Any] | None = None) -> dict[str, Any] | None:
    if slot_num < 1 or slot_num > MAX_SLOTS:
        raise ValueError(f"slot must be between 1 and {MAX_SLOTS}")
    if isinstance(item, str):
        title = item.strip()[:200]
        if not title:
            return None
        return {
            "slot": slot_num,
            "title": title,
            "done": bool(existing.get("done")) if existing else False,
            "time": existing.get("time") if existing else None,
            "project": existing.get("project") if existing else None,
            "note": existing.get("note") if existing else None,
            "self_task_id": existing.get("self_task_id") if existing else None,
            "updated_at": iso_utc(),
        }
    if not isinstance(item, dict):
        raise ValueError("each item must be a string or object")
    title = str(item.get("title") if "title" in item else (item.get("text") or "")).strip()[:200]
    if not title:
        return None
    out: dict[str, Any] = {
        "slot": slot_num,
        "title": title,
        "done": bool(item.get("done", existing.get("done", False) if existing else False)),
        "time": norm_time(item["time"]) if "time" in item else (existing.get("time") if existing else None),
        "project": (str(item["project"]).strip()[:80] or None) if "project" in item else (existing.get("project") if existing else None),
        "note": (str(item["note"]).strip()[:300] or None) if "note" in item else (existing.get("note") if existing else None),
        "self_task_id": (str(item["self_task_id"]).strip()[:80] or None) if "self_task_id" in item else (existing.get("self_task_id") if existing else None),
        "updated_at": iso_utc(),
    }
    return out


def _seed_from_daily_mits(pk: str, day_s: str) -> list[dict[str, Any]]:
    """Read-only preview seed for today ONLY when person has not yet saved any Top 5 record for that date.
    Strictly reads ONLY that person's own partition in daily_mits.json (never cross-person)."""
    if os.environ.get("DAILY_TOP5_NO_MIT_SEED") == "1":
        return []
    if day_s != today_str():
        return []
    mit_file = STATE / "daily_mits.json"
    try:
        raw = json.loads(mit_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    pname = display_person(pk)
    rec = ((raw.get("days") or {}).get(day_s) or {}).get(pname) or {}
    slots_map = rec.get("slots") or {}
    if not isinstance(slots_map, dict):
        return []
    # Also check hud_focus done ticks for this exact person & day
    done_ids: set[str] = set()
    try:
        hf = json.loads((STATE / "hud_focus.json").read_text(encoding="utf-8"))
        done_map = ((hf.get("done") or {}).get(day_s) or {}).get(pname) or {}
        if isinstance(done_map, dict):
            done_ids = {k for k, v in done_map.items() if v}
    except (OSError, ValueError):
        pass
    out: list[dict[str, Any]] = []
    for k in sorted(slots_map.keys(), key=lambda x: int(x) if str(x).isdigit() else 99):
        s = slots_map.get(k)
        if not isinstance(s, dict):
            continue
        txt = str(s.get("text") or "").strip()[:200]
        if not txt:
            continue
        if pk == "elle" and _COO_SENSITIVE_RX.search(txt):
            continue
        slot_n = len(out) + 1
        if slot_n > MAX_SLOTS:
            break
        sid = str(s.get("id") or "")
        is_done = bool(s.get("done")) or (f"fmit-{sid}" in done_ids) or (f"fmit-{k}" in done_ids)
        out.append({
            "slot": slot_n,
            "title": txt,
            "done": is_done,
            "time": None,
            "project": None,
            "note": None,
            "self_task_id": None,
            "seeded_from": "daily_mits",
            "updated_at": s.get("at") or None,
        })
    return out


def _normalize_slots_list(raw_slots: Any) -> list[dict[str, Any]]:
    by_slot: dict[int, dict[str, Any]] = {}
    if isinstance(raw_slots, list):
        for item in raw_slots:
            if not isinstance(item, dict):
                continue
            try:
                sn = int(item.get("slot"))
            except (TypeError, ValueError):
                continue
            if 1 <= sn <= MAX_SLOTS:
                title = str(item.get("title") or "").strip()[:200]
                if title:
                    by_slot[sn] = {
                        "slot": sn,
                        "title": title,
                        "done": bool(item.get("done", False)),
                        "time": item.get("time") or None,
                        "project": item.get("project") or None,
                        "note": item.get("note") or None,
                        "self_task_id": item.get("self_task_id") or None,
                        "updated_at": item.get("updated_at") or None,
                    }
    return [by_slot[k] for k in sorted(by_slot.keys())]


def _day_payload(pk: str, day_s: str, rec: dict[str, Any] | None) -> dict[str, Any]:
    td = today_str()
    tm = tomorrow_str()
    seeded = False
    if isinstance(rec, dict) and (rec.get("explicit") or rec.get("slots")):
        slots = _normalize_slots_list(rec.get("slots"))
        updated_at = rec.get("updated_at")
    else:
        slots = _seed_from_daily_mits(pk, day_s)
        seeded = bool(slots)
        updated_at = None
    done_cnt = sum(1 for s in slots if s.get("done"))
    return {
        "person": display_person(pk),
        "person_key": pk,
        "day": day_s,
        "today": td,
        "tomorrow": tm,
        "is_today": day_s == td,
        "is_tomorrow": day_s == tm,
        "slots": slots,
        "filled_count": len(slots),
        "done_count": done_cnt,
        "max_slots": MAX_SLOTS,
        "seeded": seeded,
        "updated_at": updated_at,
    }


def get_day(person: str, day: str | None = "today") -> dict[str, Any]:
    pk = norm_person(person)
    day_s = parse_day(day, default_today=True)
    d = _read_store()
    rec = d["people"][pk]["days"].get(day_s)
    return _day_payload(pk, day_s, rec)


def _materialize_existing_slots(pk: str, day_s: str, days_map: dict[str, Any]) -> dict[int, dict[str, Any]]:
    rec = days_map.get(day_s)
    if isinstance(rec, dict) and (rec.get("explicit") or rec.get("slots")):
        cur = _normalize_slots_list(rec.get("slots"))
    else:
        cur = _seed_from_daily_mits(pk, day_s)
    return {int(s["slot"]): dict(s) for s in cur}


def _bump_game_wait(why: str = "daily_top5") -> None:
    try:
        import game_wait as GW
        GW.bump(why)
    except Exception:  # noqa: BLE001
        pass


def set_day(
    person: str,
    day: str | None = "today",
    *,
    items: list[Any] | None = None,
    op: str | None = None,
    slot: int | None = None,
    title: str | None = None,
    done: bool | None = None,
    time: Any = "__UNSET__",
    project: Any = "__UNSET__",
    note: Any = "__UNSET__",
    self_task_id: Any = "__UNSET__",
    target_day: str | None = None,
) -> dict[str, Any]:
    pk = norm_person(person)
    day_s = parse_day(day, default_today=True)
    op_n = str(op or "").strip().lower()

    if not op_n:
        if items is not None:
            op_n = "replace"
        elif slot is not None and (
            title is not None
            or time != "__UNSET__"
            or project != "__UNSET__"
            or note != "__UNSET__"
            or self_task_id != "__UNSET__"
        ):
            op_n = "upsert_slot"
        elif slot is not None and done is not None:
            op_n = "tick_slot"
        elif title is not None:
            op_n = "add_slot"
        else:
            raise ValueError("Provide items=[...] or op=(replace|upsert_slot|tick_slot|clear_slot|add_slot|carry_over|clear_day)")

    with _locked():
        d = _read_store()
        days_map = d["people"][pk]["days"]

        if op_n == "replace":
            if not isinstance(items, list):
                raise ValueError("items must be a list of up to 5 items")
            if len(items) > MAX_SLOTS:
                raise ValueError(f"At most {MAX_SLOTS} daily priorities are allowed")
            existing_map = _materialize_existing_slots(pk, day_s, days_map)
            new_map: dict[int, dict[str, Any]] = {}
            explicit_items: list[tuple[int, Any]] = []
            auto_items: list[Any] = []
            seen_explicit: set[int] = set()
            for raw in items:
                if isinstance(raw, dict) and raw.get("slot") is not None:
                    try:
                        sn = int(raw["slot"])
                    except (TypeError, ValueError) as exc:
                        raise ValueError("slot must be an integer 1..5") from exc
                    if sn < 1 or sn > MAX_SLOTS:
                        raise ValueError(f"slot must be between 1 and {MAX_SLOTS}")
                    if sn in seen_explicit:
                        raise ValueError(f"duplicate slot {sn}")
                    seen_explicit.add(sn)
                    explicit_items.append((sn, raw))
                else:
                    auto_items.append(raw)

            def _same_title_existing(slot_n: int, raw_item: Any) -> dict[str, Any] | None:
                ex = existing_map.get(slot_n)
                if not ex:
                    return None
                if isinstance(raw_item, str):
                    cand = raw_item.strip().lower()
                elif isinstance(raw_item, dict):
                    cand = str(raw_item.get("title") if "title" in raw_item else (raw_item.get("text") or "")).strip().lower()
                else:
                    return None
                return ex if cand and cand == str(ex.get("title") or "").strip().lower() else None

            for sn, raw in explicit_items:
                normed = _norm_slot_obj(sn, raw, existing=_same_title_existing(sn, raw))
                if normed is not None:
                    new_map[sn] = normed
            for raw in auto_items:
                free = next((i for i in range(1, MAX_SLOTS + 1) if i not in new_map and i not in seen_explicit), None)
                if free is None:
                    free = next((i for i in range(1, MAX_SLOTS + 1) if i not in new_map), None)
                if free is None:
                    raise ValueError(f"At most {MAX_SLOTS} daily priorities are allowed")
                normed = _norm_slot_obj(free, raw, existing=_same_title_existing(free, raw))
                if normed is not None:
                    new_map[free] = normed
            ordered = [new_map[k] for k in sorted(new_map.keys())]
            days_map[day_s] = {"slots": ordered, "explicit": True, "updated_at": iso_utc()}
            _write_store(d)
            _bump_game_wait("daily_top5_replace")
            return {"ok": True, **_day_payload(pk, day_s, days_map[day_s])}

        if op_n == "clear_day":
            days_map[day_s] = {"slots": [], "explicit": True, "updated_at": iso_utc()}
            _write_store(d)
            _bump_game_wait("daily_top5_clear")
            return {"ok": True, **_day_payload(pk, day_s, days_map[day_s])}

        if op_n == "carry_over":
            src_map = _materialize_existing_slots(pk, day_s, days_map)
            if target_day:
                dst_s = parse_day(target_day, default_today=False)
            else:
                dst_s = (date.fromisoformat(day_s) + timedelta(days=1)).isoformat()
            if dst_s == day_s:
                raise ValueError("target_day must differ from day")
            dst_map = _materialize_existing_slots(pk, dst_s, days_map)
            existing_titles = {str(s["title"]).strip().lower() for s in dst_map.values()}
            copied: list[str] = []
            skipped_dup: list[str] = []
            dropped_full: list[str] = []
            for sn in sorted(src_map.keys()):
                item = src_map[sn]
                if item.get("done"):
                    continue
                t_low = str(item["title"]).strip().lower()
                if t_low in existing_titles:
                    skipped_dup.append(item["title"])
                    continue
                free = next((i for i in range(1, MAX_SLOTS + 1) if i not in dst_map), None)
                if free is None:
                    dropped_full.append(item["title"])
                    continue
                dst_map[free] = {
                    "slot": free,
                    "title": item["title"],
                    "done": False,
                    "time": item.get("time"),
                    "project": item.get("project"),
                    "note": item.get("note"),
                    "self_task_id": None,
                    "updated_at": iso_utc(),
                }
                existing_titles.add(t_low)
                copied.append(item["title"])
            ordered_dst = [dst_map[k] for k in sorted(dst_map.keys())]
            days_map[dst_s] = {"slots": ordered_dst, "explicit": True, "updated_at": iso_utc()}
            _write_store(d)
            _bump_game_wait("daily_top5_carry")
            return {
                "ok": True,
                "from_day": day_s,
                "target_day": dst_s,
                "copied": copied,
                "skipped_duplicates": skipped_dup,
                "dropped_overflow": dropped_full,
                "target": _day_payload(pk, dst_s, days_map[dst_s]),
            }

        cur_map = _materialize_existing_slots(pk, day_s, days_map)

        if op_n == "add_slot":
            clean_t = str(title or "").strip()[:200]
            if not clean_t:
                raise ValueError("title is required for add_slot")
            free = next((i for i in range(1, MAX_SLOTS + 1) if i not in cur_map), None)
            if free is None:
                raise ValueError(f"All {MAX_SLOTS} slots for {day_s} are full. Clear or edit a slot first.")
            payload: dict[str, Any] = {"title": clean_t, "done": bool(done) if done is not None else False}
            if time != "__UNSET__":
                payload["time"] = time
            if project != "__UNSET__":
                payload["project"] = project
            if note != "__UNSET__":
                payload["note"] = note
            if self_task_id != "__UNSET__":
                payload["self_task_id"] = self_task_id
            normed = _norm_slot_obj(free, payload)
            assert normed is not None
            cur_map[free] = normed
        elif op_n in ("upsert_slot", "tick_slot", "clear_slot"):
            if slot is None:
                raise ValueError("slot (1..5) is required")
            try:
                sn = int(slot)
            except (TypeError, ValueError) as exc:
                raise ValueError("slot must be an integer 1..5") from exc
            if sn < 1 or sn > MAX_SLOTS:
                raise ValueError(f"slot must be between 1 and {MAX_SLOTS}")
            if op_n == "clear_slot":
                cur_map.pop(sn, None)
            elif op_n == "tick_slot":
                if sn not in cur_map:
                    raise ValueError(f"slot {sn} is empty on {day_s}")
                cur_map[sn]["done"] = bool(True if done is None else done)
                cur_map[sn]["updated_at"] = iso_utc()
            else:  # upsert_slot
                existing = cur_map.get(sn)
                eff_title = existing["title"] if (title is None and existing) else str(title or "").strip()[:200]
                if not eff_title:
                    cur_map.pop(sn, None)
                else:
                    payload = {"title": eff_title}
                    if done is not None:
                        payload["done"] = bool(done)
                    if time != "__UNSET__":
                        payload["time"] = time
                    if project != "__UNSET__":
                        payload["project"] = project
                    if note != "__UNSET__":
                        payload["note"] = note
                    if self_task_id != "__UNSET__":
                        payload["self_task_id"] = self_task_id
                    normed = _norm_slot_obj(sn, payload, existing=existing)
                    if normed is None:
                        cur_map.pop(sn, None)
                    else:
                        cur_map[sn] = normed
        else:
            raise ValueError("op must be replace | upsert_slot | tick_slot | clear_slot | add_slot | carry_over | clear_day")

        ordered = [cur_map[k] for k in sorted(cur_map.keys())]
        days_map[day_s] = {"slots": ordered, "explicit": True, "updated_at": iso_utc()}
        _write_store(d)
        _bump_game_wait(f"daily_top5_{op_n}")
        return {"ok": True, **_day_payload(pk, day_s, days_map[day_s])}


def _weekly_rocks_for_person(pk: str) -> list[dict[str, Any]]:
    """Pull this week's live War Map rocks, strictly scoped for Elle (zero CEO leakage)."""
    try:
        import week_targets as WT
        wv = WT.view(display_person(pk)) or {}
        targets = wv.get("targets") or []
    except Exception:  # noqa: BLE001
        return []
    out: list[dict[str, Any]] = []
    for idx, r in enumerate(targets):
        if not isinstance(r, dict):
            continue
        owner = str(r.get("owner") or "").strip()
        if pk == "elle" and owner.lower() != "elle":
            continue
        text = str(r.get("text") or "").strip()
        okr = str(r.get("okr") or "").strip()
        if pk == "elle":
            if _COO_SENSITIVE_RX.search(text):
                continue
            if okr and _COO_SENSITIVE_RX.search(okr):
                okr = "COO Operations"
        out.append({
            "index": idx,
            "text": text,
            "owner": owner,
            "okr": okr,
            "done": bool(r.get("done")),
            "value": r.get("value") if pk == "vincent" else None,
            "target": r.get("target") if pk == "vincent" else None,
        })
    return out


def _month_nav(month_s: str) -> tuple[str, str, int, int, str]:
    y, m = int(month_s[:4]), int(month_s[5:7])
    py, pm = (y - 1, 12) if m == 1 else (y, m - 1)
    ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
    label = f"{calendar.month_name[m]} {y}"
    return f"{py:04d}-{pm:02d}", f"{ny:04d}-{nm:02d}", y, m, label


def get_month(person: str, month: str | None = None) -> dict[str, Any]:
    pk = norm_person(person)
    month_s = parse_month(month)
    prev_m, next_m, y, m, label = _month_nav(month_s)
    num_days = calendar.monthrange(y, m)[1]
    td = today_str()
    tm = tomorrow_str()

    d = _read_store()
    prec = d["people"][pk]
    days_map = prec["days"]
    mrec = prec["months"].get(month_s) or {}

    days_out: list[dict[str, Any]] = []
    total_tasks = 0
    completed_tasks = 0
    days_planned = 0

    for dom in range(1, num_days + 1):
        dt = date(y, m, dom)
        ds = dt.isoformat()
        dp = _day_payload(pk, ds, days_map.get(ds))
        if dp["filled_count"] > 0:
            days_planned += 1
        total_tasks += dp["filled_count"]
        completed_tasks += dp["done_count"]
        dow = dt.weekday()
        days_out.append({
            "day": ds,
            "dom": dom,
            "dow": dow,
            "dow_label": _DOW_LABELS[dow],
            "iso_week": dt.isocalendar().week,
            "is_today": ds == td,
            "is_tomorrow": ds == tm,
            "is_past": ds < td,
            "is_weekend": dow >= 5,
            "slots": dp["slots"],
            "filled_count": dp["filled_count"],
            "done_count": dp["done_count"],
            "seeded": dp["seeded"],
        })

    pct = round((completed_tasks / total_tasks) * 100) if total_tasks > 0 else 0
    rocks = [r for r in (mrec.get("rocks") or []) if isinstance(r, dict) and str(r.get("title") or "").strip()]
    return {
        "person": display_person(pk),
        "person_key": pk,
        "month": month_s,
        "year": y,
        "month_num": m,
        "month_label": label,
        "prev_month": prev_m,
        "next_month": next_m,
        "today": td,
        "tomorrow": tm,
        "theme": str(mrec.get("theme") or ""),
        "notes": str(mrec.get("notes") or ""),
        "rocks": rocks,
        "weekly_rocks": _weekly_rocks_for_person(pk),
        "days": days_out,
        "stats": {
            "days_total": num_days,
            "days_planned": days_planned,
            "total_tasks": total_tasks,
            "completed_tasks": completed_tasks,
            "completion_pct": pct,
        },
        "updated_at": mrec.get("updated_at"),
    }


def update_month(person: str, month: str | None = None, *, op: str, **kwargs: Any) -> dict[str, Any]:
    pk = norm_person(person)
    month_s = parse_month(month)
    op_n = str(op or "").strip().lower()

    # Cell passthrough operations delegate straight to set_day so Single Source of Truth is absolute
    if op_n in ("set_cell", "upsert_slot"):
        cell_day = parse_day(kwargs.get("day"), default_today=False)
        return set_day(
            pk,
            cell_day,
            op="upsert_slot",
            slot=kwargs.get("slot"),
            title=kwargs.get("title"),
            done=kwargs.get("done"),
            time=kwargs.get("time", "__UNSET__"),
            project=kwargs.get("project", "__UNSET__"),
            note=kwargs.get("note", "__UNSET__"),
        )
    if op_n in ("tick_cell", "tick_slot"):
        cell_day = parse_day(kwargs.get("day"), default_today=False)
        return set_day(pk, cell_day, op="tick_slot", slot=kwargs.get("slot"), done=kwargs.get("done"))
    if op_n in ("clear_cell", "clear_slot"):
        cell_day = parse_day(kwargs.get("day"), default_today=False)
        return set_day(pk, cell_day, op="clear_slot", slot=kwargs.get("slot"))
    if op_n == "carry_over":
        return set_day(pk, kwargs.get("day") or "today", op="carry_over", target_day=kwargs.get("target_day"))

    with _locked():
        d = _read_store()
        months_map = d["people"][pk]["months"]
        mrec = months_map.get(month_s)
        if not isinstance(mrec, dict):
            mrec = {"theme": "", "notes": "", "rocks": [], "updated_at": None}
        rocks = [dict(r) for r in (mrec.get("rocks") or []) if isinstance(r, dict)]

        if op_n == "set_meta":
            if "theme" in kwargs and kwargs["theme"] is not None:
                mrec["theme"] = str(kwargs["theme"]).strip()[:160]
            if "notes" in kwargs and kwargs["notes"] is not None:
                mrec["notes"] = str(kwargs["notes"]).strip()[:4000]
        elif op_n == "add_rock":
            title = str(kwargs.get("title") or "").strip()[:160]
            if not title:
                raise ValueError("title is required for add_rock")
            if len(rocks) >= MAX_ROCKS:
                raise ValueError(f"At most {MAX_ROCKS} monthly rocks per month")
            rocks.append({
                "id": f"rk_{uuid.uuid4().hex[:8]}",
                "title": title,
                "target": str(kwargs.get("target") or "").strip()[:80],
                "project": str(kwargs.get("project") or "").strip()[:80],
                "done": bool(kwargs.get("done", False)),
                "note": str(kwargs.get("note") or "").strip()[:300],
                "updated_at": iso_utc(),
            })
        elif op_n == "update_rock":
            rid = str(kwargs.get("rock_id") or "").strip()
            hit = next((r for r in rocks if str(r.get("id") or "") == rid), None)
            if not hit:
                raise ValueError(f"Monthly rock not found: {rid}")
            if "title" in kwargs and kwargs["title"] is not None:
                nt = str(kwargs["title"]).strip()[:160]
                if not nt:
                    raise ValueError("title cannot be empty")
                hit["title"] = nt
            if "target" in kwargs and kwargs["target"] is not None:
                hit["target"] = str(kwargs["target"]).strip()[:80]
            if "project" in kwargs and kwargs["project"] is not None:
                hit["project"] = str(kwargs["project"]).strip()[:80]
            if "note" in kwargs and kwargs["note"] is not None:
                hit["note"] = str(kwargs["note"]).strip()[:300]
            if "done" in kwargs and kwargs["done"] is not None:
                hit["done"] = bool(kwargs["done"])
            hit["updated_at"] = iso_utc()
        elif op_n == "delete_rock":
            rid = str(kwargs.get("rock_id") or "").strip()
            before = len(rocks)
            rocks = [r for r in rocks if str(r.get("id") or "") != rid]
            if len(rocks) == before:
                raise ValueError(f"Monthly rock not found: {rid}")
        elif op_n == "set_rocks":
            raw_rocks = kwargs.get("rocks")
            if not isinstance(raw_rocks, list) or len(raw_rocks) > MAX_ROCKS:
                raise ValueError(f"rocks must be a list of at most {MAX_ROCKS} items")
            new_rocks: list[dict[str, Any]] = []
            for raw in raw_rocks:
                if isinstance(raw, str):
                    t = raw.strip()[:160]
                    if t:
                        new_rocks.append({"id": f"rk_{uuid.uuid4().hex[:8]}", "title": t, "target": "", "project": "", "done": False, "note": "", "updated_at": iso_utc()})
                elif isinstance(raw, dict):
                    t = str(raw.get("title") or "").strip()[:160]
                    if t:
                        new_rocks.append({
                            "id": str(raw.get("id") or f"rk_{uuid.uuid4().hex[:8]}")[:32],
                            "title": t,
                            "target": str(raw.get("target") or "").strip()[:80],
                            "project": str(raw.get("project") or "").strip()[:80],
                            "done": bool(raw.get("done", False)),
                            "note": str(raw.get("note") or "").strip()[:300],
                            "updated_at": iso_utc(),
                        })
            rocks = new_rocks
        else:
            raise ValueError("op must be set_meta | add_rock | update_rock | delete_rock | set_rocks | set_cell | tick_cell | clear_cell | carry_over")

        mrec["rocks"] = rocks
        mrec["updated_at"] = iso_utc()
        months_map[month_s] = mrec
        _write_store(d)
        _bump_game_wait(f"month_warmap_{op_n}")

    return {"ok": True, **get_month(pk, month_s)}
