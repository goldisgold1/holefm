"""ap1128 N: the relatedProfiles path must say plainly when the profile reader returns no such field (a real read of 5 large creators
on Nov 28 returned none), so the creator finder can never again look like it works while it finds nobody. highlightReelCount too.
Usage: python tests/test_apify_related_ap1128.py"""
import json, os, sys, tempfile, types
from datetime import datetime, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="ar-"))
os.environ["APIFY_STATE_DIR"] = str(TMP)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
sys.modules.setdefault("problems", types.SimpleNamespace(log=lambda **k: {"id": "P"}))
import apify_intake as AI  # noqa: E402
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
REAL = {"username": "anna", "biography": "hi", "externalUrl": "https://x.y", "followersCount": 900000, "followsCount": 10,
        "fullName": "Anna", "latestPosts": [], "postsCount": 50, "private": False, "verified": False}   # the keys a real read returned
p = AI.profile_row(REAL)
check("R1 a profile with no relatedProfiles key is marked as missing that field",
      (p.get("fields") or {}).get("relatedProfiles") == "absent", p.get("fields"))
check("R2 ... and highlightReelCount is marked missing too (never a 0 or a made-up count)",
      (p.get("fields") or {}).get("highlightReelCount") == "absent" and p.get("highlights") is None, p)
p2 = AI.profile_row({**REAL, "username": "bea", "relatedProfiles": [], "highlightReelCount": 3})
check("R3 a present but empty list is told apart from a missing field", (p2.get("fields") or {}).get("relatedProfiles") == "empty", p2.get("fields"))
p3 = AI.profile_row({**REAL, "username": "cat", "relatedProfiles": [{"username": "dee", "full_name": "Dee"}]})
check("R4 a present list is counted", (p3.get("fields") or {}).get("relatedProfiles") == "present" and p3["related"][0]["handle"] == "dee", p3)

c = AI.note_candidates({"anna"}, [p, AI.profile_row({**REAL, "username": "eve"})], NOW)
rep = c.get("related_report") or {}
check("R5 a run whose reads carry no relatedProfiles at all says so in plain words",
      rep.get("status") == "absent" and rep.get("profiles_read") == 2 and rep.get("with_field") == 0
      and "no relatedProfiles" in (rep.get("why") or ""), rep)
check("R6 ... and finds no candidates (nothing is invented)", c.get("cands") == {}, c.get("cands"))
c = AI.note_candidates({"anna"}, [p3], NOW)
rep = c.get("related_report") or {}
check("R7 a run with the field reports how many it found", rep.get("status") == "ok" and rep.get("found") == 1 and "dee" in c["cands"], rep)
c = AI.note_candidates({"anna"}, [], NOW)
check("R8 a run with no profile reads says no reads, not absent", (c.get("related_report") or {}).get("status") == "no_reads", c.get("related_report"))
on_disk = json.loads((TMP / "creator_candidates.json").read_text())
check("R9 the report is kept in the candidate file for the status line", (on_disk.get("related_report") or {}).get("status") == "no_reads", on_disk)
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
