---
id: T-5
type: Task
title: PDF statement reader with one profile per bank layout
status: offen
milestone: M-1
points: 8
sprint: S1
tags: [import, pdf]
created: 2026-12-08
---

# T-5 - PDF statement reader with one profile per bank layout

Most statements arrive as digital PDF statements of the bank (no scans). Read the text layer (or the
content Paperless already extracted), and turn it into transactions with rules per bank profile (header,
column layout, date and amount formats, multi-line remittance text). The balance check of T-3 is the hard
gate. Banks appear only as generic profiles, examples are synthetic.

**Blocked until** the owner provides real example statements of the banks in use (they stay out of the
repository; tests use synthetic look-alikes).

**Done when:** each supported bank layout reads a month correctly and passes the balance check.
