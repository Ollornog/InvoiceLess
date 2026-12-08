---
id: T-20
type: Task
title: Browser test of the click-through
status: offen
milestone: M-1
points: 3
sprint: S1
tags: [ui, tests]
created: 2026-12-08
---

# T-20 - Browser test of the click-through

A headless browser (Playwright, own origin only) runs the demo flow: demo statement, open a transaction,
confirm a suggestion, assign by hand with shares, mark a receipt missing, look at "Paperless writes", in
English and German. Catches what the HTTP test client cannot see: the script, layout breaks, the CSP in a
real browser.

**Done when:** the browser test runs in CI on every pull request.
