"""empire-hud-1117 Task 1 break-tests: the sale feed (core/sale_feed.py).
Temp state dir, stubbed Stacked reads (/net_period + /net_ledger) and a stub stacked_net.json; no live file or Stacked call.
Run: python3 tests/test_sale_feed_1117.py [path to sale_feed.py]"""
import importlib.util, json, os, sys, tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1] if "tests" in str(Path(__file__).resolve()) else Path("/home/admin/reels-expert")
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "sale_feed.py"
TMP = Path(tempfile.mkdtemp())
os.environ["SALE_FEED_STATE_DIR"] = str(TMP)
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
ICT = ZoneInfo("Asia/Bangkok")

bad = 0
def case(name, ok, got=""):
    global bad
    bad += not ok
    print("PASS" if ok else "FAIL", name, "" if ok else str(got)[:400])

spec = importlib.util.spec_from_file_location("sale_feed_t", SRC)
SF = importlib.util.module_from_spec(spec)
spec.loader.exec_module(SF)

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=ICT)
def z(d):
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

(TMP / "stacked_net.json").write_text(json.dumps({"fans": [
    {"fan": "f_whale", "net": 180.0, "account_ids": {"ig_main": 1.0}},
    {"fan": "f_small", "net": 20.0, "account_ids": {"ig_2": 1.0}},
]}))

TX = []          # what the stub /net_period returns (status kept so a non-paid row can be tested)
LEDGER_TX = []   # what the stub /net_ledger returns (fan-hashed)
MEMBERS = [{"fan": "f_whale", "spend": 250.0}, {"fan": "f_small", "spend": 20.0}]
CALLS = {"ledger": 0}

def fetch(start, end):
    rows = [t for t in TX if z(start) <= t["at"] < z(end)]
    return {"transactions": [dict(t) for t in rows], "capped": False, "read_at": z(NOW)}

def ledger():
    CALLS["ledger"] += 1
    return {"creators": [{"members": MEMBERS, "transactions": LEDGER_TX}]}

def add(tid, at, typ, net, fan=None, status="succeeded"):
    TX.append({"id": tid, "at": z(at), "type": typ, "net": net, "status": status})
    if fan and status == "succeeded":
        LEDGER_TX.append({"fan": fan, "at": z(at), "type": typ, "net": net})

def rows():
    p = TMP / "sale_feed.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []

# 1. same tx read twice -> one row (Review Focus 1)
add("T1", NOW - timedelta(hours=1), "tip", 45.0, fan="f_whale")
SF.run(now=NOW, fetch=fetch, ledger=ledger)
SF.run(now=NOW + timedelta(minutes=5), fetch=fetch, ledger=ledger)
r = [x for x in rows() if x["id"] == "sale:T1"]
case("test_same_tx_twice_one_row", len(r) == 1, rows())
case("a second read with nothing new does not call /net_ledger again", CALLS["ledger"] == 1, CALLS)

# 2. whale flag (R-WHALE: lifetime spend over $200) + the fan -> account join
case("test_whale_flag: spend $250 fan is a whale", bool(r) and r[0]["whale"] is True and r[0]["account"] == "ig_main", r)
add("T2", NOW - timedelta(minutes=50), "ppv_message", 9.0, fan="f_small")
add("T3", NOW - timedelta(minutes=40), "membership", 4.5)              # no buyer id in the ledger
SF.run(now=NOW + timedelta(minutes=10), fetch=fetch, ledger=ledger)
by = {x["id"]: x for x in rows()}
case("test_whale_flag: a $20 fan is not a whale", by.get("sale:T2", {}).get("whale") is False and by["sale:T2"]["kind"] == "ppv"
     and by["sale:T2"]["account"] == "ig_2", by.get("sale:T2"))
case("a sale with no fan match is 'untraced', never guessed", by.get("sale:T3", {}).get("account") == "untraced", by.get("sale:T3"))
case("kinds come from the Stacked type (membership -> sub)", by.get("sale:T3", {}).get("kind") == "sub", by.get("sale:T3"))
case("a whale's sale has kind whale", by["sale:T1"]["kind"] == "whale", by["sale:T1"])

