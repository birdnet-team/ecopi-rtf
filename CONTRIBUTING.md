# Contributing to ecoPi-RTF

Thank you for your interest in contributing! ecoPi-RTF is the web frontend for ecoPi real-time acoustic recorders: one code base that serves several monitoring projects (SWAMP, AMiC), each selected by a YAML config. Keep contributions small and focused. Changes to the BirdNET models belong in the [birdnet](https://github.com/birdnet-team/birdnet) package, and changes to the recorders or the ecoPi API go to [OekoFor](https://www.oekofor.de/).

## Code of Conduct

This project adheres to the [Contributor Covenant Code of Conduct](CODE_OF_CONDUCT.md). By participating, you are expected to uphold this code. Please report unacceptable behavior to <ccb-birdnet@cornell.edu>.

## How to Contribute

### Reporting Bugs

- Use a clear and descriptive title.
- Say which project (SWAMP, AMiC) and which page or URL is affected.
- Describe the exact steps to reproduce the problem.
- Include your browser and device, or for local runs the Python version, OS, and config file.
- Attach error tracebacks and screenshots where they help.

Security issues go by e-mail, not to the issue tracker; see [SECURITY.md](SECURITY.md).

### Pull Requests

1. Fork the repo and create a branch from `main`.
2. Keep changes small and in the style of the surrounding code; preserve the look and feel of the pages.
3. Run `ruff check .` and `pytest`, and check the affected pages with `python app.py`.
4. Keep commits small and focused; write clear commit messages.
5. Open a pull request with a description of what changed and why.

### Using the ecoPi API

The ecoPi API is a shared service run by OekoFor. Please be gentle with it:

- Go through `utils/ecopi_api.py`; do not call the API with `requests` directly.
- Use the aggregation endpoints for counts, charts, and statistics.
- Never request unbounded detection lists: always set a time window and a limit, and paginate.
- Set `ECOPI_API_CONTACT` to your own e-mail address so the API operators can reach you.

### AI-Assisted Contributions

We welcome contributions that use AI coding assistants, but please keep PRs **focused on a single, isolated change**. In particular:

- **Do not** submit PRs that bundle AI-generated reformatting, renaming, or stylistic changes alongside functional work.
- **Do** verify that AI-generated code is correct and that you understand what it does.
- **Do** mention in the PR description if AI tools were used.

Guidance for coding agents is in [AGENTS.md](AGENTS.md).

## Development Setup

```bash
git clone https://github.com/birdnet-team/ecopi-rtf.git
cd ecopi-rtf
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
pre-commit install
cp .env.example .env    # then add your API_TOKEN and contact address
```

Run the app, the linter, and the tests:

```bash
python app.py                                     # http://localhost:8050/
python app.py --config_file configs/amic_config.yaml
ruff check .
pytest
```

The tests are offline and mock the ecoPi API, so they need no token or network access.

**Never commit `.env`** or any other file with tokens or API keys. `.gitignore` covers `.env`, `cache/`, and `export/`.

## Style Guide

- Use American English in code, comments, docs, and commit messages.
- Follow [PEP 8](https://peps.python.org/pep-0008/); `ruff` enforces the rules in `pyproject.toml` (120-character lines).
- Use type hints for new function signatures and docstrings for public functions.
- User-facing text goes into `assets/strings.yaml` so it can be translated, not into the page code.

## Commit Messages

- Use the present tense and imperative mood ("Add feature", not "Added feature").
- Keep the first line under 72 characters.
- Reference issues with `#123` where applicable.
