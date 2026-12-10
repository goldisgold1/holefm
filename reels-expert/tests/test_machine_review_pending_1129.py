"""REVIEWER Nov 29: Stories / carousels waiting for a look are found even when nobody opened Review for hours (the list snapshot was
13 h old on the first live run, so nothing was judged). Fake Review views, temp state; nothing written live.
Usage: .venv/bin/python tests/test_machine_review_pending_1129.py"""
import base64, json, os, sys, tempfile, types
TMP = tempfile.mkdtemp(prefix="mrp-"); os.environ["MACHINE_REVIEW_STATE"] = TMP
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import machine_review as MR  # noqa: E402
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


img = os.path.join(TMP, "a.jpg"); open(img, "wb").write(b"x")
url = "https://x/media/h/" + base64.urlsafe_b64encode(json.dumps({"p": img}).encode()).decode().rstrip("=") + ".sig"
calls = []
sys.modules["review_queue"] = types.SimpleNamespace(
    stories_view=lambda p: calls.append("s") or {"items": [{"key": "story:k1", "both": ["b1"], "image": url}]},
    carousels_view=lambda p: calls.append("c") or {"items": [{"key": "carousel:j1", "job_id": "j1", "ec_id": "EC-1", "both": ["c1", "c2"],
                                                             "slides": [{"url": url}, {"url": url}]}]})
MR._only_model = lambda: "M1"
os.makedirs(os.path.join(TMP, "review_list_cache"), exist_ok=True)
old = os.path.join(TMP, "review_list_cache", "x.json"); json.dump({"stories": {"items": []}, "carousels": {"items": []}}, open(old, "w"))
os.utime(old, (1, 1))   # 50 years old
s = MR.pending_content("story"); c = MR.pending_content("carousel")
check("a stale snapshot does not hide waiting Stories", [i["id"] for i in s] == ["story:k1"] and s[0]["path"] == img, s)
check("a stale snapshot does not hide waiting carousels", [i["id"] for i in c] == ["carousel:j1|EC-1"] and c[0]["paths"] == [img, img], c)
check("the views are built at most once per kind per run", calls.count("s") <= 1 and calls.count("c") <= 1, calls)
print("\n" + ("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
