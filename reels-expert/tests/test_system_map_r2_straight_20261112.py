"""Coder 2026-11-12: R2 must not count Vincent-ordered straight copies (audit policy straight_copy, Nov 10 "C1 is straight copy") as blind keeps; a non-straight keep with no source score is still red."""
import sys; sys.path.insert(0, "core")
import system_map as SM
def run(rows):
    class C:
        def code(self, *a): return True
        def j(self, name): return {"audits": rows, "log": []}
    return SM.r2(C())
base = {"created_at": "2026-11-10T00:00:00Z", "status": "pass", "flags": []}
straight = dict(base, ec_id="S1", audit_id="A1", audit={"mode": "keep", "source_score": None, "policy": "straight_copy", "changes": []})
blind = dict(base, ec_id="B1", audit_id="A2", audit={"mode": "keep", "source_score": None, "policy": "skill_flow_keep", "changes": []})
r1 = run({"A1": straight}); r2 = run({"A1": straight, "A2": blind})
ok = r1["status"] != "broken" and r2["status"] == "broken" and "B1" in r2["text"]
print("ALL PASS" if ok else "FAIL", r1["status"], "|", r2["status"], r2["text"][:120]); sys.exit(0 if ok else 1)
