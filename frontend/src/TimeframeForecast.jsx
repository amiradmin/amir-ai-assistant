import React,{useEffect,useState} from 'react';
import {direction} from './consensus.js';

const MINUTES={M15:15,H1:60,H4:240};
const SOURCES=new Set(['ea_utc','ea_corrected_utc','historical_csv']);
const price=v=>Number.isFinite(v)?v.toFixed(2):'—';

export function useForecastBars(enabled=true){
 const [bars,setBars]=useState({});
 useEffect(()=>{
  if(!enabled)return;
  const controller=new AbortController();
  let busy=false;
  async function load(){
   if(busy)return;busy=true;
   try{
    const pairs=await Promise.all(Object.keys(MINUTES).map(async tf=>{
     try{
      const response=await fetch('/api/market?symbol=XAUUSD_l&timeframe='+tf+'&limit=100',{cache:'no-store',signal:controller.signal});
      if(!response.ok)throw Error();
      const data=await response.json();
      return [tf,Array.isArray(data.bars)?data.bars:[]];
     }catch{return [tf,[]];}
    }));
    if(!controller.signal.aborted)setBars(Object.fromEntries(pairs));
   }finally{busy=false;}
  }
  load();const timer=setInterval(load,60000);
  return()=>{controller.abort();clearInterval(timer);};
 },[enabled]);
 return bars;
}

export default function TimeframeForecast({tf,assessment,evidence,bars=[],stats,now,createdAt}){
 const minutes=MINUTES[tf],step=minutes*60;
 const stamp=Date.parse(assessment?.as_of),score=assessment?.score;
 const valid=Number.isInteger(score)&&score>=-100&&score<=100;
 const fresh=valid&&!assessment?.stale&&!assessment?.provisional&&Number.isFinite(stamp)&&now>=stamp&&now-stamp<=minutes*120000;
 const history=bars.filter(b=>SOURCES.has(b.source)&&[b.time,b.open,b.high,b.low,b.close].every(Number.isFinite)&&b.low>0&&b.low<=Math.min(b.open,b.close)&&b.high>=Math.max(b.open,b.close)&&b.time+step<=stamp/1000).sort((a,b)=>a.time-b.time).slice(-24);
 const anchor=history.at(-1);
 const matched=anchor&&anchor.time+step===stamp/1000&&Number.isFinite(evidence?.close)&&Math.abs(anchor.close-evidence.close)<0.00001;
 const category=valid?direction(score):null;
 const estimate=category?stats?.probabilities?.[category.toLowerCase()]:null;
 const quantiles=estimate?.return_percentiles;
 const usable=fresh&&matched&&estimate?.samples>=30&&[quantiles?.p10,quantiles?.p50,quantiles?.p90].every(Number.isFinite)&&quantiles.p10<=quantiles.p50&&quantiles.p50<=quantiles.p90&&quantiles.p10> -100;
 const start=Date.parse(createdAt);
 // This is a distribution of historical horizon returns, not a sequence of predicted candles.
 const range=usable?[quantiles.p10,quantiles.p50,quantiles.p90].map(r=>anchor.close*(1+r/100)):[];
 const all=history.flatMap(b=>[b.high,b.low]).concat(range);
 const low=Math.min(...all),high=Math.max(...all),pad=Math.max((high-low)*.08,.01);
 const y=v=>12+(high+pad-v)/(high-low+2*pad)*110;
 const x=i=>12+i*202/Math.max(1,history.length-1);
 const color=category==='Bullish'?'#10b981':category==='Bearish'?'#e45560':'#eab83c';
 const line=history.map((b,i)=>i===0||b.time-history[i-1].time!==step?'M'+x(i)+' '+y(b.close):'L'+x(i)+' '+y(b.close)).join(' ');
 return <div className="timeframe-forecast">
  <div className="heading"><b>{tf} price outlook</b><small style={{color}}>{category||'No assessment'}{valid?' · '+(score>0?'+':'')+score:''}</small></div>
  {history.length>1?<svg viewBox="0 0 320 155" role="img" aria-label={tf+' historical close prices'+(usable?' and historical return scenario':'; no numerical forecast')}>
   {[0,.5,1].map(f=>{const v=low+(high-low)*f;return <g key={f}><line x1="8" y1={y(v)} x2="272" y2={y(v)} stroke="#39404a" strokeDasharray="2 4"/><text x="316" y={y(v)+3} textAnchor="end" fill="#a4b1c4" fontSize="9">{price(v)}</text></g>})}
   <path d={line} fill="none" stroke="#71aaff" strokeWidth="1.7"/>
   <line x1="214" y1="8" x2="214" y2="126" stroke="#657183" strokeDasharray="4 3"/>
   {usable&&<><path d={'M214 '+y(anchor.close)+' L270 '+y(range[0])+' L270 '+y(range[2])+' Z'} fill={color} opacity=".18"/><path d={'M214 '+y(anchor.close)+' L270 '+y(range[1])} stroke={color} strokeWidth="2" strokeDasharray="5 3" fill="none"/><circle cx="270" cy={y(range[1])} r="3" fill={color}/></>}
   <text x="10" y="144" fill="#a4b1c4" fontSize="10">Past closed prices</text><text x="270" y="144" textAnchor="end" fill="#a4b1c4" fontSize="10">+{minutes} min</text>
  </svg>:<p>Historical prices for this report are unavailable.</p>}
  {usable?<><div className="forecast-values"><span>10th: {price(range[0])}</span><b>Median: {price(range[1])}</b><span>90th: {price(range[2])}</span></div><small>Historical return scenario anchored to report close · {estimate.samples} matching calibration observations. Shaded range is historical, not a guaranteed prediction interval.</small></>:<small>{!valid?'No directional assessment.':!fresh?'Stale or provisional assessment; numerical outlook withheld.':!matched?'Report close not matched to verified candles.':'Insufficient historical observations for a numerical price outlook ('+(estimate?.samples??0)+'/30).'}</small>}
  <small>Gauge score describes direction, not a price forecast. {Number.isFinite(start)?'Report '+new Date(start).toLocaleString()+'.':''}</small>
 </div>;
}
