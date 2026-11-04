'use strict';
// Deterministic browser-interaction regressions. Only the public UI API is used;
// all fetches, prompts and DOM events run in an isolated VM, with no real HTTP.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const sourcePath = process.argv[2] || path.resolve(__dirname, '../dashboard/assets/hole/hf-test-management.js');
const source = fs.readFileSync(sourcePath, 'utf8');
const clone = value => JSON.parse(JSON.stringify(value));
const decode = text => text.replace(/&quot;/g,'"').replace(/&#39;/g,"'").replace(/&lt;/g,'<').replace(/&gt;/g,'>').replace(/&amp;/g,'&');
class Element {
  constructor(tag='div', attrs={}) { this.tagName=tag; this.attrs=attrs; this.children=[]; this.parentNode=null; this.dataset={}; this.name=attrs.name; this.disabled='disabled' in attrs; this._value=attrs.value || ''; this.className=attrs.class || ''; for (const [k,v] of Object.entries(attrs)) if (k.startsWith('data-')) this.dataset[k.slice(5).replace(/-([a-z])/g,(_,x)=>x.toUpperCase())]=v; }
  get isConnected() { return !!this._root || !!(this.parentNode && this.parentNode.isConnected); }
  get value() { if (this.tagName==='select' && !this._selected) return (this.children.find(e=>'selected' in e.attrs)||this.children[0]||{}).value || ''; return this._value; }
  set value(value) { this._value=value; this._selected=true; }
  appendChild(child) { child.parentNode=this; this.children.push(child); return child; }
  remove() { if(this.parentNode) this.parentNode.children=this.parentNode.children.filter(x=>x!==this); this.parentNode=null; }
  insertAdjacentElement(where,node) { assert.equal(where,'afterend'); node.parentNode=this.parentNode; this.parentNode.children.splice(this.parentNode.children.indexOf(this)+1,0,node); }
  contains(node) { return node===this || this.children.some(x=>x.contains(node)); }
  matches(selector) {
    if (selector.startsWith('.')) return this.className.split(/\s+/).includes(selector.slice(1));
    const m=selector.match(/^\[([^=\]]+)(?:="([^"]*)")?\]$/);
    if(m) return m[1] in this.attrs && (m[2]===undefined || this.attrs[m[1]]===m[2]);
    return this.tagName===selector;
  }
  closest(selector) { return this.matches(selector) ? this : this.parentNode && this.parentNode.closest(selector); }
  querySelectorAll(selector) { return this.children.flatMap(c=>[...(c.matches(selector)?[c]:[]),...c.querySelectorAll(selector)]); }
  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
  set innerHTML(html) {
    for(const child of this.children) child.parentNode=null;
    this.children=[]; this._html=html; const stack=[this];
    for(const token of html.match(/<[^>]*>/g)||[]) {
      if(token.startsWith('</')) { if(stack.length>1) stack.pop(); continue; }
      const tag=token.match(/^<([\w-]+)/); if(!tag)continue;
      const attrs={}; const attributeText=token.slice(tag[0].length,-1);
      for(const m of attributeText.matchAll(/([\w-]+)(?:="([^"]*)")?/g)) attrs[m[1]]=decode(m[2]||'');
      const node=new Element(tag[1],attrs); stack[stack.length-1].appendChild(node);
      if(!['input','br','hr'].includes(tag[1]))stack.push(node);
    }
  }
  get innerHTML() { return this._html || ''; }
}
const response=(body,status=200)=>({ok:status>=200&&status<300,status,json:async()=>clone(body)});
const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return{promise,resolve,reject};};
const settle=()=>new Promise(resolve=>setImmediate(resolve));
function view(id='camp_A', extra={}) { return {ok:true,test_id:id,revision:'rev1',profile_id:'p1',planned_start:'2026-10-14',archived:false,can_reassign:true,lock_reasons:[],accounts:[{id:'p1',label:'@one',eligible:true},{id:'p2',label:'@two',eligible:true},{id:'p3',label:'@locked',eligible:false,reason:'Baseline'}],history:[],...extra}; }
function harness() {
  const hosts=[],calls=[],alerts=[],prompts=[]; let fetcher=()=>response(view()), promptResult='Correction', confirmResult=true;
  const window={confirm:()=>confirmResult,prompt:text=>{prompts.push(text);return promptResult;},alert:text=>alerts.push(text)};
  const context={window,document:{createElement:tag=>new Element(tag)},fetch:(url,options)=>{calls.push({url,options,body:options.body?JSON.parse(options.body):null});return Promise.resolve().then(()=>fetcher(url,options));},console};
  vm.createContext(context);vm.runInContext(source,context,{filename:sourcePath});
  function host(){const h=new Element();h._root=true;h.innerHTML='<div class="hf-tp-head"></div>';hosts.push(h);return h;}
  function panel(h){return h.children.find(e=>e.dataset.testManagement);}
  function input(h,name,value){const p=panel(h),node=p.querySelector('[name="'+name+'"]');assert.ok(node,name);node.value=value;p.oninput({target:node});}
  function submit(h){const p=panel(h);p.querySelector('[data-tm-form]').onsubmit({preventDefault(){}});}
  function click(h,action){const p=panel(h),b=p.querySelector('[data-tm-action="'+action+'"]');assert.ok(b,action);p.onclick({target:b});}
  return {api:window.hfTestManagement,host,panel,input,submit,click,calls,alerts,prompts,setFetch:f=>fetcher=f,setPrompt:x=>promptResult=x,setConfirm:x=>confirmResult=x,posts:()=>calls.filter(x=>x.body)};
}
const tests=[];const test=(name,fn)=>tests.push({name,fn});
test('successful details save sends only metadata and explicit revision; ineligible account stays absent',async()=>{
  const h=harness(),host=h.host(),changed=[];h.api.mount({id:'camp_A'},host,{onChanged:id=>changed.push(id)});await settle();
  assert.doesNotMatch(h.panel(host).innerHTML,/@locked/);assert.match(h.panel(host).innerHTML,/does not reschedule posts/);
  h.input(host,'profile_id','p2');h.input(host,'planned_start','2026-10-20');h.input(host,'reason','Correct planning');
  h.setFetch((url,opt)=>opt.method==='POST'?response(view('camp_A',{profile_id:'p2',planned_start:'2026-10-20',revision:'rev2'})):response(view()));
  h.submit(host);h.submit(host);await settle();
  assert.equal(h.posts().length,1);assert.deepEqual(h.posts()[0].body.patch,{profile_id:'p2',planned_start:'2026-10-20'});assert.equal(h.posts()[0].body.expected_revision,'rev1');assert.deepEqual(changed,['camp_A']);assert.match(h.panel(host).innerHTML,/Test details saved/);
});
test('re-render and asynchronous refresh preserve edited values and their original revision',async()=>{
  const h=harness(),host=h.host();h.api.mount({id:'camp_A'},host);await settle();h.input(host,'planned_start','2026-10-21');h.input(host,'reason','Keep my draft');
  const delay=deferred();h.setFetch(()=>delay.promise);h.api.mount({id:'camp_A'},host);await settle();delay.resolve(response(view('camp_A',{revision:'rev2',planned_start:'2026-10-18'})));await settle();
  assert.equal(h.panel(host).querySelector('[name="planned_start"]').value,'2026-10-21');
  h.setFetch(()=>response({error:'Conflict',code:'revision_conflict'},409));h.submit(host);await settle();assert.equal(h.posts()[0].body.expected_revision,'rev1');assert.match(h.panel(host).innerHTML,/Conflict/);assert.equal(h.panel(host).querySelector('[name="planned_start"]').value,'2026-10-21');
});
test('failed HTTP response cannot claim success or lose the draft',async()=>{
  const h=harness(),host=h.host();h.api.mount({id:'camp_A'},host);await settle();h.input(host,'planned_start','2026-10-22');h.input(host,'reason','Update plan');h.setFetch(()=>response({message:'Forbidden'},403));h.submit(host);await settle();
  assert.match(h.panel(host).innerHTML,/Forbidden/);assert.equal(h.panel(host).querySelector('[name="planned_start"]').value,'2026-10-22');assert.doesNotMatch(h.panel(host).innerHTML,/Test details saved/);assert.equal(h.panel(host).querySelector('[name="planned_start"]').disabled,false);
});
test('network failure locks edits and retries the identical request once',async()=>{
  const h=harness(),host=h.host();h.api.mount({id:'camp_A'},host);await settle();h.input(host,'planned_start','');h.input(host,'reason','Clear plan');h.setFetch(()=>Promise.reject(new Error('offline')));h.submit(host);await settle();const initial=h.posts()[0].body;
  assert.equal(h.panel(host).querySelector('[name="planned_start"]').disabled,true);h.submit(host);assert.equal(h.posts().length,1);
  h.setFetch(()=>response(view('camp_A',{planned_start:null,revision:'rev2',replayed:true})));h.click(host,'retry');h.click(host,'retry');await settle();assert.equal(h.posts().length,2);assert.deepEqual(h.posts()[1].body,initial);assert.equal(initial.patch.planned_start,null);assert.match(h.panel(host).innerHTML,/Test details saved/);
});
test('invalid calendar dates and unavailable account reassignment never POST',async()=>{
  const h=harness(),host=h.host();h.api.mount({id:'camp_A'},host);await settle();h.input(host,'planned_start','2026-02-30');h.input(host,'reason','Invalid');h.submit(host);await settle();assert.equal(h.posts().length,0);assert.match(h.panel(host).innerHTML,/valid planned date/);
  h.input(host,'planned_start','2026-10-14');h.input(host,'profile_id','p3');h.submit(host);await settle();assert.equal(h.posts().length,0);assert.match(h.panel(host).innerHTML,/no longer available/);
});
test('account lock leaves planned date editable and explains preserved evidence',async()=>{
  const h=harness(),host=h.host();h.setFetch(()=>response(view('camp_A',{can_reassign:false,lock_reasons:['Frozen baseline']})));h.api.mount({id:'camp_A'},host);await settle();assert.equal(h.panel(host).querySelector('[name="profile_id"]').disabled,true);assert.equal(h.panel(host).querySelector('[name="planned_start"]').disabled,false);assert.match(h.panel(host).innerHTML,/Frozen baseline/);
});
test('late Test A read cannot overwrite Test B or enable an old detached submit',async()=>{
  const h=harness(),host=h.host(),a=deferred();h.setFetch(url=>url.includes('camp_A')?a.promise:response(view('camp_B',{profile_id:'p2'})));h.api.mount({id:'camp_A'},host);await settle();const old=h.panel(host);h.api.mount({id:'camp_B'},host);await settle();a.resolve(response(view()));await settle();assert.equal(h.panel(host).dataset.testManagement,'camp_B');assert.equal(h.panel(host).querySelector('[name="profile_id"]').value,'p2');assert.equal(old.isConnected,false);assert.equal(h.posts().length,0);
});
test('archive requires reason, captures ID, and is canceled if navigation occurred during read',async()=>{
  const h=harness(),host=h.host();h.api.mount({id:'camp_A'},host);await settle();h.setPrompt(null);h.click(host,'archive');await settle();assert.equal(h.posts().length,0);assert.match(h.prompts[0],/Archive test camp_A/);assert.match(h.prompts[0],/Scheduled and published posts are unchanged/);
  const delayed=deferred();h.setFetch(url=>url.includes('camp_A')?delayed.promise:response(view('camp_B')));h.click(host,'archive');h.api.mount({id:'camp_B'},host);await settle();h.setPrompt('Should not run');delayed.resolve(response(view()));await settle();assert.equal(h.posts().length,0);assert.equal(h.prompts.length,1);
});
test('archive helper works from legacy list and restores with explicit reason',async()=>{
  const h=harness();let archived=false;h.setFetch((url,opt)=>{if(opt.method==='POST'){archived=JSON.parse(opt.body).action==='archive';return response(view('camp_A',{archived,revision:archived?'rev2':'rev3'}));}return response(view('camp_A',{archived,revision:archived?'rev2':'rev1'}));});
  assert.equal(await h.api.archiveById('camp_A',true),true);assert.equal(h.posts()[0].body.action,'archive');assert.equal(await h.api.archiveById('camp_A',false),true);assert.equal(h.posts()[1].body.action,'restore');assert.match(h.prompts[1],/actual-publication clocks are retained/);
});
test('archived panel disables edits but provides restore and history',async()=>{
  const h=harness(),host=h.host();h.setFetch(()=>response(view('camp_A',{archived:true,history:[{at:'2026-10-14',action:'archive',reason:'Duplicate <test>'}]})));h.api.mount({id:'camp_A'},host);await settle();assert.equal(h.panel(host).querySelector('[name="planned_start"]').disabled,true);assert.equal(h.panel(host).querySelector('[data-tm-action="restore"]').disabled,false);assert.match(h.panel(host).innerHTML,/Duplicate &lt;test&gt;/);
});
test('canceled archived-list response cannot replace another view',async()=>{
  const h=harness(),host=h.host(),d=deferred();h.setFetch(()=>d.promise);const work=h.api.renderArchived(host,()=>{});h.api.cancelArchived();host.innerHTML='<div>Active tests</div>';d.resolve(response({ok:true,tests:[{test_id:'camp_A'}]}));await work;assert.equal(host.innerHTML,'<div>Active tests</div>');
});
test('successful save with failed parent refresh is reported as saved, not retried',async()=>{
  const h=harness(),host=h.host();h.api.mount({id:'camp_A'},host,{onChanged:()=>Promise.reject(new Error('refresh'))});await settle();h.input(host,'planned_start','2026-10-23');h.input(host,'reason','Move plan');h.setFetch(()=>response(view('camp_A',{revision:'rev2',planned_start:'2026-10-23'})));h.submit(host);await settle();assert.match(h.panel(host).innerHTML,/change was saved, but the Test list could not refresh/);assert.equal(h.panel(host).querySelector('[data-tm-action="retry"]'),null);
});
test('ambiguous success body keeps retryable state; an explicit error body never claims success',async()=>{
  const h=harness(),host=h.host();h.api.mount({id:'camp_A'},host);await settle();h.input(host,'planned_start','2026-10-23');h.input(host,'reason','Move plan');h.setFetch(()=>response({ok:true,test_id:'camp_A'}));h.submit(host);await settle();assert.match(h.panel(host).innerHTML,/did not confirm/);assert.ok(h.panel(host).querySelector('[data-tm-action="retry"]'));
  h.setFetch(()=>response({ok:false,error:'Revision no longer current'},409));h.click(host,'retry');await settle();assert.match(h.panel(host).innerHTML,/Revision no longer current/);assert.equal(h.panel(host).querySelector('[data-tm-action="retry"]'),null);assert.equal(h.panel(host).querySelector('[name="planned_start"]').value,'2026-10-23');
});
test('leaving and returning keeps uncertain request identity and edited date',async()=>{
  const h=harness(),host=h.host();h.api.mount({id:'camp_A'},host);await settle();h.input(host,'planned_start','2026-10-24');h.input(host,'reason','Move');h.setFetch(()=>Promise.reject(new Error('offline')));h.submit(host);await settle();const body=h.posts()[0].body;h.api.unmount();h.setFetch(()=>response(view()));h.api.mount({id:'camp_A'},host);await settle();assert.equal(h.panel(host).querySelector('[name="planned_start"]').value,'2026-10-24');assert.ok(h.panel(host).querySelector('[data-tm-action="retry"]'));h.setFetch(()=>response(view('camp_A',{revision:'rev2',planned_start:'2026-10-24'})));h.click(host,'retry');await settle();assert.deepEqual(h.posts()[1].body,body);
});
test('reason validation and canceled reload preserve draft without writes',async()=>{
  const h=harness(),host=h.host();h.api.mount({id:'camp_A'},host);await settle();h.input(host,'planned_start','2026-10-25');h.submit(host);await settle();assert.equal(h.posts().length,0);assert.match(h.panel(host).innerHTML,/Enter a reason/);h.setConfirm(false);const gets=h.calls.length;h.click(host,'reload');await settle();assert.equal(h.calls.length,gets);assert.equal(h.panel(host).querySelector('[name="planned_start"]').value,'2026-10-25');
});
test('archived list opens the captured test and exposes recoverable behavior',async()=>{
  const h=harness(),host=h.host(),opened=[];h.setFetch(()=>response({ok:true,tests:[{test_id:'camp_A',name:'<unsafe>',reason:'Keep evidence',archived_at:'2026-10-14'}]}));await h.api.renderArchived(host,id=>opened.push(id));assert.match(host.innerHTML,/&lt;unsafe&gt;/);assert.match(host.innerHTML,/restore it/);host.querySelector('[data-tm-open]').onclick();assert.deepEqual(opened,['camp_A']);
});
test('reason entered before other fields survives a parent redraw and refresh',async()=>{
  const h=harness(),host=h.host();h.api.mount({id:'camp_A'},host);await settle();h.input(host,'reason','Planning correction');h.api.mount({id:'camp_A'},host);await settle();assert.equal(h.panel(host).querySelector('[name="reason"]').value,'Planning correction');
});
test('manual workflow saves alone with audit reason, and Automatic clears the override',async()=>{
  const h=harness(),host=h.host();h.api.mount({id:'camp_A'},host);await settle();
  h.input(host,'workflow_status','ready_for_launch');h.input(host,'reason','Preparation done');
  h.setFetch(()=>response(view('camp_A',{workflow_status:'ready_for_launch',workflow_phase:'ready',workflow_label:'Ready for launch',workflow_source:'manual',revision:'rev2'})));
  h.submit(host);await settle();
  assert.deepEqual(h.posts()[0].body.patch,{workflow_status:'ready_for_launch'});
  assert.match(h.panel(host).innerHTML,/Ready for launch<\/strong> · Manual/);
  h.input(host,'workflow_status','auto');h.input(host,'reason','Use publication tracking');
  h.setFetch(()=>response(view('camp_A',{workflow_status:'auto',workflow_label:'Preparing',workflow_source:'automatic',revision:'rev3'})));
  h.submit(host);await settle();assert.deepEqual(h.posts()[1].body.patch,{workflow_status:'auto'});
  assert.equal(h.posts()[1].body.expected_revision,'rev2');
});

test('workflow draft survives failed saves and failed tests explain the Undo requirement',async()=>{
  const h=harness(),host=h.host();h.api.mount({id:'camp_A'},host);await settle();
  h.input(host,'workflow_status','preparing');h.input(host,'reason','Tracking is wrong');
  h.setFetch(()=>response({error:'Test changed; reload'},409));h.submit(host);await settle();
  assert.equal(h.panel(host).querySelector('[name="workflow_status"]').value,'preparing');
  assert.match(h.panel(host).innerHTML,/Test changed; reload/);
  const locked=harness(),blocked=locked.host();locked.setFetch(()=>response(view('camp_A',{can_change_workflow:false,workflow_label:'Failed',workflow_source:'manual'})));
  locked.api.mount({id:'camp_A'},blocked);await settle();
  assert.equal(locked.panel(blocked).querySelector('[name="workflow_status"]').disabled,true);
  assert.match(locked.panel(blocked).innerHTML,/Undo the Failed mark/);
});

(async()=>{let failures=0;for(const t of tests){try{await t.fn();console.log('PASS '+t.name);}catch(e){failures++;console.error('FAIL '+t.name+'\n'+e.stack);}}console.log((tests.length-failures)+'/'+tests.length+' passed');process.exitCode=failures?1:0;})();
