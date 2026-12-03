"""``gff3.header_report`` with both backends (Tools#214 W3, ABI 0.4).

Every case runs with the Python backend and with ``BIOHEADERS_ENGINE=rust``
semantics (``bioheaders.set_engine("rust")``); the returned dict, or the
raised exception's type and text, must be the same. The trace shows where
the engine answered and where a ``fallback`` ran the Python path, with its
reason. The cases are the toolkit's GFF3 files, gff3-validator's HDR cases
as its tests build them, and generated inputs for each fallback.
"""

import base64
import gzip
import hashlib
import json
from pathlib import Path

import pytest
from engine_backend_test import require_engine

import bioheaders
from bioheaders import _engine
from bioheaders.gff3 import header_report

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


def outcome(mode, path, genome):
    previous = bioheaders.engine()
    bioheaders.set_engine(mode)
    try:
        return ("report", header_report(path, genome))
    except Exception as error:  # noqa: BLE001 - the exception is the datum
        return ("raises", type(error).__name__, str(error))
    finally:
        bioheaders.set_engine(previous)


def events(trace):
    if not trace.exists():
        return []
    lines = trace.read_text().splitlines()
    trace.write_text("")
    return [json.loads(line) for line in lines]


@pytest.fixture
def trace(tmp_path, monkeypatch):
    require_engine()
    path = tmp_path / "trace.jsonl"
    monkeypatch.setenv("BIOHEADERS_ENGINE_TRACE", str(path))
    return path


def both(path, genome=None, trace=None):
    expected = outcome("python", path, genome)
    events(trace)
    got = outcome("rust", path, genome)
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
    assert [e["reason"] for e in both(syntax, None, trace)] == ["inexact-message"]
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


def test_reference_type_error_falls_back(trace, tmp_path):
    # A truthy non-iterable derivedFrom: Python raises TypeError, the engine
    # reports and marks it; the routed toolkit behaves as Python.
    path = tmp_path / "scalar.gff3"
    path.write_bytes(stamp(HEADER + "#~derivedFrom: 1\n"))
    recorded = both(path, None, trace)
    assert [e["reason"] for e in recorded] == ["python-raises"]
    assert outcome("rust", path, None)[:2] == ("raises", "TypeError")


def test_size_limit_fallback(trace, tmp_path, monkeypatch):
    path = tmp_path / "valid.gff3"
    path.write_bytes((ROOT / "examples/fhgff3/annotation.fhgff3.gff3").read_bytes())
    monkeypatch.setattr(_engine, "HEADER_REPORT_BUFFER_LIMIT", 10)
    assert [e["reason"] for e in both(path, None, trace)] == ["size-limit"]
