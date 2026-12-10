// Self Transcendence signs in with the HoleAI login (owner 2026-10-15: "self.holeacquisition.com", "HoleAI login"). Same hop as
// Marketing (server/marketing-sso.ts): HoleAI /api/auth/self checks the HoleAI session and the Self mode, hands a one-time code to
// self.holeacquisition.com/__holeai/enter, which sets that domain's own cookie. Caddy then asks /__holeai/check on every request;
// the answer names the person and their agency account. Caddy drops any client copy of those headers and adds its shared key,
// and Transcendence OS maps each person to their own private account and workspace.
//
// Organizations (owner 2026-10-15: "make it belong to each Agency account"): every agency account (HoleAI workspace) is one
// Transcendence organization, built and kept in step from these headers: X-Holeai-Workspace / -Workspace-Name say which,
// X-Holeai-Role (owner | member) and X-Holeai-Title (coo, manager, chatter, personal) give the role there, and X-Holeai-Money says
// whether the shared Company accounting book may reach this person (the owner, or a role with revenue access, as in HoleAI).
// The session lives only as long as the HoleAI session it came from.
import type {IncomingMessage,ServerResponse} from 'node:http';
import {createHash,randomBytes} from 'node:crypto';
import type {Store} from './store.ts';
import {userById,owner,ROLES,type User} from './accounts.ts';

