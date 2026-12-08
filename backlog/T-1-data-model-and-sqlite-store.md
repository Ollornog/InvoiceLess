---
id: T-1
type: Task
title: "Data model and SQLite store: statement, transaction, suggestion, allocation"
status: in-arbeit
milestone: M-1
points: 5
sprint: SA
tags: [model, storage]
created: 2026-12-08
---

# T-1 - Data model and SQLite store: statement, transaction, suggestion, allocation

Dataclasses for statement, transaction, suggestion and allocation, money as `Decimal`, and a SQLite store
with a schema of its own (no ORM). Duplicate transactions across overlapping statements are recognised by a
key (account IBAN, booking date, amount, reference or end-to-end id). Rejected suggestions are remembered.
A transaction also carries its receipt state (open, allocated, receipt missing, no receipt needed).

**Done when:** the store round-trips every entity, rejects duplicates, and the tests cover it (mutation as evidence).
