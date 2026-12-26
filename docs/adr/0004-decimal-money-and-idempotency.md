# ADR-0004: Decimal Arithmetic & Idempotency for Sensitive Mutations

- **Status:** Accepted (Phase 0)
- **Date:** 2026-12-26

## Context
Binary floating-point arithmetic introduces rounding errors in currency/quantities (e.g., `0.1 + 0.2 != 0.3`), and flaky plant internet connections cause retries/double-clicks during payment recording and dispatch approval.

## Decision
1. All currency, rate, and quantity calculations use Python `Decimal` (`ROUND_HALF_UP`) and PostgreSQL `NUMERIC(14,2)` (money), `NUMERIC(14,4)` (unit rates), `NUMERIC(14,3)` (quantities).
2. All sensitive mutation endpoints require an `Idempotency-Key` header persisted in `idempotency_keys` (`UNIQUE(organization_id, scope, key)`) along with a request payload hash.
3. Matching replays return the original response without re-executing side effects; mismatched payloads return `409 Conflict`.

## Consequences
- **Positive:** Exact rupee/paise accuracy and safe retries over unreliable networks.
- **Trade-off:** Frontend mutation callers must generate and reuse a UUIDv4 `Idempotency-Key` per logical user action.
