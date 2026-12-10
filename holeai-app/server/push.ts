// Phone notifications (owner 2026-10-12: "a mobile version I can add as an app with Safari, with notifications on"). The dashboard
// is a home-screen app (public/manifest.webmanifest, public/sw.js); each phone that turns notifications on leaves a Web Push
// subscription here, and every team alert (Engine.notify: a whale waiting, a hand-off, a custom request) is pushed to the
// accounts that work in Chatting. The lock screen shows the kind of alert and the fan's name, never chat text.
import webpush from 'web-push';
import {createHash} from 'node:crypto';
import {z} from 'zod';
import type {FastifyInstance} from 'fastify';
import type {Store} from './store.ts';
import {mountRoutes} from './route-extensions.ts';
// chat-loop-1122: the weekly chat review + approve page (owner only), mounted here because app.ts is pinned.
import {chatLoopRoutes} from './chat-loop/routes.ts';
import {setupRoutes} from './setup-routes.ts';// PKG5 1130
// model-1129: the one-time move of a saved DeepSeek V3.2 record to V4.1 Flash, run at boot here because app.ts is pinned.
import {ensureProviderHeadroom,migrateModelStack} from './model-stack.ts';

export interface PushSub {id:string;userId:string;endpoint:string;keys:{p256dh:string;auth:string};device?:string;createdAt:number;lastOkAt?:number}
export interface PushMessage {title:string;body:string;url?:string;tag?:string}
/** What a person gets on their phone: each kind on or off, and quiet hours in their own time zone (team alerts included). */
/** 'marketing': reminders from the Marketing dashboard on the same server (a Reel's stats to fill), owners only (2026-10-14). */
export type PushKind='alerts'|'ppv_sold'|'reply_failed'|'fan_wrote'|'marketing';
export interface PushPrefs {types:Record<PushKind,boolean>;quiet?:{start:number;end:number;tz:string}}
export const DEFAULT_PREFS:PushPrefs={types:{alerts:true,ppv_sold:true,reply_failed:true,fan_wrote:false,marketing:true}};
/** Inside her quiet hours (start..end, wrapping past midnight) in the given time zone. */
export function inQuiet(q:PushPrefs['quiet'],at=Date.now()){
  if(!q||q.start===q.end)return false;
  let hour:number;try{hour=Number(new Intl.DateTimeFormat('en-US',{hour:'numeric',hourCycle:'h23',timeZone:q.tz}).format(at));}catch{return false;}
  return q.start<q.end?hour>=q.start&&hour<q.end:hour>=q.start||hour<q.end;
}
type Sender=(sub:{endpoint:string;keys:{p256dh:string;auth:string}},payload:string)=>Promise<unknown>;

/** What a team alert says on the lock screen: its kind and the fan's name. */
export const ALERT_TITLE:Record<string,string>={whale:'A whale is waiting',complaint:'A fan is unhappy',custom_request:'Custom request',service:'Service request',
  refund:'Refund asked',safety:'Safety check needed',reply_review:'A reply needs your OK',payment:'Payment to review',spam:'Possible spam'};
export function alertMessage(n:{type?:string;fan?:string;conversationId?:string}):PushMessage{
  return {title:ALERT_TITLE[n.type??'']??'hole.fm',body:n.fan?`${n.fan} · open the chat`:'Open hole.fm',url:'/',tag:n.conversationId?`conv-${n.conversationId}`:undefined};
}

