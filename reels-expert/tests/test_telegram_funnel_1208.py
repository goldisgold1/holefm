"""Unit & HTTP integration tests for Telegram Funnel Tracker (telegram-funnel-1208).

Covers:
  1. 4-step funnel math (Bio Link Clicks -> Card Link Clicks -> Telegram Group Joins -> Messages Sent) + bridge warnings
  2. chat_member / chat_join_request / new_chat_members per-account invite link attribution & (chat_id, user_id, day) deduplication
  3. Inbound DM / message & sale attribution back to joined account_id
  4. t.me subscriber parser ("208 subscribers" -> 208, HTML entity unescape) + snapshot deduplication & joins_delta
  5. Bot API polling isolation (never uses TELEGRAM_BOT_TOKEN / ClaudeJarvisss_bot)
  6. HTTP route auth wall: Vincent 200 vs Elle 403 vs anon 403, plus webhook X-Telegram-Bot-Api-Secret-Token 403/200

Run:
  cd /home/admin/reels-expert && .venv/bin/python -m unittest tests/test_telegram_funnel_1208.py -v
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT), str(ROOT / "core")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import telegram_funnel as TGF  # noqa: E402


SAMPLE_TME_HTML_208 = """<!DOCTYPE html>
<html>
<head>
  <meta property="og:title" content="Scarlett&#39;s...">
</head>
<body>
  <div class="tgme_page_title" dir="auto"><span dir="auto">Scarlett&#39;s...</span></div>
  <div class="tgme_page_extra">208 subscribers</div>
</body>
</html>
"""

SAMPLE_TME_HTML_215 = """<!DOCTYPE html>
<html>
<head>
  <meta property="og:title" content="Scarlett&#39;s...">
</head>
<body>
  <div class="tgme_page_extra">215 subscribers</div>
