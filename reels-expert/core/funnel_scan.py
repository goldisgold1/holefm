"""
Funnel scrapers — fill the below-the-fold funnel steps for a social profile.

Three data sources, one per stage-group:
  - Instagram insights (views, profile_visits)  -> already scraped by core/insights.py (AdsPower).
  - oopsie.bio/dashboard (link clicks, card clicks) -> scrape_oopsie(), the operator's link-in-bio.
  - Stacked creator analytics links (platform clicks, customers, revenue) -> scrape_stacked().

The legacy ``fanvue_*`` storage key and Fanvue scraper remain for old records.  A profile with an
explicit ``stacked_link_match`` always uses Stacked and never mixes the two sources.

oopsie's list view shows, per bio page, TWO numbers + a CTR: link-clicks, card-clicks, card/link%
(e.g. scarlettrose = 42, 24, 57.1%). Fanvue's list shows Name, Clicks, Follows, Subs, Subs Revenue.

Everything is best-effort + humanized (read-only). Whatever a source returns is merged into the funnel
store (state.set_funnel); a source that can't run is logged and skipped so the funnel still shows the
rest. Until oopsie/fanvue selectors are tuned on a live run, the operator can type numbers via
POST /api/funnel/manual (the dashboard's manual-entry path) and get the exact same result.

Selectors marked LIVE-TUNE need one real run together to confirm against the live DOM.
"""
from __future__ import annotations
import re, time
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "clients"))
import config_loader as C
import state as S
import funnels as F

try:
    import adspower as A
except Exception:
    A = None


def _noop(_m):
    pass


def _int(s):
    s = (s or "").replace(",", "").strip()
    m = re.match(r"^\$?([\d.]+)\s*([KkMm]?)$", s)
    if not m:
        return None
    v = float(m.group(1))
    return int(v * {"k": 1e3, "m": 1e6}.get(m.group(2).lower(), 1))


def _money(s):
    m = re.search(r"\$?\s*([\d,]+(?:\.\d+)?)", s or "")
    return float(m.group(1).replace(",", "")) if m else None


_SOURCE_STATUS = "__source_status__"


def _source_failure(status: str, reason: str) -> dict:
    """Return a scraper result that carries state without pretending metrics were captured."""
    return {_SOURCE_STATUS: str(status), "__reason__": str(reason)[:300]}


def _login_required(page) -> bool:
    """Conservatively detect an authentication wall on a source dashboard."""
    url = str(getattr(page, "url", "") or "").lower()
    if any(token in url for token in ("/login", "/signin", "/sign-in", "/auth/")):
        return True
    try:
        lines = {re.sub(r"\s+", " ", line).strip().lower()
                 for line in page.inner_text("body", timeout=8_000).splitlines()}
    except Exception:
        return False
    return bool(lines & {"log in", "login", "sign in", "signin"})


# ---------------- oopsie.bio (link + card clicks) ----------------
def _oopsie_page():
    """Open oopsie.bio/dashboard in the operator's Chrome. Returns (closer, page) or (None,None).
    Modes (in priority): debug_port (connect to a Chrome started with --remote-debugging-port — the way
    to reach the operator's LOGGED-IN Chrome while it stays open) · adspower_profile · chrome_user_data_dir
    (launch_persistent_context; needs Chrome closed, profile is otherwise locked)."""
    cfg = C.get("funnels.sources.oopsie", {}) or {}
    url = cfg.get("url", "https://oopsie.bio/dashboard")
        # 1) AdsPower (the reliable path — a dedicated profile logged into oopsie, driven over CDP like Fanvue)
    if cfg.get("adspower_profile") and A:
        uid = A.resolve(cfg["adspower_profile"])
        if uid:
            close, page = _adspower_page(uid)
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            return close, page
    # 2) a Chrome started with --remote-debugging-port (note: current Chrome disables this on the default profile)
    port = cfg.get("debug_port")
    if port:
        pw = A.pw_start()
        br = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        ctx = br.contexts[0] if br.contexts else br.new_context()
        page = ctx.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        return (lambda: (page.close(), pw.stop())), page
    # 3) launch_persistent_context on a user-data-dir (needs Chrome closed; the operator's REAL profile
    #    crashes the driver + cloning its login fails under app-bound encryption — use AdsPower instead)
    udd = cfg.get("chrome_user_data_dir")
    if udd:
        pw = A.pw_start()
        ctx = pw.chromium.launch_persistent_context(udd, channel="chrome", headless=False)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        return (lambda: (ctx.close(), pw.stop())), page
    return None, None


