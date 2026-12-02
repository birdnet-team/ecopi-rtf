<p align="center">
  <img src="assets/content_img/swamp_github_header.png" alt="ecoPi-RTF header" width="100%">
</p>

<h1 align="center">ecoPi Real-Time Frontend (ecoPi-RTF)</h1>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License: MIT"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.11+-blue.svg" alt="Python 3.11+"></a>
  <a href="https://github.com/birdnet-team/ecopi-rtf/actions/workflows/ci.yml"><img src="https://github.com/birdnet-team/ecopi-rtf/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="https://dash.plotly.com/"><img src="https://img.shields.io/badge/built%20with-Dash-purple.svg" alt="Built with Dash"></a>
  <img src="https://img.shields.io/badge/ecoPi%20API-v0.2-green.svg" alt="ecoPi API v0.2">
</p>

<p align="center">
  A Dash web app to explore what <b>ecoPi</b> real-time audio recorders hear: live detections, species, recording units, and activity over time.<br>
  One code base serves several monitoring projects, each selected by a YAML config.
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#configuration">Configuration</a> ·
  <a href="#deployment">Deployment</a> ·
  <a href="#api">API</a> ·
  <a href="#citation">Citation</a>
</p>

## Contents

- [Overview](#overview)
- [Quick start](#quick-start)
- [Configuration](#configuration): [environment variables](#environment-variables) · [project configs](#project-configs)
- [Deployment](#deployment)
- [API](#api)
- [Maintenance scripts](#maintenance-scripts)
- [Repository layout](#repository-layout)
- [Contributing](#contributing) · [License](#license) · [Citation](#citation) · [Funding](#funding) · [Partners](#partners)

## Overview

ecoPi is a recording device used in various projects to perform acoustic monitoring and study the biodiversity of birds and other wildlife. The device collects audio data in real time, which is then processed using machine learning models (BirdNET) to identify species. ecoPi-RTF lets anyone browse the data collected by ecoPi devices, see which species were detected in the recordings, and learn more about the species present in the monitored areas.

To learn more about the recording units, visit the [OekoFor website](https://www.oekofor.de/de/portfolio/erfassungstechnik/).

We currently support these monitoring projects:

| Project | Location | Website | Config |
|---|---|---|---|
| **SWAMP**: Sapsucker Woods Acoustic Monitoring Project | Sapsucker Woods, Ithaca, NY, USA | [birdnet.cornell.edu/swamp/](https://birdnet.cornell.edu/swamp/) | `configs/swamp_config.yaml` |
| **AMiC**: Acoustic Monitoring in Chemnitz | Chemnitz, Germany | [birdnet.cornell.edu/amic/](https://birdnet.cornell.edu/amic/) | `configs/amic_config.yaml` |

Interested? Want to host your own project? Please don't hesitate to contact us at [ccb-birdnet@cornell.edu](mailto:ccb-birdnet@cornell.edu).

**ecoPi-RTF** is a collaboration between the [K. Lisa Yang Center for Conservation Bioacoustics](https://www.birds.cornell.edu/ccb/) at the [Cornell Lab of Ornithology](https://www.birds.cornell.edu), [Chemnitz University of Technology](https://www.tu-chemnitz.de/index.html.en), and [OekoFor GbR](https://www.oekofor.de/).

**Data source.** All detections come from the [ecoPi API v0.2](https://api.ecopi.de/api/v0.2/). Counts, charts, and statistics use its aggregation endpoints; detection lists are small, time-windowed, paginated queries. Optionally, the read-only [OWL](https://owl.ecopi.de/api/v0.2/) mirror can be used with a per-project token. Results are kept in a disk cache shared by all workers.

## Quick start

Python 3.11 or newer (production runs on 3.12).

```bash
git clone https://github.com/birdnet-team/ecopi-rtf.git
cd ecopi-rtf
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env             # then set API_TOKEN and ECOPI_API_CONTACT
python app.py                    # http://localhost:8050/
```

**Note:** You'll need an ecoPi API token from OekoFor to run the app. Please send an email to [info@oekofor.de](mailto:info@oekofor.de) to request API access. An [OpenWeatherMap](https://openweathermap.org/api) API key (`OWM_API_KEY`) is optional.

Config file, site root (for URL forwarding), and port can also be set on the command line:

```bash
python app.py --config_file configs/amic_config.yaml --site_root /amic --port 8051
```

## Configuration

### Environment variables

Set these in `.env` (see [`.env.example`](.env.example)) or in the environment of the process. Never commit `.env`.

| Variable | Default | Description |
|---|---|---|
| `API_TOKEN` | *(required)* | ecoPi API token |
| `ECOPI_API_URL` | `https://api.ecopi.de/api/v0.2/` | ecoPi API base URL (or the OWL mirror, `https://owl.ecopi.de/api/v0.2/`) |
| `ECOPI_API_CONTACT` | | Contact e-mail sent in the User-Agent so the API operators can reach you, e.g. `you@example.org` |
| `OWM_API_KEY` | | OpenWeatherMap API key (optional) |
| `CONFIG_FILE` | `configs/swamp_config.yaml` | Project config to load |
| `SITE_ROOT` | *(empty)* | URL prefix when served behind a reverse proxy, e.g. `/swamp` |
| `PORT` | `8050` | Port of the dev server and of gunicorn |
| `CACHE_DIR` | `cache` | Shared disk cache directory |
| `WEB_CONCURRENCY` | `4` | Number of gunicorn workers |

### Project configs

Each project is one YAML file in `configs/`: the ecoPi project and recorder group, recorders with their locations and images, map center and time zone, colors, logos, header images, partners, and team. To create a new project, copy `configs/swamp_config.yaml` as a template, add the assets it references (logos, header images, favicon, PWA icons; run `scripts/optimize_images.py` for new header images), and create `assets/<project>_species_info.json` (see [Maintenance scripts](#maintenance-scripts)). User-facing text and its translations live in `assets/strings.yaml`.

## Deployment

In production, ecoPi-RTF runs with [gunicorn](https://gunicorn.org/) using the settings in [`gunicorn.conf.py`](gunicorn.conf.py) (workers from `WEB_CONCURRENCY`, port from `PORT`). Run one instance per project from the root of the repository, each on its own port, e.g.:

```bash
CONFIG_FILE=configs/swamp_config.yaml SITE_ROOT=/swamp PORT=8050 gunicorn -c gunicorn.conf.py app:server
# or: scripts/serve.sh swamp 8050 /swamp
```

`SITE_ROOT` must match the path under which your reverse proxy forwards to the instance.

**Cache warm-up.** Call each instance's `/cache` route every 5 minutes (e.g. from cron) so pages are served from the shared disk cache. The route is lock-protected and rate-limited and only runs bounded aggregation queries:

```bash
*/5 * * * * curl -s -m 30 -o /dev/null http://localhost:8050/cache
```

`/ping` reports whether the ecoPi API is reachable.

## API

Each instance exposes a small read-only JSON API for its project. All routes accept `GET` requests; `/api/help` summarizes the interface and parameters.

| Route | Description |
|---|---|
| `/api/detections` | Detections with optional filters, or counts aggregated over an interval |
| `/api/species` | Species metadata |
| `/api/recorders` | Recorder metadata |
| `/api/help` | Interface and parameter summary |

**`/api/detections`** parameters:

| Parameter | Default | Description |
|---|---|---|
| `species` | all | Comma-separated species codes, e.g. `amecro,blujay` |
| `recorder_id` | all | Comma-separated recorder IDs, e.g. `1,2,3` |
| `min_conf` | `0.5` | Minimum confidence |
| `from_date`, `to_date` | last 24 h | Time window (`YYYY-MM-DD`); at most 31 days |
| `limit` | `100` | Maximum number of records; at most 1000 |
| `has_media` | no filter | Only detections with audio (`true`/`false`) |
| `sum` | off | Counts per species and recorder by `hour`, `day`, `week`, or `month`, served from ecoPi aggregations |

**`/api/species`** takes `species` (comma-separated codes, default all) and `locale` (e.g. `en`, `de`, default `en`). **`/api/recorders`** takes `recorder_id` (default all) and `locale`.

Examples (prefix with the instance's site root, e.g. `https://birdnet.cornell.edu/swamp`):

```text
/api/detections?species=amecro,blujay&recorder_id=1,2&min_conf=0.5&from_date=2025-06-01&to_date=2025-06-07&limit=100&has_media=true
/api/detections?from_date=2025-06-01&to_date=2025-06-30&sum=day
/api/species?species=amecro,blujay&locale=en
/api/recorders?recorder_id=1,2&locale=en
```

For larger exports, use `scripts/export_detections.py` with your own ecoPi token instead.

## Maintenance scripts

```bash
python scripts/update_species_info.py      # refresh assets/<project>_species_info.json
python scripts/export_detections.py --help # export detections with windowed pagination
python scripts/optimize_images.py          # downscaled header images in assets/header_img/responsive
```

Run `optimize_images.py` after adding or replacing a header image (and commit its output); the app serves the downscaled copies via `srcset` and falls back to the original when there are none.

`update_species_info.py` refreshes the species info files from the [BirdNET taxonomy service](https://birdnet.cornell.edu/taxonomy) (names, images, descriptions); weekly frequencies and blacklist flags are preserved.

## Repository layout

```
app.py              Dash app, Flask routes (/api/*, /cache, /ping, proxies), gunicorn entry point (app:server)
config.py           Loads the project config and environment variables
gunicorn.conf.py    Production server settings
pages/              Dash pages (main, dashboard, detections, species, recorder, about, privacy)
widgets/            Reusable page components
utils/              ecoPi API client, data processing, disk cache, plots, strings
assets/             Static files, strings.yaml (translations), species info per project
configs/            One YAML config per project
scripts/            Maintenance scripts (species info, detection export)
tests/              Offline tests with a mocked ecoPi API
```

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). AI-assisted contributions are welcome; keep PRs focused and review every line. Guidance for coding agents is in [AGENTS.md](AGENTS.md). Please report security issues by e-mail as described in [SECURITY.md](SECURITY.md).

## License

- **Source Code**: The source code for this project is licensed under the MIT License — see the [LICENSE](LICENSE) file for details.
- **Models**: The BirdNET models used to produce the detections are licensed under their own terms (e.g., [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) for BirdNET V2.4). Please review and adhere to the license terms provided with each model.

*Please note that all educational and research purposes are considered non-commercial use and it is therefore freely permitted to use BirdNET models in any way.*

## Citation

If you use ecoPi-RTF, please cite the software (see [CITATION.cff](CITATION.cff)). If you use BirdNET for your acoustic analyses and research, please cite:

```bibtex
@article{kahl2021birdnet,
  title={BirdNET: A deep learning solution for avian diversity monitoring},
  author={Kahl, Stefan and Wood, Connor M and Eibl, Maximilian and Klinck, Holger},
  journal={Ecological Informatics},
  volume={61},
  pages={101236},
  year={2021},
  publisher={Elsevier}
}
```

## Funding

Our work in the Cornell K. Lisa Yang Center for Conservation Bioacoustics is made possible by the generosity of K. Lisa Yang to advance innovative conservation technologies to inspire and inform the conservation of wildlife and habitats.

The development of BirdNET is supported by the German Federal Ministry of Research, Technology and Space (FKZ 01|S22072), the German Federal Ministry for the Environment, Climate Action, Nature Conservation and Nuclear Safety (FKZ 67KI31040E), the German Federal Ministry of Economic Affairs and Energy (FKZ 16KN095550), the Deutsche Bundesstiftung Umwelt (project 39263/01) and the European Social Fund.

## Partners

BirdNET is a joint effort of partners from academia and industry.
Without these partnerships, this project would not have been possible.
Thank you!

![Logos of all partners](https://tuc.cloud/index.php/s/KSdWfX5CnSRpRgQ/download/box_logos.png)
