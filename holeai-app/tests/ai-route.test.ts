// AI hosts (owner OK 2026-10-13, "Test + switch hosts"): a saved route still on the old hosts (Venice, DeepInfra, AtlasCloud, which
// rate-limited) moves once to the fast route, logged; a route the owner set to other hosts is never touched.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {AI_ROUTE} from '../server/pipeline.ts';

test('the old AI route moves once to the fast hosts; a custom route stays',async()=>{
  const store=new Store(':memory:');store.put('meta','model_stack_2026_11_29',{at:0,note:'this test is about the 2026-10-13 route move only (model move: model-stack.test.ts)'});
  store.put('secret','provider',{key:'fixture-key-not-real',enabled:true,model:'deepseek/deepseek-v3.2',providerOnly:['venice','deepinfra','atlas-cloud'],inputPrice:0.26,outputPrice:0.38,
    brain:{enabled:true,model:'deepseek/deepseek-v3.2',providerOnly:['venice','deepinfra','atlas-cloud'],inputPrice:0.26,outputPrice:0.38}});
  let {app}=await createApplication(store);await app.close();
  const moved=store.get<any>('secret','provider');
  assert.deepEqual(moved.providerOnly,AI_ROUTE);assert.deepEqual(moved.brain.providerOnly,AI_ROUTE);assert.equal(moved.key,'fixture-key-not-real','the key is kept');
  assert.equal(moved.inputPrice,0.5,'estimates use the new host price');assert.ok(store.all<any>('audit').some(a=>a.action==='ai_route_changed'));
  // The owner changes it later: a restart never moves it again.
  store.put('secret','provider',{...moved,providerOnly:['venice']});
  ({app}=await createApplication(store));await app.close();
  assert.deepEqual(store.get<any>('secret','provider').providerOnly,['venice']);
  store.close();
});

test('a route the owner set to other hosts is left alone',async()=>{
  const store=new Store(':memory:');store.put('meta','model_stack_2026_11_29',{at:0,note:'this test is about the 2026-10-13 route move only (model move: model-stack.test.ts)'});
  store.put('secret','provider',{key:'fixture-key-not-real',enabled:true,model:'deepseek/deepseek-v3.2',providerOnly:['siliconflow'],inputPrice:0.26,outputPrice:0.8});
  const {app}=await createApplication(store);await app.close();
  assert.deepEqual(store.get<any>('secret','provider').providerOnly,['siliconflow']);
  store.close();
});
