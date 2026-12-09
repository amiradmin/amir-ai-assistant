import React, {useEffect, useRef, useState} from 'react';
import './dataHealth.css';

const label = value => value?.replaceAll('_', ' ') ?? '—';
const number = value => value?.toLocaleString() ?? '—';
const utc = value => value ? new Date(value).toISOString().replace('T', ' ').slice(0, 19) + ' UTC' : '—';
const prices = values => values?.join(' / ') ?? '—';
const pct = value => value == null ? '—' : `${value}%`;

function Coverage({details}) {
  const metric = details.coverage;
  if (!metric) return details.m1_count == null ? '—' : `${details.m1_count}/240`;
  return <>
    <b>{pct(metric.percentage)}</b> session · {pct(metric.wall_percentage)} wall
    <small>{metric.observed}/{metric.expected ?? '?'} verified minutes</small>
    {(metric.missing_intervals.length > 0 || details.csv_coverage?.missing_intervals.length > 0) && <details>
      <summary>Missing minute intervals</summary>
      {[['Verified reference', metric], ['CSV only', details.csv_coverage]].map(([title, coverage]) =>
        coverage && <div key={title}><b>{title}</b>
          {coverage.missing_intervals.length === 0 && <small>None</small>}
          {coverage.missing_intervals.map(interval => <small key={interval.start}>
            {utc(interval.start)} → {utc(interval.end)} · {label(interval.state)}
          </small>)}
        </div>)}
    </details>}
  </>;
}

async function read(path, signal) {
  const response = await fetch('/api/data-health' + path, {signal});
  if (!response.ok) throw new Error('Data Health API unavailable');
  return response.json();
}

function Table({columns, children}) {
  return <div className="health-table"><table>
    <thead><tr>{columns.map((column, index) => <th scope="col" key={index}>{column}</th>)}</tr></thead>
    <tbody>{children}</tbody>
  </table></div>;
}

function History({gaps = false}) {
  const [kind, setKind] = useState('all');
  const [cursors, setCursors] = useState([null]);
  const [page, setPage] = useState(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    const before = cursors.at(-1);
    const query = new URLSearchParams({kind});
    if (before) query.set('before', before);
    read((gaps ? '/gaps?' : '/repairs?') + query, controller.signal)
      .then(setPage).catch(() => { if (!controller.signal.aborted) setError(true); });
    return () => controller.abort();
  }, [cursors, gaps, kind]);

  function navigate(next) {
    setPage(null);
    setError(false);
    setCursors(next);
  }

  return <section className="panel">
    <div className="heading">
      <h2>{gaps ? 'Detected gap history' : 'Comparisons and repair candidates'}</h2>
      {!gaps && <select aria-label="Filter evidence" value={kind} onChange={event => {
        setKind(event.target.value);
        navigate([null]);
      }}>
        <option value="all">All evidence</option>
        <option value="matches">OHLC matches</option>
        <option value="pending">Pending candidates</option>
        <option value="conflicts">Conflicts</option>
        <option value="rejected">Coverage and verification issues</option>
      </select>}
    </div>
    {error ? <p role="alert">History could not be loaded.</p> :
      !page ? <p role="status">Loading history…</p> :
      page.items.length === 0 ? <p>No records found.</p> :
      <Table columns={gaps ? ['Timeframe', 'Gap start', 'Next bar', 'Missing slots', 'Classification', 'Last seen']
        : ['Timeframe', 'Candle open', 'Validation', 'Probe OHLC', 'Reference OHLC', 'Reference verification', 'M1 coverage', 'Last seen']}>
        {page.items.map(row => gaps ?
          <tr key={row.id}><td>{row.timeframe}</td><td>{utc(row.start_time)}</td><td>{utc(row.end_time)}</td>
            <td>{row.classification === 'irregular_spacing' ? '—' : number(row.missing)}</td><td>{label(row.classification)}{row.details?.irregular_spacing && <small>Irregular boundary</small>}
              {Object.entries(row.details?.slots ?? {}).map(([state, count]) => <small key={state}>{label(state)} · {number(count)}</small>)}</td><td>{utc(row.last_seen)}</td></tr> :
          <tr key={row.id}><td>{row.timeframe}</td><td>{row.utc_time ? utc(row.utc_time) : `${row.server_time} (raw MT5)`}</td>
            <td>{label(row.verdict)}{row.details.rejection_reason && <small>{label(row.details.rejection_reason)}</small>}
              {!row.current && <small>Superseded</small>}</td><td>{prices(row.details.prices)}</td><td>{prices(row.details.reference)}
              {row.details.csv_reconstruction && <small>CSV only · {prices(row.details.csv_reconstruction)}</small>}
              {row.details.archive_reconstruction && <small>Native archive · {prices(row.details.archive_reconstruction)}</small>}</td>
            <td>{label(row.details.reference_source)}<small>{row.details.verification ?? '—'}</small>
              {row.details.grid && <small>Broker H4 grid · {row.details.grid_valid == null ? 'unverified' : row.details.grid_valid ? 'valid' : 'invalid'}</small>}</td>
            <td><Coverage details={row.details}/></td><td>{utc(row.last_seen)}</td></tr>)}
      </Table>}
    <div className="tabs health-pagination">
      <button disabled={cursors.length === 1} onClick={() => navigate(cursors.slice(0, -1))}>Previous</button>
      <button disabled={!page?.next_before} onClick={() => navigate([...cursors, page.next_before])}>Next</button>
      {(error || cursors.length === 1) && <button onClick={() => navigate([...cursors])}>Refresh</button>}
    </div>
  </section>;
}

