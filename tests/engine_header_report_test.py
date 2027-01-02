"""``gff3.header_report`` and its Python version.

The engine makes the report, and ``gff3._header_report_python`` makes it where
the engine's would differ. Every case compares the two: the returned dict, or
the raised exception's type and text, must be the same. The trace shows where
the Python version ran, with its reason. The cases are the toolkit's GFF3
files, gff3-validator's HDR cases as its tests build them, and generated inputs
for each reason.
"""

import base64
import gzip
import hashlib
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from engine_backend_test import FHR, fasta

from bioheaders import _engine
from bioheaders.gff3 import _header_report_python, header_report

ROOT = Path(__file__).resolve().parents[1]
GENOME = ROOT / "examples/fhgff3/genome.fhr.fasta"


def gff3_files():
    roots = [ROOT / "tests", ROOT / "examples"]
    return sorted(
        path
        for root in roots
        for path in root.rglob("*")
        if path.is_file() and path.name.endswith((".gff3", ".gff3.gz", ".gff"))
    )


def outcome(report, path, genome):
    try:
        return ("report", report(path, genome))
    except Exception as error:  # noqa: BLE001 - the exception is the datum
        return ("raises", type(error).__name__, str(error))


def events(trace):
    if not trace.exists():
        return []
    lines = trace.read_text().splitlines()
    trace.write_text("")
    return [json.loads(line) for line in lines]


@pytest.fixture
def trace(tmp_path, monkeypatch):
    path = tmp_path / "trace.jsonl"
    monkeypatch.setenv("BIOHEADERS_ENGINE_TRACE", str(path))
    return path


def both(path, genome=None, trace=None):
    expected = outcome(_header_report_python, path, genome)
    events(trace)
    got = outcome(header_report, path, genome)
    # A YAML error's text is the engine's own; the results are the same.
    for kind, *rest in (expected, got):
        report = rest[0]
        if kind != "report":
            continue
        if report["yaml"]["ok"] is False:
            assert report["yaml"]["message"]
            report["yaml"]["message"] = "YAML"
    assert got == expected, (path, genome)
    return events(trace)


def stamp(text):
    """A GFF3 file with ``text`` as its header lines and a valid checksum."""
    body = (
        "##gff-version 3\n"
        + text
        + "#~checksum: PLACEHOLDER\nchr1\t.\tgene\t1\t9\t.\t+\t.\tID=g\n"
    )
    covered = body.replace("#~checksum: PLACEHOLDER\n", "").encode()
    digest = base64.b64encode(hashlib.new("sha512_256", covered).digest()).decode()
    return body.replace("PLACEHOLDER", digest).encode()


HEADER = (
    "#~schema: https://w3id.org/fair-bioheaders/fhgff3/v0.4.0\n"
    "#~schemaVersion: '1.0'\n"
    "#~annotation: Test annotation\n"
    "#~taxon:\n#~  name: Homo sapiens\n#~  uri: https://identifiers.org/taxonomy:9606\n"
    "#~version: 1.0.0\n#~metadataAuthor:\n#~- name: A\n#~dateCreated: '2026-10-13'\n"
)


def test_toolkit_gff3_files_agree(trace):
    files = gff3_files()
    assert len(files) >= 60
    engine_answers = 0
    for path in files:
        for genome in (None, GENOME):
            recorded = both(path, genome, trace)
            if not any(e["event"] == "fallback" for e in recorded):
                engine_answers += 1
    assert engine_answers >= 100


