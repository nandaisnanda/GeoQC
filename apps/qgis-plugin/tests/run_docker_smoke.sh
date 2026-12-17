#!/usr/bin/env bash
# Load test of the built zip in clean QGIS profiles (Linux, Docker).
# Usage: apps/qgis-plugin/tests/run_docker_smoke.sh [image ...]
# Default images: qgis/qgis:3.44.16 (LTR) and qgis/qgis:4.4.0.
# Results: dist/smoke/<tag>.json and .log
set -euo pipefail
export MSYS_NO_PATHCONV=1
ROOT=$(cd "$(dirname "$0")/../../.." && (pwd -W 2>/dev/null || pwd))
VERSION=$(sed -n 's/^version=//p' "$ROOT/apps/qgis-plugin/geoqc_qgis/metadata.txt" | tr -d '\r')
ZIP=dist/geoqc-$VERSION.zip
test -f "$ROOT/$ZIP" || { echo "build $ZIP first"; exit 1; }
mkdir -p "$ROOT/dist/smoke/pip-cache"
images=("$@")
[ ${#images[@]} -gt 0 ] || images=(qgis/qgis:3.44.16 qgis/qgis:4.4.0)
for image in "${images[@]}"; do
  tag=${image##*:}
  echo "== $image"
  docker run --rm \
    -v "$ROOT:/repo:ro" \
    -v "$ROOT/dist/smoke:/out" \
    -v "$ROOT/dist/smoke/pip-cache:/root/.cache/pip" \
    "$image" bash /repo/apps/qgis-plugin/tests/container_smoke.sh "/repo/$ZIP" "/out/qgis-$tag"
done
