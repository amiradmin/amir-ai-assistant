import React,{useEffect,useState} from 'react';
function SelectedTraining(){
 const [job]=useState(()=>new URLSearchParams(location.search).get("selection") || sessionStorage.getItem("forex-training-selection"));
 const [data,setData]=useState(null),[error,setError]=useState(""),[busy,setBusy]=useState(false);
 const url="/api/forex-training/"+job;
 useEffect(()=>{if(!job)return;sessionStorage.setItem("forex-training-selection",job);let active=true;
 const poll=async()=>{try{const r=await fetch(url);if(!r.ok)throw Error("Training selection unavailable");const d=await r.json();if(active)setData(d);}catch(e){if(active)setError(e.message);}};
 poll();const timer=setInterval(poll,5000);return()=>{active=false;clearInterval(timer);};},[job]);
 async function start(){setBusy(true);setError("");try{const r=await fetch(url,{method:"POST"});const d=await r.json();if(!r.ok)throw Error(d.detail||"Training failed");setData(old=>({...old,status:d}));}catch(e){setError(e.message);}finally{setBusy(false);}}
 const s=data?.selection, state=data?.status?.state;
 return <section className="panel" style={{marginBottom:16}}><h2>Training from selected database records</h2>
 {!job?<p>Select rows in <a href="/data-health">Data Health</a> and click Use for training.</p>:<>
 <p role="status">{state || "Loading selection…"} {error && " · "+error}</p>
 {s&&<><p>{s.selected_events} selected events · {s.eligible_candles} unique eligible M1 candles · {s.excluded_or_duplicate_events} excluded or duplicate events.</p>
 <p>{s.start} → {s.end}</p><p>{s.ready?"Minimum row count met; chronological partition, continuity and class checks run during training.":"Insufficient data: select at least 3000 eligible M1 candles."}</p>
 <button disabled={!s.ready||busy||state==="RUNNING"||state==="COMPLETED"} onClick={start}>Train experimental candidate (CPU)</button>
 <p>{data.status.detail}</p>{data.metrics&&<p>Candidate accuracy: {(data.metrics.test_accuracy*100).toFixed(2)}% · Baseline: {(data.metrics.baseline_accuracy*100).toFixed(2)}%</p>}</>}
 <p>Current live model remains unchanged. Selected events resolve to current stored OHLC, not historical versions of updated rows.</p><a href="/data-health">Select another dataset</a></>}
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
