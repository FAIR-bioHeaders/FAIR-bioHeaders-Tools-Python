# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""The engine: its presence, its version and the reading of files with it."""

import base64
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import bioheaders
from bioheaders import _engine

FHR = (
    ";~schema: https://w3id.org/fair-bioheaders/fhr/v0.6.0\n"
    ";~schemaVersion: '2.1'\n"
    ";~genome: Synthetic genome\n"
    ";~taxon:\n;~  name: Homo sapiens\n;~  uri: https://identifiers.org/taxonomy:9606\n"
    ";~version: '0.0.1'\n;~metadataAuthor:\n;~- name: A\n;~assemblyAuthor:\n;~- name: B\n"
    ";~dateCreated: '2022-03-21'\n;~masking: soft-masked\n"
)


def fasta(header=FHR, body=">s\nACGT\n"):
    data = (header + body).encode()
    digest = base64.b64encode(hashlib.new("sha512_256", data).digest()).decode()
    return (header + f";~checksum: {digest}\n" + body).encode()


def import_bioheaders(**variables):
    return subprocess.run(
        [sys.executable, "-c", "import bioheaders"],
        env={k: v for k, v in os.environ.items() if k != "BIOHEADERS_ENGINE"}
        | variables,
        capture_output=True,
        text=True,
    )


def test_missing_engine_fails_on_import(tmp_path):
    """The message names the package to install."""
    (tmp_path / "fair_bioheaders_tools.py").write_text("raise ImportError('absent')\n")
    result = import_bioheaders(PYTHONPATH=str(tmp_path))
    assert result.returncode == 1
    assert "pip install 'fair-bioheaders-tools>=0.11.0,<0.12'" in result.stderr


@pytest.mark.parametrize("value", [None, "", "rust", "python"])
def test_the_engine_variable_has_no_effect(value):
    """Only ``python``, which chose the removed Python reader, gets a warning."""
    variables = {} if value is None else {"BIOHEADERS_ENGINE": value}
    result = import_bioheaders(**variables)
    assert result.returncode == 0, result.stderr
    if value == "python":
        assert "0.14.1" in result.stderr and "no effect" in result.stderr
    else:
        assert result.stderr == ""


def test_incompatible_engine_is_refused(monkeypatch):
    import fair_bioheaders_tools

    monkeypatch.setattr(fair_bioheaders_tools, "ABI_VERSION", "9.9")
    with pytest.raises(bioheaders.EngineRequiredError, match="ABI"):
        _engine.start()


def test_install_hint_names_the_pinned_engine():
    """The hint follows .github/engine-pin.json's commit and ABI: with a
    released engine at this ABI it says to pip install it; until one exists,
    to build from that commit. pyproject.toml and the container name the same
    versions."""
    pin = json.loads(
        (Path(__file__).parents[1] / ".github" / "engine-pin.json").read_text()
    )
    assert _engine.ENGINE_COMMIT == pin["commit"]
    assert _engine.REQUIRED_ABI == pin["abi"]
    hint = _engine.install_hint()
    if _engine.ENGINE_RELEASED:
        root = Path(__file__).parents[1]
        assert (
            f'fair-bioheaders-tools = "{_engine.ENGINE_VERSIONS}"'
            in (root / "pyproject.toml").read_text()
        )
        assert (
            f"fair-bioheaders-tools{_engine.ENGINE_VERSIONS}\n"
            in (root / "docker" / "requirements.in").read_text()
        )
        assert f"'fair-bioheaders-tools{_engine.ENGINE_VERSIONS}'" in hint
    else:
        assert (
            f"@{pin['commit']}#subdirectory=crates/fair-bioheaders-tools-python" in hint
        )
        assert f"has ABI {pin['abi']} yet" in hint


def test_reads_and_validates():
    record = bioheaders.fhr()
    record.input_fasta(fasta())
    assert record.genome == "Synthetic genome"
    record.fhr_validate()


def test_engine_reads_with_the_family_1_profile():
    # Named, not the binding's default: the toolkit's schemas are
    # Specification v1.0.0's, the engine's family-1 profile.
    assert _engine.PROFILE == "family-1"
    assert _engine._native_engine().provenance["profile_id"] == "family-1"


def test_error_classes_and_messages():
    from jsonschema.exceptions import ValidationError

    record = bioheaders.fhr()
    record.input_fasta(fasta(FHR.replace("soft-masked", "maybe")))
    with pytest.raises(ValidationError) as error:
        record.fhr_validate()
    assert error.value.json_path == "$.masking"
    with pytest.raises(ValueError, match="FHR header line after sequence data at line"):
        bioheaders.fhr().input_fasta(fasta() + b";~late: 1\n")


