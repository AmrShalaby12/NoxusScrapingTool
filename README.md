# Noxus Scrape Cloud

> A self-hostable, multi-tenant workspace for compliant web collection, structured datasets, and auditable LinkedIn profile refresh workflows.

Noxus brings browser-assisted collection, isolated Actor runs, datasets, scheduling, webhooks, and organization controls into one product. It is designed for teams that need a practical operating layer around approved data collection—not a folder of disconnected scripts.

![Noxus dashboard](docs/screenshots/dashboard.png)

## Highlights

- Multi-tenant organizations, members, roles, API keys, plans, and usage views.
- Marketplace-style Actor catalog with discovery, reviews, categories, trending and popularity signals.
- Isolated Actor execution with local development and Docker-backed production modes.
- Datasets with JSON, CSV, and XLSX exports.
- Browser-assisted LinkedIn job, people, and profile workflows.
- Data Refresh queues for importing profile URLs, detecting field-level changes, approval workflows, and resuming unfinished work.
- A local persistent Chromium collector: sign in once in a dedicated browser window, then collect visible LinkedIn profile fields without browser extensions or copy/paste.
- Schedules, signed webhooks, audit logs, API keys, rate limits, and organization isolation.

## Product tour

### Data Refresh

Import profile URLs directly, from CSV, or from JSON. Noxus canonicalizes LinkedIn profile URLs, deduplicates records, and keeps a durable per-contact queue. Each refresh captures only the values visible to the signed-in session and produces an auditable field-level diff.

![Data Refresh workspace](docs/screenshots/data-refresh.png)

The refresh flow supports:

- direct pasted LinkedIn links and chunked imports for large files;
- resume-safe task queues with pacing and daily limits;
- change policies: newest value wins, fill missing values only, or manual approval;
- local Chromium session setup with a manually completed LinkedIn sign-in;
- automatic collection of name, headline, location, bio, experience, education, and skills;
- erasure requests that clear stored values and audit values while preserving the erasure record;
- repeat passes over all contacts or only records older than a selected freshness threshold.

### Actors and datasets

Actors are versioned collector definitions with JSON input schemas, resource limits, run history, logs, and datasets. Noxus ships with reference Actors for website metadata, HTTP JSON, business directories, LinkedIn profiles, LinkedIn jobs, and LinkedIn people searches.

Every successful run writes a dataset that can be inspected in the dashboard or exported as JSON, CSV, or XLSX.

### Workflow automation

- Create one-time or recurring schedules using cron expressions and time zones.
- Send signed webhooks when runs and datasets complete.
- Use API keys with explicit scopes for integration work.
- Track run, compute, dataset, storage, and proxy usage aggregates.

## Architecture

```text
Browser ──> Next.js dashboard ──> Django REST / Channels ──> PostgreSQL
                                      │              │
                                      │              ├── Redis / Celery
                                      │              ├── MinIO / S3 artifacts
                                      │              └── local or Docker Actor runner
                                      │
                                      └── Local Chromium profile for user-signed-in
                                          LinkedIn collection
```

## Tech stack

| Layer | Technology |
| --- | --- |
| Dashboard | Next.js 15, React 19, TypeScript, Tailwind CSS, TanStack Query |
| API | Django 5, Django REST Framework, Channels, SimpleJWT |
| Background work | Celery, Redis, django-celery-beat |
| Data | PostgreSQL in production, SQLite for local development, MinIO/S3 artifacts |
| Browser collection | Playwright with a visible persistent Chromium profile |
| Operations | Docker Compose, Nginx, Prometheus metrics, structured logs |

## Quick start

### Docker

Prerequisites: Docker Desktop with the Linux engine, Docker Compose v2, and ports `3000`, `8000`, and `9001` available.

```powershell
Copy-Item .env.example .env
docker compose up --build
```

Open:

- Dashboard: `http://localhost:3000`
- API: `http://localhost:8000/api/v1`
- API docs: `http://localhost:8000/api/docs/`
- MinIO Console: `http://localhost:9001`

The seed command creates a disposable local administrator. Change default credentials before using any non-disposable environment.

### Local development without Docker

