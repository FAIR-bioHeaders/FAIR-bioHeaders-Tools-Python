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
import os
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest
from engine_backend_test import require_engine

import bioheaders
from bioheaders import MAX_INTEGER_DIGITS, _engine, _integers, cli, fhr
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
        self.reports = []  # True: the engine's parent rows; False: the Python path
        self.inside = False  # within the engine route
        real_strip, real_report = _engine.strip, cli._links_report
        real_route = cli._verify_links_engine

        def strip(*args, **kwargs):
            self.strips += 1
            return real_strip(*args, **kwargs)

        def report(args, data, parents, warnings):
            self.reports.append(self.inside)
            return real_report(args, data, parents, warnings)

        def route(args, kind):
            self.inside = True
            try:
                return real_route(args, kind)
            finally:
                self.inside = False

        monkeypatch.setattr(_engine, "strip", strip)
        monkeypatch.setattr(cli, "_links_report", report)
        monkeypatch.setattr(cli, "_verify_links_engine", route)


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


def fallbacks(path):
    """The (command, reason) of each ``fallback`` event in the trace."""
    return [
        (e["command"], e["reason"]) for e in events(path) if e["event"] == "fallback"
    ]


#: chmod cannot make a file unreadable for root.
unless_root = pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0,
    reason="NOT_RUN: running as root, which can read a mode-000 file",
)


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


def test_strip_stdin_stays_on_the_python_path(metadata, monkeypatch, capsys, trace):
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
    assert fallbacks(trace) == [("strip", "stdin")]  # the rust run only


def test_strip_divergence_is_traced(tmp_path, trace):
    """Where the Python reader accepts what the engine rejects, the engine's
    diagnostic stands and the divergence is traced.

    No natural divergence is known for framing-only strip: the engine and
    the Python reader agree on every input tried (late header lines, the
    1 MiB header-bytes and 10,000 header-line limits, non-UTF-8 and NUL
    bytes, bare ``;~`` lines, CR-only line ends, malformed YAML, duplicate
    keys, blank lines and comments inside the header block). The natural
    cases known elsewhere are scalars the engine reads otherwise (an
    integer over Python's limit, a decimal Python reads as an integer, an
    exponent beyond 64 bits, a surrogate escape); those are fallbacks, not
    divergences (``test_scalars_python_reads_keep_the_python_verdict`` and
    the tests around it), and strip does not read YAML. So the Python
    replay is stubbed to accept (``python_strip`` does nothing) to exercise
    the trace."""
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


def _reference_target(tmp_path):
    from fhgff3_test import BODY, EXAMPLES

    reference = json.loads((EXAMPLES / "minimal-reference.fhgff3.json").read_text())
    (tmp_path / "ref.gff3").write_bytes(combine(fhr(**reference), BODY, "gff3"))
    return reference["genomeReference"]


SEQCOL = "S" * 32


def _genome(metadata, **fields):
    return build(metadata, **fields)


#: (name, {file: builder(metadata)}, extra arguments): each the D-08 comparison
#: of verify-links, decided by the engine since ABI 0.5.
D08_CASES = [
    ("seqcol-only", {"genome.fa": lambda m: _genome(m, seqcol_id=SEQCOL)}, ()),
    (
        "matched",
        {
            "genome.fa": lambda m: _genome(
                m,
                seqcol_id=SEQCOL,
                accessionID={"name": "SYNTHETIC_ASSEMBLY.1", "url": "https://x.org/a"},
            )
        },
        (),
    ),
    (
        "other-accession",
        {
            "genome.fa": lambda m: _genome(
                m,
                seqcol_id=SEQCOL,
                accessionID={"name": "OTHER.1", "url": "https://x.org/a"},
            )
        },
        (),
    ),
    ("other-seqcol", {"genome.fa": lambda m: _genome(m, seqcol_id="T" * 32)}, ()),
    ("no-seqcol", {"genome.fa": lambda m: _genome(m)}, ()),
    ("no-seqcol-require-all", {"genome.fa": lambda m: _genome(m)}, ("--require-all",)),
    ("plain-fasta", {"plain.fa": lambda m: b">p\nACGT\n"}, ()),
    ("unsupported", {"notes.txt": lambda m: b"notes\n"}, ()),
    ("no-genome", {}, ()),
    (
        "two-genomes",
        {
            "a.fa": lambda m: _genome(m, seqcol_id="T" * 32),
            "b.fa.gz": lambda m: gzip.compress(_genome(m, seqcol_id=SEQCOL)),
            "notes.txt": lambda m: b"notes\n",
        },
        (),
    ),
    (
        "both-differ",
        {
            "a.fa": lambda m: _genome(m, seqcol_id="T" * 32),
            "b.gfa": lambda m: build(m, GFA, "gfa", seqcol_id="U" * 32),
        },
        (),
    ),
]


@pytest.mark.parametrize(
    "files, extra", [c[1:] for c in D08_CASES], ids=[c[0] for c in D08_CASES]
)
def test_links_genome_reference_through_the_engine(
    metadata, tmp_path, monkeypatch, capsys, trace, files, extra
):
    """D-08 ``genomeReference``: the engine decides it (ABI 0.5), with the
    Python path's output and exit status."""
    monkeypatch.chdir(tmp_path)
    reference = _reference_target(tmp_path)
    for name, builder in files.items():
        (tmp_path / name).write_bytes(builder(metadata))
    (code, out, _), spy = both(
        monkeypatch, capsys, "verify-links", *extra, "ref.gff3", *files
    )
    assert spy.reports == [True]
    assert f"genomeReference {reference['accession']}: " in out
    assert fallbacks(trace) == []


def test_d08_cases_cover_every_status(metadata, tmp_path, monkeypatch, capsys):
    """The D-08 cases reach every comparison status."""
    require_engine()
    statuses = set()
    for name, files, extra in D08_CASES:
        root = tmp_path / name
        root.mkdir()
        monkeypatch.chdir(root)
        _reference_target(root)
        for file, builder in files.items():
            (root / file).write_bytes(builder(metadata))
        _, out, _ = run_cli(
            monkeypatch, capsys, "rust", "verify-links", *extra, "ref.gff3", *files
        )
        line = next(x for x in out.splitlines() if x.startswith("genomeReference"))
        statuses.add(line.split(": ", 1)[1].split(" (", 1)[0])
    assert statuses == {"matched", "not matched", "not checked"}


