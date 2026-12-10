"""upbank-1125 Task 3.3: upstream numbers and stuck checks (core/cluster_bank.health, stuck_watch, system_tracker box "upstream").
 U1 no batch saved for the built week by Tuesday -> red "weekly batch not read"; saved -> green
 U2 intake under 20 on Friday -> yellow
 U3 labels waiting > 200 with failures by cause -> red naming the cause
 U4 Polaris = bank clusters with an open square per live model; 0 -> red
 U6 no profile-visits read for 7 days on an account that carries an open persona version -> red "persona reads blind since <date>"
 U5 every fault above turns the System Tracker box red on a temp copy, and it is green when healthy
 U7 a red row becomes one plain stuck-check line (no codes); passed Reels waiting 24 h+ add the Add-all-passed line
 U8 the stored snapshot older than 3 h is itself a stuck line, and turns the box yellow
Usage: python tests/test_upstream_health_1125.py [core_dir]
"""
import copy
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
TMP = Path(tempfile.mkdtemp(prefix="uh-"))
os.environ["UPBANK_STATE_DIR"] = str(TMP)
(TMP / "upstream.json").write_text(json.dumps({"switches": {"per_model": True}}))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


import cluster_bank as CB  # noqa: E402

TUE = datetime(2026, 12, 1, 3, 0, tzinfo=timezone.utc)      # Tuesday 10:00 ICT, week 49
FRI = datetime(2026, 12, 4, 3, 0, tzinfo=timezone.utc)      # Friday 10:00 ICT


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def healthy(now):
    wk = CB.week_key(now)
    handles = {f"h{i}": {"handle": f"h{i}", "added_by": "Vincent", "added_at": iso(now - timedelta(hours=2 + i)), "last_scrape": iso(now - timedelta(hours=3))}
               for i in range(20)}
    st = {"discovered": {"NC40": {"name": "kitchen_taste", "live": True, "bank": {"state": "bank", "have": {"usable": 22}}}}, "merged": {}, "archived": {}}
    idx = {"weeks": {"2026-W48": {"parts": [{"k": 1, "codes": ["a"], "saved": {"at": "x"}}], "readable": 1}}}
    return {"handles": handles, "reels": {}, "labels": {}, "index": idx, "st": st, "camps": [], "accounts": [{"profile_id": "s1", "model": "M1"}],
            "models": {"models": {"M1": {"name": "Scarlett", "status": "live"}}}, "picks": {}, "hold": {}, "positions": {"M1": {}},
            "queue": [], "lib": [], "persona": [], "main": set(), "week": wk}


def rows(h):
    return {r["key"]: r for r in h["rows"]}


h0 = CB.health(TUE, healthy(TUE))
check("U0 healthy inputs -> every row green or grey, no faults", all(r["state"] in ("green", "grey") for r in h0["rows"]) and not h0["faults"], h0)
# U1
i1 = healthy(TUE)
i1["index"]["weeks"]["2026-W48"]["parts"][0].pop("saved")
h1 = CB.health(TUE, i1)
check("U1 no batch saved by Tuesday -> red weekly batch not read", rows(h1)["reader_a"]["state"] == "red" and "weekly batch not read" in rows(h1)["reader_a"]["why"], rows(h1)["reader_a"])
h1b = CB.health(TUE - timedelta(days=1, hours=12), i1)   # Sunday night, just built
check("U1b before Tuesday an unsaved part is not red", rows(h1b)["reader_a"]["state"] != "red", rows(h1b)["reader_a"])
# U2
i2 = healthy(FRI)
i2["handles"] = dict(list(i2["handles"].items())[:7])
h2 = CB.health(FRI, i2)
check("U2 intake 7 of 20 on Friday -> yellow", rows(h2)["intake"]["state"] == "yellow" and "7 of 20" in rows(h2)["intake"]["why"], rows(h2)["intake"])
h2b = CB.health(TUE, dict(i2, week=CB.week_key(TUE)))
check("U2b on Tuesday the same intake is not yellow yet", rows(h2b)["intake"]["state"] != "yellow" or "7 of 20" not in rows(h2b)["intake"]["why"], rows(h2b)["intake"])
# U3
i3 = healthy(TUE)
i3["reels"] = {f"r{i}": {"posted_at": iso(TUE - timedelta(days=2))} for i in range(250)}
i3["labels"] = {f"r{i}": {"error": "Gemini 402: Your prepayment credits are depleted"} for i in range(240)}
h3 = CB.health(TUE, i3)
check("U3 250 Reels waiting for labels -> red naming the cause", rows(h3)["labels"]["state"] == "red" and "Gemini" in rows(h3)["labels"]["why"]
      and "250" in rows(h3)["labels"]["why"], rows(h3)["labels"])
