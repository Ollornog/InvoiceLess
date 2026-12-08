---
id: ADR-2
type: Decision
title: A separate service next to Paperless
status: erledigt
tags: [architecture]
created: 2026-12-08
---

# ADR-2 - A separate service next to Paperless

## Context
Paperless-ngx has no plugin point for pages or workflows of this kind, and payment matching is accounting,
not document management. The document classifier next to Paperless is a different job.

## Options
- A Paperless plugin or upstream feature: no plugin point, upstream unlikely.
- Part of the document classifier: couples two products that installations need separately.
- **A separate service** that talks to the Paperless REST API with a token, behind the same forward-auth gateway.

## Decision
**Separate service.** Paperless stays the document store; InvoiceLess keeps its transactions in its own
SQLite file and writes only match results to Paperless. The classifier may link to it; there is no code
dependency.

## Consequences
- Each installation switches InvoiceLess on or off on its own.
- Bank data stays out of Paperless except for the statement documents and the match results.
