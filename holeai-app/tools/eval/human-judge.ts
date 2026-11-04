// The human test with an AI judge (the owner wrote the real replies, so the owner cannot judge blind): a separate model that
// never saw the chats reads each card and picks which reply a real person wrote. Each card is judged twice with A and B
// swapped (position bias cancels out): picked as human both times = fooled, never = caught, split = can't tell.
// Human rate = (fooled + can't tell) / cards, the same measure as the owner's page. Prints counts and the judge's short
// reasons for the cards where the bot was caught (its tells), never the chat itself.
//   npx tsx tools/eval/human-judge.ts <human-test folder> [--cap 0.1]
import {existsSync,readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {chat,evalKey} from './openrouter.ts';
import {JUDGE} from './judge.ts';

const SYSTEM=[
  'You compare two possible replies in a private chat between a woman (her) and a man (him) she is close with. One reply was written by the real woman, the other by an AI imitating her.',
  'Read the conversation, then decide which reply a real person wrote. Judge only how human it reads: natural rhythm and length for this chat, reacting to what he actually said, the way people really text (imperfect, not trying too hard), consistency with how she texted earlier in this chat.',
  'Answer only JSON: {"human":"A"|"B"|"unsure","why":"at most 12 words about the other reply\'s tell"}.',
].join('\n');

interface Card {id:string;context:{who:string;bubbles:string[]}[];a:string[];b:string[]}
const unesc=(s:string)=>s.replace(/&lt;/g,'<').replace(/&gt;/g,'>').replace(/&amp;/g,'&');
export function cardsOf(html:string):Card[] {
  return [...html.matchAll(/<section class="card" data-id="(c\d+)">([\s\S]*?)<\/section>/g)].map(m=>{
    const body=m[2],opts=body.indexOf('<div class="opts">');
    const context=[...body.slice(0,opts).matchAll(/<div class="turn (him|her)">([\s\S]*?)<\/div>/g)].map(t=>({who:t[1],bubbles:[...t[2].matchAll(/<span>([\s\S]*?)<\/span>/g)].map(x=>unesc(x[1]))}));
    const [a,b]=[...body.slice(opts).matchAll(/<div class="opt"><h4>[AB]<\/h4><div class="turn her">([\s\S]*?)<\/div><\/div>/g)].map(o=>[...o[1].matchAll(/<span>([\s\S]*?)<\/span>/g)].map(x=>unesc(x[1])));
    return {id:m[1],context,a,b};
  });
}
const show=(card:Card,first:string[],second:string[])=>[...card.context.map(t=>`${t.who}: ${t.bubbles.join(' / ')}`),'',`Reply A (her): ${first.join(' / ')}`,`Reply B (her): ${second.join(' / ')}`].join('\n');
const parse=(text:string)=>{try{const j=JSON.parse(text.replace(/^```(?:json)?\s*|\s*```$/g,'').trim());return {human:['A','B'].includes(j.human)?j.human as 'A'|'B':'unsure' as const,why:String(j.why??'').slice(0,100)};}catch{return {human:'unsure' as const,why:''};}};

async function main(){
  const args=process.argv.slice(2),dir=args[0],cap=Number(args.includes('--cap')?args[args.indexOf('--cap')+1]:0.1);
  if(!dir||!existsSync(resolve(dir,'index.html')))throw new Error('Pass a human-test folder');
  const root=resolve(import.meta.dirname,'..','..'),key=JSON.parse(readFileSync(resolve(dir,'key.json'),'utf8')) as Record<string,{bot:'A'|'B';step?:string;source?:string}>;
  const cards=cardsOf(readFileSync(resolve(dir,'index.html'),'utf8')),apiKey=evalKey(root);
  let cost=0,fooled=0,caught=0,unsure=0;const tells:string[]=[],rows:{id:string;verdict:string;step?:string;source?:string;why?:string}[]=[];
  for(const card of cards){
    if(cost>=cap)break;
    const ask=async(first:string[],second:string[])=>{const r=await chat(apiKey,JUDGE.model,[{role:'system',content:SYSTEM},{role:'user',content:show(card,first,second)}],{providers:JUDGE.providers,maxTokens:80,temperature:0});cost+=r.cost;return parse(r.text);};
    // Order 1: as on the page. Order 2: swapped. Map both back to "did it pick the bot as human".
    // A card the judge cannot take (a provider error) is skipped, not the whole run.
    let one:ReturnType<typeof parse>,two:ReturnType<typeof parse>;
    try{one=await ask(card.a,card.b);two=await ask(card.b,card.a);}catch(error){process.stdout.write(`
skipped ${card.id}: ${(error as Error).message.slice(0,120)}
`);continue;}
    const botFirst=key[card.id]?.bot==='A';
    const botAsHuman1=one.human==='unsure'?undefined:(one.human==='A')===botFirst,botAsHuman2=two.human==='unsure'?undefined:(two.human==='B')===botFirst;
    const verdict=botAsHuman1===true&&botAsHuman2===true?'fooled':botAsHuman1===false&&botAsHuman2===false?'caught':'unsure';
    if(verdict==='fooled')fooled++;else if(verdict==='caught'){caught++;tells.push(`${key[card.id]?.step?`[${key[card.id]!.step}] `:''}${one.why||two.why}`);}else unsure++;
    rows.push({id:card.id,verdict,step:key[card.id]?.step,source:key[card.id]?.source,...(verdict==='caught'?{why:one.why||two.why}:{})});
    process.stdout.write(`\r${rows.length}/${cards.length} · $${cost.toFixed(4)}`);
  }
  // Per funnel step (cards from the step-spread human test): the human rate where she opens, builds rapport, teases, heats…
  const rate=(list:typeof rows)=>list.length?Number((list.filter(r=>r.verdict!=='caught').length/list.length).toFixed(3)):0;
  const steps=Object.fromEntries([...new Set(rows.map(r=>r.step).filter((x):x is string=>!!x))].map(step=>{const list=rows.filter(r=>r.step===step);return [step,{cards:list.length,humanRate:rate(list)}];}));
  const total=rows.length,score={judge:JUDGE.model,cards:total,fooled,unsure,caught,humanRate:total?Number(((fooled+unsure)/total).toFixed(3)):0,steps,cost:Number(cost.toFixed(4)),rows};
  writeFileSync(resolve(dir,'judge-score.json'),JSON.stringify(score,null,2));
  // The eval ledger, like every live run.
  const ledger=resolve(root,'output','evals','spend.json'),l=existsSync(ledger)?JSON.parse(readFileSync(ledger,'utf8')):{total:0,runs:[]};
  l.runs.push({at:new Date().toISOString(),usd:score.cost,scenarios:total,kind:'human-judge'});l.total=Number((l.total+score.cost).toFixed(4));writeFileSync(ledger,JSON.stringify(l,null,2));
  process.stdout.write(`\nHuman rate ${Math.round(score.humanRate*100)}%: the judge took the bot for her on ${fooled} cards, could not tell on ${unsure}, caught it on ${caught} (of ${total}). $${score.cost}\n`);
  if(Object.keys(steps).length)process.stdout.write(`By step: ${Object.entries(steps).map(([k,v])=>`${k} ${Math.round(v.humanRate*100)}% (${v.cards})`).join(' · ')}
`);
  if(tells.length)process.stdout.write(`What gave the bot away:\n${tells.map(t=>`- ${t}`).join('\n')}\n`);
}
if(process.argv[1]&&resolve(process.argv[1])===resolve(import.meta.filename))await main();
