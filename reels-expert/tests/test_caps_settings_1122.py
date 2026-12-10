"""caps-1122: HUD Settings · caps (core/caps_settings.py). Vincent Nov 22: "add the cap to a backend settings in the huds so
we can adjust it instead of in decision". Runs on temp COPIES of the state files, never the live ones.
Run: .venv/bin/python tests/test_caps_settings_1122.py"""
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIVE = ROOT / "state"
TMP = Path(tempfile.mkdtemp(prefix="caps_settings_test_"))
os.environ["CAPS_SETTINGS_STATE_DIR"] = str(TMP)
sys.path[:0] = [str(ROOT / "core")]
import caps_settings as CS  # noqa: E402

FILES = sorted({c["file"] for c in CS.CAPS} | {"reel_labels.json", "carousel_labels.json"})
NOW = datetime(2026, 11, 22, 5, 0, tzinfo=timezone.utc)      # 12:00 ICT, day 2026-11-22


def fresh():
    for p in TMP.iterdir():
        p.unlink()
    for f in FILES:
        if (LIVE / f).exists():
            shutil.copy2(LIVE / f, TMP / f)
    # the spend ledgers are big: keep only today's numbers in the copies
    (TMP / "reel_labels.json").write_text(json.dumps({"spend": {"2026-11-22": 0.4}, "count": {"2026-11-22": 30}}), encoding="utf-8")
    (TMP / "carousel_labels.json").write_text(json.dumps({"spend": {"2026-11-22": 0.1}, "count": {"2026-11-22": 2}}), encoding="utf-8")


def raw(f):
    return json.loads((TMP / f).read_text(encoding="utf-8"))


def cap(view, key):
    return next(c for c in view["caps"] if c["key"] == key)


