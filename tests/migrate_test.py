"""``bioheaders migrate`` (FAIR-bioHeaders-Tools specs/020 contracts/migrate.md,
M13.3): options, files, ledger, report and exit codes around the engine."""

import base64
import gzip
import hashlib
import io
import json
import os
import subprocess
import sys
import time

import pytest
from engine_commands_test import run_cli

import bioheaders
from bioheaders import cli, migrate

RAW_MAIN = (
    "https://raw.githubusercontent.com/FAIR-bioHeaders/FHR-Specification/main/fhr.json"
)
RECORD = {
    "schema": RAW_MAIN,
    "schemaVersion": "2.1",
    "genome": "Synthetic genome",
    "taxon": {
        "name": "Homo sapiens",
        "uri": "https://identifiers.org/taxonomy:9606",
    },
    "version": "1.0.0",
    "metadataAuthor": [{"name": "A. Person"}],
    "assemblyAuthor": [{"name": "A. Person"}],
    "dateCreated": "2026-12-20",
    "masking": "not-masked",
}
PAYLOAD = b">Contig1\nACGT\n" * 3


@pytest.fixture
def run(monkeypatch, capsys, tmp_path):
    monkeypatch.chdir(tmp_path)

    def call(*argv, mode="rust"):
        return run_cli(monkeypatch, capsys, mode, "migrate", *argv)

    return call


def stdin(monkeypatch, data):
    stream = io.TextIOWrapper(io.BytesIO(data))
    monkeypatch.setattr(sys, "stdin", stream)


def write_file(path, payload=PAYLOAD, **changes):
    """An FHR 2.1 FASTA whose checksum verifies; None removes a field."""
    record = {k: v for k, v in {**RECORD, **changes}.items() if v is not None}
    lines = b"".join(
        f";~{key}: {json.dumps(value)}\n".encode() for key, value in record.items()
    )
    digest = hashlib.new("sha512_256", lines + payload).digest()
    checksum = base64.b64encode(digest).decode()
    path.write_bytes(lines + f";~checksum: {checksum}\n".encode() + payload)
    return path


def body(data):
    return b"".join(x for x in data.splitlines(True) if not x.startswith(b";~"))


@pytest.fixture
def old(tmp_path):
    return write_file(tmp_path / "old.fa")


def test_migrates_to_a_new_file_that_verifies(run, old, tmp_path):
    before = old.read_bytes()
    status, out, err = run("old.fa", "-o", "new.fa", "--report", "r.json")
    assert (status, out) == (0, "")
    assert "FHR: migrated FHR 2.1 -> 3.0: wrote new.fa" in err
    assert "schemaVersion  /schemaVersion  2.1 -> 3.0" in err
    assert old.read_bytes() == before
    new = (tmp_path / "new.fa").read_bytes()
    assert body(new) == PAYLOAD
    assert b"v1.0.0" in new
    report = json.loads((tmp_path / "r.json").read_text())
    assert report["status"] == "migrated"
    assert report["ledger_entry"]["file"] == "old.fa"
    assert sorted(os.listdir(tmp_path)) == ["new.fa", "old.fa", "r.json"]


def test_the_migrated_file_passes_verify(run, old, monkeypatch, capsys):
    assert run("old.fa", "-o", "new.fa")[0] == 0
    for mode in bioheaders._engine.BACKENDS:
        status, out, err = run_cli(monkeypatch, capsys, mode, "verify", "new.fa")
        assert (status, err) == (0, ""), out


def test_the_python_backend_migrates_with_the_engine_too(run, old, tmp_path):
    first = run("old.fa", "-o", "new.fa", mode="python")
    data = (tmp_path / "new.fa").read_bytes()
    assert first == run("old.fa", "-o", "new.fa")
    assert (tmp_path / "new.fa").read_bytes() == data


def test_stdout_gets_the_file_and_stderr_the_report(run, old, tmp_path):
    status, out, err = run("old.fa")
    assert status == 0
    assert json.loads(err)["status"] == "migrated"
    run("old.fa", "-o", "new.fa")
    assert out.encode() == (tmp_path / "new.fa").read_bytes()
    status, again, err = run("old.fa", "-o", "-", "--report", "r.json")
    assert (status, again) == (0, out)
    assert err.startswith("FHR: migrated")


