export type Mode = 'free' | 'new_subs' | 'relationship_prep';
export type Engagement = 'warm' | 'neutral' | 'cold';
export type BrainIntent = 'greeting'|'casual'|'question'|'content_request'|'purchase_request'|'offer_question'|'decline'|'complaint'|'identity_question'|'service_request'|'correction'|'unknown';
export type OfferInterest = 'none'|'curious'|'ready'|'declined'|'unknown';
/** Conversation heat of a fan message: 0 normal, 1 flirty, 2 suggestive, 3 explicit. */
export type Heat = 0|1|2|3;
/** The moment of a chat one of her voice lines answers (Persona → Voice lines). The writer sees her lines for the moment it
 * is in as "fan says → she says" examples, so how she answers a compliment, a "wyd" or a haggle comes from her, not from rules. */
export type VoiceCategory = 'negotiate'|'her_questions'|'greeting'|'welcome_back'|'compliment'|'wyd'|'about_her'|'his_day'|'dry_fan'|'flirty'|'heated'|'explicit'|'drop'|'nudge'|'pout'|'after_buy'|'saying_no'|'goodnight'|'support';
/** Each moment: its name, when it comes up, the fan messages shown with her answers (Persona placeholders and prompt
 * examples), how hot it runs, and whether its lines are kept for that moment only (never general style examples). */
/** `pressure`: selling moments whose lines are written per Aggressiveness level (Relaxed · Balanced · Assertive · Max). */
export const VOICE_MOMENTS:Record<VoiceCategory,{label:string;hint:string;fan:string[];heat:Heat;only?:boolean;pressure?:boolean}>={
  her_questions:{label:'Questions she asks him',hint:'She asks him something to keep it going (she starts, no fan message)',fan:[],heat:0},
  greeting:{label:'Greeting',hint:'He just subscribed and says hi',fan:['hey 😊','hi gorgeous, just subscribed'],heat:0},
  his_day:{label:'His day',hint:'He tells her about his day',fan:['long day at work','just got back from the gym'],heat:0},
  wyd:{label:'What she is up to',hint:'He asks what she is doing',fan:['wyd?','what are u up to'],heat:0},
  about_her:{label:'About her',hint:'He asks about her life',fan:['tell me about u','what do u do'],heat:0},
  dry_fan:{label:'Dry fan',hint:'He only sends one-word replies',fan:['lol','k'],heat:0},
  compliment:{label:'Compliment',hint:'He calls her hot, cute or gorgeous',fan:['ur so hot','damn ur gorgeous'],heat:1},
  flirty:{label:'Flirty',hint:'He flirts, light and sweet',fan:['u make me smile','cant stop thinking about u'],heat:1},
  drop:{label:'Sending a PPV',hint:'She sends him a locked PPV: her caption',fan:['show me something','i wanna see more'],heat:2,only:true,pressure:true},
  negotiate:{label:'Negotiating',hint:'He pushes back on the price, or names his own',fan:['thats too much 😩','can u do $10?'],heat:1,only:true,pressure:true},
  nudge:{label:'Nudge',hint:'Her PPV is waiting and he has not opened it',fan:['haha ur cute','what else u been up to'],heat:1,only:true,pressure:true},
  pout:{label:'Pout',hint:'He ignores her or says not now',fan:['nah not today','maybe later'],heat:1,only:true,pressure:true},
  after_buy:{label:'After he buys',hint:'He just unlocked her PPV',fan:['omg that was so hot','wow'],heat:1,only:true},
  heated:{label:'Heated',hint:'Things get spicy',fan:['what are u wearing 😏','u look so good in that'],heat:2},
  explicit:{label:'Explicit',hint:'He is sexting her',fan:['i want u so bad','tell me what u would do'],heat:3},
  welcome_back:{label:'Welcome back',hint:'He comes back after hours or days',fan:['hey im back','missed me?'],heat:0,only:true},
  saying_no:{label:'Saying no',hint:'He haggles, wants her snap or wants to meet',fan:['can u do it for $5?','add me on snap','lets meet up'],heat:0,only:true,pressure:true},
  goodnight:{label:'Goodnight',hint:'He is going to bed',fan:['gotta sleep gn','talk tmrw'],heat:0,only:true},
  support:{label:'He is down',hint:'He is stressed or sad',fan:['rough day honestly','i lost my job today'],heat:0,only:true},
};
/**
 * What to write under each moment, for whoever fills in Voice lines (owner 2026-10-12: "provide instructions next to the voice line
 * so they know what to fill in"). The examples are generic samples written for this page, never a creator's own lines.
 */