const recoveryLabels = {
  MARKET_CLOSED: 'Market closed', RECOVERING: 'Recovering', OFFSET_UNVERIFIED: 'UTC offset unverified',
  LIVE_READY: 'Live ready', OFFLINE: 'Offline',
};

function duration(seconds) {
  if (seconds == null) return '—';
  const unit = Math.floor(seconds / 60);
  return unit ? `${unit}m ${seconds % 60}s` : `${seconds}s`;
}

function Recovery({recovery}) {
  if (!recovery) return null;
  const frames = recovery.timeframes ?? {};
  const system = recovery.system;
  const heartbeat = system?.heartbeat;
  return <section className="panel">
    <div className="heading"><h2>Startup recovery</h2>
      <span className={recovery.ready ? 'green' : 'intel-warn'}>
        {recoveryLabels[recovery.state] ?? label(recovery.state)}</span></div>
    {recovery.blocking_reason && <p role="status">Analysis blocked · {label(recovery.blocking_reason)}</p>}
    {recovery.h4_analysis && <p role="status">H4 for AI reports · {recovery.h4_analysis.reason ??
      (recovery.h4_analysis.stale ? 'Latest verified candle is stale' :
        `${recovery.h4_analysis.contiguous_bars} verified broker candles available`)}</p>}
    <dl className="health-times">
      <div><dt>MT5 connection</dt><dd>{label(recovery.connection)}</dd></div>
      <div><dt>Last contact</dt><dd>{utc(recovery.last_contact)}</dd></div>
      <div><dt>Last successful synchronization</dt><dd>{utc(recovery.last_successful_sync)}</dd></div>
      <div><dt>Broker schedule</dt><dd>{recovery.market_closed ? 'Scheduled closure' : '—'}</dd></div>
      {recovery.scheduled_reopen_utc && <div><dt>Scheduled reopening</dt><dd>{utc(recovery.scheduled_reopen_utc)}</dd></div>}
      <div><dt>UTC verification</dt><dd>{label(recovery.utc_clock?.status)}
        {recovery.utc_clock?.offset_minutes && ` · +${recovery.utc_clock.offset_minutes} min`}</dd></div>
      <div><dt>System heartbeat</dt><dd>{utc(heartbeat?.last_heartbeat)}{heartbeat?.stale && ' · Stale'}</dd></div>
      <div><dt>Worker start</dt><dd>{utc(heartbeat?.started_at)}</dd></div>
      <div><dt>Last recorded downtime</dt><dd>{duration(system?.recent_downtime?.[0]?.downtime_seconds)}</dd></div>
    </dl>
    {Object.keys(frames).length > 0 && <Table columns={['Timeframe', 'Progress', 'Next open', 'Target open',
      'Last verified candle', 'Staged', 'Missing active', 'Unresolved', 'Unavailable pages', 'Verified closure slots']}>
      {Object.entries(frames).map(([tf, row]) => <tr key={tf}><td>{tf}</td>
        <td>{row.caught_up ? 'Scanned' : row.target_open ? 'Pending' : recovery.market_closed ? 'Market closed' : 'Offset unverified'}
          {tf === 'H4' && <small>Broker grid</small>}</td>
        <td>{utc(row.next_open)}</td><td>{utc(row.target_open)}</td><td>{utc(row.last_verified_candle)}</td>
        <td>{number(row.recovered)}</td><td>{number(row.missing)}</td><td>{number(row.unresolved)}
          {row.gap_ranges?.length > 0 && <details><summary>Recent ranges</summary>
            {row.gap_ranges.map(gap => <small key={gap.start}>{utc(gap.start)} → {utc(gap.end)} · {label(gap.reason)}</small>)}</details>}</td>
        <td>{number(row.unavailable_pages)}</td><td>{number(row.closures)}</td></tr>)}
    </Table>}
    {system?.recent_downtime?.length > 0 && <details>
      <summary>System downtime history</summary>
      {system.recent_downtime.map(event => <p key={event.started_at}>
        {label(event.interruption)} · {duration(event.downtime_seconds)} estimated · restarted {utc(event.started_at)}
      </p>)}
    </details>}
    {recovery.recent_interruptions?.length > 0 && <details>
      <summary>MT5 and transport history</summary>
      {recovery.recent_interruptions.map(event => <p key={`${event.observed_at}-${event.kind}`}>
        {label(event.kind)} · {duration(event.duration_seconds)} between observations · detected {utc(event.observed_at)}
      </p>)}
    </details>}
  </section>;
}

