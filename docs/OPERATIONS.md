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
| `TS_WEATHER_SOURCE` | `open-meteo` (free for non-commercial use, has visibility) or `met-norway` (commercial use allowed, no visibility here) |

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
will answer them. With that first key, the council's admin signs in to the console,
adds a login for themselves under Admin → People, uses its one-time code, and then
revokes the first key. They add everyone else the same way: `viewer` reads, `editor`
adds data, `admin` exports, deletes and manages access.

Usernames are staff numbers or initials, never names or email addresses. Keys are
for machines such as the camera counter. If every admin is locked out, issue a new
admin key with the last command above.

## Load crashes

UTF-8 CSV with the header:

    external_ref,occurred_at,severity,lat,lon,deaths,serious_injuries,slight_injuries,road_users
    KLA-2026-0001,2026-03-14T18:40,fatal,0.3136,32.5811,1,0,2,pedestrian|motorcycle

Times without a zone are local. Add sites first. Importing a file again updates
rows with the same `external_ref`. One bad row stops the whole
file. The console then lists the problems and offers to save the good rows only (API:
`skip_bad_rows=true`). Skipped crashes are missing from every ranking until corrected.

## Record crashes in the field

`record.html` works without a connection once it has been opened online on that
device. Crashes wait on the device until an officer with an `editor` login sends
them. The password is not stored. A crash sent twice is saved once.

## Live portal without a server

`.github/workflows/live-site.yml` syncs and publishes to GitHub Pages every hour.
Both settings are already on for this repository. In a fork: Settings → Pages → Source: **GitHub Actions**, then Settings →
Secrets and variables → Actions → Variables → `PAGES_ENABLED` = `true`.

GitHub pauses scheduled workflows in a public repository after 60 days without
activity. The portal then marks its data as out of date. To restart it, open
Actions → Live site → Enable workflow.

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

Restore into a new, empty database: `pg_restore --no-owner -d "$NEW_DATABASE_URL" backup.dump`.
Then open Admin and check that the audit trail is intact and that the fingerprint on
your latest printed report still matches.

## By hand

```bash
python -m backend.app.sync.runner            # whatever is due
python -m backend.app.sync.runner --force weather
alembic upgrade head
```
