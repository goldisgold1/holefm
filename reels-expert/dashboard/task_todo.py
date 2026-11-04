"""What to do wording (owner 2026-10-22: "I want all the tasks to name exactly what to do, or work with Dot, instead of
being vague"). Adds `missing` (the exact gap, in numbers) and `todo` (the exact action) to the automatic goal tasks in a
/api/work-planning response, from the cached Goals week. Read only; never stored. Lives here, not in core/work_planning.py
or core/operating_state.py, because those two files are hash-pinned by the hole.fm connector (editing them breaks the
connector's tools/list until a release re-pins them)."""
from __future__ import annotations

import re

COUNTED_BY_ZERNIO = ("normal_reels", "trial_reels")


def _bare(label) -> str:
    return re.sub(r"\s+posted$", "", str(label or ""))


def _goal_text(rid: str, v: dict) -> tuple[list[str], str] | None:
    parts = rid.split(":")
    if len(parts) < 3 or parts[0] != "goal":
        return None
    metric, ident = parts[1], parts[2]
    rows = {r.get("metric"): r for r in v.get("output") or []}
    if metric == "carousel_assets":
        row = rows.get("carousels") or {}
        g = next((g for g in ((row.get("production") or {}).get("groups") or []) if str(g.get("id")) == ident), None)
        if not g:
            return None
        hs = ", ".join(g.get("handles") or [])
        n = f"{g.get('target', 0):g}"
        return ([f"An approved pack of {n} unique carousel assets for {hs} - none recorded this week"],
                f"Make {n} carousel assets (one shared set for {hs}), get them approved, then click Done and paste the pack link as evidence")
    row = rows.get(metric)
    if not row:
        return None
    a = next((a for a in row.get("accounts") or [] if a.get("id") == ident), None)
    if not a:
        return None
    label, left = _bare(row.get("label") or metric), max(float(a.get("target") or 0) - float(a.get("actual") or 0), 0)
    if metric == "carousels":
        return ([f"{left:g} more carousel placements on {a['handle']} ({a['actual']:g} of {a['target']:g} posted this week)"],
                f"Post this week's carousels on {a['handle']}, then log each one in Goals > Log posts made outside Zernio "
                "(carousels posted through Zernio are not counted automatically yet)")
    missing = [f"{left:g} more {label} on {a['handle']} this week ({a['actual']:g} of {a['target']:g} so far; "
               f"about {float(a.get('expected') or 0):g} expected by today)"]
    if metric in COUNTED_BY_ZERNIO:
        return missing, f"Post {left:g} {label} on {a['handle']} through Zernio; they count by themselves"
    return missing, (f"Post the {label} on {a['handle']} and log each one in Goals > Log posts made outside Zernio "
                     f"({label} posted through Zernio are not counted automatically yet)")


def annotate(body):
    """Add missing / todo to every goal task found anywhere in a work-planning response. Never raises."""
    try:
        import goals as G
        v = G.cached_view() or {}
    except Exception:
        return body
    if not (v.get("week") or {}).get("current"):
        return body

    def walk(o):
        if isinstance(o, dict):
            key = o.get("source_key")
            if isinstance(key, str) and key.startswith("rule:goal:") and "todo" not in o:
                try:
                    got = _goal_text(key[5:], v)
                except Exception:
                    got = None
                if got:
                    o["missing"], o["todo"] = got
            for x in o.values():
                walk(x)
        elif isinstance(o, list):
            for x in o:
                walk(x)
    walk(body)
    return body
