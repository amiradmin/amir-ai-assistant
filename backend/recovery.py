"""Token-authenticated MT5 recovery protocol. No writes to canonical candles."""
import os
import secrets

from django.http import HttpResponse
from psycopg.rows import dict_row
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response

from assistant.data_repair.offset_registry import BROKER, SYMBOL
from assistant.data_repair.session_calendar import load_calendar
from assistant.recovery import PAGE_BARS, reviewed_periods
from assistant.timescale_store import connection
from . import recovery_store as store
from . import recovery_clock as clock
from . import h4_feed
from .probe import Bar


class Tick(serializers.Serializer):
    server_msc = serializers.IntegerField(min_value=1, max_value=253402300799999)
    bid = serializers.FloatField()
    ask = serializers.FloatField()


class Peer(serializers.Serializer):
    server = serializers.ChoiceField(choices=[BROKER])
    symbol = serializers.ChoiceField(choices=[SYMBOL])
    connected = serializers.BooleanField()
    tick = Tick(required=False)


class Original(Bar):
    tick_volume = serializers.IntegerField(min_value=0, max_value=2**63 - 1)
    spread = serializers.IntegerField(min_value=0, max_value=2**31 - 1)


class PageSubmission(Peer):
    timeframe = serializers.ChoiceField(choices=["M1", "M5", "M15", "H1", "H4"])
    start = serializers.IntegerField(min_value=1, max_value=253402300799)
    end = serializers.IntegerField(min_value=1, max_value=253402300799)
    offset_minutes = serializers.ChoiceField(choices=[120, 180])
    history_available = serializers.BooleanField()
    bars = Original(many=True, max_length=PAGE_BARS)

    def validate(self, data):
        if not data["connected"] or (not data["history_available"] and data["bars"]):
            raise serializers.ValidationError("Require a connected terminal and consistent history status")
        return data


def authenticated(request):
    token = os.getenv("AMIR_COLLECTOR_TOKEN", "")
    supplied = request.headers.get("X-Collector-Token", "")
    return bool(token and secrets.compare_digest(token.encode(), supplied.encode()))


def periods():
    return reviewed_periods(os.getenv("RECOVERY_OFFSET_EVIDENCE"))


def reviewed_reopen(now):
    calendar = load_calendar(os.getenv("DATA_REPAIR_SESSION_EVIDENCE"))
    return next((end for start, end, state in calendar.records if state == "closed" and start <= now < end), None)


@api_view(["POST"])
def next_range(request):
    if not authenticated(request):
        return Response({"detail": "Unauthorized"}, status=401)
    serializer = Peer(data=request.data)
    if not serializer.is_valid():
        return Response({"detail": serializer.errors}, status=422)
    with connection() as conn:
        peer = store.lock_peer(conn)
        now = store.db_now(conn)
        peer = store.contact(conn, peer, serializer.validated_data["connected"], now, store.boot_id())
        reviewed = periods()
        approved = clock.evidence_periods(conn, reviewed)
        sessions = clock.broker_sessions(conn, now)
        window = clock.weekend(conn, approved, now, sessions)
        if peer["connected"]:
            clock.observe(conn, serializer.validated_data.get("tick"), now, reviewed, window, sessions)
        approved = clock.evidence_periods(conn, reviewed)
        clock_result = clock.clock_state(conn)
        if clock_result["reason"] == "live_tick_conflicts_with_reviewed_offset":
            return HttpResponse(status=204)
        store.seed_cursors(conn, now, approved)
        page = store.take_request(conn, peer, now, approved, repair_h4=os.getenv("AMIR_H4_AUTO_RECOVERY") == "1")
        if page is None:
            store.update_sync(conn, approved, now, window, clock_result, reviewed_reopen(now))
            return HttpResponse(status=204)
        return HttpResponse(",".join(map(str, page.wire)), content_type="text/plain")


@api_view(["POST"])
def submit_page(request):
    if not authenticated(request):
        return Response({"detail": "Unauthorized"}, status=401)
    serializer = PageSubmission(data=request.data)
    if not serializer.is_valid():
        return Response({"detail": serializer.errors}, status=422)
    reviewed = periods()
    base_calendar = load_calendar(os.getenv("DATA_REPAIR_SESSION_EVIDENCE"))
    try:
        with connection() as conn:
            peer = store.lock_peer(conn)
            now = store.db_now(conn)
            peer = store.contact(conn, peer, True, now, store.boot_id())
            if clock.clock_state(conn)["reason"] == "live_tick_conflicts_with_reviewed_offset":
                raise ValueError("Current broker evidence conflicts with the reviewed UTC offset")
            approved = clock.evidence_periods(conn, reviewed)
            window = clock.weekend(conn, approved, now)
            calendar = clock.observed_calendar(conn, base_calendar, window)
            if serializer.validated_data["timeframe"] == "H4":
                calendar = h4_feed.page_calendar(conn, peer, approved, calendar, now)
            result = store.submit(conn, peer, serializer.validated_data, now, approved, calendar)
            store.update_sync(conn, approved, now, window, clock.clock_state(conn), reviewed_reopen(now))
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=409)
    return Response({"result": result, "dry_run": True})


def effective_periods(conn):
    return clock.evidence_periods(conn, periods())


def h4_status(conn, now, include_indicators=True):
    with conn.cursor(row_factory=dict_row) as cursor:
        # Clock helpers expect dict rows. Leave the caller's row format intact.
        previous = conn.row_factory
        try:
            conn.row_factory = dict_row
            if not cursor.execute("SELECT to_regclass('recovery_clock') AS name").fetchone()["name"]:
                return {"status": "H4_RECOVERY_PENDING", "reason": "H4 recovery has not initialized."}
            approved = effective_periods(conn)
            return h4_feed.evidence(conn, now, approved, include_indicators)
        except (OSError, ValueError, KeyError, TypeError):
            return {"status": "H4_RECOVERY_PENDING", "reason": "H4 recovery evidence is invalid."}
        finally:
            conn.row_factory = previous


def snapshot(conn):
    conn.row_factory = dict_row
    try:
        approved = effective_periods(conn)
    except (OSError, ValueError, KeyError, TypeError):
        return {"state": "OFFSET_UNVERIFIED", "blocking_reason": "offset_manifest_invalid",
                "connection": "unknown", "ready": False, "timeframes": {}, "dry_run": True}
    now = store.db_now(conn)
    window = clock.weekend(conn, approved, now)
    try:
        reopens = reviewed_reopen(now)
    except (OSError, ValueError, KeyError, TypeError):
        return {"state": "RECOVERING", "blocking_reason": "session_evidence_invalid",
                "connection": "unknown", "ready": False, "timeframes": {}, "dry_run": True}
    return dict(store.status(conn, approved, now, window, clock.clock_state(conn), reopens),
                h4_analysis=h4_status(conn, now, include_indicators=False))


@api_view(["GET"])
def health(request):
    with connection() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        return Response(snapshot(conn))
