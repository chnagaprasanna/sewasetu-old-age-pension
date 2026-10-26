# Deployment and submission checklist

## Before first startup

1. Keep the supplied `seed/seed.sql` available beside `docker-compose.yml` at `seed/seed.sql`. It is intentionally excluded from Git because it contains the supplied citizen dataset.
2. Copy `.env.example` to `.env` and replace every placeholder. Use unique random values for `SEWA_DB_PASSWORD` and `SEWA_SECRET_KEY`; set a unique `SEWA_ADMIN_PASSWORD`. Record the admin username/password securely for the application form.
3. On a fresh database volume, start with `docker compose up --build -d`. PostgreSQL initializes the schema and seed data on first creation of its data directory only.
4. Check `docker compose ps` and `docker compose logs --tail=100 app db scheduler smsgw`.
5. Run `docker compose run --rm app python -m unittest discover -s tests -v`.
6. Verify the citizen flow, `/__gateway/`, `/admin`, the admin dashboard, and a new application with an Indian-language name. Confirm the record can be read back exactly.

Do not run `docker compose down -v` against a database containing records: `-v` removes the database volume. Do not rerun `seed.sql` against a live database. If using a pre-existing database volume, apply the three `CREATE INDEX IF NOT EXISTS` statements from `app/schema.sql` separately; the entrypoint initialization scripts will not rerun automatically.

## VPS deployment

1. Provision a small Linux VM/VPS with Docker Engine and the Docker Compose plugin.
2. Copy the repository to the VM and transfer `seed/seed.sql` separately into the `seed/` directory. Do not commit or publish the seed file or logs.
3. Create the `.env` file on the VM with unique secrets. Do not upload `.env` to GitHub.
4. Allow inbound TCP port `8000` in the VM/cloud firewall. Start with `docker compose up --build -d`.
5. From a separate network, verify `http://<PUBLIC_VM_IP>:8000/` and `http://<PUBLIC_VM_IP>:8000/__gateway/`. Test the admin login using the credentials configured in `.env`.
6. Keep the VM and containers running for the entire assessor window (up to 30 days). Check service health and disk usage regularly; do not share the VM's private keys or `.env`.

## GitHub and handover

- Create a **private** GitHub repository and push this repository's full history. Do not squash commits.
- Invite `harshnisar` as a read-only collaborator.
- Submit the deployed URL, admin credentials, and a ZIP of the repository that includes `.git` but excludes `seed/seed.sql`, the log archive, the briefing audio, and `.env`.
- Regression tests: 49 tests passed in the local Docker test run. This does not by itself verify a public deployment.
- Before a fresh deployment, confirm that `app/migrations/001_password_reset_otps.sql` has been applied to the intended database. PostgreSQL initialization scripts do not rerun for an existing data directory.
- Verify the public deployment separately before claiming it is ready for submission.
