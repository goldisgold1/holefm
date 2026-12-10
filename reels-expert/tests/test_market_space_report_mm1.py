"""Market Machine Plan 1, Task 8: the shadow report Vincent judges before the map is switched on.

For each live cluster: which map group holds most of its Reels and how much agrees; clusters that land in one group (likely

duplicates); map groups no cluster covers (candidate new clusters, with size and outlier rate); creator groups against today's

persona labels; and how many groups each distance setting gives. Vincent only (Elle never sees positioning).

Usage: python tests/test_market_space_report_mm1.py"""

import json, os, sys, tempfile

from pathlib import Path



TMP = Path(tempfile.mkdtemp(prefix="mr-"))

os.environ["MARKET_SPACE_STATE_DIR"] = str(TMP)

HERE = os.path.dirname(os.path.abspath(__file__))

sys.path.insert(0, os.path.join(HERE, "..", "core"))

fails = []





def check(name, ok, got=None):

    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))

    if not ok:

        fails.append(name)





try:

    import market_space_report as R  # noqa: E402

except ImportError as exc:

    print("FAIL R0 core/market_space_report.py exists", repr(exc))

    sys.exit(1)



reel_groups = {

    "MR1": {"level": "fine", "status": "live", "members": ["a1", "a2", "a3", "a4", "b1", "b2"], "creators": 3, "name": "car Â· talk"},

    "MR2": {"level": "fine", "status": "live", "members": ["c1", "c2", "c3", "c4", "c5"], "creators": 3, "name": None},

    "MR3": {"level": "fine", "status": "live", "members": ["n1", "n2", "n3", "n4", "n5"], "creators": 3, "name": "gym Â· mirror"},

    "MRF9": {"level": "family", "status": "live", "members": ["a1"], "creators": 1}}

creator_groups = {

    "MC1": {"level": "fine", "status": "live", "members": ["anna", "bea", "cat"], "creators": 3, "name": "alt Â· dark"},

    "MC2": {"level": "fine", "status": "live", "members": ["dina", "eve", "fay"], "creators": 3, "name": None}}

(TMP / "market_space.json").write_text(json.dumps({"reel": {"groups": reel_groups, "tuning": {"0.2": 9, "0.25": 6, "0.3": 4}},

                                                    "creator": {"groups": creator_groups}}))

CL = {"a1": "NC21", "a2": "NC21", "a3": "NC21", "a4": "NC24", "b1": "NC24", "b2": "NC24", "c1": "C5", "c2": "C5", "c3": "C5",

      "c4": "C5", "c5": "C2"}

R.CLUSTER_HOOK = lambda code: CL.get(code)

R.LIVE_HOOK = lambda: {"NC21", "NC24", "C5", "C2", "NC30"}

R.PERSONA_HOOK = lambda h: {"anna": "everyday", "bea": "goth_alt", "cat": "goth_alt", "dina": "everyday", "eve": "everyday", "fay": "glamour"}.get(h)

R.X_HOOK = lambda code: {"n1": 6.0, "n2": 4.0, "n3": 1.0, "n4": 1.0, "n5": 1.0}.get(code)



reel_groups["MRF1"] = {"level": "family", "status": "live", "members": ["a1", "a2", "a3", "a4", "b1", "b2", "c1", "c2", "c3"], "creators": 3,

                       "name": "car · talk"}

reel_groups["MRF2"] = {"level": "family", "status": "live", "members": ["n1", "n2", "n3", "n4", "n5"], "creators": 3, "name": None}

reel_groups["MRF3"] = {"level": "family", "status": "forming", "members": ["z1"], "creators": 1}

(TMP / "market_space.json").write_text(json.dumps({"reel": {"groups": reel_groups, "tuning": {"0.2": 9, "0.25": 6, "0.3": 4}},

                                                    "creator": {"groups": creator_groups}}))

