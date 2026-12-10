# Archived tests (Coder, Nov 15 2026, docs/test-triage-2026-11-15.md)
Moved here, not deleted. One line each: why.
- test_body_match_off_20261110, test_final_fail_20261109, test_no_text_line_20261109, test_owner_ok_ecid_20261109, test_prerender_gate_20261110, test_row_gate_20261109, test_story_background_20261109, test_usr_frame_pick_20261109, test_usr_frame_rawframe_20261109, test_usr_rules_20261109: one-off break-test scripts that need file paths on argv; not unit tests.
- test_carousel_sources, test_carousel_wake, test_prepub_v246, test_usr_late_v246: one-off scripts that run against /root/v245 or /root/v246 sandboxes, which no longer exist.
- test_gpt_image_defaults: checks the kie gpt_image_edit / sunburst defaults, but config_loader.model() now reads GPT image models only from wavespeed.models, which has no gpt_image_edit entry; the feature this pinned is gone from config (Nov 15, 1115t).
- test_make_reels_reask_20261110: compared old vs new wake_dispatch._ctrlfix_rearm against a .bak and a config key (make_reels_reask) that are gone; _ctrlfix_rearm now takes 2 args (Nov 15, 1115t).
