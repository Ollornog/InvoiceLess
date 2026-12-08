---
id: T-2
type: Task
title: Paperless client with configurable field and tag mapping
status: erledigt
milestone: M-1
points: 5
sprint: SA
tags: [paperless, config]
created: 2026-12-08
---

# T-2 - Paperless client with configurable field and tag mapping

A small Paperless REST client (token from the environment) and a mapping from purposes to the names or ids
of one installation: invoice document types, amount, invoice number, IBAN, paid-on, statement link
(document link field), open and paid tags, statement document type. Names are resolved against the API at
start; a missing or wrongly typed field is a clear error, not a silent skip. Reads open invoices; writes a
confirmation (paid-on date, tag swap, merged document link) without touching other fields.

**Done when:** tested against a local stand-in for Paperless, including pagination, a missing field, a wrong
field type and the merge of an existing document link.