def parse_oopsie_lines(lines: list[str], pages: list[str]) -> dict:
    """Pure parser (unit-testable) for the oopsie dashboard text. Each page block is:
       <name> [DIRECT] oopsie.bio/ <slug> 'Copy link' <model:—> <source> <VIEWS int> <CLICKS int> <CTR%>.
    We map oopsie VIEWS -> link_clicks (bio-link taps) and oopsie CLICKS -> card_clicks (on-page taps).
    Slugs are matched EXACTLY on their own line (so 'scarlettrose' != 'scarlettrose-copy')."""
    lines = [l.strip() for l in lines if l.strip()]
    out = {}
    for slug in pages:
        idx = next((i for i, l in enumerate(lines) if l == slug), -1)
        if idx < 0:
            out[slug] = None
            continue
        ints = []
        for l in lines[idx + 1: idx + 12]:
            if re.fullmatch(r"[\d,]+", l):                 # a pure integer line (VIEWS then CLICKS)
                ints.append(_int(l))
            if len(ints) >= 2:
                break
        out[slug] = {"link_clicks": ints[0] if len(ints) >= 1 else None,
                     "card_clicks": ints[1] if len(ints) >= 2 else None}
    return out


def scrape_oopsie(pages: list[str], log=_noop) -> dict:
    """Read link-clicks (oopsie VIEWS) + card-clicks (oopsie CLICKS) per configured bio page.
    Returns {slug: {link_clicks, card_clicks}}."""
    if not pages:
        return {}
    try:
        close, page = _oopsie_page()
    except Exception as e:
        log(f"  oopsie: browser unavailable ({str(e)[:80]}) — skip (use manual entry / set debug_port)")
        return {}
    if not page:
        log("  oopsie: not configured — set funnels.sources.oopsie.debug_port (launch Chrome with "
            "--remote-debugging-port) or .chrome_user_data_dir / .adspower_profile — skip")
        return {}
    out = {}
    try:
        page.wait_for_timeout(3500)
        if _login_required(page):
            log("  oopsie: login required — metrics left unscored")
            return _source_failure("LOGIN_REQUIRED", "Oopsie session expired; log into the shared AdsPower profile.")
        for _ in range(4):
            page.mouse.wheel(0, 900); page.wait_for_timeout(700)
        lines = page.inner_text("body").splitlines()
        parsed = parse_oopsie_lines(lines, pages)
        for slug, v in parsed.items():
            if v is None:
                log(f"  oopsie: page '{slug}' not found on the dashboard — skip")
            else:
                out[slug] = v
                log(f"  oopsie/{slug}: link(views) {v['link_clicks']} · card(clicks) {v['card_clicks']}")
    except Exception as e:
        log(f"  oopsie: parse error ({str(e)[:80]})")
    finally:
        try:
            close()
        except Exception:
            pass
    return out


