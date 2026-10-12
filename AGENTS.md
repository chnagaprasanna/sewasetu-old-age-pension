# Repository working rules

- Treat citizen records as production data. Never delete or reseed existing records as a shortcut.
- Investigate source code and logs before selecting fixes; do not claim an issue is fixed without a regression test.
- Add a regression test before its corresponding fix and keep each test/fix in separate commits.
- Do not commit `.env`, credentials, database dumps, the seed SQL, or log archives.
- Preserve the admin panel, and verify citizen ownership checks for every citizen-facing record route.
- Prefer parameterized SQL and clear citizen-facing validation messages.
- Run `python -m unittest discover -s tests -v` in the application container and `python -m py_compile app.py scripts/deemed_approval.py` before deployment.
- Deployment claims must be verified against the actual public URL; do not claim a deployment is live unless it was checked.