@pytest.mark.parametrize("name", ["new.fa.gz", "new.fa.bgz"])
def test_compressed_names_are_written_as_bgzf(run, old, tmp_path, name):
    run("old.fa", "-o", "new.fa")
    assert run("old.fa", "-o", name)[0] == 0
    data = (tmp_path / name).read_bytes()
    assert data.endswith(cli.BGZF_EOF)
    assert gzip.decompress(data) == (tmp_path / "new.fa").read_bytes()
    assert sorted(os.listdir(tmp_path)) == sorted(["new.fa", name, "old.fa"])


@pytest.mark.parametrize("report", [(), ("--report", "r.json")])
def test_standard_input(run, old, tmp_path, monkeypatch, report):
    stdin(monkeypatch, old.read_bytes())
    status, _, err = run("-", "-o", "new.fa", "--ledger", "l.json", *report)
    assert status == 0, err
    assert body((tmp_path / "new.fa").read_bytes()) == PAYLOAD
    entry = json.loads((tmp_path / "l.json").read_text())["entries"][0]
    assert entry["file"] is None
    assert (tmp_path / "r.json").exists() == bool(report)


@pytest.mark.skipif(os.name == "nt", reason="POSIX pipes")
def test_a_pipe_and_a_redirected_input(old, tmp_path):
    code = "import sys; from bioheaders.cli import main; sys.exit(main())"
    command = [sys.executable, "-c", code, "migrate"]
    data = old.read_bytes()
    piped = subprocess.run(
        [*command, "/dev/stdin", "-o", "new.fa"], input=data, cwd=tmp_path
    )
    assert piped.returncode == 0
    for name in ("-", "/dev/stdin"):
        for option in ("-o", "--report", "--ledger"):
            with old.open("rb") as source:
                result = subprocess.run(
                    [*command, name, "--check", option, "old.fa"],
                    stdin=source,
                    cwd=tmp_path,
                    capture_output=True,
                )
            assert result.returncode == 2, (name, option, result.stderr)
            assert json.loads(result.stderr)["error"]["code"] == "same-file"
            assert old.read_bytes() == data


def test_check_writes_nothing_and_predicts_the_entry(run, old, tmp_path):
    status, out, err = run("old.fa", "--check", "--ledger", "l.json", "-o", "new.fa")
    assert status == 0
    assert "would migrate FHR 2.1 -> 3.0: nothing was written (--check)" in err
    assert os.listdir(tmp_path) == ["old.fa"]
    run("old.fa", "--ledger", "l.json", "-o", "new.fa")
    entries = json.loads((tmp_path / "l.json").read_text())["entries"]
    assert entries == [json.loads(out)["ledger_entry"]]


@pytest.mark.parametrize("source", ["new.fa", "new.fa.gz", "plain.gz"])
@pytest.mark.parametrize("target", ["copy.fa", "copy.fa.gz", None])
def test_an_already_current_file_is_copied(run, old, tmp_path, source, target):
    run("old.fa", "-o", "new.fa")
    run("old.fa", "-o", "new.fa.gz")
    data = (tmp_path / "new.fa").read_bytes()
    (tmp_path / "plain.gz").write_bytes(gzip.compress(data))
    status, out, err = run(source, *(("-o", target) if target else ()))
    assert status == 0
    if target is None:
        assert out.encode() == data
        assert json.loads(err)["status"] == "unchanged"
        return
    assert "unchanged, already current: wrote " + target in err
    copy = (tmp_path / target).read_bytes()
    if target.endswith(".gz"):
        assert copy.endswith(cli.BGZF_EOF)
        copy = gzip.decompress(copy)
    assert copy == data


def test_needs_input_then_the_suggested_options(run, tmp_path):
    write_file(tmp_path / "in.fa", taxon={"name": "Homo sapiens"}, metadataAuthor=[])
    status, out, err = run("in.fa", "-o", "out.fa")
    assert (status, out) == (3, "")
    lines = err.splitlines()
    assert lines[0] == "FHR: needs input (2): nothing was written"
    assert lines[1].split()[:3] == [
        "/metadataAuthor",
        "empty-author-list",
        "--set-json",
    ]
    assert lines[2].split()[:3] == ["/taxon/uri", "taxon-uri-missing", "--set"]
    assert not (tmp_path / "out.fa").exists()
    status, _, err = run(
        "in.fa",
        "-o",
        "out.fa",
        "--set-json",
        '/metadataAuthor/-={"name":"Genome Centre"}',
        "--set",
        "/taxon/uri=https://identifiers.org/taxonomy:9606",
    )
    assert status == 0, err
    # Appending again is never a no-op, so a second run is refused (M3.3).
    status, _, err = run(
        "out.fa", "-o", "3.fa", "--set-json", '/metadataAuthor/-={"name":"X"}'
    )
    assert status == 2
    assert json.loads(err)["error"]["code"] == "already-current"


