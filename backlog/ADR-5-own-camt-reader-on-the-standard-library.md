---
id: ADR-5
type: Decision
title: Own CAMT.053 reader on the standard library
status: erledigt
tags: [architecture, import]
created: 2026-12-08
---

# ADR-5 - Own CAMT.053 reader on the standard library

## Context
CAMT.053 is ISO 20022 XML. Python packages exist (`pycamt`, `bankstatementparser`), both young and of unchecked
quality, and the part InvoiceLess needs (balances, entries, parties, remittance) is small. The input is
untrusted: a statement file comes from an upload.

## Options
- A third-party CAMT package: one more dependency for little code, quality unknown.
- `defusedxml` plus own code: safe parsing, one dependency.
- **Standard library plus own code:** expat >= 2.4.1 (bundled with every supported Python) neither expands
  entities into a billion laughs nor fetches external entities; a document with a DTD is refused on top.

## Decision
**Own reader on `xml.etree.ElementTree`**, namespace-agnostic over the camt.053 versions, with an import-time
check of the expat version and a size limit.

## Consequences
- No runtime dependency for statements; tests cover v02 and v08 forms with synthetic files.
- New format variants (a bank's quirks) are fixed in this code, with a synthetic test per quirk.
