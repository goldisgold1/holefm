"""
Kling Motion Control (core/kling_mc.py) — ported from the Hole AI legacy (main.js, 9,735 lines) onto our
Playwright + AdsPower stack. Full port spec: methods/01_motion_control/HOLEAI_PORT_SPEC.md.

Kling MC + facial-element creation are WEB-UI ONLY (the CLI/MCP has no such tool — see config kling._mcp_finding).
So this drives the Kling web app in the AdsPower 'Kling-gen' profile over CDP (same pattern as funnel_scan).

Flow (runMotionControl):
  connect AdsPower Kling page -> goto video-motion-control/new -> verify auth (dismiss 'Welcome to Kling AI')
  -> upload DRIVING VIDEO (.mp4) + FIRST-FRAME image (.jpg) -> wait bind panel
  -> ELEMENT: reuse saved-by-name  OR  create fresh (front ref -> AI Multi-Shot -> pick best row -> Confirm
     -> DELETE the rear pic Kling added -> upload TEETH as the new last ref -> verify AUTO unlock -> name -> Generate)
  -> bind element -> settings '1080p · 1' -> Generate ONCE (button.button-pay) -> confirm new data-work-id
  -> [later] download the finished card WITHOUT watermark (Video/MP4).

Selectors are VERBATIM from the legacy (Kling web = Element-UI). All the JS DOM checks port 1:1 via page.evaluate.
Every gen call SPENDS Kling membership credits. Needs the Kling-gen AdsPower profile logged into kling.ai once.
"""
from __future__ import annotations
import time, re, secrets, os
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config_loader as C

MC_URL = "https://kling.ai/app/video-motion-control/new"
ROOT = Path(__file__).resolve().parent.parent


# ---------------- browser (AdsPower CDP) ----------------
def _kling_page(concurrent: bool = False):
    """(closer, page) on the AdsPower 'Kling-gen' profile, on the Motion Control page. Mirrors
    funnel_scan._adspower_page (start/reuse profile -> connect_over_cdp -> wide viewport).
    concurrent=True: open an ADDITIONAL tab on the SAME profile and have the closer close ONLY this tab
    (never a sibling job's) — lets 2-3 Motion Control jobs run in parallel tabs (the kling_mc lane cap)."""
    import adspower as A
    import funnel_scan as FS
    uid = A.resolve(C.get("kling.adspower_profile", "")) or C.get("kling.adspower_profile", "")
    if not uid:
        raise RuntimeError("kling.adspower_profile not set")
    close, page = FS._adspower_page(uid, close_all=not concurrent)
    # ALWAYS load a fresh Motion Control page — a reload clears any leftover create/bind dialog or half-made
    # element from a prior run (state pollution otherwise breaks back-to-back jobs). Wrap the goto: if it times
    # out (60s domcontentloaded — plausible on the CPU-only VPS), CLOSE the tab/CDP/pw before re-raising, else
    # the caller never received `close` and its finally can't clean up → leaked tab piles up on the profile.
    try:
        page.goto(MC_URL, wait_until="domcontentloaded", timeout=60000)
        _sleep(page, 300)      # speed: verify_session/upload_inputs event-wait on the real render signals
    except Exception:
        try:
            close()
        except Exception:
            pass
        raise
    return close, page


def _sleep(page, ms):
    page.wait_for_timeout(ms)


def _codex_rescue_click(page, goal: str, log=print) -> bool:
    """RESCUE BRAIN: when a hardcoded selector step fails, screenshot the page + enumerate its visible
    clickable elements and let Codex decide which one to click for `goal`. Turns a hard 'not found' failure
    into a self-heal (and adapts if Kling moves its UI). Config-gated (`kling.motion_control.codex_rescue`);
    fully graceful — any problem (Codex unavailable, not authenticated, nothing matched) returns False so the
    caller falls back to its normal error path. Never raises."""
    if not C.get("kling.motion_control.codex_rescue", True):
        return False
    try:
        import tempfile
        sys.path.insert(0, str(ROOT / "clients"))
        import codex_client as CQC
        els = page.evaluate(r"""() => {
          const vis=e=>{const r=e.getBoundingClientRect();const s=getComputedStyle(e);
            return r.width>3&&r.height>3&&s.display!=='none'&&s.visibility!=='hidden'&&r.bottom>0&&r.top<innerHeight;};
          const sel='button,[role=button],a,.el-tooltip__trigger,.subject-create-complete-btn,[class*=btn],[class*=button]';
          const nodes=[...document.querySelectorAll(sel)].filter(vis);
          const out=[]; nodes.slice(0,60).forEach((n,i)=>{ n.setAttribute('data-codex-idx', String(i));
            const r=n.getBoundingClientRect();
            out.push({idx:i, tag:n.tagName, text:(n.textContent||'').replace(/\s+/g,' ').trim().slice(0,40),
                      x:Math.round(r.x+r.width/2), y:Math.round(r.y+r.height/2)}); });
          return out; }""")
        if not els:
            return False

        def _click_idx(idx, how):
            el = page.query_selector('[data-codex-idx="%d"]' % idx)
            if not el:
                return False
            log(f"    codex-rescue ({how}) clicking #{idx} '{next((e['text'] for e in els if e['idx']==idx), '')[:30]}'")
            try:
                el.scroll_into_view_if_needed(timeout=3000)
            except Exception:
                pass
            el.click(timeout=5000)
            _sleep(page, 1200)
            return True

        # 1) TEXT MATCH first (fast + reliable): the real rescue targets are LABELLED buttons quoted in `goal`
        #    ("AI Multi-Shot", "Create Element", ...). If a visible clickable element's own text matches that
        #    label, click it — this recovers the common "the hardcoded selector missed it but the labelled button
        #    is right there under a different class" case, with no model call and no visual-pick ambiguity.
        m = re.search(r"'([^']+)'", goal)
        if m:
            label = re.sub(r"\s+", " ", m.group(1)).strip().lower()
            def _norm(s):
                return re.sub(r"\s+", " ", s or "").strip().lower()
            # prefer the MOST SPECIFIC (shortest-text) element that contains the label — otherwise a big parent
            # container whose concatenated textContent happens to include the label wins (stress test caught this:
            # "Image Generation" matched the whole nav bar instead of the tab). Leaf beats container.
            contains = [e for e in els if label and label in _norm(e.get("text"))]
            hit = min(contains, key=lambda e: len(_norm(e.get("text")))) if contains else None
            if not hit:                        # or a (short) element text fully inside the label
                inside = [e for e in els if len(_norm(e.get("text"))) > 3 and _norm(e.get("text")) in label]
                hit = max(inside, key=lambda e: len(_norm(e.get("text")))) if inside else None
            if hit and _click_idx(hit["idx"], "text-match"):
                return True

        # 2) FALLBACK: let Codex inspect the screenshot and element list. Skip when QC is off.
        #    (no token / disabled) — the tokenless text-match above already ran; don't waste a doomed model call.
        if str(C.get("kling.motion_control.qc_engine", "cli")).lower() in ("off", "none", "row0", "0"):
            return False
        shot = str(Path(tempfile.mkdtemp(prefix="rescue_")) / "page.png")
        page.screenshot(path=shot)
        idx = CQC.pick_element(shot, els, goal, engine=C.get("kling.motion_control.qc_engine", "cli"),
                               model=C.get("kling.motion_control.qc_model", None))
        if idx is None or idx < 0:
            log(f"    codex-rescue: nothing matched '{goal[:50]}'")
            return False
        return _click_idx(idx, "codex-vision")
    except Exception as e:
        log(f"    codex-rescue unavailable ({str(e)[:70]})")
        return False


# ---------------- auth / popups ----------------
def dismiss_popups(page, passes: int = 4):
    """Close the false 'Welcome to Kling AI' login popup (verbatim legacy close chain)."""
    js = r"""() => {
      const body = document.body ? document.body.innerText : '';
      if (!/Welcome to Kling AI/i.test(body)) return 'no_popup';
      // preferred: the exact close icon
      const closeIcon = [...document.querySelectorAll('.back-icon.right')]
        .find(el => el.querySelector('use[href="#icon-close"],use[xlink\\:href="#icon-close"]'));
      if (closeIcon) { closeIcon.click(); return 'closed_icon'; }
      // fallback: elementFromPoint top-right
      for (const [x,y] of [[innerWidth-30,118],[innerWidth-30,90],[innerWidth-45,120]]) {
        const el = document.elementFromPoint(x,y);
        const btn = el && el.closest('button,[role="button"]');
        if (btn) { btn.click(); return 'closed_point'; }
      }
      return 'popup_stuck';
    }"""
    for _ in range(passes):
        r = page.evaluate(js)
        if r in ("no_popup", "closed_icon", "closed_point"):
            if r == "no_popup":
                return True
        _sleep(page, 500)
    return not page.evaluate("() => /Welcome to Kling AI/i.test(document.body ? document.body.innerText : '')")


_SESSION_VERIFIED = [False]     # speed: verify the login ONCE per process — a human doesn't re-log-in per reel.
                                # AdsPower persists the cookies; if the session ever drops mid-batch, the upload/
                                # bind steps fail loudly PRE-SPEND, so skipping the re-verify risks no money.


def verify_session(page, attempts: int = 3) -> bool:
    """True when authenticated: needsLogin ABSENT + welcome ABSENT + Motion-Control marker PRESENT.
    Waits for the SPA to actually render first — evaluating too early reads a blank body and reports a
    false 'not logged in' (caught live in the 2026-07-12 stress test)."""
    if _SESSION_VERIFIED[0]:
        dismiss_popups(page, passes=1)
        return True
    try:
        page.wait_for_selector(".video-motion-control, .user-profile.need-login", timeout=20000)
    except Exception:
        pass                                        # fall through to the attempt loop either way
    for i in range(attempts):
        dismiss_popups(page)
        state = page.evaluate(r"""() => ({
          needsLogin: !!document.querySelector('.user-profile.need-login'),
          welcome: /Welcome to Kling AI/i.test(document.body ? document.body.innerText : ''),
          hasMC: !!document.querySelector('.video-motion-control') || /Motion Control/i.test(document.body ? document.body.innerText : '')
        })""")
        if not state["needsLogin"] and not state["welcome"] and state["hasMC"]:
            _SESSION_VERIFIED[0] = True
            return True
        if state["needsLogin"]:
            page.evaluate("() => { const l=document.querySelector('.user-profile.need-login .user-profile-link, .user-profile.need-login'); if(l) l.click(); }")
            _sleep(page, 1200); dismiss_popups(page); _sleep(page, 1200)
        if i < attempts - 1:
            try:
                page.reload(wait_until="domcontentloaded", timeout=60000)
            except Exception:
                pass
            _sleep(page, 1200)
    return False


