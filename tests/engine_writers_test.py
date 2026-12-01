# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""``combine``, ``convert`` and ``metadata --stats-from`` through the opt-in
Rust engine (Project 14, FAIR-bioHeaders-Tools#214 W2 slice D,
specs/007-engine-writers).

Every case runs the same command in both backends, in a fresh subprocess
each (``BIOHEADERS_ENGINE=python`` and ``=rust``), and requires the same
stdout, stderr, exit status and output files. In engine mode the trace shows
which path ran: an ``engine`` call record from the test hook, or a
``fallback`` event with its reason. Engine-mode cases skip with NOT_RUN
without the engine (``FHR_REQUIRE_ENGINE=1`` makes that a failure)."""

import gzip
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from engine_backend_test import require_engine

from bioheaders import _engine
from bioheaders.cli import combine as combine_bytes

import bioheaders

ROOT = Path(__file__).resolve().parents[1]
BIN = Path(sys.executable).parent
FASTA = b">ctg\r\nACGT\r\n; comment\n>two\nGGNNCC\n"
GFA = b"H\tVN:Z:1.0\nS\tctg\tACGT\r\n"
GFF3 = b"##gff-version 3\nctg\t.\tgene\t1\t4\t.\t+\t.\tID=g1\n"

# A tiny probe, run in each child before the CLI, that records which engine
# writer hooks were called (the trace file names the calls).
PROBE = """
import json, os, sys
from bioheaders import _engine
log = os.environ["ENGINE_CALLS"]
for name in ("combine", "convert", "vital_stats"):
    real = getattr(_engine, name)
    def hook(*args, _real=real, _name=name, **kwargs):
        with open(log, "a") as stream:
            stream.write(_name + "\\n")
        return _real(*args, **kwargs)
    setattr(_engine, name, hook)
from bioheaders.cli import main
sys.argv = ["bioheaders"] + sys.argv[1:]
sys.exit(main())
"""


class Run:
    def __init__(self, process, files, calls, trace):
        self.status = process.returncode
        self.stdout = process.stdout
        self.stderr = process.stderr
        self.files = files
        self.calls = calls
        self.trace = trace

    def observable(self):
        return (self.status, self.stdout, self.stderr, self.files)


def snapshot(directory):
    """Every file under ``directory`` with its bytes and permission bits."""
    files = {}
    for path in sorted(Path(directory).rglob("*")):
        if path.is_file() and not path.is_symlink():
            files[str(path.relative_to(directory))] = (
                path.read_bytes(),
                path.stat().st_mode & 0o777,
            )
    return files


def run(mode, work, argv, stdin=b"", env=None):
    """Run ``bioheaders ARGV`` in ``mode`` with ``work`` as the directory;
    return a ``Run`` with the files ``work`` holds afterwards."""
    calls = work.parent / f"{work.name}-{mode}-calls.txt"
    trace = work.parent / f"{work.name}-{mode}-trace.jsonl"
    for path in (calls, trace):
        path.unlink(missing_ok=True)
    environment = {
        "PATH": os.environ.get("PATH", ""),
        "BIOHEADERS_ENGINE": mode,
        "BIOHEADERS_ENGINE_TRACE": str(trace),
        "ENGINE_CALLS": str(calls),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    environment.update(env or {})
    process = subprocess.run(
        [sys.executable, "-c", PROBE, *map(str, argv)],
        cwd=work,
        input=stdin,
        capture_output=True,
        env=environment,
    )
    calls_made = calls.read_text().split() if calls.exists() else []
    events = (
        [json.loads(line) for line in trace.read_text().splitlines()]
        if trace.exists()
        else []
    )
    return Run(process, snapshot(work), calls_made, events)


def both(tmp_path, setup, argv, stdin=b"", env=None):
    """Run ARGV in both backends, each in a fresh copy of the files ``setup``
    writes; require identical observable results; return the engine run."""
    require_engine()
    results = {}
    for mode in ("python", "rust"):
        work = tmp_path / mode
        if work.exists():
            shutil.rmtree(work)
        work.mkdir()
        setup(work)
        results[mode] = run(mode, work, argv, stdin, env)
    python, rust = results["python"], results["rust"]
    assert rust.observable() == python.observable(), (
        rust.stderr,
        python.stderr,
    )
    assert python.calls == [] and python.trace == []
    return rust


def fallbacks(result):
    return [
        (e["command"], e["reason"]) for e in result.trace if e["event"] == "fallback"
    ]


def divergences(result):
    return [e for e in result.trace if e["event"] != "fallback"]


@pytest.fixture(scope="module")
def record():
    return json.loads((ROOT / "examples/example.fhr.json").read_text())


def files(**contents):
    """A setup writing NAME=bytes files (``__`` in a name for ``.``)."""

    def setup(work):
        for name, data in contents.items():
            (work / name.replace("__", ".")).write_bytes(data)

    return setup


def yaml_of(record):
    return bioheaders.fhr(**record).output_yaml().encode("utf-8")


def gff3_record(record):
    """An FHGFF3 record from the toolkit's examples."""
    return (ROOT / "examples/r4-current/fhgff3/annotation.fhgff3.yaml").read_bytes()


