#!/usr/bin/env python3
"""Unit tests for the 3-Mode God Skills Suite (v5.2):
  - Mode 1: copy_verbatim (100% Stage A & 70% Stage B verbatim copies)
  - Mode 2: original_30 (Post-PVR 30% original concepts + Anti-Bot Realism + robotic sign-off ban)
  - Mode 3: winner_milk (R-WINNER-RECYCLE Trial-Reel 6-variant 1-variable ladder)
  - FFmpeg helper: milk_winner_variant.py (V1 & V2 deterministic $0 hash-break + metadata strip)
"""
from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import compile_reel_spec as compiler
import double_watch_gate as dwg
import edl_assembler as edl_asm
import milk_winner_variant as milker
import reel_spec_gate as gate
import reel_spec_schema as schema
import upstream_reverse_engineer as ure


def _base_spec(**overrides):
    spec = {
        "reel_id": "test_reel_01",
        "source_id": "SRC-001",
        "source_code": "SRC-001",
        "rv_id": "RV1",
        "family": "A_talking_head",
        "sub_archetype": "innocent_confession",
        "engine": "wan3_720p_to_wavespeed_1080p",
        "video_model": "wan3_0",
        "camera_preset": "direct_cam",
        "duration_sec": 10,
        "heat_level": "playful_tease",
        "scene_lock": {
            "us_setting": "Dim shadowed American bedroom at night (BG-03), dark muted walls in heavy low exposure",
            "wardrobe": "oversized washed grey varsity hoodie, casual relaxed fit",
            "camera_tier": "Tier 3 Front-Cam Selfie",
            "lighting": "Soft dim phone-screen glow and muted night bedroom ambient light",
            "neutral_frame_0": "Tight chest-up slightly off-center casual iPhone framing, sitting casually on edge of bed, calm neutral closed-lip expression.",
            "props": [],
        },
        "beats": [
            {
                "t": "0.0-5.0s",
                "spoken": "you're really gonna stay up scrolling past midnight again when you could just come over",
                "visual_action": "Leans casually forward toward lens with relaxed eye contact.",
                "camera_move": "Locked-off stationary propped phone framing",
                "storyboard_panel": 1,
                "sfx": "",
            },
            {
                "t": "5.0-9.0s",
                "spoken": "and ruin my sleep schedule instead of pretending you're actually tired right now?",
                "visual_action": "Soft amused smirk and quiet eye hold.",
                "camera_move": "Locked-off stationary propped phone framing",
                "storyboard_panel": 2,
                "sfx": "",
            },
        ],
        "spoken_script": (
            "you're really gonna stay up scrolling past midnight again when you could just come over "
            "and ruin my sleep schedule instead of pretending you're actually tired right now?"
        ),
        "word_count": 28,
        "target_wps": 2.8,
        "why_it_converts_ofm": "Direct late-night personal invite with open loop.",
        "post_fx": {
            "audio_mode": "raw_native_only",
            "hard_trim_sec": 9.0,
            "sfx_overlays": [],
            "timed_captions": [],
            "repurpose_clean": True,
        },
        "ig_caption": "be honest",
    }
    spec.update(overrides)
    return spec


