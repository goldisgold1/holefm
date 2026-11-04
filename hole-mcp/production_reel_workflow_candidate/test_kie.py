import json
from pathlib import Path
import tempfile
import unittest

from .contracts import WorkflowError
from .fixtures import P,engine_fixture,approve,complete
from .kie_transport import NativeKieTransport
from .source import HERE


class KieTests(unittest.TestCase):
    def setUp(self):
        parent=HERE/'test_tmp';parent.mkdir(exist_ok=True)
        self.tmp=tempfile.TemporaryDirectory(dir=parent);self.root=Path(self.tmp.name)
        self.app,self.auth,self.facts,self.quotes,self.transport,self.provider,self.connector=engine_fixture(self.root)
        cls=self.provider.compiler.sources.get('clients/kie_client.py','KieClient')
        self.client=cls();self.client.base='https://api.kie.ai/api/v1';self.client.model='wan/3-0-video';self.client.nsfw_checker_default=False
        self.calls=[];self.lost=False;outer=self
        def request(method,path,**kwargs):
            outer.calls.append((method,path,kwargs))
            if method=='POST':
                with outer.app._read() as db:
                    intents=db.execute("SELECT intent_id,state,prepared FROM jobs WHERE state='submitting'").fetchall()
                outer.assertEqual(len(intents),1);outer.assertTrue(intents[0]['intent_id']);outer.assertTrue(intents[0]['prepared'])
                if outer.lost:raise TimeoutError('Synthetic accepted provider POST/lost reply')
                return {'code':200,'data':{'taskId':'native-kie-task-fixture'}}
            return {'code':200,'data':{'taskId':kwargs['params']['taskId'],'state':'success',
                'resultJson':json.dumps({'resultUrls':['https://cdn.example.test/original.mp4']}),'privateSecret':'never return'}}
        self.client._request=request
        self.bridge=NativeKieTransport(self.client,self.provider.compiler.sources,enabled=True,fixture_transport=True)
        self.provider.transport=self.bridge
    def tearDown(self):self.tmp.cleanup()
    def test_actual_native_create_and_record_info_methods_under_durable_core_intent(self):
        plan=approve(self.app,self.auth);jid=complete(self.app,plan)
        self.assertEqual([x[:2] for x in self.calls],[('POST','/jobs/createTask'),('GET','/jobs/recordInfo')])
        post=self.calls[0][2]['json'];self.assertEqual(set(post),{'model','input'})
        self.assertEqual(post['model'],'wan/3-0-video');self.assertFalse(post['input']['nsfw_checker'])
        self.assertEqual(self.app.status(P,plan['batch_id'])['jobs'][0]['state'],'qa_pending')
        self.assertNotIn('privateSecret',self.bridge.get_task('native-kie-task-fixture'))
    def test_native_lost_reply_never_retries_paid_post(self):
        self.lost=True;plan=approve(self.app,self.auth)
        self.assertEqual(self.app.dispatch_one(P,plan['batch_id'])['state'],'ambiguous')
        self.app.recover_stale_intents(0);self.app.dispatch_one(P,plan['batch_id'])
        self.assertEqual(sum(method=='POST' for method,_,_ in self.calls),1)
        with self.app._read() as db:self.assertEqual(db.execute('SELECT held FROM reservations').fetchone()[0],100)
    def test_other_base_implicit_policy_or_fake_native_class_cannot_dispatch(self):
        self.client.base='https://other.invalid/api/v1'
        with self.assertRaisesRegex(WorkflowError,'destination_policy'):self.bridge.get_task('id')
        self.client.base='https://api.kie.ai/api/v1';self.client.nsfw_checker_default=True
        with self.assertRaisesRegex(WorkflowError,'destination_policy'):self.bridge.get_task('id')
        self.client.nsfw_checker_default=False;self.bridge.fixture=False
        with self.assertRaisesRegex(WorkflowError,'fixture_native_kie_transport_required'):self.bridge.get_task('id')
        self.assertFalse(self.calls)


if __name__=='__main__':unittest.main()
