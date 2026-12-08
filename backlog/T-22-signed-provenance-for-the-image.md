---
id: T-22
type: Task
title: Signed provenance for the image
status: offen
milestone: M-1
points: 2
sprint: S2
tags: [release, security]
created: 2026-12-08
---

# T-22 - Signed provenance for the image

Attest the build provenance of the release image and the wheel with `actions/attest-build-provenance`
(identity only in a job that neither checks out nor builds, as in the other ollornog repos), with a
rehearsal on pull requests so that action updates are covered by a required check.

**Done when:** `gh attestation verify oci://ghcr.io/ollornog/invoiceless:<tag> --owner Ollornog` succeeds.
