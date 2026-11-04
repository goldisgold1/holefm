// Her surface texture (texture audit 2026-10-12): commas in 5% of her bubbles (the bot's 25%), a word or three on its own in 26%
// (the bot's 6%), and her style measured from her real chats, not her voice lines. Deterministic, no model.
import test from 'node:test';
import assert from 'node:assert/strict';
import {humanize,measureTexting} from '../server/texting.ts';

const lines=[...Array(40)].map((_,k)=>k%4===0?'lol':k%5===0?'omg ok, fine':'ur so funny i cant even with u today');
const p={...measureTexting(lines),bubbleWords:9};

test('her texture is measured from her lines: commas, tiny bubbles, emoji',()=>{
  const m=measureTexting(['lol','omg stop','i cant believe u did that','haha ok, fine 😂']);
  assert.equal(m.shortShare,0.5);assert.equal(m.commaShare,0.25);assert.equal(m.emojiShare,0.25);
});

test('commas go at her rate, and a reply opening with "omg" sends it as its own bubble',()=>{
  let commasLeft=0,splits=0;
  for(let s=0;s<200;s++){
    const {bubbles}=humanize(['omg wait, u really did that for me'],{...p,commaShare:0.05,shortShare:0.26},{seed:`s${s}`});
    if(bubbles.join(' ').includes(','))commasLeft++;
    if(bubbles[0]==='omg')splits++;
  }
  assert.ok(commasLeft<=25,`commas kept about her rate (${commasLeft}/200)`);
  assert.ok(splits>=60&&splits<=140,`"omg" on its own about half the time (${splits}/200)`);
});

test('numbers keep their commas, and a PPV caption bubble is never touched',()=>{
  const {bubbles}=humanize(['spent 1,000 on it lol','omg, the caption, stays'],{...p,commaShare:0,shortShare:0},{seed:'x',protectLast:true});
  assert.equal(bubbles[0],'spent 1,000 on it lol');assert.equal(bubbles.at(-1),'omg, the caption, stays');
});
