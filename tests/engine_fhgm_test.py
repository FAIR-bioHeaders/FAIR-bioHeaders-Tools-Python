# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""``fhgm.check_models`` with both backends (Tools#214 W6, ABI 0.5).

Every case runs with the Python backend and with ``BIOHEADERS_ENGINE=rust``
semantics (``bioheaders.set_engine("rust")``), under the published native
contract and the historical draft replay. The outcome must be the same in
both modes:

- every layer (``layers()``), the label and the printed block (``lines()``);
- the warnings emitted;
- or the raised exception's type and text.

The trace shows where the engine answered and where a ``fallback`` ran the
Python path, with its reason. The carriers are fhgm_test.py's synthetic ones,
one or more per rule, plus generated inputs for each fallback.
"""

import json
import warnings

import pytest
from engine_backend_test import require_engine
from fhgm_test import BODY, V050, carrier, forced, header, record

import bioheaders
from bioheaders import fhgm
from bioheaders.cli import checksum

POINTER = {
    "annotationChecksum": "m" * 43 + "=",
    "modelId": "model-a",
    "modelVersion": "1",
}


def _history(pointer_fields=None, version="2", prior_fields=None):
    old = carrier(header([record(**(prior_fields or {}))], schema=V050, version="1.1"))
    pointer = {
        "annotationChecksum": checksum(old, "gff3"),
        "modelId": "model-a",
        "modelVersion": "1",
    }
    pointer.update(pointer_fields or {})
    new = carrier(
        header(
            [record(modelVersion=version, predecessor=pointer)],
            schema=V050,
            version="1.1",
        )
    )
    return new, [old]


def _stale():
    data = carrier(header([record()]))
    return data.replace(b"ID=toy-a", b"ID=toy-z"), []


#: (id, builder returning (data, predecessors), the expected fallback reason
#: or None where the engine answers).
CASES = [
    ("pass", lambda: (carrier(header([record()])), []), None),
    ("no-models", lambda: (carrier(header()), []), None),
    ("empty-models", lambda: (carrier(header([])), []), None),
    ("v050", lambda: (carrier(header([record()], V050, "1.1")), []), None),
    ("k2-type", lambda: (carrier(header([record(modelVersion=1)])), []), None),
    ("k2-extra", lambda: (carrier(header([record(zzz=1)])), []), None),
    (
        "k2-uri",
        lambda: (
            carrier(
                header([record(evidence=[{"description": "d", "uri": "not a uri"}])])
            ),
            [],
        ),
        None,
    ),
    (
        "k3-duplicate",
        lambda: (carrier(header([record(), record(featureId="toy-b")])), []),
        None,
    ),
    (
        "k4-missing-target",
        lambda: (carrier(header([record(featureId="nope")])), []),
        None,
    ),
    (
        "k4-transcript",
        lambda: (carrier(header([record(featureId="toy-a-rna")])), []),
        None,
    ),
    (
        "k5-contradiction",
        lambda: (
            carrier(
                header(
                    [
                        record(
                            reference={
                                "genomeReference": {
                                    "accession": "OTHER.1",
                                    "seqcol_id": "S" * 32,
                                }
                            }
                        )
                    ]
                )
            ),
            [],
        ),
        None,
    ),
    (
        "k6-unresolvable",
        lambda: (
            carrier(header([record(modelVersion="2", predecessor=POINTER)])),
            [],
        ),
        None,
    ),
    ("k6-resolvable", lambda: _history(), None),
    ("k6-other-model", lambda: _history({"modelId": "model-b"}), None),
    ("k6-version", lambda: _history({"modelVersion": "9"}), None),
    ("k6-reused-version", lambda: _history(version="1"), None),
    (
        "k6-bad-predecessor",
        lambda: (
            _history()[0],
            [carrier(header([record(modelVersion=1)], schema=V050, version="1.1"))],
        ),
        None,
    ),
    ("b1-stale", _stale, None),
    (
        "raw-main",
        lambda: (forced(header([record()], schema=fhgm_raw_main())), []),
        None,
    ),
    ("not-gff3", lambda: (b"not a carrier\n", []), None),
    ("no-header", lambda: (BODY, []), None),
    (
        "ecma-whitespace",
        lambda: (carrier(header([record(note="a\u0085b")])), []),
        "divergence",
    ),
    (
        "unicode-model-id",
        lambda: (carrier(header([record(modelId="modél-a")])), []),
        "divergence",
    ),
]


def fhgm_raw_main():
    from fhgm_test import RAW_MAIN

    return RAW_MAIN


def outcome(mode, data, predecessors):
    previous = bioheaders.engine()
    bioheaders.set_engine(mode)
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                report = fhgm.check_models(data, predecessors=predecessors)
                result = (
                    "report",
                    report.label,
                    json.dumps(report.layers(), sort_keys=True),
                    report.lines(),
                )
            except Exception as error:  # noqa: BLE001 - the exception is the datum
                result = ("raises", type(error).__name__, str(error))
        shown = [(w.category.__name__, str(w.message)) for w in caught]
        return result, shown
    finally:
        bioheaders.set_engine(previous)


def events(trace):
    if not trace.exists():
        return []
    lines = trace.read_text().splitlines()
    trace.write_text("")
    return [json.loads(line) for line in lines]


def fallbacks(trace):
    return [
        e["reason"]
        for e in events(trace)
        if e["event"] == "fallback" and e["command"] == "fhgm-check-models"
    ]


@pytest.fixture
def trace(tmp_path, monkeypatch):
    require_engine()
    path = tmp_path / "trace.jsonl"
    monkeypatch.setenv("BIOHEADERS_ENGINE_TRACE", str(path))
    return path


@pytest.fixture(params=["draft", "0.1"])
def contract(request, monkeypatch):
    monkeypatch.setenv(fhgm.DRAFT_ENV, "1")
    monkeypatch.setenv(fhgm.CONTRACT_ENV, request.param)
    return request.param


def both(data, predecessors, trace):
    expected = outcome("python", data, predecessors)
    events(trace)
    got = outcome("rust", data, predecessors)
    assert got == expected
    return fallbacks(trace)


@pytest.mark.parametrize(
    "build, reason", [c[1:] for c in CASES], ids=[c[0] for c in CASES]
)
def test_check_models_in_both_modes(build, reason, contract, trace, monkeypatch):
    from bioheaders import _engine

    answered = []
    real = _engine.fhgm_check_models

    def spy(*args):
        result = real(*args)
        answered.append(result is not None)
        return result

    monkeypatch.setattr(_engine, "fhgm_check_models", spy)
    data, predecessors = build()
    assert both(data, predecessors, trace) == ([reason] if reason else [])
    assert answered == [reason is None]


def test_cases_reach_every_model_verdict(contract):
    seen = set()
    for _, build, _ in CASES:
        data, predecessors = build()
        try:
            seen.add(fhgm.check_models(data, predecessors=predecessors).model)
        except fhgm.FHGMLaneError:
            seen.add("raises")
    assert {fhgm.PASS, fhgm.REJECT, fhgm.NOT_RUN} <= seen


@pytest.mark.parametrize(
    "convert",
    [memoryview, lambda data: iter([data])],
    ids=["memoryview-carrier", "generator-predecessors"],
)
def test_arguments_the_python_path_reads_its_own_way(convert, contract, trace):
    data, predecessors = _history()
    if convert is memoryview:
        args = (memoryview(data), predecessors)
        again = (memoryview(data), predecessors)
    else:
        args = (data, convert(predecessors[0]))
        again = (data, convert(predecessors[0]))
    expected = outcome("python", *args)
    events(trace)
    assert outcome("rust", *again) == expected
    assert fallbacks(trace) == ["argument-type"]


def test_closed_gate_and_unknown_contract_stay_python(monkeypatch, trace):
    data = carrier(header([record()]))
    monkeypatch.delenv(fhgm.DRAFT_ENV, raising=False)
    assert both(data, [], trace) == []
    monkeypatch.setenv(fhgm.DRAFT_ENV, "1")
    monkeypatch.setenv(fhgm.CONTRACT_ENV, "9.9")
    assert both(data, [], trace) == []


def test_bundle_mismatch_falls_back(contract, monkeypatch, trace):
    """A contract the engine does not carry (here, a changed bundled row) is
    left to the Python path."""
    data = carrier(header([record()]))
    real = fhgm.FHGMReport.__init__

    def init(self):
        real(self)
        self.contract = dict(self.contract, identifier="changed")

    monkeypatch.setattr(fhgm.FHGMReport, "__init__", init)
    assert both(data, [], trace) == ["bundle-mismatch"]


def test_engine_limit_and_raises_fall_back(contract, monkeypatch, trace):
    """An engine ``limit`` or ``raised`` result runs the Python path."""
    from bioheaders import _engine

    data = carrier(header([record()]))
    native = _engine._native_engine()
    for status, reason in (
        ("limit", "engine-limit"),
        ("raised", "python-raises"),
        ("lane", "python-raises"),
    ):
        real = type(native).fhgm_check_models

        def fake(self, *args, status=status, real=real, **kwargs):
            result = real(self, *args, **kwargs)
            return type(result)(**dict(vars(result), status=status, report=None))

        monkeypatch.setattr(type(native), "fhgm_check_models", fake)
        assert both(data, [], trace) == [reason]
        monkeypatch.setattr(type(native), "fhgm_check_models", real)


@pytest.mark.parametrize("field", ["sha256", "ref"])
def test_base_registry_the_engine_cannot_see_falls_back(
    field, contract, monkeypatch, trace
):
    """A drifted base (the Python path refuses it) or a registry row the
    engine does not carry is left to the Python path."""
    import copy

    rows = copy.deepcopy(fhgm.base_registry())
    for row in rows:
        row[field] = "0" * 64 if field == "sha256" else "v9.9.9"
    monkeypatch.setattr(fhgm, "base_registry", lambda: rows)
    assert both(carrier(header([record()])), [], trace) == ["bundle-mismatch"]


#: Characters where ECMA-262, Python's `re`, `repr` or Unicode normalisation
#: may disagree: controls and line terminators, every kind of space, format
#: characters, combining marks, compatibility forms and characters assigned
#: in recent Unicode versions (review of #279).
TRICKY = [
    "\t",
    "\x0b",
    "\x0c",
    "\r",
    "\x1c",
    "\x1f",
    "\x7f",
    "\x85",
    "\xa0",
    "\xad",
    " ",
    "᠎",
    " ",
    "​",
    "‏",
    " ",
    " ",
    " ",
    " ",
    "⁠",
    "　",
    "﻿",
    "\xe9",
    "é",
    "́",
    "١",
    "１",
    "İ",
    "Ω",
    "\xdf",
    "ẞ",
    "\U0001f600",
    "\U0001fae8",
    "\U0001cc00",
    "᫐",
    "\U000105c9",
]


def _fuzz_cases(count, seed=279):
    """Carriers (with an optional predecessor) whose header strings carry
    tricky characters in the places the rules read: modelId, featureId,
    modelVersion, identifier, annotation and the genome accession."""
    import random

    rng = random.Random(seed)
    for index in range(count):
        tricky = rng.choice(TRICKY)
        where = rng.choice(
            [
                "modelId",
                "featureId",
                "modelVersion",
                "identifier",
                "annotation",
                "accession",
                "duplicate",
                "predecessor",
            ]
        )
        fields = {}
        extra = {}
        records = None
        if where in ("modelId", "featureId", "modelVersion"):
            fields[where] = rng.choice([f"x{tricky}y", f"{tricky}x", f"x{tricky}"])
        elif where == "identifier":
            extra["identifier"] = [rng.choice([f"ncbi:a{tricky}b", f"bad {tricky}"])]
        elif where == "annotation":
            extra["annotation"] = f"Syn{tricky}thetic"
        elif where == "accession":
            weird = {"accession": f"SYN{tricky}X.1", "seqcol_id": "S" * 32}
            extra["genomeReference"] = weird
            fields["reference"] = {"genomeReference": dict(weird)}
        elif where == "duplicate":
            records = [
                record(modelId=f"m{tricky}"),
                record(modelId=f"m{tricky}", featureId="toy-b"),
            ]
        if records is None:
            records = [record(**fields)]
        if where == "predecessor":
            old = forced(
                header(
                    [record(modelVersion="1")],
                    schema=V050,
                    version="1.1",
                    identifier=[f"ncbi:a{tricky}b"],
                )
            )
            pointer = {
                "annotationChecksum": checksum(old, "gff3"),
                "modelId": "model-a",
                "modelVersion": "1",
            }
            new = carrier(
                header(
                    [record(modelVersion="2", predecessor=pointer)],
                    schema=V050,
                    version="1.1",
                )
            )
            yield f"{index}-{where}", new, [old]
            continue
        yield f"{index}-{where}", forced(header(records, **extra)), []


@pytest.mark.parametrize("contract", ["0.1"], indirect=True)
def test_differential_tricky_characters(contract, trace):
    """Differential test: every generated carrier gives the same outcome in
    both modes. Wherever the engine's result might not be the reference's,
    the routing must fall back."""
    answered = 0
    for name, data, predecessors in _fuzz_cases(240):
        expected = outcome("python", data, predecessors)
        events(trace)
        got = outcome("rust", data, predecessors)
        assert got == expected, name
        answered += not fallbacks(trace)
    assert answered > 50, answered
