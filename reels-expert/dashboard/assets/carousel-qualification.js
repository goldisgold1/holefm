/* First-post Carousel Qualification uses its own evidence and outcomes. */
let CQ_DATA={posts:[],comparisons:[],accounts:[],clusters:[],workflow:[]},CQ_EDIT=null,CQ_READ=null,CQ_REQUEST=0;
const cqPost=id=>(CQ_DATA.posts||[]).find(p=>p.id===id);
const cqButton=(text,id,call,cls='')=>`<button class="btn small ${cls}" data-id="${wsAttr(id)}" onclick="${call}(this.dataset.id)">${text}</button>`;
const cqTime=value=>value?new Date(value).toISOString().slice(0,16):'';
const cqPct=value=>value==null?'UNSCORED':`${Number(value).toFixed(2)}%`;
const cqLabel=value=>String(value||'').replaceAll('_',' ');
async function cqOpenAccount(id){tab('campaigns');await loadCampaigns();$('#cqFilterAccount').value=id;await cqLoad();$('#carouselQualificationLane').scrollIntoView({behavior:'smooth'});}
async function cqLoad(){
  const request=++CQ_REQUEST,chosen=$('#cqFilterAccount')?.value||'';
  const data=await api('/api/carousel-qualification'+(chosen?'?profile_id='+encodeURIComponent(chosen):''));
  if(request!==CQ_REQUEST)return;
  if(data.error){$('#cqPosts').textContent=data.error;return;}
  CQ_DATA=data;
  $('#cqFilterAccount').innerHTML='<option value="">All accounts</option>'+data.accounts.map(a=>`<option value="${wsAttr(a.id)}"${a.id===chosen?' selected':''}>${esc(a.label)}</option>`).join('');
  cqRender();
}
function cqRender(){
  const show=$('#cqFilterArchive').value;
  const posts=CQ_DATA.posts.filter(p=>show==='all'||!!p.archived===(show==='archived'));
  $('#cqPosts').innerHTML=posts.map(p=>{
    const s=p.signal,r=p.latest_read,m=r?.measurement||{},a=CQ_DATA.accounts.find(x=>x.id===p.profile_id),review=p.latest_review;
    return `<div class="ws-slot"><div class="accounts-head"><b>${esc(a?.label||p.profile_id)} · Qualification · ${esc(p.cluster.label)}</b><span class="stagechip">${esc(cqLabel(s.outcome))}</span></div>
      <p class="muted">${esc(p.id)} · Shared thesis ${esc(p.package.id)} / V${p.package.version}</p><p>${esc(p.thesis_snapshot.thesis)}</p>
      <p class="muted">Source: <a href="${wsAttr(p.source_carousel)}" target="_blank" rel="noopener">source carousel</a> · ${p.post_url?`<a href="${wsAttr(p.post_url)}" target="_blank" rel="noopener">published post</a> · ${esc(p.posted_at)}`:'Publication pending'}</p>
      <div class="attnresults"><div class="attnresult">Evidence<b>${esc(s.gate_status)}</b></div><div class="attnresult">Post US reached audience<b>${cqPct(s.usr)}</b></div><div class="attnresult">Reach at read<b>${m.accounts_reached==null?'—':fmt(m.accounts_reached)}</b></div><div class="attnresult">Read age<b>${r?Number(r.age_hours).toFixed(2)+'h':'—'}</b></div></div>
      <p>${esc(s.next_action)}</p>${s.missing.length?`<p class="muted">Missing / invalid: ${esc(s.missing.join('; '))}</p>`:''}
      ${review?`<p><b>${esc(cqLabel(review.outcome))}</b> · ${esc(review.next_action)} ${esc(review.note)}</p>`:''}
      ${p.profile_coherence?`<p class="muted">Profile coherence: ${esc(p.profile_coherence)}</p>`:''}
      <details><summary>Frozen recipe and read/review history (${p.reads.length} reads)</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(usrJson({variables:p.variables,changed_variables:p.changed_variables,source_carousel:p.source_carousel,profile_coherence:p.profile_coherence,note:p.note,reads:p.reads,reviews:p.reviews}))}</pre></details>
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">${!p.posted_at&&!p.archived?cqButton('Edit / record publication',p.id,'cqEdit'):''}${p.posted_at&&!p.archived?cqButton('Add post read',p.id,'cqRead','green'):''}${!p.archived?cqButton('Review next action',p.id,'cqReview'):''}${cqButton(p.archived?'Restore':'Archive',p.id,'cqArchive')}</div></div>`;
  }).join('')||'<p class="muted">No carousel Qualification posts in this view. Track the first post and its shared USR thesis before the formal pilot.</p>';
  $('#cqComparisons').innerHTML=CQ_DATA.comparisons.length?`<details open><summary>Account / cluster / thesis comparisons</summary><p class="muted">Weighted within one account, Carousel Cluster and exact thesis version. Different read ages or missing evidence stay unscored. Reel results are shown separately and cannot be pooled or prove cause.</p><div class="attnscroll"><table class="attntable"><thead><tr><th>Account / Carousel Cluster</th><th>USR thesis</th><th>Carousel evidence</th><th>Carousel USR</th><th>Reel reads under same thesis</th></tr></thead><tbody>${CQ_DATA.comparisons.map(c=>`<tr><td>${esc(CQ_DATA.accounts.find(a=>a.id===c.profile_id)?.label||c.profile_id)}<br>${esc(c.cluster.label)}</td><td>${esc(c.package.id)} / V${c.package.version}<br>${esc(c.thesis)}</td><td>${c.scored_posts}/${c.posts} scored · ${esc(cqLabel(c.status))}<br>${c.read_age_hours==null?'Read ages not comparable':Number(c.read_age_hours).toFixed(2)+'h'}${c.reach==null?'':' · reach '+fmt(c.reach)}</td><td>${cqPct(c.usr)}</td><td>${c.reel_results.map(r=>`${esc(r.test_id)}: ${cqPct(r.usr)} (${r.read_posts} reads)`).join('<br>')||'No linked Reel reads'}</td></tr>`).join('')}</tbody></table></div></details>`:'';
  $('#cqWorkflow').innerHTML=`<div class="attnscroll"><table class="attntable"><thead><tr><th>Stage</th><th>Outcome label</th><th>Action</th></tr></thead><tbody>${CQ_DATA.workflow.map(w=>`<tr><td>${esc(w.stage)}</td><td>${esc(w.outcome)}</td><td>${esc(w.action)}</td></tr>`).join('')}</tbody></table></div><button class="btn small" onclick="openCarouselQuickTest($('#cqFilterAccount').value)">Open separate formal pilot / test</button>`;
}
async function cqEdit(id=null){
  if(!await usrLoadLibrary())return;
  const old=id?cqPost(id):null;CQ_EDIT=old;
  if(old?.posted_at)return toast('Published recipe is frozen; track a new post/version','err');
  const packages=USR_LIBRARY.packages||[],data=CQ_DATA;
  if(!data.accounts.length||!data.clusters.length||!packages.length){
    $('#modalroot').innerHTML=`<div class="modal"><div class="modalbox" style="padding:20px;display:block"><h2>Prepare Carousel Qualification</h2><p>Create an account in Accounts, name a Carousel Cluster in Market, and save a Shared USR package in Tests. Select the same exact package version as the Reel thesis for comparison.</p><p class="muted">Carousel Clusters remain a separate taxonomy; create an equivalent explicitly when needed.</p><button class="btn small" onclick="closeModal()">Close</button>${!packages.length?'<button class="btn small green" onclick="usrEditPackage()">Draft shared USR thesis</button>':''}</div></div>`;return;
  }
  const variables=old?.variables||{},field=(key,label)=>`<div class="field"><label>${label}</label><input id="cqp_${key}" value="${wsAttr(variables[key]||'')}" placeholder="Version / exact choice, or verified none"></div>`;
  const selected=old?.profile_id||$('#cqFilterAccount').value;
  $('#modalroot').innerHTML=`<div class="modal"><div class="modalbox" style="padding:20px;max-width:900px;width:100%;display:block;overflow:auto"><h2>${old?'Edit draft / record publication':'Track Carousel Qualification'}</h2><p class="muted">Qualification from the first post: coherent profile + measured US distribution. This record creates no posting, generation or PASS.</p><div class="formgrid">
    <div class="field"><label>Account</label><select id="cqp_account">${data.accounts.map(a=>`<option value="${wsAttr(a.id)}"${a.id===selected?' selected':''}>${esc(a.label)}</option>`).join('')}</select></div>
    <div class="field"><label>Carousel Cluster</label><select id="cqp_cluster">${data.clusters.map(c=>`<option value="${wsAttr(c.id)}"${c.id===old?.cluster.id?' selected':''}>${esc(c.label)}</option>`).join('')}</select></div>
    <div class="field" style="grid-column:1/-1"><label>Shared USR thesis / exact version</label><select id="cqp_package">${packages.map(p=>`<option value="${wsAttr(usrKey(p))}"${p.id===old?.package.id&&p.version===old?.package.version?' selected':''}>${esc(p.spec.thesis)} — ${esc(p.id)} / V${p.version}</option>`).join('')}</select></div>
    <div class="field" style="grid-column:1/-1"><label>Source carousel URL</label><input id="cqp_source" type="url" value="${wsAttr(old?.source_carousel||'')}"></div>
    ${field('outfit','Outfit / styling')}${field('background','Background')}${field('language_caption','Language / caption')}${field('music','Music, where used')}
    <div class="field" style="grid-column:1/-1"><label>All changed variables (JSON object: old, new, reason; {} for first control)</label><textarea id="cqp_changes" class="vnotes" rows="4">${esc(usrJson(old?.changed_variables||{}))}</textarea></div>
    <div class="field" style="grid-column:1/-1"><label>Profile coherence / fit for Reel visitors</label><textarea id="cqp_coherence" class="vnotes">${esc(old?.profile_coherence||'')}</textarea></div>
    <div class="field"><label>Actual post URL (blank during preparation)</label><input id="cqp_url" type="url" value="${wsAttr(old?.post_url||'')}"></div><div class="field"><label>Actual posting time (UTC)</label><input id="cqp_posted" type="datetime-local" value="${cqTime(old?.posted_at)}"></div>
    <div class="field" style="grid-column:1/-1"><label>Notes / declared controls</label><textarea id="cqp_note" class="vnotes">${esc(old?.note||'')}</textarea></div>
    </div><p class="muted">Actual publication freezes this recipe and thesis version. Keep drafts editable; new changes use a new post and the appropriate thesis version.</p><button class="btn small" onclick="closeModal()">Cancel</button> <button class="btn small green" id="cqp_save" onclick="cqSave()">Save record</button></div></div>`;
}
async function cqSave(){
  try{
    const value=k=>$('#cqp_'+k).value.trim(),changes=JSON.parse(value('changes')||'{}');
    if(!changes||typeof changes!=='object'||Array.isArray(changes))throw new Error('Changed variables must be a JSON object');
    const cluster=CQ_DATA.clusters.find(c=>c.id===value('cluster'));
    const post={profile_id:value('account'),cluster,package:JSON.parse(value('package')),source_carousel:value('source'),variables:Object.fromEntries(['outfit','background','language_caption','music'].map(k=>[k,value(k)])),changed_variables:changes,profile_coherence:value('coherence'),post_url:value('url'),posted_at:value('posted')?value('posted')+':00Z':null,note:value('note')};
    $('#cqp_save').disabled=true;
    const r=await api('/api/carousel-qualification',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'save',post,id:CQ_EDIT?.id,expected_revision:CQ_EDIT?.revision})});
    $('#cqp_save').disabled=false;if(r.error)return toast(r.error+'; draft stays open','err');
    closeModal();toast('Carousel Qualification saved');await cqLoad();await usrLoadLibrary();
  }catch(error){toast(error.message,'err');}
}
function cqRead(id){
  const p=cqPost(id);CQ_READ=p;if(!p)return;
  $('#modalroot').innerHTML=`<div class="modal"><div class="modalbox" style="padding:20px;max-width:800px;width:100%;display:block;overflow:auto"><h2>Add carousel post read</h2><p>${esc(p.post_url)} · ${esc(p.profile_id)}</p><p class="muted">Reach and US % must come from the same timestamped post-level reached-audience read. No minimum sample or video attention gate applies.</p><div class="formgrid">
    <div class="field"><label>Read time (UTC)</label><input id="cqr_at" type="datetime-local" value="${cqTime(new Date().toISOString())}" oninput="cqReadAge()"></div><div class="field"><label>Read age</label><p id="cqr_age"></p></div>
    <div class="field"><label>Accounts reached at this read</label><input id="cqr_reach" type="number" min="0"></div><div class="field"><label>US reached-audience % at same read</label><input id="cqr_pct" type="number" min="0" max="100" step="0.01"></div>
    <div class="field"><label>Geography scope</label><select id="cqr_scope"><option value="missing">Missing / unavailable</option><option value="post">This post</option><option value="followers">Followers (unscored)</option></select></div><div class="field"><label>Geography audience basis</label><select id="cqr_basis"><option value="unknown">Unknown</option><option value="accounts_reached">Accounts reached</option><option value="followers">Followers (unscored)</option></select></div>
    <div class="field"><label>Confirmed unboosted organic read?</label><select id="cqr_organic">${triOpts(null)}</select></div><div class="field"><label>Tracking valid?</label><select id="cqr_valid">${triOpts(null)}</select></div>
    <div class="field" style="grid-column:1/-1"><label>Same-read evidence reference / screenshot ID</label><input id="cqr_evidence" placeholder="Reference proving this post, read time, reach and geography"></div></div>
    <p class="muted">Missing geography can be saved honestly as UNSCORED. New reads append to history and never overwrite an earlier snapshot.</p><button class="btn small" onclick="closeModal()">Cancel</button> <button class="btn small green" id="cqr_save" onclick="cqSaveRead()">Save read</button></div></div>`;
  cqReadAge();
}
function cqReadAge(){const at=$('#cqr_at').value;const age=(Date.parse(at+'Z')-Date.parse(CQ_READ.posted_at))/3600000;$('#cqr_age').textContent=Number.isFinite(age)?age.toFixed(2)+' hours':'Unknown';}
async function cqSaveRead(){
  const p=CQ_READ,v=id=>$('#cqr_'+id).value,measurement={profile_id:p.profile_id,post_url:p.post_url,captured_at:v('at')+':00Z',accounts_reached:nval('cqr_reach'),us_pct:nval('cqr_pct'),geography_scope:v('scope'),audience_basis:v('basis'),organic:bval('cqr_organic'),tracking_valid:bval('cqr_valid'),evidence_ref:v('evidence').trim()};
  $('#cqr_save').disabled=true;const r=await api('/api/carousel-qualification',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'read',id:p.id,expected_revision:p.revision,measurement})});
  $('#cqr_save').disabled=false;if(r.error)return toast(r.error+'; read stays open','err');closeModal();toast('Read saved');await cqLoad();
}
function cqReview(id){const p=cqPost(id);CQ_READ=p;$('#modalroot').innerHTML=`<div class="modal"><div class="modalbox" style="padding:20px;display:block"><h2>Review Qualification next action</h2><p>${esc(cqLabel(p.signal.outcome))} · ${cqPct(p.signal.usr)}</p><div class="field"><label>Operator next action</label><select id="cqr_action"><option value="continue">Continue Qualification / profile building</option><option value="iterate">Declare a USR variable iteration</option><option value="pilot_review">Review readiness for separate formal pilot</option><option value="retire">Retire this direction</option></select></div><div class="field"><label>Review rationale</label><textarea id="cqr_note" class="vnotes"></textarea></div><p class="muted">This records a decision and preserves evidence. It never awards account qualification, Reel PASS or carousel Production PASS.</p><button class="btn small" onclick="closeModal()">Cancel</button> <button class="btn small green" onclick="cqSaveReview()">Save next action</button></div></div>`;}
async function cqSaveReview(){const p=CQ_READ,r=await api('/api/carousel-qualification',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'review',id:p.id,expected_revision:p.revision,next_action:$('#cqr_action').value,note:$('#cqr_note').value})});if(r.error)return toast(r.error,'err');closeModal();toast('Next action saved');await cqLoad();}
async function cqArchive(id){const p=cqPost(id),r=await api('/api/carousel-qualification',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'archive',id,expected_revision:p.revision,archived:!p.archived})});if(r.error)return toast(r.error,'err');await cqLoad();}
