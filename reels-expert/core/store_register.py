"""register-1124 (Vincent Nov 24: "everything needs to go back together and only in a few DB, we might end up creating 100 duplicates"):
the store register: every state/*.json file belongs to ONE domain with ONE owner module. A popup or page reads a domain through its
owner; a new fact becomes a field in its owner's file. A file that matches no rule is unregistered, and the test
(tests/test_store_register_1124.py) goes red until it is placed here on purpose.
First matching rule wins. Rules are anchored regexes on the file name without ".json".
"""
from __future__ import annotations

import re
from pathlib import Path

STATE = Path(__file__).resolve().parent.parent / "state"

DOMAINS = [
    ("Models & positioning", "models.py · market_workshop · steer · pmf_ladder", [
        r"models", r"model_.*", r"steer", r"positioning_.*", r"pmf_.*", r"persona_reads", r"look_stamps", r"desire_pos_cards", r"brand_cores", r"projection_settings",
        r"persona_map", r"persona_exam"]),   # lights2-1202: persona_map.py, persona_exam.py
    ("Accounts", "accounts · account_pool · qual_flow · post_switch · profile_setup · today_view", [
        r"account_.*", r"accounts", r"qual_.*", r"setup_.*", r"warmup.*", r"post_switch", r"post_switch\.last-good", r"burner_pool", r"adspower_poster",
        r"profile_setup", r"own_profiles", r"rounds", r"handle_health", r"supply_accounts_watch", r"phone_watch", r"pixel_.*", r"insights_reader",
        r"phone_metrics"]),   # codefix-1129: phone_metrics.py (profile visits + US share per account per day, from the phone reader)
    ("Tests", "state.py campaigns · auto_tests · tests_board · slot_plan", [
        r"campaigns", r"test_.*", r"tests_board_cache", r"stage_a_.*", r"auto_tests", r"auto_verdict", r"auto_triage", r"auto_approve_policy",
        r"slot_plan", r"slot_plan_ledger",   # ap1129 SLOT: the switch (a person writes it) + the once-only ledger (slot_plan.step)
        r"production_.*", r"c2_candidates", r"cluster_choices", r"exploration", r"scale_holds", r"volume_regulator", r"winners", r"channel_results",
        r"warroom_decisions",
        r"iteration_tries", r"us_fit_rows"]),   # lights2-1202: iterate_view.py, us_fit_rows.py   # codefix-1129: war_decide.py (the Decide button log on a test ready to judge)
    ("Reels & making", "bridge DB · reel_factory · review_queue · higgsfield_step · remake_ok · usr_frame", [
        r"reel_.*", r"review_.*", r"remake_ok", r"higgsfield_.*", r"kling_elements", r"media_.*", r"usr_.*", r"gen_.*", r"jobs", r"job_exclusions",
        r"grok_.*", r"prepub_.*", r"prerender_check", r"rv_upscale", r"proof_frames", r"look_library", r"format_controls", r"formats",
        r"episode_cards", r"storyboard_packages", r"talking_head_route", r"handoff_rescue", r"make_reels_rewake", r"queue_drain",
        r"content_ok", r"repost_pipeline", r"whiteboard_reels", r"zernio_reel_reads", r"imported_posts", r"autopost.*", r"bonus_.*", r"fb_feed",
        # codefix-1129: identity_gate.py, job_draft.py (+ _compare), job_starter.py, machine_review.py, autopost.py (postgate_asked
        # ledger), rv_rename.py, slot_ready.py (+ _state), reel_labels.py (label_priority), post_signals/winner_milk (birdseye_signals switch)
        r"identity_gate", r"job_draft", r"job_draft_compare", r"job_starter", r"machine_review", r"machine_review_.*", r"postgate_asked", r"rv_rename",
        r"slot_ready", r"slot_ready_state", r"label_priority", r"birdseye_signals",
        # lights2-1202: asr_hosted.py, blind_reread.py, face_gemini.py, factory_settings.py, reviewer scores (review2), usfit_read.py,
        # video_frames.py, the Zernio Reel-read run record (reel_post / sensors_watch)
        r"asr_outage", r"blind_reread", r"blind_reread_log", r"face_gemini", r"factory_settings", r"reviewer_score_.*", r"usfit_read",
        r"usfit_read_log", r"video_frames", r"zernio_reads_run"]),
    ("Sources & clusters", "sourcing · source_clusters · market · trend", [
        r"source_.*", r"sourcing", r"supply_.*", r"label_clusters", r"market_.*", r"trend_.*", r"competitors", r"scrape_log", r"scan_seen",
        r"research_.*", r"claude_analysis", r"codex_analysis", r"feed_hygiene", r"upstream", r"upstream_health", r"pattern_batches", r"bank_actions",
        # codefix-1129: apify_intake.py (apify_usage), source_supply.py (auto_accept + _log), creator_feed.py (+ creator_candidates),
        # creator_screen.py (links, profiles), Market Machine (conquest, desire_map, desire_names via group_namer, our_proof,
        # trait_weights), us_check.py (source Reels US score), format_resort.py (label reader "other" re-sort)
        r"apify_usage", r"auto_accept", r"auto_accept_log", r"creator_feed", r"creator_candidates", r"creator_screen_links",
        r"creator_screen_profiles", r"conquest", r"desire_map", r"desire_names", r"our_proof", r"trait_weights", r"us_check",
        r"format_resort",
        r"verticals"]),   # upstream: upbank-1125 baseline + switches; BIRTHGATE: core/verticals.py (watching, joins, proposals)
    ("Stories & carousels", "stories · carousel_* · content_autopilot", [r"stor(y|ies)_.*", r"carousel_.*",
        r"content_autopilot", r"content_autopilot_ledger", r"carousels_hold"]),   # lights2-1202: carousel_plan.py   # ap1129 SWITCHON Nov 29: the carousel send switch + its once-only ledger
    ("Decisions", "problems.py · inbox · decide_thread", [
        r"problems", r"inbox_.*", r"question_defaults", r"answer_wakes", r"decide_threads", r"notice_cards", r"open_loop_cards", r"parent_cards"]),
    ("Money & funnel", "stacked · funnel_period · business · goals", [
        r"stacked_.*", r"funnel.*", r"business_.*", r"revenue_.*", r"retention_.*", r"net_.*", r"costs", r"expense_books.*", r"goals.*",
        r"okr_self_links", r"polaris_cache", r"capacity_check", r"sale_feed_health", r"bridge_.*", r"telegram", r"outside_services",
        r"link_daily",   # codefix-1129: link_daily.py (link-page visits and taps per account per day)
        r"owner_pnl", r"owner_finance", r"unit_money"]),   # lights2-1202: unit_money.py   # Dec 1 2026: core/owner_pnl.py, owner-only P&L + runway (root 0600, nothing reads them)
    ("Day, week, bots & system", "day planner · week_board · wake · doctor · system_tracker · game_events", [
        r"day_.*", r"daily_mits", r"my_day", r"plan_.*", r"week_.*", r"weekly_loop", r"war_map.*", r"calendar_.*", r"routine_schedules",
        r"wake_.*", r"team.*", r"ops_.*", r"doctor.*", r"system_.*", r"game_.*", r"hud_.*", r"push.*", r"stuck_watch", r"sensors_watch",
        r"autoloop.*", r"autopilot_.*", r"goal_loop", r"loops_.*", r"marketing_tasks", r"mcp_jobs", r"work_planning", r"task_closures",
        r"study_.*", r"sop_tick_log", r"how_we_work", r"morning_report_snapshots", r"roadmap_snapshot", r"battle_log", r"warroom_alerts",
        r"back_plan", r"assignments", r"change_log", r"failure_log", r"lessons_weekly", r"history", r"fix_size", r"dash_cache",
        r"rules_of_record", r"read_sync", r"reads_pending", r"pipeline_history",
        # codefix-1129: disk_clean.py, eng_loop.py (ledger, switches, tickets), watchdog.py, hud_focus.py (blocking_tags)
        r"disk_clean", r"eng_ledger", r"eng_loop_switches", r"eng_tickets", r"watchdog", r"blocking_tags",
        r"stop_alarms"]),   # lights2-1202: stop_alarms.py (phone alerts)
]
_COMPILED = [(d, o, [re.compile(rf"^(?:{p})$") for p in pats]) for d, o, pats in DOMAINS]


def owner(name: str) -> tuple[str, str] | None:
    """(domain, owner) for a state file name ("models.json" or "models"); None = unregistered."""
    n = re.sub(r"\.json$", "", Path(name).name).lstrip(".")   # a hidden helper file belongs with its name's domain
    for d, o, pats in _COMPILED:
        if any(p.match(n) for p in pats):
            return d, o
    return None


def unregistered(folder: Path | None = None) -> list:
    return sorted(p.name for p in (folder or STATE).glob("*.json") if owner(p.name) is None)


def table(folder: Path | None = None) -> dict:
    out: dict = {}
    for p in sorted((folder or STATE).glob("*.json")):
        o = owner(p.name)
        out.setdefault(o[0] if o else "UNREGISTERED", []).append(p.name)
    return out
