// Agency accounts (owner 2026-10-13: "create accounts for another creator… without admin powers"; 2026-10-14: "we call it agency
// account: one agency account manages many creators; Marketing and Generate belong to it"; "implement the account
// infrastructure now"). Every creator account is its own private workspace in this server: its own database, keys, pages, fans,
// Stacked, AI key and team, behind the same address and sign-in page. The front router signs each person in to the workspace that
// has their username and sends their requests there (a "holeai_t" cookie names it). Nothing is shared between workspaces, so no
// screen can leak another creator's data. The owner's workspace is "main"; only its owner creates or switches off creator accounts.
import type {IncomingMessage,ServerResponse} from 'node:http';
import {baseFrom,patternsFrom,saveBase,savePatterns} from './base.ts';
import {marketingSso} from './marketing-sso.ts';
import {SETUP_SECRET} from './setup-secret.ts';
import {selfSso} from './self-sso.ts';
import {MIN_ACCOUNTS,patternsOf,pool,shareOf,type Patterns} from './network.ts';
import {existsSync,mkdirSync,readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {createHmac,randomBytes,timingSafeEqual} from 'node:crypto';
import type {FastifyInstance} from 'fastify';
import type {Store} from './store.ts';
import {users,type User} from './accounts.ts';

export interface Workspace {app:FastifyInstance;store:Store;close:()=>Promise<void>}
export interface Tenant {id:string;username:string;name:string;createdAt:number;disabled?:boolean}

/** The list of creator workspaces (data/tenants.json); each one's files live in data/tenants/<id>. */
export class TenantRegistry {
  private file:string;
  constructor(private dataDir:string){this.file=resolve(dataDir,'tenants.json');}
  list():Tenant[]{return existsSync(this.file)?JSON.parse(readFileSync(this.file,'utf8')):[];}
  dir(id:string){return resolve(this.dataDir,'tenants',id);}
  save(list:Tenant[]){mkdirSync(this.dataDir,{recursive:true});writeFileSync(this.file,JSON.stringify(list,null,1));}
  add(t:Tenant){this.save([...this.list(),t]);}
  update(id:string,patch:Partial<Tenant>){this.save(this.list().map(t=>t.id===id?{...t,...patch}:t));}
  /** Each workspace's own Marketing instance ("127.0.0.1:<port>"), written by the server's provisioning job
   *  (reels-expert tools/tenants/provision.py) into data/marketing-instances.json. Read at most every 15 s. */
  private mkt:{at:number;map:Record<string,string>}={at:0,map:{}};
  marketingUpstream(id:string):string|undefined{
    if(Date.now()-this.mkt.at>15_000){const f=resolve(this.dataDir,'marketing-instances.json');
      try{this.mkt={at:Date.now(),map:existsSync(f)?JSON.parse(readFileSync(f,'utf8')):{}};}catch{this.mkt={at:Date.now(),map:this.mkt.map};}}
    const up=this.mkt.map[id];return typeof up==='string'&&/^127\.0\.0\.1:\d{4,5}$/.test(up)?up:undefined;}
}

const COOKIE='holeai_t';
const cookieOf=(req:IncomingMessage,name:string)=>(req.headers.cookie??'').split(/;\s*/).map(c=>c.split('=')).find(([k])=>k===name)?.[1];
const readBody=(req:IncomingMessage)=>new Promise<string>((ok,fail)=>{let b='';req.on('data',c=>{b+=c;if(b.length>100_000)req.destroy();});req.on('end',()=>ok(b));req.on('error',fail);});
const send=(res:ServerResponse,status:number,body:unknown,headers:Record<string,string|string[]>={})=>{res.writeHead(status,{'Content-Type':'application/json','Cache-Control':'no-store',...headers});res.end(JSON.stringify(body));};
const findUser=(ws:Workspace,username:string)=>users(ws.store).find(u=>u.username===username.trim().toLowerCase());

export function frontHandler(o:{workspaces:Map<string,Workspace>;registry:TenantRegistry;boot:(id:string)=>Promise<Workspace>}){
  const main=()=>o.workspaces.get('main')!;
  const tenantCookie=(req:IncomingMessage,id:string)=>{const secure=req.headers['x-forwarded-proto']==='https'?'; Secure':'';
    return id==='main'?`${COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0${secure}`:`${COOKIE}=${id}; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000${secure}`;};
  /** The signed-in owner of the main workspace (the only one who manages creator accounts). */
  const mainOwner=async(req:IncomingMessage)=>{const t=cookieOf(req,COOKIE);if(t&&t!=='main')return false;
    const h={cookie:req.headers.cookie??'',host:req.headers.host??'127.0.0.1'};
    const r=await main().app.inject({method:'GET',url:'/api/me',headers:h});if(r.statusCode!==200||r.json().role!=='owner')return false;
    // A change needs this session's CSRF token, like every other change in the app.
    if(req.method!=='GET'){const st=await main().app.inject({method:'GET',url:'/api/auth/status',headers:h});if(!st.json().csrf||req.headers['x-holeai-csrf']!==st.json().csrf)return false;}
    return true;};
  // Marketing signs in with the HoleAI login (server/marketing-sso.ts): each workspace reaches its own Marketing instance.
  const live=(id:string)=>id==='main'||!o.registry.list().find(t=>t.id===id)?.disabled;
  const sso=marketingSso({store:()=>main().store,
    storeOf:id=>live(id)?o.workspaces.get(id)?.store:undefined,
    upstreamOf:id=>id==='main'?process.env.HOLEAI_MARKETING_UPSTREAM||'127.0.0.1:8765':(live(id)&&o.workspaces.has(id)?o.registry.marketingUpstream(id):undefined),
    setupKeys:async(tenant,userId,method,name,value)=>{const ws=live(tenant)?o.workspaces.get(tenant):undefined;if(!ws)return {status:404,body:{error:'Unknown workspace'}};
      const r=await ws.app.inject({method,url:'/api/internal/setup-keys'+(name?'/'+encodeURIComponent(name):''),
        headers:{host:'127.0.0.1','x-holeai-setup':SETUP_SECRET,'x-holeai-user':userId,...(method==='PUT'?{'content-type':'application/json'}:{})},
        ...(method==='PUT'?{payload:JSON.stringify({value:value??''})}:{})});
      let body:unknown;try{body=r.json();}catch{body={error:'Unexpected answer'};}return {status:r.statusCode,body};},
    me:async(req,tenant='main')=>{const ws=o.workspaces.get(tenant);if(!ws)return undefined;
      const r=await ws.app.inject({method:'GET',url:'/api/me',headers:{cookie:req.headers.cookie??'',host:req.headers.host??'127.0.0.1'}});return r.statusCode===200?r.json():undefined;}});
  // Self Transcendence (server/self-sso.ts): each agency account's people, each to their own private Transcendence account,
  // and each agency account one organization there.
  const self=selfSso({store:()=>main().store,
    storeOf:id=>live(id)?o.workspaces.get(id)?.store:undefined,
    nameOf:id=>o.registry.list().find(t=>t.id===id)?.name,
    me:async(req,tenant)=>{const ws=o.workspaces.get(tenant);if(!ws)return undefined;
      const r=await ws.app.inject({method:'GET',url:'/api/me',headers:{cookie:req.headers.cookie??'',host:req.headers.host??'127.0.0.1'}});return r.statusCode===200?r.json():undefined;}});
  const loopback=(req:IncomingMessage)=>/^(?:127\.0\.0\.1|::1|::ffff:127\.0\.0\.1)$/.test(req.socket.remoteAddress??'');
  return async(req:IncomingMessage,res:ServerResponse)=>{
    try{
      if(await self(req,res))return;
      if(await sso(req,res))return;
      const path=(req.url??'/').split('?')[0];
      // Sign-in: the workspace that has this username (no username: the main owner, as before).
      if(req.method==='POST'&&path==='/api/auth/login'){
        const body=await readBody(req);let username='';try{username=String(JSON.parse(body).username??'');}catch{/* the app answers it */}
        let id='main';if(username&&!findUser(main(),username))for(const [k,ws] of o.workspaces)if(k!=='main'&&findUser(ws,username)){id=k;break;}
        const r=await o.workspaces.get(id)!.app.inject({method:'POST',url:req.url!,headers:req.headers as Record<string,string>,payload:body});
        const cookies=[r.headers['set-cookie']??[]].flat().map(String);if(r.statusCode===200)cookies.push(tenantCookie(req,id));
        const {['set-cookie']:_,['content-length']:__,...rest}=r.headers as Record<string,any>;
        res.writeHead(r.statusCode,{...rest,'set-cookie':cookies});res.end(r.rawPayload);return;
      }
      // Layer 3: the pooled anonymous numbers of the creator accounts that chose to share them (3+ needed), for the main owner only.
      if(req.method==='GET'&&path==='/api/network/patterns'){
        if(!await mainOwner(req))return send(res,403,{error:'Only the owner sees the pooled numbers'});
        const tenants=[...o.workspaces].filter(([k])=>k!=='main'),sharing=tenants.filter(([,ws])=>shareOf(ws.store).on),parts=sharing.map(([,ws])=>patternsOf(ws.store)).filter((p):p is Patterns=>!!p);
        return send(res,200,{accounts:tenants.length,sharing:sharing.length,ready:parts.length>=MIN_ACCOUNTS,minimum:MIN_ACCOUNTS,patterns:parts.length>=MIN_ACCOUNTS?pool(parts):null,own:patternsOf(main().store)??null});
      }
      // Creator accounts: the main owner only.
      if(path==='/api/tenants'||path.startsWith('/api/tenants/')){
        if(!await mainOwner(req))return send(res,403,{error:'Only the owner can manage agency accounts'});
        if(req.method==='GET')return send(res,200,o.registry.list());
        const b=JSON.parse((await readBody(req))||'{}');
        if(req.method==='POST'&&path==='/api/tenants'){
          const username=String(b.username??'').trim().toLowerCase(),name=String(b.name??'').trim()||username,password=String(b.password??'');
          if(!/^[a-z0-9._-]{3,32}$/.test(username))return send(res,400,{error:'Username: 3–32 letters, numbers, dots, dashes'});
          if(password.length<12)return send(res,400,{error:'Password needs at least 12 characters'});
          if([...o.workspaces.values()].some(ws=>findUser(ws,username))||o.registry.list().some(t=>t.username===username))return send(res,400,{error:'That username is taken'});
          const id=randomBytes(4).toString('hex');mkdirSync(o.registry.dir(id),{recursive:true});
          const ws=await o.boot(id);await ws.app.ready();
          const setup=await ws.app.inject({method:'POST',url:'/api/auth/setup',headers:{host:req.headers.host??'127.0.0.1','x-forwarded-proto':String(req.headers['x-forwarded-proto']??'')},payload:{password}});
          if(setup.statusCode!==200){await ws.close();return send(res,400,{error:'Could not set up the workspace'});}
          const owner=users(ws.store).find(u=>u.role==='owner')!;ws.store.put('user',owner.id,{...owner,username,name} satisfies User);ws.store.audit('creator_workspace_created',{});
          // The HoleAI base: her creators start from the owner's selling settings (never his persona, facts or lines).
          saveBase(ws.store,baseFrom(main().store));savePatterns(ws.store,patternsFrom(main().store));
          const t:Tenant={id,username,name,createdAt:Date.now()};o.registry.add(t);o.workspaces.set(id,ws);main().store.audit('creator_account_created',{tenant:id});
          return send(res,200,t);
        }
        const id=path.split('/')[3];const t=o.registry.list().find(x=>x.id===id);
        if(req.method==='PATCH'&&t){
          const disabled=!!b.disabled;o.registry.update(id,{disabled});
          if(disabled&&o.workspaces.has(id)){await o.workspaces.get(id)!.close();o.workspaces.delete(id);}
          if(!disabled&&!o.workspaces.has(id)){const ws=await o.boot(id);await ws.app.ready();o.workspaces.set(id,ws);}
          main().store.audit('creator_account_changed',{tenant:id,disabled});return send(res,200,{...t,disabled});
        }
        return send(res,404,{error:'Not found'});
      }
      // A creator's Marketing instance (on this server) calls its own workspace's internal endpoints (push, chatting stats).
      // Each instance holds only its own key, HMAC(MARKETING_PUSH_TOKEN, "tenant:<id>"); the workspace app then sees the shared one.
      if(path.startsWith('/api/internal/')&&req.headers['x-holeai-tenant']){
        const t=String(req.headers['x-holeai-tenant']),tws=loopback(req)&&live(t)?o.workspaces.get(t):undefined;
        if(!tws)return send(res,404,{error:'Unknown workspace'});
        const shared=process.env.MARKETING_PUSH_TOKEN??'',given=String(req.headers['x-internal-token']??'');
        const own=shared.length>=24?createHmac('sha256',shared).update('tenant:'+t).digest('hex'):'';
        if(!own||given.length!==own.length||!timingSafeEqual(Buffer.from(given),Buffer.from(own)))return send(res,403,{error:'Not allowed'});
        req.headers['x-internal-token']=shared;
        return tws.app.routing(req,res);
      }
      // Land on Marketing first (owner 2026-10-19): opening hole.fm takes anyone with Marketing access to Marketing. Chatting
      // lives at /?app=chatting (the app switcher links there); anything with a query or a hash route stays as it is.
      if(req.method==='GET'&&path==='/'&&!(req.url??'/').includes('?')&&String(req.headers.accept??'').includes('text/html')&&cookieOf(req,'holeai_session')){
        const lws=o.workspaces.get(cookieOf(req,COOKIE)||'main');
        if(lws){const r=await lws.app.inject({method:'GET',url:'/api/me',headers:{cookie:req.headers.cookie??'',host:req.headers.host??'127.0.0.1'}});
          const u=r.statusCode===200?r.json():undefined;
          if(u&&(u.role==='owner'||(u.modes??[]).includes('marketing'))){res.writeHead(302,{Location:'/api/auth/marketing','Cache-Control':'no-store'});res.end();return;}}
      }
      // Everything else: the workspace this browser signed in to.
      const id=cookieOf(req,COOKIE);const ws=(id&&o.workspaces.get(id))||main();
      ws.app.routing(req,res);
    }catch(e){if(!res.headersSent)send(res,500,{error:(e as Error).message.slice(0,200)});}
  };
}
