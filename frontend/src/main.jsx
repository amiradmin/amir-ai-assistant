import React,{useEffect,useState} from 'react';
import {createRoot} from 'react-dom/client';
import './simple.css';

const fmt=v=>Number.isFinite(v)?v.toFixed(2):'—';
const clock=v=>Number.isFinite(v)?new Date(v*1000).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'}):'—';
const positive=v=>Number.isFinite(v)&&v>0;
const names={ROLLING_KALMAN:'Rolling Kalman',ROLLING_ADAPTIVE:'Adaptive Kalman',ROLLING_LEARNED:'Learned ensemble',ROLLING_RIDGE:'Rolling Ridge'};
function usePoll(url,interval){
 const [state,setState]=useState(null);
 useEffect(()=>{
  let stopped=false,busy=false;const controller=new AbortController();
  async function poll(){
   if(stopped||busy)return;busy=true;
   try{
    const response=await fetch(url,{cache:'no-store',signal:AbortSignal.any([controller.signal,AbortSignal.timeout(10000)])});
    if(!response.ok)throw Error('HTTP '+response.status);
    const data=await response.json();
    if(!stopped)setState({url,data,received:Date.now()});
   }catch(e){if(!stopped)setState(old=>({url,error:e.message,data:old?.url===url?old.data:null,received:old?.url===url?old.received:0}))}
   finally{busy=false}
  }
  poll();const timer=setInterval(poll,interval);
  return()=>{stopped=true;controller.abort();clearInterval(timer)};
 },[url,interval]);
 return state?.url===url?state:null;
}
function validBar(b){return Number.isFinite(b?.time)&&['open','high','low','close'].every(k=>positive(b[k]))&&b.low<=Math.min(b.open,b.close)&&b.high>=Math.max(b.open,b.close)}
function chooseForecast(data,tf,now,last,quote){
 const step=tf==='M5'?300:900,rows=data?.latest??[],m=data?.monitor;
 const origin=Date.parse(rows[0]?.origin)/1000,issued=Date.parse(rows[0]?.issued_at)/1000;
 const ref=rows[0]?.reference,first=Math.floor(origin/step)*step+step;
 const bucket=Math.floor(now/step)*step;
 const heartbeat=now-Date.parse(m?.checked_at)/1000;
 if(data?.timeframe!==tf||data?.cadence_minutes!==1||m?.status!=='RECORDED'||!Number.isFinite(heartbeat)||heartbeat< -5||heartbeat>25||!quote||!last||last.source!=='ea_utc'||last.time+step!==bucket||quote.closed_origin!==bucket||!positive(ref)||!Number.isFinite(origin)||origin<bucket||origin>now||now-origin>95||!Number.isFinite(issued)||issued<origin||issued>=origin+60||issued>now||first!==bucket+step||rows.length!==5||!rows.every((r,i)=>r.horizon===i+1&&Date.parse(r.origin)/1000===origin&&Date.parse(r.issued_at)/1000===issued&&Date.parse(r.target)/1000===first+i*step&&r.reference===ref))return null;
 const available=k=>typeof k==='string'&&rows.every(r=>positive(r.predictions?.[k]));
 const qualified=data.selection?.model,preliminary=data.selection?.preliminary_model;
 const key=[qualified,preliminary,'ROLLING_LEARNED','ROLLING_ADAPTIVE','ROLLING_KALMAN'].find(available);
 if(!key)return null;
 const status=key===qualified?'Qualified research model':key===preliminary?'Preliminary evidence':'Experimental · not validated';
 const projected=rows.map((r,i)=>({time:Date.parse(r.target)/1000-step,target:Date.parse(r.target)/1000,open:i?rows[i-1].predictions[key]:quote.candle?.time===bucket&&positive(quote.candle.open)?quote.candle.open:ref,close:r.predictions[key]}));
 return {key,status,qualified:key===qualified,origin,issued,ref,projected,rows,regime:rows[0]?.learning?.regime?.label,accuracy:data.ranges?.['1']?.[key]?.accuracy,range:data.ranges};
}
function Candle({b,x,y,width,forecast=false}){
 const up=b.close>=b.open,c=up?'#2dd4a4':'#fb7185';
 return <g><title>{clock(b.target??b.time)} · {forecast?'Projected close':'OHLC'} {forecast?fmt(b.close):[b.open,b.high,b.low,b.close].map(fmt).join(' / ')}</title>
 {!forecast&&<line x1={x} x2={x} y1={y(b.high)} y2={y(b.low)} stroke={c} strokeWidth="1.5"/>}
 <rect x={x-width/2} y={Math.min(y(b.open),y(b.close))} width={width} height={Math.max(1.8,Math.abs(y(b.close)-y(b.open)))} fill={c} fillOpacity={forecast?.65:1} stroke={c} strokeDasharray={forecast?'3 2':undefined}/></g>
}
function Chart({bars,forecast,quote,step}){
 const [cursor,setCursor]=useState(null),[copy,setCopy]=useState('');
 useEffect(()=>{setCursor(null);setCopy('')},[step]);
 const history=bars.slice(-48),projected=forecast?.projected??[],last=history.at(-1);
 if(!last)return <div className="empty">Waiting for MT5 candle history…</div>;
 const values=[...history.flatMap(b=>[b.low,b.high]),...projected.flatMap(b=>[b.open,b.close]),quote?.bid].filter(positive);
 const min=Math.min(...values),max=Math.max(...values),pad=Math.max(.2,(max-min)*.08),lo=min-pad,hi=max+pad;
 const left=14,right=1080,top=32,bottom=430,split=810,dx=(split-left)/history.length,fx=(right-split)/5;
 const y=p=>top+(hi-p)/(hi-lo)*(bottom-top);
 function point(e){
  const svg=e.currentTarget, matrix=svg.getScreenCTM();if(!matrix)return null;
  const p=svg.createSVGPoint();p.x=e.clientX;p.y=e.clientY;
  const q=p.matrixTransform(matrix.inverse());
  return q.x>=left&&q.x<=right&&q.y>=top&&q.y<=bottom?{x:q.x,y:q.y}:null;
 }
 const priceAt=p=>hi-(p.y-top)/(bottom-top)*(hi-lo);
 async function copyPrice(e){
  const p=point(e);if(!p)return;
  const value=fmt(priceAt(p));setCursor(p);
  try{await navigator.clipboard.writeText(value);setCopy('Copied '+value+' to clipboard')}
  catch{setCopy('Clipboard unavailable · price '+value)}
 }
 return <><svg className="market-chart" viewBox="0 0 1160 480" role="img" aria-label="Recent real gold candles and five projected candle closes. Move pointer for crosshair; click to copy price." style={{cursor:'crosshair'}} onPointerMove={e=>setCursor(point(e))} onPointerLeave={()=>setCursor(null)} onPointerCancel={()=>setCursor(null)} onClick={copyPrice}>
 <rect x={split} y="14" width={right-split} height={bottom-14} rx="5" fill="#192b3b"/>
 <text x={left} y="19" className="chart-label">CLOSED MARKET CANDLES</text><text x={split+12} y="29" className="chart-label">NEXT 5 CLOSES</text>
 {[0,1,2,3,4,5].map(i=>{const p=hi-(hi-lo)*i/5;return <g key={i}><line x1={left} x2={right} y1={y(p)} y2={y(p)} stroke="#2b3848"/><text x={right+9} y={y(p)+4} className="axis">{fmt(p)}</text></g>})}
 {history.map((b,i)=><g key={b.time}><Candle b={b} x={left+(i+.5)*dx} y={y} width={Math.max(2,dx*.67)}/>{i%12===0&&<text x={left+(i+.5)*dx} y="453" className="axis">{clock(b.time)}</text>}</g>)}
 <line x1={split} x2={split} y1="14" y2={bottom} stroke="#8292a8" strokeDasharray="4 4"/>
 {quote&&<g><line x1={left} x2={right} y1={y(quote.bid)} y2={y(quote.bid)} stroke="#2dd4a4" strokeDasharray="4 4"/><text x={right+9} y={y(quote.bid)-5} fill="#2dd4a4" fontSize="12">{fmt(quote.bid)}</text></g>}
 {projected.map((b,i)=><g key={b.target}><Candle b={b} x={split+(i+.5)*fx} y={y} width={fx*.47} forecast/><text x={split+(i+.5)*fx} y="449" textAnchor="middle" className="axis">+{i+1}</text><text x={split+(i+.5)*fx} y="466" textAnchor="middle" className="axis">{clock(b.target)}</text></g>)}
 {!forecast&&<text x={split+(right-split)/2} y="230" textAnchor="middle" className="axis">Waiting for fresh forecast</text>}
 {cursor&&<g pointerEvents="none">
 <line x1={left} x2={right} y1={cursor.y} y2={cursor.y} stroke="#cbd5e1" strokeDasharray="4 4" opacity=".85"/>
 <line x1={cursor.x} x2={cursor.x} y1={top} y2={bottom} stroke="#cbd5e1" strokeDasharray="4 4" opacity=".85"/>
 <circle cx={cursor.x} cy={cursor.y} r="3" fill="#e8eef6"/>
 <rect x={right+3} y={cursor.y-12} width="76" height="24" rx="4" fill="#d6e8fa"/>
 <text x={right+41} y={cursor.y+4} textAnchor="middle" fill="#10243a" fontSize="12" fontWeight="700">{fmt(priceAt(cursor))}</text>
 </g>}
 </svg><p role="status" style={{minHeight:22}}>{copy||'Move the crosshair to a price · Click the chart to copy that price'}</p></>
}
function App(){
 const [tf,setTf]=useState(()=>{try{return localStorage.getItem('simple-timeframe')==='M15'?'M15':'M5'}catch{return 'M5'}});
 const [now,setNow]=useState(Date.now()/1000);
 useEffect(()=>{const t=setInterval(()=>setNow(Date.now()/1000),1000);return()=>clearInterval(t)},[]);
 const step=tf==='M5'?300:900;
 const market=usePoll('/api/market?symbol=XAUUSD_l&timeframe='+tf+'&limit=60',4000);
 const live=usePoll('/api/live-chart/candles?timeframe='+tf,1500);
 const predictions=usePoll('/api/rolling-forecast?timeframe='+tf+'&cadence=1',5000);
 const bars=(market?.data?.bars??[]).filter(b=>validBar(b)&&b.time+step<=now).sort((a,b)=>a.time-b.time);
 const last=bars.at(-1),q=live?.data;
 const quote=!live?.error&&q?.status==='LIVE'&&positive(q.bid)&&positive(q.ask)&&q.ask>=q.bid&&Number.isFinite(q.quote_time)&&now-q.quote_time>=-3&&now-q.quote_time<=30&&Date.now()-live.received<10000?q:null;
 const forecast=!predictions?.error&&!market?.error&&Date.now()-predictions?.received<15000?chooseForecast(predictions?.data,tf,now,last,quote):null;
 const errors=[market?.error&&'Market history',live?.error&&'Live quote',predictions?.error&&'Forecast API'].filter(Boolean);
 const reason=errors.length?'Unavailable: '+errors.join(', '):!quote?'Waiting for a fresh MT5 quote':!last?'Waiting for candle history':predictions?.data?.monitor?.status==='WARMING_UP'?'Forecast worker warming up':!forecast?'Waiting for verified candle alignment and fresh prediction':null;
 const choose=t=>{setTf(t);try{localStorage.setItem('simple-timeframe',t)}catch{}};
 return <main className="simple-shell">
 <header><div className="identity"><span className="mark">A</span><div><h1>Amir AI</h1><p>Gold forecast</p></div></div><div className="timeframes" aria-label="Forecast timeframe">{['M5','M15'].map(t=><button key={t} aria-pressed={tf===t} className={tf===t?'active':''} onClick={()=>choose(t)}>{t}</button>)}</div></header>
 <section className="summary"><div><p className="eyebrow">XAUUSD · GOLD / USD</p><div className="price">{fmt(quote?.bid??last?.close)} <span>USD/oz</span></div><p>{quote?'Live bid · Ask '+fmt(quote.ask):last?'Last closed price · not live':'Connecting to MT5'}</p></div><div className="state"><span className={quote?'dot live':'dot'}/>{quote?'Market feed live':'Market feed unavailable'}<p>{forecast?'Forecast updated '+Math.max(0,Math.floor(now-forecast.issued))+'s ago':'Forecast not ready'}</p></div></section>
 <section className="panel"><div className="panel-head"><div><h2>Next five candles</h2><p>{tf} · refreshed each minute · closing price projections</p></div><span className="tag">{forecast?.status??'Waiting'}</span></div>
 <Chart bars={bars} forecast={forecast} quote={quote} step={step}/>
 {reason&&<div className="notice" role="status">{reason}. No stale predictions are displayed.</div>}
 <div className="forecast-grid">{Array.from({length:5},(_,i)=>{const b=forecast?.projected[i];return <div className="forecast-cell" key={i}><span>+{i+1} {b?'· '+clock(b.target):''}</span><strong className={b?(b.close>=b.open?'up':'down'):''}>{fmt(b?.close)}</strong><small>{b?(b.close-b.open>=0?'+':'')+fmt(b.close-b.open)+' USD':'Awaiting forecast'}</small></div>})}</div>
 <div className="foot"><span>Model: {forecast?names[forecast.key]??forecast.key:'—'}</span><span>+1 historical direction: {forecast?.accuracy?.n>=30?fmt(100*forecast.accuracy.direction_accuracy)+'% (n='+forecast.accuracy.n+')':'Not enough evidence'}</span></div>
 <p className="disclaimer">Forecast bodies illustrate projected closing prices, not future high/low prices. First body uses the current candle open when available, otherwise the M1 reference. Experimental predictions are not trade signals or guaranteed outcomes.</p></section>
 </main>
}
createRoot(document.getElementById('root')).render(<App/>);
