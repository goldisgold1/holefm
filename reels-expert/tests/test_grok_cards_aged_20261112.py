"""Coder 2026-11-12: an open job card whose offer aged out follows the bridge job's end state; live/unknown/closed cards untouched."""
import sys; sys.path.insert(0, "/home/admin/reels-expert/core")
import grok_job_cards as G
ok = hasattr(G, "_close_aged")
if ok:
    st = {"jF": "failed", "jC": "completed", "jR": "running", "jL": "failed"}
    G._job_state = lambda j: st.get(j)
    cards = {"jF": {"task_id": "t1", "status": "planned"}, "jC": {"task_id": "t2", "status": "in_progress"},
             "jR": {"task_id": "t3", "status": "planned"}, "jL": {"task_id": "t4", "status": "planned"},
             "jD": {"task_id": "t5", "status": "done"}}
    out = G._close_aged(cards, {"jL"}, dry=True)
    got = {a[1]: a[0] for a in out}
    ok = got == {"jF": "cancelled (aged)", "jC": "done (aged)"}
    print(got)
print("ALL PASS" if ok else "FAIL"); sys.exit(0 if ok else 1)
