"""tests for core/model_maker.py (builder MM, Nov 29 2026). Script-style, temp dirs and a stubbed WaveSpeed only: no live state is read for
writes, no paid call is made. Run: PYTHONDONTWRITEBYTECODE=1 .venv/bin/python tests/test_model_maker_1129.py
MM_RED_DIR=<dir> puts a broken copy of the module first on the path (the red run)."""
import io
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="mmtest-"))
for k, sub in (("MODEL_MAKER_STATE_DIR", "mm"), ("MODELS_STATE_DIR", "models"), ("MODELS_REFS_ROOT", "refs"), ("MODEL_MAKER_IMG_ROOT", "img"),
               ("PROOF_FRAMES_ROOT", "competitors"), ("MODEL_MAKER_MARKET_DIR", "market"), ("FINGERPRINTS_STATE_DIR", "fp"),
               ("MODEL_MAKER_INSPO_ROOT", "inspo")):
    os.environ[k] = str(TMP / sub)
    (TMP / sub).mkdir(parents=True, exist_ok=True)
os.environ["MODEL_MAKER_LOOKS_PATH"] = str(TMP / "model_looks.json")
(TMP / "model_looks.json").write_text('{"models": {}}')
sys.path[:0] = [str(ROOT / "core"), str(ROOT / "clients"), str(ROOT)]
if os.environ.get("MM_RED_DIR"):
    sys.path.insert(0, os.environ["MM_RED_DIR"])

from PIL import Image  # noqa: E402

(TMP / "models" / "models.json").write_text(json.dumps({"v": 1, "default": "M1", "accounts": {}, "log": [], "models": {
    "M1": {"id": "M1", "name": "Scarlett", "status": "live", "offer_source": "business_state", "team": {"executor": "claude"}},
    "M2": {"id": "M2", "name": "Testdraft", "status": "draft", "offer_source": "own", "offer": {}, "refs": {}, "team": {"executor": "claude"},
           "workshop": {"face": {"inspo": [{"handle": "anna.x", "code": "Dabc12345"}]}}},
    "M3": {"id": "M3", "name": "Livetwo", "status": "live", "offer_source": "own", "offer": {}, "refs": {}, "team": {"executor": "claude"}}}}))


def png(w=600, h=800, color=(200, 180, 170)) -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (w, h), color).save(b, "PNG")
    return b.getvalue()


for h in ("anna.x", "bea.y"):
    (TMP / "competitors" / h / "frames").mkdir(parents=True)
    (TMP / "competitors" / h / "frames" / "C1_0.jpg").write_bytes(png())
(TMP / "outside.jpg").write_bytes(png())
(TMP / "inspo" / "M2").mkdir(parents=True)
(TMP / "inspo" / "M2" / "Dabc12345.jpg").write_bytes(png())
(TMP / "market" / "sourcing.json").write_text(json.dumps({"reels": {
    "C1": {"creator": "anna.x", "views": 1000, "x": 2.0}, "C2": {"creator": "bea.y", "views": 500, "x": 1.0}}}))
(TMP / "market" / "market_space.json").write_text(json.dumps({"look": {"at": "2026-11-26T00:00:00Z", "groups": {
    "ML1": {"members": ["anna.x", "bea.y"], "name": "Blonde · Long hair · Curvy", "level": "fine", "status": "live"}}}}))

import model_maker as MM  # noqa: E402

SCHEMA = {}
for mid in MM.ALLOWED:
    props = {"prompt": {"type": "string"}, "aspect_ratio": {"type": "string", "enum": ["1:1", "3:4", "9:16"]},
             "resolution": {"type": "string", "enum": ["1k", "2k"], "default": "1k"},
             "output_format": {"type": "string", "enum": ["png", "jpeg", "gif"]}, "enable_web_search": {"type": "boolean"},
             "mask_image": {"type": "string"}}
    if mid.endswith("/edit"):
        props["images"] = {"type": "array", "items": {"type": "string"}, "maxItems": 14}
    SCHEMA[mid] = props

CALLS = []
MODE = {"submit": "ok", "list": "ok"}


