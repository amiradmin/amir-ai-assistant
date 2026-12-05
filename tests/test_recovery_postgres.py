"""Opt-in API, decision and interruption tests on a disposable PostgreSQL instance."""
from datetime import datetime, timedelta
import json
import os

import pytest
from django.test import Client

from assistant.data_repair.offset_registry import BROKER, SYMBOL, UTC
from assistant.data_repair.session_calendar import Calendar
from assistant.data_repair.utc_normalizer import MINUTES
from assistant.recovery import floor_grid, reviewed_periods
from assistant.timescale_store import connection
from backend import recovery_store as store

pytestmark = pytest.mark.skipif(
    os.environ.get("DATA_REPAIR_TEST_POSTGRES") != "1", reason="requires disposable PostgreSQL",
)
PEER = {"server": BROKER, "symbol": SYMBOL, "connected": True}
AUTH = {"HTTP_X_COLLECTOR_TOKEN": "fixture-local-token"}
START = datetime(2026, 11, 20, 6, tzinfo=UTC)
CLOSE = datetime(2026, 11, 20, 22, tzinfo=UTC)
REOPEN = datetime(2026, 11, 22, 23, tzinfo=UTC)
PERIOD = reviewed_periods()[0]


def post(client, route, payload, headers=AUTH):
    return client.post("/ea/recovery/" + route, payload, content_type="application/json", **headers)


def body(response, include_history=True):
    tf, first, end, offset = response.content.decode().split(",")
    first, end, offset = map(int, (first, end, offset))
    width = MINUTES[tf] * 60
    bars = []
    if include_history:
        for tick in range(first, end, width):
            utc = datetime.fromtimestamp(tick - offset * 60, UTC)
            if CLOSE <= utc and utc + timedelta(seconds=width) <= REOPEN:
                continue
            bars.append({"timeframe": tf, "server_time": tick, "open": 2000, "high": 2002, "low": 1999,
                         "close": 2001, "tick_volume": 7, "spread": 2})
    return {**PEER, "timeframe": tf, "start": first, "end": end, "offset_minutes": offset,
            "history_available": include_history, "bars": bars}


def test_72h_weekend_resume_dry_run_and_analysis_gate(monkeypatch, tmp_path):
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "backend.settings")
    monkeypatch.setenv("AMIR_COLLECTOR_TOKEN", AUTH["HTTP_X_COLLECTOR_TOKEN"])
    import django
    django.setup()
    client = Client(HTTP_HOST="localhost")
    manifest = tmp_path / "sessions.json"
    manifest.write_text(json.dumps({"version": 1, "symbol": SYMBOL, "broker": BROKER, "intervals": [
        {"start_utc": CLOSE.isoformat(), "end_utc": REOPEN.isoformat(),
         "state": "closed", "status": "verified", "evidence": "simulated weekend"}
    ]}))
    monkeypatch.setenv("DATA_REPAIR_SESSION_EVIDENCE", str(manifest))
    with connection() as conn:
        conn.execute("CREATE SCHEMA recovery_test")
    monkeypatch.setenv("PGOPTIONS", "-c search_path=recovery_test,public")
    now = START + timedelta(hours=72, seconds=5)
    monkeypatch.setattr(store, "db_now", lambda conn: now)
    monkeypatch.setattr(store, "boot_id", lambda: "after-reboot")
    with connection() as conn:
        conn.execute(store.SCHEMA)
        conn.execute("""
        CREATE TABLE recovery_test.market_bars(symbol text,timeframe text,time timestamptz,open float8,high float8,
            low float8,close float8,tick_volume bigint,spread int,source text);
        CREATE TABLE recovery_test.ea_snapshot(received_at timestamptz,payload jsonb);
        CREATE TABLE recovery_test.gemini_skill_reports(created_at timestamptz,payload jsonb);
        INSERT INTO market_bars VALUES('XAUUSD_l','H4','2026-11-20 04:00Z',2000,2002,1999,2001,7,2,'historical_csv');
        CREATE FUNCTION recovery_test.protect() RETURNS trigger LANGUAGE plpgsql
            AS $$ BEGIN RAISE EXCEPTION 'market_bars write attempted'; END; $$;
        CREATE TRIGGER protect BEFORE INSERT OR DELETE OR UPDATE OR TRUNCATE ON market_bars
            FOR EACH STATEMENT EXECUTE FUNCTION recovery_test.protect();
        """)
        before = conn.execute("SELECT * FROM market_bars").fetchall()
        conn.execute("UPDATE recovery_peer SET last_contact=%s,connected=true,boot_id='before-reboot'", (START,))
        for tf in MINUTES:
            opened = floor_grid(START, tf, PERIOD)
            conn.execute("INSERT INTO recovery_cursor VALUES(%s,%s,%s)",
                         (tf, opened, opened - timedelta(minutes=MINUTES[tf])))

    assert post(client, "next", PEER, {}).status_code == 401
    first = post(client, "next", PEER)
    assert first.status_code == 200 and first.content.startswith(b"M1,")
    assert post(Client(HTTP_HOST="localhost"), "next", PEER).content == first.content
    payload = body(first)
    assert post(client, "page", {**payload, "server": "unknown"}).status_code == 422
    assert post(client, "page", {**payload, "offset_minutes": 180}).status_code == 409
    assert post(client, "page", payload).json()["result"] == "staged"
    assert post(client, "page", payload).json()["result"] == "duplicate"
    assert client.get("/decision").json()["candidate"] is None
    assert client.get("/decision").json()["checks"][0]["passed"] is False
    unavailable = post(client, "next", PEER)
    assert unavailable.status_code == 200
    unavailable_page = body(unavailable, include_history=False)
    assert post(client, "page", unavailable_page).status_code == 200
    assert client.get("/data-health/recovery").json()["timeframes"]["M1"]["unavailable_pages"] == 1
    with connection() as conn:
        conn.execute("UPDATE recovery_pages SET received_at=%s WHERE NOT history_available",
                     (now - timedelta(minutes=6),))
    count = 2
    retried = False
    while (response := post(client, "next", PEER)).status_code == 200:
        assert post(client, "page", body(response)).status_code == 200
        if response.content == unavailable.content:
            retried = True
        else:
            count += 1
        assert count < 70
    assert response.status_code == 204 and retried
    health = client.get("/data-health/recovery").json()
    assert count > 24 and health["ready"] and health["last_successful_sync"]
    assert health["timeframes"]["M1"]["closures"] == 2940
    assert health["timeframes"]["M1"]["missing"] == health["timeframes"]["M1"]["unresolved"] == 0
    assert health["recent_interruptions"][0]["kind"] == "host_restart"
    assert client.get("/decision").json()["checks"][0]["passed"] is True

    now += timedelta(seconds=46)
    assert client.get("/decision").json()["checks"][0]["passed"] is False
    assert post(client, "next", {**PEER, "connected": False}).status_code == 204
    assert client.get("/data-health/recovery").json()["connection"] == "mt5_disconnected"

    with connection() as conn:
        assert conn.execute("SELECT * FROM market_bars").fetchall() == before
        assert conn.execute("SELECT count(*) FROM recovery_pages").fetchone()[0] == count
        assert conn.execute("SELECT DISTINCT grid FROM recovery_native_bars WHERE timeframe='H4'").fetchall() == [
            ("broker_h4",)]
        assert conn.execute("SELECT count(*) FROM recovery_events WHERE kind='transport_interruption'").fetchone()[0] == 1