export const VOICE_GUIDE:Record<VoiceCategory,{write:string;examples:string[]}>={
  her_questions:{write:'Questions she asks to get him talking about himself (his day, his work, what he is into). Short and curious, one per line.',examples:['so what do u do when ur not on here 👀','wait where are u from?']},
  greeting:{write:'How she says hi to a new subscriber: short, warm, a little playful, with one easy question. No names, no welcome speech.',examples:['heyyy u 😊 what brought u my way?','hiii cutie, hows ur night going?']},
  his_day:{write:'Her reply when he tells her about his day: react like she cares, maybe ask one thing about it.',examples:['omg long day?? did u at least eat something','gym again? ok i see u 😏']},
  wyd:{write:'What she says when he asks what she is up to: one small real thing about her right now.',examples:['just got out the shower lol wbu','lying in bed bored tbh… entertain me?']},
  about_her:{write:'How she talks about herself: one true little detail, then turn it back to him.',examples:['im in school so im always tired lol, what do u do?','honestly im such a homebody… r u?']},
  dry_fan:{write:'When he only sends "lol" or "k": tease him a little to get more out of him, never chase.',examples:['lol thats it? 😂','ur so mysterious huh']},
  compliment:{write:'When he calls her hot or cute: a short playful reaction, a bit cocky or a bit shy.',examples:['stoppp ur making me blush 🙈','i know 😏 but tell me more']},
  flirty:{write:'When he flirts lightly: flirt back one step bolder, playful.',examples:['careful i might get used to this 😏','u always this sweet or just with me?']},
  drop:{write:'Her caption when she sends a locked PPV: about him and the moment, a tease of what is inside. Never "sent u a peek" or "made this for u".',examples:['u got me thinking about u all day… this is what happened 😈','this one gets a lil naughty, dont say i didnt warn u 🙈']},
  negotiate:{write:'When he says it is too much or names his own price: stay playful, hold her value, maybe a small deal.',examples:['ur lucky ur cute… ill do 15 just for u','babe its worth every penny trust me 😏']},
  nudge:{write:'Reminding him about the PPV he has not opened: playful, never pushy.',examples:['did u even open it yet 👀','still waiting on ur reaction…']},
  pout:{write:'When he ignores her or says not now: a playful pout, never a guilt trip.',examples:['hmph ok ur loss 😝','fine ill just keep it to myself then']},
  after_buy:{write:'Right after he unlocks: an excited reaction to him opening it, ask what he thinks. Never "thank u for unlocking".',examples:['omg u opened it 🙈 be honest','sooo… did u like it?']},
  heated:{write:'When things get spicy: match his energy, suggestive, take the lead a little.',examples:['mm u have no idea what ur doing to me rn','keep talking like that and see what happens 😈']},
  explicit:{write:'When he is sexting: sext back in her own words, as explicit as she really goes.',examples:['tell me exactly what ud do to me first','ur making it really hard to behave rn 💦']},
  welcome_back:{write:'When he comes back after hours or days: happy to see him, tease him for disappearing.',examples:['look whos back 👀 i missed u','where did u go?? i was bored without u']},
  saying_no:{write:'When he asks for something she will not do (meet up, her snap, free content, a price too low): a sweet but clear no that keeps the vibe.',examples:['haha nice try 😂 im all yours right here tho','i dont do that babe but trust me this is better']},
  goodnight:{write:'When he is going to sleep: a warm, a little flirty send-off.',examples:['gn babe dream about me 😘','aww ok sleep well… talk tmrw?']},
  support:{write:'When he is sad or stressed: warm and kind first, no flirting, no selling.',examples:['aw im sorry babe, wanna talk about it?','that sounds rough… im here ok?']},
};
export const VOICE_CATEGORIES=Object.keys(VOICE_MOMENTS) as VoiceCategory[];
/** The dashboard's Aggressiveness bands (Selling): her selling lines are written per band. */
export type VoiceLevel='relaxed'|'balanced'|'assertive'|'max';
export const VOICE_LEVELS:{id:VoiceLevel;label:string}[]=[{id:'relaxed',label:'Relaxed'},{id:'balanced',label:'Balanced'},{id:'assertive',label:'Assertive'},{id:'max',label:'Max'}];
/** Same cut-offs as the dashboard's word next to the dial: under 1.25 Relaxed, under 1.75 Balanced, under 2.25 Assertive, then Max. */
export const voiceLevelOf=(aggroMult=1):VoiceLevel=>aggroMult<1.25?'relaxed':aggroMult<1.75?'balanced':aggroMult<2.25?'assertive':'max';
/** The funnel stages her moments belong to, in the order a chat goes through them (the Persona editor's funnel bar). */
export const VOICE_STAGES:{id:string;label:string;moments:VoiceCategory[]}[]=[
  {id:'rapport',label:'Rapport',moments:['greeting','his_day','wyd','about_her','dry_fan','her_questions']},
  {id:'tease',label:'Tease',moments:['compliment','flirty']},
  {id:'ppv',label:'PPV',moments:['drop']},
  {id:'waiting',label:'Waiting',moments:['nudge','negotiate','pout']},
  {id:'after',label:'After he buys',moments:['after_buy']},
  {id:'heated',label:'Heated',moments:['heated','explicit']},
  {id:'anytime',label:'Anytime',moments:['welcome_back','saying_no','goodnight','support']},
];
/** Labels from before the moments (2026-10-11), read as their new moment; small talk is sorted by the line itself. */
export const LEGACY_VOICE:Record<string,VoiceCategory|'sort'>={small_talk:'sort',pouting:'pout'};
export type ServiceType = 'videocalls'|'phonecalls'|'customVideos'|'customPhotos';
export const SERVICE_TYPES:ServiceType[] = ['videocalls','phonecalls','customVideos','customPhotos'];
export type Vulnerability = 'none'|'financial'|'distress'|'intoxication';
/** What the writer performs this turn; chosen by the policy, never by a model. */
export type Beat = 'warm_up'|'build'|'drop'|'negotiate'|'tease_unlock'|'payoff'|'cooldown'|'aftercare'|'support'|'reassure'|'service'|'handoff'|'checkin'|'objection';
/** A heads-up for the team; the AI keeps the conversation (only refunds, chargebacks and safety stops take it over). */
export interface TeamNotice {type:'complaint'|'service'|'custom_request'|'refund'|'safety'|'reply_review'|'whale'|'payment'|'spam';reason:string;serviceType?:string;ratePerMin?:number;}
export interface BrainOutput {
  intent:BrainIntent; engagement:Engagement; offerInterest:OfferInterest; certainty:'clear'|'uncertain';
  heat:Heat; serviceType:ServiceType|'none'|'unknown'; vulnerability:Vulnerability; hardLimit:boolean;
  requestedContent:{terms:string[];mediaType:'photo'|'video'|'any'};
  humanReview:'none'|'service'|'safety'|'complaint';
  evidence:{messageId:string;quote:string}[];
  writingBrief:{focus:string;questionToAddress:string;avoid:string[]};
  memorySuggestions:{key:string;value:string;sourceMessageIds:string[]}[];
  /** The human layer (server/brain.ts): optional so hand-built readings in tests and older rows still type-check. */
  mood?:'neutral'|'good'|'excited'|'tired'|'stressed'|'down'|'bored';
  points?:{messageId:string;text:string;kind:'question'|'news'|'feeling'|'detail'|'flirt'|'photo'|'other'}[];
  details?:string[];unclear?:boolean;
  lifeEvents?:{messageId:string;what:string;when:string}[];
  /** Haggling on the price of a paid offer (owner 2026-10-12): he names his own price, asks for a deal, or only complains. */
  haggle?:'none'|'complaint'|'asks_deal'|'names_price';
  /** The scene: the recent chat read like a person would (server/brain.ts). */
  scene?:{act?:'none'|'flirting'|'kissing'|'touching'|'undressing'|'oral'|'sex'|'finish';topic:string;herMood:'neutral'|'playful'|'sweet'|'flirty'|'tired'|'low'|'annoyed'|'excited';tone:'casual'|'playful'|'flirty'|'heated'|'caring'|'serious'|'awkward';
    hisNeed:'chat'|'vent'|'flirt'|'attention'|'reassure'|'buy'|'bored'|'leaving';openThreads:string[];avoid:string};
}
export interface BrainEvaluation {output:BrainOutput;messageId:string;source:'model'|'replay';model:string;provider?:string;at:number;includedMessageIds:string[];}
export interface ModelCall {role:'brain'|'replier'|'voice_check'|'guard_check';model:string;provider?:string;attempts:number;inputTokens:number;outputTokens:number;cost:number;costStatus:'reserved'|'reported'|'estimated'|'unknown';startedAt:number;finishedAt?:number;error?:string;
  /** One entry per HTTP attempt (OPUS-025): a provider-rejected attempt (429/502/503) costs nothing; a dropped connection keeps its reservation. */
  log?:{at:number;outcome:string;cost:number}[];}
