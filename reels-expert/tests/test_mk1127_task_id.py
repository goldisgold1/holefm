"""mk1127 fix 1 (Vincent 2026-11-27 "Yes, fix all"): the Producer can find the work ticket (HoleOS task_id).
 T1 operating_state.build(): each Production Test row carries task_id = production_autorelease.task_for_test(test) (live read-only)
 T2 reel_workspace._summary() shows the card's workspace.task_id
 T3 reel_workspace.stamp_task_ids() stamps workspace.task_id through save_card (revision +1, creative digest unchanged, approved
    stays approved); a second run changes nothing; a card on a non-Production Test is left alone; dry writes nothing
 T4 det_reel_job_ready: a released item's wake text (note) starts with "task_id: <id>"
 T5 production_batches.released_candidate: the pbatch label and batch info name each cluster's task_id
Usage: python3 tests/test_mk1127_task_id.py [core_dir]
"""
import contextlib
import copy
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


import production_autorelease as AR  # noqa: E402

# ---------------------------------------------------------------- T1 live, read-only
try:
    import operating_state as O
    s = O.build(include_work_plan=False)
    prod = [t for t in s["tests"] if t.get("stage") == "production"]
    want = {t["id"]: AR.task_for_test(t["id"]) for t in prod}
    check("T1 production test rows exist", bool(prod), [t["id"] for t in s["tests"]][:5])
    check("T1 every production row carries task_id from task_for_test",
          bool(prod) and all(t.get("task_id") == want[t["id"]] and want[t["id"]] for t in prod),
          [(t["id"], t.get("task_id"), want[t["id"]]) for t in prod])
except Exception as exc:  # noqa: BLE001
    check("T1 operating_state build", False, f"{type(exc).__name__}: {exc}")

# ---------------------------------------------------------------- T2 / T3 reel_workspace on a temp store
import reel_workspace as RW  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="mk1127-"))
RW.CARDS, RW.LOCK = TMP / "episode_cards.json", TMP / ".episode_cards.lock"


class FakeS:
    CAMPS = {"camp_P": {"id": "camp_P", "ofm_stage": "production"}, "camp_Q": {"id": "camp_Q", "ofm_stage": "stage_a"}}

    @staticmethod
    @contextlib.contextmanager
    def campaigns_lock():
        yield

    @classmethod
    def get_campaign(cls, cid):
        return copy.deepcopy(cls.CAMPS.get(cid))

    @staticmethod
    def get_gen_queue():
        return []


RW.S = FakeS
AR_task = AR.task_for_test
AR.task_for_test = lambda tid, cache=None: {"camp_P": "holefm-plan-TEST-P"}.get(tid)


def card(cid, test, status="draft"):
    c = {"id": cid, "schema_version": "execution-concept.v2", "premise": "p " + cid, "status": status.upper(),
         "workspace": {"revision": 3, "status": status, "test_assignments": [{"test_id": test}], "history": []}}
    c["workspace"]["creative_digest"] = RW.creative_digest(c)
    c["workspace"]["creative_revision"] = 1
    return c


RW._write({"version": 1, "cards": [card("EC-DRAFT-AAA", "camp_P"), card("EC-DRAFT-BBB", "camp_P", "approved"),
                                   card("EC-DRAFT-CCC", "camp_Q")]})
summ = RW._summary({"id": "x", "workspace": {"task_id": "holefm-plan-X"}})
check("T2 _summary shows workspace.task_id", summ.get("task_id") == "holefm-plan-X", summ.get("task_id"))