function LiveIngestion() {
  const minutes = 4;
  const [selected, setSelected] = useState(() => new Set());
  const selectAllRef = useRef(null);
  const [preparing,setPreparing] = useState(false);
  const [prepareError,setPrepareError] = useState("");
  async function prepareTraining(){
    setPreparing(true); setPrepareError("");
    try {
      const response = await fetch("/api/data-health/training-selection",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({ids:[...selected]})});
      const result = await response.json();
      if(!response.ok) throw Error(result.detail || "Selection failed");
      window.location.assign("/forex-predictor?selection="+encodeURIComponent(result.job));
    } catch(e){setPrepareError(e.message);} finally{setPreparing(false);}
  }
  const [live, setLive] = useState(null);
  const [error, setError] = useState(false);
  const [cursors, setCursors] = useState([null]);
  const [history, setHistory] = useState(null);
  const [historyError, setHistoryError] = useState(false);
  const [now, setNow] = useState(Date.now());
  const before = cursors.at(-1);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    let busy = false;
    const load = async () => {
      if (busy) return;
      busy = true;
      try {
        const result = await read('/ingestion?minutes=' + minutes, controller.signal);
        if (!controller.signal.aborted) { setLive(result); setError(false); }
      } catch {
        if (!controller.signal.aborted) setError(true);
      } finally { busy = false; }
    };
    load();
    const timer = setInterval(load, 5000);
    return () => { controller.abort(); clearInterval(timer); };
  }, [minutes]);
  useEffect(() => {
    if (!before) return;
    const controller = new AbortController();
    read('/ingestion?minutes=4&before=' + encodeURIComponent(before), controller.signal)
      .then(result => { if (!controller.signal.aborted) setHistory(result); })
      .catch(() => { if (!controller.signal.aborted) setHistoryError(true); });
    return () => controller.abort();
  }, [before]);
  function navigate(next) {
    setHistory(null);
    setHistoryError(false);
    setCursors(next);
  }
  const page = before ? history : live;
  const ids = (page?.events ?? []).map(row => row.id);
  const selectedOnPage = ids.filter(id => selected.has(id)).length;
  const allSelected = ids.length > 0 && selectedOnPage === ids.length;
  useEffect(() => {
    if (selectAllRef.current) selectAllRef.current.indeterminate = selectedOnPage > 0 && !allSelected;
  }, [selectedOnPage, allSelected, page]);
  function toggleRows(rowIds, checked) {
    setSelected(previous => {
      const next = new Set(previous);
      rowIds.forEach(id => checked ? next.add(id) : next.delete(id));
      return next;
    });
  }
  const counts = live?.minutes === minutes ? live.counts : null;
  const age = value => value ? Math.max(0, Math.floor((now - new Date(value).getTime()) / 1000)) : null;
  return <section className="panel ingestion-monitor">
    <div className="heading"><h2>Live database ingestion</h2>
      <span className={error ? 'intel-warn' : 'green'}><i className={error || !live ? '' : 'ingestion-dot'}/>{error ? 'Refresh failed · counts may be stale' : live ? 'Live · polling every 5s' : 'Connecting…'}</span>
      <span className="pill">Since tracking started</span>
    </div>
    <p>Committed candle writes · {live?.symbol ?? 'XAUUSD_l'} · cumulative counters since tracking started.</p>
    {counts && <>
      <div className="ingestion-grid">{Object.entries(counts).map(([tf, row]) =>
        <div className="ingestion-tile" key={tf}><small>{tf} · NEW CANDLES</small>
          <strong className={row.total_inserted ? 'green' : ''}>{number(row.total_inserted)} × {tf}</strong>
          <small>{number(row.total_updated)} updates</small><small>Last 4 min: {number(row.inserted)} new</small>
          <div className="ingestion-last" key={row.latest_id ?? 'none'}>
            <span>Last write</span><b>{age(row.latest_write) == null ? '—' : duration(age(row.latest_write)) + ' ago'}</b>
            <small>{utc(row.latest_write)}</small>
          </div></div>)}</div>
      <p>Total new candles: <b>{number(Object.values(counts).reduce((sum, row) => sum + (row.total_inserted ?? 0), 0))}</b> · Last refresh: {utc(live.as_of)} · Tracking since: {utc(live.tracking_since)}</p>
    </>}
    <div className="heading"><h3>Database write history</h3><span className="pill">{before ? 'Browsing history · live counters continue' : 'Live feed · newest first'}</span></div>
    <div className="tabs health-pagination ingestion-pagination">
      <button disabled={!before} onClick={() => navigate([null])}>Back to live</button>
      <button disabled={!before} onClick={() => navigate(cursors.slice(0,-1))}>Previous</button>
      <span>Page {cursors.length} · {page?.events.length ?? 0} / 200 records</span>
      <span aria-live="polite">{number(selected.size)} selected ({selectedOnPage} on this page)</span>
      <button disabled={!selected.size} onClick={() => setSelected(new Set())}>Clear selection</button>
      <button disabled={!selected.size || preparing} onClick={prepareTraining}>{preparing ? "Preparing…" : "Use for training"}</button>
      <button disabled={!page?.next_before} onClick={() => navigate([...cursors,page.next_before])}>Next</button>
    </div>
    {prepareError && <p role="alert">{prepareError}</p>}
    {historyError ? <p role="alert">History could not be loaded. <button onClick={() => navigate([null])}>Back to live</button></p> : !page ? <p role="status">Loading writes…</p> :
      page.events.length ? <div className="ingestion-feed"><Table columns={[<input ref={selectAllRef} type="checkbox" aria-label="Select all rows on this page" title="Select all rows on this page" checked={allSelected} onChange={e => toggleRows(ids,e.target.checked)}/>, 'Received UTC','Timeframe','Candle open UTC','Operation','Source']}>
        {page.events.map(row => <tr key={row.id} className={selected.has(row.id) ? "ingestion-selected" : undefined}><td><input type="checkbox" aria-label={`Select ${row.timeframe} write ${row.id}`} checked={selected.has(row.id)} onChange={e => toggleRows([row.id],e.target.checked)}/></td><td>{utc(row.received_at)}</td><td>{row.timeframe}</td>
          <td>{utc(row.candle_open)}</td><td className={row.operation === 'INSERT' ? 'green' : ''}>{row.operation}</td>
          <td>{label(row.source)}</td></tr>)}</Table></div> : <p>No recorded writes yet.</p>}
  </section>;
}

