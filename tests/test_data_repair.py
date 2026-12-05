from datetime import datetime, timedelta, timezone

import pytest

from assistant.data_repair.backfill_engine import evaluate
from assistant.data_repair.candle_rebuilder import rebuild_h4
from assistant.data_repair.gap_detector import detect_gap
from assistant.data_repair.session_calendar import Calendar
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

    def fetchall(self):
        return []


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
    calendar = Calendar()
    assert calendar.state(monday + 65 * MINUTE) == "possible_closure"
    assert calendar.state(monday + 66 * MINUTE) == "unknown_session"
    assert calendar.state(monday - timedelta(days=1)) == "possible_closure"
    assert calendar.state(monday + timedelta(days=70)) == "unknown_offset"


def test_internal_gap_missing_slots():
    assert detect_gap(START, START + MINUTE, 1) is None
    gap = detect_gap(START, START + 4 * MINUTE, 1)
    assert (gap.start, gap.end, gap.missing, gap.classification) == (
        START + MINUTE, START + 4 * MINUTE, 3, "unknown_historical_session")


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


def test_corrected_reference_rejects_circular_probe_agreement():
    from assistant.data_repair.backfill_engine import evaluate_direct
    from assistant.data_repair.reference_archive import Archive

    stored = Reference((*PRICES, "ea_corrected_utc"))
    raw = bar()["server_time"]
    assert evaluate_direct(stored, "M1", raw, START, PRICES).verdict == "unverified_reference"
    independent = Archive({START + 120 * MINUTE: PRICES})
    verified = evaluate_direct(stored, "M1", raw, START, PRICES, independent)
    assert verified.verdict == "verified_corrected_reference"
    wrong = Archive({START + 120 * MINUTE: (2000, 2004, 1999, 2001)})
    rejected = evaluate_direct(stored, "M1", raw, START, PRICES, wrong)
    assert rejected.rejection_reason == "archive_ohlc_mismatch"


def test_session_coverage_window_requires_verified_closure():
    from assistant.data_repair.candle_rebuilder import coverage

    t = START.replace(hour=21, minute=58)
    calendar = Calendar(((t, t + MINUTE, "active"), (t + MINUTE, t + 2 * MINUTE, "closed")))
    assert coverage(t, 2, [t], calendar).percentage == 100
    assert coverage(t, 2, [t]).percentage is None
    assert coverage(t, 2, [], calendar).missing_intervals == [
        {"start": t.isoformat(), "end": (t + MINUTE).isoformat(), "state": "active"},
        {"start": (t + MINUTE).isoformat(), "end": (t + 2 * MINUTE).isoformat(), "state": "closed"},
    ]
    assert coverage(t, 2, [t, t + MINUTE], calendar).calendar_conflict


def test_gap_counts_grid_points_at_irregular_boundaries():
    delta = timedelta(seconds=30)
    gap = detect_gap(START + delta, START + MINUTE + delta, 1)
    assert gap.missing == 1 and gap.irregular_spacing
    assert gap.start == START + MINUTE
    assert detect_gap(START + delta, START + MINUTE, 1) is None
    calendar = Calendar(((START + MINUTE, START + 2 * MINUTE, "closed"),
                         (START + 2 * MINUTE, START + 3 * MINUTE, "active")))
    gap = detect_gap(START, START + 3 * MINUTE, 1, calendar)
    assert gap.slots == {"scheduled_closure": 1, "missing_active": 1}
    assert gap.classification == "mixed_session_status"
    old = START - timedelta(days=100)
    assert detect_gap(old, old + 4 * MINUTE, 1).slots == {"unknown_offset": 3}


def test_broker_h4_grid_is_distinct_from_legacy_utc_grid():
    from assistant.data_repair.utc_normalizer import grid_valid
    assert grid_valid(START, "H4", "broker") is True
    assert grid_valid(START, "H4", "legacy_utc") is False
    assert grid_valid(START + 120 * MINUTE, "H4", "broker") is False
    assert grid_valid(START + 120 * MINUTE, "H4", "legacy_utc") is True


