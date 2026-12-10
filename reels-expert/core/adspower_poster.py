"""AdsPower poster (owner 2026-10-25: "a publisher for the bonus channels ... log into AdsPower and post manually when there's
no automation, and the Stories for Facebook and Instagram").

For accounts Zernio can't post to (personal Facebook profiles in professional mode; Instagram accounts without a Zernio id),
a queued bonus post (reel_post.bonus_enqueue, route "adspower") is posted in that account's OWN AdsPower profile on this server:
open the profile over CDP, open the composer, attach the file, type the caption, post, screenshot the result.

Safety:
- An account posts for real only after the owner turned it on (state/adspower_poster.json "live"), after a dry run.
  Until then enqueue refuses it, and `--dry` runs everything up to the final click and closes without posting.
- A login, 2FA, checkpoint, CAPTCHA or "suspicious activity" screen stops the post (status needs_operator) - nothing is
  typed into a login form, ever.
- One post at a time, a pause between posts, at most `daily_max` posts per account per day.
Run: python -m core.adspower_poster [--dry ACCOUNT_ID CONTENT_TYPE MEDIA] (the timer runs the queue)."""
from __future__ import annotations

import argparse
import json
import random
import re
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CFG = ROOT / "state" / "adspower_poster.json"
SHOTS = ROOT / "state" / "adspower_poster"
STOP_WORDS = re.compile(r"log in|log into|password|two-factor|2-factor|security check|checkpoint|captcha|confirm (it'?s|that it'?s) you|"
                        r"suspicious|we limit how often|temporarily blocked|your account has been", re.I)
DEFAULT = {"profiles": {"bonus_fa_sa_scarlett_rose_fb1": "k1dsq78p", "facebook_facebook_scarlett_rose_fb2": "k1f0jatp",
                        "facebook_facebook_scarlett_rose_fb3": "k1f0j4it", "fb_2": "k1f0jatp", "fb_3": "k1f0j4it"},
           "live": {}, "daily_max": 6, "gap_seconds": [90, 240], "trials": {}}


