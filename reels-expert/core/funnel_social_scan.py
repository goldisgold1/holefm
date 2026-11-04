"""Fast, read-only account snapshots for configured funnel Instagram profiles."""
from __future__ import annotations
import time
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config_loader as C
import insights
import adspower as A


def run(pid: str, prof: dict):
    user_id = A.resolve(prof.get("adspower_profile") or prof.get("ig_handle"))
    if not user_id:
        raise RuntimeError(f"no AdsPower profile for {pid}")
    pw = browser = None
    try:
        pw, browser, page = insights._open(user_id)
        insights._warmup(page)
        account = insights.parse_account(page, timeframe_days=C.get("insights.window_days", 7))
        result = {"handle": "@" + prof.get("ig_handle", "").lstrip("@"), "profile": user_id,
                  "profile_id": pid, "when": time.strftime("%Y-%m-%dT%H:%M:%S"),
                  "window_days": C.get("insights.window_days", 7), "account": account, "reels": [],
                  "us_reach_note": "IG web has no country/age/gender breakdown; follower/non-follower split captured."}
        insights._store(pid, result)
        return account
    finally:
        try:
            if browser: browser.close()
            if pw: pw.stop()
        except Exception:
            pass


if __name__ == "__main__":
    profiles = {p.get("id"): p for p in (C.get("funnels.profiles", []) or [])}
    for pid in ("ig_2", "ig_3"):
        try:
            a = run(pid, profiles[pid])
            print(pid, a.get("views"), a.get("profile_visits"), a.get("interactions"), a.get("total_followers"))
        except Exception as exc:
            print(pid, "ERROR", str(exc)[:160])
