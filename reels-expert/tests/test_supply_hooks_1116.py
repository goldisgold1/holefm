"""supply-refill-1116 hooks: source_allocation.rescrape_gate lets a founding creator of a next Stage A cluster be re-scraped (Q1),
still pauses everyone else; source_supply.with_feeders adds them to the recurring list without duplicates. Stubbed supply_refill.
Run: python3 tests/test_supply_hooks_1116.py [source_allocation.py] [source_supply.py]"""
import importlib.util, sys, types
from pathlib import Path
ROOT = Path("/home/admin/reels-expert")
SA_SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "source_allocation.py"
SS_SRC = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "core" / "source_supply.py"
sys.path[:0] = [str(ROOT / "core"), str(ROOT)]
stub = types.ModuleType("supply_refill")
stub.feeder_clusters = lambda src=None: {"lisaphan.13": ["NC9", "NC8"]}
stub.feeders = lambda src=None: ["lisaphan.13", "florenci.7"]
sys.modules["supply_refill"] = stub
def imp(name, p):
    spec = importlib.util.spec_from_file_location(name, p); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
SA = imp("sa_under_test", SA_SRC)
bad = 0
def case(n, ok, got=""):
    global bad; bad += not ok; print("PASS" if ok else "FAIL", n, "" if ok else got)
ALLOC = {"clusters": {"C2": {"allow_new_pulls": True, "status": "production"}}}
row = {"last_scraped_at": "2026-11-10T00:00:00Z"}
ok, why = SA.rescrape_gate("@lisaphan.13", row, ALLOC, {}, {})
case("feeder of NC9 may be re-scraped, reason names the clusters", ok is True and "NC9" in why, (ok, why))
ok2, why2 = SA.rescrape_gate("@someoneelse", row, ALLOC, {}, {})
case("anyone else outside working clusters still paused", ok2 is False, (ok2, why2))
ok3, _ = SA.rescrape_gate("@c2guy", row, ALLOC, {"@c2guy": ["C2"]}, {})
case("Production-assigned creator unchanged (allowed)", ok3 is True)
SS = imp("ss_under_test", SS_SRC)
ev = SS.with_feeders(["@abby", "@lisaphan.13"])
case("with_feeders adds missing feeders, no duplicates", ev == ["@abby", "@lisaphan.13", "@florenci.7"], ev)
stub.feeders = lambda src=None: (_ for _ in ()).throw(RuntimeError("boom"))
case("broken supply_refill never breaks the scrape list", SS.with_feeders(["@abby"]) == ["@abby"])
sys.exit(1 if bad else 0)
