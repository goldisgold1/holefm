"""held-1124 (Vincent: "What the fuck is this bullshit"): the render-cap card asks only what is still his to decide, with the reason.
 H1 a Reel the server already default-skipped (no answer in 24 h, Producer moved on) is not asked again
 H2 a Reel still held keeps its row, with the person's own words as the reason ("Elle: ...")
 H3 no held Reel left = no render-cap card in Decide
 H4 the wake-cap note is status, not a decision: never a Decide card
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import decide_view as DV  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


D = {"C2-PROD-20261027-EC14": {"state": "fix", "history": [
        {"action": "reject", "by": "Elle", "note": "not have video"},
        {"action": "fix", "by": "Elle (Review send-back)", "note": "regenarate without caption (her Review send-back of Nov 10 16:32 UTC, applied by sendback-ok-1111)"},
        {"action": "rewake", "by": "server", "note": "approved, never made (no job, no render): Producer reminded 1/2"}]},
     "C5-PROD-20261029-EC01": {"state": "waiting", "default_skipped_at": "2026-11-12T23:02:25Z", "history": []},
     "C1-REPAIR-20261112-EC04": {"state": "waiting", "default_skipped_at": "2026-11-13T17:11:26Z", "history": []}}
held = DV.held_from(D, lambda ec: (2, 2))
check("H1 default-skipped Reels are not asked again", [r["ec"] for r in held] == ["C2-PROD-20261027-EC14"], held)
check("H2 the reason is the person's own words", held and held[0].get("why") == "Elle: regenarate without caption", held)
doc = [{"id": "render_cap", "owner": "Vincent", "station": "made", "label": "Reels held at the render cap"},
       {"id": "wake_cap", "owner": "Vincent", "station": "plan", "label": "bots hit their daily wake cap"},
       {"id": "x", "owner": "Vincent", "station": "made", "label": "something real"}]
keys = [c["key"] for c in DV.cards("Vincent", [], doc, held=[])["cards"]]
check("H3 no held Reel = no render-cap card", "doctor:render_cap" not in keys, keys)
check("H4 wake cap is never a Decide card", "doctor:wake_cap" not in keys and "doctor:x" in keys, keys)
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
