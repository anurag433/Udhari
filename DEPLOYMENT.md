# Udhari Production Deployment Guide

This guide describes how to deploy Udhari securely to production without containers or Docker, using standard Python (`venv` / Gunicorn / Waitress) and Node/npm workflows with PostgreSQL.

---

## 1. Recommended Hosting Architecture

**Primary Recommended Stack for Zero-Expiry Free Hosting:**
- **Frontend:** **Vercel** (`client/`, `client/vercel.json`)
- **Backend API & Operator Portal:** **Render** Free Python Web Service (`render.yaml`, kept awake with **UptimeRobot** -> `/livez`)
- **Database:** **Neon** Serverless PostgreSQL (`DATABASE_URL` — no 30-day expiration, scales to zero when idle)

*(Single-Service Alternative: Render Web Service with `SERVE_SPA=1`, Railway via `railway.toml`, or Linux VPS + Caddy via `infra/Caddyfile`.)*

### Why Vercel Rewrites + Render + Neon Fit Udhari
- **First-party cookies via Vercel Rewrites**: Udhari uses `HttpOnly` session cookies (`sessionid`), Django `csrftoken` cookies with `X-CSRFToken` headers, and authenticated PDF/CSV download links. If the browser calls `https://your-app.onrender.com` directly from `https://your-app.vercel.app`, Safari ITP and strict privacy browsers block third-party cookies across `.vercel.app` and `.onrender.com`. By adding `/api/:path*` rewrite rules in `client/vercel.json`, the browser sends all API requests to `https://your-app.vercel.app/api/...` as **first-party same-origin** traffic, while Vercel proxies to Render behind the scenes.
- **Persistent Free PostgreSQL on Neon**: Unlike Render's free PostgreSQL (which expires after 30 days), Neon's free tier has no 30-day expiration and auto-wakes from scale-to-zero (`CONN_HEALTH_CHECKS = True`).
- **UptimeRobot Keep-Alive without Waking Neon (`/livez`)**: Render's free web service sleeps after 15 minutes of inactivity. Pointing UptimeRobot (5-minute ping) at **`/livez`** keeps Render warm 24/7 with **zero database queries**, allowing Neon to scale to zero when no real users are active so you stay within Neon's 100 CU-hours/month free quota. (Use **`/healthz`** for full database connectivity checks.)

---

## 2. Hosting Account Setup

