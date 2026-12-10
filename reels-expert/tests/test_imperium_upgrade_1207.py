"""Verification suite for imperium-upgrade-1207 (Components 2, 3, 4, 5 + Playbooks + Safety)."""
from __future__ import annotations

import json
import math
import os
import pathlib
import stat
import sys
import tempfile
import unittest

ROOT = pathlib.Path("/home/admin/reels-expert")
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))


class TestComponent2DesireMap(unittest.TestCase):
    def test_01_desire_names_populated_owner_approved(self):
        dn = json.loads((ROOT / "state" / "desire_names.json").read_text(encoding="utf-8"))
        expected = [
            "singled_out_a_personal_invitation_to_him",
            "adored_and_praised_girlfriend_warmth",
            "uninhibited_sexual_candour",
            "playful_double_meaning_tease",
            "accepted_by_a_stranger_she_says_yes",
            "chosen_by_a_woman_who_makes_the_first_move",
            "asks_viewer_to_choose_her",
            "makes_viewer_jealous",
            "lets_viewer_into_her_day",
            "other:outfit_rating_and_validation",
            "other:rejection_of_unwanted_pursuer",
        ]
        for k in expected:
            self.assertIn(k, dn, f"Missing desire name: {k}")
            self.assertIn(dn[k]["by"], ("owner-approved-1207", "Vincent-1209"))
            self.assertTrue(dn[k]["name"].strip())
            self.assertTrue(dn[k]["sells"].strip())

    def test_02_non_desire_reason_categories(self):
        import core.desire_map as DM

        self.assertEqual(DM.non_desire_reason("funny_relatable_girl"), "persona_trait")
        self.assertEqual(DM.non_desire_reason("other:shy_and_awkward"), "persona_trait")
        self.assertEqual(DM.non_desire_reason("shows_more_of_her_body"), "surface_action")
        self.assertEqual(DM.non_desire_reason("flexibility_and_physical_prowess"), "surface_action")
        self.assertEqual(DM.non_desire_reason("other:she_lip_syncs_to_pop_song"), "plot_or_filler")
        self.assertEqual(DM.non_desire_reason("other:she_asks_viewers_yes_or_no_on_getting_br"), "plot_or_filler")
        self.assertEqual(DM.non_desire_reason("other:group_of_friends_dancing"), "plot_or_filler")
        self.assertEqual(DM.non_desire_reason("other:unboxing_package"), "plot_or_filler")
        self.assertEqual(DM.non_desire_reason("travel_vlog_lifestyle_envy"), "plot_or_filler")
        self.assertIsNone(DM.non_desire_reason("adored_and_praised_girlfriend_warmth"))
        self.assertIsNone(DM.non_desire_reason("other:outfit_rating_and_validation"))

    def test_03_desire_map_contrarian_score_and_filtering_synthetic(self):
        import core.desire_map as DM

        with tempfile.TemporaryDirectory() as td:
            orig_state = DM.STATE
            orig_lh, orig_rh, orig_nh = DM.LABELS_HOOK, DM.REELS_HOOK, DM.NOW_HOOK
            try:
                DM.STATE = pathlib.Path(td)
                labels = {}
                reels = {}
                # 12 reels across 5 creators, 4 outliers (0.33) -> contrarian_pick True
                for i in range(12):
                    c = f"r_good_{i}"
                    labels[c] = {"desire": "adored_and_praised_girlfriend_warmth"}
                    reels[c] = {"creator": f"cr{i % 5}", "views": 10000, "x": 4.0 if i < 4 else 1.0}
                # 4 reels across 4 creators for junk other:she_lip_syncs_test -> must be filtered, NOT A30 approved
                for i in range(4):
                    c = f"r_junk_{i}"
                    labels[c] = {"desire": "other:she_lip_syncs_test"}
                    reels[c] = {"creator": f"jcr{i}", "views": 5000, "x": 5.0}
                DM.LABELS_HOOK = lambda: labels
                DM.REELS_HOOK = lambda: reels
                DM.NOW_HOOK = lambda: "2026-12-07T00:00:00Z"

                out = DM.build()
                dkeys = [d["key"] for d in out["desires"]]
                fkeys = [d["key"] for d in out["filtered_non_desires"]]
                self.assertIn("adored_and_praised_girlfriend_warmth", dkeys)
                self.assertNotIn("other:she_lip_syncs_test", dkeys)
                self.assertIn("other:she_lip_syncs_test", fkeys)

                good = out["desires"][0]
                expected_cs = round((0.33 * 100.0) / math.log(5), 2)
                self.assertEqual(good["contrarian_score"], expected_cs)
                self.assertTrue(good["contrarian_pick"])
                self.assertIn("demand", good)

                junk = out["filtered_non_desires"][0]
                self.assertEqual(junk["reason"], "plot_or_filler")
                self.assertEqual(junk["status"], "filtered_non_desire")
                self.assertNotIn("approved_by", junk)
            finally:
                DM.STATE = orig_state
                DM.LABELS_HOOK, DM.REELS_HOOK, DM.NOW_HOOK = orig_lh, orig_rh, orig_nh

    def test_04_live_desire_map_json_integrity(self):
        dm = json.loads((ROOT / "state" / "desire_map.json").read_text(encoding="utf-8"))
        self.assertIn("desires", dm)
        self.assertIn("filtered_non_desires", dm)
        self.assertGreater(len(dm["filtered_non_desires"]), 0)
        dkeys = {d["key"] for d in dm["desires"]}
        for bad in ("funny_relatable_girl", "shy_and_awkward", "shows_more_of_her_body"):
            self.assertNotIn(bad, dkeys)
        for d in dm["desires"]:
            self.assertIn("demand", d)
            self.assertIn("contrarian_score", d)
            self.assertIn("contrarian_pick", d)
            self.assertIn("truth_tier", d)
            self.assertIn("verification", d)
        dm_raw = (ROOT / "state" / "desire_map.json").read_text(encoding="utf-8")
        for forbidden in ("net_usd", "traced_net_usd", "guess_net_usd", "whales_200_plus", "total_credited_net_usd"):
            self.assertNotIn(forbidden, dm_raw, f"Dollar field leaked into 0644 desire_map.json: {forbidden}")

    def test_04b_merge_desire_and_cycle_guard(self):
        import core.desire_map as DM

        with tempfile.TemporaryDirectory() as td:
            tpath = pathlib.Path(td)
            orig_state = DM.STATE
            orig_lh, orig_rh, orig_nh = DM.LABELS_HOOK, DM.REELS_HOOK, DM.NOW_HOOK
            try:
                DM.STATE = tpath
                DM.NOW_HOOK = lambda: "2026-12-09T00:00:00Z"
                rec = DM.merge_desire("other:secret_crush_pick", "singled_out_a_personal_invitation_to_him", "same pull", by="market", state_dir=tpath)
                self.assertEqual(rec["into"], "singled_out_a_personal_invitation_to_him")
                with self.assertRaises(ValueError):
                    DM.merge_desire("other:secret_crush_pick", "other:secret_crush_pick", "self", state_dir=tpath)
                with self.assertRaises(ValueError):
                    DM.merge_desire("singled_out_a_personal_invitation_to_him", "other:secret_crush_pick", "cycle", state_dir=tpath)

                labels = {
                    "c1": {"desire": "other:secret_crush_pick"},
                    "c2": {"desire": "singled_out_a_personal_invitation_to_him"},
                }
                reels = {
                    "c1": {"creator": "a", "views": 2000, "x": 4.0},
                    "c2": {"creator": "b", "views": 3000, "x": 1.0},
                }
                DM.LABELS_HOOK = lambda: labels
                DM.REELS_HOOK = lambda: reels
                out = DM.build()
                by = {d["key"]: d for d in out["desires"]}
                self.assertIn("singled_out_a_personal_invitation_to_him", by)
                self.assertEqual(by["singled_out_a_personal_invitation_to_him"]["reels"], 2)
                self.assertNotIn("other:secret_crush_pick", by)
            finally:
                DM.STATE = orig_state
                DM.LABELS_HOOK, DM.REELS_HOOK, DM.NOW_HOOK = orig_lh, orig_rh, orig_nh

    def test_04c_truth_tier_ladder_and_zero_usd_leak(self):
        import core.desire_map as DM

        with tempfile.TemporaryDirectory() as td:
            tpath = pathlib.Path(td)
            orig_state = DM.STATE
            orig_lh, orig_rh, orig_nh = DM.LABELS_HOOK, DM.REELS_HOOK, DM.NOW_HOOK
            try:
                DM.STATE = tpath
                (tpath / "desire_money.json").write_text(json.dumps({
                    "by_desire": [{
                        "key": "singled_out_a_personal_invitation_to_him",
                        "posts": 5, "reach": 12000, "profile_visits": 420,
                        "traced_net_usd": 120.0, "guess_net_usd": 30.0,
                        "total_credited_net_usd": 150.0, "whales_200_plus": 0.0,
                        "verdict": "buyer_driver",
                    }]
                }), encoding="utf-8")
                labels, reels = {}, {}
                # 1) verified_real_buyer_desire
                labels["b1"] = {"desire": "singled_out_a_personal_invitation_to_him"}
                reels["b1"] = {"creator": "ca", "views": 5000, "x": 2.0}
                # 2) market_proven (16 reels, 4 creators, 0.25 outlier_rate)
                for i in range(16):
                    c = f"mp_{i}"
                    labels[c] = {"desire": "uninhibited_sexual_candour"}
                    reels[c] = {"creator": f"mc{i % 4}", "views": 1000, "x": 4.0 if i < 4 else 1.0}
                # 3) emerging (1 creator, other:)
                labels["e1"] = {"desire": "other:rare_new_feeling"}
                reels["e1"] = {"creator": "ec0", "views": 1000, "x": 1.0}
                DM.LABELS_HOOK = lambda: labels
                DM.REELS_HOOK = lambda: reels
                DM.NOW_HOOK = lambda: "2026-12-09T00:00:00Z"

                out = DM.build()
                by_d = {d["key"]: d for d in out["desires"]}
                by_e = {d["key"]: d for d in out["emerging"]}
                self.assertEqual(by_d["singled_out_a_personal_invitation_to_him"]["truth_tier"], "verified_real_buyer_desire")
                self.assertTrue(by_d["singled_out_a_personal_invitation_to_him"]["verification"]["own"]["has_verified_buyers"])
                self.assertEqual(by_d["uninhibited_sexual_candour"]["truth_tier"], "market_proven")
                self.assertEqual(by_e["other:rare_new_feeling"]["truth_tier"], "emerging")

                raw = (tpath / "desire_map.json").read_text(encoding="utf-8")
                for forbidden in ("net_usd", "traced_net_usd", "guess_net_usd", "whales_200_plus", "total_credited_net_usd"):
                    self.assertNotIn(forbidden, raw)
                mode = stat.S_IMODE(os.stat(tpath / "desire_map.json").st_mode)
                self.assertEqual(mode, 0o644)
            finally:
                DM.STATE = orig_state
                DM.LABELS_HOOK, DM.REELS_HOOK, DM.NOW_HOOK = orig_lh, orig_rh, orig_nh


