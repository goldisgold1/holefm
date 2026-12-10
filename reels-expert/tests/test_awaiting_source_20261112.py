"""Coder 2026-11-12 srcguard: a video row whose source has no server source pack (SP.prompt_for -> None) must WAIT (awaiting_source),
never be ready with a hand-written prompt; with a pack it goes on past the prompt step. Stubs only, no paid call, no state written.
HS_PATH = module file to test (default core/higgsfield_step.py)."""
import importlib.util, os, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
path = os.environ.get("HS_PATH") or str(ROOT / "core" / "higgsfield_step.py")
from importlib.machinery import SourceFileLoader
spec = importlib.util.spec_from_loader("hs_under_test", SourceFileLoader("hs_under_test", path)); HS = importlib.util.module_from_spec(spec); sys.modules["hs_under_test"] = HS; spec.loader.exec_module(HS)
import source_pack as SP, remake_ok as RO
# ap1129 D4: this test never writes into the LIVE isolation log (state/model_iso_log.jsonl): model_iso points at a temp folder
import model_iso as _MI_D4  # noqa: E402
_MI_D4.STATE = Path(tempfile.mkdtemp(prefix="test-model-iso-"))
_MI_D4.CONFIG, _MI_D4.LOG = _MI_D4.STATE / "model_iso.json", _MI_D4.STATE / "model_iso_log.jsonl"
HAND = "Image 1 is the approved first frame. " * 5   # a hand-written Producer prompt: long enough to pass the length check
au = {"audit_id": "A1", "status": "pass", "ref_pic": __file__, "skill_flow": False, "final_attempt": True, "created_at": "2026-11-01", "person_pick": True}
HS._card = lambda ec: {"source_url": "https://www.instagram.com/reel/PACKCODE1/"}
HS._code = lambda u: "PACKCODE1"
HS._audit_for = lambda a, e, j: au
HS._frame_score = lambda a: 99
HS.paid_renders = lambda ec: []
HS.render_cap = lambda ec: 2
HS._producer_prompt = lambda *a, **k: (HAND, "job file video_prompt.txt")
HS.legend_check = HS.take_check = HS.no_text_check = lambda *a, **k: None   # the prompt gates are not under test
import models as _M, contextlib
_M.working_for = lambda m: contextlib.nullcontext()
HS._owner_ok = lambda j, e: (True, "ok")
RO.check = lambda *a, **k: (True, "ok")
HS._prerender_gate = lambda rec, au, job: True     # stop right after the prompt step: "closed" row, only the prompt decision is under test
HS.model_of = lambda p: None   # the first model (Scarlett), real brand_core
job = {"job_id": "J1", "payload": {"account": "a"}, "cards": [{"ec_id": "EC-X"}]}
cfg = {"owner_ok_gate": False}
fails = []
def run(prompt):
    SP.prompt_for = lambda code, ft=None, bc=None: prompt
    return HS.prepare(job, {"ec_id": "EC-X"}, cfg, {}, True, log=lambda *a: None)
r = run(None)
ok1 = r.get("status") == "awaiting_source" and not r.get("links") and not r.get("prompt")
print(("PASS" if ok1 else "FAIL"), "no pack -> awaiting_source, no links, no hand prompt:", r.get("status"), (r.get("message") or "")[:80])
if not ok1: fails.append("no-pack")
r2 = run("SERVER PROMPT " * 10)
ok2 = r2.get("status") != "awaiting_source" and r2.get("prompt_source") != "job file video_prompt.txt"
print(("PASS" if ok2 else "FAIL"), "pack present -> past the prompt step:", r2.get("status"), r2.get("prompt_source"))
if not ok2: fails.append("pack")
print("FAIL" if fails else "ALL PASS", fails); sys.exit(1 if fails else 0)
