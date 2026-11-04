"""
AdsPower local-API client — control the anti-detect browser profiles that hold our OWN model
accounts' logged-in Instagram sessions. Used by core/insights.py to open a profile and read that
account's IG analytics (reel performance + audience demographics) via CDP.

AdsPower runs a local HTTP API (default http://127.0.0.1:50325). Flow:
  list_profiles() -> pick the profile for an IG handle (config adspower.profiles)
  start(user_id)  -> launches the profile's browser, returns the CDP endpoint (puppeteer ws)
  ... drive it with Playwright connect_over_cdp (see insights.py) ...
  stop(user_id)   -> close it

Read-only + control only. This never posts — it reads analytics from accounts the operator is
already logged into. AdsPower asks for ~1 request/second, so calls are lightly throttled.
"""
from __future__ import annotations
import time
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config_loader as C

import requests

_last_call = [0.0]


def _base() -> str:
    return C.get("adspower.api_base", "http://127.0.0.1:50325").rstrip("/")


_throttle_lock = __import__("threading").Lock()


def _throttle():
    """AdsPower's local API allows ~1 req/s. Thread-safe: concurrent lanes (e.g. a 3-slide carousel)
    must queue here, or parallel calls race past the timestamp check and get 'Too many request per second'."""
    delay = C.get("adspower.request_delay_s", 1.2)
    with _throttle_lock:
        wait = delay - (time.time() - _last_call[0])
        if wait > 0:
            time.sleep(wait)
        _last_call[0] = time.time()


def _get(path: str, params: dict | None = None, timeout: int = 30) -> dict:
    # 'Too many request per second' is TRANSIENT (concurrent batch starts still burst past the throttle,
    # killed day3b in 1.3s) — retry it with a growing pause instead of failing the whole job.
    last = None
    for att in range(4):
        _throttle()
        r = requests.get(f"{_base()}{path}", params=params or {}, timeout=timeout)
        r.raise_for_status()
        d = r.json()
        if d.get("code") == 0:
            return d.get("data", {})
        last = d.get("msg")
        if "too many request" not in str(last).lower():
            break
        time.sleep(1.5 * (att + 1))
    raise RuntimeError(f"AdsPower API error on {path}: {last}")


def pw_start():
    """Start sync Playwright safely in a WORKER THREAD: some libraries (Gemini/genai in the analyst
    step) leave an asyncio event loop set on the thread, and sync_playwright then refuses with
    'Playwright Sync API inside the asyncio loop' (caught live 2026-07-12). Detach the loop first."""
    import asyncio
    try:
        asyncio.set_event_loop(None)
    except Exception:
        pass
    from playwright.sync_api import sync_playwright
    return sync_playwright().start()


def ping() -> bool:
    """True if the AdsPower local API is up."""
    try:
        _throttle()
        return requests.get(f"{_base()}/status", timeout=6).json().get("code") == 0
    except Exception:
        return False


def list_profiles() -> list[dict]:
    """All profiles: [{user_id, name, group, remark}]."""
    out, page = [], 1
    while True:
        data = _get("/api/v1/user/list", {"page": page, "page_size": 100})
        lst = data.get("list", [])
        for u in lst:
            out.append({"user_id": u.get("user_id"), "name": u.get("name"),
                        "group": u.get("group_name"), "remark": u.get("remark") or ""})
        if len(lst) < 100:
            break
        page += 1
    return out


def resolve(name_or_id: str) -> str | None:
    """Map a friendly profile name (or an IG handle via config adspower.profiles) to a user_id."""
    profiles = C.get("adspower.profiles", {}) or {}
    key = name_or_id.lstrip("@")
    if key in profiles:            # config maps ig_handle -> user_id
        return profiles[key]
    if name_or_id in profiles.values():
        return name_or_id
    for p in list_profiles():
        if name_or_id in (p["user_id"], p["name"]):
            return p["user_id"]
    # loose name match
    for p in list_profiles():
        if name_or_id.lower() in (p["name"] or "").lower():
            return p["user_id"]
    return None


def start(user_id: str, headless: bool = False) -> dict:
    """Open (or REUSE) the profile's browser. Returns {cdp, selenium, webdriver, user_id, reused}.
    `cdp` = the puppeteer/CDP ws endpoint Playwright connects to. If the profile is already running
    (e.g. the operator left it open after logging in), we connect to that live session instead of
    erroring — so headless scraping/gen works whether the profile is open or not."""
    try:
        act = _get("/api/v1/browser/active", {"user_id": user_id})
        ws = act.get("ws", {}) or {}
        if act.get("status") == "Active" and ws.get("puppeteer"):
            return {"user_id": user_id, "cdp": ws.get("puppeteer"), "selenium": ws.get("selenium"),
                    "webdriver": act.get("webdriver"), "debug_port": act.get("debug_port"), "reused": True}
    except Exception:
        pass
    data = _get("/api/v1/browser/start",
                {"user_id": user_id, "open_tabs": 1, "headless": 1 if headless else 0})
    ws = data.get("ws", {}) or {}
    cdp = ws.get("puppeteer")
    # a profile that is still BOOTING (or was started by a parallel caller a moment ago) can answer with
    # an empty ws — poll /active until the endpoint appears instead of handing back an invalid URL
    for _ in range(10):
        if cdp:
            break
        time.sleep(2)
        try:
            act = _get("/api/v1/browser/active", {"user_id": user_id})
            aws = act.get("ws", {}) or {}
            if act.get("status") == "Active" and aws.get("puppeteer"):
                cdp, ws = aws.get("puppeteer"), aws
        except Exception:
            pass
    return {"user_id": user_id, "cdp": cdp, "selenium": ws.get("selenium"),
            "webdriver": data.get("webdriver"), "debug_port": data.get("debug_port"), "reused": False}


def stop(user_id: str) -> bool:
    _get("/api/v1/browser/stop", {"user_id": user_id})
    return True


def is_active(user_id: str) -> bool:
    try:
        return _get("/api/v1/browser/active", {"user_id": user_id}).get("status") == "Active"
    except Exception:
        return False


if __name__ == "__main__":
    print("AdsPower up:", ping())
    for p in list_profiles():
        print(f"  {p['user_id']}  {p['name']}  [{p['group'] or ''}]")
