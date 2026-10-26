# Sewa Setu — Old Age Pension Portal

Handover copy. Vendor maintenance contract ended 31/01/2026.

## Running

```
docker compose up --build
```

- Portal: http://localhost:8000
- SMS gateway console (simulated telecom): http://localhost:8000/__gateway/ —
  "sent" OTPs appear here once delivered. The gateway runs on the internal
  network and is served through the portal, so only one port is exposed.
- Database: Postgres, loaded from `seed/seed.sql` on first boot

Production server logs (Jan–Jun 2026) are provided in `logs/`.

Listen to `dc-briefing.mp3` first (the DC's briefing), then read `BRIEF.md`.

## Local configuration

Copy `.env.example` to `.env`, generate a unique `SEWA_SECRET_KEY`, and set a
unique `SEWA_DB_PASSWORD` and `SEWA_ADMIN_PASSWORD` before running
`docker compose up --build`. Do not
commit `.env`; the repository intentionally contains no working default admin
credentials or session-signing secret. Provide the configured admin credentials
to the assessor through the application form.

## Regression tests

The regression suite is included in the application image. After building, run:

```
docker compose run --rm app python -m unittest discover -s tests -v
```

The tests cover authorization boundaries, password-reset SQL parameterization,
Unicode preservation, request connection cleanup, bounded PDF rendering, the
nightly scheduler's configuration path, CAPTCHA/document validation, role
switching, environment-provided database credentials, and schema indexes.

For an existing database volume, apply the new indexes once using the schema
statements in `app/schema.sql`; initialization scripts are only applied by
PostgreSQL when its data directory is first created. Do not drop or reseed the
production database to apply these changes.

## Database migrations

The password-reset flow requires the table defined in
`app/migrations/001_password_reset_otps.sql`. PostgreSQL's automatic
initialization scripts run only when the database data directory is first
created, so an existing database may need this migration applied separately.

Before applying it, verify the target database name and take an appropriate
backup. Apply it only to the intended database using the migration file; do
not apply it to the original `sewasetu` database as part of demo testing.
Do not rerun the seed data or delete existing database volumes.
