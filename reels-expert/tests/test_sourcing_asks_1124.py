"""sourcing-1124 (Vincent: "instead of those decisions like needing more source ... it show up in sourcing instead of being in decision"):
 S1 a source request ("NC9 needs 13 more sources", "New creator handles for C2", "Send new C5 source Reel links") is never a Decide card
 S2 a real decision still is a Decide card
 S3 source requests come back as one Sourcing row per cluster: how many more, every key (duplicates close together), the Mark done option
 S4 today's sourcing step carries those rows (Vincent's Reel sourcing, Elle's Reel supply watch)
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import decide_view as DV  # noqa: E402
import today_view as TV  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


OPTS = [{"label": "Mark done", "action": "done"}, {"label": "Move to tomorrow", "action": "tomorrow"}]
items = [
    {"key": "a1", "bot": "Board", "title": "NC9 needs 13 more sources for Stage A: add creators who post this format", "options": OPTS},
    {"key": "a2", "bot": "Board", "title": "NC9 needs 13 more sources for Stage A: add creators who post this format", "options": OPTS},
    {"key": "b1", "bot": "Board", "title": "New creator handles for C2: 1.6 weeks of sources left (need ~11)", "options": OPTS},
    {"key": "c1", "bot": "Strategist", "title": "Send new C5 source Reel links (Instagram only) for @scarlett.isz.rose", "options": list(reversed(OPTS))},
    {"key": "d1", "bot": "Chief of Staff", "title": "Test: Direct Everyday Address x Talking Head · Production (owner override)", "options": OPTS},
]
out = DV.cards("Vincent", items, [])
keys = [c["key"] for c in out["cards"]]
check("S1 source requests are not Decide cards", not ({"a1", "a2", "b1", "c1"} & set(keys)), keys)
check("S2 a real decision stays", keys == ["d1"], keys)
asks = DV.sourcing_asks(items)
by = {a["cluster"]: a for a in asks}
check("S3 one row per cluster", sorted(by) == ["C2", "C5", "NC9"], asks)
check("S3 need read from the title", by.get("NC9", {}).get("need") == 13 and by.get("C2", {}).get("need") == 11, asks)
check("S3 duplicates close together", sorted(by.get("NC9", {}).get("keys") or []) == ["a1", "a2"], asks)
check("S3 the Mark done option per key", by.get("C5", {}).get("done") == {"c1": 1} and by.get("NC9", {}).get("done") == {"a1": 0, "a2": 0}, asks)
sup = {"ready": 1, "ready_need": 2, "clusters": []}
st = TV.vincent_steps(TV.with_asks(sup, asks), None, None)
src = next((s for s in st if s.get("key") == "sourcing"), {})
check("S4 Vincent's sourcing step carries the rows", [a["cluster"] for a in (src.get("supply") or {}).get("asks") or []] == ["NC9", "C2", "C5"], src)
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
