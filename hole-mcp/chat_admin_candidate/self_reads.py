"""Extra Self READ tools (owner-approved 2026-10-18) via the existing read-only Self workspace."""
DATE = {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"}
PAGE = {"limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 20},
        "offset": {"type": "integer", "minimum": 0, "maximum": 10000, "default": 0}}


def obj(props):
    return {"type": "object", "properties": props, "required": [], "additionalProperties": False}


TOOLS = {
    "self_sleep_overview": ("sleep", "Read the Self sleep overview for a date (default today): today, current, recent nights and 7-day averages.", obj({"date": DATE})),
    "self_time_report": ("time", "Read the Self time-tracking report for the N days ending on date (default 7 days to today): totals, daily totals, by label, focus evidence and paged entries.",
                         obj({"date": DATE, "days": {"type": "integer", "minimum": 1, "maximum": 31, "default": 7}, **PAGE})),
    "self_performance_overview": ("performance", "Read the Self performance overview for a date: current state plus the last N weeks (default 4).",
                                  obj({"date": DATE, "weeks": {"type": "integer", "minimum": 1, "maximum": 12, "default": 4}})),
    "self_accounting_dashboard": ("accounting", "Read your Self accounting dashboard for a month (default this month): books, accounts, categories, budgets, budget goals and paged entries. Read-only; nothing is posted.",
                                  obj({"month": {"type": "string", "pattern": r"^\d{4}-\d{2}$"}, "book_id": {"type": "string", "maxLength": 160}, **PAGE})),
    "self_money_summary": ("accounting_summary", "Read your Self money summary: balance, cumulative net profit, this month's revenue and net profit, average monthly revenue and reward allowance.",
                           obj({})),
}


def install(catalog):
    backend = catalog.backend
    for name, (op, description, schema) in TOOLS.items():
        if name in catalog.tools:
            raise ValueError("Self read tool collides with an existing tool")

        def handler(p, a, op=op):
            p.require("self.read")
            return {"data": backend.node.call("self_extra." + op, p, a), "_freshness": {"provider_observed_at": None, "note": "Saved Self data, read-only"}}

        catalog.add(name, description, schema, "self.read", handler, read_only=True, destructive=False, open_world=False)