def http(method, path, body, timeout):
    CALLS.append((method, path, body))
    if path == "/models":
        if MODE["list"] != "ok":
            raise ConnectionError("down")
        return 200, {"code": 200, "data": [{"model_id": m, "name": m, "base_price": 0.04, "description": "",
                                            "api_schema": {"api_schemas": [{"request_schema": {"properties": p, "x-order-properties": list(p)}}]}}
                                           for m, p in SCHEMA.items()] + [{"model_id": "other/model", "api_schema": {}}]}
    if path == "/model/pricing":
        return 200, {"data": {"unit_price": 0.042}}
    if method == "POST":
        if MODE["submit"] == "timeout":
            raise TimeoutError("read timed out")
        if MODE["submit"] == "402":
            return 402, {"message": "Insufficient balance"}
        if MODE["submit"] == "503":
            return 503, {"message": "busy"}
        if MODE.get("fail_on") and MODE["fail_on"] in str((body or {}).get("prompt")):
            return 400, {"message": "bad input"}
        return 200, {"data": {"id": "pred1", "status": "created", "outputs": []}}
    if path.startswith("/predictions/"):
        return 200, {"data": {"id": "pred1", "status": "completed", "outputs": ["https://cdn.example/out.png"]}}
    return 404, {}


MM.HTTP_HOOK = http
MM.UPLOAD_HOOK = lambda p: "https://up.example/" + Path(p).name
MM.DOWNLOAD_HOOK = lambda u: png(1024, 1024)
MM.SLEEP = lambda s: None
MM.SWITCH.write_text("on")

RES = []


def t(name):
    def deco(fn):
        CALLS.clear()
        MODE.update(submit="ok", list="ok")
        MODE.pop("fail_on", None)
        try:
            fn()
            RES.append((name, "PASS", ""))
        except AssertionError as e:
            RES.append((name, "FAIL", str(e)[:200]))
        except Exception as e:  # noqa: BLE001
            RES.append((name, "FAIL", f"{type(e).__name__}: {str(e)[:200]}"))
        return fn
    return deco


def refused(fn, *a, **k):
    try:
        fn(*a, **k)
    except (MM.Refused, PermissionError) as e:
        return str(e)
    raise AssertionError("not refused: " + repr(a)[:120])


def posts():
    return [c for c in CALLS if c[0] == "POST" and c[1] not in ("/model/pricing",)]


RID = iter(f"req-{i:04d}" for i in range(1000))
GOOD = "A picture of the woman with the face from images 1 and 2 and the body from image 3, as a portrait in a selfie style."


@t("minor check: explicit under-18 wording is caught")
def _():
    for bad in ("a teen girl", "schoolgirl outfit", "she is a minor", "a child model", "16 year old", "underage look",
                "aged 15", "looks 17 yo", "under 18", "Teenager vibes"):
        assert MM.minor_hit(bad), "missed: " + bad


@t("minor check: ordinary prompts pass")
def _():
    for ok in ("petite", "young woman", "college", "girl next door", "cute", "small frame", "make minor changes to the hair",
               "looks 5 years older", "a 25 year old woman", "late 20s look", "early 20s", "kidding aside, a playful smile", "21+"):
        assert MM.minor_hit(ok) is None, "tripped: " + ok


@t("generate: an under-18 prompt is refused before any WaveSpeed call")
def _():
    msg = refused(MM.generate, "M2", "nano-banana-2.1", {}, GOOD + " She is a teen.", "Vincent", request_id=next(RID))
    assert "under 18" in msg and not CALLS, (msg, CALLS)


@t("generate: his wording is never blocked by a word list")
def _():
    r = MM.generate("M2", "nano-banana-2.1", {}, GOOD + " in lingerie", "Vincent", request_id=next(RID))
    assert Path(r["image"]["file"]).is_file()


@t("generate: the prompt sent is exactly his text, nothing appended")
def _():
    r = MM.generate("M2", "nano-banana-2.1", {"aspect_ratio": "3:4"}, GOOD, "Vincent", request_id=next(RID))
    sent = [c for c in posts() if c[1] == "/google/nano-banana-2.1/text-to-image"]
    assert len(sent) == 1 and sent[0][2]["prompt"] == GOOD, sent
    assert "21+" not in sent[0][2]["prompt"]
    assert Path(r["image"]["file"]).is_file()


