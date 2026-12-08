export const PROVIDERS=['gemini','groq','openrouter','cloudflare'];
export const LABELS={gemini:'Gemini',groq:'Groq',openrouter:'OpenRouter',cloudflare:'Cloudflare'};
export const FRAMES={M15:15,H1:60,H4:240};
const validScore=v=>Number.isInteger(v)&&v>=-100&&v<=100;
const fresh=(stamp,now,max)=>Number.isFinite(Date.parse(stamp))&&now>=Date.parse(stamp)&&now-Date.parse(stamp)<=max;
export const direction=v=>v>20?'Bullish':v< -20?'Bearish':'Neutral';
export function consensus(saved,frame,now){
 const rows=PROVIDERS.map(provider=>{
  const record=saved[provider]?.[frame==='Fundamental'?'sentiment':'skills'];
  const d=record?.data;
  const a=frame==='Fundamental'?d:d?.timeframes?.[frame];
  const stamp=frame==='Fundamental'?d?.created_at:a?.as_of;
  const score=validScore(a?.score)?a.score:null;
  let status='Included';
  if(record?.error)status='Refresh failed';
  else if(d?.configured===false&&score===null)status='Not configured';
  else if(score===null)status='Unavailable';
  else if(a.stale||!fresh(stamp,now,frame==='Fundamental'?7200000:FRAMES[frame]*120000))status='Stale';
  else if(frame!=='Fundamental'&&a.provisional)status='Provisional';
  else if(frame==='Fundamental'&&(!Array.isArray(d.headlines)||!d.headlines.length||!d.headlines.every(h=>fresh(h.published,now,86400000))))status='Stale / missing headlines';
  return {provider,score,stamp,status,model:d?.model,reportTime:d?.created_at};
 });
 // Compare only the newest eligible technical candle, never mix different candle timestamps.
 if(frame!=='Fundamental'){
  const eligible=rows.filter(r=>r.status==='Included');
  const latest=Math.max(...eligible.map(r=>Date.parse(r.stamp)));
  for(const row of eligible)if(Date.parse(row.stamp)!==latest)row.status='Different candle';
 }
 const included=rows.filter(r=>r.status==='Included');
 const count=included.length;
 const score=count>=2?Math.round(included.reduce((sum,r)=>sum+r.score,0)/count):null;
 const directions=new Set(included.map(r=>direction(r.score)));
 return {rows,count,score,agreement:count<2?'Insufficient comparable reports':directions.size===1?(count+'/'+count+' agree'+(count<rows.length?' · partial':'')):'Mixed opinions'};
}
