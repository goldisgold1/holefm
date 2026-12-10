"""money2-1202 follow-up (PC Claude under Vincent's delegation, Dec 2 ~01:25 CET): all money on a model's own Stacked page counts toward
that model's NET, including the Telegram seller and Telegram channel rows. The per-account split stays as it is (a paid-link sale is the
Telegram seller's, never an account's; NET traces to the account only, Vincent Nov 9) and a Test never gets seller money. Only the MODEL
total adds the seller and channel rows of HER Stacked page (the ledger's creator -> her model page). Stubs and temp files only."""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import goal_models as GM  # noqa: E402
import model_board as MB  # noqa: E402
import stacked_net as SN  # noqa: E402
import unit_money as UM  # noqa: E402

NOW = datetime(2026, 11, 28, 6, 0, tzinfo=timezone.utc)
LINKS1 = [{"code": "AAA", "name": "IG1", "createdAt": "2026-10-01T00:00:00Z", "series": [{"day": "2026-11-02", "signups": 1}]},
          {"code": "TGC", "name": "Telegram Channel", "createdAt": "2026-09-06T00:00:00Z", "series": [{"day": "2026-11-12", "signups": 1}]}]
LINKS2 = [{"code": "BBB", "name": "FB2", "createdAt": "2026-10-01T00:00:00Z", "series": [{"day": "2026-11-06", "signups": 1}]}]
PROFILES = [{"id": "acct_A", "stacked_link_match": ["IG1"]}, {"id": "acct_B", "stacked_link_match": ["FB2"]}]
TESTS = [{"id": "camp_1", "profile_id": "acct_A", "created": "2026-11-01T00:00:00", "evidence_domain": "reel",
          "strategy_cluster": {"id": "C5", "label": "Direct"}, "qualification_read": {"rows": [{"post_id": "p1", "views": 1000}]}}]
MOA = {"acct_A": "M1", "acct_B": "M2"}                 # account -> model (models.of_account)
MOC = {"c1": "M1", "c2": "M2"}                         # Stacked page (ledger creator) -> model (chat_loop_view.creator_models)


def ledger():
    c1 = {"creator": "c1", "links": LINKS1,
          "members": [{"fan": "f1", "joinedAt": "2026-11-02T08:00:00Z"}, {"fan": "f3", "joinedAt": "2026-11-12T08:00:00Z"}],
          "transactions": [{"fan": "f1", "at": "2026-11-11T00:00:00Z", "net": 100.0, "type": "ppv_message"},
                           {"fan": "f1", "at": "2026-11-13T00:00:00Z", "net": 50.0, "type": "ppv_message", "paid_link": True},
                           {"fan": "f3", "at": "2026-11-13T00:00:00Z", "net": 30.0, "type": "tip"}]}           # Telegram channel fan
    c2 = {"creator": "c2", "links": LINKS2, "members": [{"fan": "f2", "joinedAt": "2026-11-06T08:00:00Z"}],
          "transactions": [{"fan": "f2", "at": "2026-11-12T00:00:00Z", "net": 20.0, "type": "tip"},
                           {"fan": "f2", "at": "2026-11-14T00:00:00Z", "net": 7.0, "type": "ppv_message", "paid_link": True}]}
    return {"creators": [c1, c2]}


def build(maps=True):
    lm = Path(tempfile.mkdtemp(prefix="mnc-")) / "stacked_link_map.json"
    lm.write_text(json.dumps({"links": {"TGC": {"owner": "channel_telegram", "label": "Telegram channel", "kind": "channel"}}}))
    kw = {"model_of_account": MOA, "model_of_creator": MOC} if maps else {}
    with mock.patch.object(SN, "LINK_MAP", lm):
        return SN.build(ledger(), PROFILES, {}, TESTS, {}, None, now=NOW, posts=[], **kw)