def test_edits_and_patch_reach_the_record(run, tmp_path, monkeypatch):
    write_file(tmp_path / "in.fa", genomeSynonym=["a", "b", "c"])
    (tmp_path / "p.json").write_text(
        '[{"op": "test", "path": "/version", "value": "1.0.0"},'
        ' {"op": "replace", "path": "/version", "value": "2.0.0"}]'
    )
    edits = (
        "--remove",
        "/genomeSynonym/0",
        "--set",
        "/genome=a=b",
        "--remove",
        "/genomeSynonym/2",
    )
    assert run("in.fa", "-o", "out.fa", "--patch", "p.json", *edits)[0] == 0
    stdin(monkeypatch, (tmp_path / "p.json").read_bytes())
    assert run("in.fa", "-o", "2.fa", "--patch", "-", *edits)[0] == 0
    assert (tmp_path / "2.fa").read_bytes() == (tmp_path / "out.fa").read_bytes()
    data = bioheaders.fhr()
    data.input_fasta((tmp_path / "out.fa").read_text())
    assert (data.version, data.genome, data.genomeSynonym) == ("2.0.0", "a=b", ["b"])


@pytest.mark.parametrize(
    "options, code",
    [
        (["--set", "/genome"], "bad-options"),
        (["--set-json", "/genome=nope"], "bad-options"),
        (["--set-json", "/genome=NaN"], "bad-options"),
        (["--set-json", '/genome="x", "op": "remove"'], "bad-options"),
        (["--set-json", "/genome=" + "[" * 100_000], "bad-options"),
        (["--set", "/genome=a", "--remove", "/genome"], "bad-options"),
        (["--set", "/checksum=a"], "reserved-pointer"),
        (["--remove", "/nothing"], "pointer-not-found"),
        (["--raise-limits", "header_bytes"], "bad-options"),
        (["--raise-limits", "header_bytes=-1"], "bad-options"),
        (["--raise-limits", "nope=1"], "bad-options"),
        (["--raise-limits", "header_bytes=" + "9" * 30], "bad-options"),
        (["--raise-limits", "header_bytes=" + "9" * 5000], "bad-options"),
        (["--ledger", "-"], "bad-options"),
        (["--ledger", "bad.json"], "bad-ledger"),
        (["--ledger", "latin.json"], "bad-ledger"),
        (["--ledger", "later.json"], "bad-ledger"),
        (["--ledger", "l.json", "--ledger", "l.json"], "same-file"),
        (["--ledger", "old.fa"], "same-file"),
        (["--patch", "old.fa"], "same-file"),
    ],
)
def test_usage_errors_write_nothing(run, old, tmp_path, options, code):
    (tmp_path / "bad.json").write_text("[]")
    (tmp_path / "latin.json").write_bytes(b"\xe9")
    # Readable, but not by an engine that may rewrite it (M8).
    (tmp_path / "later.json").write_text('{"ledger_version": "1.7", "entries": []}')
    (tmp_path / "r.json").write_text("earlier")
    before = {path: path.read_bytes() for path in tmp_path.iterdir()}
    status, out, err = run("old.fa", "-o", "new.fa", "--report", "r.json", *options)
    assert (status, out) == (2, "")
    document = json.loads(err)
    assert document["status"] == "usage-error"
    assert document["error"]["code"] == code
    assert {path: path.read_bytes() for path in tmp_path.iterdir()} == before


def test_an_error_found_here_has_the_engines_document(run, old):
    ours = json.loads(run("old.fa", "--set", "/genome")[2])
    engines = json.loads(run("old.fa", "--remove", "/nothing")[2])
    assert list(ours) == list(engines)
    assert ours["provenance"] == engines["provenance"]
    assert list(ours["error"]) == list(engines["error"])