@t("generate: only Vincent")
def _():
    refused(MM.generate, "M2", "nano-banana-2.1", {}, GOOD, "Elle", request_id=next(RID))
    assert not CALLS


@t("generate: a live model is refused (first model and a later live one)")
def _():
    refused(MM.generate, "M1", "nano-banana-2.1", {}, GOOD, "Vincent", request_id=next(RID))
    refused(MM.generate, "M3", "nano-banana-2.1", {}, GOOD, "Vincent", request_id=next(RID))
    assert not CALLS


@t("generate: a model id off the allowlist is refused")
def _():
    refused(MM.generate, "M2", "openai/gpt-image-1.5/text-to-image", {}, GOOD, "Vincent", request_id=next(RID))
    refused(MM.generate, "M2", "other/model", {}, GOOD, "Vincent", request_id=next(RID))
    assert not posts()


@t("params: checked against the live schema (unknown key, hidden key, bad value)")
def _():
    MM.models(refresh=True)
    mid = "google/nano-banana-2.1/edit"
    refused(MM.check_params, mid, {"steps": 30})
    refused(MM.check_params, mid, {"enable_web_search": True})
    refused(MM.check_params, mid, {"mask_image": "https://x/y.png"})
    refused(MM.check_params, mid, {"aspect_ratio": "7:3"})
    refused(MM.check_params, mid, {"output_format": "gif"})
    assert MM.check_params(mid, {"aspect_ratio": "3:4", "resolution": "2k"}) == {"aspect_ratio": "3:4", "resolution": "2k"}


@t("pictures: only the market set, her kept inspos, or this flow's own")
def _():
    for bad in ("https://instagram.com/x.jpg", str(TMP / "outside.jpg"), "mk:anna.x:frames/../../outside.jpg", "mk:zed.q:frames/C1_0.jpg",
                "mk:anna.x:videos/C1.mp4", "mm:i000000000000", "in:Dzzz99999"):
        refused(MM.generate, "M2", "nano-banana-2.1", {}, GOOD, "Vincent", refs=[{"slot": "body", "id": bad}], request_id=next(RID))
    assert not posts(), posts()
    r = MM.generate("M2", "nano-banana-2.1", {}, GOOD, "Vincent", request_id=next(RID),
                    refs=[{"slot": "hair", "id": "in:Dabc12345"}, {"slot": "face", "id": "mk:anna.x:frames/C1_0.jpg"},
                          {"slot": "face", "id": "mk:bea.y:frames/C1_0.jpg"}])
    sent = posts()[-1]
    assert sent[1] == "/google/nano-banana-2.1/edit" and len(sent[2]["images"]) == 3, sent
    assert [x["slot"] for x in r["image"]["refs"]] == ["face", "face", "hair"]


@t("switch off: generate refuses and the routes answer 404")
def _():
    MM.SWITCH.unlink()
    try:
        refused(MM.generate, "M2", "nano-banana-2.1", {}, GOOD, "Vincent", request_id=next(RID))
        assert MM.api_get("Vincent", {})[1] == 404 and MM.api_post("Vincent", {"op": "generate"})[1] == 404
        assert MM.img_file({"draft": ["M2"], "id": ["in:Dabc12345"]}, "Vincent") is None
    finally:
        MM.SWITCH.write_text("on")
    assert not CALLS
    assert MM.api_get("Elle", {})[1] == 403


@t("once only: the same request id is sent once and replayed")
def _():
    rid = next(RID)
    a = MM.generate("M2", "gpt-image-2.6", {}, GOOD, "Vincent", request_id=rid)
    b = MM.generate("M2", "gpt-image-2.6", {}, GOOD, "Vincent", request_id=rid)
    assert len(posts()) == 1 and b.get("replayed") and a["image"]["id"] == b["image"]["id"], posts()


