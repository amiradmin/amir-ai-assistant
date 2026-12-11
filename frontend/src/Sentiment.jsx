import { TradeSetup } from './ManualSetup';
import {FRAMES, LABELS, PROVIDERS, consensus, direction} from './consensus.js';
import React,{useEffect,useState,useRef,useId} from 'react';
import './sentiment.css';
import {researchFetch} from './researchFetch.js';
import ConsensusPanel from './ConsensusPanel.jsx';
import SignalDisclosure,{useDisclosurePreference} from './SignalDisclosure.jsx';
import TimeframeForecast,{useForecastBars} from './TimeframeForecast.jsx';
import PredictionVsActualChart from './PredictionVsActualChart.jsx';
import {GaugePerformance,useGaugePerformance} from './GaugePerformance.jsx';
const FRAME_MINUTES=FRAMES;

function ProviderSetup({name, report, action, reason, assessments, excluded, unavailable, showLevel}){
 const phase=report?.analysis?.market_regime;
 const m15=report?.evidence?.technical?.M15;
 const level=action==='BUY'?m15?.prior_20_high:m15?.prior_20_low;
 const hasLevel=action!=='WAIT'&&m15?.status==='AVAILABLE'&&Number.isFinite(level)&&level>0;
 const qualifier=unavailable?'Current report unavailable':excluded.length?'Limited evidence · '+excluded.join(', '):'Saved Gemini assessment';
 const evidenceTime=Date.parse(assessments[0].stamp);
 const price=hasLevel?new Intl.NumberFormat(undefined,{minimumFractionDigits:2,maximumFractionDigits:8}).format(level):null;
 const side=action==='BUY'?'above':'below';
 return <dl>
  <dt><strong>Market phase</strong></dt>
  <dd>{typeof phase==='string'&&phase.trim()?<>{phase} <small>{qualifier}</small></>:'Run Analyze Timeframes to get the '+name+' market-phase assessment.'}</dd>
  {showLevel && <><dt><strong>{hasLevel?'Conditional entry level · '+price:'Entry level · —'}</strong></dt>
  <dd>{hasLevel?<>Watch for an M15 close {side} {price}, then a retest of that level and another close {side} it. The level is the {action==='BUY'?'high':'low'} of the 20 M15 candles preceding the report’s latest candle.{Number.isFinite(evidenceTime)&&<small>Evidence as of {new Date(evidenceTime).toLocaleString()}</small>}</>:action==='WAIT'?reason:'The report has no eligible M15 level. Run Analyze Timeframes to update it.'}</dd></>}
 </dl>;
}

