"""Sale feed: every real Stacked sale as one row, once (empire-hud-1117 Task 1; plan docs/superpowers/plans/2026-11-17-empire-hud.md).

Why: Vincent's Self HUD pops real money the moment it lands. Money is real only: rows come from Stacked's own transactions, never
interpolated, never rolled between reads.

SOURCE   the read helper /net_period (same call path and rule as core/stacked_month.py: succeeded transactions, netCreatorUnitAmount
         / 100, occurredAt in the window), window = the start of YESTERDAY ICT to now (today's sales + late refunds of yesterday's).
         /net_ledger (fan-hashed, ~20 Stacked calls) is read ONLY when a new transaction id shows up, to join the sale to its fan.
JOIN     ledger tx (at, type, net) -> fan -> state/stacked_net.json fans[].account_ids (largest share >= 0.5) -> account, else
         "untraced". R-WHALE (core/money_views.py): member spend over $200, or the fan's ledger NET over $200. The HoleAI
         "Whales" list holds raw Stacked user ids and the ledger hashes them, so list membership cannot be joined here.
         money2-1202 C-MN05: the read helper now hashes the Whales list members' Stacked ids the same way (creators[].whales,
         staged helper change); a listed fan is a whale under $200 too. A helper without the field = as before.
         money2-1202 C-MN01: a sale the ledger marks as made through a Stacked paid link (paid_link: the Telegram seller's
         "For cutie" links) is the Telegram seller's (account "telegram_seller"), never the fan's entry account.
ONCE     key = the Stacked transaction id (row id "sale:<tx>"). Rows are appended (O_APPEND, one write per row, fsync) under a
         flock; an id already in the file is never written again.
REFUND   a transaction typed refund / chargeback / dispute, or with a negative net, is a negative row kind "refund". A sale we
         counted that Stacked stops listing as succeeded (inside the read window, read not capped) for 2 reads in a row gets ONE
         row "sale:<tx>:refund" with the negative amount (one flaky read never posts -$).
HEALTH   state/sale_feed_health.json: read_at = the last GOOD read (kept when Stacked is down), error = the last failure.
         System Tracker box sale_feed: yellow over 20 min, red over 60 min. The HUD shows no pop when the feed is over 20 min old.
TIMER    reels-sale-feed.timer, every 5 min: 1 /net_period call per run (2 days of transactions), /net_ledger only on a new sale.

    python3 -m core.sale_feed [--dry]
Read only towards Stacked; writes only state/sale_feed.jsonl + state/sale_feed_health.json. UNPINNED."""
from __future__ import annotations

