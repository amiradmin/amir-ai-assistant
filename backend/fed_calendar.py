"""Upcoming policy events published on the Federal Reserve monthly calendar."""
from calendar import month_name
from datetime import datetime
from html import unescape
import re

from django.core.cache import cache
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .fed_release import EASTERN, ORIGIN, fetch

ROW = re.compile(
    r'<div class="col-xs-2">\s*<p>([^<]*)</p>\s*</div>\s*'
    r'<div class="col-xs-7">\s*<p>(.*?)</p>.*?'
    r'<div class="col-xs-3">\s*<p>(\d{1,2})</p>',
    re.DOTALL,
)
POLICY_EVENT = re.compile(r"^(?:FOMC (?:Meeting|Minutes|Press Conference)$|(?:Speech|Discussion|Testimony)\s*[-–])", re.I)


def events(html, year, month, url):
    results = []
    for clock, heading, day in ROW.findall(html):
        title = ' '.join(unescape(re.sub(r'<[^>]+>', '', heading)).split())
        if not POLICY_EVENT.match(title):
            continue
        try:
            time = datetime.strptime(unescape(clock).strip().replace('.', '').upper(), '%I:%M %p').time()
            at = datetime(year, month, int(day), time.hour, time.minute, tzinfo=EASTERN)
        except ValueError:
            continue
        results.append({'title': title, 'at': at.timestamp(), 'url': url})
    return results


@api_view(['GET'])
def calendar(request):
    now = datetime.now(EASTERN)
    next_year, next_month = (now.year + 1, 1) if now.month == 12 else (now.year, now.month + 1)
    upcoming = []
    for year, month in ((now.year, now.month), (next_year, next_month)):
        key = f'fed-policy-calendar-{year}-{month}'
        month_events = cache.get(key)
        if month_events is None:
            url = f'{ORIGIN}/newsevents/{year}-{month_name[month].lower()}.htm'
            try:
                month_events = events(fetch(url).decode('utf-8-sig'), year, month, url)
            except (OSError, ValueError):
                month_events = []
            cache.set(key, month_events, 900 if month_events else 60)
        upcoming.extend(event for event in month_events if event['at'] > now.timestamp())
        if upcoming:
            break
    return Response({'events': sorted(upcoming, key=lambda event: event['at'])})
