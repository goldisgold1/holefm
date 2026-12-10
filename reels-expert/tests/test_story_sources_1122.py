"""COO HUD plan Task 17 (Nov 22): Sourcing -> Stories: Elle's Story source creators, creators the market map suggests, and the
Story types needed for 14 days (R-STORY-ROLE: 1 Scenery / daily life + 1 Selfie + 1 CTA selfie a day; Elle picks every 2 weeks).
Suggestions = counted v2 positioning cards whose persona equals our model's saved persona pick. Story scraping stays on our burner
scraper (core/story_inspo.tick): no Apify. Pure: stub cards, stub store."""
from __future__ import annotations

import sys
import unittest
from datetime import date
from pathlib import Path

CORE = Path(__file__).resolve().parent.parent / "core"
sys.path.insert(0, str(CORE))

import story_sources as SS  # noqa: E402


def card(persona, counted=True, face="soft", build="slim", v=2):
    return {"v": v, "persona": {"value": persona}, "checks": {"counted": counted},
            "face_body": {"face": {"value": face}, "build": {"value": build}}}


OURS = [{"id": "M1", "name": "Scarlett", "codes": {"persona": "glamour", "face": "soft", "build": "slim"}},
        {"id": "M2", "name": "Vivian", "codes": {}}]


class Suggested(unittest.TestCase):
    def test_only_counted_same_persona_not_on_list(self):
        cards = {"a": card("glamour"), "b": card("glamour", counted=False), "c": card("everyday"), "d": card("glamour"),
                 "e": card("glamour", v=None), "@f": card("glamour"), "g": card("glamour")}
        out = SS.suggested("M1", cards, OURS, mine={"d"}, paused={"g"})
        self.assertIsNone(out["reason"])
        self.assertEqual([r["handle"] for r in out["rows"]], ["a", "f"])
        self.assertEqual(out["rows"][0]["persona"], "glamour")

    def test_same_face_body_first_then_differs(self):
        cards = {"x": card("glamour", face="sharp"), "y": card("glamour")}
        rows = SS.suggested("M1", cards, OURS, mine=set(), paused=set())["rows"]
        self.assertEqual([r["handle"] for r in rows], ["y", "x"])
        self.assertIn("same face and body", rows[0]["why"])
        self.assertIn("differs: face sharp vs soft", rows[1]["why"])

    def test_no_persona_pick_saved(self):
        out = SS.suggested("M2", {"a": card("glamour")}, OURS, mine=set(), paused=set())
        self.assertEqual(out["rows"], [])
        self.assertEqual(out["reason"], "her persona pick is not saved")

    def test_no_counted_cards_says_so(self):
        out = SS.suggested("M1", {"a": card("glamour", v=None)}, OURS, mine=set(), paused=set())
        self.assertEqual(out["rows"], [])
        self.assertIn("no counted positioning card", out["reason"])


class Needed(unittest.TestCase):
    TODAY = date(2026, 11, 22)

    def test_nov22(self):
        out = SS.needed("M1", items=[], masters=[], finished={"cta_selfie": 17, "selfie": 0, "scenery_daily": 0}, today=self.TODAY)
        self.assertEqual([(t["type"], t["label"], t["ready"], t["need"]) for t in out["types"]],
                         [("scenery_daily", "Scenery / daily life", 0, 14), ("selfie", "Selfie", 0, 14), ("cta_selfie", "CTA selfie", 17, 0)])
        self.assertEqual(out["total"], 28)
        self.assertEqual(out["next_pick"], "2026-11-22")

    def test_sent_not_made_counts_as_ready(self):
        items = [{"id": "h:1", "sent": {"purpose": "selfie", "model": "M1", "at": "2026-11-20T10:00:00+00:00"}},
                 {"id": "h:2", "sent": {"purpose": "selfie", "model": "M1", "at": "2026-11-20T10:00:00+00:00"}},
                 {"id": "h:3", "sent": {"purpose": "selfie", "model": "M2", "at": "2026-11-20T10:00:00+00:00"}},
                 {"id": "h:4", "skipped": {"by": "Elle"}}]
        masters = [{"source": "h:2", "purpose": "regular"}]          # h:2 is made already: counted in finished, not twice
        out = SS.needed("M1", items, masters, finished={"selfie": 3}, today=self.TODAY)
        sel = next(t for t in out["types"] if t["type"] == "selfie")
        self.assertEqual((sel["ready"], sel["need"]), (4, 10))

    def test_next_pick_two_weeks_after_last_sitting(self):
        items = [{"id": "h:1", "sent": {"purpose": "selfie", "model": "M1", "at": "2026-11-20T10:00:00+00:00"}}]
        out = SS.needed("M1", items, [], finished={"cta_selfie": 9, "selfie": 9, "scenery_daily": 9}, today=self.TODAY)
        self.assertEqual(out["next_pick"], "2026-12-04")
        out = SS.needed("M1", items, [], finished={"cta_selfie": 9, "selfie": 3, "scenery_daily": 9}, today=self.TODAY)
        self.assertEqual(out["next_pick"], "2026-11-22")            # under 5 days of one type: pick today


class People(unittest.TestCase):
    def test_add_remove_only_vincent_or_elle(self):
        calls = []

        class StubSI:
            @staticmethod
            def add_handle(h, by=None, **kw):
                calls.append(("add", h, by))
                return {"handle": h, "created": True}

            @staticmethod
            def remove_handle(h, by=None):
                calls.append(("remove", h, by))
                return {"handle": h, "active": False}

        with self.assertRaises(PermissionError):
            SS.add("Rosie", "someone", si=StubSI)
        with self.assertRaises(PermissionError):
            SS.remove(None, "someone", si=StubSI)
        SS.add("Elle", "@someone", si=StubSI)
        SS.remove("Vincent", "someone", si=StubSI)
        self.assertEqual(calls, [("add", "@someone", "Elle"), ("remove", "someone", "Vincent")])

    def test_api_refuses_others(self):
        code, body = SS.api("GET", "Rosie", {})
        self.assertEqual(code, 403)
        code, body = SS.api("POST", "Elle", {"action": "explode"})
        self.assertEqual(code, 400)


class Queue(unittest.TestCase):
    def test_queue_is_story_inspo_queue_with_preview_links(self):
        class StubSI:
            @staticmethod
            def queue_view(model, limit=60, offset=0):
                return {"header": {"model": model}, "total": 2, "items": [{"id": "a:1", "handle": "a", "media_type": "image"},
                                                                          {"id": "b:2", "handle": "b", "media_type": "video"}]}

            @staticmethod
            def media_link(item_id):
                if item_id == "b:2":
                    raise LookupError("not downloaded")
                return {"url": "https://x/media/s/tok"}

        q = SS.queue("M1", si=StubSI)
        self.assertEqual(q["header"], {"model": "M1"})
        self.assertEqual([(i["id"], i["preview"]) for i in q["items"]], [("a:1", "https://x/media/s/tok"), ("b:2", None)])


class NoApify(unittest.TestCase):
    def test_story_scraping_has_no_apify(self):
        for f in ("story_inspo.py", "story_sources.py"):
            self.assertNotIn("apify", (CORE / f).read_text(encoding="utf-8").lower(), f)


if __name__ == "__main__":
    unittest.main(verbosity=2)
