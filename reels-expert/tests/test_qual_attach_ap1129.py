"""ap1129 NEXT 2a: the server attaches the Qualification BOTH files itself (core/qual_attach.py + the qual_flow hook).
Run in a temp copy of the repo tree:  QF_CORE=/dir/with/staged/files  python -m unittest tests.test_qual_attach_ap1129
(QF_CORE unset = the core dir next to this test = today's code: these tests must fail there). Sandboxed: temp state, a fake
reel_workspace in sys.modules, no live file is read or written."""
import copy, json, os, shutil, sys, tempfile, types, unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="qattach-"))
os.environ["QUAL_FLOW_STATE_DIR"] = str(TMP / "state")
os.environ["QUAL_FLOW_MEDIA_DIR"] = str(TMP / "media")
os.environ["QUAL_FLOW_COPY_DIR"] = str(TMP / "copies")
os.environ["MODELS_STATE_DIR"] = str(TMP / "models")
CORE = os.environ.get("QF_CORE") or str(ROOT / "core")
sys.path.insert(0, CORE)
sys.path.insert(1, str(ROOT / "core"))

NOW = datetime(2026, 12, 1, 3, 0, tzinfo=timezone.utc)     # 10:00 ICT
PID, TAG, TID = "ig_30", "IG30", "camp_0030"
ITEMS = ["QB-aaa", "QB-bbb", "QB-ccc"]


class FakeRW(types.ModuleType):
    """Faithful enough: revisions are checked like reel_workspace does; every call is counted."""
    class RevisionConflict(Exception):
        pass

    def __init__(self):
        super().__init__("reel_workspace")
        self.cards, self.calls, self.files = [], [], set()

    def _read(self):
        return {"cards": copy.deepcopy(self.cards)}

    def _card(self, ec):
        return next((c for c in self.cards if c["id"] == ec), None)

    def media_path(self, name):
        return Path("/x") / name if name in self.files else None

    def save_card(self, payload, *, expected_revision=None, actor="codex"):
        self.calls.append(("save", payload["id"], actor))
        if self._card(payload["id"]) and expected_revision is None:
            raise self.RevisionConflict("expected_revision is required when updating an existing EC")
        c = {**copy.deepcopy(payload), "workspace": {"revision": 1, "test_assignments": []}}
        self.cards.append(c)
        return copy.deepcopy(c)

    def assign_test(self, ec, test_id, *, expected_revision, actor="operator"):
        self.calls.append(("assign", ec, actor))
        c = self._card(ec)
        if c["workspace"]["revision"] != expected_revision:
            raise self.RevisionConflict("EC changed")
        if not any(t["test_id"] == test_id for t in c["workspace"]["test_assignments"]):
            c["workspace"]["test_assignments"].append({"test_id": test_id, "profile_id": PID if test_id == TID else "ig_31",
                                                       "stage": "account_qualification"})
            c["workspace"]["revision"] += 1
        return copy.deepcopy(c)

    def attach_output(self, ec, rv, *, output, qa_status, expected_revision, actor="codex"):
        self.calls.append(("attach", ec, rv, actor))
        c = self._card(ec)
        if c["workspace"]["revision"] != expected_revision:
            raise self.RevisionConflict("EC changed")
        v = next(x for x in c["variants"] if x["id"] == rv)
        v.update(output=output, qa_status=qa_status)
        c["workspace"]["revision"] += 1
        return copy.deepcopy(c)


RW = FakeRW()
sys.modules["reel_workspace"] = RW
import qual_flow as QF          # noqa: E402


def media_rows(pid=PID, set_id="QFS-aaa111", status="both_ready", copies=2):
    rows = {}
    for n, it in enumerate(ITEMS, 1):
        for cp in range(1, copies + 1):
            mid = f"qf-{it}{'-c2' if cp == 2 else ''}__{pid}"
            url = f"/api/reel-workspace/media/{(it + pid + str(cp)).encode().hex()[:32]}.mp4"
            rows[mid] = {"id": mid, "set_id": set_id, "profile_id": pid, "account_tag": "IG" + pid[3:], "item": it, "n": n,
                         "copy": cp, "status": status, "media_url": url if status == "both_ready" else None,
                         "source_reel": f"https://www.instagram.com/reel/SRC{it[-3:]}", "usr": 40.0}
    return rows


