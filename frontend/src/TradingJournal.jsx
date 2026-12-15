import React,{useEffect,useRef,useState} from 'react';
import {STRATEGIES} from './strategyScanner.js';
const fmt=v=>v!==null&&v!==undefined&&Number.isFinite(Number(v))?Number(v).toFixed(2):'—';
const localTime=()=>{const d=new Date();return new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,16)};
const blank=()=>({side:'BUY',mode:'PAPER',timeframe:'M15',strategy:'other',entry:'',stop:'',target:'',lots:'',contract:'',opened_at:localTime(),notes:''});
const labels=Object.fromEntries([...STRATEGIES,['other','Other / discretionary']]);
async function api(url,body,signal){
 const r=await fetch('/api/trading-journal'+url,{cache:'no-store',signal,...(body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})});
 const data=await r.json();if(!r.ok)throw Error(data.detail??('HTTP '+r.status));return data;
}
function Metric({label,value}){return <div className="metric"><small>{label}</small><strong>{value}</strong></div>}
export default function TradingJournal({manualPlan,chartFrame}){
 const [form,setForm]=useState(blank),[data,setData]=useState(null),[mode,setMode]=useState('REAL'),[busy,setBusy]=useState(false),[error,setError]=useState(''),[message,setMessage]=useState(''),[closing,setClosing]=useState(null);
 const attempt=useRef(null),lock=useRef(false);
 useEffect(()=>{const c=new AbortController();api('',null,c.signal).then(setData).catch(e=>{if(!c.signal.aborted)setError(e.message)});return()=>c.abort()},[]);
 function field(k,v){setForm(p=>({...p,[k]:v}));attempt.current=null}
 async function submit(e){
  e.preventDefault();if(lock.current)return;lock.current=true;setBusy(true);setError('');setMessage('');
  try{
   if(!attempt.current)attempt.current={...form,id:crypto.randomUUID(),opened_at:new Date(form.opened_at).toISOString()};
   await api('',attempt.current,AbortSignal.timeout(15000));
   setForm(blank());attempt.current=null;setMessage('Trade recorded. No broker order sent.');
   setData(await api('',null,AbortSignal.timeout(15000)));
  }catch(e){setError(e.message+' — refresh the journal before retrying an uncertain request.')}finally{lock.current=false;setBusy(false)}
 }
 async function finish(e){
  e.preventDefault();if(lock.current||!closing)return;lock.current=true;setBusy(true);setError('');setMessage('');
  try{await api('/'+closing.id+'/close',{exit:closing.exit,fees_usd:closing.fees_usd,notes:closing.notes,closed_at:new Date(closing.closed_at).toISOString()},AbortSignal.timeout(15000));setClosing(null);setMessage('Exit recorded. No broker position closed.');setData(await api('',null,AbortSignal.timeout(15000)))}
  catch(e){setError(e.message)}finally{lock.current=false;setBusy(false)}
 }
 async function reload(){if(lock.current)return;lock.current=true;setBusy(true);setError('');try{setData(await api('',null,AbortSignal.timeout(15000)))}catch(e){setError(e.message)}finally{lock.current=false;setBusy(false)}}
 const trades=(data?.trades??[]).filter(r=>r.trade.mode===mode),m=data?.groups?.mode?.[mode];
 return <section className="panel" id="trading-journal"><div className="heading"><div><h2>V17 · Personal trading journal</h2><p>Manual records only · XAUUSD_l · USD amounts</p></div><button disabled={busy} onClick={reload}>Refresh journal</button></div>
 {error&&<p role="alert">{error}</p>}{message&&<p role="status">{message}</p>}
 <details><summary>Record a manual trade</summary>
 <form onSubmit={submit}><fieldset disabled={busy} style={{border:0,padding:0,margin:0}}>
 <div className="dc-controls"><button type="button" onClick={()=>{setForm(p=>({...p,side:manualPlan.side,entry:manualPlan.entry,stop:manualPlan.stop,target:manualPlan.target,contract:manualPlan.contract,timeframe:chartFrame}));attempt.current=null}}>Import planner prices (verify actual fills)</button></div>
 <div className="dc-grid">{[['side','Direction',['BUY','SELL']],['mode','Account type',['PAPER','DEMO','REAL']],['timeframe','Timeframe',['M1','M5','M15','H1','H4']],['strategy','Strategy',Object.keys(labels)]].map(([key,label,options])=><label key={key}>{label}<select value={form[key]} onChange={e=>field(key,e.target.value)}>{options.map(v=><option key={v} value={v}>{key==='strategy'?labels[v]:v}</option>)}</select></label>)}
 {[['entry','Actual entry price'],['stop','Original planned stop'],['target','Original planned target'],['lots','Actual lots'],['contract','Contract size (oz/lot)']].map(([key,label])=><label key={key}>{label}<input required type="number" step="any" min="0.00000001" value={form[key]} onChange={e=>field(key,e.target.value)}/></label>)}
 <label>Entry time (local)<input required type="datetime-local" value={form.opened_at} onChange={e=>field('opened_at',e.target.value)}/></label></div>
 <label>Entry reason / notes<textarea maxLength={4000} value={form.notes} onChange={e=>field('notes',e.target.value)}/></label>
 <div className="dc-controls"><button type="submit">Save journal entry only</button></div></fieldset></form>
 <small>Enter actual fill prices and actual volume; planned prices imported from the chart are not broker fills. All amounts use USD, not cent-account units. AI context is captured at logging, not reconstructed for an older entry.</small></details>
 <div className="dc-controls"><label>Account type filter <select value={mode} onChange={e=>{setMode(e.target.value);setClosing(null)}}>{['REAL','DEMO','PAPER'].map(v=><option key={v}>{v}</option>)}</select></label></div>
 <div className="dc-grid">{[['Open records',trades.filter(r=>!r.closed_at).length],['Closed records',m?.n??0],['Net P&L USD',fmt(m?.net_usd)],['Positive rate',m?fmt(m.win_rate*100)+'%':'—'],['Expectancy USD',fmt(m?.expectancy_usd)]].map(([label,value])=><Metric key={label} label={label} value={value}/>)}</div>
 {closing&&<form onSubmit={finish}><fieldset disabled={busy} style={{border:'1px solid #354154',padding:12,borderRadius:8}}><legend>Record exit · {closing.id.slice(0,8)}</legend><div className="dc-grid"><label>Actual exit<input required type="number" min="0.00000001" step="any" value={closing.exit} onChange={e=>setClosing(p=>({...p,exit:e.target.value}))}/></label><label>Total extra costs USD (negative = credit)<input required type="number" step="any" value={closing.fees_usd} onChange={e=>setClosing(p=>({...p,fees_usd:e.target.value}))}/></label><label>Exit time (local)<input required type="datetime-local" value={closing.closed_at} onChange={e=>setClosing(p=>({...p,closed_at:e.target.value}))}/></label></div><label>Exit reason / lessons<textarea maxLength={4000} value={closing.notes} onChange={e=>setClosing(p=>({...p,notes:e.target.value}))}/></label><div className="dc-controls"><button type="submit">Save exit record only</button><button type="button" onClick={()=>setClosing(null)}>Cancel</button></div><small>Include commission and swap not already reflected in actual fills; do not double-count spread.</small></fieldset></form>}
 <div className="dc-table"><table><thead><tr>{['Entry time','Side / strategy','Entry','SL / TP','Lots','Exit','Net USD','Net R','AI at logging','Record'].map(v=><th key={v}>{v}</th>)}</tr></thead><tbody>{trades.map(r=><tr key={r.id}><td>{new Date(r.opened_at).toLocaleString()}</td><td>{r.trade.side} · {labels[r.trade.strategy]}</td><td>{fmt(r.trade.entry)}</td><td>{fmt(r.trade.stop)} / {fmt(r.trade.target)}</td><td>{r.trade.lots}</td><td>{fmt(r.closing?.exit)}</td><td>{fmt(r.closing?.net_usd)}</td><td>{fmt(r.closing?.r_multiple)}</td><td>{r.ai_context?.v16?.side??'Unavailable'} / V12 {r.ai_context?.v12?.action===1?'BUY':r.ai_context?.v12?.action===-1?'SELL':r.ai_context?.v12?.action===0?'WAIT':'Unavailable'}<details><summary>Context and notes</summary><pre style={{whiteSpace:'pre-wrap'}}>{JSON.stringify(r.ai_context,null,2)}</pre><p>{r.trade.notes}</p><p>{r.closing?.notes}</p></details></td><td>{r.closed_at?'Closed':<button disabled={busy} onClick={()=>setClosing({id:r.id,exit:'',fees_usd:'',closed_at:localTime(),notes:''})}>Record exit</button>}</td></tr>)}</tbody></table></div>
 {!trades.length&&<p>No {mode.toLowerCase()} journal records.</p>}
 {['strategy','timeframe'].map(kind=><div key={kind}><h3>Closed performance by {kind}</h3><div className="dc-table"><table><thead><tr><th>Group</th><th>Trades</th><th>Net USD</th><th>Positive rate</th><th>Expectancy USD</th></tr></thead><tbody>{Object.entries(data?.groups?.[kind]??{}).filter(([k])=>k.startsWith(mode+'/')).map(([k,v])=><tr key={k}><td>{labels[k.split('/')[1]]??k.split('/')[1]}</td><td>{v.n}</td><td>{fmt(v.net_usd)}</td><td>{fmt(v.win_rate*100)}%</td><td>{fmt(v.expectancy_usd)}</td></tr>)}</tbody></table></div></div>)}
 <small>Latest 1000 records across account types; statistics use those closed records only. Single-entry/single-exit USD gold journal, no partial exits or broker reconciliation. Net R divides net P&L by original price risk before costs. Local single-user deployment only; no automatic training from personal records.</small></section>;
}
