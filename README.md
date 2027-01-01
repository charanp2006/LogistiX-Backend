# LogistiX API

Use Python 3.14. From this directory in PowerShell run

    python -m venv .venv
    .\.venv\Scripts\python -m pip install -r requirements.txt
    .\.venv\Scripts\python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

Open http://127.0.0.1:8000/docs. Liveness works without external services. Readiness checks database connectivity only and returns 503 until connected.

## Optional local database

Copy .env.example to .env and replace both placeholders with the same unique URL-safe local password. With Docker running, use these commands against a fresh local database only.

    docker compose up -d --wait
    .\.venv\Scripts\alembic upgrade head
    .\.venv\Scripts\alembic check

Restart the API after configuration changes. The migration creates organizations and memberships with RLS enabled and no client access policies yet. No sign-in or business endpoints exist. Never reuse local credentials in staging or production.

## Checks

    .\.venv\Scripts\python -m pytest
    .\.venv\Scripts\ruff check app tests migrations
    .\.venv\Scripts\python -m app.export_schema

Review the schema and copy openapi.json to the frontend repository when updating the contract. requirements.in lists direct dependencies. requirements.txt pins the local environment. AssistantCore is independent.