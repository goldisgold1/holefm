"""Profile and content capture for ICP/Positioning research tools."""
from __future__ import annotations

import random
import re
import statistics
import threading
import collections
from pathlib import Path

from core import browser_scan as BS
from core import config_loader as C

from . import contracts as RC
from . import store

ROOT = Path(__file__).resolve().parent.parent
_SCAN_LOCK = BS._scan_lock if hasattr(BS, "_scan_lock") else threading.Lock()


def _locked(fn):
    import functools

    @functools.wraps(fn)
    def wrapped(*args, **kwargs):
        with _SCAN_LOCK:
            return fn(*args, **kwargs)
    return wrapped


def _to_relative(path: str | Path | None) -> str:
    if not path:
        return ""
    p = Path(path)
    try:
        return str(p.relative_to(ROOT)).replace("\\", "/")
    except Exception:
        return str(p).replace("\\", "/")


def _open_profile(handle: str, profile: str | None = None):
    if not profile:
        try:   # Vincent 2026-11-08: rotate burners (core/burner_pool.py); the next scan after a block uses the next one
            import burner_pool as BP
            profile = BP.pick()
            BP.mark_used(profile)
        except Exception:  # noqa: BLE001
            profile = None
    profile = profile or C.get("adspower.scan_profile") or C.get("adspower.default_profile")
    if not profile:
        raise RC.ResearchContractError("No scan profile configured", code="LOGIN_REQUIRED")
    try:
        user_id = BS.A.resolve(profile) if profile else None
    except Exception as exc:
        raise RC.ResearchContractError(
            "AdsPower is unavailable; start AdsPower and confirm its local API is enabled",
            code="LOGIN_REQUIRED",
        ) from exc
    if not user_id:
        raise RC.ResearchContractError("No scan profile configured", code="LOGIN_REQUIRED")
    return user_id, *BS._open(user_id)


def _close_scan(page_ctx):
    pw, browser, page, user_id = page_ctx
    try:
        for cx in (browser.contexts or []):
            for pg in list(cx.pages):
                try:
                    pg.close()
                except Exception:
                    pass
    except Exception:
        pass
    try:
        browser.close()
        pw.stop()
    except Exception:
        pass
    try:
        BS.A.stop(user_id)
    except Exception:
        pass


def _is_profile_missing(body: str, handle: str) -> bool:
    b = (body or "").lower()
    return ("page isn't available" in b) or ("sorry, this page" in b) or (
        handle.lower() not in b and f"/{handle.lower()}" not in b
    )


def _read_text_or_default(page, expression: str, default: str = "") -> str:
    try:
        return (page.evaluate(expression) or "").strip()
    except Exception:
        return default


def _extract_handle_meta(page):
    body = _read_text_or_default(page, "document.body ? document.body.innerText : ''", "")
    fol = re.search(r"([\d.,]+\s*[KMkm]?)\s+followers", body)
    followers = RC.coerce_nullable_count(fol.group(1)) if fol else None
    bio = _read_text_or_default(
        page,
        "(()=>{const m=document.querySelector('meta[name=\"description\"]');return m?m.getAttribute('content'):'';})()",
        "",
    )
    funnel = _read_text_or_default(
        page,
        "(()=>{const node=document.querySelector('a[href*=\"http\"]');return node?(node.textContent||'').trim():'';})()",
        "",
    )
    funnel_url = _read_text_or_default(
        page,
        "(()=>{const node=document.querySelector('a[href*=\"http\"]');return node?node.getAttribute('href')||'':'';})()",
        "",
    )
    return bio[:1600] if bio else None, followers, funnel or None, funnel_url or None


