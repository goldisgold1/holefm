"""marketbot-1202: the Market bot's labels. Code supplies the facts (dossier), the bot judges (SOP skill), an answer key proves it.
Vincent, Dec 2 2026: "how do i make the market bot use the fingerprint and 4a systems to output crazy good positioning, persona, and
body/face labels". Order rule (coordinator, Dec 2): Labeller -> Sorter -> market map; a creator below the minimum waits with the reason.
Stubs and temp dirs only; no live file is written; the bot is never woken.
Run: .venv/bin/python -m unittest tests.test_market_dossier_1202"""
import json
import os
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

TMP = Path(tempfile.mkdtemp(prefix="mdos-"))
os.environ.update(MD_STATE_DIR=str(TMP), MARKET_BOT_SWITCH=str(TMP / "market_bot.json"), POSITIONING_GOLD=str(TMP / "gold.json"),
                  MARKET_DOSSIER_STATE_DIR=str(TMP), PERSONA_MAP_STATE_DIR=str(TMP))
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import market_dossier as D  # noqa: E402
import market_bot as MB  # noqa: E402
import market_desire as MD  # noqa: E402
import market_pack as MP  # noqa: E402
import positioning_gold as PG  # noqa: E402

assert str(MD.STORE).startswith(str(TMP)) and str(D.STATE).startswith(str(TMP)) and str(PG.path()).startswith(str(TMP))
NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)

BOOK = {
    "verticals": {"values": {"C2": "x", "C5": "y", "NC9": "z"}, "unsure": "unsure"},
    "look_family": {"values": {"white": "White", "latina": "Latina", "east_asian": "East Asian"}, "unsure": "unsure"},
    "age_band": {"values": {"early_20s": "Early 20s look", "late_20s": "Late 20s look", "30s_plus": "30s+ mature look"}, "unsure": "unsure"},
    "face": {"values": {"soft": "Soft", "defined": "Defined", "balanced": "Balanced"}, "unsure": "unsure"},
    "build": {"values": {"slim": "Slim", "curvy": "Curvy"}, "unsure": "unsure"},
    "chest": {"values": {"small": "Small", "large": "Large"}, "unsure": "unsure"},
    "hair_colour": {"values": {"blonde": "Blonde", "black": "Black"}, "unsure": "unsure"},
    "hair_length": {"values": {"long": "Long", "short": "Short"}, "unsure": "unsure"},
    "persona": {"values": {"MP3": "Intimate Creative Muse", "MP7": "Playful Gym Tease"}, "unsure": "unsure"},
    "positioning": {"values": {}, "unsure": "unsure"},
}


CODES24 = [f"L{i:02d}" for i in range(24)]


def dossier(**kw):
    d = {"handle": "@ana", "eligible": True, "why": "ok",
         "reel_seconds": {"R1": 10.0, "R2": 20.0, "R3": 8.0, "R4": None},
         "profile": {"bio": "Gym girl ✨ link below", "grid": ["G1", "G2"], "pinned": ["G1"]},
         "verticals": [{"id": "C5", "lane": "reel", "n": 4}], "neighbour_majority": {},
         "summary": {"labelled_all": 24}, "labelled_codes": CODES24}
    d.update(kw)
    return d


def ev(*codes, at=2):
    return [{"reel": c, "at_s": at, "saw": f"she is clearly visible in {c}"} for c in codes]


def good_labels(**kw):
    lb = {"verticals": {"values": ["C5"], "evidence": ev("R1"), "confidence": "high"},
          "look_family": {"value": "latina", "evidence": ev("R1", "R2"), "confidence": "medium"},
          "age_band": {"value": "late_20s", "evidence": ev("R1", "R2"), "confidence": "medium"},
          "face": {"value": "soft", "evidence": ev("R1", "R2", "R3"), "confidence": "high"},
          "build": {"value": "curvy", "evidence": ev("R1", "R2"), "confidence": "high"},
          "chest": {"value": "unsure"},
          "hair_colour": {"value": "black", "evidence": ev("R1", "R2"), "confidence": "high"},
          "hair_length": {"value": "long", "evidence": ev("R1", "R2"), "confidence": "high"},
          "persona": {"value": "MP7", "evidence": ev("R1", "R2") + [{"grid": "G1", "saw": "gym mirror selfie"}], "confidence": "medium",
                      "rests_on": CODES24[:20]},
          "positioning": {"name": "Latina gym tease next door", "confidence": "medium", "rests_on": CODES24}}
    lb.update(kw)
    return lb