stamp = getattr(RW, "stamp_task_ids", None)
check("T3 stamp_task_ids exists", callable(stamp))
if callable(stamp):
    before = json.loads(RW.CARDS.read_text())
    r0 = stamp(dry=True)
    check("T3 dry: lists 2 cards, writes nothing", len(r0.get("stamped") or []) == 2 and json.loads(RW.CARDS.read_text()) == before, r0)
    r1 = stamp(dry=False)
    got = {c["id"]: c for c in RW._read()["cards"]}
    a, b, c = got["EC-DRAFT-AAA"]["workspace"], got["EC-DRAFT-BBB"]["workspace"], got["EC-DRAFT-CCC"]["workspace"]
    check("T3 live: production cards stamped", a.get("task_id") == b.get("task_id") == "holefm-plan-TEST-P", (a.get("task_id"), b.get("task_id")))
    check("T3 live: non-production card untouched", "task_id" not in c and c.get("revision") == 3, c)
    check("T3 live: revision +1 via save_card", a.get("revision") == 4 and b.get("revision") == 4, (a.get("revision"), b.get("revision")))
    check("T3 live: creative digest unchanged, approved stays approved",
          a.get("creative_digest") == before["cards"][0]["workspace"]["creative_digest"] and b.get("status") == "approved",
          (a.get("creative_digest"), b.get("status")))
    r2 = stamp(dry=False)
    check("T3 second run changes nothing", not r2.get("stamped"), r2)

# ---------------------------------------------------------------- T4 per-item wake text
import wake_events as WE  # noqa: E402

NOW = datetime(2026, 11, 27, 10, 0, tzinfo=timezone.utc)
slot = {"key": "batch:pb-T:prof:C5:1", "bot": "producer", "event": "reel_job_ready", "kind": "reel_job", "ref": "camp_P",
        "job_id": None, "job_state": None, "account": "@a", "cluster": "C5 x", "test_id": "camp_P", "due": "2026-11-26",
        "ready_at": WE.iso(NOW - timedelta(hours=30)), "n": 1, "of": 1, "held": None, "week": "pb-T", "done": False,
        "in_progress": False, "gone_means": "cancelled", "cluster_id": "C5", "open": True}
WE.quota = lambda snap: [dict(slot)]
AR.newest_sources = lambda *a, **k: ["SRC1"]
snap = {"now": NOW, "autorelease": {"on": True, "batch_mode": False}, "room": {"n": 5}, "reel_jobs_open": 0,
        "reel_jobs_woken": set(), "supply": {}, "wake_items": {}}
out = WE.det_reel_job_ready(snap)
check("T4 item carries task_id", out and out[0].get("task_id") == "holefm-plan-TEST-P", out)
check("T4 wake text starts with 'task_id: <id>'", out and str(out[0].get("note") or "").startswith("task_id: holefm-plan-TEST-P"),
      out and out[0].get("note"))

# ---------------------------------------------------------------- T5 pbatch label
import production_batches as PBT  # noqa: E402

PBT.plan = lambda snap: {"current": {"id": "pb-T", "label": "Thu batch", "window": "w", "status": "open", "open": 2, "total": 2,
                                     "made": 0, "split_text": "2 today", "flags": [], "release_at": "2026-11-26T00:00:00Z",
                                     "clusters": [{"cluster_id": "C5", "test_id": "camp_P", "account": "@a", "held": None,
                                                   "target": 2, "make": 2}]}}
PBT.copy_ready = lambda snap: {"C5": ["EC-DRAFT-AAA"]}
PBT.remix_note = lambda snap: None
PBT.picks_open = lambda snap: {}
cand = PBT.released_candidate({"now": NOW, "room": {"n": 5}, "reel_jobs_open": 0, "autorelease": {"on": True, "batch_mode": True}})
check("T5 batch info has task_ids", (cand or {}).get("batch", {}).get("task_ids") == {"C5": "holefm-plan-TEST-P"}, (cand or {}).get("batch"))
check("T5 pbatch label says task_id in words", "task_id: C5 holefm-plan-TEST-P" in str((cand or {}).get("label")), (cand or {}).get("label"))

AR.task_for_test = AR_task
print(f"\n{len(fails)} failed" if fails else "\nALL OK")
sys.exit(1 if fails else 0)
