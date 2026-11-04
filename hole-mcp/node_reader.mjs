/** Fixed read-only adapters. Never boots an app, creates a session, or calls an RPC route.
 * Existing live domain prototypes supply projections. Constructors are deliberately
 * skipped because they migrate/seed/sync. SQLite enforces readOnly + query_only.
 */
import {DatabaseSync} from 'node:sqlite';
import {readFileSync, existsSync, realpathSync} from 'node:fs';
import {join, resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {createRequire} from 'node:module';
import {createHash} from 'node:crypto';
import {createInterface} from 'node:readline';
import net from 'node:net';
import {loadSelfDomain} from './domain_loader.mjs';
import {extendedCall} from './node_extensions.mjs';
import {taskCreateContext} from './self_task_writes.mjs';
import {adminReadCall} from './holeai_reads.mjs';
import {chatParityCall} from './chat_parity_node.mjs';
import {selfExtraCall} from './self_extra.mjs';
import {telegramRevenueCall} from './telegram_revenue.mjs';

const selfApp = process.env.MCP_SELF_APP || '/opt/transcendence/app';
const selfData = process.env.MCP_SELF_DATA || '/opt/transcendence/data';
const chatApp = process.env.MCP_CHAT_APP || '/opt/holeai/app';
const chatData = process.env.MCP_CHAT_DATA || '/opt/holeai/data';
const fail = (code, message, status=403) => {throw Object.assign(new Error(message), {code,status});};
globalThis.fetch = async () => fail('read_side_effect_blocked','Provider network calls are disabled',503);
net.Socket.prototype.connect = function() {return fail('read_side_effect_blocked','Network calls are disabled',503);};
const opened = new Map();
function ro(path) {
  if (!existsSync(path)) fail('domain_unavailable','This saved workspace is unavailable',503);
  const key = realpathSync(path);
  if (opened.has(key)) return opened.get(key);
  // 2026-10-18: an idle WAL workspace (no -wal/-shm, e.g. a member not using Self right now)
  // cannot be opened read-only without creating -shm; read it as an immutable snapshot, uncached.
  let db, idle = false;
  try { db = new DatabaseSync(key,{readOnly:true}); db.prepare('SELECT 1 FROM sqlite_master LIMIT 1').get(); }
  catch (error) {
    if (existsSync(key+'-wal') || existsSync(key+'-shm')) throw error;
    db = new DatabaseSync(new URL('file://'+key+'?immutable=1'),{readOnly:true}); idle = true;
  }
  db.exec('PRAGMA query_only=ON; PRAGMA busy_timeout=1500');
  if (!idle) opened.set(key,db);
  return db;
}
const schemaId = /^[A-Za-z0-9_.:@-]{1,160}$/;
function validateIdentity(i) {
  if (!i || !schemaId.test(i.subject) || !/^[a-z0-9_-]{1,64}$/.test(i.tenant) || !['Vincent','Eleanor'].includes(i.owner)) fail('forbidden','Identity scope rejected');
  if (!i.subject.startsWith(i.tenant+'.')) fail('forbidden','Identity tenant mismatch');
}
function paginate(rows, a) {
  const offset = a.offset ?? 0, limit = a.limit ?? 20;
  if (!Number.isInteger(offset)||offset<0||offset>10000||!Number.isInteger(limit)||limit<1||limit>50) fail('invalid_arguments','Invalid page',400);
  return {items:rows.slice(offset,offset+limit),total:rows.length,offset,next_offset:offset+limit<rows.length?offset+limit:null};
}
let selfDomain;
const diagnostic=(stage)=>{if(process.env.MCP_DEVELOPER_DIAGNOSTICS==='1') process.stderr.write(JSON.stringify({node_read_stage:stage})+'\n');};
async function loadSelf() {
  if (selfDomain) return selfDomain;
  selfDomain = await loadSelfDomain(selfApp);
  diagnostic('self_domain_loaded');
  return selfDomain;
}
async function selfWorkspace(i) {
  validateIdentity(i);
  await holeIdentity(i,'self');
  if (!/^[a-f0-9-]{36}$/.test(i.account_id??'')) fail('forbidden','No Self account binding');
  const account = ro(join(selfData,'server.sqlite')).prepare('SELECT id,email,name,status FROM accounts WHERE id=?').get(i.account_id);
  if (!account || account.status!=='active' || account.email !== i.subject.toLowerCase()+'@holeai.sso') fail('forbidden','Self owner binding rejected');
  const {AppDatabase,PlanningService} = await loadSelf();
  const database = Object.create(AppDatabase.prototype);
  database.path = join(selfData,'workspaces',i.account_id,'transcendence-os.sqlite');
  database.db = ro(database.path);
  // This existing helper creates an ID if missing. Reads must never do that.
  database.companyDeviceId = () => database.getSetting('company_device_id_v1') || fail('domain_unavailable','Saved device identity is missing',503);
  const planning = Object.create(PlanningService.prototype);
  planning.database = database;
  return {database,planning};
}
let Store,allowed,publicUser;
async function holeIdentity(i,mode) {
  validateIdentity(i);
  const path = i.tenant==='main'?join(chatData,'workspace.sqlite'):join(chatData,'tenants',i.tenant,'workspace.sqlite');
  if (!Store) ({Store} = await import(pathToFileURL(join(chatApp,'server/store.ts')).href));
  if (!allowed) ({allowed,publicUser} = await import(pathToFileURL(join(chatApp,'server/accounts.ts')).href));
  const store = Object.create(Store.prototype);
  store.db = ro(path);
  const user = store.get('user',i.subject.slice(i.tenant.length+1));
  if (!user || user.disabled || user.removed || !((i.owner==='Vincent'&&user.role==='owner')||(user.name||'').trim().toLowerCase()===i.owner.toLowerCase())) fail('forbidden','Chatting owner binding rejected');
  if(i.role!==user.role) fail('forbidden','The current backend role no longer matches this connection');
  // Keep the signed-in user's live permissions narrower than the grant, if revoked.
  if (user.role!=='owner' && !user.modes?.includes(mode)) fail('forbidden','Domain access has been revoked');
  return {store,user};
}
const chatStore=i=>holeIdentity(i,'chatting');
function creator(i,user,id) {
  if (!schemaId.test(id??'')||!i.creator_ids?.includes(id)) fail('forbidden','Creator is outside this connection');
  const assigned = user.accountIds;
  if (user.role!=='owner' && Array.isArray(assigned) && assigned.length && !assigned.includes(id)) fail('forbidden','Creator assignment has changed');
}
const select=(x,keys)=>Object.fromEntries(keys.filter(k=>Object.hasOwn(x,k)).map(k=>[k,x[k]]));
const CREATOR_FIELDS=['id','name','handle','platform','revision'];
const CONV_FIELDS=['id','creatorId','fan','paused','takeover','mode','platform','createdAt','updatedAt'];
const SELF_DATABASES=new Set(['db_projects','db_goals','db_input_goals','db_areas','db_metrics','db_war_notes']);

async function call(req) {
  const {op,identity:i,args:a={}}=req;
  if(op==='telegram_revenue.read')return telegramRevenueCall(i,a,{chatStore,creator,chatApp,permitted:(user,route,method)=>allowed(publicUser(user),route,method)});
  if(op.startsWith('self_extra.'))return selfExtraCall(op.slice(11),a,await selfWorkspace(i));
  if(op.startsWith('chat_parity.'))return chatParityCall(op.slice(12),a,chatApp);
  if(op.startsWith('admin_read.'))return adminReadCall(op.slice(11),i,a,{chatStore,creator,chatApp,
    permitted:(user,route,method)=>allowed(publicUser(user),route,method)});
  if(op.startsWith('extended.'))return extendedCall(op.slice(9),i,a,{selfWorkspace,loadSelf,chatStore,creator,paginate,chatApp,
    permitted:(user,route,method)=>allowed(publicUser(user),route,method)});
  if (op==='identity.check') {
    if(!['self','marketing','chatting'].includes(a.mode)) fail('forbidden','Unsupported identity check');
    await holeIdentity(i,a.mode);
    return {active:true};
  }
  if (op.startsWith('self.')) {
    const {database,planning}=await selfWorkspace(i);
    if(op==='self.task_create_context')return taskCreateContext(database,i,a.project_id);
    if (op==='self.war_map') {
      const day=a.date??new Date().toISOString().slice(0,10);
      if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) fail('invalid_arguments','Invalid date',400);
      const view=planning.snapshot(day,'local_only',undefined,'week');
      const data={owner:i.owner,week_start:view.weekStart,week_end:view.weekEnd,calendar_status:'not_refreshed'};
      for (const key of ['tasks','workBlocks','projects','outcomeGoals','inputGoals','warMapNotes','areas','metrics','observations']) data[key]=paginate(view[key]??[],a);
      return {...data,_freshness:{provider_observed_at:null,source:'current canonical PlanningService.snapshot; read-only database'}};
    }
    if (op==='self.task') {
      if (!schemaId.test(a.task_id??'')) fail('invalid_arguments','Invalid task ID',400);
      const wrapper=database.get('workspaceRecords','db_tasks:'+a.task_id);
      if (!wrapper || wrapper.archived===true&&!a.include_archived) fail('not_found','Task not found in this workspace',404);
      return {task:database.getWorkspaceRecord('db_tasks',a.task_id),archived:wrapper.archived===true,
              revision:createHash('sha256').update(JSON.stringify(wrapper)).digest('hex'),
              _freshness:{provider_observed_at:null,record_updated_at:wrapper.updatedAt??null}};
    }
    if (op==='self.index') return paginate(database.list('workspaceDatabases').filter(d=>d.archived!==true).map(d=>select(d,['id','name','title','icon','updatedAt'])),a);
    if (op==='self.records'&&SELF_DATABASES.has(a.database_id)) return paginate(database.listWorkspaceRecords(a.database_id),a);
    fail('unknown_operation','Unsupported Self read',404);
  }
  if (op.startsWith('chat.')) {
    const {store,user}=await chatStore(i);
    const route = op==='chat.creators'?'/api/creators':op==='chat.notifications'?'/api/notifications':op==='chat.records'&&a.kind==='qa_feedback'?'/api/feedback':op==='chat.records'?`/api/creators/${a.creator_id}/${{script:'scripts',catalog:'catalog',custom:'customs'}[a.kind]??'unavailable'}`:'/api/conversations';
    if (!allowed(publicUser(user),route,'GET')) fail('forbidden','The current backend permissions reject this read');
    if (op==='chat.creators') return paginate(i.creator_ids.map(id=>{creator(i,user,id);return store.get('creator',id);}).filter(Boolean).map(c=>select(c,CREATOR_FIELDS)),a);
    if (op==='chat.notifications') {
      const rows=user.role==='owner'?store.all('notification'):i.creator_ids.flatMap(id=>store.latest('notification',id,(a.offset??0)+(a.limit??20)));
      return paginate(rows.sort((x,y)=>(y.at??0)-(x.at??0)),a);
    }
    creator(i,user,a.creator_id);
    if (op==='chat.conversations') return paginate(store.latest('conversation',a.creator_id,(a.offset??0)+(a.limit??20)+1).map(c=>select(c,CONV_FIELDS)),a);
    if (op==='chat.conversation') {
      const conversation=store.get('conversation',a.conversation_id);
      if (!conversation||conversation.creatorId!==a.creator_id) fail('not_found','Conversation not found in this creator scope',404);
      return {conversation:select(conversation,CONV_FIELDS),messages:paginate(store.byConversation('message',a.conversation_id),a),
              _freshness:{provider_observed_at:null,local_record_updated_at:conversation.updatedAt??null}};
    }
    if (op==='chat.records'&&['script','catalog','custom','qa_feedback'].includes(a.kind)) {
      const rows=a.kind==='script'?(store.get('scripts',a.creator_id)??[]):a.kind==='catalog'?(store.get('catalog',a.creator_id)??[]):store.latest(a.kind,a.creator_id,(a.offset??0)+(a.limit??20)+1);
      return paginate(rows,a);
    }
    fail('unknown_operation','Unsupported Chatting read',404);
  }
  fail('unknown_operation','Unsupported domain operation',404);
}

for await (const line of createInterface({input:process.stdin,crlfDelay:Infinity})) {
  let id;
  try {
    if (Buffer.byteLength(line)>256000) fail('invalid_arguments','Request too large',413);
    const req=JSON.parse(line);id=req.id;
    diagnostic('received_'+req.op);
    const data=await call(req);
    const result=JSON.stringify({id,ok:true,data});
    if(Buffer.byteLength(result)>500000) fail('result_too_large','Use a narrower page',413);
    process.stdout.write(result+'\n');
  } catch(e) {
    if(process.env.MCP_DEVELOPER_DIAGNOSTICS==='1') process.stderr.write(JSON.stringify({node_read_error:e.code??'domain_error',message:String(e.message).slice(0,150)})+'\n');
    process.stdout.write(JSON.stringify({id,ok:false,code:e.code??'domain_error',status:e.status??503,
      error:e.status?e.message:'The current saved domain projection is unavailable'})+'\n');
  }
}
for (const db of opened.values()) db.close();
