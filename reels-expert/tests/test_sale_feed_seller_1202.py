"""money2-1202 C-MN01 (Part N): a sale the ledger marks as made through a Stacked paid link (the Telegram seller's "For cutie" links)
is the Telegram seller's in the sale feed, not the account the fan came in through. Temp state dir, stubbed reads, no live file."""
import importlib.util, json, os, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp())
os.environ["SALE_FEED_STATE_DIR"] = str(TMP)
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
spec = importlib.util.spec_from_file_location("sale_feed_seller_t", ROOT / "core" / "sale_feed.py")
SF = importlib.util.module_from_spec(spec)
spec.loader.exec_module(SF)
ICT = ZoneInfo("Asia/Bangkok")
NOW = datetime(2026, 11, 25, 12, 0, tzinfo=ICT)


def z(d):
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class PaidLinkSaleIsTheSellers(unittest.TestCase):
    def test_paid_link_sale_goes_to_the_telegram_seller(self):
        (TMP / "stacked_net.json").write_text(json.dumps({"fans": [{"fan": "f1", "net": 80.0, "account_ids": {"fb1": 1.0}}]}))
        a, b = NOW - timedelta(hours=2), NOW - timedelta(hours=1)
        tx = [{"id": "P1", "at": z(a), "type": "ppv_message", "net": 30.0, "status": "succeeded"},
              {"id": "C1", "at": z(b), "type": "ppv_message", "net": 50.0, "status": "succeeded"}]
        led = [{"fan": "f1", "at": z(a), "type": "ppv_message", "net": 30.0, "paid_link": True},
               {"fan": "f1", "at": z(b), "type": "ppv_message", "net": 50.0, "paid_link": False}]
        SF.run(now=NOW, fetch=lambda s, e: {"transactions": [dict(t) for t in tx], "capped": False, "read_at": z(NOW)},
               ledger=lambda: {"creators": [{"members": [{"fan": "f1", "spend": 80.0}], "transactions": led}]})
        rows = {r["tx"]: r for r in (json.loads(l) for l in (TMP / "sale_feed.jsonl").read_text().splitlines() if l.strip())}
        self.assertEqual("telegram_seller", rows["P1"]["account"])
        self.assertTrue(rows["P1"]["paid_link"])
        self.assertEqual("fb1", rows["C1"]["account"], "a chat sale keeps the fan's account")
        self.assertFalse(rows["C1"]["paid_link"])


class WhalesListJoin(unittest.TestCase):
    """C-MN05 (R-WHALE: "over $200, or on the Whales list"): the read helper hashes the HoleAI Whales list members' Stacked ids the
    same way it hashes buyers (creators[].whales); a listed fan's sale is a whale sale even under $200. No list = as before."""
    def run_feed(self, whales):
        tmp = Path(tempfile.mkdtemp())
        os.environ["SALE_FEED_STATE_DIR"] = str(tmp)
        sp = importlib.util.spec_from_file_location("sale_feed_whale_t", ROOT / "core" / "sale_feed.py")
        sf = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(sf)
        (tmp / "stacked_net.json").write_text(json.dumps({"fans": [{"fan": "f2", "net": 40.0, "account_ids": {"ig1": 1.0}}]}))
        a = NOW - timedelta(hours=1)
        tx = [{"id": "W1", "at": z(a), "type": "tip", "net": 40.0, "status": "succeeded"}]
        cr = {"members": [{"fan": "f2", "spend": 40.0}], "transactions": [{"fan": "f2", "at": z(a), "type": "tip", "net": 40.0}]}
        if whales is not None:
            cr["whales"] = whales
        sf.run(now=NOW, fetch=lambda s, e: {"transactions": [dict(t) for t in tx], "capped": False, "read_at": z(NOW)},
               ledger=lambda: {"creators": [cr]})
        return [json.loads(l) for l in (tmp / "sale_feed.jsonl").read_text().splitlines() if l.strip()][0]

    def test_a_listed_fan_is_a_whale_under_200(self):
        r = self.run_feed(["f2"])
        self.assertTrue(r["whale"])
        self.assertEqual("whale", r["kind"])

    def test_without_the_list_nothing_changes(self):
        self.assertFalse(self.run_feed(None)["whale"])
        self.assertFalse(self.run_feed([])["whale"])


if __name__ == "__main__":
    unittest.main()