class T(unittest.TestCase):
    def setUp(self):
        fresh()

    def test_guard_live_dir_untouched(self):
        self.assertNotEqual(CS.STATE.resolve(), LIVE.resolve())

    def test_whitelist_shape_and_real_values(self):
        need = {"key", "label", "file", "path", "unit", "min", "max", "step", "words", "type"}
        keys = [c["key"] for c in CS.CAPS]
        self.assertEqual(len(keys), len(set(keys)))
        for c in CS.CAPS:
            self.assertTrue(need <= set(c), c["key"])
            self.assertLessEqual(c["min"], c["max"])
            self.assertFalse(c["file"].startswith("/") or ".." in c["file"])
        self.assertIn("label_spend_cap_usd_day", keys)
        view, code = CS.api_get("Vincent", now=NOW)
        self.assertEqual(code, 200)
        for c in view["caps"]:                       # every whitelisted cap is a plain number in its file today
            self.assertIsInstance(c["value"], (int, float), c["key"])
            self.assertNotIsInstance(c["value"], bool)
            self.assertTrue(c["min"] <= c["value"] <= c["max"], c["key"])
            self.assertNotIn("path", c)               # the panel never sees file paths it could echo back

    def test_label_cap_shows_spent_today(self):
        view, _ = CS.api_get("Vincent", now=NOW)
        c = cap(view, "label_spend_cap_usd_day")
        self.assertEqual(c["unit"], "USD/day")
        self.assertAlmostEqual(c["spent_today"], 0.5)        # Reel + carousel labels share the cap
        self.assertEqual(cap(view, "label_max_per_day")["spent_today"], 32)

    def test_only_vincent(self):
        for who in ("Elle", "Rosie", "", None, "vincent "):
            self.assertEqual(CS.api_get(who)[1], 403)
            self.assertEqual(CS.api_post(who, {"key": "label_spend_cap_usd_day", "value": 2})[1], 403)
        self.assertEqual(raw("trend_settings.json")["label_spend_cap_usd_day"], json.loads(
            (LIVE / "trend_settings.json").read_text(encoding="utf-8"))["label_spend_cap_usd_day"])

    def test_post_changes_only_that_key_and_logs(self):
        before = raw("trend_settings.json")
        data, code = CS.api_post("Vincent", {"key": "label_spend_cap_usd_day", "value": 2.5, "why": "more labels"}, now=NOW)
        self.assertEqual(code, 200, data)
        after = raw("trend_settings.json")
        self.assertEqual(after["label_spend_cap_usd_day"], 2.5)
        self.assertEqual({k: v for k, v in after.items() if k != "label_spend_cap_usd_day"},
                         {k: v for k, v in before.items() if k != "label_spend_cap_usd_day"})
        self.assertEqual(cap(data, "label_spend_cap_usd_day")["value"], 2.5)
        row = data["log"][0]
        self.assertEqual((row["by"], row["key"], row["old"], row["new"], row["why"]),
                         ("Vincent", "label_spend_cap_usd_day", before["label_spend_cap_usd_day"], 2.5, "more labels"))
        self.assertTrue(row["at"].startswith("2026-11-22T05:00"))
        lines = (TMP / "caps_settings_log.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1)

    def test_nested_path(self):
        data, code = CS.api_post("Vincent", {"key": "rv_upscale_daily_max", "value": 12}, now=NOW)
        self.assertEqual(code, 200, data)
        self.assertEqual(raw("rv_upscale.json")["config"]["daily_max"], 12)
        self.assertIn("rvs", raw("rv_upscale.json"))

    def test_rejects_bad_input(self):
        bad = [{"key": "nope", "value": 1}, {"key": "label_spend_cap_usd_day", "value": True},
               {"key": "label_spend_cap_usd_day", "value": "2"}, {"key": "label_spend_cap_usd_day", "value": -1},
               {"key": "label_spend_cap_usd_day", "value": 10 ** 6}, {"key": "label_spend_cap_usd_day", "value": float("nan")},
               {"key": "label_max_per_day", "value": 12.5}, {"key": "label_spend_cap_usd_day", "value": 1.13},
               {"key": "label_spend_cap_usd_day"}, None, [], {"key": "label_spend_cap_usd_day", "value": 2, "why": "x" * 501}]
        snap = {f: (TMP / f).read_bytes() for f in FILES if (TMP / f).exists()}
        for b in bad:
            self.assertEqual(CS.api_post("Vincent", b)[1], 400, b)
        self.assertEqual(snap, {f: (TMP / f).read_bytes() for f in snap})
        self.assertFalse((TMP / "caps_settings_log.jsonl").exists())

    def test_int_cap_accepts_integral_float(self):
        data, code = CS.api_post("Vincent", {"key": "label_max_per_day", "value": 200.0}, now=NOW)
        self.assertEqual(code, 200, data)
        self.assertIs(type(raw("trend_settings.json")["label_max_per_day"]), int)

    def test_same_value_is_no_write(self):
        cur = raw("adspower_poster.json")["daily_max"]
        m0 = (TMP / "adspower_poster.json").stat().st_mtime_ns
        data, code = CS.api_post("Vincent", {"key": "adspower_daily_max", "value": cur}, now=NOW)
        self.assertEqual(code, 200)
        self.assertFalse(data["changed"])
        self.assertEqual((TMP / "adspower_poster.json").stat().st_mtime_ns, m0)
        self.assertFalse((TMP / "caps_settings_log.jsonl").exists())

    def test_keeps_mode_and_trailing_newline(self):
        p = TMP / "market_bot.json"
        os.chmod(p, 0o640)
        had_nl = p.read_bytes().endswith(b"\n")
        data, code = CS.api_post("Vincent", {"key": "market_reread_per_day", "value": 3}, now=NOW)
        self.assertEqual(code, 200, data)
        self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o640)
        self.assertEqual(p.read_bytes().endswith(b"\n"), had_nl)
        self.assertNotIn(b"\r\n", p.read_bytes())
        self.assertEqual([x.name for x in TMP.iterdir() if x.name.endswith(".tmp")], [])

    def test_missing_or_broken_file_is_refused_not_created(self):
        (TMP / "market_bot.json").unlink()
        self.assertEqual(CS.api_post("Vincent", {"key": "market_reread_per_day", "value": 3})[1], 409)
        self.assertFalse((TMP / "market_bot.json").exists())
        (TMP / "adspower_poster.json").write_text("{broken", encoding="utf-8")
        self.assertEqual(CS.api_post("Vincent", {"key": "adspower_daily_max", "value": 3})[1], 409)
        view, code = CS.api_get("Vincent", now=NOW)
        self.assertEqual(code, 200)
        self.assertIsNone(cap(view, "adspower_daily_max")["value"])

    def test_log_newest_first_and_capped(self):
        for v in (2, 3, 4):
            CS.api_post("Vincent", {"key": "label_max_per_run", "value": v}, now=NOW)
        view, _ = CS.api_get("Vincent", now=NOW)
        self.assertEqual([r["new"] for r in view["log"][:3]], [4, 3, 2])
        self.assertLessEqual(len(view["log"]), CS.LOG_SHOW)

    def test_no_rule_table_write(self):
        CS.api_post("Vincent", {"key": "label_spend_cap_usd_day", "value": 2}, now=NOW)
        self.assertFalse((TMP / "rules_of_record.json").exists())


if __name__ == "__main__":
    try:
        unittest.main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
