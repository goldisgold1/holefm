"""Live Stacked revenue READ tools (owner-approved 2026-10-18) via the loopback holeai-stacked-read helper."""
import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from hole_mcp.security import Fault

TOKEN_FILE = Path("/opt/hole-mcp/private/stacked-read.token")
BASE = "http://127.0.0.1:8798"
ID = {"type": "string", "minLength": 1, "maxLength": 160, "pattern": "^[A-Za-z0-9_.:@-]+$"}
PERIOD = {"enum": ["day", "week", "month", "year", "all"], "default": "month"}


def obj(props, required=()):
    return {"type": "object", "properties": props, "required": list(required), "additionalProperties": False}


def _get(path, params):
    token = TOKEN_FILE.read_text().strip()
    url = BASE + path + "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v not in (None, "")})
    req = urllib.request.Request(url, headers={"x-stacked-read-token": token}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise Fault("stacked_read_failed", "Stacked revenue read failed (%s)" % e.code, 503) from None
    except Exception:
        raise Fault("stacked_read_unavailable", "The Stacked revenue helper is unavailable", 503) from None


def _creator(p, a):
    cid = a.get("creator_id")
    if cid is None:
        cids = [c for c in p.creator_ids if c.startswith("st_")]
        if len(cids) != 1:
            raise Fault("invalid_arguments", "creator_id is required", 400)
        cid = cids[0]
    if cid not in p.creator_ids:
        raise Fault("creator_not_granted", "That creator is not granted to this connection", 403)
    return cid


TOOLS = {
    "chatting_stacked_revenue_overview": (
        "Live Stacked revenue per linked creator for a period: total, subscriptions, messages, tips, posts, referrals, count.",
        obj({"period": PERIOD}),
        lambda p, a: _get("/analytics", {"period": a.get("period", "month")})),
    "chatting_stacked_revenue_detail": (
        "Live Stacked revenue detail for one creator and period: gross vs previous, by type, price brackets, paying fans, top fans, new vs returning, LTV, daily revenue and new-subscriber trends.",
        obj({"creator_id": ID, "period": PERIOD}),
        lambda p, a: _get("/detail", {"creator": _creator(p, a), "period": a.get("period", "month")})),
    "chatting_stacked_transactions": (
        "Live Stacked transactions for one creator, a page at a time (pass cursor for the next page; optional type filter).",
        obj({"creator_id": ID, "cursor": {"type": "string", "maxLength": 512},
             "type": {"enum": ["ppv_message", "tip", "subscription", "membership", "post", "collection"]}}),
        lambda p, a: _get("/transactions", {"creator": _creator(p, a), "cursor": a.get("cursor"), "type": a.get("type")})),
    "chatting_stacked_fan_spend": (
        "Live Stacked spend per fan for one creator over the last year: total, PPV, tips, subscriptions, highest and last purchase.",
        obj({"creator_id": ID}),
        lambda p, a: _get("/spend", {"creator": _creator(p, a)})),
    "chatting_stacked_fan_sales": (
        "Live Stacked purchases of one fan (plus offers the AI sent that are not bought yet) for one creator.",
        obj({"creator_id": ID, "fan_id": ID}, ["fan_id"]),
        lambda p, a: _get("/fan-sales", {"creator": _creator(p, a), "fan": a["fan_id"]})),
}


def install(catalog):
    for name, (description, schema, fn) in TOOLS.items():
        if name in catalog.tools:
            raise ValueError("Stacked read tool collides with an existing tool")

        def handler(p, a, fn=fn):
            p.require("chatting.analytics.read")
            if p.role != "owner":
                raise Fault("owner_only", "Stacked revenue is owner-only", 403)
            return {"data": fn(p, a), "_freshness": {"provider_observed_at": "live", "note": "Read live from Stacked (read-only)"}}

        catalog.add(name, description, schema, "chatting.analytics.read", handler,
                    read_only=True, destructive=False, open_world=True)
