# Testing the GeoQC QGIS plugin

Run these checks before each plugin release and add a row to the results
table. Release steps: [docs/qgis-release.md](../../docs/qgis-release.md).

## Docker smoke test (Linux, headless)

```bash
bash apps/qgis-plugin/tests/run_docker_smoke.sh
```

The script installs the zip into a clean profile in `qgis/qgis:3.44.16` and
`qgis/qgis:4.4.0`, runs both algorithms on `examples/sample_defects.gpkg` and
writes `dist/smoke/<tag>.json` and `.log`. Copy the result into the table.

## Desktop smoke test (one machine per OS)

Use a clean QGIS profile and a machine with Python 3.12 or newer installed
outside QGIS.

1. Install the zip: **Plugins > Manage and Install Plugins > Install from ZIP**.
2. Open **Processing > Toolbox > GeoQC > Check layer** and run it on
   `examples/sample_defects.gpkg`. The first run installs the engine and
   streams pip output to the Log tab. Check that QGIS stays responsive and
   that **Cancel** in the dialog stops the install.
3. Run it again to completion. Check that issue layers load into the project.
4. Run **Repair to new file** on the same layer. Check that the output file
   exists and the source layer has not changed.
5. Restart QGIS and run **Check layer** again. Check that the log shows no new
   install.

Record the QGIS version, OS, the engine version from the log line
`GeoQC engine <version> at <path>`, and the exact text of any error message.

## Results

| Date | Plugin | Engine | QGIS | OS | Method | Result | Notes |
|------|--------|--------|------|----|--------|--------|-------|
