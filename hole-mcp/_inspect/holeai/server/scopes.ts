// Employee Management's scopes (owner 2026-10-13: "add team member account to employee management, the scope there is accurate,
// always check"). The dashboard's Team page sets each employee's role and permission keys; this file is how the server holds them:
// every API route a member may call is mapped to the permission keys that open it, and a member opens only those (plus the basics
// every account needs). Keys, the AI connection, prompts, Live switches and the stop control stay the owner's whatever the scopes say.

/** The dashboard's permission keys, in its own groups (Messaging, Fans, Content, AI, Analytics, Team & agency, OnlyFans pages). */
export const PERMISSIONS=['messages.view','messages.send','fans.view','fans.manage','customs.manage','scripts.view','scripts.edit','mass.send','vault.view',
  'ai.view','ai.edit','dashboard.view','analytics.view','earnings.view','creators.manage','employees.manage','agency.settings','billing.manage',
  'notifications.view','queue.view','statistics.view','statements.view','bank.view','collections.view','home.view','newpost.view','profile.view',
  'ofsettings.view','releaseforms.view'] as const;
export type Permission=typeof PERMISSIONS[number];
export const TEAM_ROLES=['admin','manager','chatter'] as const;
export type TeamRole=typeof TEAM_ROLES[number];
/** The dashboard's role presets (its Gy table): admin = everything but billing; manager and chatter as listed there. */
export const ROLE_DEFAULTS:Record<TeamRole,Permission[]>={
  admin:PERMISSIONS.filter(p=>p!=='billing.manage'),
  manager:['messages.view','messages.send','fans.view','fans.manage','customs.manage','scripts.view','scripts.edit','mass.send','vault.view','ai.view','ai.edit',
    'dashboard.view','analytics.view','earnings.view','creators.manage','notifications.view','queue.view','statistics.view','statements.view','collections.view',
    'home.view','newpost.view','profile.view','releaseforms.view'],
  chatter:['messages.view','messages.send','notifications.view','vault.view'],
};
export const isPermission=(p:string):p is Permission=>(PERMISSIONS as readonly string[]).includes(p);