# ------------------------------------------------------------------ combine


@pytest.mark.parametrize(
    "kind,body,suffix", [("fasta", FASTA, "fa"), ("gfa", GFA, "gfa")]
)
@pytest.mark.parametrize("meta", ["meta.yaml", "meta.json"])
def test_combine_outputs_match(tmp_path, record, kind, body, suffix, meta):
    data = (
        yaml_of(record)
        if meta.endswith("yaml")
        else json.dumps(record, indent=2).encode()
    )
    setup = files(**{meta.replace(".", "__"): data, f"seq__{suffix}": body})
    result = both(
        tmp_path,
        setup,
        ["combine", "--type", kind, meta, f"seq.{suffix}", "-o", f"out.{suffix}"],
    )
    assert result.status == 0 and result.calls == ["combine"]
    assert fallbacks(result) == [] == divergences(result)
    assert f"out.{suffix}" in result.files


def test_combine_gff3_keeps_the_version_line(tmp_path):
    meta = gff3_record(None)
    result = both(
        tmp_path,
        files(meta__yaml=meta, seq__gff3=GFF3),
        ["combine", "--type", "gff3", "meta.yaml", "seq.gff3", "-o", "out.gff3"],
    )
    assert result.status == 0 and result.calls == ["combine"]
    assert result.files["out.gff3"][0].startswith(b"##gff-version 3\n#~")


@pytest.mark.parametrize("argv", [["-o", "-"], []])
def test_combine_stdout_and_default_name(tmp_path, record, argv):
    result = both(
        tmp_path,
        files(meta__yaml=yaml_of(record), seq__fa=FASTA),
        ["combine", "--type", "fasta", "meta.yaml", "seq.fa", *argv],
    )
    assert result.status == 0 and result.calls == ["combine"]
    if argv:
        assert result.stdout.endswith(FASTA.replace(b"\r\n", b"\r\n"))
    else:
        assert "seq.fhr.fasta" in result.files


def test_combine_gzip_sequence_and_restamp(tmp_path, record):
    stamped = combine_bytes(bioheaders.fhr(**record), FASTA, "fasta")
    setup = files(seq__fa__gz=gzip.compress(FASTA), old__fhr__fa=stamped)
    result = both(
        tmp_path,
        setup,
        ["combine", "--type", "fasta", "old.fhr.fa", "seq.fa.gz", "-o", "o.fa"],
    )
    assert result.status == 0 and result.calls == ["combine"]
    assert result.files["o.fa"][0] == stamped
    restamp = both(
        tmp_path,
        setup,
        ["combine", "--type", "fasta", "old.fhr.fa", "old.fhr.fa", "-o", "r.fa"],
    )
    assert restamp.calls == ["combine"] and restamp.files["r.fa"][0] == stamped


def test_combine_replaces_an_existing_output_keeping_its_mode(tmp_path, record):
    def setup(work):
        files(meta__yaml=yaml_of(record), seq__fa=FASTA)(work)
        (work / "out.fa").write_bytes(b"old\n")
        (work / "out.fa").chmod(0o640)

    result = both(
        tmp_path,
        setup,
        ["combine", "--type", "fasta", "meta.yaml", "seq.fa", "-o", "out.fa"],
    )
    assert result.calls == ["combine"]
    assert result.files["out.fa"][1] == 0o640


@pytest.mark.parametrize(
    "argv,reason",
    [
        (["meta.yaml", "seq.fa", "-o", "out.fa.gz"], "bgzf-output"),
        (["meta.yaml", "seq.fa", "-o", "out.fa.bgz"], "bgzf-output"),
        (["meta.jsonld", "seq.fa", "-o", "out.fa"], "form"),
        (["meta.yaml", "-", "-o", "out.fa"], "stdin"),
    ],
)
def test_combine_fallbacks(tmp_path, record, argv, reason):
    from bioheaders import jsonld

    setup = files(
        meta__yaml=yaml_of(record),
        meta__jsonld=json.dumps(jsonld.to_jsonld(record)).encode(),
        seq__fa=FASTA,
    )
    result = both(tmp_path, setup, ["combine", "--type", "fasta", *argv], stdin=FASTA)
    assert result.status == 0, result.stderr
    assert result.calls == []
    assert fallbacks(result) == [("combine", reason)]


