# Security Policy

## Reporting a Vulnerability

Do not create public issues for vulnerabilities. Send a concise report with reproduction steps, impact, affected endpoint/version, and suggested mitigation to the project security contact. Rotate exposed credentials immediately.

## Operational Baseline

- Use TLS at the reverse proxy and set `DJANGO_DEBUG=false` in production.
- Generate a high-entropy `DJANGO_SECRET_KEY`; changing it invalidates encrypted webhook secret ciphertexts, so rotate through a planned re-encryption migration.
- Restrict `CORS_ALLOWED_ORIGINS` to trusted dashboard origins.
- Place the worker on a dedicated runner host with a constrained Docker socket and outbound egress policy.
- Persist actor outputs in a private bucket only, enforce retention policies, and run backup restore exercises.
- Review audit logs, failed-run patterns, quota alerts, webhook delivery failures, and dependency alerts.

## Out of Scope by Design

Noxus does not implement CAPTCHA solving, login automation, authentication wall traversal, anti-bot evasion, proxy rotation for bypass purposes, or collection of non-public data.

