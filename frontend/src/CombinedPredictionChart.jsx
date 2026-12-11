import React,{useState} from 'react';
import {PROVIDERS,LABELS,FRAMES} from './consensus.js';
const COLORS={actual:'#e5e7eb',gemini:'#60a5fa',groq:'#f59e0b',cloudflare:'#a78bfa'};
const KEYS=['actual',...PROVIDERS];
const fmt=v=>Number.isFinite(v)?v.toFixed(2):'—';
const name=k=>k==='actual'?'Real price':LABELS[k];
const value=(p,k)=>k==='actual'?p.actual_close:p.predictions?.[k];
const stamp=v=>new Date(v).toLocaleString();

export default function CombinedPredictionChart({frame,result,error}){
 const [selected,setSelected]=useState('');
 const [visible,setVisible]=useState(KEYS);
 const rows=(Array.isArray(result?.series)?result.series:[]).filter(p=>Number.isFinite(Date.parse(p.target_at))&&KEYS.every(k=>Number.isFinite(value(p,k)))).sort((a,b)=>Date.parse(a.target_at)-Date.parse(b.target_at));
 const active=rows.find(p=>p.target_at===selected)||rows.at(-1);
 const values=rows.flatMap(p=>visible.map(k=>value(p,k)));
 const low=Math.min(...values),high=Math.max(...values),pad=Math.max((high-low)*.08,.01);
 const first=Date.parse(rows[0]?.target_at),last=Date.parse(rows.at(-1)?.target_at);
 const x=p=>rows.length===1?175:12+(Date.parse(p.target_at)-first)/(last-first)*326;
 const y=v=>12+(high+pad-v)/(high-low+2*pad)*128;
 const path=k=>rows.map((p,i)=>(i?'L':'M')+x(p)+' '+y(value(p,k))).join(' ');
 const ranked=PROVIDERS.filter(p=>Number.isFinite(result?.mae?.[p])).sort((a,b)=>result.mae[a]-result.mae[b]);
 const best=ranked.length===3&&rows.length>=2&&result.mae[ranked[0]]<result.mae[ranked[1]]?ranked[0]:null;
 return <article className="sentiment-frame combined-forecast">
  <div className="heading"><b>{frame} · AI prediction comparison</b><small>{FRAMES[frame]} min horizon</small></div>
  <small>{rows.length} shared completed forecast windows · same actual close for all providers</small>
  {rows.length>0?<><div className="combined-legend">{KEYS.map(k=><button type="button" key={k} aria-pressed={visible.includes(k)} disabled={k==='actual'} style={{color:COLORS[k]}} onClick={()=>setVisible(old=>old.includes(k)?old.filter(v=>v!==k):[...old,k])}>● {name(k)}</button>)}</div>
   <svg viewBox="0 0 402 174" role="img" aria-label={frame+' synchronized prediction and real price comparison'}>
    {[0,.5,1].map(f=>{const v=low+(high-low)*f;return <g key={f}><line x1="10" y1={y(v)} x2="340" y2={y(v)} stroke="#39404a" strokeDasharray="3 4"/><text x="398" y={y(v)+3} fill="#a4b1c4" fontSize="10" textAnchor="end">{fmt(v)}</text></g>})}
    {visible.map(k=><g key={k}><path d={path(k)} fill="none" stroke={COLORS[k]} strokeWidth={k==='actual'?2.5:1.7} strokeDasharray={k==='actual'?undefined:'5 3'}/>{rows.map(p=><circle key={p.target_at} cx={x(p)} cy={y(value(p,k))} r="2.4" fill={COLORS[k]}><title>{name(k)} · {stamp(p.target_at)} · {fmt(value(p,k))}</title></circle>)}</g>)}
    <line x1={x(active)} y1="8" x2={x(active)} y2="143" stroke="#9daab9" strokeDasharray="3 3"/>
    <text x="12" y="163" fill="#a4b1c4" fontSize="9">{new Date(first).toLocaleDateString()}</text><text x="338" y="163" textAnchor="end" fill="#a4b1c4" fontSize="9">{new Date(last).toLocaleDateString()}</text>
   </svg>
   <label>Target close time <select value={active.target_at} onChange={e=>setSelected(e.target.value)}>{rows.map(p=><option key={p.target_at} value={p.target_at}>{stamp(p.target_at)}</option>)}</select></label>
   <div className="combined-table"><table><thead><tr><th>Provider</th><th>Prediction</th><th>Error</th><th>MAE</th></tr></thead><tbody>
    <tr><td>Real price</td><td>{fmt(active.actual_close)}</td><td>—</td><td>—</td></tr>
    {PROVIDERS.map(k=><tr key={k}><td style={{color:COLORS[k]}}>{name(k)}</td><td>{fmt(value(active,k))}</td><td>{fmt(Math.abs(value(active,k)-active.actual_close))}</td><td>{fmt(result?.mae?.[k])}</td></tr>)}
   </tbody></table></div>
   {best&&<small>Lowest MAE on this shared sample: {LABELS[best]} ({fmt(result.mae[best])} USD/oz). Not a guarantee of future accuracy.</small>}
   {rows.length===1&&<small>One shared observation; more are required to draw lines or compare performance reliably.</small>}
  </>:<p role="status">{error?'Comparison history unavailable.':!result?'Loading shared forecast history…':'No shared completed forecast windows yet. Each provider must have a valid calibrated prediction for the same target time.'}</p>}
  {result&&<small>Available calibrated history: {PROVIDERS.map(k=>LABELS[k]+' '+(result.provider_counts?.[k]??0)).join(' · ')}</small>}
  <small>Historical walk-forward estimates, not direct AI price targets. MAE uses only identical target windows; report creation times may differ. Missing windows are not filled with invented prices.</small>
 </article>;
}
