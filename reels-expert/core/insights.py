"""
Instagram Insights scan — read OUR OWN model accounts' real performance via AdsPower.

Opens a logged-in AdsPower profile, drives Instagram with Playwright (over CDP), and reads:
  - Account insights (/accounts/insights): views, reach, interactions, engaged, follower vs
    non-follower splits, content-type mix, profile visits, total followers, most-active-times.
  - Per-reel insights ("View insights" panel): views (+follower split), reach, interactions,
    likes, comments, saves, shares, accounts engaged.

Stores each scan to state/insights/<handle>/<ts>.json and feeds core/measure for any reel that
matches one of our logged posts (closing the /measure loop with REAL numbers, not manual entry).

IMPORTANT: read-only. This reads analytics from accounts the operator is already logged into;
it never posts, follows, likes, or changes anything.

NOTE on demographics: IG *web* does not expose age/gender/country. The follower/non-follower
split + most-active-times ARE captured. For the country %US breakdown (the ultimate us_fit
validation) use the mobile app or link a FB page and use the Graph API (audience_country) — see
`us_reach_note` in the result.
"""
from __future__ import annotations
import json, re, time, random
from datetime import datetime, timezone
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "clients"))
import config_loader as C
import adspower as A

ROOT = Path(__file__).resolve().parent.parent


# ---------------- human-like pacing (so IG sees a person, not an aggressive bot) ----------------
def _rng(key, default):
    lo, hi = C.get(f"insights.human.{key}", default)
    return random.uniform(lo, hi)


def _pause(page, key="action_jitter_s", default=(0.6, 1.8)):
    """Randomized wait — never the same fixed cadence twice."""
    page.wait_for_timeout(int(_rng(key, default) * 1000))


def _human_scroll(page):
    """Scroll in a few small, variable increments with pauses — not one big jump."""
    steps = int(_rng("scroll_steps", (3, 6)))
    for _ in range(steps):
        page.mouse.wheel(0, random.randint(280, 620))
        page.wait_for_timeout(random.randint(500, 1400))


def _warmup(page):
    """Land on the home feed and browse briefly before touching analytics — looks natural."""
    if not C.get("insights.human.warmup", True):
        return
    try:
        page.goto("https://www.instagram.com/", wait_until="domcontentloaded", timeout=45000)
        _pause(page, "read_pause_s", (2.5, 5.5))
        _human_scroll(page)
    except Exception:
        pass


def _age_days(iso: str):
    dt = None
    try:
        dt = datetime.fromisoformat((iso or "").replace("Z", "+00:00"))
    except Exception:
        return None
    now = datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (now - dt).total_seconds() / 86400.0


def _num(s: str):
    """Parse '531,410' / '2.1K' / '96.6%' -> number (percent kept as float)."""
    s = (s or "").strip()
    if s.endswith("%"):
        try: return float(s[:-1])
        except: return None
    m = re.match(r"^([\d,.]+)\s*([KkMm]?)$", s)
    if not m:
        return None
    v = float(m.group(1).replace(",", ""))
    return int(v * {"k": 1e3, "m": 1e6}.get(m.group(2).lower(), 1))


def _grab(text: str, label: str):
    """First number appearing right after `label` in the text."""
    idx = text.find(label)
    if idx < 0:
        return None
    tail = text[idx + len(label): idx + len(label) + 60]
    m = re.search(r"([\d,.]+\s*[KkMm]?|\d+(?:\.\d+)?%)", tail)
    return _num(m.group(1)) if m else None


def _grab_before(text: str, label: str):
    """Number appearing right BEFORE `label` (IG renders the big stat above its caption)."""
    idx = text.find(label)
    if idx < 0:
        return None
    head = text[max(0, idx - 40): idx]
    nums = re.findall(r"[\d,]+\s*[KkMm]?", head)
    return _num(nums[-1]) if nums else None


# ---------------- Playwright session over AdsPower ----------------
def _open(user_id: str):
    info = A.start(user_id)
    pw = A.pw_start()
    browser = pw.chromium.connect_over_cdp(info["cdp"])
    ctx = browser.contexts[0] if browser.contexts else browser.new_context()
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    return pw, browser, page