@t("once only: a submit with no answer is uncertain and never resent")
def _():
    rid = next(RID)
    MODE["submit"] = "timeout"
    refused(MM.generate, "M2", "gpt-image-2.6", {}, GOOD, "Vincent", request_id=rid)
    MODE["submit"] = "ok"
    msg = refused(MM.generate, "M2", "gpt-image-2.6", {}, GOOD, "Vincent", request_id=rid)
    assert len(posts()) == 1 and "never sent twice" in msg, (posts(), msg)
    assert any(r["request_id"] == rid and r["status"] == "uncertain" for r in MM.load()["ledger"])


@t("errors: balance short and WaveSpeed down say so plainly")
def _():
    MODE["submit"] = "402"
    assert "balance is too low" in refused(MM.generate, "M2", "gpt-image-2.6", {}, GOOD, "Vincent", request_id=next(RID))
    MODE["submit"] = "503"
    assert "down" in refused(MM.generate, "M2", "gpt-image-2.6", {}, GOOD, "Vincent", request_id=next(RID))


@t("ledger: every made picture has a row with WaveSpeed's price; today's spend sums it")
def _():
    before = MM.spend()["today_usd"]
    r = MM.generate("M2", "nano-banana-2.1", {}, GOOD, "Vincent", request_id=next(RID))
    row = [x for x in MM.load()["ledger"] if x.get("image") == r["image"]["id"]]
    assert row and row[0]["cost_usd"] == 0.042 and row[0]["prompt"] == GOOD and row[0]["model"].startswith("google/"), row
    assert abs(MM.spend()["today_usd"] - before - 0.042) < 1e-9


@t("refine: only a picture this flow made; extra market pictures only in body/hair/outfit/pose; his words sent as they are")
def _():
    own = MM.generate("M2", "nano-banana-2.1", {}, GOOD, "Vincent", request_id=next(RID))["image"]["id"]
    refused(MM.refine, "M2", "i999999999999", "shorter hair", "nano-banana-2.1", "Vincent", request_id=next(RID))
    refused(MM.refine, "M2", own, "new face", "nano-banana-2.1", "Vincent", refs=[{"slot": "face", "id": "mk:anna.x:frames/C1_0.jpg"}],
            request_id=next(RID))
    CALLS.clear()
    r = MM.refine("M2", own, "Keep her face; shoulder-length hair, white tee", "nano-banana-2.1", "Vincent",
                  refs=[{"slot": "outfit", "id": "mk:bea.y:frames/C1_0.jpg"}], request_id=next(RID))
    sent = posts()[-1]
    assert sent[1] == "/google/nano-banana-2.1/edit" and len(sent[2]["images"]) == 2 and r["image"]["parent"] == own, sent
    assert sent[2]["prompt"] == "Keep her face; shoulder-length hair, white tee", sent[2]["prompt"]


FACES = [{"slot": "face", "id": "mk:anna.x:frames/C1_0.jpg"}, {"slot": "face", "id": "mk:bea.y:frames/C1_0.jpg"},
         {"slot": "body", "id": "in:Dabc12345"}]


@t("step 1 prompt: the short template names each picture's role, his words appended, nothing else")
def _():
    p = MM.base_prompt("nano-banana-2.1", FACES, "freckles, warm smile")
    assert p == ("A picture of the woman with the face from images 1 and 2 and the body from image 3, as a portrait in a selfie style. "
                 "freckles, warm smile"), p
    g = MM.base_prompt("gpt-image-2.6", FACES + [{"slot": "hair", "id": "x"}])
    assert g.startswith("Selfie-style portrait of one woman. Face: images 1 and 2. Body: image 3.") and "Hair: image 4." in g, g
    refused(MM.base_prompt, "nano-banana-2.1", [{"slot": "face", "id": "a"}])
    MM.set_template("nano-banana-2.1", "Her, face from {face}, body from {body}{hair}{outfit}{pose}.", "Vincent")
    assert MM.base_prompt("nano-banana-2.1", FACES) == "Her, face from images 1 and 2, body from image 3."
    refused(MM.set_template, "nano-banana-2.1", "no slot here", "Vincent")
    MM.set_template("nano-banana-2.1", MM.BASE_TEMPLATES["nano-banana-2.1"], "Vincent")