# ---------------- Fanvue tracking-links (fanvue clicks, subs, revenue) ----------------
def _adspower_page(uid: str, close_all: bool = True):
    """Robustly open an AdsPower profile and return (closer, page) with a FRESH wide page (reusing the
    profile's stale start-tab breaks Playwright over CDP; a wide viewport reveals all table columns).
    close_all=True (single-session scrapers): the closer blanks tab 0 and closes the rest so automation
    tabs never pile up. close_all=False (CONCURRENT jobs sharing one profile, e.g. a 3-slide carousel):
    the closer closes ONLY its own tab — it must never kill a sibling job's tab."""
    import time as _t
    info = A.start(uid)
    if not info.get("cdp"):
        raise RuntimeError(f"AdsPower profile {uid} started without a CDP endpoint (still booting / opened elsewhere)")
    _t.sleep(4)                                  # let the profile boot before connecting
    pw = A.pw_start()
    br = pw.chromium.connect_over_cdp(info["cdp"])
    ctx = br.contexts[0] if br.contexts else br.new_context()
    page = ctx.new_page()
    try:
        page.set_viewport_size({"width": 1800, "height": 1000})
    except Exception:
        pass

    def _closer():
        try:
            if close_all:
                for i, p in enumerate(list(ctx.pages)):
                    try:
                        p.close()
                    except Exception:
                        pass
            else:
                page.close()
        except Exception:
            pass
        try:
            br.close()
        except Exception:
            pass
        try:
            pw.stop()
        except Exception:
            pass
        if close_all:                    # actually CLOSE the AdsPower browser window when done scraping
            try:                          # (br.close() only disconnects CDP; the window stays open otherwise)
                A.stop(uid)
            except Exception:
                pass
    return _closer, page


# ---------------- Stacked creator analytics links ----------------
def _stacked_page(log=_noop):
    cfg = C.get("funnels.sources.stacked", {}) or {}
    prof = cfg.get("adspower_profile")
    if not prof:
        log("  stacked: shared AdsPower profile is not configured — skip")
        return None, None
    if not A:
        log("  stacked: adspower client unavailable — skip")
        return None, None
    uid = A.resolve(prof)
    if not uid:
        log(f"  stacked: AdsPower profile '{prof}' not found — skip")
        return None, None
    try:
        return _adspower_page(uid)
    except Exception as e:
        log(f"  stacked: can't open AdsPower profile ({str(e)[:80]}) — skip")
        return None, None


def parse_stacked_lines(lines: list[str], link_matches: list[str]) -> dict:
    """Parse exact Stacked Link Breakdown rows from visible page text.

    The current row exposes an exact link name followed by status text such as
    ``Active · 1 unique · 0 customers · 0 purchases`` and a ``$0 Sales`` value.
    ``unique`` is the destination-link arrival count and ``customers`` is kept
    in the legacy ``subs`` storage slot used by downstream funnel math.
    """
    clean = [str(line).strip() for line in lines if str(line).strip()]
    out = {}
    exact = {str(value).strip().lower(): str(value).strip() for value in link_matches if str(value).strip()}
    for i, line in enumerate(clean):
        key = exact.get(line.lower())
        if not key:
            continue
        block = " \n".join(clean[i:i + 16])
        unique = re.search(r"([\d,]+)\s+unique\b", block, re.I)
        customers = re.search(r"([\d,]+)\s+customers?\b", block, re.I)
        purchases = re.search(r"([\d,]+)\s+purchases?\b", block, re.I)
        sales = re.search(r"\$\s*([\d,]+(?:\.\d+)?)\s*(?:\n\s*)?Sales\b", block, re.I)
        out[key] = {
            "fanvue_clicks": _int(unique.group(1)) if unique else None,
            "subs": _int(customers.group(1)) if customers else None,
            "purchases": _int(purchases.group(1)) if purchases else None,
            "revenue": float(sales.group(1).replace(",", "")) if sales else None,
        }
    return out


def _stacked_money(value: str):
    text = (value or "").replace("\xa0", " ")
    token = re.search(r"[\d.,]+", text)
    if not token:
        return None
    number = token.group(0)
    if "," in number and "." in number:
        if number.rfind(",") > number.rfind("."):
            number = number.replace(".", "").replace(",", ".")
        else:
            number = number.replace(",", "")
    elif "," in number:
        tail = number.rsplit(",", 1)[-1]
        number = number.replace(",", ".") if len(tail) in (1, 2) else number.replace(",", "")
    return float(number)