class TestComponent3StimulusDNA(unittest.TestCase):
    def test_05_encode_genotype_determinism_and_normalization(self):
        import core.stimulus_dna as S

        # Pure 4-gene genotype (format, desire, us_scene, outfit); legacy heuristics arg accepted & ignored
        g1 = S.encode_genotype("Talking", "Adored_and_Praised_Girlfriend_Warmth", ["h1", "H06", "h01"], "US Bedroom", "Hoodie")
        g2 = S.encode_genotype("talking", "adored_and_praised_girlfriend_warmth", us_scene="us_bedroom", outfit="hoodie")
        self.assertEqual(g1["dna_id"], g2["dna_id"])
        self.assertEqual(set(g1["genes"].keys()), {"format", "desire", "us_scene", "outfit"})
        self.assertNotIn("heuristics", g1["genes"])
        self.assertTrue(g1["valid_genotype"])
        self.assertIn("scene:us_bedroom", g1["trait_summary"])
        self.assertIn("outfit:hoodie", g1["trait_summary"])

        g_missing = S.encode_genotype("talking", "")
        self.assertFalse(g_missing["valid_genotype"])

    def test_06_modification_level_all_five_tiers(self):
        import core.stimulus_dna as S

        self.assertEqual(S.modification_level(None, 3.0)["level"], "not_measured")
        self.assertEqual(S.modification_level(3.2, 3.0)["level"], "none_in_kpi")
        self.assertEqual(S.modification_level(2.4, 3.0)["level"], "slight")
        self.assertEqual(S.modification_level(2.0, 3.0)["level"], "moderate")
        self.assertEqual(S.modification_level(1.4, 3.0)["level"], "complete")
        for actual in (None, 3.2, 2.4, 2.0, 1.4):
            r = S.modification_level(actual, 3.0)
            self.assertIn("affinity", r)
            self.assertIn("action_rule", r)

    def test_07_check_regression_backtrack_and_min_reach(self):
        import core.stimulus_dna as S

        versions = [
            {"version": "POS-01", "reach": 5200, "pvr_pct": 3.4},
            {"version": "POS-02", "reach": 4100, "pvr_pct": 2.3, "changed_axis": "outfit_glam"},
            {"version": "POS-03", "reach": 900, "pvr_pct": 5.0, "changed_axis": "low_sample"},  # ignored < min_reach
        ]
        res = S.check_regression(versions, metric_key="pvr_pct", min_reach=3000)
        self.assertTrue(res["backtrack"])
        self.assertEqual(res["revert_to"], "POS-01")
        self.assertEqual(res["regressed_from"], "POS-02")
        self.assertAlmostEqual(res["delta"], -1.1, places=3)
        self.assertEqual(res["forbid_axis"], "outfit_glam")
        self.assertEqual(res["rule"], "Iterative Darwinian Step 4.6")

    def test_08_check_regression_no_backtrack_when_improving(self):
        import core.stimulus_dna as S

        versions = [
            {"version": "POS-01", "reach": 4000, "pvr_pct": 2.1},
            {"version": "POS-02", "reach": 4500, "pvr_pct": 3.0, "changed_axis": "us_scene"},
        ]
        res = S.check_regression(versions, metric_key="pvr_pct", min_reach=3000)
        self.assertFalse(res["backtrack"])
        self.assertIsNone(res["revert_to"])
        self.assertAlmostEqual(res["delta"], 0.9, places=3)


