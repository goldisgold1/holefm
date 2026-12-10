"""Task 15 + Vincent's Nov 22 decisions (positioning cards plan): Stories follow her positioning and her USR looks.

Pending rules R-STORY-ROLE + R-STORY-SOURCING, applied from Mon 2026-11-22T23:00Z (story_inspo.RULE_FROM):
- Story types: scenery_daily (a place / scene / daily-life moment WITHOUT her: the original reposted as is, no image job, straight
  through the media tool BOTH, R-MEDIA-BOTH), selfie (her, no CTA), cta_selfie (her, link sticker). 3 a day = 1 of each.
  story_images.PURPOSES = ("cta_selfie", "selfie", "scenery_daily"); old masters map cta -> cta_selfie, regular/highlight -> selfie.
- Only items Elle (or Vincent) SENT are made (sent = {by, at, purpose, model}); the handle's persona match is a badge
  (matches / differs / no card yet), never hiding; natgeo is manually paused.
- custom_pic looks come from her USR look store only (state/look_library.json).
Pure: temp stores and stubs only; no live store is read or written (the playbook checks read the live playbooks).
    sudo -u admin python3 tests/test_story_role_1122.py"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "core"), str(ROOT)]

import story_inspo as SI  # noqa: E402
import story_image_feed as SF  # noqa: E402
import story_images as STI  # noqa: E402
import repost_pipeline as RPL  # noqa: E402

UTC = timezone.utc
BEFORE = datetime(2026, 11, 22, 22, 59, tzinfo=UTC)
AFTER = datetime(2026, 11, 23, 0, 0, tzinfo=UTC)
PB = ROOT / "state" / "playbooks"
BOOK = {"schema": "positioning-codebook.v1", "dims": {
    "persona": {"values": {"everyday": {"label": "Everyday", "definition": "d", "must_see": "m", "never": "n"},
                           "glamour": {"label": "Glamour"}, "unclear": {"label": "Unclear"}}},
    "face": {"values": {"soft": {}, "defined": {}, "cant_tell": {}}},
    "build": {"values": {"slim": {}, "cant_tell": {}}},
    "chest": {"values": {"cant_tell": {}}}, "hair_colour": {"values": {"cant_tell": {}}},
    "hair_length": {"values": {"cant_tell": {}}}}}


def card(p, counted=True, face="soft"):
    return {"v": 2, "persona": {"value": p}, "face_body": {"face": {"value": face}, "build": {"value": "slim"}},
            "checks": {"counted": counted}}


class TempStore(unittest.TestCase):
    """story_inspo's store in a temp dir."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self._old = (SI.STORE, SI.LOCK)
        SI.STORE, SI.LOCK = t / "story_inspo.json", t / ".lock"
        d = SI._empty()
        d["handles"] = {"amy": {"handle": "amy", "active": True}, "bea": {"handle": "bea", "active": True},
                        "cid": {"handle": "cid", "active": True},
                        "natgeo": {"handle": "natgeo", "active": True}}
        for iid, h, mt in (("amy:1", "amy", "image"), ("amy:2", "amy", "image"), ("bea:1", "bea", "image"),
                           ("cid:1", "cid", "image"), ("natgeo:1", "natgeo", "image"), ("amy:3", "amy", "video")):
            d["items"][iid] = {"id": iid, "handle": h, "pk": iid.split(":")[1], "media_type": mt, "file": f"{h}/{iid[-1]}.jpg",
                               "taken_at": "2026-11-20T00:00:00+00:00", "labels": {}}
        d["items"]["bea:1"]["labels"] = {"persona_fit": {"persona": "glamour", "fit": "no", "by": "story_maker", "at": "x"}}
        SI._write(d)

    def tearDown(self):
        SI.STORE, SI.LOCK = self._old
        self.tmp.cleanup()


class Labels(unittest.TestCase):
    def test_label_takes_persona_fit_from_the_codebook_only(self):
        self.assertIn("persona_fit", SI.LABEL_FIELDS)
        self.assertEqual(SI.clean_persona_fit({"persona": "Everyday", "fit": "yes"}, BOOK)["persona"], "everyday")
        with self.assertRaises(ValueError):
            SI.clean_persona_fit({"persona": "baddie", "fit": "yes"}, BOOK)
        with self.assertRaises(ValueError):
            SI.clean_persona_fit({"persona": "everyday", "fit": "maybe"}, BOOK)

    def test_fits(self):
        self.assertTrue(SI.fits({"labels": {"persona_fit": {"persona": "everyday", "fit": "yes"}}}, "everyday"))
        self.assertFalse(SI.fits({"labels": {"persona_fit": {"persona": "glamour", "fit": "yes"}}}, "everyday"))
        self.assertFalse(SI.fits({"labels": {}}, "everyday"))


