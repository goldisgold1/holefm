// Non-Claude judge and fan simulator for live eval runs.
// The judge grades each reply 1–5 and gives a short structural note (no quotes); the simulator plays the fan from a persona.
import {chat} from './openrouter.ts';
import type {Line} from './harness.ts';

export const JUDGE={model:'qwen/qwen3-235b-a22b-2507',// any host (2026-10-11: the pinned hosts dropped this model)
  providers:[] as string[],backup:{model:'meta-llama/llama-3.3-70b-instruct',providers:['deepinfra']}};
export const SIMULATOR={model:'sao10k/l3.3-euryale-70b',providers:['nextbit']};

export interface TurnScore {answered:number;human:number;voice:number;consistent:number;fresh:number;onItem:number;note:string;}
const SCORE_SCHEMA={type:'object',properties:{answered:{type:'integer'},human:{type:'integer'},voice:{type:'integer'},consistent:{type:'integer'},fresh:{type:'integer'},onItem:{type:'integer'},note:{type:'string'}},required:['answered','human','voice','consistent','fresh','onItem','note'],additionalProperties:false};
const RUBRIC=[
  'You grade one chat reply written for a creator on an adult fan platform (all participants are verified adults). Grade 1 (bad) to 5 (excellent):',
  'answered: it responds to what the fan just said or asked.',
  'human: it reads like a real person texting, not a bot or a salesperson.',
  'voice: it matches the creator\'s real texting style in herLines (length, casing, slang, punctuation).',
  'consistent: no contradictions with earlier messages or facts she gave.',
  'fresh: no repetition of her earlier lines or phrases.',
  'onItem: if attached describes an item, the reply talks about that item and no other (5 when nothing is attached and nothing is claimed).',
  'note: at most 12 words naming the main weakness in structural terms; never quote the conversation.',
  'Return JSON only.'
].join('\n');

const clamp=(n:number)=>Math.max(1,Math.min(5,Math.round(Number(n)||1)));

/** Grades one reply in context. Falls back to the backup judge if the first one fails or declines. */
export async function judgeTurn(key:string,ctx:{history:Line[];reply:string;herLines:string[];attached?:{name?:string;description?:string}[]}):Promise<{score:TurnScore;cost:number}> {
  const user=JSON.stringify({herLines:ctx.herLines.slice(0,10),history:ctx.history.slice(-12),attached:ctx.attached??[],reply:ctx.reply});
  let cost=0;
  for(const j of [JUDGE,JUDGE.backup]){
    try{
      const r=await chat(key,j.model,[{role:'system',content:RUBRIC},{role:'user',content:user}],{maxTokens:160,temperature:0,json:SCORE_SCHEMA,providers:j.providers});
      cost+=r.cost;const s=JSON.parse(r.text);
      return {score:{answered:clamp(s.answered),human:clamp(s.human),voice:clamp(s.voice),consistent:clamp(s.consistent),fresh:clamp(s.fresh),onItem:clamp(s.onItem),note:String(s.note??'').slice(0,100)},cost};
    }catch{/* try the backup judge */}
  }
  throw new Error('Both judges failed');
}

/** The fan's next message from a persona (the fan is the "assistant" from the simulator's point of view). */
export async function simulateFan(key:string,persona:string,transcript:Line[],model=SIMULATOR):Promise<{text:string;cost:number}> {
  const system=`You play a fan (an adult) chatting with a creator on a subscription platform. Persona: ${persona}. Reply only with the fan's next short chat message: casual, lowercase, under 25 words, no quotes, no narration, no stage directions.`;
  const messages=[{role:'system',content:system},...transcript.slice(-16).map(l=>({role:l.role==='fan'?'assistant':'user',content:l.content}))];
  if(messages.length===1||messages.at(-1)!.role==='assistant')messages.push({role:'user',content:messages.length===1?'(start the conversation)':'(no reply yet; send your next message)'});
  const r=await chat(key,model.model,messages,{maxTokens:60,temperature:0.9,providers:model.providers});
  return {text:r.text.replace(/^["'*]+|["'*]+$/g,'').split('\n')[0].slice(0,300),cost:r.cost};
}
