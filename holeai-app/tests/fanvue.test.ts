// Fanvue, read-only (server/fanvue.ts) against a fake Fanvue: the sign-in link (PKCE, single-use state), the public callback,
// a refresh when the access token is rejected, and the export of her chats with paid messages marked, names out.
import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,readFileSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {INITIAL_CONFIG,type Creator} from '../shared/types.ts';

test('connect a Fanvue account through its own sign-in, then export her chats (read-only), paid messages marked',async()=>{
  process.env.FANVUE_1_CLIENT_ID='client-one';process.env.FANVUE_1_CLIENT_SECRET='not-a-real-secret';
  let tokenCalls=0,expired=true;const calls:string[]=[];
  const transport=(async(url:string,init:any={})=>{
    calls.push(`${init.method??'GET'} ${String(url).split('?')[0]}`);
    if(String(url).startsWith('https://auth.fanvue.com/oauth2/token')){
      tokenCalls++;const body=new URLSearchParams(String(init.body));
      assert.match(init.headers.Authorization,/^Basic /,'client_secret_basic');
      if(body.get('grant_type')==='authorization_code')assert.ok(body.get('code_verifier'),'PKCE verifier sent');
      return Response.json({access_token:`at-${tokenCalls}`,refresh_token:`rt-${tokenCalls}`,expires_in:3600});
    }
    assert.equal(init.headers['X-Fanvue-API-Version'],'2025-06-26');
    if(expired&&init.headers.Authorization==='Bearer at-1'){expired=false;return new Response('{}',{status:401});}
    if(String(url).includes('/v1/chats?'))return Response.json({data:[{user:{uuid:'fan-1',displayName:'Brandon Stone'}}],nextCursor:null});
    if(String(url).includes('/v1/chats/fan-1/media'))return Response.json({data:[
      {uuid:'f1',messageUuid:'m6',mediaType:'image',pricing:{USD:{price:1500}},amountPaid:{USD:{price:1200}},purchasedAt:'2026-10-01T12:20:00Z'},
      {uuid:'f2',messageUuid:'m6',mediaType:'video',pricing:{USD:{price:1500}},amountPaid:{USD:{price:1200}},purchasedAt:'2026-10-01T12:20:00Z'},
      {uuid:'f3',messageUuid:'m11',mediaType:'image',pricing:{USD:{price:900}},amountPaid:null,purchasedAt:null},
    ],nextCursor:null});
    if(String(url).includes('/v1/chats/fan-1/messages'))return Response.json({data:[
      {uuid:'m1',sentAt:'2026-10-01T10:00:00Z',sender:{uuid:'fan-1'},text:'hey gorgeous'},
      {uuid:'m2',sentAt:'2026-10-01T10:01:00Z',sender:{uuid:'her'},text:'hey Brandon 😏'},
      {uuid:'m3',sentAt:'2026-10-01T10:05:00Z',sender:{uuid:'fan-1'},text:'show me something'},
      {uuid:'m4',sentAt:'2026-10-01T10:06:00Z',sender:{uuid:'her'},text:'u will earn it ;)'},
      {uuid:'m5',sentAt:'2026-10-01T12:00:00Z',sender:{uuid:'fan-1'},text:'ok ok'},
      {uuid:'m6',sentAt:'2026-10-01T12:01:00Z',sender:{uuid:'her'},text:'just for u',type:'SINGLE_RECIPIENT'},
      {uuid:'m7',sentAt:'2026-10-01T12:30:00Z',sender:{uuid:'fan-1'},text:'wow'},
      {uuid:'m8',sentAt:'2026-10-01T12:31:00Z',sender:{uuid:'her'},text:'hehe glad u liked it'},
      // Substy (a third-party app) wrote this one on her account, and the last is a mass message: context only, never her example.
      {uuid:'m9',sentAt:'2026-10-02T09:00:00Z',sender:{uuid:'her'},text:'heyyy u up? i was just thinking about u',appUuid:'substy-app'},
      {uuid:'m10',sentAt:'2026-10-02T09:30:00Z',sender:{uuid:'fan-1'},text:'morning'},
      {uuid:'m11',sentAt:'2026-10-03T09:00:00Z',sender:{uuid:'her'},text:'new set on my wall',type:'BROADCAST'},
      {uuid:'m12',sentAt:'2026-10-03T09:05:00Z',sender:{uuid:'fan-1'},text:'',type:'LOCKED_MESSAGE_UNLOCKED'},
      {uuid:'m13',sentAt:'2026-10-04T09:00:00Z',sender:{uuid:'her'},text:'heyy how was ur weekend',type:'CHAT_TEXT_GENERATION'},
    ]});
    return new Response('{}',{status:404});
  }) as unknown as typeof fetch;
  const dir=mkdtempSync(join(tmpdir(),'fanvue-')),store=new Store(':memory:');
  const {app}=await createApplication(store,{transport,chatsDir:dir});await app.ready();
  try{
    const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
    const req=(method:string,url:string,payload?:any,signedIn=true)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',...(signedIn?{cookie,'x-holeai-csrf':csrf}:{})},...(payload===undefined?{}:{payload})});
    assert.deepEqual((await req('GET','/api/fanvue/accounts')).json().accounts,[{slot:'1',connected:false}]);
    const go=await req('GET','/api/fanvue/connect/1');assert.equal(go.statusCode,302);
    const url=new URL(go.headers.location as string);assert.equal(url.origin+url.pathname,'https://auth.fanvue.com/oauth2/auth');
    assert.equal(url.searchParams.get('code_challenge_method'),'S256');assert.match(url.searchParams.get('scope')??'',/read:chat/);assert.doesNotMatch(url.searchParams.get('scope')??'',/write/,'read-only');
    // Fanvue sends the browser back: no session cookie on this call, the state is what guards it.
    assert.match((await req('GET','/api/fanvue/callback?code=c1&state=forged',undefined,false)).body,/expired/);
    const back=await req('GET',`/api/fanvue/callback?code=c1&state=${url.searchParams.get('state')}`,undefined,false);
    assert.match(back.body,/connected \(read-only\)/);
    assert.match((await req('GET',`/api/fanvue/callback?code=c1&state=${url.searchParams.get('state')}`,undefined,false)).body,/expired/,'single use');
    assert.equal((await req('GET','/api/fanvue/accounts')).json().accounts[0].connected,true);
    const out=(await req('POST','/api/fanvue/1/export',{})).json();
    assert.equal(out.chats,1);assert.equal(out.paid,2);assert.equal(out.bought,1);assert.ok(out.messageFields.includes('sender'));
    assert.equal(out.herTurns,4,'her own turns only');assert.equal(out.botTurns,3,'Substy, the broadcast and Fanvue\'s AI');
    assert.deepEqual(out.probe.media,{items:2,priced:2,bought:1},'by message');assert.equal(out.probe.botMessages,3);assert.equal(out.probe.apps,1);assert.deepEqual(out.probe.prices,{min:9,median:15,max:15});
    assert.equal(tokenCalls,2,'one sign-in, one refresh after the 401');
    const saved=readFileSync(join(dir,'fanvue-1','stacked.json'),'utf8');
    const exported=JSON.parse(saved).chats[0].turns;assert.equal(exported.filter((t:any)=>t.bot).length,3);assert.ok(!JSON.stringify(exported).includes('LOCKED'),'events are not chat text');
    assert.deepEqual(exported.find((t:any)=>t.sell)?.sell,[{ppv:{price:15,sold:true,paid:12}}],'listed $15, he paid $12');assert.ok(exported.some((t:any)=>t.bot&&/u up/.test(t.bubbles[0])));
    assert.ok(!saved.includes('Brandon'),'names out');assert.match(saved,/\[PPV \$15\]/);assert.match(saved,/"sold":true/);
    // It imports like her Stacked chats.
    const owner:Creator={id:'fv',name:'Scarlett',platform:'Local',revision:1,config:{...INITIAL_CONFIG}};store.put('creator',owner.id,owner,owner.id);
    const imp=(await req('POST','/api/creators/fv/chats/import',{folder:'fanvue-1'})).json();assert.equal(imp.chats,1);
  }finally{await app.close();store.close();rmSync(dir,{recursive:true,force:true});delete process.env.FANVUE_1_CLIENT_ID;delete process.env.FANVUE_1_CLIENT_SECRET;}
});