@t("step 1: one click = 3 candidates, 3 once-only calls; a retry of the click pays nothing")
def _():
    rid = next(RID)
    r = MM.make_base("M2", "nano-banana-2.1", GOOD, FACES, "Vincent", request_id=rid)
    assert r["ok"] and len(r["images"]) == 3 and len(posts()) == 3, (r, len(posts()))
    r2 = MM.make_base("M2", "nano-banana-2.1", GOOD, FACES, "Vincent", request_id=rid)
    assert r2["images"] == r["images"] and len(posts()) == 3


@t("set: refused before a base is picked; uses ONLY her base picture; a failed step stops the set and keeps the rest")
def _():
    MM._mutate(lambda d: d["drafts"].get("M2", {}).pop("base", None))
    P3 = {"face": "face close-up of image 1", "body": "face with body of image 1", "sheet": "reference sheet of image 1"}
    refused(MM.make_set, "M2", "nano-banana-2.1", P3, "Vincent", request_id=next(RID))
    b = MM.make_base("M2", "nano-banana-2.1", GOOD, FACES, "Vincent", request_id=next(RID))["images"][0]
    refused(MM.pick_base, "M2", "i000000000000", "Vincent")
    MM.pick_base("M2", b, "Vincent")
    CALLS.clear()
    MODE["fail_on"] = "reference sheet"
    r = MM.make_set("M2", "gpt-image-2.6", P3, "Vincent", request_id=next(RID))
    MODE.pop("fail_on", None)
    sent = posts()
    assert [c[2]["prompt"] for c in sent] == [P3["face"], P3["body"], P3["sheet"]], [c[2]["prompt"] for c in sent]
    assert all(len(c[2]["images"]) == 1 for c in sent)
    assert not r["ok"] and set(r["made"]) == {"face", "body"} and "Body reference sheet failed" in r["error"], r
    st = MM.set_status("M2")
    assert st["set"]["from"] == b and not st["stale"] and len(st["set"]["slots"]["face"]) == 1
    n = len(posts())
    MM.make_set("M2", "gpt-image-2.6", P3, "Vincent", request_id=r["set"]["slots"]["face"][0]["request_id"].rsplit(".", 1)[0], steps=("face",))
    assert len(posts()) == n and len(MM.set_status("M2")["set"]["slots"]["face"]) == 1, MM.set_status("M2")["set"]["slots"]["face"]


@t("body tool: only this flow's pictures; history undo / redo / branch / original stay consistent; base edit marks the set stale")
def _():
    st = MM.set_status("M2")
    base = st["base"]
    refused(MM.body_edit, "M2", "mk:anna.x:frames/C1_0.jpg", {"chest": 1}, "Vincent", request_id=next(RID))
    refused(MM.body_edit, "M2", base, {"chest": 3}, "Vincent", request_id=next(RID))
    refused(MM.body_edit, "M2", base, {}, "Vincent", request_id=next(RID))
    assert "bust" in MM.body_instruction({"chest": 1}) and "keep her face" in MM.body_instruction({"hips": -1}).lower()
    CALLS.clear()
    e1 = MM.body_edit("M2", base, {"chest": 1}, "Vincent", request_id=next(RID))
    sent = posts()[-1]
    assert sent[1] == "/bytedance/seedream-v5.5/edit" and len(sent[2]["images"]) == 1, sent
    i1 = e1["image"]["id"]
    assert e1["history"]["cursor"] == i1 and e1["set_stale"], e1
    e2 = MM.body_edit("M2", base, {"waist": -1}, "Vincent", request_id=next(RID))
    i2 = e2["image"]["id"]
    assert e2["image"]["parent"] == i1
    h = MM.history("M2", base, "undo", "Vincent")["history"]
    assert h["cursor"] == i1 and h["redo"] == [i2]
    h = MM.history("M2", base, "redo", "Vincent")["history"]
    assert h["cursor"] == i2 and h["redo"] == []
    refused(MM.history, "M2", base, "redo", "Vincent")
    h = MM.history("M2", base, "go", "Vincent", to=i1)["history"]
    e3 = MM.body_edit("M2", base, {"hips": 1}, "Vincent", request_id=next(RID))
    assert e3["image"]["parent"] == i1 and e3["history"]["cursor"] == e3["image"]["id"]
    assert [s["parent"] for s in e3["history"]["steps"]] == [base, i1, i1]
    h = MM.history("M2", base, "original", "Vincent")["history"]
    assert h["cursor"] == base and not MM.set_status("M2")["stale"]
    refused(MM.history, "M2", base, "undo", "Vincent")
    refused(MM.history, "M2", base, "go", "Vincent", to="i000000000000")


