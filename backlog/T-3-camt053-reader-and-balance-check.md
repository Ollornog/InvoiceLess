---
id: T-3
type: Task
title: CAMT.053 reader with balance check
status: erledigt
milestone: M-1
points: 5
sprint: SA
tags: [import, camt]
created: 2026-12-08
---

# T-3 - CAMT.053 reader with balance check

Read CAMT.053 (camt.053.001.02 up to .08) with a hardened XML parser: statements, balances (opening and
closing booked balance), entries with amount, sign, booking and value date, counterparty name and IBAN,
remittance text (unstructured and structured creditor reference), end-to-end id. The balance check is the
hard gate for every reader: opening balance plus the sum of the entries must equal the closing balance,
otherwise nothing is imported.

**Done when:** synthetic example files (several versions, batch entries, credit and debit, a broken balance)
are read correctly and a broken balance is rejected with its reason.
