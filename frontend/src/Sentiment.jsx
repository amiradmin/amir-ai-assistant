import React,{useEffect,useState,useRef,useId} from 'react';
import './sentiment.css';
const FRAME_MINUTES={M15:15,H1:60,H4:240};
function TimeframeGauge({tf,assessment,now}){
 const gradient=useId();
 const score=assessment?.score;
 const valid=Number.isInteger(score)&&score>=-100&&score<=100;
 const stamp=Date.parse(assessment?.as_of);
 const stale=valid&&(assessment.stale||!Number.isFinite(stamp)||now-stamp>FRAME_MINUTES[tf]*120000||now<stamp);
 const label=!valid?'Unavailable':score>20?'Bullish alignment':score< -20?'Bearish alignment':'Mixed / neutral';
 const angle=Math.PI+(valid?score+100:100)*Math.PI/200;
 return <article className="sentiment-frame">
  <div className="heading"><b>{tf}</b><small className={stale||assessment?.provisional?'sentiment-frame-warn':''}>{!valid?'Unavailable':stale?'Stale':assessment.provisional?'Provisional':'Recent'}{valid&&stale&&assessment.provisional?' · Provisional':''}</small></div>
  <svg viewBox="0 0 220 145" role="img" aria-label={tf+' '+label+(valid?' '+score:'')}>
   <defs><linearGradient id={gradient}><stop stopColor="#e45560"/><stop offset=".5" stopColor="#eab83c"/><stop offset="1" stopColor="#10b981"/></linearGradient></defs>
   <path d="M25 105 A85 85 0 0 1 195 105" fill="none" stroke={valid?`url(#${gradient})`:'#39404a'} strokeWidth="13" strokeLinecap="round" opacity={stale ? 0.55 : 1}/>
   {valid&&<><line x1="110" y1="105" x2={110+73*Math.cos(angle)} y2={105+73*Math.sin(angle)} stroke="white" strokeWidth="2"/><circle cx="110" cy="105" r="4" fill="#8b7aff"/></>}
   <text x="110" y="92" fill="white" textAnchor="middle" fontSize="22">{valid?(score>0?'+'+score:score):'—'}</text>
   <text x="25" y="133" fill="#e45560" fontSize="10">Bearish</text><text x="195" y="133" fill="#10b981" fontSize="10" textAnchor="end">Bullish</text>
  </svg>
  <strong>{label}</strong><p>{assessment?.reason||'Generate a new AI Intelligence report to populate this gauge.'}</p>
  <small>Evidence as of {Number.isFinite(stamp)?new Date(stamp).toLocaleString():'—'}</small>
 </article>;
}
function ProviderTimeframes({provider,now}){
 const [report,setReport]=useState(null),[error,setError]=useState(false);
 useEffect(()=>{
  let active=true,busy=false;
  const controller=new AbortController();
  async function load(){
   if(busy)return;busy=true;
   try{const response=await fetch('/api/'+provider+'/skills',{signal:controller.signal});
    if(!response.ok)throw Error('Unavailable');
    const data=await response.json();
    if(active){setReport(data);setError(false);}
   }catch{if(active)setError(true);}finally{busy=false;}
  }
  load();const timer=setInterval(load,10000);
  return()=>{active=false;controller.abort();clearInterval(timer);};
 },[provider]);
 return <section className="sentiment-timeframes"><div className="heading"><h2>Technical alignment by timeframe</h2><a href="/ai-intelligence">Generate AI Intelligence report</a></div>
 <small>Independent AI assessment of stored closed candles · descriptive scores, not probabilities or trade signals.</small>
 {error&&<p role="status">Unable to refresh intelligence report. Last loaded scores may be outdated.</p>}
 <div className="sentiment-frame-grid">{Object.keys(FRAME_MINUTES).map(tf=><TimeframeGauge key={tf} tf={tf} assessment={report?.timeframes?.[tf]} now={now}/>)}</div>
 <small>Report generated: {report?.created_at?new Date(report.created_at).toLocaleString():'—'} · {report?.model||'No report yet'}</small></section>;
}
function SentimentPanel({provider}){
 const name=provider==="groq"?"Groq":"Gemini";
 const gradient=useId();
 const [data,setData]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[tab,setTab]=useState('Live Headlines');
 const [timing,setTiming]=useState(null),[now,setNow]=useState(Date.now()),[offset,setOffset]=useState(0);
 const pending=useRef(false);
 async function load(run=false){
  if(pending.current)return;pending.current=true;if(run){setBusy(true);setError('');}
  try{
   const r=await fetch(provider==='groq'?'/api/sentiment/groq':'/api/sentiment',run?{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}:{});
   const d=await r.json();
   if(d.next_analysis_at){setTiming(d);setOffset(new Date(d.server_time).getTime()-Date.now());}
   if(!r.ok||d.reason){if(run||d.reason!=='NO_ANALYSIS')setError(d.attempt_status?.message||d.reason||'Unavailable');else setError('');return;}
   setData(d);setError('');
  }catch{setError('API unavailable');}finally{pending.current=false;setBusy(false);}
 }
 useEffect(()=>{load();const poll=setInterval(()=>load(),10000);const clock=setInterval(()=>setNow(Date.now()),1000);return()=>{clearInterval(poll);clearInterval(clock);};},[]);
 const remaining=timing?Math.max(0,Math.ceil((new Date(timing.next_analysis_at).getTime()-now-offset)/1000)):null;
 const countdown=remaining==null?'—':Math.floor(remaining/60)+':'+String(remaining%60).padStart(2,'0');
 const health=timing?.attempt_status, running=busy||health?.state==='RUNNING';
 const status=!timing?'Connecting':!timing.configured?'Not configured':running?'Analyzing':health?.state==='SUCCESS'?'Last request successful':health?.state==='FAILED'?(health.http_status===503&&health.stage==='ai'?'Provider unavailable':'Last request failed'):health?.state==='INTERRUPTED'?'Interrupted':'Not tested';
 const score=data?.score,angle=Math.PI+(score+100)*Math.PI/200,total=data?.headlines?.length||0;
 return <section className="panel sentiment"><div className="heading"><div><h2>◉ AI Market Sentiment <small>{name} · Macro Intelligence</small></h2><small>Gold / US Dollar · {name} headline analysis</small></div><button className="gemini" disabled={!timing||running||remaining>0||timing?.configured===false} onClick={()=>load(true)}>{running?'Analyzing…':'↻ Analyze with '+name}</button></div><div className="sentiment-schedule"><div><small>Automatic analysis</small><b>{timing?.auto_enabled?'Every 5 minutes':timing?'Disabled':'Connecting…'}</b></div><div><small>Next available analysis (local time)</small><b>{timing?.configured===false?'Not configured':timing?new Date(timing.next_analysis_at).toLocaleString():'—'}</b></div><div><small>Countdown</small><b className="green">{timing?.configured===false?'—':remaining===0?'Available':countdown}</b></div><div><small>Last successful analysis</small><b>{data?.created_at?new Date(data.created_at).toLocaleString():'—'}</b></div></div><div className="tabs"><button className="active">XAU/USD</button></div><div className="sentiment-schedule"><div><small>Provider status</small><b>{status}</b></div><div><small>News feed · last attempt</small><b>{health?.news_ok===true?'Received':health?.news_ok===false?'Failed':'Not checked'}</b></div><div><small>Configured model</small><b>{timing?.configured_model||'—'}</b></div><div><small>Last failed attempt</small><b>{health?.state==='FAILED'?new Date(health.attempted_at).toLocaleString():'—'}</b></div></div>
 {running&&<div className="sentiment-progress" role="status"><b>{name} analysis in progress</b><progress aria-label="Analysis progress"/><small>Fetching headlines, analyzing and validating response. Temporary provider 503 errors may be retried.</small></div>}
 {(error||health?.message)&&<div className="sentiment-error" role="status">{error||health.message}{data&&<small>Showing the last successful analysis.</small>}</div>}
 <div className="sentiment-body"><svg viewBox="0 0 300 180" aria-label="Sentiment gauge"><defs><linearGradient id={gradient}><stop stopColor="#e45560"/><stop offset=".5" stopColor="#eab83c"/><stop offset="1" stopColor="#10b981"/></linearGradient></defs><path d="M 40 130 A 110 110 0 0 1 260 130" fill="none" stroke={`url(#${gradient})`} strokeWidth="17" strokeLinecap="round"/>{Number.isFinite(score)&&<><line x1="150" y1="130" x2={150+98*Math.cos(angle)} y2={130+98*Math.sin(angle)} stroke="white" strokeWidth="3"/><circle cx="150" cy="130" r="6" fill="#8b7aff"/></>}<text x="150" y="115" fill="white" textAnchor="middle" fontSize="24">{score??'—'}</text><text x="150" y="153" fill="#aaa" textAnchor="middle" fontSize="11">SCORE −100 TO +100</text><text x="40" y="172" fill="#e45560" fontSize="11">Bearish</text><text x="260" y="172" fill="#10b981" fontSize="11" textAnchor="end">Bullish</text></svg><div><small>AI SYNTHESIS · {total} HEADLINES</small><h2>{data?(score>20?'BULLISH':score< -20?'BEARISH':'NEUTRAL / BALANCED'):'NOT ANALYZED'}</h2><div className="sentiment-labels">{['bullish','neutral','bearish'].map(k=><span key={k}>{k} {total?Math.round(data.counts[k]/total*100)+'%':'—'}</span>)}</div><div className="sentiment-bar">{total>0&&['bullish','neutral','bearish'].map((k,i)=><div key={k} style={{width:100*data.counts[k]/total+'%',background:['#10b981','#888','#ef476f'][i]}}/>)}</div><p>{data?.summary||'Run analysis to assess recent headlines. No fabricated sentiment.'}</p><small>{data?.created_at?new Date(data.created_at).toLocaleString()+(data.stale?' · STALE':''):'5-minute request cooldown'} · Headline research only</small></div></div>
 <ProviderTimeframes provider={provider} now={now}/>
 <div className="tabs">{['Live Headlines','Drivers & Risks','Central Bank Stance'].map(t=><button key={t} className={tab===t?'active':''} onClick={()=>setTab(t)}>{t}</button>)}</div>
 {tab==='Live Headlines'&&data?.headlines.map(h=><article key={h.id} className="headline"><small>{h.source} · {new Date(h.published).toLocaleString()}</small><a href={h.url} target="_blank" rel="noreferrer">{h.title}</a><span className={h.score>10?'green':h.score< -10?'red':''}>{h.score}</span></article>)}
 {tab==='Drivers & Risks'&&<div><h3>Drivers</h3>{data?.drivers.map((v,i)=><p key={i}>{v}</p>)}<h3>Risks</h3>{data?.risks.map((v,i)=><p key={i}>{v}</p>)}</div>}
 {tab==='Central Bank Stance'&&<p>{data?.central_bank||'No evidence available.'}</p>}</section>
}

export default function Sentiment(){return <><SentimentPanel provider="gemini"/><SentimentPanel provider="groq"/></>;}
