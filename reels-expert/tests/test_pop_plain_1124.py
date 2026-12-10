"""plain-1124b (Vincent: "I hate IDS an jargon"): popups read in names too; ids stay only for opening things.
 Q1 a test popup's title = cluster name · plain stage · account (not the raw campaign name with codes)
 Q2 a Reel popup's title = 'Reel 3 · <cluster name>'; its jobs read 'made Nov 11 · finish', not job ids
 Q3 a cluster popup's title is its plain name; record text loses its jargon
 Q4 ids stay in place (id, cluster, ec, job) so popups still open
"""
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import pop_views as PV  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


NM = {"C1": "Everyday help or service", "NC9": "Bed goodnight POV"}
t = PV.plainify({"object": "test", "id": "camp_0017", "cluster": "C1", "stage": "usr_repair", "account": "@scarlett.rose.i",
                 "title": "@scarlett.rose.i - Stage A - C1 · Everyday Help - USR REPAIR", "why": "so far: PVR 1.2% (target 2.5%)",
                 "next": {"cluster": "NC9", "label": "bed_goodnight_pov"}}, NM)
check("Q1 test title in names", t["title"] == "Everyday help or service · repair test · @scarlett.rose.i", t["title"])
check("Q1 record text plain", "profile visits 1.2%" in t["why"] and "PVR" not in t["why"], t["why"])
check("Q1 next cluster named", t["next"].get("name") == "Bed goodnight POV", t["next"])
r = PV.plainify({"object": "reel", "id": "C1-REPAIR-20261108-EC03", "title": "C1-REPAIR-20261108-EC03",
                 "jobs": [{"job": "job-20261111-camp0017-c1-ec03-finish", "state": "completed"}]}, NM)
check("Q2 Reel title", r["title"] == "Reel 3 · Everyday help or service", r["title"])
check("Q2 job reads as words", r["jobs"][0].get("label") == "made Nov 11 · finish", r["jobs"][0])
c = PV.plainify({"object": "cluster", "id": "NC9", "title": "bed_goodnight_pov", "premise": "Stage A source for USR"}, NM)
check("Q3 cluster title", c["title"] == "Bed goodnight POV", c["title"])
check("Q3 premise plain", c["premise"] == "first test source for look", c["premise"])
check("Q4 ids kept", t["id"] == "camp_0017" and t["cluster"] == "C1" and r["jobs"][0]["job"].startswith("job-") and r["id"].endswith("EC03"), (t, r))
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