@pytest.mark.parametrize(
    "argv",
    [
        ("old.fa", "--report", "-"),
        ("old.fa", "-o", "-", "--report", "-"),
        ("-", "--patch", "-"),
    ],
)
def test_one_stream_cannot_do_two_jobs(run, old, argv):
    status, out, err = run(*argv)
    assert (status, out) == (2, "")
    assert json.loads(err)["error"]["code"] == "bad-options"


@pytest.mark.parametrize("option", ["-o", "--report"])
def test_the_input_is_never_replaced(run, old, tmp_path, option):
    data = old.read_bytes()
    os.link(old, tmp_path / "link.fa")
    for name in ("old.fa", "link.fa"):
        status, _, err = run("old.fa", "--check", option, name)
        assert status == 2
        assert json.loads(err)["error"]["code"] == "same-file"
    assert old.read_bytes() == data


@pytest.mark.parametrize("name", ["x.jsonld", "x.html"])
def test_forms_the_engine_cannot_write(run, tmp_path, name):
    (tmp_path / name).write_text("{}")
    status, _, err = run(name)
    assert status == 2
    assert json.loads(err)["error"]["code"] == "unsupported-container"


def test_a_tampered_file_is_refused(run, old, tmp_path):
    old.write_bytes(old.read_bytes().replace(b"ACGT", b"ACGA", 1))
    status, out, err = run(
        "old.fa", "-o", "new.fa", "--ledger", "l.json", "--report", "r.json"
    )
    assert (status, out) == (1, "")
    assert "FHR: refused: nothing was written" in err
    assert "MIGRATE.checksum-mismatch" in err
    assert json.loads((tmp_path / "r.json").read_text())["status"] == "refused"
    assert sorted(os.listdir(tmp_path)) == ["old.fa", "r.json"]


def test_a_limit_exits_4_and_can_be_raised(run, tmp_path, monkeypatch):
    write_file(tmp_path / "in.fa", documentation="x" * 5000)
    monkeypatch.setattr(bioheaders, "MAX_HEADER_BYTES", 4000)
    status, _, err = run("in.fa", "-o", "out.fa")
    assert status == cli.LIMIT_EXIT
    assert "LIMIT.header-bytes" in err
    status, _, err = run("in.fa", "-o", "out.fa", "--raise-limits", "header_bytes=9000")
    assert status == 0, err


def test_the_extension_names_the_type(run, old, tmp_path, monkeypatch):
    # These comments make the content alone look like YAML.
    record = b"".join(
        b"#" + line for line in old.read_bytes().splitlines(True) if line[:2] == b";~"
    )
    header = record.replace(b"#;~", b"#~").split(b"#~checksum")[0]
    payload = b"\n# a comment\n\nH\tVN:Z:1.0\nS\ts1\tACGT\n"
    digest = hashlib.new("sha512_256", header + payload).digest()
    checksum = b"#~checksum: " + base64.b64encode(digest) + b"\n"
    data = header + checksum + payload
    (tmp_path / "graph.gfa").write_bytes(data)
    status, _, err = run("graph.gfa", "-o", "new.gfa")
    assert status == 0, err
    assert (tmp_path / "new.gfa").read_bytes().endswith(payload)
    stdin(monkeypatch, data)
    assert run("-", "-o", "2.gfa", "--type", "gfa")[0] == 0
    assert (tmp_path / "2.gfa").read_bytes() == (tmp_path / "new.gfa").read_bytes()


def test_a_ledger_relinks_a_derived_file(run, old, tmp_path, monkeypatch, capsys):
    parent = json.loads(run("old.fa", "--check")[1])["ledger_entry"]["old"]
    write_file(
        tmp_path / "child.fa",
        schema="https://w3id.org/fair-bioheaders/fhp/v0.6.0",
        schemaVersion="1.2",
        genome=None,
        assemblyAuthor=None,
        masking=None,
        proteome="Synthetic proteome",
        sourceType="predicted",
        derivedFrom=[
            {"headerType": "FHR", "checksum": parent, "relationship": "translatedFrom"}
        ],
    )
    err = run("child.fa", "-o", "unlinked.fa")[2]
    assert "MIGRATE.parent-unmapped" in err
    assert run("old.fa", "-o", "new.fa", "--ledger", "l.json")[0] == 0
    status, _, err = run("child.fa", "-o", "linked.fa", "--ledger", "l.json")
    assert (status, "parent-unmapped" in err) == (0, False), err
    assert "FHP: migrated FHP 1.2 -> 2.0" in err
    assert "parent-checksum  /derivedFrom/0/checksum" in err
    for child, expected in (("linked.fa", 0), ("unlinked.fa", 3)):
        status = run_cli(monkeypatch, capsys, "rust", "verify-links", child, "new.fa")[
            0
        ]
        assert status == expected


