import copy
from dataclasses import replace
import hashlib
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator
from .contracts import WorkflowError
from .fixtures import P
from .local_rv import FixedFFmpeg
from .source import HERE
from .tools import RVRegistration,TOOLS,BASE,contract


class ToolTests(unittest.TestCase):
    def registration(self,enabled=False):
        owner=type('Drafts',(),{'owner':lambda s,p:None})()
        class Engine:
            def require(s,p,scope):
                if scope not in p.scopes:raise WorkflowError('scope_missing')
        worker=type('Worker',(),{'engine':Engine()})()
        return RVRegistration(owner,None,None,worker,None,enabled=enabled)
    def test_exact_five_closed_schemas_scopes_and_local_effect_annotations(self):
        self.assertEqual(len(TOOLS),5);registration=self.registration(True)
        p=replace(P,scopes=frozenset(BASE+['generation.run']))
        definitions=registration.definitions(p);self.assertEqual(len(definitions),5)
        for item in definitions:
            Draft202012Validator.check_schema(item['inputSchema'])
            self.assertFalse(item['inputSchema']['additionalProperties'])
            self.assertEqual(item['_meta']['securitySchemes'],item['securitySchemes'])
            self.assertNotIn('_scopes',item);self.assertFalse(item['annotations']['openWorldHint'])
            self.assertEqual(item['annotations']['destructiveHint'],item['name']=='local_rv_render')
            self.assertEqual(item['annotations']['readOnlyHint'],item['name']=='local_rv_status')
        no_run=replace(p,scopes=p.scopes-{'generation.run'})
        self.assertNotIn('local_rv_render',[x['name'] for x in registration.definitions(no_run)])
        self.assertNotIn('approve',[x['name'] for x in definitions]);self.assertFalse(contract()['enabled'])
    def test_disabled_closed_parameters_boolean_revisions_and_safe_errors(self):
        self.assertEqual(self.registration().definitions(P),[])
        denied=self.registration().call_mcp(P,'local_rv_render',{'rv_draft_id':'x'})
        self.assertEqual(denied['structuredContent']['error']['code'],'local_rv_tools_disabled')
        r=self.registration(True);p=replace(P,scopes=frozenset(BASE+['generation.run']))
        for value in [{'run_id':'x','path':'/etc/private'},{'run_id':'x','tenant':'other'},{'run_id':'x','approved':True}]:
            with self.assertRaisesRegex(WorkflowError,'invalid_local_rv_parameters'):r.call(p,'local_rv_status',value)
        args={'batch_id':'b','master_job_id':'j','expected_job_revision':True,'expected_draft_revision':0,
              'cues':[{'start':0,'end':1,'text':'Exact spoken line'}],'request_id':'r'}
        with self.assertRaisesRegex(WorkflowError,'invalid_local_rv_parameters'):r.call(p,'local_rv_draft_create',args)
        safe=r.call_mcp(p,'unknown',{'secret':'do not echo'})
        self.assertNotIn('secret',str(safe));self.assertIn('server_time',safe['structuredContent'])
    def test_fixed_ffmpeg_pins_binary_and_only_initiates_once_no_real_process(self):
        parent=HERE/'test_tmp';parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=parent) as temporary:
            binary=Path(temporary)/'ffmpeg-fixture';binary.write_bytes(b'not executable')
            worker=FixedFFmpeg(binary,binary_sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),enabled=True)
            output=Path(temporary)/'A.mp4';argv=['ffmpeg','-protocol_whitelist','file,pipe','-n',str(output)]
            with patch('production_reel_workflow_candidate.local_rv.subprocess.Popen') as call:
                call.return_value.wait.return_value=0
                pending=worker.initiate(argv,cwd=temporary,output=output);pending.wait()
                self.assertEqual(call.call_count,1);self.assertIs(call.call_args.kwargs['shell'],False)
                self.assertNotIn('HTTP_PROXY',call.call_args.kwargs['env']);self.assertEqual(call.return_value.wait.call_args.kwargs['timeout'],180)
                binary.write_bytes(b'changed')
                with self.assertRaisesRegex(WorkflowError,'reviewed_ffmpeg_binary_required'):worker.initiate(argv,cwd=temporary,output=output)
                self.assertEqual(call.call_count,1)


if __name__=='__main__':unittest.main()
