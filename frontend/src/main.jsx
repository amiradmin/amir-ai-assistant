import { LABELS, PROVIDERS } from './consensus.js';
import React,{useEffect,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {Activity,LayoutDashboard,ChartCandlestick,BrainCircuit,Globe,RefreshCw,ShieldCheck,Database} from 'lucide-react';
import './style.css';
import Sentiment from './Sentiment';
import Intelligence from './Intelligence';
import Decision from './Decision';
import DataHealth from './DataHealth';
import ForexPredictor from './ForexPredictor';
import { SetupHistory, useManualSetup } from './ManualSetup';
import { FedRelease, useFedAlert } from './FedRelease';
import { chartLevels, EVENT_LABEL } from './manualSetup.js';
const fmt=n=>Number.isFinite(n)?n.toFixed(2):'—';
function Chart({bars, setupData, timeframe}) {
 if (!bars.length) return <div className="empty">Waiting for MT5 closed candles</div>;
 const levels = chartLevels(setupData);
 const range = levels.map(([, price]) => price);
 const lo = Math.min(...bars.map(bar => bar.low), ...range);
 const hi = Math.max(...bars.map(bar => bar.high), ...range);
 const y = value => 18 + (hi - value) / (hi - lo || 1) * 274;
 const dx = 820 / bars.length;
 const markers = new Map(timeframe === 'M15' ? (setupData?.setup?.events ?? [])
  .filter(event => event.candle && ['WAIT_FOR_RETEST', 'WAIT_FOR_CONFIRMATION', 'ENTRY_CONFIRMED'].includes(event.status))
  .map(event => [event.candle, EVENT_LABEL[event.status]]) : []);
 return <>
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
   <text x="8" y="320" fill="#8996a9" fontSize="11">{new Date(bars[0].time*1000).toISOString().slice(0,16)} UTC</text>
  </svg>
  <div className="manual-chart-key">{levels.map(([label, price, color]) =>
   <span key={label} style={{borderColor: color}}>{label} {price.toLocaleString(undefined, {maximumFractionDigits:8})}</span>)}</div>
  {!!markers.size && <small>Chart markers · B Breakout · R Retest · E Entry confirmed</small>}
 </>;
}
const routes = Object.freeze({'Dashboard':'/dashboard','Markets':'/markets','Terminal':'/terminal','AI Signals':'/ai-signals','AI Intelligence':'/ai-intelligence','Trade Decision':'/trade-decision','Data Health':'/data-health','Forex Predictor':'/forex-predictor','Trade Setup History':'/trade-setup-history'});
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
function App(){
 const gemini = useManualSetup('gemini');
 const groq = useManualSetup('groq');
 const cloudflare = useManualSetup('cloudflare');
 const monitors = { gemini, groq, cloudflare };
 const fed = gemini.data?.fed;
 const fedAlerts = useFedAlert(fed);
 const [chartProvider, setChartProvider] = useState('gemini');
 const [page,setPage]=usePageRoute(),[tf,setTf]=useState('M15'),[bars,setBars]=useState([]),[status,setStatus]=useState('Connecting'),[search,setSearch]=useState(''),[side,setSide]=useState('BUY'),[entry,setEntry]=useState(''),[stop,setStop]=useState(''),[target,setTarget]=useState(''),[filter,setFilter]=useState('All');
 async function load(){try{const r=await fetch('/api/market?symbol=XAUUSD_l&timeframe='+tf+'&limit=180');if(!r.ok)throw Error();const d=await r.json();setBars(d.bars);setStatus(d.bars.length?'Stored closed bars':'No candles');}catch{setStatus('API unavailable');setBars([]);}}
 useEffect(()=>{let active=true;async function poll(){try{let r=await fetch('/api/market?symbol=XAUUSD_l&timeframe='+tf+'&limit=180');if(!r.ok)throw Error();let d=await r.json();if(active){setBars(d.bars);setStatus(d.bars.length?'Stored closed bars':'No candles');}}catch{if(active){setStatus('API unavailable');setBars([])}}}setBars([]);poll();let timer=setInterval(poll,15000);return()=>{active=false;clearInterval(timer)}},[tf]);
 const [brain,setBrain]=useState(null); useEffect(()=>{if(page!=='AI Signals')return;let active=true;async function refresh(){try{const r=await fetch('/api/prediction');if(!r.ok)throw Error();const d=await r.json();if(active)setBrain(d)}catch{if(active)setBrain({reason:'API_UNAVAILABLE'})}}refresh();const timer=setInterval(refresh,60000);return()=>{active=false;clearInterval(timer)}},[page]);
 const modelStatus = brain ? ({
  MODEL_NOT_TRAINED: 'Model training required.',
  INSUFFICIENT_BARS: 'More closed candles are needed.',
  STALE_OR_UNCLOSED_BAR: 'Waiting for a recent closed candle.',
  DATA_GAP: 'The model needs consecutive closed candles.',
  MODEL_SCHEMA_MISMATCH: 'The saved model is incompatible.',
  INVALID_PREDICTION: 'The model returned an invalid result.',
  RESEARCH_ONLY_NO_VALIDATED_EDGE: 'The experimental model is available for research.',
  API_UNAVAILABLE: 'Model status is temporarily unavailable.',
 })[brain.reason] ?? 'No validated model result is available.' : 'Checking model status…';
 const last=bars.at(-1),prev=bars.at(-2),change=last&&prev?(last.close/prev.close-1)*100:NaN;
 const nav=[['Dashboard',LayoutDashboard],['Markets',Globe],['Terminal',ChartCandlestick],['AI Signals',BrainCircuit],['AI Intelligence',Activity],['Trade Decision',ShieldCheck],['Trade Setup History',Database],['Data Health',Database],['Forex Predictor',BrainCircuit]];
 const chart=<section className="panel"><div className="heading"><div><h2>XAUUSD <small>Gold / US Dollar</small></h2><strong className="price">{fmt(last?.close)}</strong> <span className={change>=0?'green':'red'}>{fmt(change)}%</span></div><div className="tabs">{['M1','M5','M15','H1','H4'].map(t=><button key={t} className={tf===t?'active':''} onClick={()=>setTf(t)}>{t}</button>)}</div></div><label>Chart setup <select value={chartProvider} onChange={event => setChartProvider(event.target.value)}>
 {PROVIDERS.map(provider => <option key={provider} value={provider}>{LABELS[provider]}</option>)}
 </select></label><Chart bars={bars} setupData={monitors[chartProvider].data} timeframe={tf}/><small>{last?'Last closed bar: '+new Date(last.time*1000).toISOString():'No market data'} · UTC</small></section>;
 const table=<section className="panel"><div className="heading"><h2>Market Watch</h2><input placeholder="Search markets" value={search} onChange={e=>setSearch(e.target.value)}/></div><table><thead><tr>{['Asset','Last close','Bar change','Spread','Action'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{'xauusd gold'.includes(search.toLowerCase())&&<tr><td><b>XAUUSD</b><small>Gold / US Dollar</small></td><td>{fmt(last?.close)}</td><td className={change>=0?'green':'red'}>{fmt(change)}%</td><td>{last?.spread??'—'}</td><td><button onClick={()=>setPage('Terminal')}>View chart</button></td></tr>}</tbody></table></section>;
 return <><header className="terminal-header"><div className="brand"><Activity color="#3c8aff"/> AMIR<span>AI</span></div><nav aria-label="Amir AI sections">{nav.map(([n,I])=><button key={n} className={page===n?'selected':''} aria-current={page===n?'page':undefined} onClick={()=>setPage(n)}><I size={17}/>{n}</button>)}</nav><div className="status"><ShieldCheck size={16}/> Read only</div></header><div className="ticker"><b>XAUUSD</b><span>{fmt(last?.close)}</span><span className={change>=0?'green':'red'}>{fmt(change)}%</span><span>{status}</span><button onClick={load}><RefreshCw size={14}/></button></div><main><div className="heading"><div><h1>{page}</h1><p>Amir AI Trading Assistant · Manual decision support</p></div><span className="pill">{status}</span></div>
 {page==='Dashboard'&&<><div className="cards">{[['Account balance','—','Not connected'],['Equity','—','Not connected'],['Gold last close',fmt(last?.close),tf+' stored candle'],['AI signals','0','No validated model']].map(([a,b,c])=><section className="panel metric" key={a}><small>{a}</small><strong>{b}</strong><small>{c}</small></section>)}</div><div>{chart}</div><Sentiment monitors={monitors}/>{table}</>}
 {page==='AI Intelligence'&&<Intelligence/>}
 {page==='Trade Decision'&&<Decision/>}
 {page==='Trade Setup History'&&<SetupHistory/>}
 {page==='Data Health'&&<DataHealth/>}
 {page==='Forex Predictor'&&<ForexPredictor/>}
 {page==='Markets'&&table}
 {page==='Terminal'&&<div className="split">{chart}<section className="panel"><h2>Manual Trade Planner</h2><p>Planning only · no orders</p><div className="tabs">{['BUY','SELL'].map(s=><button key={s} className={side===s?'active':''} onClick={()=>setSide(s)}>{s}</button>)}</div>{[['Entry',entry,setEntry],['Stop loss',stop,setStop],['Target',target,setTarget]].map(([l,v,s])=><label key={l}>{l}<input type="number" step="any" value={v} onChange={e=>s(e.target.value)}/></label>)}<p>Reward / risk: {+entry>0&&+stop>0&&+target>0&&(side==='BUY'?+stop<+entry&&+target>+entry:+stop>+entry&&+target<+entry)?fmt(Math.abs((target-entry)/(entry-stop))):'—'}</p><small>No broker execution.</small></section></div>}
 {page==='AI Signals'&&<>
 <FedRelease fed={fed} alerts={fedAlerts}/>
 <nav className="signals-jump" aria-label="On this page">
  <a href="#trading-signals">Trading signals</a>
  <a href="#signals-consensus">AI consensus</a>
  {PROVIDERS.map(provider=><a key={provider} href={'#signals-'+provider}>{LABELS[provider]}</a>)}
 </nav>
 <section className="panel signals-status" id="trading-signals" tabIndex={-1}>
  <div className="heading">
   <h2>AI Trading Signals</h2>
   <span className="signals-wait">WAIT</span>
  </div>
  <p role="status">{modelStatus}</p>
  <div className="tabs" role="group" aria-label="Filter trading signals">
   {['All','BUY','SELL'].map(f=><button key={f} className={filter===f?'active':''} aria-pressed={filter===f} onClick={()=>setFilter(f)}>{f}</button>)}
  </div>
  <p role="status">No validated {filter==='All'?'':filter+' '}signals.</p>
  <details className="signals-disclosure">
   <summary>Experimental model probabilities · M15 / 60 min</summary>
   <div className="cards">
    {Object.entries({Bullish:'UP',Bearish:'DOWN',Neutral:'FLAT'}).map(([label,key])=><section className="panel metric" key={key}><small>{label}</small><strong>{Number.isFinite(brain?.probabilities?.[key])?(brain.probabilities[key]*100).toFixed(1)+'%':'—'}</strong></section>)}
   </div>
  </details>
 </section>
 <Sentiment signalsPage monitors={monitors}/>
 </>}
 </main></>;
}
createRoot(document.getElementById('root')).render(<App/>);
