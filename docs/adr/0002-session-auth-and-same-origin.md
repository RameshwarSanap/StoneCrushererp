# ADR-0002: Same-Origin Server-Side Session Authentication

- **Status:** Accepted (Phase 0)
- **Date:** 2026-12-26

## Context
Browser-stored JWTs (`localStorage`) expose long-lived bearer tokens to any XSS vulnerability and complicate immediate revocation after password change or employee termination.

## Decision
Deploy frontend and `/api/v1/` API on the **same origin** via Nginx and use **Django server-side sessions** with:
- `HttpOnly`, `SameSite=Lax`, and `Secure` (production) cookies
- CSRF protection (`csrftoken` + `X-CSRFToken`)
- Session rotation on login/MFA elevation
- Immediate server-side revocation on logout, password change, or user deactivation

## Consequences
- **Positive:** Strong XSS token theft resistance, instant revocation, aligns with OWASP ASVS L2.
- **Trade-off:** Requires same-origin proxy configuration (Nginx in prod, Vite dev proxy locally) and CSRF header handling in the API client.
