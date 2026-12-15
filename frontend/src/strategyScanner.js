// V15 deterministic research scanner. Closed verified bars only; no order or policy changes.
export const STRATEGIES=[
 ['pullback','Trend pullback'],['breakout','Breakout and retest'],['support','Support bounce'],
 ['resistance','Resistance rejection'],['range','Range reversal'],['compression','Volatility compression / expansion']
];
const mean=a=>a.reduce((s,v)=>s+v,0)/a.length;
const tr=(a,b)=>Math.max(b.high-b.low,Math.abs(b.high-a.close),Math.abs(b.low-a.close));
const maxHigh=a=>Math.max(...a.map(b=>b.high));
const minLow=a=>Math.min(...a.map(b=>b.low));
const valid=b=>b?.source==='ea_utc'&&['time','open','high','low','close'].every(k=>Number.isFinite(b[k]))&&b.low>0&&b.low<=Math.min(b.open,b.close)&&b.high>=Math.max(b.open,b.close);
const ema=(bars,n)=>{let v=mean(bars.slice(0,n).map(b=>b.close));for(const b of bars.slice(n))v+=2/(n+1)*(b.close-v);return v};
function candidate(id,side,level,conditions){
 const passed=conditions.filter(v=>v[1]).length;
 return {id,side,level,conditions:conditions.map(([label,pass])=>({label,pass:!!pass})),passed,total:conditions.length,score:Math.round(100*passed/conditions.length),status:passed===conditions.length?'PATTERN_MATCH':passed>=conditions.length-1?'WATCH':'NOT_MATCHED'};
}
function choose(a,b){return a.passed>b.passed?a:b.passed>a.passed?b:{...a,side:'NONE',level:null,status:'AMBIGUOUS',alternatives:[a,b]}}
export function scanStrategies(bars,step,now){
 const closed=Array.isArray(bars)?bars.filter(b=>Number.isFinite(b?.time)&&b.time+step<=now/1000):[];
 const tail=[];
 for(let i=closed.length-1;i>=0&&tail.length<80;i--){const b=closed[i];if(!valid(b)||(tail.length&&tail[0].time-b.time!==step))break;tail.unshift(b)}
 const last=tail.at(-1),origin=last?(last.time+step)*1000:null;
 if(!last||now>=origin+step)return {status:'STALE_OR_UNVERIFIED',available:tail.length,required:40,rows:[]};
 if(tail.length<40)return {status:'WARMING_UP',available:tail.length,required:40,rows:[]};
 const b=last,p=tail.at(-2),pre=tail.slice(0,-1),prior=tail.slice(-21,-1);
 const atr=mean(tail.slice(-15,-1).map((v,i)=>tr(tail[tail.length-16+i],v)));
 const older=mean(tail.slice(-30,-15).map((v,i)=>tr(tail[tail.length-31+i],v)));
 if(!(atr>0&&older>0&&Number.isFinite(atr)&&Number.isFinite(older)))return {status:'INVALID_VOLATILITY',available:tail.length,required:40,rows:[]};
 const support=minLow(prior),resistance=maxHigh(prior),width=resistance-support;
 const moving=ema(pre,20),slope=moving-ema(pre.slice(0,-5),20);
 const path=prior.slice(1).reduce((sum,v,i)=>sum+Math.abs(v.close-prior[i].close),0);
 const efficiency=path>0?Math.abs(prior.at(-1).close-prior[0].close)/path:0;
 const ratio=atr/older,near=.35*atr,buffer=.15*atr;
 const up=slope>.15*atr&&p.close>moving,down=slope<-.15*atr&&p.close<moving;
 const bull=b.close>b.open&&b.close>p.close,bear=b.close<b.open&&b.close<p.close;
 const recentRange=tail.slice(-9,-1),ceiling=maxHigh(recentRange),floor=minLow(recentRange);
 const breakoutBase=tail.slice(-22,-2),breakHigh=maxHigh(breakoutBase),breakLow=minLow(breakoutBase);
 const c=(id,side,level,conditions)=>candidate(id,side,level,conditions);
 const rows=[
 choose(c('pullback','UP',moving,[['Rising EMA and prior close above EMA',up],['Latest low tests EMA zone',Math.abs(b.low-moving)<=near],['Close recovers above EMA',b.close>moving],['Bullish confirmation candle',bull],['Volatility ratio below 1.5',ratio<1.5]]),
 c('pullback','DOWN',moving,[['Falling EMA and prior close below EMA',down],['Latest high tests EMA zone',Math.abs(b.high-moving)<=near],['Close returns below EMA',b.close<moving],['Bearish confirmation candle',bear],['Volatility ratio below 1.5',ratio<1.5]])),
 choose(c('breakout','UP',breakHigh,[['Previous close above earlier 20-bar high',p.close>breakHigh+buffer],['Latest low retests breakout level',Math.abs(b.low-breakHigh)<=near],['Close holds above level',b.close>breakHigh],['Bullish body',b.close>b.open],['Volatility ratio below 1.5',ratio<1.5]]),
 c('breakout','DOWN',breakLow,[['Previous close below earlier 20-bar low',p.close<breakLow-buffer],['Latest high retests breakout level',Math.abs(b.high-breakLow)<=near],['Close holds below level',b.close<breakLow],['Bearish body',b.close<b.open],['Volatility ratio below 1.5',ratio<1.5]])),
 c('support','UP',support,[['Low tests prior support',Math.abs(b.low-support)<=near],['Close above support buffer',b.close>support+buffer],['Bullish confirmation candle',bull],['Lower wick at least 0.2 ATR',Math.min(b.open,b.close)-b.low>=.2*atr],['Volatility ratio below 1.5',ratio<1.5]]),
 c('resistance','DOWN',resistance,[['High tests prior resistance',Math.abs(b.high-resistance)<=near],['Close below resistance buffer',b.close<resistance-buffer],['Bearish confirmation candle',bear],['Upper wick at least 0.2 ATR',b.high-Math.max(b.open,b.close)>=.2*atr],['Volatility ratio below 1.5',ratio<1.5]]),
 choose(c('range','UP',support,[['Prior efficiency below 0.35',efficiency<.35],['Range width at least 2 ATR',width>=2*atr],['Low tests range floor',Math.abs(b.low-support)<=near],['Close back inside lower half',b.close>support&&b.close<support+width/2],['Bullish confirmation candle',bull]]),
 c('range','DOWN',resistance,[['Prior efficiency below 0.35',efficiency<.35],['Range width at least 2 ATR',width>=2*atr],['High tests range ceiling',Math.abs(b.high-resistance)<=near],['Close back inside upper half',b.close<resistance&&b.close>support+width/2],['Bearish confirmation candle',bear]])),
 choose(c('compression','UP',ceiling,[['Prior volatility ratio at most 0.75',ratio<=.75],['Prior 8-bar range at most 3 ATR',ceiling-floor<=3*atr],['Close breaks prior 8-bar high',b.close>ceiling+buffer],['Latest true range at least 1.3 ATR',tr(p,b)>=1.3*atr],['Bullish body',b.close>b.open]]),
 c('compression','DOWN',floor,[['Prior volatility ratio at most 0.75',ratio<=.75],['Prior 8-bar range at most 3 ATR',ceiling-floor<=3*atr],['Close breaks prior 8-bar low',b.close<floor-buffer],['Latest true range at least 1.3 ATR',tr(p,b)>=1.3*atr],['Bearish body',b.close<b.open]]))
 ];
 return {status:'RESEARCH_ONLY',available:tail.length,required:40,origin,reference:b.close,atr,support,resistance,efficiency,ratio,rows:rows.sort((a,b)=>b.score-a.score)};
}
