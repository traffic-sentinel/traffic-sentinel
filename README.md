# Traffic Sentinel

> **Road-safety intelligence for city and municipal councils.** It turns the
> crash records a council already has into a ranked list of places to fix, then
> checks whether the fix worked.

Built in Uganda, for Uganda, Kenya, Tanzania, Rwanda, Ethiopia and DR Congo.

![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)

## Why

Ugandan police recorded **5,383 road deaths in 2025**, up from 5,144 in 2024
([The Observer](https://observer.ug/news/crime-report-25-ugandans-die-daily-in-murders-road-crashes/)).
The World Health Organization estimates more, because some deaths never reach a
police record. Councils have limited road budgets and need to know three things:

1. **Where** should we act first?
2. **What** is happening there, and when?
3. **Did it work?**

## What it does

| For | Traffic Sentinel gives |
|---|---|
| **A council engineer** | Sites ranked against similar sites and corrected for chance; crash clusters nobody has listed yet; a printable report; GIS export for QGIS and ArcGIS |
| **An officer in the field** | A crash form that works without a connection and sends when one returns |
| **A council executive** | A before-and-after verdict on each road project, compared with untreated sites, and a benefit-cost ratio from the council's own costs |
| **The public** | Live road weather, published hotspots, and hazard reporting by web or USSD with a tracking number and no personal details |
| **An auditor** | A tamper-evident record of every change |
| **A traffic team** | Vehicle counts from existing cameras. The video never leaves the council |

When the data cannot support an answer, the answer is `NOT_ENOUGH_DATA`. The
system never invents a risk score for a real place.

## Live data

Open data refreshes itself. Nothing is downloaded by hand.

| Source | Refresh | Used for |
|---|---|---|
| Open-Meteo | 15 min | Rain, visibility and wind for 26 cities |
| GDELT | 1 h | Road-safety headlines |
| OpenStreetMap | 1 day | Signals, crossings, calming, schools |
| WHO | 1 day | Road-death estimates since 2000 |
| World Bank | 1 day | Population |

`GET /api/v1/public/freshness` says how old each source is and what is failing.
If one fails, the last good data stays and is labelled. Licences, limits and
known gaps: [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md).

## Quick start

```bash
git clone https://github.com/traffic-sentinel/traffic-sentinel.git
cd traffic-sentinel
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn backend.app.main:app --port 8000
```

- Public portal: http://localhost:8000
- Council console: http://localhost:8000/console.html
- API reference: http://localhost:8000/docs

To sign in to the console, create an operator key, enrol a council and issue its
first key: [docs/OPERATIONS.md](docs/OPERATIONS.md).

Tests: `pip install -r requirements-dev.txt && python -m pytest -q`

## How it is organised

```
analysis/    Road-safety statistics. Pure functions, no framework
backend/     FastAPI service: councils, crashes, hazards, live sync, audit
vision/      Vehicle counting, run on a computer at the council
frontend/    Public portal (English, French, Swahili) and council console
config/      Countries and cities
data/        Published reference data, with sources
docs/        Method, data, privacy, operations, and the government pack
planning/    Status, roadmap, budget
scripts/     Site build, database setup, keys
tests/       Test suite
e2e/         The console and crash form in a real browser
```

More: [screenshots](docs/SCREENSHOTS.md) · [architecture](docs/ARCHITECTURE.md) · [method](docs/METHODOLOGY.md) ·
[tests on real crashes](docs/VALIDATION.md) ·
[privacy](docs/PRIVACY.md) · [security](SECURITY.md) ·
[for councils](docs/government/README.md) · [status](planning/STATUS.md)

## Status

Version 2 is working software with **no council using it yet**. Cities on the
map are places with open data, not customers. The method has been tested on
[real crashes from New York](docs/VALIDATION.md), not yet on East African records. What is unfinished:
[planning/STATUS.md](planning/STATUS.md).

## Team

1. Ahereza Nobert, Mbarara University of Science & Technology (MUST)
2. Keith Ndiema Kissa, Mbarara University of Science & Technology (MUST)
3. Kweko Daniel, Makerere University (MUK)
4. Egabo Aaron, Cavendish University (CUU)

The first prototype, whose backend was first contributed by Ahereza Nobert, was
submitted to the Ministry of ICT Government Systems Prototype Showcase in June 2026.
It is kept in the project's history: [the June 2026 prototype](https://github.com/traffic-sentinel/traffic-sentinel/tree/b5fe30f3b1982f04a6e472abb7fc5496333e084f/archive/mvp_2026_06).

## Licence

MIT, see [LICENSE](LICENSE). Data keeps its own licences, listed in
[docs/DATA_SOURCES.md](docs/DATA_SOURCES.md).
