"""Check a GeoQC plugin zip against the plugins.qgis.org rules and our own.

Usage: python tools/qgis_release/validate_zip.py dist/geoqc-<version>.zip [--online]

Prints PASS or FAIL per rule and exits 1 if any rule fails. --online also
checks that the homepage, repository and tracker URLs answer.
"""

from __future__ import annotations

import argparse
import ast
import configparser
import re
import subprocess
import sys
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
TOP = "geoqc_qgis"
MAX_BYTES = 20 * 1024 * 1024
MIN_QGIS = "3.44"
EMAIL_PLACEHOLDER = "set-at-build@invalid"
REQUIRED = (
    "name",
    "qgisMinimumVersion",
    "description",
    "about",
    "version",
    "author",
    "email",
    "homepage",
    "repository",
    "tracker",
    "tags",
    "icon",
    "experimental",
    "changelog",
)
GITHUB_URL = re.compile(r"^https://github\.com/[\w.-]+/[\w.-]+(/issues)?/?$")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
BINARY_SUFFIXES = {
    ".pyc", ".pyo", ".pyd", ".so", ".dll", ".dylib", ".exe", ".bin", ".whl", ".jar", ".class",
}  # fmt: skip
IMAGE_SUFFIXES = {".png", ".svg", ".jpg", ".jpeg", ".gif", ".ico"}
BANNED_IMPORTS = {"geoqc", "shapely", "geopandas", "pyogrio", "pyproj"}
UNSCOPED_ENUM = re.compile(r"\bQgis\.(Critical|Warning|Info|Success|NoLevel)\b")

Rule = tuple[str, Callable[[], tuple[bool, str]]]


class Zip:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.archive = zipfile.ZipFile(path)
        self.names = [name for name in self.archive.namelist() if not name.endswith("/")]
        self.meta = configparser.ConfigParser(interpolation=None)
        self.meta.optionxform = str  # type: ignore[assignment,method-assign]
        text = self.text(f"{TOP}/metadata.txt")
        if text is not None:
            self.meta.read_string(text)

    def text(self, name: str) -> str | None:
        try:
            return self.archive.read(name).decode("utf-8")
        except (KeyError, UnicodeDecodeError):
            return None

    def field(self, key: str) -> str:
        return self.meta.get("general", key, fallback="").strip()

    def python_files(self) -> list[str]:
        return [name for name in self.names if name.endswith(".py")]


def _version(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", text)[:3])


def _runtime_engine_min() -> str:
    source = (ROOT / "apps/qgis-plugin/geoqc_qgis/runtime/versions.py").read_text("utf-8")
    match = re.search(r'^ENGINE_MIN = "([^"]+)"', source, re.MULTILINE)
    return match.group(1) if match else ""


def _tag_target(tag: str) -> str | None:
    result = subprocess.run(
        ["git", "-C", str(ROOT), "rev-list", "-n", "1", tag],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout.strip() if result.returncode == 0 else None


def _url_answers(url: str) -> bool:
    request = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "release-check"})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return int(response.status) < 400
    except OSError:
        return False


