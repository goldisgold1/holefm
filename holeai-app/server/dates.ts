// "When" as a fan says it ("tuesday", "tomorrow", "next month", "in 3 days") → a date, so the Director can ask about it
// once it has happened (a callback: "how was the new job?"). Days are counted on the given local date; unknown → undefined.
const DAYS=['sunday','monday','tuesday','wednesday','thursday','friday','saturday'];
const iso=(d:Date)=>d.toISOString().slice(0,10);
const add=(date:string,days:number)=>{const d=new Date(`${date}T12:00:00Z`);d.setUTCDate(d.getUTCDate()+days);return iso(d);};

/** `today` is the local date (YYYY-MM-DD) the fan said it on. */
export function resolveWhen(when:string|undefined,today:string):string|undefined {
  const w=(when??'').toLowerCase().trim();if(!w)return undefined;
  if(/\b(?:today|tonight|this (?:morning|afternoon|evening))\b/.test(w))return today;
  if(/\b(?:tomorrow|tmrw|tmr)\b/.test(w))return add(today,1);
  if(/\bday after tomorrow\b/.test(w))return add(today,2);
  const inN=w.match(/\bin (\d{1,2}|a|one|two|three) (day|days|week|weeks)\b/);
  if(inN){const n={a:1,one:1,two:2,three:3}[inN[1] as 'a']??Number(inN[1]);return add(today,inN[2].startsWith('week')?n*7:n);}
  if(/\bnext week\b/.test(w))return add(today,7);
  if(/\b(?:this|the) weekend\b|\bweekend\b/.test(w)){const d=new Date(`${today}T12:00:00Z`).getUTCDay();return add(today,(6-d+7)%7||7);}
  if(/\bnext month\b/.test(w)){const d=new Date(`${today}T12:00:00Z`);d.setUTCMonth(d.getUTCMonth()+1,1);return iso(d);}
  const day=DAYS.findIndex(n=>new RegExp(`\\b${n}|\\b${n.slice(0,3)}\\b`).test(w));
  if(day>=0){const d=new Date(`${today}T12:00:00Z`).getUTCDay();let ahead=(day-d+7)%7;if(ahead===0||/\bnext\b/.test(w))ahead+=ahead===0?7:0;return add(today,ahead||7);}
  return undefined;
}
