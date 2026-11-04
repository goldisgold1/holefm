/** Separate fixed stdin worker. No listen socket, credentials, tenant selection or generic RPC. */
import {createInterface} from 'node:readline';
import net from 'node:net';
import {createWriteAccess} from './self_write_access.mjs';
import {mutatePersonalTask,fail} from './self_task_writes.mjs';
import {goalContext,goalWrite,noteContext,noteSave,ownerSyncEvidence,companyDeliver,taskTimeBlock,calendarPolicyApply,metricContext,metricLog,fitnessLog,metricDefinitionContext,metricDefinitionSave,fitnessSummary,fitnessProfileUpdate,mealLog,databaseRows,databaseRowSave,sleepOverview,sleepLog,habitsRead,habitLog,habitSave,morningRoutine,morningCheck,timeReport,accountingRead,accountingPost,accountingPostDraft,executionContext,identityVoteLog,timeEntrySave,dayClose,weekEnd,accountingReverse,progressionRead,rewardClaim,pageContext,pageAppend,doctrineRead,pageContextV2,pageEdit,pageCreate,resistanceContext,resistanceDefeat,resistanceFelt,resistanceResolve,morningResistance,selfLoopStats} from './planning_candidate/self_planning.mjs';

globalThis.fetch=async()=>fail('provider_action_blocked','Provider actions are outside this write grant');
net.Socket.prototype.connect=function(){return fail('provider_action_blocked','Network actions are outside this write grant');};
let bindings={};try{bindings=JSON.parse(process.env.MCP_SELF_WRITE_BINDINGS??'{}');}catch{}
const access=createWriteAccess({enabled:process.env.MCP_ENABLE_SELF_WRITES==='1',bindings,
  // Only the private Python worker supplies identities in this mode, after
  // signature + current grant/SSO validation on the original OAuth request.
  // stdin is a private parent-owned pipe; the public tool has no such option.
  verifyCurrentIdentity:process.env.MCP_WORKER_ATTESTED_IDENTITY==='1'?async()=>{}:undefined,
  selfApp:process.env.MCP_SELF_APP||'/opt/transcendence/app',selfData:process.env.MCP_SELF_DATA||'/opt/transcendence/data',
  chatApp:process.env.MCP_CHAT_APP||'/opt/holeai/app',chatData:process.env.MCP_CHAT_DATA||'/opt/holeai/data'});
try {
  for await(const line of createInterface({input:process.stdin,crlfDelay:Infinity})) {
    let id,ctx;
    try {
      if(Buffer.byteLength(line)>64000)fail('invalid_arguments','Write request too large',413);
      const request=JSON.parse(line);id=request.id;
      const actions={'self.task_create':'create','self.task_update':'update','self.task_schedule':'schedule','self.task_archive':'archive'};
      // 2026-10-18 owner-requested planning operations (planning_candidate/self_planning.mjs).
      const planning={'self.goal_context':c=>goalContext(c,request.args),'self.goal_create':c=>goalWrite(c,'create',request.args),
        'self.goal_update':c=>goalWrite(c,'update',request.args),'self.war_note_context':c=>noteContext(c,request.args),
        'self.war_note_save':c=>noteSave(c,request.args),'self.company_owner_evidence':c=>ownerSyncEvidence(c,request.args,{bindings,selfData:process.env.MCP_SELF_DATA||'/opt/transcendence/data'}),
        'self.task_time_block':c=>taskTimeBlock(c,request.args),'self.calendar_policy_apply':c=>calendarPolicyApply(c,request.args),
        'self.metric_context':c=>metricContext(c,request.args),'self.metric_log':c=>metricLog(c,request.args),'self.fitness_log':c=>fitnessLog(c,request.args),
        'self.metric_definition_context':c=>metricDefinitionContext(c,request.args),'self.metric_definition_save':c=>metricDefinitionSave(c,request.args),
        'self.fitness_summary':c=>fitnessSummary(c,request.args),'self.fitness_profile_update':c=>fitnessProfileUpdate(c,request.args),'self.meal_log':c=>mealLog(c,request.args),
        'self.database_rows':c=>databaseRows(c,request.args),'self.database_row_save':c=>databaseRowSave(c,request.args),
        'self.sleep_overview':c=>sleepOverview(c,request.args),'self.sleep_log':c=>sleepLog(c,request.args),'self.habits':c=>habitsRead(c,request.args),
        'self.habit_log':c=>habitLog(c,request.args),'self.habit_save':c=>habitSave(c,request.args),'self.morning_routine':c=>morningRoutine(c,request.args),
        'self.morning_check':c=>morningCheck(c,request.args),'self.time_report':c=>timeReport(c,request.args),'self.accounting_read':c=>accountingRead(c,request.args),'self.accounting_post_draft':c=>accountingPostDraft(c,request.args),'self.execution_context':c=>executionContext(c,request.args),'self.identity_vote_log':c=>identityVoteLog(c,request.args),'self.time_entry_save':c=>timeEntrySave(c,request.args),'self.day_close':c=>dayClose(c,request.args),'self.week_end':c=>weekEnd(c,request.args),'self.accounting_post':c=>accountingPost(c,request.args),'self.accounting_reverse':c=>accountingReverse(c,request.args),'self.progression_read':c=>progressionRead(c,request.args),'self.reward_claim':c=>rewardClaim(c,request.args),'self.page_context':c=>pageContextV2(c,request.args),'self.page_edit':c=>pageEdit(c,request.args),'self.page_create':c=>pageCreate(c,request.args),'self.resistance_context':c=>resistanceContext(c,request.args),'self.resistance_defeat':c=>resistanceDefeat(c,request.args),'self.resistance_felt':c=>resistanceFelt(c,request.args),'self.resistance_resolve':c=>resistanceResolve(c,request.args),'self.morning_resistance':c=>morningResistance(c,request.args),'self.loop_stats':c=>selfLoopStats(c,request.args),'self.page_append':c=>pageAppend(c,request.args),'self.doctrine_read':c=>doctrineRead(c,request.args),
        'self.company_deliver':c=>companyDeliver(c,request.args,{selfData:process.env.MCP_SELF_DATA||'/opt/transcendence/data'})};
      if((!Object.hasOwn(actions,request.op)&&!Object.hasOwn(planning,request.op))||Object.keys(request).some(k=>!['id','op','identity','args'].includes(k))) fail('unknown_operation','Unsupported write operation',404);
      ctx=await access.context(request.identity,'self.tasks.write');
      const data=Object.hasOwn(planning,request.op)?await planning[request.op](ctx):await mutatePersonalTask(ctx,actions[request.op],request.args);
      process.stdout.write(JSON.stringify({id,ok:true,data})+'\n');
    }catch(error){
      // Never relay native errors containing field values, paths or private records.
      process.stdout.write(JSON.stringify({id,ok:false,code:error.status?error.code:'domain_error',status:error.status??503,
        error:error.status?error.message:'The canonical task change was rejected; no receipt was committed'})+'\n');
    }finally{ctx?.close();}
  }
} finally {access.close();}
