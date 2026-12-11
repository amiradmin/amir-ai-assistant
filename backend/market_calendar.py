"""Upcoming high-impact USD events from the Forex Factory calendar."""
from datetime import datetime
from html import unescape
from io import BytesIO
import json
import re
import time

from django.core.cache import cache
from psycopg import Error
from pypdf import PdfReader
from pypdf.errors import PyPdfError
from assistant.timescale_store import connection
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .fed_release import EASTERN, fetch

FEED = 'https://nfs.faireconomy.media/ff_calendar_thisweek'
CACHE_KEY = 'forex-factory-calendar-v3'
POST_RELEASE_WINDOW = 2 * 3600
STEP = 900
BLS_ORIGINS = ('https://www.bls.gov', 'https://blsmon1.bls.gov')
CPI_TITLES = ('CPI m/m', 'CPI y/y', 'Core CPI m/m', 'Core CPI y/y')


def parse_events(rows):
    events = []
    for row in rows:
        if row.get('country') != 'USD' or row.get('impact') != 'High':
            continue
        if not row.get('title') or not isinstance(row.get('date'), str):
            continue
        try:
            date = datetime.fromisoformat(row['date'])
        except ValueError:
            continue
        if date.utcoffset() is not None:
            events.append({'title': row['title'], 'at': date.timestamp(),
                           'forecast': row.get('forecast') or None, 'actual': row.get('actual') or None})
    return sorted(events, key=lambda event: event['at'])


def parse_ical(raw):
    text = re.sub(r"\r?\n[ \t]", "", raw.decode("utf-8-sig")).replace("\r\n", "\n")
    if not text.startswith("BEGIN:VCALENDAR\n") or not text.rstrip().endswith("END:VCALENDAR"):
        raise ValueError("Unexpected calendar format")
    events = []
    for event in re.findall(r"^BEGIN:VEVENT\n(.*?)^END:VEVENT$", text, re.M | re.S):
        title = re.search(r"^SUMMARY:[⁎⁑⁂] US (.+)$", event, re.M)
        high = re.search(r"^DESCRIPTION:Impact: High(?:\\n|$)", event, re.M)
        start = re.search(r"^DTSTART;TZID=America/New_York:(\d{8}T\d{6})$", event, re.M)
        if title and high and start:
            at = datetime.strptime(start[1], "%Y%m%dT%H%M%S").replace(tzinfo=EASTERN)
            forecast = re.search(r"\\nForecast: ([^\\\r\n]+)", event)
            actual = re.search(r"\\nActual: ([^\\\r\n]+)", event)
            events.append({"title": title[1], "at": at.timestamp(),
                           "forecast": forecast[1].strip() if forecast else None,
                           "actual": actual[1].strip() if actual else None})
    return sorted(events, key=lambda event: event["at"])


def fetch_events():
    try:
        return parse_ical(fetch(FEED + ".ics"))
    except (OSError, ValueError):
        rows = json.loads(fetch(FEED + ".json"))
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ValueError("Unexpected calendar format")
        return parse_events(rows)


def cpi_values(raw, release_date):
    """Read monthly and annual headline/core values from the dated BLS Table A."""
    html = raw.decode("utf-8-sig", errors="replace")
    stamped = re.search(
        r"8:30 a\.m\. \(ET\)\s+\w+, ([A-Za-z]+ \d{1,2}, \d{4})\s+USDL-", html
    )
    if not stamped or datetime.strptime(stamped[1], "%B %d, %Y").date() != release_date:
        return {}
    values = {}
    for label, row_id in (("CPI", "1"), ("Core CPI", "1.3")):
        row = re.search(rf'id="cpi_pressa\.r\.{re.escape(row_id)}"[^>]*>.*?</tr>', html, re.S)
        if not row:
            continue
        cells = re.findall(r'class="datavalue">([^<]*)</span>', row[0])
        if len(cells) < 2:
            continue
        for suffix, cell in zip(("m/m", "y/y"), cells[-2:]):
            number = unescape(cell).strip().replace("−", "-")
            if re.fullmatch(r"[-+]?\d+(?:\.\d+)?", number):
                values[f"{label} {suffix}"] = number + "%"
    return values


