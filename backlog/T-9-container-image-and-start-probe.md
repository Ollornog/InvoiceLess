---
id: T-9
type: Task
title: Container image with a start probe
status: in-arbeit
milestone: M-1
points: 5
sprint: SA
tags: [release, image]
created: 2026-12-08
---

# T-9 - Container image with a start probe

A container image for the service (pinned base image, non-root, health endpoint), built and started in CI
(start probe), published by the release workflow. Configuration through environment and a mounted mapping
file; the SQLite file on a volume.

**Done when:** CI builds and starts the image on every PR and the release publishes it.
