# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Integer literals of any length (FAIR-bioHeaders-Specification FORMAT.md R13).

Integer literals are exact whatever their length; only floating-point values
overflow. CPython limits int/str conversion to 4,300 digits by default; the
toolkit reads and writes past it without changing that process-wide setting,
and reports a literal over ``MAX_INTEGER_DIGITS`` digits as an R13 limit
outcome (exit status 4), neither valid nor invalid.

The four R13 vectors are vendored from the specification (they are not in a
release tag yet): tests/fixtures/r13/provenance.json.
"""

import copy
import hashlib
import io
import json
import os
import sys
from pathlib import Path

import pytest
from engine_backend_test import require_engine
from jsonschema.exceptions import ValidationError

import bioheaders
from bioheaders import (
    MAX_INTEGER_DIGITS,
    ExactInt,
    IntegerLimitError,
    _engine,
    _integers,
    cli,
    fhr,
    jsonld,
)
from bioheaders.cli import combine

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "r13"
PROVENANCE = json.loads((FIXTURES / "provenance.json").read_text())
VECTORS = [entry for entry in PROVENANCE["files"]]
FASTA = b">ctg\nACGT\n"
GFA = b"H\tVN:Z:1.0\nS\tctg\tACGT\n"
LONG = 10**5000 - 1  # 5,000 nines: past CPython's default limit of 4,300 digits
MODES = ("python", "rust")


def modes():
    """Both backends, or only Python when the engine is not installed (an
    engine-mode run with FHR_REQUIRE_ENGINE=1 fails instead)."""
    try:
        import fair_bioheaders_tools  # noqa: F401
    except ImportError:
        if os.environ.get("FHR_REQUIRE_ENGINE") == "1":
            require_engine()
        return ("python",)
    return MODES


class bioheaders_engine:
    def __init__(self, mode):
        self.mode = mode

    def __enter__(self):
        self.previous = bioheaders.engine()
        bioheaders.set_engine(self.mode)

    def __exit__(self, *exc):
        bioheaders.set_engine(self.previous)


def limit_digits():
    get = getattr(sys, "get_int_max_str_digits", None)
    return get() if get is not None else 0


@pytest.fixture(scope="module")
def metadata():
    record = json.loads((ROOT / "examples/example.fhr.json").read_text())
    record.pop("checksum", None)
    return record


@pytest.fixture
def trace(monkeypatch, tmp_path):
    path = tmp_path / "trace.jsonl"
    monkeypatch.setenv("BIOHEADERS_ENGINE_TRACE", str(path))
    return path


def fallbacks(path):
    if not path.exists():
        return []
    events = [json.loads(line) for line in path.read_text().splitlines()]
    return [(e["command"], e["reason"]) for e in events if e["event"] == "fallback"]


def run(monkeypatch, capsys, mode, *argv):
    """``bioheaders ARGV`` in-process with backend MODE: (status, out, err)."""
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


def with_long(metadata, where, value=LONG):
    record = copy.deepcopy(metadata)
    if where == "extension":
        record["schema"] = "https://w3id.org/fair-bioheaders/fhr/v0.5.0"
        record["schemaVersion"] = "2.1"
        record["x-big"] = value
    else:
        record["vitalStats"] = dict(record.get("vitalStats", {}), totalBasePairs=value)
    return record


def read_value(record, where):
    if where == "extension":
        return record["x-big"]
    return record["vitalStats"]["totalBasePairs"]


# ------------------------------------------------------------ the vectors


@pytest.mark.parametrize("entry", VECTORS, ids=lambda e: Path(e["path"]).name)
def test_vendored_vectors_match_their_provenance(entry):
    data = (ROOT / entry["local"]).read_bytes()
    assert hashlib.sha256(data).hexdigest() == entry["sha256"]
    assert entry["local"].endswith(entry["path"].split("conformance/", 1)[1])


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("command", ["validate", "verify"])
@pytest.mark.parametrize("entry", VECTORS, ids=lambda e: Path(e["path"]).name)
def test_r13_vectors(entry, command, mode, monkeypatch, capsys):
    status, _, err = run(monkeypatch, capsys, mode, command, ROOT / entry["local"])
    if entry["expected"] == "valid":
        assert status == 0, err
    else:
        assert status == 1, err
        assert "is not a finite number (FORMAT.md R13)" in err


def test_huge_integer_vector_reads_exactly():
    record = fhr()
    record.input_fasta(
        (FIXTURES / "valid/fasta-vital-stats-huge-integer.fhr.fasta").read_bytes()
    )
    assert record.vitalStats["totalBasePairs"] == 10**399
    record.fhr_validate()


# ---------------------------------------- past Python's 4,300-digit limit


@pytest.mark.parametrize("where", ["extension", "vitalStats"])
@pytest.mark.parametrize("kind", ["fasta", "gfa"])
def test_long_integers_round_trip_every_form(metadata, where, kind):
    """Combine, read, validate and write every form with a 5,000-digit
    integer: the value stays exact, and the process's limit is unchanged."""
    before = limit_digits()
    data = combine(
        fhr(**with_long(metadata, where)), FASTA if kind == "fasta" else GFA, kind
    )
    record = fhr()
    getattr(record, f"input_{kind}")(data)
    record.fhr_validate()
    assert read_value(record.__dict__, where) == LONG
    texts = {
        "yaml": record.output_yaml(),
        "json": record.output_json(),
        "fasta": record.output_fasta(),
        "gfa": record.output_gfa(),
    }
    if where == "vitalStats":  # JSON-LD and microdata leave extensions out
        texts["jsonld"] = record.output_jsonld()
        texts["microdata"] = record.output_microdata()
    for form, text in texts.items():
        again = fhr()
        getattr(again, f"input_{form}")(text)
        assert read_value(again.__dict__, where) == LONG, form
        assert again.__dict__ == record.__dict__, form
    assert limit_digits() == before