# 3. a non-paid status gives no row
add("T4", NOW - timedelta(minutes=30), "tip", 100.0, fan="f_small", status="failed")
SF.run(now=NOW + timedelta(minutes=15), fetch=fetch, ledger=ledger)
case("test_failed_tx_skipped", not any(x["id"].startswith("sale:T4") for x in rows()), rows())

# 4. refund (Review Focus 2): a refund transaction is a negative row, kind refund
add("T5", NOW - timedelta(minutes=20), "refund", 45.0, fan="f_whale")
SF.run(now=NOW + timedelta(minutes=20), fetch=fetch, ledger=ledger)
r5 = [x for x in rows() if x["id"] == "sale:T5"]
case("test_refund_is_negative", len(r5) == 1 and r5[0]["net"] < 0 and r5[0]["kind"] == "refund", r5)
# a counted sale that Stacked no longer lists as succeeded (refunded / charged back) -> one -$ row after two misses in a row
TX[:] = [t for t in TX if t["id"] != "T2"]
SF.run(now=NOW + timedelta(minutes=25), fetch=fetch, ledger=ledger)
case("one missed read is not yet a refund (a flaky read must not post -$)", not any(x["id"] == "sale:T2:refund" for x in rows()), rows())
SF.run(now=NOW + timedelta(minutes=30), fetch=fetch, ledger=ledger)
SF.run(now=NOW + timedelta(minutes=35), fetch=fetch, ledger=ledger)
rr = [x for x in rows() if x["id"] == "sale:T2:refund"]
case("a vanished sale gives exactly one -$ refund row", len(rr) == 1 and abs(rr[0]["net"] + 9.0) < 1e-9 and rr[0]["kind"] == "refund", rr)

# 5. today's rows add up to the stacked_month total for today (same call path, same rule)
add("T0", NOW - timedelta(days=1, hours=2), "tip", 30.0, fan="f_small")   # yesterday ICT: in the feed window, not in today's total
SF.run(now=NOW + timedelta(minutes=40), fetch=fetch, ledger=ledger)
d0 = NOW.replace(hour=0, minute=0)
month_today = round(sum(float(t["net"]) for t in fetch(d0, NOW + timedelta(minutes=40))["transactions"]
                        if t.get("status", "succeeded") == "succeeded" and t["type"] not in ("refund",)), 2) \
    - sum(float(t["net"]) for t in TX if t["type"] == "refund")
feed_today = round(sum(x["net"] for x in rows() if datetime.fromisoformat(x["at"].replace("Z", "+00:00")) >= d0), 2)
case("test_total_matches_month", abs(feed_today - month_today) <= 0.01, (feed_today, month_today, rows()))

# 6. Stacked down (Review Focus 3): no rows, the last good read time is kept, age grows
h0 = SF.health(now=NOW + timedelta(minutes=40))
def down(start, end):
    raise OSError("connection refused")
n0 = len(rows())
SF.run(now=NOW + timedelta(minutes=100), fetch=down, ledger=ledger)
h1 = SF.health(now=NOW + timedelta(minutes=100))
case("Stacked down: no new rows", len(rows()) == n0, rows()[n0:])
case("Stacked down: read_at stays the last good read and age_min is 60", h1["read_at"] == h0["read_at"] and 59.5 <= h1["age_min"] <= 60.5
     and h1.get("error"), (h0, h1))

# 7. recent(since) for the HUD
rec = SF.recent((NOW - timedelta(minutes=45)).timestamp())
case("recent(since) returns only rows at/after since", rec and all(x["id"] != "sale:T1" for x in rec) and any(x["id"] == "sale:T5" for x in rec),
     [x["id"] for x in rec])
case("rows carry the plan shape", all({"id", "at", "kind", "net", "account", "whale"} <= set(x) for x in rows()), rows()[:1])

# 8. dry run writes nothing
TX.append({"id": "T9", "at": z(NOW + timedelta(minutes=101)), "type": "tip", "net": 5.0, "status": "succeeded"})
n1 = len(rows())
out = SF.run(now=NOW + timedelta(minutes=102), fetch=fetch, ledger=ledger, dry=True)
case("--dry finds the new sale but writes no row", len(rows()) == n1 and any(x["id"] == "sale:T9" for x in out.get("new") or []), out)
sys.exit(1 if bad else 0)
