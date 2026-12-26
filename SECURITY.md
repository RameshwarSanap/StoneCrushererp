# Security Policy — StoneCrusher ERP

## Supported Versions

This repository is currently in active pre-release development (Phase 0).

## Reporting a Vulnerability

If you discover a security vulnerability, **do not** open a public GitHub issue containing exploit details.

Report privately to the project maintainer/security owner with:
- Affected component/endpoint
- Steps to reproduce or proof of concept
- Potential impact assessment

## Core Security Principles

- Deny-by-default RBAC with backend object-level org/plant isolation
- Server-side session authentication (no bearer tokens in `localStorage`)
- Argon2id password hashing and MFA support for privileged accounts
- Zero plaintext secrets in source control
- No claim of being "vulnerability-free" — findings and residual risks are tracked transparently in [SECURITY_REVIEW.md](SECURITY_REVIEW.md)
