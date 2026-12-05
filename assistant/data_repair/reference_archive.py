"""Pinned native MT5 capture. No probe data or stored candles enter this reference."""
from datetime import datetime, timedelta
from functools import lru_cache
import hashlib
from pathlib import Path

from .offset_registry import UTC, for_wall_span, for_utc_span
from .validator import valid_ohlc

ARCHIVE_SHA256 = "e14cdfdd241acc05e34b9b1ad5996e0421e3674466918dfe2d8414c4dbd21166"
ARCHIVE_ID = "litefinance-native-m1-2024-02-07--2026-12-04"
M1 = timedelta(minutes=1)


def aggregate(rows):
    return (rows[0][0], max(r[1] for r in rows), min(r[2] for r in rows), rows[-1][3])


class Archive:
    def __init__(self, rows=None, status="unconfigured"):
        self.rows = {} if rows is None else rows
        self.status = status

    def at(self, utc):
        period = for_utc_span(utc, utc + M1)
        return self.rows.get(utc + timedelta(minutes=period.minutes)) if period else None

    def bar(self, utc, minutes, calendar=None):
        rows = []
        complete = True
        for slot in range(minutes):
            stamp = utc + slot * M1
            prices = self.at(stamp)
            closed = calendar is not None and calendar.state(stamp) == "closed"
            if prices:
                rows.append(prices)
                complete &= not closed
            elif not closed:
                complete = False
        return (aggregate(rows), complete) if rows else (None, False)


def parse_native(line):
    fields = line.rstrip().split(b"\t")
    stamp = datetime.strptime((fields[0] + b" " + fields[1]).decode("ascii"), "%Y.%m.%d %H:%M:%S").replace(tzinfo=UTC)
    prices = tuple(float(part) for part in fields[2:6])
    if stamp.second or not valid_ohlc(prices):
        raise ValueError("invalid native M1 row")
    return stamp, prices


@lru_cache(maxsize=1)
def _load(path, signature):
    digest = hashlib.sha256()
    rows = {}
    try:
        with path.open("rb") as stream:
            digest.update(next(stream))
            for line in stream:
                digest.update(line)
                if not b"2026.11.06" <= line[:10] <= b"2026.12.04":
                    continue
                stamp, prices = parse_native(line)
                if for_wall_span(stamp, stamp + M1):
                    if stamp in rows:
                        return Archive(status="duplicate_native_timestamp")
                    rows[stamp] = prices
    except (OSError, ValueError, StopIteration):
        return Archive(status="invalid_archive")
    if digest.hexdigest() != ARCHIVE_SHA256:
        return Archive(status="archive_checksum_mismatch")
    return Archive(rows, "verified_archive")


def load_archive(filename):
    if not filename:
        return Archive()
    path = Path(filename)
    try:
        info = path.stat()
    except OSError:
        return Archive(status="archive_unavailable")
    if not path.is_file():
        return Archive(status="archive_unavailable")
    return _load(path, (info.st_ino, info.st_size, info.st_mtime_ns))