class StackedNetModelTotal(unittest.TestCase):
    def test_the_account_split_is_unchanged(self):
        nov = build()["by_month"]["2026-11"]
        self.assertEqual({"acct_A": 100.0, SN.SELLER_ID: 57.0, "channel_telegram": 30.0, "acct_B": 20.0}, nov["by_account"])

    def test_the_model_total_adds_the_seller_and_channel_rows_of_her_page(self):
        nov = build()["by_month"]["2026-11"]
        self.assertEqual({"M1": 180.0, "M2": 27.0}, nov["by_model"], "M1 = acct_A 100 + seller 50 + channel 30; M2 = acct_B 20 + seller 7")
        self.assertEqual(0.0, nov["model_unassigned"])

    def test_a_channel_row_of_one_page_names_its_model_a_shared_one_does_not(self):
        nov = build()["by_month"]["2026-11"]
        self.assertEqual({"channel_telegram": "M1"}, nov["channel_models"], "the seller row has money from two pages")

    def test_coverage_windows_carry_the_model_total(self):
        self.assertEqual({"M1": 180.0, "M2": 27.0}, build()["coverage_month"]["by_model"])

    def test_a_test_never_gets_seller_or_channel_money(self):
        out = build()
        self.assertEqual(100.0, out["by_test"]["camp_1"]["net"])
        self.assertEqual(["camp_1"], list(out["by_test"]), "no empty Test rows")

    def test_without_the_maps_there_is_no_model_total(self):
        self.assertNotIn("by_model", build(maps=False)["by_month"]["2026-11"])


class UnitMoneyModelTotal(unittest.TestCase):
    def month(self, bm):
        sn = {"at": "2026-12-01T00:00:00Z", "by_month": {"2026-11": bm}}
        models = [{"id": "M1", "name": "Scarlett", "accounts": [{"id": "acct_A"}]},
                  {"id": "M2", "name": "Vivian", "accounts": [{"id": "acct_B"}]}]
        return UM.build("2026-11", [], [], {}, PROFILES, [], models=models, sn=sn, costs={}, spend_from="2026-10-01")

    def test_model_rows_read_the_model_total(self):
        bm = build()["by_month"]["2026-11"]
        o = self.month(bm)
        net = {m["model_id"]: m["dollars_out"] for m in o["models"]}
        self.assertEqual(180.0, net["M1"])
        self.assertEqual(27.0, net["M2"])
        self.assertEqual(0.0, net.get(None, 0.0), "nothing is left under no model (no double count)")
        rows = {r["account_id"]: r["model"] for r in o["accounts"]}
        self.assertEqual("M1", rows["channel_telegram"])

    def test_an_old_read_without_the_model_total_sums_her_accounts(self):
        bm = {"net": 120.0, "by_account": {"acct_A": 100.0, "channel_telegram": 20.0}, "not_traced": 0.0}
        net = {m["model_id"]: m["dollars_out"] for m in self.month(bm)["models"]}
        self.assertEqual(100.0, net["M1"])
        self.assertEqual(20.0, net[None])


class GoalAndBoardReaders(unittest.TestCase):
    def test_goal_models_past_month_reads_the_model_total(self):
        ICT = ZoneInfo("Asia/Bangkok")
        p = Path(tempfile.mkdtemp(prefix="mnc-")) / "stacked_net.json"
        p.write_text(json.dumps({"at": "2026-12-01T00:00:00Z", "by_month": {"2026-11": build()["by_month"]["2026-11"]}}))

        class Ctx:
            now = datetime(2026, 12, 10, tzinfo=ICT)
        ms = [{"id": "M1", "name": "Scarlett", "launched": True, "accounts": [{"id": "acct_A"}]}]
        with mock.patch.object(GM, "SN_PATH", p):
            v, note = GM.value(Ctx(), "net", datetime(2026, 11, 1, tzinfo=ICT), datetime(2026, 12, 1, tzinfo=ICT), "M1", ms)
        self.assertEqual(180.0, v)
        self.assertIn("Stacked page", note)

    def test_model_board_month_net_reads_the_model_total(self):
        cm = build()["coverage_month"]
        self.assertEqual(180.0, MB._model_month_net(cm, "M1", lambda k: MOA.get(k)))
        old = {"by_account": {"acct_A": 100.0, "channel_telegram": 30.0}}
        self.assertEqual(100.0, MB._model_month_net(old, "M1", lambda k: MOA.get(k)))
        self.assertIsNone(MB._model_month_net({}, "M1", lambda k: MOA.get(k)))


if __name__ == "__main__":
    unittest.main()
