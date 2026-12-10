"""chatloop-1122: hole.fm reads the chat app's counts-only summary; Elle gets no numbers; money fit per position version."""
import json
import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

TMP = tempfile.mkdtemp()
os.environ["CHATLOOP_STATE_DIR"] = TMP
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import chat_loop_view as V  # noqa: E402

FAIL = []


def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        FAIL.append(name)


def summary(cid="st_user_1", **o):
    s = {"v": 1, "creatorId": cid, "fans": {"chatted": 22, "ai": 3, "handoff": 4, "human": 15},
         "firstPpv": {"n": 3, "d": 22, "need": 50, "state": "collecting", "text": "still collecting 22/50", "byAi": 0, "byHuman": 3},
         "repeat": {k: {"n": 1, "d": 1, "need": 30, "state": "collecting", "text": "still collecting 1/30"} for k in ("all", "human", "aiAlone")},
         "whales": {"n": 1, "usd": 200}, "revenue": {"ppvUsd": 569, "perFanUsd": 25.86, "aiUsd": 0, "humanUsd": 569},
         "cost": {"aiSpendUsd": 4.2, "perSaleUsd": None, "perRevenueUsd": None},
         "human": {"blind": {"n": 0, "d": 0, "need": 80, "state": "collecting", "text": "still collecting 0/80"}, "judge": {"calibrated": False}, "style": None, "botAsksPer1000": None, "fanMsgs": 2379},
         "loop": {"changesThisWeek": 2, "trials": 0, "lostThisWeek": 3, "proposals": 1, "reviewDue": True, "lastCycleAt": 1},
         "lost": {"no_reply": 1}, "readable": {"stacked": 5, "telegram": 16},
         "cohorts": [{"week": "2026-11-09", "chatted": 4, "firstPpv": 1, "matured": 0, "repeat": 0, "usd": 40},
                     {"week": "2026-11-16", "chatted": 6, "firstPpv": 1, "matured": 0, "repeat": 0, "usd": 60}], "items": []}
    s.update(o)
    return s


def db_with(rows):
    p = os.path.join(tempfile.mkdtemp(), "w.sqlite")
    db = sqlite3.connect(p)
    db.execute("create table records(kind text,id text,creator_id text,data text,updated_at int,primary key(kind,id))")
    for r in rows:
        db.execute("insert into records values('meta',?,?,?,0)", (f"chat_loop_summary:{r['creatorId']}", r["creatorId"], json.dumps(r)))
    db.execute("insert into records values('message','m1','c',?,0)", (json.dumps({"content": "a made up message"}),))
    db.commit()
    db.close()
    return p


Path(TMP, "model_pages.json").write_text(json.dumps({"models_key": [["M1", "scarlett"]], "pages": {"M1": {"holeai_id": "st_user_1"}}}))
Path(TMP, "models.json").write_text(json.dumps({"models": {"M1": {"id": "M1", "name": "Scarlett"}}}))

check("no db -> empty, no raise", V.summaries("/nope/x.sqlite") == [])
p = db_with([summary()])
rows = V.summaries(p)
check("reads the summary rows only", len(rows) == 1 and rows[0]["creatorId"] == "st_user_1")
n = V.OPENS["n"]
V.summaries(p)
check("second call inside 300 s does not reopen the file", V.OPENS["n"] == n)

c = V.card("Vincent", rows, {"text": "3 of 11 due (rate at 30 due)"}, {"positioning": [{"model": "Scarlett", "pos": "POS-01", "live_at": "2026-11-15"}]},
           datetime(2026, 11, 22, tzinfo=timezone.utc))
m = c["models"][0]
check("model name from model_pages", m["model"] == "M1" and m["name"] == "Scarlett")
check("collecting passes through with no rate", m["first_ppv"]["text"] == "still collecting 22/50" and "rate" not in m["first_ppv"])
check("three repeat stats", set(m["repeat"]) == {"all", "human", "ai_alone"})
check("card JSON has no message text", "a made up message" not in json.dumps(c))
mf = m["money_fit"]
check("money fit without fan rows reads 0 fans, never invents", mf["fans"] == 0 and mf["verdict"] == "line not set")
check("money line not set -> says so", mf["verdict"] == "line not set")

e = V.card("Elle", rows)
blob = json.dumps(e)
check("Elle gets no money keys", e["models"] == [] and not any(k in blob for k in ("whales", "per_fan", "revenue", "cost")))