@pytest.mark.parametrize("where", ["extension", "vitalStats"])
def test_long_integers_through_the_commands(
    metadata, where, tmp_path, monkeypatch, capsys, trace
):
    """Every command gives the same result in both modes, and the engine
    keeps its reading (no ``integer-limit`` fallback)."""
    (tmp_path / "meta.json").write_text(_integers.dumps(with_long(metadata, where)))
    (tmp_path / "seq.fa").write_bytes(FASTA)
    monkeypatch.chdir(tmp_path)
    commands = [
        ("combine", "meta.json", "seq.fa", "-o", "{mode}.fhr.fa"),
        ("validate", "{mode}.fhr.fa"),
        ("verify", "{mode}.fhr.fa"),
        ("convert", "{mode}.fhr.fa", "{mode}.fhr.yaml"),
        ("convert", "{mode}.fhr.yaml", "{mode}.fhr.json"),
        ("convert", "{mode}.fhr.fa", "{mode}.fhr.html"),
        ("convert", "{mode}.fhr.html", "{mode}.html.fhr.json"),
        ("strip", "{mode}.fhr.fa", "{mode}.plain.fa"),
    ]
    if where == "vitalStats":
        commands += [
            ("convert", "{mode}.fhr.fa", "{mode}.fhr.jsonld"),
            ("convert", "{mode}.fhr.jsonld", "{mode}.ld.fhr.json"),
        ]
    outputs = {}
    for mode in modes():
        for argv in commands:
            argv = [part.format(mode=mode) for part in argv]
            status, _, err = run(monkeypatch, capsys, mode, *argv)
            assert status == 0, (argv, err)
        outputs[mode] = {
            path.name.split(".", 1)[1]: path.read_bytes()
            for path in tmp_path.glob(f"{mode}.*")
        }
    assert all(found == outputs["python"] for found in outputs.values())
    names = ["fhr.json"] + (["html.fhr.json"] if where == "vitalStats" else [])
    for name in names:
        assert read_value(_integers.loads(outputs["python"][name]), where) == LONG
    assert "integer-limit" not in {reason for _, reason in fallbacks(trace)}


def test_reading_ignores_a_lowered_process_limit(metadata):
    """The reader does not depend on the process's limit: 640 digits is the
    lowest CPython accepts, and a 5,000-digit integer still reads exactly."""
    if not hasattr(sys, "set_int_max_str_digits"):
        pytest.skip("NOT_RUN: Python before 3.10.7 has no integer conversion limit")
    data = combine(fhr(**with_long(metadata, "vitalStats")), FASTA, "fasta")
    previous = sys.get_int_max_str_digits()
    sys.set_int_max_str_digits(640)
    try:
        record = fhr()
        record.input_fasta(data)
        record.fhr_validate()
        assert record.output_json() == fhr(**record.__dict__).output_json()
    finally:
        sys.set_int_max_str_digits(previous)
    assert record.vitalStats["totalBasePairs"] == LONG


def test_exact_int_prints_without_the_process_limit():
    value = ExactInt(LONG)
    assert str(value) == repr(value) == f"{value}" == "9" * 5000
    assert json.loads(
        _integers.dumps({"a": [value, -LONG]}), parse_int=_integers.parse
    ) == {"a": [LONG, -LONG]}
    assert _integers.text(10**5000) == "1" + "0" * 5000


def test_a_programmatic_long_integer_validates_and_prints(metadata):
    """An ``fhr`` built from Python ints (not read from text) prints and
    validates them exactly too."""
    record = fhr(**with_long(metadata, "vitalStats"))
    assert "9" * 5000 in record.output_yaml()
    assert "9" * 5000 in record.output_json()


def test_a_wrong_type_long_integer_is_invalid_with_a_message(metadata):
    """A long integer where a string belongs is an ordinary schema error, and
    its message can print the value."""
    record = fhr(**dict(metadata, genome=LONG, checksum="A" * 43 + "="))
    with pytest.raises(ValidationError, match="9999"):
        record.fhr_validate()


