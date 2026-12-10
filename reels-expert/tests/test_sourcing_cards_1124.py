"""sourcing-1124b (Vincent: "it still show here wtf"): any Decide card held at the Sources step lives in the Sourcing step, not Decide.
 T1 a Doctor stuck item at station 'sources' (S2 Sources has not moved) is not a Decide card, and comes back in sourcing_cards
 T2 an ask whose step is Sources is not a Decide card, and comes back in sourcing_cards
 T3 other cards stay in Decide and the 'need you' count only counts them
 T4 today's sourcing step carries the moved cards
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


items = [{"key": "s1", "bot": "Chief of Staff", "title": "Test: C2 Production (owner override)", "what_happened": "C2 Production sources stay held", "options": []},
         {"key": "r1", "bot": "Producer", "title": "Approve the remake for EC04", "what_happened": "render failed twice", "options": []}]
doctor = [{"id": "goal_ceo_sources", "owner": "Vincent", "station": "sources", "label": "S2 Sources has not moved"},
          {"id": "post_gate", "owner": "Vincent", "station": "posted", "label": "post gate read missing"}]
out = DV.cards("Vincent", items, doctor)
keys = [c["key"] for c in out["cards"]]
moved = [c["key"] for c in out.get("sourcing_cards") or []]
check("T1 stuck Sources item leaves Decide", "doctor:goal_ceo_sources" not in keys and "doctor:goal_ceo_sources" in moved, (keys, moved))
check("T2 Sources ask leaves Decide", "s1" not in keys and "s1" in moved, (keys, moved))
check("T3 others stay, count only them", keys == ["r1", "doctor:post_gate"] and out["yours"] == 2 and out["count"] == 2, out)
sup = TV.with_asks({"ready": 1, "ready_need": 2, "clusters": []}, [], out.get("sourcing_cards"))
src = next((s for s in TV.vincent_steps(sup, None, None) if s.get("key") == "sourcing"), {})
check("T4 sourcing step carries the cards", [c["key"] for c in (src.get("supply") or {}).get("cards") or []] == moved, src)
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
