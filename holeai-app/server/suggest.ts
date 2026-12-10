// Reply suggestions while a person chats (owner 2026-10-13: "generates suggestions that behave sort of like the chatbot but dont
// send them... show up as lines above the chatbox so we could click if we are lazy"). One writer-model call reads the chat, her
// persona and facts, the funnel stage and the team note, and returns 3 one-line replies in her style. Nothing is sent: a person
// taps one into the message box, edits it if they like, and sends it themselves.
import {randomUUID} from 'node:crypto';
import {modelExtras} from './model-stack.ts';// V4 models: reasoning off (2026-11-29)
import type {Engine} from './engine.ts';
import {STAGE_LABELS,type Message} from '../shared/types.ts';
import {herStyleLines} from './texting.ts';
import {applyStyle,herFacts,styleProfile,writerChat,writerPersonality,writerUnseen} from './writer.ts';
import {definePrompt} from './prompts.ts';
import {herStyle} from './base.ts';

const suggestPrompt=definePrompt({id:'suggest.replies',label:'Reply suggestions',group:'Writer',about:'How the suggestions above the message box are written (a person picks one; nothing is sent by itself).'},[
  'Suggest her next message in this chat. A person on her team picks one and sends it, so each must work as her very next message.',
  'Write 3 different options, each one short message (one line, like a single text bubble), in her exact texting style: copy the length, casing, spelling, slang and emoji habits of her lines.',
  'Answer what he just said first. Vary them: for example one warm, one flirty or teasing, one that moves the chat forward with one real question.',
  'Never invent plans, meetups, prices, or media she has not sent. No prices or PPV talk unless the chat is already there.',
].join('\n'));

const line=(m:Message,bought:Set<string>)=>`${m.role==='fan'?'Him':'Her'}: ${m.offer?`[PPV $${m.offer.price}${bought.has(m.id)?', he bought it':''}] `:''}${m.content.replace(/\s+/g,' ').trim().slice(0,400)}`;

export async function suggestReplies(engine:Engine,conversationId:string):Promise<string[]>{
  const conv=engine.conversation(conversationId),creator=engine.creator(conv.creatorId),cfg=creator.config,provider=engine.provider();
  if(!provider.enabled||!provider.key||!provider.model)throw new Error('Connect the AI first (Settings → AI connection)');
  const spent=engine.budget();if(spent.daily+0.005>provider.dailyLimit||spent.total+0.005>provider.totalLimit)throw new Error('The AI spending limit is reached');
  const chat=engine.messages(conv.id).filter(m=>m.content?.trim()||m.offer).slice(-30);
  if(!chat.length)throw new Error('No messages yet: suggestions need a chat to answer');
  const bought=new Set((conv.state.offers??[]).filter(o=>o.status==='unlocked').map(o=>o.messageId));
  const lines=herStyleLines(engine.store,conv.creatorId,cfg.voiceExamples),profile=herStyle(engine.store,conv.creatorId,cfg.voiceExamples);
  const sample=[...lines].sort(()=>Math.random()-0.5).slice(0,30);
  const system=[`You write as ${cfg.creatorName||creator.name}, an adult content creator texting a fan on her page.`,
    cfg.bio?`About her: ${cfg.bio.slice(0,1500)}`:'',cfg.personaTone?`Her tone: ${cfg.personaTone.slice(0,300)}`:'',
    writerPersonality(),writerChat(),writerUnseen(),herFacts(cfg.creatorInfo),suggestPrompt()].filter(Boolean).join('\n\n');
  const user=[`Fan: ${conv.fan.nickname||conv.fan.name||'him'}`,`Where the chat is: ${STAGE_LABELS[conv.state.stage]??conv.state.stage}`,
    conv.fan.note?.trim()?`Team note about him: ${conv.fan.note.trim().slice(0,500)}`:'',
    sample.length?`Her lines (style only, never copy):\n${sample.map(l=>`- ${l}`).join('\n')}`:'',
    `The chat (oldest first):\n${chat.map(m=>line(m,bought)).join('\n')}`].filter(Boolean).join('\n\n');
  const result=await engine.ai.run({lane:'reply'},async()=>{
    const r=await engine.transport('https://openrouter.ai/api/v1/chat/completions',{method:'POST',signal:AbortSignal.timeout(60_000),headers:{Authorization:`Bearer ${provider.key}`,'Content-Type':'application/json','X-OpenRouter-Title':'hole.fm'},
      body:JSON.stringify({...modelExtras(provider.model),model:provider.model,max_tokens:400,temperature:0.9,provider:{data_collection:'deny',require_parameters:true,...(provider.providerOnly?.length?{only:provider.providerOnly}:{})},
        response_format:{type:'json_schema',json_schema:{name:'reply_suggestions',strict:true,schema:{type:'object',properties:{suggestions:{type:'array',items:{type:'string'}}},required:['suggestions'],additionalProperties:false}}},
        messages:[{role:'system',content:system},{role:'user',content:user}]})});
    return r.ok?await r.json():undefined;
  });
  if(!result)throw new Error('The AI did not answer: try again');
  const usage=result.usage??{},cost=Number(usage.cost??((usage.prompt_tokens??0)*(provider.inputPrice??0)+(usage.completion_tokens??0)*(provider.outputPrice??0))/1e6)||0;
  engine.store.put('usage',randomUUID(),{cost,createdAt:Date.now(),role:'suggest',model:provider.model},conv.creatorId);
  let raw:unknown=[];try{raw=JSON.parse(String(result.choices?.[0]?.message?.content??'').replace(/^```(?:json)?\s*|\s*```$/g,'')).suggestions;}catch{/* checked below */}
  const recent=chat.filter(m=>m.role!=='fan').slice(-5).map(m=>m.content);
  // Her casing and emoji habits in code, like the chatbot's own replies (the model alone is not reliable at them).
  const out=[...new Set((Array.isArray(raw)?raw:[]).map(s=>applyStyle(String(s).replace(/\s+/g,' ').trim().slice(0,500),profile,recent)).filter(Boolean))].slice(0,3);
  if(!out.length)throw new Error('The AI did not answer: try again');
  return out;
}

