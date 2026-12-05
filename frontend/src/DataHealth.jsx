import React, {useEffect, useState} from 'react';
import './dataHealth.css';

const label = value => value?.replaceAll('_', ' ') ?? '—';
const number = value => value?.toLocaleString() ?? '—';
const utc = value => value ? new Date(value).toISOString().replace('T', ' ').slice(0, 19) + ' UTC' : '—';
const prices = values => values?.join(' / ') ?? '—';

async function read(path, signal) {
  const response = await fetch('/api/data-health' + path, {signal});
  if (!response.ok) throw new Error('Data Health API unavailable');
  return response.json();
}

function Table({columns, children}) {
  return <div className="health-table"><table>
    <thead><tr>{columns.map(column => <th scope="col" key={column}>{column}</th>)}</tr></thead>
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
      </select>}
    </div>
    {error ? <p role="alert">History could not be loaded.</p> :
      !page ? <p role="status">Loading history…</p> :
      page.items.length === 0 ? <p>No records found.</p> :
      <Table columns={gaps ? ['Timeframe', 'Gap start', 'Next bar', 'Missing slots', 'Classification', 'Last seen']
        : ['Timeframe', 'Candle open', 'Validation', 'Probe OHLC', 'Reference OHLC', 'Historical M1', 'Last seen']}>
        {page.items.map(row => gaps ?
          <tr key={row.id}><td>{row.timeframe}</td><td>{utc(row.start_time)}</td><td>{utc(row.end_time)}</td>
            <td>{row.classification === 'irregular_spacing' ? '—' : number(row.missing)}</td><td>{label(row.classification)}</td><td>{utc(row.last_seen)}</td></tr> :
          <tr key={row.id}><td>{row.timeframe}</td><td>{row.utc_time ? utc(row.utc_time) : `${row.server_time} (raw MT5)`}</td>
            <td>{label(row.verdict)}{!row.current && <small>Superseded</small>}</td><td>{prices(row.details.prices)}</td><td>{prices(row.details.reference)}</td>
            <td>{row.details.m1_count == null ? '—' : `${row.details.m1_count}/240`}</td><td>{utc(row.last_seen)}</td></tr>)}
      </Table>}
    <div className="tabs health-pagination">
      <button disabled={cursors.length === 1} onClick={() => navigate(cursors.slice(0, -1))}>Previous</button>
      <button disabled={!page?.next_before} onClick={() => navigate([...cursors, page.next_before])}>Next</button>
      {(error || cursors.length === 1) && <button onClick={() => navigate([...cursors])}>Refresh</button>}
    </div>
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
    <section className="panel">
      <h2>Data health by timeframe</h2>
      <dl className="health-times">
        <div><dt>Last synchronization</dt><dd>{utc(worker?.last_sync)}</dd></div>
        <div><dt>Last gap scan</dt><dd>{utc(worker?.last_gap_scan)}</dd></div>
        <div><dt>Last historical audit</dt><dd>{utc(worker?.last_audit)}</dd></div>
      </dl>
      {Object.keys(data?.timeframes ?? {}).length ? <Table columns={['Timeframe', 'Stored', 'Gap ranges (recent)', 'Gap ranges (historical)', 'Invalid OHLC', 'Off UTC grid', 'Verified OHLC matches', 'Pending candidates', 'Conflicting readings']}>
        {Object.entries(data.timeframes).map(([timeframe, stats]) => {
          const evidence = data.evidence[timeframe] ?? {};
          const gapCount = gaps => gaps && Object.values(gaps).reduce((sum, count) => sum + count, 0);
          return <tr key={timeframe}><td>{timeframe}</td><td>{number(stats.stored)}</td>
            <td>{number(gapCount(data.recent[timeframe]?.gaps))}</td><td>{number(gapCount(stats.gaps))}</td>
            <td>{number(stats.invalid_ohlc)}</td><td>{number(stats.off_utc_grid)}</td>
            <td>{number((evidence.historical_match ?? 0) + (evidence.verified_h4_candidate ?? 0))}</td>
            <td>{number((evidence.pending_missing ?? 0) + (evidence.verified_h4_candidate ?? 0))}</td>
            <td>{number((evidence.conflicting_ohlc ?? 0) + (evidence.conflicting_probe_prices ?? 0))}</td></tr>;
        })}
      </Table> : <p>Awaiting the first historical audit.</p>}
    </section>
    <History gaps/>
    <History/>
  </div>;
}
