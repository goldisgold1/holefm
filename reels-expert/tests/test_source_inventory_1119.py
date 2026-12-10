"""Vincent Nov 19: "we are not rejecting positioning any more ... every Reel that gets analyzed goes into the cluster bank for other
models". R-SOURCE-INVENTORY: a Reel that misses only the active model's ICP / positioning is inventory, never a reject. So a
no-fit Reel is worth a re-read / re-check whenever its MARKET read is good (US 60+), whatever ICP-01 / POS-01 said."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import source_video_fit as S  # noqa: E402

S.is_grok = lambda r: True
fails = 0
def check(n, c):
    global fails
    print(("ok  " if c else "FAIL"), n); fails += 0 if c else 1

base = {"complete": True, "us": {"score": 72}}
check("ICP + positioning miss, US good -> re-check ok (inventory)", S._recheck_ok({**base, "icp": {"pass": False}, "positioning": {"pass": False}}))
check("US under 60 -> not ok (a real market miss)", not S._recheck_ok({**base, "us": {"score": 40}, "icp": {"pass": True}, "positioning": {"pass": True}}))
check("US not scored -> not ok", not S._recheck_ok({"complete": True, "us": None}))
check("incomplete read -> not ok", not S._recheck_ok({**base, "complete": False}))
sys.exit(1 if fails else 0)
