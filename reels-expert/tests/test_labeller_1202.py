"""labeller-1202 (Vincent Dec 2 2026, "Yes i approves"; coordinator relays of his Dec 2 change: "a vertical = format + desire. The
Labeller does NOT pick a vertical"): the save checks of the Labeller agent's write path (core/labeller), the Sorter's side
(core/verticals) and the answer-key scorer. Pure: temp state dirs, no model call, no wake, no live file touched."""
import copy
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import labeller as LB  # noqa: E402
import verticals as V  # noqa: E402

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
V1 = {"V-1": {"name": "Talking to camera · She talks openly about sex", "format": "talking",
              "desire": "uninhibited_sexual_candour", "bit": "", "from_pile": "talking|uninhibited_sexual_candour"}}


def good(**over):
    x = {"format": "talking", "format_evidence": ["0s: she sits in her car and talks straight to the camera"],
         "desire": "uninhibited_sexual_candour", "desire_evidence": ["4s: she says out loud what she wants him to do to her"],
         "place": "car", "with_man": False, "hook": "bold_claim",
         "what_happens": {"situation": "she sits in her parked car", "central_action": "she tells him what she likes in bed",
                          "payoff": "a blunt admission at the end"},
         "words": "okay so nobody talks about this but I like it when", "language": "en", "us_cues": ["American accent"],
         "sound_type": "talking", "on_screen_text": [], "actions": ["0-3s: she looks into the camera"]}
    x.update(over)
    return x


class Checks(unittest.TestCase):
    def test_a_good_label_passes(self):
        lab, why = LB.check(good())
        self.assertEqual(why, [])
        self.assertEqual(lab["desire"], "uninhibited_sexual_candour")

    def test_a_save_without_evidence_is_refused(self):
        for f in ("format_evidence", "desire_evidence"):
            _, why = LB.check(good(**{f: []}))
            self.assertTrue(any(f in w for w in why), (f, why))

    def test_evidence_must_name_the_second(self):
        _, why = LB.check(good(desire_evidence=["she talks about sex"]))
        self.assertTrue(any("second" in w for w in why), why)

    def test_evidence_after_the_end_of_the_reel_is_refused(self):
        _, why = LB.check(good(desire_evidence=["40s: she says it"]), secs=15)
        self.assertTrue(any("after the Reel ends" in w for w in why), why)

    def test_an_off_list_desire_is_refused(self):
        _, why = LB.check(good(desire="girlfriend_warmth"))
        self.assertTrue(any("desire" in w for w in why), why)

    def test_new_desire_needs_a_plain_name_and_what_differs(self):
        _, why = LB.check(good(desire="new"))
        self.assertTrue(any("desire_new" in w for w in why), why)
        lab, why = LB.check(good(
            desire="new",
            viewer_feeling="he feels like the secret exception she risks getting caught for",
            desire_new={
                "name": "Being her secret risky exception",
                "differs": "it is about forbidden secret thrill, distinct from jealous competition or dirty talk",
                "hwiw": "boring predictable dating with zero thrill",
            },
        ))
        self.assertEqual(why, [])
        self.assertTrue(lab["desire"].startswith("other:"))
        self.assertEqual(lab["desire_new"]["name"], "Being her secret risky exception")
        self.assertEqual(lab["desire_new"]["hwiw"], "boring predictable dating with zero thrill")
        self.assertEqual(lab["viewer_feeling"], "he feels like the secret exception she risks getting caught for")

    def test_she_surface_action_and_slop_new_names_are_refused(self):
        for bad in ("She gets caught by her boyfriend", "Uninhibited sexual candour", "Sigma"):
            _, why = LB.check(good(desire="new", desire_new={
                "name": bad, "differs": "it is about being caught, no flirting with the viewer at all"}))
            self.assertTrue(any("what the male viewer FEELS" in w for w in why), (bad, why))

    def test_self_born_approved_desire_is_live_and_passes_check(self):
        td = Path(tempfile.mkdtemp())
        (td / "desire_map.json").write_text(json.dumps({
            "desires": [{
                "key": "other:secret_risky_exception",
                "name": "Secret risky exception",
                "sells": "Escapes boring predictable dating — the rush of being her secret.",
                "status": "approved",
            }]
        }), encoding="utf-8")
        (td / "desire_names.json").write_text(json.dumps({
            "other:secret_risky_exception": {
                "name": "Being her secret risky exception",
                "sells": "Escapes boring predictable dating — the rush of being her secret.",
                "by": "bot",
            }
        }), encoding="utf-8")
        with mock.patch.object(LB, "STATE", td):
            dl = LB.live_desires()
            self.assertIn("other:secret_risky_exception", dl)
            self.assertEqual(LB.desire_name("other:secret_risky_exception"), "Being her secret risky exception")
            lab, why = LB.check(good(desire="other:secret_risky_exception"))
            self.assertEqual(why, [])
            self.assertEqual(lab["desire"], "other:secret_risky_exception")

    def test_unsure_is_allowed_and_carries_why(self):
        lab, why = LB.check(good(desire="unsure", desire_evidence=["3s: two signals, she flirts and also asks him to choose"]))
        self.assertEqual(why, [])
        self.assertEqual(lab["desire"], "unsure")

    def test_an_off_list_format_is_refused(self):
        _, why = LB.check(good(format="car"))
        self.assertTrue(any("format" in w for w in why), why)

    def test_the_labeller_never_picks_a_vertical(self):
        for k in ("vertical", "cluster_guess"):
            _, why = LB.check(good(**{k: "V-1"}))
            self.assertTrue(any("computed by code" in w for w in why), (k, why))

    def test_language_is_a_label_not_a_filter(self):
        lab, why = LB.check(good(language="es", us_cues=[]))
        self.assertEqual(why, [])
        self.assertEqual(lab["language"], "es")