export interface BrainConfig {enabled:boolean;model:string;providerOnly:string[];inputPrice:number;outputPrice:number;}
export const STAGE_LABELS:Record<string,string>={rapport:'Rapport',tease:'Tease',offer:'PPV offer',offer_ready:'Ready for an offer',selling:'Selling',heated:'Heated',quiet:'Quiet',awaiting_unlock:'Awaiting unlock',backoff:'Backing off',chat:'Chat step',paused:'Paused',handoff:'Human handoff',outside_mode:'Outside AI mode',service:'Custom request'};
export type PacingKey = 'rapportTurns' | 'firstPpvFloor' | 'hotTurns' | 'coldThreshold';
export interface AIConfig {
  creatorName?: string; bio?: string; systemPrompt?: string; personaTone?: string;
  voiceExamples?: string[];
  /** Stacked AI voice notes: off (default), a thank-you right after a purchase, or that and now and then in a sweet moment. */
  voiceNotes?: 'off'|'after_purchase'|'sometimes';
  /** Remember plain facts a fan states (name, age, job, city, pets, favourites) without review; on unless false. */
  autoRememberBasics?: boolean;
  /** Persona → Her facts: fixed facts about her (age, studies, hobbies, music, games, shows, food, pets, personality, never). */
  creatorInfo?: Record<string,string>;
  /** Stacked: describe photos fans send (explicit included) so she can react; on unless false. The image goes to the model provider. */
  understandFanMedia?: boolean;
  /** Reply language: always English (default) or the language he writes in. */
  replyLanguage?: 'english'|'match';
  /** Meet-up asks: she plays along without a yes or a no, "earn my trust first" (default, owner rule), or a person takes over. */
  meetupHandling?: 'tease'|'handoff';
  /** Persona → Voice lines: the moment each line answers, keyed by the line's text (lines without one are matched by heat). */
  voiceCategories?: Record<string,VoiceCategory>;
  /**
   * Selling → Negotiation. While a PPV waits and he pushes back on the price, she asks his price or gives one deal (never
   * below the lowest price or past the biggest discount); when he lets one go, a milder, cheaper item. Buyers pay full price
   * unless `forBuyers`. Money trouble is never haggling: those chats get no selling at all.
   */
  negotiation?: {enabled?:boolean;maxDiscountPct?:number;floorUsd?:number;downsell?:boolean;forBuyers?:boolean};
  /** Selling → Not buying (owner 2026-10-11; server/director.ts salesTries): more tries after a PPV he let go, by who he is, and the
   *  messages she still chats past them before she wraps up and goes quiet for the session (a GFE fan: gfeFreeChat). */
  notBuying?: {tries?:Partial<Record<SpendTier,number>>;freeChat?:Partial<Record<SpendTier,number>>;gfeFreeChat?:number};
  /** Persona → Voice check (on by default): a second, cheaper model checks each reply sounds like her lines (about +10% model cost). */
  voiceCheck?: boolean;
  /** Vault → Describe new items automatically (on by default): new Stacked vault items get a vision description after each sync and poll. */
  vaultAutoDescribe?: boolean;
  /** Selling → Big spenders start higher (on by default): the PPV ladder starts at the highest step priced at or below a tenth of what he has spent on her page (never the top step). */
  spendAnchor?: boolean;
  /** Persona → Voice lines on the selling moments: the Aggressiveness level a line is written for; untagged lines fit any level. */
  voiceLevels?: Record<string,VoiceLevel>;
  nudity?: 'nude'|'non_nude'; restrictions?: Record<string,boolean>;
  rates?: {customVideoPerMin?:number;videocallPerMin?:number}; fetishes?:string[];
  aggroMult?:number; engineMode?:'gfe'|'bigpage'; pageRole?:''|'free'|'vip';
  vipPage?:{handle?:string;subPriceUsd?:number}; chatStyle?:Mode; relationshipPrepTurns?:number;
  pacing?:Partial<Record<PacingKey,number|null>>; funnelSteps?:{kind:'ppv'|'chat';priceUsd?:number}[];
  replySpeed?:'natural'|'quick'|'instant'; quietHours?:{start?:number;end?:number;tzOffset?:number};
  locationMode?:'hide'|'share'|'match'; location?:string; massEnabled?:boolean; nudgeEnabled?:boolean|null;
  vaultAutoSelect?:boolean; humanChatters?:boolean; aiPaused?:boolean;
  /** Telegram (owner 2026-10-13): in her Telegram chats the AI sells from her approved DropFans vault items (her scripts use Stacked media). */
  telegramAutoSelect?:boolean;
  listOverrides?:Record<string,{chatStyle?:Mode;aggroMult?:number}>;
  /** Fan lists (id or name) → the Director's tier or style, when a list's name does not say it ("Whales", "GFE" are read by name). */
  listTypes?:Record<string,SpendTier|ChatStyle>;
  /** Persona → Her life: her time zone (IANA, e.g. "America/New_York"); her day, schedule and local time follow it. */
  timezone?:string;
  /** Her time zone offset from the dashboard (Chat behavior → time zone), kept when quiet hours are switched off. */
  herTzOffset?:number;
  /** Persona → Her facts → More facts: free facts about her beyond the fields (the team adds them, or promotes one she said). */
  moreFacts?:{id:string;text:string}[];
  /**
   * Persona → Texting (server/texting.ts): typos (off, rare: about one reply in 15, like her: her measured rate), the longest
   * wait when her schedule says she is busy (minutes, 0 = never), and a "u there?" after this many minutes of silence after
   * she asked him something (unset = off).
   */
  texting?:{typos?:'off'|'rare'|'like_her';busyMaxMinutes?:number;pingMinutes?:number|null;
    /** Second thoughts: now and then she adds a bubble to her reply a few seconds later, before he answers. "like_her" (the
     *  default) is her own rate; "rarely" about half of it, "chatty" about 1.6×; "off" (or false) never. */
    secondThoughts?:boolean|'off'|'rarely'|'like_her'|'chatty'};
  /**
   * Selling → Whales and hand-off (server/director.ts whalesOf). A whale has spent more than `spendUsd` (default $200), or
   * (with `fast` on) is a likely whale: he bought `fastBuys` PPVs at full price within `fastHours`, each opened within
   * `fastMinutes` of being sent, and never haggled. With Human chatters on, he is handed to a chatter once he has spent
   * `handoffUsd` (unset: never), and with `handoffFast` as soon as he is a likely whale. Outside `chatterHours` the AI keeps
   * him and the hand-off waits (no hours: chatters are always on).
   */
  whales?:{spendUsd?:number;fast?:boolean;fastBuys?:number;fastHours?:number;fastMinutes?:number;handoffUsd?:number|null;handoffFast?:boolean;chatterHours?:{start?:number;end?:number;tzOffset?:number}|null};
  contentMode?:'adult'|'general'; [key:string]:unknown;
}
export interface Creator {id:string;name:string;platform:string;config:AIConfig;revision:number;}
/** Catalog overlay keyed by the platform asset id. `heat` (0–3) is operator-rated; unrated media match any conversation heat. */
export interface Media {
  /** Vault → Life photo: an everyday photo she shares free when it fits her day; never sold (server/rules.ts approved). */
  life?:boolean;
  id:string;name?:string;type?:string;thumb?:string;tags?:string[];approved?:boolean;offerType?:string;description?:string;heat?:number;platform?:'stacked'|'dropfans';placeholder?:boolean;
  /** Vault → Describe with AI: when the vision model last could not read it (automatic runs wait a day before trying again). */
  describeFailedAt?:number;
  /** Vault → Describe with AI, read with the description (owner 2026-10-11): what she wears, where, what she does and the
   *  mood, plus 2–3 teasers that hint without revealing. Her drop captions, nudges and thank-yous are written from them;
   *  items described before them have only `description`. */
  facts?:{outfit?:string;setting?:string;action?:string;mood?:string};hooks?:string[];
  /** Vault → Free teaser (owner 2026-10-11): she may give it away to open the selling, never sells it. It always leads to PPVs:
   *  `leadsTo` are the paid items from the same shoot the team confirmed (shared/pairs.ts suggests them); without any it is never sent. */
  free?:boolean;leadsTo?:string[];}