const summaryPrompt=definePrompt({id:'suggest.summary',label:'Chat summary',group:'Writer',about:'The "Generate summary" note in a fan\'s Tools panel (for the team; he never sees it).'},[
  'Summarize this chat between a creator and a fan for her team, who are about to chat with him.',
  'Write 2 to 4 short sentences: what he talked about and wants, his mood, what he bought or turned down and at what price, and anything promised or left open.',
  'Then up to 4 short bullet points of things worth remembering about him (name, job, plans, likes). Plain facts only: never invent anything.',
].join('\n'));
export type ChatSummary={text:string;points:string[];window:'24h'|'7d'|'all';at:number;messages:number};
/** The fan's Tools panel → Chat summary (owner 2026-10-13, Fanvue's "Generate summary"): one call, saved on the chat. */
export async function summarizeChat(engine:Engine,conversationId:string,window:ChatSummary['window']):Promise<ChatSummary>{
  const conv=engine.conversation(conversationId),creator=engine.creator(conv.creatorId),provider=engine.provider();
  if(!provider.enabled||!provider.key||!provider.model)throw new Error('Connect the AI first (Settings → AI connection)');
  const spent=engine.budget();if(spent.daily+0.005>provider.dailyLimit||spent.total+0.005>provider.totalLimit)throw new Error('The AI spending limit is reached');
  const from=window==='24h'?Date.now()-86400_000:window==='7d'?Date.now()-7*86400_000:0;
  const chat=engine.messages(conv.id).filter(m=>m.at>=from&&(m.content?.trim()||m.offer)).slice(-150);
  if(!chat.length)throw new Error(window==='all'?'No messages yet':'No messages in that time');
  const bought=new Set((conv.state.offers??[]).filter(o=>o.status==='unlocked').map(o=>o.messageId));
  // The Brain's model when there is one (cheaper); the writer's otherwise.
  const brain=provider.brain?.enabled&&provider.brain.model?provider.brain:undefined,model=brain?.model??provider.model,only=brain?brain.providerOnly:provider.providerOnly;
  const result=await engine.ai.run({lane:'reply'},async()=>{
    const r=await engine.transport('https://openrouter.ai/api/v1/chat/completions',{method:'POST',signal:AbortSignal.timeout(60_000),headers:{Authorization:`Bearer ${provider.key}`,'Content-Type':'application/json','X-OpenRouter-Title':'hole.fm'},
      body:JSON.stringify({model,max_tokens:500,temperature:0.3,provider:{data_collection:'deny',require_parameters:true,...(only?.length?{only}:{})},
        response_format:{type:'json_schema',json_schema:{name:'chat_summary',strict:true,schema:{type:'object',properties:{summary:{type:'string'},points:{type:'array',items:{type:'string'}}},required:['summary','points'],additionalProperties:false}}},
        messages:[{role:'system',content:summaryPrompt()},{role:'user',content:`Creator: ${creator.config.creatorName||creator.name}\nFan: ${conv.fan.nickname||conv.fan.name||'him'}\n\nThe chat (oldest first):\n${chat.map(m=>line(m,bought)).join('\n')}`}]})});
    return r.ok?await r.json():undefined;
  });
  if(!result)throw new Error('The AI did not answer: try again');
  const usage=result.usage??{},price=brain??provider,cost=Number(usage.cost??((usage.prompt_tokens??0)*(price.inputPrice??0)+(usage.completion_tokens??0)*(price.outputPrice??0))/1e6)||0;
  engine.store.put('usage',randomUUID(),{cost,createdAt:Date.now(),role:'summary',model},conv.creatorId);
  let raw:any={};try{raw=JSON.parse(String(result.choices?.[0]?.message?.content??'').replace(/^```(?:json)?\s*|\s*```$/g,''));}catch{/* checked below */}
  const text=String(raw?.summary??'').trim().slice(0,1200);if(!text)throw new Error('The AI did not answer: try again');
  const saved:ChatSummary={text,points:(Array.isArray(raw.points)?raw.points:[]).map((p:unknown)=>String(p).trim().slice(0,200)).filter(Boolean).slice(0,4),window,at:Date.now(),messages:chat.length};
  engine.store.put('chat_summary',conv.id,{...saved,conversationId:conv.id},conv.creatorId);
  return saved;
}