export default function DataHealth() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    const load = () => read('', controller.signal)
      .then(summary => { setData(summary); setError(false); })
      .catch(() => { if (!controller.signal.aborted) setError(true); });
    load();
    const timer = setInterval(load, 30000);
    return () => { controller.abort(); clearInterval(timer); };
  }, []);

  const worker = data?.worker;
  const metrics = [
    ['Worker', worker?.heartbeat_stale ? 'Stale heartbeat' : label(worker?.status), utc(worker?.heartbeat)],
    ['Repair mode', worker?.dry_run ? 'Dry run' : '—'],
    ['Stored candles', number(data?.total_stored), 'At last historical audit'],
    ['Probe', label(worker?.probe_status), utc(worker?.probe_received_at)],
  ];
  return <div className="data-health">
    {error && <p role="alert">Could not refresh data health.</p>}
    {!data && !error && <p role="status">Loading data health…</p>}
    <div className="cards">
      {metrics.map(([title, value, detail]) => <section className="panel metric" key={title}>
        <small>{title}</small><strong>{value}</strong>{detail && <small>{detail}</small>}
      </section>)}
    </div>
    <LiveIngestion/>
    <Recovery recovery={data?.recovery}/>
    <section className="panel">
      <h2>Data health by timeframe</h2>
      <dl className="health-times">
        <div><dt>Last synchronization</dt><dd>{utc(worker?.last_sync)}</dd></div>
        <div><dt>Last gap scan</dt><dd>{utc(worker?.last_gap_scan)}</dd></div>
        <div><dt>Last historical audit</dt><dd>{utc(worker?.last_audit)}</dd></div>
      </dl>
      {Object.keys(data?.timeframes ?? {}).length ? <Table columns={['Timeframe', 'Stored', 'Gap ranges (recent)', 'Gap ranges (historical)', 'Invalid OHLC', 'Off legacy UTC grid', 'Verified OHLC matches', 'Pending candidates', 'Conflicting readings']}>
        {Object.entries(data.timeframes).map(([timeframe, stats]) => {
          const evidence = data.evidence[timeframe] ?? {};
          const gapCount = gaps => gaps && Object.values(gaps).reduce((sum, count) => sum + count, 0);
          return <tr key={timeframe}><td>{timeframe}</td><td>{number(stats.stored)}</td>
            <td>{number(gapCount(data.recent[timeframe]?.gaps))}</td><td>{number(gapCount(stats.gaps))}</td>
            <td>{number(stats.invalid_ohlc)}</td><td>{number(stats.off_utc_grid)}</td>
            <td>{number((evidence.historical_match ?? 0) + (evidence.verified_corrected_reference ?? 0) + (evidence.verified_h4_candidate ?? 0))}</td>
            <td>{number((evidence.pending_missing ?? 0) + (evidence.verified_h4_candidate ?? 0))}</td>
            <td>{number((evidence.conflicting_ohlc ?? 0) + (evidence.conflicting_probe_prices ?? 0) + (evidence.partial_m1_mismatch ?? 0))}</td></tr>;
        })}
      </Table> : <p>Awaiting the first historical audit.</p>}
    </section>
    <section className="panel">
      <h2>Reference and historical UTC offsets</h2>
      <p>Native archive · {label(worker?.archive_status)}. Registry · {data?.dst?.version ?? '—'}.</p>
      <p>Unlisted periods have unknown offsets. Session coverage excludes only independently verified closures.</p>
      {data?.dst && <Table columns={['Broker-wall period', 'UTC offset', 'Verification', 'Evidence']}>
        {data.dst.periods.map(period => <tr key={period.start}>
          <td>{period.start.slice(0, 16).replace('T', ' ')} → {period.end.slice(0, 16).replace('T', ' ')}</td>
          <td>{period.offset_minutes == null ? '—' : `+${period.offset_minutes} min`}</td>
          <td>{label(period.status)}</td><td>{period.evidence}</td>
        </tr>)}
      </Table>}
    </section>
    <History gaps/>
    <History/>
  </div>;
}