# ---------------- parsers ----------------
def _pct_pairs(lines: list, start_label: str, stop_labels: list, max_items: int = 6) -> list:
    """From the insights text, collect (name, pct) rows under `start_label` (e.g. 'Countries', 'Age range',
    'Gender') until a stop label. Handles 'United States 42.3%' / '25-34 40%' / 'Men 78%'."""
    out, ll = [], [l.strip() for l in lines]
    try:
        i = next(k for k, l in enumerate(ll) if l.lower() == start_label.lower())
    except StopIteration:
        return out
    for s in ll[i + 1:i + 45]:
        if not s:
            continue
        if any(s.lower().startswith(x.lower()) for x in stop_labels):
            break
        m = re.match(r"^(.+?)\s+([\d.]+)\s*%$", s)
        if m:
            out.append({"name": m.group(1).strip(), "pct": float(m.group(2))})
            if len(out) >= max_items:
                break
    return out


def _audience(lines: list) -> dict:
    """Audience demographics from an IG insights page: top countries, age range, gender."""
    aud = {
        "countries": _pct_pairs(lines, "Countries", ["Cities", "Age range", "Gender", "Top locations"], 5),
        "age": _pct_pairs(lines, "Age range", ["Gender", "Cities", "Countries", "Top locations", "Most active"], 7),
        "gender": _pct_pairs(lines, "Gender", ["Top locations", "Age range", "Countries", "Cities", "Most active"], 3),
    }
    aud["top_country"] = aud["countries"][0]["name"] if aud["countries"] else None
    aud["top_age"] = (max(aud["age"], key=lambda a: a["pct"])["name"] if aud["age"] else None)
    return aud


def parse_account(page, timeframe_days: int = 7) -> dict:
    page.goto(f"https://www.instagram.com/accounts/insights/?timeframe={timeframe_days}",
              wait_until="domcontentloaded", timeout=45000)
    _pause(page, "read_pause_s", (2.5, 5.5))
    for _ in range(4):
        page.mouse.wheel(0, 1000); page.wait_for_timeout(900)
    t = page.inner_text("body")
    lines = [l.strip() for l in t.splitlines()]
    # most-active-times: an hour label line (e.g. "6p") followed by its count on a nearby line
    hours = {}
    for i, l in enumerate(lines):
        if re.fullmatch(r"\d{1,2}[ap]", l):
            for j in range(i + 1, min(i + 3, len(lines))):
                n = _num(lines[j])
                if isinstance(n, (int, float)):
                    hours[l] = n
                    break
    peak_hour = max(hours, key=hours.get) if hours else None
    return {
        "views": _grab(t, "Views"),
        "accounts_reached": _grab(t, "Accounts reached"),
        "interactions": _grab(t, "Interactions"),
        "accounts_engaged": _grab(t, "Accounts engaged"),
        "profile_visits": _grab(t, "Profile visits"),
        "total_followers": _grab_before(t, "Total followers"),   # big number sits ABOVE the label
        "views_from_followers_pct": _grab(t, "Followers"),
        "most_active_hours": hours, "peak_hour": peak_hour,
        "audience": _audience(lines),                            # top countries + age range + gender
        "timeframe_days": timeframe_days,
    }


