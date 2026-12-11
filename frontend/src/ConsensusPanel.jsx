import React,{useEffect,useState,useRef,useId} from 'react';
import {PROVIDERS,LABELS,FRAMES,consensus,direction} from './consensus.js';
import {GaugePerformance} from './GaugePerformance.jsx';
import CombinedPredictionChart from './CombinedPredictionChart.jsx';
import DirectForecastPanel from './DirectForecastPanel.jsx';
import SignalDisclosure,{useDisclosurePreference} from './SignalDisclosure.jsx';
const signed=v=>v===null?'—':v>0?'+'+v:String(v);
export default function ConsensusPanel({signalsPage,stats,statsError}){
 const [methodOpen,setMethodOpen]=useDisclosurePreference(signalsPage?'consensus/method':null);
 const [saved,setSaved]=useState({}),[now,setNow]=useState(Date.now());
 const gradient=useId(),refresh=useRef(()=>{});
 useEffect(()=>{
  let alive=true,busy=false,queued=false;
  const controller=new AbortController();
  async function load(){
   if(busy){queued=true;return;}busy=true;
   try{
    const entries=await Promise.all(PROVIDERS.map(async provider=>{
     const endpoints={sentiment:provider==='gemini'?'/api/sentiment':'/api/sentiment/'+provider,skills:'/api/'+provider+'/skills'};
     const pairs=await Promise.all(Object.entries(endpoints).map(async ([kind,url])=>{
      try{const response=await fetch(url,{signal:controller.signal,cache:'no-store'});if(!response.ok)throw Error('Refresh failed');return [kind,{data:await response.json()}];}
      catch{return [kind,{error:true}];}
     }));
     return [provider,Object.fromEntries(pairs)];
    }));
    if(alive)setSaved(Object.fromEntries(entries));
   }finally{busy=false;if(alive&&queued){queued=false;load();}}
  }
  refresh.current=load;load();
  const poll=setInterval(load,10000),clock=setInterval(()=>setNow(Date.now()),1000);
  window.addEventListener('amir-analysis-saved',load);
  return()=>{alive=false;controller.abort();clearInterval(poll);clearInterval(clock);window.removeEventListener('amir-analysis-saved',load);};
 },[]);
 return <section className="panel sentiment consensus" id={signalsPage?'signals-consensus':undefined} tabIndex={signalsPage?-1:undefined}><div className="heading"><div><h2>AI Consensus Engine</h2><small>Gold / US Dollar · {PROVIDERS.map(provider=>LABELS[provider]).join(' + ')}</small></div><button className="gemini" onClick={()=>refresh.current()}>Refresh saved data</button></div>
 <p className="consensus-note">At least two eligible providers are required. Technical reports must use the same closed candle.</p>
 <details className="signals-disclosure" open={methodOpen} onToggle={e=>setMethodOpen(e.currentTarget.open)}>
  <summary>How consensus is calculated</summary>
  <p className="consensus-note">Eligible scores are averaged equally. Provisional, stale and unavailable data are excluded. Headline reports must be under two hours old, with headlines no older than 24 hours. Providers may use different headline sets. This uses saved reports and makes no additional AI requests.</p>
  <p className="consensus-note">The probability uses past readings in the same bullish, neutral or bearish range. Accuracy uses bullish and bearish calls from the most recent 30% of matched readings. A flat return counts as neither a rise nor a correct directional call. Outcomes start at the next M15 candle open and use non-overlapping windows of closed candles. Each percentage needs at least 30 applicable observations from the last 90 days.</p>
 </details>
 <div className="consensus-grid">{['Fundamental',...Object.keys(FRAMES)].map(frame=>{
  const c=consensus(saved,frame,now),angle=Math.PI+((c.score??0)+100)*Math.PI/200;
  return <article className="sentiment-frame consensus-card" key={frame}><div className="heading"><b>{frame}</b><small>{c.count}/{c.rows.length} included</small></div>
   {signalsPage&&<strong>{signed(c.score)} · {c.score===null?'No consensus':direction(c.score)}</strong>}
   <SignalDisclosure enabled={signalsPage} storageKey={'consensus/'+frame} title="Gauge and provider details" summary={c.agreement}>
   <svg viewBox="0 0 220 145" role="img" aria-label={frame+' consensus '+signed(c.score)}><defs><linearGradient id={gradient+frame}><stop stopColor="#e45560"/><stop offset=".5" stopColor="#eab83c"/><stop offset="1" stopColor="#10b981"/></linearGradient></defs><path d="M25 105 A85 85 0 0 1 195 105" fill="none" stroke={c.score===null?'#39404a':'url(#'+gradient+frame+')'} strokeWidth="13" strokeLinecap="round"/>{c.score!==null&&<><line x1="110" y1="105" x2={110+73*Math.cos(angle)} y2={105+73*Math.sin(angle)} stroke="white" strokeWidth="2"/><circle cx="110" cy="105" r="4" fill="#8b7aff"/></>}<text x="110" y="92" fill="white" textAnchor="middle" fontSize="22">{signed(c.score)}</text><text x="25" y="133" fill="#e45560" fontSize="10">Bearish</text><text x="195" y="133" fill="#10b981" fontSize="10" textAnchor="end">Bullish</text></svg>
   <strong>{c.score===null?'No consensus':direction(c.score)} · {c.agreement}</strong>
   <GaugePerformance frame={frame} score={c.score} result={stats?.frames?.[frame]} error={statsError} emptyLabel="No consensus"/>
   {c.rows.map(row=><div key={row.provider} className="consensus-provider"><div><b>{LABELS[row.provider]}</b><span className={row.status==='Included'?'':'sentiment-frame-warn'}>{signed(row.score)}</span></div><div className="consensus-track"><i style={{left:(row.score<0?50+row.score/2:50)+'%',width:Math.abs(row.score??0)/2+'%',background:row.score<0?'#e45560':'#10b981',opacity:row.status==='Included'?1:.35}}/></div><small>{row.status}{row.stamp?' · '+new Date(row.stamp).toLocaleString():''}</small><small>{row.model||'No saved model'}</small></div>)}
   </SignalDisclosure>
  </article>;
 })}</div>
 <SignalDisclosure enabled={signalsPage} storageKey="comparison" title="AI prediction comparison" summary="M15 · H1 · H4"><div className="combined-forecast-section"><h3>AI prediction comparison · synchronized history</h3><p className="consensus-note">All three providers are compared against the same realized price at matching target timestamps. Select a forecast or toggle provider lines.</p><div className="combined-forecast-grid">{Object.keys(FRAMES).map(frame=><CombinedPredictionChart key={frame} frame={frame} result={stats?.synchronized?.[frame]} error={statsError}/>)}</div></div></SignalDisclosure><DirectForecastPanel compact={signalsPage}/></section>;
}