class Badge(unittest.TestCase):
    def test_handle_badge_matches_differs_or_no_card(self):
        m = {"persona": "everyday", "face": "soft", "build": "slim"}
        self.assertEqual(SI.handle_source_check("amy", card("everyday"), m)["badge"], "matches")
        r = SI.handle_source_check("amy", card("glamour"), m)
        self.assertEqual(r["badge"], "differs"); self.assertIn("persona differs", r["reason"])
        r = SI.handle_source_check("amy", None, m)
        self.assertEqual(r["badge"], "no_card"); self.assertIn("no positioning card", r["reason"])
        self.assertIn("not read yet", SI.handle_source_check("amy", card("unclear", counted=False), m)["reason"])
        r = SI.handle_source_check("amy", card("everyday", face="defined"), m)
        self.assertEqual(r["badge"], "matches"); self.assertIn("face", r["note"])
        self.assertIn("persona", SI.handle_source_check("amy", card("everyday"), {})["reason"])   # her persona not picked yet


class Queue(TempStore):
    def test_badge_never_hides_differing_or_unread_handles_but_sorts_them_last(self):
        cards = {"amy": card("everyday"), "bea": card("glamour")}           # cid: no card yet
        q = SI.queue_view("M1", cards=cards, model_codes={"persona": "everyday"}, now=AFTER)
        ids = [i["id"] for i in q["items"]]
        self.assertIn("bea:1", ids); self.assertIn("cid:1", ids)            # never hidden
        badges = [i["match"]["badge"] for i in q["items"]]
        self.assertEqual(badges, sorted(badges, key=["matches", "differs", "no_card"].index))
        self.assertEqual(q["items"][0]["match"]["badge"], "matches")

    def test_natgeo_manual_pause_hides_it_and_stops_scrapes(self):
        SI.deactivate("natgeo", by="PC Claude", reason="test handle from v192, not a creator")
        d = SI._read()
        self.assertTrue(d["handles"]["natgeo"]["paused"]["manual"]); self.assertFalse(SI.scrapable(d["handles"]["natgeo"]))
        self.assertTrue(SI.scrapable(d["handles"]["amy"]))
        self.assertNotIn("natgeo:1", [i["id"] for i in SI.queue_view("M1", cards={}, model_codes={}, now=AFTER)["items"]])
        with self.assertRaises(LookupError):
            SI.request_scrape("natgeo", by="story_maker")
        self.assertIn("natgeo:1", SI._read()["items"])                       # nothing deleted

    def test_send_records_who_when_type_model_and_leaves_the_queue(self):
        r = SI.send("amy:1", "cta_selfie", by="Elle", model="M1", now=AFTER)
        self.assertEqual(r["sent"], {"by": "Elle", "at": AFTER.isoformat(timespec="seconds"), "purpose": "cta_selfie", "model": "M1"})
        self.assertNotIn("amy:1", [i["id"] for i in SI.queue_view("M1", cards={}, model_codes={}, now=AFTER)["items"]])

    def test_send_only_by_vincent_or_elle_and_only_the_three_types(self):
        with self.assertRaises(PermissionError):
            SI.send("amy:1", "selfie", by="story_maker", model="M1")
        for bad in ("cta", "regular", "highlight", "daily", "scenery", ""):
            with self.assertRaises(ValueError):
                SI.send("amy:1", bad, by="Elle", model="M1")
        with self.assertRaises(ValueError):                                  # a video is not reposted as scenery yet
            SI.send("amy:3", "scenery_daily", by="Elle", model="M1")
        with self.assertRaises(ValueError):                                  # the Story Maker labelled it "does not fit"
            SI.send("bea:1", "selfie", by="Elle", model="M1")
        SI.deactivate("natgeo", by="PC Claude", reason="test")
        with self.assertRaises(ValueError):
            SI.send("natgeo:1", "scenery_daily", by="Vincent", model="M1")

    def test_skip_removes_and_is_reversible_for_7_days(self):
        SI.skip("amy:2", by="Elle", reason="blurry", now=AFTER)
        self.assertNotIn("amy:2", [i["id"] for i in SI.queue_view("M1", cards={}, model_codes={}, now=AFTER)["items"]])
        with self.assertRaises(ValueError):
            SI.unskip("amy:2", by="Elle", now=AFTER + timedelta(days=8))
        SI.unskip("amy:2", by="Elle", now=AFTER + timedelta(days=6))
        self.assertIn("amy:2", [i["id"] for i in SI.queue_view("M1", cards={}, model_codes={}, now=AFTER)["items"]])
        with self.assertRaises(PermissionError):
            SI.skip("amy:2", by="rosie", reason="x")

    def test_api_owner_only(self):
        self.assertEqual(SI.api("POST", "rosie", {"action": "send", "item_id": "amy:1", "purpose": "selfie", "model": "M1"})[0], 403)
        self.assertEqual(SI.api("GET", None, {"model": "M1"})[0], 403)
        st, out = SI.api("POST", "Elle", {"action": "send", "item_id": "amy:1", "purpose": "selfie", "model": "M1"})
        self.assertEqual(st, 200); self.assertEqual(out["sent"]["purpose"], "selfie")
        self.assertEqual(SI.api("POST", "Elle", {"action": "send", "item_id": "amy:2", "purpose": "regular", "model": "M1"})[0], 400)

    def test_counter_per_type_this_week_vs_7(self):
        SI.send("amy:1", "cta_selfie", by="Elle", model="M1", now=AFTER)
        SI.send("cid:1", "scenery_daily", by="Elle", model="M1", now=AFTER)
        c = SI.queue_view("M1", cards={}, model_codes={}, now=AFTER)["sent_this_week"]
        self.assertEqual(c, {"cta_selfie": 1, "selfie": 0, "scenery_daily": 1, "target_each": 7})

    def test_label_saves_persona_fit(self):
        orig = SI._book
        SI._book = lambda: BOOK
        try:
            out = SI.label("amy:1", {"persona_fit": {"persona": "Everyday", "fit": "yes"}}, by="story_maker")
        finally:
            SI._book = orig
        self.assertEqual(out["labels"]["persona_fit"]["persona"], "everyday")
        self.assertEqual(out["labels"]["persona_fit"]["by"], "story_maker")


