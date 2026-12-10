"""phone-1122 (Vincent Nov 22: "Phone is COO stuff, thats suppose to be a task when phone go offline").
Phone presence from the PC heartbeat; offline > 30 min while a phone job is due -> Elle's Do now + ONE Rosie card; seen again -> cleared.
Also the Settings · caps routes (caps-1122) and the ingest field the PC now sends."""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "core"))
import phone_watch as PW  # noqa: E402

NOW = datetime(2026, 11, 22, 19, 0, tzinfo=timezone.utc)
PUB = {"live": True, "cta": [{"key": "ig_18|2026-11-22|2", "account": "ig_18", "label": "IG18", "at": "2026-11-22T19:20:00Z", "status": None}],
       "posts": []}


def ing(seen_min_ago=None, known=True):
    d = {"received_at": "2026-11-22T18:58:00Z"}
    if known:
        d["phone"] = {"seen": seen_min_ago is not None and seen_min_ago < 5}
    if seen_min_ago is not None:
        d["phone_seen_at"] = (NOW - timedelta(minutes=seen_min_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return d


class Status(unittest.TestCase):
    def test_unknown_presence_never_fires(self):
        st = PW.status(ing(None, known=False), PUB, NOW)
        self.assertIsNone(st["offline"])
        self.assertFalse(st["task"])

    def test_seen_recently_is_online(self):
        st = PW.status(ing(10), PUB, NOW)
        self.assertIs(st["offline"], False)
        self.assertFalse(st["task"])

    def test_offline_with_cta_due_is_a_task(self):
        st = PW.status(ing(45), PUB, NOW)
        self.assertTrue(st["offline"])
        self.assertEqual(st["away_min"], 45)
        self.assertTrue(st["task"])
        self.assertEqual(st["due"][0]["label"], "IG18")

    def test_never_seen_but_reported_is_offline(self):
        self.assertTrue(PW.status(ing(None), PUB, NOW)["offline"])

    def test_offline_but_nothing_due_is_no_task(self):
        for pub in ({**PUB, "live": False},                                                   # rule not live: CTA goes nowhere by phone
                    {**PUB, "cta": [{**PUB["cta"][0], "at": "2026-11-22T21:00:00Z"}]},        # slot 2 h away
                    {**PUB, "cta": [{**PUB["cta"][0], "status": "posted"}]},                  # already posted
                    {**PUB, "posts": [{"key": PUB["cta"][0]["key"], "status": "posted"}]}):   # the phone posted it
            st = PW.status(ing(45), pub, NOW)
            self.assertTrue(st["offline"])
            self.assertFalse(st["task"], pub)

    def test_do_now_item(self):
        self.assertIsNone(PW.do_now_item(PW.status(ing(10), PUB, NOW)))
        it = PW.do_now_item(PW.status(ing(45), PUB, NOW))
        self.assertEqual(it["label"], "Bring the phone online")
        self.assertEqual(it["open"], "publishing")
        self.assertEqual(it["tone"], "red")
        self.assertIn("45 min", it["sub"])


class Run(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = mock.patch.object(PW, "OUT", Path(self.tmp.name) / "phone_watch.json")
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.tmp.cleanup()

    def test_one_card_per_spell_then_closed_when_seen(self):
        made, closed = [], []
        card = lambda t, b, k: (made.append(k), f"T{len(made)}")[1]
        close = lambda cid, ev: closed.append(cid)
        off = PW.status(ing(45), PUB, NOW)
        r1 = PW.run(NOW, {}, card_fn=card, close_fn=close, st=off)
        self.assertEqual(r1["made"], "T1")
        r2 = PW.run(NOW + timedelta(minutes=15), r1, card_fn=card, close_fn=close, st=off)   # still offline: no second card
        self.assertIsNone(r2["made"])
        self.assertEqual(len(made), 1)
        r3 = PW.run(NOW + timedelta(minutes=30), r2, card_fn=card, close_fn=close, st=PW.status(ing(2), PUB, NOW))
        self.assertEqual(closed, ["T1"])
        self.assertIsNone(r3["spell"])
        PW.run(NOW + timedelta(hours=2), r3, card_fn=card, close_fn=close, st=off)   # a new spell -> a new card, new key
        self.assertEqual(len(made), 2)
        saved = json.loads((Path(self.tmp.name) / "phone_watch.json").read_text())
        self.assertTrue(saved["spell"]["card"])

    def test_no_card_without_a_due_job_and_retry_after_card_error(self):
        boom = mock.Mock(side_effect=RuntimeError("board busy"))
        r = PW.run(NOW, {}, card_fn=boom, st=PW.status(ing(45), {**PUB, "live": False}, NOW))
        boom.assert_not_called()
        r = PW.run(NOW, {}, card_fn=boom, st=PW.status(ing(45), PUB, NOW))
        self.assertIsNone(r["spell"])           # failed -> tried again next pass
        self.assertTrue(r["errors"])


class Ingest(unittest.TestCase):
    def test_phone_seen_at_is_stamped_and_carried(self):
        import dash_live as DL
        with tempfile.TemporaryDirectory() as d:
            tok = Path(d) / "tok"
            tok.write_text("t0k")
            out = Path(d) / "ingest.json"
            with mock.patch.object(DL, "INGEST_TOKEN", tok), mock.patch.object(DL, "INGEST", out):
                r, c = DL.ingest("t0k", json.dumps({"pc": "x", "phone": {"seen": True}}).encode())
                self.assertEqual(c, 200, r)
                first = json.loads(out.read_text())["phone_seen_at"]
                self.assertTrue(first)
                r, c = DL.ingest("t0k", json.dumps({"pc": "x", "phone": {"seen": False}}).encode())
                self.assertEqual(c, 200, r)
                self.assertEqual(json.loads(out.read_text())["phone_seen_at"], first)   # carried, not refreshed
                r, c = DL.ingest("t0k", json.dumps({"pc": "x", "phone_seen_at": "2030-01-01T00:00:00Z"}).encode())
                self.assertEqual(c, 400)                                                  # the PC cannot set the time itself


class CooDoNow(unittest.TestCase):
    def test_phone_item_leads_elles_do_now(self):
        import coo_hud as CH
        st = PW.status(ing(45), PUB, NOW)
        rows = CH._do_now({"publishing": {"phone": {"watch": st}}})
        self.assertEqual(rows[0]["key"], "phone")
        self.assertFalse(any(r["key"] == "phone" for r in CH._do_now({"publishing": {"phone": {"watch": PW.status(ing(5), PUB, NOW)}}})))
        self.assertEqual(CH._do_now({}), [])


class Routes(unittest.TestCase):
    def test_caps_routes_are_wired_get_and_post(self):
        src = (ROOT / "dashboard" / "app.py").read_text(encoding="utf-8")
        self.assertEqual(src.count('if u.path == "/api/settings/v1/caps":'), 2)
        self.assertIn("CAPS.api_get(self._ops_person())", src)
        self.assertIn("CAPS.api_post(self._ops_person(), body if isinstance(body, dict) else None)", src)

    def test_settings_page_exists_and_reads_the_route(self):
        page = (ROOT / "dashboard" / "assets" / "hole" / "settings.html").read_text(encoding="utf-8")
        self.assertIn("/api/settings/v1/caps", page)
        self.assertIn('name="viewport"', page)

    def test_sensors_watch_runs_the_phone_part(self):
        self.assertIn("phone_watch", (ROOT / "core" / "sensors_watch.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
