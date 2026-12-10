"""answer_key (sourcing2-1202 C-SL19; decision A34, Dec 2 2026): the one definition of a bot write.

Bots write through the connector signed as Vincent ("mcp:Vincent"), so a signature never proves a person wrote a label. A write whose
request id starts with a bot name (market-, gold-, grok-) is a bot write and never counts as Vincent's or Elle's label in any answer
key (his gold rows, his look labels, the persona exam, the label key). Separate sign-ins per bot stay Vincent's call (new tokens)."""
from __future__ import annotations

BOT_PREFIXES = ("market-", "gold-", "grok-", "labeller-")   # labeller-1202: the Labeller agent never writes his key


def bot_write(row) -> bool:
    return isinstance(row, dict) and str(row.get("request_id") or "").startswith(BOT_PREFIXES)
