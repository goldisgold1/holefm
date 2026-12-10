"""ap1129 FAC (Nov 29): the source pack was built only after a job's paid first frame existed (the wanted list came from USR audits
and people's picks). MEASURED Nov 29 01:45: 19 ready slot cards (made Nov 28 13:35), 0 with a pack; every one of their jobs would
wait at awaiting_source after the paid first frame, and slot_ready's own caption check ("checked once it exists") could not run
before the money was spent. The rule proven here: sources of READY slot cards are wanted too, after live work (audits) and before
nothing else is dropped; a held / not-ready slot adds nothing; no source twice. SP_PATH = module file to test."""
import importlib.util, json, os, sys, tempfile, types
from pathlib import Path
path = os.environ.get("SP_PATH") or str(Path(__file__).resolve().parent.parent / "core" / "source_pack.py")
spec = importlib.util.spec_from_file_location("sp_under_test2", path); S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)
fails = []
def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name, "" if ok else info)
    if not ok: fails.append(name)
tmp = Path(tempfile.mkdtemp())
slots = {"slots": {
    "a": {"ready": True, "hold": False, "source": "SLOTREADY1", "ec_id": "EC-A"},
    "b": {"ready": True, "hold": False, "source": "AUDIT1", "ec_id": "EC-B"},        # already wanted through its audit
    "c": {"ready": False, "hold": True, "source": "HELD1", "ec_id": "EC-C"},          # held: not wanted
    "d": {"ready": True, "hold": False, "source": "SLOTREADY2", "ec_id": "EC-D"}}}
(tmp / "slot_ready_state.json").write_text(json.dumps(slots))
S.SLOT_STATE = tmp / "slot_ready_state.json"
uf = types.ModuleType("usr_frame")
uf.load = lambda: {"audits": {"x": {"ec_id": "EC-B", "status": "pass", "created_at": "2026-11-29T00:00:00Z"}}}
uf._card = lambda ec: {"source_url": "https://www.instagram.com/reel/AUDIT1/"}
uf._code = lambda u: "AUDIT1" if "AUDIT1" in str(u) else None
ss = types.ModuleType("source_supply"); ss.person_picks = lambda: {"PICK1": {}}
sys.modules.update(usr_frame=uf, source_supply=ss)
w = S._wanted_codes()
check("live work (audit) stays first", w[:1] == ["AUDIT1"], w)
check("ready slot cards' sources are wanted", "SLOTREADY1" in w and "SLOTREADY2" in w, w)
check("a held slot adds nothing", "HELD1" not in w, w)
check("no source twice", len(w) == len(set(w)), w)
check("people's picks are still wanted", "PICK1" in w, w)
(tmp / "slot_ready_state.json").write_text("{broken")
try:
    w2 = S._wanted_codes(); ok = w2[:1] == ["AUDIT1"] and "PICK1" in w2
except Exception as e:
    ok, w2 = False, repr(e)
check("an unreadable slot file never stops the pack run (audits + picks as before)", ok, w2)
print("ALL PASS" if not fails else f"{len(fails)} FAIL: {fails}")
sys.exit(1 if fails else 0)
