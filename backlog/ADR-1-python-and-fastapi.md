---
id: ADR-1
type: Decision
title: Python with FastAPI instead of Go
status: erledigt
tags: [architecture]
created: 2026-12-08
---

# ADR-1 - Python with FastAPI instead of Go

## Context
New projects of this owner prefer Go or Rust; the language is decided per case. InvoiceLess sits next to
a Python document classifier for Paperless (FastAPI panel, Paperless client, release and test tooling) and
may later use the same optional AI extraction.

## Options
- **Go:** single binary, standard library covers HTTP and templates; but the web interface conventions,
  the shared design system adapter and the Paperless know-how of the neighbour project would be rebuilt.
- **Python (FastAPI):** the same stack as the neighbour project; parsers for bank formats and PDF text exist.

## Decision
**Python (>= 3.13) with FastAPI**, SQLite for state, few dependencies.

## Consequences
- The wheel (later a container image) is the artefact, not a single binary.
- Patterns of the neighbour project (Paperless client, panel shell, tests) can be reused by copying, without
  a code dependency between the two.
