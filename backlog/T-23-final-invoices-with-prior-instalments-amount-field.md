---
type: Task
title: 'Final invoices with prior instalments: amount field holds the gross total, matching uses the remaining
  amount due'
status: offen
points: 3
sprint: S1
id: T-23
milestone: M-1
created: '2026-12-08'
---
# T-23 — Final invoices with prior instalments: amount field holds the gross total, matching uses the remaining amount due

PO 2026-12-08: the amount field holds the invoice total (gross). Final or annual invoices list instalments already paid and a remaining amount (e.g. gross 149.21, paid 130.00, due 19.21); the bank debit equals the remaining amount. Matching must read the due amount from the document (content or a separate field) and treat total minus instalments as a match reason.
