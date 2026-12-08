# Security Policy

<b>English</b> · <a href="i18n/SECURITY.de.md">Deutsch</a>
<br /><br />

## Reporting a vulnerability

Please report privately through GitHub's
[private vulnerability reporting](https://github.com/Ollornog/InvoiceLess/security/advisories/new)
or by mail to mail@ollornog.de, not in a public issue. You get a first reply within 14 days. Fixes go
into a new release; the advisory is published once a fixed version exists.

## Supported versions

Only the latest release gets fixes. Before the first release (0.x work in progress) there is nothing
to support yet; reports are still welcome.

## Design decisions worth knowing

- **Behind a gateway.** InvoiceLess has no login of its own; it is meant to run behind a forward-auth
  gateway and must not be exposed without one.
- **Secrets come from the environment.** The Paperless API token is read from `PAPERLESS_TOKEN`, never
  from the configuration file, and never written to logs.
- **Statements are untrusted input.** XML is parsed without external entities or entity expansion;
  a statement whose balances do not add up is rejected as a whole.
- **Bank data stays local.** Transactions live in a local SQLite file; only match results (date, link
  to the statement document, status tag) are written to Paperless. No cloud service is contacted
  unless an optional AI extraction is switched on.
- **No write without confirmation.** Matching only suggests; a person confirms every write.

## Not in scope

Paperless-ngx itself (report there), the gateway in front of InvoiceLess, and anything a user with
access to the server and its files can do by design.

<br /><br />
<p align="right"><img src="docs/invoiceless.png" alt="InvoiceLess" width="60" height="60"></p>
