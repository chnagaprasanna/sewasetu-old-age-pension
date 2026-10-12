# AI assistance record

The assessment permits AI tools and asks that prompts/configuration be committed.
This file records the task prompts used to guide AI-assisted investigation and
implementation, at a summary level.

## Investigation prompt

"Inspect the inherited Sewa Setu Flask/PostgreSQL application, Docker Compose
configuration, schema, scheduled job, and January–June server logs. Identify
issues supported by source or log evidence. Prioritize citizen impact and data
integrity. Do not invent what the DC briefing says or modify existing citizen
records."

## Regression-test prompt

"For each selected issue, add a reproducible regression test that demonstrates
the vulnerable or broken behavior before the fix. Commit the test separately,
then implement the smallest justified fix in a subsequent commit."

## Review prompt

"Review the final diff for citizen record isolation, staff authorization,
parameterized SQL, preservation of Unicode names, request-scoped DB cleanup,
bounded PDF generation, scheduled approval configuration, input validation,
secret handling, and deployability. Identify anything that has not actually
been run or verified."

## Limitations to disclose

The current working environment did not have Docker installed and could not
reach package indexes. Python syntax compilation succeeded, but the containerized
regression suite and end-to-end deployment still need to be run on a machine with
Docker and network access. The DC audio has been received but has not yet been
reliably transcribed; do not attribute specific complaints to the DC until the
recording has been reviewed.
