"""Coder 2026-11-12: R13 skips only the logged exception EC-DRAFT-332D9F3047 (COS 2026-11-12 option b); any other hand prompt stays red."""
import sys; sys.path.insert(0, "core")
import system_map as SM
def run(recs):
    class C:
        def j(self, name): return {"records": recs}
    return SM.r13(C())
t = "2026-11-10T10:43:17Z"
exc = {"ec_id": "EC-DRAFT-332D9F3047", "prompt": "x NO CAPTIONS", "prompt_source": "job file", "prepared_at": t}
oth = {"ec_id": "EC-OTHER", "prompt": "x NO CAPTIONS", "prompt_source": "job file", "prepared_at": t}
srv = {"ec_id": "EC-S", "prompt": "x NO CAPTIONS", "prompt_source": "server v3", "prepared_at": t}
a = run({"1": exc, "2": srv}); b = run({"1": exc, "2": oth})
ok = a["status"] != "broken" and b["status"] == "broken" and "EC-OTHER" in b["text"]
print("ALL PASS" if ok else "FAIL", a["status"], a["text"][-80:], "|", b["status"]); sys.exit(0 if ok else 1)
