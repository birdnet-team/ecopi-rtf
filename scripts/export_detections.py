"""Export detections of a project to CSV/JSON, walking the API in weekly time windows.

    CONFIG_FILE=configs/swamp_config.yaml python scripts/export_detections.py \
        --species amecro,blujay --from 2024-12-10 --to 2025-01-31 --out export/swamp/detections.csv
"""

import argparse
import csv
import json
import os
import sys
import time
from datetime import UTC, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils import data_processor as dp  # noqa: E402

FIELDS = [
    "uid",
    "species_code",
    "datetime",
    "datetime_recording",
    "recorder_field_id",
    "confidence",
    "start",
    "end",
    "has_media",
    "url_download_media",
]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--species", default="", help="comma-separated species codes (default: all)")
    parser.add_argument("--recorders", default="", help="comma-separated recorder field ids (default: all)")
    parser.add_argument("--from", dest="start", required=True, help="start date, YYYY-MM-DD (UTC)")
    parser.add_argument("--to", dest="end", default=None, help="end date, YYYY-MM-DD (UTC, default: now)")
    parser.add_argument("--min-conf", type=float, default=0.5)
    parser.add_argument("--media-only", action="store_true", help="only detections with audio")
    parser.add_argument("--out", required=True, help="output file (.csv or .json)")
    args = parser.parse_args()

    start = datetime.fromisoformat(args.start).replace(tzinfo=UTC)
    end = datetime.fromisoformat(args.end).replace(tzinfo=UTC) if args.end else datetime.now(UTC)
    filters = {"confidence__gte": args.min_conf}
    if args.species:
        filters["species_code__in"] = args.species
    if args.recorders:
        filters["recorder_field_id__in"] = args.recorders
    if args.media_only:
        filters["has_media"] = "true"

    rows = []
    seen_uids: set[str] = set()
    window = start
    while window < end:
        window_end = min(window + timedelta(days=7), end)
        # 2000 rows/page, up to 5 pages per week; split the range further if a week is truncated
        batch = dp.api().detections(
            window, window_end, only=tuple(FIELDS), limit=2000, max_rows=10000, order_by="datetime", **filters
        )
        if len(batch) >= 10000:
            print(f"warning: {window:%Y-%m-%d} week truncated at 10000 rows; use a narrower filter", file=sys.stderr)
        # Adjacent windows share an inclusive endpoint. Keep each detection UID once.
        for row in batch:
            uid = row.get("uid")
            if uid:
                if uid in seen_uids:
                    continue
                seen_uids.add(uid)
            rows.append(row)
        print(f"{window:%Y-%m-%d} .. {window_end:%Y-%m-%d}: {len(batch)} rows", file=sys.stderr)
        window = window_end
        time.sleep(0.5)  # be gentle with the API

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    if args.out.endswith(".csv"):
        with open(args.out, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
    else:
        with open(args.out, "w") as f:
            json.dump(rows, f, indent=2)
    print(f"{len(rows)} detections written to {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
