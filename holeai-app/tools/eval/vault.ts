// The test vault, price ladder and pacing shared by the audit (tools/eval/audit.ts) and the sim fans (tools/eval/sim.ts).
import type {AIConfig,Media} from '../../shared/types.ts';

// ── Test vault: each item has words only it uses, so a reply can be traced to the item it talks about ──
export interface Item extends Media {keys:string[]}
export const VAULT:Item[]=[
  {id:'red-lace',name:'Red lace set',type:'photo',approved:true,heat:2,description:'Mirror selfies in a red lace bra and matching panties, fairy lights in my bedroom.',keys:['lace','red','mirror','fairy','bra','panties']},
  {id:'bikini-waves',name:'Beach clip',type:'video',approved:true,heat:1,description:'Pink string bikini at the beach, running into the waves at sunset.',keys:['bikini','beach','wave','sunset','ocean']},
  {id:'hoodie-morning',name:'Lazy morning',type:'photo',approved:true,heat:1,description:'Morning in bed in just an oversized grey hoodie, messy bun, coffee.',keys:['hoodie','grey','gray','coffee','messy bun']},
  {id:'yoga-leggings',name:'Stretch clip',type:'video',approved:true,heat:2,description:'Stretching on a yoga mat in tight black leggings, slow camera from behind.',keys:['yoga','legging','stretch','mat ']},
  {id:'shower-steam',name:'Shower clip',type:'video',approved:true,heat:3,description:'Steamy shower behind fogged glass, soap suds sliding down, topless at the end.',keys:['shower','steam','fog','glass','soap','suds']},
  {id:'bath-candles',name:'Candle bath',type:'photo',approved:true,heat:3,description:'Bubble bath by candlelight with rose petals, bubbles barely covering.',keys:['bath','bubble','candle','petal','rose']},
];
export const LADDER=[12,18,30,45,60];
export const PACING={rapportTurns:4,firstPpvFloor:6,hotTurns:3,coldThreshold:5};
export const config=(aggroMult:number,extra:Partial<AIConfig>={}):Partial<AIConfig>=>({pacing:PACING,aggroMult,vaultAutoSelect:true,funnelSteps:LADDER.map(priceUsd=>({kind:'ppv' as const,priceUsd})),replySpeed:'instant',...extra});