def test_hdr_cases_agree(trace, tmp_path):
    # gff3-validator tests/test_header.py builds these from its conformance
    # suite; the same shapes from the toolkit's own data.
    valid = (ROOT / "examples/fhgff3/annotation.fhgff3.gff3").read_bytes()
    cases = {
        "valid.gff3": valid,
        "bad-feature.gff3": valid.replace(b"\t+\t", b"\t*\t"),
        "no-header.gff3": b"##gff-version 3\nchr1\t.\tgene\t1\t9\t.\t+\t.\tID=g\n",
        "late-header.gff3": b"##gff-version 3\nchr1\t.\tgene\t1\t9\t.\t+\t.\tID=g\n#~a: b\n",
        "species.gff3": stamp(
            HEADER + "#~derivedFrom:\n#~- headerType: FHR\n"
            "#~  checksum: 6UjQVCrNR/WgS34wN5FAEPIe/SbF5MCkR+vNFOFp1D4=\n"
            "#~  relationship: annotates\n"
        ).replace(
            b"##gff-version 3\n",
            b"##gff-version 3\n##species https://identifiers.org/taxonomy:10090\n",
        ),
        "no-link.gff3": stamp(HEADER),
        "unsupported.gff3": stamp(HEADER.replace("v0.4.0", "v0.0.0")),
        "gzip.gff3.gz": gzip.compress(valid, mtime=0),
    }
    for name, data in cases.items():
        path = tmp_path / name
        path.write_bytes(data)
        for genome in (None, GENOME, tmp_path / "missing.txt"):
            recorded = both(path, genome, trace)
            assert not any(e["event"] == "fallback" for e in recorded), (name, recorded)


def test_fallbacks_are_traced_and_agree(trace, tmp_path):
    valid = (ROOT / "examples/fhgff3/annotation.fhgff3.gff3").read_bytes()
    syntax = tmp_path / "syntax.gff3"
    syntax.write_bytes(b"##gff-version 3\n#~a: b: c\n")
    assert both(syntax, None, trace) == []
    target = tmp_path / "valid.gff3"
    target.write_bytes(valid)
    bad_genome = tmp_path / "bad.fa"
    bad_genome.write_bytes(b";~a: b: c\n>s\nACGT\n")
    reasons = [e["reason"] for e in both(target, bad_genome, trace)]
    assert reasons == ["python-raises"]
    missing = tmp_path / "absent.fa"
    assert [e["reason"] for e in both(target, missing, trace)] == ["unreadable"]
    assert [e["reason"] for e in both(tmp_path / "absent.gff3", None, trace)] == [
        "unreadable"
    ]
    assert [e["reason"] for e in both(tmp_path, None, trace)] == ["non-regular"]


def test_malformed_derived_from_reports_and_falls_back(trace, tmp_path):
    # A truthy non-iterable derivedFrom used to raise TypeError. The pinned
    # engine still marks its reference model as raising there
    # (``reference_raises``), so the adapter takes the python-raises fallback;
    # the Python path now reports the schema finding instead of raising, and
    # both backends return that same report.
    path = tmp_path / "scalar.gff3"
    path.write_bytes(stamp(HEADER + "#~derivedFrom: 1\n"))
    recorded = both(path, None, trace)
    assert [e["reason"] for e in recorded] == ["python-raises"]
    kind, report = outcome(header_report, path, None)
    assert kind == "report"
    assert report["schema"]["ok"] is False
    assert "$.derivedFrom" in report["schema"]["message"]
    assert "array" in report["schema"]["message"]
    assert report["genome_link"]["ok"] is None


