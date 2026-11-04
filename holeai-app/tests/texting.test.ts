import test from 'node:test';
import assert from 'node:assert/strict';

// Owner 2026-10-13 ("add a code for capitalize, dont rely on the bot"): her bubbles start with a capital about a third of the time;
// the code does it at her measured rate, the same way for the same reply.
test('capitals by code at her measured rate',async()=>{
  const {measureTexting,humanize}=await import('../server/texting.ts');
  const lines=[...Array(70)].map((_,k)=>k%3===0?`Hey that sounds fun ${k}`:`lol that sounds fun ${k}`);
  const p=measureTexting(lines);assert.ok(Math.abs((p.capShare??0)-0.34)<0.05,String(p.capShare));
  let caps=0,n=0;for(let s=0;s<300;s++){const out=humanize(['omg stop ur so funny','what kinda games u play'],p,{seed:`s${s}`}).bubbles;for(const b of out){n++;if(/^[A-Z]/.test(b))caps++;}}
  assert.ok(Math.abs(caps/n-0.34)<0.08,`about a third (${caps/n})`);
  const a=humanize(['omg stop ur so funny'],p,{seed:'same'}).bubbles,b=humanize(['omg stop ur so funny'],p,{seed:'same'}).bubbles;assert.deepEqual(a,b,'stable for a reply');
});
