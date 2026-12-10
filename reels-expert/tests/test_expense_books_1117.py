"""empire-hud-1117 Task 5d break-tests: ledger rows -> Self Business book (core/expense_books.py) and the OpenBot push's row pick.
Temp state dir and a stub Self (no live Self, no live state file). The push script is loaded from a path and given a temp CSV.
Run: python3 tests/test_expense_books_1117.py [path to expense_books.py] [path to tracker-status-push.py]"""
import csv, hashlib, importlib.util, json, os, sys, tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] if "tests" in str(Path(__file__).resolve()) else Path("/home/admin/reels-expert")
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "expense_books.py"
PUSH = Path(sys.argv[2]) if len(sys.argv) > 2 else None

bad = 0
def case(name, ok, got=""):
    global bad
    bad += not ok
    print("PASS" if ok else "FAIL", name, "" if ok else str(got)[:400])

def fresh():
    t = Path(tempfile.mkdtemp())
    os.environ["EXPENSE_BOOKS_STATE_DIR"] = str(t)
    spec = importlib.util.spec_from_file_location(f"eb_{t.name}", SRC)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m, t

class StubSelf:
    """Business book (USD) with one USD bank account, a USDT crypto account, Software + default expense categories."""
    def __init__(self, crash_after_accept=0, crash_before_accept=0):
        self.entries, self.posts, self.has_calls = {}, [], []
        self.crash_after, self.crash_before = crash_after_accept, crash_before_accept
    def read(self):
        return {"base": "USD",
                "accounts": [{"id": "acct_usdt", "name": "Crypto USDT", "kind": "crypto", "currency": "USDT", "archived": 0},
                             {"id": "acct_card", "name": "Business card", "kind": "bank", "currency": "USD", "archived": 0}],
                "categories": [{"id": "cat_soft", "name": "Software", "kind": "expense", "system_key": None, "archived": 0},
                               {"id": "cat_def", "name": "Operating expenses", "kind": "expense", "system_key": "expense_default", "archived": 0},
                               {"id": "cat_rev", "name": "Revenue", "kind": "income", "system_key": "income_default", "archived": 0}]}
    def has(self, eid):
        self.has_calls.append(eid)
        return eid in self.entries
    def similar(self, day, minor, merchant):
        return 0, 0
    def post(self, inp):
        self.posts.append(inp)
        if self.crash_before:
            self.crash_before -= 1
            raise TimeoutError("socket timed out")
        if inp["id"] in self.entries:          # Self's primary key
            raise RuntimeError("UNIQUE constraint failed: accounting_entries.id")
        self.entries[inp["id"]] = inp
        if self.crash_after:
            self.crash_after -= 1
            raise TimeoutError("socket timed out after Self saved")
        return {"id": inp["id"]}

def row(i=0, **kw):
    r = {"date": "2026-11-12", "amount": "12.50", "currency": "USD", "merchant": f"Vendor {i}", "category": "software", "type": "business"}
    r.update(kw)
    r["hash"] = hashlib.sha256(json.dumps([i, r["date"], r["amount"], r["currency"], r["merchant"]]).encode()).hexdigest()
    return r

def states(m):
    return {h: r["state"] for h, r in json.loads(m.STORE.read_text())["rows"].items()}

# 1 row_books_once: the same row pushed twice and two runs -> one Self post
m, _ = fresh()
s = StubSelf()
r = row(1)
m.ingest([r]); m.ingest([dict(r)])
m.run(client=s); m.run(client=s)
case("row_books_once", len(s.posts) == 1 and len(s.entries) == 1 and list(states(m).values()) == ["booked"], (len(s.posts), states(m)))

# 2 crash_after_accept_marks_uncertain_and_checks: Self saved, the answer was lost -> uncertain; next run reads Self, never re-posts
m, _ = fresh()
s = StubSelf(crash_after_accept=1)
m.ingest([row(2)])
m.run(client=s)
st1 = list(states(m).values())
m.run(client=s); m.run(client=s)
eid = m.ID_PREFIX + row(2)["hash"]
case("crash_after_accept_marks_uncertain_and_checks", st1 == ["uncertain"] and eid in s.has_calls and len(s.posts) == 1
     and list(states(m).values()) == ["booked"], (st1, s.has_calls, len(s.posts), states(m)))
# healthy twin: Self did NOT save -> the check finds nothing, the row is retried once and booked
m, _ = fresh()
s = StubSelf(crash_before_accept=1)
m.ingest([row(3)])
m.run(client=s); m.run(client=s)
case("crash_before_accept_retries_after_check", len(s.posts) == 2 and len(s.entries) == 1 and list(states(m).values()) == ["booked"],
     (len(s.posts), states(m)))
# a run that died mid-call leaves "pending": treated as uncertain (Self read before anything)
m, _ = fresh()
s = StubSelf()
rr = row(4)
m.ingest([rr])
d = json.loads(m.STORE.read_text()); d["rows"][rr["hash"]]["state"] = "pending"; m.STORE.write_text(json.dumps(d))
s.entries[m.ID_PREFIX + rr["hash"]] = {"id": "x"}
m.run(client=s)
case("pending_after_crash_is_checked_not_reposted", len(s.posts) == 0 and list(states(m).values()) == ["booked"], (len(s.posts), states(m)))