def parse_stacked_table_rows(rows: list[list[str]], link_matches: list[str]) -> dict:
    """Parse the desktop Link Breakdown table by named columns and exact link name."""
    wanted = {str(value).strip().lower(): str(value).strip()
              for value in link_matches if str(value).strip()}
    header = None
    out = {}
    for cells in rows:
        clean = [str(cell).strip() for cell in cells]
        lowered = [cell.lower() for cell in clean]
        if "link" in lowered and "uniques" in lowered and "customers" in lowered:
            header = {name: idx for idx, name in enumerate(lowered)}
            continue
        if not header or not clean:
            continue
        link_idx = header.get("link", 0)
        name = clean[link_idx] if link_idx < len(clean) else ""
        key = wanted.get(name.lower())
        if not key:
            continue

        def cell(column):
            idx = header.get(column)
            return clean[idx] if idx is not None and idx < len(clean) else ""

        uniques = _int(cell("uniques"))
        clicks = _int(cell("clicks"))
        out[key] = {
            "fanvue_clicks": uniques if uniques is not None else clicks,
            "subs": _int(cell("customers")),
            "purchases": _int(cell("purchases")),
            "revenue": _stacked_money(cell("sales")),
        }
    return out


def scrape_stacked(link_matches: list[str], log=_noop, page=None) -> dict:
    """Read only the exact saved Stacked link rows and aggregate their metrics."""
    if not link_matches:
        return {}
    cfg = C.get("funnels.sources.stacked", {}) or {}
    url = cfg.get("url", "https://www.stacked.com/create/workspace?lang=en&surface=creator-analytics-links")
    own, close = page is None, None
    if own:
        close, page = _stacked_page(log)
        if not page:
            return {}
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(6500)
        if _login_required(page):
            log(f"  stacked: shared profile is not logged in (landed on {page.url[:60]}) — skip")
            return _source_failure("LOGIN_REQUIRED", "Stacked session expired; log into the shared AdsPower profile.")
        for _ in range(4):
            page.mouse.wheel(0, 800)
            page.wait_for_timeout(500)
        table_rows = [[(cell.inner_text() or "").strip()
                       for cell in row.query_selector_all("th,td")]
                      for row in page.query_selector_all("table tr")]
        parsed = parse_stacked_table_rows(table_rows, link_matches)
        if not parsed:
            parsed = parse_stacked_lines(page.inner_text("body").splitlines(), link_matches)
        missing = [match for match in link_matches if match not in parsed]
        if missing:
            log("  stacked: exact link not found: " + ", ".join(missing))
        rows = [row for row in parsed.values() if row]
        if not rows:
            return {}
        agg = {}
        for key in ("fanvue_clicks", "subs", "purchases", "revenue"):
            vals = [row.get(key) for row in rows if row.get(key) is not None]
            agg[key] = sum(vals) if vals else None
        log(f"  stacked: {len(rows)} exact link row(s) · clicks {agg.get('fanvue_clicks')} · "
            f"customers {agg.get('subs')} · sales ${agg.get('revenue')}")
        return agg
    except Exception as e:
        log(f"  stacked: parse error ({str(e)[:100]})")
        return {}
    finally:
        if own and close:
            try:
                close()
            except Exception:
                pass


def _fanvue_page(log=_noop):
    """Open the logged-in Fanvue AdsPower profile once; both fanvue scrapers share the session."""
    cfg = C.get("funnels.sources.fanvue", {}) or {}
    prof = cfg.get("adspower_profile", "k1dspl5h")
    if not A:
        log("  fanvue: adspower client unavailable — skip")
        return None, None
    uid = A.resolve(prof)
    if not uid:
        log(f"  fanvue: AdsPower profile '{prof}' not found — skip (map it / start AdsPower)")
        return None, None
    try:
        return _adspower_page(uid)
    except Exception as e:
        log(f"  fanvue: can't open AdsPower profile ({str(e)[:80]}) — skip")
        return None, None


