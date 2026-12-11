import React,{useEffect,useState} from 'react';
import {FRAMES,PROVIDERS,LABELS} from './consensus.js';
import PredictionVsActualChart from './PredictionVsActualChart.jsx';
import SignalDisclosure from './SignalDisclosure.jsx';
const MODELS=[...PROVIDERS,'ridge','lightgbm','xgboost','lstm','gru','arima','ensemble'];
const NAMES={...LABELS,ridge:'Ridge regression',lightgbm:'LightGBM',xgboost:'XGBoost',lstm:'LSTM',gru:'GRU',arima:'ARIMA (1,1,1)',ensemble:'Adaptive AI ensemble'};
const fmt=v=>Number.isFinite(v)?v.toFixed(2):'—';
function SmallForecastHistoryChart({points,limit,title}){
 const rows=(Array.isArray(points)?points:[]).filter(p=>[p.predicted_close,p.actual_close,Date.parse(p.target_at)].every(Number.isFinite)).sort((a,b)=>Date.parse(a.target_at)-Date.parse(b.target_at)).slice(-limit);
 if(!rows.length)return <small>No completed forecasts yet.</small>;
 const values=rows.flatMap(p=>[p.predicted_close,p.actual_close]),low=Math.min(...values),high=Math.max(...values),pad=Math.max((high-low)*.08,.01);
 const x=i=>rows.length===1?130:12+228*i/(rows.length-1);
 const y=v=>12+(high+pad-v)/(high-low+2*pad)*88;
 const series=[['predicted_close','Predicted','#a78bfa'],['actual_close','Actual','#10b981']];
 const last=rows.at(-1);
 return <div style={{display:'grid',gap:5,margin:'6px 0',minWidth:0}}>
  <div className="forecast-values"><span style={{color:'#a78bfa'}}>● Predicted</span><span style={{color:'#10b981'}}>● Actual</span><span>{rows.length}/{limit} completed</span></div>
  <svg viewBox="0 0 310 132" role="img" aria-label={title+' predicted and actual closing prices'} style={{width:'100%',maxHeight:'none'}}>
   {[0,.5,1].map(f=>{const v=low-pad+(high-low+2*pad)*f;return <g key={f}><line x1="10" x2="244" y1={y(v)} y2={y(v)} stroke="#39404a" strokeDasharray="2 4"/><text x="306" y={y(v)+3} textAnchor="end" fontSize="10" fill="#a4b1c4">{fmt(v)}</text></g>})}
   {series.map(([key,label,color])=><g key={key}>{rows.length>1&&<path d={rows.map((p,i)=>(i?'L':'M')+x(i)+' '+y(p[key])).join(' ')} fill="none" stroke={color} strokeWidth="2"/>}{rows.map((p,i)=><circle key={p.target_at} cx={x(i)} cy={y(p[key])} r="3" fill={color}><title>{label} {fmt(p[key])} · {new Date(p.target_at).toLocaleString()}</title></circle>)}</g>)}
   <text x="12" y="122" fill="#a4b1c4" fontSize="9">{new Date(rows[0].target_at).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'})}</text>
   {rows.length>1&&<text x="240" y="122" textAnchor="end" fill="#a4b1c4" fontSize="9">{new Date(last.target_at).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'})}</text>}
  </svg>
  <small>Last completed: {new Date(last.target_at).toLocaleString()} · error {fmt(Math.abs(last.predicted_close-last.actual_close))} USD/oz</small>
  <small>{rows.length===1?'One completed forecast; lines appear from two points.':'Forecast observations in chronological order, equally spaced.'}</small>
 </div>;
}
export default function DirectForecastPanel({compact=false}){
 const [data,setData]=useState(null),[error,setError]=useState(false),[limit,setLimit]=useState(10);
 useEffect(()=>{const c=new AbortController();let busy=false;async function load(){if(busy)return;busy=true;try{const r=await fetch('/api/direct-forecasts',{signal:c.signal,cache:'no-store'});if(!r.ok)throw Error();const d=await r.json();if(!c.signal.aborted){setData(d);setError(false);}}catch{if(!c.signal.aborted)setError(true);}finally{busy=false;}}load();const t=setInterval(load,60000);return()=>{c.abort();clearInterval(t);};},[]);
 return <SignalDisclosure enabled={compact} storageKey="direct" title="Direct AI forecasts and model training" summary={MODELS.length+" models · 3 timeframes"}><div className="combined-forecast-section"><h3>Direct AI forecasts · recorded before outcome</h3><p className="consensus-note">Experimental numerical forecasts from a common market snapshot. Baseline assumes no price change. Separate from reconstructed historical charts. Provider samples may differ; compare performance cautiously.</p>
 <label style={{display:'flex',alignItems:'center',gap:8,margin:'10px 0'}}>Completed forecasts per chart <select value={limit} onChange={e=>setLimit(Number(e.target.value))}>{[5,10,20].map(n=><option key={n} value={n}>Last {n}</option>)}</select></label>
 {error&&<p>Direct forecast history unavailable.</p>}
 <div className="combined-forecast-grid">{Object.keys(FRAMES).map(tf=><article key={tf} className="sentiment-frame combined-forecast"><b>{tf} · {FRAMES[tf]} min</b><SignalDisclosure enabled={compact} storageKey={'direct/'+tf} title={tf+' model forecasts'} summary={MODELS.length+" models"}>{MODELS.map(p=>{const d=data?.frames?.[tf]?.[p],l=d?.latest,t=data?.training?.[tf]?.[p];return <div className="consensus-provider" key={p}><SignalDisclosure enabled={compact} storageKey={'direct/'+tf+'/'+p} title={NAMES[p]} summary={l?'Pred '+fmt(l.prediction)+' · Actual '+(l.actual==null?'Pending':fmt(l.actual)):t?.state||'No forecast'}>{!compact&&<b>{NAMES[p]}</b>}{t&&<small>{t.state} · {t.device||'—'}{t.epoch!=null?' · epoch '+t.epoch+(t.epochs?'/'+t.epochs:''):''} · {new Date(t.updated_at).toLocaleTimeString()}</small>}{l?<><small>Origin {new Date(l.origin).toLocaleString()} · target {new Date(l.target).toLocaleString()}</small><div className="forecast-values"><span>Reference {fmt(l.reference)}</span><b>Prediction {fmt(l.prediction)}</b><span>Actual {l.actual==null?'Pending':fmt(l.actual)}</span></div><SmallForecastHistoryChart points={d?.series} limit={limit} title={NAMES[p]+' '+tf}/><small>{p==="arima"?"80% model-based prediction interval":"Terminal range"} {fmt(l.low)} – {fmt(l.high)}</small><small>MAE {fmt(d.mae)} · baseline {fmt(d.baseline_mae)} USD/oz</small><small>Direction {fmt(d.direction_accuracy)}% · range coverage {fmt(d.range_coverage)}%</small><small>{d.samples} evaluated · {d.pending} awaiting verified outcome</small>{l.metadata?.weights&&<small>Weights: {Object.entries(l.metadata.weights).map(([k,v])=>NAMES[k]+' '+(v*100).toFixed(1)+'%').join(' · ')} · {l.metadata.shared_samples} shared prior samples</small>}{l.metadata?.training_device&&<small>Trained on {l.metadata.training_device} · inference {l.metadata.inference_device} · {new Date(l.metadata.trained_at).toLocaleString()}</small>}{l.metadata?.train_samples&&<small>Training {l.metadata.train_samples} samples{l.metadata.calibration_samples!=null?" · calibration "+l.metadata.calibration_samples+" samples":""}</small>}</>:<small>{data?'No recorded forecasts yet.':'Loading…'}</small>}</SignalDisclosure></div>})}<SignalDisclosure enabled={compact} storageKey={'direct/'+tf+'/ensemble-history'} title="Ensemble history"><PredictionVsActualChart tf={tf+' ensemble (recorded)'} points={data?.frames?.[tf]?.ensemble?.series} error={error} recorded/></SignalDisclosure></SignalDisclosure></article>)}</div></div></SignalDisclosure>;
}