# -------------------------------------------------- the R13 limit outcome


OVER = "9" * (MAX_INTEGER_DIGITS + 1)


def test_the_documented_limit():
    assert MAX_INTEGER_DIGITS == 100_000
    assert issubclass(IntegerLimitError, ValueError)
    assert cli.LIMIT_EXIT == 4


@pytest.mark.parametrize(
    "text, location",
    [
        (f"genome: g\nx-big: {OVER}\n", "x-big"),
        (
            f"genome: g\nvitalStats:\n  totalBasePairs: {OVER}\n",
            "vitalStats.totalBasePairs",
        ),
        (f"genome: g\nlist:\n- 1\n- -{OVER}\n", "list[1]"),
    ],
)
def test_a_literal_over_the_limit_is_a_limit_outcome(text, location):
    record = fhr()
    with pytest.raises(IntegerLimitError) as error:
        record.input_yaml(text)
    assert error.value.location == location
    assert error.value.digits == MAX_INTEGER_DIGITS + 1
    assert error.value.limit == MAX_INTEGER_DIGITS
    message = str(error.value)
    assert location in message and str(MAX_INTEGER_DIGITS) in message
    assert "limit outcome" in message
    with pytest.raises(IntegerLimitError):
        fhr().input_json(json.dumps({"genome": "g"})[:-1] + f', "x-big": {OVER}}}')


def test_a_value_at_the_limit_is_read(monkeypatch):
    monkeypatch.setattr(_integers, "MAX_INTEGER_DIGITS", 5000)
    record = fhr()
    record.input_yaml("genome: g\nx-big: " + "9" * 5000 + "\n")
    assert record.__dict__["x-big"] == LONG
    with pytest.raises(IntegerLimitError):
        fhr().input_yaml("genome: g\nx-big: " + "9" * 5001 + "\n")
    with pytest.raises(IntegerLimitError):
        fhr(**{"x-big": 10**5000}).fhr_validate()


@pytest.mark.parametrize("where", ["extension", "vitalStats"])
def test_the_limit_outcome_has_its_own_exit_status(
    metadata, where, tmp_path, monkeypatch, capsys, trace
):
    """Over the limit, every command exits 4 (not 1, invalid) in both modes,
    names the value and the limit, and writes nothing."""
    with_value = with_long(metadata, where)
    (tmp_path / "meta.json").write_text(_integers.dumps(with_value))
    (tmp_path / "seq.fa").write_bytes(FASTA)
    (tmp_path / "t.fhr.fa").write_bytes(combine(fhr(**with_value), FASTA, "fasta"))
    monkeypatch.setattr(_integers, "MAX_INTEGER_DIGITS", 4000)
    monkeypatch.chdir(tmp_path)
    location = "x-big" if where == "extension" else "vitalStats.totalBasePairs"
    for mode in modes():
        for argv in (
            ("validate", "t.fhr.fa"),
            ("verify", "t.fhr.fa"),
            ("validate", "meta.json"),
            ("combine", "meta.json", "seq.fa", "-o", "out.fa"),
            ("convert", "t.fhr.fa", "out.json"),
        ):
            status, out, err = run(monkeypatch, capsys, mode, *argv)
            assert status == 4, (mode, argv, err)
            assert f"{location} is an integer of 5000 digits" in err
            assert "limit of 4000 digits" in err
            assert not (tmp_path / "out.fa").exists()
            assert not (tmp_path / "out.json").exists()
    if (tmp_path / "trace.jsonl").exists():
        assert {reason for _, reason in fallbacks(trace)} == {"integer-limit"}


def test_assess_does_not_call_a_limit_outcome_invalid(metadata, tmp_path, monkeypatch):
    from bioheaders.assess.conformance import check

    monkeypatch.setattr(_integers, "MAX_INTEGER_DIGITS", 4000)
    lines = [b";~genome: g\n", b";~x-big: " + b"9" * 5000 + b"\n"]
    result, read = check(lines, b";~")
    assert (result.result, result.reason) == ("not_assessed", "limit-outcome")
    assert read is None


def test_metadata_json_refuses_an_over_limit_number(tmp_path):
    from bioheaders.metadata import MetadataError, options_from_json

    with pytest.raises(MetadataError, match="longer than the integer limit"):
        options_from_json(
            b'{"stat": [{"key": "N50", "value": ' + OVER.encode() + b"}]}"
        )


# ---------------------------------------------- JSON-LD (J1, Spec #319/#320)


XSD_INTEGER = "http://www.w3.org/2001/XMLSchema#integer"


