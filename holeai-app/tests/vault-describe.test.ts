// Describe with AI (her vault): a photo is read from its image, a video from four frames across the clip (its thumbnail
// when ffmpeg is missing), and the description names what a fan would picture. Selling stays switched off.
import test from 'node:test';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createServer} from 'node:http';
import {mkdtempSync,readFileSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {DEFAULT_WRITER} from '../server/pipeline.ts';
import {describeVaultItem,videoFrames} from '../server/vision.ts';
import {createStackedMock} from '../tools/stacked-mock.ts';
import type {Media} from '../shared/types.ts';

const FFMPEG=process.env.FFMPEG_PATH||'ffmpeg';
const hasFfmpeg=(()=>{try{execFileSync(FFMPEG,['-version'],{stdio:'ignore'});return true;}catch{return false;}})();
const JPEG='data:image/jpeg;base64,/9j/4AAQSkZJRg==';

/** The vision model's view of each request: how many images, and what it was told. */
function visionStub(reply:{description:string;heat:number}){
  const seen:{images:number;system:string}[]=[];
  const transport=(async(_url:any,options:any)=>{const body=JSON.parse(options.body);
    if(body.response_format?.json_schema?.name!=='vault_item')return new Response('{}',{status:500});
    assert.equal(body.provider.data_collection,'deny');
    seen.push({images:body.messages[1].content.filter((c:any)=>c.type==='image_url').length,system:body.messages[0].content});
    return Response.json({choices:[{message:{content:JSON.stringify(reply)}}],usage:{prompt_tokens:900,completion_tokens:30,cost:0.0001}});}) as typeof fetch;
  return {seen,transport};
}
async function engineWith(transport:typeof fetch){
  const store=new Store(':memory:'),{app,engine}=await createApplication(store,{transport});
  store.put('secret','provider',{...DEFAULT_WRITER,key:'fixture-key',enabled:true,dailyLimit:1,totalLimit:1});
  return {store,app,engine};
}

test('a video is described from four frames across the clip; a photo from its image',async()=>{
  const {seen,transport}=visionStub({description:'starts in a pink bikini on the beach, ends topless in the waves',heat:5});
  const {store,app,engine}=await engineWith(transport);
  const frames=async(url:string,duration?:number)=>{assert.equal(url,'https://vz-test.b-cdn.net/clip.mp4');assert.equal(duration,40);return [JPEG,JPEG,JPEG,JPEG];};
  const video=await describeVaultItem(engine,'c1',{thumb:JPEG,video:'https://vz-test.b-cdn.net/clip.mp4',durationSec:40},fetch,frames);
  assert.deepEqual(video,{description:'starts in a pink bikini on the beach, ends topless in the waves',heat:3,frames:4},'heat is kept to 1–3');
  assert.equal(seen[0].images,4);assert.match(seen[0].system,/4 frames from one video/);assert.match(seen[0].system,/what she wears/);
  const photo=await describeVaultItem(engine,'c1',{thumb:JPEG},fetch,frames);
  assert.equal(photo?.frames,1);assert.equal(seen[1].images,1);assert.match(seen[1].system,/This is a photo/);
  // No ffmpeg (or an unreadable link): the video falls back to its thumbnail.
  const fallback=await describeVaultItem(engine,'c1',{thumb:JPEG,video:'https://vz-test.b-cdn.net/clip.mp4',durationSec:40},fetch,async()=>[]);
  assert.equal(fallback?.frames,1);assert.equal(seen[2].images,1);
  assert.equal(store.all<any>('usage').filter(u=>u.role==='vision').length,3,'each look counts in the spend');
  await app.close();store.close();
});

/** A 4-second clip (two seconds red, two blue) served over http with range requests, like a Stacked video link. */
async function clipServer(){
  const dir=mkdtempSync(join(tmpdir(),'holeai-frames-')),file=join(dir,'clip.mp4');
  execFileSync(FFMPEG,['-y','-v','error','-f','lavfi','-i','color=c=red:s=160x120:d=2','-f','lavfi','-i','color=c=blue:s=160x120:d=2','-filter_complex','[0][1]concat=n=2:v=1:a=0,format=yuv420p','-r','12','-movflags','+faststart',file]);
  const bytes=readFileSync(file);
  const server=createServer((req,res)=>{const range=/bytes=(\d+)-(\d*)/.exec(String(req.headers.range??''));
    if(range){const start=Number(range[1]),end=range[2]?Number(range[2]):bytes.length-1;res.writeHead(206,{'Content-Type':'video/mp4','Content-Range':`bytes ${start}-${end}/${bytes.length}`,'Content-Length':end-start+1});res.end(bytes.subarray(start,end+1));}
    else{res.writeHead(200,{'Content-Type':'video/mp4','Content-Length':bytes.length});res.end(bytes);}});
  await new Promise<void>(r=>server.listen(0,'127.0.0.1',()=>r()));
  return {file,url:`http://127.0.0.1:${(server.address() as {port:number}).port}/clip.mp4`,close:()=>{server.close();rmSync(dir,{recursive:true,force:true});}};
}

test('frames are read over http from a real video at 15%, 40%, 65% and 90%; never from a local path',{skip:!hasFfmpeg&&'ffmpeg is not installed'},async()=>{
  const clip=await clipServer(),file=clip.file;
  try{
    const frames=await videoFrames(clip.url,4);
    assert.equal(frames.length,4);assert.ok(frames.every(f=>f.startsWith('data:image/jpeg;base64,')&&f.length>200));
    assert.notEqual(frames[0],frames[3],'the first and last frames differ (red, then blue)');
    assert.deepEqual(await videoFrames(file,4),[],'a local path is never read');
    assert.deepEqual(await videoFrames('https://vz-test.b-cdn.net/clip.mp4'),[],'no duration: no frames (the thumbnail is used)');
  }finally{clip.close();}
});

test('Describe with AI on a Stacked vault fills what is missing and never switches selling on',async()=>{
  const mock=createStackedMock(),{seen,transport}=visionStub({description:'red lace lingerie, mirror selfies at night',heat:2});
  const store=new Store(':memory:'),{app,engine,sync}=await createApplication(store,{transport,envKey:'fixture-key',stackedKey:mock.token,stackedFetch:mock.fetch as typeof fetch});await app.ready();
  const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const call=(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
  await call('PUT','/api/provider',{enabled:true,...DEFAULT_WRITER,dailyLimit:1,totalLimit:1});
  // The videos point at a real clip: the route must read it through the asset's Stacked file link ({asset,state}).
  const clip=hasFfmpeg?await clipServer():undefined;
  if(clip)for(const a of (mock.state as any).assets.filter((x:any)=>x.mediaType==='video')){a.url=clip.url;a.durationSec=4;}
  await call('GET','/api/stacked/accounts');await sync.sync('st_cr_luna');
  const before=engine.catalog('st_cr_luna'),visual=before.filter(m=>m.thumb||m.type==='video');
  assert.ok(visual.length>=2&&visual.some(m=>m.type==='video'),'the mock vault has photos and videos');
  const kept={...visual[0]};visual[0].description='Already written by the team';store.put('catalog','st_cr_luna',before,'st_cr_luna');
  const r=(await call('POST','/api/stacked/c/st_cr_luna/vault/describe',{})).json();
  assert.equal(r.tried,visual.length-1,'items with a description are left alone');assert.equal(r.described,r.tried);
  const after=engine.catalog('st_cr_luna');
  assert.equal(after.find(m=>m.id===kept.id)?.description,'Already written by the team');
  for(const m of after.filter(x=>x.id!==kept.id&&(x.thumb||x.type==='video'))){assert.equal(m.description,'red lace lingerie, mirror selfies at night');assert.equal(m.heat,2);}
  assert.deepEqual(after.map((m:Media)=>m.approved),before.map((m:Media)=>m.approved),'selling switches are untouched');
  assert.equal(seen.length,r.tried);
  if(clip){const videos=visual.filter(m=>m.type==='video'&&m.id!==kept.id).length;assert.equal(seen.filter(x=>x.images===4).length,videos,'every video is read from four frames of its file');clip.close();}
  await app.close();store.close();
});

test('new vault items are described automatically after a sync; an item the models refuse waits a day; the switch turns it off',async()=>{
  const mock=createStackedMock();let refuse=true;const looks:string[]=[];
  const transport=(async(_url:any,options:any)=>{const body=JSON.parse(options.body);if(body.response_format?.json_schema?.name!=='vault_item')return new Response('{}',{status:500});
    looks.push('look');return Response.json({choices:[{message:{content:JSON.stringify(refuse?{description:"I can't help with that",heat:1}:{description:'mirror selfie in a grey hoodie',heat:1})}}],usage:{prompt_tokens:900,completion_tokens:30,cost:0.0001}});}) as typeof fetch;
  const store=new Store(':memory:'),{app,engine,sync,autoDescribe}=await createApplication(store,{transport,envKey:'fixture-key',stackedKey:mock.token,stackedFetch:mock.fetch as typeof fetch});await app.ready();
  try{
    const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
    const call=(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
    await call('PUT','/api/provider',{enabled:true,...DEFAULT_WRITER,dailyLimit:1,totalLimit:1});
    await call('GET','/api/stacked/accounts');await sync.sync('st_cr_luna');
    const todo=engine.catalog('st_cr_luna').filter(m=>(m.thumb||m.type==='video')&&!m.description).map(m=>m.id);
    await autoDescribe();
    assert.equal(engine.catalog('st_cr_luna').filter(m=>todo.includes(m.id)&&m.describeFailedAt).length,todo.length,'every refused item is marked');
    refuse=false;let n=looks.length;await autoDescribe();assert.equal(looks.length,n,'a refused item waits a day');
    store.put('catalog','st_cr_luna',engine.catalog('st_cr_luna').map(m=>m.describeFailedAt?{...m,describeFailedAt:Date.now()-2*86400_000}:m),'st_cr_luna');
    await autoDescribe();
    const after=engine.catalog('st_cr_luna');
    assert.equal(after.filter(m=>m.description==='mirror selfie in a grey hoodie').length,Math.min(10,todo.length),'up to 10 a run, the next day');
    assert.ok(after.every(m=>m.approved!==true),'selling stays switched off');
    const c=engine.creator('st_cr_luna');c.config={...c.config,vaultAutoDescribe:false};store.put('creator',c.id,c,c.id);
    store.put('catalog','st_cr_luna',after.map(m=>({...m,description:undefined})),'st_cr_luna');
    n=looks.length;await autoDescribe();assert.equal(looks.length,n,'switched off: nothing is described');
  }finally{await app.close();store.close();}
});