# the money gate per position (Vincent: sample size, how many fans buy in a period, how much per fan, think about whales)
def fans(n, buyers, usd, arrived="2026-10-01", whale_usd=None, repeat=0, whales=1):
    rows = [{"arrived": arrived, "u7": 0, "u14": 0, "u30": 0, "bought30": False, "repeat14": False, "whale": False} for _ in range(n)]
    for i in range(buyers):
        rows[i].update(u30=usd, u14=usd, u7=usd, bought30=True, repeat14=i < repeat)
    if whale_usd:
        for k in range(1, whales + 1):
            rows[-k].update(u30=whale_usd, u14=whale_usd, u7=whale_usd, bought30=True, whale=True)
    return rows

pos = {"pos": "POS-01", "live_at": "2026-09-30"}
NOW = datetime(2026, 11, 22, tzinfo=timezone.utc)
none = V.money_fit(summary(fanRows=fans(9, 0, 0, whale_usd=374)), pos, V.gate_line(), NOW)
check("line not set: says so, still shows the per-fan numbers", none["verdict"] == "line not set" and none["matured"] == 9)
check("one whale is capped at $200 in money per fan, and shown apart", none["per_fan_usd"] == round(200 / 9, 2) and none["per_fan_raw_usd"] == round(374 / 9, 2)
      and none["whales"]["n"] == 1 and none["whales"]["usd"] == 374)
Path(TMP, "pmf_money_gate.json").write_text(json.dumps({"fans_min": 50, "window_days": 30, "per_fan_usd": 10}))
line = V.gate_line()
check("the line is set with fans, days and $ per fan", line["set"] and line["window_days"] == 30)
check("under the sample: collecting n/N", V.money_fit(summary(fanRows=fans(20, 5, 50)), pos, line, NOW)["verdict"] == "collecting")
check("fans still inside their window are not counted yet", V.money_fit(summary(fanRows=fans(60, 10, 60, arrived="2026-11-10")), pos, line, NOW)["matured"] == 0)
check("over the sample, 12%+ bought and $ per fan over the line: pass", V.money_fit(summary(fanRows=fans(60, 9, 80, repeat=3)), pos, line, NOW)["verdict"] == "pass")
check("a single whale can't pass a weak position", V.money_fit(summary(fanRows=fans(60, 2, 20, whale_usd=3000)), pos, line, NOW)["verdict"] == "fail")
# Vincent Nov 22: "if it just 1 whale it fail, if it multiple whale thats a validation, we need a hierarchy"
lv = lambda rows: V.money_fit(summary(fanRows=rows), pos, line, NOW)
r = lv(fans(60, 0, 0))
check("no buyers, no whale: no fit, fail", r["level"] == "no_fit" and r["verdict"] == "fail")
r = lv(fans(60, 2, 20, whale_usd=3000))
check("one whale and no broad buying: fail, says luck", r["level"] == "one_whale" and r["verdict"] == "fail" and "1 whale" in r["text"])
r = lv(fans(60, 1, 20, whale_usd=400, whales=2))
check("two whales with few other buyers: whale fit, pass", r["level"] == "whale_fit" and r["verdict"] == "pass")
r = lv(fans(60, 9, 80, repeat=3))
check("12%+ bought and $ per fan over the line: buyer fit, pass", r["level"] == "buyer_fit" and r["verdict"] == "pass")
r = lv(fans(60, 9, 80, whale_usd=500, whales=2))
check("buyers and 2+ whales: full fit, the strongest", r["level"] == "full_fit" and r["verdict"] == "pass")
check("levels come in a fixed order", V.LEVELS == ["no_fit", "one_whale", "buyer_fit", "whale_fit", "full_fit"])
check("fans who arrived before the position went live are not its fans", V.money_fit(summary(fanRows=fans(60, 9, 80, arrived="2026-09-01")), pos, line, NOW)["fans"] == 0)
Path(TMP, "pmf_money_gate.json").write_text(json.dumps({"fans_min": 50, "window_days": 21, "per_fan_usd": 10}))
check("a window the chat app does not count (21 d) is not a set line", not V.gate_line()["set"])

st = V.station(rows)
check("station: collecting stays grey with n of d", st["state"] == "na" and st["n"] == "3" and st["unit"] == "of 22" and "review due" in st["sub"])
check("station with no rows says not on record", V.station([])["sub"] == V.NA)

print("FAILED" if FAIL else "all passed", len(FAIL))
sys.exit(1 if FAIL else 0)