def test_jsonld_writes_huge_integers_as_typed_literals():
    record = fhr()
    record.input_fasta(
        (FIXTURES / "valid/fasta-vital-stats-huge-integer.fhr.fasta").read_bytes()
    )
    document = json.loads(record.output_jsonld())
    assert document["vitalStats"]["totalBasePairs"] == {
        "@value": "1" + "0" * 399,
        "@type": XSD_INTEGER,
    }
    assert jsonld.is_canonical(document)
    again = fhr()
    again.input_jsonld(json.dumps(document))
    assert again.__dict__ == record.__dict__


def test_jsonld_keeps_integers_a_double_holds_as_numbers():
    top = int(sys.float_info.max)
    assert jsonld._exact_numbers({"a": [top, -top, 1, True]}) == {
        "a": [top, -top, 1, True]
    }
    assert jsonld._exact_numbers(top + 1) == {
        "@value": str(top + 1),
        "@type": XSD_INTEGER,
    }


@pytest.mark.parametrize(
    "node",
    [
        {"@value": "1" + "0" * 400, "@type": "xsd:integer"},  # not the full IRI
        {"@value": "+1" + "0" * 400, "@type": XSD_INTEGER},  # not the writer's spelling
        {"@value": "01" + "0" * 400, "@type": XSD_INTEGER},
        {"@value": "12", "@type": XSD_INTEGER},  # a double holds it
        {"@value": 10**400, "@type": XSD_INTEGER},  # not a string
        {"@value": "1" + "0" * 400, "@type": XSD_INTEGER, "@language": "en"},
    ],
)
def test_only_the_writers_integer_literal_is_canonical(node):
    assert not jsonld.is_integer_literal(node)
    document = {
        "@context": jsonld.CONTEXT["@context"],
        "vitalStats": {"totalBasePairs": node},
    }
    assert not jsonld.is_canonical(document)


def test_jsonld_reads_a_long_typed_literal_exactly():
    record = fhr()
    record.input_fasta(
        (FIXTURES / "valid/fasta-vital-stats-huge-integer.fhr.fasta").read_bytes()
    )
    record.vitalStats["totalBasePairs"] = LONG
    document = json.loads(record.output_jsonld())
    assert document["vitalStats"]["totalBasePairs"]["@value"] == "9" * 5000
    again = fhr()
    again.input_jsonld(json.dumps(document))
    assert again.vitalStats["totalBasePairs"] == LONG


def test_pyld_expands_the_written_document():
    pyld = pytest.importorskip("pyld.jsonld")
    record = fhr()
    record.input_fasta(
        (FIXTURES / "valid/fasta-vital-stats-huge-integer.fhr.fasta").read_bytes()
    )
    expanded = pyld.expand(json.loads(record.output_jsonld()))
    assert "1" + "0" * 399 in json.dumps(expanded)


# ------------------------------------------------------- engine routing


def test_a_non_finite_record_traces_its_fallback(metadata, monkeypatch, capsys, trace):
    """A record the engine's read hooks did not see (built in Python) and
    that cannot be written as JSON (a NaN or infinity) is validated by the
    Python checks, traced ``not-json``. Read from a file, the engine's read
    hook rejects such a value itself (R13) and the Python reader agrees."""
    require_engine()
    record = fhr(**dict(metadata, checksum="A" * 43 + "=", **{"x-ratio": float("inf")}))
    with bioheaders_engine("rust"):
        with pytest.raises(bioheaders.NonFiniteValueError):
            record.fhr_validate()
    assert fallbacks(trace) == [("validate", "not-json")]
    path = FIXTURES / "invalid/fasta-extension-float-overflow.fhr.fasta"
    status, _, err = run(monkeypatch, capsys, "rust", "validate", path)
    assert status == 1 and "not a finite number" in err


def test_engine_json_writing_never_turns_a_limit_into_not_json(
    metadata, monkeypatch, trace
):
    """Should the ``python_int_limit`` guard ever miss, the JSON writer's
    IntegerLimitError (a ValueError) stays a limit outcome: it is not caught
    as a ``not-json`` record or an engine verdict."""
    require_engine()
    monkeypatch.setattr(_engine, "python_int_limit", lambda value: False)
    record = fhr(**dict(metadata, **{"x-big": 10**200_000}))
    with bioheaders_engine("rust"):
        with pytest.raises(IntegerLimitError):
            record.fhr_validate()
        with pytest.raises(IntegerLimitError):
            _engine.python_reading_passes(
                type("Report", (), {"metadata": {"x-big": 10**200_000}})()
            )
    assert ("validate", "not-json") not in fallbacks(trace)


def test_engine_stale_limit_messages_are_detected():
    message = (
        "Exceeds the limit (4300 digits) for integer string conversion: value has "
        "5000 digits; use sys.set_int_max_str_digits() to increase the limit"
    )
    assert _engine.stale_int_limit({"yaml": {"ok": False, "message": message}})
    assert not _engine.stale_int_limit({"yaml": {"ok": True, "message": ""}})


