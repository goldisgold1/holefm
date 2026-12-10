"""fix1201 batchB (owner Dec 1 2026): competitor carousel and Story idea scraping run "on the same plan as Reels": with the monthly
market round and its triggers, not every few minutes; a person's Refresh now still works.

read(state_dir, now) is the one question the burner scrapers of competitor carousels (core/carousel_sources) and Story ideas
(core/story_inspo) ask before reading a creator on their own: {"on", "round", "asked"} from core/apify_intake.scrape_plan, which owns
the off switch (state/upstream.json switches.market_scrape) and the market round log, plus the Refresh now presses on Sourcing.
A separate small module so the Story scraper reads the plan without the Story code naming the paid reader (its guard test keeps
Story scraping on our own burner). Anything unreadable = off, no round, no ask: only what people queue themselves runs."""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))


def read(state_dir=None, now=None) -> dict:
    try:
        import apify_intake as AI
        p = AI.scrape_plan(state_dir, now)
        return {"on": bool(p["on"]), "round": p.get("round"), "asked": dict(p.get("asked") or {})}
    except Exception:  # noqa: BLE001  the plan cannot be read: nothing extra is read
        return {"on": False, "round": None, "asked": {}}
