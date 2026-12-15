import {scanStrategies,STRATEGIES} from './strategyScanner.js';
const valid=b=>b?.source==='ea_utc'&&['time','open','high','low','close'].every(k=>Number.isFinite(b[k]))&&b.low>0&&b.low<=Math.min(b.open,b.close)&&b.high>=Math.max(b.open,b.close);
const H=5;
const COSTS=[2,5,10];
function outcome(bars,i,step,side,atr){
 // Issue at signal close, leave one complete bar for latency, then enter at next open.
 const future=bars.slice(i+2,i+2+H);
 if(future.length!==H||!valid(bars[i+1])||bars[i+1].time!==bars[i].time+step||future.some((b,j)=>!valid(b)||b.time!==bars[i].time+(j+2)*step))return null;
 const entry=future[0].open,d=side==='UP'?1:-1,stop=entry-d*1.25*atr,target=entry+d*2.5*atr;
 if(!(stop>0&&target>0))return null;
 let exit=future.at(-1).close,status='TIME_EXIT';
 for(const b of future){
  if(d*(b.open-stop)<=0){exit=b.open;status='STOP_GAP';break}
  if(d*(b.open-target)>=0){exit=target;status='TARGET_GAP';break}
  const sl=d===1?b.low<=stop:b.high>=stop,tp=d===1?b.high>=target:b.low<=target;
  if(sl){exit=stop;status=tp?'AMBIGUOUS_STOP_BOUND':'STOP';break}
  if(tp){exit=target;status='TARGET';break}
 }
 return {gross:10000*d*(exit-entry)/entry,status};
}
function summarize(values,cost){
 let total=0,peak=0,dd=0,wins=0,losses=0,gain=0,loss=0;
 for(const v of values){const net=v-cost;total+=net;peak=Math.max(peak,total);dd=Math.max(dd,peak-total);if(net>0){wins++;gain+=net}else if(net<0){losses++;loss-=net}}
 const n=values.length;
 return {n,wins,losses,winRate:n?wins/n:null,expectancy:n?total/n:null,net:n?total:null,drawdown:n?dd:null,profitFactor:loss>0?gain/loss:null};
}
export function replayStrategies(bars,step){
 const split=Math.floor(bars.length*.7),groups={};
 const make=()=>Object.fromEntries(STRATEGIES.map(([id])=>[id,{matches:0,selected:0,unresolved:0,values:[],until:-Infinity}]));
 groups.earlier=make();groups.later=make();
 const eligible={earlier:0,later:0};
 for(let i=39;i<bars.length;i++){
  const group=i<split?'earlier':'later';
  // Purge trades that would cross the chronological boundary; do not score unclosed horizons.
  if(i+H+1>=(group==='earlier'?split:bars.length))continue;
  const b=bars[i];if(!valid(b))continue;
  const scan=scanStrategies(bars.slice(Math.max(0,i-79),i+1),step,(b.time+step)*1000);
  if(scan.status!=='RESEARCH_ONLY')continue;
  eligible[group]++;
  for(const row of scan.rows){
   if(row.status!=='PATTERN_MATCH'||!['UP','DOWN'].includes(row.side))continue;
   const g=groups[group][row.id];g.matches++;
   const entry=b.time+2*step,target=entry+H*step;
   if(entry<g.until)continue;
   g.selected++;g.until=target;
   const result=outcome(bars,i,step,row.side,scan.atr);
   if(result===null){g.unresolved++;continue}
   g.values.push(result.gross);
  }
 }
 const result={};
 for(const [name,group] of Object.entries(groups))result[name]=Object.fromEntries(Object.entries(group).map(([id,g])=>[id,{matches:g.matches,selected:g.selected,unresolved:g.unresolved,costs:Object.fromEntries(COSTS.map(c=>[c,summarize(g.values,c)]))}]));
 return {bars:bars.length,verified:bars.filter(valid).length,eligible,split:bars[split]?.time??null,first:bars[0]?.time??null,last:bars.at(-1)?.time??null,groups:result};
}
