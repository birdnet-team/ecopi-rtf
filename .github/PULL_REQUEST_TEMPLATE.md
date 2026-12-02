## Summary

<!-- What does this change and why? One or two sentences. -->

Closes #

## Type of change

- [ ] Bug fix
- [ ] New feature / page / widget
- [ ] New project instance (config, assets, species info)
- [ ] Documentation
- [ ] Refactor / internal

## Checklist

- [ ] `ruff check` and `pytest` are clean.
- [ ] New ecoPi API calls go through `utils/ecopi_api.py`, set a time window and a limit, and use aggregations for counts and charts.
- [ ] No secrets (`.env`, tokens, API keys) or generated files (`cache/`, `export/`, manifests) are committed.
- [ ] Tested locally with `python app.py` for the affected project config(s).
- [ ] User-facing changes have a `CHANGELOG.md` entry under `[Unreleased]`.
- [ ] AI tools were used for this PR (if checked, say how in the summary).
