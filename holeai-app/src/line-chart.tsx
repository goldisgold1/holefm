// A small line chart for the Management pages (Tracking Links' clicks per link per day): smooth lines on the dashboard's
// hairline grid, a soft fill under each line, and a hover line with each series' value for that day.
import React,{useRef,useState} from 'react';

export type Series={id:string;name:string;color:string;values:number[]};
const nice=(max:number)=>{if(max<=5)return 5;const p=10**Math.floor(Math.log10(max)),n=max/p;return (n<=1?1:n<=2?2:n<=2.5?2.5:n<=5?5:10)*p;};
/** Catmull-Rom through the points, as cubic Béziers (a smooth line that still passes through every day). */
function smooth(pts:[number,number][]){
  if(pts.length<2)return pts.length?`M${pts[0][0]},${pts[0][1]}`:'';
  let d=`M${pts[0][0]},${pts[0][1]}`;
  for(let i=0;i<pts.length-1;i++){const p0=pts[i-1]??pts[i],p1=pts[i],p2=pts[i+1],p3=pts[i+2]??p2;
    const c1=[p1[0]+(p2[0]-p0[0])/6,p1[1]+(p2[1]-p0[1])/6],c2=[p2[0]-(p3[0]-p1[0])/6,p2[1]-(p3[1]-p1[1])/6];
    // Keep the curve on or above the axis (a zero day never dips below it).
    d+=` C${c1[0]},${Math.min(c1[1],Math.max(p1[1],p2[1]))} ${c2[0]},${Math.min(c2[1],Math.max(p1[1],p2[1]))} ${p2[0]},${p2[1]}`;}
  return d;
}

export function LineChart({series,labels,format=(n:number)=>String(n),height=230}:{series:Series[];labels:string[];format?:(n:number)=>string;height?:number}){
  const ref=useRef<SVGSVGElement>(null),[hover,setHover]=useState<number>();
  const W=1000,H=height,L=44,R=12,T=12,B=28,n=labels.length,max=nice(Math.max(1,...series.flatMap(s=>s.values)));
  const x=(i:number)=>L+(n<=1?0:(i*(W-L-R))/(n-1)),y=(v:number)=>T+(H-T-B)*(1-v/max);
  const ticks=[0,.25,.5,.75,1].map(f=>f*max),every=Math.max(1,Math.ceil(n/7));
  const move=(e:React.MouseEvent)=>{const r=ref.current?.getBoundingClientRect();if(!r||n<1)return;const px=((e.clientX-r.left)/r.width)*W;setHover(Math.max(0,Math.min(n-1,Math.round(((px-L)/(W-L-R))*(n-1)))));};
  return <div className="lc">
    <svg ref={ref} viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label="Chart" onMouseMove={move} onMouseLeave={()=>setHover(undefined)}>
      <defs>{series.map(s=><linearGradient key={s.id} id={`lc-${s.id}`} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={s.color} stopOpacity=".22"/><stop offset="1" stopColor={s.color} stopOpacity="0"/></linearGradient>)}</defs>
      {ticks.map((v,i)=><g key={i}><line x1={L} x2={W-R} y1={y(v)} y2={y(v)} className="lc-grid"/><text x={L-8} y={y(v)+4} className="lc-y">{format(Math.round(v*100)/100)}</text></g>)}
      {labels.map((l,i)=>i%every===0||i===n-1?<text key={i} x={x(i)} y={H-8} className="lc-x" textAnchor={i===0?'start':i===n-1?'end':'middle'}>{l}</text>:null)}
      {series.map(s=>{const pts=s.values.map((v,i)=>[x(i),y(v)] as [number,number]),line=smooth(pts);
        return <g key={s.id}><path d={`${line} L${x(n-1)},${y(0)} L${x(0)},${y(0)} Z`} fill={`url(#lc-${s.id})`}/><path d={line} fill="none" stroke={s.color} strokeWidth="2.2" vectorEffect="non-scaling-stroke"/></g>;})}
      {hover!==undefined&&<g><line x1={x(hover)} x2={x(hover)} y1={T} y2={H-B} className="lc-hover"/>{series.map(s=><circle key={s.id} cx={x(hover)} cy={y(s.values[hover]??0)} r="4" fill={s.color} stroke="var(--card)" strokeWidth="2" vectorEffect="non-scaling-stroke"/>)}</g>}
    </svg>
    {hover!==undefined&&<div className="lc-tip" style={{left:`${(x(hover)/W)*100}%`}}><b>{labels[hover]}</b>{series.map(s=><span key={s.id}><i style={{background:s.color}}/>{s.name}<em>{format(s.values[hover]??0)}</em></span>)}</div>}
    <style>{`
      #holeai-extension-host .lc{position:relative}
      #holeai-extension-host .lc svg{display:block;width:100%;height:${H}px;overflow:visible}
      #holeai-extension-host .lc-grid{stroke:rgb(var(--border-rgb)/.7);stroke-dasharray:3 4;vector-effect:non-scaling-stroke}
      #holeai-extension-host .lc-y,#holeai-extension-host .lc-x{fill:var(--faint);font-size:11px}
      #holeai-extension-host .lc-y{text-anchor:end}
      #holeai-extension-host .lc-hover{stroke:rgb(var(--border-rgb));vector-effect:non-scaling-stroke}
      #holeai-extension-host .lc-tip{position:absolute;top:0;transform:translateX(-50%);display:flex;flex-direction:column;gap:3px;min-width:140px;padding:8px 10px;border-radius:10px;background:var(--card);box-shadow:0 0 0 1px rgb(var(--border-rgb)),0 10px 24px -10px rgb(0 0 0/.4);font-size:12px;pointer-events:none;z-index:2}
      #holeai-extension-host .lc-tip span{display:flex;align-items:center;gap:6px;color:var(--muted)}
      #holeai-extension-host .lc-tip i{width:8px;height:8px;border-radius:50%}
      #holeai-extension-host .lc-tip em{margin-left:auto;font-style:normal;font-weight:650;color:var(--text);font-variant-numeric:tabular-nums}
    `}</style>
  </div>;
}