export interface Template {id:string;name:string;aiMode:boolean;message:string;price:number;media:Media[];followUps:string[];creatorTags:string[];
  /** Script Center Free toggle (owner 2026-10-12): true or (older steps) unset with no price = free; false with no price = her Funnel steps price it for each fan (server/rules.ts pricedScripts). */
  free?:boolean;
  /** Set while a reply is planned: her Funnel steps priced this step for him (server/rules.ts pricedScripts). */
  autoPriced?:boolean;}
/** A free script step: no price of its own and not left to her Funnel steps. */
export const freeStep=(t:Pick<Template,'price'|'free'>)=>!(t.price>0)&&t.free!==false;
export interface Script {id:string;accountId:string;name:string;description:string;active:boolean;aiMode:boolean;manualMode:boolean;templates:Template[];rules:{timeWindow:{enabled:boolean;presets:string[]};customDelays:{enabled:boolean;seconds:number};fanLists:string[]};}
export interface Fan {name:string;nickname:string;lists:string[];timezone:string;ageStatus:'unknown'|'verified_adult'|'underage';consent:'unknown'|'granted'|'withdrawn';newSubscriber:boolean;
  /** A paying subscriber (Stacked member status active or expiring); false for a free follower; unknown counts as a subscriber. Her
   *  Stacked system lists match on it: All Members is every subscriber, Following Only every free follower (flag 56). */
  subscriber?:boolean;
  /** Fan Center team note: anything the next chatter should know; the writer uses it too. */
  note?:string;
  /** Names of his fan lists (Stacked), for the Director; and the lists HoleAI itself added him to, per dimension. */
  listNames?:string[];autoLists?:{tier?:string;style?:string};
  /** When the Director could not write his list (Dashboard actions off): what it would add him to. */
  listSuggestion?:string;
  /** What he has spent on her page in total (Stacked), for Selling → Big spenders start higher; when it was last read. */
  spentUsd?:number;spentCheckedAt?:number;}
