---
id: T-19
type: Task
title: Payment advices as matching hints
status: offen
milestone: M-1
points: 3
sprint: S2
tags: [matching, paperless]
created: 2026-12-08
---

# T-19 - Payment advices as matching hints

A payment advice (a document of its own type in Paperless) lists the invoice numbers a collective transfer
pays. Read advices of the configured type, match them to a transaction by amount and date, and use their
invoice numbers as an additional reason for the group suggestion.

**Done when:** a collective transfer with an advice is suggested with the advised invoices, tested against the
Paperless stand-in.