def test_engine_metadata_is_settled(metadata):
    """The engine's reading of a long integer is installed so it prints."""
    record = fhr()
    _engine._install(record, {"x": LONG, "y": [LONG]})
    assert type(record.__dict__["x"]) is ExactInt
    assert str(record.__dict__["y"][0]) == "9" * 5000
    assert not _engine.python_int_limit({"x": LONG})
    assert _engine.python_int_limit({"x": 10**MAX_INTEGER_DIGITS})
    assert not _engine.python_int_limit({"x": 10**MAX_INTEGER_DIGITS - 1})


def test_stream_input_reads_long_integers(metadata, monkeypatch, capsys):
    data = combine(fhr(**with_long(metadata, "vitalStats")), FASTA, "fasta")
    for mode in modes():
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(data)))
        status, out, err = run(
            monkeypatch, capsys, mode, "verify", "--type", "fasta", "-"
        )
        assert status == 0, err


# ------------------------------------------------ review of #42: reports


def _long_fasta(metadata, value=LONG):
    return combine(fhr(**with_long(metadata, "vitalStats", value)), FASTA, "fasta")


def test_assess_json_and_batch_reports_print_long_integers(
    metadata, tmp_path, monkeypatch, capsys
):
    """``assess --format json`` and the ``--output`` batch files carry the
    record's values; a 5,000-digit one is written exactly."""
    (tmp_path / "v.fa").write_bytes(_long_fasta(metadata))
    monkeypatch.chdir(tmp_path)
    for mode in modes():
        status, out, err = run(
            monkeypatch, capsys, mode, "assess", "v.fa", "--format", "json"
        )
        assert status == 0, err
        report = _integers.loads(out)
        assert report["conformance"]["result"] == "valid"
        status, _, err = run(
            monkeypatch, capsys, mode, "assess", "v.fa", "--output", f"out-{mode}"
        )
        assert status == 0, err
        for path in (tmp_path / f"out-{mode}").glob("*.json"):
            _integers.loads(path.read_text())


def test_assess_report_names_the_limit_outcome(metadata, tmp_path, monkeypatch, capsys):
    """Over the limit, ``assess`` reports conformance and the indicators that
    cite it as not assessed with the ``limit-outcome`` reason, which report
    contract 1.1.0 added; the report states 1.1.0 and conforms to the bundled
    contract. A report without the reason stays 1.0.0 (the earliest contract
    it satisfies), so a 1.0.0 reader still reads it."""
    from jsonschema import Draft202012Validator, FormatChecker

    from bioheaders.assess import data

    validator = Draft202012Validator(
        data.load().report_schema, format_checker=FormatChecker()
    )
    (tmp_path / "v.fa").write_bytes(_long_fasta(metadata))
    monkeypatch.chdir(tmp_path)
    status, out, err = run(
        monkeypatch, capsys, "python", "assess", "v.fa", "--format", "json"
    )
    assert status == 0, err
    report = _integers.loads(out)
    assert report["report_version"] == "1.0.0"
    assert not [r for r in report["results"] if r["reason"] == "limit-outcome"]
    validator.validate(report)
    monkeypatch.setattr(_integers, "MAX_INTEGER_DIGITS", 4000)
    status, out, err = run(
        monkeypatch, capsys, "python", "assess", "v.fa", "--format", "json"
    )
    assert status == 0, err
    report = _integers.loads(out)
    assert report["report_version"] == "1.1.0"
    conformance = report["conformance"]
    assert (conformance["result"], conformance["reason"]) == (
        "not_assessed",
        "limit-outcome",
    )
    cited = {
        r["indicator"]: (r["status"], r["reason"], r["method"])
        for r in report["results"]
        if r["reason"] == "limit-outcome"
    }
    assert cited == {
        "RDA-R1.3-01M": ("not_assessed", "limit-outcome", "none"),
        "RDA-R1.3-02M": ("not_assessed", "limit-outcome", "none"),
    }
    assert not [r for r in report["results"] if r["reason"] == "input-unreadable"]
    header = [e for e in report["evidence"] if e["convention"] == "fair-bioheaders"]
    assert header
    assert all(e["concepts"] == ["fair-bioheaders-limit-outcome"] for e in header)
    validator.validate(report)


def test_npp_report_prints_long_integers_and_limit_outcomes(
    metadata, tmp_path, monkeypatch, capsys
):
    (tmp_path / "v.fa").write_bytes(_long_fasta(metadata))
    monkeypatch.chdir(tmp_path)
    status, out, err = run(monkeypatch, capsys, "python", "npp", "v.fa")
    assert status == 0, err
    assert _integers.loads(out)["layers"]["schema"]["outcome"] == "valid"
    monkeypatch.setattr(_integers, "MAX_INTEGER_DIGITS", 4000)
    status, out, err = run(monkeypatch, capsys, "python", "npp", "v.fa")
    assert status == cli.LIMIT_EXIT, err
    report = _integers.loads(out)
    assert report["layers"]["schema"]["outcome"] == "limit-outcome"
    assert report["outcome"] == "fail"


