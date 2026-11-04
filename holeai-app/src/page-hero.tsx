// hole.fm's own pages in the dashboard's style (owner 2026-10-12: "some sections feel vibecoded ... match our themes instead of
// just plain"): a hero like the native sections (icon, title, one line, status chips) and card headers with an icon tile.
import type {ReactNode} from 'react';

export type Tone='violet'|'blue'|'teal'|'pink'|'green';
export interface Chip {text:string;tone?:'good'|'bad'|'warn'}

export function PageHero({icon,kicker,title,sub,chips=[],tone='violet'}:{icon:ReactNode;kicker?:string;title:string;sub:string;chips?:Chip[];tone?:Tone}){
  return <header className={`hx-hero ${tone}`}>
    <span className="hx-hero-icon" aria-hidden="true">{icon}</span>
    <div className="hx-hero-body">
      {kicker&&<span className="hx-hero-kicker">{kicker}</span>}
      <h1>{title}</h1>
      <p>{sub}</p>
      {chips.length>0&&<div className="hx-chips">{chips.map(c=><span key={c.text} className={`hx-chip${c.tone?` ${c.tone}`:''}`}>{c.text}</span>)}</div>}
    </div>
  </header>;
}

export function CardHead({icon,title,sub,right}:{icon:ReactNode;title:string;sub?:string;right?:ReactNode}){
  return <div className="hx-card-head"><span className="hx-ic" aria-hidden="true">{icon}</span><div><h2>{title}</h2>{sub&&<p>{sub}</p>}</div>{right}</div>;
}
