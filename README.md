# Cairn — AI Spend Intelligence

> *Know what every AI dollar buys.* One attributed, explainable USD ledger of spend across AI providers, models, seats and teams.
> "Cairn" is a working codename (see `docs/phase-1/01-product-strategy.md` §9).

**Status:** Phase 2 (project setup) complete, awaiting approval. Product features begin in Phase 3.

## Repository layout

```
backend/            FastAPI API, Celery worker, Alembic migrations (Python 3.11+, 3.12 in Docker/CI)
  app/core/         settings, database, redis, logging, Money (USD-only decimal type)
  app/api/          HTTP routers (health so far)
  app/worker/       Celery app and tasks
  alembic/          database migrations
  tests/            pytest suite (unit + PostgreSQL integration)
frontend/           React 19 + TypeScript + Vite 7 + Tailwind CSS 4 + React Router + TanStack Query
docs/phase-1/       product strategy, requirements, architecture, data model, API spec, design, roadmap
docs/adr/           architecture decision records
docker-compose.yml  local stack: postgres, redis, migrate, api, worker, beat, web
.github/workflows/  CI: backend, frontend, docker build
```

## Quick start with Docker (recommended)

Requires Docker Desktop.

```bash
cp .env.example .env          # then change POSTGRES_PASSWORD
docker compose up --build
```

| URL | What |
|---|---|
| http://localhost:5173 | Web app (Vite dev server) |
| http://localhost:5173/status | System status page (calls the API through the dev proxy) |
| http://localhost:8000/healthz | Liveness |
| http://localhost:8000/readyz | Readiness: Postgres, migrations, Redis |
| http://localhost:8000/api/docs | Interactive API docs (disabled in production) |

Run the backend checks inside the container (Linux, Python 3.12, real Postgres and Redis):

```bash
docker compose exec api sh -c "ruff check --no-cache . && python -m mypy --cache-dir=/tmp/mypy app && python -m pytest -p no:cacheprovider"
```

Integration tests use a **separate `cairn_test` database**, because they migrate it down to an empty schema.
`infra/postgres/01-create-test-db.sh` creates it when the Postgres volume is first initialized.
On Windows, `docker` lives in `C:\Program Files\Docker\Docker\resources\bin` (a new terminal picks it up on PATH).

## Running without Docker

You need PostgreSQL 16 and Redis 7 reachable from your machine. Set `DATABASE_URL` and `REDIS_URL` in `.env`, using `localhost` instead of the service names.

**Backend**
```bash
cd backend
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"      # macOS/Linux: .venv/bin/python
.venv/Scripts/python -m alembic upgrade head
.venv/Scripts/python -m uvicorn app.main:app --reload
.venv/Scripts/python -m celery -A app.worker.celery_app worker --pool=solo --loglevel=INFO   # --pool=solo on Windows
```

**Frontend**
```bash
cd frontend
npm install
npm run dev          # http://localhost:5173; proxies /api, /healthz, /readyz to :8000
```

## Quality checks

| | Command (run inside `backend/` or `frontend/`) |
|---|---|
| Backend lint / format / types | `ruff check .` · `ruff format --check .` · `python -m mypy app` |
| Backend tests | `python -m pytest` (add `TEST_DATABASE_URL=postgresql+asyncpg://…` to run the PostgreSQL integration tests) |
| Frontend | `npm run lint` · `npm run typecheck` · `npm run format:check` · `npm test` · `npm run build` · `npm run check:currency` |

CI runs all of these, plus a live `/readyz` smoke test and a Celery round trip against real Postgres and Redis, plus Docker image builds.

## Engineering rules (abridged)

- **USD only.** Money is a `Decimal` with `currency="USD"` (`backend/app/core/money.py`). It is serialized as a string. Floats are rejected. The frontend build fails if `₹` or `"INR"` appears (`npm run check:currency`).
- **No secrets in code.** Configuration comes from environment variables (`.env.example` lists them). `.env` is git-ignored.
- **Phase-gated delivery.** Each phase ends with tests and an approval gate (`docs/phase-1/08-roadmap.md`).

## Troubleshooting: Windows Smart App Control

On Windows with **Smart App Control** enforced, unsigned native binaries in `node_modules` and `.venv` can fail with
*"An Application Control policy has blocked this file."* This repository is set up to work around that:

- **Frontend:** Rollup is replaced by its official WebAssembly build (`overrides` in `frontend/package.json`). See `docs/adr/0002`.
- **Backend:** SQLAlchemy's optional C extensions may be blocked. Reinstall without them:
  `DISABLE_SQLALCHEMY_CEXT=1 python -m pip install --force-reinstall --no-deps --no-binary sqlalchemy "sqlalchemy[asyncio]"`
- **mypy:** run it as `python -m mypy`, not `mypy.exe`.
- Docker Desktop avoids all of this, because everything runs in Linux containers.
