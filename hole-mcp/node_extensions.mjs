/** Fixed additional read projections. No generic entity, SQL or RPC capability. */
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const fail=(code,message,status=403)=>{throw Object.assign(new Error(message),{code,status});};
const select=(row,keys)=>Object.fromEntries(keys.filter(k=>Object.hasOwn(row,k)).map(k=>[k,row[k]]));
const SELF_VIEWS={
  self_habits:{habits:'habits',logs:'habitLogs'},self_morning:{items:'morningRoutineItems',logs:'morningRoutineLogs'},
  self_focus_history:{sessions:'focusSessions',segments:'focusSegments'},self_activity_history:{segments:'activitySegments',review_items:'activityReviewItems'},
  self_metric_observations:{observations:'observations'},
  self_priority_day_history:{days:'priorityDayLogs'},
  self_progress_history:{rewards:'rewardEvents',character_state:'characterStates',weekly_results:'weekGameResults'},
  self_beliefs:{maps:'beliefMaps',evidence:'beliefEvidence',experiments:'beliefExperiments'},
  self_resistance_history:{resistance:'resistanceLogs',recovery:'recoveryLogs',identity_votes:'identityVoteLogs'},
  self_workspace_automations:{definitions:'automations',runs:'automationRuns'},
};

function entityPage(database,domain,entity,a,where='',params=[]) {
  // entity is supplied exclusively by the fixed mapping above. Table names come
  // from the live app's own ENTITY_TABLES, never a caller string.
  const table=domain.ENTITY_TABLES[entity];
  if(!/^[a-z_]+$/.test(table??''))fail('domain_version_changed','The saved entity mapping requires review',503);
  const limit=a.limit??20,offset=a.offset??0;
  const rows=database.db.prepare(`SELECT data_json FROM ${table}${where?' WHERE '+where:''} ORDER BY updated_at DESC LIMIT ? OFFSET ?`).all(...params,limit+1,offset);
  return {items:rows.slice(0,limit).map(domain.parseRow),total:null,total_exact:false,offset,next_offset:rows.length>limit?offset+limit:null,
    _freshness:{provider_observed_at:null,source:'bounded current saved records; no recalculation'}};
}