def test_links_genome_reference_python_raises(
    metadata, tmp_path, monkeypatch, capsys, trace
):
    """A genome the Python path raises reading (a truncated gzip member):
    the Python path runs and raises its own error."""
    monkeypatch.chdir(tmp_path)
    _reference_target(tmp_path)
    data = gzip.compress(_genome(metadata, seqcol_id=SEQCOL))
    (tmp_path / "genome.fa.gz").write_bytes(data[: len(data) // 2])
    (code, out, err), spy = both(
        monkeypatch, capsys, "verify-links", "ref.gff3", "genome.fa.gz"
    )
    assert code == 1 and out == "" and err
    assert spy.reports == []
    assert fallbacks(trace) == [("verify-links", "python-raises")]


def _refused_genome(metadata, line):
    """A genome recording the reference's SeqCol digest with one more header
    ``line`` (raw bytes) that the Python reader refuses; the reader stops
    before the checksum, so it is left as it was."""
    data = _genome(metadata, seqcol_id=SEQCOL)
    end = data.index(b"\n") + 1
    return data[:end] + b";~x-junk: " + line + b"\n" + data[end:]


#: Header values the engine reads but the Python reader refuses (its
#: ``not checked`` reason), each in a genome that would otherwise match.
REFUSED_GENOMES = {
    "inf": b".inf",
    "nan": b".nan",
    "non-string-key": b"{1: x}",
    "invalid-utf8": b"\xff",
    "nel": "a\u0085b".encode(),
    "line-separator": "a\u2028b".encode(),
}

#: Parent header values over the toolkit's R13 limit (MAX_INTEGER_DIGITS):
#: the limit outcome, which ``verify-links`` reports with exit status 4.
OVER_LIMIT_GENOMES = {
    "decimal-int-over-limit": b"9" * (MAX_INTEGER_DIGITS + 1),
    "hex-int-over-limit": b"0x" + b"f" * 83100,
}


@pytest.mark.parametrize("name", sorted(OVER_LIMIT_GENOMES))
@pytest.mark.parametrize("extra", [(), ("--require-all",)])
def test_links_parent_over_the_integer_limit_is_a_limit_outcome(
    name, extra, metadata, tmp_path, monkeypatch, capsys, trace
):
    """A parent holding an integer over the R13 limit is neither matched nor
    "not checked": the run is a limit outcome (exit 4) in both modes, the
    engine route taking the Python path (``integer-limit``)."""
    monkeypatch.chdir(tmp_path)
    _reference_target(tmp_path)
    data = _refused_genome(metadata, OVER_LIMIT_GENOMES[name])
    (tmp_path / "g.fa").write_bytes(data)
    (code, out, err), _ = both(
        monkeypatch, capsys, "verify-links", *extra, "ref.gff3", "g.fa"
    )
    assert code == cli.LIMIT_EXIT, err
    assert "x-junk is an integer of" in err and "limit outcome" in err
    assert fallbacks(trace) == [("verify-links", "integer-limit")]


@pytest.mark.parametrize("name", sorted(REFUSED_GENOMES))
@pytest.mark.parametrize("extra", [(), ("--require-all",)])
def test_links_parent_the_python_reader_refuses(
    name, extra, metadata, tmp_path, monkeypatch, capsys, trace
):
    """A parent the Python reader cannot read is ``not checked``, with the
    reader's reason, in both modes: the engine reads every parent as the
    Python reader does (ABI 0.5 ``ParentRow.reference``), for ``derivedFrom``
    and ``genomeReference`` alike, or falls back with a traced reason."""
    monkeypatch.chdir(tmp_path)
    _reference_target(tmp_path)
    (tmp_path / "g.fa").write_bytes(_refused_genome(metadata, REFUSED_GENOMES[name]))
    (code, out, err), spy = both(
        monkeypatch, capsys, "verify-links", *extra, "ref.gff3", "g.fa"
    )
    reasons = fallbacks(trace)
    if code == 1:  # the Python reader raises (a YAML error)
        assert out == "" and err and reasons == [("verify-links", "python-raises")]
        return
    assert "g.fa: not checked (" in out and "matched (g.fa)" not in out
    assert reasons in ([], [("verify-links", "inexact-message")])
    assert spy.reports == [not reasons]


def test_links_parent_with_an_integer_over_pythons_limit(
    metadata, tmp_path, monkeypatch, capsys, trace
):
    """A parent holding a 5,000-digit integer is read exactly (R13) and
    matched in both modes. The engine reads parents by Python's default
    4,300-digit limit, which the toolkit's reader does not apply, so that
    route takes the Python path (``integer-limit``)."""
    monkeypatch.chdir(tmp_path)
    _reference_target(tmp_path)
    data = _genome(metadata, seqcol_id=SEQCOL)
    record = fhr()
    record.input_fasta(data)
    record.__dict__["x-big"] = 10**5000 - 1
    record.schema = "https://w3id.org/fair-bioheaders/fhr/v0.5.0"
    record.schemaVersion = "2.1"
    (tmp_path / "g.fa").write_bytes(combine(record, FASTA, "fasta"))
    (code, out, err), spy = both(
        monkeypatch, capsys, "verify-links", "ref.gff3", "g.fa"
    )
    assert "Exceeds the limit" not in out + err
    assert "g.fa: not checked" not in out
    assert fallbacks(trace) == [("verify-links", "integer-limit")]


def test_links_legacy_fhr_json_parent(metadata, family, monkeypatch, capsys, trace):
    """A parent typed FHR only by the legacy ``/fhr.json`` rule (Tools#215) is
    typed FHR by the engine's reading of it too, so the engine's run gives the
    reference's ``not matched`` and nothing falls back."""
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
    assert spy.reports == [True]
    assert code == 3
    assert out.startswith(
        "derivedFrom[0] FHR translatedFrom: not matched (legacy.fhr.fa"
    )
    assert fallbacks(trace) == []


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


def test_links_parent_reasons_are_the_python_readers(
    family, monkeypatch, capsys, trace
):
    """Each parent's checksum, type and reason come from the engine's reading
    of it, not from replaying the Python reader: a patched ``_parent`` changes
    only the Python path."""
    require_engine()
    monkeypatch.chdir(family)
    expected = run_cli(
        monkeypatch, capsys, "rust", "verify-links", "target.fhp.fa", "plain.fa"
    )
    monkeypatch.setattr(cli, "_parent", lambda path: ("X" * 43 + "=", "FHR", None, {}))
    assert (
        run_cli(
            monkeypatch, capsys, "rust", "verify-links", "target.fhp.fa", "plain.fa"
        )
        == expected
    )
    assert expected[1].startswith(
        "derivedFrom[0] FHR translatedFrom: not checked (plain.fa: "
    )
    assert events(trace) == []


def test_links_engine_reads_paths(family, monkeypatch, capsys, trace):
    """The engine reads the target and every supported parent by path (ABI
    0.6), so the toolkit holds none of them in memory and no run is too large
    for the engine (no ``size-limit``)."""
    monkeypatch.chdir(family)
    seen = []
    real = _engine._native_engine

    class Recording:
        def __init__(self, engine):
            self.engine = engine

        def verify_parent_links(self, target, parents, **kwargs):
            seen.append((target, [data for _, data, _ in parents]))
            return self.engine.verify_parent_links(target, parents, **kwargs)

    monkeypatch.setattr(_engine, "_native_engine", lambda: Recording(real()))
    argv = ["verify-links", "target.fhp.fa", "genome.fhr.fa", "other.fhr.fa", "x.txt"]
    (family / "x.txt").write_text("not a sequence file\n")
    (_, _, _), spy = both(monkeypatch, capsys, *argv)
    assert spy.reports == [True]
    # Unsupported names never reach the engine, as the Python path never
    # reads them.
    assert seen == [("target.fhp.fa", ["genome.fhr.fa", "other.fhr.fa"])]
    assert fallbacks(trace) == []
    assert not hasattr(_engine, "LINKS_BUFFER_LIMIT")


def _restore(path, data):
    """Put a regular file holding ``data`` back at ``path``."""
    if path.is_dir() and not path.is_symlink():
        path.rmdir()
    elif path.exists() or path.is_symlink() or path.is_fifo():
        path.unlink()
    path.write_bytes(data)


@pytest.mark.parametrize("name", ["genome.fhr.fa", "target.fhp.fa"])
@pytest.mark.parametrize("what", ["missing", "fifo", "dir"])
def test_links_input_that_changes_after_the_guard_takes_the_python_path(
    family, name, what, monkeypatch, capsys, trace
):
    """A parent or target removed (``unreadable``) or replaced by a FIFO or
    a directory (``changed``) between the guard and the engine call takes
    the Python path before anything is printed; the engine never opens the
    FIFO."""
    if what == "fifo" and not hasattr(os, "mkfifo"):
        return  # the session forbids skips
    monkeypatch.chdir(family)
    path = family / name
    backup = path.read_bytes()
    real_guard = cli._links_engine_guard

    def guard(args):
        reason = real_guard(args)
        path.unlink()
        if what == "fifo":
            os.mkfifo(path)
        elif what == "dir":
            path.mkdir()
        return reason

    argv = ["verify-links", "target.fhp.fa", "genome.fhr.fa"]
    expected = run_cli(monkeypatch, capsys, "python", *argv)
    monkeypatch.setattr(cli, "_links_engine_guard", guard)
    real_target = cli._links_target

    def target(args, kind):
        # The Python path starts here: put the regular file back first.
        _restore(path, backup)
        return real_target(args, kind)

    monkeypatch.setattr(cli, "_links_target", target)
    assert run_cli(monkeypatch, capsys, "rust", *argv) == expected
    reason = "unreadable" if what == "missing" else "changed"
    assert fallbacks(trace) == [("verify-links", reason)]


def test_links_parent_saved_over_during_the_call_takes_the_python_path(
    family, monkeypatch, capsys, trace
):
    """A parent another file is saved over (``os.replace``) while the engine
    runs: the engine refuses it (``ValueError``: replaced during the call),
    and the run takes the Python path (``changed``), which reads the new
    file, rather than failing. The spy swaps the file and raises as the
    engine does when its identity check sees the swap."""
    monkeypatch.chdir(family)
    path = family / "genome.fhr.fa"
    other = (family / "other.fhr.fa").read_bytes()
    argv = ["verify-links", "target.fhp.fa", "genome.fhr.fa"]
    real = _engine._native_engine
    calls = []

    class Swapping:
        def __init__(self, engine):
            self.engine = engine

        def __getattr__(self, name):
            return getattr(self.engine, name)

        def verify_parent_links(self, target, parents, **kwargs):
            calls.append(target)
            fresh = path.with_name("genome.fhr.fa.new")
            fresh.write_bytes(other)
            os.replace(fresh, path)
            raise ValueError(f"{path.name}: replaced during the call")

    monkeypatch.setattr(_engine, "_native_engine", lambda: Swapping(real()))
    got = run_cli(monkeypatch, capsys, "rust", *argv)
    assert calls == ["target.fhp.fa"]
    assert fallbacks(trace) == [("verify-links", "changed")]
    monkeypatch.setattr(_engine, "_native_engine", real)
    # The Python path read the file saved over the parent (no match).
    assert got == run_cli(monkeypatch, capsys, "python", *argv)
    assert got[0] == 3


#: Runs the command and prints its peak RSS in KiB, from a small process so
#: the measured child does not start from the test runner's (Linux keeps
#: ``ru_maxrss`` across fork and exec).
LAUNCHER = """
import os, subprocess, sys
child = subprocess.Popen(sys.argv[1:], stdout=subprocess.DEVNULL)
_, status, usage = os.wait4(child.pid, 0)
print(os.waitstatus_to_exitcode(status), usage.ru_maxrss)
"""


def test_links_large_parent_memory_stays_flat(metadata, tmp_path):
    """Engine-mode ``verify-links`` reads a parent by path in chunks: a
    128 MiB parent adds under 32 MiB to its peak RSS over a small parent,
    and engine mode stays within 32 MiB of the Python path, which also
    streams. Before ABI 0.6 the parent was read whole (217 MiB against
    35 MiB on a 174 MiB parent). Linux only (``ru_maxrss`` in KiB)."""
    require_engine()
    if not sys.platform.startswith("linux"):
        return  # the session forbids skips
    body = b">big\n" + (b"ACGTTGCAAC" * 6 + b"\n") * (128 * 2**20 // 61)
    genome = build(metadata, body)
    del body
    assert len(genome) >= 128 * 2**20
    (tmp_path / "big.fhr.fa").write_bytes(genome)
    small = build(metadata)
    (tmp_path / "small.fhr.fa").write_bytes(small)
    proteins = json.loads(
        (ROOT / "examples/r4-current/fhp/minimal-predicted.fhp.json").read_text()
    )
    for name, parent in (("big", genome), ("small", small)):
        record = {
            "headerType": "FHR",
            "checksum": checksum_of(parent),
            "relationship": "translatedFrom",
        }
        (tmp_path / f"{name}.fhp.fa").write_bytes(
            build(proteins, b">p1\nMKTAYIAKQR*\n", derivedFrom=[record])
        )
    del genome
    trace = tmp_path / "trace.jsonl"

    def peak(mode, name):
        result = subprocess.run(
            [sys.executable, "-c", LAUNCHER, str(BIN / "bioheaders")]
            + ["verify-links", f"{name}.fhp.fa", f"{name}.fhr.fa"],
            capture_output=True,
            text=True,
            cwd=tmp_path,
            env={
                "BIOHEADERS_ENGINE": mode,
                "BIOHEADERS_ENGINE_TRACE": str(trace),
                "PATH": "",
            },
        )
        status, kib = map(int, result.stdout.split())
        assert status == 0, result.stderr
        return kib * 1024

    baseline = peak("rust", "small")
    engine = peak("rust", "big")
    python = peak("python", "big")
    # The engine ran: no fallback took the Python path.
    assert fallbacks(trace) == []
    assert engine - baseline < 32 * 2**20, (baseline, engine)
    assert engine - python < 32 * 2**20, (python, engine)


def test_environment_byte_limits_parse(monkeypatch):
    """The remaining engine size limits read a whole number of bytes from
    the environment (``BIOHEADERS_ENGINE_CONVERT_LIMIT``,
    ``BIOHEADERS_ENGINE_HEADER_REPORT_LIMIT``); ``verify-links`` has none."""
    name = "BIOHEADERS_ENGINE_CONVERT_LIMIT"
    monkeypatch.delenv(name, raising=False)
    assert _engine._environment_bytes(name, 64 * 2**20) == 64 * 2**20
    monkeypatch.setenv(name, " 1048576 ")
    assert _engine._environment_bytes(name, 64 * 2**20) == 2**20
    monkeypatch.setenv(name, "1G")
    with pytest.raises(ValueError, match=f"{name} must be"):
        _engine._environment_bytes(name, 64 * 2**20)


def test_links_over_the_parent_limit_stay_on_the_python_path(
    family, monkeypatch, capsys, trace
):
    """More parents than the engine's parent set takes (4096; lowered here)."""
    monkeypatch.chdir(family)
    monkeypatch.setattr(_engine, "LINKS_PARENT_LIMIT", 2)
    argv = ["verify-links", "target.fhp.fa", "genome.fhr.fa", "other.fhr.fa"]
    (code, _, _), spy = both(monkeypatch, capsys, *argv)
    assert spy.reports == [True]  # at the limit: the engine
    argv.append("plain.fa")
    (code, _, _), spy = both(monkeypatch, capsys, *argv)
    assert spy.reports == [False] and code == 0
    assert fallbacks(trace) == [("verify-links", "parent-limit")]


def test_links_over_the_label_limit_stay_on_the_python_path(
    family, monkeypatch, capsys, trace
):
    """A file name over the engine's label limit (4096 bytes; lowered here)."""
    monkeypatch.chdir(family)
    monkeypatch.setattr(_engine, "LINKS_LABEL_LIMIT", len("genome.fhr.fa"))
    argv = ["verify-links", "target.fhp.fa", "genome.fhr.fa"]
    (_, _, _), spy = both(monkeypatch, capsys, *argv)
    assert spy.reports == [True]
    (_, _, _), spy = both(monkeypatch, capsys, *argv, "genome.fhr.fa.gz")
    assert spy.reports == [False]
    assert fallbacks(trace) == [("verify-links", "label-limit")]


def test_links_gzip_target_matches(family, monkeypatch, capsys, trace):
    monkeypatch.chdir(family)
    data = (family / "target.fhp.fa").read_bytes()
    (family / "target.fhp.fa.gz").write_bytes(gzip.compress(data))
    (code, out, _), spy = both(
        monkeypatch, capsys, "verify-links", "target.fhp.fa.gz", "genome.fhr.fa"
    )
    assert code == 0 and spy.reports == [True]
    assert out.startswith("derivedFrom[0] FHR translatedFrom: matched (genome.fhr.fa)")
    assert events(trace) == []


@unless_root
@pytest.mark.parametrize("unreadable", ["genome.fhr.fa", "target.fhp.fa"])
def test_links_unreadable_input_keeps_the_python_message(
    family, unreadable, monkeypatch, capsys, trace
):
    """An input that cannot be read takes the Python path, so the message and
    its header-type label (``FHP:`` for an unreadable parent of this FHP
    target) are the Python path's."""
    monkeypatch.chdir(family)
    (family / unreadable).chmod(0)
    try:
        (code, out, err), spy = both(
            monkeypatch, capsys, "verify-links", "target.fhp.fa", "genome.fhr.fa"
        )
    finally:
        (family / unreadable).chmod(0o644)
    assert code == 1 and out == "" and spy.reports == []
    label = "FHP" if unreadable == "genome.fhr.fa" else "FHR"
    assert err.startswith(f"{label}: ") and "Permission denied" in err, err
    assert fallbacks(trace) == [("verify-links", "unreadable")]


def test_links_stdin_stays_on_the_python_path(family, monkeypatch, capsys, trace):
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
    assert fallbacks(trace) == [("verify-links", "stdin")]


@unless_root
@pytest.mark.parametrize("output", [None, "out.fa"])
def test_strip_unreadable_input_keeps_the_python_message(
    metadata, output, tmp_path, monkeypatch, capsys, trace
):
    """An input that passes the path checks but cannot be read: the engine's
    I/O error replays the Python reader, so the message is the Python one
    (``[Errno 13] Permission denied: ...``, not the engine's ``Permission
    denied (os error 13)``) and nothing is written."""
    source = tmp_path / "in.fhr.fa"
    source.write_bytes(build(metadata))
    source.chmod(0)
    target = tmp_path / "out.fa"
    target.write_bytes(b"existing\n")
    argv = ["strip", source] + ([target] if output else [])
    try:
        (status, out, err), spy = both(monkeypatch, capsys, *argv)
    finally:
        source.chmod(0o644)
    assert status == 1 and out == ""
    assert "[Errno 13] Permission denied" in err, err
    assert spy.strips == 1
    assert target.read_bytes() == b"existing\n"
    assert events(trace) == []


def test_strip_engine_io_error_stands_when_python_reads(
    metadata, tmp_path, monkeypatch
):
    """An engine I/O error where the Python reader reads the input: the
    replay succeeds, so the engine's error is raised (nothing is written)."""
    require_engine()
    source = tmp_path / "in.fhr.fa"
    source.write_bytes(build(metadata))
    replays = []

    class Failing:
        def strip(self, *args, **kwargs):
            raise OSError("engine read failed")

    monkeypatch.setattr(_engine, "_native_engine", Failing)
    with pytest.raises(OSError, match="engine read failed"):
        _engine.strip(str(source), "fasta", io.BytesIO(), lambda: replays.append(1))
    assert replays == [1]


def test_trace_check_fails_only_on_divergences(tmp_path):
    """engine.yml's trace check: fallback events are counted, not failures;
    any other event (``python-accepted``) fails."""
    script = ROOT / "scripts" / "check_engine_trace.py"
    path = tmp_path / "trace.jsonl"

    def check():
        return subprocess.run(
            [sys.executable, str(script), str(path)], capture_output=True, text=True
        )

    result = check()  # no trace at all
    assert result.returncode == 0, result.stdout
    fallback = {"event": "fallback", "command": "strip", "reason": "stdin"}
    path.write_text(json.dumps(fallback) + "\n" + json.dumps(fallback) + "\n")
    result = check()
    assert result.returncode == 0, result.stdout
    assert "  strip stdin: 2" in result.stdout
    divergence = {"event": "python-accepted", "code": "X", "rule": None, "message": "m"}
    with path.open("a") as stream:
        stream.write(json.dumps(divergence) + "\n")
    result = check()
    assert result.returncode == 1
    assert "engine/Python divergences: 1" in result.stdout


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
    assert events(trace) == [
        {"event": "fallback", "command": "verify-links", "reason": "r17-only"}
    ]


# ----------------------------------------------- Python's integer limit

#: A decimal literal Python's ``int()`` refuses, and a hex literal it reads
#: but cannot print, both over the default 4,300-digit conversion limit. The
#: toolkit reads and prints both exactly (R13), without that limit.
OVER_LIMIT = {"decimal": "9" * 4301, "hex": "0x" + "f" * 3572}


def with_header_line(data, line):
    """DATA with LINE added as its second FHR header line (the checksum
    covers the sequence only, so it still holds)."""
    first = data.index(b"\n") + 1
    return data[:first] + b";~" + line.encode() + b"\n" + data[first:]


@pytest.mark.parametrize("value", sorted(OVER_LIMIT))
@pytest.mark.parametrize(
    "argv",
    [
        ("verify", "t.fhr.fa"),
        ("verify", "--type", "fasta", "-"),
        ("verify-links", "t.fhr.fa"),
        ("validate", "t.fhr.fa"),
        ("convert", "t.fhr.fa", "out.yaml"),
        ("combine", "--type", "fasta", "meta.yaml", "seq.fa", "-o", "out.fa"),
    ],
    ids=["verify", "verify-stdin", "verify-links", "validate", "convert", "combine"],
)
def test_integers_over_pythons_limit_keep_the_engine_reading(
    metadata, tmp_path, monkeypatch, capsys, trace, argv, value
):
    """#280 review finding 5, then R13 (Tools-Python#41): both paths keep
    integers of any length exactly, so a record holding one over Python's
    4,300-digit conversion limit is read, validated and written in both
    modes with the same output, and the engine's reading stands."""
    data = with_header_line(build(metadata), f"x-other: {OVER_LIMIT[value]}")
    stamped = checksum_of(build(metadata))
    limit = getattr(sys, "get_int_max_str_digits", None)
    if limit is not None:  # Python 3.11+: lift the limit to stamp the checksum
        previous = limit()
        sys.set_int_max_str_digits(0)
    try:
        from bioheaders.cli import checksum

        data = data.replace(stamped.encode(), checksum(data, "fasta").encode())
    finally:
        if limit is not None:
            sys.set_int_max_str_digits(previous)
    (tmp_path / "t.fhr.fa").write_bytes(data)
    (tmp_path / "seq.fa").write_bytes(FASTA)
    (tmp_path / "meta.yaml").write_text(
        "".join(
            line[2:] + "\n" for line in data.decode().splitlines() if line[:2] == ";~"
        )
    )
    monkeypatch.chdir(tmp_path)

    def before():
        (tmp_path / "out.yaml").unlink(missing_ok=True)
        (tmp_path / "out.fa").unlink(missing_ok=True)
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(data)))

    (code, _, err), _ = both(monkeypatch, capsys, *argv, before=before)
    assert code == 0, err
    assert fallbacks(trace) == []
    assert events(trace) == []


# ------------------------------------------------- engine feature detection


def test_engine_features_are_detected(monkeypatch):
    """#280 review finding 7: an engine built before ``fhgm_bundle``,
    ``ParentRow.reference`` or the ``validate-whole`` operation reports the
    same ABI and version, so each is detected by name, not by the pin alone
    (``validate-whole`` by ``OPERATIONS``; review F2 of #35)."""
    require_engine()
    import dataclasses

    import fair_bioheaders_tools as fht

    assert _engine.has_feature("fhgm_bundle")
    assert _engine.has_feature("parent_reference")
    assert _engine.has_feature("validate_whole")
    monkeypatch.delattr(fht, "fhgm_bundle")
    monkeypatch.delattr(fht, "OPERATIONS")
    fields = [
        (f.name, f.type)
        for f in dataclasses.fields(fht.ParentRow)
        if f.name != "reference"
    ]
    monkeypatch.setattr(
        fht, "ParentRow", dataclasses.make_dataclass("ParentRow", fields)
    )
    assert not _engine.has_feature("fhgm_bundle")
    assert not _engine.has_feature("parent_reference")
    assert not _engine.has_feature("validate_whole")
    with pytest.raises(ValueError):
        _engine.has_feature("unknown")


def test_links_without_parent_reference_take_the_python_path(
    family, monkeypatch, capsys, trace
):
    """An engine without ``ParentRow.reference`` leaves verify-links to the
    Python path (a traced ``missing-feature`` fallback)."""
    monkeypatch.chdir(family)
    monkeypatch.setattr(_engine, "has_feature", lambda name: name != "parent_reference")
    argv = ["verify-links", "target.fhp.fa", "genome.fhr.fa", "other.fhr.fa"]
    (code, out, _), spy = both(monkeypatch, capsys, *argv)
    assert spy.reports == [False]
    assert fallbacks(trace) == [("verify-links", "missing-feature")]


# ----------------------- numbers Python reads as another value (python-number)


@pytest.mark.parametrize(
    "argv",
    [
        ("verify", "t.fhr.fa"),
        ("verify", "--type", "fasta", "-"),
        ("verify-links", "t.fhr.fa"),
    ],
    ids=["verify", "verify-stdin", "verify-links"],
)
def test_numbers_python_reads_otherwise_keep_the_python_verdict(
    metadata, tmp_path, monkeypatch, capsys, trace, argv
):
    """Review of #280 (``hr.py``): ``0.99999999999999999999`` is not an
    integer, but Python reads it as ``1.0``, which is. The engine rejects
    only what Python accepts, so the Python path's verdict stands (a traced
    ``python-number`` fallback) rather than the engine's error."""
    data = build(metadata).replace(
        b";~  L50: 1\n", b";~  L50: 0.99999999999999999999\n"
    )
    assert b"0.999" in data
    data = data.replace(
        checksum_of(build(metadata)).encode(),
        cli.checksum(data, "fasta").encode(),
    )
    (tmp_path / "t.fhr.fa").write_bytes(data)
    monkeypatch.chdir(tmp_path)

    def before():
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(data)))

    (code, _, err), _ = both(monkeypatch, capsys, *argv, before=before)
    assert code == 0, err
    assert [reason for _, reason in fallbacks(trace)] == ["python-number"]
    assert [e for e in events(trace) if e["event"] != "fallback"] == []


