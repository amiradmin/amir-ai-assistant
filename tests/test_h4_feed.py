from datetime import datetime, timedelta, timezone
import os

import pytest
from psycopg.rows import dict_row

from assistant.data_repair.session_calendar import Calendar
from assistant.recovery import NATIVE_SOURCE, reviewed_periods
from assistant.timescale_store import connection
from backend import h4_feed, recovery_clock, recovery_store

UTC = timezone.utc
PERIOD = reviewed_periods()[0]
END = datetime(2026, 12, 3, 18, tzinfo=UTC)
WIDTH = timedelta(hours=4)


def native(start, conflict=False):
    return {"utc_open": start, "server_open": int(start.timestamp()) + 7200,
            "time": int(start.timestamp()), "received_at": END,
            "source": NATIVE_SOURCE, "open": 2000, "high": 2002, "low": 1999, "close": 2001,
            "conflict": conflict}


def test_gaps_need_complete_dated_closure():
    newest = native(END - WIDTH)
    older = native(END - 3 * WIDTH)
    gap = (END - 2 * WIDTH, END - WIDTH)
    now = END + timedelta(seconds=10)
    tail, reason = h4_feed.continuity([newest, older], [PERIOD], Calendar(), now, END)
    assert tail == [newest] and "Missing" in reason
    verified = Calendar([(*gap, "closed")])
    assert h4_feed.continuity([newest, older], [PERIOD], verified, now, END)[0] == [newest, older]
    disputed = Calendar([(*gap, "closed"), (gap[0], gap[0] + timedelta(minutes=1), "active")])
    assert h4_feed.continuity([newest, older], [PERIOD], disputed, now, END)[0] == [newest]
    assert not h4_feed.continuity([dict(newest, conflict=True)], [PERIOD], verified, now, END)[0]
    assert not h4_feed.continuity([dict(newest, server_open=newest["server_open"] + 3600)],
                                  [PERIOD], verified, now, END)[0]


@pytest.mark.skipif(os.getenv("DATA_REPAIR_TEST_POSTGRES") != "1", reason="requires disposable PostgreSQL")
def test_h4_backfill_and_verified_analysis_view(monkeypatch):
    with connection() as conn:
        conn.execute("CREATE SCHEMA h4_feed_test")
    monkeypatch.setenv("PGOPTIONS", "-c search_path=h4_feed_test,public")
    monkeypatch.delenv("DATA_REPAIR_SESSION_EVIDENCE", raising=False)
    requested_at = END + timedelta(seconds=15)
    with connection() as conn:
        conn.row_factory = dict_row
        conn.execute(recovery_store.SCHEMA)
        conn.execute(recovery_clock.CLOCK_SCHEMA)
        conn.execute("INSERT INTO recovery_cursor VALUES('H4',%s,NULL)", (END,))
        page = recovery_store.take_request(conn, {"connected": True, "pending_tf": None},
                                           requested_at, [PERIOD], repair_h4=True)
        assert page.timeframe == "H4" and page.end == END and page.start < END - 50 * WIDTH
        assert h4_feed.evidence(conn, requested_at, [PERIOD])["status"] == "H4_RECOVERY_PENDING"
        # Inputs here are authenticated broker-page fixtures. The pre-existing
        # protocol regression suite verifies that recovery leaves market_bars intact.
        for index in range(1, 51):
            bar = native(END - index * WIDTH)
            conn.execute(
                """INSERT INTO recovery_native_bars
                    VALUES('H4',%s,%s,2000,2002,1999,2001,10,2,'broker_h4',%s,%s)""",
                (bar["utc_open"], bar["server_open"], NATIVE_SOURCE, requested_at),
            )
        ready = h4_feed.evidence(conn, requested_at, [PERIOD])
        assert ready["status"] == "AVAILABLE" and ready["contiguous_bars"] == 50
        assert ready["as_of"] == END.isoformat()
        conn.execute("INSERT INTO recovery_conflicts VALUES('H4',%s,%s)", (END - WIDTH, requested_at))
        blocked = h4_feed.evidence(conn, requested_at, [PERIOD], include_indicators=False)
        assert blocked["status"] == "H4_RECOVERY_PENDING"
        assert "Conflicting" in blocked["reason"]


def test_broker_weekend_exemption_requires_no_overlapping_sessions():
    saturday = datetime(2026, 11, 28, tzinfo=UTC) - timedelta(hours=2)
    monday = saturday + timedelta(days=2)
    sessions = [
        {"day": 5, "from": 3720, "to": 86340},
        {"day": 1, "from": 3960, "to": 86340},
    ]
    assert h4_feed.broker_weekend_gap(saturday, monday, [PERIOD], sessions)
    assert not h4_feed.broker_weekend_gap(saturday, monday + WIDTH, [PERIOD], sessions)
    assert not h4_feed.broker_weekend_gap(
        saturday, monday, [PERIOD], [*sessions, {"day": 0, "from": 40000, "to": 50000}]
    )
