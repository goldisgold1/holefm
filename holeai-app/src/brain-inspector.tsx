import type {AIConfig,Conversation,Decision,Job} from '../shared/types.ts';
import {heatLabel,serviceLabel,V3DecisionCard} from './v3-inspector.tsx';

export function BrainInspector({conversation,jobs,context,decision,config}:{conversation:Conversation;jobs:Job[];context:any;decision:Decision;config:AIConfig}){
  const brain=conversation.state.brain,job=[...jobs].reverse().find(j=>j.pipeline==='two_layer');
  return <><div className="card inset"><h3>Brain evaluation</h3><p className="muted">Interprets the fan. The controller applies the saved HTML settings; the Replier writes the permitted response.</p>{brain?<>
    <dl className="v3-details">{[['Intent',brain.intent],['Conversation',brain.engagement],['Offer interest',brain.offerInterest],['Certainty',brain.certainty],['Human review',brain.humanReview],['Interest turns',String(conversation.state.interestTurns??0)],['Heat',heatLabel(brain.heat)],['Service type',serviceLabel(brain.serviceType)],['Vulnerability',brain.vulnerability??'—'],['Hard limit',brain.hardLimit===true?'Yes':brain.hardLimit===false?'No':'—']].map(([name,value])=><div key={name}><dt>{name}</dt><dd>{value.replaceAll('_',' ')}</dd></div>)}</dl>
    <h4>Writing brief</h4><p>{brain.writingBrief.focus}</p>{brain.writingBrief.questionToAddress&&<p>{brain.writingBrief.questionToAddress}</p>}
    <h4>Requested content</h4><p>{brain.requestedContent.terms.join(', ')||'No specific collection requested'} · {brain.requestedContent.mediaType}</p>
    <details><summary>Message evidence</summary>{brain.evidence.map((e,i)=><p key={i}><code>{e.messageId}</code><br/>{e.quote}</p>)}</details>
  </>:<p>Awaiting evaluation of the latest fan message. No buying intent is assumed.</p>}</div>
  <V3DecisionCard conversation={conversation} decision={decision} config={config}/>
  {job&&<div className="card inset"><h3>Pipeline execution</h3><p>{job.phase==='brain'?'Evaluating the fan':job.phase==='replier'?'Writing the response':'Evaluation and response'} · {job.status.replaceAll('_',' ')}</p><small>{job.brain?.source==='replay'?'Fixture evaluation — no model call':job.brain?.model||'Brain not completed'}</small>{job.calls?.map((call,i)=><div className="memory-fact" key={i}><strong>{call.role==='brain'?'Brain':'Replier'}</strong><p>{call.model}</p><small>${call.cost.toFixed(5)} · {call.costStatus} · {call.inputTokens} in / {call.outputTokens} out{call.finishedAt&&call.startedAt?` · ${((call.finishedAt-call.startedAt)/1000).toFixed(2)} s`:''}</small></div>)}{job.error&&<p className="warning">{job.error}</p>}</div>}
  <div className="card inset"><details><summary>Next Brain context</summary><p className="muted">Bounded history, accepted notes, saved settings and approved catalog metadata. This preview is recomputed for the current conversation.</p><pre>{JSON.stringify(context,null,2)}</pre></details></div></>;
}
