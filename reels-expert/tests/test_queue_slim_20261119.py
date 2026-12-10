"""slim-1119: the queue page header stays small and the read list is unchanged."""
import json
import sys

sys.path.insert(0, "/home/admin/reels-expert/core")
import source_filter_view as V  # noqa: E402


def test_header_small():
    o = V.overview(status="unreviewed", limit=2)
    header = {k: v for k, v in o.items() if k != "items"}
    assert len(json.dumps(o["production_sources"])) < 2500
    assert len(json.dumps(header)) < 12000
    for c in o["production_sources"]["clusters"].values():
        assert "usable_ids" not in c and "uses" not in c and isinstance(c.get("usable"), int)


def test_items_and_counts_kept():
    o = V.overview(status="unreviewed", limit=200)
    assert o["counts"]["waiting_for_read"] == sum(1 for r in o["items"] if r["read_waiting"]) or o["counts"]["matched"] > 200
    assert o["judge_clusters"] and "error" not in o["judge_clusters"][0]
