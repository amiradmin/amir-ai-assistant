"""Integration with the existing market store, telemetry, and read-only routes."""
from datetime import datetime, timezone
import os

from django.test import Client
from psycopg.types.json import Jsonb
import pytest

from assistant.data_repair.offset_registry import BROKER, SYMBOL
from assistant.manual_setup import Policy
from assistant.timescale_store import connection
from backend.manual_setup_schema import SCHEMA
import test_manual_setup as setup_fixtures

pytestmark = pytest.mark.skipif(os.getenv("DATA_REPAIR_TEST_POSTGRES") != "1",
                                reason="requires disposable PostgreSQL")


def test_monitor_persists_setup_and_cannot_reuse_old_report(monkeypatch):
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "backend.settings")
    import django
    django.setup()
    from backend import manual_setup

    with connection() as conn:
        conn.execute("CREATE SCHEMA manual_setup_test")
    monkeypatch.setenv("PGOPTIONS", "-c search_path=manual_setup_test,public")
    fixture = setup_fixtures.ManualSetupTest()
    fixture.fixture()
    now = float(fixture.now + 5)
    stamp = lambda value: datetime.fromtimestamp(value, timezone.utc)
    hourly = [dict(item, time=fixture.now // 3600 * 3600 - (50 - i) * 3600)
              for i, item in enumerate(fixture.hourly)]
    report = {
        "provider": "gemini",
        "evidence": {"symbol": SYMBOL, "technical": {"M15": {"prior_20_high": 100.0}}},
        "timeframes": {
            name: {"score": score, "evidence_status": "AVAILABLE", "stale": False,
                   "provisional": False, "as_of": stamp(series[-1]["time"] + step).isoformat()}
            for name, score, series, step in (("M15", 35, fixture.bars, 900), ("H1", 40, hourly, 3600))
        },
    }
    spec = {
        "symbol": SYMBOL, "server": BROKER, "currency": "USC",
        "tick_size": 0.01, "tick_value_loss": 1, "point": 0.01, "contract_size": 1,
        "volume_min": 0.01, "volume_max": 10, "volume_step": 0.01, "stops_level": 0,
    }
    policy = Policy(extra_cost=0.01)

    def store_bar(conn, frame, item, step):
        conn.execute("""INSERT INTO market_bars VALUES (%s,%s,%s,%s,%s,%s,%s,1,2,'ea_utc')""",
                     (SYMBOL, frame, stamp(item["time"]), *(item[key] for key in ("open", "high", "low", "close"))))
        conn.execute("INSERT INTO market_ingestion_events VALUES (%s,%s,%s,%s)",
                     (SYMBOL, frame, stamp(item["time"]), stamp(item["time"] + step)))

    def run(conn, instant, price, quote_lag=0):
        quote = {"symbol": SYMBOL, "server": BROKER, "currency": "USC", "account": "fixture",
                 "bid": price, "ask": price + 0.02, "connected": True,
                 "quote_time": int(instant) - quote_lag}
        conn.execute("DELETE FROM ea_snapshot")
        conn.execute("INSERT INTO ea_snapshot VALUES (%s,%s)", (stamp(instant), Jsonb(quote)))
        conn.execute("""INSERT INTO ea_market_probe VALUES (1,%s,%s)
                        ON CONFLICT(id) DO UPDATE SET received_at=EXCLUDED.received_at""",
                     (stamp(instant), Jsonb(spec)))
        manual_setup.cycle(conn, policy, instant)
        return conn.execute("SELECT payload FROM manual_trade_monitor WHERE provider='gemini'").fetchone()[0]

    with connection() as conn:
        conn.execute(SCHEMA)
        conn.execute(SCHEMA)
        conn.execute("""
            CREATE TABLE market_bars(symbol TEXT,timeframe TEXT,time TIMESTAMPTZ,
                open FLOAT8,high FLOAT8,low FLOAT8,close FLOAT8,tick_volume INTEGER,spread INTEGER,source TEXT);
            CREATE TABLE ea_snapshot(received_at TIMESTAMPTZ,payload JSONB);
            CREATE TABLE ea_market_probe(id INTEGER PRIMARY KEY,received_at TIMESTAMPTZ,payload JSONB);
            CREATE TABLE gemini_skill_reports(created_at TIMESTAMPTZ PRIMARY KEY,payload JSONB);
            CREATE TABLE groq_skill_reports(LIKE gemini_skill_reports INCLUDING ALL);
            CREATE TABLE cloudflare_skill_reports(LIKE gemini_skill_reports INCLUDING ALL);
            CREATE TABLE market_ingestion_events(symbol TEXT,timeframe TEXT,candle_open TIMESTAMPTZ,received_at TIMESTAMPTZ);
        """)
        for candle in fixture.bars:
            store_bar(conn, "M15", candle, 900)
        for candle in hourly:
            store_bar(conn, "H1", candle, 3600)
        conn.execute("INSERT INTO gemini_skill_reports VALUES (%s,%s)", (stamp(now - 1), Jsonb(report)))
        conn.execute("INSERT INTO groq_skill_reports VALUES (%s,%s)",
                     (stamp(now - 1), Jsonb(dict(report, provider="groq"))))
        cloudflare = dict(
            report, provider="cloudflare",
            evidence={"symbol": SYMBOL, "technical": {"M15": {"prior_20_low": 98.9}}},
            timeframes={key: dict(frame, score=-frame["score"]) for key, frame in report["timeframes"].items()},
        )
        conn.execute("INSERT INTO cloudflare_skill_reports VALUES (%s,%s)",
                     (stamp(now - 1), Jsonb(cloudflare)))

        setup = run(conn, now, 99.5)
        assert setup["status"] == "WAIT_FOR_BREAKOUT"
        assert not setup["h4_available"]
        setup_id = setup["setup"]["id"]

        for index, (candle, expected) in enumerate((
            (setup_fixtures.bar(1, 100.25, 100.4, 99.9), "WAIT_FOR_RETEST"),
            (setup_fixtures.bar(2, 100.12, 100.4, 99.98), "WAIT_FOR_CONFIRMATION"),
            (setup_fixtures.bar(3, 100.55, 100.6, 100.1, 100.15), "ENTRY_CONFIRMED"),
        ), 1):
            instant = now + index * 900
            store_bar(conn, "M15", candle, 900)
            # H1 closes on its own grid while M15 advances independently.
            latest_h1 = instant // 3600 * 3600 - 3600
            if latest_h1 > hourly[-1]["time"]:
                hourly.append(dict(hourly[-1], time=latest_h1))
                store_bar(conn, "H1", hourly[-1], 3600)
            if index == 3:
                blocked = run(conn, instant, 100.55, quote_lag=31)
                assert blocked["status"] == "DATA_NOT_READY"
                assert blocked["specification"] is None
            value = run(conn, instant, 100.55)
            assert value["status"] == expected, value["reason"]
            assert value["setup"]["id"] == setup_id
        assert run(conn, instant + 1, 100.55)["status"] == "ENTRY_CONFIRMED"

    client = Client(HTTP_HOST="localhost")
    monkeypatch.setattr(manual_setup.time, "time", lambda: instant + 1)
    current = client.get("/manual-setup").json()
    assert current["status"] == "ENTRY_CONFIRMED"
    assert current["specification"]["currency"] == "USC"
    assert "identity" not in current["setup"]
    groq = client.get("/manual-setup?provider=groq").json()
    cloudflare = client.get("/manual-setup?provider=cloudflare").json()
    assert groq["status"] == "ENTRY_CONFIRMED"
    assert groq["setup"]["provider"] == "groq"
    assert groq["setup"]["id"] == current["setup"]["id"]
    assert cloudflare["status"] == "WAIT_FOR_BREAKOUT"
    assert cloudflare["setup"]["direction"] == "SELL"
    assert cloudflare["setup"]["breakout"] == 98.9
    assert client.get("/manual-setup?provider=openrouter").status_code == 422
    assert client.get("/manual-setup/history?provider=cloudflare").json()["setups"][0]["provider"] == "cloudflare"
    history = client.get("/manual-setup/history").json()["setups"]
    assert [event["status"] for event in history[0]["events"]] == [
        "WAIT_FOR_BREAKOUT", "WAIT_FOR_RETEST", "WAIT_FOR_CONFIRMATION", "ENTRY_CONFIRMED",
    ]
    assert len(history[0]["data_checks"]) == 2

    expired = now + policy.ttl
    monkeypatch.setattr(manual_setup.time, "time", lambda: expired)
    assert client.get("/manual-setup").status_code == 503
    with connection() as conn:
        for tick in range(int(now + 4 * 900), int(expired) + 1, 900):
            store_bar(conn, "M15", dict(setup_fixtures.bar(0), time=tick - 905), 900)
        latest_h1 = expired // 3600 * 3600 - 3600
        if latest_h1 > hourly[-1]["time"]:
            store_bar(conn, "H1", dict(hourly[-1], time=latest_h1), 3600)
        assert run(conn, expired, 100.55)["status"] == "SETUP_EXPIRED"
        assert run(conn, expired + 1, 100.55)["status"] == "SETUP_EXPIRED"
        assert conn.execute("SELECT count(*) FROM manual_trade_setup").fetchone()[0] == 3
        assert manual_setup.candidate((stamp(now - 1), report), expired, policy,
                                      fixture.bars, hourly)[2] == "Saved Gemini report has expired"



def test_existing_gemini_history_migrates_without_losing_rows(monkeypatch):
    with connection() as conn:
        conn.execute("CREATE SCHEMA manual_setup_upgrade")
    monkeypatch.setenv("PGOPTIONS", "-c search_path=manual_setup_upgrade,public")
    with connection() as conn:
        conn.execute("""
            CREATE TABLE manual_trade_setup(analysis_at BIGINT PRIMARY KEY,payload JSONB NOT NULL);
            CREATE TABLE manual_trade_monitor(singleton BOOLEAN PRIMARY KEY CHECK(singleton),payload JSONB NOT NULL);
            INSERT INTO manual_trade_setup VALUES (42,'{"id":42}');
            INSERT INTO manual_trade_monitor VALUES (TRUE,'{"status":"WAIT_FOR_BREAKOUT"}');
        """)
        conn.execute(SCHEMA)
        conn.execute(SCHEMA)
        assert conn.execute("SELECT provider,payload FROM manual_trade_setup").fetchone() == ("gemini", {"id": 42})
        assert conn.execute("SELECT provider,payload FROM manual_trade_monitor").fetchone() == (
            "gemini", {"status": "WAIT_FOR_BREAKOUT"},
        )