# ---------------- upload driving video + first frame ----------------
def upload_inputs(page, source_video: str, first_image: str, timeout_ms: int = 180000):
    """Upload the DRIVING VIDEO (.mp4 input) + FIRST-FRAME image (.jpg input); wait until both processed
    and the bind panel is ready."""
    page.bring_to_front()
    dismiss_popups(page)
    vid = page.query_selector('input.el-upload__input[type="file"][accept*=".mp4"]')
    img = page.query_selector('input.el-upload__input[type="file"][accept*=".jpg"]')
    if not vid or not img:
        # poll up to 60s for both inputs
        page.wait_for_function(
            """() => document.querySelector('input.el-upload__input[type="file"][accept*=".mp4"]') && document.querySelector('input.el-upload__input[type="file"][accept*=".jpg"]')""",
            timeout=60000)
        vid = page.query_selector('input.el-upload__input[type="file"][accept*=".mp4"]')
        img = page.query_selector('input.el-upload__input[type="file"][accept*=".jpg"]')
    for _try in range(3):
        try:
            vid.set_input_files(source_video); break
        except Exception:
            _sleep(page, 1500)
    _sleep(page, 400)          # speed: the two inputs are independent — no reason to wait 2.5s between them
    for _try in range(3):
        try:
            img.set_input_files(first_image); break
        except Exception:
            _sleep(page, 1500)
    # Readiness = the bind panel is rendered + visible. The '.bind-subject__button' appears ONLY after BOTH
    # uploads have processed (verified live 2026-07-11), so it is the reliable signal. Do NOT gate on a broad
    # '.uploading/.el-loading-mask/.is-loading' check — some such element is ALWAYS present on this page and
    # the gate would never clear (the original 120s-timeout bug).
    page.wait_for_function(
        """() => {
          const b = document.querySelector('.bind-subject__button');
          if (!b) return false;
          const r = b.getBoundingClientRect();
          return r.width > 2 && r.height > 2;
        }""", timeout=timeout_ms)
    _sleep(page, 400)          # speed: the bind button IS the processed signal; no long settle needed


# ---------------- element creation (AUTO + teeth + delete-last) ----------------
def _click_by_text(page, selector: str, text_re: str, timeout_ms: int = 15000) -> bool:
    """Poll for a VISIBLE element matching selector whose text matches text_re, then click it with a TRUSTED
    Playwright mouse event (real mousedown/up). A synthetic el.click() inside page.evaluate is NOT trusted and
    some Kling Element-Plus tiles (e.g. the 'Create Element' tile) ignore it — verified live 2026-07-11."""
    rx = re.compile(text_re, re.I)
    deadline = time.time() + timeout_ms / 1000
    while time.time() < deadline:
        loc = page.locator(selector)
        try:
            n = loc.count()
        except Exception:
            n = 0
        for i in range(n):
            el = loc.nth(i)
            try:
                if not el.is_visible():
                    continue
                if rx.search(el.text_content(timeout=1000) or ""):
                    el.scroll_into_view_if_needed(timeout=2000)
                    el.click(timeout=3000)
                    return True
            except Exception:
                continue
        _sleep(page, 350)
    return False


def _choose_files(page, path: str, trigger_selector: str, trigger_text: str, timeout_ms: int = 12000):
    """Give a file to a Kling el-upload trigger WITHOUT the native OS file-open dialog appearing. Clicking an
    el-upload button normally pops the OS picker (blocks the automation + is disruptive on the operator's
    screen). page.expect_file_chooser() makes Playwright intercept the chooser at the CDP level, so the OS
    dialog is never shown — we click the trigger and hand it the file programmatically."""
    with page.expect_file_chooser(timeout=timeout_ms) as fc:
        if not _click_by_text(page, trigger_selector, trigger_text):
            raise RuntimeError(f"Kling upload trigger not found: {trigger_text}")
    fc.value.set_files(path)


def _element_terms_gate(page) -> str:
    """Detect Kling's 'Video Element Feature Usage Guidelines' consent dialog (shown on first use of the
    facial-element feature). Returns 'none' (absent), 'accepted' (opted-in + clicked Accept), or 'blocked'
    (present but operator has NOT opted in). Accepting terms is explicit-permission-only, so the default is
    to block, not click."""
    present = page.evaluate(r"""() => [...document.querySelectorAll('.el-dialog')]
        .some(d => /Video Element Feature Usage Guidelines/i.test(d.textContent||''))""")
    if not present:
        return "none"
    if not C.get("kling.motion_control.accept_element_terms", False):
        return "blocked"
    _click_by_text(page, ".el-dialog .generic-button.critical, .el-dialog button, .el-dialog [role=button]",
                   r"^\s*Accept\s*$", timeout_ms=8000)
    _sleep(page, 2000)
    return "accepted"


def _pick_best_row(page, original_ref: str, log=print) -> int:
    """Operator rule: 'select the best row'. Identity-QC each AI Multi-Shot row against the ORIGINAL reference
    (the pic we uploaded to generate the multi-shots) and return the best-matching row index (0-based).
    Screenshots each row and asks Codex which row's face most faithfully matches her identity. If a
    face-embedding backend is installed it is used first (objective); otherwise Codex vision; else row 0."""
    import tempfile
    rows = page.query_selector_all('.subject-create-complete-right .complete-box .complete-item')
    if not rows:
        return 0
    tdir = Path(tempfile.mkdtemp(prefix="klingrows_"))
    shots = []
    for i, r in enumerate(rows):
        fp = tdir / f"row_{i}.png"
        try:
            r.scroll_into_view_if_needed(timeout=2000)
            r.screenshot(path=str(fp))
            shots.append((i, fp))
        except Exception:
            pass
    if len(shots) <= 1:
        return shots[0][0] if shots else 0
    # qc_engine 'off' → skip visual QC entirely and use row 0 (Kling's first row is consistently good — every
    # delivered reel used row 0 or an equivalent pick). No Codex call, no wasted latency, no token needed.
    if str(C.get("kling.motion_control.qc_engine", "cli")).lower() in ("off", "none", "row0", "0"):
        log("    identity-QC off (config) — using row 0")
        return shots[0][0]
    # 1) objective face-embedding score, if a backend is available
    try:
        import identity_qc as IQC
        if IQC._load_backend()[0]:
            scored = []
            for i, fp in shots:
                res = IQC.check(str(fp), str(Path(original_ref).parent), threshold=0.0)
                scored.append((res.get("score") or 0.0, i))
            best = max(scored)[1]
            log(f"    identity-QC (embedding) picked row {best}  scores={[round(s,3) for s,_ in scored]}")
            return best
    except Exception:
        pass
    # 2) Codex vision. It returns a bare number so the old Gemini JSON parse failure cannot fail-open.
    #    `qc_engine='cli'` uses the authenticated local `codex exec` session. On a VPS without Codex,
    #    this block fails gracefully to row 0; install/authenticate Codex there to enable subjective QC.
    try:
        sys.path.insert(0, str(ROOT / "clients"))
        import codex_client as CQC
        engine = C.get("kling.motion_control.qc_engine", "cli")
        cand_order = [i for i, _ in shots]                       # shots[k] -> row index i
        best_k = CQC.pick_row(original_ref, [str(fp) for _, fp in shots],
                              engine=engine, model=C.get("kling.motion_control.qc_model", None))
        idx = cand_order[max(0, min(best_k, len(cand_order) - 1))]
        log(f"    identity-QC (Codex {engine}) picked row {idx} (candidate {best_k + 1} of {len(shots)})")
        return idx
    except Exception as e:
        log(f"    identity-QC (Codex) unavailable ({str(e)[:80]}); defaulting to row 0")
        return 0


ELEMENTS_URL = C.get("kling.elements_url", "https://kling.ai/app/user-assets/principal/elements")


def create_element(page, front_ref: str, teeth: str, name: str, pick_row=None, log=print, spent=None) -> str:
    """Create a FRESH Kling facial element with the operator AUTO + teeth workflow — opened from the MC
    COMPOSER's bind dialog. Returns the element name. (Kept for compatibility; the SEAMLESS path is
    precreate_element on the dedicated assets page — same flow, simpler surface.)"""
    if not teeth or not Path(teeth).exists():
        raise RuntimeError("A valid Teeth / Smile Reference is required before Kling Auto.")
    dismiss_popups(page)
    # 1) open Create Element dialog (composer route)
    if not _click_by_text(page, ".bind-subject__button", r"Bind Facial Element To Enhance Consistency"):
        if not _codex_rescue_click(page, "click the 'Bind Facial Element To Enhance Consistency' button", log):
            raise RuntimeError("Kling 'Bind Facial Element' button not found")
    if not _click_by_text(page, ".bind-subject-dialog__item--create", r"Create Element"):
        if not _codex_rescue_click(page, "click the 'Create Element' tile/option in the bind dialog", log):
            raise RuntimeError("Kling 'Create Element' tile not found")
    _sleep(page, 1500)
    return _create_element_flow(page, front_ref, teeth, name, pick_row=pick_row, log=log, spent=spent)


def _open_create_dialog_assets(page, log=print) -> bool:
    """Open the Create Element dialog from the DEDICATED assets page (operator's architecture — the
    Hole-AI-legacy-style pre-create, but on kling.ai's own elements gallery). Returns True when the
    dialog (Enter Name + upload area) is open."""
    page.goto(ELEMENTS_URL, wait_until="domcontentloaded", timeout=60000)
    dismiss_popups(page)
    # the gallery is an SPA that hydrates SLOWLY on the VPS (blank black page for 10-60s) — wait for the
    # create tile or a real element-name text node before touching anything (probed live 2026-07-16)
    try:
        page.wait_for_function(
            """() => document.querySelector('.special-block, .upload-tile')
                  || [...document.querySelectorAll('*')].some(e => e.children.length===0
                     && /-[0-9a-f]{6}-[0-9a-f]{6}/.test((e.textContent||'').trim().slice(0,40)))""",
            timeout=120000)
    except Exception:
        log("  (elements gallery slow to render — trying anyway)")
    _sleep(page, 800)
    # the create tile = '.special-block'/'.upload-tile' at the grid head (probed live). TRUSTED mouse
    # click only — Kling ignores synthetic el.click(); the old evaluate-click reported success, silently
    # did nothing, and skipped the Codex rescue (the exact failure of the first live pre-create run).
    box = page.evaluate("""() => { const el = document.querySelector('.special-block, .upload-tile');
        if (!el || !el.offsetParent) return null;
        const r = el.getBoundingClientRect(); return {x: r.x + r.width/2, y: r.y + r.height/2}; }""")
    if box:
        page.mouse.click(box["x"], box["y"])
    elif not _codex_rescue_click(page, "click the '+' tile (Create Element) at the start of the elements gallery grid", log):
        return False
    _sleep(page, 1200)
    try:
        page.wait_for_function(
            """() => document.querySelector('input.el-input__inner[placeholder="Enter Name"]')""", timeout=12000)
        return True
    except Exception:
        return False


