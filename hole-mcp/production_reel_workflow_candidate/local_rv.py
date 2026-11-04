"""Fixed three-RV native finishing companion; no provider/publication operations.

Uses native build_ass and c5_variant_prep render settings. The derivative omits
the native -map_metadata -1 flag: no unsolicited metadata/sanitizer stage.
"""
from contextlib import contextmanager
from dataclasses import dataclass, asdict
import json
import math
import os
from pathlib import Path
import sqlite3
import subprocess
import time
import uuid

from generation_candidate.batch_mcp.validation import canonical, digest
from .contracts import require, sha, identifier, bytes_hash

SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
INSERT INTO meta VALUES('schema','owned-local-rv.v1');
CREATE TABLE runs(id TEXT PRIMARY KEY,tenant TEXT,subject TEXT,receipt TEXT,plan TEXT,state TEXT,created REAL);
CREATE TABLE variants(run_id TEXT,label TEXT,sha256 TEXT,size INTEGER,PRIMARY KEY(run_id,label));
CREATE TRIGGER runs_identity_immutable BEFORE UPDATE ON runs
WHEN NEW.id IS NOT OLD.id OR NEW.tenant IS NOT OLD.tenant OR NEW.subject IS NOT OLD.subject OR
 NEW.receipt IS NOT OLD.receipt OR NEW.plan IS NOT OLD.plan OR NEW.created IS NOT OLD.created
