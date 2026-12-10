"""speed2-1203: one parse per run of reel_lineage.json and accounts.json; a changed file is always re-read; callers get their own
copies; the data handed out is the same as before. Runs on temp files (never live state).
Run: .venv/bin/python tests/test_speed2_1203.py (plain script). AT_CORE=<dir> runs it against another core dir (release dry run)."""
import builtins, io, json, os, sys, tempfile, time, traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORE = Path(os.environ.get("AT_CORE") or ROOT / "core")
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(CORE))
import funnels as F  # noqa: E402
import models as M  # noqa: E402

RL, FA = F.RL, F.FA
_open = io.open


class _Patch:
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
        prev = io.open   # chains to an earlier counter

        def opener(file, mode="r", *a, **k):
            if "r" in mode and "+" not in mode and isinstance(file, (str, os.PathLike)) and os.fspath(file) == self.path:
                self.n += 1
            return prev(file, mode, *a, **k)
        mp.setattr(io, "open", opener)
        mp.setattr(builtins, "open", opener)


def _write(path, data, replace=True):
    if replace:
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, path)
    else:                                   # in place, same inode
        with _open(path, "r+", encoding="utf-8") as fh:
            fh.write(json.dumps(data)); fh.truncate()


def _lineage(tag="a"):
    return {"schema_version": "reel-lineage.v1", "records": [
        {"profile_id": f"P{i % 2}", "test_id": f"T{i % 3}", "reel_url": f"https://www.instagram.com/reel/{tag}{i}/",
         "reel_ofm_eligible": True, "n": i} for i in range(12)]}


def _accounts(tag="aa"):
    return {"profiles": [{"id": f"P{i}", "platform": "instagram", "label": tag, "nested": {"k": [i]}} for i in range(5)]}


def _settle():
    time.sleep(1.1)   # the memo is only stored for a file still for 1 s


def _rl(tmp, mp, data):
    path = tmp / "reel_lineage.json"
    _write(path, data)
    mp.setattr(RL, "REGISTRY_PATH", path)
    _settle()
    return path


def _fa(tmp, mp, data):
    path = tmp / "accounts.json"
    _write(path, data)
    mp.setattr(FA, "_path", lambda: path)
    mp.setattr(M, "STATE", tmp)
    _settle()
    return path


def _old_records(data, pid=None, tid=None):
    rows = list(data["records"])
    if pid:
        rows = [r for r in rows if str(r.get("profile_id")) == str(pid)]
    if tid:
        rows = [r for r in rows if str(r.get("test_id")) == str(tid)]
    return rows


# ---- reel_lineage ---------------------------------------------------------------------------------------------------------
def test_lineage_read_once(tmp, mp):
    path = _rl(tmp, mp, _lineage())
    reads = Reads(path, mp)
    for _ in range(20):
        RL.records(profile_id="P1", test_id="T2")
        RL.coverage(profile_id="P0")
    assert reads.n == 1, f"reel_lineage.json read {reads.n} times for 40 reads (want 1)"


def test_lineage_same_output(tmp, mp):
    data = _lineage()
    _rl(tmp, mp, data)
    for pid, tid in ((None, None), ("P1", None), (None, "T0"), ("P0", "T2"), ("nope", None)):
        for _ in range(2):   # first = fresh parse, second = memo
            got = RL.records(profile_id=pid, test_id=tid)
            assert json.dumps(got) == json.dumps(_old_records(data, pid, tid)), f"records({pid},{tid}) differs"


def test_lineage_changed_file_reread(tmp, mp):
    path = _rl(tmp, mp, _lineage("a"))
    RL.records(); RL.records()
    _write(path, _lineage("b"), replace=False)          # same size, same inode, in place
    assert RL.records()[0]["reel_url"].endswith("/b0/"), "stale lineage served after an in-place same-size write"
    _settle(); RL.records()
    _write(path, _lineage("c"))                          # os.replace
    assert RL.records()[0]["reel_url"].endswith("/c0/"), "stale lineage served after a replace"
    path.unlink()
    assert RL.records() == [], "deleted lineage file still served"


def test_lineage_caller_copy(tmp, mp):
    _rl(tmp, mp, _lineage())
    RL.records(); RL.records()[0]["n"] = "edited"
    RL.records(profile_id="P0")[0]["n"] = "edited"
    assert RL.records()[0]["n"] == 0, "a caller's edit leaked into the lineage memo"


# ---- fresh_accounts / funnels.profile / models ----------------------------------------------------------------------------
def test_accounts_read_once(tmp, mp):
    path = _fa(tmp, mp, _accounts())
    reads = Reads(path, mp)
    for _ in range(20):
        FA.read_profiles(); FA.read_profile("P3"); F.profile("P2"); M._profiles()
    assert reads.n == 1, f"accounts.json read {reads.n} times for 80 reads (want 1)"


def test_accounts_same_output(tmp, mp):
    data = _accounts()
    _fa(tmp, mp, data)
    for _ in range(2):
        assert json.dumps(FA.read_profiles()) == json.dumps(data["profiles"])
        assert json.dumps(FA._registry()) == json.dumps(data)
        assert json.dumps(F.profile("P4")) == json.dumps(data["profiles"][4])
        assert F.profile("nope") is None
        assert json.dumps(M._profiles()) == json.dumps(data["profiles"])