# --------------------------------- #30 re-review: limits, streams, scalars

#: The commands that read an FHR header through the engine, as run in a
#: directory from ``_header_files``.
HEADER_COMMANDS = [
    ("verify", "t.fhr.fa"),
    ("verify", "--type", "fasta", "-"),
    ("verify-links", "t.fhr.fa"),
    ("validate", "t.fhr.fa"),
    ("convert", "t.fhr.fa", "out.yaml"),
    ("combine", "--type", "fasta", "meta.yaml", "seq.fa", "-o", "out.fa"),
]
HEADER_COMMAND_IDS = [
    "verify",
    "verify-stdin",
    "verify-links",
    "validate",
    "convert",
    "combine",
]

needs_int_limit = pytest.mark.skipif(
    not hasattr(sys, "get_int_max_str_digits"),
    reason="NOT_RUN: Python before 3.10.7 has no integer conversion limit",
)


@contextmanager
def int_digits(limit):
    """Python's integer string-conversion limit set to LIMIT (0: none) for
    the block; nothing on a Python without one."""
    if not hasattr(sys, "get_int_max_str_digits"):
        yield
        return
    previous = sys.get_int_max_str_digits()
    sys.set_int_max_str_digits(limit)
    try:
        yield
    finally:
        sys.set_int_max_str_digits(previous)


