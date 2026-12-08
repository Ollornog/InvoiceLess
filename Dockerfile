# InvoiceLess service image. Pinned by DIGEST, not by tag: `python:3.15-slim` points somewhere else
# tomorrow, and two builds of the same commit would differ. Dependabot (docker, /) raises the digest.
FROM python:3.15-slim@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e

# The base image lags behind the distribution's security updates; take them while building.
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY docker/requirements.txt ./requirements.txt
# Exactly what the lock says: every dependency with version AND checksum, sub-dependencies included.
# `--require-hashes` turns any deviation into a build failure.
RUN pip install --no-cache-dir --require-hashes -r requirements.txt

# The package itself from the source tree (no build backend in the image, nothing unhashed installed).
COPY src ./src
COPY examples ./examples
ENV PYTHONPATH=/app/src \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    INVOICELESS_CONFIG=/config/invoiceless.toml \
    INVOICELESS_DATABASE=/data/invoiceless.sqlite3

# Not root. /data holds the SQLite file and belongs to uid 1000 in the image, so a new named volume takes
# that over on first mount. /config is mounted read-only with the TOML file (examples/invoiceless.toml).
RUN mkdir -p /data /config && chown 1000:1000 /data
USER 1000:1000
EXPOSE 8400

# The sub-path (INVOICELESS_BASE_PATH) is handled by the app itself; proxy headers are not trusted,
# the forward-auth gateway in front decides who gets in.
CMD ["python", "-m", "invoiceless.cli", "serve", "--host", "0.0.0.0", "--port", "8400"]
