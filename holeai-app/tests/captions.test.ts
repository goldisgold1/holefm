// PPV lines written from the asset (owner 2026-10-11): Describe with AI reads each vault item's outfit, setting, action and
// mood plus a few teasers; a drop's caption teases one or two of its details and a hook, builds on the script step's idea and
// his ask, never claims live filming and never claims what the item does not show; nudges and thank-yous pick a detail
// her recent lines have not used.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {DEFAULT_WRITER} from '../server/pipeline.ts';
import {describeVaultItem,vaultDetails} from '../server/vision.ts';
import {replayBrain} from '../server/brain.ts';
import {INVENTS_DETAIL,REPEAT_PROBLEMS,freshAngles,inventedDetail,itemWords,publicMedia,rewordHint,styleProfile,writerGuards,writerSystem} from '../server/writer.ts';
import {INITIAL_CONFIG,type Decision,type Media,type Message} from '../shared/types.ts';

const JPEG='data:image/jpeg;base64,/9j/4AAQSkZJRg==';
const msg=(content:string,role:Message['role']='fan'):Message=>({id:String(Math.random()),conversationId:'c',role,content,at:1,status:'received'});
const hoodie:Media={id:'hoodie',name:'Cozy hoodie set',type:'photo',approved:true,heat:2,description:'grey hoodie selfies curled up on the couch',
  facts:{outfit:'oversized grey hoodie',setting:'on the couch',action:'curled up under a blanket',mood:'cozy'},hooks:['the hoodie doesnt stay on long','guess whats under it']};
const lingerie:Media={id:'lace',name:'Night set',type:'photo',approved:true,heat:2,description:'black lingerie mirror selfies on the bed'};

/** The vision model's view of each vault request, answering with `reply`. */
function visionStub(reply:object){
  const seen:any[]=[];
  const transport=(async(_url:any,options:any)=>{const body=JSON.parse(options.body);
    if(body.response_format?.json_schema?.name!=='vault_item')return new Response('{}',{status:500});
    seen.push(body);
    return Response.json({choices:[{message:{content:JSON.stringify(reply)}}],usage:{prompt_tokens:900,completion_tokens:80,cost:0.0001}});}) as typeof fetch;
  return {seen,transport};
}
async function describe(reply:object){
  const {seen,transport}=visionStub(reply),store=new Store(':memory:'),{app,engine}=await createApplication(store,{transport});
  store.put('secret','provider',{...DEFAULT_WRITER,key:'fixture-key',enabled:true,dailyLimit:1,totalLimit:1});
  try{return {result:await describeVaultItem(engine,'c1',{thumb:JPEG},fetch,async()=>[]),body:seen[0]};}finally{await app.close();store.close();}
}

test('Describe with AI reads outfit, setting, action, mood and 2–3 teasers; an older-style answer still works',async()=>{
  const {result,body}=await describe({description:'grey hoodie selfies curled up on the couch',heat:2,
    facts:{outfit:'oversized grey hoodie',setting:'on the couch',action:'curled up under a blanket',mood:'cozy'},
    hooks:['the hoodie doesnt stay on long','"guess whats under it"','filming this rn for u',"I can't help with that"]});
  assert.equal(result?.description,'grey hoodie selfies curled up on the couch');assert.equal(result?.heat,2);
  assert.deepEqual(result?.facts,hoodie.facts);
  assert.deepEqual(result?.hooks,['the hoodie doesnt stay on long','guess whats under it'],'quotes trimmed; a live-filming teaser and a refusal are dropped');
  // Same model and route; the strict schema asks for the structured fields, with room for them in the answer.
  const schema=body.response_format.json_schema.schema;
  assert.deepEqual(schema.required,['description','heat','facts','hooks']);
  assert.deepEqual(schema.properties.facts.required,['outfit','setting','action','mood']);assert.equal(schema.properties.facts.additionalProperties,false);
  assert.equal(schema.properties.hooks.type,'array');assert.ok(body.max_tokens>=300);
  const system=body.messages[0].content;
  assert.match(system,/what she wears/);assert.match(system,/hooks: 2 or 3 short teasers/);assert.match(system,/without explicit words/);assert.match(system,/never say it is being filmed right now/);
  // The writer sees them with the description.
  assert.deepEqual(publicMedia({id:'x',name:'Cozy hoodie set',type:'photo',...result!}),{name:'Cozy hoodie set',description:result!.description,type:'photo',facts:hoodie.facts,hooks:result!.hooks});
  // An older-style answer (description and heat only) keeps working, with no new fields.
  const old=await describe({description:'mirror selfie in a grey hoodie',heat:1});
  assert.deepEqual(old.result,{description:'mirror selfie in a grey hoodie',heat:1,frames:1});
  // Facts the model could not see are left out; an item without a description keeps its mystery whatever facts it has.
  assert.deepEqual(vaultDetails({facts:{outfit:'none',setting:'',action:'n/a',mood:'cozy'},hooks:[]}),{facts:{mood:'cozy'}});
  assert.deepEqual(vaultDetails({}),{});
  assert.deepEqual(publicMedia({id:'y',type:'video',facts:{outfit:'red dress'},hooks:['wait for it babe']}),{name:undefined,description:undefined,type:'video',details:'unknown'});
});