@contextmanager
def backend(mode):
    if mode == "rust":
        require_engine()
    previous = bioheaders.engine()
    bioheaders.set_engine(mode)
    try:
        yield
    finally:
        bioheaders.set_engine(previous)


def stamped(metadata, line=None, old=None, new=None):
    """The example FASTA with LINE added as its second header line, or OLD
    replaced by NEW (bytes), and the checksum stamped again."""
    plain = build(metadata)
    data = plain if line is None else with_header_line(plain, line)
    if old is not None:
        assert old in data
        data = data.replace(old, new)
    with int_digits(0):
        digest = cli.checksum(data, "fasta")
    return data.replace(checksum_of(plain).encode(), digest.encode())


def _header_files(tmp_path, monkeypatch, data):
    """Write DATA as t.fhr.fa (and its header as meta.yaml, with seq.fa) in
    TMP_PATH, change to it, and return the BEFORE hook for ``both``."""
    (tmp_path / "t.fhr.fa").write_bytes(data)
    (tmp_path / "seq.fa").write_bytes(FASTA)
    (tmp_path / "meta.yaml").write_bytes(
        b"".join(line[2:] + b"\n" for line in data.splitlines() if line[:2] == b";~")
    )
    monkeypatch.chdir(tmp_path)

    def before():
        (tmp_path / "out.yaml").unlink(missing_ok=True)
        (tmp_path / "out.fa").unlink(missing_ok=True)
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(data)))

    return before


