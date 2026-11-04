import {useEffect,useRef,useState} from 'react';
import {api,endpointMissing} from './api.ts';
import type {Conversation,Creator,Message} from '../shared/types.ts';

interface ReviewPayment{
  transactionId:string;status:'unmatched'|'needs_review';candidates?:string[];finalAfter?:number;
  transaction?:{buyerUserId:string;paidUnitAmount:number;currency:string;occurredAt:string};
}
function amount(payment:ReviewPayment){
  const value=payment.transaction?.paidUnitAmount,currency=payment.transaction?.currency;
  if(typeof value!=='number'||!Number.isSafeInteger(value))return 'Amount unavailable';
  if(!currency)return `${(value/100).toFixed(2)} · currency unavailable`;
  try{return new Intl.NumberFormat('en-US',{style:'currency',currency:currency.toUpperCase()}).format(value/100)+` ${currency.toUpperCase()}`;}
  catch{return `${(value/100).toFixed(2)} ${currency}`;}
}
function time(value:string|number|undefined){
  if(value===undefined)return undefined;
  const date=new Date(value);return Number.isFinite(date.getTime())?date:undefined;
}
function offerLabel(message:Message){
  return `$${message.offer!.price.toFixed(2)} · ${message.offer!.media?.map(m=>m.name||m.id).join(', ')||'Locked offer'} · ${time(message.at)?.toLocaleString()??message.id}`;
}
function creatorName(id:string,creators:Creator[]){const creator=creators.find(c=>c.id===id);return creator?.config.creatorName||creator?.name||id;}

function PaymentLinkDialog({payment,creators,onClose,onLinked}:{payment:ReviewPayment;creators:Creator[];onClose:()=>void;onLinked:(id:string)=>void}){
  const dialog=useRef<HTMLDialogElement>(null),mounted=useRef(false),lookup=useRef(0),inflight=useRef(false);
  const [conversations,setConversations]=useState<Conversation[]>([]),[conversationId,setConversationId]=useState(''),[messages,setMessages]=useState<Message[]>([]),[messageId,setMessageId]=useState(''),[loading,setLoading]=useState(true),[loadingOffers,setLoadingOffers]=useState(false),[busy,setBusy]=useState(false),[phase,setPhase]=useState<'choose'|'confirm'>('choose'),[error,setError]=useState('');
  useEffect(()=>{
    mounted.current=true;const node=dialog.current;node?.showModal();
    api<Conversation[]>('/api/conversations').then(value=>{if(mounted.current)setConversations(value.filter(c=>c.platform?.kind==='stacked'));}).catch(e=>{if(mounted.current)setError((e as Error).message);}).finally(()=>{if(mounted.current)setLoading(false);});
    return()=>{mounted.current=false;lookup.current++;node?.close();};
  },[]);
  useEffect(()=>{
    const version=++lookup.current;setMessages([]);setMessageId('');setError('');
    if(!conversationId){setLoadingOffers(false);return;}
    setLoadingOffers(true);
    api<{conversation:Conversation;messages:Message[]}>(`/api/conversations/${encodeURIComponent(conversationId)}`).then(value=>{
      if(!mounted.current||version!==lookup.current)return;
      if(value.conversation.id!==conversationId||value.conversation.platform?.kind!=='stacked')throw new Error('Select a Stacked conversation.');
      setMessages(value.messages.filter(m=>Number.isFinite(m.offer?.price)&&m.offer!.price>0));
    }).catch(e=>{if(mounted.current&&version===lookup.current)setError((e as Error).message);}).finally(()=>{if(mounted.current&&version===lookup.current)setLoadingOffers(false);});
  },[conversationId]);
  const conversation=conversations.find(c=>c.id===conversationId),message=messages.find(m=>m.id===messageId);
  async function link(){
    if(!conversation||!message||inflight.current)return;
    inflight.current=true;setBusy(true);setError('');
    try{
      // Recheck the chosen message; never substitute another offer or select a candidate automatically.
      const fresh=await api<{conversation:Conversation;messages:Message[]}>(`/api/conversations/${encodeURIComponent(conversationId)}`);
      if(!mounted.current)return;
      if(fresh.conversation.id!==conversationId||fresh.conversation.platform?.kind!=='stacked'||!fresh.messages.some(m=>m.id===messageId&&Number.isFinite(m.offer?.price)&&m.offer!.price>0)){
        setPhase('choose');setMessageId('');throw new Error('This offer is no longer available. Choose another one.');
      }
      const result=await api<{ok:boolean}>(`/api/stacked/payments/${encodeURIComponent(payment.transactionId)}/link`,'POST',{conversationId,messageId});
      if(!mounted.current)return;
      if(result.ok!==true)throw new Error('The payment link could not be confirmed.');
      onLinked(payment.transactionId);
    }catch(e){if(mounted.current)setError((e as Error).message);}
    finally{inflight.current=false;if(mounted.current)setBusy(false);}
  }
  const mismatch=payment.transaction?.buyerUserId&&conversation?.platform?.fanUserId&&payment.transaction.buyerUserId!==conversation.platform.fanUserId;
  return <dialog ref={dialog} className="v3-dialog" aria-labelledby="payment-link-title" onCancel={e=>{e.preventDefault();if(!busy)onClose();}}>
    <h2 id="payment-link-title">{phase==='choose'?'Link to offer':'Confirm payment link'}</h2>
    <p><strong>{amount(payment)}</strong><br/><small>Transaction: <code>{payment.transactionId}</code></small></p>
    {phase==='choose'?<>
      <label>Stacked conversation<select aria-label="Payment conversation" value={conversationId} disabled={loading||busy} onChange={e=>setConversationId(e.target.value)}><option value="">Select a conversation</option>{conversations.map(c=><option key={c.id} value={c.id}>{creatorName(c.creatorId,creators)} · {c.fan.name} · {c.platform!.fanUserId}</option>)}</select></label>
      {!loading&&!conversations.length&&<p className="muted">No Stacked conversations available.</p>}
      <label>Locked offer<select aria-label="Payment offer" value={messageId} disabled={!conversationId||loadingOffers||busy} onChange={e=>setMessageId(e.target.value)}><option value="">{loadingOffers?'Loading offers…':'Select an offer'}</option>{messages.map(m=><option key={m.id} value={m.id}>{offerLabel(m)}</option>)}</select></label>
      {conversationId&&!loadingOffers&&!messages.length&&!error&&<p className="muted">No locked offers in this conversation.</p>}
      <small>{loading?'Loading conversations…':'Only Stacked conversations and paid offer messages are listed.'}</small>
    </>:<>
      <dl className="v3-details"><div><dt>Creator</dt><dd>{creatorName(conversation!.creatorId,creators)}</dd></div><div><dt>Fan</dt><dd>{conversation!.fan.name}<small>{conversation!.platform!.fanUserId}</small></dd></div><div><dt>Offer</dt><dd>{offerLabel(message!)}</dd></div><div><dt>Payment buyer</dt><dd>{payment.transaction?.buyerUserId??'Unavailable'}</dd></div></dl>
      <p className="muted">Record this payment against the selected offer?</p>
      {mismatch&&<p className="warning">The payment buyer differs from the selected fan. Check the selection.</p>}
    </>}
    {error&&<p className="warning" role="alert">{error}</p>}
    <div className="v3-actions"><button autoFocus disabled={busy} onClick={onClose}>Cancel</button>{phase==='confirm'&&<button disabled={busy} onClick={()=>{setPhase('choose');setError('');}}>Back</button>}<button className="primary" disabled={busy||loading||loadingOffers||!conversation||!message} onClick={()=>phase==='choose'?setPhase('confirm'):void link()}>{busy?'Linking…':phase==='choose'?'Review link':'Confirm link'}</button></div>
  </dialog>;
}