def test_the_ledger_files_that_are_written(run, old, tmp_path):
    parent = old.read_bytes().split(b"checksum: ")[1].split(b"\n")[0].decode()
    write_file(tmp_path / "other.fa", genome="Other")
    run("old.fa", "-o", "new.fa", "--ledger", "l.json")
    first = (tmp_path / "l.json").read_bytes()
    # The entry is already there: the ledger is not written again.
    stamp = os.stat(tmp_path / "l.json").st_ino
    run("old.fa", "-o", "new.fa", "--ledger", "l.json")
    assert os.stat(tmp_path / "l.json").st_ino == stamp
    # Later ledgers, and any with --ledger-read-only, are read only.
    assert (
        run("other.fa", "-o", "o.fa", "--ledger", "l2.json", "--ledger", "l.json")[0]
        == 0
    )
    assert len(json.loads((tmp_path / "l2.json").read_text())["entries"]) == 1
    run("other.fa", "-o", "o.fa", "--ledger", "l.json", "--ledger-read-only")
    assert (tmp_path / "l.json").read_bytes() == first
    entry = json.loads(first)["entries"][0]
    assert entry["old"] == parent


@pytest.mark.parametrize(
    "options",
    [
        ("--ledger", "gone.json", "--ledger-read-only"),
        ("--ledger", "l", "--ledger", "g"),
    ],
)
def test_a_ledger_that_is_only_read_must_exist(run, old, tmp_path, options):
    status, _, err = run("old.fa", "-o", "new.fa", *options)
    assert status == 1
    assert "No such file" in err
    assert os.listdir(tmp_path) == ["old.fa"]


def test_a_missing_input(run, tmp_path):
    status, out, err = run("gone.fa", "-o", "new.fa", "--report", "r.json")
    assert (status, out) == (1, "")
    assert "gone.fa" in err
    document = json.loads((tmp_path / "r.json").read_text())
    assert (document["status"], document["error"]["kind"]) == ("error", "io")
    assert os.listdir(tmp_path) == ["r.json"]


@pytest.mark.parametrize("failing", ["l.json", "r.json"])
def test_a_failure_after_the_output_names_it(run, old, tmp_path, monkeypatch, failing):
    replace = migrate._Files.replace

    def fail(self, path, write):
        if path == failing:
            raise OSError(28, "No space left on device", path)
        return replace(self, path, write)

    monkeypatch.setattr(migrate._Files, "replace", fail)
    argv = ("old.fa", "-o", "new.fa", "--ledger", "l.json", "--report", "r.json")
    status, _, err = run(*argv)
    assert status == 1
    assert "No space left" in err
    assert "new.fa was written" in err
    assert (tmp_path / "new.fa").exists()
    if failing == "l.json":
        assert json.loads((tmp_path / "r.json").read_text())["status"] == "error"
    monkeypatch.undo()
    monkeypatch.chdir(tmp_path)
    assert run(*argv)[0] == 0
    assert (tmp_path / "l.json").exists() and (tmp_path / "r.json").exists()


@pytest.mark.parametrize("name", ["new.fa", "new.fa.gz"])
def test_a_missing_output_directory(run, old, tmp_path, name):
    status, _, err = run("old.fa", "-o", f"gone/{name}")
    assert status == 1
    assert "gone" in err and "No such file" in err
    assert os.listdir(tmp_path) == ["old.fa"]


def test_index_files_are_warned_about(run, old, tmp_path):
    for name in ("old.fa.fai", "new.fa.fai", "new.fa.gzi"):
        (tmp_path / name).write_text("")
    err = run("old.fa", "-o", "new.fa")[2]
    assert "index old.fa.fai will be stale" in err
    assert "index new.fa.fai describes another file" in err
    assert "index new.fa.gzi describes another file" in err
    # The document stays readable: it is the last line.
    err = run("old.fa")[2]
    assert "index old.fa.fai" in err
    assert json.loads(err.splitlines()[-1])["status"] == "migrated"


