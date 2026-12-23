# Contributing

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q && ruff check .
```

- Branch from `main`, open a pull request, keep it to one thing.
- A new endpoint needs tests for: no key, another council's key, too low a role,
  bad input.
- A new statistic needs a published source and a test against a known answer.
- A new data source needs its licence, refresh interval and staleness limit in
  `backend/app/sync/sources.py` and `docs/DATA_SOURCES.md`.
- Table changes: `alembic revision --autogenerate -m "what changed"`, then read
  the result.
- Never add a number for a real place without a source.
- Never commit personal data, crash records from a council, keys or video.

Translations are welcome in `frontend/i18n.js`, best of all from native speakers.
