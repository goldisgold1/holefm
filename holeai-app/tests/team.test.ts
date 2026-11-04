// Employee Management for real (owner 2026-10-13): the dashboard's roles and permission keys are what the server enforces; invites
// are real one-time sign-up links; shifts come from use; sample creators never show; her photo is hers to change.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import sharp from 'sharp';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {allowed,type PublicUser} from '../server/accounts.ts';
import {ROLE_DEFAULTS} from '../server/scopes.ts';
import {INITIAL_CONFIG,type Creator} from '../shared/types.ts';

const member=(role:'admin'|'manager'|'chatter',accountIds:string[]=[]):PublicUser=>({id:'m',username:'m',name:'M',role:'member',modes:['chatting'],teamRole:role,permissions:[...ROLE_DEFAULTS[role]],accountIds});

test('scopes: a chatter reads and answers chats, never earnings, AI settings, the team or the owner settings; a manager changes AI settings',()=>{
  const c=member('chatter');
  assert.equal(allowed(c,'/api/stacked/c/st_1/chats'),true);
  assert.equal(allowed(c,'/api/stacked/c/st_1/chats/ch/send','POST'),true);
  assert.equal(allowed(c,'/api/telegram/chats/x/send','POST'),true);
  assert.equal(allowed(c,'/api/telegram/vault'),true,'vault.view');
  assert.equal(allowed(c,'/api/stacked/c/st_1/insights'),false,'earnings');
  assert.equal(allowed(c,'/api/creators/st_1/config','PUT'),false,'AI settings');
  assert.equal(allowed(c,'/api/stacked/c/st_1/mass','POST'),false,'mass messages');
  assert.equal(allowed(c,'/api/team'),false,'the team');
  assert.equal(allowed(c,'/api/provider','PUT'),false);assert.equal(allowed(c,'/api/me'),true);
  const m=member('manager');
  assert.equal(allowed(m,'/api/creators/st_1/config','PUT'),true);assert.equal(allowed(m,'/api/stacked/c/st_1/insights'),true);
  assert.equal(allowed(m,'/api/prompts/writer.chat','PUT'),false,'prompts stay the owner\'s');
  assert.equal(allowed(member('admin'),'/api/team','POST'),true);assert.equal(allowed(member('admin'),'/api/keys/stacked','PUT'),true,'her own keys');
  const assigned=member('chatter',['st_1']);
  assert.equal(allowed(assigned,'/api/stacked/c/st_1/chats'),true);assert.equal(allowed(assigned,'/api/stacked/c/st_2/chats'),false,'only her creators');
  assert.equal(allowed(assigned,'/api/creators/photos'),true);
});

