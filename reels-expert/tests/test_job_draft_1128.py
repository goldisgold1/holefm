"""Autopilot wiring Task 4.3 (Nov 28, 2026): the server drafts a COMPLETE bridge job from the card (task id, source, attachments,
budget); the Producer keeps frame scoring and prompt writing. Money rule: drafting never starts or pays for a render (no POST, no
bridge write); one card = one draft; a card that already has a bridge job (any state) is never drafted again.
Script-style like its neighbours: python3 tests/test_job_draft_1128.py  (temp files only; never the live state)."""
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, "core")
import types  # noqa: E402
PF_REFUSE = {"EC-DRAFT-PPPPPPPPPP": ("at the render limit (2 paid renders)", "Vincent: render-limit card in Decisions")}
_jp = types.ModuleType("job_preflight")     # stub: the real preflight reads live ledgers; tests never do
_jp.check = lambda ec, rv="", card=None: (False, *PF_REFUSE[ec]) if ec in PF_REFUSE else (True, "can start", "")
sys.modules["job_preflight"] = _jp
import job_draft as JD  # noqa: E402

NOW = datetime(2026, 11, 28, 10, 0, tzinfo=timezone.utc)
box = Path(tempfile.mkdtemp(prefix="jd1128_"))
JD.MODE_FILE, JD.COMPARE = box / "job_draft.json", box / "job_draft_compare.json"
src_ok = box / "src_ok.mp4"
src_ok.write_bytes(b"x")
src_long = box / "src_long.mp4"
src_long.write_bytes(b"x")
MAN = {"ig:AAA111": {"path": str(src_ok), "duration_s": 11.0}, "ig:BBB222": {"path": str(src_ok), "duration_s": 22.5},
       "ig:LONG01": {"path": str(src_long), "duration_s": 48.0}, "ig:GONE01": {"path": str(box / "missing.mp4"), "duration_s": 9.0},
       "ig:SRC777": {"path": str(src_ok), "duration_s": 8.0}}


def card(ec, src, test="camp_0016", cid="C5", rvs=("RV1",)):
    return {"id": ec, "stage": "production", "strategy_cluster": cid, "status": "DRAFT",
            "source_references": [{"source_reel_id": f"ig:{src}", "role": "primary"}],
            "variants": [{"id": f"{ec}-{r}"} for r in rvs],
            "workspace": {"test_assignments": [{"test_id": test}]}}


CARDS = [card("EC-DRAFT-AAAAAAAAAA", "AAA111"), card("EC-DRAFT-BBBBBBBBBB", "BBB222"), card("EC-DRAFT-LLLLLLLLLL", "LONG01"),
         card("EC-DRAFT-GGGGGGGGGG", "GONE01"), card("EC-DRAFT-JJJJJJJJJJ", "AAA111"), card("EC-DRAFT-SSSSSSSSSS", "SRC777", test="camp_0015", cid="C2"),
         card("EC-DRAFT-PPPPPPPPPP", "AAA111")]
TASKS = {"camp_0016": "holefm-plan-b96a82895392effebda232ad", "camp_0015": "holefm-plan-89299bcc3544650a8835f701"}


def slot(n, ec=None, test="camp_0016", cid="C5", **kw):
    s = {"key": f"batch:pb-2026-11-26:ig_x:{cid}:{n}", "bot": "producer", "event": "reel_job_ready", "kind": "reel_job",
         "account": "@scarlett.isz.rose", "cluster": f"{cid} Direct Everyday Address", "cluster_id": cid, "test_id": test,
         "due": "2026-11-26", "n": n, "held": None, "done": False, "in_progress": False, "open": True,
         "batch": {"id": "pb-2026-11-26"}}
    if ec:
        s["ec_suggested"] = ec
    s.update(kw)
    return s


JOBS = [{"job_id": "job-20261121-camp0016-c5-jjjjjjjjjj-rv1", "state": "blocked", "ec_ids": ["EC-DRAFT-JJJJJJJJJJ"], "test_id": "camp_0016",
         "task_id": TASKS["camp_0016"], "account": "@scarlett.isz.rose", "cluster": "C5 · Direct Everyday Address", "workstream": "production",
         "engines": [JD.WAN], "cap_usd": 20.0, "created_at": NOW.timestamp() - 7200}]
fails = []


def check(name, cond, got=None):
    print(("OK   " if cond else "FAIL ") + name + ("" if cond else f"  got={got!r}"))
    if not cond:
        fails.append(name)


def run(slots, jobs=JOBS, write=False, tasks=TASKS):
    return JD.run(slots, now=NOW, cards=CARDS, manifest=MAN, jobs=jobs, task_for=lambda t: tasks.get(t), cap_usd=20.0,
                  model_name="Scarlett", write=write)


