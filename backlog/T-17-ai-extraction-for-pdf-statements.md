---
id: T-17
type: Task
title: Optional AI extraction for PDF statements
status: offen
milestone: M-2
points: 5
sprint: später
tags: [import, pdf, ai]
created: 2026-12-08
---

# T-17 - Optional AI extraction for PDF statements

For a bank layout without a rule profile, let an AI model extract the transactions from the statement text
(like the document classifier next to Paperless does), switched on per installation. The balance check stays
the hard gate: an extraction whose balances do not add up is discarded.

**Done when:** behind a switch, tested with recorded answers, balance check enforced.
