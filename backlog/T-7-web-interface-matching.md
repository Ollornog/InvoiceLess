---
id: T-7
type: Task
title: "Web interface: transactions left, suggestions right"
status: erledigt
milestone: M-1
points: 13
sprint: SA
tags: [ui]
created: 2026-12-08
---

# T-7 - Web interface: transactions left, suggestions right

FastAPI web interface behind the forward-auth gateway: upload a statement, list of transactions on the left,
suggestions with score and reasons on the right, confirm, reject, assign several invoices to one payment,
mark "no receipt needed". ViewModel, components and tokens from the shared design system (vendored, nothing
loaded from third parties), English with a German translation, strict CSP.

**Done when:** a month can be matched end to end against the Paperless stand-in, browser test included.

**State 2026-12-08:** built (PR "web interface"); end-to-end tests with the HTTP test client against the Paperless
stand-in, screenshots checked by hand. A real browser test is T-20.
