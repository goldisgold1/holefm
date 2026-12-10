"""decide-1124 thread rules (each fails on a stub that breaks it):
 T1 your own words go to the ASKING bot (Analyst -> analyst; unknown asker -> chief) and the card stays open, waiting on the bot
 T2 nothing is recorded when the relay refuses (no fake 'sent')
 T3 the bot's reply (reply_to = our relay id) lands on the same card and makes it your turn, with its proposal; a reply to
    something else never lands; the same reply twice lands once
 T4 a bot silent past SLOW_H is flagged slow
 T5 nothing in this module solves the question (close only marks the thread done)
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import decide_thread as DT  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK  " if ok else "FAIL") + " " + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


tmp = Path(tempfile.mkdtemp())
DT.STORE = tmp / "decide_threads.json"
sent = []


def send(text, to):
    sent.append((to, text))
    return 200, {"id": f"rid-{len(sent)}"}


check("T1 asker -> bot", (DT.bot_of("Analyst"), DT.bot_of("Chief of Staff"), DT.bot_of("Reel factory guard (R-RENDER-CAP)")) == ("analyst", "chief", "chief"))
NOW = time.time()
t = DT.discuss("Vincent", "pb:1", "New cluster? she catches him staring", "Analyst", ["Yes", "No"], "Only if 3 creators are US", send, NOW)
check("T1 sent to the analyst with my words", sent and sent[0][0] == "analyst" and "Only if 3 creators are US" in sent[0][1], sent)
v = DT.view("pb:1", NOW)
check("T1 card open, waiting on bot", v and v["waiting_on"] == "bot" and v["proposal"] is None, v)
check("T1 relay id never shown", "relay_id" not in json.dumps(v), v)

try:
    DT.discuss("Vincent", "pb:2", "x", "Analyst", [], "hi", lambda text, to: (503, {}), NOW)
    check("T2 refusal raises", False)
except ValueError:
    check("T2 refusal raises", True)
check("T2 nothing recorded on refusal", DT.view("pb:2", NOW) is None, DT.view("pb:2", NOW))

rows = [{"id": "r9", "reply_to": "rid-1", "text": "OK: I will make it a cluster only with 3 US creators. Approve?", "at": "2026-11-24T04:00:00.000Z"},
        {"id": "r10", "reply_to": "something-else", "text": "unrelated", "at": "2026-11-24T04:00:00.000Z"}]
check("T3 one reply lands", DT.sync(rows) == 1)
check("T3 same reply twice lands once", DT.sync(rows) == 0)
v = DT.view("pb:1", NOW)
check("T3 your turn with the proposal", v["waiting_on"] == "you" and v["proposal"].startswith("OK: I will"), v)
check("T3 turns in order", [x["who"] for x in v["turns"]] == ["Vincent", "analyst"], v["turns"])

DT.discuss("Vincent", "pb:3", "y", "Strategist", [], "change plan", send, NOW - 7 * 3600)
check("T4 silent 7 h -> slow", DT.view("pb:3", NOW)["slow_h"] == 7, DT.view("pb:3", NOW))
check("T4 fresh -> not slow", DT.view("pb:1", NOW)["slow_h"] is None)
DT.close("pb:1")
check("T5 close marks done only", json.loads(DT.STORE.read_text())["pb:1"]["waiting_on"] == "done")
src = (Path(DT.__file__)).read_text(encoding="utf-8")
check("T5 module never touches problems", "import problems" not in src and "PB.update" not in src)
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
