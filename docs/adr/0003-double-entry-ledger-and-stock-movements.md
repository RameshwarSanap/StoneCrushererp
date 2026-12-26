# ADR-0003: Append-Only Stock Movements & Balanced Double-Entry Ledger

- **Status:** Accepted (Phase 0)
- **Date:** 2026-12-26

## Context
Directly editing stock totals or overwriting finalized income/expense rows causes silent discrepancies, audit failures, and double-counted expenses (e.g., diesel purchased into tank and later dispensed).

## Decision
1. Inventory balances are **derived projections** (`StockBalance`) updated solely inside atomic transactions that append immutable `StockMovement` rows.
2. Core financial postings use **balanced double-entry** `JournalEntry` + `JournalLine` records (`SUM(debit) == SUM(credit)` verified in service layer and PostgreSQL deferred constraint trigger).
3. Uniqueness constraint `(source_type, source_id, posting_event)` prevents duplicate automated postings from payroll, fuel, sales, and maintenance.
4. Corrections create linked **reversal + adjustment** entries; finalized records are never deleted or overwritten.

## Consequences
- **Positive:** Complete auditability, reconcilable dashboard & reports, zero silent drift.
- **Trade-off:** Slightly higher schema and service complexity than naive mutable balance columns.
