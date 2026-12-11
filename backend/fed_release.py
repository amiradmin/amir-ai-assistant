"""Official FOMC schedule, statement detection, and the manual-entry gate."""
from calendar import month_name
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
import logging
import re
import time
from urllib.request import Request, urlopen
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

ORIGIN = "https://www.federalreserve.gov"
CALENDAR = ORIGIN + "/monetarypolicy/fomccalendars.htm"
FEED = ORIGIN + "/feeds/press_monetary.xml"
EASTERN = ZoneInfo("America/New_York")
BEFORE = 15 * 60
AFTER = 2 * 60 * 60
PRESS_DELAY = 30 * 60
LOG = logging.getLogger(__name__)
MONTHS = {name.casefold(): index for index, name in enumerate(month_name) if name}


def schedule(html):
    dates = set()
    parts = re.split(r"(\d{4}) FOMC Meetings\s*</(?:a|h4)>", html)
    for year, section in zip(parts[1::2], parts[2::2]):
        rows = re.split(r'<div class="[^"]*\bfomc-meeting"[^>]*>', section)
        for row in rows[1:]:
            month = re.search(r'fomc-meeting__month[^>]*>\s*<strong>([^<]+)', row)
            day = re.search(r'fomc-meeting__date[^>]*>([^<]+)', row)
            if not month or not day or "Monetary Policy Strategy Meeting" in row:
                continue
            month_number = MONTHS.get(month[1].strip().casefold().split("/")[-1])
            days = re.findall(r"\d+", unescape(day[1]))
            if month_number and days:
                dates.add(datetime(int(year), month_number, int(days[-1]), 14, tzinfo=EASTERN).timestamp())
    if not dates:
        raise ValueError("No FOMC meeting dates")
    return sorted(dates)


def statements(raw):
    if b"<!DOCTYPE" in raw.upper():
        raise ValueError("Unexpected RSS document type")
    channel = ElementTree.fromstring(raw).find("channel")
    if channel is None:
        raise ValueError("Missing RSS channel")
    releases = []
    for item in channel.findall("item"):
        title = (item.findtext("title") or "").strip()
        url = (item.findtext("link") or "").strip()
        if not re.fullmatch(r"Federal Reserve issues FOMC statement\.?", title, re.IGNORECASE):
            continue
        if not re.fullmatch(re.escape(ORIGIN) + r"/newsevents/pressreleases/monetary\d{8}[a-z]\.htm", url):
            continue
        date = parsedate_to_datetime(item.findtext("pubDate", ""))
        if date.tzinfo is not None:
            releases.append({"title": title, "url": url, "published_at": date.timestamp()})
    return sorted(releases, key=lambda event: event["published_at"], reverse=True)


def fetch(url, *, user_agent="AmirAI-Assistant/1.0"):
    request = Request(url, headers={"User-Agent": user_agent} if user_agent else {})
    with urlopen(request, timeout=7) as response:
        raw = response.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError("Fed response exceeded size limit")
    return raw


class Feed:
    """One reader per monitor, with cached schedule and last confirmed statements."""

    def __init__(self):
        self.data = {}
        self.calendar_due = self.rss_due = 0

    def run(self):
        while True:
            now = time.time()
            data = self.data
            if now >= self.calendar_due:
                self.calendar_due = now + 60
                try:
                    meetings = schedule(fetch(CALENDAR).decode("utf-8-sig"))
                    if not any(date > now for date in meetings):
                        raise ValueError("No upcoming FOMC meeting")
                    data = dict(data, meetings=meetings, calendar_checked_at=time.time())
                    self.calendar_due = now + 6 * 3600
                except (OSError, ValueError):
                    LOG.warning("Could not update the official FOMC calendar", exc_info=True)
            if now >= self.rss_due:
                near_release = any(date - BEFORE <= now < date + AFTER for date in data.get("meetings", ()))
                self.rss_due = now + (20 if near_release else 60)
                try:
                    data = dict(data, releases=statements(fetch(FEED)), feed_checked_at=time.time())
                except (OSError, ValueError, ElementTree.ParseError):
                    LOG.warning("Could not update the official FOMC statement feed", exc_info=True)
            self.data = data
            time.sleep(2)


def status(data, now):
    meetings = data.get("meetings", ())
    releases = [event for event in data.get("releases", ()) if event["published_at"] <= now]
    latest = releases[0] if releases else None
    upcoming = next((date for date in meetings if date > now), None)
    active_date = next((date for date in reversed(meetings) if date - BEFORE <= now < date + AFTER), None)
    recent_release = latest and now < latest["published_at"] + AFTER
    event = latest if recent_release else None
    if active_date is not None:
        date = datetime.fromtimestamp(active_date, EASTERN).date()
        event = next((item for item in releases
                      if datetime.fromtimestamp(item["published_at"], EASTERN).date() == date), None)
    if recent_release and active_date is None:
        date = datetime.fromtimestamp(latest["published_at"], EASTERN).date()
        active_date = next((date_at for date_at in meetings
                           if datetime.fromtimestamp(date_at, EASTERN).date() == date), None)
    press_at = active_date + PRESS_DELAY if active_date is not None else None
    gate = None
    if active_date is not None and not event:
        gate = "Waiting for the official Fed statement."
    elif event:
        gate = "Waiting for a confirmed M15 setup after the Fed statement."
    calendar_checked = data.get("calendar_checked_at")
    feed_checked = data.get("feed_checked_at")
    return {
        "next_at": upcoming,
        "press_at": press_at if press_at is not None else upcoming + PRESS_DELAY if upcoming else None,
        "latest": latest,
        "active": bool(gate),
        "gate": gate,
        "confirm_after": max(event["published_at"], press_at or 0) if event else None,
        "source_ready": bool(calendar_checked and 0 <= now - calendar_checked < 24 * 3600
                             and feed_checked and 0 <= now - feed_checked < 180),
    }


def guard_setup(payload, data, now):
    fed = status(data, now)
    payload = dict(payload, fed=fed)
    if not fed["active"]:
        return payload
    setup = payload.get("setup") or {}
    confirmation = next((event.get("candle") for event in reversed(setup.get("events", ()))
                         if event.get("status") == "ENTRY_CONFIRMED"), None)
    cutoff = fed["confirm_after"]
    if (payload.get("status") == "ENTRY_CONFIRMED" and cutoff is not None
            and isinstance(confirmation, (int, float)) and confirmation >= cutoff
            and confirmation + 900 <= now):
        return payload
    message = fed["gate"]
    if cutoff is not None and now < cutoff:
        message = "Waiting for the scheduled Fed press conference before checking M15 confirmation."
    return dict(payload, status="WAIT_FOR_FED_CONFIRMATION", next_action=message, reason=None,
                setup=None, distance=None, specification=None, bias="NEUTRAL")
