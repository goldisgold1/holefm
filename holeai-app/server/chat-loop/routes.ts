// Chat loop routes (plan Task 12): Vincent only (HoleAI role 'owner'); everyone else gets 403 on every route. Mounted from push.ts
// beside mountRoutes, because app.ts is hash-pinned by the hole.fm connector.
import {readFileSync} from 'node:fs';
import {resolve} from 'node:path';
import type {FastifyInstance} from 'fastify';
import {z} from 'zod';
import type {Store} from '../store.ts';
import type {Conversation,Message} from '../../shared/types.ts';
import type {LearnTick} from './attribution.ts';
import {users} from '../accounts.ts';
import {weekly,decide,markReviewed,creatorsWithFans} from './weekly.ts';
import {answerPair,importInbox,nextPairs} from './human-score.ts';
import {undoChange} from './changelog.ts';
import {chatLoopCycle,settle} from './cycle.ts';
import {writeSummary} from './summary.ts';
import {answerLabel} from './labels.ts';
import {startDialTrial} from './dial-trials.ts';

const PAGE=resolve(import.meta.dirname,'review.html');
/** The HUD (Self) and the hole.fm dashboard may frame the page; same site, so the session cookie goes with it. */
const FRAME="frame-ancestors 'self' https://self.holeacquisition.com https://dashboard.holeacquisition.com";

export function chatLoopRoutes(store:Store,app:FastifyInstance,me:(req:any)=>{id:string}|undefined){
  const owner=(req:any,reply:any)=>{const u=me(req),role=u?users(store).find(x=>x.id===u.id)?.role:undefined;
    reply.header('Cache-Control','no-store');if(role!=='owner'){reply.code(403).send({error:'Only the owner reviews the chat loop'});return false;}return true;};
  const creatorOf=(q:any)=>{const all=creatorsWithFans(store),id=typeof q?.creator==='string'?q.creator:all[0]?.id;
    if(!id||!all.some(c=>c.id===id))throw new Error('No model with real fans');return id;};
  const after=(creatorId:string)=>{try{writeSummary(store,creatorId,Date.now());}catch{/* summary refreshes on the next cycle */}};

  app.get('/api/chat-loop/review',async(req:any,reply:any)=>{if(!owner(req,reply))return;
    const csp=String(reply.getHeader('Content-Security-Policy')??"default-src 'self'").replace(/frame-ancestors [^;]*/,FRAME);
    return reply.type('text/html').header('Content-Security-Policy',csp.includes('frame-ancestors')?csp:`${csp}; ${FRAME}`).send(readFileSync(PAGE,'utf8'));});
  app.get('/api/chat-loop/weekly',async(req:any,reply:any)=>{if(!owner(req,reply))return;
    try{importInbox(store,Date.now());}catch{/* a bad inbox file never blocks the page */}
    const id=creatorOf(req.query);return {...weekly(store,id,Date.now()),models:creatorsWithFans(store).map(c=>({id:c.id,name:c.name}))};});
  app.get('/api/chat-loop/pairs',async(req:any,reply:any)=>{if(!owner(req,reply))return;
    const n=z.coerce.number().int().min(1).max(50).catch(20).parse(req.query?.n);return {pairs:nextPairs(store,creatorOf(req.query),n)};});
  app.post('/api/chat-loop/pairs/:id',async(req:any,reply:any)=>{if(!owner(req,reply))return;
    const {pick}=z.object({pick:z.enum(['a','b'])}).strict().parse(req.body);const r=answerPair(store,String(req.params.id),pick,Date.now());
    after(String(req.params.id).split(':')[0]);return r;});
  app.post('/api/chat-loop/changes/:id/undo',async(req:any,reply:any)=>{if(!owner(req,reply))return;
    const c=undoChange(store,String(req.params.id),Date.now());after(c.creatorId);return c;});
  app.post('/api/chat-loop/proposals/:id',async(req:any,reply:any)=>{if(!owner(req,reply))return;
    const {approve}=z.object({approve:z.boolean()}).strict().parse(req.body);const p=await decide(store,String(req.params.id),approve,Date.now());after(p.creatorId);return p;});
  app.post('/api/chat-loop/reviewed',async(req:any,reply:any)=>{if(!owner(req,reply))return;
    const {creator}=z.object({creator:z.string().max(120)}).strict().parse(req.body);const id=creatorOf({creator});markReviewed(store,id,Date.now());after(id);return {ok:true};});
  app.get('/api/chat-loop/lost/:conversationId',async(req:any,reply:any)=>{if(!owner(req,reply))return;
    const msgs=store.byConversation<Message>('message',String(req.params.conversationId)).sort((a,b)=>a.at-b.at).slice(-12);
    return {messages:msgs.map(m=>({role:m.role,at:m.at,text:m.content}))};});
  // PKG4 1130: owner-only. A label yes/no; start a dial trial (refuses below its sample, switched off by default).
  app.post('/api/chat-loop/labels/:id',async(req:any,reply:any)=>{if(!owner(req,reply))return;
    const b=z.object({creator:z.string().max(120),conversationId:z.string().max(200),right:z.boolean()}).strict().parse(req.body);const id=creatorOf({creator:b.creator});
    return answerLabel(store,id,String(req.params.id).slice(0,200),b.conversationId,b.right,Date.now());});
  app.post('/api/chat-loop/dial-trials',async(req:any,reply:any)=>{if(!owner(req,reply))return;
    const b=z.object({creator:z.string().max(120),dial:z.string().max(60),fanType:z.string().max(40),value:z.number()}).strict().parse(req.body);
    try{return startDialTrial(store,{creatorId:creatorOf({creator:b.creator}),dial:b.dial,fanType:b.fanType,value:b.value},Date.now());}catch(e){reply.code(409);return {error:(e as Error).message};}});
  app.post('/api/chat-loop/run',async(req:any,reply:any)=>{if(!owner(req,reply))return;const r=chatLoopCycle(store,Date.now());await settle();return r;});
  // FIX1201b (Vincent Dec 1: "i can tick which one get feed into training"): owner-only. Sets or clears "learn from this chat" on a
  // Telegram chat (attribution.learnsFrom); Stacked chats learn by the judged rule, so they refuse it. Kept on the chat with its other
  // settings; no revision or control bump, so a reply being written is never cancelled by it.
  app.put('/api/chat-loop/learn/:conversationId',async(req:any,reply:any)=>{if(!owner(req,reply))return;
    const b=z.object({learn:z.boolean()}).strict().safeParse(req.body??{});if(!b.success){reply.code(400);return {error:'Send {"learn":true} or {"learn":false}'};}
    const id=String(req.params.conversationId).slice(0,200),c=store.get<Conversation&LearnTick>('conversation',id);
    if(!c){reply.code(404);return {error:'Chat not found'};}
    if(c.platform?.kind!=='telegram'||c.playground){reply.code(409);return {error:'Only a Telegram chat takes the tick: Stacked chats learn by the judged rule'};}
    const {learn:_was,...rest}=c;store.put('conversation',id,b.data.learn?{...rest,learn:true}:rest,c.creatorId);
    store.audit('chat_learn_tick',{conversationId:id,learn:b.data.learn,by:me(req)?.id},c.creatorId);
    return {conversationId:id,learn:b.data.learn};});
}
