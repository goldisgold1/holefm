"""Market Machine Plan 1, Task 6: market_space, the measured market map (shadow).
Reels (and creators) are grouped by fingerprint distance at two zoom levels (fine style, family). A group is LIVE only at the birth
bar (R-CLUSTER-BIRTH: 5 Reels from 3 creators once live, else the old 3 / 2); smaller ones are "forming". Ids are stable between
nightly rebuilds (member overlap with the previous map); two groups that drift together MERGE (the older id stays, the other becomes
an alias); one that comes apart SPLITS (the bigger part keeps the id). Nothing reads the map while the market_space switch is off.
Usage: .venv-embed/bin/python tests/test_market_space_mm1.py"""
import json, os, sys, tempfile
from pathlib import Path
import numpy as np

TMP = Path(tempfile.mkdtemp(prefix="ms-"))
os.environ["MARKET_SPACE_STATE_DIR"] = str(TMP)
os.environ["UPBANK_STATE_DIR"] = str(TMP)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


try:
    import market_space as MS  # noqa: E402
except ImportError as exc:
    print("FAIL M0 core/market_space.py exists", repr(exc))
    sys.exit(1)
import upstream_switches as US  # noqa: E402
US.RULES = TMP / "rules_of_record.json"
(TMP / "rules_of_record.json").write_text(json.dumps({"rules": [{"id": "R-CLUSTER-BIRTH", "value": {"min_reels": 5, "min_creators": 3}}]}))   # Monday's bar
US.forget()
rng = np.random.default_rng(7)


def blob(center, n, creators, spread=0.02, prefix="r"):
    ids, vecs, cr = [], [], {}
    for i in range(n):
        v = np.array(center, dtype=np.float32) + rng.normal(0, spread, len(center)).astype(np.float32)
        code = f"{prefix}{i}"
        ids.append(code); vecs.append(v / np.linalg.norm(v)); cr[code] = creators[i % len(creators)]
    return ids, vecs, cr


def axis(k, d=16):
    v = np.zeros(d, dtype=np.float32); v[k] = 1.0
    return v


def feed(*blobs):
    ids, vecs, cr = [], [], {}
    for b in blobs:
        ids += b[0]; vecs += b[1]; cr.update(b[2])
    MS.VECTORS_HOOK = lambda kind: (ids, np.stack(vecs) if vecs else np.zeros((0, 16), np.float32), cr)


A = blob(axis(0), 8, ["a1", "a2", "a3"], prefix="A")
B = blob(axis(4), 8, ["b1", "b2", "b3"], prefix="B")
C = blob(axis(8), 8, ["c1", "c2", "c3"], prefix="C")
SMALL = blob(axis(12), 4, ["s1", "s2"], prefix="S")
feed(A, B, C, SMALL)
m1 = MS.build("reel")
fine = {g: x for g, x in m1["groups"].items() if x["level"] == "fine"}
live = {g: x for g, x in fine.items() if x["status"] == "live"}
check("M1 three tight blobs -> three live groups", len(live) == 3, {g: (len(x["members"]), x["status"]) for g, x in fine.items()})
check("M2 a blob of 4 Reels from 2 creators stays forming (under the birth bar)",
      any(set(x["members"]) == set(SMALL[0]) and x["status"] == "forming" for x in fine.values()))
gid_of = lambda m, ids: next(g for g, x in m["groups"].items() if x["level"] == "fine" and set(ids) <= set(x["members"]))
ga, gb, gc = gid_of(m1, A[0]), gid_of(m1, B[0]), gid_of(m1, C[0])
check("M3 every group has a family parent", all(x.get("parent") for x in fine.values()), fine)

A2 = (A[0], [v + rng.normal(0, 0.01, 16).astype(np.float32) for v in A[1]], A[2])
feed(A2, B, C, SMALL)
m2 = MS.build("reel")
check("M4 a re-run with slightly moved points keeps every id", gid_of(m2, A[0]) == ga and gid_of(m2, B[0]) == gb and gid_of(m2, C[0]) == gc)

both = (A[0] + B[0], [((axis(0) + axis(4)) / np.sqrt(2)) + rng.normal(0, 0.003, 16).astype(np.float32) for _ in range(16)],
        {**A[2], **B[2]})
feed(both, C, SMALL)
m4 = MS.build("reel")
mev = [e for e in m4["events"] if e["type"] == "merged" and e.get("level") == "fine"]
check("M5 A and B now look the same -> one merged event", len(mev) == 1, m4["events"])
gm = gid_of(m4, A[0] + B[0])
check("M6 the merged group keeps the older id and lists the other as an alias",
      gm in (ga, gb) and set(m4["groups"][gm].get("aliases") or []) & {ga, gb}, (gm, m4["groups"].get(gm)))

feed(A, B, C, SMALL)
m5 = MS.build("reel")
sev = [e for e in m5["events"] if e["type"] == "split" and e.get("level") == "fine"]
check("M7 the merged group coming apart again -> one split event", len(sev) == 1, m5["events"])

T = blob(axis(15), 6, ["t1", "t2", "t3"], prefix="T")
feed(T)
m6 = MS.build("reel")
check("M8 a group whose members have only one kind of vector still forms", any(x["status"] == "live" for x in m6["groups"].values()))
feed()
m7 = MS.build("reel")
check("M9 empty input -> empty map, no crash", m7["groups"] == {} and isinstance(m7["events"], list), m7)

check("M10 the switch is off by default (shadow)", MS.is_on() is False)
(TMP / "upstream.json").write_text(json.dumps({"switches": {"market_space": True}}))
US.forget()
check("M11 the switch turns it on", MS.is_on() is True)
saved = json.loads((TMP / "market_space.json").read_text())
check("M12 the map is saved with the previous copy kept for the id match", "reel" in saved and (TMP / "market_space.json.prev").exists())

LOOK = blob(axis(3), 3, ["h1", "h2", "h3"], prefix="H")
MS.VECTORS_HOOK = lambda kind: (LOOK[0], np.stack(LOOK[1]), {c: c for c in LOOK[0]}) if kind == "look" else ([], np.zeros((0, 16), np.float32), {})
ml = MS.build("look")
lg = [g for g, r in ml["groups"].items() if r["level"] == "fine" and r["status"] == "live"]
check("M13 a look group of 3 creators is live, under its own id series", len(lg) == 1 and lg[0].startswith("ML"), ml["groups"])
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