def _capture_profile_shots(page, handle: str, profile_count: int, grid_count: int) -> dict:
    out_dir = ROOT / "competitors" / handle / "research"
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("profile_*"):
        old.unlink(missing_ok=True)
    for old in out_dir.glob("grid_*"):
        old.unlink(missing_ok=True)

    profile_ref = ""
    refs = []
    for i in range(max(1, profile_count)):
        fp = out_dir / f"profile_{i + 1}.jpg"
        page.screenshot(path=str(fp))
        if fp.exists() and fp.stat().st_size > 2000:
            profile_ref = _to_relative(fp)
            break
    for i in range(max(0, grid_count)):
        fp = out_dir / f"grid_{i + 1}.jpg"
        page.screenshot(path=str(fp))
        if fp.exists() and fp.stat().st_size > 2000:
            refs.append(_to_relative(fp))
        if i < grid_count - 1:
            BS._human_scroll(page, random.randint(560, 860))
            BS._pause(page, 1.2, 2.4)
    return {"profile_screenshot_ref": profile_ref, "grid_screenshot_refs": refs}


def _collect_grid_reels(page, handle: str, scan_budget: int) -> list[dict]:
    handle_lower = handle.lower().lstrip("@")
    rows = []
    seen = set()
    for _ in range(10):
        try:
            discovered = page.evaluate(
                """([handle, budget]) => {
                const out = [];
                const seen = new Set();
                const anchors = Array.from(document.querySelectorAll('a[href]'));
                for (const a of anchors) {
                    const h = (a.getAttribute('href') || '').split('?')[0];
                    if (!h) continue;
                    const low = h.toLowerCase();
                    const good = low.includes('/' + handle + '/reel/') || low.includes('/' + handle + '/tv/') || low.includes('/' + handle + '/p/');
                    if (!good) continue;
                    const url = h.startsWith('http') ? h : window.location.origin + h;
                    if (seen.has(url)) continue;
                    const article = a.closest('article') || a.parentElement;
                    const txt = ((a.innerText || '') + ' ' + (article ? (article.innerText || '') : '')).toLowerCase();
                    const pinned = txt.includes('pinned');
                    const views_text = (a.innerText || '').split('\\n')[0] || (a.getAttribute('title') || '');
                    out.push({url: url, views_text: views_text, pinned: pinned});
                    seen.add(url);
                    if (out.length >= budget) break;
                }
                return out;
            }""",
                [handle_lower, scan_budget],
            )
        except Exception:
            discovered = []
        if discovered:
            for row in discovered:
                if row not in rows:
                    rows.append(row)
                if len(rows) >= scan_budget:
                    break
        if len(rows) >= scan_budget:
            break
        BS._human_scroll(page, random.randint(520, 780))
        BS._pause(page, 1.2, 2.0)

    dedup = {}
    for row in rows:
        url = RC.normalize_ig_url(row.get("url", ""))
        if not url:
            continue
        if "/reel/" in url:
            ctype = "reel"
        elif "/tv/" in url:
            ctype = "reel"
        elif "/p/" in url:
            ctype = "carousel"
        else:
            ctype = "reel"
        cid = RC.normalize_content_id(url)
        if cid in dedup:
            continue
        dedup[cid] = {
            "url": url,
            "content_id": cid,
            "content_type": ctype,
            "pinned": bool(row.get("pinned")),
            "views": RC.coerce_nullable_count((row.get("views_text") or "").strip()),
        }
    return list(dedup.values())


def _capture_reel_media(page, handle: str, content_id: str, *, allow_video: bool = True) -> dict:
    short = content_id.split(":", 1)[1] if content_id.startswith("ig:") else "item"
    out_dir = ROOT / "competitors" / handle / "research" / short
    out_dir.mkdir(parents=True, exist_ok=True)
    result = {}
    try:
        img = page.query_selector("article img")
        if img:
            fp = out_dir / "thumb.jpg"
            img.screenshot(path=str(fp))
            if fp.exists():
                result["thumbnail_ref"] = _to_relative(fp)
    except Exception:
        pass
    if not allow_video:
        return result
    try:
        vp = BS.ensure_video(page.url, log=lambda *_: None)
    except Exception:
        vp = None
    if vp:
        p = Path(vp)
        result["media_ref"] = _to_relative(p)
        try:
            result["media_bytes"] = p.stat().st_size
        except Exception:
            pass
    else:
        result["missing_media"] = "media capture unavailable"
        return result
    return result


