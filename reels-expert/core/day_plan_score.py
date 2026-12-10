"""Day-Plan Scoring (Station Z1).

Clean read-only daily scorer: compares a day's planned items in state/day_plans.json
(default: yesterday in ICT Asia/Bangkok) against completed items (state/day_checkins.json
ticks or inline done/status flags) and writes state/day_plan_scores.json.

Never modifies state/day_plans.json or state/day_checkins.json.
Env override: DAY_PLAN_SCORE_STATE_DIR (used by tests; never writes live state in tests).
CLI: python -m core.day_plan_score score [--date YYYY-MM-DD] | show
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ICT = timezone(timedelta(hours=7))
TOP_MISSED_CAP = 5


def _state_dir(state_dir: Path | str | None = None) -> Path:
    if state_dir is not None:
        return Path(state_dir)
    env = os.environ.get("DAY_PLAN_SCORE_STATE_DIR")
    return Path(env) if env else ROOT / "state"


def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _yesterday_ict() -> str:
    return (datetime.now(ICT).date() - timedelta(days=1)).isoformat()


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _atomic_save(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".day_plan_scores-", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2)
            fh.write("\n")
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _is_done(item: dict, ticks: dict) -> bool:
    iid = str(item.get("id") or "")
    if iid and ticks.get(iid) is True:
        return True
    if item.get("done") is True:
        return True
    if str(item.get("status") or "").lower() == "done":
        return True
    return False


def _flatten_items(blocks: list) -> list[dict]:
    """Expand a person's day_plans blocks into scorable items (expanding flow steps except 'checkin')."""
    items = []
    for b in blocks or []:
        if not isinstance(b, dict):
            continue
        steps = b.get("steps")
        if isinstance(steps, list) and steps:
            parent_prio = b.get("prio", 5)
            for st in steps:
                if not isinstance(st, dict):
                    continue
                sid = str(st.get("id") or "")
                if sid == "checkin":
                    continue
                items.append({
                    "id": sid,
                    "title": str(st.get("title") or sid),
                    "prio": st.get("prio", parent_prio),
                    "done": st.get("done"),
                    "status": st.get("status"),
                })
        else:
            bid = str(b.get("id") or "")
            if bid == "checkin":
                continue
            items.append({
                "id": bid,
                "title": str(b.get("title") or bid),
                "prio": b.get("prio", 5),
                "done": b.get("done"),
                "status": b.get("status"),
            })
    return items


def score_day(day: str | None = None, *, state_dir: Path | str | None = None, write: bool = True) -> dict:
    """Read-only score of day_plans.json + day_checkins.json for `day` (default: yesterday ICT)."""
    sd = _state_dir(state_dir)
    target = day or _yesterday_ict()
    plans = (_read_json(sd / "day_plans.json", {}) or {}).get("days") or {}
    checkins = _read_json(sd / "day_checkins.json", {}) or {}
    day_plan = plans.get(target) or {}
    day_ck = checkins.get(target) or {}

    total_planned = 0
    total_done = 0
    all_missed = []
    by_person = {}

    for person, blocks in (day_plan.items() if isinstance(day_plan, dict) else []):
        if not isinstance(blocks, list):
            continue
        ticks = ((day_ck.get(person) or {}).get("blocks") or {}) if isinstance(day_ck, dict) else {}
        items = _flatten_items(blocks)
        p_planned = len(items)
        p_done = 0
        p_missed = []
        for it in items:
            if _is_done(it, ticks):
                p_done += 1
            else:
                try:
                    prio = int(it.get("prio"))
                except (TypeError, ValueError):
                    prio = 5
                miss = {"person": person, "id": it["id"], "title": it["title"], "prio": prio}
                p_missed.append(miss)
                all_missed.append(miss)
        p_missed.sort(key=lambda m: (m["prio"], m["id"]))
        by_person[person] = {
            "planned": p_planned,
            "done": p_done,
            "completion_rate": round(p_done / p_planned, 3) if p_planned else None,
            "missed_top": p_missed[:TOP_MISSED_CAP],
        }
        total_planned += p_planned
        total_done += p_done

    all_missed.sort(key=lambda m: (m["prio"], m["person"], m["id"]))
    entry = {
        "date": target,
        "planned": total_planned,
        "done": total_done,
        "completion_rate": round(total_done / total_planned, 3) if total_planned else None,
        "missed_top": all_missed[:TOP_MISSED_CAP],
        "by_person": by_person,
        "scored_at": _now_utc(),
    }

    if write:
        out_path = sd / "day_plan_scores.json"
        store = _read_json(out_path, None)
        if not isinstance(store, dict) or not isinstance(store.get("days"), dict):
            store = {"schema": 1, "updated_at": None, "latest": None, "days": {}}
        store["days"][target] = entry
        latest_key = sorted(store["days"].keys())[-1]
        store["latest"] = store["days"][latest_key]
        store["updated_at"] = _now_utc()
        _atomic_save(out_path, store)

    return entry


def load(state_dir: Path | str | None = None) -> dict:
    return _read_json(_state_dir(state_dir) / "day_plan_scores.json", {}) or {}


def main(argv=None) -> None:
    import argparse
    ap = argparse.ArgumentParser(prog="core.day_plan_score")
    sub = ap.add_subparsers(dest="cmd")
    sc = sub.add_parser("score")
    sc.add_argument("--date", default=None)
    sc.add_argument("--dry", action="store_true")
    sub.add_parser("show")
    args = ap.parse_args(argv)
    if args.cmd == "score":
        print(json.dumps(score_day(args.date, write=not args.dry), indent=2))
    else:
        print(json.dumps(load(), indent=2))


if __name__ == "__main__":
    main()
