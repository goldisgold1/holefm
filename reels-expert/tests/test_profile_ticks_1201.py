"""profread-1201 (Vincent Dec 1, approved): Elle's "Set up her profile" ticks follow the machine's daily profile read.
Rules proven here (each fails on a stub that breaks it; every store is a temp file, never live state):
 P1 bio: a light match (emoji and whitespace ignored) ticks it, by "machine", at the read time; the bio plus the CTA line also matches
 P2 the link: ticks the Bio CTA only when the bio link is the account's own link page and the CTA line is in the bio;
    a missing or other link is a miss; link pages unknown or the CTA line not in the bio = the read cannot tell (hold)
 P3 highlight and pinned counts tick only when Vincent wrote the count first ("3: ..."); a count the read cannot see = hold
 P4 a read newer than a tick that no longer matches removes it (machine or Elle); a tick given after the read waits for the next read
 P5 a tick whose text Vincent changed stays "changed" until the new text is seen; then the machine ticks the new text
 P6 Elle's own tick is kept and keeps her name when the read agrees; a tick never moves its date (the profile window does not restart)
 P7 nothing written = nothing ticked (no file written); avatar, grid and Stories stay Elle's word; Facebook and other models untouched
 P8 a read with an error, an empty read, a read older than 72 h or no read decides nothing
 P9 own_profile.run hands the newest read per account to the tick sync; a test run (FETCH_HOOK) never reaches the live sync;
    a failing sync never fails the snapshot run
Run: .venv/bin/python -m unittest tests.test_profile_ticks_1201
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = Path(tempfile.mkdtemp(prefix="pt1201-"))
os.environ["OWN_PROFILE_STATE_DIR"] = str(TMP / "own")
sys.path.insert(0, os.path.join(HERE, "..", "core"))
import own_profile as OP  # noqa: E402
import profile_setup as PS  # noqa: E402

LIVE_STORE = PS.STORE
NOW = datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc)
R1 = "2026-12-01T03:21:59Z"           # the daily read
R2 = "2026-12-02T03:20:00Z"           # the next day's read
LATER = datetime(2026, 12, 2, 4, 0, tzinfo=timezone.utc)
ACCTS = [{"profile_id": "ig_a", "handle": "scarlett.a", "platform": "instagram", "model": "M1"},
         {"profile_id": "ig_b", "handle": "scarlett.b", "platform": "instagram", "model": "M1"},
         {"profile_id": "fb_1", "handle": "Scarlett FB", "platform": "facebook", "model": "M1"},
         {"profile_id": "ig_v", "handle": "vivian.a", "platform": "instagram", "model": "M2"}]
PAGES = {"ig_a": [{"page_id": "p1", "enabled": True, "addresses": ["scarlettroses.com/a"], "live": True}],
         "ig_b": [{"page_id": "p2", "enabled": True, "addresses": ["scarlettroses.com/b"], "live": True}]}


def models(**persona):
    return {"models": {"M1": {"name": "Scarlett", "status": "live", "workshop": {"persona": dict(persona)}},
                       "M2": {"name": "Vivian", "status": "draft", "workshop": {"persona": dict(persona)}}}}


def snap(at=R1, bio="", link="", hl_count=None, hl_n=0, pinned=0, grid=6, **kw):
    g = [{"code": f"G{i}", "pinned": i < pinned} for i in range(grid)]
    return {"day": at[:10], "at": at, "bio": bio, "link": link, "full_name": "Scarlett", "grid": g,
            "pinned": [x["code"] for x in g if x["pinned"]], "highlights": [{"title": f"H{i}"} for i in range(hl_n)],
            "highlights_count": hl_count, "has_story": False, **kw}


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="pt1201s-", dir=TMP))
        PS.STORE = str(self.dir / "profile_setup.json")

    def tearDown(self):
        PS.STORE = LIVE_STORE

    def sync(self, m, reads, pages=PAGES, now=NOW):
        return PS.sync(m, ACCTS, reads, pages, now)

    def cell(self, key, acc="ig_a", mid="M1"):
        return ((PS._load().get(mid) or {}).get(key) or {}).get(acc)


class Isolation(Base):
    def test_store_is_temp(self):
        self.assertTrue(str(PS.STORE).startswith(str(TMP)))
        self.assertTrue(str(OP.STATE).startswith(str(TMP)))


class Bio(Base):
    M = models(bio="FIU | Florida Hi cutie", bio_cta="my page below")

    def test_light_match_ticks_by_machine(self):
        self.sync(self.M, {"ig_a": snap(bio="FIU | Florida\nHi  cutie😘💕")})
        c = self.cell("bio")
        self.assertEqual((c or {}).get("by"), "machine", c)
        self.assertEqual(c.get("at"), R1)
        self.assertEqual(c.get("sha"), PS._sha("FIU | Florida Hi cutie"))
        v = PS.view("M1", self.M, ACCTS)
        row = next(r for r in v["rows"] if r["key"] == "bio")
        self.assertEqual(row["cells"]["ig_a"]["state"], "done")
        self.assertEqual(row["cells"]["ig_a"]["by"], "machine")
        self.assertEqual(row["cells"]["ig_b"]["state"], "todo")    # no read for ig_b

    def test_bio_plus_cta_line_matches(self):
        self.sync(self.M, {"ig_a": snap(bio="FIU | Florida\nHi cutie😘\nmy page below 👇")})
        self.assertEqual((self.cell("bio") or {}).get("by"), "machine")

    def test_other_text_is_no_tick(self):
        self.sync(self.M, {"ig_a": snap(bio="Hi cutie😘")})
        self.assertIsNone(self.cell("bio"))
        self.assertFalse(os.path.exists(PS.STORE), "nothing changed: no file written")

    def test_case_still_counts(self):   # only emoji and whitespace are ignored
        self.sync(self.M, {"ig_a": snap(bio="fiu | florida hi cutie")})
        self.assertIsNone(self.cell("bio"))


class Link(Base):
    M = models(bio="Hi cutie", bio_cta="my page below")
    BIO = "Hi cutie\nmy page below 👇"

    def test_own_page_and_cta_line_ticks(self):
        self.sync(self.M, {"ig_a": snap(bio=self.BIO, link="https://www.ScarlettRoses.com/a/?utm=ig")})
        self.assertEqual((self.cell("bio_cta") or {}).get("by"), "machine")

    def test_no_link_or_other_page_is_a_miss(self):
        PS.act("Elle", {"model": "M1", "key": "bio_cta", "account": "ig_a", "on": True}, self.M, ACCTS, "2026-11-30T10:00:00Z")
        PS.act("Elle", {"model": "M1", "key": "bio_cta", "account": "ig_b", "on": True}, self.M, ACCTS, "2026-11-30T10:00:00Z")
        self.sync(self.M, {"ig_a": snap(bio=self.BIO, link=""), "ig_b": snap(bio=self.BIO, link="https://scarlettroses.com/a")})
        self.assertIsNone(self.cell("bio_cta", "ig_a"), "no bio link: not live")
        self.assertIsNone(self.cell("bio_cta", "ig_b"), "another account's page: not its own link")

    def test_pages_unknown_holds(self):
        self.sync(self.M, {"ig_a": snap(bio=self.BIO, link="https://scarlettroses.com/a")}, pages={})
        self.assertIsNone(self.cell("bio_cta"))
        PS.act("Elle", {"model": "M1", "key": "bio_cta", "account": "ig_a", "on": True}, self.M, ACCTS, "2026-11-30T10:00:00Z")
        self.sync(self.M, {"ig_a": snap(bio="", link="")}, pages={})
        self.assertEqual((self.cell("bio_cta") or {}).get("by"), "Elle", "bridge pages unreadable: the read cannot judge the link")

    def test_cta_line_not_in_bio_holds(self):   # the line may be the link's title, which the read does not see
        self.sync(self.M, {"ig_a": snap(bio="Hi cutie", link="https://scarlettroses.com/a")})
        self.assertIsNone(self.cell("bio_cta"))
        PS.act("Elle", {"model": "M1", "key": "bio_cta", "account": "ig_a", "on": True}, self.M, ACCTS, "2026-11-30T10:00:00Z")
        self.sync(self.M, {"ig_a": snap(bio="Hi cutie", link="https://scarlettroses.com/a")})
        self.assertEqual((self.cell("bio_cta") or {}).get("by"), "Elle")


class Counts(Base):
    def test_highlight_count_written_first(self):
        m = models(highlights="3: Me, Gym, Travel")
        self.sync(m, {"ig_a": snap(hl_count=3, hl_n=3), "ig_b": snap(hl_count=2, hl_n=2)})
        self.assertEqual((self.cell("highlights", "ig_a") or {}).get("by"), "machine")
        self.assertIsNone(self.cell("highlights", "ig_b"))

    def test_no_count_written_holds(self):
        m = models(highlights="Me, Gym, Travel")
        self.sync(m, {"ig_a": snap(hl_count=3, hl_n=3)})
        self.assertIsNone(self.cell("highlights"))

    def test_count_unseen_holds(self):
        m = models(highlights="2 highlights: Me, Gym")
        PS.act("Elle", {"model": "M1", "key": "highlights", "account": "ig_a", "on": True}, m, ACCTS, "2026-11-30T10:00:00Z")
        self.sync(m, {"ig_a": snap(hl_count=None, hl_n=0)})
        self.assertEqual((self.cell("highlights") or {}).get("by"), "Elle")

    def test_pinned_count(self):
        m = models(pinned="2 pinned: beach set, gym set")
        self.sync(m, {"ig_a": snap(pinned=2), "ig_b": snap(pinned=1)})
        self.assertEqual((self.cell("pinned", "ig_a") or {}).get("by"), "machine")
        self.assertIsNone(self.cell("pinned", "ig_b"))

    def test_pinned_on_empty_grid_holds(self):
        m = models(pinned="0")
        self.sync(m, {"ig_a": snap(pinned=0, grid=0)})
        self.assertIsNone(self.cell("pinned"))


class Untick(Base):
    M = models(bio="Hi cutie")

    def test_newer_read_that_differs_removes_machine_tick(self):
        self.sync(self.M, {"ig_a": snap(at=R1, bio="Hi cutie")})
        self.assertIsNotNone(self.cell("bio"))
        r = self.sync(self.M, {"ig_a": snap(at=R2, bio="Bye")}, now=LATER)
        self.assertIsNone(self.cell("bio"))
        self.assertEqual(len(r["unticked"]), 1, r)

    def test_hand_tick_after_the_read_waits_for_the_next_read(self):
        PS.act("Elle", {"model": "M1", "key": "bio", "account": "ig_a", "on": True}, self.M, ACCTS, "2026-12-01T10:00:00Z")
        self.sync(self.M, {"ig_a": snap(at=R1, bio="Old bio")})
        self.assertEqual((self.cell("bio") or {}).get("by"), "Elle", "the read is older than her tick")
        self.sync(self.M, {"ig_a": snap(at=R2, bio="Old bio")}, now=LATER)
        self.assertIsNone(self.cell("bio"), "the next read still shows other text")


class Keep(Base):
    def test_elle_tick_kept_with_her_name_and_date(self):
        m = models(bio="Hi cutie")
        PS.act("Elle", {"model": "M1", "key": "bio", "account": "ig_a", "on": True}, m, ACCTS, "2026-11-30T10:00:00Z")
        self.sync(m, {"ig_a": snap(at=R2, bio="Hi cutie 😘")}, now=LATER)
        c = self.cell("bio")
        self.assertEqual((c.get("by"), c.get("at")), ("Elle", "2026-11-30T10:00:00Z"))

    def test_same_read_twice_writes_nothing_and_date_never_moves(self):
        m = models(bio="Hi cutie")
        self.sync(m, {"ig_a": snap(at=R1, bio="Hi cutie")})
        before = Path(PS.STORE).read_bytes()
        r = self.sync(m, {"ig_a": snap(at=R1, bio="Hi cutie")})
        self.assertEqual(Path(PS.STORE).read_bytes(), before)
        self.assertFalse(r["written"])
        self.sync(m, {"ig_a": snap(at=R2, bio="Hi cutie")}, now=LATER)
        self.assertEqual(self.cell("bio")["at"], R1, "a later matching read must not restart the profile window")

    def test_changed_text_waits_for_the_new_text(self):
        old, new = models(bio="Old bio"), models(bio="New bio")
        PS.act("Elle", {"model": "M1", "key": "bio", "account": "ig_a", "on": True}, old, ACCTS, "2026-11-30T10:00:00Z")
        self.sync(new, {"ig_a": snap(at=R1, bio="Old bio")})
        row = next(r for r in PS.view("M1", new, ACCTS)["rows"] if r["key"] == "bio")
        self.assertEqual(row["cells"]["ig_a"]["state"], "changed", "Elle's cue to put the new text up stays")
        self.sync(new, {"ig_a": snap(at=R2, bio="New bio")}, now=LATER)
        row = next(r for r in PS.view("M1", new, ACCTS)["rows"] if r["key"] == "bio")
        self.assertEqual((row["cells"]["ig_a"]["state"], row["cells"]["ig_a"]["by"]), ("done", "machine"))


class NotWritten(Base):
    def test_nothing_written_nothing_ticked(self):
        r = self.sync(models(), {"ig_a": snap(bio="Hi", link="https://scarlettroses.com/a", hl_count=2, pinned=1)})
        self.assertFalse(os.path.exists(PS.STORE))
        self.assertEqual(r["ticked"], [])
        self.assertEqual(r["not_written"], 8, r)    # 4 checkable items x 2 Instagram accounts of M1 (M2 is a draft)

    def test_items_the_read_cannot_see_stay_elles(self):
        m = models(avatar="red hair selfie", grid="9 posts", stories="gym daily")
        self.sync(m, {"ig_a": snap()})
        self.assertFalse(os.path.exists(PS.STORE))

    def test_facebook_and_other_models_untouched(self):
        m = models(bio="Hi cutie")
        self.sync(m, {"fb_1": snap(bio="Hi cutie"), "ig_v": snap(bio="Hi cutie")})
        self.assertFalse(os.path.exists(PS.STORE))


class BadReads(Base):
    M = models(bio="Hi cutie")

    def test_unusable_reads_decide_nothing(self):
        self.sync(self.M, {"ig_a": snap(at=R1, bio="Hi cutie")})
        for bad in (snap(at=R2, error="profile not found"), snap(at=R2, bio="", link="", grid=0, full_name=""),
                    snap(at="2026-11-27T03:00:00Z", bio="Bye"), None):
            self.sync(self.M, {"ig_a": bad}, now=LATER)
            self.assertEqual((self.cell("bio") or {}).get("by"), "machine", bad)
        self.sync(self.M, {}, now=LATER)
        self.assertIsNotNone(self.cell("bio"))

    def test_old_read_never_ticks(self):
        self.sync(self.M, {"ig_a": snap(at="2026-11-27T03:00:00Z", bio="Hi cutie")})
        self.assertIsNone(self.cell("bio"))


def page(h):
    return {"objs": [{"user": {"username": h, "biography": "Hi cutie", "external_url": "https://scarlettroses.com/a",
                               "full_name": "Scarlett"}}], "html": "<html>ok</html>"}


class Hook(unittest.TestCase):
    def setUp(self):
        self.saved = (OP.FETCH_HOOK, OP.DOWNLOAD_HOOK, OP.accounts_live, OP.TICK_HOOK, PS.sync_from_reads)
        OP.FETCH_HOOK = page
        OP.DOWNLOAD_HOOK = lambda url, dest: 0
        OP.accounts_live = lambda: [{"profile_id": "ig_a", "handle": "scarlett.a", "model": "M1"}]

    def tearDown(self):
        OP.FETCH_HOOK, OP.DOWNLOAD_HOOK, OP.accounts_live, OP.TICK_HOOK, PS.sync_from_reads = self.saved

    def test_run_hands_newest_read_to_the_sync(self):
        got = []
        OP.TICK_HOOK = lambda reads, now, log: (got.append(reads), {"ticked": 1})[1]
        out = OP.run(now=NOW, log=lambda *a: None)
        self.assertEqual(out.get("ticks"), {"ticked": 1})
        self.assertEqual(sorted(got[0]), ["ig_a"])
        self.assertEqual(got[0]["ig_a"]["bio"], "Hi cutie")
        self.assertEqual(got[0]["ig_a"]["at"], "2026-12-01T04:00:00Z")

    def test_test_run_never_reaches_the_live_sync(self):
        OP.TICK_HOOK = None

        def boom(*a, **k):
            raise AssertionError("live tick sync called from a test run")
        PS.sync_from_reads = boom
        out = OP.run(now=NOW + timedelta(days=1), log=lambda *a: None)
        self.assertIn("ticks", out)
        self.assertIsNone(out["ticks"])

    def test_failing_sync_never_fails_the_snapshot(self):
        def bad(reads, now, log):
            raise RuntimeError("tick store locked")
        OP.TICK_HOOK = bad
        out = OP.run(now=NOW + timedelta(days=2), log=lambda *a: None)
        self.assertEqual(len(out["read"]), 1)
        self.assertIn("RuntimeError", out["ticks"]["error"])


if __name__ == "__main__":
    unittest.main()
