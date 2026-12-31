# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""The Rust engine backend (Project 14, specs/006 FR-052a)."""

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


#: Skip reason when the engine is absent, which only a run on the Python reader
#: (``BIOHEADERS_ENGINE=python``) can get past. CI always has it.
ENGINE_NOT_RUN = (
    "NOT_RUN: this test needs the fair-bioheaders-tools engine, which is not "
    "installed (.github/engine-pin.json names the release)"
)


def require_engine():
    """The engine module, or NOT_RUN when it is absent.

    FHR_REQUIRE_ENGINE=1 (set by the engine-mode CI job, which builds the
    engine from .github/engine-pin.json) turns that skip into a failure, so an
    engine-mode run can never pass by skipping (native-language CI rule).
    """
    try:
        import fair_bioheaders_tools
    except ImportError:
        if os.environ.get("FHR_REQUIRE_ENGINE") == "1":
            pytest.fail(f"{ENGINE_NOT_RUN} (FHR_REQUIRE_ENGINE=1 is set)")
        pytest.skip(ENGINE_NOT_RUN)
    return fair_bioheaders_tools


def fasta(header=FHR, body=">s\nACGT\n"):
    data = (header + body).encode()
    digest = base64.b64encode(hashlib.new("sha512_256", data).digest()).decode()
    return (header + f";~checksum: {digest}\n" + body).encode()


@pytest.fixture
def rust():
    require_engine()
    previous = bioheaders.engine()
    bioheaders.set_engine("rust")
    yield
    bioheaders.set_engine(previous)


