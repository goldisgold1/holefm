"""
Funnel + Campaign engine — the acquisition math for the Command Center.

Two features share ONE engine:
  1. PER-SOCIAL-PROFILE FUNNEL — each social profile (an IG/FB account) is its own funnel:
        Views -> Profile Visits -> Link Clicks -> Card Clicks -> Fanvue Clicks -> Subs
     with a conversion % on every step (the master formula: Output / Input * 100). Universal
     stats on top: Revenue, Profit, Subs. "Total-per-platform" (All Instagram / All Facebook)
     aggregates every profile on that platform.
  2. CAMPAIGNS (A/B tests) — Reel tests remain scoped to one profile. Funnel tests may select one
     or more account funnels while keeping every account result separate and naming the shared
     destination explicitly. A pooled result is supplementary and never erases account evidence.

The A/B model is grounded in the operator's "Iterative Darwinian Acquisition" method:
  - 4 STAGES: Formulate Hypothesis -> Test -> Observe Results -> Iterate.
  - CETERIS PARIBUS: vary exactly ONE "needle-mover" variable per generation.
  - Versions = generations; V1 = the common ancestor.
  - MODIFICATION LEVEL chosen by how far the result is from KPI: Slight (close) / Moderate / Complete (dead).
  - PRIMARY metric = the step directly attributable to the tested variable; SECONDARY = the
    downstream Polaris. Rule: if Secondary is in KPI, don't touch it — scale ("don't fuck with it").
  - SAMPLE GUARD (regression to the mean): don't judge a variant until it has >= sample_min data points.

Data sources feed the steps but live elsewhere: IG insights (views/profile_visits) in core/insights.py;
link/card clicks + fanvue clicks/subs/revenue in the funnel store (state.py), filled by core/funnel_scan.py
or manual entry. This module is pure computation over whatever data exists (missing steps -> None -> "—").
"""
from __future__ import annotations
import time
import math
from datetime import date, datetime, timezone, timedelta
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config_loader as C
import state as S
import iterative_ofm as OFM
import carousel_ofm as CO
import formal_repair as FR
import reel_lineage as RL
import usr_workflow as U
import test_design as TD
import fresh_accounts as FA
OW = FA.OW

ROOT = Path(__file__).resolve().parent.parent

OFM_STAGE_LABELS = [
    {"id": "account_qualification", "name": "Account Qualification"},
    {"id": "stage_a", "name": "Stage A - validate Vertical x Format"},
    {"id": "stage_b", "name": "Stage B - fresh EC supply"},
    {"id": "c1", "name": "C1 - treatment optimization"},
    {"id": "c2", "name": "C2 - matched Format test"},
    {"id": "production", "name": "Protected Production"},
    {"id": "usr_repair", "name": "USR repair"},
    {"id": "pvr_repair", "name": "PVR repair"},
    {"id": "funnel_path", "name": "Funnel Path - Macro 7"},
    {"id": "destination_conversion", "name": "Destination Conversion - Macro 8"},
    {"id": "buyer_conversion", "name": "Buyer Conversion - Gate 8"},
]

FUNNEL_TEST_STEPS = {
    "link_clicks": {"label": "Bio-Link", "input": "profile_visits", "target": 30.0,
                    "sample": 200, "macro": 7},
    "card_clicks": {"label": "Platform-Card", "input": "link_clicks", "target": 90.0,
                    "sample": 100, "macro": 7},
    "fanvue_clicks": {"label": "Platform-Arrival", "input": "card_clicks", "target": 90.0,
                      "sample": 100, "macro": 7},
    "subs": {"label": "Customer CVR", "input": "fanvue_clicks", "target": 12.0,
             "sample": 500, "views_sample": 250000, "macro": 8},
    "first_buyers": {"label": "First-Buyer CVR", "input": "subs", "target": 12.0,
                     "sample": 400, "macro": 8},
    "repeat_buyers": {"label": "Repeat-Buyer CVR", "input": "first_buyers", "target": 30.0,
                      "sample": 160, "macro": 8},
}

# ---------------- canonical funnel steps ----------------
# order matters: each step's % = its value / the PREVIOUS step's value * 100
STEPS = [
    {"key": "views",          "label": "Views",          "pct_name": None,              "source": "instagram"},
    {"key": "profile_visits", "label": "Profile Visits", "pct_name": "Visit / View %", "source": "instagram"},
    {"key": "link_clicks",    "label": "Oopsie Link Views", "pct_name": "Bio-Link %",      "source": "oopsie"},
    {"key": "card_clicks",    "label": "Oopsie Card Clicks", "pct_name": "Card Click %",   "source": "oopsie"},
    # ``fanvue_clicks`` is retained as the storage key for backward compatibility.  It represents
    # clicks reported by the configured destination tracking-link platform (Stacked or Fanvue).
    {"key": "fanvue_clicks",  "label": "Stacked Arrivals", "pct_name": "Platform Arrival %", "source": "fanvue"},
    {"key": "subs",           "label": "Stacked Customers", "pct_name": "Customer %", "source": "fanvue"},
]
STEP_KEYS = [s["key"] for s in STEPS]
SOURCE_LABEL = {"instagram": "IG insights", "oopsie": "oopsie.bio", "fanvue": "Platform tracking links"}

# ---------------- per-STAGE KPIs ----------------
# Every funnel stage gets its OWN target: 'views' is a volume KPI (absolute number over the window);
# every other stage's KPI is its step-to-step conversion % (pct_name). Resolution order:
# built-in defaults <- config funnels.stage_kpis (universal) <- profile['stage_kpis'] (per-profile override).
DEFAULT_STAGE_KPIS = {
    "views": 100000,        # volume: views over the selected window
    # This dashboard pulse is profile visits / views because account-wide reach
    # is not available in this funnel series.  Deterministic Reel PVR remains
    # profile visits / same-Reel reach and is scored separately by iterative_ofm.
    "profile_visits": 2.5,
    "link_clicks": 30.0,    # Bio-Link %       (link visits / profile visits)
    "card_clicks": 90.0,    # Oopsie Card %    (card clicks / link visits)
    "fanvue_clicks": 90.0,  # Platform arrival (platform visits / card clicks)
    "subs": 12.0,           # Subscriber CVR   (new subs / platform visits)
}
KPI_KIND = {k: ("volume" if k == "views" else "pct") for k in DEFAULT_STAGE_KPIS}