@pytest.mark.parametrize(
    "header, link",
    [
        ("#~derivedFrom: 0\n", None),
        ("#~derivedFrom: 'not-a-list'\n", None),
        ("#~derivedFrom:\n#~  headerType: FHR\n", None),
        (
            "#~derivedFrom: 1\n#~genomeReference:\n#~  accession: GCF_1\n"
            "#~  seqcol_id: aVzHaGFlUDUNF2IEmNdzS_A8lCY0LFeE\n",
            {"ok": True, "message": "genome link by reference"},
        ),
    ],
    ids=["falsy", "string", "mapping", "truthy-reference"],
)
def test_vacuous_derived_from_engine_report_falls_back(trace, tmp_path, header, link):
    # The engine port calls its "more than one derivedFrom item" finding for a
    # non-sequence value exact (Tools-Python#31: contains does not constrain a
    # non-array). Its text is the engine's, not the reference's, so the
    # adapter must take the inexact-message fallback and keep the Python
    # report's schema type finding and independent link layer.
    path = tmp_path / "vacuous.gff3"
    path.write_bytes(stamp(HEADER + header))
    recorded = both(path, None, trace)
    assert [e["reason"] for e in recorded] == ["inexact-message"]
    kind, report = outcome(header_report, path, None)
    assert kind == "report"
    assert report["schema"]["ok"] is False
    assert "$.derivedFrom" in report["schema"]["message"]
    assert report["genome_link"] == (
        {"ok": None, "message": "not checked: no genome link form recorded"}
        if link is None
        else link
    )


def test_size_limit_fallback(trace, tmp_path, monkeypatch):
    path = tmp_path / "valid.gff3"
    path.write_bytes((ROOT / "examples/fhgff3/annotation.fhgff3.gff3").read_bytes())
    monkeypatch.setattr(_engine, "HEADER_REPORT_BUFFER_LIMIT", 10)
    assert [e["reason"] for e in both(path, None, trace)] == ["size-limit"]


def test_pathlike_genome_with_a_seqcol_id(trace, tmp_path):
    # The headline fix: a PathLike genome recording a seqcol_id used to make
    # genome_reference_result raise TypeError (", ".join of a path).
    seqcol = "aVzHaGFlUDUNF2IEmNdzS_A8lCY0LFeE"
    target = tmp_path / "reference.gff3"
    target.write_bytes(
        stamp(
            HEADER
            + "#~genomeReference:\n#~  accession: GCF_1\n"
            + f"#~  seqcol_id: {seqcol}\n"
        )
    )
    genome = tmp_path / "genome.fa"
    genome.write_bytes(fasta(FHR + f";~seqcol_id: {seqcol}\n"))
    both(target, genome, trace)
    for report_of in (_header_report_python, header_report):
        kind, report = outcome(report_of, target, genome)
        assert kind == "report"
        assert (report["genome_match"], report["genome_detail"]) == (
            "matched",
            str(genome),
        )


UNREADABLE_HEADERS = {
    "line-separator": ";~genome: a\u2028b\n".encode(),
    "invalid-utf8": b";~genome: \xff\n",
    "not-a-mapping": b";~- a\n",
    "integer-key": b";~1: a\n",
    "duplicate-key": b";~genome: a\n;~genome: b\n",
    "tag": b";~genome: !!str a\n",
}