export function PaymentsReview({creators,refreshKey}:{creators:Creator[];refreshKey:number}){
  const [payments,setPayments]=useState<ReviewPayment[]>(),[loading,setLoading]=useState(true),[error,setError]=useState(''),[notice,setNotice]=useState(''),[selected,setSelected]=useState<ReviewPayment>(),[now,setNow]=useState(Date.now());
  const request=useRef(0);
  async function refresh(){
    const version=++request.current;setLoading(true);setError('');
    try{const rows=await api<ReviewPayment[]>('/api/stacked/payments/review');if(version!==request.current)return;if(!Array.isArray(rows))throw new Error('Payments could not be loaded.');setPayments(rows);}
    catch(e){if(version===request.current)setError(endpointMissing(e)?'Payment review is not available on this server yet':(e as Error).message);}
    finally{if(version===request.current)setLoading(false);}
  }
  useEffect(()=>{void refresh();return()=>{request.current++;};},[refreshKey]);
  useEffect(()=>{const timer=setInterval(()=>setNow(Date.now()),15_000);return()=>clearInterval(timer);},[]);
  function linked(id:string){setPayments(rows=>rows?.filter(p=>p.transactionId!==id));setSelected(undefined);setNotice('Payment linked.');void refresh();}
  return <section className="payments-review" aria-label="Payments to review">
    <style>{`#holeai-extension-host .payments-review{border-top:1px solid var(--border);margin-top:22px;padding-top:18px}#holeai-extension-host .payments-review .v3-heading h3{margin:0}#holeai-extension-host .payment-time{display:block;margin-top:6px}#holeai-extension-host .payments-review article code{overflow-wrap:anywhere}#holeai-extension-host .payments-review article .v3-actions{margin-top:10px}`}</style>
    <div className="v3-heading"><h3>Payments to review</h3><button disabled={loading} onClick={()=>{setNotice('');void refresh();}}>Refresh payments</button></div>
    {loading&&<p className="muted" role="status">Loading payments…</p>}{error&&<p className="warning" role="alert">{error}</p>}{notice&&<p className="success" role="status">{notice}</p>}
    {!loading&&!error&&payments?.length===0&&<p className="muted">No payments need review.</p>}
    {payments?.map(payment=>{const occurred=time(payment.transaction?.occurredAt),retry=time(payment.finalAfter);return <article className="memory-fact" key={payment.transactionId} aria-label={`Payment ${payment.transactionId}`}><div className="v3-heading"><strong>{amount(payment)}</strong><span className="pill">{payment.status.replaceAll('_',' ')}</span></div><small className="payment-time"><time dateTime={occurred?.toISOString()}>{occurred?.toLocaleString()??'Time unavailable'}</time></small><small>Transaction: <code>{payment.transactionId}</code></small>{retry&&retry.getTime()>now&&<small className="payment-time">retrying until <time dateTime={retry.toISOString()}>{retry.toLocaleString()}</time></small>}{payment.candidates?.length? <small className="payment-time">{payment.candidates.length} candidate offer{payment.candidates.length===1?'':'s'}</small>:null}<div className="v3-actions"><button onClick={()=>{setNotice('');setSelected(payment);}}>Link to offer</button></div></article>;})}
    {selected&&<PaymentLinkDialog key={selected.transactionId} payment={selected} creators={creators} onClose={()=>setSelected(undefined)} onLinked={linked}/>}
  </section>;
}
