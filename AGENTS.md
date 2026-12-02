# AGENTS.md

Guidance for coding agents working in this repository. It is the single source of
truth for agent instructions; `CLAUDE.md` just points here. It holds only what the
code does not already say.

Personal or machine-specific preferences (which virtualenv, whether an agent may
commit) belong in an untracked `CLAUDE.local.md` / `AGENTS.local.md`, which
`.gitignore` covers.

## Setup

`pip install -r requirements-dev.txt`, then `cp .env.example .env` and set
`API_TOKEN` (see the README for all variables). `python app.py` runs the dev
server on port 8050; `--config_file`, `--site_root` and `--port` override
`CONFIG_FILE`, `SITE_ROOT` and `PORT`.

## Before handing work back

Run `ruff check` and `pytest`. The tests are offline (mocked ecoPi API) and must
stay that way: no test may hit the network. **The ruff version is pinned in four
places** (`pyproject.toml`, `requirements-dev.txt`, `.pre-commit-config.yaml`,
`.github/workflows/ci.yml`); bump all of them together. Do not reformat existing
code with `ruff format` as part of an unrelated change.

## Layout

- `app.py`: Dash app, Flask routes (`/api/*`, `/cache`, `/ping`, proxies), `server`
  for gunicorn. `config.py`: loads the project YAML and environment variables.
- `pages/` (Dash pages), `widgets/` (reusable components), `utils/` (data layer,
  plots, stats, strings), `assets/` (static files, `strings.yaml`, species info),
  `configs/` (one YAML per project), `scripts/` (maintenance CLIs), `tests/`.
- `utils/ecopi_api.py` is the only module that talks to the ecoPi API;
  `utils/data_processor.py` builds page data on top of it; `utils/cache.py` is the
  shared disk cache used by all gunicorn workers.

## Project configs

One code base serves several projects. `CONFIG_FILE` (or `--config_file`) selects
`configs/<project>_config.yaml`, which sets the ecoPi project and recorder group,
recorders, location and time zone, colors, logos, header images, partners and
team. `SPECIES_DATA` points to `assets/<project>_species_info.json` (refreshed by
`scripts/update_species_info.py`; keep its weekly frequencies and blacklist flags).
Code must work for every config: no project-specific branches keyed on
`PROJECT_ID` where a config value would do. User-facing text goes into
`assets/strings.yaml` (all supported locales), not into page code.

## ecoPi API etiquette

The ecoPi API is a shared service; an unbounded query once took it down.

- **Always go through `utils/ecopi_api.py`.** Never call the API with `requests`
  directly; the client sets timeouts and the User-Agent with the contact address.
- **Use aggregations** for counts, charts, statistics and "most active" lists.
- **Never request unbounded detection lists.** Every detection request has a time
  window and a limit ≤ 2000, and longer ranges are paginated. Never retry an empty
  window without a window.
- Cache results (`utils/cache.py`) instead of re-querying per request or per worker.
- The public `/api/*` routes and `/cache` must stay bounded (limits, windows,
  lock, rate limit).

## Secrets

Never commit `.env`, tokens or API keys, and never log or forward `API_TOKEN` (the
`/media` proxy must not send it to arbitrary hosts). Keep `.env.example` current
when adding a variable.

## Deployment

Deployments are done by a human. Never run experiments against a live instance;
use a separate checkout or worktree and your own port.

## Conventions

- American English in code, comments and docs.
- User-facing changes get a `CHANGELOG.md` entry under `[Unreleased]` (Keep a
  Changelog).
- Comments: short and current-state only (a constraint, a non-obvious why); no
  history.
