// Accounts (owner 2026-10-12): the owner keeps signing in with his password; a member (his girlfriend) signs in with a username,
// reaches only her modes' APIs, and her Self Transcendence data is private; phone apps use revocable device tokens.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';

const PW='owner-password-123',HER='her-password-4567';
async function fixture(){
  const store=new Store(':memory:'),{app}=await createApplication(store);await app.ready();
  const as=async(method:string,url:string,auth:{cookie?:string;csrf?:string;bearer?:string},payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',...(auth.cookie?{cookie:auth.cookie}:{}),...(auth.csrf?{'x-holeai-csrf':auth.csrf}:{}),...(auth.bearer?{authorization:`Bearer ${auth.bearer}`}:{})},...(payload===undefined?{}:{payload})});
  const signIn=async(body:any)=>{const r=await app.inject({method:'POST',url:'/api/auth/login',headers:{host:'127.0.0.1'},payload:body});return {status:r.statusCode,cookie:String(r.headers['set-cookie']).split(';')[0],csrf:r.json().csrf,user:r.json().user};};
  const setup=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:PW}});
  return {store,as,signIn,setup,close:async()=>{await app.close();store.close();}};
}

test('the owner account comes from the operator password: password-only sign-in still works and has every mode',async()=>{
  const f=await fixture();try{
    assert.equal(f.setup.statusCode,200);assert.equal(f.setup.json().user.role,'owner');
    const o=await f.signIn({password:PW});assert.equal(o.status,200);assert.deepEqual(o.user.modes,['chatting','marketing','generate','self']);
    assert.equal((await f.signIn({password:'wrong-password-000'})).status,401);
    assert.match((await f.as('GET','/api/me',o)).json().username,/^owner.[0-9a-f]{6}$/,'a private owner username');
    assert.equal((await f.as('GET','/api/creators',o)).statusCode,200,'the owner reaches the business');
  }finally{await f.close();}
});

test('a member reaches only her modes; her Self Transcendence data is private, even from the owner',async()=>{
  const f=await fixture();try{
    const o=await f.signIn({password:PW});
    assert.equal((await f.as('POST','/api/users',o,{username:'Mia',name:'Mia',password:'short'})).statusCode,400,'passwords are at least 12 characters');
    const made=await f.as('POST','/api/users',o,{username:'Mia',name:'Mia',password:HER});assert.equal(made.statusCode,200);assert.deepEqual(made.json().modes,['self']);
    assert.equal((await f.as('POST','/api/users',o,{username:'mia',name:'x',password:HER})).statusCode,400,'usernames are unique');
    const her=await f.signIn({username:'MIA',password:HER});assert.equal(her.status,200);assert.equal(her.user.role,'member');
    for(const url of ['/api/creators','/api/conversations','/api/users','/api/telegram/status','/api/stacked/status'])assert.equal((await f.as('GET',url,her)).statusCode,403,`${url} is the business`);
    assert.equal((await f.as('POST','/api/users',her,{username:'x2',name:'x',password:HER})).statusCode,403,'a member cannot make accounts');
    assert.equal((await f.as('PUT','/api/self/journal/2026-10-12',her,{data:{text:'good day',mood:4}})).statusCode,200);
    assert.deepEqual((await f.as('GET','/api/self/journal',her)).json().map((d:any)=>d.data.text),['good day']);
    assert.deepEqual((await f.as('GET','/api/self/journal',o)).json(),[],'the owner does not see her journal');
    assert.equal((await f.as('GET','/api/self/journal/2026-10-12',o)).statusCode,404);
    const imported=(await f.as('POST','/api/self/import',o,{collections:{habits:[{id:'gym',data:{days:[1,3,5]}},{id:'read',data:{minutes:20}}]}})).json();
    assert.deepEqual(imported,{imported:2});assert.deepEqual((await f.as('GET','/api/self',o)).json(),[{collection:'habits',count:2}]);
    assert.deepEqual((await f.as('GET','/api/self',her)).json(),[{collection:'journal',count:1}]);
  }finally{await f.close();}
});