import fcntl
import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = Path(os.environ.get("SALE_FEED_STATE_DIR") or ROOT / "state")
FEED = STATE / "sale_feed.jsonl"
HEALTH = STATE / "sale_feed_health.json"
LOCK = STATE / "sale_feed.lock"
ICT = ZoneInfo("Asia/Bangkok")
LEDGER_URL = "http://127.0.0.1:8798/net_ledger"
TOKEN = Path("/opt/hole-mcp/private/stacked-read.token")
WHALE_USD = 200.0                     # R-WHALE (core/money_views.py WHALE_USD)
SELLER_ID = "telegram_seller"         # money2-1202 C-MN01: the stacked_net row for paid-link sales
MISSES_FOR_REFUND = 2                 # reads in a row a counted sale must be gone before it is a refund
REFUND_TYPES = ("refund", "chargeback", "dispute", "reversal")
PAID = ("succeeded", "paid", None, "")
KIND = {"membership": "sub", "subscription": "sub", "tip": "tip", "ppv_message": "ppv", "ppv": "ppv", "post_purchase": "ppv",
        "message": "ppv", "paid_link": "ppv"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _z(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts(s) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def _rd(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(p: Path, d: dict) -> None:
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


# ------------------------------------------------------------------ Stacked reads (default call paths)
def _fetch_period(start: datetime, end: datetime) -> dict:
    """/net_period through core/stacked_month.py's own fetch (same helper, token and rule)."""
    sys.path.insert(0, str(HERE))
    import stacked_month as SM
    return SM.fetch(start, end)


def _fetch_ledger() -> dict:
    req = urllib.request.Request(LEDGER_URL, headers={"x-stacked-read-token": TOKEN.read_text().strip()})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


# ------------------------------------------------------------------ the log
def load_rows() -> list[dict]:
    try:
        lines = FEED.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for ln in lines:
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue          # a torn last line (crash mid-write) is skipped, never fatal
    return out


def _append(rows: list[dict]) -> None:
    fd = os.open(FEED, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        for r in rows:
            os.write(fd, (json.dumps(r, ensure_ascii=False) + "\n").encode("utf-8"))
        os.fsync(fd)
    finally:
        os.close(fd)


# ------------------------------------------------------------------ join
def _fan_index(ledger: dict | None) -> tuple[dict, dict, dict]:
    """(at, type, net) -> fan; fan -> member spend; fan -> ledger NET total; plus fan -> sorted membership times."""
    by_key, spend, net = {}, {}, {}
    subs: dict = {}
    paid: dict = {}
    listed: set = set()
    for c in (ledger or {}).get("creators") or []:
        listed.update(x for x in c.get("whales") or [] if isinstance(x, str) and x)
        for m in c.get("members") or []:
            if m.get("fan") and m.get("spend") is not None:
                spend[m["fan"]] = float(m["spend"])
        for t in c.get("transactions") or []:
            f = t.get("fan")
            if not f:
                continue
            key = (str(t.get("at")), str(t.get("type")), round(float(t.get("net") or 0), 2))
            by_key.setdefault(key, f)
            if t.get("paid_link"):
                paid[key] = True
            net[f] = net.get(f, 0.0) + float(t.get("net") or 0)
            if t.get("type") in ("membership", "subscription"):
                subs.setdefault(f, []).append(str(t.get("at")))
    return by_key, spend, {"net": net, "subs": subs, "paid": paid, "listed": listed}


def _account(fan: str | None, fans: dict) -> str:
    acc = (fans.get(fan) or {}).get("account_ids") or {}
    if not acc:
        return "untraced"
    a, share = max(acc.items(), key=lambda kv: float(kv[1] or 0))
    return a if float(share or 0) >= 0.5 else "untraced"


def _row(t: dict, idx, fans: dict, read_at: str) -> dict:
    by_key, spend, extra = idx
    typ = str(t.get("type") or "")
    raw = round(float(t.get("net") or 0), 2)
    refund = typ.lower() in REFUND_TYPES or raw < 0
    key = (str(t.get("at")), typ, raw)
    fan = by_key.get(key)
    paid = bool((extra.get("paid") or {}).get(key))
    whale = bool(fan) and ((spend.get(fan) or 0) > WHALE_USD or (extra["net"].get(fan) or 0) > WHALE_USD
                           or fan in (extra.get("listed") or ()))
    kind = KIND.get(typ, typ or "sale")
    if kind == "sub" and fan and any(a < str(t.get("at")) for a in extra["subs"].get(fan) or []):
        kind = "renewal"
    if refund:
        kind = "refund"
    elif whale:
        kind = "whale"
    return {"id": f"sale:{t['id']}", "tx": str(t["id"]), "at": str(t.get("at")), "kind": kind, "type": typ,
            "net": -abs(raw) if refund else raw,
            "account": SELLER_ID if paid else (_account(fan, fans) if fan else "untraced"), "whale": whale,
            "paid_link": paid, "read_at": read_at}


# ------------------------------------------------------------------ run
def run(now: datetime | None = None, fetch=None, ledger=None, dry: bool = False) -> dict:
    """One read: new sales and refunds appended once. Never raises on a Stacked failure (health says so)."""
    now = (now or _now()).astimezone(timezone.utc)
    fetch = fetch or _fetch_period
    ledger = ledger or _fetch_ledger
    start = (now.astimezone(ICT) - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    STATE.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        health = _rd(HEALTH, {}) or {}
        try:
            r = fetch(start, now)
        except Exception as exc:  # noqa: BLE001  Stacked or the helper is down: keep the last good read time
            health.update(error=f"{type(exc).__name__}: {str(exc)[:160]}", failed_at=_z(now))
            if not dry:
                _write_json(HEALTH, health)
            return {"ok": False, "error": health["error"], "new": []}
        read_at = _z(now)
        rows = load_rows()
        seen = {x["id"] for x in rows}
        txs = [t for t in r.get("transactions") or [] if t.get("id") and t.get("status") in PAID]
        new_tx = [t for t in txs if f"sale:{t['id']}" not in seen]
        idx = ({}, {}, {"net": {}, "subs": {}})
        ledger_err = None
        if new_tx:
            try:
                idx = _fan_index(ledger())
            except Exception as exc:  # noqa: BLE001  the sale still counts, untraced
                ledger_err = f"{type(exc).__name__}: {str(exc)[:120]}"
        fans = {f.get("fan"): f for f in (_rd(STATE / "stacked_net.json", {}) or {}).get("fans") or [] if f.get("fan")}
        new = [_row(t, idx, fans, read_at) for t in sorted(new_tx, key=lambda t: str(t.get("at")))]
        # a counted sale Stacked no longer lists as succeeded -> one refund row after MISSES_FOR_REFUND reads in a row
        listed = {str(t["id"]) for t in txs}
        misses = dict(health.get("misses") or {})
        if not r.get("capped"):
            for x in rows:
                if x.get("kind") == "refund" or x["id"].endswith(":refund") or x.get("net", 0) <= 0:
                    continue
                at = _ts(x.get("at"))
                if not at or at < start or at >= now or x.get("tx") in listed or f"{x['id']}:refund" in seen:
                    misses.pop(x.get("tx"), None)
                    continue
                misses[x["tx"]] = int(misses.get(x["tx"]) or 0) + 1
                if misses[x["tx"]] >= MISSES_FOR_REFUND:
                    new.append({**x, "id": f"{x['id']}:refund", "kind": "refund", "net": -abs(float(x["net"])), "whale": x.get("whale", False),
                                "refund_of": x["id"], "refund_seen_at": read_at, "read_at": read_at})
                    misses.pop(x["tx"], None)
            for k in [k for k in misses if k in listed]:
                misses.pop(k, None)
        health = {"read_at": read_at, "ok": True, "error": None, "ledger_error": ledger_err, "misses": misses,
                  "window_from": _z(start), "listed": len(txs), "capped": bool(r.get("capped")), "rows": len(rows) + len(new)}
        if not dry:
            if new:
                _append(new)
            _write_json(HEALTH, health)
        return {"ok": True, "new": new, "read_at": read_at, "listed": len(txs), "ledger_error": ledger_err}


def recent(since_ts: float) -> list[dict]:
    """Rows whose sale time is at/after since_ts (epoch seconds), oldest first."""
    out = []
    for x in load_rows():
        at = _ts(x.get("at"))
        seen = _ts(x.get("refund_seen_at")) if x.get("refund_of") else None
        t = max(at, seen) if at and seen else at
        if t and t.timestamp() >= since_ts:
            out.append(x)
    return sorted(out, key=lambda x: str(x.get("refund_seen_at") or x.get("at")))


def health(now: datetime | None = None) -> dict:
    h = _rd(HEALTH, {}) or {}
    ra = _ts(h.get("read_at"))
    now = now or _now()
    return {"read_at": h.get("read_at"), "age_min": round((now - ra).total_seconds() / 60, 1) if ra else None,
            "error": h.get("error"), "failed_at": h.get("failed_at")}


# ------------------------------------------------------------------ webhook writes (empire-hud-1117 Task 6, core/stacked_webhook.py)
def record(t: dict, buyer_fan: str | None = None, source: str = "webhook", now: datetime | None = None) -> dict | None:
    """One Stacked transaction (the /net_period shape: id, at, type, net) -> the SAME row run() would write, once, under the
    poll's lock and key "sale:<tx>". The fan comes from the webhook's buyer (hashed like the read helper), joined to an account
    through state/stacked_net.json; no ledger call. Returns the row, or None when it was already logged / not a paid tx."""
    if not t.get("id") or t.get("status") not in PAID:
        return None
    read_at = _z(now or _now())
    STATE.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        if f"sale:{t['id']}" in {x.get("id") for x in load_rows()}:
            return None
        fans = {f.get("fan"): f for f in (_rd(STATE / "stacked_net.json", {}) or {}).get("fans") or [] if f.get("fan")}
        idx: tuple = ({}, {}, {"net": {}, "subs": {}})
        if buyer_fan:
            key = (str(t.get("at")), str(t.get("type") or ""), round(float(t.get("net") or 0), 2))
            idx = ({key: buyer_fan}, {}, {"net": {buyer_fan: float((fans.get(buyer_fan) or {}).get("net") or 0)}, "subs": {}})
        row = {**_row(t, idx, fans, read_at), "source": source}
        _append([row])
        return row


def record_refund(tx: str, source: str = "webhook", now: datetime | None = None) -> dict | None:
    """A whole refund of a sale we counted -> the same "sale:<tx>:refund" row run()'s miss rule writes (minus the counted NET),
    once. A sale never counted gets nothing (as in run())."""
    read_at = _z(now or _now())
    STATE.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        rows = load_rows()
        ids = {x.get("id") for x in rows}
        if f"sale:{tx}:refund" in ids:
            return None
        x = next((r for r in rows if r.get("id") == f"sale:{tx}" and r.get("kind") != "refund" and float(r.get("net") or 0) > 0), None)
        if not x:
            return None
        row = {**x, "id": f"{x['id']}:refund", "kind": "refund", "net": -abs(float(x["net"])), "whale": x.get("whale", False),
               "refund_of": x["id"], "refund_seen_at": read_at, "read_at": read_at, "source": source}
        _append([row])
        return row


def main() -> int:
    dry = "--dry" in sys.argv
    out = run(dry=dry)
    print(json.dumps({"dry": dry, "ok": out.get("ok"), "error": out.get("error"), "listed": out.get("listed"),
                      "new": [{k: x.get(k) for k in ("id", "at", "kind", "net", "account", "whale")} for x in out.get("new") or []],
                      "ledger_error": out.get("ledger_error"), "health": health()}, indent=1))
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
