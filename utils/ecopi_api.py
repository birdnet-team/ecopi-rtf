"""Small client for the ecoPi API v0.2 (https://api.ecopi.de/api/v0.2/docs/).

Also works against OWL (https://owl.ecopi.de/docs), the read-only mirror with
per-project tokens: there the project is addressed as ``me`` and write calls
(requesting audio snippets) are not available.

API usage guidelines followed here:

* counts, species lists and charts come from the aggregation endpoints;
* detection lists always carry a time window and a small ``limit``;
* every request identifies the app and a contact address in the User-Agent.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

import requests

log = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://api.ecopi.de/api/v0.2/"
MAX_LIMIT = 2000  # rows per page; the API caps large pages anyway
MAX_PAGES = 5  # hard stop for paginated reads (=> at most 10k rows)
TIMEOUT = (5, 35)  # (connect, read) seconds; the server gives up after 30 s


class EcoPiError(RuntimeError):
    """Raised for non-successful API responses."""


def iso(dt: datetime) -> str:
    """Timezone-aware ISO 8601 string (UTC if naive)."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_dt(value: str) -> datetime:
    """Parse API datetimes such as ``2026-12-01T18:17:19.587128+0000``."""
    value = value.replace("Z", "+00:00")
    if len(value) > 5 and value[-5] in "+-" and value[-3] != ":":
        value = value[:-2] + ":" + value[-2:]
    dt = datetime.fromisoformat(value)
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


class EcoPiClient:
    def __init__(self, token: str, project_name: str, base_url: str = DEFAULT_BASE_URL, contact: str = ""):
        self.base_url = base_url.rstrip("/") + "/"
        self.project_name = project_name
        self.is_owl = "owl.ecopi.de" in self.base_url
        user_agent = "ecopi-rtf/2.0 (+https://github.com/birdnet-team/ecopi-rtf"
        user_agent += f"; {contact})" if contact else ")"
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Token {token}",
                "User-Agent": user_agent,
                "Accept": "application/json",
            }
        )

    # ------------------------------------------------------------------ http
    def _request(self, method: str, path: str, params: dict | None = None, json: dict | None = None):
        params = {k: v for k, v in (params or {}).items() if v is not None and v != ""}
        url = self.base_url + path.lstrip("/")
        try:
            resp = self.session.request(method, url, params=params, json=json, timeout=TIMEOUT)
        except requests.RequestException as e:
            raise EcoPiError(f"{method} {path}: {e}") from e
        if resp.status_code == 204:  # nothing matched
            return None
        if not resp.ok:
            try:
                detail = resp.json().get("detail")
            except ValueError:
                detail = resp.text[:200]
            raise EcoPiError(f"{method} {path} -> {resp.status_code}: {detail}")
        return resp.json()

    def get(self, path: str, params: dict | None = None):
        return self._request("GET", path, params)

    # ---------------------------------------------------------- aggregations
    def _aggregation_path(self, suffix: str, recorder_field_id: int | None = None) -> str:
        project = "me" if self.is_owl else self.project_name
        path = f"aggregations/projects/{project}/"
        if recorder_field_id is not None:
            path += f"recorders/{recorder_field_id}/"
        return path + suffix

    def detections_count(
        self,
        start: datetime,
        end: datetime | None = None,
        group_by: tuple[str, ...] = (),
        min_confidence: float | None = None,
        min_detections_count: int | None = None,
    ) -> dict:
        """Total detections in a period, optionally grouped (scientific_name, recorder_field_id, ...)."""
        params = {
            "start_datetime": iso(start),
            "end_datetime": iso(end) if end else None,
            "group_by": ",".join(group_by) or None,
            "min_confidence": min_confidence,
            "min_detections_count": min_detections_count,
        }
        return self.get(self._aggregation_path("detections_count"), params) or {}

    def time_series(
        self,
        start: datetime,
        end: datetime | None = None,
        recorder_field_id: int | None = None,
        interval_unit: str = "day",
        interval_size: int = 1,
        group_by: tuple[str, ...] = (),
        min_confidence: float | None = None,
        scientific_name: str | None = None,
        scientific_name__in: tuple[str, ...] | None = None,
        has_media: bool | None = None,
        time_zone: str | None = None,
        min_detections_count: int | None = None,
    ) -> dict:
        """Detection counts and recorded minutes per interval for the project or one recorder."""
        params = {
            "start_datetime": iso(start),
            "end_datetime": iso(end) if end else None,
            "interval_unit": interval_unit,
            "interval_size": interval_size,
            "group_by": ",".join(group_by) or None,
            "min_confidence": min_confidence,
            "scientific_name": scientific_name,
            "scientific_name__in": ",".join(scientific_name__in) if scientific_name__in else None,
            "has_media": None if has_media is None else str(has_media).lower(),
            "time_zone": time_zone,
            "min_detections_count": min_detections_count,
        }
        return self.get(self._aggregation_path("time_series", recorder_field_id), params) or {}

    # ----------------------------------------------------------------- lists
    def _project_filter(self) -> dict:
        return {} if self.is_owl else {"project_name": self.project_name}

    def detections(
        self,
        start: datetime,
        end: datetime,
        only: tuple[str, ...],
        limit: int = 500,
        max_rows: int | None = None,
        order_by: str = "-datetime",
        **filters,
    ) -> list[dict]:
        """Detections inside a time window, paginated with a small page size.

        ``max_rows`` (default: ``limit``) bounds the total; at most MAX_PAGES pages are read.
        """
        limit = max(1, min(int(limit), MAX_LIMIT))
        max_rows = min(max_rows or limit, MAX_LIMIT * MAX_PAGES)
        params = {
            **self._project_filter(),
            **filters,
            "datetime__gte": iso(start),
            "datetime__lte": iso(end),
            "only": ",".join(only),
            "order_by": order_by,
            "limit": min(limit, max_rows),
        }
        rows: list[dict] = []
        for page in range(MAX_PAGES):
            params["offset"] = page * params["limit"]
            batch = self.get("detections/", params) or []
            rows.extend(batch)
            if len(batch) < params["limit"] or len(rows) >= max_rows:
                break
        return rows[:max_rows]

    def latest_recorder_state(self, recorder_field_id: int, since: datetime) -> dict | None:
        params = {
            **self._project_filter(),
            "recorder_field_id": recorder_field_id,
            "datetime__gte": iso(since),
            "order_by": "-datetime",
            "limit": 1,
            "only": "datetime,task,voltage,cpu_temp,recorder_field_id",
        }
        rows = self.get("recorderstates/", params) or []
        return rows[0] if rows else None

    # ----------------------------------------------------------------- write
    def request_media(self, uid: str) -> None:
        """Ask the recorder to upload the audio snippet of a detection."""
        if self.is_owl:
            raise EcoPiError("OWL is read-only; audio requests need api.ecopi.de")
        self._request("PATCH", f"detections/{uid}/", json={"requested": 1})
