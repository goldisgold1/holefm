"""usage: t.py <higgsfield_step.py> <prerender_check.py> old|new
Free pre-render check (Coder 2026-11-10, job-20261110-prerender, card PB-87AE8AB4F8). Temp copy of core/ + empty state: nothing real is touched,
no network, 0 credits. Real frames from the Nov 9 failures and from frames that rendered fine (files on the VPS).
  old = the backup of higgsfield_step: a bad frame still gets signed links (shows the hole)
  new = the patched file: bad frame refused (no links), good frame passes, missing input / broken check = flagged, never blocked."""
import shutil
import sys
import tempfile
import time
import types
from pathlib import Path

T = Path(tempfile.mkdtemp(prefix="prc_"))
shutil.copytree("/home/admin/reels-expert/core", T / "core", ignore=shutil.ignore_patterns("__pycache__", "*.bak*", "*.before-*", "prerender_check.py"))
shutil.copy(sys.argv[1], T / "core/higgsfield_step.py")
shutil.copy(sys.argv[2], T / "core/prerender_check.py")
(T / "state").mkdir()
import os  # noqa: E402
os.environ["HF_STATE_DIR"] = str(T / "state")
sys.path[:] = [str(T / "core")] + [p for p in sys.path if not p.rstrip("/").endswith(("reels-expert", "reels-expert/core"))]
import higgsfield_step as H  # noqa: E402
assert H.__file__.startswith(str(T)), H.__file__
NEW = sys.argv[3] == "new"
if NEW:
    import prerender_check as PC  # noqa: E402

W = "/home/reels/.dot-bridge/work/job-20261109-camp0015-c2-ec03"
V3 = "/var/lib/reel-sources/usr-vault/C2-PROD-20261027-EC03"
V14 = "/var/lib/reel-sources/usr-vault/C2-PROD-20261027-EC14"
BAD_REF = W + "-rv3/output/C2-PROD-20261027-EC03-firstframe-a1-2980ebda74.png"     # brick loft, EC03 rv3 (rendered, failed)
ELEVATOR = V3 + "/UFA-7da709db7b20-frame.jpg"                                         # the source elevator
GOOD_REF, GOOD_SRC = V14 + "/UFA-3c49722ab3c8-a1.png", V14 + "/UFA-3c49722ab3c8-frame.jpg"   # EC14: rendered fine
OTHER_WOMAN = "/var/lib/reel-sources/usr-vault/C2-PROD-20261027-EC05/UFA-91f6da960087-a1.png"   # not Scarlett (distance 0.878)
for p in (BAD_REF, ELEVATOR, GOOD_REF, GOOD_SRC):
    assert Path(p).is_file(), p

# ---- stubs: everything prepare() needs apart from the pre-render check
H._card = lambda ec: {"source_url": "https://www.instagram.com/reel/AAAAAAAAAAA/"}
H._frame_score = lambda au: 90
H.paid_renders = lambda ec: []
H.render_cap = lambda ec: 2
H.legend_check = H.take_check = H.no_text_check = lambda *a, **k: None
H.brand_core = lambda: {"id": "BC-01", "name": "Scarlett", "hair": "long honey-brown hair with bangs"}
H._override = lambda *a, **k: None
H.ffprobe = lambda p: {"duration_s": 8.0}
H.choose_model = lambda dur, cfg, ov: ("wan3_0", "test")
H._clip_for_import = lambda *a, **k: Path("/tmp/clip.mp4")
H.media_link = lambda path, ttl: {"url": "https://x/" + Path(str(path)).name, "expires_at": time.time() + 99999}
H._ro = lambda: types.SimpleNamespace(find_media=lambda k: "/tmp/src.mp4")
sys.modules["remake_ok"] = types.SimpleNamespace(check=lambda *a, **k: (True, "ok"), frame_ok=lambda *a, **k: True)
sys.modules["source_pack"] = types.SimpleNamespace(prompt_for=lambda code: "prompt about Scarlett")
CFG = H.config({})
CFG["owner_ok_gate"] = False


def run(ref, src, mode, override=None, prepass=True, precompute=True, ec="EC-T", story=False):
    au = {"audit_id": "A1", "ec_id": ec, "job_id": "J1", "status": "pass", "ref_pic": ref, "source_frame": src, "created_at": "2026-11-10",
          "audit": {"mode": mode}, "story_background": story}
    job = {"job_id": "J1", "payload": {"account": "a", "reel_cards": [{"ec_id": ec}]}, "cards": [{"ec_id": ec}], "_row_override": override}
    if NEW:
        H._PRC_PREPASS_OK = prepass
        if precompute:
            PC.precompute([PC.audit_inputs(au)])
    return H.prepare(job, {"ec_id": ec}, CFG, {"A1": au}, True), au


fails = 0


def check(name, cond, info=""):
    global fails
    print("PASS" if cond else "FAIL", name, info)
    fails += not cond


def linked(r):
    return bool(r.get("links"))


r, _ = run(BAD_REF, ELEVATOR, "keep")
print("   bad frame ->", r["status"], str(r.get("message"))[:260])
if not NEW:
    check("OLD code hands out links on the brick-loft frame (the hole)", linked(r) and r["status"] == "awaiting_higgsfield_generation")