def parse_content(page, url: str) -> dict:
    """Read the 'View insights' panel for one piece of content — works for reels AND feed posts
    (carousels/photos): views, reach, interactions, likes, comments, saves, shares, follower split."""
    page.goto(url if url.startswith("http") else "https://www.instagram.com" + url,
              wait_until="domcontentloaded", timeout=45000)
    _pause(page, "read_pause_s", (2.5, 5.5))          # look at the post like a person would
    posted_at = None
    te = page.query_selector("time[datetime]")
    if te:
        posted_at = te.get_attribute("datetime")
    vi = page.query_selector('text=/view insights/i') or page.query_selector('a:has-text("insights")')
    if vi:
        try:
            vi.click(timeout=5000); _pause(page, "read_pause_s", (2.5, 5.5))
        except Exception:
            pass
    t = page.inner_text("body")
    vi_block = t[t.find("Views"): t.find("Views") + 260] if "Views" in t else ""
    fol = re.search(r"Followers\s*([\d.]+)%", vi_block)
    # capture the reel's cover thumbnail (best-effort) so the campaign reel-picker can PREVIEW which reel is which
    poster = None
    try:
        for im in page.query_selector_all("img"):
            src = im.get_attribute("src") or ""
            if src.startswith("http") and ("cdninstagram" in src or "fbcdn" in src):
                bb = im.bounding_box()
                if bb and bb.get("width", 0) >= 120 and bb.get("height", 0) >= 120:
                    poster = src
                    break
    except Exception:
        pass
    raud = _audience(t.splitlines())            # this reel's viewer demographics (best-effort)
    return {
        "url": url,
        "poster": poster,
        "top_country": raud.get("top_country"), "top_age": raud.get("top_age"), "audience": raud,
        "type": "reel" if "/reel/" in url else "post",
        "posted_at": posted_at, "age_days": round(_age_days(posted_at), 1) if _age_days(posted_at) is not None else None,
        "views": _grab(t, "Views"),
        "accounts_reached": _grab(t, "Accounts reached"),
        "interactions": _grab(t, "Interactions"),
        "likes": _grab(t, "Likes"),
        "comments": _grab(t, "Comments"),
        "saves": _grab(t, "Saves"),
        "shares": _grab(t, "Shares"),
        "accounts_engaged": _grab(t, "Accounts engaged"),
        "profile_visits": _grab(t, "Profile visits"),   # per-reel profile visits -> campaign attribution
        "views_from_followers_pct": float(fol.group(1)) if fol else None,
    }


def recent_content(page, handle: str, limit: int) -> list[str]:
    """Recent content permalinks from the profile GRID — both posts (/p/) and reels (/reel/), newest first."""
    page.goto(f"https://www.instagram.com/{handle}/", wait_until="domcontentloaded", timeout=45000)
    _pause(page, "read_pause_s", (2.5, 5.5))
    seen = []
    for _ in range(5):
        for a in page.query_selector_all('a[href*="/p/"], a[href*="/reel/"]'):
            h = a.get_attribute("href")
            if h and ("/p/" in h or "/reel/" in h) and h not in seen:
                seen.append(h)
        if len(seen) >= limit:
            break
        _human_scroll(page)
    return seen[:limit]


# ---------------- orchestrator ----------------
def scan(handle: str, profile: str | None = None, window_days: int | None = None,
         when_iso: str = "", keep_open: bool = True, store_key: str | None = None) -> dict:
    """Scan one own-account: account overview + THIS WEEK's content (posts + reels) insights.
    window_days defaults to config insights.window_days (7). Humanized pacing — browses like a
    person, not an aggressive bot. Stores + feeds measure."""
    handle = handle.lstrip("@")
    window_days = window_days if window_days is not None else C.get("insights.window_days", 7)
    cap = C.get("insights.max_content_cap", 25)
    user_id = A.resolve(profile or handle)
    if not user_id:
        raise RuntimeError(f"No AdsPower profile for '{profile or handle}'. Map it in config adspower.profiles "
                           f"or pass profile=<user_id>. (/insights --list shows ids.)")
    pw, browser, page = _open(user_id)
    reels, skipped_old = [], 0
    try:
        _warmup(page)                                  # natural browse before analytics
        account = parse_account(page, timeframe_days=window_days)
        _pause(page, "between_content_s", (4, 9))
        links = recent_content(page, handle, cap)
        old_streak, in_window, newest_age = 0, 0, None
        for i, url in enumerate(links):
            try:
                r = parse_content(page, url)
                age = r.get("age_days")
                if age is not None and (newest_age is None or age < newest_age):
                    newest_age = age
                # THIS WEEK only. Grid is newest-first BUT up to 3 posts can be pinned (often old),
                # so tolerate old ones until we've seen this week's block; stop once clearly past it.
                if age is not None and age > window_days:
                    skipped_old += 1
                    old_streak += 1
                    if in_window > 0 and old_streak >= 3:   # passed this week's chronological block
                        break
                    if in_window == 0 and old_streak > 6:    # nothing recent even past the pinned zone
                        break
                    continue
                old_streak = 0
                in_window += 1
                if r.get("accounts_reached") and r.get("interactions") is not None:
                    r["engagement_rate"] = round(100 * r["interactions"] / r["accounts_reached"], 1)
                if r.get("views_from_followers_pct") is not None:
                    r["discovery_pct"] = round(100 - r["views_from_followers_pct"], 1)  # % from non-followers
                reels.append(r)
            except Exception as e:
                reels.append({"url": url, "error": str(e)[:120]})
            # human pacing between items + an occasional longer break
            _pause(page, "between_content_s", (4, 9))
            if (i + 1) % C.get("insights.human.long_pause_every", 6) == 0:
                page.wait_for_timeout(int(_rng("long_pause_s", (12, 25)) * 1000))
    finally:
        try:
            browser.close(); pw.stop()
        except Exception:
            pass
        if not keep_open:
            try: A.stop(user_id)
            except Exception: pass

    result = {"handle": f"@{handle}", "profile": user_id, "when": when_iso or time.strftime("%Y-%m-%dT%H:%M:%S"),
              "window_days": window_days, "skipped_older": skipped_old, "newest_content_age_days": newest_age,
              "account": account, "reels": reels,
              "us_reach_note": "IG web has no age/gender/country breakdown; follower/non-follower split captured. "
                               "For %US use the mobile app or Graph API (audience_country)."}
    # A second AdsPower profile can legitimately use the same handle (for example IG 1 vs IG 2).
    # Keep those scans separate when the caller supplies the funnel profile id.
    _store(store_key or handle, result)
    fed = _feed_measure(reels)
    result["measure_updated"] = fed
    return result