function ProviderTradeBias({provider, report, now, unavailable, showLevel}){
 const name=LABELS[provider];
 const saved={[provider]:{skills:{data:report}}};
 const frames=['M15','H1'];
 const assessments=frames.map(frame=>consensus(saved,frame,now).rows.find(row=>row.provider===provider));
 const excluded=assessments.flatMap((row,index)=>row.status==='Included'?[]:[frames[index]+' '+row.status.toLowerCase()]);
 let action='WAIT';
 let reason='M15 and H1 need to agree on a direction.';
 if(unavailable){
  reason='A current '+name+' report is unavailable.';
 }else if(excluded.length){
  reason=excluded.join(', ')+'.';
 }else{
  const [m15,h1]=assessments.map(row=>direction(row.score));
  if(m15===h1&&m15!=='Neutral'){
   action=m15==='Bullish'?'BUY':'SELL';
   reason='M15 and H1 both show '+m15.toLowerCase()+' alignment.';
  }
 }
 return <div className="sentiment-frame" aria-live="polite">
  <strong>{name} trade bias · {action}</strong>
  <p>{reason}</p>
  <small>BUY requires both scores above +20. SELL requires both below −20.</small>
  <ProviderSetup name={name} report={report} action={action} reason={reason} assessments={assessments} excluded={excluded} unavailable={unavailable} showLevel={showLevel}/>
 </div>;
}
function TimeframeGauge({tf,assessment,now,stats,statsError,evidence,bars,createdAt,compact,provider}){
 const gradient=useId();
 const score=assessment?.score;
 const valid=Number.isInteger(score)&&score>=-100&&score<=100;
 const stamp=Date.parse(assessment?.as_of);
 const stale=valid&&(assessment.stale||!Number.isFinite(stamp)||now-stamp>FRAME_MINUTES[tf]*120000||now<stamp);
 const label=!valid?'No assessment':score>20?'Bullish alignment':score< -20?'Bearish alignment':'Mixed / neutral';
 const angle=Math.PI+(valid?score+100:100)*Math.PI/200;
 return <article className="sentiment-frame">
  <div className="heading"><b>{tf}</b><small className={stale||assessment?.provisional?'sentiment-frame-warn':''}>{!valid?'No score':stale?'Stale':assessment.provisional?'Provisional':'Recent'}{valid&&stale&&assessment.provisional?' · Provisional':''}</small></div>
  {compact&&<strong>{valid?(score>0?'+'+score:score):'—'} · {label}</strong>}
  <SignalDisclosure enabled={compact} storageKey={provider+'/gauge/'+tf} title="Gauge, outlook and history">
  <svg viewBox="0 0 220 145" role="img" aria-label={tf+' '+label+(valid?' '+score:'')}>
   <defs><linearGradient id={gradient}><stop stopColor="#e45560"/><stop offset=".5" stopColor="#eab83c"/><stop offset="1" stopColor="#10b981"/></linearGradient></defs>
   <path d="M25 105 A85 85 0 0 1 195 105" fill="none" stroke={valid?`url(#${gradient})`:'#39404a'} strokeWidth="13" strokeLinecap="round" opacity={stale ? 0.55 : 1}/>
   {valid&&<><line x1="110" y1="105" x2={110+73*Math.cos(angle)} y2={105+73*Math.sin(angle)} stroke="white" strokeWidth="2"/><circle cx="110" cy="105" r="4" fill="#8b7aff"/></>}
   <text x="110" y="92" fill="white" textAnchor="middle" fontSize="22">{valid?(score>0?'+'+score:score):'—'}</text>
   <text x="25" y="133" fill="#e45560" fontSize="10">Bearish</text><text x="195" y="133" fill="#10b981" fontSize="10" textAnchor="end">Bullish</text>
  </svg>
  <strong>{label}</strong>
  <GaugePerformance frame={tf} score={valid&&!stale&&!assessment.provisional?score:null} result={stats} error={statsError}/>
  <TimeframeForecast tf={tf} assessment={assessment} evidence={evidence} bars={bars} stats={stats} now={now} createdAt={createdAt}/>
  <PredictionVsActualChart tf={tf} points={stats?.series} error={statsError} diagnostics={stats?.comparison_diagnostics}/>
  <p>{assessment?.reason||'Generate a new AI Intelligence report to populate this gauge.'}</p>
  <small>Evidence as of {Number.isFinite(stamp)?new Date(stamp).toLocaleString():'—'}</small>
 </SignalDisclosure>
 </article>;
}
function formatUpdateAge(timestamp, now) {
 const updatedAt = Date.parse(timestamp);
 if (!Number.isFinite(updatedAt)) return '—';
 const minutes = Math.floor(Math.max(0, now - updatedAt) / 60000);
 if (minutes === 0) return 'Just now';
 if (minutes < 60) return `${minutes} min ago`;
 if (minutes < 1440) return `${Math.floor(minutes / 60)} hr ago`;
 const days = Math.floor(minutes / 1440);
 return `${days} ${days === 1 ? 'day' : 'days'} ago`;
}
function ProviderTimeframes({provider,now,monitor,stats,statsError,forecastBars,compact}){
 const [report,setReport]=useState(null),[error,setError]=useState(''),[refreshError,setRefreshError]=useState(false),[busy,setBusy]=useState(false),[until,setUntil]=useState(0),[ready,setReady]=useState(false);
 const pending=useRef(false),alive=useRef(false),controllerRef=useRef(null),savedReportAt=useRef(null);
 const endpoint='/api/'+provider+'/skills',name=LABELS[provider];
 async function load(run=false){
  if(pending.current)return;
  pending.current=true;
  const controller=controllerRef.current;
  if(run){setBusy(true);setError('');}
  try{
   const response=await researchFetch(endpoint,{signal:controller.signal,...(run?{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}:{})});
   const data=await response.json();
   if(!alive.current||controller.signal.aborted)return;
   if(Number.isFinite(data.retry_after))setUntil(Date.now()+data.retry_after*1000);
   if(!response.ok)throw Error(data.message||data.reason||'Analysis unavailable');
   const reportAdvanced=data.created_at && Date.parse(data.created_at)>Date.parse(savedReportAt.current);
   savedReportAt.current=data.created_at ?? savedReportAt.current;
   setReport(data);setReady(true);setRefreshError(false);
   if(run||reportAdvanced)setError('');
   if(run)window.dispatchEvent(new Event('amir-analysis-saved'));
  }catch(e){if(alive.current&&!controller.signal.aborted){if(run)setError(e instanceof TypeError ? 'Connection lost during analysis. Checking for a saved report before retrying.' : e.message);else setRefreshError(true);}}
  finally{
   if(alive.current&&!controller.signal.aborted){
    pending.current=false;
    if(run){await load();if(alive.current&&!controller.signal.aborted)setBusy(false);}
   }
  }
 }
 useEffect(()=>{
  alive.current=true;pending.current=false;savedReportAt.current=null;
  const controller=new AbortController();controllerRef.current=controller;
  load();const timer=setInterval(()=>load(),10000);
  return()=>{alive.current=false;controller.abort();clearInterval(timer);};
 },[provider]);
 const remaining=Math.max(0,Math.ceil((until-now)/1000));
 const countdown=Math.floor(remaining/60)+':'+String(remaining%60).padStart(2,'0');
 return <section className="sentiment-timeframes"><div className="heading"><h2>Technical alignment by timeframe</h2><button className="gemini" disabled={!ready||busy||remaining>0||report?.configured===false} onClick={()=>load(true)}>{busy?'Analyzing…':'Analyze Timeframes · '+name}</button></div>
 <small>Independent AI assessment of stored closed candles · descriptive scores, not probabilities or trade signals.</small>
 <SignalDisclosure enabled={compact} storageKey={provider+'/schedule'} title="Analysis schedule" summary={formatUpdateAge(report?.created_at,now)}><div className="sentiment-schedule"><div><small>Next available analysis</small><b>{!ready?'—':report?.configured===false?'Not configured':remaining?new Date(until).toLocaleString():'Available now'}</b></div><div><small>Countdown</small><b className="green">{!ready?'—':report?.configured===false?'—':remaining?countdown:'Available'}</b></div><div><small>Last update</small><b>{formatUpdateAge(report?.created_at, now)}</b></div><div><small>Full research report</small><a href="/ai-intelligence">Open AI Intelligence</a></div></div></SignalDisclosure>
 {busy&&<div className="sentiment-progress" role="status"><b>{name} timeframe analysis in progress</b><progress aria-label="Timeframe analysis progress"/><small>Building technical evidence and generating research report…</small></div>}
 {error&&<div className="sentiment-error" role="alert">{error}<small>Previously saved assessments are preserved.</small></div>}
 {refreshError&&<p role="status">Unable to refresh intelligence report. Last loaded scores may be outdated.</p>}
 <ProviderTradeBias provider={provider} report={report} now={now} showLevel={!monitor} unavailable={busy||!!error||refreshError||report?.configured===false}/>
 {monitor && <SignalDisclosure enabled={compact} storageKey={provider+'/setup'} title="Trade setup and levels" summary={monitor.data?.status?.replaceAll("_"," ")||"Checking monitor"}><TradeSetup monitor={monitor}/></SignalDisclosure>}
 <div className="sentiment-frame-grid">{Object.keys(FRAME_MINUTES).map(tf=><TimeframeGauge provider={provider} compact={compact} key={tf} tf={tf} assessment={report?.timeframes?.[tf]} now={now} stats={stats?.[tf]} statsError={statsError} evidence={report?.evidence?.technical?.[tf]} bars={forecastBars?.[tf]} createdAt={report?.created_at}/>)}</div>
 <small>Report generated: {report?.created_at?new Date(report.created_at).toLocaleString():'—'} · {report?.model||'No report yet'}</small></section>;
}
function SentimentPanel({provider,signalsPage,monitor,stats,statsError,forecastBars}){
 const name=LABELS[provider];
 const gradient=useId();
 const detailsId=useId();
 const [expanded,setExpanded]=useDisclosurePreference(signalsPage?provider+'/news-details':null);
 const [headlineOpen,setHeadlineOpen]=useDisclosurePreference(signalsPage?provider+'/headline':null);
 const [providerDetailsOpen,setProviderDetailsOpen]=useDisclosurePreference(signalsPage?provider+'/provider-details':null);
 const [data,setData]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[tab,setTab]=useState('Live Headlines');
 const [timing,setTiming]=useState(null),[now,setNow]=useState(Date.now()),[offset,setOffset]=useState(0);
 const pending=useRef(false);
 async function load(run=false){
  if(pending.current)return;pending.current=true;if(run){setBusy(true);setError('');}
  try{
   const r=await researchFetch(provider==='gemini'?'/api/sentiment':'/api/sentiment/'+provider,run?{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}:{});
   const d=await r.json();
   if(d.next_analysis_at){setTiming(d);setOffset(new Date(d.server_time).getTime()-Date.now());}
   if(!r.ok||d.reason){if(run||d.reason!=='NO_ANALYSIS')setError(d.attempt_status?.message||d.reason||'Unavailable');else setError('');return;}
   setData(d);setError('');if(run)window.dispatchEvent(new Event('amir-analysis-saved'));
  }catch(e){setError(e.message||'API unavailable');}finally{pending.current=false;setBusy(false);}
 }
 useEffect(()=>{load();const poll=setInterval(()=>load(),10000);const clock=setInterval(()=>setNow(Date.now()),1000);return()=>{clearInterval(poll);clearInterval(clock);};},[]);
 const remaining=timing?Math.max(0,Math.ceil((new Date(timing.next_analysis_at).getTime()-now-offset)/1000)):null;
 const countdown=remaining==null?'—':Math.floor(remaining/60)+':'+String(remaining%60).padStart(2,'0');
 const health=timing?.attempt_status, running=busy||(health?.state==='RUNNING'&&now+offset-Date.parse(health.attempted_at)<150000);
 const status=!timing?'Connecting':!timing.configured?'Not configured':running?'Analyzing':health?.state==='SUCCESS'?'Last request successful':health?.state==='FAILED'?(health.http_status===503&&health.stage==='ai'?'Provider unavailable':'Last request failed'):(health?.state==='INTERRUPTED'||health?.state==='RUNNING')?'Interrupted':'Not tested';
 const score=data?.score,angle=Math.PI+(score+100)*Math.PI/200,total=data?.headlines?.length||0;
 const headlineNow = now + offset;
 const headlineTime = Date.parse(data?.created_at);
 const headlinesEligible = Number.isInteger(score) && score >= -100 && score <= 100
  && !data.stale && headlineNow >= headlineTime && headlineNow - headlineTime <= 7200000
  && total > 0 && data.headlines.every(headline => {
   const age = headlineNow - Date.parse(headline.published);
   return age >= 0 && age <= 86400000;
  });
 const headlineAnalysis = <>
 <div className="heading"><h3>Headline sentiment</h3><button className="gemini" disabled={!timing||running||remaining>0||timing?.configured===false} onClick={()=>load(true)}>{running?'Analyzing…':'↻ Analyze with '+name}</button></div>
 <div className="sentiment-schedule"><div><small>Next available analysis (local time)</small><b>{timing?.configured===false?'Not configured':timing?new Date(timing.next_analysis_at).toLocaleString():'—'}</b></div><div><small>Countdown</small><b className="green">{timing?.configured===false?'—':remaining===0?'Available':countdown}</b></div><div><small>Last successful analysis</small><b>{data?.created_at?new Date(data.created_at).toLocaleString():'—'}</b></div><div><small>Last update</small><b>{formatUpdateAge(data?.created_at, now + offset)}</b></div></div><details className="signals-disclosure" open={providerDetailsOpen} onToggle={e=>setProviderDetailsOpen(e.currentTarget.open)}><summary>Provider details <span>· {status}</span></summary><div className="sentiment-schedule"><div><small>News feed · last attempt</small><b>{health?.news_ok===true?'Received':health?.news_ok===false?'Failed':'Not checked'}</b></div><div><small>Configured model</small><b>{timing?.configured_model||'—'}</b></div><div><small>Last failed attempt</small><b>{health?.state==='FAILED'?new Date(health.attempted_at).toLocaleString():'—'}</b></div></div></details>
 {running&&<div className="sentiment-progress" role="status"><b>{name} analysis in progress</b><progress aria-label="Analysis progress"/><small>Fetching headlines, analyzing and validating response. Temporary provider 503 errors may be retried.</small></div>}
 {(error||health?.message)&&<div className="sentiment-error" role="status">{error||health.message}{data&&<small>Showing the last successful analysis.</small>}</div>}
 <div className="sentiment-body"><svg viewBox="0 0 300 180" aria-label="Sentiment gauge"><defs><linearGradient id={gradient}><stop stopColor="#e45560"/><stop offset=".5" stopColor="#eab83c"/><stop offset="1" stopColor="#10b981"/></linearGradient></defs><path d="M 40 130 A 110 110 0 0 1 260 130" fill="none" stroke={`url(#${gradient})`} strokeWidth="17" strokeLinecap="round"/>{Number.isFinite(score)&&<><line x1="150" y1="130" x2={150+98*Math.cos(angle)} y2={130+98*Math.sin(angle)} stroke="white" strokeWidth="3"/><circle cx="150" cy="130" r="6" fill="#8b7aff"/></>}<text x="150" y="115" fill="white" textAnchor="middle" fontSize="24">{score??'—'}</text><text x="150" y="153" fill="#aaa" textAnchor="middle" fontSize="11">SCORE −100 TO +100</text><text x="40" y="172" fill="#e45560" fontSize="11">Bearish</text><text x="260" y="172" fill="#10b981" fontSize="11" textAnchor="end">Bullish</text></svg><div><small>AI SYNTHESIS · {total} HEADLINES</small><h2>{data?(score>20?'BULLISH':score< -20?'BEARISH':'NEUTRAL / BALANCED'):'NOT ANALYZED'}</h2><div className="sentiment-labels">{['bullish','neutral','bearish'].map(k=><span key={k}>{k} {total?Math.round(data.counts[k]/total*100)+'%':'—'}</span>)}</div><div className="sentiment-bar">{total>0&&['bullish','neutral','bearish'].map((k,i)=><div key={k} style={{width:100*data.counts[k]/total+'%',background:['#10b981','#888','#ef476f'][i]}}/>)}</div><GaugePerformance frame="Fundamental" score={headlinesEligible?score:null} result={stats?.Fundamental} error={statsError}/>
 <p>{data?.summary||'Run analysis to assess recent headlines. No fabricated sentiment.'}</p><small>{data?.created_at?new Date(data.created_at).toLocaleString()+(data.stale?' · STALE':''):'5-minute request cooldown'} · {data?.model||'No model result yet'} · Headline research only</small></div></div>

 <div className="sentiment-details">
 <button type="button" className="sentiment-details-toggle" aria-expanded={expanded} aria-controls={detailsId} onClick={()=>setExpanded(!expanded)}>
 <span><b>News &amp; analysis details</b><small>{total} headlines · Drivers &amp; Risks · Central Bank Stance</small></span><span className="sentiment-details-action">{expanded?'Collapse':'Expand'} <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" className={expanded?'expanded':''}><path d="m6 9 6 6 6-6" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/></svg></span>
 </button>
 <div id={detailsId} hidden={!expanded} className="sentiment-details-content">
 <div className="tabs">{['Live Headlines','Drivers & Risks','Central Bank Stance'].map(t=><button key={t} className={tab===t?'active':''} onClick={()=>setTab(t)}>{t}</button>)}</div>
 {tab==='Live Headlines'&&data?.headlines.map(h=><article key={h.id} className="headline"><small>{h.source} · {new Date(h.published).toLocaleString()}</small><a href={h.url} target="_blank" rel="noreferrer">{h.title}</a><span className={h.score>10?'green':h.score< -10?'red':''}>{h.score}</span></article>)}
 {tab==='Drivers & Risks'&&<div><h3>Drivers</h3>{data?.drivers.map((v,i)=><p key={i}>{v}</p>)}<h3>Risks</h3>{data?.risks.map((v,i)=><p key={i}>{v}</p>)}</div>}
 {tab==='Central Bank Stance'&&<p>{data?.central_bank||'No evidence available.'}</p>}
 </div></div>
 </>;
 return <section className="panel sentiment" id={signalsPage?'signals-'+provider:undefined} tabIndex={signalsPage?-1:undefined}><div className="heading"><div><h2>{name} <small>Market sentiment</small></h2><small>Gold / US Dollar</small></div></div>
 <SignalDisclosure enabled={signalsPage} storageKey={provider+'/main'} anchor={'signals-'+provider} title={name+' technical analysis and news'} summary={monitor?.data?.status?.replaceAll("_"," ")||status}>
 {signalsPage?<ProviderTimeframes compact provider={provider} now={now} monitor={monitor} stats={stats} statsError={statsError} forecastBars={forecastBars}/>:null}
 {signalsPage?<details className="signals-disclosure" open={headlineOpen} onToggle={e=>setHeadlineOpen(e.currentTarget.open)}>
  <summary>Headline analysis{Number.isFinite(score)?' · Score '+score:''}</summary>
  {headlineAnalysis}
 </details>:headlineAnalysis}
 {!signalsPage&&<ProviderTimeframes provider={provider} now={now} monitor={monitor} stats={stats} statsError={statsError} forecastBars={forecastBars}/>}
 </SignalDisclosure>
 </section>;
}

export default function Sentiment({signalsPage=false,monitors}){
 const {stats,statsError}=useGaugePerformance();
 const forecastBars=useForecastBars();
 return <><ConsensusPanel signalsPage={signalsPage} stats={stats} statsError={statsError}/>
  {PROVIDERS.map(provider=><SentimentPanel key={provider} provider={provider} signalsPage={signalsPage}
   monitor={monitors?.[provider]} stats={stats?.providers?.[provider]} statsError={statsError} forecastBars={forecastBars}/>)}</>;
}