def divergences(trace):
    return [e for e in events(trace) if e["event"] != "fallback"]


@needs_int_limit
@pytest.mark.parametrize("value", ["decimal", "hex"])
@pytest.mark.parametrize("argv", HEADER_COMMANDS, ids=HEADER_COMMAND_IDS)
def test_a_lowered_integer_limit_is_not_applied(
    metadata, tmp_path, monkeypatch, capsys, trace, argv, value
):
    """#30 re-review finding 2, then R13 (Tools-Python#41): the toolkit's
    readers and writers do not depend on the process's limit. Under a limit
    of 1,000, a 2,000-digit integer is read exactly in both modes, and the
    engine's reading stands."""
    number = "9" * 2000 if value == "decimal" else "0x" + "f" * 1700
    before = _header_files(
        tmp_path, monkeypatch, stamped(metadata, f"x-other: {number}")
    )
    with int_digits(1000):
        (code, _, err), _ = both(monkeypatch, capsys, *argv, before=before)
    assert code == 0, err
    assert fallbacks(trace) == []
    assert divergences(trace) == []


@needs_int_limit
@pytest.mark.parametrize("argv", HEADER_COMMANDS, ids=HEADER_COMMAND_IDS)
def test_a_lifted_integer_limit_reads_long_integers(
    metadata, tmp_path, monkeypatch, capsys, trace, argv
):
    """#30 re-review findings 1 and 2: with no limit, both backends read a
    5,000-digit integer, and the engine's reading stands."""
    before = _header_files(
        tmp_path, monkeypatch, stamped(metadata, "x-other: " + "9" * 5000)
    )
    with int_digits(0):
        (code, _, err), _ = both(monkeypatch, capsys, *argv, before=before)
    assert code == 0, err
    assert fallbacks(trace) == []
    assert divergences(trace) == []