def cpi_pdf_values(raw, release_date):
    pdf = PdfReader(BytesIO(raw))
    if not pdf.pages:
        return {}
    text = " ".join(pdf.pages[0].extract_text().split()).replace("−", "-")
    stamp = re.search(r"8:30 a\.m\. \(ET\)\s+\w+, ([A-Za-z]+ \d{1,2}, \d{4})", text)
    if not stamp or datetime.strptime(stamp[1], "%B %d, %Y").date() != release_date:
        return {}
    number = r"(\d+(?:\.\d+)?)"
    patterns = {
        "CPI m/m": rf"Consumer Price Index for All Urban Consumers \(CPI-U\) (increased|rose|decreased|fell) {number} percent",
        "Core CPI m/m": rf"T\s*he index for all items less food and energy (increased|rose|decreased|fell) {number} percent",
        "CPI y/y": rf"Over the last 12 months, the all items index (increased|rose|decreased|fell) {number} percent",
        "Core CPI y/y": rf"T\s*he all items less food and energy index (increased|rose|decreased|fell) {number} percent over the year",
    }
    values = {}
    for name, pattern in patterns.items():
        match = re.search(pattern, text)
        if match:
            sign = "-" if match[1] in ("decreased", "fell") else ""
            values[name] = f"{sign}{match[2]}%"
    return values


def official_cpi(at):
    day = datetime.fromtimestamp(at, EASTERN).date()
    key = f"post-release-cpi-{day.isoformat()}"
    result = cache.get(key)
    if result is not None:
        return result
    sources = [
        (f"https://www.dol.gov/newsroom/economicdata/cpi_{day:%m%d%Y}.pdf", cpi_pdf_values),
        *((origin + path, cpi_values) for origin in BLS_ORIGINS
          for path in (f"/news.release/archives/cpi_{day:%m%d%Y}.htm", "/news.release/cpi.nr0.htm")),
    ]
    for url, parse in sources:
        try:
            raw = fetch(url, user_agent=None) if parse is cpi_pdf_values else fetch(url)
            values = parse(raw, day)
        except (OSError, ValueError, PyPdfError):
            continue
        if values:
            result = {"values": values, "url": url}
            cache.set(key, result, POST_RELEASE_WINDOW)
            return result
    cache.set(key, {}, 60)
    return {}


def reaction_candle(open_at, now):
    if now < open_at + STEP:
        return None
    try:
        with connection() as conn:
            row = conn.execute("""
                SELECT high, low FROM market_bars b
                WHERE b.symbol = 'XAUUSD_l' AND b.timeframe = 'M15'
                  AND b.source IN ('ea_utc', 'ea_corrected_utc') AND b.time = to_timestamp(%s)
                  AND EXISTS (
                    SELECT 1 FROM market_ingestion_events e
                    WHERE e.symbol = b.symbol AND e.timeframe = b.timeframe AND e.candle_open = b.time
                      AND e.received_at >= b.time + INTERVAL '15 minutes'
                      AND e.received_at <= to_timestamp(%s)
                  )
            """, (open_at, now)).fetchone()
    except Error:
        return None
    return {"high": row[0], "low": row[1]} if row else None


def release_context(events, now):
    recent = [event for event in events if 0 <= now - event["at"] < POST_RELEASE_WINDOW]
    if recent:
        at = recent[-1]["at"]
        selected = [dict(event) for event in recent if event["at"] == at]
        official = official_cpi(at) if any(event["title"] in CPI_TITLES and not event["actual"] for event in selected) else {}
        for event in selected:
            if not event["actual"] and event["title"] in official.get("values", {}):
                event.update(actual=official["values"][event["title"]], actual_url=official["url"])
        open_at = -(-int(at) // STEP) * STEP
        return {"at": at, "events": selected, "reaction_close": open_at + STEP,
                "reaction": reaction_candle(open_at, now), "expires_at": at + POST_RELEASE_WINDOW}
    if events:
        at = next((event["at"] for event in events if event["at"] > now), None)
        if at is not None:
            return {"at": at, "events": [event for event in events if event["at"] == at]}
    return None


def calendar_snapshot():
    snapshot = cache.get(CACHE_KEY)
    if not cache.get(CACHE_KEY + "-cooldown"):
        try:
            snapshot = {"events": fetch_events(), "checked_at": time.time()}
        except (OSError, ValueError):
            cache.set(CACHE_KEY + "-cooldown", True, 300)
        else:
            cache.set(CACHE_KEY, snapshot, 6 * 3600)
            cache.set(CACHE_KEY + "-cooldown", True, 1800)
    return snapshot


@api_view(['GET'])
def calendar(request):
    snapshot = calendar_snapshot()
    if snapshot is None:
        return Response({"detail": "Forex Factory calendar unavailable"}, status=503)
    now = time.time()
    return Response({
        "events": [event for event in snapshot["events"] if event["at"] > now],
        "cached": now - snapshot["checked_at"] >= 1800,
        "release": release_context(snapshot["events"], now),
    })
