/** Inactive candidate: fixed saved-data readers, never the HoleAI application.
 * The caller supplies the existing read-only Store and native allowed() check.
 * No constructor, app boot, network, credential decryption or arbitrary route.
 */
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';
import {readFileSync} from 'node:fs';
import {registerHooks,stripTypeScriptTypes} from 'node:module';

const fail=(code,message,status=403)=>{throw Object.assign(new Error(message),{code,status});};
const ID=/^[A-Za-z0-9_.:@-]{1,160}$/;
const PAGE={limit:{type:'integer',minimum:1,maximum:50,default:20},offset:{type:'integer',minimum:0,maximum:10000,default:0}};
const ident={type:'string',minLength:1,maxLength:160,pattern:ID.source};
const enumOf=(values)=>({enum:values});
const definition=(scope,description,properties={},required=[],ownerOnly=false)=>({scope,description,inputSchema:{type:'object',properties,required,additionalProperties:false},ownerOnly});
const creator={creator_id:ident,...PAGE};
const conversation={...creator,conversation_id:ident};
export const READ_TOOLS=Object.freeze({
  chatting_my_profile:definition('chatting.read','Read this signed-in account’s native public profile and current permissions.'),
  chatting_control_status:definition('chatting.admin.read','Read saved global stop, creator pause and provider/live-send switches. Does not change a bot or query a provider.',PAGE,[],true),
  chatting_provider_settings_masked:definition('chatting.admin.read','Read only safe saved provider model/routes, enabled state and spend limits; credential values and environment are unavailable.',{},[],true),
  chatting_connections_masked:definition('chatting.settings.read','Read native connection labels and saved-key presence for the owner workspace or the member’s own permitted connections. No values, last characters, decryption or environment read.',PAGE),
  chatting_agency_preferences:definition('chatting.settings.read','Read saved agency preferences through native agency-settings permission.'),
  chatting_sensitive_words:definition('chatting.settings.read','Read bounded saved sensitive-word rules through native agency-settings permission.',PAGE),
  chatting_creator_settings:definition('chatting.settings.read','Read the known native creator AI/persona/selling configuration, revision and pause state. Unknown extension fields and secrets are omitted.',creator,['creator_id']),
  chatting_saved_platform_status:definition('chatting.integrations.read','Read saved Stacked or Telegram switch/link/poll observations for one granted creator. No credential status test, provider identity call or refresh.',{...creator,platform:enumOf(['stacked','telegram'])},['creator_id','platform']),
  chatting_saved_outbox:definition('chatting.outreach.read','Read bounded saved Stacked or Telegram outbound queue records and content for one granted creator, without sending or marking anything read.',{...creator,platform:enumOf(['stacked','telegram'])},['creator_id','platform']),
  chatting_saved_mass_activity:definition('chatting.outreach.read','Read saved mass-action audit records and Telegram mass outbound queue. Native AI outreach drafts are transient and Stacked mass listings require a provider; neither is invented from this local read.',creator,['creator_id']),
  chatting_conversation_state:definition('chatting.history.read','Read recorded fan, funnel ledger, AI notes and control state for one granted creator/conversation. Does not recompute a decision or create a context.',conversation,['creator_id','conversation_id']),
  chatting_conversation_records:definition('chatting.history.read','Read bounded saved jobs, memory, feedback or saved summary for a granted conversation. No inference, draft, mark-read or session creation.',{...conversation,view:enumOf(['jobs','memory','feedback','summary'])},['creator_id','conversation_id','view']),
  chatting_conversation_facts:definition('chatting.crm.read','Read native factsFor for a granted fan conversation, including told/off state, from saved persona/life/fan data.',conversation,['creator_id','conversation_id']),
  chatting_quiet_fans:definition('chatting.crm.read','Read the native quietFans projection for one granted creator. It never drafts or contacts a fan.',creator,['creator_id']),
  chatting_learning_report:definition('chatting.analytics.read','Read native saved-data learning counts/rates for one granted creator. Oversized source sets fail explicitly; missing provider revenue stays unknown.',{...creator,days:{type:'integer',minimum:1,maximum:365,default:30}},['creator_id']),
  chatting_learning_cycle_saved:definition('chatting.analytics.read','Read creator-scoped saved learning queue or workspace cycle-run metadata. Does not run learning, adopt prompts or fill a missing cache.',{...creator,view:enumOf(['queue','run_metadata'])},['creator_id','view']),
  chatting_team_directory:definition('chatting.team.read','Read native employeeOf team fields; creator assignments/names are restricted to this grant. Passwords and invite tokens never leave the store.',PAGE),
  chatting_team_metrics:definition('chatting.team.read','Read native team metrics over granted creators only; source caps fail explicitly. Does not touch a shift.',{...PAGE,window:enumOf(['today','yesterday','week','month'])}),
  chatting_team_shifts:definition('chatting.team.read','Read saved team shifts using the native shifts projection without touchShift or presence updates.',PAGE),
  chatting_audit_log:definition('chatting.audit.read','Read bounded saved audit metadata for one granted creator; secret fields, freeform error bodies and unknown extension fields are omitted.',creator,['creator_id'],true),
  chatting_prompt_overrides_saved:definition('chatting.admin.read','Read saved native prompt overrides and experiment text. Default registry and ephemeral last prompt are explicitly unavailable in this isolated reader.',PAGE,[],true),
  chatting_saved_lists:definition('chatting.crm.read','Read the saved local fan-list definitions for one granted creator. Does not call Stacked list membership APIs.',creator,['creator_id']),
  chatting_creator_voice_candidates:definition('chatting.settings.read','Read saved voice-candidate review items only, without learning or accepting/rejecting a candidate.',creator,['creator_id']),
});

