// Prompt audit ($0, offline; 2026-10-12): the writer's "This moment" section at key selling moments, to look for instructions that
// contradict each other (two guides that disagree read as a confused bot). Fictional fan text and items only.
//   npx tsx tools/eval/prompt-audit.ts
import {writerSystem,styleProfile} from '../../server/writer.ts';
import {replayBrain} from '../../server/brain.ts';
import {INITIAL_CONFIG,type Decision,type Message,type Media} from '../../shared/types.ts';
const msg=(content:string):Message=>({id:'m',conversationId:'c',role:'fan',content,at:1,status:'received'});
const red:Media={id:'red',name:'Red dress',type:'photo',approved:true,heat:1,description:'Red satin dress by the door.'};
const strip:Media={id:'strip',name:'Red strip',type:'video',approved:true,heat:2,description:'A slow strip out of the red dress on the bed.'};
const moments:[string,Decision,string,Record<string,unknown>?][]=[
  ['freebie',{stage:'tease',beat:'build',reasons:[],freebie:{leadsTo:['strip']},offer:{price:0,media:[red],origin:'freebie'}},'ur cute'],
  ['build-up after freebie',{stage:'tease',beat:'build',reasons:[],buildFrom:'Red dress: Red satin dress by the door.',upcoming:{media:[strip]}},'damn u look good'],
  ['paired drop',{stage:'offer',beat:'drop',reasons:[],offer:{price:20,media:[strip],ladderIndex:0,pairOf:'Red dress: Red satin dress by the door.'}},'mmm show me more'],
  ['thank-you',{stage:'heated',beat:'payoff',reasons:[]},'omg ur so hot',{justUnlocked:[strip]}],
  ['wrap-up',{stage:'backoff',beat:'aftercare',reasons:[],windDown:true,notBuying:{letGo:3,cap:2,stopped:true,why:'',tier:'regular',style:'neutral'}},'haha ok'],
  ['payment problem',{stage:'quiet',beat:'reassure',reasons:[],scenario:'payment'},'it wont load'],
  ['free pic ask + drop',{stage:'offer',beat:'drop',reasons:[],scenario:'freebie',offer:{price:20,media:[strip],ladderIndex:0}},'send me a free pic first'],
];
for(const [name,decision,fan,extra] of moments){
  const sys=writerSystem({creatorName:'Alex',config:INITIAL_CONFIG,decision,brain:replayBrain([msg(fan)]),fanAddress:'babe',facts:[],profile:styleProfile([]),examples:[],playbook:{},catalogPreview:[],fanText:fan,...(extra??{})} as any);
  const moment=sys.split('## This moment')[1]?.split('## Hard rules')[0]??'';
  console.log(`\n===== ${name} =====\n${moment.trim().split('\n').map(l=>'- '+l.slice(0,330)).join('\n')}`);
}