def _num_or_none(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def stage_kpis(pid: str | None = None) -> dict:
    """Effective per-stage KPI targets for a profile (or the universal set when pid is None)."""
    eff = dict(DEFAULT_STAGE_KPIS)
    for k, v in (C.get("funnels.stage_kpis") or {}).items():
        if k in eff and _num_or_none(v) is not None:
            eff[k] = float(v)
    if pid:
        prof = profile(pid) or {}
        for k, v in (prof.get("stage_kpis") or {}).items():
            if k in eff and _num_or_none(v) is not None:
                eff[k] = float(v)
    return eff


def stage_kpi_layers(pid: str | None = None) -> dict:
    """All three KPI layers for the editor UI: defaults, universal (config), override (profile)."""
    return {"defaults": dict(DEFAULT_STAGE_KPIS),
            "universal": dict(C.get("funnels.stage_kpis") or {}),
            "override": dict((profile(pid) or {}).get("stage_kpis") or {}) if pid else {},
            "effective": stage_kpis(pid),
            "kinds": dict(KPI_KIND)}


def set_stage_kpis(kpis: dict, pid: str | None = None) -> dict:
    """Persist per-stage KPI targets. pid=None -> universal (config funnels.stage_kpis);
    pid set -> that profile's stage_kpis override (empty value = clear the override, inherit)."""
    import json as _json
    cfg_path = ROOT / "config.json"
    cfg = _json.loads(cfg_path.read_text(encoding="utf-8"))
    fu = cfg.setdefault("funnels", {})
    if pid:
        target = None
        for p in fu.setdefault("profiles", []):
            if p.get("id") == pid:
                target = p.setdefault("stage_kpis", {})
                break
        if target is None:
            return {"error": f"unknown profile {pid}"}
    else:
        target = fu.setdefault("stage_kpis", {})
    for k, v in (kpis or {}).items():
        if k not in DEFAULT_STAGE_KPIS:
            continue
        n = _num_or_none(v)
        if n is None:
            target.pop(k, None)                      # blank = clear -> inherit the layer above
        else:
            target[k] = n
    if pid and not target:                           # drop an emptied override block entirely
        for p in fu.get("profiles", []):
            if p.get("id") == pid:
                p.pop("stage_kpis", None)
    cfg_path.write_text(_json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    C.cfg.cache_clear()
    return {"ok": True, "scope": pid or "universal", "effective": stage_kpis(pid)}

# ---------------- A/B (Darwinian) constants surfaced to the UI ----------------
AB_STAGES = [
    {"id": "formulate", "n": 1, "name": "Formulate Hypothesis",
     "blurb": "Pick the 2-4 variables, the Primary + Secondary (Polaris) metric, the sample size + end date, "
              "then build V1 (the common ancestor) and freeze the constants.",
     "substeps": ["Define key variables", "Define metrics & KPIs (Primary + Secondary)",
                  "Establish sample size", "Establish latency & end date", "Build V1 variables",
                  "Establish the constants"]},
    {"id": "test", "n": 2, "name": "Test Hypothesis",
     "blurb": "Run it and change NOTHING. Log yesterday's numbers every day until the end date.",
     "substeps": ["Run the test", "Do nothing", "Log the data daily (yesterday's results)"]},
    {"id": "observe", "n": 3, "name": "Observe Results",
     "blurb": "Verify the data, then read the decision tree: Secondary in KPI -> SCALE; Primary in KPI -> "
              "move to the next stimulus; Primary way below KPI -> iterate.",
     "substeps": ["Verify data (sample + latency + airtight)", "Determine success (decision tree)"]},
    {"id": "iterate", "n": 4, "name": "Iterate Hypothesis",
     "blurb": "Pick the ONE needle-mover variable, freeze the rest, choose a modification level by how far "
              "you are from KPI, and breed V(n) -> V(n+1).",
     "substeps": ["Re-define key variables", "Pick the needle-mover (only one)", "Recognise new constants",
                  "Pick modification level", "Modify -> next version"]},
]
MOD_LEVELS = [
    {"id": "slight",   "name": "Slight",   "affinity": "high",
     "when": "Out of KPI but close (e.g. target 3.5%, got 2.3%). Small tweak, keeps most of the version's DNA."},
    {"id": "moderate", "name": "Moderate", "affinity": "some",
     "when": "Out of KPI, not dead (e.g. got 1.3%). A meaningful change to the needle-mover."},
    {"id": "complete", "name": "Complete", "affinity": "none",
     "when": "Dead in the water (e.g. got 0.3%). Replace the needle-mover entirely — new DNA."},
]


# ---------------- config accessors ----------------
PLATFORMS = {"instagram", "facebook", "tiktok", "x", "threads", "snapchat"}
BONUS_PLATFORMS = ("facebook", "snapchat")
STANDALONE = "standalone"   # owner 2026-10-21: a bonus channel need not mirror an IG account (bonus_of = "standalone")


def profiles(*, include_archived: bool = False, include_bonus: bool = False) -> list[dict]:
    """Configured social accounts.

    Archived accounts stay in config so their historical tests and funnel rows
    remain readable, but ordinary selectors and scans only see active accounts.
    Bonus channels (owner 2026-10-21: a Facebook / Snapchat account that reposts an IG account's Reels, `bonus_of`) are
    left out of every read unless include_bonus=True (also with include_archived=True), so test target lists and the
    IG lifecycle never see them; _write_profiles keeps bonus rows a writer didn't read.
    """
    rows = FA.read_profiles(fallback=lambda: list(C.get("funnels.profiles", []) or []))
    if not include_bonus:
        rows = [row for row in rows if not row.get("bonus_of")]
    return rows if include_archived else [row for row in rows if not row.get("archived")]


_profiles_real = profiles


def bonus_profiles(*, include_archived: bool = False) -> list[dict]:
    """Bonus channels only (Facebook / Snapchat reposting an IG account's Reels)."""
    return [row for row in profiles(include_archived=include_archived, include_bonus=True) if row.get("bonus_of")]


_BONUS_CACHE: dict = {}
_BONUS_LABEL = {"facebook": "Facebook", "snapchat": "Snapchat"}


def _bonus_money(links: list[dict]) -> dict:
    return {"stacked_clicks": sum(int(l.get("clicks") or 0) for l in links),
            "subs": sum(int(l.get("subscriptions") or 0) for l in links),
            "first_buyers": sum(int(l.get("firstBuyers") or 0) for l in links),
            "net": round(sum(int(l.get("netUnitAmount") or 0) for l in links) / 100, 2)}


def _bonus_pct(part, whole):
    return round(part / whole * 100, 1) if whole else None


def _bonus_steps(row: dict) -> list[dict]:
    """Link taps -> bridge clicks -> Stacked arrivals -> subscribers -> first buyers, with the step-to-step rate."""
    out, prev = [], None
    for key, label in (("taps", "Link taps"), ("clicks", "Bridge clicks"), ("stacked_clicks", "Stacked arrivals"),
                       ("subs", "Subscribers"), ("first_buyers", "First buyers")):
        value = row.get(key)
        out.append({"key": key, "label": label, "value": value,
                    "rate_pct": _bonus_pct(value, prev) if isinstance(value, int) and isinstance(prev, int) else None})
        prev = value
    return out


def bonus_channels(window: str = "month", max_age: float = 600) -> dict:
    """Bonus traffic (owner 2026-10-21): Facebook / Snapchat accounts repost the IG Reels; never tested, never in a test read.
    Per bonus account: bridge page visits (link taps) and button clicks from the bridge's own log; Stacked arrivals,
    subscribers, first buyers and NET from the chatting stats (the revenue goals' feed), by its own Stacked link names.
    Share = bonus subs / NET against every Stacked link in the same window. window: 'month' (calendar month, UTC), '7',
    '30'. Read-only, cached ten minutes; max_age=0 reads fresh."""
    window = window if window in ("month", "7", "30") else "month"
    hit = _BONUS_CACHE.get(window)
    if hit and time.time() - hit[0] < max_age:
        return hit[1]
    now = datetime.now(timezone.utc)
    start = (now - timedelta(days=int(window))) if window != "month" else now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    every = profiles(include_archived=True, include_bonus=True)
    bonus = [p for p in every if p.get("bonus_of") and not p.get("discarded")]
    ig = {p["id"]: p for p in every if p.get("platform", "instagram") == "instagram" and not p.get("bonus_of")}
    chat_error = None
    try:
        import polaris as PL
        chat = PL._chatting(start, now)
    except Exception as exc:
        chat, chat_error = {}, str(exc)[:200]
    links = chat.get("links") or []
    snapshot_at = None
    if chat_error:                    # the connector has no chatting credentials: use the dashboard's last money snapshot
        try:
            import json as _json
            snap = (_json.loads(BONUS_SNAPSHOT.read_text(encoding="utf-8")).get("windows") or {}).get(window) or {}
            if snap.get("links") is not None:
                links, snapshot_at = snap["links"], snap.get("generated_at")
        except (OSError, ValueError):
            pass
    if chat_error and snapshot_at:   # v166: plain wording; the connector never holds the chatting credentials
        chat_error = ("Live chatting stats are read by the server's own jobs, not by this connector; the money figures"
                      f" are the server snapshot from {snapshot_at}.")
    try:   # v166: Facebook channels on hold (no Zernio Page id, AdsPower poster not live) are not live channels
        import stories as _ST
        _bd = _ST.bonus_daily()
        on_hold = set(_bd.get("on_hold") or [])
        active_ig = {p.get("id") for p in _ST.active_profiles()}
    except Exception:
        on_hold, active_ig = set(), None
    by_name = {l.get("name"): l for l in links}
    try:
        import bridge_admin as BA
        pages = BA.pages_by_account() or {}
    except Exception:
        BA, pages = None, {}
    d_from, d_to = start.date().isoformat(), now.date().isoformat()
    accounts = []
    for b in bonus:
        names = [str(n) for n in b.get("stacked_link_match") or [] if n]
        found = [by_name[n] for n in names if n in by_name]
        bridge = pages.get(b["id"]) or []
        live = [p for p in bridge if p.get("live")]
        try:
            stats = BA.account_stats(b["id"], d_from, d_to) if (BA and bridge) else None
        except Exception:
            stats = None
        src = ig.get(str(b["bonus_of"])) or {}
        issues = []
        if not b.get("archived"):
            if not live:
                issues.append("No live bridge link yet: add a page for this account in Bridge links.")
            if not names:
                issues.append("No Stacked tracking link mapped.")
            elif not found and not chat_error:
                issues.append("Stacked link not found by name: " + ", ".join(names))
        row = {"id": b["id"], "platform": b.get("platform"), "platform_label": _BONUS_LABEL.get(b.get("platform"), b.get("platform")),
               "label": b.get("label"), "handle": b.get("handle") or "", "bonus_of": b["bonus_of"],
               "source_label": "Standalone" if b["bonus_of"] == STANDALONE else (src.get("label") or b["bonus_of"]),
               "source_handle": src.get("ig_handle") or "", "standalone": b["bonus_of"] == STANDALONE,
               "source_retired": b["bonus_of"] != STANDALONE and bool(not src or src.get("archived") or src.get("discarded")),
               "archived": bool(b.get("archived")), "on_hold": b["id"] in on_hold,
               "stacked_links": names, "bridge_addresses": [a for p in live for a in p.get("addresses") or []],
               "taps": stats.get("visits") if stats else None, "clicks": stats.get("clicks") if stats else None,
               "us_click_share_pct": stats.get("us_click_share_pct") if stats else None,
               **(_bonus_money(found) if found else {"stacked_clicks": None, "subs": None, "first_buyers": None, "net": None}),
               "issues": issues}
        row["steps"] = _bonus_steps(row)
        accounts.append(row)

    def total(rows):
        out = {}
        for key in ("taps", "clicks", "stacked_clicks", "subs", "first_buyers"):
            vals = [r[key] for r in rows if isinstance(r.get(key), int)]
            out[key] = sum(vals) if vals else None
        nets = [r["net"] for r in rows if isinstance(r.get("net"), (int, float))]
        out["net"] = round(sum(nets), 2) if nets else None
        out["steps"] = _bonus_steps(out)
        return out

    active = [r for r in accounts if not r["archived"]]
    totals = total(accounts)
    business = _bonus_money(links) if links else None
    share = {"subs_pct": _bonus_pct(totals["subs"] or 0, business["subs"]) if business else None,
             "net_pct": _bonus_pct(totals["net"] or 0, business["net"]) if business else None,
             "business_subs": business["subs"] if business else None, "business_net": business["net"] if business else None}
    by_platform = {pl: {**total([r for r in accounts if r["platform"] == pl]), "label": _BONUS_LABEL[pl],
                        "accounts": sum(1 for r in active if r["platform"] == pl)} for pl in BONUS_PLATFORMS}
    slots = []
    for p in sorted(ig.values(), key=lambda x: (bool(x.get("archived") or x.get("discarded")), x.get("label") or "")):
        mine = {r["platform"]: r["id"] for r in active if str(r["bonus_of"]) == p["id"]}
        retired = bool(p.get("archived") or p.get("discarded"))
        if retired and not mine:
            continue              # a retired IG account only shows while a bonus channel still runs off it
        if active_ig is not None and p["id"] not in active_ig and not mine:
            continue              # v166: only active IG accounts (24-char Zernio id + saved feed) or ones a channel runs off
        slots.append({"ig_id": p["id"], "label": p.get("label"), "handle": p.get("ig_handle") or "", "retired": retired,
                      "facebook": mine.get("facebook"), "snapchat": mine.get("snapchat")})
    out = {"window": window, "from": d_from, "to": d_to, "at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
           "accounts": accounts, "slots": slots, "standalone": [r["id"] for r in active if r["bonus_of"] == STANDALONE],
           "totals": totals, "by_platform": by_platform, "share": share,
           "live_accounts": sum(1 for r in active if not r.get("on_hold")), "on_hold_accounts": [r["id"] for r in active if r.get("on_hold")],
           "chat_error": chat_error, "money_snapshot_at": snapshot_at,
           "note": "Bonus channels repost IG Reels; they are never tested and never count in test reads."}
    _BONUS_CACHE[window] = (time.time(), out)
    if not chat_error:
        _bonus_snapshot(window, links, out["at"])
    return out


BONUS_SNAPSHOT = ROOT / "state" / "bonus_channels.json"


def _bonus_snapshot(window: str, links: list[dict], at: str) -> None:
    """Keep the Stacked link totals per window (names, clicks, subscriptions, first buyers, NET; no series) for readers
    without chatting credentials. Best effort, atomic."""
    import json as _json, os, tempfile
    keep = ("name", "clicks", "subscriptions", "firstBuyers", "netUnitAmount")
    try:
        try:
            data = _json.loads(BONUS_SNAPSHOT.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        data.setdefault("windows", {})[window] = {"generated_at": at, "links": [{k: l.get(k) for k in keep} for l in links]}
        data["schema"] = "bonus-channels-money.v1"
        fd, tmp = tempfile.mkstemp(prefix=".bonus-", dir=BONUS_SNAPSHOT.parent)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            _json.dump(data, fh)
        os.chmod(tmp, 0o644)
        os.replace(tmp, BONUS_SNAPSHOT)
    except OSError:
        pass


def bonus_channels_clear() -> None:
    _BONUS_CACHE.clear()


def _check_bonus(candidate: dict, rows: list[dict], *, current_id: str | None = None) -> None:
    """A bonus channel reposts one IG account; one active Facebook and one active Snapchat per IG account."""
    source_id = str(candidate.get("bonus_of") or "")
    if candidate.get("platform") not in BONUS_PLATFORMS:
        raise ValueError("a bonus channel is a Facebook or Snapchat account")
    if source_id == STANDALONE:
        return               # standalone channels: any number, no IG account to check
    source = next((row for row in rows if str(row.get("id")) == source_id), None)
    if not source or source.get("platform") != "instagram" or source.get("bonus_of"):
        raise ValueError("bonus_of must be an Instagram account")
    if candidate.get("archived"):
        return
    for row in rows:
        if (str(row.get("id")) != str(current_id) and not row.get("archived") and str(row.get("bonus_of") or "") == source_id
                and row.get("platform") == candidate.get("platform")):
            raise ValueError(f"{source.get('label') or source_id} already has a {candidate['platform'].title()} bonus channel: "
                             f"{row.get('label') or row.get('id')}")


def profile(pid: str) -> dict | None:
    if profiles is _profiles_real and hasattr(FA, "read_profile"):
        # speed2-1203: one row copied from the shared accounts.json parse, not a full re-parse per call (a replaced
        # funnels.profiles is honoured below). Same rows as profiles(include_archived=True, include_bonus=True).
        return FA.read_profile(pid, fallback=lambda: list(C.get("funnels.profiles", []) or []))
    for p in profiles(include_archived=True, include_bonus=True):
        if p.get("id") == pid:
            return p
    return None


def _profile_ids(value) -> list[str]:
    if isinstance(value, str):
        value = value.replace("\n", ",").split(",")
    return [str(item).strip() for item in (value or []) if str(item).strip()]


def _write_profiles(rows: list[dict]) -> None:
    """Atomically persist the non-secret account registry in state/accounts.json (deploys never overwrite state/;
    config_loader lays it over config.json's funnels.profiles). Bonus rows the writer didn't read are kept."""
    ids = {str(row.get("id")) for row in rows}
    kept = [row for row in FA.read_profiles(fallback=lambda: []) if row.get("bonus_of") and str(row.get("id")) not in ids]
    FA.write_profiles(list(rows) + kept)
    C.cfg.cache_clear()


def _account_id(value: str) -> str:
    import re
    clean = re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")
    return clean[:48]


def _validate_profile_sources(candidate: dict, rows: list[dict], *, current_id: str | None = None) -> None:
    for key, label in (("oopsie_pages", "Oopsie page ID"),
                       ("stacked_link_match", "Stacked link ID")):
        wanted = set(_profile_ids(candidate.get(key)))
        if not wanted:
            continue
        for row in rows:
            if str(row.get("id")) == str(current_id) or row.get("archived"):
                continue
            overlap = wanted & set(_profile_ids(row.get(key)))
            if overlap:
                raise ValueError(f"{label} already belongs to {row.get('label') or row.get('id')}: "
                                 + ", ".join(sorted(overlap)))


def _create_profile_candidate(payload: dict, rows: list[dict]) -> dict:
    """Create an account funnel without storing account passwords or cookies."""
    label = str(payload.get("label") or "").strip()
    platform = str(payload.get("platform") or "instagram").strip().lower()
    if not label:
        raise ValueError("account name is required")
    if platform not in PLATFORMS:
        raise ValueError("unsupported platform")
    pid = _account_id(payload.get("id") or f"{platform}_{label}")
    if not pid:
        raise ValueError("account ID is required")
    if any(str(row.get("id")) == pid for row in rows):
        raise ValueError(f"account ID already exists: {pid}")
    row = {
        "id": pid,
        "platform": platform,
        "account_origin": payload.get("account_origin", "fresh" if platform == "instagram" else "existing"),
        "label": label,
        "ig_handle": str(payload.get("ig_handle") or "").strip().lstrip("@") or None,
        "fb_page_id": str(payload.get("fb_page_id") or "").strip() or None,
        "adspower_profile": str(payload.get("adspower_profile") or "").strip(),
        "analytics_source": str(payload.get("analytics_source") or "").strip() or None,
        "zernio_account_id": str(payload.get("zernio_account_id") or "").strip() or None,
        "oopsie_pages": _profile_ids(payload.get("oopsie_page_ids") or payload.get("oopsie_pages")),
        "stacked_link_match": _profile_ids(payload.get("stacked_link_ids") or
                                              payload.get("stacked_link_match")),
        "destination_id": str(payload.get("destination_id") or "platform:shared").strip(),
        "destination_label": str(payload.get("destination_label") or
                                    "Shared Platform destination").strip(),
        "tracking_platform_label": "Stacked tracking links",
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    bonus_of = str(payload.get("bonus_of") or "").strip()
    if bonus_of:
        # Bonus channel: no tests, no fresh setup; its creation is not an "account created" for the IG goals.
        row.update(bonus_of=bonus_of, account_origin="existing", handle=str(payload.get("handle") or "").strip().lstrip("@") or None,
                   bonus_created=row.pop("created"))
    row = {key: value for key, value in row.items() if value not in (None, "")}
    if bonus_of:
        _check_bonus(row, rows)
    _validate_profile_sources(row, rows)
    return row


@FA.serialized
def create_profile(payload: dict) -> dict:
    rows = profiles(include_archived=True, include_bonus=True)
    row = _create_profile_candidate(payload, rows)
    rows.append(row)
    _write_profiles(rows)
    return profile(row['id']) or row


def _update_profile_candidate(profile_id: str, patch: dict, rows: list[dict]) -> dict:
    """Update editable account metadata while preserving its stable ID."""
    target = next((row for row in rows if str(row.get("id")) == str(profile_id)), None)
    if target is None:
        raise ValueError(f"unknown account {profile_id}")
    allowed = {
        "label", "platform", "ig_handle", "fb_page_id", "adspower_profile",
        "analytics_source", "zernio_account_id", "destination_id", "destination_label",
    } | ({"handle", "bonus_of"} if target.get("bonus_of") else set())
    for key in allowed:
        if key in patch:
            target[key] = str(patch.get(key) or "").strip()
    if not target.get("label"):
        raise ValueError("account name is required")
    if target.get("platform") not in PLATFORMS:
        raise ValueError("unsupported platform")
    if target.get("bonus_of"):
        target["handle"] = str(target.get("handle") or "").lstrip("@")
        _check_bonus(target, rows, current_id=profile_id)
    if "oopsie_page_ids" in patch or "oopsie_pages" in patch:
        target["oopsie_pages"] = _profile_ids(patch.get("oopsie_page_ids") or patch.get("oopsie_pages"))
    if "stacked_link_ids" in patch or "stacked_link_match" in patch:
        target["stacked_link_match"] = _profile_ids(patch.get("stacked_link_ids") or
                                                     patch.get("stacked_link_match"))
    target["tracking_platform_label"] = "Stacked tracking links"
    target["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    _validate_profile_sources(target, rows, current_id=profile_id)
    return target


@FA.serialized
def update_profile(profile_id: str, patch: dict) -> dict:
    rows = profiles(include_archived=True, include_bonus=True)
    target = _update_profile_candidate(profile_id, patch, rows)
    _write_profiles(rows)
    return profile(profile_id) or target


@FA.serialized
def archive_profile(profile_id: str, archived: bool = True) -> dict:
    """Reversibly hide an account from new work without deleting its evidence."""
    rows = profiles(include_archived=True, include_bonus=True)
    target = next((row for row in rows if str(row.get("id")) == str(profile_id)), None)
    if target is None:
        raise ValueError(f"unknown account {profile_id}")
    target["archived"] = bool(archived)
    if not archived:
        target.pop("discarded", None)
    target["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    _write_profiles(rows)
    return profile(profile_id) or target


@FA.serialized
def discard_profile(profile_id: str, reason: str = "") -> dict:
    """Discard a failed account (owner 2026-10-14): archived with a reason, so it and its tests leave the dashboard.
    Its evidence stays; Restore (archive_profile(..., False)) brings it back."""
    rows = profiles(include_archived=True, include_bonus=True)
    target = next((row for row in rows if str(row.get("id")) == str(profile_id)), None)
    if target is None:
        raise ValueError(f"unknown account {profile_id}")
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    target.update(archived=True, updated=now, discarded={"reason": str(reason or "").strip()[:300], "at": now})
    _write_profiles(rows)
    return profile(profile_id) or target


def fail_campaign(cid: str, reason: str = "", failed: bool = True) -> dict:
    """Mark a test failed with the owner's reason (or undo it). A failed test leaves Today and shows under the Tests
    page's Failed filter with its reason; its evidence is kept."""
    camp = S.get_campaign(cid)
    if not camp:
        raise ValueError("test not found")
    if failed:
        reason = str(reason or "").strip()
        if not reason:
            raise ValueError("say why the test failed")
        camp["failed"] = {"reason": reason[:300], "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "by": "owner"}
        if OW.enabled():
            camp["failed"]["scope"] = "test"
    else:
        # upsert_campaign merges fields; an omitted key preserves the old value.
        camp["failed"] = None
    camp["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    return S.upsert_campaign(camp)


@FA.serialized
def fail_qualification(profile_id, reason, expected_revision):
    """Explicit owner account decision; never fail Tests, change roles or scores."""
    if not OW.enabled():
        raise ValueError("This account decision is not enabled for this instance")
    reason = str(reason or "").strip()
    if not reason:
        raise ValueError("Say why account qualification failed")
    rows = FA._registry()["profiles"]
    target = next((p for p in rows if p.get("id") == profile_id), None)
    if target is None:
        raise ValueError("Account not found")
    if not expected_revision or expected_revision != FA._digest(target):
        raise ValueError("Account changed; reload before making this account decision")
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    target["qualification_failure"] = {"reason": reason[:300], "at": now, "by": "owner", "scope": "account"}
    target["updated"] = now
    _write_profiles(rows)
    return profile(profile_id) or target


@FA.serialized
def restore_qualification(profile_id, reason, expected_revision):
    """Record one explicit owner restoration; retain old Test FAIL and readings."""
    if not OW.enabled():
        raise ValueError("This account decision is not enabled for this instance")
    reason = str(reason or "").strip()
    if not reason:
        raise ValueError("An explicit account restoration reason is required")
    rows = FA._registry()["profiles"]
    target = next((p for p in rows if p.get("id") == profile_id), None)
    if target is None or not expected_revision or expected_revision != FA._digest(target):
        raise ValueError("Account changed; reload before making this account decision")
    if target.get("archived") or target.get("discarded"):
        raise ValueError("Restore an archived/discarded account explicitly before changing qualification")
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    target.setdefault("qualification_decision_history", []).append({"at": now, "action": "restore_qualification",
        "previous_failure": target.get("qualification_failure"), "previous_decision": target.get("qualification_decision"), "reason": reason})
    target.pop("qualification_failure", None)
    target["qualification_decision"] = {"value": "qualifying", "at": now, "by": "owner", "recorded_by": "codex", "scope": "account", "reason": reason}
    target["updated"] = now
    _write_profiles(rows)
    return profile(profile_id) or target


def platforms_with_profiles() -> list[str]:
    seen = []
    for p in profiles():
        pl = p.get("platform")
        if pl and pl not in seen:
            seen.append(pl)
    return seen


def placeholders() -> list[str]:
    return list(C.get("funnels.placeholders", ["x", "threads"]) or [])


def _round(x, n=1):
    return round(x, n) if isinstance(x, (int, float)) else x


# ---------------- step computation (the master formula) ----------------
def compute_steps(values: dict, kpis: dict | None = None) -> list[dict]:
    """values = {views, profile_visits, link_clicks, card_clicks, fanvue_clicks, subs}. Returns one
    dict per step: {key,label,value,pct,pct_name,source,source_label,kpi,kpi_kind,kpi_ratio,kpi_status}.
    pct = value / previous * 100 (None if either side is missing/zero).

    Each stage is judged against ITS OWN KPI: kpi_ratio = actual/target*100 ('views' compares the raw
    volume, every other stage compares its conversion %). kpi_status: 'hit' >=100, 'close' >=60, 'off' <60.
    Bottleneck = the stage FURTHEST BELOW its own KPI (not the raw smallest %, which is naturally subs)."""
    kpis = kpis or {}
    out, prev = [], None
    for s in STEPS:
        v = values.get(s["key"])
        pct = None
        if s["pct_name"] and isinstance(v, (int, float)) and isinstance(prev, (int, float)) and prev > 0:
            pct = round(100.0 * v / prev, 1)
        kpi = _num_or_none(kpis.get(s["key"]))
        kind = KPI_KIND.get(s["key"], "pct")
        actual = v if kind == "volume" else pct
        ratio = round(100.0 * actual / kpi, 1) if (kpi and isinstance(actual, (int, float))) else None
        status = None if ratio is None else ("hit" if ratio >= 100 else "close" if ratio >= 60 else "off")
        out.append({"key": s["key"], "label": s["label"], "value": v, "pct": pct,
                    "pct_name": s["pct_name"], "source": s["source"], "source_label": SOURCE_LABEL[s["source"]],
                    "kpi": kpi, "kpi_kind": kind, "kpi_ratio": ratio, "kpi_status": status})
        if isinstance(v, (int, float)):
            prev = v
    # bottleneck: worst KPI ratio below target. All stages at/above KPI -> NO bottleneck (all green).
    # Only when no stage has KPI data at all, fall back to the smallest raw conversion %.
    ranked = [o for o in out if o["kpi_ratio"] is not None]
    if ranked:
        misses = [o for o in ranked if o["kpi_ratio"] < 100]
        bn = min(misses, key=lambda o: o["kpi_ratio"]) if misses else None
    else:
        conv = [o for o in out if o["pct"] is not None]
        bn = min(conv, key=lambda o: o["pct"]) if conv else None
    for o in out:
        o["is_bottleneck"] = bool(bn and o["key"] == bn["key"])
    return out


def universal(metrics: dict) -> dict:
    """Revenue / Profit / Subs (from Fanvue). Profit = revenue - cost (cost optional, default 0)."""
    rev = metrics.get("revenue")
    cost = metrics.get("cost") or 0
    subs = metrics.get("subs")
    profit = (rev - cost) if isinstance(rev, (int, float)) else None
    arppu = round(rev / subs, 2) if isinstance(rev, (int, float)) and isinstance(subs, (int, float)) and subs else None
    return {"revenue": rev, "profit": profit, "subs": subs, "cost": cost, "arppu": arppu}


# Stage-miss diagnosis (Safe Funnel §5.3): each bottleneck stage has a SPECIFIC prescribed fix.
STAGE_DIAGNOSIS = {
    "views":          "Top-of-funnel volume is short — post more reels / improve hooks (0-2s pattern interrupt) so the algorithm pushes to non-followers.",
    "profile_visits": "Views aren't visiting the profile — the reel's psychological hook is weak. Iterate the HOOK (first 2s + on-screen text), not the outfit/audio.",
    "link_clicks":    "Visitors aren't clicking the bio link — the bio fails to open a curiosity gap. Rewrite the bio line + implicit CTA (imply exclusive/hidden content).",
    "card_clicks":    "Link page isn't converting to the card — the bridge page value prop is unclear. Tighten the oopsie.bio layout/copy to ONE obvious next step.",
    "fanvue_clicks":  "Card clicks aren't becoming tracked Platform arrivals — verify the mapped tracking link and remove bridge friction.",
    "subs":           "Platform visitors aren't subscribing — anticipated value vs offer/pricing is misaligned. Repair the destination page or offer.",
}


def _bottleneck(steps: list[dict]) -> dict | None:
    for s in steps:
        if s.get("is_bottleneck"):
            return {"key": s["key"], "label": s["label"], "pct": s["pct"], "pct_name": s["pct_name"],
                    "kpi": s.get("kpi"), "kpi_ratio": s.get("kpi_ratio"), "kpi_status": s.get("kpi_status"),
                    "diagnosis": STAGE_DIAGNOSIS.get(s["key"])}
    return None


def _macro_cr(values: dict):
    """Overall funnel conversion: subs / views * 100 (the whole-system CR%)."""
    v, subs = values.get("views"), values.get("subs")
    if isinstance(v, (int, float)) and v > 0 and isinstance(subs, (int, float)):
        return round(100.0 * subs / v, 3)
    return None


# ---------------- profile funnel ----------------
def _ig_top(prof: dict) -> dict:
    """Views + profile_visits for a profile, from its latest IG insights scan."""
    try:
        import insights
        res = insights.latest_scan(prof.get("ig_handle", ""), store_key=prof.get("id")) or \
              insights.latest_scan(prof.get("ig_handle", "")) or {}
        a = res.get("account", {}) or {}
        return {"views": a.get("views"), "profile_visits": a.get("profile_visits"),
                "when": res.get("when"), "has": bool(a.get("views") is not None)}
    except Exception:
        return {"views": None, "profile_visits": None, "when": None, "has": False}


def _platform_top(prof: dict) -> dict:
    """Common account snapshot for either an Instagram or Facebook funnel profile."""
    if prof.get("platform") == "facebook":
        try:
            import facebook_insights
            res = facebook_insights.latest_scan(prof.get("id", "")) or {}
            a = res.get("account", {}) or {}
            return {"views": a.get("views"), "profile_visits": a.get("profile_visits"),
                    "interactions": a.get("interactions"), "engagement_rate": a.get("engagement_rate"),
                    "when": res.get("when"), "has": bool(a.get("views") is not None),
                    "src": "latest Facebook scan"}
        except Exception:
            return {"views": None, "profile_visits": None, "when": None, "has": False,
                    "src": "latest Facebook scan"}
    return _ig_top(prof)


def _account_at(pid: str, tf: int) -> dict:
    """Account views + profile_visits at a timeframe. Prefers the stored per-timeframe daily snapshot
    (account[str(tf)]); falls back to the latest IG insights account scan."""
    for rec in reversed(S.get_daily(pid)):
        a = (rec.get("account", {}) or {}).get(str(tf))
        if a:
            return {"views": a.get("views"), "profile_visits": a.get("profile_visits"),
                    "when": rec.get("date"), "has": a.get("views") is not None, "src": f"account {tf}d log"}
    prof = profile(pid) or {}
    social = _platform_top(prof)
    return {"views": social["views"], "profile_visits": social["profile_visits"], "when": social.get("when"),
            "has": social["has"], "src": social.get("src") or "latest social scan"}


def profile_funnel(pid: str, window_days: int | None = None) -> dict:
    """The full funnel for one social profile. All-time by default; if window_days is set (the 7/14/30
    filter), the below-fold steps are daily-delta increments over the last N days and views/profile_visits
    come from the account snapshot at that timeframe."""
    prof = profile(pid)
    if not prof:
        return {"error": f"unknown profile {pid}"}
    window = None
    if window_days:
        from datetime import date, timedelta
        end = date.today().isoformat()
        start = (date.today() - timedelta(days=window_days)).isoformat()
        bf = windowed_totals(pid, start, end)                 # link/card/fanvue/subs/revenue deltas
        acc = _account_at(pid, window_days)
        values = {"views": acc["views"], "profile_visits": acc["profile_visits"],
                  "link_clicks": bf.get("link_clicks"), "card_clicks": bf.get("card_clicks"),
                  "fanvue_clicks": bf.get("fanvue_clicks"), "subs": bf.get("subs")}
        uni = universal({"revenue": bf.get("revenue"), "cost": 0, "subs": bf.get("subs")})
        window = {"days": window_days, "start": start, "end": end}
        ig_ok, ig_when = acc["has"], acc.get("when")
        fn = S.get_funnel(pid) or {}
    else:
        ig = _platform_top(prof)
        fn = S.get_funnel(pid) or {}
        values = {"views": ig["views"], "profile_visits": ig["profile_visits"],
                  "link_clicks": fn.get("link_clicks"), "card_clicks": fn.get("card_clicks"),
                  "fanvue_clicks": fn.get("fanvue_clicks"), "subs": fn.get("subs")}
        uni = universal({"revenue": fn.get("revenue"), "cost": fn.get("cost"), "subs": fn.get("subs")})
        ig_ok, ig_when = ig["has"], ig.get("when")
    steps = compute_steps(values, kpis=stage_kpis(pid))
    if prof.get("platform") == "facebook":
        for step in steps:
            if step.get("source") == "instagram":
                step["source_label"] = "Facebook insights"
    social_label = "Facebook insights (AdsPower)" if prof.get("platform") == "facebook" else "IG insights (AdsPower)"
    tracking_source = "stacked" if prof.get("stacked_link_match") else "fanvue"
    tracking_label = ("Stacked tracking links" if tracking_source == "stacked"
                      else "Legacy Fanvue tracking links")
    sources = {
        # Keep the legacy key for the dashboard and API consumers; its label is platform-aware.
        "instagram": {"ok": ig_ok, "when": ig_when, "label": social_label},
        "oopsie": {"ok": values.get("link_clicks") is not None, "when": (fn.get("by_source", {}) or {}).get("oopsie", {}).get("when") or fn.get("when"),
                   "label": "oopsie.bio"},
        "fanvue": {"ok": values.get("fanvue_clicks") is not None or values.get("subs") is not None,
                   "when": (fn.get("by_source", {}) or {}).get(tracking_source, {}).get("when"),
                   "label": tracking_label},
    }
    return {
        "id": pid, "label": prof.get("label"), "platform": prof.get("platform"),
        "ig_handle": prof.get("ig_handle"), "fb_page_id": prof.get("fb_page_id"),
        "mapping": {"oopsie_pages": prof.get("oopsie_pages", []),
                    "stacked_link_match": prof.get("stacked_link_match", []),
                    "tracking_link_match": (prof.get("stacked_link_match") or
                                            prof.get("fanvue_link_match", []))},
        "steps": steps, "universal": uni, "bottleneck": _bottleneck(steps), "window": window,
        "filters": C.get("funnels.filters", [7, 14, 30]),
        "stage_kpis": stage_kpi_layers(pid),
        "macro_cr": _macro_cr(values), "sources": sources, "updated": fn.get("when") or ig_when,
    }


def platform_totals(platform: str, window_days: int | None = None) -> dict:
    """All-<platform> funnel: sum every profile's step values, then compute %s on the totals."""
    profs = [p for p in profiles() if p.get("platform") == platform]
    agg = {k: 0 for k in STEP_KEYS}
    rev = cost = 0
    have = {k: False for k in STEP_KEYS}
    contributors = []
    for p in profs:
        pf = profile_funnel(p["id"], window_days=window_days)
        vals = {s["key"]: s["value"] for s in pf.get("steps", [])}
        for k in STEP_KEYS:
            if isinstance(vals.get(k), (int, float)):
                agg[k] += vals[k]; have[k] = True
        u = pf.get("universal", {})
        if isinstance(u.get("revenue"), (int, float)):
            rev += u["revenue"]
        if isinstance(u.get("cost"), (int, float)):
            cost += u["cost"]
        contributors.append({"id": p["id"], "label": p.get("label"), "subs": u.get("subs"),
                             "revenue": u.get("revenue"), "views": vals.get("views")})
    values = {k: (agg[k] if have[k] else None) for k in STEP_KEYS}
    steps = compute_steps(values, kpis=stage_kpis())      # platform totals judge vs the UNIVERSAL KPIs
    if platform == "facebook":
        for step in steps:
            if step.get("source") == "instagram":
                step["source_label"] = "Facebook insights"
    uni = universal({"revenue": rev if any(isinstance(c.get("revenue"), (int, float)) for c in contributors) else None,
                     "cost": cost, "subs": values.get("subs")})
    return {"platform": platform, "label": f"All {platform.title()}", "steps": steps, "universal": uni,
            "bottleneck": _bottleneck(steps), "macro_cr": _macro_cr(values), "profiles": len(profs),
            "filters": C.get("funnels.filters", [7, 14, 30]), "stage_kpis": stage_kpi_layers(),
            "window": {"days": window_days} if window_days else None, "contributors": contributors}


def pickers() -> dict:
    """What the Funnel-tab selector offers: real profiles + platform totals + greyed placeholders."""
    return {
        "profiles": [{"id": p["id"], "label": p.get("label"), "platform": p.get("platform"),
                      "ig_handle": p.get("ig_handle"), "fb_page_id": p.get("fb_page_id")} for p in profiles()],
        "platforms": platforms_with_profiles(),
        "placeholders": placeholders(),
    }


def account_source_mappings() -> dict:
    """Public, credential-free account-to-source mapping for the Settings UI."""
    profile_rows = profiles()
    oopsie_owners: dict[str, list[str]] = {}
    stacked_owners: dict[str, list[str]] = {}
    for item in profile_rows:
        pid = str(item.get("id") or "")
        for source_id in item.get("oopsie_pages") or []:
            oopsie_owners.setdefault(str(source_id), []).append(pid)
        for source_id in item.get("stacked_link_match") or []:
            stacked_owners.setdefault(str(source_id), []).append(pid)
    try:  # a published bridge page is the account's bio page too (Bridge links section)
        import bridge_admin as BA
        bridge = BA.pages_by_account()
    except Exception:
        bridge = {}
    rows = []
    for p in profile_rows:
        fn = S.get_funnel(p.get("id")) or {}
        bridge_pages = [x for x in bridge.get(str(p.get("id")), []) if x.get("enabled")]
        sources = fn.get("by_source") or {}
        oopsie_ids = [str(v) for v in (p.get("oopsie_pages") or []) if v]
        stacked_ids = [str(v) for v in (p.get("stacked_link_match") or []) if v]
        issues = []
        if not oopsie_ids and not bridge_pages:
            issues.append("missing bio page (a published bridge page or an Oopsie page ID)")
        if not stacked_ids:
            issues.append("missing Stacked tracking-link ID")
        duplicate_oopsie = sorted(source_id for source_id in oopsie_ids
                                  if len(oopsie_owners.get(source_id) or []) > 1)
        duplicate_stacked = sorted(source_id for source_id in stacked_ids
                                   if len(stacked_owners.get(source_id) or []) > 1)
        if duplicate_oopsie:
            issues.append("Oopsie ID also belongs to: " + ", ".join(sorted({owner
                          for source_id in duplicate_oopsie
                          for owner in oopsie_owners.get(source_id, [])
                          if owner != str(p.get("id"))})))
        if duplicate_stacked:
            issues.append("Stacked ID also belongs to: " + ", ".join(sorted({owner
                          for source_id in duplicate_stacked
                          for owner in stacked_owners.get(source_id, [])
                          if owner != str(p.get("id"))})))
        rows.append({
            "profile_id": p.get("id"),
            "profile_label": p.get("label") or p.get("id"),
            "platform": p.get("platform"),
            "oopsie_page_ids": oopsie_ids,
            "bridge_pages": bridge_pages,
            "stacked_link_ids": stacked_ids,
            "destination_id": p.get("destination_id") or "platform:shared",
            "destination_label": p.get("destination_label") or "Shared Platform destination",
            "integrity": {"ok": not issues, "issues": issues},
            "source_status": {
                "oopsie": {"mapped": bool(p.get("oopsie_pages")),
                            "updated": (sources.get("oopsie") or {}).get("when")},
                "stacked": {"mapped": bool(p.get("stacked_link_match")),
                             "updated": (sources.get("stacked") or {}).get("when")},
            },
        })
    source_cfg = C.get("funnels.sources", {}) or {}
    oopsie_cfg = source_cfg.get("oopsie") or {}
    stacked_cfg = source_cfg.get("stacked") or {}
    return {"schema_version": "account-source-mapping.v1", "profiles": rows,
            "service_model": {
                "oopsie": {"sessions": 1,
                            "url": oopsie_cfg.get("url") or "https://oopsie.bio/dashboard",
                            "adspower_profile": oopsie_cfg.get("adspower_profile") or "",
                            "session_configured": bool(oopsie_cfg.get("adspower_profile"))},
                "stacked": {"sessions": 1,
                             "url": stacked_cfg.get("url") or "https://www.stacked.com/create/workspace?lang=en&surface=creator-analytics-links",
                             "adspower_profile": stacked_cfg.get("adspower_profile") or "",
                             "session_configured": bool(stacked_cfg.get("adspower_profile"))},
            }}


def set_source_services(patch: dict) -> dict:
    """Save non-secret AdsPower browser-profile IDs for the two shared services."""
    import json as _json
    cfg_path = ROOT / "config.json"
    cfg = _json.loads(cfg_path.read_text(encoding="utf-8"))
    sources = cfg.setdefault("funnels", {}).setdefault("sources", {})
    for key in ("oopsie", "stacked"):
        source = sources.setdefault(key, {})
        if key in patch:
            source["adspower_profile"] = str(patch.get(key) or "").strip()
    sources.setdefault("oopsie", {}).setdefault("url", "https://oopsie.bio/dashboard")
    sources.setdefault("stacked", {}).setdefault(
        "url", "https://www.stacked.com/create/workspace?lang=en&surface=creator-analytics-links")
    cfg_path.write_text(_json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    C.cfg.cache_clear()
    return account_source_mappings()["service_model"]


@FA.serialized
def set_account_source_mapping(profile_id: str, patch: dict) -> dict:
    """Save stable Oopsie and Stacked IDs for one account.

    Credentials and AdsPower profile IDs remain service-level settings.  This
    function only persists the non-secret join keys and rejects duplicate keys
    so stats cannot silently cross accounts.  It writes the account registry
    (state/accounts.json), the same store the Accounts page and every reader use.
    """
    def _ids(value):
        if isinstance(value, str):
            value = value.replace("\n", ",").split(",")
        return [str(v).strip() for v in (value or []) if str(v).strip()]

    rows = profiles(include_archived=True, include_bonus=True)
    if not any(str(row.get("id")) == str(profile_id) for row in rows):
        raise ValueError(f"unknown profile {profile_id}")
    _update_profile_candidate(profile_id, {
        "oopsie_page_ids": _ids(patch.get("oopsie_page_ids")),
        "stacked_link_ids": _ids(patch.get("stacked_link_ids")),
        "destination_id": str(patch.get("destination_id") or "platform:shared").strip(),
        "destination_label": str(patch.get("destination_label") or "Shared Platform destination").strip(),
    }, rows)
    _write_profiles(rows)
    return next(row for row in account_source_mappings()["profiles"]
                if str(row.get("profile_id")) == str(profile_id))

# ---------------- daily database + date-windowed metrics ----------------
# oopsie/Fanvue totals are CUMULATIVE. A campaign over [start,end] must count only the increment in
# that window: windowed = cum(end) - cum(day before start). Same per assigned reel for views/visits.
BELOW_FOLD = ["link_clicks", "card_clicks", "fanvue_clicks", "subs", "revenue"]


def _prev_day(date_str: str) -> str:
    from datetime import date, timedelta
    y, m, d = (int(x) for x in str(date_str)[:10].split("-"))
    return (date(y, m, d) - timedelta(days=1)).isoformat()


def _cum_at(series: list[dict], date_str: str, metric: str, reel: str | None = None):
    """Cumulative value of `metric` as of `date_str` = the latest snapshot with snapshot.date <= date.
    reel=None -> profile-wide totals[metric]; reel=url -> that reel's reels[url][metric].
    Returns None when NO snapshot exists on/before that date (tracking hadn't started yet)."""
    val = None
    for s in series:                                   # series is sorted oldest-first
        if s.get("date") and s["date"] <= date_str:
            if reel is None:
                v = (s.get("totals", {}) or {}).get(metric)
            else:
                v = ((s.get("reels", {}) or {}).get(reel, {}) or {}).get(metric)
            if isinstance(v, (int, float)):
                val = v
        else:
            break
    return val


def _first_cum(series: list[dict], metric: str, reel: str | None = None):
    """The EARLIEST recorded cumulative value for a metric (first snapshot that has it)."""
    for s in series:
        v = (s.get("totals", {}) or {}).get(metric) if reel is None \
            else ((s.get("reels", {}) or {}).get(reel, {}) or {}).get(metric)
        if isinstance(v, (int, float)):
            return v
    return None


def _baseline(series: list[dict], base_date: str | None, metric: str, reel: str | None = None):
    """Window baseline = cumulative at the day BEFORE the window. If tracking began after that day,
    fall back to the EARLIEST snapshot — otherwise the account's whole pre-tracking lifetime would be
    counted as window gains (the day-1 inflation bug)."""
    lo = _cum_at(series, base_date, metric, reel) if base_date else None
    if lo is None:
        lo = _first_cum(series, metric, reel)
    return lo if lo is not None else 0


def windowed_totals(profile_id: str, start: str, end: str) -> dict:
    """Profile-wide below-fold increment over [start,end] (link/card/fanvue clicks, subs, revenue).
    Increments = cum(end) - cum(day before start); gains ON the start date count."""
    series = S.get_daily(profile_id)
    # An empty measurement series means there is no evidence for this window.
    # Returning zero here would turn a reset or missing collector into a real
    # observation and make the account arrow report fabricated conversion data.
    if not series:
        return {metric: None for metric in BELOW_FOLD}
    base = _prev_day(start) if start else None
    out = {}
    for m in BELOW_FOLD:
        hi = _cum_at(series, end, m) if end else (_cum_at(series, series[-1]["date"], m) if series else None)
        lo = _baseline(series, base, m)
        d = (hi if hi is not None else lo) - lo
        # Click/customer counters are cumulative.  A negative delta means the
        # source reset, was remapped, or supplied a correction.  Preserve the
        # raw snapshots in state, but keep the derived window UNSCORED instead
        # of presenting an impossible count or letting it influence a gate.
        if m != "revenue" and isinstance(d, (int, float)) and d < 0:
            out[m] = None
        else:
            out[m] = round(d, 2) if isinstance(d, float) else d
    return out


def windowed_reels(profile_id: str, reels: list[str], start: str, end: str) -> dict:
    """Views + profile_visits summed over the assigned reels' increments in [start,end]."""
    series = S.get_daily(profile_id)
    base = _prev_day(start) if start else None
    views = visits = 0
    have = False
    for url in (reels or []):
        for m in ("views", "profile_visits"):
            hi = _cum_at(series, end, m, reel=url) if end else None
            lo = _baseline(series, base, m, reel=url)
            d = (hi if hi is not None else lo) - lo
            if d:
                have = True
            if m == "views":
                views += d
            else:
                visits += d
    return {"views": views if have else None, "profile_visits": visits if have else None}


def daily_snapshot(profile_id: str) -> dict:
    """Record TODAY's cumulative totals for a profile: profile-wide below-fold (from the funnel store)
    + per-reel views/profile_visits (from the latest IG insights scan). Idempotent per day."""
    from datetime import date
    prof = profile(profile_id)
    if not prof:
        raise ValueError(f"unknown profile {profile_id}")
    fn = S.get_funnel(profile_id) or {}
    totals = {m: fn.get(m) for m in BELOW_FOLD}
    reels = {}
    try:
        import insights
        res = insights.latest_scan(prof.get("ig_handle", "")) or {}
        for r in res.get("reels", []):
            if r.get("url") and not r.get("error"):
                reels[r["url"]] = {"views": r.get("views"), "profile_visits": r.get("profile_visits")}
    except Exception:
        pass
    rec = {"date": date.today().isoformat(), "when": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "totals": totals, "reels": reels}
    S.append_daily(profile_id, rec)
    return rec


def recent_reels(profile_id: str, limit: int = 30) -> list[dict]:
    """Recent reels for the campaign reel-picker (IG now; FB the same once mapped)."""
    prof = profile(profile_id)
    if not prof:
        return []
    if prof.get("zernio_account_id"):
        out = []
        for r in (S.get_my_reels(profile_id).get("reels") or []):
            m = r.get("metrics") or {}
            out.append({"url": r.get("url"), "type": "reel", "views": m.get("views"),
                        "profile_visits": m.get("profileViews"), "age": None,
                        "posted_at": r.get("published_at"), "reach": m.get("reach"),
                        "likes": m.get("likes"), "comments": m.get("comments"),
                        "poster": r.get("thumbnail_url"), "top_country": None, "top_age": None})
        return [r for r in out if r.get("url")][:limit]
    try:
        import insights
        res = insights.latest_scan(prof.get("ig_handle", "")) or {}
    except Exception:
        res = {}
    out, seen = [], set()
    for r in res.get("reels", []):
        if r.get("error") or not r.get("url"):
            continue
        seen.add(r["url"])
        out.append({"url": r["url"], "type": r.get("type", "reel"), "views": r.get("views"),
                    "profile_visits": r.get("profile_visits"), "age": r.get("age_days"),
                    "posted_at": r.get("posted_at"), "reach": r.get("accounts_reached"),
                    "likes": r.get("likes"), "comments": r.get("comments"), "poster": r.get("poster"),
                    "top_country": r.get("top_country"), "top_age": r.get("top_age")})
    # also surface any reels present in the daily database (so the picker isn't empty before an insights scan)
    daily = S.get_daily(profile_id)
    if daily:
        for url, m in (daily[-1].get("reels", {}) or {}).items():
            if url not in seen:
                seen.add(url)
                out.append({"url": url, "type": "reel", "views": m.get("views"),
                            "profile_visits": m.get("profile_visits"), "age": None})
    out.sort(key=lambda x: (x.get("age") if x.get("age") is not None else 1e9))
    return out[:limit]


# ---------------- campaigns (A/B) ----------------
def _kpi_ratio(pct, kpi):
    if not isinstance(pct, (int, float)) or not isinstance(kpi, (int, float)) or kpi <= 0:
        return None
    return pct / kpi


def _recommend_mod_level(ratio):
    """Map result-vs-KPI ratio -> modification level (mirrors the PDF's 2.3/1.3/0.3 vs 3.5 examples)."""
    if ratio is None:
        return None
    if ratio >= 0.66:
        return "slight"
    if ratio >= 0.33:
        return "moderate"
    return "complete"


def variant_metrics(camp: dict, v: dict) -> dict:
    """A variant's funnel values, COMPUTED from the daily database over the variant's own window:
      - Views + Profile Visits = assigned reels' per-reel increments in [start,end]
      - Link/Card/Fanvue/Subs/Revenue = profile-wide increments in [start,end]
    A manual override (v['metrics']) wins for any key it sets."""
    pid = camp.get("profile_id")
    start = v.get("start") or camp.get("start")
    end = v.get("end") or camp.get("end")
    top = windowed_reels(pid, v.get("reels", []), start, end) if pid else {"views": None, "profile_visits": None}
    bottom = windowed_totals(pid, start, end) if pid else {m: None for m in BELOW_FOLD}
    m = {"views": top.get("views"), "profile_visits": top.get("profile_visits"), **bottom}
    m.update({k: val for k, val in (v.get("metrics", {}) or {}).items() if val is not None})  # manual override
    return m


def _variant_view(v: dict, camp: dict, sample_min: int, defs: dict | None = None) -> dict:
    """Compute one variant's funnel + fitness against KPI + Darwinian verdict."""
    metrics = variant_metrics(camp, v)
    steps = compute_steps({k: metrics.get(k) for k in STEP_KEYS})
    uni = universal({"revenue": metrics.get("revenue"), "cost": metrics.get("cost"), "subs": metrics.get("subs")})
    prim_key = camp.get("primary_metric")
    sec_key = camp.get("secondary_metric")
    smap = {s["key"]: s for s in steps}
    prim_pct = (smap.get(prim_key) or {}).get("pct")
    sec_pct = (smap.get(sec_key) or {}).get("pct")
    kpi = camp.get("kpi", {}) or {}
    defs = defs or {}
    # KPI resolution SYNCS with the funnel's per-stage KPIs: the campaign's primary/secondary metric IS a
    # funnel stage, so its target comes from (1) the campaign's own override, else (2) that STAGE's KPI for
    # this profile (universal rule <- profile override), else (3) the generic campaign defaults.
    skpis = stage_kpis(camp.get("profile_id"))

    def _resolve(key, fallback):
        if kpi.get(key) is not None:
            return kpi[key], "campaign"
        if KPI_KIND.get(key) == "pct" and skpis.get(key) is not None:   # views is a volume KPI — not a pct target
            return skpis[key], "stage"
        return fallback, "default"

    prim_kpi, prim_src = _resolve(prim_key, defs.get("primary_kpi"))
    sec_kpi, sec_src = _resolve(sec_key, defs.get("secondary_kpi"))
    prim_ratio = _kpi_ratio(prim_pct, prim_kpi)
    sec_ratio = _kpi_ratio(sec_pct, sec_kpi)
    # sample guard = the denominator behind the primary metric (the previous step's value)
    denom = None
    pk_idx = STEP_KEYS.index(prim_key) if prim_key in STEP_KEYS else -1
    if pk_idx > 0:
        denom = (smap.get(STEP_KEYS[pk_idx - 1]) or {}).get("value")
    enough = isinstance(denom, (int, float)) and denom >= sample_min
    # Darwinian decision tree
    if sec_ratio is not None and sec_ratio >= 1:
        verdict, action = "scale", "Secondary (Polaris) in KPI — SCALE. Don't fuck with it; clone it (petri dish) and keep it running."
        mod = None
    elif prim_ratio is not None and prim_ratio >= 1:
        verdict, action = "advance", "Primary in KPI but Polaris lagging — move the test to the next stimulus downstream."
        mod = None
    elif prim_ratio is not None:
        verdict = "iterate"
        mod = _recommend_mod_level(prim_ratio)
        action = f"Primary below KPI — iterate with a {mod or '—'} modification to the needle-mover variable."
    else:
        verdict, action, mod = "collecting", "Set KPI + collect data before judging.", None
    if not enough and verdict != "scale":
        verdict = "collecting"
        action = (f"Only {denom if denom is not None else 0}/{sample_min} data points on the primary step — "
                  "regression-to-the-mean risk, keep running before you judge.")
    return {
        "version": v.get("version"), "label": v.get("label"), "genotype": v.get("genotype"),
        "note": v.get("note"), "reels": v.get("reels", []), "n_reels": len(v.get("reels", []) or []),
        "start": v.get("start") or camp.get("start"), "end": v.get("end") or camp.get("end"),
        "steps": steps, "universal": uni, "bottleneck": _bottleneck(steps),
        "primary": {"key": prim_key, "pct": prim_pct, "kpi": prim_kpi, "ratio": _round(prim_ratio, 2), "kpi_source": prim_src},
        "secondary": {"key": sec_key, "pct": sec_pct, "kpi": sec_kpi, "ratio": _round(sec_ratio, 2), "kpi_source": sec_src},
        "sample": {"denom": denom, "min": sample_min, "enough": enough},
        "verdict": verdict, "action": action, "recommended_mod": mod,
    }


def campaign_defaults() -> dict:
    """UNIVERSAL A/B rule applied to EVERY campaign unless it overrides: default primary/secondary KPI % +
    minimum sample size. Editable in the dashboard Settings tab."""
    d = C.get("funnels.campaigns.defaults", {}) or {}
    return {"primary_kpi": d.get("primary_kpi"), "secondary_kpi": d.get("secondary_kpi"),
            "sample_min": int(d.get("sample_min", C.get("funnels.campaigns.sample_min", 30)) or 30)}


def rename_variant(cid: str, version, name: str) -> dict | None:
    """Rename a variant (its genotype label, e.g. 'common ancestor' -> 'Hook v2 · beach')."""
    c = S.get_campaign(cid)
    if not c:
        return None
    for v in c.get("variants", []):
        if str(v.get("version")) == str(version):
            v["genotype"] = name
            v["label"] = name
    S.upsert_campaign(c)
    return campaign_view(cid)


def set_variant_note(cid: str, version: str, note: str) -> dict | None:
    """Save free-form operator notes beneath one variant card."""
    c = S.get_campaign(cid)
    if not c:
        return None
    for v in c.get("variants", []):
        if str(v.get("version")) == str(version):
            v["note"] = str(note or "")[:12000]
            break
    else:
        return None
    c["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    S.upsert_campaign(c)
    return campaign_view(cid)


def delete_variant(cid: str, version: str) -> dict | None:
    """Remove one variant card while keeping the campaign and its other variants."""
    c = S.get_campaign(cid)
    if not c:
        return None
    before = len(c.get("variants", []))
    c["variants"] = [v for v in c.get("variants", []) if str(v.get("version")) != str(version)]
    if len(c["variants"]) == before:
        return None
    c["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    S.upsert_campaign(c)
    return campaign_view(cid)


def _assigned_reel_urls(camp: dict) -> list[str]:
    urls: list[str] = []
    for variant in camp.get("variants") or []:
        for url in variant.get("reels") or []:
            if url and url not in urls:
                urls.append(url)
    return urls


def _owned_reel_measurements(camp: dict) -> dict:
    """Derive only metrics the connected account actually exposes.

    Reach and profile visits may be available on the cached Zernio rows. Raw per-RV Attention facts
    and equal-age completion remain operator-confirmed where the provider does not expose them.
    Organic-US reach may come from lineage-matched, owner-only per-Reel Instagram Insights captured
    through AdsPower. Missing values are never guessed from account demographics, views, likes or
    aggregate pass flags.
    """
    pid = camp.get("profile_id")
    urls = set(_assigned_reel_urls(camp))
    if not pid or not urls:
        return {"assigned_reels": len(urls), "reels": 0, "combined_reach": None,
                "profile_visits": None, "pvr": None, "pvr_numerator": None,
                "pvr_denominator": None, "lineage_complete": False,
                "lineage_missing_urls": sorted(urls), "reel_variants": []}
    try:
        rows = (S.get_my_reels(pid) or {}).get("reels") or []
    except Exception:
        rows = []
    lineage = {RL.canonical_url(row.get("reel_url")): row
               for row in RL.records(profile_id=pid, test_id=camp.get("id"))
               if (row.get("reel_ofm_eligible") is True or
                   ("reel_ofm_eligible" not in row and RL.validate(row).get("reel_ofm_eligible") is True))}
    eligible_keys = {RL.canonical_url(url) for url in urls if RL.canonical_url(url) in lineage}
    matched = [row for row in rows if RL.canonical_url(row.get("url")) in eligible_keys]

    def _metric(row: dict, *keys: str):
        nested = row.get("metrics") or {}
        for key in keys:
            value = row.get(key)
            if value is None:
                value = nested.get(key)
            value = _num_or_none(value)
            if value is not None:
                return value
        return None

    cached_by_url = {RL.canonical_url(row.get("url")): row for row in matched}
    reel_variants: list[dict] = []
    for source_url in _assigned_reel_urls(camp):
        canonical = RL.canonical_url(source_url)
        lineage_row = lineage.get(canonical)
        cached = cached_by_url.get(canonical)
        if not lineage_row or not cached:
            continue
        observed = {
            "id": lineage_row.get("reel_variant_id"),
            "execution_concept_id": lineage_row.get("execution_concept_id"),
            "source_url": source_url,
        }
        values = {
            "views": _metric(cached, "views"),
            "accounts_reached": _metric(cached, "reach", "accounts_reached"),
            "skip_pct": _metric(cached, "skip_rate", "reelsSkipRate"),
            "pvr_numerator": _metric(cached, "profile_visits", "profileViews"),
            "pvr_denominator": _metric(cached, "reach", "accounts_reached"),
        }
        ig_evidence = cached.get("instagram_insights") or {}
        if (ig_evidence.get("status") == "COMPLETE" and
                ig_evidence.get("scope") == "per_reel" and
                RL.canonical_url(ig_evidence.get("reel_url")) == canonical):
            values["usr_numerator"] = _num_or_none(ig_evidence.get("us_reach_estimate"))
            values["usr_denominator"] = _num_or_none(ig_evidence.get("accounts_reached"))
            observed["usr_source"] = "instagram_insights_adspower"
            observed["usr_evidence_path"] = ig_evidence.get("evidence_path")
        observed.update({key: value for key, value in values.items() if value is not None})
        reel_variants.append(observed)

    def _sum_if_complete(key: str):
        values = [_num_or_none(row.get(key) if row.get(key) is not None
                               else (row.get("metrics") or {}).get(key)) for row in matched]
        return sum(values) if matched and all(v is not None for v in values) else None

    reach = _sum_if_complete("reach")
    visit_values = [_num_or_none(row.get("profile_visits") if row.get("profile_visits") is not None
                                 else (row.get("metrics") or {}).get("profileViews")) for row in matched]
    visits = sum(visit_values) if matched and all(v is not None for v in visit_values) else None
    pvr = round(visits / reach * 100, 4) if isinstance(reach, (int, float)) and reach > 0 and visits is not None else None
    usr_pairs = []
    for row in matched:
        evidence = row.get("instagram_insights") or {}
        if (evidence.get("status") != "COMPLETE" or evidence.get("scope") != "per_reel" or
                RL.canonical_url(evidence.get("reel_url")) != RL.canonical_url(row.get("url"))):
            usr_pairs = []
            break
        numerator = _num_or_none(evidence.get("us_reach_estimate"))
        denominator = _num_or_none(evidence.get("accounts_reached"))
        if numerator is None or denominator in (None, 0):
            usr_pairs = []
            break
        usr_pairs.append((numerator, denominator))
    usr_complete = bool(usr_pairs and len(usr_pairs) == len(matched) == len(eligible_keys) == len(urls))
    usr_numerator = sum(pair[0] for pair in usr_pairs) if usr_complete else None
    usr_denominator = sum(pair[1] for pair in usr_pairs) if usr_complete else None
    usr = (round(usr_numerator / usr_denominator * 100, 4)
           if usr_numerator is not None and usr_denominator else None)
    missing_urls = sorted(url for url in urls if RL.canonical_url(url) not in eligible_keys)
    return {"assigned_reels": len(urls), "reels": len(eligible_keys),
            "combined_reach": reach, "profile_visits": visits, "pvr": pvr,
            "pvr_numerator": visits, "pvr_denominator": reach,
            "usr": usr, "usr_numerator": usr_numerator, "usr_denominator": usr_denominator,
            "usr_source": "instagram_insights_adspower" if usr is not None else None,
            "lineage_complete": not missing_urls, "lineage_missing_urls": missing_urls,
            "reel_variants": reel_variants}


def _merge_observed_reel_variants(operator_rows, observed_rows) -> list[dict]:
    """Fill missing raw RV facts from Zernio without replacing operator evidence."""
    merged = [dict(row) for row in (operator_rows or []) if isinstance(row, dict)]

    def _row_id(row: dict) -> str:
        return str(row.get("id") or row.get("reel_variant_id") or row.get("rv_id") or "").strip()

    def _source(row: dict) -> str:
        return RL.canonical_url(row.get("source_url") or row.get("reel_url") or row.get("url"))

    for observed in observed_rows or []:
        if not isinstance(observed, dict):
            continue
        observed_id, observed_source = _row_id(observed), _source(observed)
        target = next((row for row in merged
                       if ((observed_id and _row_id(row) == observed_id) or
                           (observed_source and _source(row) == observed_source))), None)
        if target is None:
            merged.append(dict(observed))
            continue
        for key, value in observed.items():
            if value is not None and target.get(key) in (None, ""):
                target[key] = value
    return merged


def _account_usr_history(camp: dict, policy: dict) -> dict:
    """Recheck same-account historical misses from raw evidence, once per Test ID.

    A stored record always takes precedence over a manually declared summary of
    that Test ID. Unstored declared rows remain identified as reported history.
    """
    current_id = str(camp.get("id") or "").strip()
    profile_id = str(camp.get("profile_id") or "").strip()
    if not current_id or not profile_id:
        return policy
    # v280 (funnels accessor): the shared read-only list, not a full private copy per Test (the cost grew with Tests squared).
    # Read only here: rows are compared and passed to iterative_campaign_payload, which copies what it keeps.
    campaigns = [row for row in getattr(S, "campaigns_readonly", S.get_campaigns)() if isinstance(row, dict)]
    by_id = {str(row.get("id") or "").strip(): row for row in campaigns if row.get("id")}
    current_created = str(camp.get("created") or "")
    current_start = str(camp.get("start") or "")[:10]
    derived: list[dict] = []
    derived_ids: set[str] = set()
    for previous in campaigns:
        test_id = str(previous.get("id") or "").strip()
        if (not test_id or test_id == current_id or test_id in derived_ids or
                str(previous.get("profile_id") or "").strip() != profile_id or
                previous.get("evidence_domain", "reel") != "reel"):
            continue
        prior_created = str(previous.get("created") or "")
        prior_start = str(previous.get("start") or "")[:10]
        if ((current_created and prior_created and prior_created > current_created) or
                (current_start and prior_start and prior_start > current_start)):
            continue
        if _num_or_none((previous.get("account_usr_policy") or {}).get("limit")) == 2:
            policy["limit"] = 2
        if not previous.get("ofm_version"):
            continue
        try:
            stage = OFM.normalize_stage(previous.get("ofm_stage") or "")
        except ValueError:
            continue
        if stage not in {"stage_a", "stage_b", "usr_repair", "pvr_repair"}:
            continue
        historical_payload = iterative_campaign_payload(previous, include_usr_history=False)
        historical_payload["account_usr_policy"] = {"limit": 3, "failed_batches": []}
        sample = historical_payload.get("sample") or {}
        raw_metrics = historical_payload.get("metrics") or {}
        usr_num = _num_or_none(raw_metrics.get("usr_numerator") if raw_metrics.get("usr_numerator") is not None
                                else raw_metrics.get("organic_us_reach"))
        usr_den = _num_or_none(raw_metrics.get("usr_denominator") if raw_metrics.get("usr_denominator") is not None
                                else raw_metrics.get("total_reach"))
        if (usr_num is None or usr_den is None or not math.isfinite(usr_num) or
                not math.isfinite(usr_den) or usr_den <= 0 or usr_num < 0 or usr_num > usr_den):
            continue
        if _num_or_none(sample.get("reels")) != TD.reels(previous):
            continue
        final_read = previous.get("final_read_at")
        if final_read:
            try:
                if datetime.fromisoformat(str(final_read)[:10]).date() > datetime.now(timezone.utc).date():
                    continue
            except ValueError:
                continue
        decision = OFM.evaluate(historical_payload)
        measured = decision.get("measurements") or {}
        usr = _num_or_none(measured.get("usr"))
        if (decision.get("gate_status") == "BELOW_TARGET" and
                decision.get("first_failed_kpi") == "USR" and
                measured.get("attention_pass") is True and usr is not None and usr < 30):
            derived.append({"test_id": test_id, "stage": stage, "valid": True,
                            "complete": True, "attention_pass": True,
                            "usr_pct": usr, "source": "stored_raw_evidence"})
            derived_ids.add(test_id)
    merged = list(derived)
    seen = set(derived_ids)
    for declared in policy.get("failed_batches") or []:
        if not isinstance(declared, dict):
            continue
        test_id = str(declared.get("test_id") or "").strip()
        usr = _num_or_none(declared.get("usr_pct"))
        if (not test_id or test_id == current_id or test_id in seen or test_id in by_id or
                declared.get("profile_id") not in (None, "", profile_id) or
                declared.get("stage") not in {"stage_a", "stage_b", "usr_repair", "pvr_repair"} or
                declared.get("valid") is not True or declared.get("complete") is not True or
                declared.get("attention_pass") is not True or usr is None or
                not math.isfinite(usr) or usr < 0 or usr >= 30):
            continue
        merged.append({**declared, "test_id": test_id, "source": "declared_history"})
        seen.add(test_id)
    return {**policy, "failed_batches": merged}


def _pct_from_counts(metrics: dict, from_observed=()) -> dict:
    """v179 (camp_0011 2026-10-26): a stored KPI percentage must match the raw counts the read is scored on. A % copied from
    another source (Zernio's own 0/4794 visits while the read's counts are 4/3196) or stored rounded (0% for 0.1252%) is
    recomputed from the counts; a typed % that really conflicts with its counts is left for the evaluator to flag."""
    for name, num_k, den_k in (("pvr", "pvr_numerator", "pvr_denominator"), ("usr", "usr_numerator", "usr_denominator")):
        num, den = _num_or_none(metrics.get(num_k)), _num_or_none(metrics.get(den_k))
        if num is None or not den or den <= 0:
            continue
        calc = round(num / den * 100, 4)
        sup = _num_or_none(metrics.get(name))
        if sup is None or name in from_observed or any(round(calc, d) == sup for d in (0, 1, 2)):
            metrics[name] = calc
    return metrics


def iterative_campaign_payload(camp: dict, *, include_usr_history: bool = True) -> dict:
    """Build the exact evaluator payload for a versioned Iterative OFM campaign."""
    observed = _owned_reel_measurements(camp)
    sample = dict(camp.get("ofm_sample") or {})
    metrics = dict(camp.get("ofm_metrics") or {})
    if sample.get("reels") in (None, "", 0) and observed.get("reels"):
        sample["reels"] = observed["reels"]
    if sample.get("combined_reach") in (None, "") and observed.get("combined_reach") is not None:
        sample["combined_reach"] = observed["combined_reach"]
    pct_from_observed = set()   # v179: a KPI % filled from Zernio's own counts, not from the counts used below
    if metrics.get("pvr") in (None, "") and observed.get("pvr") is not None:
        metrics["pvr"] = observed["pvr"]
        pct_from_observed.add("pvr")
    if observed.get("pvr_numerator") is not None:
        if metrics.get("pvr_numerator") in (None, ""):
            metrics["pvr_numerator"] = observed["pvr_numerator"]
        if metrics.get("pvr_denominator") in (None, ""):
            metrics["pvr_denominator"] = observed["pvr_denominator"]
    if observed.get("usr_numerator") is not None:
        if metrics.get("usr_numerator") in (None, ""):
            metrics["usr_numerator"] = observed["usr_numerator"]
        if metrics.get("usr_denominator") in (None, ""):
            metrics["usr_denominator"] = observed["usr_denominator"]
        if metrics.get("usr_source") in (None, ""):
            metrics["usr_source"] = observed.get("usr_source")
    if observed.get("reel_variants"):
        metrics["reel_variants"] = _merge_observed_reel_variants(
            metrics.get("reel_variants") or metrics.get("rv_metrics"),
            observed["reel_variants"],
        )
    import reel_schedule as RS
    entered = RS.stage_inputs(camp)
    if entered:
        if entered["reel_variants"]:
            metrics["reel_variants"] = entered["reel_variants"]
        metrics.update(entered["metrics"])
        sample.update(entered["sample"])
    usr_num = _num_or_none(metrics.get("usr_numerator") if metrics.get("usr_numerator") is not None
                           else metrics.get("organic_us_reach"))
    usr_den = _num_or_none(metrics.get("usr_denominator") if metrics.get("usr_denominator") is not None
                           else metrics.get("total_reach"))
    if metrics.get("usr") in (None, "") and usr_num is not None and usr_den and usr_den > 0:
        metrics["usr"] = round(usr_num / usr_den * 100, 4)
    timed = (camp.get("measurement_policy") or {}).get("schema_version") == U.POLICY
    timed_evidence = None
    if timed:
        timed_evidence = U.evidence(camp)
        sample.update(timed_evidence["sample"])
        # Current USR and completion never fall back to manual flags or caches.
        metrics.update({k: v for k, v in timed_evidence["metrics"].items() if k != "reel_variants"})
        metrics["reel_variants"] = _merge_observed_reel_variants(
            metrics.get("reel_variants") or metrics.get("rv_metrics"), timed_evidence["metrics"]["reel_variants"])
        metrics["require_declared_primary"] = True
    _pct_from_counts(metrics, pct_from_observed)
    qualification_window = dict(camp.get("qualification_window") or {})
    if timed:
        qualification_window["final_read_at"] = timed_evidence["final_read_at"]
    raw_stage = camp.get("ofm_stage") or "account_qualification"
    try:
        stage = OFM.normalize_stage(raw_stage)
    except ValueError:
        stage = raw_stage
    validation = dict(camp.get("ofm_validation") or {})
    if entered:
        # Stage A and later read their Reels from Zernio or the owner's typed numbers (owner 2026-10-14): tracking is
        # valid when the read has data, the account is healthy unless discarded or gone from Zernio, and the fixed
        # conditions hold as declared. The owner unticks a check on the test panel to mark it broken; False wins.
        prof = profile(camp.get("profile_id")) or {}
        gone = (camp.get("provider_account") or {}).get("zernio") == "not_found" or bool(prof.get("discarded"))
        for key, value in (("tracking_valid", any(v.get("accounts_reached") is not None for v in entered["reel_variants"])),
                           ("account_healthy", not gone), ("fixed_conditions_valid", True)):
            if validation.get(key) is None:
                validation[key] = value
    return {
        "test_id": camp.get("id"),
        "stage": stage,
        "validation": validation,
        "sample": sample,
        "metrics": metrics,
        "repairs_used": dict(camp.get("repairs_used") or {}),
        "protected_production": bool(camp.get("protected_production")),
        "buyer_window_open": bool(camp.get("buyer_window_open")),
        "first_failed_downstream_gate": camp.get("first_failed_downstream_gate"),
        "parent_change_requested": camp.get("parent_change_requested"),
        "measurement_lineage": observed,
        "qualification_window": qualification_window,
        "qualification_rules_version": camp.get("qualification_rules_version"),
        "test_design": camp.get("test_design"),
        "timed_evidence": timed_evidence,
        "v2_availability": U.v2_availability(camp) if timed and stage == "account_qualification" else None,
        "account_usr_policy": (_account_usr_history(camp, dict(camp.get("account_usr_policy") or {}))
                               if include_usr_history else dict(camp.get("account_usr_policy") or {})),
    }


def campaign_profile_ids(camp: dict) -> list[str]:
    """Return the declared account scope without losing legacy single-account tests."""
    ids = [str(value) for value in (camp.get("profile_ids") or []) if value]
    primary = camp.get("profile_id")
    if primary and str(primary) not in ids:
        ids.insert(0, str(primary))
    return ids


def _funnel_step_values(funnel: dict) -> dict:
    return {str(row.get("key")): row.get("value") for row in (funnel.get("steps") or [])}


def funnel_campaign_payload(camp: dict) -> dict:
    """Build a per-account view for a declared funnel test.

    The connected funnel stores are already separated by profile.  Manual
    account metrics may fill provider gaps, but a combined number is never
    copied back into an account row.
    """
    scope = dict(camp.get("funnel_scope") or {})
    step = str(scope.get("changed_step") or camp.get("primary_metric") or "")
    spec = FUNNEL_TEST_STEPS.get(step) or {}
    account_ids = campaign_profile_ids(camp)
    mappings = {str(row.get("profile_id")): row
                for row in account_source_mappings().get("profiles") or []}
    overrides = camp.get("funnel_metrics_by_account") or {}
    try:
        from datetime import date, datetime
        start = datetime.fromisoformat(str(camp.get("start") or "")[:10]).date()
        elapsed = max(1, (date.today() - start).days + 1)
        configured = max(1, int(camp.get("observation_days") or elapsed))
        window_days = min(elapsed, configured)
    except Exception:
        window_days = max(1, int(camp.get("observation_days") or 7))
    accounts = []
    combined = {key: 0 for key in STEP_KEYS}
    combined_have = {key: False for key in STEP_KEYS}
    for pid in account_ids:
        fn = profile_funnel(pid, window_days=window_days)
        values = _funnel_step_values(fn)
        for key, value in (overrides.get(pid) or {}).items():
            if key in STEP_KEYS and _num_or_none(value) is not None:
                values[key] = _num_or_none(value)
        inp = _num_or_none(values.get(spec.get("input")))
        out = _num_or_none(values.get(step))
        actual = round(out / inp * 100, 4) if inp and out is not None else None
        for key in STEP_KEYS:
            value = _num_or_none(values.get(key))
            if value is not None:
                combined[key] += value
                combined_have[key] = True
        prof = profile(pid) or {}
        mapping = mappings.get(pid) or {}
        mapping_issues = list((mapping.get("integrity") or {}).get("issues") or [])
        declared_destination = str(scope.get("destination_id") or "").strip()
        mapped_destination = str(mapping.get("destination_id") or "").strip()
        if declared_destination and mapped_destination != declared_destination:
            mapping_issues.append(
                f"mapped destination {mapped_destination or '(missing)'} does not match test destination {declared_destination}")
        accounts.append({
            "profile_id": pid,
            "profile_label": prof.get("label") or pid,
            "values": values,
            "input": inp,
            "output": out,
            "actual": actual,
            "target": _num_or_none(scope.get("target")) or spec.get("target"),
            "sample_required": int(scope.get("sample_required") or spec.get("sample") or 0),
            "views_required": int(scope.get("views_sample_required") or spec.get("views_sample") or 0),
            "sources": fn.get("sources") or {},
            "updated": fn.get("updated"),
            "source_mapping": {
                "ok": not mapping_issues,
                "oopsie_page_ids": mapping.get("oopsie_page_ids") or [],
                "stacked_link_ids": mapping.get("stacked_link_ids") or [],
                "destination_id": mapped_destination,
                "issues": mapping_issues,
            },
        })
    combined_values = {key: combined[key] if combined_have[key] else None for key in STEP_KEYS}
    combined_input = _num_or_none(combined_values.get(spec.get("input")))
    combined_output = _num_or_none(combined_values.get(step))
    combined_actual = (round(combined_output / combined_input * 100, 4)
                       if combined_input and combined_output is not None else None)
    return {"scope": scope, "step": step, "spec": spec, "window_days": window_days,
            "accounts": accounts,
            "combined": {"values": combined_values, "input": combined_input,
                         "output": combined_output, "actual": combined_actual}}


def _instant(value):
    """Parse an evidence timestamp; date-only values are deliberately insufficient."""
    if not isinstance(value, str) or "T" not in value:
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return result.replace(tzinfo=timezone.utc) if result.tzinfo is None else result.astimezone(timezone.utc)
    except ValueError:
        return None


def _gate_result(camp, gate, accounts, *, action, reason, first_failed=None):
    rank = {"INVALID": 0, "UNSCORED": 1, "WAIT": 2, "MATURING": 3,
            "BELOW_TARGET": 4, "PASS": 5}
    statuses = [row["status"] for row in accounts]
    status = min(statuses, key=lambda x: rank[x]) if statuses else "UNSCORED"
    if status == "BELOW_TARGET":
        action = f"REPAIR_{first_failed.upper()}" if first_failed else (
            "REPAIR_SUBSCRIBER_CONVERSION_OR_YIELD" if gate == 7 else action)
    elif status == "INVALID":
        action = "REPAIR_FUNNEL_TRACKING"
    source_id = camp.get("acquisition_source_test_id")
    source = S.get_campaign(source_id) if source_id and source_id != camp.get("id") else None
    verified_source = bool(source and source.get("evidence_domain") == "funnel" and
                           (source.get("funnel_scope") or {}).get("changed_step") == "subs" and
                           evaluate_funnel_campaign(source).get("gate_status") == "PASS")
    return {"schema_version": "funnel-test.v2", "stage": camp.get("ofm_stage"),
            "gate": gate, "gate_status": status,
            "evidence_result": f"GATE_{gate}_{status}" if status in {"PASS", "BELOW_TARGET"} else None,
            "next_action": action if status != "PASS" else ("START_GATE_7" if gate == 6 else
                           "START_GATE_8" if gate == 7 else "HAND_OFF_TO_30_DAY_ECONOMICS"),
            "reason": reason, "accounts": accounts, "first_failed_step": first_failed,
            "funnel_scope": dict(camp.get("funnel_scope") or {}),
            "protected_acquisition": verified_source or gate == 7 and status == "PASS"}


def _gate_setup(camp, payload=None):
    scope = camp.get("funnel_scope") or {}
    validation = camp.get("ofm_validation") or {}
    missing = []
    if not campaign_profile_ids(camp):
        missing.append("selected account")
    if not str(scope.get("destination_id") or "").strip():
        missing.append("destination ID")
    if not str(scope.get("changed_variable") or "").strip():
        missing.append("one named changed variable")
    for key in ("tracking_valid", "fixed_conditions_valid"):
        if validation.get(key) is None:
            missing.append(key)
    if payload:
        for row in payload["accounts"]:
            mapping = row.get("source_mapping") or {}
            if not mapping.get("ok"):
                missing.append("source mapping for " + row["profile_label"] + ": " +
                               "; ".join(mapping.get("issues") or []))
    invalid = validation.get("tracking_valid") is False or validation.get("fixed_conditions_valid") is False
    return missing, invalid


def _evaluate_gate6(camp):
    payload = funnel_campaign_payload(camp)
    missing, invalid = _gate_setup(camp, payload)
    if missing or invalid:
        status = "INVALID" if invalid else "UNSCORED"
        return {**_gate_result(camp, 6, [{"status": status, "missing": missing}],
                               action="COMPLETE_FUNNEL_TEST_SETUP", reason="Gate 6 setup is incomplete or invalid."),
                "missing": missing, "combined": payload["combined"]}
    now = datetime.now(timezone.utc)
    accounts = []
    first_failed = None
    steps = ("link_clicks", "card_clicks", "fanvue_clicks")
    for row in payload["accounts"]:
        values = row["values"]
        evidence = (camp.get("funnel_evidence_by_account") or {}).get(row["profile_id"]) or {}
        completed = evidence.get("gate6_sample_completed_at") or {}
        result_steps = []
        for step in steps:
            spec = FUNNEL_TEST_STEPS[step]
            inp, out = _num_or_none(values.get(spec["input"])), _num_or_none(values.get(step))
            read_at = _instant(completed.get(step)) if isinstance(completed, dict) else _instant(completed)
            actual = round(out / inp * 100, 4) if inp and out is not None else None
            if (inp is not None and inp < 0) or (out is not None and out < 0):
                status = "INVALID"
            elif inp is None or out is None:
                status = "UNSCORED"
            elif inp < spec["sample"]:
                status = "WAIT"
            elif read_at is None or now < read_at + timedelta(hours=72):
                status = "WAIT"
            else:
                status = "PASS" if actual >= spec["target"] else "BELOW_TARGET"
            result_steps.append({"step": step, "input": inp, "output": out,
                                 "target": spec["target"], "sample_required": spec["sample"],
                                 "actual": actual, "status": status,
                                 "sample_completed_at": completed.get(step) if isinstance(completed, dict) else completed})
        earliest = next((item for item in result_steps if item["status"] != "PASS"), None)
        if earliest and earliest["status"] == "BELOW_TARGET" and first_failed is None:
            first_failed = earliest["step"]
        accounts.append({"profile_id": row["profile_id"], "profile_label": row["profile_label"],
                         "status": earliest["status"] if earliest else "PASS", "steps": result_steps,
                         "first_failed_step": earliest["step"] if earliest and earliest["status"] == "BELOW_TARGET" else None})
    decision = _gate_result(camp, 6, accounts, action="WAIT_FOR_GATE_6_SAMPLE_OR_REPORTING_DELAY",
                            reason="Gate 6 checks bio link, card and arrival in order after each sample and reporting delay.",
                            first_failed=first_failed)
    decision.update({"combined": payload["combined"], "missing": []})
    return decision


def _cohort_windows(evidence):
    rows = evidence.get("acquisition_windows") or []
    return [row for row in rows if isinstance(row, dict)]


def _windows_separate(a, b):
    a_start, a_end = _instant(a.get("start_at")), _instant(a.get("end_at"))
    b_start, b_end = _instant(b.get("start_at")), _instant(b.get("end_at"))
    return (a_start is not None and a_end is not None and b_start is not None and b_end is not None
            and a_start <= a_end and b_start <= b_end and (a_end <= b_start or b_end <= a_start))


def _window_yield(row):
    views, subs = _num_or_none(row.get("instagram_views")), _num_or_none(row.get("subscribers"))
    return round(subs / views * 1000000, 4) if views and subs is not None else None


def _window_read_complete(row):
    end = _instant(row.get("end_at"))
    return row.get("read_window_complete") is True and end is not None and datetime.now(timezone.utc) >= end


def _nonnegative_counts(*values):
    return all(value is not None and value >= 0 for value in values)


def _evaluate_gate7(camp):
    missing, invalid = _gate_setup(camp)
    if missing or invalid:
        status = "INVALID" if invalid else "UNSCORED"
        return {**_gate_result(camp, 7, [{"status": status, "missing": missing}],
                               action="COMPLETE_FUNNEL_TEST_SETUP", reason="Gate 7 setup is incomplete or invalid."),
                "missing": missing}
    accounts = []
    for pid in campaign_profile_ids(camp):
        evidence = (camp.get("funnel_evidence_by_account") or {}).get(pid) or {}
        windows = _cohort_windows(evidence)
        primary_id = evidence.get("primary_window_id")
        primary = next((row for row in windows if row.get("id") == primary_id), None)
        if not primary or not primary_id:
            accounts.append({"profile_id": pid, "status": "UNSCORED",
                             "missing": ["primary attributable acquisition window"],
                             "yield_validation": {"status": "UNSCORED"}})
            continue
        views = _num_or_none(primary.get("instagram_views"))
        visits = _num_or_none(primary.get("platform_visits"))
        subs = _num_or_none(primary.get("subscribers"))
        cvr = round(subs / visits * 100, 4) if visits and subs is not None else None
        yield_per_million = _window_yield(primary)
        if (primary.get("attribution_valid") is False or not primary.get("version_id") or
                (camp.get("id") and primary.get("version_id") != camp.get("id")) or
                any(value is not None and value < 0 for value in (views, visits, subs))):
            status = "INVALID"
        elif primary.get("attribution_valid") is not True or None in (views, visits, subs):
            status = "UNSCORED"
        elif views < 250000 or visits < 500 or not _window_read_complete(primary):
            status = "WAIT"
        else:
            status = "PASS" if cvr >= 12 and yield_per_million >= 400 else "BELOW_TARGET"
        validation = {"status": "WAIT", "method": None}
        if status == "PASS":
            others = [row for row in windows if row.get("id") and row.get("id") != primary_id and
                      row.get("version_id") == primary.get("version_id") and
                      row.get("attribution_valid") is True and
                      _window_read_complete(row) and
                      _nonnegative_counts(_num_or_none(row.get("instagram_views")),
                                          _num_or_none(row.get("subscribers"))) and
                      _windows_separate(primary, row)]
            mature_second = [row for row in others if _num_or_none(row.get("instagram_views")) >= 250000]
            second = next((row for row in mature_second if _window_yield(row) >= 400), None)
            if second:
                validation = {"status": "PASS", "method": "independent_250k_window", "window_ids": [primary_id, second["id"]]}
            else:
                cumulative = [primary] + others
                if len({row.get("id") for row in cumulative}) == len(cumulative) and all(
                        _windows_separate(left, right) for i, left in enumerate(cumulative)
                        for right in cumulative[i + 1:]):
                    cum_views = sum(_num_or_none(row.get("instagram_views")) or 0 for row in cumulative)
                    cum_subs = sum(_num_or_none(row.get("subscribers")) or 0 for row in cumulative)
                    if cum_views >= 1000000:
                        validation = {"status": "PASS" if cum_subs / cum_views * 1000000 >= 400 else "BELOW_TARGET",
                                      "method": "cumulative_1m", "window_ids": [row["id"] for row in cumulative]}
                if validation["status"] == "WAIT" and mature_second:
                    validation = {"status": "BELOW_TARGET", "method": "independent_250k_window",
                                  "window_ids": [primary_id, mature_second[0]["id"]]}
        accounts.append({"profile_id": pid, "status": status, "primary_window_id": primary_id,
                         "cvr": cvr, "subscribers_per_million": yield_per_million,
                         "sample": {"platform_visits": visits, "instagram_views": views},
                         "yield_validation": validation})
    decision = _gate_result(camp, 7, accounts, action="WAIT_FOR_GATE_7_SAMPLE_OR_MEASUREMENTS",
                            reason="Gate 7 requires subscriber conversion and attributable subscriber yield.")
    decision["yield_validation"] = {row["profile_id"]: row["yield_validation"] for row in accounts}
    return decision


def _evaluate_gate8(camp):
    missing, invalid = _gate_setup(camp)
    if missing or invalid:
        status = "INVALID" if invalid else "UNSCORED"
        return {**_gate_result(camp, 8, [{"status": status, "missing": missing}],
                               action="COMPLETE_FUNNEL_TEST_SETUP", reason="Gate 8 setup is incomplete or invalid."),
                "missing": missing}
    now = datetime.now(timezone.utc)
    accounts = []
    for pid in campaign_profile_ids(camp):
        evidence = (camp.get("funnel_evidence_by_account") or {}).get(pid) or {}
        cohorts = [row for row in evidence.get("buyer_cohorts") or [] if isinstance(row, dict)]
        selected = evidence.get("buyer_cohort_id")
        cohort = next((row for row in cohorts if row.get("id") == selected), None)
        if not cohort or not selected:
            accounts.append({"profile_id": pid, "status": "UNSCORED", "missing": ["selected buyer cohort"]})
            continue
        subs = _num_or_none(cohort.get("subscribers"))
        first = _num_or_none(cohort.get("first_buyers"))
        repeat = _num_or_none(cohort.get("repeat_buyers"))
        views = _num_or_none(cohort.get("instagram_views"))
        sub_closed = _instant(cohort.get("subscriber_cohort_closed_at"))
        first_closed = _instant(cohort.get("first_buyer_cohort_closed_at"))
        fbr = round(first / subs * 100, 4) if subs and first is not None else None
        rbr = round(repeat / first * 100, 4) if first and repeat is not None else None
        buyer_yield = round(first / views * 1000000, 4) if views and first is not None else None
        if (cohort.get("attribution_valid") is False or not cohort.get("version_id") or
                (camp.get("id") and cohort.get("version_id") != camp.get("id")) or
                any(value is not None and value < 0 for value in (subs, first, repeat, views))):
            status, failed = "INVALID", None
        elif cohort.get("attribution_valid") is not True or None in (subs, first, views):
            status, failed = "UNSCORED", None
        elif subs < 400 or sub_closed is None or now < sub_closed + timedelta(days=7):
            status, failed = "MATURING", None
        elif views == 0:
            status, failed = "UNSCORED", None
        elif fbr < 12:
            status, failed = "BELOW_TARGET", "first_buyers"
        elif buyer_yield < 48:
            status, failed = "BELOW_TARGET", "first_buyers_per_million"
        elif first < 160 or first_closed is None or now < first_closed + timedelta(days=14):
            status, failed = "MATURING", None
        elif repeat is None:
            status, failed = "UNSCORED", None
        elif rbr < 30:
            status, failed = "BELOW_TARGET", "repeat_buyers"
        else:
            status, failed = "PASS", None
        accounts.append({"profile_id": pid, "status": status, "buyer_cohort_id": selected,
                         "fbr": fbr, "rbr": rbr, "first_buyers_per_million": buyer_yield,
                         "first_buyer_status": ("PASS" if status in {"PASS", "MATURING"} and
                                                first is not None and subs is not None and subs >= 400 and
                                                sub_closed is not None and now >= sub_closed + timedelta(days=7) and
                                                fbr is not None and fbr >= 12 and buyer_yield is not None and
                                                buyer_yield >= 48 else status),
                         "first_failed_step": failed,
                         "sample": {"subscribers": subs, "first_buyers": first, "repeat_buyers": repeat,
                                    "instagram_views": views}})
    first_failed = next((row["first_failed_step"] for row in accounts if row.get("first_failed_step")), None)
    return _gate_result(camp, 8, accounts, action="WAIT_FOR_BUYER_COHORT_MATURITY",
                        reason="Gate 8 reads first buyers after seven days and repeat buyers after fourteen days.",
                        first_failed=first_failed)


def evaluate_funnel_campaign(camp: dict) -> dict:
    step = str((camp.get("funnel_scope") or {}).get("changed_step") or camp.get("primary_metric") or "")
    if step in {"link_clicks", "card_clicks", "fanvue_clicks"}:
        return _evaluate_gate6(camp)
    if step == "subs":
        return _evaluate_gate7(camp)
    if step in {"first_buyers", "repeat_buyers"}:
        return _evaluate_gate8(camp)
    payload = funnel_campaign_payload(camp)
    scope, step, spec = payload["scope"], payload["step"], payload["spec"]
    missing = []
    if not payload["accounts"]:
        missing.append("at least one selected account")
    if not spec:
        missing.append("supported changed funnel step")
    if not str(scope.get("changed_variable") or "").strip():
        missing.append("one named changed variable")
    if not str(scope.get("destination_id") or "").strip():
        missing.append("shared destination")
    validation = camp.get("ofm_validation") or {}
    if validation.get("tracking_valid") is None:
        missing.append("tracking validity")
    if validation.get("fixed_conditions_valid") is None:
        missing.append("fixed-condition validity")
    broken_mappings = [row for row in payload["accounts"]
                       if not (row.get("source_mapping") or {}).get("ok")]
    for row in broken_mappings:
        issues = "; ".join((row.get("source_mapping") or {}).get("issues") or [])
        missing.append(f"source mapping for {row.get('profile_label')}: {issues}")
    if missing:
        return {"schema_version": "funnel-test.v1", "stage": camp.get("ofm_stage"),
                "gate_status": "UNSCORED", "evidence_result": None,
                "next_action": "COMPLETE_FUNNEL_TEST_SETUP",
                "reason": "The funnel test declaration or tracking evidence is incomplete.",
                "missing": missing, "accounts": payload["accounts"],
                "combined": payload["combined"], "funnel_scope": scope}
    if validation.get("tracking_valid") is False or validation.get("fixed_conditions_valid") is False:
        return {"schema_version": "funnel-test.v1", "stage": camp.get("ofm_stage"),
                "gate_status": "INVALID", "evidence_result": None,
                "next_action": "REPAIR_FUNNEL_TRACKING",
                "reason": "Tracking or fixed conditions are invalid.",
                "missing": [], "accounts": payload["accounts"],
                "combined": payload["combined"], "funnel_scope": scope}

    per_account = []
    for row in payload["accounts"]:
        item = dict(row)
        if row.get("actual") is None:
            item["status"] = "UNSCORED"
        elif (row.get("input") or 0) < row.get("sample_required", 0):
            item["status"] = "WAIT"
        elif row.get("views_required") and (row.get("values") or {}).get("views") is not None \
                and (row.get("values") or {}).get("views") < row.get("views_required"):
            item["status"] = "WAIT"
        else:
            item["status"] = "PASS" if row["actual"] >= row["target"] else "BELOW_TARGET"
        per_account.append(item)

    attribution = str(scope.get("attribution_mode") or "per_account")
    judged = per_account
    if attribution == "shared_only":
        combo = payload["combined"]
        required = int(scope.get("sample_required") or spec.get("sample") or 0)
        target = _num_or_none(scope.get("target")) or spec.get("target")
        if combo.get("actual") is None:
            combined_status = "UNSCORED"
        elif (combo.get("input") or 0) < required:
            combined_status = "WAIT"
        else:
            combined_status = "PASS" if combo["actual"] >= target else "BELOW_TARGET"
        statuses = [combined_status]
    else:
        statuses = [row["status"] for row in judged]
        combined_status = None

    try:
        from datetime import date, datetime
        final_day = datetime.fromisoformat(str(camp.get("final_read_at") or camp.get("end") or "")[:10]).date()
        read_open = date.today() >= final_day
    except Exception:
        read_open = False
    if any(status == "UNSCORED" for status in statuses):
        gate, action = "UNSCORED", "COMPLETE_FUNNEL_MEASUREMENTS"
    elif any(status == "WAIT" for status in statuses) or not read_open:
        gate, action = "WAIT", "WAIT_FOR_FUNNEL_SAMPLE_OR_READ"
    elif all(status == "PASS" for status in statuses):
        gate, action = "PASS", "PROTECT_FUNNEL_VERSION"
    else:
        gate, action = "BELOW_TARGET", "REPAIR_CHANGED_FUNNEL_STEP"
    label = spec.get("label") or step
    reason = ({"PASS": f"{label} cleared its declared target for the valid scope.",
               "BELOW_TARGET": f"{label} missed its target in at least one scored account.",
               "WAIT": "The selected account funnels need more sample or the final read date has not arrived.",
               "UNSCORED": "Required funnel measurements are unavailable."})[gate]
    return {"schema_version": "funnel-test.v1", "stage": camp.get("ofm_stage"),
            "gate_status": gate, "evidence_result": label.upper().replace("-", "_") + "_" + gate,
            "next_action": action, "reason": reason, "missing": [],
            "accounts": per_account, "combined": {**payload["combined"], "status": combined_status},
            "funnel_scope": scope, "protected_production": False}


def evaluate_campaign(camp: dict) -> dict:
    # A structured qualification read scores the test even when its batch was scheduled outside the dashboard.
    if camp.get("qualification_schedule") or (camp.get("qualification_read") and
                                             camp.get("ofm_stage") == "account_qualification"):
        import reel_schedule as RS
        return RS.qualification_test_decision(camp)
    if camp.get("evidence_domain") == "funnel":
        return evaluate_funnel_campaign(camp)
    if camp.get("evidence_domain") == "formal_repair":
        try:
            day1 = date.fromisoformat(str(camp.get("start") or "")[:10])
            day7 = date.fromisoformat(str(camp.get("end") or "")[:10])
        except ValueError:
            return {"schema_version": FR.SCHEMA_VERSION, "stage": FR.STAGE,
                    "gate_status": "UNSCORED", "evidence_result": None,
                    "next_action": "DECLARE_FIXED_REPAIR_WEEK",
                    "reason": "Record Day 1 and Day 7 for the fixed repair week.",
                    "missing": ["valid Day 1 and Day 7 dates"]}
        if day7 != day1 + timedelta(days=6):
            return {"schema_version": FR.SCHEMA_VERSION, "stage": FR.STAGE,
                    "gate_status": "INVALID", "evidence_result": None,
                    "next_action": "FIX_REPAIR_WEEK_DATES",
                    "reason": "Formal Repair is one fixed seven-day week.",
                    "missing": ["Day 7 must be six calendar days after Day 1"]}
        if date.today() < day7:
            return {"schema_version": FR.SCHEMA_VERSION, "stage": FR.STAGE,
                    "gate_status": "WAIT", "evidence_result": None,
                    "next_action": "FINISH_FIXED_WEEK",
                    "reason": "Day 7 has not arrived.", "missing": ["Day 7 read"]}
        try:
            return FR.evaluate(camp.get("formal_repair") or {})
        except (TypeError, ValueError) as exc:
            return {"schema_version": FR.SCHEMA_VERSION, "stage": FR.STAGE,
                    "gate_status": "INVALID", "evidence_result": None,
                    "next_action": "FIX_FORMAL_REPAIR_PACKET", "reason": str(exc),
                    "missing": ["valid Formal Repair evidence packet"]}
    if camp.get("evidence_domain") == "carousel":
        sample = dict(camp.get("ofm_sample") or {})
        metrics = dict(camp.get("ofm_metrics") or {})
        payload = {
            "stage": camp.get("ofm_stage") or "baseline",
            "validation": camp.get("ofm_validation") or {},
            "sample": {
                "posts": sample.get("posts", sample.get("reels", 0)),
                "combined_reach": sample.get("combined_reach"),
                "read_age_days": sample.get("read_age_days", camp.get("observation_days")),
                "equal_age_complete": sample.get("equal_age_complete"),
                "sample_complete": sample.get("sample_complete"),
            },
            "metrics": metrics,
        }
        try:
            return CO.evaluate(payload)
        except ValueError as exc:
            return {"schema_version": CO.SCHEMA_VERSION, "stage": camp.get("ofm_stage"),
                    "gate_status": "INVALID", "evidence_result": None,
                    "next_action": "FIX_CAROUSEL_TEST_DECLARATION", "reason": str(exc),
                    "missing": ["valid carousel stage"], "protected_reel_production": True,
                    "reel_cluster_pass_eligible": False}
    if not camp.get("ofm_version"):
        return {
            "schema_version": "legacy-campaign.v1", "stage": "legacy",
            "gate_status": "LEGACY", "evidence_result": None,
            "next_action": "MIGRATE_EXPLICITLY",
            "reason": "This campaign predates the deterministic Iterative OFM schema. Its old ranking remains visible but cannot award an OFM pass.",
            "missing": ["explicit OFM stage, validation, sample and metric state"],
            "protected_production": False,
        }
    try:
        import reel_schedule as RS
        return RS.apply_owner_decision(camp, OFM.evaluate(iterative_campaign_payload(camp)))
    except ValueError as exc:
        return {"schema_version": OFM.SCHEMA_VERSION, "stage": camp.get("ofm_stage"),
                "gate_status": "INVALID", "evidence_result": None,
                "next_action": "FIX_TEST_DECLARATION", "reason": str(exc),
                "missing": ["valid declared stage"], "protected_production": False}


def campaign_view(cid: str) -> dict | None:
    """Campaign view with an authoritative Iterative OFM decision when versioned."""
    c = S.get_campaign(cid)
    if not c:
        return None
    defs = campaign_defaults()
    sample_min = int(c.get("sample_min") or defs.get("sample_min") or 30)   # per-campaign override -> universal default
    variants = [_variant_view(v, c, sample_min, defs) for v in c.get("variants", [])]
    # Legacy rows retain their historical ranking for readback.  Versioned OFM
    # tests never declare a winner by sorting percentages across unlike stages.
    ranked = sorted([v for v in variants if v["primary"]["pct"] is not None],
                    key=lambda v: (v["primary"]["pct"], v["secondary"]["pct"] or 0), reverse=True)
    winner = (ranked[0]["version"] if ranked else None) if not c.get("ofm_version") else None
    iterative = evaluate_campaign(c)
    measurement_lineage = (iterative_campaign_payload(c).get("measurement_lineage") or {}
                           if c.get("evidence_domain") in (None, "reel") and not c.get("qualification_schedule") else {})
    profile_ids = campaign_profile_ids(c)
    profs = [profile(pid) or {"id": pid, "label": pid} for pid in profile_ids]
    prof = profs[0] if profs else {}
    days_left = _days_left(c.get("end"))
    active_state = S.get_business_state()
    return {
        **{k: c.get(k) for k in ("id", "name", "profile_id", "platform", "mode", "evidence_domain",
                                 "reels", "start", "end",
                                 "primary_metric", "secondary_metric", "kpi", "stage", "variables",
                                 "constants", "modification_level", "created", "updated",
                                 "target_reel_count", "observation_days", "enroll_after",
                                 "enrollment_closed_at", "ofm_version", "test_version",
                                 "supersedes_test_id", "ofm_stage", "account_role",
                                 "icp", "position", "brand_core", "face", "relationship_role",
                                 "strategy_cluster", "format",
                                 "ofm_validation", "ofm_sample",
                                 "ofm_metrics", "repairs_used",
                                 "protected_production", "baseline", "final_read_at",
                                 "qualification_window", "account_usr_policy",
                                 "qualification_rules_version", "measurement_policy", "test_timezone", "usr_package",
                                 "production_source_test_id", "production_source_evidence_result",
                                 "buyer_window_open", "first_failed_downstream_gate",
                                 "downstream_maturity", "profile_ids", "funnel_scope",
                                 "funnel_metrics_by_account", "funnel_evidence_by_account",
                                 "formal_repair",
                                 "protected_acquisition", "acquisition_source_test_id")},
        "qualification_schedule": c.get("qualification_schedule"),
        "scheduled_tracking": (__import__('reel_schedule').qualification_test_view(c) if c.get('qualification_schedule') else None),
        "profile_label": prof.get("label"),
        "profile_labels": [p.get("label") or p.get("id") for p in profs],
        "variants": variants, "winner": winner,
        "legacy_winner": winner if not c.get("ofm_version") else None,
        "iterative": iterative,
        "measurement_lineage": measurement_lineage,
        "lineage_coverage": RL.coverage(profile_id=c.get("profile_id"), test_id=c.get("id")),
        "business_state_active": active_state.get("test_id") == c.get("id"),
        "days_left": days_left, "active": days_left is None or days_left >= 0,
        "enrollment": {
            "assigned": sum(len(v.get("reels") or []) for v in c.get("variants", [])),
            "target": c.get("target_reel_count") if c.get("mode") == "next_n" else None,
            "open": c.get("mode") == "next_n" and not c.get("enrollment_closed_at"),
        },
        "stages": AB_STAGES, "ofm_stages": OFM_STAGE_LABELS,
        "mod_levels": MOD_LEVELS, "step_keys": STEP_KEYS,
        "sample_min": sample_min, "sample_min_override": c.get("sample_min"), "defaults": defs,
    }


def is_deterministic_campaign(campaign: dict | None) -> bool:
    """True only for declared Iterative OFM Test IDs.

    Pre-schema A/B campaigns remain readable as history, but never count as a
    live test or drive the weekly control page.
    """
    return bool((campaign or {}).get("ofm_version"))


def campaigns_list() -> dict:
    """Declared OFM tests plus separate legacy and archived history."""
    out = []
    for c in S.get_campaigns():
        cv = campaign_view(c["id"]) or {}
        best = None
        for v in cv.get("variants", []):
            if v["version"] == cv.get("winner"):
                best = v
        dl = cv.get("days_left")
        ended = dl is not None and dl < 0
        archived = bool(c.get("archived"))
        deterministic = is_deterministic_campaign(c)
        out.append({
            "id": c["id"], "name": c.get("name"), "profile_id": c.get("profile_id"),
            "profile_ids": campaign_profile_ids(c),
            "profile_label": cv.get("profile_label"), "profile_labels": cv.get("profile_labels"),
            "platform": c.get("platform"), "evidence_domain": c.get("evidence_domain") or "reel",
            "funnel_scope": c.get("funnel_scope") or {},
            "mode": c.get("mode"), "stage": c.get("stage"), "ofm_version": c.get("ofm_version"),
            "ofm_stage": c.get("ofm_stage"), "start": c.get("start"), "end": c.get("end"),
            "planned_start": c.get("planned_start") if "planned_start" in c else c.get("start"),
            "created": c.get("created"), "updated": c.get("updated"),
            "days_left": dl, "archived": archived, "ended": ended,
            "deterministic": deterministic,
            "active": deterministic and (not archived) and (not ended),
            "variants": len(c.get("variants", [])), "winner": cv.get("winner"),
            "legacy_winner": cv.get("legacy_winner"),
            "primary_metric": c.get("primary_metric"), "secondary_metric": c.get("secondary_metric"),
            "winner_verdict": best.get("verdict") if best else None,
            "gate_status": (cv.get("iterative") or {}).get("gate_status"),
            "gate_reason": (cv.get("iterative") or {}).get("reason"),
            "gate_missing": (cv.get("iterative") or {}).get("missing") or [],
            "validation": {key: (c.get("ofm_validation") or {}).get(key) for key in
                           ("tracking_valid", "account_healthy", "fixed_conditions_valid")},
            "evidence_result": (cv.get("iterative") or {}).get("evidence_result"),
            "next_action": (cv.get("iterative") or {}).get("next_action"),
            "business_state_active": cv.get("business_state_active"),
              "enrollment": cv.get("enrollment"),
              "qualification_schedule": cv.get("qualification_schedule"),
              "scheduled_tracking": cv.get("scheduled_tracking"),
        })
    out.sort(key=lambda c: (c.get("active"), c.get("created") or ""), reverse=True)
    tests = [c for c in out if c["deterministic"] and not c["archived"]]
    legacy = [c for c in out if not c["deterministic"] and not c["archived"]]
    archived = [c for c in out if c["archived"]]
    summary = {"declared": len(tests), "active": 0, "waiting": 0, "ready": 0, "setup": 0,
               "legacy": len(legacy), "archived": len(archived)}
    for row in tests:
        gate = str(row.get("gate_status") or "UNSCORED").upper()
        if gate in {"PASS", "BELOW_TARGET", "INVALID"}:
            summary["ready"] += 1
        elif gate in {"WAIT", "MATURING"}:
            summary["waiting"] += 1
        elif gate in {"UNSCORED", ""}:
            summary["setup"] += 1
        else:
            summary["active"] += 1
    return {"campaigns": tests, "legacy": legacy,
            "archived": archived, "summary": summary,
            "stages": AB_STAGES, "ofm_stages": OFM_STAGE_LABELS, "mod_levels": MOD_LEVELS,
            "profiles": pickers()["profiles"], "step_options": STEPS, "step_keys": STEP_KEYS}


def fresh_setup_summary(profile_id: str) -> dict:
    return FA.summary(profile_id)


def accounts_view() -> dict:
    """Editable account registry with deterministic test and routing status."""
    mapping_rows = {str(row.get("profile_id")): row
                    for row in account_source_mappings().get("profiles", [])}
    tests = [row for row in S.get_campaigns()
             if is_deterministic_campaign(row) and not row.get("archived")]
    result = []
    for row in profiles(include_archived=True, include_bonus=False):
        pid = str(row.get("id") or "")
        related = [test for test in tests if pid in campaign_profile_ids(test)]
        related.sort(key=lambda item: item.get("updated") or item.get("created") or "", reverse=True)
        current = related[0] if related else None
        decision = evaluate_campaign(current) if current else {}
        mapping = mapping_rows.get(pid) or {
            "integrity": {"ok": False, "issues": ["account is archived"] if row.get("archived") else
                           ["source mapping has not been configured"]},
            "source_status": {},
        }
        funnel = profile_funnel(pid) if not row.get("archived") else {}
        bottleneck = funnel.get("bottleneck") or {}
        result.append({
            **row,
            **({"owner_qualification_controls": True, "qualification_revision": FA._digest(row)} if OW.enabled() else {}),
            "fresh_setup_summary": fresh_setup_summary(pid),
            "ig_handle": row.get("ig_handle") or "",
            "fb_page_id": row.get("fb_page_id") or "",
            "adspower_profile": row.get("adspower_profile") or "",
            "analytics_source": row.get("analytics_source") or "",
            "zernio_account_id": row.get("zernio_account_id") or "",
            "oopsie_page_ids": list(row.get("oopsie_pages") or []),
            "stacked_link_ids": list(row.get("stacked_link_match") or []),
            "destination_id": row.get("destination_id") or "platform:shared",
            "destination_label": row.get("destination_label") or "Shared Platform destination",
            "mapping": mapping,
            "active_test": ({
                "id": current.get("id"), "name": current.get("name"),
                "stage": current.get("ofm_stage"),
                "gate_status": decision.get("gate_status"),
                "next_action": decision.get("next_action"),
            } if current else None),
            "funnel_bottleneck": bottleneck.get("label") or bottleneck.get("key"),
        })
    active = [row for row in result if not row.get("archived")]
    return {
        "schema_version": "accounts-admin.v1",
        "summary": {
            "active": len(active),
            "instagram": sum(1 for row in active if row.get("platform") == "instagram"),
            "facebook": sum(1 for row in active if row.get("platform") == "facebook"),
            "mapped": sum(1 for row in active if (row.get("mapping") or {}).get("integrity", {}).get("ok")),
            "with_test": sum(1 for row in active if row.get("active_test")),
        },
        "accounts": active,
        "archived": [row for row in result if row.get("archived")],
    }


def _days_left(end: str | None):
    if not end:
        return None
    try:
        from datetime import date
        y, m, d = (int(x) for x in str(end)[:10].split("-"))
        return (date(y, m, d) - date.today()).days
    except Exception:
        return None


def next_campaign_id() -> str:
    n = 0
    for c in S.get_campaigns():
        try:
            n = max(n, int(str(c.get("id", "")).split("_")[-1]))
        except Exception:
            pass
    return f"camp_{n + 1:04d}"


def _declared_account_usr_limit(profile_id: str | None, *, exclude_id: str | None = None) -> int | None:
    """Return the strictest already declared limit for one account."""
    if not profile_id:
        return None
    limits = []
    for row in S.get_campaigns():
        if (row.get("id") == exclude_id or row.get("evidence_domain", "reel") != "reel" or
                str(row.get("profile_id") or "") != str(profile_id)):
            continue
        limit = _num_or_none((row.get("account_usr_policy") or {}).get("limit"))
        if limit in (2, 3):
            limits.append(int(limit))
    return min(limits) if limits else None


def _campaign_candidate(payload: dict, *, campaign_id: str, business_state: dict | None = None) -> dict:
    """Create a deterministic Iterative OFM test with one initial evidence bucket."""
    if (payload.get("protected_production") or payload.get("production_source_test_id") or
            payload.get("production_source_evidence_result")):
        raise ValueError("Production protection is created only from a valid Stage A PASS")
    cid = campaign_id
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    evidence_domain = str(payload.get("evidence_domain") or "reel")
    profile_ids = [str(value) for value in (payload.get("profile_ids") or []) if value]
    primary_profile_id = payload.get("profile_id") or (profile_ids[0] if profile_ids else None)
    if primary_profile_id and str(primary_profile_id) not in profile_ids:
        profile_ids.insert(0, str(primary_profile_id))
    if evidence_domain != "funnel" and len(profile_ids) > 1:
        raise ValueError("Reel tests are account-scoped; create one Test ID per account")
    unknown = [pid for pid in profile_ids if profile(pid) is None]
    if evidence_domain == "funnel" and unknown:
        raise ValueError("unknown profile scope: " + ", ".join(unknown))
    prof = profile(primary_profile_id) or {}
    FA.require_campaign_ready({"profile_id": primary_profile_id, "profile_ids": profile_ids,
                               "evidence_domain": evidence_domain})
    start = payload.get("start") or now[:10]
    v1 = {"version": "V1", "label": "common ancestor", "genotype": payload.get("genotype_v1", ""),
          "reels": payload.get("reels", []), "start": start, "end": payload.get("end"),
          "metrics": {}, "note": payload.get("v1_note", "")}
    active = S.get_business_state() if business_state is None else business_state
    funnel_scope = dict(payload.get("funnel_scope") or {})
    if evidence_domain == "funnel":
        changed_step = str(funnel_scope.get("changed_step") or payload.get("primary_metric") or "link_clicks")
        if changed_step not in FUNNEL_TEST_STEPS:
            raise ValueError("unsupported funnel step: " + changed_step)
        funnel_scope["changed_step"] = changed_step
        funnel_scope.setdefault("attribution_mode", "per_account")
        funnel_scope.setdefault("aggregation_mode", "separate_then_combined")
        if not str(funnel_scope.get("destination_id") or "").strip():
            mapped_destinations = {
                str((profile(pid) or {}).get("destination_id") or "platform:shared").strip()
                for pid in profile_ids
            }
            if len(mapped_destinations) > 1:
                raise ValueError(
                    "selected accounts use different destinations; fix their saved mappings or create separate tests")
            funnel_scope["destination_id"] = next(iter(mapped_destinations), "")
        if not str(funnel_scope.get("destination_label") or "").strip():
            destination_labels = {
                str((profile(pid) or {}).get("destination_label") or "Shared Platform destination").strip()
                for pid in profile_ids
            }
            funnel_scope["destination_label"] = (next(iter(destination_labels))
                                                   if len(destination_labels) == 1
                                                   else funnel_scope.get("destination_id") or "")
        funnel_scope.setdefault("changed_variable", "")
        funnel_scope.setdefault("destination_change", changed_step in {"fanvue_clicks", "subs"})
        declared_stage = ("buyer_conversion" if changed_step in {"first_buyers", "repeat_buyers"}
                          else "destination_conversion" if changed_step == "subs" else "funnel_path")
    elif evidence_domain == "carousel":
        declared_stage = str(payload.get("ofm_stage") or "baseline").strip().lower().replace("-", "_")
        if declared_stage not in CO.STAGES:
            raise ValueError("unknown carousel stage: " + declared_stage)
    elif evidence_domain == "formal_repair":
        declared_stage = FR.STAGE
    else:
        declared_stage = OFM.normalize_stage(payload.get("ofm_stage") or "account_qualification")
    qualification_window = dict(payload.get("qualification_window") or {})
    qualification_rules_version = payload.get("qualification_rules_version")
    measurement_policy = dict(payload.get("measurement_policy") or {})
    test_timezone = str(payload.get("test_timezone") or "Asia/Bangkok")
    U.zone(test_timezone)
    if evidence_domain == "reel" and declared_stage == "account_qualification":
        qualification_rules_version = qualification_rules_version or U.QUALIFICATION_RULES
        qualification_window.setdefault("phase", "v1")
        if qualification_rules_version == U.QUALIFICATION_RULES:
            measurement_policy = measurement_policy or {"schema_version": U.POLICY, "min_age_hours": 48, "max_age_hours": 49}  # owner 2026-10-26: "i think 48 hours are enough tbh" (was 72)
            qualification_window.setdefault("day1", None)
            qualification_window.setdefault("deadline", None)
            if qualification_window.get("day1") and qualification_window.get("deadline") is None:
                # Owner 2026-10-20: the read is due 72 h after the LAST Reel. Until Reels post this is only a placeholder
                # (planned Day 1 + 4 for ~2 days of posting); activate_qualification_clock sets the real date.
                qualification_window["deadline"] = (date.fromisoformat(str(qualification_window["day1"])[:10]) + timedelta(days=4)).isoformat()
        qualification_window.setdefault("matched_retest", False)
    if measurement_policy:
        U.read_policy({"measurement_policy": measurement_policy})
    # The operator nine-EC rotation is a declared historical design for batches already scheduled under it.
    legacy_design = payload.get("qualification_rules_version") == "operator-qualification-rotation.v1"
    design = TD.snapshot(declared_stage) if evidence_domain == "reel" and not legacy_design else None
    if "_inherit_test_design" in payload:            # a new version of an existing test keeps that test's design
        inherited = payload.get("_inherit_test_design")
        design = dict(inherited) if isinstance(inherited, dict) else None
    if design and payload.get("target_reel_count") not in (None, "") and int(payload["target_reel_count"]) != design["reels"]:
        raise ValueError(f"{declared_stage} tests use the configured design: {design['label']}; change it in Test design settings")
    account_usr_policy = dict(payload.get("account_usr_policy") or {})
    if evidence_domain == "reel":
        prior_limit = _declared_account_usr_limit(primary_profile_id)
        account_usr_policy.setdefault("limit", prior_limit or 3)
        if account_usr_policy["limit"] not in (2, 3):
            raise ValueError("account USR limit must be 2 or 3")
        if prior_limit == 2 and account_usr_policy["limit"] != 2:
            raise ValueError("a declared two-batch account USR limit cannot be raised mid-test")
    camp = {
        "id": cid, "name": payload.get("name") or f"Campaign {cid}",
        "evidence_domain": evidence_domain,
        "profile_id": primary_profile_id, "profile_ids": profile_ids,
        "platform": prof.get("platform") or payload.get("platform"),
        "mode": payload.get("mode", "carousels" if evidence_domain == "carousel" else "reels"),
        "reels": payload.get("reels", []),
        "start": payload.get("start") or now[:10], "end": payload.get("end"),
        "primary_metric": payload.get("primary_metric", "link_clicks"),
        "secondary_metric": payload.get("secondary_metric", "subs"),
        "kpi": payload.get("kpi", {}), "stage": "formulate",
        "ofm_version": 1,
        "test_version": max(1, int(payload.get("test_version") or 1)),
        "supersedes_test_id": payload.get("supersedes_test_id"),
        "ofm_stage": declared_stage,
        "account_role": payload.get("account_role") or "tester",
        "icp": payload.get("icp") or active.get("active_icp") or {},
        "position": payload.get("position") or active.get("active_position") or {},
        "brand_core": payload.get("brand_core") or active.get("active_brand_core") or {},
        "face": payload.get("face") or active.get("active_face") or {},
        "relationship_role": (payload.get("relationship_role") or
                              active.get("active_relationship_role") or {}),
        "strategy_cluster": payload.get("strategy_cluster") or active.get("strategy_cluster") or {},
        "format": (payload.get("format") or ({"id": "carousel", "label": "Carousel"}
                                              if evidence_domain == "carousel" else active.get("format") or {})),
        "ofm_validation": payload.get("ofm_validation") or {
            "tracking_valid": None, "account_healthy": None, "fixed_conditions_valid": None,
        },
        "ofm_sample": payload.get("ofm_sample") or ({
            "posts": 0, "combined_reach": None, "read_age_days": 7,
            "equal_age_complete": False, "sample_complete": False,
        } if evidence_domain == "carousel" else {
            "reels": 0, "combined_reach": None, "equal_age_complete": False, "sample_complete": False,
        }),
        "ofm_metrics": payload.get("ofm_metrics") or {},
        "repairs_used": payload.get("repairs_used") or {"account_qualification": 0, "usr": 0, "pvr": 0},
        "protected_production": False,
        "baseline": payload.get("baseline") or {},
        "final_read_at": payload.get("final_read_at") or payload.get("end"),
        "qualification_window": qualification_window,
        "qualification_rules_version": qualification_rules_version,
        "test_design": design,
        "measurement_policy": measurement_policy, "test_timezone": test_timezone,
        "usr_package": payload.get("usr_package"),
        "account_usr_policy": account_usr_policy,
        "buyer_window_open": payload.get("buyer_window_open"),
        "first_failed_downstream_gate": payload.get("first_failed_downstream_gate"),
        "downstream_maturity": payload.get("downstream_maturity"),
        "funnel_scope": funnel_scope,
        "funnel_metrics_by_account": payload.get("funnel_metrics_by_account") or {},
        "funnel_evidence_by_account": payload.get("funnel_evidence_by_account") or {},
        "formal_repair": payload.get("formal_repair") or {},
        "protected_acquisition": bool(payload.get("protected_acquisition")),
        "acquisition_source_test_id": payload.get("acquisition_source_test_id"),
        "variables": payload.get("variables", []), "constants": payload.get("constants", []),
        "target_reel_count": (design["reels"] if design else
                              max(9 if declared_stage == "account_qualification" else 1, int(payload.get("target_reel_count") or 9))),
        "observation_days": max(1, int(payload.get("observation_days") or
                                        (7 if evidence_domain == "carousel" else 14))),
        "enroll_after": payload.get("enroll_after") or now,
        "enrollment_closed_at": None,
        "modification_level": None, "variants": [v1], "created": now, "updated": now,
    }
    return camp


@S.campaigns_serialized
def create_campaign(payload: dict) -> dict:
    camp = _campaign_candidate(payload, campaign_id=next_campaign_id())
    evidence_domain = camp['evidence_domain']
    v1 = camp['variants'][0]
    if camp.get("profile_id") and evidence_domain != "funnel":
        lineage_by_url = payload.get("lineage_by_url") or {}
        for url in v1.get("reels") or []:
            RL.bind_campaign(camp["profile_id"], url, camp, v1,
                             supplemental=(lineage_by_url.get(url) or {
                                 "execution_concept_id": payload.get("execution_concept_id"),
                                 "reel_variant_id": payload.get("reel_variant_id") or v1.get("version"),
                             }), source="test_creation", _pending_campaign=camp)
    if camp.get("profile_id"):
        try:
            from . import work_planning as WP
        except ImportError:
            import work_planning as WP
        camp["work_planning_seed"] = WP.test_task_seed(camp)
    return S.upsert_campaign(camp)


def activate_qualification_clock(camp: dict, lineage: list[dict]) -> dict:
    """Start at the first actual V1 publication, never at Test creation."""
    if camp.get("ofm_stage") != "account_qualification" or camp.get("qualification_rules_version") != U.QUALIFICATION_RULES:
        return camp
    window = dict(camp.get("qualification_window") or {})
    times = [U.instant(r["published_at"], camp.get("test_timezone") or "Asia/Bangkok") for r in lineage
             if r.get("published_at") and r.get("profile_id") == camp.get("profile_id") and r.get("test_id") == camp["id"]]
    if not times or window.get("phase", "v1") not in ("v1", "v2"):
        return camp
    first_day = min(times).astimezone(U.zone(camp.get("test_timezone") or "Asia/Bangkok")).date()
    if window.get("day1") and first_day.isoformat() != window["day1"]:
        raise ValueError("earlier publication conflicts with the frozen Day 1; owner review required")
    # Owner 2026-10-20: the decision is due exactly 72 h after the LAST Reel - no Day 1 + N floor.
    last_day = max(times).astimezone(U.zone(camp.get("test_timezone") or "Asia/Bangkok")).date()
    window.update(day1=first_day.isoformat(), deadline=(last_day + timedelta(days=3)).isoformat())
    camp = {**camp, "qualification_window": window}
    return S.upsert_campaign(camp)


def create_campaign_version(cid: str, patch: dict | None = None, *,
                            owner_approved: bool = False) -> dict | None:
    """Create a clean Test ID for the next version of an existing test.

    Structural creative constraints may carry forward, but evidence, sample,
    repairs and winner state never do. This makes it impossible for an old PASS
    to become evidence for the new version merely because the recipe is related.
    """
    source = S.get_campaign(cid)
    if not source:
        return None
    overrides = dict(patch or {})
    previous_limit = (source.get("account_usr_policy") or {}).get("limit")
    revised_limit = (overrides.get("account_usr_policy") or {}).get("limit")
    if previous_limit == 2 and revised_limit is not None and revised_limit != 2:
        raise ValueError("a declared two-batch account USR limit cannot be raised mid-test")
    parent_fields = {"icp", "position", "brand_core", "face", "relationship_role"}
    changed_parents = sorted(
        key for key in parent_fields
        if key in overrides and overrides.get(key) != source.get(key))
    if changed_parents and not owner_approved:
        raise PermissionError(
            "owner approval required for campaign parent changes: " + ", ".join(changed_parents))

    if source.get("ofm_stage") == "account_qualification" and (source.get("measurement_policy") or {}).get("schema_version") == U.POLICY:
        availability = U.v2_availability(source)
        if not availability["available"]:
            raise ValueError("; ".join(availability["reasons"]))
    next_version = max(1, int(source.get("test_version") or 1)) + 1
    carried_qualification_window = dict(source.get("qualification_window") or {})
    if source.get("ofm_stage") == "account_qualification":
        if not carried_qualification_window.get("day1") and not source.get("measurement_policy"):
            carried_qualification_window["day1"] = source.get("start")
        # Owner 2026-10-19: the V2 has its own clock - Day 1 is its own first post, decided 72 h after its own last Reel.
        carried_qualification_window = {"phase": "v2", "matched_retest": False, "day1": None, "deadline": None,
                                        "v1_day1": carried_qualification_window.get("day1"),
                                        "v1_deadline": carried_qualification_window.get("deadline")}
    payload = {
        "name": overrides.pop("name", None) or f"{source.get('name') or cid} v{next_version}",
        "profile_id": source.get("profile_id"),
        "platform": source.get("platform"),
        "mode": source.get("mode") or "reels",
        "evidence_domain": source.get("evidence_domain") or "reel",
        "ofm_stage": source.get("ofm_stage") or "account_qualification",
        "account_role": source.get("account_role") or "tester",
        "icp": source.get("icp") or {},
        "position": source.get("position") or {},
        "brand_core": source.get("brand_core") or {},
        "face": source.get("face") or {},
        "relationship_role": source.get("relationship_role") or {},
        "strategy_cluster": source.get("strategy_cluster") or {},
        "format": source.get("format") or {},
        "profile_ids": campaign_profile_ids(source),
        "funnel_scope": source.get("funnel_scope") or {},
        "funnel_metrics_by_account": {},
        "funnel_evidence_by_account": {},
        "formal_repair": {},
        "protected_acquisition": False,
        "acquisition_source_test_id": source.get("acquisition_source_test_id"),
        "test_version": next_version,
        "supersedes_test_id": source.get("id"),
        "reels": [],
        "ofm_validation": {
            "tracking_valid": None, "account_healthy": None, "fixed_conditions_valid": None,
        },
        "ofm_sample": {
            "reels": 0, "combined_reach": None,
            "equal_age_complete": False, "sample_complete": False,
        },
        "ofm_metrics": {},
        "repairs_used": {"account_qualification": (int((source.get("repairs_used") or {}).get("account_qualification") or 0) + 1)
                         if source.get("ofm_stage") == "account_qualification" else 0,
                         "usr": 0, "pvr": 0},
        "protected_production": False,
        "baseline": {},
        "final_read_at": None,
        "qualification_window": carried_qualification_window,
        "qualification_rules_version": source.get("qualification_rules_version") or OFM.qualification_rules(source)["version"],
        "_inherit_test_design": source.get("test_design"),
        "measurement_policy": source.get("measurement_policy") or {},
        "test_timezone": source.get("test_timezone") or "Asia/Bangkok",
        "usr_package": None,
        "account_usr_policy": {"limit": (source.get("account_usr_policy") or {}).get("limit")},
        "buyer_window_open": None,
        "first_failed_downstream_gate": None,
        "downstream_maturity": None,
    }
    allowed = {
        "profile_id", "profile_ids", "platform", "mode", "evidence_domain", "ofm_stage",
        "account_role", "icp", "position", "brand_core", "face", "relationship_role",
        "strategy_cluster", "format",
        "start", "end", "primary_metric", "secondary_metric", "kpi", "target_reel_count",
        "observation_days", "enroll_after",
        "funnel_scope", "funnel_metrics_by_account",
        "funnel_evidence_by_account", "acquisition_source_test_id", "formal_repair",
        "qualification_window", "account_usr_policy", "final_read_at",
    }
    payload.update({key: value for key, value in overrides.items() if key in allowed})
    return create_campaign(payload)


def start_production_from_a(cid: str) -> dict | None:
    """Create a clean, protected Production Test ID from a valid Stage A PASS.

    Stage A is the qualification gate for the Cluster × Format. It authorizes
    fresh Production episodes on the same account; formal Stage B is optional.
    The new Production record has clean measurements and retains the A Test ID
    as its provenance.
    """
    source = S.get_campaign(cid)
    if not source:
        return None
    decision = evaluate_campaign(source)
    if (str(source.get("ofm_stage") or "") not in {"stage_a", "usr_repair", "pvr_repair"} or
            str(decision.get("gate_status") or "").upper() != "PASS" or
            str(decision.get("evidence_result") or "").upper() != "A_PASS"):
        raise ValueError("Production requires a valid Stage A PASS on this account")
    for existing in S.get_campaigns():
        if (existing.get("ofm_stage") == "production" and
                existing.get("production_source_test_id") == source.get("id") and
                not existing.get("archived")):
            return existing
    production = create_campaign_version(
        cid,
        {"name": f"{source.get('name') or cid} · Production",
         "ofm_stage": "production", "account_role": "production"},
    )
    if not production:
        return None
    production["protected_production"] = True
    production["production_source_test_id"] = source["id"]
    production["production_source_evidence_result"] = "A_PASS"
    production["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    return S.upsert_campaign(production)


def update_campaign(cid: str, patch: dict, *, owner_approved: bool = False) -> dict | None:
    c = S.get_campaign(cid)
    if not c:
        return None
    if c.get("archived"):
        raise ValueError("Restore the archived Test through Test management before editing it")
    for key in ("profile_id", "profile_ids", "archived", "planned_start", "management_history"):
        if key in patch and patch[key] != c.get(key):
            raise ValueError("Use Test management to change " + key + " with a revision and audit reason")
    if (c.get("measurement_policy") or {}).get("schema_version") == U.POLICY:
        for key in ("measurement_policy", "test_timezone", "qualification_rules_version"):
            if key in patch and patch[key] != c.get(key):
                raise ValueError("declared measurement policy is fixed; create a new Test")
        old_window = c.get("qualification_window") or {}
        if "qualification_window" in patch and any(patch["qualification_window"].get(k) != old_window.get(k)
                                                    for k in ("day1", "deadline", "phase")):
            raise ValueError("qualification clock and phase are controlled by publication/version actions")
        if "ofm_sample" in patch and patch["ofm_sample"] != c.get("ofm_sample"):
            raise ValueError("timed sample completion is derived from immutable snapshots")
        if "ofm_metrics" in patch and any(patch["ofm_metrics"].get(k) != (c.get("ofm_metrics") or {}).get(k)
                for k in ("usr", "usr_numerator", "usr_denominator", "usr_source")):
            raise ValueError("timed USR is derived from immutable snapshots")
    if "account_usr_policy" in patch:
        old_limit = (c.get("account_usr_policy") or {}).get("limit")
        new_limit = (patch.get("account_usr_policy") or {}).get("limit")
        account_limit = _declared_account_usr_limit(c.get("profile_id"), exclude_id=cid)
        if (old_limit == 2 or account_limit == 2) and new_limit != 2:
            raise ValueError("a declared two-batch account USR limit cannot be raised mid-test")
        if new_limit not in (2, 3):
            raise ValueError("account USR limit must be 2 or 3")
    immutable_protection = {"protected_production", "production_source_test_id",
                            "production_source_evidence_result"} & set(patch)
    if immutable_protection:
        raise ValueError("Production protection is created only from a valid Stage A PASS")
    parent_fields = {"icp", "position", "brand_core", "face", "relationship_role"}
    changed_parents = sorted(
        key for key in parent_fields if key in patch and patch.get(key) != c.get(key))
    if changed_parents and not owner_approved:
        raise PermissionError(
            "owner approval required for campaign parent changes: " + ", ".join(changed_parents))
    if "ofm_stage" in patch and patch.get("ofm_stage") != c.get("ofm_stage"):
        raise ValueError(
            "a stage change requires a new Test ID; use create_campaign_version / new_version")
    if "profile_ids" in patch:
        ids = [str(value) for value in (patch.get("profile_ids") or []) if value]
        if c.get("evidence_domain") != "funnel" and len(ids) > 1:
            raise ValueError("Reel tests are account-scoped; use one Test ID per account")
        unknown = [pid for pid in ids if profile(pid) is None]
        if c.get("evidence_domain") == "funnel" and unknown:
            raise ValueError("unknown profile scope: " + ", ".join(unknown))
        patch = dict(patch)
        patch["profile_ids"] = ids
        if ids:
            patch["profile_id"] = ids[0]
    c.update({k: v for k, v in patch.items() if k not in ("id", "created")})
    c["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    return S.upsert_campaign(c)


def archive_campaign(cid: str, archived: bool = True) -> dict | None:
    """Archive (or restore) a campaign. Archived campaigns are hidden from the active list and their
    reels drop off the daily scrape cadence (back to weekly), but the data is kept."""
    return update_campaign(cid, {"archived": archived})


def set_variant_metrics(cid: str, version: str, metrics: dict) -> dict | None:
    """Manually set (or scan-fill) a variant's funnel metrics."""
    c = S.get_campaign(cid)
    if not c:
        return None
    for v in c.get("variants", []):
        if v.get("version") == version:
            v.setdefault("metrics", {}).update({k: metrics.get(k) for k in
                        ("views", "profile_visits", "link_clicks", "card_clicks", "fanvue_clicks", "subs", "revenue", "cost")
                        if metrics.get(k) is not None})
            break
    c["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    return S.upsert_campaign(c)


def set_variant_scope(cid: str, version: str, reels=None, start=None, end=None) -> dict | None:
    """Assign click-selected reels (for views/profile-visit attribution) and/or the date window
    (for the below-fold metrics) to one variant. Metrics then recompute from the daily database."""
    c = S.get_campaign(cid)
    if not c:
        return None
    for v in c.get("variants", []):
        if v.get("version") == version:
            if reels is not None:
                v["reels"] = reels
            if start is not None:
                v["start"] = start
            if end is not None:
                v["end"] = end
            break
    c["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    return S.upsert_campaign(c)


@S.campaigns_serialized
def add_reels_to_variant(cid: str, version: str, reels: list[str], *,
                         lineage_by_url: dict | None = None,
                         owner_approved: bool = False) -> dict | None:
    """Add Reel URLs to a test variant without replacing its current assignments."""
    c = S.get_campaign(cid)
    if not c:
        return None
    for v in c.get("variants", []):
        if str(v.get("version")) == str(version):
            if not c.get("profile_id"):
                raise ValueError("test needs profile_id before published Reels can be assigned")
            for url in reels or []:
                if url:
                    RL.bind_campaign(c["profile_id"], url, c, v,
                                     supplemental=(lineage_by_url or {}).get(url) or {},
                                     owner_approved=owner_approved,
                                     source="manual_test_assignment")
            cur = v.setdefault("reels", [])
            for url in reels or []:
                if url and url not in cur:
                    cur.append(url)
            break
    else:
        return None
    c["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    return S.upsert_campaign(c)


def auto_enroll_new_reels(profile_id: str, reels: list[dict]) -> list[dict]:
    """Assign newly discovered Zernio Reels to active ``next_n`` tests.

    Enrollment uses the Reel's publication timestamp and the campaign's exact ``enroll_after`` timestamp,
    so the first Zernio refresh cannot accidentally pull historical Reels into a newly-created test.  Once
    the target count is reached, the test's end date becomes the last enrolled Reel date plus its chosen
    observation window.
    """
    from datetime import datetime, timedelta

    def _dt(value):
        try:
            return datetime.fromisoformat(str(value or "").replace("Z", "+00:00")).replace(tzinfo=None)
        except Exception:
            return None

    assignments = []
    candidates = sorted([r for r in (reels or []) if r.get("url") and _dt(r.get("published_at"))],
                        key=lambda r: r.get("published_at") or "")
    for camp in S.get_campaigns():
        if camp.get("profile_id") != profile_id or camp.get("mode") != "next_n" or camp.get("archived"):
            continue
        if camp.get("enrollment_closed_at"):
            continue
        variants = camp.get("variants") or []
        if not variants:
            continue
        variant = variants[0]
        assigned = variant.setdefault("reels", [])
        target = max(1, int(camp.get("target_reel_count") or TD.reels(camp)))
        cutoff = _dt(camp.get("enroll_after") or camp.get("created"))
        for reel in candidates:
            if len(assigned) >= target:
                break
            published = _dt(reel.get("published_at"))
            if cutoff and published and published < cutoff:
                continue
            if reel["url"] in assigned:
                continue
            RL.bind_campaign(profile_id, reel["url"], camp, variant,
                             supplemental={"platform_post_id": reel.get("platform_post_id"),
                                           "published_at": reel.get("published_at")},
                             source="next_n_auto_enrollment")
            assigned.append(reel["url"])
            assignments.append({"campaign_id": camp.get("id"), "campaign": camp.get("name"),
                                "version": variant.get("version"), "url": reel["url"]})
        if len(assigned) >= target:
            enrolled = [r for r in candidates if r.get("url") in assigned]
            last = max((_dt(r.get("published_at")) for r in enrolled), default=None)
            if last:
                camp["end"] = (last + timedelta(days=max(1, int(camp.get("observation_days") or 14)))).date().isoformat()
                variant["end"] = camp["end"]
            camp["enrollment_closed_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        camp["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        S.upsert_campaign(camp)
    return assignments


def add_variant(cid: str, mod_level: str | None = None, genotype: str = "", note: str = "") -> dict | None:
    """Breed the next generation V(n+1) from the current campaign."""
    c = S.get_campaign(cid)
    if not c:
        return None
    n = len(c.get("variants", [])) + 1
    c.setdefault("variants", []).append(
        {"version": f"V{n}", "label": f"generation {n}", "genotype": genotype,
         "reels": [], "start": time.strftime("%Y-%m-%d"), "end": c.get("end"),
         "metrics": {}, "note": note, "mod_level": mod_level})
    c["modification_level"] = mod_level
    c["stage"] = "test"
    c["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    return S.upsert_campaign(c)


if __name__ == "__main__":
    print("profiles:", [p["id"] for p in profiles()])
    for p in profiles():
        pf = profile_funnel(p["id"])
        print(p["id"], "steps:", [(s["label"], s["value"], s["pct"]) for s in pf["steps"]], "uni:", pf["universal"])
    print("campaigns:", len(S.get_campaigns()))
