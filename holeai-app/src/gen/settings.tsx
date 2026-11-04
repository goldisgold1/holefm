// Generate → Settings: what each Generate type sends. The prompts start as the owner's own prompts (from his generation app); {{refs}} is her
// model's reference photos, {{source}} the picked image (or the clip's first frame), {{notes}} the Notes box.
import {useEffect,useState,type ReactNode} from 'react';
import {RotateCcw,Save,Film,Repeat,ImageIcon,BookOpen} from 'lucide-react';
import {api} from '../api.ts';
import {useData,toast,fail,PillPick} from './lib.tsx';
import {Connections} from '../connections.tsx';

interface Settings {faceSwap:{prompt:string;backbone:string};singleImage:{prompt:string;backbone:string};
  cloneVideo:{stillPrompt:string;stillBackbone:string;motionPrompt:string;videoModel:string;keepSound:boolean;orientation:'video'|'image'};promptLibrary:{backbone:string;suffix:string}}
interface Recipes {backbones:{id:string;label:string;price:number}[];videoModels:{id:string;label:string;price:number}[]}

function Block({icon,title,sub,children,onReset}:{icon:ReactNode;title:string;sub:string;children:ReactNode;onReset:()=>void}){
  return <section className="set-block"><header><span className="set-ic">{icon}</span><div><h2>{title}</h2><p>{sub}</p></div><span className="sp"/><button className="btn ghost" onClick={onReset} title="Back to the default"><RotateCcw size={13}/>Default</button></header>{children}</section>;
}
function Template({label,value,onChange,hint}:{label:string;value:string;onChange:(v:string)=>void;hint?:string}){
  return <label className="set-field"><span className="c-label">{label}</span><textarea className="field mono" rows={5} value={value} onChange={e=>onChange(e.target.value)}/>{hint&&<small className="c-hint">{hint}</small>}</label>;
}

export function GenSettings(){
  const data=useData<{settings:Settings;defaults:Settings}>('/api/generate/settings');const recipes=useData<Recipes>('/api/generate/recipes');
  const [s,setS]=useState<Settings>();const [busy,setBusy]=useState(false);
  useEffect(()=>{if(data.data)setS(data.data.settings);},[data.data]);
  if(!s||!data.data)return <div className="set-wrap"><Connections groups={['Generate']}/><p className="c-hint">{data.error||'Loading…'}</p></div>;
  const d=data.data.defaults,dirty=JSON.stringify(s)!==JSON.stringify(data.data.settings);
  const set=<K extends keyof Settings>(k:K,patch:Partial<Settings[K]>)=>setS(x=>({...x!,[k]:{...x![k],...patch}}));
  const backbones=(recipes.data?.backbones??[]).map(b=>({value:b.id,label:b.label,note:`$${b.price}`}));
  async function save(){setBusy(true);try{await api('/api/generate/settings','PUT',s);toast('Saved. New runs use these.');await data.reload();}catch(e){fail(e);}finally{setBusy(false);}}
  const vars='{{refs}} her reference photos · {{source}} the picked image · {{notes}} the Notes box';
  return <div className="set-wrap">
    <header className="set-head"><div><h1>Settings</h1><p>What each Generate type sends. Your own prompts are the defaults.</p></div><span className="sp"/>
      <button className="btn" style={{background:'var(--accent)',borderColor:'var(--accent)',color:'#fff'}} disabled={!dirty||busy} onClick={()=>void save()}><Save size={14}/>{busy?'Saving…':'Save'}</button></header>
    <Connections groups={['Generate']}/>
    <Block icon={<Film size={16}/>} title="Clone Video" sub="Two steps: her identity still from the clip's first frame, then that still in the clip's motion." onReset={()=>setS(x=>({...x!,cloneVideo:d.cloneVideo}))}>
      <div className="set-row"><span className="c-label">Still model</span><PillPick value={s.cloneVideo.stillBackbone} onChange={v=>set('cloneVideo',{stillBackbone:v})} options={backbones}/>
        <span className="c-label">Video model</span><PillPick value={s.cloneVideo.videoModel} onChange={v=>set('cloneVideo',{videoModel:v})} options={(recipes.data?.videoModels??[]).map(v=>({value:v.id,label:v.label,note:`Kling 3.0 motion control · from $${v.price}`}))}/>
        <button type="button" className={`pill${s.cloneVideo.keepSound?' on':''}`} onClick={()=>set('cloneVideo',{keepSound:!s.cloneVideo.keepSound})}>Keep the original sound</button>
        <PillPick value={s.cloneVideo.orientation} onChange={v=>set('cloneVideo',{orientation:v as 'video'|'image'})} options={[{value:'video',label:'Facing like the clip'},{value:'image',label:'Facing like her still'}]}/></div>
      <Template label="Step 1 · identity still" value={s.cloneVideo.stillPrompt} onChange={v=>set('cloneVideo',{stillPrompt:v})} hint={vars}/>
      <Template label="Step 2 · motion" value={s.cloneVideo.motionPrompt} onChange={v=>set('cloneVideo',{motionPrompt:v})} hint="{{notes}} the Notes box"/>
    </Block>
    <Block icon={<Repeat size={16}/>} title="Face Swap" sub="Recreate an image with your model." onReset={()=>setS(x=>({...x!,faceSwap:d.faceSwap}))}>
      <div className="set-row"><span className="c-label">Default model</span><PillPick value={s.faceSwap.backbone} onChange={v=>set('faceSwap',{backbone:v})} options={backbones}/></div>
      <Template label="Prompt" value={s.faceSwap.prompt} onChange={v=>set('faceSwap',{prompt:v})} hint={vars}/>
    </Block>
    <Block icon={<ImageIcon size={16}/>} title="Single Image" sub="Use inspiration as visual direction." onReset={()=>setS(x=>({...x!,singleImage:d.singleImage}))}>
      <div className="set-row"><span className="c-label">Default model</span><PillPick value={s.singleImage.backbone} onChange={v=>set('singleImage',{backbone:v})} options={backbones}/></div>
      <Template label="Prompt" value={s.singleImage.prompt} onChange={v=>set('singleImage',{prompt:v})} hint={vars}/>
    </Block>
    <Block icon={<BookOpen size={16}/>} title="Prompt Library" sub="Each library prompt, then this line about her. Edit the prompts themselves in Create → Generate → Prompt Library." onReset={()=>setS(x=>({...x!,promptLibrary:d.promptLibrary}))}>
      <div className="set-row"><span className="c-label">Default model</span><PillPick value={s.promptLibrary.backbone} onChange={v=>set('promptLibrary',{backbone:v})} options={backbones}/></div>
      <Template label="Added to every prompt" value={s.promptLibrary.suffix} onChange={v=>set('promptLibrary',{suffix:v})} hint="{{refs}} her reference photos · {{notes}} the Notes box"/>
    </Block>
  </div>;
}
