// Marketing signs in with the HoleAI login (owner 2026-10-13: "the marketing is sign in along with chatting"). The Marketing
// dashboard (dashboard.holeacquisition.com, its own Python app) sits behind Caddy, which asks HoleAI on every request
// (forward_auth → /__holeai/check) whether this browser is signed in to HoleAI with the Marketing mode; only then does the
// request reach Marketing. The hop: HoleAI /api/auth/marketing checks the HoleAI session and hands a one-time code to
// dashboard.holeacquisition.com/__holeai/enter, which sets that domain's own cookie. The Marketing session lives only as long
// as the HoleAI session it came from: signing out of HoleAI (or a password change) signs Marketing out too.
//
// Agency accounts (owner 2026-10-14: one agency account manages many creators; its chatting, Marketing and Generate are its own): every
// workspace has its own Marketing instance (its own data and port). /__holeai/check answers with the instance to use in the
// X-Holeai-Mkt-Upstream header; Caddy strips any client copy of it and proxies there. Nothing routes one creator to another's.
//
// Codex access (owner 2026-10-14: "he will use his Codex to add stuff to the market and all sections"): a workspace owner makes
// a Marketing API token in Marketing → Settings (/__holeai/tokens). A request with "Authorization: Bearer hfm_…" reaches that
// workspace's Marketing only. Tokens are stored as hashes, shown once, and revoked there.
import type {IncomingMessage,ServerResponse} from 'node:http';
import {createHash,randomBytes} from 'node:crypto';
import type {Store} from './store.ts';
import {userById,owner,type User} from './accounts.ts';