class Eligibility(unittest.TestCase):
    def test_labeller_then_sorter_then_ok(self):
        p = {"labeled": 3, "picked": 15, "feed_stale": False}
        ok, why = D.eligible_pure(p, [{"id": "C5"}])
        self.assertFalse(ok)
        self.assertIn("Labeller", why)
        self.assertIn("needs 5", why)
        ok, why = D.eligible_pure(dict(p, labeled=7), [])
        self.assertFalse(ok)
        self.assertIn("Sorter", why)
        self.assertEqual(D.eligible_pure(dict(p, labeled=7), [{"id": "C5", "lane": "reel"}])[0], True)
        self.assertFalse(D.eligible_pure(dict(p, labeled=9, feed_stale=True), [{"id": "C5"}])[0])
        self.assertEqual(D.MIN_LABELLED, MP.MIN_LABELED)

    def test_due_waits_and_two_weeks(self):
        rows = [{"handle": "a", "ok": True, "group": "MC1"}, {"handle": "b", "ok": True, "group": "MC1"},
                {"handle": "c", "ok": True, "group": "MC2"}, {"handle": "d", "ok": False, "why": "waits for the Sorter"},
                {"handle": "e", "ok": True, "group": "MC2"}]
        cards = {"a": {"v": 3}, "b": {"labels": {"at": D._iso(NOW - timedelta(days=15))}},
                 "c": {"labels": {"at": D._iso(NOW - timedelta(days=3))}}}
        due, wait = D.due_pure(rows, cards, NOW)
        self.assertEqual([r["handle"] for r in due], ["@a", "@b"])
        self.assertEqual({w["handle"]: w["why"] for w in wait}["@d"], "waits for the Sorter")
        self.assertIn("first card", {w["handle"]: w["why"] for w in wait}["@e"])

    def test_big_batches_whole_group_or_market(self):
        due = [{"handle": f"@h{i}", "group": "MC1"} for i in range(19)] + [{"handle": "@z", "group": None}]
        b = D.batches_pure(due)
        self.assertEqual([(x["group"], len(x["handles"])) for x in b], [("MC1", 19), ("unmapped", 1)])
        self.assertEqual(b[0]["key"], D.batches_pure(list(reversed(due)))[0]["key"])
        m = D.batches_pure(due, scope="market")
        self.assertEqual([(x["group"], len(x["handles"])) for x in m], [("market", 20)])


class Summary(unittest.TestCase):
    def test_all_labelled_reels_not_a_sample(self):
        reels, labels = {}, {}
        for i in range(30):
            c = f"R{i:02d}"
            reels[c] = {"code": c, "creator": "ana", "x": 3.0 if i < 6 else 1.0, "posted_at": D._iso(NOW - timedelta(days=i * 2))}
            labels[c] = {"format": "talking_to_camera" if i % 3 else "mirror", "desire": "tease", "positioning_cue": "gym girl"}
        labels["R00"]["positioning_cue"] = "blonde schoolgirl outfit flirting"   # a Labeller youth word never reaches the bot
        reels["OLD"] = {"code": "OLD", "creator": "ana", "x": 1, "posted_at": D._iso(NOW - timedelta(days=200))}
        labels["OLD"] = {"format": "dance_trend"}
        reels["X"] = {"code": "X", "creator": "bo", "x": 9, "posted_at": D._iso(NOW)}
        s = D.summary_pure("ana", reels, labels, NOW)
        self.assertEqual((s["labelled_all"], s["labelled_in_window"], s["reels_in_window"]), (31, 30, 30))
        self.assertEqual(s["format_mix"], {"talking_to_camera": 20, "mirror": 10})
        self.assertEqual((s["winners"]["n"], s["winners"]["of"]), (6, 30))
        self.assertEqual(s["reels_30d"], 16)   # day 30 is inside the 30-day slice
        self.assertEqual(s["look_persona_cues"], {"gym girl": 29})
        self.assertEqual(len(s["labelled_codes"]), 31)
        t = D.typical_pure("ana", reels, labels)
        self.assertTrue(all(r["x"] == 1.0 for r in t) and len(t) == 3)


