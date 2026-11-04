// Settings → Prompts (owner 2026-10-13: "expose the writer prompt, and all of the engine prompt in settings", view and edit, admin
// only): an edit replaces the default for the next reply, reset brings it back, a member cannot open them.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {brainPrompt} from '../server/brain.ts';
import {writerPersonality,SAFE_REWRITE} from '../server/writer.ts';

const PW='owner-password-123',HER='her-password-4567';
async function fixture(){
  const store=new Store(':memory:'),{app}=await createApplication(store);await app.ready();
  const as=async(method:string,url:string,auth:{cookie?:string;csrf?:string},payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',...(auth.cookie?{cookie:auth.cookie}:{}),...(auth.csrf?{'x-holeai-csrf':auth.csrf}:{})},...(payload===undefined?{}:{payload})});
  const signIn=async(body:any)=>{const r=await app.inject({method:'POST',url:'/api/auth/login',headers:{host:'127.0.0.1'},payload:body});return {cookie:String(r.headers['set-cookie']).split(';')[0],csrf:r.json().csrf};};
  await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:PW}});
  return {store,as,signIn,close:async()=>{await app.close();store.close();}};
}

test('the owner sees every engine prompt, edits one for the next reply and resets it',async()=>{
  const f=await fixture();try{
    const o=await f.signIn({password:PW});
    const list=(await f.as('GET','/api/prompts',o)).json();
    for(const id of ['brain','writer.role','writer.personality','writer.chat','writer.unseen','writer.final','writer.safe','check.voice','check.guard','vision.fan'])
      assert.ok(list.some((p:any)=>p.id===id),`${id} is listed`);
    const def=writerPersonality();
    const saved=(await f.as('PUT','/api/prompts/writer.personality',o,{text:'She is sweet and shy.'})).json();
    assert.equal(saved.edited,true);assert.equal(writerPersonality(),'She is sweet and shy.','the next reply uses the edit');
    assert.equal(saved.default,def,'the default stays visible');
    assert.equal((await f.as('PUT','/api/prompts/writer.safe',o,{text:'Write one short bubble.'})).statusCode>=400,true,'a filled-in part must stay');
    assert.equal((await f.as('PUT','/api/prompts/writer.safe',o,{text:'Failed: {{problem}}. One short bubble.'})).statusCode,200);
    assert.equal(SAFE_REWRITE('Asks too many questions'),'Failed: Asks too many questions. One short bubble.');
    assert.equal((await f.as('DELETE','/api/prompts/writer.personality',o)).json().edited,false);
    assert.equal(writerPersonality(),def,'reset brings the default back');
    await f.as('DELETE','/api/prompts/writer.safe',o);
    assert.match(brainPrompt(),/You evaluate a creator conversation/);
    assert.deepEqual((await f.as('GET','/api/prompts/last',o)).json(),{},'nothing before a reply');
  }finally{await f.close();}
});

test('a member cannot open or change the prompts',async()=>{
  const f=await fixture();try{
    const o=await f.signIn({password:PW});
    await f.as('POST','/api/users',o,{username:'Mia',name:'Mia',password:HER,modes:['generate','chatting']});
    const her=await f.signIn({username:'mia',password:HER});
    assert.equal((await f.as('GET','/api/prompts',her)).statusCode,403);
    assert.equal((await f.as('PUT','/api/prompts/brain',her,{text:'x'})).statusCode,403);
    assert.equal((await f.as('GET','/api/prompts/last',her)).statusCode,403);
  }finally{await f.close();}
});
