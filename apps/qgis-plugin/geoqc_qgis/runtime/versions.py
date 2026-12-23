"""Engine version pin, version parsing and PyPI update lookup."""

from __future__ import annotations

import json
import re
import urllib.request
from collections.abc import Callable, Mapping

ENGINE_MIN = "0.2.0"
ENGINE_MAX_EXCLUSIVE = "1.0.0"
ENGINE_SPEC = "geoqc>=0.2,<1"
PYPI_URL = "https://pypi.org/pypi/geoqc/json"

_RELEASE = re.compile(r"^(\d+)\.(\d+)(?:\.(\d+))?$")
_CLI_VERSION = re.compile(r"(\d+\.\d+(?:\.\d+)?)")

Version = tuple[int, int, int]
Fetch = Callable[[str], bytes]


def parse_version(text: str) -> Version | None:
    """Parse a final release ``X.Y`` or ``X.Y.Z``; pre-releases return None."""
    match = _RELEASE.match(text.strip())
    if match is None:
        return None
    major, minor, patch = match.groups()
    return int(major), int(minor), int(patch or 0)


def version_from_cli(output: str) -> Version | None:
    """Read the version from ``geoqc --version`` output such as ``GeoQC 0.2.0``."""
    match = _CLI_VERSION.search(output)
    return parse_version(match.group(1)) if match else None


def format_version(version: Version) -> str:
    return ".".join(str(part) for part in version)


def is_supported(version: Version) -> bool:
    """True when ``version`` is inside the plugin's pinned engine range."""
    low = parse_version(ENGINE_MIN)
    high = parse_version(ENGINE_MAX_EXCLUSIVE)
    assert low is not None and high is not None
    return low <= version < high


def newest_compatible(installed: Version, releases: Mapping[str, object]) -> Version | None:
    """Newest PyPI release above ``installed`` with the same major version.

    ``releases`` is the ``releases`` mapping from the PyPI JSON API. Pre-releases,
    fully yanked releases and versions outside the pinned range are skipped.
    """
    best: Version | None = None
    for name, files in releases.items():
        candidate = parse_version(name)
        if candidate is None or candidate <= installed:
            continue
        if candidate[0] != installed[0] or not is_supported(candidate):
            continue
        if _all_yanked(files):
            continue
        if best is None or candidate > best:
            best = candidate
    return best


def _all_yanked(files: object) -> bool:
    if not isinstance(files, list) or not files:
        return True
    return all(isinstance(item, dict) and item.get("yanked") for item in files)


def fetch_url(url: str, timeout: float = 15.0) -> bytes:
    """Default fetcher. The plugin passes a QGIS-aware one that honours proxies."""
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data: bytes = response.read()
    return data


def check_for_update(installed: Version, fetch: Fetch = fetch_url) -> Version | None:
    """Return the newest compatible version on PyPI, or None when up to date."""
    payload = json.loads(fetch(PYPI_URL).decode("utf-8"))
    releases = payload.get("releases") if isinstance(payload, dict) else None
    if not isinstance(releases, dict):
        raise ValueError("Unexpected PyPI response: no releases.")
    return newest_compatible(installed, releases)
