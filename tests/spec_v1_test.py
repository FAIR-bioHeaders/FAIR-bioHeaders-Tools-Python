# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Specification v1.0.0: rule V8 (earlier majors) and rule R11 keyed to the version."""

import copy
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

import bioheaders
from bioheaders import fhr, schema_warnings, selection
from bioheaders.cli import checksum, combine

ROOT = Path(__file__).resolve().parents[1]
BIN = Path(sys.executable).parent
RAW = "https://raw.githubusercontent.com/FAIR-bioHeaders/"
W3ID = "https://w3id.org/fair-bioheaders/"
SEQUENCE = b">chr1\nACGTACGT\n"
FILES = {"FHR": "fhr", "FHP": "fhp", "FHGFF3": "fhgff3"}
CURRENT = {"FHR": "3.0", "FHP": "2.0", "FHGFF3": "2.0"}


@pytest.fixture(params=["rust", "python"])
def engine(request):
    return request.param


def run(engine, *args, stdin=None):
    return subprocess.run(
        [str(BIN / "bioheaders"), *map(str, args)],
        input=stdin,
        capture_output=True,
        env=dict(os.environ, BIOHEADERS_ENGINE=engine),
    )


def example(kind):
    name = {
        "FHR": "prepared/minimal.fhr.json",
        "FHP": "fhp/prepared/minimal-predicted.fhp.json",
        "FHGFF3": "fhgff3/prepared/minimal-reference.fhgff3.json",
    }[kind]
    return json.loads((ROOT / "examples" / name).read_text(encoding="utf-8"))


def raw_header(record, documentation, comment=b""):
    """A FASTA file whose documentation line is the raw YAML ``documentation``."""
    record = {k: v for k, v in record.items() if k != "documentation"}
    data = combine(fhr(**record), SEQUENCE, "fasta")
    lines = data.splitlines(keepends=True)
    at = next(i for i, line in enumerate(lines) if line.startswith(b";~checksum"))
    lines.insert(at, b";~documentation: " + documentation + b"\n")
    if comment:
        lines.insert(at, b";~# " + comment + b"\n")
    data = b"".join(lines)
    stated = data.split(b";~checksum: ")[1].split(b"\n")[0]
    return data.replace(stated, checksum(data, "fasta").encode())


# Rule V8 -----------------------------------------------------------------------


@pytest.mark.parametrize("kind", FILES)
def test_the_prepared_examples_validate(kind, engine, tmp_path):
    path = tmp_path / "record.json"
    path.write_text(json.dumps(example(kind)))
    result = run(engine, "validate", path)
    assert (result.returncode, result.stderr) == (0, b"")


@pytest.mark.parametrize("repository", ["FHR", "FAIR-bioHeaders"])
@pytest.mark.parametrize(
    "kind, version",
    [
        ("FHR", "2.0"),
        ("FHR", "2.1"),
        ("FHP", "1.0"),
        ("FHP", "1.2"),
        ("FHGFF3", "1.0"),
        ("FHGFF3", "1.2"),
    ],
)
def test_v8_reads_an_earlier_major_by_its_last_release(repository, kind, version):
    schema = f"{RAW}{repository}-Specification/main/{FILES[kind]}.json"
    record = {"schema": schema, "schemaVersion": version}
    assert selection.select_record(record)[:2] == (kind, "v0.8.0")
    assert selection.select(schema)[:2] == (kind, "main")
    assert schema_warnings(record) == [
        f'schemaVersion "{version}" via the raw-main schema URL is read as {kind} '
        f"{version} (v0.8.0); cite {W3ID}{FILES[kind]}/v0.8.0 or move to "
        f'schemaVersion "{CURRENT[kind]}"'
    ]


@pytest.mark.parametrize(
    "version",
    ["3.0", "3.1", "10.0", "2.2", "1.0", "0.9", "02.1", "2", "2.1.0", "٢.1", 2.1, None]
    + ["9" * 5000 + ".0", "2." + "9" * 5000],
)
def test_v8_leaves_every_other_version_to_the_current_schema(version):
    record = {"schema": f"{RAW}FHR-Specification/main/fhr.json"}
    record["schemaVersion"] = version
    assert selection.earlier_major(record) is None
    assert selection.select_record(record)[:2] == ("FHR", "main")


def test_v8_never_overrides_a_cited_release():
    for schema in (f"{W3ID}fhr/v1.0.0", f"{RAW}FHR-Specification/v0.4.0/fhr.json"):
        record = {"schema": schema, "schemaVersion": "2.1"}
        assert selection.earlier_major(record) is None
        assert selection.select_record(record) == selection.select(schema)


