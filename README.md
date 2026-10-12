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
