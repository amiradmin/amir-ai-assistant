"""Upcoming high-impact USD events from the Forex Factory calendar."""
from datetime import datetime
import json
import re
import time

from django.core.cache import cache
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .fed_release import EASTERN, fetch

FEED = 'https://nfs.faireconomy.media/ff_calendar_thisweek'
CACHE_KEY = 'forex-factory-calendar-v2'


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
            events.append({'title': row['title'], 'at': date.timestamp()})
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
            events.append({"title": title[1], "at": at.timestamp()})
    return sorted(events, key=lambda event: event["at"])


def fetch_events():
    try:
        return parse_ical(fetch(FEED + ".ics"))
    except (OSError, ValueError):
        rows = json.loads(fetch(FEED + ".json"))
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ValueError("Unexpected calendar format")
        return parse_events(rows)


@api_view(['GET'])
def calendar(request):
    snapshot = cache.get(CACHE_KEY)
    if not cache.get(CACHE_KEY + "-cooldown"):
        try:
            snapshot = {"events": fetch_events(), "checked_at": time.time()}
        except (OSError, ValueError):
            cache.set(CACHE_KEY + "-cooldown", True, 300)
        else:
            cache.set(CACHE_KEY, snapshot, 6 * 3600)
            cache.set(CACHE_KEY + "-cooldown", True, 1800)
    if snapshot is None:
        return Response({"detail": "Forex Factory calendar unavailable"}, status=503)
    now = time.time()
    return Response({
        "events": [event for event in snapshot["events"] if event["at"] > now],
        "cached": now - snapshot["checked_at"] >= 1800,
    })