class TestComponent4PlasmidBank(unittest.TestCase):
    def test_09_buyer_triggers_seeded_0600(self):
        p = ROOT / "state" / "buyer_triggers.json"
        self.assertTrue(p.exists())
        mode = stat.S_IMODE(os.stat(p).st_mode)
        self.assertEqual(mode, 0o600, f"Expected 0600 on buyer_triggers.json, got {oct(mode)}")
        d = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(d.get("owner_only"), "Vincent only")
        self.assertIsInstance(d.get("triggers"), list)

    def test_10_winning_plasmids_splicing_and_petri_dish_locks(self):
        wp = json.loads((ROOT / "state" / "winning_plasmids.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(wp["splicing_cards"]), 7)
        c5_card = next(c for c in wp["splicing_cards"] if c.get("vertical_id") == "C5")
        self.assertEqual(c5_card["story_cue"]["templates"], ["ST-04", "ST-05"])
        self.assertTrue(c5_card["story_cue"]["anti_bot_realism"])
        self.assertNotIn("heuristics", c5_card["story_cue"])
        self.assertIn("Show n' Tell", c5_card["carousel_cue"]["framework"])

        import core.plasmid_bank as PB
        self.assertFalse(hasattr(PB, "_HYBRID_SEEDS"))
        verts_approved = set((json.loads((ROOT / "state" / "verticals.json").read_text(encoding="utf-8")).get("approved") or {}).keys())
        self.assertGreaterEqual(len(wp["cross_pollinations"]), 3)
        for cp in wp["cross_pollinations"]:
            self.assertIn(cp["vertical_id"], verts_approved)
            self.assertGreaterEqual(cp["usable"], 14)
            self.assertGreaterEqual(cp["creators"], 5)
            self.assertTrue(cp["petri_dish_only"])
            self.assertFalse(cp["stage_a_allowed"])
            self.assertEqual(cp["unlock_gate"], "post_gate2_pvr_30pct_originals")

    def test_11_conjugation_packets_scarlett_and_vivian(self):
        wp = json.loads((ROOT / "state" / "winning_plasmids.json").read_text(encoding="utf-8"))
        pkts = wp["conjugation_packets"]
        accts = {p["target_account"] for p in pkts if p["target_model_id"] == "M1"}
        self.assertEqual(accts, {"@scarlett.isz.rose", "@scarlett.rose.i", "@scarlett_2_rosie"})
        for p in pkts:
            if p["target_model_id"] == "M1":
                self.assertIn("C5", p["verticals"])
                for vid in ("V-1", "V-2", "V-3", "V-4", "V-5", "V-6"):
                    self.assertIn(vid, p["verticals"])

        m2 = next(p for p in pkts if p["target_model_id"] == "M2")
        self.assertEqual(m2["target_model_name"], "Vivian")
        self.assertEqual(m2["workshop_desire"], "uninhibited_sexual_candour")
        self.assertEqual(m2["verticals"], ["V-1", "V-4"])

    def test_12_buyer_trigger_splicing_in_temp_state(self):
        import core.plasmid_bank as PB

        with tempfile.TemporaryDirectory() as td:
            tpath = pathlib.Path(td)
            (tpath / "verticals.json").write_text('{"approved":{}}', encoding="utf-8")
            (tpath / "desire_map.json").write_text('{"desires":[]}', encoding="utf-8")
            (tpath / "reel_posts.json").write_text('{"posts":[]}', encoding="utf-8")
            (tpath / "models.json").write_text('{"models":{}}', encoding="utf-8")
            (tpath / "buyer_triggers.json").write_text(
                json.dumps({"owner_only": "Vincent only", "updated_at": "2026-12-07T00:00:00Z", "triggers": [{"trigger": "late night voice note", "desire": "adored_and_praised_girlfriend_warmth"}]}),
                encoding="utf-8",
            )
            out = PB.build(state_dir=tpath)
            bt_cards = [c for c in out["splicing_cards"] if c["source_type"] == "buyer_trigger"]
            self.assertEqual(len(bt_cards), 1)
            self.assertIn("late night voice note", bt_cards[0]["reel_angle"])


class TestComponent5DesireMoney(unittest.TestCase):
    def test_13_ceo_only_api_get_blocks_elle_and_allows_vincent(self):
        import core.desire_money as DMO

        body_e, code_e = DMO.api_get("Elle")
        self.assertEqual(code_e, 403)
        self.assertEqual(body_e, {"ok": False, "error": "CEO only"})

        body_el, code_el = DMO.api_get("elle")
        self.assertEqual(code_el, 403)
        self.assertEqual(body_el, {"ok": False, "error": "CEO only"})

        body_none, code_none = DMO.api_get(None)
        self.assertEqual(code_none, 403)

        body_v, code_v = DMO.api_get("Vincent")
        self.assertEqual(code_v, 200)
        self.assertTrue(body_v["ok"])
        self.assertIn("summary", body_v["data"])

    def test_14_live_desire_money_file_0600_and_structure(self):
        p = ROOT / "state" / "desire_money.json"
        self.assertTrue(p.exists())
        mode = stat.S_IMODE(os.stat(p).st_mode)
        self.assertEqual(mode, 0o600, f"Expected 0600 on desire_money.json, got {oct(mode)}")
        d = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(d["owner_only"], "Vincent only")
        for k in ("summary", "by_desire", "by_vertical", "by_account", "channel_unlinked"):
            self.assertIn(k, d)

    def test_15_synthetic_72h_production_fortress_cohort_attribution(self):
        import core.desire_money as DMO

        # Join at 2026-12-05T12:00:00Z -> 72h window is (2026-12-02T12:00:00Z .. 2026-12-05T12:00:00Z]
        posts = [
            # Inside 72h window, 3000 views (75% share) -> V-5 warmth
            {
                "rv_id": "RV-IN-1",
                "profile_id": "ig_fortress_1",
                "published_at": "2026-12-04T12:00:00Z",
                "views": 3000,
                "reach": 2500,
                "profile_visits": 100,
                "vertical": "V-5",
                "desire": "adored_and_praised_girlfriend_warmth",
            },
            # Inside 72h window, 1000 views (25% share) -> C5 singled_out
            {
                "rv_id": "RV-IN-2",
                "profile_id": "ig_fortress_1",
                "published_at": "2026-12-03T12:00:00Z",
                "views": 1000,
                "reach": 900,
                "profile_visits": 30,
                "vertical": "C5",
                "desire": "singled_out_a_personal_invitation_to_him",
            },
            # OUTSIDE 72h window (80h before join) -> must get $0 credit, empty_gooner_reach
            {
                "rv_id": "RV-OUT-OLD",
                "profile_id": "ig_fortress_1",
                "published_at": "2026-12-02T04:00:00Z",
                "views": 60000,
                "reach": 45000,
                "profile_visits": 200,
                "vertical": "V-2",
                "desire": "playful_double_meaning_tease",
            },
        ]
        stacked = {
            "fans": [
                # Traced whale ($400) on ig_fortress_1 -> $300 to V-5 (0.75 whale), $100 to C5 (0.25 whale)
                {
                    "fan": "fan_whale_traced",
                    "joined": "2026-12-05T12:00:00Z",
                    "net": 400.0,
                    "basis": "traced",
                    "confidence": "high",
                    "account_ids": {"ig_fortress_1": 1.0},
                },
                # Guess whale ($200) on ig_fortress_1 -> $150 guess to V-5, $50 guess to C5
                {
                    "fan": "fan_whale_guess",
                    "joined": None,
                    "first_tx": "2026-12-05T10:00:00Z",
                    "net": 200.0,
                    "basis": "signup_guess",
                    "confidence": "low",
                    "account_ids": {"ig_fortress_1": 1.0},
                },
                # Non-IG Facebook fan -> goes to channel_unlinked transparently
                {
                    "fan": "fan_fb",
                    "joined": "2026-12-05T12:00:00Z",
                    "net": 150.0,
                    "basis": "visitor_estimate",
                    "account_ids": {"facebook_fb1": 1.0},
                },
            ]
        }

        res = DMO.build(posts_override=posts, stacked_override=stacked, write_file=False)
        by_d = {r["key"]: r for r in res["by_desire"]}

        warmth = by_d["adored_and_praised_girlfriend_warmth"]
        self.assertEqual(warmth["traced_net_usd"], 300.0)
        self.assertEqual(warmth["guess_net_usd"], 150.0)
        self.assertEqual(warmth["total_credited_net_usd"], 450.0)
        self.assertAlmostEqual(warmth["whales_200_plus"], 1.5, places=3)
        self.assertEqual(warmth["verdict"], "whale_driver")
        self.assertEqual(warmth["pvr_pct"], 4.0)

        singled = by_d["singled_out_a_personal_invitation_to_him"]
        self.assertEqual(singled["traced_net_usd"], 100.0)
        self.assertEqual(singled["guess_net_usd"], 50.0)
        self.assertEqual(singled["total_credited_net_usd"], 150.0)
        self.assertEqual(singled["verdict"], "buyer_driver")

        tease = by_d["uninhibited_sexual_candour"]
        self.assertEqual(tease["total_credited_net_usd"], 0.0)
        self.assertEqual(tease["verdict"], "empty_gooner_reach")
        self.assertIn("name", warmth)
        self.assertEqual(warmth["truth_tier"], "verified_real_buyer_desire")

        self.assertIn("facebook_fb1", res["channel_unlinked"])
        self.assertEqual(res["channel_unlinked"]["facebook_fb1"]["total_net_usd"], 150.0)


class TestPlaybooksAndSafety(unittest.TestCase):
    def test_16_playbooks_updated_with_darwinian_and_surface_rules(self):
        for fn in ("doctor.md", "strategist.md"):
            txt = (ROOT / "state" / "playbooks" / fn).read_text(encoding="utf-8")
            self.assertIn("Slight", txt)
            self.assertIn("Moderate", txt)
            self.assertIn("Complete", txt)
            self.assertIn("POS-01", txt)
            self.assertIn("contrarian_score", txt)
            self.assertIn("winning_plasmids.json", txt)

        for fn in ("carousel_maker.md", "story_maker.md"):
            txt = (ROOT / "state" / "playbooks" / fn).read_text(encoding="utf-8")
            self.assertIn("Show n' Tell", txt)
            self.assertIn("Hard Male-Itch Check", txt)
            self.assertIn("Anti-Bot Realism", txt)

    def test_17_zero_pin_mismatches_against_snapshot(self):
        snap_p = pathlib.Path("/tmp/pins_before_1207.json")
        if not snap_p.exists():
            self.skipTest("/tmp/pins_before_1207.json snapshot not present")
        before = json.loads(snap_p.read_text(encoding="utf-8"))
        cfg = json.loads(pathlib.Path("/opt/hole-mcp/private/active-config.json").read_text(encoding="utf-8"))
        after = {}

        def collect(obj, path=""):
            if isinstance(obj, dict):
                for k, v in obj.items():
                    if isinstance(v, str) and len(v) == 64 and all(c in "0123456789abcdef" for c in v.lower()):
                        after[f"{path}.{k}"] = v
                    elif isinstance(v, (dict, list)):
                        collect(v, f"{path}.{k}")
            elif isinstance(obj, list):
                for i, v in enumerate(obj):
                    if isinstance(v, (dict, list)):
                        collect(v, f"{path}[{i}]")

        collect(cfg)
        self.assertEqual(len(before), 695)
        self.assertEqual(before, after)

    def test_18_rollback_script_exists_and_backups_present(self):
        rb = pathlib.Path("/root/ap1129/AUDIT_ENG/imperium-upgrade-1207/ROLLBACK.txt")
        self.assertTrue(rb.exists())
        for rel in (
            "state/desire_names.json",
            "core/desire_map.py",
            "state/playbooks/doctor.md",
            "state/playbooks/strategist.md",
            "state/playbooks/carousel_maker.md",
            "state/playbooks/story_maker.md",
            "tests/test_drop_qual_1207.py",
        ):
            self.assertTrue((ROOT / f"{rel}.bak-imp1207").exists(), f"Missing backup for {rel}")


if __name__ == "__main__":
    unittest.main()