/**
 * Script position. `done` and `pendingTemplateId` are keyed by template id, so reordering, inserting or deleting
 * templates never shifts a fan. `index` is kept as the display position of the next template (and as the legacy
 * cursor for rows written before template ids were stored).
 */
export interface ScriptProgress {index:number;lastSentAt:number;pendingPaid:boolean;templateId?:string;pendingTemplateId?:string;done?:string[];
  /** Owner rule 2026-10-11: when the script stalled for him (he was gone 8+ active hours mid-script). Nothing more is sent from
   * it, its unsent media are sold as vault drops, the next script rotates in; a late unlock counts as a sale but never resumes it.
   * A step he let go while he stayed is only passed (added to `done`): the script carries on with its next step. */
  endedAt?:number;}
/** One paid offer sent to a fan. Purchases are confirmed only by payment events, never by chat text. */
export interface OfferRecord {
  id:string; messageId:string; source:'script'|'ladder'|'requested'|'mass'; scriptId?:string; templateId?:string; ladderIndex?:number;
  mediaIds:string[]; price:number; status:'sent'|'unlocked'|'unpurchased'|'declined'; sessionId:string; sentAt:number;
  heatedTurns:number; resolvedAt?:number;
  /** His message count when it was let go (unpurchased or declined); a deal that took its place marks it `replaced` (one no-sale). */
  resolvedTurn?:number; replaced?:boolean; externalId?:string; unitAmountGross?:number; currency?:string;
  /** Negotiation: the price before any deal, how many deals were made on it, whether she asked his price, and how this offer came. */
  listPrice?:number; round?:number; askedPrice?:boolean; deal?:'negotiation'|'downsell';
  /** Haggling on it (owner flow 2026-10-12): he complained about its price, her playful holds on it so far, and the number he named. */
  haggled?:boolean; holds?:number; hisPrice?:number;
  /** His message count at her last playful hold: the let-go clock restarts there, so he never loses her deal mid-holds. */
  heldTurn?:number;
}
/** The Director's two reads of a fan (docs/CHATTING-FRAMEWORK.md): what he spends, and how he chats. A GFE fan can be a whale. */
export type SpendTier='new'|'timewaster'|'regular'|'whale';
export type ChatStyle='neutral'|'gfe'|'transactional';
/** The Director's running read of how he behaves; the session counters (flirts, her flirt tests) reset each session. */
export interface FanProfile {msgs:number;words:number;contentAsks:number;freebieAsks:number;shares:number;romantic:number;asksHer:number;flirts:number;sessionFlirts:number;sessionId?:string;probes:number;lastProbeTurn?:number;callbacks:string[];
  /** Times he pushed back on a price ("too much", "do $10?"): a fan who haggles is never a fast spender. */
  haggles?:number;
  /** The Director's conversation memory (server/talk.ts): the thread she is on, topics used (the "right now" ones reset each
   * session), her last moves, the kind of the last topic. */
  thread?:{id:string;depth:number};topics?:string[];moves?:string[];lastTopicKind?:string;}