def precheck_avatar(front_ref: str, log=print) -> dict:
    """PRE-FLIGHT gate (pre-spend, no credits): confirm the avatar image can become a MOTION-CONTROL-usable
    FACIAL element BEFORE paying for a multishot. Kling only makes a facial element from a clear, roughly
    front-facing single-face portrait; a video frame / off-angle / tiny face degrades to a general element
    MC can't use (the day3c waste, which happens DAILY with new avatars). Codex-vision verdict, matching
    the qc_engine. Config kling.motion_control.avatar_precheck (default True) — set False to skip.
    Returns {ok, verdict, reason}. Never raises (a gate that errors must not block the run — fail open)."""
    if not C.get("kling.motion_control.avatar_precheck", True):
        return {"ok": True, "verdict": "SKIPPED", "reason": "precheck disabled"}
    try:
        sys.path.insert(0, str(ROOT / "clients"))
        import codex_client as CQC
        v = CQC.face_suitability(str(front_ref), engine=C.get("kling.motion_control.qc_engine", "cli"),
                                 model=C.get("kling.motion_control.qc_model", None))
        log(f"    avatar precheck: {v.get('verdict')} — {v.get('reason','')}")
        return v
    except Exception as e:
        log(f"    avatar precheck unavailable ({str(e)[:70]}) — proceeding without it")
        return {"ok": True, "verdict": "UNCHECKED", "reason": str(e)[:80]}