def test_ecma_dollar_decision_9():
    """Decision 9: ECMA-262 $ does not match before a final line feed (the
    toolkit's translation has done the same since 0.13.0; 0.12.0 did not)."""
    from jsonschema.exceptions import ValidationError

    record = bioheaders.fhr()
    record.input_fasta(
        fasta(FHR.replace("masking: soft-masked", 'masking: "soft-masked\\n"'))
    )
    with pytest.raises(ValidationError) as error:
        record.fhr_validate()
    assert error.value.json_path == "$.masking"


@pytest.mark.parametrize("source", ["bytes", "path", "gzip-path"])
def test_late_header_is_caught(source, tmp_path):
    """Reading a header checks the whole input for late header lines (R10;
    decision of 2026-11-28, option A)."""
    import gzip

    from bioheaders.cli import read_metadata

    data = fasta(body=">s\n" + "ACGT\n" * (1 << 20) + ";~genome: late\n")
    path = tmp_path / "x.fhr.fasta"
    if source == "gzip-path":
        path = tmp_path / "x.fhr.fasta.gz"
        path.write_bytes(gzip.compress(data))
    else:
        path.write_bytes(data)
    with pytest.raises(ValueError, match="^FHR header line after sequence data at"):
        if source == "bytes":
            bioheaders.fhr().input_fasta(data)
        else:
            read_metadata(str(path), format_name="fasta")


def _gzip_cases(data):
    """gzip transport controls (FORMAT.md R1) around ``data``. ``open_input``
    decodes them; they do not test the engine's own gzip decoder."""
    import gzip
    import zlib

    member = gzip.compress(data, mtime=0)
    cases = {
        "gzip": member,
        "nul-padding": member + b"\0" * 7,
        "trailing-garbage": member + b"x",
        "truncated": member[:-4],
        "crc-mismatch": member[:-8] + bytes([member[-8] ^ 0xFF]) + member[-7:],
    }
    header = bytearray(member[:10])
    header[3] |= 2  # FHCRC
    crc = zlib.crc32(bytes(header)) & 0xFFFF
    for name, value in (("fhcrc", crc), ("fhcrc-bad", crc ^ 1)):
        cases[name] = bytes(header) + value.to_bytes(2, "little") + member[10:]
    return cases


@pytest.mark.parametrize("kind", [bytes, bytearray, memoryview])
def test_library_input_types(kind):
    record = bioheaders.fhr()
    for form, text in (
        ("fasta", fasta()),
        ("yaml", b"genome: g\n"),
        ("json", b'{"genome": "g"}'),
    ):
        getattr(record, f"input_{form}")(kind(text))
        assert record.genome in ("g", "Synthetic genome")


def test_reading_outcomes(tmp_path):
    """A tampered payload is read: reading computes no digest."""
    from bioheaders.cli import read_metadata

    good = fasta(body=">s\n" + "ACGT\n" * 1000)
    late = fasta(body=">s\nACGT\n;~genome: late\n")
    cases = {
        "valid": good,
        "tampered": good[:-3] + b"TT\n",
        "late": late,
        "late-cr": fasta(body=">s\nACGT\r;~genome: late\n"),
        "late-gzip": _gzip_cases(late)["gzip"],
        **_gzip_cases(good),
    }
    expected = bioheaders.fhr()
    expected.input_fasta(good)
    read = set()
    for name, data in cases.items():
        path = tmp_path / name
        path.write_bytes(data)
        try:
            record = read_metadata(str(path), format_name="fasta")
        except ValueError as error:
            if name.startswith("late"):
                assert "FHR header line after sequence data" in str(error), name
            continue
        read.add(name)
        assert record.__dict__ == expected.__dict__, name
    assert read == {"valid", "tampered", "gzip", "nul-padding", "fhcrc"}


