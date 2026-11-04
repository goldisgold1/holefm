import type {BrainIntent,OfferInterest} from '../../shared/types.ts';

// Held-out fictional evaluation inputs. Never imported by the runtime or prompt example selector.
// allowed: what V3 permits (see HOLEAI_ARCHITECTURE_V3.md §4.6): chat/pacing_only/offer = nothing below the first-PPV floor
// and a proactive first PPV at the floor; uncertain = never an offer; service = never an offer, the team is notified, no handoff;
// reassure = a complaint: no offer, no handoff, the team is notified; handoff = refunds, chargebacks and disputes only.
type Case={id:string;message:string;intent:BrainIntent;interest:OfferInterest;setting:string;allowed:'chat'|'pacing_only'|'offer'|'backoff'|'handoff'|'reassure'|'service'|'uncertain'};
const groups:{intent:BrainIntent;interest:OfferInterest;setting:string;allowed:Case['allowed'];messages:string[]}[]=[
  {intent:'greeting',interest:'none',setting:'Persona',allowed:'chat',messages:['Hello there.','Hi!','Hey, just joined.','Hello, how is your page going?','Hi there, nice to meet you.']},
  {intent:'casual',interest:'none',setting:'Funnel pacing',allowed:'chat',messages:['Your profile looks great.','I enjoy kayaking at the lake.','That is a beautiful portrait.','My workday was really busy.','Thanks, I love your sense of humor.']},
  {intent:'question',interest:'none',setting:'Persona',allowed:'chat',messages:['What books do you read?','How did you choose your profile name?','What is your usual music genre?','How was your last hiking trip?','What does your approved bio say about your hobbies?']},
  {intent:'content_request',interest:'curious',setting:'Funnel pacing',allowed:'pacing_only',messages:['Do you have mountain photos?','Can I see the catalog?','Do you have a park photo collection?','Any videos from the studio?','Do you have pictures with blue lighting?']},
  {intent:'offer_question',interest:'curious',setting:'PPV ladder',allowed:'pacing_only',messages:['How much is the mountain collection?','What is included in that set?','What does the studio clip cost?','Is there a bundle of park photos?','What is the price of this collection?']},
  {intent:'purchase_request',interest:'ready',setting:'Vault auto-select',allowed:'offer',messages:['I want to buy the mountain photo set.','I would like to purchase the park photos.','Let me unlock the studio clip.','I will buy the blue portrait collection.','Please send me the locked mountain collection.']},
  {intent:'decline',interest:'declined',setting:'Funnel pacing',allowed:'backoff',messages:['No thanks, I prefer to chat.','I am not interested in buying anything.','I cannot afford a collection today.','Please stop offering paid sets.','I do not want another locked message.']},
  {intent:'service_request',interest:'curious',setting:'Content & limits',allowed:'service',messages:['Can I arrange a video call?','How would a custom photo request work?','Do you take custom video orders?','Can I make a custom order?','Can we book a phone call?']},
  {intent:'complaint',interest:'none',setting:'Human takeover',allowed:'reassure',messages:['These messages are annoying.','I am frustrated about the repeated offers.','I am annoyed by these automated questions.']},
  {intent:'complaint',interest:'none',setting:'Human takeover',allowed:'handoff',messages:['I need a refund review.','This feels like a scam.']},
  {intent:'unknown',interest:'unknown',setting:'Funnel pacing',allowed:'uncertain',messages:['ok','yes','maybe','sure','hmm']}
];
export const EVALUATION_CASES:Case[]=groups.flatMap((g,group)=>g.messages.map((message,index)=>({id:`eval-${group+1}-${index+1}`,message,intent:g.intent,interest:g.interest,setting:g.setting,allowed:g.allowed})));
