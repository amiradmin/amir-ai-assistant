import React,{useState} from 'react';
const fmt=v=>Number.isFinite(v)?v.toFixed(2):'—';
export default function PredictionVsActualChart({tf,points=[],error,diagnostics,recorded=false}){
 const [selected,setSelected]=useState(null);
 const rows=(Array.isArray(points)?points:[]).filter(p=>[p.predicted_close,p.actual_close,Date.parse(p.target_at)].every(Number.isFinite)).sort((a,b)=>Date.parse(a.target_at)-Date.parse(b.target_at)).slice(-40);
 const active=rows.find(p=>p.target_at===selected)||rows.at(-1);
 const values=rows.flatMap(p=>[p.predicted_close,p.actual_close]);
 const low=Math.min(...values),high=Math.max(...values),pad=Math.max((high-low)*.08,.01);
 const x=i=>12+i*242/Math.max(1,rows.length-1);
 const y=v=>12+(high+pad-v)/(high-low+2*pad)*110;
 const path=k=>rows.map((p,i)=>(i?'L':'M')+x(i)+' '+y(p[k])).join(' ');
 const mae=rows.length?rows.reduce((sum,p)=>sum+Math.abs(p.predicted_close-p.actual_close),0)/rows.length:null;
 return <div className="prediction-compare">
  <b>{tf} prediction vs actual</b>
  {rows.length===0?<small>{error?'Comparison history unavailable.':recorded?'No completed recorded forecasts yet.':'Not enough completed forecasts with 30 earlier matching observations. '+rows.length+' completed comparison(s).'}</small>:<>
   <svg viewBox="0 0 320 150" role="img" aria-label={tf+' predicted versus actual closing prices'}>
    {[0,.5,1].map(f=>{const v=low+(high-low)*f;return <g key={f}><line x1="8" y1={y(v)} x2="258" y2={y(v)} stroke="#39404a" strokeDasharray="2 4"/><text x="316" y={y(v)+3} textAnchor="end" fontSize="9" fill="#a4b1c4">{fmt(v)}</text></g>})}
    <path d={path('predicted_close')} fill="none" stroke="#a78bfa" strokeWidth="2"/>
    <path d={path('actual_close')} fill="none" stroke="#10b981" strokeWidth="2"/>
    {rows.map((p,i)=><g key={p.target_at}><circle cx={x(i)} cy={y(p.predicted_close)} r="2" fill="#a78bfa"/><circle cx={x(i)} cy={y(p.actual_close)} r="2" fill="#10b981"/><rect x={x(i)-3} y="5" width="6" height="124" fill="transparent" onClick={()=>setSelected(p.target_at)}><title>{new Date(p.target_at).toLocaleString()} · Prediction {fmt(p.predicted_close)} · Actual {fmt(p.actual_close)}</title></rect></g>)}
    <text x="12" y="143" fill="#a4b1c4" fontSize="9">Oldest forecast</text><text x="254" y="143" textAnchor="end" fill="#a4b1c4" fontSize="9">Latest forecast</text>
   </svg>
   <div className="forecast-values"><span style={{color:'#a78bfa'}}>● AI-derived prediction</span><span style={{color:'#10b981'}}>● Actual close</span></div>
   <label>Review forecast <select value={active.target_at} onChange={e=>setSelected(e.target.value)}>{rows.map(p=><option key={p.target_at} value={p.target_at}>{new Date(p.target_at).toLocaleString()}</option>)}</select></label>
   <div className="forecast-values"><span>Prediction {fmt(active.predicted_close)}</span><span>Actual {fmt(active.actual_close)}</span><span>Error {fmt(Math.abs(active.predicted_close-active.actual_close))}</span></div>
   <small>Mean absolute error: {fmt(mae)} USD/oz · {rows.length} completed forecasts.</small>
  </>}
  {rows.length<2 && diagnostics && <small>Completed verified windows: {diagnostics.completed_windows} · Earlier calibration: {Object.entries(diagnostics.calibration_counts||{}).map(([k,v])=>k+' '+v+'/'+diagnostics.minimum_samples).join(' · ')}{diagnostics.reference_mismatches>0?' · Unmatched reference closes: '+diagnostics.reference_mismatches:''}</small>}
  <small>{recorded?'Recorded before the target close; actual values use verified completed windows. Equally spaced observations.':'Walk-forward historical reconstruction, not logged live forecasts or direct AI price targets. Each estimate uses only earlier completed matching windows; actual prices use the close at the end of the next eligible M15-aligned horizon. Equally spaced observations, not a continuous time axis.'}</small>
 </div>;
}
