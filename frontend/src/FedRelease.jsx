import React, { useEffect, useState } from 'react';

const tehranTime = new Intl.DateTimeFormat(undefined, {
  timeZone: 'Asia/Tehran', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit',
});
const calendarUrl = 'https://www.forexfactory.com/calendar?day=today';
const preference = 'fed-release-browser-alerts';
const notified = 'fed-release-last-notified';
const since = Date.now() / 1000;

export function useFedAlert(fed) {
  const available = typeof Notification !== 'undefined' && Notification.permission !== 'denied';
  const [enabled, setEnabled] = useState(() => available
    && Notification.permission === 'granted' && localStorage.getItem(preference) === 'yes');
  const release = fed?.latest;

  useEffect(() => {
    if (!enabled || !available || Notification.permission !== 'granted' || !release) return;
    if (release.published_at < since - 120 || localStorage.getItem(notified) === release.url) return;
    try {
      const alert = new Notification('Fed statement released', {
        body: 'XAUUSD · Waiting for a closed M15 setup confirmation.', tag: release.url,
      });
      alert.onclick = () => window.open(release.url, '_blank', 'noopener,noreferrer');
      localStorage.setItem(notified, release.url);
    } catch {
      // The release remains visible in AI Signals if native notifications are unavailable.
    }
  }, [enabled, available, release]);

  async function toggle() {
    const next = !enabled && await Notification.requestPermission() === 'granted';
    localStorage.setItem(preference, next ? 'yes' : 'no');
    setEnabled(next);
  }
  return { available, enabled, toggle };
}

export function useMarketCalendar(enabled) {
  const [calendar, setCalendar] = useState(undefined);
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    async function refresh() {
      try {
        const response = await fetch('/api/market-calendar', { signal: controller.signal });
        if (response.ok) setCalendar(await response.json());
        else setCalendar(previous => previous ? { ...previous, cached: true } : null);
      } catch {
        if (!controller.signal.aborted) setCalendar(previous => previous ? { ...previous, cached: true } : null);
      }
    }
    refresh();
    const timer = setInterval(refresh, 60000);
    return () => {
      controller.abort();
      clearInterval(timer);
    };
  }, [enabled]);

  return calendar;
}

export function FedRelease({ fed, alerts, calendar }) {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => clearInterval(timer);
  }, []);
  const events = calendar?.events;

  const nextEvent = events?.find(event => event.at > now);
  const nextTitles = nextEvent
    ? [...new Set(events.filter(event => event.at === nextEvent.at).map(event => event.title))]
    : [];
  const remaining = nextEvent ? Math.ceil(nextEvent.at - now) : 0;
  const days = Math.floor(remaining / 86400);
  const hours = Math.floor(remaining / 3600) % 24;
  const minutes = Math.floor(remaining / 60) % 60;
  const seconds = remaining % 60;

  return <section className="panel manual-setup fed-release" aria-labelledby="fed-release-title">
    <div className="heading">
      <h3 id="fed-release-title">Fed releases · XAUUSD</h3>
      {alerts.available && <button onClick={alerts.toggle} aria-pressed={alerts.enabled}>
        Fed browser alerts {alerts.enabled ? 'on' : 'off'}
      </button>}
    </div>
    {!fed?.source_ready && <p role="status">{fed ? 'Official Fed feed may be delayed.' : 'Checking the official Fed feed…'}</p>}
    <dl>
      <div>
        <dt>Next high-impact USD release · Tehran</dt>
        {nextEvent ? <>
          <dd>{nextTitles.join(" · ")}</dd>
          <dd>{tehranTime.format(nextEvent.at * 1000)}</dd>
          <dd><strong role="timer">{days > 0 && `${days}d `}{hours}h {minutes}m {seconds}s</strong></dd>
        </> : <dd>{events ? 'No upcoming high-impact USD events in this week’s feed.' : calendar === null ? 'Forex Factory schedule temporarily unavailable.' : 'Loading Forex Factory schedule…'}</dd>}
        {calendar?.cached && <dd><small>Showing the last successful Forex Factory update.</small></dd>}
      </div>
      {fed?.latest && <div><dt>Latest official statement</dt>
        <dd aria-live="polite"><a href={fed.latest.url} target="_blank" rel="noreferrer">
          {tehranTime.format(fed.latest.published_at * 1000)} · Read statement
        </a></dd></div>}
    </dl>
    <a href={calendarUrl} target="_blank" rel="noreferrer">
      Forex Factory calendar
    </a>
  </section>;
}
