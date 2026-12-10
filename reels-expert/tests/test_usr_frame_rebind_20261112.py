"""Coder 2026-11-12: a passed audit bound to an ENDED job follows the one live job of its EC; 0 or 2+ live jobs = untouched."""
import sys; sys.path.insert(0, "/home/admin/reels-expert/core")
import usr_frame as UF
au = {"audit_id": "A1", "ec_id": "EC1", "job_id": "job-ff"}
d = {"log": []}
ok = hasattr(UF, "_rebind_live")
if ok:
    ok &= UF._rebind_live(dict(au), d, {"EC1": ["job-render"]}, log=lambda *a: None)
    a2 = dict(au); UF._rebind_live(a2, d, {"EC1": ["job-render"]}, log=lambda *a: None); ok &= a2["job_id"] == "job-render"
    a3 = dict(au); ok &= not UF._rebind_live(a3, d, {"EC1": ["j1", "j2"]}, log=lambda *a: None) and a3["job_id"] == "job-ff"
    a4 = dict(au); ok &= not UF._rebind_live(a4, d, {}, log=lambda *a: None) and a4["job_id"] == "job-ff"
print("ALL PASS" if ok else "FAIL"); sys.exit(0 if ok else 1)