let crm,life,texting;
export async function extendedCall(name,i,a,c) {
  if(name.startsWith('self_')) {
    const {database}=await c.selfWorkspace(i);const domain=await c.loadSelf();
    if(name==='self_workspace_records') {
      const metadata=database.get('workspaceDatabases',a.database_id);
      if(!metadata||metadata.archived)fail('not_found','Workspace database not found in this account',404);
      // Formulas and rollups use the app projection. There is no system-table selector.
      return c.paginate(database.listWorkspaceRecords(a.database_id),a);
    }
    if(name==='self_pages')return c.paginate(database.listWorkspacePages(),a);
    if(name==='self_page_blocks') {
      const page=database.get('workspacePages',a.page_id);
      if(!page||page.archived||page.workspaceId!==(database.getSetting('active_workspace_id')??'workspace_primary'))fail('not_found','Page not found in this workspace',404);
      return c.paginate(database.listPageBlocks(a.page_id),a);
    }
    if(name==='self_trash')return entityPage(database,domain,'trashEntries',a);
    if(name==='self_sleep') {
      const rows=database.db.prepare('SELECT * FROM sleep_logs ORDER BY date DESC LIMIT ? OFFSET ?').all((a.limit??20)+1,a.offset??0);
      const limit=a.limit??20,offset=a.offset??0;
      return {items:rows.slice(0,limit).map(row=>database.sleepLogFromRow(row)),total:null,total_exact:false,offset,next_offset:rows.length>limit?offset+limit:null};
    }
    const views=SELF_VIEWS[name];
    if(views) {
      const view=a.view??Object.keys(views)[0],entity=views[view];
      if(!entity)fail('invalid_arguments','Unsupported saved-record view',400);
      return entityPage(database,domain,entity,a);
    }
    fail('unknown_operation','Unsupported Self read',404);
  }
  if(name.startsWith('chatting_')) {
    const {store,user}=await c.chatStore(i);
    const route=name==='chatting_team'?'/api/team':name==='chatting_saved_analytics'?'/api/analytics':
      name.startsWith('chatting_fan')?`/api/creators/${a.creator_id}/fans`:name==='chatting_creator_profile'?`/api/creators/${a.creator_id}/${a.view==='life'?'life':a.view==='texting'?'texting':'today'}`:'/unavailable';
    if(!c.permitted(user,route,'GET'))fail('forbidden','Current backend permissions reject this read');
    if(name==='chatting_team')return c.paginate(store.all('user').filter(row=>!row.removed).map(row=>select(row,['id','username','name','role','modes','title','teamRole','permissions','accountIds','commissionRate','email','disabled','createdAt'])),a);
    c.creator(i,user,a.creator_id);
    const creator=store.get('creator',a.creator_id);if(!creator)fail('not_found','Creator not found',404);
    if(name==='chatting_saved_analytics') {
      const limit=a.limit??20,offset=a.offset??0;
      const page=(kind,keys)=>{const rows=store.latest(kind,a.creator_id,offset+limit+1);return {items:rows.slice(offset,offset+limit).map(row=>select(row,keys)),total:null,total_exact:false,offset,next_offset:rows.length>offset+limit?offset+limit:null};};
      return {jobs:page('job',['id','creatorId','status','source','pipeline','cost','inputTokens','outputTokens','calls','createdAt']),
        purchases:page('purchase',['id','creatorId','fanId','amount','price','status','at','createdAt']),
        note:'Saved creator-scoped local observations; no provider revenue or delivery confirmation.'};
    }
    if(name==='chatting_creator_profile') {
      if(a.view==='today')return {creator_id:creator.id,view:'today',saved:store.get('meta','today:'+creator.id)??null};
      if(a.view==='life') {
        life??=await import(pathToFileURL(join(c.chatApp,'server/life.ts')).href);
        const clock=life.herClock(creator.config??{},Date.now());
        return {creator_id:creator.id,view:'life',clock,storylines:store.get('life',life.lifeKey(creator.id))?.storylines??[],saved_day:store.get('life_day',life.dayKey(creator.id,clock.date))??null};
      }
      if(a.view==='texting') {
        texting??=await import(pathToFileURL(join(c.chatApp,'server/texting.ts')).href);
        return {creator_id:creator.id,view:'texting',profile:texting.textingProfile(store,creator.id,creator.config?.voiceExamples??[])};
      }
      return {creator:select(creator,['id','name','handle','platform']),view:'persona',profile:select(creator.config??{},['persona','herFacts','voiceExamples','timezone','language'])};
    }
    if(name==='chatting_fans'||name==='chatting_fan_dossier') {
      crm??=await import(pathToFileURL(join(c.chatApp,'server/crm.ts')).href);
      // Native projections keep their real definitions; fail rather than silently
      // truncate a source and manufacture a complete fan spend/AI-cost number.
      const bounded=Object.create(store);
      bounded.all=(kind,creatorId)=>{
        if(creatorId!==a.creator_id)fail('forbidden','The native projection requested another creator');
        const cap=kind==='conversation'?500:2000;
        const rows=store.db.prepare('SELECT data FROM records WHERE kind=? AND creator_id=? ORDER BY updated_at,id LIMIT ?').all(kind,creatorId,cap+1);
        if(rows.length>cap)fail('source_too_large','This creator needs a native paginated fan projection before a complete read is safe',413);
        return rows.map(row=>JSON.parse(row.data));
      };
      const engine={store:bounded,messages:conversationId=>{
        const rows=store.byConversation('message',conversationId);
        if(rows.length>5000)fail('source_too_large','Conversation projection exceeds the safe saved-message bound',413);
        return rows.map((row,index)=>({row,index})).sort((x,y)=>(x.row.at-y.row.at)||((x.row.sequence??x.index)-(y.row.sequence??y.index))).map(x=>x.row);
      }};
      if(name==='chatting_fans') {
        const view=crm.listFans(engine,a.creator_id);return {fans:c.paginate(view.fans,a),lists:c.paginate(view.lists,a)};
      }
      const matches=crm.conversationsForFan(engine,a.creator_id,a.fan_id);
      if(!matches.length)fail('not_found','Fan not found in this creator scope',404);
      return {fan_id:a.fan_id,dossier:crm.fanDossier(engine,a.creator_id,a.fan_id)};
    }
  }
  fail('unknown_operation','Unsupported additional domain read',404);
}
