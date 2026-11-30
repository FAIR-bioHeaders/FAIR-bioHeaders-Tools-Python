# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""scripts/check_engine_pin.py: the engine-mode CI identity check (review of #14)."""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_engine_pin.py"
SPEC = importlib.util.spec_from_file_location("check_engine_pin", SCRIPT)
cep = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cep)


def test_inside(tmp_path):
    assert cep.inside(tmp_path / "a" / "b.py", tmp_path)
    assert cep.inside(tmp_path, tmp_path)
    assert not cep.inside(tmp_path.parent / "elsewhere.py", tmp_path)
    assert not cep.inside(str(tmp_path) + "-sibling/x.py", tmp_path)


def test_toolkit_imported_from_the_checkout_is_refused(tmp_path):
    """When the source tree's bioheaders shadows the installed toolkit (as
    `poetry -C <checkout> run python -` did before the fix: the checkout was
    first on sys.path), the check fails instead of validating the source."""
    pin = tmp_path / "pin.json"
    pin.write_text(json.dumps({"version": "0", "abi": "0.0"}))
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--pin", str(pin), "--checkout", str(ROOT)],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT)},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert "imported from the checkout" in result.stderr


def test_check_refuses_a_module_located_in_the_checkout(monkeypatch, tmp_path):
    import bioheaders

    monkeypatch.setattr(
        bioheaders, "__file__", str(tmp_path / "bioheaders" / "__init__.py")
    )
    with pytest.raises(cep.PinError, match="imported from the checkout"):
        cep.check({"version": "0", "abi": "0.0"}, tmp_path)
