"""READFIX ap1130: a stored USR reading keeps its profile visits (0 of 209 stored readings had them on Nov 29 although 55 Test-read
rows carried them). Unknown stays None, never 0; old readings keep their ids. Temp stores only."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from test_usr_evidence import Base, URL, E, L  # noqa: E402
from core import imported_posts as IP  # noqa: E402


def rec(**reading):
    r = {"captured_at": "2026-11-07T13:08:47Z", "us_pct": 26.6, "reach": 6000, "views": 9790, "read_age_hours": 72, "geo_basis": "unknown"}
    r.update(reading)
    return {"profile_id": "p1", "reel_url": URL, "test_id": "camp_1", "reading": r}


class Visits(Base):
    def stored(self):
        e = next(iter(json.loads(L.STORE.read_text())["evidence"]["reels"].values()))
        return e["readings"]

    def test_visits_are_stored(self):
        E.ingest(rec(profile_visits=56), actor="t")
        self.assertEqual(self.stored()[0]["profile_visits"], 56)

    def test_unknown_visits_stay_none_never_zero(self):
        E.ingest(rec(), actor="t")
        self.assertIsNone(self.stored()[0]["profile_visits"])

    def test_negative_visits_refused(self):
        with self.assertRaises(ValueError):
            E.ingest(rec(profile_visits=-1), actor="t")

    def test_a_reading_without_visits_keeps_its_old_id(self):
        r = E._clean_reading(rec()["reading"])
        old = "USRR-" + E._digest({"key": E._key("p1", E.RLN.canonical_url(URL)),
                                   **{k: r[k] for k in ("captured_at", "us_pct", "reach", "views", "read_age_hours", "geo_basis")}})[:20]
        E.ingest(rec(), actor="t")
        self.assertEqual(self.stored()[0]["id"], old)

    def test_same_read_with_visits_later_corrects_the_one_without(self):
        E.ingest(rec(), actor="t")
        E.ingest(rec(profile_visits=56), actor="t")
        rs = self.stored()
        self.assertEqual([r["status"] for r in rs], ["corrected", "current"])
        self.assertEqual(rs[1]["profile_visits"], 56)

    def test_test_read_rows_pass_visits_on(self):
        camps = {"campaigns": [{"id": "camp_1", "profile_id": "p1", "ofm_stage": "account_qualification", "qualification_read": {
            "version": 1, "source": "Pixel reader run", "recorded_at": "2026-11-07T13:10:00Z",
            "rows": [{"reel_url": URL, "us_pct": 26.6, "views": 9790, "reach": 6000, "profile_visits": 56, "locked_at": "2026-11-07T13:08:47Z"}]}}]}
        state = L.ROOT / "state"
        saved = L.ROOT
        try:
            L.ROOT = self.tmp
            (self.tmp / "state").mkdir(exist_ok=True)
            (self.tmp / "state" / "campaigns.json").write_text(json.dumps(camps))
            E.backfill(actor="t")
        finally:
            L.ROOT = saved
        self.assertEqual(self.stored()[0]["profile_visits"], 56)
        self.assertTrue(state.exists())

    def test_imported_post_passes_reported_visits_on(self):
        row = {"id": "ip1", "profile_id": "p1", "instagram_url": URL, "handle": "x",
               "manual": {"usr_pct": {"value": 31.0, "at": "2026-11-10T00:00:00Z", "source": "hand"}, "profile_visits": {"value": 12}},
               "provider_metrics": {"values": {"reach": 900}}}
        self.assertEqual(IP.usr_reading(row)["reading"]["profile_visits"], 12)
        row["manual"].pop("profile_visits")
        self.assertIsNone(IP.usr_reading(row)["reading"]["profile_visits"])


if __name__ == "__main__":
    unittest.main()
