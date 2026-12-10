"""clrq-1115: marketing_source_filter_queue status=unreviewed must list what clear_loop counts as waiting (re-judge,
person pick, recheck), and the clear wake note must fit the 200 characters a one-off keeps. Read-only (stubs, no writes)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import source_filter_view as V  # noqa: E402
import source_video_fit as S  # noqa: E402

fails = 0


def check(name, ok):
    global fails
    print(("PASS " if ok else "FAIL ") + name)
    fails += 0 if ok else 1


Q = {"items": [
    {"content_id": "ig:AAAAAAAAAA1", "status": "rejected", "handle": "x", "created_at": "2026-11-10T00:00:00Z"},
    {"content_id": "ig:AAAAAAAAAA2", "status": "rejected", "handle": "x", "created_at": "2026-11-10T00:00:00Z"},
    {"content_id": "ig:AAAAAAAAAA3", "status": "accepted", "person_pick": True, "handle": "y", "created_at": "2026-11-10T00:00:00Z"},
]}
_read0, _todo0 = V._read, S.todo
V._read = lambda path, default=None: Q if path == V.QUEUE else _read0(path, default)
S.todo = lambda *a, **k: [Q["items"][0], Q["items"][2]]
try:
    o = V.overview(status="unreviewed", max_age_days=0)
    ids = {r["id"]: r for r in o.get("items") or o.get("rows") or []} if ("items" in o or "rows" in o) else None
    if ids is None:   # find the list of rows in the result
        lst = next(v for v in o.values() if isinstance(v, list) and v and isinstance(v[0], dict) and "read_why" in v[0])
        ids = {r["id"]: r for r in lst}
    check("re-judge Reel listed as unreviewed", "ig:AAAAAAAAAA1" in ids and ids["ig:AAAAAAAAAA1"]["read_why"] == "re_judge")
    check("person pick listed", "ig:AAAAAAAAAA3" in ids and ids["ig:AAAAAAAAAA3"]["read_why"] == "person_pick")
    check("rejected Reel not flagged stays hidden", "ig:AAAAAAAAAA2" not in ids)
    check("waiting_for_read count", o["counts"].get("waiting_for_read") == 2)
    n = S.clear_note(230)
    check("clear note <= 200 chars and names the filter", len(n) <= 200 and "status=unreviewed" in n)
finally:
    V._read, S.todo = _read0, _todo0
print(f"{5 - fails}/5")
sys.exit(1 if fails else 0)