BEGIN SELECT RAISE(ABORT,'immutable'); END;
CREATE TRIGGER runs_transition_only BEFORE UPDATE ON runs
WHEN NOT(OLD.state='rendering' AND NEW.state='rendered') BEGIN SELECT RAISE(ABORT,'invalid_transition'); END;
CREATE TRIGGER runs_no_delete BEFORE DELETE ON runs BEGIN SELECT RAISE(ABORT,'immutable'); END;
CREATE TRIGGER variants_no_update BEFORE UPDATE ON variants BEGIN SELECT RAISE(ABORT,'immutable'); END;
CREATE TRIGGER variants_no_delete BEFORE DELETE ON variants BEGIN SELECT RAISE(ABORT,'immutable'); END;
"""
FILTERS = {
    "A": "ass=captions.ass",
    "B": "ass=captions.ass,ass=opening.ass",
    "C": "crop=iw*0.97:ih*0.97:(iw-ow)/2:(ih-oh)/2,scale=720:1280:flags=lanczos,ass=captions.ass",
}
AXES = {"A": "spoken_captions_control", "B": "opening_spoken_line_emphasis", "C": "restrained_center_crop"}


@dataclass(frozen=True)
class AcceptedRVPlan:
    """Trusted native human receipt factory output, never model/tool JSON."""
    reference: str
    tenant: str
    subject: str
    ec_id: str
    master_job_id: str
    master_sha256: str
    duration_ms: int
    cues: tuple[dict, ...]
    reel_variant_ids: tuple[str, str, str]
    profile: str = "c5-spoken-captions-hook-crop.v1"


class RVStore:
    def __init__(self, database, storage_root, *, admission=None):
        self.database, self.root, self.admission = Path(database).absolute(), Path(storage_root).absolute(), admission
        require(self.database.is_file() and not self.database.is_symlink() and self.root.is_dir() and not self.root.is_symlink(),
                "local_rv_offline_provisioning_required")
        require(callable(admission), "shared_writer_admission_required")
        with self.read() as db:
            row = db.execute("SELECT value FROM meta WHERE key='schema'").fetchone()
            require(row and row[0] == "owned-local-rv.v1", "local_rv_schema_required")
            triggers={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
            require({"runs_identity_immutable","runs_transition_only","runs_no_delete","variants_no_update","variants_no_delete"}<=triggers,
                    "local_rv_immutable_schema_required")

    @contextmanager
    def read(self):
        db = sqlite3.connect(self.database, timeout=5, isolation_level=None)
        db.row_factory = sqlite3.Row
        try: yield db
        finally: db.close()

    @contextmanager
    def transaction(self):
        with self.admission(), self.read() as db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise

    def output(self, principal, run_id, label):
        require(label in FILTERS, "fixed_rv_label_required")
        identifier(run_id)
        with self.read() as db:
            row = db.execute("SELECT v.sha256,v.size FROM variants v JOIN runs r ON r.id=v.run_id WHERE r.id=? AND r.tenant=? AND r.subject=? AND r.state='rendered' AND v.label=?",
                             (run_id, principal.tenant, principal.subject, label)).fetchone()
        require(row is not None, "owned_rendered_variant_required")
        p = self.root / run_id / (label + ".mp4")
        require(p.is_file() and not p.is_symlink() and p.stat().st_size == row["size"] and
                bytes_hash(p.read_bytes()) == row["sha256"], "local_rv_bytes_changed")
        return "video/mp4", (p.read_bytes(),)


class FixedFFmpeg:
    """Private worker, fixed operator binary only; no arbitrary process tool."""
    def __init__(self, binary, *, binary_sha256=None, enabled=False):
        self.binary, self.expected, self.enabled = Path(binary), binary_sha256, enabled

    def initiate(self, argv, *, cwd, output):
        """Caller holds shared native admission only across validated Popen."""
        require(self.enabled is True and self.binary.is_absolute() and self.binary.is_file() and
                not self.binary.is_symlink(), "fixed_ffmpeg_not_enabled")
        sha(self.expected)
        require(bytes_hash(self.binary.read_bytes())==self.expected,"reviewed_ffmpeg_binary_required")
        require(argv[0] == "ffmpeg" and argv[-1] == str(output), "fixed_rv_command_required")
        environment={"PATH":str(self.binary.parent)}
        environment.update({k:v for k,v in os.environ.items() if k.upper() in {"SYSTEMROOT","WINDIR","TEMP","TMP"}})
        process=subprocess.Popen([str(self.binary), *argv[1:]],cwd=cwd,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL,env=environment,shell=False)
        class Pending:
            def wait(self):
                try:require(process.wait(timeout=180)==0,"local_rv_render_failed")
                except subprocess.TimeoutExpired:
                    process.kill();process.wait(timeout=10)
                    require(False,"local_rv_render_deadline_exceeded")
        return Pending()

    def run(self,argv,*,cwd,output):
        self.initiate(argv,cwd=cwd,output=output).wait()


class LocalRVWorker:
    def __init__(self, engine, sources, rv_plans, store, transport, *, enabled=False, fixture_transport=False):
        self.engine, self.sources, self.plans, self.store, self.transport = engine, sources, rv_plans, store, transport
        self.enabled, self.fixture_transport = enabled, fixture_transport

    def _current(self, p, reference, *, writing=True):
        require(self.enabled is True, "local_rv_worker_disabled")
        require(not self.sources.fixture_only or self.fixture_transport is True, "fixture_source_not_runtime_authority")
        self.engine.require(p, "generation.run" if writing else "generation.read")
        self.sources.check()
        plan = self.plans.current(p, reference)
        require(isinstance(plan, AcceptedRVPlan) and plan.reference == reference and
                (plan.tenant, plan.subject) == (p.tenant, p.subject) and
                plan.profile == "c5-spoken-captions-hook-crop.v1", "current_human_rv_plan_required")
        identifier(plan.ec_id); sha(plan.master_sha256)
        require(len(plan.reel_variant_ids) == 3 and len(set(plan.reel_variant_ids)) == 3, "three_distinct_native_rv_ids_required")
        for rv in plan.reel_variant_ids: identifier(rv)
        with self.engine._read() as db:
            row = self.engine._job(db, p, plan.master_job_id)
            request = json.loads(row["request"])
            asset = db.execute("SELECT sha256 FROM job_assets WHERE job_id=? AND ordinal=0", (plan.master_job_id,)).fetchone()
            require(row["state"] == "qa_pass" and asset and asset[0] == plan.master_sha256 and
                    request["stage"] == "video_master" and request["ec_id"] == plan.ec_id and
                    request.get("reel_variant_ids") == list(plan.reel_variant_ids), "accepted_exact_master_required")
        require(type(plan.duration_ms) is int and 0 < plan.duration_ms <= 120000 and 1 <= len(plan.cues) <= 200,
                "bounded_caption_cues_required")
        prior = 0
        for cue in plan.cues:
            require(isinstance(cue, dict) and set(cue) == {"start", "end", "text"}, "closed_caption_cue_required")
            start, end, text = cue["start"], cue["end"], cue["text"]
            require(all(type(x) in (float, int) and math.isfinite(x) for x in (start, end)) and
                    0 <= prior <= start < end <= plan.duration_ms/1000, "caption_cue_timing_invalid")
            require(isinstance(text, str) and 0 < len(text) <= 240 and
                    not any(c in text for c in "{}\\\r\n") and all(ord(c) >= 32 for c in text), "literal_caption_text_required")
            require(self.sources.get("core/compliance.py", "lint_caption")(text)["ok"], "native_caption_lint_failed")
            prior = end
        return plan

    def render(self, p, reference):
        plan = self._current(p, reference)
        raw = canonical(asdict(plan))
        run_id = "rv_" + digest({"tenant": p.tenant, "subject": p.subject, "plan": json.loads(raw)})
        with self.store.transaction() as db:
            require(canonical(asdict(self._current(p, reference))) == raw, "rv_plan_changed")
            prior = db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
            if prior:
                if prior["state"] == "rendered": return self.status(p, run_id)
                return {"run_id": run_id, "state": prior["state"], "paid_calls": 0, "published": False}
            db.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?)", (run_id, p.tenant, p.subject, reference, raw, "rendering", time.time()))
        work = self.store.root / run_id
        require(not work.exists(), "unexpected_rv_work_directory")
        work.mkdir(mode=0o700)
        master = self.engine.assets.verify(p.tenant, p.subject, plan.master_sha256)
        build_ass = self.sources.get("core/finish.py", "build_ass")
        build_ass(list(plan.cues), str(work / "captions.ass"), w=720, h=1280, font_size=39)
        build_ass([plan.cues[0]], str(work / "opening.ass"), w=720, h=1280, font_size=48, anchor_frac=0.88)
        outputs = []
        for label in FILTERS:
            target = work / (label + ".mp4")
            argv = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-n", "-protocol_whitelist", "file,pipe",
                    "-f", "mov", "-enable_drefs", "0", "-i", str(master), "-map", "0:v:0", "-map", "0:a?", "-vf", FILTERS[label],
                    "-c:v", "libx264", "-preset", "medium", "-threads", "2", "-crf", "18", "-pix_fmt", "yuv420p",
                    "-c:a", "copy", "-movflags", "+faststart", str(target)]
            with self.store.admission():
                require(canonical(asdict(self._current(p, reference))) == raw, "rv_plan_changed")
                if isinstance(self.transport,FixedFFmpeg):
                    pending=self.transport.initiate(argv,cwd=work,output=target)
                else:
                    require(self.fixture_transport is True,"reviewed_fixed_local_rv_transport_required")
                    self.transport.run(argv,cwd=work,output=target);pending=None
            if pending is not None:pending.wait()
            require(target.is_file() and not target.is_symlink() and 0 < target.stat().st_size <= 512*1024*1024,
                    "bounded_original_rendered_output_required")
            with target.open("rb+") as stream: os.fsync(stream.fileno())
            outputs.append((run_id, label, bytes_hash(target.read_bytes()), target.stat().st_size))
        if os.name != "nt":
            fd = os.open(work, os.O_RDONLY | os.O_DIRECTORY)
            try: os.fsync(fd)
            finally: os.close(fd)
        with self.store.transaction() as db:
            require(canonical(asdict(self._current(p, reference))) == raw, "rv_plan_changed")
            # Register immutable generated bytes in the same app asset catalog
            # for its existing bounded technical probe. No provider/job/QA state
            # is invented for these separate local variants.
            for _, label, expected, _size in outputs:
                content=(work / (label+".mp4")).read_bytes()
                saved=self.engine.import_asset_internal(p,[content],"video/mp4")
                require(saved["sha256"]==expected,"local_rv_catalog_bytes_changed")
            db.executemany("INSERT INTO variants VALUES(?,?,?,?)", outputs)
            db.execute("UPDATE runs SET state='rendered' WHERE id=? AND state='rendering'", (run_id,))
        return self.status(p, run_id)

    def status(self, p, run_id):
        self.engine.require(p, "generation.read")
        identifier(run_id)
        with self.store.read() as db:
            row = db.execute("SELECT * FROM runs WHERE id=? AND tenant=? AND subject=?", (run_id, p.tenant, p.subject)).fetchone()
            require(row is not None, "local_rv_not_found")
            plan = json.loads(row["plan"])
            variants = [dict(v) for v in db.execute("SELECT label,sha256,size FROM variants WHERE run_id=? ORDER BY label", (run_id,))]
        with self.engine._read() as db:
            master=self.engine._job(db,p,plan["master_job_id"])
            batch=self.engine._batch(db,p,master["batch_id"])
        current=self._current(p, row["receipt"], writing=False)
        require(canonical(asdict(current))==row["plan"] and run_id=="rv_"+digest({"tenant":p.tenant,"subject":p.subject,"plan":plan}),
                "local_rv_saved_plan_changed")
        return {"schema": "owned-local-rv-status.v1", "run_id": run_id, "state": row["state"],
                "master_sha256": plan["master_sha256"], "variants": [{**v, "native_asset_id":"rvoutput_"+run_id+"_"+v["label"], "rv_id": plan["reel_variant_ids"][i], "axis": AXES[v["label"]],
                    "qa_status": "UNSCORED"} for i, v in enumerate(variants)], "paid_calls": 0, "published": False,
                "recorded_batch_state":batch["state"],"release_status": "separate_current_final_browser_report_required"}

    def output(self, p, run_id, label):
        # A server route must bind the current authenticated request here;
        # raw storage access is not a public or model-callable capability.
        self.status(p, run_id)
        return self.store.output(p, run_id, label)
