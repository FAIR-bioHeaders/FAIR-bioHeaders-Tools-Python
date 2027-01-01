"""An engine rejection is final: its error is raised, with a readable message,
and the Python reader does not run."""

import gzip
import json
import os
import subprocess
import sys

import pytest
import yaml
from engine_commands_test import run_cli
from jsonschema.exceptions import ValidationError
from migrate_test import RECORD, write_file

import bioheaders
from bioheaders import _engine, cli

V1 = {
    **RECORD,
    "schema": "https://w3id.org/fair-bioheaders/fhr/v1.0.0",
    "schemaVersion": "3.0",
}


@pytest.fixture
def no_python_reader(monkeypatch):
    def called(*args, **kwargs):
        raise AssertionError("the Python reader ran")

    monkeypatch.setattr(bioheaders, "load_yaml", called)
    monkeypatch.setattr(cli, "load_yaml", called)
    monkeypatch.setattr(cli, "SequenceScan", called)
    monkeypatch.setattr(bioheaders.fhr, "_fhr_validate_python", called)


LATE = b">a\nACGT\n;~genome: late\n"


@pytest.mark.parametrize("command", ["verify", "validate", "verify-links"])
@pytest.mark.parametrize(
    "changes, label, text",
    [
        (
            {"relatedLink": ["javascript:x"]},
            "FHR",
            "$.relatedLink[0]: the value uses the URI scheme 'javascript'; links must "
            "use an accepted scheme",
        ),
        ({"version": 1.5}, "FHR", "quote the value exactly as written"),
        ({"masking": "maybe"}, "FHR", "failed at $.masking"),
        ({"masking": "not-masked\n"}, "FHR", "must not contain a line break"),
        ({"genome": " "}, "FHR", "$.genome: ' ' must not be blank"),
        ({"schemaVersion": "9.9", "genome": None}, "FHR", "$.schemaVersion: '9.9'"),
        (
            {"schema": V1["schema"].replace("v1.0.0", "v9.9.9")},
            "FHR",
            "unsupported schema version",
        ),
        (
            {
                "schema": V1["schema"].replace("v1.0.0", "v0.5.0"),
                "schemaVersion": "2.0",
                "x-note": "a",
            },
            "FHR",
            "'x-note': extension fields (x- keys) are not allowed in a record that "
            "states the older schemaVersion",
        ),
        (
            {"schema": V1["schema"].replace("/fhr/", "/fhp/"), "schemaVersion": "2.0"},
            "FHP",
            "schema validation failed",
        ),
    ],
    ids=[
        "link",
        "number",
        "value",
        "line-break",
        "blank",
        "version-first",
        "release",
        "extension",
        "type",
    ],
)
def test_rejected_records(
    no_python_reader, monkeypatch, capsys, tmp_path, command, changes, label, text
):
    path = write_file(tmp_path / "x.fa", **{**V1, **changes})
    status, out, err = run_cli(monkeypatch, capsys, "rust", command, path)
    assert (status, out) == (1, "")
    last = err.splitlines()[-1]
    assert last.startswith(f"{label}: ") and text in last


@pytest.mark.parametrize("command", ["verify", "strip", "verify-links"])
def test_rejected_framing(no_python_reader, monkeypatch, capsys, tmp_path, command):
    path = write_file(tmp_path / "x.fa", payload=LATE)
    status, out, err = run_cli(monkeypatch, capsys, "rust", command, path)
    assert status == 1
    assert "FHR header line after sequence data" in err


def test_a_changed_file(no_python_reader, monkeypatch, capsys, tmp_path):
    path = write_file(tmp_path / "x.fa")
    path.write_bytes(path.read_bytes().replace(b"ACGT", b"ACGA", 1))
    status, _, err = run_cli(monkeypatch, capsys, "rust", "verify", path)
    # The warning about the older version still comes first.
    assert status == 1 and "FHR: warning: schemaVersion" in err.splitlines()[0]
    assert err.splitlines()[-1] == "FHR: Checksum verification failed"


