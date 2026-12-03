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
from importlib import metadata, resources, util
from pathlib import Path

import pytest

_env_root = os.environ.get("FHR_TOOLS_PYTHON_ROOT")
ROOT = Path(_env_root).resolve() if _env_root else Path(__file__).resolve().parents[1]


def _unavailable(reason):
    if os.environ.get("FHR_REQUIRE_INSTALLED") == "1":
        pytest.fail(reason)
    pytest.skip(reason)


@pytest.fixture
def installed_distribution():
    """Find Toolkit metadata only in this interpreter's install locations."""
    roots = sorted(
        {Path(sysconfig.get_path(kind)).resolve() for kind in ("purelib", "platlib")}
    )
    matches = [
        dist
        for dist in metadata.Distribution.discover(
            name="fair-bioheaders", path=[str(root) for root in roots]
        )
        if Path(dist.locate_file("")).resolve() in roots
    ]
    if len(matches) != 1 or matches[0].files is None:
        _unavailable("expected one installed fair-bioheaders wheel file manifest")
    return matches[0]


def _check_wheel_path(dist, name, path):
    """Match the precise wheel file, not just a path outside known checkouts."""
    install_root = Path(dist.locate_file("")).resolve()
    expected = Path(dist.locate_file(name)).resolve()
    if (
        path is None
        or name not in {entry.as_posix() for entry in dist.files}
        or not expected.is_relative_to(install_root)
        or Path(path).resolve() != expected
        or not expected.is_file()
    ):
        _unavailable(
            f"not a file from the installed fair-bioheaders wheel: {name}: {path}"
        )


def _run_cli(*args, cwd):
    # Do not accept a similarly named script from a different environment.
    script = Path(sysconfig.get_path("scripts")) / (
        "bioheaders.exe" if os.name == "nt" else "bioheaders"
    )
    if not script.is_file():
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
def installed_package_guard(installed_distribution):
    """Reject unexpected origins before using the package in the tests."""
    spec = util.find_spec("bioheaders")
    origin = spec.origin if spec is not None else None
    _check_wheel_path(installed_distribution, "bioheaders/__init__.py", origin)

    import bioheaders

    _check_wheel_path(
        installed_distribution, "bioheaders/__init__.py", bioheaders.__file__
    )
    return bioheaders


@pytest.fixture
def example():
    path = ROOT / "examples" / "example.fhr.yaml"
    assert path.is_file(), f"fixture missing: {path}"
    return path


def test_installed_package_location(installed_package_guard, installed_distribution):
    _check_wheel_path(
        installed_distribution,
        "bioheaders/__init__.py",
        installed_package_guard.__file__,
    )


def test_installed_cli_version(
    installed_package_guard, installed_distribution, tmp_path
):
    result = _run_cli("--version", cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.decode().strip() == installed_distribution.version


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


def test_installed_api_real_operation(
    installed_package_guard, installed_distribution, example
):
    spec = util.find_spec("bioheaders.cli")
    origin = spec.origin if spec is not None else None
    _check_wheel_path(installed_distribution, "bioheaders/cli.py", origin)
    from bioheaders.cli import read_metadata

    data = read_metadata(example)
    assert data.genome == "Synthetic human reference example"
    assert data.schema.startswith("https://w3id.org/fair-bioheaders/fhr/")


def test_installed_bundled_resources(installed_package_guard, installed_distribution):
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
            _check_wheel_path(installed_distribution, f"bioheaders/{name}", path)
            assert isinstance(json.loads(path.read_text(encoding="utf-8")), dict), name


@pytest.mark.parametrize(
    "source", ["tools-python", "retained-tools", "alternate-worktree"]
)
def test_negative_control_editable_install_detection(tmp_path, source):
    """Both real source repositories and an unlisted tree must be rejected.

    Source paths configure poisoning fixtures only: the positive origin guard
    accepts exclusively manifest files in this interpreter's installation.
    """
    if os.environ.get("FHR_REQUIRE_INSTALLED") != "1":
        pytest.skip("source-origin control runs in isolated wheel CI")
    if source == "tools-python":
        worktree = ROOT
    elif source == "retained-tools":
        retained = os.environ.get("FHR_RETAINED_TOOLS_ROOT")
        assert retained, "retained-Tools poisoning fixture must be supplied"
        worktree = Path(retained).resolve()
    else:
        worktree = tmp_path / "unlisted-worktree"
        (worktree / "bioheaders").mkdir(parents=True)
        (worktree / "bioheaders" / "__init__.py").write_text(
            "# uninstalled fixture\n", encoding="utf-8"
        )
    package = worktree / "bioheaders"
    assert (package / "__init__.py").is_file(), f"poisoning fixture missing: {package}"
    env = {**os.environ, "PYTHONPATH": str(worktree)}
    # The guard must not need to know the other checkout's location to reject it.
    env.pop("FHR_TOOLS_ROOT", None)
    env.pop("FHR_RETAINED_TOOLS_ROOT", None)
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
    assert result.returncode == 1, result.stdout + result.stderr
    assert "not a file from the installed fair-bioheaders wheel:" in result.stdout
    assert str(package / "__init__.py") in result.stdout
