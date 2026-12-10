"""plain-1125b: Bird's-eye showed raw error text ("RuntimeError: fetch by Instagram link failed: yt-dlp ERROR") and codes (NC9)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import cluster_bank as CB  # noqa: E402
f = []
def ck(n, ok, g=None):
    print(("OK   " if ok else "FAIL ") + n + ("" if ok else f" got={g!r}")); f.append(n) if not ok else None
w = CB.cause_words("RuntimeError: fetch by Instagram link failed: yt-dlp: ERROR: 9", outage=False)
ck("C1 a download failure reads as plain words", w == "video download blocked by Instagram", w)
w = CB.cause_words("Gemini 402: prepayment credits are depleted", outage=True)
ck("C2 Gemini outage stays the payment line", w.startswith("Gemini credits"), w)
w = CB.cause_words("ValueError: something odd happened in x.py line 3", outage=False)
ck("C3 anything else never shows raw error text", w == "other errors", w)
print("ALL OK" if not f else f"{len(f)} FAILED"); sys.exit(1 if f else 0)