def test_the_summary_escapes_control_characters(run, tmp_path):
    write_file(tmp_path / "in.fa")
    value = "a\x1b[2Jb\u202ec\x85"
    err = run("in.fa", "-o", "out.fa", "--set", f"/genome={value}")[2]
    assert "a\\x1b[2Jb\\u{202e}c\\x85" in err
    assert not set("\x1b\u202e\x85") & set(err)


def test_metadata_keeps_its_checksum_and_gets_no_ledger_entry(run, tmp_path):
    (tmp_path / "in.json").write_text(
        json.dumps({**RECORD, "checksum": "A" * 43 + "="})
    )
    status, _, err = run("in.json", "-o", "out.json", "--ledger", "l.json")
    assert status == 0, err
    assert "MIGRATE.checksum-not-recomputed" in err
    assert json.loads((tmp_path / "out.json").read_text())["schemaVersion"] == "3.0"
    assert not (tmp_path / "l.json").exists()


CODE = "import sys; from bioheaders.cli import main; sys.exit(main())"
COMMAND = [sys.executable, "-c", CODE, "migrate"]


@pytest.mark.parametrize(
    "options",
    [(), ("--check",), ("--check", "-o", "n.fa"), ("--report", "-", "-o", "n.fa")],
)
@pytest.mark.parametrize("current", [False, True])
def test_stdout_appended_to_the_input_is_refused(run, old, tmp_path, options, current):
    path = old
    if current:
        assert run("old.fa", "-o", "new.fa")[0] == 0
        path = tmp_path / "new.fa"
    data = path.read_bytes()
    with path.open("ab") as stream:
        result = subprocess.run(
            [*COMMAND, path.name, *options],
            stdout=stream,
            stderr=subprocess.PIPE,
            cwd=tmp_path,
        )
    assert result.returncode == 2
    assert json.loads(result.stderr)["error"]["code"] == "same-file"
    assert path.read_bytes() == data


@pytest.mark.skipif(os.name == "nt", reason="POSIX shell")
def test_closed_stdout(old, tmp_path):
    result = subprocess.run(
        ["sh", "-c", 'exec "$@" >&-', "sh", *COMMAND, "old.fa"],
        capture_output=True,
        cwd=tmp_path,
    )
    assert result.returncode == 1
    assert b"standard output is closed" in result.stderr