# J1 a complete draft from a copy card: every field the bridge needs, and the bridge's own contract accepts it
r = run([slot(1, "EC-DRAFT-AAAAAAAAAA")])
d1 = next(iter(r["drafts"].values()), {})
a = d1.get("args") or {}
check("J1 complete", d1.get("complete") is True and not d1.get("missing"), d1.get("missing"))
check("J1 task_id from the Test", a.get("task_id") == TASKS["camp_0016"], a.get("task_id"))
check("J1 one real EC/RV card", a.get("reel_cards") == [{"ec_id": "EC-DRAFT-AAAAAAAAAA", "rv_id": "EC-DRAFT-AAAAAAAAAA-RV1"}], a.get("reel_cards"))
check("J1 workstream production, owner Vincent, test named", (a.get("workstream"), a.get("human_owner"), a.get("marketing_test"))
      == ("production", "Vincent", "camp_0016"), a)
check("J1 budget = the rule cap", ((a.get("plan") or {}).get("budget") or {}).get("cap_usd") == 20.0, a.get("plan"))
clip = (((a.get("plan") or {}).get("route") or {}).get("clips") or [{}])[0]
check("J1 short source -> Wan 3.0, source swap", (clip.get("engine"), clip.get("first_frame_recipe")) == (JD.WAN, "source_swap"), clip)
check("J1 source file attached on the draft", (d1.get("inputs") or {}).get("source_path") == str(src_ok), d1.get("inputs"))
check("J1 job id is the bridge format", JD.JOB_ID.match(a.get("job_id") or "") is not None, a.get("job_id"))
check("J1 only bridge_draft_job arguments", set(a) <= JD.ARG_KEYS, sorted(set(a) - JD.ARG_KEYS))
if JD._contract() is not None:
    check("J1 bridge contract.validate accepts it", JD.check_contract(a) is None, JD.check_contract(a))
else:
    print("SKIP J1 bridge contract (file not readable here)")

# J2 a card that already has a bridge job (any state, here blocked) is never drafted: no second job for a card
r = run([slot(2, "EC-DRAFT-JJJJJJJJJJ")])
d2 = next(iter(r["drafts"].values()), {})
check("J2 card with a job -> skipped", d2.get("skip") and not d2.get("complete") and not d2.get("args"), d2)
check("J2 second-job risk counted 0", r["second_job_risk"] == 0, r["second_job_risk"])

# J3 no task id anywhere -> incomplete, says so
r = run([slot(3, "EC-DRAFT-AAAAAAAAAA")], tasks={})
d3 = next(iter(r["drafts"].values()), {})
check("J3 missing task_id named", "task_id" in (d3.get("missing") or []) and not d3.get("complete"), d3.get("missing"))
r = run([slot(3, "EC-DRAFT-AAAAAAAAAA", task_id="holefm-plan-fromitem")], tasks={})
check("J3 the item's own task_id is used", (next(iter(r["drafts"].values()))["args"] or {}).get("task_id") == "holefm-plan-fromitem")

# J4 source checks: file missing on disk, source over 30 s; the engine follows the one home of the Wan limit (core/higgsfield_step
# config wan_max_s). prod-ready-1202: Vincent Nov 30 "wan 3.0 can make video mroe than 15 second now so we dont have to route to
# kling4.0 anymore" (wan_max_s 30): a 22 s source -> Wan 3.0; the same source under the old 15 s limit -> Kling 4.0.
_hs_real = sys.modules.get("higgsfield_step")
sys.modules["higgsfield_step"] = types.SimpleNamespace(config=lambda: {"wan_max_s": 30})
r = run([slot(4, "EC-DRAFT-GGGGGGGGGG"), slot(5, "EC-DRAFT-LLLLLLLLLL"), slot(6, "EC-DRAFT-BBBBBBBBBB")])
ds = {d["item_key"]: d for d in r["drafts"].values()}
check("J4 source not on disk", "source_file" in (ds[slot(4)["key"]].get("missing") or []), ds[slot(4)["key"]].get("missing"))
check("J4 source over 30 s", "source_length" in (ds[slot(5)["key"]].get("missing") or []), ds[slot(5)["key"]].get("missing"))
c6 = ds[slot(6)["key"]]["args"]["plan"]["route"]["clips"][0]
check("J4 22 s source -> Wan 3.0 (wan_max_s 30, Vincent Nov 30)", c6.get("engine") == JD.WAN, c6.get("engine"))
sys.modules["higgsfield_step"] = types.SimpleNamespace(config=lambda: {"wan_max_s": 15})
r = run([slot(6, "EC-DRAFT-BBBBBBBBBB")])
c6 = next(iter(r["drafts"].values()))["args"]["plan"]["route"]["clips"][0]
check("J4 the engine follows the one home: wan_max_s 15 -> the same 22 s source goes to Kling 4.0", c6.get("engine") == JD.KLING, c6.get("engine"))
if _hs_real is None:
    sys.modules.pop("higgsfield_step", None)
else:
    sys.modules["higgsfield_step"] = _hs_real
