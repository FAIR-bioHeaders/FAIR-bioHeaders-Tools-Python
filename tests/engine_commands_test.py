# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""``strip``, ``verify-links`` and the header-reading commands on the engine:
their output, exit status and files, and the limits and refusals around them."""

import copy
import gzip
import io
import json
import os
import subprocess
import sys
import threading
from contextlib import contextmanager
from pathlib import Path

import pytest

from bioheaders import MAX_INTEGER_DIGITS, _engine, cli, fhr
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
    """Count engine strip calls and verify-links reports."""

    def __init__(self, monkeypatch):
        self.strips = 0
        self.reports = 0
        real_strip, real_report = _engine.strip, cli._links_report

        def strip(*args, **kwargs):
            self.strips += 1
            return real_strip(*args, **kwargs)

        def report(args, data, parents, warnings):
            self.reports += 1
            return real_report(args, data, parents, warnings)

        monkeypatch.setattr(_engine, "strip", strip)
        monkeypatch.setattr(cli, "_links_report", report)


def run_cli(monkeypatch, capsys, *argv):
    """Run ``bioheaders ARGV`` in-process."""
    monkeypatch.setattr(sys, "argv", ["bioheaders", *map(str, argv)])
    status = cli.main()
    out, err = capsys.readouterr()
    return status, out, err


def spied(monkeypatch, capsys, *argv, before=None):
    """Run ARGV, after ``before()``; return (its result, its ``Spy``)."""
    if before:
        before()
    spy = Spy(monkeypatch)
    return run_cli(monkeypatch, capsys, *argv), spy


#: chmod cannot make a file unreadable for root.
unless_root = pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0,
    reason="NOT_RUN: running as root, which can read a mode-000 file",
)


# ------------------------------------------------------------------ strip


@pytest.mark.parametrize("kind", ["fasta", "gfa"])
@pytest.mark.parametrize("output", ["out.plain", "out.gz", "out.bgz"])
def test_strip_files(metadata, kind, output, tmp_path, monkeypatch, capsys):
    body = FASTA if kind == "fasta" else GFA
    source = tmp_path / f"in.fhr.{'fa' if kind == 'fasta' else 'gfa'}"
    source.write_bytes(build(metadata, body, kind))
    target = tmp_path / output
    assert run_cli(monkeypatch, capsys, "strip", source, target) == (0, "", "")
    written = target.read_bytes()
    if output != "out.plain":
        assert written[:4] == b"\x1f\x8b\x08\x04"  # BGZF
        written = gzip.decompress(written)
    assert written == body


def test_strip_gzip_input_matches(metadata, tmp_path, monkeypatch, capsys):
    source = tmp_path / "in.fhr.fa.gz"
    source.write_bytes(gzip.compress(build(metadata)))
    target = tmp_path / "out.fa"

    def reset():
        target.unlink(missing_ok=True)

    (status, out, err), spy = spied(
        monkeypatch, capsys, "strip", source, target, before=reset
    )
    assert status == 0 and spy.strips == 1
    assert target.read_bytes() == FASTA


def test_strip_to_stdout(metadata, tmp_path):
    source = tmp_path / "in.fhr.fa"
    source.write_bytes(build(metadata))
    result = subprocess.run(
        [str(BIN / "bioheaders"), "strip", str(source)],
        capture_output=True,
        env={"PATH": ""},
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, FASTA, b"")


@pytest.mark.parametrize("output", [None, "out.fa"])
def test_strip_rejection_writes_nothing(
    metadata, output, tmp_path, monkeypatch, capsys
):
    """A late header line: nothing is written (stdout is checked before any
    byte is written; a file is replaced only on success)."""
    source = tmp_path / "in.fhr.fa"
    source.write_bytes(build(metadata) + b";~genome: late\n")
    target = tmp_path / "out.fa"
    target.write_bytes(b"existing\n")
    argv = ["strip", source] + ([target] if output else [])
    (status, out, err), spy = spied(monkeypatch, capsys, *argv)
    assert status == 1 and out == ""
    assert "FHR header line after sequence data at line" in err
    assert spy.strips == 1
    assert target.read_bytes() == b"existing\n"


def test_strip_stdin(metadata, monkeypatch):
    data = build(metadata)
    spy = Spy(monkeypatch)
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(data)))
    out = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(out))
    monkeypatch.setattr(sys, "argv", ["bioheaders", "strip", "--type", "fasta", "-"])
    assert cli.main() in (0, None)
    sys.stdout.flush()
    assert out.getvalue() == FASTA
    # Standard input is streamed: one pass, as it cannot be read again.
    assert spy.strips == 1


def test_strip_rejection_is_the_engines(tmp_path):
    """A rejected input raises the engine's error."""
    source = tmp_path / "late.fa"
    source.write_bytes(b">s\nACGT\n;~genome: late\n")
    with pytest.raises(ValueError, match="FHR header line after sequence data"):
        _engine.strip(str(source), "fasta", io.BytesIO())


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
def test_links(family, parents, status, require_all, monkeypatch, capsys):
    monkeypatch.chdir(family)
    argv = ["verify-links"] + (["--require-all"] if require_all else [])
    argv += ["target.fhp.fa", *parents]
    (code, out, err), spy = spied(monkeypatch, capsys, *argv)
    # The FHGFF3 claim is never checkable here, so --require-all always fails.
    assert code == (3 if require_all else status), out
    assert spy.reports == 1
    assert out.splitlines()[-1] == cli.IDENTITY_NOTICE  # FHP target


