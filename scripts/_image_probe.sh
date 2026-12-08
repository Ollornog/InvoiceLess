#!/usr/bin/env bash
# Start probe of the container image: an image that builds can still fail to start (a base image with
# another Python, a dependency that breaks on import, templates missing). The build alone accepts neither
# a base image update (Dependabot docker) nor a lock update (Dependabot uv); this probe does.
#
# Starts the image without any network, with the example configuration mounted like in production, and
# requires: /healthz answers 200, a page without the gateway's user header is refused (401), with it the
# page renders (200), the process is not root, and the SQLite file was created in /data of the image.
#
# Usage: scripts/_image_probe.sh <image>
set -euo pipefail

image="${1:?usage: scripts/_image_probe.sh <image>}"
name="invoiceless-probe-$$"
cleanup() { docker rm -f "$name" >/dev/null 2>&1 || true; }
trap cleanup EXIT

docker run -d --name "$name" --network none \
  -v "$PWD/examples/invoiceless.toml:/config/invoiceless.toml:ro" \
  -e INVOICELESS_BASE_PATH=/invoiceless \
  -e INVOICELESS_DEMO=true \
  "$image" >/dev/null

get() {  # get <path> [header] -> HTTP status, from inside the container (there is no outside)
  docker exec "$name" python -c "
import sys, urllib.request, urllib.error
req = urllib.request.Request('http://127.0.0.1:8400' + sys.argv[1])
if len(sys.argv) > 2:
    req.add_header('Remote-User', sys.argv[2])
try:
    print(urllib.request.urlopen(req, timeout=3).status)
except urllib.error.HTTPError as exc:
    print(exc.code)
" "$@" 2>/dev/null || true
}

status=""
for _ in $(seq 1 60); do   # deadline 60 s
  [ "$(docker inspect -f '{{.State.Running}}' "$name" 2>/dev/null)" = "true" ] \
    || { echo "container stopped"; docker logs "$name" 2>&1 | tail -30; exit 1; }
  status="$(get /invoiceless/healthz)"
  [ "$status" = "200" ] && break
  sleep 1
done
echo "/healthz: ${status:-no answer}"
[ "$status" = "200" ] || { docker logs "$name" 2>&1 | tail -30; exit 1; }

anon="$(get /invoiceless/transactions)"
user="$(get /invoiceless/statements probe)"
echo "without user: $anon, with user: $user"
[ "$anon" = "401" ] || { echo "a request without the gateway user must be refused"; exit 1; }
[ "$user" = "200" ] || { docker logs "$name" 2>&1 | tail -30; exit 1; }

uid="$(docker exec "$name" id -u)"
[ "$uid" != "0" ] || { echo "runs as root: USER missing in the Dockerfile"; exit 1; }
docker exec "$name" test -s /data/invoiceless.sqlite3 \
  || { echo "/data/invoiceless.sqlite3 missing: /data not writable for uid $uid?"; exit 1; }
echo "start probe passed: $image answers under /invoiceless, runs as uid $uid"