def _load_comments_from_dom(page) -> list[dict]:
    """Best-effort public comment extraction from currently loaded DOM."""
    script = """
    (() => {
      const noise = [
        /^(view all|view\\s+all|load more|hide\\s+replies|see\\s+translation|translate|replies?|replied?)$/i,
        /^(reply|like|follow|report|share|copy link)$/i,
      ];
      const selectors = [
        'article section ul li',
        'article ul li',
        'ul[role="presentation"] li',
        'article div[role="list"] div[role="listitem"]',
        'main ul li',
        'section ul li',
      ];
      const raw = [];
      const seen = new Set();
      const norm = (v) => (v || '').replace(/\\s+/g, ' ').trim();
      const isNoisy = (v) => noise.some((re) => re.test(v));
      const isCommentHandle = (v) => /^\\/?[A-Za-z0-9._]{2,}$/i.test(v || '');
      const pickHandle = (node) => {
        const anchors = Array.from(node.querySelectorAll('a[href]'));
        for (const a of anchors) {
          const rawHref = (a.getAttribute('href') || '').trim().toLowerCase();
          if (!rawHref || rawHref.startsWith('#')) continue;
          if (rawHref.includes('/explore/') || rawHref.includes('/reel/') || rawHref.includes('/tv/')) continue;
          const m = rawHref.match(/\\/(?:([^\\/\\?#]+))\\/?$/);
          if (m && isCommentHandle(m[1])) return m[1].replace(/^@/, '');
        }
        return '';
      };
      const seenText = new Set();
      for (const sel of selectors) {
        const nodes = Array.from(document.querySelectorAll(sel));
        for (const node of nodes) {
          const rawText = norm(node.innerText || '');
          if (!rawText || rawText.length < 3) continue;
          if (isNoisy(rawText.toLowerCase())) continue;
          const commentText = rawText.split('\\n').map((s) => norm(s)).filter(Boolean);
          if (!commentText.length) continue;
          const maybeHandle = pickHandle(node);
          const combined = norm((maybeHandle ? '@' + maybeHandle + ' ' : '') + commentText.join(' '));
          if (!combined || seenText.has(combined.toLowerCase())) continue;
          seenText.add(combined.toLowerCase());
          raw.push({
            commenter_handle: maybeHandle,
            comment_text: combined if (!maybeHandle else combined.replace(new RegExp('^@' + maybeHandle + '\\\\s+','i'), '').trim()),
          });
          seen.add(true);
        }
      }
      return raw;
    })()
    """
    try:
        return page.evaluate(script) or []
    except Exception:
        return []


def _click_more_comments(page) -> bool:
    try:
        return bool(page.evaluate("""
        (() => {
          const labels = [
            'View more comments', 'Load more comments', 'View all comments', 'View more', 'Show more comments'
          ];
          const nodes = Array.from(document.querySelectorAll('button, div[role="button"], span[role="button"]'));
          for (const n of nodes) {
            const t = (n.innerText || n.getAttribute('aria-label') || '').toLowerCase();
            if (!t) continue;
            if (labels.some((lab) => t.includes(lab.toLowerCase()))) {
              try {
                n.scrollIntoView({ block: 'center' });
                n.click();
                return true;
              } catch (e) {
                return false;
              }
            }
          }
          return false;
        })()
        """))
    except Exception:
        return False


