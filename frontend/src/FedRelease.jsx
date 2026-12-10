import React, { useEffect, useState } from 'react';

const tehranTime = new Intl.DateTimeFormat(undefined, {
  timeZone: 'Asia/Tehran', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit',
});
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

export function FedRelease({ fed, alerts }) {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => clearInterval(timer);
  }, []);
  const next = fed?.next_at;
  const seconds = Number.isFinite(next) ? Math.max(0, Math.ceil(next - now)) : null;
  const clock = seconds === null ? null : [
    Math.floor(seconds / 86400), Math.floor(seconds / 3600) % 24, Math.floor(seconds / 60) % 60,
  ];
  return <section className="panel manual-setup" aria-labelledby="fed-release-title">
    <div className="heading">
      <h3 id="fed-release-title">Fed releases · XAUUSD</h3>
      {alerts.available && <button onClick={alerts.toggle} aria-pressed={alerts.enabled}>
        Fed browser alerts {alerts.enabled ? 'on' : 'off'}
      </button>}
    </div>
    {!fed?.source_ready && <p role="status">{fed ? 'Official Fed feed may be delayed.' : 'Checking the official Fed feed…'}</p>}
    <dl>
      {clock && <div><dt>Next FOMC statement · Tehran</dt>
        <dd>{tehranTime.format(next * 1000)} · {clock[0]}d {clock[1]}h {clock[2]}m</dd></div>}
      {fed?.press_at && <div><dt>Scheduled press conference · Tehran</dt>
        <dd>{tehranTime.format(fed.press_at * 1000)}</dd></div>}
      {fed?.latest && <div><dt>Latest official statement</dt>
        <dd aria-live="polite"><a href={fed.latest.url} target="_blank" rel="noreferrer">
          {tehranTime.format(fed.latest.published_at * 1000)} · Read statement
        </a></dd></div>}
    </dl>
    <a href="https://www.federalreserve.gov/newsevents/calendar.htm" target="_blank" rel="noreferrer">
      Federal Reserve calendar
    </a>
  </section>;
}
