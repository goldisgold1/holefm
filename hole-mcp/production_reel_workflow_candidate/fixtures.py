"""Synthetic-only native identities/approvals/media/transports. Not runtime proof."""
from contextlib import contextmanager
from dataclasses import replace
import copy
import hashlib
import json
import socket
import time

from generation_candidate.batch_mcp.assets import AssetStore, BoundAssetReader
from generation_candidate.batch_mcp.contracts import Principal
from generation_candidate.batch_mcp.engine import BatchEngine, BatchError
from generation_candidate.batch_mcp.validation import canonical, digest, approval_digest
from production_media_candidate.media_pipeline.download import MediaDownloader
from production_media_candidate.media_pipeline.policy import Endpoint, Limits
from .contracts import VideoInput, VideoFacts, PriceReceipt
from .compiler import NativeVideoCompiler
from .source import NativeSources
from .provider import NativeVideoProvider, VideoLedger

SCOPES = frozenset({"generation.read", "generation.plan", "generation.run", "generation.approve", "generation.qa"})
P = Principal("main", "main.v", SCOPES, actor="fixture-human", client_id="fixture-client")
FRAME = b"\x89PNG\r\n\x1a\nEXIF original fixture frame ICC retained\x00"
VIDEO = b"fixture mp4 bytes original creation_time/udta retained without sanitizer\x00"


def pools(cap=1, ceiling=10000):
    return {"kie_video": {"provider": "kie", "unit": "usd_micros", "cap": cap, "ceiling": ceiling},
            "kling_video": {"provider": "kling", "unit": "credits_milli", "cap": cap, "ceiling": ceiling}}


def job(key="video", ec="EC-fixture", *, engine="wan3", frame=None, storyboard=False):
    route = "kling_motion_control" if engine == "kling3_mc" else "seedance_storyboard" if engine == "seedance2" else "wan_storyboard" if storyboard else "wan_one_take"
    settings = {"duration_seconds": 8, "resolution": "720p", "aspect_ratio": "9:16", "audio_mode": "generate", "output_count": 1, "reference_video_charge_approved": False}
    if engine == "kling3_mc":
        settings = {"duration_seconds": 8, "resolution": "1080p", "keep_original_sound": True,
                    "motion_direction": "motion_direction", "element_id": "1234", "bind_name": "scarlett_1", "output_count": 1}
    return {"key": key, "ec_id": ec, "stage": "video_master", "route": route,
            "provider": "kling" if engine == "kling3_mc" else "kie", "pool": "kling_video" if engine == "kling3_mc" else "kie_video",
            "model": {"wan3": "wan/3-0-video", "seedance2": "bytedance/seedance-2", "kling3_mc": "kling-video-v3_0"}[engine],
            "candidate": 1, "prompt": "<<<1234>>>" if engine == "kling3_mc" else "Exact approved source-linked fixture prompt.",
            "negative_prompt": "", "settings": settings, "inputs": [] if frame is None else [frame], "dependencies": [],
            "max_cost": 100, "unit": "credits_milli" if engine == "kling3_mc" else "usd_micros",
            "required_qa_locks": ["identity_consistency", "body_consistency", "anatomy_integrity", "outfit_lock", "setting_lock", "story_sequence", "camera_lock", "delivery_spec", "audio_lock"] +
                                 (["source_motion_and_timing", "source_performance"] if engine == "kling3_mc" else ["storyboard_panel_order", "storyboard_continuity"] if storyboard or engine == "seedance2" else []),
            "reel_variant_ids": [ec + "-RV-A", ec + "-RV-B", ec + "-RV-C"]}


def snapshot(jobs, plan_id="plan-fixture"):
    brief = "Synthetic accepted asset production; no real stage/test decision."
    return {"schema": "reels-native-batch-export.v1", "native_plan_id": plan_id, "native_digest": digest(jobs), "brief": brief,
            "origin": {"system": "marketing", "task_id": "task-fixture", "task_revision": digest("task-revision"), "brief_digest": digest(brief),
                       "canonical_task_key": "marketing:main:task-fixture", "source_lineage_digest": digest("fixture-lineage")},
            "workflow": {"stage": "account_qualification", "creative_mode": "direct_copy", "pack_kind": "approved_assets", "account_id": "account-fixture", "test_id": "test-fixture",
                         "experiment_decision_owner": "human", "allowed_native_action": "generate_approved_assets"},
            "gates": {k: digest(k) for k in ("ec_digest", "episode_digest", "route_digest", "assets_digest", "ofm_digest", "qa_profile_digest")}, "jobs": jobs}


