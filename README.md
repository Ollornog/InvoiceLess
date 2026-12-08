<p align="center"><img src="docs/invoiceless.png" alt="InvoiceLess" width="250" height="250"></p>

<h1 align="center">InvoiceLess</h1>

<p align="center"><b>English</b> · <a href="i18n/README.de.md">Deutsch</a></p>

<p align="right">
<a href="https://github.com/Ollornog/InvoiceLess/actions/workflows/ci.yml"><img src="https://github.com/Ollornog/InvoiceLess/actions/workflows/ci.yml/badge.svg" alt="tests"></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-informational.svg" alt="License: MIT"></a>
<img src="https://img.shields.io/badge/python-3.13%2B-blue.svg" alt="Python 3.13+">
</p>

Match bank statement transactions against open invoices in
[Paperless-ngx](https://docs.paperless-ngx.com/), confirm the match, and let InvoiceLess write the
result back to Paperless. Transactions without a matching document end up on a "receipt missing" list.

> **Work in progress (0.x).** Nothing is released yet. The data model, the Paperless client, the
> CAMT.053 reader and the matching engine come first; the web interface and the PDF statement
> profiles follow. See [the backlog](backlog/README.md).

## What it does

- **Reads bank statements**: CAMT.053 (ISO 20022) files and, later, PDF statements of banks
  (one profile per bank layout) and CSV exports. A statement is only taken over when its balances
  add up: opening balance plus all transactions must equal the closing balance.
- **Suggests invoices for every transaction**, each with a score and the reasons behind it: amount,
  invoice number in the remittance text, counterparty IBAN, counterparty name (fuzzy) and a date
  window. One payment can settle several invoices (collective transfer).
- **Writes nothing without confirmation.** Confirming a match sets a "paid on" date field, swaps the
  status tag (for example *open* to *paid*) and links the invoice to the statement document in
  Paperless. Field and tag names are configured per installation, nothing is hard-wired.
- **Collects missing receipts**: transactions without a document become a list to export or print,
  and are marked done once a receipt arrives.

Paperless stays the document store. InvoiceLess is a separate service next to it, meant to run
behind a forward-auth gateway, and talks to Paperless through its REST API with an API token.

## How it works

1. A statement comes in (file upload, or a statement document that already lives in Paperless).
2. A reader turns it into transactions and checks the balances. If they do not add up, nothing is
   imported and the reason is shown.
3. Open invoices are read from Paperless (document types and fields from the configuration).
4. The matching engine scores candidate invoices per transaction and explains each score.
5. A person confirms, rejects or splits a match. Only a confirmation writes to Paperless.

## Setup

Work in progress (0.x): the interface can be clicked through with a demo statement; bank PDFs follow.

1. Copy [examples/invoiceless.toml](examples/invoiceless.toml) and map the Paperless names of your installation:

| Purpose | Paperless object | Example name |
|---|---|---|
| invoices to match | document type(s) | `Invoice` |
| amount, invoice number, IBAN | custom fields (monetary, string, string) | `Amount`, `Invoice number`, `IBAN` |
| paid on | custom field (date) | `Paid on` |
| link to the statement | custom field (document link) | `Related documents` |
| status | tags | `open`, `paid` |

2. Set the environment and start it:

```bash
export PAPERLESS_URL=http://paperless:8000 PAPERLESS_TOKEN=...   # token never in a file of the repository
invoiceless check-config --config invoiceless.toml               # resolves every name against Paperless
invoiceless serve --config invoiceless.toml --host 0.0.0.0 --port 8400
```

| Variable | Meaning | Default |
|---|---|---|
| `INVOICELESS_CONFIG` | path of the TOML file | `./invoiceless.toml` |
| `PAPERLESS_URL`, `PAPERLESS_TOKEN` | Paperless API and its token | – |
| `PAPERLESS_PUBLIC_URL` | Paperless as the browser reaches it, for links to documents | no links |
| `INVOICELESS_DATABASE` | SQLite file | `invoiceless.sqlite3` next to the config |
| `INVOICELESS_BASE_PATH` | sub-path behind a reverse proxy, e.g. `/invoiceless` | served at `/` |
| `INVOICELESS_DRY_RUN` | `true`: confirmations stay here, "Paperless writes" shows what would be set | `true` |
| `INVOICELESS_DEMO` | offer a synthetic demo statement | `false` |
| `INVOICELESS_REQUIRE_USER` | refuse requests without the gateway's user header | `true` |
| `INVOICELESS_USER_HEADER` | header with the signed-in user | `Remote-User` |

**Container:** `ghcr.io/ollornog/invoiceless:<version>` (amd64, arm64; pin the digest from the release
notes). It listens on port 8400 as uid 1000, reads the configuration from `/config/invoiceless.toml` and
keeps its SQLite file in `/data`:

```bash
docker run -d --name invoiceless -p 127.0.0.1:8400:8400 \
  -v ./invoiceless.toml:/config/invoiceless.toml:ro -v invoiceless-data:/data \
  -e PAPERLESS_URL=http://paperless:8000 -e PAPERLESS_TOKEN \
  -e INVOICELESS_BASE_PATH=/invoiceless -e INVOICELESS_DEMO=true \
  ghcr.io/ollornog/invoiceless:v0.1.0
```

`/healthz` answers without the user header (for health checks).

InvoiceLess has no login of its own. Run it behind a forward-auth gateway that sets the user header and
strips it from client requests; the header names the person in the audit trail of every confirmation. The
sub-path works whether or not the proxy strips the prefix.

**The interface:** transactions on the left, the selected one with its suggestions on the right (score and
reasons), confirm or reject, assign by hand to one or several invoices with shares, mark "receipt missing"
or "no receipt needed". "Receipt missing" lists what is still owed, as CSV or print. "Paperless writes"
shows every confirmed allocation with the exact change; with dry run off a confirmation is written at once.

## Development

```bash
git config core.hooksPath .githooks   # once per clone: the pre-push hook runs the suite
./scripts/check.sh                    # hygiene, unit tests in a throw-away venv, packaging smoke test
PYTHON=3.14 ./scripts/check.sh        # another interpreter
```

The suite is offline: Paperless is a local stand-in, bank statements are synthetic files.
See [CONTRIBUTING.md](CONTRIBUTING.md).

## Contributing

Issues and pull requests are welcome; please read [CONTRIBUTING.md](CONTRIBUTING.md) and the
[Code of Conduct](CODE_OF_CONDUCT.md) first. Security issues: [SECURITY.md](SECURITY.md).

## Licence

[MIT](LICENSE) © 2026 Ollornog