@pytest.mark.parametrize("name", UNREADABLE_HEADERS)
def test_unreadable_headers_read_the_same_in_python(trace, tmp_path, name):
    lines = UNREADABLE_HEADERS[name]
    genome = tmp_path / "genome.fa"
    genome.write_bytes(lines + b">s\nACGT\n")
    both(ROOT / "examples/fhgff3/annotation.fhgff3.gff3", genome, trace)
    target = tmp_path / "target.gff3"
    target.write_bytes(b"##gff-version 3\n" + lines.replace(b";~", b"#~"))
    both(target, None, trace)
    assert _header_report_python(target)["yaml"]["ok"] is False


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs os.mkfifo")
@pytest.mark.parametrize("name", [*UNREADABLE_HEADERS, "two-gzip-layers"])
def test_piped_parent_has_the_outcome_of_a_file(tmp_path, name):
    lines = UNREADABLE_HEADERS.get(name, b";~genome: a\n")
    content, suffix = lines + b">s\nACGT\n", ".fa"
    if name == "two-gzip-layers":
        content, suffix = gzip.compress(gzip.compress(content)), ".fa.gz"
    path, fifo = tmp_path / f"file{suffix}", tmp_path / f"pipe{suffix}"
    path.write_bytes(content)
    os.mkfifo(fifo)
    threading.Thread(target=fifo.write_bytes, args=(content,), daemon=True).start()
    results = [
        subprocess.run(
            [sys.executable, "-m", "bioheaders", "verify-links"]
            + [str(ROOT / "examples/fhgff3/annotation.fhgff3.gff3"), str(parent)],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        for parent in (path, fifo)
    ]
    stops = name in ("duplicate-key", "tag")
    assert [r.returncode for r in results] == [int(stops)] * 2
    if stops:
        assert results[0].stderr == results[1].stderr != ""
    elif name == "two-gzip-layers":
        # Each says why in its own words: the engine reads the file itself.
        assert "not checked" in results[0].stdout
        assert "No ;~ FHR metadata header found" in results[0].stdout
        assert "not checked" in results[1].stdout
        assert "still gzip-compressed" in results[1].stdout
    else:
        assert results[0].stdout == results[1].stdout.replace(str(fifo), str(path))
        assert "not checked" in results[0].stdout


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs os.mkfifo")
def test_genome_fifo_is_read_once_by_python(trace, tmp_path):
    # A FIFO genome must reach the Python path unread (non-regular): reading
    # it in the engine first would leave Python waiting forever.
    target = tmp_path / "valid.gff3"
    target.write_bytes((ROOT / "examples/fhgff3/annotation.fhgff3.gff3").read_bytes())
    results = {}
    for report_of in (_header_report_python, header_report):
        fifo = tmp_path / f"{report_of.__name__}.fasta"
        os.mkfifo(fifo)

        def write(path=fifo):
            with open(path, "wb") as stream:
                stream.write(b";~a: b: c\n>s\nACGT\n")

        writer = threading.Thread(target=write, daemon=True)
        writer.start()
        done = {}
        worker = threading.Thread(
            target=lambda: done.update(result=outcome(report_of, target, fifo)),
            daemon=True,
        )
        worker.start()
        worker.join(30)
        assert not worker.is_alive(), f"{report_of.__name__} hung on a FIFO genome"
        results[report_of] = done["result"]
        results[report_of] = (results[report_of][0], results[report_of][1])
    assert results[header_report] == results[_header_report_python]
    assert results[_header_report_python][0] == "raises"
    assert [e["reason"] for e in events(trace) if e["event"] == "fallback"] == [
        "non-regular"
    ]


def test_stdin_genome_and_argument_types(trace, tmp_path):
    target = tmp_path / "valid.gff3"
    target.write_bytes((ROOT / "examples/fhgff3/annotation.fhgff3.gff3").read_bytes())
    # "-" as a genome is a name the reference does not read ("unsupported
    # file type"), not standard input: neither path opens it.
    assert both(target, "-", trace) == []
    assert (
        outcome(header_report, target, "-")[1]["genome_detail"]
        == "-: unsupported file type"
    )
    # Arguments the Python path refuses keep Python's own error.
    for path, genome in (
        (os.fsencode(str(target)), None),
        (target, os.fsencode(str(GENOME))),
        (target, ("g.fa", b">s\nACGT\n")),
    ):
        recorded = both(path, genome, trace)
        assert [e["reason"] for e in recorded] == ["argument-type"]
        assert outcome(_header_report_python, path, genome)[0] == "raises"


def test_oversized_genome_falls_back(trace, tmp_path, monkeypatch):
    target = tmp_path / "valid.gff3"
    target.write_bytes((ROOT / "examples/fhgff3/annotation.fhgff3.gff3").read_bytes())
    monkeypatch.setattr(
        _engine, "HEADER_REPORT_BUFFER_LIMIT", target.stat().st_size + 1
    )
    big = tmp_path / "big.fhr.fasta"
    big.write_bytes(GENOME.read_bytes() + b"A" * (target.stat().st_size + 10))
    assert [e["reason"] for e in both(target, big, trace)] == ["size-limit"]
