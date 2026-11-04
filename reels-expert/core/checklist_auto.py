"""v234 auto-ticking launch checklists (task_v234; Vincent on the dashboard, Oct 29 2026 ICT, about the "Where each live test goes"
rows stuck at "Step 1 of 7": "i see the bot arent using this or we need to wire them so they check off automatically").

READ-ONLY. For each fresh account's 12-item launch checklist (core/fresh_accounts.py CHECKS, pinned, untouched) this module
checks the items it can VERIFY from hole.fm data and returns a virtual tick with its source and data age. Nothing is written:
a tick exists only while its data does (it un-ticks when the data disappears). Saved manual confirmations stay as they are.
Items only a person can confirm (email, Authenticator 2FA, how the profile looks) are HUMAN-ONLY: they go to Elle as ONE card
per account (COO inbox); her one tap goes through the existing /api/account-setup update path (attributed to her, ICT time).
Items that need a bot (Position/Brand Core reuse) stay manual with the bot named. Nothing here changes rules, caps, mappings,
logins or account settings, and the pinned Qualification gate is unchanged (it still reads the saved confirmations).
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc
HEX24 = re.compile(r"^[0-9a-f]{24}$")
STATUS_MAX_H = 48          # an account status read older than this does not count as "clean now"

# key -> who confirms it when data cannot: "elle" (human-only, physical) or the bot that owns it
HUMAN_ONLY = {"email_verified": "Email verified (open the inbox once)",
              "authenticator_2fa": "Authenticator 2FA is on (status only, no codes)",
              "brand_profile": "Profile photo, name and bio match the approved brand"}
BOT_ITEM = {"existing_inputs": "Strategist", "tracked_destination": "Growth"}


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default


def _ts(v):
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except Exception:  # noqa: BLE001
        return None


def _age(v, now) -> dict:
    d = _ts(v)
    if not d:
        return {"as_of": None, "as_of_ict": None, "age_h": None}
    return {"as_of": d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "as_of_ict": d.astimezone(ICT).strftime("%b %-d %H:%M ICT"),
            "age_h": round((now - d).total_seconds() / 3600, 1)}


class Ctx:
    """The data the verifiers read, loaded once per build (files only, no model calls)."""
    def __init__(self, root: Path | None = None, now: datetime | None = None):
        st = (root or ROOT) / "state"
        self.now = now or datetime.now(UTC)
        self.feeds = {}
        for f in (st / "my_reels").glob("*.json"):
            self.feeds[f.stem] = _load(f, {})
        self.dash = _load(st / "dash_cache.json", {})
        self.accounts_status = {a.get("profile_id"): a for a in self.dash.get("accounts") or [] if isinstance(a, dict)}
        self.pixel = _load(st / "pixel_reader_ingest.json", {})
        self.pixel_users = {u.get("profile_id"): u for u in self.pixel.get("users") or [] if isinstance(u, dict)}
        self.warmup = _load(st / "warmup.json", {})
        self.test_design = _load(st / "test_design.json", {})
        self.auto_tests = _load(st / "auto_tests.json", {})
        self.posts = (_load(st / "reel_posts.json", {}) or {}).get("posts") or []
        self.stacked = (_load(st / "stacked_links.json", {}) or {}).get("requests") or []
        self.stories_hold = _load(st / "stories_hold.json", {})


def _tick(state: str, source: str = "", at=None, now=None, note: str = "", by: str = "") -> dict:
    return {"state": state, "source": source, "note": note, "by": by, **_age(at, now or datetime.now(UTC))}


def verify(profile: dict, key: str, ctx: Ctx) -> dict:
    """One checklist item -> {state: auto|missing|human|bot, source, as_of_ict, age_h, note}. 'auto' = verified from data now."""
    pid, now = profile.get("id"), ctx.now
    feed = ctx.feeds.get(pid) or {}
    zid = str(profile.get("zernio_account_id") or "")
    if key == "identity_verified":
        h = str(profile.get("ig_handle") or "").lstrip("@").lower()
        acct = feed.get("account")
        fh = str(feed.get("handle") or (acct.get("username") if isinstance(acct, dict) else "") or "").lstrip("@").lower()
        if HEX24.match(zid) and feed.get("updated_at") and str(feed.get("account_id") or zid) == zid and (not h or not fh or h == fh):
            return _tick("auto", "Zernio Reels feed (account id + handle)", feed.get("updated_at"), now)
        return _tick("missing", "Zernio Reels feed", note="no Zernio feed for this account yet" if not feed.get("updated_at") else "handle or id differs")
    if key == "insights_ready":
        if feed.get("insights_updated_at"):
            return _tick("auto", "Zernio Insights", feed.get("insights_updated_at"), now)
        return _tick("missing", "Zernio Insights", note="no Insights read yet")
    if key == "tracking_ready":
        if feed.get("updated_at") and feed.get("insights_updated_at"):
            return _tick("auto", "Zernio posts + Insights", min(str(feed.get("updated_at")), str(feed.get("insights_updated_at"))), now)
        return _tick("missing", "Zernio posts + Insights", note="needs the Zernio feed and Insights")
    if key == "account_status":
        a = ctx.accounts_status.get(pid) or {}
        if a.get("value") == "ok" and not a.get("flags") and a.get("hours_ago") is not None and a["hours_ago"] <= STATUS_MAX_H:
            return _tick("auto", f"Account status read ({a.get('source') or 'status check'})", a.get("at"), now)
        why = ("flags: " + ", ".join(map(str, a.get("flags")))) if a.get("flags") else "no status read in the last 48 h"
        return _tick("missing", "Account status read", note=why)
    if key == "qualification_matrix":
        q = ((ctx.test_design.get("stages") or {}).get("account_qualification") or {})
        if q.get("ecs") and q.get("rvs_per_ec"):
            return _tick("auto", f"Test design setting ({q['ecs']} ECs x {q['rvs_per_ec']} versions)", ctx.test_design.get("updated_at"), now)
        return _tick("missing", "Test design setting", note="no qualification matrix in the Test design setting")
    if key == "cluster_format":
        pc = (ctx.auto_tests.get("planned") or {}).get(pid) or {}
        if pc.get("cluster_id") and pc.get("cluster_label"):
            return _tick("auto", f"Planned Qualification card ({pc['cluster_id']}, {pc.get('cluster_by') or 'auto pick'})", pc.get("since"), now)
        return _tick("missing", "Planned Qualification card", note="no cluster on the planned card")
    if key == "schedule_read_ages":
        q = ((ctx.test_design.get("stages") or {}).get("account_qualification") or {})
        if feed.get("updated_at") and q:
            return _tick("auto", "Posting days from the Zernio feed + 48 h read rule", feed.get("updated_at"), now)
        return _tick("missing", "Posting schedule", note="no posting schedule until the account has a Zernio feed")
    if key in HUMAN_ONLY:
        return _tick("human", "only a person can confirm", note=HUMAN_ONLY[key], by="Elle")
    if key in BOT_ITEM:
        return _tick("bot", f"{BOT_ITEM[key]} confirms it", by=BOT_ITEM[key])
    return _tick("missing", "")


def extras(profile: dict, ctx: Ctx) -> list:
    """Extra auto facts shown under the checklist (not gate items): US reach, proxy exit, warm-up days, first Reels, Stories/links."""
    pid, now = profile.get("id"), ctx.now
    feed = ctx.feeds.get(pid) or {}
    out = []
    us = [r for r in feed.get("reels") or [] if isinstance(r, dict) and any(k in r for k in ("us_pct", "us_share", "audience_us_pct"))]
    out.append({"id": "us_reach", "label": "US reach recorded", **(_tick("auto", "Zernio Insights (US share)", feed.get("insights_updated_at"), now)
                if us else _tick("missing", "Zernio Insights", note="no US share yet"))})
    u = ctx.pixel_users.get(pid) or {}
    sess = ((ctx.warmup.get("accounts") or {}).get(pid) or {}).get("sessions") or []
    live = [s for s in sess if not s.get("dry_run") and s.get("started_at")]
    prox = next((s.get("proxy") for s in reversed(live) if s.get("proxy")), None)
    if u.get("exit_country"):
        out.append({"id": "proxy_us", "label": "US exit (VPN/proxy)", **_tick("auto" if u["exit_country"] == "US" else "missing",
                    f"Pixel reader ({u.get('vpn') or 'vpn ?'}, exit {u['exit_country']})", u.get("last_read"), now)})
    elif prox:
        summ = prox.get("summary") if isinstance(prox, dict) else str(prox)
        out.append({"id": "proxy_us", "label": "US exit (VPN/proxy)", **_tick("auto" if re.search(r"vpn active|US", str(summ)) else "missing",
                    f"Warm-up session log: {str(summ)[:80]}", live[-1].get("started_at"), now)})
    else:
        out.append({"id": "proxy_us", "label": "US exit (VPN/proxy)", **_tick("missing", "Pixel reader / warm-up log", note="no exit recorded yet")})
    days = sorted({str(s.get("day")) for s in live if s.get("day") is not None})
    out.append({"id": "warmup_days", "label": "Warm-up days recorded", **(_tick("auto", f"Warm-up log: day {', '.join(days)} ({len(live)} sessions)",
                live[-1].get("started_at"), now) if live else _tick("missing", "Warm-up log", note="no live warm-up session yet"))})
    n = len([r for r in feed.get("reels") or [] if isinstance(r, dict) and r.get("published_at")])
    n = n or len([p for p in ctx.posts if p.get("profile_id") == pid and p.get("status") == "published"])
    out.append({"id": "first_reels", "label": "First Reels posted", "count": n,
                **(_tick("auto", f"{n} Reels posted (Zernio)", feed.get("updated_at"), now) if n else _tick("missing", "Zernio", note="0 posted"))})
    links = [r for r in ctx.stacked if r.get("account_id") == pid and r.get("url")]
    if links:
        out.append({"id": "links", "label": "Stories / links configured", **_tick("auto", "Stacked link created", links[-1].get("updated") or links[-1].get("at"), now)})
    return out


def account(profile: dict, view: dict, ctx: Ctx) -> dict:
    """Effective checklist for one account: saved confirmations + auto ticks + human-only / bot items, step progress."""
    rows, auto, human, bot, missing = [], [], [], [], []
    for c in view.get("checks") or []:
        req = c.get("required_for_qualification", True)
        if c.get("confirmed"):
            row = {**c, "tick": "manual", "source": c.get("evidence") or "confirmed", **_age(c.get("checked_at"), ctx.now)}
        else:
            v = verify(profile, c["id"], ctx)
            row = {**c, "tick": v["state"], **{k: v[k] for k in ("source", "note", "by", "as_of", "as_of_ict", "age_h")}}
        row["required"] = req
        rows.append(row)
        if not req:
            continue
        if row["tick"] == "auto":
            auto.append(row["id"])
        elif row["tick"] == "human":
            human.append(row["id"])
        elif row["tick"] == "bot":
            bot.append(row["id"])
        elif row["tick"] != "manual":
            missing.append(row["id"])
    req_rows = [r for r in rows if r["required"]]
    done = [r for r in req_rows if r["tick"] in ("manual", "auto")]
    cd = view.get("cooldown") or {}
    left_labels = [r["label"] for r in req_rows if r["tick"] not in ("manual", "auto")]
    if view.get("enrolled") and not cd.get("ready"):
        left_labels.append("Confirm an actual cooldown start and wait for the chosen 24–48 hours")
    nxt = next((r for r in req_rows if r["tick"] in ("human", "missing", "bot")), None)
    who = (None if not nxt else "Elle" if nxt["tick"] == "human" else nxt.get("by") or ("Elle" if nxt["id"] in HUMAN_ONLY else "Zernio feed / bots"))
    return {"profile_id": profile.get("id"), "handle": "@" + str(profile.get("ig_handle") or "").lstrip("@") if profile.get("ig_handle") else profile.get("label"),
            "label": profile.get("label"), "rows": rows, "extras": extras(profile, ctx),
            "done": len(done), "total": len(req_rows), "auto": auto, "human": human, "bot": bot, "missing": missing,
            "missing_labels": left_labels, "complete": not left_labels, "cooldown": cd, "next_item": nxt and nxt["label"], "next_owner": who,
            "elle_card": ({"title": f"{_short(profile)}: {len(human)} thing{'s' if len(human) != 1 else ''} only you can confirm",
                           "items": [{"id": k, "label": HUMAN_ONLY[k]} for k in human]} if human else None)}


def _short(p: dict) -> str:
    m = re.search(r"\((IG ?\d+)\)", str(p.get("label") or ""))
    return m.group(1).replace(" ", "") if m else ("@" + str(p.get("ig_handle")) if p.get("ig_handle") else str(p.get("label") or p.get("id")))


def all_accounts(root: Path | None = None) -> dict:
    """Every enrolled fresh account that is not archived: effective checklists (read-only)."""
    import fresh_accounts as FA   # pinned; read through its public view() only
    st = (root or ROOT) / "state"
    reg = _load(st / "accounts.json", {})
    ctx = Ctx(root)
    out = []
    for p in reg.get("profiles") or []:
        if not isinstance(p, dict) or not p.get("fresh_setup") or p.get("archived") or p.get("discarded"):
            continue
        try:
            v = FA.view(p["id"])
        except Exception as exc:  # noqa: BLE001
            out.append({"profile_id": p.get("id"), "error": str(exc)[:160]})
            continue
        if not v.get("enrolled"):
            continue
        out.append(account(p, v, ctx))
    return {"accounts": out, "built_at": ctx.now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "built_ict": ctx.now.astimezone(ICT).strftime("%H:%M ICT")}


_memo: dict = {}


def cached_all(ttl: float = 10.0) -> dict:
    import time
    hit = _memo.get("all")
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    v = all_accounts()
    _memo["all"] = (time.time(), v)
    return v


def effective_missing(pid: str, missing: list) -> dict:
    """For the planned Qualification cards (next_test): what is still missing now = the live checklist minus saved confirmations
    and minus the items verified from data (display + step label only; the pinned gate still reads the saved confirmations)."""
    try:
        a = next((x for x in cached_all()["accounts"] if x.get("profile_id") == pid), None)
    except Exception:  # noqa: BLE001
        a = None
    if not a or a.get("error"):
        return {"missing": list(missing), "auto": [], "human": []}
    auto_labels = {r["label"] for r in a["rows"] if r["tick"] == "auto"}
    return {"missing": list(a["missing_labels"]), "auto": sorted(auto_labels),
            "human": [r["label"] for r in a["rows"] if r["tick"] == "human"], "done": a["done"], "total": a["total"],
            "next_owner": a["next_owner"]}
