"""Opt-in integration tests. Point PG* at an empty, disposable TimescaleDB."""
from datetime import timedelta
import os

import pytest
from psycopg.types.json import Jsonb
from django.test import Client

from assistant.data_repair.worker import LOCK_KEY, SCHEMA, main, run_once
from assistant.timescale_store import connection, init_schema
from test_data_repair import START, MINUTE, PRICES, bar, probe

pytestmark = pytest.mark.skipif(
    os.environ.get("DATA_REPAIR_TEST_POSTGRES") != "1", reason="requires disposable TimescaleDB",
)


def test_worker_preserves_market_bars_and_exposes_paginated_evidence(monkeypatch):
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "backend.settings")
    import django
    django.setup()
    client = Client(HTTP_HOST="localhost")
    with connection() as conn:
        assert conn.execute("SELECT to_regclass('market_bars')").fetchone()[0] is None
        init_schema(conn)
        conn.execute("""
            INSERT INTO market_bars(symbol,timeframe,time,open,high,low,close,tick_volume,spread,source)
            SELECT 'XAUUSD_l','M1',t,2000,2002,1999,2001,10,2,'historical_csv'
            FROM generate_series(%s::timestamptz, %s::timestamptz, interval '1 minute') AS t
            """, (START, START + 479 * MINUTE))
        conn.execute("DELETE FROM market_bars WHERE time=%s", (START + MINUTE,))
        conn.execute("""
            INSERT INTO market_bars VALUES ('XAUUSD_l','M1',%s,2000,2002,1999,2001,10,2,'historical_csv')
            """, (START + timedelta(hours=9),))
        before = conn.execute("SELECT * FROM market_bars ORDER BY symbol,timeframe,time").fetchall()
        conn.execute("""
            CREATE FUNCTION deny_market_write() RETURNS trigger LANGUAGE plpgsql
            AS $$ BEGIN RAISE EXCEPTION 'market_bars write attempted'; END; $$;
            CREATE TRIGGER protect_market_bars
            BEFORE INSERT OR UPDATE OR DELETE OR TRUNCATE ON market_bars
            FOR EACH STATEMENT EXECUTE FUNCTION deny_market_write();
            CREATE TABLE ea_market_probe (id integer PRIMARY KEY, received_at timestamptz, payload jsonb);
            """)
        payload = probe(bar(), bar(START + MINUTE), bar(START + timedelta(hours=1)),
                        bar(tf="H4"), bar(START + timedelta(hours=4), "H4"),
                        bar(START + timedelta(hours=6), "M5"))
        payload["bars"][2]["high"] = 2007
        conn.execute("INSERT INTO ea_market_probe VALUES (1, clock_timestamp(), %s)", (Jsonb(payload),))

    assert client.get("/data-health").json()["worker"]["status"] == "not_started"
    with connection() as lock:
        lock.execute("SELECT pg_advisory_lock(%s)", (LOCK_KEY,))
        run_once(0, 0, 0)
        assert lock.execute("SELECT to_regclass('data_repair_worker')").fetchone()[0] is None

    with connection() as conn:
        conn.execute(SCHEMA)
        conn.execute("""INSERT INTO data_repair_worker
            (id,processed_probe_at,last_probe_check,last_gap_scan,last_audit)
            SELECT 1,received_at,received_at,received_at,received_at FROM ea_market_probe""")
    run_once(0, 60, 86400)
    run_once(0, 60, 86400)
    with connection() as conn:
        assert conn.execute("SELECT * FROM market_bars ORDER BY symbol,timeframe,time").fetchall() == before
        assert conn.execute("SELECT count(*) FROM data_repair_audits").fetchone()[0] == 2
        verdicts = dict(conn.execute("SELECT verdict,count(*) FROM data_repair_evidence GROUP BY verdict"))
        assert verdicts == {"historical_match": 1, "pending_missing": 2, "conflicting_ohlc": 1,
                            "partial_m1_match": 1, "verified_h4_candidate": 1}
        conn.execute("UPDATE ea_market_probe SET received_at=clock_timestamp()")
    run_once(0, 60, 86400)
    with connection() as conn:
        assert conn.execute("SELECT count(*) FROM data_repair_evidence").fetchone()[0] == 6
        assert conn.execute("SELECT count(*) FROM data_repair_evidence WHERE last_seen > first_seen").fetchone()[0] == 6
        revised = probe(bar(START + MINUTE, prices=(PRICES[0], 2005, *PRICES[2:])))
        conn.execute("UPDATE ea_market_probe SET received_at=clock_timestamp(),payload=%s", (Jsonb(revised),))
    run_once(0, 60, 86400)

    overview = client.get("/data-health").json()
    assert overview["total_stored"] == len(before)
    assert overview["worker"]["dry_run"] is True
    assert overview["worker"]["engine_version"] == "1.1"
    assert overview["dst"]["unknown_outside_registry"]
    assert overview["timeframes"]["H4"]["stored_grid"] == "legacy_utc"
    assert overview["worker"]["last_sync"]
    assert overview["worker"]["last_audit"]
    assert client.get("/data-health/worker").json()["status"] == "idle"
    page = client.get("/data-health/gaps?limit=1").json()
    assert len(page["items"]) == 1
    assert sum(page["items"][0]["details"]["slots"].values()) == page["items"][0]["missing"]
    assert client.get(f"/data-health/gaps?limit=1&before={page['next_before']}").json()["items"][0] != page["items"][0]
    pending = client.get("/data-health/repairs?kind=pending").json()["items"]
    assert {row["verdict"] for row in pending} == {"pending_missing", "verified_h4_candidate"}
    assert next(row for row in pending if row["timeframe"] == "H4")["details"]["complete_m1"] is True
    assert len(client.get("/data-health/repairs?kind=conflicts").json()["items"]) == 3
    assert client.get("/data-health/repairs?limit=101").status_code == 400
    assert client.post("/data-health/repairs").status_code == 405
    monkeypatch.setattr("sys.argv", ["worker", "--healthcheck"])
    main()
    with connection() as conn:
        conn.execute("UPDATE ea_market_probe SET received_at=clock_timestamp()-interval '6 minutes'")
    run_once(0, 60, 86400)
    assert client.get("/data-health/worker").json()["probe_status"] == "stale_probe"
    with connection() as conn:
        assert conn.execute("SELECT * FROM market_bars ORDER BY symbol,timeframe,time").fetchall() == before