def precreate_element(front_ref: str, teeth: str, name: str, log=print, register_as: str | None = None,
                      require_facial: bool = True) -> str:
    """THE SEAMLESS ELEMENT PATH (operator's design): create the element on the dedicated assets page —
    same multishot + Codex-QC row pick + teeth + AUTO flow — then VERIFY it in the gallery grid and
    persist it to the registry. Serial (creation lock). Generation then only ever search-picks by name.
    Returns the element name.
    require_facial=True (default): PRE-CHECK the avatar is a usable front-facing portrait and REFUSE
    (pre-spend) if not — so a bad image never burns a multishot on an MC-unusable element. Pass False to
    create anyway (e.g. deliberately for the Kling 3.0 lane, which accepts any element type)."""
    if not teeth or not Path(teeth).exists():
        raise RuntimeError("A valid Teeth / Smile Reference is required before Kling Auto.")
    if require_facial:
        chk = precheck_avatar(front_ref, log=log)
        if not chk.get("ok") and chk.get("verdict") == "UNSUITABLE":
            raise RuntimeError(
                f"avatar '{front_ref}' is not a usable front-facing portrait for a Motion-Control facial "
                f"element ({chk.get('reason','')}). Use a clear frontal headshot, or create it for the "
                f"Kling 3.0 lane (require_facial=False). NOT spending a multishot on it. (pre-spend — safe)")
    with _CREATE_LOCK:
        close, page = _kling_page()
        try:
            # PRE-SPEND retry: a transient dialog/upload/AI-Multi-Shot miss on the starved box should reload
            # and retry — but ONLY while nothing was paid. spent[0] flips True the instant the AI Multi-Shot
            # click fires; any failure after that re-raises immediately (never re-pay a multishot).
            spent = [False]
            elem = None
            last = None
            for attempt in range(1, 4):
                try:
                    log(f"  pre-create element '{name}' on the assets page… (attempt {attempt}/3)")
                    if not _open_create_dialog_assets(page, log=log):
                        raise RuntimeError("assets-page Create Element dialog did not open (pre-spend — safe)")
                    elem = _create_element_flow(page, front_ref, teeth, name, log=log, spent=spent)
                    break
                except Exception as e:
                    last = e
                    if spent[0]:
                        raise                      # POST-spend — never retry (would double-pay)
                    if attempt >= 3:
                        raise
                    log(f"    pre-spend miss ({str(e)[:70]}) — reload + retry")
                    try:
                        page.goto(ELEMENTS_URL, wait_until="domcontentloaded", timeout=60000)
                        _sleep(page, 2500)
                    except Exception:
                        pass
            # GALLERY VERIFY (deterministic): the new element must appear in the grid by name
            try:
                page.goto(ELEMENTS_URL, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_function(
                    """(nm) => [...document.querySelectorAll('*')].some(e => e.children.length===0
                          && (e.textContent||'').trim() === nm)""", arg=elem, timeout=90000)
                log(f"  gallery-verified: {elem} ✅")
            except Exception:
                log(f"  ⚠ '{elem}' not yet visible in the gallery (may still be indexing) — registered anyway")
            try:
                import state as _S, time as _t
                _S.register_element(register_as or name, elem, _t.strftime("%Y-%m-%dT%H:%M:%S"),
                                    identity_img=str(front_ref), teeth_ref=str(teeth))
                log(f"  registered: {register_as or name} -> {elem}")
            except Exception as _re:
                log(f"  (registry persist failed: {str(_re)[:60]})")
            return elem
        finally:
            try:
                close()
            except Exception:
                pass


def ensure_elements(avatars: list, teeth: str, log=print) -> dict:
    """Phase-0 for any batch: make sure every (avatar_id, image) has a registered element — pre-create the
    missing ones SERIALLY on the assets page. Returns {avatar_id: element_name}. Generation after this is
    pure reuse (the fast, proven path)."""
    import state as _S
    out = {}
    for aid, img in avatars:
        reg = (_S.element_for(aid) or {}).get("element_name")
        if reg:
            out[aid] = reg
            log(f"  element ready (registry): {aid} -> {reg}")
            continue
        out[aid] = precreate_element(img, teeth, aid, log=log, register_as=aid)
    return out


def _set_element_tag(page, tag: str = "Characters", log=print) -> bool:
    """Set the Create-Element 'Tag' dropdown (defaults to 'Items' = a non-facial OBJECT). 'Characters'
    makes it a FACIAL element usable in Motion Control. Trusted mouse clicks (Kling ignores synthetic
    el.click()); options render in a body-level el-select popper. Best-effort + verified — a wrong tag
    silently produces an MC-invisible element, so we CHECK the trigger shows the tag afterward."""
    try:
        # already set?
        cur = page.evaluate("""() => { const lab = [...document.querySelectorAll('*')].find(e =>
            e.children.length===0 && (e.textContent||'').trim()==='Tag');
            if (!lab) return ''; const box = lab.parentElement;
            const t = box.querySelector('.el-select, [class*=select]'); return t ? (t.textContent||'').trim() : ''; }""")
        if tag.lower() in (cur or "").lower():
            return True
        box = page.evaluate("""() => { const lab = [...document.querySelectorAll('*')].find(e =>
            e.children.length===0 && (e.textContent||'').trim()==='Tag');
            if (!lab) return null; const p = lab.parentElement;
            const sel = p.querySelector('.el-select, [class*=select]') || p.nextElementSibling;
            const t = (sel && sel.querySelector('.el-input, input, .el-select__wrapper')) || sel;
            if (!t) return null; const r = t.getBoundingClientRect();
            return {x: r.x + r.width/2, y: r.y + r.height/2}; }""")
        if not box:
            log("    ⚠ Tag dropdown not found — element may default to non-facial 'Items'")
            return False
        page.mouse.click(box["x"], box["y"])
        _sleep(page, 1000)
        opt = page.evaluate("""(tag) => { const o = [...document.querySelectorAll('.el-select-dropdown__item, [role=option], li[class*=option]')]
            .find(e => e.offsetParent && (e.textContent||'').trim().toLowerCase() === tag.toLowerCase());
            if (!o) return null; const r = o.getBoundingClientRect();
            return {x: r.x + r.width/2, y: r.y + r.height/2}; }""", tag)
        if not opt:
            log(f"    ⚠ Tag option '{tag}' not found in the dropdown")
            return False
        page.mouse.click(opt["x"], opt["y"])
        _sleep(page, 700)
        cur = page.evaluate("""() => { const lab = [...document.querySelectorAll('*')].find(e =>
            e.children.length===0 && (e.textContent||'').trim()==='Tag');
            const box = lab && lab.parentElement; const t = box && box.querySelector('.el-select, [class*=select]');
            return t ? (t.textContent||'').trim() : ''; }""")
        ok = tag.lower() in (cur or "").lower()
        log(f"    element Tag set to '{tag}'" if ok else f"    ⚠ Tag not confirmed (shows '{cur}')")
        return ok
    except Exception as e:
        log(f"    ⚠ set Tag failed ({str(e)[:60]})")
        return False


def _create_element_flow(page, front_ref: str, teeth: str, name: str, pick_row=None, log=print, spent=None) -> str:
    # NEW consent gate (postdates the Hole AI legacy): first use of Create Element pops a
    # 'Video Element Feature Usage Guidelines' dialog (iframe + Reject/Accept). Accepting terms is an
    # explicit-permission action — only auto-click Accept when the operator opted in via config.
    gate = _element_terms_gate(page)
    if gate == "blocked":
        raise RuntimeError("Kling is showing its 'Video Element Feature Usage Guidelines' consent dialog "
                           "(Reject/Accept). Accepting terms needs your OK: Accept it once in the AdsPower "
                           "Kling browser, or set config kling.motion_control.accept_element_terms=true to "
                           "authorize auto-accept.")
    page.wait_for_function(
        """() => document.querySelector('input.el-input__inner[placeholder="Enter Name"]') && document.querySelector('.video-and-image-upload-area_center')""",
        timeout=15000)
    # 2) front-facing primary image — the card opens a dropdown (Add Image / Add Video); 'Add Image' is an
    # el-upload trigger that would pop the native OS file dialog, so we intercept the chooser instead.
    if not _click_by_text(page, ".video-and-image-upload-area_center", r"Add Front-Facing Image"):
        raise RuntimeError("Kling front-facing upload card not found")
    _sleep(page, 500)
    _choose_files(page, front_ref, 'li.el-dropdown-menu__item[role="menuitem"]', r"^\s*Add Image\s*$")
    # Completion = the result image carries a real http(s) src. Do NOT gate on '.uploading' existence — the
    # '.uploading all-center' spinner stays in the DOM with display:none when done (verified live 2026-07-11).
    page.wait_for_function(
        """() => { const img=document.querySelector('.main-reference .upload-result img');
          return img && /^https?:/.test(img.getAttribute('src') || ''); }""",
        timeout=60000)
    _sleep(page, 2000)
    # 3) AI Multi-Shot -> wait rows -> pick -> Confirm. The button can take a while to enable after the
    # front image finishes processing (Kling flakiness) — dismiss any stray popup, wait for the button to
    # actually exist, and give it a generous timeout before giving up (so the reload-retry is a last resort).
    dismiss_popups(page, passes=2)
    # AI Multi-Shot button: class differs by surface — the COMPOSER uses .subject-create-complete-btn, the
    # ASSETS-page Create dialog renders it differently (the day3cfix run failed here pre-spend). Match by
    # TEXT across any clickable, waiting for it to appear (front image must finish processing first).
    _MS_SEL = ".subject-create-complete-btn, button, [role=button], div[class*=btn], div[class*=multi]"
    try:
        page.wait_for_function(
            """() => [...document.querySelectorAll('button, [role=button], div, span')]
                 .some(b => b.offsetParent && /AI\\s*Multi-?Shot/i.test(b.textContent||'') && (b.textContent||'').length < 30)""",
            timeout=60000)
    except Exception:
        pass
    if not _click_by_text(page, _MS_SEL, r"AI\s*Multi-?Shot", timeout_ms=45000):
        # self-heal before giving up: let Codex inspect the page and click the AI Multi-Shot button.
        if not _codex_rescue_click(page, "click the 'AI Multi-Shot' button that generates the angle-shot rows", log):
            raise RuntimeError("Kling 'AI Multi-Shot' button not found")
    if spent is not None:
        spent[0] = True   # ← the PAID multishot has now fired; every failure past here is POST-spend
    # rows render as .complete-box > .complete-item (each = a row of angle shots). Wait until every row has
    # at least one finished shot (verified live 2026-07-11: 3 rows, ~3 shots each).
    page.wait_for_function(
        """() => { const rows=[...document.querySelectorAll('.subject-create-complete-right .complete-box .complete-item')];
          if(rows.length < 1) return false;
          return rows.every(r => r.querySelectorAll('.complete-item-success img.main-img').length >= 1); }""",
        timeout=150000)
    _sleep(page, 500)          # speed: the rows-rendered event already fired
    # SELECT THE BEST ROW — operator rule: identity-QC the rows against the original ref (Codex picks).
    want = C.get("kling.motion_control.best_row", "best")
    if pick_row is not None:
        idx = max(0, int(pick_row) - 1)
    elif str(want).lower() == "best":
        idx = _pick_best_row(page, front_ref, log)
    else:
        try:
            idx = max(0, int(want) - 1)
        except Exception:
            idx = _pick_best_row(page, front_ref, log)
    page.evaluate("""(idx) => { const rows=[...document.querySelectorAll('.subject-create-complete-right .complete-box .complete-item')];
        const row=rows[idx] || rows[0]; if(!row) return; const sel=row.querySelector('.complete-item-select')||row;
        sel.scrollIntoView({block:'center'}); sel.click(); }""", idx)
    _sleep(page, 400)
    # Confirm lives in the multishot FOOTER (.dialog__subject-create-complete__footer), NOT in -right.
    if not _click_by_text(page, '.dialog__subject-create-complete__footer button, .el-dialog button, button', r"^\s*Confirm\s*$"):
        raise RuntimeError("Kling multi-shot 'Confirm' not found")
    # after Confirm the multishot panel closes and the 3 chosen shots become the element's references
    page.wait_for_function(
        """() => !document.querySelector('.subject-create-complete-container')""",
        timeout=20000)
    _sleep(page, 500)          # speed: the next step event-waits on the reference images anyway
    # Reference set = .main-reference (front) + .subject-upload-container .subject-upload-item (the chosen row's
    # angles; the LAST item is the back-of-head / back-facing shot). Wait for the angles to finish loading
    # (they upload to Kling after Confirm — needs ~10s+).
    RES = ".subject-upload-container .subject-upload-item-result img"
    page.wait_for_function(
        """() => [...document.querySelectorAll('.subject-upload-container .subject-upload-item-result img')]
             .filter(i => /^https?:/.test(i.getAttribute('src')||'') && !/effect-loading/.test(i.getAttribute('src')||'')).length >= 1""",
        timeout=90000)
    _sleep(page, 2500)
    # 4) DELETE the back-facing pic (operator rule) — LAST subject-upload-item; hover reveals .image-operations-list IconDelete.
    if C.get("kling.motion_control.element_creation.delete_last_generated_pic", True):
        before = page.evaluate("() => document.querySelectorAll('%s').length" % RES)
        page.evaluate(r"""() => {
          const items=[...document.querySelectorAll('.subject-upload-container .subject-upload-item')].filter(i=>i.querySelector('.subject-upload-item-result img'));
          const last=items[items.length-1]; if(!last) return;
          for (const ev of ['mouseenter','mouseover','mousemove']) last.dispatchEvent(new MouseEvent(ev,{bubbles:true}));
          let del=[...last.querySelectorAll('svg')].find(s=>/IconDelete/i.test(s.getAttribute('icon-name')||''));
          let btn = del ? (del.closest('a,button,[role="button"],.el-tooltip__trigger') || del.parentElement) : null;
          if(!btn){ const ops=[...last.querySelectorAll('.image-operations-list a, .image-operations-list [role="button"], .operation-list a, .operation-list [role="button"]')]; btn=ops[ops.length-1]; }
          if(btn) btn.click();
        }""")
        try:
            _wait_count(page, RES, max(0, before - 1), 12000)
            log("    deleted back-facing pic")
        except Exception:
            log("    (back-facing delete not confirmed; continuing)")
    # 5) TEETH as the new last reference — the add-slot's hidden jpg el-upload input (NO native OS dialog).
    if teeth and Path(teeth).exists() and C.get("kling.motion_control.element_creation.teeth_reference_as_last_image", True):
        tin = page.query_selector_all('.subject-upload-container input.el-upload__input[type="file"][accept*=".jpg"]')
        if tin:
            n0 = page.evaluate("() => document.querySelectorAll('%s').length" % RES)
            tin[-1].set_input_files(teeth)
            try:
                _wait_count(page, RES, n0 + 1, 60000)
                log("    teeth reference added")
            except Exception:
                log("    (teeth upload not confirmed; continuing)")
        else:
            log("    (teeth upload input not found; skipped teeth)")
    # 6) TAG = Characters -> name -> Auto (auto-describe) -> Generate
    # THE day3c ROOT CAUSE (found 2026-07-16): the Create-Element 'Tag' dropdown DEFAULTS TO 'Items'
    # (options: Characters, Animals, Items, Costumes, Scenes, Effects, Others). An 'Items' element is an
    # OBJECT — invisible to Motion Control's FACIAL picker (`saved element not found`), usable only in
    # Kling 3.0. We never set it, so every element we made was a non-MC 'Item'. Set it to Characters so
    # the element is a FACIAL element MC can bind. Config kling.motion_control.element_tag.
    _set_element_tag(page, C.get("kling.motion_control.element_tag", "Characters"), log=log)
    nm = _unique_name(name)
    page.fill('input.el-input__inner[placeholder="Enter Name"]', nm[:20])
    if str(C.get("kling.motion_control.element_creation.setting", "AUTO")).upper() == "AUTO":
        if _click_by_text(page, "button", r"^\s*Auto\s*$", timeout_ms=8000):
            _sleep(page, 2000)   # let Auto fill the description
    # FINALISE (already-paid — no new spend; a flaky finalise wastes the whole multishot). Ladder:
    # pointer click -> Codex rescue -> raw JS click (immune to overlay interception, day3b's failure),
    # then VERIFY the dialog actually closed (the save was accepted) before declaring the element created.
    _js_finalize = """() => { const dlg = document.querySelector('input[placeholder="Enter Name"]');
        const scope = dlg ? (dlg.closest('.el-dialog') || document) : document;
        const b = [...scope.querySelectorAll('button, [role="button"]')]
            .find(e => /^\\s*Generate\\s*$/.test((e.textContent||'')) && e.offsetParent !== null && !e.disabled);
        if (b) { b.click(); return true; } return false; }"""
    clicked = _click_by_text(page, 'button, [role="button"]', r"^\s*Generate\s*$", timeout_ms=15000)
    if not clicked:
        clicked = _codex_rescue_click(page, "click the 'Generate' button that finalises/creates the element", log)
    if not clicked:
        clicked = bool(page.evaluate(_js_finalize))
        if clicked:
            log("    finalise via JS click (overlay bypassed)")
    if not clicked:
        raise RuntimeError("Kling Create-Element 'Generate' not found")
    # VERIFY-AFTER-CLICK: the save is CONFIRMED when EITHER the creation dialog (Enter Name input)
    # disappears OR the new element (by name) shows up in the gallery grid behind it. The dialog-gone
    # check alone was too strict — the save landed (element live in the gallery as day3c-58db3f-…) but
    # the input node lingered a beat, so it raised a FALSE post-spend error (live 2026-07-16). The gallery
    # is the ground truth; check it too before failing.
    def _saved():
        try:
            page.wait_for_function(
                """(nm) => !document.querySelector('input[placeholder="Enter Name"]')
                        || [...document.querySelectorAll('*')].some(e => e.children.length===0
                             && (e.textContent||'').trim() === nm)""",
                arg=nm, timeout=30000)
            return True
        except Exception:
            return False
    if not _saved():
        log("    finalise not confirmed — one JS re-click…")
        page.evaluate(_js_finalize)
        if not _saved():
            raise RuntimeError("Create-Element finalise did not close — element save NOT confirmed (post-spend)")
    log("    element save confirmed")
    _sleep(page, 1200)
    return nm


def _wait_count(page, selector: str, target: int, timeout_ms: int):
    page.wait_for_function("([s,t]) => document.querySelectorAll(s).length === t", arg=[selector, target], timeout=timeout_ms)


def _wait_auto_unlocked(page, target_result_count: int, timeout_ms: int) -> bool:
    js = r"""(target) => {
      const vis = el => el && el.offsetParent !== null && getComputedStyle(el).display !== 'none';
      const c=document.querySelector('.subject-upload-container'); if(!c) return false;
      if ([...c.querySelectorAll('.uploading')].some(vis)) return false;   // VISIBLE spinner only (hidden ones persist)
      const dlg=document.querySelector('input[placeholder="Enter Name"]'); const dtxt=dlg?dlg.closest('.el-dialog'):null;
      if (dtxt && /Analyzing Image/i.test(dtxt.textContent||'')) return false;
      const n=document.querySelectorAll('.subject-upload-container .subject-upload-item-result img').length;
      if (n !== target) return false;
      const auto=[...document.querySelectorAll('button.generic-button.secondary.small')].find(b=>/^\s*Auto\s*$/i.test(b.textContent||''));
      return !!auto && !auto.disabled;
    }"""
    try:
        page.wait_for_function(js, arg=target_result_count, timeout=timeout_ms)
        return True
    except Exception:
        return False


def _unique_name(prefix: str = "holeai") -> str:
    p = re.sub(r"[^a-zA-Z0-9]", "", (prefix or "holeai"))[:6] or "holeai"
    tail = format(int(time.time()), "x")[-6:]
    rand = secrets.token_hex(3)
    return f"{p}-{tail}-{rand}"[:20]


# ---------------- select saved element ----------------
def select_saved_element(page, name: str) -> bool:
    # label differs by surface (probed live 2026-07-16): MC composer says "Bind Facial Element…",
    # the Kling 3.0 composer (/app/video/new) says "Bind elements to enhance consistency" — one regex covers both
    if not _click_by_text(page, ".bind-subject__button", r"Bind (Facial )?[Ee]lements?"):
        return False
    box = page.query_selector('.bind-subject-dialog__search input[placeholder="Search by element name"]')
    if box:
        box.fill(name)
        # EVENT-BASED result wait (day3c live failure: the blind 800ms missed the list render on the
        # starved box and a real saved element read as 'not found'). Wait for an item to actually
        # render — faster when fast, tolerant when slow.
        try:
            page.wait_for_function(
                "() => document.querySelectorAll('.bind-subject-dialog__item').length > 0", timeout=15000)
        except Exception:
            _sleep(page, 800)      # empty search result — fall through and let the click check decide
    return _click_by_text(page, ".bind-subject-dialog__item", re.escape(name), timeout_ms=8000)


def bind_element(page, name: str) -> bool:
    """After creating the element, bind it to the motion job by searching its name."""
    return select_saved_element(page, name)


def verify_elements_mc(names, sample_video: str, sample_image: str, log=print) -> dict:
    """ZERO-SPEND pre-check for a DIRECT-element batch: the operator hands element ids they already made;
    confirm each is present + FACIAL (usable in Motion Control) BEFORE submitting. Uploads ONE sample
    video+image to render the facial bind dialog, then searches every name. A name missing here would
    otherwise fail per-reel with 'saved element not found' after a wasted upload — catch it up front.
    Returns {name: bool}. Never spends credits (stops at the bind dialog, never clicks Generate)."""
    want = [n for n in dict.fromkeys(names) if n]
    if not want:
        return {}
    close, page = _kling_page()
    try:
        verify_session(page)
        upload_inputs(page, sample_video, sample_image)
        if not _click_by_text(page, ".bind-subject__button", r"Bind (Facial )?[Ee]lements?"):
            raise RuntimeError("could not open the facial bind dialog to verify elements")
        box = page.query_selector('.bind-subject-dialog__search input')
        out = {}
        for nm in want:
            if box:
                box.fill(nm)
                try:
                    page.wait_for_function(
                        "() => document.querySelectorAll('.bind-subject-dialog__item').length > 0", timeout=8000)
                except Exception:
                    pass
                _sleep(page, 600)
            items = page.evaluate(
                "() => [...document.querySelectorAll('.bind-subject-dialog__item')].map(e => (e.textContent||'').trim())")
            out[nm] = any(nm == it or nm in it for it in items)
            log(f"    element '{nm}': {'FOUND ✅' if out[nm] else 'NOT in MC facial list ✗'}")
        return out
    finally:
        try:
            close()
        except Exception:
            pass


def element_bound(page, name: str | None = None) -> bool:
    """True if a facial element is VERIFIABLY attached to the MC composer — the bind-subject region shows
    a bound element (thumbnail / name) instead of the empty 'Bind Facial Element' state. With `name`,
    require THAT element's name in the region. This is the ground truth the paid Generate is gated on
    (operator caught a generate firing with NO element chip = wrong identity + wasted credits)."""
    try:
        info = page.evaluate("""() => { const r = document.querySelector('[class*=bind-subject]');
            if (!r) return {found:false, text:'', img:false};
            return {found:true, text:(r.textContent||'').trim().slice(0,300),
                    img: !!r.querySelector('img')}; }""")
        if not info.get("found"):
            return False
        txt = (info.get("text") or "").lower()
        if name and name.lower() in txt:
            return True
        # generic bound state: a thumbnail rendered, or the region no longer shows only the empty-state CTA
        return bool(info.get("img"))
    except Exception:
        return False


# ---------------- settings (1080p · 1) + generate ----------------
def set_settings_1080(page, resolution: str = "1080p", outputs: str = "1") -> bool:
    """Open the settings popover, force resolution + number of outputs, verify the summary.
    Live-verified 2026-07-11 (kling.ai VIDEO 3.0): trigger '#setting-collect-placeholder .setting-collect-box
    .setting-select'; resolution tabs '.option-tab-item.model_mode' (.inner '720p'/'1080p'); outputs tabs
    '.option-tab-item.imageCount' (.inner '1'..'4'); summary text == '<res> · <n>'."""
    _close_dialogs(page)   # make sure no bind-dialog overlay is intercepting the trigger click
    trig = page.query_selector('#setting-collect-placeholder .setting-collect-box .setting-select')
    if not trig:
        return False
    try:
        trig.click(timeout=8000)
    except Exception:
        trig.click(force=True)
    try:
        page.wait_for_function("() => document.querySelector('.setting-collect-popover, [class*=setting-collect-popover]')", timeout=8000)
    except Exception:
        return False
    _sleep(page, 400)
    page.evaluate("""(res) => { const el=[...document.querySelectorAll('.option-tab-item.model_mode')]
        .find(e=>((e.querySelector('.inner')||e).textContent||'').trim().toLowerCase()===res.toLowerCase()); if(el) el.click(); }""", resolution)
    _sleep(page, 350)
    page.evaluate("""(n) => { const el=[...document.querySelectorAll('.option-tab-item.imageCount')]
        .find(e=>((e.querySelector('.inner')||e).textContent||'').trim()===String(n)); if(el) el.click(); }""", outputs)
    _sleep(page, 350)
    page.keyboard.press("Escape")
    page.evaluate("() => document.body.click()")
    _sleep(page, 400)
    summary = page.evaluate("""() => { const s=document.querySelector('#setting-collect-placeholder .setting-select'); return s?(s.textContent||'').trim():''; }""")
    m = re.match(r'^\s*(\d+p)\s*[·.\-]\s*(\d+)\s*$', summary)
    return bool(m and m.group(1).lower() == resolution.lower() and m.group(2) == str(outputs))


def _wait_stream_hydrated(page, timeout_ms: int = 30000) -> bool:
    """The right-hand creations stream mounts ASYNCHRONOUSLY (Vue/React hydration). For up to ~30s after a
    page load / view switch, document.querySelectorAll('.creation-stream-item') returns 0 even though reels
    exist (body innerText ~200 chars). generate_once used to snapshot before_ids DURING that window -> empty
    set -> the freshly-submitted card was invisible -> ok=False -> the work-id recovery (gated on ok) never
    ran -> EVERY reel was orphaned (168 credits spent, work_id=None). Block until the stream has actually
    rendered a card, or shows its genuine empty-state, so before_ids reflects reality. Verified live 2026-07-15."""
    try:
        page.wait_for_function(
            """() => document.querySelectorAll('.creation-stream-item').length > 0
                  || /No (creations|results|content|works)|Nothing here|create your first/i.test(document.body.innerText)
                  || document.body.innerText.length > 1200""",
            timeout=timeout_ms)
        return True
    except Exception:
        return False


# ---- per-job duplicate-submission guard (audit fix #2 / Hole AI klingSubmissionLocks) ----
# One submission per job key at a time, across THREADS (in-process set) and PROCESSES (lockfile with a
# live-pid check). A re-dispatch of the same job raises instead of double-spending.
import threading as _thr
_SUBMITTING: set = set()
_CREATE_LOCK = _thr.Lock()   # element CREATION is serial (day3: 2-way creation crashed the starved box)
_SUBMITTING_GUARD = _thr.Lock()
_LOCKDIR = ROOT / "state" / "locks"


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except Exception:
        return False


class _submission_lock:
    """with _submission_lock('day2a'): ... — raises RuntimeError('duplicate submission prevented') if the
    same key is already submitting in this process or a live sibling process."""
    def __init__(self, key: str):
        self.key = "".join(c for c in str(key) if c.isalnum() or c in "-_")[:60] or "job"
        self.lockfile = _LOCKDIR / f"kmc_{self.key}.lock"

    def __enter__(self):
        with _SUBMITTING_GUARD:
            if self.key in _SUBMITTING:
                raise RuntimeError(f"duplicate submission prevented for '{self.key}' (already submitting in-process)")
            _SUBMITTING.add(self.key)
        try:
            if self.lockfile.exists():
                try:
                    pid = int(self.lockfile.read_text().strip() or "0")
                except Exception:
                    pid = 0
                if pid and pid != os.getpid() and _pid_alive(pid):
                    raise RuntimeError(f"duplicate submission prevented for '{self.key}' (live process {pid} holds it)")
            _LOCKDIR.mkdir(parents=True, exist_ok=True)
            self.lockfile.write_text(str(os.getpid()))
        except Exception:
            with _SUBMITTING_GUARD:
                _SUBMITTING.discard(self.key)
            raise
        return self

    def __exit__(self, *a):
        with _SUBMITTING_GUARD:
            _SUBMITTING.discard(self.key)
        try:
            if self.lockfile.exists() and self.lockfile.read_text().strip() == str(os.getpid()):
                self.lockfile.unlink()
        except Exception:
            pass
        return False


class KlingPostSpendError(RuntimeError):
    """Raised when something breaks AFTER the paid Generate click succeeded. Carries what we know so the
    caller records status=submitted (work_id may still be attaching) instead of re-submitting the same reel
    through a fallback lane — the audit's verified double-spend path."""
    def __init__(self, msg: str, work_id: str | None = None, element: str | None = None):
        super().__init__(msg)
        self.work_id = work_id
        self.element = element


# Work-ids already claimed by a submission in THIS process — shared across tabs/threads. Recovery is now
# RELOAD-based (see generate_once), and a reload shows every sibling's card with its id attached; excluding
# claimed ids means "topmost genuinely-new" can never re-claim a sibling's reel even when that sibling's id
# attached only after its own before-snapshot was taken.
_CLAIMED_WIDS: set = set()


def generate_once(page, timeout_ms: int = 90000) -> dict:
    """Trusted single click on the bottom Generate (button.button-pay). Submission = a NEW data-work-id on
    the TOPMOST .creation-stream-item card (newest-first stream; gen_lock serializes submits).
    Snapshots before_ids only AFTER the stream hydrates (else an empty before_ids orphans every reel).
    `clicked` in the return is True once the enabled Generate was actually pressed (credits charged) so the
    caller ALWAYS runs work-id recovery — even when the new card renders after this poll window closes."""
    _close_dialogs(page)
    _wait_stream_hydrated(page)
    before_ids = set(page.evaluate(
        "() => [...document.querySelectorAll('.item-container[data-work-id]')].map(e=>e.getAttribute('data-work-id'))"))
    page.evaluate("() => document.body.click()")  # blur
    live = [x for x in page.query_selector_all("button.button-pay") if x.is_enabled()]
    if len(live) != 1:
        # 0 enabled = a freshly-created element is still processing (button disabled 1-2 min). Return a
        # soft "not ready" so run_motion_control's retry loop waits and re-tries, instead of raising and
        # aborting the whole native lane. (Was a hard raise — the #1 thing that broke fresh-element runs.)
        # clicked=False: nothing was submitted, so NO credit spent and NO work-id recovery should run.
        return {"ok": False, "work_id": None, "not_ready": True, "clicked": False,
                "reason": f"{len(live)} enabled Generate buttons (element still processing?)"}
    live[0].scroll_into_view_if_needed()
    try:
        live[0].click(timeout=15000)   # credits charged here
    except Exception:
        # day3a live failure: click timed out with the button "visible, enabled and stable" — an overlay
        # (tooltip/toast) intercepted the pointer. Clear dialogs and force the click (still ONE click).
        _close_dialogs(page)
        live[0].click(force=True)
    flag_js = r"""() => {
      const t=[...document.querySelectorAll('.el-message, [class*=toast], [class*=message-box], [class*=notice], .el-dialog, [class*=tip]')].map(e=>e.textContent||'').join(' ');
      const m=t.match(/(community guidelines|violat\w*|does not (?:comply|adhere)|sensitive content|risk control|not (?:pass|comply)|inappropriate)[^.。]{0,80}/i);
      return m ? m[0].trim().slice(0,140) : null; }"""
    deadline = time.time() + timeout_ms / 1000
    # NEW-UI FIX (day3s acceptance run, 2026-07-16): the VIDEO 3.0 stream rail is a VIRTUALIZED ~5-card
    # list — a new card does NOT raise the card count (the bottom one just falls out of the DOM), and the
    # SUBMITTING tab's rail doesn't live-refresh at all. The old count>before_cards gate therefore NEVER
    # fired and all 3 acceptance reels looked "lost" while sitting rendered at the top of the stream.
    # So: poll the TOPMOST card for a genuinely-new id, and RELOAD the page periodically (the click already
    # fired — the composer is dispensable) to force the fresh card into the DOM. gen_lock serializes our
    # submits, so after a reload the topmost new-id is unambiguously OURS; _CLAIMED_WIDS keeps a sibling's
    # late-attaching id from ever being re-claimed. Still topmost-only — never a whole-stream set diff.
    top_new_js = """(seen) => { const card = document.querySelector('.creation-stream-item'); if(!card) return null;
        const c = card.querySelector('.item-container[data-work-id]'); const w = c && c.getAttribute('data-work-id');
        return (w && !seen.includes(w)) ? w : null; }"""
    next_reload = time.time() + 8          # first reload ~8s post-click: the flag toast (if any) shows before that
    # POST-CLICK BODY NEVER RAISES (audit): credits are already charged — a page hiccup mid-poll must
    # surface as clicked=True (caller records 'submitted' + collects later), never as an exception that a
    # caller could interpret as "retry the submit".
    try:
        while time.time() < deadline:
            _sleep(page, 1500)
            topwid = page.evaluate(top_new_js, list(before_ids | _CLAIMED_WIDS))
            if topwid:
                _CLAIMED_WIDS.add(topwid)
                return {"ok": True, "work_id": topwid, "clicked": True}
            flag = page.evaluate(flag_js)
            if flag:
                return {"ok": False, "work_id": None, "flagged": flag, "clicked": True}
            if time.time() >= next_reload:
                next_reload = time.time() + 25
                try:
                    page.reload(wait_until="domcontentloaded", timeout=45000)
                    _wait_stream_hydrated(page, 30000)
                except Exception:
                    pass                    # a flaky reload just means we poll the stale rail once more
    except Exception as e:
        return {"ok": False, "work_id": None, "clicked": True, "post_click_error": str(e)[:120]}
    return {"ok": False, "work_id": None, "clicked": True}


def recover_work_id(page, before_ids, timeout_ms: int = 300000, log=print) -> str | None:
    """RELOAD-POLL the stream for the topmost genuinely-new work-id. Shared by the MC and Kling 3.0 lanes.
    The virtualized rail never live-refreshes in the submitting tab (day3s: all 3 reels rendered while
    every DOM wait timed out) — only a reload pulls the fresh card + its id into the DOM. Claims the id
    in _CLAIMED_WIDS so a sibling can never re-claim it. Call ONLY after the paid click fired (reload
    wipes the composer)."""
    deadline = time.time() + timeout_ms / 1000
    seen = set(before_ids)
    while time.time() < deadline:
        try:
            page.reload(wait_until="domcontentloaded", timeout=45000)
            _wait_stream_hydrated(page, 30000)
            _sleep(page, 2000)
            wid = page.evaluate(
                """(seen) => { const card = document.querySelector('.creation-stream-item');
                  if (!card) return null;
                  const c = card.querySelector('.item-container[data-work-id]');
                  const w = c && c.getAttribute('data-work-id');
                  return (w && !seen.includes(w)) ? w : null; }""",
                list(seen | _CLAIMED_WIDS))
            if wid:
                _CLAIMED_WIDS.add(wid)
                return wid
        except Exception:
            pass
        try:
            _sleep(page, 8000)
        except Exception:
            time.sleep(8)
    return None


def _is_hd_master(url: str) -> bool:
    """True only for Kling's clean, NO-WATERMARK 1080p master mp4 (not the watermarked inline preview).
    Master urls carry an HD/output marker; watermarked previews carry a watermark/preview marker.
    Config `kling.motion_control.hd_master_markers` can extend the accepted markers if Kling changes."""
    u = (url or "").lower()
    if not u.startswith("http") or ".mp4" not in u:
        return False
    if any(bad in u for bad in ("watermark", "_wm", "/preview", "-preview", "logo")):
        return False
    markers = C.get("kling.motion_control.hd_master_markers", ["_hd_", "output.mp4", "/hd/", "-hd.", "_1080", "nowatermark"])
    return any(m in u for m in markers)


def download_result(work_id: str, out_path: str, log=print, timeout_ms: int = 900000,
                    concurrent: bool = False) -> str | None:
    """Download a finished MC reel WITHOUT watermark. Waits for the card (by work-id) to render, reads that
    card's own uuid (from its /kimg/ poster), then fetches ONLY the clean 1080p master whose url carries that
    uuid — so it can never mis-target a neighbour reel. Returns out_path on success, else None.
    concurrent=True: run in a parallel tab (for 2-way download fan-out in the fast path)."""
    if not work_id:                                   # no id -> can't target a card; fail fast (no 15-min stall)
        log("  download_result called with no work_id — cannot target the reel; skipping")
        return None
    try:
        close, page = _kling_page(concurrent=concurrent)
    except Exception as e:
        # opening the tab can fail (no CDP endpoint / 60s goto timeout on the starved VPS). Return None instead
        # of letting it escape — else in a 2-way fast-batch download, one bad tab aborts the WHOLE batch.
        log(f"  download: could not open a Kling tab ({str(e)[:80]}) — skipping this reel")
        return None
    try:
        log(f"  locating reel {work_id}…")
        _wait_stream_hydrated(page)   # the stream mounts async; don't poll a blank DOM for the card
        # 1) FIND the card. Two very different cases: a FRESH reel is newest=TOP but may still be RENDERING (its
        #    card can take a while to appear on a freshly-opened tab — this broke the E2E, which downloaded 12s
        #    after submit); an OLD reel has aged out of the initial newest-first window and needs scroll-DOWN to
        #    lazy-load. So be patient (cover a render) AND cover both directions: periodically return to the top
        #    for a fresh/just-finished reel, and scroll the last card into view to load older ones.
        found = False
        for _s in range(150):   # up to ~5 min — a just-submitted reel may still be generating
            if page.evaluate("""(wid)=>!!document.querySelector('.item-container[data-work-id="'+wid+'"]')""", work_id):
                found = True
                break
            if _s % 4 == 0:      # come back to the top to catch a fresh reel finishing its render
                page.evaluate("""() => { const f=document.querySelector('.creation-stream-item'); if(f) f.scrollIntoView({block:'start'}); }""")
            else:                # else load older cards downward
                page.evaluate("""() => { const items=[...document.querySelectorAll('.creation-stream-item')]; const last=items[items.length-1]; if(last) last.scrollIntoView({block:'end'}); }""")
            _sleep(page, 2000)
        if not found:
            raise RuntimeError(f"card {work_id} not found in the stream after scrolling + waiting ~5 min")
        # 2) SCROLL it in so the virtualised list MOUNTS its poster/video (old cards render nothing until scrolled).
        for _ in range(8):
            page.evaluate("""(wid)=>{const c=document.querySelector('.item-container[data-work-id="'+wid+'"]'); if(c){const it=c.closest('.creation-stream-item')||c; it.scrollIntoView({block:'center'});}}""", work_id)
            _sleep(page, 1500)
            mounted = page.evaluate(r"""(wid)=>{ const c=document.querySelector('.item-container[data-work-id="'+wid+'"]'); if(!c) return false; const item=c.closest('.creation-stream-item')||c;
              const poster = !!item.querySelector('video[poster*="kimg"], img[src*="kimg"]') || [...item.querySelectorAll('*')].some(e=>/kimg/.test((getComputedStyle(e).backgroundImage)||''));
              return poster || !!item.querySelector('.video-container video, video[src]'); }""", work_id)
            if mounted:
                break
        # backstop: a finished reel shows a poster/video; a still-generating one shows neither — wait it out.
        page.wait_for_function(
            r"""(wid) => { const c=document.querySelector('.item-container[data-work-id="'+wid+'"]');
              if(!c) return false; const item=c.closest('.creation-stream-item')||c;
              return !!item.querySelector('video[poster*="kimg"], img[src*="kimg"], .video-container video, video[src]'); }""",
            arg=work_id, timeout=timeout_ms)
        _sleep(page, 800)
        # DETERMINISTIC per-reel download by UUID. Earlier approaches mis-targeted neighbour reels: the global
        # mp4-response capture picked mp4s[-1] which RACED across autoplaying cards (av5 downloaded av4's file, then
        # av6's — byte-identical md5), and the per-card 'Without Watermark' menu does not open reliably headless.
        # KEY: each card's own poster thumbnail (a .../kimg/<base64> url) base64-encodes the SAME uuid that appears
        # in that reel's clean 1080p master url. So read THIS card's uuid, then fetch ONLY the master whose url
        # contains it. No race (we select by identity, not recency) and no fragile menu. Verified live 2026-07-15.
        import base64
        # A card can carry MULTIPLE kimg thumbnails (the reel poster AND element/angle thumbnails, e.g. an
        # 'ai_portal' one). The FIRST img isn't always the reel poster (that mis-read av1/av3). So collect ALL
        # kimg urls, decode each, and build a SET of candidate uuids. Only the REEL's uuid ever appears in an
        # .mp4 master (image thumbnails don't), so matching a master against the whole set stays unambiguous.
        kimgs = page.evaluate(r"""(wid)=>{ const c=document.querySelector('.item-container[data-work-id="'+wid+'"]'); if(!c) return [];
          const item=c.closest('.creation-stream-item')||c; const out=[];
          item.querySelectorAll('img[src*="kimg"]').forEach(i=>out.push(i.getAttribute('src')||''));
          item.querySelectorAll('video[poster*="kimg"]').forEach(v=>out.push(v.getAttribute('poster')||''));
          item.querySelectorAll('*').forEach(el=>{ const bg=(getComputedStyle(el).backgroundImage)||''; if(/kimg/.test(bg)){ const m=bg.match(/url\(["']?([^"')]+)["']?\)/); if(m) out.push(m[1]); } });
          item.querySelectorAll('*').forEach(el=>{ for(const at of el.attributes){ const val=at.value||''; if(/kimg|klingai/.test(val) && /[0-9a-f]{8}-[0-9a-f]{4}/.test(val)) out.push(val); } });
          return out; }""", work_id)
        UUID_RE = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')
        cand_uuids = set()
        for kimg in (kimgs or []):
            km = re.search(r'/kimg/([A-Za-z0-9_\-]+)', kimg)
            if km:
                try:
                    dec = base64.urlsafe_b64decode(km.group(1) + "=" * (-len(km.group(1)) % 4))
                    cand_uuids.update(UUID_RE.findall(dec.decode('latin1')))
                except Exception:
                    pass
            cand_uuids.update(UUID_RE.findall(kimg))   # plaintext uuid in the url
        if not cand_uuids:
            raise RuntimeError("could not read any uuid from this card's thumbnails — refusing to guess (would risk the wrong reel)")
        log(f"  candidate uuids for this card: {sorted(cand_uuids)}")
        masters = []
        page.on("response", lambda r: masters.append(r.url) if ('.mp4' in r.url and 'kling' in r.url and _is_hd_master(r.url)) else None)
        # play every card so all masters get requested; selection is strictly by uuid so autoplay order is irrelevant.
        page.evaluate(r"""() => document.querySelectorAll('.creation-stream-item video').forEach(v=>{ try{ v.muted=true; v.play(); }catch(e){} })""")
        page.evaluate(r"""(wid)=>{ const c=document.querySelector('.item-container[data-work-id="'+wid+'"]'); const item=c.closest('.creation-stream-item')||c;
          const v=item.querySelector('video'); if(v){ v.scrollIntoView({block:'center'}); v.muted=true; try{ v.currentTime=0; v.play(); }catch(e){} } }""", work_id)
        vurl = matched = None
        for _ in range(48):   # up to ~24s for THIS reel's master to appear on the wire
            _sleep(page, 500)
            for u in masters:
                cu = next((c for c in cand_uuids if c in u), None)
                if cu:
                    vurl, matched = u, cu
                    break
            if vurl:
                break
        if not vurl:
            raise RuntimeError(f"no master url containing any of this card's uuids {sorted(cand_uuids)} appeared on the wire")
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        Path(out_path).write_bytes(page.request.get(vurl).body())
        if Path(out_path).stat().st_size <= 10000:
            raise RuntimeError(f"fetched master for {matched} is too small ({Path(out_path).stat().st_size} bytes)")
        log(f"  downloaded clean HD master (uuid={matched}): {out_path} ({Path(out_path).stat().st_size} bytes)")
        return out_path
    except Exception as e:
        log(f"  download failed: {e}")
        return None
    finally:
        try:
            close()
        except Exception:
            pass


def _close_dialogs(page):
    """Dismiss a lingering bind-subject dialog so its overlay stops intercepting page clicks (it otherwise
    blocks the settings trigger + the bottom Generate)."""
    for _ in range(3):
        if not page.evaluate("() => !!document.querySelector('.bind-subject-dialog-container')"):
            return
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass
        _sleep(page, 300)
        page.evaluate(r"""() => { const d=document.querySelector('.bind-subject-dialog-container');
          if(d){ const x=d.querySelector('.el-dialog__headerbtn, .back-icon.right, [aria-label*="lose"]'); if(x){try{x.click()}catch(e){}} } }""")
        _sleep(page, 500)


# ---------------- character reference (GPT-faceswapped first frame) ----------------
def _ffmpeg_bin() -> str:
    import shutil, glob
    p = shutil.which("ffmpeg")
    if p:
        return p
    for c in ("/usr/bin/ffmpeg", "/usr/local/bin/ffmpeg"):
        if os.path.exists(c):
            return c
    g = glob.glob(str(Path.home() / "AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg*/**/ffmpeg.exe"), recursive=True)
    return g[0] if g else "ffmpeg"


def extract_first_frame(video: str, out_path: str) -> str:
    """First frame of the driving video (the composition we faceswap the model into)."""
    import subprocess
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([_ffmpeg_bin(), "-y", "-i", video, "-frames:v", "1", "-q:v", "2", out_path],
                   check=True, capture_output=True)
    return out_path


def prepare_character_ref(driving_video: str, identity: str, log=print, out_dir: str | None = None) -> str:
    """The Kling MC character/element reference is ALWAYS the image-API faceswap of the driving video's FIRST
    FRAME with the model's identity — so the element is HER in this reel's exact opening scene/pose, not a
    generic photo. `identity` (e.g. assets/refs/scarlett_ref.jpg) is only the face fed into the faceswap."""
    import gen, tempfile
    tdir = Path(out_dir or tempfile.mkdtemp(prefix="mcchar_"))
    frame = str(tdir / "first_frame.jpg")
    extract_first_frame(driving_video, frame)
    log("  faceswapping identity onto the driving video's first frame (GPT image API)…")
    res = gen._faceswap_api({"model_pic": identity, "source_frame": frame,
                             "out_path": str(tdir / "char_ref.png")})
    return res["ref_image"]


def recreate_reel(driving_video: str, identity: str, teeth: str, element_name: str | None = None,
                  reuse_element: str | None = None, log=print, concurrent: bool = False,
                  gen_lock=None, workid_timeout_ms: int = 300000) -> dict:
    """FULL Kling MC recreation from a competitor reel: image-API faceswap the model onto the driving video's FIRST
    FRAME -> that faceswapped frame is the character/element reference -> Motion Control (element + generate).
    Returns run_motion_control's result (work_id / element). Download separately with download_result().
    concurrent/gen_lock pass through to run_motion_control (audit: gen.py + pipeline callers ran the shared
    profile with concurrent=False and no lock — sibling A.stop() kills + cross-grabbed work-ids)."""
    log("  preparing character ref (GPT-faceswap of the first frame)…")
    char_ref = prepare_character_ref(driving_video, identity, log=log)
    return run_motion_control(driving_video, char_ref, teeth, element_name=element_name,
                              reuse_element=reuse_element, log=log, concurrent=concurrent,
                              gen_lock=gen_lock, workid_timeout_ms=workid_timeout_ms)


# ---------------- orchestrator ----------------
def run_motion_control(source_video: str, first_image: str, teeth: str, element_name: str | None = None,
                       reuse_element: str | None = None, log=print, submit: bool = True,
                       shot_dir: str | None = None, concurrent: bool = False,
                       gen_lock=None, workid_timeout_ms: int = 300000) -> dict:
    """Full MC job: upload driving video + first frame, create/reuse the element (AUTO + teeth), bind,
    settings 1080p, generate once. Returns {ok, work_id, element}. Download is a separate step (download_result).
    submit=False = PREPARE-ONLY: build+bind the element and set 1080p, then STOP before Generate (no reel
    spend) — for stress-testing element creation without burning generation credits.
    concurrent=True: run in a parallel tab on the shared Kling profile (for genpool kling_mc fan-out).
    gen_lock: an optional threading.Lock. Element CREATION (the slow, parallelisable part) runs outside it;
    the Generate-click + work-id capture run INSIDE it, so with concurrent tabs the 'newest new card is mine'
    rule stays true (two tabs generating at once on the SHARED stream would otherwise cross-grab work-ids).
    workid_timeout_ms: how long to wait for this reel's work-id to attach (shorter in the decoupled fast path;
    a None result there is resolved later by a stream diff, so the submit phase doesn't block ~5 min per reel)."""
    _dupkey = element_name or reuse_element or Path(str(source_video)).stem
    with _submission_lock(_dupkey):
        return _run_motion_control_locked(source_video, first_image, teeth, element_name, reuse_element,
                                          log, submit, shot_dir, concurrent, gen_lock, workid_timeout_ms)


def _run_motion_control_locked(source_video, first_image, teeth, element_name, reuse_element,
                               log, submit, shot_dir, concurrent, gen_lock, workid_timeout_ms) -> dict:
    close, page = _kling_page(concurrent=concurrent)
    def _shot(tag):
        """Save a full-page screenshot per stage so the operator/Codex can visually QC the setup."""
        if not shot_dir:
            return
        try:
            from pathlib import Path as _P
            _P(shot_dir).mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(_P(shot_dir) / f"{tag}.png"), full_page=False)
            log(f"    [shot] {tag}")
        except Exception:
            pass
    try:
        log("  verify Kling session…")
        if not verify_session(page):
            raise RuntimeError("Kling profile not logged in — log into kling.ai in AdsPower 'Kling-gen' once")
        # Kling flakiness: sometimes the AI Multi-Shot panel / upload inputs don't render (half-loaded page,
        # translate popup, etc.). The fix the operator uses is RELOAD + redo — so retry upload+element a few
        # times, reloading the MC page between attempts.
        elem = None
        for _att in range(1, 4):
            spent = [False]                    # flips True the instant the PAID AI Multi-Shot click fires
            try:
                log("  upload driving video + first frame…")
                upload_inputs(page, source_video, first_image)
                _shot("1_after_upload")            # avatar + driving reel both uploaded
                if reuse_element:
                    log(f"  reuse element '{reuse_element}'…")
                    if not select_saved_element(page, reuse_element):
                        raise RuntimeError(f"saved element '{reuse_element}' not found")
                    elem = reuse_element
                else:
                    log("  create fresh element (AUTO + teeth + delete-last)…")
                    # SERIALIZE ELEMENT CREATION (day3 live evidence: 2-way creation on the CPU-starved VPS
                    # crashed one page pre-spend AND starved the other's finalize button post-spend). Creation
                    # is the heavy phase; generates/downloads keep their proven 2-way overlap (reuse path
                    # never takes this lock).
                    with _CREATE_LOCK:
                        elem = create_element(page, first_image, teeth, element_name or "holeai", log=log, spent=spent)
                    log(f"    element created: {elem} (auto-bound by the create flow)")
                    # PERSIST THE PAID ELEMENT AT THE CHOKE POINT (audit: av1-av3 were paid for and lost
                    # because persistence was caller-optional). Best-effort, never blocks the run.
                    if element_name:
                        try:
                            import state as _S, time as _t
                            _S.register_element(element_name, elem, _t.strftime("%Y-%m-%dT%H:%M:%S"),
                                                identity_img=str(first_image or ""), teeth_ref=str(teeth or ""))
                            log(f"    element registered: {element_name} -> {elem}")
                        except Exception as _re:
                            log(f"    (element register skipped: {str(_re)[:60]})")
                break
            except Exception as _e:
                _msg = str(_e)
                # PRE-spend (safe to reload+retry) = the paid AI Multi-Shot has NOT fired yet (spent[0] False).
                # This is decided by an ACTUAL flag, not by parsing the error string — so a pre-spend Playwright
                # TIMEOUT (a half-loaded upload/bind panel, the #1 real flaky case) is now correctly retried
                # instead of being mis-labelled 'AFTER paid multi-shot' and abandoned (audit finding).
                _early = not spent[0]
                if _att >= 3 or not _early:
                    if not _early:
                        log(f"  failed AFTER paid multi-shot ({_msg[:70]}) — NOT retrying (would double-spend)")
                    raise
                log(f"  element setup failed ({_msg[:70]}) — reload + wait-ready + retry {_att}/3")
                page.goto(MC_URL, wait_until="domcontentloaded", timeout=60000)
                _sleep(page, 3000)
                dismiss_popups(page)
                try: verify_session(page)          # wait for the MC panel to be ready before re-attempting
                except Exception: pass
        # ISOLATION: re-bind THIS job's element by unique name (don't blindly trust 'auto-bound') so a later
        # avatar can never inherit an earlier one's element. Light re-select; falls back to the auto-bind.
        if elem and not reuse_element:
            try:
                log(f"    element bound-verified: {elem}" if bind_element(page, elem)
                    else f"    (bind-verify: '{elem}' not confirmed; using auto-bound)")
            except Exception:
                pass
        _shot("2_after_element")                   # element created/selected + bound
        _close_dialogs(page)   # a leftover bind dialog would block the settings + Generate clicks
        log("  settings 1080p · 1…")
        # VERIFY the settings actually took (audit: the bool was discarded — a settings flake let the paid
        # Generate fire at sticky 720p/4-outputs). Retry once after clearing dialogs; if STILL unverified,
        # fail BEFORE the paid click (the element is saved — a redo reuses it for free).
        ok1080 = set_settings_1080(page)
        if not ok1080:
            _close_dialogs(page)
            ok1080 = set_settings_1080(page)
        if not ok1080:
            if submit:
                raise RuntimeError("1080p/1-output settings could not be verified — aborting BEFORE the paid "
                                   f"Generate (element '{elem}' is saved; redo reuses it)")
            log("  ⚠ prepare-only: 1080p settings NOT verified (would abort a paid submit)")
        # HARD ELEMENT GATE (operator-caught failure: a generate fired with NO element attached — wrong
        # identity + wasted credits, because the code TRUSTED auto-bind). The paid click never fires
        # unless the composer VERIFIABLY shows the element. One rebind attempt, then a pre-spend abort
        # (the element itself is saved — a redo reuses it for free).
        if elem:
            # Ground truth (probe 2026-07-16): BOUND = a thumbnail <img> inside the .bind-subject region.
            # A FRESH element indexes on Kling's side for ~1-2 min before the bind dialog can find it — so
            # retry the bind across that window (bounded) instead of aborting in seconds. Reuse elements
            # are already indexed: two quick tries only.
            _fresh = not reuse_element
            _tries = 8 if _fresh else 2
            for _bat in range(_tries):
                if element_bound(page, elem) or element_bound(page):
                    break
                log(f"  element '{elem}' not verifiably bound — bind attempt {_bat+1}/{_tries}"
                    + (" (fresh element indexing…)" if _fresh else ""))
                try:
                    bind_element(page, elem)
                    _close_dialogs(page)
                except Exception:
                    pass
                if element_bound(page, elem) or element_bound(page):
                    break
                _sleep(page, 20000 if _fresh else 3000)
            bound = element_bound(page, elem) or element_bound(page)
            if not bound:
                raise RuntimeError(f"element '{elem}' is NOT attached to the composer — refusing the paid "
                                   "Generate (pre-spend abort; the saved element is reusable)")
            log("  element gate: BOUND ✅")
        _shot("3_ready")                           # 1080p set, element verified, ready to Generate (not clicked)
        if not submit:
            log("  PREPARE-ONLY: element ready + bound + 1080p set — NOT clicking Generate (no reel spend)")
            return {"ok": True, "work_id": None, "element": elem, "prepared": True}
        # SERIALIZE the generate+capture across concurrent tabs: they share ONE reel stream, so two tabs
        # generating at once would each see the other's fresh card and could grab the wrong work-id. The lock
        # (if provided) makes each tab's "newest card not in before_ids" unambiguously its OWN submission.
        import contextlib
        _lk = gen_lock if gen_lock is not None else contextlib.nullcontext()
        with _lk:
            log("  generate…")
            _wait_stream_hydrated(page)   # before_ids must reflect the REAL stream, not an un-hydrated empty DOM
            _WID_JS = "() => [...document.querySelectorAll('.item-container[data-work-id]')].map(e=>e.getAttribute('data-work-id'))"
            before_ids = set(page.evaluate(_WID_JS))
            res = {"clicked": False}
            try:
                res = generate_once(page)
                # A freshly-created element keeps processing for ~1-2 min after creation; the MC Generate is a silent
                # no-op until it is ready. Retry until a card appears (or the driving video is content-flagged).
                tries = 0
                while not res.get("ok") and not res.get("flagged") and tries < 8:
                    tries += 1
                    _sleep(page, 25000)
                    # CRITICAL anti-duplicate: a prior Generate click may have SUBMITTED already — the rail is a
                    # virtualized list the submitting tab doesn't live-refresh, so the ONLY reliable check is a
                    # RELOAD + topmost genuinely-new id. But a reload WIPES the composer, so it's only safe once a
                    # click actually fired (composer dispensable). If no click ever fired (not_ready = the button
                    # was disabled), nothing was submitted — skip the check and just re-click when ready.
                    if res.get("clicked"):
                        try:
                            page.reload(wait_until="domcontentloaded", timeout=45000)
                            _wait_stream_hydrated(page, 30000)
                            _sleep(page, 2000)
                        except Exception:
                            pass
                        topwid = page.evaluate("""(seen)=>{ const card=document.querySelector('.creation-stream-item'); if(!card) return null;
                            const c=card.querySelector('.item-container[data-work-id]'); const w=c&&c.getAttribute('data-work-id');
                            return (w && !seen.includes(w)) ? w : null; }""", list(before_ids | _CLAIMED_WIDS))
                        if topwid:
                            _CLAIMED_WIDS.add(topwid)
                            res = {"ok": True, "work_id": topwid, "clicked": True}
                            log(f"    already submitted — NOT re-clicking Generate (work_id={topwid})")
                            break
                        # DOUBLE-SUBMIT GUARD: it clicked an ENABLED button, so a submit likely fired but the card/id
                        # is slow to attach — do NOT click again (that's what duplicated reels); just keep polling.
                        log(f"    generate already clicked an enabled button — waiting for the card, NOT re-clicking ({tries}/8)")
                        continue
                    log(f"    element still processing (button disabled); retry {tries}/8 in 25s")
                    res = generate_once(page, timeout_ms=20000)
                res["element"] = elem
                # Kling assigns the work-id a MOMENT (sometimes a couple of minutes) after the card appears, so
                # generate_once often returns work_id=None with the card still un-rendered. Recover it (bounded by
                # workid_timeout_ms — short in the decoupled fast path): wait on the NEWEST (topmost) card's
                # data-work-id, requiring it be genuinely new (not present pre-generate) so we never mis-grab an older
                # reel's id. Gate on `clicked` (the enabled Generate WAS pressed = credits charged), NOT on `ok`.
                # FLAGGED FAST-EXIT (audit speed win #1): a content-flagged submit never gets a card, so waiting
                # workid_timeout_ms here burned 180-300s per flagged reel AND held gen_lock, stalling siblings.
                # The violation toast is already event-detected — bounce immediately.
                if res.get("clicked") and not res.get("work_id") and not res.get("flagged"):
                    wid = recover_work_id(page, before_ids, workid_timeout_ms, log=log)
                    if wid:
                        res["work_id"] = wid
                        log(f"  recovered work_id={wid} (reload-poll)")
                    else:
                        log(f"  work_id not attached within {workid_timeout_ms//1000}s — will resolve in the collect pass")
            except Exception as _pse:
                # POST-SPEND GUARD (audit): if the enabled Generate was pressed, credits are charged —
                # surface a typed error so callers record status=submitted and NEVER re-submit this reel
                # through a fallback lane. Pre-spend exceptions propagate unchanged (safe to retry).
                if res.get("clicked"):
                    raise KlingPostSpendError(f"post-click failure: {str(_pse)[:120]}",
                                              work_id=res.get("work_id"), element=elem)
                raise
        if res.get("flagged"):
            log(f"  BLOCKED: driving video flagged by Kling — {res['flagged']}")
        else:
            log(f"  submitted: work_id={res.get('work_id')} ok={res.get('ok')}")
        return res
    finally:
        try:
            close()
        except Exception:
            pass


if __name__ == "__main__":
    print("kling_mc port loaded. Flows: verify_session, upload_inputs, create_element (AUTO+teeth+delete-last),")
    print("select_saved_element, set_settings_1080, generate_once, run_motion_control. Spec: methods/01_motion_control/HOLEAI_PORT_SPEC.md")
