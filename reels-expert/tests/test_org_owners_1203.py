"""org-1203 part 1: state/business_map.json is the only home for owners. Every check (System Tracker), push scenario, Morning Report KPI
and week scorecard row is named there, and each reader prints the owner the map gives (a changed map changes every page).
Temp copies only. Run: .venv/bin/python -m unittest tests.test_org_owners_1203"""
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
TMP = Path(tempfile.mkdtemp(prefix="org1203-"))
MAP = TMP / "business_map.json"
shutil.copy(ROOT / "state" / "business_map.json", MAP)
os.environ["BUSINESS_MAP_FILE"] = str(MAP)

import business_map as BM  # noqa: E402
BM.FILE = Path(os.environ["BUSINESS_MAP_FILE"])   # another test module may have imported it first


def keys():
    cfg = json.loads((ROOT / "state" / "system_tracker_config.json").read_text(encoding="utf-8"))
    checks = set(cfg["boxes"]) | set(cfg.get("custom_checks") or {})
    src = (ROOT / "core" / "push.py").read_text(encoding="utf-8")
    blk = src[src.index("def _scenarios"):src.index("def _retry_ok")]
    push = set(re.findall(r"\"key\": f?\"([^\"]+)\"", blk))
    kpis = set(re.findall(r"_kpi\(\"([a-z_0-9]+)\"", (ROOT / "core" / "morning_report.py").read_text(encoding="utf-8")))
    import week_scorecard as WS
    scores = {m[0] for m in WS.METRICS}
    return checks, push, kpis, scores


def edit(fn):
    d = json.loads(MAP.read_text(encoding="utf-8"))
    fn(d)
    MAP.write_text(json.dumps(d), encoding="utf-8")


class OneOwnerList(unittest.TestCase):
    def setUp(self):
        shutil.copy(ROOT / "state" / "business_map.json", MAP)

    def test_every_owner_is_named_in_the_map(self):
        checks, push, kpis, scores = keys()
        bm = BM.load()
        miss = {"checks": sorted(k for k in checks if BM.owner_of("checks", k, bm=bm) is None),
                "push": sorted(k for k in push if BM.owner_of("push", k, bm=bm) is None),
                "kpis": sorted(k for k in kpis if BM.owner_of("kpis", k, bm=bm) is None),
                "scores": sorted(k for k in scores if BM.owner_of("scores", k, bm=bm) is None)}
        self.assertEqual(miss, {"checks": [], "push": [], "kpis": [], "scores": []})

    def test_new_stations_have_owners(self):
        st = BM.all_stations(BM.load())
        want = {"labels": "labeller", "market_map": "market", "account_health": "rosie", "stories": "story_maker",
                "carousels": "carousel_maker", "chat": "chatbot", "pvr": "strategist", "tests": "strategist"}
        self.assertEqual({k: (st.get(k) or {}).get("owners", {}).get("bot") for k in want}, want)
        for k, s in st.items():
            self.assertIn("from", s.get("number") or {}, k)

    def test_tracker_reads_the_map(self):
        import system_tracker as ST
        self.assertEqual(ST._bm_owner("labels_health"), "Labeller")
        edit(lambda d: d["businesses"]["M1"]["stations"]["labels"]["owners"].update(bot="analyst"))
        self.assertEqual(ST._bm_owner("labels_health"), "Analyst")

    def test_push_reads_the_map(self):
        import push as P
        self.assertEqual(P._bm_bot("stories", "x"), "story_maker")
        edit(lambda d: d["businesses"]["M1"]["stations"]["stories"]["owners"].update(bot="rosie"))
        self.assertEqual(P._bm_bot("stories", "x"), "rosie")
        self.assertEqual(P.OWNER_BOTS.get("Labeller"), "labeller")
        self.assertEqual(P.OWNER_BOTS.get("Market bot"), "market")

    def test_morning_report_reads_the_map(self):
        import morning_report as MR
        self.assertEqual(MR._kpi("views_per_reel", "Views", "S9", 1, 2, value_label="1", target_label="2", owner="Nobody")["owner"],
                         "Strategist")
        edit(lambda d: d["businesses"]["M1"]["stations"]["views"]["owners"].update(bot="producer"))
        self.assertEqual(MR._kpi("views_per_reel", "Views", "S9", 1, 2, value_label="1", target_label="2", owner="Nobody")["owner"],
                         "Producer")

    def test_scorecard_reads_the_map(self):
        import week_scorecard as WS
        self.assertEqual(WS._owner("reels", "Nobody"), "Producer")
        edit(lambda d: d["businesses"]["M1"]["stations"]["made"]["owners"].update(bot="strategist"))
        self.assertEqual(WS._owner("reels", "Nobody"), "Strategist")

    def test_canvas_refuses_owner_edits(self):
        import tracker_canvas as TC
        with self.assertRaises(Exception) as cm:
            TC._owner_guard("owner")
        self.assertIn("business_map", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
