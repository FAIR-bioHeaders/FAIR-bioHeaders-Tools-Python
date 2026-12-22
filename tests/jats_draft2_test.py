# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Replay the two historical NPP draft.2 defects offline (Tools #266).

The fixture and schema closure are pinned independently of the active profile.
Only the historical test expects defects. No production validator is changed.
"""

import hashlib
import importlib.util
import json
from pathlib import Path

import xmlschema

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "check_jats_1_4", ROOT / "scripts/check_jats_1_4.py"
)
jats = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(jats)
DRAFT = jats.DATA / "historical-draft2.xml"


def test_historical_draft2_wrapped_fragments():
    raw = DRAFT.read_bytes()
    assert (
        hashlib.sha256(raw).hexdigest()
        == "f523d1f9b2a028a0c7982b7f82ab9f87c40881beb2ffd70661f68ae000e8bc7c"
    )
    fragment = raw.decode("utf-8")
    manifest = (jats.DATA / "schema-manifest.json").read_bytes()
    assert (
        hashlib.sha256(manifest).hexdigest()
        == "72d5b72bcc318c997626bdcac0c6742f4f4cabbb37a56d4e09bf1e599a298d9c"
    )
    for name, pin in json.loads(manifest)["files"].items():
        assert (
            hashlib.sha256((jats.XSD.parent / name).read_bytes()).hexdigest()
            == pin["sha256"]
        ), name

    schema = xmlschema.XMLSchema(
        str(jats.XSD),
        base_url=str(jats.XSD.parent),
        allow="sandbox",
        use_fallback=False,
    )
    for tag, shell in (
        ("table-wrap", jats.BODY_SHELL),
        ("funding-group", jats.FRONT_SHELL),
        ("related-object", jats.BODY_SHELL),
        ("supplementary-material", jats.PARA_SHELL),
    ):
        schema.validate(shell.format(payload=jats.extract(fragment, tag)))

    keywords = jats.extract(fragment, "kwd-group")
    (error,) = schema.iter_errors(jats.FRONT_SHELL.format(payload=keywords))
    assert error.path.endswith("/kwd-group/kwd[2]")
    assert "specific-use" in error.reason
    fixed_keywords = keywords.replace(' specific-use="uri"', "", 1)
    schema.validate(jats.FRONT_SHELL.format(payload=fixed_keywords))

    date = jats.extract(fragment, "date")
    (error,) = schema.iter_errors(jats.HISTORY_SHELL.format(payload=date))
    assert error.path.endswith("/history/date")
    assert isinstance(error, xmlschema.XMLSchemaChildrenValidationError)
    assert error.index == 1 and error.elem[error.index].tag == "month"
    fixed_date = date.replace(
        "<year>2026</year><month>11</month><day>25</day>",
        "<day>25</day><month>11</month><year>2026</year>",
    )
    schema.validate(jats.HISTORY_SHELL.format(payload=fixed_date))

    # Only placement should cause these rejections.
    assert not schema.is_valid(jats.BODY_SHELL.format(payload=fixed_keywords))
    assert not schema.is_valid(
        jats.FRONT_SHELL.format(payload=jats.extract(fragment, "table-wrap"))
    )


def test_current_validator_refuses_draft2(capsys):
    assert jats.main([DRAFT]) == 1
    mismatches = [
        line
        for line in capsys.readouterr().out.splitlines()
        if line.startswith("MISMATCH:")
    ]
    assert sorted(mismatches) == [
        "MISMATCH: date: expected pass, validated=False",
        "MISMATCH: kwd-group: expected pass, validated=False",
    ]
