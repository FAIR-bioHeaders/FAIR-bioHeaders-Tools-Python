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
        self.references = []  # the engine's genomeReference result, or None
        real_strip, real_report = _engine.strip, cli._links_report

        def strip(*args, **kwargs):
            self.strips += 1
            return real_strip(*args, **kwargs)

        def report(args, data, parents, warnings, claims=None, reference=None):
            self.reports.append(claims is not None)
            self.references.append(reference)
            return real_report(args, data, parents, warnings, claims, reference)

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

    No natural divergence is known to construct: for framing-only strip, the
    engine and the Python reader agree on every input tried (late header
    lines, the 1 MiB header-bytes and 10,000 header-line limits, non-UTF-8
    and NUL bytes, bare ``;~`` lines, CR-only line ends, malformed YAML,
    duplicate keys, blank lines and comments inside the header block), and
    for the ``verify-links`` target on the decision-9 cases (ECMA-262
    ``pattern``, ``format: uri``), which the Python validator already
    follows. So the Python replay is stubbed to accept (``python_strip``
    does nothing) to exercise the trace."""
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
    assert spy.references[0] is not None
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


def test_genome_reference_unrepresentable_value():
    """A value that is not plain JSON is left to the Python path."""
    require_engine()
    assert _engine.genome_reference_result({1: "x"}, []) == (None, "unrepresentable")
    assert _engine.genome_reference_result({"seqcol_id": float("nan")}, []) == (
        None,
        "unrepresentable",
    )


def test_genome_reference_result_shape(metadata):
    """Matched genomes come back as their labels, as the Python path's."""
    require_engine()
    genome = _genome(metadata, seqcol_id=SEQCOL)
    reference = {"accession": "PBARC", "seqcol_id": SEQCOL}
    result, reason = _engine.genome_reference_result(
        reference, [("x.txt", b""), ("g.fa", genome)]
    )
    assert reason is None
    assert result == ("matched", "g.fa", ["g.fa"])


def test_links_legacy_fhr_json_parent_stays_on_the_python_path(
    metadata, family, monkeypatch, capsys, trace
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
    assert fallbacks(trace) == [("verify-links", "legacy-fhr-json")]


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


@pytest.mark.parametrize("over", [0, 1])
def test_links_over_the_buffer_limit_stay_on_the_python_path(
    family, over, monkeypatch, capsys, trace
):
    """The limit is on the total on-disk size: at the limit the engine runs,
    one byte over it the Python path does (and the fallback is traced)."""
    monkeypatch.chdir(family)
    total = sum(
        (family / name).stat().st_size for name in ("target.fhp.fa", "genome.fhr.fa")
    )
    monkeypatch.setattr(_engine, "LINKS_BUFFER_LIMIT", total - over)
    (_, _, _), spy = both(
        monkeypatch, capsys, "verify-links", "target.fhp.fa", "genome.fhr.fa"
    )
    assert spy.reports == [not over]
    assert fallbacks(trace) == ([("verify-links", "size-limit")] if over else [])


def test_links_buffer_limit_default_and_override(monkeypatch):
    """256 MiB by default (the engine's peak memory is about four times its
    inputs); ``BIOHEADERS_ENGINE_LINKS_LIMIT`` overrides it in bytes."""
    name = "BIOHEADERS_ENGINE_LINKS_LIMIT"
    if name not in os.environ:  # read at import
        assert _engine.LINKS_BUFFER_LIMIT == 256 * 2**20
    monkeypatch.delenv(name, raising=False)
    assert _engine._environment_bytes(name, 256 * 2**20) == 256 * 2**20
    monkeypatch.setenv(name, " 1048576 ")
    assert _engine._environment_bytes(name, 256 * 2**20) == 2**20
    monkeypatch.setenv(name, "1G")
    with pytest.raises(ValueError, match="BIOHEADERS_ENGINE_LINKS_LIMIT must be"):
        _engine._environment_bytes(name, 256 * 2**20)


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
