// Placeholder PPVs for the Playground: stand-in sets so a test chat can sell at her real ladder and script prices before
// her vault is ready. They exist only in Playground chats (never in a Stacked or other platform chat, never sent anywhere).
import type {Media} from '../shared/types.ts';

export const PLACEHOLDER_PPVS:Media[]=[
  // Described the way the vault describer writes (server/vision.ts): concrete details and hooks the caption can tease (owner flag
  // 2026-10-12: a one-line catalog description gave her "it's nothing hidden").
  {id:'ph-morning',name:'Morning selfies',type:'photo',heat:1,description:'Sleepy morning selfies in bed, messy hair, oversized tee slipping off one shoulder.',
    facts:{outfit:'oversized tee, no bra',setting:'her bed in the morning light',action:'sleepy selfies, the tee slipping off one shoulder',mood:'cozy'},hooks:['u can tell i just woke up','the tee does not stay on long']},
  {id:'ph-beach',name:'Beach day set',type:'photo',heat:1,description:'Sunny bikini pics at the beach, untying the top on her towel.',
    facts:{outfit:'tiny white bikini',setting:'the beach in the sun',action:'untying the top on her towel',mood:'playful'},hooks:['the tan lines','the top does not stay tied']},
  {id:'ph-mirror',name:'Mirror set',type:'photo',heat:2,description:'Getting-ready mirror pics in a little black dress, then slipping out of it down to heels.',
    facts:{outfit:'little black dress, then just heels',setting:'her bathroom mirror',action:'slipping the dress off',mood:'getting ready'},hooks:['the dress comes off','just heels by the end']},
  {id:'ph-lingerie',name:'Lingerie try-on',type:'video',heat:2,description:'A slow try-on of a black lace set and a red one, turning for the camera.',
    facts:{outfit:'black lace set, then a red one',setting:'her bedroom',action:'a slow try-on, turning for the camera',mood:'teasing'},hooks:['which one u like better','the red one is my fav']},
  {id:'ph-shower',name:'Shower tease',type:'video',heat:3,description:'A steamy shower clip: fully nude, soaping her breasts, a slow turn under the water.',
    facts:{outfit:'fully nude',setting:'her steamy shower',action:'soaping her breasts, then a slow turn under the water',mood:'hot'},hooks:['all soapy for u','u see all of me']},
  {id:'ph-latenight',name:'Late night set',type:'photo',heat:3,description:'Her boldest set, late at night in bed, touching herself under the sheet.',
    facts:{outfit:'just a sheet',setting:'her bed late at night',action:'touching herself under the sheet',mood:'needy'},hooks:['could not sleep','thinking about u the whole time']},
].map(m=>({...m,approved:true,placeholder:true,tags:[]}));

/** Placeholder photos from her life (Vault → Life photo) so a Playground chat can try sharing one; free, never sold. */
export const PLACEHOLDER_LIFE:Media[]=[
  {id:'ph-life-pasta',name:'Pasta',description:'a bowl of pasta she just made on her kitchen table'},
  {id:'ph-life-coffee',name:'Iced coffee',description:'an iced coffee in her hand by a cafe window'},
  {id:'ph-life-gym',name:'Gym mirror',description:'a mirror selfie in gym clothes after a workout'},
  {id:'ph-life-cat',name:'Her cat',description:'her grey cat asleep on her bed'},
  {id:'ph-life-sunset',name:'Sunset',description:'the sunset from her balcony'},
  {id:'ph-life-study',name:'Study desk',description:'her desk with textbooks, notes and a laptop while studying'},
  {id:'ph-life-sushi',name:'Sushi',description:'a plate of sushi at a restaurant'},
  {id:'ph-life-bed',name:'Cozy bed',description:'her cozy bed with fairy lights at night'},
].map(m=>({...m,type:'photo',life:true,approved:false,placeholder:true,tags:[]}));
