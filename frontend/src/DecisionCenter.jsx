import React,{useEffect,useState} from 'react';
const frames={M5:300,M15:900,H1:3600,H4:14400};
const endpoints={ridge:'/api/kalman-shadow?timeframe=M15',source:'/api/kalman-rl-forward',v9:'/api/kalman-online/v9',v10:'/api/kalman-online/v10',v11:'/api/kalman-online/v11',v12:'/api/kalman-online/v12',...Object.fromEntries(Object.keys(frames).map(f=>[f,'/api/market?symbol=XAUUSD_l&timeframe='+f+'&limit=180&kalman=1']))};
const fmt=v=>Number.isFinite(v)?v.toFixed(2):'—';
const pct=v=>Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
const action=v=>v===1?'BUY':v===-1?'SELL':v===0?'WAIT':'—';
const stamp=v=>Number.isFinite(Date.parse(v))?new Date(v).toLocaleString():'—';
const words=v=>String(v??'Unavailable').replaceAll('_',' ');
function useSnapshot(){
 const [snapshot,setSnapshot]=useState({}),[clock,setClock]=useState(Date.now()),[refresh,setRefresh]=useState(0);
 useEffect(()=>{
  let busy=false;const c=new AbortController();
  async function poll(){if(busy)return;busy=true;
   try{const entries=await Promise.all(Object.entries(endpoints).map(async([k,url])=>{
    try{const r=await fetch(url,{cache:'no-store',signal:AbortSignal.any([c.signal,AbortSignal.timeout(10000)])});
     if(!r.ok)throw Error('HTTP '+r.status);return [k,{data:await r.json()}];
    }catch(e){return [k,{error:e.message}]}
   }));if(!c.signal.aborted){setSnapshot(Object.fromEntries(entries));setClock(Date.now())}}
   finally{busy=false}
  }
  poll();const t=setInterval(poll,15000),tick=setInterval(()=>setClock(Date.now()),1000);
  return()=>{c.abort();clearInterval(t);clearInterval(tick)};
 },[refresh]);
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
function matches(r,origin,ref,h,now){
 return !!r&&Date.parse(r.origin)===origin&&Date.parse(r.target)===origin+h*900000&&Date.parse(r.issued_at)>=origin&&Date.parse(r.issued_at)<=now&&Date.parse(r.issued_at)<origin+900000&&r.reference===ref;
}
function Metric({label,value,detail}){return <div className="metric"><small>{label}</small><strong>{value}</strong>{detail&&<small>{detail}</small>}</div>}
function Outlook({bars,rows,setup,overlays,missing}){
 const history=bars.slice(-48).filter(b=>[b.open,b.high,b.low,b.close].every(Number.isFinite));
 if(!history.length)return <p>Waiting for verified closed M15 bars.</p>;
 const reference=history.at(-1).close,prices=rows.length===5?rows.map(r=>r.decision.v9_price):[];
 const levels=setup?.action?[['Entry low',setup.entry_low,'#76a5ef'],['Entry high',setup.entry_high,'#76a5ef'],['Stop',setup.stop,'#f05268'],['Target',setup.target,'#20c997']]:[];
 const all=[...history.flatMap(b=>[b.low,b.high]),...prices,...overlays.flatMap(v=>v.prices),...levels.map(v=>v[1])].filter(Number.isFinite);
 const min=Math.min(...all),max=Math.max(...all),pad=Math.max((max-min)*.08,.01),lo=min-pad,hi=max+pad;
 const y=p=>20+(hi-p)/(hi-lo)*240,x=i=>14+i*740/Math.max(1,history.length-1),split=754,dx=30;
 return <svg viewBox="0 0 1000 300" width="100%" role="img" aria-label="Historical M15 candles and independent experimental forecast overlays">
  {[0,1,2,3,4].map(i=>{const p=hi-(hi-lo)*i/4;return <g key={i}><line x1="10" x2="915" y1={y(p)} y2={y(p)} stroke="#8996a9" opacity=".23"/><text x="920" y={y(p)+4} fontSize="12" fill="currentColor">{fmt(p)}</text></g>})}
  {history.map((b,i)=>{const c=b.close>=b.open?'#20c997':'#f05268';return <g key={b.time}><line x1={x(i)} x2={x(i)} y1={y(b.high)} y2={y(b.low)} stroke={c}/><rect x={x(i)-4} y={Math.min(y(b.open),y(b.close))} width="8" height={Math.max(1,Math.abs(y(b.open)-y(b.close)))} fill={c}/></g>})}
  <line x1={split} x2={split} y1="8" y2="268" stroke="currentColor" opacity=".5" strokeDasharray="4 4"/>
  {levels.map(([label,p,c])=><g key={label}><line x1={split} x2="915" y1={y(p)} y2={y(p)} stroke={c} strokeDasharray="4 3"/><title>{label}: {fmt(p)}</title></g>)}
  {prices.length===5&&<><polyline points={[reference,...prices].map((p,i)=>(split+i*dx)+','+y(p)).join(' ')} fill="none" stroke="#38bdf8" strokeWidth="2" strokeDasharray="4 3"/>{prices.map((p,i)=>{const prev=i?prices[i-1]:reference,c=rows[i].decision.action===1?'#20c997':rows[i].decision.action===-1?'#f05268':'#8996a9';return <g key={i}><rect x={split+(i+1)*dx-5} y={Math.min(y(prev),y(p))} width="10" height={Math.max(2,Math.abs(y(prev)-y(p)))} fill={c} opacity=".7"/><title>+{i+1} · {fmt(p)} · {action(rows[i].decision.action)}</title><text x={split+(i+1)*dx} y="286" textAnchor="middle" fill="currentColor" fontSize="11">+{i+1}</text></g>})}</>}
  {overlays.map(line=><g key={line.key}><polyline points={[reference,...line.prices].map((p,i)=>(split+i*dx)+','+y(p)).join(' ')} fill="none" stroke={line.color} strokeWidth="2" strokeDasharray={line.key==='original'?'7 3':'3 3'}/>{line.prices.map((p,i)=><g key={i}><circle cx={split+(i+1)*dx} cy={y(p)} r="3" fill={line.color}/><title>{line.label} +{i+1} · {fmt(p)}</title></g>)}</g>)}
  {!prices.length&&overlays.length===0&&<g><text x="835" y="125" fontSize="11" fill="currentColor" textAnchor="middle">No forecast displayed</text><text x="835" y="142" fontSize="9" fill="#8996a9" textAnchor="middle">{missing}</text></g>}
  {!prices.length&&overlays.length>0&&[1,2,3,4,5].map(i=><text key={i} x={split+i*dx} y="286" textAnchor="middle" fill="currentColor" fontSize="11">+{i}</text>)}
  <text x="14" y="286" fill="currentColor" fontSize="12">Closed M15 candles</text>
 </svg>;
}
export default function DecisionCenter({onNavigate}){
 const {snapshot:s,clock:now,refresh}=useSnapshot(),[cohort,setCohort]=useState('CORE');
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
 const originalContext=context(bars,'M15',now),k=last?.kalman;
 const originalCandidate=originalContext.ready&&currentMarket&&Number.isFinite(k?.filtered_price)&&k.filtered_price>0?Array.from({length:5},(_,i)=>k.filtered_price*(1+(i+1)*k.slope_bps_per_bar/10000)):[];
 const original=originalCandidate.length===5&&originalCandidate.every(p=>Number.isFinite(p)&&p>0)?originalCandidate:[];
 const shadow=data('ridge'),ridgeRows=shadow?.latest??[],created=Date.parse(shadow?.model?.created_at);
 const ridgeReady=currentMarket&&!s.ridge?.error&&shadow?.timeframe==='M15'&&Number.isFinite(created)&&ridgeRows.length===5&&ridgeRows.every((r,i)=>r.horizon===i+1&&matches(r,origin,ref,i+1,now)&&Date.parse(r.model_created_at)===created&&Date.parse(r.issued_at)>=created&&Number.isFinite(r.predicted)&&r.predicted>0);
 const ridge=ridgeReady?ridgeRows.map(r=>r.predicted):[];
 const overlays=[{key:'original',label:'Original Kalman · calculated',color:'#e5b844',prices:original},{key:'ridge',label:'Ridge · recorded shadow',color:'#20c997',prices:ridge}].filter(v=>visibility[v.key]&&v.prices.length===5);
 const originalStatus=original.length?'Current calculated forecast':s.M15?.error?'Market API unavailable':!currentMarket?'No current verified close':'Waiting for 20 verified candles and valid Kalman estimate';
 const ridgeStatus=ridgeReady?'Current recorded shadow forecast':s.ridge?.error?'Ridge API unavailable':!shadow?'Loading Ridge':!shadow.model?'No saved Ridge model':!currentMarket?'No current verified close':'No matching current recorded Ridge forecast';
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
  <section className="panel"><div className="heading"><div><h2>XAUUSD · V13 Decision Center</h2><p>Unified forward research · read only · no automatic execution</p></div><button onClick={refresh}>Refresh</button></div>
   <div className="dc-controls"><label>Expert cohort <select value={cohort} onChange={e=>setCohort(e.target.value)}><option value="CORE">Core</option><option value="RIDGE_MATCHED">Matched Ridge</option></select></label><button onClick={()=>onNavigate('Kalman Filter')}>Detailed model research</button></div>
   <div className="dc-hero"><div><small>Current paper classification</small><h2 className={accepted?(plan.action===1?'green':'red'):''}>{classification}</h2><p>{reasons.join(' · ')}</p></div><div><small>Verified reference close</small><h2>{currentMarket?fmt(ref):'—'}</h2><small>{currentMarket?stamp(new Date(origin).toISOString()):'No current verified close'}</small></div></div>
   <div className="dc-grid">{[['Regime',d?words(d.regime):'—'],['BUY / SELL vote',d?pct(d.buy_score)+' / '+pct(d.sell_score):'—'],['Expected +75m close',fmt(d?.v9_price)],['Horizon alignment',d?d.alignment+'/5':'—'],['Entry zone',accepted?fmt(plan.entry_low)+' – '+fmt(plan.entry_high):'—'],['Stop loss',accepted?fmt(plan.stop):'—'],['Take profit',accepted?fmt(plan.target):'—'],['Worst net reward/risk',accepted?fmt(plan.net_rr_worst)+':1':'—'],['Expert dispersion (bps)',fmt(d?.spread_bps)],['Setup expiry',accepted?stamp(latest.entry_at):'—']].map(([label,value])=><Metric key={label} label={label} value={value}/>)}</div>
   <small>Vote scores are not calibrated probabilities. Paper classifications remain experimental regardless of readiness; no broker quote or execution is implied.</small>
  </section>
  <section className="panel"><h2>Price outlook · M15</h2>
   <div className="dc-controls">{[['original','Original Kalman','#e5b844'],['ridge','Ridge','#20c997'],['v9','V9 / V11','#38bdf8']].map(([key,label,color])=><label key={key} style={{color}}><input type="checkbox" checked={visibility[key]} onChange={e=>toggle(key,e.target.checked)}/> {label}</label>)}</div>
   <div className="dc-grid"><Metric label="Original Kalman" value={originalStatus} detail="Independent calculated estimate"/><Metric label="Ridge" value={ridgeStatus} detail="Independent recorded shadow forecast"/><Metric label="V9 / V11" value={currentFive?'Current matched forecast':'Awaiting matched forecast'} detail="Forward learning pipeline"/></div>
   <Outlook bars={bars} rows={currentFive&&visibility.v9?five:[]} setup={accepted?plan:null} overlays={overlays} missing={Object.values(visibility).some(Boolean)?'Waiting for selected models':'All models hidden'}/>
   <small>Amber = calculated Kalman · green dashed = recorded Ridge · cyan = V9. Projected candle bodies use predicted closes, not predicted highs/lows. Independent overlays do not bypass the V11/V12 decision gates. Stop and target lines are hypothetical.</small>
   <div className="dc-table"><table><thead><tr>{['Horizon','Original Kalman','Recorded Ridge','V9 close','V10 direction','V11 classification','Alignment','Reason'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{[1,2,3,4,5].map((h,i)=>{const v=currentFive?five[i].decision:null;return <tr key={h}><td>+{h*15}m</td><td>{fmt(original[i])}</td><td>{fmt(ridge[i])}</td><td>{fmt(v?.v9_price)}</td><td>{action(v?.v10_direction)}</td><td>{action(v?.action)}</td><td>{v?v.alignment+'/5':'—'}</td><td>{v?.reasons?.map(words).join(' · ')??'Awaiting matched forecast'}</td></tr>})}</tbody></table></div>
  </section>
  <section className="panel"><h2>Market context · multiple timeframes</h2><div className="dc-grid">{Object.keys(frames).map(tf=>{const v=context(data(tf)?.bars??[],tf,now);return <Metric key={tf} label={tf} value={v.trend} detail={v.ready?'Slope '+fmt(v.slope)+' bps/bar':'Missing, stale or insufficient verified data'}/>})}</div><small>Context only; the M15 V11/V12 policy is not overridden by higher timeframes.</small></section>
  <section className="panel"><h2>Worker health and learning readiness</h2><div className="dc-grid">{[['source','Frozen RL source'],['v9','V9 · Price learning'],['v10','V10 · Direction learning'],['v11','V11 · Combined'],['v12','V12 · Paper setups']].map(([k,label])=><Metric key={k} label={label} value={health(s[k],now)} detail={'Heartbeat: '+stamp(data(k)?.monitor?.checked_at)}/>)}</div>
   <p>Source history: {source?.monitor?.available??'—'} / {source?.monitor?.required??40} consecutive candles · recorded origins {source?.recorded_origins??0}</p>
   <div className="dc-table"><table><thead><tr><th>Horizon</th><th>V9 completed / 30</th><th>V10 completed / 30</th><th>V11 recorded outcomes</th></tr></thead><tbody>{[1,2,3,4,5].map((h,i)=><tr key={h}><td>+{h*15}m</td><td>{n9[i]?.learned_n??'—'} / 30</td><td>{n10[i]?.learned_n??'—'} / 30</td><td>{v11?.horizons?.[i]?.completed??'—'}</td></tr>)}</tbody></table></div>
   <small>Worker heartbeat is not evidence of successful inference or learning. Matched artifact: {artifact?.slice(0,12)??'None'}.</small>
  </section>
  <section className="panel"><h2>Forward evidence · post-warmup +75m</h2><div className="dc-table"><table><thead><tr><th>Price model</th><th>Completed</th><th>MAE bps</th><th>Direction accuracy</th></tr></thead><tbody>{Object.entries(n9[4]?.post_warmup_metrics??{}).map(([k,m])=><tr key={k}><td>{k}</td><td>{m.n}</td><td>{fmt(m.mae_bps)}</td><td>{pct(m.direction_accuracy)}</td></tr>)}</tbody></table></div>
   <div className="dc-table"><table><thead><tr><th>Decision policy</th><th>Nonoverlap signals</th><th>Accuracy</th><th>Net bps/origin</th></tr></thead><tbody>{Object.entries(v11?.horizons?.[4]?.post_warmup_metrics??{}).map(([k,m])=><tr key={k}><td>{k}</td><td>{m.nonoverlap.signals}</td><td>{pct(m.nonoverlap.directional_accuracy)}</td><td>{fmt(m.nonoverlap.mean_net_bps_per_origin)}</td></tr>)}</tbody></table></div>
   <div className="dc-grid">{[['Paper setups',v12?.setups??0],['Nonoverlap fills',summary?.filled??0],['Pending/unresolved',summary?.unresolved??0],['Positive fill rate',pct(summary?.positive_rate)],['Net bps/fill',fmt(summary?.mean_net_bps_per_fill)]].map(([label,value])=><Metric key={label} label={label} value={value}/>)}</div><small>No independent performance evidence until completed observations accumulate. Historical backtests remain on the detailed Kalman page; forward comparisons are not merged with retrospective results.</small>
  </section>
  <section className="panel"><h2>Paper setup history</h2><div className="dc-table"><table><thead><tr>{['Origin','Action','Entry zone','Stop','Target','Outcome','Net bps'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{(v12?.recent??[]).map(v=><tr key={v.origin}><td>{stamp(v.origin)}</td><td>{action(v.setup.action)}</td><td>{fmt(v.setup.entry_low)} – {fmt(v.setup.entry_high)}</td><td>{fmt(v.setup.stop)}</td><td>{fmt(v.setup.target)}</td><td>{words(v.outcome?.status??'PENDING')}</td><td>{fmt(v.outcome?.net_bps)}</td></tr>)}</tbody></table></div>{!v12?.recent?.length&&<p>No recorded setups yet.</p>}<small>{data('v12')?.note}</small></section>
 </div>;
}