class Feed(unittest.TestCase):
    def test_pick_check(self):
        yes = {"id": "a:1", "labels": {"persona_fit": {"persona": "everyday", "fit": "yes"}}}
        other = {"id": "a:2", "labels": {"persona_fit": {"persona": "glamour", "fit": "yes"}}}
        no = {"id": "a:4", "labels": {"persona_fit": {"persona": "everyday", "fit": "no"}}}
        none = {"id": "a:3", "labels": {}}
        self.assertIsNone(SF.pick_check(yes, "M1", "everyday", handle_ok=True))
        self.assertIsNone(SF.pick_check(none, "M1", "everyday", handle_ok=True))      # unlabelled item of a sent handle: on
        self.assertIn("persona", SF.pick_check(other, "M1", "everyday", handle_ok=True))
        self.assertIn("persona", SF.pick_check(no, "M1", "everyday", handle_ok=True))
        self.assertIn("paused", SF.pick_check(none, "M1", "everyday", handle_ok=False))

    def _items(self):
        sent = lambda p, m="M1": {"by": "Elle", "at": "2026-11-23T00:00:00+00:00", "purpose": p, "model": m}  # noqa: E731
        f = Path(self.tmp.name, "x.jpg"); f.write_bytes(b"x")
        base = {"media_type": "image", "path": str(f), "taken_at": "2026-11-20", "labels": {}}
        return {"h:1": {**base, "id": "h:1", "handle": "h", "sent": sent("cta_selfie"),
                        "labels": {"cta": {"box": {"x": 0.1, "y": 0.1, "w": 0.3, "h": 0.1}}}},
                "h:2": {**base, "id": "h:2", "handle": "h", "sent": sent("selfie")},
                "h:3": {**base, "id": "h:3", "handle": "h", "sent": sent("scenery_daily")},
                "h:4": {**base, "id": "h:4", "handle": "h", "labels": {"highlight": {"themes": ["casual_selfie"]}}},   # not sent
                "h:5": {**base, "id": "h:5", "handle": "h", "sent": sent("selfie", "M2")},
                "p:1": {**base, "id": "p:1", "handle": "p", "sent": sent("selfie")}}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old = (STI._inspo_items, SF._approvals, SF._paused_handles)
        STI._inspo_items = self._items
        SF._approvals = lambda: (lambda iid: iid == "h:4")
        SF._paused_handles = lambda: {"p"}

    def tearDown(self):
        STI._inspo_items, SF._approvals, SF._paused_handles = self._old
        self.tmp.cleanup()

    def test_after_the_switch_only_sent_items_are_made_and_scenery_is_never_an_image_job(self):
        c = SF._candidates(set(), model_id="M1", model_persona=None, now=AFTER)
        self.assertEqual([s["inspo_id"] for s in c["cta"]], ["h:1"])
        self.assertEqual([s["inspo_id"] for s in c["regular"]], ["h:2"])
        self.assertEqual(c["cta"][0]["purpose"], "cta")                     # bridge vocabulary for the job body
        self.assertEqual(c["cta"][0]["type"], "cta_selfie")
        every = [s["inspo_id"] for v in c.values() for s in v]
        self.assertNotIn("h:3", every); self.assertNotIn("h:4", every); self.assertNotIn("h:5", every)
        self.assertNotIn("p:1", every)

    def test_before_the_switch_the_old_feed_runs(self):
        c = SF._candidates(set(), model_id="M1", model_persona=None, now=BEFORE)
        self.assertEqual([s["inspo_id"] for s in c["regular"]], ["h:4"])