def _sample_comments_for_content(page, content_id: str, per_item_target: int, include_public_profile_clues: bool) -> tuple[list[dict], list[dict], list[dict]]:
    raw = page.url
    out: list[dict] = []
    missing: list[dict] = []
    warnings: list[dict] = []
    shortfall_reason = ""

    # IG usually keeps comment DOM lazy-rendered in one list; load extra with scroll + optional "more" buttons.
    seen = set()
    attempts = 0
    for _ in range(10):
        attempts += 1
        entries = _load_comments_from_dom(page)
        for entry in entries:
            text = (entry.get("comment_text") or "").strip()
            if not text or len(text) < 3:
                continue
            key = f"{content_id}:{(entry.get('commenter_handle') or '').lower()}:{text[:400]}"
            if key in seen:
                continue
            seen.add(key)
            row = {
                "content_id": content_id,
                "comment_text": text,
                "commenter_handle": (entry.get("commenter_handle") or "").strip(),
            }
            if include_public_profile_clues:
                c = (entry.get("commenter_handle") or "").strip().lower()
                if c:
                    row["commenter_profile_url"] = f"https://www.instagram.com/{c}/"
            out.append(row)
        if len(out) >= per_item_target:
            break
        if not _click_more_comments(page):
            BS._human_scroll(page, random.randint(640, 980))
            BS._pause(page, 1.0, 2.0)
            # If no additional nodes appear after attempts, stop.
            if attempts >= 4 and len(out) == 0:
                break
    if len(out) < per_item_target:
        shortfall_reason = f"requested {per_item_target}, sampled {len(out)}"
    return out, ([] if len(out) >= per_item_target else [RC.make_missing_entry("comment_count", shortfall_reason)]), warnings


def _enrich_reel_item(page, item: dict, handle: str) -> dict:
    item = dict(item)
    short = item.get("content_id", "").split(":", 1)[1] if str(item.get("content_id", "")).startswith("ig:") else ""
    try:
        page.goto(item["url"], wait_until="domcontentloaded", timeout=45000)
        BS._pause(page, 1.8, 3.1)
        item["post_date"] = _read_text_or_default(
            page,
            "(()=>{const t=document.querySelector('time[datetime]');return t?t.getAttribute('datetime')||'':'';})()",
            default="",
        )
        item["caption"] = _read_text_or_default(
            page,
            "(()=>{const o=document.querySelector('meta[property=\"og:description\"]');return o?o.content:'';})()",
            "",
        ) or None
        item["content_type"] = "carousel" if f"/p/{short}" in (item.get("url") or "") else item.get("content_type", "reel")
        BS._scrape_engagement(page, item)
        item.update(_capture_reel_media(page, handle, item.get("content_id", ""), allow_video=True))
        item.setdefault("likes", None)
        item.setdefault("comments", None)
    except Exception as e:
        item.setdefault("selection_bucket", item.get("selection_bucket", "recent_normal"))
        item.setdefault("frame_error", str(e)[:120])
    item.setdefault("duration_seconds", None)
    item.setdefault("carousel_slide_refs", [])
    item.setdefault("shares", None)
    return item


def _missing_field(record: dict, field: str, reason: str, out: list[dict]):
    if record.get(field) is None:
        out.append(RC.make_missing_entry(field, reason))


@_locked
def capture_profile_snapshot(
    handle_or_url: str,
    profile_screenshot_count: int = 1,
    grid_screenshot_count: int = 3,
    force_refresh: bool = False,
) -> dict:
    handle = RC.normalize_handle(handle_or_url)
    user_id, pw, browser, page = _open_profile(handle)
    ctx = (pw, browser, page, user_id)
    missing = []
    try:
        page.goto(f"https://www.instagram.com/{handle}/", wait_until="domcontentloaded", timeout=45000)
        BS._pause(page, 2.8, 4.0)
        body = page.inner_text("body")
        if _is_profile_missing(body, handle):
            raise RC.ResearchContractError(f"@{handle} profile unavailable", code="PROFILE_UNAVAILABLE")
        bio, followers, funnel_text, funnel_url = _extract_handle_meta(page)
        shots = _capture_profile_shots(page, handle, profile_screenshot_count, grid_screenshot_count)
        profile_items = _collect_grid_reels(page, handle, 18)
        pinned_content_ids = [item["content_id"] for item in profile_items if item.get("pinned")]
        _missing_field({"bio": bio}, "bio", "bio not visible", missing)
        _missing_field({"follower_count": followers}, "follower_count", "followers not visible", missing)
        _missing_field({"external_link": funnel_url}, "external_link", "no readable public route", missing)
        if force_refresh:
            pass
        out = {
            "creator_id": f"ig-handle:{handle}",
            "normalized_handle": f"@{handle}",
            "profile_url": f"https://www.instagram.com/{handle}/",
            "bio": bio,
            "follower_count": followers,
            "external_link": funnel_url,
            "visible_funnel_route": funnel_text,
            "pinned_content_ids": pinned_content_ids,
            "profile_screenshot_ref": shots["profile_screenshot_ref"],
            "grid_screenshot_refs": shots["grid_screenshot_refs"],
            "review_date": RC.now_iso(),
            "snapshot_id": None,
            "status": "ok" if not missing else "partial",
        }
        out["missing"] = missing
        return out
    finally:
        _close_scan(ctx)


