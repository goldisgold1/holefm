"""poscards-1122 Task 13: the carousel lane. Same rulebook, one card per creator; carousel clusters work like Reel clusters:
(a) every scraped source carousel gets an automatic cluster label (core/carousel_labels.py, state/carousel_labels.json, the Reel
    labels' fit bar, failed-read retry, the stored slides are the frames and the proof);
(b) new carousel clusters are created automatically (same label_clusters logic: duplicate check, Gemini check, second blind reader,
    the promoted rule, 30 days provisional, Undo = retired);
(c) PC.clusters() rows carry a lane, the card cluster block shows both lanes, the drill filters by lane;
(d) Elle's send on Sourcing -> Carousels is pre-filled with the auto label (she can change it).
The guard stays: a CC id is never a Reel source cluster (cc-not-reel-1111).
Pure: temp dirs and stubs only, never the live stores.   Run: sudo -u admin python3 tests/test_carousel_lane_1122.py"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
TMP = Path(tempfile.mkdtemp(prefix="carlane-"))
for k, sub in (("CL_STATE_DIR", "cl"), ("CP_STATE_DIR", "cp"), ("CSG_STATE_DIR", "csg"), ("CSG_MEDIA_DIR", "media"),
               ("PROOF_FRAMES_ROOT", "frames"), ("LABEL_CLUSTERS_STATE_DIR", "lc")):
    os.environ[k] = str(TMP / sub)
    (TMP / sub).mkdir(parents=True, exist_ok=True)
os.environ["POSITIONING_VALUES_FILE"] = str(TMP / "pv" / "positioning_values.json")
(TMP / "pv").mkdir(exist_ok=True)

import source_supply as SS  # noqa: E402
import verticals as _BG_VT  # noqa: E402
import upstream_switches as _BG_US  # noqa: E402
# BIRTHGATE Nov 30: this suite tests the duplicate / format / lane mechanics of a birth and was written before the Nov 30 bind
# (R-CLUSTER-BIRTH gate + 5 / 3 floor). It is pinned to the pre-bind mode here; the birth gate itself is proved in
# tests/test_verticals_1130 (V1-V15).
_BG_SAVED = (_BG_VT.MODE_HOOK, _BG_US.birth_bar, _BG_US.on)


def setUpModule():   # BIRTHGATE: pinned only while THIS module's tests run (no leak into other suites in one process)
    _BG_VT.MODE_HOOK = lambda: None
    _BG_US.birth_bar = lambda default: tuple(default)


import loops_desire_source as LDS  # noqa: E402
import positioning_codebook as PC  # noqa: E402
import positioning_card as PCARD  # noqa: E402
import market_poscards as MPC  # noqa: E402
import carousel_plan as CP  # noqa: E402
import carousel_sourcing as CSG  # noqa: E402
import carousel_labels as CL  # noqa: E402
import proof_frames as PF  # noqa: E402
import positioning_values as PV  # noqa: E402

NOW = datetime(2026, 11, 22, 12, tzinfo=timezone.utc)


def _row(cid, name, fmt, desc, status):
    return {"cluster_id": cid, "name": name, "format": fmt, "description": desc, "status": status}


# the six registry rows of Nov 22 (state/carousel_clusters.json)
REG = {"CC1": _row("CC1", "Selfie dumps", "selfie_dumps", "Several casual phone selfies of her in one post, everyday settings.", "proposed"),
       "CC2": _row("CC2", "Mirror selfies", "mirror_selfies", "Mirror shots on her phone: outfit, room, gym or lift mirror.", "proposed"),
       "CC3": _row("CC3", "Photo dumps", "photo_dumps", "A mixed 'week in photos' set: her, places, small moments.", "proposed"),
       "CC4": _row("CC4", "Multi-photo dumps (4-7 slides)", "multi_photo_dumps", "score = 50 x mean x (1.45,1.39,1.14,1.12 = 1.28); the 4 best posts in the scrape, all 4-7 slides", "confirmed"),
       "CC5": _row("CC5", "Short sets (2-3 slides)", "short_sets", "score = 50 x mean x (1.11,1.00 = 1.06); 2 creators; views 0 = IG did not show them", "confirmed"),
       "CC6": _row("CC6", "Single photo posts", "single_photo", "score = 50 x mean x (1.00,0.57,0.42 = 0.66); weakest format in the scrape", "confirmed")}


class Lane(unittest.TestCase):
    def test_cc_ids_are_never_reel_source_clusters(self):          # cc-not-reel-1111 must hold
        with mock.patch.object(SS.CC, "_read", return_value={"clusters": {"C5": {}, "CC4": {}, "cc6": {}, "NC9": {}}}):
            self.assertEqual(set(SS.config()), {"C5", "NC9"})
        out = LDS.source_needs([{"cluster_id": "CC4", "account": "a"}, {"cluster_id": "C5", "account": "a"}], [{"cluster_id": "CC5", "account": "a"}],
                               {"C5": {"usable": 1}}, {"sources_per_reel": 1, "source_need_weeks": 1, "stage_a_reels": 6})
        self.assertEqual(set(out), {"C5"})

    def test_reel_lane_block_never_lists_a_cc_id(self):
        reels = [{"code": f"R{i}aaaa"} for i in range(3)]
        out = PCARD.cluster_block(reels, {}, lambda c, l: "CC4", {"CC4", "C5"}, 3, 3)
        self.assertEqual(out, [])

    def test_card_shows_both_lanes(self):
        reels = [{"code": f"R{i}aaaa"} for i in range(3)]
        cars = [{"code": f"K{i}aaaa", "cluster": "CC4"} for i in range(3)] + [{"code": "K9aaaa", "cluster": "CC5"}]
        out = PCARD.cluster_block(reels, {}, lambda c, l: "C5", {"C5", "CC4", "CC5"}, 3, 3, carousels=cars)
        self.assertEqual([(r["id"], r["lane"], r["n"]) for r in out], [("C5", "reel", 3), ("CC4", "carousel", 3)])
        self.assertEqual(out[1]["posts"], ["K0aaaa", "K1aaaa", "K2aaaa"])

    def test_carousel_lane_refuses_a_reel_id(self):
        cars = [{"code": f"K{i}aaaa", "cluster": "C5"} for i in range(3)]
        self.assertEqual(PCARD.cluster_block([], {}, lambda c, l: None, {"C5"}, 3, 3, carousels=cars), [])

    def test_codebook_clusters_carry_a_lane(self):
        out = PC.clusters_pure([{"id": "C5", "name": "x"}], {"CC4": {"cluster_id": "CC4", "name": "Multi photo dumps", "format": "multi_photo_dumps", "description": "d", "status": "confirmed"},
                                                            "CC9": {"cluster_id": "CC9", "status": "retired"}})
        self.assertEqual({v["lane"] for v in out.values()}, {"reel", "carousel"})
        self.assertNotIn("CC9", out)
        self.assertEqual(out["CC4"]["dna"], {"situation": "d", "central_action": "multi_photo_dumps"})

    def test_format_rule_is_reel_lane_only(self):
        self.assertIsNone(CP.cc_dup_check_pure({"name": "Car selfies", "format": "car_selfies", "description": "Selfies taken in a parked car", "codes": ["a", "b", "c"]}, REG, [])["dup_of"])
        self.assertIn("format", PC.render_md(PC.load(), {}).split("## Rules", 1)[1])

    def test_cc_duplicate_by_words_and_by_overlap(self):
        self.assertEqual(CP.cc_dup_check_pure({"name": "Mirror selfie shots", "format": "mirror_selfies", "description": "Mirror shots on her phone", "codes": ["a", "b", "c"]}, REG, [])["dup_of"], "CC2")
        scored = [{"code": "a", "cluster": "CC4"}, {"code": "b", "cluster": "CC4"}]
        self.assertEqual(CP.cc_dup_check_pure({"name": "Beach sets", "format": "beach_sets", "description": "Beach day pictures", "codes": ["a", "b", "c"]}, REG, scored)["dup_of"], "CC4")

    def test_retired_cluster_is_no_duplicate(self):
        reg = {"CC2": dict(REG["CC2"], status="retired")}
        self.assertIsNone(CP.cc_dup_check_pure({"name": "Mirror selfies", "format": "mirror_selfies", "description": "Mirror shots on her phone", "codes": ["a"]}, reg, [])["dup_of"])

    def test_drill_filters_by_lane(self):
        cards = {"amy": {"v": 2, "group_key": "g", "persona": {"value": "glamour"}, "face_body": {"face": {"value": "soft"}, "build": {"value": "curvy"}},
                         "clusters": [{"id": "C5", "lane": "reel", "reels": ["a", "b", "c"], "n": 3}, {"id": "CC4", "lane": "carousel", "posts": ["k", "l", "m"], "n": 3}],
                         "checks": {"counted": True}, "gate_open": True}}
        rows = MPC.drill_cell(cards, {}, {}, lambda *_: None, "glamour", "soft · curvy", "g", lambda h, x: [], {}, lane="carousel")
        self.assertEqual([(r["cluster"], r["lane"], r["n"]) for r in rows], [("CC4", "carousel", 3)])
        rows = MPC.drill_cell(cards, {}, {}, lambda *_: None, "glamour", "soft · curvy", "g", lambda h, x: [], {})
        self.assertEqual({r["cluster"] for r in rows}, {"C5", "CC4"})

    def test_drill_cluster_lists_carousels_with_stored_slides(self):
        cars = {"K1aaaa": {"code": "K1aaaa", "creator": "amy", "likes": 900, "x": 3.2, "url": "u1"},
                "K2aaaa": {"code": "K2aaaa", "creator": "amy", "likes": 10, "x": 1.0, "url": "u2"},
                "K3aaaa": {"code": "K3aaaa", "creator": "bea", "likes": 50, "x": 1.0, "url": "u3"}}
        d = MPC.drill_cluster("CC4", {}, {}, {}, lambda *_: None, lambda h, c: [], {}, PC.load(), cars=cars,
                              ctruth=lambda code: "CC4" if code != "K3aaaa" else "CC5", slides_of=lambda h, c: [1, 2] if c == "K1aaaa" else [])
        self.assertEqual((d["lane"], [r["code"] for r in d["reels"]]), ("carousel", ["K1aaaa", "K2aaaa"]))
        self.assertEqual((d["reels"][0]["img"], d["reels"][0]["outlier"], d["no_frame"]), ("/frames/amy/K1aaaa_s1.jpg", True, 1))

    def test_api_drill_lane_param(self):
        f = {"drill": {"cells": {"g|glamour|soft · curvy": [{"cluster": "C5", "lane": "reel"}, {"cluster": "CC4", "lane": "carousel"}]}}}
        out, code = MPC.api_get("/api/market/v1/drill", {"desire": ["g"], "persona": ["glamour"], "look": ["soft · curvy"], "lane": ["carousel"]}, f)
        self.assertEqual((code, [r["cluster"] for r in out["rows"]]), (200, ["CC4"]))

    def test_proof_slide_ids(self):
        self.assertEqual(PF.parse("car:K1aaaa#2"), {"surface": "grid", "code": "K1aaaa", "n": 2, "kind": "car"})
        self.assertFalse(PF.resolves("amy", "car:K1aaaa#2"))
        PF.store_slides("amy", "K1aaaa", [(2, b"\xff\xd8 jpeg bytes")])
        self.assertTrue(PF.resolves("amy", "car:K1aaaa#2"))
        self.assertEqual(PF.evidence_url("amy", "car:K1aaaa#2"), "/frames/amy/K1aaaa_s2.jpg")
        PF.store_slides("amy", "K1aaaa", [(2, b"other")])                       # never overwritten
        self.assertEqual((TMP / "frames" / "amy" / "frames" / "K1aaaa_s2.jpg").read_bytes(), b"\xff\xd8 jpeg bytes")


# ------------------------------------------------------------------ (a) automatic carousel labels
V = {"clusters": [{"id": "CC4", "name": "Multi-photo dumps", "format": "multi_photo_dumps", "description": "4-7 slides of her"}]}
SETTINGS = {"label_model": "m", "label_price_in_per_m": 0.25, "label_price_out_per_m": 1.5, "label_spend_cap_usd_day": 1.0,
            "label_max_per_run": 6, "label_max_per_day": 300, "label_max_age_days": 60}


def answer(cid="CC4", fit=82, matched=("situation", "central_action")):
    return {"format": "mirror_selfies", "cluster_guess": cid, "cluster_fits": [{"id": "CC4", "fit": fit, "matched": list(matched)}],
            "new_pattern": {"name": "Gym mirror sets", "key": "gym_mirror_sets", "situation": "gym mirror", "central_action": "several mirror selfies"},
            "slides_seen": ["1: her in the gym mirror"], "on_slide_text": [], "us_cues": [], "confidence": 0.8}


class Labels(unittest.TestCase):
    def test_pick_needs_the_fit_bar_and_both_parts(self):
        self.assertEqual(CL.clean(answer(), V)["cluster_guess"], "CC4")
        self.assertEqual(CL.clean(answer(fit=65), V)["cluster_guess"], "new")
        self.assertEqual(CL.clean(answer(matched=("situation",)), V)["cluster_guess"], "new")
        lab = CL.clean(answer(fit=50), V)
        self.assertEqual((lab["new_pattern"]["key"], lab["format"], lab["v"]), ("gym_mirror_sets", "mirror_selfies", CL.LABEL_V))

    def test_failed_reads_retry_like_reel_labels(self):
        d = {"labels": {"A": {"error": "RuntimeError: Gemini 402: Your prepayment credits are depleted", "tries": 3},
                        "B": {"error": "RuntimeError: bad image", "tries": 3}}}
        out = CL.retry_failed_pure(d)
        self.assertEqual((d["labels"]["A"]["tries"], d["labels"]["B"]["tries"], out["reset"]), (0, 3, 1))

    def _world(self):
        media, posts = {}, {}
        for i, h in enumerate(("amy", "amy", "bea", "cat")):
            code = f"K{i}bbbbb"
            dd = TMP / "media" / f"{h}_{code}"
            dd.mkdir(parents=True, exist_ok=True)
            sl = []
            for n in (1, 2, 3):
                f = dd / f"slide_{n:02d}.jpg"
                f.write_bytes(b"\xff\xd8 slide %d" % n)
                sl.append({"n": n, "file": str(f), "thumb": str(f)})
            media[code] = {"slides": sl, "want": 3}
            posts[code] = {"code": code, "kind": "carousel", "creator": h, "slides": 3, "posted_at": (NOW - timedelta(days=i + 1)).isoformat(),
                           "caption": "x", "url": f"https://www.instagram.com/p/{code}/"}
        posts["K9photo"] = {"code": "K9photo", "kind": "photo", "creator": "amy", "posted_at": NOW.isoformat()}
        posts["K8noslides"] = {"code": "K8noslides", "kind": "carousel", "creator": "amy", "slides": 4, "posted_at": NOW.isoformat()}
        posts["K7old"] = dict(posts["K0bbbbb"], code="K7old", posted_at=(NOW - timedelta(days=200)).isoformat())
        media["K7old"] = media["K0bbbbb"]
        return posts, media

    def test_todo_only_carousels_with_stored_slides_in_age(self):
        posts, media = self._world()
        rows = CL.todo(posts, {"labels": {"K1bbbbb": {"error": "RuntimeError: bad image", "tries": 3, "at": "2026-11-01T00:00:00Z"}}},
                       media, {"amy", "bea"}, SETTINGS, NOW, queued={"K2bbbbb"})
        self.assertEqual([c for c, _ in rows], ["K2bbbbb", "K0bbbbb"])      # Elle's sends first; K1 out of tries; cat not watched

    def test_tick_labels_from_slides_keeps_proof_and_shares_the_spend_cap(self):
        posts, media = self._world()
        calls = []

        def gem(text, images):
            calls.append(len(images))
            return json.dumps(answer()), {"promptTokenCount": 1000, "candidatesTokenCount": 200}
        CL.GEMINI_HOOK = gem
        try:
            with mock.patch.object(CL, "_settings", return_value=SETTINGS), mock.patch.object(CL, "_reel_spend", return_value=(0.0, 0)), \
                    mock.patch.object(CL, "_registry", return_value={"clusters": REG}):
                out = CL.tick(now=NOW, posts=posts, media=media, live={"amy", "bea", "cat"}, queued=set(), fetch=False)
                self.assertEqual(len(out["labeled"]), 4)
                self.assertEqual(calls, [3, 3, 3, 3])
                d = CL.load()
                self.assertEqual(d["labels"]["K0bbbbb"]["cluster_guess"], "CC4")
                self.assertGreater(d["spend"][CL._day(NOW)], 0)
                self.assertEqual(PF.have_slides("amy", "K0bbbbb"), [1, 2, 3])             # the slides are the proof frames
                with mock.patch.object(CL, "_reel_spend", return_value=(1.0, 10)):          # the Reel labels used the $1 day
                    for code in list(d["labels"]):
                        d["labels"].pop(code)
                    CL._save(d)
                    out = CL.tick(now=NOW, posts=posts, media=media, live={"amy"}, queued=set(), fetch=False)
                    self.assertIn("spend cap", out["skipped"])
                    self.assertEqual(out["labeled"], [])
        finally:
            CL.GEMINI_HOOK = None

    def test_truth_analyst_wins_and_only_confirmed_clusters(self):
        labels = {"K1": {"v": CL.LABEL_V, "cluster_guess": "CC4"}, "K2": {"v": CL.LABEL_V, "cluster_guess": "CC1"}, "K3": {"v": CL.LABEL_V, "cluster_guess": "CC4"}}
        items = {"K3": {"status": "pass", "review": {"verdict": "pass", "cluster": "CC5"}}}
        t = CL.truth_map(labels, items, REG)
        self.assertEqual((t.get("K1"), t.get("K2"), t.get("K3")), ("CC4", None, "CC5"))


# ------------------------------------------------------------------ (b) new carousel clusters
def new_labels():
    out = {}
    for i, h in enumerate(("amy", "amy", "bea")):
        out[f"N{i}ccccc"] = {"v": CL.LABEL_V, "cluster_guess": "new", "cluster_fits": [],
                              "new_pattern": {"key": "car_selfies", "name": "Car selfies", "situation": "parked car",
                                              "central_action": "several selfies in the front seat", "format": "car_selfies"}}
    return out


POSTS_NEW = {f"N{i}ccccc": {"code": f"N{i}ccccc", "kind": "carousel", "creator": h, "url": f"https://www.instagram.com/p/N{i}ccccc/"}
             for i, h in enumerate(("amy", "amy", "bea"))}


class NewClusters(unittest.TestCase):
    def setUp(self):
        for f in (CL.STORE, CP.CLUSTERS, Path(os.environ["POSITIONING_VALUES_FILE"])):
            try:
                f.unlink()
            except FileNotFoundError:
                pass
        reg = CP._empty_reg()
        reg.update(clusters=json.loads(json.dumps(REG)), next=7, seeded="x")
        CP._dump(CP.CLUSTERS, reg)
        CL.CONFIRM_HOOK = lambda prompt: {"same_as": "none", "name": "Car selfies", "format": "car_selfies",
                                          "description": "Several selfies in a parked car, front seat"}

    def tearDown(self):
        CL.CONFIRM_HOOK = CL.SECOND_READ_HOOK = CL.AUTO_ON_HOOK = None

    def test_waits_for_the_second_reader_then_for_the_rule(self):
        out = CL.run_clusters(now=NOW, labels=new_labels(), posts=POSTS_NEW)
        self.assertEqual((out["ready"], out["waiting_second_read"], out["created"]), (1, ["car_selfies"], []))
        CL.SECOND_READ_HOOK = lambda key, cand, ans: {"same_as": "none", "by": "analyst"}
        CL.AUTO_ON_HOOK = lambda: False
        out = CL.run_clusters(now=NOW, labels=new_labels(), posts=POSTS_NEW)
        self.assertEqual((out["ready_waiting_rule"], out["created"]), (["car_selfies"], []))
        self.assertNotIn("CC7", CP.load_registry()["clusters"])

    def test_creates_provisional_with_digest_line_and_undo_retires_it(self):
        CL.SECOND_READ_HOOK = lambda key, cand, ans: {"same_as": "none", "by": "analyst"}
        CL.AUTO_ON_HOOK = lambda: True
        out = CL.run_clusters(now=NOW, labels=new_labels(), posts=POSTS_NEW)
        self.assertEqual([c["id"] for c in out["created"]], ["CC7"])
        row = CP.load_registry()["clusters"]["CC7"]
        self.assertEqual((row["status"], row["state"], row["provisional_until"][:10], row["format"]), ("confirmed", "provisional", "2026-12-22", "car_selfies"))
        self.assertEqual(len(row["source_carousels"]), 3)
        ev = [e for e in PV.load_store()["events"] if e["value"] == "CC7"]
        self.assertEqual((len(ev), ev[0]["kind"], ev[0]["dim"]), (1, "added", "cluster"))
        self.assertEqual(CL.run_clusters(now=NOW, labels=new_labels(), posts=POSTS_NEW)["created"], [])   # once only
        with mock.patch.object(PV, "LIVE", True):
            PV.undo(ev[0]["id"], "Vincent", now=NOW)
        row = CP.load_registry()["clusters"]["CC7"]
        self.assertEqual((row["status"], row["state"]), ("retired", "rolled_back"))

    def test_duplicate_or_second_reader_naming_a_cluster_creates_nothing(self):
        CL.CONFIRM_HOOK = lambda prompt: {"same_as": "CC2", "name": "x", "format": "x", "description": "x"}
        out = CL.run_clusters(now=NOW, labels=new_labels(), posts=POSTS_NEW)
        self.assertEqual((out["same_as"][0]["id"], out["created"]), ("CC2", []))
        self.assertEqual(CL.load()["clusters"]["decided"]["car_selfies"]["id"], "CC2")

    def test_promote_after_30_days(self):
        CL.SECOND_READ_HOOK = lambda key, cand, ans: {"same_as": "none", "by": "analyst"}
        CL.AUTO_ON_HOOK = lambda: True
        CL.run_clusters(now=NOW, labels=new_labels(), posts=POSTS_NEW)
        self.assertEqual(CP.cc_due_promotions(CP.load_registry(), NOW + timedelta(days=29)), [])
        self.assertEqual(CP.cc_due_promotions(CP.load_registry(), NOW + timedelta(days=31)), ["CC7"])
        CP.cc_set_state("CC7", promote=True, now=NOW + timedelta(days=31), who="test")
        self.assertEqual(CP.load_registry()["clusters"]["CC7"]["state"], "live")

    def test_strategist_proposal_that_duplicates_is_refused(self):
        reg = CP.load_registry()
        cmds = CP.parse("CLUSTER_PROPOSE name='Mirror selfie shots' format=mirror_selfies | Mirror shots on her phone")
        with self.assertRaisesRegex(CP.Refused, "CC2"):
            CP.apply(CP._empty(), reg, "strategist", cmds, NOW, "")


# ------------------------------------------------------------------ (d) Elle's send pre-filled
class Send(unittest.TestCase):
    POST = {"code": "Kauto1", "kind": "carousel", "creator": "amy", "slides": 4, "posted_at": NOW.isoformat(), "url": "https://www.instagram.com/p/Kauto1/"}

    def _send(self, **kw):
        with mock.patch.object(CSG, "_posts", return_value={"Kauto1": self.POST}), \
                mock.patch.object(CSG, "cc_list", return_value={k: {"name": v["name"], "status": v["status"]} for k, v in REG.items()}), \
                mock.patch.object(CSG, "ticked_accounts", return_value=None), mock.patch.object(CSG, "_ask_post_read", return_value=None), \
                mock.patch.object(CSG, "_kick"), mock.patch.object(CL, "auto_for", return_value={"id": "CC4", "name": "Multi-photo dumps", "fit": 82}), \
                mock.patch.object(CSG, "view_item", return_value={}):
            try:
                CSG.STORE.unlink()
            except FileNotFoundError:
                pass
            CSG.send("Kauto1", "Elle", now=NOW, **kw)
            return CSG.load()["items"]["Kauto1"]

    def test_send_without_a_pick_takes_the_auto_label(self):
        it = self._send()
        self.assertEqual((it["cluster"], it["auto_cluster"], it["cluster_from"]), ("CC4", "CC4", "auto"))

    def test_elle_can_change_it(self):
        it = self._send(cluster="CC5")
        self.assertEqual((it["cluster"], it["auto_cluster"], it["cluster_from"]), ("CC5", "CC4", "elle"))

    def test_the_page_rows_carry_the_auto_label(self):
        with mock.patch.object(CSG, "_posts", return_value={"Kauto1": self.POST}), mock.patch.object(CSG, "_live_creators", return_value={"amy"}), \
                mock.patch.object(CSG, "cc_list", return_value={}), mock.patch.object(CSG, "_cs") as cs, \
                mock.patch.object(CSG, "runway", return_value={}), \
                mock.patch.object(CL, "auto_map", return_value={"Kauto1": {"id": "CC4", "name": "Multi-photo dumps", "fit": 82}}):
            cs.return_value.summary.return_value = {}
            v = CSG.view({}, "Elle", now=NOW)
        self.assertEqual(v["carousels"][0]["auto_cluster"]["id"], "CC4")



def tearDownModule():   # BIRTHGATE: give the pinned functions back (other suites in the same process see the live mode)
    _BG_VT.MODE_HOOK, _BG_US.birth_bar, _BG_US.on = _BG_SAVED

if __name__ == "__main__":
    unittest.main()
