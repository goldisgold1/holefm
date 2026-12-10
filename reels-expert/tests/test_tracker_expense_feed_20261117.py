"""expense_feed: the Finances bot's ledger (finances/finances-ledger.csv on the OpenBot host) must get new rows.
Nov 17: the "Daily money log (Gmail)" routine failed every day from Nov 10 (Google token expired) and the ledger's newest row
stayed Nov 9 for 8 days; only a yellow "failed routine" line on openbot_agents showed it.
Red when the newest ledger row is 3 or more days old (ICT dates), green otherwise; grey while the OpenBot push has no part.
Run: python3 tests/test_tracker_expense_feed_20261117.py [path to system_tracker.py]"""
import importlib.util, json, sys, tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "system_tracker.py"
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("st_under_test", SRC)
st = importlib.util.module_from_spec(spec)
spec.loader.exec_module(st)

CFG = {"red_days": 3}
ICT = timezone(timedelta(hours=7))
TODAY = datetime.now(ICT).date()


def day(n):
    return (TODAY - timedelta(days=n)).isoformat()


def scene(expenses, pushed_h=0.05):
    tmp = Path(tempfile.mkdtemp())
    status = {"at": (datetime.now(timezone.utc) - timedelta(hours=pushed_h)).isoformat(timespec="seconds"), "host": "openbot"}
    if expenses is not None:
        status["expenses"] = expenses
    (tmp / "system_tracker_ext.json").write_text(json.dumps({"openbot": {"received_at": status["at"], "status": status}}))
    st.STATE = tmp
    fn = st.CHECKS.get("expense_feed")
    if fn is None:
        return None
    return fn(st.Ctx(), CFG)


FAIL_RUN = {"name": "Daily money log (Gmail)", "status": "failed", "at": "2026-11-17T14:00:25Z",
            "error": "Google refused token refresh for all three Gmail accounts (token expired or revoked), so no mail was read."}
OK_RUN = {"name": "Daily money log (Gmail)", "status": "succeeded", "at": "2026-11-17T14:00:25Z", "error": None}
bad = 0


def case(name, r, ok):
    global bad
    good = r is not None and ok(r)
    bad += not good
    print("PASS" if good else "FAIL", name, (r or {}).get("status"), (r or {}).get("face"))


# 1 the Nov 17 state: newest row 8 days old, routine failing on Google sign-in -> red, names the age and the run error
case("stale ledger is red and names the failing run",
     scene({"rows": 58, "newest_row_date": day(8), "last_run": FAIL_RUN}),
     lambda r: r["status"] == "red" and r["value"] == 8 and "8 days" in r["face"] and "token" in r["face"])

# 2 exactly 3 days without a new row -> red (the edge)
case("3 days without a row is red",
     scene({"rows": 58, "newest_row_date": day(3), "last_run": OK_RUN}),
     lambda r: r["status"] == "red" and r["value"] == 3)

# 3 a row 2 days old -> green
case("2-day-old row is green",
     scene({"rows": 60, "newest_row_date": day(2), "last_run": OK_RUN}),
     lambda r: r["status"] == "green" and r["value"] == 2)

# 4 a row today -> green
case("row today is green",
     scene({"rows": 61, "newest_row_date": day(0), "last_run": OK_RUN}),
     lambda r: r["status"] == "green" and r["value"] == 0)

# 5 ledger missing or empty -> red, never a crash
case("empty ledger is red",
     scene({"rows": 0, "newest_row_date": None, "last_run": FAIL_RUN}),
     lambda r: r["status"] == "red")

# 6 the OpenBot push has no expenses part yet -> grey (pending), never a crash
case("no expenses part is grey",
     scene(None),
     lambda r: r["status"] == "grey")

# 7 the part failed on the OpenBot host -> grey
case("broken part is grey",
     scene({"error": "OSError: boom"}),
     lambda r: r["status"] == "grey")

# 8 the OpenBot push itself is stale -> grey (no false green from an old read)
case("stale push is grey",
     scene({"rows": 61, "newest_row_date": day(0), "last_run": OK_RUN}, pushed_h=2),
     lambda r: r["status"] == "grey")

sys.exit(1 if bad else 0)
