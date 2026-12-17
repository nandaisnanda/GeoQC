#!/usr/bin/env bash
# Runs inside a qgis/qgis image. Installs the plugin zip into a clean profile,
# enables it, starts QGIS under Xvfb and runs docker_smoke.py.
# Usage: container_smoke.sh /repo/dist/geoqc-X.Y.Z.zip /out/result-name
set -euo pipefail
ZIP=$1
RESULT=$2
HERE=$(cd "$(dirname "$0")" && pwd)
PROFILES=/tmp/profiles
PROFILE=$PROFILES/profiles/default
PLUGINS=$PROFILE/python/plugins

mkdir -p "$PLUGINS" "$PROFILE/QGIS"
python3 -m zipfile -e "$ZIP" "$PLUGINS"
for ini in QGIS3.ini QGIS4.ini; do
  printf '[PythonPlugins]\ngeoqc_qgis=true\n' > "$PROFILE/QGIS/$ini"
done

export GEOQC_SMOKE_OUT=$RESULT.json
export GEOQC_SMOKE_SAMPLE=/tmp/sample_defects.gpkg
export GEOQC_SMOKE_WORK=/tmp/work
cp /repo/examples/sample_defects.gpkg "$GEOQC_SMOKE_SAMPLE"

set +e
timeout 5400 xvfb-run -a qgis --profiles-path "$PROFILES" --nologo --noversioncheck \
  --code "$HERE/docker_smoke.py" > "$RESULT.log" 2>&1
status=$?
set -e
echo "qgis exit status: $status" >> "$RESULT.log"
ls -la "$PLUGINS/geoqc_qgis" >> "$RESULT.log"
test -f "$RESULT.json" || { echo "no result written"; tail -40 "$RESULT.log"; exit 1; }
cat "$RESULT.json"