def store(pid=PID, set_id="QFS-aaa111", on=True, **kw):
    d = QF._empty()
    d["config"]["auto_attach"] = on
    d["media"] = media_rows(pid, set_id, **kw)
    d["sets"] = {pid: {"set_id": set_id, "items": ITEMS, "ids": list(d["media"]), "copies": 2}}
    return d


def view(pid=PID, tag=TAG, tid=TID):
    return {"accounts": [{"profile_id": pid, "tag": tag, "batch": {"released": True}, "hold": None, "test": {"id": tid}}]}


CAMPS = {TID: {"id": TID, "profile_id": PID, "ofm_stage": "account_qualification", "strategy_cluster": {"id": "C2"}},
         "camp_0031": {"id": "camp_0031", "profile_id": "ig_31", "ofm_stage": "account_qualification", "strategy_cluster": {"id": "C2"}}}


class Base(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(TMP / "state", ignore_errors=True)
        (TMP / "state").mkdir(parents=True)
        RW.cards, RW.calls = [], []
        RW.files = set()
        for pid in (PID, "ig_31"):
            for m in media_rows(pid).values():
                RW.files.add(m["media_url"].rsplit("/", 1)[-1])
        try:
            import qual_attach as QA     # the module this change adds (absent today)
        except ImportError:
            QA = None
        self.QA = QA
        if QA:
            QA.CAMPAIGN_HOOK = lambda tid: copy.deepcopy(CAMPS.get(tid))

    def need(self):
        if self.QA is None:
            self.fail("core/qual_attach.py does not exist: the server cannot attach the files")
        return self.QA

    def run_attach(self, d, v=None, **kw):
        return self.need().attach(d, v or view(), NOW, kw.pop("dry", False), **kw)

    def outputs(self):
        return sorted(v.get("output") for c in RW.cards for v in c["variants"] if v.get("output"))


class Attach(Base):
    def test_a1_full_set_attached_in_the_record_shape(self):
        d = store()
        out = self.run_attach(d)
        self.assertEqual([], out["errors"])
        self.assertEqual(3, len(RW.cards))                      # one card per bank Reel
        for c in RW.cards:
            self.assertEqual(["RV1", "RV2"], [v["id"] for v in c["variants"]])
            self.assertEqual("account_qualification", c["stage"])
            self.assertEqual("C2", c["strategy_cluster"])
            self.assertEqual(TID, c["workspace"]["test_assignments"][0]["test_id"])
            self.assertTrue(c["title"].startswith(f"Qualification {TAG} #"))
        self.assertEqual(sorted(m["media_url"] for m in d["media"].values()), self.outputs())
        self.assertTrue(all(call[-1] == "server:qual_attach" for call in RW.calls))

    def test_a2_never_twice_rerun_changes_nothing(self):
        d = store()
        self.run_attach(d)
        n = len(RW.calls)
        out = self.run_attach(d)
        self.assertEqual([], out["attached"])
        self.assertEqual(n, len(RW.calls))
        self.assertEqual(6, len(self.outputs()))

    def test_a3_file_already_on_a_producer_card_is_not_attached_again(self):
        d = store()
        url = d["media"][f"qf-QB-aaa__{PID}"]["media_url"]
        RW.cards.append({"id": "EC-DRAFT-PRODUCER", "variants": [{"id": "RV1", "output": "https://ai.holeacquisition.com" + url}],
                         "workspace": {"revision": 3, "test_assignments": [{"test_id": TID}]}})
        self.run_attach(d)
        self.assertEqual(1, sum(1 for o in self.outputs() if o.endswith(url.rsplit("/", 1)[-1])))   # still only the Producer's
        self.assertEqual(6, len(self.outputs()))                 # 5 new + the Producer's 1

    def test_a4_resume_after_a_crash_between_save_and_attach(self):
        d = store()
        real = RW.attach_output
        RW.attach_output = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("crash"))
        out = self.run_attach(d)
        RW.attach_output = real
        self.assertEqual(3, len(out["errors"]))
        self.assertEqual(3, len(RW.cards))
        self.run_attach(d)
        self.assertEqual(3, len(RW.cards))                       # no second card
        self.assertEqual(6, len(self.outputs()))

    def test_a5_missing_file_holds_the_whole_set_with_a_plain_reason(self):
        d = store()
        gone = d["media"][f"qf-QB-bbb-c2__{PID}"]["media_url"].rsplit("/", 1)[-1]
        RW.files.discard(gone)
        out = self.run_attach(d)
        self.assertEqual([], RW.cards)
        self.assertEqual(1, len(out["held"]))
        why = d["attach_holds"][PID]["why"]
        self.assertIn("QB-bbb copy 2", why)
        self.assertIn("missing on the server", why)
        self.assertNotIn("Error", why)
        RW.files.add(gone)                                       # back: the hold lifts and the set goes on
        self.run_attach(d)
        self.assertNotIn(PID, d["attach_holds"])
        self.assertEqual(6, len(self.outputs()))

    def test_a6_failed_copy_holds_and_other_accounts_still_attach(self):
        d = store()
        d["media"][f"qf-QB-ccc-c2__{PID}"]["status"] = "copy_failed"
        other = store("ig_31", "QFS-bbb222")
        d["media"].update(other["media"])
        d["sets"].update(other["sets"])
        v = {"accounts": view()["accounts"] + view("ig_31", "IG31", "camp_0031")["accounts"]}
        out = self.run_attach(d, v)
        self.assertIn("could not be built", d["attach_holds"][PID]["why"])
        self.assertEqual(3, len(RW.cards))                       # IG31 only
        self.assertTrue(all(c["profile_id"] == "ig_31" for c in RW.cards))
        self.assertEqual(1, len(out["held"]))

    def test_a7_files_on_their_way_wait_without_a_hold(self):
        d = store()
        d["media"][f"qf-QB-aaa-c2__{PID}"]["status"] = "copy_pending"
        out = self.run_attach(d)
        self.assertEqual([], RW.cards)
        self.assertEqual([], out["held"])
        self.assertEqual(1, len(out["waiting"]))

    def test_a8_closed_test_holds(self):
        CAMPS[TID]["archived"] = True
        try:
            d = store()
            self.run_attach(d)
            self.assertEqual([], RW.cards)
            self.assertIn("closed", d["attach_holds"][PID]["why"])
        finally:
            CAMPS[TID].pop("archived")

    def test_a9_card_archived_by_a_person_is_not_made_again(self):
        d = store()
        self.run_attach(d)
        RW.cards[0]["workspace"]["archived_at"] = "2026-12-01T00:00:00Z"
        for v in RW.cards[0]["variants"]:
            v.pop("output")
        n = len(RW.cards)
        self.run_attach(d)
        self.assertEqual(n, len(RW.cards))
        self.assertIn("archived by a person", d["attach_holds"][PID]["why"])

    def test_a10_run_cap_and_dry_run(self):
        d = store()
        out = self.run_attach(d, dry=True)
        self.assertEqual([], RW.calls)
        self.assertEqual(3, len(out["attached"]))
        out = self.run_attach(d, cap=2)
        self.assertEqual(2, len(RW.cards))
        self.assertTrue(any("run cap" in w["why"] for w in out["waiting"]))

    def test_a11_switch_off_by_default(self):
        QA = self.need()
        self.assertFalse(QA.on(QF._empty()))
        self.assertFalse(QA.on({"config": {"auto_attach": "yes"}}))
        self.assertTrue(QA.on({"config": {"auto_attach": True}}))

    def test_a13_a_file_attached_by_someone_else_mid_run_is_not_attached_twice(self):
        d = store()
        url = d["media"][f"qf-QB-aaa__{PID}"]["media_url"]
        real = RW.assign_test

        def race(ec, tid, **k):   # the Producer attaches the same file while the server is between its calls
            if not any(c["id"] == "EC-DRAFT-RACE" for c in RW.cards):
                RW.cards.append({"id": "EC-DRAFT-RACE", "variants": [{"id": "RV1", "output": url}], "workspace": {"revision": 1}})
            return real(ec, tid, **k)
        RW.assign_test = race
        try:
            self.run_attach(d)
        finally:
            RW.assign_test = real
        self.assertEqual(1, self.outputs().count(url))

    def test_a12_attached_file_passes_the_bank_lineage_check_the_scheduler_uses(self):
        d = store()
        self.run_attach(d)
        QF._save(QF.STORE, d)
        c = RW.cards[0]
        work = {"test_assignments": [{"test_id": TID, "profile_id": PID}]}
        self.assertTrue(QF.lineage_ok_work(c["variants"][0]["output"], work))