# U4
i4 = healthy(TUE)
i4["st"]["discovered"]["NC40"]["bank"]["state"] = "watch"
h4 = CB.health(TUE, i4)
check("U4 no bank cluster open for a live model -> red (Polaris 0)", rows(h4)["bank"]["state"] == "red" and h4["polaris"] == 0, rows(h4)["bank"])
check("U4b healthy: Polaris = 1 bank cluster open for Scarlett", h0["polaris"] == 1 and rows(h0)["bank"]["state"] == "green", rows(h0)["bank"])
h4c = CB.health(TUE, dict(i4, bank_on=False))
check("U4c before the bank rule is live an empty bank is grey with the start date, not red", rows(h4c)["bank"]["state"] == "grey"
      and "Mon Nov 30" in rows(h4c)["bank"]["why"], rows(h4c)["bank"])
# U6
i6 = healthy(TUE)
i6["persona"] = [{"profile_id": "s1", "model": "M1", "open": True, "last_read": iso(TUE - timedelta(days=8))}]
h6 = CB.health(TUE, i6)
check("U6 an open persona version with no profile-visits read for 8 days -> red persona reads blind since <date>",
      rows(h6)["persona_reads"]["state"] == "red" and "persona reads blind since" in rows(h6)["persona_reads"]["why"], rows(h6)["persona_reads"])
# U7
i7 = healthy(TUE)
i7["queue"] = [{"content_id": "ig:OK1", "cluster": "NC40", "status": "recommended", "recommended_at": iso(TUE - timedelta(days=2))}]
h7 = CB.health(TUE, i7)
lines = CB.upstream_lines(h1) + CB.upstream_lines(h7)
check("U7 a red row -> one plain stuck line (no codes); passed Reels waiting -> the Add all passed line",
      any("weekly batch not read" in x for x in lines) and any("Add all passed" in x for x in lines)
      and not any(re.search(r"\b(N?C\d+|POS-\d+|R-[A-Z])", x) for x in lines), lines)
# U5 System Tracker box
import system_tracker as STK  # noqa: E402


class CX:
    def __init__(self, h):
        self.h = h

    def j(self, name):
        return self.h if name == "upstream_health.json" else None


def box(h):
    h = dict(h, at=iso(datetime.now(timezone.utc)))
    try:
        return STK.CHECKS["upstream"](CX(h), {})
    except Exception as e:  # noqa: BLE001
        return {"status": f"error {e!r}"}


got = {k: box(h)["status"] for k, h in (("healthy", h0), ("U1", h1), ("U3", h3), ("U4", h4), ("U6", h6))}
check("U5 the System Tracker box is red on each fault and green when healthy", got == {"healthy": "green", "U1": "red", "U3": "red", "U4": "red", "U6": "red"}, got)

st8 = CB.health_lines(dict(h0, at=iso(datetime.now(timezone.utc) - timedelta(hours=5))), datetime.now(timezone.utc))
b8 = STK.CHECKS["upstream"](CX(dict(h0, at=iso(datetime.now(timezone.utc) - timedelta(hours=5)))), {})
check("U8 a 5 h old snapshot is a stuck line and a yellow box", len(st8) == 1 and "5 h old" in st8[0] and b8["status"] == "yellow", (st8, b8))
print("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