@needs_int_limit
def test_reading_with_the_limit_lifted_fills_the_record(metadata, trace):
    """#30 re-review finding 1: ``fhr(...).input_fasta`` replaces the
    record with what it read, in both backends."""
    data = stamped(metadata, "x-other: " + "9" * 5000)
    readings = {}
    with int_digits(0):
        for mode in ("python", "rust"):
            with backend(mode):
                record = fhr(genome="STALE")
                record.input_fasta(io.BytesIO(data))
                readings[mode] = record.__dict__
    assert readings["rust"] == readings["python"]
    assert readings["rust"]["x-other"] == 10**5000 - 1
    assert readings["rust"]["genome"] != "STALE"


@pytest.mark.parametrize("form", ["fasta", "yaml", "json"])
def test_the_integer_limit_fallback_installs_pythons_reading(
    metadata, monkeypatch, trace, form
):
    """#30 re-review finding 1: where a read hook takes the Python reader's
    reading (``integer-limit``), that reading is installed in the record the
    caller holds, not in a throwaway one."""
    data = build(metadata)
    text = {
        "fasta": data,
        "yaml": fhr(**metadata).output_yaml(),
        "json": fhr(**metadata).output_json(),
    }[form]
    expected = fhr()
    getattr(expected, f"input_{form}")(text)  # the default Python backend
    monkeypatch.setattr(_engine, "python_int_limit", lambda value: True)
    with backend("rust"):
        record = fhr(genome="STALE", other="stale")
        getattr(record, f"input_{form}")(text)
    assert record.__dict__ == expected.__dict__
    command = "input-header" if form == "fasta" else "input-metadata"
    assert fallbacks(trace) == [(command, "integer-limit")]


def test_engine_fhgm_route_is_not_gated_by_the_interpreter_limit(monkeypatch, trace):
    """FHGM's reader keeps integers exactly (R13) whatever the process's
    limit, so a lowered limit no longer sends the route to the Python path;
    the engine's own ``python-number`` mark covers a long integer
    (tests/engine_fhgm_test.py::test_differential_numbers)."""
    require_engine()
    from fhgm_test import carrier, header, record

    from bioheaders import fhgm

    monkeypatch.setenv(fhgm.DRAFT_ENV, "1")
    data = carrier(header([record()]))
    reports = {}
    with int_digits(1000):
        for mode in ("python", "rust"):
            with backend(mode):
                reports[mode] = fhgm.check_models(data).lines()
    assert reports["rust"] == reports["python"]
    assert ("fhgm-check-models", "integer-limit") not in fallbacks(trace)


def test_engine_header_report_by_pythons_old_limit_takes_the_python_path(
    tmp_path, trace
):
    """The engine reads GFF3 header reports by Python's default 4,300-digit
    limit, which the toolkit's reader no longer applies (R13): a report
    holding that limit's message takes the Python path (``integer-limit``),
    which reads the integer exactly."""
    require_engine()
    from bioheaders import gff3

    source = (ROOT / "examples/fhgff3/annotation.fhgff3.gff3").read_bytes()
    marker = b"#~documentation"
    path = tmp_path / "a.gff3"
    path.write_bytes(
        source.replace(marker, b"#~x-big: " + b"9" * 5000 + b"\n" + marker)
    )
    reports = {}
    for mode in ("python", "rust"):
        with backend(mode):
            reports[mode] = gff3.header_report(str(path), None)
    assert reports["rust"] == reports["python"]
    assert reports["python"]["yaml"]["ok"] is True
    assert fallbacks(trace) == [("gff3-header-report", "integer-limit")]


def test_int_limit_is_the_toolkits_r13_limit():
    """``python_int_limit`` is the toolkit's R13 limit (MAX_INTEGER_DIGITS
    digits), not the interpreter's, at any interpreter limit."""
    for limit in (640, 4300, 0):
        with int_digits(limit):
            for digits in (4301, MAX_INTEGER_DIGITS):
                assert not _engine.python_int_limit({"a": [10**digits - 1]})
                assert _engine.python_int_limit({"a": [-(10**digits)]}) == (
                    digits == MAX_INTEGER_DIGITS
                )