const digest=(s:string)=>createHash('sha256').update(s).digest('hex');
const CODE_TTL=60_000,SESSION_TTL=365*86_400_000,RENEW_BELOW=300*86_400_000,REVIVE_MS=30*86_400_000,COOKIE='holeai_mkt',MAX_TOKENS=10,UPSTREAM='X-Holeai-Mkt-Upstream';
interface Code {userId:string;sessionKey:string;expires:number;tenant?:string}
interface MktSession {userId:string;sessionKey:string;expires:number;tenant?:string}
export interface MktToken {id:string;tenant:string;label:string;createdBy:string;createdAt:number;lastUsedAt?:number;hash:string}
const cookieOf=(req:IncomingMessage,name:string)=>(req.headers.cookie??'').split(/;\s*/).map(c=>c.split('=')).find(([k])=>k===name)?.[1];
const loopback=(req:IncomingMessage)=>/^(?:127\.0\.0\.1|::1|::ffff:127\.0\.0\.1)$/.test(req.socket.remoteAddress??'');
const go=(res:ServerResponse,to:string,cookie?:string)=>{res.writeHead(302,{Location:to,'Cache-Control':'no-store',...(cookie?{'Set-Cookie':cookie}:{})});res.end();};
const json=(res:ServerResponse,status:number,body:unknown,headers:Record<string,string>={})=>{res.writeHead(status,{'Content-Type':'application/json','Cache-Control':'no-store',...headers});res.end(JSON.stringify(body));};
const page=(res:ServerResponse,status:number,text:string)=>{res.writeHead(status,{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store'});
  res.end(`<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>hole.fm</title><body style="margin:0;display:grid;place-items:center;min-height:100vh;background:#141414;color:#e1e4e8;font:15px system-ui"><p style="max-width:46ch;text-align:center;line-height:1.55">${text.replace(/</g,'&lt;')}</p></body>`);};
const readBody=(req:IncomingMessage)=>new Promise<string>((ok,fail)=>{let b='';req.on('data',c=>{b+=c;if(b.length>10_000)req.destroy();});req.on('end',()=>ok(b));req.on('error',fail);});
/** May this account open Marketing: the owner always, a member with the Marketing mode, never a switched-off account. */
export const canMarket=(u:User|undefined)=>!!u&&!u.disabled&&(u.role==='owner'||u.modes.includes('marketing'));
const bearer=(req:IncomingMessage)=>/^Bearer (hfm_[A-Za-z0-9_-]{20,80})$/.exec(String(req.headers.authorization??''))?.[1];

export function marketingSso(o:{store:()=>Store;me:(req:IncomingMessage,tenant?:string)=>Promise<{id?:string;role?:string}|undefined>;
  storeOf?:(tenant:string)=>Store|undefined;upstreamOf?:(tenant:string)=>string|undefined;marketingHost?:string;publicHost?:string;
  setupKeys?:(tenant:string,userId:string,method:'GET'|'PUT',name?:string,value?:string)=>Promise<{status:number;body:unknown}>}){
  const mktHost=(o.marketingHost??process.env.HOLEAI_MARKETING_HOST??'dashboard.holeacquisition.com').toLowerCase();
  const aiHost=()=>(o.publicHost??process.env.HOLEAI_PUBLIC_HOST??'').split(',')[0]?.trim()||'ai.holeacquisition.com';
  const start=`https://${aiHost()}/api/auth/marketing`;
  const storeOf=(t:string)=>t==='main'?o.store():o.storeOf?.(t);
  const upstreamOf=(t:string)=>o.upstreamOf?o.upstreamOf(t):(t==='main'?process.env.HOLEAI_MARKETING_UPSTREAM||'127.0.0.1:8765':undefined);
  const tokens=()=>o.store().all<MktToken>('marketing_token');
  /** The Marketing session behind this browser, if it is still backed by a live HoleAI session with Marketing access. */
  const sessionOf=(req:IncomingMessage)=>{
    const token=cookieOf(req,COOKIE),s=token?o.store().get<MktSession>('marketing_session',digest(token)):undefined;
    if(!s||s.expires<Date.now())return undefined;const tenant=s.tenant||'main',ws=storeOf(tenant);if(!ws)return undefined;
    const hole=ws.get<{expires:number}>('session',s.sessionKey);const user=userById(ws,s.userId);
    // Vincent 2026-11-08 ("at least make the sign in dont expire"): this sign-in and the HoleAI login behind it renew themselves
    // while used; a HoleAI login that lapsed in the last 30 days (logins used to last 24 h) is brought back, not refused.
    const now=Date.now();if(!hole||hole.expires<=now-REVIVE_MS||!canMarket(user))return undefined;
    if(hole.expires-now<RENEW_BELOW)ws.put('session',s.sessionKey,{...hole,expires:now+SESSION_TTL});
    if(s.expires-now<RENEW_BELOW)o.store().put('marketing_session',digest(token!),{...s,expires:now+SESSION_TTL});
    return {...s,tenant,user:user!};};
  /** Handles the request when it is one of these addresses; false lets the app answer it. */
  return async(req:IncomingMessage,res:ServerResponse):Promise<boolean>=>{
    const url=new URL(req.url??'/','http://x'),path=url.pathname,main=o.store();
    // Vincent 2026-11-09 ("hole.fm signin keep expiring everywhere"): app.ts is pinned and creates a 24 h login, so the login is made long here, when the app checks it.
    // Only a real, live or recently lapsed login is touched; signing out removes the row, so it stays signed out.
    if(req.method==='GET'&&(path==='/api/auth/status'||path==='/')){
      const hs=cookieOf(req,'holeai_session'),hws=hs?storeOf(cookieOf(req,'holeai_t')||'main'):undefined,hkey=hs?digest(hs):'',hrow=hws?hws.get<{expires:number}>('session',hkey):undefined,hnow=Date.now();
      if(hrow&&hrow.expires>hnow-REVIVE_MS){
        if(hrow.expires-hnow<RENEW_BELOW)hws!.put('session',hkey,{...hrow,expires:hnow+SESSION_TTL});
        res.setHeader('Set-Cookie',`holeai_session=${hs}; Path=/; HttpOnly; SameSite=Strict; Max-Age=${SESSION_TTL/1000}${req.headers['x-forwarded-proto']==='https'?'; Secure':''}`);
      }
    }
    // On HoleAI: signed in with the Marketing mode → a one-time code for the Marketing domain (this workspace's instance).
    if(path==='/api/auth/marketing'&&req.method==='GET'){
      const tenant=cookieOf(req,'holeai_t')||'main',ws=storeOf(tenant);
      const token=cookieOf(req,'holeai_session');
      const me=token&&ws?await o.me(req,tenant):undefined;if(!token||!ws||!me?.role){go(res,'/');return true;}
      const user=me.id?userById(ws,me.id):owner(ws);
      if(!canMarket(user)){page(res,403,'This account has no Marketing access. Ask the account owner to turn on Marketing for you in Settings → Team.');return true;}
      if(!upstreamOf(tenant)){page(res,503,'Marketing for this account is being set up. It is usually ready within a minute of the account being created. Try again shortly; if it stays like this, ask the hole.fm owner.');return true;}
      const code=randomBytes(24).toString('base64url');main.put('marketing_code',digest(code),{userId:user!.id,sessionKey:digest(token),tenant,expires:Date.now()+CODE_TTL} satisfies Code);
      go(res,`https://${mktHost}/__holeai/enter?code=${encodeURIComponent(code)}`);return true;
    }
    if(!path.startsWith('/__holeai/'))return false;
    // The rest only through Caddy on the Marketing domain.
    if((req.headers.host??'').toLowerCase()!==mktHost||!loopback(req)){page(res,404,'Not found');return true;}
    // Setup page keys (owner 2026-10-19): read which keys are set and save one, as this Marketing session's person.
    if(path==='/__holeai/keys'||path.startsWith('/__holeai/keys/')){
      const s=sessionOf(req);if(!s||!o.setupKeys){json(res,401,{error:'Your sign-in expired. Reload the page.'});return true;}
      if(req.method==='GET'&&path==='/__holeai/keys'){const r=await o.setupKeys(s.tenant,s.userId,'GET');json(res,r.status,r.body);return true;}
      if(req.method==='PUT'&&path.startsWith('/__holeai/keys/')){
        if(String(req.headers.origin??'')!==`https://${mktHost}`||!String(req.headers['content-type']??'').startsWith('application/json')){json(res,403,{error:'Origin rejected'});return true;}
        let value='';try{value=String(JSON.parse((await readBody(req))||'{}').value??'');}catch{/* empty value is refused below */}
        const r=await o.setupKeys(s.tenant,s.userId,'PUT',decodeURIComponent(path.slice('/__holeai/keys/'.length)),value);json(res,r.status,r.body);return true;}
      json(res,405,{error:'Not allowed'});return true;
    }
    if(path==='/__holeai/enter'){
      const code=url.searchParams.get('code')??'',key=digest(code),c=main.get<Code>('marketing_code',key);if(c)main.remove('marketing_code',key);
      const tenant=c?.tenant||'main',ws=storeOf(tenant),hole=c&&ws?ws.get<{expires:number}>('session',c.sessionKey):undefined;
      if(!c||c.expires<Date.now()||!ws||!hole||hole.expires<Date.now()||!canMarket(userById(ws,c.userId))){go(res,start);return true;}
      const token=randomBytes(32).toString('base64url');main.put('marketing_session',digest(token),{userId:c.userId,sessionKey:c.sessionKey,tenant,expires:Date.now()+SESSION_TTL} satisfies MktSession);
      main.audit('marketing_signed_in',{userId:c.userId,tenant});
      go(res,'/',`${COOKIE}=${token}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=${SESSION_TTL/1000}`);return true;
    }
    if(path==='/__holeai/renew'){   // the dashboard asks on load: the browser keeps the sign-in cookie for a year from now
      const s=sessionOf(req),token=cookieOf(req,COOKIE);if(!s||!token){json(res,401,{error:'Sign in to HoleAI'});return true;}
      res.writeHead(204,{'Cache-Control':'no-store','Set-Cookie':`${COOKIE}=${token}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=${SESSION_TTL/1000}`});res.end();return true;
    }
    if(path==='/__holeai/check'){
      // Codex: a Marketing API token opens its own workspace's Marketing only.
      const b=bearer(req);
      if(b){const hash=digest(b),t=tokens().find(x=>x.hash===hash),up=t&&storeOf(t.tenant)?upstreamOf(t.tenant):undefined;
        if(!t||!up){json(res,401,{error:'Unknown or revoked Marketing API token'});return true;}
        if(!t.lastUsedAt||Date.now()-t.lastUsedAt>300_000)main.put('marketing_token',t.id,{...t,lastUsedAt:Date.now()});
        res.writeHead(204,{'Cache-Control':'no-store',[UPSTREAM]:up});res.end();return true;}
      const s=sessionOf(req),up=s?upstreamOf(s.tenant):undefined;
      if(s&&up){res.writeHead(204,{'Cache-Control':'no-store',[UPSTREAM]:up,'X-Holeai-Mkt-User':`${s.tenant}.${s.user.id}`});res.end();return true;} // Nov 7: who is signed in, for the dashboard's own person checks (Caddy copies it, strips browser copies)
      // Not signed in: a page load goes to the HoleAI sign-in; the page's own data calls just get 401.
      const fetchMode=String(req.headers['sec-fetch-mode']??''),uri=String(req.headers['x-forwarded-uri']??'');
      if(fetchMode&&fetchMode!=='navigate'||uri.startsWith('/api/')){json(res,401,{error:'Sign in to HoleAI'});return true;}
      go(res,start);return true;
    }
    // Marketing → Settings → Codex access: the workspace owner lists, makes and revokes this workspace's API tokens.
    if(path==='/__holeai/tokens'||path.startsWith('/__holeai/tokens/')){
      const s=sessionOf(req);if(!s){json(res,401,{error:'Sign in to HoleAI'});return true;}
      if(s.user.role!=='owner'){json(res,403,{error:'Only this account’s owner manages Codex access'});return true;}
      const mine=()=>tokens().filter(t=>t.tenant===s.tenant).sort((a,b)=>b.createdAt-a.createdAt);
      const view=(t:MktToken)=>({id:t.id,label:t.label,createdAt:t.createdAt,lastUsedAt:t.lastUsedAt??null});
      if(req.method==='GET'){json(res,200,{tokens:mine().map(view)});return true;}
      // Changes need the page's own header (a plain cross-site form cannot set it).
      if(req.headers['x-hfm-request']!=='1'){json(res,403,{error:'Missing request header'});return true;}
      if(req.method==='POST'&&path==='/__holeai/tokens'){
        let label='Codex';try{label=String(JSON.parse((await readBody(req))||'{}').label??'Codex').trim().slice(0,60)||'Codex';}catch{/* default label */}
        if(mine().length>=MAX_TOKENS){json(res,400,{error:`At most ${MAX_TOKENS} tokens: revoke one first`});return true;}
        const token='hfm_'+randomBytes(32).toString('base64url'),id=randomBytes(6).toString('hex');
        main.put('marketing_token',id,{id,tenant:s.tenant,label,createdBy:s.userId,createdAt:Date.now(),hash:digest(token)} satisfies MktToken);
        main.audit('marketing_token_created',{tenant:s.tenant,id});json(res,200,{id,label,token});return true;}
      if(req.method==='DELETE'){const id=path.split('/')[3]??'',t=mine().find(x=>x.id===id);
        if(!t){json(res,404,{error:'Token not found'});return true;}
        main.remove('marketing_token',id);main.audit('marketing_token_revoked',{tenant:s.tenant,id});json(res,200,{ok:true});return true;}
      json(res,405,{error:'Method not allowed'});return true;
    }
    if(path==='/__holeai/logout'){
      const token=cookieOf(req,COOKIE);if(token)main.remove('marketing_session',digest(token));
      go(res,`https://${aiHost()}/`,`${COOKIE}=; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=0`);return true;
    }
    page(res,404,'Not found');return true;
  };
}
