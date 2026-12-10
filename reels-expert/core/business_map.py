"""Business Map (doctor-1118; Vincent 2026-11-18 grill: one map, every page reads it). Per business (model) -> station -> quota, KPI,
owners. Quotas change only through the rules book (Monday window); owners may be changed by Vincent or Elle (War Map).
One file: state/business_map.json (written from DEFAULT the first time). Spec: docs/superpowers/specs/2026-11-18-station-doctor-design.md"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = Path(os.environ.get("BUSINESS_MAP_FILE") or ROOT / "state" / "business_map.json")
STATIONS = ("sources", "made", "review", "posted", "views", "pvr")   # the traffic line; clicks/buyers unlock after PVR is validated

DEFAULT = {
    "v": 1,
    "words": "Vincent 2026-11-18 (grill): 6 Production + 12 trials per account per day; Review within 24 h; views 1,167 per Reel; "
             "US 30%; PVR 2.5%; owners as below. Vivian has no line until she launches.",
    "businesses": {
        "M1": {"name": "Scarlett", "stage": "production", "stations": {
            "sources": {"quota": {"stock_weeks": 2, "per_cluster": 14}, "owners": {"bot": "strategist", "human": "Vincent"}},
            "made": {"quota": {"per_account_day": 6, "trials_per_account_day": 12}, "owners": {"bot": "producer", "human": "Vincent"}},
            "review": {"quota": {"decide_within_h": 24}, "owners": {"bot": "producer", "human": "Elle"}},
            "posted": {"quota": {"per_account_day": 6, "trials_per_account_day": 12}, "owners": {"bot": "publisher", "human": "Elle"}},
            "views": {"quota": {"per_reel": 1167}, "kpi": {"us_share_pct": 30}, "owners": {"bot": "strategist", "human": "Vincent"}},
            "pvr": {"quota": {"rate_pct": 2.5}, "owners": {"bot": None, "human": "Elle"}, "judge": "Vincent"},
        }},
        "M2": {"name": "Vivian", "stage": "setup", "stations": {}},
    },
}


def load() -> dict:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
        if isinstance(d, dict) and d.get("businesses"):
            return d
    except (OSError, ValueError):
        pass
    return copy.deepcopy(DEFAULT)


def write_default() -> bool:
    """First run only: never overwrites an existing map."""
    if FILE.exists():
        return False
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_name(FILE.name + ".tmp")
    tmp.write_text(json.dumps(DEFAULT, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, FILE)
    return True


def _st(bm: dict, model: str, station: str) -> dict:
    return ((bm.get("businesses") or {}).get(model) or {}).get("stations", {}).get(station) or {}


REEL_LIMITS = {"per_account_day": "prod_reels_per_account_day", "trials_per_account_day": "trial_reels_per_account_day"}


def reel_limits() -> dict:
    """wrapup-1202 C-MN09: the per-account Reel limits from their one home, core/steer.LIMITS (ap1129 L1, Nov 29: R-PACE / R-POST-CAP
    = 4 Production Reels a day per account; trials 12). {} when steer cannot be read (the map's own numbers are used, flagged)."""
    try:
        import steer as _ST
        lim = getattr(_ST, "LIMITS", {}) or {}
        return {k: lim[v] for k, v in REEL_LIMITS.items() if isinstance(lim.get(v), int) and not isinstance(lim.get(v), bool)}
    except Exception:  # noqa: BLE001
        return {}


def quota(bm: dict, model: str, station: str) -> dict:
    q = dict(_st(bm, model, station).get("quota") or {})
    if station in ("made", "posted") and any(k in q for k in REEL_LIMITS):   # C-MN09: never the map's own copy of these
        lim = reel_limits()
        for k in REEL_LIMITS:
            if k in q and k in lim:
                q[k] = lim[k]
    return q


def owner(bm: dict, model: str, station: str) -> dict:
    o = _st(bm, model, station).get("owners") or {}
    return {"bot": o.get("bot"), "human": o.get("human")}


def stations(bm: dict, model: str) -> list[str]:
    st = ((bm.get("businesses") or {}).get(model) or {}).get("stations") or {}
    return [s for s in STATIONS if s in st]


# ---------------------------------------------------------------- org-1203 (Vincent Dec 3, approved org shape): the one owner list
# Every owner of a check, KPI, scorecard row or push scenario is written in state/business_map.json: under the station that owns the
# number (businesses.<model>.stations.<st>.{checks,kpis,scores,push}) or under other_owners. Readers call owner_of(); none keeps its own.
KINDS = ("checks", "kpis", "scores", "push")
BOT_LABEL = {"strategist": "Strategist", "producer": "Producer", "publisher": "Publisher", "labeller": "Labeller", "market": "Market bot",
             "rosie": "Rosie", "story_maker": "Story Maker", "carousel_maker": "Carousel Maker", "chatbot": "Chatbot", "analyst": "Analyst",
             "chief": "COS", "coder": "Coder", "growth": "Growth", "image_producer": "Image Producer"}


def all_stations(bm: dict, model: str = "M1") -> dict:
    """Every station of a model with its owners (the traffic line + org-1203's labels, market map, account health, Stories, Carousels,
    chat, tests)."""
    return dict(((bm.get("businesses") or {}).get(model) or {}).get("stations") or {})


def label(bm: dict, bot: str | None) -> str:
    return str(((bm.get("bot_labels") or {}).get(bot)) or BOT_LABEL.get(bot) or bot or "")


def owner_of(kind: str, key: str, model: str = "M1", bm: dict | None = None) -> dict | None:
    """-> {"station", "bot", "human", "label"} for a check / kpi / score / push key, or None when the map does not name it.
    label: the owner as the pages print it. A station owner reads "<Bot>" (its human is in "human"); chat reads "Vincent + Chatbot"
    (Vincent chats with the whales himself, so a push goes to him). other_owners entries carry their label (push: a bot id)."""
    bm = bm if bm is not None else load()
    kind = kind if kind in KINDS else {"check": "checks", "kpi": "kpis", "score": "scores"}.get(kind, kind)
    for st, s in all_stations(bm, model).items():
        if key in (s.get(kind) or []):
            o = s.get("owners") or {}
            lab = "Vincent + Chatbot" if st == "chat" else label(bm, o.get("bot")) or str(o.get("human") or "")
            return {"station": st, "bot": o.get("bot"), "human": o.get("human"), "label": lab}
    oth = (bm.get("other_owners") or {}).get(kind) or {}
    if key in oth:
        v = oth[key]
        if kind == "push":
            return {"station": None, "bot": v, "human": None, "label": label(bm, v)}
        return {"station": None, "bot": None, "human": None, "label": str(v or "")}
    if kind == "kpis":   # a Morning Report row built from a scorecard row has the scorecard's owner
        return owner_of("scores", key, model, bm)
    return None


def owner_label(kind: str, key: str, default: str = "", model: str = "M1", bm: dict | None = None) -> str:
    o = owner_of(kind, key, model, bm)
    return o["label"] if o else default