@pytest.mark.parametrize(
    "sequence,expected",
    [
        (FASTA + b";~genome: late\n", b"FHR header line after sequence data"),
        (b"\xef\xbb\xbf" + FASTA, b""),
    ],
)
def test_combine_rejections_keep_the_python_message(
    tmp_path, record, sequence, expected
):
    def setup(work):
        files(meta__yaml=yaml_of(record), seq__fa=sequence)(work)
        (work / "out.fa").write_bytes(b"existing\n")

    result = both(
        tmp_path,
        setup,
        ["combine", "--type", "fasta", "meta.yaml", "seq.fa", "-o", "out.fa"],
    )
    assert result.status == 1 and expected in result.stderr
    assert result.calls == ["combine"]
    assert result.files["out.fa"][0] == b"existing\n"
    assert divergences(result) == []


def test_combine_invalid_record_after_stamping(tmp_path, record):
    """The stamped record fails validation (a bad taxon URI): same message,
    no output, no divergence."""
    bad = dict(record, taxon={"name": "x", "uri": "not a uri"})
    result = both(
        tmp_path,
        files(meta__json=json.dumps(bad).encode(), seq__fa=FASTA),
        ["combine", "--type", "fasta", "meta.json", "seq.fa", "-o", "out.fa"],
    )
    assert result.status == 1 and "out.fa" not in result.files
    assert divergences(result) == []


def test_combine_required_value_warnings_in_order(tmp_path, record):
    """Empty required values warn after the header is stamped, before the
    output: same stderr in both modes."""
    sparse = dict(record, genome="")
    result = both(
        tmp_path,
        files(meta__json=json.dumps(sparse).encode(), seq__fa=FASTA),
        ["combine", "--type", "fasta", "meta.json", "seq.fa", "-o", "-"],
    )
    assert result.status == 0 and b"warning: required value" in result.stderr
    assert result.calls == ["combine"]


@pytest.mark.parametrize("output", ["seq.fa", "meta.yaml", "./seq.fa"])
def test_combine_output_must_differ(tmp_path, record, output):
    result = both(
        tmp_path,
        files(meta__yaml=yaml_of(record), seq__fa=FASTA),
        ["combine", "--type", "fasta", "meta.yaml", "seq.fa", "-o", output],
    )
    assert result.status == 1 and b"Output must differ" in result.stderr


def test_combine_family_mismatch(tmp_path, record):
    result = both(
        tmp_path,
        files(meta__yaml=yaml_of(record), seq__gff3=GFF3),
        ["combine", "--type", "gff3", "meta.yaml", "seq.gff3", "-o", "out.gff3"],
    )
    assert result.status == 1 and b"incompatible with GFF3" in result.stderr


# ------------------------------------------------------------------ convert


PAIRS = [
    ("meta.yaml", "out.json"),
    ("meta.json", "out.yaml"),
    ("meta.json", "out.fa"),
    ("meta.yaml", "out.gfa"),
    ("in.fhr.fa", "out.yml"),
    ("in.fhr.fa", "out.gfa"),
]


@pytest.mark.parametrize("source,target", PAIRS)
def test_convert_outputs_match(tmp_path, record, source, target):
    setup = files(
        meta__yaml=yaml_of(record),
        meta__json=json.dumps(record).encode(),
        in__fhr__fa=combine_bytes(bioheaders.fhr(**record), FASTA, "fasta"),
    )
    result = both(tmp_path, setup, ["convert", source, target])
    assert result.status == 0 and result.calls == ["convert"]
    assert target in result.files and fallbacks(result) == []


def test_convert_gff3_and_stdout(tmp_path):
    meta = gff3_record(None)
    result = both(
        tmp_path, files(meta__yaml=meta), ["convert", "meta.yaml", "out.gff3"]
    )
    assert result.calls == ["convert"]
    assert result.files["out.gff3"][0].startswith(b"##gff-version 3\n")
    result = both(
        tmp_path, files(meta__yaml=meta), ["convert", "meta.yaml", "-", "--to", "json"]
    )
    assert result.status == 0 and result.calls == ["convert"]
    assert result.stdout.startswith(b"{")


@pytest.mark.parametrize(
    "argv,reason,env",
    [
        (["meta.yaml", "out.jsonld"], "form", None),
        (["meta.yaml", "out.yaml.gz"], "bgzf-output", None),
        (["-", "out.json", "--from", "yaml"], "stdin", None),
        (
            ["meta.yaml", "out.json"],
            "size-limit",
            {"BIOHEADERS_ENGINE_CONVERT_LIMIT": "10"},
        ),
    ],
)
def test_convert_fallbacks(tmp_path, record, argv, reason, env):
    result = both(
        tmp_path,
        files(meta__yaml=yaml_of(record)),
        ["convert", *argv],
        stdin=yaml_of(record),
        env=env,
    )
    assert result.status == 0, result.stderr
    assert result.calls == [] and fallbacks(result) == [("convert", reason)]


