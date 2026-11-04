# Hole AI → Kling Motion Control — PORT SPEC (extracted from legacy main.js, 2026-07-11)

Reverse-engineered from `C:/Users/Administrator/Documents/Hole AI/main.js` (9,735 lines). This is the
port bible for `core/kling_mc.py` (Playwright connect_over_cdp to the AdsPower Kling profile). Kling web is
an Element-UI app; selectors below are VERBATIM from the legacy code. Stagehand `.act()` calls are replaced
by the explicit selectors noted.

---

## FLOW: Kling FACIAL-ELEMENT creation with the operator's AUTO + teeth workflow — the second half of createFreshKlingFacialElement (main.js:4117). After the Motion Control image/video inputs are already loaded, this flow opens the "Create Element" dialog, uploads the approved face-swap as the PRIMARY (front-facing) reference, runs AI Multi-Shot, judges & confirms the best generated row, DELETES the last (rear) reference pic Kling auto-added, uploads the teeth/smile pic as the NEW last reference to unlock AUTO, verifies the upload via a dataset receipt, fills element fields + clicks the "Auto" description button, then clicks the element's "Generate" (Create Element) button. All steps are pure DOM (page.evaluate) or Playwright locator.setInputFiles — there are NO Stagehand page.act/observe/extract calls in these functions (the `stagehand` arg is passed but unused inside the element functions), so the port is a near 1:1 DOM reimplementation.

**Entry functions:** createFreshKlingFacialElement (orchestrator) — main.js:4117; element sub-flow at lines 4124-4142; openKlingPrimaryReferenceImageChooser — main.js:2389; openKlingCreateElementDialog — main.js:2413; uploadKlingPrimaryReferenceImage — main.js:3620; clickKlingAiMultiShot — main.js:2466; waitForKlingMultiShotRows — main.js:2748; selectKlingMultiShotRowAndConfirm — main.js:2762; deleteKlingRearReference — main.js:2798; uploadKlingAdditionalAngle (teeth upload + receipt) — main.js:2824; configureKlingElementFields — main.js:2860; clickExactKlingControl — main.js:2219; clickKlingCreateFacialElement — main.js:2913; createUniqueKlingElementName — main.js:2066; clickedAddImage inline (part of chooser) — main.js:2401

### Sequence
1. **Open the Create Element dialog. First dismiss session popups. Short-circuit: if body innerText already matches /Enter Name...Select Tag/ the dialog is open, return. Else click the 'Bind Facial Element' button.**
   - selector: `.bind-subject__button whose textContent matches /Bind Facial Element To Enhance Consistency/i`
   - note: openKlingCreateElementDialog:2413. dismissKlingAuthenticatedSessionPopups first.
2. **Poll up to 15000ms for the Create-Element tile to exist, then click it (must be visible: rect>2x2, display!=none, visibility!=hidden, text matches /Create Element/i). scrollIntoView center then click.**
   - selector: `.bind-subject-dialog__item.bind-subject-dialog__item--create`
   - note: Poll interval 350ms.
3. **Poll up to 15000ms until the dialog is ready: both the name input AND the upload-area center card exist.**
   - selector: `input.el-input__inner[placeholder="Enter Name"]  AND  .video-and-image-upload-area_center`
   - note: dialogReady gate at 2454-2457.
4. **Open the primary (front-facing) image chooser: dismiss popups, then click the upload card matching the label.**
   - selector: `.video-and-image-upload-area_center whose textContent matches /Add Front-Facing Image\/Character Video/i`
   - note: openKlingPrimaryReferenceImageChooser:2391. scrollIntoView center then click. wait 500ms after.
5. **Click the 'Add Image' dropdown menu item that pops up (skip if aria-disabled=true).**
   - selector: `li.el-dropdown-menu__item[role="menuitem"] whose trimmed textContent === 'Add Image'`
   - note: main.js:2401-2407. Error if missing: 'Kling Add Image popup item did not appear...'
6. **Set the front image file on the primary hidden file input, then poll up to 30000ms until upload finishes (no visible .uploading AND a result img present).**
   - selector: `INPUT: .main-reference input.el-upload__input[type="file"][accept*=".jpg"] (first). READY: .main-reference has no visible .uploading AND has '.upload-result img, .subject-upload-item-result img, img[src*="kimg"]'`
   - note: uploadKlingPrimaryReferenceImage:3620. setInputFiles(finalImagePath). wait 2500ms after.
7. **Click 'AI Multi-Shot'. Retry loop x3, each polling up to 20000ms for a VISIBLE .subject-create-complete-btn whose text matches /AI Multi-Shot/i; scrollIntoView center + click. Between retries dismiss popups. If popup reappeared after click (dismissed truthy), wait 800ms and retry.**
   - selector: `.subject-create-complete-btn (text /AI Multi-Shot/i, visible)`
   - note: clickKlingAiMultiShot:2466. On persistent miss throws a hard-refresh-recovery error with a diagnostic snapshot.
8. **Wait up to 120000ms for multi-shot result rows to finish: every row must have >=3 success images. Return rowCount when rowCount>0 and readyCount===rowCount.**
   - selector: `ROWS: .subject-create-complete-right .complete-box .complete-item ; READY per row: .complete-item-success img.main-img length >= 3`
   - note: waitForKlingMultiShotRows:2748. In diagnostic path timeout is 90000ms.
9. **Judge best row via chooseBestKlingMultiShotRow(page) (returns {rowNumber}), then select that row and Confirm.**
   - selector: `chooseBestKlingMultiShotRow — separate judging fn (not in this range)`
   - note: main.js:4133.
10. **Select the chosen row: index rows[rowNumber-1], click its .complete-item-select (fallback: the row itself), scrollIntoView center. wait 400ms.**
   - selector: `row = (.subject-create-complete-right .complete-box .complete-item)[rowNumber-1]; click .complete-item-select || row`
   - note: selectKlingMultiShotRowAndConfirm:2762.
11. **Click the dialog's 'Confirm' button (enabled: not disabled, aria-disabled!=true, trimmed text === 'Confirm').**
   - selector: `within (.subject-create-complete-right closest [role="dialog"],.el-dialog,.subject-create-complete) a button/[role=button] with text 'Confirm'`
   - note: Then poll up to 15000ms until dialog closed: NO .subject-create-complete-right AND .subject-upload-container present. wait 1800ms after.
12. **DELETE THE LAST (REAR) ELEMENT PIC KLING CREATED. Count result imgs first. Take the LAST .subject-upload-item that has a result img, dispatch mouseenter+mouseover to reveal toolbar, find the trash control, click it.**
   - selector: `ITEMS: .subject-upload-container .subject-upload-item (with .subject-upload-item-result img); rearItem = items[last]; TRASH: use[href="#icon-delete"] / use[xlink:href="#icon-delete"] closest a/button/[role=button], fallback last of (.image-operations-list > a, .image-operations-container a)`
   - note: deleteKlingRearReference:2798. This is the operator's 'we delete the last element pic it creates' step. Verify: poll up to 15000ms until result-img count === beforeCount-1.
13. **UPLOAD THE TEETH/SMILE PIC AS THE NEW LAST REFERENCE. Guard: teethReference file must exist (else 'A valid Teeth / Smile Reference is required before Kling Auto.'). Record beforeCount. Take the LAST file input in the upload container and setInputFiles(teethReference).**
   - selector: `INPUTS: .subject-upload-container .subject-upload-item input.el-upload__input[type="file"] ; use inputs.nth(count-1)`
   - note: uploadKlingAdditionalAngle:2824. Uploads teeth as the LAST reference image.
14. **Verify teeth upload + AUTO unlock. Poll up to 60000ms until ALL true: no visible .uploading in container; dialog text does NOT match /Analyzing Image/i; result-img count === beforeCount+1; the 'Auto' button is enabled. Then stamp a receipt onto the container dataset and return it.**
   - selector: `RESULT imgs: .subject-upload-container .subject-upload-item-result img ; ANALYZING: input[placeholder="Enter Name"] closest .el-dialog textContent /Analyzing Image/i ; AUTO btn: button.generic-button.secondary.small with trimmed text 'Auto' (enabled) ; RECEIPT: container.dataset.holeAiTeethUploadVerified = `${Date.now()}-${resultCount}-${basename}``
   - note: What UNLOCKS AUTO: teeth uploaded as last ref + Kling finishes analyzing (autoEnabled). Receipt object {receipt,resultCount,sourceName}. Timeout error: 'Kling did not verify the Teeth / Smile Reference upload within 60 seconds. Auto was blocked.'
15. **Generate unique element name (<=20 chars): sanitized 6-char prefix + base36 time tail + 6 hex random, joined by '-', sliced to 20.**
   - selector: `createUniqueKlingElementName(elementName) — main.js:2066`
   - note: e.g. 'holeai-<t>-<rand>'. Diagnostic path uses prefix 'diag'.
16. **configureKlingElementFields: re-verify receipt still matches container.dataset.holeAiTeethUploadVerified (else 'Kling Auto was blocked because the verified teeth-upload state was lost.'). Fill name input with name.slice(0,20).**
   - selector: `input.el-input__inner[placeholder="Enter Name"] (first) .fill(name)`
   - note: configureKlingElementFields:2860. Guard also rejects a missing receipt entirely.
