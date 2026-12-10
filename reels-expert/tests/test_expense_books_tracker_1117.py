"""empire-hud-1117 Task 5d: System Tracker box expense_feed also shows "booked into Self: N (last <time>)" and turns yellow when a
ledger row waits over 1 h to be booked (state/expense_books.json, core/expense_books.py). Temp state dir only.
Run: python3 tests/test_expense_books_tracker_1117.py [path to system_tracker.py]"""
import importlib.util, json, sys, tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] if "tests" in str(Path(__file__).resolve()) else Path("/home/admin/reels-expert")
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "system_tracker.py"
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("st_5d", SRC)
st = importlib.util.module_from_spec(spec)
spec.loader.exec_module(st)
ICT = timezone(timedelta(hours=7))
NOW = datetime.now(timezone.utc)
bad = 0


def iso(d):
    return d.isoformat(timespec="seconds").replace("+00:00", "Z")


def scene(books):
    tmp = Path(tempfile.mkdtemp())
    status = {"at": iso(NOW - timedelta(minutes=3)), "host": "openbot",
              "expenses": {"rows": 61, "newest_row_date": datetime.now(ICT).date().isoformat(), "last_run": None}}
    (tmp / "system_tracker_ext.json").write_text(json.dumps({"openbot": {"received_at": status["at"], "status": status}}))
    if books is not None:
        (tmp / "expense_books.json").write_text(json.dumps(books))
    st.STATE = tmp
    return st.CHECKS["expense_feed"](st.Ctx(), {"red_days": 3})


def case(name, r, ok):
    global bad
    good = ok(r)
    bad += not good
    print("PASS" if good else "FAIL", name, r.get("status"), r.get("face"))


def row(state, h):
    return {"state": state, "received_at": iso(NOW - timedelta(hours=h)), "row": {"date": "2026-11-17"}}


booked = {"summary": {"booked": 3, "last_booked_at": iso(NOW - timedelta(minutes=20))}, "rows": {"a": row("booked", 5), "b": row("skipped", 5)}}
case("booked_count_and_last_time_on_face", scene(booked),
     lambda r: r["status"] == "green" and "booked into Self: 3 (last " in r["face"])
waiting = {"summary": {"booked": 3, "last_booked_at": iso(NOW - timedelta(hours=2))}, "rows": {"a": row("booked", 5), "c": row("new", 1.5)}}
case("row_waiting_over_1h_is_yellow", scene(waiting), lambda r: r["status"] == "yellow" and "1 waiting" in r["face"])
fresh = {"summary": {"booked": 0}, "rows": {"c": row("uncertain", 0.3)}}
case("row_waiting_under_1h_stays_green", scene(fresh), lambda r: r["status"] == "green" and "booked into Self: 0" in r["face"])
backfill = {"summary": {"booked": 0, "backfill": 9}, "rows": {"d": row("backfill", 5)}}
case("backfill_held_for_owner_is_not_waiting", scene(backfill), lambda r: r["status"] == "green")
case("no_books_file_yet", scene(None), lambda r: r["status"] == "green" and "booked into Self: 0" in r["face"])
print("ALL GREEN" if not bad else f"{bad} FAILED")
sys.exit(1 if bad else 0)
