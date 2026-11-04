"""
Kling 3.0 GENERATION lane (NON-motion-control) — core/kling3.py.

The operator's third lane: plain Kling 3.0 video generation that still uses our SAVED ELEMENTS (the paid
avatar identities) and Kling's Multi-Shot feature — no driving video, just element + prompt + start frame.
"Even Kling 3.0 has elements as well, and multishot feature as well."

LIVE-PROBED 2026-07-16 on the real composer (zero-spend). Everything below is validated fact, not guess:
  • URL: https://kling.ai/app/video/new  (the old app.klingai.com scheme redirects to the Explore page)
  • The composer hydrates SLOWLY on the VPS — wait for button.button-pay (up to 90s), not a fixed sleep.
  • Model: VIDEO 3.0 is the default (banner top-left). Verified by text, no click needed.
  • START FRAME REQUIRED FOR ELEMENTS: the element widget (.bind-subject) stays DORMANT (height 0) until
    an image is uploaded via input.el-upload__input — upload wakes it to "Bind elements to enhance
    consistency" (.bind-subject__button). Same widget family as MC, different label (regex covers both).
  • Element pick: SAME dialog as MC (.bind-subject-dialog__search / __item) — search by name, click item,
    then the element_bound() ground-truth gate (thumbnail in the bind region). Probed: day2a bound ✅.
  • Multi-Shot: .storyboard-toggle, ON = class contains --active (STATE-AWARE — a blind label click
    would toggle it OFF when it's already on, which is the default).
  • Prompt: a tiptap ProseMirror contenteditable (NOT a textarea; the page's textareas are feedback boxes).
  • Settings popover (same #setting-collect-placeholder trigger): Mode 720p/1080p/4K, Length 3-15s slider,
    Video Ratio 16:9/1:1/9:16 (DEFAULT 16:9 — reels MUST set 9:16!), Number of Outputs 1-4.
    Summary reads like "1080p · 5s · 16:9 · 1" (different format from MC's "1080p - 1").
  • Same stream rail (.creation-stream-item, VIRTUALIZED — see kling_mc.recover_work_id) + same
    button.button-pay Generate → generate_once / KlingPostSpendError / download_result all reused.

Money rails shared with MC: element registry reuse, post-click-never-raises, kling_mc_submitted history →
collect.collect_kling_mc() pass, prepare-only mode (submit=False) for zero-spend tuning.
"""
from __future__ import annotations
import re
import time
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import config_loader as C
import kling_mc as KMC          # the proven machinery: page, popups, session, stream, download, errors

# the REAL Kling 3.0 composer (probed 2026-07-16); override via config kling.k3.url
K3_URL = C.get("kling.k3.url", "https://kling.ai/app/video/new")


def _goto_k3(page, log=print):
    """Navigate to the 3.0 composer and wait for it to actually hydrate (slow on the CPU-only VPS —
    the SPA shell renders in ~2s but the composer takes 30-60s; a fixed sleep read as 'empty page')."""
    for att in range(2):
        page.goto(K3_URL, wait_until="domcontentloaded", timeout=60000)
        try:
            page.wait_for_function("() => !!document.querySelector('button.button-pay')",
                                   timeout=90000 if att == 0 else 150000)
            break
        except Exception:
            if att:
                raise
            log("  composer slow to hydrate — one fresh reload…")   # transient CPU starvation, seen live
    KMC._sleep(page, 2500)
    KMC.dismiss_popups(page)


def _verify_model_30(page, log=print) -> bool:
    """VIDEO 3.0 is the composer default — VERIFY the banner instead of clicking anything."""
    want = C.get("kling.k3.model_text", "VIDEO 3.0")
    try:
        return bool(page.evaluate(
            "(w) => (document.body.innerText||'').slice(0,3000).includes(w)", want))
    except Exception:
        return False


def _upload_start_frame(page, image: str, log=print) -> bool:
    """Upload the start frame (the avatar / faceswapped identity image). This is ALSO what wakes the
    dormant element widget — .bind-subject__button appearing doubles as the 'upload processed' signal."""
    el = page.query_selector("input.el-upload__input")
    if not el:
        return False
    el.set_input_files(str(image))
    try:
        page.wait_for_function("() => !!document.querySelector('.bind-subject__button')", timeout=90000)
        return True
    except Exception:
        return False


