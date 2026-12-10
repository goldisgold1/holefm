"""Whale sales made on the other platform, logged by hand (R-WHALE-LOG; money2-1202 C-MN04).

R-WHALE-LOG (Vincent Nov 15): "Vincent logs each whale sale made on the other platform by hand, one row a day (date, platform,
amount, source account if known), so NET can be checked against the real money. NET itself stays Stacked-only (Vincent's choice)."

OWNER ONLY. state/whale_log.jsonl (root, 0600). Read by core/owner_pnl.py only (shown beside NET, never inside it); no page, API,
feed, card or bot reads it (tests/test_whale_log_1202.py scans core/ and dashboard/ to keep it that way).
ONCE   the same sale (date, platform, amount, account) is refused a second time, so a repeated message never logs it twice.
UNDO   remove <id> appends a removal row; nothing is ever deleted.
CHECKS date YYYY-MM-DD and not in the future (Thai time); amount a number over 0 and under 100,000 USD; platform 1-40 characters.
CLI (root, from the repo; prints no money to the journal except `list`, run by hand):
    python -m core.whale_log add --date 2026-12-02 --platform OnlyFans --usd 350 [--account @handle] [--note "..."]
    python -m core.whale_log list [--month 2026-12]
    python -m core.whale_log remove <id>"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "state" / "whale_log.jsonl"
ICT = ZoneInfo("Asia/Bangkok")
MAX_USD = 100_000.0


class Refused(Exception):
    pass


def _raw(path: Path) -> list[dict]:
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    out = []
    for ln in lines:
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if isinstance(r, dict):
            out.append(r)
    return out


def rows(path: Path | None = None) -> list[dict]:
    """Logged sales still standing (removed ones left out)."""
    raw = _raw(Path(path or LOG))
    gone = {r.get("removes") for r in raw if r.get("kind") == "removal"}
    return [r for r in raw if r.get("kind") == "sale" and r.get("id") not in gone]


def _append(path: Path, row: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.fchmod(fd, 0o600)
        os.write(fd, (json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8"))
        os.fsync(fd)
    finally:
        os.close(fd)


def _locked(path: Path):
    lk = open(Path(path).with_suffix(".lock"), "a+")
    fcntl.flock(lk, fcntl.LOCK_EX)
    return lk


def add(date: str, platform: str, usd, account: str | None = None, note: str | None = None, by: str = "Vincent",
        now: datetime | None = None, path: Path | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    path = Path(path or LOG)
    try:
        d = datetime.strptime(str(date), "%Y-%m-%d").date()
    except ValueError:
        raise Refused(f"date {date!r} is not YYYY-MM-DD") from None
    if d > now.astimezone(ICT).date():
        raise Refused(f"date {d} is in the future (Thai time)")
    try:
        amt = float(usd)
    except (TypeError, ValueError):
        raise Refused(f"amount {usd!r} is not a number") from None
    if not (0 < amt < MAX_USD) or amt != amt:
        raise Refused(f"amount {amt} must be over 0 and under {MAX_USD:,.0f} USD")
    plat = str(platform or "").strip()
    if not 1 <= len(plat) <= 40:
        raise Refused("platform must be 1-40 characters")
    acct = (str(account).strip() or None) if account else None
    key = json.dumps([d.isoformat(), plat.lower(), round(amt, 2), (acct or "").lower()])
    rid = "wl-" + hashlib.sha256(key.encode()).hexdigest()[:12]
    lk = _locked(path)
    try:
        if any(r.get("id") == rid for r in rows(path)):
            raise Refused(f"this sale is already logged ({rid})")
        row = {"kind": "sale", "id": rid, "date": d.isoformat(), "platform": plat, "usd": round(amt, 2), "account": acct,
               "note": (str(note).strip()[:200] or None) if note else None, "by": by,
               "logged_at": now.strftime("%Y-%m-%dT%H:%M:%SZ")}
        _append(path, row)
        return row
    finally:
        lk.close()


def remove(rid: str, by: str = "Vincent", now: datetime | None = None, path: Path | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    path = Path(path or LOG)
    lk = _locked(path)
    try:
        if not any(r.get("id") == rid for r in rows(path)):
            raise Refused(f"no logged sale {rid}")
        row = {"kind": "removal", "removes": rid, "by": by, "at": now.strftime("%Y-%m-%dT%H:%M:%SZ")}
        _append(path, row)
        return row
    finally:
        lk.close()


def month(path: Path | None, ym: str) -> dict:
    mine = [r for r in rows(path) if str(r.get("date") or "").startswith(ym)]
    return {"month": ym, "usd": round(sum(float(r.get("usd") or 0) for r in mine), 2), "rows": len(mine),
            "platforms": sorted({r.get("platform") for r in mine if r.get("platform")})}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m core.whale_log")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("--date", required=True)
    a.add_argument("--platform", required=True)
    a.add_argument("--usd", required=True)
    a.add_argument("--account")
    a.add_argument("--note")
    ls = sub.add_parser("list")
    ls.add_argument("--month")
    rm = sub.add_parser("remove")
    rm.add_argument("id")
    x = ap.parse_args(argv)
    try:
        if x.cmd == "add":
            r = add(x.date, x.platform, x.usd, x.account, x.note)
            print(f"whale_log: logged {r['id']} ({r['date']}, {r['platform']})")
        elif x.cmd == "remove":
            remove(x.id)
            print(f"whale_log: {x.id} removed (kept in the file as a removal row)")
        else:
            for r in rows():
                if not x.month or str(r.get("date", "")).startswith(x.month):
                    print(json.dumps(r, ensure_ascii=False))
    except Refused as exc:
        print(f"whale_log: refused: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