class TestThreeModeGodSkills(unittest.TestCase):
    def test_copy_verbatim_passes_exact_source_and_opener_and_enforces_rv1_and_engine(self):
        verbatim = (
            "listen I do not even care if it's almost two in the morning you're really gonna stay up "
            "scrolling alone instead of coming over right now?"
        )
        bp = {"SRC-001": {"id": "SRC-001", "verbatim_transcript": verbatim}}
        spec = _base_spec(
            production_mode="copy_verbatim",
            verbatim_1to1=True,
            spoken_script=verbatim,
            word_count=26,
        )
        rep = gate.gate_spec(spec, blueprints_by_id=bp)
        self.assertTrue(rep["gate_passed"], f"Expected copy_verbatim PASS, got: {rep['hard_fails']}")
        self.assertEqual(rep["production_mode"], "copy_verbatim")

        # RV2 must FAIL in copy_verbatim
        spec_rv2 = copy.deepcopy(spec)
        spec_rv2["rv_id"] = "RV2"
        rep_rv2 = gate.gate_spec(spec_rv2, blueprints_by_id=bp)
        self.assertFalse(rep_rv2["gate_passed"])
        self.assertTrue(any("rv2_variant_forbidden" in f for f in rep_rv2["hard_fails"]))

        # Duplicate source_code in batch must FAIL
        spec_dup = copy.deepcopy(spec)
        spec_dup["reel_id"] = "test_reel_02"
        reps = gate.gate_batch([spec, spec_dup], blueprints_by_id=bp)
        self.assertTrue(reps[0]["gate_passed"])
        self.assertFalse(reps[1]["gate_passed"])
        self.assertTrue(any("duplicate_source_in_batch" in f for f in reps[1]["hard_fails"]))

        # Seedance on direct_cam must FAIL
        spec_sd = copy.deepcopy(spec)
        spec_sd["video_model"] = "seedance_2_5"
        rep_sd = gate.gate_spec(spec_sd, blueprints_by_id=bp)
        self.assertFalse(rep_sd["gate_passed"])
        self.assertTrue(any("seedance" in f for f in rep_sd["hard_fails"]))

        # Compile writes production_mode=copy_verbatim and posting_surface=normal_reel
        with tempfile.TemporaryDirectory() as td:
            manifest = compiler.compile_single_spec(spec, td)
            self.assertEqual(manifest["production_mode"], "copy_verbatim")
            self.assertEqual(manifest["posting_surface"], "normal_reel")
            pfx = json.loads(Path(manifest["files"]["post_fx.json"]).read_text(encoding="utf-8"))
            self.assertEqual(pfx["production_mode"], "copy_verbatim")
            self.assertEqual(pfx["posting_surface"], "normal_reel")

    def test_original_30_gates_4gram_slop_heuristics_and_signoff(self):
        bp = {
            "SRC-001": {
                "id": "SRC-001",
                "verbatim_transcript": "totally different competitor line about going to the gym at night with friends",
            }
        }
        good = _base_spec(
            production_mode="original_30",
            heuristics=["H01", "H03", "H05"],
        )
        rep_good = gate.gate_spec(good, blueprints_by_id=bp)
        self.assertTrue(rep_good["gate_passed"], f"Expected original_30 PASS, got: {rep_good['hard_fails']}")
        self.assertEqual(rep_good["production_mode"], "original_30")

        # 4-gram overlap must FAIL
        clone_bp = {
            "SRC-001": {
                "id": "SRC-001",
                "verbatim_transcript": "you're really gonna stay up scrolling past midnight again right now",
            }
        }
        rep_clone = gate.gate_spec(good, blueprints_by_id=clone_bp)
        self.assertFalse(rep_clone["gate_passed"])
        self.assertTrue(any("4gram_overlap" in f for f in rep_clone["hard_fails"]))

        # Legacy heuristics field (2 or 5 pins) is now a harmless no-op (pin-counting retired)
        over = copy.deepcopy(good)
        over["heuristics"] = ["H01", "H02", "H03", "H04", "H05"]
        rep_over = gate.gate_spec(over, blueprints_by_id=bp)
        self.assertTrue(rep_over["gate_passed"], f"Expected legacy heuristics no-op PASS, got: {rep_over['hard_fails']}")

        under = copy.deepcopy(good)
        under["heuristics"] = ["H01", "H03"]
        rep_under = gate.gate_spec(under, blueprints_by_id=bp)
        self.assertTrue(rep_under["gate_passed"], f"Expected legacy heuristics no-op PASS, got: {rep_under['hard_fails']}")

        # Tension-killing sign-off must FAIL
        signoff = copy.deepcopy(good)
        signoff["spoken_script"] = (
            "you're really gonna stay up scrolling past midnight again when you could just come over "
            "and hang out with me right now anyway bye"
        )
        rep_sign = gate.gate_spec(signoff, blueprints_by_id=bp)
        self.assertFalse(rep_sign["gate_passed"])
        self.assertTrue(any("tension_killing_signoff" in f for f in rep_sign["hard_fails"]))

        # AI slop / Wattpad slop must FAIL
        sloppy = copy.deepcopy(good)
        sloppy["spoken_script"] = (
            "you're really gonna stay up scrolling past midnight again when you could surrender to this "
            "intoxicating quiet life with me right now?"
        )
        rep_slop = gate.gate_spec(sloppy, blueprints_by_id=bp)
        self.assertFalse(rep_slop["gate_passed"])
        self.assertTrue(any("wattpad_slop" in f or "ai_slop" in f for f in rep_slop["hard_fails"]))

    def test_winner_milk_batch_caps_single_variable_and_trial_reel_compile(self):
        def _milk_spec(vidx, axis, change, **extra):
            wm = {
                "winner_reel_id": "EC-WIN-99",
                "variant_index": vidx,
                "axis": axis,
                "changed_variables": change,
                "posting_surface": "trial_reel",
                "daily_count": 1,
            }
            wm.update(extra.pop("wm_overrides", {}))
            return _base_spec(
                reel_id=f"EC-WIN-99_V{vidx}",
                source_id="EC-WIN-99",
                source_code="EC-WIN-99",
                production_mode="winner_milk",
                winner_milk=wm,
                **extra,
            )

        v1 = _milk_spec(1, "trim_grade_hash", ["trim 0.25s opening + subtle neutral micro-grade"])
        v3 = _milk_spec(3, "outfit_color", ["swap grey hoodie to navy hoodie within current look"])
        v4 = _milk_spec(4, "first_frame_angle", ["shift direct_cam to tighter leaning closer framing"])

        # Same winner_reel_id/source_id across 3 variants in one batch MUST PASS
        reps = gate.gate_batch([v1, v3, v4])
        for r in reps:
            self.assertTrue(r["gate_passed"], f"Expected winner_milk PASS for {r['reel_id']}, got: {r['hard_fails']}")
            self.assertEqual(r["production_mode"], "winner_milk")

        # Variant index 7 (>6) must FAIL
        v7 = _milk_spec(7, "outfit_color", ["swap hoodie color"])
        self.assertFalse(gate.gate_spec(v7)["gate_passed"])

        # 2 changed variables must FAIL
        v_multi = _milk_spec(3, "outfit_color", ["swap hoodie color", "swap bedroom to car"])
        rep_multi = gate.gate_spec(v_multi)
        self.assertFalse(rep_multi["gate_passed"])
        self.assertTrue(any("requires_exactly_1_changed_variable" in f for f in rep_multi["hard_fails"]))

        # posting_surface != trial_reel must FAIL
        v_norm = _milk_spec(3, "outfit_color", ["swap hoodie color"], wm_overrides={"posting_surface": "normal_reel"})
        rep_norm = gate.gate_spec(v_norm)
        self.assertFalse(rep_norm["gate_passed"])
        self.assertTrue(any("must_be_trial_reel" in f for f in rep_norm["hard_fails"]))

        # daily_count > 3 must FAIL
        v_day4 = _milk_spec(3, "outfit_color", ["swap hoodie color"], wm_overrides={"daily_count": 4})
        rep_day4 = gate.gate_spec(v_day4)
        self.assertFalse(rep_day4["gate_passed"])
        self.assertTrue(any("exceeds_max_3_per_day" in f for f in rep_day4["hard_fails"]))

        # Duplicate axis in same batch must FAIL
        v3_dup_axis = _milk_spec(5, "outfit_color", ["swap hoodie to black"])
        reps_dup = gate.gate_batch([v3, v3_dup_axis])
        self.assertTrue(reps_dup[0]["gate_passed"])
        self.assertFalse(reps_dup[1]["gate_passed"])
        self.assertTrue(any("winner_milk_duplicate_axis" in f for f in reps_dup[1]["hard_fails"]))

        # Compile writes posting_surface=trial_reel and 1-variable guard in video_prompt.txt
        with tempfile.TemporaryDirectory() as td:
            manifest = compiler.compile_single_spec(v3, td)
            self.assertEqual(manifest["posting_surface"], "trial_reel")
            pfx = json.loads(Path(manifest["files"]["post_fx.json"]).read_text(encoding="utf-8"))
            self.assertEqual(pfx["posting_surface"], "trial_reel")
            vid_txt = Path(manifest["files"]["video_prompt.txt"]).read_text(encoding="utf-8")
            self.assertIn("WINNER MILKING 1-VARIABLE GUARD", vid_txt)
            self.assertIn("outfit_color", vid_txt)

    def test_milk_winner_variant_ffmpeg_v1_and_v2_hash_break_and_audio(self):
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "winner_src.mp4")
            out_v1 = os.path.join(td, "winner_V1.mp4")
            out_v2 = os.path.join(td, "winner_V2.mp4")
            man_v1 = os.path.join(td, "winner_V1.json")
            man_v2 = os.path.join(td, "winner_V2.json")

            # Generate a 5s synthetic 9:16 test clip with sine audio
            cmd = [
                "ffmpeg", "-y", "-v", "error",
                "-f", "lavfi", "-i", "testsrc2=size=360x640:rate=30:duration=5",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=5",
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-shortest", src,
            ]
            subprocess.run(cmd, check=True)

            r1 = milker.generate_variant(src, out_v1, "V1", winner_id="EC-WIN-TEST", manifest_path=man_v1)
            r2 = milker.generate_variant(src, out_v2, "V2", winner_id="EC-WIN-TEST", manifest_path=man_v2)

            self.assertTrue(os.path.exists(out_v1) and os.path.exists(out_v2))
            self.assertTrue(r1["hash_changed"] and r2["hash_changed"])
            self.assertNotEqual(r1["output_sha256"], r1["source_sha256"])
            self.assertNotEqual(r2["output_sha256"], r2["source_sha256"])
            self.assertNotEqual(r1["output_sha256"], r2["output_sha256"])
            self.assertTrue(r1["has_audio"] and r2["has_audio"])
            self.assertEqual(r1["posting_surface"], "trial_reel")
            self.assertEqual(r2["posting_surface"], "trial_reel")
            self.assertEqual(len(r1["changed_variables"]), 1)
            self.assertEqual(len(r2["changed_variables"]), 1)
            self.assertGreater(r1["output_duration_sec"], 4.0)
            self.assertGreater(r2["output_duration_sec"], 3.5)
            self.assertLess(r2["output_duration_sec"], r1["output_duration_sec"])
            self.assertTrue(os.path.exists(man_v1) and os.path.exists(man_v2))

    def test_double_watch_gate_enforces_2pass_challenges_and_defect_lines(self):
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "clip.mp4")
            audit_dir = os.path.join(td, "audit")
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-f", "lavfi", "-i", "testsrc2=size=360x640:rate=24:duration=4",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", src,
                ],
                check=True,
            )
            ch = dwg.prepare_audit(src, audit_dir)
            self.assertTrue(os.path.exists(ch["grid_path"]))
            self.assertTrue(os.path.exists(ch["strip_path"]))
            self.assertEqual(len(ch["challenge_timestamps_sec"]), 3)

            # Single-pass / missing Pass 2 must FAIL
            incomplete = {
                "video_sha256": ch["video_sha256"],
                "pass1": {
                    "watched_native_mp4_with_audio": True,
                    "completed_at": "2026-12-07T11:45:00Z",
                    "heard_transcript_or_audio": "440hz tone cleanly audible",
                    "beats": [{"t": "0-2s", "note": "start"}, {"t": "2-4s", "note": "end"}],
                },
            }
            audit_file = os.path.join(audit_dir, "watch_audit.json")
            Path(audit_file).write_text(json.dumps(incomplete), encoding="utf-8")
            self.assertFalse(dwg.verify_audit(audit_dir)["ok"])

            # Complete 2-pass with 1 FAIL defect line must FAIL
            full_fail = copy.deepcopy(incomplete)
            full_fail["pass2"] = {
                "watched_fps2_grid": True,
                "watched_face_hands_strip": True,
                "completed_at": "2026-12-07T11:45:30Z",
                "challenge_answers": {
                    f"{t:.1f}s": f"Verified clear test pattern frame at {t:.1f}s with timestamp overlay"
                    for t in ch["challenge_timestamps_sec"]
                },
                "pass2_new_catches": ["caught hand glitch on frame 3"],
                "defect_checks": {k: ("FAIL" if k == "HANDS_BODY" else "PASS") for k in dwg.REQUIRED_DEFECT_LINES},
            }
            full_fail["overall_verdict"] = "PASS"
            Path(audit_file).write_text(json.dumps(full_fail), encoding="utf-8")
            res_fail = dwg.verify_audit(audit_dir)
            self.assertFalse(res_fail["ok"])
            self.assertTrue(any("defect_lines_failed:HANDS_BODY" in f for f in res_fail["fails"]))

            # Complete 2-pass with all 7 lines PASS must PASS
            full_pass = copy.deepcopy(full_fail)
            full_pass["pass2"]["defect_checks"] = {k: "PASS" for k in dwg.REQUIRED_DEFECT_LINES}
            full_pass["pass2"]["pass2_new_catches"] = ["none_verified"]
            Path(audit_file).write_text(json.dumps(full_pass), encoding="utf-8")
            res_pass = dwg.verify_audit(audit_dir)
            self.assertTrue(res_pass["ok"], f"Expected 2-pass PASS, got: {res_pass['fails']}")

    def test_upstream_reverse_engineer_prepare_extract_and_verify(self):
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "src.mp4")
            up_dir = os.path.join(td, "upstream")
            cams_dir = os.path.join(td, "cams")
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-f", "lavfi", "-i", "testsrc2=size=360x640:rate=24:duration=4",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", src,
                ],
                check=True,
            )
            ch = ure.prepare_upstream(src, up_dir)
            self.assertTrue(os.path.exists(ch["grid_path"]))
            self.assertGreaterEqual(len(ch["candidate_frames"]), 1)

            ext = ure.extract_cams(src, cams_dir, "cam1=1.0,cam2=2.5")
            self.assertTrue(os.path.exists(ext["cams"]["cam1"]["path"]))
            self.assertTrue(os.path.exists(ext["cams"]["cam2"]["path"]))

            # Missing pass3 must FAIL
            bp_fail = {
                "source_video_sha256": ch["source_video_sha256"],
                "pass1": {
                    "watched_native_mp4_with_audio": True,
                    "completed_at": "2026-12-07T12:30:00Z",
                    "verbatim_transcript": "Test line",
                    "audio_wrapper": {"mic_type": "studio_lav"},
                    "comedic_rhythm": "Crisp 2-beat setup and punch",
                },
                "pass2": {
                    "watched_fps2_grid": True,
                    "completed_at": "2026-12-07T12:30:10Z",
                    "workflow": "workflow_c_multicam",
                    "show_preset": "jubilee_dating_show",
                    "cameras": [{"id": "cam1", "role": "scarlett_single"}],
                    "cut_sheet": [{"t_start": 0.0, "t_end": 2.0, "cam": "cam1"}],
                },
            }
            bp_file = os.path.join(up_dir, "reverse_blueprint.json")
            Path(bp_file).write_text(json.dumps(bp_fail), encoding="utf-8")
            self.assertFalse(ure.verify_upstream(up_dir)["ok"])

            # Complete 3-pass must PASS
            bp_pass = copy.deepcopy(bp_fail)
            bp_pass["pass3"] = {
                "inspected_cam_frames": True,
                "completed_at": "2026-12-07T12:30:20Z",
                "viral_outfit_lock": {"locked": True, "outfit_notes": "Keep original viral outfit"},
                "eye_lines": {"cam1": "looks screen-right"},
                "camera_tier": "Tier 1",
                "lighting_preset": "Studio neutral",
                "subtitle_style": "White Arial-Bold",
                "micro_beats": [{"t": "0-2s", "detail": "setup"}, {"t": "2-4s", "detail": "payoff"}],
            }
            Path(bp_file).write_text(json.dumps(bp_pass), encoding="utf-8")
            res = ure.verify_upstream(up_dir)
            self.assertTrue(res["ok"], f"Expected upstream 3-pass PASS, got: {res['fails']}")

            # Verify optional motion_ref_beats schema in reverse_blueprint_template.json
            tpl = json.loads((Path(up_dir) / "reverse_blueprint_template.json").read_text(encoding="utf-8"))
            self.assertIn("motion_ref_beats", tpl)
            self.assertIsInstance(tpl["motion_ref_beats"], list)
            self.assertGreaterEqual(len(tpl["motion_ref_beats"]), 1)
            for k in ("beat_id", "t_start", "t_end", "subject", "action_reason", "engine", "trimmed_clip_path", "anti_flag_changes"):
                self.assertIn(k, tpl["motion_ref_beats"][0])

    def test_upstream_reverse_engineer_trim_action_audio_free_and_crop(self):
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "src_action.mp4")
            out_clip = os.path.join(td, "action_clip.mp4")
            out_crop = os.path.join(td, "action_crop.mp4")
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-f", "lavfi", "-i", "testsrc2=size=360x640:rate=24:duration=4",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", src,
                ],
                check=True,
            )

            # Direct trim-action via CLI without crop
            cli_res = subprocess.run(
                [
                    sys.executable,
                    str(HERE / "upstream_reverse_engineer.py"),
                    "trim-action",
                    src,
                    "--start", "0.8",
                    "--end", "2.3",
                    "--out", out_clip,
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            payload = json.loads(cli_res.stdout)
            self.assertTrue(payload["ok"])
            self.assertTrue(os.path.exists(out_clip))
            self.assertFalse(payload["has_audio"])
            self.assertGreaterEqual(payload["duration_sec"], 1.35)
            self.assertLessEqual(payload["duration_sec"], 1.65)
            self.assertEqual(len(payload["sha256"]), 64)
            probed = ure.probe_video(out_clip)
            self.assertFalse(probed["has_audio"])
            self.assertEqual((probed["width"], probed["height"]), (360, 640))

            # trim-action with --crop-box x:y:w:h
            res_crop = ure.trim_action(src, 1.0, 2.2, out_crop, crop_box="20:40:200:320")
            self.assertTrue(res_crop["ok"])
            self.assertFalse(res_crop["has_audio"])
            probed_crop = ure.probe_video(out_crop)
            self.assertFalse(probed_crop["has_audio"])
            self.assertEqual((probed_crop["width"], probed_crop["height"]), (200, 320))
            self.assertGreaterEqual(probed_crop["duration_sec"], 1.05)
            self.assertLessEqual(probed_crop["duration_sec"], 1.35)

    def test_edl_assembler_multicam_zoom_split_lcut_sfx_and_subtitles(self):
        with tempfile.TemporaryDirectory() as td:
            cam1 = os.path.join(td, "cam1.mp4")
            cam2 = os.path.join(td, "cam2.mp4")
            for p, col, freq in [(cam1, "blue", 440), (cam2, "red", 660)]:
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-v", "error",
                        "-f", "lavfi", "-i", f"color=c={col}:s=480x854:r=24:d=4",
                        "-f", "lavfi", "-i", f"sine=frequency={freq}:duration=4",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-shortest", p,
                    ],
                    check=True,
                )
            prb = edl_asm.probe_speech(cam1)
            self.assertTrue(prb["has_audio"])
            self.assertGreaterEqual(len(prb["speech_windows"]), 1)

            edl_cfg = {
                "canvas": {"width": 360, "height": 640, "fps": 24},
                "sources": {"cam1": cam1, "cam2": cam2},
                "video_cuts": [
                    {"type": "single", "src": "cam1", "in_sec": 0.0, "out_sec": 1.5},
                    {"type": "single", "src": "cam2", "in_sec": 0.0, "out_sec": 1.0, "zoom_scale": 1.28, "zoom_y_frac": 0.3},
                    {
                        "type": "split_v",
                        "top": {"src": "cam1", "in_sec": 1.5, "out_sec": 3.0},
                        "bottom": {"src": "cam2", "in_sec": 1.0, "out_sec": 2.5},
                        "divider_px": 6,
                    },
                ],
                "audio_cuts": [
                    {"src": "cam1", "in_sec": 0.0, "out_sec": 1.75, "timeline_start_sec": 0.0},
                    {"src": "cam2", "in_sec": 0.0, "out_sec": 2.25, "timeline_start_sec": 1.75},
                ],
                "sfx": [
                    {"type": "bleep_1khz", "start_sec": 0.6, "duration_sec": 0.3},
                    {"type": "vine_boom", "start_sec": 2.0, "duration_sec": 0.8, "gain_db": -3.0},
                ],
                "top_banner": {"text": "same bro", "y_frac": 0.12, "fontsize": 32},
                "subtitles": [
                    {"start_sec": 0.2, "end_sec": 1.8, "text": "I'm married", "y_frac": 0.72, "fontsize": 30},
                ],
            }
            edl_file = os.path.join(td, "edl.json")
            out_mp4 = os.path.join(td, "final.mp4")
            work_ov = os.path.join(td, "work_ov")
            Path(edl_file).write_text(json.dumps(edl_cfg, indent=2), encoding="utf-8")
            res = edl_asm.assemble_edl(edl_file, out_mp4, workdir=work_ov)
            self.assertTrue(res["ok"])
            self.assertTrue(os.path.exists(out_mp4))
            self.assertTrue(res["has_audio"])
            self.assertGreater(res["actual_duration_sec"], 3.5)
            fc = (Path(work_ov) / "filter_complex.txt").read_text(encoding="utf-8")
            self.assertNotIn("drawtext", fc)
            self.assertIn("overlay=0:0", fc)
            self.assertTrue((Path(work_ov) / "overlay_000.png").exists())
            self.assertTrue((Path(work_ov) / "overlay_001.png").exists())

    def test_edl_assembler_zero_captions_default_pillow_multiline_and_eq_brightness(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as td:
            dark_cam = os.path.join(td, "dark.mp4")
            bright_cam = os.path.join(td, "bright.mp4")
            for p, col, freq in [(dark_cam, "#303030", 440), (bright_cam, "#808080", 520)]:
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-v", "error",
                        "-f", "lavfi", "-i", f"color=c={col}:s=360x640:r=24:d=3",
                        "-f", "lavfi", "-i", f"sine=frequency={freq}:duration=3",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-shortest", p,
                    ],
                    check=True,
                )

            # 1. Clean ZERO burnt-in captions is the default when subtitles/top_banner omitted
            edl_clean = {
                "canvas": {"width": 360, "height": 640, "fps": 24},
                "sources": {"cam1": dark_cam},
                "video_cuts": [
                    {"type": "single", "src": "cam1", "in_sec": 0.0, "out_sec": 1.2},
                ],
                "loudnorm": False,
            }
            clean_json = os.path.join(td, "edl_clean.json")
            clean_mp4 = os.path.join(td, "clean.mp4")
            work_clean = os.path.join(td, "work_clean")
            Path(clean_json).write_text(json.dumps(edl_clean), encoding="utf-8")
            res_clean = edl_asm.assemble_edl(clean_json, clean_mp4, workdir=work_clean)
            self.assertTrue(res_clean["ok"])
            fc_clean = (Path(work_clean) / "filter_complex.txt").read_text(encoding="utf-8")
            self.assertNotIn("drawtext", fc_clean)
            self.assertNotIn("overlay=", fc_clean)
            self.assertEqual(list(Path(work_clean).glob("overlay_*.png")), [])

            # 2. Pillow RGBA centered multiline + auto-wrap overlay + per-cut & split_v panel eq
            edl_eq = {
                "canvas": {"width": 360, "height": 640, "fps": 24},
                "sources": {"cam1": dark_cam, "cam2": bright_cam},
                "video_cuts": [
                    {
                        "type": "single",
                        "src": "cam1",
                        "in_sec": 0.0,
                        "out_sec": 1.0,
                        "eq": {"brightness": 0.09, "contrast": 1.06},
                    },
                    {
                        "type": "split_v",
                        "top": {
                            "src": "cam1",
                            "in_sec": 1.0,
                            "out_sec": 2.0,
                            "crop_y_frac": 0.04,
                            "eq": {"brightness": 0.09, "contrast": 1.06, "saturation": 1.0},
                        },
                        "bottom": {
                            "src": "cam2",
                            "in_sec": 0.0,
                            "out_sec": 1.0,
                            "crop_y_frac": 0.05,
                        },
                        "divider_px": 6,
                    },
                ],
                "subtitles": [
                    {
                        "start_sec": 0.0,
                        "end_sec": 1.8,
                        "text": "Short top\nThis longer second line should auto wrap cleanly inside eighty two percent width",
                        "y_frac": 0.72,
                        "fontsize": 28,
                    }
                ],
            }
            eq_json = os.path.join(td, "edl_eq.json")
            eq_mp4 = os.path.join(td, "eq.mp4")
            work_eq = os.path.join(td, "work_eq")
            Path(eq_json).write_text(json.dumps(edl_eq), encoding="utf-8")
            res_eq = edl_asm.assemble_edl(eq_json, eq_mp4, workdir=work_eq)
            self.assertTrue(res_eq["ok"])
            fc_eq = (Path(work_eq) / "filter_complex.txt").read_text(encoding="utf-8")
            self.assertNotIn("drawtext", fc_eq)
            self.assertEqual(fc_eq.count("eq=brightness=0.090:contrast=1.060:saturation=1.000"), 2)
            self.assertIn("overlay=0:0:eof_action=repeat:enable='between(t,0.000,1.800)'", fc_eq)

            # Verify Pillow overlay PNG is RGBA, centered, and respects 82% horizontal margin
            ov_path = Path(work_eq) / "overlay_000.png"
            self.assertTrue(ov_path.exists())
            with Image.open(ov_path) as im:
                self.assertEqual(im.mode, "RGBA")
                self.assertEqual(im.size, (360, 640))
                bbox = im.getbbox()
                self.assertIsNotNone(bbox)
                left, top, right, bottom = bbox
                # Horizontally centered within tolerance and inside ~82% canvas width (+stroke/shadow)
                center_x = (left + right) / 2.0
                self.assertLess(abs(center_x - 180.0), 18.0, f"Overlay not centered: bbox={bbox}")
                self.assertLessEqual(right - left, int(360 * 0.88), f"Overlay exceeded wrap width: bbox={bbox}")
                # Multi-line height should be substantially taller than a single 28px line
                self.assertGreater(bottom - top, 75, f"Expected multiline height, got bbox={bbox}")

            # Verify eq brightness actually lifted luminance of cut 1 vs clean un-EQ'd cut
            frame_clean = os.path.join(td, "f_clean.png")
            frame_eq = os.path.join(td, "f_eq.png")
            for vid, out_png in [(clean_mp4, frame_clean), (eq_mp4, frame_eq)]:
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-v", "error",
                        "-ss", "0.4", "-i", vid, "-frames:v", "1", out_png,
                    ],
                    check=True,
                )
            from PIL import ImageStat

            with Image.open(frame_clean).convert("L") as ic, Image.open(frame_eq).convert("L") as ie:
                # Sample upper-middle region away from bottom subtitles
                crop_box = (40, 80, 320, 260)
                mean_clean = ImageStat.Stat(ic.crop(crop_box)).mean[0]
                mean_eq = ImageStat.Stat(ie.crop(crop_box)).mean[0]
                self.assertGreater(
                    mean_eq - mean_clean,
                    12.0,
                    f"Expected eq brightness lift (>12 luma), got clean={mean_clean:.1f} eq={mean_eq:.1f}",
                )

    def test_show_presets_all_7_load_cleanly(self):
        preset_dir = HERE.parent / "references" / "show_presets"
        expected = [
            "jubilee_dating_show.json",
            "podcast_flirt.json",
            "dating_audition_rhythm.json",
            "friends_sitcom.json",
            "late_night_talk_show.json",
            "campus_2cam_skit.json",
            "pov_prank_vineboom.json",
        ]
        for fname in expected:
            p = preset_dir / fname
            self.assertTrue(p.exists(), f"Missing show preset: {p}")
            data = json.loads(p.read_text(encoding="utf-8"))
            for k in ("preset_id", "workflow", "default_engine", "camera_plan", "editing_rhythm", "audio_wrapper"):
                self.assertIn(k, data, f"Preset {fname} missing key {k}")
            self.assertNotIn("seedance", str(data.get("default_engine") or "").lower())

    def test_seedance_permanently_banned_even_on_pov_and_iphone_audio_mix_emitted(self):
        # Seedance on B_offcam_pov / meta_glasses_pov MUST FAIL
        spec_pov = _base_spec(
            family="B_offcam_pov",
            camera_preset="meta_glasses_pov",
            engine="seedance_2_5_720p",
            video_model="seedance_2_5",
        )
        rep = gate.gate_spec(spec_pov)
        self.assertFalse(rep["gate_passed"])
        self.assertTrue(any("seedance_permanently_banned" in f for f in rep["hard_fails"]))

        # Family A & Family B compiled video prompts MUST include AUDIO MIX (REAL iPHONE MIC) and ZERO SEEDANCE
        for fam, preset in [("A_talking_head", "direct_cam"), ("B_offcam_pov", "meta_glasses_pov")]:
            sp = _base_spec(family=fam, camera_preset=preset, video_model="wan3_0")
            vp = compiler.build_video_prompt(sp, "Scarlett identity anchor", camera_preset=preset)
            self.assertIn("AUDIO MIX (REAL iPHONE MIC)", vp)
            self.assertIn("Audible auto-gain pumping", vp)
            self.assertNotIn("[SEEDANCE", vp.upper())
            self.assertIn("WAN 3.0", vp.upper())

    def test_upstream_extract_sfx_wash_duration_guard_and_extract_prop(self):
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "src_media.mp4")
            up_dir = os.path.join(td, "upstream")
            sfx_washed = os.path.join(td, "sfx_washed.wav")
            sfx_raw = os.path.join(td, "sfx_raw.wav")
            prop_png = os.path.join(td, "prop_card.png")
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-f", "lavfi", "-i", "testsrc2=size=360x640:rate=24:duration=6",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", src,
                ],
                check=True,
            )

            # Template includes harvested_assets
            ure.prepare_upstream(src, up_dir)
            tpl = json.loads((Path(up_dir) / "reverse_blueprint_template.json").read_text(encoding="utf-8"))
            self.assertIn("harvested_assets", tpl)
            self.assertIsInstance(tpl["harvested_assets"], list)
            self.assertIn("wardrobe_tier", tpl["pass3"]["viral_outfit_lock"])

            # CLI extract-sfx (default wash=True)
            cli_sfx = subprocess.run(
                [
                    sys.executable,
                    str(HERE / "upstream_reverse_engineer.py"),
                    "extract-sfx",
                    src,
                    "--start", "1.0",
                    "--end", "2.4",
                    "--out", sfx_washed,
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            r_wash = json.loads(cli_sfx.stdout)
            self.assertTrue(r_wash["ok"])
            self.assertTrue(r_wash["washed"])
            self.assertTrue(r_wash["has_audio"])
            self.assertFalse(r_wash["has_video"])
            self.assertTrue(os.path.exists(sfx_washed))

            # Unwashed version must differ in SHA-256
            r_raw = ure.extract_sfx(src, 1.0, 2.4, sfx_raw, wash=False)
            self.assertFalse(r_raw["washed"])
            self.assertNotEqual(r_wash["sha256"], r_raw["sha256"])

            # Duration cap (>4.5s) must raise ValueError
            with self.assertRaises(ValueError):
                ure.extract_sfx(src, 0.0, 5.2, os.path.join(td, "too_long.wav"))

            # CLI extract-prop
            cli_prop = subprocess.run(
                [
                    sys.executable,
                    str(HERE / "upstream_reverse_engineer.py"),
                    "extract-prop",
                    src,
                    "--ts", "1.5",
                    "--crop-box", "30:50:180:220",
                    "--out", prop_png,
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            r_prop = json.loads(cli_prop.stdout)
            self.assertTrue(r_prop["ok"])
            self.assertEqual((r_prop["width"], r_prop["height"]), (180, 220))
            from PIL import Image
            with Image.open(prop_png) as im:
                self.assertEqual(im.size, (180, 220))

    def test_upstream_recommend_wardrobe_closet_agnostic_and_overrides(self):
        # Tier 1: plot_costume preserves source 1:1
        r_plot = ure.recommend_wardrobe("plot_costume", source_outfit_notes="Exact costume onesie gag")
        self.assertEqual(r_plot["selected_id"], "SOURCE_PLOT_COSTUME")
        self.assertTrue(r_plot["lock_source_1to1"])

        # Tier 2: context_silhouette matches scene dress code
        r_ctx = ure.recommend_wardrobe("context_silhouette", setting="gym")
        self.assertEqual(r_ctx["selected_id"], "CONTEXT_ADAPTED")
        self.assertFalse(r_ctx["lock_source_1to1"])

        # Tier 3: empty active PVR wardrobe cleanly reports PENDING_INITIAL_PVR_WARDROBE
        r_pending = ure.recommend_wardrobe("active_pvr_wardrobe", active_wardrobe=[], setting="bedroom")
        self.assertEqual(r_pending["selected_id"], "PENDING_INITIAL_PVR_WARDROBE")

        # Tier 3: dynamic active PVR wardrobe picks setting match and skips recent grid repeats
        sample_closet = [
            {"id": "LOOK-A", "prompt": "Fitted white knit top", "settings": ["bedroom", "car_day"]},
            {"id": "LOOK-B", "prompt": "Casual dark hoodie", "settings": ["bedroom", "car_night"]},
        ]
        r_pick1 = ure.recommend_wardrobe("active_pvr_wardrobe", active_wardrobe=sample_closet, setting="bedroom", recent_outfits=[])
        self.assertEqual(r_pick1["selected_id"], "LOOK-A")
        r_pick2 = ure.recommend_wardrobe("active_pvr_wardrobe", active_wardrobe=sample_closet, setting="bedroom", recent_outfits=["LOOK-A"])
        self.assertEqual(r_pick2["selected_id"], "LOOK-B")

    def test_edl_assembler_harvested_sfx_trim_and_image_overlays(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as td:
            cam1 = os.path.join(td, "cam1.mp4")
            sfx_wav = os.path.join(td, "harvest_sfx.wav")
            prop_png = os.path.join(td, "prop.png")
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-f", "lavfi", "-i", "color=c=navy:s=360x640:r=24:d=3",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", cam1,
                ],
                check=True,
            )
            ure.extract_sfx(cam1, 0.2, 1.8, sfx_wav, wash=True)
            Image.new("RGBA", (120, 160), (220, 40, 40, 255)).save(prop_png, "PNG")

            edl_cfg = {
                "canvas": {"width": 360, "height": 640, "fps": 24},
                "sources": {"cam1": cam1},
                "video_cuts": [{"type": "single", "src": "cam1", "in_sec": 0.0, "out_sec": 2.4}],
                "sfx": [
                    {
                        "type": "file",
                        "file": sfx_wav,
                        "start_sec": 0.8,
                        "in_sec": 0.1,
                        "out_sec": 1.1,
                        "fade_in_ms": 15,
                        "fade_out_ms": 40,
                        "gain_db": -3.0,
                    }
                ],
                "image_overlays": [
                    {
                        "file": prop_png,
                        "start_sec": 0.6,
                        "end_sec": 1.8,
                        "x_frac": 0.5,
                        "y_frac": 0.68,
                        "width_frac": 0.42,
                    }
                ],
            }
            edl_json = os.path.join(td, "edl_prop_sfx.json")
            out_mp4 = os.path.join(td, "out_prop_sfx.mp4")
            work_dir = os.path.join(td, "work_ps")
            Path(edl_json).write_text(json.dumps(edl_cfg), encoding="utf-8")
            res = edl_asm.assemble_edl(edl_json, out_mp4, workdir=work_dir)
            self.assertTrue(res["ok"])
            self.assertTrue(os.path.exists(out_mp4))
            fc = (Path(work_dir) / "filter_complex.txt").read_text(encoding="utf-8")
            self.assertNotIn("drawtext", fc)
            self.assertIn("overlay=0:0:eof_action=repeat:enable='between(t,0.600,1.800)'", fc)
            self.assertIn("atrim=start=0.100:end=1.100", fc)
            self.assertTrue((Path(work_dir) / "img_overlay_000.png").exists())

    def test_double_watch_gate_skit_mode_3pass_rewatch_and_source_vs_final(self):
        with tempfile.TemporaryDirectory() as td:
            src_mp4 = os.path.join(td, "orig_src.mp4")
            fin_mp4 = os.path.join(td, "final_skit.mp4")
            audit_dir = os.path.join(td, "audit_skit")
            for p, freq in [(src_mp4, 440), (fin_mp4, 520)]:
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-v", "error",
                        "-f", "lavfi", "-i", "testsrc2=size=360x640:rate=24:duration=5",
                        "-f", "lavfi", "-i", f"sine=frequency={freq}:duration=5",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-shortest", p,
                    ],
                    check=True,
                )
            ch = dwg.prepare_audit(fin_mp4, audit_dir, mode="skit", source_mp4=src_mp4)
            self.assertEqual(ch["mode"], "skit")
            self.assertEqual(len(ch["challenge_timestamps_sec"]), 5)
            self.assertEqual(len(ch["required_defect_lines"]), 10)
            self.assertTrue(os.path.exists(ch["edge_cut_grid_path"]))
            self.assertTrue(os.path.exists(ch["source_vs_final_strip_path"]))

            audit_file = os.path.join(audit_dir, "watch_audit.json")
            base_audit = {
                "video_sha256": ch["video_sha256"],
                "mode": "skit",
                "pass1": {
                    "watched_native_mp4_with_audio": True,
                    "completed_at": "2026-12-07T14:55:00Z",
                    "heard_transcript_or_audio": "Clear test tone across full 5s clip",
                    "beats": [{"t": "0-2.5s", "note": "setup"}, {"t": "2.5-5s", "note": "payoff"}],
                    "clipped_syllables_or_laughs_check": "Zero clipped syllables or laughs at cuts or tail",
                    "audio_sfx_sync_check": "Audio level and timing cleanly synced end to end",
                },
                "pass2": {
                    "watched_fps2_grid": True,
                    "watched_face_hands_strip": True,
                    "completed_at": "2026-12-07T14:55:20Z",
                    "challenge_answers": {
                        f"{t:.1f}s": f"Verified crisp test pattern frame at {t:.1f}s in 360px grid"
                        for t in ch["challenge_timestamps_sec"]
                    },
                    "pass2_new_catches": ["none_verified"],
                    "defect_checks": {k: "PASS" for k in dwg.SKIT_REQUIRED_DEFECT_LINES},
                },
                "overall_verdict": "PASS",
            }

            # Missing pass3 must FAIL
            Path(audit_file).write_text(json.dumps(base_audit), encoding="utf-8")
            r_no_p3 = dwg.verify_audit(audit_dir)
            self.assertFalse(r_no_p3["ok"])
            self.assertTrue(any("missing_pass3_skit_rewatch" in f for f in r_no_p3["fails"]))

            # native_mp4_watch_count < 2 must FAIL
            bad_watches = copy.deepcopy(base_audit)
            bad_watches["pass3"] = {
                "rewatched_native_mp4_second_time": True,
                "native_mp4_watch_count": 1,
                "watched_skit_edge_and_cut_grid": True,
                "watched_source_vs_final_strip": True,
                "completed_at": "2026-12-07T14:55:40Z",
                "pass3_rewatch_catches": ["none_verified"],
                "source_fidelity_notes": {
                    "opening_0s_match": "Verified 0.0s opening framing matches source clip",
                    "blocking_and_costar_action": "Verified physical blocking matches source framing",
                    "dialogue_and_gag_continuity": "Verified full script continuity with zero cuts",
                    "lighting_and_audio_energy": "Verified matched exposure and consistent audio energy",
                },
            }
            Path(audit_file).write_text(json.dumps(bad_watches), encoding="utf-8")
            r_w1 = dwg.verify_audit(audit_dir)
            self.assertFalse(r_w1["ok"])
            self.assertTrue(any("pass3_requires_at_least_2_native_mp4_watches" in f for f in r_w1["fails"]))

            # Failing CORNER_EDGES_CLEAN must FAIL
            bad_edge = copy.deepcopy(bad_watches)
            bad_edge["pass3"]["native_mp4_watch_count"] = 2
            bad_edge["pass2"]["defect_checks"]["CORNER_EDGES_CLEAN"] = "FAIL"
            Path(audit_file).write_text(json.dumps(bad_edge), encoding="utf-8")
            r_edge = dwg.verify_audit(audit_dir)
            self.assertFalse(r_edge["ok"])
            self.assertTrue(any("CORNER_EDGES_CLEAN" in f for f in r_edge["fails"]))

            # Missing source_fidelity_notes key must FAIL
            bad_sf = copy.deepcopy(bad_watches)
            bad_sf["pass3"]["native_mp4_watch_count"] = 2
            bad_sf["pass3"]["source_fidelity_notes"]["opening_0s_match"] = "short"
            Path(audit_file).write_text(json.dumps(bad_sf), encoding="utf-8")
            r_sf = dwg.verify_audit(audit_dir)
            self.assertFalse(r_sf["ok"])
            self.assertTrue(any("pass3_missing_or_short_source_fidelity:opening_0s_match" in f for f in r_sf["fails"]))

            # Complete 3-pass skit + source audit must PASS
            good_skit = copy.deepcopy(bad_watches)
            good_skit["pass3"]["native_mp4_watch_count"] = 2
            Path(audit_file).write_text(json.dumps(good_skit), encoding="utf-8")
            r_ok = dwg.verify_audit(audit_dir)
            self.assertTrue(r_ok["ok"], f"Expected 3-pass skit PASS, got: {r_ok['fails']}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
