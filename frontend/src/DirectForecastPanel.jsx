import React,{useEffect,useState} from 'react';
import {FRAMES,PROVIDERS,LABELS} from './consensus.js';
import PredictionVsActualChart from './PredictionVsActualChart.jsx';
const MODELS=[...PROVIDERS,'ridge','lightgbm','xgboost','lstm','gru','ensemble'];
const NAMES={...LABELS,ridge:'Ridge regression',lightgbm:'LightGBM',xgboost:'XGBoost',lstm:'LSTM',gru:'GRU',ensemble:'Adaptive AI ensemble'};
const fmt=v=>Number.isFinite(v)?v.toFixed(2):'—';
function PriceBars({forecast}){
 const {reference,prediction,actual,low,high}=forecast||{};
 const prices=[reference,prediction,actual,low,high].filter(Number.isFinite);
 const min=Math.min(...prices),max=Math.max(...prices),pad=Math.max((max-min)*.08,.01);
 const lower=min-pad,upper=max+pad;
 const percent=v=>100*(v-lower)/(upper-lower);
 return <div style={{display:'grid',gap:5,margin:'5px 0 3px',minWidth:0}}>
  {[['Predicted',prediction,'#a78bfa'],['Actual',actual,'#10b981']].map(([label,value,color])=><div key={label} style={{display:'grid',gap:4}}>
   <div style={{display:'flex',justifyContent:'space-between',fontSize:11,color:'#b5c2d2',fontVariantNumeric:'tabular-nums'}}><span>{label}</span><b style={{color:Number.isFinite(value)?color:'#a4b1c4'}}>{Number.isFinite(value)?fmt(value):'Pending'}</b></div>
   <div role="img" aria-label={label+' price '+(Number.isFinite(value)?fmt(value):'not available')} style={{position:'relative',height:9,background:'#292f39',borderRadius:4,overflow:'hidden'}}>
    {Number.isFinite(value)&&<div style={{position:'absolute',left:0,top:0,bottom:0,width:percent(value)+'%',background:color,borderRadius:4}}/>}
    {Number.isFinite(reference)&&<div title={'Reference '+fmt(reference)} style={{position:'absolute',left:percent(reference)+'%',top:0,bottom:0,width:2,background:'#e5e7eb'}}/>}
   </div>
  </div>)}
  {prices.length>0&&<div style={{display:'flex',justifyContent:'space-between',fontSize:10,color:'#a4b1c4'}}><span>{fmt(lower)}</span><span>│ Ref. {fmt(reference)}</span><span>{fmt(upper)}</span></div>}
 </div>;
}
export default function DirectForecastPanel(){
 const [data,setData]=useState(null),[error,setError]=useState(false);
 useEffect(()=>{const c=new AbortController();let busy=false;async function load(){if(busy)return;busy=true;try{const r=await fetch('/api/direct-forecasts',{signal:c.signal,cache:'no-store'});if(!r.ok)throw Error();const d=await r.json();if(!c.signal.aborted){setData(d);setError(false);}}catch{if(!c.signal.aborted)setError(true);}finally{busy=false;}}load();const t=setInterval(load,60000);return()=>{c.abort();clearInterval(t);};},[]);
 return <div className="combined-forecast-section"><h3>Direct AI forecasts · recorded before outcome</h3><p className="consensus-note">Experimental numerical forecasts from a common market snapshot. Baseline assumes no price change. Separate from reconstructed historical charts. Provider samples may differ; compare performance cautiously.</p>
 {error&&<p>Direct forecast history unavailable.</p>}
 <div className="combined-forecast-grid">{Object.keys(FRAMES).map(tf=><article key={tf} className="sentiment-frame combined-forecast"><b>{tf} · {FRAMES[tf]} min</b>{MODELS.map(p=>{const d=data?.frames?.[tf]?.[p],l=d?.latest,t=data?.training?.[tf]?.[p];return <div className="consensus-provider" key={p}><b>{NAMES[p]}</b>{t&&<small>{t.state} · {t.device||'—'}{t.epoch!=null?' · epoch '+t.epoch+(t.epochs?'/'+t.epochs:''):''} · {new Date(t.updated_at).toLocaleTimeString()}</small>}{l?<><small>Origin {new Date(l.origin).toLocaleString()} · target {new Date(l.target).toLocaleString()}</small><PriceBars forecast={l}/><small>Subjective terminal range {fmt(l.low)} – {fmt(l.high)}</small><small>MAE {fmt(d.mae)} · baseline {fmt(d.baseline_mae)} USD/oz</small><small>Direction {fmt(d.direction_accuracy)}% · range coverage {fmt(d.range_coverage)}%</small><small>{d.samples} evaluated · {d.pending} awaiting verified outcome</small>{l.metadata?.weights&&<small>Weights: {Object.entries(l.metadata.weights).map(([k,v])=>NAMES[k]+' '+(v*100).toFixed(1)+'%').join(' · ')} · {l.metadata.shared_samples} shared prior samples</small>}{l.metadata?.training_device&&<small>Trained on {l.metadata.training_device} · inference {l.metadata.inference_device} · {new Date(l.metadata.trained_at).toLocaleString()}</small>}{l.metadata?.train_samples&&<small>Training {l.metadata.train_samples} · calibration {l.metadata.calibration_samples} samples</small>}</>:<small>{data?'No recorded forecasts yet.':'Loading…'}</small>}</div>})}<PredictionVsActualChart tf={tf+' ensemble (recorded)'} points={data?.frames?.[tf]?.ensemble?.series} error={error} recorded/></article>)}</div></div>;
}
