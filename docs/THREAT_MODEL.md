# Threat Model

## Assets
- User accounts, refresh tokens, API-key hashes, webhook signing secrets, organization data, Actor input, logs, output datasets, and object-storage credentials.

## Trust Boundaries
1. Browser to reverse proxy.
2. Reverse proxy to dashboard/API.
3. API to PostgreSQL, Redis, MinIO, and Celery.
4. Worker to Docker Engine and untrusted Actor code.
5. Worker to third-party webhook endpoints and Actor egress destinations.

## Principal Threats and Controls

| Threat | Control |
| --- | --- |
| Cross-tenant object access | Active organization header, membership permission class, organization-filtered querysets, serializer/service checks, isolation tests. |
| Credential theft | Argon2, short access JWTs, refresh rotation/blacklist, API-key hashing, encrypted webhook secrets, raw API key shown once. |
| SSRF | Scheme/hostname validation, DNS resolution and non-public IP rejection, no credentials in URLs, URL count limits. |
| Malicious Actor breakout | Non-root user, dropped capabilities, no-new-privileges, read-only root filesystem, resource/PID limits, short-lived containers. |
| Excessive usage | Per-user/org throttles, run quota checks before enqueue, timeout/item limits, priority queue. |
| Webhook spoofing | HMAC SHA-256 payload signatures and recorded delivery status. |
| Secret disclosure in logs | Secret-key redaction and actor secret headers outside normal input/log payloads. |

## Residual Risks

Docker socket access is powerful; isolate the worker host and do not colocate it with sensitive workloads. DNS rebinding and destination-level policy require firewall/proxy enforcement beyond application validation. Users remain responsible for authorization, target terms, and applicable law.