def test_links_reasons(family, monkeypatch, capsys):
    monkeypatch.chdir(family)
    (code, out, _), spy = spied(
        monkeypatch, capsys, "verify-links", "target.fhp.fa", "plain.fa", "notes.txt"
    )
    assert spy.reports == 1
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
    (code, out, _), spy = spied(monkeypatch, capsys, "verify-links", "t.fa", "p.fa")
    assert code == 0 and spy.reports == 1
    assert out.splitlines() == [
        "no parent files recorded",
        "p.fa: not a recorded parent",
        cli.IDENTITY_NOTICE,
    ]


def test_links_target_errors(family, monkeypatch, capsys):
    monkeypatch.chdir(family)
    data = (family / "target.fhp.fa").read_bytes()
    (family / "target.fhp.fa").write_bytes(data.replace(b"MKTAY", b"MKTAW"))
    (code, out, err), spy = spied(
        monkeypatch, capsys, "verify-links", "target.fhp.fa", "genome.fhr.fa"
    )
    assert code == 1 and out == ""
    assert err.strip() == "FHP: Checksum verification failed"
    assert spy.reports == 0


def _reference_target(tmp_path):
    from fhgff3_test import BODY, EXAMPLES

    reference = json.loads((EXAMPLES / "minimal-reference.fhgff3.json").read_text())
    (tmp_path / "ref.gff3").write_bytes(combine(fhr(**reference), BODY, "gff3"))
    return reference["genomeReference"]


SEQCOL = "S" * 32


def _genome(metadata, **fields):
    return build(metadata, **fields)


#: (name, {file: builder(metadata)}, extra arguments): each the D-08 comparison
#: of verify-links.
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


#: The cases where nothing could be compared, and the one that matches.
D08_STATUS = {
    "matched": ("matched", 0),
    "plain-fasta": ("not checked", 0),
    "unsupported": ("not checked", 0),
    "no-genome": ("not checked", 0),
}


@pytest.mark.parametrize("name, files, extra", D08_CASES, ids=[c[0] for c in D08_CASES])
def test_links_genome_reference(
    metadata, tmp_path, monkeypatch, capsys, name, files, extra
):
    monkeypatch.chdir(tmp_path)
    reference = _reference_target(tmp_path)
    for file, builder in files.items():
        (tmp_path / file).write_bytes(builder(metadata))
    (code, out, _), spy = spied(
        monkeypatch, capsys, "verify-links", *extra, "ref.gff3", *files
    )
    assert spy.reports == 1
    status, expected = D08_STATUS.get(name, ("not matched", 3))
    assert out.startswith(f"genomeReference {reference['accession']}: {status} (")
    assert code == expected