# 3 unknown_category_goes_default_with_note
m, _ = fresh()
s = StubSelf()
m.ingest([row(5, category="proxies"), row(6, category="software")])
m.run(client=s)
p5 = next((p for p in s.posts if "Vendor 5" in p.get("description", "")), {})
p6 = next((p for p in s.posts if "Vendor 6" in p.get("description", "")), {})
case("unknown_category_goes_default_with_note", p5.get("categoryId") == "cat_def" and "ledger category: proxies" in p5.get("description", "")
     and p6.get("categoryId") == "cat_soft", s.posts)

# 4 foreign_currency_without_rate_skipped (row currency != book base; and USD row into a USDT account)
m, _ = fresh()
s = StubSelf()
m.ingest([row(7, currency="VND", amount="250000")])
m.run(client=s)
d = json.loads(m.STORE.read_text())["rows"]
case("foreign_currency_without_rate_skipped", not s.posts and all(x["state"] == "skipped" and x["note"].startswith("needs a rate") for x in d.values()), (s.posts, d))
m, t = fresh()
(t / "expense_books_config.json").write_text(json.dumps({"account_id": "acct_usdt"}))
s = StubSelf()
m.ingest([row(8)])
m.run(client=s)
d = json.loads(m.STORE.read_text())["rows"]
case("usd_row_into_usdt_account_needs_rate", not s.posts and all(x["note"].startswith("needs a rate") for x in d.values()), (s.posts, d))

# 5 cap_100_rows: ingest takes 100 of 150 (the rest re-sent by the host), a run posts max 100, the host picks max 100
m, _ = fresh()
s = StubSelf()
res = m.ingest([row(100 + i) for i in range(150)])
n_stored = len(json.loads(m.STORE.read_text())["rows"])
m.ingest([row(300 + i) for i in range(100)])
out = m.run(client=s)
case("cap_100_rows", res["added"] == 100 and res["capped"] == 50 and len(res["stored"]) == 100 and n_stored == 100 and len(s.posts) == 100
     and out["considered"] == 100, (res.get("added"), res.get("capped"), n_stored, len(s.posts)))
if PUSH:
    spec = importlib.util.spec_from_file_location("push_t", PUSH)
    P = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(P)
    f = Path(tempfile.mkdtemp()) / "ledger.csv"
    with open(f, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["date", "account", "merchant", "category", "amount", "currency", "type", "source_email_id", "note"])
        for i in range(150):
            w.writerow([f"2026-11-{10 + i % 9:02d}", "acc", f"M{i}", "software", f"{i + 1}.00", "USD", "business", f"e{i}", "n, with comma"])
        w.writerow(["2026-11-10", "acc", "M0", "software", "1.00", "USD", "business", "e0", "dup of row 0"])
    try:
        a = P.expense_rows(str(f), set())
        b = P.expense_rows(str(f), {x["hash"] for x in a})
        c = P.expense_rows(str(f), {x["hash"] for x in a + b})
    except Exception as e:  # noqa: BLE001
        a, b, c = [], [], [repr(e)[:120]]
    case("push_picks_max_100_new_rows", len(a) == 100 and len(b) == 50 and not c and len({x["hash"] for x in a + b}) == 150
         and set(a[0] if a else {}) == {"date", "amount", "currency", "merchant", "category", "type", "hash"}, (len(a), len(b), len(c)))

# 6 expense_amount_is_expense_kind: kind expense, the row's own positive amount and currency's account, ICT date
m, _ = fresh()
s = StubSelf()
m.ingest([row(9, amount="12.50")])
m.run(client=s)
p = s.posts[0] if s.posts else {}
p = p if isinstance(p, dict) else {}
case("expense_amount_is_expense_kind", p.get("kind") == "expense" and p.get("amount") == "12.50" and p.get("accountId") == "acct_card"
     and p.get("occurredAt", "").startswith("2026-11-12") and p.get("bookId") == "accounting_book_business", p)

# extras: not-an-expense / personal rows never post; back-fill rows wait for the owner's go; dry run writes nothing
m, _ = fresh()
s = StubSelf()
m.ingest([row(10, category="income-ppv"), row(11, type="personal", currency="VND", category="rent"), row(12, date="2026-11-05"),
          row(13, category="refund"), row(14, amount="")])
before = m.STORE.read_text()
dry = m.run(client=s, dry=True)
case("dry_run_writes_nothing", not s.posts and m.STORE.read_text() == before and dry["backfill"] == 1, dry)
m.run(client=s)
d = json.loads(m.STORE.read_text())["rows"]
st = sorted(x["state"] for x in d.values())
case("non_expense_personal_backfill_never_post", not s.posts and st == ["backfill", "skipped", "skipped", "skipped", "skipped"], (s.posts, st))

print("ALL GREEN" if not bad else f"{bad} FAILED")
sys.exit(1 if bad else 0)