export function createPush(store:Store,sender?:Sender){
  // The server's own VAPID keys, made once and kept with the other secrets. The contact is the site, not a person's email.
  let keys=store.get<{publicKey:string;privateKey:string}>('secret','vapid');
  if(!keys){keys=webpush.generateVAPIDKeys();store.put('secret','vapid',keys);}
  const vapid={subject:'https://ai.holeacquisition.com',publicKey:keys.publicKey,privateKey:keys.privateKey};
  const deliver:Sender=sender??((sub,payload)=>webpush.sendNotification(sub,payload,{TTL:3600,urgency:'high',vapidDetails:vapid}));
  const idOf=(endpoint:string)=>createHash('sha256').update(endpoint).digest('hex').slice(0,40);

  const prefsOf=(userId:string):PushPrefs=>{const s=store.get<Partial<PushPrefs>>('push_prefs',userId);return {types:{...DEFAULT_PREFS.types,...s?.types},quiet:s?.quiet};};
  /** One kind of event for these people: only those who want it and are not in their quiet hours. */
  async function send(kind:PushKind,userIds:string[],msg:PushMessage,at=Date.now()){
    return push(userIds.filter(id=>{const p=prefsOf(id);return p.types[kind]&&!inQuiet(p.quiet,at);}),msg);
  }
  async function push(userIds:string[],msg:PushMessage){
    const subs=store.all<PushSub>('push_sub').filter(s=>userIds.includes(s.userId));let sent=0;
    await Promise.all(subs.map(async s=>{
      try{await deliver({endpoint:s.endpoint,keys:s.keys},JSON.stringify(msg));s.lastOkAt=Date.now();store.put('push_sub',s.id,s);sent++;}
      catch(e){const code=(e as {statusCode?:number}).statusCode;if(code===404||code===410)store.remove('push_sub',s.id);else store.audit('push_failed',{status:code??0});}
    }));
    return sent;
  }

  function register(app:FastifyInstance,me:(req:any)=>{id:string}){
    app.get('/api/push/key',async()=>({publicKey:vapid.publicKey}));
    app.get('/api/push/devices',async(req:any)=>store.all<PushSub>('push_sub').filter(s=>s.userId===me(req).id).map(({keys:_k,endpoint:_e,...s})=>s));
    app.post('/api/push/subscribe',async(req:any)=>{
      const b=z.object({subscription:z.object({endpoint:z.string().url().max(2000),keys:z.object({p256dh:z.string().max(200),auth:z.string().max(100)})}),device:z.string().max(80).optional()}).parse(req.body);
      if(!/^https:\/\//.test(b.subscription.endpoint))throw new Error('Not a push service address');
      const s:PushSub={id:idOf(b.subscription.endpoint),userId:me(req).id,endpoint:b.subscription.endpoint,keys:b.subscription.keys,device:b.device,createdAt:Date.now()};
      store.put('push_sub',s.id,s);store.audit('push_subscribed',{userId:s.userId,device:s.device});return {ok:true,id:s.id};
    });
    app.post('/api/push/unsubscribe',async(req:any)=>{const b=z.object({endpoint:z.string().max(2000)}).parse(req.body);const s=store.get<PushSub>('push_sub',idOf(b.endpoint));if(s&&s.userId===me(req).id)store.remove('push_sub',s.id);return {ok:true};});
    app.get('/api/push/prefs',async(req:any)=>prefsOf(me(req).id));
    app.put('/api/push/prefs',async(req:any)=>{
      const b=z.object({types:z.object({alerts:z.boolean(),ppv_sold:z.boolean(),reply_failed:z.boolean(),fan_wrote:z.boolean(),marketing:z.boolean()}).partial().optional(),
        quiet:z.object({start:z.number().int().min(0).max(23),end:z.number().int().min(0).max(23),tz:z.string().max(60)}).nullable().optional()}).strict().parse(req.body);
      const cur=prefsOf(me(req).id),next:PushPrefs={types:{...cur.types,...b.types},quiet:b.quiet===null?undefined:b.quiet??cur.quiet};
      if(next.quiet)try{new Intl.DateTimeFormat('en-US',{timeZone:next.quiet.tz});}catch{throw new Error('Unknown time zone');}
      store.put('push_prefs',me(req).id,next);return next;
    });
    app.post('/api/push/test',async(req:any)=>({sent:await push([me(req).id],{title:'hole.fm',body:'Notifications are on for this phone ✓',url:'/',tag:'test'})}));
    try{migrateModelStack(store);}catch{store.audit('model_stack_move_failed');}
    try{ensureProviderHeadroom(store,100);}catch{store.audit('provider_headroom_failed');}
    mountRoutes(store,app,me);// other modules' routes (server/route-extensions.ts)
    chatLoopRoutes(store,app,me);
    setupRoutes(store,app,me);
  }
  return {register,push,send,prefsOf,publicKey:vapid.publicKey};
}
