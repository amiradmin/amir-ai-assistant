import React,{useEffect,useState,useRef} from 'react';
import {scanStrategies,STRATEGIES} from './strategyScanner.js';
import {replayStrategies} from './strategyBacktest.js';
import TradingJournal from './TradingJournal.jsx';
const frames={M1:60,M5:300,M15:900,H1:3600,H4:14400};
const endpoints={marketDrift:'/api/market-drift?timeframe=M15',modelComparison:'/api/model-comparison?timeframe=M15',retraining:'/api/retraining',strategyAdaptive:'/api/strategy-adaptive?timeframe=M15',strategyForward:'/api/strategy-forward?timeframe=M15',v14:'/api/forward-performance?timeframe=M15',source:'/api/kalman-rl-forward',v9:'/api/kalman-online/v9',v10:'/api/kalman-online/v10',v11:'/api/kalman-online/v11',v12:'/api/kalman-online/v12',...Object.fromEntries(Object.keys(frames).map(f=>[f,'/api/market?symbol=XAUUSD_l&timeframe='+f+'&limit=300&kalman=1']))};
const fmt=v=>Number.isFinite(v)?v.toFixed(2):'—';
const pct=v=>Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
const action=v=>v===1?'BUY':v===-1?'SELL':v===0?'WAIT':'—';
const stamp=v=>Number.isFinite(Date.parse(v))?new Date(v).toLocaleString():'—';
const words=v=>String(v??'Unavailable').replaceAll('_',' ');
function useSnapshot(chartFrame){
 const [snapshot,setSnapshot]=useState({}),[clock,setClock]=useState(Date.now()),[refresh,setRefresh]=useState(0);
 useEffect(()=>{
  let busy=false;const c=new AbortController();
  async function poll(){if(busy)return;busy=true;
   try{const entries=await Promise.all(Object.entries({...endpoints,ridge:'/api/kalman-shadow?timeframe='+chartFrame}).map(async([k,url])=>{
    try{const r=await fetch(url,{cache:'no-store',signal:AbortSignal.any([c.signal,AbortSignal.timeout(10000)])});
     if(!r.ok)throw Error('HTTP '+r.status);return [k,{data:await r.json()}];
    }catch(e){return [k,{error:e.message}]}
   }));if(!c.signal.aborted){setSnapshot(Object.fromEntries(entries));setClock(Date.now())}}
   finally{busy=false}
  }
  poll();const t=setInterval(poll,15000),tick=setInterval(()=>setClock(Date.now()),1000);
  return()=>{c.abort();clearInterval(t);clearInterval(tick)};
 },[refresh,chartFrame]);
 return {snapshot,clock,refresh:()=>setRefresh(v=>v+1)};
}
function health(item,now){
 if(!item)return 'Loading';
 if(item.error)return 'API unavailable';
 const m=item.data?.monitor,age=now-Date.parse(m?.checked_at);
 if(!m||!Number.isFinite(age))return 'No heartbeat';
 if(age>60000||age< -5000)return 'Heartbeat stale';
 return words(m.status);
}
function fresh(item,now){const m=item?.data?.monitor,age=now-Date.parse(m?.checked_at);return !item?.error&&Number.isFinite(age)&&age>=-5000&&age<=60000&&m.status==='RECORDED'}
function context(bars,tf,now){
 const step=frames[tf],last=bars.at(-1),tail=bars.slice(-20),k=last?.kalman;
 const ready=tail.length===20&&tail.every((v,i)=>v.source==='ea_utc'&&Number.isFinite(v.time)&&Number.isFinite(v.close)&&v.close>0&&(!i||v.time-tail[i-1].time===step))&&last.time+step<=now/1000&&now/1000-last.time-step<step&&k?.ready&&Number.isFinite(k.trend_score)&&Number.isFinite(k.slope_bps_per_bar);
 return {last,ready,trend:ready?(k.trend_score>=1?'Bullish':k.trend_score<=-1?'Bearish':'Flat'):'Unavailable',slope:ready?k.slope_bps_per_bar:null};
}
function matches(r,origin,ref,h,now,step=900000){
 return !!r&&Date.parse(r.origin)===origin&&Date.parse(r.target)===origin+h*step&&Date.parse(r.issued_at)>=origin&&Date.parse(r.issued_at)<=now&&Date.parse(r.issued_at)<origin+step&&r.reference===ref;
}
function Metric({label,value,detail}){return <div className="metric"><small>{label}</small><strong>{value}</strong>{detail&&<small>{detail}</small>}</div>}
const TECH=[['sr','Support / resistance','#a78bfa'],['ema20','EMA 20','#f5a623'],['ema50','EMA 50','#c084fc'],['ema200','EMA 200','#60a5fa']];
function technicalSeries(bars,step){
 const periods=[20,50,200],state=periods.map(p=>({p,n:0,sum:0,value:null})),out=[];
 let prev=null;
 for(const b of bars){
  if(prev!==null&&b.time-prev!==step||b.source!=='ea_utc')for(const q of state){q.n=0;q.sum=0;q.value=null}
  const row={};
  if(b.source==='ea_utc')for(const q of state){
   q.n++;
   if(q.n<=q.p){q.sum+=b.close;if(q.n===q.p)q.value=q.sum/q.p}
   else q.value+=(b.close-q.value)*2/(q.p+1);
   row['ema'+q.p]=q.value;
  }
  out.push(row);prev=b.time;
 }
 return out;
}
function oscillatorSeries(bars,step){
 function seed(p){return {p,n:0,sum:0,value:null}}
 function ema(q,v){q.n++;if(q.n<=q.p){q.sum+=v;if(q.n===q.p)q.value=q.sum/q.p}else q.value+=(v-q.value)*2/(q.p+1);return q.value}
 let fast=seed(12),slow=seed(26),signal=seed(9),prev=null,last=null,n=0,gain=0,loss=0;
 const out=[];
 for(const b of bars){
  if((prev!==null&&b.time-prev!==step)||b.source!=='ea_utc'){fast=seed(12);slow=seed(26);signal=seed(9);last=null;n=0;gain=loss=0}
  const row={};
  if(b.source==='ea_utc'){
   if(last!==null){const delta=b.close-last,g=Math.max(0,delta),l=Math.max(0,-delta);n++;if(n<=14){gain+=g;loss+=l;if(n===14){gain/=14;loss/=14}}else{gain=(gain*13+g)/14;loss=(loss*13+l)/14}if(n>=14)row.rsi=loss===0?(gain===0?50:100):100-100/(1+gain/loss)}
   const f=ema(fast,b.close),v=ema(slow,b.close);
   if(Number.isFinite(f)&&Number.isFinite(v)){row.macd=f-v;row.signal=ema(signal,row.macd);if(Number.isFinite(row.signal))row.hist=row.macd-row.signal}
   last=b.close;
  }
  prev=b.time;out.push(row);
 }
 return out;
}
function OscillatorPanel({kind,values,history,split,cursor}){
 const rsi=kind==='rsi',keys=rsi?['rsi']:['macd','signal'],colors=rsi?['#a78bfa']:['#38bdf8','#f5a623'];
 const data=values.flatMap(v=>(rsi?['rsi']:['macd','signal','hist']).map(k=>v[k])).filter(Number.isFinite);
 const bound=Math.max(.01,...data.map(Math.abs))*1.12,lo=rsi?0:-bound,hi=rsi?100:bound;
 const x=i=>14+i*(split-14)/Math.max(1,history.length-1),y=v=>12+(hi-v)/(hi-lo)*100;
 const index=cursor&&cursor.x>=14&&cursor.x<=split?Math.max(0,Math.min(history.length-1,Math.round((cursor.x-14)/(split-14)*(history.length-1)))):values.length-1;
 const selected=values[index]??{};
 return <div style={{borderTop:'1px solid #354154',marginTop:8,paddingTop:8}}>
  <div className="dc-controls"><strong>{rsi?'RSI (14)':'MACD (12, 26, 9)'}</strong>{keys.map((k,i)=><small key={k} style={{color:colors[i]}}>{k.toUpperCase()}: {fmt(selected[k])}</small>)}{!rsi&&<small>Histogram: {fmt(selected.hist)}</small>}{!data.length&&<small>Warming up / data gap</small>}</div>
  <svg viewBox="0 0 1000 126" width="100%" role="img" aria-label={rsi?'Relative strength index':'MACD and signal line'} style={{display:'block'}}>
   {(rsi?[70,50,30]:[bound,0,-bound]).map(v=><g key={v}><line x1="14" x2={split} y1={y(v)} y2={y(v)} stroke="#8996a9" opacity=".5" strokeDasharray="4 4"/><text x="920" y={y(v)+4} fontSize="11" fill="currentColor">{rsi?v:fmt(v)}</text></g>)}
   {!rsi&&values.map((v,i)=>Number.isFinite(v.hist)&&<rect key={i} x={x(i)-Math.min(5,(split-14)/history.length*.3)} y={Math.min(y(0),y(v.hist))} width={Math.min(10,(split-14)/history.length*.6)} height={Math.max(.5,Math.abs(y(v.hist)-y(0)))} fill={v.hist>=0?'#20c997':'#f05268'} opacity=".65"/>)}
   {keys.map((k,j)=>{const segments=[];values.forEach((v,i)=>{if(!Number.isFinite(v[k]))return;if(i===0||!Number.isFinite(values[i-1][k]))segments.push([]);segments.at(-1).push(x(i)+','+y(v[k]))});return <g key={k}>{segments.map((p,i)=><polyline key={i} points={p.join(' ')} fill="none" stroke={colors[j]} strokeWidth="1.6"/>)}</g>})}
   {cursor&&cursor.x>=14&&cursor.x<=split&&<line x1={x(index)} x2={x(index)} y1="8" y2="116" stroke="currentColor" opacity=".65" strokeDasharray="3 3"/>}
  </svg>
 </div>;
}
function priorLevels(bars,end,step){
 const window=bars.slice(Math.max(0,end-21),end),last=window.at(-1);
 if(window.length!==21||window.some((b,i)=>b.source!=='ea_utc'||(i&&b.time-window[i-1].time!==step)))return [];
 const prior=window.slice(0,-1);
 return [['Support',Math.min(...prior.map(b=>b.low)),'#34d399'],['Resistance',Math.max(...prior.map(b=>b.high)),'#fb7185']];
}
function riskEstimate(p){
 const positive=k=>p[k].trim()!==''&&Number.isFinite(Number(p[k]))&&Number(p[k])>0;
 const numeric=['entry','stop','target'].every(positive),e=Number(p.entry),sl=Number(p.stop),tp=Number(p.target),d=p.side==='BUY'?1:-1;
 if(!numeric)return {issue:'Choose entry, stop and target prices.'};
 const distance=d*(e-sl),reward=d*(tp-e);
 if(distance<=0||reward<=0)return {issue:'Invalid stop or target for '+p.side+'.'};
 if(p.cost.trim()===''||!Number.isFinite(Number(p.cost))||Number(p.cost)<0)return {issue:'Enter estimated round-trip cost per ounce, including spread, commission and slippage.'};
 const cost=Number(p.cost),loss=distance+cost,net=reward-cost,rr=net/loss;
 const base={distance,reward,loss,net,rr};
 if(net<=0)return {...base,issue:'Target does not cover estimated costs.'};
 if(!['budget','contract','step','minLot','maxLot'].every(positive))return {...base,issue:'Enter USD risk budget and all broker volume specifications.'};
 const contract=Number(p.contract),step=Number(p.step),minimum=Number(p.minLot),maximum=Number(p.maxLot),budget=Number(p.budget);
 if(maximum<minimum)return {...base,issue:'Maximum volume must be at least minimum volume.'};
 const cap=Math.min(maximum,budget/(loss*contract));
 if(!Number.isFinite(cap)||cap<minimum)return {...base,issue:'Risk budget cannot cover the minimum lot.'};
 let units=Math.floor((cap-minimum)/step),lots=Number((minimum+units*step).toFixed(8));
 if(lots>cap&&units>0){units--;lots=Number((minimum+units*step).toFixed(8))}
 const exposure=lots*contract,risk=exposure*loss,profit=exposure*net;
 if(![lots,risk,profit,exposure].every(Number.isFinite)||lots<minimum||lots>maximum||risk>budget)return {...base,issue:'No valid volume within the specified risk budget.'};
 return {...base,lots,risk,profit,exposure,issue:''};
}
const emptyPrices={entry:'',stop:'',target:''};
function useLiveChart(tf){
 const [state,setState]=useState({status:'LOADING',quote:null,candle:null});
 useEffect(()=>{
  let stopped=false,busy=false;const c=new AbortController(),step=frames[tf];
  function fail(status){if(!stopped)setState(p=>({...p,status,quote:null}))}
  async function poll(){
   if(stopped||busy)return;busy=true;
   try{
    const r=await fetch('/api/live-chart/candles?timeframe='+tf,{cache:'no-store',signal:AbortSignal.any([c.signal,AbortSignal.timeout(4000)])});
    if(!r.ok)throw Error('HTTP '+r.status);const q=await r.json();
    if(stopped)return;
    if(q.status!=='LIVE'){if(!stopped)setState(p=>({...p,status:q.status,quote:null,latency:q}));return}
    if(![q.bid,q.ask,q.quote_time,q.server_time].every(Number.isFinite)||q.bid<=0||q.ask<q.bid||q.server_time-q.quote_time<0||q.server_time-q.quote_time>30){fail('INVALID_QUOTE');return}
    const time=Math.floor(q.quote_time/step)*step,received=Date.now();
    setState(p=>{
     if(p.candle&&q.quote_time<p.candle.lastQuote)return {...p,status:'OUT_OF_ORDER',quote:null};
     const old=p.candle?.time===time?p.candle:null;
     const candle=q.candle_source==='MT5_COPYRATES'&&q.candle?{...q.candle,exact:true,lastQuote:q.quote_time,firstQuote:q.candle.time}:old&&!old.exact?{...old,high:Math.max(old.high,q.bid),low:Math.min(old.low,q.bid),close:q.bid,lastQuote:q.quote_time}:{time,open:q.bid,high:q.bid,low:q.bid,close:q.bid,lastQuote:q.quote_time,firstQuote:q.quote_time};
     return {status:'LIVE',quote:{...q,received},candle,latency:q};
    });
   }catch(e){if(!c.signal.aborted)fail('API_UNAVAILABLE')}finally{busy=false}
  }
  poll();const timer=setInterval(poll,1000);return()=>{stopped=true;c.abort();clearInterval(timer)}
 },[tf]);
 return state;
}
function ForecastZoom({model,projected,reference,models,tf,step,origin,padding,compare,onCopy,targets=null,bands=[]}){
 const values=[reference,...bands.flatMap(v=>v?[v.lower,v.upper]:[]),...projected.map(v=>v.close),...(compare?models.flatMap(m=>m.prices):[])].filter(Number.isFinite);
 const min=Math.min(...values),max=Math.max(...values),pad=Math.max((max-min)*padding,.05),lo=min-pad,hi=max+pad;
 const x=i=>75+i*155,y=v=>30+(hi-v)/(hi-lo)*170;
 const [hover,setHover]=useState(null),[cursor,setCursor]=useState(null);
 const svgRef=useRef(null);
 function point(e){
  const svg=svgRef.current,m=svg?.getScreenCTM();if(!m)return null;
  const p=svg.createSVGPoint();p.x=e.clientX;p.y=e.clientY;
  const q=p.matrixTransform(m.inverse());
  return q.x>=20&&q.x<=920&&q.y>=30&&q.y<=200?{x:q.x,y:q.y}:null;
 }
 function priceAt(p){return hi-(p.y-30)/170*(hi-lo)}
 const cursorPrice=cursor?priceAt(cursor):null;
 return <section className="dc-forecast-zoom" style={{border:'1px solid #354154',borderRadius:8,padding:14,margin:'12px 0'}}>
 <div className="heading"><div><h3>Forecast zoom · {tf}</h3><small>{model.label} · independently scaled price axis · USD/oz</small></div><strong>Reference {fmt(reference)}</strong></div>
 <svg ref={svgRef} viewBox="0 0 1000 260" width="100%" role="img" aria-label="Five projected candle bodies, independently scaled. Move pointer for price crosshair, click to copy cursor price." style={{cursor:"crosshair"}} onPointerMove={e=>setCursor(point(e))} onPointerLeave={()=>setCursor(null)} onPointerCancel={()=>setCursor(null)} onClick={e=>{const p=point(e);if(p)void onCopy(priceAt(p))}}>
 <rect x="150" y="12" width="770" height="205" fill="#60a5fa" opacity=".06"/>
 {[0,1,2,3,4].map(i=>{const p=hi-(hi-lo)*i/4;return <g key={i}><line x1="20" x2="920" y1={y(p)} y2={y(p)} stroke="#8996a9" opacity=".25"/><text x="928" y={y(p)+4} fontSize="12" fill="currentColor">{fmt(p)}</text></g>})}
 <line x1="20" x2="920" y1={y(reference)} y2={y(reference)} stroke="#8996a9" strokeDasharray="4 4"/><circle cx={x(0)} cy={y(reference)} r="4" fill="#8996a9"/>
 <text x={x(0)} y="235" textAnchor="middle" fill="currentColor" fontSize="12">Reference</text>
 {compare&&models.map(m=><g key={m.key}><polyline points={[reference,...m.prices].map((p,i)=>x(i)+','+y(p)).join(' ')} stroke={m.color} strokeWidth="1.5" strokeDasharray="4 4" fill="none" opacity=".8"/><title>{m.label}</title></g>)}
 {bands.map((v,i)=>v&&Number.isFinite(v.lower)&&Number.isFinite(v.upper)?<g key={'band'+i} pointerEvents="none"><rect x={x(i+1)-37} y={y(v.upper)} width="74" height={Math.max(1,y(v.lower)-y(v.upper))} fill="#60a5fa" opacity=".16" stroke="#60a5fa" strokeDasharray="3 3"/><title>Empirical 80% target close range · {fmt(v.lower)} – {fmt(v.upper)} · n={v.n}</title></g>:null)}
 {projected.map((p,i)=>{const c=p.close>p.open?'#20c997':p.close<p.open?'#f05268':'#8996a9';return <g key={i} onMouseEnter={()=>setHover(i)} onMouseLeave={()=>setHover(null)}>
 <rect x={x(i+1)-25} y={Math.min(y(p.open),y(p.close))} width="50" height={Math.max(1,Math.abs(y(p.open)-y(p.close)))} fill={c} fillOpacity=".75" stroke={c} strokeWidth="1.7"/>
 <text x={x(i+1)} y={Math.max(13,Math.min(y(p.open),y(p.close))-8)} textAnchor="middle" fill={c} fontSize="13" fontWeight="bold">{fmt(p.close)}</text>
 <text x={x(i+1)} y="235" textAnchor="middle" fill="currentColor" fontSize="12">+{i+1} · {new Date((targets?.[i]??(origin+(i+1)*step))*1000).toLocaleTimeString(undefined,{hour:'2-digit',minute:'2-digit'})}</text>
 <title>+{i+1} · Open {fmt(p.open)} · Close {fmt(p.close)} · Change {fmt(p.close-p.open)} USD/oz</title></g>})}
 {cursor&&<g pointerEvents="none">
 <line x1="20" x2="920" y1={cursor.y} y2={cursor.y} stroke="#cbd5e1" opacity=".85" strokeDasharray="4 4"/>
 <line x1={cursor.x} x2={cursor.x} y1="30" y2="200" stroke="#cbd5e1" opacity=".85" strokeDasharray="4 4"/>
 <circle cx={cursor.x} cy={cursor.y} r="2.5" fill="#e5eaf2"/>
 <rect x="922" y={cursor.y-11} width="77" height="22" rx="3" fill="#334155"/>
 <text x="960" y={cursor.y+4} textAnchor="middle" fill="#fff" fontSize="12" fontWeight="bold">{fmt(cursorPrice)}</text>
 </g>}
 </svg>
 <small>Move the crosshair anywhere in the plot to read its price. Click to copy the crosshair price (not necessarily a predicted close).</small>
 {compare&&<div className="dc-controls">{models.map(m=><small key={m.key} style={{color:m.color}}>{m.label}</small>)}</div>}
 <div className="dc-grid">{projected.map((p,i)=><div className="metric" key={i} style={{borderColor:hover===i?'#60a5fa':undefined}}><small>+{i+1} · {((targets?.[i]??(origin+(i+1)*step))-origin)/60}m</small><strong style={{color:p.close>p.open?'#20c997':p.close<p.open?'#f05268':undefined}}>{fmt(p.close)}</strong><small>Open {fmt(p.open)} · Δ {fmt(p.close-p.open)}</small>{bands[i]&&Number.isFinite(bands[i].lower)&&<small>80% nominal close range {fmt(bands[i].lower)} – {fmt(bands[i].upper)} · n={bands[i].n}</small>}<button onClick={()=>void onCopy(p.close)}>Copy close</button></div>)}</div>
 <small>Magnified forecast range, not the historical chart scale. First projected open = reference price; subsequent opens = preceding projected closes. No future high/low or wicks are inferred.</small>
 </section>;
}
function RollingReview({data,selected,tf}){
 const [h,setH]=useState(1);
 const rows=(data?.review?.[String(h)]??[]).filter(r=>Number.isFinite(r.actual)&&Number.isFinite(r.predictions?.[selected]));
 const values=rows.flatMap(r=>[r.actual,r.predictions[selected]]);
 const min=Math.min(...values),max=Math.max(...values),pad=Math.max(.05,(max-min)*.1),lo=min-pad,hi=max+pad;
 const x=i=>50+i*850/Math.max(1,rows.length-1),y=p=>20+(hi-p)/(hi-lo)*150;
 return <section style={{margin:'12px 0'}}>
 <div className="heading"><h3>V26.1 · Prediction vs actual · {tf}</h3><label>Horizon <select value={h} onChange={e=>setH(Number(e.target.value))}>{[1,2,3,4,5].map(i=><option key={i} value={i}>+{i}</option>)}</select></label></div>
 {rows.length?<>
 <div className="dc-controls"><small style={{color:'#38bdf8'}}>● Recorded prediction</small><small style={{color:'#f8fafc'}}>● Actual close</small><small>{rows.length} completed targets</small></div>
 <svg viewBox="0 0 1000 210" width="100%" role="img" aria-label="Recorded prediction and actual close comparison">
 {[0,1,2,3,4].map(i=>{const p=hi-(hi-lo)*i/4;return <g key={i}><line x1="40" x2="910" y1={y(p)} y2={y(p)} stroke="currentColor" opacity=".15"/><text x="920" y={y(p)+4} fill="currentColor" fontSize="12">{fmt(p)}</text></g>})}
 {['predicted','actual'].map((k,i)=><polyline key={k} points={rows.map((r,j)=>x(j)+','+y(i?r.actual:r.predictions[selected])).join(' ')} stroke={i?'#f8fafc':'#38bdf8'} strokeWidth="2" fill="none"/>)}
 {rows.map((r,i)=><g key={r.target}>{[r.predictions[selected],r.actual].map((p,j)=><circle key={j} cx={x(i)} cy={y(p)} r="3" fill={j?'#f8fafc':'#38bdf8'}/>)}{(i===0||i===rows.length-1||i%5===0)&&<text x={x(i)} y="195" fontSize="11" textAnchor="middle" fill="currentColor">{new Date(r.target).toLocaleTimeString(undefined,{hour:'2-digit',minute:'2-digit'})}</text>}<title>{stamp(r.target)} · issued {stamp(r.issued_at)} · predicted {fmt(r.predictions[selected])} · actual {fmt(r.actual)} · error {fmt(r.predictions[selected]-r.actual)}</title></g>)}
 </svg><div className="dc-grid"><Metric label="Review MAE USD/oz" value={fmt(rows.reduce((a,r)=>a+Math.abs(r.predictions[selected]-r.actual),0)/rows.length)}/><Metric label="Latest actual" value={fmt(rows.at(-1).actual)}/><Metric label="Latest predicted" value={fmt(rows.at(-1).predictions[selected])}/></div>
 </>:<small>Waiting for completed recorded forecasts for this model and horizon.</small>}
 <small>Latest 20 distinct completed targets per horizon, using the latest recorded origin for each target. Different minute phases can occur; not an independent statistical sample.</small>
 </section>
}
function useRollingForecast(tf,now,enabled,cadence=1){
 const [item,setItem]=useState(null);
 useEffect(()=>{let busy=false;const c=new AbortController();setItem(null);if(!enabled)return;
 async function poll(){if(busy)return;busy=true;try{
 const r=await fetch('/api/rolling-forecast?timeframe='+tf+'&cadence='+cadence,{cache:'no-store',signal:AbortSignal.any([c.signal,AbortSignal.timeout(6000)])});
 if(!r.ok)throw Error('HTTP '+r.status);const data=await r.json();if(!c.signal.aborted)setItem({data});
 }catch(e){if(!c.signal.aborted)setItem({error:e.message})}finally{busy=false}}
 poll();const timer=setInterval(poll,5000);return()=>{c.abort();clearInterval(timer)};
 },[tf,enabled,cadence]);
 const data=item?.data,m=data?.monitor,rows=data?.latest??[],origin=Date.parse(rows[0]?.origin)/1000,ref=rows[0]?.reference,step=frames[tf],first=Math.floor(origin/step)*step+step;
 const age=now-Date.parse(m?.checked_at);
 const ready=enabled&&data?.timeframe===tf&&(data?.cadence_minutes??1)===cadence&&m?.status==='RECORDED'&&Number.isFinite(age)&&age>=-5000&&age<=20000&&m.origin===Math.floor(now/60000)*60&&origin===Math.floor(now/(cadence*60000))*cadence*60&&origin*1000<=now&&now<(origin+cadence*60)*1000&&Number.isFinite(ref)&&ref>0&&rows.length===5&&rows.every((r,i)=>r.horizon===i+1&&Date.parse(r.origin)/1000===origin&&Date.parse(r.target)/1000===first+i*step&&r.reference===ref&&Date.parse(r.issued_at)>=origin*1000&&Date.parse(r.issued_at)<=now&&Date.parse(r.issued_at)<(origin+60)*1000&&['ROLLING_KALMAN','ROLLING_ADAPTIVE','LAST_PRICE'].every(k=>Number.isFinite(r.predictions?.[k])&&r.predictions[k]>0));
 const models=ready?[{key:'ROLLING_CORRECTED',label:'Bias-corrected ensemble · V26.8',color:'#f472b6'},{key:'ROLLING_REGIME',label:'Regime ensemble · V26.7',color:'#c084fc'},{key:'ROLLING_HORIZON',label:'Horizon selector · V26.6',color:'#fbbf24'},{key:'ROLLING_RIDGE',label:'Rolling Ridge · V26.3',color:'#f97316'},{key:'ROLLING_LEARNED',label:'Learned rolling ensemble',color:'#a78bfa'},{key:'ROLLING_KALMAN',label:'Rolling Kalman',color:'#e5b844'},{key:'ROLLING_ADAPTIVE',label:'Rolling adaptive Kalman',color:'#38bdf8'},{key:'LAST_PRICE',label:'Last price baseline',color:'#8996a9'}].map(v=>({...v,prices:rows.map(r=>r.predictions[v.key])})).filter(v=>v.prices.every(p=>Number.isFinite(p)&&p>0)):[];
 return {item,data,m,rows,origin,ref,step,first,ready,models,cadence,targets:ready?rows.map(r=>Date.parse(r.target)/1000):[]};
}
function resolveRollingModel(rolling,selected,automatic){
 const available=k=>rolling.models.some(m=>m.key===k);
 const qualified=rolling.data?.selection?.model;
 const preliminary=rolling.data?.selection?.preliminary_model;
 if(automatic){
  if(available(qualified))return {key:qualified,status:'Qualified research model'};
  if(available(preliminary))return {key:preliminary,status:'Preliminary · not strictly qualified'};
  const key=['ROLLING_LEARNED','ROLLING_ADAPTIVE','ROLLING_KALMAN','LAST_PRICE'].find(available);
  return {key,status:key?'Unqualified research fallback · no validated winner':'Waiting for current forecast'};
 }
 const key=selected==='AUTO_BEST'?qualified:selected==='AUTO_PRELIMINARY'?preliminary:selected;
 return {key,status:available(key)?(selected==='AUTO_BEST'?'Qualified research model':selected==='AUTO_PRELIMINARY'?'Preliminary research only':'Manual research model'):'No eligible or available model'};
}
function RollingForecast({tf,now,standard,standardOrigin,mode,rolling,selected,setSelected,automatic}){
 const {item,data,m,rows,origin,ref,step,first,ready,models}=rolling;
 const [compare,setCompare]=useState(false),[copy,setCopy]=useState('');
 const choice=resolveRollingModel(rolling,selected,automatic),resolved=choice.key;
 const model=models.find(v=>v.key===resolved),projected=model?model.prices.map((close,i)=>({open:i?model.prices[i-1]:ref,close})):[];
 const targets=ready?rows.map(r=>Date.parse(r.target)/1000):[];
 const phase=ready?(origin%step)/60:null;
 const state=item?.error?'API unavailable':ready?'Current '+rolling.cadence+'-minute forecast':m?.status==='RECORDED'?'Awaiting current forecast boundary':words(m?.status??'Loading');
 async function copyPrice(v){try{await navigator.clipboard.writeText(v.toFixed(2));setCopy('Copied '+v.toFixed(2))}catch{setCopy('Copy manually: '+v.toFixed(2))}}
 const comparable=mode==='compare'&&ready&&standardOrigin/1000===first-step;
 return <section style={{border:'1px solid #354154',borderRadius:8,padding:14,margin:'12px 0'}}>
 <div className="heading"><div><h3>V26 · Rolling forecast · {tf}</h3><small>Refresh every {rolling.cadence} minute(s) · five aligned {tf} closing targets</small></div><strong>{state}</strong></div>
 <div className="dc-controls">{!automatic&&<label>Rolling model <select value={selected} onChange={e=>setSelected(e.target.value)}><option value="AUTO_BEST">Auto · best qualified rolling model</option><option value="AUTO_PRELIMINARY">Auto · preliminary leader (experimental)</option><option value="ROLLING_CORRECTED">Bias-corrected ensemble · V26.8</option><option value="ROLLING_REGIME">Regime ensemble · V26.7</option><option value="ROLLING_HORIZON">Horizon selector · V26.6</option><option value="ROLLING_RIDGE">Rolling Ridge · V26.3</option><option value="ROLLING_LEARNED">Learned rolling ensemble · V26.2</option><option value="ROLLING_ADAPTIVE">Rolling adaptive Kalman</option><option value="ROLLING_KALMAN">Rolling Kalman</option><option value="LAST_PRICE">Last price baseline</option></select></label>}<label><input type="checkbox" checked={compare} onChange={e=>setCompare(e.target.checked)}/> Compare rolling models</label></div>
 <div className="dc-grid"><Metric label="Verified M1 history" value={(m?.available??'—')+' / '+(m?.required??60)}/><Metric label="Last forecast origin" value={ready?stamp(rows[0].origin):'—'}/><Metric label="First target in" value={ready?((first-origin)/60)+' min from origin':'—'}/><Metric label="Recorded origins" value={data?.recorded_origins??'—'}/></div>
 {model&&<ForecastZoom model={model} projected={projected} reference={ref} models={models} tf={tf} step={step} origin={origin} targets={targets} padding={.2} compare={compare} bands={projected.map((p,i)=>data?.ranges?.[String(i+1)]?.[resolved]??null)} onCopy={copyPrice}/>}
 <small role="status">{copy}</small><p>{choice.status}</p>
 {ready&&<div className="dc-table"><table><thead><tr><th>Target close (local)</th><th>Minutes from M1 origin</th><th>Rolling Kalman</th><th>Rolling adaptive</th><th>Rolling Ridge</th>{mode==='compare'&&<><th>Standard Kalman</th><th>Standard Ridge</th></>}</tr></thead><tbody>{rows.map((r,i)=><tr key={r.horizon}><td>{stamp(r.target)}</td><td>{(targets[i]-origin)/60}</td><td>{fmt(r.predictions.ROLLING_KALMAN)}</td><td>{fmt(r.predictions.ROLLING_ADAPTIVE)}</td><td>{fmt(r.predictions.ROLLING_RIDGE)}</td>{mode==='compare'&&<><td>{comparable?fmt(standard.find(v=>v.key==='original')?.prices[i]):'—'}</td><td>{comparable?fmt(standard.find(v=>v.key==='ridge')?.prices[i]):'—'}</td></>}</tr>)}</tbody></table></div>}
 <h3>V26.4 · Automatic model selection · rolling only</h3><p>Preliminary leader: {data?.selection?.preliminary_model??'None'} · minimum 10 matched paths; same error and direction gates as strict mode, without the five-date requirement.</p>
 <div className="dc-grid"><Metric label="Selection status" value={words(data?.selection?.status??'Awaiting evidence')}/><Metric label="Qualified model" value={data?.selection?.model??'None'}/><Metric label="Nonoverlapping five-close paths" value={(data?.selection?.paths??'—')+' / 30'}/><Metric label="Distinct UTC dates" value={(data?.selection?.dates??'—')+' / 5'}/></div>
 <div className="dc-table"><table><thead><tr><th>Compared model</th><th>MAE bps</th><th>Direction accuracy</th><th>Gate</th></tr></thead><tbody>{(data?.selection?.candidates??[]).map(v=><tr key={v.model}><td>{words(v.model)}</td><td>{fmt(v.mae_bps)}</td><td>{pct(v.direction_accuracy)}</td><td>{v.eligible?'Passes performance gates':'Below performance gates'}</td></tr>)}</tbody></table></div>
 <small>Matched current minute phase and cadence, complete five-close paths, minimum 30 nonoverlapping paths across 5 UTC dates; at least 1% lower MAE than last price and 50% directional accuracy. Current Ridge artifact only; ensemble post-warmup only. Optional experts without sufficient common history may be excluded. Strict mode withholds bodies until qualified; preliminary mode requires at least 10 paths and passing performance gates. This is a descriptive selection rule, not proven future superiority.</small>
 <h3>V26.9 · Recorded interval coverage</h3>
 <div className="dc-table"><table><thead><tr><th>Horizon</th><th>Completed intervals</th><th>Dates</th><th>Observed coverage</th><th>Below</th><th>Above</th><th>Mean width bps</th></tr></thead><tbody>{(data?.coverage??[]).map(v=>{const z=(phase===null?v:v.phases?.find(p=>p.minute_phase===phase))?.models?.[resolved];return <tr key={v.horizon}><td>+{v.horizon}</td><td>{z?.n??0}</td><td>{z?.dates??0}</td><td>{pct(z?.coverage)}</td><td>{z?.below??'—'}</td><td>{z?.above??'—'}</td><td>{fmt(z?.mean_width_bps)}</td></tr>})}</tbody></table></div>
 <small>Nominal target 80%. Only intervals stored before issuance are evaluated. Nonoverlapping windows, selected cadence and phase; pooled across model states and artifacts. No historical reconstruction. Small samples are not proof of calibration.</small>
 <h3>V26.8 · Signed prediction error correction</h3>
 <div className="dc-table"><table><thead><tr><th>Horizon</th><th>Evidence</th><th>Dates</th><th>Status</th><th>Estimated bias bps</th><th>Applied adjustment bps</th><th>Original close</th><th>Corrected close</th></tr></thead><tbody>{ready?rows.map(r=>{const z=r.learning?.bias_correction;return <tr key={r.horizon}><td>+{r.horizon}</td><td>{z?.n??'—'} / 30</td><td>{z?.dates??'—'} / 5</td><td>{words(z?.status)}</td><td>{fmt(z?.raw_bias_bps)}</td><td>{fmt(z?.adjustment_bps)}</td><td>{fmt(r.predictions.ROLLING_REGIME)}</td><td>{fmt(r.predictions.ROLLING_CORRECTED)}</td></tr>}):null}</tbody></table></div>
 <small>Signed actual minus predicted error; positive bias estimate raises the forecast. Uses prior completed nonoverlapping outcomes of the same timeframe, horizon, phase and base adaptation state (same regime when active). Correction shrinks toward zero and is capped at ±10 bps. Until 30 outcomes across 5 dates, uses the uncorrected forecast.</small>
 <details><summary>Active correction only · matched forward evidence</summary><div className="dc-table"><table><thead><tr><th>Horizon</th><th>Completed</th><th>Corrected MAE bps</th><th>Original MAE bps</th><th>Baseline MAE bps</th></tr></thead><tbody>{(data?.stats??[]).map(v=>{const q=(phase===null?v:v.phases?.find(z=>z.minute_phase===phase))?.bias_active_matched;return <tr key={v.horizon}><td>+{v.horizon}</td><td>{q?.ROLLING_CORRECTED?.n??0}</td><td>{fmt(q?.ROLLING_CORRECTED?.mae_bps)}</td><td>{fmt(q?.ROLLING_REGIME?.mae_bps)}</td><td>{fmt(q?.LAST_PRICE?.mae_bps)}</td></tr>})}</tbody></table></div><small>Fallback excluded. Descriptive overlapping outcomes, not independent evidence of trading performance.</small></details>
 <h3>V26.7 · Regime-aware ensemble</h3>
 <div className="dc-table"><table><thead><tr><th>Horizon</th><th>Market regime</th><th>Evidence</th><th>Dates</th><th>State</th><th>Local influence</th><th>Kalman</th><th>Adaptive</th><th>Last price</th></tr></thead><tbody>{ready?rows.map(r=>{const z=r.learning?.regime_ensemble;return <tr key={r.horizon}><td>+{r.horizon}</td><td>{words(z?.regime)}</td><td>{z?.n??'—'} / 30</td><td>{z?.dates??'—'} / 5</td><td>{words(z?.status)}</td><td>{pct(z?.local_strength)}</td>{['ROLLING_KALMAN','ROLLING_ADAPTIVE','LAST_PRICE'].map(k=><td key={k}>{pct(z?.weights?.[k])}</td>)}</tr>}):null}</tbody></table></div>
 <small>Same regime, timeframe, horizon and minute phase; at least 30 nonoverlapping outcomes across 5 dates before local adaptation. Otherwise the existing global ensemble is used. Historical regimes are not reconstructed. Ridge and the horizon selector remain independent.</small>
 <details><summary>Regime adaptation only · matched forward evidence</summary><div className="dc-table"><table><thead><tr><th>Horizon</th><th>Completed</th><th>Regime MAE bps</th><th>Global MAE bps</th><th>Baseline MAE bps</th></tr></thead><tbody>{(data?.stats??[]).map(v=>{const q=(phase===null?v:v.phases?.find(z=>z.minute_phase===phase))?.regime_active_matched;return <tr key={v.horizon}><td>+{v.horizon}</td><td>{q?.ROLLING_REGIME?.n??0}</td><td>{fmt(q?.ROLLING_REGIME?.mae_bps)}</td><td>{fmt(q?.ROLLING_LEARNED?.mae_bps)}</td><td>{fmt(q?.LAST_PRICE?.mae_bps)}</td></tr>})}</tbody></table></div><small>Active adaptation only; fallback rows excluded. Overlapping outcomes are descriptive.</small></details>
 <h3>V26.6 · Horizon-specific forecast policy</h3>
 <div className="dc-table"><table><thead><tr><th>Horizon</th><th>Selected expert</th><th>Evidence gate</th><th>Recorded composite close</th></tr></thead><tbody>{ready?rows.map(r=><tr key={r.horizon}><td>+{r.horizon}</td><td>{words(r.learning?.horizon_selector?.selected)}</td><td>{words(r.learning?.horizon_selector?.status)}</td><td>{fmt(r.predictions.ROLLING_HORIZON)}</td></tr>):null}</tbody></table></div>
 {ready&&rows.map(r=><details key={r.horizon}><summary>+{r.horizon} expert evidence</summary><div className="dc-table"><table><thead><tr><th>Expert</th><th>n</th><th>Dates</th><th>MAE bps</th><th>Matched baseline MAE</th><th>Direction</th><th>Eligible</th></tr></thead><tbody>{(r.learning?.horizon_selector?.candidates??[]).map(c=><tr key={c.model}><td>{words(c.model)}</td><td>{c.n}</td><td>{c.dates}</td><td>{fmt(c.mae_bps)}</td><td>{fmt(c.baseline_mae_bps)}</td><td>{pct(c.direction_accuracy)}</td><td>{c.eligible?'Yes':'No'}</td></tr>)}</tbody></table></div></details>)}
 <small>Each horizon independently requires 30 nonoverlapping outcomes across 5 dates, 1% relative improvement over its matched last-price baseline and 50% directional accuracy. The selector ranks relative improvement across expert-specific samples, not a fully common cohort. Baseline fallback is a flat reference forecast, not an AI directional signal. The composite is recorded before outcomes and evaluated separately. It does not replace strict automatic selection.</small>
 <h3>V26.3 · Dedicated Rolling Ridge</h3>
 <div className="dc-grid"><Metric label="Trainer status" value={words(data?.ridge?.status??'WAITING_FOR_TRAINER')}/><Metric label="Artifact" value={data?.ridge?.artifact_id?.slice(0,12)??'—'}/><Metric label="Trained at" value={stamp(data?.ridge?.created_at)}/><Metric label="Issued artifact" value={ready?(rows[0]?.learning?.ridge_artifact?.slice(0,12)??'Waiting for eligible artifact'):'—'}/></div>
 {data?.ridge?.detail&&<small>{data.ridge.detail}</small>}
 {selected==='ROLLING_RIDGE'&&!model&&<p>Rolling Ridge is not available for the current forecast boundary. Other rolling models remain independent.</p>}
 <details><summary>Ridge chronological holdout diagnostics</summary><div className="dc-table"><table><thead><tr><th>Horizon</th><th>Train</th><th>Test</th><th>Ridge MAE bps</th><th>Last price MAE bps</th><th>Direction accuracy</th></tr></thead><tbody>{[1,2,3,4,5].map(h=>{const d=data?.ridge?.diagnostics?.[tf+'/'+h];return <tr key={h}><td>+{h}</td><td>{d?.train_n??'—'}</td><td>{d?.test_n??'—'}</td><td>{fmt(d?.mae_bps)}</td><td>{fmt(d?.baseline_mae_bps)}</td><td>{pct(d?.direction_accuracy)}</td></tr>})}</tbody></table></div><small>Historical holdout before final refit. Not live accuracy. Forward results below use forecasts recorded before outcomes, pooled across Ridge artifacts.</small></details>
 <RollingReview data={data} selected={resolved} tf={tf}/>
 <h3>V26.2 · Learning weights at issuance</h3>
 {ready&&rows.some(r=>r.learning)?<div className="dc-table"><table><thead><tr><th>Horizon</th><th>Evidence</th><th>Kalman</th><th>Adaptive</th><th>Last price</th><th>Learned close</th></tr></thead><tbody>{rows.map(r=><tr key={r.horizon}><td>+{r.horizon}</td><td>{r.learning?.n??0} / {data.learning_minimum??30} · {(r.learning?.n??0)>=(data.learning_minimum??30)?'Adaptive':'Warmup'}</td>{['ROLLING_KALMAN','ROLLING_ADAPTIVE','LAST_PRICE'].map(k=><td key={k}>{pct(r.learning?.weights?.[k])}</td>)}<td>{fmt(r.predictions.ROLLING_LEARNED)}</td></tr>)}</tbody></table></div>:<small>Waiting for first ensemble issuance.</small>}
 <small>Separate evidence for each timeframe, horizon and minute phase. Equal weights below 30 completed outcomes; afterward discounted error weighting with a 2% minimum per expert. Weights are recorded before outcomes and never rewritten.</small>
 <h3>Forward accuracy · {phase===null?'all phases':'minute phase '+phase}</h3><div className="dc-table"><table><thead><tr><th>Aligned horizon</th><th>Completed</th><th>Directional accuracy</th><th>MAE bps</th><th>Last price MAE bps</th></tr></thead><tbody>{(data?.stats??[]).map(v=>{const scope=phase===null?v:v.phases?.find(z=>z.minute_phase===phase);const metrics=resolved==='ROLLING_CORRECTED'?scope?.bias_matched:resolved==='ROLLING_REGIME'?scope?.regime_matched:resolved==='ROLLING_HORIZON'?scope?.horizon_matched:resolved==='ROLLING_RIDGE'?scope?.ridge_matched:resolved==='ROLLING_LEARNED'?scope?.learned_matched:scope?.models;const q=metrics?.[resolved];return <tr key={v.horizon}><td>{v.horizon}</td><td>{q?.n??0}</td><td>{pct(q?.direction_accuracy)}</td><td>{fmt(q?.mae_bps)}</td><td>{fmt(metrics?.LAST_PRICE?.mae_bps)}</td></tr>})}</tbody></table></div>
 <small>Experimental rolling Kalman, ensemble and dedicated Ridge; standard Ridge, DQN and V9 remain unchanged. First target may be less than one full timeframe away. Candle bodies are illustrative close-to-close projections from the M1 reference, not predicted OHLC. Accuracy is descriptive; overlapping outcomes are not independent. Existing standard decisions remain unchanged.</small>
 </section>;
}
function useChartPositions(){
 const [state,setState]=useState(null);
 useEffect(()=>{const c=new AbortController();let busy=false;
 async function poll(){if(busy)return;busy=true;try{const r=await fetch('/api/chart-positions',{cache:'no-store',signal:AbortSignal.any([c.signal,AbortSignal.timeout(5000)])});if(!r.ok)throw Error();const data=await r.json();if(!c.signal.aborted)setState({...data,fetched:Date.now()})}catch{if(!c.signal.aborted)setState({status:'API_UNAVAILABLE',positions:[],fetched:Date.now()})}finally{busy=false}}
 poll();const timer=setInterval(poll,3000);return()=>{c.abort();clearInterval(timer)}
 },[]);return state;
}
function ForecastAccuracy({model,tf,shadow,source,v9Source}){
 const rows=[1,2,3,4,5].map(h=>{
  if(model.key==='ridge'||model.key==='original'){
   const v=shadow?.stats?.find(r=>r.horizon===h);
   return {h,n:v?.n,accuracy:model.key==='ridge'?v?.ridge_accuracy:v?.original_accuracy,mae:model.key==='ridge'?v?.ridge_mae:v?.original_mae};
  }
  const v=source?.artifact_id&&source.artifact_id===v9Source?.artifact_id?v9Source?.cohorts?.CORE?.horizons?.find(r=>r.horizon===h)?.post_warmup_metrics?.V9_ADAPTIVE:null;
  return {h,n:v?.n,accuracy:Number.isFinite(v?.direction_accuracy)?100*v.direction_accuracy:null,mae:v?.mae};
 });
 return <details style={{margin:'10px 0'}}><summary>{model.label} · {tf} recorded directional accuracy</summary><div className="dc-table"><table><thead><tr><th>Horizon</th><th>Completed forecasts</th><th>Direction accuracy</th><th>MAE USD/oz</th></tr></thead><tbody>{rows.map(v=><tr key={v.h}><td>+{v.h*frames[tf]/60}m</td><td>{v.n??'—'}</td><td>{Number.isFinite(v.accuracy)?fmt(v.accuracy)+'%':'—'}</td><td>{fmt(v.mae)}</td></tr>)}</tbody></table></div><small>{model.key==='v9'?'CORE post-warmup, matching recorded artifact.':'Matched recorded Ridge/original shadow history across versions, latest 2000 outcomes per horizon; calculated chart Kalman may differ from stored original.'} Direction accuracy is not trade win rate or confidence for this forecast.</small></details>
}
function Outlook({bars,rows,setup,overlays,missing,tf,now,plan,setPlan,onNewData,shadow,source,v9Source,mode,rolling,rollingSelected,selectRolling,forecastModel,selectForecastModel,automatic}){
 const live=useLiveChart(tf),positions=useChartPositions();
 const [showPositions,setShowPositions]=useState(()=>{try{return localStorage.getItem('decision-center-positions')!=='0'}catch{return true}});
 function togglePositions(v){setShowPositions(v);try{localStorage.setItem('decision-center-positions',v?'1':'0')}catch{}}
 const positionFresh=positions?.status==='CONNECTED'&&now-positions.fetched<=10000&&positions.age_seconds+Math.max(0,now-positions.fetched)/1000<=45;
 const openPositions=positionFresh?(positions.positions??[]):[];

 const [forecastView,setForecastView]=useState(()=>{try{const v=JSON.parse(localStorage.getItem('decision-center-forecast-view-v1')||'{}');return {bodies:v.bodies!==false,lines:v.lines!==false,zoom:v.zoom!==false,compare:v.compare===true,ranges:v.ranges!==false,padding:[.1,.2,.4,.8].includes(v.padding)?v.padding:.2}}catch{return {bodies:true,lines:true,zoom:true,compare:false,ranges:true,padding:.2}}});
 function forecastOption(k,v){setForecastView(p=>{const next={...p,[k]:v};try{localStorage.setItem('decision-center-forecast-view-v1',JSON.stringify(next))}catch{}return next})}

 const observed=useRef(null);
 useEffect(()=>{const q=live.latency;if(!q)return;const key=[q.closed_origin,q.forecast_origin].join('/');if(observed.current!==null&&observed.current!==key)onNewData();observed.current=key},[live.latency?.closed_origin,live.latency?.forecast_origin]);
 const [showLive,setShowLive]=useState(()=>{try{return localStorage.getItem('decision-center-live-v1')!=='0'}catch{return true}});
 function toggleLive(on){setShowLive(on);try{localStorage.setItem('decision-center-live-v1',on?'1':'0')}catch{}}

 const [plannerOpen,setPlannerOpen]=useState(false),[pick,setPick]=useState(null);
 const estimate=riskEstimate(plan);
 function editPlan(k,v){setPlan(p=>({...p,[k]:v}))}
 function choosePrice(p){if(!pick)return;editPlan(pick,p.toFixed(2));setPick(null)}

 const [tech,setTech]=useState(()=>{try{const v=JSON.parse(localStorage.getItem('decision-center-tech-v1')||'{}');return {sr:v.sr!==false,ema20:v.ema20!==false,ema50:v.ema50===true,ema200:v.ema200===true,rsi:v.rsi===true,macd:v.macd===true}}catch{return {sr:true,ema20:true,ema50:false,ema200:false,rsi:false,macd:false}}});
 function toggleTech(key,on){setTech(v=>{const next={...v,[key]:on};try{localStorage.setItem('decision-center-tech-v1',JSON.stringify(next))}catch{}return next})}
 const [count,setCount]=useState(48),[anchor,setAnchor]=useState(null),[cursor,setCursor]=useState(null);
 const drag=useRef(null),svgRef=useRef(null),copyTimer=useRef(null),copyAttempt=useRef(0);
 const [copyStatus,setCopyStatus]=useState('');
 useEffect(()=>()=>{clearTimeout(copyTimer.current);copyAttempt.current++},[]);
 const valid=bars.filter(b=>[b.time,b.open,b.high,b.low,b.close].every(Number.isFinite)&&b.low>0&&b.low<=Math.min(b.open,b.close)&&b.high>=Math.max(b.open,b.close));
 const n=valid.length,end=anchor===null?n:Math.max(Math.min(n,count),valid.filter(b=>b.time<=anchor).length),start=Math.max(0,end-count),history=valid.slice(start,end);
 const atLatest=anchor===null||end===n;
 const maxCount=Math.max(12,Math.min(180,n));
 function zoom(delta){setCount(v=>Math.max(12,Math.min(maxCount,Math.round(v*delta))));setCursor(null)}
 function pan(delta){const next=Math.max(Math.min(n,count),Math.min(n,end+delta));setAnchor(next>=n?null:valid[next-1]?.time??null);setCursor(null)}
 function point(e){const svg=svgRef.current,m=svg?.getScreenCTM();if(!m)return null;const p=svg.createSVGPoint();p.x=e.clientX;p.y=e.clientY;return p.matrixTransform(m.inverse())}
 useEffect(()=>{const el=svgRef.current;if(!el)return;function wheel(e){e.preventDefault();if(e.shiftKey)pan(e.deltaY>0?-Math.max(1,Math.round(count/8)):Math.max(1,Math.round(count/8)));else zoom(e.deltaY>0?1.2:.83)}el.addEventListener('wheel',wheel,{passive:false});return()=>el.removeEventListener('wheel',wheel)},[n,end,count,anchor]);

 if(!history.length)return <p>Waiting for closed {tf} bars.</p>;
 const q=live.quote,quoteAge=q?Math.max(0,now-q.received)/1000+q.server_time-q.quote_time:Infinity;
 const freshQuote=live.status==='LIVE'&&q&&now-q.received<=10000&&quoteAge<=30;
 const liveQuote=atLatest&&showLive&&freshQuote?q:null;
 const lastClosed=history.at(-1),step=frames[tf];
 const currentBucket=Math.floor((q?q.server_time+Math.max(0,now-q.received)/1000:now/1000)/step)*step;
 const quoteNow=q?q.server_time+Math.max(0,now-q.received)/1000:now/1000;
 const forming=liveQuote&&live.candle&&live.candle.time<=quoteNow&&quoteNow<live.candle.time+step&&(live.candle.exact||live.candle.time===currentBucket)&&live.candle.time===lastClosed.time+step?live.candle:null;
 const reference=history.at(-1).close,prices=atLatest&&rows.length===5?rows.map(r=>r.decision.v9_price):[];
 const visibleOverlays=atLatest?overlays:[];
 const candleModels=[...visibleOverlays,...(prices.length===5?[{key:'v9',label:'V9 / V11',color:'#38bdf8',prices}]:[])];
 const rollingAligned=atLatest&&mode!=='standard'&&rolling.ready&&lastClosed.time+step===rolling.first-step;
 const rollingModels=rollingAligned?rolling.models:[];
 const choice=resolveRollingModel(rolling,rollingSelected,automatic);
 const rollingModel=rollingModels.find(v=>v.key===choice.key);
 const candleModel=mode!=='standard'?rollingModel:candleModels.find(v=>v.key===forecastModel&&v.prices.length===5&&v.prices.every(p=>Number.isFinite(p)&&p>0));
 const forecastReference=mode!=='standard'&&rollingModel?rolling.ref:reference;
 const projected=candleModel?candleModel.prices.map((close,i)=>({open:i?candleModel.prices[i-1]:forecastReference,close})):[];
 const bands=mode!=='standard'&&rollingModel&&forecastView.ranges?projected.map((p,i)=>rolling.data?.ranges?.[String(i+1)]?.[rollingModel.key]??null):[];
 const drawBodies=forecastView.bodies&&projected.length===5;
 const levels=atLatest&&setup?.action?[['Entry low',setup.entry_low,'#76a5ef'],['Entry high',setup.entry_high,'#76a5ef'],['Stop',setup.stop,'#f05268'],['Target',setup.target,'#20c997']]:[];
 const techRows=technicalSeries(valid.slice(0,end),frames[tf]).slice(start,end);
 const structure=priorLevels(valid,end,frames[tf]);
 const oscillators=tech.rsi||tech.macd?oscillatorSeries(valid.slice(0,end),frames[tf]).slice(start,end):[];
 const emaLines=TECH.slice(1).map(([key,label,color])=>({key,label,color,values:techRows.map(v=>v[key]??null)}));
 const manualLevels=plannerOpen? [['Manual entry',plan.entry,'#60a5fa'],['Manual stop',plan.stop,'#fb7185'],['Manual target',plan.target,'#34d399']].filter(v=>v[1].trim()!==''&&Number.isFinite(Number(v[1]))&&Number(v[1])>0).map(([label,p,color])=>[label,Number(p),color]):[];
 const positionLevels=atLatest&&showPositions?openPositions.flatMap(p=>[['Entry',p.entry,'#a78bfa'],['SL',p.sl,'#fb7185'],['TP',p.tp,'#34d399']].filter(v=>Number.isFinite(v[1])&&v[1]>0).map(([label,price,color])=>({label,price,color,ticket:p.ticket,side:p.side,volume:p.volume}))):[];
 const all=[...bands.flatMap(v=>v?[v.lower,v.upper]:[]),...projected.flatMap(p=>[p.open,p.close]),...positionLevels.map(v=>v.price),...(liveQuote?[liveQuote.bid,liveQuote.ask]:[]),...(forming?[forming.low,forming.high]:[]),...manualLevels.map(v=>v[1]),...emaLines.filter(v=>tech[v.key]).flatMap(v=>v.values),...(tech.sr?structure.map(v=>v[1]):[]),...history.flatMap(b=>[b.low,b.high]),...prices,...visibleOverlays.flatMap(v=>v.prices),...levels.map(v=>v[1])].filter(Number.isFinite);
 const min=Math.min(...all),max=Math.max(...all),pad=Math.max((max-min)*.08,.01),lo=min-pad,hi=max+pad;
 const split=atLatest?645:900,dx=51,span=split-14,bodyWidth=Math.max(2,Math.min(12,span/Math.max(1,history.length)*.62));
 const y=p=>20+(hi-p)/(hi-lo)*240,x=i=>14+i*span/Math.max(1,history.length-1);
 const priceAt=p=>hi-(p.y-20)/240*(hi-lo);
 const inPlot=p=>!!p&&p.x>=14&&p.x<=(atLatest?915:split)&&p.y>=20&&p.y<=260;
 async function copyPrice(p){
  if(!inPlot(p))return;
  return copyExact(priceAt(p));
 }
 async function copyExact(value){
  if(!Number.isFinite(value))return;
  const price=value.toFixed(2),attempt=++copyAttempt.current;
  clearTimeout(copyTimer.current);setCopyStatus('');
  try{
   if(!navigator.clipboard?.writeText)throw Error('Clipboard unavailable');
   await navigator.clipboard.writeText(price);
   if(attempt!==copyAttempt.current)return;
   setCopyStatus('Copied price: '+price);
  }catch{
   if(attempt!==copyAttempt.current)return;
   setCopyStatus('Clipboard unavailable. Price: '+price+' — copy manually.');
  }
  copyTimer.current=setTimeout(()=>{if(attempt===copyAttempt.current)setCopyStatus('')},4000);
 }
 const hover=cursor&&forming&&Math.abs(cursor.x-(split+dx-(drawBodies?11:0)))<=(drawBodies?7:Math.max(8,bodyWidth))?{...forming,source:forming.exact?'MT5 CopyRates · forming':'Sampled Bid · provisional'}:cursor&&cursor.x>=14&&cursor.x<=split?history[Math.max(0,Math.min(history.length-1,Math.round((cursor.x-14)/span*(history.length-1))))]:null;
 const remaining=atLatest&&history.at(-1).source==='ea_utc'?((history.at(-1).time+2*frames[tf])*1000-now):null;
 const countdown=remaining!==null&&remaining>=0&&remaining<=frames[tf]*1000?Math.floor(remaining/60000)+':'+String(Math.floor(remaining/1000)%60).padStart(2,'0'):'Awaiting current data';
 return <><div className="dc-controls"><button onClick={()=>zoom(.8)} aria-label="Zoom in">− bars / Zoom in</button><button onClick={()=>zoom(1.25)} aria-label="Zoom out">+ bars / Zoom out</button><button disabled={start===0} onClick={()=>pan(-Math.max(1,Math.round(count/4)))}>← Earlier</button><button disabled={atLatest} onClick={()=>pan(Math.max(1,Math.round(count/4)))}>Later →</button><button onClick={()=>{setAnchor(null);setCount(48);setCursor(null)}}>Reset / Latest</button><small>{history.length} of {n} bars · {atLatest?'Latest':'Historical view'} · Next close: {countdown}</small></div>
 <div className="dc-controls">{[...TECH,['rsi','RSI 14','#a78bfa'],['macd','MACD','#38bdf8']].map(([key,label,color])=><label key={key} style={{color}}><input type="checkbox" checked={tech[key]} onChange={e=>toggleTech(key,e.target.checked)}/> {label}</label>)}</div>
 <div className="dc-controls" aria-label="Live market display">
  <label><input type="checkbox" checked={showLive} onChange={e=>toggleLive(e.target.checked)}/> Live Bid / Ask and forming candle</label>
  {showLive&&<><small style={{color:freshQuote?'#34d399':'#f59e0b'}}>{freshQuote?'MT5 quote · '+Math.floor(quoteAge)+'s old':live.status==='LIVE'?'Quote stale':words(live.status)}</small>{freshQuote&&<><button style={{color:'#34d399'}} onClick={()=>void copyExact(q.bid)}>Bid {fmt(q.bid)} · Copy</button><button style={{color:'#60a5fa'}} onClick={()=>void copyExact(q.ask)}>Ask {fmt(q.ask)} · Copy</button><small>Spread {fmt(q.ask-q.bid)} · {new Date(q.quote_time*1000).toLocaleTimeString()}</small></>}{atLatest&&!forming&&freshQuote&&<small>Awaiting matching forming-candle interval</small>}</>}
 </div>
 <div className="dc-controls"><small>Forming source: {forming?.exact?'MT5 CopyRates':forming?'Sampled Bid fallback':'Unavailable'} · Closed receipt delay {fmt(live.latency?.closed_receipt_delay)} s · {tf==='M15'?'RL forecast issue delay '+fmt(live.latency?.forecast_issue_delay)+' s (last recorded origin)':'RL latency available on M15'}</small></div>
 <div className="dc-controls">{!automatic&&<label>Predicted candle bodies <select value={mode==='standard'?forecastModel:rollingSelected} onChange={e=>e.target.value==='AUTO_PRELIMINARY'||e.target.value==='AUTO_BEST'||e.target.value.startsWith('ROLLING_')||e.target.value==='LAST_PRICE'?selectRolling(e.target.value):selectForecastModel(e.target.value)}>
 <optgroup label="Standard · timeframe close">{[['original','Original Kalman'],['ridge','Ridge'],['v9','V9 / V11']].map(([k,l])=>{const stat=shadow?.timeframe===tf?shadow?.stats?.find(v=>v.horizon===1):null;const acc=k==='original'?stat?.original_accuracy:k==='ridge'?stat?.ridge_accuracy:null;return <option key={k} value={k} disabled={k==='v9'&&tf!=='M15'}>{l}{k==='v9'&&tf!=='M15'?' · M15 only':stat?.n>=30&&Number.isFinite(acc)?' · +1 '+acc.toFixed(1)+'% (n='+stat.n+')':''}{k==='v9'&&tf!=='M15'?'':candleModels.some(v=>v.key===k)?' · ready':mode==='standard'?' · awaiting / hidden':''}</option>})}</optgroup>
 <optgroup label="Rolling · M5 / M15"><option value="AUTO_PRELIMINARY" disabled={!["M5","M15"].includes(tf)}>Auto · preliminary leader (experimental)</option><option value="AUTO_BEST" disabled={!["M5","M15"].includes(tf)}>Auto · best qualified rolling model</option>{[['ROLLING_CORRECTED','Bias-corrected ensemble · V26.8'],['ROLLING_REGIME','Regime ensemble · V26.7'],['ROLLING_HORIZON','Horizon selector · V26.6'],['ROLLING_KALMAN','Rolling Kalman'],['ROLLING_ADAPTIVE','Rolling Adaptive Kalman'],['ROLLING_LEARNED','Learned Ensemble · V26.2'],['ROLLING_RIDGE','Rolling Ridge · V26.3'],['LAST_PRICE','Last Price baseline']].map(([k,l])=>{const stat=rolling.data?.timeframe===tf?rolling.data?.stats?.find(v=>v.horizon===1)?.models?.[k]:null;return <option key={k} value={k} disabled={!['M5','M15'].includes(tf)}>{l}{stat?.n>=30&&Number.isFinite(stat.direction_accuracy)?' · +1 '+pct(stat.direction_accuracy)+' (n='+stat.n+')':''}{rollingModels.some(v=>v.key===k)?' · ready':mode!=='standard'?(k==='ROLLING_RIDGE'&&rolling.data?.ridge?.status?' · '+words(rolling.data.ridge.status):' · awaiting'):''}</option>})}</optgroup>
 <optgroup label="Display"><option value="none">Lines only</option></optgroup></select></label>}<small>{!atLatest?'Hidden in historical view':mode!=='standard'?(rollingModel?rollingModel.label+' · '+choice.status+' · M1 origin '+stamp(new Date(rolling.origin*1000).toISOString()):(rollingSelected==='AUTO_BEST'||rollingSelected==='AUTO_PRELIMINARY'?'Auto: '+(!rollingAligned?'Waiting for current forecast':rolling.data?.selection?.candidates?.length?'No eligible model / insufficient qualification':words(rolling.data?.selection?.status??'Awaiting evidence')):'Waiting for current aligned rolling forecast')):forecastModel==='none'?'Forecast lines only':candleModel?candleModel.label+' · 5 projected closes':'Selected forecast unavailable or overlay disabled'}</small><small>Accuracy labels: recorded +1 direction accuracy, n≥30; not trade win probability. Rolling statistics use the selected cadence; standard Kalman statistics use matched shadow history.</small></div>
 <div className="dc-controls"><label><input type="checkbox" checked={showPositions} onChange={e=>togglePositions(e.target.checked)}/> Show real MT5 positions</label><small>{positionFresh?openPositions.length+' open gold positions · '+words(positions.mode)+' · snapshot age '+Math.floor(positions.age_seconds+Math.max(0,now-positions.fetched)/1000)+'s':words(positions?.status==='CONNECTED'?'STALE':positions?.status??'LOADING')}</small></div>
 {showPositions&&positionFresh&&openPositions.length>0&&<div className="dc-table"><table><thead><tr>{['Ticket','Side','Lots','Entry','SL','TP','Floating P&L ('+(positions.currency??'account currency')+')'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{openPositions.map(p=><tr key={p.ticket}><td>{p.ticket}</td><td>{p.side}</td><td>{p.volume}</td>{['entry','sl','tp'].map(k=><td key={k}>{p[k]>0?<button onClick={()=>void copyExact(p[k])}>{fmt(p[k])}</button>:'Not set'}</td>)}<td style={{color:p.profit>=0?'#34d399':'#fb7185'}}>{fmt(p.profit)}</td></tr>)}</tbody></table><small>Broker-reported floating P&L, not realized profit. Lines are read-only and hidden in historical view.</small></div>}
 <div className="dc-controls" aria-label="Forecast display">{[['bodies','Show predicted candles'],['lines','Show prediction lines'],['zoom','Show forecast zoom panel'],['compare','Compare models in zoom'],['ranges','Show empirical close ranges']].map(([k,label])=><label key={k}><input type="checkbox" checked={forecastView[k]} onChange={e=>forecastOption(k,e.target.checked)}/> {label}</label>)}<label>Forecast zoom padding <select value={forecastView.padding} onChange={e=>forecastOption('padding',Number(e.target.value))}>{[.1,.2,.4,.8].map(v=><option key={v} value={v}>{v*100}%</option>)}</select></label></div>
 <div className="dc-controls" aria-label="Technical indicator values">
 {tech.sr&&(structure.length?structure.map(([label,p,color])=><button key={label} style={{color}} onClick={()=>void copyExact(p)}>{label} {fmt(p)} · Copy</button>):<small>Support / resistance: need 21 consecutive verified bars</small>)}
 {emaLines.filter(v=>tech[v.key]).map(v=><small key={v.key} style={{color:v.color}}>{v.label}: {Number.isFinite(v.values.at(-1))?fmt(v.values.at(-1)):'Warming up / data gap'}</small>)}
 </div>
 <div className="dc-controls"><button aria-expanded={plannerOpen} onClick={()=>{setPlannerOpen(v=>!v);setPick(null)}}>{plannerOpen?'Hide manual risk planner':'Open manual risk planner'}</button>{plannerOpen&&<><button aria-pressed={pick===null} onClick={()=>setPick(null)}>Copy mode</button>{[['entry','Entry'],['stop','Stop'],['target','Target']].map(([key,label])=><button key={key} className={pick===key?'active':''} aria-pressed={pick===key} onClick={()=>setPick(v=>v===key?null:key)}>Pick {label}</button>)}</>}</div>
 {mode!=='standard'&&<div className="dc-grid"><Metric label="Market regime · V26.5" value={words(rollingAligned?rolling.rows[0]?.learning?.regime?.label??'Awaiting new regime record':'Awaiting current data')} detail="Fixed causal M1 classification · research only"/><Metric label="Rolling model" value={rollingModel?.label??'No selected model'} detail={choice.status}/><Metric label="Forecast age" value={rollingAligned?Math.max(0,Math.floor((now-Date.parse(rolling.rows[0].issued_at))/1000))+'s':'—'} detail={rollingAligned?stamp(rolling.rows[0].issued_at):'No current forecast'}/><Metric label="Next forecast boundary" value={Math.max(0,Math.ceil(((Math.floor(now/(rolling.cadence*60000))+1)*rolling.cadence*60000-now)/1000))+'s'} detail="Actual issuance follows verified M1 receipt"/><Metric label="+1 recorded direction accuracy" value={pct(rollingModel?rolling.data?.ranges?.['1']?.[rollingModel.key]?.accuracy?.direction_accuracy:null)} detail={'Nonoverlapping matched outcomes: '+(rollingModel?rolling.data?.ranges?.['1']?.[rollingModel.key]?.n??0:0)}/></div>}
 {mode!=='standard'&&forecastView.ranges&&<small>Shaded ranges: nominal 80% empirical target-close errors; minimum 30 matched nonoverlapping observations per horizon. Not predicted highs/lows or guaranteed coverage. Missing ranges mean insufficient evidence.</small>}
 <small role="status">{pick?'Click a chart price to set '+pick+'; then returns to copy mode.':'Scroll to zoom · Shift-scroll or drag to pan · Click chart to copy crosshair price'}</small>
 <svg ref={svgRef} viewBox="0 0 1000 300" width="100%" role="img" aria-label={tf+" candles and experimental forecast overlays"} style={{touchAction:'pan-y',cursor:'crosshair'}}
 onPointerDown={e=>{if(e.button!==0||!e.isPrimary)return;const p=point(e);if(!inPlot(p))return;drag.current={x:p.x,end,count,clientX:e.clientX,clientY:e.clientY,id:e.pointerId,moved:false,pixelsPerBar:span/Math.max(1,history.length-1)};e.currentTarget.setPointerCapture(e.pointerId)}}
 onPointerMove={e=>{const p=point(e);if(!p)return;if(drag.current){const d=drag.current;if(d.id!==e.pointerId)return;if(Math.hypot(e.clientX-d.clientX,e.clientY-d.clientY)>5)d.moved=true;if(!d.moved){setCursor(p);return}const next=Math.max(Math.min(n,d.count),Math.min(n,d.end+Math.round((d.x-p.x)/d.pixelsPerBar)));setAnchor(next>=n?null:valid[next-1]?.time??null);setCursor(null)}else setCursor(p)}}
 onPointerUp={e=>{const d=drag.current;if(!d||d.id!==e.pointerId)return;drag.current=null;const p=point(e);if(!d.moved&&Math.hypot(e.clientX-d.clientX,e.clientY-d.clientY)<=5&&inPlot(p)){setCursor(p);if(pick)choosePrice(priceAt(p));else void copyPrice(p)}}} onPointerCancel={()=>{drag.current=null;setCursor(null)}} onLostPointerCapture={()=>{drag.current=null}} onPointerLeave={()=>{if(!drag.current)setCursor(null)}}>
  {[0,1,2,3,4].map(i=>{const p=hi-(hi-lo)*i/4;return <g key={i}><line x1="10" x2="915" y1={y(p)} y2={y(p)} stroke="#8996a9" opacity=".23"/><text x="920" y={y(p)+4} fontSize="12" fill="currentColor">{fmt(p)}</text></g>})}
  {atLatest&&(drawBodies||forecastView.lines&&candleModels.length>0)&&<g pointerEvents="none"><rect x={split+1} y="8" width={915-split-1} height="260" fill="#60a5fa" opacity=".075"/><text x={split+8} y="17" fontSize="10" fill="#93c5fd">FORECAST</text></g>}
  {history.map((b,i)=>{const c=b.close>=b.open?'#20c997':'#f05268';return <g key={b.time}><line x1={x(i)} x2={x(i)} y1={y(b.high)} y2={y(b.low)} stroke={c}/><rect x={x(i)-bodyWidth/2} y={Math.min(y(b.open),y(b.close))} width={bodyWidth} height={Math.max(1,Math.abs(y(b.open)-y(b.close)))} fill={c}/></g>})}
  {tech.sr&&structure.map(([label,p,color])=><g key={label} pointerEvents="none"><line x1="14" x2={atLatest?915:split} y1={y(p)} y2={y(p)} stroke={color} strokeWidth="1.4" strokeDasharray="7 4"/><text x="20" y={y(p)-4} fontSize="11" fill={color}>{label} {fmt(p)}</text></g>)}
  {emaLines.filter(v=>tech[v.key]).map(line=>{const segments=[];line.values.forEach((v,i)=>{if(!Number.isFinite(v))return;if(i===0||!Number.isFinite(line.values[i-1]))segments.push([]);segments.at(-1).push(x(i)+','+y(v))});return <g key={line.key} pointerEvents="none">{segments.map((points,i)=><polyline key={i} points={points.join(' ')} stroke={line.color} strokeWidth="1.5" fill="none"/>)}</g>})}
  {manualLevels.length>0&&<g pointerEvents="none">
   {estimate.distance>0&&estimate.reward>0&&<><rect x="14" width={(atLatest?915:split)-14} y={Math.min(y(Number(plan.entry)),y(Number(plan.stop)))} height={Math.abs(y(Number(plan.entry))-y(Number(plan.stop)))} fill="#fb7185" opacity=".08"/><rect x="14" width={(atLatest?915:split)-14} y={Math.min(y(Number(plan.entry)),y(Number(plan.target)))} height={Math.abs(y(Number(plan.entry))-y(Number(plan.target)))} fill="#34d399" opacity=".08"/></>}
   {manualLevels.map(([label,p,color])=><g key={label}><line x1="14" x2={atLatest?915:split} y1={y(p)} y2={y(p)} stroke={color} strokeWidth="1.7" strokeDasharray="3 3"/><text x="390" y={y(p)-4} fontSize="11" fill={color}>{label} {fmt(p)}</text></g>)}
  </g>}
  <line x1={split} x2={split} y1="8" y2="268" stroke="currentColor" opacity=".5" strokeDasharray="4 4"/>
  {levels.map(([label,p,c])=><g key={label}><line x1={split} x2="915" y1={y(p)} y2={y(p)} stroke={c} strokeDasharray="4 3"/><title>{label}: {fmt(p)}</title></g>)}
  {positionLevels.map((v,i)=><g key={v.ticket+'/'+v.label} pointerEvents="none"><line x1="14" x2="915" y1={y(v.price)} y2={y(v.price)} stroke={v.color} strokeWidth="1.5" strokeDasharray={v.label==='Entry'?'7 3':'3 3'}/><text x={Math.min(14+(i%3)*185,390)} y={Math.max(12,y(v.price)-4)} fill={v.color} fontSize="10">MT5 {v.label} {fmt(v.price)} · {v.side} {v.volume}</text></g>)}
  {forecastView.lines&&rollingModel&&<g><polyline points={[forecastReference,...rollingModel.prices].map((p,i)=>(split+i*dx)+','+y(p)).join(' ')} fill="none" stroke={rollingModel.color} strokeWidth="2.5" strokeDasharray="6 3"/><title>{rollingModel.label} · latest verified M1 reference</title></g>}
  {forecastView.lines&&prices.length===5&&<polyline points={[reference,...prices].map((p,i)=>(split+i*dx)+','+y(p)).join(' ')} fill="none" stroke="#38bdf8" strokeWidth="2" strokeDasharray="4 3"/>}
  {bands.map((v,i)=>v&&Number.isFinite(v.lower)&&Number.isFinite(v.upper)?<g key={'band'+i} pointerEvents="none"><rect x={split+(i+1)*dx-20} y={y(v.upper)} width="40" height={Math.max(1,y(v.lower)-y(v.upper))} fill="#60a5fa" opacity=".16" stroke="#60a5fa" strokeDasharray="3 3"/><title>Nominal 80% closing price range · {fmt(v.lower)} – {fmt(v.upper)} · n={v.n}</title></g>:null)}
  {drawBodies&&projected.map((p,i)=>{const c=p.close>p.open?'#20c997':p.close<p.open?'#f05268':'#8996a9',cx=split+(i+1)*dx+(i===0&&forming?11:0);return <g key={i}><rect x={cx-9} y={Math.min(y(p.open),y(p.close))} width="18" height={Math.max(1,Math.abs(y(p.open)-y(p.close)))} fill={c} fillOpacity=".85" stroke={c} strokeWidth="1.6"/><title>{candleModel.label} · +{i+1} · projected open {fmt(p.open)} · projected close {fmt(p.close)} · high/low unknown</title></g>})}
  {forecastView.lines&&visibleOverlays.map(line=><g key={line.key}><polyline points={[reference,...line.prices].map((p,i)=>(split+i*dx)+','+y(p)).join(' ')} fill="none" stroke={line.color} strokeWidth="2" strokeDasharray={line.key==='original'?'7 3':'3 3'}/>{line.prices.map((p,i)=><g key={i}><circle cx={split+(i+1)*dx} cy={y(p)} r="3" fill={line.color}/><title>{line.label} +{i+1} · {fmt(p)}</title></g>)}</g>)}
  {atLatest&&!rollingModel&&!prices.length&&visibleOverlays.length===0&&<g><text x="835" y="125" fontSize="11" fill="currentColor" textAnchor="middle">No forecast displayed</text><text x="835" y="142" fontSize="9" fill="#8996a9" textAnchor="middle">{rollingAligned?choice.status:missing}</text></g>}
  {drawBodies&&projected.map((p,i)=><text key={i} x={split+(i+1)*dx} y="279" textAnchor="middle" fontSize="9" fontWeight="bold" fill={p.close>p.open?"#20c997":p.close<p.open?"#f05268":"currentColor"}>{fmt(p.close)}</text>)}
  {(drawBodies||forecastView.lines&&(prices.length===5||visibleOverlays.length>0))&&[1,2,3,4,5].map(i=><text key={i} x={split+i*dx} y="294" textAnchor="middle" fill="currentColor" fontSize="11">+{i}</text>)}
  {forming&&<g pointerEvents="none"><line x1={split+dx-(drawBodies?11:0)} x2={split+dx-(drawBodies?11:0)} y1={y(forming.high)} y2={y(forming.low)} stroke="#f8fafc" strokeWidth="1.5"/><rect x={split+dx-(drawBodies?18:7)} y={Math.min(y(forming.open),y(forming.close))} width="14" height={Math.max(2,Math.abs(y(forming.open)-y(forming.close)))} stroke={forming.close>=forming.open?'#34d399':'#fb7185'} strokeWidth="1.7" fill="#111827" fillOpacity=".75" strokeDasharray="3 2"/><title>{forming.exact?'MT5 forming candle · open':'Provisional sampled Bid candle · first sample'} {new Date(forming.firstQuote*1000).toLocaleTimeString()} · O {fmt(forming.open)} H {fmt(forming.high)} L {fmt(forming.low)} C {fmt(forming.close)}</title></g>}
  {liveQuote&&<g pointerEvents="none"><line x1="14" x2="915" y1={y(liveQuote.ask)} y2={y(liveQuote.ask)} stroke="#60a5fa" opacity=".8" strokeDasharray="2 4"/><line x1="14" x2="915" y1={y(liveQuote.bid)} y2={y(liveQuote.bid)} stroke="#34d399" strokeWidth="1.4" strokeDasharray="5 3"/><rect x="918" y={y(liveQuote.bid)-10} width="81" height="20" rx="3" fill="#065f46"/><text x="922" y={y(liveQuote.bid)+4} fontSize="11" fill="#fff">{fmt(liveQuote.bid)}</text></g>}
  {Array.from(new Set(Array.from({length:Math.min(5,history.length)},(_,i)=>Math.round(i*(history.length-1)/Math.max(1,Math.min(5,history.length)-1))))).map(i=><g key={history[i].time}><line x1={x(i)} x2={x(i)} y1="264" y2="270" stroke="currentColor" opacity=".45"/><text x={x(i)} y="283" textAnchor={i===0?'start':i===history.length-1?'end':'middle'} fontSize="10" fill="currentColor">{new Date(history[i].time*1000).toLocaleString(undefined,{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false})}</text></g>)}
  {cursor&&cursor.x>=14&&cursor.x<=915&&cursor.y>=20&&cursor.y<=260&&<g pointerEvents="none"><line x1={cursor.x} x2={cursor.x} y1="8" y2="268" stroke="currentColor" opacity=".65" strokeDasharray="3 3"/><line x1="10" x2="915" y1={cursor.y} y2={cursor.y} stroke="currentColor" opacity=".65" strokeDasharray="3 3"/><rect x="918" y={cursor.y-10} width="80" height="20" rx="3" fill="#354154"/><text x="922" y={cursor.y+4} fill="#fff" fontSize="12">{fmt(priceAt(cursor))}</text></g>}
 </svg>{atLatest&&mode==='standard'&&candleModel&&<ForecastAccuracy model={candleModel} tf={tf} shadow={shadow} source={source} v9Source={v9Source}/>} {atLatest&&forecastView.zoom&&candleModel&&<ForecastZoom model={candleModel} projected={projected} reference={forecastReference} models={mode==='standard'?candleModels:rollingModels} tf={tf} step={step} origin={mode==='standard'?lastClosed.time+step:rolling.origin} targets={mode==='standard'?null:rolling.targets} padding={forecastView.padding} compare={forecastView.compare} bands={bands} onCopy={copyExact}/>} {tech.rsi&&<OscillatorPanel kind="rsi" values={oscillators} history={history} split={split} cursor={cursor}/>} {tech.macd&&<OscillatorPanel kind="macd" values={oscillators} history={history} split={split} cursor={cursor}/>}<div role="status" aria-live="polite" style={{minHeight:22,fontSize:13}}>{copyStatus}</div>
 {plannerOpen&&<section style={{border:'1px solid #354154',borderRadius:8,padding:12,margin:'12px 0'}}>
 <div className="heading"><h3>Manual entry &amp; risk planner</h3><span>Hypothetical · USD</span></div>
 <div className="dc-controls"><label>Direction <select value={plan.side} onChange={e=>editPlan('side',e.target.value)}><option>BUY</option><option>SELL</option></select></label><button onClick={()=>{setPlan(p=>({...p,...emptyPrices}));setPick(null)}}>Clear prices</button></div>
 <div className="dc-grid">{[['entry','Entry price'],['stop','Stop loss'],['target','Take profit']].map(([key,label])=><div key={key}><label>{label}<input type="number" step="0.01" min="0" value={plan[key]} onChange={e=>editPlan(key,e.target.value)}/></label><button disabled={plan[key].trim()===''||!Number.isFinite(Number(plan[key]))||Number(plan[key])<=0} onClick={()=>void copyExact(Number(plan[key]))}>Copy {label}</button></div>)}</div>
 <div className="dc-grid">{[['budget','Risk budget (USD)'],['contract','Contract size (oz / lot)'],['step','Lot increment'],['minLot','Minimum lot'],['maxLot','Maximum lot'],['cost','Round-trip cost (USD / oz)']].map(([key,label])=><label key={key}>{label}<input type="number" step="any" min="0" value={plan[key]} placeholder="Enter value" onChange={e=>editPlan(key,e.target.value)}/></label>)}</div>
 <div className="dc-grid">{[['Net reward / risk',Number.isFinite(estimate.rr)?fmt(estimate.rr)+':1':'—'],['Risk per ounce',fmt(estimate.loss)],['Estimated volume (lots)',Number.isFinite(estimate.lots)?String(estimate.lots):'—'],['Exposure (oz)',fmt(estimate.exposure)],['Estimated stop loss (USD)',fmt(estimate.risk)],['Estimated target gain (USD)',fmt(estimate.profit)]].map(([label,value])=><Metric key={label} label={label} value={value}/>)}</div>
 {estimate.issue&&<p role="status">{estimate.issue}</p>}
 <small>Enter the actual XAUUSD broker contract size, volume limits and increments from MT5. USD amounts are not cent-account units. Volume is rounded down within the supplied constraints. Estimated costs are per ounce for the complete trade. Actual loss can exceed the estimate due to gaps, slippage, swaps or changing costs. Margin and free equity are not checked. Manual prices are independent of AI forecasts; no order is submitted.</small>
 </section>}<div style={{minHeight:24}}>{hover?<small>{new Date(hover.time*1000).toLocaleString()} · O {fmt(hover.open)} · H {fmt(hover.high)} · L {fmt(hover.low)} · C {fmt(hover.close)} · {hover.source}</small>:<small>{atLatest?'Hover over a candle for OHLC values. Time labels use browser local time.':'Historical view: current forecast overlays and setup levels hidden.'}</small>}</div><small>Live lines poll every second; actual latency depends on EA and API. Dashed-outline candle uses MT5 CopyRates when available; legacy fallback samples Bid and cannot reconstruct missed ticks. Live data is display-only, hidden when stale or panned, and never enters model or indicator inputs. Support/resistance = prior 20 completed highs/lows, excluding the selected final candle. EMA uses an SMA seed and resets on missing or unverified bars. RSI uses Wilder smoothing; MACD uses SMA-seeded EMAs. Indicators reset at missing or unverified bars. Values are calculated only through the visible window end; not trade signals.</small></>;
}
function ForwardPerformance({item,artifact,cohort,source,v9,v11}){
 const [horizon,setHorizon]=useState(5);
 const ready=!!artifact&&item?.data?.artifact_id===artifact;
 const p=ready?item.data.cohorts?.[cohort]:null,m=p?.metrics;
 const sourceRow=source?.stats?.find(v=>v.horizon===horizon),price=cohort==='CORE'?sourceRow?.models:sourceRow?.ridge_matched;
 const learned=v9?.horizons?.find(v=>v.horizon===horizon),decision=v11?.horizons?.find(v=>v.horizon===horizon);
 const curve=p?.curve??[],values=curve.map(v=>v.cumulative_bps),lo=Math.min(0,...values),hi=Math.max(0,...values),range=Math.max(hi-lo,1);
 const x=i=>20+i*850/Math.max(1,curve.length-1),y=v=>15+(hi-v)*150/range;
 return <section className="panel"><div className="heading"><div><h2>V14 · Forward performance intelligence</h2><p>Recorded forecasts and hypothetical paper outcomes · {cohort}</p></div><label>Forecast horizon <select value={horizon} onChange={e=>setHorizon(Number(e.target.value))}>{[1,2,3,4,5].map(h=><option key={h} value={h}>+{h*15}m</option>)}</select></label></div>
 <p role="status">{item?.error?'Performance API unavailable':!ready?'Waiting for matching recorded artifact':!m?.n?'No completed non-overlapping paper fills':m.n<30?'Exploratory: fewer than 30 completed fills':'Descriptive forward sample; not proof of trading edge'}</p>
 <div className="dc-grid">{[['Filled paper setups',p?.filled??'—'],['Net positive rate',pct(m?.win_rate)],['Profit factor',fmt(m?.profit_factor)],['Expectancy (bps/fill)',fmt(m?.expectancy_bps)],['Max additive drawdown (bps)',fmt(p?.max_drawdown_bps)],['Longest loss streak',p?.longest_loss_streak??'—'],['Pending',p?.pending??'—'],['Unresolved',p?.unresolved??'—'],['No fill',p?.no_fill??'—'],['Selected windows',p?.selected??'—']].map(([label,value])=><Metric key={label} label={label} value={value}/>)}</div>
 <h3>Cumulative paper return · additive bps</h3>{curve.length?<svg viewBox="0 0 1000 185" width="100%" role="img" aria-label="Cumulative equal-notional paper returns"><line x1="20" x2="870" y1={y(0)} y2={y(0)} stroke="#8996a9" strokeDasharray="4 4"/><polyline points={curve.map((v,i)=>x(i)+','+y(v.cumulative_bps)).join(' ')} fill="none" stroke="#38bdf8" strokeWidth="2"/>{curve.map((v,i)=><circle key={v.time} cx={x(i)} cy={y(v.cumulative_bps)} r="2" fill="#38bdf8"><title>{stamp(v.time)} · {fmt(v.cumulative_bps)} bps</title></circle>)}<text x="880" y="20" fill="currentColor" fontSize="12">{fmt(hi)}</text><text x="880" y="165" fill="currentColor" fontSize="12">{fmt(lo)}</text></svg>:<p>No curve until paper fills complete.</p>}
 <small>Equal-notional additive returns, not account equity. Missing outcomes are excluded; profit factor is unavailable when there are no losses.</small>
 <h3>Forecast accuracy · +{horizon*15}m</h3>
 {[[ 'Frozen source · matched forecasts',price],['V9 · matched post-warmup forecasts',learned?.post_warmup_metrics]].map(([label,models])=><div key={label}><h4>{label}</h4><div className="dc-table"><table><thead><tr><th>Model</th><th>Completed</th><th>MAE bps</th><th>Direction accuracy</th><th>Active accuracy</th><th>Coverage</th></tr></thead><tbody>{Object.entries(models??{}).map(([k,v])=><tr key={k}><td>{k}</td><td>{v.n}</td><td>{fmt(v.mae_bps)}</td><td>{pct(v.direction_accuracy)}</td><td>{pct(v.active_accuracy)}</td><td>{pct(v.coverage)}</td></tr>)}</tbody></table></div></div>)}
 <h3>V11 decision comparison · post-warmup · nonoverlapping</h3><div className="dc-table"><table><thead><tr><th>Policy</th><th>Signals</th><th>Accuracy</th><th>Net bps/origin</th></tr></thead><tbody>{Object.entries(decision?.post_warmup_metrics??{}).map(([k,v])=><tr key={k}><td>{k}</td><td>{v.nonoverlap?.signals??'—'}</td><td>{pct(v.nonoverlap?.directional_accuracy)}</td><td>{fmt(v.nonoverlap?.mean_net_bps_per_origin)}</td></tr>)}</tbody></table></div>
 <small>Compare models within each matched table only. V11 close-to-close policy returns are different from V12 simulated fills. No automatic model promotion.</small>
 <h3>Paper performance breakdown · +75m</h3>{[['regime','Market regime'],['direction','Direction'],['utc_bucket','Fixed UTC entry interval']].map(([key,label])=><div key={key}><h4>{label}</h4><div className="dc-table"><table><thead><tr><th>Group</th><th>Fills</th><th>Positive rate</th><th>Expectancy bps</th><th>Profit factor</th></tr></thead><tbody>{Object.entries(p?.groups?.[key]??{}).map(([k,v])=><tr key={k}><td>{words(k)}</td><td>{v.n}</td><td>{pct(v.win_rate)}</td><td>{fmt(v.expectancy_bps)}</td><td>{fmt(v.profit_factor)}</td></tr>)}</tbody></table></div></div>)}
 <small>{item?.data?.note??'Paper results only. Historical backtests remain separate.'}</small></section>;
}
function StrategyIntelligence({snapshot,now}){
 const [tf,setTf]=useState('M15'),[onlyWatch,setOnlyWatch]=useState(false),[expanded,setExpanded]=useState({});
 const result=scanStrategies(snapshot[tf]?.data?.bars,frames[tf],now);
 const rows=result.rows.filter(v=>!onlyWatch||['WATCH','PATTERN_MATCH'].includes(v.status));
 const labels=Object.fromEntries(STRATEGIES);
 return <section className="panel" id="strategy-intelligence"><div className="heading"><div><h2>V15 · Trading strategy intelligence</h2><p>Closed-candle pattern scanner · independent research</p></div><label>Scan timeframe <select value={tf} onChange={e=>{setTf(e.target.value);setExpanded({})}}>{['M5','M15','H1','H4'].map(v=><option key={v}>{v}</option>)}</select></label></div>
 <div className="dc-controls"><label><input type="checkbox" checked={onlyWatch} onChange={e=>setOnlyWatch(e.target.checked)}/> Show matches and watches only</label><small>Verified contiguous history: {result.available} / {result.required} minimum</small></div>
 {result.status!=='RESEARCH_ONLY'?<p role="status">{snapshot[tf]?.error?'Market API unavailable':!snapshot[tf]?'Loading candles':words(result.status)} · no current pattern classification.</p>:<>
 <div className="dc-grid">{[['Reference close',fmt(result.reference)],['Prior ATR14',fmt(result.atr)],['Prior support',fmt(result.support)],['Prior resistance',fmt(result.resistance)],['Prior efficiency',fmt(result.efficiency)],['Volatility ratio',fmt(result.ratio)]].map(([label,value])=><Metric key={label} label={label} value={value}/>)}</div>
 <p>As of {stamp(new Date(result.origin).toISOString())} · {result.rows.filter(v=>v.status==='PATTERN_MATCH').length} pattern matches · {result.rows.filter(v=>v.status==='WATCH').length} watches</p>
 {!rows.length&&<p>No strategies meet the selected display filter.</p>}
 <div className="dc-grid" style={{gridTemplateColumns:'repeat(auto-fit,minmax(min(100%,290px),1fr))'}}>{rows.map(v=><div key={v.id} style={{border:'1px solid #354154',borderRadius:8,padding:12,minWidth:0}}>
 <div className="heading"><strong>{labels[v.id]}</strong><span>{v.passed}/{v.total}</span></div>
 <div style={{height:6,background:'#354154',borderRadius:8,overflow:'hidden'}}><div style={{height:'100%',width:v.score+'%',background:'#60a5fa'}}/></div>
 <p>{words(v.status)} · {v.side==='NONE'?'No unique direction':v.side+' pattern'}</p><small>Reference level: {fmt(v.level)}</small>
 <div className="dc-controls"><button aria-expanded={!!expanded[v.id]} onClick={()=>setExpanded(old=>({...old,[v.id]:!old[v.id]}))}>{expanded[v.id]?'Hide conditions':'Explain conditions'}</button></div>
 {expanded[v.id]&&(v.alternatives??[v]).map((a,i)=><div key={i}><strong>{a.side} conditions</strong><ul>{a.conditions.map(c=><li key={c.label}>{c.pass?'✓':'○'} {c.label}</li>)}</ul></div>)}
 </div>)}</div></>}
 <small>Score = fraction of five equally weighted heuristic conditions met, not probability, expected return or entry quality. A match means 5/5, a watch means 4/5, ties are ambiguous. Rules use only closed verified candles and prior structure; thresholds are unvalidated. No live order, automatic entry, or change to V11/V12. V15 does not record forward outcomes yet.</small>
 </section>;
}
function StrategyBacktest(){
 const [tf,setTf]=useState('M15'),[cost,setCost]=useState(2),[period,setPeriod]=useState('later'),[result,setResult]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const request=useRef(null);
 useEffect(()=>()=>request.current?.abort(),[]);
 async function run(){
  const c=new AbortController();request.current?.abort();request.current=c;setBusy(true);setError('');setResult(null);
  try{const response=await fetch('/api/strategy-history?timeframe='+tf,{cache:'no-store',signal:AbortSignal.any([c.signal,AbortSignal.timeout(60000)])});
   if(!response.ok)throw Error('History API HTTP '+response.status);
   const payload=await response.json();if(payload.timeframe!==tf||payload.step!==frames[tf]||!Array.isArray(payload.bars))throw Error('Unexpected history response');
   const replay=replayStrategies(payload.bars,payload.step);if(!c.signal.aborted)setResult({tf,...replay});
  }catch(e){if(!c.signal.aborted)setError(e.message)}finally{if(!c.signal.aborted)setBusy(false)}
 }
 const group=result?.groups?.[period],rows=STRATEGIES.map(([id,label])=>({id,label,data:group?.[id]}));
 const date=t=>Number.isFinite(t)?new Date(t*1000).toISOString():'—';
 return <section className="panel" id="strategy-backtest"><div className="heading"><div><h2>V15.1 · Strategy backtesting</h2><p>Historical replay · same V15 rules · no training or live promotion</p></div><button disabled={busy} onClick={run}>{busy?'Running…':'Run historical replay'}</button></div>
 <div className="dc-controls"><label>Timeframe <select value={tf} disabled={busy} onChange={e=>{setTf(e.target.value);setResult(null);setError('')}}>{['M5','M15','H1','H4'].map(v=><option key={v}>{v}</option>)}</select></label><label>Round-trip costs <select value={cost} onChange={e=>setCost(Number(e.target.value))}>{[2,5,10].map(v=><option key={v} value={v}>{v} bps</option>)}</select></label><label>Chronological segment <select value={period} onChange={e=>setPeriod(e.target.value)}><option value="later">Later 30%</option><option value="earlier">Earlier 70%</option></select></label></div>
 {error&&<p role="alert">{error}</p>}{result?<><div className="dc-grid">{[['Stored closed bars',result.bars],['Verified OHLC bars',result.verified],['Earlier eligible origins',result.eligible.earlier],['Later eligible origins',result.eligible.later]].map(([label,value])=><Metric key={label} label={label} value={value}/>)}</div><p>History: {date(result.first)} – {date(result.last)} · chronological boundary {date(result.split)}</p>
 <div className="dc-table"><table><thead><tr>{['Strategy','Matches','Selected','Unresolved','Completed','Positive rate','Expectancy bps','Profit factor','Net bps','Max drawdown bps','Evidence'].map(v=><th key={v}>{v}</th>)}</tr></thead><tbody>{rows.map(({id,label,data:d})=>{const m=d?.costs?.[cost];return <tr key={id}><td>{label}</td><td>{d?.matches??0}</td><td>{d?.selected??0}</td><td>{d?.unresolved??0}</td><td>{m?.n??0}</td><td>{pct(m?.winRate)}</td><td>{fmt(m?.expectancy)}</td><td>{fmt(m?.profitFactor)}</td><td>{fmt(m?.net)}</td><td>{fmt(m?.drawdown)}</td><td>{!m?.n?'No outcomes':m.n<30?'Small sample':'Descriptive only'}</td></tr>})}</tbody></table></div>
 <h3>Cost sensitivity · selected segment</h3><div className="dc-table"><table><thead><tr><th>Strategy</th>{[2,5,10].map(v=><th key={v}>{v} bps cost · net bps/fill</th>)}</tr></thead><tbody>{rows.map(({id,label,data:d})=><tr key={id}><td>{label}</td>{[2,5,10].map(v=><td key={v}>{fmt(d?.costs?.[v]?.expectancy)}</td>)}</tr>)}</tbody></table></div></>:<p>Run a replay on up to 20,000 stored closed bars. Only consecutive EA-verified history is eligible.</p>}
 <small>Only 5/5 unique-direction patterns are eligible. One full candle latency, then entry at next open; fixed 1.25 ATR stop, 2.5 ATR target, five holding candles. Adverse stop gaps use the open; both barriers in one candle use the stop. Each strategy reserves its full window independently before outcomes are checked, so rows are not a combined portfolio. Split-crossing windows are excluded; earlier data can warm up later rules. No fitting or threshold optimization. Missing outcomes are counted separately and excluded. Returns and drawdown are additive equal-notional bps, not account equity. Historical results are not independent forward validation.</small>
 </section>;
}
function StrategyForward({item,now}){
 const [cost,setCost]=useState(2),[selected,setSelected]=useState('compression');
 const data=item?.data,monitor=data?.monitor,age=now-Date.parse(monitor?.checked_at),ready=Number.isFinite(age)&&age>=-5000&&age<=60000;
 const records=data?.strategies??{},labels=Object.fromEntries(STRATEGIES);
 return <section className="panel" id="strategy-forward"><div className="heading"><div><h2>V15.2 · Forward strategy evaluation</h2><p>M15 · persistent prospective research · {data?.version??'v15-r1'}</p></div><label>Cost <select value={cost} onChange={e=>setCost(Number(e.target.value))}>{[2,5,10].map(v=><option key={v} value={v}>{v} bps</option>)}</select></label></div>
 <p role="status">{item?.error?'API unavailable':!data?'Loading':!ready?'Waiting for fresh worker heartbeat':words(monitor.status)} · {monitor?.available??'—'} / 40 verified candles minimum · heartbeat {stamp(monitor?.checked_at)}</p>
 <div className="dc-table"><table><thead><tr>{['Strategy','Scanned','Matches','Selected','Pending','Unresolved','Completed','Positive rate','Expectancy bps','Profit factor','Drawdown bps'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{STRATEGIES.map(([id,label])=>{const r=records[id],m=r?.costs?.[cost];return <tr key={id}><td>{label}</td><td>{r?.scans??'—'}</td><td>{r?.matches??'—'}</td><td>{r?.selected??'—'}</td><td>{r?.pending??'—'}</td><td>{r?.unresolved??'—'}</td><td>{m?.n??'—'}</td><td>{pct(m?.win_rate)}</td><td>{fmt(m?.expectancy_bps)}</td><td>{fmt(m?.profit_factor)}</td><td>{fmt(m?.drawdown_bps)}</td></tr>})}</tbody></table></div>
 <h3>Regime breakdown · 2 bps</h3><label>Strategy <select value={selected} onChange={e=>setSelected(e.target.value)}>{STRATEGIES.map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></label>
 <div className="dc-table"><table><thead><tr><th>Regime</th><th>Completed</th><th>Positive rate</th><th>Expectancy bps</th></tr></thead><tbody>{Object.entries(records[selected]?.regimes??{}).map(([k,m])=><tr key={k}><td>{words(k)}</td><td>{m.n}</td><td>{pct(m.win_rate)}</td><td>{fmt(m.expectancy_bps)}</td></tr>)}</tbody></table></div>
 <h3>Recent recorded patterns</h3><div className="dc-table"><table><thead><tr>{['Origin','Strategy','Conditions','Direction','Selection','Outcome','Net bps (2 cost)'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{(data?.recent??[]).map(r=><tr key={r.origin+r.strategy}><td>{stamp(r.origin)}</td><td>{labels[r.strategy]}</td><td>{r.pattern.passed}/5</td><td>{r.pattern.side}</td><td>{words(r.pattern.selection)}</td><td>{words(r.outcome?.status??(r.selected?'PENDING':'NOT_SELECTED'))}</td><td>{fmt(r.outcome?.net_bps)}</td></tr>)}</tbody></table></div>
 <small>{data?.note??'Awaiting worker.'} Strategy regime labels are fixed V15 heuristics. Scores and returns are not probabilities or evidence of live profitability.</small></section>;
}
function StrategyAdaptive({item,now}){
 const data=item?.data,latest=data?.latest,m=data?.metrics,g=data?.gates,monitor=data?.monitor;
 const age=now-Date.parse(monitor?.checked_at),ready=!item?.error&&monitor?.status==='RECORDED'&&Number.isFinite(age)&&age>=-5000&&age<=60000&&latest?.origin===monitor.origin&&Date.parse(latest.origin)<=now&&now<Date.parse(latest.entry_at);
 const d=ready?latest.decision:null,labels=Object.fromEntries(STRATEGIES);
 return <section className="panel" id="strategy-adaptive"><div className="heading"><div><h2>V16 · Adaptive strategy selection</h2><p>M15 · prospective research policy · {data?.version??'v16-r1'}</p></div></div>
 <div className="dc-hero"><div><small>Current research selection</small><h2>{d?.side??'WAIT'}</h2><p>{d?.strategy?labels[d.strategy]:words(d?.reason??'WAITING_FOR_CURRENT_SOURCE')}</p></div><div><small>Worker status</small><h3>{item?.error?'API unavailable':!ready?'Awaiting current decision':'Recorded'}</h3><small>{stamp(monitor?.checked_at)}</small></div></div>
 <p>Evidence gates: {g?.global_n??30} completed global outcomes · {g?.regime_n??20} in regime · {g?.min_days??10} distinct UTC dates in each · positive full-history and discounted expectancy after {g?.stress_cost??5} bps costs.</p>
 <div className="dc-table"><table><thead><tr>{['Strategy','Direction','Regime','Global n','Regime n','Regime days','Global stress bps','Regime stress bps','Recent regime stress bps','Gate'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{(d?.candidates??[]).map(c=><tr key={c.strategy}><td>{labels[c.strategy]}</td><td>{c.side}</td><td>{words(c.regime)}</td><td>{c.global_stats.n}</td><td>{c.regime_stats.n}</td><td>{c.regime_stats.days}</td><td>{fmt(c.global_stats.stress_bps)}</td><td>{fmt(c.regime_stats.stress_bps)}</td><td>{fmt(c.score)}</td><td>{c.eligible?'Eligible for research':c.reasons.map(words).join(' · ')}</td></tr>)}</tbody></table></div>
 <h3>Independent forward policy performance · 2 bps</h3><div className="dc-grid">{[['Recorded origins',m?.origins??'—'],['WAIT',m?.wait??'—'],['Selected',m?.selected??'—'],['Completed',m?.completed??'—'],['Pending',m?.pending??'—'],['Unresolved',m?.unresolved??'—'],['Positive rate',pct(m?.win_rate)],['Expectancy bps',fmt(m?.expectancy_bps)],['Additive net bps',fmt(m?.net_bps)]].map(([label,value])=><Metric key={label} label={label} value={value}/>)}</div>
 <div className="dc-table"><table><thead><tr>{['Origin','Strategy','Side','Reason','Outcome','Net bps'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{(data?.recent??[]).map(r=><tr key={r.origin}><td>{stamp(r.origin)}</td><td>{labels[r.decision.strategy]??'—'}</td><td>{r.decision.side}</td><td>{words(r.decision.reason)}</td><td>{words(r.outcome?.status??(r.decision.strategy?'PENDING':'WAIT'))}</td><td>{fmt(r.outcome?.net_bps)}</td></tr>)}</tbody></table></div>
 <small>{data?.note??'Awaiting worker.'} Thresholds are experimental, and neither eligibility nor positive historical evidence guarantees profitability.</small></section>;
}
function Retraining({item,now}){
 const data=item?.data,m=data?.monitor,age=now-Date.parse(m?.checked_at),fresh=Number.isFinite(age)&&age>=-5000&&age<=(m?.check_seconds??3600)*1000+120000;
 const latest=data?.candidates?.[0],diagnostics=latest?.summary?.diagnostic_mae_bps??{};
 return <section className="panel" id="automatic-retraining"><div className="heading"><div><h2>V18 · Automatic model retraining</h2><p>Frozen RL V4/V5 candidate cohorts · isolated CPU worker</p></div><strong>{item?.error?'API unavailable':!m?'Awaiting scheduler':!fresh?'Scheduler update overdue':words(m.status)}</strong></div>
 <div className="dc-grid">{[['New verified M15 candles',(m?.new_verified_candles??'—')+' / '+(m?.minimum_new??100)],['Minimum training interval','24 hours'],['Scheduler interval','1 hour'],['Latest candidate',latest?.candidate_id?.slice(0,12)??'None'],['Last scheduler update',stamp(m?.checked_at)],['Automatic promotion','Disabled']].map(([label,value])=><Metric key={label} label={label} value={value}/>)}</div>
 {m?.error&&<p role="alert">{m.error}</p>}
 <h3>Latest candidate · retrospective diagnostic</h3><div className="dc-table"><table><thead><tr><th>Model</th><th>MAE bps</th></tr></thead><tbody>{Object.entries(diagnostics).map(([k,v])=><tr key={k}><td>{k}</td><td>{fmt(v)}</td></tr>)}</tbody></table></div>
 {latest&&<p>Eligible samples {latest.summary.samples} · diagnostic {latest.summary.diagnostic_n} · restored-weight replay parity {latest.summary.replay_parity?'Passed':'Unverified'} · trained {stamp(latest.created_at)}</p>}
 <h3>Candidate registry</h3><div className="dc-table"><table><thead><tr>{['Candidate','Created','Samples','Diagnostic n','Status'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{(data?.candidates??[]).map(c=><tr key={c.candidate_id}><td title={c.candidate_id}>{c.candidate_id.slice(0,12)}</td><td>{stamp(c.created_at)}</td><td>{c.summary.samples}</td><td>{c.summary.diagnostic_n}</td><td>Candidate only</td></tr>)}</tbody></table></div>
 <h3>Training attempts</h3><div className="dc-table"><table><thead><tr>{['Started','Finished','Status','Details'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{(data?.attempts??[]).map(r=><tr key={r.id}><td>{stamp(r.started_at)}</td><td>{stamp(r.finished_at)}</td><td>{words(r.status)}</td><td>{r.details.error??r.details.candidate_id?.slice(0,12)??'—'}</td></tr>)}</tbody></table></div>
 <small>{data?.note??'Awaiting worker.'} V22 drift request: {words(m?.drift?.status)} · {words(m?.training_reason)}. Existing Ridge and online learners are unaffected. A saved candidate is not an approved replacement.</small></section>;
}
function ModelComparison({item,now}){
 const [h,setH]=useState(5),data=item?.data,m=data?.monitor,age=now-Date.parse(m?.checked_at),ready=Number.isFinite(age)&&age>=-5000&&age<=60000;
 const selected=data?.horizons?.find(v=>v.horizon===h),g=data?.gates;
 return <section className="panel" id="model-comparison"><div className="heading"><div><h2>V19 · Champion vs. challenger</h2><p>M15 · pinned prospective model comparison · promotion disabled</p></div><label>Forecast horizon <select value={h} onChange={e=>setH(Number(e.target.value))}>{[1,2,3,4,5].map(v=><option key={v} value={v}>+{v*15}m</option>)}</select></label></div>
 <p role="status">{item?.error?'API unavailable':!ready?'Awaiting fresh worker heartbeat':words(m.status)} · {stamp(m?.checked_at)}</p>
 <div className="dc-grid">{[['Champion',data?.pair?.champion?.slice(0,12)??'None'],['Challenger',data?.pair?.challenger?.slice(0,12)??'Awaiting V18 candidate'],['Recorded origins',data?.recorded_origins??0],['Pending horizons',data?.pending??0],['Automatic promotion','Disabled']].map(([label,value])=><Metric key={label} label={label} value={value}/>)}</div>
 <h3>Matched forward forecasts</h3><div className="dc-table"><table><thead><tr>{['Model','Completed','MAE bps','Direction accuracy','Active accuracy','Coverage','Net proxy bps/origin'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{Object.entries(selected?.matched??{}).map(([k,v])=><tr key={k}><td>{words(k)}</td><td>{v.n}</td><td>{fmt(v.mae_bps)}</td><td>{pct(v.direction_accuracy)}</td><td>{pct(v.active_accuracy)}</td><td>{pct(v.coverage)}</td><td>{fmt(v.net_bps_per_origin)}</td></tr>)}</tbody></table></div>
 <h3>Non-overlapping review gates</h3><p>Minimum {g?.min_nonoverlap??100} observations and {g?.min_dates??20} UTC dates; at least 1% MAE improvement over all listed comparators, no directional degradation, positive improved net proxy and at least 60% positive comparison dates.</p>
 {Object.entries(selected?.reviews??{}).map(([k,v])=><div key={k} style={{border:'1px solid #354154',borderRadius:8,padding:12,marginBottom:8}}><div className="heading"><strong>{words(k)}</strong><span>{words(v.status)}</span></div><p>{v.n} nonoverlapping observations · {v.days} dates · improved dates {pct(v.positive_day_fraction)}</p><p>{v.reasons.map(words).join(' · ')||'Descriptive review gates passed; manual review required.'}</p><div className="dc-table"><table><thead><tr><th>Model</th><th>MAE bps</th><th>Direction accuracy</th><th>Net proxy bps/origin</th></tr></thead><tbody>{Object.entries(v.metrics).map(([name,z])=><tr key={name}><td>{words(name)}</td><td>{fmt(z.mae_bps)}</td><td>{pct(z.direction_accuracy)}</td><td>{fmt(z.net_bps_per_origin)}</td></tr>)}</tbody></table></div></div>)}
 <small>{data?.note??'Awaiting first candidate.'} A review-eligible result is not proof of statistical significance or permission to replace a model.</small></section>;
}
function MarketDrift({item,now}){
 const data=item?.data,m=data?.monitor,age=now-Date.parse(m?.checked_at),ready=!item?.error&&Number.isFinite(age)&&age>=-5000&&age<=180000;
 const checks=m?.checks??[],labels={...Object.fromEntries(STRATEGIES),data_quality:'Data quality',volatility:'Volatility',regime:'Market regime'};
 const label=k=>labels[k]??words(k);
 const detail=c=>c.name==='data_quality'?(c.available??0)+' / '+c.required+' consecutive bars; age '+fmt(c.latest_close_age_seconds)+' s':c.status==='INSUFFICIENT_EVIDENCE'?(c.n??0)+' / '+(c.required??'—')+' observations':c.name==='volatility'?'Volatility ratio '+fmt(c.ratio)+'; recent '+fmt(c.recent_bps)+' bps':c.name==='regime'?'Distribution distance '+fmt(c.distance):c.recent_mae_bps!==undefined?'MAE '+fmt(c.baseline_mae_bps)+' → '+fmt(c.recent_mae_bps)+' bps; excess vs last price '+fmt(c.baseline_excess_bps)+' → '+fmt(c.recent_excess_bps):'Net expectancy '+fmt(c.baseline_net_bps)+' → '+fmt(c.recent_net_bps)+' bps';
 return <section className="panel" id="market-drift"><div className="heading"><div><h2>V20 · Market drift detection</h2><p>M15 · monitoring only · checks every 60 seconds</p></div><strong>{item?.error?'API unavailable':!ready?'Awaiting fresh worker heartbeat':words(m.status)}</strong></div>
 <div className="dc-grid">{[['Drift flags',ready&&m.status==='MONITORING'?m.drift_count:'—'],['Insufficient evidence',ready&&m.status==='MONITORING'?checks.filter(c=>c.status==='INSUFFICIENT_EVIDENCE').length:'—'],['Source artifact',m?.artifact_id?.slice(0,12)??'None'],['Last check',stamp(m?.checked_at)],['Retraining trigger','V22 · scheduler gated']].map(([label,value])=><Metric key={label} label={label} value={value}/>)}</div>
 <div className="dc-table"><table><thead><tr><th>Monitor</th><th>Status</th><th>Evidence</th></tr></thead><tbody>{checks.map(c=><tr key={c.name}><td>{label(c.name)}</td><td>{words(c.status)}</td><td>{detail(c)}</td></tr>)}</tbody></table></div>
 <h3>Regime distribution</h3><div className="dc-table"><table><thead><tr><th>Regime</th><th>Baseline 192 observations</th><th>Recent 48 observations</th></tr></thead><tbody>{Array.from(new Set([...Object.keys(checks.find(c=>c.name==='regime')?.baseline??{}),...Object.keys(checks.find(c=>c.name==='regime')?.recent??{})])).map(k=>{const c=checks.find(v=>v.name==='regime');return <tr key={k}><td>{words(k)}</td><td>{pct(c.baseline[k]??0)}</td><td>{pct(c.recent[k]??0)}</td></tr>})}</tbody></table></div>
 <h3>Persistent status transitions</h3><div className="dc-table"><table><thead><tr><th>Time</th><th>Monitor / artifact</th><th>Status</th></tr></thead><tbody>{(data?.events??[]).map(e=><tr key={e.id}><td>{stamp(e.created_at)}</td><td title={e.scope}>{e.scope.length>36?e.scope.slice(0,36)+'…':label(e.scope)}</td><td>{words(e.status)}</td></tr>)}</tbody></table></div>
 <small>{data?.note??'Awaiting worker.'} STABLE means no configured threshold crossed, not proof of stationary markets. A stale market may be a scheduled closure; no execution changes are made.</small></section>;
}
export default function DecisionCenter({onNavigate}){
 const chartPanel=useRef(null),[fullscreen,setFullscreen]=useState(false),[fullError,setFullError]=useState('');
 useEffect(()=>{const sync=()=>setFullscreen(document.fullscreenElement===chartPanel.current);document.addEventListener('fullscreenchange',sync);return()=>document.removeEventListener('fullscreenchange',sync)},[]);
 async function toggleFullscreen(){setFullError('');try{if(document.fullscreenElement===chartPanel.current){await document.exitFullscreen()}else if(chartPanel.current?.requestFullscreen){await chartPanel.current.requestFullscreen()}else throw Error('Fullscreen not supported')}catch{setFullError('Fullscreen unavailable in this browser.')}}
 const [manualPlan,setManualPlan]=useState({side:'BUY',...emptyPrices,budget:'',contract:'',step:'',minLot:'',maxLot:'',cost:''});
 const [chartFrame,setChartFrame]=useState(()=>{try{const tf=localStorage.getItem('decision-center-chart-frame');return Object.hasOwn(frames,tf)?tf:'M15'}catch{return 'M15'}});
 const {snapshot:s,clock:now,refresh}=useSnapshot(chartFrame),[cohort,setCohort]=useState('CORE');
 const [forecastMode,setForecastMode]=useState(()=>{try{const v=localStorage.getItem('decision-center-forecast-mode-v26');return ['standard','rolling','rolling5','compare'].includes(v)?v:'standard'}catch{return 'standard'}});
 function changeForecastMode(v){setForecastMode(v);try{localStorage.setItem('decision-center-forecast-mode-v26',v)}catch{}if(v==='rolling'||v==='rolling5')saveModel('cadence',v)}
 const [automatic,setAutomatic]=useState(()=>{try{return localStorage.getItem('decision-center-auto-preset-v1')!=='0'}catch{return true}});
 function changeAutomatic(v){setAutomatic(v);try{localStorage.setItem('decision-center-auto-preset-v1',v?'1':'0')}catch{}}
 const rollingFrame=['M5','M15'].includes(chartFrame),mode=rollingFrame?(automatic?'rolling5':forecastMode):'standard';
 const rolling=useRollingForecast(chartFrame,now,rollingFrame&&mode!=='standard',mode==='rolling5'?5:1);
 const [modelPrefs,setModelPrefs]=useState(()=>{try{return JSON.parse(localStorage.getItem('decision-center-models-by-frame-v1')||'{}')??{}}catch{return {}}});
 const standardKeys=['original','ridge','v9','none'],rollingKeys=['AUTO_BEST','AUTO_PRELIMINARY','ROLLING_CORRECTED','ROLLING_REGIME','ROLLING_HORIZON','ROLLING_KALMAN','ROLLING_ADAPTIVE','ROLLING_LEARNED','ROLLING_RIDGE','LAST_PRICE'];
 const pref=modelPrefs[chartFrame]??{};
 const forecastModel=standardKeys.includes(pref.standard)&&!(pref.standard==='v9'&&chartFrame!=='M15')?pref.standard:'original';
 const rollingSelected=automatic&&rollingFrame?'AUTO_BEST':rollingKeys.includes(pref.rolling)?pref.rolling:'ROLLING_ADAPTIVE';
 function saveModel(kind,v){setModelPrefs(prev=>{const next={...prev,[chartFrame]:{...prev[chartFrame],[kind]:v}};try{localStorage.setItem('decision-center-models-by-frame-v1',JSON.stringify(next))}catch{}return next})}
 function selectRolling(v){if(!rollingFrame||!rollingKeys.includes(v))return;changeAutomatic(false);saveModel('rolling',v);if(mode==='standard')changeForecastMode(pref.cadence==='rolling5'?'rolling5':'rolling')}
 function selectForecastModel(v){if(!standardKeys.includes(v)||(v==='v9'&&chartFrame!=='M15'))return;changeAutomatic(false);saveModel('standard',v);if(mode!=='standard')changeForecastMode('standard');if(v!=='none')toggle(v,true)}

 function selectFrame(tf){setChartFrame(tf);try{localStorage.setItem('decision-center-chart-frame',tf)}catch{}}

 const [visibility,setVisibility]=useState(()=>{try{const v=JSON.parse(localStorage.getItem('decision-center-models-v1')||'{}');return {original:v.original!==false,ridge:v.ridge!==false,v9:v.v9!==false}}catch{return {original:true,ridge:true,v9:true}}});
 function toggle(key,checked){setVisibility(v=>{const next={...v,[key]:checked};try{localStorage.setItem('decision-center-models-v1',JSON.stringify(next))}catch{}return next})}
 const data=k=>s[k]?.data,group=k=>data(k)?.cohorts?.[cohort];
 const bars=(data('M15')?.bars??[]).filter(b=>Number.isFinite(b.time)&&b.time+900<=now/1000);
 const last=bars.at(-1),origin=(last?.time+900)*1000,ref=last?.close;
 const source=data('source'),v11=group('v11'),v12=group('v12'),latest=v12?.latest,plan=latest?.setup;
 const artifact=source?.artifact_id;
 const sameArtifact=['v9','v10','v11','v12'].every(k=>!!artifact&&data(k)?.artifact_id===artifact);
 const five=(v11?.horizons??[]).map(h=>h.latest);
 const currentMarket=last?.source==='ea_utc'&&Number.isFinite(ref)&&ref>0&&origin<=now&&now<origin+900000;
 const chartStep=frames[chartFrame]*1000,chartBars=(data(chartFrame)?.bars??[]).filter(b=>Number.isFinite(b.time)&&b.time+frames[chartFrame]<=now/1000);
 const chartLast=chartBars.at(-1),chartRef=chartLast?.close,chartOrigin=(chartLast?.time+frames[chartFrame])*1000;
 const chartCurrent=chartLast?.source==='ea_utc'&&Number.isFinite(chartRef)&&chartRef>0&&chartOrigin<=now&&now<chartOrigin+chartStep;
 const originalContext=context(chartBars,chartFrame,now),k=chartLast?.kalman;
 const originalCandidate=originalContext.ready&&chartCurrent&&Number.isFinite(k?.filtered_price)&&k.filtered_price>0?Array.from({length:5},(_,i)=>k.filtered_price*(1+(i+1)*k.slope_bps_per_bar/10000)):[];
 const original=originalCandidate.length===5&&originalCandidate.every(p=>Number.isFinite(p)&&p>0)?originalCandidate:[];
 const shadow=data('ridge'),ridgeRows=shadow?.latest??[],created=Date.parse(shadow?.model?.created_at);
 const ridgeReady=chartCurrent&&!s.ridge?.error&&shadow?.timeframe===chartFrame&&Number.isFinite(created)&&ridgeRows.length===5&&ridgeRows.every((r,i)=>r.horizon===i+1&&matches(r,chartOrigin,chartRef,i+1,now,chartStep)&&Date.parse(r.model_created_at)===created&&Date.parse(r.issued_at)>=created&&Number.isFinite(r.predicted)&&r.predicted>0);
 const ridge=ridgeReady?ridgeRows.map(r=>r.predicted):[];
 const overlays=[{key:'original',label:'Original Kalman · calculated',color:'#e5b844',prices:original},{key:'ridge',label:'Ridge · recorded shadow',color:'#20c997',prices:ridge}].filter(v=>visibility[v.key]&&v.prices.length===5);
 const originalStatus=original.length?'Current calculated forecast':s[chartFrame]?.error?'Market API unavailable':!chartCurrent?'No current verified close':'Waiting for 20 verified candles and valid Kalman estimate';
 const ridgeStatus=ridgeReady?'Current recorded shadow forecast':s.ridge?.error?'Ridge API unavailable':!shadow?'Loading Ridge':!shadow.model?'No saved Ridge model':!chartCurrent?'No current verified close':'No matching current recorded Ridge forecast';
 const upstream=currentMarket&&sameArtifact&&['source','v9','v10','v11'].every(k=>fresh(s[k],now));
 const currentFive=upstream&&five.length===5&&five.every((r,i)=>matches(r,origin,ref,i+1,now)&&Number.isFinite(r.decision?.v9_price)&&r.decision.v9_price>0&&[-1,0,1].includes(r.decision.action));
 const currentPlan=currentFive&&fresh(s.v12,now)&&latest?.artifact_id===artifact&&Date.parse(latest.origin)===origin&&Date.parse(latest.issued_at)>=origin&&Date.parse(latest.issued_at)<=now&&Date.parse(latest.entry_at)===origin+900000&&Date.parse(latest.target_at)===origin+4500000&&now<Date.parse(latest.entry_at)&&plan?.reference===ref;
 const d=currentFive?five[4].decision:null;
 const geometry=plan&&[plan.entry_low,plan.entry_high,plan.stop,plan.target,plan.net_rr_worst].every(Number.isFinite)&&plan.entry_low<=plan.entry_high&&plan.net_rr_worst>=1.5&&(plan.action===1?plan.stop<plan.entry_low&&plan.target>plan.entry_high:plan.action===-1?plan.stop>plan.entry_high&&plan.target<plan.entry_low:false);
 const accepted=currentPlan&&geometry&&plan.action===d?.action&&minReady(d);
 function minReady(v){return v&&v.n9>=30&&v.n10>=30}
 const classification=accepted?action(plan.action):'WAIT';
 const reasons=!currentMarket?['Waiting for current verified M15 close']:!upstream?['Upstream workers or matched artifact not ready']:!currentFive?['Waiting for five matching V11 forecasts']:!currentPlan?['Waiting for matching unexpired V12 setup']:!accepted?(plan?.reasons??['Research geometry or learning gate not satisfied']).map(words):['Matched paper setup recorded; not independently validated'];
 const n9=group('v9')?.horizons??[],n10=group('v10')?.horizons??[];
 const summary=v12?.nonoverlap;
 return <div className="decision-center">
  <section className="panel"><div className="heading"><div><h2>XAUUSD · V13.6 Decision Center</h2><p>Unified forward research · read only · no automatic execution</p></div><button onClick={refresh}>Refresh</button></div>
   <div className="dc-controls"><label>Expert cohort <select value={cohort} onChange={e=>setCohort(e.target.value)}><option value="CORE">Core</option><option value="RIDGE_MATCHED">Matched Ridge</option></select></label><button onClick={()=>onNavigate('Kalman Filter')}>Detailed model research</button></div>
   <div className="dc-hero"><div><small>Current paper classification</small><h2 className={accepted?(plan.action===1?'green':'red'):''}>{classification}</h2><p>{reasons.join(' · ')}</p></div><div><small>Verified reference close</small><h2>{currentMarket?fmt(ref):'—'}</h2><small>{currentMarket?stamp(new Date(origin).toISOString()):'No current verified close'}</small></div></div>
   <div className="dc-grid">{[['Regime',d?words(d.regime):'—'],['BUY / SELL vote',d?pct(d.buy_score)+' / '+pct(d.sell_score):'—'],['Expected +75m close',fmt(d?.v9_price)],['Horizon alignment',d?d.alignment+'/5':'—'],['Entry zone',accepted?fmt(plan.entry_low)+' – '+fmt(plan.entry_high):'—'],['Stop loss',accepted?fmt(plan.stop):'—'],['Take profit',accepted?fmt(plan.target):'—'],['Worst net reward/risk',accepted?fmt(plan.net_rr_worst)+':1':'—'],['Expert dispersion (bps)',fmt(d?.spread_bps)],['Setup expiry',accepted?stamp(latest.entry_at):'—']].map(([label,value])=><Metric key={label} label={label} value={value}/>)}</div>
   <small>Vote scores are not calibrated probabilities. Paper classifications remain experimental regardless of readiness; no broker quote or execution is implied.</small>
  </section>
  <section ref={chartPanel} className="panel dc-chart-panel" style={fullscreen?{overflow:'auto',height:'100%',width:'100%',background:'#111827',padding:20,boxSizing:'border-box'}:undefined}><div className="heading"><h2>Price outlook · {chartFrame}</h2><button onClick={toggleFullscreen} aria-pressed={fullscreen}>{fullscreen?'Exit fullscreen (Esc)':'Fullscreen chart'}</button></div>{fullError&&<small role="status">{fullError}</small>}<div className="tabs" aria-label="Chart timeframe">{Object.keys(frames).map(tf=><button key={tf} className={tf===chartFrame?"active":""} aria-pressed={tf===chartFrame} onClick={()=>selectFrame(tf)}>{tf}</button>)}</div><small>Decision engine remains M15. Other timeframes are independent research views.</small>
   <div className="dc-controls">{[['original','Original Kalman','#e5b844'],['ridge','Ridge','#20c997'],['v9','V9 / V11','#38bdf8']].map(([key,label,color])=><label key={key} style={{color}}><input type="checkbox" checked={visibility[key]} disabled={key==='v9'&&chartFrame!=='M15'} onChange={e=>toggle(key,e.target.checked)}/> {label}</label>)}</div>
   <div className="dc-grid"><Metric label="Original Kalman" value={originalStatus} detail="Independent calculated estimate"/><Metric label="Ridge" value={ridgeStatus} detail="Independent recorded shadow forecast"/><Metric label="V9 / V11" value={chartFrame!=='M15'?'M15 only':currentFive?'Current matched forecast':'Awaiting matched forecast'} detail="Forward learning pipeline"/></div>
   {rollingFrame&&<div className="dc-controls"><label><input type="checkbox" checked={automatic} onChange={e=>changeAutomatic(e.target.checked)}/> Automatic research preset</label><small>{automatic?'5-minute refresh · qualified model first · labeled research fallback if none qualifies':'Manual model and cadence selection'}</small></div>}
   {rollingFrame&&!automatic&&<div className="dc-controls"><label>Forecast mode <select value={forecastMode} onChange={e=>changeForecastMode(e.target.value)}><option value="standard">Standard · timeframe close</option><option value="rolling">Rolling · every minute</option><option value="rolling5">Rolling · every 5 minutes</option><option value="compare">Compare both</option></select></label></div>}
   <Outlook key={chartFrame} automatic={automatic&&rollingFrame} forecastModel={forecastModel} selectForecastModel={selectForecastModel} mode={mode} rolling={rolling} rollingSelected={rollingSelected} selectRolling={selectRolling} shadow={shadow} source={s.source?.data} v9Source={s.v9?.data} onNewData={refresh} plan={manualPlan} setPlan={setManualPlan} tf={chartFrame} now={now} bars={chartBars} rows={(mode==='standard'||mode==='compare')&&chartFrame==='M15'&&currentFive&&visibility.v9?five:[]} setup={chartFrame==='M15'&&accepted?plan:null} overlays={mode==='rolling'||mode==='rolling5'?[]:overlays} missing={mode==='rolling'||mode==='rolling5'?'Waiting for current aligned rolling forecast':visibility.original||visibility.ridge||(chartFrame==='M15'&&visibility.v9)?'Waiting for selected models':'All models hidden'}/>
   {rollingFrame&&mode!=='standard'&&<RollingForecast rolling={rolling} selected={rollingSelected} setSelected={selectRolling} tf={chartFrame} now={now} standard={overlays} standardOrigin={chartOrigin} mode={mode} automatic={automatic}/>}
   <small>Amber = calculated Kalman · green dashed = recorded Ridge · cyan = V9. Projected candle bodies use the prior projected close as their open (first uses last closed timeframe price in standard mode or verified M1 reference in rolling mode). Green/red indicates projected price movement, not a trade signal. No predicted highs/lows or wicks. The first forecast body sits beside the live forming candle because both refer to the same interval. Independent overlays do not bypass the V11/V12 decision gates. Stop and target lines are hypothetical.</small>
   <div className="dc-table"><table><thead><tr>{['Horizon','Original Kalman','Recorded Ridge','V9 close','V10 direction','V11 classification','Alignment','Reason'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{[1,2,3,4,5].map((h,i)=>{const v=chartFrame==='M15'&&currentFive?five[i].decision:null;return <tr key={h}><td>+{h*frames[chartFrame]/60}m</td><td>{fmt(original[i])}</td><td>{fmt(ridge[i])}</td><td>{fmt(v?.v9_price)}</td><td>{action(v?.v10_direction)}</td><td>{action(v?.action)}</td><td>{v?v.alignment+'/5':'—'}</td><td>{v?.reasons?.map(words).join(' · ')??(chartFrame==='M15'?'Awaiting matched forecast':'V9 / V11 M15 only')}</td></tr>})}</tbody></table></div>
  </section>
  <section className="panel"><h2>Market context · multiple timeframes</h2><div className="dc-grid">{Object.keys(frames).map(tf=>{const v=context(data(tf)?.bars??[],tf,now);return <Metric key={tf} label={tf} value={v.trend} detail={v.ready?'Slope '+fmt(v.slope)+' bps/bar':'Missing, stale or insufficient verified data'}/>})}</div><small>Context only; the M15 V11/V12 policy is not overridden by higher timeframes.</small></section>
  <StrategyIntelligence snapshot={s} now={now}/>
  <StrategyBacktest/>
  <StrategyForward item={s.strategyForward} now={now}/>
  <StrategyAdaptive item={s.strategyAdaptive} now={now}/>
  <TradingJournal manualPlan={manualPlan} chartFrame={chartFrame}/>
  <Retraining item={s.retraining} now={now}/>
  <ModelComparison item={s.modelComparison} now={now}/>
  <MarketDrift item={s.marketDrift} now={now}/>
  <section className="panel"><h2>Worker health and learning readiness</h2><div className="dc-grid">{[['source','Frozen RL source'],['v9','V9 · Price learning'],['v10','V10 · Direction learning'],['v11','V11 · Combined'],['v12','V12 · Paper setups']].map(([k,label])=><Metric key={k} label={label} value={health(s[k],now)} detail={'Heartbeat: '+stamp(data(k)?.monitor?.checked_at)}/>)}</div>
   <p>Source history: {source?.monitor?.available??'—'} / {source?.monitor?.required??40} consecutive candles · recorded origins {source?.recorded_origins??0}</p>
   <div className="dc-table"><table><thead><tr><th>Horizon</th><th>V9 completed / 30</th><th>V10 completed / 30</th><th>V11 recorded outcomes</th></tr></thead><tbody>{[1,2,3,4,5].map((h,i)=><tr key={h}><td>+{h*15}m</td><td>{n9[i]?.learned_n??'—'} / 30</td><td>{n10[i]?.learned_n??'—'} / 30</td><td>{v11?.horizons?.[i]?.completed??'—'}</td></tr>)}</tbody></table></div>
   <small>Worker heartbeat is not evidence of successful inference or learning. Matched artifact: {artifact?.slice(0,12)??'None'}.</small>
  </section>
  <section className="panel"><h2>Forward evidence · post-warmup +75m</h2><div className="dc-table"><table><thead><tr><th>Price model</th><th>Completed</th><th>MAE bps</th><th>Direction accuracy</th></tr></thead><tbody>{Object.entries(n9[4]?.post_warmup_metrics??{}).map(([k,m])=><tr key={k}><td>{k}</td><td>{m.n}</td><td>{fmt(m.mae_bps)}</td><td>{pct(m.direction_accuracy)}</td></tr>)}</tbody></table></div>
   <div className="dc-table"><table><thead><tr><th>Decision policy</th><th>Nonoverlap signals</th><th>Accuracy</th><th>Net bps/origin</th></tr></thead><tbody>{Object.entries(v11?.horizons?.[4]?.post_warmup_metrics??{}).map(([k,m])=><tr key={k}><td>{k}</td><td>{m.nonoverlap.signals}</td><td>{pct(m.nonoverlap.directional_accuracy)}</td><td>{fmt(m.nonoverlap.mean_net_bps_per_origin)}</td></tr>)}</tbody></table></div>
   <div className="dc-grid">{[['Paper setups',v12?.setups??0],['Nonoverlap fills',summary?.filled??0],['Pending/unresolved',summary?.unresolved??0],['Positive fill rate',pct(summary?.positive_rate)],['Net bps/fill',fmt(summary?.mean_net_bps_per_fill)]].map(([label,value])=><Metric key={label} label={label} value={value}/>)}</div><small>No independent performance evidence until completed observations accumulate. Historical backtests remain on the detailed Kalman page; forward comparisons are not merged with retrospective results.</small>
  </section>
  <ForwardPerformance item={s.v14} artifact={artifact} cohort={cohort} source={source} v9={data('v9')?.artifact_id===artifact?group('v9'):null} v11={data('v11')?.artifact_id===artifact?group('v11'):null}/>
  <section className="panel"><h2>Paper setup history</h2><div className="dc-table"><table><thead><tr>{['Origin','Action','Entry zone','Stop','Target','Outcome','Net bps'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{(v12?.recent??[]).map(v=><tr key={v.origin}><td>{stamp(v.origin)}</td><td>{action(v.setup.action)}</td><td>{fmt(v.setup.entry_low)} – {fmt(v.setup.entry_high)}</td><td>{fmt(v.setup.stop)}</td><td>{fmt(v.setup.target)}</td><td>{words(v.outcome?.status??'PENDING')}</td><td>{fmt(v.outcome?.net_bps)}</td></tr>)}</tbody></table></div>{!v12?.recent?.length&&<p>No recorded setups yet.</p>}<small>{data('v12')?.note}</small></section>
 </div>;
}