#: Header changes the engine cannot read as Python does: an integer over
#: the toolkit's R13 limit, a decimal Python reads as an integer, an exponent beyond
#: 64 bits (read as 0.0) and a surrogate escape (kept as a lone surrogate).
STREAM_CASES = {
    "decimal": {"line": "x-other: " + "9" * 4301},  # over a 4,300-digit R13 limit
    "fraction": {"old": b";~  L50: 1\n", "new": b";~  L50: 0.99999999999999999999\n"},
    "exponent": {"line": "x-other: 1.0e-9223372036854775808"},
    "surrogate": {"line": 'x-other: "\\ud800"'},
}


@pytest.mark.parametrize("case", sorted(STREAM_CASES))
@pytest.mark.parametrize(
    "argv",
    [("verify", "--type", "fasta", "-"), ("validate", "--from", "fasta", "-")],
    ids=["verify", "validate"],
)
def test_streams_over_the_replay_limit_replay_their_header_block(
    metadata, tmp_path, monkeypatch, capsys, trace, argv, case
):
    """#30 re-review finding 3: standard input over REPLAY_LIMIT is not
    kept, but its header block is, so the Python reader still decides what
    the engine cannot (the engine's digest stands in for the checksum)."""
    monkeypatch.setattr(_engine, "REPLAY_LIMIT", 64)
    before = _header_files(
        tmp_path, monkeypatch, stamped(metadata, **STREAM_CASES[case])
    )
    if case == "decimal":  # the R13 limit, lowered to keep the input small
        monkeypatch.setattr(_integers, "MAX_INTEGER_DIGITS", 4300)
    both(monkeypatch, capsys, *argv, before=before)
    assert divergences(trace) == []
    reasons = {reason for _, reason in fallbacks(trace)}
    if argv[0] == "verify":
        assert reasons, "the Python path decided"
    assert reasons <= {"integer-limit", "python-number", "surrogate"}


def test_stream_header_blocks_not_kept_are_traced(
    metadata, tmp_path, monkeypatch, capsys, trace
):
    """#30 re-review finding 3: where even the header block of a stream over
    REPLAY_LIMIT was not kept, the engine's verdict stands, traced
    ``unchecked``."""
    monkeypatch.setattr(_engine, "REPLAY_LIMIT", 64)
    monkeypatch.setattr(_engine, "_head_limit", lambda: 16)
    before = _header_files(
        tmp_path, monkeypatch, stamped(metadata, **STREAM_CASES["fraction"])
    )
    before()
    code, out, _ = run_cli(
        monkeypatch, capsys, "rust", "verify", "--type", "fasta", "-"
    )
    assert code != 0 and out == ""
    assert [e["event"] for e in events(trace)] == ["unchecked"]


@pytest.mark.parametrize("case", ["near-miss", "fhr1"])
def test_links_python_number_target_reads_it_once(
    metadata, tmp_path, monkeypatch, capsys, trace, case
):
    """#30 re-review finding 4: a ``verify-links`` target the Python reader
    decides (``python-number``) is read and warned about once, as on the
    Python path: the Python target checks' result is carried on."""
    if case == "near-miss":  # rule V5's near-miss warning
        data = stamped(
            metadata,
            old=b";~schema: https://w3id.org/fair-bioheaders/fhr/v0.6.0\n",
            new=b";~schema: https://w3id.org/fair-bioheaders/fhr/core.yaml\n",
        )
        data = stamped_again(metadata, data, **STREAM_CASES["fraction"])
    else:  # rule V6: schemaVersion 1 (Python reads 0.999... as 1.0)
        data = stamped(
            metadata,
            old=b";~schema: https://w3id.org/fair-bioheaders/fhr/v0.6.0\n"
            b";~schemaVersion: '2.1'\n",
            new=b";~schema: https://raw.githubusercontent.com/FAIR-bioHeaders/"
            b"FHR-Specification/main/fhr.json\n;~schemaVersion: 0.99999999999999999999\n",
        )
    (tmp_path / "t.fhr.fa").write_bytes(data)
    monkeypatch.chdir(tmp_path)
    opened = []
    real_open = cli.open_input

    def counting_open(path, *args, **kwargs):
        opened.append(path)
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(cli, "open_input", counting_open)
    (code, out, err), _ = both(monkeypatch, capsys, "verify-links", "t.fhr.fa")
    assert err.count("warning") == 1, err
    # One read of the target in each mode: the engine route reads its bytes
    # itself, then the Python target checks read it once.
    assert opened == ["t.fhr.fa", "t.fhr.fa"]
    assert divergences(trace) == []
    if code == 0:
        assert fallbacks(trace) == [("verify-links", "python-number")]


def stamped_again(metadata, data, old, new):
    """DATA (stamped) with OLD replaced by NEW and its checksum stamped again."""
    record = fhr()
    record.input_fasta(data)
    changed = data.replace(old, new)
    return changed.replace(
        record.checksum.encode(), cli.checksum(changed, "fasta").encode()
    )


#: Scalars the Python reader reads that the engine cannot: an exponent
#: beyond 64 bits (``0.0``, ``-0.0``) and quoted surrogate escapes (a lone
#: surrogate, a surrogate pair kept as two).
SCALARS = {
    "exponent": ("x-other: 1.0e-9223372036854775808", "python-number"),
    "negative-exponent": ("x-other: -1.0e-9223372036854775808", "python-number"),
    "surrogate": ('x-other: "\\ud800"', "surrogate"),
    "surrogate-pair": ('x-other: "\\ud83d\\ude00"', "surrogate"),
}


@pytest.mark.parametrize("case", sorted(SCALARS))
@pytest.mark.parametrize("argv", HEADER_COMMANDS, ids=HEADER_COMMAND_IDS)
def test_scalars_python_reads_keep_the_python_verdict(
    metadata, tmp_path, monkeypatch, capsys, trace, argv, case
):
    """#30 re-review finding 5: where the engine cannot read a scalar the
    Python reader reads, the Python reader's reading (and, through it, the
    Python path's verdict) stands, a traced fallback, not a divergence."""
    line, reason = SCALARS[case]
    before = _header_files(tmp_path, monkeypatch, stamped(metadata, line))
    both(monkeypatch, capsys, *argv, before=before)
    assert divergences(trace) == []
    reasons = {reason for _, reason in fallbacks(trace)}
    assert reasons == {reason}


@pytest.mark.parametrize("stdin", [False, True], ids=["file", "stdin"])
def test_a_verify_divergence_prints_only_the_engine_error(
    metadata, tmp_path, monkeypatch, capsys, trace, stdin
):
    """#30 re-review finding 6: where the Python path accepts what the engine
    rejects and the engine's verdict stands (a ``python-accepted``
    divergence, stubbed here), the Python run's output (its warnings,
    ``Checksum verified.``) is dropped: only the engine's error is printed."""
    data = stamped(
        metadata,
        old=b";~schema: https://w3id.org/fair-bioheaders/fhr/v0.6.0\n",
        new=b";~schema: https://w3id.org/fair-bioheaders/fhr/core.yaml\n",
    )
    data = stamped_again(metadata, data, **STREAM_CASES["fraction"])
    before = _header_files(tmp_path, monkeypatch, data)
    monkeypatch.setattr(_engine, "python_reading_passes", lambda report: False)
    before()
    argv = ("verify", "--type", "fasta", "-") if stdin else ("verify", "t.fhr.fa")
    code, out, err = run_cli(monkeypatch, capsys, "rust", *argv)
    assert code == 1 and out == "", out
    assert "warning" not in err and "Checksum verified" not in err, err
    assert [e["event"] for e in events(trace)] == ["python-accepted"]