@pytest.mark.parametrize("kind", ["FHP", "FHGFF3"])
@pytest.mark.filterwarnings("ignore::Warning")
def test_v8_microdata_of_an_earlier_major_round_trips(kind):
    name = {
        "FHP": "fhp/minimal-predicted.fhp.json",
        "FHGFF3": "fhgff3/minimal-reference.fhgff3.json",
    }[kind]
    record = json.loads((ROOT / "examples" / name).read_text(encoding="utf-8"))
    record["schema"] = f"{RAW}FHR-Specification/main/{FILES[kind]}.json"
    record["schemaVersion"] = "1.1"
    data = fhr(**record)
    data.fhr_validate()
    loaded = fhr()
    loaded.input_microdata(data.output_microdata())
    assert loaded.__dict__ == record


# Rule R11 ----------------------------------------------------------------------


@pytest.mark.parametrize("command", ["validate", "verify", "verify-links"])
@pytest.mark.parametrize("kind", ["FHR", "FHP"])
@pytest.mark.parametrize(
    "documentation, comment",
    [
        (b"'a > b'", b""),
        (b"'mail a@example.org'", b""),
        (b"plain", b"ask a@example.org"),
        (b">-\n;~  folded text", b""),
    ],
)
def test_r11_is_an_error_from_the_new_major(
    command, kind, documentation, comment, engine, tmp_path
):
    path = tmp_path / "in.fasta"
    path.write_bytes(raw_header(example(kind), documentation, comment))
    result = run(engine, command, path)
    assert result.returncode == 1, result.stdout
    assert f"{kind}: {kind} header line".encode() in result.stderr
    assert b"docs/FORMAT.md R11" in result.stderr
    assert b"valid" not in result.stdout and b"verified" not in result.stdout


def test_r11_stays_a_warning_for_an_earlier_version(engine, tmp_path):
    record = json.loads((ROOT / "examples/example.fhr.json").read_text())
    record.update(schema=f"{W3ID}fhr/v0.8.0", schemaVersion="2.1")
    path = tmp_path / "in.fasta"
    path.write_bytes(raw_header(record, b"'a > b'"))
    for command in ("validate", "verify"):
        result = run(engine, command, path)
        assert result.returncode == 0, result.stderr
        assert b"FHR: warning: FHR header line" in result.stderr


def test_r11_escaped_values_are_valid(engine, tmp_path):
    record = dict(example("FHR"), documentation="a > b, mail a@example.org")
    path = tmp_path / "in.fasta"
    path.write_bytes(combine(fhr(**record), SEQUENCE, "fasta"))
    for command in ("validate", "verify"):
        result = run(engine, command, path)
        assert (result.returncode, result.stderr) == (0, b"")


def test_validate_applies_r11_to_standard_input(engine):
    bad = raw_header(example("FHR"), b"'a > b'")
    result = run(engine, "validate", "-", "--from", "fasta", stdin=bad)
    assert result.returncode == 1 and b"R11" in result.stderr
    good = combine(fhr(**example("FHR")), SEQUENCE, "fasta")
    result = run(engine, "validate", "-", "--from", "fasta", stdin=good)
    assert (result.returncode, result.stderr) == (0, b"")


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no named pipes")
def test_validate_applies_r11_to_a_named_pipe(engine, tmp_path):
    # A pipe can be read once, so the header lines come from the same read.
    pipe = tmp_path / "in.fasta"
    os.mkfifo(pipe)
    bad = raw_header(example("FHR"), b"'a > b'")
    writer = threading.Thread(target=pipe.write_bytes, args=(bad,), daemon=True)
    writer.start()
    result = run(engine, "validate", pipe)
    writer.join(10)
    assert result.returncode == 1 and b"R11" in result.stderr


