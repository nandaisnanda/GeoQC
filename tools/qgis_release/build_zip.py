"""Build the QGIS plugin zip for plugins.qgis.org.

Usage: python tools/qgis_release/build_zip.py [--email ADDRESS]

Writes dist/geoqc-<version>.zip with one top folder, geoqc_qgis/. The email
comes from --email or $GEOQC_PLUGIN_EMAIL and replaces the placeholder in the
zipped metadata.txt only, so the address never lands in the repository.
"""

from __future__ import annotations

import argparse
import configparser
import os
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLUGIN_DIR = ROOT / "apps" / "qgis-plugin" / "geoqc_qgis"
TOP = PLUGIN_DIR.name
DIST = ROOT / "dist"
EMAIL_ENV = "GEOQC_PLUGIN_EMAIL"
EMAIL_PLACEHOLDER = "set-at-build@invalid"
# Fixed timestamp so identical sources give an identical zip.
ZIP_TIME = (2026, 1, 1, 0, 0, 0)
TEXT_SUFFIXES = {".py", ".txt", ".md", ""}
EXCLUDED_DIRS = {"__pycache__", "tests", "test", ".pytest_cache", ".mypy_cache"}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".orig", ".rej", ".zip"}


def read_metadata(plugin_dir: Path = PLUGIN_DIR) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str  # type: ignore[assignment,method-assign]
    parser.read(plugin_dir / "metadata.txt", encoding="utf-8")
    return parser


def plugin_version(plugin_dir: Path = PLUGIN_DIR) -> str:
    return read_metadata(plugin_dir)["general"]["version"].strip()


def included_files(plugin_dir: Path = PLUGIN_DIR) -> list[Path]:
    files = []
    for path in sorted(plugin_dir.rglob("*")):
        relative = path.relative_to(plugin_dir)
        if not path.is_file():
            continue
        if any(part in EXCLUDED_DIRS or part.startswith(".") for part in relative.parts):
            continue
        if path.suffix.lower() in EXCLUDED_SUFFIXES:
            continue
        files.append(path)
    return files


def _content(path: Path, email: str | None) -> bytes:
    data = path.read_bytes()
    if path.suffix.lower() not in TEXT_SUFFIXES:
        return data
    text = data.decode("utf-8").replace("\r\n", "\n")
    if path.name == "metadata.txt" and email:
        text = re.sub(r"(?m)^email=.*$", f"email={email}", text)
    return text.encode("utf-8")


def build(email: str | None = None, out_dir: Path = DIST) -> Path:
    version = plugin_version()
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"geoqc-{version}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in included_files():
            name = f"{TOP}/{path.relative_to(PLUGIN_DIR).as_posix()}"
            info = zipfile.ZipInfo(name, ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, _content(path, email))
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--email", default=os.environ.get(EMAIL_ENV), help="maintainer email")
    parser.add_argument("--out-dir", type=Path, default=DIST)
    args = parser.parse_args(argv)
    if not args.email:
        print(f"warning: no --email or ${EMAIL_ENV}; metadata keeps {EMAIL_PLACEHOLDER}")
    print(build(args.email, args.out_dir))
    return 0


if __name__ == "__main__":
    sys.exit(main())