test('phone apps sign in with a device token (shown once), no cookie or CSRF; revoking or a password change ends it',async()=>{
  const f=await fixture();try{
    const o=await f.signIn({password:PW});
    const userId=(await f.as('POST','/api/users',o,{username:'mia',name:'Mia',password:HER})).json().id;
    const her=await f.signIn({username:'mia',password:HER});
    const {token,device}=(await f.as('POST','/api/auth/devices',her,{name:'Mia iPhone'})).json();
    assert.match(token,/^hd_[0-9a-f]{64}$/);assert.equal(JSON.stringify(f.store.all('device_token')).includes(token),false,'only its hash is stored');
    assert.equal((await f.as('PUT','/api/self/goals/run',{bearer:token},{data:{km:5}})).statusCode,200,'the app writes without a cookie or CSRF token');
    assert.equal((await f.as('GET','/api/creators',{bearer:token})).statusCode,403,'her token is still her account');
    assert.deepEqual((await f.as('GET','/api/auth/devices',her)).json().map((d:any)=>d.name),['Mia iPhone']);
    assert.equal((await f.as('DELETE',`/api/auth/devices/${device.id}`,her)).statusCode,200);
    assert.equal((await f.as('GET','/api/self',{bearer:token})).statusCode,401,'a revoked token is refused');
    const t2=(await f.as('POST','/api/auth/devices',her,{name:'iPad'})).json().token;
    assert.equal((await f.as('PATCH',`/api/users/${userId}`,o,{password:'a-new-password-99'})).statusCode,200);
    assert.equal((await f.as('GET','/api/self',{bearer:t2})).statusCode,401,'a password change signs her out everywhere');
    assert.equal((await f.as('GET','/api/self',her)).statusCode,401,'her browser session too');
    assert.equal((await f.as('PATCH',`/api/users/${(await f.as('GET','/api/me',o)).json().id}`,o,{disabled:true})).statusCode,400,'the owner cannot be switched off');
    assert.equal((await f.as('GET','/api/self',{bearer:'hd_'+'0'.repeat(64)})).statusCode,401);
  }finally{await f.close();}
});

test('Caddy asks /api/auth/verify before another mode: who it is, or 401 / 403',async()=>{
  const f=await fixture();try{
    const o=await f.signIn({password:PW});await f.as('POST','/api/users',o,{username:'mia',name:'Mia Rose',password:HER,modes:['self','generate']});
    const her=await f.signIn({username:'mia',password:HER});
    const ok=await f.as('GET','/api/auth/verify?mode=self',her);assert.equal(ok.statusCode,200);
    assert.equal(ok.headers['x-holeai-username'],'mia');assert.equal(decodeURIComponent(String(ok.headers['x-holeai-name'])),'Mia Rose');assert.equal(ok.headers['x-holeai-modes'],'self,generate');
    assert.equal((await f.as('GET','/api/auth/verify?mode=marketing',her)).statusCode,403,'not her mode');
    assert.equal((await f.as('GET','/api/auth/verify?mode=self',{})).statusCode,401,'not signed in');
    assert.equal((await f.as('GET','/api/auth/verify?mode=marketing',o)).statusCode,200,'the owner has every mode');
  }finally{await f.close();}
});

// Owner 2026-10-13 ("create new accounts for my internal member"): a member with Chatting works the chats; the owner's settings stay his.
test('a team member with Chatting works the chats; the owner settings stay the owner\'s',async()=>{
  const f=await fixture();try{
    const o=await f.signIn({password:PW});
    assert.equal((await f.as('POST','/api/users',o,{username:'chatter1',name:'Chatter',password:HER,modes:['chatting']})).statusCode,200);
    const c=await f.signIn({username:'chatter1',password:HER});assert.equal(c.status,200);
    for(const url of ['/api/creators','/api/conversations','/api/stacked/status'])assert.equal((await f.as('GET',url,c)).statusCode,200,`${url} for the team`);
    for(const url of ['/api/users','/api/provider','/api/prompts'])assert.equal((await f.as('GET',url,c)).statusCode,403,`${url} is the owner's`);
    assert.equal((await f.as('PUT','/api/stacked/config',c,{liveSend:true})).statusCode,403,'the live switch is the owner\'s');
    assert.equal((await f.as('POST','/api/control',c,{stopped:true})).statusCode,403);
  }finally{await f.close();}
});

test('team roles: a role sets the modes; a Chatter never opens earnings or payments, a Manager does',async()=>{
  const {allowed,createMember,updateUser}=await import('../server/accounts.ts');
  const store=new Store(':memory:');try{
    const chatter=createMember(store,{username:'cara',name:'Cara',password:'x'.repeat(12),title:'chatter'});
    assert.deepEqual(chatter.modes,['chatting']);assert.equal(chatter.title,'chatter');
    assert.equal(allowed(chatter,'/api/stacked/c/c1/messages'),true,'the inbox');
    assert.equal(allowed(chatter,'/api/stacked/c/c1/insights?days=30'),false,'earnings');
    assert.equal(allowed(chatter,'/api/stacked/c/c1/transactions'),false,'payments');
    assert.equal(allowed(chatter,'/api/learning'),false,'revenue report');
    assert.equal(allowed(chatter,'/api/self'),false,'not her mode');
    const manager=updateUser(store,chatter.id,{title:'manager'});
    assert.deepEqual(manager.modes,['chatting','generate','self']);assert.equal(allowed(manager,'/api/stacked/c/c1/insights'),true);
    const custom=updateUser(store,chatter.id,{title:null});assert.equal(custom.title,undefined);assert.deepEqual(custom.modes,['chatting','generate','self'],'modes stay');
    assert.equal(allowed(custom,'/api/learning'),true,'no role: money pages shown');
  }finally{store.close();}
});
