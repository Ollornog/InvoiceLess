# Changelog

All notable changes to this project are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - unreleased

Work in progress: nothing is tagged until the first usable feature exists.

### Added

- Repository scaffold: package `invoiceless` with a `invoiceless version` command, offline test suite
  (`scripts/check.sh`: hygiene from the shared kit, unit tests in a throw-away venv, packaging smoke
  test), hardened workflows (CI over Python 3.13 to 3.15, vulnerability gate, release rehearsal,
  Dependabot auto-merge, nightly repeat), bilingual community files and the backlog under `backlog/`.