const select=(row,keys)=>Object.fromEntries(keys.filter(k=>Object.hasOwn(row??{},k)).map(k=>[k,row[k]]));
// Defense in depth after top-level allowlists. Tokens embedded inside arbitrary
// user prose cannot be identified reliably; do not pass raw diagnostic bodies.
const SECRET=/^(?:password|salt|hash|key|api_?key|.*secret.*|.*token.*|authorization|cookie|csrf|credentials|iv|tag|sealed|privateKey|masterKey|last4|keyPrefix)$/i;
export function safeValue(value,depth=0,budget={nodes:0}) {
  if(++budget.nodes>12000||depth>10)fail('source_too_large','Saved value exceeds the bounded projection',413);
  if(value==null||typeof value==='boolean'||typeof value==='number')return value;
  if(typeof value==='string') {
    if(value.length>32000)fail('source_too_large','Saved text exceeds the bounded projection',413);
    return value.replace(/\b(?:hfm_|hd_|sk-)[A-Za-z0-9_-]{20,}\b/g,'[credential removed]').replace(/\bBearer\s+[A-Za-z0-9_.-]{20,}/gi,'Bearer [credential removed]');
  }
  if(Array.isArray(value)) {
    if(value.length>2000)fail('source_too_large','Saved array exceeds the bounded projection',413);
    return value.map(v=>safeValue(v,depth+1,budget));
  }
  if(typeof value!=='object')return undefined;
  const entries=Object.entries(value);if(entries.length>600)fail('source_too_large','Saved object exceeds the bounded projection',413);
  return Object.fromEntries(entries.filter(([k])=>(!SECRET.test(k)||['inputTokens','outputTokens'].includes(k))&&!['__proto__','constructor','prototype'].includes(k)).map(([k,v])=>[k,safeValue(v,depth+1,budget)]));
}
const SCALAR_FIELDS=['id','creatorId','conversationId','jobId','messageId','fanId','userId','action','operation','status','source','kind','platform','at','createdAt','updatedAt','startedAt','completedAt','finishedAt','notBefore','manual','price','amount','priceUsd','amountUsd','cost','inputTokens','outputTokens','calls','pipeline','model','step','score','liked','week','decidedAt','count','rows','changed','reason','requestId','revision'];
const OUTBOX_FIELDS=['id','creatorId','conversationId','jobId','messageIds','offerMessageId','plan','notBefore','nextIndex','status','results','manual','createdAt','updatedAt'];
const CONFIG_FIELDS=['creatorName','bio','systemPrompt','voiceExamples','voiceNotes','autoRememberBasics','understandFanMedia','replyLanguage','meetupHandling','creatorInfo','timezone','moreFacts','texting','voiceCategories','voiceLevels','voiceCheck','vaultAutoDescribe','spendAnchor','whales','negotiation','notBuying','aggroMult','chatStyle','relationshipPrepTurns','replySpeed','pacing','funnelSteps','quietHours','contentMode','nudgeEnabled','massEnabled','vaultAutoSelect','telegramAutoSelect','humanChatters','aiPaused','restrictions','rates','followupDelaySeconds','nudity','personaTone','fetishes','engineMode','pageRole','vipPage','locationMode','location','listOverrides','herTzOffset'];
const STATE_FIELDS=['stage','turns','sessionHeat','heat','purchases','tipUsd','pendingOfferId','offers','seenMediaIds','lastFanAt','lastCreatorAt','brain','fanProfile','heatedSinceResolve','interestTurns','freebie','firstOfferSent','summary','summaryAt','updatedAt','contextId'];
const PROVIDER_FIELDS=['enabled','model','inputPrice','outputPrice','dailyLimit','totalLimit','providerOnly','brain','fallback'];
const MODEL_FIELDS=['enabled','model','providerOnly','inputPrice','outputPrice'];