def _attach_element(page, element_name: str, log=print) -> bool:
    """Attach a SAVED element (search-by-name pick — the seamless pre-create architecture; never creates
    here). Retries cover fresh-element search-indexing lag, then a Codex rescue as last resort."""
    def _clear_pick_overlay():
        # the pick dialog's CONTAINER stays in the DOM after choosing an element and (invisibly) eats
        # every later pointer event on the composer — clicks focused BODY, typing went nowhere (live
        # debug 2026-07-16, elementFromPoint = .bind-subject-dialog-container). Escape first; then
        # neutralize with pointer-events:none (CSS-only — never remove a Vue-managed node).
        try:
            page.keyboard.press("Escape")
            KMC._sleep(page, 400)
            page.evaluate("""() => { for (const c of document.querySelectorAll('.bind-subject-dialog-container'))
                c.style.pointerEvents = 'none'; }""")
        except Exception:
            pass

    for att in range(3):
        try:
            if KMC.select_saved_element(page, element_name) and KMC.element_bound(page, element_name):
                _clear_pick_overlay()
                return True
        except Exception:
            pass
        KMC._close_dialogs(page)
        if att < 2:
            log(f"    element '{element_name}' not picked yet — retry {att + 1}/2 in 10s (search indexing?)")
            KMC._sleep(page, 10000)
    if KMC._codex_rescue_click(page, f"open the Elements picker and select the saved element named '{element_name}'", log=log):
        KMC._sleep(page, 2000)
        return KMC.element_bound(page, element_name)
    return False


def _set_multishot(page, on: bool, log=print) -> bool:
    """STATE-AWARE Multi-Shot toggle: .storyboard-toggle, active = '--active' in its class. A blind
    label-click would turn it OFF when it's already on (the default)."""
    try:
        st = page.evaluate("""() => { const t = document.querySelector('.storyboard-toggle');
            return t ? t.className.includes('--active') : null; }""")
        if st is None:
            return KMC._codex_rescue_click(page, f"turn the Multi-Shot toggle {'on' if on else 'off'}", log=log)
        if st == on:
            return True
        box = page.evaluate("""() => { const t = document.querySelector('.storyboard-toggle');
            const r = t.getBoundingClientRect(); return {x: r.x + r.width/2, y: r.y + r.height/2}; }""")
        page.mouse.click(box["x"], box["y"])          # trusted click — Kling ignores synthetic el.click()
        KMC._sleep(page, 800)
        st2 = page.evaluate("""() => { const t = document.querySelector('.storyboard-toggle');
            return t ? t.className.includes('--active') : null; }""")
        return st2 == on
    except Exception:
        return False


def _type_prompt(page, prompt: str, log=print) -> bool:
    """Fill the tiptap ProseMirror prompt (contenteditable — the page's <textarea>s are feedback boxes).
    The page holds several ProseMirror nodes (multishot shot boxes etc.) — target the VISIBLE one in the
    LEFT composer panel via a real mouse click (exactly what the successful live probe did); a blind
    query_selector grabs a hidden node and the keystrokes go nowhere (caught live on the first tune)."""
    sel = C.get("kling.k3.prompt_selector", ".tiptap.ProseMirror")
    try:
        # JS focus, not a pointer click: proven live (a lingering dialog container can still eat clicks,
        # but element.focus() + real keystrokes land regardless — 'hello focus test' verified 2026-07-16)
        ok = page.evaluate("""(s) => {
            const el = [...document.querySelectorAll(s)].find(e => e.offsetParent);
            if (!el) return false;
            el.focus();
            return document.activeElement === el || el.contains(document.activeElement);
        }""", sel)
        if not ok:
            return False
        page.keyboard.press("Control+A")
        page.keyboard.press("Delete")
        page.keyboard.type(prompt)
        KMC._sleep(page, 500)
        got = page.evaluate("""(s) => [...document.querySelectorAll(s)]
            .filter(e => e.offsetParent).map(e => (e.textContent||'').trim()).join(' ')""", sel)
        return prompt[:40].lower() in (got or "").lower()
    except Exception:
        return False


def _summary_text(page) -> str:
    return (page.evaluate(
        """() => { const s = document.querySelector('#setting-collect-placeholder .setting-select')
                       || document.querySelector('#setting-collect-placeholder');
                   return s ? (s.textContent||'').trim() : ''; }""") or "").strip()


