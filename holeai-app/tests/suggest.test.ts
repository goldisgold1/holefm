// Reply suggestions (owner 2026-10-13): 3 lines in her voice from the chat, the stage and the team note; nothing is sent.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Creator} from '../shared/types.ts';

test('suggestions: three lines from the chat in her voice, and nothing reaches the chat',async()=>{
  const seen:any[]=[];
  const transport=(async(_url:any,options:any)=>{const body=JSON.parse(options.body);seen.push(body);
    return Response.json({choices:[{finish_reason:'stop',message:{content:JSON.stringify({suggestions:['haha stop it u','what r u up to tonight?','haha stop it u','mm maybe 😏','extra one'] })}}],usage:{cost:0.0002}});}) as typeof fetch;
  const store=new Store(':memory:'),{app,engine}=await createApplication(store,{transport});await app.ready();
  try{
    const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
    const req=(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
    const her:Creator={id:'c1',name:'Scarlett',platform:'Stacked',revision:1,config:{...INITIAL_CONFIG,voiceExamples:['omg hiii','u r so sweet']}};
    store.put('creator',her.id,her,her.id);
    store.put('conversation','v1',{id:'v1',creatorId:'c1',fan:{name:'Sam',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:false,note:'loves hiking'},
      state:INITIAL_STATE(),revision:1,controlEpoch:0,mode:'auto',paused:false,takeover:false,updatedAt:1,platform:{kind:'stacked',linkedAt:1}},'c1');
    store.put('message','m1',{id:'m1',conversationId:'v1',role:'fan',content:'u looking cute today',at:1,status:'received'},'c1');
    const off=await req('POST','/api/conversations/v1/suggest',{});assert.equal(off.statusCode,400,'no AI connected yet');
    await req('PUT','/api/provider',{key:'fixture-key-not-real',enabled:true,dailyLimit:1,totalLimit:5});
    const r=await req('POST','/api/conversations/v1/suggest',{});
    assert.equal(r.statusCode,200,r.body);const out=r.json().suggestions as string[];
    assert.equal(out.length,3,'three, no repeats');assert.ok(out.every(x=>typeof x==='string'&&x.length>0));
    const sent=seen.at(-1);assert.equal(sent.response_format.json_schema.name,'reply_suggestions');
    assert.match(sent.messages[1].content,/Him: u looking cute today/);assert.match(sent.messages[1].content,/loves hiking/);
    assert.equal(engine.messages('v1').length,1,'nothing was sent');
    assert.equal(store.all('job').length,0,'no reply job');
  }finally{await app.close();store.close();}
});
