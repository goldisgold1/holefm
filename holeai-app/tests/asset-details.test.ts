// Vault → item details (owner 2026-10-12): click an item, Auto describe it or fix what the AI knows about it. Her captions, nudges
// and payoffs are written from the description, details and hooks, so the team's edits must stick and stale details must go.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication,keepDetails} from '../server/app.ts';
import {DEFAULT_WRITER} from '../server/pipeline.ts';
import {createStackedMock} from '../tools/stacked-mock.ts';
import type {Media} from '../shared/types.ts';

const AI={description:'red lace set, mirror selfies at night',heat:2,facts:{outfit:'red lace lingerie',setting:'bedroom mirror',action:'posing',mood:'sultry'},hooks:['the lace doesnt stay on long','wait till u see the last one']};

test('saving an item keeps the details the team edited, keeps untouched ones with the description, drops them with a rewritten one',()=>{
  const prev:Media={id:'a',description:'red lace set',facts:{outfit:'red lace',setting:'bedroom'},hooks:['wait till u see it']};
  assert.deepEqual(keepDetails({id:'a',description:'red lace set',heat:3},prev).facts,prev.facts,'a save without details leaves them');
  assert.deepEqual(keepDetails({...prev,heat:3},prev).hooks,prev.hooks,'only the heat changed');
  const rewritten=keepDetails({...prev,description:'black satin robe'},prev);
  assert.equal(rewritten.facts,undefined);assert.equal(rewritten.hooks,undefined,'they described the old text');
  const edited=keepDetails({...prev,description:'black satin robe',facts:{outfit:' black satin robe ',setting:'',mood:'cozy'},hooks:['  the robe comes off ','']},prev);
  assert.deepEqual(edited.facts,{outfit:'black satin robe',mood:'cozy'},'trimmed, empty ones left out');assert.deepEqual(edited.hooks,['the robe comes off']);
  assert.deepEqual(keepDetails({...prev,facts:{setting:'bedroom',outfit:'red lace'}},prev).facts,{setting:'bedroom',outfit:'red lace'},'the same details in another order are not an edit');
  const cleared=keepDetails({...prev,facts:{},hooks:[]},prev);assert.equal(cleared.facts,undefined);assert.equal(cleared.hooks,undefined,'cleared on purpose');
});

test('the item window saves one item, Auto describe reads it again, and selling switches stay as they were',async()=>{
  const mock=createStackedMock();let looks=0;
  const transport=(async(_url:any,options:any)=>{const body=JSON.parse(options.body);if(body.response_format?.json_schema?.name!=='vault_item')return new Response('{}',{status:500});
    looks++;return Response.json({choices:[{message:{content:JSON.stringify(AI)}}],usage:{prompt_tokens:900,completion_tokens:30,cost:0.0001}});}) as typeof fetch;
  const store=new Store(':memory:'),{app,engine,sync}=await createApplication(store,{transport,envKey:'fixture-key',stackedKey:mock.token,stackedFetch:mock.fetch as typeof fetch});await app.ready();
  try{
    const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
    const call=(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
    await call('PUT','/api/provider',{enabled:true,...DEFAULT_WRITER,dailyLimit:1,totalLimit:1});
    await call('GET','/api/stacked/accounts');await sync.sync('st_cr_luna');
    const item=engine.catalog('st_cr_luna').find(m=>m.thumb&&m.type!=='video')!,url=`/api/creators/st_cr_luna/catalog/${encodeURIComponent(item.id)}`;
    assert.ok(item,'the mock vault has a photo');

    // Auto describe: this one item only, replaced even when it already had a description.
    store.put('catalog','st_cr_luna',engine.catalog('st_cr_luna').map(m=>m.id===item.id?{...m,description:'old words',approved:true}:m),'st_cr_luna');
    const described=await call('POST',`${url}/describe`);assert.equal(described.statusCode,200,described.body);
    assert.equal(looks,1,'one look, for this item');
    const d=described.json();assert.equal(d.description,AI.description);assert.equal(d.heat,2);assert.deepEqual(d.facts,AI.facts);assert.deepEqual(d.hooks,AI.hooks);
    assert.equal(d.approved,true,'selling stays switched on');

    // Only the heat: the details stay.
    let r=(await call('PATCH',url,{heat:3})).json();assert.equal(r.heat,3);assert.deepEqual(r.facts,AI.facts);
    // The team corrects the details: saved as written.
    r=(await call('PATCH',url,{facts:{outfit:'white lace lingerie',setting:'bedroom mirror',action:'posing',mood:'sultry'},hooks:['the white lace is see-through']})).json();
    assert.equal(r.facts.outfit,'white lace lingerie');assert.deepEqual(r.hooks,['the white lace is see-through']);
    assert.equal(engine.catalog('st_cr_luna').find(m=>m.id===item.id)?.facts?.outfit,'white lace lingerie','stored for the writer');
    // A rewritten description without new details: the old ones described the old text.
    r=(await call('PATCH',url,{description:'black satin robe by the window'})).json();assert.equal(r.facts,undefined);assert.equal(r.hooks,undefined);
    // Life photo: free, never sold.
    r=(await call('PATCH',url,{life:true})).json();assert.equal(r.life,true);assert.equal(r.approved,false);

    assert.equal((await call('PATCH','/api/creators/st_cr_luna/catalog/nope',{heat:1})).statusCode,400);
    assert.equal((await call('PATCH',url,{heat:7})).statusCode,400,'heat is 0–3');
    assert.equal((await call('PATCH',url,{price:5})).statusCode,400,'only the item fields');
  }finally{await app.close();store.close();}
});