function validateArgs(def,a) {
  if(!a||typeof a!=='object'||Array.isArray(a))fail('invalid_arguments','Expected strict tool arguments',400);
  for(const k of Object.keys(a))if(!Object.hasOwn(def.inputSchema.properties,k))fail('invalid_arguments','Unknown argument',400);
  for(const k of def.inputSchema.required)if(!Object.hasOwn(a,k))fail('invalid_arguments','Missing required argument',400);
  for(const [k,v] of Object.entries(a)) {
    const s=def.inputSchema.properties[k];
    if(s.type==='integer'&&(!Number.isInteger(v)||v<s.minimum||v>s.maximum))fail('invalid_arguments','Invalid bounded number',400);
    if(s.pattern&&(!ID.test(v)||typeof v!=='string'))fail('invalid_arguments','Invalid identifier',400);
    if(s.enum&&!s.enum.includes(v))fail('invalid_arguments','Invalid named view',400);
  }
}
function page(rows,a,exact=true) {
  const limit=a.limit??20,offset=a.offset??0;
  return {items:rows.slice(offset,offset+limit).map(v=>safeValue(v)),offset,total:exact?rows.length:null,total_exact:exact,next_offset:offset+limit<rows.length?offset+limit:null};
}
function savedPage(store,kind,creatorId,a,project,where='',params=[]) {
  // Every kind/predicate below is a fixed internal literal, never a caller value.
  const limit=a.limit??20,offset=a.offset??0;
  const rows=store.db.prepare(`SELECT data,updated_at FROM records WHERE kind=? AND creator_id=?${where?' AND '+where:''} ORDER BY updated_at DESC,id DESC LIMIT ? OFFSET ?`).all(kind,creatorId,...params,limit+1,offset);
  return {items:rows.slice(0,limit).map(r=>safeValue(project(JSON.parse(r.data)))),offset,total:null,total_exact:false,next_offset:rows.length>limit?offset+limit:null,
    source_record_observed_at:rows.length?new Date(Math.max(...rows.map(r=>r.updated_at))).toISOString():null};
}
function fixedRows(store,kind,creatorIds,cap=3000) {
  if(!creatorIds.length)return [];
  const rows=store.db.prepare(`SELECT data FROM records WHERE kind=? AND creator_id IN (${creatorIds.map(()=>'?').join(',')}) ORDER BY updated_at,id LIMIT ?`).all(kind,...creatorIds,cap+1);
  if(rows.length>cap)fail('source_too_large','Native projection needs a paginated source before this read can complete',413);
  return rows.map(row=>JSON.parse(row.data));
}
function scopedStore(store,ids,creatorOnly=true) {
  const permitted=new Set(ids),facade=Object.create(null);
  let visited=0;
  const charge=(n)=>{visited+=n;if(visited>12000)fail('source_too_large','Native aggregate exceeded its total saved-row budget',413);};
  facade.get=(kind,id)=>{
    if(['secret','session','device_token','self','push_subscription'].includes(kind))fail('forbidden','Private system record is unavailable');
    const row=store.db.prepare('SELECT data,creator_id FROM records WHERE kind=? AND id=?').get(kind,id);
    if(!row)return undefined;
    if(row.creator_id&&!permitted.has(row.creator_id))fail('forbidden','Native projection crossed creator scope');
    if(kind==='user'&&creatorOnly)fail('forbidden','User directory is outside this projection');
    charge(1);return JSON.parse(row.data);
  };
  facade.all=(kind,id)=>{
    if(['secret','session','device_token','self','push_subscription'].includes(kind))fail('forbidden','Private system record is unavailable');
    if(id!==undefined&&!permitted.has(id))fail('forbidden','Native projection crossed creator scope');
    const rows=['user','shift','learning_version'].includes(kind)&&!creatorOnly?fixedRows(store,kind,[''],3000):fixedRows(store,kind,id===undefined?ids:[id]);
    charge(rows.length);return rows;
  };
  facade.byConversation=(kind,conversationId)=>{
    const conv=facade.get('conversation',conversationId);if(!conv||!permitted.has(conv.creatorId))fail('not_found','Conversation not found in granted creators',404);
    const rows=store.db.prepare("SELECT data FROM records WHERE kind=? AND creator_id=? AND json_extract(data,'$.conversationId')=? ORDER BY updated_at,id LIMIT 5001").all(kind,conv.creatorId,conversationId);
    if(rows.length>5000)fail('source_too_large','Conversation source exceeds the safe projection bound',413);
    charge(rows.length);return rows.map(r=>JSON.parse(r.data));
  };
  facade.createdSince=(kinds,from)=>kinds.flatMap(kind=>facade.all(kind)).filter(row=>row.createdAt>=from);
  for(const method of ['put','remove','audit','transaction','addEvent'])facade[method]=()=>fail('read_side_effect_blocked','Saved read attempted a mutation',503);
  return facade;
}
const modules=new Map();
const hookedApps=new Set();
async function native(c,file) {
  // The live source contains TypeScript parameter properties. Node's default
  // strip-only loader cannot import those transitive pure domain definitions.
  // Transform only modules within this fixed trusted app source directory;
  // this hook never accepts a tool-supplied path or evaluates application boot.
  const root=pathToFileURL(join(c.chatApp,'server')+'/').href;
  if(!hookedApps.has(root)) {
    registerHooks({load(url,context,nextLoad){
      if(url.startsWith(root)&&url.endsWith('.ts'))return {format:'module',source:stripTypeScriptTypes(readFileSync(new URL(url),'utf8'),{mode:'transform',sourceUrl:url}),shortCircuit:true};
      return nextLoad(url,context);
    }});hookedApps.add(root);
  }
  const key=join(c.chatApp,'server',file);if(!modules.has(key))modules.set(key,await import(pathToFileURL(key).href));return modules.get(key);
}
function checkPermission(c,user,route) {if(!c.permitted(user,route,'GET'))fail('forbidden','The current native permission rejects this read');}