REELS = {c: {"views": 1000, "x": 1.0, "posted_at": "2026-11-01T00:00:00Z", "creator": cr}

         for c, cr in [("a1", "anna"), ("a2", "anna"), ("a3", "bea"), ("a4", "bea"), ("b1", "cat"), ("b2", "cat"),

                       ("c1", "dina"), ("c2", "eve"), ("c3", "fay")]}

REELS.update({f"n{i}": {"views": 20000, "x": 5.0 if i < 3 else 1.0, "posted_at": "2026-11-24T00:00:00Z", "creator": h}

              for i, h in zip(range(1, 6), ["dina", "eve", "dina", "dina", "eve"])})

R.REEL_HOOK = lambda code: REELS.get(code)

R.NOW_HOOK = lambda: "2026-11-26T12:00:00Z"

rep = R.report(person="Vincent")

by = {r["cluster"]: r for r in rep["clusters"]}

check("R1 each live cluster names the map group holding most of its Reels", by["C5"]["group"] == "MR2" and by["C5"]["agree_pct"] == 100,

      by.get("C5"))

check("R2 NC21 and NC24 land in the same group -> flagged as likely duplicates",

      any(set(d["clusters"]) == {"NC21", "NC24"} for d in rep["duplicates"]), rep["duplicates"])

check("R3 a cluster with no fingerprinted Reels says not measured, never 0%", by["NC30"]["agree_pct"] is None and by["NC30"]["note"] == "not measured",

      by.get("NC30"))

nc = {g["group"]: g for g in rep["new_candidates"]}

check("R4 a live map group no cluster covers is a candidate new cluster, with its outlier rate", "MR3" in nc and nc["MR3"]["outlier_rate"] == 0.4

      and nc["MR3"]["size"] == 5, rep["new_candidates"])

pc = {p["group"]: p for p in rep["personas"]}

check("R5 creator groups vs today's persona labels: 'everyday' creators split across two groups",

      pc["MC1"]["labels"].get("everyday") == 1 and pc["MC2"]["labels"].get("everyday") == 2, rep["personas"])

check("R6 the distance settings and their group counts are shown", rep["tuning"] == {"0.2": 9, "0.25": 6, "0.3": 4}, rep.get("tuning"))

check("R7 family groups are not reported as clusters' homes", all(r["group"] != "MRF9" for r in rep["clusters"]))

des = {d["family"]: d for d in rep["desires"]}

check("D1 desire families are the live content families (forming ones left out)", set(des) == {"MRF1", "MRF2"}, list(des))

check("D2 each desire carries a demand score: views, outlier rate; trend unknown without a fully scraped basis (fix1201)",

      des["MRF2"]["views"] == 100000 and des["MRF2"]["outlier_rate"] == 0.4 and des["MRF2"]["trend"] == "unknown"

      and des["MRF1"]["trend"] == "unknown", des)

check("D3 desires are ranked by demand (views x outlier rate)", rep["desires"][0]["family"] == "MRF2", [d["family"] for d in rep["desires"]])

pos = {(p["persona_group"], p["desire"]): p for p in rep["positions"]}

check("P1 a position cell = persona group x the desire family her Reels mostly sit in",

      ("MC1", "MRF1") in pos and ("MC2", "MRF2") in pos, list(pos))

check("P2 each cell shows how crowded it is (creators in it)", pos[("MC1", "MRF1")]["creators"] == 3 and pos[("MC2", "MRF2")]["creators"] == 2,

      {k: v["creators"] for k, v in pos.items()})

check("P3 each cell gets a plain draft name from its persona and desire names", "alt" in (pos[("MC1", "MRF1")]["name"] or "")

      and "car" in (pos[("MC1", "MRF1")]["name"] or ""), pos[("MC1", "MRF1")])

blocked = False

try:

    R.report(person="Elle")

except PermissionError:

    blocked = True

check("R8 Elle gets no report", blocked)



print("ALL PASS" if not fails else f"{len(fails)} FAILED")

sys.exit(1 if fails else 0)

