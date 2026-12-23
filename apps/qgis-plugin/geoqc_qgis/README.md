# GeoQC for QGIS

GeoQC finds errors in vector GIS data and loads them into QGIS as issue layers.
It can also write a repaired copy of a layer. Your source layer stays untouched.

## Requirements

- QGIS 3.44 or newer, including QGIS 4.
- Python 3.12 or newer installed outside QGIS. On Windows, install it from
  python.org. The plugin finds it through the `py` launcher or `PATH`.
- Internet access on first use.

## First use

1. Open **Processing > Toolbox > GeoQC > Check layer**, or use the GeoQC
   toolbar button.
2. Pick a layer and run. The first run creates a venv in your QGIS profile
   folder (`geoqc/venv`) and installs the `geoqc` package from PyPI. This
   takes a few minutes, runs in the background, and you can cancel it.
3. The issue layers load into a "GeoQC check" group. The output folder also
   holds a JSON report.

## Algorithms

- **Check layer** runs `geoqc check`. Leave the preset on Auto-detect or pick
  one, such as `bidang-tanah` or `jalan`.
- **Repair to new file** runs `geoqc fix` into a new GeoPackage without any
  approval flags. The engine applies its default shape-preserving fixes and
  flags overlaps and gaps for review. The log shows the plan from the repair
  manifest, and a warning lists any applied operation the manifest does not
  rate `safe`.

## Engine updates

The plugin requires `geoqc>=0.2,<1`. A few seconds after QGIS starts, a
background task compares your installed engine with PyPI. If a newer release
with the same major version exists, a message bar offers an **Update** button.
The plugin never upgrades without your click. To turn the check off, set
`geoqc/checkEngineUpdatesOnStartup` to `false` in the advanced settings.

**GeoQC > Install or repair GeoQC engine** rebuilds the venv.

## Limits

- No offline install.
- The plugin does not fetch Python for you.

Source, issues and licence (MIT): https://github.com/nandaisnanda/GeoQC
