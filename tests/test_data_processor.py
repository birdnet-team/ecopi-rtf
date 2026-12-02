from datetime import UTC, datetime

import pytest

import config as cfg
from utils import data_processor as dp
from utils.ecopi_api import EcoPiError

CHICKADEE = cfg.SPECIES_DATA["bkcchi"]["sci_name"]
NUTHATCH = cfg.SPECIES_DATA["whbnut"]["sci_name"]
BLACKLISTED = next(code for code, data in cfg.SPECIES_DATA.items() if data.get("blacklisted"))


def test_week_scheme_matches_geomodel():
    assert dp.get_current_week(datetime(2026, 1, 1)) == 1
    assert dp.get_current_week(datetime(2026, 1, 22)) == 4
    assert dp.get_current_week(datetime(2026, 6, 15)) == 23
    assert dp.get_current_week(datetime(2026, 12, 31)) == 48


def test_confidence_score_blends_rare_species(monkeypatch):
    monkeypatch.setitem(cfg.SPECIES_DATA["bkcchi"], "frequencies", [50.0] * 24 + [2.0] * 24)
    assert dp.get_confidence_score("bkcchi", 90, week=1) == 90
    assert dp.get_confidence_score("bkcchi", 90, week=30) == int(90 * 0.75 + 2 * 0.25)


def test_total_detections_maps_scientific_names_and_filters(fake_api):
    fake_api(
        detections_count={
            "results": [
                {"scientific_name": CHICKADEE, "recorder_field_id": 1, "detections_count": 10},
                {"scientific_name": CHICKADEE, "recorder_field_id": 2, "detections_count": 5},
                {"scientific_name": NUTHATCH, "recorder_field_id": 1, "detections_count": 2},
                {
                    "scientific_name": cfg.SPECIES_DATA[BLACKLISTED]["sci_name"],
                    "recorder_field_id": 1,
                    "detections_count": 99,
                },
                {"scientific_name": "Unknown species", "recorder_field_id": 1, "detections_count": 7},
            ]
        }
    )
    totals = dp.get_total_detections(min_count=3)
    assert totals["total_detections"] == 15
    assert list(totals["species_counts"]) == ["bkcchi"]
    assert totals["species_counts"]["bkcchi"]["recorders"] == {1: 10, 2: 5}
    assert dp.get_total_detections(recorder_list=[2], min_count=0)["total_detections"] == 5


def test_total_detections_survives_api_errors(fake_api):
    def boom(**_):
        raise EcoPiError("502")

    fake_api(detections_count=boom)
    assert dp.get_total_detections() == {"total_detections": 0, "species_counts": {}}


def test_most_active_species_bins_local_hours(fake_api):
    client = fake_api(
        time_series=lambda **kw: (
            {"results": [{"interval_end": "2026-12-02T00:00:00.000000+0000", "detections_count": 1}]}
            if kw.get("interval_unit") == "day"
            else {
                "results": [
                    {
                        "interval_start": "2026-12-01T07:00:00.000000-0500",
                        "scientific_name": CHICKADEE,
                        "detections_count": 4,
                    },
                    {
                        "interval_start": "2026-11-30T07:00:00.000000-0500",
                        "scientific_name": CHICKADEE,
                        "detections_count": 3,
                    },
                    {
                        "interval_start": "2026-12-01T22:00:00.000000-0500",
                        "scientific_name": NUTHATCH,
                        "detections_count": 6,
                    },
                ]
            }
        )
    )
    result = dp.get_most_active_species(n=5, hours=168, min_count=1, locale="de")
    assert list(result) == ["bkcchi", "whbnut"]
    assert result["bkcchi"]["detections"][7] == 7
    assert result["whbnut"]["detections"][22] == 6
    assert result["bkcchi"]["total_detections"] == 7
    hourly_call = next(kw for name, kw in client.calls if name == "time_series" and kw["interval_unit"] == "hour")
    assert hourly_call["time_zone"] == cfg.TIMEZONE
    assert hourly_call["group_by"] == ("scientific_name", "confirmed")


def test_weekly_detections_marks_weeks_without_recordings(fake_api):
    fake_api(
        time_series={
            "results": [
                {"interval_start": "2026-01-02T00:00:00+0000", "detections_count": 3, "sum_recorded_minutes": 1440},
                {"interval_start": "2026-01-09T00:00:00+0000", "detections_count": 0, "sum_recorded_minutes": 1440},
                {"interval_start": "2026-01-16T00:00:00+0000", "detections_count": 0, "sum_recorded_minutes": 0},
            ]
        }
    )
    weekly = dp.get_weekly_detections(species_code="bkcchi")
    assert weekly["detections"][0] == 3
    assert weekly["detections"][1] == 0
    assert weekly["detections"][2] == -1
    assert max(weekly["frequencies"]) == pytest.approx(1.0)


def test_detections_api_is_bounded(fake_api):
    client = fake_api(detections=[])
    with pytest.raises(ValueError, match="too large"):
        dp.get_detections_api({"from_date": "2025-01-01", "to_date": "2025-06-01"})
    with pytest.raises(ValueError):
        dp.get_detections_api({"from_date": "2025-02-01", "to_date": "2025-01-01"})
    dp.get_detections_api({"limit": "100000000"})
    assert client.calls[-1][1]["limit"] == dp.API_MAX_LIMIT


