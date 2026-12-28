# Udhari

**Split expenses. Track dues. Stay sorted.** Udhari is a responsive INR expense ledger for shared households and small groups. Members record expenses and payments made elsewhere. Only the original expense payer can confirm receipt.

## Run on Windows

Use PostgreSQL 16 or later, Python 3.13, Node 22.21 or a compatible newer LTS, and npm. Run commands in PowerShell from the repository root. Put the PostgreSQL `bin` directory on PATH.

### 1. Create a local database

Open SQL Shell as your local PostgreSQL administrator. For development, grant the application role permission to create disposable test databases.

```sql
CREATE ROLE udhari LOGIN CREATEDB;
\password udhari
CREATE DATABASE udhari OWNER udhari;
```

### 2. Configure the backend

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\python.exe scripts\configure.py
notepad .env
```

Enter the PostgreSQL role's password in `DATABASE_PASSWORD`. The configuration helper generates the two application keys and preserves an existing configuration by refusing to replace it. The provided workspace already has a local configuration, isolated PostgreSQL data and development users.

```powershell
.\.venv\Scripts\python.exe backend\manage.py migrate
.\.venv\Scripts\python.exe backend\manage.py runserver 127.0.0.1:8000 --insecure
```

The local `--insecure` option serves Swagger's static files with Django debug mode disabled. Use the deployment instructions for a public server.

### 3. Start the web client

Open another PowerShell window in the repository.

```powershell
cd client
npm.cmd ci
npm.cmd run dev
```

Open **http://127.0.0.1:5173**. Vite proxies API requests to Django on port 8000 so that cookies and CSRF tokens share an origin. To serve the production bundle locally, use the following commands in `client`. This is the mode verified in the restricted workspace.

```powershell
npm.cmd run build
npm.cmd exec -- vite preview --configLoader native --host 127.0.0.1 --port 5173
```

The isolated workspace cluster listens on **55439**. If restarting that specific cluster after shutdown, run `postgres -D .local/pgdata -p 55439 -h 127.0.0.1` from the root in its own terminal. A normal PostgreSQL service installation uses port 5432 and does not need this command.

### Platform operators

Build both web bundles, apply migrations, and pair your own authenticator at a trusted terminal. Run these commands from the repository root.

```powershell
npm.cmd --prefix client run build
.\.venv\Scripts\python.exe backend\manage.py migrate
.\.venv\Scripts\python.exe backend\manage.py platform_admin create ops.lead
.\.venv\Scripts\python.exe backend\manage.py platform_admin location
```

Open the printed path on the running Django origin in a separate browser profile. Use the next authenticator code after enrollment. Only the dedicated command provisions a platform identity. See the [platform guide](docs/PLATFORM.md), [PRD addendum](docs/PRD-PLATFORM.md) and [verification report](docs/PLATFORM-VERIFICATION.md).

### Development accounts

```powershell
.\.venv\Scripts\python.exe backend\manage.py seed_dev
```

The development-only seed creates Cedar Flat, four members, all five split methods, a partial receipt and a pending request. Sign in as `asha.dev` (owner), `bina.dev` (member), `chirag.dev` (admin) or `dev.dev` (member). Each account has its own randomly generated password. Read the corresponding record in **.local/development-accounts.json** on this machine. Keep that file private. Production mode disables the seed.

## Production Deployment

Udhari is configured for production deployment with **Vercel** (frontend, [client/vercel.json](client/vercel.json)), **Render** (backend API + `/livez` UptimeRobot keep-alive, [render.yaml](render.yaml)), and **Neon PostgreSQL** (`DATABASE_URL`), or single-origin deployment on Railway ([railway.toml](railway.toml)) / Linux VPS + Caddy ([infra/Caddyfile](infra/Caddyfile)).

- Read [DEPLOYMENT.md](DEPLOYMENT.md) for full step-by-step hosting, Neon `DATABASE_URL`, Vercel/Render setup, UptimeRobot `/livez` URL setup, migrations, WhiteNoise/Gunicorn, HTTPS/CSRF/CORS, Platform Operator TOTP setup, backups, monitoring, smoke tests, and rollback instructions.
- Read [PRODUCTION_READINESS_REPORT.md](PRODUCTION_READINESS_REPORT.md) for the complete release audit checklist and verified test evidence.

Quick production build & start (Linux):

```bash
bash scripts/build.sh
PRODUCTION=1 python backend/manage.py check --deploy --fail-level ERROR
python backend/manage.py migrate --noinput
gunicorn --chdir backend --config gunicorn.conf.py config.wsgi:application
```

Local production-like smoke test on Windows (serves `client/dist`, `backend/private-dist`, and `backend/staticfiles` from one origin):

```powershell
npm.cmd --prefix client run build
.\.venv\Scripts\python.exe backend\manage.py collectstatic --noinput
$env:SERVE_SPA='1'
cd backend
..\.venv\Scripts\python.exe -m waitress --listen=127.0.0.1:8000 config.wsgi:application
```

## Verify

```powershell
.\.venv\Scripts\python.exe -m pytest backend -q
.\.venv\Scripts\python.exe backend\manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe backend\manage.py check
cd client
npm.cmd run lint
npm.cmd test
npm.cmd run typecheck
npm.cmd run build
npm.cmd install --prefix qa
npm.cmd run e2e
```

The Playwright suite expects a running local app, a writable development database and Microsoft Edge. It creates fresh accounts per run. For Linux CI, install Chromium with `node qa/node_modules/playwright-core/cli.js install --with-deps chromium` and set `BROWSER_CHANNEL=chromium`. Set `BROWSER_PATH` for a specific browser executable. The Pytest suite creates and drops Django's separate test database. Browser evidence is written to `client/test-results/`.

## Project layout

```text
Udhari_PRD.pdf                Product baseline
DEPLOYMENT.md                 Production deployment guide
PRODUCTION_READINESS_REPORT.md Release audit checklist & evidence
.env.example                  Configuration template
render.yaml                   Render Blueprint (Free Web Service + Neon DB)
railway.toml                  Railway Railpack deployment config
client/vercel.json            Vercel SPA routing & headers config
backend/
  manage.py, requirements.txt, gunicorn.conf.py
  config/                     Django settings, routes and WSGI
  ledger/
    accounts.py, common.py    Sessions, recovery, input validation
    groups.py, finance.py     Membership and transactional ledger services
    money.py                  Integer allocation and advisory simplification
    models.py, migrations/    PostgreSQL schema and constraints
    queries.py, events.py     Visibility, balances and history
    views.py, reports.py      HTTP operations and downloads
    schema.py, templates/     OpenAPI and Swagger UI
    http.py, static/          Request logging, JSON parsing, docs assets
    management/commands/     Development seed
    tests/                    Calculation, API, DB and production tests
  conftest.py                 Pytest database lifecycle
client/
  src/                        React routes, forms, theme and server state
    components/ui/            Local shadcn/ui button
  public/                     Brand mark
  qa/                         Playwright browser journeys
  package.json, package-lock.json, vite.config.mjs
scripts/
  configure.py                Local secret generation
  build.sh                    Non-Docker production build script
  backup_db.py, restore_db.py Verified PostgreSQL backup and restore
infra/Caddyfile                Single-origin HTTPS and static hosting
.github/workflows/
  verify.yml                  Build, test, browser and security gates
  deploy.yml                  Manual gated production deploy trigger
docs/                         Architecture, requirements and verification evidence
```

Read [architecture and deployment](docs/OPERATIONS.md), [API guide](docs/API.md), [the requirements matrix](docs/CHECKLIST.md) and [verification and release gates](docs/VERIFICATION.md). Interactive Swagger is available at **http://127.0.0.1:8000/api/docs/**. The downloadable specification is [docs/openapi.json](docs/openapi.json).
