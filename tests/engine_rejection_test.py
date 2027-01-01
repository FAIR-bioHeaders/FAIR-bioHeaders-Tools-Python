"""An engine rejection is final: its error is raised, with a readable message,
and the Python reader does not run."""

import gzip
import json
import os
import pickle
import subprocess
import sys
import threading
from pathlib import Path

import pytest
import yaml
from engine_commands_test import run_cli
from jsonschema.exceptions import ValidationError
from migrate_test import RECORD, write_file

import bioheaders
from bioheaders import _engine, cli

ROOT = Path(__file__).resolve().parents[1]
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


@pytest.mark.parametrize("genome", [r'"a\ud800"', r'"a\ud83d\ude00"'])
def test_combine_reads_surrogates_from_a_pipe_as_from_a_file(
    monkeypatch, tmp_path, genome
):
    """A lone surrogate does not fit the JSON that a piped record is sent as."""
    monkeypatch.chdir(tmp_path)
    record = "\n".join(
        f"genome: {genome}" if line.startswith("genome:") else line
        for line in (ROOT / "examples/example.fhr.yaml").read_text().splitlines()
    )
    (tmp_path / "x.fhr.yaml").write_text(record)
    (tmp_path / "s.fa").write_text(">a\nACGT\n")
    cli_path = [sys.executable, "-c", "from bioheaders.cli import main; main()"]
    os.mkfifo("pipe.fhr.yaml")
    outputs = []
    for source in ("x.fhr.yaml", "pipe.fhr.yaml"):
        run = [*cli_path, "combine", source, "s.fa", "-o", "-"]
        process = subprocess.Popen(run, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if source.startswith("pipe"):
            (tmp_path / source).write_text(record)
        out, err = process.communicate(timeout=60)
        assert process.returncode == 0, err
        outputs.append(out)
    assert outputs[0] == outputs[1] and b";~genome: " in outputs[0]


def test_library_error_classes(monkeypatch):
    monkeypatch.setattr(_engine, "_backend", "rust")
    with pytest.raises(json.JSONDecodeError) as error:
        bioheaders.fhr().input_json('{"a": 1,\n "b": }')
    assert (error.value.lineno, error.value.colno) == (2, 7)
    assert str(pickle.loads(pickle.dumps(error.value))) == str(error.value)
    with pytest.raises(yaml.YAMLError) as error:
        bioheaders.fhr().input_yaml("a: [")
    copy = pickle.loads(pickle.dumps(error.value))
    assert isinstance(copy, type(error.value)) and str(copy) == str(error.value)


@pytest.mark.parametrize("source", ["file", "-"])
def test_verify_links_names_a_damaged_gzip_input(tmp_path, source):
    path = tmp_path / "x.fa.gz"
    path.write_bytes(gzip.compress(b";~a: 1\n>x\nACGT\n")[:20])
    name = "-" if source == "-" else str(path)
    with path.open("rb") as stdin:
        result = subprocess.run(
            [sys.executable, "-c", "from bioheaders.cli import main; main()"]
            + ["verify-links", "--type", "fasta", name],
            stdin=stdin,
            capture_output=True,
            text=True,
        )
    shown = "<stdin>" if source == "-" else name
    assert result.stderr.startswith(f"FHR: Invalid gzip input {shown}: ")


def test_strip_streams_standard_input():
    """The output starts before the input ends."""
    process = subprocess.Popen(
        [sys.executable, "-c", "from bioheaders.cli import main; main()"]
        + ["strip", "--type", "fasta", "-"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    started = threading.Event()

    def feed():
        process.stdin.write(b";~a: 1\n>x\n" + b"ACGT\n" * 2**20)
        process.stdin.flush()
        streamed.append(started.wait(20))  # the input is still open
        process.stdin.close()

    streamed = []
    feeder = threading.Thread(target=feed)
    feeder.start()
    assert process.stdout.read(3) == b">x\n"
    started.set()
    rest = process.stdout.read()
    feeder.join()
    assert process.wait(timeout=60) == 0 and len(rest) == 5 * 2**20
    assert streamed == [True]


@pytest.mark.parametrize("engine", ["rust", "python"])
def test_verify_links_names_a_genome_with_a_text_accession(
    monkeypatch, capsys, tmp_path, engine
):
    """A parent's header is not validated, so its accessionID may be a string."""
    record = json.loads(
        (ROOT / "examples/r4-current/fhgff3/minimal-reference.fhgff3.json").read_text()
    )
    seqcol = record["genomeReference"]["seqcol_id"]
    (tmp_path / "a.json").write_text(json.dumps(record))
    (tmp_path / "a.gff3").write_text(
        "##gff-version 3\nx\ts\tgene\t1\t4\t.\t+\t.\tID=g\n"
    )
    genome = tmp_path / "g.fa"
    genome.write_text(
        ";~schema: https://raw.githubusercontent.com/FAIR-bioHeaders/"
        "FAIR-bioHeaders-Specification/main/fhr.json\n;~schemaVersion: 2.1\n"
        f";~accessionID: GCA_1\n;~seqcol_id: {seqcol}\n"
        f";~checksum: {'A' * 43}=\n>x\nACGT\n"
    )
    target = tmp_path / "t.gff3"
    metadata, body = tmp_path / "a.json", tmp_path / "a.gff3"
    code, _, err = run_cli(
        monkeypatch, capsys, engine, "combine", metadata, body, "-o", target
    )
    assert code in (0, None), err
    code, _, err = run_cli(monkeypatch, capsys, engine, "verify-links", target, genome)
    assert code == 1
    assert f"{genome}: accessionID must be an object" in err