r = run([slot(10, "EC-DRAFT-PPPPPPPPPP")])
d4 = next(iter(r["drafts"].values()))
check("J4 a card the paid gate would refuse is not complete", "preflight" in (d4.get("missing") or []) and not d4.get("complete"), d4.get("missing"))

# J5 idempotent: same input twice -> same job id; two slots naming the same card -> one draft (one card = one draft)
r1, r2 = run([slot(1, "EC-DRAFT-AAAAAAAAAA")]), run([slot(1, "EC-DRAFT-AAAAAAAAAA")])
j1 = next(iter(r1["drafts"].values()))["args"]["job_id"]
check("J5 same job id twice", j1 == next(iter(r2["drafts"].values()))["args"]["job_id"], j1)
r = run([slot(1, "EC-DRAFT-AAAAAAAAAA"), slot(7, "EC-DRAFT-AAAAAAAAAA")])
comp = [d for d in r["drafts"].values() if d.get("complete")]
check("J5 one card -> one complete draft", len(comp) == 1, len(comp))
check("J5 the other slot says why", any("already drafted" in str(d.get("skip") or "") for d in r["drafts"].values()), r["drafts"])

# J6 no suggested card: a card that holds one of the item's sources is used; none -> missing ec_card
r = run([slot(8, test="camp_0015", cid="C2", sources=["SRC777"])])
d6 = next(iter(r["drafts"].values()))
check("J6 card found by the item's source", d6.get("ec_id") == "EC-DRAFT-SSSSSSSSSS" and d6.get("complete"), d6)
r = run([slot(9, test="camp_0015", cid="C2", sources=["NOCARD1"])])
d7 = next(iter(r["drafts"].values()))
check("J6 no card for the source -> ec_card missing", "ec_card" in (d7.get("missing") or []), d7.get("missing"))

# J7 modes: missing file = shadow; shadow never attaches; on attaches; written atomically to the compare file
check("J7 default mode is shadow", JD.mode() == "shadow", JD.mode())
r = run([slot(1, "EC-DRAFT-AAAAAAAAAA"), slot(4, "EC-DRAFT-GGGGGGGGGG")], write=True)
store = json.loads(JD.COMPARE.read_text())
check("J7 compare file keyed by card", "EC-DRAFT-AAAAAAAAAA" in store.get("drafts", {}), list(store.get("drafts", {})))
items = {d["item_id"]: {"id": d["item_id"], "bot": "producer", "kind": "reel_job", "state": "ready"} for d in r["drafts"].values()}
items["wi_stale"] = {"id": "wi_stale", "bot": "producer", "kind": "reel_job", "state": "ready", "job_draft": {"job_id": "old"}}
check("J7 shadow attaches nothing", JD.attach(items, r, "shadow") == 0 and not any(i.get("job_draft") for i in items.values()), items)
n = JD.attach(items, r, "on")
check("J7 on attaches complete drafts only", n == 1 and sum(1 for i in items.values() if i.get("job_draft")) == 1, n)
JD.MODE_FILE.write_text(json.dumps({"mode": "on"}))
check("J7 mode file read", JD.mode() == "on", JD.mode())
JD.MODE_FILE.write_text("{half")
check("J7 half-written mode file = shadow", JD.mode() == "shadow", JD.mode())
check("J7 no temp file left", not [p for p in box.iterdir() if p.name.endswith(".tmp")], list(box.iterdir()))

# J8 money rule: the module never sends anything to the bridge (no HTTP, no write to the bridge database)
srcj = Path(JD.__file__).read_text()
check("J8 no HTTP and no bridge write in job_draft", not any(w in srcj for w in ("urlopen", "import requests", "http.client", "/bridge/api/jobs", "mode=rw", "INSERT", "UPDATE "))
      and "mode=ro" in srcj)

# J9 compare with what the Producer sent: a card drafted in shadow that later got a Producer job is compared field by field
JD.COMPARE.unlink()
run([slot(1, "EC-DRAFT-AAAAAAAAAA")], write=True)
pj = [{"job_id": "job-20261128-camp0016-c5-aaaa-by-producer", "state": "running", "ec_ids": ["EC-DRAFT-AAAAAAAAAA"],
       "test_id": "camp_0016", "task_id": TASKS["camp_0016"], "account": "@scarlett.isz.rose", "cluster": "C5 · Direct Everyday Address",
       "workstream": "production", "engines": [JD.WAN], "cap_usd": 30.0, "created_at": NOW.timestamp()}]
r = run([], jobs=pj, write=True)
cmp_ = json.loads(JD.COMPARE.read_text())["drafts"]["EC-DRAFT-AAAAAAAAAA"].get("producer_job") or {}
check("J9 Producer job recorded", cmp_.get("job_id") == pj[0]["job_id"], cmp_)
check("J9 same task id, different budget named", "task_id" in (cmp_.get("same") or []) and "cap_usd" in (cmp_.get("differs") or {}), cmp_)

print()
print("ALL OK" if not fails else f"{len(fails)} failed")
sys.exit(1 if fails else 0)
