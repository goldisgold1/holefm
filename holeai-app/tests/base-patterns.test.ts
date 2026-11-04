// The playbook as numbers only (dev list, "Base + voice", 2026-10-13): a new creator workspace texts at the owner's measured
// rhythm until it has enough lines of its own, and never gets the owner's words.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {herStyle,patternsFrom,savePatterns} from '../server/base.ts';
import {textingProfile} from '../server/texting.ts';

const herLines=Array.from({length:80},(_,i)=>i%5===0?`hehe ur so sweet babe 😘 ${i}`:i%3===0?'wyd rn?':`lmaooo stoppp thats so cute ${i}`);
const main=()=>{const s=new Store(':memory:');
  s.put('creator','c-s',{id:'c-s',name:'Scarlett Rose',platform:'Stacked',revision:1,config:{}},'c-s');
  s.put('conversation','v1',{id:'v1',creatorId:'c-s',platform:{kind:'stacked',linkedAt:1},fan:{name:'f'},state:{}},'c-s');
  s.put('chat_import','i1',{id:'i1',importedAt:1,source:'test',turns:herLines.map((b,i)=>({who:'her',at:i,bubbles:[b]}))},'c-s');
  return s;};

test('the base keeps the owner\'s texting rhythm as numbers only, never her words',()=>{
  const p=patternsFrom(main());assert.ok(p,'measured from her 50+ bubbles');
  for(const v of [...Object.values(p!.texting),...Object.values(p!.style)])assert.equal(typeof v,'number');
  assert.ok(!/hehe|babe|lmao|stopp|wyd|😘/.test(JSON.stringify(p)),'no laugh, pet name, shorthand or emoji leaves her workspace');
  assert.equal(patternsFrom(new Store(':memory:')),undefined,'no owner page: no base');
});

test('a new creator with no lines of her own texts at the base\'s rhythm; her own 20+ lines win',()=>{
  const p=patternsFrom(main())!,tenant=new Store(':memory:');savePatterns(tenant,p);
  const fresh=textingProfile(tenant,'c-new',[]);
  assert.equal(fresh.bubbleWords,p.texting.bubbleWords);assert.equal(fresh.lines,p.texting.lines,'the base line count opens the rhythm rules');
  const style=herStyle(tenant,'c-new',[]);
  assert.equal(style.avgWords,p.style.avgWords);assert.equal(style.emojiShare,p.style.emojiShare);
  assert.deepEqual([style.laughs,style.pets,style.slang,style.emojis],[[],[],[],[]],'never her words');
  const own=Array.from({length:25},(_,i)=>`My own line number ${i} with Capital letters and more words here.`);
  const mine=herStyle(tenant,'c-own',own);assert.equal(mine.lines,25);assert.notEqual(mine.avgWords,p.style.avgWords,'her own lines win');
  assert.equal(textingProfile(new Store(':memory:'),'c-x',[]).lines,0,'no base saved: as before');
});
