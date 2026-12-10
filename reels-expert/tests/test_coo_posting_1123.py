"""postswitch-1123 on the COO HUD: the Posting block (per-account state, Stop all banner, AdsPower state) and the button API
POST /api/coo/v1/posting {do: pause|resume|stop_all|resume_all|switch_on, account?, why?}. Temp state only."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import coo_hud as CH  # noqa: E402
import post_switch as PS  # noqa: E402


class Posting(unittest.TestCase):
    def setUp(self):
        t = Path(tempfile.mkdtemp())
        PS.FILE, PS.LOCKF, PS.ADS_CFG = t / "ps.json", t / ".lk", t / "ads.json"
        PS.ADS_CFG.write_text(json.dumps({"profiles": {"fb2": "k1"}, "live": {},
                                          "trials": {"fb2:spotlight": {"status": "dry_run_ok"}}}))
        CH._after_write = lambda keys: None

    def src(self):
        return {"posting": CH._r_posting(), "post_accounts": [{"id": "ig1", "label": "IG one", "platform": "instagram"}],
                "bonus": {"accounts": [{"id": "fb2", "label": "FB2", "platform": "facebook"}]}}

    def test_block_lists_accounts_with_state(self):
        PS.pause("ig1", "Elle", "warning")
        p = CH._posting(self.src())
        rows = {a["id"]: a for a in p["accounts"]}
        self.assertEqual(set(rows), {"ig1", "fb2"})
        self.assertEqual(rows["ig1"]["paused"]["by"], "Elle")
        self.assertIsNone(rows["fb2"]["paused"])
        self.assertEqual(rows["fb2"]["ads"], "dry run passed")
        self.assertIsNone(rows["ig1"]["ads"])
        self.assertIsNone(p["stopped"])

    def test_block_shows_stop(self):
        PS.stop_all("Elle", "ban wave")
        self.assertEqual(CH._posting(self.src())["stopped"]["by"], "Elle")

    def test_no_adspower_ids_reach_the_page(self):
        self.assertNotIn("k1", json.dumps(CH._posting(self.src())))

    def test_api_elle_stop_and_resume_all(self):
        self.assertEqual(CH.posting_post("Elle", {"do": "stop_all"})[1], 200)
        self.assertFalse(PS.allowed("ig1")[0])
        self.assertEqual(CH.posting_post("Elle", {"do": "resume_all", "why": ""})[1], 400)
        self.assertEqual(CH.posting_post("Elle", {"do": "resume_all", "why": "cleared"})[1], 200)
        self.assertTrue(PS.allowed("ig1")[0])

    def test_api_pause_needs_account(self):
        self.assertEqual(CH.posting_post("Elle", {"do": "pause"})[1], 400)
        self.assertEqual(CH.posting_post("Elle", {"do": "pause", "account": "ig1"})[1], 200)
        self.assertFalse(PS.allowed("ig1")[0])

    def test_api_stranger_refused(self):
        self.assertEqual(CH.posting_post(None, {"do": "stop_all"})[1], 401)
        self.assertTrue(PS.allowed("ig1")[0])

    def test_api_switch_on_is_vincents(self):
        self.assertEqual(CH.posting_post("Elle", {"do": "switch_on", "account": "fb2"})[1], 403)
        self.assertEqual(CH.posting_post("Vincent", {"do": "switch_on", "account": "fb2"})[1], 200)
        self.assertEqual(PS.ads_state("fb2"), "live")

    def test_api_unknown_action(self):
        self.assertEqual(CH.posting_post("Elle", {"do": "delete_everything"})[1], 400)


if __name__ == "__main__":
    unittest.main()