class PersonaPositionMinimum(unittest.TestCase):
    """Vincent Dec 2: an LLM that saw a few Reels never labels her persona or position (MIN_LABELLED_FOR_POSITION = 20)."""
    def test_constant(self):
        self.assertEqual(D.MIN_LABELLED_FOR_POSITION, 20)

    def test_below_minimum_refused_not_enough_data_saved(self):
        few = dossier(summary={"labelled_all": 12}, labelled_codes=CODES24[:12])
        with self.assertRaisesRegex(D.Refused, "not enough data"):
            D.check_labels(good_labels(), few, BOOK)
        with self.assertRaisesRegex(D.Refused, "not enough data"):
            D.check_labels(good_labels(persona={"value": "not_enough_data"}), few, BOOK)
        r = D.check_labels(good_labels(persona={"value": "not_enough_data"}, positioning={"name": "not_enough_data"}), few, BOOK)
        self.assertEqual((r["persona"]["value"], r["positioning"]["name"], r["positioning"]["cell"]), ("not_enough_data", "not_enough_data", None))
        self.assertEqual(r["face"]["value"], "soft")

    def test_label_must_cite_the_reels_it_rests_on(self):
        with self.assertRaisesRegex(D.Refused, "rests_on"):
            D.check_labels(good_labels(persona={"value": "MP7", "evidence": ev("R1", "R2") + [{"grid": "G1", "saw": "gym"}],
                                                "confidence": "low"}), dossier(), BOOK)
        with self.assertRaisesRegex(D.Refused, "cite 20"):
            D.check_labels(good_labels(positioning={"name": "Latina gym tease next door", "confidence": "low", "rests_on": CODES24[:19]}),
                           dossier(), BOOK)
        with self.assertRaisesRegex(D.Refused, "not one of her labelled Reels"):
            D.check_labels(good_labels(positioning={"name": "Latina gym tease next door", "confidence": "low",
                                                    "rests_on": CODES24[:19] + ["ZZZ"]}), dossier(), BOOK)


class Codebook(unittest.TestCase):
    def test_from_existing_homes(self):
        pc = {"dims": {"face": {"values": {"soft": {"label": "Soft"}, "cant_tell": {}}},
                       "build": {"values": {"slim": {}, "old": {"state": "dropped"}}}, "chest": {"values": {}},
                       "hair_colour": {"values": {}}, "hair_length": {"values": {}}}}
        cl = {"C5": {"name": "Direct", "state": "live", "lane": "reel"}, "CC1": {"state": "proposed"}, "NC20": {"state": "provisional"}}
        pm = {"MP3": {"name": "Muse", "level": "group"}, "MPF1": {"name": "fam", "level": "family"}}
        look = {"ethnic": ["white", "latina"], "age": ["early_20s", "late_20s", "30s_plus"]}
        b = D.codebook_pure(pc, cl, pm, look)
        self.assertEqual(set(b["verticals"]["values"]), {"C5", "NC20"})
        self.assertEqual(set(b["face"]["values"]), {"soft"})
        self.assertEqual(set(b["build"]["values"]), {"slim"})
        self.assertEqual(set(b["persona"]["values"]), {"MP3"})
        self.assertEqual(set(b["look_family"]["values"]), {"white", "latina"})
        self.assertEqual(set(b["age_band"]["values"]), {"early_20s", "late_20s", "30s_plus"})
        self.assertTrue(all(f["unsure"] == "unsure" for f in b.values()))


