# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""``strip`` and ``verify-links`` through the opt-in Rust engine (Project 14,
FAIR-bioHeaders-Tools#214 W1 slice D, specs/006-engine-strip-verify-links).

Every case runs the same command in both backends and requires the same
output, exit status and files; in engine mode it also checks which path ran
(the engine, or the Python path for the cases the engine does not cover).
Engine-mode cases skip with NOT_RUN without the engine (``FHR_REQUIRE_ENGINE=1``
makes that a failure, as in engine.yml)."""

import copy
import gzip
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest
from engine_backend_test import require_engine

import bioheaders
from bioheaders import _engine, cli, fhr
from bioheaders.cli import combine

ROOT = Path(__file__).resolve().parents[1]
BIN = Path(sys.executable).parent
FASTA = b">ctg\r\nACGT\r\n; comment\n>two\nGGCC\n"
GFA = b"H\tVN:Z:1.0\nS\tctg\tACGT\r\n"
NOT_A_CHECKSUM = "C" * 42 + "A="


@pytest.fixture(scope="module")
def metadata():
    return json.loads((ROOT / "examples/example.fhr.json").read_text())


def build(metadata, body=FASTA, kind="fasta", **fields):
    record = copy.deepcopy(metadata)
    record.update(fields)
    return combine(fhr(**record), body, kind)


def checksum_of(data):
    record = fhr()
    record.input_fasta(data)
    return record.checksum


class Spy:
    """Count engine strip calls and record which path rendered verify-links."""

    def __init__(self, monkeypatch):
        self.strips = 0
        self.reports = []  # True: engine claims; False: the Python path
        real_strip, real_report = _engine.strip, cli._links_report

        def strip(*args, **kwargs):
            self.strips += 1
            return real_strip(*args, **kwargs)

        def report(args, data, parents, warnings, claims=None):
            self.reports.append(claims is not None)
            return real_report(args, data, parents, warnings, claims)

        monkeypatch.setattr(_engine, "strip", strip)
        monkeypatch.setattr(cli, "_links_report", report)


def run_cli(monkeypatch, capsys, mode, *argv):
    """Run ``bioheaders ARGV`` in-process with backend MODE."""
    if mode == "rust":
        require_engine()
    previous = bioheaders.engine()
    bioheaders.set_engine(mode)
    monkeypatch.setattr(sys, "argv", ["bioheaders", *map(str, argv)])
    try:
        status = cli.main()
    finally:
        bioheaders.set_engine(previous)
    out, err = capsys.readouterr()
    return status, out, err


def both(monkeypatch, capsys, *argv, before=None):
    """Run ARGV in both backends; return (python result, rust result, spy).
    BEFORE, when given, is called before each run (to reset files)."""
    results = {}
    spy = None
    for mode in ("python", "rust"):
        if before:
            before()
        if mode == "rust":
            spy = Spy(monkeypatch)
        results[mode] = run_cli(monkeypatch, capsys, mode, *argv)
    assert results["rust"] == results["python"]
    return results["python"], spy


@pytest.fixture
def trace(monkeypatch, tmp_path):
    """A private divergence trace (kept out of the suite-wide one)."""
    path = tmp_path / "divergences.jsonl"
    monkeypatch.setenv("BIOHEADERS_ENGINE_TRACE", str(path))
    return path


def events(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines()]


# ------------------------------------------------------------------ strip


@pytest.mark.parametrize("kind", ["fasta", "gfa"])
@pytest.mark.parametrize("output", ["out.plain", "out.gz", "out.bgz"])
def test_strip_files_match_in_both_modes(
    metadata, kind, output, tmp_path, monkeypatch, capsys
):
    body = FASTA if kind == "fasta" else GFA
    source = tmp_path / f"in.fhr.{'fa' if kind == 'fasta' else 'gfa'}"
    source.write_bytes(build(metadata, body, kind))
    target = tmp_path / output
    written = {}
    for mode in ("python", "rust"):
        spy = Spy(monkeypatch)
        status, out, err = run_cli(monkeypatch, capsys, mode, "strip", source, target)
        assert (status, out, err) == (0, "", "")
        assert spy.strips == (1 if mode == "rust" else 0)
        written[mode] = target.read_bytes()
        target.unlink()
    assert written["rust"] == written["python"]
    if output == "out.plain":
        assert written["python"] == body
    else:  # The Python writer's BGZF, in both modes.
        assert written["python"][:4] == b"\x1f\x8b\x08\x04"
        assert gzip.decompress(written["python"]) == body


def test_strip_gzip_input_matches(metadata, tmp_path, monkeypatch, capsys):
    source = tmp_path / "in.fhr.fa.gz"
    source.write_bytes(gzip.compress(build(metadata)))
    target = tmp_path / "out.fa"

    def reset():
        target.unlink(missing_ok=True)

    (status, out, err), spy = both(
        monkeypatch, capsys, "strip", source, target, before=reset
    )
    assert status == 0 and spy.strips == 1
    assert target.read_bytes() == FASTA


def test_strip_stdout_matches(metadata, tmp_path):
    require_engine()
    source = tmp_path / "in.fhr.fa"
    source.write_bytes(build(metadata))
    results = {}
    for mode in ("python", "rust"):
        results[mode] = subprocess.run(
            [str(BIN / "bioheaders"), "strip", str(source)],
            capture_output=True,
            env={"BIOHEADERS_ENGINE": mode, "PATH": ""},
        )
    assert results["rust"].returncode == results["python"].returncode == 0
    assert results["rust"].stdout == results["python"].stdout == FASTA
    assert results["rust"].stderr == results["python"].stderr == b""


@pytest.mark.parametrize("output", [None, "out.fa"])
def test_strip_rejection_keeps_the_python_message(
    metadata, output, tmp_path, monkeypatch, capsys, trace
):
    """A late header line: the engine rejects, the Python reader is replayed
    for the same message, nothing is written (stdout is checked before any
    byte is written; a file is replaced only on success)."""
    source = tmp_path / "in.fhr.fa"
    source.write_bytes(build(metadata) + b";~genome: late\n")
    target = tmp_path / "out.fa"
    target.write_bytes(b"existing\n")
    argv = ["strip", source] + ([target] if output else [])
    (status, out, err), spy = both(monkeypatch, capsys, *argv)
    assert status == 1 and out == ""
    assert "FHR header line after sequence data at line" in err
    assert spy.strips == 1
    assert target.read_bytes() == b"existing\n"
    assert events(trace) == []  # Python agrees: no divergence


def test_strip_stdin_stays_on_the_python_path(metadata, monkeypatch, capsys):
    require_engine()
    data = build(metadata)
    for mode in ("python", "rust"):
        spy = Spy(monkeypatch)
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(data)))
        out = io.BytesIO()
        monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(out))
        previous = bioheaders.engine()
        bioheaders.set_engine(mode)
        monkeypatch.setattr(
            sys, "argv", ["bioheaders", "strip", "--type", "fasta", "-"]
        )
        try:
            assert cli.main() in (0, None)
        finally:
            bioheaders.set_engine(previous)
        sys.stdout.flush()
        assert out.getvalue() == FASTA
        assert spy.strips == 0


def test_strip_divergence_is_traced(tmp_path, trace):
    """Where the Python reader accepts what the engine rejects, the engine's
    diagnostic stands and the divergence is traced."""
    require_engine()
    previous = bioheaders.engine()
    bioheaders.set_engine("rust")
    try:
        source = tmp_path / "late.fa"
        source.write_bytes(b">s\nACGT\n;~genome: late\n")
        with pytest.raises(ValueError) as error:
            _engine.strip(str(source), "fasta", io.BytesIO(), lambda: None)
    finally:
        bioheaders.set_engine(previous)
    [event] = events(trace)
    assert event["event"] == "python-accepted"
    assert str(error.value) == event["message"]


# ----------------------------------------------------------- verify-links


@pytest.fixture
def family(metadata, tmp_path):
    """A target recording three parents, and candidate files."""
    genome = build(metadata, FASTA)
    other = build(metadata, FASTA.replace(b"ACGT", b"ACGA"))
    (tmp_path / "genome.fhr.fa").write_bytes(genome)
    (tmp_path / "other.fhr.fa").write_bytes(other)
    (tmp_path / "genome.fhr.fa.gz").write_bytes(gzip.compress(genome))
    (tmp_path / "plain.fa").write_bytes(b">s\nACGT\n")
    (tmp_path / "notes.txt").write_bytes(b"not a sequence\n")
    proteins = json.loads(
        (ROOT / "examples/r4-current/fhp/minimal-predicted.fhp.json").read_text()
    )
    target = build(
        proteins,
        b">p1\nMKTAYIAKQR*\n",
        derivedFrom=[
            {
                "headerType": "FHR",
                "checksum": checksum_of(genome),
                "relationship": "translatedFrom",
            },
            {
                "headerType": "FHGFF3",
                "checksum": NOT_A_CHECKSUM,
                "relationship": "translatedFrom",
            },
        ],
    )
    (tmp_path / "target.fhp.fa").write_bytes(target)
    return tmp_path


@pytest.mark.parametrize(
    "parents, status",
    [
        (["genome.fhr.fa"], 0),
        (["genome.fhr.fa.gz", "other.fhr.fa"], 0),
        (["other.fhr.fa"], 3),
        (["other.fhr.fa", "genome.fhr.fa", "other.fhr.fa"], 0),
        (["plain.fa", "notes.txt"], 0),
        (["genome.fhr.fa", "plain.fa", "notes.txt"], 0),
        ([], 0),
    ],
)
@pytest.mark.parametrize("require_all", [False, True])
def test_links_match_in_both_modes(
    family, parents, status, require_all, monkeypatch, capsys
):
    monkeypatch.chdir(family)
    argv = ["verify-links"] + (["--require-all"] if require_all else [])
    argv += ["target.fhp.fa", *parents]
    (code, out, err), spy = both(monkeypatch, capsys, *argv)
    # The FHGFF3 claim is never checkable here, so --require-all always fails.
    assert code == (3 if require_all else status), out
    assert spy.reports == [True]
    assert out.splitlines()[-1] == cli.IDENTITY_NOTICE  # FHP target


def test_links_reasons_are_the_python_readers(family, monkeypatch, capsys):
    monkeypatch.chdir(family)
    (code, out, _), spy = both(
        monkeypatch, capsys, "verify-links", "target.fhp.fa", "plain.fa", "notes.txt"
    )
    assert spy.reports == [True]
    assert out.splitlines()[:2] == [
        "derivedFrom[0] FHR translatedFrom: not checked (plain.fa: No ;~ FHR "
        "metadata header found; notes.txt: unsupported file type)",
        "derivedFrom[1] FHGFF3 translatedFrom: not checked (plain.fa: No ;~ FHR "
        "metadata header found; notes.txt: unsupported file type)",
    ]


def test_links_without_claims(metadata, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "t.fa").write_bytes(build(metadata))
    (tmp_path / "p.fa").write_bytes(build(metadata, b">p\nA\n"))
    (code, out, _), spy = both(monkeypatch, capsys, "verify-links", "t.fa", "p.fa")
    assert code == 0 and spy.reports == [True]
    assert out.splitlines() == [
        "no parent files recorded",
        "p.fa: not a recorded parent",
        cli.IDENTITY_NOTICE,
    ]


def test_links_target_errors_keep_the_python_message(
    family, monkeypatch, capsys, trace
):
    monkeypatch.chdir(family)
    data = (family / "target.fhp.fa").read_bytes()
    (family / "target.fhp.fa").write_bytes(data.replace(b"MKTAY", b"MKTAW"))
    (code, out, err), spy = both(
        monkeypatch, capsys, "verify-links", "target.fhp.fa", "genome.fhr.fa"
    )
    assert code == 1 and out == ""
    assert err.strip() == "FHP: Checksum verification failed"
    assert spy.reports == []
    assert events(trace) == []


def test_links_genome_reference_stays_on_the_python_path(
    metadata, tmp_path, monkeypatch, capsys
):
    """D-08 ``genomeReference`` is not in the engine: the Python path runs."""
    from fhgff3_test import BODY, EXAMPLES

    monkeypatch.chdir(tmp_path)
    reference = json.loads((EXAMPLES / "minimal-reference.fhgff3.json").read_text())
    (tmp_path / "ref.gff3").write_bytes(combine(fhr(**reference), BODY, "gff3"))
    (tmp_path / "genome.fa").write_bytes(build(metadata, seqcol_id="S" * 32))
    (code, out, _), spy = both(
        monkeypatch, capsys, "verify-links", "ref.gff3", "genome.fa"
    )
    assert spy.reports == [False]
    assert "genomeReference SYNTHETIC_ASSEMBLY.1: " in out


def test_links_legacy_fhr_json_parent_stays_on_the_python_path(
    metadata, family, monkeypatch, capsys
):
    """A parent typed FHR only by the legacy ``/fhr.json`` rule (the recorded
    divergence, Tools#215) takes the Python path, so its verdict is the
    reference's ``not matched``."""
    monkeypatch.chdir(family)
    legacy = copy.deepcopy(metadata)
    legacy["schema"] = (
        "https://raw.githubusercontent.com/FFRGS/FFRGS-Specification/main/fhr.json"
    )
    legacy["schemaVersion"] = 1
    path = family / "legacy.fhr.fa"
    path.write_bytes(_legacy_file(legacy))
    (code, out, _), spy = both(
        monkeypatch, capsys, "verify-links", "target.fhp.fa", "legacy.fhr.fa"
    )
    assert spy.reports == [False]
    assert code == 3
    assert out.startswith(
        "derivedFrom[0] FHR translatedFrom: not matched (legacy.fhr.fa"
    )


def _legacy_file(record):
    """A FASTA file whose header cites a legacy ``/fhr.json`` URL. Combine
    validates against the cited schema, so the header is written directly
    and the checksum computed over it."""
    import base64
    import hashlib

    import yaml

    record = {key: value for key, value in record.items() if key != "checksum"}
    text = yaml.safe_dump(record, sort_keys=False, allow_unicode=True)
    header = "".join(f";~{line}\n" for line in text.splitlines())
    data = (header + ">s\nACGT\n").encode()
    digest = base64.b64encode(hashlib.new("sha512_256", data).digest()).decode()
    return (header + f";~checksum: {digest}\n>s\nACGT\n").encode()


def test_links_unchecked_parent_divergence_is_traced(
    family, monkeypatch, capsys, trace
):
    """Where the Python reader computes a checksum for a parent the engine
    could not check, the engine's reason stands and the divergence is traced."""
    require_engine()
    monkeypatch.chdir(family)
    monkeypatch.setattr(cli, "_parent", lambda path: ("X" * 43 + "=", "FHR", None, {}))
    status, out, _ = run_cli(
        monkeypatch, capsys, "rust", "verify-links", "target.fhp.fa", "plain.fa"
    )
    assert status == 0
    assert out.startswith("derivedFrom[0] FHR translatedFrom: not checked (plain.fa: ")
    assert [e["event"] for e in events(trace)] == ["python-accepted"]


def test_links_over_the_buffer_limit_stay_on_the_python_path(
    family, monkeypatch, capsys
):
    monkeypatch.chdir(family)
    monkeypatch.setattr(_engine, "LINKS_BUFFER_LIMIT", 16)
    (_, _, _), spy = both(
        monkeypatch, capsys, "verify-links", "target.fhp.fa", "genome.fhr.fa"
    )
    assert spy.reports == [False]


def test_links_stdin_stays_on_the_python_path(family, monkeypatch, capsys):
    require_engine()
    monkeypatch.chdir(family)
    spy = Spy(monkeypatch)
    data = (family / "target.fhp.fa").read_bytes()
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(data)))
    status, out, _ = run_cli(
        monkeypatch,
        capsys,
        "rust",
        "verify-links",
        "--type",
        "fasta",
        "-",
        "genome.fhr.fa",
    )
    assert status == 0, out
    assert spy.reports == [False]