def rules(z: Zip, online: bool) -> list[Rule]:
    def size() -> tuple[bool, str]:
        size = z.path.stat().st_size
        return size < MAX_BYTES, f"{size / 1024:.1f} KiB (limit 20 MiB)"

    def single_top() -> tuple[bool, str]:
        tops = sorted({PurePosixPath(name).parts[0] for name in z.archive.namelist()})
        return tops == [TOP], f"top-level entries: {tops}"

    def license_file() -> tuple[bool, str]:
        text = z.text(f"{TOP}/LICENSE") or ""
        return bool(text.strip()), f"{TOP}/LICENSE ({len(text)} chars)"

    def class_factory() -> tuple[bool, str]:
        text = z.text(f"{TOP}/__init__.py") or ""
        return "def classFactory(" in text, f"{TOP}/__init__.py defines classFactory"

    def metadata_present() -> tuple[bool, str]:
        return z.meta.has_section("general"), "metadata.txt has [general]"

    def required_fields() -> tuple[bool, str]:
        missing = [key for key in REQUIRED if not z.field(key)]
        return not missing, f"missing: {missing}" if missing else "all present"

    def qgis_range() -> tuple[bool, str]:
        low, high = z.field("qgisMinimumVersion"), z.field("qgisMaximumVersion")
        ok = low == MIN_QGIS and bool(high) and _version(high) >= (4, 0)
        return ok, f"qgisMinimumVersion={low} qgisMaximumVersion={high or '(unset)'}"

    def version_matches() -> tuple[bool, str]:
        version = z.field("version")
        ok = bool(SEMVER.match(version)) and z.path.name == f"geoqc-{version}.zip"
        return ok, f"version={version}, file={z.path.name}"

    def version_unique() -> tuple[bool, str]:
        version = z.field("version")
        tag = f"plugin-v{version}"
        target = _tag_target(tag)
        head = _tag_target("HEAD")
        if target is not None and target != head:
            return False, f"tag {tag} already exists on another commit; bump the version"
        in_changelog = version in z.field("changelog")
        state = "exists on HEAD" if target else "not tagged yet"
        return in_changelog, f"{tag} {state}; changelog entry: {in_changelog}"

    def author_email() -> tuple[bool, str]:
        email = z.field("email")
        ok = bool(EMAIL.match(email)) and email != EMAIL_PLACEHOLDER
        return ok, "valid address" if ok else f"invalid or placeholder: {email!r}"

    def urls() -> tuple[bool, str]:
        values = {key: z.field(key) for key in ("homepage", "repository", "tracker")}
        bad = [key for key, value in values.items() if not GITHUB_URL.match(value)]
        if bad:
            return False, f"not GitHub URLs: {bad}"
        if online:
            dead = [key for key, value in values.items() if not _url_answers(value)]
            return not dead, f"unreachable: {dead}" if dead else "GitHub URLs reachable"
        return True, "GitHub URLs (offline check)"

    def about_text() -> tuple[bool, str]:
        about = z.field("about").lower()
        needs = {
            "pypi": "pypi" in about,
            "geoqc package": "geoqc" in about,
            "venv": "venv" in about,
            "internet": "internet" in about,
            "python 3.12": "python 3.12" in about,
        }
        missing = [key for key, ok in needs.items() if not ok]
        return not missing, f"missing in about: {missing}" if missing else "mentions all"

    def engine_pin() -> tuple[bool, str]:
        minimum = _runtime_engine_min()
        ok = bool(minimum) and minimum in z.field("about")
        return ok, f"runtime ENGINE_MIN={minimum}; in about: {ok}"

    def experimental() -> tuple[bool, str]:
        value = z.field("experimental")
        return value.lower() == "true", f"experimental={value}"

    def tags() -> tuple[bool, str]:
        values = [tag.strip() for tag in z.field("tags").split(",") if tag.strip()]
        return len(values) >= 3, f"{len(values)} tags"

    def icon() -> tuple[bool, str]:
        name = f"{TOP}/{z.field('icon')}"
        ok = name in z.names and PurePosixPath(name).suffix.lower() in IMAGE_SUFFIXES
        return ok, f"{name} {'found' if ok else 'missing'}"

    def no_binaries() -> tuple[bool, str]:
        found = []
        for name in z.names:
            suffix = PurePosixPath(name).suffix.lower()
            if (
                suffix in BINARY_SUFFIXES
                or suffix not in IMAGE_SUFFIXES
                and b"\0" in z.archive.read(name)
            ):
                found.append(name)
        return not found, f"binaries: {found}" if found else "none"

    def no_cache_or_tests() -> tuple[bool, str]:
        bad = [
            name
            for name in z.names
            if any(
                part in {"__pycache__", "tests", "test", ".git"} or part.startswith(".")
                for part in PurePosixPath(name).parts
            )
        ]
        return not bad, f"found: {bad}" if bad else "none"

    def python_compiles() -> tuple[bool, str]:
        errors = []
        for name in z.python_files():
            try:
                compile(z.text(name) or "", name, "exec")
            except SyntaxError as error:
                errors.append(f"{name}: {error}")
        return not errors, "; ".join(errors) or f"{len(z.python_files())} files compile"

    def no_engine_imports() -> tuple[bool, str]:
        bad = []
        for name in z.python_files():
            for node in ast.walk(ast.parse(z.text(name) or "")):
                roots = []
                if isinstance(node, ast.Import):
                    roots = [alias.name.split(".")[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    roots = [node.module.split(".")[0]]
                bad += [f"{name}:{root}" for root in roots if root in BANNED_IMPORTS]
        return not bad, f"found: {bad}" if bad else "plugin never imports the engine"

    def scoped_enums() -> tuple[bool, str]:
        bad = [name for name in z.python_files() if UNSCOPED_ENUM.search(z.text(name) or "")]
        return not bad, f"unscoped Qgis enums in: {bad}" if bad else "Qt6-safe message levels"

    return [
        ("zip size under 20 MiB", size),
        (f"single top folder {TOP}/", single_top),
        ("LICENSE file (no extension)", license_file),
        ("classFactory entry point", class_factory),
        ("metadata.txt present", metadata_present),
        ("metadata required fields", required_fields),
        (f"qgisMinimumVersion={MIN_QGIS}, allows QGIS 4", qgis_range),
        ("version is X.Y.Z and matches zip name", version_matches),
        ("version unique (tag + changelog)", version_unique),
        ("author email", author_email),
        ("homepage/repository/tracker URLs", urls),
        ("about: PyPI, venv, internet, Python 3.12", about_text),
        ("minimum engine version pinned in about", engine_pin),
        ("experimental=True", experimental),
        ("tags", tags),
        ("icon in zip", icon),
        ("no binaries", no_binaries),
        ("no __pycache__, tests or hidden files", no_cache_or_tests),
        ("Python files compile", python_compiles),
        ("no engine imports (ADR 0007)", no_engine_imports),
        ("scoped Qgis enums (QGIS 4)", scoped_enums),
    ]


def validate(path: Path, online: bool = False) -> bool:
    z = Zip(path)
    passed = True
    for title, check in rules(z, online):
        try:
            ok, detail = check()
        except Exception as error:  # noqa: BLE001 - a crashing rule is a failure
            ok, detail = False, f"{type(error).__name__}: {error}"
        passed = passed and ok
        print(f"{'PASS' if ok else 'FAIL'}  {title}: {detail}")
    print("RESULT:", "PASS" if passed else "FAIL")
    return passed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate a GeoQC QGIS plugin zip.")
    parser.add_argument("zip", type=Path)
    parser.add_argument("--online", action="store_true", help="also check that URLs answer")
    args = parser.parse_args(argv)
    if not args.zip.is_file():
        print(f"FAIL  zip exists: {args.zip}")
        return 1
    return 0 if validate(args.zip, args.online) else 1


if __name__ == "__main__":
    sys.exit(main())