</body>
</html>
"""


class _FakeResponse:
    def __init__(self, body: bytes, status: int = 200):
        self._body = body
        self.status = status

    def read(self, n: int = -1) -> bytes:
        return self._body if n < 0 else self._body[:n]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _mock_bridge_config():
    return (
        200,
        {
            "schema_version": "bridge-pages.v2",
            "pages": [
                {
                    "id": "ig17",
                    "account_id": "ig_17",
                    "name": "Scarlett Rose",
                    "handle": "scarlett.rosie_",
                    "enabled": True,
                    "protection": {"human_check": False},
                    "links": [
                        {
                            "id": "main",
                            "destination_url": "https://t.me/+IG17LINK",
                            "adult": False,
                            "visible": True,
                        }
                    ],
                },
                {
                    "id": "example",
                    "account_id": "ig_zernio_1",
                    "name": "Scarlett Rose",
                    "handle": "your.account",
                    "enabled": True,
                    "protection": {"human_check": True},
                    "links": [
                        {
                            "id": "main",
                            "destination_url": "https://t.me/+GAtEIqM43I0yYTQ1",
                            "adult": True,
                            "visible": True,
                        }
                    ],
                },
            ],
        },
    )


def _mock_bridge_stats(date_from=None, date_to=None, account_id=None):
    return (
        200,
        {
            "schema_version": "bridge-stats.v1",
            "accounts": [
                {"account_id": "ig_17", "page_id": "ig17", "visits": 100, "clicks": 60, "us_clicks": 45},
                {"account_id": "ig_zernio_1", "page_id": "example", "visits": 20, "clicks": 10, "us_clicks": 5},
            ],
        },
    )


class TestTelegramFunnelCore(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.store = Path(self.td.name) / "telegram_funnel.json"
        TGF._HEALTH_CACHE.clear()

    def tearDown(self):
        self.td.cleanup()
        TGF._HEALTH_CACHE.clear()

    def test_parse_tme_subscribers_and_delta(self):
        parsed = TGF.parse_tme_subscribers(SAMPLE_TME_HTML_208)
        self.assertEqual(parsed["title"], "Scarlett's...")
        self.assertEqual(parsed["subscribers"], 208)
        self.assertEqual(parsed["kind"], "channel")
        self.assertTrue(parsed["valid"])

        parsed_spaced = TGF.parse_tme_subscribers(
            '<meta property="og:title" content="VIP"><div class="tgme_page_extra">1 234 members, 12 online</div>'
        )
        self.assertEqual(parsed_spaced["subscribers"], 1234)
        self.assertEqual(parsed_spaced["kind"], "group")

        # Snapshot deduplication + delta computation
        with mock.patch("urllib.request.urlopen", return_value=_FakeResponse(SAMPLE_TME_HTML_208.encode())):
            h1 = TGF.check_invite_link_health("https://t.me/+GAtEIqM43I0yYTQ1", store_path=self.store)
            self.assertTrue(h1["ok"])
            self.assertEqual(h1["subscribers"], 208)
            # Second identical check on same day should deduplicate
            h2 = TGF.check_invite_link_health("https://t.me/+GAtEIqM43I0yYTQ1", store_path=self.store)
            self.assertEqual(h2["subscribers"], 208)
            st = TGF.load_store(self.store)
            self.assertEqual(len(st["subscriber_snapshots"]), 1)

        # Growth to 215 should append and yield delta = +7
        with mock.patch("urllib.request.urlopen", return_value=_FakeResponse(SAMPLE_TME_HTML_215.encode())):
            h3 = TGF.check_invite_link_health("https://t.me/+GAtEIqM43I0yYTQ1", store_path=self.store)
            self.assertEqual(h3["subscribers"], 215)
            st = TGF.load_store(self.store)
            self.assertEqual(len(st["subscriber_snapshots"]), 2)

        with mock.patch("bridge_admin.get_config", side_effect=_mock_bridge_config), \
             mock.patch("bridge_admin.stats", side_effect=_mock_bridge_stats), \
             mock.patch("urllib.request.urlopen", return_value=_FakeResponse(SAMPLE_TME_HTML_215.encode())):
            summary = TGF.get_funnel_summary(days=7, refresh_health=False, store_path=self.store)
            self.assertEqual(summary["totals"]["snapshot_joins_delta"], 7)
            self.assertEqual(summary["totals"]["joins"], 7)

    def test_chat_member_attribution_dedup_and_dm_attribution(self):
        # Register per-account invite links
        TGF.record_event(
            {
                "type": "invite_links",
                "invite_links": {
                    "https://t.me/+IG17LINK": {"account_id": "ig_17", "handle": "scarlett.rosie_"},
                    "https://t.me/+IG18LINK": {"account_id": "ig_18", "handle": "scarlett_1_rosie"},
                },
            },
            store_path=self.store,
        )

        now_unix = int(time.time())
        upd_join = {
            "update_id": 1001,
            "chat_member": {
                "chat": {"id": -100123456, "title": "Scarlett VIP"},
                "date": now_unix,
                "old_chat_member": {"status": "left", "user": {"id": 55501, "username": "alex_us"}},
                "new_chat_member": {"status": "member", "user": {"id": 55501, "username": "alex_us", "first_name": "Alex"}},
                "invite_link": {"invite_link": "https://t.me/+IG17LINK", "name": "ig17"},
            },
        }
        r1 = TGF.ingest_telegram_update(upd_join, store_path=self.store)
        self.assertTrue(r1["handled"])
        self.assertFalse(r1["duplicate"])
        self.assertEqual(r1["account_id"], "ig_17")

        # Duplicate join on same (chat_id, user_id, day) must be deduplicated
        r2 = TGF.ingest_telegram_update(upd_join, store_path=self.store)
        self.assertTrue(r2["duplicate"])
        self.assertEqual(len(TGF.load_store(self.store)["joins"]), 1)

        # Truncated Telegram invite link prefix match for second user on ig_18
        upd_join_2 = {
            "update_id": 1002,
            "chat_join_request": {
                "chat": {"id": -100123456, "title": "Scarlett VIP"},
                "date": now_unix,
                "from": {"id": 55502, "username": "bob_tx"},
                "invite_link": {"invite_link": "https://t.me/+IG18...", "name": ""},
            },
        }
        r3 = TGF.ingest_telegram_update(upd_join_2, store_path=self.store)
        self.assertTrue(r3["handled"])
        self.assertEqual(r3["account_id"], "ig_18")

        # Inbound DM from user 55501 auto-attributes to ig_17
        upd_dm = {
            "update_id": 1003,
            "message": {
                "message_id": 77,
                "date": now_unix,
                "chat": {"id": 55501, "type": "private"},
                "from": {"id": 55501, "username": "alex_us"},
                "text": "hey scarlett",
            },
        }
        rdm = TGF.ingest_telegram_update(upd_dm, store_path=self.store)
        self.assertTrue(rdm["handled"])
        self.assertEqual(rdm["event_type"], "message")
        self.assertEqual(rdm["account_id"], "ig_17")

        # Manual sale by username auto-attributes to ig_18
        rsale = TGF.record_event(
            {"type": "sale", "username": "@bob_tx", "amount_usd": 49.0, "product": "VIP"},
            store_path=self.store,
        )
        self.assertEqual(rsale["record"]["account_id"], "ig_18")

        # Check 4-step funnel math + bridge warnings
        with mock.patch("bridge_admin.get_config", side_effect=_mock_bridge_config), \
             mock.patch("bridge_admin.stats", side_effect=_mock_bridge_stats), \
             mock.patch("urllib.request.urlopen", return_value=_FakeResponse(SAMPLE_TME_HTML_208.encode())):
            summary = TGF.get_funnel_summary(days=7, refresh_health=True, store_path=self.store)

        self.assertTrue(summary["ok"])
        self.assertEqual(summary["schema"], "telegram-funnel.v1")
        steps = {s["key"]: s for s in summary["steps"]}
        self.assertEqual(steps["bio_visits"]["count"], 120)
        self.assertEqual(steps["card_clicks"]["count"], 70)
        self.assertEqual(steps["card_clicks"]["pct_of_prev"], 58.3)
        self.assertEqual(steps["tg_joins"]["count"], 2)
        self.assertEqual(steps["dm_messages"]["count"], 1)
        self.assertEqual(steps["dm_messages"]["pct_of_prev"], 50.0)
        self.assertEqual(summary["totals"]["sales"], 1)
        self.assertEqual(summary["totals"]["sales_revenue_usd"], 49.0)

        warn_codes = {w["code"] for w in summary["bridge_warnings"]}
        self.assertIn("placeholder_handle", warn_codes)
        self.assertIn("adult_flag_on", warn_codes)
        self.assertIn("human_check_on", warn_codes)

        by_acc = {a["account_id"]: a for a in summary["accounts"]}
        self.assertEqual(by_acc["ig_17"]["joins"], 1)
        self.assertEqual(by_acc["ig_17"]["messages"], 1)
        self.assertEqual(by_acc["ig_18"]["joins"], 1)
        self.assertEqual(by_acc["ig_18"]["sales"], 1)

    def test_sync_never_uses_claudejarvisss_bot_token(self):
        with mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "SHOULD_NEVER_BE_USED"}, clear=False):
            os.environ.pop("TELEGRAM_FUNNEL_BOT_TOKEN", None)
            with mock.patch.object(TGF, "_env_key", side_effect=lambda k: "" if k == "TELEGRAM_FUNNEL_BOT_TOKEN" else "IGNORED"), \
                 mock.patch("urllib.request.urlopen") as mock_open:
                res = TGF.sync_telegram_updates(store_path=self.store, refresh_health=False)
                self.assertFalse(res["polled"])
                mock_open.assert_not_called()


class TestTelegramFunnelHTTPRoutes(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.store = Path(self.td.name) / "telegram_funnel.json"
        TGF._HEALTH_CACHE.clear()

    def tearDown(self):
        self.td.cleanup()
        TGF._HEALTH_CACHE.clear()

    def test_vincent_200_vs_elle_and_anon_403_and_webhook_secret(self):
        from dashboard import app as DAPP

        who = {"person": "Vincent"}

        class _TestHandler(DAPP.Handler):
            def _authed(self):
                return True

            def _ops_person(self):
                return who["person"]

            def log_message(self, format, *args):  # noqa: A002
                pass

        srv = ThreadingHTTPServer(("127.0.0.1", 0), _TestHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()

        def _req(method: str, path: str, body: dict | None = None, headers: dict | None = None):
            data = json.dumps(body).encode("utf-8") if body is not None else None
            hdrs = {"Content-Type": "application/json"}
            if headers:
                hdrs.update(headers)
            req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method, headers=hdrs)
            try:
                with urllib.request.urlopen(req, timeout=5) as resp:
                    return resp.status, json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                return exc.code, json.loads(exc.read().decode("utf-8") or "{}")

        try:
            _real_urlopen = urllib.request.urlopen

            def _selective_urlopen(req, *args, **kwargs):
                url = req.full_url if hasattr(req, "full_url") else str(req)
                if "127.0.0.1" in url or "localhost" in url:
                    return _real_urlopen(req, *args, **kwargs)
                return _FakeResponse(SAMPLE_TME_HTML_208.encode())

            with mock.patch.object(TGF, "DEFAULT_STORE_PATH", self.store), \
                 mock.patch("bridge_admin.get_config", side_effect=_mock_bridge_config), \
                 mock.patch("bridge_admin.stats", side_effect=_mock_bridge_stats), \
                 mock.patch("urllib.request.urlopen", side_effect=_selective_urlopen):
                # Vincent gets 200 on GET, sync, event
                who["person"] = "Vincent"
                c, d = _req("GET", "/api/birdseye/v2/telegram-funnel?days=7")
                self.assertEqual(c, 200)
                self.assertTrue(d["ok"])
                self.assertEqual(len(d["steps"]), 5)
                self.assertEqual([s["key"] for s in d["steps"]], ["bio_visits", "card_clicks", "tg_joins", "dm_messages", "ppv_sold"])
                self.assertEqual(len(d["chain_4step"]), 4)

                c, d = _req("POST", "/api/birdseye/v2/telegram-funnel/event", {"type": "join", "user_id": 999, "account_id": "ig_17"})
                self.assertEqual(c, 200)
                self.assertEqual(d["record"]["account_id"], "ig_17")

                c, d = _req("POST", "/api/birdseye/v2/telegram-funnel/sync", {"refresh_health": False})
                self.assertEqual(c, 200)
                self.assertTrue(d["ok"])

                # Elle gets 403 on all three
                who["person"] = "Elle"
                self.assertEqual(_req("GET", "/api/birdseye/v2/telegram-funnel")[0], 403)
                self.assertEqual(_req("POST", "/api/birdseye/v2/telegram-funnel/sync", {})[0], 403)
                self.assertEqual(_req("POST", "/api/birdseye/v2/telegram-funnel/event", {"type": "join"})[0], 403)

                # Anon gets 403
                who["person"] = None
                self.assertEqual(_req("GET", "/api/birdseye/v2/telegram-funnel")[0], 403)

                # Webhook: 403 when secret unset
                with mock.patch.object(TGF, "_env_key", return_value=""):
                    c, _ = _req("POST", "/api/telegram-funnel/webhook", {"update_id": 1})
                    self.assertEqual(c, 403)

                # Webhook: 403 on wrong secret, 200 on matching secret
                with mock.patch.object(TGF, "_env_key", side_effect=lambda k: "topsecret123" if k == "TELEGRAM_FUNNEL_WEBHOOK_SECRET" else ""):
                    c_bad, _ = _req(
                        "POST",
                        "/api/telegram-funnel/webhook",
                        {"update_id": 2},
                        headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
                    )
                    self.assertEqual(c_bad, 403)
                    c_ok, d_ok = _req(
                        "POST",
                        "/api/telegram-funnel/webhook",
                        {
                            "update_id": 3,
                            "message": {
                                "message_id": 10,
                                "date": int(time.time()),
                                "chat": {"id": 999, "type": "private"},
                                "from": {"id": 999, "username": "u999"},
                                "text": "hi",
                            },
                        },
                        headers={"X-Telegram-Bot-Api-Secret-Token": "topsecret123"},
                    )
                    self.assertEqual(c_ok, 200)
                    self.assertEqual(d_ok["account_id"], "ig_17")
        finally:
            srv.shutdown()
            srv.server_close()




class TestTelegramFunnelHoleAILiveReadOnly(unittest.TestCase):
    def test_readonly_holeai_sqlite_and_sale_feed_dedup(self):
        import sqlite3
        from datetime import datetime, timezone

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            db_p = td_p / "workspace.sqlite"
            sf_p = td_p / "sale_feed.jsonl"
            sm_p = td_p / "stacked_month.json"
            store_p = td_p / "telegram_funnel.json"

            now_dt = datetime.now(timezone.utc)
            now_ms = int(now_dt.timestamp() * 1000)
            now_iso = now_dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")
            creator_id = "st_user_3Ik7qAjmpcsggcaIL8XQMxXEorf"

            conn = sqlite3.connect(db_p)
            conn.execute("CREATE TABLE records (kind TEXT, id TEXT, creator_id TEXT, data TEXT, updated_at INTEGER)")
            # 2 Telegram DM conversations + 1 Stacked conversation
            conn.execute(
                "INSERT INTO records VALUES (?, ?, ?, ?, ?)",
                ("conversation", "conv_tg_1", creator_id, json.dumps({"platform": {"kind": "telegram", "linkedAt": now_ms, "fanUsername": "fan_a"}, "state": {"stage": "heated", "purchases": 1}}), now_ms),
            )
            conn.execute(
                "INSERT INTO records VALUES (?, ?, ?, ?, ?)",
                ("conversation", "conv_tg_2", creator_id, json.dumps({"platform": {"kind": "telegram", "linkedAt": now_ms, "fanUsername": "fan_b"}, "state": {"stage": "rapport", "purchases": 0}}), now_ms),
            )
            conn.execute(
                "INSERT INTO records VALUES (?, ?, ?, ?, ?)",
                ("conversation", "conv_st_1", creator_id, json.dumps({"platform": {"kind": "stacked"}, "state": {"stage": "rapport"}}), now_ms),
            )
            # 3 inbound fan msgs in TG convs + 1 AI reply (must be ignored) + 1 Stacked msg (must be ignored)
            for mid, cid, role in [
                ("m1", "conv_tg_1", "fan"),
                ("m2", "conv_tg_1", "fan"),
                ("m3", "conv_tg_2", "fan"),
                ("m4", "conv_tg_1", "ai"),
                ("m5", "conv_st_1", "fan"),
            ]:
                conn.execute(
                    "INSERT INTO records VALUES (?, ?, ?, ?, ?)",
                    ("message", mid, creator_id, json.dumps({"conversationId": cid, "role": role, "at": now_ms}), now_ms),
                )
            # 1 PPV in stacked_tx + matching purchase + matching tg_paid_link_sale (must dedup to 1 sale!) + 1 tip (ignored for PPV)
            conn.execute(
                "INSERT INTO records VALUES (?, ?, ?, ?, ?)",
                ("stacked_tx", "90001", creator_id, json.dumps({"transaction": {"type": "ppv_message", "occurredAt": now_iso, "netCreatorUnitAmount": 4500, "paidUnitAmount": 5181, "buyerUserId": "buyer_1"}}), now_ms),
            )
            conn.execute(
                "INSERT INTO records VALUES (?, ?, ?, ?, ?)",
                ("purchase", "p_90001", creator_id, json.dumps({"conversationId": "conv_tg_1", "transactionId": "stacked:90001", "price": 50, "at": now_ms, "simulated": False}), now_ms),
            )
            conn.execute(
                "INSERT INTO records VALUES (?, ?, ?, ?, ?)",
                ("tg_paid_link_sale", "90001", creator_id, json.dumps({"conversationId": "conv_tg_1", "cents": 5181, "at": now_ms}), now_ms),
            )
            conn.execute(
                "INSERT INTO records VALUES (?, ?, ?, ?, ?)",
                ("stacked_tx", "90002", creator_id, json.dumps({"transaction": {"type": "tip", "occurredAt": now_iso, "netCreatorUnitAmount": 9000, "paidUnitAmount": 10330, "buyerUserId": "buyer_1"}}), now_ms),
            )
            conn.commit()
            conn.close()

            # sale_feed has duplicate 90001 (must dedup!) + new TG PPV 90003 ($18 net)
            sf_p.write_text(
                json.dumps({"tx": "90001", "at": now_iso, "kind": "ppv", "type": "ppv_message", "net": 45.0, "account": "channel_telegram"}) + "\n" +
                json.dumps({"tx": "90003", "at": now_iso, "kind": "ppv", "type": "ppv_message", "net": 18.0, "account": "channel_telegram"}) + "\n",
                encoding="utf-8",
            )
            sm_p.write_text(json.dumps({"rolling_30d": {"net": 153.0, "by_type": {"ppv_message": 63.0}}, "months": {}}), encoding="utf-8")

            TGF._HOLEAI_MEMO.clear()
            with mock.patch.object(TGF, "_scarlett_creator_ids", return_value=[creator_id]):
                live = TGF.read_live_holeai_and_sales(
                    days=7, holeai_db=db_p, sale_feed_path=sf_p, stacked_month_path=sm_p, use_cache=False
                )
            self.assertTrue(live["sqlite_ok"])
            self.assertEqual(live["dm_fans"], 2)
            self.assertEqual(live["dm_inbound_messages"], 3)
            self.assertEqual(live["ppv_sales"], 2)
            self.assertEqual(live["ppv_buyers"], 2)
            self.assertEqual(live["ppv_usd"], 63.0)

            with mock.patch.object(TGF, "HOLEAI_DB_PATH", db_p),                  mock.patch.object(TGF, "SALE_FEED_PATH", sf_p),                  mock.patch.object(TGF, "STACKED_MONTH_PATH", sm_p),                  mock.patch.object(TGF, "_scarlett_creator_ids", return_value=[creator_id]),                  mock.patch("bridge_admin.get_config", side_effect=_mock_bridge_config),                  mock.patch("bridge_admin.stats", side_effect=_mock_bridge_stats),                  mock.patch("urllib.request.urlopen", return_value=_FakeResponse(SAMPLE_TME_HTML_208.encode())):
                summary = TGF.get_funnel_summary(days=7, refresh_health=True, store_path=store_p, include_live_sources=True)
            steps = {s["key"]: s for s in summary["steps"]}
            self.assertEqual(steps["dm_messages"]["count"], 2)
            self.assertEqual(steps["dm_messages"]["inbound_messages"], 3)
            self.assertEqual(steps["ppv_sold"]["count"], 2)
            self.assertEqual(steps["ppv_sold"]["buyers"], 2)
            self.assertEqual(steps["ppv_sold"]["revenue_usd"], 63.0)
            self.assertEqual(len(summary["chain_4step"]), 4)
            self.assertEqual([s["key"] for s in summary["chain_4step"]], ["bridge_clicks", "tg_joins", "tg_dms", "ppv_sold"])

            # Verify chain_view attaches telegram_funnel ONLY for Vincent, never Elle
            import chain_view as CV
            v_out = CV.build("Vincent", {"telegram_funnel": summary})
            e_out = CV.build("Elle", {"telegram_funnel": summary})
            self.assertIn("telegram_funnel", v_out)
            self.assertNotIn("telegram_funnel", e_out)
            self.assertEqual(v_out["stations"][-1]["key"], "chat")
            self.assertEqual(v_out["stations"][-1]["n"], "2")
            self.assertEqual(v_out["stations"][-1]["unit"], "TG DMs 7d")
            self.assertNotIn("chat", [s["key"] for s in e_out["stations"]])


if __name__ == "__main__":
    unittest.main()
