"""upbank-1125 Task 0.4: one auto-read budget for the two routes that feed the Analyst (talking-head route + trend deep reads), a reserved
share for non-Production clusters, and no auto reads into a cluster that already holds plenty of free stock. Stubs + temp files only.
 A1 30 talking-head reads today -> production room 0 (though deep_read_max_per_day has room)
 A2 18 production reads today -> production room 0, non-production room 18
 A3 talking_head_route.run(dry) sends nothing while its cluster has 109 free sources (stock stop)
 A4 deep_reads(dry) with production + live non-production candidates picks the non-production ones from the reserved share
 A5 both routes together never exceed 36 in a day (3 real runs each, stubbed library)
 A6 switch off (rule R-SOURCE-RESULTS not live): the old two counters run unchanged (talking head 30 a day, no stock stop; deep 6)
Usage: python tests/test_auto_read_budget_1125.py [core_dir]
"""
import contextlib
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = Path(tempfile.mkdtemp(prefix="arb-"))
os.environ["MT_STATE_DIR"] = str(TMP / "mt")
(TMP / "mt").mkdir()
(TMP / "mt" / "upstream.json").write_text('{"switches": {"auto_read_budget": true}}')   # on: the rule is not live yet
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
import market_trends as MT  # noqa: E402
import talking_head_route as TH  # noqa: E402
import sourcing as SO  # noqa: E402
import source_supply as SS  # noqa: E402
import source_allocation as SA  # noqa: E402
import reel_labels as RL  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


assert str(MT.STATE).startswith(str(TMP)), MT.STATE
NOW = datetime.now(timezone.utc)
DAY = NOW.astimezone(timezone(timedelta(hours=7))).date().isoformat()
S = MT.settings()
check("A0 settings: one cap 36, reserve 18, stock stop 36", (S.get("auto_reads_per_day"), S.get("auto_reads_reserve_new"),
      S.get("auto_read_stock_stop")) == (36, 18, 36), (S.get("auto_reads_per_day"), S.get("auto_reads_reserve_new"), S.get("auto_read_stock_stop")))
room = getattr(MT, "auto_read_room", None)
reg = {"reads": {f"T{i}": {"day": DAY, "cluster": "C5", "why": "talking_head_auto"} for i in range(30)}}
check("A1 30 talking-head reads today -> production room 0", room is not None and room(reg, DAY, S, True) == 0,
      room and room(reg, DAY, S, True))
reg = {"reads": {f"P{i}": {"day": DAY, "cluster": "C2", "why": "outlier 4.0x", "production": True} for i in range(18)}}
check("A2 18 production reads -> production 0, non-production 18", room is not None and (room(reg, DAY, S, True), room(reg, DAY, S, False)) == (0, 18),
      room and (room(reg, DAY, S, True), room(reg, DAY, S, False)))
reg["reads"]["U1"] = {"day": DAY, "cluster": "C2", "why": "outlier", "production": True, "undone": {"at": "x"}}
check("A2b an undone read does not count", room is not None and room(reg, DAY, S, False) == 18, room and room(reg, DAY, S, False))

# ---- shared stubs
ALLOC = {"clusters": {"C5": {"allow_new_pulls": True, "status": "production_confirmed"}, "C2": {"allow_new_pulls": True, "status": "production"},
                      "NC9": {"allow_new_pulls": True, "status": "in_test"}}}
SA._load = lambda p, d: ALLOC
SA.rank_of = lambda c, a=None: {"C5": 0, "C2": 1, "NC9": 2}.get(c, 9)
SO._library = lambda: {}
SO._queue = lambda: {}
SO.clusters = lambda: [{"id": "C5"}, {"id": "C2"}, {"id": "NC9"}]
SO.post_time = lambda code, ts=None: (NOW - timedelta(days=1), None)
MT.planned_clusters = lambda *a, **k: set()
MT.cluster_truth = lambda code, lab: (lab or {}).get("cluster_guess")
SENDS = {"sends": {}}


@contextlib.contextmanager
def _lk():
    yield SENDS


@contextlib.contextmanager
def _ql():
    yield


SO._locked = _lk
SS._queue_lock = _ql


class CI:
    added = []

    @staticmethod
    def add_reel(cl, reel):
        CI.added.append(cl)


