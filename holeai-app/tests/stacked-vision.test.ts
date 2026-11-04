// Fan photos on Stacked: described for her (explicit included) so she can reply to it; a possible minor or unsafe content
// is a safety review; a refusing model falls back to the next one.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {DEFAULT_BRAIN,DEFAULT_WRITER} from '../server/pipeline.ts';
import {VISION_MODELS} from '../server/vision.ts';
import {createStackedMock} from '../tools/stacked-mock.ts';
import type {Message} from '../shared/types.ts';

const PNG='data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==';
type Reply={description:string;possibleMinor?:boolean;hardLimit?:boolean}|'refuse';
async function fixture(replies:Reply[],config:Record<string,unknown>={}){
  const mock=createStackedMock(),store=new Store(':memory:'),models:string[]=[];
  const transport=(async(_url:any,options:any)=>{const body=JSON.parse(options.body);
    if(body.response_format?.json_schema?.name==='fan_media'){
      models.push(body.model);assert.equal(body.provider.data_collection,'deny');assert.ok(body.messages[1].content.some((c:any)=>c.type==='image_url'));
      const reply=replies[models.length-1]??'refuse';
      if(reply==='refuse')return Response.json({choices:[{finish_reason:'content_filter',message:{content:''}}],usage:{prompt_tokens:300,completion_tokens:0,cost:0.00002}});
      return Response.json({choices:[{message:{content:JSON.stringify({possibleMinor:false,hardLimit:false,...reply})}}],usage:{prompt_tokens:300,completion_tokens:12,cost:0.00004}});}
    return new Response('{}',{status:500});}) as typeof fetch;
  const {app,engine,sync}=await createApplication(store,{transport,envKey:'fixture-key',stackedKey:mock.token,stackedFetch:mock.fetch as typeof fetch});await app.ready();
  const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const call=(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
  await call('PUT','/api/provider',{enabled:true,...DEFAULT_WRITER,dailyLimit:1,totalLimit:1,brain:{...DEFAULT_BRAIN,enabled:true}});
  await call('GET','/api/stacked/accounts');
  if(Object.keys(config).length)await call('PUT','/api/creators/st_cr_luna/config',config);
  sync.saveConfig({pilotFanUserIds:['fan_josh']});await sync.sync('st_cr_luna');
  mock.fanSays('fan_josh','look at him',{type:'FILE',customType:'IMAGE',file:{url:PNG,thumbnailUrl:PNG,type:'image/png'}});
  await sync.poll();
  const conv=store.all<any>('conversation','st_cr_luna').find(c=>c.platform?.fanUserId==='fan_josh');
  const latest=store.all<Message>('message','st_cr_luna').filter(m=>m.conversationId===conv.id&&m.role==='fan').sort((a,b)=>a.at-b.at).at(-1)!;
  const result={content:latest.content,models,usage:store.all<any>('usage').filter(u=>u.role==='vision').length,decision:engine.decision(conv.id),takeover:engine.conversation(conv.id).takeover,
    safety:store.all<any>('audit').some(a=>a.action==='safety_handoff'||(a.action==='code_handoff'&&a.reason==='Safety review'))};
  await app.close();store.close();return result;
}

test('on by default: a photo he sends is described for her, and the look is counted in the spend',async()=>{
  const r=await fixture([{description:'a golden retriever on a couch'}]);
  assert.equal(r.content,'[sent a photo: a golden retriever on a couch] look at him');
  assert.deepEqual(r.models,[VISION_MODELS[0].model]);assert.equal(r.usage,1);
});
test('explicit photos are described plainly so she can reply to them',async()=>{
  const r=await fixture([{description:'a nude mirror selfie, showing his erect penis'}]);
  assert.equal(r.content,'[sent a photo: a nude mirror selfie, showing his erect penis] look at him');
  assert.equal(r.takeover,false,'adult content between verified adults is not a safety case');
});
test('a refusing model falls back to the next one',async()=>{
  const r=await fixture(['refuse',{description:'a shirtless selfie in bed'}]);
  assert.deepEqual(r.models,VISION_MODELS.map(v=>v.model));assert.equal(r.content,'[sent a photo: a shirtless selfie in bed] look at him');
  const none=await fixture(['refuse','refuse']);assert.equal(none.content,'look at him','every model refused: the message stays as he wrote it');
});
test('a possible minor, or non-consent, violence or animals, is a safety review and gets no reply',async()=>{
  const minor=await fixture([{description:'two people at a party',possibleMinor:true}]);
  assert.equal(minor.content,'[sent a photo that may show a minor] look at him');
  assert.equal(minor.safety,true);assert.equal(minor.takeover,true,'the AI stops in this chat');
  const unsafe=await fixture([{description:'a person tied up',hardLimit:true}]);
  assert.equal(unsafe.content,'[sent a non-consensual or unsafe photo] look at him');assert.equal(unsafe.safety,true);
});
test('a safety word in an ordinary description does not hand the chat over; switched off, nothing goes to a model',async()=>{
  const r=await fixture([{description:'an animal sleeping on the bed'}]);
  assert.equal(r.content,'[sent a photo: a photo] look at him');assert.equal(r.safety,false);
  const off=await fixture([{description:'a cat'}],{understandFanMedia:false});
  assert.equal(off.content,'look at him');assert.deepEqual(off.models,[]);
});
