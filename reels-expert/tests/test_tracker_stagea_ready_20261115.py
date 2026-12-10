"""stagea_ready: how many new clusters are ready for the next Reel Stage A (enough fresh sources, not held, not in Production).
Nov 15: the cluster step stalled for days and no check saw it (NC8 0 of 14, NC9 1 of 14; only a yellow on New handles).
Run: python3 tests/test_tracker_stagea_ready_20261115.py [path to system_tracker.py]"""
import importlib.util, json, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "system_tracker.py"
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("st_under_test", SRC)
st = importlib.util.module_from_spec(spec)
spec.loader.exec_module(st)
st.STAGEA_VERT_HOOK = lambda: None   # lights2-1202: these cases are the cluster-mode light (verticals mode: test_lights2_tracker_1202)

CFG = {"green_at": 2}


def sup(usable, in_use=0, production=False, threshold=14):
    return {"usable": usable, "in_use": in_use, "production": production, "threshold": threshold}


def scene(supply, discovered, hold=None, archived=None):
    tmp = Path(tempfile.mkdtemp())
    if supply is not None:
        (tmp / "source_supply.json").write_text(json.dumps({"clusters": supply}))
    (tmp / "source_clusters.json").write_text(json.dumps({"discovered": discovered, "archived": archived or {}}))
    if hold is not None:
        (tmp / "stage_a_hold.json").write_text(json.dumps(hold))
    st.STATE = tmp
    fn = st.CHECKS.get("stagea_ready")
    if fn is None:
        return None
    return fn(st.Ctx(), CFG)


live = lambda: {"live": True}
HOLD = {"keep": ["C2", "C5"], "old": ["C1", "C3", "NC6"]}
bad = 0


def case(name, r, ok):
    global bad
    good = r is not None and ok(r)
    bad += not good
    print("PASS" if good else "FAIL", name, (r or {}).get("status"), (r or {}).get("face"))


# 1 the Nov 15 state: no new cluster has enough sources -> red, and it names what is short
case("none ready is red and names the short ones",
     scene({"NC8": sup(0), "NC9": sup(1), "C2": sup(63, production=True), "C5": sup(86, production=True)},
           {"NC8": live(), "NC9": live()}, HOLD),
     lambda r: r["status"] == "red" and r["value"] == 0 and "NC8 0/14" in r["face"] and "NC9 1/14" in r["face"])

# 2 one ready -> yellow
case("one ready is yellow",
     scene({"NC8": sup(15), "NC9": sup(1)}, {"NC8": live(), "NC9": live()}, HOLD),
     lambda r: r["status"] == "yellow" and r["value"] == 1 and "NC8" in r["face"])

# 3 two ready -> green
case("two ready is green",
     scene({"NC8": sup(15), "NC9": sup(20, in_use=2)}, {"NC8": live(), "NC9": live()}, HOLD),
     lambda r: r["status"] == "green" and r["value"] == 2)

# 4 production clusters, held-old, archived and not-live ones never count, however many sources they have
case("production, held, archived and dead clusters do not count",
     scene({"C2": sup(63, production=True), "C1": sup(40), "NC6": sup(40), "NC3": sup(40), "NC7": sup(40), "NC9": sup(1)},
           {"NC6": live(), "NC3": live(), "NC7": {"live": False}, "NC9": live()}, HOLD, archived={"NC3": {}}),
     lambda r: r["status"] == "red" and r["value"] == 0 and "C2" not in r["face"].split("short:")[-1])

# 5 fresh = usable - in_use: a cluster whose sources are all in use is not ready
case("sources already in use do not count",
     scene({"NC8": sup(15, in_use=5)}, {"NC8": live()}, HOLD),
     lambda r: r["value"] == 0 and "NC8 10/14" in r["face"])

# 6 no supply file -> grey, never a crash
case("missing supply file is grey",
     scene(None, {"NC8": live()}, HOLD),
     lambda r: r["status"] == "grey")

sys.exit(1 if bad else 0)