class SaveCheck(unittest.TestCase):
    def test_good_save_and_cell(self):
        r = D.check_labels(good_labels(), dossier(), BOOK)
        self.assertEqual(r["face"]["value"], "soft")
        self.assertEqual(r["chest"]["value"], "unsure")
        self.assertEqual(r["positioning"]["cell"], "latina|MP7|C5")
        self.assertTrue(r["verticals"]["matches_sorter"])
        self.assertEqual(r["changes"], [])

    def refused(self, labels, d=None, frag=""):
        with self.assertRaises(D.Refused) as e:
            D.check_labels(labels, d or dossier(), BOOK)
        self.assertIn(frag, str(e.exception))

    def test_codebook_only(self):
        self.refused(good_labels(face={"value": "chiselled", "evidence": ev("R1", "R2", "R3"), "confidence": "high"}), frag="not in the codebook")
        self.refused(good_labels(verticals={"values": ["C99"], "evidence": ev("R1"), "confidence": "high"}), frag="not a live vertical")
        self.refused(good_labels(persona={"value": "glamour", "evidence": ev("R1", "R2") + [{"bio": "gym girl"}], "confidence": "low",
                                          "rests_on": CODES24}),
                     frag="not a persona group")

    def test_evidence_present_and_real(self):
        self.refused(good_labels(face={"value": "soft", "evidence": ev("R1"), "confidence": "high"}), frag="3+ evidence")
        self.refused(good_labels(build={"value": "curvy", "evidence": ev("R1", "R9"), "confidence": "high"}), frag="not in her dossier")
        self.refused(good_labels(build={"value": "curvy", "evidence": ev("R1", "R3", at=30), "confidence": "high"}), frag="outside the Reel")
        self.refused(good_labels(build={"value": "curvy", "evidence": [{"reel": "R1", "saw": "x y z"}] + ev("R2"), "confidence": "high"}),
                     frag="at_s")
        self.refused(good_labels(persona={"value": "MP7", "evidence": ev("R1", "R2", "R3"), "confidence": "high", "rests_on": CODES24}),
                     frag="2+ surfaces")
        self.refused(good_labels(persona={"value": "MP7", "evidence": ev("R1", "R2") + [{"bio": "only fans vip"}], "confidence": "high",
                                          "rests_on": CODES24}), frag="not in her bio")
        self.refused(good_labels(build={"value": "curvy", "evidence": ev("R1", "R2")}), frag="confidence")
        lb = good_labels()
        del lb["chest"]
        self.refused(lb, frag="missing chest")

    def test_adults_only_no_nationality(self):
        self.refused(good_labels(age_band={"value": "teen", "evidence": ev("R1", "R2"), "confidence": "high"}), frag="adult")
        self.refused(good_labels(positioning={"name": "Brazilian gym girl next door", "confidence": "low", "rests_on": CODES24}),
                     frag="nationality")
        self.refused(good_labels(build={"value": "curvy", "evidence": [{"reel": "R1", "at_s": 1, "saw": "schoolgirl outfit"}] + ev("R2"),
                                        "confidence": "high"}), frag="under 18")

    def test_differs_from_neighbours_needs_why(self):
        d = dossier(neighbour_majority={"face": "defined", "look_family": None})
        self.refused(good_labels(), d, frag="neighbours mostly say defined")
        r = D.check_labels(dict(good_labels(), differs={"face": "rounded cheeks in R1 at 2s and R3 at 2s, unlike her neighbours"}), d, BOOK)
        self.assertEqual(r["differs"]["face"]["neighbours"], "defined")

    def test_new_persona_name_nearest_why(self):
        base = {"value": "new", "evidence": ev("R1", "R2") + [{"grid": "G2", "saw": "studio shot"}], "confidence": "low", "rests_on": CODES24}
        self.refused(good_labels(persona=dict(base, name="Gym tease", nearest="MP7", why_new="x" * 40)), frag="3-7 words")
        self.refused(good_labels(persona=dict(base, name="Late night gym tease", nearest="MP99", why_new="x" * 40)), frag="nearest")
        self.refused(good_labels(persona=dict(base, name="Late night gym tease", nearest="MP7", why_new="short")), frag="30+")
        self.refused(good_labels(persona=dict(base, name="Playful gym tease", nearest="MP7", why_new="x" * 40)), frag="already a group")
        r = D.check_labels(good_labels(persona=dict(base, name="Late night gym tease", nearest="MP7",
                                                    why_new="she films after midnight in empty gyms, no group shows that")), dossier(), BOOK)
        self.assertEqual(r["positioning"]["cell"], "latina|Late night gym tease|C5")

    def test_changes_flagged_and_not_ready_refused(self):
        last = D.check_labels(good_labels(), dossier(), BOOK)
        r = D.check_labels(good_labels(build={"value": "slim", "evidence": ev("R1", "R2"), "confidence": "high"}), dossier(), BOOK, last)
        self.assertEqual(r["changes"], [{"field": "build", "was": "curvy", "now": "slim"}])
        self.refused(good_labels(), dossier(eligible=False, why="waits for the Sorter"), frag="not ready")


