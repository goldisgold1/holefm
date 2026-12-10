"""elle_guard (lights3-1202, finish list C-HB15; decision A60: "Elle's login loses money and positioning pages only; her work pages stay
(Board, Review, her COO HUD, Stories and carousel supply, profile setup)"; LAUNCH_BRIEF: never show Elle money or positioning numbers).

A route guard at the dashboard's door (dashboard/app.py do_GET / do_POST / do_HEAD call blocked() first). Only a request signed in as
Elle (HoleAI's X-Holeai-Mkt-User, which Caddy sets from the sign-in check and strips from browsers) is checked; Vincent, bots and
local tokens are not touched. The lists come from the dashboard's own routes (app.py paths and /assets/hole/*.html pages, Dec 2):

  money        the money and NET views, goals with NET, costs and spend caps, chat money, the CEO conquer view, the live
               money dashboard, bets with budgets, the funnel (subscribers, buyers, NET)
  positioning  the market map and its cards / plans / supply, desire-to-position, model-after, brand cores, market research
  pages        Funnel & Money, Goals, Positioning, Finding PMF, Chat loop

Her work pages stay open: Board (/api/today/v1, /api/bank/v1, /api/chain/v1, board.html), Review (/api/review/v1/, /api/coo/v1/review),
COO HUD and board (/api/coo/v1*), Stories and carousel supply (/api/sourcing/v1/, /api/story-inputs/v1, /api/carousels/week),
profile and account setup (/api/profile-setup/v1, /api/account-setup), her day (/api/day/v1, /api/conquer/v1/me, /api/warmap/v2/today),
inbox and decisions. The PMF ladder API stays (it already strips her numbers: core/pmf_ladder api_get, ap1128 Task 0.6).
"""
from __future__ import annotations

MONEY = ("/api/money/v1/", "/api/business-view", "/api/business-state", "/api/goals", "/api/autoloop/costs", "/api/settings/v1/caps",
         "/api/chatloop/v1", "/api/chat-loop/", "/api/conquer/v1/", "/api/dash/v1/", "/api/dash/v2/", "/api/polaris", "/api/roadmap",
         "/api/warmap/v1/bets", "/api/warmap/v2/bets", "/api/funnel")
POSITIONING = ("/api/market", "/api/desire-pos", "/api/model-after/v1", "/api/brand-cores", "/api/brand-store/v1", "/api/research/")
PAGES = ("/assets/hole/funnel-money.html", "/assets/hole/goals.html", "/assets/hole/positioning.html", "/assets/hole/pmf.html",
         "/assets/hole/chatloop.html")
ALLOW = ("/api/conquer/v1/me",)   # her own day (hf-myday)


def blocked(person: str | None, path: str) -> str | None:
    """Pure. The refusal for Elle on a money or positioning route; None = allowed (anyone else, or one of her pages)."""
    if person != "Elle":
        return None
    p = str(path or "")
    if any(p == a or p.startswith(a + "?") for a in ALLOW):
        return None
    if any(p.startswith(m) for m in MONEY):
        return "This page shows money: it is Vincent's view."
    if any(p.startswith(m) for m in POSITIONING) or p in PAGES:
        return "This page shows money or positioning: it is Vincent's view."
    return None