def cfg() -> dict:
    try:
        d = json.loads(CFG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    out = {**DEFAULT, **d}
    out["profiles"] = {**DEFAULT["profiles"], **(d.get("profiles") or {})}
    return out


def _save_cfg(d: dict) -> None:
    tmp = CFG.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(CFG)


def _ps():   # postswitch-1123: the one posting switch (pause / Stop all), core/post_switch.py
    try:
        from . import post_switch as PS
    except ImportError:
        import post_switch as PS
    return PS


def profile_for(account_id: str) -> str | None:
    import reel_post as RP
    acct = RP._accounts().get(account_id) or {}
    return str(acct.get("adspower_profile") or cfg()["profiles"].get(account_id) or "") or None


def route_ok(account_id: str, content_type: str, test_id: str | None = None, job_id: str | None = None) -> list[str]:
    """Blockers for an AdsPower post (empty = can be queued)."""
    import reel_post as RP
    acct = RP._accounts().get(account_id)
    out = []
    if not acct:
        return ["account not found"]
    if acct.get("platform") not in ("facebook", "instagram"):
        out.append("the AdsPower poster posts to Facebook and Instagram only")
    if not profile_for(account_id):
        out.append("no AdsPower profile is mapped to this account (Accounts page: adspower_profile)")
    if content_type not in ("story", "spotlight"):
        out.append("content_type is story or spotlight (repost the Reel)")
    if acct.get("platform") == "instagram" and content_type == "story":
        out.append("Instagram Stories can't be posted from a desktop browser: connect the account to Zernio instead")
    if not cfg()["live"].get(account_id):
        out.append("AdsPower posting for this account is waiting for its one-account trial and the owner's go "
                   "(dry run: python -m core.adspower_poster --dry ...)")
    try:   # launch1202 C-PO07 (model-iso-1117): this poster checks the account's model too, like Zernio Reels and carousels
        import model_iso as MI
        _pb = MI.post_problem(account_id, test_id, job_id)
        if _pb and not MI.flag("adspower_post", _pb, account=account_id, test_id=test_id, job_id=job_id):
            out.append("model check: " + _pb)
    except Exception as exc:  # noqa: BLE001  never passes silently
        out.append(f"the model check could not run ({type(exc).__name__})")
    return out


# ---------------- the browser part ----------------

def _stop_screen(page) -> str | None:
    try:
        url = page.url
        text = page.inner_text("body", timeout=5000)[:6000]
    except Exception:
        return None
    if re.search(r"/(login|checkpoint|two_step_verification|recover)", url) or STOP_WORDS.search(text):
        m = STOP_WORDS.search(text)
        return f"stopped on a screen that needs a person ({m.group(0) if m else url[:80]})"
    return None


def _shot(page, request_id: str, name: str) -> str:
    d = SHOTS / re.sub(r"[^A-Za-z0-9_.-]", "_", request_id)
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{name}.png"
    try:
        page.screenshot(path=str(p), full_page=False)
    except Exception:
        pass
    return str(p)


def _dismiss(page) -> None:
    """Close a pop-up that covers the page (notifications prompt, tips); never a confirmation of anything."""
    for name in (r"^Close$", r"^Not now$", r"^OK$"):
        try:
            b = page.get_by_role("button", name=re.compile(name, re.I))
            if b.count() and b.first.is_visible():
                b.first.click(); time.sleep(1.5)
        except Exception:
            pass


def _ai_label(page) -> str:
    """Owner 2026-10-25: "it needs to be off, those are real photos". The composer's "Add AI label" switch stays OFF:
    turned off if Facebook pre-ticks it, never turned on. Returns what happened, for the post record."""
    try:
        sw = page.get_by_role("switch", name=re.compile(r"AI label|AI info|Made with AI", re.I))
        if not sw.count():
            sw = page.get_by_role("checkbox", name=re.compile(r"AI label|AI info|Made with AI", re.I))
        if not sw.count():
            return "no AI label switch on this screen"
        if str(sw.first.get_attribute("aria-checked")).lower() == "true":
            sw.first.click(); time.sleep(1)
            return "was on, turned off"
        return "off"
    except Exception as exc:
        return f"could not set ({type(exc).__name__})"


def _post_facebook(page, kind: str, media: Path, caption: str, request_id: str, dry: bool) -> dict:
    shots = []
    try:
        page.set_viewport_size({"width": 1366, "height": 900})
    except Exception:
        pass
    if kind == "story":
        page.goto("https://www.facebook.com/stories/create", wait_until="domcontentloaded", timeout=60000)
        time.sleep(4)
        if (why := _stop_screen(page)):
            return {"status": "needs_operator", "error": why, "shots": [_shot(page, request_id, "stop")]}
        btn = page.get_by_text(re.compile(r"Create a photo story", re.I))
        if btn.count():
            with page.expect_file_chooser(timeout=20000) as fc:
                btn.first.click()
            fc.value.set_files(str(media))
        else:
            page.locator("input[type=file]").first.set_input_files(str(media))
        time.sleep(8)
        _dismiss(page)
        label = _ai_label(page)
        shots.append(_shot(page, request_id, "story-ready"))
        share = page.get_by_role("button", name=re.compile(r"^Share to story$", re.I))
        if not share.count():
            share = page.get_by_text(re.compile(r"^Share to story$", re.I))
        if not share.count():
            return {"status": "failed", "error": "the Share to story button did not appear", "shots": shots}
        try:
            share.last.wait_for(state="visible", timeout=15000)
        except Exception:
            return {"status": "failed", "error": "Share to story stayed hidden or disabled", "shots": shots}
        if dry:
            disc = page.get_by_text(re.compile(r"^Discard$", re.I))
            if disc.count():
                disc.last.click(); time.sleep(2)
                conf = page.get_by_role("button", name=re.compile(r"^Discard$", re.I))
                if conf.count():
                    conf.last.click()
            return {"status": "dry_run_ok", "shots": shots, "ai_label": label,
                    "note": "everything up to Share to story worked; the draft was discarded and nothing was posted"}
        share.last.click()
        time.sleep(8)
        shots.append(_shot(page, request_id, "story-posted"))
        return {"status": "published", "shots": shots}
    # spotlight = the Reel's video as a post on the profile
    page.goto("https://www.facebook.com/", wait_until="domcontentloaded", timeout=60000)
    time.sleep(4)
    if (why := _stop_screen(page)):
        return {"status": "needs_operator", "error": why, "shots": [_shot(page, request_id, "stop")]}
    _dismiss(page)
    box = page.get_by_role("button", name=re.compile(r"What's on your mind", re.I)).first
    try:
        box.scroll_into_view_if_needed(timeout=10000)
        box.click(timeout=15000)
    except Exception:
        _dismiss(page)
        try:
            box.click(timeout=10000, force=True)
        except Exception as exc:
            return {"status": "failed", "error": f"could not open the composer ({type(exc).__name__})",
                    "shots": [_shot(page, request_id, "composer-failed")]}
    time.sleep(3)
    dialog = page.get_by_role("dialog").last
    pv = dialog.get_by_role("button", name=re.compile(r"Photo.video", re.I))
    if pv.count():
        pv.first.click()
        time.sleep(2)
    try:   # [Coder 2026-11-09] the composer's own button first: the page holds other file inputs, and a file set on one of those goes nowhere
        with page.expect_file_chooser(timeout=15000) as fc:
            page.get_by_text(re.compile(r"Add photos.videos|or drag and drop", re.I)).first.click()
        fc.value.set_files(str(media))
    except Exception:
        inp = dialog.locator("input[type=file]")
        if not inp.count():
            inp = page.locator("input[type=file][accept*=video], input[type=file]")
        if not inp.count():
            return {"status": "failed", "error": "no way to attach the file on this composer", "shots": [_shot(page, request_id, "no-attach")]}
        inp.first.set_input_files(str(media))
    time.sleep(12)
    if page.get_by_text(re.compile(r"^Add photos.videos$", re.I)).count() and not page.locator("video").count():
        return {"status": "failed", "error": "the video did not attach: the composer still shows Add photos or videos", "shots": [_shot(page, request_id, "not-attached")]}
    # wait for the upload to finish (Facebook shows a spinner / progress bar on the media tile), up to 4 minutes
    for _ in range(48):
        if page.get_by_text(re.compile(r"safe to publish|upload complete", re.I)).count():
            break                                   # Facebook's own "Your reel is safe to publish!"
        if page.get_by_role("button", name=re.compile(r"^Post$", re.I), disabled=False).count() \
                and not page.get_by_text(re.compile(r"Uploading\s*\d+\s*%", re.I)).count():
            break                                   # Post is enabled and no "Uploading 95%" on screen: the upload is finished
        if not page.locator("[aria-label*=Uploading i], [aria-valuenow]:not([aria-valuenow='100'])").count() and _ > 6:
            break
        time.sleep(5)
    else:
        return {"status": "failed", "error": "the video was still uploading after 4 minutes", "shots": [_shot(page, request_id, "upload-stuck")]}
    if caption:
        box = page.get_by_role("textbox", name=re.compile(r"Describe your reel|What's on your mind|Say something", re.I))
        if not box.count():
            box = dialog.get_by_role("textbox")
        box.first.click()
        box.first.type(caption, delay=random.randint(25, 60))
    label = _ai_label(page)
    shots.append(_shot(page, request_id, "post-ready"))
    nxt = dialog.get_by_role("button", name=re.compile(r"^Next$", re.I))
    if nxt.count():
        nxt.first.click()
        time.sleep(3)
        label = _ai_label(page) if label == "no AI label switch on this screen" else label
    post = page.get_by_role("button", name=re.compile(r"^Post$", re.I))
    if not post.count():
        return {"status": "failed", "error": "the Post button did not appear", "shots": shots}
    if dry:
        if not page.get_by_role("button", name=re.compile(r"^Post$", re.I), disabled=False).count():
            return {"status": "failed", "error": "the Post button stayed disabled", "shots": shots + [_shot(page, request_id, "post-disabled")]}
        page.keyboard.press("Escape")
        time.sleep(2)
        discard = page.get_by_role("button", name=re.compile(r"Discard|Leave", re.I))
        if discard.count():
            discard.first.click()
        return {"status": "dry_run_ok", "shots": shots, "ai_label": label, "note": "everything up to Post worked; nothing was posted"}
    post.first.click()
    time.sleep(15)
    shots.append(_shot(page, request_id, "post-sent"))
    return {"status": "published", "shots": shots}


def post_one(account_id: str, content_type: str, media_ref: str, caption: str, request_id: str, dry: bool) -> dict:
    import adspower as AD
    import reel_post as RP
    uid = profile_for(account_id)
    if not uid:
        return {"status": "failed", "error": "no AdsPower profile mapped"}
    if media_ref.startswith("/") and not media_ref.startswith("/api/") and Path(media_ref).is_file():
        path, temp = Path(media_ref), False
    else:
        path, temp = RP._local_file(media_ref)
        ext = (re.search(r"\.(png|jpe?g|webp|mp4|mov)(?:$|\?)", media_ref, re.I) or [None, None])[1]
        if temp and ext and not str(path).lower().endswith("." + ext.lower()):   # keep the real file type for the file chooser
            fixed = Path(str(path) + "." + ext.lower()); Path(path).rename(fixed); path = fixed
    pw = browser = None
    try:
        info = AD.start(uid)
        pw = AD.pw_start()
        browser = pw.chromium.connect_over_cdp(info["cdp"])
        ctx = browser.contexts[0] if browser.contexts else browser.new_context()
        page = ctx.new_page()
        try:
            return _post_facebook(page, content_type, Path(path), caption, request_id, dry)
        except Exception as exc:
            return {"status": "failed", "error": f"{type(exc).__name__}: {str(exc)[:240]}", "shots": [_shot(page, request_id, "failed")]}
        finally:
            try:
                page.close()
            except Exception:
                pass
            if not info.get("reused"):
                try:
                    AD.stop(uid)
                except Exception:
                    pass
    except Exception as exc:
        return {"status": "failed", "error": f"{type(exc).__name__}: {str(exc)[:240]}"}
    finally:
        try:
            if pw:
                pw.stop()
        except Exception:
            pass
        if temp:
            Path(path).unlink(missing_ok=True)


def run_queue(limit: int = 1) -> list[dict]:
    """Post the oldest queued AdsPower bonus post(s) (the reels-adspower-post timer, every 5 minutes)."""
    import reel_post as RP
    c = cfg()
    out = []
    d = RP._read()
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    for rec in [p for p in d["posts"] if p.get("kind") == "bonus" and p.get("route") == "adspower" and p.get("status") == "queued"][:limit]:
        if rec.get("scheduled_for") and datetime.fromisoformat(rec["scheduled_for"].replace("Z", "+00:00")) > datetime.now(timezone.utc):
            continue
        h = _ps().held(rec, rec["profile_id"])   # postswitch-1123: paused / Stop all -> stays queued
        if h:
            out.append({"request_id": rec["request_id"], "held": h["held"]})
            continue
        done_today = sum(1 for p in d["posts"] if p.get("route") == "adspower" and p.get("profile_id") == rec["profile_id"]
                         and str(p.get("sent_at") or "").startswith(today) and p.get("status") == "published")
        blockers = route_ok(rec["profile_id"], rec["content_type"], rec.get("test_id") or rec.get("requested_test_id"))
        if blockers or done_today >= c["daily_max"]:
            why = "; ".join(blockers) or f"daily limit {c['daily_max']} reached; posts tomorrow"
            if blockers:
                RP._set_post(rec["request_id"], status="failed", error="not posted: " + why)
            out.append({"request_id": rec["request_id"], "skipped": why})
            continue
        RP._set_post(rec["request_id"], status="posting")
        r = post_one(rec["profile_id"], rec["content_type"], rec.get("media") or "", rec.get("caption") or "", rec["request_id"], dry=False)
        RP._set_post(rec["request_id"], status=r["status"], error=r.get("error"), shots=r.get("shots"), sent_at=RP._now())
        out.append({"request_id": rec["request_id"], **r})
        if r.get("status") == "needs_operator":   # postswitch-1123: 2 accounts within an hour -> the server presses Stop all
            try:
                _ps().note_checkpoint(rec["profile_id"], "adspower")
            except Exception:  # noqa: BLE001  the switch file never breaks the poster
                pass
        time.sleep(random.randint(*c["gap_seconds"]))
    return out


def dry_run(account_id: str, content_type: str, media: str) -> dict:
    """The trial: everything up to the final click, then close. Records the result for the owner."""
    rid = f"dry-{account_id}-{content_type}-{int(time.time())}"
    r = post_one(account_id, content_type, media, "", rid, dry=True)
    c = cfg()
    c.setdefault("trials", {})[f"{account_id}:{content_type}"] = {"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), **r}
    _save_cfg({k: v for k, v in c.items()})
    return r


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", nargs=3, metavar=("ACCOUNT_ID", "CONTENT_TYPE", "MEDIA"))
    a = ap.parse_args()
    print(json.dumps(dry_run(*a.dry) if a.dry else run_queue(), indent=1, default=str))
