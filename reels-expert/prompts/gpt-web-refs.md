# Optional GPT-web fallback for image-to-image reference work

The production default is the stateless image API. Use this fallback only when the operator explicitly
selects GPT Web. The Chrome extension can't `file_upload` local files, but it CAN paste, so it sends reference
images to native ChatGPT web by putting each on the clipboard and pasting it — reusing your
already-logged-in web session. Proven live (single + confirmed multi-image stacking).

## Fallback properties
- No separate Playwright login (clipboard uses your real, already-logged-in ChatGPT).
- No `file_upload` restriction (paste, not upload).
- Uses the native ChatGPT Web session and its current product behavior.

## The atomic op
`clients/clipboard_image.py` → `set_clipboard_image(path)` puts an image bitmap on the Windows
clipboard (PowerShell `-STA` + `Clipboard::SetImage`).

## Runtime flow (agent drives via the Codex-controlled browser extension)
Single image:
1. `set_clipboard_image(ref.png)`
2. extension: click composer → `key ctrl+v` → wait ~4s (image attaches as thumbnail)
3. extension: type the prompt → click send
4. wait for the "Image Modification Request" result → save it

**Multiple images (the storyboard flow: 2 model pics + 8 Gemini frames = 10):**
```
for img in [model1, model2, frame1..frame8]:
    set_clipboard_image(img)
    extension: key ctrl+v
    extension: wait 3-4s   # let ChatGPT attach it before the next paste
# all stacked in the composer, then:
extension: type storyboard prompt  ->  send
```
ChatGPT web accepts many attachments per message, so they stack. Paste one at a time (clipboard
holds a single image), with a short wait between pastes so each attaches before the next.

## Notes
- Keep each image reasonable size; ChatGPT handles typical reel frames/pics fine.
- If a paste doesn't attach: re-click the composer to focus it, then Ctrl+V again.
- The result image: read its src via the extension and save, or download from the message.