type How='r'|'w'|'*';
const S='(?:\\/|$)',C='[^/]+';
const rule=(re:string,how:How,perms:Permission[])=>({re:new RegExp(`^/api/${re}`),how,perms});
/** Route → the permission keys that open it (any one of them). First match wins. */
const RULES=[
  // Messaging: her inboxes (Stacked, Telegram), her AI chats, approving or writing a reply.
  rule(`stacked/c/${C}/(?:chats|dash/chats)${S}`,'r',['messages.view']),
  rule(`stacked/c/${C}/chats${S}`,'w',['messages.send']),
  rule(`telegram/chats/${C}/send$`,'w',['messages.send']),
  rule(`telegram/chats/${C}/fan$`,'w',['fans.manage']),
  rule(`telegram/mass$`,'w',['mass.send']),
  rule(`telegram/chats${S}`,'r',['messages.view']),
  rule(`telegram/dash/chats$`,'r',['messages.view']),
  rule(`telegram/(?:fan-center|dash/(?:spend|fan-sales))${S}`,'r',['fans.view']),
  rule(`telegram/dash/analytics-detail$`,'r',['analytics.view','dashboard.view']),
  rule(`conversations/${C}/nickname$`,'w',['fans.manage']),
  rule(`conversations/${C}/(?:facts|memory)${S}`,'r',['fans.view','messages.view']),
  rule(`conversations/${C}/(?:facts|memory)${S}`,'w',['fans.manage']),
  rule(`conversations${S}`,'r',['messages.view']),
  rule(`conversations${S}`,'w',['messages.send']),
  rule(`jobs/${C}/(?:approve|reject)$`,'w',['messages.send']),
  rule(`feedback$`,'r',['messages.view']),
  // Fans: Fan Center, lists, notes; custom requests.
  rule(`stacked/c/${C}/(?:fans|followers|fan-center|lists|dash/lists|dash/fan-sales|memberships)${S}`,'r',['fans.view','collections.view']),
  rule(`stacked/c/${C}/(?:fans|lists)${S}`,'w',['fans.manage']),
  rule(`creators/${C}/fans/${C}/note$`,'w',['fans.manage']),
  rule(`creators/${C}/(?:fans|lists)${S}`,'r',['fans.view']),
  rule(`outreach/quiet$`,'r',['fans.view']),
  rule(`creators/${C}/customs${S}`,'*',['customs.manage']),
  rule(`customs/${C}$`,'w',['customs.manage']),
  // Content: scripts, mass messages, vault, posts.
  rule(`creators/${C}/scripts$`,'r',['scripts.view','scripts.edit']),
  rule(`creators/${C}/scripts$`,'w',['scripts.edit']),
  rule(`stacked/c/${C}/(?:mass|dash/mass)${S}`,'*',['mass.send']),
  rule(`outreach/draft$`,'w',['mass.send']),
  rule(`stacked/c/${C}/(?:vault|dash/vault|dash/vault-lists)${S}`,'r',['vault.view']),
  rule(`stacked/c/${C}/vault/(?:sync|describe)$`,'w',['vault.view']),
  rule(`stacked/c/${C}/vault${S}`,'w',['creators.manage']),
  rule(`telegram/vault$`,'r',['vault.view']),
  rule(`telegram/vault-sync$`,'w',['vault.view']),
  rule(`telegram/vault/approve$`,'w',['ai.edit']),
  rule(`creators/${C}/catalog$`,'r',['vault.view','ai.view']),
  rule(`creators/${C}/catalog${S}`,'w',['ai.edit']),
  rule(`stacked/c/${C}/posts${S}`,'r',['newpost.view','home.view']),
  rule(`stacked/c/${C}/posts${S}`,'w',['newpost.view']),
  rule(`generate/assets/send-stacked$`,'w',['newpost.view','mass.send']),
  // AI settings: her persona, life, texting, voice lines, the AI's settings for her.
  rule(`creators/${C}/(?:config|life|today|texting|voice-candidates|voice-lines|facts/stats|aggro-effects|chats)${S}`,'r',['ai.view','ai.edit']),
  rule(`creators/${C}/(?:config|life|today|voice-candidates|voice-lines|chats|auto-qa)${S}`,'w',['ai.edit']),
  rule(`voice-moments$`,'r',['ai.view','ai.edit']),
  // Analytics and earnings.
  rule(`(?:analytics|stacked/analytics)$`,'r',['dashboard.view','analytics.view']),
  rule(`stacked/c/${C}/dash/analytics-detail$`,'r',['analytics.view','dashboard.view']),
  rule(`stacked/c/${C}/(?:insights|transactions|dash/spend)${S}`,'r',['earnings.view','statements.view','statistics.view','bank.view']),
  rule(`learning${S}`,'r',['analytics.view','earnings.view']),
  rule(`learning/(?:queue|cycle)${S}`,'w',['ai.edit']),
  rule(`creators/(?:photos|${C}/photo)$`,'r',[...PERMISSIONS]),
  rule(`creators/${C}/photo$`,'w',['creators.manage']),
  // Her page itself: promotions, tiers, links.
  rule(`stacked/c/${C}/(?:promotions|tiers|tracking-links|paid-links)${S}`,'*',['creators.manage']),
  // Team and agency.
  rule(`team${S}`,'*',['employees.manage']),
  rule(`(?:preferences|sensitive-words)${S}`,'*',['agency.settings']),
  rule(`notifications${S}`,'*',['notifications.view']),
  rule(`stacked/(?:outbox|payments)${S}`,'r',['earnings.view','statements.view']),
];
/** What every signed-in account may call, whatever its scopes: who it is, its own sign-in and keys, page lists and status. */
export const BASICS=/^\/api\/(?:me|health|auth\/(?:status|logout|verify|devices(?:\/[^/]+)?)|keys(?:\/[a-zA-Z0-9]+(?:\/test)?)?|creators|stacked\/accounts|stacked\/status|telegram\/status|generate\/destinations)$/;
/** The permission keys that open this route (any one of them); undefined: no member scope opens it. */
export function scopeFor(path:string,method:string):Permission[]|undefined{
  const write=!['GET','HEAD'].includes(method.toUpperCase());
  for(const r of RULES)if(r.re.test(path)&&(r.how==='*'||(r.how==='w')===write))return r.perms;
  return undefined;
}
/** The creator a route is about (her page in Stacked or her HoleAI settings), for members assigned to some creators only. */
export function creatorInPath(path:string){const id=/^\/api\/(?:creators|stacked\/c)\/([^/?]+)/.exec(path)?.[1];return id==='photos'?undefined:id;}
