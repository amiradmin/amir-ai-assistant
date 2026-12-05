from datetime import datetime, timedelta, timezone

import pytest

from assistant.data_repair.backfill_engine import evaluate
from assistant.data_repair.candle_rebuilder import rebuild_h4
from assistant.data_repair.gap_detector import detect_gap
from assistant.data_repair.session_calendar import classify
from assistant.data_repair.utc_normalizer import BROKER, SYMBOL, normalize
from assistant.data_repair.validator import PRICE
from assistant.data_repair.worker import main

UTC = timezone.utc
MINUTE = timedelta(minutes=1)
START = datetime(2026, 11, 23, 6, tzinfo=UTC)
PRICES = (2000.0, 2002.0, 1999.0, 2001.0)


def bar(t=START, tf="M1", prices=PRICES):
    return {"timeframe": tf, "server_time": int(t.timestamp()) + 7200, **dict(zip(PRICE, prices))}


def probe(*bars, offset=120):
    return {"symbol": SYMBOL, "server": BROKER, "offset_minutes": offset, "bars": list(bars)}


class Reference:
    def __init__(self, row):
        self.row = row

    def execute(self, query, params):
        return self

    def fetchone(self):
        return self.row


def test_winter_normalization_on_broker_grid():
    assert normalize(bar(tf="H4")["server_time"], 120, "H4") == START
    with pytest.raises(ValueError, match="misaligned_timestamp"):
        normalize(bar(START + MINUTE, "H4")["server_time"], 120, "H4")


@pytest.mark.parametrize("time,offset", [(START, 180), (datetime(2026, 8, 1, tzinfo=UTC), 120),
                                         (datetime(2026, 12, 6, tzinfo=UTC), 120)])
def test_unverified_dst_and_outside_winter_window(time, offset):
    with pytest.raises(ValueError, match="unverified_offset"):
        normalize(bar(time)["server_time"], offset, "M1")


def test_scheduled_closures_are_candidates_only():
    monday = START.replace(hour=0) - 2 * timedelta(hours=1)
    assert classify(monday, monday + 66 * MINUTE) == "possible_scheduled_closure"
    assert classify(monday + 65 * MINUTE, monday + 67 * MINUTE) == "unexplained"
    assert classify(monday - timedelta(days=1), monday) == "possible_scheduled_closure"
    assert classify(monday + timedelta(days=70), monday + timedelta(days=71)) == "unexplained_unknown_offset"


def test_internal_gap_missing_slots():
    assert detect_gap(START, START + MINUTE, 1) is None
    gap = detect_gap(START, START + 4 * MINUTE, 1)
    assert (gap.start, gap.end, gap.missing, gap.classification) == (
        START + MINUTE, START + 4 * MINUTE, 3, "unexplained")


def test_h4_agreement_does_not_establish_coverage():
    m1 = [(START + i * MINUTE, PRICES) for i in range(240)]
    assert rebuild_h4(START, m1) == (PRICES, True)
    assert rebuild_h4(START, m1[:3] + m1[4:]) == (PRICES, False)
    assert rebuild_h4(START + MINUTE, m1) == (None, False)
    assert rebuild_h4(START, m1[:3] + m1[2:]) == (None, False)


def test_stale_probe_does_not_produce_evidence():
    assert evaluate(None, probe(bar()), START, START + 6 * MINUTE) == ("stale_probe", [])


@pytest.mark.parametrize("reference,expected", [
    (None, "pending_missing"),
    ((*PRICES, "historical_csv"), "historical_match"),
    ((*PRICES, "legacy_unverified"), "unverified_reference"),
    ((2007.0, 2009.0, 2006.0, 2008.0, "historical_csv"), "conflicting_ohlc"),
])
def test_probe_comparison_and_exact_duplicate(reference, expected):
    received = START + 5 * MINUTE
    status, evidence = evaluate(Reference(reference), probe(bar(), bar()), received, received)
    assert status == "processed"
    assert [row.verdict for row in evidence] == [expected]


def test_conflicting_prices_in_one_probe():
    received = START + 5 * MINUTE
    _, evidence = evaluate(None, probe(bar(), bar(prices=(2000.0, 2003.0, 1999.0, 2001.0))), received, received)
    assert [row.verdict for row in evidence] == ["conflicting_probe_prices"] * 2


def test_non_dry_run_fails_before_connecting(monkeypatch):
    monkeypatch.setenv("DATA_REPAIR_DRY_RUN", "0")
    monkeypatch.setattr("sys.argv", ["worker", "--once"])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2
