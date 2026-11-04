// Freebie pairs (owner 2026-10-11): "freebies work in pairs, the freebie needs to lead to some PPVs". A free teaser leads to the
// PPVs from the same shoot. The vault suggests them from what each item shows (name, description, the AI's outfit, setting,
// action and mood) and the team confirms; only confirmed pairs are used.
import type {Media} from './types.ts';

const STOP=new Set(['the','and','for','with','her','she','his','from','into','over','then','out','set','sets','pic','pics','photo','photos','video','videos','clip','shoot','shot','styled','nothing','very','little','some','one','just','all','its','that','this','while','wearing','looking','camera']);
/** What an item shows, as words: its name, description, tags and the AI's details. */
export function itemWords(m:Pick<Media,'name'|'description'|'tags'|'facts'>):Set<string> {
  const facts=m.facts?Object.values(m.facts).filter(Boolean).join(' '):'';
  return new Set(`${m.name??''} ${m.description??''} ${(m.tags??[]).join(' ')} ${facts}`.toLowerCase().split(/[^a-z0-9]+/).filter(w=>w.length>2&&!STOP.has(w)));
}
/** Paid items a free teaser could lead to: the same shoot (words in common), at least as hot, the closest first. */
export function suggestPairs(free:Media,catalog:Media[],n=3):Media[] {
  const mine=itemWords(free);
  return catalog.filter(m=>m.id!==free.id&&!m.free&&!m.life&&m.approved!==false)
    .map(m=>({m,shared:[...itemWords(m)].filter(w=>mine.has(w)).length}))
    .filter(x=>x.shared>=1&&(x.m.heat??1)>=(free.heat??1))
    .sort((a,b)=>b.shared-a.shared||(a.m.heat??1)-(b.m.heat??1))
    .slice(0,n).map(x=>x.m);
}
