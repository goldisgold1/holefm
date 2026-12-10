"""Nov 30: a lips close-up came out as a head-and-chest shot because the first frame was zoomed out. The free pre-render check
now measures the camera distance (her face height share, first frame / source frame). Recorded only.
 F1 same size = 1.0 pass; half size = would fail; no face = unverified
 F2 the check carries the reading and its verdict does not change because of it
Stubs only: no model, no live state.   Usage: python tests/test_framing_1130.py"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="framing-"))
os.environ["HF_STATE_DIR"] = str(TMP)
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import prerender_check as PC  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


BOX = {"src": (0, 100, 300, 600), "same": (0, 120, 300, 620), "wide": (0, 100, 150, 340), "none": None}
PC.faces = lambda path: {"size": (720, 1000), "rects": [BOX[Path(path).stem]] if BOX[Path(path).stem] else [], "emb": None, "embs": []}
fn = getattr(PC, "framing", None)
check("F0 the measurement exists", callable(fn))
if callable(fn):
    a = fn("same.png", "src.jpg")
    check("F1 same distance = 1.0, pass", a.get("ratio") == 1.0 and a.get("would") == "pass", a)
    b = fn("wide.png", "src.jpg")
    check("F1 a face half as big = would fail", b.get("ratio") == 0.48 and b.get("would") == "fail", b)
    check("F1 no face = unverified, no verdict", "unverified" in fn("none.png", "src.jpg") and "would" not in fn("none.png", "src.jpg"))
    for n in ("wide.png", "src.jpg"):
        (TMP / n).write_bytes(b"x")
    PC.check_face = lambda ref, src=None: {"distance": 0.2, "faces": 1, "ok": True}
    PC.check_setting = lambda ref, src: {"ok": True, "ncc": 0.9, "dE": 1.0}
    r = PC.check(str(TMP / "wide.png"), str(TMP / "src.jpg"), "keep")
    # framing-counts-1202 (Vincent Dec 2): a much wider first frame now FAILS (tests/test_framing_counts_1202); with the switch off it is
    # recorded only, the rule this check was written for.
    os.environ["FACTORY_SETTINGS"] = str(TMP / "factory_settings.json")
    (TMP / "factory_settings.json").write_text('{"prerender_framing_counts": false}')
    r = PC.check(str(TMP / "wide.png"), str(TMP / "src.jpg"), "keep")
    check("F2 the check carries the reading; with the switch off the verdict stays pass", r["verdict"] == "pass" and (r.get("framing") or {}).get("would") == "fail", r)
    check("F2 the short summary carries it too", (PC.summary(r).get("framing") or {}).get("ratio") == 0.48, PC.summary(r))

print("\nFAILED: " + ", ".join(fails) if fails else "\nALL OK")
sys.exit(1 if fails else 0)
