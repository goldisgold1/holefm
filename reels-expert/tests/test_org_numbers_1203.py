"""org-1203 parts 5, 4, 2, 3: the daily number report per owner, the station lights, the Doctor routing to owners + the COS's owner
lines, the COS's own score. Temp dirs and stubs only. Run: .venv/bin/python -m unittest tests.test_org_numbers_1203"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
TMP = Path(tempfile.mkdtemp(prefix="org1203n-"))
shutil.copy(ROOT / "state" / "business_map.json", TMP / "business_map.json")
os.environ["BUSINESS_MAP_FILE"] = str(TMP / "business_map.json")
os.environ["OWNER_NUMBERS_STATE_DIR"] = str(TMP)

import business_map as BM  # noqa: E402
BM.FILE = Path(os.environ["BUSINESS_MAP_FILE"])   # another test module may have imported it first

NOW = datetime(2026, 12, 3, 6, 0, tzinfo=timezone.utc)


def iso(d):
    return d.isoformat()


def src(score=None, kpi=None, check=None, at=NOW):
    return {"score": {"at": iso(at), "rows": score or {}}, "kpi": {"at": iso(at), "rows": kpi or {}},
            "check": {"at": iso(at), "rows": check or {}}}


class Part5Numbers(unittest.TestCase):
    def setUp(self):
        import owner_numbers as ON
        self.ON = ON

    def test_light_from_the_band_grey_when_missing_or_stale(self):
        s = src(score={"reels": {"value": 40, "value_label": "40%", "status": "red"},
                       "supply": {"value": 3, "value_label": "3 wk", "status": "green"},
                       "tests": {"value": None, "value_label": "Not measured", "status": "green"}},
                kpi={"views_per_reel": {"v": 900, "vl": "900", "s": "yellow"}},
                check={"stories": {"value": 8.3, "face": "8 days", "status": "green"}})
        st = self.ON.build(NOW, BM.load(), s)["stations"]
        self.assertEqual((st["made"]["light"], st["made"]["owner"]), ("red", "Producer"))
        self.assertEqual(st["sources"]["light"], "green")
        self.assertEqual(st["views"]["light"], "yellow")
        self.assertEqual(st["tests"]["light"], "grey")        # green without a number is never green
        self.assertEqual(st["pvr"]["light"], "grey")          # missing = grey "not measured"
        self.assertEqual(st["pvr"]["word"], "not measured")
        old = self.ON.build(NOW, BM.load(), src(check={"stories": {"value": 8.3, "status": "green"}}, at=NOW - timedelta(hours=3)))
        self.assertEqual(old["stations"]["stories"]["light"], "grey")   # check numbers older than 1 h are not green
        self.assertIn("stale", old["stations"]["stories"]["word"])

    def test_daily_report_written_once_per_day(self):
        with mock.patch.object(self.ON, "sources", return_value=src(score={"reels": {"value": 40, "status": "red"}})):
            self.ON.write(NOW)
            self.ON.write(NOW + timedelta(minutes=5))
            self.ON.write(NOW + timedelta(days=1))
        doc = json.loads((TMP / "owner_numbers.json").read_text())
        self.assertEqual(len(doc["days"]), 2)
        self.assertEqual(doc["latest"]["stations"]["made"]["light"], "red")
        self.assertIn("strategist", doc["latest"]["by_bot"])
        self.assertIn("cos_reach", doc["latest"])

    def test_morning_snapshot_writes_the_report(self):
        import morning_report as MR
        with mock.patch.object(MR, "snapshot", return_value={}), mock.patch.object(self.ON, "write", return_value={}) as w:
            MR.main(["snapshot", "--dry"])
        w.assert_called_once()
        self.assertTrue(w.call_args.kwargs.get("dry"))


class Part4Lights(unittest.TestCase):
    def test_tracker_station_lights(self):
        import system_tracker as ST
        boxes = {"stories": {"value": 8.3, "face": "8 days", "status": "green"}, "chatbot": {"value": None, "status": "green"},
                 "labels_health": {"value": 0, "status": "grey", "face": "not measured yet"}}
        with mock.patch("owner_numbers.sources", return_value=src()):
            out = ST.station_lights(boxes, NOW)
        lt = {k: v["light"] for k, v in out["stations"].items()}
        self.assertEqual(lt["stories"], "green")
        self.assertEqual(lt["chat"], "grey")
        self.assertEqual(lt["labels"], "grey")
        self.assertEqual(lt["made"], "grey")
        self.assertNotIn("green", {lt[k] for k in ("chat", "labels", "made", "pvr")})


class Part2Doctor(unittest.TestCase):
    def test_stuck_item_goes_to_its_owner_bot(self):
        import doctor as D
        cs = [{"id": "no_result", "station": "tests", "owner": "chief"},
              {"id": "source_video_record", "station": "posted", "owner": "chief"},
              {"id": "wake_cap", "station": "plan", "owner": "chief"},
              {"id": "pixel_read", "station": "pvr", "owner": "Elle"},
              {"id": "x", "station": "made", "owner": "code"},
              {"id": "analyst_over_service", "station": "posted", "owner": "chief"}]
        out = {c["id"]: c["owner"] for c in D.to_owners(cs, BM.load())}
        self.assertEqual(out, {"no_result": "strategist", "source_video_record": "publisher", "wake_cap": "chief",
                               "pixel_read": "Elle", "x": "code", "analyst_over_service": "analyst"})
        self.assertEqual(cs[0].get("routed_from"), "chief")

    def test_cos_card_is_owner_lines(self):
        import doctor as D
        rep = {"stations": {"views": {"station": "views", "owner": "Strategist", "light": "red", "value_label": "149"},
                            "made": {"station": "made", "owner": "Producer", "light": "green", "value_label": "100%"},
                            "pvr": {"station": "pvr", "owner": "Strategist", "light": "grey", "value_label": None}}}
        cards = []
        fns = {"card": lambda who, title, body, key: cards.append((who, title, body)), "wake": lambda *a: None}
        late = [{"id": "a", "station": "made", "owner": "producer", "label": "x", "fix": "y", "n": 2, "refs": [], "sample": "",
                 "overdue": True, "level": 2, "model": "M1", "oldest_h": 5}]
        D.route(late, {}, {}, fns, numbers=rep)
        cos = [c for c in cards if c[0] == "chief"]
        self.assertEqual(len(cos), 1)
        body = cos[0][2]
        self.assertIn("- Strategist: views 149 (red)", body)
        self.assertIn("- Producer: 1 stuck past due", body)
        self.assertIn("- not measured: pvr", body)
        self.assertNotIn("made 100%", body)


class Part3CosScore(unittest.TestCase):
    def test_reach_counts_items_reaching_vincent_and_elle(self):
        import owner_numbers as ON
        ts = {"a": {"owner": "ceo", "created_at": "2026-12-03T01:00:00Z"}, "b": {"owner": "coo", "created_at": "2026-12-03T02:00:00Z"},
              "c": {"owner": "chief", "created_at": "2026-12-03T02:00:00Z"}, "d": {"owner": "you", "created_at": "2026-12-02T02:00:00Z"}}
        (TMP / "work_planning.json").write_text(json.dumps({"tasks": ts}))
        r = ON.reach(NOW, days=7, state=TMP)
        self.assertEqual(r["today"], {"Vincent": 1, "Elle": 1})
        self.assertEqual(r["days"]["2026-12-02"], {"Vincent": 1, "Elle": 0})

    def test_scoreboard_shows_the_cos_score(self):
        import week_scorecard as WS
        with mock.patch("owner_numbers.reach", return_value={"today": {"Vincent": 3, "Elle": 1}, "per_day": {"Vincent": 2.5, "Elle": 1.0},
                                                             "window_days": 7, "days": {}}):
            r = WS._cos_reach(None, NOW)
        self.assertEqual(r["value"], 3.5)
        self.assertIn("Vincent 2.5", r["value_label"])
        self.assertIn("cos_reach", [m[0] for m in WS.METRICS])
        self.assertEqual(WS._owner("cos_reach", "x"), "COS")


if __name__ == "__main__":
    unittest.main()
