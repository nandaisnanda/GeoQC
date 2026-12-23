# QGIS plugin release

The plugin lives in [apps/qgis-plugin/geoqc_qgis](../apps/qgis-plugin/geoqc_qgis/).
Design: [ADR 0007](adr/0007-qgis-plugin.md). It has its own version, separate
from the `geoqc` engine on PyPI. Each plugin release carries two versions:

- `version` in `metadata.txt`: the plugin release, for example `0.1.0`.
- The engine pin in [runtime/versions.py](../apps/qgis-plugin/geoqc_qgis/runtime/versions.py)
  (`ENGINE_SPEC = "geoqc>=0.2,<1"`), repeated in the `about` text.

A new engine release inside the pin reaches users through the in-QGIS Update
button. You only release the plugin when plugin code or the pin changes.

## Build and check

```bash
GEOQC_PLUGIN_EMAIL=you@example.org python tools/qgis_release/build_zip.py
python tools/qgis_release/validate_zip.py dist/geoqc-<version>.zip --online
bash apps/qgis-plugin/tests/run_docker_smoke.sh
```

- `build_zip.py` writes `dist/geoqc-<version>.zip` with one top folder,
  `geoqc_qgis/`. It writes the email into the zipped `metadata.txt` only. The
  repository keeps the placeholder `set-at-build@invalid`, so your address
  stays out of git.
- `validate_zip.py` prints PASS or FAIL for each rule (size, single folder,
  LICENSE, metadata fields, QGIS range, version, URLs, engine pin, binaries,
  engine imports, scoped enums) and exits 1 on any FAIL.
- `run_docker_smoke.sh` installs the zip into a clean profile in
  `qgis/qgis:3.44.16` and `qgis/qgis:4.4.0`, runs both algorithms on
  `examples/sample_defects.gpkg` and writes `dist/smoke/*.json`. Record the
  result in [apps/qgis-plugin/TESTING.md](../apps/qgis-plugin/TESTING.md).

## First release: manual upload

1. Create an OSGeo ID at <https://www.osgeo.org/community/getting-started-osgeo/osgeo_userid/>.
2. Sign in at <https://plugins.qgis.org/> with that ID.
3. Set the release date on the `0.1.0` line of `changelog` in `metadata.txt`
   to the upload day. Build and validate the zip as above. Every rule must say
   PASS.
4. Open <https://plugins.qgis.org/plugins/add/>, choose
   `dist/geoqc-0.1.0.zip` and upload. The site reads `metadata.txt`; you type
   nothing else.
5. Wait for approval. A new plugin stays unapproved until a QGIS plugin
   reviewer approves it, which can take days. You get an email. Answer reviewer
   comments on the plugin page and upload a fixed zip with a new version if
   they ask for code changes.
6. After approval, check the listing in QGIS: **Plugins > Manage and Install
   Plugins > Settings > Show also experimental plugins**, then search for
   GeoQC.
7. Tag the commit you built from: `git tag plugin-v0.1.0`. Push the tag when
   you are ready.

## Later releases

1. Bump `version` in `metadata.txt`. plugins.qgis.org rejects a version it
   already has.
2. Add a `changelog` entry with the upload date for that version in
   `metadata.txt` and a line in `CHANGELOG.md`.
3. If the engine pin changes, update `ENGINE_MIN`, `ENGINE_MAX_EXCLUSIVE` and
   `ENGINE_SPEC` in `runtime/versions.py` and the `about` text together. The
   validator checks that `about` names `ENGINE_MIN`.
4. Build, validate and run the Docker test. Update `TESTING.md`.
5. Merge to `main` and tag the merge commit `plugin-v<version>`.
6. Upload the zip by hand, as in steps 4 to 6 of the first release. Push the
   tag when the upload succeeds.

No CI workflow uploads the plugin yet. Planned: a GitHub Actions job on
`plugin-v*` tags that builds and validates the zip, waits for your approval in
a protected environment, then uploads through the plugins.qgis.org XML-RPC
endpoint (`plugin.upload`) with OSGeo credentials stored as environment
secrets.

Drop `experimental=True` once Windows and macOS smoke tests pass and the
plugin has had a release without bug reports.
