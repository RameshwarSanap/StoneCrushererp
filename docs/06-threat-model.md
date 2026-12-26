# Security Threat Model — StoneCrusher ERP

**Document ID:** SC-ERP-TM-001  
**Version:** 1.0 (Phase 0 Baseline)  
**Standards:** OWASP Top 10 (2021), OWASP API Security Top 10 (2023), OWASP ASVS Level 2  
**Methodology:** STRIDE per trust boundary and sensitive workflow.

---

## 1. Trust Boundaries

```mermaid
flowchart LR
    U["Untrusted Browser / Network"] -->|"TB1: TLS + Rate Limit + CSP"| N["Nginx Reverse Proxy"]
    N -->|"TB2: Session + CSRF + Schema Validation"| D["Django API / RBAC"]
    D -->|"TB3: Org/Plant Scope + Atomic Locks"| S["Service Layer"]
    S -->|"TB4: Parameterized ORM + Least-Priv Role"| P[("PostgreSQL")]
    S -->|"TB5: Scoped Keys + AuthZ Re-check"| R[("Redis / Celery")]
    S -->|"TB6: Type/MIME/Sig Check + Safe Name"| F[("Private File Storage")]
```

---

## 2. STRIDE Threat Register & Mitigations

| ID | Threat (Category) | OWASP Ref | Impact | Mitigation Control | Verification Test |
|---|---|---|---|---|---|
| T-01 | Cross-org or cross-plant IDOR/BOLA by mutating UUID (Info Disclosure / Tampering) | API1:2023 | Critical | Mandatory `organization_id` + `plant_id` queryset filtering; return `404`/`403`; UUIDs never treated as auth. | Security test AC-08 |
| T-02 | Privilege escalation / mass assignment (`role`, `is_superuser`, `status`) (Elevation) | API3:2023 | Critical | Explicit serializer allow-lists; deny-by-default permissions; Owner-only role assignment; reject self-approval. | Security test AC-07 |
| T-03 | Double-spend / duplicate salary payment via double-click or network retry (Tampering) | API6:2023 | Critical | Atomic DB transaction + required `Idempotency-Key` + unique constraint + `SELECT ... FOR UPDATE`. | Concurrency test AC-03, AC-12 |
| T-04 | Race condition causing negative inventory on concurrent dispatches (Tampering) | API6:2023 | Critical | Deterministic row lock on `stock_balances` + PostgreSQL `CHECK (quantity_on_hand >= 0)`. | Concurrency test AC-06 |
| T-05 | Brute force / credential stuffing against login & MFA (Spoofing) | A07 / API2 | High | Argon2id hashing, rate limits (`5/min`), account lockout/backoff, generic errors, TOTP MFA for Owners/Admins. | Security test (login throttle) |
| T-06 | Session hijacking / XSS token theft / CSRF (Spoofing / Tampering) | A03 / A07 | High | Server-side HttpOnly + SameSite + Secure cookies, no `localStorage` tokens, CSRF tokens, strict CSP, no `dangerouslySetInnerHTML`. | Header & CSRF tests |
| T-07 | Double-counting diesel expense or payroll advance recovery (Tampering / Financial) | Business Logic | High | Separate `tank_purchase` vs `internal_dispense`; `unique(source_type, source_id, posting_event)` on journals; `AdvanceRecovery` join table. | Integration test AC-10 |
| T-08 | Silent modification of historical payroll or finalized finance entries (Repudiation) | A09 | High | Immutable payroll snapshots; reversal-only finance/inventory ledgers; DB `REVOKE UPDATE, DELETE` on `audit_logs`. | Tests AC-09, AC-11 |
| T-09 | SQL / Command / Template Injection (Tampering) | A03 | Critical | Django ORM only; no raw SQL concatenation; no `eval`/`exec`/`shell=True`; auto-escaped templates. | Bandit / Semgrep |
| T-10 | Excel/CSV Formula Injection in exports (Tampering) | A03 | Medium | Neutralize cells starting with `=`, `+`, `-`, `@`, `\t`, `\r` in OpenPyXL/CSV exporters. | Unit test AC-15 |
| T-11 | Malicious file upload (SVG XSS, executable disguised as PDF, path traversal) | A04 | High | Allow-list extensions (`pdf`, `png`, `jpg`, `jpeg`), verify MIME + magic bytes, size limit, random UUID storage key outside web root, authorized streaming download, `X-Content-Type-Options: nosniff`. | Upload security test |
| T-12 | Cross-tenant Redis cache leak (Info Disclosure) | A01 | High | Prefix every cache key with `org:{id}:plant:{id}:scope:{hash}:`; never cache raw per-user sensitive responses without scope. | Unit test cache key builder |
| T-13 | Export / Celery job unauthorized access (Info Disclosure) | API1:2023 | High | Worker re-checks actor permissions; download endpoint checks `job.created_by == user` or Owner role in same org. | Security test AC-16 |
| T-14 | Sensitive data leak in logs or error responses (Info Disclosure) | A09 | Medium | Log scrubber redacts passwords, cookies, CSRF, secrets; custom DRF exception handler hides stack traces. | Error response & log test |
| T-15 | Unencrypted backups or committed secrets (Info Disclosure) | A02 / A05 | High | `.env` gitignored, `.env.example` placeholder-only, Gitleaks in CI, encrypted backup scripts. | Gitleaks + review |
| T-16 | Supply chain / vulnerable dependency (Vulnerable Components) | A06 | High | Pinned lock files; CI runs `pip-audit`, `npm audit`, `bandit`, `semgrep`, `trivy`. | CI security job |

---

## 3. Planned Security Tooling Pipeline

- **Static Analysis (SAST):** `bandit`, `semgrep`
- **Dependency Scanning (SCA):** `pip-audit`, `npm audit`
- **Secret Scanning:** `gitleaks`
- **Container Scanning:** `trivy` (when Docker image builds run in CI/Docker host)
- **Dynamic Testing (DAST):** OWASP ZAP baseline scan (Phase 10 against running staging stack)

---

## 4. Explicit Limitations & Residual Risks

1. **No Absolute Security Claim:** Technical controls reduce risk but cannot guarantee zero vulnerabilities; periodic penetration testing is recommended before full production exposure.
2. **Audit Log Immutability:** Application-level append-only + DB role `REVOKE` prevents tampering via the app, NOT by an infrastructure host root/DBA. Off-host write-once log forwarding is recommended for high-assurance production.
3. **Regulatory & Tax Compliance:** Technical support for GST fields, payroll deductions, and DPDP data minimization does **not** constitute legal, tax, labour-law, or DPDP Act compliance. Engage a qualified CA and legal counsel before live commercial rollout.
4. **File Antivirus Scanning:** ClamAV integration is optional/not enabled in local dev; enable malware scanning before allowing untrusted external document uploads in production.
5. **Re-authentication & MFA:** MFA is supported for privileged roles; hardware security keys (WebAuthn) are deferred to the post-v1 roadmap.
