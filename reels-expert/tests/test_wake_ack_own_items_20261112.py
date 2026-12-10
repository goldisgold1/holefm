"""Coder 2026-11-12 (Producer ask): wake_ack must take a bot own items from an older wake of the same bot (each item keeps its wake_id),
still refuse another bot items, and the wakes view must show the wake_id of each stuck item."""
import sys, json, tempfile, contextlib
from datetime import datetime, timezone, timedelta
sys.path.insert(0, "core")
import wake_dispatch as WD
now = datetime.now(timezone.utc); old = (now - timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
def it(i, bot, w): return {"id": i, "bot": bot, "state": "woken", "wake_id": w, "woken_at": old, "kind": "reel_job", "ref": i, "created_at": old}
D = {"wakes": {"W_OLD": {"bot": "producer", "item_ids": ["a1"]}, "W_NEW": {"bot": "producer", "item_ids": ["a2"]},
               "W_AN": {"bot": "analyst", "item_ids": ["b1"]}},
     "items": {"a1": it("a1", "producer", "W_OLD"), "a2": it("a2", "producer", "W_NEW"), "b1": it("b1", "analyst", "W_AN")},
     "bots": {}, "events": []}
@contextlib.contextmanager
def fake_lock():
    yield D
WD._locked = fake_lock; WD._read = lambda: D
WD._event = lambda *a, **k: None
ok = True
try:
    r = WD.ack("W_NEW", ["a1", "a2"], "skipped", "producer", note="t")
    ok &= r["items"].get("a1") == "skipped" and r["items"].get("a2") == "skipped"
except Exception as e:
    print("own-older-wake refused:", e); ok = False
try:
    WD.ack("W_NEW", ["b1"], "skipped", "producer"); print("foreign accepted"); ok = False
except ValueError:
    pass
D["items"]["a1"]["state"] = "woken"
try:
    v = WD.wake_log()["bots"]["producer"]
    sw = v.get("stuck_wake_ids") or {}
    ok &= sw.get("a1") == "W_OLD"
except Exception as e:
    print("view error:", type(e).__name__, e); ok = False
print("ALL PASS" if ok else "FAIL"); sys.exit(0 if ok else 1)