def test_validate_reads_a_header_after_long_comments(engine, tmp_path):
    # More comment bytes than one read chunk, before and inside the header block.
    comment = b"; " + b"c" * 70 + b"\n"
    data = raw_header(example("FHR"), b"'a > b'")
    first, rest = data.split(b"\n", 1)
    filler = comment * (bioheaders.CHUNK_SIZE // len(comment) + 10)
    path = tmp_path / "in.fasta"
    path.write_bytes(filler + first + b"\n" + filler + rest)
    result = run(engine, "validate", path)
    assert result.returncode == 1 and b"R11" in result.stderr


def test_validate_reports_a_truncated_gzip_file(engine, tmp_path):
    import gzip

    data = gzip.compress(combine(fhr(**example("FHR")), SEQUENCE * 1000, "fasta"))
    path = tmp_path / "in.fasta.gz"
    path.write_bytes(data[: len(data) // 2])
    result = run(engine, "validate", path)
    assert result.returncode == 1 and result.stdout == b""


def test_r11_makes_assess_and_the_npp_report_invalid(engine, tmp_path):
    path = tmp_path / "in.fasta"
    path.write_bytes(raw_header(example("FHR"), b"plain", b"ask a@example.org"))
    report = json.loads(run(engine, "assess", "--format", "json", path).stdout)
    conformance = report["conformance"]
    assert conformance["result"] == "invalid" and "R11" in conformance["reason"]
    npp = run(engine, "npp", path)
    assert npp.returncode != 0
    layer = json.loads(npp.stdout)["layers"]["schema"]
    assert layer["outcome"] == "invalid" and "R11" in layer["detail"]


def test_convert_repairs_an_r11_file_with_a_warning(engine, tmp_path):
    path = tmp_path / "in.fasta"
    path.write_bytes(raw_header(example("FHR"), b"'a > b'"))
    result = run(engine, "convert", path, tmp_path / "m.yaml")
    assert result.returncode == 0
    assert b"FHR: warning: FHR header line" in result.stderr
    assert b"R11" in result.stderr
    assert run(engine, "strip", path, tmp_path / "plain.fa").returncode == 0
    fixed = tmp_path / "fixed.fhr.fa"
    args = (tmp_path / "m.yaml", tmp_path / "plain.fa", "-o", fixed)
    assert run(engine, "combine", *args).returncode == 0
    result = run(engine, "verify", fixed)
    assert (result.returncode, result.stderr) == (0, b"")


def v8_file(tmp_path, version):
    record = json.loads((ROOT / "examples/example.fhr.json").read_text())
    record.update(schema=f"{RAW}FHR-Specification/main/fhr.json", schemaVersion="2.1")
    data = combine(fhr(**record), SEQUENCE, "fasta")
    path = tmp_path / "in.fasta"
    path.write_bytes(
        data.replace(b"schemaVersion: '2.1'", b"schemaVersion: " + version)
    )
    return path


def test_v8_npp_provenance_names_the_schema_used(engine, tmp_path):
    result = run(engine, "npp", v8_file(tmp_path, b"'2.1'"))
    resolved = json.loads(result.stdout)["schema_provenance"]["resolved"]
    assert resolved["release"] == "v0.8.0"
    assert resolved["schema_file"] == "schemas/fhr-2.1.json"


@pytest.mark.parametrize("version, warned", [(b"'2.1'", True), (b"2.1", False)])
def test_v8_assess_text_warns_only_for_a_string(engine, tmp_path, version, warned):
    result = run(engine, "assess", v8_file(tmp_path, version))
    assert (b"is read as FHR 2.1 (v0.8.0)" in result.stdout) is warned


def test_validate_still_rejects_a_late_header_line(engine, tmp_path):
    path = tmp_path / "in.fasta"
    path.write_bytes(
        combine(fhr(**example("FHR")), SEQUENCE, "fasta") + b";~genome: late\n"
    )
    for command in ("validate", "verify"):
        assert run(engine, command, path).returncode == 1


@pytest.mark.parametrize(
    "schema, version, error",
    [
        (f"{W3ID}fhr/v1.0.0", "3.0", True),
        (f"{W3ID}fhr/v1.0.0", "3.10", True),
        (f"{W3ID}fhr/v1.0.0", "9" * 5000 + ".0", True),
        (f"{W3ID}fhr/v0.8.0", "3.0", True),  # the stated version, not the release
        ("https://example.org/profile.json", "3.0", True),  # V5 reads it as FHR
        (f"{W3ID}fhp/v1.0.0", "2.0", True),
        (f"{W3ID}fhp/v0.8.0", "1.2", False),
        (f"{W3ID}fhr/v0.8.0", "2.1", False),
        (f"{W3ID}fhr/v1.0.0", 3.0, False),
        (f"{W3ID}fhr/v1.0.0", "3", False),
        (f"{W3ID}fhr/v1.0.0", "03.0", False),
        (f"{W3ID}fhr/v1.0.0", None, False),
        (f"{W3ID}fhgff3/v1.0.0", "2.0", False),
    ],
)
def test_r11_is_keyed_to_the_stated_version(schema, version, error):
    record = {"schema": schema, "schemaVersion": version}
    assert selection.raw_marker_is_error(record) is error


def test_a_link_with_another_scheme_names_rule_r14():
    record = copy.deepcopy(example("FHR"))
    record["relatedLink"] = ["javascript:alert(1)"]
    with pytest.raises(Exception) as error:
        fhr(**record).fhr_validate()
    message = bioheaders.validation_message(error.value)
    assert "'javascript'" in message and "R14" in message
