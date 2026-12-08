---
id: ADR-4
type: Decision
title: Paperless field and tag names are configuration, not code
status: erledigt
tags: [architecture]
created: 2026-12-08
---

# ADR-4 - Paperless field and tag names are configuration, not code

## Context
Every Paperless installation names its document types, custom fields and tags differently, and in its own
language. The first installation already has fields for amount, invoice number, IBAN and paid-on date.

## Options
- Create fixed fields on start: collides with existing fields and names.
- **A mapping per installation** from purpose to name or id, resolved against the API.

## Decision
**Mapping in a configuration file**, purposes fixed in code, names and ids per installation. Optional
purposes (for example the tag swap) can be left out; required ones fail early with a clear message.

## Consequences
- No hard-wired name anywhere in the code; tests run with made-up names.
- A renamed field in Paperless is a configuration change, not a release.
