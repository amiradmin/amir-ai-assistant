import { LABELS, PROVIDERS } from './consensus.js';
import React,{useEffect,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {Activity,LayoutDashboard,ChartCandlestick,BrainCircuit,Globe,RefreshCw,ShieldCheck,Database} from 'lucide-react';
import './style.css';
import Sentiment from './Sentiment';
import SignalDisclosure from './SignalDisclosure.jsx';
import { EntryChecklist } from './EntryChecklist';
import Intelligence from './Intelligence';
import Decision from './Decision';
import DecisionCenter from './DecisionCenter.jsx';
import LearningCenter from './LearningCenter.jsx';
import DataHealth from './DataHealth';
import ForexPredictor from './ForexPredictor';
import { SetupHistory, useManualSetup } from './ManualSetup';
import { FedRelease, useFedAlert, useMarketCalendar } from './FedRelease';
import { chartLevels, EVENT_LABEL, positionSize } from './manualSetup.js';
const fmt=n=>Number.isFinite(n)?n.toFixed(2):'—';
function Chart({bars, setupData, timeframe}) {
 const [showKalman,setShowKalman]=useState(()=>{try{return localStorage.getItem('amir-kalman-overlay')!=='0'}catch{return true}});
 const toggleKalman=()=>{setShowKalman(v=>{try{localStorage.setItem('amir-kalman-overlay',v?'0':'1')}catch{}return !v})};
 if (!bars.length) return <div className="empty">Waiting for MT5 closed candles</div>;
 const levels = chartLevels(setupData);
 const range = levels.map(([, price]) => price);
 if(showKalman) range.push(...bars.filter(b=>b.kalman?.ready && Number.isFinite(b.kalman.filtered_price)).map(b=>b.kalman.filtered_price));
 const lo = Math.min(...bars.map(bar => bar.low), ...range);
 const hi = Math.max(...bars.map(bar => bar.high), ...range);
 const y = value => 18 + (hi - value) / (hi - lo || 1) * 274;
 const dx = 820 / bars.length;
 const segments = [];
 if(showKalman) bars.forEach((bar,i)=>{
  const k=bar.kalman;
  if(!k?.ready || !Number.isFinite(k.filtered_price)) return;
  const point=[(i+.5)*dx,y(k.filtered_price)];
  if(i===0 || !bars[i-1].kalman?.ready || k.bars_since_reset!==bars[i-1].kalman.bars_since_reset+1) segments.push([point]);
  else if(segments.length) segments.at(-1).push(point);
 });
 const latest=bars.at(-1), k=latest.kalman;
 const interval={M1:60,M5:300,M15:900,H1:3600,H4:14400}[timeframe];
 const stale=Date.now()/1000 > latest.time+3*interval;
 const research=latest.source!=='ea_utc';
 const markers = new Map(timeframe === 'M15' ? (setupData?.setup?.events ?? [])
  .filter(event => event.candle && ['WAIT_FOR_RETEST', 'WAIT_FOR_CONFIRMATION', 'ENTRY_CONFIRMED'].includes(event.status))
  .map(event => [event.candle, EVENT_LABEL[event.status]]) : []);
 return <>
  <details open={showKalman} onToggle={e=>{if(e.currentTarget.open!==showKalman)toggleKalman()}}>
   <summary>Kalman Filter · trend intelligence</summary>
   <p>{!k?'Unavailable · unverified or unclosed data':!k.ready?'Warming up · '+k.bars_since_reset+'/20 candles':(research||stale?'Research only · ':'')+k.trend+' · slope '+fmt(k.slope_bps_per_bar)+' bps/bar · trend score '+fmt(k.trend_score)}</p>
   {k?.ready && <p>Filtered price {fmt(k.filtered_price)} · slope uncertainty {fmt(k.slope_std_bps)} bps/bar</p>}
   <small>{research?'Historical or unverified source. ':''}{stale?'Stored data is not recent (including market closures). ':''}Experimental estimate, not a trade signal. Cyan line = filtered price.</small>
  </details>
  <svg viewBox="0 0 900 330" width="100%" role="img" aria-label="Closed candles and manual setup levels">
   {Array.from({length:6}, (_, i) => {
    const value = lo + (hi - lo) * i / 5;
    return <g key={i}><line x1="0" x2="825" y1={y(value)} y2={y(value)} stroke="#26303e"/>
     <text x="830" y={y(value)+4} fill="#8996a9" fontSize="11">{fmt(value)}</text></g>;
   })}
   {levels.map(([label, price, color]) => <line key={label} x1="0" x2="825" y1={y(price)} y2={y(price)}
    stroke={color} strokeDasharray="5 3"><title>{label} {price}</title></line>)}
   {bars.map((bar, i) => {
    const x = (i + .5) * dx;
    const color = bar.close >= bar.open ? '#20c997' : '#f05268';
    const marker = markers.get(bar.time);
    return <g key={bar.time}><line x1={x} x2={x} y1={y(bar.high)} y2={y(bar.low)} stroke={color}/>
     <rect x={x-dx*.32} y={Math.min(y(bar.open),y(bar.close))} width={Math.max(1,dx*.64)}
      height={Math.max(1,Math.abs(y(bar.open)-y(bar.close)))} fill={color}/>
     {marker && <g><title>{marker} · {new Date(bar.time*1000).toISOString()}</title>
      <circle cx={x} cy={y(bar.high)-7} r="5" fill="#d5cdff"/>
      <text x={x} y={y(bar.high)-5} fontSize="7" textAnchor="middle" fill="#171124">{marker[0]}</text></g>}
    </g>;
   })}
   {segments.map((points,i)=> <polyline key={i} points={points.map(p=>p.join(',')).join(' ')} fill="none" stroke="#38bdf8" strokeWidth="2.4" strokeLinejoin="round"/>)}
   <text x="8" y="320" fill="#8996a9" fontSize="11">{new Date(bars[0].time*1000).toISOString().slice(0,16)} UTC</text>
  </svg>
  <div className="manual-chart-key">{levels.map(([label, price, color]) =>
   <span key={label} style={{borderColor: color}}>{label} {price.toLocaleString(undefined, {maximumFractionDigits:8})}</span>)}</div>
  {!!markers.size && <small>Chart markers · B Breakout · R Retest · E Entry confirmed</small>}
 </>;
}
const routes = Object.freeze({'Dashboard':'/dashboard','Markets':'/markets','Terminal':'/terminal','AI Signals':'/ai-signals','Kalman Filter':'/kalman-filter','AI Intelligence':'/ai-intelligence','Trade Decision':'/trade-decision','Decision Center':'/decision-center','Learning Center':'/learning-center','Data Health':'/data-health','Forex Predictor':'/forex-predictor','Trade Setup History':'/trade-setup-history'});
const pageFromPath = () => Object.keys(routes).find(name => routes[name] === window.location.pathname.replace(/[/]+$/, '')) || 'Dashboard';
function usePageRoute() {
 const [page, updatePage] = useState(pageFromPath);
 useEffect(() => {
  const sync = () => {
   const name = pageFromPath();
   if (window.location.pathname !== routes[name]) window.history.replaceState(null, '', routes[name] + window.location.search + window.location.hash);
   updatePage(name);
  };
  sync();
  window.addEventListener('popstate', sync);
  return () => window.removeEventListener('popstate', sync);
 }, []);
 useEffect(() => { document.title = page + ' | Amir AI Assistant'; }, [page]);
 function setPage(name) {
  if (!Object.hasOwn(routes, name)) return;
  if (window.location.pathname !== routes[name]) window.history.pushState(null, '', routes[name]);
  updatePage(name);
 }
 return [page, setPage];
}


const KALMAN_FRAMES={M1:60,M5:300,M15:900,H1:3600,H4:14400};
function kalmanFrameSummary(bars,tf,now){
 const step=KALMAN_FRAMES[tf],last=bars.at(-1),k=last?.kalman;
 let status='Ready';
 if(!last||!Number.isFinite(last.time))status='Unavailable';
 else if(last.time+step>now)status='Unclosed / future';
 else if(now-last.time-step>2*step)status='Stale';
 else if(last.source!=='ea_utc')status='Research source';
 else if(!k?.ready)status='Warming up';
 else if(![k.trend_score,k.slope_bps_per_bar,k.slope_std_bps,k.filtered_price].every(Number.isFinite)||k.slope_std_bps<=0)status='Invalid estimate';
 else {
  const recent=bars.slice(-20);
  if(recent.length!==20||recent.some((b,i)=>b.source!=='ea_utc'||!Number.isFinite(b.time)||(i>0&&b.time-recent[i-1].time!==step)))status='Data gap / unverified';
 }
 const score=k?.ready?k.trend_score:null;
 const trend=status!=='Ready'?'Unavailable':score>=1?'Bullish':score<=-1?'Bearish':'Flat';
 return {tf,status,trend,score,k,last};
}
function useKalmanServerStats(tf){
 const [result,setResult]=useState(null);
 useEffect(()=>{
  let active=true,busy=false;const controller=new AbortController();
  async function poll(){
   if(busy)return;busy=true;
   try{const response=await fetch('/api/kalman-outlook?timeframe='+tf,{cache:'no-store',signal:AbortSignal.any([controller.signal,AbortSignal.timeout(10000)])});
    if(!response.ok)throw Error('API unavailable');const data=await response.json();
    if(active)setResult({tf,data});
   }catch{if(active)setResult({tf,data:null})}finally{busy=false}
  }
  poll();const timer=setInterval(poll,15000);return()=>{active=false;controller.abort();clearInterval(timer)};
 },[tf]);
 return result?.tf===tf?result.data:null;
}
function KalmanHistoricalReplay({timeframe}){
 const [result,setResult]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const pct=v=>Number.isFinite(v)?v.toFixed(1)+'%':'—';
 async function run(){
  setBusy(true);setError('');setResult(null);
  try{
   const response=await fetch('/api/kalman-backtest?timeframe='+timeframe,{cache:'no-store',signal:AbortSignal.timeout(60000)});
   if(!response.ok)throw Error('Historical replay API unavailable ('+response.status+')');
   const data=await response.json();
   if(data.timeframe!==timeframe||!Array.isArray(data.stats))throw Error('Invalid replay response');
   setResult(data);
  }catch(e){setError(e.message||'Historical replay failed')}finally{setBusy(false)}
 }
 return <details style={{marginTop:14}}><summary>Historical Kalman backtest · {timeframe}</summary>
  <div className="heading"><p>Replay up to 3,000 stored closed candles. Separate from live forecasts.</p><button type="button" disabled={busy} onClick={run}>{busy?'Running…':'Run historical backtest'}</button></div>
  {error&&<p role="alert">{error}</p>}
  {result&&<>
   <p>{result.bars} candles · {result.first??'—'} to {result.last??'—'}</p>
   <div style={{overflowX:'auto'}}><table><thead><tr>{['Horizon','Samples','Direction accuracy','Up accuracy','Down accuracy','Kalman MAE ($)','Baseline MAE ($)','Mean price error','Holdout Brier','50% Brier','Scored holdout'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{result.stats.map((v,i)=><tr key={i}><td>+{i+1}</td><td>{v.n}</td><td>{pct(v.accuracy)}</td><td>{pct(v.directions?.['1']?.accuracy)}</td><td>{pct(v.directions?.['-1']?.accuracy)}</td><td>{fmt(v.mae)}</td><td>{fmt(v.baseline_mae)}</td><td>{pct(v.mape)}</td><td>{Number.isFinite(v.calibration?.brier)?v.calibration.brier.toFixed(3):'—'}</td><td>{fmt(v.calibration?.baseline_brier)}</td><td>{v.calibration?.scored_n??0}</td></tr>)}</tbody></table></div>
   <small>Lower MAE and Brier scores are better. Price baseline is the last observed close. Probability validation uses a chronological 60/40 split, excludes unresolved training targets, and requires 30 training samples per direction. Historical replay includes historical CSV or verified UTC segments; it is not live performance or net trading profit.</small>
  </>}
 </details>;
}

function KalmanOptimizer({timeframe}){
 const [result,setResult]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 async function run(){
  setBusy(true);setError('');setResult(null);
  try{
   const response=await fetch('/api/kalman-optimizer?timeframe='+timeframe,{cache:'no-store',signal:AbortSignal.timeout(120000)});
   if(!response.ok)throw Error('Optimizer API unavailable ('+response.status+')');
   const data=await response.json();if(data.timeframe!==timeframe)throw Error('Invalid response');setResult(data);
  }catch(e){setError(e.message||'Optimization failed')}finally{setBusy(false)}
 }
 const pct=v=>Number.isFinite(v)?v.toFixed(1)+'%':'—';
 return <details style={{marginTop:14}}><summary>Kalman parameter optimizer · {timeframe}</summary>
  <div className="heading"><p>Research only · 24 candidate configurations · chronological validation · no live changes</p><button type="button" disabled={busy} onClick={run}>{busy?'Optimizing…':'Run optimizer'}</button></div>
  {error&&<p role="alert">{error}</p>}
  {result&&result.status!=='RESEARCH_ONLY'&&<p>{result.status} · {result.origins} eligible origins</p>}
  {result?.winner&&<>
   <p>{result.candidates} candidates · {result.bars} candles · final holdout starts {new Date(result.holdout_start*1000).toISOString()}</p>
   <div className="cards">{[['Optimized MAE',fmt(result.winner.holdout_mae)],['Default MAE',fmt(result.default.holdout_mae)],['Last-price baseline MAE',fmt(result.baseline_mae)]].map(([label,value])=><div key={label} className="metric"><small>{label}</small><strong>{value}</strong></div>)}</div>
   <p>{result.beats_baseline&&result.beats_default?'Candidate beat both price-error benchmarks on this holdout.':'Candidate did not beat both price-error benchmarks on this holdout.'} Live configuration unchanged.</p>
   <p>Q: {result.winner.config.q.toExponential()} · R: {result.winner.config.r.toExponential()} · Window: {result.winner.config.window} · Damping: {result.winner.config.damping}</p>
   <div style={{overflowX:'auto'}}><table><thead><tr>{['Horizon','Samples','Optimized accuracy','Default accuracy','Optimized MAE','Default MAE','Baseline MAE'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{result.winner.holdout.map((v,i)=><tr key={i}><td>+{i+1}</td><td>{v.n}</td><td>{pct(v.accuracy)}</td><td>{pct(result.default.holdout[i].accuracy)}</td><td>{fmt(v.mae)}</td><td>{fmt(result.default.holdout[i].mae)}</td><td>{fmt(v.baseline_mae)}</td></tr>)}</tbody></table></div>
   <small>Selection minimizes mean absolute price error across two chronological validation blocks. Final 20% is not used for selection. This is a retrospective research comparison, not a trading-profit test or proof of future performance.</small>
  </>}
 </details>;
}

function KalmanHistoricalLearning({timeframe}){
 const [result,setResult]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 async function run(){
  setBusy(true);setError('');setResult(null);
  try{
   const response=await fetch('/api/kalman-learning?timeframe='+timeframe,{cache:'no-store',signal:AbortSignal.timeout(120000)});
   if(!response.ok)throw Error('Historical learning API unavailable ('+response.status+')');
   const data=await response.json();if(data.timeframe!==timeframe)throw Error('Invalid response');setResult(data);
  }catch(e){setError(e.message||'Historical learning failed')}finally{setBusy(false)}
 }
 const pct=v=>Number.isFinite(v)?v.toFixed(1)+'%':'—';
 return <details style={{marginTop:14}}><summary>Historical Kalman learning · {timeframe}</summary>
  <div className="heading"><p>Train research models on up to 20,000 stored closed candles. Live model unchanged.</p><button type="button" disabled={busy} onClick={run}>{busy?'Evaluating…':'Train and evaluate'}</button></div>
  {error&&<p role="alert">{error}</p>}
  {result&&<p>{result.status} · {result.bars} candles · {result.samples} eligible origins</p>}
  {result?.stats&&<>
   <p>{result.first} to {result.last} · Train {result.train_n} / Validation {result.validation_n} / Holdout {result.test_n}</p>
   <div style={{overflowX:'auto'}}><table><thead><tr>{['Horizon','Samples','Ridge MAE','Last-price MAE','Direction accuracy','Rise classifier accuracy','Brier','Prior Brier'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{result.stats.map(v=><tr key={v.horizon}><td>+{v.horizon}</td><td>{v.n}</td><td className={v.beats_baseline?'green':''}>{fmt(v.mae)}</td><td>{fmt(v.baseline_mae)}</td><td>{pct(v.accuracy)}</td><td>{pct(v.probability?.accuracy)}</td><td>{Number.isFinite(v.probability?.brier)?v.probability.brier.toFixed(4):'—'}</td><td>{Number.isFinite(v.probability?.baseline_brier)?v.probability.baseline_brier.toFixed(4):'—'}</td></tr>)}</tbody></table></div>
   <small>Chronological 60/20/20 split with boundary purge. Ridge estimates future returns; logistic regression estimates rise versus non-rise. Lower price error and Brier score are better. Retrospective research only, no live promotion.</small>
  </>}
 </details>;
}

function useKalmanShadow(timeframe){
 const [result,setResult]=useState(null),[error,setError]=useState('');
 useEffect(()=>{
  let active=true,busy=false;const controller=new AbortController();
  async function poll(){
   if(busy)return;busy=true;
   try{const response=await fetch('/api/kalman-shadow?timeframe='+timeframe,{cache:'no-store',signal:AbortSignal.any([controller.signal,AbortSignal.timeout(10000)])});
    if(!response.ok)throw Error('Shadow API unavailable');const data=await response.json();
    if(active&&data.timeframe===timeframe){setResult(data);setError('')}
   }catch(e){if(active){setResult(null);setError(e.message)}}finally{busy=false}
  }
  poll();const timer=setInterval(poll,15000);return()=>{active=false;controller.abort();clearInterval(timer)};
 },[timeframe]);
 return {result:result?.timeframe===timeframe?result:null,error};
}
function KalmanShadowPerformance({timeframe,result,error}){
 const pct=v=>Number.isFinite(v)?v.toFixed(1)+'%':'—';
 return <details style={{marginTop:14}}><summary>Live optimized model · shadow comparison · {timeframe}</summary>
  <p>Original chart remains active. Ridge is a research challenger only; no automatic promotion. The paired Kalman comparator uses the challenger continuity policy and, for adaptive H1/H4, its shorter warmup.</p>
  {error&&<p role="alert">{error}</p>}
  {result&&!result.model&&<p>Awaiting saved model or sufficient training history.</p>}
  {result?.model&&<><p>{result.model.version} · {result.model.samples} training origins · minimum {result.model.feature_minimum??40} candles · warmup {result.model.warmup??20} · saved {result.model.created_at} · weighting {result.model.half_life_days===0?'Uniform':result.model.half_life_days?result.model.half_life_days+' day half-life':'—'}</p>
   <p>Live paired results · all model versions</p><div style={{overflowX:'auto'}}><table><thead><tr>{['Horizon','Paired samples','Ridge MAE','Kalman MAE','Baseline MAE','Ridge accuracy','Kalman accuracy'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{result.stats.map(v=><tr key={v.horizon}><td>+{v.horizon}</td><td>{v.n}</td><td>{fmt(v.ridge_mae)}</td><td>{fmt(v.original_mae)}</td><td>{fmt(v.baseline_mae)}</td><td>{pct(v.ridge_accuracy)}</td><td>{pct(v.original_accuracy)}</td></tr>)}</tbody></table></div>
   {result.current_version_stats?.length>0&&<p>Current version +5: {result.current_version_stats[4]?.n??0} evaluated · accuracy {pct(result.current_version_stats[4]?.ridge_accuracy)}</p>}
   {result.historical?.length>0&&<><h3>Historical holdout · separate from live</h3><div style={{overflowX:'auto'}}><table><thead><tr>{['Horizon','Samples','Ridge accuracy','Original accuracy','Ridge MAE','Original MAE','Baseline MAE'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{result.historical.map(v=><tr key={v.horizon}><td>+{v.horizon}</td><td>{v.n}</td><td>{pct(v.ridge_accuracy)}</td><td>{pct(v.original_accuracy)}</td><td>{fmt(v.ridge_mae)}</td><td>{fmt(v.original_mae)}</td><td>{fmt(v.baseline_mae)}</td></tr>)}</tbody></table></div><small>Retrospective holdout before full-data refit; not live accuracy.</small></>}
   {result.latest?.length>0&&<><p>Latest recorded challenger forecast · origin {result.latest[0].origin} · may be historical</p><div style={{display:'grid',gridTemplateColumns:'repeat(5,minmax(0,1fr))',gap:6}}>{result.latest.map(v=><div key={v.horizon}><small>+{v.horizon}</small><div>{fmt(v.predicted)}</div></div>)}</div></>}
   <small>Paired forecasts share the same origin and actual outcome. Accuracy is directional; MAE is absolute price error. No validated trading edge or probability promotion.</small>
  </>}
 </details>;
}

function KalmanForecastReview({timeframe,mode}){
 const [result,setResult]=useState(null),[error,setError]=useState(''),[selected,setSelected]=useState('');
 useEffect(()=>{
  let active=true,busy=false;const controller=new AbortController();
  async function poll(){
   if(busy)return;busy=true;
   try{
    const response=await fetch('/api/kalman-review?timeframe='+encodeURIComponent(timeframe)+'&model='+encodeURIComponent(mode),{cache:'no-store',signal:AbortSignal.any([controller.signal,AbortSignal.timeout(10000)])});
    if(!response.ok)throw Error('Forecast review API unavailable');
    const data=await response.json();
    if(active&&data.timeframe===timeframe&&data.model===mode){setResult(data);setError('')}
   }catch(e){if(active){setResult(null);setError(e.message)}}finally{busy=false}
  }
  poll();const timer=setInterval(poll,15000);return()=>{active=false;controller.abort();clearInterval(timer)};
 },[timeframe,mode]);
 const ready=result?.timeframe===timeframe&&result?.model===mode;
 const windows=ready?result.windows:[];
 const review=windows.find(w=>w.origin===selected)??windows[0];
 const series=[{key:'original',label:'Original predicted',color:'#a78bfa'},{key:'ridge',label:'Optimized predicted',color:'#60a5fa'},{key:'actual',label:'Actual close',color:'#20c997'}].filter(v=>review?.steps.every(s=>Number.isFinite(s[v.key])));
 const values=review?series.flatMap(v=>review.steps.map(s=>s[v.key])):[];
 const lo=values.length?Math.min(...values):0,hi=values.length?Math.max(...values):1;
 const pad=Math.max((hi-lo)*.12,hi*.00005,.01),y=p=>20+(hi+pad-p)/(hi-lo+2*pad)*98,x=i=>16+i*99;
 const date=t=>new Date(t).toLocaleString();
 const clock=t=>new Date(t).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'});
 return <section style={{marginTop:22,padding:'16px 0',borderTop:'1px solid #354154'}}>
  <div className="heading"><h2>Forecast review · {timeframe}</h2><small>Predicted vs actual · {mode}</small></div>
  {error?<p role="alert">{error}</p>:!ready?<p>Loading completed forecasts…</p>:!review?<p>No fully completed {mode==='compare'?'matched original and optimized':'recorded'} five-candle forecast available yet.</p>:<>
   <div style={{display:'flex',flexWrap:'wrap',alignItems:'center',gap:12,margin:'10px 0'}}>
    <label>Forecast window <select value={windows.some(w=>w.origin===selected)?selected:''} onChange={e=>setSelected(e.target.value)}><option value="">Latest completed</option>{windows.map(w=><option key={w.origin} value={w.origin}>{date(w.origin)}</option>)}</select></label>
    <small>{windows.length} recent completed {windows.length===1?'window':'windows'} · 5/5 steps</small>
   </div>
   <div style={{display:'flex',gap:16,flexWrap:'wrap'}}>{series.map(v=><small key={v.key} style={{color:v.color}}>● {v.label}</small>)}</div>
   <svg viewBox="0 0 510 155" width="100%" role="img" aria-label="Recorded predicted and verified actual closes for five completed forecast steps">
    {[0,1,2].map(i=>{const p=hi+pad-(hi-lo+2*pad)*i/2;return <g key={i}><line x1="16" x2="412" y1={y(p)} y2={y(p)} stroke="#354154" strokeDasharray="3 5"/><text x="425" y={y(p)+3} fontSize="10" fill="#8996a9">{fmt(p)}</text></g>})}
    {series.map(v=><g key={v.key}><polyline points={review.steps.map((s,i)=>x(i)+','+y(s[v.key])).join(' ')} fill="none" stroke={v.color} strokeWidth="1.8" strokeLinejoin="round"/>{review.steps.map((s,i)=><circle key={i} cx={x(i)} cy={y(s[v.key])} r="2.8" fill={v.color}><title>{v.label} · +{s.horizon} · {date(s.target)} · {fmt(s[v.key])}</title></circle>)}</g>)}
    {review.steps.map((s,i)=><text key={i} x={x(i)} y="137" textAnchor={i===0?'start':i===4?'end':'middle'} fontSize="9" fill="#8996a9">+{s.horizon} · {clock(s.target)}</text>)}
   </svg>
   <div style={{display:'flex',flexWrap:'wrap',gap:20}}>{series.filter(v=>v.key!=='actual').map(v=><div key={v.key}><small style={{color:v.color}}>{v.label}</small><div>MAE {fmt(review.metrics[v.key]?.mae)} USD/oz · +5 error {fmt(review.metrics[v.key]?.last_step_error)} USD/oz</div><small>+5 direction {review.metrics[v.key]?.direction_hit?'correct':'incorrect'}</small></div>)}</div>
   <small style={{display:'block',marginTop:8}}>Origin: {date(review.origin)} · Last completed: {date(review.completed_at)} · Baseline MAE: {fmt(review.baseline_mae)} USD/oz{review.model_created_at?' · Ridge version saved '+date(review.model_created_at):''}</small>
   <small>Recorded before outcome; exact verified actual closes. Review is retrospective, not the current outlook. No backtest or synthetic actuals are substituted.</small>
  </>}
 </section>;
}

function KalmanLiveLearningMonitor({timeframe,result}){
 const m=result?.learning_monitor,model=result?.model;
 const number=v=>Number.isFinite(v)?v.toLocaleString():'—';
 const date=v=>v?new Date(v).toLocaleString():'—';
 const stale=m&&Date.now()-Date.parse(m.checked_at)>15*60*1000;
 return <details style={{marginTop:14}}><summary>Live learning monitor · {timeframe} · {m?(stale?'Last check stale':m.status.replaceAll('_',' ')):'Awaiting worker'}</summary>
  {!m?<p>Waiting for the learning worker to publish its first snapshot.</p>:<>
   <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(170px,1fr))',gap:12,margin:'12px 0'}}>
    {[['Closed candles in training window',number(m.closed_candles)],['Live-source closed candles',number(m.live_closed_candles)],['Eligible training windows',number(m.eligible)],['Live-source eligible windows',number(m.live_eligible)],['New eligible since model cutoff',number(m.new_eligible)],['Saved model training origins',number(model?.samples)]].map(([label,value])=><div className="metric" key={label}><small>{label}</small><strong>{value}</strong></div>)}
   </div>
   {Number.isFinite(m.new_eligible)&&<><small>Early retraining threshold · {m.new_eligible}/{m.minimum_new} new eligible windows</small><progress aria-label="New training examples" style={{display:'block',width:'100%',height:8,margin:'6px 0'}} max={m.minimum_new} value={Math.min(m.new_eligible,m.minimum_new)}/></>}
   <p>Last training: {date(model?.created_at)} · Last eligibility check: {date(m.checked_at)}{stale?' (stale snapshot)':''}</p>
   <small>Checks every 5 minutes. Early retraining after at least 30 new eligible windows and a 30-minute cooldown; otherwise after six hours if new eligible data exists. Counts are bounded to the latest 20,000 closed candles and exclude repeated writes. Eligible windows are continuity-qualified candidates; the saved sample count reflects actual model fitting. No automatic live promotion.</small>
  </>}
 </details>;
}

function KalmanAdaptiveResearch({timeframe}){
 const [result,setResult]=useState(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 const controller=React.useRef(null);
 useEffect(()=>()=>controller.current?.abort(),[]);
 async function run(){
  controller.current?.abort();
  const c=new AbortController();controller.current=c;
  setBusy(true);setError('');setResult(null);
  try{
   const response=await fetch('/api/kalman-adaptive?timeframe='+encodeURIComponent(timeframe),{cache:'no-store',signal:c.signal});
   if(!response.ok)throw Error('Adaptive research API unavailable');
   const data=await response.json();
   if(!c.signal.aborted&&data.timeframe===timeframe)setResult(data);
  }catch(e){if(!c.signal.aborted)setError(e.message)}
  finally{if(!c.signal.aborted)setBusy(false)}
 }
 const percent=v=>Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
 return <details style={{marginTop:14}}><summary>Adaptive Kalman noise · historical research · {timeframe}</summary>
  <p>Separate challenger: causal fast/slow volatility estimates adjust Q and R within bounded limits. Existing live Kalman and Ridge forecasts remain unchanged.</p>
  <button type="button" disabled={busy} onClick={run}>{busy?'Evaluating…':'Run paired historical evaluation'}</button>
  {error&&<p role="alert">{error}</p>}
  {result&&<><p>{result.status.replaceAll('_',' ')} · {result.bars} candles · {result.samples} paired windows</p>
   {result.stats&&<><p>{result.calibration_n} calibration windows · {result.test_n} chronological holdout windows · nominal interval 80%</p>
    <div style={{overflowX:'auto'}}><table><thead><tr>{['Horizon','Fixed MAE','Adaptive MAE','Baseline MAE','Fixed direction','Adaptive direction','Static coverage','Volatility coverage','Static width','Volatility width'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{result.stats.map(v=><tr key={v.horizon}><td>+{v.horizon}</td><td>{fmt(v.fixed_mae)}</td><td>{fmt(v.adaptive_mae)}</td><td>{fmt(v.baseline_mae)}</td><td>{fmt(v.fixed_accuracy)}%</td><td>{fmt(v.adaptive_accuracy)}%</td><td>{percent(v.static_coverage)}</td><td>{percent(v.volatility_coverage)}</td><td>{fmt(v.static_mean_width)}</td><td>{fmt(v.volatility_mean_width)}</td></tr>)}</tbody></table></div>
    <small>Static and volatility-scaled intervals use the same adaptive point forecasts; only interval scaling differs. Width and MAE are in price units. Research only; no live promotion.</small></>}
  </>}
 </details>;
}

function KalmanRegimeMonitor({timeframe}){
 const [current,setCurrent]=useState(null),[research,setResearch]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[researchError,setResearchError]=useState(''),[horizon,setHorizon]=useState(5);
 const controller=React.useRef(null);
 useEffect(()=>{
  let active=true,pending=false;const c=new AbortController();
  async function poll(){
   if(pending)return;pending=true;
   try{
    const response=await fetch('/api/kalman-regime?timeframe='+encodeURIComponent(timeframe),{cache:'no-store',signal:AbortSignal.any([c.signal,AbortSignal.timeout(10000)])});
    if(!response.ok)throw Error('Regime API unavailable');
    const data=await response.json();
    if(active&&data.timeframe===timeframe){setCurrent(data.current);setError('')}
   }catch(e){if(active){setCurrent(null);setError(e.message)}}finally{pending=false}
  }
  poll();const timer=setInterval(poll,15000);
  return()=>{active=false;c.abort();clearInterval(timer);controller.current?.abort()};
 },[timeframe]);
 async function run(){
  controller.current?.abort();const c=new AbortController();controller.current=c;
  setBusy(true);setResearch(null);setResearchError('');
  try{
   const response=await fetch('/api/kalman-regime/research?timeframe='+encodeURIComponent(timeframe),{cache:'no-store',signal:c.signal});
   if(!response.ok)throw Error('Regime research unavailable');
   const data=await response.json();
   if(!c.signal.aborted&&data.timeframe===timeframe)setResearch(data);
  }catch(e){if(!c.signal.aborted)setResearchError(e.message)}finally{if(!c.signal.aborted)setBusy(false)}
 }
 const label=v=>v?.replaceAll('_',' ')??'LOADING';
 const color=current?.regime==='BULLISH_TREND'?'#20c997':current?.regime==='BEARISH_TREND'?'#f05268':'#e5b844';
 return <section style={{margin:'14px 0',padding:'12px 0',borderTop:'1px solid #354154'}}>
  <div className="heading"><h3>Market regime · {timeframe}</h3><strong style={{color}}>{label(current?.regime)}</strong></div>
  {error&&<p role="alert">{error}</p>}
  {Number.isFinite(current?.volatility_ratio)&&<div style={{display:'flex',gap:20,flexWrap:'wrap'}}><small>Recent/reference volatility: {fmt(current.volatility_ratio)}×</small><small>Directional efficiency: {fmt(100*current.efficiency)}%</small><small>Net trend: {current.trend}</small><small>Origin: {new Date(current.origin*1000).toLocaleString()}</small></div>}
  {current?.required&&<small>Verified history requirement: {current.available}/{current.required} candles</small>}
  <small style={{display:'block',marginTop:8}}>Rule-based regime classification, not a buy/sell signal. Volatility states take precedence over trend labels.</small>
  <details style={{marginTop:12}}><summary>Regime-specific forecast research</summary>
   <p>Paired fixed Kalman and historical Ridge forecasts on a purged chronological holdout. This Ridge is fitted for research, not the saved live model.</p>
   <button type="button" disabled={busy} onClick={run}>{busy?'Evaluating…':'Run regime evaluation'}</button>
   {researchError&&<p role="alert">{researchError}</p>}
   {research&&<><p>{label(research.status)} · {research.samples} paired windows · {research.test_n??0} holdout samples</p>
    {research.groups&&<><label>Forecast horizon <select value={horizon} onChange={e=>setHorizon(Number(e.target.value))}>{[1,2,3,4,5].map(h=><option key={h} value={h}>+{h}</option>)}</select></label>
     <div style={{overflowX:'auto'}}><table><thead><tr>{['Regime','Samples','Fixed MAE','Ridge MAE','Baseline MAE','Fixed direction','Ridge direction','Sample status'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{research.groups.map(g=>{const v=g.stats[horizon-1];return <tr key={g.regime}><td>{label(g.regime)}</td><td>{g.n}</td><td>{fmt(v?.fixed.mae)}</td><td>{fmt(v?.ridge.mae)}</td><td>{fmt(v?.baseline_mae)}</td><td>{v?fmt(v.fixed.accuracy)+'%':'—'}</td><td>{v?fmt(v.ridge.accuracy)+'%':'—'}</td><td>{g.sufficient?'Research sample':'Small sample'}</td></tr>})}</tbody></table></div>
     <small>Minimum 30 samples per regime for descriptive comparison, not proof of a trading edge. No automatic model selection.</small></>}
   </>}
  </details>
 </section>;
}

function KalmanRegimeSpecialists({timeframe}){
 const [result,setResult]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[horizon,setHorizon]=useState(5);
 const controller=React.useRef(null);
 useEffect(()=>()=>controller.current?.abort(),[]);
 async function run(){
  controller.current?.abort();const c=new AbortController();controller.current=c;
  setBusy(true);setError('');setResult(null);
  try{
   const response=await fetch('/api/kalman-regime/specialists?timeframe='+encodeURIComponent(timeframe),{cache:'no-store',signal:c.signal});
   if(!response.ok)throw Error('Specialist research API returned '+response.status);
   const data=await response.json();
   if(!c.signal.aborted&&data.timeframe===timeframe)setResult(data);
  }catch(e){if(!c.signal.aborted)setError(e.message)}
  finally{if(!c.signal.aborted)setBusy(false)}
 }
 const label=v=>v?.replaceAll('_',' ')??'—';
 const metric=v=>Number.isFinite(v)?fmt(v):'—';
 const pct=v=>Number.isFinite(v)?fmt(v)+'%':'—';
 return <details style={{marginTop:14}}><summary>Regime-specific Ridge training · research · {timeframe}</summary>
  <p>Train specialists and global Ridge on up to 20,000 closed candles. Chronological training, validation and untouched final test; only validation chooses the model for each regime and horizon.</p>
  <button type="button" disabled={busy} onClick={run}>{busy?'Training and evaluating…':'Run specialist training'}</button>
  {error&&<p role="alert">{error}</p>}
  {result&&<><p>{label(result.status)} · {result.samples} paired windows · {result.bars} candles</p>
   {result.aggregate&&<><p>Train {result.train_n} · Validation {result.validation_n} · Test {result.test_n} · Global alpha {result.global_alpha}</p>
    <h3>Final holdout · selected policy versus global Ridge and baseline</h3>
    <div style={{overflowX:'auto'}}><table><thead><tr>{['Horizon','Policy MAE','Global MAE','Baseline MAE','Policy direction','Global direction','Samples'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{result.aggregate.map(v=><tr key={v.horizon}><td>+{v.horizon}</td><td>{metric(v.policy_mae)}</td><td>{metric(v.global_mae)}</td><td>{metric(v.baseline_mae)}</td><td>{pct(v.policy_accuracy)}</td><td>{pct(v.global_accuracy)}</td><td>{v.n}</td></tr>)}</tbody></table></div>
    <label>Regime comparison horizon <select value={horizon} onChange={e=>setHorizon(Number(e.target.value))}>{[1,2,3,4,5].map(h=><option key={h} value={h}>+{h}</option>)}</select></label>
    <div style={{overflowX:'auto'}}><table><thead><tr>{['Regime','Train','Validation','Test','Specialist alpha','Validation choice','Specialist MAE','Global MAE','Baseline MAE','Policy MAE','Test readiness'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{result.groups.map(g=>{const v=g.stats[horizon-1];return <tr key={g.regime}><td>{label(g.regime)}</td><td>{g.train_n}</td><td>{g.validation_n}</td><td>{g.test_n}</td><td>{g.specialist_alpha??'—'}</td><td>{label(g.selected[horizon-1])}</td><td>{metric(v?.specialist?.mae)}</td><td>{metric(v?.global?.mae)}</td><td>{metric(v?.baseline_mae)}</td><td>{metric(v?.policy?.mae)}</td><td>{g.sufficient_test?'Descriptive':'Small sample'}</td></tr>})}</tbody></table></div>
    <small>Specialists require {result.minimum_train} training and {result.minimum_validation} validation windows. Model choice requires a validation improvement of at least 1% over baseline. Baseline is unchanged price, not a directional signal. Test windows overlap; no live promotion or trading action.</small>
   </>}
  </>}
 </details>;
}

function KalmanDirectionalResearch({timeframe}){
 const [result,setResult]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[cost,setCost]=useState('2'),[horizon,setHorizon]=useState(5);
 const controller=React.useRef(null);
 useEffect(()=>()=>controller.current?.abort(),[]);
 const valid=cost.trim()!==''&&Number.isFinite(Number(cost))&&Number(cost)>=0&&Number(cost)<=100;
 async function run(){
  if(!valid)return;
  controller.current?.abort();const c=new AbortController();controller.current=c;
  setBusy(true);setError('');setResult(null);
  try{
   const response=await fetch('/api/kalman-directional?timeframe='+encodeURIComponent(timeframe)+'&cost_bps='+encodeURIComponent(cost),{cache:'no-store',signal:c.signal});
   if(!response.ok)throw Error('Directional research API returned '+response.status);
   const data=await response.json();
   if(!c.signal.aborted&&data.timeframe===timeframe)setResult(data);
  }catch(e){if(!c.signal.aborted)setError(e.message)}
  finally{if(!c.signal.aborted)setBusy(false)}
 }
 const num=v=>Number.isFinite(v)?v.toFixed(3):'—';
 const pct=v=>Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
 const row=result?.stats?.find(v=>v.horizon===horizon);
 return <details style={{marginTop:14}}><summary>Directional Intelligence V1 · historical research · {timeframe}</summary>
  <p>Logistic regression and histogram gradient boosting, with separate probability calibration and validation-only BUY / SELL / WAIT selection.</p>
  <label>Assumed round-trip cost (basis points) <input type="number" min="0" max="100" step=".1" value={cost} onChange={e=>setCost(e.target.value)} disabled={busy}/></label>
  <button type="button" disabled={busy||!valid} onClick={run}>{busy?'Training and evaluating…':'Run directional evaluation'}</button>
  {error&&<p role="alert">{error}</p>}
  {result&&<><p>{result.status.replaceAll('_',' ')} · {result.samples} paired windows · {result.bars} candles · cost {result.cost_bps??'—'} bps</p>
   {result.stats&&<><p>Fit {result.fit_n} · Calibration {result.calibration_n} · Validation {result.validation_n} · Test {result.test_n}</p>
    <div style={{overflowX:'auto'}}><table><thead><tr>{['Horizon','Classifier','Confidence threshold','Brier','Raw Brier','Baseline Brier','BUY','SELL','WAIT','Signal coverage','Active accuracy','Net bps/signal','Net bps/origin'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{result.stats.map(v=><tr key={v.horizon}><td>+{v.horizon}</td><td>{v.model??v.status}</td><td>{v.threshold==null?'WAIT only':pct(v.threshold)}</td><td>{num(v.brier)}</td><td>{num(v.raw_brier)}</td><td>{num(v.baseline_brier)}</td><td>{v.policy?.buy??'—'}</td><td>{v.policy?.sell??'—'}</td><td>{v.policy?.wait??'—'}</td><td>{pct(v.policy?.coverage)}</td><td>{pct(v.policy?.directional_accuracy)}</td><td>{num(v.policy?.mean_net_bps)}</td><td>{num(v.policy?.mean_net_bps_per_origin)}</td></tr>)}</tbody></table></div>
    <label>Probability reliability horizon <select value={horizon} onChange={e=>setHorizon(Number(e.target.value))}>{[1,2,3,4,5].map(h=><option key={h} value={h}>+{h}</option>)}</select></label>
    {row?.reliability&&<><p>Binary accuracy {pct(row.binary_accuracy)} · majority baseline {pct(row.majority_accuracy)}</p><table><thead><tr><th>Predicted UP probability</th><th>Observed UP frequency</th><th>Samples</th></tr></thead><tbody>{row.reliability.map((v,i)=><tr key={i}><td>{pct(v.mean_probability)}</td><td>{pct(v.observed_frequency)}</td><td>{v.n}</td></tr>)}</tbody></table></>}
    <small>{result.note}</small>
   </>}
  </>}
 </details>;
}

function KalmanFeatureResearch({timeframe}){
 const [result,setResult]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[cost,setCost]=useState('2'),[horizon,setHorizon]=useState(5);
 const controller=React.useRef(null);
 useEffect(()=>()=>controller.current?.abort(),[]);
 const valid=cost.trim()!==''&&Number.isFinite(Number(cost))&&Number(cost)>=0&&Number(cost)<=100;
 async function run(){
  if(!valid)return;
  controller.current?.abort();const c=new AbortController();controller.current=c;
  setBusy(true);setError('');setResult(null);
  try{
   const response=await fetch('/api/kalman-features?timeframe='+encodeURIComponent(timeframe)+'&cost_bps='+encodeURIComponent(cost),{cache:'no-store',signal:c.signal});
   if(!response.ok)throw Error('Feature research API returned '+response.status);
   const data=await response.json();
   if(!c.signal.aborted&&data.timeframe===timeframe)setResult(data);
  }catch(e){if(!c.signal.aborted)setError(e.message)}
  finally{if(!c.signal.aborted)setBusy(false)}
 }
 const num=v=>Number.isFinite(v)?v.toFixed(5):'—';
 const pct=v=>Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
 const chosen=result?.selected?.find(v=>v.horizon===horizon);
 return <details style={{marginTop:14}}><summary>Market Feature Intelligence V1 · paired OHLCV research · {timeframe}</summary>
  <p>Compare close-only V1 against all enhanced features and five individual feature-group additions on identical eligible origins. Requires 51 consecutive closed candles; validation selects the feature set, not the final test.</p>
  <label>Assumed round-trip cost (bps) <input type="number" min="0" max="100" step=".1" value={cost} onChange={e=>setCost(e.target.value)} disabled={busy}/></label>
  <button type="button" disabled={busy||!valid} onClick={run}>{busy?'Evaluating seven feature sets…':'Run feature comparison'}</button>
  {error&&<p role="alert">{error}</p>}
  {result&&<><p>{result.status.replaceAll('_',' ')} · {result.samples} matched windows · {result.v1_eligible} V1 eligible · {result.excluded??'—'} excluded</p>
   {result.exclusion_reasons&&<p>Excluded by reason: {Object.entries(result.exclusion_reasons).map(([k,v])=>k.replaceAll('_',' ')+': '+v).join(' · ')||'None'}</p>}
   {result.adaptive_history&&<details><summary>Adaptive Feature History V2 · original versus short</summary>
    <p>Original eligible {result.adaptive_history.original_eligible} · Short eligible {result.adaptive_history.short_eligible} · Matched {result.adaptive_history.matched_eligible}</p>
    <p>Short exclusions: {Object.entries(result.adaptive_history.short_exclusion_reasons??{}).map(([k,v])=>k+': '+v).join(' · ')||'None'}</p>
    {['matched','expanded'].map(mode=>result.adaptive_history[mode]&&<div key={mode}><h4>{mode} holdout · +5 horizon</h4><table><thead><tr>{['Profile','Samples','Test Brier','Baseline Brier','Signals','Net bps/origin'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{Object.entries(result.adaptive_history[mode]).map(([k,v])=>{const a=v.stats?.find(r=>r.horizon===5);return <tr key={k}><td>{k}</td><td>{v.samples}</td><td>{num(a?.brier)}</td><td>{num(a?.baseline_brier)}</td><td>{a?.policy?.signals??'—'}</td><td>{num(a?.policy?.mean_net_bps_per_origin)}</td></tr>})}</tbody></table></div>)}
    <small>{result.adaptive_history.note}</small>
   </details>}
   {result.experiments&&<><label>Forecast horizon <select value={horizon} onChange={e=>setHorizon(Number(e.target.value))}>{[1,2,3,4,5].map(h=><option key={h} value={h}>+{h}</option>)}</select></label>
    <p>Validation-selected feature set: <strong>{chosen?.selected??'—'}</strong> · test Brier {num(chosen?.result?.brier)} versus V1 {num(chosen?.v1_brier)}</p>
    <div style={{overflowX:'auto'}}><table><thead><tr>{['Feature set','Model','Validation Brier','Test Brier','Baseline Brier','Signals','Signal coverage','Active accuracy','Net bps/origin'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{Object.entries(result.experiments).map(([name,v])=>{const row=v.stats?.find(r=>r.horizon===horizon);return <tr key={name}><td>{name}{chosen?.selected===name?' · selected':''}</td><td>{row?.model??'—'}</td><td>{num(row?.validation_brier)}</td><td>{num(row?.brier)}</td><td>{num(row?.baseline_brier)}</td><td>{row?.policy?.signals??'—'}</td><td>{pct(row?.policy?.coverage)}</td><td>{pct(row?.policy?.directional_accuracy)}</td><td>{num(row?.policy?.mean_net_bps_per_origin)}</td></tr>})}</tbody></table></div>
    <small>{result.note} Hypothetical overlapping close-to-close observations, not executable strategy returns.</small>
   </>}
  </>}
 </details>;
}

function KalmanMultiframeResearch(){
 const [result,setResult]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[cost,setCost]=useState('2'),[experiment,setExperiment]=useState('M5_H1');
 const controller=React.useRef(null);
 useEffect(()=>()=>controller.current?.abort(),[]);
 const valid=cost.trim()!==''&&Number.isFinite(Number(cost))&&Number(cost)>=0&&Number(cost)<=100;
 async function run(){
  if(!valid)return;
  controller.current?.abort();const c=new AbortController();controller.current=c;
  setBusy(true);setError('');setResult(null);
  try{
   const response=await fetch('/api/kalman-multiframe?timeframe=M15&cost_bps='+encodeURIComponent(cost),{cache:'no-store',signal:c.signal});
   if(!response.ok)throw Error('Multi-timeframe API returned '+response.status);
   const data=await response.json();
   if(!c.signal.aborted)setResult(data);
  }catch(e){if(!c.signal.aborted)setError(e.message)}
  finally{if(!c.signal.aborted)setBusy(false)}
 }
 const num=v=>Number.isFinite(v)?v.toFixed(5):'—';
 const pct=v=>Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
 const e=result?.experiments?.[experiment];
 return <details style={{marginTop:14}}><summary>Multi-Timeframe Intelligence V1 · M15 research</summary>
  <p>Align closed M1, M5, H1 and H4 context with each M15 origin. No stale context filling. Each experiment compares identical origins against V1.</p>
  <label>Assumed round-trip cost (bps) <input type="number" min="0" max="100" step=".1" value={cost} onChange={v=>setCost(v.target.value)} disabled={busy}/></label>
  <button type="button" disabled={busy||!valid} onClick={run}>{busy?'Evaluating context experiments…':'Run multi-timeframe comparison'}</button>
  {error&&<p role="alert">{error}</p>}
  {result&&<><p>{result.status.replaceAll('_',' ')} · {result.samples} eligible M15 origins</p>
   <table><thead><tr>{['Context','Available origins','Context bars','Exclusion reasons'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{Object.entries(result.context_bars??{}).map(([f,n])=><tr key={f}><td>{f}</td><td>{result.available?.[f]??0}</td><td>{n}</td><td>{Object.entries(result.exclusions?.[f]??{}).map(([k,v])=>k.replaceAll('_',' ')+': '+v).join(' · ')||'None'}</td></tr>)}</tbody></table>
   <label>Context experiment <select value={experiment} onChange={v=>setExperiment(v.target.value)}>{Object.entries(result.experiments??{}).map(([k,v])=><option key={k} value={k}>{k} ({v.samples} origins)</option>)}</select></label>
   {e&&<><p>{e.status.replaceAll('_',' ')} · {e.samples} matched origins · {e.test_n??0} holdout samples</p>
    <div style={{overflowX:'auto'}}><table><thead><tr>{['Horizon','Validation choice','V1 test Brier','Multi test Brier','Baseline Brier','Selected signals','Coverage','Active accuracy','Net bps/origin'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{(e.comparison??[]).map(v=><tr key={v.horizon}><td>+{v.horizon}</td><td>{v.selected}</td><td>{num(v.v1_brier)}</td><td>{num(v.multi_brier)}</td><td>{num(v.baseline_brier)}</td><td>{v.selected_policy?.signals??0}</td><td>{pct(v.selected_policy?.coverage)}</td><td>{pct(v.selected_policy?.directional_accuracy)}</td><td>{num(v.selected_policy?.mean_net_bps_per_origin)}</td></tr>)}</tbody></table></div></>}
   {result.matched_profiles&&<details><summary>Matched H1/H4 profile comparison · +5 horizon</summary>{Object.entries(result.matched_profiles).map(([f,v])=><div key={f}><p>{f} · {v.samples} matched origins · {v.status}</p>{['ORIGINAL','SHORT'].map(k=>{const r=v[k]?.stats?.find(a=>a.horizon===5);return r&&<p key={k}>{k}: Brier {num(r.brier)} · baseline {num(r.baseline_brier)} · signals {r.policy?.signals??'—'} · net bps/origin {num(r.policy?.mean_net_bps_per_origin)}</p>})}</div>)}</details>}
   <small>{result.note}</small>
  </>}
 </details>;
}

function KalmanWalkforward({timeframe}){
 const [result,setResult]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[cost,setCost]=useState('2'),[horizon,setHorizon]=useState(5),[profile,setProfile]=useState('SHORT');
 const controller=React.useRef(null);
 useEffect(()=>()=>controller.current?.abort(),[]);
 const valid=cost.trim()!==''&&Number.isFinite(Number(cost))&&Number(cost)>=0&&Number(cost)<=100;
 async function run(){
  if(!valid)return;
  controller.current?.abort();const c=new AbortController();controller.current=c;
  setBusy(true);setError('');setResult(null);
  try{
   const response=await fetch('/api/kalman-walkforward?timeframe='+encodeURIComponent(timeframe)+'&cost_bps='+encodeURIComponent(cost),{cache:'no-store',signal:c.signal});
   if(!response.ok)throw Error('Walk-forward API returned '+response.status);
   const data=await response.json();
   if(!c.signal.aborted)setResult(data);
  }catch(e){if(!c.signal.aborted)setError(e.message)}
  finally{if(!c.signal.aborted)setBusy(false)}
 }
 const num=v=>Number.isFinite(v)?v.toFixed(5):'—';
 const pct=v=>Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
 return <details style={{marginTop:14}}><summary>Walk-Forward Validation V1 · {timeframe} research</summary>
  <p>Five chronological test blocks; matched V1, original OHLCV and short OHLCV profiles. Separate fit, calibration and validation before each test.</p>
  <label>Assumed round-trip cost (bps) <input type="number" min="0" max="100" step=".1" value={cost} onChange={v=>setCost(v.target.value)} disabled={busy}/></label>
  <button type="button" disabled={busy||!valid} onClick={run}>{busy?'Evaluating five folds…':'Run walk-forward validation'}</button>
  {error&&<p role="alert">{error}</p>}
  {result&&<><p>{result.status.replaceAll('_',' ')} · {result.samples} matched origins · cost {result.cost_bps} bps</p>
   {result.summary&&<><label>Horizon <select value={horizon} onChange={v=>setHorizon(Number(v.target.value))}>{[1,2,3,4,5].map(h=><option key={h} value={h}>+{h}</option>)}</select></label>
    <div style={{overflowX:'auto'}}><table><thead><tr>{['Profile','Test Brier','Baseline','Brier wins','Positive folds','Negative folds','Signals','Coverage','Active accuracy','Net bps/origin','Research gate'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{Object.entries(result.summary).map(([k,rows])=>{const v=rows.find(a=>a.horizon===horizon);return <tr key={k}><td>{k}</td><td>{num(v?.brier)}</td><td>{num(v?.baseline_brier)}</td><td>{v?.baseline_wins??'—'}/{v?.folds??'—'}</td><td>{v?.positive_folds??'—'}</td><td>{v?.negative_folds??'—'}</td><td>{v?.signals??'—'}</td><td>{pct(v?.coverage)}</td><td>{pct(v?.active_accuracy)}</td><td>{num(v?.mean_net_bps_per_origin)}</td><td>{v?.research_gate??'—'}</td></tr>})}</tbody></table></div>
    <label>Fold details <select value={profile} onChange={v=>setProfile(v.target.value)}>{Object.keys(result.summary).map(k=><option key={k}>{k}</option>)}</select></label>
    <div style={{overflowX:'auto'}}><table><thead><tr>{['Fold','Start UTC','Test origins','Model','Brier','Baseline','Signals','Net bps/origin','Regimes'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{result.folds.map(f=>{const v=f.models[profile]?.stats?.find(a=>a.horizon===horizon);return <tr key={f.fold}><td>{f.fold}</td><td>{new Date(f.test_start*1000).toISOString().slice(0,16).replace('T',' ')}</td><td>{f.test_n}</td><td>{v?.model??'—'}</td><td>{num(v?.brier)}</td><td>{num(v?.baseline_brier)}</td><td>{v?.policy?.signals??'—'}</td><td>{num(v?.policy?.mean_net_bps_per_origin)}</td><td>{Object.entries(f.regime_distribution).map(([k,n])=>k+': '+n).join(' · ')}</td></tr>})}</tbody></table></div>
    <small>{result.note}</small>
   </>}
  </>}
 </details>;
}

function KalmanWalkforwardV2(){
 const [result,setResult]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[cost,setCost]=useState('2'),[experiment,setExperiment]=useState('ADAPTIVE'),[horizon,setHorizon]=useState(5),[profile,setProfile]=useState('ENHANCED');
 const controller=React.useRef(null);
 useEffect(()=>()=>controller.current?.abort(),[]);
 const valid=cost.trim()!==''&&Number.isFinite(Number(cost))&&Number(cost)>=0&&Number(cost)<=100;
 async function run(){
  if(!valid)return;
  controller.current?.abort();const c=new AbortController();controller.current=c;
  setBusy(true);setError('');setResult(null);
  try{
   const response=await fetch('/api/kalman-walkforward/v2?timeframe=M15&experiment='+encodeURIComponent(experiment)+'&cost_bps='+encodeURIComponent(cost),{cache:'no-store',signal:c.signal});
   if(!response.ok)throw Error('Walk-forward V2 API returned '+response.status);
   const data=await response.json();if(!c.signal.aborted)setResult(data);
  }catch(e){if(!c.signal.aborted)setError(e.message)}
  finally{if(!c.signal.aborted)setBusy(false)}
 }
 const num=v=>Number.isFinite(v)?v.toFixed(5):'—';
 const pct=v=>Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
 const d=result?.summary?.[profile]?.find(v=>v.horizon===horizon)?.diagnostics;
 const interval=v=>v?.interval?v.interval.map(num).join(' to '):'Insufficient blocks';
 return <details style={{marginTop:14}}><summary>Walk-Forward Validation V2 · expanded M15 research</summary>
  <p>Common chronological fold boundaries, matched baseline per experiment, and non-overlapping signal diagnostics.</p>
  <label>Experiment <select value={experiment} onChange={v=>setExperiment(v.target.value)} disabled={busy}>{['ADAPTIVE','M1','M5','H1_SHORT','M5_H1_SHORT','ADAPTIVE_M5_H1'].map(k=><option key={k}>{k}</option>)}</select></label>
  <label>Cost (round-trip bps) <input type="number" min="0" max="100" step=".1" value={cost} onChange={v=>setCost(v.target.value)} disabled={busy}/></label>
  <button type="button" disabled={busy||!valid} onClick={run}>{busy?'Evaluating…':'Run V2 evaluation'}</button>
  {error&&<p role="alert">{error}</p>}
  {result&&<><p>{result.status.replaceAll('_',' ')} · {result.experiment} · {result.samples} matched / {result.primary_samples} primary origins · {result.cost_bps} bps</p>
   {result.summary&&<><label>Horizon <select value={horizon} onChange={v=>setHorizon(Number(v.target.value))}>{[1,2,3,4,5].map(h=><option key={h} value={h}>+{h}</option>)}</select></label>
    <div style={{overflowX:'auto'}}><table><thead><tr>{['Profile','Completed folds','Brier','Baseline','Brier wins','Research gate (overlapping)','Non-overlap signals','Active accuracy','Net bps/signal','Net bps/origin'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{Object.entries(result.summary).map(([k,rows])=>{const v=rows.find(a=>a.horizon===horizon);const p=v?.diagnostics?.nonoverlap;return <tr key={k}><td>{k}</td><td>{v?.folds??0}/5</td><td>{num(v?.brier)}</td><td>{num(v?.baseline_brier)}</td><td>{v?.baseline_wins??'—'}</td><td>{v?.research_gate??'—'}</td><td>{p?.signals??'—'}</td><td>{pct(p?.directional_accuracy)}</td><td>{num(p?.mean_net_bps)}</td><td>{num(p?.mean_net_bps_per_origin)}</td></tr>})}</tbody></table></div>
    <label>Diagnostic profile <select value={profile} onChange={v=>setProfile(v.target.value)}><option>ENHANCED</option><option>V1</option></select></label>
    {d&&<><h4>Cost sensitivity · fixed non-overlapping signals</h4><table><thead><tr><th>Cost bps</th><th>Signals</th><th>Net bps/signal</th><th>Net bps/origin</th></tr></thead><tbody>{d.cost_sensitivity.map(v=><tr key={v.cost_bps}><td>{v.cost_bps}</td><td>{v.signals}</td><td>{num(v.mean_net_bps)}</td><td>{num(v.mean_net_bps_per_origin)}</td></tr>)}</tbody></table>
    <h4>Side and market regime</h4><table><thead><tr><th>Group</th><th>Signals</th><th>Accuracy</th><th>Net bps/signal</th></tr></thead><tbody>{Object.entries({BUY:d.buy,SELL:d.sell,...d.regimes}).map(([k,v])=><tr key={k}><td>{k}</td><td>{v?.signals??0}</td><td>{pct(v?.directional_accuracy)}</td><td>{num(v?.mean_net_bps)}</td></tr>)}</tbody></table>
    <h4>Approximate 95% block-bootstrap intervals</h4><table><thead><tr><th>Block days</th><th>Net bps/origin</th><th>Brier gap vs baseline</th><th>Blocks</th></tr></thead><tbody>{['1','5'].map(k=><tr key={k}><td>{k}</td><td>{interval(d.net_interval_by_block_days[k])}</td><td>{interval(d.brier_gap_interval_by_block_days[k])}</td><td>{d.net_interval_by_block_days[k].blocks}</td></tr>)}</tbody></table></>}
    <small>{result.note}</small>
   </>}
  </>}
 </details>;
}

function KalmanDirectionalV2(){
 const [result,setResult]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[cost,setCost]=useState('2'),[margin,setMargin]=useState('1'),[experiment,setExperiment]=useState('ADAPTIVE'),[horizon,setHorizon]=useState(5),[classifier,setClassifier]=useState('AUTO'),[explain,setExplain]=useState(false);
 const controller=React.useRef(null);
 useEffect(()=>()=>controller.current?.abort(),[]);
 const valid=[cost,margin].every(v=>v.trim()!==''&&Number.isFinite(Number(v))&&Number(v)>=0&&Number(v)<=100);
 async function run(){
  if(!valid)return;
  controller.current?.abort();const c=new AbortController();controller.current=c;
  setBusy(true);setError('');setResult(null);
  try{
   const response=await fetch('/api/kalman-directional/v2?timeframe=M15&experiment='+encodeURIComponent(experiment)+'&cost_bps='+encodeURIComponent(cost)+'&margin_bps='+encodeURIComponent(margin)+'&classifier='+encodeURIComponent(classifier)+'&explain='+(explain?'1':'0'),{cache:'no-store',signal:c.signal});
   if(!response.ok)throw Error('Directional V2 API returned '+response.status);
   const data=await response.json();if(!c.signal.aborted)setResult(data);
  }catch(e){if(!c.signal.aborted)setError(e.message)}
  finally{if(!c.signal.aborted)setBusy(false)}
 }
 const num=v=>Number.isFinite(v)?v.toFixed(5):'—';
 const pct=v=>Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
 return <details style={{marginTop:14}}><summary>Directional Intelligence V2 · cost-aware three-class research</summary>
  <p>DOWN / NEUTRAL / UP outcomes, calibrated probabilities and approximate expected movement. Five purged test folds; non-overlapping signals.</p>
  <label>Experiment <select value={experiment} onChange={v=>setExperiment(v.target.value)} disabled={busy}>{['ADAPTIVE','M1','M5','H1_SHORT','M5_H1_SHORT','ADAPTIVE_M5_H1'].map(k=><option key={k}>{k}</option>)}</select></label>
  <label>Round-trip cost (bps) <input type="number" min="0" max="100" step=".1" value={cost} onChange={v=>setCost(v.target.value)} disabled={busy}/></label>
  <label>Extra label margin (bps) <input type="number" min="0" max="100" step=".1" value={margin} onChange={v=>setMargin(v.target.value)} disabled={busy}/></label>
  <label>Classifier <select value={classifier} onChange={v=>setClassifier(v.target.value)} disabled={busy}>{['AUTO','LOGISTIC','GRADIENT_BOOSTING','XGBOOST','LIGHTGBM'].map(k=><option key={k}>{k}</option>)}</select></label>
  <label><input type="checkbox" checked={explain} onChange={v=>setExplain(v.target.checked)} disabled={busy}/> Validation feature sensitivity</label>
  <button type="button" disabled={busy||!valid} onClick={run}>{busy?'Evaluating…':'Run directional V2'}</button>
  {error&&<p role="alert">{error}</p>}
  {result&&<><p>{result.status.replaceAll('_',' ')} · {result.classifier??"AUTO"} · {result.experiment} · {result.samples} matched origins · label band ±{result.label_band_bps??'—'} bps</p>
   {result.unavailable_classifiers?.length>0&&<p>Optional classifiers not installed: {result.unavailable_classifiers.join(', ')}</p>}
   {result.summary&&<><label>Horizon <select value={horizon} onChange={v=>setHorizon(Number(v.target.value))}>{[1,2,3,4,5].map(h=><option key={h} value={h}>+{h}</option>)}</select></label>
    <div style={{overflowX:'auto'}}><table><thead><tr>{['Profile','Folds','DOWN / NEUTRAL / UP','Brier gap','Class accuracy','BUY','SELL','WAIT','Active accuracy','Net bps/signal','5-day net interval','Gate'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{Object.entries(result.summary).map(([k,rows])=>{const v=rows.find(a=>a.horizon===horizon),p=v?.policy;return <tr key={k}><td>{k}</td><td>{v?.folds??0}/5</td><td>{v?.class_counts?.join(' / ')??'—'}</td><td>{num(v?.brier_gap)}</td><td>{pct(v?.class_accuracy)}</td><td>{p?.buy??'—'}</td><td>{p?.sell??'—'}</td><td>{p?.wait??'—'}</td><td>{pct(p?.directional_accuracy)}</td><td>{num(p?.mean_net_bps)}</td><td>{v?.net_interval_by_block_days?.['5']?.interval?.map(num).join(' to ')??'—'}</td><td>{v?.research_gate??'—'}</td></tr>})}</tbody></table></div>
    {result.feature_importance_enabled&&<><h4>Grouped validation feature sensitivity · +{horizon}</h4><p>Positive values mean that disrupting the feature group increased validation Brier error. Negative values may reflect noise or redundancy.</p>{Object.entries(result.summary).map(([k,rows])=><div key={k}><strong>{k}</strong><table><thead><tr><th>Feature group</th><th>Mean Brier increase</th></tr></thead><tbody>{Object.entries(rows.find(v=>v.horizon===horizon)?.validation_feature_sensitivity??{}).sort((a,b)=>b[1]-a[1]).map(([g,v])=><tr key={g}><td>{g}</td><td>{num(v)}</td></tr>)}</tbody></table></div>)}</>}
    <small>{result.note}</small>
   </>}
  </>}
 </details>;
}

function KalmanEnsemble(){
 const [result,setResult]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[experiment,setExperiment]=useState('ADAPTIVE_M5_H1'),[cost,setCost]=useState('2'),[margin,setMargin]=useState('1'),[horizon,setHorizon]=useState(5);
 const controller=React.useRef(null);
 useEffect(()=>()=>controller.current?.abort(),[]);
 const valid=[cost,margin].every(v=>v.trim()!==''&&Number.isFinite(Number(v))&&Number(v)>=0&&Number(v)<=100);
 async function run(){
  if(!valid)return;
  controller.current?.abort();const c=new AbortController();controller.current=c;
  setBusy(true);setError('');setResult(null);
  try{
   const response=await fetch('/api/kalman-ensemble?timeframe=M15&experiment='+encodeURIComponent(experiment)+'&cost_bps='+encodeURIComponent(cost)+'&margin_bps='+encodeURIComponent(margin),{cache:'no-store',signal:c.signal});
   if(!response.ok)throw Error('Ensemble API returned '+response.status);
   const data=await response.json();if(!c.signal.aborted)setResult(data);
  }catch(e){if(!c.signal.aborted)setError(e.message)}
  finally{if(!c.signal.aborted)setBusy(false)}
 }
 const num=v=>Number.isFinite(v)?v.toFixed(5):'—';
 const pct=v=>Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
 return <details style={{marginTop:14}}><summary>Intelligent Ensemble V1 · M15 research</summary>
  <p>Four classifiers versus equal, weighted, vote and consensus policies on identical walk-forward origins. No live promotion.</p>
  <label>Experiment <select value={experiment} onChange={v=>setExperiment(v.target.value)} disabled={busy}>{['ADAPTIVE','M1','M5','H1_SHORT','M5_H1_SHORT','ADAPTIVE_M5_H1'].map(k=><option key={k}>{k}</option>)}</select></label>
  <label>Cost (bps) <input type="number" min="0" max="100" step=".1" value={cost} onChange={v=>setCost(v.target.value)} disabled={busy}/></label>
  <label>Margin (bps) <input type="number" min="0" max="100" step=".1" value={margin} onChange={v=>setMargin(v.target.value)} disabled={busy}/></label>
  <button type="button" disabled={busy||!valid} onClick={run}>{busy?'Evaluating ensemble…':'Run ensemble research'}</button>
  {error&&<p role="alert">{error}</p>}
  {result&&<><p>{result.status.replaceAll('_',' ')} · {result.samples} matched origins</p>{result.missing&&<p>Missing classifiers: {result.missing.join(', ')}</p>}
   {result.summary&&<><label>Horizon <select value={horizon} onChange={v=>setHorizon(Number(v.target.value))}>{[1,2,3,4,5].map(h=><option key={h} value={h}>+{h}</option>)}</select></label>
    <div style={{overflowX:'auto'}}><table><thead><tr>{['Model','Folds','Brier gap','BUY','SELL','WAIT','Active accuracy','Net bps/signal','Positive folds','5-day net interval','Gate'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{Object.entries(result.summary).map(([k,rows])=>{const v=rows.find(a=>a.horizon===horizon),p=v?.policy;return <tr key={k}><td>{k}</td><td>{v?.folds??0}/5</td><td>{num(v?.brier_gap)}</td><td>{p?.buy??'—'}</td><td>{p?.sell??'—'}</td><td>{p?.wait??'—'}</td><td>{pct(p?.directional_accuracy)}</td><td>{num(p?.mean_net_bps)}</td><td>{v?.positive_folds??'—'}</td><td>{v?.net_interval_by_block_days?.['5']?.interval?.map(num).join(' to ')??'—'}</td><td>{v?.research_gate??'—'}</td></tr>})}</tbody></table></div>
    <details><summary>Validation weights by fold</summary><table><thead><tr><th>Fold</th>{result.members.map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{result.folds.map(f=>{const w=f.horizons.find(v=>v.horizon===horizon)?.weights;return <tr key={f.fold}><td>{f.fold}</td>{result.members.map(k=><td key={k}>{pct(w?.[k])}</td>)}</tr>})}</tbody></table></details>
    <details><summary>Signal overlap and disagreement</summary><table><thead><tr>{['Model A','Model B','Both active','Same direction','Opposite','Active overlap'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{(result.signal_overlap?.[String(horizon)]??[]).map(v=><tr key={v.a+v.b}><td>{v.a}</td><td>{v.b}</td><td>{v.both_active}</td><td>{v.same_direction}</td><td>{v.opposite_direction}</td><td>{pct(v.active_jaccard)}</td></tr>)}</tbody></table></details>
    <small>{result.note}</small>
   </>}
  </>}
 </details>;
}

function KalmanFeatureSelection(){
 const [result,setResult]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[experiment,setExperiment]=useState('ADAPTIVE_M5_H1'),[classifier,setClassifier]=useState('XGBOOST'),[cost,setCost]=useState('2'),[margin,setMargin]=useState('1'),[horizon,setHorizon]=useState(5);
 const controller=React.useRef(null);
 useEffect(()=>()=>controller.current?.abort(),[]);
 const valid=[cost,margin].every(v=>v.trim()!==''&&Number.isFinite(Number(v))&&Number(v)>=0&&Number(v)<=100);
 async function run(){
  if(!valid)return;
  controller.current?.abort();const c=new AbortController();controller.current=c;
  setBusy(true);setError('');setResult(null);
  try{
   const response=await fetch('/api/kalman-feature-selection?timeframe=M15&experiment='+encodeURIComponent(experiment)+'&classifier='+encodeURIComponent(classifier)+'&horizon='+horizon+'&cost_bps='+encodeURIComponent(cost)+'&margin_bps='+encodeURIComponent(margin),{cache:'no-store',signal:c.signal});
   if(!response.ok)throw Error('Feature selection API returned '+response.status);
   const data=await response.json();if(!c.signal.aborted)setResult(data);
  }catch(e){if(!c.signal.aborted)setError(e.message)}
  finally{if(!c.signal.aborted)setBusy(false)}
 }
 const num=v=>Number.isFinite(v)?v.toFixed(5):'—';
 const pct=v=>Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
 return <details style={{marginTop:14}}><summary>Intelligent Feature Selection V1 · M15 research</summary>
  <p>Single-group ablation selected on validation only. Full versus selected classifier on matched test origins.</p>
  <label>Experiment <select value={experiment} onChange={v=>setExperiment(v.target.value)} disabled={busy}>{['ADAPTIVE','M1','M5','H1_SHORT','M5_H1_SHORT','ADAPTIVE_M5_H1'].map(k=><option key={k}>{k}</option>)}</select></label>
  <label>Classifier <select value={classifier} onChange={v=>setClassifier(v.target.value)} disabled={busy}><option>XGBOOST</option><option>LIGHTGBM</option></select></label>
  <label>Horizon <select value={horizon} onChange={v=>setHorizon(Number(v.target.value))} disabled={busy}>{[1,2,3,4,5].map(h=><option key={h} value={h}>+{h}</option>)}</select></label>
  <label>Cost (bps) <input type="number" min="0" max="100" step=".1" value={cost} onChange={v=>setCost(v.target.value)} disabled={busy}/></label>
  <label>Margin (bps) <input type="number" min="0" max="100" step=".1" value={margin} onChange={v=>setMargin(v.target.value)} disabled={busy}/></label>
  <button type="button" disabled={busy||!valid} onClick={run}>{busy?'Evaluating ablations…':'Run feature selection'}</button>
  {error&&<p role="alert">{error}</p>}
  {result&&<><p>{result.status.replaceAll('_',' ')} · {result.samples??'—'} matched origins · {result.classifier??'—'} · +{result.horizon??'—'}</p>
   {result.summary&&<><p>Feature width: {result.feature_width} · Saved result: {result.persisted?'Yes':'No'} {result.run_id??''}</p>
    <div style={{overflowX:'auto'}}><table><thead><tr>{['Model','Folds','Brier gap','Signals','Active accuracy','Net bps/signal','Positive folds','Gate'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{Object.entries(result.summary).map(([k,v])=><tr key={k}><td>{k}</td><td>{v.folds}/5</td><td>{num(v.brier_gap)}</td><td>{v.policy.signals}</td><td>{pct(v.policy.directional_accuracy)}</td><td>{num(v.policy.mean_net_bps)}</td><td>{v.positive_folds}</td><td>{v.research_gate}</td></tr>)}</tbody></table></div>
    {result.paired&&<p>Selected minus full Brier: {num(result.paired.brier_difference)} · five-day interval: {result.paired.interval?.['5']?.interval?.map(num).join(' to ')??'—'}</p>}
    <details><summary>Fold selection, validation ablations and training correlations</summary>{result.folds.map(f=><div key={f.fold}><h4>Fold {f.fold} · {f.status} · {f.selected??'—'}</h4><p>{f.selected_groups?.join(', ')}</p><table><thead><tr><th>Variant</th><th>Validation Brier</th></tr></thead><tbody>{Object.entries(f.validation_brier??{}).sort((a,b)=>a[1]-b[1]).map(([k,v])=><tr key={k}><td>{k}</td><td>{num(v)}</td></tr>)}</tbody></table><p>Strong cross-group correlations (fit only):</p>{(f.fit_correlations??[]).map(v=><p key={v.a+v.b}>{v.a} / {v.b}: {num(v.max_abs_correlation)}</p>)}</div>)}</details>
    <small>{result.note}</small>
   </>}
  </>}
 </details>;
}

function DirectionalShadowMonitor(){
 const [data,setData]=useState(null),[error,setError]=useState('');
 useEffect(()=>{
  let stopped=false;let controller=null;let timer=null;
  async function poll(){
   controller=new AbortController();
   try{
    const response=await fetch('/api/directional-shadow',{cache:'no-store',signal:controller.signal});
    if(!response.ok)throw Error('Shadow API returned '+response.status);
    const value=await response.json();if(!stopped){setData(value);setError('')}
   }catch(e){if(!stopped){setError(e.message)}}
   finally{if(!stopped)timer=setTimeout(poll,15000)}
  }
  poll();return()=>{stopped=true;controller?.abort();clearTimeout(timer)};
 },[]);
 const num=v=>Number.isFinite(v)?v.toFixed(5):'—';
 const pct=v=>Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
 const stale=data?.monitor?.checked_at&&Date.now()-Date.parse(data.monitor.checked_at)>120000;
 return <details style={{marginTop:14}}><summary>Forward Shadow Intelligence V1 · M15 +75m · {stale?'STALE MONITOR':data?.status??'Loading'}</summary>
  <p>Research only. Forecasts are recorded before outcomes and never sent to order execution.</p>
  {error&&<p role="alert">{error}</p>}
  {data&&<><p>Worker: {data.status} · last check {data.monitor?.checked_at??'—'}</p>
   {data.version&&<><p>Model version: {data.version.id} · trained {data.version.created_at} · data cutoff {data.version.target_end}</p><p>Training origins: {data.version.metadata.samples} · feature selection: {JSON.stringify(data.version.metadata.selected)}</p></>}
   <div style={{overflowX:'auto'}}><table><thead><tr>{['Model','Issued','Pending','Evaluated','Active signals','Active accuracy','Net bps/signal','Brier','Brier change (last 50)'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{(data.stats??[]).map(v=><tr key={v.model}><td>{v.model}</td><td>{v.issued}</td><td>{v.pending}</td><td>{v.all?.n??0}</td><td>{v.all?.policy?.signals??0}</td><td>{pct(v.all?.policy?.directional_accuracy)}</td><td>{num(v.all?.policy?.mean_net_bps)}</td><td>{num(v.all?.brier)}</td><td>{num(v.current?.deterioration)}</td></tr>)}</tbody></table></div>
   <details><summary>Latest recorded cohort</summary><div style={{overflowX:'auto'}}><table><thead><tr>{['Model','Origin','Target','DOWN','NEUTRAL','UP','Research action','Expected bps','Actual'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{(data.latest??[]).map(v=><tr key={v.model}><td>{v.model}</td><td>{v.origin}</td><td>{v.target}</td>{(v.probabilities??[]).map((p,i)=><td key={i}>{pct(p)}</td>)}<td>{v.action===1?'BUY':v.action===-1?'SELL':'WAIT'}</td><td>{num(v.expected_bps)}</td><td>{num(v.actual)}</td></tr>)}</tbody></table></div></details>
   <small>Non-overlapping signal statistics per model; historical close-to-close estimates, not executed returns. Brier deterioration compares two groups of 50 evaluated forecasts within the current model version.</small>
  </>}
 </details>;
}

function KalmanBanditResearch(){
 const [data,setData]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[horizon,setHorizon]=useState(5);
 const controller=React.useRef(null);
 useEffect(()=>()=>controller.current?.abort(),[]);
 async function run(){
  controller.current?.abort();const c=new AbortController();controller.current=c;
  setBusy(true);setError('');setData(null);
  try{
   const response=await fetch('/api/kalman-bandit?timeframe=M15',{cache:'no-store',signal:c.signal});
   if(!response.ok)throw Error('Kalman bandit API returned '+response.status);
   const value=await response.json();if(!c.signal.aborted)setData(value);
  }catch(e){if(!c.signal.aborted)setError(e.message)}
  finally{if(!c.signal.aborted)setBusy(false)}
 }
 const num=v=>Number.isFinite(v)?v.toFixed(4):'—';
 const pct=v=>Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
 return <details style={{marginTop:14}}><summary>Reinforcement Learning Kalman V1 · contextual bandit research</summary>
  <p>Learn a bounded Q/R action from past forecast errors. Five purged chronological folds, static fallback, no online exploration or live promotion.</p>
  <button type="button" disabled={busy} onClick={run}>{busy?'Evaluating…':'Run contextual bandit research'}</button>
  {error&&<p role="alert">{error}</p>}
  {data&&<><p>{data.status.replaceAll('_',' ')} · {data.samples} eligible origins</p>
   {data.summary&&<><label>Horizon <select value={horizon} onChange={e=>setHorizon(Number(e.target.value))}>{[1,2,3,4,5].map(h=><option key={h} value={h}>+{h}</option>)}</select></label>
    <div style={{overflowX:'auto'}}><table><thead><tr>{['Model','Test origins','Mean MAE (bps)','Horizon MAE (USD)','Horizon MAE (bps)','Direction accuracy','Bandit minus comparator (bps)','5-day paired interval'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{Object.entries(data.summary).map(([k,v])=>{const h=v.horizons.find(x=>x.horizon===horizon),p=data.comparisons?.[k];return <tr key={k}><td>{k}</td><td>{v.n}</td><td>{num(v.mae_bps)}</td><td>{num(h?.mae)}</td><td>{num(h?.mae_bps)}</td><td>{pct(h?.direction_accuracy)}</td><td>{num(p?.mean_loss_difference_bps)}</td><td>{p?.interval?.['5']?.interval?.map(num).join(' to ')??'—'}</td></tr>})}</tbody></table></div>
    <details><summary>Q actions and fold selection</summary><p>{data.actions.map(a=>'#'+a.id+': Q='+a.q.toExponential(0)+' / R='+a.r.toExponential(0)).join(' · ')}</p><table><thead><tr>{['Fold','Test origins','Learned policy','Static action','Validation learned loss','Validation static loss','Test action counts'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{data.folds.map(f=><tr key={f.fold}><td>{f.fold}</td><td>{f.test_n}</td><td>{f.status==='RESEARCH_ONLY'?(f.learned_policy_enabled?'Enabled':'Fallback'):f.status}</td><td>{f.static_action??'—'}</td><td>{num(f.validation_bandit_loss_bps)}</td><td>{num(f.validation_static_loss_bps)}</td><td>{f.action_counts?.join(' / ')??'—'}</td></tr>)}</tbody></table></details>
    <small>{data.note}</small>
   </>}
  </>}
 </details>;
}

function KalmanQLearningResearch(){
 const [data,setData]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[horizon,setHorizon]=useState(5);
 const controller=React.useRef(null);
 useEffect(()=>()=>controller.current?.abort(),[]);
 async function run(){
  controller.current?.abort();const c=new AbortController();controller.current=c;
  setBusy(true);setError('');setData(null);
  try{
   const response=await fetch('/api/kalman-qlearning?timeframe=M15',{cache:'no-store',signal:c.signal});
   if(!response.ok)throw Error('Kalman Q-learning API returned '+response.status);
   const value=await response.json();if(!c.signal.aborted)setData(value);
  }catch(e){if(!c.signal.aborted)setError(e.message)}
  finally{if(!c.signal.aborted)setBusy(false)}
 }
 const num=v=>Number.isFinite(v)?v.toFixed(4):'—';
 const pct=v=>Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
 return <details style={{marginTop:14}}><summary>Reinforcement Learning Kalman V2 · sequential Q-learning</summary>
  <p>Preserve filter state, learn delayed rewards and penalize parameter switching. Five purged folds, frozen test policies, static fallback.</p>
  <button type="button" disabled={busy} onClick={run}>{busy?'Evaluating…':'Run sequential Q-learning research'}</button>
  {error&&<p role="alert">{error}</p>}
  {data&&<><p>{data.status.replaceAll('_',' ')} · {data.samples} eligible origins</p>
   {data.summary&&<><label>Horizon <select value={horizon} onChange={e=>setHorizon(Number(e.target.value))}>{[1,2,3,4,5].map(h=><option key={h} value={h}>+{h}</option>)}</select></label>
    <div style={{overflowX:'auto'}}><table><thead><tr>{['Model','Test origins','Mean MAE (bps)','Horizon MAE (USD)','Horizon MAE (bps)','Direction accuracy','Bandit minus comparator (bps)','5-day paired interval'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{Object.entries(data.summary).map(([k,v])=>{const h=v.horizons.find(x=>x.horizon===horizon),p=data.comparisons?.[k];return <tr key={k}><td>{k}</td><td>{v.n}</td><td>{num(v.mae_bps)}</td><td>{num(h?.mae)}</td><td>{num(h?.mae_bps)}</td><td>{pct(h?.direction_accuracy)}</td><td>{num(p?.mean_loss_difference_bps)}</td><td>{p?.interval?.['5']?.interval?.map(num).join(' to ')??'—'}</td></tr>})}</tbody></table></div>
    <details><summary>Q actions and fold selection</summary><p>{data.actions.map(a=>'#'+a.id+': Q='+a.q.toExponential(0)+' / R='+a.r.toExponential(0)).join(' · ')}</p><table><thead><tr>{['Fold','Test origins','Learned policy','Static action','Validation learned loss','Validation static loss','Test action counts','States','TD updates','Switches'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{data.folds.map(f=><tr key={f.fold}><td>{f.fold}</td><td>{f.test_n}</td><td>{f.status==='RESEARCH_ONLY'?(f.learned_policy_enabled?'Enabled':'Fallback'):f.status}</td><td>{f.static_action??'—'}</td><td>{num(f.validation_q_loss_bps)}</td><td>{num(f.validation_static_loss_bps)}</td><td>{f.action_counts?.join(' / ')??'—'}</td><td>{f.states??'—'}</td><td>{f.td_updates??'—'}</td><td>{f.switches??'—'}</td></tr>)}</tbody></table></details>
    <small>{data.note}</small>
   </>}
  </>}
 </details>;
}

function KalmanDQNResearch(){
 const [data,setData]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[horizon,setHorizon]=useState(5);
 const controller=React.useRef(null);
 useEffect(()=>()=>controller.current?.abort(),[]);
 async function run(){
  controller.current?.abort();const c=new AbortController();controller.current=c;
  setBusy(true);setError('');setData(null);
  try{
   const response=await fetch('/api/kalman-dqn?timeframe=M15',{cache:'no-store',signal:c.signal});
   if(!response.ok)throw Error('Kalman DQN API returned '+response.status);
   const value=await response.json();if(!c.signal.aborted)setData(value);
  }catch(e){if(!c.signal.aborted)setError(e.message)}
  finally{if(!c.signal.aborted)setBusy(false)}
 }
 const num=v=>Number.isFinite(v)?v.toFixed(4):'—';
 const pct=v=>Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
 return <details style={{marginTop:14}}><summary>Reinforcement Learning Kalman V3 · Double DQN</summary>
  <p>Continuous-state Double DQN, delayed replay rewards, target network and frozen test policies. Raw DQN and tabular policies are reported separately from fallback.</p>
  <button type="button" disabled={busy} onClick={run}>{busy?'Evaluating…':'Run Double DQN research'}</button>
  {error&&<p role="alert">{error}</p>}
  {data&&<><p>{data.status.replaceAll('_',' ')} · {data.samples} eligible origins</p>
   {data.summary&&<><label>Horizon <select value={horizon} onChange={e=>setHorizon(Number(e.target.value))}>{[1,2,3,4,5].map(h=><option key={h} value={h}>+{h}</option>)}</select></label>
    <div style={{overflowX:'auto'}}><table><thead><tr>{['Model','Test origins','Mean MAE (bps)','Horizon MAE (USD)','Horizon MAE (bps)','Direction accuracy','Bandit minus comparator (bps)','5-day paired interval'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{Object.entries(data.summary).map(([k,v])=>{const h=v.horizons.find(x=>x.horizon===horizon),p=data.comparisons?.[k];return <tr key={k}><td>{k}</td><td>{v.n}</td><td>{num(v.mae_bps)}</td><td>{num(h?.mae)}</td><td>{num(h?.mae_bps)}</td><td>{pct(h?.direction_accuracy)}</td><td>{num(p?.mean_loss_difference_bps)}</td><td>{p?.interval?.['5']?.interval?.map(num).join(' to ')??'—'}</td></tr>})}</tbody></table></div>
    <details><summary>Q actions and fold selection</summary><p>{data.actions.map(a=>'#'+a.id+': Q='+a.q.toExponential(0)+' / R='+a.r.toExponential(0)).join(' · ')}</p><table><thead><tr>{['Fold','Test origins','Learned policy','Static action','Validation learned loss','Validation static loss','Test action counts','Tabular states','Matured transitions','Switches','Gradient updates','Replay size','Raw action counts','Raw switches'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{data.folds.map(f=><tr key={f.fold}><td>{f.fold}</td><td>{f.test_n}</td><td>{f.status==='RESEARCH_ONLY'?(f.learned_policy_enabled?'Enabled':'Fallback'):f.status}</td><td>{f.static_action??'—'}</td><td>{num(f.validation_q_loss_bps)}</td><td>{num(f.validation_static_loss_bps)}</td><td>{f.action_counts?.join(' / ')??'—'}</td><td>{f.states??'—'}</td><td>{f.td_updates??'—'}</td><td>{f.switches??'—'}</td><td>{f.gradient_updates??'—'}</td><td>{f.replay_size??'—'}</td><td>{f.raw_action_counts?.join(' / ')??'—'}</td><td>{f.raw_switches??'—'}</td></tr>)}</tbody></table></details>
    <small>{data.note}</small>
   </>}
  </>}
 </details>;
}

function KalmanDQNV4Research(){
 const [data,setData]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[horizon,setHorizon]=useState(5);
 const controller=React.useRef(null);
 useEffect(()=>()=>controller.current?.abort(),[]);
 async function run(){
  controller.current?.abort();const c=new AbortController();controller.current=c;
  setBusy(true);setError('');setData(null);
  try{
   const response=await fetch('/api/kalman-dqn/v4?timeframe=M15',{cache:'no-store',signal:c.signal});
   if(!response.ok)throw Error('Kalman DQN V4 API returned '+response.status);
   const value=await response.json();if(!c.signal.aborted)setData(value);
  }catch(e){if(!c.signal.aborted)setError(e.message)}
  finally{if(!c.signal.aborted)setBusy(false)}
 }
 const num=v=>Number.isFinite(v)?v.toFixed(4):'—';
 const pct=v=>Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
 return <details style={{marginTop:14}}><summary>Reinforcement Learning Kalman V4 · multi-action control</summary>
  <p>Learn Q, trend damping and blending toward the last price. Compare with V3, expanded static controls and naive baseline. Research only.</p>
  <button type="button" disabled={busy} onClick={run}>{busy?'Evaluating…':'Run multi-action DQN research'}</button>
  {error&&<p role="alert">{error}</p>}
  {data&&<><p>{data.status.replaceAll('_',' ')} · {data.samples} eligible origins</p>
   {data.summary&&<><label>Horizon <select value={horizon} onChange={e=>setHorizon(Number(e.target.value))}>{[1,2,3,4,5].map(h=><option key={h} value={h}>+{h}</option>)}</select></label>
    <div style={{overflowX:'auto'}}><table><thead><tr>{['Model','Test origins','Mean MAE (bps)','Horizon MAE (USD)','Horizon MAE (bps)','Direction accuracy','Bandit minus comparator (bps)','5-day paired interval'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{Object.entries(data.summary).map(([k,v])=>{const h=v.horizons.find(x=>x.horizon===horizon),p=data.comparisons?.[k];return <tr key={k}><td>{k}</td><td>{v.n}</td><td>{num(v.mae_bps)}</td><td>{num(h?.mae)}</td><td>{num(h?.mae_bps)}</td><td>{pct(h?.direction_accuracy)}</td><td>{num(p?.mean_loss_difference_bps)}</td><td>{p?.interval?.['5']?.interval?.map(num).join(' to ')??'—'}</td></tr>})}</tbody></table></div>
    <details><summary>Q actions and fold selection</summary><p>{data.actions.map(a=>'#'+a.id+': Q='+a.q.toExponential(0)+' / R='+a.r.toExponential(0)+' / damping='+a.damping+' / blend='+a.blend).join(' · ')}</p><table><thead><tr>{['Fold','Test origins','Learned policy','Static action','Validation learned loss','Validation original static loss','Expanded static loss','Naive loss','Test action counts','State features','Matured transitions','Switches','Gradient updates','Replay size','Raw action counts','Raw switches'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{data.folds.map(f=><tr key={f.fold}><td>{f.fold}</td><td>{f.test_n}</td><td>{f.status==='RESEARCH_ONLY'?(f.learned_policy_enabled?'Enabled':'Fallback'):f.status}</td><td>{f.static_action??'—'}</td><td>{num(f.validation_q_loss_bps)}</td><td>{num(f.validation_static_loss_bps)}</td><td>{num(f.validation_v4_static_loss_bps)}</td><td>{num(f.validation_naive_loss_bps)}</td><td>{f.action_counts?.join(' / ')??'—'}</td><td>{f.states??'—'}</td><td>{f.td_updates??'—'}</td><td>{f.switches??'—'}</td><td>{f.gradient_updates??'—'}</td><td>{f.replay_size??'—'}</td><td>{f.raw_action_counts?.join(' / ')??'—'}</td><td>{f.raw_switches??'—'}</td></tr>)}</tbody></table></details>
    <small>{data.note}</small>
   </>}
  </>}
 </details>;
}

function KalmanDQNV5Research(){
 const [data,setData]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[cost,setCost]=useState('2');
 const controller=React.useRef(null);
 useEffect(()=>()=>controller.current?.abort(),[]);
 const valid=cost.trim()!==''&&Number.isFinite(Number(cost))&&Number(cost)>=0&&Number(cost)<=100;
 async function run(){
  if(!valid)return;
  controller.current?.abort();const c=new AbortController();controller.current=c;
  setBusy(true);setError('');setData(null);
  try{
   const response=await fetch('/api/kalman-dqn/v5?timeframe=M15&cost_bps='+encodeURIComponent(cost),{cache:'no-store',signal:c.signal});
   if(!response.ok)throw Error('Kalman V5 API returned '+response.status);
   const value=await response.json();if(!c.signal.aborted)setData(value);
  }catch(e){if(!c.signal.aborted)setError(e.message)}
  finally{if(!c.signal.aborted)setBusy(false)}
 }
 const num=v=>Number.isFinite(v)?v.toFixed(4):'—';
 const pct=v=>Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
 return <details style={{marginTop:14}}><summary>Reinforcement Learning Kalman V5 · selective directional intelligence</summary>
  <p>Three fixed seeds, multi-objective delayed reward, validation-only thresholds and non-overlapping 75-minute research decisions. No live execution.</p>
  <label>Assumed round-trip cost (bps) <input type="number" min="0" max="100" step=".1" value={cost} onChange={e=>setCost(e.target.value)} disabled={busy}/></label>
  <button type="button" disabled={busy||!valid} onClick={run}>{busy?'Evaluating three seeds…':'Run V5 research'}</button>
  {error&&<p role="alert">{error}</p>}
  {data&&<><p>{data.status.replaceAll('_',' ')} · {data.samples} eligible origins · cost {data.cost_bps??'—'} bps · seeds {data.seeds?.join(', ')}</p>
   {data.summary&&<><div style={{overflowX:'auto'}}><table><thead><tr>{['Model','Origins','BUY','SELL','WAIT','Coverage','Active accuracy','Net bps/signal','Net bps/origin','Price MAE bps','Positive folds','Gate'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{Object.entries(data.summary).map(([k,v])=>{const p=v.policy;return <tr key={k}><td>{k}</td><td>{p.n}</td><td>{p.buy}</td><td>{p.sell}</td><td>{p.wait}</td><td>{pct(p.coverage)}</td><td>{pct(p.directional_accuracy)}</td><td>{num(p.mean_net_bps)}</td><td>{num(p.mean_net_bps_per_origin)}</td><td>{num(v.mae_bps)}</td><td>{v.positive_folds}</td><td>{v.research_gate}</td></tr>})}</tbody></table></div>
    <details><summary>Validation and seed diagnostics</summary>{data.folds.map(f=><div key={f.fold}><h4>Fold {f.fold} · {f.status} · {f.enabled?'Enabled':'WAIT / unavailable'}</h4><p>Validation net bps/origin: {JSON.stringify(f.validation_net_per_origin??{})}</p><p>Thresholds: {JSON.stringify(f.thresholds??{})}</p>{(f.seeds??[]).map(v=><p key={v.seed}>Seed {v.seed} · {v.updates} updates · {v.replay_size} replay transitions · actions {v.action_counts.join(' / ')}</p>)}</div>)}</details>
    <details><summary>Cost sensitivity and five-day intervals</summary>{Object.entries(data.summary).map(([k,v])=><p key={k}>{k}: {v.net_interval?.['5']?.interval?.map(num).join(' to ')??'—'} · {(v.cost_sensitivity??[]).map(c=>c.cost_bps+' bps: '+num(c.mean_net_bps_per_origin)).join(' | ')}</p>)}</details>
    <small>{data.note}</small>
   </>}
  </>}
 </details>;
}

function useKalmanRLForward(timeframe){
 const [data,setData]=useState(null),[error,setError]=useState('');
 useEffect(()=>{
  setData(null);setError('');
  if(timeframe!=="M15")return;
  const c=new AbortController();let pending=false;
  async function poll(){
   if(pending||c.signal.aborted)return;pending=true;
   try{
    const response=await fetch('/api/kalman-rl-forward?timeframe=M15',{cache:'no-store',signal:AbortSignal.any([c.signal,AbortSignal.timeout(10000)])});
    if(!response.ok)throw Error('RL forward API returned '+response.status);
    const value=await response.json();
    if(!c.signal.aborted){if(value.timeframe!=="M15")throw Error('Unexpected timeframe');setData(value);setError('')}
   }catch(e){if(!c.signal.aborted){setData(null);setError(e.message)}}finally{pending=false}
  }
  poll();const timer=setInterval(poll,15000);
  return()=>{c.abort();clearInterval(timer)};
 },[timeframe]);
 return {data,error};
}
const RL_FORWARD_MODELS=[['DQN_V4','DQN V4','#a78bfa'],['DQN_V5','DQN V5','#f59e0b'],['ORIGINAL','Original Kalman','#76a5ef'],['ADAPTIVE','Adaptive Kalman','#20c997'],['LAST_PRICE','Last price','#8996a9'],['RIDGE_RECORDED','Recorded Ridge','#ec4899']];
function KalmanRLForwardPanel({data,error,currentReady,showRL,setShowRL}){
 const [open,setOpen]=useState(()=>{try{return localStorage.getItem('kalman-rl-forward-open')!=='0'}catch{return true}});
 const [horizon,setHorizon]=useState(5),[paired,setPaired]=useState(false);
 const monitor=data?.monitor,artifact=data?.latest_artifact,rows=data?.latest??[];
 const age=monitor?.checked_at?(Date.now()-Date.parse(monitor.checked_at))/1000:null;
 const status=error?'API unavailable':!data?'Loading':Number.isFinite(age)&&age>60?'Worker heartbeat stale':(monitor?.status??data.status??'Unknown').replaceAll('_',' ');
 const group=data?.stats?.find(v=>v.horizon===horizon);
 const metrics=paired?group?.ridge_matched:group?.models;
 const pct=v=>Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
 const num=v=>Number.isFinite(v)?v.toFixed(3):'—';
 const hist=artifact?.diagnostic_mae_bps;
 const last=rows[0];
 const points=[...rows.flatMap(r=>[r.reference,r.actual,r.predictions?.DQN_V4,r.predictions?.DQN_V5])].filter(v=>Number.isFinite(v)&&v>0);
 const lo=points.length?Math.min(...points):0,hi=points.length?Math.max(...points):1,pad=Math.max((hi-lo)*.12,hi*.00005,.01);
 const x=h=>35+78*h,y=p=>15+125*(hi+pad-p)/(hi-lo+2*pad);
 const actualPath=rows.reduce((acc,r)=>Number.isFinite(r.actual)?[...acc,(acc.length&&acc.at(-1).h===r.horizon-1?'L':'M')+x(r.horizon)+','+y(r.actual)]:acc,[]);
 const paths=(key)=>'M'+x(0)+','+y(last.reference)+' '+rows.map(r=>Number.isFinite(r.predictions?.[key])?'L'+x(r.horizon)+','+y(r.predictions[key]):'').join(' ');
 return <details open={open} onToggle={e=>{const value=e.currentTarget.open;setOpen(value);try{localStorage.setItem('kalman-rl-forward-open',value?'1':'0')}catch{}}} style={{margin:'14px 0',padding:'12px 0',borderTop:'1px solid #354154'}}>
  <summary>RL Live Forecast Intelligence V1 · M15 · {status}</summary>
  <p>Frozen shadow models only. Forecasts are recorded before outcomes. No live trading or automatic promotion.</p>
  {error&&<p role="alert">{error}</p>}
  <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(170px,1fr))',gap:10,margin:'12px 0'}}>
   <div className="metric"><small>Worker status</small><strong style={{fontSize:16}}>{status}</strong><small>{monitor?.checked_at?new Date(monitor.checked_at).toLocaleString():'No heartbeat'}</small></div>
   <div className="metric"><small>Saved artifact</small><strong>{artifact?'Saved':'Waiting'}</strong><small>{artifact?.samples??0} historical samples</small></div>
   <div className="metric"><small>Recorded origins · latest cohort</small><strong>{data?.recorded_origins??0}</strong><small>{data?.pending_horizons??0} unresolved horizons</small></div>
   <div className="metric"><small>Current forecast</small><strong style={{fontSize:16}}>{currentReady?'Ready':'Unavailable'}</strong><small>Verified current origin only</small></div>
  </div>
  {Number.isFinite(monitor?.available)&&<div><small>Contiguous live candles: {monitor.available} / {monitor.required??40} minimum</small><progress style={{display:'block',width:'100%',height:8,margin:'5px 0'}} max={monitor.required??40} value={Math.min(monitor.available,monitor.required??40)}/></div>}
  {artifact&&<small style={{display:'block'}}>Latest saved artifact: {artifact.id.slice(0,12)} · {new Date(artifact.created_at).toLocaleString()} · historical diagnostic MAE: V4 {num(hist?.['kalman-dqn-v4'])}, V5 {num(hist?.['kalman-dqn-v5'])}, last price {num(hist?.last_price)} bps</small>}
  <label style={{display:'block',margin:'12px 0'}}><input type="checkbox" checked={showRL} onChange={e=>setShowRL(e.target.checked)}/> Show current recorded DQN V4 / V5 on main forecast chart</label>
  {!currentReady&&<small>Overlay remains hidden until all five prices match the current verified origin and reference.</small>}
  <h3>Forward accuracy by candle</h3>
  <div style={{display:'flex',gap:12,flexWrap:'wrap',alignItems:'center'}}><label>Horizon <select value={horizon} onChange={e=>setHorizon(Number(e.target.value))}>{[1,2,3,4,5].map(h=><option key={h} value={h}>+{h} · {h*15} min</option>)}</select></label><label><input type="checkbox" checked={paired} onChange={e=>setPaired(e.target.checked)}/> Matched Ridge subset</label></div>
  <div style={{overflowX:'auto'}}><table><thead><tr>{['Model','Completed','Price MAE','MAE bps','All-direction accuracy','Active accuracy','Coverage'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{RL_FORWARD_MODELS.filter(([key])=>paired||key!=='RIDGE_RECORDED').map(([key,label,color])=>{const m=metrics?.[key];return <tr key={key}><td style={{color}}>{label}</td><td>{m?.n??0}</td><td>{num(m?.mae)}</td><td>{num(m?.mae_bps)}</td><td>{pct(m?.direction_accuracy)}</td><td>{pct(m?.active_accuracy)}</td><td>{pct(m?.coverage)}</td></tr>})}</tbody></table></div>
  <small>Direction is measured relative to the origin close. Active accuracy excludes flat predictions; coverage is the non-flat fraction. Overlapping forecasts are descriptive, not independent evidence. Missing outcomes are not counted as failures.</small>
  {last&&<><h3>Latest recorded cohort · {currentReady?'Current':'Historical / not current'}</h3><small>Origin {new Date(last.origin).toLocaleString()} · issued {new Date(last.issued_at).toLocaleString()} · artifact {last.artifact_id?.slice(0,12)}</small>
   {points.length>0&&<svg viewBox="0 0 510 175" width="100%" role="img" aria-label="Recorded RL predicted and actual closing prices">
    {[0,1,2].map(i=>{const p=hi+pad-(hi-lo+2*pad)*i/2;return <g key={i}><line x1="35" x2="425" y1={y(p)} y2={y(p)} stroke="#354154" strokeDasharray="3 5"/><text x="435" y={y(p)+4} fontSize="10" fill="#8996a9">{fmt(p)}</text></g>})}
    {RL_FORWARD_MODELS.slice(0,2).map(([key,label,color])=><path key={key} d={paths(key)} stroke={color} fill="none" strokeWidth="2"><title>{label}</title></path>)}
    {rows.map(r=>Number.isFinite(r.actual)&&<circle key={r.horizon} cx={x(r.horizon)} cy={y(r.actual)} r="3" fill="#20c997"><title>Actual +{r.horizon}: {fmt(r.actual)}</title></circle>)}
    {rows.filter(r=>Number.isFinite(r.actual)).map(r=>{const prev=r.horizon===1?last.reference:rows.find(v=>v.horizon===r.horizon-1)?.actual;return Number.isFinite(prev)&&<line key={'actual-'+r.horizon} x1={x(r.horizon-1)} y1={y(prev)} x2={x(r.horizon)} y2={y(r.actual)} stroke="#20c997" strokeWidth="2"/>})}
    {[0,1,2,3,4,5].map(h=><text key={h} x={x(h)} y="160" fill="#8996a9" textAnchor="middle" fontSize="10">{h===0?'Origin':'+'+h}</text>)}
   </svg>}
   <small style={{display:'block'}}>V4 · purple | V5 · amber | Actual · green. Actuals appear only after verification.</small>
   <div style={{overflowX:'auto'}}><table><thead><tr>{['Horizon','Target','DQN V4','DQN V5','Actual','V4 absolute error','V5 absolute error'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{rows.map(r=><tr key={r.horizon}><td>+{r.horizon}</td><td>{new Date(r.target).toLocaleTimeString()}</td><td>{fmt(r.predictions?.DQN_V4)}</td><td>{fmt(r.predictions?.DQN_V5)}</td><td>{Number.isFinite(r.actual)?fmt(r.actual):'Pending'}</td><td>{Number.isFinite(r.actual)&&Number.isFinite(r.predictions?.DQN_V4)?fmt(Math.abs(r.predictions.DQN_V4-r.actual)):'—'}</td><td>{Number.isFinite(r.actual)&&Number.isFinite(r.predictions?.DQN_V5)?fmt(Math.abs(r.predictions.DQN_V5-r.actual)):'—'}</td></tr>)}</tbody></table></div>
  </>}
  {!last&&<p>No recorded forecast yet. The worker will issue one only when the history and artifact checks pass.</p>}
 </details>;
}

function KalmanResidualV6Research(){
 const [data,setData]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[horizon,setHorizon]=useState(5);
 const controller=React.useRef(null);
 useEffect(()=>()=>controller.current?.abort(),[]);
 async function run(){
  controller.current?.abort();const c=new AbortController();controller.current=c;
  setBusy(true);setError('');setData(null);
  try{
   const response=await fetch('/api/kalman-dqn/v6?timeframe=M15',{cache:'no-store',signal:c.signal});
   if(!response.ok)throw Error('V6 API returned '+response.status);
   const v=await response.json();if(!c.signal.aborted)setData(v);
  }catch(e){if(!c.signal.aborted)setError(e.message)}finally{if(!c.signal.aborted)setBusy(false)}
 }
 const num=v=>Number.isFinite(v)?v.toFixed(3):'—';
 const pct=v=>Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
 return <details style={{marginTop:14}}><summary>Reinforcement Learning Kalman V6 · horizon-specific residual correction</summary>
  <p>Contextual reward learning: ten correction actions per horizon, with separate residual fitting, reward fitting, validation and purged walk-forward tests. No sequential DQN or live promotion.</p>
  <button type="button" disabled={busy} onClick={run}>{busy?'Evaluating residual actions…':'Run V6 research'}</button>
  {error&&<p role="alert">{error}</p>}
  {data&&<><p>{data.status.replaceAll('_',' ')} · {data.samples} eligible origins · {data.bars} candles</p>
   {Object.keys(data.summary??{}).length>0&&<>
    <label>Forecast horizon <select value={horizon} onChange={e=>setHorizon(Number(e.target.value))}>{[1,2,3,4,5].map(h=><option key={h} value={h}>+{h} · {h*15} min</option>)}</select></label>
    <div style={{overflowX:'auto'}}><table><thead><tr>{['Model','Origins','Mean 5-candle MAE bps','Selected MAE bps','Price MAE','Direction accuracy','Active accuracy','Coverage'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{Object.entries(data.summary).map(([k,v])=>{const h=v.horizons[horizon-1];return <tr key={k}><td>{k}</td><td>{v.n}</td><td>{num(v.mae_bps)}</td><td>{num(h.mae_bps)}</td><td>{num(h.mae)}</td><td>{pct(h.direction_accuracy)}</td><td>{pct(h.active_accuracy)}</td><td>{pct(h.coverage)}</td></tr>})}</tbody></table></div>
    <details><summary>Validation gate and correction actions</summary>{data.folds.map(f=><div key={f.fold}><h4>Fold {f.fold} · {f.status}</h4><small>Fit {f.fit_n} · Reward fit {f.reward_fit_n} · Validation {f.validation_n} · Test {f.test_n}</small>{f.enabled&&<><p>Selected horizon: {f.enabled[horizon-1]?'Learned correction':'Fallback · '+f.fallback[horizon-1]} · validation raw {num(f.validation_raw_mae_bps[horizon-1])} vs best {num(f.validation_best_mae_bps[horizon-1])} bps</p><p>{data.actions.map((a,i)=>a+': '+f.action_counts[horizon-1][i]).join(' | ')}</p></>}</div>)}</details>
    <details><summary>Paired error differences · negative is better</summary>{Object.entries(data.comparisons??{}).map(([k,v])=><p key={k}>{k} · overall {num(v.mean_loss_difference_bps)} bps · selected horizon {num(v.horizon_loss_difference_bps[horizon-1])} bps · five-day interval {v.interval?.['5']?.interval?.map(num).join(' to ')??'Insufficient blocks'}</p>)}</details>
   </>}
   <small>{data.note}</small>
  </>}
 </details>;
}

function KalmanResidualV7Research(){
 const [data,setData]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[horizon,setHorizon]=useState(5),[cost,setCost]=useState('2');
 const controller=React.useRef(null);
 useEffect(()=>()=>controller.current?.abort(),[]);
 const valid=cost.trim()!==''&&Number.isFinite(Number(cost))&&Number(cost)>=0&&Number(cost)<=100;
 async function run(){
  if(!valid)return;
  controller.current?.abort();const c=new AbortController();controller.current=c;
  setBusy(true);setError('');setData(null);
  try{
   const response=await fetch('/api/kalman-dqn/v7?timeframe=M15&cost_bps='+encodeURIComponent(cost),{cache:'no-store',signal:c.signal});
   if(!response.ok)throw Error('V7 API returned '+response.status);
   const v=await response.json();if(!c.signal.aborted)setData(v);
  }catch(e){if(!c.signal.aborted)setError(e.message)}finally{if(!c.signal.aborted)setBusy(false)}
 }
 const num=v=>Number.isFinite(v)?v.toFixed(3):'—';
 const pct=v=>Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
 return <details style={{marginTop:14}}><summary>Reinforcement Learning Kalman V7 · directional residual reward</summary>
  <p>Direction 40% · price error 35% · magnitude 15% · cost-adjusted movement 10%. Contextual reward learning using OHLCV, regime and closed M5/H1 features; no automatic execution.</p>
  <label>Assumed round-trip cost (bps) <input type="number" min="0" max="100" step=".1" value={cost} disabled={busy} onChange={e=>setCost(e.target.value)}/></label>
  <button type="button" disabled={busy||!valid} onClick={run}>{busy?'Evaluating V7…':'Run V7 research'}</button>
  {error&&<p role="alert">{error}</p>}
  {data&&<><p>{data.status.replaceAll('_',' ')} · {data.samples} eligible origins · {data.bars} candles · cost {data.cost_bps??cost} bps</p>
   <small>Available closed context: M5 {data.context_available?.M5??0} · H1 {data.context_available?.H1??0}. Missing context represented explicitly.</small>
   {Object.keys(data.summary??{}).length>0&&<>
    <label>Forecast horizon <select value={horizon} onChange={e=>setHorizon(Number(e.target.value))}>{[1,2,3,4,5].map(h=><option key={h} value={h}>+{h} · {h*15} min</option>)}</select></label>
    <div style={{overflowX:'auto'}}><table><thead><tr>{['Model','Origins','Mean 5-candle MAE bps','Selected MAE bps','Direction accuracy','Active accuracy','Coverage','Reward','Nonoverlap signals','Net bps/origin'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{Object.entries(data.summary).map(([k,v])=>{const h=v.horizons[horizon-1];return <tr key={k}><td>{k}</td><td>{v.n}</td><td>{num(v.mae_bps)}</td><td>{num(h.mae_bps)}</td><td>{pct(h.direction_accuracy)}</td><td>{pct(h.active_accuracy)}</td><td>{pct(h.coverage)}</td><td>{num(h.reward)}</td><td>{h.nonoverlap?.signals??0}</td><td>{num(h.nonoverlap?.mean_net_bps_per_origin)}</td></tr>})}</tbody></table></div>
    <details><summary>Validation gate and correction actions</summary>{data.folds.map(f=><div key={f.fold}><h4>Fold {f.fold} · {f.status}</h4><small>Fit {f.fit_n} · Reward fit {f.reward_fit_n} · Validation {f.validation_n} · Test {f.test_n}</small>{f.enabled&&<><p>Selected horizon: {f.enabled[horizon-1]?'Learned correction':'Fallback · '+f.fallback[horizon-1]} · validation reward {num(f.validation_reward_raw[horizon-1])} vs best {num(f.validation_reward_best[horizon-1])}</p><p>{data.actions.map((a,i)=>a+': '+f.action_counts[horizon-1][i]).join(' | ')}</p></>}</div>)}</details>
    <details><summary>Paired V7 gated differences</summary>{Object.entries(data.comparisons??{}).map(([k,v])=><p key={k}>{k} · direction change {num(100*v.direction_difference[horizon-1])} percentage points · MAE difference {num(v.mae_difference_bps[horizon-1])} bps · reward difference {num(v.reward_difference[horizon-1])} · +75 min five-day directional interval {v.direction_75m_interval?.['5']?.interval?.map(pct).join(' to ')??'Insufficient blocks'}</p>)}</details>
   </>}
   <small>{data.note}</small>
  </>}
 </details>;
}

function KalmanResidualV8Research(){
 const [data,setData]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[horizon,setHorizon]=useState(5),[cost,setCost]=useState('2');
 const [regime,setRegime]=useState('ALL');
 const controller=React.useRef(null);
 useEffect(()=>()=>controller.current?.abort(),[]);
 const valid=cost.trim()!==''&&Number.isFinite(Number(cost))&&Number(cost)>=0&&Number(cost)<=100;
 async function run(){
  if(!valid)return;
  controller.current?.abort();const c=new AbortController();controller.current=c;
  setBusy(true);setError('');setData(null);
  try{
   const response=await fetch('/api/kalman-dqn/v8?timeframe=M15&cost_bps='+encodeURIComponent(cost),{cache:'no-store',signal:c.signal});
   if(!response.ok)throw Error('V8 API returned '+response.status);
   const v=await response.json();if(!c.signal.aborted)setData(v);
  }catch(e){if(!c.signal.aborted)setError(e.message)}finally{if(!c.signal.aborted)setBusy(false)}
 }
 const num=v=>Number.isFinite(v)?v.toFixed(3):'—';
 const pct=v=>Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
 return <details style={{marginTop:14}}><summary>Reinforcement Learning Kalman V8 · regime-specific reward specialists</summary>
  <p>Five causal market regimes, matched global V6/V7 policies and local majority/static baselines. Specialists require 150 reward-fit and 50 validation origins. No automatic execution.</p>
  <label>Assumed round-trip cost (bps) <input type="number" min="0" max="100" step=".1" value={cost} disabled={busy} onChange={e=>setCost(e.target.value)}/></label>
  <button type="button" disabled={busy||!valid} onClick={run}>{busy?'Evaluating V8…':'Run V8 research'}</button>
  {error&&<p role="alert">{error}</p>}
  {data&&<><p>{data.status.replaceAll('_',' ')} · {data.samples} eligible origins · {data.bars} candles · cost {data.cost_bps??cost} bps</p>
   <small>Available closed context: M5 {data.context_available?.M5??0} · H1 {data.context_available?.H1??0}. Missing context represented explicitly.</small>
   {Object.keys(data.summary??{}).length>0&&<>
    <label>Forecast horizon <select value={horizon} onChange={e=>setHorizon(Number(e.target.value))}>{[1,2,3,4,5].map(h=><option key={h} value={h}>+{h} · {h*15} min</option>)}</select></label>
    <label style={{marginLeft:12}}>Market regime <select value={regime} onChange={e=>setRegime(e.target.value)}>{['ALL','BULLISH_TREND','BEARISH_TREND','RANGE_BOUND','HIGH_VOLATILITY','VOLATILITY_COMPRESSION'].map(k=><option key={k} value={k}>{k.replaceAll('_',' ')}</option>)}</select></label>
    <div style={{overflowX:'auto'}}><table><thead><tr>{['Model','Origins','Mean 5-candle MAE bps','Selected MAE bps','Direction accuracy','Active accuracy','Coverage','Reward','Nonoverlap signals','Net bps/origin'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{Object.entries(data.summary).map(([k,v])=>{const selected=regime==='ALL'?v:v.regimes?.[regime];if(!selected)return null;const h=selected.horizons[horizon-1];return <tr key={k}><td>{k}</td><td>{selected.n}</td><td>{num(selected.mae_bps)}</td><td>{num(h.mae_bps)}</td><td>{pct(h.direction_accuracy)}</td><td>{pct(h.active_accuracy)}</td><td>{pct(h.coverage)}</td><td>{num(h.reward)}</td><td>{h.nonoverlap?.signals??0}</td><td>{num(h.nonoverlap?.mean_net_bps_per_origin)}</td></tr>})}</tbody></table></div>
    <details><summary>Specialist selection and minimum samples</summary>{data.folds.map(f=><div key={f.fold}><h4>Fold {f.fold} · {f.status}</h4><small>Fit {f.fit_n} · Reward fit {f.reward_fit_n} · Validation {f.validation_n} · Test {f.test_n}</small>{Object.entries(f.regimes??{}).filter(([k])=>regime==='ALL'||regime===k).map(([k,v])=>{const h=v.horizons[horizon-1];return <p key={k}>{k.replaceAll('_',' ')} · reward fit {v.reward_fit_n} · validation {v.validation_n} · test {v.test_n} · {h.eligible?'Eligible':'Insufficient specialist samples'} · selected {h.selected} · reward {num(h.validation_reward)} · specialist reward {num(h.specialist_validation_reward)}</p>})}</div>)}</details>
    <details><summary>Paired V8 gated differences · all regimes</summary>{Object.entries(data.comparisons??{}).map(([k,v])=><p key={k}>{k} · direction change {num(100*v.direction_difference[horizon-1])} percentage points · MAE difference {num(v.mae_difference_bps[horizon-1])} bps · reward difference {num(v.reward_difference[horizon-1])} · +75 min five-day directional interval {v.direction_75m_interval?.['5']?.interval?.map(pct).join(' to ')??'Insufficient blocks'}</p>)}</details>
   </>}
   <small>{data.note}</small>
  </>}
 </details>;
}

function KalmanOnlineV9(){
 const [data,setData]=useState(null),[error,setError]=useState(''),[horizon,setHorizon]=useState(5),[cohort,setCohort]=useState('CORE'),[post,setPost]=useState(true);
 const [open,setOpen]=useState(()=>{try{return localStorage.getItem('kalman-online-v9-open')==='1'}catch{return false}});
 useEffect(()=>{
  if(!open)return;
  const c=new AbortController();let pending=false;
  async function poll(){
   if(pending||c.signal.aborted)return;pending=true;
   try{const response=await fetch('/api/kalman-online/v9?timeframe=M15',{cache:'no-store',signal:AbortSignal.any([c.signal,AbortSignal.timeout(10000)])});
    if(!response.ok)throw Error('V9 API returned '+response.status);
    const v=await response.json();if(!c.signal.aborted){setData(v);setError('')}
   }catch(e){if(!c.signal.aborted){setData(null);setError(e.message)}}finally{pending=false}
  }
  poll();const timer=setInterval(poll,15000);return()=>{c.abort();clearInterval(timer)};
 },[open]);
 const group=data?.cohorts?.[cohort],h=group?.horizons?.find(v=>v.horizon===horizon);
 const num=v=>Number.isFinite(v)?v.toFixed(3):'—',pct=v=>Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
 const minimum=data?.minimum_completed??30;
 const age=data?.monitor?.checked_at?(Date.now()-Date.parse(data.monitor.checked_at))/1000:null;
 const status=error?'API unavailable':!data?'Loading':Number.isFinite(age)&&age>60?'Worker heartbeat stale':(data.monitor?.status??data.status??'Unknown').replaceAll('_',' ');
 return <details open={open} onToggle={e=>{const v=e.currentTarget.open;setOpen(v);try{localStorage.setItem('kalman-online-v9-open',v?'1':'0')}catch{}}} style={{marginTop:14}}>
  <summary>Reinforcement Learning Kalman V9 · forward adaptive expert weighting</summary>
  <p>Online learning from completed recorded forecasts only. No live execution. Core and Ridge-matched cohorts have independent states.</p>
  {error&&<p role="alert">{error}</p>}
  <p>{status} · artifact {data?.artifact_id?.slice(0,12)??'Waiting'} · {group?.recorded_origins??0} recorded origins · {group?.pending_horizons??0} unresolved horizons</p>
  <div style={{display:'flex',gap:12,flexWrap:'wrap'}}><label>Expert cohort <select value={cohort} onChange={e=>setCohort(e.target.value)}><option value="CORE">Core · 5 experts</option><option value="RIDGE_MATCHED">Matched Ridge · 6 experts</option></select></label><label>Horizon <select value={horizon} onChange={e=>setHorizon(Number(e.target.value))}>{[1,2,3,4,5].map(v=><option key={v} value={v}>+{v} · {v*15} min</option>)}</select></label></div>
  <p>Completed source outcomes: {h?.learned_n??0} / {minimum} warmup · {h?.learned_n>=minimum?'Adaptive weights enabled':'Equal-weight warmup'}</p>
  <progress style={{width:'100%'}} max={minimum} value={Math.min(h?.learned_n??0,minimum)}/>
  <h3>Next-forecast weights</h3>
  {Object.entries(h?.next_weights??{}).map(([k,w])=><div key={k} style={{margin:'8px 0'}}><small>{k} · {pct(w)} · recent MAE {num(h?.diagnostics?.[k]?.recent_mae_bps)} bps · lifetime MAE {num(h?.diagnostics?.[k]?.long_term_mae_bps)} bps</small><progress style={{display:'block',width:'100%',height:8}} max={1} value={w}/></div>)}
  <h3>Matched forward performance</h3>
  <label><input type="checkbox" checked={post} onChange={e=>setPost(e.target.checked)}/> Only forecasts issued after learning warmup</label>
  <div style={{overflowX:'auto'}}><table><thead><tr>{['Model','Completed','Price MAE','MAE bps','Direction accuracy','Active accuracy','Coverage'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{Object.entries((post?h?.post_warmup_metrics:h?.metrics)??{}).map(([k,m])=><tr key={k}><td>{k}</td><td>{m.n}</td><td>{num(m.mae)}</td><td>{num(m.mae_bps)}</td><td>{pct(m.direction_accuracy)}</td><td>{pct(m.active_accuracy)}</td><td>{pct(m.coverage)}</td></tr>)}</tbody></table></div>
  {h?.latest&&<><h3>Latest recorded +{horizon} forecast</h3><p>Origin {new Date(h.latest.origin).toLocaleString()} · issued {new Date(h.latest.issued_at).toLocaleString()} · target {new Date(h.latest.target).toLocaleString()} · {h.latest.learned_n} outcomes known at issuance</p><p>Adaptive {num(h.latest.predictions.V9_ADAPTIVE)} · equal-weight {num(h.latest.predictions.EQUAL_WEIGHT)} · actual {num(h.latest.actual)}</p></>}
  <details><summary>Post-warmup paired error differences</summary>{Object.entries(h?.comparisons??{}).map(([k,v])=><p key={k}>{k}: {num(v.mean_delta_bps)} bps · five-day interval {v.interval?.['5']?.interval?.map(num).join(' to ')??'Insufficient blocks'}</p>)}<small>Negative differences favor V9.</small></details>
  <small>{data?.note}</small>
 </details>;
}

function KalmanOnlineV10(){
 const [data,setData]=useState(null),[error,setError]=useState(''),[horizon,setHorizon]=useState(5),[cohort,setCohort]=useState('CORE'),[post,setPost]=useState(true),[scope,setScope]=useState('GLOBAL');
 const [open,setOpen]=useState(()=>{try{return localStorage.getItem('kalman-online-v10-open')==='1'}catch{return false}});
 useEffect(()=>{
  if(!open)return;
  const c=new AbortController();let pending=false;
  async function poll(){
   if(pending||c.signal.aborted)return;pending=true;
   try{const response=await fetch('/api/kalman-online/v10?timeframe=M15',{cache:'no-store',signal:AbortSignal.any([c.signal,AbortSignal.timeout(10000)])});
    if(!response.ok)throw Error('V10 API returned '+response.status);
    const v=await response.json();if(!c.signal.aborted){setData(v);setError('')}
   }catch(e){if(!c.signal.aborted){setData(null);setError(e.message)}}finally{pending=false}
  }
  poll();const timer=setInterval(poll,15000);return()=>{c.abort();clearInterval(timer)};
 },[open]);
 const group=data?.cohorts?.[cohort],h=group?.horizons?.find(v=>v.horizon===horizon);
 const selected=h?.scopes?.[scope],minimum=data?.minimum_completed??30;
 const num=v=>Number.isFinite(v)?v.toFixed(3):'—',pct=v=>Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
 const action=v=>v===1?'BUY':v===-1?'SELL':v===0?'WAIT':'—';
 const age=data?.monitor?.checked_at?(Date.now()-Date.parse(data.monitor.checked_at))/1000:null;
 const status=error?'API unavailable':!data?'Loading':Number.isFinite(age)&&age>60?'Worker heartbeat stale':(data.monitor?.status??data.status??'Unknown').replaceAll('_',' ');
 const names=cohort==='CORE'?['ORIGINAL','ADAPTIVE','DQN_V4','DQN_V5']:['ORIGINAL','ADAPTIVE','DQN_V4','DQN_V5','RIDGE_RECORDED'];
 return <details open={open} onToggle={e=>{const v=e.currentTarget.open;setOpen(v);try{localStorage.setItem('kalman-online-v10-open',v?'1':'0')}catch{}}} style={{marginTop:14}}>
  <summary>Reinforcement Learning Kalman V10 · forward directional reward learning</summary>
  <p>Separate BUY and SELL expert weights, regime-specific learning and consensus abstention. Research classifications only, not calibrated probabilities or executable trade signals.</p>
  {error&&<p role="alert">{error}</p>}
  <p>{status} · artifact {data?.artifact_id?.slice(0,12)??'Waiting'} · {group?.recorded_origins??0} recorded origins · {group?.pending_horizons??0} unresolved horizons</p>
  <div style={{display:'flex',gap:12,flexWrap:'wrap'}}><label>Expert cohort <select value={cohort} onChange={e=>setCohort(e.target.value)}><option value="CORE">Core · 4 experts</option><option value="RIDGE_MATCHED">Matched Ridge · 5 experts</option></select></label><label>Horizon <select value={horizon} onChange={e=>setHorizon(Number(e.target.value))}>{[1,2,3,4,5].map(v=><option key={v} value={v}>+{v} · {v*15} min</option>)}</select></label><label>Weight scope <select value={scope} onChange={e=>setScope(e.target.value)}>{['GLOBAL','BULLISH_TREND','BEARISH_TREND','RANGE_BOUND','HIGH_VOLATILITY','VOLATILITY_COMPRESSION'].map(v=><option key={v} value={v}>{v.replaceAll('_',' ')}</option>)}</select></label></div>
  <p>Global completed outcomes: {h?.learned_n??0} / {minimum} warmup · {h?.learned_n>=minimum?'Directional vote enabled':'WAIT during warmup'}</p>
  <progress style={{width:'100%'}} max={minimum} value={Math.min(h?.learned_n??0,minimum)}/>
  <p>Selected scope: {selected?.n??0} completed · {scope==='GLOBAL'?'Global weights':(selected?.n??0)>=(data?.minimum_regime??50)?'Regime eligible':'Global fallback until '+(data?.minimum_regime??50)+' completed'} · assumed round-trip cost {data?.cost_bps??2} bps</p>
  <div style={{overflowX:'auto'}}><table><thead><tr>{['Expert','BUY weight','BUY samples','BUY accuracy','SELL weight','SELL samples','SELL accuracy'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{names.map(k=>{const e=selected?.experts?.[k];return <tr key={k}><td>{k}</td><td>{pct(selected?.weights?.buy?.[k]??1/names.length)}</td><td>{e?.buy?.n??0}</td><td>{pct(e?.buy?.n?e.buy.hits/e.buy.n:null)}</td><td>{pct(selected?.weights?.sell?.[k]??1/names.length)}</td><td>{e?.sell?.n??0}</td><td>{pct(e?.sell?.n?e.sell.hits/e.sell.n:null)}</td></tr>})}</tbody></table></div>
  {h?.latest&&<><h3>Latest recorded directional classification</h3><p>Origin {new Date(h.latest.origin).toLocaleString()} · issued {new Date(h.latest.issued_at).toLocaleString()} · target {new Date(h.latest.target).toLocaleString()}</p><p><strong>{action(h.latest.actions.V10_DIRECTIONAL)}</strong> · BUY vote {pct(h.latest.scores.buy)} · SELL vote {pct(h.latest.scores.sell)} · {h.latest.regime} · policy {h.latest.scope}</p><small>Vote threshold {pct(data?.minimum_vote??.65)}; vote scores are not probabilities.</small></>}
  <h3>Matched forward directional performance</h3>
  <label><input type="checkbox" checked={post} onChange={e=>setPost(e.target.checked)}/> Only forecasts issued after global warmup</label>
  <div style={{overflowX:'auto'}}><table><thead><tr>{['Model','Origins','BUY accuracy','SELL accuracy','Nonoverlap signals','Nonoverlap accuracy','Net bps/origin','5-day net interval'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{Object.entries((post?h?.post_warmup_metrics:h?.metrics)??{}).map(([k,m])=><tr key={k}><td>{k}</td><td>{m.all_origins.n}</td><td>{pct(m.buy.accuracy)} ({m.buy.n})</td><td>{pct(m.sell.accuracy)} ({m.sell.n})</td><td>{m.nonoverlap.signals}</td><td>{pct(m.nonoverlap.directional_accuracy)}</td><td>{num(m.nonoverlap.mean_net_bps_per_origin)}</td><td>{m.net_interval?.['5']?.interval?.map(num).join(' to ')??'Insufficient blocks'}</td></tr>)}</tbody></table></div>
  <small>{data?.note}</small>
 </details>;
}

function useKalmanV11(timeframe,enabled){
 const [data,setData]=useState(null),[error,setError]=useState('');
 useEffect(()=>{
  setData(null);setError('');if(timeframe!=='M15'||!enabled)return;
  const c=new AbortController();let pending=false;
  async function poll(){if(pending||c.signal.aborted)return;pending=true;
   try{const response=await fetch('/api/kalman-online/v11?timeframe=M15',{cache:'no-store',signal:AbortSignal.any([c.signal,AbortSignal.timeout(10000)])});
    if(!response.ok)throw Error('V11 API returned '+response.status);
    const v=await response.json();if(!c.signal.aborted){setData(v);setError('')}
   }catch(e){if(!c.signal.aborted){setData(null);setError(e.message)}}finally{pending=false}
  }
  poll();const timer=setInterval(poll,15000);return()=>{c.abort();clearInterval(timer)};
 },[timeframe,enabled]);
 return {data,error};
}

function KalmanOnlineV11({data,error,currentReady,show,setShow,open,setOpen}){
 const [horizon,setHorizon]=useState(5),[cohort,setCohort]=useState('CORE'),[post,setPost]=useState(true);
 const group=data?.cohorts?.[cohort],h=group?.horizons?.find(v=>v.horizon===horizon);
 const d=h?.latest?.decision;
 const num=v=>Number.isFinite(v)?v.toFixed(3):'—',pct=v=>Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
 const action=v=>v===1?'BUY':v===-1?'SELL':v===0?'WAIT':'—';
 const age=data?.monitor?.checked_at?(Date.now()-Date.parse(data.monitor.checked_at))/1000:null;
 const status=error?'API unavailable':!data?'Loading':Number.isFinite(age)&&age>60?'Worker heartbeat stale':(data.monitor?.status??data.status??'Unknown').replaceAll('_',' ');
 return <details open={open} onToggle={e=>setOpen(e.currentTarget.open)} style={{marginTop:14}}>
  <summary>Reinforcement Learning Kalman V11 · combined decision intelligence</summary>
  <p>Research only. Combines recorded V9 price and V10 directional votes with horizon agreement, volatility and expert dispersion checks. No executable trade recommendation.</p>
  <label><input type="checkbox" checked={show} onChange={e=>setShow(e.target.checked)}/> Show current V9 price / V11 research classifications on main chart (core cohort)</label>
  <p>{currentReady?'Current matched core cohort available':'Waiting for current matched core cohort'} · {status}</p>
  {error&&<p role="alert">{error}</p>}
  <p>Artifact {data?.artifact_id?.slice(0,12)??'Waiting'} · {group?.recorded_origins??0} recorded origins · {group?.pending_horizons??0} unresolved horizons</p>
  <div style={{display:'flex',gap:12,flexWrap:'wrap'}}><label>Cohort <select value={cohort} onChange={e=>setCohort(e.target.value)}><option value="CORE">Core</option><option value="RIDGE_MATCHED">Matched Ridge</option></select></label><label>Horizon <select value={horizon} onChange={e=>setHorizon(Number(e.target.value))}>{[1,2,3,4,5].map(v=><option key={v} value={v}>+{v} · {v*15} min</option>)}</select></label></div>
  {d&&<><h3>Latest recorded classification (may be historical)</h3><p>Origin {new Date(h.latest.origin).toLocaleString()} · issued {new Date(h.latest.issued_at).toLocaleString()} · target {new Date(h.latest.target).toLocaleString()}</p>
   <p><strong>{action(d.action)}</strong> · {d.regime} · aligned horizons {d.alignment}/5 · V9/V10 completed {d.n9}/{d.n10}</p>
   <p>V9 price {num(d.v9_price)} · expected move {num(d.expected_move_bps)} bps · expert dispersion {num(d.spread_bps)} bps · volatility proxy {num(d.volatility_proxy_bps)} bps · move/volatility {num(d.move_to_volatility)}</p>
   <p>V10 {action(d.v10_direction)} · BUY vote {pct(d.buy_score)} · SELL vote {pct(d.sell_score)} · actual {num(h.latest.actual)}</p>
   <p>Reasons: {d.reasons.map(v=>v.replaceAll('_',' ')).join(' · ')}</p></>}
  <h3>Matched forward research performance</h3><label><input type="checkbox" checked={post} onChange={e=>setPost(e.target.checked)}/> Only forecasts issued after both warmups</label>
  <div style={{overflowX:'auto'}}><table><thead><tr>{['Model','Origins','Signals','Accuracy','Net bps/origin','5-day net interval'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{Object.entries((post?h?.post_warmup_metrics:h?.metrics)??{}).map(([k,m])=><tr key={k}><td>{k}</td><td>{m.nonoverlap.n}</td><td>{m.nonoverlap.signals}</td><td>{pct(m.nonoverlap.directional_accuracy)}</td><td>{num(m.nonoverlap.mean_net_bps_per_origin)}</td><td>{m.net_interval?.['5']?.interval?.map(num).join(' to ')??'Insufficient blocks'}</td></tr>)}</tbody></table></div>
  <small>{data?.note}</small>
 </details>;
}

function KalmanOnlineV12(){
 const [open,setOpen]=useState(()=>{try{return localStorage.getItem('kalman-online-v12-open')==='1'}catch{return false}});
 const [data,setData]=useState(null),[error,setError]=useState(''),[cohort,setCohort]=useState('CORE');
 const [budget,setBudget]=useState(''),[units,setUnits]=useState(''),[lotStep,setLotStep]=useState('');
 useEffect(()=>{
  if(!open)return;
  const c=new AbortController();let pending=false;
  async function poll(){if(pending||c.signal.aborted)return;pending=true;
   try{const r=await fetch('/api/kalman-online/v12?timeframe=M15',{cache:'no-store',signal:AbortSignal.any([c.signal,AbortSignal.timeout(10000)])});
    if(!r.ok)throw Error('V12 API returned '+r.status);const v=await r.json();if(!c.signal.aborted){setData(v);setError('')}
   }catch(e){if(!c.signal.aborted){setData(null);setError(e.message)}}finally{pending=false}
  }
  poll();const timer=setInterval(poll,15000);return()=>{c.abort();clearInterval(timer)};
 },[open]);
 const group=data?.cohorts?.[cohort],latest=group?.latest,p=latest?.setup,m=group?.nonoverlap;
 const num=v=>Number.isFinite(v)?v.toFixed(3):'—',pct=v=>Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
 const action=v=>v===1?'BUY':v===-1?'SELL':v===0?'WAIT':'—';
 const now=Date.now(),age=now-Date.parse(data?.monitor?.checked_at);
 const current=!!latest&&!!data?.artifact_id&&latest.artifact_id===data.artifact_id&&Number.isFinite(age)&&age>=-5000&&age<=60000&&Date.parse(latest.issued_at)<=now&&now<Date.parse(latest.entry_at)&&now>=Date.parse(latest.origin)&&!error;
 const valid=[budget,units,lotStep].every(v=>v.trim()!==''&&Number.isFinite(Number(v))&&Number(v)>0);
 const lots=current&&p?.action&&valid&&p.risk_per_unit_worst>0?Math.floor(Number(budget)/(p.risk_per_unit_worst*Number(units))/Number(lotStep))*Number(lotStep):null;
 return <details open={open} onToggle={e=>{const v=e.currentTarget.open;setOpen(v);try{localStorage.setItem('kalman-online-v12-open',v?'1':'0')}catch{}}} style={{marginTop:14}}>
  <summary>Reinforcement Learning Kalman V12 · paper risk and entry intelligence</summary>
  <p>Research only · +75-minute V11 classification · next M15 open entry · four complete future candles. No orders or executable quotes.</p>
  {error&&<p role="alert">{error}</p>}
  <p>{!data?'Loading':age>60000?'Worker heartbeat stale':(data.monitor?.status??data.status).replaceAll('_',' ')} · artifact {data?.artifact_id?.slice(0,12)??'Waiting'} · {group?.recorded_origins??0} recorded · {group?.pending??0} pending</p>
  <label>Cohort <select value={cohort} onChange={e=>setCohort(e.target.value)}><option value="CORE">Core</option><option value="RIDGE_MATCHED">Matched Ridge</option></select></label>
  <div className="metric"><small>{current?'Current recorded paper setup':'No current actionable research setup'}</small><strong>{current?action(p?.action):'WAIT'}</strong><small>{current?p?.reasons?.map(v=>v.replaceAll('_',' ')).join(' · '):'Missing or expired matched source; historical setups remain in the ledger below.'}</small></div>
  {current&&p?.action!==0&&<><div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(160px,1fr))',gap:8}}>
   {Object.entries({'Entry low':p.entry_low,'Entry high':p.entry_high,'Stop':p.stop,'Target':p.target,'Worst net reward/risk':p.net_rr_worst,'ATR (20)':p.atr,'Prior support':p.support,'Prior resistance':p.resistance}).map(([k,v])=><div className="metric" key={k}><small>{k}</small><strong>{num(v)}</strong></div>)}</div>
   <p>Hypothetical entry {new Date(latest.entry_at).toLocaleString()} only if open is inside the zone; expires at {new Date(latest.target_at).toLocaleString()}.</p>
   <h3>Paper position-size calculator</h3><div style={{display:'flex',gap:8,flexWrap:'wrap'}}><label>Risk budget USD <input type="number" min="0" value={budget} onChange={e=>setBudget(e.target.value)}/></label><label>Broker ounces per lot <input type="number" min="0" value={units} onChange={e=>setUnits(e.target.value)}/></label><label>Broker lot increment <input type="number" min="0" value={lotStep} onChange={e=>setLotStep(e.target.value)}/></label></div>
   <p>Illustrative rounded-down lots: {num(lots)}. Worst zone risk per ounce incl. assumed cost: ${num(p.risk_per_unit_worst)}.</p><small>Verify contract size and minimum/maximum volume with your broker. No margin, leverage, additional slippage, currency conversion or gap protection is modeled; actual losses can exceed the budget.</small></>}
  <h3>Forward paper evaluation</h3><p>Accepted setups {group?.setups??0} · nonoverlapping selected {m?.selected??0} · filled {m?.filled??0} · pending/unresolved {m?.unresolved??0} · positive fill rate {pct(m?.positive_rate)} · mean net bps/fill {num(m?.mean_net_bps_per_fill)}</p>
  <p>{Object.entries(group?.outcomes??{}).map(([k,v])=>k.replaceAll('_',' ')+': '+v).join(' · ')}</p>
  <div style={{overflowX:'auto'}}><table><thead><tr>{['Origin','Classification','Entry zone','Stop','Target','Outcome','Net bps'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{(group?.recent??[]).map(v=><tr key={v.origin}><td>{new Date(v.origin).toLocaleString()}</td><td>{action(v.setup.action)}</td><td>{num(v.setup.entry_low)} – {num(v.setup.entry_high)}</td><td>{num(v.setup.stop)}</td><td>{num(v.setup.target)}</td><td>{v.outcome?.status??'PENDING'}</td><td>{num(v.outcome?.net_bps)}</td></tr>)}</tbody></table></div>
  <small>{data?.note}</small>
 </details>;
}

function KalmanForecastChart({bars,timeframe,onSelect}){
 const horizon=5,step=KALMAN_FRAMES[timeframe];
 const [mode,setMode]=useState(()=>{try{const m=localStorage.getItem('kalman-chart-model');return ['original','optimized','compare'].includes(m)?m:'original'}catch{return 'original'}});
 const [showBands,setShowBands]=useState(()=>{try{return localStorage.getItem('kalman-show-bands')!=='0'}catch{return true}});
 const [bandType,setBandType]=useState(()=>{try{return localStorage.getItem('kalman-band-type')==='adaptive'?'adaptive':'static'}catch{return 'static'}});
 const selectBandType=v=>{setBandType(v);try{localStorage.setItem('kalman-band-type',v)}catch{}};
 const toggleBands=()=>setShowBands(v=>{try{localStorage.setItem('kalman-show-bands',v?'0':'1')}catch{}return !v});
 const selectMode=m=>{setMode(m);try{localStorage.setItem('kalman-chart-model',m)}catch{}};
 const server=useKalmanServerStats(timeframe);
 const shadow=useKalmanShadow(timeframe);
 const rl=useKalmanRLForward(timeframe);
 const [v11Open,setV11OpenState]=useState(()=>{try{return localStorage.getItem('kalman-online-v11-open')==='1'}catch{return false}});
 const [showV11,setShowV11State]=useState(()=>{try{return localStorage.getItem('kalman-online-v11-overlay')==='1'}catch{return false}});
 const setV11Open=v=>{setV11OpenState(v);try{localStorage.setItem('kalman-online-v11-open',v?'1':'0')}catch{}};
 const setShowV11=v=>{setShowV11State(v);try{localStorage.setItem('kalman-online-v11-overlay',v?'1':'0')}catch{}};
 const v11=useKalmanV11(timeframe,v11Open||showV11);
 const [showRL,setRLOverlay]=useState(()=>{try{return localStorage.getItem('kalman-rl-overlay')==='1'}catch{return false}});
 const setShowRL=v=>{setRLOverlay(v);try{localStorage.setItem('kalman-rl-overlay',v?'1':'0')}catch{}};
 const frame=kalmanFrameSummary(bars,timeframe,Date.now()/1000),k=frame.k,last=frame.last;
 const history=bars.slice(-24).filter(b=>Number.isFinite(b.close)&&b.close>0&&Number.isFinite(b.time)&&b.time+step<=Date.now()/1000);
 const valid=frame.status==='Ready'&&k.filtered_price>0&&Number.isFinite(last.close)&&last.close>0;
 const projected=valid?Array.from({length:6},(_,i)=>k.filtered_price*(1+i*k.slope_bps_per_bar/10000)):[];
 const usable=valid&&projected.every(p=>Number.isFinite(p)&&p>0);
 const rows=shadow.result?.latest??[],now=Date.now()/1000,origin=last?.time+step;
 const epoch=v=>Date.parse(v)/1000;
 const modelCreated=epoch(shadow.result?.model?.created_at);
 const rlRows=rl.data?.latest??[];
 const rlReady=timeframe==='M15'&&!rl.error&&last?.source==='ea_utc'&&Number.isFinite(last.close)&&last.close>0&&origin<=now&&now<origin+step&&rlRows.length===5&&!!rl.data?.artifact_id&&rlRows.every((r,i)=>r.horizon===i+1&&r.artifact_id===rl.data.artifact_id&&epoch(r.origin)===origin&&epoch(r.target)===origin+(i+1)*step&&epoch(r.issued_at)>=origin&&epoch(r.issued_at)<origin+step&&epoch(r.issued_at)<=now&&r.reference===last.close&&['DQN_V4','DQN_V5'].every(key=>Number.isFinite(r.predictions?.[key])&&r.predictions[key]>0));
 const rlLines=showRL&&rlReady?RL_FORWARD_MODELS.slice(0,2).map(([key,label,color])=>({key,label,color,prices:[last.close,...rlRows.map(r=>r.predictions[key])]})):[];
 const v11Rows=(v11.data?.cohorts?.CORE?.horizons??[]).map(h=>h.latest);
 const v11Age=now-epoch(v11.data?.monitor?.checked_at);
 const v11Ready=timeframe==='M15'&&!v11.error&&!!v11.data?.artifact_id&&Number.isFinite(v11Age)&&v11Age>=-5&&v11Age<=60&&last?.source==='ea_utc'&&origin<=now&&now<origin+step&&v11Rows.length===5&&v11Rows.every((r,i)=>r&&epoch(r.origin)===origin&&epoch(r.target)===origin+(i+1)*step&&epoch(r.issued_at)>=origin&&epoch(r.issued_at)<origin+step&&epoch(r.issued_at)<=now&&r.reference===last.close&&Number.isFinite(r.decision?.v9_price)&&r.decision.v9_price>0&&[0,1,-1].includes(r.decision.action));
 const v11Prices=showV11&&v11Ready?[last.close,...v11Rows.map(r=>r.decision.v9_price)]:[];
 const ridgeReady=last?.source==='ea_utc'&&Number.isFinite(last.close)&&last.close>0&&origin<=now&&now<origin+step&&rows.length===5&&Number.isFinite(modelCreated)&&rows.every((r,i)=>r.horizon===i+1&&epoch(r.origin)===origin&&epoch(r.target)===origin+(i+1)*step&&epoch(r.model_created_at)===modelCreated&&epoch(r.issued_at)>=Math.max(origin,modelCreated)&&epoch(r.issued_at)<origin+step&&epoch(r.issued_at)<=now&&r.reference===last.close&&Number.isFinite(r.predicted)&&r.predicted>0);
 const ridge=ridgeReady?[last.close,...rows.map(r=>r.predicted)]:[];
 const showOriginal=mode!=='optimized'&&usable,showRidge=mode!=='original'&&ridgeReady;
 const ridgeStatus=shadow.error?'Shadow API unavailable':!shadow.result?'Loading shadow forecasts':!shadow.result.model?'No trained Ridge model':!rows.length?'Waiting for recorded Ridge forecast':'No current matching Ridge forecast';
 const stats=Array.from({length:5},(_,i)=>{
  const v=server?.stats?.[i],d=usable?Math.sign(projected[i+1]-last.close):0,g=v?.directions?.[String(d)];
  return {n:v?.n??0,accuracy:v?.accuracy??null,mape:v?.mape??null,probability:g?.probability??null,probabilityN:g?.samples??0};
 });
 const fifth=stats[4],direction=usable?Math.sign(projected[5]-last.close):0;
 const pct=v=>Number.isFinite(v)?v.toFixed(1)+'%':'—';

 const uncertainty=shadow.result?.uncertainty;
 const lowerKey=bandType==='adaptive'?'adaptive_lower_bound':'lower_bound',upperKey=bandType==='adaptive'?'adaptive_upper_bound':'upper_bound';
 const bandReady=showRidge&&rows.every(r=>Number.isFinite(r[lowerKey])&&Number.isFinite(r[upperKey])&&r[lowerKey]>0&&r[lowerKey]<=r.predicted&&r.predicted<=r[upperKey]);
 const bandVisible=showBands&&bandReady;
 const values=[...history.map(b=>b.close),...(showOriginal?projected:[]),...(showRidge?ridge:[]),...(bandVisible?rows.flatMap(r=>[r[lowerKey],r[upperKey]]):[]),...rlLines.flatMap(r=>r.prices),...v11Prices];
 const lo=values.length?Math.min(...values):0,hi=values.length?Math.max(...values):1;
 const pad=Math.max((hi-lo)*.12,hi*.00005,.01);
 const y=p=>22+(hi+pad-p)/(hi-lo+2*pad)*142;
 const split=310,dx=24;
 const x=i=>12+i*(split-12)/Math.max(1,history.length-1);
 const color=frame.trend==='Bullish'?'#20c997':frame.trend==='Bearish'?'#f05268':'#e5b844';
 return <section className="panel" style={{width:'100%',maxWidth:'none',boxSizing:'border-box'}}>
  <div className="tabs" aria-label="Forecast timeframe" style={{marginBottom:16,flexWrap:'wrap'}}>{Object.keys(KALMAN_FRAMES).map(t=><button type="button" key={t} className={timeframe===t?'active':''} aria-pressed={timeframe===t} onClick={()=>onSelect(t)}>{t}</button>)}</div>
  <div className="heading"><h2>{timeframe} price outlook</h2><strong style={{color}}>{mode==='optimized'?(ridgeReady?'Ridge · shadow only':ridgeStatus):(usable?frame.trend+' · '+fmt(frame.score):frame.status)}</strong></div>
  <div className="tabs" aria-label="Forecast model" style={{marginBottom:12,flexWrap:'wrap'}}>{[['original','Original'],['optimized','Optimized'],['compare','Compare']].map(([m,label])=><button type="button" key={m} className={mode===m?'active':''} aria-pressed={mode===m} onClick={()=>selectMode(m)}>{label}</button>)}</div>
  {mode!=='original'&&<small style={{display:'block',marginBottom:10}}>Optimized Ridge · shadow research only. {ridgeReady?'Current recorded forecast · '+rows[0].origin:ridgeStatus+'. No stale prediction is plotted.'}</small>}
  {mode!=='original'&&shadow.result?.readiness&&<div style={{margin:'8px 0 14px'}}><small>Ridge input readiness · {shadow.result.readiness.status.replaceAll('_',' ')} · {shadow.result.readiness.available}/{shadow.result.readiness.required} verified candles</small><progress aria-label="Ridge feature warmup" style={{display:'block',width:'100%',height:8,marginTop:5}} max={shadow.result.readiness.required} value={Math.min(shadow.result.readiness.available,shadow.result.readiness.required)}/><small>Input readiness does not guarantee a recorded forecast.</small></div>}
  <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(210px,1fr))',gap:12,margin:'12px 0'}}>
   <div className="metric"><small>Original +5 direction probability · {direction>0?'Up':direction<0?'Down':'No directional forecast'}</small><strong>{usable&&fifth.probability!==null?pct(fifth.probability):'Not calibrated'}</strong><small>{fifth.probabilityN} comparable completed forecasts · minimum 30</small></div>
   <div className="metric"><small>Original +5 live directional accuracy</small><strong>{pct(fifth.accuracy)}</strong><small>{fifth.n} completed forecasts · server-recorded</small></div>
   <div className="metric"><small>+5 historical holdout · paired Kalman</small><strong>{pct(shadow.result?.historical?.[4]?.original_accuracy)}</strong><small>{shadow.result?.historical?.[4]?.n??0} retrospective samples</small></div>
   <div className="metric"><small>+5 historical holdout · Ridge challenger</small><strong>{pct(shadow.result?.historical?.[4]?.ridge_accuracy)}</strong><small>{shadow.result?.historical?.[4]?.n??0} retrospective samples</small></div>
  </div>
  {mode!=='original'&&<div style={{display:'flex',flexWrap:'wrap',gap:12,alignItems:'center',margin:'8px 0'}}><label><input type="checkbox" checked={showBands} onChange={toggleBands}/> Show experimental 80% Ridge intervals</label><label>Interval method <select value={bandType} onChange={e=>selectBandType(e.target.value)}><option value="static">Static</option><option value="adaptive">Volatility-aware V2</option></select></label><small>{bandReady?'Recorded with forecast':'Waiting for current forecast with interval bounds'}</small></div>}
  {history.length>0?<svg viewBox="0 0 510 210" width="100%" role="img" aria-label="Past closed prices and five projected candle bodies">
   {[0,1,2].map(i=>{const p=hi+pad-(hi-lo+2*pad)*i/2;return <g key={i}><line x1="12" x2="430" y1={y(p)} y2={y(p)} stroke="#354154" strokeDasharray="3 5"/><text x="443" y={y(p)+4} fill="#8996a9" fontSize="11">{fmt(p)}</text></g>})}
   <polyline points={history.map((b,i)=>x(i)+','+y(b.close)).join(' ')} fill="none" stroke="#76a5ef" strokeWidth="2.4" strokeLinejoin="round"/>
   <line x1={split} x2={split} y1="8" y2="177" stroke="#8996a9" strokeDasharray="5 5"/>
   {bandVisible&&<polygon points={[[split,y(last.close)],...rows.map((r,i)=>[split+(i+1)*dx,y(r[upperKey])]),...rows.map((r,i)=>[split+(i+1)*dx,y(r[lowerKey])]).reverse()].map(p=>p.join(',')).join(' ')} fill="#20c997" fillOpacity=".15" stroke="#20c997" strokeOpacity=".5" strokeWidth=".7"><title>Experimental 80% selected-method intervals for individual closes</title></polygon>}
   {showOriginal&&<>
    <line x1={split} x2={split+dx*5} y1={y(projected[0])} y2={y(projected[5])} stroke={color} strokeWidth="1.5" strokeDasharray="5 4"/>
    {projected.slice(1).map((p,i)=><g key={i}><title>Forecast candle {i+1} · close {fmt(p)}</title><rect x={split+(i+.5)*dx-6} y={Math.min(y(projected[i]),y(p))} width={mode==='compare'?6:12} height={Math.max(2,Math.abs(y(projected[i])-y(p)))} fill={color} fillOpacity=".42" stroke={color}/></g>)}
    <circle cx={split+dx*5} cy={y(projected[5])} r="3" fill={color}/>
   </>}
   {showRidge&&<>
    <polyline points={ridge.map((p,i)=>(split+i*dx)+','+y(p)).join(' ')} fill="none" stroke="#20c997" strokeWidth="1.6" strokeDasharray="3 3"/>
    {ridge.slice(1).map((p,i)=><g key={'ridge-'+i}><title>Ridge +{i+1} · close {fmt(p)}</title><rect x={split+(i+.5)*dx-(mode==='compare'?0:6)} y={Math.min(y(ridge[i]),y(p))} width={mode==='compare'?6:12} height={Math.max(2,Math.abs(y(ridge[i])-y(p)))} fill="#20c997" fillOpacity=".42" stroke="#20c997"/></g>)}
    <circle cx={split+dx*5} cy={y(ridge[5])} r="3" fill="#20c997"/>
   </>}
   {rlLines.map(line=><g key={line.key}><polyline points={line.prices.map((p,i)=>(split+i*dx)+','+y(p)).join(' ')} fill="none" stroke={line.color} strokeWidth="1.8" strokeDasharray="2 3"><title>{line.label} · recorded shadow forecast</title></polyline>{line.prices.slice(1).map((p,i)=><circle key={i} cx={split+(i+1)*dx} cy={y(p)} r="2.1" fill={line.color}/>)}</g>)}
   {v11Prices.length===6&&<g><polyline points={v11Prices.map((p,i)=>(split+i*dx)+','+y(p)).join(' ')} fill="none" stroke="#38bdf8" strokeWidth="1.8" strokeDasharray="5 3"/>{v11Rows.map((r,i)=><circle key={i} cx={split+(i+1)*dx} cy={y(r.decision.v9_price)} r="3" fill={r.decision.action===1?'#20c997':r.decision.action===-1?'#f05268':'#8996a9'}><title>V11 research · {r.decision.action===1?'BUY':r.decision.action===-1?'SELL':'WAIT'} · {r.decision.reasons.join(', ')}</title></circle>)}</g>}
   <text x="12" y="195" fill="#8996a9" fontSize="12">Past closed prices</text><text x="430" y="195" textAnchor="end" fill="#8996a9" fontSize="12">+{step*horizon/60} min</text>
  </svg>:<div className="empty">Waiting for closed candles</div>}
  {v11Prices.length===6&&<small style={{display:"block",color:"#38bdf8"}}>V9 price · V11 research markers: green BUY, red SELL, gray WAIT</small>}
  {rlLines.length>0&&<div style={{display:'flex',gap:12,flexWrap:'wrap'}}>{rlLines.map(line=><small key={line.key} style={{color:line.color}}>{line.label} · shadow</small>)}</div>}
  {timeframe==='M15'&&<KalmanRLForwardPanel key="rl-forward-panel" data={rl.data} error={rl.error} currentReady={rlReady} showRL={showRL} setShowRL={setShowRL}/>}
  {showOriginal&&<><small style={{color}}>Original Kalman</small><div style={{display:'grid',gridTemplateColumns:'repeat(5,minmax(0,1fr))',gap:6}}>{projected.slice(1).map((p,i)=><div key={i}><small>+{i+1}</small><div style={{fontWeight:600,fontSize:13}}>{fmt(p)}</div></div>)}</div></>}
  {showRidge&&<><small style={{color:'#20c997'}}>Optimized Ridge · shadow</small><div style={{display:'grid',gridTemplateColumns:'repeat(5,minmax(0,1fr))',gap:6}}>{ridge.slice(1).map((p,i)=><div key={i}><small>+{i+1}</small><div style={{fontWeight:600,fontSize:13}}>{fmt(p)}</div></div>)}</div></>}
  {mode!=='optimized'&&!usable&&<p>Original forecast unavailable · {frame.status}</p>}
  {mode!=='original'&&!ridgeReady&&<p>Optimized forecast unavailable · {ridgeStatus}</p>}
  {mode!=='original'&&<details style={{marginTop:14}}><summary>Ridge uncertainty · historical and live coverage</summary>
   {uncertainty?<><p>Nominal 80% per horizon · {uncertainty.calibration_n} calibration windows · {uncertainty.test_n} chronological test windows. Coverage was tested using a separate fixed-weight model; applying its error radius to the refitted Ridge is experimental.</p><div style={{overflowX:'auto'}}><table><thead><tr>{['Horizon','Selected lower','Selected upper','Static historical coverage','Live coverage (all versions)','Live samples'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{Array.from({length:5},(_,i)=>{const live=shadow.result?.live_interval_coverage?.find(v=>v.horizon===i+1);return <tr key={i}><td>+{i+1}</td><td>{bandReady?fmt(rows[i][lowerKey]):'—'}</td><td>{bandReady?fmt(rows[i][upperKey]):'—'}</td><td>{pct(100*uncertainty.holdout_coverage[i])}</td><td>{live?pct(100*live.coverage):'—'}</td><td>{live?.n??0}</td></tr>})}</tbody></table></div></>:<p>Interval research unavailable until sufficient training and calibration data exists.</p>}
   {uncertainty?.volatility_holdout_coverage&&<><h3>Static vs volatility-aware · matched comparison</h3><p>Volatility scale uses the last {uncertainty.volatility_window} returns at forecast origin. Both methods use the same calibration and holdout predictions.</p><div style={{overflowX:'auto'}}><table><thead><tr>{['Horizon','Static test coverage','Adaptive test coverage','Static test width','Adaptive test width','Paired live samples','Static live coverage','Adaptive live coverage','Static live width','Adaptive live width'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{Array.from({length:5},(_,i)=>{const v=shadow.result?.paired_interval_coverage?.find(r=>r.horizon===i+1);return <tr key={i}><td>+{i+1}</td><td>{pct(100*uncertainty.holdout_coverage[i])}</td><td>{pct(100*uncertainty.volatility_holdout_coverage[i])}</td><td>{fmt(uncertainty.static_mean_width[i])}</td><td>{fmt(uncertainty.volatility_mean_width[i])}</td><td>{v?.n??0}</td><td>{v?pct(100*v.static_coverage):'—'}</td><td>{v?pct(100*v.adaptive_coverage):'—'}</td><td>{fmt(v?.static_mean_width)}</td><td>{fmt(v?.adaptive_mean_width)}</td></tr>})}</tbody></table></div></>}
   <small>These are marginal closing-price intervals, not a simultaneous five-candle confidence region, intrabar high/low forecast, or guaranteed trading range. Live coverage uses only bounds recorded before outcomes.</small>
  </details>}
  <KalmanForecastReview key={timeframe+"-"+mode} timeframe={timeframe} mode={mode}/>
  <KalmanLiveLearningMonitor timeframe={timeframe} result={shadow.result}/>
  <KalmanAdaptiveResearch key={timeframe} timeframe={timeframe}/>
  <KalmanRegimeMonitor key={timeframe} timeframe={timeframe}/>
  <KalmanRegimeSpecialists key={timeframe} timeframe={timeframe}/>
  <KalmanDirectionalResearch key={timeframe} timeframe={timeframe}/>
  <KalmanFeatureResearch key={timeframe} timeframe={timeframe}/>
  <KalmanWalkforward key={timeframe} timeframe={timeframe}/>
  {timeframe==="M15"&&<KalmanWalkforwardV2/>}
  {timeframe==="M15"&&<KalmanDirectionalV2/>}
  {timeframe==="M15"&&<KalmanEnsemble/>}
  {timeframe==="M15"&&<KalmanFeatureSelection/>}
  {timeframe==="M15"&&<DirectionalShadowMonitor/>}
  {timeframe==="M15"&&<KalmanBanditResearch/>}
  {timeframe==="M15"&&<KalmanQLearningResearch/>}
  {timeframe==="M15"&&<KalmanDQNResearch/>}
  {timeframe==="M15"&&<KalmanDQNV4Research/>}
  {timeframe==="M15"&&<KalmanDQNV5Research/>}
  {timeframe==="M15"&&<KalmanResidualV6Research key="residual-v6"/>}
  {timeframe==="M15"&&<KalmanResidualV7Research key="residual-v7"/>}
  {timeframe==="M15"&&<KalmanResidualV8Research key="residual-v8"/>}
  {timeframe==="M15"&&<KalmanOnlineV9 key="online-v9"/>}
  {timeframe==="M15"&&<KalmanOnlineV10 key="online-v10"/>}
  {timeframe==="M15"&&<KalmanOnlineV11 key="online-v11" data={v11.data} error={v11.error} currentReady={v11Ready} show={showV11} setShow={setShowV11} open={v11Open} setOpen={setV11Open}/>}
  {timeframe==="M15"&&<KalmanOnlineV12 key="online-v12"/>}
  {timeframe==="M15"&&<KalmanMultiframeResearch/>}
  <details style={{marginTop:14}}><summary>Original forecast performance · candles 1–5</summary>
   <div style={{overflowX:'auto'}}><table><thead><tr>{['Horizon','Direction probability','Directional accuracy','Mean price error','Samples'].map(label=><th key={label}>{label}</th>)}</tr></thead><tbody>{stats.map((v,i)=><tr key={i}><td>+{i+1}</td><td>{usable&&v.probability!==null?pct(v.probability):'Not calibrated'}</td><td>{pct(v.accuracy)}</td><td>{pct(v.mape)}</td><td>{v.n}</td></tr>)}</tbody></table></div>
   <small>Direction is measured relative to the observed close at forecast origin. Probability is a smoothed historical hit rate for the same forecast direction, not a validated predictive distribution. Price error is mean absolute percentage error. Only exact, verified closed target candles count.</small>
  </details>
  <KalmanHistoricalReplay key={timeframe} timeframe={timeframe}/>
  <KalmanOptimizer key={"optimizer-"+timeframe} timeframe={timeframe}/>
  <KalmanHistoricalLearning key={"learning-"+timeframe} timeframe={timeframe}/>
  <KalmanShadowPerformance key={"shadow-"+timeframe} timeframe={timeframe} result={shadow.result} error={shadow.error}/>
  <small style={{display:'block',marginTop:12}}>Five projected closes · research only. {server?'Forecasts are recorded by the backend for all timeframes.':'Server performance unavailable; check worker and API.'} Historical replay is separate from live statistics. Experimental Ridge intervals are separate from validated live performance.</small>
 </section>;
}
const DECISION_FRAMES={M15:900,H1:3600,H4:14400};
function useDecisionEvidence(){
 const [evidence,setEvidence]=useState({bars:{},forecasts:null});
 useEffect(()=>{const controller=new AbortController();let busy=false;
 async function read(url){try{const r=await fetch(url,{cache:'no-store',signal:AbortSignal.any([controller.signal,AbortSignal.timeout(10000)])});return r.ok?await r.json():null}catch{return null}}
 async function refresh(){if(busy)return;busy=true;try{
 const [forecasts,...frames]=await Promise.all([read('/api/direct-forecasts'),...Object.keys(DECISION_FRAMES).map(tf=>read('/api/market?symbol=XAUUSD_l&timeframe='+tf+'&limit=100&kalman=1'))]);
 if(!controller.signal.aborted)setEvidence({forecasts,bars:Object.fromEntries(Object.keys(DECISION_FRAMES).map((tf,i)=>[tf,frames[i]?.bars??[]]))});
 }finally{busy=false}}
 refresh();const timer=setInterval(refresh,30000);return()=>{controller.abort();clearInterval(timer)};
 },[]);return evidence;
}
function frameEvidence(bars,tf,now){
 const step=DECISION_FRAMES[tf],b=Array.isArray(bars)?bars.slice(-40):[],last=b.at(-1);
 const valid=b.length===40&&b.every((v,i)=>v.source==='ea_utc'&&[v.time,v.high,v.low,v.close].every(Number.isFinite)&&v.low>0&&v.high>=v.close&&v.close>=v.low&&(!i||v.time-b[i-1].time===step))&&last.time+step<=now&&now-last.time-step<=2*step;
 if(!valid)return {trend:'Unavailable',regime:'Unavailable'};
 const tr=b.slice(1).map((v,i)=>Math.max(v.high-v.low,Math.abs(v.high-b[i].close),Math.abs(v.low-b[i].close)));
 const avg=a=>a.reduce((s,v)=>s+v,0)/a.length;
 const atr=avg(tr.slice(-14)),baseline=avg(tr.slice(0,-14));
 const path=b.slice(-21).slice(1).reduce((s,v,i)=>s+Math.abs(v.close-b[b.length-21+i].close),0);
 const efficiency=path>0?Math.abs(last.close-b.at(-21).close)/path:0;
 const k=last.kalman;
 const trend=k?.ready&&Number.isFinite(k.slope_bps_per_bar)?(k.slope_bps_per_bar>0?'BUY':k.slope_bps_per_bar<0?'SELL':'Neutral'):'Unavailable';
 const regime=baseline>0&&atr/baseline>=1.5?'High volatility':baseline>0&&atr/baseline<=0.65?'Compression':efficiency>=0.35?'Trending':'Ranging';
 return {trend,regime,atr,efficiency};
}
function forecastEvidence(data,tf,now){
 const row=data?.frames?.[tf]?.arima,l=row?.latest;
 const origin=Date.parse(l?.origin)/1000,target=Date.parse(l?.target)/1000;
 const usable=Number.isFinite(origin)&&Number.isFinite(target)&&origin<=now&&target>now&&target-origin===DECISION_FRAMES[tf]&&[l.reference,l.prediction].every(Number.isFinite)&&l.reference>0;
 return {trend:usable?(l.prediction>l.reference?'BUY':l.prediction<l.reference?'SELL':'Neutral'):'Unavailable',samples:row?.samples,mae:row?.mae,baseline:row?.baseline_mae};
}


const WEIGHT_MODELS=['gemini','groq','cloudflare','ridge','lightgbm','xgboost','lstm','gru','arima','kalman'];
function weightedOutlook(data,tf,now){
 const models=data?.frames?.[tf]??{},step=DECISION_FRAMES[tf]*1000;
 const candidates=WEIGHT_MODELS.flatMap(name=>{
  const row=models[name],l=row?.latest,origin=Date.parse(l?.origin),target=Date.parse(l?.target);
  if(!Number.isFinite(origin)||origin>now*1000||target<=now*1000||target-origin!==step||![l?.reference,l?.prediction].every(Number.isFinite)||l.reference<=0)return [];
  const history=new Map();
  for(const p of Array.isArray(row.series)?row.series:[]){
   const t=Date.parse(p.target_at);
   if(Number.isFinite(t)&&t<=origin&&t>=origin-90*86400000&&[p.actual_close,p.predicted_close].every(Number.isFinite))history.set(t,p);
  }
  return [{name,origin,target,reference:l.reference,prediction:l.prediction,history}];
 });
 const newest=Math.max(...candidates.map(m=>m.origin));
 const aligned=candidates.filter(m=>m.origin===newest);
 if(aligned.length<2||aligned.some(m=>Math.abs(m.reference-aligned[0].reference)>0.00001))return {reason:'At least two synchronized current forecasts required.',rows:[]};
 const shared=[...aligned[0].history.keys()].filter(t=>aligned.every(m=>m.history.has(t)&&Math.abs(m.history.get(t).actual_close-aligned[0].history.get(t).actual_close)<0.00001)).sort((a,b)=>a-b).slice(-100);
 if(shared.length<30)return {reason:'Waiting for 30 matching completed forecasts.',samples:shared.length,rows:[]};
 const rows=aligned.map(m=>({...m,mae:shared.reduce((sum,t)=>sum+Math.abs(m.history.get(t).predicted_close-m.history.get(t).actual_close),0)/shared.length}));
 // Shrink inverse error weights toward equal weights to avoid unstable concentration.
 const floor=Math.max(0.01,rows.reduce((s,m)=>s+m.mae,0)/rows.length*0.25);
 const total=rows.reduce((s,m)=>s+1/Math.max(floor,m.mae),0);
 for(const m of rows)m.weight=0.5/rows.length+0.5/(Math.max(floor,m.mae)*total);
 const reference=rows[0].reference,prediction=rows.reduce((s,m)=>s+m.weight*m.prediction,0);
 const move=prediction-reference,deadband=rows.reduce((s,m)=>s+m.weight*m.mae,0)*0.25;
 return {rows:rows.sort((a,b)=>b.weight-a.weight),samples:shared.length,reference,prediction,trend:Math.abs(move)<=deadband?'Neutral':move>0?'BUY':'SELL',target:rows[0].target};
}


function strategyContext(frames,bars,newsHold){
 const [m,h]=frames;
 const wait=(reason)=>({name:'WAIT',bias:'Neutral',reason});
 if(newsHold)return wait('News risk window or calendar unavailable.');
 if(!m||!h||[m,h].some(f=>f.regime==='Unavailable'||f.trend==='Unavailable'))return wait('Verified M15 and H1 context required.');
 if([m,h].some(f=>f.regime==='High volatility'))return wait('High volatility: wait for conditions to stabilize.');
 const b=bars?.M15?.slice(-22)??[],last=b.at(-1),prev=b.at(-2);
 if(b.length!==22||!Number.isFinite(m.atr)||m.atr<=0)return wait('Insufficient price structure.');
 const prior=b.slice(0,-2),high=Math.max(...prior.map(v=>v.high)),low=Math.min(...prior.map(v=>v.low));
 const tolerance=m.atr*0.15;
 const result=(name,bias,reason,level)=>({name,bias,reason,level,high,low});
 if(m.regime==='Compression'||h.regime==='Compression')return result('Volatility expansion watch','Neutral','Wait for a closed breakout and subsequent retest; compression alone is not an entry.');
 if(prev.close>high+tolerance&&last.low<=high+tolerance&&last.close>high&&h.trend==='BUY')return result('Bullish breakout retest','BUY','Prior close broke resistance; latest candle revisited and closed above it. Await existing setup confirmation.',high);
 if(prev.close<low-tolerance&&last.high>=low-tolerance&&last.close<low&&h.trend==='SELL')return result('Bearish breakout retest','SELL','Prior close broke support; latest candle revisited and closed below it. Await existing setup confirmation.',low);
 if(last.close>high+tolerance||last.close<low-tolerance)return result('Breakout watch',last.close>high?'BUY':'SELL','A close beyond the prior range is visible. Wait for a later retest and confirmation.',last.close>high?high:low);
 if(last.high>high+tolerance&&last.close<high&&last.close>low)return result('Failed breakout watch','SELL','Price moved above resistance but closed back inside the range. Reversal is unconfirmed.',high);
 if(last.low<low-tolerance&&last.close>low&&last.close<high)return result('Failed breakout watch','BUY','Price moved below support but closed back inside the range. Reversal is unconfirmed.',low);
 if(h.regime==='Trending'&&m.trend===h.trend&&['BUY','SELL'].includes(h.trend))return result('Trend pullback watch',h.trend,'M15 and H1 slopes agree. Wait for a pullback and directional confirmation.');
 if(m.regime==='Ranging'&&h.regime==='Ranging'){
 const nearLow=last.close>=low&&last.close<=low+m.atr*.5,nearHigh=last.close<=high&&last.close>=high-m.atr*.5;
 return result('Range edge watch',nearLow&&!nearHigh?'BUY':nearHigh&&!nearLow?'SELL':'Neutral','Watch range edges for rejection; avoid the middle of the range.');
 }
 return wait('Mixed market structure: no preferred strategy.');
}


function walkForwardForecast(data,tf){
 const step=DECISION_FRAMES[tf]*1000, models=data?.frames?.[tf]??{};
 const histories=WEIGHT_MODELS.map(name=>({name,rows:new Map((Array.isArray(models[name]?.series)?models[name].series:[]).flatMap(p=>{
 const origin=Date.parse(p.origin_at),target=Date.parse(p.target_at),issued=Date.parse(p.issued_at),evaluated=Date.parse(p.evaluated_at);
 return [origin,target,issued,evaluated,p.reference_close,p.actual_close,p.predicted_close].every(Number.isFinite)&&target-origin===step&&issued>=origin&&issued<target&&evaluated>=target&&p.reference_close>0&&p.actual_close>0&&p.predicted_close>0?[[origin,{...p,origin,target,issued,evaluated}]]:[];
 }))})).filter(m=>m.rows.size>=31);
 if(histories.length<2)return {reason:'Waiting for at least two models with 31 timestamped completed forecasts.'};
 const origins=[...histories[0].rows.keys()].filter(t=>histories.every(m=>m.rows.has(t)&&Math.abs(m.rows.get(t).actual_close-histories[0].rows.get(t).actual_close)<1e-5&&Math.abs(m.rows.get(t).reference_close-histories[0].rows.get(t).reference_close)<1e-5)).sort((a,b)=>a-b);
 const samples=[];let lastTarget=-Infinity;
 for(const t of origins){
 if(t<lastTarget)continue;
 const training=origins.filter(s=>s<t&&s>=t-90*86400000&&histories.every(m=>m.rows.get(s).evaluated<=t)).slice(-100);
 // Non-overlapping training windows; no outcomes learned after the test origin.
 const prior=[];let end=-Infinity;
 for(const s of training){if(s>=end){prior.push(s);end=s+step}}
 if(prior.length<30)continue;
 const errors=histories.map(m=>prior.reduce((sum,s)=>sum+Math.abs(m.rows.get(s).predicted_close-m.rows.get(s).actual_close),0)/prior.length);
 const floor=Math.max(.01,errors.reduce((s,v)=>s+v,0)/errors.length*.25);
 const inverse=errors.map(v=>1/Math.max(floor,v)),total=inverse.reduce((s,v)=>s+v,0);
 const points=histories.map(m=>m.rows.get(t)),ref=points[0].reference_close,actual=points[0].actual_close;
 const equal=points.reduce((s,p)=>s+p.predicted_close,0)/points.length;
 const adaptive=points.reduce((s,p,i)=>s+p.predicted_close*(.5/points.length+.5*inverse[i]/total),0);
 samples.push({target:t+step,actual,ref,equal,adaptive});lastTarget=t+step;
 }
 if(!samples.length)return {reason:'No eligible test windows after 30 non-overlapping prior evaluated observations.',matched:origins.length};
 const metrics=key=>({mae:samples.reduce((s,p)=>s+Math.abs(p[key]-p.actual),0)/samples.length,direction:100*samples.filter(p=>Math.sign(p[key]-p.ref)===Math.sign(p.actual-p.ref)).length/samples.length});
 return {samples:samples.length,models:histories.map(m=>m.name),adaptive:metrics('adaptive'),equal:metrics('equal'),baseline:metrics('ref'),first:samples[0].target,last:samples.at(-1).target};
}


function TradingReplay(){
 const [data,setData]=useState(null),[cost,setCost]=useState('0.5'),[tf,setTf]=useState('M15'),[model,setModel]=useState('ensemble'),[state,setState]=useState('Not run');
 const [managed,setManaged]=useState(true);
 const controller=React.useRef(null);
 useEffect(()=>()=>controller.current?.abort(),[]);
 async function run(){
 controller.current?.abort();const c=new AbortController();controller.current=c;
 setState('Loading');setData(null);
 try{const response=await fetch('/api/direct-forecasts?replay=1',{cache:'no-store',signal:c.signal});if(!response.ok)throw Error();const result=await response.json();if(!c.signal.aborted){setData(result.replays??{});setState('Complete')}}
 catch{if(!c.signal.aborted)setState('Replay unavailable')}
 }
 const rows=data?.[tf]??{}, resultFor=costs=>managed?costs?.[cost]?.managed:costs?.[cost], selected=resultFor(rows[model]),curve=selected?.curve??[];
 const low=Math.min(0,...curve),high=Math.max(0,...curve),span=high-low||1;
 const y=v=>10+(high-v)/span*100,x=i=>10+280*i/Math.max(1,curve.length-1);
 return <SignalDisclosure title="Trading replay · after costs" storageKey="decision/replay" defaultOpen={false}>
 <p>Historical fixed-size forecast-direction simulation. No live orders.</p>
 <div className="manual-inputs"><label>Timeframe <select value={tf} onChange={e=>setTf(e.target.value)}>{Object.keys(DECISION_FRAMES).map(t=><option key={t}>{t}</option>)}</select></label>
 <label>Round-trip cost (USD/oz) <select value={cost} onChange={e=>setCost(e.target.value)}>{['0.25','0.5','1.0'].map(v=><option key={v}>{v}</option>)}</select></label>
 <label>Equity curve model <select value={model} onChange={e=>setModel(e.target.value)}>{[...WEIGHT_MODELS,'ensemble'].map(m=><option key={m} value={m}>{LABELS[m]??m}</option>)}</select></label>
 <label>Exit policy <select value={managed?'atr':'time'} onChange={e=>setManaged(e.target.value==='atr')}><option value="atr">ATR stop / target</option><option value="time">Forecast target time</option></select></label>
 <button onClick={run} disabled={state==='Loading'}>Run historical replay</button></div><p role="status">{state}</p>
 {data&&<table><thead><tr>{['Model','Trades','Skipped','Net USD','Win %','Profit factor','Expectancy','Closed-trade drawdown','Mean / SD'].map(v=><th key={v}>{v}</th>)}</tr></thead><tbody>{Object.entries(rows).map(([m,costs])=>{const v=resultFor(costs);return <tr key={m}><td>{LABELS[m]??m}</td><td>{v?.trades??0}</td><td>{v?.skipped??0}</td><td>{fmt(v?.net)}</td><td>{fmt(v?.win_rate)}</td><td>{fmt(v?.profit_factor)}</td><td>{fmt(v?.expectancy)}</td><td>{fmt(v?.drawdown)}</td><td>{fmt(v?.trade_mean_sd)}</td></tr>})}</tbody></table>}
 {data&&!Object.keys(rows).length&&<p>No completed forecasts for this timeframe.</p>}
 {curve.length>1&&<><h4>{LABELS[model]??model} · cumulative net USD per one-ounce trade</h4><svg viewBox="0 0 300 125" width="100%" role="img" aria-label="Simulated cumulative trade profit"><line x1="10" x2="290" y1={y(0)} y2={y(0)} stroke="currentColor" opacity=".4"/><polyline points={curve.map((v,i)=>x(i)+','+y(v)).join(' ')} fill="none" stroke="#38bdf8" strokeWidth="2"/><text x="10" y="122" fontSize="9" fill="currentColor">Start</text><text x="290" y="122" textAnchor="end" fontSize="9" fill="currentColor">{fmt(curve.at(-1))} USD</text></svg></>}
 {selected?.exits&&<p>Exit counts: {Object.entries(selected.exits).map(([k,v])=>k.replaceAll('_',' ')+': '+v).join(' · ')}</p>}
 {selected?.trades>0&&selected.trades<30&&<p>Exploratory: fewer than 30 simulated trades.</p>}
 <small>Last 30 days, up to 100 completed forecasts per model/frame. Entry at the first audited M1 open strictly after issuance, exit at recorded target close. Fixed one ounce, non-overlapping positions per model, skip missing audited windows and forecast moves no larger than cost. Costs are hypothetical all-in spread, commission and slippage assumptions, not broker quotes. Drawdown uses closed trades only. Mean/SD is unannualized per trade, not an annualized Sharpe ratio. ATR mode uses 14 prior audited M15 true ranges, a 1 ATR stop and 1.5 ATR target, or exits at the final M1 close. Stop wins ambiguous candles; gaps through stops use the bar open. Both modes reserve the entire forecast horizon to avoid overlapping trades. No regime breakdown or live decision-gate replay yet.</small>
 </SignalDisclosure>;
}


const PAPER_KEY='amir-paper-journal-v1';

function paperPerformance(rows){
 const n=rows.length;if(!n)return {n:0};
 const net=rows.reduce((s,t)=>s+t.net,0),wins=rows.filter(t=>t.net>0).length;
 const gain=rows.reduce((s,t)=>s+Math.max(0,t.net),0),loss=rows.reduce((s,t)=>s+Math.max(0,-t.net),0);
 let equity=0,peak=0,drawdown=0;
 for(const t of rows){equity+=t.net;peak=Math.max(peak,equity);drawdown=Math.max(drawdown,peak-equity)}
 const mean=net/n,sd=n>1?Math.sqrt(rows.reduce((s,t)=>s+(t.net-mean)**2,0)/(n-1)):null;
 return {n,net,win:100*wins/n,mean,pf:loss>0?gain/loss:null,drawdown,sd};
}

const SESSION_ZONES={Asia:'Asia/Tokyo',London:'Europe/London','New York':'America/New_York'};
const SESSION_CLOCKS=Object.fromEntries(Object.entries(SESSION_ZONES).map(([name,zone])=>[name,new Intl.DateTimeFormat('en-GB',{timeZone:zone,weekday:'short',hour:'2-digit',minute:'2-digit',hourCycle:'h23'})]));
function sessionClock(name,epoch){
 const parts=Object.fromEntries(SESSION_CLOCKS[name].formatToParts(new Date(epoch*1000)).map(p=>[p.type,p.value]));
 return {minute:Number(parts.hour)*60+Number(parts.minute),weekday:parts.weekday,label:parts.hour+':'+parts.minute};
}
function sessionContext(epoch){
 if(!Number.isFinite(epoch)||epoch<=0)return {name:'Unknown',clocks:{}};
 const clocks=Object.fromEntries(Object.keys(SESSION_ZONES).map(n=>[n,sessionClock(n,epoch)]));
 const active=(n,start,end)=>!['Sat','Sun'].includes(clocks[n].weekday)&&clocks[n].minute>=start*60&&clocks[n].minute<end*60;
 const asia=active('Asia',9,18),london=active('London',8,17),ny=active('New York',8,17);
 const name=london&&ny?'London–New York overlap':asia&&london?'Asia–London overlap':ny?'New York':london?'London':asia?'Asia':active('New York',17,20)?'Late US / rollover watch':'Outside core sessions';
 return {name,clocks};
}
function SessionIntelligence({frames}){
 const [now,setNow]=useState(Date.now()/1000);
 useEffect(()=>{const t=setInterval(()=>setNow(Date.now()/1000),15000);return()=>clearInterval(t)},[]);
 const context=sessionContext(now);
 const descriptions={'London–New York overlap':'Watch volatility and spread; do not assume momentum will continue.','Asia–London overlap':'Watch transitions in liquidity and range structure.','Asia':'Observe range development and verified price structure.','London':'Watch for range breaks and subsequent confirmation.','New York':'Watch continuation or reversal around USD releases.','Late US / rollover watch':'Check broker spreads and potential liquidity deterioration.','Outside core sessions':'Check broker availability and fresh data before interpreting signals.'};
 return <SignalDisclosure title="Trading session intelligence" storageKey="decision/sessions" defaultOpen={true} summary={context.name}>
 <h3>{context.name}</h3><p>{descriptions[context.name]}</p>
 <dl>{Object.entries(context.clocks).map(([name,v])=><div key={name}><dt>{name} local time</dt><dd>{v.weekday} {v.label}</dd></div>)}<div><dt>M15 market regime</dt><dd>{frames[0]?.regime??'Unavailable'}</dd></div><div><dt>M15 ATR</dt><dd>{fmt(frames[0]?.atr)}</dd></div></dl>
 <small>Analytical weekday windows: Tokyo 09–18, London 08–17, New York 08–17 in local time; late US 17–20. IANA time zones adjust for daylight saving. These are research labels, not broker trading hours or a holiday calendar. Session does not alter entry rules. See paper performance learning for outcomes grouped by entry session.</small>
 </SignalDisclosure>;
}

function PerformanceLearning({journal}){
 const [days,setDays]=useState('30'),[group,setGroup]=useState('regimeStrategy');
 const now=Date.now()/1000;
 const closed=journal.filter(t=>t.status==='CLOSED'&&Number.isFinite(t.net)&&Number.isFinite(t.closedAt)&&t.closedAt<=now&&t.closedAt>=now-Number(days)*86400).sort((a,b)=>a.closedAt-b.closedAt);
 const key=t=>group==='session'?sessionContext(t.openedAt).name:group==='sessionStrategy'?sessionContext(t.openedAt).name+' / '+(t.strategy||'Unknown'):group==='regimeStrategy'?(t.regime||'Unknown')+' / '+(t.strategy||'Unknown'):group==='providers'?String(t.providers??'Unknown')+' agreeing providers':String(t[group]??'Unknown');
 const groups=new Map();
 for(const t of closed){const k=key(t);if(!groups.has(k))groups.set(k,[]);groups.get(k).push(t)}
 const summary=paperPerformance(closed),recent=paperPerformance(closed.slice(-30)),prior=paperPerformance(closed.slice(-60,-30));
 const results=[...groups].map(([name,rows])=>({name,...paperPerformance(rows)})).sort((a,b)=>b.n-a.n||a.name.localeCompare(b.name));
 return <SignalDisclosure title="Continuous performance learning · paper evidence" storageKey="decision/learning" defaultOpen={false} summary={closed.length+' completed observations'}>
 <p>Observe which recorded conditions are associated with stronger or weaker simulated outcomes. No automatic changes to signal weights, strategy selection or live execution.</p>
 <div className="manual-inputs"><label>Lookback <select value={days} onChange={e=>setDays(e.target.value)}>{['7','30','90'].map(v=><option key={v} value={v}>{v} days</option>)}</select></label>
 <label>Group by <select value={group} onChange={e=>setGroup(e.target.value)}><option value="regimeStrategy">Regime and strategy</option><option value="regime">Market regime</option><option value="strategy">Strategy</option><option value="direction">Direction</option><option value="providers">Provider agreement count</option><option value="session">Entry session</option><option value="sessionStrategy">Entry session and strategy</option></select></label></div>
 {!closed.length?<p role="status">No completed paper trades in this period. Enable paper trading to collect prospective observations.</p>:<>
 <dl>{[['Completed trades',summary.n],['Net USD',fmt(summary.net)],['Win rate',fmt(summary.win)+'%'],['Expectancy / trade',fmt(summary.mean)],['Closed-trade drawdown',fmt(summary.drawdown)]].map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
 <table><thead><tr>{['Group','Samples','Net USD','Win %','Expectancy','Profit factor','Evidence'].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{results.map(v=><tr key={v.name}><td>{v.name}</td><td>{v.n}</td><td>{fmt(v.net)}</td><td>{fmt(v.win)}</td><td>{fmt(v.mean)}</td><td>{fmt(v.pf)}</td><td>{v.n<30?'Insufficient samples':v.mean<0?'Negative observed expectancy':v.mean>0?'Positive observed expectancy':'Flat observed expectancy'}</td></tr>)}</tbody></table>
 <h4>Recent versus preceding performance</h4>
 {recent.n===30&&prior.n===30?<p>Last 30 trades: {fmt(recent.mean)} USD/trade · previous 30: {fmt(prior.mean)} USD/trade · change {fmt(recent.mean-prior.mean)} USD/trade.</p>:<p>Requires 60 completed trades in the selected lookback ({closed.length}/60).</p>}
 </>}
 <small>Descriptive research only. Minimum 30 observations per group is an experimental reporting threshold, not statistical proof. Session labels derive from recorded simulated entry timestamps; other group labels reflect context recorded at signal time; provider agreement count is not individual model attribution. Paper outcomes use fixed one-ounce sizing and assumed costs. Missing or cancelled trades are excluded. Results are browser-local and may be affected by monitoring gaps and selection bias.</small>
 </SignalDisclosure>;
}

function PaperJournal({action,candidate,eligible,frames,strategy}){
 const [journal,setJournal]=useState(()=>{try{const v=JSON.parse(localStorage.getItem(PAPER_KEY)||'[]');return Array.isArray(v)?v:[]}catch{return []}});
 const [enabled,setEnabled]=useState(false),[message,setMessage]=useState('Disabled until explicitly enabled');
 const current=React.useRef(null);
 current.current={action,candidate,eligible,frames,strategy,enabled};
 const running=React.useRef(false);
 useEffect(()=>{
  let stopped=false;const controller=new AbortController();
  async function poll(){
   if(running.current)return;running.current=true;
   try{
    const response=await fetch('/api/market?symbol=XAUUSD_l&timeframe=M1&limit=180',{cache:'no-store',signal:AbortSignal.any([controller.signal,AbortSignal.timeout(10000)])});
    if(!response.ok)throw Error();const payload=await response.json();if(stopped)return;
    const now=Math.floor(Date.now()/1000);
    const bars=(Array.isArray(payload.bars)?payload.bars:[]).filter(b=>b.source==='ea_utc'&&[b.time,b.open,b.high,b.low,b.close].every(Number.isFinite)&&b.low>0&&b.low<=Math.min(b.open,b.close)&&b.high>=Math.max(b.open,b.close)&&b.time+60<=now).sort((a,b)=>a.time-b.time);
    const latest=bars.at(-1),s=current.current;
    // Serialize across tabs where supported. Never fall back to unsafe concurrent writes.
    if(!navigator.locks){setMessage('Browser locking unavailable; journal paused.');return}
    await navigator.locks.request(PAPER_KEY,()=> {
     if(stopped)return;
     let list=JSON.parse(localStorage.getItem(PAPER_KEY)||'[]');
     if(!Array.isArray(list))throw Error();
     let issue='';
     list=list.map(t=>{
      if(!['PENDING','OPEN'].includes(t.status))return t;
      let next={...t};
      for(const b of bars){
       if(b.time<next.nextBar)continue;
       if(b.time!==next.nextBar){issue='Missing verified M1 candles; position paused.';break}
       if(next.status==='PENDING'){
        if(b.time>=next.expires||b.open<next.zone[0]||b.open>next.zone[1]){
         return {...next,status:'CANCELLED',reason:'Expired or next open outside entry zone',closedAt:b.time};
        }
        next={...next,status:'OPEN',entry:b.open,openedAt:b.time};
       }
       const sign=next.direction==='BUY'?1:-1;
       let exit=null,reason='';
       if(sign*(b.open-next.stop)<=0){exit=b.open;reason='Stop gap'}
       else if(sign*(b.open-next.target)>=0){exit=next.target;reason='Target'}
       else {
        const sl=sign===1?b.low<=next.stop:b.high>=next.stop,tp=sign===1?b.high>=next.target:b.low<=next.target;
        if(sl){exit=next.stop;reason=tp?'Ambiguous candle — stop first':'Stop'}
        else if(tp){exit=next.target;reason='Target'}
        else if(b.time+60>=next.openedAt+3600){exit=b.close;reason='Time exit'}
       }
       if(exit!==null)return {...next,status:'CLOSED',exit,reason,closedAt:b.time+60,net:sign*(exit-next.entry)-next.cost};
       next.nextBar=b.time+60;
      }
      return next;
     });
     const d=s.candidate?.data,l=d?.setup?.levels;
     if(s.enabled&&paperRisk(list,now).blockers.length===0&&s.action!=='WAIT'&&latest&&now-latest.time-60<=120&&d?.setup?.id!=null&&Number.isFinite(d.setup.expires_at)&&d.setup.expires_at>now+60&&!list.some(t=>['PENDING','OPEN'].includes(t.status))){
      const keys=s.eligible.filter(x=>x.data?.setup?.direction===s.action&&x.data?.setup?.id!=null).map(x=>x.provider+':'+x.data.setup.id);
      if(keys.length>=2&&!list.some(t=>t.keys?.some(k=>keys.includes(k)))&&list.length<1000){
       list.push({id:keys.join('|'),keys,status:'PENDING',direction:s.action,signalAt:now,nextBar:(Math.floor(now/60)+1)*60,expires:d.setup.expires_at,zone:[...l.zone],stop:l.stop,target:l.tp1,cost:0.5,regime:s.frames[0]?.regime,strategy:d.setup.strategy??s.strategy.name,providers:keys.length});
      }
     }
     localStorage.setItem(PAPER_KEY,JSON.stringify(list));setJournal(list);
     setMessage(issue||(s.enabled&&paperRisk(list,now).blockers.length?paperRisk(list,now).blockers.join(' · '):s.enabled?'Monitoring verified M1 candles':'New entries disabled; existing positions monitored'));
    });
   }catch{if(!stopped)setMessage('Paper journal or market data unavailable; paused.')}
   finally{running.current=false}
  }
  poll();const timer=setInterval(poll,15000);
  return()=>{stopped=true;controller.abort();clearInterval(timer)};
 },[]);
 const closed=journal.filter(t=>t.status==='CLOSED'&&Number.isFinite(t.net));
 const net=closed.reduce((a,t)=>a+t.net,0),wins=closed.filter(t=>t.net>0).length;
 return <SignalDisclosure title="Paper trading journal · simulation only" storageKey="decision/paper" defaultOpen={true}>
 <p role="status">{message}</p><button onClick={()=>setEnabled(v=>!v)} aria-pressed={enabled}>{enabled?'Disable new paper entries':'Enable paper trading'}</button>
 <dl>{[['Pending / open',journal.filter(t=>['PENDING','OPEN'].includes(t.status)).length],['Closed trades',closed.length],['Net USD (one ounce)',fmt(net)],['Win rate',closed.length?fmt(100*wins/closed.length)+'%':'—']].map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
 <table><thead><tr>{['Signal UTC','Direction','Status','Entry','SL','TP','Regime / strategy','Exit reason','Net USD'].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{journal.slice(-30).reverse().map(t=><tr key={t.id}><td>{new Date(t.signalAt*1000).toISOString()}</td><td>{t.direction}</td><td>{t.status}</td><td>{fmt(t.entry)}</td><td>{fmt(t.stop)}</td><td>{fmt(t.target)}</td><td>{t.regime} / {t.strategy}</td><td>{t.reason??'—'}</td><td>{fmt(t.net)}</td></tr>)}</tbody></table>
 <PerformanceLearning journal={journal}/>
 <small>Browser-local experimental journal, not a server worker. New entries require explicit enablement each page visit and a confirmed decision. Entry at next verified M1 open inside the saved zone; one ounce, $0.50 assumed costs, one pending/open position, stop-first ambiguity and 60-minute time exit. Only runs while this page is open; gaps beyond available history pause positions. Up to 1000 records; no real orders or broker fills.</small>
 </SignalDisclosure>;
}


const DECISION_ALERT_KEY='amir-decision-alerts-v1';
function DecisionAlerts({action,rows,frames,newsHold}){
 const [enabled,setEnabled]=useState(false),[native,setNative]=useState(false),[issue,setIssue]=useState('');
 const [history,setHistory]=useState(()=>{try{const v=JSON.parse(localStorage.getItem(DECISION_ALERT_KEY)||'[]');return Array.isArray(v)?v:[]}catch{return []}});
 const baseline=React.useRef(Date.now()/1000),previous=React.useRef(null);
 const current=React.useRef(null);current.current={action,rows,frames,newsHold,enabled,native};
 useEffect(()=>{
 let stopped=false,busy=false;
 async function check(){
 if(busy||!current.current.enabled)return;busy=true;
 try{
 if(!navigator.locks){setIssue('Browser locking unavailable; alerts paused.');return}
 await navigator.locks.request(DECISION_ALERT_KEY,()=>{
 if(stopped||!current.current.enabled)return;
 const s=current.current,now=Date.now()/1000,events=[];
 const add=(id,title,body)=>events.push({id,title,body,at:now});
 const active=s.rows.filter(({data:d})=>d?.setup?.id!=null&&Number.isFinite(d.setup.expires_at)&&d.setup.expires_at>now&&!d.data_issue&&d.alignment?.fresh===true&&d.alignment?.verified?.M15===true&&d.alignment?.verified?.H1===true);
 const confirmed=active.filter(({data:d})=>d.status==='ENTRY_CONFIRMED'&&d.setup.direction===s.action);
 if(['BUY','SELL'].includes(s.action)&&confirmed.length>=2){
 for(const {provider,data:d} of confirmed)add('confirmed:'+provider+':'+d.setup.id,'Confirmed '+s.action+' decision','XAUUSD · '+LABELS[provider]+' · review the decision panel and live quote.');
 }
 if(s.action==='WAIT'&&!s.newsHold&&s.frames[0]?.regime!=='Unavailable'&&s.frames[0]?.regime!=='High volatility'&&Number.isFinite(s.frames[0]?.atr)&&s.frames[0].atr>0){
 for(const {provider,data:d} of active){
 const z=d.setup?.levels?.zone;
 if(!['WAIT_FOR_RETEST','WAIT_FOR_CONFIRMATION','ENTRY_CONFIRMED'].includes(d.status)||!Array.isArray(z)||z.length!==2||![...z,d.price].every(Number.isFinite)||z[0]>z[1])continue;
 const distance=Math.max(z[0]-d.price,d.price-z[1],0);
 if(distance<=.25*s.frames[0].atr)add('near:'+provider+':'+d.setup.id,'Entry zone watch — not confirmed','XAUUSD · '+LABELS[provider]+' · '+d.setup.direction+' · distance '+fmt(distance));
 }
 }
 const prior=previous.current;
 if(prior&&prior.action!=='WAIT'&&s.action==='WAIT')add('lost:'+prior.key+':'+prior.since,'Decision no longer confirmed','XAUUSD · previous '+prior.action+' decision returned to WAIT. Check current blockers.');
 const key=confirmed.map(x=>x.provider+':'+x.data.setup.id).sort().join('|');
 previous.current={action:s.action,key,since:prior?.key===key&&prior.action===s.action?prior.since:now};
 const paper=JSON.parse(localStorage.getItem(PAPER_KEY)||'[]');
 if(Array.isArray(paper))for(const t of paper){
 if(t.status==='CLOSED'&&Number.isFinite(t.closedAt)&&t.closedAt>=baseline.current&&Number.isFinite(t.net))add('paper:'+t.id,'Paper trade closed',t.direction+' · '+t.reason+' · simulated P/L '+fmt(t.net)+' USD');
 }
 let saved=JSON.parse(localStorage.getItem(DECISION_ALERT_KEY)||'[]');if(!Array.isArray(saved))throw Error();
 const seen=new Set(saved.map(e=>e.id)),fresh=events.filter(e=>{if(seen.has(e.id))return false;seen.add(e.id);return true});
 // Merge confirmed provider notices into one visible notification per poll.
 saved=[...fresh,...saved].slice(0,1000);localStorage.setItem(DECISION_ALERT_KEY,JSON.stringify(saved));setHistory(saved);setIssue('');
 if(s.native&&typeof Notification!=='undefined'&&Notification.permission==='granted'){
 const confirmedFresh=fresh.filter(e=>e.id.startsWith('confirmed:'));
 const notices=[...fresh.filter(e=>!e.id.startsWith('confirmed:')),...(confirmedFresh.length?[{...confirmedFresh[0],body:'XAUUSD · confirmed provider agreement. Review current decision and live quote.'}]:[])];
 for(const e of notices){try{new Notification(e.title,{body:e.body,tag:e.id})}catch{setIssue('Desktop notification unavailable; see alert history.')}}
 }
 });
 }catch{if(!stopped)setIssue('Alert storage unavailable; paused.')}finally{busy=false}
 }
 const timer=setInterval(check,5000);return()=>{stopped=true;clearInterval(timer)};
 },[]);
 async function enableNative(){
 if(typeof Notification==='undefined'){setIssue('Desktop notifications unsupported.');return}
 try{const permission=await Notification.requestPermission();setNative(permission==='granted');if(permission!=='granted')setIssue('Desktop permission not granted; in-page alerts still available.')}catch{setIssue('Desktop permission unavailable.')}
 }
 return <SignalDisclosure title="Intelligent trading alerts" storageKey="decision/alerts" defaultOpen={true} summary={enabled?'Monitoring':'Disabled'}>
 <div className="manual-buttons"><button aria-pressed={enabled} onClick={()=>{if(!enabled){baseline.current=Date.now()/1000;previous.current=null}setEnabled(v=>!v)}}>{enabled?'Disable alerts':'Enable alerts'}</button>
 <button onClick={()=>native?setNative(false):enableNative()} aria-pressed={native}>{native?'Disable desktop notifications':'Enable desktop notifications'}</button></div>
 <p role="status">{issue||(enabled?'Checking current decision every 5 seconds.':'Alerts disabled; saved history remains visible.')}</p>
 <table><thead><tr><th>Observed UTC</th><th>Event</th><th>Details</th></tr></thead><tbody>{history.slice(0,20).map(e=><tr key={e.id}><td>{new Date(e.at*1000).toISOString()}</td><td>{e.title}</td><td>{e.body}</td></tr>)}</tbody></table>
 <small>Opt-in each page visit. Alerts run only while AI Signals is open; browser throttling may delay them. Entry-zone watch uses 0.25 M15 ATR and is not an entry signal. Duplicate IDs retained for the last 1000 events locally. Returning to WAIT is not necessarily setup invalidation. Paper results are simulated. No orders are placed.</small>
 </SignalDisclosure>;
}


function paperRisk(journal,now){
 const closed=journal.filter(t=>t.status==='CLOSED'&&Number.isFinite(t.net)&&Number.isFinite(t.closedAt)&&t.closedAt<=now).sort((a,b)=>a.closedAt-b.closedAt);
 const day=Math.floor(now/86400)*86400;
 const today=closed.filter(t=>t.closedAt>=day),net=today.reduce((s,t)=>s+t.net,0);
 let streak=0;for(let i=closed.length-1;i>=0&&closed[i].net<0;i--)streak++;
 const recent=today.filter(t=>Number.isFinite(t.openedAt)&&t.openedAt>=day).length;
 const last=closed.at(-1),cooldown=last?.net<0?Math.max(0,last.closedAt+900-now):0;
 const blockers=[];
 if(net<=-10)blockers.push('Paper daily net loss limit reached');
 if(recent>=5)blockers.push('Paper daily trade limit reached');
 if(streak>=3&&last?.closedAt>=day)blockers.push('Three consecutive paper losses; pause until next UTC day');
 if(cooldown>0)blockers.push('Paper loss cooldown active');
 return {net,streak,recent,cooldown,blockers};
}
function RiskIntelligence({frames,newsHold,action,candidate}){
 const [quote,setQuote]=useState(null),[issue,setIssue]=useState('Waiting for broker quote'),[paper,setPaper]=useState(null),[risk,setRisk]=useState('0.25'),[clock,setClock]=useState(Date.now()/1000);
 useEffect(()=>{
 const controller=new AbortController();let busy=false;
 async function update(){
 const now=Date.now()/1000;setClock(now);
 try{const j=JSON.parse(localStorage.getItem(PAPER_KEY)||'[]');setPaper(Array.isArray(j)?paperRisk(j,now):null)}catch{setPaper(null)}
 if(busy)return;busy=true;
 try{const r=await fetch('/api/manual-entry/quote',{cache:'no-store',signal:AbortSignal.any([controller.signal,AbortSignal.timeout(4500)])});const d=await r.json();if(!controller.signal.aborted){setQuote(r.ok?d:null);setIssue(r.ok?'':d.detail??'Broker quote unavailable')}}
 catch{if(!controller.signal.aborted){setQuote(null);setIssue('Broker quote unavailable')}}finally{busy=false}
 }
 update();const t=setInterval(update,5000);return()=>{controller.abort();clearInterval(t)};
 },[]);
 const fresh=quote&&Number.isFinite(quote.quote_at)&&clock-quote.quote_at>=-2&&clock-quote.quote_at<=15&&[quote.bid,quote.ask].every(Number.isFinite)&&quote.ask>quote.bid&&quote.bid>0;
 const spread=fresh?quote.ask-quote.bid:null,atr=frames[0]?.atr,ratio=Number.isFinite(spread)&&Number.isFinite(atr)&&atr>0?spread/atr:null;
 const flags=[...(!fresh?[issue||'Quote stale or invalid']:[]),...(ratio===null?['Spread/ATR unavailable']:ratio>.15?['Spread exceeds 15% of M15 ATR']:[]),...(newsHold?['News risk or calendar unavailable']:[]),...(frames.slice(0,2).some(f=>f.regime==='High volatility'||f.regime==='Unavailable')?['Volatility or data quality warning']:[])];
 const l=candidate?.data?.setup?.levels;
 const capital=fresh&&[quote.balance,quote.equity].every(Number.isFinite)?Math.min(quote.balance,quote.equity):null;
 const riskValue=Number(risk),riskValid=fresh&&Number.isFinite(quote.max_risk_percent)&&riskValue>0&&riskValue<=Math.min(.5,quote.max_risk_percent);
 const budget=riskValid&&capital>0?capital*riskValue/100:null;
 const liveEntry=fresh?(action==='BUY'?quote.ask:quote.bid):null;
 const inZone=action!=='WAIT'&&l&&Number.isFinite(liveEntry)&&liveEntry>=l.zone[0]&&liveEntry<=l.zone[1];
 const size=inZone&&budget!==null&&flags.length===0?positionSize({balance:capital,risk:riskValue,currency:quote.currency,spec:quote,levels:{...l,cost:Math.max(l.cost??NaN,quote.cost??NaN)}}):null;
 return <SignalDisclosure title="Risk management intelligence" storageKey="decision/risk" defaultOpen={true} summary={flags.length?'Review warnings':'Market checks clear'}>
 <h3>Broker and market checks</h3><p role="status">{flags.length?flags.join(' · '):'Current market checks clear; existing execution checks still apply.'}</p>
 <dl>{[['Balance / equity',fresh?fmt(quote.balance)+' / '+fmt(quote.equity)+' '+quote.currency:'—'],['Spread (price units)',fmt(spread)],['Spread / M15 ATR',ratio===null?'—':fmt(ratio*100)+'%'],['Estimated risk budget',budget===null?'—':fmt(budget)+' '+quote.currency],['Estimated volume',size===null?'—':String(size)+' lots']].map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
 <label>Planning risk % <input type="number" min="0.01" max="0.5" step="0.05" value={risk} onChange={e=>setRisk(e.target.value)}/></label>
 <small>Planning only. Volume uses the existing broker-aware sizing helper, widest setup stop distance and the greater available cost estimate. It is not order approval. Actual daily account P/L and open-position exposure are not available here.</small>
 <h3>Paper trading risk controls · UTC day</h3>
 {paper?<><dl>{[['Daily realized net (USD, one ounce)',fmt(paper.net)],['Daily completed entries',paper.recent+' / 5'],['Consecutive losses',paper.streak],['Cooldown remaining',Math.ceil(paper.cooldown/60)+' min']].map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl><p role="status">{paper.blockers.length?paper.blockers.join(' · '):'Paper risk limits clear.'}</p></>:<p>Paper history unavailable.</p>}
 <small>Experimental paper-only limits: $10 realized daily net loss, five completed same-day entries, three consecutive losses until next UTC day, and 15-minute cooldown after a loss. Existing simulated positions continue to be monitored. These limits do not restrict real MT5 orders.</small>
 </SignalDisclosure>;
}


const INTERMARKET_DEFAULTS=[['Dollar index','DXY'],['US 10-year yield',''],['US real yield',''],['Silver','XAGUSD_l'],['VIX','VIX'],['S&P 500','']];
function intermarketStats(gold,other,now){
 const series=bars=>new Map((Array.isArray(bars)?bars:[]).filter(b=>b.source==='ea_utc'&&Number.isFinite(b.time)&&Number.isFinite(b.close)&&b.close>0&&b.time+3600<=now).map(b=>[b.time,b.close]));
 const a=series(gold),b=series(other),last=Math.max(...b.keys()),goldLast=Math.max(...a.keys());
 if(!b.size)return {status:'No verified bars'};
 const fresh=now-last-3600<=7200;
 const prior=b.get(last-3600),change=prior?100*(b.get(last)/prior-1):null;
 if(!fresh)return {status:'Stale / closed market',last,price:b.get(last)};
 if(goldLast!==last||now-goldLast-3600>7200)return {status:'Gold / instrument not synchronized',last,price:b.get(last),change};
 const pairs=[];
 for(const t of [...b.keys()].sort((x,y)=>x-y)){
 if(a.has(t)&&a.has(t-3600)&&b.has(t-3600))pairs.push([Math.log(a.get(t)/a.get(t-3600)),Math.log(b.get(t)/b.get(t-3600))]);
 }
 const p=pairs.slice(-48),n=p.length;
 let correlation=null;
 if(n>=24){
 const x=p.reduce((s,v)=>s+v[0],0)/n,y=p.reduce((s,v)=>s+v[1],0)/n;
 const xx=p.reduce((s,v)=>s+(v[0]-x)**2,0),yy=p.reduce((s,v)=>s+(v[1]-y)**2,0);
 if(xx>0&&yy>0)correlation=Math.max(-1,Math.min(1,p.reduce((s,v)=>s+(v[0]-x)*(v[1]-y),0)/Math.sqrt(xx*yy)));
 }
 return {status:n>=24?'Fresh matched bars':'Insufficient matched returns',last,price:b.get(last),change,n,correlation};
}
function IntermarketAnalysis(){
 const [symbols,setSymbols]=useState(()=>{try{const v=JSON.parse(localStorage.getItem('amir-intermarket-symbols-v1')||'null');return INTERMARKET_DEFAULTS.map(([name,s],i)=>typeof v?.[i]==='string'?v[i]:s)}catch{return INTERMARKET_DEFAULTS.map(v=>v[1])}});
 const [applied,setApplied]=useState(symbols),[data,setData]=useState({}),[clock,setClock]=useState(Date.now()/1000),[issue,setIssue]=useState('');
 useEffect(()=>{
 const controller=new AbortController();let busy=false;
 async function load(){
 if(busy)return;busy=true;
 const read=async symbol=>{try{const r=await fetch('/api/market?symbol='+encodeURIComponent(symbol)+'&timeframe=H1&limit=120',{cache:'no-store',signal:AbortSignal.any([controller.signal,AbortSignal.timeout(10000)])});return r.ok?(await r.json()).bars:null}catch{return null}};
 try{
 const names=[...new Set(['XAUUSD_l',...applied.filter(s=>/^[A-Za-z0-9_.-]{1,32}$/.test(s))])];
 const result=await Promise.all(names.map(async s=>[s,await read(s)]));
 if(!controller.signal.aborted){setData(Object.fromEntries(result));setClock(Date.now()/1000)}
 }finally{busy=false}
 }
 setData({});load();const t=setInterval(load,60000);return()=>{controller.abort();clearInterval(t)};
 },[applied]);
 function apply(){
 if(symbols.some(s=>s&&!/^[A-Za-z0-9_.-]{1,32}$/.test(s))){setIssue('Use exact MT5 symbols, letters/numbers/underscore/dot/hyphen only.');return}
 setIssue('');setApplied([...symbols]);try{localStorage.setItem('amir-intermarket-symbols-v1',JSON.stringify(symbols))}catch{setIssue('Symbols applied for this visit only.')}
 }
 return <SignalDisclosure title="Intermarket analysis · verified H1 context" storageKey="decision/intermarket" defaultOpen={false}>
 <p>Compare gold with broker instruments using stored closed H1 bars. Symbol names are configurable examples; confirm exact broker symbols and instrument units before using them.</p>
 <div className="manual-inputs">{INTERMARKET_DEFAULTS.map(([name],i)=><label key={name}>{name} <input value={symbols[i]} placeholder="Exact MT5 symbol" onChange={e=>setSymbols(v=>v.map((s,j)=>i===j?e.target.value.trim():s))}/></label>)}<button onClick={apply}>Apply symbols</button></div>
 {issue&&<p role="status">{issue}</p>}
 <table><thead><tr>{['Instrument','Symbol','Last H1 close','1h return','Gold correlation','Matched returns','Status','Candle close UTC'].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{INTERMARKET_DEFAULTS.map(([name],i)=>{
 const s=applied[i],v=!s?{status:'Not configured'}:s==='XAUUSD_l'?{status:'Choose a distinct instrument'}:!Object.hasOwn(data,s)?{status:'Loading'}:data[s]===null?{status:'Feed unavailable'}:intermarketStats(data.XAUUSD_l,data[s],clock);
 return <tr key={name}><td>{name}</td><td>{s||'—'}</td><td>{fmt(v.price)}</td><td>{Number.isFinite(v.change)?fmt(v.change)+'%':'—'}</td><td>{fmt(v.correlation)}</td><td>{v.n??'—'}</td><td>{v.status}</td><td>{Number.isFinite(v.last)?new Date((v.last+3600)*1000).toISOString():'—'}</td></tr>
 })}</tbody></table>
 <small>Correlation uses up to 48 matched one-hour log returns from the latest 120 H1 bars per instrument, at least 24 required. Missing hours are not bridged; stale or mismatched latest closes suppress correlation. Refresh every minute. Yield rows are only meaningful if the configured symbol actually represents the yield, not a bond price. Broker CFDs are not necessarily official index or yield feeds. Correlation is descriptive, not causation or a trade gate. Attach the existing collector to each available instrument to populate data; no external feed is assumed.</small>
 </SignalDisclosure>;
}

function SignalDecision({monitors,calendar}) {
 const evidence=useDecisionEvidence();
 const release=calendar?.release;
 const rows=PROVIDERS.map(provider=>({provider,data:monitors[provider]?.data}));
 const now=Date.now()/1000;
 const eligible=rows.filter(({data:d})=>d?.status==='ENTRY_CONFIRMED' && !d.data_issue &&
  ['BUY','SELL'].includes(d.setup?.direction) && Number.isFinite(d.setup?.expires_at) && d.setup.expires_at>now &&
  d.alignment?.fresh===true && d.alignment?.verified?.M15===true && d.alignment?.verified?.H1===true);
 const directions=new Set(eligible.map(r=>r.data.setup.direction));
 const newsHold=!Array.isArray(calendar?.events)||calendar.cached===true||calendar.events.some(e=>Number.isFinite(e.at)&&now>=e.at-1800&&now<e.at+1800)||(Number.isFinite(release?.at)&&now>=release.at-1800&&(!Number.isFinite(release.expires_at)||now<release.expires_at));
 const frames=Object.keys(DECISION_FRAMES).map(tf=>({tf,...frameEvidence(evidence.bars[tf],tf,now),arima:forecastEvidence(evidence.forecasts,tf,now)}));
 const strategy=strategyContext(frames,evidence.bars,newsHold);
 const weighted=Object.keys(DECISION_FRAMES).map(tf=>({tf,...weightedOutlook(evidence.forecasts,tf,now)}));
 const validation=Object.keys(DECISION_FRAMES).map(tf=>({tf,...walkForwardForecast(evidence.forecasts,tf)}));
 const candidate=eligible.length>=2 && directions.size===1 && !newsHold ? eligible[0] : null;
 const d=candidate?.data, l=d?.setup?.levels;
 const valid=l && Array.isArray(l.zone) && l.zone.length===2 && [...l.zone,l.stop,l.tp1,l.reward_risk,d.price].every(Number.isFinite) &&
  l.zone[0]<=d.price && d.price<=l.zone[1] && l.reward_risk>=1.5 &&
  (d.setup.direction==='BUY'?l.stop<l.zone[0]&&l.tp1>l.zone[1]:l.stop>l.zone[1]&&l.tp1<l.zone[0]);
 const conflict=rows.some(({data})=>['BUY','SELL'].includes(data?.setup?.direction)&&data.status==='ENTRY_CONFIRMED'&&data.setup.direction!==d?.setup?.direction);
 const contextReady=frames.slice(0,2).every(f=>f.trend===d?.setup?.direction&&f.regime!=='High volatility'&&f.regime!=='Unavailable');
 const action=valid&&!conflict&&contextReady?d.setup.direction:'WAIT';
 return <section className="panel manual-setup" id="signals-decision">
  <div className="heading"><div><h2>AI Trading Decision · XAUUSD</h2><p>Manual decision support · experimental consensus</p></div><strong className={action==='BUY'?'green':action==='SELL'?'red':''}>{action}</strong></div>
  <p role="status">{newsHold?'News calendar unavailable or release risk window active.':action!=='WAIT'?'Confirmed setups agree; review live quote and risk before entering.':eligible.length<2?'Waiting for at least two verified, confirmed setups.':directions.size!==1?'Confirmed providers disagree.':!contextReady?'Waiting for verified M15/H1 Kalman alignment and acceptable volatility.':'Waiting for valid entry zone, reward/risk and agreement.'}</p>
  <dl>{[['Confirmed providers',eligible.length+' / '+rows.length],['Entry zone',action==='WAIT'?'—':l.zone.map(fmt).join(' – ')],['Stop loss',action==='WAIT'?'—':fmt(l.stop)],['Take profit',action==='WAIT'?'—':fmt(l.tp1)],['Reward / risk',action==='WAIT'?'—':fmt(l.reward_risk)+':1'],['Plan source',action==='WAIT'?'—':LABELS[candidate.provider]]].map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
  <SignalDisclosure title="Dynamic strategy selection" storageKey="decision/strategy" defaultOpen={true} summary={strategy.name}>
   <h3>{strategy.name}</h3><p>{strategy.reason}</p>
   <dl>{[['Research bias',strategy.bias],['Prior support',fmt(strategy.low)],['Prior resistance',fmt(strategy.high)],['Watch level',fmt(strategy.level)],['Confirmed plan strategy',action==='WAIT'?'—':d.setup.strategy??'—']].map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
   <small>Experimental strategy watch, not a confirmed entry. Uses the prior 20 M15 candles excluding the latest two, a 0.15 ATR breakout tolerance and 0.5 ATR range-edge distance. Existing setup engine remains authoritative; this section does not place orders or override its entry gate.</small>
  </SignalDisclosure>
  <SignalDisclosure title="Provider agreement and blockers" storageKey="decision/providers" defaultOpen={false}>
   <dl>{rows.map(({provider,data})=><div key={provider}><dt>{LABELS[provider]}</dt><dd>{data?.status??'Unavailable'} · {data?.setup?.direction??'—'}</dd><dd>{data?.data_issue??data?.next_action??'Waiting for monitor'}</dd></div>)}</dl>
  </SignalDisclosure>
  <SignalDisclosure title="Market regime · multi-timeframe intelligence" storageKey="decision/context" defaultOpen={true}>
 <table><thead><tr>{['Frame','Kalman slope','Regime','ATR (14)','ARIMA outlook','ARIMA evaluated','MAE / baseline'].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{frames.map(f=><tr key={f.tf}><td>{f.tf}</td><td>{f.trend}</td><td>{f.regime}</td><td>{fmt(f.atr)}</td><td>{f.arima.trend}</td><td>{f.arima.samples??'—'}</td><td>{fmt(f.arima.mae)} / {fmt(f.arima.baseline)}</td></tr>)}</tbody></table>
 <small>Regime uses 40 consecutive verified closed candles, ATR ratio and 20-bar price efficiency. M15/H1 Kalman slope gates the setup; H4 and unexpired ARIMA forecasts are research context only. Thresholds are experimental, not backtested.</small>
 </SignalDisclosure>
 <SignalDisclosure title="Adaptive model weighting · matched forecast performance" storageKey="decision/weights" defaultOpen={true}>
 {weighted.map(f=><div key={f.tf} className="entry-alignment"><h4>{f.tf} · {f.trend??'Unavailable'}</h4>
 {f.reason?<p>{f.reason} {f.samples!=null?f.samples+'/30':''}</p>:<><p>Weighted forecast {fmt(f.prediction)} · reference {fmt(f.reference)} · {f.samples} matched completed observations · target {new Date(f.target).toLocaleString()}</p>
 <table><thead><tr><th>Model</th><th>MAE</th><th>Weight</th><th>Forecast</th></tr></thead><tbody>{f.rows.map(m=><tr key={m.name}><td>{LABELS[m.name]??m.name.toUpperCase()}</td><td>{fmt(m.mae)}</td><td>{(m.weight*100).toFixed(1)}%</td><td>{fmt(m.prediction)}</td></tr>)}</tbody></table></>}
 </div>)}
 <small>Research only. Weights use up to 100 shared completed outcomes from the prior 90 days, with at least 30 required. Lower MAE earns higher weight, blended equally with uniform weighting. Existing ensemble excluded to avoid double counting. Neutral band is 25% of weighted MAE. No probability or trading profitability is inferred.</small>
 </SignalDisclosure>
 <SignalDisclosure title="Walk-forward forecast validation" storageKey="decision/validation" defaultOpen={true}>
 <p>Chronological held-out forecasts: adaptive weighting versus equal weights and no-change baseline.</p>
 {validation.map(v=><div key={v.tf} className="entry-alignment"><h4>{v.tf}</h4>{v.reason?<p>{v.reason} {v.matched!=null?'Matched origins: '+v.matched:''}</p>:<>
 <p>{v.samples} held-out non-overlapping windows · {v.models.join(', ')} · {new Date(v.first).toLocaleString()} – {new Date(v.last).toLocaleString()}</p>
 <table><thead><tr><th>Method</th><th>MAE (USD/oz)</th><th>Direction accuracy</th></tr></thead><tbody>{[['Adaptive',v.adaptive],['Equal weights',v.equal],['No change',v.baseline]].map(([name,m])=><tr key={name}><td>{name}</td><td>{fmt(m.mae)}</td><td>{fmt(m.direction)}%</td></tr>)}</tbody></table>
 {v.samples<30&&<small>Exploratory: fewer than 30 held-out windows.</small>}</>}</div>)}
 <small>Only outcomes evaluated by the test origin train weights. Forecasts are issued before target, not necessarily before the reference close. This is forecast validation, not an executable trade backtest; no win rate, P/L, Sharpe or drawdown is inferred. API currently exposes up to 40 completed forecasts per model, so longer horizons may have insufficient non-overlapping history.</small>
 </SignalDisclosure>
 <SessionIntelligence frames={frames}/>
 <IntermarketAnalysis/>
 <RiskIntelligence frames={frames} newsHold={newsHold} action={action} candidate={candidate}/>
 <DecisionAlerts action={action} rows={rows} frames={frames} newsHold={newsHold}/>
 <PaperJournal action={action} candidate={candidate} eligible={eligible} frames={frames} strategy={strategy}/>
 <TradingReplay/>
 <small>Equal provider setup votes remain the entry gate. Weighted numerical outlook is not yet a trade gate. No orders are submitted by this panel.</small>
 </section>;
}

function App(){
 const gemini = useManualSetup('gemini');
 const groq = useManualSetup('groq');
 const cloudflare = useManualSetup('cloudflare');
 const monitors = { gemini, groq, cloudflare };
 const fed = gemini.data?.fed;
 const fedAlerts = useFedAlert(fed);
 const [chartProvider, setChartProvider] = useState('gemini');
 const [page,setPage]=usePageRoute(),[tf,setTf]=useState('M15'),[bars,setBars]=useState([]),[status,setStatus]=useState('Connecting'),[search,setSearch]=useState(''),[side,setSide]=useState('BUY'),[entry,setEntry]=useState(''),[stop,setStop]=useState(''),[target,setTarget]=useState('');
 const calendar = useMarketCalendar(page === 'AI Signals');
 async function load(){try{const r=await fetch('/api/market?symbol=XAUUSD_l&timeframe='+tf+'&limit=180&kalman=1');if(!r.ok)throw Error();const d=await r.json();setBars(d.bars);setStatus(d.bars.length?'Stored closed bars':'No candles');}catch{setStatus('API unavailable');setBars([]);}}
 useEffect(()=>{let active=true;async function poll(){try{let r=await fetch('/api/market?symbol=XAUUSD_l&timeframe='+tf+'&limit=180&kalman=1');if(!r.ok)throw Error();let d=await r.json();if(active){setBars(d.bars);setStatus(d.bars.length?'Stored closed bars':'No candles');}}catch{if(active){setStatus('API unavailable');setBars([])}}}setBars([]);poll();let timer=setInterval(poll,15000);return()=>{active=false;clearInterval(timer)}},[tf]);
 const last=bars.at(-1),prev=bars.at(-2),change=last&&prev?(last.close/prev.close-1)*100:NaN;
 const nav=[['Dashboard',LayoutDashboard],['AI Signals',BrainCircuit],['Kalman Filter',Activity],['Decision Center',ShieldCheck],['Learning Center',RefreshCw],['Data Health',Database] ];
 const chart=<section className="panel"><div className="heading"><div><h2>XAUUSD <small>Gold / US Dollar</small></h2><strong className="price">{fmt(last?.close)}</strong> <span className={change>=0?'green':'red'}>{fmt(change)}%</span></div><div className="tabs">{['M1','M5','M15','H1','H4'].map(t=><button key={t} className={tf===t?'active':''} onClick={()=>setTf(t)}>{t}</button>)}</div></div><label>Chart setup <select value={chartProvider} onChange={event => setChartProvider(event.target.value)}>
 {PROVIDERS.map(provider => <option key={provider} value={provider}>{LABELS[provider]}</option>)}
 </select></label><Chart bars={bars} setupData={monitors[chartProvider].data} timeframe={tf}/><small>{last?'Last closed bar: '+new Date(last.time*1000).toISOString():'No market data'} · UTC</small></section>;
 const table=<section className="panel"><div className="heading"><h2>Market Watch</h2><input placeholder="Search markets" value={search} onChange={e=>setSearch(e.target.value)}/></div><table><thead><tr>{['Asset','Last close','Bar change','Spread','Action'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{'xauusd gold'.includes(search.toLowerCase())&&<tr><td><b>XAUUSD</b><small>Gold / US Dollar</small></td><td>{fmt(last?.close)}</td><td className={change>=0?'green':'red'}>{fmt(change)}%</td><td>{last?.spread??'—'}</td><td><button onClick={()=>setPage('Terminal')}>View chart</button></td></tr>}</tbody></table></section>;
 return <><header className="terminal-header"><div className="brand"><Activity color="#3c8aff"/> AMIR<span>AI</span></div><nav aria-label="Amir AI sections">{nav.map(([n,I])=><button key={n} className={page===n?'selected':''} aria-current={page===n?'page':undefined} onClick={()=>setPage(n)}><I size={17}/>{n}</button>)}</nav><div className="status"><ShieldCheck size={16}/> Read only</div></header><div className="ticker"><b>XAUUSD</b><span>{fmt(last?.close)}</span><span className={change>=0?'green':'red'}>{fmt(change)}%</span><span>{status}</span><button onClick={load}><RefreshCw size={14}/></button></div><main><div className="heading"><div><h1>{page}</h1><p>Amir AI Trading Assistant · Manual decision support</p></div><span className="pill">{status}</span></div>
 {page==='Dashboard'&&<><div className="cards">{[['Account balance','—','Not connected'],['Equity','—','Not connected'],['Gold last close',fmt(last?.close),tf+' stored candle'],['AI signals','0','No validated model']].map(([a,b,c])=><section className="panel metric" key={a}><small>{a}</small><strong>{b}</strong><small>{c}</small></section>)}</div><div>{chart}</div><Sentiment monitors={monitors}/>{table}</>}
 {page==='AI Intelligence'&&<Intelligence/>}
 {page==='Trade Decision'&&<Decision/>}
 {page==='Decision Center'&&<DecisionCenter onNavigate={setPage}/>}
 {page==='Learning Center'&&<LearningCenter onNavigate={setPage}/>}
 {page==='Trade Setup History'&&<SetupHistory/>}
 {page==='Data Health'&&<DataHealth/>}
 {page==='Forex Predictor'&&<ForexPredictor/>}
 {page==='Markets'&&table}
 {page==='Terminal'&&<div className="split">{chart}<section className="panel"><h2>Manual Trade Planner</h2><p>Planning only · no orders</p><div className="tabs">{['BUY','SELL'].map(s=><button key={s} className={side===s?'active':''} onClick={()=>setSide(s)}>{s}</button>)}</div>{[['Entry',entry,setEntry],['Stop loss',stop,setStop],['Target',target,setTarget]].map(([l,v,s])=><label key={l}>{l}<input type="number" step="any" value={v} onChange={e=>s(e.target.value)}/></label>)}<p>Reward / risk: {+entry>0&&+stop>0&&+target>0&&(side==='BUY'?+stop<+entry&&+target>+entry:+stop>+entry&&+target<+entry)?fmt(Math.abs((target-entry)/(entry-stop))):'—'}</p><small>No broker execution.</small></section></div>}
 {page==='Kalman Filter'&&<KalmanForecastChart bars={bars} timeframe={tf} onSelect={setTf}/>}
 {page==='AI Signals'&&<>
 <SignalDecision monitors={monitors} calendar={calendar}/>
 <FedRelease fed={fed} alerts={fedAlerts} calendar={calendar}/>
 <nav className="signals-jump" aria-label="On this page">
  <a href="#signals-decision">Trading decision</a>
  <a href="#signals-entry-checklist">Entry checklist</a>
  <a href="#signals-consensus">AI consensus</a>
  <a href="/kalman-filter" onClick={event=>{if(!event.ctrlKey&&!event.metaKey&&!event.shiftKey&&!event.altKey){event.preventDefault();setPage('Kalman Filter')}}}>Kalman Filter</a>
  {PROVIDERS.map(provider=><a key={provider} href={'#signals-'+provider}>{LABELS[provider]}</a>)}
 </nav>
 <EntryChecklist monitors={monitors} release={calendar?.release}/>
 <Sentiment signalsPage monitors={monitors}/>
 </>}
 </main></>;
}
createRoot(document.getElementById('root')).render(<App/>);
