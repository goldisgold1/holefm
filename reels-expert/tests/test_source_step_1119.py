"""Vincent Nov 19 "Yes, both": the Daily Planner's Source step names what is really short (Stage A's next clusters and low
Production clusters, never a held cluster or one with weeks of supply) and says the real move: answer the Analyst's cluster-bank
proposals first, then add creators who post those formats."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import day_planner as DP  # noqa: E402

fails = 0
def check(n, c):
    global fails
    print(("ok  " if c else "FAIL"), n); fails += 0 if c else 1

STAGEA = [{"cluster": "NC9", "have": 1, "need": 14}, {"cluster": "NC11", "have": 0, "need": 14}, {"cluster": "NC8", "have": 0, "need": 14}]
PROD = [{"id": "C3", "weeks_left": 1.9}]
b = DP.source_block(proposals=2, stage_a=STAGEA, prod_low=PROD)
check("note names the short Stage A clusters with numbers", "NC9 1/14" in b["info"] and "NC11 0/14" in b["info"] and "NC8 0/14" in b["info"])
check("note names the low Production cluster", "C3" in b["info"] and "1.9 wk" in b["info"])
check("proposals come first", b["title"].startswith("Answer 2 new cluster proposals"))
import re
check("no C1 / C5 when they are not short", not re.search(r"\bC[15]\b", b["title"]))
check("block id stays 'source' (ticks + cards keep working)", b["id"] == "source")
check("links to Decisions when proposals wait", "decisions" in b["link"])
b2 = DP.source_block(proposals=0, stage_a=STAGEA, prod_low=[])
check("no proposals -> add creators who post the formats", b2["title"].startswith("Add creators for the clusters short of sources") and "sourcing" in b2["link"])
check("nothing short -> no block", DP.source_block(proposals=0, stage_a=[], prod_low=[]) is None)
check("proposals alone still a block", DP.source_block(proposals=1, stage_a=[], prod_low=[])["title"].startswith("Answer 1 new cluster proposal"))
sys.exit(1 if fails else 0)