@pytest.mark.parametrize(
    "data, message",
    [
        (b"a: 1\nb: c: d\n", "mapping values are not allowed in this context"),
        (b"a: 1\na: 2\n", "found duplicate key 'a'"),
        (b"a: 1\nb: [1\n", "nested too deeply or not written correctly"),
    ],
)
def test_yaml_errors_name_the_line(no_python_reader, data, message):
    previous = bioheaders.engine()
    bioheaders.set_engine("rust")
    try:
        with pytest.raises(ValueError) as error:
            bioheaders.fhr().input_yaml(data)
    finally:
        bioheaders.set_engine(previous)
    assert message in str(error.value)
    assert "(line 2)" in str(error.value)
    if "mapping" in message:  # Callers may catch either class.
        assert isinstance(error.value, yaml.YAMLError)


def test_schema_errors_keep_their_path(no_python_reader):
    previous = bioheaders.engine()
    bioheaders.set_engine("rust")
    record = bioheaders.fhr(
        **{**V1, "metadataAuthor": [{"name": "A"}, {"name": ""}], "checksum": "x"}
    )
    try:
        with pytest.raises(ValidationError) as error:
            record.fhr_validate()
    finally:
        bioheaders.set_engine(previous)
    assert error.value.json_path in ("$.metadataAuthor[1].name", "$.checksum")


@pytest.mark.parametrize("installed", ["None", "types.SimpleNamespace(**OLD)"])
def test_a_missing_or_wrong_engine(installed):
    code = (
        "import sys, types\n"
        "OLD = {'ABI_VERSION': '0.1', '__version__': '0.1.0'}\n"
        f"sys.modules['fair_bioheaders_tools'] = {installed}\n"
        "import bioheaders\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env={k: v for k, v in os.environ.items() if k != "BIOHEADERS_ENGINE"},
    )
    assert result.returncode == 1
    last = result.stderr.strip().splitlines()[-1]
    assert "EngineRequiredError" in last and "pip install" in last
    assert issubclass(bioheaders.EngineRequiredError, ImportError)


def test_json_data_has_no_fallback_events(monkeypatch, tmp_path):
    trace = tmp_path / "trace.jsonl"
    monkeypatch.setenv("BIOHEADERS_ENGINE_TRACE", str(trace))
    record = bioheaders.fhr(**{**V1, "checksum": "A" * 43 + "="})
    previous = bioheaders.engine()
    bioheaders.set_engine("rust")
    try:
        text = _engine.convert(record, "json", lambda: "python")
    finally:
        bioheaders.set_engine(previous)
    assert json.loads(text) == record.__dict__
    assert not trace.exists()


@pytest.mark.parametrize("command", ["verify", "validate"])
def test_line_numbers_count_every_line_of_the_file(
    monkeypatch, capsys, tmp_path, command
):
    path = tmp_path / "x.fa"
    path.write_bytes(b";a comment\n;~a: 1\n;another\n;~a: 2\n>x\nACGT\n")
    _, _, err = run_cli(monkeypatch, capsys, "rust", command, path)
    assert err.splitlines()[-1] == "FHR: found duplicate key 'a' (line 4)"


@pytest.mark.parametrize("command", ["verify", "strip", "validate"])
def test_damaged_gzip_is_named_before_the_errors_it_causes(
    monkeypatch, capsys, tmp_path, command
):
    """The damaged data reads as a late header line; the gzip error explains it."""
    content = b";~a: 1\n>x\nACGT\n;~b: 2\n"
    data = bytearray(gzip.compress(content))
    data[-6] ^= 0xFF  # the CRC
    path = tmp_path / "x.fa.gz"
    path.write_bytes(data)
    code, _, err = run_cli(monkeypatch, capsys, "rust", command, path)
    assert code == 1
    assert err.startswith(f"FHR: Invalid gzip input {path}: ")
