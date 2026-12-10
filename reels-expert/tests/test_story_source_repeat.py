"""Story source repeat check (coder job-20261110-storyrepeat). Runs on temp copies: the live tools.py, a temp state dir and a temp
queue; touches no live state and sends nothing. Old vs new: the pre-change tools.py (.bak-coder-20261110storyrepeat) is loaded too.
  /home/admin/reels-expert/.venv/bin/python tests/test_story_source_repeat.py
"""
import importlib.util
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path


class _Raises:
    def __init__(self, exc): self.exc = exc
    def __enter__(self): return self
    def __exit__(self, t, v, tb):
        if t is None: raise AssertionError("did not raise")
        self.value = v
        return issubclass(t, self.exc)


class pytest:   # no pytest on this server: tiny stand-in (raises + monkeypatch); run this file directly
    raises = _Raises


class _MP:
    def setenv(self, k, v): os.environ[k] = v
    def setattr(self, o, k, v): setattr(o, k, v)

BC = Path("/opt/hole-mcp/current/bridge_candidate")
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = ["/opt/hole-mcp/current", str(ROOT / "core"), str(ROOT)]
DAY = 86400


def _load(src: Path, name: str):
    tmp = Path(tempfile.mkdtemp())
    shutil.copy(src, tmp / "tools_copy.py")
    spec = importlib.util.spec_from_file_location(name, tmp / "tools_copy.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def env(monkeypatch):
    d = Path(tempfile.mkdtemp())
    monkeypatch.setenv("HOLE_STORY_STATE_DIR", str(d))
    new = _load(Path(os.environ.get("TOOLS_UNDER_TEST") or BC / "tools.py"), "tools_new")
    old_src = BC / "tools.py.bak-coder-20261110storyrepeat"
    old = _load(old_src, "tools_old")
    return d, new, old


def _src(i, purpose="highlight"):
    return {"inspo_id": f"abbykbae:40000000000000000{i:02d}", "purpose": purpose}


def _ledger(d, jobs):
    (d / "story_source_ledger.json").write_text(json.dumps({"updated": "x", "jobs": jobs}))


def _job(jid, days_ago, ids, state="completed", counts=True, fix=False):
    ts = time.time() - days_ago * DAY
    return {"job_id": jid, "state": state, "ts": ts, "at": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(ts)),
            "sources": [{"inspo_id": f"abbykbae:40000000000000000{i:02d}", "purpose": "highlight", "counts": counts,
                         "fix_exempt": fix} for i in ids]}


def _send(T, n, **kw):
    return T._img_dispatch("image_job_send", {"kind": "direct_swap", "sources": [_src(i) for i in range(1, n + 1)], "dry_run": True, **kw})


def test_repeat_inside_14_days_is_dropped(env):
    d, T, _ = env
    _ledger(d, [_job("job-20261108-img-swap-aaaaaa", 2, [2])])
    out = _send(T, 3)
    rc = out["repeat_check"]
    assert [x["inspo_id"] for x in rc["dropped"]] == ["abbykbae:4000000000000000002"]
    assert rc["dropped"][0]["earlier"][0]["job_id"] == "job-20261108-img-swap-aaaaaa"
    assert "fewer than the 3 requested" in rc["message"] and "not padded" in rc["message"]
    assert len(out["job"]["plan"]["image_job"]["sources"]) == 2


def test_older_than_14_days_passes(env):
    d, T, _ = env
    _ledger(d, [_job("job-20261020-img-swap-bbbbbb", 15, [2])])
    out = _send(T, 3)
    assert out["repeat_check"]["dropped"] == [] and len(out["job"]["plan"]["image_job"]["sources"]) == 3


def test_cancelled_job_does_not_block(env):
    d, T, _ = env
    _ledger(d, [_job("job-20261108-img-swap-cccccc", 2, [2], state="cancelled", counts=False)])
    assert _send(T, 3)["repeat_check"]["dropped"] == []


def test_fix_remake_passes_flagged_once(env):
    d, T, _ = env
    _ledger(d, [_job("job-20261108-img-swap-aaaaaa", 2, [2])])
    iid = "abbykbae:4000000000000000002"
    ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 1 * DAY))
    (d / "content_ok.json").write_text(json.dumps({"items": {"story:m1": {"state": "fix", "at": ts, "fix": {"source": iid, "asked_at": ts}}}}))
    # an open Fix record alone is not enough: a plain job for that picture is still a repeat (the a41d7c case)
    assert [x["inspo_id"] for x in _send(T, 3)["repeat_check"]["dropped"]] == [iid]
    out = _send(T, 3, requested_via="Elle Review Fix 1/2 (R-COO-CONTENT-OK), wake x")
    rc = out["repeat_check"]
    assert rc["dropped"] == [] and [x["inspo_id"] for x in rc["fix_exempt"]] == [iid]
    assert out["job"]["plan"]["image_job"]["fix_remake_images"] == ["image_02"]
    assert "REPEAT CHECK" in out["job"]["brief_text"] and "Fix remake" in out["job"]["brief_text"]
    # the Fix record is used up once a Fix job for it is in the ledger: the next one is a plain repeat
    _ledger(d, [_job("job-20261108-img-swap-aaaaaa", 2, [2]), _job("job-20261110-img-fixa-a1", 0.5, [2], fix=True)])
    assert [x["inspo_id"] for x in _send(T, 3, requested_via="Elle Review Fix 2/2")["repeat_check"]["dropped"]] == [iid]
    # a declared Fix with no open Fix record is a repeat too
    (d / "content_ok.json").write_text(json.dumps({"items": {}}))
    assert [x["inspo_id"] for x in _send(T, 3, requested_via="Review Fix")["repeat_check"]["dropped"]] == [iid]


