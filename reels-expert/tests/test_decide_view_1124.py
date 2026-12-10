"""decide-1124: rules of the Decide-now widget (each fails on a stub that breaks it).
 R1 the count is the length of the list it shows (asks + this person's stuck items), never another source
 R2 only this person's uncleared Doctor items; Elle's / code's / cleared ones never show for Vincent
 R3 an ask keeps its options in order with what each does and which is recommended (answers go through /api/inbox/answer by index)
 R4 the chain step it holds is marked held; codes like 'Bottleneck: S4 ...' and (R-...) are cleaned out of the words
 R5 pictures only come from the resolver; a card with no cluster has none (never invented)
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import decide_view as DV  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK  " if ok else "FAIL") + " " + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


INBOX = [{"key": "pb:1", "bot": "Analyst", "level": "high", "age_h": 120,
          "title": "New cluster: she catches the viewer staring - Bottleneck: S4 Cluster pick - structure sits in the bank (R-DEFAULTS)",
          "what_happened": "6 Reels from 5 creators do this, like NC14 would.", "deadline": "2026-11-26",
          "options": [{"label": "Yes, create the cluster", "changes": "Becomes a cluster", "recommended": True},
                      {"label": "No, keep watching", "changes": "Nothing changes"}]}]
DOC = [{"id": "render_cap", "station": "made", "label": "Reels held at the render cap", "fix": "raise or keep", "n": 7, "oldest_h": 8,
        "owner": "Vincent", "cleared": False, "level": 1},
       {"id": "goal", "station": "sources", "label": "S2 Sources has not moved", "fix": "answer the loop card", "n": 1, "oldest_h": 24,
        "owner": "Vincent", "cleared": False, "level": 2},
       {"id": "pix", "station": "pvr", "label": "Pixel reads not back", "owner": "Elle", "cleared": False, "level": 3},
       {"id": "code", "station": "made", "label": "source pack", "owner": "code", "cleared": False, "level": 3},
       {"id": "old", "station": "made", "label": "old", "owner": "Vincent", "cleared": True, "level": 3}]
calls = []


def pics(text):
    calls.append(text)
    return [{"thumb": "t.jpg", "embed": "e"}] if "NC14" in text else []


v = DV.cards("Vincent", INBOX, DOC, pics)
check("R1 count = cards shown", v["count"] == len(v["cards"]) == 2, (v["count"], len(v["cards"])))
check("R1 asks counted", v["asks"] == 1, v["asks"])
keys = [c["key"] for c in v["cards"]]
check("R2 only Vincent's uncleared stuck items", keys == ["pb:1", "doctor:render_cap"] and [c["key"] for c in v["sourcing_cards"]] == ["doctor:goal"], keys)
a = v["cards"][0]
check("R3 options in order with index", [(o["i"], o["label"]) for o in a["options"]] == [(0, "Yes, create the cluster"), (1, "No, keep watching")], a["options"])
check("R3 recommended marked", a["options"][0]["rec"] and not a["options"][1]["rec"], a["options"])
check("R4 jargon cleaned from title", "Bottleneck" not in a["title"] and "R-DEFAULTS" not in a["title"], a["title"])
check("R4 held step = Vertical pick", any(f["held"] and f["name"] == "Vertical pick" for f in a["flow"]), a["flow"])
r = [c for c in v["cards"] if c["key"] == "doctor:render_cap"][0]
check("R4 stuck held at Making", any(f["held"] and f["name"] == "Making" for f in r["flow"]), r["flow"])
check("R5 pictures from resolver", a["pics"] == [{"thumb": "t.jpg", "embed": "e"}], a["pics"])
check("R5 no cluster -> no pictures", r["pics"] == [], r["pics"])
e = DV.cards("Elle", INBOX[:0], DOC, pics)
check("R2 Elle sees only hers", [c["key"] for c in e["cards"]] == ["doctor:pix"], [c["key"] for c in e["cards"]])
check("empty -> count 0", DV.cards("Vincent", [], [], pics)["count"] == 0)
w = DV.cards("Vincent", INBOX, [], pics, lambda k: {"waiting_on": "bot", "turns": [{"who": "Vincent", "text": "x"}]})
check("R6 waiting on its bot = not your turn", w["cards"][0]["turn"] == "bot" and w["yours"] == 0, (w["cards"][0]["turn"], w["yours"]))
y = DV.cards("Vincent", INBOX, [], pics, lambda k: {"waiting_on": "you", "proposal": "p"})
check("R6 bot answered = your turn", y["cards"][0]["turn"] == "you" and y["yours"] == 1, y["yours"])

# actions-1124: stuck cards carry real answers (no Ask-the-Doctor dead end)
HELD = [{"ec": "C5-PROD-20261029-EC01", "paid": 3, "cap": 2, "label": "C5 EC01"}]
LOOPS = [{"id": "PB-1", "title": "Loop: S2", "what": "the Strategist got one order", "default": "keep as is by 2026-11-26"}]
DOC2 = [{"id": "render_cap", "station": "made", "label": "Reels held at the render cap", "owner": "Vincent", "cleared": False, "level": 1},
        {"id": "goal_ceo_sources", "station": "sources", "label": "S2 Sources has not moved", "owner": "Vincent", "cleared": False, "level": 2}]
w = DV.cards("Vincent", [], DOC2, pics, None, HELD, LOOPS)
rc = [c for c in w["cards"] if c["key"] == "doctor:render_cap"][0]
check("R7 render card lists each held Reel with Remake/Skip/Park", [o["label"] for o in rc["reels"][0]["options"]] == ["Remake once more", "Skip this source", "Park"], rc["reels"])
lc = [c for c in w["sourcing_cards"] if c["key"] == "doctor:goal_ceo_sources"][0]
check("R7 loop card answers its open card", lc["problem"] == "PB-1" and lc["options"], lc)
check("R7 deadline dict is plain words", DV._deadline({"date": None, "label": "no deadline", "late": False}) == "", DV._deadline({"date": None}))
d, c = DV.api_get("Bot")
check("not a person -> 403", c == 403, (c, d))
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
