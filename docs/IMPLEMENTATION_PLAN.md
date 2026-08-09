# Noxus Scrape Cloud Implementation Plan

## Phase 1: Foundation
- [x] Inspect repository and record an implementation plan.
- [x] Establish an empty-workspace monorepo layout, Docker Compose topology, and local environment contract.

## Phase 2: Identity, tenancy, and dashboard shell
- [x] Implement Django identity, organizations, memberships, JWT authentication, API-key hashing, audit records, and tenant permissions.
- [x] Build the responsive Next.js dashboard shell, authentication screens, organization switcher, and catalog workflow.

## Phase 3: Actors, runs, and storage
- [x] Define the Actor contract and three compliant reference actors.
- [x] Implement actor versions, JSON-schema validation, isolated Docker execution configuration, runs, logs, datasets, retry/cancel semantics, and object-storage abstraction.

## Phase 4: Operations experience
- [x] Implement run status/log APIs, dataset export, dashboards, actor launch form, and WebSocket run notifications.

## Phase 5: Automation, quotas, and administration
- [x] Implement schedules, signed webhooks, usage/quota checks, development billing provider, and platform-admin API surfaces.

## Phase 6: Hardening and delivery
- [x] Add security controls, CI, seed data, tests, docs, health/metrics endpoints, and local verification instructions.

## Design Decisions
- Tenant data is scoped through `X-Organization-ID`; membership is checked before serializers or querysets access organization-owned rows.
- Secrets and API keys are stored as one-way hashes. Raw API keys appear only in their creation response.
- Actor containers are non-root, capability-dropped, resource-capped, short-lived, and receive a named Docker volume only for their own output path.
- Public URL actors reject local, private, link-local, cloud-metadata, and unsupported URL targets before a request is made.