1. Push this repository to a private GitHub repository (do not commit `.env`, `.local/`, `backups/`, or `client/test-results/`).
2. Sign in to **Render** (https://render.com) with GitHub (do not commit secrets or provision paid resources until ready).
3. You can either:
   - Create a Blueprint from `render.yaml` (**New -> Blueprint**), OR
   - Manually create a **Python Web Service** using the build/start commands below (connected to your external Neon PostgreSQL `DATABASE_URL`).

---

## 3. PostgreSQL Database Creation

### Option A: Neon Serverless PostgreSQL (Recommended Free & Persistent)
1. Create a free project at **https://neon.tech** (PostgreSQL 16/17).
2. In the Neon dashboard (**Connection Details**), select the **Direct** connection string (hostname **without** `-pooler`, e.g. `postgresql://neondb_owner:...@ep-xxxx.region.aws.neon.tech/neondb?sslmode=require`).
   - Direct mode preserves full compatibility with Django migrations, `psycopg` 3 prepared statements, `CONN_MAX_AGE=60`, and `pg_dump` backups.
   - If you ever use Neon's `-pooler` hostname instead, `backend/config/settings.py` automatically disables `prepare_threshold` and sets `CONN_MAX_AGE=0`.
3. Paste that URI into Render's `DATABASE_URL` environment variable.

### Option B: Render Managed PostgreSQL (Paid Plans for Automated Daily Backups)
- Free Render PostgreSQL expires after 30 days and is only suitable for short-term tests. Paid plans (`basic-256mb`+) include automated daily backups.

### Option C: Dedicated PostgreSQL Server (VPS / Self-Managed)
Create a dedicated database and least-privilege runtime role (plus an optional migration-owner role as documented in [docs/PLATFORM.md](docs/PLATFORM.md)):

```sql
-- Run as PostgreSQL superuser (psql)
CREATE ROLE udhari_migrator LOGIN PASSWORD 'STRONG_MIGRATOR_PASSWORD';
CREATE ROLE udhari_app LOGIN PASSWORD 'STRONG_RUNTIME_PASSWORD';
CREATE DATABASE udhari OWNER udhari_migrator;

\c udhari
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO udhari_app;
-- After running initial migrations as udhari_migrator, grant DML-only rights to udhari_app:
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO udhari_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO udhari_app;
-- Enforce append-only audit security on operations_securityevent:
REVOKE UPDATE, DELETE, TRUNCATE, TRIGGER ON operations_securityevent FROM udhari_app, PUBLIC;
GRANT SELECT, INSERT ON operations_securityevent TO udhari_app;
```

Do **not** grant `SUPERUSER` or `CREATEDB` to the production runtime database role.

---

## 4. Environment Variable Configuration

Set all secrets in your hosting provider's environment variable dashboard (never in Git, never in `VITE_*`).

### Generating Strong Production Secrets

**Linux / macOS / Git Bash:**
```bash
# DJANGO_SECRET_KEY (>= 40 chars; 64 urlsafe bytes)
python3 -c "import secrets; print(secrets.token_urlsafe(64))"

# INVITE_KEY (valid 32-byte URL-safe base64 Fernet key)
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

# OPERATOR_ROUTE (optional 32-80 char random URL segment)
python3 -c "import secrets; print(secrets.token_urlsafe(36))"
```

**Windows PowerShell:**
```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(64))"
.\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(36))"
```

### Complete Environment Variable Reference

| Variable | Production Value / Example | Purpose |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | Random >= 64-byte string | Signs sessions, CSRF tokens, HMAC lookups (invites, answers, recovery codes, operator sessions) and derives operator TOTP encryption key. Rotate only with coordinated data migration. |
| `INVITE_KEY` | 44-char Fernet key | Encrypts retrievable group invite codes at rest. |
| `DEBUG` | `0` | Must stay `0`. `settings.py` enforces `DEBUG=False` and raises an error if `DEBUG=1` with `PRODUCTION=1`. |
| `PRODUCTION` | `1` | Enables secure cookies, HTTPS redirect, HSTS, persistent DB connections (`CONN_MAX_AGE=60`), `INFO` request logging, and disables `seed_dev`. |
| `DATABASE_URL` | `postgresql://user:pass@host:5432/udhari?sslmode=require` | Primary PostgreSQL DSN. Overrides `DATABASE_NAME/USER/PASSWORD/HOST/PORT` when set. |
| `DATABASE_NAME`, `DATABASE_USER`, `DATABASE_PASSWORD`, `DATABASE_HOST`, `DATABASE_PORT` | Host/role/db values | Fallback DB configuration when `DATABASE_URL` is not set. |
| `DATABASE_SSLMODE`, `DATABASE_SSLROOTCERT` | `require` / cert path | Optional PostgreSQL TLS overrides (`OPTIONS['sslmode']`, `OPTIONS['sslrootcert']`). |
| `DATABASE_CONN_MAX_AGE` | `60` | Persistent DB connection reuse in seconds (`0` if using PgBouncer transaction pooling). |
| `ALLOWED_HOSTS` | `udhari.example.com,udhari.onrender.com` | Comma-separated hostnames accepted by Django (`*` is rejected when `PRODUCTION=1`). `RENDER_EXTERNAL_HOSTNAME` and `RAILWAY_PUBLIC_DOMAIN` are also recognized automatically. |
| `CSRF_TRUSTED_ORIGINS` | `https://udhari.example.com` | Exact scheme + host (+ port if non-standard) allowed for unsafe CSRF-protected requests. |
| `FRONTEND_URL` | `https://udhari.example.com` | Primary public web origin (auto-added to `CSRF_TRUSTED_ORIGINS` when set). |
| `BACKEND_URL` | `https://udhari.example.com` | Primary API origin (same as `FRONTEND_URL` in recommended same-origin setup). |
| `CORS_ALLOWED_ORIGINS` | *(empty)* | Keep empty for same-origin deployment. Only populate exact `https://...` frontend origins if hosting frontend separately (`*` is forbidden). |
| `SESSION_COOKIE_SECURE` | `1` | Defaults to `1` when `PRODUCTION=1`. Marks `sessionid` HTTPS-only. |
| `CSRF_COOKIE_SECURE` | `1` | Defaults to `1` when `PRODUCTION=1`. Marks `csrftoken` HTTPS-only. |
| `SECURE_SSL_REDIRECT` | `1` | Defaults to `1` when `PRODUCTION=1`. Redirects HTTP to HTTPS (exempts `/healthz`). |
| `TRUST_PROXY_SSL_HEADER` | `1` | Defaults to `1` when `PRODUCTION=1`. Configures `SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')` for TLS-terminating proxies. |
| `SECURE_HSTS_SECONDS` | `31536000` | Defaults to `31536000` (1 year) when `PRODUCTION=1`. Verify HTTPS works before enabling on a new domain. |
| `SECURE_HSTS_INCLUDE_SUBDOMAINS` | `1` | Defaults to `1` when `PRODUCTION=1`. Set `0` if unrelated HTTP subdomains exist. |
| `SECURE_HSTS_PRELOAD` | `0` | Set `1` only after deliberate apex + subdomain HSTS verification. |
| `SERVE_SPA` | `1` | Defaults to `1` when `PRODUCTION=1`. Serves `client/dist` via Django on same origin. Set `0` if Caddy serves `client/dist`. |
| `OPERATOR_ROUTE` | Optional 32–80 char segment | Equivalent of `ADMIN_PRIVATE_PATH`. Empty derives a private 40-char HMAC segment from `DJANGO_SECRET_KEY`. |
| `OPERATOR_NETWORKS` | Optional CIDRs | Comma-separated IPv4/IPv6 CIDRs permitted to access the Operator Portal (requires trusted `FORWARDED_ALLOW_IPS` behind a proxy). |
| `FORWARDED_ALLOW_IPS` | `*` (Render/Railway) or `127.0.0.1` (Caddy) | Gunicorn trusted reverse-proxy IPs so `REMOTE_ADDR` reflects the client IP for rate limits and `OPERATOR_NETWORKS`. |
| `LOG_LEVEL` | `INFO` | Logging verbosity for `udhari.request` (`INFO` in production, `WARNING` in dev). |
| `VITE_API_BASE_URL` | *(empty)* | Build-time frontend variable (`client/.env`). Keep empty for same-origin `/api/v1/...`. Never store secrets in `VITE_*`. |

---

## 5. Backend Build Command

On Linux (Render / Railway / CI / Ubuntu VPS):
```bash
bash scripts/build.sh
```
`scripts/build.sh` ensures Node.js 22.21.0 is present (verifying SHA-256 if downloaded), builds the frontend bundles, installs `backend/requirements.txt`, and runs `python backend/manage.py collectstatic --noinput`.

On Windows (local production-like verification):
```powershell
npm.cmd --prefix client ci
npm.cmd --prefix client run build
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\python.exe backend\manage.py collectstatic --noinput
```

---

## 6. Backend Start Command

**Linux (Render / Railway / Gunicorn):**
```bash
gunicorn --chdir backend --config gunicorn.conf.py config.wsgi:application
```
`backend/gunicorn.conf.py` uses `gthread` workers (`WEB_CONCURRENCY=2`, `GUNICORN_THREADS=4`), binds `0.0.0.0:$PORT` when `PORT` is set (`127.0.0.1:8000` otherwise), respects `FORWARDED_ALLOW_IPS`, and scrubs the private operator route from Gunicorn access/error logs.

**Windows (local production-like WSGI server):**
```powershell
cd backend
..\.venv\Scripts\python.exe -m waitress --listen=127.0.0.1:8000 config.wsgi:application
```
*(Behind Caddy on Windows/Linux with Waitress: `--trusted-proxy=127.0.0.1 --trusted-proxy-headers="x-forwarded-proto x-forwarded-for"`.)*

Never use `manage.py runserver` in production.

---

## 7. Frontend Build Command

```bash
npm --prefix client ci && npm --prefix client run build
```
On Windows PowerShell:
```powershell
npm.cmd --prefix client ci
npm.cmd --prefix client run build
```
This runs `tsc --noEmit`, builds the public SPA into `client/dist/`, and builds the isolated Operator Portal bundle into `backend/private-dist/` (`sourcemap: false` on both).

---

## 8. Frontend Deployment Configuration (Vercel + Rewrites)

### Deploying to Vercel (`client/`)
1. In **Vercel -> Add New Project**, import your GitHub repository.
2. Configure the project:
   - **Root Directory**: `client`
   - **Framework Preset**: `Vite`
   - **Build Command**: `npm run typecheck && npx vite build --configLoader native`
   - **Output Directory**: `dist`
3. Deploy Render first to get your backend URL (e.g. `https://udhari-api.onrender.com`), then update `client/vercel.json` to proxy `/api/*` and `/static/*` through Vercel so cookies stay first-party:
   ```json
   "rewrites": [
     { "source": "/api/:path*", "destination": "https://udhari-api.onrender.com/api/:path*" },
     { "source": "/static/:path*", "destination": "https://udhari-api.onrender.com/static/:path*" },
     { "source": "/(.*)", "destination": "/index.html" }
   ]
   ```
4. On Render, set:
   - `FRONTEND_URL=https://your-app.vercel.app`
   - `CSRF_TRUSTED_ORIGINS=https://your-app.vercel.app,https://udhari-api.onrender.com`
   - `ALLOWED_HOSTS=udhari-api.onrender.com`
   - `CORS_ALLOWED_ORIGINS=` *(empty when using `vercel.json` rewrites)*
   - `SESSION_COOKIE_SAMESITE=Lax`, `CSRF_COOKIE_SAMESITE=Lax`
5. *(Alternative without editing `vercel.json`)*: Set `VITE_API_BASE_URL=https://udhari-api.onrender.com` in Vercel Environment Variables, and on Render set `CORS_ALLOWED_ORIGINS=https://your-app.vercel.app`, `SESSION_COOKIE_SAMESITE=None`, `CSRF_COOKIE_SAMESITE=None`. Note that Safari ITP may block third-party cookies in direct cross-origin mode; `vercel.json` rewrites are strongly recommended.
6. **Platform Operator Portal URL**: Always access the Operator Portal directly on the Render backend origin (`https://udhari-api.onrender.com/api/<OPERATOR_ROUTE>/sign-in`) so `SameSite=Strict` and strict origin checking remain enforced.

### Alternative: Single-Origin Render / Caddy
- If serving the SPA directly from Render (`SERVE_SPA=1`), `config/urls.py` serves `client/dist/` directly on the same origin.
- If using Caddy (`infra/Caddyfile`, `SERVE_SPA=0`), Caddy serves `client/dist/` and `backend/staticfiles/`.

---

## 9. Database Migration Procedure

1. **Before running migrations in production**, create and verify a backup (`scripts/backup_db.py` or Render snapshot).
2. Preview pending migrations:
   ```bash
   python backend/manage.py migrate --plan
   python backend/manage.py makemigrations --check --dry-run
   ```
3. Run production deploy checks:
   ```bash
   PRODUCTION=1 python backend/manage.py check --deploy --fail-level ERROR
   ```
4. Apply migrations safely:
   ```bash
   python backend/manage.py migrate --noinput
   ```
   On Render paid plans, `render.yaml` configures `preDeployCommand: python backend/manage.py migrate --noinput` automatically.
   **Never** run `seed_dev` in production (`PRODUCTION=1` blocks it automatically).

---

## 10. Static-File Configuration

- Django static assets (`drf-yasg` Swagger UI and `ledger/docs.js`) are collected into `backend/staticfiles` via `python backend/manage.py collectstatic --noinput`.
- **WhiteNoise** (`whitenoise.middleware.WhiteNoiseMiddleware` + `CompressedStaticFilesStorage`) serves `/static/*` directly from Django with gzip/brotli compression and proper headers without `--insecure` or `DEBUG=True`.
- If using Caddy (`infra/Caddyfile`), Caddy serves `/static/*` directly from `UDHARI_STATIC_ROOT`.

---

## 11. Custom Domain Configuration

1. In Render (**Settings -> Custom Domains**), add your domain (e.g., `udhari.example.com`).
2. Add the DNS `CNAME` / `ALIAS` record at your DNS registrar as instructed by Render.
3. Update environment variables in Render:
   - `ALLOWED_HOSTS=udhari.example.com` (include `.onrender.com` host if needed during cutover)
   - `CSRF_TRUSTED_ORIGINS=https://udhari.example.com`
   - `FRONTEND_URL=https://udhari.example.com`
   - `BACKEND_URL=https://udhari.example.com`
4. Redeploy / restart the service and confirm TLS certificate issuance.

---

## 12. HTTPS Configuration

- TLS is terminated at the edge by Render / Railway / Caddy.
- `PRODUCTION=1` enforces:
  - `SECURE_SSL_REDIRECT = True` (exempting `/healthz`)
  - `SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')` (via `TRUST_PROXY_SSL_HEADER=1`)
  - `SESSION_COOKIE_SECURE = True` and `CSRF_COOKIE_SECURE = True`
  - `SECURE_HSTS_SECONDS = 31536000` and `SECURE_HSTS_INCLUDE_SUBDOMAINS = True`
- Enable `SECURE_HSTS_PRELOAD=1` only after verifying HTTPS on the apex domain and all subdomains.

---

## 13. CSRF and CORS Configuration

- **Same-origin (default & recommended)**:
  - Keep `CORS_ALLOWED_ORIGINS` empty (`""`) and `VITE_API_BASE_URL` empty (`""`).
  - Set `CSRF_TRUSTED_ORIGINS=https://your-domain.com`.
  - Every API write reads `csrftoken` from the cookie and sends `X-CSRFToken`.
- **Separate origin (only if unavoidable)**:
  - Set `CORS_ALLOWED_ORIGINS=https://app.example.com` and build frontend with `VITE_API_BASE_URL=https://api.example.com`.
  - Set `SESSION_COOKIE_SAMESITE=None` and `CSRF_COOKIE_SAMESITE=None` (HTTPS required).
  - **Limitation**: Safari ITP / third-party cookie blocking may still block cross-site cookies, and the Platform Operator Portal (`SameSite=Strict`, `/api/<OPERATOR_ROUTE>/`) strictly rejects cross-origin requests. Same-origin is strongly preferred.

---

## 14. Super Admin (Platform Operator) Configuration

- Legacy Django Admin (`/admin/`) is disabled and always returns `404`.
- There is **no public admin registration**. Operators are provisioned strictly from an interactive trusted shell connected to the production database:
  ```bash
  python backend/manage.py platform_admin create ops.lead
  python backend/manage.py platform_admin location
  ```
- Restrict operator access to trusted corporate/VPN CIDRs via `OPERATOR_NETWORKS` where possible.
- Schedule `expire_recoveries` every 5 minutes (Render Cron Job, Linux cron, or Windows Task Scheduler):
  ```bash
  python backend/manage.py expire_recoveries
  ```

---

## 15. TOTP Setup

1. Run `python backend/manage.py platform_admin create <username>` (or `platform_admin totp <username>` to rotate TOTP).
2. Enter a 6–10 character operator password at the hidden prompts.
3. Open your authenticator app (e.g., Google Authenticator, Aegis, 1Password), add a time-based (TOTP) 6-digit 30-second account named **Udhari Operations**, and enter the displayed Base32 setup key.
4. Enter the current 6-digit code at the terminal prompt to complete enrollment.
5. Wait for the **next** 30-second timestep before signing in at the private URL (`location`) in a separate browser profile (TOTP replay protection rejects reusing the enrollment code).
6. Keep the host clock NTP-synchronized. Lifecycle commands: `password`, `totp`, `disable`, `restore`.

---

## 16. Database Backup and Restoration

- **Targets**: RPO <= 24 hours, RTO <= 4 hours.
- **Automated Provider Backups**: Enable daily automated snapshots on Render Managed PostgreSQL (`basic-256mb`+ plan).
- **Manual / Scripted Encrypted Backups**:
  Generate a backup encryption key (`Fernet.generate_key()`) and store it separately from backups and `DJANGO_SECRET_KEY`:
  ```bash
  export BACKUP_ENCRYPTION_KEY="YOUR_FERNET_BACKUP_KEY"
  python scripts/backup_db.py
  ```
  `scripts/backup_db.py` executes `pg_dump -Fc --no-owner --no-acl`, optionally encrypts with Fernet, and runs `pg_restore -l` to verify archive integrity before reporting success.
- **Retention**: Retain at least 7 daily, 4 weekly, and 3 monthly encrypted backups in access-controlled off-host storage.
- **Monthly Restore Rehearsal & Restoration Procedure**:
  1. Provision a clean empty PostgreSQL database (never overwrite production directly without testing first).
  2. Restore using:
     ```bash
     export BACKUP_ENCRYPTION_KEY="YOUR_FERNET_BACKUP_KEY"
     python scripts/restore_db.py .local/backups/udhari-YYYYMMDDTHHMMSSZ.dump.enc target_db_name
     ```
  3. Verify `django_migrations`, row counts, and ledger balance invariants (`share.amount_paise >= confirmed_sum`) and exercise login + group read on staging before promoting or cutting over.
- Always back up `DJANGO_SECRET_KEY` and `INVITE_KEY` in a separate secret vault; restoring DB data without those keys breaks invite decryption and recovery factor HMAC digests.

---

## 17. Monitoring, UptimeRobot Keep-Alive & Logging

- **Health & UptimeRobot Endpoints**:
  - **`GET/HEAD /livez`** -> `https://<your-render-service>.onrender.com/livez`  
    Returns `200 {"status": "ok"}` (`Cache-Control: no-store`) **without querying Neon PostgreSQL**. Add this URL to **UptimeRobot** (5-minute HTTP(S) check) so Render's free web service stays awake 24/7 while allowing Neon to scale to zero during idle periods (preserving your 100 CU-hours/month free quota).
  - **`GET/HEAD /healthz`** and **`GET/HEAD /api/v1/health`** -> `https://<your-render-service>.onrender.com/healthz`  
    Executes `SELECT 1` against Neon PostgreSQL and returns `200 {"status": "ok"}` or `503 {"status": "unavailable"}` (`Cache-Control: no-store`, zero internal details exposed). Use for deploy verification or less-frequent DB health checks.
- **Log Streams**:
  - `udhari.request`: request UUID (`X-Request-ID`), actor UUID, HTTP method, route (`private-operations` redacted), status code, duration ms.
  - `udhari.security`: login failures/successes, registrations, password changes, recovery verifications/resets, CSRF failures, rate limits (`ip`, `request_id`, no passwords/codes/answers).
  - `django.request` / `django.security` / `django.db.backends`: 4xx/5xx warnings, security errors, database errors.
  - `PrivateAccessLog` + `gunicorn.conf.py` `_ScrubOperatorPath`: scrubs the private operator route from logs.
- **Database Audit Trails**:
  - `ledger_audit` records all financial state transitions.
  - `operations_securityevent` is protected by a PostgreSQL append-only trigger (`guard_security_event`).
- **What to Monitor**:
  - HTTP 5xx spikes, `/healthz` failures, PostgreSQL CPU/storage/connection count, sudden spikes in `429` rate limits, `login_failed`, `recover_verify_failed`, and `origin_denied` / `access_denied` security events.

---

## 18. Production Smoke Tests

Run these checks immediately after deploying (against your live `https://your-domain.com` URL):

1. **Health & TLS**:
   - `curl -fsS -I https://your-domain.com/healthz` -> `200 OK`, `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Cache-Control: no-store`.
   - `curl -s -o /dev/null -w "%{http_code}\n" http://your-domain.com/` -> `301` redirect to `https://`.
2. **SPA & Static Assets**:
   - Open `/` in desktop and mobile browsers -> landing page renders cleanly without console errors.
   - Navigate directly to `/login` and `/nonexistent-route` and hard-refresh -> `/login` renders login, `/nonexistent-route` renders React 404 page.
   - Open `/api/docs/` -> Swagger UI loads `/static/ledger/docs.js` and `/api/openapi.json` (`200 OK`).
3. **Boundary & 404 Checks**:
   - `curl -s -o /dev/null -w "%{http_code}\n" https://your-domain.com/admin/` -> `404`.
   - `curl -s https://your-domain.com/api/v1/nonexistent` -> `404` JSON `{"code":"not_found",...}`.
4. **End-to-End Authenticated Ledger Flow** (with a dedicated test account):
   - Register -> receive one-time recovery code -> refresh dashboard -> session persists (`HttpOnly` cookie, `Secure`, `SameSite=Lax`).
   - Create group -> join with second test account -> add expense -> confirm payer-only repayment rule (non-payer rejected with `403`, payer confirms) -> export CSV & PDF.
5. **Operator Portal** (in an incognito / separate browser profile):
   - Open `https://your-domain.com` + `platform_admin location` -> sign in with operator password + fresh TOTP code -> verify Overview & Security activity load.

---

## 19. Rollback Instructions

1. **Application Rollback (Code / Release)**:
   - On Render: open **Events / Deploys** -> select the last known-good deploy -> click **Rollback to this deploy** (note: Rollback only reverts application code/build, not database migrations).
   - Check migration compatibility: if the failed release applied new schema migrations that are incompatible with the previous release, put the app in maintenance / drain writes first and restore the pre-deploy database snapshot.
2. **Database Rollback (When Schema/Data Recovery Is Needed)**:
   - Stop/scale down web workers so no concurrent writes occur.
   - Restore the pre-migration verified backup using `scripts/restore_db.py` (or Render point-in-time recovery / snapshot restore).
   - Verify `python backend/manage.py migrate --plan` matches the rolled-back code release.
   - Reconcile any valid ledger activity recorded between the backup timestamp and incident window before reopening traffic.

---

## 20. Common Deployment Errors and Solutions

| Symptom | Cause | Solution |
| --- | --- | --- |
| Infinite `301` redirect loop on HTTPS | `SECURE_SSL_REDIRECT=1` without `SECURE_PROXY_SSL_HEADER` or Gunicorn untrusted proxy IP | Ensure `TRUST_PROXY_SSL_HEADER=1` (default in `PRODUCTION=1`) and `FORWARDED_ALLOW_IPS=*` on Render/Railway (or `127.0.0.1` behind local Caddy). |
| `403 origin_denied` on Operator Portal or `403 csrf` on API writes | `CSRF_TRUSTED_ORIGINS` missing exact `https://` origin, or Django seeing `request.scheme == 'http'` | Set exact `CSRF_TRUSTED_ORIGINS=https://your-domain.com` and verify `TRUST_PROXY_SSL_HEADER=1` + `FORWARDED_ALLOW_IPS`. |
| `DisallowedHost` (`400 Bad Request`) | Public domain missing from `ALLOWED_HOSTS` | Add exact hostname(s) to `ALLOWED_HOSTS`. |
| `404` on `/static/ledger/docs.js` or broken `/api/docs/` | `collectstatic` not run or WhiteNoise missing | Ensure `scripts/build.sh` runs `python backend/manage.py collectstatic --noinput` and `whitenoise` is installed. |
| `404` on `/` or `/dashboard` in Render/Railway | `SERVE_SPA=0` or `client/dist` not built | Ensure `SERVE_SPA=1` (default when `PRODUCTION=1`) and `npm --prefix client run build` generated `client/dist/`. |
| Global `429 Too many attempts` affecting unrelated users | `REMOTE_ADDR` is the load balancer IP instead of client IP | Set `FORWARDED_ALLOW_IPS=*` in Gunicorn behind Render/Railway proxy (or `--trusted-proxy` in Waitress behind Caddy). |
| Operator portal returns `404` at valid URL | Browser already holds a regular `sessionid` login cookie, IP not in `OPERATOR_NETWORKS`, or `private-dist` not built | Open in an isolated/incognito browser profile, verify `OPERATOR_NETWORKS`, and ensure `npm --prefix client run build:portal` populated `backend/private-dist`. |
| Operator TOTP fails on valid code | Host clock drift or reusing enrollment timestep | Synchronize server/device NTP clocks and wait for the next 30-second code after `platform_admin create`. |
| `KeyError: 'DATABASE_PASSWORD'` on startup | Neither `DATABASE_URL` nor `DATABASE_PASSWORD` is set | Set `DATABASE_URL` from managed PostgreSQL (or `DATABASE_PASSWORD` for explicit fields). |
| `RuntimeError: Set a strong DJANGO_SECRET_KEY` | `DJANGO_SECRET_KEY` missing or < 40 characters | Generate a >= 64-byte random secret and set it in the hosting dashboard. |