def _select_older_strong(candidates: list[dict], recent_median: float, limit: int, *, use_views: bool) -> tuple[list[dict], str]:
    if not candidates or limit <= 0:
        return [], "views" if use_views else "visible_engagement"
    scored = []
    for item in candidates:
        row = dict(item)
        score = None
        if use_views and row.get("views") is not None and recent_median > 0:
            score = float(row.get("views", 0)) / float(recent_median)
            row["selection_signal"] = "views"
            row["selection_signal_value"] = row["views"]
        else:
            engagement = (row.get("likes") or 0) + (row.get("comments") or 0)
            if engagement:
                score = float(engagement)
                row["selection_signal"] = "visible_engagement"
                row["selection_signal_value"] = engagement
            else:
                row["selection_signal"] = None
                row["selection_signal_value"] = None
        if score is not None:
            scored.append((score, row))
    scored.sort(key=lambda t: t[0], reverse=True)
    return [i for _, i in scored[:limit]], ("views" if use_views else "visible_engagement")


def _open_content_from_id(page, handle: str, content_id: str, content_type: str | None = None) -> str:
    code = content_id.split(":", 1)[1] if content_id.startswith("ig:") else content_id
    route = "p" if (content_type or "").lower() == "carousel" else "reel"
    url = f"https://www.instagram.com/{handle}/{route}/{code}/"
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        BS._pause(page, 1.6, 2.4)
    except Exception:
        # fallback for ambiguous shortcode path
        try:
            page.goto(f"https://www.instagram.com/reel/{code}/", wait_until="domcontentloaded", timeout=45000)
            BS._pause(page, 1.6, 2.4)
            return f"https://www.instagram.com/reel/{code}/"
        except Exception:
            return url
    return page.url


def _resolve_content_info(creator_id: str, content_id: str) -> dict:
    item = store.find_content_item(content_id) or {}
    if not item and not content_id.startswith("ig:"):
        raise RC.ResearchContractError("content_id format invalid", code="INVALID_INPUT")
    if item:
        return {
            "content_id": content_id,
            "content_type": item.get("content_type"),
            "url": item.get("url"),
        }
    return {
        "content_id": RC.normalize_content_id(content_id),
        "content_type": None,
        "url": None,
    }