class Authority:
    def __init__(self, snap): self.saved, self.approved, self.active, self.reports, self.qa = copy.deepcopy(snap), set(), True, {}, None
    def snapshot(self, p, native_plan_id):
        if (p.tenant, p.subject) != (P.tenant, P.subject) or not self.active: raise BatchError("native_rights_revoked")
        if native_plan_id != self.saved["native_plan_id"]: raise BatchError("not_found")
        return copy.deepcopy(self.saved)
    @contextmanager
    def guard(self, p, saved):
        if self.snapshot(p, saved["native_plan_id"]) != saved: raise BatchError("native_stale")
        yield
    def approval(self, p, exact, saved):
        if exact not in self.approved: raise BatchError("exact_approval_required")
        return {"reference": "synthetic-browser-paid-receipt", "digest": exact, "expires_at": time.time()+600}
    def still_authorized(self, p, approval): return self.active and approval["digest"] in self.approved
    def qa_report(self, p, reference): return self.qa.qa_report(p, reference) if self.qa else self.reports[reference]


class Facts:
    def __init__(self, engine, snap): self.engine, self.snap, self.inputs, self.production_method = engine, snap, {}, {}
    def read(self, p, plan_id, key, resolved_inputs):
        req = next(j for j in self.snap["jobs"] if j["key"] == key)
        req = {**req, "inputs": resolved_inputs}
        engine = "kling3_mc" if req["provider"] == "kling" else "seedance2" if req["model"].startswith("bytedance/") else "wan3"
        method = "driving_video" if engine == "kling3_mc" else "first_frame" if req["route"] == "wan_one_take" else "multimodal_reference"
        native = self.production_method.get(key, "kling_motion_control" if engine == "kling3_mc" else "wan_first_frame" if req["route"] == "wan_one_take" else req["route"])
        facts = []
        for i, ref in enumerate(resolved_inputs):
            prior = self.inputs.get((key, i))
            if prior is None:
                path = self.engine.assets.verify(p.tenant, p.subject, ref["sha256"])
                prior = VideoInput(p.tenant, p.subject, ref["role"], ref["asset_id"], ref["sha256"],
                    "video/mp4" if ref["role"] == "driving_video" else "image/png", path.stat().st_size, "input-"+str(i), "fixture-human-media-qa",
                    str(path), "https://upload.example.test/"+ref["sha256"], "fixture-upload-"+str(i), ref["sha256"], time.time()+600,
                    duration_ms=8000 if ref["role"] == "driving_video" else 0, width=720, height=1280)
                self.inputs[(key, i)] = prior
            facts.append(prior)
        return VideoFacts(p.tenant, p.subject, plan_id, self.snap["native_digest"], key, req["ec_id"], engine, method, native,
                          digest(req), "fixture-owned-video-evidence", digest(self.snap["gates"]), tuple(facts), "1234" if engine=="kling3_mc" else "",
                          "scarlett_1" if engine=="kling3_mc" else "", "fixture-live-element" if engine=="kling3_mc" else "")


class Quotes:
    def __init__(self): self.expired, self.over, self.calls = False, False, 0
    def current(self, p, compiled, prior=None):
        self.calls += 1
        return PriceReceipt(p.tenant, p.subject, compiled.provider, compiled.model, compiled.payload_sha256, 101 if self.over else 100,
                            "credits_milli" if compiled.provider == "kling" else "usd_micros", time.time()+(-1 if self.expired else 60), "fixture-current-complete-price",
                            pricing_source_reference="fixture-native-price-reference")


