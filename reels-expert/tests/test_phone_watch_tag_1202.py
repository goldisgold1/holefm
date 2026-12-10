"""carousel2-1202 C-LH17: the phone offline 12 h+ shows on Vincent's HUD blockers.

Why: "The phone was offline 78 h before anyone acted" (finish list); Vincent Dec 1: "clearly it havent been checking account status and
shit sicne the phone is offline". phone_watch (every 15 min) adds ONE tag per offline spell to state/blocking_tags.json once the phone
has been offline 12 h; core/hud_focus shows tags as Vincent's blockers; seen again = the watch removes its own tags only.
 T1 under 12 h, unknown presence, or online: no tag
 T2 12 h+: one tag (owner Vincent, since = last seen day); a second run adds nothing
 T3 seen again: the watch's tags go, a person's tag (apify) stays
 T4 a dry run writes nothing; an unreadable tag file is never overwritten
 T5 hud_focus.build shows it on Vincent's blockers, never on Elle's
Pure: temp files only.   Run: sudo -u admin python3 -m unittest tests.test_phone_watch_tag_1202"""
import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import phone_watch as PW  # noqa: E402

UTC = timezone.utc
NOW = datetime(2026, 12, 2, 0, 30, tzinfo=UTC)
APIFY = {"apify": {"title": "Apify token", "owner": "Vincent", "since": "2026-11-16", "clear_env": "APIFY_TOKEN"}}


def st(away_min, offline=True, seen="2026-11-28T13:31:32Z"):
    return {"known": True, "seen_at": seen, "away_min": away_min, "offline": offline, "due": [], "task": False}


class Tag(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="pwtag-"))
        self.p = self.dir / "blocking_tags.json"
        self.p.write_text(json.dumps(APIFY))

    def tags(self):
        return json.loads(self.p.read_text())

    def test_no_tag_under_12h_unknown_or_online(self):
        for s in (st(11 * 60), {"known": False, "offline": None, "away_min": None}, st(5, offline=False)):
            self.assertEqual(PW.tag_for(s, NOW), (None, None), s)
            PW.sync_tag(s, NOW, self.p)
        self.assertEqual(self.tags(), APIFY)

    def test_one_tag_after_12h_and_only_once(self):
        self.assertEqual(PW.sync_tag(st(4985), NOW, self.p), "added")
        self.assertIsNone(PW.sync_tag(st(5000), NOW, self.p))
        t = {k: v for k, v in self.tags().items() if k.startswith(PW.TAG_PREFIX)}
        self.assertEqual(len(t), 1)
        v = next(iter(t.values()))
        self.assertEqual((v["owner"], v["since"], v["title"]), ("Vincent", "2026-11-28", "Phone offline"))
        self.assertIn("83 h", v["blocks"])

    def test_seen_again_removes_only_the_watch_tags(self):
        PW.sync_tag(st(4985), NOW, self.p)
        self.assertEqual(PW.sync_tag(st(3, offline=False, seen="2026-12-02T00:27:00Z"), NOW, self.p), "removed")
        self.assertEqual(self.tags(), APIFY)

    def test_dry_run_writes_nothing_and_unreadable_file_is_kept(self):
        with mock.patch.object(PW, "TAGS", self.p), mock.patch.object(PW, "OUT", self.dir / "phone_watch.json"):
            out = PW.run(now=NOW, prev={}, dry=True, st=st(4985))
        self.assertIsNone(out["tag"])
        self.assertEqual(self.tags(), APIFY)
        self.p.write_text("{broken")
        self.assertIsNone(PW.sync_tag(st(4985), NOW, self.p))
        self.assertEqual(self.p.read_text(), "{broken")

    def test_live_run_writes_the_tag_and_hud_shows_it_to_vincent_only(self):
        with mock.patch.object(PW, "TAGS", self.p), mock.patch.object(PW, "OUT", self.dir / "phone_watch.json"):
            out = PW.run(now=NOW, prev={}, st=st(4985), card_fn=lambda *a: "c1", close_fn=lambda *a: None)
        self.assertEqual(out["tag"], "added")
        import hud_focus as HF
        saved = (HF.TAGS_HOOK, HF.ENV_HOOK, HF.MITS_HOOK, HF.WEEKS_HOOK, HF.STORE)
        try:
            HF.TAGS_HOOK = lambda: json.loads(self.p.read_text())
            HF.ENV_HOOK = lambda: set()
            HF.MITS_HOOK = lambda: {}
            HF.WEEKS_HOOK = lambda: {}
            HF.STORE = self.dir / "hud_focus.json"
            v = HF.build("Vincent", date(2026, 12, 2))
            e = HF.build("Elle", date(2026, 12, 2))
        finally:
            HF.TAGS_HOOK, HF.ENV_HOOK, HF.MITS_HOOK, HF.WEEKS_HOOK, HF.STORE = saved
        self.assertIn("Phone offline", [b["title"] for b in v["blocking"]], v["blocking"])
        self.assertNotIn("Phone offline", [b["title"] for b in e["blocking"]])


if __name__ == "__main__":
    unittest.main()