def test_all_repeat_refused(env):
    d, T, _ = env
    _ledger(d, [_job("job-20261108-img-swap-aaaaaa", 2, [1, 2, 3])])
    with pytest.raises(Exception) as e:
        _send(T, 3)
    assert getattr(e.value, "code", "") == "story_source_repeat" or "story_source_repeat" in repr(e.value) or "Refused" in str(e.value)


def test_partial_job_keeps_numbering_and_cap(env):
    d, T, _ = env
    _ledger(d, [_job("job-20261108-img-swap-aaaaaa", 3, [1, 3, 5])])
    out = _send(T, 5)
    job = out["job"]
    assert out["repeat_check"]["sent"] == 2 and out["repeat_check"]["requested"] == 5
    assert job["deliverables"] == ["image_01.jpg", "image_02.jpg", "manifest.json"]
    assert job["plan"]["budget"]["cap_usd"] == round(2 * T.IMG_COST_USD + T.IMG_COST_USD, 2)
    assert "image_01:" in job["brief_text"] and "image_02:" in job["brief_text"] and "image_03:" not in job["brief_text"]
    assert [s["inspo_id"] for s in job["plan"]["image_job"]["sources"]] == ["abbykbae:4000000000000000002", "abbykbae:4000000000000000004"]


def test_ledger_missing_sends_flagged(env):
    d, T, _ = env
    out = _send(T, 2)
    assert out["repeat_check"]["checked"] is False and "unavailable" in out["repeat_check"]["warning"]
    assert len(out["job"]["plan"]["image_job"]["sources"]) == 2


def test_real_send_records_ledger(env):
    d, T, _ = env
    _ledger(d, [])
    posted = []
    T._api = lambda m, p, body=None, **k: posted.append(body) or {"ok": True}
    out = T._img_dispatch("image_job_send", {"kind": "direct_swap", "sources": [_src(1), _src(2)]})
    led = json.loads((d / "story_source_ledger.json").read_text())
    assert [j["job_id"] for j in led["jobs"]] == [out["job_id"]] and len(posted) == 1
    # and a second send of the same picture is now a repeat
    with pytest.raises(Exception):
        T._img_dispatch("image_job_send", {"kind": "direct_swap", "sources": [_src(1), _src(2)]})
    assert len(posted) == 1
    assert (d / "story_jobs_feed.md").read_text().count("image_01") == 1


def test_OLD_code_sends_the_repeat(env):
    """Old vs new: before this change the same repeat went out unchecked."""
    d, T, O = env
    _ledger(d, [_job("job-20261108-img-swap-aaaaaa", 2, [1, 2, 3])])
    old = O._img_dispatch("image_job_send", {"kind": "direct_swap", "sources": [_src(1), _src(2), _src(3)], "dry_run": True})
    assert len(old["job"]["plan"]["image_job"]["sources"]) == 3 and "repeat_check" not in old   # old: repeat sent
    with pytest.raises(Exception):
        _send(T, 3)                                                                              # new: refused


def test_ledger_builder_counts(monkeypatch):
    d = Path(tempfile.mkdtemp())
    db = d / "q.sqlite"
    monkeypatch.setenv("BRIDGE_QUEUE_DB", str(db))
    for m in ("story_images", "story_image_feed"):
        sys.modules.pop(m, None)
    import story_image_feed as F
    c = sqlite3.connect(db)
    c.execute("create table jobs (job_id, state, created_at, payload)")
    now = time.time()

    def add(jid, state, via="x"):
        p = {"requested_via": via, "plan": {"image_job": {"sources": [{"inspo_id": "a:1", "purpose": "cta"}, {"inspo_id": "a:2", "purpose": "highlight"}]}}}
        c.execute("insert into jobs values (?,?,?,?)", (jid, state, now, json.dumps(p)))
    add("job-20261110-img-swap-aaaaaa", "cancelled")
    add("job-20261110-img-swap-bbbbbb", "failed")
    add("job-20261110-img-fixa-cccccc", "completed", "Elle Review Fix 1/2")
    c.commit()
    art = d / "art"
    (art / "job-20261110-img-swap-bbbbbb").mkdir(parents=True)
    (art / "job-20261110-img-swap-bbbbbb" / "image_02.jpg").write_bytes(b"x")
    monkeypatch.setattr(F, "ARTIFACTS", art)
    led = {j["job_id"]: j for j in F.build_ledger()["jobs"]}
    assert [s["counts"] for s in led["job-20261110-img-swap-aaaaaa"]["sources"]] == [False, False]
    assert [s["counts"] for s in led["job-20261110-img-swap-bbbbbb"]["sources"]] == [False, True]   # failed: only the picture that came back
    assert all(s["fix_exempt"] for s in led["job-20261110-img-fixa-cccccc"]["sources"])
    assert "FIX remake" in F.render_jobs_md({"updated": "x", "jobs": list(led.values())})


if __name__ == "__main__":
    import inspect
    bad = 0
    for name, fn in sorted(globals().items()):
        if not name.startswith("test_") or not callable(fn):
            continue
        mp = _MP()
        args = {"env": lambda: env(mp), "monkeypatch": lambda: mp}
        try:
            fn(*[args[p]() for p in inspect.signature(fn).parameters])
            print("PASS", name)
        except Exception as e:  # noqa: BLE001
            bad += 1
            print("FAIL", name, repr(e)[:300])
    sys.exit(1 if bad else 0)