@pytest.mark.parametrize("csv_count", [118, 0])
def test_h4_exceptions_can_use_independently_verified_corrected_m1(csv_count):
    from assistant.data_repair.backfill_engine import evaluate_h4
    from assistant.data_repair.reference_archive import Archive, aggregate

    prices = [PRICES] * 118 + [(2001.0, 2010.0, 1998.0, 2009.0)] * 122
    expected = aggregate(prices)
    rows = [(START + i * MINUTE, *p, "historical_csv" if i < csv_count else "ea_corrected_utc")
            for i, p in enumerate(prices)]
    archive = Archive({t + 120 * MINUTE: tuple(row[:4]) for t, *row in rows})
    reference = Reference(None)
    reference.fetchall = lambda: rows
    raw = bar(tf="H4")["server_time"]
    baseline = evaluate_h4(reference, raw, START, expected)
    assert baseline.verdict == ("partial_m1_mismatch" if csv_count else "insufficient_m1")
    candidate = evaluate_h4(reference, raw, START, expected, archive)
    assert candidate.verdict == "verified_h4_candidate"
    assert candidate.reference == expected and candidate.coverage["percentage"] == 100
    assert candidate.csv_coverage["missing_intervals"] == [
        {"start": (START + csv_count * MINUTE).isoformat(), "end": (START + 240 * MINUTE).isoformat(),
         "state": "active"}
    ]


def test_dst_anchors_are_reported_without_approving_periods(tmp_path, monkeypatch):
    from assistant.data_repair import dst_verification as dst
    import hashlib

    export = tmp_path / "native.csv"
    export.write_bytes(
        b"<DATE>\t<TIME>\t<OPEN>\t<HIGH>\t<LOW>\t<CLOSE>\n"
        b"2026.01.05\t01:06:00\t2000\t2002\t1999\t2001\n"
        b"2026.03.09\t00:05:00\t2000\t2002\t1999\t2001\n"
        b"2026.07.06\t01:06:00\t2000\t2002\t1999\t2001\n"
    )
    monkeypatch.setattr(dst, "ARCHIVE_SHA256", hashlib.sha256(export.read_bytes()).hexdigest())
    summer = dst.UTC
    stamp = datetime(2026, 7, 6, 1, 6, tzinfo=summer)
    report = dst.inspect(export, {stamp: (stamp - 180 * MINUTE, PRICES, "independent capture fixture")})
    assert report["samples"]["spring_transition"]["2026.03.09"]["first_wall"] == "00:05:00"
    assert report["samples"]["winter"]["2026.01.05"]["bars"] == 1
    assert report["utc_anchors"][0]["status"] == "anchor_supported"
    assert report["approval"] == "registry_review_required"
    with pytest.raises(ValueError, match="unverified_offset"):
        normalize(int(stamp.timestamp()), 180, "M1")


def test_native_archive_requires_matching_checksum(tmp_path, monkeypatch):
    from assistant.data_repair import reference_archive as archive
    import hashlib

    export = tmp_path / "native.csv"
    export.write_bytes(
        b"<DATE>\t<TIME>\t<OPEN>\t<HIGH>\t<LOW>\t<CLOSE>\n"
        b"2026.11.23\t08:00:00\t2000\t2002\t1999\t2001\n"
    )
    monkeypatch.setattr(archive, "ARCHIVE_SHA256", hashlib.sha256(export.read_bytes()).hexdigest())
    verified = archive.load_archive(export)
    assert verified.status == "verified_archive" and verified.at(START) == PRICES
    with export.open("ab") as stream:
        stream.write(b"2026.11.23\t08:01:00\t2000\t2002\t1999\t2001\n")
    modified = archive.load_archive(export)
    assert modified.status == "archive_checksum_mismatch" and modified.at(START) is None


def test_session_manifest_requires_verified_evidence(tmp_path):
    import json
    from assistant.data_repair.session_calendar import load_calendar

    path = tmp_path / "sessions.json"
    start = START.isoformat()
    end = (START + MINUTE).isoformat()
    record = {"start_utc": start, "end_utc": end, "state": "closed", "evidence": "test-evidence"}
    data = {"version": 1, "broker": BROKER, "symbol": SYMBOL, "intervals": [dict(record, status="candidate")]}
    path.write_text(json.dumps(data))
    assert load_calendar(path).state(START) == "unknown_session"
    data["intervals"] = [dict(record, status="verified")]
    path.write_text(json.dumps(data))
    assert load_calendar(path).state(START) == "closed"
    assert load_calendar(path).state(START + MINUTE) == "unknown_session"
    data["intervals"] *= 2
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="Overlapping"):
        load_calendar(path)