class Pieces(unittest.TestCase):
    def test_neighbours_only_carded_and_majority(self):
        import numpy as np
        ids = ["me", "a", "b", "c", "d", "e", "f"]
        m = np.array([[1, 0], [0.99, 0.1], [0.98, 0.2], [0.9, 0.4], [0.8, 0.6], [0.7, 0.7], [0, 1]], dtype=np.float32)
        m = m / np.linalg.norm(m, axis=1, keepdims=True)
        cards = {h: {"labels": {"face": {"value": "soft" if h in "abc" else "defined"}}} for h in "acdef"}
        n = D.neighbours_pure("me", ids, m, cards, k=5)
        self.assertEqual([x["handle"] for x in n], ["@a", "@c", "@d", "@e", "@f"])
        self.assertEqual(D.majority(n, "face"), ("defined", 3))
        self.assertEqual(D.majority(n[:4], "face")[0], None)

    def test_outliers_by_x_and_group_numbers(self):
        reels = {"A": {"code": "A", "creator": "ana", "x": 2.0}, "B": {"code": "B", "creator": "ana", "x": 9.5, "media": {"video": "v"}},
                 "C": {"code": "C", "creator": "bo", "x": 50}}
        o = D.outliers_pure("ana", reels)
        self.assertEqual([r["code"] for r in o], ["B", "A"])
        self.assertEqual(o[0]["video"], "v")
        space = {"creator": {"groups": {"MC1": {"level": "fine", "members": ["ana"], "name": "g", "parent": "MCF1"},
                                        "MCF1": {"level": "family", "members": ["ana"], "name": "fam"}}}}
        g = D.group_of_pure("ana", space, {"creator": {"MC1": {"outlier_rate": 0.24, "weekly_supply": 173.5, "trend": "up", "crowding": 0.3}}})
        self.assertEqual((g["id"], g["hit_rate"], g["weekly_supply"], g["family_name"]), ("MC1", 0.24, 173.5, "fam"))


class AnswerKey(unittest.TestCase):
    def test_score_per_field_with_counts(self):
        def card(face, cell, persona, verts):
            return {"labels": {"face": {"value": face}, "positioning": {"cell": cell}, "persona": {"value": persona},
                               "verticals": {"values": verts}}}
        cards = {"a": card("soft", "x", "MP1", ["C5"]), "b": card("unsure", "x", "MP1", ["C2"]), "c": card("defined", "y", "MP2", ["NC9"])}
        look = {"a": {"face": "soft"}, "b": {"face": "soft"}, "c": {"face": "soft"}, "z": {"face": "soft", "request_id": "market-x"}}
        key = {"a": {"persona_name": "gym", "position_name": "p1", "verticals": ["c5"]},
               "b": {"persona_name": "gym", "position_name": "p1", "verticals": ["C5"]},
               "c": {"persona_name": "goth", "position_name": "p2", "verticals": ["NC9"]}}
        s = D.score_pure(look, key, cards)
        self.assertEqual((s["face"]["agree"], s["face"]["n"], s["face"]["unsure"]), (1, 3, 1))
        self.assertFalse(s["face"]["pass_"])
        self.assertEqual((s["verticals"]["agree"], s["verticals"]["n"]), (2, 3))
        self.assertEqual(s["persona"]["together"], {"agree": 1, "n": 1, "pct": 100})
        self.assertEqual(s["persona"]["apart"], {"agree": 2, "n": 2, "pct": 100})
        self.assertTrue(s["positioning"]["pass_"])
        self.assertIsNone(s["build"]["pass_"])

    def test_pick20_spread_and_eligible_only(self):
        rows = [{"handle": f"h{i:02d}", "ok": i % 5 != 0, "group": f"MC{i % 4}", "look_group": f"ML{i % 3}", "verticals": [f"C{i % 6}"]}
                for i in range(40)]
        p = D.pick20_pure(rows)
        self.assertEqual(len(p), 20)
        self.assertTrue(all(r["ok"] for r in p))
        self.assertEqual({r["group"] for r in p[:4]}, {"MC0", "MC1", "MC2", "MC3"})

    def test_label_key_save_vincent_only(self):
        with self.assertRaises(PermissionError):
            PG.label_key_save("Vincent", "@ana", {"persona_name": "gym tease"}, request_id="market-labels-1")
        with self.assertRaises(PermissionError):
            PG.label_key_save("Elle", "@ana", {"persona_name": "gym tease"})
        with self.assertRaises(ValueError):
            PG.label_key_save("Vincent", "@ana", {"ethnic": "latina"})
        r = PG.label_key_save("Vincent", "@Ana", {"persona_name": "Gym tease", "position_name": "Latina gym tease", "verticals": ["c5", "nc9"]})
        self.assertEqual(r["verticals"], ["C5", "NC9"])
        self.assertEqual(PG.load()["label_key"]["ana"]["persona_name"], "Gym tease")

    def test_blind_pack_drops_dossier(self):
        self.assertNotIn("dossier", PG.blind_pure({"handle": "@a", "dossier": {"neighbours": []}}))