const base={creatorName:'Luna',config:INITIAL_CONFIG,fanAddress:'babe',facts:[],profile:styleProfile([]),examples:[],playbook:{},catalogPreview:[]};
const briefOf=(system:string)=>system.split('\n').find(l=>l.startsWith('Caption brief for this drop:'))??'';

test('a drop of a described item: the caption brief has a detail and a hook from it, the script step idea, his ask and heat, and no live filming',()=>{
  const drop:Decision={stage:'offer',beat:'drop',reasons:[],heatCeiling:2,offer:{price:15,media:[hoodie],templateId:'t1'},
    template:{id:'t1',name:'Lazy sunday',aiMode:true,message:'my lazy sunday pics, all for u 🙈',price:15,media:[hoodie],followUps:[],creatorTags:[]}};
  const brain={...replayBrain([msg('show me something cozy')]),requestedContent:{terms:['hoodie pics'],mediaType:'photo' as const}};
  const system=writerSystem({...base,decision:drop,brain,seed:0});
  const brief=briefOf(system);
  assert.match(brief,/tease one or two of these details in her own words, a hint rather than a list: "oversized grey hoodie" · "on the couch" \(its mood: cozy\)/);
  assert.match(brief,/End on a hook like "(?:the hoodie doesnt stay on long|guess whats under it)", rewritten in her words/);
  assert.match(system,/her caption idea for it \(rewrite it for this moment, keep its spirit\): "my lazy sunday pics, all for u 🙈"/);assert.match(brief,/Build it on her caption idea/);
  assert.match(brief,/He asked for "hoodie pics": tie the caption to that, saying only what the item shows/);
  assert.match(brief,/His heat right now: \w[\w ]*; (?:the caption can be as hot as the set itself|keep it suggestive)/);
  assert.match(brief,/never narrating that you sent it/,'her captions never narrate the delivery (caption test 2026-10-12)');
  assert.match(brief,/It was filmed before this chat: never say she is filming, shooting or on cam right now/);
  // Every mention of filming or the camera is a "never": nothing asks for live filming.
  for(const s of system.split(/(?<=[.!?:])\s+/).filter(s=>/\bfilm(?:ing|ed)?\b|\bon cam\b/i.test(s)))assert.match(s,/never|before this chat/i,s);
  // The item's facts are shown with it; its hooks come one at a time through the brief.
  assert.match(system,/Locked item being attached \(describe only these facts\): \[\{"name":"Cozy hoodie set","description":"grey hoodie selfies curled up on the couch","type":"photo","facts":\{"outfit":"oversized grey hoodie"/);
  assert.doesNotMatch(system,/"hooks"/);
  // A detail she just used goes to the back: the next caption teases another one.
  const later=briefOf(writerSystem({...base,decision:drop,brain,seed:0,recentLines:['omg this grey hoodie is my fav']}));
  assert.match(later,/"on the couch" · "curled up under a blanket"/);assert.doesNotMatch(later,/"oversized grey hoodie"/);
  // An undescribed item: no details or hooks to tease, still never live.
  const mystery=briefOf(writerSystem({...base,decision:{...drop,template:undefined,offer:{price:15,media:[{id:'raw',type:'video',approved:true}]}},brain:replayBrain([msg('show me')])}));
  assert.doesNotMatch(mystery,/tease|hook like/);assert.match(mystery,/never say she is filming/);
});

test('a caption that claims what the item does not show is caught; its own words pass',()=>{
  assert.equal(inventedDetail('my red lace set is waiting for u 😈',[hoodie]),'red');
  assert.equal(inventedDetail('lace for days 😈',[hoodie]),'lace');
  assert.equal(inventedDetail('me in pink at the beach 🙈',[hoodie]),'pink');
  assert.equal(inventedDetail('my cozy grey hoodie pics, curled up on the couch just for u 🙈',[hoodie]),undefined);
  assert.equal(inventedDetail('the hoodie doesnt stay on long 😏',[hoodie]),undefined);
  // A family covers its members ("lingerie" → "lace", "bed" → "bedroom"); his clothes, "no …" and plain flirting are not claims.
  assert.equal(inventedDetail('my black lace set from the bedroom 😈',[lingerie]),undefined);
  assert.equal(inventedDetail('id steal ur hoodie tho\n\nno bikini this time 😏 u make me blush red',[lingerie]),undefined);
  assert.equal(inventedDetail('my red lace set 😈',[{name:'IMG_4821.MOV'}]),undefined,'an undescribed item is the mystery rule\'s job');
  assert.equal(inventedDetail('my red hoodie pics',[hoodie],'my red hoodie set 🙈'),undefined,'her caption idea for the step counts as what it shows');
  // Wired into the writer guards for the attached item (the catalog comes with itemWords, nothing else to pass).
  const words=itemWords([hoodie,lingerie,{id:'lunch',name:'Lunch',life:true,description:'pasta at a cafe'}]);
  const opts={ownRecent:[] as Message[],creatorRecent:[] as string[],ceiling:3,profile:styleProfile([]),attached:true,items:{words,allowed:['hoodie']}};
  assert.equal(writerGuards('my cozy hoodie pics are here 🙈\n\nred lace under it tho 😈',opts),INVENTS_DETAIL);
  assert.equal(writerGuards('my cozy hoodie pics are here 🙈\n\ncurled up on the couch thinking of u',opts),undefined);
  assert.equal(writerGuards('filming this rn for u in my cozy hoodie 😈',opts),INVENTS_DETAIL,'content is filmed in advance');
  assert.equal(writerGuards('took these in my cozy hoodie just for u 😈',opts),undefined,'made before, sent now');
  assert.equal(writerGuards('omg my lunch 😍 wearing my pink sweater today lol',{...opts,items:{words,allowed:['lunch']}}),undefined,'a photo from her day is not a drop caption');
  assert.ok(REPEAT_PROBLEMS.includes(INVENTS_DETAIL));assert.match(rewordHint(INVENTS_DETAIL),/Say only what the item shows: its facts above/);
});

test('a nudge on a locked item and the thank-you after it pick a detail her recent lines have not used',()=>{
  const nudge:Decision={stage:'awaiting_unlock',beat:'tease_unlock',reasons:[],push:true,heatCeiling:2};
  const brain=replayBrain([msg('haha ur cute')]),recentLines=['did u open it yet babe','that grey hoodie is so comfy 🙈'];
  const angleOf=(system:string)=>/Angle for this nudge \(a detail or hook of it her recent messages have not used yet\): "([^"]+)"/.exec(system)?.[1];
  const system=writerSystem({...base,decision:nudge,brain,pendingOffer:[publicMedia(hoodie)],recentLines,seed:0});
  const angle=angleOf(system);
  assert.ok(angle&&[...Object.values(hoodie.facts!),...hoodie.hooks!].includes(angle),`a detail or hook of the item: ${angle}`);
  assert.notEqual(angle,'oversized grey hoodie','not the detail she already used');assert.equal(angle,'on the couch');
  assert.match(system,/A new angle and a new frame every nudge: never "did u open it", never the same nudge twice, and not "X is waiting for u" if she said that lately/);
  // QA 6: the example no longer hands every nudge the same "X is waiting for u" frame.
  assert.doesNotMatch(system,/my pussy is waiting for u in there/);
  assert.doesNotMatch(system,/turn around|soapy/,'no example line to copy word for word');
  assert.match(system,/a different frame each time/);
  // Nudge after nudge, the angle moves on.
  const angles=new Set([0,1,2,3,4].map(seed=>angleOf(writerSystem({...base,decision:nudge,brain,pendingOffer:[publicMedia(hoodie)],recentLines,seed}))));
  assert.ok(angles.size>=3&&!angles.has('oversized grey hoodie'),[...angles].join(' | '));
  assert.equal(freshAngles(['on the couch','guess whats under it'],['still on the couch lol'])[0],'guess whats under it');
  // A message the dial did not pick for a nudge gets no angle.
  assert.equal(angleOf(writerSystem({...base,decision:{...nudge,push:false},brain,pendingOffer:[publicMedia(hoodie)],recentLines})),undefined);
  // After he buys: one detail of what he opened that her recent lines have not used.
  const payoff=writerSystem({...base,decision:{stage:'heated',beat:'payoff',reasons:[]},brain:replayBrain([msg('omg that was so hot')]),justUnlocked:[publicMedia(hoodie)],recentLines:['curled up under a blanket on the couch for u 🙈'],seed:1});
  assert.match(payoff,/The detail to pick up \(her recent messages have not used it\): "oversized grey hoodie"/);
});