def test_links_damaged_genome(metadata, tmp_path, monkeypatch, capsys):
    """A genome that cannot be read (a truncated gzip member) is an error."""
    monkeypatch.chdir(tmp_path)
    _reference_target(tmp_path)
    data = gzip.compress(_genome(metadata, seqcol_id=SEQCOL))
    (tmp_path / "genome.fa.gz").write_bytes(data[: len(data) // 2])
    (code, out, err), spy = spied(
        monkeypatch, capsys, "verify-links", "ref.gff3", "genome.fa.gz"
    )
    assert code == 1 and out == "" and err
    assert spy.reports == 0


def _refused_genome(metadata, line):
    """A genome recording the reference's SeqCol digest with one more header
    ``line`` (raw bytes) that the reader refuses; it stops
    before the checksum, so it is left as it was."""
    data = _genome(metadata, seqcol_id=SEQCOL)
    end = data.index(b"\n") + 1
    return data[:end] + b";~x-junk: " + line + b"\n" + data[end:]


#: Header values that are refused, each in a genome that would otherwise match.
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
    name, extra, metadata, tmp_path, monkeypatch, capsys
):
    """A parent holding an integer over the R13 limit is neither matched nor
    "not checked": the run is a limit outcome (exit 4)."""
    monkeypatch.chdir(tmp_path)
    _reference_target(tmp_path)
    data = _refused_genome(metadata, OVER_LIMIT_GENOMES[name])
    (tmp_path / "g.fa").write_bytes(data)
    (code, out, err), _ = spied(
        monkeypatch, capsys, "verify-links", *extra, "ref.gff3", "g.fa"
    )
    assert code == cli.LIMIT_EXIT, err
    assert "x-junk is an integer of" in err and "limit outcome" in err


@pytest.mark.parametrize("name", sorted(REFUSED_GENOMES))
@pytest.mark.parametrize("extra", [(), ("--require-all",)])
def test_links_refused_parent(name, extra, metadata, tmp_path, monkeypatch, capsys):
    """A parent whose header cannot be read never matches: it is ``not checked``,
    with the reason."""
    monkeypatch.chdir(tmp_path)
    _reference_target(tmp_path)
    (tmp_path / "g.fa").write_bytes(_refused_genome(metadata, REFUSED_GENOMES[name]))
    code, out, err = run_cli(
        monkeypatch, capsys, "verify-links", *extra, "ref.gff3", "g.fa"
    )
    assert err == ""
    assert "g.fa: not checked (" in out and "matched (g.fa)" not in out
    assert code == (3 if extra else 0)


def test_links_parent_with_an_integer_over_pythons_limit(
    metadata, tmp_path, monkeypatch, capsys
):
    """A parent holding a 5,000-digit integer is read exactly (R13) and
    compared."""
    monkeypatch.chdir(tmp_path)
    _reference_target(tmp_path)
    data = _genome(metadata, seqcol_id=SEQCOL)
    record = fhr()
    record.input_fasta(data)
    record.__dict__["x-big"] = 10**5000 - 1
    record.schema = "https://w3id.org/fair-bioheaders/fhr/v0.5.0"
    record.schemaVersion = "2.1"
    (tmp_path / "g.fa").write_bytes(combine(record, FASTA, "fasta"))
    (code, out, err), spy = spied(
        monkeypatch, capsys, "verify-links", "ref.gff3", "g.fa"
    )
    assert (code, err) == (3, "")
    assert ": not matched (g.fa records seqcol_id SSS" in out


def test_links_legacy_fhr_json_parent(metadata, family, monkeypatch, capsys):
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
    (code, out, _), spy = spied(
        monkeypatch, capsys, "verify-links", "target.fhp.fa", "legacy.fhr.fa"
    )
    assert spy.reports == 1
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


@pytest.mark.parametrize("name", ["genome.fhr.fa", "target.fhp.fa"])
def test_links_reads_a_named_pipe(family, name, monkeypatch, capsys):
    """The engine reads files by name, so a target that is a pipe is copied,
    and a parent is read in Python, without a copy."""
    if not hasattr(os, "mkfifo"):
        return  # the session forbids skips
    monkeypatch.chdir(family)
    data = (family / name).read_bytes()
    argv = ["verify-links", "target.fhp.fa", "genome.fhr.fa"]
    expected = run_cli(monkeypatch, capsys, *argv)
    assert expected[0] == 0
    (family / name).unlink()
    os.mkfifo(family / name)
    writer = threading.Thread(target=(family / name).write_bytes, args=(data,))
    writer.start()
    assert run_cli(monkeypatch, capsys, *argv) == expected
    writer.join(timeout=10)


def test_links_more_parents_than_the_engine_takes_at_once(family, monkeypatch, capsys):
    """Over the engine's limit for one call (4,096; lowered here)."""
    monkeypatch.chdir(family)
    argv = ["verify-links", "--require-all", "target.fhp.fa", "plain.fa", "notes.txt"]
    argv += ["other.fhr.fa", "genome.fhr.fa.gz", "genome.fhr.fa"]
    expected = run_cli(monkeypatch, capsys, *argv)
    assert "matched (genome.fhr.fa.gz, genome.fhr.fa)" in expected[1]
    for limit in (1, 2, 3):
        monkeypatch.setattr(_engine, "LINKS_PARENT_LIMIT", limit)
        assert run_cli(monkeypatch, capsys, *argv) == expected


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
    """``verify-links`` reads a parent in chunks: a 128 MiB parent adds under
    32 MiB to its peak RSS over a small parent. Linux only (``ru_maxrss`` in
    KiB)."""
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

    def peak(name):
        result = subprocess.run(
            [sys.executable, "-c", LAUNCHER, str(BIN / "bioheaders")]
            + ["verify-links", f"{name}.fhp.fa", f"{name}.fhr.fa"],
            capture_output=True,
            text=True,
            cwd=tmp_path,
            env={"PATH": ""},
        )
        status, kib = map(int, result.stdout.split())
        assert status == 0, result.stderr
        return kib * 1024

    small, big = peak("small"), peak("big")
    assert big - small < 32 * 2**20, (small, big)


def test_environment_byte_limits_parse(monkeypatch):
    """The remaining engine size limit reads a whole number of bytes from
    the environment (``BIOHEADERS_ENGINE_HEADER_REPORT_LIMIT``)."""
    name = "BIOHEADERS_ENGINE_HEADER_REPORT_LIMIT"
    monkeypatch.delenv(name, raising=False)
    assert _engine._environment_bytes(name, 64 * 2**20) == 64 * 2**20
    monkeypatch.setenv(name, " 1048576 ")
    assert _engine._environment_bytes(name, 64 * 2**20) == 2**20
    monkeypatch.setenv(name, "1G")
    with pytest.raises(ValueError, match=f"{name} must be"):
        _engine._environment_bytes(name, 64 * 2**20)


def test_links_gzip_target_matches(family, monkeypatch, capsys):
    monkeypatch.chdir(family)
    data = (family / "target.fhp.fa").read_bytes()
    (family / "target.fhp.fa.gz").write_bytes(gzip.compress(data))
    (code, out, _), spy = spied(
        monkeypatch, capsys, "verify-links", "target.fhp.fa.gz", "genome.fhr.fa"
    )
    assert code == 0 and spy.reports == 1
    assert out.startswith("derivedFrom[0] FHR translatedFrom: matched (genome.fhr.fa)")


@unless_root
@pytest.mark.parametrize("unreadable", ["genome.fhr.fa", "target.fhp.fa"])
def test_links_unreadable_input(family, unreadable, monkeypatch, capsys):
    monkeypatch.chdir(family)
    (family / unreadable).chmod(0)
    try:
        (code, out, err), spy = spied(
            monkeypatch, capsys, "verify-links", "target.fhp.fa", "genome.fhr.fa"
        )
    finally:
        (family / unreadable).chmod(0o644)
    assert code == 1 and out == "" and spy.reports == 0
    label = "FHP" if unreadable == "genome.fhr.fa" else "FHR"
    assert err.startswith(f"{label}: [Errno 13] Permission denied: "), err
    assert unreadable in err


def test_links_target_errors_come_before_a_missing_parent(family, monkeypatch, capsys):
    monkeypatch.chdir(family)
    argv = ["verify-links", "target.fhp.fa", "missing.fa"]
    code, out, err = run_cli(monkeypatch, capsys, *argv)
    assert (code, out) == (1, "") and err.startswith("FHP: [Errno 2] ")
    target = family / "target.fhp.fa"
    target.write_bytes(target.read_bytes().replace(b"MKTAY", b"MKTAW"))
    code, out, err = run_cli(monkeypatch, capsys, *argv)
    assert (code, out, err) == (1, "", "FHP: Checksum verification failed\n")


def test_links_stdin(family, monkeypatch, capsys):
    monkeypatch.chdir(family)
    spy = Spy(monkeypatch)
    data = (family / "target.fhp.fa").read_bytes()
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(data)))
    status, out, _ = run_cli(
        monkeypatch,
        capsys,
        "verify-links",
        "--type",
        "fasta",
        "-",
        "genome.fhr.fa",
    )
    assert status == 0, out
    assert spy.reports == 1