def _store(handle: str, result: dict):
    d = ROOT / C.get("insights.store_dir", "state/insights") / handle
    d.mkdir(parents=True, exist_ok=True)
    ts = result["when"].replace(":", "").replace("-", "")
    (d / f"{ts}.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")


def _feed_measure(reels: list[dict]) -> int:
    """For any scanned reel that matches one of OUR logged posts, push real numbers into measure."""
    try:
        import measure
    except Exception:
        return 0
    fed = 0
    for r in reels:
        if r.get("url") and r.get("views") is not None:
            try:
                if measure.attach_performance(r["url"], plays=r.get("views") or 0,
                                              likes=r.get("likes") or 0, comments=r.get("comments") or 0):
                    fed += 1
            except Exception:
                pass
    return fed


def format_report(res: dict) -> str:
    a = res["account"]
    L = [f"**Insights — {res['handle']}** ({a.get('timeframe_days',30)}d)", ""]
    L.append(f"- Views **{a.get('views'):,}** · reached {a.get('accounts_reached'):,} · "
             f"interactions {a.get('interactions'):,} · engaged {a.get('accounts_engaged'):,}"
             if a.get("views") else "- account overview unavailable")
    L.append(f"- Total followers **{a.get('total_followers')}** · profile visits {a.get('profile_visits')}")
    if a.get("views_from_followers_pct") is not None:
        L.append(f"- Views from non-followers: **{round(100-a['views_from_followers_pct'],1)}%** (discovery)")
    if a.get("peak_hour"):
        L.append(f"- Most active hour: **{a['peak_hour']}** — post around then")
    ok = [r for r in res["reels"] if not r.get("error")]
    n_reel = sum(1 for r in ok if r.get("type") == "reel")
    n_post = sum(1 for r in ok if r.get("type") == "post")
    if not ok and res.get("newest_content_age_days") is not None:
        L.append(f"\n_No posts in the last {res.get('window_days',7)}d — newest is "
                 f"{res['newest_content_age_days']:.1f} days old. (This week's views are from older content.)_")
    L.append(f"\n**This week ({res.get('window_days',7)}d) — {len(ok)} items: {n_reel} reels, {n_post} posts:**")
    L.append("| type | age(d) | views | reach | eng% | disc% | likes | saves | shares |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for r in sorted(ok, key=lambda x: x.get("views") or 0, reverse=True)[:15]:
        L.append(f"| {r.get('type','?')} | {r.get('age_days','?')} | {r.get('views')} | {r.get('accounts_reached')} | "
                 f"{r.get('engagement_rate','?')} | {r.get('discovery_pct','?')} | "
                 f"{r.get('likes')} | {r.get('saves')} | {r.get('shares')} |")
    if res.get("measure_updated"):
        L.append(f"\n_Fed {res['measure_updated']} matched post(s) into /measure._")
    L.append(f"\n_{res['us_reach_note']}_")
    return "\n".join(L)


# ---------------- our-accounts aggregation + dashboard (maps to the same concept as /market) ----------------
def latest_scan(handle: str, store_key: str | None = None) -> dict | None:
    d = ROOT / C.get("insights.store_dir", "state/insights") / (store_key or handle).lstrip("@")
    if not d.exists():
        return None
    files = sorted(d.glob("*.json"))
    if not files:
        return None
    try:
        return json.loads(files[-1].read_text(encoding="utf-8"))
    except Exception:
        return None


def all_accounts() -> list[str]:
    d = ROOT / C.get("insights.store_dir", "state/insights")
    return [p.name for p in d.iterdir() if p.is_dir()] if d.exists() else []


def aggregate_accounts() -> dict:
    """Latest weekly insights per OWN account, tagged with its niche label — the mirror of the
    competitor Market Intelligence board, for accounts WE run."""
    try:
        import state as S
    except Exception:
        S = None
    cfg_acct = C.get("insights.accounts", {}) or {}
    out = []
    for h in all_accounts():
        res = latest_scan(h)
        if not res:
            continue
        a = res.get("account", {})
        ok = [r for r in res.get("reels", []) if not r.get("error")]
        # niche label: prefer a stored label, else config tag
        niche = None
        if S:
            nl = S.get_account_niche(f"@{h}") or S.get_account_niche(h)
            niche = (nl or {}).get("label") if nl else None
        niche = niche or (cfg_acct.get(h, {}) or {}).get("niche")
        eng = [r.get("engagement_rate") for r in ok if isinstance(r.get("engagement_rate"), (int, float))]
        disc = [r.get("discovery_pct") for r in ok if isinstance(r.get("discovery_pct"), (int, float))]
        out.append({
            "handle": f"@{h}", "niche": niche, "when": res.get("when"), "window_days": res.get("window_days", 7),
            "followers": a.get("total_followers"), "views": a.get("views"),
            "reached": a.get("accounts_reached"), "interactions": a.get("interactions"),
            "engaged": a.get("accounts_engaged"), "profile_visits": a.get("profile_visits"),
            "peak_hour": a.get("peak_hour"),
            "avg_engagement": round(sum(eng) / len(eng), 1) if eng else None,
            "avg_discovery": round(sum(disc) / len(disc), 1) if disc else None,
            "n_reels": sum(1 for r in ok if r.get("type") == "reel"),
            "n_posts": sum(1 for r in ok if r.get("type") == "post"),
            "top": sorted(ok, key=lambda x: x.get("views") or 0, reverse=True)[:6],
        })
    out.sort(key=lambda r: (r.get("views") or 0), reverse=True)
    return {"accounts": out, "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "totals": {"accounts": len(out),
                       "followers": sum((r.get("followers") or 0) for r in out),
                       "views": sum((r.get("views") or 0) for r in out)}}


