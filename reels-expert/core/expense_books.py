"""Expense books: the Finances bot's ledger rows booked into Vincent's Self Business book, each exactly once (empire-hud-1117
Task 5d; plan docs/superpowers/plans/2026-11-17-empire-hud.md).

SOURCE   the OpenBot host's 5-min status push (/usr/local/bin/tracker-status-push.py -> goals MCP tracker_status_push) carries
         expenses.new_rows: ledger rows not yet acknowledged by hole.fm (date, amount, currency, merchant, category, type, hash),
         max 100 per push. core/tracker_actions.status_push hands them to ingest() BEFORE it answers, so the host only marks a
         row sent once it is stored here (a lost answer just re-sends it; ingest is keyed by the hash).
ONCE     key = the row hash (sha256 of date|account|merchant|amount|currency|source_email_id on the host). state/expense_books.json
         rows[hash].state: new -> pending (written BEFORE the Self call) -> booked. Self entry id = "holefm-exp:<hash>" (Self's
         accounting_entries primary key, so Self itself refuses a second insert). A call that raises, or a run that died
         mid-call (row left "pending"), makes the row "uncertain": the next run reads Self (read only) for that entry id first,
         marks it booked if it is there, and only then retries. 5 tries max, then held.
WRITE    Self's own accounting:post (AccountingService.post, the same native post hole-mcp's self_accounting_entry_add runs), through
         core/self_link.rpc signed in as Vincent. hole.fm holds no owner OAuth token for the hole-mcp gateway, and the write
         sockets re-verify the original OAuth request, so the gateway path is not reachable from a timer.
RULES    business rows only (personal rows belong to the household book: skipped). Income / transfer / debt / card-status /
         refund rows are not expenses (the sale feed owns income): skipped. Category: ledger category -> Self expense category
         by CATEGORY_MAP, anything else -> the book's default expense category; the ledger category is always in the
         description. Amount = the row's own amount and currency, kind "expense" (positive amount, Self makes the account line
         negative). A row whose currency is not the book base, or not the paying account's currency, is skipped "needs a rate"
         (never a guessed rate). Account: config account_id, else the Business book's open bank/cash account in that currency;
         none = held "no account" (a person picks one).
DATES    rows dated >= book_from (2026-11-10: the first day after the Gmail sign-in broke) book. Older rows are back-fill: held
         until config backfill_from covers them, and then skipped if Self already has the same date + amount (+merchant).
LIMITS   ingest 100 rows per push; run books max 100 rows; 30 s per Self call (self_link); state keeps 5000 rows.
HEALTH   rows[...] + summary {booked, last_booked_at, last_run_at, waiting, ...}. System Tracker box expense_feed shows
         "booked into Self: N (last <time>)" and goes yellow when a bookable row waits over 1 h.

    python3 -m core.expense_books run [--dry]      (reels-expense-books.timer, every 15 min)
    python3 -m core.expense_books status
Writes only state/expense_books.json and Self Business-book entries "holefm-exp:*". UNPINNED. Never prints merchants or amounts
in its run summary (counts, categories and per-currency totals only)."""
from __future__ import annotations

import fcntl
import json
import os
import re
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = Path(os.environ.get("EXPENSE_BOOKS_STATE_DIR") or ROOT / "state")
STORE = STATE / "expense_books.json"
LOCK = STATE / "expense_books.lock"
CONFIG = STATE / "expense_books_config.json"

PERSON = "Vincent"
BOOK = "accounting_book_business"
ID_PREFIX = "holefm-exp:"
PUSH_CAP = 100          # TARGET: rows per push (the host sends at most this many too)
RUN_CAP = 100           # TARGET: Self posts per run
MAX_TRIES = 5           # TARGET
KEEP_ROWS = 5000        # TARGET
WAIT_YELLOW_H = 1.0     # TARGET (tracker)
DEFAULTS = {"book_from": "2026-11-10", "backfill_from": None, "account_id": None}
CATEGORY_MAP = {"software": "Software", "subscriptions": "Software", "saas": "Software", "food": "Food",
                "food-allocation": "Food", "meals": "Food", "loss": "Unexpected Loss", "bank-fee": "Transfer fees",
                "fees": "Transfer fees", "transfer-fee": "Transfer fees"}
NOT_EXPENSE = ("income", "transfer-in", "transfer-out", "transfer", "debt", "debt-paid", "debt-status", "card-status", "refund",
               "owner", "payout")
