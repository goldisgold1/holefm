"""Market Machine Plan 1, Task 4: stuck_watch cross-check. The nightly fingerprint job (reels-fingerprints, 03:30 ICT) feeds the
market map; if its last write is over 48 h old (or it never wrote), the Morning Report STUCK block says so in plain words.
Usage: python tests/test_stuck_fingerprints_mm1.py"""
import os, sys
from datetime import datetime, timezone
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
import stuck_watch as SW  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


if not hasattr(SW, "fingerprints_stale"):
    print("FAIL K0 stuck_watch.fingerprints_stale exists")
    sys.exit(1)
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
check("K1 a run 10 h ago is fine", SW.fingerprints_stale({"at": "2026-11-28T02:00:00Z"}, NOW) is None)
got = SW.fingerprints_stale({"at": "2026-11-25T20:00:00Z"}, NOW)
check("K2 a run over 48 h ago is a plain warning", got and "fingerprint" in got.lower() and "64 h" in got, got)
got = SW.fingerprints_stale(None, NOW)
check("K3 never ran -> a warning, not a crash", got and "never" in got.lower(), got)
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