class Types(unittest.TestCase):
    def test_three_story_types_replace_the_old_purposes(self):
        self.assertEqual(STI.PURPOSES, ("cta_selfie", "selfie", "scenery_daily"))
        self.assertEqual([STI.story_type(p) for p in ("cta", "regular", "highlight", None, "cta_selfie", "scenery_daily")],
                         ["cta_selfie", "selfie", "selfie", "selfie", "cta_selfie", "scenery_daily"])
        self.assertEqual(STI.story_type({"purpose": "cta"}), "cta_selfie")
        self.assertEqual(STI._stored_purpose("cta", BEFORE), "cta")              # new names on new masters only from the switch
        self.assertEqual(STI._stored_purpose("cta", AFTER), "cta_selfie")
        self.assertEqual(STI._stored_purpose("highlight", AFTER), "selfie")

    def test_runway_counts_per_type(self):
        free = [{"purpose": "cta"}, {"purpose": "cta_selfie"}, {"purpose": "regular"}, {"purpose": "scenery_daily"}]
        t = STI.type_rows(free, ["selfie", "selfie"], target_days=14)
        self.assertEqual(t["cta_selfie"], {"finished": 2, "scheduled": 0, "days_left": 2.0, "short_by": 12})
        self.assertEqual(t["selfie"]["days_left"], 3.0)
        self.assertEqual(t["scenery_daily"]["short_by"], 13)

    def test_slot_takes_its_type_first(self):
        ms = [("a", {"purpose": "cta"}), ("b", {"purpose": "regular"}), ("c", {"purpose": "scenery_daily"})]
        self.assertEqual(RPL.pick_master(ms, set(), False, want="scenery_daily"), "c")
        self.assertEqual(RPL.pick_master(ms, set(), False, want="selfie"), "b")
        self.assertEqual(RPL.pick_master(ms, set(), True, want="cta_selfie"), "a")
        self.assertEqual(RPL.pick_master(ms, {"c"}, False, want="scenery_daily"), "b")   # none of its type left: any non-CTA
        self.assertEqual(RPL.pick_master(ms, set(), False), "b")                        # old call unchanged
        self.assertEqual(RPL.slot_type(1, {}), "scenery_daily"); self.assertEqual(RPL.slot_type(2, {}), "cta_selfie")
        self.assertEqual(RPL.slot_type(3, {}), "selfie")


class Looks(unittest.TestCase):
    def test_custom_pic_needs_usr_look_store_looks(self):
        lib = {"outfit": {"OUT-1"}, "background": {"BG-1"}}
        self.assertIsNone(STI.look_check({"kind": "custom_pic", "outfit_ref": "OUT-1", "background_ref": "BG-1"}, lib))
        self.assertIsNone(STI.look_check({"kind": "custom_pic", "outfit": "OUT-1: white knit top", "background": "BG-1 kitchen"}, lib))
        for bad in ({"kind": "custom_pic"}, {"kind": "custom_pic", "outfit_ref": "OUT-9", "background_ref": "BG-1"},
                    {"kind": "custom_pic", "outfit_ref": "OUT-1"},
                    {"kind": "custom_pic", "outfit_ref": "BG-1", "background_ref": "BG-1"}):
            self.assertIn("R-STORY-ROLE", STI.look_check(bad, lib))
            self.assertIn("USR look store", STI.look_check(bad, lib))
        self.assertIsNone(STI.look_check({"kind": "direct_swap"}, lib))

    def test_look_library_reads_live_outfits_and_backgrounds_only(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t, "look_library.json")
            p.write_text(json.dumps({"entries": {
                "LK-1": {"id": "LK-1", "family": "outfit", "status": "active", "image": {"path": "/x/1.jpg"}},
                "LK-2": {"id": "LK-2", "family": "outfit", "status": "retired"},
                "LK-3": {"id": "LK-3", "family": "background", "status": "active"},
                "LK-4": {"id": "LK-4", "family": "us_item", "status": "active"}}}))
            lib = STI.look_library(p)
        self.assertEqual(lib, {"outfit": {"LK-1"}, "background": {"LK-3"}})


