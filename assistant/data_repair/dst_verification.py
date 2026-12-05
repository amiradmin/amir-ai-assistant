"""Inspect native samples and validate independent same-feed UTC anchors offline.

This command reports evidence. Registry changes require review and a new version.
"""
import argparse
from collections import defaultdict
import csv
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path

from .offset_registry import BROKER, SYMBOL, UTC
from .reference_archive import ARCHIVE_SHA256, parse_native
from .validator import PRICE, valid_ohlc

SAMPLE_DAYS = {
    "winter": ("2026.01.05", "2026.12.04"),
    "spring_transition": ("2026.03.06", "2026.03.09", "2026.03.27", "2026.03.30"),
    "summer": ("2026.07.06",),
    "autumn_transition": ("2026.10.23", "2026.10.26", "2026.10.30", "2026.11.02"),
}


def read_anchors(filename):
    if not filename:
        return {}
    anchors = {}
    with Path(filename).open(newline="") as stream:
        for record in csv.DictReader(stream):
            stamp = datetime.fromisoformat(record["native_wall"])
            utc = datetime.fromisoformat(record["independent_utc"])
            prices = tuple(float(record[key]) for key in PRICE)
            if (stamp.tzinfo is not None or utc.utcoffset() != timedelta()
                    or utc.second or stamp.second or utc.microsecond or stamp.microsecond
                    or not valid_ohlc(prices) or not record["evidence"].strip()
                    or record["broker"] != BROKER or record["symbol"] != SYMBOL):
                raise ValueError("Invalid same-feed native/UTC anchor")
            wall = stamp.replace(tzinfo=UTC)
            if wall in anchors:
                raise ValueError("Duplicate native anchor")
            anchors[wall] = utc, prices, record["evidence"]
    return anchors


def inspect(native_file, anchors):
    days = {day for samples in SAMPLE_DAYS.values() for day in samples}
    days.update(t.strftime("%Y.%m.%d") for t in anchors)
    native = {}
    daily = defaultdict(list)
    digest = hashlib.sha256()
    with Path(native_file).open("rb") as stream:
        digest.update(next(stream))
        for line in stream:
            digest.update(line)
            day = line[:10].decode("ascii")
            if day in days:
                stamp, prices = parse_native(line)
                if stamp in native:
                    raise ValueError("Duplicate native sample timestamp")
                native[stamp] = prices
                daily[day].append(stamp.strftime("%H:%M:%S"))
    samples = {
        label: {day: {"first_wall": min(daily[day]), "last_wall": max(daily[day]), "bars": len(daily[day])}
                if daily[day] else {"bars": 0} for day in dates}
        for label, dates in SAMPLE_DAYS.items()
    }
    comparisons = []
    checksum_ok = digest.hexdigest() == ARCHIVE_SHA256
    for wall, (utc, prices, evidence) in sorted(anchors.items()):
        offset = (wall - utc) // timedelta(minutes=1)
        if not checksum_ok:
            status = "archive_unverified"
        elif wall not in native:
            status = "native_sample_missing"
        elif native[wall] != prices:
            status = "ohlc_mismatch"
        elif offset not in (120, 180):
            status = "unexpected_offset"
        else:
            status = "anchor_supported"
        comparisons.append({"native_wall": wall.replace(tzinfo=None).isoformat(), "utc": utc.isoformat(),
                            "offset_minutes": offset, "status": status, "evidence": evidence})
    return {"broker": BROKER, "symbol": SYMBOL, "archive_sha256": digest.hexdigest(),
            "archive_matches_registry": checksum_ok, "samples": samples, "utc_anchors": comparisons,
            "approval": "registry_review_required", "independent_utc_evidence": bool(anchors)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive")
    parser.add_argument("--anchors")
    args = parser.parse_args()
    print(json.dumps(inspect(args.archive, read_anchors(args.anchors)), indent=2))


if __name__ == "__main__":
    main()