def test_required_engine_absent_fails_instead_of_skipping(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def refuse(name, *args, **kwargs):
        if name == "fair_bioheaders_tools":
            raise ImportError("not installed")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", refuse)
    monkeypatch.setenv("FHR_REQUIRE_ENGINE", "1")
    with pytest.raises(pytest.fail.Exception, match="FHR_REQUIRE_ENGINE=1"):
        require_engine()
    monkeypatch.delenv("FHR_REQUIRE_ENGINE")
    with pytest.raises(pytest.skip.Exception, match="NOT_RUN"):
        require_engine()


def test_default_backend_is_the_engine():
    require_engine()
    probe = "import bioheaders; print(bioheaders.engine())"
    for value, expected in ((None, "rust"), ("", "rust"), ("python", "python")):
        env = {k: v for k, v in os.environ.items() if k != "BIOHEADERS_ENGINE"}
        if value is not None:
            env["BIOHEADERS_ENGINE"] = value
        run = subprocess.run(
            [sys.executable, "-c", probe], env=env, capture_output=True, text=True
        )
        assert (run.returncode, run.stdout.strip()) == (0, expected), run.stderr


def test_missing_engine_fails_on_import(tmp_path):
    """No silent fallback: the message names the package to install."""
    (tmp_path / "fair_bioheaders_tools.py").write_text("raise ImportError('absent')\n")
    env = {k: v for k, v in os.environ.items() if k != "BIOHEADERS_ENGINE"}
    env["PYTHONPATH"] = str(tmp_path)
    run = subprocess.run(
        [sys.executable, "-c", "import bioheaders"],
        env=env,
        capture_output=True,
        text=True,
    )
    assert run.returncode == 1
    assert "pip install 'fair-bioheaders-tools>=0.11.0,<0.12'" in run.stderr


def test_unknown_backend_is_refused():
    assert _engine.BACKENDS == ("python", "rust")
    with pytest.raises(ValueError, match="unknown engine"):
        bioheaders.set_engine("java")


def test_rust_without_engine_is_an_import_error(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def refuse(name, *args, **kwargs):
        if name == "fair_bioheaders_tools":
            raise ImportError("not installed")
        return real_import(name, *args, **kwargs)

    previous = bioheaders.engine()
    monkeypatch.setattr(builtins, "__import__", refuse)
    with pytest.raises(ImportError, match="fair-bioheaders-tools"):
        bioheaders.set_engine("rust")
    assert bioheaders.engine() == previous  # unchanged: no silent switch


def test_incompatible_engine_is_refused(monkeypatch):
    engine = require_engine()
    monkeypatch.setattr(engine, "ABI_VERSION", "9.9")
    with pytest.raises(ImportError, match="ABI"):
        bioheaders.set_engine("rust")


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


def test_rust_reads_and_validates(rust):
    record = bioheaders.fhr()
    record.input_fasta(fasta())
    assert record.genome == "Synthetic genome"
    record.fhr_validate()


def test_engine_reads_with_the_family_1_profile(rust):
    # Named, not the binding's default: the toolkit's schemas are
    # Specification v1.0.0's, the engine's family-1 profile.
    assert _engine.PROFILE == "family-1"
    assert _engine._native_engine().provenance["profile_id"] == "family-1"


def test_rust_errors_keep_python_classes_and_messages(rust):
    from jsonschema.exceptions import ValidationError

    record = bioheaders.fhr()
    record.input_fasta(fasta(FHR.replace("soft-masked", "maybe")))
    with pytest.raises(ValidationError) as error:
        record.fhr_validate()
    assert error.value.json_path == "$.masking"
    with pytest.raises(ValueError, match="FHR header line after sequence data at line"):
        bioheaders.fhr().input_fasta(fasta() + b";~late: 1\n")


def test_rust_applies_ecma_dollar_decision_9(rust):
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
def test_late_header_is_caught_identically_in_both_modes(source, tmp_path):
    """Decision of 2026-11-28 (option A): the engine's Validate is header-only,
    but the toolkit's read paths keep the Python reader's whole-input R10 check
    in engine mode, with the same exception and message."""
    import gzip

    require_engine()
    from bioheaders.cli import read_metadata

    data = fasta(body=">s\n" + "ACGT\n" * (1 << 20) + ";~genome: late\n")
    path = tmp_path / "x.fhr.fasta"
    if source == "gzip-path":
        path = tmp_path / "x.fhr.fasta.gz"
        path.write_bytes(gzip.compress(data))
    else:
        path.write_bytes(data)
    outcomes = {}
    previous = bioheaders.engine()
    try:
        for mode in ("python", "rust"):
            bioheaders.set_engine(mode)
            with pytest.raises(ValueError) as error:
                if source == "bytes":
                    bioheaders.fhr().input_fasta(data)
                else:
                    read_metadata(str(path), format_name="fasta")
            outcomes[mode] = (type(error.value), str(error.value))
    finally:
        bioheaders.set_engine(previous)
    assert outcomes["rust"] == outcomes["python"]
    assert outcomes["python"][1].startswith(
        "FHR header line after sequence data at line"
    )


def _gzip_cases(data):
    """gzip transport controls (FORMAT.md R1) around ``data``. Through the
    read hook their outcomes are unchanged because the transport is still
    Python's (``open_input``'s ``_GzipStream``); they do not test the
    engine's own gzip decoder."""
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


@pytest.mark.parametrize("feature", [True, False])
def test_read_hook_operation_and_outcomes(feature, monkeypatch, tmp_path):
    """specs/018 (FAIR-bioHeaders-Tools): the read hook frames the whole input
    with the engine's validate-whole, which computes no digest, when the
    engine has it, and with verify otherwise. Either way every outcome and
    message is the Python reader's: late FHR lines (R10) and a tampered
    payload, which validate-only does not check. The gzip controls'
    outcomes are unchanged because the transport is still Python's: the
    hook receives the toolkit's decoded stream."""
    from bioheaders.cli import read_metadata

    engine = require_engine()
    if feature and "validate-whole" not in getattr(engine, "OPERATIONS", ()):
        # The pin has validate-whole (Tools#293), so an engine-mode run on
        # it must test the route, not skip it (review F2).
        if os.environ.get("FHR_REQUIRE_ENGINE") == "1":
            pytest.fail("the engine has no validate-whole (FHR_REQUIRE_ENGINE=1)")
        pytest.skip("NOT_RUN: the engine predates validate-whole")
    monkeypatch.setattr(_engine, "has_feature", lambda name: feature)
    operations = []
    run = _engine._run

    def recording(stream, operation, container, tee=None):
        operations.append(operation)
        return run(stream, operation, container, tee)

    monkeypatch.setattr(_engine, "_run", recording)
    good = fasta(body=">s\n" + "ACGT\n" * 1000)
    tampered = good[:-3] + b"TT\n"
    cases = {
        "valid": good,
        "tampered": tampered,
        "late": fasta(body=">s\nACGT\n;~genome: late\n"),
        "late-cr": fasta(body=">s\nACGT\r;~genome: late\n"),
    }
    cases.update(_gzip_cases(good))
    cases["late-gzip"] = _gzip_cases(cases["late"])["gzip"]
    previous = bioheaders.engine()
    try:
        for name, data in cases.items():
            path = tmp_path / name
            path.write_bytes(data)
            outcomes = {}
            for mode in ("python", "rust"):
                bioheaders.set_engine(mode)
                operations.clear()
                try:
                    record = read_metadata(str(path), format_name="fasta")
                    outcomes[mode] = ("ok", record.__dict__)
                except Exception as error:  # noqa: BLE001 - compared below
                    outcomes[mode] = (type(error), str(error))
                if mode == "rust":
                    assert operations == [
                        "validate-whole" if feature else "verify"
                    ], name
            assert outcomes["rust"] == outcomes["python"], name
            if name in ("valid", "tampered", "gzip", "nul-padding", "fhcrc"):
                assert outcomes["rust"][0] == "ok", name
            else:
                assert outcomes["rust"][0] != "ok", name
    finally:
        bioheaders.set_engine(previous)


#: Review of Tools#293 (F8), fuzzed case 398: gzip(gzip(an FHP FASTA)), the
#: inner member a stored block (its bytes readable as they are).
CASE_398 = base64.b64decode(
    "H4sIAAAAAAAC/42S3W7aQBCFaXJT8RKdO9pIBvNTWhylEqVynZK0AQJKudush3iFd9faXUOQqrxA"
    "ni0v0mdo1Y5NCbmJVF9Y1uycc76Z9av7l5Xy+fPi4PD3r+M7yxOULIDEucwGjca6LeK6NjeNBRPG"
    "uxY6QRajsY1FkjVWfr1T96s71YzqQqsAas26X6NyZrRDLTGAyUa5BJ3gEEYXwLVaaCOZ4ghlj1Bg"
    "0RVGOjccLzcZaTKDseAOY6o7dkvG9AGgWGEYaanBskygsmU5N2JPLWJUTiwEAZXwpVzLTdDr+l1q"
    "Xz0l3bJKdCxmjvVzl2hTRHn/ovbsux5gZRO8zlLGMdEpbeQNKegMBwbpHZN1y291vabvNZuFP7WI"
    "Fcah0XJrvl3kdtQwGpdD0Br50uaS1P3/f05qpdhgyhxNZRORBeAMUzYtUIrIAkDzXNJayh4KeP5K"
    "VsidNsdAx5AxQ5pHMBAWGDwZu15k77Fz/3M0WHeu5vxsqjoXarAetd9K3bt9P4/avbN3s/mnaUd1"
    "vqJdnlQ/FHffBPsIsvsX1sIlFOPQSKFYCtbprHo+vOx/P+0PR+PR6SScDSdROBmPjrYuredcDPED"
    "UzEweS1ucp1b2pMVcY62ej799nH+5UouHfM24qiwrv74efdwcFip/AXNL0sZGQMAAA=="
)


def _gzip_magic_cases():
    """Hook inputs that start with the gzip magic: ``(name, read)``, where
    ``read(record)`` reads one into ``record``."""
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
        "case-398-path": path_of("case398.fa.gz", CASE_398),
        # BGZF is gzip: a BGZF member inside gzip, and gzip inside BGZF.
        "bgzf-in-gzip-path": path_of("x.fa.gz", gzip.compress(_bgzf(plain))),
        "gzip-in-bgzf-path": path_of("x.fa.gz", _bgzf(gzip.compress(plain))),
        # The Python readers never decode a hook's input.
        "fasta-bytes": lambda r, _: r.input_fasta(gzip.compress(plain)),
        "fasta-bytearray": lambda r, _: r.input_fasta(bytearray(gzip.compress(plain))),
        "fasta-memoryview": lambda r, _: r.input_fasta(
            memoryview(gzip.compress(plain))
        ),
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
def test_gzip_magic_hook_input_takes_the_python_path(name, monkeypatch, tmp_path):
    """Review of Tools#293, F8: the read hooks take their input as the Python
    readers do, as it is. ``open_input`` decompresses a file once, and a
    stream or bytes handed to ``input_fasta`` (or ``input_yaml``, ...) is
    never decompressed. The engine sniffs the transport of what it is given,
    so it read a gzip member inside a gzip file, or a gzip input given to
    the API, that the Python reader rejects. An input starting with the gzip
    magic now goes to the Python reader, traced ``gzip-magic``."""
    require_engine()
    trace = tmp_path / "trace.jsonl"
    monkeypatch.setenv("BIOHEADERS_ENGINE_TRACE", str(trace))
    read = _gzip_magic_cases()[name]
    outcomes = {}
    previous = bioheaders.engine()
    try:
        for mode in ("python", "rust"):
            bioheaders.set_engine(mode)
            record = bioheaders.fhr()
            try:
                read(record, tmp_path)
                outcomes[mode] = ("ok", record.__dict__)
            except Exception as error:  # noqa: BLE001 - compared below
                outcomes[mode] = (type(error), str(error))
    finally:
        bioheaders.set_engine(previous)
    assert outcomes["rust"] == outcomes["python"], name
    if name == "case-398-path":
        # The inner member is a stored block: the Python reader takes its
        # first line (gzip header bytes, then ";~schema: ...") as a comment
        # and reads the other header lines, so the record has no schema.
        # The engine decoded the member and read the schema too.
        assert outcomes["python"][0] == "ok"
        assert "schema" not in outcomes["python"][1]
    else:
        assert outcomes["python"][0] != "ok", name  # Python never decodes them
    events = [json.loads(line) for line in trace.read_text().splitlines()]
    command = "input-metadata" if name.startswith(("yaml", "json")) else "input-header"
    assert events == [
        {"event": "fallback", "command": command, "reason": "gzip-magic"}
    ], name


def test_plain_and_gzip_hook_inputs_stay_on_the_engine(monkeypatch, tmp_path):
    """Controls for F8: a plain input, and a gzip or BGZF file (decoded once
    by ``open_input``), are read by the engine with no fallback."""
    import gzip

    from bioheaders.cli import read_metadata

    require_engine()
    trace = tmp_path / "trace.jsonl"
    monkeypatch.setenv("BIOHEADERS_ENGINE_TRACE", str(trace))
    data = fasta()
    path = tmp_path / "x.fa.gz"
    path.write_bytes(gzip.compress(data))
    bgzf_path = tmp_path / "x.fa.bgz"
    bgzf_path.write_bytes(_bgzf(data))
    previous = bioheaders.engine()
    try:
        bioheaders.set_engine("rust")
        calls = []
        run = _engine._run

        def recording(*args, **kwargs):
            calls.append(args[1])
            return run(*args, **kwargs)

        monkeypatch.setattr(_engine, "_run", recording)
        record = bioheaders.fhr()
        record.input_fasta(data)
        assert read_metadata(str(path), format_name="fasta").__dict__ == record.__dict__
        bgzf_record = read_metadata(str(bgzf_path), format_name="fasta")
        assert bgzf_record.__dict__ == record.__dict__
        assert len(calls) == 3
    finally:
        bioheaders.set_engine(previous)
    assert not trace.exists()


def test_rust_validate_never_passes_a_blocked_record(rust, monkeypatch, tmp_path):
    """Review 6091339996 finding 1 (PR #217): when the engine blocks validation
    (here the metadata_bytes limit on the serialised record, a framing-layer
    limit), fhr_validate does not return success. A malformed record raises the
    Python reader's exception; a well-formed one raises the engine's limit,
    recorded as a deliberate divergence (kept out of the suite-wide trace)."""
    import json

    from jsonschema.exceptions import ValidationError

    trace = tmp_path / "divergences.jsonl"
    monkeypatch.setenv("BIOHEADERS_ENGINE_TRACE", str(trace))

    monkeypatch.setattr(bioheaders, "MAX_METADATA_BYTES", 1024)
    record = bioheaders.fhr()
    record.input_fasta(fasta())
    record.__dict__["x-pad"] = "y" * 2048
    record.__dict__["masking"] = "maybe"
    with pytest.raises(ValidationError) as error:
        record.fhr_validate()
    assert error.value.json_path == "$.masking"
    record.__dict__["masking"] = "soft-masked"
    with pytest.raises(ValueError, match="Metadata input exceeds the .* size limit"):
        record.fhr_validate()
    events = [json.loads(line) for line in trace.read_text().splitlines()]
    assert [(e["event"], e["code"]) for e in events] == [
        ("python-accepted", "LIMIT.metadata-bytes")
    ]


def test_rust_verify_command(rust, tmp_path):
    path = tmp_path / "x.fhr.fasta"
    path.write_bytes(fasta())
    env = {"BIOHEADERS_ENGINE": "rust", "PATH": ""}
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