class Scenery(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.f = t / "scene.jpg"; self.f.write_bytes(b"\xff\xd8scene")
        self.calls = []
        self._old = (STI.STORE, STI.LOCK, STI._inspo_items, STI._rpl)
        STI.STORE, STI.LOCK = t / "story_images.json", t / ".lock"
        sent = {"by": "Elle", "at": "2026-11-23T00:00:00+00:00", "purpose": "scenery_daily", "model": "M2"}
        STI._inspo_items = lambda: {
            "h:1": {"id": "h:1", "handle": "h", "media_type": "image", "path": str(self.f), "sent": sent},
            "h:2": {"id": "h:2", "handle": "h", "media_type": "image", "path": str(self.f), "sent": {**sent, "purpose": "selfie"}},
            "h:3": {"id": "h:3", "handle": "h", "media_type": "image", "path": str(self.f)}}
        test = self

        class R:
            @staticmethod
            def stories_add(paths, by="x", meta=None, tone=True):
                test.calls.append({"paths": paths, "by": by, "meta": meta, "tone": tone})
                return {"added": 1}

            @staticmethod
            def event(*a, **k):
                pass
        STI._rpl = lambda: R

    def tearDown(self):
        STI.STORE, STI.LOCK, STI._inspo_items, STI._rpl = self._old
        self.tmp.cleanup()

    def test_sent_scenery_becomes_a_master_from_the_original_with_no_image_job(self):
        self.assertEqual(STI.scenery_import(now=BEFORE), [])
        out = STI.scenery_import(now=AFTER)
        self.assertEqual(len(out), 1); self.assertEqual(len(self.calls), 1)
        c = self.calls[0]
        self.assertEqual(c["paths"], [str(self.f)]); self.assertFalse(c["tone"])          # the original as is
        self.assertEqual(c["meta"][0]["purpose"], "scenery_daily"); self.assertEqual(c["meta"][0]["source"], "h:1")
        self.assertEqual(c["meta"][0]["kind"], "scenery_repost"); self.assertEqual(c["meta"][0]["for_model"], "M2")
        self.assertEqual(STI.scenery_import(now=AFTER), [])                                 # once per item

    def test_stories_add_without_tone_keeps_the_original_bytes(self):
        with tempfile.TemporaryDirectory() as t:
            old = (RPL.STATE, RPL.STORY_READY)
            RPL.STATE, RPL.STORY_READY = Path(t, "rp.json"), Path(t, "ready")
            try:
                RPL.stories_add([str(self.f)], by="scenery:Elle", meta=[{"purpose": "scenery_daily"}], tone=False)
                d = RPL._read()
            finally:
                RPL.STATE, RPL.STORY_READY = old
            (m,) = d["story_masters"].values()
            self.assertEqual(m["purpose"], "scenery_daily"); self.assertNotIn("tone", m)


class Playbooks(unittest.TestCase):
    def test_story_maker_drops_usr_and_links_the_rulebook(self):
        sm = (PB / "story_maker.md").read_text(encoding="utf-8")
        self.assertNotIn("R-USR", sm)
        for w in ("R-STORY-ROLE", "R-STORY-SOURCING", "codebook.md", "except Scenery/daily life sent by Elle"):
            self.assertIn(w, sm)

    def test_image_producer_uses_the_usr_look_store(self):
        ip = (PB / "image_producer.md").read_text(encoding="utf-8")
        for w in ("R-STORY-ROLE", "codebook.md", "USR look store", "never invent"):
            self.assertIn(w, ip)

    def test_no_brand_core_wording_in_these_playbooks(self):
        for f in ("story_maker.md", "image_producer.md", "producer.md", "carousel_maker.md", "growth.md", "rosie.md"):
            self.assertNotIn("brand core", (PB / f).read_text(encoding="utf-8").lower(), f)


if __name__ == "__main__":
    unittest.main(verbosity=2)