class Flow(Base):
    """The qual_flow side: with the switch on, the next step and the run no longer ask the Producer."""
    def acct(self):
        return {"profile_id": PID, "tag": TAG, "role": "qualify", "state": "qualifying", "test": {"id": TID},
                "checklist": {"items": []}, "cooldown": {"ready": True}}

    def batch(self, attached=0):
        return {"released": True, "n": 6, "in_both": 6, "scheduled": 0, "published": 0, "attached": attached}

    def test_f1_next_step_is_the_server_not_the_producer(self):
        d = store()
        nx, _ = QF._next_step(self.acct(), d, self.batch(), {"items": ITEMS}, NOW)
        self.assertEqual("Autopilot", nx["owner"])
        self.assertNotIn("Producer", nx["text"])

    def test_f2_next_step_shows_the_hold_reason(self):
        d = store()
        d["attach_holds"] = {PID: {"why": "IG30: bank Reel QB-bbb copy 2 is marked ready but its file is missing on the server"}}
        nx, _ = QF._next_step(self.acct(), d, self.batch(), {"items": ITEMS}, NOW)
        self.assertIn("missing on the server", nx["text"])

    def test_f3_switch_off_keeps_the_producer_step(self):
        d = store(on=False)
        nx, _ = QF._next_step(self.acct(), d, self.batch(), {"items": ITEMS}, NOW)
        self.assertEqual("Producer", nx["owner"])

    def _run(self, on):
        d = store(on=on)
        QF._save(QF.STORE, d)
        f = {"at": QF._iso(NOW), "accounts": [self.acct()], "qualified": 2, "target": 5, "gap": 3, "bank": []}
        seen = {}
        saved = {k: getattr(QF, k) for k in ("facts", "read_acks", "sync_oneoffs", "_analyst_want", "_elle_item", "brief_md",
                                              "_posts", "default_get")}
        QF.facts = lambda now=None: f
        QF.read_acks = lambda f, d, dry: {}
        QF.sync_oneoffs = lambda want, dry: seen.update(want) or {}
        QF._analyst_want = lambda v, d, now: {}
        QF._elle_item = lambda v, now, dry: None
        QF.brief_md = lambda v, d: ""
        QF._posts = lambda: []
        QF.default_get = lambda: {"items": ITEMS, "at": "2026-11-30T00:00:00Z", "by": "Elle"}
        sys.modules["qual_autoschedule"] = types.SimpleNamespace(run=lambda dry=False: {})
        try:
            out = QF.run(now=NOW)
        finally:
            for k, v in saved.items():
                setattr(QF, k, v)
            sys.modules.pop("qual_autoschedule", None)
        return out, seen

    def test_f4_run_attaches_and_files_no_producer_item(self):
        out, want = self._run(on=True)
        self.assertEqual([], [e for e in out["errors"] if "auto_attach" in e])
        self.assertFalse([k for k in want if k.startswith("qualflow-producer-")], want.keys())
        self.assertEqual(6, len(self.outputs()))
        nxt = json.loads((Path(os.environ["QUAL_FLOW_STATE_DIR"]) / "qual_flow_status.json").read_text())["view"]["accounts"][0]["next"]
        self.assertEqual("Autopilot", nxt["owner"])

    def test_f5_run_with_the_switch_off_is_exactly_today(self):
        out, want = self._run(on=False)
        self.assertTrue([k for k in want if k.startswith("qualflow-producer-")])
        self.assertEqual([], RW.cards)


if __name__ == "__main__":
    unittest.main()