@pytest.mark.parametrize(
    "data,target,expected",
    [
        (b"a: [\n", "out.json", b"YAML"),
        (None, "out.gff3", b"incompatible with GFF3"),
    ],
)
def test_convert_rejections_match(tmp_path, record, data, target, expected):
    result = both(
        tmp_path,
        files(meta__yaml=data if data is not None else yaml_of(record)),
        ["convert", "meta.yaml", target],
    )
    assert result.status == 1 and target not in result.files
    assert divergences(result) == []


# ------------------------------------------------------------------ --stats-from


METADATA = [
    "metadata",
    "--genome",
    "Taeniopygia guttata",
    "--taxon-name",
    "Taeniopygia guttata",
    "--taxon-id",
    "59729",
    "--version",
    "1",
    "--metadata-author",
    "Adam Wright <https://orcid.org/0000-0002-5719-4024>",
    "--assembly-author",
    "David Molik <https://orcid.org/0000-0003-3192-6538>",
    "--date-created",
    "2024-01-02",
    "--masking",
    "not-masked",
]


@pytest.mark.parametrize(
    "name,data",
    [
        ("g.fa", FASTA + b">empty\n"),
        ("g.fa.gz", gzip.compress(FASTA)),
        ("allnn.fa", b">a\nNNNN\n"),
    ],
)
def test_stats_from_matches(tmp_path, name, data):
    result = both(
        tmp_path,
        files(**{name.replace(".", "__"): data}),
        [*METADATA, "--stats-from", name, "-o", "m.yaml"],
    )
    assert result.status == 0, result.stderr
    assert result.calls == ["vital_stats"] and "m.yaml" in result.files


@pytest.mark.parametrize(
    "data",
    [b"", b"ACGT\n", b">a\nACGTX\n", b">a\nAC\n;~genome: late\n", b">a\n\n"],
)
def test_stats_from_errors_match(tmp_path, data):
    result = both(
        tmp_path, files(g__fa=data), [*METADATA, "--stats-from", "g.fa", "-o", "m.yaml"]
    )
    assert result.status == 1 and b"" != result.stderr
    assert "m.yaml" not in result.files
    assert result.calls == ["vital_stats"] and divergences(result) == []


def test_stats_from_stdin_falls_back(tmp_path):
    result = both(
        tmp_path, files(), [*METADATA, "--stats-from", "-", "-o", "m.yaml"], stdin=FASTA
    )
    assert result.status == 0 and result.calls == []
    assert fallbacks(result) == [("metadata", "stdin")]


# ------------------------------------------------------------------ hooks


def test_engine_limit_falls_back_to_the_python_writer(tmp_path, record, monkeypatch):
    """An engine limit the Python path does not have (here a lowered
    in-memory decompression bound) takes the Python writer, traced."""
    require_engine()
    path = tmp_path / "meta.yaml.gz"
    path.write_bytes(gzip.compress(yaml_of(record) * 1))
    trace = tmp_path / "trace.jsonl"
    monkeypatch.setenv("BIOHEADERS_ENGINE_TRACE", str(trace))

    class Limited:
        def convert(self, data, **kwargs):
            from types import SimpleNamespace

            return SimpleNamespace(
                written=False,
                diagnostic=SimpleNamespace(
                    code="LIMIT.in-memory-decompressed-bytes",
                    rule=None,
                    message="limit",
                    layer="framing",
                ),
            )

    monkeypatch.setattr(_engine, "_native_engine", lambda: Limited())
    text = _engine.convert(path, "yaml", "json", lambda: "python text")
    assert text == "python text"
    assert [json.loads(line) for line in trace.read_text().splitlines()] == [
        {"event": "fallback", "command": "convert", "reason": "engine-limit"}
    ]


def test_divergence_raises_the_engine_message(tmp_path, monkeypatch):
    """Where the Python path accepts what the engine rejects (no natural case
    is known: the W2 parity manifests have none), the engine's message
    stands and a ``python-accepted`` event is traced."""
    require_engine()
    trace = tmp_path / "trace.jsonl"
    monkeypatch.setenv("BIOHEADERS_ENGINE_TRACE", str(trace))
    path = tmp_path / "g.fa"
    path.write_bytes(FASTA)

    class Rejecting:
        def vital_stats(self, source):
            from types import SimpleNamespace

            return SimpleNamespace(
                status="no-stats", message="engine says no", diagnostic=None
            )

    monkeypatch.setattr(_engine, "_native_engine", lambda: Rejecting())
    with pytest.raises(ValueError, match="--stats-from: engine says no"):
        _engine.vital_stats(path, lambda: ({}, []))
    (event,) = [json.loads(line) for line in trace.read_text().splitlines()]
    assert event["event"] == "python-accepted"
