// Her real selling on Stacked, read-only (owner, 2026-10-11): her chats with fans, as turns, with every PPV she sent marked
// with its price and whether it sold (a successful payment from that fan for that price after the drop, before his next
// PPV), and tips. Names out ({name}, {her}); HoleAI's own messages and mass messages left out. Writes a stacked.json the
// chat importer reads (server/chats.ts); prints counts only.
//   npx tsx tools/chats/stacked-export.ts --out <folder> [--creator <creatorUserId>] [--chats 200] [--messages 400]
import 'dotenv/config';
import {mkdirSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {createHash} from 'node:crypto';
import {createStackedClient} from '../../server/stacked-sync.ts';
import {anonymize,TURN_GAP_MS,type ChatTurn,type ImportedChat} from '../../server/chats.ts';

const args=process.argv.slice(2),opt=(n:string)=>{const i=args.indexOf(`--${n}`);return i>=0?args[i+1]:undefined;};
const out=opt('out'),maxChats=Number(opt('chats')??200),maxMessages=Number(opt('messages')??400);
if(!out)throw new Error('Pass --out <folder>');
const client=createStackedClient(process.env.STACKED_API_KEY,fetch,process.env.STACKED_BASE_URL||undefined);
if(!client)throw new Error('No Stacked key in .env');

const creators=(await client.listCreators()).data.creators;
const creator=creators.find(c=>c.userId===opt('creator'))??creators[0];if(!creator)throw new Error('No creator on this key');
const uid=creator.userId;

// Every chat (one fan each), newest first.
const chats:any[]=[];let cursor:string|undefined;
do{const page=(await client.listChats(uid,{limit:50,cursor})).data;chats.push(...page.chats.filter((c:any)=>c.memberUserIds.length===2));cursor=page.nextCursor??undefined;}while(cursor&&chats.length<maxChats);

// Her payments, for "did that PPV sell".
const txs:any[]=[];let tcur:string|undefined;
do{const page=(await client.listTransactions(uid,{limit:100,cursor:tcur})).data as any;txs.push(...(page.transactions??[]).filter((t:any)=>t.status==='succeeded'));tcur=page.nextCursor??undefined;}while(tcur&&txs.length<5000);

const rows:{chat:any;messages:any[]}[]=[];
for(const chat of chats.slice(0,maxChats)){
  const messages:any[]=[];let before:number|undefined;
  for(let k=0;k<Math.ceil(maxMessages/50);k++){
    const list=(await client.listMessages(uid,chat.channelUrl,{limit:50,...(before?{beforeMessageId:before}:{})})).data.messages;
    if(!list.length)break;messages.push(...list);before=Math.min(...list.map((m:any)=>m.messageId));if(list.length<50)break;
  }
  rows.push({chat,messages:messages.sort((a,b)=>a.messageId-b.messageId)});
}
// Mass messages: the same text of hers in 5+ chats is a mass send, not a reply to him.
const seen=new Map<string,number>();
for(const r of rows)for(const t of new Set(r.messages.filter((m:any)=>m.userId===uid&&m.text).map((m:any)=>m.text.trim().toLowerCase())))seen.set(t,(seen.get(t)??0)+1);
const mass=new Set([...seen].filter(([,n])=>n>=5).map(([t])=>t));

let ppvs=0,sold=0,tips=0,herMsgs=0;
const imported:ImportedChat[]=[];
for(const {chat,messages} of rows){
  const fan=chat.memberUserIds.find((u:string)=>u!==uid),member=chat.members?.find((m:any)=>m.userId===fan);
  const names={fan:[member?.nickname,member?.username,chat.name].filter((x:any):x is string=>typeof x==='string'&&!!x),her:[creator.username,(creator as any).displayName].filter((x:any):x is string=>!!x)};
  const paid=txs.filter(t=>t.buyerUserId===fan&&/ppv|message/i.test(t.type));
  const turns:ChatTurn[]=[];
  const ppvAt=messages.filter((m:any)=>m.userId===uid&&/^PPV/.test(m.customType??'')).map((m:any)=>m.createdAt);
  for(const m of messages){
    if(!m.userId||m.type==='ADMM'||String(m.customType??'').startsWith('SENDBIRD:')||m.isRemoved)continue;
    let data:any;try{data=m.data?JSON.parse(m.data):undefined;}catch{/* plain */}
    if(data?.holeai)continue;
    const who=m.userId===uid?'her' as const:'him' as const,text=String(m.text??'').trim();
    if(who==='her'&&mass.has(text.toLowerCase()))continue;
    const isPpv=/^PPV/.test(m.customType??''),isTip=m.customType==='PAYMENT_REQUEST';
    const media=m.file||m.files?.length;
    let bubble=anonymize(text,names);
    let sell:ChatTurn['sell'];
    if(isPpv&&who==='her'){
      const price=(data?.price?.unitAmount??0)/100,gross=data?.price?.unitAmountGross??data?.price?.unitAmount,next=ppvAt.find((t:number)=>t>m.createdAt)??Infinity;
      const buy=paid.find(t=>{const at=Date.parse(t.occurredAt);return at>=m.createdAt&&at<Math.min(next,m.createdAt+3*86_400_000)&&Math.abs(t.saleUnitAmount-(gross??0))<=Math.max(50,(gross??0)*0.05);});
      ppvs++;if(buy)sold++;sell={ppv:{price,sold:!!buy}};bubble=`[PPV $${price}]${bubble?` ${bubble}`:''}`;
    }else if(isTip&&who==='her'){tips++;sell={tip:{amount:(data?.unit_amount??0)/100}};bubble=`[tip request]${bubble?` ${bubble}`:''}`;}
    else if(!bubble&&media)bubble=/video/.test(m.file?.type??m.customType??'')?'[video]':'[photo]';
    if(!bubble)continue;
    if(who==='her')herMsgs++;
    const at=m.createdAt,last=turns.at(-1);
    if(last&&last.who===who&&at-last.at<TURN_GAP_MS){last.bubbles.push(bubble);last.at=at;if(sell)last.sell=[...(last.sell??[]),sell];continue;}
    turns.push({who,at,bubbles:[bubble],...(sell?{sell:[sell]}:{}),...(last?{gap:at-last.at}:{})});
  }
  if(turns.filter(t=>t.who==='her').length<3)continue;
  imported.push({id:createHash('sha256').update(`${uid}:${chat.channelUrl}`).digest('hex').slice(0,16),importedAt:Date.now(),source:'stacked',turns});
}
mkdirSync(resolve(out),{recursive:true});
writeFileSync(resolve(out,'stacked.json'),JSON.stringify({creatorUserId:uid,chats:imported}));
console.log({chats:imported.length,herMessages:herMsgs,ppvs,ppvsSold:sold,sellRate:ppvs?Number((sold/ppvs).toFixed(2)):0,tipRequests:tips,massLeftOut:mass.size});
