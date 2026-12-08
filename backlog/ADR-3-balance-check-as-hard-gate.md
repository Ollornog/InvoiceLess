---
id: ADR-3
type: Decision
title: The balance check is a hard gate for every statement reader
status: erledigt
tags: [architecture]
created: 2026-12-08
---

# ADR-3 - The balance check is a hard gate for every statement reader

## Context
PDF statements are read with layout rules (and maybe an AI model later); a rule that misses a line or
misreads an amount fails silently. A month with one missing transaction would look complete.

## Options
- Trust the reader and let the person spot errors.
- **Check the arithmetic:** opening balance plus the sum of all transactions must equal the closing balance.

## Decision
**Balance check for every reader and every statement**, exact to the cent with `Decimal`. A statement that
fails is not imported at all, and the reason (expected, found, difference) is shown.

## Consequences
- Readers must extract the balances, not only the transactions.
- A format without balances (some CSV exports) needs the person to confirm the total instead.