class Save(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        (self.dir / "reel_labels.json").write_text(json.dumps({"labels": {"OLD1": {"format": "mirror", "v": 3}}}))
        self.p = [mock.patch.object(LB, "STATE", self.dir), mock.patch.object(LB, "live", lambda: False),
                  mock.patch.object(LB, "_verticals", lambda: V1), mock.patch.object(LB, "_secs", lambda code: 15.0),
                  mock.patch.object(LB, "_music", lambda code, st: {"kind": "original"})]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()

    def test_only_the_labeller_saves(self):
        with self.assertRaises(LB.Refused):
            LB.save("DgAQ1l_lJZH", good(), by="mcp:x", request_id="market-1")

    def test_a_refused_save_writes_nothing(self):
        with self.assertRaises(LB.Refused):
            LB.save("DgAQ1l_lJZH", good(desire_evidence=[]), by="mcp:x", request_id="labeller-1")
        self.assertFalse((self.dir / "label_shadow.json").exists())

    def test_vertical_is_format_times_desire_computed_by_code(self):
        r = LB.save("DgAQ1l_lJZH", good(), by="mcp:x", request_id="labeller-1", now=NOW)
        self.assertEqual(r["vertical"], "V-1")
        r = LB.save("DgAQ1l_lJZX", good(format="skit"), by="mcp:x", request_id="labeller-2", now=NOW)
        self.assertEqual(r["vertical"], "open:skit|uninhibited_sexual_candour")
        r = LB.save("DgAQ1l_lJZY", good(desire="unsure"), by="mcp:x", request_id="labeller-3", now=NOW)
        self.assertEqual(r["vertical"], "unsorted")   # unsure never counts toward a pile

    def test_shadow_mode_never_touches_the_live_store(self):
        before = (self.dir / "reel_labels.json").read_text()
        LB.save("DgAQ1l_lJZH", good(), by="mcp:x", request_id="labeller-1", now=NOW)
        self.assertEqual((self.dir / "reel_labels.json").read_text(), before)
        sh = json.loads((self.dir / "label_shadow.json").read_text())
        self.assertEqual(sh["labels"]["DgAQ1l_lJZH"]["lv"], LB.LV)

    def test_a_new_desire_is_queued_for_the_market_merge(self):
        LB.save("DgAQ1l_lJZH", good(desire="new", desire_new={"name": "Being her secret risky exception",
                                                              "differs": "it is about forbidden secret thrill, distinct from flirting"}),
                by="mcp:x", request_id="labeller-1", now=NOW)
        q = json.loads((self.dir / "label_new_desires.json").read_text())
        row = next(iter(q["desires"].values()))
        self.assertEqual(row["codes"], ["DgAQ1l_lJZH"])
        self.assertEqual(row["state"], "waits_merge")

    def test_old_readers_keep_their_fields(self):
        LB.save("DgAQ1l_lJZH", good(), by="mcp:x", request_id="labeller-1", now=NOW)
        lab = json.loads((self.dir / "label_shadow.json").read_text())["labels"]["DgAQ1l_lJZH"]
        self.assertEqual(lab["format"], "talking_to_camera")          # format_level.assign reads this
        self.assertEqual(lab["transcript"], good()["words"])           # the words come from the agent's listening, not Whisper
        self.assertEqual(lab["v"], 3)                                  # the old timer's todo() skips it
        self.assertEqual(lab["read"], "video")                         # the old re-read skips it
        self.assertEqual(lab["new_pattern"]["central_action"], good()["what_happens"]["central_action"])


class Sorter(unittest.TestCase):
    def test_assign_uses_format_and_desire_never_a_labeller_pick(self):
        lab = {"lv": LB.LV, "format": "pov_skit", "format_closed": "skit", "desire": "uninhibited_sexual_candour",
               "cluster_guess": "V-1"}
        self.assertEqual(V.assign(lab, "X", V1), "open:skit|uninhibited_sexual_candour")
        lab.update(format="talking_to_camera", format_closed="talking")
        self.assertEqual(V.assign(lab, "X", V1), "V-1")

    def test_unsure_does_not_pile(self):
        lab = {"lv": LB.LV, "format": "talking_to_camera", "format_closed": "talking", "desire": "unsure"}
        self.assertEqual(V.assign(lab, "X", V1), "unsorted")
        lab.update(desire="uninhibited_sexual_candour", format_closed="unsure", format="other")
        self.assertEqual(V.assign(lab, "X", V1), "unsorted")

    def test_a_proposed_format_piles_as_open_ground(self):
        lab = {"lv": LB.LV, "format": "other", "format_closed": "outfit", "desire": "shows_more_of_her_body"}
        self.assertEqual(V.assign(lab, "X", V1), "open:outfit|shows_more_of_her_body")

    def test_the_sorter_never_overwrites_a_label(self):
        labels = {f"A{i}": {"lv": LB.LV, "format": "pov_skit", "format_closed": "skit", "desire": "funny_relatable_girl"} for i in range(4)}
        before = copy.deepcopy(labels)
        d = tempfile.mkdtemp()
        with mock.patch.object(V, "mode", lambda: "verticals"), mock.patch.object(V, "verticals", lambda: V1), \
                mock.patch.object(V, "finish_on", lambda name: False), \
                mock.patch.object(V, "volume", lambda codes, inp, now, extra_rows=None: {
                    "all": len(codes), "usable": 0, "creators": 1, "creators_all": 1, "weeks": [0, 0, 0, 0], "test_gate": False,
                    "test_miss": ["x"], "good": False, "good_target": 80}):
            V.sweep_piles(labels, {"reels": {c: {"creator": "@a"} for c in labels}}, NOW, state_dir=d)
        self.assertEqual(labels, before)
        self.assertEqual(sorted(os.listdir(d)), sorted(x for x in os.listdir(d) if x.startswith(("verticals", ".verticals"))))

    def test_the_birth_gate_counts_reels_and_creators(self):
        inp = {"reels": {"A": {"creator": "@one"}, "B": {"creator": "@one"}, "C": {"creator": "@two"}}, "recs": {}}
        with mock.patch.object(V, "_usable", lambda code, inp: True):
            vol = V.volume(["A", "B", "C"], inp, NOW)
        self.assertEqual((vol["all"], vol["usable"], vol["creators"], vol["creators_all"]), (3, 3, 2, 2))
        with mock.patch.object(V, "_usable", lambda code, inp: code != "C"):
            vol = V.volume(["A", "B", "C"], inp, NOW)
        self.assertEqual((vol["usable"], vol["creators"], vol["creators_all"]), (2, 1, 2))


class Names(unittest.TestCase):
    def test_v1_display_name_is_a_plain_description(self):
        self.assertEqual(V.display_name("V-1", V1), "Talking to camera · Dirty talk with zero judgment")

    def test_every_desire_name_describes_male_latent_condition(self):
        self.assertEqual(len(LB.DESIRES), 6)
        self.assertIs(LB.SEED_DESIRES, LB.DESIRES)
        for k, d in LB.DESIRES.items():
            self.assertFalse(d["name"].lower().startswith("she "), d["name"])
            for f in ("why", "signal", "not_this"):
                self.assertTrue(d[f], (k, f))


class Score(unittest.TestCase):
    def test_per_field_with_counts_and_unsure_apart(self):
        rows = [{"kind": "label", "code": f"C{i}", "format": "talking", "desire_group": "uninhibited_sexual_candour",
                 "place": "car", "by": "Vincent", "at": "2026-12-03T00:00:00Z", "sheet": LB.SHEET_ID} for i in range(10)]
        rows[9]["desire_group"] = "unsure"
        labels = {f"C{i}": {"lv": LB.LV, "format_closed": "talking", "desire": "uninhibited_sexual_candour", "place": "car"}
                  for i in range(10)}
        labels["C0"]["desire"] = "funny_relatable_girl"
        sc = LB.score(labels, rows, min_n=5)
        self.assertEqual((sc["fields"]["format"]["agree"], sc["fields"]["format"]["n"]), (10, 10))
        self.assertEqual((sc["fields"]["desire"]["agree"], sc["fields"]["desire"]["n"]), (8, 9))
        self.assertEqual(sc["fields"]["desire"]["his_unsure"], 1)
        self.assertEqual(sc["disagree"]["desire"][0]["code"], "C0")

    def test_bot_rows_never_count(self):
        rows = [{"kind": "label", "code": "C1", "format": "talking", "desire_group": "uninhibited_sexual_candour", "by": "Vincent",
                 "request_id": "labeller-1", "sheet": LB.SHEET_ID}]
        sc = LB.score({"C1": {"lv": LB.LV, "format_closed": "talking", "desire": "uninhibited_sexual_candour"}}, rows, min_n=1)
        self.assertEqual(sc["fields"]["format"]["n"], 0)


if __name__ == "__main__":
    unittest.main()
