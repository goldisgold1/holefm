"""speed-1203: one parse of campaigns.json per run, and a changed file is always re-read.
Runs on a temp campaigns.json (never live state).
Run: .venv/bin/python tests/test_campaigns_memo_1203.py (plain script, like the other tests here)"""
import builtins, io, json, os, sys, tempfile, time, traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "core"))
from core import reel_workspace as RW  # noqa: E402

S = RW.S
_open = io.open


def _camps(name="aa"):
    return [{"id": f"T{i}", "name": name, "variants": [{"version": 1, "reels": [f"https://www.instagram.com/reel/r{i}/"]}]}
            for i in range(1, 4)]


def _write(path, camps):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps({"version": 1, "campaigns": camps}), encoding="utf-8")
    os.replace(tmp, path)


class _Patch:
    """Minimal monkeypatch: setattr now, undo at the end."""
    def __init__(self):
        self.undo = []

    def setattr(self, obj, name, value):
        self.undo.append((obj, name, getattr(obj, name)))
        setattr(obj, name, value)

    def close(self):
        for obj, name, value in reversed(self.undo):
            setattr(obj, name, value)


class Reads:
    """Counts opens-for-read of one path through io.open (Path.read_text goes through it)."""
    def __init__(self, path, mp):
        self.n, self.path = 0, os.fspath(path)

        def opener(file, mode="r", *a, **k):
            if "r" in mode and "+" not in mode and isinstance(file, (str, os.PathLike)) and os.fspath(file) == self.path:
                self.n += 1
            return _open(file, mode, *a, **k)
        mp.setattr(io, "open", opener)
        mp.setattr(builtins, "open", opener)


def _fresh(tmp, mp, camps):
    path = tmp / "campaigns.json"
    _write(path, camps)
    mp.setattr(S, "CAMPAIGNS", path)
    memo = sys.modules.get("_reels_campaigns_memo")
    if memo is not None:
        mp.setattr(memo, "key", None)
    time.sleep(1.1)   # let the file settle (the memo is only stored for a file still for 1 s)
    return path


def test_one_run_reads_campaigns_once(tmp, mp):
    path = _fresh(tmp, mp, _camps())
    reads = Reads(path, mp)
    card = {"id": "EC1", "variants": [{"id": f"rv{i}"} for i in range(1, 4)], "workspace": {}}
    links = [{"rv_id": f"rv{1 + n % 3}", "test_id": f"T{1 + n % 3}", "campaign_version": 1,
              "url": f"https://www.instagram.com/reel/r{1 + n % 3}/"} for n in range(300)]   # 300 lineage rows
    summary = RW._summary(card, links)
    for _ in range(5):
        S.get_campaigns()
    assert summary["test_linked_variant_count"] == 3, summary   # same answer as before
    assert reads.n == 1, f"campaigns.json was read {reads.n} times in one run (want 1)"


def test_changed_file_is_reread(tmp, mp):
    path = _fresh(tmp, mp, _camps("aa"))
    assert S.get_campaign("T1")["name"] == "aa"
    assert S.get_campaign("T1")["name"] == "aa"               # served from the memo
    _write(path, _camps("bb"))                                 # atomic replace, as campaigns_transaction does
    assert S.get_campaign("T1")["name"] == "bb", "atomic replace not picked up"
    time.sleep(1.1)
    assert S.get_campaign("T1")["name"] == "bb"               # settled: the memo now holds bb
    st = os.stat(path)
    raw = path.read_text(encoding="utf-8").replace('"bb"', '"cc"')   # same size, written in place
    with _open(path, "w", encoding="utf-8") as f:
        f.write(raw)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))        # forge the old mtime: only ctime can tell
    assert os.stat(path).st_size == st.st_size and os.stat(path).st_mtime_ns == st.st_mtime_ns
    got = S.get_campaign("T1")["name"]
    assert got == "cc", f"stale copy served after an in-place same-size write: {got}"
    assert [c["name"] for c in S.get_campaigns()] == ["cc"] * 3
    path.unlink()
    assert S.get_campaign("T1") is None and S.get_campaigns() == [], "deleted file still served"


def test_models_shares_the_one_read(tmp, mp):
    """models.accounts() reads the campaigns once per account in slot_plan / next_test: it must use the same one parse."""
    from core import models as M
    path = _fresh(tmp, mp, _camps())
    mp.setattr(S, "STATE", tmp)
    mp.setattr(M, "STATE", tmp)
    reads = Reads(path, mp)
    for _ in range(20):
        assert [c["id"] for c in M._campaigns()] == ["T1", "T2", "T3"]
        S.get_campaign("T2")
    assert reads.n == 1, f"campaigns.json was read {reads.n} times by models + state (want 1)"


def test_callers_get_their_own_copy(tmp, mp):
    _fresh(tmp, mp, _camps("aa"))
    S.get_campaign("T1")
    S.get_campaign("T1")["name"] = "edited"
    S.get_campaigns()[0]["name"] = "edited"
    assert S.get_campaign("T1")["name"] == "aa", "a caller's edit leaked into the memo"
    assert S.get_campaigns()[0]["name"] == "aa", "a caller's edit leaked into the memo"
    assert S.get_campaign("nope") is None


if __name__ == "__main__":
    failed = 0
    for name, fn in [(k, v) for k, v in list(globals().items()) if k.startswith("test_")]:
        mp = _Patch()
        with tempfile.TemporaryDirectory() as d:
            try:
                fn(Path(d), mp)
                print(f"PASS {name}")
            except AssertionError as exc:
                failed += 1
                print(f"FAIL {name}: {exc or traceback.format_exc().strip().splitlines()[-2].strip()}")
            finally:
                mp.close()
    print(f"{failed} failed")
    sys.exit(1 if failed else 0)
