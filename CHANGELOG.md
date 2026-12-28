# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- Gently modernized the UI: frosted sticky navbar with a pill-shaped donate
  button, gradient hero overlay, larger stat numbers, short accent bars instead of
  vertical divider lines, rounded cards with a soft shadow and hover lift, pill
  buttons and weather chips, borderless tables with a light header, rounded map
  and popups, visible keyboard focus rings and reduced-motion support.
- Aligned the type hierarchy with the Cornell Lab brand guide: light h1/h2 and
  section headings, larger h3/h4, and regular-weight body copy at a more
  readable size (Montserrat and Merriweather stand in for Gibson and Suisse
  Works).
- Header images load much faster on phones and slow connections: each device
  gets a downscaled copy sized for its screen (about 60–110 KB on a phone
  instead of up to 1.2 MB), and the image is preloaded with the page instead of
  after all scripts. Header images now rotate every 10 minutes instead of on
  every page load.
- The total audio counter shows years once a project passes 365 days
  (e.g. "1y 285d 16h"; minutes are dropped at that scale), with localized unit
  letters.

### Fixed

- CSV and JSON detection exports no longer duplicate records at shared weekly
  time-window boundaries.
- Czech letters such as ě, ř, ů, č and ž rendered in a system fallback font
  because the bundled Montserrat and Merriweather files only covered Latin-1.
  Matching latin-ext subsets are now bundled (loaded only when needed), and Noto
  Sans / Noto Serif sit before the generic fallback, per the brand guide's rule
  for non-Latin scripts.
- Total recorded audio was wildly inflated for some projects (AMiC showed
  over 11,000 days instead of about 650). The ecoPi API returns too many
  recorded minutes when the whole project falls into one huge time bucket, so
  the total is now summed from yearly buckets.

## [2.0.0] - Unreleased

### Changed

- Migrated from ecoPi API v0.1 to v0.2. Counts, charts and statistics come from
  the v0.2 aggregation endpoints instead of downloading and counting raw
  detections, which cuts the load on the ecoPi API by orders of magnitude.
- Weekly species frequencies now come from BirdNET Geomodel v4.0 instead of eBird
  (`scripts/update_frequencies.py`); weeks without recordings are shown as "no data".
- Quiet projects and recorders show their last active period; detections marked
  as wrong (`confirmed=NO`) are excluded from counts.
- Detection lists are always requested for a bounded time window with a limit
  and paginated; there is no unbounded fallback any more when a window is empty.
- The public `/api/detections` route is bounded and rate-limited: `limit` defaults to
  100 (max 1000), the time window defaults to the last 24 h (max 31 days, 366 for
  `sum=day|week|month`), times are rounded to the hour, and `sum` is served from
  ecoPi aggregations.
- All ecoPi requests go through one client (`utils/ecopi_api.py`) with timeouts and a
  User-Agent that names the app and a contact address (`ECOPI_API_CONTACT`).
  The optional OWL mirror is supported.
- Results are kept in a shared disk cache (`CACHE_DIR`) used by all gunicorn workers;
  the previous value is served while refreshing or when the API is unavailable; the
  `/cache` warm-up route is lock-protected and rate-limited.
- Production runs with `gunicorn -c gunicorn.conf.py app:server`.
- Gentle layout polish: mobile fixes, empty states, localized number formats,
  accessible labels, chronological date sorting, styled 404 page.

### Security

- `/media` no longer forwards the API token to arbitrary URLs; `/image` only serves
  species images from the species info and `/tile` only plain OpenStreetMap tile
  paths, without following redirects, from a size-bounded cache.

### Fixed

- Locale suffixes (`/de`, `/detections/en`, …) work on every page.
- Footer links keep the current language and anchor.

### Removed

- The unused `detections_table` widget.

### Added

- `scripts/update_species_info.py` refreshes `assets/<project>_species_info.json` from
  the [BirdNET taxonomy service](https://birdnet.cornell.edu/taxonomy), keeping weekly
  frequencies and blacklist flags.
- `scripts/export_detections.py` exports detections with windowed pagination.
- Offline test suite with a mocked ecoPi API.
- Repository scaffolding: `pyproject.toml` (ruff, pytest), pinned `requirements.txt`
  minimums and `requirements-dev.txt`, pre-commit hooks, CI, `.env.example`,
  contributing guide, code of conduct, security policy, `CITATION.cff`, `AGENTS.md`,
  and a restructured README.
