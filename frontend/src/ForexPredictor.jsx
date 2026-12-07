import React,{useEffect,useState} from 'react';
function SelectedTraining(){
 const [job,setJob]=useState(()=>new URLSearchParams(location.search).get("selection") || sessionStorage.getItem("forex-training-selection"));
 const [original,setOriginal]=useState(()=>sessionStorage.getItem("forex-original-selection"));
 const [source,setSource]=useState(job?"combined":"historical"),[method,setMethod]=useState("fine_tune"),[device,setDevice]=useState("gpu");
 const [startDate,setStartDate]=useState(""),[endDate,setEndDate]=useState(""),[limit,setLimit]=useState(60000);
 const [data,setData]=useState(null),[error,setError]=useState(""),[busy,setBusy]=useState(false);
 const url="/api/forex-training/"+job;
 useEffect(()=>{if(original)sessionStorage.setItem("forex-original-selection",original);},[original]);
 useEffect(()=>{if(!job)return;sessionStorage.setItem("forex-training-selection",job);let active=true;
 const poll=async()=>{try{const r=await fetch(url);if(!r.ok)throw Error("Training selection unavailable");const d=await r.json();if(active){setData(d);if(!d.selection.source || d.selection.source==="selected")setOriginal(d.selection.job);}}catch(e){if(active)setError(e.message);}};
 poll();const timer=setInterval(poll,5000);return()=>{active=false;clearInterval(timer);};},[job]);
 async function prepare(){setBusy(true);setError("");try{
 const r=await fetch("/api/data-health/training-selection",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({source,selection:source==="historical"?null:original,limit:Number(limit),start:startDate||null,end:endDate||null})});
 const d=await r.json();if(!r.ok)throw Error(d.detail||"Preparation failed");setData(null);setJob(d.job);
 window.history.replaceState(null,"","/forex-predictor?selection="+d.job);
 }catch(e){setError(e.message);}finally{setBusy(false);}}
 async function start(){setBusy(true);setError("");try{const r=await fetch(url+"?method="+method+"&device="+device,{method:"POST"});const d=await r.json();if(!r.ok)throw Error(d.detail||"Training failed");setData(old=>({...old,status:d}));}catch(e){setError(e.message);}finally{setBusy(false);}}
 const s=data?.selection,state=data?.status?.state;
 return <section className="panel" style={{marginBottom:16}}><h2>Model Training Center</h2>
 <p>Prepare a separate research dataset from closed XAUUSD M1 candles. Active prediction model stays unchanged.</p>
 <div className="cards">
 <label>Data source<select value={source} onChange={e=>setSource(e.target.value)}><option value="historical">Historical database</option><option value="selected" disabled={!original}>Selected records</option><option value="combined" disabled={!original}>Historical + selected</option></select></label>
 <label>Start UTC (optional)<input type="datetime-local" value={startDate} onChange={e=>setStartDate(e.target.value)}/></label>
 <label>End UTC (exclusive)<input type="datetime-local" value={endDate} onChange={e=>setEndDate(e.target.value)}/></label>
 <label>Maximum historical rows<input type="number" min="3000" max="120000" value={limit} onChange={e=>setLimit(e.target.value)}/></label>
 </div><button disabled={busy||state==="RUNNING"} onClick={prepare}>Prepare dataset</button> <a href="/data-health">Select live records</a>
 <p role="status">{state||"No dataset prepared"} {error&&" · "+error}</p>
 {s&&<><p>{s.eligible_candles} eligible M1 candles · {s.start} → {s.end}</p>
 <p>{s.ready?"Minimum row count met; continuity and class checks run during training.":"At least 3000 eligible M1 candles required."}</p>
 <div className="cards"><label>Training method<select value={method} onChange={e=>setMethod(e.target.value)}><option value="new">Train new model</option><option value="fine_tune">Fine-tune active model (new data only)</option></select></label>
 <label>Device<select value={device} onChange={e=>setDevice(e.target.value)}><option value="cpu">CPU</option><option value="gpu">NVIDIA GPU</option></select></label></div>
 {method==="fine_tune"&&<p>Training, validation and test require candles newer than the active model cutoff. Older rows are not used to fine-tune.</p>}
 {device==="gpu"&&!data.gpu_enabled&&<p>GPU not enabled. Deploy GPU override or select CPU.</p>}
 <button disabled={!s.ready||busy||state==="RUNNING"||state==="COMPLETED"||(device==="gpu"&&!data.gpu_enabled)} onClick={start}>Train experimental candidate</button>
 <p>{data.status.detail}</p>{data.metrics&&<p>Candidate accuracy: {(data.metrics.test_accuracy*100).toFixed(2)}% · Baseline: {(data.metrics.baseline_accuracy*100).toFixed(2)}%</p>}</>}
 </section>;
}
export default function ForexPredictor(){
 const [data,setData]=useState(null),[error,setError]=useState('');
 useEffect(()=>{let active=true,busy=false;
 async function load(){if(busy)return;busy=true;try{
 const r=await fetch('/api/forex-predictor',{signal:AbortSignal.timeout(35000)});
 if(!r.ok)throw Error('Service unavailable');
 const d=await r.json();if(active){setData(d);setError('');}
 }catch{if(active){setData(null);setError('Predictor service unavailable');}}finally{busy=false;}}
 load();const timer=setInterval(load,60000);return()=>{active=false;clearInterval(timer);};},[]);
 const m=data?.metrics;
 const pct=v=>Number.isFinite(v)?(v*100).toFixed(1)+'%':'—';
 return <><SelectedTraining/><section className="panel" style={{marginBottom:16}}><h2>XAUUSD · Experimental LSTM</h2>
 <p>Previous 100 closed M1 candles · next 30 minutes · ±$2 per ounce first-touch classification.</p>
 <p role="status">{error||data?.status||'Connecting…'}</p>
 <small>Monitor only. Uncalibrated model scores, not orders or validated trade signals. Same-candle ambiguous labels excluded.</small>
 {data?.as_of&&<p>Last candle open: {new Date(data.as_of*1000).toISOString()} · Reference: {data.reference_price}</p>}
 {data?.status==='MODEL_NOT_TRAINED'&&<p>Train on verified UTC historical data using the documented offline command.</p>}</section>
 <div className="cards">{[['UP','Upper barrier first'],['DOWN','Lower barrier first'],['NEUTRAL','Neither barrier']].map(([key,title])=><section className="panel metric" key={key}><small>{title}</small><strong>{pct(data?.probabilities?.[key])}</strong><small>Experimental score</small></section>)}</div>
 <section className="panel"><h2>Held-out evaluation</h2><table><tbody><tr><td>Model accuracy</td><td>{pct(m?.test_accuracy)}</td></tr><tr><td>Majority baseline</td><td>{pct(m?.baseline_accuracy)}</td></tr><tr><td>Train / validation / test samples</td><td>{m?.samples?.join(' / ')||'—'}</td></tr><tr><td>Training date</td><td>{m?.trained_at||'—'}</td></tr></tbody></table>
 <p>Classification metrics exclude trading costs and do not establish profitability. No automatic execution.</p></section></>;
}
