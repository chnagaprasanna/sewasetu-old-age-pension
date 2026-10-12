# Sewa Setu initial investigation report

## Evidence reviewed

- `app/app.py`, `app/schema.sql`, `app/config/app.ini`, `app/scripts/deemed_approval.py`
- `docker-compose.yml`, the app and SMS-gateway source, and the supplied handover note
- The January–June 2026 access log, application log, and cron log

**Briefing caveat:** `dc-briefing.mp3` was received but has not been reliably transcribed in this working environment. This report does not attribute specific statements or complaints to the Deputy Commissioner. Review the recording before the Loom and update this section with accurate paraphrases and timestamps.

## Log evidence

The access log contains 1,515,987 requests:

- 951,002 responses were HTTP 200.
- 526,997 responses were HTTP 302.
- 24,229 responses were HTTP 404.
- 6,886 responses were HTTP 500.
- 6,873 responses were HTTP 504.

The 500 and 504 responses are concentrated on `/declaration` (6,886 and 6,873 respectively). The application log contains 13,759 `FATAL: sorry, too many clients already` errors and 62 logged SMS-gateway read timeouts. The cron log contains 108 tracebacks for `FileNotFoundError` because the scheduler attempted to load `config/settings.ini`, which is not shipped; the actual file is `config/app.ini`.

There are also repeated 404s for `/contact`, `/grievance`, `/rti`, `/downloads/beneficiary-list.pdf`, and `/downloads/oap-guidelines-2023.pdf`. These are recorded as secondary follow-up items rather than prioritized above authorization, data integrity, and availability.

## Code findings and changes made

1. **Authorization and session roles:** citizen record and acknowledgment routes did not consistently verify ownership; approval/rejection checked the general login flag rather than the admin role; a citizen login could retain a prior admin flag. Added ownership checks and cleared the session when switching roles.
2. **SQL injection and credentials:** password reset interpolated the submitted mobile number into SQL. The app also shipped a known session-signing key, admin password, and database password. Parameterized the reset queries and moved session/admin/database secrets to environment configuration.
3. **Data integrity and validation:** applicant names were truncated to 20 UTF-8 bytes, which can corrupt Indian-language names. The CAPTCHA answer was ignored, and PDF uploads were checked only by filename extension and size. Changed name normalization to a 100-character Unicode limit, validated CAPTCHA and PDF signature/size, and improved user-facing validation messages.
4. **Availability:** request failures could leave DB connections open until teardown, and acknowledgment generation performed 4,000 border-line drawing calls per PDF. Added request teardown cleanup, reduced the drawing to two lines, and added indexes for frequent application/mobile/OTP/SLA queries.
5. **Statutory scheduler:** corrected the scheduler's config path so it reads the shipped `app.ini`.

## Regression suite

Tests were added before their corresponding fixes in separate commits. The suite is under `app/tests/` and can be run in the app container with:

```
docker compose run --rm app python -m unittest discover -s tests -v
```

Coverage includes cross-citizen record and PDF access, citizen attempts to approve records, default admin credential removal, password-reset SQL parameterization, Unicode names, request connection cleanup, PDF rendering work, scheduler configuration, CAPTCHA/PDF validation, role switching, environment-based database credentials, and supporting schema indexes.

## Verification status and limits

- Python syntax compilation passed for the app, scheduler, gateway, and test files.
- `git diff --check` passed.
- The complete unittest suite was **not run** because Docker is not installed in this working environment and package installation was blocked by lack of network access.
- The application has **not been deployed publicly or load-tested** from this environment. Do not submit a public URL or claim a test passed until you have verified it on your own Docker-enabled machine and VPS.
- Do not delete/reseed a populated database. The schema initialization scripts only run on a fresh PostgreSQL data directory; apply new indexes separately to an existing volume.
