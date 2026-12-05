"""Token-authenticated MT5 recovery protocol. No writes to canonical candles."""
import os
import secrets

from django.http import HttpResponse
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response

from assistant.data_repair.offset_registry import BROKER, SYMBOL
from assistant.data_repair.session_calendar import load_calendar
from assistant.recovery import PAGE_BARS, reviewed_periods
from assistant.timescale_store import connection
from . import recovery_store as store
from .probe import Bar


class Peer(serializers.Serializer):
    server = serializers.ChoiceField(choices=[BROKER])
    symbol = serializers.ChoiceField(choices=[SYMBOL])
    connected = serializers.BooleanField()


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
        approved = periods()
        store.seed_cursors(conn, now, approved)
        page = store.take_request(conn, peer, now, approved)
        if page is None:
            store.update_sync(conn, approved, now)
            return HttpResponse(status=204)
        return HttpResponse(",".join(map(str, page.wire)), content_type="text/plain")


@api_view(["POST"])
def submit_page(request):
    if not authenticated(request):
        return Response({"detail": "Unauthorized"}, status=401)
    serializer = PageSubmission(data=request.data)
    if not serializer.is_valid():
        return Response({"detail": serializer.errors}, status=422)
    approved = periods()
    calendar = load_calendar(os.getenv("DATA_REPAIR_SESSION_EVIDENCE"))
    try:
        with connection() as conn:
            peer = store.lock_peer(conn)
            now = store.db_now(conn)
            peer = store.contact(conn, peer, True, now, store.boot_id())
            result = store.submit(conn, peer, serializer.validated_data, now, approved, calendar)
            store.update_sync(conn, approved, now)
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=409)
    return Response({"result": result, "dry_run": True})


def snapshot(conn):
    try:
        approved = periods()
    except (OSError, ValueError, KeyError, TypeError):
        return {"state": "offset_manifest_invalid", "connection": "unknown", "ready": False,
                "timeframes": {}, "dry_run": True}
    return store.status(conn, approved)


@api_view(["GET"])
def health(request):
    with connection() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        return Response(snapshot(conn))