def set_settings_k3(page, mode: str = "1080p", ratio: str = "9:16", outputs: str = "1", log=print) -> bool:
    """Verify (and only if needed, force) Mode/Outputs via the settings summary.
    RATIO (probed live 2026-07-16): with a START FRAME uploaded the composer LOCKS the ratio to the
    frame's aspect and drops the Video Ratio option entirely — the summary reads '1080p · 5s · 1' with
    no ratio segment. So: a ratio token in the summary must MATCH `ratio`; NO ratio token = frame-driven
    (the caller separately guards that the start frame is portrait). Length stays on the composer default."""
    try:
        summary = _summary_text(page)

        def _verify(s: str) -> bool:
            if mode not in s:
                return False
            rt = re.search(r"\b(\d+:\d+)\b", s)
            if rt and rt.group(1) != ratio:
                return False
            return bool(re.search(r"[·\-]\s*" + re.escape(outputs) + r"\s*$", s))

        if _verify(summary):
            log(f"    settings already correct: '{summary[:50]}'")
            return True
        # something's off — open the popover and click the needed tabs (trusted mouse clicks)
        trig = page.query_selector("#setting-collect-placeholder .setting-collect-box .setting-select") \
            or page.query_selector("#setting-collect-placeholder")
        if not trig:
            return False
        trig.click()
        KMC._sleep(page, 1500)
        wants = []
        if mode not in summary:
            wants.append(mode)
        rt = re.search(r"\b(\d+:\d+)\b", summary)
        if rt and rt.group(1) != ratio:
            wants.append(ratio)
        if not re.search(r"[·\-]\s*" + re.escape(outputs) + r"\s*$", summary):
            wants.append(outputs)
        for want in wants:
            box = page.evaluate("""(w) => {
                const el = [...document.querySelectorAll('div,span')].reverse().find(e =>
                    e.children.length === 0 && (e.textContent||'').trim() === w && e.offsetParent);
                if (!el) return null;
                const r = el.getBoundingClientRect();
                return {x: r.x + r.width/2, y: r.y + r.height/2};
            }""", want)
            if box:
                page.mouse.click(box["x"], box["y"])
                KMC._sleep(page, 700)
            else:
                log(f"    settings option '{want}' not found in the popover")
        page.keyboard.press("Escape")
        KMC._sleep(page, 800)
        summary = _summary_text(page)
        ok = _verify(summary)
        log(f"    settings summary: '{summary[:50]}' -> {'OK' if ok else 'NOT VERIFIED'}")
        return ok
    except Exception as e:
        log(f"    settings failed: {str(e)[:80]}")
        return False