def scrape_fanvue(link_match: list[str], log=_noop, page=None) -> dict:
    """Sum Fanvue tracking-link rows whose Name matches any of link_match. Parses by TABLE CELLS (not
    regex over the row — the '05/07/2026' date would poison a number scan). Cell order confirmed live:
    0 Name&Date · 1 Clicks · 2 Follows · 3 Subs Count · 4 Subs Revenue · 5 Actions.
    Returns {fanvue_clicks, subs, revenue, follows}. Pass `page` to reuse an open Fanvue session."""
    cfg = C.get("funnels.sources.fanvue", {}) or {}
    url = cfg.get("url", "https://www.fanvue.com/tracking-links")
    own = page is None
    close = None
    if own:
        close, page = _fanvue_page(log)
        if not page:
            return {}
    agg = {"fanvue_clicks": 0, "subs": 0, "revenue": 0.0, "follows": 0}
    matched = 0
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(8000)                          # Fanvue is a slow SPA
        if "signin" in page.url or "login" in page.url:
            log(f"  fanvue: profile not logged in (landed on {page.url[:40]}) — skip")
            return {}
        for _ in range(3):
            page.mouse.wheel(0, 700); page.wait_for_timeout(800)
        rows = page.query_selector_all("table tbody tr") or page.query_selector_all("table tr")
        for tr in rows:
            cells = [c.inner_text().strip() for c in tr.query_selector_all("td, th")]
            if len(cells) < 5:
                continue
            name = cells[0]
            if name.lower().startswith("name") or "Name &" in name:      # header row
                continue
            if not any(mt.lower() in name.lower() for mt in (link_match or [])):
                continue
            clicks, follows, subs, rev = _int(cells[1]), _int(cells[2]), _int(cells[3]), _money(cells[4])
            agg["fanvue_clicks"] += clicks or 0
            agg["subs"] += subs or 0
            agg["revenue"] += rev or 0
            agg["follows"] += follows or 0
            matched += 1
            log(f"  fanvue '{name.splitlines()[0][:22]}': clicks {clicks} · subs {subs} · ${rev}")
        if not matched:
            log(f"  fanvue: no tracking links matched {link_match} — skip")
            return {}
    except Exception as e:
        log(f"  fanvue: parse error ({str(e)[:80]})")
        return {}
    finally:
        if own and close:
            try:
                close()
            except Exception:
                pass
    return agg


# ---------------- Fanvue Insights (NET earnings — the money authority) ----------------
def scrape_fanvue_insights(log=_noop, page=None) -> dict:
    """Scrape fanvue.com/insights (same logged-in AdsPower profile as tracking-links): the NET earnings
    total + per-stream breakdown (Subs / Messages / Posts / Tips / Referrals), the all-time Earnings card
    and the This-month card. NET total is what she actually keeps -> it becomes the funnel's `revenue`.
    Returns {net_total, earnings_alltime, this_month, breakdown{...}} (floats, $).
    Pass `page` to reuse an open Fanvue session."""
    cfg = C.get("funnels.sources.fanvue", {}) or {}
    url = cfg.get("insights_url", "https://www.fanvue.com/insights")
    own = page is None
    close = None
    if own:
        close, page = _fanvue_page(log)
        if not page:
            return {}
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(9000)                          # slow SPA
        if "signin" in page.url or "login" in page.url:
            log(f"  fanvue insights: profile not logged in (landed on {page.url[:40]}) — skip")
            return {}
        try:                                                 # make sure the breakdown shows NET (her cut)
            page.click("button:has-text('Net')", timeout=3000)
            page.wait_for_timeout(1500)
        except Exception:
            pass                                             # Net is the default toggle anyway
        lines = [l.strip() for l in page.inner_text("body").splitlines() if l.strip()]

        def money_after(label: str, window: int = 4):
            """First $ amount within `window` lines after an exact-match label line."""
            for i, l in enumerate(lines):
                if l.lower() == label.lower():
                    for j in range(i, min(i + window, len(lines))):
                        m = re.search(r"\$\s*([\d,]+(?:\.\d{1,2})?)", lines[j])
                        if m:
                            return float(m.group(1).replace(",", ""))
            return None

        out = {"earnings_alltime": money_after("Earnings"),
               "this_month": money_after("This month"),
               "net_total": money_after("Total")}
        bd = {}
        for key, label in (("subs", "Subs"), ("messages", "Messages"), ("posts", "Posts"),
                           ("tips", "Tips"), ("referrals", "Referrals")):
            v = money_after(label)
            if v is not None:
                bd[key] = v
        out["breakdown"] = bd
        if out["net_total"] is None and out["earnings_alltime"] is None:
            log("  fanvue insights: page loaded but no earnings figures parsed — selectors may have changed")
            return {}
        log(f"  fanvue insights: net ${out['net_total']} · all-time ${out['earnings_alltime']} · "
            f"this month ${out['this_month']} · streams {bd}")
        return out
    except Exception as e:
        log(f"  fanvue insights: parse error ({str(e)[:80]})")
        return {}
    finally:
        if own and close:
            try:
                close()
            except Exception:
                pass