HASH_RE = re.compile(r"^[0-9a-f]{64}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
AMOUNT_RE = re.compile(r"^\d{1,13}(\.\d{1,4})?$")
WAITING = ("new", "pending", "uncertain")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _parse(s) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


# ---- store (one JSON file, flock'd short sections; the Self call runs outside the lock)
def _load() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("rows", {})
    d.setdefault("summary", {})
    return d


def _save(d: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    rows = d["rows"]
    if len(rows) > KEEP_ROWS:   # drop the oldest final rows first (a booked hash is also refused by Self's own id)
        final = sorted((h for h, r in rows.items() if r.get("state") in ("booked", "skipped")), key=lambda h: rows[h].get("received_at") or "")
        for h in final[: len(rows) - KEEP_ROWS]:
            rows.pop(h, None)
    fd, tmp = tempfile.mkstemp(dir=str(STATE), prefix=".expense_books.")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, 0o600)
    os.replace(tmp, STORE)


class _Locked:
    def __enter__(self):
        STATE.mkdir(parents=True, exist_ok=True)
        self.fh = open(LOCK, "a+")
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        self.d = _load()
        return self.d

    def __exit__(self, et, ev, tb):
        try:
            if et is None:
                _save(self.d)
        finally:
            fcntl.flock(self.fh, fcntl.LOCK_UN)
            self.fh.close()


def config() -> dict:
    try:
        c = json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        c = {}
    return {**DEFAULTS, **{k: v for k, v in c.items() if k in DEFAULTS}}


# ---- ingest (called by core/tracker_actions.status_push inside the goals MCP)
def _clean(r: dict) -> dict | None:
    if not isinstance(r, dict):
        return None
    h = str(r.get("hash") or "")
    d = str(r.get("date") or "")[:10]
    if not HASH_RE.match(h) or not DATE_RE.match(d):
        return None
    return {"hash": h, "date": d, "amount": str(r.get("amount") or "").strip()[:24], "currency": str(r.get("currency") or "").strip().upper()[:10],
            "merchant": str(r.get("merchant") or "").strip()[:120], "category": str(r.get("category") or "").strip().lower()[:60],
            "type": str(r.get("type") or "").strip().lower()[:20]}


def ingest(rows, now: datetime | None = None) -> dict:
    """Store new ledger rows (keyed by hash, add-only). At most PUSH_CAP rows per call; the rest are refused (the host re-sends
    them, since only stored hashes come back in 'stored')."""
    if not isinstance(rows, list):
        raise ValueError("new_rows must be a list")
    now = now or _now()
    took = rows[:PUSH_CAP]
    out = {"added": 0, "known": 0, "bad": 0, "capped": max(0, len(rows) - PUSH_CAP), "stored": []}
    with _Locked() as d:
        for r in took:
            c = _clean(r)
            if not c:
                out["bad"] += 1
                continue
            out["stored"].append(c["hash"])
            if c["hash"] in d["rows"]:
                out["known"] += 1
                continue
            d["rows"][c["hash"]] = {"row": c, "state": "new", "received_at": _iso(now), "tries": 0}
            out["added"] += 1
        d["summary"]["last_ingest_at"] = _iso(now)
    return out


# ---- Self (live): read only through self_link's read-only SQLite, write through Self's own accounting:post
class LiveSelf:
    def __init__(self):
        sys.path[:0] = [str(ROOT / "core"), str(ROOT)]
        import self_link as SL  # noqa: PLC0415
        self.SL = SL

    def _con(self):
        return self.SL.connect(PERSON)

    def read(self) -> dict:
        c = self._con()
        try:
            base = (c.execute("select base_currency from accounting_books where id=?", (BOOK,)).fetchone() or [None])[0]
            acc = [dict(zip(("id", "name", "kind", "currency", "archived"), r)) for r in
                   c.execute("select id,name,kind,currency,archived from accounting_accounts where book_id=?", (BOOK,))]
            cat = [dict(zip(("id", "name", "kind", "system_key", "archived"), r)) for r in
                   c.execute("select id,name,kind,system_key,archived from accounting_categories where book_id=?", (BOOK,))]
        finally:
            c.close()
        return {"base": base, "accounts": acc, "categories": cat}

    def has(self, entry_id: str) -> bool:
        c = self._con()
        try:
            return c.execute("select 1 from accounting_entries where id=?", (entry_id,)).fetchone() is not None
        finally:
            c.close()

    def similar(self, day: str, minor: int, merchant: str) -> tuple[int, int]:
        """Back-fill check: Business-book entries on that ICT/UTC date with an account line of that amount -> (n, n naming the merchant)."""
        c = self._con()
        try:
            rows = c.execute("select e.id, e.description from accounting_entries e join accounting_lines l on l.entry_id=e.id "
                             "where e.book_id=? and substr(e.occurred_at,1,10) between date(?, '-1 day') and date(?, '+1 day') "
                             "and l.account_id is not null and abs(l.native_amount)=? and e.status!='reversed'",
                             (BOOK, day, day, minor)).fetchall()
        finally:
            c.close()
        m = (merchant or "").lower()[:12]
        return len(rows), sum(1 for _i, desc in rows if m and m in str(desc or "").lower())

    def post(self, inp: dict):
        return self.SL.rpc(PERSON, "accounting:post", inp, timeout=30)


# ---- the rule for one row (pure)
def _minor(amount: str, cur: str) -> int:
    q = Decimal(amount)
    return int(q) if cur in ("VND", "JPY", "KRW") else int((q * 100).to_integral_value())


def plan(row: dict, books: dict, cfg: dict) -> tuple[str, str, dict | None]:
    """-> ("book", note, Self input) | ("skip", reason, None) | ("hold", reason, None) | ("backfill", reason, None)."""
    cat = row.get("category") or ""
    if row.get("type") != "business":
        return "skip", f"{row.get('type') or 'untyped'} row: not the Business book", None
    if any(cat == p or cat.startswith(p + "-") for p in NOT_EXPENSE):
        return "skip", f"ledger category {cat}: not an expense", None
    amt = row.get("amount") or ""
    if not AMOUNT_RE.match(amt) or Decimal(amt) <= 0:
        return "skip", "no usable amount", None
    cur = row.get("currency") or ""
    base = books.get("base")
    if cur != base:
        return "skip", f"needs a rate: {cur or 'no currency'} row, Business book base {base}", None
    if row["date"] < str(cfg.get("book_from") or "0000"):   # back-fill waits for the owner first (not counted as waiting)
        if not cfg.get("backfill_from") or row["date"] < str(cfg["backfill_from"]):
            return "backfill", f"back-fill before {cfg.get('book_from')}: waiting for the owner's go", None
    accts = [a for a in books.get("accounts") or [] if not a.get("archived")]
    acct = next((a for a in accts if a["id"] == cfg.get("account_id")), None) if cfg.get("account_id") else \
        next((a for a in accts if a.get("currency") == cur and a.get("kind") in ("bank", "cash")), None)
    if not acct:
        return "hold", f"no {cur} bank/cash account in Self's Business book (set account_id in state/expense_books_config.json)", None
    if acct.get("currency") != cur:
        return "skip", f"needs a rate: {cur} row, paying account in {acct.get('currency')}", None
    cats =[c for c in books.get("categories") or [] if c.get("kind") == "expense" and not c.get("archived")]
    want = CATEGORY_MAP.get(cat)
    sc = next((c for c in cats if want and c.get("name") == want), None)
    note = ""
    if not sc:
        sc = next((c for c in cats if c.get("system_key") == "expense_default"), None)
        note = f"unmapped ledger category {cat or '(none)'} -> default"
        if not sc:
            return "hold", "the Business book has no default expense category", None
    desc = f"{row.get('merchant') or 'Expense'} · ledger category: {cat or '(none)'} · hole.fm expense ledger [{ID_PREFIX}{row['hash'][:12]}]"
    inp = {"id": ID_PREFIX + row["hash"], "kind": "expense", "bookId": BOOK, "accountId": acct["id"], "categoryId": sc["id"],
           "amount": amt, "occurredAt": f"{row['date']}T12:00:00+07:00", "description": desc[:200], "status": "posted"}
    return "book", note or f"ledger category {cat} -> {sc['name']}", inp


# ---- the run (reels-expense-books.timer)
def _set(h: str, **kw) -> None:
    with _Locked() as d:
        r = d["rows"].get(h)
        if r is not None:
            r.update(kw)


def run(client=None, dry: bool = False, now: datetime | None = None, limit: int = RUN_CAP) -> dict:
    now = now or _now()
    cfg = config()
    client = client or LiveSelf()
    d = _load()
    todo = sorted((h for h, r in d["rows"].items() if r.get("state") in (*WAITING, "held", "backfill")),
                  key=lambda h: (d["rows"][h]["row"].get("date") or "", h))
    out = {"dry": dry, "at": _iso(now), "booked": 0, "would_book": 0, "checked_uncertain": 0, "found_after_uncertain": 0,
           "uncertain": 0, "skipped": Counter(), "held": Counter(), "backfill": 0, "categories": Counter(), "totals": Counter(),
           "backfill_in_self": 0, "backfill_merchant_match": 0, "considered": 0, "backfill_by_month": Counter(),
           "backfill_in_self_by_month": Counter(), "backfill_categories": Counter(), "backfill_totals": Counter()}
    books = client.read()
    for h in todo[:limit]:
        rec = d["rows"][h]
        row, eid = rec["row"], ID_PREFIX + h
        out["considered"] += 1
        if rec.get("state") in ("pending", "uncertain"):
            if dry:
                out["uncertain"] += 1
                continue
            out["checked_uncertain"] += 1
            if client.has(eid):
                out["found_after_uncertain"] += 1
                _set(h, state="booked", booked_at=_iso(now), entry_id=eid, note="found in Self after an uncertain call")
                continue
        verdict, note, inp = plan(row, books, cfg)
        if verdict == "skip":
            out["skipped"][note.split(":")[0]] += 1
            if not dry:
                _set(h, state="skipped", note=note, decided_at=_iso(now))
            continue
        if verdict in ("hold", "backfill"):
            if verdict == "backfill":
                out["backfill"] += 1
                try:
                    n, nm = client.similar(row["date"], _minor(row["amount"], row["currency"]), row.get("merchant") or "")
                except (InvalidOperation, ValueError, AttributeError):
                    n, nm = 0, 0
                out["backfill_in_self"] += bool(n)
                out["backfill_merchant_match"] += bool(nm)
                mon = row["date"][:7]
                out["backfill_by_month"][mon] += 1
                out["backfill_in_self_by_month"][mon] += bool(n)
                out["backfill_categories"][CATEGORY_MAP.get(row.get("category") or "", "Operating expenses (default)")] += 1
                out["backfill_totals"][f"{mon} {row['currency']}"] += Decimal(row["amount"])
            else:
                out["held"][note.split(" (")[0]] += 1
            if not dry:
                _set(h, state=verdict, note=note, decided_at=_iso(now))
            continue
        if rec.get("tries", 0) >= MAX_TRIES:
            out["held"]["too many tries"] += 1
            if not dry:
                _set(h, state="held", note=f"{MAX_TRIES} tries without a confirmed entry; last error: {rec.get('error')}")
            continue
        cat_name = note.split("-> ")[-1]
        if dry:
            out["would_book"] += 1
            out["categories"][cat_name] += 1
            out["totals"][row["currency"]] += Decimal(row["amount"])
            continue
        _set(h, state="pending", tries=rec.get("tries", 0) + 1, attempt_at=_iso(now), entry_id=eid, note=note)
        try:
            client.post(inp)
        except Exception as e:  # noqa: BLE001  Self may have taken it: never re-post without reading Self first
            _set(h, state="uncertain", error=f"{type(e).__name__}: {str(e)[:200]}")
            out["uncertain"] += 1
            continue
        _set(h, state="booked", booked_at=_iso(now), error=None)
        out["booked"] += 1
        out["categories"][cat_name] += 1
        out["totals"][row["currency"]] += Decimal(row["amount"])
    if not dry:
        with _Locked() as dd:
            rows = dd["rows"].values()
            booked = [r for r in rows if r.get("state") == "booked"]
            dd["summary"].update(last_run_at=_iso(now), booked=len(booked),
                                 last_booked_at=max((r.get("booked_at") or "" for r in booked), default=None) or None,
                                 waiting=sum(1 for r in rows if r.get("state") in WAITING or (r.get("state") == "held")),
                                 backfill=sum(1 for r in rows if r.get("state") == "backfill"),
                                 skipped=sum(1 for r in rows if r.get("state") == "skipped"))
    out["totals"] = {k: str(v) for k, v in out["totals"].items()}
    out["backfill_totals"] = {k: str(v) for k, v in out["backfill_totals"].items()}
    for k in ("skipped", "held", "categories", "backfill_by_month", "backfill_in_self_by_month", "backfill_categories"):
        out[k] = dict(out[k])
    return out


def waiting(d: dict, now: datetime | None = None) -> tuple[int, float | None]:
    """Rows a run should have booked (new / pending / uncertain / held) -> (count, oldest wait in hours since received)."""
    now = now or _now()
    ages = []
    for r in (d.get("rows") or {}).values():
        if r.get("state") in WAITING or r.get("state") == "held":
            t = _parse(r.get("received_at"))
            ages.append((now - t).total_seconds() / 3600 if t else 0.0)
    return len(ages), (max(ages) if ages else None)


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "status":
        d = _load()
        print(json.dumps({"summary": d["summary"], "states": dict(Counter(r.get("state") for r in d["rows"].values())),
                          "waiting": waiting(d)}, indent=1))
        return 0
    if cmd == "run":
        res = run(dry="--dry" in argv)
        print(json.dumps(res, indent=1, default=str))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
