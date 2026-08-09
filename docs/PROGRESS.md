# Progress

## Completed
- Scaffolded the monorepo and Docker Compose services: reverse proxy, web, API, worker, Redis, PostgreSQL, MinIO, and isolated actor runtime images built on demand.
- Implemented the API/domain model, tenant isolation hooks, reference actor contracts, React dashboard, automation APIs, seed data, test suites, CI, and security/deployment documentation.
- Added the Actor **Store**: `/store` landing with search, category chips, and the All Actors / Rising stars / Community shelves, plus `/store/all` with sorting, maintainer filtering, and pagination. Card statistics are derived from real `ActorRun` and `ActorReview` rows, never authored.
- Added **Job & talent search** (`/search`): one screen driving both LinkedIn search Actors, with job filters (date posted, experience level, employment type, workplace type, Easy Apply, sort) and talent filters (skills, company, connection degree), inline results, and JSON/CSV/XLSX export.
- Reworked the **user-mediated browser flow** so LinkedIn opens in a tab beside the Noxus tab, in the operator's own Chrome window and profile, instead of a separate Chromium. The same tab is reused for collection. The browser-capture API now covers profile, job, and people captures, and returns many records per capture.
- Added the **data refresh queue** (`/refresh`): chunked import with URL-based deduplication, per-contact task rows with checkpoint/resume, field-level diffs written to an audit trail, three merge policies, pacing and daily limits, `access_limited` pausing the whole queue, and erasure that clears values from the audit rows too.

## Verification Commands
- `Copy-Item .env.example .env`
- `python apps/api/manage.py check` - passed
- `pytest` from `apps/api` - passed: 50 tests
- `ruff check .` and `mypy core config` from `apps/api` - passed
- `npm run lint`, `npm run test`, and `npm run build` from `apps/web` - passed
- `npx playwright test` from `apps/web` - passed: 11 tests, including the extension loaded in real Chrome
- `docker compose config --quiet` - passed
- Local no-Docker mode: SQLite migrations, seed command, `GET /health`, and seeded-admin JWT login - passed
- Local no-Docker Actor smoke test: `website-metadata-collector` completed with status `succeeded` and one dataset record - passed
- Local Actor smoke tests: `business-directory-collector` and `http-json-collector` - passed with one dataset record each
- Store API smoke test against the dev database: shelves, category counts, search, sort, and derived statistics - passed
- Browser-capture API: job search start builds the LinkedIn facet URL, a 3-record capture writes 3 dataset items, and mismatched source URLs, wrong tokens, over-limit payloads, and replays are all rejected - passed

### Browser helper verified in real Chrome
`apps/web/e2e/browser-helper.spec.ts` loads the unpacked extension into a real
Chromium profile and asserts that the helper answers the dashboard's ping, that
the tab it opens is in the **same window at the dashboard tab's index + 1**, and
that a second search reuses that tab rather than stacking new ones. The task in
that test points at a local URL, so no request is made to LinkedIn.

## Known Limitations
- Full `docker compose up --build` runtime verification was not run because the local Docker Desktop Linux engine service is stopped (`//./pipe/dockerDesktopLinuxEngine` is unavailable).
- Local mode runs reference Actors as host processes and Celery tasks eagerly. It is development-only and deliberately does not claim container isolation, Redis queues, MinIO, or WebSocket fan-out.
- Docker egress controls are configurable in code but require a production network policy/firewall to enforce domain-level egress.
- The billing provider is intentionally a local mock; no live payment credentials are accepted.
- Collection against LinkedIn itself cannot be exercised in an automated test: it requires a real, user-present sign-in. The DOM selectors in `collectors.js` and the Actor `main.py` files are written against LinkedIn's current markup and will need revisiting when it changes. Everything either side of that step — URL construction, tab placement, token exchange, dataset writing — is covered by tests.
- The Store's community shelf is empty until an organization publishes a non-platform Actor. It shows an empty state rather than placeholder listings.
- Store card statistics reflect this deployment's own runs and reviews. They start near zero on a fresh install by design.
- The data refresh queue is user-present by design: one operator, one tab, one profile at a time. At the default pacing and daily cap it covers roughly 200 contacts per day, so it maintains a prioritized slice of a large database rather than sweeping all of it. Bulk refresh of a 200,000-record list requires a licensed data provider or an official LinkedIn API partnership; proxy rotation, IP cycling, and anti-bot evasion remain out of scope per [SECURITY.md](../SECURITY.md).