def render_insights_html(agg: dict) -> str:
    def esc(s):
        return (str(s) if s is not None else "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    t = agg["totals"]
    tiles = "".join(f'<div class="tile"><div class="tv">{esc(v)}</div><div class="tl">{esc(k)}</div></div>'
                    for k, v in [("Our accounts", t["accounts"]),
                                 ("Total followers", f"{t['followers']:,}"),
                                 ("Weekly views", f"{t['views']:,}")])
    cards = ""
    for a in agg["accounts"]:
        nichip = f'<span class="chip muted">{esc(a["niche"])}</span>' if a.get("niche") else '<span class="sub">no niche label</span>'
        stat = "".join(f'<div class="s"><b>{esc(v)}</b><span>{k}</span></div>' for k, v in [
            ("followers", a.get("followers")), ("views", a.get("views")), ("reached", a.get("reached")),
            ("interactions", a.get("interactions")), ("engaged", a.get("engaged")),
            ("profile visits", a.get("profile_visits")),
            ("avg eng%", a.get("avg_engagement")), ("avg discovery%", a.get("avg_discovery")),
            ("peak hour", a.get("peak_hour"))])
        rows = ""
        for r in a["top"]:
            rows += (f"<tr><td>{esc(r.get('type'))}</td><td>{esc(r.get('age_days'))}</td>"
                     f"<td>{esc(r.get('views'))}</td><td>{esc(r.get('accounts_reached'))}</td>"
                     f"<td>{esc(r.get('engagement_rate'))}</td><td>{esc(r.get('discovery_pct'))}</td>"
                     f"<td>{esc(r.get('likes'))}</td><td>{esc(r.get('saves'))}</td></tr>")
        cards += f"""<div class="card"><div class="nhead"><h2>{esc(a['handle'])}</h2>
          <div class="nchips">{nichip} <span class="sub">this week: {a['n_reels']} reels · {a['n_posts']} posts</span></div></div>
          <div class="stats">{stat}</div>
          <table><thead><tr><th>type</th><th>age(d)</th><th>views</th><th>reach</th><th>eng%</th><th>disc%</th><th>likes</th><th>saves</th></tr></thead>
          <tbody>{rows or '<tr><td colspan=8 class=sub>no items this week</td></tr>'}</tbody></table></div>"""
    empty = not agg["accounts"]
    body = ('<div class="empty">No account insights yet. Run <code>/insights</code> on a logged-in '
            'AdsPower profile.</div>') if empty else f'<div class="tiles">{tiles}</div>{cards}'
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Reels — Our Accounts (Insights)</title>
<style>
:root{{--bg:#141413;--card:#1e1e1c;--line:#2e2e2b;--txt:#eceae3;--mut:#9a978d;--acc:#7c5cff}}
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:var(--bg);color:var(--txt);font:14px/1.5 -apple-system,Segoe UI,Roboto,sans-serif;padding:28px;max-width:1050px;margin:0 auto}}
h1{{font-size:26px;font-weight:800}}h1 span{{color:var(--acc)}}
.meta{{color:var(--mut);margin:4px 0 22px;font-size:12px}}
.tiles{{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin-bottom:16px}}
.tile{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px}}
.tv{{font-size:24px;font-weight:800;color:var(--acc)}}.tl{{color:var(--mut);font-size:12px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px;margin-bottom:16px}}
.nhead{{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px}}
.card h2{{font-size:16px}}.nchips{{display:flex;gap:8px;align-items:center}}
.chip.muted{{background:#2c2c29;color:#b7b4aa;padding:2px 8px;border-radius:20px;font-size:11px;font-weight:700}}
.sub{{color:var(--mut);font-size:11px}}
.stats{{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:12px 0}}
.s{{background:#141413;border:1px solid var(--line);border-radius:10px;padding:10px}}
.s b{{display:block;font-size:18px;color:var(--acc)}}.s span{{color:var(--mut);font-size:11px}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
th{{text-align:left;color:var(--mut);font-weight:600;font-size:11px;text-transform:uppercase;padding:6px 8px;border-bottom:1px solid var(--line)}}
td{{padding:7px 8px;border-bottom:1px solid var(--line)}}
.empty{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:40px;text-align:center;color:var(--mut)}}
code{{background:#2c2c29;padding:1px 6px;border-radius:5px;color:var(--acc)}}
@media(max-width:720px){{.tiles,.stats{{grid-template-columns:1fr 1fr}}}}
</style></head><body>
<h1>Reels — <span>Our Accounts</span></h1>
<div class="meta">This-week performance for accounts we run · mirror of the competitor Market Intelligence board · reels-expert</div>
{body}
</body></html>"""


def build_insights_dashboard(out_path: str | None = None) -> str:
    agg = aggregate_accounts()
    out = Path(out_path) if out_path else (ROOT / "reports" / "insights_dashboard.html")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_insights_html(agg), encoding="utf-8")
    return str(out)


if __name__ == "__main__":
    print("insights module OK — profiles:", [p['name'] for p in A.list_profiles()][:5])
