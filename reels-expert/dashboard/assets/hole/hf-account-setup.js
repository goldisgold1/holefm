/* Fresh account confirmations. Never performs platform actions or awards qualification. */
(() => {
  'use strict';
  const API = '/api/account-setup', records = new Map();
  let active = null, sequence = 0;
  const esc = value => String(value == null ? '' : value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const clock = () => typeof performance !== 'undefined' && performance.now ? performance.now() : Date.now();
  const current = s => active === s && s.box.isConnected;
  const copy = value => JSON.parse(JSON.stringify(value));
  function record(id) {
    if (!records.has(id)) records.set(id, {id,view:null,draft:null,base:null,baseRevision:null,readSequence:0,busy:false,retry:null,error:'',notice:'',receivedAt:0});
    return records.get(id);
  }
  function validView(v,id) {
    return !!v && v.ok === true && v.profile_id === id && v.revision != null && typeof v.enrolled === 'boolean' &&
      typeof v.can_enroll === 'boolean' && Array.isArray(v.checks) && v.checks.every(c => c && typeof c.id === 'string' && ['account','qualification'].includes(c.group) && typeof c.confirmed === 'boolean' && typeof c.evidence === 'string') &&
      new Set(v.checks.map(c=>c.id)).size === v.checks.length && v.cooldown && typeof v.cooldown === 'object' &&
      v.status && typeof v.status.account_ready === 'boolean' && typeof v.status.qualification_ready === 'boolean' && Array.isArray(v.status.missing);
  }
  function splitStart(value) {
    const m = String(value || '').match(/^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)(Z|[+-]\d{2}:\d{2})$/);
    return m ? {local:m[1].replace(/(T\d{2}:\d{2}):00$/,'$1'),offset:m[2] === 'Z' ? '+00:00' : m[2]} : {local:'',offset:''};
  }
  function setDraft(r) {
    const c = r.view.cooldown, parts = splitStart(c.started_at);
    r.draft = {checks:Object.fromEntries(r.view.checks.map(x=>[x.id,{confirmed:x.confirmed,evidence:x.evidence || ''}])),
      hours:c.hours == null ? '' : String(c.hours),local:parts.local,offset:parts.offset,confirmed:c.confirmed_actual_start === true,reason:''};
    r.base = copy(r.draft); r.baseRevision = r.view.revision;
  }
  const dirty = r => !!r.draft && JSON.stringify(r.draft) !== JSON.stringify(r.base);
  function requestId() { return window.crypto && window.crypto.randomUUID ? window.crypto.randomUUID() : 'setup-' + Date.now().toString(36) + '-' + (++sequence) + '-' + Math.random().toString(36).slice(2); }
  async function request(body, id) {
    let response, value;
    try { response = await fetch(API + (body ? '' : '?profile_id=' + encodeURIComponent(id)), {method:body ? 'POST' : 'GET',credentials:'same-origin',cache:'no-store',...(body ? {headers:{'Content-Type':'application/json'},body:JSON.stringify(body)} : {})}); }
    catch (_) { const e = new Error('Connection interrupted. The change may have been saved.'); e.ambiguous=!!body; throw e; }
    try { value = await response.json(); }
    catch (_) { const e = new Error('The server returned an unreadable response.'); e.ambiguous=!!body && (response.ok || response.status >= 500); throw e; }
    if (!response.ok || !value || value.ok !== true) {
      const e = new Error(value && (value.error || value.message) || 'Request failed (HTTP ' + response.status + ').');
      e.ambiguous = !!body && (response.status >= 500 || response.status === 408 || (response.ok && !(value && value.error))); throw e;
    }
    if (!validView(value, id)) { const e = new Error('The server did not confirm a complete checklist for this account.'); e.ambiguous=!!body; throw e; }
    return value;
  }
  function applyView(r,v) { r.view=v; r.receivedAt=clock(); }
  function paintActive(id) { if (active && active.id===id && current(active)) paint(active); }
  function statusHTML(r) { return '<p data-fa-status role="status" aria-live="polite" class="' + (r.error ? 'hf-rf-err' : 'hf-note') + '">' + esc(r.busy ? 'Saving…' : r.error || r.notice) + '</p>'; }
  function countdown(s) {
    if (!current(s)) return;
    const r=record(s.id), c=r.view && r.view.cooldown, node=s.box.querySelector('[data-fa-countdown]');
    if (!c || !node) return;
    if (!c.started_at || !c.confirmed_actual_start) { node.textContent='Cooldown has not been started and confirmed.'; return; }
    if (typeof c.elapsed_hours !== 'number' || typeof c.remaining_hours !== 'number') { node.textContent='Cooldown timing is unavailable. Refresh the saved checklist.'; return; }
    const delta=Math.max(0,clock()-r.receivedAt)/3600000, elapsed=Math.max(0,c.elapsed_hours+delta), remaining=Math.max(0,c.remaining_hours-delta);
    const duration=h=>Math.floor(h)+'h '+Math.floor((h%1)*60)+'m';
    node.textContent='Actual elapsed: '+duration(elapsed)+' of '+c.hours+'h. '+(remaining>0?'Remaining: '+duration(remaining)+'.':'Cooldown elapsed. Refresh to verify current readiness.');
  }
  function paint(s) {
    if (!current(s)) return;
    const r=record(s.id), v=r.view, blocked=r.busy || !!r.retry;
    const identity='<p class="hf-note">'+esc(s.label)+' · Account ID: '+esc(s.id)+'</p>';
    if (!v) { s.box.innerHTML='<h3>Fresh account checklist</h3>'+identity+(r.error?statusHTML(r)+'<button type="button" class="btn small ghost" data-fa-action="reload">Try again</button>':'<p class="hf-note" role="status">Loading checklist…</p>'); bind(s); return; }
    if (!r.draft) setDraft(r);
    const d=r.draft, disabled=blocked?' disabled':'', history=Array.isArray(v.history)?v.history:[];
    const reason='<label>Reason for this update<input name="reason" type="text" maxlength="500" value="'+esc(d.reason)+'" placeholder="Explain what you checked or corrected"'+disabled+'></label>';
    let content='';
    if (!v.enrolled) {
      content='<p class="hf-note"><b>Not enrolled in a Fresh checklist.</b> Existing accounts are not enrolled automatically, and their qualification status is unchanged.</p>'+
        (v.can_enroll?reason+'<button type="button" class="btn small" data-fa-action="enroll"'+disabled+'>Start Fresh checklist</button>':'<p class="hf-note">'+esc(v.enrollment_block_reason || v.enrollment_reason || v.reason || 'Fresh enrollment is not available for this account.')+'</p>');
    } else {
      const group=(key,title)=>{const items=v.checks.filter(c=>c.group===key);return '<fieldset><legend>'+title+' <small>'+items.filter(c=>d.checks[c.id].confirmed).length+'/'+items.length+' confirmed</small></legend>'+items.map(c=>{
        const x=d.checks[c.id];return '<div class="hf-tp-box"><label class="hf-check" style="flex-direction:row;align-items:center"><input type="checkbox" data-fa-check="'+esc(c.id)+'"'+(x.confirmed?' checked':'')+disabled+'><span>'+esc(c.label || c.id)+'</span></label>'+(c.detail?'<p class="hf-note">'+esc(c.detail)+'</p>':'')+'<label>Evidence or note<input type="text" data-fa-evidence="'+esc(c.id)+'" maxlength="2000" value="'+esc(x.evidence)+'" placeholder="What you verified and where; no secrets"'+disabled+'></label></div>';
      }).join('')+'</fieldset>';};
      const readiness='<div class="hf-tp-box"><h3>'+esc(v.status.qualification_ready?'Ready for qualification':'Qualification launch is not ready')+'</h3><p>Account setup: '+(v.status.account_ready?'ready':'incomplete')+'. This checklist does not mark the account QUALIFIED or pass a Test.</p>'+((v.status.missing||[]).length?'<p>Still needed: '+(v.status.missing||[]).map(esc).join('; ')+'</p>':'')+'</div>';
      content=readiness+'<form data-fa-form>'+group('account','Account setup')+
        '<fieldset><legend>Cooldown · choose 24–48 hours</legend><p class="hf-note">Enter when the cooldown actually started and the UTC offset at that time. Do not use account creation time unless that was the real start.</p><div class="hf-rf-grid">'+
        '<label>Duration (hours)<input type="number" name="hours" min="24" max="48" step="1" value="'+esc(d.hours)+'"'+disabled+'></label>'+
        '<label>Actual start date and time<input type="datetime-local" name="local" step="any" value="'+esc(d.local)+'"'+disabled+'></label>'+
        '<label>UTC offset at that start<input type="text" name="offset" maxlength="6" placeholder="+07:00 or -04:00" value="'+esc(d.offset)+'"'+disabled+'><small>Use the offset that applied then, including daylight saving if applicable.</small></label></div>'+
        '<label class="hf-check" style="flex-direction:row;align-items:center"><input type="checkbox" name="confirmed"'+(d.confirmed?' checked':'')+disabled+'><span>I confirm this is the actual cooldown start time and its UTC offset.</span></label>'+
        '<p class="hf-note" data-fa-countdown></p>'+(v.cooldown.ready_at?'<p class="hf-note">Saved cooldown ends at '+esc(v.cooldown.ready_at)+' (UTC).</p>':'')+'</fieldset>'+
        group('qualification','Qualification launch prerequisites')+'<p class="hf-note">Use the approved Position, Brand Core, references and Reel Intelligence. Keep the owner’s current qualification design (Settings → Test design; now 3 ECs × 2 RVs = 6 Normal Reels). Checks record confirmation; they do not change study design, schedule posts, verify platform settings or start publication read clocks.</p>'+reason+
        '<button class="btn small" type="submit"'+disabled+'>Save confirmations</button></form>';
    }
    s.box.innerHTML='<h3>Fresh account checklist</h3>'+identity+'<p class="hf-note">Confirm work you have actually checked. Never enter passwords, recovery codes, authenticator secrets, cookies or tokens.</p>'+content+statusHTML(r)+
      (r.retry?'<p class="hf-note">The previous result is uncertain. Retry the same change before editing again.</p><button class="btn small" type="button" data-fa-action="retry"'+disabled+'>Retry previous change</button>':'')+
      '<button class="btn small ghost" type="button" data-fa-action="reload"'+disabled+'>Reload saved checklist</button>'+
      (history.length?'<details><summary>Change history ('+history.length+')</summary><ul>'+history.slice().reverse().map(h=>'<li>'+esc(h.at || h.timestamp || '')+' · '+esc(h.action || 'update')+(h.reason?' — '+esc(h.reason):'')+'</li>').join('')+'</ul></details>':'');
    // Retry itself must remain enabled once an uncertain request is no longer in flight.
    const retry=s.box.querySelector('[data-fa-action="retry"]'); if (retry) retry.disabled=r.busy;
    bind(s); countdown(s);
  }
  function readNode(s,node) {
    const r=record(s.id), d=r.draft; if (!d || r.busy || r.retry) return;
    if (node.dataset.faCheck && d.checks[node.dataset.faCheck]) d.checks[node.dataset.faCheck].confirmed=node.checked;
    else if (node.dataset.faEvidence && d.checks[node.dataset.faEvidence]) d.checks[node.dataset.faEvidence].evidence=node.value;
    else if (node.name==='confirmed') d.confirmed=node.checked;
    else if (['hours','local','offset','reason'].includes(node.name)) {
      if (node.name!=='reason' && d[node.name]!==node.value) {
        d.confirmed=false; const confirm=s.box.querySelector('[name="confirmed"]'); if(confirm)confirm.checked=false;
      }
      d[node.name]=node.value;
    }
  }
  function bind(s) {
    s.box.oninput=s.box.onchange=event=>{if(current(s))readNode(s,event.target);};
    const form=s.box.querySelector('[data-fa-form]');
    if(form)form.onsubmit=event=>{event.preventDefault();if(current(s))save(s);};
    s.box.onclick=event=>{
      if(!current(s))return;const button=event.target.closest('[data-fa-action]');
      if(!button || !s.box.contains(button) || button.disabled)return;
      const r=record(s.id), action=button.dataset.faAction;if(r.busy)return;
      if(action==='retry' && r.retry)mutate(s,r.retry);
      else if(action==='enroll' && !r.retry)enroll(s);
      else if(action==='reload' && !r.retry){if(dirty(r) && !window.confirm('Discard unsaved checklist changes and reload the saved values?'))return;r.draft=null;r.base=null;r.error='';r.notice='';load(s);}
    };
  }
  async function load(s) {
    const r=record(s.id), read=++r.readSequence;
    try { const v=await request(null,s.id);if(!current(s) || read!==r.readSequence || r.busy)return;const edited=dirty(r);applyView(r,v);if(!r.draft || !edited)setDraft(r);if(!r.retry)r.error=''; }
    catch(e){if(current(s) && read===r.readSequence)r.error=e.message;}
    if(current(s))paint(s);
  }
  function localISO(d) {
    const m=d.local.match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2})(\.\d{1,3})?)?$/), o=d.offset.match(/^([+-])(\d{2}):(\d{2})$/);
    if(!m || !o)throw new Error('Enter the actual start date/time and an explicit UTC offset such as +07:00.');
    const y=+m[1], month=+m[2], day=+m[3], days=[31,y%4===0&&(y%100!==0||y%400===0)?29:28,31,30,31,30,31,31,30,31,30,31];
    if(y<1||month<1||month>12||day<1||day>days[month-1]||+m[4]>23||+m[5]>59||+(m[6]||0)>59||+o[2]>14||+o[3]>59||(+o[2]===14&&+o[3]!==0))throw new Error('Enter a valid actual start date/time and UTC offset.');
    return d.local+(m[6]===undefined?':00':'')+d.offset;
  }
  function reason(r) { const value=r.draft.reason.trim();if(!value || value.length>500)throw new Error('Enter a reason between 1 and 500 characters.');return value; }
  function body(r,action,patch,why) { return {profile_id:r.id,action,patch,expected_revision:r.baseRevision,request_id:requestId(),reason:why}; }
  function capture(s) { s.box.querySelectorAll('input').forEach(node=>{if(!node.disabled)readNode(s,node);}); }
  function save(s) {
    const r=record(s.id);if(!current(s)||r.busy||r.retry||!r.view||!r.view.enrolled)return;
    capture(s);
    try {
      const patch={},checks={};
      for(const c of r.view.checks){const next=r.draft.checks[c.id],before=r.base.checks[c.id];if(JSON.stringify(next)!==JSON.stringify(before)){if(next.evidence.trim().length>2000)throw new Error('Evidence notes must be 2000 characters or fewer.');if(next.confirmed&&!next.evidence.trim())throw new Error('Add evidence or a note for '+(c.label||c.id)+'.');checks[c.id]={confirmed:next.confirmed,evidence:next.evidence.trim()};}}
      if(Object.keys(checks).length)patch.checks=checks;
      if(['hours','local','offset','confirmed'].some(key=>r.draft[key]!==r.base[key])) {
        const hours=Number(r.draft.hours);
        if(!/^\d+$/.test(r.draft.hours)||!Number.isInteger(hours)||hours<24||hours>48)throw new Error('Choose a cooldown duration between 24 and 48 whole hours.');
        if(!r.draft.confirmed)throw new Error('Confirm the actual cooldown start time and UTC offset.');
        patch.cooldown={hours,started_at:localISO(r.draft),confirmed_actual_start:true};
      }
      if(!Object.keys(patch).length){r.error='';r.notice='No checklist confirmations changed.';paint(s);return;}
      const why=reason(r);mutate(s,body(r,'update',patch,why));
    }catch(e){r.error=e.message;paint(s);}
  }
  function enroll(s) {
    const r=record(s.id);if(!current(s)||r.busy||r.retry||!r.view||r.view.enrolled||!r.view.can_enroll)return;capture(s);
    try {const why=reason(r);if(!window.confirm('Start a Fresh checklist for '+s.label+' (Account ID: '+s.id+')?\n\nExisting evidence and qualification status stay intact. This does not confirm any checks or start the cooldown.'))return;if(current(s))mutate(s,body(r,'enroll',{},why));}
    catch(e){r.error=e.message;paint(s);}
  }
  async function mutate(s,payload) {
    const r=record(s.id);if(!current(s)||r.busy)return;r.busy=true;++r.readSequence;r.error='';r.notice='';paint(s);
    let saved=false;
    try {const v=await request(payload,r.id);applyView(r,v);setDraft(r);r.retry=null;r.notice=payload.action==='enroll'?'Fresh checklist started. Confirm each item after checking it.':'Checklist confirmations saved.';saved=true;}
    catch(e){r.error=e.message;r.retry=e.ambiguous?payload:null;}
    finally{r.busy=false;paintActive(r.id);}
    // Do not make a late callback redraw an account the user has already left.
    if(saved&&current(s)&&typeof s.onChanged==='function'){try{await s.onChanged(r.id);}catch(_){r.error='The checklist was saved, but the account view could not refresh. Reload the page to see it.';paintActive(r.id);}}
  }
  function unmount() {if(active){record(active.id).readSequence++;clearInterval(active.timer);active.box.remove();active=null;}}
  function mount(profile,host,options={}) {
    const id=String(profile&&(profile.id||profile.profile_id)||'');if(!id||!host)return;unmount();
    const box=document.createElement('div');box.className='hf-card hf-rf';box.dataset.accountSetup=id;host.appendChild(box);
    const label=profile.ig_handle?'@'+String(profile.ig_handle).replace(/^@/,''):profile.label||profile.handle||id;
    const s={id,label,box,onChanged:options.onChanged,timer:null};active=s;paint(s);load(s);s.timer=setInterval(()=>countdown(s),30000);
  }
  window.hfAccountSetup={mount,unmount};
})();
