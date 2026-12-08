---
id: T-8
type: Task
title: Confirmation writes to Paperless, once and traceably
status: erledigt
milestone: M-1
points: 5
sprint: SA
tags: [paperless, matching]
created: 2026-12-08
---

# T-8 - Confirmation writes to Paperless, once and traceably

Confirming an allocation writes the paid-on date, swaps the status tag and adds the statement document to
the document link field, for every invoice of the allocation. Idempotent (a repeat writes nothing new),
recorded locally (who, when, what), no parallel resubmission after a timeout.

**Done when:** tested against the stand-in, including a timeout and a repeat.