# ------------------------------------- review of #42: JSON-LD export profile


@pytest.mark.parametrize("value", [LONG, 2**1100], ids=["5000-digits", "2**1100"])
def test_export_profile_writes_typed_literals(metadata, value):
    """The schema.org export applies the canonical writer's R13 rule: an
    integer outside the binary64 range is an xsd:integer typed literal, also
    one under Python's 4,300-digit limit (2**1100)."""
    record = fhr(**with_long(metadata, "vitalStats", value))
    text = record.output_jsonld(profile="export")
    expected = {"@value": _integers.text(value), "@type": XSD_INTEGER}
    assert expected in _values(_integers.loads(text))
    pyld = pytest.importorskip("pyld.jsonld")
    assert _integers.text(value) in json.dumps(pyld.expand(json.loads(text)))


def _values(node):
    if isinstance(node, dict):
        yield node
        for item in node.values():
            yield from _values(item)
    elif isinstance(node, list):
        for item in node:
            yield from _values(item)


def test_export_profile_keeps_ordinary_integers_as_numbers(metadata):
    record = fhr(**with_long(metadata, "vitalStats", 12345))
    text = record.output_jsonld(profile="export")
    assert not any(
        isinstance(item, dict) and item.get("@type") == XSD_INTEGER
        for item in _values(json.loads(text))
    )


def test_script_element_writes_long_integers():
    document = {"@context": {}, "n": ExactInt(LONG)}
    assert "9" * 5000 in jsonld.script_element(document)


# ------------------------------- FHP JSON-LD (FHP-Specification PR #50)

FHP_R13 = ROOT / "tests" / "fixtures" / "fhp-jsonld-r13"
FHP_R13_PROVENANCE = json.loads((FHP_R13 / "provenance.json").read_text())


def _fhp_huge_record():
    return _integers.loads((FHP_R13 / "record.fhp.json").read_text())