@pytest.mark.parametrize(
    "data",
    [b">s\nACGT\n", b"", b";~genome: x\n", b";~a: 1\r\n;~b: 2\r\n>s\r\nAC\r\n"],
    ids=["no-header", "empty", "header-only", "crlf"],
)
def test_strip_edge_inputs_match(data, tmp_path, monkeypatch, capsys):
    source = tmp_path / "in.fa"
    source.write_bytes(data)
    target = tmp_path / "out.fa"

    def reset():
        target.unlink(missing_ok=True)

    (status, _, _), spy = both(
        monkeypatch, capsys, "strip", source, target, before=reset
    )
    assert spy.strips == 1
    if status == 0:
        assert target.read_bytes() == b"".join(
            line for line in data.splitlines(True) if not line.startswith(b";~")
        )
    else:
        assert not target.exists()


def test_links_header_family_mismatch_stays_on_the_python_path(
    tmp_path, monkeypatch, capsys, trace
):
    """FHP metadata on a GFA carrier: the engine's target verify applies the
    header-family rule (R17), which ``verify-links`` has never checked, so
    the run keeps the Python path's result (as the capability matrix's
    cross-carrier probes require) and nothing is traced."""
    from bioheaders.cli import checksum

    record = json.loads(
        (ROOT / "examples/r4-current/fhp/minimal-predicted.fhp.json").read_text()
    )
    data = fhr(**record)
    data.checksum = "A" * 43 + "="

    def carrier():
        return data.output_gfa().encode() + GFA

    data.checksum = checksum(carrier(), "gfa")
    (tmp_path / "proteins.gfa").write_bytes(carrier())
    monkeypatch.chdir(tmp_path)
    (code, out, _), spy = both(monkeypatch, capsys, "verify-links", "proteins.gfa")
    assert code == 0 and spy.reports == [False]
    assert out.splitlines()[0] == "no parent files recorded"
    assert events(trace) == []