def run_kling3(prompt: str, element: str | None = None, avatar: str | None = None,
               image: str | None = None, multishot: bool = False, submit: bool = True,
               shot_dir: str | None = None, concurrent: bool = False, gen_lock=None,
               workid_timeout_ms: int = 300000, log=print) -> dict:
    """Generate on plain Kling 3.0 with a saved ELEMENT (+ start frame + Multi-Shot).
    Same contract as run_motion_control: returns {ok, work_id, element}; download via
    kling_mc.download_result(work_id, out) — or leave it to collect.collect_kling_mc().
    submit=False = prepare-only (zero spend).
    `avatar` resolves the element AND the start-frame image from the registry (reuse = free).
    NOTE: an element REQUIRES a start-frame image (the element widget is dormant until one is uploaded)."""
    import state as S
    if avatar and not element:
        reg = S.element_for(avatar) or {}
        element = reg.get("element_name") or None
        if element:
            log(f"  registry: avatar '{avatar}' -> element '{element}'")
        if not image:
            image = reg.get("identity_img") or None
    if element and not image:
        # try the element's own registry entry for its identity image
        for aid, e in (S.get_elements().get("avatars", {}) or {}).items():
            if e.get("element_name") == element and e.get("identity_img"):
                image = e["identity_img"]
                log(f"  registry: element '{element}' -> start frame '{image}'")
                break
    if element and not image:
        raise RuntimeError("kling3: an element needs a start-frame image (registry has no identity_img) — pass image=")
    close, page = KMC._kling_page(concurrent=concurrent)

    def _shot(tag):
        if not shot_dir:
            return
        try:
            Path(shot_dir).mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(Path(shot_dir) / f"{tag}.png"), full_page=False)
            log(f"    [shot] {tag}")
        except Exception:
            pass

    try:
        log("  open Kling 3.0 composer…")
        _goto_k3(page, log=log)
        _shot("k3_1_page")
        if not _verify_model_30(page, log=log):
            raise RuntimeError("VIDEO 3.0 banner not found on the composer (pre-spend — safe)")
        if image:
            # PORTRAIT GUARD (probed live): with a start frame the composer LOCKS the output ratio to the
            # frame's aspect (the Video Ratio setting disappears). A landscape frame = a landscape reel,
            # unfixable after the paid click — so refuse it here, pre-spend.
            try:
                from PIL import Image as _Img
                w, h = _Img.open(image).size
                if w >= h:
                    raise RuntimeError(f"start frame {image} is landscape ({w}x{h}) — the reel would NOT "
                                       "be 9:16 (ratio locks to the frame). Use a portrait image.")
            except RuntimeError:
                raise
            except Exception:
                pass                                   # no PIL / unreadable → let the flow continue
            log(f"  start frame: {image}")
            if not _upload_start_frame(page, image, log=log):
                raise RuntimeError("start-frame upload did not process (pre-spend — safe)")
        if element:
            log(f"  attach element '{element}'…")
            if not _attach_element(page, element, log=log):
                raise RuntimeError(f"could not attach element '{element}' (pre-spend — safe)")
            log("  element gate: BOUND ✅")
        log("  Multi-Shot…" if multishot else "  Multi-Shot off…")
        if not _set_multishot(page, multishot, log=log):
            log("  ⚠ Multi-Shot state not verified — check the shot")
        log("  prompt…")
        if not _type_prompt(page, prompt, log=log):
            raise RuntimeError("prompt not typed into the composer (pre-spend — safe)")
        KMC._close_dialogs(page)
        ok_set = set_settings_k3(page, log=log)
        if not ok_set:
            KMC._close_dialogs(page)
            ok_set = set_settings_k3(page, log=log)
        if not ok_set:
            if submit:
                raise RuntimeError("1080p/9:16/1-output settings not verified — aborting BEFORE the paid Generate")
            log("  ⚠ prepare-only: settings not verified")
        _shot("k3_2_ready")
        if not submit:
            log("  PREPARE-ONLY: element + prompt + settings staged — NOT clicking Generate (no spend)")
            return {"ok": True, "work_id": None, "element": element, "prepared": True}
        # paid click + capture on the SHARED stream — same lock discipline as MC
        import contextlib
        _lk = gen_lock if gen_lock is not None else contextlib.nullcontext()
        with _lk:
            KMC._wait_stream_hydrated(page)
            before_ids = set(page.evaluate(
                "() => [...document.querySelectorAll('.item-container[data-work-id]')].map(e=>e.getAttribute('data-work-id'))"))
            res = {"clicked": False}
            try:
                res = KMC.generate_once(page)
                if res.get("clicked") and not res.get("work_id") and not res.get("flagged"):
                    wid = KMC.recover_work_id(page, before_ids, workid_timeout_ms, log=log)
                    if wid:
                        res["work_id"] = wid
                        log(f"  recovered work_id={wid} (reload-poll)")
                    else:
                        log("  work_id not attached — collect pass resolves")
            except Exception as e:
                if res.get("clicked"):
                    raise KMC.KlingPostSpendError(f"k3 post-click failure: {str(e)[:120]}",
                                                  work_id=res.get("work_id"), element=element)
                raise
        res["element"] = element
        # persist the submission so the collector can always find it (same rail as MC)
        if res.get("clicked") and not res.get("flagged"):
            try:
                S.append_history({"type": "kling_mc_submitted", "lane": "kling3", "work_id": res.get("work_id"),
                                  "element": element, "when": time.strftime("%Y-%m-%dT%H:%M:%S")})
            except Exception:
                pass
        log(f"  k3 submitted: work_id={res.get('work_id')} ok={res.get('ok')}"
            + (f" FLAGGED: {res['flagged']}" if res.get("flagged") else ""))
        return res
    finally:
        try:
            close()
        except Exception:
            pass


if __name__ == "__main__":
    print("kling3 lane loaded. run_kling3(prompt, avatar='av1', multishot=True, submit=False, shot_dir='outputs/k3_test')")
    print("First run MUST be submit=False (prepare-only) to tune the k3 selectors — zero spend.")
