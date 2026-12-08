---
id: T-4
type: Task
title: "Matching engine: score, reasons, one payment to several invoices"
status: erledigt
milestone: M-1
points: 8
sprint: SA
tags: [matching]
created: 2026-12-08
---

# T-4 - Matching engine: score, reasons, one payment to several invoices

Score candidate invoices per transaction and explain the score: exact amount, invoice number in the
remittance text, counterparty IBAN equals the invoice IBAN, counterparty name similar to the correspondent
(fuzzy), date within a window. One payment can settle several invoices (a subset whose sum is the amount,
bounded search); payment advices can add invoice numbers. Only suggestions, never an automatic match.

**Done when:** the tests cover each reason on its own, the 1-to-n case, ties and the absence of any candidate,
and every score is reproducible from its reasons.
