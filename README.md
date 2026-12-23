# Twiggy Genie

Twiggy Genie is an AccioJob India AI Open Round 2 build for simulated food ordering. **P02** adds checkout previews, explicit confirmation, and durable order placement, tracking and cancellation to the FastAPI commerce backend. The web shell reports backend liveness. The gated development MCP transport is the P00 hello spike.

See the [P02 API and acceptance walkthrough](docs/p02-api.md), the [P02 report](docs/p02-report.md), [ARCHITECTURE.md](ARCHITECTURE.md), and the [P01](docs/p01-report.md) and [P00](docs/p00-report.md) reports.

## Run locally

Use Node 24.13.0 with npm 11.6.2, Python 3.14.2 with uv 0.11.11, and PostgreSQL 18.4. Run these PowerShell commands from the repo root on first setup.

```powershell
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Set the generated password as `POSTGRES_PASSWORD` in the ignored `.env` and in `DATABASE_URL=postgresql+psycopg://twiggy:PASSWORD@127.0.0.1:55432/twiggy_p00`. Run `docker compose up -d --wait postgres`. A native PostgreSQL install works too. Use a dedicated local database and adjust its connection string in `.env`.

To exercise MCP, set `ENABLE_DEV_MCP=true` and generate a different random value for `DEV_MCP_TOKEN`. The example sets `APP_ENV=development`. Start the backend in one terminal.

```powershell
Set-Location apps/server
uv sync --locked
uv run --locked alembic upgrade head
uv run --locked python -m twiggy.catalogue.seed
uv run --locked python -m uvicorn twiggy.main:create_app --factory --host 127.0.0.1 --port 8000
```

Start the web app in a second terminal from the repo root.

```powershell
Set-Location apps/web
npm ci --no-audit --no-fund
npm run dev
```

The web process defaults to `http://127.0.0.1:8000` for the backend. To override it, set `TWIGGY_BACKEND_ORIGIN` in the web terminal or in an ignored `apps/web/.env.local` file. Use a bare HTTPS origin or an HTTP origin on `127.0.0.1`.

## Acceptance walkthrough

1. Run `curl.exe --fail http://127.0.0.1:8000/healthz` and `curl.exe --fail http://127.0.0.1:8000/api/ready`. Look for `{"status":"ok"}` and `{"status":"ready"}`. Ready returns 503 until the database is reachable, the P02 revision is applied and the catalogue is seeded.
2. Open [the local web shell](http://127.0.0.1:3000). Look for **Backend health Reachable** and navigate Home, Genie, Orders and Profile. Use keyboard navigation and a narrow browser window to check focus and the bottom nav.
3. From the repo root, run `python scripts/audit_dataset.py`. Look for `csv_parity: true`, 120 restaurants, 3,000 dishes, 40 intents and both anomalies. With the supplied ZIP, add `--archive PATH_TO_ZIP` to verify SHA-256. Use `--source PATH_TO_EXTRACT` for a separately supplied extract. The script reads the source files and hashes the ZIP without extracting it.
4. From `apps/server`, run `uv run --locked python -m twiggy.mcp_smoke --delay 2`. Expect protocol `2025-11-25`, one `hello` tool, an early progress event, and `Hello, Abhi!` after about two seconds. Run `curl.exe -i -X POST http://127.0.0.1:8000/mcp` to see 401 without the bearer. The SDK command reads the token from the same ignored `.env`.
5. Follow the [P02 checkout walkthrough](docs/p02-api.md#abhis-walkthrough) in a disposable database. Check a stale preview, one successful order, a rejected placement retry, cancellation, and ownership isolation.

The existing extract at `data/twiggy_genie_v1/` is the canonical input. Dataset redistribution permission remains to be confirmed with the competition brief. Keep separately obtained originals in an ignored path such as `data/raw/`.

## Reproduce CI checks

From `apps/server`, set `P00_TEST_DATABASE_URL` and `P01_TEST_DATABASE_URL` in the test terminal to the same dedicated local URL as `DATABASE_URL`. These opt into real PostgreSQL integration, including P02. Run the migration round trip only on a disposable database. Downgrade removes the phase tables and their data.

```powershell
uv sync --locked
uv run --locked ruff check twiggy migrations tests
uv run --locked ruff format --check twiggy migrations tests
uv run --locked mypy twiggy migrations tests
uv run --locked alembic upgrade head
uv run --locked alembic downgrade base
uv run --locked alembic upgrade head
uv run --locked alembic current
uv run --locked alembic check
uv run --locked python -m twiggy.catalogue.seed
uv run --locked python -m twiggy.catalogue.seed
uv run --locked pytest
```

From `apps/web` run `npm ci --no-audit --no-fund`, `npm run lint`, `npm run typecheck`, `npm test` and `npm run build`. From the root run `python scripts/audit_dataset.py`, `python -m unittest discover -s scripts/tests -v` and `gitleaks git --redact --log-opts=--all .`. CI also scans the clean checkout with Gitleaks 8.30.1.
