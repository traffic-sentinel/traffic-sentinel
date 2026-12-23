# Architecture

```
 Public portal   Council console   Any phone (USSD)   Camera computer at the council
       │                │                 │                     │ counts only
       └────────────────┴────── HTTPS ────┴─────────────────────┘
                                │
                 FastAPI  (backend/app, /api/v1)
     public · authorities/{slug} · platform · ussd
        │ keys, roles, tenant isolation, rate limits (security.py)
        │ hash-chained audit trail (audit.py)
        ├── services/  crash import · insight · report · public data
        │       └── analysis/  screening · evaluation · clusters
        └── sync/  Open-Meteo · GDELT · OpenStreetMap · WHO · World Bank
                                │
              PostgreSQL in production, SQLite in development
```

## Decisions

**One process, one database.** The sync runs in a background thread. A council
IT office can run this on one small machine. No queue or cache is needed at this
size.

**Every council route starts from the authority.** `security.access()` resolves
the key and the authority together and answers 404 when they do not match, so a
key cannot be used to find out which councils exist.

**Two ways to stay live.** With a server, the thread checks every minute for
sources that are due. Without one, `.github/workflows/live-site.yml` runs the
same sync on a schedule and publishes a static portal. Intervals are stored in
the database, so both respect them.

**Failure is data.** Each sync attempt is a row in `sync_runs`. A failed fetch
changes nothing else. Answers that look wrong (an empty news week, half the
roads missing) are rejected as failures.

**Adding a country** means one entry in `config/countries.json`: name, ISO
codes, GDELT code, currency, cities with coordinates and time zones. Seeding is
additive and never edits an existing council.

**No machine-learning risk score.** The prototype had one. It rested on the hour
of the day and a vehicle count, and was never checked against crashes. It can
return when there is real crash data to test it on, and only if it beats the
simple method in `analysis/`.
