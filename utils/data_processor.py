"""Data layer: turns ecoPi API v0.2 responses into what pages and widgets render.

All API access goes through :mod:`utils.ecopi_api` and is cached with
:func:`utils.cache.cached`. Counts and charts use the aggregation endpoints;
detection lists are small and always time-windowed.
"""

from __future__ import annotations

import logging
import random
import threading
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from functools import lru_cache

import pytz
import requests

import config as cfg
from utils.cache import cached, ran_recently, try_lock, warming
from utils.ecopi_api import EcoPiClient, EcoPiError, parse_dt
from utils.strings import Strings

log = logging.getLogger(__name__)

DETECTION_FIELDS = (
    "uid",
    "species_code",
    "class_label",
    "datetime",
    "confidence",
    "recorder_field_id",
    "has_media",
    "url_download_media",
)
NOT_REJECTED = {"confirmed__in": "UNKNOWN,UNCERTAIN,YES", "marked": "false"}


# --------------------------------------------------------------------- setup
_local = threading.local()


def api() -> EcoPiClient:
    """One client (requests.Session) per thread; the warm-up runs in its own thread."""
    client = getattr(_local, "client", None)
    if client is None:
        if not cfg.ECOPI_API_CONTACT:
            log.warning("ECOPI_API_CONTACT is not set; please add a contact e-mail for the User-Agent")
        client = _local.client = EcoPiClient(
            cfg.API_TOKEN, cfg.PROJECT_NAME, base_url=cfg.ECOPI_API_URL, contact=cfg.ECOPI_API_CONTACT
        )
    return client


def tz():
    return pytz.timezone(cfg.TIMEZONE)


def now_utc() -> datetime:
    return datetime.now(UTC)


def project_start() -> datetime:
    return datetime.strptime(cfg.PROJECT_START_DATE, "%d-%m-%Y").replace(tzinfo=UTC)


def hour_floor(dt: datetime) -> datetime:
    return dt.replace(minute=0, second=0, microsecond=0)


# ------------------------------------------------------------ time and weeks
def get_local_time(time_format="24h"):
    return datetime.now(tz()).strftime("%I:%M %p" if time_format == "12h" else "%H:%M")