@unless_root
@pytest.mark.parametrize("output", [None, "out.fa"])
def test_strip_unreadable_input(metadata, output, tmp_path, monkeypatch, capsys):
    """An input that passes the path checks but cannot be read: nothing is
    written."""
    source = tmp_path / "in.fhr.fa"
    source.write_bytes(build(metadata))
    source.chmod(0)
    target = tmp_path / "out.fa"
    target.write_bytes(b"existing\n")
    argv = ["strip", source] + ([target] if output else [])
    try:
        (status, out, err), spy = spied(monkeypatch, capsys, *argv)
    finally:
        source.chmod(0o644)
    assert status == 1 and out == ""
    assert "[Errno 13] Permission denied" in err, err
    assert spy.strips == 1
    assert target.read_bytes() == b"existing\n"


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

    (status, _, _), spy = spied(
        monkeypatch, capsys, "strip", source, target, before=reset
    )
    assert spy.strips == 1
    if status == 0:
        assert target.read_bytes() == b"".join(
            line for line in data.splitlines(True) if not line.startswith(b";~")
        )
    else:
        assert not target.exists()


def test_links_accepts_a_header_family_mismatch(tmp_path, monkeypatch, capsys):
    """FHP metadata on a GFA carrier: the engine's target verify applies the
    header-family rule (R17), which ``verify-links`` does not check (as the
    capability matrix's cross-carrier probes require)."""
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
    (code, out, _), spy = spied(monkeypatch, capsys, "verify-links", "proteins.gfa")
    assert code == 0 and spy.reports == 1
    assert out.splitlines()[0] == "no parent files recorded"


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
def test_integers_over_pythons_limit(
    metadata, tmp_path, monkeypatch, capsys, argv, value
):
    """R13 (Tools-Python#41): integers of any length are kept exactly, so a
    record holding one over Python's 4,300-digit conversion limit is read,
    validated and written."""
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

    (code, _, err), _ = spied(monkeypatch, capsys, *argv, before=before)
    assert code == 0, err