export async function adminReadCall(name,i,a,c) {
  const def=READ_TOOLS[name];if(!def)fail('unknown_operation','Unknown fixed admin read',404);
  validateArgs(def,a);
  if(typeof i.subject!=='string'||typeof i.tenant!=='string'||!i.subject.startsWith(i.tenant+'.')||!['owner','member'].includes(i.role))fail('forbidden','Signed identity does not match its tenant binding');
  if(!Array.isArray(i.scopes)||!i.scopes.includes(def.scope))fail('scope_required','This read needs a separately consented scope');
  const {store,user}=await c.chatStore(i); // existing live subject/role/mode recheck
  if(def.ownerOnly&&user.role!=='owner')fail('forbidden','Only the native workspace owner may read this setting');
  const ids=Array.isArray(i.creator_ids)?i.creator_ids:[];
  if(ids.length>100)fail('source_too_large','Creator grant needs a narrower approved binding',413);
  for(const id of ids)c.creator(i,user,id);
  let current;
  if(a.creator_id) {
    c.creator(i,user,a.creator_id);current=store.get('creator',a.creator_id);
    if(!current)fail('not_found','Creator not found in this grant',404);
  }
  const now=c.now?.()??Date.now(),viewStore=scopedStore(store,current?[current.id]:ids,false);
  let conv;
  if(a.conversation_id) {
    conv=store.get('conversation',a.conversation_id);
    if(!conv||conv.creatorId!==current.id)fail('not_found','Conversation not found in this creator scope',404);
  }
  const freshness={provider_refresh_performed:false,provider_observed_at:null,source:'current saved HoleAI records; no provider call, app boot, shift touch or inference'};
  const result=(data)=>({...safeValue(data),_freshness:freshness});
  if(name==='chatting_my_profile') {
    checkPermission(c,user,'/api/me');
    return result({profile:select(user,['id','username','name','role','modes','title','teamRole','permissions']),granted_creator_ids:ids});
  }
  if(name==='chatting_provider_settings_masked') {
    checkPermission(c,user,'/api/provider');const cfg=store.get('secret','provider');
    return result({saved:!!cfg,settings:cfg?{...select(cfg,PROVIDER_FIELDS),brain:select(cfg.brain,MODEL_FIELDS),fallback:select(cfg.fallback,MODEL_FIELDS)}:null,
      credential_values_available:false,environment_status:'unavailable_without_credential_access',note:'Saved settings only; native runtime defaults/environment overrides are not resolved here.'});
  }
  if(name==='chatting_connections_masked') {
    checkPermission(c,user,'/api/keys');const {Keys}=await native(c,'keys.ts');
    // Native status() reads sealed metadata only. Deliberately skip its constructor
    // and provide no master key or environment, so no key can be opened/created.
    const reader=Object.create(Keys.prototype);reader.store=store;reader.env={};
    const scope=user.role==='owner'?'workspace':`user:${user.id}`;
    const statuses=reader.status(scope).map(r=>({...select(r,['name','label','group']),stored_in_app:r.source==='app',stored_at:r.setAt??null}));
    return result({scope:user.role==='owner'?'owner_workspace':'signed_in_member_only',connections:page(statuses,a),runtime_env_status:'not_inspected'});
  }
  if(name==='chatting_control_status') {
    checkPermission(c,user,'/api/control');const stopped=store.get('meta','control');
    return result({control:select(stopped??{stopped:false,epoch:0},['stopped','epoch']),
      creators:page(ids.map(id=>{const row=store.get('creator',id);return {id,name:row?.name,revision:row?.revision,aiPaused:row?.config?.aiPaused===true,massEnabled:row?.config?.massEnabled??null};}),a),
      stacked:select(store.get('meta','stacked')??{},['liveSend','dashboardWrites','pollSeconds','lastPollAt']),
      telegram:select(store.get('meta','telegram')??{},['liveSend','pollSeconds','lastPollAt'])});
  }
  if(name==='chatting_agency_preferences'||name==='chatting_sensitive_words') {
    const words=name==='chatting_sensitive_words';checkPermission(c,user,words?'/api/sensitive-words':'/api/preferences');
    const saved=store.get('meta',words?'sensitiveWords':'preferences');
    return result(words?{rules:page(Array.isArray(saved)?saved.map(r=>typeof r==='string'?r:select(r,['id','word','text','replacement','enabled','type','action','match','caseSensitive'])):[],a)}:
      {preferences:select(saved??{defaultNickname:'babe'},['defaultNickname']),unknown_fields_omitted:true});
  }
  if(name==='chatting_creator_settings') {
    checkPermission(c,user,`/api/creators/${current.id}/config`);
    return result({creator:select(current,['id','name','handle','platform','revision']),config:select(current.config,CONFIG_FIELDS),unknown_fields_omitted:true});
  }
  if(name==='chatting_saved_platform_status') {
    const tg=a.platform==='telegram';checkPermission(c,user,tg?'/api/telegram/status':'/api/stacked/status');
    const cfg=store.get('meta',tg?'telegram':'stacked')??{};
    if(tg&&cfg.creatorId!==current.id)return result({platform:'telegram',linked:false,provider_status:'not_queried'});
    return result(tg?{platform:'telegram',linked:true,settings:select(cfg,['creatorId','liveSend','pollSeconds','lastPollAt','ageGate']),
      pilot_chats:page((cfg.pilotChats??[]).map(r=>select(r,['chatId','adultConfirmed','note'])),a),
      connections:page(Object.values(cfg.connections??{}).map(r=>select(r,['name','enabled','canReply'])),a),provider_status:'not_queried'}:
      {platform:'stacked',linked:!!cfg.links?.[current.id],creator_id:current.id,settings:select(cfg,['liveSend','dashboardWrites','pollSeconds','lastPollAt']),provider_status:'not_queried'});
  }
  if(name==='chatting_saved_outbox') {
    checkPermission(c,user,a.platform==='telegram'?'/api/telegram/outbox':'/api/stacked/outbox');
    return result({platform:a.platform,queue:savedPage(store,a.platform==='telegram'?'telegram_outbox':'outbox',current.id,a,r=>select(r,OUTBOX_FIELDS))});
  }
  if(name==='chatting_saved_mass_activity') {
    checkPermission(c,user,`/api/stacked/c/${current.id}/mass`);
    return result({actions:savedPage(store,'audit',current.id,a,r=>select(r,SCALAR_FIELDS),"(json_extract(data,'$.operation') LIKE '%mass%' OR json_extract(data,'$.action') LIKE '%mass%')"),
      telegram_queue:savedPage(store,'telegram_outbox',current.id,a,r=>select(r,OUTBOX_FIELDS),"json_extract(data,'$.manual')=1"),
      limitations:['The native outreach draft endpoint returns drafts without saving them.','Stacked mass list/recipients exist only at the provider; this reader does not call them.','Telegram manual queue also contains individual manual sends; it is not labeled a complete mass-message history.']});
  }
  if(name==='chatting_conversation_state') {
    checkPermission(c,user,`/api/conversations/${conv.id}`);
    return result({conversation:select(conv,['id','creatorId','paused','takeover','mode','revision','controlEpoch','createdAt','updatedAt']),
      fan:select(conv.fan,['name','nickname','lists','timezone','ageStatus','consent','newSubscriber','spentUsd']),state:select(conv.state,STATE_FIELDS),computed_decision:'not_recomputed'});
  }
  if(name==='chatting_conversation_records') {
    checkPermission(c,user,`/api/conversations/${conv.id}`);
    if(a.view==='summary')return result({summary:select(store.get('chat_summary',conv.id),['conversationId','text','points','window','at','messages']),recorded_state_summary:conv.state?.summary??null});
    const kind={jobs:'job',memory:'memory',feedback:'qa_feedback'}[a.view];
    const fields={jobs:[...SCALAR_FIELDS,'kind','output','bubbles','talkMove','talkLine','checkBack','promised'],memory:['id','conversationId','key','value','kind','accepted','provenance','sourceMessageIds','updatedAt'],feedback:['id','creatorId','conversationId','jobId','kind','tags','note','better','at']}[a.view];
    return result({view:a.view,records:savedPage(store,kind,current.id,a,r=>({...select(r,fields),...(a.view==='memory'?{fact_key:r.key}:{})}),"json_extract(data,'$.conversationId')=?",[conv.id])});
  }
  if(name==='chatting_conversation_facts') {
    checkPermission(c,user,`/api/conversations/${conv.id}/facts`);const facts=await native(c,'facts.ts');
    return result({facts:page(facts.factsFor({store:viewStore},current,conv,now),a)});
  }
  if(name==='chatting_quiet_fans') {
    checkPermission(c,user,'/api/outreach/quiet');const outreach=await native(c,'outreach.ts');
    return result({fans:page(outreach.quietFans(viewStore,{creatorId:current.id,now}),a)});
  }
  if(name==='chatting_learning_report') {
    checkPermission(c,user,'/api/learning');const learning=await native(c,'learning.ts');
    // Native experiment registry is process-local. Load saved prompt state into
    // this reader's own module memory only; it performs no Store mutation.
    const prompts=await native(c,'prompts.ts');prompts.loadPrompts(viewStore);
    return result({creator_id:current.id,report:learning.learningReport(viewStore,{days:a.days??30,now}),scope:'this granted creator only'});
  }
  if(name==='chatting_learning_cycle_saved') {
    checkPermission(c,user,'/api/learning/cycle');
    return result(a.view==='run_metadata'?{run:select(store.get('meta','learning_cycle'),['at','queued','versions'])}:
      {queue:savedPage(store,'learn_queue',current.id,a,r=>select(r,[...SCALAR_FIELDS,'fan','her','heat','liked']))});
  }
  if(name==='chatting_team_directory'||name==='chatting_team_metrics'||name==='chatting_team_shifts') {
    checkPermission(c,user,name==='chatting_team_directory'?'/api/team':name==='chatting_team_metrics'?'/api/team/metrics':'/api/team/shifts');
    const team=await native(c,'team.ts');
    if(name==='chatting_team_directory')return result({team:page(team.teamMembers(viewStore).map(u=>{
      const safe={...u,accountIds:(u.accountIds??[]).filter(id=>ids.includes(id))};
      return team.employeeOf(safe,id=>store.get('creator',id)?.name??id);
    }),a),creator_assignments:'restricted to this approved grant'});
    if(name==='chatting_team_shifts'){const value=team.shifts(viewStore,now);return result({open:page(value.open,a),recent:page(value.recent,a)});}
    const metrics=team.teamMetrics(viewStore,a.window??'month',now);
    return result({...metrics,employees:page(metrics.employees,a),shifts:page(metrics.shifts,a),creator_scope:ids,attribution:'Native local team sends/offer ledger for these granted creators; no provider revenue refresh.'});
  }
  if(name==='chatting_audit_log') {
    checkPermission(c,user,'/api/audit');return result({audit:savedPage(store,'audit',current.id,a,r=>select(r,SCALAR_FIELDS))});
  }
  if(name==='chatting_prompt_overrides_saved') {
    checkPermission(c,user,'/api/prompts');
    if(i.tenant!=='main')fail('forbidden','Shared base prompt data is outside this tenant');
    const overrides=store.get('meta','prompt_overrides')??{},experiments=store.get('meta','prompt_experiments')??{};
    return result({overrides:page(Object.entries(overrides).map(([id,r])=>({id,...select(r,['text','updatedAt'])})),a),
      experiments:page(Object.entries(experiments).map(([id,r])=>({id,...select(r,['text','share','startedAt'])})),a),
      default_registry:'not_loaded_without_app_boot',last_runtime_prompt:'ephemeral_and_unavailable'});
  }
  if(name==='chatting_saved_lists') {
    checkPermission(c,user,`/api/creators/${current.id}/lists`);
    return result({lists:page((store.get('lists',current.id)??[]).map(r=>select(r,['id','name','count','description','color','creatorId','createdAt','updatedAt'])),a),provider_membership:'not_queried'});
  }
  if(name==='chatting_creator_voice_candidates') {
    checkPermission(c,user,`/api/creators/${current.id}/voice-candidates`);
    const saved=store.get('meta','voice_candidates:'+current.id);
    return result({saved_available:!!saved,observed_at:saved?.at??null,scanned:saved?.scanned??null,candidates:page((Array.isArray(saved)?saved:Array.isArray(saved?.candidates)?saved.candidates:[]).map(r=>select(r,['id','text','category','moment','level','score','source','chatId','messageId','at'])),a)});
  }
  fail('unknown_operation','Unsupported fixed reader',404);
}
