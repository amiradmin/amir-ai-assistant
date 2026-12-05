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
from backend.recovery_clock import CLOCK_SCHEMA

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
        conn.execute(CLOCK_SCHEMA)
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


@pytest.mark.parametrize("offset", [120, 180])
def test_weekend_clock_handoff_and_friday_interval(monkeypatch, offset):
    from backend import recovery_clock as clock
    from assistant.system_heartbeat import SCHEMA as SYSTEM_SCHEMA, mark_clean, pulse
    from uuid import uuid4

    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "backend.settings")
    monkeypatch.setenv("AMIR_COLLECTOR_TOKEN", AUTH["HTTP_X_COLLECTOR_TOKEN"])
    import django
    django.setup()
    client = Client(HTTP_HOST="localhost")
    schema = f"recovery_clock_{offset}"
    with connection() as conn:
        conn.execute(f"CREATE SCHEMA {schema}")
    monkeypatch.setenv("PGOPTIONS", f"-c search_path={schema},public")
    friday = datetime(2026, 12, 4, 21, 58, tzinfo=UTC)
    close = friday + timedelta(minutes=1)
    boundary = friday + timedelta(minutes=2)
    sessions = [{"day": 1, "from": 3960, "to": 86340}, {"day": 5, "from": 3720, "to": 86340}]
    now = boundary + timedelta(hours=12)
    monkeypatch.setattr(store, "db_now", lambda conn: now)
    monkeypatch.setattr(clock, "synchronized", lambda: True)

    with connection() as conn:
        conn.execute(store.SCHEMA)
        conn.execute(CLOCK_SCHEMA)
        conn.execute(SYSTEM_SCHEMA)
        conn.execute(f"""CREATE TABLE {schema}.market_bars(symbol text,timeframe text,time timestamptz,
            open float8,high float8,low float8,close float8,source text)""")
        conn.execute(f"""CREATE TABLE {schema}.ea_market_probe(id integer,received_at timestamptz,payload jsonb)""")
        conn.execute("INSERT INTO ea_market_probe VALUES(1,%s,%s::jsonb)",
                     (now, json.dumps({**PEER, "sessions": sessions})))
        conn.execute("""INSERT INTO market_bars VALUES('XAUUSD_l','M1',%s,2000,2002,1999,2001,'historical_csv')""",
                     (friday,))
        raw = int((friday + timedelta(hours=2)).timestamp())
        conn.execute("""INSERT INTO recovery_native_bars
                    VALUES('M1',%s,%s,2000,2002,1999,2001,7,2,'broker_native','mt5_copyrates_recovery',%s)""",
                     (friday, raw, now))
        conn.execute("""INSERT INTO recovery_pages
                    VALUES('M1',%s,%s,'old',%s,120,'sample',1,0,1,0,true,'[]')""",
                     (friday, boundary, now - timedelta(minutes=6)))
        for tf, minutes in MINUTES.items():
            conn.execute("INSERT INTO recovery_cursor VALUES(%s,%s,%s)",
                         (tf, boundary, friday if tf == "M1" else boundary - timedelta(minutes=minutes)))

    packet = {**PEER, "tick": {"server_msc": int((friday + timedelta(hours=2)).timestamp() * 1000),
                             "bid": 2000, "ask": 2001}}
    request = post(client, "next", packet)
    assert request.status_code == 200 and request.content.startswith(b"M1,")
    health = client.get("/data-health/recovery").json()
    assert health["state"] == "MARKET_CLOSED" and not health["ready"]
    page = body(request)
    page["bars"] = page["bars"][:1]
    assert post(client, "page", page).status_code == 200
    assert client.get("/data-health/recovery").json()["timeframes"]["M1"]["closures"] == 1

    now += timedelta(minutes=90)
    assert client.get("/data-health/recovery").json()["state"] == "OFFLINE"
    assert post(client, "next", packet).status_code == 204
    assert client.get("/data-health/recovery").json()["state"] == "MARKET_CLOSED"
    now = datetime(2026, 12, 6, 23 if offset == 120 else 22, 6, 10, tzinfo=UTC)
    for seconds in (0, 10):
        now += timedelta(seconds=seconds)
        raw_msc = int((now + timedelta(minutes=offset)).timestamp() * 1000)
        response = post(client, "next", {**PEER, "tick": {"server_msc": raw_msc, "bid": 2000, "ask": 2001}})
    health = client.get("/data-health/recovery").json()
    if offset == 120:
        assert response.status_code == 200 and health["state"] == "RECOVERING"
        assert health["utc_clock"]["offset_minutes"] == 120
    else:
        assert response.status_code == 204 and health["state"] == "OFFSET_UNVERIFIED"
    with connection() as conn:
        assert conn.execute("SELECT count(*) FROM recovery_verified_closures").fetchone()[0] == (offset == 120)
        first, second, third = uuid4(), uuid4(), uuid4()
        pulse(conn, first, "first-boot")
        mark_clean(conn, first)
        conn.execute("""UPDATE recovery_system_runs SET started_at=started_at-interval '2 hours',
                        clean_shutdown_at=clean_shutdown_at-interval '90 minutes'""")
        pulse(conn, second, "second-boot")
        conn.execute("""UPDATE recovery_system_runs SET started_at=started_at-interval '100 minutes',
                        last_heartbeat=last_heartbeat-interval '90 minutes' WHERE run_id=%s""", (second,))
        pulse(conn, third, "third-boot")
        history = list(conn.execute("""SELECT interruption,downtime_seconds FROM recovery_system_runs
                                     WHERE interruption IS NOT NULL ORDER BY started_at"""))
        assert [x["interruption"] for x in history] == ["host_shutdown", "host_unclean_restart"]
        assert all(5400 <= x["downtime_seconds"] < 5410 for x in history)
