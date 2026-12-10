"""adsp-1123 (Vincent Nov 23: "Does the coo hud have stuff like if the pixel is online, adspower is working"): the COO HUD
Publishing line shows AdsPower running / down next to the phone, read from systemctl adspower.service (same check as the
System Tracker). Pure: the systemctl call is injected."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import coo_hud as CH  # noqa: E402


def fake_run(state, since="Sun 2026-11-22 08:00:00 CET"):
    return lambda: f"ActiveState={state}\nActiveEnterTimestamp={since}\n"


class AdsPower(unittest.TestCase):
    def test_reader_up(self):
        r = CH._r_adspower(run=fake_run("active"))
        self.assertEqual(r, {"up": True, "state": "active", "since": "Sun 2026-11-22 08:00:00 CET"})

    def test_reader_down(self):
        r = CH._r_adspower(run=fake_run("failed"))
        self.assertFalse(r["up"])
        self.assertEqual(r["state"], "failed")

    def test_reader_unreadable_is_unknown(self):
        r = CH._r_adspower(run=lambda: "")
        self.assertIsNone(r["up"])

    def test_reader_is_registered(self):
        self.assertIs(CH.READERS.get("adspower"), CH._r_adspower)

    def test_publishing_carries_it(self):
        p = CH._publishing({"publish": [], "pixel_posts": [], "adspower": {"up": False, "state": "failed", "since": "x"}})
        self.assertEqual(p["adspower"], {"up": False, "state": "failed", "since": "x"})

    def test_publishing_missing_reader_is_unknown(self):
        p = CH._publishing({"publish": [], "pixel_posts": [], "adspower": None})
        self.assertEqual(p["adspower"], {"up": None})


if __name__ == "__main__":
    unittest.main()
