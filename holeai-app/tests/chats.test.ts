// Her real chats (Telegram exports, server/chats.ts): parsed into turns, names and contact details out, and the routes show
// counts only, never the text.
import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdirSync,mkdtempSync,rmSync,writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {anonymize,herSender,normalizeText,parseTelegram,sendersOf,TURN_GAP_MS,type TelegramExport,type TelegramMessage} from '../server/chats.ts';
import {INITIAL_CONFIG,type Creator} from '../shared/types.ts';

let n=0;
const t0=1_700_000_000;
const m=(from:'her'|'him',text:TelegramMessage['text'],at:number,extra:Partial<TelegramMessage>={}):TelegramMessage=>({id:++n,type:'message',date_unixtime:String(t0+at),
  from:from==='her'?'Scarlett Rose':'Brandon Stone',from_id:from==='her'?'user1':'user2',text,...extra});
const exported=():TelegramExport=>(n=0,{name:'B',type:'personal_chat',id:42,messages:[
  m('him','Hi baby',0),m('him','Busy day',5),
  m('her','hey brandon',60),m('her','how was the training',70),
  m('him',['call me ',{type:'phone',text:'+1 555 123 4567'},' or ',{type:'link',text:'https://x.co'}],120),
  m('him','',130,{photo:'photos/1.jpg'}),
  m('her','',200,{media_type:'sticker',sticker_emoji:'😂'}),
  m('her','damn thats late',210,{reply_to_message_id:2}),
  m('him','next day',210+TURN_GAP_MS/1000+60),
  m('him','still him',210+TURN_GAP_MS/1000+90),
  {id:++n,type:'service',date_unixtime:String(t0+999999)} as TelegramMessage,
]});

test('the two senders, and which one is her (by id, by part of her name, or by her creator name)',()=>{
  const json=exported();
  assert.deepEqual(sendersOf(json).map(s=>[s.id,s.messages]),[['user2',6],['user1',4]]);
  assert.equal(herSender(json,'user1')?.id,'user1');
  assert.equal(herSender(json,'scarlett')?.id,'user1');
  assert.equal(herSender(json,undefined,'Scarlett')?.id,'user1');
  assert.equal(herSender(json),undefined,'not guessed when nothing says which');
});

test('text parts are joined; links, emails and phone numbers become [link]; names become {name} and {her}',()=>{
  assert.equal(normalizeText(['a ',{type:'bold',text:'b'},{type:'text_link',text:'here'}]),'a b[link]');
  assert.equal(anonymize('hey Brandon, its Scarlett. @brandon99 mail me x@y.com call 555 123 4567 see www.site.com',{fan:['Brandon Stone'],her:['Scarlett Rose']}),
    'hey {name}, its {her}. [link] mail me [link] call [link] see [link]');
});

test('consecutive messages from one sender are one turn; media, stickers and quote replies are kept; a long gap starts a new turn',()=>{
  const chat=parseTelegram(exported(),herSender(exported(),'user1')!);
  assert.deepEqual(chat.turns.map(t=>[t.who,t.bubbles.length]),[['him',2],['her',2],['him',2],['her',2],['him',2]]);
  assert.deepEqual(chat.turns[1].bubbles,['hey {name}','how was the training']);
  assert.deepEqual(chat.turns[2].bubbles,['call me [link] or [link]','[photo]']);assert.deepEqual(chat.turns[2].media,['photo']);
  assert.deepEqual(chat.turns[3].bubbles,['😂','damn thats late']);assert.equal(chat.turns[3].replyTo,'Busy day');
  assert.ok((chat.turns[4].gap??0)>=TURN_GAP_MS,'the next day is its own turn');
  // The turns only: the chat's random id and import time could contain "555" by chance (a 1-2% flake in the full run).
  assert.ok(!JSON.stringify(chat.turns).includes('Brandon')&&!JSON.stringify(chat.turns).includes('555'),'no names, no numbers');
});

test('routes: list export folders with their senders, import by folder, and never return message text',async()=>{
  const dir=mkdtempSync(join(tmpdir(),'chats-')),store=new Store(':memory:');
  mkdirSync(join(dir,'scarlett'));writeFileSync(join(dir,'scarlett','result.json'),JSON.stringify(exported()));
  const {app}=await createApplication(store,{chatsDir:dir});await app.ready();
  try{
    const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
    const req=(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
    const owner:Creator={id:'chat-owner',name:'Scarlett',platform:'Local',revision:1,config:{...INITIAL_CONFIG}};store.put('creator',owner.id,owner,owner.id);
    const list=(await req('GET','/api/creators/chat-owner/chats')).json();
    assert.equal(list.folders[0].folder,'scarlett');assert.equal(list.folders[0].senders.length,2);
    const imported=await req('POST','/api/creators/chat-owner/chats/import',{folder:'scarlett'});
    assert.equal(imported.statusCode,200);assert.equal(imported.json().herTurns,2);
    const after=(await req('GET','/api/creators/chat-owner/chats')).body;
    for(const text of ['how was the training','damn thats late','Busy day'])assert.ok(!after.includes(text)&&!imported.body.includes(text),'counts only');
    assert.equal((await req('POST','/api/creators/chat-owner/chats/import',{folder:'../etc'})).statusCode>=400,true,'no paths outside the chats folder');
    assert.equal((await req('DELETE',`/api/creators/chat-owner/chats/${imported.json().id}`)).statusCode,200);
    assert.equal((await req('GET','/api/creators/chat-owner/chats')).json().imports.length,0);
  }finally{await app.close();store.close();rmSync(dir,{recursive:true,force:true});}
});