```powershell
Set-Location apps/api
python manage.py migrate
python manage.py seed_demo
python manage.py runserver 8000
```

In a second terminal:

```powershell
Set-Location apps/web
npm install
npm run dev -- -p 3000
```

Local mode uses SQLite, eager Celery execution, and files under `apps/api/local-output`. It is intentionally for development only.

## Local LinkedIn collection

The Data Refresh queue includes a local browser workflow inspired by an operator-controlled browser session:

1. Create or import a contact list containing `linkedin.com/in/...` profile links.
2. Create a refresh queue and select **Set up LinkedIn session**.
3. A dedicated persistent Chromium window opens; sign in directly with LinkedIn there.
4. Select **Collect next profile** or enable **Keep going automatically**.
5. Noxus reads the profile fields that are visible to that local session and stores the resulting diff and dataset record.

The persistent browser profile lives locally under `apps/api/local-browser-profiles/refresh-local` by default. It is sensitive local browser state and must not be committed or shared.

The collector deliberately stops on sign-in walls, CAPTCHA, checkpoints, or other access restrictions. It does not store passwords, return cookies, rotate IP addresses, use stealth plugins, solve CAPTCHAs, or bypass platform controls.

## API overview

All organization-scoped endpoints require an access token and `X-Organization-ID` header.

```bash
# Login
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@noxus.local","password":"ChangeMe123!"}'

# Create a contact list
curl -X POST http://localhost:8000/api/v1/contact-lists \
  -H "Authorization: Bearer ACCESS_TOKEN" \
  -H "X-Organization-ID: ORGANIZATION_UUID" \
  -H "Content-Type: application/json" \
  -d '{"name":"Candidate database","legal_basis":"Recruitment records under a documented lawful basis.","retention_days":365}'
```

Useful endpoints:

| Endpoint | Purpose |
| --- | --- |
| `GET /api/v1/store` | Search and browse the Actor marketplace |
| `POST /api/v1/actors/{slug}/runs` | Start an Actor run |
| `GET /api/v1/runs/{id}/dataset` | Inspect the run dataset |
| `POST /api/v1/contact-lists/{id}/import` | Upsert contact records in chunks |
| `POST /api/v1/refresh-runs` | Create a refresh pass |
| `POST /api/v1/refresh-runs/{id}/local-session` | Prepare the local LinkedIn browser session |
| `POST /api/v1/refresh-runs/{id}/collect-local` | Collect the next queued profile locally |
| `GET /api/v1/refresh-runs/{id}/changes` | Read field-level change history |
| `POST /api/v1/contacts/{id}/erase` | Process an erasure request |

See [API examples](docs/API_EXAMPLES.md) and the interactive API documentation for the full surface.

## Security model

- Organization selection and membership checks scope every organization-owned query.
- Passwords are hashed with Argon2; JWT refresh rotation and logout blacklisting are enabled.
- API keys are stored as hashes; webhook secrets are encrypted.
- Public URL Actors reject private, link-local, reserved, and metadata-service targets.
- Docker Actor containers are non-root, resource limited, read-only where possible, and use isolated output volumes.
- Refresh lists require a documented legal basis, support retention periods, and support data erasure.

Read [SECURITY.md](SECURITY.md) and the [threat model](docs/THREAT_MODEL.md) before deployment.

## Quality checks

```powershell
# API
Set-Location apps/api
python manage.py check
pytest
ruff check .
mypy core config

# Web
Set-Location ../web
npm run test
npx tsc --noEmit
npx playwright test
```

## Repository layout

```text
apps/
  api/                 Django API, queue domain, local collector, tests
  web/                 Next.js dashboard and end-to-end tests
  actors/              Versioned collector definitions
docs/                  Architecture, threat model, API examples, screenshots
infra/                 Nginx and deployment compose configuration
```

## Responsible use

Noxus is intended for data you are authorized to access and process. You are responsible for complying with the applicable platform terms, privacy law, retention requirements, and data-subject obligations. The project intentionally does not include account credential capture, CAPTCHA solving, access-control bypass, anti-bot evasion, or proxy/IP rotation.

## License

No license has been declared yet. Add an explicit license before distributing or accepting external contributions.
