# Contributing

<b>English</b> · <a href="i18n/CONTRIBUTING.de.md">Deutsch</a>
<br /><br />

Thanks for taking the time. InvoiceLess handles bank data and writes to a document archive; a change
that keeps it small, explainable and careful with that data is usually the better change. Questions or
larger ideas: open an issue first, or write to mail@ollornog.de.

## Ground rules

1. **Nothing is written without a confirmation.** Matching produces suggestions; only a person's
   confirmation writes to Paperless. A change that writes on its own needs an explicit opt-in.
2. **Every suggestion explains itself.** A score comes with its reasons; no opaque numbers.
3. **Tests belong to the change.** If you change behaviour, change a test in the same commit.
   Documentation (both READMEs) and `CHANGELOG.md` move with it.
4. **The suite stays offline and repeatable.** Tests never reach a real Paperless or a bank; Paperless
   is a local stand-in. Run `./scripts/check.sh` twice; both runs must be green.
5. **No real financial or personal data in the repository.** No real IBANs, account statements,
   invoices, company or person names, not in code, sample data, tests, docs or commit messages. Use
   synthetic examples (the IBAN test numbers of the standard, `Example Supplier Ltd`).
   `tests/test_repo.py` checks for private infrastructure and secrets.

## Workflow

Work on a feature branch. CI does not run there, `./scripts/check.sh` is your safety net. Open a pull
request; CI runs on the PR and on `main`.

```bash
git switch -c my-change
git config core.hooksPath .githooks    # once per clone: the pre-push hook runs the suite
# ... edit, then:
./scripts/check.sh
git commit -am "Describe the change, not the diff"
git push -u origin my-change
```

## Style

- Code, identifiers, comments, log and error messages are English; the web interface is English with a
  German translation.
- Comments explain **why**, not what the next line does.
- Money is `decimal.Decimal`, never `float`.
- Files are UTF-8 without BOM.
- No new dependency without a reason that fits in one sentence.

## Reporting bugs

Include what you expected, what happened, the InvoiceLess version (`CHANGELOG.md`) and the smallest
reproduction. Leave out real data: replace IBANs, names and amounts with made-up ones.

<br /><br />
<p align="right"><img src="docs/invoiceless.png" alt="InvoiceLess" width="60" height="60"></p>