else:
    check("bad frame (EC03 rv3 loft vs elevator, keep): no links, awaiting_prerender_check", not linked(r) and r["status"] == "awaiting_prerender_check")
    check("  message names the failed check + numbers + 0 credits", "setting" in r["message"] and "0 credits" in r["message"] and "layout match" in r["message"], r["message"][:120])
    check("  numbers recorded on the row", r["prerender"]["verdict"] == "fail" and r["prerender"]["setting_dE"] > 24, str(r["prerender"]))
    r, _ = run(BAD_REF, ELEVATOR, "story_background")
    check("same frame in story_background mode also fails", r["status"] == "awaiting_prerender_check")
    r, _ = run(BAD_REF, ELEVATOR, "swap")
    check("same frame under a package swap (mode swap): setting never failed, links handed out", linked(r) and r["prerender"]["verdict"] == "pass", str(r["prerender"]))
    r, _ = run(BAD_REF, ELEVATOR, "keep", override={"by": "Elle", "words": "ok to render, I checked it"})
    check("person override (by + words): links handed out, override recorded", linked(r) and r["prerender"]["override"]["by"] == "Elle" and r["prerender_override"]["by"] == "Elle")
    r, _ = run(BAD_REF, ELEVATOR, "keep", override={"by": "Elle", "words": ""})
    check("override without words does not count", r["status"] == "awaiting_prerender_check")
    PC.OVERRIDES.write_text('{"EC-T": {"by": "Vincent", "words": "let it through"}}')
    r, _ = run(BAD_REF, ELEVATOR, "keep")
    check("override file entry under the EC id works", linked(r) and r["prerender_override"]["by"] == "Vincent")
    PC.OVERRIDES.unlink()
    r, _ = run(OTHER_WOMAN, None, "swap")
    check("another woman's face (distance ~0.88): face check fails, no links", r["status"] == "awaiting_prerender_check" and "face is not Scarlett" in r["message"], r["message"][:150])

    r, _ = run(GOOD_REF, GOOD_SRC, "keep")
    check("good frame (EC14, rendered fine): passes, links, numbers recorded", linked(r) and r["prerender"]["verdict"] == "pass" and "prerender_unverified" not in r, str(r["prerender"]))
    r, _ = run(GOOD_REF, "/nonexistent/src.jpg", "keep")
    check("missing source frame: NOT blocked, flagged prerender_unverified", linked(r) and r.get("prerender_unverified"), str(r.get("prerender_unverified")))
    r, _ = run("/nonexistent/ref.png", GOOD_SRC, "keep", precompute=False)
    check("missing ref pic (cannot happen after the audit gate): not blocked here, flagged", linked(r) is False or r.get("prerender_unverified") is not None, r["status"])
    PC._session.clear(); CB = PC.CACHE; PC.CACHE = T / "state/none.json"
    r, _ = run(GOOD_REF, GOOD_SRC, "keep", prepass=False, precompute=False, ec="EC-NEW")
    check("pre-pass did not run in this process: not blocked, flagged", linked(r) and r.get("prerender_unverified"))
    PC.CACHE = CB
    r, _ = run(GOOD_REF, GOOD_SRC, "keep", prepass=True, precompute=False, ec="EC-NEW2")
    PC._session.clear()
    CACHE_BAK = PC.CACHE
    PC.CACHE = T / "state/none.json"
    r, _ = run(GOOD_REF, GOOD_SRC, "keep", prepass=True, precompute=False, ec="EC-NEW2")
    check("result not computed yet (pre-pass ran): waits, no links, 0 credits", r["status"] == "awaiting_prerender_check" and not linked(r), r["message"][:100])
    PC.CACHE = CACHE_BAK
    real = PC.lookup
    PC.lookup = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
    r, _ = run(BAD_REF, ELEVATOR, "keep", precompute=False)
    check("check code raises: NOT blocked, flagged with the error", linked(r) and "boom" in str(r.get("prerender_unverified")), str(r.get("prerender_unverified")))
    PC.lookup = real
    PC.CACHE.unlink(missing_ok=True); PC._session.clear()
    real_check = PC.check
    PC.check = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("dlib gone"))
    PC._session.clear()
    PC.precompute([(BAD_REF, ELEVATOR, "keep"), ], log=lambda *a: None)
    r, _ = run(BAD_REF, ELEVATOR, "keep", precompute=False, ec="EC-T")
    check("compute crashes in the pre-pass: row carries on flagged, never stuck", linked(r) and "dlib gone" in str(r.get("prerender_unverified")), str(r.get("prerender_unverified")))
    PC.check = real_check
    PC._session.clear()
    # ready-row re-check
    r_bad, au = run(BAD_REF, ELEVATOR, "keep", override={"by": "Elle", "words": "ok"})
    row = dict(r_bad)
    PC.OVERRIDES.write_text("{}")
    check("ready row with an override stays open", H._row_gate_changed(dict(row, ref_pic=BAD_REF, prompt=row["prompt"] + " " + H.NO_TEXT_LINE), {"A1": dict(au, ref_pic=BAD_REF)}, "J1", "EC-T") is False)
    row.pop("prerender_override")
    check("ready row on a failing frame without an override reopens", H._row_gate_changed(dict(row, ref_pic=BAD_REF, prompt=row["prompt"] + " " + H.NO_TEXT_LINE), {"A1": dict(au, ref_pic=BAD_REF)}, "J1", "EC-T") is True)
    t0 = time.time()
    PC._session.clear()
    PC.CACHE.unlink()
    r, _ = run(GOOD_REF, GOOD_SRC, "keep")
    print("   cold compute incl. the Scarlett refs: %.1f s" % (time.time() - t0))
    t0 = time.time()
    PC._session.clear()
    run(GOOD_REF, GOOD_SRC, "keep")
    print("   cached lookup: %.2f s" % (time.time() - t0))
print("RESULT fails", fails)
shutil.rmtree(T, ignore_errors=True)
sys.exit(1 if fails else 0)