export interface FunnelState {
  /** The Director's read of him (server/director.ts). */
  fanProfile?:FanProfile;
  /** Selling → Whales: when he was handed to a chatter (never again after a chatter hands him back), and when the team was told a hand-off waits for chatter hours. */
  handedOffAt?:number;whaleNoticeAt?:number;
  /** The session she last shared a photo from her life in (at most one a session). */
  lifePhotoSession?:string;
  /** Turn of her last AI voice note (Stacked), so two never come close together. */
  lastVoiceTurn?:number;
  turns:number;hot:number;cold:number;ladderIndex:number;firstOfferSent:boolean;lastOfferTurn:number;purchases:number;stage:string;
  lastEngagement?:Engagement|'unknown';pendingOfferId?:string;seenMediaIds:string[];progress:Record<string,ScriptProgress>;
  interestTurns?:number;lastOfferInterest?:OfferInterest;brainMessageId?:string;brain?:BrainOutput;lastFanAt?:number;signalMode?:'two_layer';
  // V3 ledger fields (optional so older rows load; see server/ledger.ts normalizeState).
  offers?:OfferRecord[]; heat?:number; sessionHeat?:number; heatedSinceResolve?:number; unanswered?:number; aiMessages?:number;
  /** Someone on her side wrote since his last message (her reply, a person, a mass message, synced history): his next message starts a new turn. */
  replied?:boolean;
  sessionId?:string; sessionNumber?:number; declinedSession?:string; unpurchasedSession?:string; vipMentionSession?:string;
  /** He would not buy past the Director's cap: she wrapped up this session and stays quiet until an unlock or his next session. */
  windDownSession?:string;
  /** Sessions in a row that ended with a PPV let go and nothing bought (a cold whale goes to a chatter at 2, a time waster gets
   *  mass messages only at 3); a purchase resets it. Also his message count when this session began. */
  noBuySessions?:number; sessionTurn0?:number;
  /** Tips he sent (a tip counts as buying: it resets the not-buying count and the quiet stretch). */
  tipUsd?:number; lastTipAt?:number;
  /** He said a payment or a PPV is not working this session: no selling until it is sorted (a purchase, or his next session). */
  paymentIssueSession?:string;
  /** What he is into (owner 2026-10-11, "fits him"): words from what he asked to see and what he unlocked, latest first. */
  taste?:string[];
  /** The free teaser that opened the selling: what it was, his message count then, and the PPVs it leads to. */
  freebie?:{mediaId?:string;turn:number;leadsTo:string[];scriptId?:string};
  /** Rude messages this session (insults, not dirty talk): a boundary first, then quiet for the session. */
  abuse?:{session:string;count:number};
  vulnerability?:Vulnerability; vulnerableSession?:string; lastUnlockAt?:number; lastUnlockSession?:string; payoffDue?:boolean;
}
/** Link to the live platform thread; absent for local test conversations. */
/** Where a live chat lives. Telegram reuses the same fields (channelUrl tg:<chat id>, creatorUserId her Telegram user id) plus its chat and Business connection. */
export interface PlatformLink {kind:'stacked'|'telegram';creatorUserId:string;channelUrl:string;fanUserId:string;
  /** His @username on the platform (Telegram), when he has one. */
  fanUsername?:string;lastMessageId?:number;linkedAt:number;chatId?:number;businessConnectionId?:string;}
export interface Conversation {id:string;creatorId:string;fan:Fan;state:FunnelState;revision:number;controlEpoch:number;mode:'review'|'auto';paused:boolean;takeover:boolean;updatedAt:number;platform?:PlatformLink;
  /** A Playground test chat: replies come at once and, with placeholders on, placeholder PPVs can be sold (never sent anywhere). */
  playground?:{placeholders:boolean;
    /** Test settings for this Playground chat only (aggressiveness, pacing, ladder…), over her page settings; real fans never see them. */
    config?:Partial<AIConfig>;
    /** An auto fan playing this chat (server/auto-qa.ts). */
    auto?:AutoFan};}
/** A sim fan playing a Playground chat (server/auto-qa.ts, owner 2026-10-12): to a checkpoint for the owner to take over (her free
 *  pic out, her first PPV waiting, after his first unlock), or a rapport run of so many messages for the owner to watch and flag. */
export interface AutoFan {persona:string;until:'turns'|'free_pic'|'first_ppv'|'first_unlock';turns:number;
  status:'playing'|'ready'|'done'|'stopped'|'failed';
  /** His turns sent, and every message he posted (a burst is one turn, several messages): more fan messages than posted = the owner wrote. */
  sent:number;posted:number;
  /** When he writes next; the rest of his burst, each at its time. */
  nextAt?:number;queue?:{text:string;at:number}[];
  /** The PPV he unlocked (first_unlock) and his turn count then. */
  bought?:string;boughtAt?:number;
  /** Model misses in a row (retried; three end the run). */
  misses?:number;
  /** His scripted lines at her waiting PPV used so far (server/auto-qa.ts atPpv). */
  scripted?:number;
  note?:string}
export interface Offer {price:number;media:Media[];scriptId?:string;templateId?:string;stepIndex?:number;ladderIndex?:number;origin?:'requested_content'|'negotiation'|'downsell'|'mass'|'life'|'freebie';reoffer?:boolean;
  /** A deal: the number he named while haggling (her final price can be it, never under her lowest). */
  hisPrice?:number;
  /** The PPV a free teaser led to: the teaser's name, so the caption ties back to it ("remember that red dress…"). */
  pairOf?:string;
  /** He unlocked this just before (name: what it shows): the caption picks up from it, what comes next (owner 2026-10-11). */
  afterBuy?:string;
  /** A negotiated deal replaces the PPV he was waiting on (its message id); the price before the deal. */
  replaces?:string;listPrice?:number;}
export interface Message {id:string;conversationId:string;role:'fan'|'ai'|'human';content:string;at:number;status:string;eventId?:string;offer?:Offer;jobId?:string;engagement?:Engagement|'auto';resolvedEngagement?:Engagement;signalApplied?:boolean;signalSource?:string;brain?:BrainEvaluation;pendingBrain?:BrainEvaluation;sequence?:number;platformMessageId?:string;platformStatus?:'dry_run'|'sending'|'sent'|'failed'|'cancelled';}
export interface MemoryFact {
  /** A dated event in his life ("new job", due on that day): the Director asks about it once it has happened. */
  kind?:'event'|'joke';dueOn?:string;
  /** Sensitive (health, money, family trouble, sexual details): she brings it up only if he does. */
  care?:boolean;
  id:string;conversationId:string;key:string;value:string;sourceMessageIds:string[];provenance:'operator'|'model_suggestion'|'auto_basic';accepted:boolean;updatedAt:number;}