@pytest.mark.parametrize("nested", [True, False], ids=["gzip-gzip", "gzip"])
def test_verify_stream_starting_with_gzip_magic_takes_the_python_path(
    metadata, tmp_path, monkeypatch, capsys, trace, nested
):
    """Review of Tools#293, F8: ``verify -`` decompresses standard input once
    (``open_input``) and hands the engine the result, which the engine
    sniffed again: a gzip member inside a gzip input was decompressed twice
    and verified, where the Python path reads the inner member as data and
    finds no header. A decompressed stream that starts with the gzip magic
    now takes the Python path, traced ``gzip-magic``. A gzip file by path
    (the engine reads it, decompressing once, as the Python path does) and
    a single gzip on standard input stay on the engine."""
    data = gzip.compress(build(metadata))
    if nested:
        data = gzip.compress(data)
    before = _header_files(tmp_path, monkeypatch, data)
    (code, out, err), _ = both(
        monkeypatch, capsys, "verify", "--type", "fasta", "-", before=before
    )
    if nested:
        assert code == 1 and "No ;~ FHR metadata header found" in err, err
        assert fallbacks(trace) == [("verify", "gzip-magic")]  # the rust run only
    else:
        assert code in (0, None) and "Checksum verified." in out, (out, err)
        assert events(trace) == []
    (path_code, _, path_err), _ = both(
        monkeypatch, capsys, "verify", "--type", "fasta", "t.fhr.fa"
    )
    assert (path_code, path_err) == (code, err)
    assert divergences(trace) == []
    assert fallbacks(trace) == ([("verify", "gzip-magic")] if nested else [])


def test_verify_stdin_decoded_to_the_magic_but_not_gzip(
    metadata, tmp_path, monkeypatch, capsys, trace
):
    """Review of #36: a decompressed ``verify -`` stream that starts with
    ``1f 8b`` but is not gzip (a junk first line) is the Python reader's to
    read as data, as by path; engine mode gives the same result, traced
    ``gzip-magic``."""
    data = gzip.compress(b"\x1f\x8b\n" + build(metadata))
    before = _header_files(tmp_path, monkeypatch, data)
    (code, out, err), _ = both(
        monkeypatch, capsys, "verify", "--type", "fasta", "-", before=before
    )
    (path_code, path_out, path_err), _ = both(
        monkeypatch, capsys, "verify", "--type", "fasta", "t.fhr.fa"
    )
    assert (path_code, path_out, path_err) == (code, out, err)
    assert divergences(trace) == []
    assert ("verify", "gzip-magic") in fallbacks(trace)


@pytest.mark.parametrize("inner", ["gzip", "magic-line", "none"])
def test_validate_stdin_decoded_to_the_magic_takes_the_python_path(
    metadata, tmp_path, monkeypatch, capsys, trace, inner
):
    """Review of #36: ``validate -`` decompresses standard input once and
    hands the read hook the result. A result starting with the gzip magic
    (a gzip member, or a junk ``1f 8b`` line) is read by the Python reader in
    both modes, traced ``gzip-magic``; a single gzip stays on the engine."""
    data = build(metadata)
    if inner == "gzip":
        data = gzip.compress(data)
    elif inner == "magic-line":
        data = b"\x1f\x8b\n" + data
    before = _header_files(tmp_path, monkeypatch, gzip.compress(data))
    (code, out, err), _ = both(
        monkeypatch, capsys, "validate", "--from", "fasta", "-", before=before
    )
    if inner == "gzip":
        assert code not in (0, None), (out, err)
    else:
        assert code in (0, None) and "metadata is valid." in out, (out, err)
    assert divergences(trace) == []
    expected = [] if inner == "none" else [("input-header", "gzip-magic")]
    assert fallbacks(trace) == expected


@pytest.mark.parametrize("inner", ["magic-line", "none"])
def test_convert_header_block_decoded_to_the_magic(
    metadata, tmp_path, monkeypatch, capsys, trace, inner
):
    """Review of #36: ``convert`` hands the engine a FASTA file's header
    block decompressed once (``_convert_input``). A block starting with the
    gzip magic (here a junk ``1f 8b`` line, which the Python reader skips)
    was decompressed again by the engine and failed ("Invalid gzip input");
    it now takes the Python writer, traced ``gzip-magic``. A plain gzip
    file stays on the engine."""
    data = build(metadata)
    if inner == "magic-line":
        data = b"\x1f\x8b\n" + data
    before = _header_files(tmp_path, monkeypatch, gzip.compress(data))
    (code, out, err), _ = both(
        monkeypatch,
        capsys,
        "convert",
        "--from",
        "fasta",
        "--to",
        "json",
        "t.fhr.fa",
        "-",
        before=before,
    )
    assert code in (0, None) and json.loads(out)["schemaVersion"], (out, err)
    assert divergences(trace) == []
    if inner == "none":
        assert fallbacks(trace) == []
    else:
        assert fallbacks(trace) == [
            ("input-header", "gzip-magic"),
            ("convert", "gzip-magic"),
        ]


@unless_root
def test_verify_unreadable_file_keeps_the_python_message(
    metadata, tmp_path, monkeypatch, capsys, trace
):
    """#30 re-review finding 7: an unreadable file fails with the Python
    reader's error text in both modes."""
    _header_files(tmp_path, monkeypatch, build(metadata))
    (tmp_path / "t.fhr.fa").chmod(0)
    try:
        (code, out, err), _ = both(monkeypatch, capsys, "verify", "t.fhr.fa")
    finally:
        (tmp_path / "t.fhr.fa").chmod(0o644)
    assert code == 1 and out == "" and "Permission denied" in err, err
    assert events(trace) == []


@pytest.mark.parametrize(
    "line",
    ["x-other: 1.0e-9223372036854775808", "x-other: a﻿b"],
    ids=["exponent", "bom"],
)
def test_links_parents_python_may_read_are_inexact(
    metadata, family, monkeypatch, capsys, trace, line
):
    """#30 re-review nit: a parent the engine cannot read but the Python
    reader may (an exponent beyond 64 bits, a U+FEFF) falls back labelled
    ``inexact-message``, not ``python-raises``."""
    (family / "odd.fhr.fa").write_bytes(with_header_line(build(metadata), line))
    monkeypatch.chdir(family)
    both(monkeypatch, capsys, "verify-links", "target.fhp.fa", "odd.fhr.fa")
    assert fallbacks(trace) == [("verify-links", "inexact-message")]
