from datetime import UTC, datetime, timedelta

import pytest

from utils.ecopi_api import MAX_LIMIT, MAX_PAGES, EcoPiClient, EcoPiError, iso, parse_dt


class FakeResponse:
    def __init__(self, status=200, payload=None):
        self.status_code = status
        self._payload = payload
        self.ok = 200 <= status < 300
        self.text = str(payload)

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []
        self.headers = {}

    def request(self, method, url, params=None, json=None, timeout=None):
        self.requests.append({"method": method, "url": url, "params": dict(params or {}), "json": json})
        return self.responses.pop(0)


def make_client(responses, base_url="https://api.ecopi.de/api/v0.2/"):
    client = EcoPiClient("tok", "099_swamp", base_url=base_url, contact="me@example.org")
    session = FakeSession(responses)
    session.headers = client.session.headers
    client.session = session
    return client, session


START = datetime(2026, 11, 1, tzinfo=UTC)
END = START + timedelta(days=7)


def test_user_agent_and_auth_headers():
    client = EcoPiClient("tok", "p", contact="me@example.org")
    assert client.session.headers["Authorization"] == "Token tok"
    assert "ecopi-rtf" in client.session.headers["User-Agent"]
    assert "me@example.org" in client.session.headers["User-Agent"]


def test_detections_requires_window_and_caps_limit():
    client, session = make_client([FakeResponse(200, [{"uid": "a"}])])
    rows = client.detections(START, END, only=("uid",), limit=10**8)
    assert rows == [{"uid": "a"}]
    params = session.requests[0]["params"]
    assert params["limit"] == MAX_LIMIT
    assert params["datetime__gte"] == "2026-11-01T00:00:00Z"
    assert params["datetime__lte"] == "2026-11-08T00:00:00Z"
    assert params["project_name"] == "099_swamp"
    assert session.requests[0]["url"].endswith("/detections/")


def test_detections_paginates_until_short_page_and_respects_max_pages():
    full = [{"uid": str(i)} for i in range(2)]
    client, session = make_client([FakeResponse(200, full), FakeResponse(200, full), FakeResponse(200, full[:1])])
    rows = client.detections(START, END, only=("uid",), limit=2, max_rows=100)
    assert len(rows) == 5
    assert [r["params"]["offset"] for r in session.requests] == [0, 2, 4]

    client, session = make_client([FakeResponse(200, full)] * (MAX_PAGES + 3))
    client.detections(START, END, only=("uid",), limit=2, max_rows=10**6)
    assert len(session.requests) == MAX_PAGES


def test_no_content_is_empty_list():
    client, _ = make_client([FakeResponse(204)])
    assert client.detections(START, END, only=("uid",)) == []


def test_error_carries_detail():
    client, _ = make_client([FakeResponse(400, {"detail": "unknown parameter foo"})])
    with pytest.raises(EcoPiError, match="unknown parameter foo"):
        client.detections_count(start=START)


def test_aggregation_paths_project_and_owl():
    client, session = make_client([FakeResponse(200, {"results": []})])
    client.time_series(start=START, recorder_field_id=3, group_by=("scientific_name",), has_media=True)
    req = session.requests[0]
    assert req["url"].endswith("/aggregations/projects/099_swamp/recorders/3/time_series")
    assert req["params"]["group_by"] == "scientific_name"
    assert req["params"]["has_media"] == "true"
    assert "limit" not in req["params"]  # aggregations reject limit

    owl, session = make_client([FakeResponse(200, {})], base_url="https://owl.ecopi.de/api/v0.2")
    owl.detections_count(start=START)
    assert session.requests[0]["url"] == "https://owl.ecopi.de/api/v0.2/aggregations/projects/me/detections_count"
    with pytest.raises(EcoPiError):
        owl.request_media("uid")


def test_request_media_patches_requested_flag():
    client, session = make_client([FakeResponse(200, {})])
    client.request_media("abc")
    assert session.requests[0]["method"] == "PATCH"
    assert session.requests[0]["url"].endswith("/detections/abc/")
    assert session.requests[0]["json"] == {"requested": 1}


@pytest.mark.parametrize(
    "value",
    ["2026-12-01T18:17:19.587128+0000", "2026-12-01T18:17:19.587128+00:00", "2026-12-01T18:17:19Z"],
)
def test_parse_dt_formats(value):
    dt = parse_dt(value)
    assert dt.tzinfo is not None
    assert iso(dt) == "2026-12-01T18:17:19Z"