class Wiring(unittest.TestCase):
    def setUp(self):
        Path(os.environ["MARKET_BOT_SWITCH"]).write_text(json.dumps({"on": True}), encoding="utf-8")
        if MD.STORE.exists():
            MD.STORE.unlink()

    def test_pack_attaches_dossier_only_when_asked(self):
        fake = types.SimpleNamespace(dossier=lambda h, pack=None, **k: {"handle": "@" + h, "from_pack": pack["fingerprint"]})
        with mock.patch.object(MP, "pack_pure", side_effect=lambda *a, **k: {"handle": "@ana", "fingerprint": "f" * 16, "recent": [], "outliers": []}), \
                mock.patch.object(MP, "_load", return_value={}), mock.patch.object(MP, "_labels", return_value={}), \
                mock.patch.dict(sys.modules, {"market_dossier": fake}):
            self.assertEqual(MP.pack("ana")["dossier"]["from_pack"], "f" * 16)
            self.assertNotIn("dossier", MP.pack("ana", dossier=False))

    def _card(self, labels=None):
        d = MD.load()
        MB._store(d)["cards"]["ana"] = {"v": 3, "fingerprint": "a" * 16, "at": "2026-11-30T00:00:00Z", **({"labels": labels} if labels else {})}
        MD._dump(d)

    def _save(self, rid="market-labels-ana-1", fp="a" * 16):
        with mock.patch.object(MP, "pack", return_value={"handle": "@ana", "fingerprint": "a" * 16}), \
                mock.patch.object(D, "dossier", return_value=dossier()), mock.patch.object(D, "codebook", return_value=BOOK):
            return MB.labels_save("@ana", good_labels(), fingerprint_seen=fp, by="mcp:Vincent", request_id=rid)

    def test_labels_save_rules(self):
        with self.assertRaises(MB.Refused):
            self._save(rid="grok-1")
        with self.assertRaisesRegex(MB.Refused, "card first"):
            self._save()
        self._card()
        with self.assertRaisesRegex(MB.Refused, "changed since you looked"):
            self._save(fp="b" * 16)
        r = self._save()
        st = MB.view()["cards"]["ana"]
        self.assertEqual(st["labels"]["positioning"]["cell"], "latina|MP7|C5")
        self.assertEqual(st["labels"]["fingerprint"], "a" * 16)
        self.assertTrue(st["labels"]["at"])
        self.assertEqual(st["v"], 3)
        self.assertEqual(r["saved"], True)
        self.assertEqual(MD.load()["history"][-1]["event"], "market_labels_saved")
        with self.assertRaisesRegex(MB.Refused, "not due"):
            self._save()

    def test_label_items_behind_switch(self):
        plan = {"batches": [{"kind": "labels", "key": "market:labels:MC1:abcd1234", "group": "MC1", "handles": ["@a", "@b"]}]}
        with mock.patch.object(D, "plan", return_value=plan):
            self.assertEqual(MB.label_items(NOW), [])
            Path(os.environ["MARKET_BOT_SWITCH"]).write_text(json.dumps({"on": True, "labels_on": True}), encoding="utf-8")
            items = MB.label_items(NOW)
        self.assertEqual(items[0]["key"], "market:labels:MC1:abcd1234")
        self.assertIn("market-labels", MB.label_note(items[0]))
        self.assertIn("2 creators", MB.label_note(items[0]))


if __name__ == "__main__":
    unittest.main()