def test_accounts_changed_file_reread(tmp, mp):
    path = _fa(tmp, mp, _accounts("aa"))
    F.profile("P1"); F.profile("P1")
    _write(path, _accounts("bb"), replace=False)
    assert F.profile("P1")["label"] == "bb", "stale account served after an in-place same-size write"
    assert FA.read_profiles()[0]["label"] == "bb"
    _settle(); F.profile("P1")
    _write(path, _accounts("cc"))
    assert F.profile("P1")["label"] == "cc" and M._profiles()[0]["label"] == "cc", "stale account served after a replace"


def test_accounts_caller_copy(tmp, mp):
    _fa(tmp, mp, _accounts())
    FA.read_profiles()
    FA.read_profiles()[0]["label"] = "edited"
    FA._registry()["profiles"][0]["nested"]["k"].append(9)
    F.profile("P0")["label"] = "edited"
    F.profile("P0")["nested"]["k"].append(9)
    assert F.profile("P0") == {"id": "P0", "platform": "instagram", "label": "aa", "nested": {"k": [0]}}, "an edit leaked"
    assert FA.read_profiles()[0]["label"] == "aa" and M._profiles()[0]["label"] == "aa", "an edit leaked into the shared rows"


def test_missing_file_uses_config_fallback(tmp, mp):
    path = tmp / "accounts.json"
    mp.setattr(FA, "_path", lambda: path)
    rows = [{"id": "C1", "fresh_setup": None}]
    assert FA.read_profile("C1", fallback=lambda: rows) == {"id": "C1", "fresh_setup": None}
    assert FA.read_profile("C1", fallback=lambda: rows) is not rows[0], "fallback row handed out without a copy"


def test_replaced_profiles_honoured(tmp, mp):
    _fa(tmp, mp, _accounts())
    mp.setattr(F, "profiles", lambda **kw: [{"id": "X9", "label": "from the test"}])
    assert F.profile("X9") == {"id": "X9", "label": "from the test"}, "a test's replaced funnels.profiles was ignored"
    assert F.profile("P0") is None


# ---- round 2: json_memo + its read-only callers, cluster_bank.main_posting, reel_workspace._summary -----------------------
def _jm():
    import json_memo as JM
    return JM


def test_json_memo_read_once_and_reread(tmp, mp):
    JM = _jm()
    path = tmp / "sourcing.json"
    _write(path, {"reels": {"a": {"creator": "X"}}})
    _settle()
    reads = Reads(path, mp)
    for _ in range(20):
        assert JM.shared(path, {})["reels"]["a"]["creator"] == "X"
    assert reads.n == 1, f"sourcing.json read {reads.n} times for 20 reads (want 1)"
    _write(path, {"reels": {"a": {"creator": "Y"}}}, replace=False)
    assert JM.shared(path, {})["reels"]["a"]["creator"] == "Y", "stale value after an in-place same-size write"
    path.write_text("{not json", encoding="utf-8")
    assert JM.shared(path, {"d": 1}) == {"d": 1}, "invalid JSON must give the default"
    path.unlink()
    assert JM.shared(path, None) is None, "missing file must give the default"


def test_sheet_picks_ranking_reads_once(tmp, mp):
    import sheet_picks as SP
    (tmp / "state").mkdir()
    _write(tmp / "state" / "sourcing.json", {"reels": {"c1": {"creator": "Ann"}}})
    _write(tmp / "state" / "reel_labels.json", {"labels": {"c1": {"x": 1}}})
    mp.setattr(SP, "ROOT", tmp)
    for hook in ("CREATOR_HOOK", "LABELS_HOOK"):
        if hasattr(SP, hook):
            mp.setattr(SP, hook, None)
    _settle()
    r1, r2 = Reads(tmp / "state" / "sourcing.json", mp), Reads(tmp / "state" / "reel_labels.json", mp)
    for _ in range(20):
        assert SP._creator_fn()("c1") == "ann" and SP._labels() == {"c1": {"x": 1}}
    assert (r1.n, r2.n) == (1, 1), f"sourcing / labels read {r1.n} / {r2.n} times for 20 rankings (want 1 / 1)"


def test_replaced_read_honoured(tmp, mp):
    import iterate_view as IV
    mp.setattr(IV, "_read", lambda name, default: {})
    assert IV.look_metrics() == [], "a test's replaced iterate_view._read was ignored"


def test_main_posting_reads_campaigns_once(tmp, mp):
    import cluster_bank as CB
    S = F.S
    st = tmp / "state"; st.mkdir()
    camps = [{"id": "T1", "ofm_stage": "production", "strategy_cluster": {"id": "c5"}},
             {"id": "T2", "ofm_stage": "production", "strategy_cluster": "c7", "failed": True}]
    _write(st / "campaigns.json", {"version": 1, "campaigns": camps})
    mp.setattr(CB, "ROOT", tmp); mp.setattr(S, "CAMPAIGNS", st / "campaigns.json"); mp.setattr(S, "STATE", st)
    memo = sys.modules.get("_reels_campaigns_memo")
    if memo is not None:
        mp.setattr(memo, "key", None)
    _settle()
    reads = Reads(st / "campaigns.json", mp)
    for _ in range(20):
        assert CB.main_posting(hold={}) == {"C5"}
    assert reads.n == 1, f"campaigns.json read {reads.n} times by main_posting x20 (want 1)"


