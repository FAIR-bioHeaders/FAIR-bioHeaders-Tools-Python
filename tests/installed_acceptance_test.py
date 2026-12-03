# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Installed-package acceptance: prove supported Python behavior does not depend
on a FAIR-bioHeaders-Tools source checkout.

These tests run the real installed ``bioheaders`` package and CLI commands from
outside the source tree. They verify that:

1. The imported ``bioheaders`` package comes from an installed location, not
   from the source checkout.
2. Bundled resources (schemas, context, pins) are loaded from the installed
   package, not from the source tree.
3. Representative real API and CLI operations succeed using only installed
   artifacts.
4. A negative control confirms the guard detects an accidental dependency on a
   source checkout (editable install or manipulated ``PYTHONPATH``).

Run with ``FHR_REQUIRE_INSTALLED=1`` to make a missing installed package a
failure instead of a skip. When the package is installed in the test
environment (e.g. via ``pip install .``), the tests execute real operations.
"""

import json
import os
import subprocess
import sys
import sysconfig
from importlib import metadata, resources
from pathlib import Path

import pytest

_env_root = os.environ.get("FHR_TOOLS_PYTHON_ROOT")
ROOT = Path(_env_root).resolve() if _env_root else Path(__file__).resolve().parents[1]

# The retained Tools source checkout (if available).  Used to exclude
# imports from that tree as well, so a Tools checkout cannot masquerade as
# an installed package.
_tools_root_env = os.environ.get("FHR_TOOLS_ROOT")
TOOLS_ROOT = Path(_tools_root_env).resolve() if _tools_root_env else None
# Auto-detect common Tools checkout locations when no env var is set.
if TOOLS_ROOT is None:
    for candidate in (
        Path("/Users/molik/Code/FHR/FAIR-bioHeaders-Tools"),
        Path("/home/runner/work/FAIR-bioHeaders-Tools/FAIR-bioHeaders-Tools"),
    ):
        if candidate.is_dir():
            TOOLS_ROOT = candidate.resolve()
            break


def _is_inside_checkout(path):
    """Return True if *path* lies inside any known source checkout tree."""
    try:
        resolved = path.resolve()
    except (OSError, ValueError):
        return False
    for root in (ROOT, TOOLS_ROOT):
        if root is None:
            continue
        try:
            resolved.relative_to(root)
            return True
        except ValueError:
            pass
    return False


def _unavailable(reason):
    if os.environ.get("FHR_REQUIRE_INSTALLED") == "1":
        pytest.fail(reason)
    pytest.skip(reason)


def _run_cli(*args, cwd):
    # Do not accept a similarly named script from a different environment.
    script = Path(sysconfig.get_path("scripts")) / (
        "bioheaders.exe" if os.name == "nt" else "bioheaders"
    )
    if not script.is_file() or _is_inside_checkout(script):
        _unavailable(f"installed bioheaders CLI unavailable: {script}")
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    return subprocess.run(
        [str(script), *map(str, args)],
        cwd=cwd,
        capture_output=True,
        env=env,
        check=False,
    )


@pytest.fixture
def installed_package_guard():
    """The imported package must not come from any source checkout."""
    try:
        import bioheaders
    except ImportError as exc:
        _unavailable(f"installed bioheaders package unavailable: {exc}")

    pkg_file = Path(bioheaders.__file__).resolve()
    if _is_inside_checkout(pkg_file):
        _unavailable(f"bioheaders imported from source checkout: {pkg_file}")
    return bioheaders


@pytest.fixture
def example():
    path = ROOT / "examples" / "example.fhr.yaml"
    assert path.is_file(), f"fixture missing: {path}"
    return path


def test_installed_package_location(installed_package_guard):
    assert not _is_inside_checkout(Path(installed_package_guard.__file__))


def test_installed_cli_version(installed_package_guard, tmp_path):
    result = _run_cli("--version", cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.decode().strip() == metadata.version("fair-bioheaders")


def test_installed_cli_help(installed_package_guard, tmp_path):
    result = _run_cli("--help", cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    for name in ("convert", "validate", "combine", "strip", "verify", "checksum"):
        assert name in result.stdout.decode(), f"missing command: {name}"


def test_installed_cli_validate_real_operation(
    installed_package_guard, example, tmp_path
):
    result = _run_cli("validate", example, cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert b"valid" in result.stdout.lower() or b"valid" in result.stderr.lower()


def test_installed_cli_convert_roundtrip(installed_package_guard, example, tmp_path):
    out = tmp_path / "result.json"
    result = _run_cli("convert", example, out, "--to", "json", cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert out.is_file()
    result = _run_cli("validate", out, cwd=tmp_path)
    assert result.returncode == 0, result.stderr


def test_installed_api_real_operation(installed_package_guard, example):
    from bioheaders.cli import read_metadata

    data = read_metadata(example)
    assert data.genome == "Synthetic human reference example"
    assert data.schema.startswith("https://w3id.org/fair-bioheaders/fhr/")


def test_installed_bundled_resources(installed_package_guard):
    root = resources.files(installed_package_guard)
    for name in (
        "fhr_schema.json",
        "fhp_schema.json",
        "fhgff3_schema.json",
        "fhr.context.jsonld",
        "fhp.context.jsonld",
        "pins.json",
        "schemas/bundled.json",
    ):
        resource = root
        for component in name.split("/"):
            resource = resource.joinpath(component)
        assert resource.is_file(), f"resource missing: {name}"
        with resources.as_file(resource) as path:
            assert not _is_inside_checkout(path), f"resource inside checkout: {path}"
            assert isinstance(json.loads(path.read_text(encoding="utf-8")), dict), name


def test_negative_control_editable_install_detection(tmp_path):
    """Negative control: the guard detects checkout-sourced imports.

    Simulates an accidental dependency on a source checkout by:
    1. Setting PYTHONPATH to the Tools-Python checkout and verifying the guard rejects it.
    2. Setting PYTHONPATH to the Tools checkout (if available) and verifying the guard rejects it.
    3. Verifying the guard accepts a genuinely outside path.
    """
    # Test 1: Tools-Python checkout poisoning
    if ROOT.exists():
        env = {
            **os.environ,
            "PYTHONPATH": str(ROOT),
            "FHR_TOOLS_PYTHON_ROOT": str(ROOT),
            "FHR_REQUIRE_INSTALLED": "1",
        }
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                f"{Path(__file__).resolve()}::test_installed_package_location",
            ],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode != 0, "Tools-Python checkout not detected"
        assert "bioheaders imported from source checkout:" in (
            result.stdout + result.stderr
        ), "Tools-Python guard message missing"

    # Test 2: Tools checkout poisoning (if available)
    if TOOLS_ROOT is not None and TOOLS_ROOT.exists():
        env = {
            **os.environ,
            "PYTHONPATH": str(TOOLS_ROOT),
            "FHR_TOOLS_ROOT": str(TOOLS_ROOT),
            "FHR_REQUIRE_INSTALLED": "1",
        }
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                f"{Path(__file__).resolve()}::test_installed_package_location",
            ],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode != 0, "Tools checkout not detected"
        assert "bioheaders imported from source checkout:" in (
            result.stdout + result.stderr
        ), "Tools guard message missing"

    # Test 3: Verify guard accepts a genuinely outside path
    outside_path = Path("/tmp") / "site-packages" / "bioheaders" / "__init__.py"
    assert not _is_inside_checkout(outside_path), "outside path misclassified"