test('the team: added in Employee Management, joins by invite link, signs in with the scopes given; cannot hand out more than they have; removed = signed out',async()=>{
  const store=new Store(':memory:'),{app}=await createApplication(store);await app.ready();
  try{
    const setup=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:'owner-password-123'}});
    const oc=String(setup.headers['set-cookie']).split(';')[0],csrf=setup.json().csrf;
    const as=(cookie:string,token:string)=>(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':token},...(payload===undefined?{}:{payload})});
    const owner=as(oc,csrf);
    store.put('creator','st_1',{id:'st_1',name:'Scarlett Rose',platform:'Stacked',revision:1,config:{...INITIAL_CONFIG}} satisfies Creator,'st_1');
    store.put('creator','acct_demo_luna',{id:'acct_demo_luna',name:'Luna Rose',platform:'onlyfans',revision:1,config:{...INITIAL_CONFIG}} satisfies Creator,'acct_demo_luna');
    assert.deepEqual((await owner('GET','/api/creators')).json().map((c:Creator)=>c.id),['st_1'],'sample creators never show');
    const made=await owner('POST','/api/team',{name:'Cara',email:'cara@studio.test',role:'chatter',accountIds:['st_1'],commissionRate:10});assert.equal(made.statusCode,200,made.body);
    const team=(await owner('GET','/api/team')).json();assert.equal(team.length,2,'owner + Cara');
    const cara=team.find((e:any)=>e.name==='Cara');assert.equal(cara.role,'chatter');assert.deepEqual(cara.permissions,ROLE_DEFAULTS.chatter);assert.deepEqual(cara.assignedCreators,['Scarlett Rose']);assert.equal(cara.inviteStatus,'none');
    assert.equal(team.find((e:any)=>e.role==='owner').inviteStatus,'accepted');
    const inv=(await owner('POST',`/api/team/${cara.id}/invite`,{})).json();assert.equal(inv.ok,true);const token=inv.url.split('/invite/')[1];
    const page=await app.inject({method:'GET',url:`/invite/${token}`,headers:{host:'127.0.0.1'}});assert.match(page.body,/Hi Cara/);
    const join=await app.inject({method:'POST',url:'/api/auth/invite',headers:{host:'127.0.0.1'},payload:{token,username:'cara',password:'cara-password-123'}});assert.equal(join.statusCode,200,join.body);
    assert.equal((await app.inject({method:'POST',url:'/api/auth/invite',headers:{host:'127.0.0.1'},payload:{token,username:'cara2',password:'cara-password-123'}})).statusCode,400,'a link works once');
    const login=await app.inject({method:'POST',url:'/api/auth/login',headers:{host:'127.0.0.1'},payload:{username:'cara',password:'cara-password-123'}});assert.equal(login.statusCode,200);
    const cc=String(login.headers['set-cookie']).split(';')[0],c=as(cc,login.json().csrf);
    assert.equal((await c('GET','/api/creators/st_1/config')).statusCode,403,'no AI settings for a chatter');
    assert.equal((await c('GET','/api/team')).statusCode,403);
    assert.ok((await owner('GET','/api/team/shifts')).json().open.some((s:any)=>s.name==='Cara'),'on shift while she works');
    // Promoted to admin without billing: she cannot give billing to anyone.
    await owner('POST','/api/team',{id:cara.id,name:'Cara',role:'admin',permissions:ROLE_DEFAULTS.admin});
    const login2=await app.inject({method:'POST',url:'/api/auth/login',headers:{host:'127.0.0.1'},payload:{username:'cara',password:'cara-password-123'}}),c2=as(String(login2.headers['set-cookie']).split(';')[0],login2.json().csrf);
    assert.equal((await c2('POST','/api/team',{name:'Dee',role:'manager',permissions:['billing.manage']})).statusCode,400,'no more than she has');
    assert.equal((await c2('POST','/api/team',{name:'Dee',role:'chatter'})).statusCode,200);
    const metrics=(await owner('GET','/api/team/metrics?window=today')).json();assert.ok(metrics.employees.some((e:any)=>e.name==='Cara'&&e.hours>=0));
    // Removed: signed out, cannot sign in, gone from the list.
    await owner('DELETE',`/api/team/${cara.id}`);
    assert.equal((await c2('GET','/api/me')).statusCode,401);
    assert.equal((await app.inject({method:'POST',url:'/api/auth/login',headers:{host:'127.0.0.1'},payload:{username:'cara',password:'cara-password-123'}})).statusCode,401);
    assert.ok(!(await owner('GET','/api/team')).json().some((e:any)=>e.name==='Cara'));
    // Her photo.
    const png=await sharp({create:{width:40,height:60,channels:3,background:'#c84'}}).png().toBuffer();
    const put=await owner('PUT','/api/creators/st_1/photo',{image:`data:image/png;base64,${png.toString('base64')}`});assert.equal(put.statusCode,200,put.body);
    assert.ok((await owner('GET','/api/creators/photos')).json().st_1);
    const img=await owner('GET','/api/creators/st_1/photo');assert.equal(img.headers['content-type'],'image/jpeg');
    const meta=await sharp(img.rawPayload).metadata();assert.equal(meta.width,512);assert.equal(meta.height,512);
  }finally{await app.close();store.close();}
});