@pytest.mark.skipif(os.name == "nt", reason="POSIX pipes")
def test_a_closed_pipe(tmp_path):
    write_file(tmp_path / "big.fa", payload=PAYLOAD * 200_000)
    process = subprocess.Popen(
        [*COMMAND, "big.fa", "--report", "r.json", "--ledger", "l.json"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=tmp_path,
    )
    process.stdout.read(1)
    process.stdout.close()
    err = process.stderr.read()
    process.stderr.close()
    assert process.wait(timeout=60) == 1
    assert err == b"FHR: output pipe closed\n"
    assert json.loads((tmp_path / "r.json").read_text())["status"] == "error"
    assert not (tmp_path / "l.json").exists()


@pytest.mark.skipif(os.name == "nt", reason="POSIX signals")
def test_termination_leaves_no_temporary_file(old, tmp_path):
    spool = tmp_path / "tmp"
    spool.mkdir()
    process = subprocess.Popen(
        [*COMMAND, "-", "-o", "new.fa"],
        stdin=subprocess.PIPE,
        cwd=tmp_path,
        env={**os.environ, "TMPDIR": str(spool)},
    )
    deadline = time.monotonic() + 60
    while not os.listdir(spool) and time.monotonic() < deadline:
        time.sleep(0.02)
    assert os.listdir(spool)
    process.terminate()
    assert process.wait(timeout=60) == 128 + 15
    process.stdin.close()
    assert os.listdir(spool) == []
    assert sorted(os.listdir(tmp_path)) == ["old.fa", "tmp"]


def test_documents_are_utf8_in_any_locale(old, tmp_path):
    result = subprocess.run(
        [*COMMAND, "old.fa", "--set", "/genom\u00e9/x=1"],
        capture_output=True,
        cwd=tmp_path,
        env={**os.environ, "PYTHONIOENCODING": "ascii"},
    )
    assert result.returncode == 2
    assert "\u00e9" in json.loads(result.stderr.decode("utf-8"))["error"]["pointer"]


def test_a_document_on_a_terminal_is_escaped(monkeypatch):
    class Terminal(io.TextIOWrapper):
        def isatty(self):
            return True

    text = '{"a": "b\u202ec\x85"}'
    stream = Terminal(io.BytesIO())
    migrate._write_document(text, stream)
    written = stream.buffer.getvalue().decode()
    assert "\u202e" not in written and "\x85" not in written
    assert json.loads(written) == json.loads(text)


@pytest.mark.parametrize("failing", ["new.fa.gz", "l.json", "r.json"])
def test_an_internal_engine_error(run, old, tmp_path, monkeypatch, failing):
    import fair_bioheaders_tools

    replace = migrate._Files.replace

    def fail(self, path, write):
        if path == failing:
            raise fair_bioheaders_tools.InternalError("boom")
        return replace(self, path, write)

    monkeypatch.setattr(migrate._Files, "replace", fail)
    (tmp_path / "r.json").write_text("earlier")
    argv = ("old.fa", "-o", "new.fa.gz", "--ledger", "l.json", "--report", "r.json")
    status, _, err = run(*argv)
    assert status == 1
    assert "boom" in err and "unexpected" not in err
    assert ("new.fa.gz was written" in err) == (failing != "new.fa.gz")
    if failing != "r.json":
        assert json.loads((tmp_path / "r.json").read_text())["status"] == "error"


@pytest.mark.parametrize("option", ["--ledger", "--report"])
def test_a_missing_directory_is_found_before_the_output(run, old, tmp_path, option):
    status, _, err = run("old.fa", "-o", "new.fa", option, "gone/x.json")
    assert status == 1
    assert "gone/x.json" in err and "fhmigrate" not in err
    assert os.listdir(tmp_path) == ["old.fa"]


def test_paths_are_checked_again_before_a_commit(run, old, tmp_path, monkeypatch):
    # The target becomes the input while the command runs.
    copy = migrate._copy

    def swap(source, stream, compress):
        copy(source, stream, compress)
        os.link(old, tmp_path / "new.fa.gz")

    monkeypatch.setattr(migrate, "_copy", swap)
    data = old.read_bytes()
    status, _, err = run("old.fa", "-o", "new.fa.gz")
    assert status == 2
    assert json.loads(err)["error"]["code"] == "same-file"
    assert old.read_bytes() == (tmp_path / "new.fa.gz").read_bytes() == data


def test_a_ledger_conflict(run, old, tmp_path):
    assert run("old.fa", "-o", "new.fa", "--ledger", "l.json")[0] == 0
    ledger = json.loads((tmp_path / "l.json").read_text())
    ledger["entries"][0]["new"] = "A" * 43 + "="
    (tmp_path / "l.json").write_text(json.dumps(ledger))
    before = (tmp_path / "l.json").read_bytes()
    status, _, err = run("old.fa", "-o", "2.fa", "--ledger", "l.json")
    assert status == 2
    assert json.loads(err)["error"]["code"] == "ledger-conflict"
    assert (tmp_path / "l.json").read_bytes() == before
    assert not (tmp_path / "2.fa").exists()


@pytest.mark.parametrize("name", ["dir.fa", "dir.fa.gz"])
def test_an_output_that_is_not_a_regular_file(run, old, tmp_path, name):
    (tmp_path / name).mkdir()
    status, _, err = run("old.fa", "-o", name)
    assert status == 2
    assert json.loads(err)["error"]["code"] == "bad-options"
    assert os.listdir(tmp_path / name) == []


def test_a_long_compressed_name(run, old, tmp_path):
    name = "a" * 220 + ".fa.gz"
    status, _, err = run("old.fa", "-o", name)
    assert status == 0, err


@pytest.mark.parametrize(
    "option, code", [("--patch", "bad-options"), ("--ledger", "bad-ledger")]
)
def test_an_option_file_over_the_limit(run, old, tmp_path, monkeypatch, option, code):
    monkeypatch.setattr(bioheaders, "MAX_METADATA_BYTES", 5000)
    (tmp_path / "big.json").write_text(" " * 6000)
    status, _, err = run("old.fa", "-o", "new.fa", option, "big.json")
    assert status == 2
    error = json.loads(err)["error"]
    assert error["code"] == code and "metadata_bytes" in error["message"]
