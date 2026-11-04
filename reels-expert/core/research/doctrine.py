"""Batch doctrine manifest used by phase-0/1 research tooling."""

BATCH_DOCTRINE = {
    "version": 1,
    "name": "icp-positioning-research",
    "required_tools": [
        "competitor_profile_get",
        "competitor_reels_get",
        "reel_inspect",
        "comment_sample_get",
        "competitor_row_save",
        "research_rows_get",
    ],
    "defaults": {
        "recent_count": 10,
        "older_strong_count": 3,
        "include_carousels": True,
        "profile_screenshot_count": 1,
        "grid_screenshot_count": 3,
    },
    "policy": [
        "public_data_only",
        "no_paid_models_without_explicit_approval",
        "append_only_research_events",
        "no_uncategorized_injection",
    ],
}
