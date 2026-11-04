"""Verify retained public reference source and compiled runtime without exposing workspace data."""
import hashlib
import json
import re
from pathlib import Path
from prepare_frontend import branded, saved_screen

root = Path(__file__).resolve().parents[1]
manifest = json.loads((root / "docs/frontend-provenance.json").read_text(encoding="utf-8"))
source = Path(manifest["originalEvidence"])
failures = []
for item in manifest["runtimeSources"]:
    original = source / item["source"]
    relative = Path(item["source"]).relative_to("offline")
    runtime = root / "public" / relative
    if not original.is_file() or hashlib.sha256(original.read_bytes()).hexdigest() != item["sha256"]:
        failures.append(item["source"])
        continue
    if not runtime.is_file():
        failures.append(str(runtime.relative_to(root)))
        continue
    raw = original.read_bytes()
    if original.suffix not in (".html", ".js", ".css", ".svg"):
        correct = runtime.read_bytes() == raw
    else:
        expected = branded(raw.decode("utf-8"))
        # Existing documented branding/local extensions, not new chatbot settings.
        if relative.as_posix() == "demo-app/assets/index-DjzBP_OQ.js":
            expected = expected.replace('"Never admits to being an AI or a bot"', '"Identifies AI assistance honestly when asked"')
            expected = expected.replace('messages.",soon:!0}', 'messages.",soon:!1}')
            expected = expected.replace('Saved now, used later. The engine stores list settings today and starts applying them in a later release. Until then every fan gets the page settings.', 'Saved list settings apply to HoleAI drafts immediately. If a fan belongs to several customized lists, the first matching list in the saved order applies.')
            expected = expected.replace('"Rolling out"', '"Local rules"')
        if original.suffix == ".html":
            expected = re.sub(r'<script[^>]+offline-guard[^>]*></script>', '', expected)
            if relative.as_posix() == "demo-app/index.html":
                expected = expected.replace('<head>', '<head><link rel="icon" href="/holeai-mark.svg"><script src="/holeai-bridge.js"></script>')
        # The existing Windows save can double blank lines from CRLF input.
        # Preserve every nonempty line exactly; do not normalize words or code.
        actual = runtime.read_text(encoding="utf-8")
        correct = [line for line in actual.splitlines() if line.strip()] == [line for line in expected.splitlines() if line.strip()]
    if not correct:
        failures.append(str(runtime.relative_to(root)))
for item in manifest["htmlCopies"]:
    original = source / item["source"]
    if not original.is_file() or hashlib.sha256(original.read_bytes()).hexdigest() != item["sourceSha256"]:
        failures.append(item["source"])
    copied = root / "public" / item["copy"]
    if not copied.is_file():
        failures.append(item["copy"])
    elif copied.read_text(encoding="utf-8") != saved_screen(branded(original.read_text(encoding="utf-8"))):
        failures.append(item["copy"])
report = {"prepared_runtime_assets_checked":len(manifest["runtimeSources"]),"captured_html_sources_checked":len(manifest["htmlCopies"]),"retained_html_copies_checked":len(manifest["htmlCopies"]),"failures":failures}
print(json.dumps(report))
if failures:
    raise SystemExit(1)