@t("writer: his words go in as the brief; a timeout is 'did not answer' with no template fallback; prompts stored with the job id")
def _():
    seen = {}

    def ok(brief, images):
        seen.update(brief=brief, images=images)
        return '{"face": "close-up of image 1", "body": "selfie of image 1", "sheet": "sheet of image 1", "notes": "n"}'
    MM.WRITER_HOOK = ok
    job = MM.write_prompts("M2", "nano-banana-2.1", "warm smile, freckles", "Vincent")
    out = MM.run_writer("M2", job["job_id"])
    assert out["status"] == "done" and out["prompts"]["sheet"] == "sheet of image 1", out
    assert "warm smile, freckles" in seen["brief"] and len(seen["images"]) == 1
    stored = MM.load()["drafts"]["M2"]["writes"][job["job_id"]]
    assert stored["prompts"]["face"] == "close-up of image 1"

    def slow(brief, images):
        import subprocess
        raise subprocess.TimeoutExpired("codex", 300)
    MM.WRITER_HOOK = slow
    job = MM.write_prompts("M2", "nano-banana-2.1", "", "Vincent")
    out = MM.run_writer("M2", job["job_id"])
    assert out["status"] == "no_answer" and "did not answer" in out["error"] and not out.get("prompts"), out
    MM.WRITER_HOOK = lambda b, i: '{"face": "a teen girl", "body": "x", "sheet": "y"}'
    job = MM.write_prompts("M2", "nano-banana-2.1", "", "Vincent")
    assert MM.run_writer("M2", job["job_id"])["status"] == "no_answer"
    MM.WRITER_HOOK = None
    refused(MM.write_prompts, "M2", "nano-banana-2.1", "make her a schoolgirl", "Vincent")


@t("pick: face / body / sheet land as face_close / identity / sheet through the existing writer; draft only")
def _():
    st = MM.set_status("M2")
    f = st["set"]["slots"]["face"][0]["image"]
    bo = st["set"]["slots"]["body"][0]["image"]
    spec = MM.draft_spec([], "blonde, long hair, curvy", tops={})
    spec = MM.spec_set(spec, "age", "late_20s")
    spec = MM.spec_set(spec, "face", "soft")
    MM.save_spec("M2", spec, "Vincent")
    refused(MM.pick, "M3", {"face": f}, "Vincent")
    refused(MM.pick, "M2", {"face": f}, "Elle")
    refused(MM.pick, "M2", {"face": "i000000000000"}, "Vincent")
    assert not (TMP / "refs" / "M3").exists()
    r = MM.pick("M2", {"face": f, "body": bo}, "Vincent", persona="everyday")
    assert (TMP / "refs" / "M2" / "face_close.jpg").is_file() and (TMP / "refs" / "M2" / "identity.jpg").is_file(), r
    lk = json.loads((TMP / "model_looks.json").read_text())
    assert lk["fixed"]["M2"]["age"] == "late_20s" and lk["models"]["M2"]["codes"]["build"] == "curvy", lk
    import models as M
    assert M.get("M2")["hair_words"] == "long blonde hair", M.get("M2").get("hair_words")


@t("pick (ap1129MX): a later pick keeps the slots picked earlier in the record compare() shows")
def _():
    st = MM.set_status("M2")
    f = st["set"]["slots"]["face"][0]["image"]
    bo = st["set"]["slots"]["body"][0]["image"]
    MM.pick("M2", {"face": f}, "Vincent", persona="everyday")
    MM.pick("M2", {"body": bo}, "Vincent", persona="everyday")
    pics = (MM.compare("M2").get("picked") or {}).get("pics") or {}
    assert pics.get("face") == "mm:" + f and pics.get("body") == "mm:" + bo, pics