def test_fhp_jsonld_fixture_provenance():
    for entry in FHP_R13_PROVENANCE["files"]:
        data = (ROOT / entry["local"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == entry["sha256"], entry["local"]


def test_fhp_jsonld_writes_the_specifications_typed_literals():
    """FHP canonical JSON-LD applies R13 as the FHR form does: an integer
    outside the finite binary64 range is the xsd:integer typed literal, and
    the output equals FHP-Specification's writer byte for byte."""
    record = _fhp_huge_record()
    expected = (FHP_R13 / "expected.fhp.jsonld").read_text(encoding="utf-8")
    assert fhr(**copy.deepcopy(record)).output_jsonld() == expected
    document = jsonld.fhp_to_jsonld(record)
    residues = record["sequenceStats"]["totalResidues"]
    assert document["sequenceStats"]["totalResidues"] == {
        "@value": str(residues),
        "@type": XSD_INTEGER,
    }
    assert document["sequenceStats"]["sequenceCount"] == 147520
    assert document["source"][0]["sequenceCount"]["@type"] == XSD_INTEGER
    assert jsonld.fhp_is_canonical(json.loads(expected))


def test_fhp_jsonld_round_trip_is_exact():
    record = _fhp_huge_record()
    expected = (FHP_R13 / "expected.fhp.jsonld").read_text(encoding="utf-8")
    back = jsonld.fhp_canonical_record(json.loads(expected))
    assert back == record
    assert isinstance(back["sequenceStats"]["totalResidues"], int)
    again = fhr()
    again.input_jsonld(expected)
    assert again.sequenceStats == record["sequenceStats"]


def test_fhp_jsonld_long_typed_literal_is_exact():
    """Past Python's 4,300-digit default the literal is still exact."""
    record = _fhp_huge_record()
    record["sequenceStats"]["totalResidues"] = LONG
    text = fhr(**copy.deepcopy(record)).output_jsonld()
    document = _integers.loads(text)
    assert document["sequenceStats"]["totalResidues"]["@value"] == "9" * 5000
    again = fhr()
    again.input_jsonld(text)
    assert again.sequenceStats["totalResidues"] == LONG


@pytest.mark.parametrize(
    "node",
    [
        {"@value": "1" + "0" * 400, "@type": "xsd:integer"},
        {"@value": "+1" + "0" * 400, "@type": XSD_INTEGER},
        {"@value": "01" + "0" * 400, "@type": XSD_INTEGER},
        {"@value": "12", "@type": XSD_INTEGER},
        {"@value": 10**400, "@type": XSD_INTEGER},
        {"@value": "1" + "0" * 400, "@type": XSD_INTEGER, "@language": "en"},
    ],
)
def test_fhp_only_the_writers_integer_literal_is_canonical(node):
    document = json.loads((FHP_R13 / "expected.fhp.jsonld").read_text())
    document["sequenceStats"]["totalResidues"] = node
    assert not jsonld.fhp_is_canonical(document)
    with pytest.raises(ValueError, match="canonical FHP"):
        jsonld.fhp_canonical_record(document)


def test_fhp_jsonld_bare_number_is_still_read():
    """A document written before the rule holds the bare number; it reads back."""
    record = _fhp_huge_record()
    document = json.loads((FHP_R13 / "expected.fhp.jsonld").read_text())
    document["sequenceStats"]["totalResidues"] = record["sequenceStats"][
        "totalResidues"
    ]
    document["source"][0]["sequenceCount"] = record["source"][0]["sequenceCount"]
    assert jsonld.fhp_canonical_record(document) == record


def test_fhp_jsonld_pyld_keeps_the_digits():
    pyld = pytest.importorskip("pyld.jsonld")
    record = _fhp_huge_record()
    expanded = pyld.expand(jsonld.fhp_to_jsonld(record))
    text = json.dumps(expanded)
    assert str(record["sequenceStats"]["totalResidues"]) in text
    assert str(record["source"][0]["sequenceCount"]) in text


# --------------------------------------- review of #42: FHGM, verify-links


def test_fhgm_limit_outcome_is_not_a_b1_refusal(monkeypatch):
    from fhgm_test import carrier, header, record

    from bioheaders import fhgm

    monkeypatch.setenv(fhgm.DRAFT_ENV, "1")
    data = carrier(header([record()]))
    first = data.index(b"\n") + 1
    data = data[:first] + b"#~x-big: " + b"9" * 5000 + b"\n" + data[first:]
    monkeypatch.setattr(_integers, "MAX_INTEGER_DIGITS", 4000)
    with pytest.raises(IntegerLimitError):
        fhgm.parse_snapshot(data)


# --------------------------------------------- review of #42: _integers


def test_parse_ignores_leading_zeros_for_the_limit(monkeypatch):
    monkeypatch.setattr(_integers, "MAX_INTEGER_DIGITS", 1000)
    assert _integers.parse("0" * 5000 + "9" * 1000) == 10**1000 - 1
    assert isinstance(
        _integers.parse("+" + "0" * 5000 + "9" * 1001), _integers._Oversize
    )


@pytest.mark.parametrize(
    "spec",
    [
        "",
        "d",
        "n",
        ",",
        "_",
        "+",
        " ",
        "+,d",
        ">6000",
        "<6000",
        "^6001",
        "*^6001",
        "=6000",
        "06000",
        # The 0 flag with an explicit align or fill, and with grouping: the
        # zero padding is grouped only with fill 0 and align = (implied or
        # given), never starting with a separator (5,000 digits group to
        # 6,666 characters).
        "<06001",
        ">06001",
        "^06001",
        "*<06001",
        "0>6010,",
        "0<6010,",
        "#=6700,",
        "06001,",
        "06667,",
        "06668,",
        "06669,",
        "06670,",
        "+06670,",
        " 06671_",
        "-06672_",
        "=06670,",
        "0=06670_",
        "*>06670_",
        "<06670,",
        "06001n",
        "x",
        "o",
        "b",
    ],
)
@pytest.mark.parametrize("sign", [1, -1])
def test_exact_int_formats_like_python(spec, sign):
    value = sign * LONG
    if not hasattr(sys, "set_int_max_str_digits"):
        expected = format(value, spec)
    else:
        previous = sys.get_int_max_str_digits()
        sys.set_int_max_str_digits(0)
        try:
            expected = format(value, spec)
        finally:
            sys.set_int_max_str_digits(previous)
    assert format(ExactInt(value), spec) == expected
    assert f"{ExactInt(value):{spec}}" == expected


@pytest.mark.parametrize("spec", [",n", "_n", ",_", "06001,x"])
def test_exact_int_rejects_bad_specs_like_python(spec):
    with pytest.raises(ValueError) as expected:
        format(1, spec)
    with pytest.raises(ValueError) as got:
        format(ExactInt(LONG), spec)
    assert str(got.value) == str(expected.value)


def test_n_presentation_is_documented_without_locale_grouping():
    assert "locale" in _integers._format_decimal.__doc__


def test_printf_percent_d_is_documented_as_pythons_own():
    assert "%d" in _integers.__doc__
    assert "%s" % ExactInt(LONG) == "9" * 5000


def test_circular_structures_are_refused_like_json():
    loop = []
    loop.append(loop)
    with pytest.raises(ValueError, match="Circular reference detected"):
        _integers.dumps(loop)
    loop.append(ExactInt(LONG))
    with pytest.raises(ValueError, match="Circular reference detected"):
        _integers.dumps(loop)
    looped = {"a": LONG}
    looped["self"] = looped
    assert _integers.settle(looped)["a"] == LONG
    assert not _integers.exceeds_limits(looped)


def test_shared_containers_count_each_time_toward_the_total(monkeypatch):
    """A container referenced twice is written twice, so its long integers
    count twice toward MAX_INTEGER_DIGITS_TOTAL; a cycle still ends."""
    monkeypatch.setattr(_integers, "MAX_INTEGER_DIGITS_TOTAL", 12_000)
    shared = [LONG, LONG]  # 10,000 digits
    assert not _integers.exceeds_limits({"a": shared})
    assert _integers.exceeds_limits({"a": shared, "b": shared})
    assert _integers.exceeds_limits([shared, (shared,)])
    nested = {"x": shared}
    assert _integers.exceeds_limits([nested, nested])
    loop = [LONG, LONG]
    loop.append(loop)
    assert not _integers.exceeds_limits(loop)
    assert _integers.exceeds_limits([loop, loop])


def test_programmatic_integer_far_over_the_limit_fails_fast():
    """An int far over the limit is refused from its bit length, not after a
    quadratic conversion (10**1_000_000 took 16 s before)."""
    import time

    huge = 10**1_000_000
    start = time.perf_counter()
    for call in (
        lambda: _integers.dumps({"x": huge}),
        lambda: _integers.text(huge),
        lambda: str(ExactInt(huge)),
        lambda: fhr(**{"genome": "g", "x": huge}).output_json(),
        lambda: fhr(**{"genome": "g", "x": huge}).output_yaml(),
    ):
        with pytest.raises(IntegerLimitError):
            call()
    assert time.perf_counter() - start < 5


def test_the_documented_total_limit(monkeypatch):
    """Long literals in one document count against MAX_INTEGER_DIGITS_TOTAL:
    past it the document is a limit outcome, named at the literal that
    crossed it."""
    assert _integers.MAX_INTEGER_DIGITS_TOTAL == 1_000_000
    monkeypatch.setattr(_integers, "MAX_INTEGER_DIGITS_TOTAL", 12_000)
    three = "".join(f"x-{n}: {'9' * 5000}\n" for n in range(3))
    with pytest.raises(IntegerLimitError) as error:
        fhr().input_yaml("genome: g\n" + three)
    assert error.value.total and error.value.location == "x-2"
    assert "15000 digits" in str(error.value) and "12000" in str(error.value)
    record = fhr()
    record.input_yaml("genome: g\n" + three.split("x-2")[0])  # two fit
    with pytest.raises(IntegerLimitError):
        fhr().input_json(
            json.dumps({"a": "PLACE"}).replace(
                '"PLACE"', "[" + ",".join(["9" * 5000] * 3) + "]"
            )
        )
    # The engine's reading is judged by the same totals (python_int_limit).
    assert _engine.python_int_limit({"a": [LONG, LONG, LONG]})
    assert not _engine.python_int_limit({"a": [LONG, LONG]})
    # Separate documents each have their own total.
    for _ in range(3):
        fhr().input_yaml("genome: g\n" + three.split("x-2")[0])


def test_hex_literals_count_against_the_limits(monkeypatch):
    monkeypatch.setattr(_integers, "MAX_INTEGER_DIGITS", 1000)
    with pytest.raises(IntegerLimitError):
        fhr().input_yaml("genome: g\nx-h: 0x" + "f" * 900 + "\n")
    record = fhr()
    record.input_yaml("genome: g\nx-h: 0x" + "f" * 700 + "\n")
    assert str(record.__dict__["x-h"]) == _integers.text(16**700 - 1)


def test_limit_outcome_wins_over_an_invalid_field(metadata, monkeypatch):
    """A record with both an over-limit integer and an invalid field is a
    limit outcome: it is not judged (documented in the README)."""
    monkeypatch.setattr(_integers, "MAX_INTEGER_DIGITS", 4000)
    with pytest.raises(IntegerLimitError):
        fhr().input_yaml("genome: 5\nmasking: nonsense\nx-big: " + "9" * 5000 + "\n")


def test_stale_limit_match_is_anchored():
    assert not _engine.stale_int_limit(
        {"message": "genome named 'x for integer string conversion' not found"}
    )
    message = (
        "Exceeds the limit (4300 digits) for integer string conversion: value has "
        "5000 digits; use sys.set_int_max_str_digits() to increase the limit"
    )
    assert _engine.stale_int_limit(message)
    assert _engine.stale_int_limit(
        "Exceeds the limit (4300 digits) for integer string conversion; use "
        "sys.set_int_max_str_digits() to increase the limit"
    )
    # User text holding the message (a genome or file name) never matches.
    assert not _engine.stale_int_limit("x: " + message)
    assert not _engine.stale_int_limit(message + " in g.fa")
    assert not _engine.stale_int_limit(
        "g.fa: Exceeds the limit (4300 digits) for integer string conversion: "
        "value has 5000 digits"
    )
    # In a header report only a failed yaml layer counts.
    assert not _engine.stale_int_limit(
        {"genome_link": {"ok": False, "message": message}}
    )
    assert not _engine.stale_int_limit({"yaml": {"ok": True, "message": message}})
    assert not _engine.stale_int_limit(
        {"yaml": {"ok": False, "message": "genome 'x: " + message + "'"}}
    )
