import sys, importlib.util
sys.path.insert(0, "core")
spec = importlib.util.spec_from_file_location("qd", "core/question_defaults.py"); qd = importlib.util.module_from_spec(spec); spec.loader.exec_module(qd)
class E(Exception):
    def __init__(s, c): s.code = c
class WP:
    WorkPlanningError = E
    calls = []; fails = 2
    @staticmethod
    def apply(a, **kw):
        WP.calls.append(kw["expected_revision"])
        if WP.fails: WP.fails -= 1; raise E("revision_conflict")
        return {"revision": "r9", "task": {"id": "wp_new", "owner": "chief", "title": "t", "scheduled_date": "d", "source_key": "manual:v231-k"}}
    @staticmethod
    def view(include_all=True): return {"revision": "r%d" % len(WP.calls), "all_tasks": []}
class AV:
    WORDS = "w"; ACTOR_ROUTE = "a"; audits = []
    @staticmethod
    def audit(*a): AV.audits.append(a)
    @staticmethod
    def _flag_notice(r, k): r["notice"] = k; return r
b = {"rev": "r0", "by_key": {}}
r = qd._fast_card(WP, AV, b, "t", "d", "k")
assert r["id"] == "wp_new" and WP.calls == ["r0", "r1", "r2"] and b["rev"] == "r9" and len(AV.audits) == 1, (r, WP.calls, b)
r2 = qd._fast_card(WP, AV, b, "t", "d", "k", notice=True)   # dedupe from board, no apply
assert r2["id"] == "wp_new" and r2["notice"] == "k" and len(WP.calls) == 3
WP.fails = 1; WP.view = staticmethod(lambda include_all=True: {"revision": "rx", "all_tasks": [{"id": "wp_old", "source_key": "manual:v231-z"}]})
r3 = qd._fast_card(WP, AV, b, "t", "d", "z")   # conflict, then found saved by another writer
assert r3["id"] == "wp_old" and len(AV.audits) == 1
print("tests OK")