# ------------------------------- numbers Python would round to another value


@pytest.mark.parametrize(
    "argv",
    [
        ("verify", "t.fhr.fa"),
        ("verify", "--type", "fasta", "-"),
        ("verify-links", "t.fhr.fa"),
    ],
    ids=["verify", "verify-stdin", "verify-links"],
)
def test_a_number_that_only_rounds_to_an_integer_is_refused(
    metadata, tmp_path, monkeypatch, capsys, argv
):
    """``0.99999999999999999999`` is not an integer, though Python would read it
    as ``1.0``."""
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

    (code, _, err), _ = spied(monkeypatch, capsys, *argv, before=before)
    assert code == 1 and "$.vitalStats.L50" in err, err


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


@needs_int_limit
@pytest.mark.parametrize("value", ["decimal", "hex"])
@pytest.mark.parametrize("argv", HEADER_COMMANDS, ids=HEADER_COMMAND_IDS)
def test_a_lowered_integer_limit_is_not_applied(
    metadata, tmp_path, monkeypatch, capsys, argv, value
):
    """R13 (Tools-Python#41): the toolkit's readers and writers do not depend
    on the process's limit. Under a limit of 1,000, a 2,000-digit integer is
    read exactly."""
    number = "9" * 2000 if value == "decimal" else "0x" + "f" * 1700
    before = _header_files(
        tmp_path, monkeypatch, stamped(metadata, f"x-other: {number}")
    )
    with int_digits(1000):
        (code, _, err), _ = spied(monkeypatch, capsys, *argv, before=before)
    assert code == 0, err


