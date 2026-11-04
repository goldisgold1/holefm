"""Concrete facts/projection/compiler tests; receipt transports are synthetic."""
from contextlib import nullcontext
import copy
import hashlib
import io
from pathlib import Path
import tempfile
import time
import unittest

from generation_candidate.batch_mcp.assets import AssetStore,BoundAssetReader
from generation_candidate.batch_mcp.validation import digest
from production_workflow_gateway_candidate.inspection import MediaProbe
from .compiler import NativeVideoCompiler
from .contracts import WorkflowError
from .facts import BrowserVideoFacts
from .fixtures import P
from .projection import BrowserVideoEvidence
from .test_projection import fixture
from .source import HERE


class FactsTests(unittest.TestCase):
    def setUp(self):
        parent=HERE/'test_tmp';parent.mkdir(exist_ok=True)
        self.tmp=tempfile.TemporaryDirectory(dir=parent);self.root=Path(self.tmp.name)
        self.projection,self.record,*_=fixture()
        from PIL import Image
        raw=io.BytesIO();Image.new('RGB',(9,16),(7,11,13)).save(raw,format='PNG');self.content=raw.getvalue()
        self.assets=AssetStore(self.root/'assets')
        imported=self.assets.put(P.tenant,P.subject,[self.content],'image/png')
        asset=self.record['queue_items'][0]['assets'][0];asset.update(sha256=imported['sha256'],bytes=len(self.content))
        outer=self
        class Engine:
            assets=outer.assets
            @staticmethod
            def require(p,scope):
                if scope not in p.scopes:raise WorkflowError('scope_missing')
        self.engine=Engine();self.probe=MediaProbe(self.engine,enabled=True)
        self.changed_upload=False;self.changed_original=False;self.changed_creative=False
        class Reviews:
            def require_current(s,p,purpose,target):
                details=outer.projection.project_native_plan(p,'plan-fixture')
                if outer.changed_creative:details={**details,'jobs':[]}
                proposal={'target':target,'details':details}
                return {'reference':'fixture-genuine-service-shape-only','proposal_digest':digest(proposal),'expires_at':time.time()+60,'proposal':proposal}
        self.evidence=BrowserVideoEvidence(Reviews(),self.projection)
        class Originals:
            def open_original(s,p,native_id):
                if native_id!=asset['native_asset_id']:raise WorkflowError('wrong_native_asset')
                ref={**{k:asset[k] for k in ['native_asset_id','sha256','bytes','mime']},'kind':'image','metadata_revision':digest('fixture-current-metadata')}
                class Handle:
                    receipt={'schema':'native-vault-original.v1',**ref,'tenant':p.tenant,'subject':p.subject,'original_bytes_verified':True,'ownership_verified':True}
                    def close(s):pass
                    def chunks(s):yield b'wrong' if outer.changed_original else outer.content
                return Handle()
        self.originals=Originals()
        class Uploads:
            def receipt(s,p,native_id,sha):
                h=outer.originals.open_original(p,native_id)
                ref={k:h.receipt[k] for k in ['native_asset_id','sha256','bytes','mime','kind','metadata_revision']}
                return {'schema':'verified-workflow-upload.v1',**ref,'provider':'wavespeed','reference':'upintent_'+digest(ref),
                    'authorization_reference':'fixture-upload-consent','expires_at':time.time()+(-1 if outer.changed_upload else 30),
                    'url':'https://upload.example.test/owned-original','original_bytes_verified':True,'ownership_verified':True}
        self.uploads=Uploads()
        self.factory=BrowserVideoFacts(self.engine,self.projection.owned,self.projection,self.evidence,self.originals,self.probe,self.uploads,enabled=True,clock=time.time)
    def tearDown(self):self.tmp.cleanup()
    def read(self):
        job=self.projection.project_native_plan(P,'plan-fixture')['jobs'][0]
        return job,self.factory.read(P,'plan-fixture',job['key'],job['inputs'])
    def test_actual_owned_projection_browser_source_original_bytes_pil_probe_and_native_payload(self):
        job,facts=self.read()
        compiled=NativeVideoCompiler(self.projection.sources,upload_hosts=('upload.example.test',),clock=time.time)(job,facts,BoundAssetReader(self.assets,P.tenant,P.subject))
        self.assertEqual(compiled.payload['first_frame_url'],'https://upload.example.test/owned-original')
        self.assertEqual((facts.inputs[0].width,facts.inputs[0].height,facts.inputs[0].duration_ms),(9,16,0))
        self.assertEqual(facts.native_plan_digest,self.record['native_plan']['digest'])
        self.assertFalse(compiled.public()['dispatch_authorized']);self.assertEqual(compiled.public()['paid_calls'],0)
    def test_current_original_hash_upload_expiry_and_browser_source_all_required(self):
        for key in ['changed_original','changed_upload','changed_creative']:
            with self.subTest(key=key):
                setattr(self,key,True)
                with self.assertRaises(WorkflowError):self.read()
                setattr(self,key,False)
    def test_no_probe_metadata_shortcut_or_missing_upload_factory(self):
        self.factory.uploads=None
        with self.assertRaisesRegex(WorkflowError,'current_original_upload_reader_missing'):self.read()
        self.factory.uploads=self.uploads
        class Metadata:
            def inspect(s,p,ref):return {'width':9,'height':16,'duration_ms':0}
        self.factory.probe=Metadata()
        with self.assertRaisesRegex(WorkflowError,'hash_bound_native_input_probe_required'):self.read()
    def test_resolved_input_reorder_or_substitution_and_disabled_factory_reject(self):
        job,_=self.read();other=[{**job['inputs'][0],'role':'identity'}]
        with self.assertRaisesRegex(WorkflowError,'native_video_resolved_inputs_changed_or_unsupported'):
            self.factory.read(P,'plan-fixture',job['key'],other)
        self.factory.enabled=False
        with self.assertRaisesRegex(WorkflowError,'browser_video_facts_disabled'):self.read()


if __name__=='__main__':unittest.main()