def test_detections_api_sum_uses_aggregation(fake_api):
    client = fake_api(
        time_series={
            "results": [
                {"interval_start": "2026-12-01T00:00:00+0100", "scientific_name": CHICKADEE, "detections_count": 2},
                {"interval_start": "2026-12-02T00:00:00+0100", "scientific_name": CHICKADEE, "detections_count": 5},
            ]
        }
    )
    result = dp.get_detections_api({"sum": "day", "species": "bkcchi", "from_date": "2026-11-01"})
    assert result == [{"interval": "2026-12-01", "count": 2}, {"interval": "2026-12-02", "count": 5}]
    assert client.calls[0][0] == "time_series"


def test_total_audio_sums_yearly_buckets(fake_api):
    client = fake_api(
        time_series={
            "total_sum_recorded_minutes": 1e9,  # inflated by the API for multi-decade buckets; not used
            "results": [
                {"sum_recorded_minutes": 600.0},
                {"sum_recorded_minutes": 30.5},
                {"sum_recorded_minutes": None},
            ],
        }
    )
    assert dp.get_total_audio_duration() == 630 * 60 + 30
    assert client.calls[0][1]["interval_unit"] == "year"
    assert client.calls[0][1].get("interval_size", 1) == 1


def test_format_duration_shows_years_from_365_days():
    assert dp.format_duration(3 * 86400 + 4 * 3600 + 5 * 60) == "3d 4h 5m"
    assert dp.format_duration(364 * 86400) == "364d 0h 0m"
    assert dp.format_duration(2 * 365 * 86400 + 45 * 86400 + 6 * 3600 + 59) == "2y 45d 6h"
    assert dp.format_duration(400 * 86400, locale="de") == "1J 35T 0h"


def test_request_audio_requests_only_species_without_media(fake_api):
    client = fake_api(
        detections=[
            {
                "uid": "a",
                "species_code": "bkcchi",
                "has_media": False,
                "requested": 0,
                "confidence": 0.8,
                "datetime": "x",
            },
            {
                "uid": "b",
                "species_code": "bkcchi",
                "has_media": False,
                "requested": 0,
                "confidence": 0.9,
                "datetime": "x",
            },
            {
                "uid": "c",
                "species_code": "whbnut",
                "has_media": True,
                "requested": 0,
                "confidence": 0.9,
                "datetime": "x",
            },
        ]
    )
    requested = dp.request_audio()
    assert list(requested) == ["bkcchi"]
    assert ("request_media", {"uid": "b"}) in client.calls
    assert all(kw.get("uid") != "c" for name, kw in client.calls if name == "request_media")


def test_activity_anchor_uses_last_active_day(fake_api):
    fake_api(
        time_series={
            "results": [
                {"interval_end": "2026-10-06T00:00:00.000000+0000", "detections_count": 12},
                {"interval_end": "2026-10-07T00:00:00.000000+0000", "detections_count": 0},
            ]
        }
    )
    assert dp.get_activity_anchor() == datetime(2026, 10, 6, tzinfo=UTC)


def test_taxonomy_rename_does_not_shadow_other_species(monkeypatch):
    species = {
        "lesred1": {"sci_name": "Acanthis cabaret", "taxonomy_sci_name": "Acanthis flammea", "frequencies": [0] * 48},
        "comred": {"sci_name": "Acanthis flammea", "frequencies": [0] * 48},
    }
    monkeypatch.setattr(cfg, "SPECIES_DATA", species)
    dp._sci_name_to_code.cache_clear()
    try:
        assert dp.code_from_sci_name("Acanthis flammea") == "comred"
        assert dp.code_from_sci_name("Acanthis cabaret") == "lesred1"
    finally:
        dp._sci_name_to_code.cache_clear()


def test_rejected_detections_are_not_counted(fake_api):
    fake_api(
        detections_count={
            "results": [
                {"scientific_name": CHICKADEE, "recorder_field_id": 1, "confirmed": "UNKNOWN", "detections_count": 10},
                {"scientific_name": CHICKADEE, "recorder_field_id": 1, "confirmed": "NO", "detections_count": 4},
            ]
        }
    )
    assert dp.get_total_detections(min_count=0)["total_detections"] == 10


def test_detections_api_rounds_window_to_hours(fake_api):
    client = fake_api(detections=[])
    dp.get_detections_api({"from_date": "2026-11-01T10:15:03", "to_date": "2026-11-02T10:00:01"})
    dp.get_detections_api({"from_date": "2026-11-01T10:59:59", "to_date": "2026-11-02T10:30:00"})
    calls = [kw for name, kw in client.calls if name == "detections"]
    assert len(calls) == 1  # second request hits the same cache entry
    assert calls[0]["start"].minute == 0 and calls[0]["end"].minute == 0


def test_hourly_sum_window_is_capped(fake_api):
    fake_api(time_series={"results": []})
    with pytest.raises(ValueError, match="too large"):
        dp.get_detections_api({"sum": "hour", "from_date": "2026-01-01", "to_date": "2026-03-01"})
    assert dp.get_detections_api({"sum": "day", "from_date": "2026-01-01", "to_date": "2026-03-01"}) == []