export interface ProspectState {phase:'rapport'|'tease'|'selling';stage:string;label:string;engagement:Engagement|'unknown';firstOfferSent:boolean;pendingUnlock:boolean;confirmedPurchases:number;thresholds:{rapportTurns:number;firstPpvFloor:number;hotTurns:number;coldThreshold:number};remaining:{teaseTurns:number;firstOfferMessages:number;heatedTurns:number;coldTurnsBeforeBackoff:number};position?:{source:'script'|'ladder';name:string;step:number;total:number;completed:boolean};nextAction:'chat'|'offer'|'wait_for_unlock'|'backoff'|'handoff'|'paused';heat?:number;heatCeiling?:number;beat?:Beat;session?:string;}
export interface ServiceRequest {type:ServiceType|'unknown';ratePerMin?:number;}
export interface Decision {
  /** Stacked only: this reply goes out as an AI voice note in her voice (voice notes setting). */
  voiceNote?:boolean;
  /** A "miss you" check-in after he went quiet (Automation → follow-ups): no selling, no attachment. */
  checkIn?:boolean;
  /** A "u there?" nudge a few minutes after her question went unanswered (Persona → Texting). */
  ping?:boolean;
  /** A second thought (the Director, after her reply): one more bubble adding to what she just said, before he answers. */
  addon?:boolean;
  /** Her second thought as she wrote it with her reply; sent ~10 s later after the checks, never rewritten. */
  addonText?:string;
  /** He asked her to wait (his words): this check-in is her checking back once that time is up ("u back?"). */
  checkBack?:string;
  /** He promised to buy on this day (his words): she checks back about the set still waiting for him; never re-sent. */
  promised?:string;
  /** He asked to meet in person: she plays along without a yes or a no; no offer this turn. */
  meetupAsk?:boolean;
  stage:string;reasons:string[];funnel?:ProspectState;script?:Script;template?:Template;offer?:Offer;handoff?:string;followup?:boolean;
  followupTexts?:string[];followupIndex?:number;ladderChatIndex?:number;displacedScriptId?:string;
  /** No AI reply and no human handoff (for example an existing subscriber outside New-sub only mode with chatters off). */
  blocked?:string;
  /** A whale hand-off is due but it is outside chatter hours: the AI keeps him; the team is told once (server/engine.ts). */
  whaleWaiting?:string;
  beat?:Beat; heatCeiling?:number; vipMention?:string; serviceUnavailable?:ServiceType; serviceRequest?:ServiceRequest; notify?:TeamNotice;
  /** The paid step the policy would drop next once the pacing gate opens; the writer builds the scene toward it. Never an offer. */
  upcoming?:{stepName?:string;caption?:string;media:Media[]};
  /** Every script step and (with vault auto-select) every ladder step or approved item is used up for this fan: nothing may be promised. */
  nothingLeft?:boolean;
  /** Negotiation this message: ask his price, a deal (attached at its price), accepting his price, a firm no, or a cheaper version after he let one go. */
  negotiation?:{kind:'ask'|'hold'|'deal'|'accept'|'firm'|'downsell';price?:number;listPrice?:number;offered?:number;final?:boolean;
    /** hold: her playful holds on this PPV so far (this one included) and how many before she gives in; round 1 = holding her deal. */
    holds?:number;of?:number;round?:number;
    /** Her final price after he let her deal sit (not a reply to a push). */
    ignored?:boolean};
  /** Sales pressure: whether this message pushes toward the sale (nudge, steer, or hint at more); set by the policy from the dial. */
  push?:boolean;
  /** Not buying right now (server/director.ts salesTries): PPVs he let go since his last buy this session, the Director's cap of
   *  tries, and whether selling stopped for the session. */
  notBuying?:{letGo:number;cap:number;stopped:boolean;why:string;tier:SpendTier;style:ChatStyle};
  /** Her wrap-up after he would not buy past the cap; once delivered she stays quiet for the session. */
  windDown?:boolean;
  /** Her thank-you right after he unlocked a PPV or tipped (owner 2026-10-11), sent even when he is not chatting; `tip` is the amount. */
  thanks?:{tip?:number};
  /** The free teaser that opens the selling (owner 2026-10-11): a script's free first step or a vault Free item; `leadsTo` are its
   *  paired PPVs (a script's own steps follow by themselves). */
  freebie?:{leadsTo:string[];scriptId?:string};
  /** Between her freebie and its PPV: what she showed him, so she builds up around it toward what comes next. */
  buildFrom?:string;
  /** Situations on his words (owner 2026-10-11, server/scenarios.ts): a payment or PPV not working, an ask for something free or
   *  for proof, unhappy with what he just bought, rude to her. Each has its own guide for the writer. */
  scenario?:'payment'|'freebie'|'remorse'|'boundary';
}
export interface ModelResponseDiagnostics {finishReason:string;contentType:'text'|'text_parts'|'missing';format:'unread'|'reply_json'|'normalized_json';recognizedFields:string[];problem?:'refusal'|'truncated'|'empty'|'invalid_json'|'invalid_shape'|'missing_reply';}
/** What can be wrong with a reply, for a one-tap flag in the Playground (owner QA). */
export const QA_FLAG_TAGS=['Unnatural','Off topic','Too long','Too pushy','Too early to sell','Missed a sale','Not her voice','Repeats herself','Ignored what he said','Wrong facts','Other'] as const;
/** What one of her replies was meant to do (his turn, the funnel stage, the Director's move), for the hover card on her replies. */
export interface ReplyInfo {jobId:string;turn:number;stage:string;step?:string;beat?:string;move?:string;offer?:string;read?:string;why?:string}
/** Owner QA on one of her replies (👍 Like / 🚩 Flag), with a snapshot of what was behind it (server/qa-feedback.ts). */
export interface QaFeedback {
  id:string;conversationId:string;creatorId:string;jobId:string;kind:'like'|'flag';tags:string[];note?:string;
  /** A Playground test chat or a real fan's chat (a flag on a real fan's reply is the owner's OK to read that chat to fix it). */
  source?:'playground'|'live';
  /** What the owner would have sent instead. */
  better?:string;at:number;
  snapshot:{turn:number;bubbles:string[];offer?:{price:number;origin?:string;items:string[]};stage?:string;beat?:string;move?:string;tactic?:string;
    brain?:{intent?:string;heat?:number;engagement?:string;offerInterest?:string;mood?:string};reasons:string[];
    chat:{role:'fan'|'her';text:string}[];settings:{aggro?:number;pacing?:unknown}};
}
export interface Job {/** The moment her reply was written for (Persona voice lines), shown in the Why panel. */
  voiceMoment?:VoiceCategory;
  /** He may still be typing (owner QA 2026-10-12): she starts writing at startAt, once he has been quiet a moment (server/rules.ts
   *  settleDelay). A new message of his cancels this job and queues one with a fresh wait. */
  startAt?:number;settle?:{ms:number;why:string};
  /** The lines of hers the writer was shown for this reply (Playground → Why). */
  voiceLines?:string[];
  /** The conversation plan for this reply (server/talk.ts): its move, and the fact it calls back to. */
  talkMove?:string;talkCallback?:string;
  /** Her life (server/life.ts): the items the writer was shown for this reply, and the one the Director planned her to share. */
  lifeShown?:string[];lifeItem?:string;
  /** The Director's plan for this reply (server/talk.ts): the new topic it opened, and its kind. */
  talkTopic?:string;talkTopicKind?:string;talkTactic?:string;
  /** How many of her real exchanges (server/moves.ts) the writer was shown for this reply. */
  movesShown?:number;
  /** The Director's plan line for this reply (Playground → Why). */
  talkLine?:string;
  /** The plan's shape, kept by code when measured from her chats (server/talk.ts enforce). */
  talkShape?:{ask:boolean;bubbles:number;enforceAsk:boolean;enforceBubbles:boolean};
  /** The draft before her texting habits were applied (Playground → Why). */
  cleanContent?:string;
  /** Her second thought, written with this reply (empty or absent: none); the engine sends it ~10 s later after the checks. */
  afterthought?:string;
  /** Prompt versions on trial that wrote this reply (Learning loop: compared with the rest). */
  variants?:string[];
  /** Persona → Voice check: whether the draft sounded like her, was rewritten to, or the check was skipped. */
  voiceCheck?:'passed'|'rewrote'|'skipped';
  /** Meaning checks a model cleared for the current draft (a word list only suspected them). */
  clearedChecks?:string[];
  id:string;conversationId:string;status:string;kind:'reply'|'followup'|'checkin'|'ping'|'thanks'|'addon';
  /** A check-in that is her checking back after he asked her to wait (his words). */
  checkBack?:string;
  /** His promise to buy later ("I'll get it Friday"): this check-in waits until that day, through the chat moving on. */
  promised?:string;source:'model'|'replay'|'fixed';replySource?:'model'|'replay'|'fixed';content:string;decision:Decision;conversationRevision:number;creatorRevision:number;controlEpoch:number;globalEpoch:number;dueAt:number;attempts:number;error?:string;responseDiagnostics?:ModelResponseDiagnostics;inputTokens:number;outputTokens:number;cost:number;createdAt:number;pipeline?:'two_layer'|'legacy';phase?:'brain'|'replier'|'complete';brain?:BrainEvaluation;calls?:ModelCall[];manualScriptId?:string;}