class Transport:
    def __init__(self): self.calls, self.reads, self.mode = [], [], "normal"
    def create_task(self, payload, *, model):
        self.calls.append((model, copy.deepcopy(payload)))
        if self.mode == "lost_reply": raise TimeoutError("fixture accepted POST/lost reply")
        return {"task_id": "video-task-"+str(len(self.calls))}
    def submit(self, packet):
        self.calls.append(packet)
        if self.mode == "lost_reply": raise TimeoutError("fixture accepted command/lost reply")
        return {"generationId": "video-task-"+str(len(self.calls))}
    def preflight(self,packet):
        return {'schema':'native-kling-preflight.v1','model':'kling-video-v3_0','element_id':'1234','element_name':'scarlett_1',
                'available_credits':20,'checked_at':time.time(),'expires_at':time.time()+59}
    def get_task(self, task_id):
        self.reads.append(task_id)
        if self.mode == "wrong_task": return {"taskId": "other", "state": "success"}
        return {"taskId": task_id, "state": "success", "resultJson": json.dumps({"resultUrls": ["https://cdn.example.test/original.mp4"]}),
                "generationId": task_id, "status": "success", "works": [{"url": "https://cdn.example.test/original.mp4"}]}


class Response:
    status = 200
    def __init__(self, data=VIDEO): self.data, self.pos, self.closed = data, 0, False; self.headers = (("Content-Type", "video/mp4"), ("Content-Length", str(len(data))))
    def read(self, n): r = self.data[self.pos:self.pos+n]; self.pos+=len(r); return r
    def close(self): self.closed=True


class Resolver:
    def __init__(self): self.calls = 0
    def resolve(self, host, deadline): self.calls += 1; return (Endpoint(socket.AF_INET, "8.8.8.8"),)


class Connector:
    def __init__(self): self.calls, self.fail_once = 0, False
    def open(self, *_args):
        self.calls += 1
        if self.fail_once: self.fail_once=False; raise TimeoutError("fixture GET timeout")
        return Response()


def engine_fixture(root, *, engine="wan3", storyboard=False, cap=1, ceiling=10000):
    store = AssetStore(root / "assets")
    f = store.put(P.tenant, P.subject, [FRAME], "image/png")
    frame = {"role": "storyboard" if storyboard or engine=="seedance2" else "first_frame", "asset_id": f["asset_id"], "sha256": f["sha256"]}
    j = job(engine=engine, frame=frame, storyboard=storyboard)
    if engine=="kling3_mc":
        v=store.put(P.tenant,P.subject,[VIDEO],"video/mp4")
        j["inputs"].append({"role":"driving_video","asset_id":v["asset_id"],"sha256":v["sha256"]})
    snap = snapshot([j]); auth = Authority(snap)
    app = BatchEngine(root / "batch.sqlite", store, auth, pools(cap,ceiling))
    # Register original assets in actual app catalog, no fake hash insertion.
    app.import_asset_internal(P,[FRAME],"image/png")
    if engine=="kling3_mc": app.import_asset_internal(P,[VIDEO],"video/mp4")
    app.configure_wallet_offline(P.tenant,P.subject,j["unit"],ceiling)
    facts, quotes, transport = Facts(app,snap), Quotes(), Transport()
    sources = NativeSources(fixture_only=True)
    compiler = NativeVideoCompiler(sources,upload_hosts=("upload.example.test",),clock=time.time)
    ledger = VideoLedger(app,P,snap["native_plan_id"])
    resolver, connector = Resolver(), Connector()
    downloader = MediaDownloader(ledger,operator_hosts=("cdn.example.test",),enabled=True,resolver=resolver,connector=connector,limits=Limits(chunk_bytes=11))
    provider = NativeVideoProvider(ledger,compiler,facts,quotes,transport,downloader,provider=j["provider"],enabled=True,fixture_transport=True)
    app.providers[j["provider"]]=provider
    return app, auth, facts, quotes, transport, provider, connector


def approve(app, auth, *, create_key="create-fixture"):
    plan=app.plan(P,auth.saved["native_plan_id"],"Fixture video",create_key)
    exact=approval_digest(plan["plan_digest"],[j["key"] for j in auth.saved["jobs"]])
    auth.approved.add(exact)
    app.submit(P,plan["batch_id"],plan["plan_digest"],[j["key"] for j in auth.saved["jobs"]],plan["revision"],"submit-fixture")
    return plan


def complete(app, plan):
    submitted=app.dispatch_one(P,plan["batch_id"])
    app.observe_one(P,submitted["job_id"])
    app.collect_one(P,submitted["job_id"])
    return submitted["job_id"]
