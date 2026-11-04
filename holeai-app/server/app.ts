import {attachNativeRequestRoutes} from './production-request-runtime.mjs';
import Fastify from 'fastify';
import cookie from '@fastify/cookie';
import {randomBytes,randomUUID,scryptSync,timingSafeEqual,createHash} from 'node:crypto';
import {z} from 'zod';
import {Store} from './store.ts';
import {Engine} from './engine.ts';
import {effectiveConfig,funnelTracker,holdsFor,safety,ingestEngagement,pacing} from './rules.ts';
import {AI_ROUTE,brainContext,DEFAULT_BRAIN,DEFAULT_FALLBACK,DEFAULT_WRITER} from './pipeline.ts';
import {createCustom,CUSTOM_STATUSES,fanDossier,fanKey,listCustoms,listFans,setFanNote,updateCustomStatus,type CustomStatus} from './crm.ts';
import {normalizeState,nudgeTurns,onMassPpv,onOutbound,onPurchase,onTip,patience,pushShare,secondTry} from './ledger.ts';
import {runtimeInfo} from './runtime-info.ts';
import {StackedSync,type MassInfo} from './stacked-sync.ts';
import {StackedClient} from './stacked/client.ts';
import {Keys,KEY_SPECS,MEMBER_KEYS,MEMBER_SOON,isKeyName,type KeyName} from './keys.ts';
import {SETUP_SECRET} from './setup-secret.ts';
import {listPrompts,loadPrompts,resetPrompt,savePrompt,startExperiment,stopExperiment} from './prompts.ts';
import {learningReport} from './learning.ts';
import {decideQueue,learningCycle,thisWeek,trend,undoVersion,versions} from './learn-cycle.ts';
import {MASS_KINDS,draftMass,quietFans,type MassKind} from './outreach.ts';
import {suggestReplies,summarizeChat} from './suggest.ts';
import {MIN_FANS,MIN_OFFERS,SHARE_KEY,patternsOf,shareOf} from './network.ts';
import {readFan,whalesOf} from './director.ts';
import {acceptInvite,createInvite,employeeOf,invitePage,inviteFor,recordSend,removeEmployee,revokeInvite,saveEmployee,shifts,teamMembers,teamMetrics,touchShift} from './team.ts';
import {isPermission} from './scopes.ts';
import {TelegramSync} from './telegram-sync.ts';
import {ROLE_KEYS,type RoleKey,MODES,allowed,modeOfPath,createDevice,createMember,deviceFor,devices,ensureOwner,publicDevice,publicUser,revokeDevice,updateUser,userById,users,verify,type Session} from './accounts.ts';
import {TelegramBot} from './telegram-bot.ts';
import {DropFansClient} from './dropfans.ts';
import {WaveSpeed,type WsModel} from './wavespeed.ts';
import {createGenerate} from './generate.ts';
import {createPush,alertMessage} from './push.ts';
import {mkdtempSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {readFileSync as readJson} from 'node:fs';
import {StackedDashboard} from './stacked-dashboard.ts';
import {describeVaultItem} from './vision.ts';
import {sortVoice,voiceCounts} from './voice.ts';
import {bestCandidates,chatCandidates,type VoiceCandidate} from './learn.ts';
import {AUTO_LIST,chatStyle,fanTier,listDims} from './director.ts';
import {chatStats,herSender,hers,parseTelegram,sendersOf,type ImportedChat,type StackedExport,type TelegramExport} from './chats.ts';
import {dayKey,dayOf,herClock,lifeKey,lifeOf,MOODS,proposeStorylines,STORY_KINDS,validZone,writeDay,type LifeDay,type LifeState} from './life.ts';
import {addFanFact,factsFor,factStats,readSaid,removeFanFact,setOff,setTold} from './facts.ts';
import {playbookCounts,playbookOf,realPacing,savePlaybook} from './playbook.ts';
import {learnLive,liveCounts} from './live-learning.ts';
import {textingProfile} from './texting.ts';
import {existsSync,mkdirSync,readdirSync,readFileSync,writeFileSync} from 'node:fs';
import {exportFanvue,fanvueAuthUrl,fanvueCallback,fanvueConnected,fanvueScopes,fanvueSlots as fanvueSlotsOf} from './fanvue.ts';
import {resolve} from 'node:path';
import {qaFeedback,replyInfos} from './qa-feedback.ts';
import {takeNotes} from './notes.ts';
import {flirtsNeeded,knowsHim,rapportNeed} from './director.ts';
import {AutoQa,AUTO_PERSONAS,type Run} from './auto-qa.ts';
import {telegramAnalyticsDetail} from './telegram-analytics.ts';
import {ENGINE_DEFAULTS,STAGE_LABELS,INITIAL_CONFIG,INITIAL_STATE,LEGACY_VOICE,VOICE_CATEGORIES,VOICE_GUIDE,VOICE_LEVELS,VOICE_MOMENTS,VOICE_STAGES,voiceLevelOf,type VoiceCategory,type AIConfig,type AutoFan,type Conversation,type Creator,type Fan,type Job,type Media,type MemoryFact,type Message,type ProviderConfig,type QaFeedback,type Script} from '../shared/types.ts';

const configSchema=z.object({creatorName:z.string().max(100).optional(),bio:z.string().max(8000).optional(),systemPrompt:z.string().max(8000).optional(),voiceExamples:z.array(z.string().max(2000)).max(500).optional(),voiceNotes:z.enum(['off','after_purchase','sometimes']).optional(),autoRememberBasics:z.boolean().optional(),understandFanMedia:z.boolean().optional(),replyLanguage:z.enum(['english','match']).optional(),meetupHandling:z.enum(['tease','handoff']).optional(),creatorInfo:z.partialRecord(z.enum(['age','studies','hobbies','music','games','shows','food','pets','personality','never','birthday','family','ambitions']),z.string().max(300)).optional(),timezone:z.string().max(60).refine(validZone,'Unknown time zone').optional(),moreFacts:z.array(z.object({id:z.string().min(1).max(40),text:z.string().max(300)}).strict()).max(60).optional(),texting:z.object({typos:z.enum(['off','rare','like_her']).optional(),busyMaxMinutes:z.number().min(0).max(60).optional(),pingMinutes:z.number().min(1).max(60).nullable().optional(),secondThoughts:z.union([z.boolean(),z.enum(['off','rarely','like_her','chatty'])]).optional()}).strict().optional(),voiceCategories:z.record(z.string().max(2000),z.enum([...VOICE_CATEGORIES,...Object.keys(LEGACY_VOICE)] as [string,...string[]])).optional(),voiceLevels:z.record(z.string().max(2000),z.enum(['relaxed','balanced','assertive','max'])).optional(),voiceCheck:z.boolean().optional(),vaultAutoDescribe:z.boolean().optional(),spendAnchor:z.boolean().optional(),whales:z.object({spendUsd:z.number().min(20).max(100000).optional(),fast:z.boolean().optional(),fastBuys:z.number().int().min(2).max(10).optional(),fastHours:z.number().min(1).max(168).optional(),fastMinutes:z.number().min(1).max(240).optional(),handoffUsd:z.number().min(0).max(100000).nullable().optional(),handoffFast:z.boolean().optional(),chatterHours:z.object({start:z.number().min(0).max(23.5),end:z.number().min(0).max(23.5),tzOffset:z.number().min(-12).max(14).optional()}).nullable().optional()}).strict().optional(),negotiation:z.object({enabled:z.boolean().optional(),maxDiscountPct:z.number().min(0).max(60).optional(),floorUsd:z.number().min(5).max(500).optional(),downsell:z.boolean().optional(),forBuyers:z.boolean().optional()}).strict().optional(),notBuying:z.object({tries:z.object({whale:z.number().int().min(0).max(10).optional(),regular:z.number().int().min(0).max(10).optional(),new:z.number().int().min(0).max(10).optional(),timewaster:z.number().int().min(0).max(10).optional()}).strict().optional(),freeChat:z.object({whale:z.number().int().min(0).max(60).optional(),regular:z.number().int().min(0).max(60).optional(),new:z.number().int().min(0).max(60).optional(),timewaster:z.number().int().min(0).max(60).optional()}).strict().optional(),gfeFreeChat:z.number().int().min(0).max(60).optional()}).strict().optional(),aggroMult:z.number().min(1).max(2.5).optional(),chatStyle:z.enum(['free','new_subs','relationship_prep']).optional(),relationshipPrepTurns:z.number().int().min(1).max(50).optional(),replySpeed:z.enum(['natural','quick','instant']).optional(),pacing:z.object({rapportTurns:z.number().int().min(1).max(12).nullable().optional(),firstPpvFloor:z.number().int().min(2).max(20).nullable().optional(),hotTurns:z.number().int().min(1).max(10).nullable().optional(),coldThreshold:z.number().int().min(2).max(15).nullable().optional()}).optional(),funnelSteps:z.array(z.object({kind:z.enum(['ppv','chat']),priceUsd:z.number().min(5).optional()})).max(30).optional(),quietHours:z.object({start:z.number().min(0).max(23).optional(),end:z.number().min(0).max(23).optional(),tzOffset:z.number().min(-12).max(14).optional()}).optional(),contentMode:z.enum(['adult','general']).optional(),nudgeEnabled:z.boolean().nullable().optional(),massEnabled:z.boolean().optional(),vaultAutoSelect:z.boolean().optional(),telegramAutoSelect:z.boolean().optional(),humanChatters:z.boolean().optional(),aiPaused:z.boolean().optional(),restrictions:z.record(z.string(),z.boolean()).optional(),rates:z.record(z.string(),z.number().min(0)).optional(),followupDelaySeconds:z.number().min(60).max(604800).optional(),nudity:z.enum(['nude','non_nude']).optional(),personaTone:z.string().max(200).optional(),fetishes:z.array(z.string().max(60)).max(60).optional(),engineMode:z.enum(['gfe','bigpage']).optional(),pageRole:z.enum(['','free','vip']).optional(),vipPage:z.object({handle:z.string().max(100).optional(),subPriceUsd:z.number().min(0).max(1000).optional()}).passthrough().optional(),locationMode:z.enum(['hide','match','share']).optional(),location:z.string().max(120).optional(),listOverrides:z.record(z.string(),z.object({chatStyle:z.enum(['free','new_subs','relationship_prep']).optional(),aggroMult:z.number().min(1).max(2.5).optional()}).passthrough()).optional()}).passthrough();
const fanSchema=z.object({name:z.string().max(100),nickname:z.string().max(100),lists:z.array(z.string().max(100)).max(30),timezone:z.string().max(100),ageStatus:z.enum(['unknown','verified_adult','underage']),consent:z.enum(['unknown','granted','withdrawn']),newSubscriber:z.boolean(),spentUsd:z.number().min(0).max(1000000).optional()});
const mediaSchema=z.object({id:z.string().max(200),name:z.string().max(200).optional(),type:z.string().max(100).optional(),thumb:z.string().max(50000).optional(),tags:z.array(z.string().max(100)).max(50).optional(),approved:z.boolean().optional(),offerType:z.string().optional(),description:z.string().max(2000).optional()}).passthrough();
const detail=z.string().max(300);
const itemDetailsSchema=z.object({name:z.string().trim().max(200).optional(),heat:z.number().int().min(0).max(3).optional(),description:z.string().trim().max(2000).optional(),
  facts:z.object({outfit:detail.optional(),setting:detail.optional(),action:detail.optional(),mood:detail.optional()}).strict().optional(),hooks:z.array(detail).max(3).optional(),
  approved:z.boolean().optional(),life:z.boolean().optional()}).strict();
/** An item's details (outfit, setting, action, mood, hooks; server/vision.ts) after the team saves it: details the team changed are
 *  kept as written (trimmed, empty ones left out); untouched ones stay while the description stays and go with a rewritten
 *  description, since they described the old text. A save that does not send them leaves them as they were. */
export function keepDetails(next:Media,prev?:Media):Media{
  const {facts,hooks,...rest}=next;
  const f=Object.fromEntries(Object.entries(facts??{}).map(([k,v])=>[k,String(v??'').trim()]).filter(([,v])=>v)),h=(hooks??[]).map(x=>String(x).trim()).filter(Boolean).slice(0,3);
  const own:Media={...rest,...(Object.keys(f).length?{facts:f}:{}),...(h.length?{hooks:h}:{})};
  if(!prev)return own;
  const key=(x:unknown)=>JSON.stringify(x&&typeof x==='object'&&!Array.isArray(x)?Object.entries(x).filter(([,v])=>v).sort():x??null);
  const edited=('facts' in next&&key(own.facts)!==key(prev.facts))||('hooks' in next&&key(own.hooks)!==key(prev.hooks));
  if(edited||!(prev.facts||prev.hooks))return own;
  return next.description===prev.description?{...own,facts:prev.facts,hooks:prev.hooks}:rest;
}
const scriptSchema=z.object({id:z.string().max(200),accountId:z.string().max(200),name:z.string().max(200),description:z.string().max(6000),active:z.boolean(),aiMode:z.boolean(),manualMode:z.boolean(),templates:z.array(z.object({id:z.string().max(200),name:z.string().max(200),aiMode:z.boolean(),message:z.string().max(8000),price:z.number().min(0).refine(p=>p===0||p>=5,'Paid price must be at least $5'),free:z.boolean().optional(),media:z.array(mediaSchema).max(30),followUps:z.array(z.string().max(4000)).max(20),creatorTags:z.array(z.string().max(100)).max(50)})).max(100),rules:z.object({timeWindow:z.object({enabled:z.boolean(),presets:z.array(z.enum(['mornings','afternoons','evenings','nights']))}),customDelays:z.object({enabled:z.boolean(),seconds:z.number().min(0).max(604800)}),fanLists:z.array(z.string().max(100)).max(100)})}).passthrough();
const digest=(s:string)=>createHash('sha256').update(s).digest('hex');
/**
 * Where Stacked serves vault and chat media (Bunny for photos and videos, CloudFront for chat files): pages may show and
 * play these. HOLEAI_MEDIA_HOSTS adds more (space separated), for a new CDN or a local test server.
 */
const MEDIA_HOSTS=['https://*.b-cdn.net','https://*.cloudfront.net',...(process.env.HOLEAI_MEDIA_HOSTS??'').split(/\s+/).filter(h=>/^https?:\/\/[\w.*-]+(?::\d+)?$/.test(h))].join(' ');

export async function createApplication(store:Store,options:{
  /** A creator account's workspace (server/front.ts): the prompts are HoleAI's shared base, read-only here (only the main workspace edits them). */
  tenant?:boolean;generateDir?:string;pushSend?:(sub:{endpoint:string;keys:{p256dh:string;auth:string}},payload:string)=>Promise<unknown>;publicHost?:string;transport?:typeof fetch;envKey?:string;onShutdown?:()=>void;devTools?:boolean;stackedKey?:string;stackedFetch?:typeof fetch;stackedBaseUrl?:string;chatsDir?:string;telegramToken?:string;telegramFetch?:typeof fetch;telegramBaseUrl?:string;dropfansKey?:string;dropfansFetch?:typeof fetch;wavespeedKey?:string;wavespeedFetch?:typeof fetch;keysFile?:string;dropfansBaseUrl?:string;mediaFetch?:typeof fetch}={}){
  // The dashboard's own domain on the cloud server (HOLEAI_PUBLIC_HOST, e.g. ai.holeacquisition.com, owner 2026-10-12). Caddy on the
  // same machine serves it over HTTPS and forwards here, so that host is accepted only from the local proxy, and cookies are Secure.
  // Comma-separated: e.g. ai.holeacquisition.com plus a temporary address while DNS settles.
  const PUBLIC_HOSTS=(options.publicHost??process.env.HOLEAI_PUBLIC_HOST??'').split(',').map(h=>h.trim().toLowerCase()).filter(Boolean),PUBLIC_HOST=PUBLIC_HOSTS[0]??'';
  const viaProxy=(req:{headers:{host?:string};socket:{remoteAddress?:string}})=>PUBLIC_HOSTS.includes((req.headers.host??'').toLowerCase())&&/^(?:127\.0\.0\.1|::1|::ffff:127\.0\.0\.1)$/.test(req.socket.remoteAddress??'');
  const app=Fastify({logger:false,bodyLimit:2_000_000,...(PUBLIC_HOST?{trustProxy:'127.0.0.1'}:{})});await app.register(cookie);
  attachNativeRequestRoutes(app,store,{tenant:options.tenant===true});
  // Vault uploads arrive as raw bytes; the upload route sets its own size limit.
  app.addContentTypeParser('application/octet-stream',{parseAs:'buffer',bodyLimit:1024*1024*1024},(_req,body,done)=>done(null,body));
  // Model stack chosen by the 2026-10-10 bake-off (data/eval/substy/MODEL-STACK.md): DeepSeek V3.2 writes and reads, Grok 4.3 is the backup writer.
  const provider=():ProviderConfig=>({...{...DEFAULT_WRITER,key:'',enabled:false,dailyLimit:1,totalLimit:5,brain:DEFAULT_BRAIN,fallback:DEFAULT_FALLBACK},...store.get<ProviderConfig>('secret','provider'),...(options.envKey?{key:options.envKey}:{})});
  const engine=new Engine(store,provider,options.transport);
  // Stacked chats imported before 2026-10-13 waited in review; the owner launched for all fans ("enable for all"): once, they answer
  // on their own (Live sending still decides whether anything is sent). Logged.
  if(!store.get('meta','stacked_auto_2026_10_13')){let n=0;for(const c of store.all<Conversation>('conversation'))if(c.platform?.kind==='stacked'&&c.mode==='review'){store.put('conversation',c.id,{...c,mode:'auto'},c.creatorId);n++;}
    store.put('meta','stacked_auto_2026_10_13',{at:Date.now(),changed:n});if(n)store.audit('stacked_chats_auto',{count:n});}
  // Telegram chats the same way (owner 2026-10-13: "enable for all live"): replies go out on their own; Live sending still gates them.
  if(!store.get('meta','telegram_auto_2026_10_13')){let n=0;for(const c of store.all<Conversation>('conversation'))if(c.platform?.kind==='telegram'&&c.mode==='review'){store.put('conversation',c.id,{...c,mode:'auto'},c.creatorId);n++;}
    store.put('meta','telegram_auto_2026_10_13',{at:Date.now(),changed:n});if(n)store.audit('telegram_chats_auto',{count:n});}
  // AI hosts (owner OK 2026-10-13, "Test + switch hosts"): Venice and DeepInfra were rate-limiting (HTTP 429), so every reply waited on
  // them before reaching a host that answered; on a real writer prompt Friendli took 1.7 s, AtlasCloud 5.3 s, SiliconFlow 6.7 s
  // (tools/eval/host-speed.ts). Same model. A saved route still on the old hosts moves once (logged); a route set differently stays.
  {const saved=store.get<ProviderConfig>('secret','provider'),done=store.get('meta','ai_route_2026_10_13');
   const old=(r?:string[])=>!!r?.length&&r.every(h=>['venice','deepinfra','atlas-cloud'].includes(h));
   if(saved&&!done&&(old(saved.providerOnly)||old(saved.brain?.providerOnly))){
     const route=[...AI_ROUTE],price={inputPrice:0.5,outputPrice:1.5};
     store.put('secret','provider',{...saved,...(old(saved.providerOnly)?{providerOnly:route,...price}:{}),...(saved.brain&&old(saved.brain.providerOnly)?{brain:{...saved.brain,providerOnly:route,...price}}:{})});
     store.put('meta','ai_route_2026_10_13',{at:Date.now(),from:{writer:saved.providerOnly,brain:saved.brain?.providerOnly},to:route});
     store.audit('ai_route_changed',{to:route,reason:'Venice and DeepInfra rate-limiting; Friendli fastest (owner OK)'});
   }}
  // Voice lines from before the moments (or never labelled) get a moment once; the lines themselves are never changed.
  for(const c of store.all<Creator>('creator')){
    const lines=c.config.voiceExamples??[];if(!lines.length)continue;
    const sorted=sortVoice(lines,(c.config.voiceCategories??{}) as Record<string,string>);
    if(JSON.stringify(sorted)===JSON.stringify(c.config.voiceCategories??{}))continue;
    c.config.voiceCategories=sorted;c.revision++;store.put('creator',c.id,c,c.id);
    store.audit('voice_lines_sorted',{lines:lines.length,moments:voiceCounts(sorted)},c.id);
  }
  const runtime=runtimeInfo();
  const loginAttempts=new Map<string,{count:number;at:number}>();
  // Home Wi-Fi addresses a QA server answers on besides this PC (HOLEAI_LAN_HOSTS, IPv4 only; owner 2026-10-12: try the Playground
  // on the phone). Still behind the dashboard password; the main server never sets it.
  const LAN_HOSTS=(process.env.HOLEAI_LAN_HOSTS??'').split(',').map(h=>h.trim()).filter(h=>/^(?:\d{1,3}\.){3}\d{1,3}$/.test(h));
  app.addHook('onRequest',async(req,reply)=>{
    const host=req.headers.host??'',proxied=viaProxy(req);if(!proxied&&!/^(127\.0\.0\.1|localhost)(:\d+)?$/.test(host)&&!LAN_HOSTS.includes(host.replace(/:\d+$/,'')))return reply.code(403).send({error:'Loopback host required'});
    // Signed in only: Generate → Tools (the Hole AI desktop app's web tools, dist-tools) for an account that may open Generate,
    // and the reference snapshots, demo pages and their images (before going public: static files the app never needs before
    // sign-in, served to anyone with the link until now).
    const toolsPage=/^\/generate\/tools(\/|\?|$)/.test(req.url),privateFile=/^\/(?:reference|demo|shots|demo-stills|art|_astro)(?:\/|\?|$)|^\/demo\.html(?:\?|$)/.test(req.url);
    if(toolsPage||privateFile){
      const token=req.cookies.holeai_session,session=token?store.get<Session>('session',digest(token)):undefined,account=session&&session.expires>Date.now()?(session.userId?userById(store,session.userId):ensureOwner(store)):undefined;
      if(privateFile&&(!account||account.disabled))return reply.code(401).header('Cache-Control','no-store').send({error:'Sign in required'});
      if(toolsPage&&(!account||account.disabled||!allowed(publicUser(account),'/api/generate/tools')))return reply.redirect('/');
    }
    if(req.url.startsWith('/api/')){
      reply.header('Cache-Control','no-store');
      const origin=req.headers.origin;if(origin&&origin!==`${proxied?'https':'http'}://${host}`)return reply.code(403).send({error:'Origin rejected'});
      // The Fanvue callback is public: Fanvue redirects the browser here; it is guarded by a single-use state we issued.
      // The Marketing dashboard on this server posts its owner reminders straight to 127.0.0.1 (never through Caddy); that one
      // route checks its own shared token (MARKETING_PUSH_TOKEN) instead of a session.
      const marketingPush=(['/api/internal/marketing-push','/api/internal/marketing-stats'].includes(req.url.split('?')[0])||req.url.startsWith('/api/internal/setup-keys'))&&!proxied;
      if(!marketingPush&&!['/api/auth/status','/api/auth/setup','/api/auth/login','/api/fanvue/callback','/api/auth/invite'].includes(req.url.split('?')[0])){
        // A phone app signs in with its device token (Bearer, no cookie, so no CSRF); the browser with its session cookie.
        const bearer=/^Bearer (hd_[0-9a-f]{64})$/.exec(String(req.headers.authorization??''))?.[1],device=bearer?deviceFor(store,bearer):undefined;
        let userId:string|undefined;
        if(bearer){if(!device)return reply.code(401).send({error:'Sign in required'});userId=device.userId;}
        else{
          const token=req.cookies.holeai_session,session=token?store.get<Session>('session',digest(token)):undefined;
          if(!session||session.expires<Date.now())return reply.code(401).send({error:'Sign in required'});
          if(!['GET','HEAD'].includes(req.method)&&req.headers['x-holeai-csrf']!==session.csrf)return reply.code(403).send({error:'CSRF token required'});
          userId=session.userId;
        }
        // Sessions from before accounts belong to the owner (the only person who could sign in then).
        const account=userId?userById(store,userId):ensureOwner(store);
        if(!account||account.disabled)return reply.code(401).send({error:'Sign in required'});
        const user=publicUser(account);(req as any).user=user;touchShift(store,account.id);
        if(!allowed(user,req.url,req.method))return reply.code(403).send({error:'This account cannot open that'});
      }
    }
    reply.header('X-Content-Type-Options','nosniff');reply.header('Referrer-Policy','no-referrer');
    // The Tools page shows results straight from the AI providers' file hosts, which vary by model.
    const mediaHosts=toolsPage||/^\/generate(\?|$)/.test(req.url)?`${MEDIA_HOSTS} https:`:MEDIA_HOSTS;
    reply.header('Content-Security-Policy',`default-src 'self'; script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: ${mediaHosts}; media-src 'self' blob: ${mediaHosts}; font-src 'self' data:; connect-src 'self'; frame-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'self'`);
  });
  app.setErrorHandler((err,_req,reply)=>reply.code(err instanceof z.ZodError?400:400).send({error:err instanceof z.ZodError?err.issues.map(i=>`${i.path.join('.')}: ${i.message}`).join('; '):(err as Error).message}));
  ensureOwner(store);
  const login=(reply:any,userId?:string)=>{const token=randomBytes(32).toString('hex'),csrf=randomBytes(24).toString('hex'),key=digest(token);store.put('session',key,{expires:Date.now()+86400000,csrf,userId:userId??ensureOwner(store)?.id,key} satisfies Session);reply.setCookie('holeai_session',token,{httpOnly:true,sameSite:'strict',path:'/',maxAge:86400,secure:viaProxy(reply.request)});return {authenticated:true,csrf,user:userId?publicUser(userById(store,userId)!):undefined};};
  app.get('/api/auth/status',async(req)=>{const session=req.cookies.holeai_session?store.get<Session>('session',digest(req.cookies.holeai_session)):undefined,live=!!session&&session.expires>Date.now();
    const account=live?(session!.userId?userById(store,session!.userId):ensureOwner(store)):undefined;
    return {setupRequired:!store.get('secret','operator'),authenticated:live&&!!account&&!account.disabled,csrf:live?session!.csrf:undefined,user:live&&account&&!account.disabled?publicUser(account):undefined};});
  app.post('/api/auth/setup',async(req,reply)=>{const password=z.object({password:z.string().min(12).max(200)}).parse(req.body).password;if(store.get('secret','operator'))throw new Error('Operator is already configured');const salt=randomBytes(16).toString('hex');store.put('secret','operator',{salt,hash:scryptSync(password,salt,64).toString('hex')});store.audit('operator_setup');return login(reply,ensureOwner(store)!.id);});
  app.post('/api/auth/login',async(req,reply)=>{const entry=loginAttempts.get(req.ip);if(entry&&entry.at>Date.now()-60000&&entry.count>=8)return reply.code(429).send({error:'Too many attempts; wait one minute'});loginAttempts.set(req.ip,{count:entry&&entry.at>Date.now()-60000?entry.count+1:1,at:Date.now()});const {username,password}=z.object({username:z.string().max(64).optional(),password:z.string().max(200)}).parse(req.body);const account=verify(store,username||undefined,password);if(!account)return reply.code(401).send({error:username?'Wrong username or password':'Invalid password'});loginAttempts.delete(req.ip);store.audit('signed_in',{userId:account.id});return login(reply,account.id);});
  // Accounts: who is signed in; the owner manages members; each account manages its own phone-app device tokens.
  const me=(req:any)=>req.user as ReturnType<typeof publicUser>;
  const modeSchema=z.array(z.enum(MODES)).max(MODES.length);
  app.get('/api/me',async(req)=>me(req));
  // Caddy asks this before serving another mode (forward auth): 200 with who it is, 401 not signed in, 403 no access to that mode.
  // The mode comes from the original address (X-Forwarded-Uri) or ?mode=.
  app.get('/api/auth/verify',async(req:any,reply)=>{const user=me(req),mode=(MODES as readonly string[]).includes(req.query?.mode)?req.query.mode:modeOfPath(String(req.headers['x-forwarded-uri']??'/'));
    if(!user.modes.includes(mode))return reply.code(403).send({error:'This account cannot open that mode'});
    reply.header('X-HoleAI-User',user.id).header('X-HoleAI-Username',user.username).header('X-HoleAI-Name',encodeURIComponent(user.name)).header('X-HoleAI-Role',user.role).header('X-HoleAI-Modes',user.modes.join(','));
    return {ok:true,mode};});
  app.get('/api/users',async()=>users(store).map(publicUser));
  app.post('/api/users',async(req)=>{const b=z.object({username:z.string().max(32),name:z.string().max(80).default(''),password:z.string().min(12).max(200),modes:modeSchema.optional(),title:z.enum(ROLE_KEYS as [RoleKey,...RoleKey[]]).optional()}).strict().parse(req.body);return createMember(store,b);});
  app.patch('/api/users/:id',async(req:any)=>{const b=z.object({name:z.string().max(80).optional(),modes:modeSchema.optional(),disabled:z.boolean().optional(),password:z.string().min(12).max(200).optional(),title:z.enum(ROLE_KEYS as [RoleKey,...RoleKey[]]).nullable().optional()}).strict().parse(req.body);return updateUser(store,req.params.id,b);});
  app.get('/api/auth/devices',async(req)=>devices(store,me(req).id).map(publicDevice));
  app.post('/api/auth/devices',async(req)=>{const {name}=z.object({name:z.string().max(60).default('Phone')}).parse(req.body??{});return createDevice(store,me(req).id,name);});
  app.delete('/api/auth/devices/:id',async(req:any)=>revokeDevice(store,me(req).id,req.params.id));
  // Self Transcendence (and the phone app): each account's own documents, private even from the owner. Collections are free-form
  // (journal, habits, goals, …) so the Transcendence OS data ports as it is.
  const COLLECTION=z.string().regex(/^[a-z0-9][a-z0-9_-]{0,39}$/),DOC_ID=z.string().regex(/^[A-Za-z0-9][A-Za-z0-9_.:-]{0,99}$/);
  type SelfDoc={collection:string;id:string;data:unknown;updatedAt:number};
  const selfKey=(userId:string,collection:string,id:string)=>`${userId}:${collection}:${id}`;
  const tooBig=(data:unknown)=>JSON.stringify(data).length>512_000;
  app.get('/api/self',async(req)=>{const docs=store.all<SelfDoc>('self',me(req).id);return Object.entries(docs.reduce<Record<string,number>>((m,d)=>(m[d.collection]=(m[d.collection]??0)+1,m),{})).map(([collection,count])=>({collection,count}));});
  app.get('/api/self/:collection',async(req:any)=>{const c=COLLECTION.parse(req.params.collection);return store.all<SelfDoc>('self',me(req).id).filter(d=>d.collection===c).sort((a,b)=>b.updatedAt-a.updatedAt);});
  app.get('/api/self/:collection/:id',async(req:any,reply)=>{const d=store.get<SelfDoc>('self',selfKey(me(req).id,COLLECTION.parse(req.params.collection),DOC_ID.parse(req.params.id)));return d??reply.code(404).send({error:'Not found'});});
  app.put('/api/self/:collection/:id',async(req:any)=>{const c=COLLECTION.parse(req.params.collection),id=DOC_ID.parse(req.params.id),data=(req.body as any)?.data;if(data===undefined)throw new Error('Send {data}');if(tooBig(data))throw new Error('One document is at most 500 KB');
    const doc:SelfDoc={collection:c,id,data,updatedAt:Date.now()};store.put('self',selfKey(me(req).id,c,id),doc,me(req).id);return doc;});
  app.delete('/api/self/:collection/:id',async(req:any)=>{store.remove('self',selfKey(me(req).id,COLLECTION.parse(req.params.collection),DOC_ID.parse(req.params.id)));return {ok:true};});
  // A whole export at once (porting Transcendence OS data): {collections:{journal:[{id,data}],…}}; existing ids are replaced.
  app.post('/api/self/import',{bodyLimit:50_000_000},async(req:any)=>{const b=z.object({collections:z.record(COLLECTION,z.array(z.object({id:DOC_ID,data:z.unknown()})).max(20000))}).parse(req.body);let n=0;
    store.transaction(()=>{for(const [c,docs] of Object.entries(b.collections))for(const d of docs){if(tooBig(d.data))continue;store.put('self',selfKey(me(req).id,c,d.id),{collection:c,id:d.id,data:d.data,updatedAt:Date.now()} satisfies SelfDoc,me(req).id);n++;}});
    store.audit('self_import',{userId:me(req).id,docs:n});return {imported:n};});
  app.post('/api/auth/logout',async(req,reply)=>{if(req.cookies.holeai_session)store.remove('session',digest(req.cookies.holeai_session));reply.clearCookie('holeai_session',{path:'/'});return {ok:true};});
  app.get('/api/health',async()=>({ok:true,runtime,model:provider().model,hasKey:!!provider().key,modelEnabled:provider().enabled,brainEnabled:provider().brain?.enabled??false,brainModel:provider().brain?.model,control:engine.global(),spend:engine.budget(),clockOffset:store.get('meta','clockOffset')??0}));
  app.post('/api/development/shutdown',async()=>{if(!options.onShutdown||!options.devTools)throw new Error('Shutdown is unavailable in this environment');store.audit('local_server_shutdown_requested');setTimeout(options.onShutdown,200);return {status:'closing'};});
  app.get('/api/provider',async()=>{const {key,...safe}=provider();return {...safe,hasKey:!!key,environmentKey:!!options.envKey};});
  app.put('/api/provider',async(req)=>{const body=z.object({key:z.string().max(500).optional(),enabled:z.boolean(),model:z.string().min(1).max(200).regex(/^[a-z0-9_./:-]+$/i).optional(),inputPrice:z.number().min(0).max(1000).optional(),outputPrice:z.number().min(0).max(1000).optional(),dailyLimit:z.number().min(0).max(10000),totalLimit:z.number().min(0).max(100000),providerOnly:z.array(z.string().max(100)).max(10).optional(),brain:z.object({enabled:z.boolean(),model:z.string().min(1).max(200).regex(/^[a-z0-9_./:-]+$/i),providerOnly:z.array(z.string().min(1).max(100)).max(10),inputPrice:z.number().min(0).max(1000),outputPrice:z.number().min(0).max(1000)}).strict().optional(),fallback:z.object({enabled:z.boolean(),model:z.string().min(1).max(200).regex(/^[a-z0-9_./:-]+$/i),providerOnly:z.array(z.string().min(1).max(100)).max(10),inputPrice:z.number().min(0).max(1000),outputPrice:z.number().min(0).max(1000)}).strict().optional()}).parse(req.body);if(body.brain?.enabled&&!body.brain.providerOnly.length)throw new Error('Choose an explicit Brain provider route');if(body.fallback?.enabled&&!body.fallback.providerOnly.length)throw new Error('Choose an explicit backup writer provider route');const cfg={...provider(),...body,key:body.key?.trim()||provider().key};engine.invalidate();store.put('secret','provider',cfg);store.audit('provider_settings_changed',{enabled:cfg.enabled,dailyLimit:cfg.dailyLimit,totalLimit:cfg.totalLimit,brainEnabled:cfg.brain?.enabled,fallbackEnabled:cfg.fallback?.enabled??false});const {key,...safe}=cfg;return {...safe,hasKey:!!key};});
  app.post('/api/reference/bootstrap',async(req)=>{
    const body=z.object({accounts:z.array(z.any()).max(100),creators:z.array(z.any()).max(100),configs:z.record(z.string(),z.any()),scripts:z.array(z.any()).max(200),preferences:z.any(),sensitiveWords:z.array(z.any()).max(500),lists:z.array(z.any()).max(100)}).parse(req.body);
    store.transaction(()=>{
      for(const account of body.accounts){const id=String(account.id??account.accountId??'');if(!id||isDemoCreator(id)||store.get('creator',id))continue;const cfg=(body.configs[id]?.config??body.configs[id]??{}) as AIConfig;store.put('creator',id,{id,name:String(account.displayName??account.name??account.username??cfg.creatorName??id),platform:String(account.platform??'Local'),config:{...INITIAL_CONFIG,...cfg,humanChatters:cfg.humanChatters??false,contentMode:'adult'},revision:1},id);}
      for(const [id,raw] of Object.entries(body.configs)){if(!isDemoCreator(id)&&!store.get('creator',id)){const cfg=raw.config??raw;store.put('creator',id,{id,name:cfg.creatorName||id,platform:'Local',config:{...INITIAL_CONFIG,...cfg,humanChatters:cfg.humanChatters??false,contentMode:'adult'},revision:1},id);}}
      // Repair the earlier import's default only for untouched reference records.
      // Any operator save increments revision and must keep its chosen value.
      for(const [id,raw] of Object.entries(body.configs)){const existing=store.get<Creator>('creator',id),reference=raw?.config??raw??{};if(existing?.revision===1&&existing.config.humanChatters===true&&reference.humanChatters===undefined){engine.invalidate(undefined,id);existing.config.humanChatters=false;existing.revision++;store.put('creator',id,existing,id);store.audit('reference_default_corrected',{field:'humanChatters',revision:existing.revision},id);}}
      for(const creator of store.all<Creator>('creator')){if(!store.get('scripts',creator.id)){const scripts=body.scripts.filter(s=>s.accountId===creator.id).map(s=>scriptSchema.parse(s));store.put('scripts',creator.id,scripts,creator.id);store.put('catalog',creator.id,[...new Map(scripts.flatMap(s=>s.templates.flatMap(t=>t.media)).map(m=>[m.id,{...m,approved:true}])).values()],creator.id);}if(!store.get('lists',creator.id))store.put('lists',creator.id,body.lists,creator.id);}
      if(!store.get('meta','preferences'))store.put('meta','preferences',body.preferences);if(!store.get('meta','sensitiveWords'))store.put('meta','sensitiveWords',body.sensitiveWords);if(!store.get('meta','creatorsReference'))store.put('meta','creatorsReference',body.creators);
    });return {ok:true};
  });
  // The retained dashboard's sample creators (acct_demo_…, fv_demo_…) are kept in the data but never listed (owner 2026-10-13: "remove
  // other placeholder creators, I only have Scarlett Rose").
  const isDemoCreator=(id:string)=>/^[a-z]{2,5}_demo_/.test(id);
  app.get('/api/creators',async()=>store.all<Creator>('creator').filter(c=>!isDemoCreator(c.id)));
  // Her photo (owner 2026-10-13: "the creator management picture editable so I can add my own creator face"): square 512px JPEG.
  app.get('/api/creators/photos',async()=>Object.fromEntries(store.all<{creatorId:string;updatedAt:number}>('creator_photo').map(p=>[p.creatorId,p.updatedAt])));
  app.get('/api/creators/:id/photo',async(req:any,reply)=>{const p=store.get<{jpeg:string}>('creator_photo',req.params.id);if(!p)return reply.code(404).send({error:'No photo'});
    return reply.type('image/jpeg').header('Cache-Control','private, max-age=86400').send(Buffer.from(p.jpeg,'base64'));});
  app.put('/api/creators/:id/photo',{bodyLimit:12_000_000},async(req:any)=>{engine.creator(req.params.id);const {image}=z.object({image:z.string().max(11_000_000).regex(/^data:image\/(?:png|jpe?g|webp|heic|heif|avif);base64,/)}).strict().parse(req.body??{});
    const {default:sharp}=await import('sharp');const jpeg=await sharp(Buffer.from(image.split(',')[1],'base64')).rotate().resize(512,512,{fit:'cover',position:'attention'}).jpeg({quality:86}).toBuffer();
    const at=Date.now();store.put('creator_photo',req.params.id,{creatorId:req.params.id,jpeg:jpeg.toString('base64'),updatedAt:at},req.params.id);store.audit('creator_photo_set',{},req.params.id);return {ok:true,updatedAt:at};});
  app.delete('/api/creators/:id/photo',async(req:any)=>{store.remove('creator_photo',req.params.id);store.audit('creator_photo_removed',{},req.params.id);return {ok:true};});
  const keepZone=(c:Creator)=>{if(typeof c.config.quietHours?.tzOffset==='number')c.config.herTzOffset=c.config.quietHours.tzOffset;};
  // Selling → What Sales pressure changes (owner 2026-10-12: "what does aggressiveness affect again, explain that in selling"): the
  // same functions the policy uses, at each level and at hers, so the page never drifts from what the bot does.
  app.get('/api/creators/:id/aggro-effects',async(req:any)=>{
    const c=engine.creator(req.params.id),p=pacing(c.config);
    const at=(a:number)=>({aggro:a,level:voiceLevelOf(a),push:Math.round(pushShare(a)*100),nudges:nudgeTurns(a),firstCalm:Math.ceil(patience(a)*p.firstPpvFloor),nextCalm:Math.ceil(patience(a)*p.hotTurns),
      flirts:flirtsNeeded(voiceLevelOf(a),'neutral'),facts:rapportNeed(a),holds:holdsFor(a),eager:a>=1.5?1:2,extraTry:secondTry(a)});
    return {current:at(c.config.aggroMult??1),levels:[1,1.4,1.8,2.5].map(at),pacing:{firstPpvFloor:p.firstPpvFloor,hotTurns:p.hotTurns}};
  });
  app.get('/api/creators/:id/config',async(req:any)=>({ok:true,wired:true,source:'holeai-local',config:engine.creator(req.params.id).config,revision:engine.creator(req.params.id).revision,readonly:ENGINE_DEFAULTS}));
  app.put('/api/creators/:id/config',async(req:any)=>{const cfg=configSchema.parse(req.body) as AIConfig,c=engine.creator(req.params.id);
    // Level tags only for lines that still exist.
    if(cfg.voiceLevels){const lines=new Set((cfg.voiceExamples??c.config.voiceExamples??[]).map(l=>l.trim()));cfg.voiceLevels=Object.fromEntries(Object.entries(cfg.voiceLevels).filter(([l])=>lines.has(l.trim())));}
    if(cfg.voiceCategories||cfg.voiceExamples)cfg.voiceCategories=sortVoice(cfg.voiceExamples??c.config.voiceExamples??[],{...(cfg.voiceExamples?{}:c.config.voiceCategories),...(cfg.voiceExamples?c.config.voiceCategories:{}),...cfg.voiceCategories});engine.invalidate(undefined,c.id);c.config={...c.config,...cfg};keepZone(c);c.revision++;store.put('creator',c.id,c,c.id);store.audit('creator_settings_saved',{revision:c.revision,keys:Object.keys(cfg)},c.id);return {ok:true,wired:true};});
  app.get('/api/creators/:id/scripts',async(req:any)=>{engine.creator(req.params.id);return engine.scripts(req.params.id);});
  app.put('/api/creators/:id/scripts',async(req:any)=>{const c=engine.creator(req.params.id);const scripts=z.array(scriptSchema).max(200).parse(req.body) as Script[];if(scripts.some(s=>s.accountId!==c.id)||new Set(scripts.map(s=>s.id)).size!==scripts.length)throw new Error('Script account mismatch or duplicate IDs');engine.invalidate(undefined,c.id);store.transaction(()=>{store.put('scripts',c.id,scripts,c.id);c.revision++;store.put('creator',c.id,c,c.id);const catalog=engine.catalog(c.id),ids=new Set(catalog.map(m=>m.id));for(const m of scripts.flatMap(s=>s.templates.flatMap(t=>t.media)))if(!ids.has(m.id)){catalog.push({...m,approved:true});ids.add(m.id);}store.put('catalog',c.id,catalog,c.id);store.audit('scripts_saved',{count:scripts.length,revision:c.revision},c.id);});return scripts;});
  app.get('/api/creators/:id/catalog',async(req:any)=>{engine.creator(req.params.id);return engine.catalog(req.params.id);});
  app.put('/api/creators/:id/catalog',async(req:any)=>{const c=engine.creator(req.params.id);
    const prev=new Map(engine.catalog(c.id).map(m=>[m.id,m]));
    const media=z.array(mediaSchema).max(2000).parse(req.body).map(m=>keepDetails(m as Media,prev.get(m.id)));
    engine.invalidate(undefined,c.id);store.put('catalog',c.id,media,c.id);c.revision++;store.put('creator',c.id,c,c.id);return media;});
  // Vault → item details (owner 2026-10-12: click an item, fix what the AI should know about it): one item's name, heat, description,
  // details and hooks. Her captions, nudges and payoffs are written from them, script steps included (rules.ts templateMedia).
  app.patch('/api/creators/:id/catalog/:mediaId',async(req:any)=>{const c=engine.creator(req.params.id),body=itemDetailsSchema.parse(req.body);
    const catalog=[...engine.catalog(c.id)],i=catalog.findIndex(m=>m.id===req.params.mediaId);if(i<0)throw new Error('This item is not in the vault yet: sync the vault first');
    const next=keepDetails({...catalog[i],...body,...(body.life?{approved:false}:{})},catalog[i]);catalog[i]=next;
    engine.invalidate(undefined,c.id);store.put('catalog',c.id,catalog,c.id);c.revision++;store.put('creator',c.id,c,c.id);
    store.audit('vault_item_edited',{mediaId:next.id,fields:Object.keys(body)},c.id);return next;});
  // Today card: the only current-life facts the writer may use; expires 24 hours after it is saved.
  app.get('/api/creators/:id/today',async(req:any)=>{engine.creator(req.params.id);return store.get('meta',`today:${req.params.id}`)??{};});
  app.put('/api/creators/:id/today',async(req:any)=>{const c=engine.creator(req.params.id);const {text}=z.object({text:z.string().max(600)}).parse(req.body);const value={text:text.trim(),updatedAt:engine.now()};engine.invalidate(undefined,c.id);store.put('meta',`today:${c.id}`,value);store.audit('today_card_saved',{length:value.text.length},c.id);return value;});
  app.get('/api/creators/:id/lists',async(req:any)=>{engine.creator(req.params.id);return store.get('lists',req.params.id)??[];});
  // Fan Center, AI dossier and Custom requests for the retained dashboard, from HoleAI's own records (server/crm.ts).
  app.get('/api/creators/:id/fans',async(req:any)=>{engine.creator(req.params.id);return listFans(engine,req.params.id);});
  app.put('/api/creators/:id/fans/:fanId/note',async(req:any)=>{engine.creator(req.params.id);const {note}=z.object({note:z.string().max(2000)}).strict().parse(req.body);return setFanNote(engine,req.params.id,req.params.fanId,note);});
  // The moments by funnel stage, with when each stage comes in this page's chats (its Funnel pacing and Aggressiveness).
  app.post('/api/creators/:id/voice-lines',async(req:any)=>{
    const c=engine.creator(req.params.id),body=z.object({text:z.string().trim().min(1).max(2000),moment:z.enum(VOICE_CATEGORIES as [VoiceCategory,...VoiceCategory[]]),level:z.enum(['relaxed','balanced','assertive','max']).optional()}).strict().parse(req.body);
    const lines=c.config.voiceExamples??[];if(lines.length>=500)throw new Error('Voice lines are full (500)');
    const added=!lines.some(l=>l.trim()===body.text);
    c.config={...c.config,voiceExamples:added?[...lines,body.text]:lines,voiceCategories:{...c.config.voiceCategories,[body.text]:body.moment},
      ...(body.level&&VOICE_MOMENTS[body.moment].pressure?{voiceLevels:{...c.config.voiceLevels,[body.text]:body.level}}:{})};
    engine.invalidate(undefined,c.id);c.revision++;store.put('creator',c.id,c,c.id);store.audit('voice_line_saved',{moment:body.moment,level:body.level,added},c.id);
    return {ok:true,added,count:c.config.voiceExamples!.length};
  });
  app.get('/api/voice-moments',async(req:any)=>{
    const id=typeof req.query.creatorId==='string'?req.query.creatorId:'',cfg=id&&store.get<Creator>('creator',id)?engine.creator(id).config:INITIAL_CONFIG,p=pacing(cfg),window=nudgeTurns(cfg.aggroMult);
    const when:Record<string,string>={
      rapport:p.rapportTurns>1?`Messages 1–${p.rapportTurns-1} ("Turns before teasing" ${p.rapportTurns})`:'The first message',
      tease:p.firstPpvFloor-1>=p.rapportTurns?`Messages ${p.rapportTurns}–${p.firstPpvFloor-1}, warming him up`:`From message ${p.rapportTurns}`,
      ppv:`First PPV around his turn ${p.firstPpvFloor} ("Turns before first PPV"; a turn is his messages until she replies), then after every ${p.hotTurns} heated turns`,
      waiting:`While a PPV is locked: nudged for up to ${window} messages (Aggressiveness ${(cfg.aggroMult??1).toFixed(2)}×)`,
      after:'The message right after he unlocks it',
      heated:`${p.hotTurns} heated message${p.hotTurns===1?'':'s'} ("Turns to raise the price"), then the next PPV at the next price`,
      anytime:'Whenever it comes up, at any stage',
    };
    // The numbers too, so the Persona page can draw her chat as a timeline to scale (and her PPV ladder prices on it).
    const ladder=(cfg.funnelSteps?.length?cfg.funnelSteps:[12,18,27,40,60].map(priceUsd=>({kind:'ppv' as const,priceUsd}))).filter(st=>st.kind==='ppv'&&st.priceUsd).map(st=>st.priceUsd as number);
    return {moments:VOICE_MOMENTS,guide:VOICE_GUIDE,stages:VOICE_STAGES.map(st=>({...st,when:when[st.id]})),pacing:{rapportTurns:p.rapportTurns,firstPpvFloor:p.firstPpvFloor,hotTurns:p.hotTurns,nudgeWindow:window,aggro:cfg.aggroMult??1,ladder},levels:VOICE_LEVELS,level:voiceLevelOf(cfg.aggroMult)};
  });
  app.get('/api/creators/:id/fans/:fanId/dossier',async(req:any)=>{engine.creator(req.params.id);return fanDossier(engine,req.params.id,req.params.fanId);});
  app.get('/api/creators/:id/customs',async(req:any)=>{engine.creator(req.params.id);return listCustoms(engine,req.params.id);});
  app.post('/api/creators/:id/customs',async(req:any)=>{engine.creator(req.params.id);const body=z.object({fanId:z.string().min(1).max(200),fanName:z.string().max(200).optional(),type:z.string().min(1).max(40),priceUsd:z.number().min(0).max(100000).optional(),request:z.string().min(1).max(1000)}).strict().parse(req.body);return {ok:true,custom:createCustom(engine,req.params.id,body)};});
  app.patch('/api/customs/:id',async(req:any)=>{const {status}=z.object({status:z.enum(CUSTOM_STATUSES as [CustomStatus,...CustomStatus[]])}).strict().parse(req.body);return updateCustomStatus(engine,req.params.id,status);});
  app.get('/api/preferences',async()=>store.get('meta','preferences')??{defaultNickname:'babe'});
  app.put('/api/preferences',async(req)=>{const settings=z.object({defaultNickname:z.string().max(100).optional()}).passthrough().parse(req.body);const previous=store.get<Record<string,unknown>>('meta','preferences');const prefs={...previous,...settings};if(settings.defaultNickname!==undefined&&settings.defaultNickname!==previous?.defaultNickname)engine.invalidate();store.put('meta','preferences',prefs);return prefs;});
  app.get('/api/sensitive-words',async()=>store.get('meta','sensitiveWords')??[]);
  app.put('/api/sensitive-words',async(req)=>{const words=z.array(z.any()).max(500).parse(req.body);store.put('meta','sensitiveWords',words);engine.invalidate();store.audit('sensitive_words_changed',{count:words.length});return words;});
  app.get('/api/conversations',async()=>store.all<Conversation>('conversation').sort((a,b)=>b.updatedAt-a.updatedAt).map(c=>({...c,state:{...c.state,stage:engine.decision(c.id).stage}})));
  app.post('/api/conversations',async(req)=>createConversation(z.object({creatorId:z.string(),fan:fanSchema,mode:z.enum(['review','auto']).default('review'),playground:z.object({placeholders:z.boolean(),config:configSchema.optional()}).optional()}).parse(req.body)));
  function createConversation(body:{creatorId:string;fan:Fan;mode:'review'|'auto';playground?:{placeholders:boolean;config?:object;auto?:AutoFan}}):Conversation{const c=engine.creator(body.creatorId);const conv:Conversation={id:randomUUID(),creatorId:c.id,fan:body.fan,mode:body.mode,state:INITIAL_STATE(),revision:1,controlEpoch:1,paused:false,takeover:false,updatedAt:engine.now(),...(body.playground?{playground:{...body.playground,
    // A creator who sells by her own scripts only (vault auto-select off, a script with items) tests exactly like live: no stand-in PPVs, which would also
    // switch auto-select on for the chat (owner 2026-10-12, scripts-only launch). The switch in the chat still turns them on.
    placeholders:body.playground.placeholders&&!(c.config.vaultAutoSelect===false&&(store.get<Script[]>('scripts',c.id)??[]).some(x=>x.active&&x.aiMode&&x.templates.some(t=>t.media.length)))} as Conversation['playground']}:{})};store.put('conversation',conv.id,conv,c.id);store.audit('test_conversation_created',{conversationId:conv.id},c.id);return conv;}
  // Auto fans (server/auto-qa.ts, owner 2026-10-12): a sim fan plays Playground chats to a checkpoint for the owner to take over,
  // or a rapport run for the owner to watch and flag. Same message and purchase paths as the Playground.
  const autoQa=new AutoQa(engine,{
    create:(creatorId,name,auto,config)=>createConversation({creatorId,fan:{name,nickname:'',lists:[],timezone:'America/Chicago',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},mode:'auto',playground:{placeholders:true,auto,...(config?{config}:{})}}),
    ingest:(id,content)=>ingestMessage(id,{content,eventId:randomUUID(),role:'fan',autoGenerate:true,source:'model',pipeline:'two_layer'}).error,
    purchase:(id,messageId)=>{confirmPurchase(id,messageId);}});
  app.post('/api/creators/:id/auto-qa',async(req:any)=>{const {kind,runs}=z.object({kind:z.enum(['selling','rapport','ppv']),
    // Chosen fans (QA 2026-10-13): his kind, how long (up to 60 messages) and test settings for that chat only.
    runs:z.array(z.object({persona:z.enum(Object.keys(AUTO_PERSONAS) as [string,...string[]]),turns:z.number().int().min(4).max(60),until:z.enum(['turns','free_pic','first_ppv','first_unlock']).default('turns'),config:configSchema.partial().optional()})).min(1).max(8).optional()}).parse(req.body);const p=engine.provider();if(!p.enabled||!p.key)throw new Error('Connect the AI model first (Settings → AI connection)');return autoQa.start(engine.creator(req.params.id).id,kind,runs as Run[]|undefined);});
  app.post('/api/conversations/:id/auto-qa/stop',async(req:any)=>{autoQa.stop(engine.conversation(req.params.id).id);return {ok:true};});
  app.get('/api/conversations/:id',async(req:any)=>{const conv=engine.conversation(req.params.id),decision=engine.decision(conv.id);return {tracker:funnelTracker(conv,effectiveConfig(engine.creatorFor(conv).config,conv.fan.lists),decision),conversation:{...conv,state:{...conv.state,stage:decision.stage}},messages:engine.messages(conv.id),jobs:store.all<Job>('job',conv.creatorId).filter(j=>j.conversationId===conv.id),memory:store.all<MemoryFact>('memory',conv.creatorId).filter(m=>m.conversationId===conv.id),decision,config:engine.creator(conv.creatorId).config,context:engine.context(conv,engine.creator(conv.creatorId),decision,conv.state.brain),brainContext:brainContext(engine,conv.id),brainEnabled:provider().brain?.enabled??false,feedback:store.all<QaFeedback>('qa_feedback',conv.creatorId).filter(f=>f.conversationId===conv.id),replies:Object.fromEntries(replyInfos(engine,conv)),progress:chatProgress(conv)};});
  /**
   * The chat's funnel at a glance (owner 2026-10-13: "on message i need to tell if the fan is in which stage, which funnel pace,
   * and the AI notes"): the stage, her Funnel pacing against this chat, how she read his last turn and her last move. Light
   * enough to poll beside a live chat (no prompt, no message list).
   */
  app.get('/api/conversations/:id/funnel',async(req:any)=>{
    const conv=engine.conversation(req.params.id),decision=engine.decision(conv.id),cfg=effectiveConfig(engine.creatorFor(conv).config,conv.fan.lists);
    const jobs=store.byConversation<Job>('job',conv.id).sort((x,y)=>y.createdAt-x.createdAt),s=conv.state,b=s.brain;
    const last=jobs.find(j=>(j.kind==='reply'||j.kind==='addon')&&j.status==='sent'&&(j.talkLine||j.talkMove));
    return {stage:decision.stage,label:decision.funnel?.label??STAGE_LABELS[decision.stage]??decision.stage,funnel:decision.funnel,
      offer:decision.offer?{price:decision.offer.price}:undefined,upcoming:(decision.upcoming?.media??[]).map(m=>m.name).filter(Boolean),reasons:decision.reasons.slice(-5),handoff:decision.handoff,
      tracker:funnelTracker(conv,cfg,decision),progress:chatProgress(conv),
      state:{turns:s.turns,heat:s.heat??0,sessionHeat:s.sessionHeat??0,pending:!!s.pendingOfferId,purchases:s.purchases??0},
      read:b?{intent:b.intent,heat:b.heat,engagement:b.engagement,mood:b.mood}:undefined,
      last:last?{kind:last.kind,move:last.talkMove,line:(last.talkLine??'').replace(/^This turn \(the Director's plan, in your own words\): /,'').slice(0,280),at:last.createdAt}:undefined,
      later:jobs.filter(j=>j.status==='scheduled').map(j=>j.kind==='addon'?'second thought':j.kind==='ping'?'"u there?" if he goes quiet':j.checkBack||j.promised?'checking back when he said':'check-in if he stays quiet'),
      // What he was already sent (the Vault window puts the rest first, like Fanvue's "Not sent to him before").
      sentMediaIds:[...new Set([...(s.offers??[]).flatMap(o=>o.mediaIds),...(s.seenMediaIds??[])])],
      mode:conv.mode,paused:conv.paused,takeover:conv.takeover};
  });
  /** Where the chat is on her way to the first sale, for the Why panel: what she knows about him, her flirt, his warmth, the free one. */
  function chatProgress(conv:Conversation){
    const s=conv.state,cfg=effectiveConfig(engine.creatorFor(conv).config,conv.fan.lists),aggro=Math.max(0.5,cfg.aggroMult??1);
    const facts=store.all<MemoryFact>('memory',conv.creatorId).filter(m=>m.conversationId===conv.id&&m.accepted&&m.kind!=='event'&&m.kind!=='joke');
    return {knows:knowsHim(facts),stories:Math.min(2,s.fanProfile?.shares??0),need:rapportNeed(cfg.aggroMult),flirtOpened:(s.fanProfile?.probes??0)>0,
      warmTurns:Math.max(s.heatedSinceResolve??0,s.interestTurns??0),warmNeed:Math.min(4,Math.max(1,Math.round(2/aggro))),
      freebieSent:!!s.freebie,firstPpvSent:!!s.firstOfferSent,purchases:s.purchases??0,turns:s.turns};
  }
  // Owner QA in the Playground: 👍 / 🚩 on one of her replies, saved with a snapshot of what was behind it (server/qa-feedback.ts).
  app.post('/api/conversations/:id/feedback',async(req:any)=>{
    const body=z.object({jobId:z.string().min(1),kind:z.enum(['like','flag']),tags:z.array(z.string().max(40)).max(12).default([]),note:z.string().max(2000).optional(),better:z.string().max(2000).optional()}).parse(req.body);
    const conv=engine.conversation(req.params.id),saved=qaFeedback(engine,conv,body);
    store.put('qa_feedback',saved.id,saved,conv.creatorId);store.audit('qa_feedback',{conversationId:conv.id,jobId:saved.jobId,kind:saved.kind},conv.creatorId);return saved;
  });
  app.delete('/api/conversations/:id/feedback/:jobId',async(req:any)=>{
    const conv=engine.conversation(req.params.id),f=store.get<QaFeedback>('qa_feedback',req.params.jobId);
    if(f?.conversationId===conv.id)store.remove('qa_feedback',f.id);return {ok:true};
  });
  app.get('/api/feedback',async(req:any)=>store.all<QaFeedback>('qa_feedback',typeof req.query.creatorId==='string'?req.query.creatorId:undefined).sort((a,b)=>b.at-a.at));
  // Playground: "New context" moves the chat back in time, so his next message starts a new session (welcome back, re-offers).
  app.post('/api/conversations/:id/new-context',async(req:any)=>{const {hours}=z.object({hours:z.number().min(6).max(24*14).default(8)}).parse(req.body??{}),conv=engine.conversation(req.params.id);if(!conv.playground)throw new Error('Only Playground chats can jump ahead');const shift=hours*3600_000;engine.invalidate(conv.id);store.transaction(()=>{for(const m of engine.messages(conv.id)){m.at-=shift;store.put('message',m.id,m,conv.creatorId);}if(conv.state.lastFanAt)conv.state.lastFanAt-=shift;for(const o of conv.state.offers??[]){o.sentAt-=shift;if(o.resolvedAt)o.resolvedAt-=shift;}conv.revision++;conv.updatedAt=engine.now();store.put('conversation',conv.id,conv,conv.creatorId);});store.audit('playground_new_context',{conversationId:conv.id,hours},conv.creatorId);return {ok:true};});
  app.patch('/api/conversations/:id',async(req:any)=>{const body=z.object({fan:fanSchema.optional(),paused:z.boolean().optional(),takeover:z.boolean().optional(),mode:z.enum(['review','auto']).optional(),playground:z.object({placeholders:z.boolean(),config:configSchema.optional()}).optional()}).parse(req.body),conv=engine.conversation(req.params.id);if(body.playground&&!conv.playground)throw new Error('Only Playground chats have placeholders');
    // What he spent on her page is set by the platform for a real fan; only a Playground test fan takes it from here.
    if(body.fan&&!conv.playground)body.fan.spentUsd=conv.fan.spentUsd;engine.invalidate(conv.id);Object.assign(conv,body);conv.revision++;conv.controlEpoch++;conv.updatedAt=engine.now();store.put('conversation',conv.id,conv,conv.creatorId);store.audit('conversation_controls_changed',{conversationId:conv.id,paused:conv.paused,takeover:conv.takeover,mode:conv.mode},conv.creatorId);return conv;});
  const messageSchema=z.object({content:z.string().min(1).max(12000),eventId:z.string().min(1).max(200),role:z.enum(['fan','human']).default('fan'),engagement:z.enum(['auto','warm','neutral','cold']).default('auto'),autoGenerate:z.boolean().default(false),source:z.enum(['model','replay']).default('model'),pipeline:z.enum(['two_layer','legacy']).optional()});
  /**
   * One inbound event for a conversation (fan or human operator), shared by the HTTP route and the Stacked sync.
   * `historical` imports earlier platform history: it records the message and counts fan turns, but a creator-side
   * message is not treated as a fresh human takeover and nothing is generated.
   */
  function ingestMessage(conversationId:string,input:z.input<typeof messageSchema>&{at?:number;platformMessageId?:string;historical?:boolean;mass?:MassInfo}){
    const body=messageSchema.parse(input);
    let conv=engine.conversation(conversationId);const old=store.event(conv.id,body.eventId);if(old)return {message:store.get<Message>('message',old)!,duplicate:true as const,error:undefined};
    engine.invalidate(conv.id);
    const at=input.at??engine.now();
    const message:Message={id:randomUUID(),conversationId:conv.id,role:body.role,content:body.content,at,status:body.role==='fan'?'received':'local_accepted',eventId:body.eventId,engagement:body.engagement,resolvedEngagement:body.engagement==='auto'?undefined:body.engagement,signalApplied:body.engagement!=="auto",signalSource:body.engagement==="auto"?undefined:"operator",sequence:engine.nextSequence(conv.id),...(input.platformMessageId?{platformMessageId:input.platformMessageId}:{})};
    store.transaction(()=>{
      if(body.role==='fan'){conv=ingestEngagement(conv,body.engagement,at,body.content);conv.state.lastFanAt=at;if(body.pipeline==='two_layer'||provider().brain?.enabled)conv.state.signalMode='two_layer';}
      // Her mass message is part of the chat, not a person taking over; a mass PPV is a waiting PPV the funnel knows.
      else if(input.mass){
        conv.state.replied=true;
        const ppv=input.mass.ppv;
        if(ppv&&ppv.unitAmount>0){
          const vault=engine.catalog(conv.creatorId);
          message.offer={price:ppv.unitAmount/100,origin:'mass',media:ppv.assetPublicIds.map(id=>vault.find(m=>m.id===id)??({id,name:'',type:'photo'} as Media))};
          normalizeState(conv.state,id=>store.get<Message>('message',id));
          onMassPpv(conv.state,message.id,{price:ppv.unitAmount/100,mediaIds:ppv.assetPublicIds,externalId:ppv.ppvMessagePublicId,unitAmountGross:ppv.unitAmountGross,currency:ppv.currency},at);
        }
        store.audit('mass_message_received',{conversationId:conv.id,massMessageId:input.mass.massMessageId,paid:!!ppv},conv.creatorId);
      }
      else if(!input.historical){onOutbound(conv.state);conv.takeover=true;conv.controlEpoch++;conv.revision++;}
      // Her side of synced history still ends his turn: his next message is a new one.
      else conv.state.replied=true;
      if(body.role==='fan'){
        if(/\b(?:stop messaging me|do not message me|don't message me|leave me alone)\b/i.test(body.content)){conv.fan.consent='withdrawn';conv.paused=true;conv.takeover=true;conv.controlEpoch++;}
        const concern=safety(body.content);
        if(concern){conv.takeover=true;conv.paused=true;if(concern.startsWith('Age concern'))conv.fan.ageStatus='underage';conv.controlEpoch++;store.audit('safety_handoff',{conversationId:conv.id,reason:concern},conv.creatorId);engine.notify(conv,{type:'safety',reason:concern});}
      }
      // Her notes on him, every message of his (server/notes.ts): his job, where he is from, hobbies, name, age, pets.
      if(body.role==='fan')takeNotes(store,conv,body.content,message.id,at);
      conv.updatedAt=engine.now();store.put('message',message.id,message,conv.creatorId);store.addEvent(conv.id,body.eventId,message.id);store.put('conversation',conv.id,conv,conv.creatorId);store.audit('message_received',{conversationId:conv.id,messageId:message.id,role:message.role},conv.creatorId);
    });
    // A real fan wrote (Phone app → "A fan writes", off unless turned on): his name only, never his message.
    if(body.role==='fan'&&!input.historical&&conv.platform)void phone.send('fan_wrote',chatTeam(),{title:`${conv.fan.nickname||conv.fan.name||'A fan'} wrote`,body:'Open the chat',url:'/',tag:`conv-${conv.id}`}).catch(()=>{});
    let error:string|undefined;if(body.autoGenerate&&body.role==='fan'&&!input.historical)try{engine.queue(conv.id,body.source,undefined,undefined,body.pipeline,'reply',true);}catch(err){error=(err as Error).message;}
    return {message,duplicate:false as const,error};
  }
  /** A confirmed unlock: the local simulator or a matched Stacked payment. Idempotent per offer message. */
  function confirmPurchase(conversationId:string,messageId:string,source:{simulated:boolean;transactionId?:string;confidence?:string}={simulated:true}){
    const conv=engine.conversation(conversationId),message=store.get<Message>('message',messageId);
    if(!message||message.conversationId!==conv.id||!message.offer||message.offer.price<=0)throw new Error('No paid offer to unlock');
    if(store.get('purchase',messageId))return {ok:true,duplicate:true};
    engine.invalidate(conv.id);
    store.transaction(()=>{
      normalizeState(conv.state,id=>store.get<Message>('message',id));onPurchase(conv.state,message,engine.now(),engine.scripts(conv.creatorId));
      conv.revision++;conv.updatedAt=engine.now();store.put('conversation',conv.id,conv,conv.creatorId);
      store.put('purchase',messageId,{messageId,conversationId:conv.id,price:message.offer!.price,at:engine.now(),...source},conv.creatorId);
      if(!source.simulated){const f=realFan(conv.id);if(f)void phone.send('ppv_sold',chatTeam(),{title:`PPV sold · $${message.offer!.price}`,body:`${f.fan} unlocked it`,url:'/',tag:`sale-${messageId}`}).catch(()=>{});}
      store.audit(source.simulated?'simulated_purchase_confirmed':'platform_purchase_confirmed',{conversationId:conv.id,messageId,price:message.offer!.price,transactionId:source.transactionId,confidence:source.confidence},conv.creatorId);
    });
    // Live learning (server/live-learning.ts): a real fan's unlock teaches her playbook (a simulated one never does).
    learnLive(store,conv,engine.now());
    // Her instant thank-you (owner 2026-10-11), unless he is mid-chat.
    try{engine.thankSoon(conv.id);}catch(error){store.audit('thanks_not_scheduled',{conversationId:conv.id,reason:(error as Error).message},conv.creatorId);}
    return {ok:true,duplicate:false};
  }
  /** A tip from him (Stacked transaction, or the Playground's simulate-tip): counts as buying, and she thanks him. */
  function recordTip(conversationId:string,amountUsd:number,source:{simulated:boolean;transactionId?:string}={simulated:true}){
    const conv=engine.conversation(conversationId);
    if(source.transactionId&&store.get('tip',source.transactionId))return {ok:true,duplicate:true};
    engine.invalidate(conv.id);
    store.transaction(()=>{
      onTip(conv.state,amountUsd,engine.now());conv.revision++;conv.updatedAt=engine.now();store.put('conversation',conv.id,conv,conv.creatorId);
      store.put('tip',source.transactionId??randomUUID(),{conversationId:conv.id,amountUsd,at:engine.now(),...source},conv.creatorId);
      store.audit(source.simulated?'simulated_tip':'platform_tip',{conversationId:conv.id,amountUsd,transactionId:source.transactionId},conv.creatorId);
    });
    try{engine.thankSoon(conv.id,amountUsd);}catch(error){store.audit('thanks_not_scheduled',{conversationId:conv.id,reason:(error as Error).message},conv.creatorId);}
    return {ok:true,duplicate:false};
  }
  app.post('/api/conversations/:id/messages',async(req:any)=>ingestMessage(req.params.id,req.body));
  app.post('/api/conversations/:id/draft',async(req:any)=>{const body=z.object({source:z.enum(['model','replay']),scriptId:z.string().optional(),requestId:z.string().min(1).max(200).optional(),pipeline:z.enum(['two_layer','legacy']).optional()}).parse(req.body);return engine.queue(req.params.id,body.source,body.scriptId,body.requestId,body.pipeline);});
  // Reply suggestions above the message box (owner 2026-10-13): 3 lines in her voice, never sent by themselves.
  app.post('/api/conversations/:id/suggest',async(req:any)=>({suggestions:await suggestReplies(engine,req.params.id)}));
  // The Tools panel's Nickname card: what the team (and the AI) call him, on any channel.
  app.patch('/api/conversations/:id/nickname',async(req:any)=>{const b=z.object({nickname:z.string().max(60)}).strict().parse(req.body??{});const c=engine.conversation(req.params.id);
    c.fan={...c.fan,nickname:b.nickname.trim()};c.revision++;store.put('conversation',c.id,c,c.creatorId);return {ok:true,nickname:c.fan.nickname};});
  app.get('/api/conversations/:id/summary',async(req:any)=>{const c=engine.conversation(req.params.id);return {summary:store.get('chat_summary',c.id)??null};});
  app.post('/api/conversations/:id/summary',async(req:any)=>{const b=z.object({window:z.enum(['24h','7d','all']).default('24h')}).strict().parse(req.body??{});return {summary:await summarizeChat(engine,req.params.id,b.window)};});
  app.post('/api/jobs/:id/approve',async(req:any)=>{const body=z.object({content:z.string().max(8000).optional()}).parse(req.body??{});return engine.approve(req.params.id,body.content);});
  app.post('/api/jobs/:id/reject',async(req:any)=>{const job=store.get<Job>('job',req.params.id);if(!job)throw new Error('Draft not found');if(job.status==='sent')throw new Error('Already accepted locally');engine.controllers.get(job.id)?.abort();job.status='rejected';store.put('job',job.id,job,engine.conversation(job.conversationId).creatorId);return job;});
  app.post('/api/conversations/:id/purchase',async(req:any)=>{const {messageId}=z.object({messageId:z.string()}).parse(req.body);return confirmPurchase(req.params.id,messageId);});
  // Playground / QA: simulate a tip from him (a real one comes from the platform's transactions).
  app.post('/api/conversations/:id/tip',async(req:any)=>{const {amountUsd}=z.object({amountUsd:z.number().positive().max(10000)}).parse(req.body);return recordTip(req.params.id,amountUsd);});
  // Integration keys (server/keys.ts): pasted in Settings → Connections, encrypted, read on every use (a new key works without a
  // restart); the server environment is the fallback. Nothing here returns a key.
  const keys=new Keys(store,options.keysFile,{...Object.fromEntries(Object.entries(process.env).filter(([k])=>k.startsWith('FANVUE_'))),
    STACKED_API_KEY:options.stackedKey,TELEGRAM_BOT_TOKEN:options.telegramToken,DROPFANS_API_KEY:options.dropfansKey,WAVESPEED_API_KEY:options.wavespeedKey});
  const keyOr=(name:KeyName)=>()=>keys.get(name)??'';
  // Settings → Prompts (owner 2026-10-13: "expose the writer prompt, and all of the engine prompt", view and edit, admin only): the
  // engine's fixed prompts with edit and reset, and the full prompts of the last reply (read-only; built per reply).
  // The prompts are one shared base for every workspace in this process (module state in prompts.ts): only the main workspace
  // loads and edits them, so a creator account can never change (or reset) the owner's prompts.
  if(!options.tenant)loadPrompts(store);
  const sharedBase=(reply:any)=>{if(!options.tenant)return false;reply.code(403).send({error:'Prompts come from the HoleAI base: only the HoleAI owner can change them'});return true;};
  const ownerOnly=(req:any,reply:any)=>{if(me(req).role==='owner')return false;reply.code(403).send({error:'Only the owner can open prompts'});return true;};
  app.get('/api/prompts',async(req:any,reply)=>ownerOnly(req,reply)?reply:listPrompts());
  app.get('/api/prompts/last',async(req:any,reply)=>{if(ownerOnly(req,reply))return reply;const id=typeof req.query?.creatorId==='string'?req.query.creatorId:'';
    return engine.lastPrompts.get(id)??[...engine.lastPrompts.values()].sort((a,b)=>b.at-a.at)[0]??{};});
  app.put('/api/prompts/:id',async(req:any,reply)=>{if(ownerOnly(req,reply)||sharedBase(reply))return reply;const {text}=z.object({text:z.string().max(30000)}).strict().parse(req.body);
    savePrompt(store,req.params.id,text);return listPrompts().find(p=>p.id===req.params.id);});
  app.delete('/api/prompts/:id',async(req:any,reply)=>{if(ownerOnly(req,reply)||sharedBase(reply))return reply;resetPrompt(store,req.params.id);return listPrompts().find(p=>p.id===req.params.id);});
  // Learning loop (dev list #1): a prompt version tried on a share of fans, compared with the rest, then adopted or stopped.
  app.post('/api/prompts/:id/experiment',async(req:any,reply)=>{if(ownerOnly(req,reply)||sharedBase(reply))return reply;const b=z.object({text:z.string().max(30000),share:z.number().min(0.05).max(0.5).optional()}).strict().parse(req.body);startExperiment(store,req.params.id,b.text,b.share);return listPrompts().find(p=>p.id===req.params.id);});
  app.delete('/api/prompts/:id/experiment',async(req:any,reply)=>{if(ownerOnly(req,reply)||sharedBase(reply))return reply;stopExperiment(store,req.params.id);return listPrompts().find(p=>p.id===req.params.id);});
  app.post('/api/prompts/:id/experiment/adopt',async(req:any,reply)=>{if(ownerOnly(req,reply)||sharedBase(reply))return reply;stopExperiment(store,req.params.id,true);return listPrompts().find(p=>p.id===req.params.id);});
  // How she does with real fans (counts and rates only).
  app.get('/api/learning',async(req:any)=>learningReport(store,{days:Math.min(365,Math.max(1,Number(req.query?.days)||30))}));
  // The weekly cycle (server/learn-cycle.ts): this week, the lines waiting for you, grouped flags, versions with undo, the trend.
  app.get('/api/learning/cycle',async()=>({week:thisWeek(store),versions:versions(store),trend:trend(store)}));
  app.post('/api/learning/queue/:id',async(req:any)=>{const {approve}=z.object({approve:z.boolean()}).strict().parse(req.body??{});return decideQueue(store,req.params.id,approve);});
  app.post('/api/learning/versions/:id/undo',async(req:any,reply)=>{if(ownerOnly(req,reply))return reply;return undoVersion(store,req.params.id);});
  app.post('/api/learning/cycle/run',async()=>learningCycle(store,Date.now(),!options.tenant));
  // Layer 3 (server/network.ts): this account's anonymous numbers, and its owner's choice to share them (off by default).
  app.get('/api/network/share',async()=>({...shareOf(store),tenant:!!options.tenant,mine:patternsOf(store)??null,minimum:{fans:MIN_FANS,offers:MIN_OFFERS}}));
  app.put('/api/network/share',async(req:any,reply)=>{if(me(req).role!=='owner')return reply.code(403).send({error:"Only this account's owner can choose to share"});if(!options.tenant)return reply.code(400).send({error:'The HoleAI base is this workspace: there is nothing to share'});
    const {on}=z.object({on:z.boolean()}).strict().parse(req.body??{});const next={on,at:Date.now()};store.put('meta',SHARE_KEY,next);store.audit('network_share_changed',{on});return next;});
  // Outreach (dev list #6): fans gone quiet, and mass message drafts in her voice (a person picks one and sends it).
  app.get('/api/outreach/quiet',async(req:any)=>({fans:quietFans(store,{creatorId:typeof req.query?.creatorId==='string'?req.query.creatorId:undefined}).slice(0,200)}));
  app.post('/api/outreach/draft',async(req:any)=>{const b=z.object({creatorId:z.string().min(1).max(100),kind:z.enum(Object.keys(MASS_KINDS) as [MassKind,...MassKind[]]),about:z.string().max(1200).optional(),price:z.number().min(1).max(1000).optional()}).strict().parse(req.body);
    return {drafts:await draftMass(engine,b.creatorId,b)};});
  // Stacked: live sending defaults to off (dry run).
  const stackedFetch=options.stackedFetch??fetch,stackedBase=options.stackedBaseUrl??'https://api.stacked.com';
  const stackedApi=new StackedClient(stackedBase,keyOr('stacked'),(url,init)=>stackedFetch(url,init));
  const stackedClient=()=>keys.get('stacked')?stackedApi:undefined;
  // Settings → Connections. The owner (admin) sees and sets the workspace keys; a member sees and sets only her own Stacked and
  // WaveSpeed keys. Values go in, never out: a status is "set", where from, and the last 4 characters.
  const keyScope=(req:any)=>{const u=me(req);return u.role==='owner'?'workspace':`user:${u.id}`;};
  const keyName=(req:any):KeyName=>{const n=String(req.params.name);if(!isKeyName(n))throw new Error('Unknown key');
    if(me(req).role!=='owner'&&!MEMBER_KEYS.includes(n))throw new Error('Only the owner can change that key');return n;};
  const keyOf=(req:any,name:KeyName)=>{const u=me(req);return u.role==='owner'?keys.get(name):keys.getOwn(name,u.id);};
  app.get('/api/keys',async(req:any)=>{const u=me(req);
    if(u.role!=='owner')return {admin:false,keys:keys.status(`user:${u.id}`),soon:MEMBER_SOON};
    return {admin:true,keys:keys.status(),soon:MEMBER_SOON,members:users(store).filter(x=>x.role==='member').map(x=>({id:x.id,name:x.name,
      keys:keys.status(`user:${x.id}`).map(k=>({name:k.name,label:k.label,set:k.source==='app'}))}))};});
  app.put('/api/keys/:name',async(req:any)=>{const name=keyName(req),scope=keyScope(req),{value}=z.object({value:z.string().min(1).max(4000)}).strict().parse(req.body);
    keys.set(name,value,scope);store.audit('key_set',{name,userId:me(req).id,member:scope!=='workspace'});return keys.status(scope).find(k=>k.name===name);});
  app.delete('/api/keys/:name',async(req:any)=>{const name=keyName(req),scope=keyScope(req);keys.remove(name,scope);store.audit('key_removed',{name,userId:me(req).id,member:scope!=='workspace'});return keys.status(scope).find(k=>k.name===name);});
  // Setup page keys (owner 2026-10-19: "all of the api keys are inserted during the setup page"): the Marketing Setup page saves
  // keys through HoleAI on the Marketing domain (marketing-sso.ts /__holeai/keys), which calls these in process only (SETUP_SECRET),
  // as the signed-in person, with the same rules as Settings → Connections. Values go in, never out.
  const setupUser=(req:any)=>{const given=String(req.headers['x-holeai-setup']??'');
    if(given.length!==SETUP_SECRET.length||!timingSafeEqual(Buffer.from(given),Buffer.from(SETUP_SECRET)))return undefined;
    const a=userById(store,String(req.headers['x-holeai-user']??''));return a&&!a.disabled?a:undefined;};
  app.get('/api/internal/setup-keys',async(req:any,reply:any)=>{const u=setupUser(req);if(!u)return reply.code(403).send({error:'Not allowed'});
    const scope=u.role==='owner'?'workspace':`user:${u.id}`,st=keys.status(scope);
    const k=(n:string,label:string)=>{const x=st.find(s=>s.name===n);return {name:n,label,set:!!x&&x.source!=='none',last4:x?.last4??null,editable:true};};
    return {admin:u.role==='owner',keys:[k('wavespeed','WaveSpeed API key (Generate: Seedance, WAN, GPT Image, Nano Banana, ElevenLabs voices)'),
      k('stacked','Stacked API key (Chatting: fans, vault, sending)'),
      {name:'ai',label:'AI key (the Chatting writer)',set:!!provider().key,last4:null,editable:u.role==='owner'}]};});
  app.put('/api/internal/setup-keys/:name',async(req:any,reply:any)=>{const u=setupUser(req);if(!u)return reply.code(403).send({error:'Not allowed'});
    const name=String(req.params.name),{value}=z.object({value:z.string().trim().min(8).max(4000)}).strict().parse(req.body);
    if(name==='ai'){if(u.role!=='owner')return reply.code(403).send({error:'Only the owner can change the AI key'});
      engine.invalidate();store.put('secret','provider',{...provider(),key:value});store.audit('provider_key_set',{userId:u.id,via:'marketing-setup'});
      return {name,set:true,last4:null};}
    if(name!=='wavespeed'&&name!=='stacked')return reply.code(400).send({error:'Unknown key'});
    const scope=u.role==='owner'?'workspace':`user:${u.id}`;keys.set(name,value,scope);
    store.audit('key_set',{name,userId:u.id,member:scope!=='workspace',via:'marketing-setup'});
    return {name,set:true,last4:keys.status(scope).find(s=>s.name===name)?.last4??null};});
  // "Test": one read-only call with the key in use (Stacked: who the key belongs to; WaveSpeed: its model list; Telegram: the bot).
  app.post('/api/keys/:name/test',async(req:any)=>{const name=keyName(req),key=keyOf(req,name);if(!key)throw new Error('No key set');
    try{
      if(name==='stacked'){const r:any=await new StackedClient(stackedBase,()=>key,(url,init)=>stackedFetch(url,init)).me();const d=r?.data??r;return {ok:true,detail:`Stacked account ${d?.name??d?.account??'connected'}`};}
      if(name==='wavespeed'){const n=(await new WaveSpeed(()=>key,options.wavespeedFetch as any).models(true)).length;return {ok:true,detail:`${n} models available`};}
      if(name==='telegram'){const b=await new TelegramBot(()=>key,options.telegramFetch,options.telegramBaseUrl).me();return {ok:true,detail:`Bot @${b.username}`};}
      return {ok:true,detail:'Saved. This one is checked when it is first used.'};
    }catch(e){return {ok:false,detail:(e as Error).message.slice(0,200)};}
  });
  const sync=new StackedSync(store,engine,{get client(){return stackedClient();},ingest:(id,input)=>ingestMessage(id,input),confirmPurchase:(id,messageId,source)=>confirmPurchase(id,messageId,source),recordTip:(id,amount,source)=>recordTip(id,amount,source)});
  // Telegram (her own account through Telegram Business) with DropFans as the vault and paywall; same pilot and dry-run rules.
  const tgBot=new TelegramBot(keyOr('telegram'),options.telegramFetch,options.telegramBaseUrl),dropfansApi=new DropFansClient(keyOr('dropfans'),options.dropfansFetch,options.dropfansBaseUrl);
  const telegram=new TelegramSync(store,engine,{get bot(){return keys.get('telegram')?tgBot:undefined;},get dropfans(){return keys.get('dropfans')?dropfansApi:undefined;},
    ingest:(id,input)=>ingestMessage(id,input),confirmPurchase:(id,messageId,source)=>confirmPurchase(id,messageId,source),mediaFetch:options.mediaFetch});
  engine.afterDeliver=(job,conv,messages)=>conv.platform?.kind==='telegram'?telegram.enqueue(job,conv,messages):sync.enqueue(job,conv,messages);
  app.get('/api/telegram/status',async()=>telegram.status());
  app.put('/api/telegram/config',async(req)=>{const body=z.object({creatorId:z.string().max(200).optional(),liveSend:z.boolean().optional(),pollSeconds:z.number().int().min(0).max(3600).optional(),
    pilotChats:z.array(z.object({chatId:z.string().trim().regex(/^-?\d{1,20}$/),adultConfirmed:z.literal(true).optional(),note:z.string().max(200).optional()})).max(50).optional(),
    // Once for the account: fans only reach it through her age-gated channel (replaces the tick per chat).
    ageGatedFunnel:z.boolean().optional(),ageGateNote:z.string().max(300).optional()}).strict().parse(req.body);
    if(body.creatorId)engine.creator(body.creatorId);
    const {ageGatedFunnel,ageGateNote,...rest}=body;
    return telegram.saveConfig({...rest,...(ageGatedFunnel===undefined?{}:{ageGate:ageGatedFunnel?{confirmedAt:Date.now(),...(ageGateNote?{note:ageGateNote}:{})}:undefined})});});
  app.post('/api/telegram/vault-sync',async()=>{const r=await telegram.syncVault();void autoDescribe();return r;});
  app.post('/api/telegram/poll',async()=>telegram.poll());
  // Generate mode (owner 2026-10-12: aio.fm's studio in the chatting theme): WaveSpeed models with their live parameter schema, so
  // the controls follow the API; runs belong to the signed-in account. Each account runs on its own WaveSpeed key (a member's own,
  // the owner's workspace key); one client per key, so the day-long model list cache is kept.
  const wsClients=new Map<string,WaveSpeed>();
  const wavespeedFor=(userId:string)=>{const u=userById(store,userId),key=u?.role==='member'?keys.getOwn('wavespeed',u.id):keys.get('wavespeed');if(!key)return undefined;
    let w=wsClients.get(key);if(!w){w=new WaveSpeed(()=>key,options.wavespeedFetch as any);wsClients.set(key,w);}return w;};
  const curated=JSON.parse(readJson(new URL('../shared/generate-models.json',import.meta.url),'utf8')) as {frequentlyUsed:string[];models:{label:string;group:string;modelId:string}[]};
  const view=(m:WsModel,label?:string,group?:string)=>({modelId:m.modelId,label:label??m.name,group:group??m.type,type:m.type,basePrice:m.basePrice,params:m.params,required:m.required});
  app.get('/api/generate/models',async(req:any)=>{
    const wavespeed=wavespeedFor(me(req).id);
    if(!wavespeed)return {configured:false,frequentlyUsed:[],models:[]};
    const all=await wavespeed.models(),byId=new Map(all.map(m=>[m.modelId,m] as const));
    const models=curated.models.flatMap(c=>{const m=byId.get(c.modelId);return m?[view(m,c.label,c.group)]:[];});
    return {configured:true,frequentlyUsed:curated.frequentlyUsed,models,
      ...(req.query?.all?{all:all.map(m=>({modelId:m.modelId,label:m.name,type:m.type,basePrice:m.basePrice}))}:{})};
  });
  app.get('/api/generate/model',async(req:any)=>{
    const wavespeed=wavespeedFor(me(req).id);if(!wavespeed)throw new Error('Add your WaveSpeed API key in Settings → Connections');
    const id=z.string().max(200).parse(req.query?.id),m=(await wavespeed.models()).find(x=>x.modelId===id);if(!m)throw new Error('Unknown model');
    return view(m);
  });
  // Vault, Models, Prompt Library, the Generate recipes and runs (server/generate.ts); files under the data folder.
  // Phone notifications (home-screen app): every team alert goes to the phones of accounts that work in Chatting.
  const phone=createPush(store,options.pushSend);phone.register(app,me);
  const chatTeam=()=>users(store).filter(u=>!u.disabled&&(u.role==='owner'||u.modes.includes('chatting'))).map(u=>u.id);
  engine.onNotify=n=>{const to=chatTeam();if(to.length)void phone.send('alerts',to,alertMessage(n)).catch(()=>{});};
  // Marketing reminders (owner 2026-10-14: "hole.fm marketing can send notifications on the phone app or the PC"): the
  // Marketing dashboard (reels-expert core/notify.py) hands owner reminders here and they reach the same phones and PCs,
  // per each owner's 'marketing' setting. Local callers only (see the onRequest hook) with the shared token.
  app.post('/api/internal/marketing-push',async(req:any,reply:any)=>{
    const token=process.env.MARKETING_PUSH_TOKEN??'',given=String(req.headers['x-internal-token']??'');
    if(token.length<24||given.length!==token.length||!timingSafeEqual(Buffer.from(given),Buffer.from(token)))return reply.code(403).send({error:'Not allowed'});
    const b=z.object({title:z.string().min(1).max(80),body:z.string().max(180),
      url:z.string().max(500).regex(/^https:\/\/(?:dashboard|ai)\.holeacquisition\.com\//).optional(),tag:z.string().max(60).nullable().optional()}).parse(req.body);
    const owners=users(store).filter(u=>!u.disabled&&u.role==='owner').map(u=>u.id);
    return {sent:await phone.send('marketing',owners,{title:b.title,body:b.body,url:b.url??'https://dashboard.holeacquisition.com/',tag:b.tag??undefined})};
  });
  // Real chats only (a Playground test never pings a phone); no chat text on the lock screen.
  const realFan=(conversationId:string)=>{try{const c=engine.conversation(conversationId);return c.platform?{fan:c.fan.nickname||c.fan.name||'A fan',id:c.id}:undefined;}catch{return undefined;}};
  engine.onEvent=e=>{const f=realFan(e.conversationId);if(f)void phone.send('reply_failed',chatTeam(),{title:'A reply failed',body:`${f.fan} · open the chat`,url:'/',tag:`conv-${f.id}`}).catch(()=>{});};
  const generate=createGenerate(store,options.generateDir??mkdtempSync(join(tmpdir(),'holeai-generate-')),wavespeedFor,(options.wavespeedFetch as any)??fetch);generate.register(app,me);
  // Generate → Vault → Send to Stacked vault (aio.fm's "Send to Fanvue or OnlyFans vault"): what she makes lands where the chatbot
  // sells from. A click by the team; Stacked writes follow the dashboard-writes switch (a dry run when it is off).
  app.get('/api/generate/destinations',async()=>({writes:sd.writesOn(),stacked:Object.keys(sync.config().links).map(id=>({id,name:engine.creator(id).name}))}));
  app.post('/api/generate/assets/send-stacked',async(req:any)=>{
    const b=z.object({ids:z.array(z.string().max(80)).min(1).max(50),pageId:z.string().max(200)}).strict().parse(req.body);
    if(!sync.config().links[b.pageId])throw new Error('That page is not linked to Stacked');
    let sent=0,dryRun=false;const failed:string[]=[];
    for(const id of b.ids){try{const r:any=await sd.upload(b.pageId,generate.fileOf(me(req).id,id));if(r?.dryRun)dryRun=true;sent++;}catch(e){failed.push((e as Error).message.slice(0,120));}}
    if(sent&&!dryRun)void sync.sync(b.pageId).catch(()=>store.audit('stacked_sync_failed',{after:'generate_send'},b.pageId));
    store.audit('generate_sent_to_stacked',{count:sent,dryRun,failed:failed.length},b.pageId);
    return {sent,dryRun,failed};
  });
  app.get('/api/telegram/outbox',async()=>store.all('telegram_outbox').slice(-100).reverse());
  // Telegram mode (owner 2026-10-13: "build the telegram mode for the dashboard ... so we could send ppv in chat"): her chats, a
  // chat's messages, her DropFans vault and a person's send (server/telegram-sync.ts sendManual: same drop, blur and Unlock button).
  const tgChats=()=>{const id=telegram.config().creatorId;return id?store.all<Conversation>('conversation',id).filter(c=>c.platform?.kind==='telegram'):[];};
  // Employee Management, for real (server/team.ts): the dashboard's Team page reads and changes these accounts; its scopes are what
  // the server enforces (server/scopes.ts). Someone who is not the owner can only hand out permissions they have themselves.
  const creatorName=(id:string)=>store.get<Creator>('creator',id)?.name??id;
  app.get('/api/team',async()=>teamMembers(store).map(u=>employeeOf(u,creatorName)));
  app.post('/api/team',async(req:any)=>{const b=z.object({id:z.string().max(100).optional(),name:z.string().max(80).optional(),email:z.string().max(120).nullable().optional(),role:z.string().max(20).optional(),
      status:z.string().max(20).optional(),commissionRate:z.number().min(0).max(100).optional(),permissions:z.array(z.string().max(40)).max(60).optional(),accountIds:z.array(z.string().max(200)).max(100).optional()}).passthrough().parse(req.body??{});
    const mine=me(req);if(mine.role!=='owner'){const extra=(b.permissions??[]).filter(p=>isPermission(p)&&!mine.permissions?.includes(p));if(extra.length)throw new Error(`You cannot give permissions you do not have: ${extra.join(', ')}`);
      if(b.id&&userById(store,b.id)?.role==='owner')throw new Error('Only the owner can change the owner');}
    const u=saveEmployee(store,{...b,accountIds:b.accountIds??(req.body?.assignedAccountIds as string[]|undefined)});return {ok:true,id:u.id};});
  app.delete('/api/team/:id',async(req:any)=>{removeEmployee(store,req.params.id);return {ok:true};});
  app.post('/api/team/:id/invite',async(req:any)=>createInvite(store,req.params.id,PUBLIC_HOST||String(req.headers.host??'127.0.0.1')));
  app.delete('/api/team/:id/invite',async(req:any)=>revokeInvite(store,req.params.id));
  app.get('/api/team/metrics',async(req:any)=>teamMetrics(store,String(req.query?.window??'month')));
  app.get('/api/team/shifts',async()=>shifts(store));
  // The invite link (no sign-in): the page, and its form.
  app.get('/invite/:token',async(req:any,reply)=>reply.type('text/html').header('Cache-Control','no-store').send(invitePage(inviteFor(store,String(req.params.token))?.name)));
  app.post('/api/auth/invite',async(req:any)=>{const b=z.object({token:z.string().min(10).max(200),username:z.string().max(32),password:z.string().max(200)}).strict().parse(req.body??{});return acceptInvite(store,b.token,b);});
  app.get('/api/telegram/chats',async()=>tgChats().map(c=>{const last=store.byConversation<Message>('message',c.id).sort((a,b)=>b.at-a.at)[0];
    const spent=(c.state.offers??[]).filter(o=>o.status==='unlocked').reduce((n,o)=>n+o.price,0)+(c.state.tipUsd??0);
    return {id:c.id,name:c.fan.nickname||c.fan.name||'Fan',username:c.platform?.fanUsername,lastAt:last?.at??c.updatedAt,last:last?`${last.role==='fan'?'':'You: '}${last.offer?.price?`[PPV $${last.offer.price}] `:''}${last.content}`.slice(0,90):'',spentUsd:Math.round(spent),needsReply:last?.role==='fan',paused:c.paused,takeover:c.takeover,
      stage:c.state.stage,stageLabel:STAGE_LABELS[c.state.stage]??c.state.stage,heat:c.state.sessionHeat??0,pending:!!c.state.pendingOfferId,purchases:c.state.purchases??0};}).sort((a,b)=>b.lastAt-a.lastAt));
  app.get('/api/telegram/chats/:id/messages',async(req:any)=>{const c=engine.conversation(req.params.id);if(c.platform?.kind!=='telegram')throw new Error('Not a Telegram chat');
    const offers=new Map((c.state.offers??[]).map(o=>[o.messageId,o] as const)),infos=replyInfos(engine,c);
    // Her AI replies carry what each was meant to do (the AI note under it) and the owner's 👍 / 🚩, like the Stacked inbox.
    return {chat:{id:c.id,name:c.fan.nickname||c.fan.name||'Fan',username:c.platform.fanUsername},conversationId:c.id,feedback:store.all<QaFeedback>('qa_feedback',c.creatorId).filter(f=>f.conversationId===c.id),
      messages:engine.messages(c.id).slice(-200).map(m=>({id:m.id,role:m.role,content:m.content,at:m.at,status:m.platformStatus,...(m.jobId?{jobId:m.jobId,...(infos.has(m.jobId)?{info:infos.get(m.jobId)}:{})}:{}),
      ...(m.offer?{offer:{price:m.offer.price,items:m.offer.media.map(x=>({id:x.id,name:x.name,thumb:x.thumb,type:x.type})),bought:offers.get(m.id)?.status==='unlocked'}}:{})}))};});
  // Her synced DropFans items for AI selling on Telegram (new ones arrive unapproved): approve them all, or a few.
  app.post('/api/telegram/vault/approve',async(req:any)=>{const b=z.object({ids:z.array(z.string().max(200)).max(500).optional(),approved:z.boolean()}).strict().parse(req.body??{});
    const id=telegram.config().creatorId;if(!id)throw new Error('Pick her creator in the Telegram card first');const c=engine.creator(id),catalog=engine.catalog(id);let n=0;
    for(const m of catalog)if(m.platform==='dropfans'&&(!b.ids||b.ids.includes(m.id))&&!!m.approved!==b.approved){m.approved=b.approved;n++;}
    engine.invalidate(undefined,c.id);store.put('catalog',c.id,catalog,c.id);c.revision++;store.put('creator',c.id,c,c.id);store.audit('telegram_vault_approved',{count:n,approved:b.approved},c.id);
    return {changed:n,approved:catalog.filter(m=>m.platform==='dropfans'&&m.approved).length,total:catalog.filter(m=>m.platform==='dropfans').length};});
  // His panel in the Telegram inbox (owner 2026-10-13: "show the fan details and spend and A.I stuff like the Stacked chat", laid out
  // like Fanvue's Fan Insights): spending, his details, nickname and notes, and what the AI is doing with him.
  app.get('/api/telegram/chats/:id/panel',async(req:any)=>{const c=engine.conversation(req.params.id);if(c.platform?.kind!=='telegram')throw new Error('Not a Telegram chat');
    const s=c.state,offers=(s.offers??[]).filter(o=>o.price>0),bought=offers.filter(o=>o.status==='unlocked').sort((a,b)=>(b.resolvedAt??0)-(a.resolvedAt??0)),msgs=engine.messages(c.id);
    const ppvSum=bought.reduce((n,o)=>n+o.price,0),tips=s.tipUsd??0,last=bought[0];
    const job=store.byConversation<Job>('job',c.id).filter(j=>(j.kind??'reply')==='reply'&&j.decision).sort((a,b)=>b.createdAt-a.createdAt)[0];
    const read=readFan(s,c.fan,engine.creatorFor(c).config);
    return {fan:{name:c.fan.name,nickname:c.fan.nickname,username:c.platform.fanUsername,note:c.fan.note??'',firstAt:msgs[0]?.at??c.platform.linkedAt,lastFanAt:s.lastFanAt,messages:msgs.filter(m=>m.role==='fan').length},
      spend:{total:Math.round((ppvSum+tips)*100)/100,last:last?{amount:last.price,at:last.resolvedAt}:(s.lastTipAt?{amount:0,at:s.lastTipAt}:null),
        ppv:{count:bought.length,sum:ppvSum,avg:bought.length?Math.round(100*ppvSum/bought.length)/100:0,sent:offers.length},tips:{sum:tips,at:s.lastTipAt}},
      ai:{paused:c.paused,takeover:c.takeover,mode:c.mode,stage:s.stage,heat:s.sessionHeat??0,turns:s.turns,fanType:read,
        waiting:offers.find(o=>o.messageId===s.pendingOfferId&&o.status==='sent')?.price,
        last:job?{at:job.createdAt,stage:job.decision.stage,beat:job.decision.beat,reasons:(job.decision.reasons??[]).slice(-4)}:undefined},
      // What she noted about him (his job, where he is from, plans), for the Notes card's AI tab.
      facts:store.all<MemoryFact>('memory',c.creatorId).filter(m=>m.conversationId===c.id&&m.accepted).map(m=>({key:m.key,value:m.value,kind:m.kind}))};});
  app.patch('/api/telegram/chats/:id/fan',async(req:any)=>{const b=z.object({nickname:z.string().max(60).optional(),note:z.string().max(1000).optional()}).strict().parse(req.body??{});
    const c=engine.conversation(req.params.id);if(c.platform?.kind!=='telegram')throw new Error('Not a Telegram chat');
    c.fan={...c.fan,...(b.nickname!==undefined?{nickname:b.nickname.trim()}:{}),...(b.note!==undefined?{note:b.note.trim()||undefined}:{})};c.revision++;store.put('conversation',c.id,c,c.creatorId);return {ok:true};});
  // Telegram Mode's own centers (owner 2026-10-13: "telegram as a platform, it has its own center"): the dashboard's Fan Center,
  // fan sales and chat feeds for her Telegram page, in the same shapes as a Stacked page's.
  const tgCreator=()=>{const id=telegram.config().creatorId;if(!id)throw new Error('Pick her creator in the Telegram card first');return id;};
  const tgConvs=()=>store.all<Conversation>('conversation',tgCreator()).filter(c=>c.platform?.kind==='telegram');
  app.get('/api/telegram/fan-center',async()=>listFans(engine,tgCreator(),'telegram'));
  app.get('/api/telegram/dash/chats',async()=>tgConvs().map(c=>{const last=engine.messages(c.id).at(-1);return {id:fanKey(c),name:c.fan.nickname||c.fan.name||'Fan',username:c.platform?.fanUsername??'',unread:last?.role==='fan'?1:0,
    lastText:last?.content??'',lastAt:last?new Date(last.at).toISOString():null,lastFromCreator:!!last&&last.role!=='fan',lastIsTip:false,lastMediaCount:last?.offer?.media.length??0,meta:{name:c.fan.name,username:c.platform?.fanUsername??'',lastSeen:c.state.lastFanAt?new Date(c.state.lastFanAt).toISOString():null}};}));
  app.get('/api/telegram/dash/spend',async()=>Object.fromEntries(tgConvs().map(c=>{const bought=(c.state.offers??[]).filter(o=>o.status==='unlocked').sort((a,b)=>(a.resolvedAt??0)-(b.resolvedAt??0)),ppv=bought.reduce((n,o)=>n+o.price,0),tips=c.state.tipUsd??0,top=bought.reduce<typeof bought[number]|undefined>((m,o)=>!m||o.price>m.price?o:m,undefined),last=bought.at(-1);
    return [fanKey(c),{total:ppv+tips,ppvTotal:ppv,ppvCount:bought.length,tipTotal:tips,tipCount:tips?1:0,subTotal:0,count:bought.length+(tips?1:0),highest:top?.price??0,highestAt:top?.resolvedAt?new Date(top.resolvedAt).toISOString():null,highestType:top?'message':null,
      lastAt:last?.resolvedAt?new Date(last.resolvedAt).toISOString():null,lastAmount:last?.price??0,lastType:last?'message':null}];})));
  // Her Telegram page's analytics from real sales only (server/telegram-analytics.ts); it never falls back to sample earnings.
  app.get('/api/telegram/dash/analytics-detail',async(req:any)=>telegramAnalyticsDetail(store,tgCreator(),String(req.query.window??'month')));
  app.get('/api/telegram/dash/fan-sales/:fanId',async(req:any)=>{const c=tgConvs().find(x=>fanKey(x)===req.params.fanId);if(!c)return [];const iso=(n?:number)=>n?new Date(n).toISOString():null;
    return (c.state.offers??[]).filter(o=>o.price>0).map(o=>({id:o.id,at:iso(o.status==='unlocked'?o.resolvedAt:o.sentAt),price:o.price,paid:o.status==='unlocked',media:o.mediaIds.length,text:o.status==='unlocked'?'DropFans drop':'Sent, not bought yet',thumbs:[]}));});
  app.get('/api/telegram/vault',async()=>{const id=telegram.config().creatorId;return id?engine.catalog(id).filter(m=>m.platform==='dropfans').map(m=>({id:m.id,name:m.name,type:m.type,thumb:m.thumb,heat:m.heat,description:m.description,approved:!!m.approved})):[];});
  app.post('/api/telegram/mass',async(req:any)=>{const b=z.object({text:z.string().max(1000).optional(),vaultItemIds:z.array(z.string().max(200)).max(10).optional(),priceUsd:z.number().min(0).max(750).optional()}).strict().parse(req.body??{});
    const sent=telegram.sendMass(b);for(const r of sent)recordSend(store,me(req).id,{conversationId:r.message.conversationId,messageId:r.message.id,kind:b.priceUsd?'ppv':b.vaultItemIds?.length?'media':'text',price:b.priceUsd});
    void telegram.flush().catch(()=>store.audit('telegram_flush_failed'));return {ok:true,chats:sent.length,live:telegram.config().liveSend};});
  app.post('/api/telegram/chats/:id/send',async(req:any)=>{const b=z.object({text:z.string().max(1000).optional(),vaultItemIds:z.array(z.string().max(200)).max(10).optional(),priceUsd:z.number().min(0).max(750).optional()}).strict().parse(req.body??{});
    const r=telegram.sendManual(req.params.id,b);recordSend(store,me(req).id,{conversationId:req.params.id,messageId:r.message.id,kind:b.priceUsd?'ppv':b.vaultItemIds?.length?'media':'text',price:b.priceUsd,creatorId:r.message.conversationId?engine.conversation(req.params.id).creatorId:undefined});void telegram.flush().catch(()=>store.audit('telegram_flush_failed'));return {ok:true,messageId:r.message.id,live:telegram.config().liveSend};});
  app.get('/api/stacked/status',async()=>sync.status());
  app.put('/api/stacked/config',async(req)=>{const body=z.object({links:z.record(z.string(),z.string().min(1).max(200)).optional(),liveSend:z.boolean().optional(),pollSeconds:z.number().int().min(0).max(3600).optional(),pilotFanUserIds:z.array(z.string().trim().min(1).max(200)).max(50).optional(),dashboardWrites:z.boolean().optional()}).strict().parse(req.body);for(const id of Object.keys(body.links??{}))engine.creator(id);
    return sync.saveConfig(body);});
  app.post('/api/stacked/sync',async(req)=>{const {creatorId}=z.object({creatorId:z.string()}).parse(req.body);const r=await sync.sync(creatorId);void autoDescribe();return r;});
  app.post('/api/stacked/poll',async()=>sync.poll());
  app.get('/api/stacked/payments/review',async()=>sync.reviewQueue());
  app.post('/api/stacked/payments/:transactionId/link',async(req:any)=>{const body=z.object({conversationId:z.string(),messageId:z.string()}).parse(req.body);return sync.linkPayment(req.params.transactionId,body.conversationId,body.messageId);});
  app.get('/api/stacked/outbox',async()=>store.all('outbox').slice(-100).reverse());
  // Stacked Mode pages. :id is the local page; every write is a dry run until Dashboard actions are switched on.
  const sd=new StackedDashboard(store,engine,sync,stackedClient,stackedFetch);
  // Marketing Polaris stats (owner 2026-10-14): the Marketing dashboard on this server reads, per tracking link and date window,
  // subscriptions, first buyers and NET (counts and amounts only). Local callers only, same shared token as marketing-push.
  app.get('/api/internal/marketing-stats',async(req:any,reply:any)=>{
    const token=process.env.MARKETING_PUSH_TOKEN??'',given=String(req.headers['x-internal-token']??'');
    if(token.length<24||given.length!==token.length||!timingSafeEqual(Buffer.from(given),Buffer.from(token)))return reply.code(403).send({error:'Not allowed'});
    const q=z.object({creator:z.string().min(3).max(80),start:z.string().datetime(),end:z.string().datetime()}).parse(req.query);
    const creator=engine.creator(q.creator);
    return sd.marketingStats(q.creator,q.start,q.end,whalesOf(creator.config).spendUsd);
  });
  // Her Stacked lists and who is on them, into hole.fm every 10 minutes (and right after a change on the Lists page).
  if(sync.configured){const syncAll=()=>{for(const id of Object.keys(sync.config().links))void sd.syncLists(id).catch(error=>store.audit('stacked_lists_sync_failed',{reason:(error as Error).message.slice(0,160)},id));};
    setTimeout(syncAll,30_000).unref?.();setInterval(syncAll,10*60_000).unref?.();}
  // Director → Stacked fan lists (owner choice: auto-add). When his detected tier or chat style changes he is added to the
  // matching list ("Whales", "Regulars", "Time wasters", "GFE", "Transactional"; created if missing) and taken off only the list
  // HoleAI itself added him to on that dimension. A list the team put him in wins. Pilot fans only; every write goes through
  // the Dashboard actions switch, and with it off the fan panel shows a suggestion instead.
  const listing=new Set<string>();
  engine.afterFanRead=id=>{if(listing.has(id))return;listing.add(id);
    void autoList(id).catch(error=>store.audit('fan_list_auto_failed',{reason:(error as Error).message.slice(0,160)},engine.conversation(id).creatorId)).finally(()=>listing.delete(id));};
  async function autoList(id:string){
    const conv=engine.conversation(id),fanUserId=conv.platform?.fanUserId;
    if(conv.platform?.kind!=='stacked'||!fanUserId||!sync.configured||!sync.config().pilotFanUserIds.includes(fanUserId)||!sync.config().links[conv.creatorId])return;
    const cfg=engine.creatorFor(conv).config,lists=await sd.lists(conv.creatorId),mine=await sd.fanListIds(conv.creatorId,fanUserId);
    const nameOf=(listId:string)=>lists.find(l=>l.listId===listId)?.name??'',byName=(name:string)=>lists.find(l=>l.name.trim().toLowerCase()===name.toLowerCase());
    const autoLists={...conv.fan.autoLists},ours=Object.values(autoLists).filter((x):x is string=>!!x);
    const team=listDims(mine,mine.map(nameOf),cfg,ours),detected={tier:fanTier(conv.state,conv.fan,cfg).tier,style:chatStyle(conv.state.fanProfile).style};
    let ids=[...mine],suggestion:string|undefined;
    for(const dim of ['tier','style'] as const){
      const target=AUTO_LIST[detected[dim]],prev=autoLists[dim];
      if(team[dim]||target===prev)continue;
      if(!sync.config().dashboardWrites){if(target)suggestion=target;continue;}
      if(target){
        const list=byName(target);
        if(list){await sd.setListMembers(conv.creatorId,list.listId,[fanUserId],false);ids=[...new Set([...ids,list.listId])];}
        else{const made:any=await sd.createList(conv.creatorId,target,[fanUserId]);const listId=made?.result?.listId;if(listId){lists.push({...made.result,name:target});ids=[...new Set([...ids,listId])];}}
      }
      if(prev){const old=byName(prev);if(old){await sd.setListMembers(conv.creatorId,old.listId,[fanUserId],true);ids=ids.filter(x=>x!==old.listId);}}
      autoLists[dim]=target;
      store.audit('fan_list_auto',{conversationId:id,dimension:dim,list:target??null,removed:prev??null},conv.creatorId);
    }
    // Only his list fields change here; the rest of the conversation is re-read so nothing written meanwhile is lost.
    const fresh=engine.conversation(id);
    fresh.fan={...fresh.fan,lists:ids,listNames:ids.map(nameOf).filter(Boolean),autoLists,listSuggestion:suggestion};
    store.put('conversation',fresh.id,fresh,fresh.creatorId);
  }
  const page=(req:any)=>{engine.creator(req.params.id);return req.params.id as string;};
  // Persona → Learn from my chats (Telegram exports, server/chats.ts). Exports go in <data>/chats/<folder>/result.json. The
  // routes return counts and the two senders (so the owner can say which one is her), never message text.
  const chatsDir=resolve(options.chatsDir??resolve(process.env.CHATBOT_DATA_DIR??resolve(import.meta.dirname,'..','data'),'chats'));
  const readExport=(folder:string):TelegramExport=>{
    if(!/^[\w .()-]{1,120}$/.test(folder))throw new Error('Unknown chat folder');
    const file=resolve(chatsDir,folder,'result.json');
    if(!file.startsWith(chatsDir)||!existsSync(file))throw new Error('That folder has no result.json');
    return JSON.parse(readFileSync(file,'utf8')) as TelegramExport;
  };
  app.get('/api/creators/:id/chats',async(req:any)=>{
    const id=page(req);
    const folders=existsSync(chatsDir)?readdirSync(chatsDir,{withFileTypes:true}).filter(d=>d.isDirectory()&&(existsSync(resolve(chatsDir,d.name,'result.json'))||existsSync(resolve(chatsDir,d.name,'stacked.json')))).map(d=>{
      if(!existsSync(resolve(chatsDir,d.name,'result.json')))return {folder:d.name,senders:[],messages:0,stacked:true};
      try{const json=readExport(d.name);return {folder:d.name,senders:sendersOf(json),messages:json.messages?.length??0};}catch{return {folder:d.name,senders:[],messages:0,error:'Could not read result.json'};}
    }):[];
    const bank=playbookOf(store,id);
    const imports=store.all<ImportedChat>('chat_import',id);
    return {dir:chatsDir,folders,imports:imports.map(chatStats),steps:playbookCounts(bank),realPacing:realPacing(imports),moves:Object.fromEntries([...new Set(bank.flatMap(e=>e.move?[e.move]:[]))].map(m=>[m,bank.filter(e=>e.move===m).length])),...liveCounts(store,id)};
  });
  app.post('/api/creators/:id/chats/import',async(req:any)=>{
    const id=page(req),{folder,me}=z.object({folder:z.string().min(1).max(120),me:z.string().max(120).optional()}).parse(req.body??{});
    const stackedFile=resolve(chatsDir,folder,'stacked.json');
    if(/^[\w .()-]{1,120}$/.test(folder)&&stackedFile.startsWith(chatsDir)&&existsSync(stackedFile)){
      const exp=JSON.parse(readFileSync(stackedFile,'utf8')) as StackedExport;
      for(const chat of exp.chats)store.put('chat_import',`${id}:${chat.id}`,chat,id);
      const steps=savePlaybook(store,id);engine.invalidate(undefined,id);store.audit('chats_imported',{source:exp.chats[0]?.source??'stacked',chats:exp.chats.length},id);
      const all=exp.chats.map(chatStats);return {chats:exp.chats.length,herTurns:all.reduce((n,c)=>n+c.herTurns,0),turns:all.reduce((n,c)=>n+c.turns,0),days:Math.max(0,...all.map(c=>c.days)),steps};
    }
    const json=readExport(folder),creator=engine.creator(id),her=herSender(json,me,creator.config.creatorName||creator.name);
    if(!her)throw new Error('Pick which of the two senders is her');
    const chat=parseTelegram(json,her);
    store.put('chat_import',`${id}:${chat.id}`,chat,id);store.audit('chats_imported',{chatId:chat.id,turns:chat.turns.length},id);
    // Her playbook (server/playbook.ts): the writer learns how she does each funnel step from the first 70% of it.
    const steps=savePlaybook(store,id);engine.invalidate(undefined,id);
    return {...chatStats(chat),steps};
  });
  app.delete('/api/creators/:id/chats/:chatId',async(req:any)=>{const id=page(req);store.remove('chat_import',`${id}:${req.params.chatId}`);savePlaybook(store,id);store.audit('chats_removed',{chatId:req.params.chatId},id);return {ok:true};});
  // Fanvue, read-only (server/fanvue.ts): connect an account through Fanvue's own sign-in, then export her chats into the
  // chats folder (the same pipeline as Stacked). Tokens never leave this workspace; routes return counts and field names only.
  // Client IDs, secrets and the redirect address come from Settings → Connections (the .env names are the fallback).
  const fanvueEnv=()=>Object.fromEntries(KEY_SPECS.filter(k=>k.group==='Fanvue').map(k=>[k.env,keys.get(k.name)])) as NodeJS.ProcessEnv;
  const fanvueSlots=()=>fanvueSlotsOf(fanvueEnv());
  const redirectFor=(req:any)=>keys.get('fanvueRedirect')??`http://${req.headers.host}/api/fanvue/callback`;
  app.get('/api/fanvue/accounts',async(req:any)=>({redirectUri:redirectFor(req),scopes:fanvueScopes(),accounts:fanvueSlots().map(s=>({slot:s.slot,connected:fanvueConnected(store,s.slot)}))}));
  app.get('/api/fanvue/connect/:slot',async(req:any,reply)=>{
    const s=fanvueSlots().find(x=>x.slot===req.params.slot);if(!s)throw new Error(`Add Fanvue app ${req.params.slot}'s client ID and secret in Settings → Connections first`);
    return reply.redirect(fanvueAuthUrl(store,s,redirectFor(req)));
  });
  app.get('/api/fanvue/callback',async(req:any,reply)=>{
    const {code,state,error}=req.query as Record<string,string|undefined>;
    const page=(text:string)=>reply.type('text/html').send(`<!doctype html><meta charset="utf-8"><title>Fanvue</title><body style="font:15px system-ui;padding:40px"><p>${text.replace(/</g,'&lt;')}</p></body>`);
    if(error||!code||!state)return page(`Fanvue did not connect${error?` (${error})`:''}. You can close this tab and try again from the dashboard.`);
    try{const slot=await fanvueCallback(store,state,code,options.transport??fetch,fanvueEnv());return page(`Fanvue account ${slot} is connected (read-only). You can close this tab.`);}
    catch(e){return page((e as Error).message);}
  });
  app.post('/api/fanvue/:slot/export',async(req:any)=>{
    const s=fanvueSlots().find(x=>x.slot===req.params.slot);if(!s)throw new Error('That Fanvue account is not set up in Settings → Connections');
    const {chats,messages}=z.object({chats:z.number().int().min(1).max(500).optional(),messages:z.number().int().min(50).max(2000).optional()}).parse(req.body??{});
    const exp=await exportFanvue(store,s,{chats,messages},options.transport??fetch);
    const dir=resolve(chatsDir,`fanvue-${s.slot}`);mkdirSync(dir,{recursive:true});writeFileSync(resolve(dir,'stacked.json'),JSON.stringify({creatorUserId:exp.creatorUserId,chats:exp.chats}));
    store.audit('fanvue_exported',{slot:s.slot,chats:exp.chats.length,paid:exp.paid,bot:exp.probe.botMessages},'');
    return {folder:`fanvue-${s.slot}`,chats:exp.chats.length,herTurns:exp.chats.reduce((n,c)=>n+c.turns.filter(hers).length,0),botTurns:exp.chats.reduce((n,c)=>n+c.turns.filter(t=>t.who==='her'&&t.bot).length,0),paid:exp.paid,bought:exp.bought,messageFields:exp.fields,probe:exp.probe};
  });
  // The facts engine (server/facts.ts): each fan's chat lists every fact about her with whether she told him (tickboxes the
  // team can change), facts for him only, and switches; Persona → Her facts shows how many fans each fact was told to.
  const convOf=(req:any)=>{const c=engine.conversation(req.params.id);return c;};
  app.get('/api/conversations/:id/facts',async(req:any)=>{const c=convOf(req);return {facts:factsFor(engine,engine.creatorFor(c),c,engine.now())};});
  app.put('/api/conversations/:id/facts/:factId',async(req:any)=>{
    const c=convOf(req),{told,off}=z.object({told:z.boolean().optional(),off:z.boolean().optional()}).parse(req.body??{});
    if(told!==undefined)setTold(engine,c,req.params.factId,told,engine.now());
    if(off!==undefined)setOff(engine,c,req.params.factId,off);
    engine.invalidate(c.id);store.audit('fan_fact_set',{conversationId:c.id,factId:req.params.factId,told,off},c.creatorId);
    return {facts:factsFor(engine,engine.creatorFor(c),c,engine.now())};
  });
  app.post('/api/conversations/:id/facts',async(req:any)=>{
    const c=convOf(req),{text}=z.object({text:z.string().min(2).max(200)}).parse(req.body??{});
    addFanFact(engine,c,text,'team',engine.now());engine.invalidate(c.id);store.audit('fan_fact_added',{conversationId:c.id},c.creatorId);
    return {facts:factsFor(engine,engine.creatorFor(c),c,engine.now())};
  });
  app.delete('/api/conversations/:id/facts/:factId',async(req:any)=>{const c=convOf(req);removeFanFact(engine,c,req.params.factId);engine.invalidate(c.id);return {facts:factsFor(engine,engine.creatorFor(c),c,engine.now())};});
  // Something she told one fan becomes a fact of her persona (Her facts → More facts).
  app.post('/api/conversations/:id/facts/:factId/promote',async(req:any)=>{
    const c=convOf(req),fact=factsFor(engine,engine.creatorFor(c),c,engine.now()).find(f=>f.id===req.params.factId&&f.layer==='fan'&&f.source.startsWith('She told'));if(!fact)throw new Error('Only something she told him can be added to her facts');
    const creator=engine.creator(c.creatorId),more=[...(creator.config.moreFacts??[]),{id:randomUUID().slice(0,8),text:fact.text}].slice(-60);
    creator.config={...creator.config,moreFacts:more};creator.revision++;store.put('creator',creator.id,creator,creator.id);engine.invalidate(undefined,creator.id);
    removeFanFact(engine,c,fact.id);setTold(engine,c,`fact:${more.at(-1)!.id}`,true,engine.now());store.audit('fact_promoted',{conversationId:c.id},creator.id);
    return {facts:factsFor(engine,engine.creatorFor(c),c,engine.now())};
  });
  // Persona → Texting: her habits as measured (rates only), and the settings.
  app.get('/api/creators/:id/texting',async(req:any)=>{const c=engine.creator(page(req));return {profile:textingProfile(store,c.id,c.config.voiceExamples),settings:{typos:'off',busyMaxMinutes:10,pingMinutes:null,...c.config.texting}};});
  app.get('/api/creators/:id/facts/stats',async(req:any)=>factStats(engine,engine.creator(page(req))));
  // After a model reply: what she said about herself ticks known facts and keeps new ones as facts for that fan.
  engine.onReply=(job,conv,messages)=>{
    try{void readSaid(engine,engine.creatorFor(conv),conv,messages.map(m=>m.content),messages.at(-1)?.id,engine.now()).catch(()=>{try{store.audit('facts_read_failed',{jobId:job.id},conv.creatorId);}catch{/* shutting down */}});}catch{/* shutting down */}
  };
  // Persona → Her life (server/life.ts): her time zone, storylines (the owner's, and the AI's proposals waiting for approval)
  // and today (written by the cheap model each morning, editable; the owner's edits win for that day).
  const storySchema=z.object({id:z.string().max(80).optional(),title:z.string().min(1).max(60),kind:z.enum(STORY_KINDS as [string,...string[]]),about:z.string().max(200).default(''),
    status:z.enum(['active','proposed','ended']).default('active'),source:z.enum(['owner','ai']).optional(),beats:z.array(z.object({date:z.string().max(10),text:z.string().max(140)})).max(14).optional(),startedOn:z.string().max(10).optional(),endsOn:z.string().max(10).optional()});
  const lifeView=(id:string)=>{const c=engine.creator(id),clock=herClock(c.config,engine.now());return {timezone:c.config.timezone??'',clock,storylines:lifeOf(engine,id).storylines,today:dayOf(engine,id,clock.date)??null};};
  app.get('/api/creators/:id/life',async(req:any)=>lifeView(page(req)));
  app.put('/api/creators/:id/life',async(req:any)=>{
    const id=page(req),body=z.object({storylines:z.array(storySchema).max(20)}).parse(req.body),clock=herClock(engine.creator(id).config,engine.now());
    const before=new Map(lifeOf(engine,id).storylines.map(s=>[s.id,s]));
    const storylines=body.storylines.map(s=>{const old=s.id?before.get(s.id):undefined;return {id:old?.id??randomUUID(),title:s.title.trim(),kind:s.kind as LifeState['storylines'][number]['kind'],about:s.about.trim(),status:s.status,source:old?.source??s.source??'owner',beats:s.beats??old?.beats??[],startedOn:old?.startedOn??s.startedOn??clock.date,...(s.status==='ended'?{endsOn:s.endsOn??clock.date}:{})};});
    store.put('life',lifeKey(id),{storylines},id);engine.invalidate(undefined,id);store.audit('life_saved',{storylines:storylines.length},id);
    return lifeView(id);
  });
  app.put('/api/creators/:id/life/today',async(req:any)=>{
    const id=page(req),clock=herClock(engine.creator(id).config,engine.now()),old=dayOf(engine,id,clock.date);
    const body=z.object({mood:z.enum(MOODS as [string,...string[]]).optional(),notes:z.string().max(600).optional(),
      schedule:z.array(z.object({from:z.number().int().min(0).max(23),to:z.number().int().min(0).max(24),doing:z.string().min(1).max(80),busy:z.boolean()})).max(10).optional(),
      moments:z.array(z.string().min(1).max(120)).max(5).optional()}).parse(req.body);
    const day:LifeDay={date:clock.date,mood:(body.mood??old?.mood??'chill') as LifeDay['mood'],schedule:body.schedule??old?.schedule??[],
      moments:body.moments?body.moments.map((text,i)=>({id:old?.moments.find(m=>m.text===text)?.id??`moment:${clock.date}:o${i}`,text})):old?.moments??[],
      beats:old?.beats??[],source:'owner',notes:body.notes??old?.notes,editedAt:engine.now()};
    store.put('life_day',dayKey(id,clock.date),day,id);engine.invalidate(undefined,id);store.audit('life_today_saved',{date:clock.date},id);
    return lifeView(id);
  });
  app.post('/api/creators/:id/life/regenerate',async(req:any)=>{
    const id=page(req),c=engine.creator(id),clock=herClock(c.config,engine.now());
    const old=dayOf(engine,id,clock.date);if(old?.source==='owner')store.put('life_day',dayKey(id,clock.date),{...old,source:'model'},id);
    const day=await writeDay(engine,c,engine.now());if(!day)throw new Error('Her day could not be written (is the model connection on?)');
    engine.invalidate(undefined,id);return lifeView(id);
  });
  app.post('/api/creators/:id/life/propose',async(req:any)=>{const id=page(req);const proposed=await proposeStorylines(engine,engine.creator(id),engine.now());if(!proposed.length)throw new Error('No storylines could be proposed (is the model connection on, and are Her facts filled in?)');return lifeView(id);});
  /**
   * Each morning (her local date), her day is written for every page that is in use: a conversation in the last 7 days or a
   * linked Stacked page. One at a time; checked at most once a minute; nothing without the model connection.
   */
  let livesRunning=false,livesCheckedAt=0;
  async function prepareLives(){
    if(livesRunning||engine.now()-livesCheckedAt<60_000)return;livesRunning=true;livesCheckedAt=engine.now();
    try{
      const p=engine.provider();if(!p.enabled||!p.key||!p.brain?.model)return;
      const recent=new Set(store.all<Conversation>('conversation').filter(c=>engine.now()-c.updatedAt<7*86_400_000).map(c=>c.creatorId));
      for(const c of store.all<Creator>('creator')){
        if(!recent.has(c.id)&&!sync.config().links[c.id])continue;
        if(dayOf(engine,c.id,herClock(c.config,engine.now()).date))continue;
        await writeDay(engine,c,engine.now()).catch(()=>store.audit('life_day_failed',{},c.id));
      }
    }finally{livesRunning=false;}
  }
  const num=(v:unknown)=>v===undefined||v===''?undefined:Number(v);
  const ids=z.array(z.string().min(1).max(255)).max(500);
  const audience=z.object({memberListIds:ids.optional(),tierStripeProductIds:ids.optional(),userIds:ids.optional(),excludeMemberListIds:ids.optional(),excludeUserIds:ids.optional()}).strict();
  app.get('/api/stacked/accounts',async()=>({accounts:await sd.accounts(),dashboardWrites:sd.writesOn(),configured:sync.configured}));
  app.get('/api/stacked/analytics',async(req:any)=>sd.dashAnalytics(String(req.query.period??'month')));
  // Persona → Voice lines → "Learn from her chats" (Stacked pages): her best typed replies from her latest chats, sorted into
  // moments, waiting for her approval (server/learn.ts). Read-only on Stacked; nothing is added until she accepts a line.
  const candidatesKey=(id:string)=>`voice_candidates:${id}`,dismissedKey=(id:string)=>`voice_dismissed:${id}`;
  type Candidates={at:number;scanned:number;candidates:VoiceCandidate[]};
  app.get('/api/creators/:id/voice-candidates',async(req:any)=>{engine.creator(req.params.id);return store.get<Candidates>('meta',candidatesKey(req.params.id))??{at:0,scanned:0,candidates:[]};});
  app.post('/api/creators/:id/voice-candidates/learn',async(req:any)=>{
    const {chats:limit}=z.object({chats:z.number().int().min(1).max(50).default(30)}).strict().parse(req.body??{});
    return learnVoice(engine.creator(req.params.id).id,limit);
  });
  async function learnVoice(id:string,limit=30):Promise<Candidates>{
    const c=engine.creator(id),chats=(await sd.chats(c.id)).chats.slice(0,limit);
    const masses=await sd.massMessages(c.id).then(r=>r.massMessages).catch(()=>[]);
    const found:VoiceCandidate[]=[];let scanned=0;
    for(let i=0;i<chats.length;i+=4)await Promise.all(chats.slice(i,i+4).map(async chat=>{
      try{const {messages}=await sd.messages(c.id,chat.channelUrl);found.push(...chatCandidates(messages,{fanName:chat.name,masses}));scanned++;}catch{/* a chat that cannot be read is skipped */}
    }));
    const dismissed=store.get<string[]>('meta',dismissedKey(c.id))??[];
    const value:Candidates={at:engine.now(),scanned,candidates:bestCandidates(found,[...(c.config.voiceExamples??[]),...dismissed])};
    store.put('meta',candidatesKey(c.id),value);store.audit('voice_candidates_learned',{scanned,found:value.candidates.length},c.id);
    return value;
  }
  app.post('/api/creators/:id/voice-candidates/:action',async(req:any)=>{
    const c=engine.creator(req.params.id),{texts}=z.object({texts:z.array(z.string().max(2000)).min(1).max(100)}).strict().parse(req.body),action=req.params.action;
    if(action!=='accept'&&action!=='dismiss')throw new Error('Unknown action');
    const current=store.get<Candidates>('meta',candidatesKey(c.id))??{at:0,scanned:0,candidates:[]},picked=current.candidates.filter(x=>texts.includes(x.text));
    if(action==='accept'){
      const lines=c.config.voiceExamples??[],add=picked.filter(x=>!lines.some(l=>l.trim()===x.text));
      if(lines.length+add.length>500)throw new Error('Voice lines are full (500)');
      c.config={...c.config,voiceExamples:[...lines,...add.map(x=>x.text)],voiceCategories:{...c.config.voiceCategories,...Object.fromEntries(picked.map(x=>[x.text,x.moment]))}};
      engine.invalidate(undefined,c.id);c.revision++;store.put('creator',c.id,c,c.id);
    }else store.put('meta',dismissedKey(c.id),[...new Set([...(store.get<string[]>('meta',dismissedKey(c.id))??[]),...picked.map(x=>x.text)])].slice(-2000));
    store.put('meta',candidatesKey(c.id),{...current,candidates:current.candidates.filter(x=>!texts.includes(x.text))});
    store.audit(`voice_candidates_${action}ed`,{count:picked.length},c.id);
    return {ok:true,count:picked.length};
  });
  app.get('/api/stacked/c/:id/chats',async(req:any)=>sd.chats(page(req),{search:req.query.search,unreadOnly:req.query.unreadOnly==='true',cursor:req.query.cursor}));
  app.post('/api/stacked/c/:id/chats',async(req:any)=>sd.openChat(page(req),z.object({fanUserId:z.string().min(1).max(255)}).parse(req.body).fanUserId));
  app.get('/api/stacked/c/:id/chats/:channel/messages',async(req:any)=>sd.messages(page(req),req.params.channel,num(req.query.before)));
  app.post('/api/stacked/c/:id/chats/:channel/read',async(req:any)=>sd.markRead(page(req),req.params.channel));
  app.post('/api/stacked/c/:id/chats/:channel/send',async(req:any)=>{const body=z.object({kind:z.enum(['text','media','ppv','tip']),text:z.string().max(5000).optional(),assetPublicIds:ids.max(50).optional(),priceUsd:z.number().min(0).max(100000).optional(),caption:z.string().max(1000).optional(),note:z.string().max(500).optional(),key:z.string().min(8).max(128).optional()}).strict().parse(req.body);
    const r=await sd.send(page(req),req.params.channel,body);if(!(r as any)?.dryRun)recordSend(store,me(req).id,{kind:body.kind,price:body.priceUsd,creatorId:page(req)});return r;});
  app.delete('/api/stacked/c/:id/chats/:channel/messages/:messageId',async(req:any)=>sd.deleteMessage(page(req),req.params.channel,Number(req.params.messageId)));
  app.get('/api/stacked/c/:id/fans',async(req:any)=>sd.members(page(req),{search:req.query.search,status:req.query.status,sort:req.query.sort,offset:num(req.query.offset)}));
  app.get('/api/stacked/c/:id/fans/:fanId',async(req:any)=>sd.member(page(req),req.params.fanId));
  app.get('/api/stacked/c/:id/fans/:fanId/panel',async(req:any)=>sd.fanPanel(page(req),req.params.fanId));
  app.post('/api/stacked/c/:id/fans/:fanId/pilot',async(req:any)=>{page(req);const {on}=z.object({on:z.boolean()}).strict().parse(req.body);return sd.setPilot(req.params.fanId,on);});
  app.get('/api/stacked/c/:id/followers',async(req:any)=>sd.followers(page(req),{cursor:req.query.cursor,search:req.query.search}));
  app.get('/api/stacked/c/:id/fan-center',async(req:any)=>sd.fanCenter(page(req)));
  app.get('/api/stacked/c/:id/lists',async(req:any)=>sd.lists(page(req)));
  app.post('/api/stacked/c/:id/lists',async(req:any)=>{const b=z.object({name:z.string().trim().min(1).max(127),userIds:ids.optional()}).strict().parse(req.body);return sd.createList(page(req),b.name,b.userIds);});
  app.patch('/api/stacked/c/:id/lists/:listId',async(req:any)=>sd.renameList(page(req),req.params.listId,z.object({name:z.string().trim().min(1).max(127)}).parse(req.body).name));
  app.delete('/api/stacked/c/:id/lists/:listId',async(req:any)=>sd.deleteList(page(req),req.params.listId));
  app.get('/api/stacked/c/:id/lists/:listId/members',async(req:any)=>sd.listMembers(page(req),req.params.listId,num(req.query.offset)));
  app.post('/api/stacked/c/:id/lists/:listId/members',async(req:any)=>{const b=z.object({userIds:ids.min(1),remove:z.boolean().default(false)}).strict().parse(req.body);return sd.setListMembers(page(req),req.params.listId,b.userIds,b.remove);});
  // Her vault syncs when someone opens it (the Vault page, the media button in a chat, the Script Center picker; owner
  // 2026-10-12, no timer): one small read of her newest items, at most once a minute per creator, without holding the page.
  // New items come in as links (photos and videos stay on Stacked) and are described next.
  const vaultChecked=new Map<string,number>();
  const freshVault=(id:string,offset?:number)=>{if(!sync.configured||offset||Date.now()-(vaultChecked.get(id)??0)<60_000)return;vaultChecked.set(id,Date.now());
    void sync.refreshVault(id).then(added=>added?autoDescribe():undefined).catch(()=>store.audit('stacked_vault_refresh_failed',{},id));};
  app.get('/api/stacked/c/:id/vault',async(req:any)=>{const q={type:req.query.type,offset:num(req.query.offset),limit:num(req.query.limit)};freshVault(page(req),q.offset);return sd.vault(page(req),q);});
  app.get('/api/stacked/c/:id/vault/:assetId',async(req:any)=>sd.assetState(page(req),req.params.assetId));
  app.delete('/api/stacked/c/:id/vault/:assetId',async(req:any)=>sd.deleteAsset(page(req),req.params.assetId));
  app.post('/api/stacked/c/:id/vault/sync',async(req:any)=>sync.sync(page(req)));
  // Describe with AI: pre-fills description and heat for vault items that have none (or the ones listed); never switches selling on.
  // Vault → Describe with AI: the vision model fills in what each item shows and how spicy it is, for items without a
  // description (her own descriptions are never touched unless she asks to redo them). Selling still needs her approval.
  async function describeVault(id:string,opts:{ids?:string[];overwrite?:boolean;limit?:number;auto?:boolean}={}){
    const p=engine.provider();if(!p.enabled||!p.key)throw new Error('Connect the model first (Model connection): the vision model reads the vault through it');
    const catalog=engine.catalog(id),now=engine.now();
    // Automatic runs skip an item the model could not read in the last day, so a refusal never costs money on every poll.
    // Her Stacked items and her DropFans items (Telegram); a DropFans video is read from its thumbnail.
    const targets=catalog.filter(m=>(((m as any).platform==='stacked'&&(m.thumb||m.type==='video'))||((m as any).platform==='dropfans'&&!!m.thumb))&&(opts.ids?opts.ids.includes(m.id):!m.description||opts.overwrite)
      &&!(opts.auto&&m.describeFailedAt&&now-m.describeFailedAt<86400_000)).slice(0,opts.limit??100);
    let described=0;const queue=[...targets];
    // Four at a time; a video is read from frames across the clip, so it needs its file link from Stacked.
    await Promise.all(Array.from({length:4},async()=>{for(let item=queue.shift();item;item=queue.shift()){
      let video:string|undefined,durationSec:number|undefined;
      if(item.type==='video'&&(item as any).platform==='stacked'){try{const {asset}=await sd.assetState(id,item.id);video=asset.url;durationSec=asset.durationSec;}catch{/* the thumbnail is used */}}
      const seen=await describeVaultItem(engine,id,{thumb:item.thumb,video,durationSec},options.stackedFetch??fetch);
      if(seen){item.description=seen.description;item.heat=seen.heat;item.facts=seen.facts;item.hooks=seen.hooks;item.describeFailedAt=undefined;described++;}else item.describeFailedAt=now;
    }}));
    if(targets.length){engine.invalidate(undefined,id);store.put('catalog',id,catalog,id);}
    if(described)store.audit(opts.auto?'vault_auto_described':'vault_described',{described,tried:targets.length},id);
    return {described,tried:targets.length};
  }
  app.post('/api/stacked/c/:id/vault/describe',async(req:any)=>{
    const id=page(req),body=z.object({ids:z.array(z.string().max(255)).max(200).optional(),overwrite:z.boolean().default(false)}).strict().parse(req.body??{});
    return describeVault(id,body);
  });
  // Vault → item details → Auto describe: the vision model reads this one item again and replaces its description, heat, details
  // and hooks (her own words are replaced only because she asked). Selling stays as it was.
  app.post('/api/creators/:id/catalog/:mediaId/describe',async(req:any)=>{
    const id=page(req),item=engine.catalog(id).find(m=>m.id===req.params.mediaId);
    if(!item)throw new Error('This item is not in the vault yet: sync the vault first');
    if((item as any).platform!=='stacked'||!(item.thumb||item.type==='video'))throw new Error('Auto describe reads items from her Stacked vault; write this one by hand');
    const r=await describeVault(id,{ids:[item.id],overwrite:true});
    const after=engine.catalog(id).find(m=>m.id===item.id);
    if(!r.described)throw new Error('The vision model could not read this item; write what it shows by hand');
    return after;
  });
  // Automatically after a sync and each poll (Vault → "Describe new items automatically", on): up to 10 new items a page a run,
  // within the model's spend limits. One run at a time.
  let autoDescribing=false;
  async function autoDescribe(){
    if(autoDescribing)return;autoDescribing=true;
    try{
      const p=engine.provider();if(!p.enabled||!p.key)return;
      for(const id of new Set([...Object.keys(sync.config().links),...(telegram.config().creatorId?[telegram.config().creatorId!]:[])])){
        if(engine.creator(id).config.vaultAutoDescribe===false)continue;
        try{await describeVault(id,{limit:10,auto:true});}catch(error){store.audit('vault_auto_describe_failed',{reason:(error as Error).message.slice(0,120)},id);}
      }
    }finally{autoDescribing=false;}
  }
  app.post('/api/stacked/c/:id/vault/upload',{bodyLimit:1024*1024*1024},async(req:any)=>{const bytes=req.body as Buffer;if(!Buffer.isBuffer(bytes))throw new Error('Send the file as application/octet-stream');return sd.upload(page(req),{bytes,mimeType:String(req.headers['x-file-type']??''),name:decodeURIComponent(String(req.headers['x-file-name']??'upload'))});});
  app.get('/api/stacked/c/:id/posts',async(req:any)=>sd.posts(page(req),num(req.query.offset)));
  const postBody=z.object({assetPublicIds:ids.max(50).default([]),title:z.string().max(255).optional(),description:z.string().max(20000).optional(),priceUsd:z.number().min(0).max(100000).optional(),tierStripeProductIds:ids.optional(),scheduledAt:z.string().datetime().optional(),commentsDisabled:z.boolean().optional()}).strict();
  const postWire=(b:Partial<z.infer<typeof postBody>>)=>{const {priceUsd,...rest}=b;return {assetPublicIds:[],...rest,...(priceUsd?{unitAmount:Math.round(priceUsd*100)}:{})};};
  app.post('/api/stacked/c/:id/posts',async(req:any)=>sd.createPost(page(req),postWire(postBody.parse(req.body))));
  app.patch('/api/stacked/c/:id/posts/:postId',async(req:any)=>{const b=postBody.partial().parse(req.body),{unitAmount,...rest}=postWire(b);return sd.updatePost(page(req),req.params.postId,b.assetPublicIds?rest:(({assetPublicIds,...x})=>x)(rest));});
  app.delete('/api/stacked/c/:id/posts/:postId',async(req:any)=>sd.deletePost(page(req),req.params.postId));
  app.get('/api/stacked/c/:id/mass',async(req:any)=>sd.massMessages(page(req),num(req.query.offset)));
  app.post('/api/stacked/c/:id/mass/preview',async(req:any)=>sd.previewMass(page(req),audience.parse(req.body?.recipients??{})));
  app.post('/api/stacked/c/:id/mass',async(req:any)=>sd.createMass(page(req),z.object({recipients:audience,text:z.string().max(5000).optional(),assetPublicIds:ids.max(50).optional(),ppv:z.object({assetPublicIds:ids.min(1).max(50),priceUsd:z.number().min(1).max(100000),caption:z.string().max(1000).optional()}).optional(),scheduledAt:z.string().datetime().optional()}).strict().parse(req.body)));
  app.post('/api/stacked/c/:id/mass/:massId/cancel',async(req:any)=>sd.cancelMass(page(req),req.params.massId));
  app.get('/api/stacked/c/:id/mass/:massId/recipients',async(req:any)=>sd.massRecipients(page(req),req.params.massId,req.query.cursor));
  app.get('/api/stacked/c/:id/insights',async(req:any)=>sd.insights(page(req),{days:num(req.query.days)}));
  app.get('/api/stacked/c/:id/transactions',async(req:any)=>sd.transactions(page(req),{cursor:req.query.cursor,type:req.query.type}));
  app.get('/api/stacked/c/:id/paid-links',async(req:any)=>sd.paidLinks(page(req)));
  app.post('/api/stacked/c/:id/paid-links',async(req:any)=>sd.createPaidLink(page(req),z.object({name:z.string().trim().min(1).max(255),assetPublicIds:ids.min(1).max(50),priceUsd:z.number().min(1).max(1000000),caption:z.string().max(1000).optional(),expiresAt:z.string().datetime().optional()}).strict().parse(req.body)));
  app.patch('/api/stacked/c/:id/paid-links/:linkId',async(req:any)=>sd.setPaidLinkActive(page(req),req.params.linkId,z.object({isActive:z.boolean()}).parse(req.body).isActive));
  app.get('/api/stacked/c/:id/tracking-links',async(req:any)=>sd.trackingLinks(page(req),Math.min(365,Math.max(1,Number(req.query.days)||30))));
  app.post('/api/stacked/c/:id/tracking-links',async(req:any)=>{const b=z.object({name:z.string().trim().min(1).max(255),destinationUrl:z.string().trim().max(2048).regex(/^(?:https:\/\/|\/)/,'Use a link (https://…) or a path on her page (/@her/membership)').optional()}).strict().parse(req.body);return sd.createTrackingLink(page(req),b.name,b.destinationUrl);});
  app.delete('/api/stacked/c/:id/tracking-links/:linkId',async(req:any)=>sd.deleteTrackingLink(page(req),req.params.linkId));
  app.get('/api/stacked/c/:id/memberships',async(req:any)=>sd.memberships(page(req)));
  app.post('/api/stacked/c/:id/tiers',async(req:any)=>sd.createTier(page(req),z.object({name:z.string().trim().min(1).max(255),priceUsd:z.number().min(0).max(1000000),description:z.string().max(2000).optional(),trialPeriodDays:z.number().int().min(0).max(730).optional()}).strict().parse(req.body)));
  app.patch('/api/stacked/c/:id/tiers/:tierId',async(req:any)=>sd.updateTier(page(req),req.params.tierId,z.object({name:z.string().trim().min(1).max(255).optional(),priceUsd:z.number().min(1).max(1000000).optional(),description:z.string().max(2000).optional()}).strict().parse(req.body)));
  app.delete('/api/stacked/c/:id/tiers/:tierId',async(req:any)=>sd.deleteTier(page(req),req.params.tierId));
  app.post('/api/stacked/c/:id/promotions',async(req:any)=>sd.createPromotion(page(req),z.object({discountPercent:z.number().int().min(1).max(100),tierStripeProductIds:ids.min(1),endsAt:z.string().datetime().optional(),maxRedemptions:z.number().int().min(1).optional()}).strict().parse(req.body)));
  app.delete('/api/stacked/c/:id/promotions/:promotionId',async(req:any)=>sd.stopPromotion(page(req),req.params.promotionId));
  // The dashboard's own pages for a Stacked page: same shapes as the retained interface uses.
  // Without a Stacked connection (the QA copy of a real page, owner 2026-10-12: "make scripts on Scarlett"), the script editor reads the
  // page's saved vault (its HoleAI catalog) instead of Stacked.
  const savedVault=(id:string,q:{offset?:number;limit?:number;type?:string})=>{const all=engine.catalog(id).filter(m=>!m.placeholder&&(!q.type||(q.type==='video'?m.type==='video':m.type!=='video'))),from=q.offset??0,to=from+(q.limit??60);
    return {items:all.slice(from,to).map(m=>({id:m.id,type:m.type==='video'?'video':'photo',thumb:m.thumb,full:m.thumb,title:m.name,likes:0,buyers:0,tips:0})),hasMore:to<all.length,nextOffset:to<all.length?to:undefined};};
  app.get('/api/stacked/c/:id/dash/vault',async(req:any)=>{const q={offset:num(req.query.offset),limit:num(req.query.limit),type:req.query.type};freshVault(page(req),q.offset);return sync.configured?sd.dashVault(page(req),q):savedVault(page(req),q);});
  app.get('/api/stacked/c/:id/dash/vault-lists',async(req:any)=>{if(sync.configured)return sd.dashVaultLists(page(req));const all=engine.catalog(page(req)).filter(m=>!m.placeholder),videos=all.filter(m=>m.type==='video').length;return [{id:'all',name:'All media',type:'all',photos:all.length-videos,videos,total:all.length}];});
  app.get('/api/stacked/c/:id/dash/mass',async(req:any)=>sd.dashMass(page(req)));
  app.get('/api/stacked/c/:id/dash/chats',async(req:any)=>sd.dashChats(page(req)));
  app.get('/api/stacked/c/:id/dash/spend',async(req:any)=>sd.dashSpend(page(req)));
  app.get('/api/stacked/c/:id/dash/lists',async(req:any)=>sd.dashLists(page(req)));
  app.get('/api/stacked/c/:id/dash/fan-sales/:fanId',async(req:any)=>sd.dashFanSales(page(req),req.params.fanId));
  app.get('/api/stacked/c/:id/dash/analytics-detail',async(req:any)=>sd.dashAnalyticsDetail(page(req),String(req.query.window??'month')));
  app.post('/api/conversations/:id/memory',async(req:any)=>{const body=z.object({id:z.string().optional(),key:z.string().min(1).max(100),value:z.string().max(2000),sourceMessageIds:z.array(z.string()).max(30).default([]),accepted:z.boolean().default(true)}).parse(req.body);const conv=engine.conversation(req.params.id),ids=new Set(engine.messages(conv.id).map(m=>m.id));if(body.sourceMessageIds.some(id=>!ids.has(id)))throw new Error('Memory source must belong to this conversation');if(body.id&&store.get<MemoryFact>('memory',body.id)?.conversationId!==conv.id)throw new Error('Memory account mismatch');engine.invalidate(conv.id);const fact:MemoryFact={...body,id:body.id??randomUUID(),conversationId:conv.id,provenance:(body.id?store.get<MemoryFact>('memory',body.id)?.provenance:undefined)??'operator',updatedAt:Date.now()};store.put('memory',fact.id,fact,conv.creatorId);conv.revision++;store.put('conversation',conv.id,conv,conv.creatorId);store.audit('memory_updated',{conversationId:conv.id,factId:fact.id,accepted:fact.accepted},conv.creatorId);return fact;});
  app.delete('/api/conversations/:id/memory/:factId',async(req:any)=>{const conv=engine.conversation(req.params.id),fact=store.get<MemoryFact>('memory',req.params.factId);if(!fact||fact.conversationId!==conv.id)throw new Error('Memory account mismatch');engine.invalidate(conv.id);store.remove('memory',fact.id);conv.revision++;store.put('conversation',conv.id,conv,conv.creatorId);return {ok:true};});
  app.post('/api/control',async(req)=>{const body=z.object({stopped:z.boolean()}).parse(req.body);engine.invalidate();store.put('meta','control',{stopped:body.stopped,epoch:engine.global().epoch+1});store.audit('global_stop_changed',body);return engine.global();});
  app.post('/api/clock',async(req)=>{if(sync.config().liveSend)throw new Error('The test clock is locked while Stacked live sending is on');const {minutes}=z.object({minutes:z.number().min(0).max(1440)}).parse(req.body);store.put('meta','clockOffset',(store.get<number>('meta','clockOffset')??0)+minutes*60000);await engine.tick();return {now:engine.now()};});
  app.get('/api/audit',async()=>store.all('audit').slice(-250).reverse());
  app.get('/api/notifications',async()=>store.all<{at:number}>('notification').sort((a,b)=>b.at-a.at).slice(0,200));
  app.post('/api/notifications/:id/read',async(req:any)=>{const n=store.get<{read:boolean}>('notification',req.params.id);if(!n)throw new Error('Notification not found');n.read=true;store.put('notification',req.params.id,n);return n;});
  app.get('/api/analytics',async()=>({jobs:store.all<Job>('job').map(j=>({id:j.id,status:j.status,source:j.source,pipeline:j.pipeline,cost:j.cost,inputTokens:j.inputTokens,outputTokens:j.outputTokens,calls:j.calls,createdAt:j.createdAt})),purchases:store.all('purchase'),spend:engine.budget(),note:'Local simulation data; no platform revenue or delivery confirmation.'}));
  /** At startup: for each linked Stacked page, Learn from her chats once (read-only) and describe the vault items still without a
   * description (Vault → Describe new items automatically). Errors are recorded, never fatal. */
  async function preparePages(){
    for(const id of Object.keys(sync.config().links)){
      try{if(!store.get('meta',candidatesKey(id))){const r=await learnVoice(id);store.audit('voice_candidates_prepared',{scanned:r.scanned,found:r.candidates.length},id);}}
      catch(error){store.audit('voice_candidates_prepare_failed',{reason:(error as Error).message.slice(0,120)},id);}
      const p=engine.provider();
      if(p.enabled&&p.key&&engine.creator(id).config.vaultAutoDescribe!==false)
        try{await describeVault(id,{auto:true,limit:100});}catch(error){store.audit('vault_auto_describe_failed',{reason:(error as Error).message.slice(0,120)},id);}
    }
  }
  return {app,engine,provider,sync,telegram,autoDescribe,preparePages,prepareLives,autoQa};
}