def test_workspace_summary_same_test(tmp, mp):
    import reel_workspace as RW
    S = RW.S
    st = tmp / "state"; st.mkdir()
    url = "https://www.instagram.com/reel/abc/"
    camps = [{"id": "T1", "variants": [{"version": 2, "reels": [url]}]}, {"id": "T1", "variants": []}]
    _write(st / "campaigns.json", {"version": 1, "campaigns": camps})
    mp.setattr(S, "CAMPAIGNS", st / "campaigns.json")
    memo = sys.modules.get("_reels_campaigns_memo")
    if memo is not None:
        mp.setattr(memo, "key", None)
    _settle()
    card = {"id": "E1", "variants": [{"id": "RV1"}], "workspace": {}}
    links = [{"rv_id": "RV1", "url": url, "test_id": "T1", "campaign_version": 2}]
    reads = Reads(st / "campaigns.json", mp)
    for _ in range(10):
        got = RW._summary(card, links)
        assert got["test_linked_variant_count"] == 1, "the first T1 row (version 2 holds the Reel) must link RV1"
    assert reads.n == 1, f"campaigns.json read {reads.n} times for 10 summaries (want 1)"
    old = S.get_campaign
    mp.setattr(S, "get_campaign", lambda cid: None)   # a test that replaced get_campaign is honoured
    assert RW._summary(card, links)["test_linked_variant_count"] == 0, "a test's replaced get_campaign was ignored"
    mp.setattr(S, "get_campaign", old)
    assert RW._summary(card, links) == got


# ---- round 3: models role index, stagea_retry shared reads, rank_clusters live flag -----------------------------------------
def test_models_role_index_same_roles(tmp, mp):
    camps = [{"id": "T1", "profile_id": "A", "account_role": "tester", "created": "1"},
             {"id": "T2", "profile_ids": ["A", "B"], "account_role": "production", "created": "2"},
             {"id": "T3", "profile_id": "C", "profile_ids": ["C"], "account_role": "", "created": "3"},
             {"id": "T4", "account_role": "production", "created": "4"},
             {"id": "T5", "profile_id": "B", "created": "0", "account_role": "tester"}]
    profs = [{"id": i, "platform": "instagram"} for i in ("A", "B", "C", "D", None)] + [{"id": "E", "platform": "facebook"}]
    assert hasattr(M, "_camps_by_profile"), "no role index"
    idx = M._camps_by_profile(camps)
    for p in profs:
        assert M._derived_role(p, camps, idx) == M._derived_role(p, camps), f"role differs for {p}"
    assert M._camps_by_profile([{"id": "X", "profile_ids": "A"}]) is None, "a string profile_ids must use the old scan"


def test_rank_clusters_has_live_flag(tmp, mp):
    import inspect
    import next_test as NT
    assert "live" in inspect.signature(NT.rank_clusters).parameters, "rank_clusters cannot be told the data is the live dataset"
    assert NT._is_live_data(None) and not NT._is_live_data({"clusters": []}), "the old live rule changed"


def test_stagea_retry_reads_cards_once(tmp, mp):
    import stagea_retry as SR
    import reel_workspace as RW
    path = tmp / "episode_cards.json"
    _write(path, {"version": 1, "cards": [{"id": "E1"}]})
    mp.setattr(RW, "CARDS", path)
    _settle()
    reads = Reads(path, mp)
    for _ in range(10):
        assert SR._cards_readonly(RW) == [{"id": "E1"}]
    assert reads.n == 1, f"episode_cards.json read {reads.n} times for 10 (want 1)"
    path.write_text("[1, 2]", encoding="utf-8")
    try:
        SR._cards_readonly(RW)
        raise AssertionError("a malformed card store must raise, as RW._read does")
    except ValueError:
        pass


if __name__ == "__main__":
    failed = 0
    for name, fn in [(k, v) for k, v in list(globals().items()) if k.startswith("test_")]:
        mp = _Patch()
        for memo in ("_reels_lineage_memo", "_reels_accounts_memo"):
            if memo in sys.modules:
                mp.setattr(sys.modules[memo], "key", None)
        with tempfile.TemporaryDirectory() as d:
            try:
                fn(Path(d), mp)
                print(f"PASS {name}")
            except Exception as exc:   # an error is a failure too
                failed += 1
                print(f"FAIL {name}: {type(exc).__name__}: {exc or traceback.format_exc().strip().splitlines()[-2].strip()}")
            finally:
                mp.close()
    n = sum(1 for k in list(globals()) if k.startswith("test_"))
    print(f"{failed} failed")
    print(f"Ran {n} tests")   # summary lines the release dry run reads
    print("OK" if not failed else f"FAILED (failures={failed})")
    sys.exit(1 if failed else 0)
