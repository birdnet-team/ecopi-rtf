import csv
import json
import runpy
import sys

import pytest

from utils import data_processor as dp
from utils.ecopi_api import EcoPiClient, parse_dt


@pytest.mark.parametrize("extension", ["csv", "json"])
@pytest.mark.parametrize("extra_count", [0, 2000])
def test_export_does_not_duplicate_detections_at_week_boundaries(tmp_path, monkeypatch, extension, extra_count):
    # The API includes both ends of each requested time window. Include two distinct
    # detections at the same boundary, as well as the export's first and last instant.
    detections = [
        {"uid": "start", "datetime": "2026-01-01T00:00:00Z"},
        *[{"uid": f"extra-{i}", "datetime": "2026-01-07T00:00:00Z"} for i in range(extra_count)],
        {"uid": "before", "datetime": "2026-01-07T23:59:59Z"},
        {"uid": "boundary-a", "datetime": "2026-01-08T00:00:00Z"},
        {"uid": "boundary-b", "datetime": "2026-01-08T00:00:00Z"},
        {"uid": "after", "datetime": "2026-01-08T00:00:01Z"},
        {"uid": "end", "datetime": "2026-01-15T00:00:00Z"},
    ]
    client = EcoPiClient("test-token", "test-project")
    requests = []

    def get(path, params):
        assert path == "detections/"
        assert params["limit"] == 2000
        assert params["order_by"] == "datetime"
        start, end = parse_dt(params["datetime__gte"]), parse_dt(params["datetime__lte"])
        offset = params["offset"]
        requests.append((start, end, offset))
        matching = [row for row in detections if start <= parse_dt(row["datetime"]) <= end]
        return matching[offset : offset + params["limit"]]

    monkeypatch.setattr(client, "get", get)
    monkeypatch.setattr(dp, "api", lambda: client)
    monkeypatch.setattr("time.sleep", lambda _: None)
    out = tmp_path / f"detections.{extension}"
    monkeypatch.setattr(
        sys,
        "argv",
        ["scripts/export_detections.py", "--from", "2026-01-01", "--to", "2026-01-15", "--out", str(out)],
    )
    runpy.run_path("scripts/export_detections.py", run_name="__main__")

    assert [offset for _, _, offset in requests] == ([0, 2000, 0] if extra_count else [0, 0])
    assert requests[0][1] == requests[-1][0]
    if extension == "csv":
        with out.open(newline="") as f:
            exported = list(csv.DictReader(f))
    else:
        exported = json.loads(out.read_text())
    assert [row["uid"] for row in exported] == [row["uid"] for row in detections]
