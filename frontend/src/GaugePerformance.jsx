import React, { useEffect, useState } from 'react';
import {direction} from './consensus.js';

const horizons = { Fundamental: '1 hr', M15: '15 min', H1: '1 hr', H4: '4 hr' };
const formatPercent = value => Number.isFinite(value)
  ? value.toLocaleString(undefined, { maximumFractionDigits: 1 }) + '%' : 'Insufficient data';

export function GaugePerformance({ frame, score, result, error, emptyLabel = "No eligible score" }) {
 const estimate = score === null ? null : result?.probabilities?.[direction(score).toLowerCase()];
 const unavailable = error ? 'Unavailable' : 'Checking history…';
 return <dl className="gauge-performance">
  <div><dt>Probability of a rise · {horizons[frame]}</dt>
   <dd>{score === null ? emptyLabel : result ? formatPercent(estimate?.up) : unavailable}</dd>
   {estimate && <small>{estimate.samples} comparable readings</small>}</div>
  <div><dt>Historical accuracy · {horizons[frame]}</dt>
   <dd>{result ? formatPercent(result.accuracy) : unavailable}</dd>
   {result && <small>{result.accuracy_samples} held-out directional calls</small>}</div>
 </dl>;
}

export function useGaugePerformance() {
 const [stats,setStats]=useState(null), [statsError,setStatsError]=useState(false);
 useEffect(() => {
  const controller = new AbortController();
  async function loadStats() {
   try {
    const response = await fetch('/api/gauge-performance', {
     cache: 'no-store', signal: AbortSignal.any([controller.signal, AbortSignal.timeout(10000)]),
    });
    if (!response.ok) throw new Error('Gauge history unavailable');
    const data = await response.json();
    if (!controller.signal.aborted) { setStats(data); setStatsError(false); }
   } catch {
    if (!controller.signal.aborted) { setStats(null); setStatsError(true); }
   }
  }
  loadStats();
  const timer = setInterval(loadStats, 300000);
  return () => { controller.abort(); clearInterval(timer); };
 }, []);
 return { stats, statsError };
}