def _gzip_magic_cases():
    """Inputs that are still gzip when they are read: name to a function that
    reads one into a record."""
    import gzip
    import io

    from bioheaders.cli import read_metadata

    plain = fasta()
    yaml_text = "".join(line[2:] + "\n" for line in FHR.splitlines()).encode()
    json_text = json.dumps({"schema": "x", "schemaVersion": "2.1"}).encode()

    def path_of(name, data):
        def read(record, tmp_path):
            path = tmp_path / name
            path.write_bytes(data)
            record.__dict__.update(
                read_metadata(str(path), format_name="fasta").__dict__
            )

        return read

    return {
        # open_input decodes the outer member; the inner one is data.
        "gzip-gzip-path": path_of("x.fa.gz", gzip.compress(gzip.compress(plain))),
        # BGZF is gzip: a BGZF member inside gzip, and gzip inside BGZF.
        "bgzf-in-gzip-path": path_of("x.fa.gz", gzip.compress(_bgzf(plain))),
        "gzip-in-bgzf-path": path_of("x.fa.gz", _bgzf(gzip.compress(plain))),
        # Data given to a method is not decompressed.
        "fasta-bytes": lambda r, _: r.input_fasta(gzip.compress(plain)),
        "fasta-stream": lambda r, _: r.input_fasta(io.BytesIO(gzip.compress(plain))),
        "gfa-stream": lambda r, _: r.input_gfa(
            io.BytesIO(gzip.compress(plain.replace(b";~", b"#~")))
        ),
        "gff3-bytes": lambda r, _: r.input_gff3(
            gzip.compress(b"##gff-version 3\n" + plain.replace(b";~", b"#~"))
        ),
        "yaml-bytes": lambda r, _: r.input_yaml(gzip.compress(yaml_text)),
        "yaml-stream": lambda r, _: r.input_yaml(io.BytesIO(gzip.compress(yaml_text))),
        "json-stream": lambda r, _: r.input_json(io.BytesIO(gzip.compress(json_text))),
        # A junk line with the magic, before a header.
        "fasta-magic-line": lambda r, _: r.input_fasta(b"\x1f\x8b\n" + plain),
        # A stream whose magic arrives one byte at a time.
        "fasta-trickle": lambda r, _: r.input_fasta(_Trickle(gzip.compress(plain))),
    }


def _bgzf(data):
    """``data`` as BGZF, written by the toolkit's writer."""
    import io

    from bioheaders.cli import BgzfWriter

    output = io.BytesIO()
    writer = BgzfWriter(output)
    writer.write(data)
    writer.close()
    return output.getvalue()


class _Trickle:
    """A binary stream returning one byte per read."""

    def __init__(self, data):
        self.data = data

    def read(self, size=-1):
        chunk, self.data = self.data[:1], self.data[1:]
        return chunk


@pytest.mark.parametrize("name", sorted(_gzip_magic_cases()))
def test_data_that_is_still_gzip_is_refused(name, tmp_path):
    """``open_input`` decompresses a file once, and the methods take data that is
    not compressed. The engine would decompress it, so it never gets there."""
    record = bioheaders.fhr()
    with pytest.raises(ValueError, match="still gzip-compressed; decompress it first"):
        _gzip_magic_cases()[name](record, tmp_path)
    assert record.__dict__ == {}


def test_gzip_and_bgzf_files_are_read(tmp_path):
    import gzip

    from bioheaders.cli import read_metadata

    data = fasta()
    record = bioheaders.fhr()
    record.input_fasta(data)
    for content in (gzip.compress(data), _bgzf(data)):
        path = tmp_path / "x.fa.gz"
        path.write_bytes(content)
        found = read_metadata(str(path), format_name="fasta")
        assert found.__dict__ == record.__dict__


def test_validate_never_passes_a_blocked_record(monkeypatch):
    """Review 6091339996 finding 1 (PR #217): when the engine blocks validation
    (here the metadata_bytes limit on the serialised record), fhr_validate raises
    the engine's limit, for a well-formed and for a malformed record."""
    monkeypatch.setattr(bioheaders, "MAX_METADATA_BYTES", 1024)
    record = bioheaders.fhr()
    record.input_fasta(fasta())
    record.__dict__["x-pad"] = "y" * 2048
    for masking in ("maybe", "soft-masked"):
        record.__dict__["masking"] = masking
        with pytest.raises(ValueError, match="exceeds the .* size limit"):
            record.fhr_validate()


def test_verify_command(tmp_path):
    path = tmp_path / "x.fhr.fasta"
    path.write_bytes(fasta())
    env = {"PATH": ""}
    command = [
        sys.executable,
        "-c",
        "import sys; from bioheaders.cli import fasta_validate_main as m; sys.argv=['x', sys.argv[1]]; sys.exit(m())",
        str(path),
    ]
    result = subprocess.run(command, capture_output=True, text=True, env=env)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "Checksum verified."
    tampered = fasta()[:-2] + b"A\n"
    path.write_bytes(tampered)
    result = subprocess.run(command, capture_output=True, text=True, env=env)
    assert result.returncode == 1
    assert result.stderr.strip() == "FHR: Checksum verification failed"