@t("compare (ap1129MX): refined pictures are listed under the picture they came from")
def _():
    own = MM.generate("M2", "nano-banana-2.1", {}, GOOD, "Vincent", request_id=next(RID))["image"]["id"]
    r = MM.refine("M2", own, "shorter hair", "nano-banana-2.1", "Vincent", request_id=next(RID))
    rows = (MM.compare("M2").get("refined") or {}).get(own) or []
    assert [x["id"] for x in rows] == [r["image"]["id"]], rows


@t("compare (ap1129MX): background runs still running are listed, finished ones are not")
def _():
    real = MM.spawn
    MM.spawn = lambda args: None
    try:
        b = MM.api_post("Vincent", {"op": "body", "draft": "M2", "image": MM.set_status("M2")["base"], "controls": {"chest": 1},
                                    "family": "seedream-5.5", "request_id": next(RID)})
    finally:
        MM.spawn = real
    assert b[1] == 200, b
    rid = b[0]["run"]["run"]
    runs = MM.compare("M2").get("runs") or []
    mine = [x for x in runs if x.get("run") == rid]
    assert mine and mine[0]["kind"] == "body" and mine[0]["image"] == MM.set_status("M2")["base"] and mine[0].get("request_id"), runs
    MM.do_run("M2", rid)
    assert not [x for x in (MM.compare("M2").get("runs") or []) if x.get("run") == rid]


@t("market pictures (ap1129MX): the sourcing file is read once for many pictures, again only when it changes")
def _():
    src = TMP / "market" / "sourcing.json"
    seen = []
    real = MM._read

    def counting(p, default):
        if Path(p) == src:
            seen.append(1)
        return real(p, default)
    MM._read = counting
    try:
        for _i in range(5):
            MM.img_file({"draft": ["M2"], "id": ["mk:anna.x:frames/C1_0.jpg"]}, "Vincent")
        first = len(seen)
        doc = json.loads(src.read_text())
        doc["reels"]["C9"] = {"creator": "cara.z", "views": 10}
        src.write_text(json.dumps(doc))
        (TMP / "competitors" / "cara.z" / "frames").mkdir(parents=True, exist_ok=True)
        (TMP / "competitors" / "cara.z" / "frames" / "C9_0.jpg").write_bytes(png())
        got = MM.img_file({"draft": ["M2"], "id": ["mk:cara.z:frames/C9_0.jpg"]}, "Vincent")
    finally:
        MM._read = real
    assert first <= 1, first
    assert got is not None and len(seen) == first + 1, (got, len(seen))


@t("spec: picks that disagree show options, never an average")
def _():
    tops = {"anna.x": {"hair_colour": "blonde", "build": "curvy", "age": "late_20s"},
            "bea.y": {"hair_colour": "black", "build": "curvy", "age": "unclear"}}
    s = MM.draft_spec(["mk:anna.x:frames/C1_0.jpg", "bea.y"], "", tops=tops)
    assert s["hair_colour"]["value"] is None and s["hair_colour"]["options"] == ["black", "blonde"], s["hair_colour"]
    assert s["build"]["value"] == "curvy" and s["age"]["value"] == "late_20s"
    refused(MM.spec_set, s, "age", "teen")
    refused(MM.draft_spec, [], "make her a schoolgirl", tops={})


@t("schema: a failed read keeps the last good copy, marked stale")
def _():
    MM.models(refresh=True)
    MODE["list"] = "down"
    r = MM.models(refresh=True)
    assert r["stale"] and r["families"][0]["edit"]["form"], r
    keys = [f["key"] for f in r["families"][0]["edit"]["form"]]
    assert "enable_web_search" not in keys and "mask_image" not in keys and "images" not in keys, keys
    fmt = [f for f in r["families"][0]["edit"]["form"] if f["key"] == "output_format"][0]
    assert "gif" not in fmt["options"]


fails = [r for r in RES if r[1] != "PASS"]
for n, s, why in RES:
    print(f"{s}  {n}" + (f"  -- {why}" if why else ""))
print(f"\n{len(RES) - len(fails)} passed, {len(fails)} failed")
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if fails else 0)
