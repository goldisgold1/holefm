"""Saved revenue READ tool (owner-approved 2026-10-18). Live Stacked revenue is not exposed."""
ID = {"type": "string", "minLength": 1, "maxLength": 160, "pattern": "^[A-Za-z0-9_.:@-]+$"}


def install(catalog):
    backend = catalog.backend
    name = "chatting_telegram_revenue"
    if name in catalog.tools:
        raise ValueError("Revenue tool collides with an existing tool")

    def handler(p, a):
        p.require("chatting.analytics.read")
        return {"data": backend.node.call("telegram_revenue.read", p, a), "_freshness": {"provider_observed_at": None, "note": "Saved HoleAI records only; no Telegram/DropFans/Stacked API call"}}

    catalog.add(name, "Read Telegram revenue (purchases incl. confirmed DropFans sales, and tips) for your creators over a period: gross, previous period, by type, paying fans, top fans, LTV and daily trend. Saved data only.",
                {"type": "object", "properties": {"period": {"enum": ["day", "week", "month", "year", "all"], "default": "month"}, "creator_id": ID},
                 "required": [], "additionalProperties": False},
                "chatting.analytics.read", handler, read_only=True, destructive=False, open_world=False)
