# Operations

## Settings

Copy `.env.example` to `.env`. Every setting starts with `TS_`.

| Setting | Production value |
|---|---|
| `TS_ENVIRONMENT` | `production` (turns off API docs, turns on HSTS) |
| `TS_DATABASE_URL` | PostgreSQL address, from the host's secret store |
| `TS_CORS_ORIGINS` | Your own addresses, comma-separated |
| `TS_TRUSTED_PROXIES` | Number of proxies in front, often `1`. If wrong, rate limits misfire |
| `TS_USSD_TOKEN` | Long random string, or empty to keep USSD off |

Run **one** server process: rate limits and the sync thread live in memory.

## Enrol a council

```bash
python -m scripts.create_platform_key "Operator"     # shown once
export KEY=...  API=http://localhost:8000/api/v1
curl -X PATCH $API/platform/authorities/kampala -H "Authorization: Bearer $KEY" \
     -H 'Content-Type: application/json' -d '{"enrolled": true}'
curl -X POST $API/platform/authorities/kampala/keys -H "Authorization: Bearer $KEY" \
     -H 'Content-Type: application/json' -d '{"label": "Roads office", "role": "admin"}'
```

Enrolling opens public hazard reports, so do it only when someone at the council
will answer them. The council's admin issues further keys in the console:
`viewer` reads, `editor` adds data, `admin` exports, deletes and manages keys.

## Load crashes

UTF-8 CSV with the header:

    external_ref,occurred_at,severity,lat,lon,deaths,serious_injuries,slight_injuries,road_users
    KLA-2026-0001,2026-03-14T18:40,fatal,0.3136,32.5811,1,0,2,pedestrian|motorcycle

Times without a zone are local. Add sites first. Importing a file again updates
rows with the same `external_ref`. One bad row stops the whole file.

## Live portal without a server

`.github/workflows/live-site.yml` syncs and publishes to GitHub Pages every hour.
To turn it on: Settings → Pages → Source: **GitHub Actions**, then Settings →
Secrets and variables → Actions → Variables → `PAGES_ENABLED` = `true`.

## Full service

`docker compose up --build` runs the app with PostgreSQL. `render.yaml` describes
the same on Render; check the current price first and see
[planning/BUDGET.md](../planning/BUDGET.md).

## USSD

Set `TS_USSD_TOKEN`, then give the provider this callback:
`https://<host>/api/v1/ussd/<token>`. It follows Africa's Talking's format and
has not been tried on a live short code.

## Backups

`pg_dump --format=custom "$DATABASE_URL" > backup.dump`, daily, stored in the
same country as the data. Practise a restore before going live.

## By hand

```bash
python -m backend.app.sync.runner            # whatever is due
python -m backend.app.sync.runner --force weather
alembic upgrade head
```