# ---------------- orchestrator ----------------
def scan_funnel(profile_id: str, log=_noop) -> dict:
    """Refresh one profile's funnel from all sources and merge into the funnel store."""
    prof = F.profile(profile_id)
    if not prof:
        raise ValueError(f"unknown profile {profile_id}")
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    merged, by_source = {}, {}

    # Bridge page (our own link-in-bio, Bridge links section): page visits = bio-link taps (link_clicks), button clicks =
    # card clicks, counted exactly from the bridge's own log since the page went up. Added to oopsie.bio while both exist.
    bridge_counts = None
    try:
        import bridge_admin as BA
        if BA.pages_by_account().get(profile_id):
            log("→ bridge page (visits + clicks)…")
            bridge_counts = BA.account_stats(profile_id, "2026-01-01", time.strftime("%Y-%m-%d", time.gmtime()), max_age=0)
            if bridge_counts is not None:
                by_source["bridge"] = {"when": now, "status": "OK", **{k: bridge_counts[k] for k in
                                       ("visits", "clicks", "us_clicks", "us_click_share_pct", "countries")}}
                log(f"  bridge: visits {bridge_counts['visits']} · clicks {bridge_counts['clicks']} · US clicks {bridge_counts['us_clicks']}")
    except Exception as exc:
        by_source["bridge"] = {"when": now, "status": "ERROR", "reason": str(exc)[:160]}

    log("→ oopsie.bio (link + card clicks)…")
    oop = scrape_oopsie(prof.get("oopsie_pages", []), log=log)
    oop_status = oop.get(_SOURCE_STATUS) if isinstance(oop, dict) else None
    clear_metrics = []
    if oop_status:
        by_source["oopsie"] = {"when": now, "status": oop_status,
                               "reason": oop.get("__reason__")}
        if oop_status == "LOGIN_REQUIRED":
            clear_metrics.extend(["link_clicks", "card_clicks"])
    elif oop:
        link = sum((v.get("link_clicks") or 0) for v in oop.values())
        card = sum((v.get("card_clicks") or 0) for v in oop.values())
        merged["link_clicks"] = link
        merged["card_clicks"] = card
        by_source["oopsie"] = {"when": now, "status": "OK", "pages": oop}
    if bridge_counts is not None:
        merged["link_clicks"] = (merged.get("link_clicks") or 0) + bridge_counts["visits"]
        merged["card_clicks"] = (merged.get("card_clicks") or 0) + bridge_counts["clicks"]
        clear_metrics = [m for m in clear_metrics if m not in ("link_clicks", "card_clicks")]

    stacked_matches = list(prof.get("stacked_link_match") or [])
    if stacked_matches:
        log("→ Stacked creator analytics (exact saved link rows)…")
        stacked = scrape_stacked(stacked_matches, log=log)
        stacked_status = stacked.get(_SOURCE_STATUS) if isinstance(stacked, dict) else None
        if stacked_status:
            by_source["stacked"] = {"when": now, "status": stacked_status,
                                    "reason": stacked.get("__reason__")}
            if stacked_status == "LOGIN_REQUIRED":
                clear_metrics.extend(["fanvue_clicks", "subs", "revenue"])
        elif stacked:
            for key in ("fanvue_clicks", "subs", "revenue"):
                if stacked.get(key) is not None:
                    merged[key] = stacked.get(key)
            by_source["stacked"] = {"when": now, "status": "OK", **stacked}
    else:
        # Legacy records may still use Fanvue. Never combine Fanvue and Stacked
        # for the same account in one scan.
        fv_close, fv_page = _fanvue_page(log)
        try:
            log("→ Fanvue tracking-links (legacy source)…")
            fv = scrape_fanvue(prof.get("fanvue_link_match", []), log=log, page=fv_page) if fv_page else {}
            if fv:
                merged["fanvue_clicks"] = fv.get("fanvue_clicks")
                merged["subs"] = fv.get("subs")
                merged["revenue"] = fv.get("revenue")
                by_source["fanvue"] = {"when": now, **fv}

            log("→ Fanvue insights (legacy NET earnings source)…")
            fi = scrape_fanvue_insights(log=log, page=fv_page) if fv_page else {}
            if fi:
                net = fi.get("net_total") if fi.get("net_total") is not None else fi.get("earnings_alltime")
                if net is not None:
                    merged["revenue"] = net
                by_source["fanvue_insights"] = {"when": now, **fi}
        finally:
            if fv_close:
                try:
                    fv_close()
                except Exception:
                    pass

    ig = F._ig_top(prof)
    log(f"→ IG insights: views {ig.get('views')} · profile visits {ig.get('profile_visits')}"
        + ("" if ig.get("has") else "  (run an Insights scan to refresh)"))

    if merged or by_source or clear_metrics:
        merged["by_source"] = by_source
        if clear_metrics:
            merged["_clear"] = sorted(set(clear_metrics))
        S.set_funnel(profile_id, merged, when=now)
        log(f"stored: " + ", ".join(f"{k} {v}" for k, v in merged.items()
                                     if k not in {"by_source", "_clear"}))
    else:
        log("nothing captured from Oopsie/Stacked this run (not configured or nothing matched).")
    return F.profile_funnel(profile_id)


