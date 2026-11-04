import {ENGINE_DEFAULTS,type AIConfig,type Conversation,type Decision} from '../shared/types.ts';

export function heatLabel(heat:unknown){
  const labels=['normal','flirty','suggestive','explicit'];
  return typeof heat==='number'&&Number.isInteger(heat)&&heat>=0&&heat<=3?`${heat} · ${labels[heat]}`:'—';
}
export function serviceLabel(value:unknown){
  const names:Record<string,string>={videocalls:'Video call',phonecalls:'Phone call',customVideos:'Custom video',customPhotos:'Custom photo',unknown:'Unknown',none:'None'};
  return typeof value==='string'?(Object.hasOwn(names,value)?names[value]:value):'None';
}
export function V3DecisionCard({conversation,decision,config}:{conversation:Conversation;decision:Decision;config:AIConfig}){
  const silenceLimit=decision.funnel?.thresholds?.coldThreshold??config.pacing?.coldThreshold??ENGINE_DEFAULTS.pacingDefaults.coldThreshold;
  const listOverride=conversation.fan.lists.some(id=>Object.hasOwn(config.listOverrides??{},id));
  const request=decision.serviceRequest;
  return <section className="card inset"><h3>Controller decision</h3><dl className="v3-details">
    <div><dt>Beat</dt><dd>{decision.beat?.replaceAll('_',' ')??'—'}</dd></div>
    <div><dt>Heat ceiling</dt><dd>{heatLabel(decision.heatCeiling)}</dd></div>
    <div><dt>Conversation heat</dt><dd>{heatLabel(decision.funnel?.heat)}</dd></div>
    <div><dt>Session</dt><dd>{decision.funnel?.session??conversation.state.sessionId??'—'}</dd></div>
    <div><dt>VIP mention</dt><dd>{decision.vipMention||'None'}</dd></div>
    <div><dt>Service unavailable</dt><dd>{serviceLabel(decision.serviceUnavailable)}</dd></div>
    <div><dt>Service request</dt><dd>{request?serviceLabel(request.type):'None'}{request?.ratePerMin!==undefined&&<small>${request.ratePerMin}/min · for the team</small>}</dd></div>
    <div><dt>Unanswered</dt><dd>{conversation.state.unanswered??0} / {silenceLimit}<small>turns of silence</small></dd></div>
  </dl>{listOverride&&<p className="warning">This fan is in a customized fan list: its mode and aggressiveness apply</p>}</section>;
}
export function OfferHistory({conversation}:{conversation:Conversation}){
  const offers=conversation.state.offers??[];
  return <section className="card inset"><h3>Offer history</h3>{offers.length?<div className="v3-table-scroll"><table className="v3-offers" aria-label="Conversation offers"><thead><tr><th>Status</th><th>Price</th><th>Source</th><th>Session</th></tr></thead><tbody>{offers.map(offer=><tr key={offer.id}><td>{offer.status}</td><td>{Number.isFinite(offer.price)?`$${offer.price.toFixed(2)}`:'—'}</td><td>{offer.source}</td><td><code className="v3-session">{offer.sessionId||'—'}</code></td></tr>)}</tbody></table></div>:<p className="muted">No sent offers yet.</p>}</section>;
}
