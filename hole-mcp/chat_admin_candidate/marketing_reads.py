"""Extra Marketing READ tools (owner-approved 2026-10-18), run under the existing MCP read guard.

Each calls the same reels-expert core function the dashboard page uses. The guard blocks
writes, subprocesses and network, so a function that needs a provider refresh fails closed.
"""
import json
from hole_mcp.backend import read_guard

ID = {"type": "string", "minLength": 1, "maxLength": 160, "pattern": "^[A-Za-z0-9_.:@-]+$"}
PAGE = {"limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 20},
        "offset": {"type": "integer", "minimum": 0, "maximum": 10000, "default": 0}}
MAX_BYTES = 60000


def obj(props, required=()):
    return {"type": "object", "properties": props, "required": list(required), "additionalProperties": False}


def _page(rows, a):
    limit, offset = a.get("limit", 20), a.get("offset", 0)
    return {"items": rows[offset:offset + limit], "total": len(rows), "offset": offset,
            "next_offset": offset + limit if offset + limit < len(rows) else None}


def _bounded(value):
    raw = json.dumps(value, default=str, ensure_ascii=False)
    if len(raw) <= MAX_BYTES:
        return value
    return {"truncated": True, "bytes": len(raw), "note": "Result too large; narrow the request (section, profile_id, limit).",
            "preview": raw[:MAX_BYTES // 2]}


def _cohort(b, profile_id=None):
    """Owner 2026-10-25 (Growth): the first-PPV buyer cohort per account, from the saved funnel-period cache (Stacked
    marketingStats via the Chatting API: subscribers whose first subscription is in the period and whose 7 days have
    passed = subscribersMatured7d, and how many of THOSE bought a first PPV within their 7 days = firstPpvBuyersMatured7d).
    Never estimated: a missing value is null with the reason."""
    try:
        shared = b._m("funnel_period")._shared()
    except Exception:
        shared = {}
    latest = {}
    for key, hit in (shared or {}).items():
        parts = str(key).split("|")
        if len(parts) < 2 or not isinstance(hit, (list, tuple)) or len(hit) != 2 or not isinstance(hit[1], dict):
            continue
        if parts[1] not in latest or hit[0] > latest[parts[1]][0]:
            latest[parts[1]] = hit
    if not latest:
        return {"accounts": [], "reason": "No saved funnel-period read yet (the hourly funnel job has not written its cache)."}
    rows = {}
    for per in ("7", "30", "all"):
        if per not in latest:
            continue
        payload = latest[per][1]
        for acc in payload.get("accounts") or []:
            pid = acc.get("profile_id")
            if profile_id and pid != profile_id:
                continue
            row = rows.setdefault(pid, {"profile_id": pid, "handle": acc.get("handle"),
                                        "stage": (acc.get("stage") or {}).get("key"), "periods": {}, "bio_link_taps": {}})
            values, gaps = acc.get("values") or {}, [str(g) for g in acc.get("gaps") or []]
            _tap = values.get("link_taps")   # v163: an account fact (any stage); None = not read
            if _tap is None:   # v165: an account not in Production keeps its Zernio read under preview.steps
                _tap = next((s.get("value") for s in (((acc.get("preview") or {}).get("steps") or []) + (acc.get("steps") or []))
                             if isinstance(s, dict) and s.get("key") == "link_taps" and s.get("value") is not None), None)
            row["bio_link_taps"][per] = _tap
            subs, buyers = values.get("subscribers_matured7d"), values.get("first_ppv_matured7d")
            out = {"from": (payload.get("period") or {}).get("from"), "to": (payload.get("period") or {}).get("to"),
                   "generated_at": payload.get("generated_at"), "in_production": bool(acc.get("applicable")),
                   "subscribersMatured7d": subs if acc.get("applicable") else None,
                   "firstPpvBuyersMatured7d": buyers if acc.get("applicable") else None, "first_buyer_cvr_pct": None, "reason": None}
            if not acc.get("applicable"):
                pv = next((c for c in ((acc.get("preview") or {}).get("checks") or []) if c.get("key") == "first_buyer_cvr"), {})
                out["preview_subscribersMatured7d"] = (pv.get("sample") or {}).get("value")
                out["reason"] = ("Not counted: this account has no protected Production cluster, so the cohort is not scored"
                                 " (preview_subscribersMatured7d is context only; the first-PPV count is not saved for"
                                 " pre-Production accounts).")
                miss = [g for g in gaps + [str(g) for g in (acc.get("preview") or {}).get("gaps") or []] if "Stacked" in g]
                if miss:
                    out["reason"] += " Also: " + "; ".join(sorted(set(miss)))
            elif subs is None or buyers is None:
                why = [g for g in gaps if "Stacked" in g or "cohort" in g or "PPV" in g or "subscri" in g.lower()]
                out["reason"] = "; ".join(why) or "Stacked did not return a matured 7-day cohort for this account and period."
            elif subs:
                out["first_buyer_cvr_pct"] = round(buyers / subs * 100, 2)
            row["periods"][per] = out
    return {"source": "state/funnel_period_cache.json (hourly funnel-period job; Stacked + Chatting API, no estimate)",
            "accounts": list(rows.values())}


TAPS_SOURCE = ("Instagram account insights: website_clicks (taps on the bio website link) via Zernio, read hourly by the"
               " funnel-period job; never bridge or link-page clicks (those are marketing_link_stats). null = not read.")


def _kpis(b, a, p=None):
    layers = b._m("funnels").stage_kpi_layers(a.get("profile_id"))
    cohort = _cohort(b, a.get("profile_id"))
    taps = {"source": TAPS_SOURCE, "accounts": [{"profile_id": r["profile_id"], "handle": r.get("handle"), **{
        ("last_" + k + "_days" if k != "all" else "all_time"): v for k, v in (r.get("bio_link_taps") or {}).items()}}
        for r in cohort.get("accounts") or []]}
    for r in cohort.get("accounts") or []:
        r.pop("bio_link_taps", None)
    return ({**layers, "bio_link_taps": taps, "first_buyer_cohort": cohort} if isinstance(layers, dict)
            else {"layers": layers, "bio_link_taps": taps, "first_buyer_cohort": cohort})
def _business(b, a, p=None): return b._m("business_state").route()
def _my_reels(b, a, p=None): return b._m("zernio_insights").view(a.get("profile_id"))


def _schedule(b, a, p=None):
    view = b._m("reel_schedule").view(a.get("profile_id"))
    batches = view.get("batches") if isinstance(view, dict) else None
    if isinstance(batches, list):
        return {**{k: v for k, v in view.items() if k != "batches"}, "batches": _page(batches, a)}
    return view


def _operating(b, a, p=None):
    # Same guard-safe cached projection marketing_snapshot uses (no work plan, campaigns lock, approved bridge read).
    state = {k: v for k, v in b._snapshot(p).items() if k != "_raw_campaigns"}
    section = a.get("section")
    if not section:
        return {"generated_at": state.get("generated_at"), "macro": state.get("macro"), "bottleneck": state.get("bottleneck"),
                "sections": sorted(k for k in state if not k.startswith("_")),
                "note": "Call again with section=<name> for one section."}
    if section not in state or section.startswith("_"):
        return {"error": "unknown_section", "sections": sorted(k for k in state if not k.startswith("_"))}
    return {"generated_at": state.get("generated_at"), "section": section, "value": state[section]}


def _link_stats(b, a, p=None):
    code, payload = b._m("bridge_admin").stats(a.get("from"), a.get("to"), a.get("account_id"))
    return {"status": code, "stats": payload}


DATE = {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"}

TOOLS = {
    "marketing_link_stats": ("Read link-page (scarlettroses.com) click/visit stats per page and link for a date range (YYYY-MM-DD), optionally for one account_id.",
                             obj({"from": DATE, "to": DATE, "account_id": ID}), _link_stats),
    "marketing_funnel_kpis": ("Read the funnel stage KPI layers (defaults, universal, per-account overrides, effective targets) for all accounts or one profile_id, plus bio_link_taps per account (last 7 / 30 days, all time; source: Instagram account insights website_clicks via Zernio, never bridge clicks) and first_buyer_cohort: per account and period (7 / 30 / all) subscribersMatured7d (first subscriptions in the period whose 7 days have passed) and firstPpvBuyersMatured7d (how many of them bought a first PPV within 7 days), from the saved funnel read; null with a reason when not counted or missing (never estimated).",
                              obj({"profile_id": ID}), _kpis),
    "marketing_reel_schedule": ("Read scheduled/tracked Reel batches with publication and qualification tracking, paged; optional profile_id.",
                                obj({"profile_id": ID, **PAGE}), _schedule),
    "marketing_my_reels": ("Read saved Zernio Reel insights per account and their Tests (saved data only; no live Zernio fetch); optional profile_id.",
                           obj({"profile_id": ID}), _my_reels),
    "marketing_business_state": ("Read the current business state route: active Test, gate status, evidence result, next action and reason.",
                                 obj({}), _business),
    "marketing_operating_state": ("Read the full operating state. Without section: macro, bottleneck and the list of sections; with section: that one section (journey, phases, tests, accounts, ...).",
                                  obj({"section": {"type": "string", "minLength": 1, "maxLength": 64, "pattern": "^[A-Za-z0-9_]+$"}}), _operating),
}


def install(catalog):
    backend = catalog.backend
    for name, (description, schema, fn) in TOOLS.items():
        if name in catalog.tools:
            raise ValueError("Marketing read tool collides with an existing tool")

        def handler(p, a, fn=fn):
            p.require("marketing.read")
            if fn is _operating:
                value = fn(backend, a, p)
            elif fn is _link_stats:
                with read_guard(allow_local_bridge=backend.config.get("allow_local_bridge_reads", False)):
                    value = fn(backend, a, p)
            else:
                with read_guard():
                    value = fn(backend, a, p)
            return {"data": _bounded(value), "_freshness": {"provider_observed_at": None, "note": "Saved dashboard data; no provider refresh"}}

        catalog.add(name, description, schema, "marketing.read", handler, read_only=True, destructive=False, open_world=False)