/** Optional backup writer, used only when the main writer is unavailable (rate limit, timeout, provider error) after its retries. Off by default. */
export interface FallbackWriterConfig {enabled:boolean;model:string;providerOnly:string[];inputPrice:number;outputPrice:number;}
export interface ProviderConfig {model:string;key:string;enabled:boolean;dailyLimit:number;totalLimit:number;inputPrice:number;outputPrice:number;providerOnly:string[];brain?:BrainConfig;fallback?:FallbackWriterConfig;}
export const ENGINE_DEFAULTS = {aggroMult:1,pacingDefaults:{firstPpvFloor:6,hotTurns:3,rapportTurns:4,coldThreshold:5,relationshipPrepTurns:6},pacingRanges:{firstPpvFloor:[2,20],hotTurns:[1,10],rapportTurns:[1,12],coldThreshold:[2,15]},ppvPriceFloor:5};
export const INITIAL_STATE = ():FunnelState => ({turns:0,hot:0,cold:0,ladderIndex:0,firstOfferSent:false,lastOfferTurn:0,purchases:0,stage:'rapport',lastEngagement:'unknown',seenMediaIds:[],progress:{}});
export const INITIAL_CONFIG:AIConfig = {contentMode:'adult',chatStyle:'free',aggroMult:1,engineMode:'gfe',pageRole:'',replySpeed:'natural',locationMode:'hide',humanChatters:true,vaultAutoSelect:false,aiPaused:false,pacing:{},restrictions:{},voiceExamples:[],fetishes:[]};
