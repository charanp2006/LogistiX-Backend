# LogistiX API

Run locally from this folder with Python 3.14 and PowerShell.

    python -m venv .venv
    .\.venv\Scripts\python -m pip install -r requirements.txt
    .\.venv\Scripts\python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

Without a database URL in local mode the app uses an isolated SQLite file, Argon2 password hashes and 24-hour sessions. Use synthetic accounts on loopback only. Do not publish this development mode. The /health/ready endpoint reports PostgreSQL readiness separately. Swagger is at http://127.0.0.1:8000/docs.

## PostgreSQL and Supabase

Set LOGISTIX_ENVIRONMENT to staging or production. Set LOGISTIX_DATABASE_URL with the postgresql+pg8000 scheme, LOGISTIX_SUPABASE_URL to the HTTPS project origin, and LOGISTIX_PUBLISHABLE_KEY to the browser-safe sb_publishable_ key. Never enter a secret or service role key here. Configure database encryption and network access for your actual deployment. Acceptance-test email confirmation, revocation and roles in staging before accepting users.

For a local PostgreSQL instance copy .env.example to .env, replace the two password placeholders with the same random URL-safe value, and start Docker Compose. PostgreSQL mode requires Supabase credentials for interactive use. Run migrations against a new database with a dedicated backend owner. RLS blocks direct client table access. The backend uses verified membership for reads and serializes commands per organization.

    docker compose up -d --wait
    .\.venv\Scripts\alembic upgrade head
    .\.venv\Scripts\alembic check

## Tests

    .\.venv\Scripts\python -m pytest
    .\.venv\Scripts\ruff check app tests migrations
    .\.venv\Scripts\python -m app.export_schema

The PostgreSQL test inserts synthetic data with an overridden identity only when LOGISTIX_DISPOSABLE_PG=yes. Use this flag exclusively with a disposable test database. CI runs it after migrations. Copy the exported openapi.json snapshot to the frontend before regenerating types.

Launch work still includes live Supabase verification, login rate limiting, session recovery, data retention, load and restore testing, external notifications and production monitoring. The workspace returns a full organization snapshot for small fleets. Add server-side pagination before large rollouts. No AI service is required.

See the [company and workforce guide](docs/workforce.md) for access levels, commands, migration 0003 and rollback.