@needs_int_limit
@pytest.mark.parametrize("argv", HEADER_COMMANDS, ids=HEADER_COMMAND_IDS)
def test_a_lifted_integer_limit_reads_long_integers(
    metadata, tmp_path, monkeypatch, capsys, argv
):
    """With no limit, a 5,000-digit integer is read."""
    before = _header_files(
        tmp_path, monkeypatch, stamped(metadata, "x-other: " + "9" * 5000)
    )
    with int_digits(0):
        (code, _, err), _ = spied(monkeypatch, capsys, *argv, before=before)
    assert code == 0, err


@needs_int_limit
def test_reading_with_the_limit_lifted_fills_the_record(metadata):
    """``fhr(...).input_fasta`` replaces the record with what it read."""
    with int_digits(0):
        record = fhr(genome="STALE")
        record.input_fasta(io.BytesIO(stamped(metadata, "x-other: " + "9" * 5000)))
    assert record.__dict__["x-other"] == 10**5000 - 1
    assert record.genome != "STALE"


def test_engine_header_report_by_pythons_old_limit_takes_the_python_path(tmp_path):
    """The engine reads GFF3 header reports by Python's default 4,300-digit
    limit, which the toolkit's reader no longer applies (R13): a report
    holding that limit's message takes the Python path (``integer-limit``),
    which reads the integer exactly."""
    from bioheaders import gff3

    source = (ROOT / "examples/fhgff3/annotation.fhgff3.gff3").read_bytes()
    marker = b"#~documentation"
    path = tmp_path / "a.gff3"
    path.write_bytes(
        source.replace(marker, b"#~x-big: " + b"9" * 5000 + b"\n" + marker)
    )
    report = gff3.header_report(str(path), None)
    assert report == gff3._header_report_python(str(path), None)
    assert report["yaml"]["ok"] is True


#: What an input that is gzip after decompression gives.
STILL_GZIP = "the data is still gzip-compressed; decompress it first"

#: Scalars that YAML allows and the toolkit refuses, and part of the message.
SCALARS = {
    "exponent": ("x-other: 1.0e-9223372036854775808", "number"),
    "negative-exponent": ("x-other: -1.0e-9223372036854775808", "number"),
    "surrogate": ('x-other: "\\ud800"', "write the character itself"),
    "surrogate-pair": ('x-other: "\\ud83d\\ude00"', "write the character itself"),
}


