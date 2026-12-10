"""Market Machine Plan 1, Task 2: one cluster answer that follows merges.
market_trends.cluster_truth is the ONE answer for a Reel's cluster (Analyst wins, else a strict v2+ label guess on a live cluster).
A guess naming a MERGED cluster (NC21 merged into NC24) returned None, so the Reel fell out of every count; the Stage A page kept its
own copy of the label half with the same gap. Now both go through one helper that maps a merged id to its survivor first.
Usage: python tests/test_cluster_truth_merge_mm1.py"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
import market_trends as MT  # noqa: E402
import stagea_page as SP  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


LIVE = {"NC24", "C5", "C2"}
MERGED = {"NC21": "NC24", "OLD": "NC21"}   # a chain: OLD -> NC21 -> NC24
res = lambda g: (lambda c: [c := MERGED.get(c, c) for _ in range(5)][-1])(str(g or "").upper() or None) if g else None

_ac, _ji, _rs = MT._analyst_clusters, MT._judge_ids, getattr(MT, "_resolve", None)
MT._analyst_clusters = lambda: {}
MT._judge_ids = lambda: LIVE
MT._resolve = res
try:
    lab = {"cluster_guess": "NC21", "v": 3}
    check("T1 a guess of a merged cluster counts for its survivor", MT.cluster_truth("x", lab) == "NC24", MT.cluster_truth("x", lab))
    check("T2 merge chains are followed", MT.cluster_truth("x", {"cluster_guess": "OLD", "v": 3}) == "NC24")
    check("T3 an archived (not live, not merged) guess stays out", MT.cluster_truth("x", {"cluster_guess": "C3", "v": 3}) is None)
    check("T4 a live guess is unchanged", MT.cluster_truth("x", {"cluster_guess": "C5", "v": 3}) == "C5")
    check("T5 v1 guesses still never count", MT.cluster_truth("x", {"cluster_guess": "NC21", "v": 1}) is None)
    MT._analyst_clusters = lambda: {"x": "C2"}
    check("T6 the Analyst's read still wins", MT.cluster_truth("x", lab) == "C2")
    MT._analyst_clusters = lambda: {}
    SP_got = SP.bucket("x", lab, {}, LIVE)
    check("T7 the Stage A page gives the same answer as cluster_truth", SP_got == MT.cluster_truth("x", lab) == "NC24", SP_got)

    def boom(g):
        raise RuntimeError("cluster state unreadable")
    MT._resolve = boom
    check("T8 an unreadable merge table never breaks the answer (falls back to the raw guess)",
          MT.cluster_truth("x", {"cluster_guess": "C5", "v": 3}) == "C5" and MT.cluster_truth("x", lab) is None)
finally:
    MT._analyst_clusters, MT._judge_ids = _ac, _ji
    if _rs is None:
        MT.__dict__.pop("_resolve", None)
    else:
        MT._resolve = _rs

print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
