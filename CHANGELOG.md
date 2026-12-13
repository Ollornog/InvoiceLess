# Changelog

All notable changes to this project are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- Dependabot: PyPI is now the only Python index of the `uv` entry in `/docker` (`registries:` with `replaces-base: true`), the cause fix for a failing hash refresh (`unknown url type: '/pypi/<name>/json'`, blank index URL of the `git_source` credential; upstream dependabot-core#12260). Test in `tests/test_repo.py`. To be removed once the upstream fix is released.

## [0.1.0] - 2026-12-08

First pre-release, for a field test with a demo statement: work in progress, bank PDFs are not read yet.

### Added

- Container image `ghcr.io/ollornog/invoiceless` (amd64, arm64): hashed dependency lock, digest-pinned base
  image, not root, configuration in `/config`, SQLite in `/data`, port 8400. CI builds it on every pull
  request and runs a start probe (no network, sub-path, user header refused and accepted, uid, database
  file); the release workflow rehearses login and push against a throw-away registry and publishes only
  on a tag.
- Web interface (`invoiceless serve`): transactions left, suggestions with score and reasons right; confirm,
  reject, assign by hand to one or several invoices with shares, mark "receipt missing" or "no receipt
  needed"; statement upload (CAMT.053) and a demo statement behind the `demo` switch; "receipt missing" list
  with CSV export and print view; "Paperless writes" with the exact change per allocation, written only with
  dry run off. English and German, vendored C22 look, strict Content-Security-Policy (no inline code),
  user from the forward-auth gateway's header (requests without it refused), same-origin check on every
  form, served under a configurable sub-path with or without a stripping proxy.
- `invoiceless check-config`: resolves the configured names against Paperless and prints the ids.
- Data model (statement, transaction, invoice, suggestion, allocation; money as `Decimal`) and a SQLite
  store: duplicate transactions across overlapping statements are skipped, a file is imported only once,
  rejected suggestions are remembered, a confirmation must add up to the transaction amount (several
  invoices for one collective payment).
- Paperless client (standard library, token from `PAPERLESS_TOKEN`, pagination that never sends the token to
  a host named in a link) and a mapping of purposes to the field, tag and document type names of one
  installation, checked against the API with every problem listed at once (ADR-4).
- Reading open invoices (invoice types, not paid by field or tag) and writing a confirmed payment: paid-on
  date, tag swap, statement link merged into the document link field, every other field kept; a repeat
  writes nothing.
- CAMT.053 reader (camt.053.001.02 up to current versions, standard library parser, documents with a DTD
  refused): balances, booked entries only, counterparty by direction, remittance text with structured
  references, batch entries split into their payments when the parts add up. Every statement passes the
  balance check (ADR-3) or is rejected with expected, computed and difference.
- Matching engine: score per candidate invoice as the sum of named reasons (exact or close amount, invoice
  number in the text, IBAN, counterparty name, date window); an amount alone counts only when it is unique;
  collective transfers as groups of up to four invoices that add up exactly.
- Synthetic CAMT.053 statements (`invoiceless.demo`): a demo statement that pays some of the open invoices in
  the usual ways (exact, collective, cash discount) plus bookings without a document.
- Configuration file (`examples/invoiceless.toml`) with environment overrides for container use; dry run is
  the default.
- Repository scaffold: package `invoiceless` with a `invoiceless version` command, offline test suite
  (`scripts/check.sh`: hygiene from the shared kit, unit tests in a throw-away venv, packaging smoke
  test), hardened workflows (CI over Python 3.13 to 3.15, vulnerability gate, release rehearsal,
  Dependabot auto-merge, nightly repeat), bilingual community files and the backlog under `backlog/`.