@pytest.mark.parametrize("case", sorted(SCALARS))
@pytest.mark.parametrize("argv", HEADER_COMMANDS, ids=HEADER_COMMAND_IDS)
def test_refused_scalars(metadata, tmp_path, monkeypatch, capsys, argv, case):
    """An exponent beyond 64 bits, and characters written as surrogate escapes."""
    line, message = SCALARS[case]
    data = with_header_line(build(metadata), line)
    before = _header_files(tmp_path, monkeypatch, data)
    (code, out, err), _ = spied(monkeypatch, capsys, *argv, before=before)
    assert (code, out) == (1, "") and message in err, err
    assert not (tmp_path / "out.yaml").exists()
    assert not (tmp_path / "out.fa").exists()


@pytest.mark.parametrize("nested", [True, False], ids=["gzip-gzip", "gzip"])
def test_verify_decompresses_once(metadata, tmp_path, monkeypatch, capsys, nested):
    """An input is decompressed once: a gzip member inside it is not read."""
    data = gzip.compress(build(metadata))
    if nested:
        data = gzip.compress(data)
    before = _header_files(tmp_path, monkeypatch, data)
    (code, out, err), _ = spied(
        monkeypatch, capsys, "verify", "--type", "fasta", "-", before=before
    )
    if nested:
        assert code == 1 and STILL_GZIP in err, err
    else:
        assert code in (0, None) and "Checksum verified." in out, (out, err)
    (path_code, _, path_err), _ = spied(
        monkeypatch, capsys, "verify", "--type", "fasta", "t.fhr.fa"
    )
    assert path_code == code
    if nested:
        assert "No ;~ FHR metadata header found" in path_err


def test_verify_refuses_a_first_line_with_the_gzip_magic(
    metadata, tmp_path, monkeypatch, capsys
):
    """A junk first line that starts with ``1f 8b``, inside gzip standard
    input."""
    data = gzip.compress(b"\x1f\x8b\n" + build(metadata))
    _header_files(tmp_path, monkeypatch, data)()
    code, out, err = run_cli(monkeypatch, capsys, "verify", "--type", "fasta", "-")
    assert (code, out) == (1, "") and STILL_GZIP in err, err


@pytest.mark.parametrize("inner", ["gzip", "magic-line", "none"])
def test_validate_stdin_decoded_to_the_magic_is_not_decoded_again(
    metadata, tmp_path, monkeypatch, capsys, inner
):
    """``validate -`` decompresses standard input once and reads only its
    header lines, so a junk ``1f 8b`` line is skipped and a gzip member is not
    decompressed."""
    data = build(metadata)
    if inner == "gzip":
        data = gzip.compress(data)
    elif inner == "magic-line":
        data = b"\x1f\x8b\n" + data
    before = _header_files(tmp_path, monkeypatch, gzip.compress(data))
    (code, out, err), _ = spied(
        monkeypatch, capsys, "validate", "--from", "fasta", "-", before=before
    )
    if inner == "gzip":
        assert code not in (0, None), (out, err)
    else:
        assert code in (0, None) and "metadata is valid." in out, (out, err)


@pytest.mark.parametrize("inner", ["magic-line", "none"])
def test_convert_header_block_decoded_to_the_magic(
    metadata, tmp_path, monkeypatch, capsys, inner
):
    """A header block that starts with the gzip magic once
    decompressed (here a junk ``1f 8b`` line, which is skipped) is not
    decompressed again: the engine gets the record, not the block."""
    data = build(metadata)
    if inner == "magic-line":
        data = b"\x1f\x8b\n" + data
    before = _header_files(tmp_path, monkeypatch, gzip.compress(data))
    (code, out, err), _ = spied(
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


@unless_root
def test_verify_unreadable_file(metadata, tmp_path, monkeypatch, capsys):
    """An unreadable file fails with the system's message."""
    _header_files(tmp_path, monkeypatch, build(metadata))
    (tmp_path / "t.fhr.fa").chmod(0)
    try:
        (code, out, err), _ = spied(monkeypatch, capsys, "verify", "t.fhr.fa")
    finally:
        (tmp_path / "t.fhr.fa").chmod(0o644)
    assert code == 1 and out == "" and "Permission denied" in err, err
