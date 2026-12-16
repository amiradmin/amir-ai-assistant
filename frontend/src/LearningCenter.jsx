import React,{useEffect,useState} from 'react';
const sources={source:'kalman-rl-forward',v9:'kalman-online/v9',v10:'kalman-online/v10',v11:'kalman-online/v11',v12:'kalman-online/v12',ridge:'kalman-shadow',forward:'strategy-forward',adaptive:'strategy-adaptive',training:'retraining',comparison:'model-comparison',drift:'market-drift',rolling5:'rolling-forecast',rolling15:'rolling-forecast'};
const fmt=(v,d=2)=>Number.isFinite(v)?v.toFixed(d):'—';
const pct=v=>Number.isFinite(v)?fmt(v*100,1)+'%':'—';
const words=v=>String(v??'Unavailable').replaceAll('_',' ');
const stamp=v=>Number.isFinite(Date.parse(v))?new Date(v).toLocaleString():'—';
const short=v=>typeof v==='string'?v.slice(0,12):'—';
function Metric({label,value,detail}){return <div className="metric"><small>{label}</small><strong>{value??'—'}</strong>{detail&&<small>{detail}</small>}</div>}
function Progress({label,n,total}){return <div className="lc-progress"><div className="heading"><span>{label}</span><b>{n??'—'} / {total??'—'}</b></div>{Number.isFinite(n)&&Number.isFinite(total)&&total>0?<progress max={total} value={Math.max(0,Math.min(n,total))}/>:<small>Evidence unavailable</small>}</div>}
function Table({headers,rows}){return <div className="dc-table"><table><thead><tr>{headers.map((v,i)=><th key={i}>{v}</th>)}</tr></thead><tbody>{rows.map((r,i)=><tr key={i}>{r.map((v,j)=><td key={j}>{v??'—'}</td>)}</tr>)}</tbody></table>{!rows.length&&<p>No recorded evidence yet.</p>}</div>}
function useLearning(){
 const [items,setItems]=useState({}),[refresh,setRefresh]=useState(0),[now,setNow]=useState(Date.now());
 useEffect(()=>{
  let active=true,busy=false;const controller=new AbortController();
  async function poll(){
   if(busy)return;busy=true;
   // Limit concurrent requests to avoid starving the market API.
   try{const entries=Object.entries(sources);for(let i=0;i<entries.length&&active;i+=2){
    const results=await Promise.all(entries.slice(i,i+2).map(async([key,path])=>{
     try{const r=await fetch('/api/'+path+'?timeframe='+(key==='rolling5'?'M5':'M15'),{cache:'no-store',signal:AbortSignal.any([controller.signal,AbortSignal.timeout(12000)])});
      if(!r.ok)throw Error('HTTP '+r.status);return [key,{data:await r.json(),received:Date.now()}];
     }catch(e){return [key,{error:e.message,received:Date.now()}]}
    }));if(active)setItems(p=>({...p,...Object.fromEntries(results)}));
   }}finally{busy=false}
  }
  poll();const timer=setInterval(poll,60000),clock=setInterval(()=>setNow(Date.now()),1000);
  return()=>{active=false;controller.abort();clearInterval(timer);clearInterval(clock)}
 },[refresh]);
 return {items,now,refresh:()=>setRefresh(v=>v+1)};
}
function health(item,now,interval=60,monitor=null){
 if(!item)return 'Loading';
 if(item.error)return 'API unavailable';
 if(now-item.received>180000)return 'API sample overdue';
 const m=monitor??item.data?.monitor??item.data?.learning_monitor;
 if(!m)return 'Awaiting heartbeat';
 const age=(now-Date.parse(m.checked_at))/1000;
 if(!Number.isFinite(age)||age< -5||age>interval)return 'Heartbeat overdue';
 return words(m.status);
}
const rollingNames={ROLLING_KALMAN:'Rolling Kalman',ROLLING_ADAPTIVE:'Adaptive Kalman',ROLLING_LEARNED:'Learned ensemble',ROLLING_RIDGE:'Rolling Ridge',LAST_PRICE:'Last price baseline'};
function RollingLearning({items,now}){
 const [tf,setTf]=useState('M5'),[h,setH]=useState(1),[phase,setPhase]=useState('all'),[cohort,setCohort]=useState('ridge_matched'),[model,setModel]=useState('ROLLING_RIDGE');
 const item=items[tf==='M5'?'rolling5':'rolling15'],d=item?.data,m=d?.monitor,rr=d?.ridge,step=tf==='M5'?5:15;
 const horizon=d?.stats?.find(v=>v.horizon===h),scope=phase==='all'?horizon:horizon?.phases?.find(v=>v.minute_phase===Number(phase));
 const metrics=scope?.[cohort],latest=d?.latest?.find(v=>v.horizon===h),learning=latest?.learning,diag=rr?.diagnostics?.[tf+'/'+h];
 const recent=(d?.review?.[String(h)]??[]).filter(v=>Number.isFinite(v.actual)&&Number.isFinite(v.predictions?.[model])&&(phase==='all'||Math.floor(Date.parse(v.origin)/60000)%step===Number(phase)));
 const prices=recent.flatMap(v=>[v.actual,v.predictions[model]]),lo=Math.min(...prices),hi=Math.max(...prices),pad=Math.max(.05,(hi-lo)*.1),y=p=>20+(hi+pad-p)/(hi-lo+2*pad)*140,x=i=>45+i*850/Math.max(1,recent.length-1);
 const current=Number.isFinite(m?.origin)&&Math.floor(now/60000)*60===m.origin&&health(item,now,20)==='RECORDED';
 const trainerHealth=rr?health(item,now,720,rr):'Waiting for trainer';
 return <section className="panel"><div className="heading"><div><h2>V26 · Rolling learning laboratory</h2><p>Minute-origin research · M5 and M15 · independent of standard V9/V10 learning</p></div><div className="dc-controls">{['M5','M15'].map(v=><button key={v} className={tf===v?'active':''} aria-pressed={tf===v} onClick={()=>{setTf(v);setPhase('all')}}>{v}</button>)}</div></div>
 <div className="dc-grid">{['M5','M15'].map(v=>{const it=items[v==='M5'?'rolling5':'rolling15'];return <Metric key={v} label={v+' rolling origins (latest window)'} value={it?.data?.recorded_origins} detail={health(it,now,20)}/>})}<Metric label="Forecast origin" value={Number.isFinite(m?.origin)?new Date(m.origin*1000).toLocaleString():'—'} detail={current?'Current minute at last fetch':'Not verified current · minute snapshots may lag'}/><Metric label="Pending outcomes (latest window)" value={d?.pending}/><Metric label="Ridge training" value={trainerHealth}/><Metric label="Ridge artifact" value={short(rr?.artifact_id)} detail={stamp(rr?.created_at)}/></div>
 <Progress label="Verified M1 candles at worker check" n={m?.available} total={m?.required??60}/>
 <div className="dc-controls"><label>Aligned horizon <select value={h} onChange={e=>setH(+e.target.value)}>{[1,2,3,4,5].map(v=><option key={v} value={v}>+{v}</option>)}</select></label><label>Minute phase <select value={phase} onChange={e=>setPhase(e.target.value)}><option value="all">All phases</option>{Array.from({length:step},(_,i)=><option key={i} value={i}>{i} · {step*h-i}m to target</option>)}</select></label><label>Evidence cohort <select value={cohort} onChange={e=>setCohort(e.target.value)}><option value="ridge_matched">Ridge matched</option><option value="learned_matched">Ensemble matched</option><option value="models">All available (unmatched)</option></select></label></div>
 <h3>Forward accuracy · {tf} · horizon +{h}</h3>
 <Table headers={['Model','Completed','MAE bps','MAE USD/oz','Direction accuracy']} rows={Object.entries(metrics??{}).map(([k,v])=>[rollingNames[k]??words(k),v.n,fmt(v.mae_bps),fmt(v.mae),pct(v.direction_accuracy)])}/>
 <small>{cohort==='models'?'Unmatched counts can differ across models; do not rank these as a fair comparison.':'Matched against the same outcomes when the selected cohort model was recorded. Other optional models may have fewer observations.'} Results pooled across Ridge artifacts; overlapping forecasts are descriptive, not independent trades.</small>
 <h3>V26.2 · Ensemble learning at last issuance</h3>
 <Progress label={'Evidence for latest issued phase '+(learning?.phase??'—')+' · horizon +'+h} n={learning?.n} total={d?.learning_minimum??30}/>
 <div className="dc-grid"><Metric label="Weight state" value={learning?(learning.n>=(d.learning_minimum??30)?'Adaptive':'Equal-weight warmup'):'—'}/><Metric label="Recorded ensemble close" value={fmt(latest?.predictions?.ROLLING_LEARNED)}/><Metric label="Issued at" value={stamp(latest?.issued_at)}/></div>
 <Table headers={['Expert','Recorded weight']} rows={Object.entries(learning?.weights??{}).map(([k,v])=>[rollingNames[k]??words(k),pct(v)])}/>
 <small>Weights refer to the latest issued forecast, not the selected historical phase. Ridge is evaluated independently and is not an ensemble expert yet.</small>
 <h3>V26.3 · Ridge training diagnostics</h3>
 <div className="dc-grid"><Metric label="Training samples" value={diag?.train_n}/><Metric label="Holdout samples" value={diag?.test_n}/><Metric label="Holdout MAE bps" value={fmt(diag?.mae_bps)}/><Metric label="Baseline MAE bps" value={fmt(diag?.baseline_mae_bps)}/><Metric label="Holdout direction" value={pct(diag?.direction_accuracy)}/><Metric label="Issued Ridge artifact" value={short(learning?.ridge_artifact)}/></div>
 {rr?.detail&&<p>{rr.detail}</p>}<small>Chronological purged holdout before final refit, not live performance. Trainer checks every five minutes; retraining requires six hours and additional data span.</small>
 <details open><summary>V26.1 · Prediction versus actual</summary><div className="dc-controls"><label>Review model <select value={model} onChange={e=>setModel(e.target.value)}>{Object.entries(rollingNames).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label><small>Matched recorded targets: {recent.length}</small></div>
 {recent.length? <><svg viewBox="0 0 1000 200" width="100%" role="img" aria-label="Rolling recorded predictions versus actual closing prices">
 {[0,1,2,3,4].map(i=>{const p=hi+pad-i*(hi-lo+2*pad)/4;return <g key={i}><line x1="30" x2="910" y1={y(p)} y2={y(p)} stroke="currentColor" opacity=".15"/><text x="920" y={y(p)+4} fontSize="12" fill="currentColor">{fmt(p)}</text></g>})}
 {[false,true].map(actual=><polyline key={String(actual)} points={recent.map((r,i)=>x(i)+','+y(actual?r.actual:r.predictions[model])).join(' ')} stroke={actual?'#e2e8f0':'#38bdf8'} fill="none" strokeWidth="2"/>)}
 {recent.map((r,i)=><g key={r.target}><circle cx={x(i)} cy={y(r.actual)} r="3" fill="#e2e8f0"/><circle cx={x(i)} cy={y(r.predictions[model])} r="3" fill="#38bdf8"/><title>{stamp(r.target)} · issued {stamp(r.issued_at)} · predicted {fmt(r.predictions[model])} · actual {fmt(r.actual)}</title>{(i===0||i===recent.length-1||i%5===0)&&<text x={x(i)} y="185" textAnchor="middle" fill="currentColor" fontSize="11">{new Date(r.target).toLocaleTimeString(undefined,{hour:'2-digit',minute:'2-digit'})}</text>}</g>)}
 </svg><div className="dc-controls"><small style={{color:'#38bdf8'}}>● Recorded prediction</small><small style={{color:'#e2e8f0'}}>● Actual close</small><small>Review MAE: {fmt(recent.reduce((a,r)=>a+Math.abs(r.actual-r.predictions[model]),0)/recent.length)} USD/oz</small></div></>:<p>No completed targets for this model in the review window.</p>}
 <small>Latest 20 distinct targets per horizon before filtering by phase and model; some phases may have no review points. Hover for issuance and target timestamps.</small></details>
 </section>;
}
export default function LearningCenter({onNavigate}){
 const {items,now,refresh}=useLearning(),[h,setH]=useState(5),[cohort,setCohort]=useState('CORE');
 const d=k=>items[k]?.data,group=k=>d(k)?.cohorts?.[cohort],at=k=>group(k)?.horizons?.find(v=>v.horizon===h);
 const source=d('source'),ridge=d('ridge'),training=d('training'),tm=training?.monitor,comparison=d('comparison'),drift=d('drift'),dm=drift?.monitor;
 const v9=at('v9'),v10=at('v10'),v11=at('v11'),v12=group('v12'),adaptive=d('adaptive'),forward=d('forward');
 const ridgeStats=ridge?.current_version_stats?.find(v=>v.horizon===h),frozenStats=source?.stats?.find(v=>v.horizon===h)?.models;
 const compare=comparison?.horizons?.find(v=>v.horizon===h),active=source?.artifact_id;
 const same=k=>!!active&&d(k)?.artifact_id===active;
 const cohortReady=k=>same(k)&&!items[k]?.error;
 const evidenceRows=Object.entries(frozenStats??{}).map(([k,v])=>[words(k),v.n,fmt(v.mae_bps),pct(v.direction_accuracy),pct(v.coverage)]);
 const v9metrics=cohortReady('v9')?v9?.post_warmup_metrics:null;
 const v10metric=cohortReady('v10')?v10?.post_warmup_metrics?.V10_DIRECTIONAL?.nonoverlap:null;
 const v11metric=cohortReady('v11')?v11?.post_warmup_metrics?.V11_COMBINED?.nonoverlap:null;
 const intervals={training:3720,ridge:720,drift:180,rolling5:20,rolling15:20};
 const names={source:'Frozen RL source',v9:'V9 price weights',v10:'V10 direction weights',v11:'V11 combined decisions',v12:'V12 paper setups',ridge:'Ridge retraining',forward:'V15.2 forward strategies',adaptive:'V16 strategy selection',training:'V18 candidate training',comparison:'V19 model comparison',drift:'V20 drift monitoring',rolling5:'V26 rolling M5',rolling15:'V26 rolling M15'};
 return <div className="decision-center learning-center">
 <section className="panel"><div className="heading"><div><h2>Learning Center · V26.3</h2><p>XAUUSD_l · M5 / M15 rolling and standard M15 learning · read-only diagnostics</p></div><div className="dc-controls"><button onClick={refresh}>Refresh</button><button onClick={()=>onNavigate('Decision Center')}>Decision Center</button></div></div>
 <div className="dc-grid"><Metric label="Active recorded artifact" value={short(active)}/><Metric label="Ridge model version" value={ridge?.model?.version}/><Metric label="V18 training" value={health(items.training,now,3720)}/><Metric label="V19 evaluation" value={health(items.comparison,now)}/><Metric label="Automatic promotion" value="Disabled"/></div>
 <small>Heartbeat is not evidence of successful learning. Counts are separate by model, artifact, cohort and forecast horizon; never add them as unique training samples. API snapshots refresh every minute in small batches.</small></section>
 <RollingLearning items={items} now={now}/>
 <section className="panel"><div className="heading"><h2>Learning readiness</h2><div className="dc-controls"><label>Horizon <select value={h} onChange={e=>setH(+e.target.value)}>{[1,2,3,4,5].map(v=><option key={v} value={v}>+{v*15}m</option>)}</select></label><label>Online cohort <select value={cohort} onChange={e=>setCohort(e.target.value)}><option>CORE</option><option>RIDGE_MATCHED</option></select></label></div></div>
 <Progress label="Verified contiguous source candles" n={source?.monitor?.available} total={source?.monitor?.required??40}/>
 <Progress label="V9 completed learning outcomes" n={cohortReady('v9')?v9?.learned_n:null} total={d('v9')?.minimum_completed??30}/>
 <Progress label="V10 completed learning outcomes" n={cohortReady('v10')?v10?.learned_n:null} total={d('v10')?.minimum_completed??30}/>
 <Progress label="V18 new verified M15 candles (last check)" n={tm?.new_verified_candles} total={tm?.minimum_new??100}/>
 <Progress label="V18 elapsed hours (last check)" n={Number.isFinite(tm?.previous_age_seconds)?Number((tm.previous_age_seconds/3600).toFixed(2)):null} total={(tm?.minimum_age_seconds??86400)/3600}/>
 <small>Scheduled V18 requires both gates above. V22 can accelerate eligible persistent DQN drift to 60 new verified candles and 12 hours. Values do not advance locally between scheduler checks. V9/V10 counts indicate consumed outcomes, not improved performance.</small></section>
 <section className="panel"><h2>Frozen RL · matched forward evidence +{h*15}m</h2><Table headers={['Model','Completed','MAE bps','Direction accuracy','Coverage']} rows={evidenceRows}/><small>Latest recorded artifact only. Overlapping forecast horizons are not independent trading results.</small></section>
 <section className="panel"><h2>Ridge · automatic retraining</h2><div className="dc-grid"><Metric label="Training samples" value={ridge?.model?.samples}/><Metric label="Last trained" value={stamp(ridge?.model?.created_at)}/><Metric label="Eligible new samples" value={ridge?.learning_monitor?.new_eligible}/><Metric label="Inference readiness" value={words(ridge?.readiness?.status)}/></div>
 <Table headers={['Current version +'+h*15+'m','Completed','MAE USD/oz','Direction accuracy']} rows={ridgeStats?[['Ridge',ridgeStats.n,fmt(ridgeStats.ridge_mae),Number.isFinite(ridgeStats.ridge_accuracy)?fmt(ridgeStats.ridge_accuracy,1)+'%':'—'],['Original matched',ridgeStats.n,fmt(ridgeStats.original_mae),'—'],['Last price matched',ridgeStats.n,fmt(ridgeStats.baseline_mae),'—']]:[]}/>
 <small>Current-version live results only, distinct from retrospective holdout and other Ridge versions.</small></section>
 <section className="panel"><h2>Online learning · {cohort} · +{h*15}m</h2>
 <div className="dc-grid"><Metric label="V9 learned outcomes" value={cohortReady('v9')?v9?.learned_n:null}/><Metric label="V10 learned outcomes" value={cohortReady('v10')?v10?.learned_n:null}/><Metric label="V11 completed decisions" value={cohortReady('v11')?v11?.completed:null}/><Metric label="V12 completed paper fills (+75m)" value={cohortReady('v12')?v12?.nonoverlap?.filled:null}/></div>
 <h3>V9 post-warmup matched accuracy</h3><Table headers={['Model','Completed','MAE bps','Direction accuracy']} rows={Object.entries(v9metrics??{}).map(([k,v])=>[words(k),v.n,fmt(v.mae_bps),pct(v.direction_accuracy)])}/>
 <h3>V9 next expert weights</h3><Table headers={['Expert','Weight','Discounted MAE bps','Lifetime MAE bps']} rows={cohortReady('v9')?Object.entries(v9?.next_weights??{}).map(([k,v])=>[words(k),pct(v),fmt(v9.diagnostics?.[k]?.recent_mae_bps),fmt(v9.diagnostics?.[k]?.long_term_mae_bps)]):[]}/>
 <h3>V10 / V11 post-warmup non-overlap policy</h3><Table headers={['Policy','Signals','Direction accuracy','Net proxy bps/origin']} rows={[[ 'V10',v10metric],['V11',v11metric]].map(([k,v])=>[k,v?.signals,pct(v?.directional_accuracy),fmt(v?.mean_net_bps_per_origin)])}/>
 <small>V9 weights are not confidence probabilities. V10/V11 metrics are hypothetical close-to-close proxies. Unmatched artifact results are withheld.</small></section>
 <section className="panel"><h2>Strategy learning · V15.2 / V16</h2><div className="dc-grid"><Metric label="V16 recorded origins" value={adaptive?.metrics?.origins}/><Metric label="Selected" value={adaptive?.metrics?.selected}/><Metric label="Completed" value={adaptive?.metrics?.completed}/><Metric label="Net expectancy bps" value={fmt(adaptive?.metrics?.expectancy_bps)}/></div>
 <Table headers={['Strategy','Scanned','Selected','Completed','Win rate','Net bps/fill (2 bps cost)']} rows={Object.entries(forward?.strategies??{}).map(([k,v])=>[words(k),v.scans,v.selected,v.costs?.['2']?.n,pct(v.costs?.['2']?.win_rate),fmt(v.costs?.['2']?.expectancy_bps)])}/>
 <small>Strategy results are independent paper research, not actual account P&L.</small></section>
 <section className="panel"><h2>V18 / V22 · Candidate training history</h2><p>Drift request: {words(tm?.drift?.status)} · Training reason: {words(tm?.training_reason)} · Eligible event IDs: {(tm?.drift?.event_ids??[]).join(", ")||"None"}</p><div className="dc-grid"><Metric label="Scheduler status" value={health(items.training,now,3720)}/><Metric label="Last check" value={stamp(tm?.checked_at)}/><Metric label="Candidates (latest 20)" value={training?.candidates?.length}/><Metric label="Attempts (latest 20)" value={training?.attempts?.length}/></div>
 <Table headers={['Candidate','Created','Samples','Diagnostic n','V4 MAE bps','V5 MAE bps']} rows={(training?.candidates??[]).map(v=>[short(v.candidate_id),stamp(v.created_at),v.summary?.samples,v.summary?.diagnostic_n,fmt(v.summary?.diagnostic_mae_bps?.['kalman-dqn-v4']),fmt(v.summary?.diagnostic_mae_bps?.['kalman-dqn-v5'])])}/>
 <Table headers={['Started','Finished','Status','Details']} rows={(training?.attempts??[]).map(v=>[stamp(v.started_at),stamp(v.finished_at),words(v.status),v.details?.error??short(v.details?.candidate_id)])}/>
 <small>Candidate diagnostic errors are retrospective, not live evidence. Training never overwrites active RL artifacts.</small></section>
 <section className="panel"><h2>V19 · Champion vs. challenger +{h*15}m</h2><div className="dc-grid"><Metric label="Champion" value={short(comparison?.pair?.champion)}/><Metric label="Challenger" value={short(comparison?.pair?.challenger)}/><Metric label="Recorded origins" value={comparison?.recorded_origins}/></div>
 {Object.entries(compare?.reviews??{}).map(([k,v])=><div key={k}><Progress label={words(k)+' non-overlap observations'} n={v.n} total={comparison?.gates?.min_nonoverlap}/><Progress label={words(k)+' distinct UTC dates'} n={v.days} total={comparison?.gates?.min_dates}/><p>{words(v.status)} · {(v.reasons??[]).map(words).join(' · ')}</p></div>)}
 <Table headers={['Model','Completed','MAE bps','Direction accuracy','Net proxy bps/origin']} rows={Object.entries(compare?.matched??{}).map(([k,v])=>[words(k),v.n,fmt(v.mae_bps),pct(v.direction_accuracy),fmt(v.net_bps_per_origin)])}/></section>
 <section className="panel"><h2>V20 · Drift monitoring</h2><div className="dc-grid"><Metric label="Reported drift flags" value={dm?.drift_count}/><Metric label="Insufficient evidence" value={dm?.checks?.filter(v=>v.status==='INSUFFICIENT_EVIDENCE').length}/><Metric label="Last check" value={stamp(dm?.checked_at)}/></div>
 <Table headers={['Monitor','Status','Observations','Required']} rows={(dm?.checks??[]).map(v=>[words(v.name),words(v.status),v.n??v.available,v.required])}/>
 <small>Zero alerts does not imply stability when evidence is missing. V22 evaluates persistent DQN error drift in the retraining scheduler; no automatic promotion.</small></section>
 <section className="panel"><h2>Worker and API health</h2><Table headers={['Subsystem','Reported health','Worker checked at','API fetched at']} rows={Object.keys(sources).map(k=>[names[k],health(items[k],now,intervals[k]??60),stamp(d(k)?.monitor?.checked_at??d(k)?.learning_monitor?.checked_at),items[k]?.received?new Date(items[k].received).toLocaleString():'—'])}/>
 <small>Heartbeat thresholds: 20 seconds for rolling workers (at last API fetch; minute polling can show overdue between fetches), 60 seconds for other forward workers, 3 minutes for drift, 12 minutes for Ridge, 62 minutes for V18. A long training task can exceed these thresholds without proving failure. No training, order execution or promotion controls are exposed here.</small></section>
 </div>;
}