17. **Click the exact controls 'No Voice' then 'Characters' (exact normalized-text match; if it's not a button/a/[role=button], click closest such ancestor or [tabindex]; scrollIntoView center).**
   - selector: `clickExactKlingControl — element whose normalized innerText === 'No Voice', then === 'Characters'`
   - note: clickExactKlingControl:2219. These set element type before Auto.
18. **CLICK THE AUTO DESCRIPTION BUTTON. Retry x3: poll up to 60000ms for enabled 'Auto' button; re-verify receipt still present (else abort); click Auto; then poll up to 30000ms until the description textarea has >=25 chars. Success breaks the retry loop.**
   - selector: `AUTO BTN: button.generic-button.secondary.small with trimmed text 'Auto' (not disabled, aria-disabled!=true) ; DESC FIELD: textarea[placeholder*="Describe the element key features"] value length >= 25`
   - note: Errors: disabled->'Kling Auto description button stayed disabled after the teeth reference upload.'; verification lost->'...teeth-upload verification disappeared.'; no text after 3 tries->'Kling Auto description did not generate text after three attempts.'
19. **Click the element's 'Generate' (Create Element) button — the visible button whose trimmed text === 'Generate' AND whose ancestor (within 20 levels) has text matching /Create Element/i AND contains input[placeholder="Enter Name"] (disambiguates from the Motion-Control Generate). Must be enabled. scrollIntoView center + click.**
   - selector: `button/[role=button] text 'Generate' whose ancestor matches /Create Element/i and contains input[placeholder="Enter Name"]`
   - note: clickKlingCreateFacialElement:2913. Error: 'Kling facial-element Generate button was not available.' wait 2500ms after, then ensureKlingFacialElementBound(page, uniqueName).

### Critical selectors
- `.bind-subject__button (text /Bind Facial Element To Enhance Consistency/i)`
- `.bind-subject-dialog__item.bind-subject-dialog__item--create`
- `input.el-input__inner[placeholder="Enter Name"]`
- `.video-and-image-upload-area_center (text /Add Front-Facing Image\/Character Video/i)`
- `li.el-dropdown-menu__item[role="menuitem"] (text === 'Add Image')`
- `.main-reference input.el-upload__input[type="file"][accept*=".jpg"]`
- `.main-reference .upload-result img, .subject-upload-item-result img, img[src*="kimg"]`
- `.subject-create-complete-btn (text /AI Multi-Shot/i)`
- `.subject-create-complete-right .complete-box .complete-item`
- `.complete-item-success img.main-img (>=3 per ready row)`
- `.complete-item-select`
- `Confirm button inside .subject-create-complete-right ancestor`
- `.subject-upload-container`
- `.subject-upload-container .subject-upload-item`
- `.subject-upload-container .subject-upload-item-result img`
- `use[href="#icon-delete"], use[xlink:href="#icon-delete"]`
- `.image-operations-list > a, .image-operations-container a`
- `.subject-upload-container .subject-upload-item input.el-upload__input[type="file"] (last)`
- `container.dataset.holeAiTeethUploadVerified (receipt marker)`
- `button.generic-button.secondary.small (text === 'Auto')`
- `textarea[placeholder*="Describe the element key features"]`
- `'No Voice' exact-text control`
- `'Characters' exact-text control`
- `'Generate' button whose ancestor matches /Create Element/i and contains input[placeholder="Enter Name"]`
- `input[placeholder="Enter Name"] closest .el-dialog (for /Analyzing Image/i text)`

### Guardrails
- Teeth-reference file MUST exist before upload — fs.existsSync(teethReference); else throws 'A valid Teeth / Smile Reference is required before Kling Auto.' (guarded twice: entry at 4119 and inside uploadKlingAdditionalAngle:2825).
- Upload-receipt firewall: after teeth upload, container.dataset.holeAiTeethUploadVerified is stamped with `${Date.now()}-${resultCount}-${basename}`. configureKlingElementFields re-checks it matches BEFORE filling fields AND again immediately before each Auto click. Any mismatch aborts Auto ('...verified teeth-upload state was lost' / '...verification disappeared').
- AUTO unlock gate: the 'Auto' button must be enabled (not disabled, aria-disabled!=true) AND result-img count === beforeCount+1 AND no visible .uploading AND dialog text not /Analyzing Image/i — all within 60000ms, else 'Kling did not verify the Teeth / Smile Reference upload within 60 seconds. Auto was blocked.'
- Auto-description success requires the description textarea to reach >=25 chars within 30000ms; up to 3 retries; else 'Kling Auto description did not generate text after three attempts.'
- Delete-verification: rear reference deletion is confirmed only when result-img count drops to beforeCount-1 within 15000ms, else 'Kling rear reference did not disappear after clicking trash.'
- Multi-shot readiness firewall: every row must have >=3 success imgs (img.main-img) before selection; timeout 'Kling AI Multi-Shot rows did not finish rendering.'
- Element name hard-capped to 20 chars (name.slice(0,20)) and createUniqueKlingElementName also slices to 20.
- Multi-shot confirm must close the dialog (no .subject-create-complete-right AND .subject-upload-container present) within 15000ms, else 'Kling AI Multi-Shot dialog did not close...'.
- Create-Element 'Generate' is disambiguated from Motion-Control Generate by requiring an ancestor with /Create Element/i text that contains input[placeholder="Enter Name"].
- AI-Multi-Shot has a 3x retry that re-dismisses the invalid switch-spaces popup between attempts; on final failure throws a hard-refresh-recovery error including a JSON diagnostic ({createElementOpen, primaryImagePresent, multiShotButtonPresent}).
- Whole element sub-flow sits inside a 3x recoveryAttempt loop in createFreshKlingFacialElement (4120), and each open dialog begins with dismissKlingAuthenticatedSessionPopups.
- Waits are load-bearing: 500ms after clicking the upload card (before Add Image), 2500ms after primary upload, 400ms after row select, 1800ms after confirm, 2500ms after Generate.

### Port to Python
Reimplement in Playwright connect_over_cdp against the AdsP\ower CDP endpoint; page = the Kling Motion Control tab. There are NO Stagehand .act/.observe/.extract calls in these element functions — every action is either page.evaluate(js) or a Playwright locator, so port them literally. Mapping: (1) page.evaluate(js) -> page.evaluate(\"() => {...}\") verbatim; keep the visibility helper (rect.width>2 && rect.height>2 && display!=none && visibility!=hidden [&& pointerEvents!=none for controls]). (2) page.locator(sel).setInputFiles(path) -> locator.set_input_files(path). For the PRIMARY image: click card '.video-and-image-upload-area_center' (text 'Add Front-Facing Image/Character Video') -> wait 0.5s -> click li.el-dropdown-menu__item text 'Add Image' -> set_input_files on '.main-reference input.el-upload__input[type=file][accept*=.jpg]' (nth 0). For TEETH: set_input_files on the LAST '.subject-upload-container .subject-upload-item input.el-upload__input[type=file]' (inputs.nth(count-1)). (3) Poll loops: replace `while Date.now()<deadline / await wait(ms)` with a Python loop using time.monotonic() and time.sleep(ms/1000) — DO NOT use Playwright auto-wait for these; the code intentionally polls custom DOM predicates. (4) THE RECEIPT FIREWALL must be preserved exactly: after a verified teeth upload, run page.evaluate to set container.dataset.holeAiTeethUploadVerified = `${Date.now()}-${resultCount}-${basename(teeth)}`, keep the returned receipt string in Python, and re-run the dataset-equality check (page.evaluate(expected => container.dataset.holeAiTeethUploadVerified===expected, receipt)) before filling fields and before each Auto click — if it fails, raise, do not proceed. (5) DELETE-REAR step: mouseenter+mouseover must be DISPATCHED via evaluate (Playwright hover may not fire Element-UI's hover toolbar reliably) targeting the LAST .subject-upload-item with a result img, then click the '#icon-delete' <use> ancestor (fallback last operations anchor); verify count-1. (6) Element name: port createUniqueKlingElementName (6-char sanitized prefix + base36 time tail + 6 hex random, slice 20) — use secrets.token_hex(4)[:6] and int(time.time()*1000) base36. (7) Name fill: locator('input.el-input__inner[placeholder=\"Enter Name\"]').first.fill(name[:20]). (8) 'No Voice'/'Characters'/exact-text clicks -> port clickExactKlingControl via evaluate (normalized-text equality + closest interactive ancestor). (9) AUTO button and final Create-Element 'Generate' -> keep the evaluate-based text+ancestor disambiguation exactly; the Generate ancestor must match /Create Element/i and contain input[placeholder=\"Enter Name\"]. (10) Reproduce every error string verbatim for parity/logging, and keep the 3x outer recovery loop plus dismissKlingAuthenticatedSessionPopups at each dialog open. Order is fixed: open dialog -> primary upload -> AI Multi-Shot -> wait rows -> judge+select+confirm -> DELETE rear -> teeth upload+receipt -> unique name -> configure fields (No Voice, Characters, Auto) -> click Create-Element Generate.

### Open questions
- chooseBestKlingMultiShotRow (main.js:4133) is outside the requested range — it returns {rowNumber} used at step 9/10; its judging logic (likely a vision/AI or heuristic pick) still needs extraction to port row selection.
- ensureKlingFacialElementBound (called at 4147 after Generate) handles post-create binding of the element back into Motion Control and its own error 'FACIAL_BIND_BLOCKED' — not in this range but required to complete the end-to-end flow.
- uploadKlingMotionInputsWithRecovery (4122) loads the finalImagePath + sourceVideoPath into Motion Control BEFORE the element dialog opens — its selectors (motion-video/human-image upload wrappers) are referenced in clearKlingMotionUploadInputs but the upload path itself is outside this range.
- The 'stagehand' argument is threaded into uploadKlingPrimaryReferenceImage but never used inside it (pure DOM) — confirm no other element step relies on Stagehand; from the read ranges none do.

---

## FLOW: Selecting / reusing a SAVED Kling facial element by id (per-avatar). The code decides fresh-vs-reuse at the caller (~8039-8218), then either short-circuits on an already-bound reusable browser tab, or opens the Kling "Bind Facial Element" library dialog, searches by elementId/elementName/displayName, matches a card in the DOM, clicks its checkbox, closes the dialog and verifies the avatar image is now bound to the Motion Control panel. If no saved match is ever found it throws "Kling element not found" and (unless fallback allowed) the caller stops rather than creating a new element.

**Entry functions:** closeKlingFacialElementPanels (main.js:2938); normalizeSavedKlingAvatar (main.js:2977); openKlingFacialElementLibrary (main.js:2992); selectSavedKlingFacialElement (main.js:3024); isKlingSavedElementStillBound (main.js:3145); createUniqueKlingElementName (main.js:2066); caller / fresh-vs-reuse decision runKlingMotionControlWorker (main.js:8039-8218); elementId resolution in normalizeSavedKlingAvatar (main.js:2979)

### Sequence
1. **RESOLVE identity: build the saved-avatar query list. normalizeSavedKlingAvatar reads elementId = avatar.klingElementId||elementId||facialElementId; elementName = klingElementName||elementName||displayName; displayName = displayName||name. queries = de-duped, trimmed, non-empty [elementId, elementName, displayName]. If queries empty -> throw 'Saved avatar missing element ID'.**
   - note: main.js:2977-2990 (elementId at 2979)
2. **DECIDE fresh-vs-reuse (caller). canTrySavedAvatar = payload.forceFreshAvatar !== true && savedAvatar.queries.length > 0. If false and no teeth reference -> throw. Only when canTrySavedAvatar do we attempt the saved-element path.**
   - note: main.js:8039-8043
3. **CHECK already-bound reusable tab: canReuseBoundElement = reusableWorker && record.boundAvatarKey===reusableKey && isKlingSavedElementStillBound(page). If true, SKIP the library entirely: re-upload motion inputs with preserveCharacterImage:true and mark reusedBoundElement (no dialog).**
   - selector: `.bind-subject__button img, .bind-subject__button .avatar img, .bind-subject__button .subject-avatar img`
   - note: main.js:8160-8177 + isKlingSavedElementStillBound 3145-3154; bound if that img exists OR bindButton text does NOT match /Bind Facial Element|Add/i
4. **OTHERWISE call selectSavedKlingFacialElement(page, savedAvatar). First dismissKlingAuthenticatedSessionPopups(page), then loop over each query in saved.queries.**
   - note: main.js:3024-3030
5. **OPEN library (openKlingFacialElementLibrary): dismiss popups; closeKlingFacialElementPanels(page); locate Bind button and click it. If bind button count==0 -> throw 'Kling Bind Facial Element control was not found.'**
   - selector: `.bind-subject__button`
   - note: main.js:2992-2997 (locator .bind-subject__button first())
6. **WAIT (<=15s poll, 350ms) for library ready. Ready if search input present. If instead a 'Create Element' dialog with a 'Select from History' control is showing, dispatch mouseenter/mousedown/mouseup + click on that control to switch to history view, then keep polling. Also accept presence of .bind-subject-dialog.**
   - selector: `input[placeholder="Search by element name"] (under .bind-subject-dialog__search); history control matched by text /^Select from History$/i; container .bind-subject-dialog`
   - note: main.js:2998-3018
7. **GET search input; if absent -> throw 'Kling facial-element library did not expose its search input.' Then searchInput.fill(query).**
   - selector: `.bind-subject-dialog__search input[placeholder="Search by element name"]`
   - note: main.js:3019-3033
8. **MATCH card (<=20s poll, 500ms). Enumerate cards, compute name (.bind-subject-dialog__item-name text), data ids, and full text. wanted = [elementId, elementName, displayName, query]. Prefer a card whose name/data/text EXACTLY equals any wanted (case-insensitive); else a card whose text CONTAINS the lowercased query. Break when match has avatarSrc or name. On timeout with no match: emit saved_avatar_dom_search_miss, closeKlingFacialElementPanels, continue to next query.**
   - selector: `.bind-subject-dialog__item:not(.bind-subject-dialog__item--create); name: .bind-subject-dialog__item-name; ids: data-id / data-element-id / data-key / dataset.id / dataset.elementId / dataset.element_id (also on descendants [data-id],[data-element-id]); img src via card img`
   - note: main.js:3036-3083
9. **SELECT the matched card by its stored index: scrollIntoView center, then click the checkbox (fallback: any button/[role=button]/[tabindex], fallback: the card itself). Capture name, img src, and data-element-id/data-id. If click reports not clicked -> closeKlingFacialElementPanels, continue.**
   - selector: `cards[index]; target = .bind-subject-dialog__item-checkbox || button,[role="button"],[tabindex] || card`
   - note: main.js:3086-3107
10. **CONFIRM/CLOSE dialog: click the dialog title's svg (close/confirm) to commit the binding.**
   - selector: `.bind-subject-dialog .bind-subject-dialog__title svg (dispatch synthetic MouseEvent click)`
   - note: main.js:3109-3112
11. **VERIFY bound (<=15s poll, 400ms): read the bound avatar image on the Bind button; success if its src === the selected card's img src, OR an image is present when no expected src was known. On success: closeKlingFacialElementPanels and RETURN the element result (createdNewElement:false, selectedFromDom:true, elementId/elementName/avatarSrc/query).**
   - selector: `.bind-subject__button img, .bind-subject__button .avatar img, .bind-subject__button .subject-avatar img`
   - note: main.js:3113-3139
12. **EXHAUSTED: if no query verified across all queries -> closeKlingFacialElementPanels and throw 'Kling element not found'. Caller catches; if forceFreshAvatar!==true and allowSavedAvatarFallbackCreate!==true it does NOT create a new element (stops); otherwise it falls through to the create-new-element flow that mints a fresh name via createUniqueKlingElementName.**
   - note: main.js:3140-3143; caller 8205-8219; create path uses createUniqueKlingElementName at 4139

### Critical selectors
- `.bind-subject__button`
- `.bind-subject-dialog`
- `.bind-subject-dialog__search input[placeholder="Search by element name"]`
- `.bind-subject-dialog__item:not(.bind-subject-dialog__item--create)`
- `.bind-subject-dialog__item-name`
- `.bind-subject-dialog__item-checkbox`
- `.bind-subject-dialog__title svg`
- `.bind-subject__button img`
- `.bind-subject__button .avatar img`
- `.bind-subject__button .subject-avatar img`
- `input.el-input__inner[placeholder="Enter Name"]`
- `.dialog__subject-create__header .header-close`
- `.bind-subject-dialog .bind-subject-dialog__title svg`
- `.confirm-dialog`
- `card data attrs: data-id / data-element-id / data-key / dataset.elementId / dataset.element_id`
- `text matchers: /^Select from History$/i, /Create Element/i, /Bind Facial Element|Add/i, /discard all changes[\s\S]*still close/i, 'Confirm'`

### Guardrails
- queries empty -> throw 'Saved avatar missing element ID' (selectSavedKlingFacialElement 3026)
- Bind control absent -> throw 'Kling Bind Facial Element control was not found.' (2996)
- search input absent -> throw 'Kling facial-element library did not expose its search input.' (3020)
- no card matched any query -> throw 'Kling element not found' (3142)
- closeKlingFacialElementPanels between failed queries and on success: confirmDiscard clicks 'Confirm' in .confirm-dialog matching /discard all changes ... still close/i, then closes create dialog (Enter Name close icon icon-close) and bind dialog title svg (2938-2975)
- match poll deadline 20s @500ms; library-ready poll 15s @350ms; bound-verify poll 15s @400ms
- reuse guard: isKlingSavedElementStillBound requires bound img OR bindButton text not matching /Bind Facial Element|Add/i (3145-3154)
- reuse only when reusableWorker && record.boundAvatarKey===reusableKey (8161-8163); on reuse, re-upload with preserveCharacterImage:true (8166)
- caller fatal-error passthrough regex (8208): /session with given id not found|target closed|page closed|browser has been closed|execution context was destroyed|motion upload failed|did not finish processing the motion video|file chooser|motion-video input|character-image input/ -> rethrow; else hardRefreshKlingMotionControl and (maybe) fall to create
- createUniqueKlingElementName: prefix stripped to [a-z0-9], <=6 chars (default 'holeai') + base36 time (last7) + 4 random bytes hex(6), whole capped to 20 chars (2066-2072)
- exact-match wins over contains-match; matching is case-insensitive on normalized (collapsed-whitespace) strings
- verify success also accepted when boundImage present but neither clickResult nor match had an avatarSrc (3125)

### Port to Python
Playwright connect_over_cdp to AdsPower page. Reimplement each JS page.evaluate as either an explicit locator action or a page.evaluate string (Playwright supports the same DOM code). Steps: (1) normalize: build queries=[elementId, elementName, displayName] de-duped/trimmed; raise if empty. (2) fresh-vs-reuse: only attempt saved path when not force_fresh_avatar and queries non-empty; if you keep a persistent tab, gate reuse on your own bound-key record AND a live check page.query_selector('.bind-subject__button img, .bind-subject__button .avatar img, .bind-subject__button .subject-avatar img') OR bind-button text not matching /Bind Facial Element|Add/i. (3) open library: close leftover panels (see closeKlingFacialElementPanels port below), page.locator('.bind-subject__button').first.click(); poll up to 15s for locator('.bind-subject-dialog__search input[placeholder=\"Search by element name\"]'); if a 'Create Element' dialog is up, click the element whose text == 'Select from History' to reach the history list. (4) search: search_input.fill(query). (5) match: poll <=20s; in page.evaluate enumerate '.bind-subject-dialog__item:not(.bind-subject-dialog__item--create)', read .bind-subject-dialog__item-name text + data-id/data-element-id/data-key/dataset + full text + img.src; pick exact (case-insensitive equals any of elementId/elementName/displayName/query) else contains(query); return the index. (6) select: in page.evaluate, cards[index].scrollIntoView, click .bind-subject-dialog__item-checkbox (fallback button/[role=button]/[tabindex]/card); capture img.src+data ids. (7) confirm: click '.bind-subject-dialog .bind-subject-dialog__title svg' (use element.click() or dispatch synthetic MouseEvent bubbles). (8) verify bound: poll <=15s comparing '.bind-subject__button img...' .src to captured card src; accept if equal or (image present and no expected src). Return {elementId, elementName, avatarSrc, selectedFromDom:True, createdNewElement:False}. On per-query miss -> close panels, next query; all miss -> raise 'Kling element not found'. There are NO Stagehand .act()/observe/extract calls in THIS flow — it is already pure DOM (page.evaluate + locator .click/.fill), so port 1:1; the only AI/Stagehand usage sits in the sibling upload/create paths (uploadKlingMotionInputsWithRecovery, uploadKlingPrimaryReferenceImage), not here. Port closeKlingFacialElementPanels: (a) confirmDiscard = find '.confirm-dialog' whose text matches /discard all changes[\\s\\S]*still close/i, click its enabled 'Confirm' button; (b) close create dialog via input.el-input__inner[placeholder=\"Enter Name\"] -> closest dialog -> '.dialog__subject-create__header .header-close' (or a visible svg use whose href includes 'icon-close'); (c) close bind dialog via '.bind-subject-dialog .bind-subject-dialog__title svg'; interleave ~300-700ms waits and run confirmDiscard twice. For create-new fallback, generate names with the createUniqueKlingElementName algorithm (prefix sanitized to [a-z0-9] max6, + base36 Date.now last7, + 4 random bytes hex first6, total capped 20).

### Open questions
- Card data-element-id attributes may be absent in current Kling UI (code has many dataset fallbacks and ultimately matches on visible name/text) — confirm which attribute Kling actually renders so id-based reuse is reliable rather than name-based.
- reusableKey / boundAvatarKey record lifecycle (klingReusableWorkers map, set near lines 1946-1970) governs cross-run tab reuse; a Playwright port needs its own persistent per-avatar bound-key store to benefit from the preserveCharacterImage fast path.
- The 'Select from History' branch implies the Bind button sometimes opens a Create dialog instead of the library directly — verify current Kling behavior to know whether that branch still fires.

---

## FLOW: Kling Motion Control generation submit (Hole AI legacy Electron/Stagehand → target for Playwright connect_over_cdp port). Page: https://kling.ai/app/video-motion-control/new (Element-UI SPA). End-to-end: (1) load shell + verify authenticated session, (2) upload DRIVING VIDEO (.mp4/.mov) into the motion-video input and FIRST-FRAME/character image (.jpg) into the character input, (3) create or reuse a bound facial Element, (4) open the settings popover and force resolution=1080p and outputs=1, (5) verify exactly ONE enabled Generate button (button.button-pay), (6) set a one-time JS guard and click Generate exactly once, (7) confirm submission by detecting a new .creation-stream-item / data-work-id card. A JS click-firewall (installKlingGenerationClickFirewall) is installed only in testMode/dryRun to hard-block any generate/submit click.

**Entry functions:** runKlingMotionControlJob orchestrator body ~L8117-8240 (goto→verify→upload→element→generate); gotoKlingMotionControlWithRecovery ~L4084; verifyKlingAuthenticatedSession ~L2348; dismissKlingAuthenticatedSessionPopups ~L2243; installKlingGenerationClickFirewall ~L2137 (isFacialElementControl ~L2142); clickExactKlingControl ~L2219; hardRefreshKlingMotionControl ~L2510; uploadKlingMotionInputs ~L3916 / uploadKlingMotionInputsWithRecovery ~L4039; clearKlingMotionUploadInputs ~L3644; createFreshKlingFacialElement ~L4117; openKlingCreateElementDialog ~L2413; openKlingPrimaryReferenceImageChooser ~L2389; uploadKlingPrimaryReferenceImage ~L3620; clickKlingAiMultiShot ~L2466; waitForKlingMultiShotRows ~L2748 / selectKlingMultiShotRowAndConfirm ~L2762; deleteKlingRearReference ~L2798 / uploadKlingAdditionalAngle ~L2824; configureKlingElementFields ~L2860 / clickKlingCreateFacialElement ~L2913; ensureKlingFacialElementBound ~L3224; configureKlingMotionGenerationSettings ~L2565; inspectKlingMotionGenerateReadiness ~L2650 / waitForKlingMotionGenerateReadiness ~L2668; clickKlingMotionControlGenerateOnce ~L2678; getKlingMotionGenerationSnapshot ~L2552

### Sequence
1. **navigate + wait for Motion Control shell ready**
   - selector: `document.querySelector('.video-motion-control') || (input.el-upload__input[type="file"][accept*=".mp4"] && ...accept*=".jpg") || /Motion Control/i on body`
   - note: gotoKlingMotionControlWithRecovery→waitForKlingMotionControlShell, waitUntil:'commit', 45s; 4 attempts
2. **verify authenticated session; dismiss false 'Welcome to Kling AI' login popup**
   - selector: `needsLogin=Boolean(document.querySelector('.user-profile.need-login')); welcomePopup=/Welcome to Kling AI/i.test(body.innerText); close via '.back-icon.right' containing use[href="#icon-close"]`
   - note: verifyKlingAuthenticatedSession: 3 attempts, reload between; throws 'Kling Stagehand profile is not authenticated...' / job maps to 'Kling login/session required'
3. **(testMode ONLY) install generation click-firewall**
   - selector: `blocks click/submit on any button/[role=button]/input[submit|button] whose label matches /\b(generate|submit)\b/i UNLESS isFacialElementControl (ancestor within 20 levels has /Create Element/i text AND input[placeholder="Enter Name"])`
   - note: window.__holeAiKlingClickFirewallInstalled guard; MutationObserver disables matching controls (disabled+aria-disabled+pointerEvents:none)
4. **locate upload inputs (poll up to 60s for both present)**
   - selector: `video: input.el-upload__input[type="file"][accept*=".mp4"] (first); image: input.el-upload__input[type="file"][accept*=".jpg"] (first)`
   - note: throws 'Kling motion-video input was not found by accept=".mp4,.mov"' / 'character-image input ... accept=".jpg,.jpeg,.png"'
5. **clear any previous uploads (unless preserving existing character image)**
   - selector: `wrappers '.motion-video-upload-wrapper' and '.human-image-upload-wrapper'; hover then click delete control use[href="#icon-delete"] (fallback: path d matching trash pattern /M8\.23328 1\.40002.../ near top-right toolbar)`
   - note: clearKlingMotionUploadInputs; hover to reveal toolbar via mouse.move + dispatched mouseenter/mouseover
6. **upload DRIVING VIDEO to motion-video input (3 retries)**
   - selector: `videoInput.setInputFiles(sourceVideoPath) on input.el-upload__input[type="file"][accept*=".mp4"]`
   - note: setUploadFileWithRetries, backoff 1200*attempt ms
7. **upload FIRST-FRAME / character image to image input (3 retries)**
   - selector: `imageInput.setInputFiles(finalImagePath) on input.el-upload__input[type="file"][accept*=".jpg"]`
   - note: skipped if preserveCharacterImage && existing '.human-image-upload-wrapper .result img'/'img.preview-background' already present
8. **wait until both uploads processed + bind panel ready (up to 120s, min 2.5s/6.5s)**
   - selector: `bindReady=Boolean(document.querySelector('.bind-subject__button')); video/image slot hasResult && !hasUploading; no visible '.uploading, .el-loading-mask, .is-loading'`
   - note: inspectUploadState; throws 'Kling did not finish processing the motion video and character image within 120 seconds'
9. **[FRESH ELEMENT PATH] open Create Element dialog**
   - selector: `click '.bind-subject__button' whose text /Bind Facial Element To Enhance Consistency/i → tile '.bind-subject-dialog__item.bind-subject-dialog__item--create' (/Create Element/i) → dialog ready when input.el-input__inner[placeholder="Enter Name"] && .video-and-image-upload-area_center`
   - note: openKlingCreateElementDialog; guarded by pageContains /Enter Name...Select Tag/i
10. **upload primary front-facing reference image**
   - selector: `card '.video-and-image-upload-area_center' (/Add Front-Facing Image\/Character Video/i) → dropdown li.el-dropdown-menu__item[role="menuitem"] text 'Add Image' → input '.main-reference input.el-upload__input[type="file"][accept*=".jpg"]'.setInputFiles; ready when '.main-reference .upload-result img, .subject-upload-item-result img, img[src*="kimg"]' and no '.uploading'`
   - note: openKlingPrimaryReferenceImageChooser + uploadKlingPrimaryReferenceImage
11. **generate AI Multi-Shot and pick best row**
   - selector: `button '.subject-create-complete-btn' (/AI Multi-Shot/i); rows '.subject-create-complete-right .complete-box .complete-item' ready when >=3 '.complete-item-success img.main-img'; select '.complete-item-select'; Confirm button text=='Confirm'`
   - note: clickKlingAiMultiShot→waitForKlingMultiShotRows→chooseBestKlingMultiShotRow (OpenAI vision)→selectKlingMultiShotRowAndConfirm; closes when '.subject-upload-container' present and no '.subject-create-complete-right'
12. **delete rear reference, upload teeth/smile reference, fill fields**
   - selector: `rear delete: '.subject-upload-container .subject-upload-item-result img' + use[href="#icon-delete"]; teeth input: '.subject-upload-container .subject-upload-item input.el-upload__input[type="file"]' (last).setInputFiles; name: input.el-input__inner[placeholder="Enter Name"].fill(name[:20]); then clickExactKlingControl('No Voice') + clickExactKlingControl('Characters'); Auto: button.generic-button.secondary.small text=='Auto'`
   - note: deleteKlingRearReference / uploadKlingAdditionalAngle (verified via dataset.holeAiTeethUploadVerified receipt) / configureKlingElementFields
13. **click Create Element 'Generate' (allowed past firewall)**
   - selector: `button/[role=button] text=='Generate' whose ancestor(<=20) has /Create Element/i && input[placeholder="Enter Name"]`
   - note: clickKlingCreateFacialElement; this is the firewall's isFacialElementControl exception
14. **bind the newly-created element to the motion job**
   - selector: `click '.bind-subject__button' → search '.bind-subject-dialog__search input[placeholder="Search by element name"]'.fill(name) → card '.bind-subject-dialog__item:not(.bind-subject-dialog__item--create)' whose '.bind-subject-dialog__item-name' == name → click card → close via '.bind-subject-dialog .bind-subject-dialog__title svg'`
   - note: ensureKlingFacialElementBound; success = '.bind-subject__button img' src === card avatar img src; else FACIAL_BIND_BLOCKED
15. **[SAVED ELEMENT PATH alt to 9-14] select existing saved element**
   - selector: `selectSavedKlingFacialElement(page, savedAvatar) via bind dialog search by element name`
   - note: used when canReuseBoundElement/savedAvatar; reuse detected by isKlingSavedElementStillBound
16. **open settings popover and force resolution + outputs**
   - selector: `trigger: '#setting-collect-placeholder .setting-collect-box .setting-select' matching /\b(?:720p|1080p)\s*·\s*\d+\b/; popover '.setting-collect-popover' with /Number of Outputs/i && '.option-tab-item.model_mode'; click '.option-tab-item.model_mode' text=='1080p' then '.option-tab-item.imageCount' text=='1'`
   - note: configureKlingMotionGenerationSettings; throws 'settings did not verify as 1080p · 1'
17. **verify settings summary == '1080p · 1'**
   - selector: `#setting-collect-placeholder .setting-select textContent matches /^1080p\s*·\s*1$/i`
   - note: hard gate before any Generate; poll up to 10s
18. **blur + scroll bottom Generate into view, wait for readiness**
   - selector: `document.body.click(); '.bottom-button'.scrollIntoView; readiness: exactly ONE enabled 'button.button-pay' (not disabled, aria-disabled!=true, pointerEvents!=none) AND boundElement '.bind-subject__button img/.avatar/.subject-avatar' present AND settings=='1080p · 1'`
   - note: waitForKlingMotionGenerateReadiness (20s) → 8s synchronization re-check (settings normalized to '1080p 1'); throws FINAL_SUBMIT_BLOCKED on mismatch
19. **snapshot existing generation cards BEFORE click**
   - selector: `'.creation-stream-item' containing /Motion Control/i; workIds from '.item-container[data-work-id]'`
   - note: getKlingMotionGenerationSnapshot — baseline to detect the new card
20. **set generate-once guard, then trusted-click Generate exactly once**
   - selector: `guard: if(window.__holeAiMotionGenerateClicked) abort; else set true. Then page.locator('button.button-pay') — assert count()===1 — .click()`
   - note: clickKlingMotionControlGenerateOnce; guard reset to false on any failure so retry is clean; count!=1 → FINAL_SUBMIT_BLOCKED
21. **confirm submission (poll 30s)**
   - selector: `after=getKlingMotionGenerationSnapshot; success if after.count>before.count OR a new data-work-id appears in '.item-container[data-work-id]'`
   - note: returns {workId, submissionKey}; on timeout returns confirmationPending:true (NOT counted as submitted)

### Critical selectors
- `https://kling.ai/app/video-motion-control/new`
- `input.el-upload__input[type="file"][accept*=".mp4"]`
- `input.el-upload__input[type="file"][accept*=".jpg"]`
- `.video-motion-control`
- `.user-profile.need-login`
- `/Welcome to Kling AI/i`
- `.back-icon.right`
- `use[href="#icon-close"]`
- `use[xlink:href="#icon-close"]`
- `.motion-video-upload-wrapper`
- `.human-image-upload-wrapper`
- `use[href="#icon-delete"]`
- `.bind-subject__button`
- `.bind-subject__button img, .bind-subject__button .avatar, .bind-subject__button .subject-avatar`
- `.bind-subject__button-text /Bind Facial Element To Enhance Consistency/i`
- `.bind-subject-dialog__item.bind-subject-dialog__item--create`
- `.bind-subject-dialog__item:not(.bind-subject-dialog__item--create)`
- `.bind-subject-dialog__item-name`
- `.bind-subject-dialog__search input[placeholder="Search by element name"]`
- `.bind-subject-dialog__title svg`
- `input.el-input__inner[placeholder="Enter Name"]`
- `input[placeholder="Enter Name"]`
- `.video-and-image-upload-area_center /Add Front-Facing Image\/Character Video/i`
- `li.el-dropdown-menu__item[role="menuitem"] (text 'Add Image')`
- `.main-reference input.el-upload__input[type="file"][accept*=".jpg"]`
- `.main-reference .upload-result img, .subject-upload-item-result img, img[src*="kimg"]`
- `.subject-create-complete-btn (text /AI Multi-Shot/i)`
- `.subject-create-complete-right .complete-box .complete-item`
- `.complete-item-success img.main-img`
- `.complete-item-select`
- `button text=='Confirm'`
- `.subject-upload-container`
- `.subject-upload-container .subject-upload-item-result img`
- `.subject-upload-container .subject-upload-item input.el-upload__input[type="file"]`
- `button.generic-button.secondary.small (text 'Auto')`
- `No Voice (exact text control)`
- `Characters (exact text control)`
- `button text=='Generate' inside Create Element dialog`
- `#setting-collect-placeholder .setting-collect-box`
- `.setting-select (text /(720p|1080p)\s*·\s*\d+/)`
- `.setting-collect-popover (/Number of Outputs/i)`
- `.option-tab-item.model_mode (text '1080p')`
- `.option-tab-item.imageCount (text '1')`
- `#setting-collect-placeholder .setting-select == '1080p · 1'`
- `button.button-pay`
- `.bottom-button`
- `.creation-stream-item (/Motion Control/i)`
- `.item-container[data-work-id]`
- `use[href="#icon-download"]`

### Guardrails
- Firewall installKlingGenerationClickFirewall (testMode ONLY): blocks any click/submit on controls labeled /\b(generate|submit)\b/i via capture-phase listeners + MutationObserver disabling; window.__holeAiKlingClickFirewallInstalled prevents double-install. EXCEPTION: isFacialElementControl (ancestor has /Create Element/i AND input[placeholder="Enter Name"]) stays clickable so element creation still works.
- Generate-once guard: window.__holeAiMotionGenerateClicked set true before click; if already true → throw 'FINAL_SUBMIT_BLOCKED: ... already clicked for this page'. Reset to false on count!=1 or click failure so recovery retries cleanly.
- button.button-pay MUST be exactly one enabled instance (locator.count()===1) or throw. inspectKlingMotionGenerateReadiness distinguishes structurallyReady (1 in DOM) vs ready (1 enabled) vs blockedByDiagnosticFirewall.
- Resolution firewall: settings MUST verify as '1080p · 1' (regex /^1080p\s*·\s*1$/i) before Generate; else throw 'settings did not verify as 1080p · 1. Paid Generate was blocked.' Re-verified after an 8s synchronization wait (normalized '1080p 1').
- boundElement gate: '.bind-subject__button img/.avatar/.subject-avatar' must exist at submit time or FINAL_SUBMIT_BLOCKED.
- Auth gate: verifyKlingAuthenticatedSession must pass (no '.user-profile.need-login', no 'Welcome to Kling AI', motion control present) else 'Kling login/session required'. 3 attempts w/ reload.
- Teeth-upload verification receipt: dataset.holeAiTeethUploadVerified on '.subject-upload-container' must match before pressing Auto/Create (prevents element creation without confirmed teeth reference).
- Submission confirmation: only treated as submitted if a NEW data-work-id or increased .creation-stream-item count appears within 30s; otherwise confirmationPending (do NOT recharge/retry as new submit).
- Timeouts: shell 45s; both-inputs-present 60s; upload processing 120s; multishot rows 120s; teeth upload 60s; settings popup 10s; readiness 20s + 8s sync; submission confirm 30s; hard refresh restore 120s.
- Recovery: on non-terminal errors createFreshKlingFacialElement retries up to 3x via hardRefreshKlingMotionControl (closes Create dialog, reload, re-verify auth, wait for .video-motion-control + both file inputs). Terminal errors (FINAL_SUBMIT/FACIAL_BIND_BLOCKED/already-clicked) are NOT retried.
- Error strings to preserve: 'FINAL_SUBMIT_BLOCKED:', 'FACIAL_BIND_BLOCKED:', 'Kling login/session required', 'Kling motion-video input was not found by accept=".mp4,.mov"', 'Kling did not finish processing the motion video and character image within 120 seconds'.

### Port to Python
Playwright(async) over connect_over_cdp to the AdsPower browser; grab the existing page whose URL matches kling.ai/app/video-motion-control (or page.goto the URL). All page.evaluate blocks port 1:1 to page.evaluate(js_string) — they are pure DOM JS, no Stagehand. NO page.act/observe/extract are used in THIS flow (Hole AI already reduced everything to explicit selectors); the only 'AI' step is chooseBestKlingMultiShotRow which calls OpenAI vision on a screenshot to pick a row 1..N — replace with your own scorer or just pick row 1 / highest-quality; the actual DOM action is deterministic (click nth '.complete-item-select'). Concrete mappings: file uploads → locator.set_input_files (video: input.el-upload__input[type=file][accept*=\".mp4\"] .first, image: [accept*=\".jpg\"] .first, primary: .main-reference input...[accept*=\".jpg\"], teeth: last of .subject-upload-container .subject-upload-item input.el-upload__input[type=file]). Generate → page.locator('button.button-pay'); assert count()==1 then .click(). Text-labeled controls (No Voice, Characters, Auto, Confirm, Generate, Add Image, 1080p, 1) → replicate clickExactKlingControl: evaluate over button/[role=button]/a/div/span, normalize whitespace+lowercase, exact-match visible element, closest clickable, scrollIntoView+click (Playwright get_by_text exact=True is a close substitute but keep the visibility filter rect>2px). Settings: click .setting-select trigger, wait .setting-collect-popover with 'Number of Outputs' + .option-tab-item.model_mode, click .option-tab-item.model_mode=='1080p' then .imageCount=='1', poll #setting-collect-placeholder .setting-select until '1080p · 1'. Implement window.__holeAiMotionGenerateClicked as a real page.evaluate guard (or a Python-side bool) — must reset on failure. Implement the firewall via page.add_init_script / evaluate only when running a dry-run test. Popup dismissal (dismissKlingAuthenticatedSessionPopups) must run before/between steps — port the '.back-icon.right'+#icon-close close and the generic '.el-dialog__headerbtn'/[aria-label=Close] close. Submission detection: snapshot data-work-id set from '.item-container[data-work-id]' inside '.creation-stream-item' matching /Motion Control/i before click, poll 30s for a new id. Waits use asyncio.sleep; keep the min-ready delays (2.5s upload settle, 8s pre-generate sync). Hover-to-reveal delete toolbar needs real mouse moves: page.mouse.move to wrapper center then top-right (toolbarX=right-24, toolbarY=top+24) before dispatching the delete click.

### Open questions
- chooseBestKlingMultiShotRow (~L3880) uses OpenAI vision to score multishot rows — not read in full here; port needs a replacement selection policy (default: row 1) since our stack has no equivalent AI call inline.
- selectSavedKlingFacialElement (saved-avatar path, ~called L8179/8915) and isKlingSavedElementStillBound were not opened — if porting saved-element reuse, read those; the fresh-creation path (steps 9-14) is fully captured.
- The '.button-pay' label is not text 'Generate' — it is a structural class; confirm on live DOM that the motion-control primary submit is button.button-pay (code treats count===1 of this class as the single paid Generate).
- Firewall's generate/submit label regex would also block the Create-Element 'Generate'; that is why isFacialElementControl exception exists — verify the Create Element dialog still contains input[placeholder="Enter Name"] at click time in current Kling UI.
- Kling UI class names (Element-UI) may have shifted since this legacy code; validate .option-tab-item.model_mode / .imageCount and .setting-collect-popover against the current live app before relying on them.

---

## FLOW: Browser session + profile + auth for the Kling Motion Control automation. The legacy Electron app boots a Stagehand (Playwright-wrapped) LOCAL browser using Microsoft Edge pointed at a persistent user-data-dir profile, opens https://kling.ai/app/ (or .../video-motion-control/new), then proves the session is logged in by (a) dismissing a false "Welcome to Kling AI" login/welcome popup and (b) asserting DOM markers for a logged-in Motion Control page. Profiles are file-copied from a verified login template into disposable per-worker runtime dirs so concurrent jobs never share a locked Chromium profile.

**Entry functions:** markKlingProfileAuthenticated (1423) — writes .holeai-kling-authenticated marker file with Date.now() into profileDir; newestVerifiedKlingProfile (1429) — picks newest profile dir that has BOTH the auth marker and a 'Local State' file, from candidates kling-stagehand-edge-profile then kling-stagehand-profile; copyKlingProfileTemplate (1457) — recursive copy of a login template into a target dir, skipping Singleton*/LOCK/chrome.pid/*.journal/*.shm/*.wal, retrying up to 4x on EBUSY/EPERM/EACCES; cleanupKlingBrowserProfileLocks (1503) — deletes Singleton*, DevToolsActivePort, LOCK, LOCKFILE, chrome.pid from a profile dir; pruneOldKlingRuntimeProfiles (1521) — deletes runtime worker profiles older than 3 days; prepareKlingWorkerRuntimeProfile (1535) — makes automation/kling-stagehand-runtime-profiles/worker-<ts>-<rand>, copies from newestVerifiedKlingProfile()||edge-profile, re-marks it authenticated, cleans locks; getStagehandPageUrl (1567), cleanupKlingBlankTabs (1576) — closes about:blank / edge://newtab / chrome://newtab tabs, keeping one http page; getKlingStagehand (1605) — cached-per-profile Stagehand launcher (login vs worker), 3 launch attempts; getKlingStagehandPage (1680) — returns {stagehand, page}, selects active http page or opens motion-control URL; dismissKlingAuthenticatedSessionPopups (2243) — closes false 'Welcome to Kling AI' / sign-in / switch-spaces modals; verifyKlingAuthenticatedSession (2348) — asserts logged-in Motion Control DOM, retries with reload; uploadKlingMotionInputs (3916) — first real consumer: bringToFront, dismiss popups, verify session, wait for upload inputs; IPC entry (~6697) — getKlingStagehandPage({klingUrl, visible:true}) then verifyKlingAuthenticatedSession(page) → boolean for 'Open Kling Login' button

### Sequence
1. **Resolve/prepare the browser profile directory. login profile = <userData>/automation/kling-stagehand-edge-profile (persistent). worker profile = prepareKlingWorkerRuntimeProfile(): mkdir <userData>/automation/kling-stagehand-runtime-profiles/worker-<Date.now()>-<hex>, copy the newest verified login template into it, re-mark authenticated, delete lock files.**
   - note: newestVerifiedKlingProfile requires files '.holeai-kling-authenticated' AND 'Local State' present in the source dir. Auth marker filename = KLING_AUTH_MARKER = '.holeai-kling-authenticated' (main.js:314).
2. **Clean profile locks before launch: delete SingletonCookie, SingletonLock, SingletonSocket, chrome.pid, chrome-out.log, chrome-err.log, DevToolsActivePort, LOCK, LOCKFILE from profileDir.**
   - note: cleanupKlingBrowserProfileLocks (1503). Equivalent to AdsPower already owning the profile — our CDP browser is already unlocked, so this step is mostly N/A when connecting over CDP.
3. **Launch the browser via Stagehand env:'LOCAL' with Edge. new Stagehand({env:'LOCAL', keepAlive:true, model:{modelName:'openai/gpt-5.4-mini', apiKey}, selfHeal:true, cacheDir:<userData>/automation/stagehand-cache, localBrowserLaunchOptions:{headless:!visible, executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe' if it exists, userDataDir:profileDir, preserveUserDataDir:true, downloadsPath:<userData>/automation/kling-downloads, viewport:{width:1440,height:1000}}}); then await candidate.init(). 3 attempts with wait(1500*attempt) backoff.**
   - note: NOT CDP-based — it launches Edge locally with a persistent userDataDir. Requires an OpenAI API key (readOpenAiKey()); throws 'Add your OpenAI API key before starting Kling Stagehand.' if missing. Instances cached in klingStagehandByProfile[{login|worker}] (main.js:300).
4. **Acquire a usable page: pick context.pages() where url startsWith('http'), else pages[0], else context.newPage(klingUrl). If url not http, page.goto(klingUrl,{waitUntil:'domcontentloaded',timeoutMs:60000}). Then cleanupKlingBlankTabs to close blank/newtab tabs keeping this page.**
   - note: klingUrl default 'https://kling.ai/app/'; getKlingStagehandPage default 'https://kling.ai/app/video-motion-control/new'. Blank URLs closed: about:blank, edge://newtab(/), chrome://newtab(/).
5. **Dismiss the false 'Welcome to Kling AI' login/welcome popup (up to 4 passes, wait(500) between). Runs inside page.evaluate.**
   - selector: `Detect popup: any visible h1,h2,h3,div,span whose textContent matches /Welcome to Kling AI/i`
   - note: 'visible' = getBoundingClientRect width>2 && height>2 && display!=none && visibility!=hidden.
6. **Preferred close: click the exact close icon.**
   - selector: `.back-icon.right containing use[href="#icon-close"] or use[xlink:href="#icon-close"] → .click()`
   - note: This is the canonical Kling welcome-modal close button; port should click it first.
7. **Fallback close 1: walk up to 12 parents from the welcome text to find the modal (a parent whose innerText matches BOTH /Sign in with Google/i AND /Sign in with Apple/i), then among its buttons/[role=button]/[tabindex]/svg pick the visible control positioned in the top-right (rect.left >= modalLeft + 0.72*modalWidth AND rect.top <= modalTop + max(100,0.18*modalHeight)), nearest to top-right corner → .click().**
   - selector: `modal.querySelectorAll('button, [role="button"], [tabindex], svg')`
   - note: Geometric top-right heuristic replaces an AI/Stagehand click.
8. **Fallback close 2: document.elementFromPoint at (innerWidth-30,118),(innerWidth-30,90),(innerWidth-45,120); take the one whose closest button/[role=button]/[tabindex] has 20<=w<=100 and 20<=h<=100 → .click().**
   - selector: `document.elementFromPoint(window.innerWidth-30, 118) etc.`
   - note: Pixel-hit fallback for the X.
9. **Generic modal close (if no welcome text): find visible [role=dialog], .el-dialog, .generic-dialog, .modal, or body>div whose text matches /sign(?:ed)? in|switch spaces|Welcome to Kling AI/i, smallest area first; inside it click the element matching close criteria.**
   - selector: `popup.querySelectorAll('.el-dialog__headerbtn, [aria-label="Close"], [aria-label="close"], button, [role="button"], svg') where aria-label/title/text matches /^(close|×|x)$/i OR its <use> href matches /close/i; then .closest('button, [role="button"], .el-dialog__headerbtn').click()`
   - note: Element-UI standard dialog close is .el-dialog__headerbtn.
10. **Post-dismiss guard loop (5s): while document.body.innerText still matches /Welcome to Kling AI/i, re-click .back-icon.right (with #icon-close use) every wait(300).**
   - selector: `document.querySelector('.back-icon.right') with use[href="#icon-close"]`
11. **Verify authenticated session (verifyKlingAuthenticatedSession, up to 3 attempts). Each attempt: dismiss popups, then read state via page.evaluate.**
   - selector: `needsLogin = Boolean(document.querySelector('.user-profile.need-login')); welcomePopup = /Welcome to Kling AI/i on body.innerText; hasMotionControl = Boolean(.video-motion-control) OR Boolean(input.el-upload__input[type="file"][accept*=".mp4"]) OR /Motion Control/i on body text`
   - note: SUCCESS = !needsLogin && !welcomePopup && hasMotionControl → return true.
12. **If needsLogin: click the sign-in link, wait(1000), dismiss popups, wait(1200), re-check recovered state (same 3 hasMotionControl conditions AND no need-login AND no welcome text). If recovered → true.**
   - selector: `document.querySelector('.user-profile.need-login .user-profile-link, .user-profile.need-login').click()`
13. **If not verified and attempt<3: page.reload({waitUntil:'domcontentloaded',timeoutMs:60000}); wait(1200); loop. After 3 failed attempts → throw.**
   - note: Throw string: 'The Kling Stagehand profile is not authenticated after closing the false login popup and refreshing. Open Kling Login once.'
14. **Downstream consumers (e.g. uploadKlingMotionInputs 3916) then: page.bringToFront(), dismissKlingAuthenticatedSessionPopups, verifyKlingAuthenticatedSession, then poll up to 60s for upload inputs to exist.**
   - selector: `videos = input.el-upload__input[type="file"][accept*=".mp4"]; images = input.el-upload__input[type="file"][accept*=".jpg"]; wait until both counts>0`
   - note: Confirms the Motion Control lane is ready for file uploads.

### Critical selectors
- `.holeai-kling-authenticated  (KLING_AUTH_MARKER — profile auth marker filename)`
- `Local State  (Chromium profile file that must exist for a profile to count as a login template)`
- `.back-icon.right  (Kling welcome-modal close button container)`
- `use[href="#icon-close"]  and  use[xlink:href="#icon-close"]  (close X svg inside .back-icon.right)`
- `.user-profile.need-login  (logged-OUT indicator)`
- `.user-profile.need-login .user-profile-link  (sign-in link to click)`
- `.video-motion-control  (logged-in Motion Control page marker)`
- `input.el-upload__input[type="file"][accept*=".mp4"]  (motion/source-video upload input)`
- `input.el-upload__input[type="file"][accept*=".jpg"]  (character/reference image upload input)`
- `.el-dialog__headerbtn  (Element-UI standard dialog close button)`
- `[role="dialog"], .el-dialog, .generic-dialog, .modal, body > div  (generic popup containers)`
- `[aria-label="Close"], [aria-label="close"]  (close-button aria fallbacks)`
- `li.el-dropdown-menu__item[role="menuitem"] with text 'Add Image'  (primary reference add-image menu — openKlingPrimaryReferenceImageChooser)`
- `.video-and-image-upload-area_center containing /Add Front-Facing Image\/Character Video/i  (primary reference upload card)`
- `.human-image-upload-wrapper  and its .uploading / .result img / img.preview-background  (existing character image ready-state check)`
- `Text regexes: /Welcome to Kling AI/i, /Sign in with Google/i, /Sign in with Apple/i, /sign(?:ed)? in|switch spaces/i, /Motion Control/i`

### Guardrails
- Login-vs-logout firewall: session is only trusted when needsLogin(.user-profile.need-login) is ABSENT, welcome popup text is ABSENT, AND a Motion Control marker is PRESENT — all three must hold.
- Profile template validity gate: newestVerifiedKlingProfile only returns a dir containing BOTH '.holeai-kling-authenticated' AND 'Local State'; isolated job profiles (locked Cookies/History) are never used as templates.
- Concurrency isolation: every worker gets its own copied runtime profile (worker-<ts>-<hex>); locked files (Singleton*, *.journal/*.shm/*.wal, LOCK) are skipped on copy and deleted before launch so a locked Chromium DB never blocks a job.
- Launch retries: getKlingStagehand tries 3 times with wait(1500*attempt) backoff; on failure closes candidate with {force:true} and nulls the cache; final throw 'Could not start the visible Stagehand browser after 3 attempts: <msg>'.
- Copy retries: copyFileSync retried up to 4 attempts on EBUSY/EPERM/EACCES with a busy-wait of 150*attempt ms, then logs 'kling_profile_copy_skipped_locked_file' and skips.
- Popup dismissal: up to 4 passes with wait(500), plus a 5s guard loop re-clicking .back-icon.right while /Welcome to Kling AI/i persists.
- verifyKlingAuthenticatedSession: 3 attempts, page.reload(domcontentloaded, timeoutMs 60000) + wait(1200) between; throws a specific auth-failure message telling the operator to 'Open Kling Login once.'
- Timeouts: goto/reload use waitUntil:'domcontentloaded', timeoutMs:60000; upload-input readiness polled up to 60000ms; hard-refresh restore (2538) polled up to 120000ms then throws 'Kling Motion Control page did not restore after hard refresh.'
- Blank-tab hygiene: cleanupKlingBlankTabs closes about:blank/edge://newtab/chrome://newtab tabs but refuses to close the last remaining page unless allowClosingLast.
- Runtime-profile GC: pruneOldKlingRuntimeProfiles deletes worker profiles older than 3 days.
- OpenAI key precondition: throws 'Add your OpenAI API key before starting Kling Stagehand.' — this is ONLY needed because Stagehand's AI actions use it; the Motion Control flow itself uses explicit DOM selectors, so the port does not need it.

### Port to Python
Replace the whole Stagehand-LOCAL-Edge launch with Playwright connect_over_cdp to the AdsPower profile (mirror core/funnel_scan.py _adspower_page): start/attach the AdsPower browser for the target profile via AdsPower local API, get the ws/CDP endpoint, browser = playwright.chromium.connect_over_cdp(cdp_url), context = browser.contexts[0], page = existing http page or context.new_page(). AdsPower already owns a persistent, unlocked profile, so DROP the entire profile-management layer: prepareKlingWorkerRuntimeProfile, copyKlingProfileTemplate, cleanupKlingBrowserProfileLocks, newestVerifiedKlingProfile, the .holeai-kling-authenticated marker, and the 3x launch-retry loop are all replaced by 'pick the right AdsPower profile id'. Auth persistence is the AdsPower profile's own cookies/localStorage, not a copied Local State. DROP the OpenAI key requirement entirely — the flow below is fully deterministic DOM work; nothing here actually needs Stagehand .act()/observe()/extract(). \n\nPort the page acquisition: after connect, close blank tabs (url in {'', about:blank, chrome://newtab, chrome://newtab/, edge://newtab, edge://newtab/}) keeping one http page; if the kept page isn't on kling, page.goto('https://kling.ai/app/video-motion-control/new', wait_until='domcontentloaded', timeout=60000). \n\nPort dismissKlingAuthenticatedSessionPopups verbatim as a page.evaluate JS block (it's already pure DOM, no AI): loop 4x, each pass run the exact JS that (1) finds visible /Welcome to Kling AI/i text, (2) clicks .back-icon.right > use[href='#icon-close'], (3) else the top-right geometric button in the Google+Apple sign-in modal, (4) else elementFromPoint fallbacks, (5) else the generic .el-dialog__headerbtn/[aria-label=Close] close; break when it returns false; then the 5s guard loop. In Python, drive it with page.evaluate(js_string) returning a bool, time.sleep(0.5) between passes. \n\nPort verifyKlingAuthenticatedSession verbatim: 3 attempts, each: dismiss popups, then state = page.evaluate reading needsLogin(.user-profile.need-login), welcomePopup(/Welcome to Kling AI/i), hasMotionControl(.video-motion-control OR input.el-upload__input[type=file][accept*='.mp4'] OR /Motion Control/i). Success = not needsLogin and not welcomePopup and hasMotionControl. If needsLogin, click '.user-profile.need-login .user-profile-link, .user-profile.need-login', sleep, re-dismiss, re-check. Between failed attempts page.reload(wait_until='domcontentloaded', timeout=60000). Raise the same error if it never verifies — surface it to the operator as 'AdsPower Kling profile not logged in; log into Kling in that AdsPower profile once.' \n\nKeep all selectors byte-for-byte (Element-UI classes are load-bearing): input.el-upload__input[type=\"file\"][accept*=\".mp4\"], input.el-upload__input[type=\"file\"][accept*=\".jpg\"], .video-motion-control, .back-icon.right, use[href=\"#icon-close\"], .user-profile.need-login, .el-dialog__headerbtn. Where Stagehand would have used page.act('click the close button'), the code already provided the explicit selector fallbacks above — use those directly; there is no remaining AI action in this session/auth flow to translate. For file uploads later, use Playwright's set_input_files on the .el-upload__input inputs rather than any AI upload action.

### Open questions
- The port target uses AdsPower (Chromium) but the legacy launches Microsoft Edge with a Stagehand-managed userDataDir — confirm the Kling session cookies were logged in inside the AdsPower profile, since the .holeai-kling-authenticated/Local State template chain does not carry over.
- viewport was fixed at 1440x1000 for the geometric top-right-corner popup-close heuristic (step 7/8 pixel math). Confirm the AdsPower window size, or the elementFromPoint(innerWidth-30,118) fallbacks may miss; prefer the .back-icon.right selector path which is size-independent.
- The IPC layer (~6697) exposes an 'Open Kling Login' manual step for first-time auth; the Python port needs an equivalent one-time manual login into the AdsPower profile since we removed the copied login template.
- Model 'openai/gpt-5.4-mini' and selfHeal/cacheDir are only used by Stagehand AI actions elsewhere in the file — verify no Motion Control step downstream (beyond the ranges read) relies on page.act/observe/extract that would still need an LLM in the port.

---

## FLOW: Kling Motion Control DOWNLOAD-CAPTURE + JOB SUPERVISOR/WORKER. Two independent halves that share the same per-job JSON file (automationJobPath(jobId)) as state: (A) the SUBMISSION worker (submitKlingStagehandJob, ~L8032) which acquires 1 of 2 backend slots, opens a Stagehand/CDP browser tab, uploads the approved image + source reel, selects/creates the Kling facial Element, clicks Generate once, records the resulting workId, and sets state=kling_submitted; and (B) the DOWNLOADER check (ipc 'hole-ai-kling-stagehand-check', ~L8301) which polls that job's card by workId, detects completion (item-container + <video> + no queue text), opens the card download dropdown, toggles Without-Watermark, picks Video/MP4, waits for the file to land in the CDP download dir, copies it to <workspace>/kling-results, and sets state=kling_completed. A background supervisor tick (runSupervisorTick, ~L1340) drives retries and re-issues check_kling_job every 5 min for jobs stuck in kling_submitted/kling_processing. Concurrency is capped at 2 lanes (slots) via acquireKlingBackendWorkerSlot; hard cap KLING_MAX_WORKER_LANES=3.

**Entry functions:** acquireKlingBackendWorkerSlot(limit=2) — L348 (slot semaphore, in-memory Set klingBackendWorkerActiveSlots + waiter queue); releaseKlingBackendWorkerSlot(slotId) — L375 (frees slot, hands off to next waiter via queueMicrotask); updateKlingJobWorker(jobId, patch) — L1387 (merges patch into job JSON, stamps klingWorkerHeartbeatAt+updatedAt); recoverStaleKlingSubmissionJobs() — L1400 (scans jobs, resets orphaned submitting_kling to ready_for_kling/failed); waitForKlingDownload(downloadsPath, existingPaths, timeoutMs=60000) — L2087 (polls dir for new non-partial file >0 bytes every 500ms); listDownloadedFiles(dir) — L2075 (reads dir, filters out .crdownload/.tmp/.part, sorts newest first); inspectLatestKlingGenerationCard(page, preferredWorkId) — L3424 (completion detection); scrollKlingGenerationCardIntoView(page, preferredWorkId, maxScrolls=12) — L3396; downloadLatestKlingGeneration(page, downloadsPath, preferredWorkId) — L3447 (opens dropdown, picks MP4, returns downloaded path); captureKlingGenerationCards(page, preferredWorkId) — L3156; submitKlingStagehandJob(payload) — L8032 (the submission worker); ipcMain.handle('hole-ai-kling-stagehand-check') — L8301 (the downloader/poller); runSupervisorTick() — L1340 (background supervisor: retries + re-checks kling_submitted)

### Sequence
1. **acquire concurrency slot (semaphore, max 2 lanes)**
   - note: acquireKlingBackendWorkerSlot(effectiveKlingConcurrency): iterate slotId 1..safeLimit; if klingBackendWorkerActiveSlots lacks it, add it and return {slotId,active,limit,waited:false}. If all taken, push a waiter{limit,resolve} and await. safeLimit=clamp(requested,1,KLING_MAX_WORKER_LANES=3), default 2. Also klingSubmissionLocks.add(jobId) as an in-process dup guard (L8052).
2. **preflight-validate the job JSON before doing browser work**
   - note: Requires current.winner.url (approved final image) and current.sourcePath existing on disk; state must be ready_for_kling or submitting_kling (unless payload.force). If saved-avatar mode is off, requires teethReference file to exist. Reject if current.klingSubmissionKey set or current.klingWorkerActive true (dup).
3. **arm 20-min watchdog + open browser worker tab**
   - note: watchdog=setTimeout(KLING_SUBMISSION_STALE_MS=20*60*1000) sets watchdogTimedOut and closes workerPage. Open isolated / reusable / shared Kling Stagehand page depending on ramSaver+savedAvatar. onKlingStep(step)=>updateKlingJobWorker(jobId,{klingStep:step}) writes progress into the job JSON.
4. **navigate to Motion Control page with retry**
   - selector: `https://kling.ai/app/video-motion-control/new`
   - note: gotoKlingMotionControlWithRecovery(..., {attempts:4}). payload.klingUrl overrides the default URL.
5. **verify Kling auth/session**
   - note: verifyKlingAuthenticatedSession(page); on failure set klingStep='Kling login/session required' and throw 'Kling login/session required'. On success markKlingProfileAuthenticated(profileDir).
6. **download approved final image to workspace**
   - note: finalImagePath = <dir(sourcePath)>/approved-final-image.png ; downloadRemoteFile(current.winner.url, finalImagePath). klingStep='downloading_approved_image'.
7. **upload character image + motion video, then select or create the Element**
   - note: uploadKlingMotionInputsWithRecovery(...,{attempts:3}); then selectSavedKlingFacialElement OR createFreshKlingFacialElement (uses teethReference + input[placeholder="Enter Name"] name field, name truncated to 20 chars in configureKlingElementFields L2868). Element-UI upload zones .subject-upload-container / .video-motion-control referenced elsewhere.
8. **click Generate exactly once, capture workId**
   - note: clickKlingMotionControlGenerateOnce(page) returns {submitted, submissionKey, submittedAt, workId, pendingSubmissionKey}. In testMode, installKlingGenerationClickFirewall(page) (L2137) blocks any button whose text matches /\b(generate|submit)\b/i so nothing is actually submitted.
9. **snapshot the generation cards and RETURN worker result**
   - selector: `.creation-stream-item`
   - note: captureKlingGenerationCards + persistKlingGenerationCardSnapshot. Return {state: submitted?'kling_submitted':'awaiting_kling_confirmation', workId, submissionKey, finalImagePath, klingElementResult, klingGenerationCardSnapshot}. Caller persists this into the job JSON.
10. **FINALLY: clear watchdog, release lock, clear worker-active flag**
   - note: clearTimeout(watchdog); klingSubmissionLocks.delete(jobId); rewrite job JSON with klingWorkerActive:false. NOTE: releaseKlingBackendWorkerSlot(slotId) is called in the finally (slot must be freed for the next lane).
11. **SUPERVISOR re-check trigger (separate tick loop)**
   - note: runSupervisorTick (L1358): find job in ['kling_submitted','kling_processing'] where now - (checkedAt||klingSubmittedAt) >= 5*60000, then sendSupervisorCommand('check_kling_job',{jobId}). This is the only thing that starts the downloader poll after submission.
12. **DOWNLOADER: short-circuit if already completed**
   - note: 'hole-ai-kling-stagehand-check' (L8305): if state==kling_completed and outputPath exists, return the existing bundle (re-stage reelFinisherBundle if needed). Otherwise proceed under runSerializedKlingDownloaderCheck (serialized — one downloader at a time).
13. **open downloader tab, go to MC page, install firewall**
   - selector: `https://kling.ai/app/video-motion-control/new`
   - note: createKlingDownloaderStagehandPage returns {stagehand,page,downloadsPath}. gotoKlingMotionControlWithRecovery(...,{attempts:3}); installKlingGenerationClickFirewall(page) so the poll never accidentally re-submits.
14. **require a confirmed workId else bail**
   - selector: `.item-container[data-work-id]`
   - note: preferredWorkId = current.workId || klingElementResult.workId || klingGenerationCardSnapshot.preferred.workId. If empty -> return state='awaiting_kling_confirmation' (refuses to grab the latest card because it could belong to another submission).
15. **scroll target card into view by workId**
   - selector: `.item-container[data-work-id]  (matched by getAttribute('data-work-id')===preferredWorkId, closest('.creation-stream-item'))`
   - note: scrollKlingGenerationCardIntoView: up to 12 scrolls of ~85% viewport height until the data-work-id item is found; card.scrollIntoView({block:'center'}).
16. **detect completion of the MC card**
   - selector: `.creation-stream-item  filtered by /Motion Control/i ; item=.item-container[data-work-id] ; video=.video-container video`
   - note: inspectLatestKlingGenerationCard (L3424): complete = Boolean(item && video && !pending) where pending = /queueing|creating|estimated wait|generating/i.test(cardText). If !complete -> return state='kling_processing'.
17. **open the download dropdown on the completed card**
   - selector: `use[href='#icon-download'] -> closest('button,[role=button],.el-tooltip__trigger') -> closest('[role=button][aria-haspopup=menu], .el-dropdown [role=button]')`
   - note: downloadLatestKlingGeneration (L3447): record `before` = set of existing files. Find card by /Motion Control/i + .item-container[data-work-id]===preferredWorkId (fallback last card). Fire mouseenter/mouseover/pointerdown/pointerup + click on the download trigger.
18. **in the dropdown, toggle Without Watermark ON**
   - selector: `ul.download-dropdown[role=menu] / .download-dropdown[role=menu] ; menuitem text /Without\s+Watermark/i ; switch = [role=switch], input[type=checkbox], .el-switch, .el-switch__core`
   - note: Poll up to 10x/200ms for a visible menu inside .el-popper/.el-dropdown__popper. If watermark item not aria-disabled and not already checked, click the switch and wait 300ms. isChecked reads input.checked / aria-checked / is-checked class.
19. **select the Video / MP4 menu item (not Before & After)**
   - selector: `.download-option-item-wrapper[role=menuitem] / li[role=menuitem] ; text includes 'video' && 'mp4' && NOT /Before\s*&\s*After/i`
   - note: Compute center rect and page.click(x,y); fallback to element.click(). If aria-disabled or not found -> throw 'Kling Video MP4 download menu item was not found.'
20. **wait for the downloaded file to appear**
   - note: waitForKlingDownload(downloadsPath, before, 60000): every 500ms, listDownloadedFiles filtered to exclude *.crdownload/*.tmp/*.part, find first path not in `before` with size>0; return it. After 60s throw 'Kling download did not complete within 60 seconds.'
21. **copy download to canonical output path + build finisher bundle**
   - note: outputPath = uniqueSavePath(<dir(sourcePath)>/kling-results, <safe sourceName>-kling.mp4); fs.copyFileSync(downloadedPath, outputPath); stageAutomationReelFinisherBundle(current, outputPath).
22. **RETURN completed + supervisor marks job done**
   - note: return {state:'kling_completed', completedAt, outputPath, downloadedPath, workId, reelFinisherBundle, klingGenerationCardSnapshot}. Caller writes this into the job JSON (state kling_completed is a terminal/done state per finishedStates set).

### Critical selectors
- `.creation-stream-item`
- `.item-container[data-work-id]`
- `.video-container video`
- `use[href='#icon-download'] (also xlink:href)`
- `.el-tooltip__trigger`
- `[role="button"][aria-haspopup="menu"]`
- `.el-dropdown [role="button"]`
- `ul.download-dropdown[role="menu"]`
- `.download-dropdown[role="menu"]`
- `.el-popper`
- `.el-dropdown__popper`
- `.download-option-item-wrapper[role="menuitem"]`
- `li[role="menuitem"]`
- `[role="switch"]`
- `input[type="checkbox"]`
- `.el-switch`
- `.el-switch__core`
- `input[placeholder="Enter Name"]`
- `.subject-upload-container`
- `.video-motion-control`
- `TEXT /Without\s+Watermark/i`
- `MP4 item test: text.includes('video') && text.includes('mp4') && !/Before\s*&\s*After/i`
- `completion pending regex: /queueing|creating|estimated wait|generating/i`
- `firewall block regex: /\b(generate|submit)\b/i`
- `partial-download exclude: /\.(crdownload|tmp|part)$/i`

### Guardrails
- CONCURRENCY: max 2 lanes. acquireKlingBackendWorkerSlot uses in-memory Set klingBackendWorkerActiveSlots (slotIds 1..limit) + FIFO waiter queue; hard ceiling KLING_MAX_WORKER_LANES=3. MUST releaseKlingBackendWorkerSlot(slotId) in finally.
- IN-PROCESS DUP LOCK: klingSubmissionLocks (Set of jobId) — submit throws 'This Kling job is already running' if present; also aioFmSubmissionLocks for AIO path.
- WATCHDOG: KLING_SUBMISSION_STALE_MS = 20*60*1000 (20 min). On timeout sets watchdogTimedOut, closes page, and assertWorkerAlive() throws 'Kling submission exceeded 20 minutes and was stopped.'
- STALE RECOVERY: recoverStaleKlingSubmissionJobs() — any job.state=='submitting_kling' NOT held in klingSubmissionLocks/aioFmSubmissionLocks is deemed stale and reset to (winner.url? 'ready_for_kling' : 'failed') with klingWorkerActive:false, klingStep:'recovered_stale_submission'. Heartbeat via klingWorkerHeartbeatAt.
- DOWNLOAD TIMEOUT: waitForKlingDownload = 60000ms, poll 500ms; error 'Kling download did not complete within 60 seconds.' Only counts files whose name is NOT *.crdownload/*.tmp/*.part and size>0.
- WORKID FIREWALL: downloader refuses to use the latest card unless a confirmed preferredWorkId is attached — returns 'awaiting_kling_confirmation' with summary '...could belong to another submission.' Prevents downloading someone else's video.
- CLICK FIREWALL: installKlingGenerationClickFirewall blocks any element whose text matches /\b(generate|submit)\b/i (window.__holeAiKlingClickFirewallInstalled). Installed on downloader tab + testMode so polling/checking never re-submits.
- SERIALIZED DOWNLOADER: check runs inside runSerializedKlingDownloaderCheck — only one downloader browser session at a time.
- SUPERVISOR RE-CHECK CADENCE: jobs in kling_submitted/kling_processing older than 5*60000ms (5 min) since checkedAt trigger check_kling_job. runSupervisorTick guarded by SUPERVISOR_TICK_MS interval + work-window + providerPausedUntil.
- RETRY/QUARANTINE: failed face-swap/recovery -> state='retry_scheduled' with nextRetryAt + supervisorRetryCount (route rotates faceSwap fallback models by retryCount); expired recovery window -> state='quarantined' + archiveJobOriginal. Supervisor only fires one retry when no active job.
- COMPLETION GATE: complete only when item-container(with data-work-id) AND <video> present AND text NOT matching /queueing|creating|estimated wait|generating/i.
- WATERMARK: must toggle 'Without Watermark' switch ON before selecting MP4 (checked-state verified via input.checked/aria-checked/is-checked).
- CDP session errors (/session with given id not found|target closed|page closed|browser has been closed|execution context was destroyed/) -> discard the reusable/downloader tab and rethrow.

### Port to Python
STACK: Python + Playwright connect_over_cdp to the AdsPower browser. Replace Electron/Stagehand as follows.\n\nSTATE STORE: The job JSON file (automationJobPath(jobId)) IS the shared state bus between submit worker and downloader. In Python keep the same shape and fields (see open_questions for the JOB SPEC). Fields the flow reads/writes: id/jobId, sessionId, state, sourcePath, sourceName, winner{id,url,selected}, candidates[], premadeAvatarReference{id,elementId/klingElementId,elementName/klingElementName,displayName}, teethReference, elementReferences[], forceFreshAvatar(bool), automationMode, workId, klingSubmissionKey, klingElementResult{...,workId,submissionKey,submittedAt}, klingGenerationCardSnapshot{preferred{workId}}, klingWorkerActive, klingStep, klingWorkerHeartbeatAt, klingWorkerStartedAt, klingLastError, checkedAt/klingSubmittedAt, outputPath, downloadedPath, completedAt, supervisorRetryCount, nextRetryAt, failureCategory, updatedAt.\n\nCONCURRENCY: replace the in-memory Set semaphore with asyncio.Semaphore(2) (or a slot Set if you need explicit slotIds for reusable tabs). Keep a jobId lock set to prevent duplicate workers. Free the slot in a finally.\n\nSTAGEHAND->SELECTORS: There are almost no page.act() AI calls in THIS flow — it's already raw DOM via page.evaluate. Port each page.evaluate(js) either as (a) page.evaluate(js_string) verbatim, or (b) idiomatic Playwright locators:\n - Completion: page.locator('.creation-stream-item', has_text='Motion Control'); within it locate('.item-container[data-work-id]') and '.video-container video'; complete = both exist AND innerText does NOT match /queueing|creating|estimated wait|generating/i. Match the specific card by data-work-id==preferredWorkId, fallback to last.\n - Scroll: loop up to 12x, scroll_into_view_if_needed on the matched item, else mouse.wheel by ~0.85*viewport.\n - Open dropdown: find the download <use href=#icon-download>, walk to closest button/[role=button][aria-haspopup=menu]; because Element-UI needs real hover, dispatch mouseenter/mouseover/pointerdown/pointerup then click (Playwright: locator.hover() then locator.click(), or page.evaluate the dispatch sequence exactly as legacy does).\n - Menu: wait (poll 10x/200ms) for a VISIBLE ul.download-dropdown[role=menu] inside .el-popper/.el-dropdown__popper. Toggle 'Without Watermark' switch if not checked (read input.checked/aria-checked). Then click the item whose text has 'video'+'mp4' and not 'Before & After'.\n\nDOWNLOAD CAPTURE: DO NOT rely on Playwright's download event alone (Kling triggers it via a menu dispatch that may not surface as a Playwright download in a CDP-attached AdsPower context). Port the legacy filesystem-poll: snapshot os.listdir(downloadsPath) BEFORE clicking MP4, then poll every 0.5s up to 60s for a NEW file that is not *.crdownload/*.tmp/*.part and size>0; that path is the result. (You must know the AdsPower/Chrome download dir — set it via CDP Page.setDownloadBehavior or read the profile's default Downloads.) Then copy to <dir(sourcePath)>/kling-results/<safeName>-kling.mp4 using a unique path.\n\nFIREWALLS TO REPLICATE: (1) Only download when a confirmed workId is attached — otherwise mark awaiting_kling_confirmation, never grab the latest card. (2) Install the generate/submit click firewall (inject the same JS that intercepts clicks matching /(generate|submit)/i) on the downloader/check tab so polling can't re-submit. (3) 20-min submission watchdog (asyncio.wait_for or a timer task that cancels the worker). (4) 60s download timeout. (5) Stale recovery pass on startup: any job left in submitting_kling with no live in-process lock -> reset to ready_for_kling (if winner.url) else failed.\n\nSUPERVISOR: a periodic async loop that (a) re-issues the downloader check for jobs in kling_submitted/kling_processing older than 5 min since checkedAt, and (b) fires one retry for the oldest retry_scheduled job whose nextRetryAt<=now, incrementing supervisorRetryCount and rotating the faceswap model. Serialize downloader checks with a single asyncio.Lock (runSerializedKlingDownloaderCheck equivalent).\n\nJOB STATES to model (state machine): ready_for_kling -> submitting_kling (worker active) -> kling_submitted (has workId) -> [supervisor 5-min re-check] -> kling_processing (still generating) -> kling_completed (downloaded, terminal). Side states: awaiting_kling_confirmation (submitted but no confirmed workId / needs decision), kling_test_ready (dry-run), retry_scheduled, quarantined, failed. Element name inputs must be truncated to 20 chars (configureKlingElementFields) / elementName payload sliced to 60 elsewhere.

### Open questions
- JOB SPEC exact fields are inferred from reads/writes (L9204-9269, L8032-8266, L1387) rather than a single schema/typedef — no formal type declaration exists in the file; confirm the full canonical shape against a real jobs/*.json on disk.
- clickKlingMotionControlGenerateOnce (returns workId/submissionKey/submittedAt) and uploadKlingMotionInputsWithRecovery internals were not read here — the exact upload selectors (.subject-upload-container / .video-motion-control / file-chooser interception via uploadThroughInterceptedFileChooser at L3563) need a dedicated pass to port the upload half precisely.
- How the AdsPower/CDP browser's download directory (downloadsPath from createKlingDownloaderStagehandPage) is configured was not read — must confirm whether it uses CDP Page.setDownloadBehavior or a fixed profile Downloads folder, since the whole capture depends on knowing that dir.
- captureKlingGenerationCards (L3156) / persistKlingGenerationCardSnapshot shape (klingGenerationCardSnapshot.preferred.workId) not fully read; only its consumers were seen.
- verifyKlingAuthenticatedSession implementation (what DOM/cookie it checks) not read — needed to port the auth gate.

---

## LIVE VALIDATION — 2026-07-11 (kling.ai "VIDEO 3.0", AdsPower profile k1ehk1ks)

Ran the port against the live UI over CDP. Findings:

**No selector drift** in the entry chain — the legacy selectors still match the current Kling web app.
Confirmed present/working live:
- Browser/auth: `verify_session` -> True (session restored from AdsPower-persisted cookies; hydrates after ~4s / a reload).
- Upload inputs: `input.el-upload__input[type=file][accept*=".mp4"]` (driving video) + `[accept*=".jpg"]` (first frame) — both resolve; uploads land (`.motion-video-upload-wrapper`, `.human-image-upload-wrapper`).
- Bind button: `.bind-subject__button` (text "Bind Facial Element To Enhance Consistency") — renders ONLY after BOTH uploads process.
- Create tile: `.bind-subject-dialog__item.bind-subject-dialog__item--create` (text "Create Element").
- Settings trigger: `#setting-collect-placeholder .setting-collect-box .setting-select` (summary text "<res> - <n>").
- Generate: `button.button-pay` (text "Generate").
- New: a model-version dropdown `.combo.version-select-root` ("VIDEO 3.0") exists now; not blocking.

**BUG FIXED — the 120s upload timeout.** `upload_inputs` gated readiness on `bind && !document.querySelector('.uploading, .el-loading-mask, .is-loading')`. On this page SOME element ALWAYS matches that busy selector, so `!busy` never cleared -> 120s timeout even though the bind panel was present. Fix: gate purely on `.bind-subject__button` being present + visible (it renders only after both uploads process). After the fix, `upload_inputs` clears in ~17s.

**set_settings_1080 IMPLEMENTED (was a stub) + live-verified -> "1080p - 1":**
- Resolution tabs: `.option-tab-item.model_mode` (child `.inner` text "720p"/"1080p"; active tab has `.active`).
- Number-of-Outputs tabs: `.option-tab-item.imageCount` (child `.inner` text "1".."4").
- Verify summary via regex on `#setting-collect-placeholder .setting-select` == "<res> - <n>".

**STILL UNVALIDATED (needs Kling credits + a teeth reference pic):** element-creation internals
(front-facing card -> AI Multi-Shot -> rows -> Confirm -> delete rear pic -> teeth upload -> AUTO unlock -> Generate),
MC generate submit + work-id confirm, and download-without-watermark. These require a real paid run.

---

## LIVE RUN #2 — 2026-07-11 (element-creation deep-dive, terms accepted)

Drove the real element-creation flow. The OUTER shell is fully live-validated; the element-creation UI has been
REVAMPED vs the Hole AI legacy. Fixes applied to core/kling_mc.py:

- **Consent gate (NEW, blocking):** first Create Element pops a 'Video Element Feature Usage Guidelines' dialog
  (iframe + Reject/Accept). Added `_element_terms_gate()`; auto-accept ONLY when config
  kling.motion_control.accept_element_terms=true (operator authorized 2026-07-11). Otherwise errors with a clear msg.
- **Trusted clicks:** `_click_by_text` now uses a real Playwright locator click (mousedown/up). A synthetic
  el.click() inside page.evaluate is NOT trusted and Kling's Element-Plus 'Create Element' tile ignored it.
- **Create form selectors CONFIRMED unchanged:** `input.el-input__inner[placeholder="Enter Name"]`,
  `.video-and-image-upload-area_center` (front card, role=button aria-haspopup=menu), dropdown
  `li.el-dropdown-menu__item` 'Add Image', `.main-reference input.el-upload__input[accept*=".jpg"]`.
- **Front-ref completion FIXED (existence-vs-visibility bug, same class as the upload-gate bug):** the
  `.uploading all-center` spinner persists in the DOM at display:none when done. Now wait for
  `.main-reference .upload-result img` to carry an http(s) src. Same fix applied to `_wait_auto_unlocked`.

**REMAINING (needs live derivation on the CURRENT UI, likely diverged from the legacy):** clicking `.subject-create-complete-btn`
('AI Multi-Shot N') opens a NEW `subject-create-complete` panel — `subject-create-complete-{header,price,container,left,right}`
+ footer with Confirm/Generate/Cancel — i.e. a COST-CONFIRM step BEFORE the shots generate (legacy expected rows immediately).
So the legacy tail (rows -> pick -> Confirm -> delete rear pic -> teeth as last ref -> AUTO -> name -> Generate) must be
re-derived against this panel. The operator's 'AUTO + teeth-as-last + delete-last-pic' technique may map differently now.

---

## LIVE RUN #3 — 2026-07-11 (rows work; native-dialog + identity-QC fixes)

- **Row structure CONFIRMED:** clicking `.subject-create-complete-btn` ('AI Multi-Shot') just generates rows (NO price gate — my earlier read was a premature break at 5s). Rows = `.subject-create-complete-right .complete-box .complete-item` (live: 3 rows, ~3 shots each); each shot `.complete-item-success img.main-img`; select via `.complete-item-select`; footer 'Confirm'.
- **NATIVE OS FILE DIALOG BUG (operator-reported) FIXED:** clicking the 'Add Image' el-upload trigger popped the Windows 'Open' picker (blocks automation + hijacks the operator's screen — the Kling AdsPower profile runs LOCALLY). Fix: `_choose_files()` wraps the trigger click in `page.expect_file_chooser()` so Playwright intercepts the chooser at CDP level and the OS dialog never shows. Apply this to EVERY Kling upload trigger.
- **BEST-ROW = IDENTITY QC (operator rule):** `_pick_best_row()` screenshots each row and identity-QCs vs the ORIGINAL front ref — face-embedding (identity_qc, if a backend is installed) else Gemini vision — and selects the best match. Configurable via dashboard `kling.motion_control.best_row` ('best' = auto-QC, or a fixed row number).
- **STILL TODO (needs one post-Confirm observation):** after Confirm, the reference-set container for delete-back-facing-pic + replace-with-teeth + AUTO + name + Generate (legacy `.subject-upload-container` selectors, unverified on the current UI). Note: the Kling profile runs on the operator's LOCAL machine, so live runs take over their screen — coordinate before firing.
