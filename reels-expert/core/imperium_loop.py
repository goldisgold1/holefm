"""imperium_loop (DEV-04, Dec 7 2026): 6h Imperium intelligence orchestrator.

Safely chains:
  1. premise_harvester -> state/premise_bank.json
  2. plasmid_bank      -> state/winning_plasmids.json (+ ensures state/buyer_triggers.json at 0600)
  3. desire_money      -> state/desire_money.json (CEO-only, 0600)

Guardrails:
  - $0 paid API spend.
  - Exclusive file lock at state/.imperium_loop.lock (non-blocking by default).
  - Strictly preserves 0600 permissions on state/desire_money.json and state/buyer_triggers.json.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CORE_DIR = Path(__file__).resolve().parent
if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

STATE = ROOT / "state"
CEO_ONLY_FILES = ("desire_money.json", "buyer_triggers.json")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _atomic_write_json(path: Path, data: Any, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def enforce_ceo_permissions(state_dir: Path) -> dict[str, str]:
    """Enforce 0600 permissions on CEO-only state files if they exist."""
    perms: dict[str, str] = {}
    for fname in CEO_ONLY_FILES:
        p = state_dir / fname
        if p.exists():
            os.chmod(p, 0o600)
            perms[fname] = oct(p.stat().st_mode & 0o777)
    return perms


def run(
    state_dir: Path | None = None,
    *,
    offline: bool = False,
    timeout: float = 6.0,
    blocking_lock: bool = False,
) -> dict[str, Any]:
    """Run premise_harvester -> plasmid_bank -> desire_money under state/.imperium_loop.lock."""
    sdir = Path(state_dir) if state_dir is not None else STATE
    sdir.mkdir(parents=True, exist_ok=True)
    lock_path = sdir / ".imperium_loop.lock"
    started_at = _now()
    t0 = time.monotonic()

    with lock_path.open("a+") as lk:
        flags = fcntl.LOCK_EX if blocking_lock else (fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            fcntl.flock(lk.fileno(), flags)
        except BlockingIOError:
            return {
                "ok": False,
                "skipped": True,
                "reason": "lock_busy",
                "lock_path": str(lock_path),
                "started_at": started_at,
                "finished_at": _now(),
            }

        try:
            steps: dict[str, Any] = {}

            # 1. Premise Harvester -> premise_bank.json
            import premise_harvester as PH

            s1_t0 = time.monotonic()
            labels_path = sdir / "reel_labels.json"
            sourcing_path = sdir / "sourcing.json"
            buyer_triggers_path = sdir / "buyer_triggers.json"
            premise_out = sdir / "premise_bank.json"
            bank = PH.build_premise_bank(
                labels_path=labels_path,
                sourcing_path=sourcing_path,
                offline=offline,
                timeout=timeout,
                buyer_triggers_path=buyer_triggers_path if buyer_triggers_path.exists() else None,
                existing_bank_path=premise_out if premise_out.exists() else None,
            )
            _atomic_write_json(premise_out, bank, mode=0o644)
            steps["premise_harvester"] = {
                "ok": True,
                "output": str(premise_out),
                "generated_at": bank.get("generated_at"),
                "combos": len((bank.get("heuristic_combos_summary") or {}).get("top_combos") or []),
                "elapsed_s": round(time.monotonic() - s1_t0, 3),
            }

            # 2. Plasmid Bank -> winning_plasmids.json (+ ensures buyer_triggers.json 0600)
            import plasmid_bank as PB

            s2_t0 = time.monotonic()
            plasmids = PB.build(state_dir=sdir)
            steps["plasmid_bank"] = {
                "ok": True,
                "output": str(sdir / "winning_plasmids.json"),
                "updated_at": plasmids.get("updated_at"),
                "splicing_cards": len(plasmids.get("splicing_cards") or []),
                "conjugation_packets": len(plasmids.get("conjugation_packets") or []),
                "elapsed_s": round(time.monotonic() - s2_t0, 3),
            }

            # 3. Desire Money -> desire_money.json (CEO-only 0600)
            import desire_money as DM

            s3_t0 = time.monotonic()
            money = DM.build(state_dir=sdir, write_file=True)
            steps["desire_money"] = {
                "ok": True,
                "output": str(sdir / "desire_money.json"),
                "updated_at": money.get("updated_at"),
                "by_desire_count": len(money.get("by_desire") or {}),
                "by_vertical_count": len(money.get("by_vertical") or {}),
                "elapsed_s": round(time.monotonic() - s3_t0, 3),
            }

            perms = enforce_ceo_permissions(sdir)
            return {
                "ok": True,
                "skipped": False,
                "lock_path": str(lock_path),
                "started_at": started_at,
                "finished_at": _now(),
                "elapsed_s": round(time.monotonic() - t0, 3),
                "ceo_permissions": perms,
                "steps": steps,
            }
        finally:
            try:
                fcntl.flock(lk.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Imperium 6h intelligence loop ($0 spend)")
    ap.add_argument("--state-dir", type=Path, default=None, help="Override state directory")
    ap.add_argument("--offline", action="store_true", help="Skip live Reddit HTTP fetches in premise_harvester")
    ap.add_argument("--timeout", type=float, default=6.0, help="HTTP timeout per Reddit request")
    args = ap.parse_args(argv)

    res = run(state_dir=args.state_dir, offline=args.offline, timeout=args.timeout)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if (res.get("ok") or res.get("skipped")) else 1


if __name__ == "__main__":
    raise SystemExit(main())