posted = (NOW - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
reels, labels = {}, {}
for i in range(40):
    reels[f"H{i}"] = {"creator": "a", "x": 2.0, "posted_at": posted}
    labels[f"H{i}"] = {"format": "talking_to_camera", "confidence": 0.9, "cluster_guess": "C5"}
    reels[f"O{i}"] = {"creator": "b", "x": 5.0, "posted_at": posted}
    labels[f"O{i}"] = {"format": "pov_skit", "confidence": 0.9, "cluster_guess": "C2"}
    reels[f"N{i}"] = {"creator": "c", "x": 4.0, "posted_at": posted}
    labels[f"N{i}"] = {"format": "pov_skit", "confidence": 0.9, "cluster_guess": "NC9"}
(TMP / "mt" / "sourcing.json").write_text(json.dumps({"reels": reels, "sends": {}}))
(TMP / "mt" / "reel_labels.json").write_text(json.dumps({"labels": labels}))
SO.load = lambda: {"reels": reels, "sends": {}}
RL.load = lambda: {"labels": labels}
TH.cfg = lambda: {**TH.DEFAULT, "on": True}


def supply(free_c5):
    (TMP / "mt" / "source_supply.json").write_text(json.dumps({"clusters": {"C5": {"usable": free_c5 + 5, "in_use": 5},
                                                                           "C2": {"usable": 10, "in_use": 2}, "NC9": {"usable": 1, "in_use": 0}}}))


supply(109)
MT.DEEP.write_text(json.dumps({"reads": {}}))
r = TH.run(dry=True)
check("A3 talking-head route sends nothing into a cluster with 109 free sources", r.get("would_send") == [] and r.get("stock_stop"),
      {k: r.get(k) for k in ("would_send", "stock_stop", "eligible")})
supply(3)
MT.DEEP.write_text(json.dumps({"reads": {f"P{i}": {"day": DAY, "cluster": "C2", "why": "outlier", "production": True} for i in range(18)}}))
r = MT.deep_reads(now=NOW, dry=True)
cl = sorted({c["cluster"] for c in r.get("calls") or []})
check("A4 production share used up -> deep reads pick only non-production (reserved share)", cl == ["NC9"] and len(r["calls"]) == 18,
      (cl, len(r.get("calls") or []), r.get("room")))
MT.DEEP.write_text(json.dumps({"reads": {}}))
r = MT.deep_reads(now=NOW, dry=True)
n_p = sum(1 for c in r.get("calls") or [] if c["cluster"] == "C2")
check("A4b fresh day: production takes at most 18, the rest goes to non-production", n_p <= 18 and len(r.get("calls") or []) <= 36
      and any(c["cluster"] == "NC9" for c in r.get("calls") or []), (n_p, len(r.get("calls") or [])))

# ---- A5: three real runs of each route on one day
MT.DEEP.write_text(json.dumps({"reads": {}}))
CI.added.clear()
for _ in range(3):
    TH.run(dry=False, ci=CI)
    MT.deep_reads(now=NOW, dry=False, ci=CI)
d = json.loads(MT.DEEP.read_text())["reads"]
today = [v for v in d.values() if str(v.get("day")) == DAY]
prod = [v for v in today if v.get("production")]
check("A5 both routes together never exceed 36 in a day", len(today) <= 36 and len(CI.added) <= 36, (len(today), len(CI.added)))
check("A5b production reads never exceed 36 - 18", len(prod) <= 18, len(prod))
check("A5c every logged read carries production true/false and the ICT day", all("production" in v and v.get("day") == DAY for v in today),
      [v for v in today if "production" not in v][:2])

# ---- A6: switch off -> the old behaviour until the rule goes live
import upstream_switches as US  # noqa: E402
(TMP / "mt" / "upstream.json").write_text('{"switches": {"auto_read_budget": false}}')
US.forget()
supply(109)
MT.DEEP.write_text(json.dumps({"reads": {}}))
r = TH.run(dry=True)
check("A6 switch off: the talking-head route sends into a stocked cluster as before (no stock stop)", len(r.get("would_send") or []) == 10
      and not r.get("stock_stop"), {k: r.get(k) for k in ("stock_stop", "today")})
MT.DEEP.write_text(json.dumps({"reads": {f"T{i}": {"day": DAY, "cluster": "C5", "why": "talking_head_auto"} for i in range(30)}}))
r = MT.deep_reads(now=NOW, dry=True)
check("A6 switch off: deep reads keep their own 6 a day beside 30 talking-head reads", r.get("room") == 6, r.get("room"))
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