const digest=(s:string)=>createHash('sha256').update(s).digest('hex');
const CODE_TTL=60_000,SESSION_TTL=365*86_400_000,RENEW_BELOW=300*86_400_000,REVIVE_MS=30*86_400_000,COOKIE='holeai_self';
interface Code {userId:string;sessionKey:string;expires:number;tenant?:string}
interface SelfSession {userId:string;sessionKey:string;expires:number;tenant?:string}
const cookieOf=(req:IncomingMessage,name:string)=>(req.headers.cookie??'').split(/;\s*/).map(c=>c.split('=')).find(([k])=>k===name)?.[1];
const loopback=(req:IncomingMessage)=>/^(?:127\.0\.0\.1|::1|::ffff:127\.0\.0\.1)$/.test(req.socket.remoteAddress??'');
const go=(res:ServerResponse,to:string,cookie?:string)=>{res.writeHead(302,{Location:to,'Cache-Control':'no-store',...(cookie?{'Set-Cookie':cookie}:{})});res.end();};
const page=(res:ServerResponse,status:number,text:string)=>{res.writeHead(status,{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store'});
  res.end(`<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>hole.fm</title><body style="margin:0;display:grid;place-items:center;min-height:100vh;background:#141414;color:#e1e4e8;font:15px system-ui"><p style="max-width:46ch;text-align:center;line-height:1.55">${text.replace(/</g,'&lt;')}</p></body>`);};
/** May this account open Self Transcendence: the owner always, a member with the Self mode, never a switched-off account. */
export const canSelf=(u:User|undefined)=>!!u&&!u.disabled&&(u.role==='owner'||u.modes.includes('self'));
/** May the shared Company accounting book reach this person: the owner, or a role whose money pages show (as in HoleAI). */
export const seesMoney=(u:User)=>u.role==='owner'||!u.title||Boolean(ROLES[u.title]?.revenue);

export function selfSso(o:{store:()=>Store;storeOf?:(tenant:string)=>Store|undefined;nameOf?:(tenant:string)=>string|undefined;
  me:(req:IncomingMessage,tenant:string)=>Promise<{id?:string;role?:string}|undefined>;selfHost?:string;publicHost?:string}){
  const selfHost=(o.selfHost??process.env.HOLEAI_SELF_HOST??'self.holeacquisition.com').toLowerCase();
  const aiHost=()=>(o.publicHost??process.env.HOLEAI_PUBLIC_HOST??'').split(',')[0]?.trim()||'ai.holeacquisition.com';
  const start=`https://${aiHost()}/api/auth/self`;
  const storeOf=(t:string)=>t==='main'?o.store():o.storeOf?.(t);
  /** The person behind this browser, while their HoleAI session is live and they still have the Self mode. */
  const sessionOf=(req:IncomingMessage)=>{
    const token=cookieOf(req,COOKIE),s=token?o.store().get<SelfSession>('self_session',digest(token)):undefined;
    if(!s||s.expires<Date.now())return undefined;const tenant=s.tenant||'main',ws=storeOf(tenant);if(!ws)return undefined;
    const hole=ws.get<{expires:number}>('session',s.sessionKey),user=userById(ws,s.userId);
    // Vincent 2026-11-08 ("at least make the sign in dont expire"): this sign-in and the HoleAI login behind it renew themselves
    // while used; a HoleAI login that lapsed in the last 30 days (logins used to last 24 h) is brought back, not refused.
    const now=Date.now();if(!hole||hole.expires<=now-REVIVE_MS||!canSelf(user))return undefined;
    if(hole.expires-now<RENEW_BELOW)ws.put('session',s.sessionKey,{...hole,expires:now+SESSION_TTL});
    if(s.expires-now<RENEW_BELOW)o.store().put('self_session',digest(token!),{...s,expires:now+SESSION_TTL});
    return {...s,tenant,user:user!};};
  return async(req:IncomingMessage,res:ServerResponse):Promise<boolean>=>{
    const url=new URL(req.url??'/','http://x'),path=url.pathname,main=o.store();
    if(path==='/api/auth/self'&&req.method==='GET'){
      const tenant=cookieOf(req,'holeai_t')||'main',ws=storeOf(tenant),token=cookieOf(req,'holeai_session');
      const me=token&&ws?await o.me(req,tenant):undefined;if(!token||!ws||!me?.role){go(res,'/');return true;}
      const user=me.id?userById(ws,me.id):owner(ws);
      if(!canSelf(user)){page(res,403,'This account has no Self Transcendence access. Ask the account owner to turn it on for you in Settings → Team.');return true;}
      const code=randomBytes(24).toString('base64url');main.put('self_code',digest(code),{userId:user!.id,sessionKey:digest(token),tenant,expires:Date.now()+CODE_TTL} satisfies Code);
      go(res,`https://${selfHost}/__holeai/enter?code=${encodeURIComponent(code)}`);return true;
    }
    // The rest only through Caddy on the Self domain.
    if(!path.startsWith('/__holeai/')||(req.headers.host??'').toLowerCase()!==selfHost)return false;
    if(!loopback(req)){page(res,404,'Not found');return true;}
    if(path==='/__holeai/enter'){
      const key=digest(url.searchParams.get('code')??''),c=main.get<Code>('self_code',key);if(c)main.remove('self_code',key);
      const tenant=c?.tenant||'main',ws=storeOf(tenant),hole=c&&ws?ws.get<{expires:number}>('session',c.sessionKey):undefined;
      if(!c||c.expires<Date.now()||!ws||!hole||hole.expires<Date.now()||!canSelf(userById(ws,c.userId))){go(res,start);return true;}
      const token=randomBytes(32).toString('base64url');main.put('self_session',digest(token),{userId:c.userId,sessionKey:c.sessionKey,tenant,expires:Date.now()+SESSION_TTL} satisfies SelfSession);
      main.audit('self_signed_in',{userId:c.userId,tenant});
      go(res,'/',`${COOKIE}=${token}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=${SESSION_TTL/1000}`);return true;
    }
    if(path==='/__holeai/renew'){   // Self asks on load: the browser keeps the sign-in cookie for a year from now
      const s=sessionOf(req),token=cookieOf(req,COOKIE);
      if(!s||!token){res.writeHead(401,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end('{"error":"Sign in to HoleAI"}');return true;}
      res.writeHead(204,{'Cache-Control':'no-store','Set-Cookie':`${COOKIE}=${token}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=${SESSION_TTL/1000}`});res.end();return true;
    }
    if(path==='/__holeai/check'){
      const s=sessionOf(req);
      if(s){const u=s.user,name=s.tenant==='main'?'hole.fm':(o.nameOf?.(s.tenant)||s.tenant);
        res.writeHead(204,{'Cache-Control':'no-store','X-Holeai-User':`${s.tenant}.${u.id}`,'X-Holeai-Name':encodeURIComponent(u.name||u.username),
          'X-Holeai-Username':u.username,'X-Holeai-Role':u.role,'X-Holeai-Title':u.title??'','X-Holeai-Money':seesMoney(u)?'1':'0',
          'X-Holeai-Modes':(u.role==='owner'?['chatting','marketing','generate','self']:u.modes).join(','),
          'X-Holeai-Workspace':s.tenant,'X-Holeai-Workspace-Name':encodeURIComponent(name)});res.end();return true;}
      // Not signed in: a page load goes to the HoleAI sign-in; the app's own data calls just get 401.
      const fetchMode=String(req.headers['sec-fetch-mode']??''),uri=String(req.headers['x-forwarded-uri']??'');
      if(fetchMode&&fetchMode!=='navigate'||uri.startsWith('/api/')){res.writeHead(401,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end('{"error":"Sign in to HoleAI"}');return true;}
      go(res,start);return true;
    }
    if(path==='/__holeai/logout'){
      const token=cookieOf(req,COOKIE);if(token)main.remove('self_session',digest(token));
      go(res,`https://${aiHost()}/`,`${COOKIE}=; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=0`);return true;
    }
    page(res,404,'Not found');return true;
  };
}