def get_current_week(date=None):
    """Week of the year in the 48-week scheme (4 per month: days 1-7, 8-14, 15-21, 22-end)."""
    date = datetime.now(tz()) if date is None else date
    if date.tzinfo is not None:
        date = date.astimezone(tz())
    return (date.month - 1) * 4 + min(3, (date.day - 1) // 7) + 1


get_week_from_date = get_current_week


def format_local(dt: datetime, time_format=None) -> str:
    time_format = time_format or cfg.TIME_FORMAT
    local = dt.astimezone(tz())
    if time_format == "12h":
        return local.strftime(cfg.DATE_FORMAT + " - %I:%M %p")
    if time_format == "precise":
        return local.strftime("%Y-%m-%d %H:%M:%S.%f")
    return local.strftime(cfg.DATE_FORMAT + " - %H:%M")


def to_local_time(utc_time, time_format="24h"):
    dt = utc_time if isinstance(utc_time, datetime) else parse_dt(utc_time)
    return format_local(dt, time_format)


def date_to_last_seen(date, time_format="24h", locale="en"):
    strings = Strings(locale)
    dt = date if isinstance(date, datetime) else parse_dt(date)
    seconds = max(0, (now_utc() - dt).total_seconds())
    prefix, postfix = strings.get("dp_time_delta_ago_prefix"), strings.get("dp_time_delta_ago_postfix")
    if seconds < 3600:
        value, unit = max(1, int(seconds // 60)), strings.get("dp_time_delta_min")
    elif seconds < 48 * 3600:
        value = int(seconds // 3600)
        unit = strings.get("dp_time_delta_hr" if value == 1 else "dp_time_delta_hrs")
    else:
        value = int(seconds // 86400)
        unit = strings.get("dp_time_delta_day" if value == 1 else "dp_time_delta_days")
    return f"{prefix} {value} {unit} {postfix}".strip()


# ------------------------------------------------------------------ species
@lru_cache(maxsize=1)
def _sci_name_to_code() -> dict[str, str]:
    mapping = {}
    for code, data in cfg.SPECIES_DATA.items():
        mapping.setdefault(data["sci_name"], code)
    for code, data in cfg.SPECIES_DATA.items():  # renames must not shadow another species' model name
        if data.get("taxonomy_sci_name"):
            mapping.setdefault(data["taxonomy_sci_name"], code)
    return mapping


def code_from_sci_name(sci_name: str | None) -> str | None:
    return _sci_name_to_code().get(sci_name or "")


def resolve_species_code(row: dict) -> str | None:
    code = row.get("species_code")
    if code in cfg.SPECIES_DATA:
        return code
    label = row.get("class_label") or ""
    return code_from_sci_name(label.split("_")[0]) if label else None


def is_in_species_data(species_code):
    return species_code in cfg.SPECIES_DATA


def is_blacklisted(species_code):
    return species_code not in cfg.SPECIES_DATA or cfg.SPECIES_DATA[species_code].get("blacklisted", False)


def get_species_frequency(species, week=None):
    week = week or get_current_week()
    try:
        return cfg.SPECIES_DATA[species]["frequencies"][week - 1]
    except (KeyError, IndexError):
        return 10


def get_confidence_score(species, confidence, week):
    """Blend model confidence (0-100) with the expected occurrence (geomodel score x100) for that week."""
    freq = get_species_frequency(species, week)
    if freq >= 10 or species.startswith("t-"):
        score = confidence
    elif freq > 0:
        score = confidence * 0.75 + freq * 0.25
    else:
        score = confidence * 0.5 + freq * 0.5
    return min(99, max(1, int(score)))


def get_species_data(species, locale):
    if species not in cfg.SPECIES_DATA:
        return {}
    info = cfg.SPECIES_DATA[species]
    locale = (locale or "en").lower()
    image = info.get("image", {})
    src = image.get("src", "")
    remote = "birds.cornell.edu" in src
    code = info.get("new_ebird_code", species)
    ml_id = image.get("ml_asset_id") or ""
    return {
        "common_name": info.get(f"common_name_{locale}") or info["common_name"],
        "scientific_name": info["sci_name"],
        "ebird_url": (
            "https://search.macaulaylibrary.org/catalog?taxonCode=" + code
            if code.startswith("t-")
            else cfg.LEARN_MORE_BASE_URL + code
        ),
        "thumbnail_url": f"{src}/160" if remote else cfg.SITE_ROOT + src,
        "image_url": f"{cfg.SITE_ROOT}/image?url={src}/320" if remote else cfg.SITE_ROOT + src,
        "image_url_highres": f"{cfg.SITE_ROOT}/image?url={src}/900" if remote else cfg.SITE_ROOT + src,
        "image_author": image.get("author", ""),
        "ml_asset_id": f" | Macaulay Library ML{ml_id}" if ml_id else "",
        "frequency": get_species_frequency(species) / 100,
        "species_code": species,
    }


def get_share_data(data, locale):
    strings = Strings(locale, project=cfg.PROJECT_ID)
    stamp = data["datetime"].split(": ")[-1]
    for old, new in ((" - ", "_"), (" ", "_"), (":", "-"), (".", "-"), ("/", "-")):
        stamp = stamp.replace(old, new)
    name = data["common_name"].replace(" ", "_").lower()
    return {
        "title": strings.get("misc_share_title"),
        "url": data["url_media"],
        "text": (
            f"{strings.get('project_main_title')} \n\n {data['common_name']} ({data['scientific_name']}) "
            f"\n\n📅 {data['datetime']} \n📍{data['recorder_field_id']} \n\n🎧 {strings.get('misc_share_listen')}: "
        ),
        "files": [data["url_media"]],
        "filename": f"{cfg.PROJECT_ACRONYM.lower()}_{name}_{stamp.lower()}.mp3",
    }


def format_number(n, locale="en"):
    """Thousands separator per locale: 1,234 (en) / 1.234 (de, es, it) / 1 234 (fr, cs)."""
    text = f"{int(n):,}"
    if locale in ("de", "es", "it"):
        return text.replace(",", ".")
    if locale in ("fr", "cs"):
        return text.replace(",", "\u202f")
    return text


def format_duration(seconds, locale="en"):
    """Compact duration: "2y 45d 6h" from one year on, else "45d 6h 12m" (365-day years)."""
    strings = Strings(locale)
    years, rest = divmod(max(0, int(seconds)), 365 * 86400)
    days, rest = divmod(rest, 86400)
    hours, minutes = rest // 3600, rest % 3600 // 60
    parts = (
        [(years, "year"), (days, "day"), (hours, "hour")]
        if years
        else [(days, "day"), (hours, "hour"), (minutes, "min")]
    )
    return " ".join(f"{value}{strings.get('dp_duration_' + unit)}" for value, unit in parts)


def format_decimal(x, locale="en", digits=1):
    """Decimal comma for de/es/it/fr/cs; non-numbers (e.g. "N/A") are passed through."""
    if not isinstance(x, int | float):
        return x
    text = f"{x:.{digits}f}"
    return text.replace(".", ",") if locale in ("de", "es", "it", "fr", "cs") else text


def get_battery_status(voltage):
    voltage = 9 if voltage is None else min(12, max(9, voltage))
    level = max(10, int((voltage - 9) / 3 * 100) // 10 * 10)
    return str(level) if level > 10 else "< 10"


# ----------------------------------------------------------- cached fetches
@cached(ttl=30 * 60)
def _last_active_day_end(recorder_id=None) -> datetime | None:
    series = api().time_series(
        start=hour_floor(now_utc()) - timedelta(days=400), recorder_field_id=recorder_id, interval_unit="day"
    )
    active = [r for r in series.get("results", []) if r.get("detections_count")]
    return parse_dt(active[-1]["interval_end"]) if active else None


def get_activity_anchor(recorder_id=None) -> datetime:
    """End of the most recent period with detections (``now`` while a project/recorder is active).

    Lets "recent" windows show the last active days of an idle project (e.g. off-season)
    instead of nothing, without ever falling back to unbounded queries.
    """
    last = _last_active_day_end(recorder_id)
    return min(now_utc(), last) if last else now_utc()


def _window(hours: float, recorder_id=None) -> tuple[datetime, datetime]:
    end = hour_floor(get_activity_anchor(recorder_id)) + timedelta(hours=1)
    return end - timedelta(hours=hours), end


@cached(ttl=15 * 60)
def _species_recorder_counts(days: float, min_conf: float) -> list[tuple[str, int, int]]:
    """(species_code, recorder_field_id, count) since ``days`` ago (-1 = project start)."""
    start = project_start() if days < 0 else hour_floor(now_utc()) - timedelta(hours=days * 24)
    data = api().detections_count(
        start=start,
        group_by=("scientific_name", "recorder_field_id", "confirmed"),
        min_confidence=min_conf,
        min_detections_count=1,
    )
    rows = []
    for r in data.get("results", []):
        code = code_from_sci_name(r.get("scientific_name"))
        if code and r.get("confirmed") != "NO":
            rows.append((code, r.get("recorder_field_id"), r["detections_count"]))
    return rows


@cached(ttl=15 * 60)
def _hourly_counts(hours: int, min_conf: float, recorder_id=None, species_code=None) -> dict[str, list[int]]:
    """Detections per local hour of day (24 bins) per species in the recent window."""
    start, end = _window(hours, recorder_id)
    sci_name = cfg.SPECIES_DATA[species_code]["sci_name"] if species_code in cfg.SPECIES_DATA else None
    data = api().time_series(
        start=start,
        end=end,
        recorder_field_id=recorder_id,
        interval_unit="hour",
        group_by=("scientific_name", "confirmed"),
        min_confidence=min_conf,
        scientific_name=sci_name,
        time_zone=cfg.TIMEZONE,
        min_detections_count=1,
    )
    counts: dict[str, list[int]] = {}
    for r in data.get("results", []):
        code = code_from_sci_name(r.get("scientific_name"))
        if code and r.get("detections_count") and r.get("confirmed") != "NO":
            hour = int(r["interval_start"][11:13])  # local time, as requested via time_zone
            counts.setdefault(code, [0] * 24)[hour] += r["detections_count"]
    return counts


@cached(ttl=6 * 3600)
def _daily_series(min_conf: float, species_code=None, recorder_id=None, day: str = "") -> list[tuple[str, int, float]]:
    """(local date, detections, recorded minutes) per day over the year up to ``day`` (local, ISO)."""
    end = tz().localize(datetime.fromisoformat(day))
    sci_name = cfg.SPECIES_DATA[species_code]["sci_name"] if species_code in cfg.SPECIES_DATA else None
    data = api().time_series(
        start=end - timedelta(days=364),
        end=end + timedelta(days=1),
        recorder_field_id=recorder_id,
        interval_unit="day",
        min_confidence=min_conf,
        scientific_name=sci_name,
        time_zone=cfg.TIMEZONE,
    )
    return [
        (r["interval_start"][:10], r.get("detections_count", 0), r.get("sum_recorded_minutes") or 0.0)
        for r in data.get("results", [])
    ]


@cached(ttl=10 * 60)
def _recent_media_detections(hours: int, min_conf: float, species_code=None, recorder_id=None, limit=500):
    """Detections with audio in the recent window, newest first, normalized (no locale)."""
    start, end = _window(hours, recorder_id)
    filters = {"confidence__gte": min_conf, "has_media": "true", **NOT_REJECTED}
    if species_code:
        filters["species_code"] = species_code
    if recorder_id is not None:
        filters["recorder_field_id"] = recorder_id
    rows = api().detections(start, end, only=DETECTION_FIELDS, limit=limit, **filters)
    detections = []
    for row in rows:
        code = resolve_species_code(row)
        if not code or is_blacklisted(code):
            continue
        dt = parse_dt(row["datetime"])
        if dt < project_start():
            continue
        detections.append(
            {
                "uid": row.get("uid"),
                "species_code": code,
                "datetime_utc": dt.isoformat(),
                "datetime": format_local(dt),
                "url_media": row.get("url_download_media"),
                "has_audio": True,
                "confidence_raw": row.get("confidence", 0),
                "score": get_confidence_score(code, row.get("confidence", 0) * 100, get_week_from_date(dt)),
                "recorder_field_id": row.get("recorder_field_id"),
            }
        )
    return detections


@cached(ttl=5 * 60)
def _recorder_state_raw(recorder_id) -> dict | None:
    return api().latest_recorder_state(recorder_id, since=now_utc() - timedelta(days=90))


@cached(ttl=30 * 60)
def _last_detection(species_code: str, min_conf: float) -> str | None:
    end = now_utc()
    rows = api().detections(
        end - timedelta(days=365),
        end,
        only=("datetime",),
        limit=1,
        species_code=species_code,
        confidence__gte=min_conf,
        **NOT_REJECTED,
    )
    return rows[0]["datetime"] if rows else None


@cached(ttl=60 * 60)
def _total_recorded_minutes() -> float:
    # Yearly buckets: one bucket spanning the whole project inflates the minutes (API bug, ~18x for amic).
    data = api().time_series(start=project_start(), interval_unit="year")
    return sum(row.get("sum_recorded_minutes") or 0.0 for row in data.get("results", []))


@cached(ttl=25 * 60)
def _weather_raw():
    resp = requests.get(
        "https://api.openweathermap.org/data/2.5/weather",
        params={"lat": cfg.DEPLOYMENT_LAT, "lon": cfg.DEPLOYMENT_LON, "appid": cfg.OWM_API_KEY, "units": "metric"},
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()


def _safe(fn, default, *args, **kwargs):
    """Call a cached fetch; log and return ``default`` if the API is unavailable."""
    try:
        return fn(*args, **kwargs)
    except (EcoPiError, requests.RequestException, KeyError, ValueError, TypeError) as e:
        log.warning("%s failed: %s", getattr(fn, "__name__", fn), e)
        return default


# ------------------------------------------------------- page-facing helpers
def get_weather_data():
    try:
        r = _weather_raw()
        return {
            "temperature": round(r["main"]["temp"], 1),
            "weather": r["weather"][0]["main"],
            "wind_speed": r["wind"]["speed"],
            "humidity": r["main"]["humidity"],
            "pressure": r["main"]["pressure"],
        }
    except Exception as e:  # weather is decoration; never break the page
        log.info("weather unavailable: %s", e)
        return dict.fromkeys(("temperature", "weather", "wind_speed", "humidity", "pressure"), "N/A")


def ping():
    return _safe(get_activity_anchor, None) is not None


def get_recorder_state(recorder_id, locale):
    strings = Strings(locale)
    offline = f"{strings.get('dp_recorder_status_error')} | {strings.get('dp_recorder_status_offline')}"
    state = _safe(_recorder_state_raw, None, int(recorder_id))
    if not state:
        return {
            "current_status": offline,
            "status_color": "#DAD5BC",
            "last_update": "N/A",
            "battery": "N/A",
            "cpu_temp": "N/A",
            "is_ok": False,
        }
    last = parse_dt(state["datetime"])
    age = (now_utc() - last).total_seconds()
    is_ok = age < 24 * 3600
    if not is_ok:
        status, color = offline, "#DAD5BC"  # gray
    elif age < 15 * 60 and (state.get("task") or "").lower() != "finished":
        status, color = f"Ok | {strings.get('dp_recorder_status_listening')}", "#36824b"  # green
    else:
        status, color = f"Ok | {strings.get('dp_recorder_status_sleeping')}", "#69A0C2"  # blue
    return {
        "current_status": status,
        "status_color": color,
        "last_update": date_to_last_seen(last, locale=locale),
        "battery": get_battery_status(state.get("voltage")),
        "cpu_temp": state.get("cpu_temp", "N/A"),
        "is_ok": is_ok,
    }


def get_total_audio_duration():
    """Total recorded audio since project start, in seconds."""
    return max(0, int(_safe(_total_recorded_minutes, 0.0) * 60))


def get_total_detections(min_conf=0.5, species_list=(), recorder_list=(), days=-1, min_count=3):
    rows = _safe(_species_recorder_counts, [], days, min_conf)
    detections: dict[str, dict] = {}
    for code, recorder_id, count in rows:
        if recorder_list and recorder_id not in recorder_list:
            continue
        if species_list and code not in species_list:
            continue
        entry = detections.setdefault(code, {"total_count": 0, "recorders": {}})
        entry["total_count"] += count
        entry["recorders"][recorder_id] = entry["recorders"].get(recorder_id, 0) + count

    detections = {
        k: v
        for k, v in sorted(detections.items(), key=lambda kv: kv[1]["total_count"], reverse=True)
        if not is_blacklisted(k) and v["total_count"] >= min_count and not (days == 1 and get_species_frequency(k) <= 0)
    }
    return {"total_detections": sum(v["total_count"] for v in detections.values()), "species_counts": detections}


def get_weekly_detections(min_conf=0.75, species_code=None, recorder_id=None, min_count=5, locale="en"):
    """Detections per week (48 bins) over the past year; -1 marks weeks without recordings."""
    assert species_code or recorder_id, "Either species_code or recorder_id must be set."
    today = datetime.now(tz()).date().isoformat()
    days = _safe(_daily_series, [], min_conf, species_code=species_code, recorder_id=recorder_id, day=today)
    weekly = [0] * 48
    minutes = [0.0] * 48
    for date, count, recorded in days:
        week = get_week_from_date(datetime.strptime(date, "%Y-%m-%d")) - 1
        weekly[week] += count
        minutes[week] += recorded
    if days:
        weekly = [w if m > 0 or w > 0 else -1 for w, m in zip(weekly, minutes, strict=True)]

    frequencies = [0.0] * 48
    if species_code in cfg.SPECIES_DATA:
        freq = [max(f, 0.0001) for f in cfg.SPECIES_DATA[species_code]["frequencies"]]
        top = max(freq)
        frequencies = [f / top for f in freq] if top > 0.0001 else freq
    return {"detections": weekly, "frequencies": frequencies, "current_week": get_current_week()}


def get_last_n_detections(n=8, min_conf=0.5, hours=24, limit=500, min_count=5, locale="en"):
    """One good recent detection (with audio) per species, for the "recent detections" cards."""
    detections = defaultdict(list)
    for window in dict.fromkeys((hours, max(hours, 7 * 24), max(hours, 30 * 24))):  # widen if quiet
        for item in _safe(_recent_media_detections, [], window, min_conf, limit=limit):
            if item["score"] >= 33:
                detections[item["species_code"]].append(item)
        if any(len(v) >= min_count for v in detections.values()):
            break
        detections.clear()

    rng = random.Random(hour_floor(now_utc()).isoformat())  # stable within the hour
    last_n = {}
    for species, items in detections.items():
        if len(items) < min_count:
            continue
        top = sorted(items, key=lambda x: x["score"], reverse=True)[:10]
        last_n[species] = dict(rng.choice(top))

    last_n = dict(sorted(last_n.items(), key=lambda kv: kv[1]["score"], reverse=True)[:n])
    for species, item in last_n.items():
        item["confidence"] = item["score"]
        item.update(get_species_data(species, locale))
    return last_n


def get_last_detection_datetime(species_code, min_conf=0.5, locale="en"):
    last = _safe(_last_detection, None, species_code, min_conf)
    return date_to_last_seen(last, locale=locale) if last else "N/A"


def get_most_active_species(n=10, min_conf=0.5, hours=24, species_list=(), min_count=5, recorder_list=(), locale="en"):
    """Species with the most detections in the recent window, with 24 hourly bins (local time)."""
    species_code = species_list[0] if len(species_list) == 1 else None
    recorder_id = recorder_list[0] if len(recorder_list) == 1 else None
    counts = {}
    for window in dict.fromkeys((int(hours), max(int(hours), 30 * 24))):  # widen if a recorder was quiet
        counts = _safe(_hourly_counts, {}, window, min_conf, recorder_id=recorder_id, species_code=species_code)
        if counts or recorder_id is None:
            break

    detections = {
        code: {"detections": list(hourly)}
        for code, hourly in counts.items()
        if not is_blacklisted(code) and (not species_list or code in species_list) and sum(hourly) > 0
    }
    if any(sum(v["detections"]) >= min_count for v in detections.values()):
        detections = {k: v for k, v in detections.items() if sum(v["detections"]) >= min_count}
    ranked = sorted(detections.items(), key=lambda kv: sum(kv[1]["detections"]), reverse=True)[:n]
    result = {}
    for code, entry in ranked:
        entry.update(get_species_data(code, locale))
        entry["total_detections"] = sum(entry["detections"])
        result[code] = entry
    return result


def get_species_stats(species_code=None, recorder_id=None, min_conf=0.5, hours=168, limit=200, max_results=50):
    """Recent detections with audio for detection tables (max 4 per species / 5 per recorder)."""
    items = []
    for window in dict.fromkeys((int(hours), max(int(hours), 30 * 24))):  # widen if there is no audio yet
        items = _safe(_recent_media_detections, [], window, min_conf, species_code, recorder_id, min(limit, 500))
        if items:
            break
    per_group = defaultdict(int)
    result = []
    for item in items:
        score = item["score"] / 10.0
        if score < 4:
            continue
        if recorder_id is not None:
            group, cap = item["species_code"], 4
        elif species_code is not None:
            group, cap = item["recorder_field_id"], 5
        else:
            group, cap = None, max_results
        if per_group[group] >= cap:
            continue
        per_group[group] += 1
        result.append({**item, "confidence": score})
        if len(result) >= max_results:
            break
    return result


# --------------------------------------------------------------- public API
def get_species_data_api(params):
    species = params.get("species") or ",".join(s for s in cfg.SPECIES_DATA if not is_blacklisted(s))
    locale = params.get("locale", "en")
    data = {}
    for code in (c.strip() for c in species.split(",")):
        if code in cfg.SPECIES_DATA:
            data[code] = get_species_data(code, locale)
            data[code]["blacklisted"] = is_blacklisted(code)
            data[code]["frequency"] = cfg.SPECIES_DATA[code]["frequencies"]
    return data


def get_recorders_data_api(params):
    ids = params.get("recorder_id")
    recorders = list(cfg.RECORDERS) if not ids else [int(i) for i in ids.split(",") if i.strip().isdigit()]
    strings = Strings(params.get("locale", "en"), project=cfg.PROJECT_ID)
    return {
        r: {
            "id": r,
            "habitat": strings.get(cfg.RECORDERS[r]["habitat"]),
            "lat": cfg.RECORDERS[r]["lat"],
            "lon": cfg.RECORDERS[r]["lon"],
            "img_url": f"{cfg.SITE_ROOT}/assets/recorder_img/{cfg.RECORDERS[r]['img']}",
        }
        for r in recorders
        if r in cfg.RECORDERS
    }


API_MAX_LIMIT = 1000
API_MAX_WINDOW_DAYS = 31
API_MAX_SUM_WINDOW_DAYS = 366
API_MAX_HOURLY_SUM_WINDOW_DAYS = 31
API_CACHE_KEEP = 3600  # public API results are not kept as long-term fallbacks


def _parse_date(value: str | None, default: datetime) -> datetime:
    if not value:
        return default
    dt = datetime.fromisoformat(value)
    return tz().localize(dt) if dt.tzinfo is None else dt


def get_detections_api(params):
    """Bounded public detections endpoint (see /api/help). Raises ValueError for bad parameters."""
    now = hour_floor(now_utc()) + timedelta(hours=1)
    # Round to whole hours: keeps cache keys stable and stops cache-busting with odd timestamps.
    start = hour_floor(_parse_date(params.get("from_date"), now - timedelta(hours=25)).astimezone(UTC))
    end = _parse_date(params.get("to_date"), now).astimezone(UTC)
    end = end if end == hour_floor(end) else hour_floor(end) + timedelta(hours=1)
    interval = params.get("sum")
    max_days = API_MAX_WINDOW_DAYS
    if interval:
        max_days = API_MAX_HOURLY_SUM_WINDOW_DAYS if interval == "hour" else API_MAX_SUM_WINDOW_DAYS
    if end <= start:
        raise ValueError("to_date must be after from_date")
    if end - start > timedelta(days=max_days):
        raise ValueError(f"time window too large (max {max_days} days)")

    species = tuple(c.strip() for c in (params.get("species") or "").split(",") if c.strip())
    recorders = tuple(int(r) for r in (params.get("recorder_id") or "").split(",") if r.strip().isdigit())
    min_conf = round(min(1.0, max(0.0, float(params.get("min_conf", 0.5)))), 2)
    if interval:
        if interval not in ("hour", "day", "week", "month"):
            raise ValueError("Unsupported interval. Supported intervals: hour, day, week, month")
        sci_names = tuple(cfg.SPECIES_DATA[s]["sci_name"] for s in species if s in cfg.SPECIES_DATA)
        if species and not sci_names:
            return []
        return _api_sum(interval, start.isoformat(), end.isoformat(), sci_names, recorders, min_conf)

    limit = max(1, min(int(params.get("limit") or 100), API_MAX_LIMIT))
    has_media = (params.get("has_media") or "").lower()
    has_media = has_media if has_media in ("true", "false") else None
    return _api_detections(start.isoformat(), end.isoformat(), species, recorders, min_conf, limit, has_media)


@cached(ttl=5 * 60, stale_keep=API_CACHE_KEEP)
def _api_detections(start, end, species, recorders, min_conf, limit, has_media):
    filters = {"confidence__gte": min_conf, **NOT_REJECTED}
    if species:
        filters["species_code__in"] = ",".join(species)
    if recorders:
        filters["recorder_field_id__in"] = ",".join(map(str, recorders))
    if has_media:
        filters["has_media"] = has_media
    rows = api().detections(
        datetime.fromisoformat(start),
        datetime.fromisoformat(end),
        only=(*DETECTION_FIELDS, "datetime_recording", "start", "end"),
        limit=limit,
        **filters,
    )
    result = []
    for row in rows:
        code = resolve_species_code(row)
        if not code or is_blacklisted(code):
            continue
        dt = parse_dt(row["datetime"])
        score = get_confidence_score(code, row["confidence"] * 100, get_week_from_date(dt)) / 10.0
        if score < 4:
            continue
        result.append(
            {
                "uid": row["uid"],
                "species_code": code,
                "datetime": format_local(dt, "24h"),
                "datetime_recording": format_local(parse_dt(row["datetime_recording"]), "24h"),
                "recorder_field_id": row["recorder_field_id"],
                "confidence": round(row["confidence"], 2),
                "score": score,
                "start": row.get("start"),
                "end": row.get("end"),
                "has_media": row.get("has_media"),
                "url_media": row.get("url_download_media"),
            }
        )
    return result


@cached(ttl=10 * 60, stale_keep=API_CACHE_KEEP)
def _api_sum(interval, start, end, sci_names, recorders, min_conf):
    group_by = ("recorder_field_id",) if recorders else ()
    data = api().time_series(
        start=datetime.fromisoformat(start),
        end=datetime.fromisoformat(end),
        interval_unit=interval,
        group_by=group_by,
        min_confidence=min_conf,
        scientific_name__in=sci_names or None,
        time_zone=cfg.TIMEZONE,
        min_detections_count=1 if group_by else None,
    )
    buckets: dict[str, int] = defaultdict(int)
    for r in data.get("results", []):
        if recorders and r.get("recorder_field_id") not in recorders:
            continue
        local = r["interval_start"]
        if interval == "hour":
            key = local[11:13]  # hour of day, summed over the window
        elif interval == "day":
            key = local[:10]
        elif interval == "week":
            y, w, _ = datetime.fromisoformat(local[:10]).isocalendar()
            key = f"{y}-W{w:02d}"
        else:
            key = local[:7]
        buckets[key] += r.get("detections_count", 0)
    label = "hour" if interval == "hour" else "interval"
    return [{label: k, "count": v} for k, v in sorted(buckets.items()) if v > 0]


# ------------------------------------------------------- audio + warm cache
def request_audio(min_det=1, num_requests=1, min_conf=0.75, hours=1, limit=1000):
    """Ask recorders to upload audio for species detected recently that have no audio yet."""
    if api().is_owl:
        return {}
    end = hour_floor(now_utc()) + timedelta(hours=1)
    rows = api().detections(
        end - timedelta(hours=hours + 1),
        end,
        only=("uid", "species_code", "class_label", "has_media", "requested", "confidence", "datetime"),
        limit=limit,
        confidence__gte=min_conf,
    )
    by_species = defaultdict(list)
    for row in rows:
        code = resolve_species_code(row)
        if code and not is_blacklisted(code):
            by_species[code].append(row)

    requested = {}
    for species, items in by_species.items():
        if len(items) < min_det or any(i.get("has_media") or i.get("requested") for i in items):
            continue
        for item in sorted(items, key=lambda x: x["confidence"], reverse=True)[:num_requests]:
            try:
                api().request_media(item["uid"])
            except EcoPiError as e:
                log.warning("audio request for %s failed: %s", item["uid"], e)
                continue
            requested.setdefault(species, []).append((item["uid"], item["datetime"], item["confidence"]))
    return requested


def warm_cache() -> dict:
    """Refresh everything the main pages need. Safe to call often: one run at a time, max every 4 min."""
    if ran_recently("warm_cache", 4 * 60):
        return {"status": "skipped", "reason": "ran recently"}
    with try_lock("warm_cache", expire=6 * 60) as acquired:
        if not acquired:
            return {"status": "skipped", "reason": "already running"}
        result = {}
        steps = [
            ("anchor", _last_active_day_end),
            ("total_detections", lambda: _species_recorder_counts(-1, 0.5)),
            ("detections_24h", lambda: _species_recorder_counts(1, 0.5)),
            ("detections_90d", lambda: _species_recorder_counts(90, 0.5)),
            ("audio_duration", _total_recorded_minutes),
            ("most_active_species", lambda: _hourly_counts(168, 0.5)),
            ("recent_detections", lambda: _recent_media_detections(168, 0.5, limit=500)),
        ]
        for rid in cfg.RECORDERS:
            steps += [
                (f"recorder_{rid}_state", lambda rid=rid: _recorder_state_raw(rid)),
                (f"recorder_{rid}_anchor", lambda rid=rid: _last_active_day_end(rid)),
                (f"recorder_{rid}_active", lambda rid=rid: _hourly_counts(168, 0.5, recorder_id=rid)),
                (f"recorder_{rid}_detections", lambda rid=rid: _recent_media_detections(168, 0.5, None, rid, 200)),
            ]
        with warming():
            for name, step in steps:
                try:
                    step()
                    result[name] = "ok"
                except Exception as e:
                    log.warning("warm %s failed: %s", name, e)
                    result[name] = f"error: {e}"
        try:
            result["requested_audio"] = request_audio()
        except Exception as e:
            result["requested_audio"] = f"error: {e}"
        return {"status": "done", **result}
