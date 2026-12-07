import React,{useEffect,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {Activity,LayoutDashboard,ChartCandlestick,BrainCircuit,Globe,RefreshCw,ShieldCheck,Database} from 'lucide-react';
import './style.css';
import Sentiment from './Sentiment';
import Intelligence from './Intelligence';
import Decision from './Decision';
import DataHealth from './DataHealth';
const pagePaths = {
 Dashboard: '/',
 Markets: '/markets',
 Terminal: '/terminal',
 'AI Signals': '/ai-signals',
 'AI Intelligence': '/ai-intelligence',
 'Trade Decision': '/trade-decision',
 'Data Health': '/data-health',
};
const pageFromPath = () => Object.keys(pagePaths).find(page => pagePaths[page] === window.location.pathname) ?? 'Dashboard';
const fmt=n=>Number.isFinite(n)?n.toFixed(2):'—';
function Chart({bars}) {
 if(!bars.length)return <div className="empty">Waiting for MT5 closed candles</div>;
 const w=900,h=330,lo=Math.min(...bars.map(b=>b.low)),hi=Math.max(...bars.map(b=>b.high)),y=v=>15+(hi-v)/(hi-lo||1)*280,dx=820/bars.length;
 return <svg viewBox="0 0 900 330" width="100%" role="img" aria-label="Closed candle chart">{Array.from({length:6},(_,i)=>{let v=lo+(hi-lo)*i/5;return <g key={i}><line x1="0" x2="825" y1={y(v)} y2={y(v)} stroke="#26303e"/><text x="830" y={y(v)+4} fill="#8996a9" fontSize="11">{fmt(v)}</text></g>})}{bars.map((b,i)=>{let x=i*dx+dx/2,c=b.close>=b.open?'#20c997':'#f05268';return <g key={b.time}><line x1={x} x2={x} y1={y(b.high)} y2={y(b.low)} stroke={c}/><rect x={x-dx*.32} y={Math.min(y(b.open),y(b.close))} width={Math.max(1,dx*.64)} height={Math.max(1,Math.abs(y(b.open)-y(b.close)))} fill={c}/></g>})}<text x="8" y="320" fill="#8996a9" fontSize="11">{new Date(bars[0].time*1000).toISOString().slice(0,16)} UTC</text></svg>
}
function App(){
 const [page,setPage]=useState(pageFromPath),[tf,setTf]=useState('M15'),[bars,setBars]=useState([]),[status,setStatus]=useState('Connecting'),[search,setSearch]=useState(''),[side,setSide]=useState('BUY'),[entry,setEntry]=useState(''),[stop,setStop]=useState(''),[target,setTarget]=useState(''),[filter,setFilter]=useState('All');
 const [account,setAccount]=useState(null);
 useEffect(()=>{let active=true;async function poll(){try{const r=await fetch('/api/account');if(!r.ok)throw Error();const d=await r.json();if(active)setAccount(d)}catch{if(active)setAccount({status:'API_UNAVAILABLE'})}}poll();const timer=setInterval(poll,10000);return()=>{active=false;clearInterval(timer)}},[]);
 useEffect(() => {
  const syncPage = () => setPage(pageFromPath());
  window.addEventListener('popstate', syncPage);
  return () => window.removeEventListener('popstate', syncPage);
 }, []);
 function navigate(page) {
  const path = pagePaths[page];
  if (window.location.pathname !== path) window.history.pushState(null, '', path);
  setPage(page);
 }
 async function load(){try{const r=await fetch('/api/market?symbol=XAUUSD_l&timeframe='+tf+'&limit=180');if(!r.ok)throw Error();const d=await r.json();setBars(d.bars);setStatus(d.bars.length?'Stored closed bars':'No candles');}catch{setStatus('API unavailable');setBars([]);}}
 useEffect(()=>{let active=true;async function poll(){try{let r=await fetch('/api/market?symbol=XAUUSD_l&timeframe='+tf+'&limit=180');if(!r.ok)throw Error();let d=await r.json();if(active){setBars(d.bars);setStatus(d.bars.length?'Stored closed bars':'No candles');}}catch{if(active){setStatus('API unavailable');setBars([])}}}setBars([]);poll();let timer=setInterval(poll,15000);return()=>{active=false;clearInterval(timer)}},[tf]);
 const [brain,setBrain]=useState(null); useEffect(()=>{if(page!=='AI Signals')return;let active=true;async function refresh(){try{const r=await fetch('/api/prediction');const d=await r.json();if(active)setBrain(d)}catch{if(active)setBrain({reason:'API_UNAVAILABLE'})}}refresh();const timer=setInterval(refresh,60000);return()=>{active=false;clearInterval(timer)}},[page]);
 const last=bars.at(-1),prev=bars.at(-2),change=last&&prev?(last.close/prev.close-1)*100:NaN;
 const live=account?.status==='CONNECTED',quote=live&&account.quote_fresh&&account.snapshot?.symbol==='XAUUSD_l';
 const accountDetail=live?`${account.snapshot.mode} · ${account.snapshot.server}`:account?.status==='STALE'?'MT5 connection stale':account?.status==='MULTIPLE_ACCOUNTS'?'Multiple accounts detected':account?.status==='API_UNAVAILABLE'?'Account API unavailable':'Waiting for MT5 telemetry';
 const accountUnits=live?`MT5 account units · reported currency: ${account.snapshot.currency}`:accountDetail;
 const barFresh=last&&Date.now()/1000-last.time<({M1:180,M5:900,M15:2700,H1:10800,H4:43200}[tf]);
 const nav=[['Dashboard',LayoutDashboard],['Markets',Globe],['Terminal',ChartCandlestick],['AI Signals',BrainCircuit],['AI Intelligence',Activity],['Trade Decision',ShieldCheck],['Data Health',Database]];
 const chart=<section className="panel"><div className="heading"><div><h2>XAUUSD <small>Gold / US Dollar</small></h2><strong className="price">{fmt(last?.close)}</strong> <span className={change>=0?'green':'red'}>{fmt(change)}%</span></div><div className="tabs">{['M1','M5','M15','H1','H4'].map(t=><button key={t} className={tf===t?'active':''} onClick={()=>setTf(t)}>{t}</button>)}</div></div><Chart bars={bars}/><small>{last?'Last closed bar: '+new Date(last.time*1000).toISOString():'No market data'} · UTC</small></section>;
 const table=<section className="panel"><div className="heading"><h2>Market Watch</h2><input placeholder="Search markets" value={search} onChange={e=>setSearch(e.target.value)}/></div><table><thead><tr>{['Asset','Last close','Bar change','Spread','Action'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{'xauusd gold'.includes(search.toLowerCase())&&<tr><td><b>XAUUSD</b><small>Gold / US Dollar</small></td><td>{fmt(last?.close)}</td><td className={change>=0?'green':'red'}>{fmt(change)}%</td><td>{last?.spread??'—'}</td><td><button onClick={()=>navigate('Terminal')}>View chart</button></td></tr>}</tbody></table></section>;
 return <><header className="terminal-header"><div className="brand"><Activity color="#3c8aff"/> AMIR<span>AI</span></div><nav aria-label="Amir AI sections">{nav.map(([n,I])=><button key={n} className={page===n?'selected':''} aria-current={page===n?'page':undefined} onClick={()=>navigate(n)}><I size={17}/>{n}</button>)}</nav><div className="status"><ShieldCheck size={16}/> Read only</div></header><div className="ticker"><b>XAUUSD</b><span>{quote?fmt(account.snapshot.bid):fmt(last?.close)}</span><span className={change>=0?'green':'red'}>{fmt(change)}%</span><span>{quote?`Live bid ${fmt(account.snapshot.bid)} / ask ${fmt(account.snapshot.ask)}`:barFresh&&live?'Recent closed bars':status==='Stored closed bars'?'Historical closed bars':status}</span><button onClick={load}><RefreshCw size={14}/></button></div><main><div className="heading"><div><h1>{page}</h1><p>Amir AI Trading Assistant · Manual decision support</p></div><span className="pill">{barFresh&&live?'MT5 connected · recent bars':status==='Stored closed bars'?'Historical closed bars':status}</span></div>
 {page==='Dashboard'&&<><div className="cards">{[['Account balance',live?fmt(account.snapshot.balance):'—',live?`${accountUnits} · ${accountDetail}`:accountDetail],['Equity',live?fmt(account.snapshot.equity):'—',accountUnits],['Gold last close',fmt(last?.close),tf+(barFresh&&live?' recent closed candle':' stored candle')],['AI signals','0','No validated model']].map(([a,b,c])=><section className="panel metric" key={a}><small>{a}</small><strong>{b}</strong><small>{c}</small></section>)}</div><div>{chart}</div><Sentiment/>{table}</>}
 {page==='AI Intelligence'&&<Intelligence/>}
 {page==='Trade Decision'&&<Decision/>}
 {page==='Data Health'&&<DataHealth/>}
 {page==='Markets'&&table}
 {page==='Terminal'&&<div className="split">{chart}<section className="panel"><h2>Manual Trade Planner</h2><p>Planning only · no orders</p><div className="tabs">{['BUY','SELL'].map(s=><button key={s} className={side===s?'active':''} onClick={()=>setSide(s)}>{s}</button>)}</div>{[['Entry',entry,setEntry],['Stop loss',stop,setStop],['Target',target,setTarget]].map(([l,v,s])=><label key={l}>{l}<input type="number" step="any" value={v} onChange={e=>s(e.target.value)}/></label>)}<p>Reward / risk: {+entry>0&&+stop>0&&+target>0&&(side==='BUY'?+stop<+entry&&+target>+entry:+stop>+entry&&+target<+entry)?fmt(Math.abs((target-entry)/(entry-stop))):'—'}</p><small>No broker execution.</small></section></div>}
 {page==='AI Signals'&&<><Sentiment/><div className="cards">{['Bullish','Bearish','Neutral','Validated signals'].map(n=><section className="panel metric" key={n}><small>{n}</small><strong>{n==='Validated signals'?'0':brain?.probabilities?((brain.probabilities[{Bullish:'UP',Bearish:'DOWN',Neutral:'FLAT'}[n]])*100).toFixed(1)+'%':'—'}</strong><small>Experimental · M15 / 60 min</small></section>)}</div><section className="panel"><div className="heading"><h2>AI Trading Signals</h2><div className="tabs">{['All','BUY','SELL'].map(f=><button key={f} className={filter===f?'active':''} onClick={()=>setFilter(f)}>{f}</button>)}</div></div><div className="empty">{brain?.reason || 'Loading experimental model status'} · WAIT. No validated {filter==='All'?'':filter} signals. {brain?.as_of || ''}</div></section></>}
 </main></>;
}
createRoot(document.getElementById('root')).render(<App/>);