def daily_run(log=print) -> list[dict]:
    """THE cron entry — the everyday logging that makes date-windowed campaign metrics correct.
    For EVERY profile, in order:
      1. scan_funnel: oopsie link/card clicks + Fanvue tracking-links + Fanvue Insights NET revenue.
      2. cadence.run_daily: IG account dashboard + per-reel views/visits (campaign reels daily, rest
         weekly, nothing past 90d) + append today's CUMULATIVE snapshot to the daily DB.
      3. Fallback: if the browser is unavailable, still snapshot the funnel store so the day isn't lost.
    The daily DB stores cumulative totals per date; windowed_totals/windowed_reels diff them, so a reel
    at 3,000 views on day 1 and 10,000 on day 2 reads as +3,000 then +7,000.
    Scheduled by scripts/daily_scan.cmd via Windows Task Scheduler (task 'reels-daily')."""
    out = []
    for p in F.profiles():
        pid = p["id"]
        log(f"=== {pid} ===")
        try:
            scan_funnel(pid, log=log)                        # sources first: snapshot sees fresh below-fold
        except Exception as e:
            log(f"  source refresh skipped: {str(e)[:80]}")
        try:
            import cadence
            rec = cadence.run_daily(pid, log=log)            # IG account + reels + daily snapshot
            if rec.get("error"):
                raise RuntimeError(rec["error"])
        except Exception as e:
            log(f"  cadence skipped ({str(e)[:60]}) — storing funnel-store snapshot only")
            rec = F.daily_snapshot(pid)
        log(f"  logged {rec.get('date')}")
        out.append({"pid": pid, **rec})
    return out


if __name__ == "__main__":
    import json
    if "--daily" in sys.argv:
        daily_run(log=print)
    else:
        pid = sys.argv[1] if len(sys.argv) > 1 else (F.profiles()[0]["id"] if F.profiles() else None)
        print(json.dumps(scan_funnel(pid, log=print), indent=2, default=str) if pid else "no profiles")