@_locked
def capture_comment_samples(
    creator_id: str,
    content_ids: list[str],
    target_sample_size: int = 30,
    include_public_profile_clues: bool = True,
    force_refresh: bool = False,
) -> tuple[dict, list[dict], list[dict]]:
    del force_refresh  # reserved for future cache policy
    if not content_ids:
        return {"creator_id": creator_id, "comment_samples": []}, [
            RC.make_missing_entry("content_ids", "no content ids supplied"), 
        ], []
    handle = RC.creator_handle_from_id(creator_id).lstrip("@")
    requested = int(target_sample_size)
    deduped_content_ids = []
    for c in content_ids:
        norm_c = RC.normalize_content_id(c)
        if norm_c not in deduped_content_ids:
            deduped_content_ids.append(norm_c)
    user_id, pw, browser, page = _open_profile(handle)
    ctx = (pw, browser, page, user_id)
    comments: list[dict] = []
    missing: list[dict] = []
    warnings: list[dict] = []
    per_content_counts: dict[str, int] = {}
    per_content_shortfall: dict[str, str] = {}

    target_per = max(1, requested // max(1, len(deduped_content_ids)))
    distribution = target_per
    remainder = requested - (distribution * len(deduped_content_ids))

    try:
        for idx, cid in enumerate(deduped_content_ids):
            if len(comments) >= requested:
                break
            target = distribution + (1 if idx < remainder else 0)
            info = _resolve_content_info(creator_id, cid)
            content_type = info.get("content_type")
            target_url = info.get("url")
            opened_url = ""
            try:
                if target_url:
                    page.goto(target_url, wait_until="domcontentloaded", timeout=45000)
                    BS._pause(page, 1.5, 2.2)
                    opened_url = page.url
                else:
                    opened_url = _open_content_from_id(page, handle, cid, content_type)
                if _is_profile_missing((page.inner_text("body") or "").lower(), handle):
                    raise RC.ResearchContractError("not available", code="PROFILE_UNAVAILABLE")
                sample_rows, cmissing, cwarnings = _sample_comments_for_content(
                    page,
                    cid,
                    max(target, 1),
                    include_public_profile_clues=include_public_profile_clues,
                )
                per_content_counts[cid] = len(sample_rows)
                if cmissing:
                    per_content_shortfall[cid] = ", ".join((x.get("reason") for x in cmissing if x.get("reason"))) or "comment sample shortfall"
                    missing.extend(cmissing)
                comments.extend(sample_rows)
                warnings.extend(cwarnings)
            except Exception as e:
                per_content_shortfall[cid] = str(e)[:120]
                missing.append(RC.make_missing_entry(cid, f"comment scrape failed: {str(e)[:120]}"))
            if opened_url:
                per_content_counts.setdefault(cid, 0)
                if per_content_counts[cid] == 0:
                    per_content_counts[cid] = 0
            BS._pause(page, 0.8, 1.2)
    finally:
        _close_scan(ctx)

    # keep spread across content ids (hard cap)
    if len(comments) > requested:
        comments = comments[:requested]
    if len(comments) < requested and not per_content_shortfall:
        missing.append(
            RC.make_missing_entry(
                "target_sample_size",
                f"requested {requested} total comments, sampled {len(comments)}",
            )
        )
    if include_public_profile_clues is False:
        for c in comments:
            c.pop("commenter_profile_url", None)

    payload = {
        "creator_id": creator_id,
        "content_ids": deduped_content_ids,
        "target_sample_size": requested,
        "sampled_total": len(comments),
        "content_sample_counts": per_content_counts,
        "per_content_shortfall": per_content_shortfall,
        "comment_samples": comments,
    }
    if comments:
        payload["sampled_comment_ids"] = [f"{c.get('content_id')}:{i}" for i, c in enumerate(comments)]
    return payload, missing, warnings


@_locked
def capture_reels_for_creator(
    creator_id: str,
    recent_count: int = 10,
    older_strong_count: int = 3,
    include_carousels: bool = True,
    force_refresh: bool = False,
) -> dict:
    handle = RC.creator_handle_from_id(creator_id)
    user_id, pw, browser, page = _open_profile(handle)
    ctx = (pw, browser, page, user_id)
    missing: list[dict] = []
    try:
        page.goto(f"https://www.instagram.com/{handle}/reels/", wait_until="domcontentloaded", timeout=45000)
        BS._pause(page, 2.5, 4.0)
        body = page.inner_text("body")
        if _is_profile_missing(body, handle):
            raise RC.ResearchContractError(f"@{handle} profile unavailable", code="PROFILE_UNAVAILABLE")

        items = _collect_grid_reels(page, handle, max(recent_count + older_strong_count + 20, 24))
        if not include_carousels:
            items = [i for i in items if i.get("content_type") != "carousel"]

        pinned = [i["content_id"] for i in items if i.get("pinned")]
        recent_non_pinned = [i for i in items if not i.get("pinned")]
        recent = recent_non_pinned[:recent_count]
        older_candidates = [i for i in recent_non_pinned[recent_count:]]
        if len(recent) < recent_count:
            missing.append(
                RC.make_missing_entry(
                    "recent_content",
                    f"requested {recent_count} non-pinned reels, observed {len(recent)}",
                )
            )

        for item in recent:
            item["selection_bucket"] = "recent_normal"
        enrich_targets = {c["content_id"] for c in (recent + older_candidates[:older_strong_count * 2])}
        for item in items:
            if item["content_id"] in enrich_targets:
                item.update(_enrich_reel_item(page, item, handle))

        recent_views = [i.get("views") for i in recent if i.get("views") is not None]
        recent_median = float(statistics.median(recent_views)) if recent_views else 0.0
        use_views = any(i.get("views") is not None for i in recent)

        older_strong, signal_name = _select_older_strong(older_candidates, recent_median, older_strong_count, use_views=use_views)
        for item in older_strong:
            item["selection_bucket"] = "older_strong"
        if not older_strong:
            missing.append(
                RC.make_missing_entry(
                    "older_strong_items",
                    f"requested {older_strong_count} older strong items, found {len(older_strong)}",
                )
            )

        selected = [i for i in recent + older_strong if (include_carousels or i.get("content_type") != "carousel")]
        selected = selected[: (recent_count + older_strong_count)]
        deduped = []
        seen = set()
        for item in selected:
            cid = item.get("content_id")
            if cid in seen:
                continue
            seen.add(cid)
            deduped.append(item)
        selected = deduped
        if not older_candidates:
            missing.append(
                RC.make_missing_entry(
                    "older_pool_size",
                    "older pool empty after recent/non-pinned filter",
                )
            )

        return {
            "creator_id": f"ig-handle:{handle}",
            "content_items": selected,
            "recent_median_views": recent_median,
            "recent_sample_size": len(recent),
            "older_pool_size": len(older_candidates),
            "selection_signal": signal_name,
            "selection_bucket_fields": {
                "recent": len([i for i in selected if i.get("selection_bucket") == "recent_normal"]),
                "older": len([i for i in selected if i.get("selection_bucket") == "older_strong"]),
            },
            "pinned_content_ids": pinned,
            "status": "ok" if not missing else "partial",
            "error_code": None,
            "missing": missing,
        }
    finally:
        _close_scan(ctx)


def find_media_for_content(content_id: str) -> str | None:
    code = RC.content_code(content_id)
    if not code:
        return None
    for cdir in ROOT.glob(f"competitors/*/research/{code}"):
        for ext in (".mp4", ".m4v", ".mov", ".webm"):
            p = cdir / f"{code}{ext}"
            if p.exists() and p.stat().st_size > 20000:
                return str(p)
            # yt-dlp outputs with just code name (without extension) if merge output changed.
            if p.with_suffix("").exists() and p.with_suffix("").is_file() and p.with_suffix("").stat().st_size > 20000:
                return str(p.with_suffix(""))
            mp4s = sorted([x for x in cdir.iterdir() if x.suffix.lower() in {".mp4", ".m4v", ".mov", ".webm"} and x.stem == code],
                          key=lambda i: i.stat().st_mtime if i.exists() else 0)
            if mp4s:
                return str(mp4s[-1])
        # fallback for legacy filenames (single file under reel folder)
        loose = sorted([x for x in cdir.glob("*") if x.suffix.lower() in {".mp4", ".m4v", ".mov", ".webm"}],
                       key=lambda i: i.stat().st_mtime if i.exists() else 0)
        if loose:
            return str(loose[-1])
    return None
